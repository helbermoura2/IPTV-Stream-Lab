"""Manual validation using the official YouTube API; no playback claims."""
import json
from pathlib import Path
from youtube_resolver import api, resolve

def main():
    channels=json.loads(Path("channels.json").read_text())
    ids=[c["youtube"]["channel_id"] for c in channels if c["youtube"].get("channel_id")]
    identities={}
    for start in range(0,len(ids),50):
        for item in api("channels",part="snippet",id=",".join(ids[start:start+50])).get("items",[]):
            identities[item["id"]]=item["snippet"]
    results=[]
    logos=[]
    for c in channels[:10]:
        y=c["youtube"]
        snippet=identities.get(y.get("channel_id"),{})
        title=snippet.get("title")
        thumbnails=snippet.get("thumbnails",{})
        candidate=next((thumbnails[k] for k in ("high","medium","default") if thumbnails.get(k,{}).get("url")),None)
        logos.append({"country":c["country"],"channel":c["name"],"youtube_channel_id":y.get("channel_id"),"youtube_title":title,"candidate":candidate,"source":"YouTube channels API","status":"pending_official_review","redistribution_approved":False})
        row={"channel":c["name"],"country":c["country"],"youtube_title":title,
             "identity_review_required":True,"br_playback_verified":False}
        if title:
            row["resolution"]=resolve(c)
        else:
            row["resolution"]={"state":"identity_not_found"}
        results.append(row)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/youtube-validation.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
    Path("reports/logo-candidates.json").write_text(json.dumps(logos,ensure_ascii=False,indent=2))
    print(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
