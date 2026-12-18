"""Publish only currently verified YouTube live IDs from the central cache.

The Android client must never receive a YouTube Data API key. This snapshot
contains IDs only; it does not assert that an unverified channel is playable.

Each live entry also carries youtube_live_url, the channel's /live page.
The client uses it as the recovery fallback when the cached video ends
and no replacement video is known yet (see docs/recovery-wiring.md).
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")

def build(channels, cache, now=None):
    now = now or datetime.now(timezone.utc)
    output = []
    cached = cache.get("channels", {})
    for channel in channels:
        youtube = channel.get("youtube", {})
        identity = youtube.get("channel_id")
        if not (youtube.get("identity_verified") is True
                and youtube.get("official_review_status") == "approved"
                and (youtube.get("br_playback_verified") is True
                     or youtube.get("catalog_trial", {}).get("enabled") is True)
                and isinstance(identity, str)):
            continue
        # Same key rule as youtube_cache.LiveCache.refresh: an entry with
        # its own cache_key (second live of one channel) reads its own
        # resolution, never the sibling entry's.
        state = cached.get(youtube.get("cache_key") or identity, {})
        video = state.get("video_id")
        if (state.get("state") not in ("playing", "switch")
                or not isinstance(video, str) or not VIDEO_ID.fullmatch(video)):
            continue
        # A cached ID is not proof of a currently active live; only publish
        # when the last successful API verification is recent enough.
        checked = state.get("verified_at")
        if not isinstance(checked, (int, float)) or now.timestamp() - checked > 3600 or checked > now.timestamp() + 60:
            continue
        output.append({"id": channel["country"] + ":" + channel["name"],
                       "youtube_channel_id": identity,
                       "youtube_live_url": "https://www.youtube.com/channel/" + identity + "/live",
                       "video_id": video,
                       "verified_at": datetime.fromtimestamp(checked, timezone.utc).isoformat()})
    return {"schema_version": 1, "generated_at": now.isoformat(), "lives": output}

def main():
    channels = json.loads(Path("channels.json").read_text(encoding="utf-8"))
    path = Path("reports/youtube-cache.json")
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    output = build(channels, cache)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/youtube-live-status.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
