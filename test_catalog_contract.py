"""Contract checks between the exported catalog and Mosaico TV Android parser."""
import json
import unittest
from pathlib import Path

from export_catalog import build


class CatalogContractTest(unittest.TestCase):
    def setUp(self):
        self.channels = json.loads(Path("channels.json").read_text(encoding="utf-8"))

    def test_published_catalog_matches_exporter(self):
        published = json.loads(Path("reports/remote-catalog.json").read_text(encoding="utf-8"))
        expected = build(self.channels)
        self.assertEqual(published["schema_version"], expected["schema_version"])
        self.assertEqual(published["channels"], expected["channels"])

    def test_unreviewed_sources_are_not_published(self):
        for entry in build(self.channels)["channels"]:
            self.assertEqual(entry["fallbacks"], [])
            self.assertIsNone(entry["logo_url"])
            self.assertIsNone(entry["youtube_channel_id"])
            self.assertTrue(entry["live_only"])

    def test_ids_are_stable_and_unique(self):
        ids = [entry["id"] for entry in build(self.channels)["channels"]]
        self.assertEqual(len(ids), len(set(ids)))
        for identity in ids:
            self.assertLessEqual(len(identity), 160)
            self.assertIn(":", identity)


if __name__ == "__main__":
    unittest.main()
