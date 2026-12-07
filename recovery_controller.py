"""Backend controller for a player adapter. No API keys in clients."""
from threading import RLock
import json
from pathlib import Path
from datetime import datetime, timezone

def skywall_candidates(path='reports/skywall.json'):
    try:
        data = json.loads(Path(path).read_text())
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(data['retrieved_at'])).total_seconds()
        if not 0 <= age <= 86400:
            return ()
        return tuple(data.get('candidate_video_ids', []))[:50]
    except (OSError, ValueError, KeyError, TypeError):
        return ()

from youtube_cache import LiveCache
from playback_policy import select_playback

class RecoveryController:
    def __init__(self, channels, cache=None):
        self.channels = {(c["country"], c["name"]): c for c in channels}
        self.cache = cache if cache is not None else LiveCache()
        self.lock = RLock()

    def instruction(self, country, name, *, ended_video=None,
                    candidate_ids=None, validated_urls=()):
        channel = self.channels[(country, name)]
        if candidate_ids is None:
            candidate_ids = skywall_candidates()
        with self.lock:
            resolution = self.cache.refresh(channel, ended_video=ended_video,
                                            candidate_ids=candidate_ids)
            command = select_playback(channel, resolution, validated_urls)
        return {"country": country, "channel": name, **command}

    def on_ended(self, country, name, video_id, **kwargs):
        if not video_id:
            raise ValueError("Ended video ID required")
        return self.instruction(country, name, ended_video=video_id, **kwargs)
