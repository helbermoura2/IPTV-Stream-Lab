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
    # inside the 10000/day non-search pool).
    # Discovery of a live with no known video_id now reads the
    # channel's public /live page first (no search quota; candidate
    # verified by videos.list, at most ~95 waiting channels probed
    # hourly = ~2280 units/day worst case, still inside the pool),
    # paced at 40 probes/cycle, oldest-waiting first. Search is only
    # the fallback when the page names no eligible live.
    # Quota account redone 2026-12-21 (the old 70/40 caps starved
    # the 89 new Mundo 2 channels: the 40 waiting searches were
    # already spent by old waiting channels retrying hourly before
    # the expansion landed, and zero new lives were verified all
    # day): search bucket is 100 calls/day; internal limit 85 keeps
    # a 15-call margin, waiting channels may use 60, and 25 stay
    # reserved for program switches of channels that were playing
    # (which also get the /live probe first, so the reserve is a
    # second line, not the only one).
    cache = LiveCache(interval=600, daily_search_limit=85,
                      waiting_search_limit=60)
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

