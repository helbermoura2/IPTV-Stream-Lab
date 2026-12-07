"""YouTube Data API live discovery. Run with YOUTUBE_API_KEY.
Search is quota-expensive; cache results and only search on recovery.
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

def eligible(video, channel_id, country="BR"):
    snippet = video.get("snippet", {})
    status = video.get("status", {})
    details = video.get("liveStreamingDetails", {})
    region = video.get("contentDetails", {}).get("regionRestriction", {})
    return (snippet.get("channelId") == channel_id
            and snippet.get("liveBroadcastContent") == "live"
            and bool(details.get("actualStartTime"))
            and not details.get("actualEndTime")
            and status.get("embeddable") is True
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
    candidates = [v for v in videos if eligible(v, y["channel_id"])]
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

def resolve(channel, previous=None, candidate_ids=(), excluded_ids=(), allow_search=True):
    """Return a player instruction; caller handles retries and player errors.

    Only the search branch spends daily search budget. The result reports
    searches_used (1 when a search call ran, 0 otherwise) so the cache can
    count searches instead of every refresh. With allow_search=False the
    search branch is skipped and the channel waits instead of spending
    quota it may not have.
    """
    y = channel["youtube"]
    if not y.get("identity_verified") or not y.get("channel_id"):
        return {"state": "identity_pending"}
    try:
        if previous and previous not in excluded_ids and any(eligible(v, y["channel_id"]) for v in inspect([previous])):
            return {"state": "playing", "video_id": previous}
        hinted = choose(inspect([i for i in candidate_ids if i not in excluded_ids][:50]), channel)
        if hinted:
            return {"state": "switch", "video_id": hinted, "source": "validated_hint"}
        if not allow_search:
            return {"state": "waiting", "retry_seconds": 3600, "searches_used": 0}
        found = api("search", part="snippet", channelId=y["channel_id"],
                    eventType="live", type="video", videoEmbeddable="true",
                    regionCode="BR", maxResults=50)
        ids = [i.get("id", {}).get("videoId") for i in found.get("items", [])]
        replacement = choose(inspect([i for i in ids if i not in excluded_ids]), channel)
        if replacement:
            return {"state": "switch" if previous != replacement else "playing",
                    "video_id": replacement, "searches_used": 1}
        return {"state": "waiting", "retry_seconds": 3600, "searches_used": 1}
    except (OSError, ValueError, KeyError):
        return {"state": "unknown", "video_id": previous, "retry_seconds": 3600}
