"""A film's own Hebrew track (MoranSubs 0.3.139): Kodi draws it from left to right, so a copy of it that carries its direction takes
its place -- only when it needs one, and never against a choice of the viewer's."""

import base64
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_embedded_steps as steps
import test_kodi22_subtitles as kodi22
from test_provisioning_gate import _load_function


ADDON = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai'
RLE, PDF, RLM = '\u202b', '\u202c', '\u200f'
BARE = ['- שלום.', 'מה שלומך?', 'הכול בסדר, תודה.', 'אז נתראה מחר.']


def around(cache={}):
    """The package, for what the module fetches only when it needs it."""
    if not cache:
        cache.update(kodi22.package(embedded_extract=steps.load_translate('embedded_extract')))
    return patch.dict(sys.modules, cache)


def track(lines, every_ms=4000, first_ms=2000):
    return '\n\n'.join(steps.cue(i + 1, first_ms + i * every_ms, line) for i, line in enumerate(lines)) + '\n'


class Drawn(unittest.TestCase):
    """Which lines does Kodi draw with a mark at the wrong end?"""

    @classmethod
    def setUpClass(cls):
        cls.own = steps.load_translate('own_hebrew')

    def test_lines_that_need_their_direction(self):
        for line in ('תעביר לי את זה.', '- כן', '-כן, בטח', 'מה שלומך?', 'רגע!', 'הוא אמר: "די".', '<i>שלום.</i>', '{\\an8}שלום.',
                     'זה קרה ב-1984.', 'הוא גר ב-New York עכשיו', RLM + 'שלום.', '...ואז הלכתי.', 'רגע…'):
            self.assertEqual(self.own.drawn(track([line])), (1, 0), line)

    def test_lines_that_look_right_as_they_are(self):
        for line in (RLE + 'תעביר לי את זה.' + PDF, RLE + '- כן' + PDF, '\u2067מה שלומך?\u2069', RLM + 'שלום.' + RLM, RLM + '- כן',
                     '.תעביר לי את זה', '?מה שלומך', '<i>' + RLE + 'שלום.' + PDF + '</i>'):
            self.assertEqual(self.own.drawn(track([line])), (0, 1), line)

    def test_lines_that_say_nothing(self):
        for line in ('שלום לך', 'Hello.', '- Yes.', '♪ ♪', '...ואז הלכתי', '123.'):
            self.assertEqual(self.own.drawn(track([line])), (0, 0), line)

    def test_the_track_is_judged_by_its_lines(self):
        verdict, good = self.own.verdict, [RLE + line + PDF for line in BARE]
        self.assertIs(verdict(track(BARE)), True)
        self.assertIs(verdict(track(good)), False)
        self.assertIs(verdict(track(BARE + good)), False)                   # (somebody took care of it: hands off)
        self.assertIs(verdict(track(BARE * 3 + good)), True)
        self.assertIsNone(verdict(track(BARE[:2] + ['שלום לך'] * 20)))      # not enough to tell yet...
        self.assertIs(verdict(track(BARE[:2]), whole=True), True)           # ...but this is all there is
        self.assertIs(verdict(track(good[:1]), whole=True), False)
        self.assertIs(verdict('', whole=True), False)
        # a track that says nothing for so long is not read to its end for it
        self.assertIsNone(verdict(track(['שלום לך'] * 199)))
        self.assertIs(verdict(track(['שלום לך'] * 200)), False)
        self.assertIs(verdict(track(['שלום לך'] * 200 + BARE[:2])), True)


class Film(object):
    """A film that plays: its player, its text tracks, what stands on the screen, the choice that was made -- and a provider that
    hands the track over in windows. Time passes only when somebody waits or reads. The player does what it is asked in the order it
    was asked, and when it gets to it (`slow`: the how-manieth file -> the seconds until it is taken)."""

    def __init__(self, own, folder, lines=BARE * 75, tracks=('en', 'he'), kind='S_TEXT/UTF8', beside=()):
        self.own, self.folder = own, folder
        self.lines, self.kind = list(lines), kind
        self.tracks = [{'lang': lang, 'codec': kind, 'num': 3 + i} for i, lang in enumerate(tracks)]
        self.list = [(lang, 'A film (External)') for lang in beside] + [(lang, '') for lang in tracks]
        self.current, self.on = next((i for i, one in enumerate(self.list) if one == ('he', '')), 0), True
        self.at, self.now, self.length = 0.0, 1000.0, 1300.0
        self.token, self.picked, self.playing, self.stopping = 'pick-1', 'the row', 'film-1', False
        self.home, self.settings = {}, {}
        self.info = {'picked_release': 'A.Film.2024.1080p.WEB.mkv', 'imdb_id': 'tt1', 'tmdb_id': '7', 'title': 'A film'}
        self.policy = {'try_extract': True, 'allow_http': True}
        self.address = 'https://example.invalid/a.mkv'
        self.readings, self.windows, self.shown, self.log = 0, [], [], []
        self.said = set()                       # what a reading that somebody waits for finds: is this the quiet one
        self.happens = {}                       # window number -> what the viewer does while it is read
        self.later = []                         # (second of the film, what happens then)
        self.lasts = {}                         # window number -> the seconds it takes, when it is not two
        self.breaks = 0                         # readings that break off after their second window, or before the end
        self.slow, self.queue, self.files, self.asked = {}, [], 0, 0
        self.loses = 0                          # whole copies that never reach the player
        self.holds = {}                         # name in the list -> lines in the file when the player took it

    # -- Kodi

    def isPlayingVideo(self):
        return self.at is not None

    def getTime(self):
        return self.at

    def getTotalTime(self):
        return self.length

    def ask(self, what, after=0.0):
        self.queue.append((self.now + after, what))                         # (each waits for the ones before it)
        self.settle()

    def settle(self, all_of_it=False):
        while self.queue and (all_of_it or self.queue[0][0] <= self.now):
            self.queue.pop(0)[1]()
        return self

    def takes(self, place):
        """The viewer takes a track in Kodi's own list."""
        self.ask(lambda: vars(self).update(current=place, on=True))

    def switches(self, on):
        self.ask(lambda: vars(self).update(on=on))

    def gets(self, name, language='he'):
        """A file is handed to the player (ours, or somebody else's)."""
        def taken():
            called = ' '.join(re.split(r'[ .-]+', re.sub(r'(\.he)?\.srt$', '', name))) + ' (External)'
            if (language, called) not in self.list:
                self.list.append((language, called))
            if os.path.isfile(os.path.join(self.folder, name)):
                self.holds[called] = Path(self.folder, name).read_text(encoding='utf-8').count('-->')
            self.on = True                      # Kodi: the file is in the list now, and that it goes on the screen is an order of its own,
            self.queue.append((self.now, lambda: setattr(self, 'current', self.list.index((language, called)))))    # behind the others
        self.files += 1
        self.ask(taken, self.slow.get(self.files, 0.0))

    def rpc(self, text):
        asked = json.loads(text)
        self.settle()
        if asked['method'] == 'Player.SetSubtitle':
            assert asked['params']['enable'] is False                       # (the switch is the viewer's)
            self.asked += 1
            self.ask(lambda: vars(self).update(current=asked['params']['subtitle']))
            return json.dumps({'result': 'OK'})
        every = [{'index': i, 'language': language, 'name': name} for i, (language, name) in enumerate(self.list)]
        return json.dumps({'result': {'currentsubtitle': every[self.current], 'subtitleenabled': self.on, 'subtitles': every}})

    def sleep(self, seconds):
        self.now += seconds
        if self.at is not None:
            self.at = self.at + seconds if self.at + seconds < self.length else None      # (the film is over)
        while self.later and (self.at is None or self.at >= self.later[0][0]):
            self.later.pop(0)[1]()
        self.settle()

    # -- the add-on around it

    def apply(self, path, selection=None, abandon_on_failure=True):
        if selection['token'] != self.token:
            return False
        self.shown.append(Path(path).read_text(encoding='utf-8'))
        if self.loses and self.shown[-1].count('-->') == len(self.lines):
            self.loses -= 1
            return True
        self.gets(os.path.basename(path))
        return True

    def extract(self, info, lang, pick, allow_http=True, steps=None, cancelled=None, why=None, reference=None):
        self.readings += 1
        self.said.add(bool(self.home.get('povil.own_hebrew')))
        chosen = pick(self.tracks)
        if chosen is None or lang != 'he':
            why['reason'] = 'no_text'
            return None
        starts = [2000 + i * 4000 for i in range(len(self.lines))]
        got, windows = set(), 0

        def text(some):
            return '\n\n'.join(globals()['steps'].cue(i + 1, s, self.lines[i]) for i, s in enumerate(starts) if s in some) + '\n'
        if steps is not None:
            steps.timeline(starts)
            while not cancelled() and not reference({}):
                span = steps.window()
                if self.breaks and (span is None or windows == 2):
                    self.breaks -= 1
                    return None
                if span is None:
                    break
                windows += 1
                new = {s for s in starts if span[0] <= s <= span[1]} - got
                self.windows.append(len(new))
                self.happens.pop(len(self.windows), lambda: None)()
                for _ in range(self.lasts.get(len(self.windows), 2) // 2):
                    self.sleep(2.0)
                    steps.check()               # (somebody looks every two seconds)
                got |= new
                steps.feed(text(got))
            else:
                return None
        path = os.path.join(self.folder, 'whole.srt')
        Path(path).write_text(text(set(starts)), encoding='utf-8')
        return path

    def play(self, stream=None, token='pick-1'):
        own = self.own
        window = types.SimpleNamespace(getProperty=lambda n: self.home.get(n, ''), setProperty=self.home.__setitem__,
                                       clearProperty=lambda n: self.home.pop(n, None))
        kodi = types.SimpleNamespace(
            Player=lambda: self, executeJSONRPC=self.rpc, getLocalizedString={21602: '(External)'}.get)
        with around(), patch.object(own, 'xbmc', kodi), \
                patch.object(own, 'closing', types.SimpleNamespace(now=lambda: self.stopping)), \
                patch.object(own, 'time', types.SimpleNamespace(time=lambda: self.now, sleep=self.sleep)), \
                patch.multiple(own.kodi_utils, _home_window=lambda: window, cache_dir=lambda: self.folder,
                               get_setting=lambda name, default='': self.settings.get(name, default),
                               apply_subtitle_file=self.apply, log=lambda text, level='INFO': self.log.append(text),
                               _current_stream_hash=lambda: self.playing, get_current_subtitle=lambda: self.picked,
                               subtitle_selection_matches=lambda token, link, stream: (token, stream) == (self.token, self.playing)), \
                patch.multiple(own.translate, _embedded_translation_policy=lambda: self.policy,
                               _playing_video_url=lambda info: self.address, _extract_embedded_srt=self.extract):
            own.run(self.info, self.current if stream is None else stream, {'token': token, 'link_hash': 'l', 'stream_hash': 'film-1'})
        return self

    # -- what the viewer has

    def on_screen(self):
        """...when the player has done all it was asked."""
        self.settle(True)
        language, name = self.list[self.current]
        return ('off' if not self.on else 'the copy' if ' embedded ' in name else 'a file beside it' if name.startswith('A film')
                else name or language)


    def half_a_copy(self):
        """Does one stand there, when the player has done all it was asked?"""
        self.settle(True)
        return self.holds.get(self.list[self.current][1], len(self.lines)) < len(self.lines)


class WhateverHappens(unittest.TestCase):
    """Evenings by fixed dice: the viewer does a thing or two at any moment, the provider breaks off, the player is late, the add-on is
    stopped. (One that fails can be played again by its number.)"""

    def evening(self, own, folder, number, latest):
        dice = random.Random(number)
        film = Film(own, folder)
        film.info = dict(film.info, imdb_id='tt-%d' % number)
        film.slow = {n: dice.choice((0.0, 0.2, 0.6, latest)) for n in range(1, 30)}
        film.breaks = dice.choice((0, 0, 1, 2, 99))
        film.lasts = {n: dice.choice((2, 2, 4, 10)) for n in range(1, 30)}
        did = []

        def again():
            film.token = 'pick-%d' % (len(did) + 1)
            film.takes(1)
            film.play(stream=1, token=film.token)

        def another(comes=None, picked='another row'):
            film.token, film.picked = 'pick-%d' % (len(did) + 1), picked
            if comes is not None:
                then(film.at + comes, lambda: film.gets('Another.Release.he.srt'))

        def then(at, what):
            film.later.append((at, what))
            film.later.sort(key=lambda one: one[0])
        can = {'off': lambda: film.switches(False), 'on': lambda: film.switches(True), 'English': lambda: film.takes(0),
               "the film's own": lambda: film.takes(1), 'a jump': lambda: setattr(film, 'at', dice.uniform(1, 1200)), 'again': again,
               'another': lambda: another(dice.choice((0.0, 1.5, 12.0))), 'one that never comes': another, 'one that fails': lambda: another(picked=''),
               'the place is wanted': lambda: film.home.__setitem__('povil.own_hebrew.stop', '1'),
               'the add-on is stopped': lambda: setattr(film, 'stopping', True)}

        def does(what):
            if film.at is not None and not (film.stopping and what.split()[0] in ('again', 'another', 'one')):       # (our own window)
                did.append((round(film.at, 1), what))
                can[what]()
        for _ in range(dice.randint(1, 3)):
            then(dice.choice((dice.uniform(0.2, 12), dice.uniform(0.2, 90), dice.uniform(0.2, 700))),
                 lambda what=dice.choice(sorted(can)): does(what))
        film.play()
        while film.later and film.at is not None:                           # (the evening goes on when the work is done)
            film.sleep(1.0)
        return film, did

    def test_half_a_copy_is_never_what_stays(self):
        own, folder = steps.load_translate('own_hebrew'), tempfile.mkdtemp(prefix='povil-own-')
        self.addCleanup(shutil.rmtree, folder, True)
        for number in range(200):
            film, did = self.evening(own, folder, number, (0.6, 3.0)[number % 2])
            if film.at is not None and film.playing == 'film-1':
                self.assertFalse(film.half_a_copy(), (number, did, film.log[-3:]))
            if did and did[-1][1] == 'off' and 'another' not in [what for _, what in did]:      # (that one's file switches them on)
                self.assertEqual(film.on_screen(), 'off', (number, did))


class OnTheScreen(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.own = steps.load_translate('own_hebrew')

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='povil-own-')
        self.addCleanup(shutil.rmtree, self.folder, True)

    def film(self, *a, **k):
        return Film(self.own, self.folder, *a, **k)

    def kept(self):
        folder = os.path.join(self.folder, 'own_hebrew')
        return sorted(os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder)) if os.path.isdir(folder) else []

    def test_the_copy_takes_the_tracks_place(self):
        film = self.film().play()
        self.assertEqual(film.on_screen(), 'the copy')
        self.assertGreaterEqual(len(film.shown), 2)                         # first the stretch that was read, then all of it
        self.assertLess(film.shown[0].count('-->'), 300)
        whole = film.shown[-1]
        self.assertEqual(whole.count('-->'), 300)
        # the same words at the same times, each line with its direction
        times = [line for line in whole.splitlines() if '-->' in line]
        self.assertEqual(times, [line for line in track(film.lines).splitlines() if '-->' in line])
        said = [line for line in whole.splitlines() if self.own._HEBREW.search(line)]
        self.assertEqual(said, [RLE + line + PDF for line in film.lines])
        # few lines are enough to tell whether it needs a copy at all; two files are enough for the player's list
        self.assertLessEqual(film.windows[0], 20)
        self.assertLessEqual(len(film.list), 4)
        self.assertEqual((film.said, film.home), ({True}, {'povil.own_hebrew.last': 'done'}))

    def test_the_second_time_nothing_is_read(self):
        self.film().play()
        again = self.film()
        again.info = dict(again.info, picked_release='A Film 2024 1080p WEB.')      # (written otherwise when it is played again)
        again.play()
        self.assertEqual((again.readings, again.on_screen(), len(again.shown)), (0, 'the copy', 1))
        self.assertEqual(again.shown[0].count('-->'), 300)
        self.assertLess(again.at, 5)

    def test_another_film_does_not_get_it(self):
        self.film().play()
        for other in ({'imdb_id': 'tt2'}, {'season': '1', 'episode': '2'}, {'picked_release': 'A.Film.2024.2160p.WEB.mkv'}):
            film = self.film()
            film.info = dict(film.info, **other)
            self.assertEqual(film.play().readings, 1, other)
        longer = self.film()
        longer.length += 40
        self.assertEqual(longer.play().readings, 1)

    def test_a_track_that_looks_right_stays(self):
        film = self.film([RLE + line + PDF for line in BARE * 75]).play()
        self.assertEqual((film.on_screen(), film.shown, film.windows), ('he', [], [20]))
        self.assertEqual(self.kept(), [0])
        again = self.film([RLE + line + PDF for line in BARE * 75]).play()  # known from the first time
        self.assertEqual((again.readings, again.on_screen()), (0, 'he'))

    def test_subtitles_that_are_switched_off_stay_off(self):
        film = self.film()
        film.happens = {1: lambda: film.switches(False)}
        film.play()
        self.assertEqual((film.on_screen(), film.shown), ('off', []))
        self.assertLess(film.now, 1000 + self.own.OFF_S + 60)                # (nobody waits for them all evening)
        self.assertFalse([line for line in film.log if 'could not show' in line])       # (nobody tries again and again)
        self.assertEqual(self.film().play().readings, 0)                    # (it was read all the same: it is kept)
        late = self.film()
        late.info = dict(late.info, imdb_id='tt9')
        there = []
        late.happens = {3: lambda: (there.append(len(late.shown)), late.switches(False))}      # the copy stood there already
        late.play()
        self.assertEqual((late.on_screen(), there[0] > 0, len(late.shown)), ('off', True, there[0]))

    def test_and_come_back_as_the_copy_when_they_are_switched_on(self):
        film = self.film()
        film.happens = {1: lambda: film.switches(False), 4: lambda: film.switches(True)}
        film.play()
        self.assertEqual((film.on_screen(), film.shown[-1].count('-->')), ('the copy', 300))
        late = self.film()                                                  # ...long after all of it was read
        late.info = dict(late.info, imdb_id='tt9')
        late.happens, late.later = {2: lambda: late.switches(False)}, [(600.0, lambda: late.switches(True))]
        late.play()
        self.assertEqual((late.on_screen(), [text.count('-->') for text in late.shown]), ('the copy', [20, 300]))
        self.assertLess(late.at, 610)
        # whichever of our two files the viewer may take in Kodi's own list: all of the track is in it
        self.assertEqual([Path(self.folder, n).read_text(encoding='utf-8').count('-->') for n in sorted(os.listdir(self.folder))
                          if '.embedded-' in n], [300, 300])

    def test_another_track_is_the_viewers_choice(self):
        for when in (1, 3):                                                 # before the copy came, and while it stood there
            film = self.film()
            film.info = dict(film.info, title='', imdb_id='tt-%d' % when)
            film.happens = {when: lambda: film.takes(0)}
            film.play()
            self.assertEqual(film.on_screen(), 'en')
            self.assertLess(len(film.windows), 5)

    def watched(self, cues=tuple(2000 + i * 4000 for i in range(300))):
        """A copy on the screen of a film whose first minute was read, and who asked for what."""
        said, now = [], [(3, True, 'a')]
        quiet = patch.object(self.own.kodi_utils, 'log', lambda text, level='INFO': None)
        quiet.start()
        self.addCleanup(quiet.stop)
        job = types.SimpleNamespace(show=lambda text: said.append('shown'), restore=lambda: said.append('back'), other=False, over=False,
                                    behind=False, look=lambda: now[0], wanted=lambda: True, handed=20, whole=0,
                                    on_its_way=lambda: False, all_there=lambda: False, later=lambda: '')
        copy = self.own._Copy(job)
        self.addCleanup(copy.finish)
        copy._position = lambda: 2500                                       # (the first window ends with line 20, the last that comes)
        copy.timeline(cues)
        copy.window()
        copy.feed(track(BARE * 5))
        self.assertEqual((copy.on_screen, said), (True, ['shown']))
        return copy, job, said, now

    def test_the_end_of_the_copy(self):
        cues = [2000 + i * 4000 for i in range(300)]
        for what, listed in (('every line is known beforehand', cues), ('one of them has no words', sorted(cues + [7000, 81000])),
                             ('the file does not tell its lines', [])):
            copy, job, said, _ = self.watched(listed)
            for second, says in ((5.5, 1), (60.0, 1), (76.0, 1), (79.7 if listed else 77.0, 2)):
                copy._position = lambda: int(second * 1000)
                copy.check()
                self.assertEqual(len(said), says, (what, second))
            self.assertEqual((said[-1], copy.on_screen), ('back', False), what)

    def test_a_copy_with_all_the_lines_is_never_taken_away(self):
        copy, job, said, _ = self.watched()
        job.over, job.all_there = True, lambda: True
        copy.check()
        job.over, job.whole, job.all_there = False, 20, lambda: False       # (it was handed over, and is on its way)
        copy._position = lambda: 900000
        copy.check()
        self.assertEqual(said, ['shown'])
        job.whole, job.later = 0, lambda: 'a later one'                     # (what stands there is the copy of the choice after)
        copy.check()
        self.assertEqual(said, ['shown'])
        job.later = lambda: ''
        copy.check()
        self.assertEqual(said, ['shown', 'back'])

    def test_one_at_a_time_is_on_its_way(self):
        copy, job, said, _ = self.watched()
        job.on_its_way = lambda: True
        copy.window()
        copy.feed(track(BARE * 15))                                         # nobody could tell which of two stands there
        self.assertEqual((said, job.behind), (['shown'], True))
        job.on_its_way = lambda: False
        copy.check()
        self.assertEqual(said, ['shown', 'shown'])
        real = self.own._Job({}, 1, {})                                     # (nor when two ask at the same moment)
        real.wanted, real.coming, real.handed_at = lambda: True, 'a', 4.0
        with patch.object(self.own, '_on_screen', lambda: (1, True, '')), \
                patch.object(self.own, 'time', types.SimpleNamespace(time=lambda: 5.0)):
            self.assertRaisesRegex(RuntimeError, 'on its way', real.show, '')
        self.assertTrue(real.behind)

    def test_the_watch_over_the_view_ends_with_it(self):
        copy, job, said, _ = self.watched()
        copy._position = lambda: 600000                                     # a jump to where nothing was read
        job.other = True                                                    # ...but the viewer took another track before
        copy.check()
        self.assertEqual((said, copy.on_screen), (['shown'], True))
        job.other = False
        copy.check()
        self.assertEqual((said, copy.on_screen), (['shown', 'back'], False))

    def test_a_service_that_is_stopped_does_not_wait_for_the_reading(self):
        copy, job, said, _ = self.watched()
        copy.check()
        self.assertEqual(said, ['shown'])
        job.over, job.wanted = True, lambda: False
        copy.check()
        self.assertEqual((said, copy.on_screen), (['shown', 'back'], False))
        copy.check()                                                        # (and nothing brings it up again)
        self.assertEqual(said, ['shown', 'back'])

    def test_nor_does_the_end_of_the_copy_when_something_else_was_picked(self):
        copy, job, said, _ = self.watched()
        job.show, job.wanted = lambda text: 1 / 0, lambda: False            # something else is on its way: what is read now is refused,
        copy.window()
        copy.feed(track(BARE * 15))                                         # and the copy on the screen ends with line 20
        copy._position = lambda: 70000
        copy.check()
        self.assertEqual(said, ['shown'])
        copy._position = lambda: 79700
        copy.check()
        self.assertEqual((said, copy.on_screen), (['shown', 'back'], False))

    def test_what_was_read_while_they_were_off_is_there_when_they_are_on(self):
        copy, job, said, now = self.watched()
        job.behind, now[0] = True, (3, False, 'a')
        copy.check()
        self.assertEqual(said, ['shown'])
        now[0] = (3, True, 'a')
        copy.check()
        self.assertEqual(said, ['shown', 'shown'])

    def test_so_is_the_films_own_track_in_place_of_the_copy(self):
        film = self.film()
        film.happens = {3: lambda: film.takes(1)}
        film.play()
        self.assertEqual(film.on_screen(), 'he')

    def picks(self, film, comes=None, fails=False):
        """The viewer picks another subtitle in our own window."""
        def picked():
            film.token, film.picked = 'pick-2', '' if fails else 'another row'
            if comes is not None:
                film.later.append((film.at + comes, lambda: film.gets('Another.Release.he.srt')))
        return picked

    def test_another_subtitle_ends_it(self):
        for comes in (0.0, 3.0, 20.0):
            film = self.film()
            film.happens = {4: self.picks(film, comes)}
            film.play()
            self.assertEqual((film.on_screen(), len(film.windows)), ('Another Release (External)', 4), comes)

    def test_one_that_never_comes_does_not_leave_half_a_track(self):
        film = self.film()
        film.happens = {3: self.picks(film)}
        film.play()
        self.assertEqual((film.on_screen(), len(film.shown) > 0), ('he', True))
        self.assertGreater(film.now, 1000 + self.own.PICK_S)
        failed = self.film()                                                # ...and one that has failed is not waited for
        failed.happens = {3: self.picks(failed, fails=True)}
        failed.play()
        self.assertEqual((failed.on_screen(), failed.now < 1012), ('he', True))
        # nor is the end of what was read waited for with nothing on the screen
        fast = self.film()
        fast.happens = {2: lambda: (self.picks(fast)(), setattr(fast, 'at', 72.0))}         # (read: until second 80)
        fast.play()
        self.assertEqual((fast.on_screen(), 1005 < fast.now < 1015), ('he', True))

    def test_the_place_is_left_with_the_whole_track_on_the_screen(self):
        ends = {'another reading is waited for': lambda film: film.home.__setitem__('povil.own_hebrew.stop', '1'),
                'the add-on is stopped': lambda film: setattr(film, 'stopping', True)}
        for why, end in ends.items():
            film = self.film()
            film.happens = {4: lambda: end(film)}
            film.play()
            self.assertEqual((film.on_screen(), len(film.shown) > 0, len(film.windows)), ('he', True, 4), why)
            self.assertLess(film.now, 1000 + 4 * 2 + 2 * 5, why)
        for second in (6.5, 9.0, 12.0, 30.0, 50.0, 90.0):                   # ...and between two looks of the watch, with no request out
            film = self.film()
            film.breaks, film.later = 99, [(second, lambda: setattr(film, 'stopping', True))]
            film.play()
            self.assertEqual((film.on_screen(), len(film.shown) > 0, film.now < 1000 + second + 9), ('he', True, True), second)

    def test_an_error_does_not_leave_half_a_track(self):
        film = self.film()
        film.happens = {4: lambda: 1 / 0}
        film.play()
        self.assertEqual((film.on_screen(), len(film.shown) > 0), ('he', True))
        self.assertTrue([line for line in film.log if 'left as it is: division by zero' in line])

    def test_another_film_is_left_alone(self):
        film = self.film()

        def next_one():
            film.playing, film.token, film.at = 'film-2', 'pick-2', 900.0
            film.list = [('en', ''), ('he', ''), ('he', 'The next one embedded a (External)')]
            film.current = 2
        film.happens = {3: next_one}
        film.play()
        self.assertEqual((film.on_screen(), film.current), ('the copy', 2))

    def test_a_player_that_takes_its_time(self):
        for slow in ({1: 5.0}, {2: 5.0}, {1: 12.0, 2: 1.0}, {1: 4.0, 2: 4.0, 3: 30.0}):
            film = self.film()
            film.info = dict(film.info, imdb_id='tt-%r' % slow)
            film.slow = dict(slow)
            film.play()
            self.assertEqual((film.on_screen(), film.shown[-1].count('-->')), ('the copy', 300), slow)

    def test_a_copy_that_comes_after_the_track_was_asked_for(self):
        # Kodi takes a file in two steps, and what was asked for in between comes between them: the copy is the last to come.
        ends = {'the provider is gone': lambda film: setattr(film, 'breaks', 99),
                'the reading is asked to leave': lambda film: film.happens.update({3: lambda: film.home.__setitem__('povil.own_hebrew.stop', '1')})}
        for why, end in ends.items():
            for slow in ({1: 14.0}, {2: 14.0}):
                film = self.film()
                film.info = dict(film.info, imdb_id='tt-late')
                film.slow = dict(slow)
                end(film)
                film.play()
                self.assertEqual((len(film.queue), film.on_screen(), len(film.shown) > 0), (0, 'he', True), (why, slow))
                self.assertLess(film.asked, 9)                              # (and it is not asked twice a second)
        # ...and the add-on that is stopped meanwhile does not wait for it
        film = self.film()
        film.info = dict(film.info, imdb_id='tt-stopped')
        film.slow = {2: 40.0}
        film.happens = {3: lambda: film.home.__setitem__('povil.own_hebrew.stop', '1')}
        film.later = [(14.0, lambda: setattr(film, 'stopping', True))]
        film.play()
        self.assertEqual((film.on_screen(), film.now < 1016), ('the copy', True))
        # ...nor does one stay that comes while more of it is being read
        film, seen = self.film(), []
        film.slow, film.lasts = {2: 9.0}, {4: 30}
        film.happens = {3: lambda: setattr(film, 'at', 600.0)}              # a jump to where nothing was read, with that copy on its way
        film.later = [(at, lambda: (film.settle(), seen.append(film.list[film.current][1][-22:]))) for at in (606.0, 612.0, 625.0)]
        film.play()
        self.assertEqual((seen, film.on_screen()), ([' embedded b (External)'[-22:], '', ''], 'the copy'))

    def test_the_same_track_picked_again_before_the_copy_came(self):
        for after, slow in ((2.0, 8.0), (12.0, 8.0), (2.0, 30.0)):
            film = self.film()
            film.info = dict(film.info, imdb_id='tt-%r-%r' % (after, slow))
            film.slow = {2: slow}                                           # the last copy of the first choice is on its way

            def again():
                film.token, film.happens = 'pick-2', {}
                film.takes(1)                                               # (our window asks for the track first)
                film.later.append((film.at + after, lambda: film.play(stream=1, token='pick-2')))
            film.happens = {3: again}
            film.play()
            self.assertEqual((film.on_screen(), film.shown[-1].count('-->'), film.later), ('the copy', 300, []), (after, slow))
        # ...and when the second one comes to nothing, half a copy of the first is not left behind
        film = self.film()
        film.info = dict(film.info, imdb_id='tt-nothing')
        film.slow, film.breaks = {2: 25.0}, 0

        def in_vain():
            film.token, film.policy = 'pick-2', {'try_extract': True, 'allow_http': True}
            film.takes(1)
            film.later.append((film.at + 2.0, lambda: (setattr(film, 'breaks', 99), film.play(stream=1, token='pick-2'))))
        film.happens = {3: in_vain}
        film.play()
        self.assertEqual((film.on_screen(), len(film.shown) > 0, film.home['povil.own_hebrew.last']), ('he', True, ''))
        # ...nor is the half copy of a choice whose work has ended
        film = self.film(['שלום לך'] * 300)
        film.info = dict(film.info, imdb_id='tt-left')
        film.happens = {2: lambda: film.gets('A.Film.2024.1080p.WEB.embedded-b.he.srt')}
        with patch.object(self.own._Copy, 'check', lambda self: None):      # (the watch begins with the first view)
            film.play()
        self.assertEqual((film.on_screen(), film.shown), ('he', []))

    def test_the_older_choice_waits_for_the_later_one(self):
        for ends, screen in (('', 'he'), ('done', 'the copy')):
            film, asked = self.film(), []
            film.info = dict(film.info, imdb_id='tt-older-' + ends)
            film.slow = {2: 8.0}
            film.happens = {3: lambda: film.home.update({'povil.own_hebrew.stop': '1', 'povil.own_hebrew.last': 'a later one'})}
            film.later = [(200.0, lambda: (asked.append(film.asked), film.home.__setitem__('povil.own_hebrew.last', ends)))]
            film.play()
            self.assertEqual((asked, film.on_screen(), film.at < 210), ([0], screen, True), ends)

    def test_a_whole_copy_that_gets_lost_is_handed_over_again(self):
        film = self.film()
        film.loses = 3
        film.play()
        self.assertEqual((film.on_screen(), film.shown[-1].count('-->'), film.loses), ('the copy', 300, 0))
        self.assertEqual([text.count('-->') for text in film.shown][-4:], [300] * 4)
        self.assertGreater(film.now, 1000 + 3 * self.own.AGAIN_S)
        self.assertEqual(Path(self.folder, [n for n in os.listdir(self.folder) if '.embedded-a' in n][0]).read_text(encoding='utf-8').count('-->'), 300)

    def test_the_seconds_before_the_copy_goes_up_are_the_viewers_too(self):
        for what, screen in ((lambda film: film.switches(False), 'off'), (lambda film: film.takes(0), 'en')):
            film = self.film()
            film.info = dict(film.info, imdb_id='tt-' + screen)
            film.breaks = 99                                                # (nothing after the first view)
            film.later = [(2.5, lambda: what(film))]                        # in the first line: the copy waits for its end
            film.play()
            self.assertEqual((film.on_screen(), film.shown), (screen, []))

    def test_a_player_that_still_shows_the_track_before(self):
        self.film().play()
        for asked_for_it in (True, False):
            again = self.film()
            again.current = 0
            if asked_for_it:                                                # what the automatic choice asked for has not been done yet
                again.ask(lambda: setattr(again, 'current', 1), after=2.0)
            again.play(stream=1)
            self.assertEqual((again.on_screen(), again.readings), ('the copy' if asked_for_it else 'en', 0))

    def test_a_file_beside_the_film_stays(self):
        film = self.film(beside=['he'])
        film.current = 0                                                    # the automatic choice takes the first Hebrew one
        film.play()
        self.assertEqual((film.on_screen(), film.readings), ('a file beside it', 0))
        for tracks, place in ((('en', 'he'), 1), (('he', 'en', 'he'), 2)):  # the film's own one was picked: the very one that is read
            film = self.film(tracks=tracks, beside=['he', 'en'])
            film.info = dict(film.info, imdb_id='tt-%d' % place)
            with patch.object(self.own._Job, '_pick', autospec=True, side_effect=self.own._Job._pick) as pick:
                film.play(stream=self.takes_it(film, 2 + place))
                self.assertEqual(pick.call_args.args[0].place, place)
            self.assertEqual(film.on_screen(), 'the copy')

    @staticmethod
    def takes_it(film, place):
        film.current = place
        return place

    def test_picked_again_in_the_same_film(self):
        film = self.film()
        film.play()
        self.assertEqual(len(film.list), 4)                                 # two files of ours stand in the player's list now
        film.takes(1)
        film.play(stream=1)
        self.assertEqual((film.on_screen(), film.readings, len(film.list)), ('the copy', 1, 4))

    def test_a_reading_somebody_waits_for_is_not_disturbed(self):
        film = self.film()
        film.home['povil.embedded_extract_active'] = '1'
        film.later = [(30.0, lambda: film.home.pop('povil.embedded_extract_active'))]
        film.play()
        self.assertEqual((film.on_screen(), film.readings), ('the copy', 1))
        self.assertGreater(film.now, 1030)

    def test_the_words_stay_as_they_are(self):
        lines = BARE * 20 + ['...ואז הלכתי.', '?מה'] + BARE * 20            # (one line that somebody turned round by hand)
        said = self.film(lines).play().shown[-1].splitlines()
        self.assertIn(RLE + '...ואז הלכתי.' + PDF, said)
        self.assertIn(RLE + 'מה?' + PDF, said)

    def test_a_reading_that_breaks_goes_on_later(self):
        film = self.film()
        film.breaks = 1
        film.play()
        self.assertEqual((film.readings, film.on_screen(), film.shown[-1].count('-->')), (2, 'the copy', 300))
        self.assertGreater(film.now, 1000 + self.own.REST_S)

    def test_without_the_end_of_it_the_track_is_put_back(self):
        film = self.film()
        film.breaks = 99
        film.play()
        self.assertTrue(film.shown)
        self.assertEqual((film.readings, film.on_screen(), self.kept()), (self.own.TRIES, 'he', []))

    def test_a_film_that_ends_ends_it(self):
        film = self.film()
        film.happens = {2: lambda: setattr(film, 'at', None)}
        film.play()
        self.assertLess(len(film.windows), 4)

    def test_what_the_viewer_waits_for_goes_first(self):
        film = self.film()
        film.happens = {3: lambda: film.home.__setitem__('povil.own_hebrew.stop', '1')}
        film.play()
        self.assertEqual((film.readings, len(film.windows)), (1, 3))
        next_one = self.film()                                              # the same track picked again: that reading is the next one's
        next_one.happens = {3: lambda: next_one.home.update({'povil.own_hebrew.stop': '1', 'povil.own_hebrew': 'the next one'})}
        self.assertEqual(next_one.play().home.get('povil.own_hebrew'), 'the next one')
        fresh = self.film()                                                 # a word left over from before does not stop the next one
        fresh.home['povil.own_hebrew.stop'] = '1'
        self.assertEqual(fresh.play().on_screen(), 'the copy')

    def test_when_nothing_may_be_read_or_mended(self):
        cases = {'extraction switched off': {'policy': {'try_extract': False, 'allow_http': True}},
                 'only files of the viewer own': {'policy': {'try_extract': True, 'allow_http': False}},
                 'the direction switched off': {'settings': {'rtl_punct_mode': 'off'}},
                 'no address': {'address': ''}}
        for what, those in cases.items():
            film = self.film()
            vars(film).update(those)
            self.assertEqual((film.play().readings, film.on_screen()), (0, 'he'), what)
        mine = self.film()
        mine.policy, mine.address = {'try_extract': True, 'allow_http': False}, 'D:\\films\\a.mkv'
        self.assertEqual((mine.play().on_screen(), mine.windows, len(mine.shown)), ('the copy', [], 1))

    def test_which_track_is_read(self):
        def pick(tracks, place, kind='S_TEXT/UTF8', listed=None):
            job = self.own._Job({}, 9, {})
            job.place, job.own = place, listed or tracks
            with around():
                return (job._pick([{'lang': lang, 'codec': kind, 'num': i} for i, lang in enumerate(tracks)]) or {}).get('num')
        self.assertEqual(pick(['eng', 'heb', 'heb'], 2), 2)                 # the very one that is on the screen
        self.assertEqual(pick(['eng', 'heb', 'heb'], 2, listed=['en', 'he', 'he']), 2)      # (as Kodi 22 names them)
        self.assertEqual(pick(['eng', 'he', 'fre'], 0), 1)                  # the list has another order, and one is Hebrew
        self.assertIsNone(pick(['heb', 'eng', 'heb'], 1))                   # ...or two are: not a guess
        self.assertEqual(pick(['eng', 'heb'], 2, listed=['eng', 'fre', 'heb']), 1)          # Kodi knows of more tracks than we read
        self.assertIsNone(pick(['eng', 'heb'], 1, listed=['heb', 'heb', 'eng']))            # ...and of more Hebrew ones
        self.assertIsNone(pick(['heb', 'eng', 'heb'], 0, listed=['heb', 'eng']))
        self.assertIsNone(pick(['eng'], 0))
        for kind in ('S_TEXT/ASS', 'S_TEXT/SSA', 'S_HDMV/PGS', 'S_VOBSUB'):
            self.assertIsNone(pick(['eng', 'heb'], 1, kind), kind)          # a layout of its own, or pictures
        self.assertEqual(pick(['eng', 'heb'], 1, 'S_TEXT/MP4_TX3G'), 1)     # (an MP4's text track)

    def test_no_more_than_the_last_films_are_kept(self):
        with patch.object(self.own, 'KEEP', 3):
            for n in range(5):
                film = self.film()
                film.info = dict(film.info, imdb_id='tt%d' % n)
                film.play()
        self.assertEqual(len(self.kept()), 3)


class ItsPlace(unittest.TestCase):
    """Only one reading of a file at a time: the quiet one leaves."""

    @classmethod
    def setUpClass(cls):
        cls.translate = steps.load_translate()

    def asked(self, home, leaves_after=None, closing_at=99.0):
        now, seen = [0.0], []

        def sleep(seconds):
            now[0] += seconds
            seen.append(home.get('povil.own_hebrew.stop'))
            if leaves_after is not None and now[0] >= leaves_after:
                home.pop('active', None)
        window = types.SimpleNamespace(getProperty=lambda n: home.get(n, ''), setProperty=home.__setitem__,
                                       clearProperty=lambda n: home.pop(n, None))
        with patch.object(self.translate, 'time', types.SimpleNamespace(time=lambda: now[0], sleep=sleep)), \
                patch.object(self.translate, 'closing', types.SimpleNamespace(now=lambda: now[0] >= closing_at)):
            return self.translate._own_hebrew_gave_way(window, 'active'), now[0], set(seen)

    def test_it_leaves_when_it_is_asked(self):
        home = {'active': '1', 'povil.own_hebrew': '1'}
        gone, after, said = self.asked(home, leaves_after=1.5)
        self.assertEqual((gone, round(after, 1) <= 1.7, said), (True, True, {'1'}))
        self.assertNotIn('povil.own_hebrew.stop', home)

    def test_one_that_does_not_answer_is_not_waited_for_long(self):
        home = {'active': '1', 'povil.own_hebrew': '1'}
        gone, after, _ = self.asked(home)
        self.assertEqual((gone, 15 < after < 21, 'povil.own_hebrew.stop' in home), (False, True, False))      # (one request: 15 s)
        gone, after, _ = self.asked(home, closing_at=1.0)                   # ...and not at all by a Kodi that is closing
        self.assertEqual((gone, after < 1.3, 'povil.own_hebrew.stop' in home), (None, True, False))

    def test_a_reading_somebody_waits_for_is_left_alone(self):
        home = {'active': '1'}
        self.assertEqual(self.asked(home), (False, 0.0, set()))
        self.assertEqual(home, {'active': '1'})

    def test_the_reader_takes_the_track_it_is_told(self):
        extract = steps.load_translate('embedded_extract')
        tracks = [{'num': 1}, {'num': 2}]
        self.assertEqual(extract._choose_track(None, tracks, lambda subs: subs[1], 'en', True, None, None), {'num': 2})
        self.assertIsNone(extract._choose_track(None, tracks, lambda subs: None, 'he', True, None, None))


class WhoStartsIt(unittest.TestCase):
    CHOICE = {'token': 't', 'link_hash': 'l', 'stream_hash': 's'}

    def test_a_pick_by_hand(self):
        own, ran = steps.load_translate('own_hebrew'), []
        with patch.object(own, 'xbmc', types.SimpleNamespace(executebuiltin=ran.append)):
            own.launch(4, 'heb', dict(self.CHOICE, more='x'))
            own.launch(4, None, self.CHOICE)
            own.launch(1, 'eng', self.CHOICE)                               # an English track of the film's own: nothing to do with it
        self.assertEqual(len(ran), 2)
        said = dict(part.split('=', 1) for part in ran[0][:-1].split(',')[1:])
        self.assertTrue(ran[0].startswith('RunScript(service.subtitles.kodipovilai,'))
        self.assertEqual((said['action'], said['stream'], json.loads(base64.b64decode(said['sel']))), ('own_hebrew', '4', self.CHOICE))
        return said

    def test_the_script_it_starts(self):
        said, ran = self.test_a_pick_by_hand(), []
        kodi_utils = types.ModuleType('resources.lib.kodi_utils')
        kodi_utils.current_video_info = lambda: {'title': 'x'}
        own = types.ModuleType('resources.lib.own_hebrew')
        own.run = lambda *a: ran.append(a)
        source = ADDON / 'default.py'
        decode = _load_function(source, '_decode_selection_b64', {'json': json, 'base64': base64})
        with patch.dict(sys.modules, kodi22.package(kodi_utils=kodi_utils, own_hebrew=own)):
            _load_function(source, '_handle_own_hebrew', {'_decode_selection_b64': decode})(said)
        self.assertEqual(ran, [({'title': 'x'}, 4, self.CHOICE)])
        self.assertIn("elif action == 'own_hebrew':\n            _handle_own_hebrew(params)", source.read_text(encoding='utf-8'))

    def test_our_own_window(self):
        for breaks in (False, True):
            ran, said = [], []
            own = types.ModuleType('resources.lib.own_hebrew')
            own.launch = (lambda *a: 1 / 0) if breaks else (lambda *a: ran.append(a))
            start = _load_function(ADDON / 'resources/lib/subs_chooser.py', '_own_hebrew', {'_log': lambda text, level: said.append(level)})
            with patch.dict(sys.modules, kodi22.package(own_hebrew=own)):
                start({'stream_index': 2, 'lang': 'heb'}, self.CHOICE)
            self.assertEqual((ran, said), (([], ['WARNING']) if breaks else ([(2, 'heb', self.CHOICE)], [])))
        # both ways a track can be picked there
        self.assertEqual((ADDON / 'resources/lib/subs_chooser.py').read_text(encoding='utf-8').count('_own_hebrew(payload, timing_selection)'), 2)

    def automatic(self, streams, start, found=None):
        """One automatic run over a film with these tracks."""
        current, applied = {'file': 'film-a.mkv', 'link': '', 'token': 0}, []
        case = kodi22.switch.PlaybackSwitchTests('test_new_film_runs_while_previous_translation_is_waiting')
        modules = case.modules(current, applied, lambda link, info, **k: link + '.srt', streams=lambda: list(streams))
        modules['xbmc'].Player.setSubtitleStream = lambda self, i: None
        modules['xbmc'].Player.showSubtitles = lambda self, on: None
        modules['resources.lib.kodi_utils'].set_subtitle_sync_status = lambda *a, **k: None
        own = types.ModuleType('resources.lib.own_hebrew')
        own.start = start
        modules['resources.lib.own_hebrew'] = modules['resources.lib'].own_hebrew = own
        with patch.dict(sys.modules, modules):
            case.service().autosub_on_play()
        return applied

    def test_the_automatic_choice(self):
        for code in ('heb', 'he'):
            ran = []
            self.automatic(['eng', code], lambda *a: ran.append(a))
            self.assertEqual(len(ran), 1)
            info, stream, selection = ran[0]
            self.assertEqual(stream, 1)
            self.assertTrue(isinstance(info, dict) and selection.get('token'))
        ran = []
        self.automatic(['eng', 'fre'], lambda *a: ran.append(a))
        self.assertEqual(ran, [])

    def test_a_start_that_fails_does_not_cost_the_subtitle(self):
        self.automatic(['eng', 'heb'], lambda *a: 1 / 0)                     # (nothing raised)

    def test_both_ways_the_automatic_choice_takes_it(self):
        text = (ADDON / 'resources/lib/autosub_service.py').read_text(encoding='utf-8')
        self.assertEqual(text.count('                _mend_own_hebrew(info, _heb_idx, _selection)\n'), 1)
        self.assertEqual(text.count("                    _mend_own_hebrew(info, pl.get('stream_index'), selection)\n                    break\n"), 1)


if __name__ == '__main__':
    unittest.main()
