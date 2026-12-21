"""Single-writer central cache; run on a backend, never ship API keys in APK."""
import json
import time
import os
from pathlib import Path
from youtube_resolver import choose, discover_candidates, inspect, resolve

class LiveCache:
    def __init__(self, path="reports/youtube-cache.json", interval=86400,
                 daily_search_limit=70, waiting_search_limit=None,
                 discovery_limit=120, waiting_searches_per_cycle=15):
        self.path = Path(path)
        self.interval = interval
        self.limit = daily_search_limit
        # Searches for a channel with no known live stop at this lower cap;
        # the rest of the daily budget is reserved for a known live that
        # ended (program switch), which is the search that must not fail.
        self.waiting_limit = (daily_search_limit if waiting_search_limit is None
                              else waiting_search_limit)
        # Discovery probes per refresh_many() cycle. The old cap of
        # 40 sequential probes never cleared the Mundo 2 backlog:
        # 87 waiting, 39-46 probe_deferred every cycle, +1 live per
        # cycle on 2026-12-21 night, because each probed channel
        # then slept 600-3600s while the deferred tail rotated in
        # -- probing was rationed but discovery yield per probe in
        # Actions was near zero. Probes now run in parallel (8 at
        # a time) for every due waiting channel in one cycle, so
        # the cap only guards a catalog far larger than today's
        # 107 approved channels; the wall-clock deadline below is
        # the real bound. A channel that fails discovery retries
        # in 600s+, so the burst repeats at most a few times an
        # hour, not every cycle for the same channel.
        self.discovery_limit = discovery_limit
        # Waiting-channel searches per refresh_many() cycle. Without
        # pacing, the head of a big waiting queue burns the whole
        # daily waiting cap in the first cycle (2026-12-21 Mundo 2:
        # 20 searches on the head, zero left for the tail, BR 24/7
        # channels included). Pacing spreads the same daily cap over
        # cycles so rotation actually reaches the tail the same day;
        # program switches (priority) are never paced.
        self.waiting_searches_per_cycle = waiting_searches_per_cycle
        self._waiting_searches_cycle = None
        self._discovery_budget = None
        self._discovery_deadline = None
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"channels": {}, "day": "", "attempts": 0}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2))
        os.replace(tmp, self.path)

    def refresh(self, channel, ended_video=None, candidate_ids=(),
                prefetched_candidates=None, discovery_diag=None):
        now = time.time()
        # Two catalog entries may share one channel_id (Gaules / Gaules 1,
        # simultaneous lives of the same official channel); cache_key keeps
        # their resolutions apart. Entries without it keep the historical
        # channel_id key, so the shared Actions cache stays valid.
        key = channel["youtube"].get("cache_key") or channel["youtube"]["channel_id"]
        if not key:
            return {"state": "identity_pending"}
        old = self.data["channels"].get(key, {})
        current = old.get("video_id")
        ended = bool(ended_video and ended_video == current)
        if ended and old.get("state") in ("playing", "switch"):
            old = {"state": "waiting", "ended_video": current, "next_check": 0}
            self.data["channels"][key] = old
            self.save()
        # Live playback snapshots expire after one hour, and the exporter
        # and the TV app each enforce that same one-hour window from the
        # verification time. Revalidate an active stream once its
        # verification is one publish interval old (capped at 30 minutes
        # for slow callers), so a live that ended at a program switch is
        # detected within one cycle instead of up to an hour later.
        # Revalidation of a known live uses videos.list (1 quota unit),
        # not search. refresh_many() batches up to 50 known video ids per
        # videos.list call, so even 107 approved channels (2026-12-21
        # expansion) revalidated every 10 minutes cost at most
        # 3 * 144 = 432 of the 10000 daily units for non-search calls.
        active = old.get("state") in ("playing", "switch")
        verified = old.get("verified_at", 0)
        if active and (not isinstance(verified, (int, float))
                       or now - verified >= min(self.interval, 1800)):
            old["next_check"] = 0
        # A waiting entry with no last_discovery_at was never probed
        # through the /live page: its next_check is a legacy wait from
        # the search-only era (retry 3600 after the waiting search cap
        # was spent). Honoring it would keep the new discovery route
        # shut for up to an hour after it ships -- exactly what
        # happened on 2026-12-21, when the first published cycle
        # after the /live fix still carried zero Mundo 2 lives
        # because all 89 new channels were gated until their hourly
        # search-era retry expired. Never-probed waiting channels go
        # straight to discovery (paced by the cycle budget below);
        # once probed, last_discovery_at exists and the hourly
        # waiting pace applies as before.
        # Same legacy gate, second episode (2026-12-21 night): the
        # embeddable fix (PR #19) merged 21:36Z and the 21:37Z and
        # 21:48Z snapshots still carried only the same 5 Mundo 2
        # lives. By then every waiting channel HAD been probed --
        # under the old eligibility, which rejected their live
        # candidate -- and sat behind next_check up to an hour
        # ahead, so the fixed code never got to re-probe them.
        # Those entries carry no "reason" (the field arrived with
        # the eligibility fix), so a waiting entry without one is
        # a pre-fix verdict: ignore its gate once, paced by the
        # cycle budget; the result it writes carries a reason and
        # the normal pace applies from then on.
        stale_wait = (not active and not old.get("video_id")
                      and (not isinstance(old.get("last_discovery_at"),
                                          (int, float))
                           or not old.get("reason")))
        if now < old.get("next_check", 0) and not stale_wait:
            return old
        # The search bucket resets at midnight Pacific Time (Google
        # quota docs), not UTC: a UTC-day counter resets 8 hours
        # early in winter and can authorize up to two internal caps
        # inside one real bucket day, ending in quota api_errors.
        # Count attempts on the Pacific date so the internal caps
        # and the real bucket share a boundary.
        from zoneinfo import ZoneInfo
        from datetime import datetime
        day = datetime.fromtimestamp(
            now, ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
        if self.data["day"] != day:
            self.data.update(day=day, attempts=0)
        # Search budget exhausted: do NOT wipe a known live. resolve()
        # below runs with allow_search=False, so it only revalidates the
        # known video_id via videos.list (1 quota unit). The exporter
        # already refuses verified_at older than one hour, so keeping
        # the record cannot publish a stale live; wiping it (the old
        # quota_wait branch) emptied the whole snapshot for the rest
        # of the UTC day once 70 searches were spent.
        # Only YouTube Data API search calls consume the daily budget
        # (search.list has its own bucket of 100 calls/day; the internal
        # limit of 70 keeps a margin, and the waiting cap above reserves
        # part of it for program switches). Revalidating a known live
        # video uses videos.list (1 unit of the separate 10000/day pool)
        # and must not exhaust the search budget. resolve() reports
        # searches_used; allow_search=False makes it skip the search
        # branch instead of spending quota it may not have.
        # Reserve: a channel that was playing (or whose live just ended)
        # may search up to the full daily limit, because that search is
        # the program-switch recovery. A channel with no known live may
        # only search while attempts are below the waiting cap, so a set
        # of permanently-waiting trial channels cannot burn the budget
        # early in the UTC day and leave a later switch with no search
        # (the 2026-12-12 empty-snapshot failure mode).
        priority = active or bool(old.get("ended_video"))
        # Pace /live probes inside a refresh_many() cycle (see
        # discovery_limit). A waiting channel past the budget defers
        # to the next cycle instead of falling through to the search
        # branch, which would burn the waiting cap in catalog order
        # again. Priority (program switch) and explicit candidate
        # hints never defer.
        if (not priority and not candidate_ids
                and self._discovery_budget is not None
                and (self._discovery_budget <= 0
                     or (self._discovery_deadline is not None
                         and now > self._discovery_deadline))):
            # Retry inside the next publish cycle (~5 min), not in
            # 10: with 87 waiting and a 40-probe budget, a 600s
            # deferral made the tail wait two cycles per round
            # (46 probe_deferred per cycle on 2026-12-21 night).
            result = {"state": "waiting", "reason": "probe_deferred",
                      "retry_seconds": 240}
            if old.get("ended_video"):
                result["ended_video"] = old["ended_video"]
            if old.get("last_discovery_at") is not None:
                result["last_discovery_at"] = old["last_discovery_at"]
            result["next_check"] = now + result["retry_seconds"]
            self.data["channels"][key] = result
            self.save()
            return result
        if self._discovery_budget is not None and not priority:
            self._discovery_budget -= 1
        search_cap = self.limit if priority else self.waiting_limit
        paced = (not priority
                 and self._waiting_searches_cycle is not None
                 and self._waiting_searches_cycle
                 >= self.waiting_searches_per_cycle)
        result = resolve(channel, old.get("video_id"), candidate_ids=candidate_ids,
                         excluded_ids=[old["ended_video"]] if old.get("ended_video") else [],
                         allow_search=self.data["attempts"] < search_cap
                         and not paced,
                         prefetched_candidates=prefetched_candidates,
                         discovery_diag=discovery_diag)
        searches_used = result.pop("searches_used", 0)
        if searches_used:
            self.data["attempts"] += searches_used
            if not priority and self._waiting_searches_cycle is not None:
                self._waiting_searches_cycle += searches_used
            result["last_search_at"] = now
            self.save()
        elif old.get("last_search_at") is not None:
            # Keep the rotation stamp: refresh_many() orders waiting
            # channels by it, so dropping it would send a channel that
            # already searched back to the head of the queue.
            result.setdefault("last_search_at", old["last_search_at"])
        # Rotation stamps: refresh_many() probes the channel waiting
        # longest since its last discovery first, so no channel can
        # starve at the tail of the catalog order (the 2026-12-21
        # Mundo 2 backlog). A playing channel keeps its stamp; only
        # a discovery attempt moves it.
        if not active or old.get("ended_video"):
            result["last_discovery_at"] = now
        elif old.get("last_discovery_at") is not None:
            result["last_discovery_at"] = old["last_discovery_at"]
        if old.get("ended_video") and result["state"] not in ("playing", "switch"):
            result["ended_video"] = old["ended_video"]
        if result["state"] in ("playing", "switch") and result.get("video_id"):
            result["verified_at"] = now
        elif result["state"] == "unknown" and old.get("state") in ("playing", "switch") and old.get("video_id"):
            # API error (e.g. quota 403): keep the known live and its
            # original verified_at. Exporter drops it after 1h if it
            # cannot be revalidated, and recovery needs no search.
            result = {"state": old["state"], "video_id": old["video_id"],
                      "verified_at": old.get("verified_at"), "retry_seconds": 900}
            for stamp in ("last_discovery_at", "last_search_at"):
                if old.get(stamp) is not None:
                    result[stamp] = old[stamp]
            if result["verified_at"] is None:
                result.pop("verified_at")
        else:
            result.pop("verified_at", None)
        result["next_check"] = now + (min(self.interval, 3600)
                if result["state"] in ("playing", "switch")
                else result.get("retry_seconds", 3600))
        self.data["channels"][key] = result
        self.save()
        return result



    def refresh_many(self, channels):
        """Refresh many channels, batching known-live revalidation.

        videos.list accepts up to 50 ids per call for 1 quota unit, so
        revalidating every playing channel individually would waste the
        non-search pool once the catalog passes ~69 YouTube channels
        (69 * 144 cycles > 10000/day). Due active channels are inspected
        in batches of 50; one still eligible only gets a fresh
        verified_at. Anything else (ended live, waiting channel, new
        channel) goes through refresh(), so search budgeting and the
        program-switch reserve behave exactly as before.
        """
        now = time.time()
        due = []
        for channel in channels:
            y = channel.get("youtube", {})
            key = y.get("cache_key") or y.get("channel_id")
            old = self.data["channels"].get(key, {}) if key else {}
            verified = old.get("verified_at", 0)
            if (old.get("state") in ("playing", "switch") and old.get("video_id")
                    and isinstance(verified, (int, float))
                    and now - verified >= min(self.interval, 1800)):
                due.append((channel, key, old))
        handled = {}
        # handled is keyed by cache key, but two entries may share a
        # channel_id with distinct cache_keys; results below are
        # assembled per channel, so keying by cache key is exact.
        if due:
            try:
                videos = {}
                ids = [old["video_id"] for _, _, old in due]
                for start in range(0, len(ids), 50):
                    for video in inspect(ids[start:start + 50]):
                        videos[video.get("id")] = video
            except (OSError, ValueError, KeyError):
                # API error: keep known lives and their verified_at (the
                # exporter drops them after 1h if this persists) instead
                # of falling back to one call per channel during an outage.
                videos = None
            if videos is not None:
                for channel, key, old in due:
                    video = videos.get(old["video_id"])
                    if video and choose([video], channel) == old["video_id"]:
                        old["verified_at"] = now
                        old["next_check"] = now + min(self.interval, 3600)
                        self.data["channels"][key] = old
                        handled[key] = old
                if handled:
                    self.save()
            else:
                for channel, key, old in due:
                    handled[key] = old
        # Process the rest oldest-discovery first (never probed =
        # oldest), program switches ahead of plain waiting, so both
        # the probe budget and any search fallback rotate fairly
        # instead of always serving the head of the catalog. Results
        # stay aligned with the input order.
        def order(item):
            index, channel = item
            y = channel.get("youtube", {})
            key = y.get("cache_key") or y.get("channel_id")
            old = self.data["channels"].get(key, {}) if key else {}
            priority = (old.get("state") in ("playing", "switch")
                        or bool(old.get("ended_video")))
            stamp = old.get("last_discovery_at")
            searched = old.get("last_search_at")
            return (0 if priority else 1,
                    stamp if isinstance(stamp, (int, float)) else 0,
                    searched if isinstance(searched, (int, float)) else 0,
                    index)
        # Parallel discovery prefetch: every due waiting channel is
        # probed in this cycle (8 concurrent, oldest first), so a
        # backlog clears in one cycle instead of rotating 40 at a
        # time while probed channels sleep. Candidates are verified
        # by the Data API inside refresh()/resolve() as before.
        prefetched = {}
        due_waiting = []
        for index, channel in sorted(enumerate(channels), key=order):
            y = channel.get("youtube", {})
            key = y.get("cache_key") or y.get("channel_id")
            if not key or key in handled or not y.get("identity_verified"):
                continue
            old = self.data["channels"].get(key, {})
            if old.get("state") in ("playing", "switch") or old.get("ended_video"):
                continue
            stale_wait = (not old.get("video_id")
                          and (not isinstance(old.get("last_discovery_at"),
                                              (int, float))
                               or not old.get("reason")))
            if now < old.get("next_check", 0) and not stale_wait:
                continue
            due_waiting.append((key, y["channel_id"]))
        if due_waiting:
            from concurrent.futures import ThreadPoolExecutor
            batch = due_waiting[:self.discovery_limit]
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = {key: pool.submit(discover_candidates, cid)
                           for key, cid in batch}
                for key, future in futures.items():
                    try:
                        prefetched[key] = future.result(timeout=180)
                    except Exception:
                        prefetched[key] = ([], "discovery_timeout")
        results = [None] * len(channels)
        self._waiting_searches_cycle = 0
        self._discovery_budget = self.discovery_limit
        # Wall-clock guard so a cycle of slow page probes cannot eat
        # the workflow timeout; the rest defer to the next cycle.
        self._discovery_deadline = now + 240
        try:
            for index, channel in sorted(enumerate(channels), key=order):
                y = channel.get("youtube", {})
                key = y.get("cache_key") or y.get("channel_id")
                if key in handled:
                    results[index] = handled[key]
                elif key in prefetched:
                    ids, diag = prefetched[key]
                    results[index] = self.refresh(
                        channel, prefetched_candidates=ids,
                        discovery_diag=diag)
                else:
                    results[index] = self.refresh(channel)
        finally:
            self._waiting_searches_cycle = None
            self._discovery_budget = None
            self._discovery_deadline = None
        return results
