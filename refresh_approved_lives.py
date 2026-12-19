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
    # 10-minute cycle: a playing live is revalidated with videos.list
    # (1 unit; 18 approved channels * 144 cycles = 2592/day worst case,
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
    for channel in approved:
        result = cache.refresh(channel)
        print(channel["country"], channel["name"], result.get("state", "unknown"))
    print("Approved channels checked:", len(approved))

if __name__ == "__main__":
    main()

