"""MoranSubs 0.3.121: a pack of mixed sources is read as source unknown.

A viewer (Dec 2026) watched How I Met Your Mother season 1 from
"How.I.Met.Your.Mother.S01-S09.Complete.1080p.WEB-DL.Bluray.H264.DDP5.1-Mixed". The release scorer read
the pack as "bluray" (the first source class it lists), so the DSNP WEB-DL subtitles -- the family that
fit episode 1 -- were "source mismatch" (27%) and a nameless "How.I.Met.Your.Mother.103" (35%) went
first for episode 3: 2 s off at its start and end ("a fraction of a second, but it plays with my mind").
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / 'service.subtitles.kodipovilai'


def _release_match():
    spec = importlib.util.spec_from_file_location(
        'release_match_mixed_source', ADDON / 'resources/lib/release_match.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rm = _release_match()

PACK = 'How.I.Met.Your.Mother.S01-S09.Complete.1080p.WEB-DL.Bluray.H264.DDP5.1-Mixed'
NAMELESS = 'How.I.Met.Your.Mother.103'
FLUX = 'How.I.Met.Your.Mother.S01E03.The.Sweet.Taste.of.Liberty.1080p.DSNP.WEB-DL.DDP5.1.H.264-FLUX'
LOG_ORDER = [NAMELESS, FLUX, 'How.I.Met.Your.Mother.S01.DVDRip.XviD-TOPAZ',
             'How.I.Met.Your.Mother.S01E03.HDTV.XviD-TCM']


class Parse(unittest.TestCase):
    def test_a_pack_of_two_sources_has_none(self):
        for name in (PACK, 'Show.S02.COMPLETE.720p.HDTV.WEBRip.x264-GRP',
                     'Show.S01-S05.DVDRip.WEB-DL.x264-Mixed', 'Show.2010.1080p.BluRay.WEB-DL.x264'):
            self.assertEqual(rm.parse(name)['source'], '', name)

    def test_a_title_word_is_no_source(self):
        for name, source in (('Madame.Web.2024.1080p.BluRay.x264-GRP', 'bluray'),
                             ('Charlottes.Web.2006.BluRay', 'bluray'),
                             ('Charlottes.Web.2006.720p.WEBRip.x264', 'web'),
                             ('The.Web.S01E02.1080p.HDTV.x264-GRP', 'hdtv')):
            self.assertEqual(rm.parse(name)['source'], source, name)

    def test_one_source_is_unchanged(self):
        for name, source in (('Show.S01E02.1080p.AMZN.WEB-DL.DDP5.1.H.264-NTb', 'web'),
                             ('Movie.2019.BluRay.REMUX.1080p', 'bluray'),
                             ('Show.S01E03.HDTV.XviD-TCM', 'hdtv'),
                             ('Show.S01.DVDRip.XviD-TOPAZ', 'dvd'),
                             ('Movie.2019.1080p.WEB-DL.HDRip', 'web')):
            self.assertEqual(rm.parse(name)['source'], source, name)

    def test_no_tags_no_change(self):
        self.assertEqual(rm.parse(NAMELESS)['source'], '')
        self.assertFalse(rm.parse(NAMELESS)['mixed'])
        self.assertTrue(rm.parse(PACK)['mixed'])

    def test_an_episode_title_word_before_the_resolution(self):
        # the reviewer: a season token armed the anchor before the title's word
        for name, source in (('Show.S02E05.A.Tangled.Web.1080p.BluRay.x264-GRP', 'bluray'),
                             ('Show.S03E02.The.DVD.1080p.BluRay', 'bluray'),
                             ('Show.S02E05.A.Tangled.Web.720p.HDTV', 'hdtv'),
                             ('Show.S01E01.AMZN.WEB-DL.1080p', 'web')):
            self.assertEqual(rm.parse(name)['source'], source, name)
            self.assertFalse(rm.parse(name)['mixed'], name)

    def test_a_pack_without_a_group_is_a_real_name(self):
        for name in (PACK[:-len('-Mixed')], 'Show.2010.1080p.BluRay.WEB-DL.x264', 'Show.S01.1080p.BluRay.WEB-DL.Hybrid'):
            self.assertFalse(rm.is_synthetic(name), name)
        self.assertTrue(rm.is_synthetic('Show'))


class Score(unittest.TestCase):
    def test_the_web_subtitle_beats_the_nameless_one(self):
        playing = 'How.I.Met.Your.Mother.S01E03-S09.Complete.1080p.WEB-DL.Bluray.H264.DDP5.1-Mixed'
        flux, flux_tier, _ = rm.score(playing, FLUX)
        nameless, _tier, _ = rm.score(playing, NAMELESS)
        self.assertNotEqual(flux_tier, rm.TIER_CROSS)
        self.assertGreaterEqual(flux, nameless + 4)          # rank_ready_candidates' clear win

    def test_a_pack_never_earns_the_groups_trust(self):
        # the reviewer: a group that releases both sources (PSA, Pahe) must not reach TIER_GROUP, which skips
        # the timing check
        for video, sub in (('Show.S01.1080p.BluRay.WEB-DL.Hybrid-GRP', 'Show.S01E03.1080p.WEB-DL.H264-GRP'),
                           ('Show.S01E03.1080p.HDTV.x264-GRP', 'Show.S01E03.1080p.HDTV.WEBRip.x264-GRP')):
            pct, tier, _ = rm.score(video, sub)
            self.assertNotIn(tier, rm.AUTO_OK_TIERS, (video, sub))
            self.assertEqual(tier, rm.TIER_FUZZY)
        self.assertEqual(rm.score('Tangled.Web.2010.1080p.BluRay.x264-PSA', 'Tangled.Web.2010.720p.WEBRip.x264-PSA')[1],
                         rm.TIER_CROSS)

    def test_a_single_source_still_caps_the_other(self):
        pct, tier, _ = rm.score('Show.S01E03.1080p.BluRay.x264-GRP', FLUX)
        self.assertEqual(tier, rm.TIER_CROSS)
        self.assertLessEqual(pct, 35)


def _load():
    stubs = dict((n, mock.MagicMock(name=n)) for n in
                 ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs', 'xbmcplugin'))
    with mock.patch.dict(sys.modules, stubs):
        sys.path.insert(0, str(ADDON))
        try:
            from resources.lib import double_part, kodi_utils, subsync, translate  # noqa: F401
        finally:
            sys.path.remove(str(ADDON))
        mods = dict((k, v) for k, v in sys.modules.items()
                    if k in stubs or k == 'resources' or k.startswith('resources.'))
    return double_part, kodi_utils, subsync, translate, mods


dp, ku, subsync, translate, MODS = _load()


def row(name, source='opensubtitles'):
    link = json.dumps({'type': 'engine', 'source': source, 'filename': name, 'language': 'Hebrew',
                       'download_data': {'id': name}})
    return {'filename': '%s — %s' % (source, name), 'language': 'he', 'link': link, '_engine_kind': 'human_he'}


class Autosub(unittest.TestCase):
    def setUp(self):
        mods = mock.patch.dict(sys.modules, MODS)
        mods.start()
        self.addCleanup(mods.stop)

    def rank(self, playing):
        info = {'tmdb_id': '1100', 'imdb_id': 'tt0460649', 'season': '1', 'episode': '3', 'is_episode': True,
                'media_type': 'episode', 'picked_release': playing, 'tvshow': 'How I Met Your Mother'}
        with mock.patch.object(subsync, '_decode_link', side_effect=lambda link: json.loads(link)), \
                mock.patch.object(subsync, '_is_human_hebrew_candidate', return_value=True), \
                mock.patch.object(subsync, '_cached_reference_bundle', return_value=None), \
                mock.patch.object(ku, 'get_setting', return_value='true'), \
                mock.patch.object(dp, '_read', return_value=None):
            return [translate._row_release(r) for r in subsync.rank_ready_candidates(info, [row(n) for n in LOG_ORDER])]

    def test_the_viewers_episode_3_gets_the_web_subtitle_first(self):
        self.assertEqual(self.rank(PACK)[0], FLUX)

    def test_the_same_pack_without_a_group(self):
        self.assertEqual(self.rank(PACK[:-len('-Mixed')])[0], FLUX)

    def test_a_bluray_file_keeps_the_order(self):
        self.assertEqual(self.rank('How.I.Met.Your.Mother.S01E03.1080p.BluRay.x264-GRP'), LOG_ORDER)


if __name__ == '__main__':
    unittest.main()
