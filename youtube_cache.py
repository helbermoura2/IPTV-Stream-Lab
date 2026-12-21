"""Single-writer central cache; run on a backend, never ship API keys in APK."""
import json
import time
import os
from pathlib import Path
from youtube_resolver import choose, inspect, resolve

class LiveCache:
    def __init__(self, path="reports/youtube-cache.json", interval=86400,
                 daily_search_limit=70, waiting_search_limit=None):
        self.path = Path(path)
        self.interval = interval
        self.limit = daily_search_limit
        # Searches for a channel with no known live stop at this lower cap;
        # the rest of the daily budget is reserved for a known live that
        # ended (program switch), which is the search that must not fail.
        self.waiting_limit = (daily_search_limit if waiting_search_limit is None
                              else waiting_search_limit)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {"channels": {}, "day": "", "attempts": 0}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2))
        os.replace(tmp, self.path)

    def refresh(self, channel, ended_video=None, candidate_ids=()):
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
        if now < old.get("next_check", 0):
            return old
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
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
        search_cap = self.limit if priority else self.waiting_limit
        result = resolve(channel, old.get("video_id"), candidate_ids=candidate_ids,
                         excluded_ids=[old["ended_video"]] if old.get("ended_video") else [],
                         allow_search=self.data["attempts"] < search_cap)
        searches_used = result.pop("searches_used", 0)
        if searches_used:
            self.data["attempts"] += searches_used
            self.save()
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
        results = []
        for channel in channels:
            y = channel.get("youtube", {})
            key = y.get("cache_key") or y.get("channel_id")
            results.append(handled[key] if key in handled else self.refresh(channel))
        return results
