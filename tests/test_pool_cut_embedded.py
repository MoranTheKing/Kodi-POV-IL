"""Pooled embedded copies the 0.3.112 Windows bug cut are left out of the list
(MoranSubs 0.3.114; field report 28 Nov 2026, Dexter: Resurrection S02E05).

Before 0.3.113 a Windows device lost every second line of the video's own MKV
text track (CR CR LF), and the translation it shared as an embedded copy
(ai_emb) leads the list for that release and hides "translate the video's own
subtitle". Such a copy has almost no two-line cue; a healthy one has many.
"""
import inspect
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ADDON = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai'


def _load():
    stubs = dict((n, mock.MagicMock(name=n)) for n in
                 ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs', 'xbmcplugin'))
    with mock.patch.dict(sys.modules, stubs):
        sys.path.insert(0, str(ADDON))
        try:
            from resources.lib import pool, translate  # noqa: F401
        finally:
            sys.path.remove(str(ADDON))
        mods = dict((k, v) for k, v in sys.modules.items()
                    if k in stubs or k == 'resources' or k.startswith('resources.'))
    return translate, pool, mods


translate, pool, MODS = _load()

RELEASE = 'Dexter.Resurrection.S02E05.Out.of.the.Past.1080p.AMZN.WEB-DL.DDP5.1.H.264-playWE'
BEFORE = translate._EMB_CUT_FIX_MS - 86400 * 1000
AFTER_TRUST = translate._EMB_CUT_TRUST_MS + 1


def hebrew(cues, two_line_every=0):
    out = []
    for n in range(1, cues + 1):
        text = 'שורה מספר %d' % n
        if two_line_every and n % two_line_every == 0:
            text += '\nוהמשך שלה'
        out.append('%d\n00:%02d:%02d,000 --> 00:%02d:%02d,900\n%s' % (
            n, n // 60, n % 60, n // 60, n % 60, text))
    return '\n\n'.join(out) + '\n'


CUT = hebrew(300)                          # every second line gone
HEALTHY = hebrew(300, two_line_every=3)    # a third of the cues on two lines


def variant(h, kind='ai_emb', ts=BEFORE, release=RELEASE):
    return {'hash': h, 'kind': kind, 'ts': ts, 'release': release, 'source_lang': 'en'}


class CutEmbeddedCopies(unittest.TestCase):

    def setUp(self):
        self.mods = mock.patch.dict(sys.modules, MODS)
        self.mods.start()
        self.addCleanup(self.mods.stop)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.bodies = {'a1a1a1a1a1a1a1a1': CUT, 'b2b2b2b2b2b2b2b2': HEALTHY, 'c3c3c3c3c3c3c3c3': CUT, 'd4d4d4d4d4d4d4d4': hebrew(40)}
        self.fetched = []

        def fetch(info, h):
            self.fetched.append(h)
            return self.bodies.get(h)
        for target, value in (('cache_dir', lambda: self.dir), ('log', lambda *a, **k: None)):
            p = mock.patch.object(translate.kodi_utils, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(translate.pool, 'fetch', fetch)
        p.start()
        self.addCleanup(p.stop)

    def keep(self, variants, ref=RELEASE):
        return [v['hash'] for v in translate._without_cut_embedded({}, variants, ref)]

    def test_a_cut_copy_of_the_playing_release_is_left_out_and_a_healthy_one_stays(self):
        self.assertEqual(self.keep([variant('a1a1a1a1a1a1a1a1'), variant('b2b2b2b2b2b2b2b2')]), ['b2b2b2b2b2b2b2b2'])
        marks = sorted(f for f in os.listdir(self.dir) if f.endswith('.embcut'))
        self.assertEqual(marks, ['pool_a1a1a1a1a1a1a1a1.embcut', 'pool_b2b2b2b2b2b2b2b2.embcut'])
        # the fetched copy is kept where a pick reads it: no second download
        self.assertTrue(os.path.isfile(os.path.join(self.dir, 'pool_b2b2b2b2b2b2b2b2.source.srt')))

    def test_the_answer_is_worked_out_once(self):
        self.keep([variant('a1a1a1a1a1a1a1a1'), variant('b2b2b2b2b2b2b2b2')])
        self.fetched.clear()
        self.assertEqual(self.keep([variant('a1a1a1a1a1a1a1a1'), variant('b2b2b2b2b2b2b2b2')]), ['b2b2b2b2b2b2b2b2'])
        self.assertEqual(self.fetched, [])

    def test_only_embedded_copies_of_this_release_made_before_the_fix_are_read(self):
        kept = self.keep([variant('a1a1a1a1a1a1a1a1', kind='ai'), variant('c3c3c3c3c3c3c3c3', release='Other.Show.S01E01.WEB'),
                          variant('a1a1a1a1a1a1a1a1', ts=AFTER_TRUST)])
        self.assertEqual(kept, ['a1a1a1a1a1a1a1a1', 'c3c3c3c3c3c3c3c3', 'a1a1a1a1a1a1a1a1'])
        self.assertEqual(self.fetched, [])

    def test_a_copy_that_cannot_be_read_or_is_short_stays(self):
        self.assertEqual(self.keep([variant('e5e5e5e5e5e5e5e5'), variant('d4d4d4d4d4d4d4d4')]), ['e5e5e5e5e5e5e5e5', 'd4d4d4d4d4d4d4d4'])
        self.assertFalse(os.path.isfile(os.path.join(self.dir, 'pool_e5e5e5e5e5e5e5e5.embcut')))

    def test_no_new_download_once_the_time_is_spent(self):
        with mock.patch.object(translate, '_EMB_CUT_BUDGET_S', -1.0):
            self.assertEqual(self.keep([variant('a1a1a1a1a1a1a1a1')]), ['a1a1a1a1a1a1a1a1'])
        self.assertEqual(self.fetched, [])

    def test_the_two_line_share_counts_cues(self):
        self.assertEqual(translate._two_line_share(CUT), (300, 0.0))
        cues, share = translate._two_line_share(HEALTHY)
        self.assertEqual(cues, 300)
        self.assertAlmostEqual(share, 1 / 3.0)

    def test_the_list_filters_the_pool_lookup_before_anything_reads_it(self):
        src = inspect.getsource(translate.list_candidates)
        call = src.index('_without_cut_embedded(info, _pool_variants, _video_ref)')
        self.assertLess(src.index('_pool_variants = pool.lookup(info)'), call)
        self.assertLess(call, src.index('_ai_variants = [v for v in _pool_variants'))


if __name__ == '__main__':
    unittest.main()
