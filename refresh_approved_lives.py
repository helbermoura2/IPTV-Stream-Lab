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
    cache = LiveCache(interval=3600, daily_search_limit=70)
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
