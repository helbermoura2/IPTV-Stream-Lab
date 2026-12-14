"""Export public catalog without publishing unreviewed streams or artwork."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse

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

def fallbacks(channel, resolved_urls):
    urls=[]
    for source in channel.get("sources", []):
        if not publishable_stream(source):
            continue
        if source.get("resolver"):
            # Tokenized streams are only published with a fresh URL resolved
            # at snapshot time; the static URL is a VOD placeholder.
            url=(resolved_urls or {}).get(resolved_key(channel, source))
            if https(url) and urlparse(url).path.lower().endswith(".m3u8"):
                urls.append(url)
        else:
            urls.append(source["url"])
    return urls

# Must match the id pattern Mosaico TV's NewsCatalog parser accepts;
# an id outside it (e.g. "PE:Latina Noticias 24/7", slash) made the app
# reject the whole catalog and every international channel vanished
# from the TV (SIC Noticias report, 2026-12-14).
APP_ID_PATTERN = re.compile(r"^[A-Z]{2}:[A-Za-z0-9À-ÿ .+_-]{1,120}$")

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
        entries.append({"id":key,"name":c["name"],"country":c["country"],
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
