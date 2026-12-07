"""Aggregate timestamped validation snapshots; not continuous playback uptime."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

def main():
    root=Path("reports")
    path=root/"youtube-history.json"
    now=datetime.now(timezone.utc)
    history=json.loads(path.read_text()) if path.exists() else []
    rows=json.loads((root/"youtube-validation.json").read_text())
    history.append({"at":now.isoformat(),"channels":rows})
    history=[s for s in history if datetime.fromisoformat(s["at"])>=now-timedelta(hours=72)]
    summary={}
    for snapshot in history:
        for row in snapshot["channels"]:
            key=row["country"]+"/"+row["channel"]
            entry=summary.setdefault(key,{"available":0,"waiting":0,"unknown":0,"changes":0,"last_video":None})
            result=row.get("resolution",{})
            state=result.get("state")
            if state in ("playing","switch") and result.get("video_id"):
                entry["available"]+=1
                vid=result["video_id"]
                if entry["last_video"] and entry["last_video"]!=vid:
                    entry["changes"]+=1
                entry["last_video"]=vid
            elif state=="waiting":
                entry["waiting"]+=1
            else:
                entry["unknown"]+=1
    path.write_text(json.dumps(history,indent=2,ensure_ascii=False))
    (root/"youtube-stability.json").write_text(json.dumps({"window_hours":72,"samples":len(history),"first_sample":history[0]["at"],"last_sample":history[-1]["at"],"continuous_playback_verified":False,"channels":summary},indent=2,ensure_ascii=False))

if __name__=="__main__":
    main()
