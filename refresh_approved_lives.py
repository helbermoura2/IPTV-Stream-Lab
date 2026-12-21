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
    # probed in parallel for every due waiting channel in one
    # cycle (mobile /live, then InnerTube live badges when the
    # page names nothing -- in Actions the mobile page alone kept
    # returning page_none for channels the VM probe resolved).
    # Search is only
    # the fallback when the page names no eligible live.
    # Quota account redone 2026-12-21 night with the log as
    # evidence (waiting 87, probe_deferred 46,
    # page_none+search_unavailable 28,
    # page_ineligible+search_unavailable 12, search attempts 63,
    # Mundo 2 lives only 5 -> 7): the search bucket is 100
    # search.list calls/day resetting at midnight Pacific Time
    # (Google quota calculator), and the cache now counts attempts
    # on the Pacific date. Attempts 63 had already passed the
    # waiting cap of 60, so every waiting channel's search was
    # unavailable by design while 22 calls sat in the program-switch
    # reserve. Program switches also probe the /live page first, so
    # the reserve is a second line: internal limit 90 (10-call
    # margin under the bucket), waiting channels may use 65, and 25
    # stay reserved. With the mobile /live probe naming a candidate
    # for ~50 of the 89 Mundo 2 channels, search demand is the
    # page-none tail, not the whole backlog.
    cache = LiveCache(interval=600, daily_search_limit=90,
                      waiting_search_limit=65)
    approved = [c for c in channels if
                c.get("youtube", {}).get("identity_verified") is True
                and c["youtube"].get("official_review_status") == "approved"
                and (c["youtube"].get("br_playback_verified") is True
                     or c["youtube"].get("catalog_trial", {}).get("enabled") is True)]
    results = cache.refresh_many(approved)
    for channel, result in zip(approved, results):
        # Reason per channel: on 2026-12-21 the Mundo 2 tail stayed
        # waiting for hours with only "waiting" in the log, so nobody
        # could tell page failure from ineligibility from search cap.
        print(channel["country"], channel["name"],
              result.get("state", "unknown"), result.get("reason", "-"))
    print("Approved channels checked:", len(approved))
    from collections import Counter
    print("Reasons:", dict(Counter(
        r.get("reason", "-") for r in results)))
    print("Search attempts today:", cache.data.get("attempts"))
    # One-line summary so a cycle that discovers nothing is visible
    # in the workflow log at a glance (2026-12-21: the first cycle
    # after the /live discovery fix published zero Mundo 2 lives
    # and only a full snapshot diff showed it).
    playing = [c for c, r in zip(approved, results)
               if r.get("state") in ("playing", "switch")]
    mundo2 = [c for c in playing if c.get("collection") == "mundo-2"]
    waiting = sum(1 for r in results if r.get("state") == "waiting")
    print("Live verified:", len(playing), "| Mundo 2 live:", len(mundo2),
          "| waiting:", waiting)

if __name__ == "__main__":
    main()

