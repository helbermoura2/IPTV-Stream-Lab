"""Backend controller for a player adapter. No API keys in clients."""
from threading import RLock
from youtube_cache import LiveCache
from playback_policy import select_playback

class RecoveryController:
    def __init__(self, channels, cache=None):
        self.channels = {(c["country"], c["name"]): c for c in channels}
        self.cache = cache if cache is not None else LiveCache()
        self.lock = RLock()

    def instruction(self, country, name, *, ended_video=None,
                    candidate_ids=(), validated_urls=()):
        channel = self.channels[(country, name)]
        with self.lock:
            resolution = self.cache.refresh(channel, ended_video=ended_video,
                                            candidate_ids=candidate_ids)
            command = select_playback(channel, resolution, validated_urls)
        return {"country": country, "channel": name, **command}

    def on_ended(self, country, name, video_id, **kwargs):
        if not video_id:
            raise ValueError("Ended video ID required")
        return self.instruction(country, name, ended_video=video_id, **kwargs)
