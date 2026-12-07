"""Unit tests for youtube_resolver.choose.

Pure unittest, no network and no API key. Run from the repo root:
    python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from youtube_resolver import choose


CHV_CHANNEL_ID = "UCRsUoZYC1ULUspipMRnMhwg"
T13_CHANNEL_ID = "UCsRnhjcUCR78Q3Ud6OXCTNg"

CHV = {"youtube": {"channel_id": CHV_CHANNEL_ID}}
T13 = {"youtube": {"channel_id": T13_CHANNEL_ID,
                   "preferred_live_title": "EN VIVO: Noticias de Chile y el mundo"}}


def _video(video_id, channel_id, title, start, *, live="live",
           embeddable=True, privacy="public", end=None, blocked=()):
    details = {"actualStartTime": start}
    if end:
        details["actualEndTime"] = end
    content = {}
    if blocked:
        content["regionRestriction"] = {"blocked": list(blocked)}
    return {
        "id": video_id,
        "snippet": {"channelId": channel_id,
                    "liveBroadcastContent": live,
                    "title": title},
        "status": {"embeddable": embeddable, "privacyStatus": privacy},
        "liveStreamingDetails": details,
        "contentDetails": content,
    }


class ChooseTests(unittest.TestCase):
    def test_single_candidate_is_chosen(self):
        video = _video("cb12KmMMDJA", "UCj6PcyLvpnIRT_2W_mwa9Aw",
                       "TN en vivo", "2026-12-07T10:00:00Z")
        channel = {"youtube": {"channel_id": "UCj6PcyLvpnIRT_2W_mwa9Aw"}}
        self.assertEqual(choose([video], channel), "cb12KmMMDJA")

    def test_no_eligible_candidates_returns_none(self):
        ended = _video("cb12KmMMDJA", "UCj6PcyLvpnIRT_2W_mwa9Aw",
                       "TN en vivo", "2026-12-07T10:00:00Z",
                       end="2026-12-07T11:00:00Z")
        upcoming = _video("rZtTUCxpPuI", "UCj6PcyLvpnIRT_2W_mwa9Aw",
                          "TN en vivo", "", live="upcoming")
        channel = {"youtube": {"channel_id": "UCj6PcyLvpnIRT_2W_mwa9Aw"}}
        self.assertIsNone(choose([ended, upcoming], channel))

    def test_two_simultaneous_lives_picks_longest_running(self):
        # CHV Noticias, 2026-12-07: sinal 24/7 e telejornal da tarde no ar
        # ao mesmo tempo. O sinal 24/7, no ar ha mais tempo, deve vencer.
        signal_247 = _video(
            "uYkIREpKUUs", CHV_CHANNEL_ID,
            "🔴 EN VIVO | CHV Noticias 24/7 - Señal Internacional",
            "2026-12-07T08:26:00Z")
        newscast = _video(
            "e-1xMMZevvE", CHV_CHANNEL_ID,
            "🔴 EN VIVO | CHV Noticias Tarde: Lunes 7 de diciembre de 2026",
            "2026-12-07T12:41:00Z")
        self.assertEqual(choose([newscast, signal_247], CHV), "uYkIREpKUUs")
        self.assertEqual(choose([signal_247, newscast], CHV), "uYkIREpKUUs")

    def test_preferred_title_wins_over_newer_stream(self):
        # T13: o titulo preferido casa com o sinal 24/7. Para isolar a regra
        # do titulo, o sinal preferido comeca DEPOIS do fluxo continuo aqui;
        # mesmo assim ele deve vencer.
        flow = _video("2aHuC47zchY", T13_CHANNEL_ID,
                      "Muerte de Maximiliano Rosas: Investigan participación "
                      "de dos hermanos en presunto secuestro",
                      "2026-12-07T10:26:00Z")
        signal_247 = _video("h5efji0_wtQ", T13_CHANNEL_ID,
                            "EN VIVO: Noticias de Chile y el mundo",
                            "2026-12-07T12:00:00Z")
        self.assertEqual(choose([flow, signal_247], T13), "h5efji0_wtQ")

    def test_preferred_title_missing_falls_back_to_oldest(self):
        # T13 degradado: o sinal preferido nao aparece; o fallback escolhe
        # a live elegivel mais antiga em vez de devolver None.
        flow = _video("2aHuC47zchY", T13_CHANNEL_ID,
                      "Muerte de Maximiliano Rosas: Investigan participación "
                      "de dos hermanos en presunto secuestro",
                      "2026-12-07T10:26:00Z")
        sports = _video("AAAAAAAAAAA", T13_CHANNEL_ID,
                        "PARTIDOS COMPLETOS",
                        "2026-12-07T12:00:00Z")
        self.assertEqual(choose([sports, flow], T13), "2aHuC47zchY")

    def test_ineligible_video_is_ignored(self):
        # A live mais antiga nao e incorporavel; a elegivel vence.
        blocked = _video("uYkIREpKUUs", CHV_CHANNEL_ID,
                         "🔴 EN VIVO | CHV Noticias 24/7 - Señal Internacional",
                         "2026-12-07T08:26:00Z", embeddable=False)
        newscast = _video(
            "e-1xMMZevvE", CHV_CHANNEL_ID,
            "🔴 EN VIVO | CHV Noticias Tarde: Lunes 7 de diciembre de 2026",
            "2026-12-07T12:41:00Z")
        self.assertEqual(choose([blocked, newscast], CHV), "e-1xMMZevvE")


if __name__ == "__main__":
    unittest.main()
