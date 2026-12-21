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

Embeddability: a channel may flag youtube.nocookie_embed=true when its lives
report embeddable=false in the API but still play through the
privacy-enhanced embed host (youtube-nocookie.com) inside a page. Verified
for T13's 24/7 signal (h5efji0_wtQ) on Skywall on 2026-12-07: the standard
embed errors (153) while the nocookie iframe plays. For flagged channels the
search does not filter by embeddability and eligible() skips the embeddable
requirement; every other check still applies, and the app must load the
player from the nocookie host for those channels.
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

def eligible(video, channel_id, country="BR", *, require_embeddable=True):
    snippet = video.get("snippet", {})
    status = video.get("status", {})
    details = video.get("liveStreamingDetails", {})
    region = video.get("contentDetails", {}).get("regionRestriction", {})
    return (snippet.get("channelId") == channel_id
            and snippet.get("liveBroadcastContent") == "live"
            and bool(details.get("actualStartTime"))
            and not details.get("actualEndTime")
            and (status.get("embeddable") is True or not require_embeddable)
            and status.get("privacyStatus") == "public"
            and country not in region.get("blocked", [])
            and ("allowed" not in region or country in region["allowed"]))

def inspect(ids):
    ids = [i for i in ids if re.fullmatch(r"[A-Za-z0-9_-]{11}", i or "")]
    if not ids:
        return []
    return api("videos", part="snippet,status,liveStreamingDetails,contentDetails", id=",".join(ids)).get("items", [])

def _start_time(video):
    return video.get("liveStreamingDetails", {}).get("actualStartTime", "")

def choose(videos, channel):
    y = channel["youtube"]
    # Only channels flagged nocookie_embed skip the embeddable requirement
    # (see module docstring); every other channel keeps the strict check.
    require_embeddable = not y.get("nocookie_embed")
    candidates = [v for v in videos
                  if eligible(v, y["channel_id"],
                              require_embeddable=require_embeddable)]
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

    When the channel is live the page redirects to the watch URL or
    canonicalizes to it; when it is not, the canonical stays on the
    channel/streams page and any videoId in the markup belongs to a
    VOD or a recommendation, so only a watch canonical/og:url, a
    watch final URL, or a videoId sitting next to an explicit
    "isLive":true counts as a candidate. The caller still verifies
    the candidate through the Data API before publishing it.
    """
    query = urllib.parse.parse_qs(urllib.parse.urlparse(final_url or "").query)
    for value in query.get("v", []):
        if re.fullmatch(_VIDEO_ID, value):
            return value
    for pattern in (
            r'<link[^>]+rel="canonical"[^>]+href="https://www\.youtube\.com/watch\?v=(' + _VIDEO_ID + r')"',
            r'<meta[^>]+property="og:url"[^>]+content="https://www\.youtube\.com/watch\?v=(' + _VIDEO_ID + r')"'):
        match = re.search(pattern, html or "")
        if match:
            return match.group(1)
    for match in re.finditer(r'"videoId":"(' + _VIDEO_ID + r')"', html or ""):
        window = html[max(0, match.start() - 600):match.end() + 600]
        if '"isLive":true' in window or '"isLiveNow":true' in window:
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
    request = urllib.request.Request(
        "https://www.youtube.com/channel/" + channel_id + "/live",
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/126.0 Safari/537.36",
                 "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            html = response.read(1_500_000).decode("utf-8", "ignore")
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
        return {"state": "identity_pending"}
    require_embeddable = not y.get("nocookie_embed")
    try:
        if previous and previous not in excluded_ids and choose(inspect([previous]), channel):
            return {"state": "playing", "video_id": previous}
        hinted = choose(inspect([i for i in candidate_ids if i not in excluded_ids][:50]), channel)
        if hinted:
            return {"state": "switch", "video_id": hinted, "source": "validated_hint"}
        if allow_discovery:
            candidate = discover_live_id(y["channel_id"])
            if candidate and candidate not in excluded_ids:
                found = choose(inspect([candidate]), channel)
                if found:
                    return {"state": "switch" if previous != found else "playing",
                            "video_id": found, "source": "live_page",
                            "searches_used": 0}
            # No candidate, or the page's live is ineligible here
            # (sibling title, embeddable, region): the budgeted search
            # below is still the fallback that can find another live.
        if not allow_search:
            return {"state": "waiting", "retry_seconds": 3600, "searches_used": 0}
        # A nocookie channel's lives report embeddable=false, so the search
        # must not filter them out either; choose() applies the relaxed
        # eligibility only to the flagged channel.
        found = api("search", part="snippet", channelId=y["channel_id"],
                    eventType="live", type="video",
                    videoEmbeddable="true" if require_embeddable else "any",
                    regionCode="BR", maxResults=50)
        ids = [i.get("id", {}).get("videoId") for i in found.get("items", [])]
        replacement = choose(inspect([i for i in ids if i not in excluded_ids]), channel)
        if replacement:
            return {"state": "switch" if previous != replacement else "playing",
                    "video_id": replacement, "searches_used": 1}
        return {"state": "waiting", "retry_seconds": 3600, "searches_used": 1}
    except (OSError, ValueError, KeyError):
        return {"state": "unknown", "video_id": previous, "retry_seconds": 3600}
