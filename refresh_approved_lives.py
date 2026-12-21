"""Refresh approved YouTube channels for a review-only live snapshot.

Runs server-side with YOUTUBE_API_KEY. Never places credentials in output.
"""
import json
import os
from pathlib import Path
from youtube_cache import LiveCache

def main():
    if not os.environ.get("YOUTUBE_API_KEY"):
        raise SystemExit("YOUTUBE_API_KEY secret required")
    channels = json.loads(Path("channels.json").read_text(encoding="utf-8"))
    # 10-minute cycle: playing lives are revalidated with batched
    # videos.list calls (50 ids per unit; 107 approved channels after
    # the 2026-12-21 expansion = 3 units/cycle = 432/day worst case,
    # inside the 10000/day non-search pool). Searches stay capped at
    # 70/day of the 100/day search bucket, and channels with no known
    # live stop searching at 40/day so 30 searches remain reserved for
    # program switches of channels that were playing.
    cache = LiveCache(interval=600, daily_search_limit=70,
                      waiting_search_limit=40)
    approved = [c for c in channels if
                c.get("youtube", {}).get("identity_verified") is True
                and c["youtube"].get("official_review_status") == "approved"
                and (c["youtube"].get("br_playback_verified") is True
                     or c["youtube"].get("catalog_trial", {}).get("enabled") is True)]
    for channel, result in zip(approved, cache.refresh_many(approved)):
        print(channel["country"], channel["name"], result.get("state", "unknown"))
    print("Approved channels checked:", len(approved))

if __name__ == "__main__":
    main()

