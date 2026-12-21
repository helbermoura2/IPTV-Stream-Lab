"""YouTube live discovery. Run with YOUTUBE_API_KEY.
Search is quota-expensive (its own bucket of 100 calls/day), so it is
only the fallback: the primary discovery reads the channel's public
/live page, which redirects to (or canonicalizes) the current live,
and the candidate it names is then verified through the Data API
(videos.list, 1 unit of the 10000/day pool) with the same eligibility
checks as a search result. A candidate from the page is never trusted
on its own. With 107 approved channels (2026-12-21 expansion, 89 of
them new Mundo 2 channels with no known live), search-only discovery
starved: the waiting cap of 40 searches/day was already spent by the
few old waiting channels retrying hourly before the expansion even
landed, so every new channel sat in "aguardando live verificada" for
hours and the tail of the fixed catalog order might never be reached.

Embeddability is NOT an eligibility requirement anymore. It was one while
Mosaico played YouTube channels through the official IFrame embed; since
beta135 (2026-12-21) the official player is gone and every YouTube live
plays through the embedded MeeTube engine (or its page in the anti-bot
emergency), neither of which cares about the embed flag. Keeping the
requirement silently rejected most of the Mundo 2 expansion: 45 of the 89
new channels named a live candidate on their /live page on 2026-12-21
evening, yet only 5 were published, the rest waiting with no reason
recorded anywhere. Region restriction for BR still applies -- a live the
broadcaster geo-blocks for Brazil will not play on the owner's TV either.
Every waiting result now carries a machine-readable "reason" so a stuck
backlog is diagnosable from the workflow log instead of guesswork.
"""
import json
import os
import re
import urllib.parse
import urllib.request

def api(resource, **params):
    params["key"] = os.environ["YOUTUBE_API_KEY"]
    url = "https://www.googleapis.com/youtube/v3/" + resource + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)

def ineligibility_reason(video, channel_id, country="BR"):
    """Why a video cannot be published for this channel, or None.

    Embeddability is deliberately not checked (see module docstring):
    the MeeTube engine/page that plays these lives does not use the
    official embed, so embeddable=false is not a playback blocker.
    """
    snippet = video.get("snippet", {})
    status = video.get("status", {})
    details = video.get("liveStreamingDetails", {})
    region = video.get("contentDetails", {}).get("regionRestriction", {})
    if snippet.get("channelId") != channel_id:
        return "wrong_channel"
    if snippet.get("liveBroadcastContent") != "live":
        return "not_live"
    if not details.get("actualStartTime"):
        return "not_started"
    if details.get("actualEndTime"):
        return "ended"
    if status.get("privacyStatus") != "public":
        return "not_public"
    if country in region.get("blocked", []):
        return "region_blocked"
    if "allowed" in region and country not in region["allowed"]:
        return "region_blocked"
    return None

def eligible(video, channel_id, country="BR", *, require_embeddable=False):
    # require_embeddable is accepted for call-site compatibility and
    # ignored: the embed flag no longer gates playback (module docstring).
    return ineligibility_reason(video, channel_id, country) is None

def inspect(ids):
    ids = [i for i in ids if re.fullmatch(r"[A-Za-z0-9_-]{11}", i or "")]
    if not ids:
        return []
    return api("videos", part="snippet,status,liveStreamingDetails,contentDetails", id=",".join(ids)).get("items", [])

def _start_time(video):
    return video.get("liveStreamingDetails", {}).get("actualStartTime", "")

def choose(videos, channel):
    y = channel["youtube"]
    candidates = [v for v in videos if eligible(v, y["channel_id"])]
    required = y.get("required_live_title", "").casefold()
    if required:
        candidates = [v for v in candidates if required in v["snippet"].get("title", "").casefold()]
    # A second catalog entry for the same channel (Gaules 1 next to the
    # Gaules 24 entry) excludes the sibling entry's live by title, so the
    # two entries never resolve to the same stream.
    excluded = y.get("excluded_live_title", "").casefold()
    if excluded:
        candidates = [v for v in candidates if excluded not in v["snippet"].get("title", "").casefold()]
    preferred = y.get("preferred_live_title", "").casefold()
    if preferred:
        matched = [v for v in candidates if preferred in v["snippet"]["title"].casefold()]
        if matched:
            candidates = matched
    if not candidates:
        return None
    # With several streams active, pick the one on air longest: the 24/7
    # signal always wins over a newscast or event, and the choice stays
    # stable across runs.
    return min(candidates, key=_start_time)["id"]

_VIDEO_ID = r"[A-Za-z0-9_-]{11}"

def parse_live_page(final_url, html):
    """Video id named by a channel /live page, or None.

    Only anchors that name the page's own main video count: a watch
    final URL, a watch canonical/og:url, the currentVideoEndpoint, or
    the player videoDetails. A bare videoId near "isLive":true does
    NOT count: the desktop /live page is a full watch page whose
    recommendations include other channels' lives, and that heuristic
    returned another channel's live on 2026-12-21 (Azteca Noticias
    resolved to El Tiempo's live, Multimedios to Milenio's), which
    then failed eligibility as wrong_channel and burned the search
    fallback. The mobile /live page canonicalizes to the watch URL
    when live and to the channel page when not, so the canonical
    alone separates the two. The caller still verifies the candidate
    through the Data API before publishing it.
    """
    query = urllib.parse.parse_qs(urllib.parse.urlparse(final_url or "").query)
    for value in query.get("v", []):
        if re.fullmatch(_VIDEO_ID, value):
            return value
    for pattern in (
            r'<link[^>]+rel="canonical"[^>]+href="https://www\.youtube\.com/watch\?v=(' + _VIDEO_ID + r')"',
            r'<meta[^>]+property="og:url"[^>]+content="https://www\.youtube\.com/watch\?v=(' + _VIDEO_ID + r')"',
            r'"currentVideoEndpoint":\{.{0,400}?"url":"/watch\?v=(' + _VIDEO_ID + r')"',
            r'"videoDetails":\{"videoId":"(' + _VIDEO_ID + r')"'):
        match = re.search(pattern, html or "")
        if match:
            return match.group(1)
    return None

def discover_live_id(channel_id):
    """Current live candidate from the public /live page, or None.

    No API key and no search quota. Any failure (consent wall,
    anti-bot, timeout, channel not live) returns None and the caller
    falls back to the budgeted search, so this route can only add
    discoveries, never remove one the search would have made.
    """
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id or ""):
        return None
    # Mobile /live page, not desktop: measured 2026-12-21 night on
    # the 89 Mundo 2 channels, mobile named a candidate for 50 and
    # desktop for 46 -- and several desktop candidates were another
    # channel's live picked from the recommendations (see
    # parse_live_page). The mobile page is also half the size
    # (~0.65 MB vs ~1.35 MB), carries only the main videoId, and
    # canonicalizes to the watch URL exactly when the channel is
    # live. In GitHub Actions the desktop probe yielded 28
    # page_none + 12 page_ineligible out of ~41 probed and only
    # 2 new lives; the anchors above are what the mobile page
    # actually serves.
    request = urllib.request.Request(
        "https://m.youtube.com/channel/" + channel_id
        + "/live?hl=pt-BR&gl=BR",
        headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14; "
                               "Pixel 8) AppleWebKit/537.36 (KHTML, "
                               "like Gecko) Chrome/126.0 Mobile "
                               "Safari/537.36",
                 "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5",
                 # Pre-accepted consent cookies: from a datacenter IP
                 # (GitHub Actions) the bare request can land on the
                 # consent wall, whose markup names no live at all and
                 # silently reads as "channel not live".
                 "Cookie": "CONSENT=YES+cb.20240101-00-p0.en+FX+1; "
                           "SOCS=CAI"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            html = response.read(2_000_000).decode("utf-8", "ignore")
            return parse_live_page(response.geturl(), html)
    except (OSError, ValueError):
        return None

def resolve(channel, previous=None, candidate_ids=(), excluded_ids=(),
            allow_search=True, allow_discovery=True):
    """Return a player instruction; caller handles retries and player errors.

    Only the search branch spends daily search budget. The result reports
    searches_used (1 when a search call ran, 0 otherwise) so the cache can
    count searches instead of every refresh. With allow_search=False the
    search branch is skipped and the channel waits instead of spending
    quota it may not have. Discovery through the /live page runs before
    the search and spends no search budget; allow_discovery=False lets
    the cache pace page probes across publish cycles.
    """
    y = channel["youtube"]
    if not y.get("identity_verified") or not y.get("channel_id"):
        return {"state": "identity_pending", "reason": "identity_pending"}
    # Why discovery did not produce a live, for the log/cache. A stuck
    # backlog with no recorded reason is what made the 2026-12-21
    # Mundo 2 tail (89 channels, 5 published) undiagnosable.
    reason = "page_none"
    try:
        if previous and previous not in excluded_ids and choose(inspect([previous]), channel):
            return {"state": "playing", "video_id": previous,
                    "reason": "known_live"}
        hinted = choose(inspect([i for i in candidate_ids if i not in excluded_ids][:50]), channel)
        if hinted:
            return {"state": "switch", "video_id": hinted,
                    "source": "validated_hint", "reason": "hint"}
        if allow_discovery:
            candidate = discover_live_id(y["channel_id"])
            if candidate and candidate not in excluded_ids:
                videos = inspect([candidate])
                found = choose(videos, channel)
                if found:
                    return {"state": "switch" if previous != found else "playing",
                            "video_id": found, "source": "live_page",
                            "searches_used": 0, "reason": "page_live"}
                if videos:
                    why = ineligibility_reason(videos[0], y["channel_id"])
                    if why is None:
                        # Eligible live rejected only by a title rule
                        # (required/excluded sibling live).
                        why = "title_rule"
                    reason = "page_ineligible:" + why
                    if why in ("region_blocked", "not_public",
                               "title_rule"):
                        # The channel's own current live cannot play
                        # here; a search would spend the scarce daily
                        # bucket to rediscover that same live. On
                        # 2026-12-21 the head of the Mundo 2 queue
                        # burned the whole waiting search cap this
                        # way and the tail (incl. BR 24/7 channels)
                        # never got a search at all. Wait for the
                        # next program instead.
                        return {"state": "waiting", "retry_seconds": 3600,
                                "searches_used": 0, "reason": reason}
                    # ended/not_started/not_live/wrong_channel: another
                    # live may be on air, so the search fallback below
                    # is still worth its quota.
                else:
                    reason = "page_candidate_missing"
        if not allow_search:
            # Transient (daily cap or per-cycle pacing): retry soon so
            # the page probe runs again next cycles instead of the
            # channel sleeping a full hour behind a quota gate.
            return {"state": "waiting", "retry_seconds": 600,
                    "searches_used": 0,
                    "reason": reason + "+search_unavailable"}
        # videoEmbeddable=any: the MeeTube engine/page plays
        # embeddable=false lives; filtering them out here was the
        # other half of the Mundo 2 rejection (module docstring).
        found = api("search", part="snippet", channelId=y["channel_id"],
                    eventType="live", type="video",
                    videoEmbeddable="any",
                    regionCode="BR", maxResults=50)
        ids = [i.get("id", {}).get("videoId") for i in found.get("items", [])]
        replacement = choose(inspect([i for i in ids if i not in excluded_ids]), channel)
        if replacement:
            return {"state": "switch" if previous != replacement else "playing",
                    "video_id": replacement, "searches_used": 1,
                    "reason": "search_live"}
        return {"state": "waiting", "retry_seconds": 1800,
                "searches_used": 1, "reason": reason + "+search_none"}
    except (OSError, ValueError, KeyError):
        return {"state": "unknown", "video_id": previous,
                "retry_seconds": 3600, "reason": "api_error"}
