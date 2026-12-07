"""Collect published Skywall evidence without treating it as playback validation."""
import datetime
import json
import pathlib
import re
import urllib.request
from html.parser import HTMLParser
from skywall_hints import extract

URL = "https://getskywall.app/es/data/live-on-youtube/"

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data.strip())

def main():
    with urllib.request.urlopen(URL, timeout=25) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("Unexpected page size")
    page = Page()
    html = raw.decode("utf-8")
    page.feed(html)
    hints = extract(html)
    text = " ".join(page.parts)
    if "Skywall" not in text or "163" not in text and "capturas" not in text:
        raise ValueError("Unexpected source format")
    date = re.search(r"Actualizado:\s*(\d{4}-\d{2}-\d{2})", text)
    channels = json.loads(pathlib.Path("channels.json").read_text())
    results = []
    for channel in channels:
        name = channel["name"]
        matches = re.findall(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I)
        results.append({"channel":name,"mentioned":bool(matches),
                        "status":"manual_identity_review_required",
                        "br_playback_verified":False})
    pathlib.Path("reports").mkdir(exist_ok=True)
    pathlib.Path("reports/skywall.json").write_text(json.dumps({
        "source":URL,"attribution":"Skywall","license":"CC BY 4.0",
        "published_update":date.group(1) if date else None,
        "retrieved_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "candidate_video_ids":hints,"results":results},ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
