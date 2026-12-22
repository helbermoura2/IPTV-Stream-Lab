import unittest
from unittest.mock import patch
from youtube_resolver import resolve, eligible, choose, parse_live_page, parse_innertube_live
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
    def test_live_page_names_current_live(self):
        # Live: /live redirects to the watch URL or canonicalizes to it.
        self.assertEqual(parse_live_page(
            "https://www.youtube.com/watch?v=" + NEW, ""), NEW)
        self.assertEqual(parse_live_page(
            "https://www.youtube.com/channel/official/live",
            '<link rel="canonical" href="https://www.youtube.com/watch?v=' + NEW + '">'), NEW)
        self.assertEqual(parse_live_page(
            "https://m.youtube.com/channel/official/live",
            '{"currentVideoEndpoint":{"clickTrackingParams":"x",'
            '"commandMetadata":{"webCommandMetadata":'
            '{"url":"/watch?v=' + NEW + '"}}}}'), NEW)
        self.assertEqual(parse_live_page(
            "https://m.youtube.com/channel/official/live",
            '{"videoDetails":{"videoId":"' + NEW + '","isLive":true}}'),
            NEW)
        # Not live: canonical stays on the channel and a VOD videoId
        # in the markup is not a candidate.
        self.assertIsNone(parse_live_page(
            "https://www.youtube.com/channel/official/streams",
            '<link rel="canonical" href="https://www.youtube.com/channel/official/streams">'
            '{"videoId":"' + OLD + '","isLiveContent":true}'))
        # A recommendation's live sitting near "isLive":true is not
        # the channel's live: on 2026-12-21 this heuristic resolved
        # Azteca Noticias to El Tiempo's live and Multimedios to
        # Milenio's, both rejected as wrong_channel after burning
        # the search fallback.
        self.assertIsNone(parse_live_page(
            "https://www.youtube.com/channel/official/live",
            '<link rel="canonical" href="undefined">'
            '{"videoId":"' + OLD + '","isLive":true}'))
    @patch("youtube_resolver.discover_candidates", return_value=([NEW],"mobile_live"))
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_discovery_avoids_search(self, api, inspect, discover):
        # The 2026-12-21 Mundo 2 backlog: discovery must not spend
        # the search bucket, and the page candidate is verified
        # through the Data API before it is published.
        inspect.side_effect=lambda ids:[video(i) for i in ids]
        result=resolve(CHANNEL)
        self.assertEqual(result["video_id"],NEW)
        self.assertEqual(result["source"],"live_page")
        self.assertEqual(result["searches_used"],0)
        api.assert_not_called()
    @patch("youtube_resolver.discover_candidates", return_value=([OLD],"mobile_live"))
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_ineligible_discovery_falls_back_to_search(self, api, inspect, discover):
        inspect.side_effect=lambda ids:[video(i, ended=(i==OLD)) for i in ids]
        api.return_value={"items":[{"id":{"videoId":NEW}}]}
        result=resolve(CHANNEL)
        self.assertEqual(result["video_id"],NEW)
        self.assertEqual(result["searches_used"],1)
    def test_non_embeddable_live_is_eligible(self):
        # Since beta135 Mosaico plays YouTube lives through the MeeTube
        # engine/page, not the official embed: embeddable=false must
        # not reject a live (2026-12-21 Mundo 2 tail: 45 page
        # candidates, 5 published, no reason recorded).
        v=video(NEW); v["status"]["embeddable"]=False
        self.assertTrue(eligible(v,"official"))
        self.assertEqual(choose([v],CHANNEL),NEW)
    @patch("youtube_resolver.discover_candidates", return_value=([OLD],"mobile_live"))
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_region_blocked_page_live_skips_search(self, api, inspect, discover):
        # The channel's own live is geo-blocked for BR: searching would
        # burn the daily bucket to rediscover it and starve the tail.
        blocked=video(OLD)
        blocked["contentDetails"]={"regionRestriction":{"blocked":["BR"]}}
        inspect.return_value=[blocked]
        result=resolve(CHANNEL)
        self.assertEqual(result["state"],"waiting")
        self.assertEqual(result["searches_used"],0)
        self.assertEqual(result["reason"],"page_ineligible:region_blocked")
        api.assert_not_called()
    @patch("youtube_resolver.discover_candidates", return_value=([],"page_consent+innertube_none"))
    @patch("youtube_resolver.api")
    def test_page_none_search_unavailable_retries_soon(self, api, discover):
        result=resolve(CHANNEL, allow_search=False)
        self.assertEqual(result["state"],"waiting")
        self.assertEqual(result["retry_seconds"],240)
        self.assertEqual(result["reason"],"page_consent+innertube_none+search_unavailable")
        api.assert_not_called()
    @patch("youtube_resolver._desktop_live_candidate", return_value=([NEW],"desktop_live"))
    @patch("youtube_resolver._innertube_candidates", return_value=([],"innertube_none"))
    @patch("youtube_resolver._mobile_live_candidate", return_value=([],"page_no_anchor"))
    def test_desktop_route_is_third_discovery(self, mobile, inner, desktop):
        # 2026-12-21 audit of the 113 Mundo 2 channels: desktop
        # named the next live for 4 waiting channels mobile missed.
        from youtube_resolver import discover_candidates
        ids, diag = discover_candidates("UC" + "a"*22)
        self.assertEqual(ids, [NEW])
        self.assertTrue(diag.endswith("desktop_live"))
    @patch("youtube_resolver.discover_candidates", return_value=([],"page_consent+innertube_none"))
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_search_does_not_filter_embeddable(self, api, inspect, discover):
        inspect.side_effect=lambda ids:[video(i) for i in ids]
        api.return_value={"items":[{"id":{"videoId":NEW}}]}
        result=resolve(CHANNEL)
        self.assertEqual(result["video_id"],NEW)
        self.assertEqual(api.call_args.kwargs["videoEmbeddable"],"any")
    def test_waiting_searches_paced_per_cycle(self):
        # Head of a big waiting queue must not burn the whole daily
        # waiting cap in one cycle; the tail gets searches in later
        # cycles the same day.
        import tempfile
        from pathlib import Path
        from youtube_cache import LiveCache
        channels=[{"country":"BR","name":"C%d"%i,
                   "youtube":{"channel_id":"chan%02d"%i,
                              "identity_verified":True},"sources":[]}
                  for i in range(20)]
        with tempfile.TemporaryDirectory() as directory:
            cache=LiveCache(Path(directory)/"cache.json", interval=600,
                            daily_search_limit=85, waiting_search_limit=60,
                            waiting_searches_per_cycle=5)
            def fake_resolve(channel, previous=None, **kwargs):
                if kwargs.get("allow_search"):
                    return {"state":"waiting","retry_seconds":1800,
                            "searches_used":1,"reason":"search_none"}
                return {"state":"waiting","retry_seconds":600,
                        "searches_used":0,"reason":"search_unavailable"}
            with patch("youtube_cache.resolve", side_effect=fake_resolve):
                results=cache.refresh_many(channels)
            searched=[r for r in results if r.get("last_search_at")]
            self.assertEqual(len(searched),5)
            self.assertEqual(cache.data["attempts"],5)
    def test_innertube_live_badge_candidates(self):
        # Only live-badge lockups count; bare videoIds are VODs or
        # recommendations. Simultaneous lives all come back so the
        # batched Data API verification can choose.
        text=('{"videoId":"'+OLD+'"}'
              '{"badgeStyle":"THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE",'
              '"animationActivationTargetId":"'+NEW+'"}'
              '{"badgeStyle":"THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE",'
              '"animationActivationTargetId":"'+NEW+'"}')
        self.assertEqual(parse_innertube_live(text),[NEW])
        self.assertEqual(parse_innertube_live('{"videoId":"'+OLD+'"}'),[])
    @patch("youtube_resolver.discover_candidates")
    @patch("youtube_resolver.inspect")
    @patch("youtube_resolver.api")
    def test_prefetched_candidates_do_not_reprobe(self, api, inspect, discover):
        inspect.side_effect=lambda ids:[video(i) for i in ids]
        result=resolve(CHANNEL, prefetched_candidates=[NEW],
                       discovery_diag="innertube_live")
        self.assertEqual(result["video_id"],NEW)
        discover.assert_not_called(); api.assert_not_called()
    def test_backlog_probed_in_one_cycle(self):
        # 89 waiting channels must all be probed in one cycle, not
        # rotated 40 at a time while probed ones sleep (+1 live
        # per cycle, 39 probe_deferred, 2026-12-21 night).
        import tempfile
        from pathlib import Path
        from youtube_cache import LiveCache
        channels=[{"country":"BR","name":"C%d"%i,
                   "youtube":{"channel_id":"UC%022d"%i,
                              "identity_verified":True},"sources":[]}
                  for i in range(89)]
        with tempfile.TemporaryDirectory() as directory:
            cache=LiveCache(Path(directory)/"cache.json", interval=600,
                            daily_search_limit=90, waiting_search_limit=65)
            probed=[]
            def fake_discover(cid):
                probed.append(cid); return [], "page_no_anchor+innertube_none"
            def fake_resolve(channel, previous=None, **kwargs):
                self.assertIsNotNone(kwargs.get("prefetched_candidates"))
                return {"state":"waiting","retry_seconds":600,
                        "searches_used":0,"reason":"discovery_none"}
            with patch("youtube_cache.discover_candidates", side_effect=fake_discover), \
                 patch("youtube_cache.resolve", side_effect=fake_resolve):
                results=cache.refresh_many(channels)
            self.assertEqual(len(probed),89)
            self.assertEqual(len(results),89)
            self.assertNotIn("probe_deferred",
                             [r.get("reason") for r in results])
    def test_fallback(self):
        url="https://example.org/live.m3u8"
        channel={**CHANNEL,"sources":[{"url":url,"authorized":True,"distribution_status":"approved"}]}
        self.assertEqual(select_playback(channel,{"state":"waiting"},[url])["type"],"iptv")
        self.assertEqual(select_playback(channel,{"state":"waiting"})["type"],"waiting")

class SameChannelTwoLivesTests(unittest.TestCase):
    # Gaules (live "Gaules 24") and Gaules 1 (the other simultaneous live
    # of the same official channel) share one channel_id on purpose.
    def titled(self, vid, title, start):
        v=video(vid); v["snippet"]["title"]=title
        v["liveStreamingDetails"]["actualStartTime"]=start
        return v
    def test_excluded_title_never_chosen(self):
        videos=[self.titled(OLD,"Gaules 24","2026-12-18T00:00:00Z"),
                self.titled(NEW,"LOBBY DO ALASTRO","2026-12-18T12:00:00Z")]
        gaules1={"youtube":{**CHANNEL["youtube"],"excluded_live_title":"Gaules 24"}}
        self.assertEqual(choose(videos,gaules1),NEW)
        gaules={"youtube":{**CHANNEL["youtube"],"required_live_title":"Gaules 24"}}
        self.assertEqual(choose(videos,gaules),OLD)
        # Only the sibling live on air: Gaules 1 waits, never mirrors it.
        self.assertIsNone(choose(videos[:1],gaules1))
    def test_cache_key_keeps_entries_apart(self):
        import tempfile
        from pathlib import Path
        from youtube_cache import LiveCache
        base={**CHANNEL,"country":"BR","name":"Gaules"}
        second={**CHANNEL,"country":"BR","name":"Gaules 1",
                "youtube":{**CHANNEL["youtube"],"cache_key":"official|Gaules 1"}}
        with tempfile.TemporaryDirectory() as directory:
            cache=LiveCache(Path(directory)/"cache.json")
            with patch("youtube_cache.resolve") as resolver:
                resolver.side_effect=[{"state":"switch","video_id":OLD},
                                      {"state":"switch","video_id":NEW}]
                self.assertEqual(cache.refresh(base)["video_id"],OLD)
                self.assertEqual(cache.refresh(second)["video_id"],NEW)
            data=LiveCache(cache.path).data["channels"]
            self.assertEqual(data["official"]["video_id"],OLD)
            self.assertEqual(data["official|Gaules 1"]["video_id"],NEW)

class ControllerTests(unittest.TestCase):
    def test_recovery_and_shared_cache(self):
        import tempfile
        from pathlib import Path
        from youtube_cache import LiveCache
        from recovery_controller import RecoveryController
        channel={**CHANNEL,"country":"AR","name":"News"}
        with tempfile.TemporaryDirectory() as directory:
            cache=LiveCache(Path(directory)/"cache.json")
            controller=RecoveryController([channel],cache)
            with patch("youtube_cache.resolve") as resolver:
                resolver.side_effect=[{"state":"switch","video_id":OLD},{"state":"switch","video_id":NEW}]
                self.assertEqual(controller.instruction("AR","News")["video_id"],OLD)
                self.assertEqual(controller.on_ended("AR","News",OLD)["video_id"],NEW)
                self.assertEqual(controller.on_ended("AR","News",OLD)["video_id"],NEW)
                self.assertEqual(resolver.call_count,2)
                self.assertEqual(resolver.call_args.kwargs["excluded_ids"],[OLD])
            self.assertEqual(LiveCache(cache.path).data["channels"]["official"]["video_id"],NEW)

    def test_waiting_without_source(self):
        from recovery_controller import RecoveryController
        from unittest.mock import Mock
        cache=Mock()
        cache.refresh.return_value={"state":"waiting","retry_seconds":3600}
        controller=RecoveryController([{**CHANNEL,"country":"AR","name":"News"}],cache)
        self.assertEqual(controller.on_ended("AR","News",OLD)["type"],"waiting")

class SkywallTests(unittest.TestCase):
    def test_extract_links(self):
        from skywall_hints import extract
        html = '<a href="https://www.youtube.com/watch?v=aaaaaaaaaaa">live</a><iframe src="https://youtu.be/bbbbbbbbbbb"></iframe><a href="https://evil.example/watch?v=ccccccccccc">fake</a>'
        self.assertEqual(extract(html), [OLD, NEW])

    def test_expiry(self):
        import tempfile, json
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        from recovery_controller import skywall_candidates
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"skywall.json"
            for hours, expected in [(1,(NEW,)),(25,())]:
                path.write_text(json.dumps({"retrieved_at":(datetime.now(timezone.utc)-timedelta(hours=hours)).isoformat(),"candidate_video_ids":[NEW]}))
                self.assertEqual(skywall_candidates(path),expected)

class MonitorTests(unittest.TestCase):
    def test_history_window_and_changes(self):
        import tempfile, json
        from pathlib import Path
        from datetime import datetime, timezone, timedelta
        from monitor_history import main
        now=datetime.now(timezone.utc)
        def row(state, vid=None):
            return {"country":"AR","channel":"News","resolution":{"state":state,"video_id":vid}}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            history=[{"at":(now-timedelta(hours=h)).isoformat(),"channels":[row(s,v)]} for h,s,v in [(80,"playing",NEW),(48,"playing",OLD),(24,"unknown",None),(1,"waiting",None)]]
            (root/"youtube-history.json").write_text(json.dumps(history))
            (root/"youtube-validation.json").write_text(json.dumps([row("switch",NEW)]))
            with patch("monitor_history.Path",return_value=root):
                main()
            report=json.loads((root/"youtube-stability.json").read_text())
            self.assertEqual(report["samples"],4)
            self.assertFalse(report["continuous_playback_verified"])
            self.assertEqual(report["channels"]["AR/News"],{"available":2,"waiting":1,"unknown":1,"changes":1,"last_video":NEW})

if __name__=="__main__":
    unittest.main()
