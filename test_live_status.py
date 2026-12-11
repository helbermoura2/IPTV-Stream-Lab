import unittest
from datetime import datetime, timezone
from export_live_status import build

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
IDENTITY = "UC" + "a" * 22

def channel(approved=True):
    return {"country": "AR", "name": "Teste", "youtube": {
        "channel_id": IDENTITY, "identity_verified": True,
        "official_review_status": "approved" if approved else "pending",
        "br_playback_verified": True}}

class LiveStatusTests(unittest.TestCase):
    def test_recent_verified_live(self):
        cache = {"channels": {IDENTITY: {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": NOW.timestamp() - 60}}}
        result = build([channel()], cache, NOW)
        self.assertEqual(result["lives"][0]["id"], "AR:Teste")
        self.assertEqual(result["lives"][0]["video_id"], "abcdefghijk")
        self.assertEqual(result["lives"][0]["youtube_live_url"],
                         "https://www.youtube.com/channel/" + IDENTITY + "/live")

    def test_rejects_stale_or_unapproved(self):
        cache = {"channels": {IDENTITY: {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": NOW.timestamp() - 7200}}}
        self.assertEqual(build([channel()], cache, NOW)["lives"], [])
        cache["channels"][IDENTITY]["verified_at"] = NOW.timestamp()
        self.assertEqual(build([channel(False)], cache, NOW)["lives"], [])

    def test_rejects_unverified_cache(self):
        cache = {"channels": {IDENTITY: {
            "state": "waiting", "video_id": "abcdefghijk",
            "verified_at": NOW.timestamp()}}}
        self.assertEqual(build([channel()], cache, NOW)["lives"], [])
        cache["channels"][IDENTITY]["state"] = "playing"
        cache["channels"][IDENTITY]["video_id"] = "not-a-video-id"
        self.assertEqual(build([channel()], cache, NOW)["lives"], [])

    def test_catalog_trial_publishes_before_br_verification(self):
        trial = channel()
        trial["youtube"]["br_playback_verified"] = False
        trial["youtube"]["catalog_trial"] = {"enabled": True}
        cache = {"channels": {IDENTITY: {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": NOW.timestamp() - 60}}}
        self.assertEqual(build([trial], cache, NOW)["lives"][0]["id"], "AR:Teste")
        # Without the trial flag, unverified BR playback stays unpublished.
        trial["youtube"]["catalog_trial"] = {"enabled": False}
        self.assertEqual(build([trial], cache, NOW)["lives"], [])

if __name__ == "__main__":
    unittest.main()
