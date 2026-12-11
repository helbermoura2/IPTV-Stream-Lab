"""Resolve fresh tokenized HLS URLs from official broadcaster players.

Some Paraguayan broadcasters (NPY, Telefuturo) serve their official HLS
through the desdeparaguay.net provider with a rotating ``k``/``exp`` token
embedded in the player page. The static URL without a token returns a VOD
placeholder, so the catalog must never publish it. At snapshot time this
resolver fetches the official player page, extracts the current tokenized
URL for the configured stream, and verifies the manifest is a live stream
(not the placeholder) before the URL reaches the catalog.

Only URLs on the provider host with the configured stream marker are
accepted. Any failure returns None and the channel is published without a
fallback for that cycle instead of publishing a dead/placeholder URL.
"""
import re
import urllib.request
from urllib.parse import parse_qs, urlparse

URL_RE = re.compile(r"https://[^\s\"'<>]+")
PLACEHOLDER_HOST = "sesion.desdeparaguay.net"
USER_AGENT = ("Mozilla/5.0 (Linux; Android TV 12) AppleWebKit/537.36 "
              "Chrome/120 Safari/537.36")


def extract_stream_url(player_html, stream_marker, allowed_host_suffix):
    """Return the tokenized HLS URL for stream_marker, or None."""
    for candidate in URL_RE.findall(player_html or ""):
        candidate = candidate.replace("&amp;", "&").rstrip(").,;")
        parsed = urlparse(candidate)
        host = parsed.hostname or ""
        if host == PLACEHOLDER_HOST:
            continue
        if not host.endswith(allowed_host_suffix):
            continue
        if stream_marker not in parsed.path:
            continue
        if not parsed.path.lower().endswith(".m3u8"):
            continue
        query = parse_qs(parsed.query)
        if not query.get("k") or not query.get("exp"):
            continue
        return candidate
    return None


def manifest_is_live(manifest_text):
    """True when the manifest is a live stream, not the VOD placeholder."""
    if not manifest_text or "#EXTM3U" not in manifest_text:
        return False
    if PLACEHOLDER_HOST in manifest_text:
        return False
    if "#EXT-X-PLAYLIST-TYPE:VOD" in manifest_text:
        return False
    return ("#EXT-X-STREAM-INF" in manifest_text
            or "#EXTINF" in manifest_text)


def _fetch(url, timeout=20):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(600000).decode("utf-8", "ignore")


def resolve_source(source, fetch=None):
    """Resolve one catalog source; return fresh URL or None on any failure."""
    resolver = source.get("resolver") or {}
    if resolver.get("type") != "desdeparaguay_player":
        return None
    player_url = resolver.get("player_url", "")
    marker = resolver.get("stream_marker", "")
    suffix = resolver.get("allowed_host_suffix", ".desdeparaguay.net")
    if not player_url.startswith("https://") or not marker:
        return None
    fetch = fetch or _fetch
    try:
        url = extract_stream_url(fetch(player_url), marker, suffix)
        if not url:
            return None
        if not manifest_is_live(fetch(url)):
            return None
        return url
    except Exception:
        return None
