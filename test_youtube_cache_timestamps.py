import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from youtube_cache import LiveCache

CHANNEL = {"youtube": {"channel_id": "UC" + "a" * 22}}

class LiveCacheTimestampTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = LiveCache(path=str(Path(self.tmp.name) / "cache.json"), interval=86400)

    @patch("youtube_cache.time.time", return_value=200000)
    @patch("youtube_cache.resolve", return_value={"state": "playing", "video_id": "abcdefghijk"})
    def test_success_records_verification_and_hourly_check(self, resolver, clock):
        result = self.cache.refresh(CHANNEL)
        self.assertEqual(result["verified_at"], 200000)
        self.assertEqual(result["next_check"], 203600)

    @patch("youtube_cache.time.time", return_value=200000)
    @patch("youtube_cache.resolve", return_value={"state": "waiting", "retry_seconds": 3600})
    def test_waiting_has_no_verification(self, resolver, clock):
        result = self.cache.refresh(CHANNEL)
        self.assertNotIn("verified_at", result)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve", return_value={"state": "waiting"})
    def test_stale_live_is_revalidated(self, resolver, clock):
        self.cache.data["channels"][CHANNEL["youtube"]["channel_id"]] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 286400}
        result = self.cache.refresh(CHANNEL)
        resolver.assert_called_once()
        self.assertNotIn("verified_at", result)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve")
    def test_quota_exhaustion_invalidates_old_live(self, resolver, clock):
        key = CHANNEL["youtube"]["channel_id"]
        self.cache.data.update(day="1970-01-03", attempts=self.cache.limit)
        self.cache.data["channels"][key] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 286400}
        result = self.cache.refresh(CHANNEL)
        self.assertEqual(result["state"], "quota_wait")
        self.assertNotIn("video_id", self.cache.data["channels"][key])
        self.assertNotIn("verified_at", self.cache.data["channels"][key])
        resolver.assert_not_called()

if __name__ == "__main__":
    unittest.main()
