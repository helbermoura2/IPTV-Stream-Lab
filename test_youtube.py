import unittest
from unittest.mock import patch
from youtube_resolver import resolve, eligible
from playback_policy import select_playback

CHANNEL = {"youtube":{"channel_id":"official","identity_verified":True},"sources":[]}
OLD="aaaaaaaaaaa"
NEW="bbbbbbbbbbb"
def video(id, ended=False, owner="official"):
    return {"id":id,"snippet":{"channelId":owner,"liveBroadcastContent":"live","title":"News"},"status":{"embeddable":True,"privacyStatus":"public"},"liveStreamingDetails":{"actualStartTime":"start",**({"actualEndTime":"end"} if ended else {})}}

class RecoveryTests(unittest.TestCase):
    def test_ended_rejected(self):
        self.assertFalse(eligible(video(OLD,True),"official"))
    def test_wrong_owner_rejected(self):
        self.assertFalse(eligible(video(NEW,owner="other"),"official"))
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_replacement(self, api, inspect):
        inspect.side_effect=lambda ids:[video(i) for i in ids]
        api.return_value={"items":[{"id":{"videoId":OLD}},{"id":{"videoId":NEW}}]}
        result=resolve(CHANNEL,OLD,excluded_ids=[OLD])
        self.assertEqual(result["video_id"],NEW)
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_hint_avoids_search(self,api,inspect):
        inspect.return_value=[video(NEW)]
        self.assertEqual(resolve(CHANNEL,candidate_ids=[NEW])["video_id"],NEW)
        api.assert_not_called()
    def test_fallback(self):
        url="https://example.org/live.m3u8"
        channel={**CHANNEL,"sources":[{"url":url,"authorized":True,"distribution_status":"approved"}]}
        self.assertEqual(select_playback(channel,{"state":"waiting"},[url])["type"],"iptv")
        self.assertEqual(select_playback(channel,{"state":"waiting"})["type"],"waiting")

if __name__=="__main__":
    unittest.main()
