"""Export public catalog without publishing unreviewed streams or artwork."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

def https(value):
    return isinstance(value,str) and urlparse(value).scheme=="https" and bool(urlparse(value).hostname)

def publishable_stream(source):
    url = source.get("url")
    if not https(url):
        return False
    if (source.get("authorized") is True and source.get("distribution_status") == "approved"
            and source.get("br_playback_verified") is True):
        return True
    # Playback verified on the owner's TV in Brazil supersedes the trial:
    # confirming a channel removes catalog_trial, and that must not drop
    # its signal from the catalog (SIC Noticias, 2026-12-11).
    if (source.get("br_playback_verified") is True
            and urlparse(url).path.lower().endswith(".m3u8")):
        return True
    verification = source.get("catalog_trial", {})
    return (verification.get("enabled") is True
            and verification.get("video_codec") == "h264"
            and verification.get("audio_codec") == "aac"
            and urlparse(url).path.lower().endswith(".m3u8"))

def resolved_key(channel, source):
    return channel["country"] + ":" + channel["name"] + "|" + source.get("url", "")

def resolved_fallback_ok(source, url):
    """True only for a fresh tokenized URL from the configured resolver.

    Mirrors hls_token_resolver.extract_stream_url: provider host suffix,
    configured stream marker, .m3u8 path and rotating k/exp token. The
    static URL without a token is a VOD placeholder and never qualifies,
    so an offline build (no resolved URLs) legitimately exports no
    fallback for resolver sources while a snapshot-published catalog
    carries the fresh resolved one (NPY/Telefuturo).
    """
    resolver = source.get("resolver") or {}
    if resolver.get("type") != "desdeparaguay_player":
        return False
    if not https(url):
        return False
    parsed = urlparse(url)
    host = parsed.hostname or ""
    suffix = resolver.get("allowed_host_suffix", ".desdeparaguay.net")
    marker = resolver.get("stream_marker", "")
    if host == "sesion.desdeparaguay.net" or not host.endswith(suffix):
        return False
    if not marker or marker not in parsed.path:
        return False
    if not parsed.path.lower().endswith(".m3u8"):
        return False
    query = parse_qs(parsed.query)
    return bool(query.get("k")) and bool(query.get("exp")) and query["exp"][0].isdigit()

def fallbacks(channel, resolved_urls):
    urls=[]
    for source in channel.get("sources", []):
        if not publishable_stream(source):
            continue
        if source.get("resolver"):
            # Tokenized streams are only published with a fresh URL resolved
            # at snapshot time; the static URL is a VOD placeholder.
            url=(resolved_urls or {}).get(resolved_key(channel, source))
            if resolved_fallback_ok(source, url):
                urls.append(url)
        else:
            urls.append(source["url"])
    return urls

# Must match the id pattern Mosaico TV's NewsCatalog parser accepts;
# an id outside it (e.g. "PE:Latina Noticias 24/7", slash) made the app
# reject the whole catalog and every international channel vanished
# from the TV (SIC Noticias report, 2026-12-14).
APP_ID_PATTERN = re.compile(r"^[A-Z]{2}:[A-Za-z0-9À-ÿ .+_-]{1,120}$")

# "TV Aberta" trial (2026-12-24): emissoras abertas brasileiras sem
# sinal HLS/YouTube oficial publicável entram só pela página oficial
# da própria emissora (Globoplay, Band, +SBT, RecordPlus, RedeTV! no
# portal UOL, TV Gazeta, Cultura Play, TV Brasil/EBC), aberta pelo
# app em WebView. Restream pirata e HLS vazado nunca entram: a URL
# exportada é uma destas oito páginas exatas, conferidas na fonte
# oficial em 2026-12-24, e qualquer outra é recusada em vez de
# entrar em silêncio. TV Cultura mantém o HLS oficial já publicado
# e a página é reserva; TV Brasil mantém o YouTube oficial e a
# página EBC é reserva.
OFFICIAL_PAGE_URLS = frozenset({
    "https://globoplay.globo.com/",
    "https://www.band.com.br/ao-vivo",
    "https://mais.sbt.com.br/",
    "https://recordplus.com/",
    "https://www.redetv.uol.com.br/aovivo",
    "https://www.tvgazeta.com.br/aovivo/",
    "https://culturaplay.tvcultura.com.br/",
    "https://tvbrasil.ebc.com.br/webtv",
})

def official_page_url(channel, collection):
    url = channel.get("official_page_url")
    if url is None:
        return None
    if collection != "tv-aberta":
        raise ValueError("official_page_url outside tv-aberta: "
                         + channel["country"] + ":" + channel["name"])
    if url not in OFFICIAL_PAGE_URLS:
        raise ValueError("Official page not allowlisted: " + str(url))
    return url

def build(channels, resolved_urls=None):
    entries=[]
    seen=set()
    for c in channels:
        key=c["country"]+":"+c["name"]
        if not APP_ID_PATTERN.match(key):
            raise ValueError("Channel id the app cannot parse: "+key)
        if key in seen:
            raise ValueError("Duplicate channel: "+key)
        seen.add(key)
        logo=c.get("logo",{})
        y=c.get("youtube",{})
        # "Mundo 2" (2026-12-21): canais da expansão vivem numa
        # lista separada no app, sem misturar com as listas por
        # país/internacionais; só os favoritos misturam. A marca
        # viaja no catálogo exportado; valor desconhecido não
        # entra em silêncio.
        collection = c.get("collection")
        if collection not in (None, "mundo-2", "tv-aberta"):
            raise ValueError("Unknown collection: " + str(collection))
        page = official_page_url(c, collection)
        entries.append({"id":key,"name":c["name"],"country":c["country"],
            **({"collection":collection} if collection else {}),
            **({"official_page_url":page} if page else {}),
            "logo_url":logo.get("url") if logo.get("status")=="approved" and logo.get("redistribution_approved") is True and https(logo.get("url")) else None,
            "youtube_channel_id":y.get("channel_id") if y.get("official_review_status")=="approved" and (y.get("br_playback_verified") is True or y.get("catalog_trial",{}).get("enabled") is True) else None,
            "fallbacks":fallbacks(c, resolved_urls),
            "live_only":True})
        dailymotion = c.get("dailymotion", {})
        if (key == "PE:Panamericana Televisión" and dailymotion.get("video_id") == "xa50i1c"
                and dailymotion.get("catalog_trial") is True):
            entries[-1]["dailymotion_video_id"] = dailymotion["video_id"]
    return {"schema_version":1,"generated_at":datetime.now(timezone.utc).isoformat(),"channels":entries}

def main():
    channels=json.loads(Path("channels.json").read_text())
    from hls_token_resolver import resolve_source
    resolved={}
    for channel in channels:
        for source in channel.get("sources", []):
            if source.get("resolver") and publishable_stream(source):
                url=resolve_source(source)
                label=channel["country"]+":"+channel["name"]
                print("Token resolver", label, "ok" if url else "FAILED (no fallback this cycle)")
                if url:
                    resolved[resolved_key(channel, source)]=url
    data=build(channels, resolved)
    root=Path("reports")
    root.mkdir(exist_ok=True)
    (root/"remote-catalog.json").write_text(json.dumps(data,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
