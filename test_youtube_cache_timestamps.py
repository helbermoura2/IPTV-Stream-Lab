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
    @patch("youtube_cache.resolve", return_value={"state": "playing", "video_id": "abcdefghijk", "searches_used": 0})
    def test_quota_exhaustion_revalidates_old_live_without_search(self, resolver, clock):
        key = CHANNEL["youtube"]["channel_id"]
        self.cache.data.update(day="1970-01-03", attempts=self.cache.limit)
        self.cache.data["channels"][key] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 286400}
        result = self.cache.refresh(CHANNEL)
        self.assertEqual(result["state"], "playing")
        self.assertEqual(result["video_id"], "abcdefghijk")
        self.assertEqual(result["verified_at"], 204000)
        # search budget exhausted -> resolve must not search
        self.assertFalse(resolver.call_args.kwargs["allow_search"])

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve", return_value={"state": "playing", "video_id": "abcdefghijk", "searches_used": 0})
    def test_revalidation_does_not_consume_search_budget(self, resolver, clock):
        key = CHANNEL["youtube"]["channel_id"]
        self.cache.data["channels"][key] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 0}
        result = self.cache.refresh(CHANNEL)
        resolver.assert_called_once()
        self.assertEqual(self.cache.data["attempts"], 0)
        self.assertEqual(result["verified_at"], 204000)
        self.assertNotIn("searches_used", self.cache.data["channels"][key])

    @patch("youtube_cache.time.time", return_value=200000)
    @patch("youtube_cache.resolve", return_value={"state": "switch", "video_id": "abcdefghijk", "searches_used": 1})
    def test_search_consumes_budget(self, resolver, clock):
        self.cache.refresh(CHANNEL)
        self.assertEqual(self.cache.data["attempts"], 1)

    @patch("youtube_resolver.api")
    def test_resolve_skips_search_when_not_allowed(self, api):
        from youtube_resolver import resolve
        channel = {"youtube": {"channel_id": "official", "identity_verified": True}}
        result = resolve(channel, allow_search=False)
        api.assert_not_called()
        self.assertEqual(result["state"], "waiting")
        self.assertEqual(result.get("searches_used"), 0)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve", return_value={"state": "unknown", "video_id": "abcdefghijk", "retry_seconds": 3600})
    def test_api_error_preserves_known_live_and_verification(self, resolver, clock):
        key = CHANNEL["youtube"]["channel_id"]
        self.cache.data["channels"][key] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 0}
        result = self.cache.refresh(CHANNEL)
        self.assertEqual(result["state"], "playing")
        self.assertEqual(result["video_id"], "abcdefghijk")
        self.assertEqual(result["verified_at"], 200000)

    @patch("youtube_cache.time.time", return_value=200600)
    @patch("youtube_cache.resolve", return_value={"state": "playing", "video_id": "abcdefghijk", "searches_used": 0})
    def test_active_live_revalidates_at_publish_interval(self, resolver, clock):
        cache = LiveCache(path=str(Path(self.tmp.name) / "cache10.json"),
                          interval=600, daily_search_limit=70,
                          waiting_search_limit=40)
        key = CHANNEL["youtube"]["channel_id"]
        cache.data["channels"][key] = {
            "state": "playing", "video_id": "abcdefghijk",
            "verified_at": 200000, "next_check": 999999}
        result = cache.refresh(CHANNEL)
        resolver.assert_called_once()
        self.assertEqual(result["verified_at"], 200600)
        self.assertEqual(result["next_check"], 201200)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve", return_value={"state": "waiting", "retry_seconds": 3600, "searches_used": 0})
    def test_waiting_search_stops_at_waiting_cap(self, resolver, clock):
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachewait.json"),
                          interval=600, daily_search_limit=70,
                          waiting_search_limit=40)
        cache.data.update(day="1970-01-03", attempts=40)
        cache.refresh(CHANNEL)
        self.assertFalse(resolver.call_args.kwargs["allow_search"])

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve", return_value={"state": "switch", "video_id": "abcdefghijk", "searches_used": 1})
    def test_program_switch_uses_reserved_search_budget(self, resolver, clock):
        cache = LiveCache(path=str(Path(self.tmp.name) / "cacheswitch.json"),
                          interval=600, daily_search_limit=70,
                          waiting_search_limit=40)
        key = CHANNEL["youtube"]["channel_id"]
        cache.data.update(day="1970-01-03", attempts=40)
        cache.data["channels"][key] = {
            "state": "playing", "video_id": "oldvideo123",
            "verified_at": 200000, "next_check": 0}
        result = cache.refresh(CHANNEL)
        self.assertTrue(resolver.call_args.kwargs["allow_search"])
        self.assertEqual(result["state"], "switch")
        self.assertEqual(cache.data["attempts"], 41)

    @patch("youtube_cache.time.time", return_value=200600)
    @patch("youtube_cache.inspect")
    @patch("youtube_cache.resolve")
    def test_refresh_many_batches_revalidation(self, resolver, inspect_mock, clock):
        # 60 playing channels due revalidation: 2 batched videos.list
        # calls (50 ids each), no per-channel resolve, no search spent.
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachebatch.json"),
                          interval=600, daily_search_limit=70,
                          waiting_search_limit=40)
        channels = []
        videos = []
        for i in range(60):
            cid = "UC" + str(i).rjust(22, "0")
            vid = "vid" + str(i).rjust(8, "0")
            channels.append({"youtube": {"channel_id": cid}})
            cache.data["channels"][cid] = {
                "state": "playing", "video_id": vid,
                "verified_at": 200000, "next_check": 0}
            videos.append({"id": vid, "snippet": {
                "channelId": cid, "liveBroadcastContent": "live", "title": "live"},
                "status": {"embeddable": True, "privacyStatus": "public"},
                "liveStreamingDetails": {"actualStartTime": "2026-12-21T00:00:00Z"},
                "contentDetails": {}})
        inspect_mock.side_effect = [videos[:50], videos[50:]]
        results = cache.refresh_many(channels)
        self.assertEqual(inspect_mock.call_count, 2)
        self.assertEqual(len(inspect_mock.call_args_list[0].args[0]), 50)
        resolver.assert_not_called()
        self.assertTrue(all(r["verified_at"] == 200600 for r in results))
        self.assertEqual(cache.data["attempts"], 0)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve",
           return_value={"state": "waiting", "retry_seconds": 3600,
                         "searches_used": 0})
    def test_refresh_many_rotates_oldest_waiting_first(self, resolver, clock):
        # 2026-12-21 Mundo 2 backlog regression: with a probe budget
        # smaller than the waiting set, the channels waiting longest
        # since their last discovery go first and the rest defer one
        # cycle (600s), instead of the catalog head always winning
        # and the tail starving in "aguardando live verificada".
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachefair.json"),
                          interval=600, daily_search_limit=85,
                          waiting_search_limit=60, discovery_limit=2)
        channels = []
        stamps = [3000, 1000, 2000]
        for i, stamp in enumerate(stamps):
            cid = "UC" + str(i).rjust(22, "0")
            channels.append({"youtube": {"channel_id": cid}})
            cache.data["channels"][cid] = {
                "state": "waiting", "next_check": 0,
                "last_discovery_at": stamp}
        results = cache.refresh_many(channels)
        probed = [call.args[0]["youtube"]["channel_id"]
                  for call in resolver.call_args_list]
        self.assertEqual(probed, [channels[1]["youtube"]["channel_id"],
                                  channels[2]["youtube"]["channel_id"]])
        # Results stay aligned with the input; the deferred channel
        # retries next cycle and keeps its old stamp, so it is first
        # in line then.
        # Deferred retry is 240s so the next ~5-min cycle picks
        # it up (was 600s: 46 deferred/cycle, tail waited 2 cycles).
        self.assertEqual(results[0]["next_check"], 204240)
        self.assertEqual(results[0]["last_discovery_at"], 3000)
        self.assertEqual(results[1]["last_discovery_at"], 204000)
        self.assertEqual(results[2]["last_discovery_at"], 204000)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve",
           return_value={"state": "switch", "video_id": "abcdefghijk",
                         "source": "live_page", "searches_used": 0})
    def test_never_probed_waiting_ignores_legacy_next_check(self, resolver, clock):
        # 2026-12-21 regression: the /live discovery fix merged and
        # published, but the snapshot still had zero Mundo 2 lives.
        # Every new channel's cache entry was a search-era wait
        # (retry 3600, next_check up to an hour ahead, no
        # last_discovery_at), and refresh() returned it before ever
        # probing the /live page. A never-probed waiting channel
        # must discover immediately, legacy gate or not.
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachelegacy.json"),
                          interval=600, daily_search_limit=85,
                          waiting_search_limit=60)
        key = CHANNEL["youtube"]["channel_id"]
        cache.data["channels"][key] = {
            "state": "waiting", "retry_seconds": 3600,
            "next_check": 204000 + 2100}
        result = cache.refresh(CHANNEL)
        resolver.assert_called_once()
        self.assertEqual(result["state"], "switch")
        self.assertEqual(result["video_id"], "abcdefghijk")
        self.assertEqual(result["last_discovery_at"], 204000)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve")
    def test_probed_waiting_keeps_hourly_pace(self, resolver, clock):
        # Once a channel has been probed, the waiting pace applies:
        # a future next_check is honored and no new probe runs.
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachepaced.json"),
                          interval=600, daily_search_limit=85,
                          waiting_search_limit=60)
        key = CHANNEL["youtube"]["channel_id"]
        cache.data["channels"][key] = {
            "state": "waiting", "retry_seconds": 3600,
            "next_check": 204000 + 2100, "last_discovery_at": 203000,
            "reason": "page_none+search_none"}
        result = cache.refresh(CHANNEL)
        resolver.assert_not_called()
        self.assertEqual(result["state"], "waiting")
        self.assertEqual(result["next_check"], 204000 + 2100)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve",
           return_value={"state": "waiting", "retry_seconds": 3600,
                         "searches_used": 0})
    def test_legacy_backlog_clears_across_cycles(self, resolver, clock):
        # The whole legacy backlog (89 Mundo 2 channels gated by a
        # future next_check, none ever probed) must clear through
        # the per-cycle probe budget instead of waiting out the
        # hourly gate: budget first, the rest defer one cycle with
        # no stamp, so they are first in line next cycle.
        cache = LiveCache(path=str(Path(self.tmp.name) / "cachebacklog.json"),
                          interval=600, daily_search_limit=85,
                          waiting_search_limit=60, discovery_limit=2)
        channels = []
        for i in range(5):
            cid = "UC" + str(i).rjust(22, "0")
            channels.append({"youtube": {"channel_id": cid}})
            cache.data["channels"][cid] = {
                "state": "waiting", "retry_seconds": 3600,
                "next_check": 204000 + 2100}
        cache.refresh_many(channels)
        self.assertEqual(resolver.call_count, 2)
        deferred = [c for c in channels
                    if "last_discovery_at" not in
                    cache.data["channels"][c["youtube"]["channel_id"]]]
        self.assertEqual(len(deferred), 3)
        for channel in deferred:
            entry = cache.data["channels"][channel["youtube"]["channel_id"]]
            self.assertEqual(entry["next_check"], 204240)
        # Next cycle the deferred legacy entries probe despite the
        # deferral next_check, because they still have no stamp.
        cache.refresh_many(channels)
        self.assertEqual(resolver.call_count, 4)

    @patch("youtube_cache.time.time", return_value=204000)
    @patch("youtube_cache.resolve",
           return_value={"state": "switch", "video_id": "abcdefghijk",
                         "source": "live_page", "searches_used": 0,
                         "reason": "page_live"})
    def test_pre_fix_waiting_without_reason_ignores_gate(self, resolver, clock):
        # 2026-12-21 night regression: the embeddable fix merged
        # 21:36Z, but the 21:37Z and 21:48Z snapshots still had
        # only the same 5 Mundo 2 lives. Every waiting channel had
        # been probed under the old eligibility and sat behind a
        # future next_check; those entries carry no "reason" (the
        # field arrived with the fix), so the gate must not keep
        # the fixed code from re-probing them once.
        cache = LiveCache(path=str(Path(self.tmp.name) / "cacheprefix.json"),
                          interval=600, daily_search_limit=85,
                          waiting_search_limit=60)
        key = CHANNEL["youtube"]["channel_id"]
        cache.data["channels"][key] = {
            "state": "waiting", "retry_seconds": 3600,
            "next_check": 204000 + 2100, "last_discovery_at": 203000}
        result = cache.refresh(CHANNEL)
        resolver.assert_called_once()
        self.assertEqual(result["state"], "switch")
        self.assertEqual(result["reason"], "page_live")

if __name__ == "__main__":
    unittest.main()

