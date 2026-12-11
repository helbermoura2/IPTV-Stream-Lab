"""Offline tests for the desdeparaguay token resolver."""
import unittest

from hls_token_resolver import extract_stream_url, manifest_is_live, resolve_source

PLAYER_HTML = """
player.src([
  {src: 'https://sesion.desdeparaguay.net/hls/playlist.m3u8'},
  {src: 'https://rds3tf.desdeparaguay.net/npy/npy_int_alta/playlist.m3u8?k=abc123&exp=1797000203'},
  {src: 'https://rds3tf.desdeparaguay.net/npy/npy_int_baja/playlist.m3u8?k=abc123&exp=1797000203'},
  {src: 'https://evil.example.net/npy/npy_int_alta/playlist.m3u8?k=x&exp=1'}
]);
"""

LIVE_MANIFEST = ("#EXTM3U\n#EXT-X-VERSION:3\n"
                 "#EXT-X-STREAM-INF:BANDWIDTH=3549022,RESOLUTION=1920x1080\n"
                 "chunklist.m3u8?k=abc123&exp=1797000203\n")

PLACEHOLDER_MANIFEST = ("#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n"
                        "#EXTINF:10.4,\n"
                        "https://sesion.desdeparaguay.net/hls/playlist0.ts\n")

SOURCE = {
    "url": "https://rds3tf.desdeparaguay.net/npy/npy_int_alta/playlist.m3u8",
    "resolver": {
        "type": "desdeparaguay_player",
        "player_url": "https://www.desdepylabs.com/External/tvaccion/npy",
        "stream_marker": "npy_int_alta",
        "allowed_host_suffix": ".desdeparaguay.net",
    },
}


class HlsTokenResolverTest(unittest.TestCase):
    def test_extract_picks_tokenized_alta_from_provider(self):
        url = extract_stream_url(PLAYER_HTML, "npy_int_alta", ".desdeparaguay.net")
        self.assertEqual(
            url,
            "https://rds3tf.desdeparaguay.net/npy/npy_int_alta/playlist.m3u8"
            "?k=abc123&exp=1797000203")

    def test_extract_rejects_missing_token(self):
        html = "https://rds3tf.desdeparaguay.net/npy/npy_int_alta/playlist.m3u8"
        self.assertIsNone(
            extract_stream_url(html, "npy_int_alta", ".desdeparaguay.net"))

    def test_manifest_live_vs_placeholder(self):
        self.assertTrue(manifest_is_live(LIVE_MANIFEST))
        self.assertFalse(manifest_is_live(PLACEHOLDER_MANIFEST))
        self.assertFalse(manifest_is_live(""))

    def test_resolve_with_fake_fetch(self):
        pages = {SOURCE["resolver"]["player_url"]: PLAYER_HTML}

        def fetch(url):
            if url in pages:
                return pages[url]
            return LIVE_MANIFEST

        self.assertIn("k=abc123", resolve_source(SOURCE, fetch=fetch))

    def test_resolve_returns_none_on_placeholder_or_failure(self):
        def placeholder_fetch(url):
            return PLAYER_HTML if "desdepylabs" in url else PLACEHOLDER_MANIFEST

        self.assertIsNone(resolve_source(SOURCE, fetch=placeholder_fetch))

        def broken_fetch(url):
            raise OSError("network down")

        self.assertIsNone(resolve_source(SOURCE, fetch=broken_fetch))
        self.assertIsNone(resolve_source({"url": "https://example.com/x.m3u8"}))


if __name__ == "__main__":
    unittest.main()
