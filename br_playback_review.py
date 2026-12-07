"""Generate a manual Brazil playback review; API eligibility is not playback proof."""
import json
from pathlib import Path

def main():
    root=Path("reports")
    rows=json.loads((root/"youtube-validation.json").read_text())
    results=[]
    for row in rows:
        resolution=row.get("resolution",{})
        vid=resolution.get("video_id")
        eligible=resolution.get("state") in ("playing","switch") and bool(vid)
        results.append({
            "country":row["country"],"channel":row["channel"],
            "api_state":resolution.get("state","unknown"),
            "youtube_title":row.get("youtube_title"),
            "identity_review_required":True,
            "candidate_video_id":vid if eligible else None,
            "official_embed_url":"https://www.youtube.com/embed/"+vid if eligible else None,
            "review":{"physical_country":"BR","without_vpn":None,"without_login":None,
                      "embedded_playback":None,"live_confirmed":None,
                      "observed_resolution":None,"observed_at":None},
            "br_playback_verified":False
        })
    (root/"br-playback-review.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
