"""MoranSubs 0.3.129: a subtitle made for another copy is read as a staircase.

Field (a viewer, 25 Dec 2026): "too often it does not manage to synchronize, and some it calls synchronized are
not".  The log (Tulsa King S01E05): the Hebrew subtitle was 0.15 s late in the first two minutes and then half a
second later after every act break, 2.7 s at the end.  The file's own tracks showed it line by line, but no single
shift and no clock fits it, and the older planners want steps of seconds or other languages as witnesses.  On 82
pairs of a Hebrew subtitle and a playing file (13 popular titles) 30 sat in place after the old check and 82 after
this one; of 134 pairs of strangers none was accepted by either.

The episodes here are made up (numbers only) by the generator of test_subsync_text_lanes, so where every line
belongs is known."""
import importlib.util
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_subsync_text_lanes as lanes  # noqa: E402

sub, sa, st = lanes.sub, lanes.sa, lanes.sub.sync_stairs
EP, CLASSIC, FINE, ZIGZAG = lanes.EP, lanes.CLASSIC, lanes.FINE, lanes.ZIGZAG
BLURAY = 'Show.S01E01.Pilot.1080p.BluRay.x264-GRP'
CUT_A = lanes.CUT_A


def starts(cues):
    return sorted(int(c[0]) for c in cues)


def off(ep, answer_steps, shifts, limit=400):
    """The lines that end more than ``limit`` ms from where they belong."""
    truth = [shifts[sum(c[0] >= b for b in ep.breaks)] for c in ep.hebrew]
    return [i for first, last, offset in answer_steps for i in range(first, last + 1)
            if abs(offset - truth[i]) > limit]


class Maps(unittest.TestCase):
    """sync_stairs.match: one track, one subtitle."""

    def test_the_acts_and_their_delays_are_found(self):
        for shifts in (CLASSIC, FINE, ZIGZAG, [0, -2300, -4500, -6800, -9100, -11300],
                       [0, 6000, 12000, 18000, 24000, 30000]):
            found = st.match(starts(EP.english), lanes.stepped(EP.hebrew, EP.breaks, shifts))
            self.assertIsNotNone(found, shifts)
            self.assertEqual(found['scale'], 1.0)
            got = [p['offset'] for p in found['parts']]
            self.assertEqual(len(got), len(shifts), got)
            for a, b in zip(got, shifts):
                self.assertLess(abs(a - b), 200, got)
            wrong = off(EP, [(p['first'], p['last'], p['offset']) for p in found['parts']], shifts)
            self.assertLessEqual(len(wrong), 4, shifts)       # a line or two beside a step, of 600

    def test_one_step_and_no_step(self):
        for shifts, parts in (([0, 0, 0, 1400, 1400, 1400], 2), ([2600] * 6, 1), ([0] * 6, 1)):
            found = st.match(starts(EP.english), lanes.stepped(EP.hebrew, EP.breaks, shifts))
            self.assertEqual(len(found['parts']), parts)
            self.assertEqual(off(EP, [(p['first'], p['last'], p['offset']) for p in found['parts']], shifts), [])

    def test_a_far_shift_is_found_by_the_second_look(self):
        found = st.match(starts(EP.english), [(s + 171000, e + 171000) for s, e in EP.hebrew])
        self.assertEqual(len(found['parts']), 1)
        self.assertLess(abs(found['parts'][0]['offset'] - 171000), 120)

    def test_another_clock_is_a_clock_and_not_a_staircase(self):
        for clock in (25.0 / 24, 24.0 / 25, 1001.0 / 1000, 1000.0 / 1001):
            found = st.match(starts(EP.english), [(s * clock + 900, e * clock + 900) for s, e in EP.hebrew])
            self.assertAlmostEqual(found['scale'], clock, places=9)
            self.assertLessEqual(len(found['parts']), 2)
            for part in found['parts']:
                self.assertLess(abs(part['offset'] - 900), 200)

    def test_strangers_have_no_map(self):
        for seed in (77, 4242, 5555, 9001, 31337, 86, 1201, 640):
            other = lanes.Episode(seed)
            for track in (other.english, other.other['fre']):
                found = st.match(starts(track), EP.hebrew)
                self.assertFalse(st._is_strong(found), (seed, found and found['per_line']))

    def test_too_few_lines_have_no_answer(self):
        self.assertIsNone(st.match(starts(EP.english), EP.hebrew[:st.MIN_LINES - 1]))
        self.assertIsNone(st.match(starts(EP.english)[:st.MIN_STARTS - 1], EP.hebrew))
        self.assertIsNone(st.match([], EP.hebrew))
        self.assertIsNone(st.match(starts(EP.english), []))

    def test_a_step_waits_for_the_silence(self):
        # Between two steps the lines tell; where they cannot, the pause does.
        for pause, more in ((200, 700), (700, 1500), (1500, 4000), (4000, 9000), (9000, 20000)):
            self.assertLess(st._silence(pause), st._silence(more))
        self.assertLess(st._silence(-1), st._silence(0))
        self.assertEqual(st._silence(90000), st._SILENCE[-1][1])

    def test_the_viewer_gets_the_interpreter_in_between(self):
        calls = []
        st.match(starts(EP.english), lanes.stepped(EP.hebrew, EP.breaks, CLASSIC), breathe=lambda: calls.append(1))
        self.assertGreater(len(calls), 50)


class AllTheTracks(unittest.TestCase):
    """sync_stairs.judge: what the tracks of one file say together."""

    def test_in_time_as_it_is(self):
        rng = random.Random(5)
        answer = st.judge([(starts(EP.english), 1), (starts(EP.other['fre']), 2)],
                          [(s + 180 + rng.uniform(-40, 40), e + 200) for s, e in EP.hebrew])
        self.assertTrue(answer['synced'])
        self.assertEqual(answer['same'], 2)

    def test_a_part_that_is_off_is_not_in_time(self):
        answer = st.judge([(starts(EP.english), 1)], lanes.stepped(EP.hebrew, EP.breaks, [0, 0, 0, 0, 0, 900]))
        self.assertFalse(answer['synced'])

    def test_a_subtitle_in_time_with_the_english_lines_alone_stays(self):
        # The other language begins a little after the English line.
        late = [int(s + 420) for s, _e in EP.other['fre']]
        for tracks in ([(starts(EP.english), 1), (late, 2)], [(late, 2), (starts(EP.english), 1)]):
            self.assertTrue(st.judge(tracks, EP.hebrew)['synced'])

    def lands(self, tracks, lines):
        """How far from its place every line is after the answer: (the middle, the furthest but one in fifty)."""
        answer = st.judge(tracks, lines)
        self.assertEqual((answer['synced'], answer['scale']), (False, 1.0))
        moved = [lines[i][0] - offset for a, b, offset in answer['steps'] for i in range(a, b + 1)]
        self.assertEqual(len(moved), len(EP.hebrew))
        away = sorted(m - h[0] for m, h in zip(moved, EP.hebrew))
        return away[len(away) // 2], max(abs(away[len(away) // 50]), abs(away[-1 - len(away) // 50]))

    def test_of_two_languages_the_later_one_tells_the_place(self):
        # By ear, 26 Dec 2026 (Tulsa King S01E01 and S01E05, Dune: Part Two, 33 files): one English track in four begins
        # 0.4 to 0.8 s before the voice, the other language of the same file 0.1 s before it.  What was put right was
        # put to the English lines, half a second early.
        early = [s - 450 for s in starts(EP.english)]
        french, german = starts(EP.other['fre']), starts(EP.other['ger'])
        for tracks in ([(early, 1, 'en'), (french, 2, 'fr')], [(early, 1, 'en'), (early, 1, 'en'), (french, 2, 'fr')],
                       [(early, 1), (french, 2)], [(early, 1, 'en'), (french, 2, 'fr'), (german, 2, 'de')]):
            for shifts in ([-900] * 6, [2000] * 6, CLASSIC):
                middle, furthest = self.lands(tracks, lanes.stepped(EP.hebrew, EP.breaks, shifts))
                self.assertLess(abs(middle), 150, (len(tracks), shifts[:2]))
                self.assertLess(furthest, 400, (len(tracks), shifts[:2]))

    def test_the_languages_that_agree_outvote_a_later_one(self):
        late = [s + 300 for s in starts(EP.english)]
        tracks = [(late, 1, 'en'), (starts(EP.other['fre']), 2, 'fr'), (starts(EP.other['ger']), 2, 'de')]
        self.assertLess(abs(self.lands(tracks, lanes.stepped(EP.hebrew, EP.breaks, [2000] * 6))[0]), 150)

    def test_of_three_that_all_differ_the_middle_one(self):
        # one late language must not outvote two that are right only because they lie 0.15 s apart
        english = [s - 180 for s in starts(EP.english)]
        tracks = [(english, 1, 'en'), ([s - 10 for s in english], 1, 'en'), ([s - 30 for s in starts(EP.other['fre'])], 2, 'fr'),
                  ([s + 400 for s in starts(EP.other['ger'])], 2, 'de')]
        self.assertLess(abs(self.lands(tracks, lanes.stepped(EP.hebrew, EP.breaks, [2000] * 6))[0]), 150)
        # (and two tracks of one language are no second language)
        early = [s - 550 for s in starts(EP.english)]
        tracks = [(early, 1, 'en'), ([s + 300 for s in early], 1, 'en'), (starts(EP.other['fre']), 2, 'fr')]
        self.assertLess(abs(self.lands(tracks, lanes.stepped(EP.hebrew, EP.breaks, [2000] * 6))[0]), 150)
        # three tracks of one language are still that language alone (Frisco King S01E02)
        self.assertEqual(st._place([((), 1, 'en')] * 3, {0: 0.0, 1: 2.0, 2: 2.0}), (2.0, True))

    def test_beside_english_alone_a_right_subtitle_stays(self):
        # Frisco King S01E02: three English tracks 0.84 s before the voice, the Hebrew one 0.25 s before it was moved to
        # 0.77 s.  MobLand S01E02: English lines 0.2 s before the voice, then 0.1 s after it, then 0.5 s before it.
        def english(shifts):
            return [(starts(lanes.stepped(EP.english, EP.breaks, shifts)), 1, 'en')]
        self.assertTrue(st.judge(english([-520] * 6), EP.hebrew)['synced'])
        self.assertTrue(st.judge(english([-230, -230, 80, 80, -390, -390]), EP.hebrew)['synced'])
        # what comes before the English lines is early for certain, and what comes long after them late
        for shift in (-600, 800):
            middle, _furthest = self.lands(english([0] * 6), lanes.stepped(EP.hebrew, EP.breaks, [shift] * 6))
            self.assertLess(abs(middle), 120, shift)
        # another language keeps close to the voice, and a Hebrew track is the best witness there is
        for rank, language, cues in ((2, 'fr', EP.other['fre']), (0, 'he', EP.hebrew)):
            self.assertFalse(st.judge([([s - 520 for s in starts(cues)], rank, language)], EP.hebrew)['synced'], language)

    def test_beside_english_alone_only_the_part_that_is_elsewhere_is_moved(self):
        # (the end of MobLand S01E02: its last lines 1.4 s early, everything else in its place)
        cut = EP.hebrew[-25][0]
        lines = [(s - 1400, e - 1400) if s >= cut else (s, e) for s, e in EP.hebrew]
        moved = starts(lanes.stepped(EP.english, EP.breaks, [-230, -230, 80, 80, -200, -200]))
        answer = st.judge([(moved, 1, 'en')], lines)
        self.assertFalse(answer['synced'])
        self.assertEqual(answer['steps'][0][2], 0.0)
        self.assertEqual(len(answer['steps']), 2, answer['steps'])
        self.assertLess(answer['steps'][1][2], -1000)
        # and a staircase stays a staircase
        steps = st.judge([(starts(EP.english), 1, 'en')], lanes.stepped(EP.hebrew, EP.breaks, CLASSIC))['steps']
        self.assertLessEqual(len(off(EP, steps, CLASSIC)), 4)

    def test_beside_english_alone_every_limit(self):
        # A part: (how many lines, how many ms after the English line).
        def rule(*parts, scale=1.0):
            steps, at = [], 0
            for n, offset in parts:
                steps.append((at, at + n - 1, float(offset)))
                at += n
            return [(b - a + 1, offset) for a, b, offset in st._beside_english(steps, float(at), scale)]
        # one shift: up to 0.6 s after the line or 0.35 s before it, it is in its place
        self.assertEqual(rule((100, 590)), [(100, 0.0)])
        self.assertEqual(rule((100, 610)), [(100, 610.0)])
        self.assertEqual(rule((100, -340)), [(100, 0.0)])
        self.assertEqual(rule((100, -360)), [(100, -360.0)])
        self.assertEqual(rule((100, 300), scale=25 / 24), [(100, 300.0)], 'on another clock nothing is in its place')
        # nearly one shift: nine lines in ten close to it, and then the others only when they are close too
        self.assertEqual(rule((90, 1000), (10, 1340)), [(100, 1000.0)])
        self.assertEqual(rule((90, 1000), (10, 1400)), [(90, 1000.0), (10, 1400.0)])
        self.assertEqual(rule((80, 900), (20, 1300)), [(80, 900.0), (20, 1300.0)])
        self.assertEqual(rule((80, 100), (20, 500)), [(80, 100.0), (20, 500.0)])
        self.assertEqual(rule((95, 100), (10, 690)), [(105, 0.0)])
        self.assertEqual(rule((90, -400), (10, -100)), [(100, -400.0)])
        # five lines say nothing of their own
        self.assertEqual(rule((60, 200), (5, 2000), (60, 200)), [(125, 0.0)])
        # the rest stays, and a part that is really elsewhere comes to lie beside it, not on the English line
        self.assertEqual(rule((90, 400), (8, -1200)), [(90, 0.0), (8, -1600.0)])
        self.assertEqual(rule((95, -300), (8, 500)), [(95, 0.0), (8, 500.0)], 'the rest lies before the line: not farther from the voice')
        # a part that is close to the rest, and yet so far from the English line that it is off for certain
        for parts in (((95, 440), (60, 780)), ((95, 590), (10, 930)), ((95, -300), (8, -500)), ((95, 80), (8, -400))):
            self.assertEqual(rule(*parts), [(n, float(offset)) for n, offset in parts])

    def test_whole_acts_that_are_off_do_not_hide_behind_the_middle(self):
        # Usual English lines, 0.15 s before the voice (found by the review of 0.3.131, before it went out)
        for seed in (911, 12, 345, 678):
            ep = lanes.Episode(seed)
            english = [(s - 150, 1, 'en') for s in starts(ep.english)]
            tracks = [([s for s, _r, _l in english], 1, 'en')]
            for shifts in ([440] * 3 + [780] * 3, [-800] * 2 + [-480] * 4, [100, 100, 440, 440, 780, 780]):
                lines = lanes.stepped(ep.hebrew, ep.breaks, shifts)
                answer = st.judge(tracks, lines)
                self.assertFalse(answer['synced'], (seed, shifts))
                late = [lines[i][0] - offset - ep.hebrew[i][0] for a, b, offset in answer['steps'] for i in range(a, b + 1)]
                self.assertLess(sum(1 for x in late if abs(x) > 600), 0.05 * len(late), (seed, shifts))

    def test_tracks_of_two_copies_in_one_file(self):
        moved = starts(lanes.stepped(EP.english, EP.breaks, CUT_A))
        french, german = starts(EP.other['fre']), starts(EP.other['ger'])
        # it is in time with two of them, and the preferred one is from elsewhere: it stays
        answer = st.judge([(moved, 1), (french, 2), (german, 2)], EP.hebrew)
        self.assertTrue(answer['synced'])
        self.assertNotEqual(answer['track'], 0)
        # in time with none of them: nobody can say which one is the file's
        third = lanes.stepped(EP.hebrew, EP.breaks, [900, -700, 1100, -500, 1300, -300])
        self.assertIsNone(st.judge([(moved, 1), (french, 2), (german, 2)], third))

    def test_a_track_that_is_late_from_its_first_line_to_its_last(self):
        # One badly timed track among right ones (the review of 25 Dec 2026): the subtitle that fits the others was moved
        # to it, called synchronized, and the shift went to the other viewers.
        english, french, german = starts(EP.english), starts(EP.other['fre']), starts(EP.other['ger'])
        staircase = lanes.stepped(EP.hebrew, EP.breaks, CLASSIC)
        for late in (700, 1000, 2500, 6000, -1000, 90000):
            hebrew = [int(s + late) for s, _e in EP.hebrew]
            moved = [s + late for s in english]
            for tracks in ([(hebrew, 0), (english, 1), (french, 2), (german, 2)], [(hebrew, 0), (english, 1)],
                           [(moved, 1), (french, 2), (german, 2)], [(english, 1), (french, 2), ([s + late for s in german], 2)],
                           [(moved, 1), (french, 2)]):
                answer = st.judge(tracks, EP.hebrew)
                self.assertTrue(answer and answer['synced'], (late, len(tracks), answer and answer['steps']))
                # in time with none of them: nobody can say which one is the file's
                self.assertIsNone(st.judge(tracks, staircase), (late, len(tracks)))
                # and one that is in time with the late track alone is left alone too
                along = [(s + late, e + late) for s, e in EP.hebrew]
                self.assertTrue(st.judge(tracks, along)['synced'], (late, len(tracks)))

    def test_a_subtitle_that_sits_on_one_of_two_neighbours(self):
        # half a second between two tracks is a matter of taste: neither of them moves what fits the other
        english, french = starts(EP.english), starts(EP.other['fre'])
        for apart in (450, 550):
            for tracks in ([(english, 1), ([s + apart for s in french], 2)], [([s + apart for s in english], 1), (french, 2)]):
                for lines in (EP.hebrew, [(s + apart, e + apart) for s, e in EP.hebrew]):
                    self.assertTrue(st.judge(tracks, lines)['synced'], (apart, tracks[0][0][:1]))

    def test_a_subtitle_that_sits_on_the_last_of_three(self):
        # Two tracks half a second later and earlier than the first one: they are a second apart from each other, and a
        # subtitle that sits on one of them is far from what the others say together.
        first, late, early = starts(EP.english), [s + 550 for s in starts(EP.english)], [s - 550 for s in starts(EP.other['fre'])]
        tracks = [(first, 1), (late, 1), (early, 2)]
        for shift in (-550, 0, 550):
            answer = st.judge(tracks, [(s + shift, e + shift) for s, e in EP.hebrew])
            self.assertEqual((answer['synced'], answer['same']), (True, 3), shift)

    def test_a_forced_track_is_not_asked(self):
        few = starts(EP.english)[::9]
        self.assertGreater(len(few), st.MIN_STARTS)
        answer = st.judge([(few, 0), (starts(EP.english), 1)], lanes.stepped(EP.hebrew, EP.breaks, CLASSIC))
        self.assertEqual(answer['track'], 1)

    def test_the_other_tracks_hear_where_a_step_is(self):
        lines = lanes.stepped(EP.hebrew, EP.breaks, CLASSIC)
        with patch.object(st, 'VOICES', 1):
            alone = st.judge([(starts(EP.english), 1), (starts(EP.other['fre']), 2),
                              (starts(EP.other['ger']), 2)], lines)
        together = st.judge([(starts(EP.english), 1), (starts(EP.other['fre']), 2),
                             (starts(EP.other['ger']), 2)], lines)
        self.assertLessEqual(len(off(EP, together['steps'], CLASSIC)), len(off(EP, alone['steps'], CLASSIC)))
        self.assertLessEqual(len(off(EP, together['steps'], CLASSIC)), 2)


class InTheEngine(unittest.TestCase):
    """subsync._verify_file_bundle and what is written from its answer."""

    def check(self, bundle, text, playing=lanes.WEB):
        return sub._verify_file_bundle(bundle, text, playing)

    def test_a_staircase_is_put_right(self):
        for shifts in (CLASSIC, FINE, ZIGZAG):
            text = EP.candidate(shifts)
            verdict, label, count = self.check(EP.bundle(), text)
            self.assertEqual(verdict['status'], sa.STATUS_FIXABLE, verdict.get('diag'))
            self.assertEqual((verdict['reason'], verdict['mode'], len(verdict['segments'])), ('stairs', 'piecewise', 6))
            self.assertEqual((label, count), ('FILE TRACK #3 en-US', len(EP.english)))
            fixed = sa.apply_verdict(text, verdict)
            self.assertEqual(fixed.count('-->'), text.count('-->'))
            self.assertGreater(EP.share_off(text), 0.70)
            self.assertLess(EP.share_off(fixed), 0.01)
            again = self.check(EP.bundle(), fixed)[0]
            self.assertEqual(again['status'], sa.STATUS_CONFIRMED, again.get('diag'))

    def test_the_only_track_of_the_file_is_enough(self):
        # (25 Dec 2026: the sound of 25 playing files against their own first track -- the speech begins
        # 0 to 0.55 s after the lines do in every one of them, at the start, in the middle and at the end.)
        text = EP.candidate(CLASSIC)
        for playing in (lanes.WEB, BLURAY, 'Show.S01E01.720p.HDTV.x264-GRP', '', None):
            verdict, _label, _count = self.check({'track_cues': [lanes.track(3, 'eng', EP.english)]}, text, playing)
            self.assertEqual(verdict['status'], sa.STATUS_FIXABLE, playing)
            self.assertLess(EP.share_off(sa.apply_verdict(text, verdict)), 0.01)

    def test_picture_subtitles_too(self):
        events = sorted(t for s, e in EP.english for t in (s, e))      # a caption appears, a caption goes
        disc = {'track': {'num': 4, 'codec': 'S_HDMV/PGS', 'lang': 'eng', 'forced': False, 'name': ''},
                'cues': sub._starts_to_cues([int(t) for t in events])}
        text = EP.candidate(CLASSIC)
        verdict, label, _count = self.check({'track_cues': [disc]}, text, BLURAY)
        self.assertEqual((verdict['status'], label), (sa.STATUS_FIXABLE, 'FILE TRACK #4 eng'))
        self.assertLess(EP.share_off(sa.apply_verdict(text, verdict)), 0.02)

    def test_markers_without_length_are_carried_along(self):
        # Some Blu-ray files have a '+' of no length at every act break (test_subsync_text_lanes).
        cues, marks = lanes.stepped(EP.hebrew, EP.breaks, CLASSIC), []
        for n, cut in enumerate(EP.breaks):
            last = max(c[1] for c, h in zip(cues, EP.hebrew) if h[0] < cut)
            marks.append([last + 1500, last + 1500])
        text = lanes.srt(sorted(cues + marks))
        verdict = self.check(EP.bundle(), text)[0]
        before, after = sa._timed_signature(text), sa._timed_signature(sa.apply_verdict(text, verdict))
        self.assertEqual([i for i, c in enumerate(before) if c[0] == c[1]],
                         [i for i, c in enumerate(after) if c[0] == c[1]])
        self.assertTrue(all(b[0] >= a[0] for a, b in zip(after, after[1:])))
        spoken = [c[0] for c in after if c[1] > c[0]]
        self.assertLessEqual(sum(1 for a, b in zip(spoken, EP.hebrew) if abs(a - b[0]) > 400), 4)

    def test_a_small_shift_is_put_right_too(self):
        # The old check left everything under a second alone, as it could not tell it from a translator's habit.
        text = lanes.srt([[s + 700, e + 700] for s, e in EP.hebrew])
        verdict = self.check(EP.bundle(), text)[0]
        self.assertEqual((verdict['status'], verdict['mode'], verdict['segments']), (sa.STATUS_FIXABLE, 'global', []))
        self.assertLess(abs(verdict['offset_ms'] - 700), 100)

    def test_the_engine_tells_the_judge_the_languages(self):
        # 'en-US' beside an SDH twin tagged 'eng' is one language, and English alone is told apart from two languages
        early = [[s - 520, e - 520] for s, e in EP.english]
        alone = {'track_cues': [lanes.track(3, 'en-US', early), lanes.track(4, 'eng', early)]}
        self.assertEqual(self.check(alone, lanes.srt(EP.hebrew))[0]['status'], sa.STATUS_CONFIRMED)
        text = lanes.srt([[s + 2000, e + 2000] for s, e in EP.hebrew])
        two = {'track_cues': [lanes.track(3, 'en-US', early), lanes.track(5, 'fre', EP.other['fre'])]}
        verdict = self.check(two, text)[0]
        self.assertEqual(verdict['status'], sa.STATUS_FIXABLE)
        self.assertLess(abs(verdict['offset_ms'] - 2000), 150)

    def test_only_english_lines_are_early_a_providers_subtitle_in_another_language_is_not(self):
        early = lanes.srt([[s - 520, e - 520] for s, e in EP.english])
        for language, status in (('en', sa.STATUS_CONFIRMED), ('eng', sa.STATUS_CONFIRMED), (None, sa.STATUS_CONFIRMED), ('und', sa.STATUS_CONFIRMED),
                                 ('fr', sa.STATUS_FIXABLE), ('nl', sa.STATUS_FIXABLE), ('he', sa.STATUS_FIXABLE)):
            verdict = sub._stairs_against(early, lanes.srt(EP.hebrew), rank=sub._reference_rank({'language': language}))
            self.assertEqual(verdict['status'], status, language)
        source = Path(sub.__file__).read_text('utf-8')
        self.assertEqual(source.count('rank=_reference_rank('), 2, 'both places that lay a subtitle beside one of a provider')
        self.assertEqual(source.count("'language': oracle.get('language')"), 1, 'the second of them is told the language by the first')

    def test_in_time_stays_as_it_is(self):
        verdict = self.check(EP.bundle(), lanes.srt(EP.hebrew))[0]
        self.assertEqual((verdict['status'], verdict['reason']), (sa.STATUS_CONFIRMED, 'stairs'))
        self.assertEqual(verdict['segments'], [])

    def test_the_older_checks_decide_where_this_one_has_no_answer(self):
        text = EP.candidate(CLASSIC)
        for nothing in ({'sync_stairs': None}, {'_stairs_file_verdict': lambda profiles, text: None}):
            with patch.multiple(sub, **nothing):
                verdict, label, _count = self.check(EP.bundle(), text)
            self.assertEqual(verdict.get('validation_proof'), 'native-text-lane-v1')
        stranger = lanes.Episode(4242).candidate(CLASSIC)
        self.assertIsNone(sub._stairs_file_verdict(EP.bundle()['track_cues'], stranger))
        self.assertEqual(self.check(EP.bundle(), stranger)[0]['status'], sa.STATUS_UNKNOWN)

    def test_a_map_that_cannot_be_written_is_no_answer(self):
        text = EP.candidate(CLASSIC)
        with patch.object(sub.sync_align, 'apply_verdict', side_effect=ValueError('refused')):
            self.assertIsNone(sub._stairs_file_verdict(EP.bundle()['track_cues'], text))
        with patch.object(sub.sync_stairs, 'judge', side_effect=RuntimeError('broken')):
            self.assertIsNone(sub._stairs_file_verdict(EP.bundle()['track_cues'], text))
        damaged = text.replace(' --> ', ' -> ', 1)
        self.assertIsNone(sub._stairs_file_verdict(EP.bundle()['track_cues'], damaged))

    def test_a_reference_of_the_same_source_brings_no_other_clock(self):
        slow = lanes.srt(EP.hebrew, 25.0 / 24)
        english = lanes.srt(EP.english)
        self.assertEqual(sub._stairs_against(english, slow)['status'], sa.STATUS_FIXABLE)
        self.assertIsNone(sub._stairs_against(english, slow, own_clock=True))
        self.assertEqual(sub._stairs_against(english, EP.candidate(CLASSIC), own_clock=True)['mode'], 'piecewise')

    def test_one_shift_no_longer_hides_a_staircase(self):
        # _agrees_with_proven: another row was proven, and the one on screen "ran on the same timeline".
        proven = lanes.srt(lanes.author(4, EP.lines, 0.25, 0.2, 170, 260, 0.04))
        confirmed = {'status': sa.STATUS_CONFIRMED}
        self.assertIsNotNone(sub._agrees_with_proven(lanes.srt(EP.hebrew), proven, confirmed))
        self.assertIsNone(sub._agrees_with_proven(EP.candidate(FINE), proven, confirmed))
        self.assertIsNone(sub._agrees_with_proven(EP.candidate([0, 0, 0, 900, 900, 900]), proven, confirmed))
        # a proven Hebrew one is no English track: half a second after it is late
        self.assertIsNone(sub._agrees_with_proven(EP.candidate([520] * 6), proven, confirmed))

    def test_the_separate_channel_has_it(self):
        # subsync imports it inside a try: without it nothing would be reported, and nothing would be better
        spec = importlib.util.spec_from_file_location('standalone', HERE.parent / 'tools' / 'build_standalone_moransubs.py')
        standalone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(standalone)
        for name in ('subsync.py', 'sync_align.py', 'sync_stairs.py'):
            self.assertIn(name, standalone.STANDALONE_LIB_FILES)

    def test_stored_answers_of_the_older_engine_are_worked_out_again(self):
        self.assertEqual(sub._VERDICT_VERSION, 32)


class WhatIsWritten(unittest.TestCase):

    def test_a_line_that_would_run_into_the_next_act_ends_when_it_starts(self):
        # The file has a shorter pause at the step than the subtitle was made for.
        text = lanes.srt([[1000, 3000], [4000, 9000], [9500, 12000], [13000, 15000]])
        verdict = {'status': sa.STATUS_FIXABLE, 'scale': 1.0, 'offset_ms': 0.0, 'mode': 'piecewise', 'segments': [
            {'cand_from_ms': None, 'cand_to_ms': 9500, 'offset_ms': 0.0},
            {'cand_from_ms': 9500, 'cand_to_ms': None, 'offset_ms': 1500.0}]}
        self.assertEqual([c[:2] for c in sa._timed_signature(sa.apply_verdict(text, verdict))],
                         [(1000, 3000), (4000, 8000), (8000, 10500), (11500, 13500)])
        # ... but not down to a flash: then the map is refused, as before
        verdict['segments'][1]['offset_ms'] = 5200.0
        with self.assertRaises(ValueError):
            sa.apply_verdict(text, verdict)

    def test_only_a_step_shortens_a_line(self):
        # Two lines the subtitle itself shows together stay together, and one shift cuts nothing.
        text = lanes.srt([[1000, 6000], [4000, 9000], [20000, 22000]])
        one = {'status': sa.STATUS_FIXABLE, 'scale': 1.0, 'offset_ms': 700.0}
        self.assertEqual([c[:2] for c in sa._timed_signature(sa.apply_verdict(text, one))],
                         [(300, 5300), (3300, 8300), (19300, 21300)])
        two = dict(one, mode='piecewise', segments=[
            {'cand_from_ms': None, 'cand_to_ms': 4000, 'offset_ms': 0.0},
            {'cand_from_ms': 4000, 'cand_to_ms': None, 'offset_ms': 300.0}])
        self.assertEqual([c[:2] for c in sa._timed_signature(sa.apply_verdict(text, two))],
                         [(1000, 5700), (3700, 8700), (19700, 21700)])      # their overlap is what it was

    def test_two_slips_of_the_pen_do_not_cost_the_whole_file(self):
        good = lanes.srt(EP.hebrew)
        self.assertEqual(sa._mended(good), good)
        for eol in ('\n', '\r\n'):
            glued = good.rstrip().replace('\n', eol) + eol + '999' + eol + '02:49:005,027 --> 02:49:07,026' + eol + 'credit' + eol
            self.assertIn('malformed', sa._preflight_srt(glued)[1])       # a reference is still read strictly
            cues, error = sa._preflight_srt(glued, True)
            self.assertEqual((error, len(cues)), ('', len(EP.hebrew) + 1))
            self.assertEqual((cues[-1]['start'], cues[-1]['end']), (10145027, 10147026))
            fixed = sa.apply_verdict(glued, {'status': sa.STATUS_FIXABLE, 'scale': 1.0, 'offset_ms': 1000.0})
            self.assertEqual(fixed.count('-->'), glued.count('-->'))
            self.assertIn('02:49:04,027 --> 02:49:06,026', fixed)
        # a number that is spoken is no cue number, and a damage that leaves a doubt still refuses the file
        spoken = '1\n00:00:05,000 --> 00:00:06,000\n1984\n\n2\n00:00:07,000 --> 00:00:09,000\n12\n13\n'
        self.assertEqual(sa._mended(spoken), spoken)
        self.assertTrue(sa._preflight_srt('1\n00:00:05,000 --> 00:00:06,000\na\n00:00:07,000 --> 00:00:08,000\nb\n', True)[1])


if __name__ == '__main__':
    unittest.main()
