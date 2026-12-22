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
import urllib.error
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

def _page_diag(final_url, html):
    """Why a /live page named no live: consent/bot wall vs not live.

    From a datacenter IP (GitHub Actions) the mobile page can land
    on the consent wall or the anti-bot check, whose markup names
    no live at all. Recording that as a plain page_none made the
    2026-12-21 night backlog undiagnosable: the VM probe named a
    candidate for 51 of 89 Mundo 2 channels, Actions kept yielding
    page_none+search_unavailable and +1 live per cycle.
    """
    url = (final_url or "").lower()
    text = (html or "").lower()
    if "consent" in url or "before you continue" in text:
        return "page_consent"
    if ("unusual traffic" in text or "not a robot" in text
            or "captcha" in text):
        return "page_bot"
    return "page_no_anchor"

def _mobile_live_candidate(channel_id):
    request = urllib.request.Request(
        "https://m.youtube.com/channel/" + channel_id
        + "/live?hl=pt-BR&gl=BR",
        headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14; "
                               "Pixel 8) AppleWebKit/537.36 (KHTML, "
                               "like Gecko) Chrome/126.0 Mobile "
                               "Safari/537.36",
                 "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5",
                 "Cookie": "CONSENT=YES+cb.20240101-00-p0.en+FX+1; "
                           "SOCS=CAI"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            html = response.read(2_000_000).decode("utf-8", "ignore")
            found = parse_live_page(response.geturl(), html)
            if found:
                return [found], "mobile_live"
            return [], _page_diag(response.geturl(), html)
    except urllib.error.HTTPError as error:
        return [], "page_http_%d" % error.code
    except (OSError, ValueError):
        return [], "page_error"

def parse_innertube_live(text):
    """Live video ids named by a channel browse response.

    Only lockups carrying the live thumbnail badge count; the
    badge's animationActivationTargetId is the video id. Measured
    2026-12-21 night on the 89 Mundo 2 channels: 28 channels
    named a live this way (several with 2-3 simultaneous lives,
    all returned so the Data API batch can choose the longest
    on air). A bare videoId in the browse payload is a VOD or a
    recommendation and never counts.
    """
    ids = re.findall(
        r'"badgeStyle":"THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE",'
        r'"animationActivationTargetId":"(' + _VIDEO_ID + r')"',
        text or "")
    return list(dict.fromkeys(ids))

def _innertube_candidates(channel_id):
    body = json.dumps({"context": {"client": {
        "clientName": "WEB", "clientVersion": "2.20240101.00.00",
        "hl": "pt-BR", "gl": "BR"}}, "browseId": channel_id}).encode()
    request = urllib.request.Request(
        "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false",
        headers={"Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0"}, data=body)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read(4_000_000).decode("utf-8", "ignore")
            ids = parse_innertube_live(text)
            if ids:
                return ids, "innertube_live"
            return [], _page_diag(response.geturl(), text).replace(
                "page_", "innertube_").replace(
                "innertube_no_anchor", "innertube_none")
    except urllib.error.HTTPError as error:
        return [], "innertube_http_%d" % error.code
    except (OSError, ValueError):
        return [], "innertube_error"

def _desktop_live_candidate(channel_id):
    """Desktop /live canonical anchor, third no-quota route.

    Audit of the 113 Mundo 2 channels on 2026-12-21 night: of the
    62 YouTube channels waiting, mobile+InnerTube named a candidate
    for 28 (all upcoming/ended on verification -- truly off air)
    and nothing for 34; the desktop page named the next scheduled
    live for 4 of those 34 (La Red, UCV TV, RTVC Noticias, Euronews
    Portugues) that mobile missed. Only the main-video anchors in
    parse_live_page count, never the recommendation heuristic.
    """
    request = urllib.request.Request(
        "https://www.youtube.com/channel/" + channel_id
        + "/live?hl=pt-BR&gl=BR",
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/126.0 Safari/537.36",
                 "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5",
                 "Cookie": "CONSENT=YES+cb.20240101-00-p0.en+FX+1; "
                           "SOCS=CAI"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            html = response.read(2_000_000).decode("utf-8", "ignore")
            found = parse_live_page(response.geturl(), html)
            if found:
                return [found], "desktop_live"
            return [], _page_diag(response.geturl(), html).replace(
                "page_", "desktop_")
    except urllib.error.HTTPError as error:
        return [], "desktop_http_%d" % error.code
    except (OSError, ValueError):
        return [], "desktop_error"

def discover_candidates(channel_id):
    """Current live candidates without search quota, plus diagnosis.

    Two independent no-quota routes: the mobile /live page first
    (51/89 Mundo 2 candidates measured on the VM, half the size
    of desktop, canonical = watch URL exactly when live), then
    the InnerTube channel browse live badges (28/89, including
    simultaneous lives the /live page cannot name). In GitHub
    Actions the mobile page alone kept returning page_none for
    channels the VM probe resolved, so a single route is a
    single point of failure against the datacenter-IP walls;
    the second route only runs when the first names nothing.
    Candidates are never trusted: the caller verifies them in
    one batched videos.list call before publishing. RSS/uploads
    feeds are NOT a route: measured 2026-12-21, the channel feed
    named the ongoing live for only 2 of 19 known lives -- an
    ongoing live enters the uploads feed only after it ends.
    """
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id or ""):
        return [], "identity_pending"
    ids, diag = _mobile_live_candidate(channel_id)
    if ids:
        return ids, diag
    more, diag2 = _innertube_candidates(channel_id)
    if more:
        return more, diag + "+" + diag2
    more, diag3 = _desktop_live_candidate(channel_id)
    if more:
        return more, diag + "+" + diag2 + "+" + diag3
    return [], diag + "+" + diag2 + "+" + diag3

def discover_live_id(channel_id):
    ids, _ = discover_candidates(channel_id)
    return ids[0] if ids else None

def resolve(channel, previous=None, candidate_ids=(), excluded_ids=(),
            allow_search=True, allow_discovery=True,
            prefetched_candidates=None, discovery_diag=None):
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
        candidates = []
        if prefetched_candidates is not None:
            # refresh_many() probed every due waiting channel in
            # parallel before this loop; probing again here would
            # double the requests and re-serialize the backlog.
            candidates = [i for i in prefetched_candidates
                          if i not in excluded_ids]
            reason = discovery_diag or "page_none"
        elif allow_discovery:
            found_ids, reason = discover_candidates(y["channel_id"])
            candidates = [i for i in found_ids
                          if i not in excluded_ids]
        if candidates:
            videos = inspect(candidates[:50])
            found = choose(videos, channel)
            if found:
                return {"state": "switch" if previous != found else "playing",
                        "video_id": found, "source": "live_page",
                        "searches_used": 0, "reason": "page_live"}
            if videos:
                why = ineligibility_reason(videos[0], y["channel_id"])
                if why is None:
                    why = "title_rule"
                reason = "page_ineligible:" + why
                if why in ("region_blocked", "not_public",
                           "title_rule"):
                    return {"state": "waiting", "retry_seconds": 3600,
                            "searches_used": 0, "reason": reason}
            else:
                reason = "page_candidate_missing"
        if not allow_search:
            # Transient (daily cap or per-cycle pacing): retry soon so
            # the page probe runs again next cycles instead of the
            # channel sleeping a full hour behind a quota gate.
            # 240s, not 600: the publish cycle is ~5 minutes, so a
            # waiting channel whose program just started is picked
            # up on the next cycle instead of sitting in AGUARDANDO
            # LIVE for up to two cycles (2026-12-21 audit: 62 of 89
            # Mundo 2 YouTube channels waiting, all truly off air or
            # upcoming -- the only stuck part was start detection).
            return {"state": "waiting", "retry_seconds": 240,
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
        return {"state": "waiting", "retry_seconds": 600,
                "searches_used": 1, "reason": reason + "+search_none"}
    except (OSError, ValueError, KeyError):
        return {"state": "unknown", "video_id": previous,
                "retry_seconds": 3600, "reason": "api_error"}
