"""Contract checks between the exported catalog and Mosaico TV Android parser."""
import json
import unittest
from pathlib import Path

from export_catalog import APP_ID_PATTERN, build, publishable_stream


class CatalogContractTest(unittest.TestCase):
    def setUp(self):
        self.channels = json.loads(Path("channels.json").read_text(encoding="utf-8"))

    def test_published_catalog_matches_exporter(self):
        published = json.loads(Path("reports/remote-catalog.json").read_text(encoding="utf-8"))
        expected = build(self.channels)
        self.assertEqual(published["schema_version"], expected["schema_version"])
        self.assertEqual(published["channels"], expected["channels"])

    def test_unreviewed_sources_are_not_published(self):
        for source, entry in zip(self.channels, build(self.channels)["channels"]):
            logo = source.get("logo", {})
            if entry["logo_url"] is not None:
                self.assertEqual(logo.get("status"), "approved")
                self.assertIs(logo.get("redistribution_approved"), True)
            youtube = source.get("youtube", {})
            if entry["youtube_channel_id"] is not None:
                self.assertEqual(youtube.get("official_review_status"), "approved")
                self.assertTrue(youtube.get("br_playback_verified") is True
                                or youtube.get("catalog_trial", {}).get("enabled") is True)
            # Tokenized sources only appear with a fresh resolved URL, which
            # the offline build does not have; static placeholder URLs must
            # never be published.
            expected_streams = [
                item["url"] for item in source.get("sources", [])
                if publishable_stream(item) and not item.get("resolver")
            ]
            self.assertEqual(entry["fallbacks"], expected_streams)
            self.assertTrue(entry["live_only"])

    def test_catalog_trial_requires_opt_in_and_both_codecs(self):
        source = {"url": "https://example.com/live.m3u8"}
        self.assertFalse(publishable_stream(source))
        source["catalog_trial"] = {"enabled": True, "video_codec": "h264"}
        self.assertFalse(publishable_stream(source))
        source["catalog_trial"]["audio_codec"] = "aac"
        self.assertTrue(publishable_stream(source))
        self.assertNotIn("br_playback_verified", source)
        self.assertFalse(publishable_stream({**source, "url": "https://example.com/live"}))

    def test_br_verified_stream_publishes_without_trial(self):
        # Regression: SIC Noticias was confirmed on the owner's TV and left
        # the trial, and its fallback vanished from the catalog because
        # publishable_stream only accepted authorized/approved or trial.
        source = {"url": "https://example.com/live.m3u8",
                  "authorized": False, "distribution_status": "not_approved"}
        self.assertFalse(publishable_stream(source))
        source["br_playback_verified"] = True
        self.assertTrue(publishable_stream(source))
        self.assertFalse(publishable_stream(
            {**source, "url": "https://example.com/live"}))

    def test_ids_match_app_parser_pattern(self):
        # Regression 2026-12-14: "PE:Latina Noticias 24/7" broke the
        # app parser regex and hid the entire catalog (SIC included).
        for entry in build(self.channels)["channels"]:
            self.assertRegex(entry["id"], APP_ID_PATTERN)
        with self.assertRaises(ValueError):
            build([{"name": "Latina Noticias 24/7", "country": "PE"}])

    def test_ids_are_stable_and_unique(self):
        ids = [entry["id"] for entry in build(self.channels)["channels"]]
        self.assertEqual(len(ids), len(set(ids)))
        for identity in ids:
            self.assertLessEqual(len(identity), 160)
            self.assertIn(":", identity)


if __name__ == "__main__":
    unittest.main()
