"""Extract explicit video links only; resolver must validate ownership and live status."""
from html.parser import HTMLParser
from urllib.parse import urlparse, parse_qs
import re

def video_id(url):
    p=urlparse(url)
    if p.scheme != "https":
        return None
    if p.hostname in ("www.youtube.com","youtube.com","m.youtube.com"):
        value=parse_qs(p.query).get("v",[""])[0] if p.path=="/watch" else p.path.split("/")[-1] if p.path.startswith(("/live/","/embed/")) else ""
    elif p.hostname=="youtu.be":
        value=p.path.strip("/")
    else:
        return None
    return value if re.fullmatch(r"[A-Za-z0-9_-]{11}",value) else None

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key in ("href","src") and value:
                candidate=video_id(value)
                if candidate:
                    self.ids.add(candidate)

def extract(html):
    parser=Links()
    parser.feed(html)
    return sorted(parser.ids)
