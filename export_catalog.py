"""Export public catalog without publishing unreviewed streams or artwork."""
import json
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
    verification = source.get("catalog_trial", {})
    return (verification.get("enabled") is True
            and verification.get("video_codec") == "h264"
            and verification.get("audio_codec") == "aac"
            and urlparse(url).path.lower().endswith(".m3u8"))

def build(channels):
    entries=[]
    seen=set()
    for c in channels:
        key=c["country"]+":"+c["name"]
        if key in seen:
            raise ValueError("Duplicate channel: "+key)
        seen.add(key)
        logo=c.get("logo",{})
        y=c.get("youtube",{})
        entries.append({"id":key,"name":c["name"],"country":c["country"],
            "logo_url":logo.get("url") if logo.get("status")=="approved" and logo.get("redistribution_approved") is True and https(logo.get("url")) else None,
            "youtube_channel_id":y.get("channel_id") if y.get("official_review_status")=="approved" and (y.get("br_playback_verified") is True or y.get("catalog_trial",{}).get("enabled") is True) else None,
            "fallbacks":[s["url"] for s in c.get("sources",[]) if publishable_stream(s)],
            "live_only":True})
    return {"schema_version":1,"generated_at":datetime.now(timezone.utc).isoformat(),"channels":entries}

def main():
    data=build(json.loads(Path("channels.json").read_text()))
    root=Path("reports")
    root.mkdir(exist_ok=True)
    (root/"remote-catalog.json").write_text(json.dumps(data,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
