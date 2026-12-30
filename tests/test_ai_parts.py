"""What the viewer sees while an AI translation comes in parts (MoranSubs 0.3.136, resources/lib/ai_parts.py).

A viewer, 28 Dec 2026: "I pick the AI translation, it shows Hebrew properly and then for some reason goes back to
English". The log: 9 parts of 50 lines, eight of them there within a minute. The third was turned away as busy,
refused by our own check over 3 lines of 50, turned away again and then slept 30, 60 and 120 seconds while the other
parts were being answered; the viewer had reached it. Picking the subtitle again began from nothing.

`Evening` runs that evening: the REAL translate.resolve() reporting to the REAL default.py handler, SPEED times as fast,
with the model scripted part by part, and asks at every half second what line stood on the screen where the viewer was.
"""
import base64
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'tests') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tests'))

import test_embedded_steps_resolve as kodi  # noqa: E402  (its stand-in Kodi and its loader)

ADDON = kodi.ADDON
SPEED = 25.0
PARTS, LINES, GAP = 9, 50, 3000                       # a part is 150 s of the film
COUNT = PARTS * LINES
ENGLISH = '\n\n'.join('%d\n%s --> %s\nWe were talking about it, number %d.' % (
    n, kodi.stamp(n * GAP), kodi.stamp(n * GAP + 2500), n) for n in range(1, COUNT + 1)) + '\n'
HEBREW = re.compile('[\u05d0-\u05ea]')


class Fast(object):
    """The add-on's `time`: minutes of waiting in seconds, the same for every thread."""

    def __init__(self):
        self._from = time.monotonic()

    def monotonic(self):
        return 5000.0 + (time.monotonic() - self._from) * SPEED

    def sleep(self, seconds):
        time.sleep(seconds / SPEED)

    def __getattr__(self, name):
        return getattr(time, name)


def ai(n):
    return 'שורה בעברית מספר %d.' % n


def google(n):
    return 'תרגום גוגל לשורה %d.' % n


def number(block):
    return int(block.split('\n', 1)[0])


def watchers():
    return [th for th in threading.enumerate() if th.name == 'povil-late-lines' and th.is_alive()]


class Evening(object):
    """One pick. `script`: {part: ['busy', 'leak', ('busy until', s), ('slow', s), 'ok'...]}, 'ok' where it ends.
    `at`: the viewer's place in the film at the pick (s); `leave`: seconds after which another subtitle is picked;
    `takes`: how long the model takes over a part; `together`: how many it is asked at once."""

    def __init__(self, mods, folder, script=None, at=0.0, google_answers=True, leave=None, settings=None,
                 playing_till=9999.0, takes=2.0, omit=(), more=(), bools=None, together=3, on_ask=None, after=0):
        self.mods, self.folder, self.t = mods, folder, mods['resources.lib.translate']
        self.script = dict((k, list(v)) for k, v in (script or {}).items())
        self.at, self.google_answers, self.leave, self.takes = at, google_answers, leave, takes
        self.after, self.came = after, {}       # so many parts have come before the viewer leaves; {part: when}
        self.playing_till, self.together, self.on_ask = playing_till, together, on_ask
        self.bools = {'gender_ref_arabic': False, 'gender_proofread': False, 'pool_share': False, 'pool_use': False,
                      'ai_paid_mode': False}
        self.bools.update(bools or {})
        self.omit, self.more = omit, more        # lines the model never gives; patches of the test's own
        self.settings = {'api_key': 'KEY', 'model': 'gemini-3.5-flash-lite', 'translation_mode': 'ai',
                         'thinking_budget': 'medium'}
        self.settings.update(settings or {})
        self.asked, self.google_asked, self.views, self.log, self.notices = [], [], [], [], []
        self.final = None
        self.ended = None
        self.saved = {}

    # -- the clock

    def now(self):
        return self.clock.monotonic() - self.start

    def place(self):
        return self.at + self.now()

    def stays(self):
        """Is this pick still the viewer's? A busy computer takes longer over the parts that `after` counts, and gets
        that time (30 Dec 2026: two parts of eight were still missing when the viewer left)."""
        if self.leave is None or self.now() < self.leave:
            return True
        return bool(self.after) and (len(self.came) < self.after or self.now() < max(self.came.values()) + 6)

    # -- the two services

    def generate(self, **kw):
        prompt, mark = kw['prompt'], 'in this order:'
        if 'SRT to translate' not in prompt or mark not in prompt:
            raise self.t.gemini.GeminiError('test: no answer')          # a repair after the translation
        blocks = self.t.srt.parse_blocks(prompt[prompt.rfind(mark) + len(mark):])
        part = (number(blocks[0]) - 1) // LINES + 1
        self.asked.append((self.now(), part, len(blocks)))
        if self.on_ask:
            self.on_ask(part)
        steps = self.script.get(part) or ['ok']
        step = steps[0]
        if isinstance(step, tuple) and step[0] == 'busy until':
            if self.now() < step[1]:
                self.clock.sleep(0.5)
                raise self.t.gemini.OverloadError('test: busy')
            steps.pop(0)
            step = (steps or ['ok'])[0]
        if steps:
            steps.pop(0)
        if step == 'busy':
            self.clock.sleep(0.5)
            raise self.t.gemini.OverloadError('test: busy')
        self.clock.sleep(step[1] if isinstance(step, tuple) and step[0] == 'slow' else self.takes)
        out = []
        for i, b in enumerate(blocks):
            text = ai(number(b))
            if step == 'leak' and i in (4, 17, 30):
                text = 'שורה אחרת\n(Wait: Drella to Lorelai, Lorelai is female)\n-> שורה אחרת'
            if step == 'leaky' and i % 7 == 0:
                text = 'שורה אחרת\n(Wait: Drella to Lorelai, Lorelai is female)\n-> שורה אחרת'
            if number(b) in self.omit:
                continue
            out.append('\n'.join(b.split('\n')[:2] + [text]))
        self.came[part] = self.now()
        return '\n\n'.join(out) + '\n'

    def translate_chunk(self, text, src_lang, timeout=30):
        blocks = self.t.srt.parse_blocks(text)
        self.google_asked.append((self.now(), number(blocks[0]), len(blocks)))
        self.clock.sleep(0.8)
        if not self.google_answers:
            raise OSError('test: no Google')
        return '\n\n'.join('\n'.join(b.split('\n')[:2] + [google(number(b))]) for b in blocks)

    # -- the pick

    def run(self, again=None):
        """`again`: picked once more so many seconds after the first time, whose job may still be at work."""
        t, mods = self.t, self.mods
        utils, parts = mods['resources.lib.kodi_utils'], mods['resources.lib.ai_parts']
        self.clock = Fast()
        self.start = self.clock.monotonic()
        kodi.PROPS.clear()
        del kodi.EVENTS[:]
        kodi.Player.streams = ['embedded:eng']

        def applied(path, selection=None, **kw):
            kodi.Player.streams.append(path)
            self.views.append((self.now(), Path(path).read_text(encoding='utf-8')))
            return True

        def download(payload):
            path = os.path.join(self.folder, 'external.en.srt')
            Path(path).write_text(ENGLISH, encoding='utf-8')
            return path

        def extract_srt(url, **kw):
            kw['stats']['why'] = 'no_text'              # the film's own subtitles are pictures, as that evening
            return None

        info = {'title': 'Show', 'imdb_id': 'tt1', 'season': '1', 'episode': '1', 'is_episode': True,
                'tvshow': 'Show', 'picked_release': kodi.RELEASE}
        seb, sync = mods['resources.lib.subs_engine_bridge'], mods['resources.lib.subsync']
        late = parts.LateLines
        patches = [
            mock.patch.dict(sys.modules, mods),
            mock.patch.object(t, 'time', self.clock), mock.patch.object(parts, 'time', self.clock),
            mock.patch.object(late, 'LOOK', late.LOOK / SPEED),        # an Event's waits are real ones
            mock.patch.object(late, 'AGAIN', late.AGAIN / SPEED),
            mock.patch.object(kodi.Player, 'getTime', lambda player: self.place()),
            mock.patch.object(kodi.Player, 'isPlayingVideo', lambda player: self.now() < self.playing_till),
            mock.patch.object(utils, 'get_setting', lambda k, d='': self.settings.get(k, d)),
            mock.patch.object(utils, 'get_bool', lambda k, d=False: self.bools.get(k, d)),
            mock.patch.object(utils, 'get_int', lambda k, d=0: self.together if k == 'parallel_chunks' else d),
            mock.patch.object(utils, 'get_float', lambda k, d=0.0: d),
            mock.patch.object(utils, 'notify', lambda *a, **k: self.notices.append((self.now(), a[0] if a else ''))),
            mock.patch.object(utils, 'log', lambda m, level='DEBUG': self.log.append(m)),
            mock.patch.object(utils, 'cache_dir', lambda: self.folder),
            mock.patch.object(utils, 'addon_profile_path', lambda: self.folder),
            mock.patch.object(utils, 'subtitle_selection_matches',
                              lambda *a, **k: self.stays()),
            mock.patch.object(utils, 'current_video_info', lambda: dict(info)),
            mock.patch.object(utils, 'apply_subtitle_file', applied),
            mock.patch.object(utils, 'mark_subtitle_delivery_applied', lambda *a, **k: None),
            mock.patch.object(utils, 'confirm_subtitle_sync_fix', lambda *a, **k: None),
            mock.patch.object(utils, 'hebrew_subtitle_wanted', lambda *a, **k: True),
            mock.patch.object(t, 'pool', None),
            mock.patch.object(t, '_embedded_translation_policy', lambda: {
                'enabled': True, 'mode': 'direct', 'try_align': False, 'try_extract': True, 'allow_http': True}),
            mock.patch.object(t, '_playing_video_url', lambda info: 'https://cdn.example/film.mkv'),
            mock.patch.object(mods['resources.lib.embedded_extract'], 'extract_srt', extract_srt),
            mock.patch.object(seb, 'select_embedded', lambda index, lang=None: True),
            mock.patch.object(seb, 'download', download),
            mock.patch.object(sync, '_oracle_candidates', lambda info, **k: [
                {'release': kodi.RELEASE, 'language': 'en',
                 'payload': {'type': 'engine', 'filename': kodi.RELEASE, 'id': 'b'}}]),
            mock.patch.object(sync, 'playing_release', lambda info: kodi.RELEASE),
            mock.patch.object(t, '_sync_hebrew_delivery', lambda info, path, **k: path),
            mock.patch.object(t, '_title_cast', lambda info, imdb, s, e: ([], 'Show', '2020')),
            mock.patch.object(t, '_gemini_rate_gate', lambda interval: None),
            mock.patch.object(t.gemini, 'generate', self.generate),
            mock.patch.object(mods['resources.lib.google_translate'], '_translate_chunk', self.translate_chunk),
        ] + list(self.more)
        for p in patches:
            p.start()
        try:
            link = t._encode_link({'type': 'embedded_ai', 'src_lang': 'en', 'stream_index': 0})
            spec = importlib.util.spec_from_file_location('default_ai_parts', ADDON / 'default.py')
            default = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(default)

            def b64(s):
                return base64.b64encode(s.encode('utf-8')).decode('ascii')

            def pick():
                default._handle_bg_translate_picker({
                    'link_b64': b64(link), 'source_id_b64': b64(''),
                    'selection_b64': default._encode_selection_b64(
                        {'token': 'tok', 'link_hash': 'lh', 'stream_hash': 'sh'})})
            if again is None:
                pick()
            else:
                self.first_ended = []

                def first():
                    pick()
                    self.first_ended.append(self.now())
                before = threading.Thread(target=first, daemon=True)
                before.start()
                self.clock.sleep(again)
                self.picked_again = self.now()
                pick()
                before.join(20)
            self.ended = self.now()
            finals = [e for e in kodi.EVENTS if e[0] == 'final']
            self.final = finals[-1][2] if finals else None
            for root, _dirs, files in os.walk(self.folder):
                for name in files:
                    if os.sep + 'translated' in root and name.endswith('.he.srt'):
                        self.saved[name] = Path(root, name).read_text(encoding='utf-8')
            self.kept = [name for _root, _dirs, files in os.walk(os.path.join(self.folder, 'parts')) for name in files]
            self.clock.sleep(3)                         # nothing may come after the end
            self.threads = watchers()
        finally:
            for p in reversed(patches):
                p.stop()
        return self

    # -- what the viewer saw

    def line(self, at):
        """The line on the screen `at` seconds after the pick ('' between lines). The English stands first."""
        text = ENGLISH
        for when, view in self.views:
            if when <= at:
                text = view
        if self.final and at >= self.ended:
            text = self.final
        n = int((self.at + at) * 1000) // GAP
        if not 1 <= n <= COUNT or int((self.at + at) * 1000) - n * GAP > 2500:
            return ''
        return self.t.srt.block_text_only(self.t.srt.parse_blocks(text)[n - 1])

    def english(self, since=0.0, till=None):
        """The moments since `since` in which the viewer read English."""
        out, at, till = [], since, self.ended if till is None else till
        while at < till:
            text = self.line(at)
            if text and not HEBREW.search(text):
                out.append((round(at, 1), text))
            at += 0.5
        return out

    def times(self, part):
        return [round(when, 1) for when, p, _n in self.asked if p == part]


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = kodi._load()

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='ai_parts_')
        self.addCleanup(shutil.rmtree, self.folder, True)

    def pick(self, again=None, **kw):
        return Evening(self.mods, self.folder, **kw).run(again)


class ThatEvening(Case):
    """The third part is turned away for a minute; the viewer reaches it after 15 s. The last part is slow."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        folder = tempfile.mkdtemp(prefix='ai_parts_')
        cls.addClassCleanup(shutil.rmtree, folder, True)
        cls.at_the_end = []

        def last_step(block, real=cls.mods['resources.lib.srt'].drop_model_notes):
            if not cls.at_the_end:
                kodi.until(lambda: not watchers(), 3)
                cls.at_the_end.append(len(watchers()))
            return real(block)
        cls.job = Evening(cls.mods, folder, at=285.0, script={3: [('busy until', 60)], 9: [('slow', 80)]}, more=[
            mock.patch.object(cls.mods['resources.lib.srt'], 'drop_model_notes', last_step)]).run()

    def test_no_english_once_the_translation_has_begun(self):
        self.assertGreater(self.job.ended, 70)
        self.assertEqual(self.job.english(since=18), [])

    def test_googles_hebrew_stands_in_for_the_part_that_is_late(self):
        shown = [self.job.line(s) for s in range(20, 55)]
        self.assertTrue(all('גוגל' in line for line in shown if line), shown)

    def test_google_is_asked_for_the_lines_ahead_and_not_for_the_film(self):
        asked = self.job.google_asked
        self.assertEqual(len(asked), 1, asked)
        self.assertEqual(asked[0][1], 101)                      # what the AI has translated is not asked for
        self.assertLessEqual(asked[0][2], 60)

    def test_the_viewer_is_told_once(self):
        self.assertEqual([n for _when, n in self.job.notices if 'Google' in n],
                         ['ה-AI מתעכב · בינתיים מוצג תרגום של Google'])

    def test_the_ais_part_takes_googles_place_as_it_comes(self):
        came = next(when for when, text in self.job.views if ai(120) in text)
        self.assertLess(came, self.job.ended - 5)               # not only with the finished file
        before = [text for when, text in self.job.views if when < came]
        self.assertIn(google(120), before[-1])
        self.assertNotIn(google(120), self.job.views[-1][1])

    def test_what_is_saved_is_the_ais_alone(self):
        texts = [self.job.final] + list(self.job.saved.values())
        self.assertGreaterEqual(len(texts), 2)
        for text in texts:
            self.assertNotIn('גוגל', text)
            self.assertEqual(sum(ai(n) in text for n in range(1, COUNT + 1)), COUNT)

    def test_nothing_is_left_behind(self):
        self.assertEqual(self.at_the_end, [0])                  # what follows the parts can take minutes
        self.assertEqual(self.job.threads, [])
        self.assertTrue(all(when <= self.job.ended for when, _text in self.job.views))
        self.assertEqual(self.job.kept, [])


class OtherEvenings(Case):

    def late(self):
        return self.mods['resources.lib.ai_parts'].LateLines

    def test_no_google_while_the_ai_is_quick(self):
        job = self.pick(at=285.0)
        self.assertEqual(job.google_asked, [])
        self.assertEqual(job.english(since=18), [])

    def test_a_model_that_is_only_slow_is_late_too(self):
        # not one word of 'busy': a minute of looking for a reference, a request that hangs
        job = self.pick(at=285.0, script={2: [('slow', 55)], 3: [('slow', 55)]})
        self.assertGreaterEqual(job.google_asked[0][0], self.late().PATIENCE)
        self.assertEqual(job.english(since=self.late().PATIENCE + 15), [])

    def test_nobody_watching_nothing_asked(self):
        job = self.pick(at=285.0, playing_till=3.0, script={3: [('busy until', 40)]})
        self.assertEqual(job.google_asked, [])
        self.assertTrue(job.saved)

    def test_google_does_not_answer(self):
        job = self.pick(at=285.0, google_answers=False, script={3: [('busy until', 90)]})
        self.assertEqual(len(job.google_asked), self.late().REFUSALS)
        self.assertTrue(any('Google does not answer' in m for m in job.log))
        self.assertEqual([n for _when, n in job.notices if 'Google' in n], [])
        self.assertIn(ai(120), job.final)                       # and the translation comes all the same

    def test_an_episode_inside_a_file_of_two(self):
        # its lines are shown at its part's place: 25 minutes on, here
        t = self.mods['resources.lib.translate']
        job = self.pick(at=1785.0, script={3: [('busy until', 40)]}, more=[
            mock.patch.object(t, '_double_target', lambda info, release, wait=0.0: (
                {'first': 1, 'last': 2, 'season': 1, 'parts': [(0.0, 1500.0), (1500.0, 3000.0)]}, 2)),
            mock.patch.object(t, '_double_file_delivery', lambda info, path, release: (path, False))])
        self.assertEqual(job.google_asked[0][1], 101)

    def test_a_job_that_falls_takes_the_watcher_with_it(self):
        def falls(*a, **k):
            raise ValueError('test: falls between the first view and the parts')
        late = self.late()
        with mock.patch.object(late, 'start', autospec=True, side_effect=late.start) as start:
            job = self.pick(at=285.0, more=[
                mock.patch.object(self.mods['resources.lib.translate'].srt, 'chunk_blocks', falls)])
        self.assertEqual(start.call_count, 1)
        self.assertEqual(job.threads, [])


class ABusyModel(Case):

    def test_a_part_turned_away_is_asked_again_with_the_models_next_answer(self):
        job = self.pick(script={2: ['busy'] * 5}, takes=8.0)
        tries = job.times(2)
        self.assertEqual(len(tries), 6)
        waits = [b - a for a, b in zip(tries, tries[1:])]
        self.assertLess(max(waits), 14, waits)                  # it was 5, 15, 30, 60, 120

    def test_when_it_answers_nobody_the_waits_are_as_long_as_before(self):
        job = self.pick(script=dict((p, ['busy'] * 3) for p in range(1, PARTS + 1)))
        tries = job.times(1)
        waits = [b - a for a, b in zip(tries, tries[1:])]
        for waited, planned in zip(waits, (5, 15, 30)):
            self.assertGreaterEqual(waited, planned - 1, waits)
        self.assertIn(ai(1), job.final)

    def test_a_shortened_wait_is_not_one_of_the_eight_tries(self):
        # turned away more often than there are waits, while the others are answered
        job = self.pick(script={1: ['busy'] * 9}, takes=4.0)
        self.assertEqual(len(job.times(1)), 10)
        self.assertIn(ai(1), job.final)
        self.assertNotIn('גוגל', job.final)

    def test_and_there_are_only_so_many_of_them(self):
        # a part that is never answered costs what it did before, and six requests more
        t = self.mods['resources.lib.translate']
        job = self.pick(script={1: ['busy'] * 99}, takes=20.0, more=[
            mock.patch.object(t, '_google_translate_and_save', lambda *a, **k: None)])
        tries = job.times(1)
        self.assertEqual(len(tries), 15)
        waits = [b - a for a, b in zip(tries, tries[1:])]
        self.assertLess(max(waits[:6]), 17, waits)
        self.assertEqual(sum(w > 100 for w in waits), 4, waits)

    def test_an_answer_brings_one_part_back_and_not_all_that_wait(self):
        served = self.mods['resources.lib.ai_parts'].Answers()
        served.came()
        self.assertFalse(served.turn(1))
        served.came()
        self.assertEqual([served.turn(1), served.turn(1)], [True, False])
        served.came()
        self.assertTrue(served.turn(1))


class AFewBadLines(Case):

    def sizes(self, job, part):
        return [n for _when, p, n in job.asked if p == part]

    def test_only_they_are_asked_for_again(self):
        job = self.pick(script={3: ['leak']})
        self.assertEqual(self.sizes(job, 3), [LINES, 9])        # each with the line before it and the one after
        self.assertNotIn('Lorelai', job.final)
        self.assertEqual(sum(ai(n) in job.final for n in range(101, 151)), LINES)
        self.assertTrue(any('asking for 9 line(s) again' in m for m in job.log))

    def test_what_the_note_ran_into_goes_with_it(self):
        # the model begins to think aloud in one line and fills the next with it: no Hebrew there for the detector
        real = Evening.generate
        note = 'Lorelai is female here, so the previous line needs the feminine form.'

        def generate(evening, **kw):
            out = real(evening, **kw)
            if len(evening.sizes3) == 0 and '\n%s' % ai(105) in out and '\n%s' % ai(140) in out:
                evening.sizes3.append(1)
                out = out.replace(ai(105), 'שורה אחרת\n(Wait: Drella to Lorelai, Lorelai is female)\n-> שורה אחרת')
                out = out.replace(ai(106), note).replace(ai(140), '(X speaking to Y, male addressee)')
            return out
        with mock.patch.object(Evening, 'generate', generate), mock.patch.object(Evening, 'sizes3', [], create=True):
            job = self.pick()
        self.assertEqual(self.sizes(job, 3), [LINES, 4])            # 104, 105, 106 and 140
        for text in (job.final,) + tuple(view for _w, view in job.views):
            self.assertNotIn(note, text)
            self.assertNotIn('speaking to', text)
        self.assertEqual(sum(ai(n) in job.final for n in range(101, 151)), LINES)

    def test_a_reply_full_of_them_is_thrown_away_whole(self):
        job = self.pick(script={3: ['leaky']})
        self.assertEqual(self.sizes(job, 3), [LINES, LINES])
        self.assertNotIn('Lorelai', job.final)


class PickedAgain(Case):
    """The viewer leaves the translation part-way and picks it again, or comes back to the episode."""

    def left(self, **kw):
        kw.setdefault('script', {3: [('busy until', 500)]})
        job = self.pick(at=285.0, leave=22.0, after=PARTS - 1, **kw)
        self.assertIsNone(job.final)
        return job

    def test_the_finished_parts_are_there_at_once_and_not_asked_for(self):
        first = self.left()
        self.assertEqual(len([name for name in first.kept if not name.startswith('google.')]), PARTS - 1)
        again = self.pick(at=300.0)
        self.assertLess(again.views[0][0], 10)
        for n in (1, 70, 170, 440):
            self.assertIn(ai(n), again.views[0][1])
        self.assertEqual([p for _w, p, _n in again.asked], [3])
        self.assertEqual(sum(ai(n) in again.final for n in range(1, COUNT + 1)), COUNT)
        self.assertEqual(again.kept, [])

    def test_the_line_that_was_late_does_not_wait_the_whole_patience_again(self):
        self.left()
        for root, _dirs, files in os.walk(os.path.join(self.folder, 'parts')):
            for name in files:                                  # as if Google had not been asked then
                if name.startswith('google.'):
                    os.remove(os.path.join(root, name))
        again = self.pick(at=303.0, script={3: [('slow', 40)]})
        self.assertLess(again.google_asked[0][0], self.mods['resources.lib.ai_parts'].LateLines.PATIENCE - 5)
        self.assertEqual(again.english(since=20), [])

    def test_answers_that_were_on_their_way_are_not_lost(self):
        job = self.pick(leave=6.0, script=dict((p, [('slow', 10 * p)]) for p in (1, 2, 3)))
        self.assertEqual(len(job.kept), 3)

    def test_made_by_another_model_it_is_shown_and_asked_for_again(self):
        self.left()
        again = self.pick(at=300.0, settings={'model': 'gemini-3.8-flash'}, takes=15.0, google_answers=False)
        self.assertLess(again.views[0][0], 12)                  # before this run's first part
        self.assertIn(ai(1), again.views[0][1])
        self.assertEqual(sorted(p for _w, p, _n in again.asked), list(range(1, PARTS + 1)))

    def test_a_part_with_lines_left_in_english_is_shown_and_asked_for_again(self):
        # one line the model never gave is the end's to repair, as in a run nobody left; seven are not
        self.left(omit=(420,) + tuple(range(10, 17)), google_answers=False, takes=0.4)
        again = self.pick(at=300.0)
        self.assertIn(ai(21), again.views[0][1])
        self.assertEqual(sorted(set(p for _w, p, _n in again.asked)), [1, 3])
        self.assertIn(ai(10), again.final)

    def test_made_with_a_reference_it_is_not_taken_for_one_without(self):
        class Plan(object):
            last_diag = ''

            def __init__(self):
                self.left = [('ar', dict((n, 'كنا نتحدث عن ذلك') for n in range(1, COUNT + 1)))]

            def next(self, **kw):
                return self.left.pop() if self.left else (None, None)
        with mock.patch.dict(sys.modules, self.mods):
            from resources.lib import arabic_gender as gender

        def found(*a, **k):
            return Plan(), {'cands': 1}

        def nothing(*a, **k):
            return None, {'cands': 0, 'reason': 'no_source'}
        on = {'gender_ref_arabic': True}
        for second, asked in ((found, [3]), (nothing, list(range(1, PARTS + 1)))):
            self.folder = tempfile.mkdtemp(prefix='ai_parts_')
            self.addCleanup(shutil.rmtree, self.folder, True)
            self.left(bools=on, more=[mock.patch.object(gender, 'begin', found)])
            again = self.pick(at=300.0, bools=on, more=[mock.patch.object(gender, 'begin', second)])
            self.assertIn(ai(1), again.views[0][1])
            self.assertEqual(sorted(p for _w, p, _n in again.asked), asked)

    def test_a_part_another_model_made_is_proofread_as_that_models(self):
        # 3.8 Flash with an Arabic reference needs no proofread. It was busy at the first pick, Flash-Lite made the
        # parts, and at the second pick 3.8 answers: what Flash-Lite made does need one
        with mock.patch.dict(sys.modules, self.mods):
            from resources.lib import arabic_gender as gender
        busy, skipped, real = [True], [], Evening.generate

        class Plan(object):
            last_diag = ''

            def next(self, **kw):
                return 'ar', dict((n, 'كنا نتحدث عن ذلك') for n in range(1, COUNT + 1))

        def generate(evening, **kw):
            if busy[0] and '3.8' in kw['model']:
                raise evening.t.gemini.OverloadError('test: busy')
            return real(evening, **kw)

        def falls(block):
            raise ValueError('test: falls at the end')
        fall = mock.patch.object(self.mods['resources.lib.srt'], 'drop_model_notes', falls)
        context = self.mods['resources.lib.translate'].gp_context
        more = [mock.patch.object(gender, 'begin', lambda *a, **k: (Plan(), {'cands': 1})),
                mock.patch.object(context, 'save', lambda path, final, src, skip, *a: skipped.append(skip))]
        kw = {'bools': {'gender_ref_arabic': True}, 'settings': {'model': 'gemini-3.8-flash'}}
        for first in (True, False):
            self.folder = tempfile.mkdtemp(prefix='ai_parts_')
            self.addCleanup(shutil.rmtree, self.folder, True)
            busy[0] = first
            del skipped[:]
            with mock.patch.object(Evening, 'generate', generate):
                self.pick(more=more + [fall], omit=tuple(range(110, 120)), google_answers=False, **kw)
                busy[0] = False
                again = self.pick(at=300.0, more=more, **kw)
            self.assertEqual([p for _w, p, _n in again.asked], [3])
            self.assertEqual(set(skipped), {not first})

    def test_googles_lines_are_there_again_at_once(self):
        # the viewer sits in the part that does not come: no English there after the second pick either
        first = self.left()
        self.assertTrue(first.google_asked)
        again = self.pick(at=300.0, script={3: [('busy until', 40)]})
        self.assertLess(again.views[0][0], self.mods['resources.lib.ai_parts'].LateLines.HURRY - 1)
        self.assertIn('גוגל', again.views[0][1])
        self.assertEqual(again.english(since=again.views[0][0]), [])
        self.assertNotIn('גוגל', again.final)

    def test_picked_again_while_the_first_job_is_at_work(self):
        # the same subtitle keeps its selection: nothing told the first job, and both asked for everything
        job = self.pick(at=285.0, script={3: [('busy until', 60)]}, again=30.0)
        self.assertLess(job.first_ended[0], job.picked_again + 8)
        after = [(w, p) for w, p, _n in job.asked if w > job.picked_again + 1]
        self.assertEqual(set(p for _w, p in after), {3})
        # one job asks: never twice within the shortest wait
        times = [w for w, _p in after]
        self.assertGreater(min(b - a for a, b in zip(times, times[1:])), 2, times)
        self.assertEqual(sum(ai(n) in job.final for n in range(1, COUNT + 1)), COUNT)
        self.assertFalse([text for _w, text in job.notices if 'לא ניתן' in text], job.notices)
        self.assertEqual(job.kept, [])

    def test_a_job_does_not_wake_up_when_the_one_after_it_has_ended(self):
        # every request of the first job on its way while the second works and ends: it found its place empty again
        job = self.pick(at=285.0, script={1: [('slow', 75)], 2: [('slow', 75)], 3: [('slow', 75)]}, again=4.0)
        self.assertGreater(job.first_ended[0], 70)
        self.assertEqual(max(w for w, _p, _n in job.asked if w), max(
            w for w, _p, _n in job.asked if w < job.first_ended[0] - 5))        # nothing asked after it came back
        self.assertEqual(len([e for e in kodi.EVENTS if e[0] == 'final']), 1)
        self.assertFalse([text for _w, text in job.notices if 'לא ניתן' in text], job.notices)
        self.assertLessEqual(len(job.asked), PARTS + 3)

    def test_a_job_that_was_left_says_nothing(self):
        job = self.left()
        self.assertFalse([text for _w, text in job.notices if 'לא ניתן' in text], job.notices)

    def test_a_job_that_failed_says_so(self):
        def falls(block):
            raise ValueError('test: falls at the end')
        job = self.pick(more=[mock.patch.object(self.mods['resources.lib.srt'], 'drop_model_notes', falls)])
        self.assertTrue([text for _w, text in job.notices if 'לא ניתן' in text], job.notices)

    def test_a_search_that_found_nothing_is_not_done_again(self):
        with mock.patch.dict(sys.modules, self.mods):
            from resources.lib import arabic_gender as gender
        searched = []

        class Nothing(object):
            last_diag = ''
            compared = True

            def next(self, **kw):
                return None, None

            def none_fits(self):
                return self.compared

        class NotDownloaded(Nothing):
            compared = False

        def none_fits(*a, **k):
            searched.append(1)
            return Nothing(), {'cands': 4}

        def none_came(*a, **k):
            searched.append(1)
            return NotDownloaded(), {'cands': 4}

        def none_there(*a, **k):                                # no list at all: the line may have been down
            searched.append(1)
            return None, {'cands': 0, 'reason': 'no_arabic'}
        on = {'gender_ref_arabic': True}
        for begin, times in ((none_fits, 1), (none_there, 2), (none_came, 2)):
            self.folder = tempfile.mkdtemp(prefix='ai_parts_')
            self.addCleanup(shutil.rmtree, self.folder, True)
            del searched[:]
            self.left(bools=on, more=[mock.patch.object(gender, 'begin', begin)])
            again = self.pick(at=300.0, bools=on, more=[mock.patch.object(gender, 'begin', begin)])
            self.assertEqual(len(searched), times)
            self.assertEqual(set(p for _w, p, _n in again.asked), {3})
            self.assertTrue(again.final)

    def test_a_search_that_was_left_says_nothing_about_the_next(self):
        with mock.patch.dict(sys.modules, self.mods):
            from resources.lib import arabic_gender as gender

        class Slow(object):
            last_diag = ''

            def next(plan, **kw):
                self.job.clock.sleep(6)
                return None, None

            def none_fits(plan):
                return True
        self.job = Evening(self.mods, self.folder, leave=3.0, bools={'gender_ref_arabic': True}, more=[
            mock.patch.object(gender, 'begin', lambda *a, **k: (Slow(), {'cands': 4}))])
        self.job.run()
        self.assertEqual((self.job.asked, self.job.kept), ([], []))

    def test_a_part_the_run_before_finishes_meanwhile_is_not_asked_for(self):
        self.left()
        folder = next(os.path.join(root, d) for root, dirs, _f in os.walk(os.path.join(self.folder, 'parts'))
                      for d in dirs)
        ninth = next(os.path.join(folder, n) for n in os.listdir(folder)
                     if ai(401) in Path(folder, n).read_text(encoding='utf-8'))
        os.replace(ninth, ninth + '.away')
        again = self.pick(at=300.0, together=1, on_ask=lambda part: os.replace(ninth + '.away', ninth))
        self.assertEqual([p for _w, p, _n in again.asked], [3])
        self.assertEqual(sum(ai(n) in again.final for n in range(1, COUNT + 1)), COUNT)

    def test_all_the_parts_there_and_the_end_fell(self):
        # a fall after the last part: gone on from, and not for ever
        def falls(block):
            raise ValueError('test: falls at the end')
        fall = mock.patch.object(self.mods['resources.lib.srt'], 'drop_model_notes', falls)
        everything = list(range(1, PARTS + 1))
        for later, asks in ((0, everything), (0, []), (0, []), (120, []), (0, everything)):
            for root, _dirs, files in os.walk(os.path.join(self.folder, 'parts')):
                for name in files:
                    at = os.path.getmtime(os.path.join(root, name)) - later
                    os.utime(os.path.join(root, name), (at, at))
            self.assertEqual(sorted(p for _w, p, _n in self.pick(more=[fall]).asked), asks)


class TheStandIn(Case):

    def ask(self, answer, why=None):
        t, sent = self.mods['resources.lib.translate'], []

        def translate_srt(text, lang):
            sent.append(text)
            return answer
        blocks = ['1\n00:00:01,000 --> 00:00:02,000\nMABEL: Where are you going?',
                  '2\n00:00:03,000 --> 00:00:04,000\nHome.']
        google_translate = self.mods['resources.lib.google_translate']
        with mock.patch.dict(sys.modules, self.mods), \
                mock.patch.object(google_translate, 'translate_srt', translate_srt), \
                mock.patch.object(google_translate, 'last_failure', lambda: why):
            return t._google_stand_in(blocks, 'en'), sent

    def test_the_speakers_names_stay_out_of_it(self):
        got, sent = self.ask('1\n00:00:01,000 --> 00:00:02,000\nלאן אתה הולך?\n\n'
                             '2\n00:00:03,000 --> 00:00:04,000\nHome.\n')
        self.assertNotIn('MABEL', sent[0])
        self.assertEqual(got, ['1\n00:00:01,000 --> 00:00:02,000\nלאן אתה הולך?'])

    def test_no_answer_is_not_an_empty_answer(self):
        self.assertIsNone(self.ask(None, ('blocked', '429'))[0])
        self.assertEqual(self.ask('1\n00:00:01,000 --> 00:00:02,000\nHello.\n')[0], [])


class TheParts(Case):
    """ai_parts.py on its own."""

    def setUp(self):
        super().setUp()
        self.parts = self.mods['resources.lib.ai_parts']
        self.srt = self.mods['resources.lib.srt']
        utils = self.mods['resources.lib.kodi_utils']
        for p in (mock.patch.object(utils, 'cache_dir', lambda: self.folder),
                  mock.patch.object(utils, 'log', lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)
        self.blocks = self.srt.parse_blocks(ENGLISH)[:20]

    def he(self, block, text):
        return '\n'.join(block.split('\n')[:2] + [text])

    def test_each_line_in_the_best_hebrew_there_is(self):
        b, done, seen = self.blocks, {}, []
        screen = self.parts.Screen(b, done, seen.append, {2: self.he(b[2], 'מקודם')})
        screen.cut([b[:5], b[5:10], b[10:]])
        self.assertEqual(screen.stand_in([(1, b[1]), (2, b[2]), (6, b[6])],
                                         [self.he(b[1], 'גוגל'), self.he(b[2], 'גוגל'), self.he(b[6], 'גוגל')]), 2)
        done[2] = [self.he(x, 'סופי') for x in b[5:10]]
        self.assertTrue(screen.show())
        text = [self.srt.block_text_only(x) for x in seen[0]]
        self.assertEqual(len(text), 20)
        self.assertEqual(text[1:3], ['גוגל', 'מקודם'])
        self.assertEqual(text[5:10], ['סופי'] * 5)
        self.assertEqual(text[0], 'We were talking about it, number 1.')
        screen.close()
        self.assertFalse(screen.show())
        self.assertEqual(len(seen), 1)

    def test_a_line_google_left_as_it_was_is_not_asked_for_again(self):
        b = self.blocks
        screen = self.parts.Screen(b, {}, lambda view: None)
        asked = screen.ahead(0, 3, 2800, 360000)
        self.assertEqual([place for place, _b in asked], [0, 1, 2])
        self.assertEqual(screen.stand_in(asked, [self.he(b[0], 'שלום')]), 1)
        self.assertEqual(screen.late(0, 60000), 3)

    def test_what_is_no_words_is_not_late(self):
        b = [self.he(self.blocks[0], '♪ ♪'), self.he(self.blocks[1], '...'), self.blocks[2]]
        self.assertEqual(self.parts.Screen(b, {}, None).late(0, 60000), 2)

    def test_one_request_is_no_longer_than_it_should_be(self):
        screen = self.parts.Screen(self.srt.parse_blocks(ENGLISH), {}, None)
        self.assertEqual(len(screen.ahead(100, 60, 100000, 10 ** 9)), 60)
        self.assertLessEqual(sum(len(b) + 2 for _p, b in screen.ahead(100, 1000, 2800, 10 ** 9)), 2800)
        self.assertEqual(len(screen.ahead(100, 1000, 100000, 30000)), 11)      # 30 s of the film, a line in 3 s

    def test_the_ais_line_is_shown_before_googles(self):
        b, kept = self.blocks, self.parts.Kept('h')
        for order in (0, 1):
            for what in ((0, 1) if order else (1, 0)):
                if what:
                    kept.save_stand_in([self.he(x, 'של גוגל') for x in b[:4]])
                else:
                    kept.save(b[2:6], [self.he(x, 'של הבינה') for x in b[2:6]], 'sign')
            starts = [self.srt._block_start(x) for x in b[:6]]
            self.assertEqual([kept.hebrew()[s] for s in starts], ['של גוגל'] * 2 + ['של הבינה'] * 4)
            self.assertIsNone(kept.part(b[:4], ''))
            kept.drop()

    def test_a_search_that_could_not_download_is_no_search(self):
        with mock.patch.dict(sys.modules, self.mods):
            from resources.lib import arabic_gender as gender
        for downloads, none_fits in (('', False), ('-', False), ('+', True), ('+' * 8 + '--', True),
                                     ('+' * 7 + '---', False), ('-' * 9 + '+', False)):
            plan = gender.ReferencePlan(ENGLISH, self.blocks, [('he', {'text': d}) for d in downloads], len(downloads))
            with mock.patch.object(gender, '_download_candidate', lambda c: 'text' if c['text'] == '+' else None), \
                    mock.patch.object(gender, 'align_one', lambda *a, **k: (None, 'another cut')), \
                    mock.patch.object(gender, '_log', lambda *a, **k: None):
                self.assertEqual(plan.next(), (None, None))
            self.assertEqual(plan.none_fits(), none_fits, downloads)
        for compared, none_fits in ((1, False), (4, False), (5, True)):          # ...and then its minute was over
            plan = gender.ReferencePlan(ENGLISH, self.blocks, [('he', {'text': n}) for n in range(9)], 9)
            def slow(c, plan=plan, last=compared - 1):
                plan._active_elapsed = 999 if c['text'] == last else 0
                return 'text'
            with mock.patch.object(gender, '_download_candidate', slow), mock.patch.object(gender, '_log', lambda *a, **k: None), \
                    mock.patch.object(gender, 'align_one', lambda *a, **k: (None, 'another cut')):
                self.assertEqual(plan.next(), (None, None))
            self.assertEqual((plan._compared, plan.none_fits()), (compared, none_fits))

    def test_how_long_a_search_that_found_nothing_holds(self):
        kept = self.parts.Kept('h')
        self.assertFalse(kept.no_reference())
        kept.note_no_reference()
        self.assertTrue(kept.no_reference())
        self.assertEqual(kept.hebrew(), {})
        old = time.time() - 7 * 3600
        os.utime(os.path.join(kept.folder, 'no_reference'), (old, old))
        self.assertFalse(kept.no_reference())
        kept.note_no_reference()
        self.assertTrue(kept.no_reference())
        kept.drop()
        self.assertFalse(kept.no_reference())

    def watch(self, over_after=99, open_=True):
        """LateLines beside a screen on which some line is always late; the job is over after `over_after` requests.
        `open_`: the screen still takes views."""
        seen = {'asked': 0, 'told': 0, 'stood in': 0, 'shown': 0}

        def count(what, answer=None):
            seen[what] += 1
            return answer
        screen = types.SimpleNamespace(
            late=lambda start, end: 0, ahead=lambda *a: [(0, self.blocks[0])],
            stand_in=lambda asked, got: count('stood in', 1), show=lambda: count('shown', open_))
        late = self.parts.LateLines(
            screen, lambda: 1000, lambda blocks: count('asked', [self.he(blocks[0], 'שלום')]),
            lambda: seen['asked'] >= over_after, lambda: count('told'), since=time.monotonic() - 100)
        with mock.patch.object(late, 'LOOK', 0.01):
            held = late.start()
            kodi.until(lambda: seen['shown'] >= 3 or not late._thread.is_alive(), 5)
            del held
            late._thread.join(5)
        self.assertFalse(late._thread.is_alive())
        return seen

    def test_the_viewer_is_told_at_the_first_line_only(self):
        seen = self.watch()
        self.assertGreaterEqual(seen['shown'], 3)
        self.assertEqual(seen['told'], 1)

    def test_the_viewer_is_not_told_of_what_came_too_late(self):
        self.assertEqual(self.watch(open_=False), {'asked': 1, 'told': 0, 'stood in': 1, 'shown': 1})

    def test_an_answer_after_the_end_is_not_used(self):
        self.assertEqual(self.watch(over_after=1), {'asked': 1, 'told': 0, 'stood in': 0, 'shown': 0})

    def test_a_kept_part_is_the_same_part_made_the_same_way(self):
        b = self.blocks
        kept = self.parts.Kept('abc')
        out = [self.he(x, 'שלום') for x in b[:5]]
        self.assertTrue(kept.save(b[:5], out, 'sign', {'noar': 5}, True))
        got = kept.part(b[:5], 'sign')
        self.assertEqual((got['blocks'], got['counts'], got['ref'], got['by']), (out, {'noar': 5}, True, []))
        self.assertIsNone(kept.part(b[:5], 'another'))
        self.assertIsNone(kept.part(b[:6], 'sign'))
        self.assertIsNone(self.parts.Kept('abd').part(b[:5], 'sign'))
        self.assertEqual(sorted(kept.hebrew()), [self.srt._block_start(x) for x in b[:5]])
        kept.save(b[5:10], [self.he(b[5], 'שלום')] + b[6:10], 'sign')    # lines left in English: the screen only
        self.assertIsNone(kept.part(b[5:10], 'sign'))
        self.assertEqual(len(kept.hebrew()), 6)
        kept.drop()
        self.assertEqual((kept.part(b[:5], 'sign'), kept.hebrew()), (None, {}))

    def test_a_file_that_was_cut_is_no_part(self):
        b = self.blocks
        kept = self.parts.Kept('abc')
        kept.save(b[:5], [self.he(x, 'שלום') for x in b[:5]], 'sign')
        path = kept._file(b[:5])
        whole = Path(path).read_text(encoding='utf-8')
        for cut in (whole[:40], '', '[]', '{"sign": "sign"}', '{"sign": "sign", "blocks": [1, 2]}',
                    json.dumps({'sign': 'sign', 'blocks': b[:4]}), json.dumps({'sign': 'sign', 'blocks': b[5:10]})):
            Path(path).write_text(cut, encoding='utf-8')
            self.assertIsNone(kept.part(b[:5], 'sign'), cut)
            kept.hebrew()
        self.assertEqual([n for n in os.listdir(kept.folder) if n.endswith('.tmp')], [])

    def test_what_nobody_came_back_to_is_taken_away(self):
        for name in ('old', 'new'):
            self.parts.Kept(name).save(self.blocks[:2], self.blocks[:2], 'sign')
        past = time.time() - self.parts.Kept.OLD - 60
        os.utime(os.path.join(self.folder, 'parts', 'old'), (past, past))
        self.parts.Kept.sweep()
        self.assertEqual(os.listdir(os.path.join(self.folder, 'parts')), ['new'])

    def test_a_full_disk_stops_nothing(self):
        with mock.patch.object(self.parts.os, 'replace', side_effect=OSError('test: full')):
            self.assertFalse(self.parts.Kept('abc').save(self.blocks[:2], self.blocks[:2], 'sign'))


if __name__ == '__main__':
    unittest.main()
