"""Unit tests for youtube_resolver.choose.

Pure unittest, no network and no API key. Run from the repo root:
    python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir)))

from youtube_resolver import choose, resolve


CHV_CHANNEL_ID = "UCRsUoZYC1ULUspipMRnMhwg"
T13_CHANNEL_ID = "UCsRnhjcUCR78Q3Ud6OXCTNg"

CHV = {"youtube": {"channel_id": CHV_CHANNEL_ID}}
T13 = {"youtube": {"channel_id": T13_CHANNEL_ID,
                   "preferred_live_title": "EN VIVO: Noticias de Chile y el mundo"}}
# T13's 24/7 signal reports embeddable=false but plays through the
# privacy-enhanced embed host (verified on Skywall, 2026-12-07).
T13_NOCOOKIE = {"youtube": {"channel_id": T13_CHANNEL_ID,
                            "preferred_live_title": "EN VIVO: Noticias de Chile y el mundo",
                            "nocookie_embed": True}}
T13_NOCOOKIE_RESOLVE = {"youtube": {"channel_id": T13_CHANNEL_ID,
                                    "identity_verified": True,
                                    "preferred_live_title": "EN VIVO: Noticias de Chile y el mundo",
                                    "nocookie_embed": True}}
T13_RESOLVE = {"youtube": {"channel_id": T13_CHANNEL_ID,
                           "identity_verified": True,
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

    def test_nocookie_flag_accepts_nonembeddable_preferred_live(self):
        # T13, run #7 (2026-12-07): o sinal 24/7 (h5efji0_wtQ) estava ao
        # vivo com o titulo preferido, mas a API o marca como nao
        # incorporavel e o validador escolhia o arquivo de futebol
        # (-SJPdWj49Bk). Com o flag, o sinal 24/7 vence.
        signal_247 = _video(
            "h5efji0_wtQ", T13_CHANNEL_ID,
            "EN VIVO: Noticias de Chile y el mundo",
            "2026-11-07T00:00:00Z", embeddable=False)
        sports = _video(
            "-SJPdWj49Bk", T13_CHANNEL_ID,
            "PARTIDOS COMPLETOS | Revive los duelos más memorables de la "
            "Selección Chilena hacia Sudáfrica 2010",
            "2026-11-26T00:00:00Z")
        self.assertEqual(choose([sports, signal_247], T13_NOCOOKIE),
                         "h5efji0_wtQ")

    def test_without_flag_nonembeddable_preferred_live_is_ignored(self):
        # Mesmo cenario, sem o flag: o sinal 24/7 nao incorporavel segue
        # fora e o arquivo de futebol (incorporavel) vence.
        signal_247 = _video(
            "h5efji0_wtQ", T13_CHANNEL_ID,
            "EN VIVO: Noticias de Chile y el mundo",
            "2026-11-07T00:00:00Z", embeddable=False)
        sports = _video(
            "-SJPdWj49Bk", T13_CHANNEL_ID,
            "PARTIDOS COMPLETOS | Revive los duelos más memorables de la "
            "Selección Chilena hacia Sudáfrica 2010",
            "2026-11-26T00:00:00Z")
        self.assertEqual(choose([sports, signal_247], T13), "-SJPdWj49Bk")

    def test_nocookie_flag_preferred_title_still_wins_over_newer(self):
        # Com o flag, o titulo preferido continua vencendo mesmo quando o
        # sinal comeca depois do outro fluxo.
        flow = _video("2aHuC47zchY", T13_CHANNEL_ID,
                      "Muerte de Maximiliano Rosas: Investigan participación "
                      "de dos hermanos en presunto secuestro",
                      "2026-12-07T10:26:00Z")
        signal_247 = _video("h5efji0_wtQ", T13_CHANNEL_ID,
                            "EN VIVO: Noticias de Chile y el mundo",
                            "2026-12-07T12:00:00Z", embeddable=False)
        self.assertEqual(choose([flow, signal_247], T13_NOCOOKIE),
                         "h5efji0_wtQ")

    def test_nocookie_flag_falls_back_to_oldest_when_preferred_missing(self):
        # Com o flag e sem o titulo preferido no ar, o fallback continua
        # sendo a live mais antiga (mesmo nao incorporavel).
        flow = _video("2aHuC47zchY", T13_CHANNEL_ID,
                      "Muerte de Maximiliano Rosas: Investigan participación "
                      "de dos hermanos en presunto secuestro",
                      "2026-12-07T10:26:00Z")
        sports = _video("-SJPdWj49Bk", T13_CHANNEL_ID,
                        "PARTIDOS COMPLETOS",
                        "2026-12-07T12:00:00Z", embeddable=False)
        self.assertEqual(choose([sports, flow], T13_NOCOOKIE), "2aHuC47zchY")

    def test_nocookie_flag_still_rejects_ended_live(self):
        # O flag so afrouxa a exigencia de incorporacao: live encerrada
        # segue fora.
        ended = _video("h5efji0_wtQ", T13_CHANNEL_ID,
                       "EN VIVO: Noticias de Chile y el mundo",
                       "2026-11-07T00:00:00Z", embeddable=False,
                       end="2026-12-07T11:00:00Z")
        flow = _video("2aHuC47zchY", T13_CHANNEL_ID,
                      "Muerte de Maximiliano Rosas: Investigan participación "
                      "de dos hermanos en presunto secuestro",
                      "2026-12-07T10:26:00Z")
        self.assertEqual(choose([ended, flow], T13_NOCOOKIE), "2aHuC47zchY")

    def test_nocookie_flag_still_rejects_region_blocked_live(self):
        # Live bloqueada para o Brasil segue fora mesmo com o flag.
        blocked = _video("h5efji0_wtQ", T13_CHANNEL_ID,
                         "EN VIVO: Noticias de Chile y el mundo",
                         "2026-11-07T00:00:00Z", embeddable=False,
                         blocked=("BR",))
        self.assertIsNone(choose([blocked], T13_NOCOOKIE))


class ResolveNocookieTests(unittest.TestCase):
    def test_search_finds_nonembeddable_preferred_live_with_flag(self):
        # A busca nao pode filtrar o sinal 24/7 por incorporacao quando o
        # canal tem o flag; sem isso ele nunca chegaria ao choose().
        signal = _video("h5efji0_wtQ", T13_CHANNEL_ID,
                        "EN VIVO: Noticias de Chile y el mundo",
                        "2026-11-07T00:00:00Z", embeddable=False)
        with patch("youtube_resolver.inspect") as inspect, \
                patch("youtube_resolver.api") as api:
            inspect.side_effect = lambda ids: [signal] if ids == ["h5efji0_wtQ"] else []
            api.return_value = {"items": [{"id": {"videoId": "h5efji0_wtQ"}}]}
            result = resolve(T13_NOCOOKIE_RESOLVE)
        self.assertEqual(result.get("video_id"), "h5efji0_wtQ")
        _, kwargs = api.call_args
        self.assertEqual(kwargs.get("videoEmbeddable"), "any")

    def test_search_keeps_embeddable_filter_without_flag(self):
        with patch("youtube_resolver.inspect") as inspect, \
                patch("youtube_resolver.api") as api:
            inspect.side_effect = lambda ids: []
            api.return_value = {"items": []}
            result = resolve(T13_RESOLVE)
        self.assertEqual(result["state"], "waiting")
        _, kwargs = api.call_args
        self.assertEqual(kwargs.get("videoEmbeddable"), "true")


if __name__ == "__main__":
    unittest.main()
