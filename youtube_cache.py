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
        key = channel["youtube"]["channel_id"]
        if not key:
            return {"state": "identity_pending"}
        old = self.data["channels"].get(key, {})
        current = old.get("video_id")
        ended = bool(ended_video and ended_video == current)
        if ended and old.get("state") in ("playing", "switch"):
            old = {"state": "waiting", "ended_video": current, "next_check": 0}
            self.data["channels"][key] = old
            self.save()
        # Live playback snapshots expire after one hour. Revalidate active
        # streams before claiming they are still live, even with a 24h search
        # interval configured for discovery.
        active = old.get("state") in ("playing", "switch")
        verified = old.get("verified_at", 0)
        if active and (not isinstance(verified, (int, float))
                       or now - verified >= 3600):
            old["next_check"] = 0
        if now < old.get("next_check", 0):
            return old
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if self.data["day"] != day:
            self.data.update(day=day, attempts=0)
        if self.data["attempts"] >= self.limit:
            # Preserve a waiting state in the shared cache, not a stale
            # "playing" record that a snapshot exporter could publish.
            result = {"state": "quota_wait", "next_check": now + 3600}
            self.data["channels"][key] = result
            self.save()
            return result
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
        else:
            result.pop("verified_at", None)
        result["next_check"] = now + (min(self.interval, 3600)
                if result["state"] in ("playing", "switch")
                else result.get("retry_seconds", 3600))
        self.data["channels"][key] = result
        self.save()
        return result
