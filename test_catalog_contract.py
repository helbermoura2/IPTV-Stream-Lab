"""Contract checks between the exported catalog and Mosaico TV Android parser."""
import json
import unittest
from pathlib import Path

from export_catalog import (APP_ID_PATTERN, build, publishable_stream,
                            resolved_fallback_ok)


class CatalogContractTest(unittest.TestCase):
    def setUp(self):
        self.channels = json.loads(Path("channels.json").read_text(encoding="utf-8"))

    def test_published_catalog_matches_exporter(self):
        published = json.loads(Path("reports/remote-catalog.json").read_text(encoding="utf-8"))
        expected = build(self.channels)
        self.assertEqual(published["schema_version"], expected["schema_version"])
        self.assertEqual(len(published["channels"]), len(expected["channels"]))
        # Resolver sources (NPY/Telefuturo) publish only the fresh
        # tokenized URL resolved at snapshot time; the offline build has
        # none, so its fallbacks are legitimately empty there. A published
        # fallback may therefore differ from the offline build only by
        # being a valid resolved URL for a publishable resolver source of
        # that same channel, at most one per such source. Everything else
        # must match the exporter exactly, so no channel or signal can be
        # dropped or smuggled in through the published catalog.
        normalized = []
        for channel, entry in zip(self.channels, published["channels"]):
            resolver_sources = [
                source for source in channel.get("sources", [])
                if publishable_stream(source) and source.get("resolver")
            ]
            matched = set()
            remaining = []
            for url in entry["fallbacks"]:
                hit = next(
                    (i for i, source in enumerate(resolver_sources)
                     if i not in matched and resolved_fallback_ok(source, url)),
                    None)
                if hit is None:
                    remaining.append(url)
                else:
                    matched.add(hit)
            normalized.append({**entry, "fallbacks": remaining})
        self.assertEqual(normalized, expected["channels"])

    def test_resolved_fallback_requires_tokenized_provider_url(self):
        source = {
            "url": "https://rds3tf.desdeparaguay.net/npy/npy_int_alta/playlist.m3u8",
            "catalog_trial": {"enabled": True, "video_codec": "h264",
                              "audio_codec": "aac"},
            "resolver": {"type": "desdeparaguay_player",
                         "player_url": "https://www.desdepylabs.com/External/tvaccion/npy",
                         "stream_marker": "npy_int_alta",
                         "allowed_host_suffix": ".desdeparaguay.net"},
        }
        fresh = source["url"] + "?k=abc123&exp=1797000203"
        self.assertTrue(resolved_fallback_ok(source, fresh))
        # Static placeholder, foreign host and missing token never publish.
        self.assertFalse(resolved_fallback_ok(source, source["url"]))
        self.assertFalse(resolved_fallback_ok(
            source, fresh.replace("rds3tf.desdeparaguay.net", "evil.example.net")))
        self.assertFalse(resolved_fallback_ok(source, source["url"] + "?k=abc123"))
        channel = {"name": "NPY", "country": "PY", "sources": [source]}
        key = "PY:NPY|" + source["url"]
        self.assertEqual(build([channel])["channels"][0]["fallbacks"], [])
        self.assertEqual(
            build([channel], {key: fresh})["channels"][0]["fallbacks"], [fresh])
        self.assertEqual(
            build([channel], {key: source["url"]})["channels"][0]["fallbacks"], [])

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

    def test_mundo2_collection_travels_only_when_marked(self):
        # Mundo 2 (2026-12-21): a marca da lista separada viaja
        # no catálogo exportado só nos canais marcados, e valor
        # desconhecido é recusado em vez de entrar em silêncio.
        marked = {"name": "Canal 26", "country": "AR",
                  "collection": "mundo-2"}
        plain = {"name": "TN", "country": "AR"}
        entries = build([marked, plain])["channels"]
        self.assertEqual(entries[0]["collection"], "mundo-2")
        self.assertNotIn("collection", entries[1])
        with self.assertRaises(ValueError):
            build([{**plain, "collection": "outra-lista"}])
        # No catálogo real, exatamente os canais marcados em
        # channels.json saem marcados no exportado.
        exported = build(self.channels)["channels"]
        self.assertEqual(
            [e["id"] for e in exported if e.get("collection")],
            [c["country"] + ":" + c["name"] for c in self.channels
             if c.get("collection") == "mundo-2"])
        self.assertTrue(all(
            e["collection"] == "mundo-2"
            for e in exported if e.get("collection")))



if __name__ == "__main__":
    unittest.main()
