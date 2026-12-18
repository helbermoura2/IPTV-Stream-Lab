"""Single-writer central cache; run on a backend, never ship API keys in APK."""
import json
import time
import os
from pathlib import Path
from youtube_resolver import resolve

class LiveCache:
    def __init__(self, path="reports/youtube-cache.json", interval=86400, daily_search_limit=70):
        self.path = Path(path)
        self.interval = interval
        self.limit = daily_search_limit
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
        # verification is 30 minutes old, so a published snapshot still
        # leaves room for publishing and for the TV to fetch it in time.
        # Revalidation of a known live uses videos.list (1 quota unit),
        # not search, so an hourly publish stays cheap.
        active = old.get("state") in ("playing", "switch")
        verified = old.get("verified_at", 0)
        if active and (not isinstance(verified, (int, float))
                       or now - verified >= 1800):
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
        # (100 quota units each). Revalidating a known live video uses
        # videos.list (1 unit) and must not exhaust the budget, otherwise
        # an hourly publish schedule would wipe the cache every day once
        # the old per-refresh counter hit the limit. resolve() reports
        # searches_used; allow_search=False makes it skip the search
        # branch instead of spending quota it may not have.
        result = resolve(channel, old.get("video_id"), candidate_ids=candidate_ids,
                         excluded_ids=[old["ended_video"]] if old.get("ended_video") else [],
                         allow_search=self.data["attempts"] < self.limit)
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
