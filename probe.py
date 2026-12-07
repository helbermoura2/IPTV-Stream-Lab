import json, subprocess, datetime, pathlib
from urllib.parse import urlparse

def run(args, timeout):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)

def diagnostic(stderr):
    t = stderr.lower()
    for pattern, label in [
        ("403", "http_403"), ("404", "http_404"), ("451", "http_451"),
        ("401", "http_401"), ("429", "http_429"), ("503", "http_503"),
        ("failed to resolve", "dns"), ("name or service not known", "dns"),
        ("timed out", "timeout"), ("certificate", "tls"),
        ("invalid data", "invalid_media"), ("connection refused", "connection_refused")]:
        if pattern in t:
            return label
    return "unknown"

def probe(url):
    if urlparse(url).scheme != "https":
        return {"status": "unsupported"}
    try:
        p = run(["ffprobe","-v","error","-rw_timeout","10000000","-show_streams","-show_format","-of","json",url], 30)
        if p.returncode:
            return {"status":"probe_failed","diagnostic":diagnostic(p.stderr)}
        data = json.loads(p.stdout)
        video = next((s for s in data.get("streams",[]) if s["codec_type"]=="video"), None)
        audio = next((s for s in data.get("streams",[]) if s["codec_type"]=="audio"), None)
        if not video or not audio:
            return {"status":"missing_av"}
        d = run(["ffmpeg","-v","error","-xerror","-rw_timeout","10000000","-i",url,"-map","0:v:0","-map","0:a:0","-t","5","-f","null","-"],45)
        return {"status":"passed" if d.returncode==0 else "decode_failed","diagnostic":diagnostic(d.stderr) if d.returncode else None,"width":video.get("width"),"height":video.get("height"),"codec":video.get("codec_name"),"fps":video.get("avg_frame_rate"),"bitrate":video.get("bit_rate"),"audio":audio.get("codec_name")}
    except subprocess.TimeoutExpired:
        return {"status":"inconclusive","diagnostic":"timeout"}
    except (ValueError, OSError):
        return {"status":"inconclusive"}

def main():
    results=[]
    for channel in json.loads(pathlib.Path("channels.json").read_text()):
        sources=[s for s in channel["sources"] if s.get("authorized") is True or (s.get("review")=="pending" and s.get("reference") and urlparse(s["url"]).scheme=="https")]
        checks = [{"url":s["url"],"distribution_approved":s.get("authorized") is True,**probe(s["url"])} for s in sources]
        pending = sum(s.get("authorized") is not True for s in channel["sources"])
        results.append({"channel":channel["name"],"country":channel["country"],"status":"technical_pass" if any(s["status"]=="passed" for s in checks) else "no_pass" if checks else "pending_review" if pending else "missing_source","pending_candidates":pending,"tested_count":len(checks),"approved_pass_count":sum(s["distribution_approved"] and s["status"]=="passed" for s in checks),"sources":checks})
    pathlib.Path("reports").mkdir(exist_ok=True)
    pathlib.Path("reports/latest.json").write_text(json.dumps({"timestamp":datetime.datetime.now(datetime.timezone.utc).isoformat(),"results":results},indent=2,ensure_ascii=False))
if __name__=="__main__":
    main()
