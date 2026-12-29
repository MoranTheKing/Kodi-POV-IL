"""A file that holds another episode than its name says (MoranSubs 0.3.137).

A viewer's log, 28 Dec 2026: "How I Met Your Mother" S04E22 of the Blu-ray set. Four Hebrew subtitles of S04E22 were
compared with the file's own track and none fitted; the film shows what television (and every Hebrew subtitle) calls
S04E23. Checked with the real ones: 8 of the 9 Hebrew subtitles of S04E23 fit that file, none of the 26 of S04E21, E22
and E24.
"""
import importlib.util
import json
import os
import random
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_legacy = _load('legacy_subsync_safety_for_other_episode', ROOT / 'tools/test_subsync_remote_playback_safety.py')
_legacy.LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'
_Base = _legacy.RemotePlaybackSafety
CUT = 'cut1:' + 'c' * 32
PLAYING = 'How.I.Met.Your.Mother.S04E22.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-Group'
INFO = {'imdb_id': 'tt0460649', 'tmdb_id': '1100', 'season': '4', 'episode': '22', 'tvshow': 'How I Met Your Mother',
        'picked_release': PLAYING}
MOTHER = 'How.I.Met.Your.Mother.S04E%s.720p.BluRay.x264-SiNNERS'


def link(name, source='wizdom', language='Hebrew'):
    return urllib.parse.quote(json.dumps({'type': 'engine', 'source': source, 'language': language, 'filename': name,
                                          'download_data': {'id': name}}))


def row(name, source='Wizdom', kind='human_he', language='he'):
    return {'filename': '%s · 87%%  —  %s' % (source, name), 'language': language, '_engine_kind': kind, '_pct': 87,
            'link': link(name, source.lower(), 'Hebrew' if kind == 'human_he' else 'English')}


def lines(seed, count=360):
    """An episode's lines: (begin, end) in ms, as people speak -- no two episodes alike."""
    dice, at, out = random.Random(seed), 4000, []
    for _ in range(count):
        at += dice.choice((900, 1300, 1700, 2100, 2600, 3400, 5200)) + dice.randrange(0, 400)
        out.append((at, at + dice.randrange(700, 2400)))
        at = out[-1][1]
    return out


def stamp(ms):
    return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def srt(cues, shift=0, word='שורה'):
    return ''.join('%d\n%s --> %s\n%s %d\n\n' % (n, stamp(a + shift), stamp(b + shift), word, n)
                   for n, (a, b) in enumerate(cues, 1))


def begins(text):
    return [line.split(' --> ')[0] for line in text.splitlines() if ' --> ' in line]


THIS, NEXT, BEFORE = lines(22), lines(23), lines(21)


class Case(unittest.TestCase):
    setUp_player = _Base.setUp
    _stream_hash, _selection_snapshot = _Base._stream_hash, _Base._selection_snapshot
    _selection_matches, _bound_job, _set_pending_for = _Base._selection_matches, _Base._bound_job, _Base._set_pending_for

    def setUp(self):
        self.setUp_player()
        self.addCleanup(patch.stopall)
        self.other = self.sub.other_episode
        self.store = str(self.root / 'other_episode.json')
        patch.object(self.other, '_path', return_value=self.store).start()
        self.ku = sys.modules['resources.lib.kodi_utils']


class TheFile(Case):
    def test_the_two_beside_it(self):
        for episode, numbers in ((22, [23, 21]), ('1', [2]), ('0', []), ('', []), (None, []), ('pilot', [])):
            self.assertEqual(self.other.beside({'episode': episode}), numbers, episode)

    def test_the_file_as_that_episode(self):
        info = dict(INFO, tmdb_season='4', tmdb_episode='22', dbid='7', _list_pending=True)
        got = self.other.as_episode(info, 23)
        self.assertEqual((got['season'], got['episode'], got['picked_release']), ('4', '23', PLAYING.replace('E22', 'E23')))
        self.assertFalse({'tmdb_season', 'tmdb_episode', 'dbid', '_list_pending'} & set(got))
        self.assertEqual((info['episode'], info['picked_release'], info['dbid']), ('22', PLAYING, '7'))

    def test_every_way_of_writing_the_number(self):
        for name, wanted in (('Show.s04e22.mkv', 'Show.s04e09.mkv'), ('Show 4x22 HDTV', 'Show 4x09 HDTV'), ('Show.S4.E22.x', 'Show.S4.E09.x'),
                             ('Show.S04E221.x', None), ('Show.S14E22.x', None), ('Show.22.x', None), ('', None)):
            got = self.other.as_episode({'season': 4, 'episode': 22, 'picked_release': name}, 9)
            self.assertEqual(got.get('picked_release'), name if wanted is None else wanted, name)
        got = self.other.as_episode({'season': 4, 'episode': 22, 'label': 'x', 'filepath': 'D:/tv/Show.S04E22.mkv'}, 23)
        self.assertEqual(got['picked_release'], 'Show.S04E23.mkv')
        got = self.other.as_episode({'season': 4, 'episode': 22, 'filepath': 'https://service/x/Show.S04E22.mkv?key=1'}, 23)
        self.assertNotIn('picked_release', got)                      # (an address of a service is no name)

    def test_what_was_proven_stays(self):
        self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))
        self.other.remember(INFO, PLAYING, CUT, {'episode': 23, 'link': 'L', 'source': 'Wizdom', 'release': 'R', 'more': 1}, 1)
        with patch.object(self.other.time, 'time', return_value=self.other.time.time() + 900 * 86400):
            for playing, cut in ((PLAYING, CUT), (PLAYING, ''), ('', CUT), (PLAYING.replace('.', ' ').lower(), ''), ('another', CUT)):
                got = self.other.known(INFO, playing, cut)
                self.assertEqual({k: got[k] for k in got if k != 'at'}, {'episode': 23, 'link': 'L', 'source': 'Wizdom', 'release': 'R', 'cut': CUT})
                self.assertFalse(self.other.open_question(INFO, playing, cut))
        for change in ({'episode': '23'}, {'season': '5'}, {'imdb_id': 'tt1'}):
            self.assertIsNone(self.other.known(dict(INFO, **change), PLAYING, CUT))
        self.assertIsNone(self.other.known(INFO, 'another.release', 'cut1:' + 'd' * 32))

    def test_two_files_of_one_name(self):
        """The review of 0.3.137: the content has the last word, and a name that anybody may have given has none."""
        self.other.remember(INFO, PLAYING, CUT, {'episode': 23, 'link': 'L'}, 1)
        second = 'cut1:' + 'd' * 32
        self.assertIsNone(self.other.known(INFO, PLAYING, second))
        self.assertTrue(self.other.open_question(INFO, PLAYING, second))
        self.other.remember(INFO, PLAYING, second, {}, 3)
        self.assertEqual([bool((self.other.known(INFO, PLAYING, cut) or {}).get('link')) for cut in (CUT, second, '')], [True, False, False])
        for name in ('How I Met Your Mother S04E22 1080p BluRay', 'HIMYM S04E22 WEB-DL', 'QA.S04E22.720p.mkv', '', None):
            self.other.remember(INFO, name, CUT, {'episode': 23, 'link': 'L'}, 1)
            self.assertIsNone(self.other.known(INFO, name, ''), name)
            self.assertTrue(self.other.known(INFO, name, CUT), name)

    def test_what_cannot_be_written_stops_nothing(self):
        with patch.object(self.other.os, 'replace', side_effect=PermissionError('the list reads it')):
            self.other.remember(INFO, PLAYING, CUT, {'episode': 23, 'link': 'L'}, 1)
        self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))
        self.assertEqual(self.ku.log.call_args[1], {'level': 'WARNING'})

    def test_what_did_not_fit_is_asked_again_later(self):
        now = self.other.time.time()
        for tried, days in ((3, 14), (0, 1)):
            self.other.remember(INFO, PLAYING, CUT, {}, tried)
            for after, opened in ((60, False), (days * 86400 - 60, False), (days * 86400 + 60, True), (-86400 * 400, True)):
                with patch.object(self.other.time, 'time', return_value=now + after):
                    self.assertEqual(self.other.open_question(INFO, PLAYING, CUT), opened, (tried, after))

    def test_a_film_has_none_beside_it(self):
        for info in ({'imdb_id': 'tt1'}, dict(INFO, season=''), dict(INFO, imdb_id='', tmdb_id=''), dict(INFO, episode='0')):
            self.assertFalse(self.other.open_question(info, PLAYING, CUT), info)
            self.other.remember(info, PLAYING, CUT, {'link': 'L'})
            self.assertIsNone(self.other.known(info, PLAYING, CUT))

    def test_the_newest_are_kept_and_a_broken_file_is_begun_anew(self):
        Path(self.store).write_text('{"a": ', 'utf8')
        with patch.object(self.other, '_MOST', 6):
            for number in range(1, 9):
                with patch.object(self.other.time, 'time', return_value=1000000 + number):
                    self.other.remember(dict(INFO, episode=str(number)), PLAYING, CUT, {'episode': number, 'link': 'L%d' % number})
        self.assertEqual([bool(self.other.known(dict(INFO, episode=str(n)), PLAYING, CUT)) for n in range(1, 9)], [False] * 5 + [True] * 3)
        self.assertEqual(sorted(os.listdir(self.root)), sorted(['movie.mkv', 'other_episode.json', 'subtitle.srt']))


class ItsRows(Case):
    """What is asked of the sites, and in which order it is tried."""

    def setUp(self):
        super().setUp()
        self.bridge = types.ModuleType('resources.lib.subs_engine_bridge')
        self.bridge.providers_busy, self.bridge.wait_for_providers = Mock(return_value=False), Mock()
        self.bridge.search_quietly = Mock()
        patch.dict(sys.modules, {'resources.lib.subs_engine_bridge': self.bridge}).start()

    def test_up_to_three_human_ones_and_the_sites_that_count_last(self):
        names = [('Ktuvit', MOTHER % 23), ('OpenSubtitles', 'How.I.Met.Your.Mother.S04E23.HDTV.XviD-LOL'),
                 ('Wizdom', MOTHER % 23), ('Wizdom', 'How.I.Met.Your.Mother.S04E23.DVDRip.XviD-CLUE')]
        self.bridge.search_quietly.return_value = [row(name, site) for site, name in names] + [
            dict(row(name, 'Wizdom'), _engine_kind=kind) for kind, name in (('other', 'How.S04E23.WEB-DL.en'), ('mt_he', 'How.S04E23.WEBRip.mt'))], True
        got, whole = self.other.rows(INFO, 23)
        self.assertTrue(whole)
        self.assertEqual([(r['source'], r['release'], r['episode']) for r in got],
                         [('Wizdom', MOTHER % 23, 23), ('Wizdom', names[3][1], 23), ('OpenSubtitles', names[1][1], 23)])
        with patch.object(self.other, 'ROWS', 9): self.assertEqual([r['source'] for r in self.other.rows(INFO, 23)[0]][-1:], ['Ktuvit'])
        asked, how = self.bridge.search_quietly.call_args
        self.assertEqual((asked[0]['episode'], asked[0]['picked_release'], how), ('23', PLAYING.replace('E22', 'E23'), {}))
        payload = self.sub._decode_link(got[0]['link'])
        self.assertEqual((payload['other'], payload['filename'], payload['download_data']), (23, MOTHER % 23, {'id': MOTHER % 23}))
        self.assertTrue(self.sub._from_beside(payload))
        self.assertFalse(self.sub._from_beside(self.sub._decode_link(link(MOTHER % 23))))
        self.bridge.search_quietly.return_value = [row(names[0][1], 'Ktuvit')], False
        self.assertEqual([[r['source'] for r in self.other.rows(INFO, 23)[0]], self.other.rows(INFO, 23)[1]], [['Ktuvit'], False])

    def test_a_search_that_still_runs_is_waited_for(self):
        self.bridge.search_quietly.return_value = [], True
        self.assertEqual(self.other.rows(INFO, 23), ([], True))
        self.bridge.wait_for_providers.assert_not_called()
        self.bridge.providers_busy.return_value = True
        self.other.rows(INFO, 23)
        self.bridge.wait_for_providers.assert_called_once_with(12)

    def test_whose_it_is(self):
        self.assertIs(self.other.own({'filename': 'x'}, INFO), INFO)
        self.assertEqual(self.other.own({'other': 23}, INFO)['episode'], '23')

    def test_the_automatic_pick_takes_it_first(self):
        marked = dict(self.sub._decode_link(link(MOTHER % 23)), other=23)
        kept = {'filename': 'Wizdom · פרק 23', 'language': 'he', 'link': urllib.parse.quote(json.dumps(marked))}
        plain = [row(MOTHER % 22), row('How.I.Met.Your.Mother.S04E22.HDTV.XviD-LOL')]
        self.ku.release_conflicts_with_episode = lambda name, season, episode: 'S04E%s' % episode not in name
        with patch.object(self.sub, 'playing_release', return_value=MOTHER % 22), patch.object(self.sub, '_cached_reference_bundle', return_value={}):
            self.assertIs(self.sub.rank_ready_candidates(INFO, plain + [kept])[0], kept)
            self.assertIs(self.sub.rank_ready_candidates(INFO, plain + [row(MOTHER % 23)])[0], plain[0])
        self.assertEqual(self.sub.diverse_human_alternatives([kept] + plain, info=INFO)[0], kept['link'])
        self.assertNotIn(link(MOTHER % 23), self.sub.diverse_human_alternatives(plain + [row(MOTHER % 23)], info=INFO))


class InTheCheck(Case):
    """The step after nothing of this episode fitted, with the real reading of the file's track."""

    def setUp(self):
        super().setUp()
        self.track = [{'track': {'num': 3, 'lang': 'eng', 'codec': 'S_TEXT/UTF8'},
                       'cues': [{'start': a, 'end': b} for a, b in NEXT]}]
        self.texts = {MOTHER % 23: srt(NEXT, 1400), MOTHER % 22: srt(THIS), MOTHER % 21: srt(BEFORE)}
        self.found = {23: [row(MOTHER % 23)], 21: [row(MOTHER % 21)]}
        self.bundle = {'cues': [1], 'track_cues': self.track, 'cut_signature': CUT}
        self.now, self.shown, self.verdicts = link(MOTHER % 22), [], {}
        self.whole = {}
        self.search = Mock(side_effect=lambda info, **how: (list(self.found.get(int(info['episode']), [])), self.whole.get(int(info['episode']), True)))
        bridge = types.ModuleType('resources.lib.subs_engine_bridge')
        bridge.search_quietly, bridge.providers_busy = self.search, lambda: False
        translate = types.ModuleType('resources.lib.translate')
        translate.resolve = self.resolve
        ku = self.ku
        ku.get_current_subtitle = lambda: self.now
        ku.set_current_subtitle = lambda value, renew=False: setattr(self, 'now', value)
        ku.current_subtitle_selection = lambda **how: self._selection_snapshot()
        ku.apply_subtitle_file = lambda path, **how: self.shown.append(Path(path).read_text('utf8')) or True
        ku.notify = Mock()
        patch.dict(sys.modules, {'resources.lib.subs_engine_bridge': bridge, 'resources.lib.translate': translate}).start()
        sub = self.sub
        for name, value in (('_job_matches_current', lambda job: True), ('_job_stream_is_current', lambda job: True),
                            ('_selection_matches', lambda selection: True), ('_cached_reference_bundle', lambda info: self.bundle),
                            ('_known_cut_signature', lambda *a: CUT), ('playing_release', lambda info: PLAYING), ('enabled', lambda: True),
                            ('_load_verdicts', lambda: self.verdicts), ('_tournament_candidate_text', self.text_of),
                            ('_store_verdict', lambda key, value: self.verdicts.__setitem__(key, dict(value, v=sub._VERDICT_VERSION)))):
            patch.object(sub, name, side_effect=value).start()

    def text_of(self, info, its, cache_only=False):
        payload = self.sub._decode_link(its)
        return self.texts.get(payload['filename'], ''), payload

    def resolve(self, its, info, selection=None, **how):
        """translate.resolve() of a Hebrew row: the file, through process() like every one of them."""
        path = self.root / 'delivered.he.srt'
        path.write_text(self.text_of(info, its)[0], 'utf8')
        return self.sub.process(info, str(path), '', selection=selection)[0]

    def job(self, auto=True, **more):
        return self._bound_job(**dict({'key': 'k', 'path': str(self.subtitle), 'playing': PLAYING, 'info': dict(INFO), 'auto': auto, 'fallback_links': []}, **more))

    def test_the_right_ones_come_by_themselves(self):
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual([call[0][0]['episode'] for call in self.search.call_args_list], ['23'])
        self.assertEqual(self.sub._decode_link(self.now)['filename'], MOTHER % 23)
        self.assertEqual(len(self.shown), 1)
        off = [abs(a - b) for a, b in zip(map(self.ms, begins(self.shown[0])), (a for a, _ in NEXT))]
        self.assertLess(max(off), 120)                                   # exactly on the film's own lines, not 1.4 s later
        self.assertEqual([call[0][0] for call in self.ku.notify.call_args_list], ['נראה שבקובץ הזה נמצא פרק 23. הכתוביות הוחלפו בהתאם.'])
        self.assertEqual(self.other.known(INFO, PLAYING)['link'], self.now)

    @staticmethod
    def ms(text):
        hours, minutes, rest = text.replace(',', '.').split(':')
        return int(round((int(hours) * 3600 + int(minutes) * 60 + float(rest)) * 1000))

    def test_the_second_evening_they_are_not_moved_twice(self):
        """Before 0.3.137 process() gave the corrected copy of what it knew already, and the tournament moved that once more."""
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.now, self.search.side_effect = link(MOTHER % 22), KeyError('known already')
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual(self.shown[0], self.shown[1])
        self.assertNotEqual(begins(self.shown[0]), begins(self.texts[MOTHER % 23]))

    def test_whoever_picked_by_hand_is_told(self):
        before = self.now
        self.assertFalse(self.sub._apply_other_episode(self.job(auto=False)))
        self.assertEqual((self.shown, self.now), ([], before))
        self.assertEqual([call[0][0] for call in self.ku.notify.call_args_list], ['נראה שבקובץ הזה נמצא פרק 23. הכתוביות שלו בראש הרשימה.'])
        self.now = self.other.known(INFO, PLAYING, CUT)['link']           # ...and then picked it
        self.assertFalse(self.sub._apply_other_episode(self.job(auto=False)))
        self.assertEqual(self.ku.notify.call_count, 1)

    def test_what_is_on_screen_agrees_with_it(self):
        """The viewer's subtitle of another release has the lines of the proven one: it stays, and is known to be right."""
        self.found[23] = [row('How.I.Met.Your.Mother.S04E23.WEB.x264')]
        self.texts['How.I.Met.Your.Mother.S04E23.WEB.x264'] = srt(NEXT)                      # (as the film has them)
        self.subtitle.write_text(srt(NEXT, 40, 'מילה'), 'utf8')
        job = self.job()
        self.assertFalse(self.sub._apply_other_episode(job))
        self.assertEqual((job['_kept_by_alternate']['proven_by'], self.shown), ('How.I.Met.Your.Mother.S04E23.WEB.x264', []))

    def test_the_one_before(self):
        self.track[0]['cues'] = [{'start': a, 'end': b} for a, b in BEFORE]
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual((self.sub._decode_link(self.now)['other'], self.other.known(INFO, PLAYING)['episode']), (21, 21))

    def test_neither_fits_and_nobody_asks_again(self):
        self.track[0]['cues'] = [{'start': a, 'end': b} for a, b in lines(77)]
        for _ in range(2):
            self.assertFalse(self.sub._apply_other_episode(self.job()))
        self.assertEqual([call[0][0]['episode'] for call in self.search.call_args_list], ['23', '21'])
        self.assertFalse(self.other.open_question(INFO, PLAYING, CUT))
        self.assertEqual((self.shown, self.ku.notify.call_count), ([], 0))
        with patch.object(self.other.time, 'time', return_value=self.other.time.time() + 2 * 86400):
            self.assertFalse(self.other.open_question(INFO, PLAYING, CUT))

    def test_nothing_to_try_is_asked_again_the_next_day(self):
        self.found = {}
        self.assertFalse(self.sub._apply_other_episode(self.job()))
        self.assertFalse(self.other.open_question(INFO, PLAYING, CUT))
        with patch.object(self.other.time, 'time', return_value=self.other.time.time() + 2 * 86400):
            self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))

    def test_a_site_that_did_not_answer_is_asked_again_the_next_day(self):
        """The one that fits may be the very one that was not shown."""
        self.found[23], self.whole[23] = [], False
        self.assertFalse(self.sub._apply_other_episode(self.job()))
        self.assertEqual(self.search.call_count, 2)
        self.assertFalse(self.other.open_question(INFO, PLAYING, CUT))
        with patch.object(self.other.time, 'time', return_value=self.other.time.time() + 2 * 86400):
            self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))

    def test_the_viewer_has_gone_on_meanwhile(self):
        for name in ('_job_stream_is_current', '_job_matches_current'):
            for found in ([], [row(MOTHER % 23)]):
                def left(info, **how):
                    getattr(self.sub, name).configure_mock(side_effect=lambda job: False)
                    return found, True
                self.search.reset_mock()
                self.search.side_effect = left
                self.assertFalse(self.sub._apply_other_episode(self.job()))
                getattr(self.sub, name).configure_mock(side_effect=lambda job: True)
                self.assertEqual(self.search.call_count, 1)                    # (nor is the other one looked for)
                self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))
                self.assertEqual((self.shown, self.ku.notify.call_count), ([], 0))

    def test_gone_while_a_subtitle_came(self):
        self.sub._tournament_candidate_text.side_effect = lambda info, its, **how: (
            self.sub._job_stream_is_current.configure_mock(side_effect=lambda job: False), self.text_of(info, its))[1]
        for auto in (True, False):
            self.assertFalse(self.sub._apply_other_episode(self.job(auto=auto)))
            self.sub._job_stream_is_current.configure_mock(side_effect=lambda job: True)
            self.assertTrue(self.other.open_question(INFO, PLAYING, CUT))
        self.assertEqual((self.shown, self.ku.notify.call_count), ([], 0))

    def test_a_second_file_of_the_same_name(self):
        """It holds what its name says; the first one held the next episode. Found by its name, that one's subtitle is on screen."""
        first = self.sub._decode_link(link(MOTHER % 23))
        proven = {'episode': 23, 'link': urllib.parse.quote(json.dumps(dict(first, other=23))), 'source': 'Wizdom', 'release': MOTHER % 23}
        for auto in (True, False):
            self.other.remember(INFO, PLAYING, 'cut1:' + 'd' * 32, proven, 1)
            self.now, self.track[0]['cues'] = proven['link'], [{'start': a, 'end': b} for a, b in THIS]
            self.assertFalse(self.sub._apply_other_episode(self.job(auto=auto)))
            self.assertEqual((self.shown, self.ku.notify.call_count), ([], 0))            # "holds episode 23" would be untrue
            self.assertFalse((self.other.known(INFO, PLAYING, CUT) or {}).get('link'))
            self.assertIsNone(self.other.first_row(dict(INFO)))
            os.remove(self.store)

    def test_the_file_that_was_read_last_speaks_for_the_name(self):
        """The next evening only the name is known at first: the subtitle of the one that played last comes at once."""
        first, second = 'cut1:' + 'd' * 32, CUT
        self.bundle['cut_signature'] = first
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual(self.other.known(INFO, PLAYING)['episode'], 23)
        self.bundle['cut_signature'], self.track[0]['cues'] = second, [{'start': a, 'end': b} for a, b in THIS]
        self.assertTrue(self.sub._apply_verified_human_fallback(self.job(fallback_links=[link(MOTHER % 22)])))
        self.assertEqual(self.sub._decode_link(self.now)['filename'], MOTHER % 22)
        self.assertEqual([(self.other.known(INFO, *what) or {}).get('link') is not None for what in ((PLAYING,), (PLAYING, second), (PLAYING, first))], [False, False, True])
        lol = 'How.I.Met.Your.Mother.S04E22.HDTV.XviD-LOL'
        self.texts[lol] = srt(THIS, 700)
        with patch.object(self.other, '_write') as wrote:                 # (one of this episode for another: as with every film)
            self.assertTrue(self.sub._apply_verified_human_fallback(self.job(fallback_links=[link(lol)])))
            self.assertEqual((self.sub._decode_link(self.now)['filename'], wrote.call_count), (lol, 0))
        self.bundle['cut_signature'], self.track[0]['cues'] = first, [{'start': a, 'end': b} for a, b in NEXT]
        self.search.reset_mock()
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual((self.other.known(INFO, PLAYING)['episode'], self.search.call_count), (23, 0))
        with patch.object(self.other, '_write', side_effect=KeyError('nothing new')) as wrote:
            self.now = link(MOTHER % 22)
            self.assertTrue(self.sub._apply_other_episode(self.job()))
            self.assertTrue(self.sub._apply_verified_human_fallback(self.job(fallback_links=[self.other.known(INFO, PLAYING)['link']])))
            self.assertEqual(wrote.call_count, 0)
        # one that a site's reference chose says nothing about the file
        self.assertTrue(self.sub._apply_verified_human_fallback(self.job(fallback_links=[link(MOTHER % 22)]), reference={
            'text': self.texts[MOTHER % 22], 'tier': 'exact', 'release': PLAYING}))
        self.assertEqual(self.other.known(INFO, PLAYING)['episode'], 23)

    def test_one_that_was_known_by_name_gives_way_to_the_proven_one(self):
        first = self.sub._decode_link(link(MOTHER % 23))
        self.now, self.track[0]['cues'] = urllib.parse.quote(json.dumps(dict(first, other=23))), [{'start': a, 'end': b} for a, b in BEFORE]
        self.assertTrue(self.sub._apply_other_episode(self.job()))
        self.assertEqual(self.sub._decode_link(self.now)['other'], 21)

    def test_where_nothing_is_asked(self):
        def never(job=None, **bundle):
            with patch.dict(self.bundle, bundle):
                self.assertFalse(self.sub._apply_other_episode(job or self.job()))
        film = self.job(); film['info'] = {'imdb_id': 'tt1', 'picked_release': 'Film.2026.1080p'}
        never(film)
        never(track_cues=[])                                               # no track of its own
        never(track_cues=[dict(self.track[0], cues=self.track[0]['cues'][:5])])
        never(cut_signature='')
        with patch.object(self.sub.double_part, 'playing', return_value={'first': 22, 'last': 23}): never()
        for name in ('_job_matches_current', '_job_stream_is_current'):
            with patch.object(self.sub, name, return_value=False): never()
        self.search.assert_not_called()
        self.assertFalse(os.path.exists(self.store))

    def test_a_check_that_once_found_nothing_is_made_once_more(self):
        """Files from before 0.3.137: their answer is kept, and nobody had looked beside."""
        self.subtitle.write_text(self.texts[MOTHER % 22], 'utf8')
        key = self.sub._cache_key(self.texts[MOTHER % 22], PLAYING, CUT)
        self.verdicts[key] = {'status': self.sub.sync_align.STATUS_UNKNOWN, 'v': self.sub._VERDICT_VERSION, 'diag': 'no'}
        with patch.object(self.sub, '_enqueue_deep', return_value=True) as queued, patch.object(self.sub, '_mark_pending', return_value=True):
            self.sub.process(dict(INFO), str(self.subtitle), '')
            self.assertEqual(queued.call_count, 1)
            with patch.dict(self.bundle, track_cues=[]): self.sub.process(dict(INFO), str(self.subtitle), '')
            self.other.remember(INFO, PLAYING, CUT, {}, 2)
            self.sub.process(dict(INFO), str(self.subtitle), '')
            self.assertEqual(queued.call_count, 1)


class TheWorker(Case):
    """When it is asked: after this episode's own subtitles, before the archive's translations."""

    def setUp(self):
        super().setUp()
        self.steps, self.answers = [], {}
        for name in ('_apply_verified_human_fallback', '_apply_other_episode', '_apply_proven_pool_fallback'):
            patch.object(self.sub, name, side_effect=lambda job, name=name, **how: self.step(job, name)).start()
        patch.object(self.sub, '_record_delivery').start()

    def step(self, job, name):
        self.steps.append(name[7:])
        answer = self.answers.get(name[7:], False)
        if answer == 'kept':
            job['_kept_by_alternate'] = {'proven_by': 'R'}
        return answer is True

    def work(self, verdict, **more):
        unknown = self.sub.sync_align.STATUS_UNKNOWN
        del self.steps[:], self.successful_status[:]
        job = self._bound_job(key='k', path=str(self.subtitle), playing=PLAYING, info=dict(INFO), auto=True, release='R', **more)
        self._set_pending_for(job)
        with patch.object(self.sub, '_deep_verify', return_value=(str(self.subtitle), {'status': unknown} if verdict == 'new' else None)), \
                patch.object(self.sub, '_load_verdicts', return_value={'k': {'status': unknown, 'v': self.sub._VERDICT_VERSION}} if verdict == 'known' else {}), \
                patch.object(self.sub, '_verify_file_bundle', return_value=({'status': unknown}, 'T', 9)), \
                patch.object(self.sub, '_probe_reference_bundle', return_value={'cues': [1], 'track_cues': [1], 'cut_signature': CUT}):
            self.sub.run_deep_job(job)
        return self.steps[:], [state for state, _source in self.successful_status]

    def test_the_order(self):
        own, beside, archive = 'verified_human_fallback', 'other_episode', 'proven_pool_fallback'
        for verdict in ('new', 'known'):
            self.answers = {}
            self.assertEqual(self.work(verdict), ([own, beside, archive], ['unverified']), verdict)
            self.answers = {own: True}
            self.assertEqual(self.work(verdict), ([own], []), verdict)
            self.answers = {beside: True}
            self.assertEqual(self.work(verdict), ([own, beside], []), verdict)
            self.answers = {own: 'kept'}                                   # what is on screen agrees with a proven one
            self.assertEqual(self.work(verdict), ([own], ['confirmed']), verdict)
            self.answers = {beside: 'kept'}
            self.assertEqual(self.work(verdict), ([own, beside], ['confirmed']), verdict)

    def test_a_name_that_was_trusted_and_does_not_fit(self):
        self.answers = {'other_episode': True}
        self.assertEqual(self.work('', file_only=True)[0], ['other_episode'])                             # (nothing else was found)
        self.assertEqual(self.work('', file_only=True, fallback_links=['L'])[0], ['verified_human_fallback', 'other_episode'])
        self.answers = {'verified_human_fallback': 'kept'}
        self.assertEqual(self.work('', file_only=True, fallback_links=['L'])[0], ['verified_human_fallback'])

    def test_the_queue_knows_who_picked(self):
        selection, jobs = self._selection_snapshot(), []
        with patch.object(self.sub, '_queue_dir', return_value=str(self.root), create=True), \
                patch.object(self.sub.json, 'dump', side_effect=lambda job, *a, **k: jobs.append(job)):
            for links in (None, [], ['L']):
                self.sub._enqueue_deep(dict(INFO), str(self.subtitle), 'R', PLAYING, repr(links), selection=selection, fallback_links=links)
        self.assertEqual([(job['auto'], job['fallback_links']) for job in jobs], [(False, []), (True, []), (True, ['L'])])


_subs = _load('moransubs_for_other_episode', ROOT / 'tests/test_moransubs_double_file.py')


class InTheList(_subs.Case):
    def setUp(self):
        super().setUp()
        self.addCleanup(patch.stopall)
        self.kept = {'episode': 23, 'link': urllib.parse.quote(json.dumps(dict(json.loads(urllib.parse.unquote(link(MOTHER % 23, 'ktuvit'))), other=23))),
                     'source': 'Ktuvit', 'release': MOTHER % 23}
        self.fake('subs_engine_bridge', types.SimpleNamespace(
            enabled=lambda: True, embedded_candidates=lambda info: [], search=lambda info, **how: [row(MOTHER % 22, 'Ktuvit'), row('x.en', 'Wizdom', 'other', 'en')]))
        self.pool = types.SimpleNamespace(use_enabled=lambda: False, share_enabled=lambda: True, enqueue_harvest=Mock())
        t = _subs.translate
        patch.object(t, 'pool', self.pool).start()
        patch.object(t, 'local_subs', types.SimpleNamespace(find_alongside=lambda path: [], find_in_temp=lambda: [])).start()
        for name, value in (('get_setting', lambda key, default='': default), ('get_bool', lambda key, default=False: default),
                            ('hebrew_subtitle_wanted', lambda: True), ('get_current_subtitle', lambda: '')):
            patch.object(_subs.ku, name, value).start()
        self.badges = Mock()
        self.fake('he_sub_match', types.SimpleNamespace(merge_names=self.badges))

    def listed(self):
        return [(r['filename'], r['link']) for r in _subs.translate.list_candidates(dict(INFO), modal_progress=False) if r['language'] == 'he']

    def test_it_stands_first_and_says_why(self):
        other = _subs.MODS['resources.lib.other_episode']
        with patch.object(other, '_path', return_value=__file__), patch.object(other, 'known', return_value=dict(self.kept)):
            got = self.listed()
        self.assertEqual(got[0], ('Ktuvit · פרק 23 · מתאים לקובץ הזה · 100%  —  ' + MOTHER % 23, self.kept['link']))
        self.assertEqual([name.split('—')[-1].strip() for name, _ in got], [MOTHER % 23, MOTHER % 22])
        harvested = [call[0][1]['filename'] for call in self.pool.enqueue_harvest.call_args_list]
        self.assertEqual(harvested, [MOTHER % 22])                       # (the archive would keep it as a subtitle of S04E22)
        self.assertEqual([len(call[0][1]) for call in self.badges.call_args_list], [1])       # (nor does it speak for the other sources)

    def test_the_list_of_a_file_that_was_read_goes_by_what_it_holds(self):
        """Seen before by its address: another file that happened to bear this name says nothing about it."""
        other, asked = _subs.MODS['resources.lib.other_episode'], Mock(return_value=None)
        for cut in ('', CUT):
            with patch.object(other, '_path', return_value=__file__), patch.object(other, 'known', asked), \
                    patch.object(_subs.subsync, 'playing_release', return_value=PLAYING), patch.object(_subs.subsync, '_known_cut_signature', return_value=cut):
                self.listed()
            self.assertEqual(asked.call_args[0][1:], (PLAYING, cut))

    def test_a_list_as_it_always_was(self):
        other = _subs.MODS['resources.lib.other_episode']
        for what in ({'return_value': None}, {'return_value': {'at': 1, 'till': 2}}, {'side_effect': KeyError('x')}):
            with patch.object(other, '_path', return_value=__file__), patch.object(other, 'known', **what):
                self.assertEqual(len(self.listed()), 1, what)
        with patch.object(other, '_path', return_value='no such file'), patch.object(other, 'known', side_effect=AssertionError):
            self.assertEqual(len(self.listed()), 1)

    def test_an_automatic_pick_without_others_is_still_one(self):
        process = Mock(return_value=('path', None))
        with patch.object(_subs.subsync, 'process', process):
            for links in (None, [], ['L']):
                _subs.translate._sync_hebrew_delivery(dict(INFO), 'path', 'R', selection={'token': 't'}, fallback_links=links)
        self.assertEqual([call[1].get('fallback_links') for call in process.call_args_list], [None, [], ['L']])


del _Base     # unittest would otherwise collect (and run) the legacy suite from this module


if __name__ == '__main__':
    unittest.main()
