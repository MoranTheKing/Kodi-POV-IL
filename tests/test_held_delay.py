"""MoranSubs 0.3.129: a delay Kodi keeps for the file does not move a subtitle that was proven right.

Kodi stores the subtitle delay a viewer sets with the FILE.  It stays when another subtitle is chosen and is back
when the same link is played again, and no add-on can change it (Kodi 21's JSON-RPC does not know the property).  So
a subtitle SubSync had just corrected, or confirmed, was shown off by exactly the delay that had been set for the one
before it: "some it calls synchronized are not" (a viewer, 25 Dec 2026).  Such a subtitle is now written for the
delay that is there, and written again without it when the viewer takes the delay back; a delay belongs to the
subtitle it was set on.  Kodi's +1.0 s shows a cue 1 s EARLIER (test_human_delay_learning), so what has to be on
screen at 30.0 s is written at 31.0 s.

On the QA Kodi (Tulsa King S01E05, -2.0 s set by hand): a corrected subtitle and one that fits as it is came on
within 0.2 s of the file's own lines; before, 2 s late."""
import json
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_human_delay_learning as learning  # noqa: E402

Base, CUT, PLAYING = learning.legacy.RemotePlaybackSafety, learning.CUT, learning.PLAYING
TEXT = ''.join('%d\n00:%02d:%02d,000 --> 00:%02d:%02d,500\nline %d\n\n' % (
    n + 1, (30 + n * 4) // 60, (30 + n * 4) % 60, (32 + n * 4) // 60, (32 + n * 4) % 60, n) for n in range(80))


class HeldDelay(unittest.TestCase):
    setUp = Base.setUp
    _stream_hash = Base._stream_hash
    _selection_snapshot = Base._selection_snapshot
    _selection_matches = Base._selection_matches
    _bound_job = Base._bound_job
    kodi_delay = learning.HumanDelayLearning.kodi_delay

    def verdict(self, status='FIXABLE', offset=2000.0, **more):
        return dict({'v': self.sub._VERDICT_VERSION, 'status': getattr(self.sub.sync_align, 'STATUS_' + status),
                     'scale': 1.0, 'offset_ms': offset, 'mode': 'global', 'segments': [], 'diag': ''}, **more)

    def first(self, text):
        return self.sub.sync_align._timed_signature(text)[0][0] / 1000.0

    # ---- what is noted -------------------------------------------------------
    def notes(self, verdict):
        return {k: v for k, v in (verdict or {}).items() if k in self.sub._HELD_DELAYS}

    def test_a_delay_that_was_there_is_noted_with_the_answer(self):
        note = self.sub._note_held_delay
        self.kodi_delay('-1.500 s')
        for before in (-1500.0, None):              # (None: a stored answer, delivered now)
            self.assertEqual(self.notes(note(self.verdict(), before)), {'under_delay_ms': -1500.0})
            self.assertEqual(self.notes(note(self.verdict('CONFIRMED', 0.0), before)), {'under_delay_ms': -1500.0})
        # changed while this subtitle was being checked: a fix reckons with it (made for the same fault), on a
        # subtitle that fits as it is it is the viewer's own hand
        self.assertEqual(self.notes(note(self.verdict(), 0.0)), {'under_delay_ms': -1500.0})
        self.assertEqual(self.notes(note(self.verdict('CONFIRMED', 0.0), 0.0)), {'hand_delay_ms': -1500.0})

    def test_a_note_holds_for_the_delay_it_speaks_of(self):
        note = self.sub._note_held_delay
        self.kodi_delay('-1.500 s')
        for known in ({'under_delay_ms': -1500.0}, {'hand_delay_ms': -1500.0},
                      {'under_delay_ms': 900.0, 'hand_delay_ms': -1520.0}):
            verdict = self.verdict('CONFIRMED', 0.0, **known)
            self.assertIs(note(verdict, -1500.0), verdict)
        # another delay, set on another subtitle since: the older notes are of no use
        for known in ({'under_delay_ms': 900.0}, {'hand_delay_ms': 900.0},
                      {'under_delay_ms': 900.0, 'hand_delay_ms': 700.0}):
            self.assertEqual(self.notes(note(self.verdict('CONFIRMED', 0.0, **known))), {'under_delay_ms': -1500.0})
        # no delay here (another link): they are kept for the link they belong to
        self.kodi_delay('0.000 s')
        verdict = self.verdict('CONFIRMED', 0.0, under_delay_ms=900.0)
        self.assertIs(note(verdict), verdict)

    def test_what_is_never_reckoned_with(self):
        note = self.sub._note_held_delay
        for label in ('0.000 s', '0.300 s', '-0.350 s', ''):          # none, a matter of taste, unknown
            self.kodi_delay(label)
            self.assertNotIn('under_delay_ms', note(self.verdict(), 0.0), label)
        self.kodi_delay('2.000 s')
        self.assertNotIn('under_delay_ms', note(self.verdict('UNKNOWN', 0.0), 2000.0))
        self.assertIsNone(note(None, 2000.0))

    # ---- what is written -----------------------------------------------------
    def test_on_screen_is_what_was_proven(self):
        for label, delay in (('1.500 s', 1.5), ('-2.250 s', -2.25)):
            self.kodi_delay(label)
            answer = self.sub._note_held_delay(self.verdict(offset=2000.0), delay * 1000)
            fixed = self.sub.sync_align.apply_verdict(TEXT, answer)            # right without a delay: 28.0
            written, moved, plain = self.sub._for_held_delay(str(self.subtitle), fixed, answer)
            self.assertAlmostEqual(self.first(written) - delay, 28.0)          # ... and on screen under it
            self.assertEqual(Path(plain).read_text(encoding='utf-8'), fixed)
            self.assertAlmostEqual(moved, delay * 1000)
            # the delivery record speaks of what was written: what a later delay of the viewer adds to
            self.assertAlmostEqual(self.sub._screen_offset(answer, moved), 2000.0 - delay * 1000)
            report = self.sub.finalize_delay_session(
                {'key': 'h|' + CUT, 'playing': PLAYING, 'scale': 1.0, 'mode': 'global', 'cut_signature': CUT,
                 'offset': self.sub._screen_offset(answer, moved)}, delay + 0.7, 600, settled_s=400)
            self.assertAlmostEqual(report['offset_ms'], 2000.0 + 700.0)          # +0.7 on top of the right place

    def test_another_link_has_no_delay_and_gets_the_plain_text(self):
        answer = self.verdict(under_delay_ms=1500.0)
        for label in ('0.000 s', ''):
            self.kodi_delay(label)
            self.assertEqual(self.sub._for_held_delay('x.srt', TEXT, answer), (TEXT, 0.0, ''), label)
        # nudged on this subtitle since: what is on screen keeps the viewer's nudge, as it was when they left
        self.kodi_delay('1.800 s')
        written, moved, _plain = self.sub._for_held_delay('x.srt', TEXT, dict(answer, hand_delay_ms=1800.0))
        self.assertEqual((self.first(written), moved), (31.5, 1500.0))
        # the viewer's own hand and nothing before it: the text as it is
        self.assertEqual(self.sub._for_held_delay('x.srt', TEXT, self.verdict(hand_delay_ms=1800.0)), (TEXT, 0.0, ''))
        # a first line that would have to come before the film begins: nothing is touched
        early = '1\n00:00:00,400 --> 00:00:01,000\na\n\n2\n00:00:03,000 --> 00:00:04,000\nb\n'
        self.assertEqual(self.sub._for_held_delay('x.srt', early, self.verdict(under_delay_ms=-90000.0))[1], 0.0)

    def test_a_line_that_cannot_come_so_early_is_back_with_the_plain_text(self):
        # -2.0 s: a line at 1.0 s would have to be written a second before the film begins.
        first = '1\n00:00:01,000 --> 00:00:01,900\nline a\n\n'
        text = first + ''.join('%d\n%s' % (n + 2, c.split('\n', 1)[1] + '\n\n') for n, c in enumerate(TEXT.strip().split('\n\n')))
        self.kodi_delay('-2.000 s')
        written, moved, plain = self.sub._for_held_delay(str(self.subtitle), text, self.verdict(under_delay_ms=-2000.0))
        self.assertEqual((moved, 'line a' in written, written.count('-->')), (-2000.0, False, 80))
        self.assertEqual(Path(plain).read_text(encoding='utf-8'), text)

    def test_staircases_too(self):
        self.kodi_delay('1.000 s')
        answer = self.sub._note_held_delay(self.verdict(mode='piecewise', segments=[
            {'cand_from_ms': None, 'cand_to_ms': 150000, 'offset_ms': 500.0},
            {'cand_from_ms': 150000, 'cand_to_ms': None, 'offset_ms': 1500.0}]), 1000.0)
        written = self.sub._for_held_delay('x.srt', self.sub.sync_align.apply_verdict(TEXT, answer), answer)[0]
        cues = self.sub.sync_align._timed_signature(written)
        self.assertEqual((cues[0][0], cues[-1][0]), (30000 - 500 + 1000, 346000 - 1500 + 1000))
        self.assertEqual(len(cues), 80)

    # ---- whose delay it is ---------------------------------------------------
    def store(self, **verdicts):
        self.kept = dict(verdicts)
        self.sub._load_verdicts = lambda: {k: dict(v) for k, v in self.kept.items()}
        self.sub._store_verdict = lambda key, verdict: self.kept.__setitem__(key, dict(verdict))

    def test_the_watcher_notes_the_viewers_hand_on_the_subtitle_it_was_set_on(self):
        own = dict(self.verdict(offset=800.0), own_fix=1)
        old = dict(self.verdict('CONFIRMED', 0.0), v=self.sub._VERDICT_VERSION - 1)
        self.store(mine=self.verdict('CONFIRMED', 0.0), other=self.verdict(), own=own, old=old)
        session = self.sub.DelaySession({'key': 'mine'})
        for delay in (-2.0, -2.0):                          # there when it came on
            session.sample(delay, True)
        self.assertEqual(self.notes(self.kept['mine']), {})
        session.sample(-1.3, True)
        self.assertEqual(self.notes(self.kept['mine']), {'hand_delay_ms': -1300.0})
        for key in ('own', 'old', 'none', None):
            session = self.sub.DelaySession({'key': key})
            session.sample(0.0, True)
            session.sample(0.7, True)
        self.assertEqual(self.kept['own'], dict(own, hand_delay_ms=700.0, hand_on=[1.0, 0.0]))
        self.assertEqual((self.kept['old'], self.kept['other']), (old, self.verdict()))
        self.assertNotIn('none', self.kept)

    def test_a_delay_set_before_the_watchers_first_look(self):
        # The watcher looks every ten seconds; the record says what the delay was when the subtitle came on.
        for before, now, notes in ((0.0, -1.2, {'hand_delay_ms': -1200.0}), (-2000.0, -2.0, {}), (None, -2.0, {})):
            self.store(mine=self.verdict('CONFIRMED', 0.0))
            session = self.sub.DelaySession({'key': 'mine', 'delay_ms': before})
            session.sample(now, True)
            self.assertEqual(self.notes(self.kept['mine']), notes, before)
            self.assertIsNone(session.changed_at)             # nothing is learned from it
        self.kodi_delay('-0.700 s')
        self.sub._record_delivery({}, PLAYING, 'mine', 1.0, 0.0, selection=self._selection_snapshot())
        self.assertEqual(self.sub.current_delivery_record()['delay_ms'], -700.0)

    def own(self, **more):
        return self.verdict(offset=1500.0, own_fix=1, human_delay_ms=1500.0, made_at_ms=[1500.0], base_scale=1.0,
                            base_offset_ms=0.0, **more)

    def test_a_viewers_own_fix(self):
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        # it stays when the check gets a new version: it is a person's decision, not the check's
        for version in (30, self.sub._VERDICT_VERSION):
            self.store(**{key: dict(self.own(), v=version)})
            self.kodi_delay('0.000 s')
            self.assertEqual(self.first(self.pick()[0]), 28.5, version)
            # the link it was made on: Kodi has it already
            self.kodi_delay('1.500 s')
            self.assertEqual(self.first(self.pick()[0]), 30.0, version)
            # a delay that was set for another subtitle is not added to it
            self.kodi_delay('-0.700 s')
            text, record = self.pick()
            self.assertAlmostEqual(self.first(text) + 0.7, 28.5)
            self.assertAlmostEqual(record, 1500.0 + 700.0)
            # ... one that the viewer added on this very subtitle is, for as long as the delay is theirs: on another
            # link (the fix is in the text), and on the one it was made on (the text is the plain one, 1.5 s is Kodi's)
            for held, first, now in (('0.000 s', 28.5, -0.7), ('1.500 s', 30.0, 1.8), ('1.500 s', 30.0, 1.2)):
                self.store(**{key: dict(self.own(), v=version)})
                self.kodi_delay(held)
                text, record = self.pick()
                self.assertAlmostEqual(self.first(text), first)
                session = self.sub.DelaySession({'key': key, 'mode': 'global', 'scale': 1.0, 'offset': record})
                session.sample(float(held.split()[0]), True)
                session.sample(now, True)
                self.kodi_delay('%.3f s' % now)
                self.assertAlmostEqual(self.first(self.pick()[0]), first, 7, (version, held, now))
                self.assertTrue(self.kept[key]['own_fix'])

    def test_a_hand_counts_only_on_the_text_it_was_set_on(self):
        # A row trusted by its name is judged by the file on every play.  1.5 s was set by hand when nothing was known;
        # now the file proves that it is 2.0 s late: both together would show it 1.5 s too early.
        fixable, fits = self.verdict(offset=2000.0), self.verdict('CONFIRMED', 0.0)
        steps = self.verdict(offset=2000.0, mode='piecewise', segments=[{'offset_ms': 2000.0}, {'offset_ms': 3000.0}])
        self.kodi_delay('1.500 s')

        def left(stored, answer):
            self.store(k=stored)
            return self.notes(self.sub._note_held_delay(dict(self.sub._held_notes('k', answer), **answer), 1500.0))
        reckoned, hand = {'under_delay_ms': 1500.0}, {'hand_delay_ms': 1500.0}
        raw = self.verdict('UNKNOWN', 0.0, hand_delay_ms=1500.0, hand_on=[1.0, 0.0])
        for stored in (raw, self.own(), self.own(under_delay_ms=-2000.0)):          # (the last: from another link)
            self.assertEqual([left(stored, a) for a in (fixable, steps, fits)], [reckoned, reckoned, hand])
        # set on the corrected text: it is a nudge on it, and stays there
        for stored in (dict(fixable, hand_delay_ms=1500.0, hand_on=[1.0, 2000.0]),
                       dict(self.own(), base_offset_ms=2000.0, offset_ms=3500.0)):
            self.assertEqual([left(stored, a) for a in (fixable, steps, fits)], [hand, reckoned, reckoned])
        self.assertEqual([left(dict(steps, hand_delay_ms=1500.0, hand_on=[]), a) for a in (fixable, steps, fits)],
                         [reckoned, hand, reckoned])
        # an earlier step of the viewer's fix, a fix without its base, no word of what was on: not known
        for stored in (dict(self.own(), human_delay_ms=300.0, made_at_ms=[300.0, 1500.0]),
                       {k: v for k, v in self.own().items() if k != 'base_offset_ms'}, dict(fits, hand_delay_ms=1500.0)):
            self.assertEqual(left(stored, fits), reckoned)
        # ... and with what it was written for
        both = dict(fits, under_delay_ms=-2000.0, hand_delay_ms=1500.0, hand_on=[1.0, 2000.0])
        self.assertEqual(left(both, fits), {'under_delay_ms': -2000.0, 'hand_delay_ms': 1500.0})
        self.assertEqual(left(both, fixable), reckoned)

    def test_every_other_stored_answer_is_worked_out_again(self):
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        self.kodi_delay('0.000 s')
        self.store(**{key: dict(self.verdict(offset=1500.0), v=30)})
        with patch.object(self.sub, '_enqueue_deep', return_value=True), patch.object(self.sub, '_mark_pending', return_value=True):
            self.assertEqual(self.first(self.pick()[0]), 30.0)

    def test_a_subtitle_corrected_in_several_acts_too(self):
        # One number cannot describe a delay on top of it: nothing is learned.  It is still known whose delay it is.
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        steps = [{'cand_from_ms': None, 'cand_to_ms': 150000, 'offset_ms': 500.0},
                 {'cand_from_ms': 150000, 'cand_to_ms': None, 'offset_ms': 1500.0}]
        self.store(**{key: self.verdict(offset=500.0, mode='piecewise', segments=steps)})
        self.kodi_delay('0.000 s')
        with patch.object(self.sub, 'enabled', return_value=True), \
                patch.object(self.sub, 'playing_release', return_value=PLAYING), \
                patch.object(self.sub, '_known_cut_signature', return_value=CUT), \
                patch.object(self.sub, '_write_fixed', return_value='fixed.srt'):
            self.sub.process({}, str(self.subtitle), '', selection=self._selection_snapshot())
        record = self.sub.current_delivery_record()
        self.assertEqual((record['mode'], record['key']), ('piecewise', key))
        self.assertIsNone(self.sub.finalize_delay_session(record, -1.2, 3000, 2000))
        session = self.sub.DelaySession(record)
        for delay in [0.0] + [-1.2] * 200:
            session.sample(delay, True)
        self.assertIsNone(session.report())
        self.assertEqual(self.notes(self.kept[key]), {'hand_delay_ms': -1200.0})

    def test_coming_back_to_a_subtitle_that_fits(self):
        # The automatic one fits.  The viewer tries another, which is off, moves it by hand, and comes back.
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        for status, offset in (('CONFIRMED', 0.0), ('FIXABLE', 2000.0)):
            self.store(**{key: self.verdict(status, offset)})
            self.kodi_delay('-2.000 s')
            text, record = self.pick()
            self.assertAlmostEqual(self.first(text) + 2.0, 30.0 - offset / 1000.0)
            self.assertAlmostEqual(record, offset + 2000.0)
            self.assertEqual(self.notes(self.kept[key]), {'under_delay_ms': -2000.0})
            # moved by hand on this one: it stays so when it is chosen again
            self.kept[key].update(under_delay_ms=None, hand_delay_ms=-2000.0)
            text, record = self.pick()
            self.assertAlmostEqual(self.first(text), 30.0 - offset / 1000.0)
        # nothing is known of this one: a delay is all there is to go by
        self.store(**{key: self.verdict('UNKNOWN', 0.0)})
        text, record = self.pick()
        self.assertEqual((text, record), (TEXT, 0.0))
        self.assertEqual(self.notes(self.kept[key]), {})

    def pick(self):
        """process() for the subtitle at self.subtitle: (what came on, the recorded offset)."""
        record, written = Mock(), {'text': TEXT}

        def write(path, text):
            written['text'] = text
            return 'fixed.srt'
        with patch.object(self.sub, 'enabled', return_value=True), \
                patch.object(self.sub, 'playing_release', return_value=PLAYING), \
                patch.object(self.sub, '_known_cut_signature', return_value=CUT), \
                patch.object(self.sub, '_record_delivery', record), \
                patch.object(self.sub, '_write_fixed', write):
            self.sub.process({}, str(self.subtitle), '')
        return written['text'], record.call_args.args[4]

    STEPS = [{'cand_from_ms': None, 'cand_to_ms': 150000, 'offset_ms': 500.0},
             {'cand_from_ms': 150000, 'cand_to_ms': None, 'offset_ms': 1500.0}]

    def play(self, label):
        """The subtitle comes on while Kodi holds ``label``: (when its first line is on screen, the watcher's session)."""
        self.kodi_delay(label)
        written = {'text': TEXT}

        def write(path, text):
            written['text'] = text
            return 'fixed.srt'
        with patch.object(self.sub, 'enabled', return_value=True), \
                patch.object(self.sub, 'playing_release', return_value=PLAYING), \
                patch.object(self.sub, '_known_cut_signature', return_value=CUT), \
                patch.object(self.sub, '_write_fixed', write):
            self.sub.process({}, str(self.subtitle), '', selection=self._selection_snapshot())
        session = self.sub.DelaySession(self.sub.current_delivery_record())
        delay = float(label.split()[0])
        session.sample(delay, True)
        return self.first(written['text']) - delay, session

    def test_two_links_of_one_file(self):
        # Kodi holds a delay of its own for each.  On the first it was set for another subtitle (this one is written for
        # it), on the second there is none, and the viewer nudges this very subtitle: it stays there as it was left.
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        for known, right in ((self.verdict('CONFIRMED', 0.0), 30.0), (self.verdict(offset=2000.0), 28.0), (self.own(), 28.5),
                             (self.verdict(offset=500.0, mode='piecewise', segments=self.STEPS), 29.5)):
            for held, nudge in ((-2.0, 0.7), (1.8, 1.8), (-2.0, -2.0)):
                where = (known['status'], known['mode'], held, nudge)
                self.store(**{key: known})
                self.assertAlmostEqual(self.play('%.3f s' % held)[0], right, 7, where)
                self.assertEqual(self.notes(self.kept[key]), {'under_delay_ms': held * 1000.0}, where)
                shown, session = self.play('0.000 s')
                self.assertAlmostEqual(shown, right, 7, where)
                session.sample(nudge, True)
                self.assertEqual(self.notes(self.kept[key]), {'hand_delay_ms': nudge * 1000.0}, where)
                for _again in range(2):
                    self.assertAlmostEqual(self.play('%.3f s' % nudge)[0], right - nudge, 7, where)
                if held != nudge:
                    self.assertAlmostEqual(self.play('%.3f s' % held)[0], right, 7, where)       # the first link

    def test_a_nudge_on_a_subtitle_that_was_written_for_a_delay(self):
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        for known, right in ((self.verdict('CONFIRMED', 0.0), 30.0), (self.verdict(offset=2000.0), 28.0),
                             (self.verdict(offset=500.0, mode='piecewise', segments=self.STEPS), 29.5)):
            self.store(**{key: known})
            session = self.play('-2.000 s')[1]
            session.sample(-1.3, True)
            self.assertEqual(self.notes(self.kept[key]), {'under_delay_ms': -2000.0, 'hand_delay_ms': -1300.0})
            for _again in range(2):
                self.assertAlmostEqual(self.play('-1.300 s')[0], right - 0.7)
            # the delay is taken back, the plain text is put on, and that one is nudged
            self.store(**{key: known})
            self.play('-2.000 s')
            with patch.object(self.sub.kodi_utils, 'apply_subtitle_file', return_value=True, create=True):
                self.assertEqual([self.sub.release_held_delay(0.0) for _look in range(2)], [False, True])
            record = self.sub.current_delivery_record()
            self.assertEqual((record['under_ms'], record['mode']), (0.0, known['mode']))
            session = self.sub.DelaySession(record)
            session.sample(0.0, True)
            session.sample(-0.8, True)
            self.assertAlmostEqual(self.play('-0.800 s')[0], right + 0.8, 7, known['mode'])

    def test_a_delay_that_is_taken_back(self):
        # As one does after choosing another subtitle.
        for scale, offset in ((1.0, 2000.0), (1.001, 0.0)):
            selection = self._selection_snapshot()
            self.store(mine=self.verdict('CONFIRMED', 0.0, under_delay_ms=-2000.0))
            self.sub._remember_held(selection, -2000.0, 'plain.srt', 'mine')
            record = {'key': 'h|' + CUT, 'playing': PLAYING, 'scale': scale, 'mode': 'global', 'cut_signature': CUT,
                      'offset': offset + 2000.0 * scale, 'info': {'tmdb_id': '1'}}
            with patch.object(self.sub.kodi_utils, 'apply_subtitle_file', return_value=True, create=True) as put, \
                    patch.object(self.sub, 'current_delivery_record', return_value=record), \
                    patch.object(self.sub, '_record_delivery') as noted:
                # (on the way from -2.0 to +0.5 the delay passes zero: only two looks in a row are an answer)
                for delay in (-2.0, 0.0, 0.5, None, 0.0, -0.4, 0.0):
                    self.assertFalse(self.sub.release_held_delay(delay))
                self.assertTrue(self.sub.release_held_delay(0.0))
                self.assertFalse(self.sub.release_held_delay(0.0))          # once
            self.assertEqual(put.call_args.args, ('plain.srt',))
            # what the viewer sets from here on is set on the plain one (seen on the QA Kodi: -0.8 s, set after the
            # -2.0 s was taken back, came back as -2.8 s)
            self.assertEqual(self.notes(self.kept['mine']), {})
            self.assertEqual({k: put.call_args.kwargs['selection'][k] for k in ('token', 'link_hash', 'stream_hash')},
                             {k: selection[k] for k in ('token', 'link_hash', 'stream_hash')})
            self.assertAlmostEqual(noted.call_args.args[4], offset)

    def test_nothing_is_taken_back_from_another_subtitle(self):
        self.sub._remember_held(dict(self._selection_snapshot(), token='before'), -2000.0, 'plain.srt', 'k')
        # (kodi_utils.apply_subtitle_file hands a file over for the selection that is current, and for no other)
        with patch.object(self.sub, '_record_delivery') as noted, \
                patch.object(self.sub.kodi_utils, 'apply_subtitle_file', create=True, side_effect=lambda path, selection,
                             abandon_on_failure: self._selection_matches(**selection)):
            for _look in range(3):
                self.assertFalse(self.sub.release_held_delay(0.0))
        self.assertFalse(noted.called)
        self.assertNotIn(self.sub.HELD_DELIVERY_PROP, self.window_props)
        for moved, plain, there in ((-2000.0, 'plain.srt', True), (0.0, '', False), (-2000.0, 'plain.srt', True), (None, None, False)):
            self.sub._remember_held(self._selection_snapshot(), moved, plain, 'k')
            self.assertEqual(self.sub.HELD_DELIVERY_PROP in self.window_props, there)

    # ---- where it is used ----------------------------------------------------
    def test_a_repeated_play_of_the_same_link(self):
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        written = {}
        for status, offset in (('FIXABLE', 2000.0), ('CONFIRMED', 0.0)):
            self.sub._load_verdicts = Mock(return_value={
                key: self.verdict(status, offset, under_delay_ms=-1500.0)})
            for label, delay in (('0.000 s', 0.0), ('-1.500 s', -1.5)):
                self.kodi_delay(label)
                record, written['text'] = Mock(), None

                def write(path, text):
                    written['text'] = text
                    return 'fixed.srt'
                with patch.object(self.sub, 'enabled', return_value=True), \
                        patch.object(self.sub, 'playing_release', return_value=PLAYING), \
                        patch.object(self.sub, '_known_cut_signature', return_value=CUT), \
                        patch.object(self.sub, '_record_delivery', record), \
                        patch.object(self.sub, '_write_fixed', write):
                    out, _verdict = self.sub.process({}, str(self.subtitle), '')
                shown = written['text'] or TEXT
                self.assertAlmostEqual(self.first(shown) - delay, 30.0 - offset / 1000.0)
                self.assertEqual(out == str(self.subtitle), written['text'] is None)
                self.assertAlmostEqual(record.call_args.args[4], offset - delay * 1000.0)

    def job(self, answer, label, before=None, tracks=True):
        """One background job over a file whose tracks give ``answer``; returns what came on screen."""
        self.subtitle.write_text(TEXT, encoding='utf-8')
        labels = [before if before is not None else label]
        self.kodi_delay(labels[0])
        seen = {'text': None, 'record': None, 'stored': None, 'status': []}

        def probe(info, playing):
            self.kodi_delay(label)                      # (what the viewer did while the check ran)
            return {'cut_signature': CUT, 'cues': [{'start': 0, 'end': 1}] if tracks else [],
                    'track_cues': [{'cues': [], 'track': {}}] if tracks else []}

        def write(path, text):
            seen['text'] = text
            out = self.root / 'written.srt'
            out.write_text(text, encoding='utf-8')
            return str(out)

        def record(info, playing, key, scale, offset, **more):
            seen.update(record=(scale, offset), under=more.get('under_ms') or 0.0)

        job = self._bound_job(key='key', path=str(self.subtitle), playing=PLAYING, info={}, **self.kind)
        with patch.object(self.sub, '_wait_for_delivery_ack', return_value=True), \
                patch.object(self.sub, '_job_stream_is_current', return_value=True), \
                patch.object(self.sub, '_job_matches_current', return_value=True), \
                patch.object(self.sub, '_current_stream_transport', return_value=self.url), \
                patch.object(self.sub, '_probe_reference_bundle', probe), \
                patch.object(self.sub, '_verify_file_bundle', return_value=(answer, 'FILE TRACK', 9)), \
                patch.object(self.sub, '_store_verdict', lambda key, verdict: seen.update(stored=verdict)), \
                patch.object(self.sub, '_write_fixed', write), \
                patch.object(self.sub, '_swap_if_current', return_value=True) as swap, \
                patch.object(self.sub, '_record_delivery', record), \
                patch.object(self.sub, '_publish_selection_status',
                             lambda state, source, selection=None: seen['status'].append(state) or True):
            self.sub.run_deep_job(job)
        seen['swapped'] = swap.called
        return seen

    def test_the_background_check(self):
        for self.kind in ({}, {'file_only': True}):
            for status, offset in (('FIXABLE', 2000.0), ('CONFIRMED', 0.0)):
                right = 30.0 - offset / 1000.0
                got = self.job(self.verdict(status, offset), '1.500 s')
                self.assertTrue(got['swapped'])
                self.assertAlmostEqual(self.first(got['text']) - 1.5, right)
                self.assertEqual((got['record'], got['under']), ((1.0, offset - 1500.0), 1500.0))
                self.assertEqual((got['stored']['offset_ms'], got['stored']['under_delay_ms']), (offset, 1500.0))
                if not self.kind:
                    self.assertEqual(got['status'][-1], 'fixed' if status == 'FIXABLE' else 'confirmed')
                # no delay: as always
                got = self.job(self.verdict(status, offset), '0.000 s')
                self.assertEqual(got['swapped'], status == 'FIXABLE')
                self.assertNotIn('under_delay_ms', got['stored'])
                self.assertEqual((got['record'], got['under']), ((1.0, offset), 0.0))
            for label, delay in (('1.500 s', 1.5), ('0.000 s', 0.0)):          # corrected in several acts
                got = self.job(self.verdict(offset=500.0, mode='piecewise', segments=self.STEPS), label)
                self.assertAlmostEqual(self.first(got['text']) - delay, 29.5)
                self.assertEqual((got['record'], got['under']), ((1.0, 0.0), delay * 1000.0))

    def test_a_delay_set_during_the_check(self):
        for self.kind in ({}, {'file_only': True}):
            got = self.job(self.verdict('FIXABLE', 2000.0), '1.900 s', before='0.000 s')
            self.assertAlmostEqual(self.first(got['text']) - 1.9, 28.0)          # not 1.9 s twice
            got = self.job(self.verdict('CONFIRMED', 0.0), '1.900 s', before='0.000 s')
            self.assertFalse(got['swapped'])

    def test_a_row_trusted_by_its_name_that_only_a_person_can_judge(self):
        # The file carries nothing to compare with: the viewer's own fix, or other viewers', is all there is.
        self.kind = {'file_only': True}
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        shared = self.verdict(offset=1500.0, human_votes=2)
        for stored, viewers in (({key: self.own()}, None), ({key: dict(self.own(), v=30)}, None), ({}, shared)):
            for label, delay in (('0.000 s', 0.0), ('-2.000 s', -2.0)):
                self.store(**stored)
                with patch.object(self.sub, '_community_verdict', return_value=viewers):
                    got = self.job(None, label, tracks=False)
                self.assertAlmostEqual(self.first(got['text']) - delay, 28.5)
                self.assertEqual(got['record'], (1.0, 1500.0 - delay * 1000.0))
                if viewers:                         # kept here: a nudge on it finds its place
                    self.assertEqual((got['stored']['offset_ms'], got['stored']['community']), (1500.0, True))
        # what the sound proved
        found = (self.verdict(offset=1500.0), 'text')
        with patch.object(self.sub, '_bundle_envelope', return_value=object()), \
                patch.object(self.sub.sync_align, 'envelope_check', return_value={'status': 'conflict'}), \
                patch.object(self.sub, '_envelope_diag', return_value='sound'), \
                patch.object(self.sub, '_envelope_hypothesis_search', return_value=found):
            got = self.job(None, '-2.000 s', tracks=False)
        self.assertAlmostEqual(self.first(got['text']) + 2.0, 28.5)
        self.assertEqual(got['stored']['under_delay_ms'], -2000.0)

    def test_the_viewers_own_fix_needs_no_check(self):
        # (its cut is known only after the background check has looked at the file; 30: the check of 0.3.128)
        self.kind = {}
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        for version in (30, self.sub._VERDICT_VERSION):
            self.store(**{key: dict(self.own(), v=version)})
            got = self.job(self.verdict('CONFIRMED', 0.0), '0.000 s')
            self.assertEqual((self.first(got['text']), got['record']), (28.5, (1.0, 1500.0)), version)

    def test_a_hand_outlives_the_version_of_the_check(self):
        self.kind = {}
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        hand = {'hand_delay_ms': -1200.0, 'hand_on': [1.0, 0.0]}
        self.store(**{key: dict(self.verdict('CONFIRMED', 0.0, **hand), v=self.sub._VERDICT_VERSION - 1)})
        got = self.job(self.verdict('CONFIRMED', 0.0), '-1.200 s')
        self.assertFalse(got['swapped'])
        self.assertEqual(self.notes(got['stored']), {'hand_delay_ms': -1200.0})

    def test_a_delay_set_between_the_delivery_and_the_check(self):
        # The check begins seconds later: what was there when the subtitle came on is in the delivery record.
        for self.kind in ({}, {'file_only': True}):
            for before, swapped in ((0.0, False), (1900.0, True)):
                record = {'delay_ms': before, 'selection_token': self._selection_snapshot()['token']}
                with patch.object(self.sub, 'current_delivery_record', return_value=record):
                    got = self.job(self.verdict('CONFIRMED', 0.0), '1.900 s')
                self.assertEqual(got['swapped'], swapped, before)

    def test_a_row_the_check_put_on_instead(self):
        # The one the viewer had could not be put right, and another one that fits is put on: -2.0 s was set for the first.
        link = urllib.parse.quote(json.dumps({'type': 'engine', 'source': 'opensubtitles', 'language': 'Hebrew',
                                              'filename': 'B', 'download_data': {'id': 1}}))
        self.subtitle.write_text(TEXT, encoding='utf-8')
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        ku, row = self.sub.kodi_utils, types.ModuleType('resources.lib.translate')
        row.resolve = Mock(return_value=str(self.subtitle))
        for status, offset in (('FIXABLE', 2000.0), ('CONFIRMED', 0.0)):
            hand = {'hand_delay_ms': -2000.0, 'hand_on': [1.0, offset]}
            for label, known, on_screen in (('0.000 s', {}, 0.0), ('-2.000 s', {}, 0.0), ('-2.000 s', hand, 2.0),
                                            ('0.000 s', self.own(), 0.0), ('-2.000 s', self.own(), 0.0)):
                self.kodi_delay(label)
                self.store(**{key: known if known.get('own_fix') else self.verdict(status, offset, **known)})
                job = self._bound_job(key='first', playing=PLAYING, fallback_links=[link], info={})
                with patch.dict(sys.modules, {'resources.lib.translate': row}), \
                        patch.object(sys.modules['resources.lib'], 'translate', row, create=True), \
                        patch.object(self.sub, '_job_matches_current', return_value=True), \
                        patch.object(self.sub, '_job_stream_is_current', return_value=True), \
                        patch.object(self.sub, '_selection_matches', return_value=True), \
                        patch.object(self.sub, '_cached_reference_bundle', return_value={'cues': [1], 'cut_signature': CUT}), \
                        patch.object(self.sub, '_tournament_candidate_text', return_value=(TEXT, self.sub._decode_link(link))), \
                        patch.object(self.sub, '_verify_file_bundle', return_value=(self.verdict(status, offset), 'TRACK', 9)), \
                        patch.object(self.sub, '_record_delivery') as record, \
                        patch.object(self.sub, '_remember_held') as held, \
                        patch.multiple(ku, create=True, get_current_subtitle=Mock(return_value='a'), set_current_subtitle=Mock(),
                                       current_subtitle_selection=Mock(return_value=self._selection_snapshot()),
                                       apply_subtitle_file=Mock(return_value=True), notify=Mock()):
                    self.assertTrue(self.sub._apply_verified_human_fallback(job))
                    written = Path(ku.apply_subtitle_file.call_args.args[0]).read_text(encoding='utf-8')
                delay = float(label.split()[0])
                self.assertAlmostEqual(self.first(written) - delay, 30.0 - offset / 1000.0 + on_screen)
                self.assertAlmostEqual(record.call_args.args[4], offset - (0.0 if known == hand else delay * 1000.0))
                moved = held.call_args.args[1] or 0.0
                self.assertEqual(moved, 0.0 if known == hand else delay * 1000.0)
                self.assertEqual(record.call_args.kwargs['under_ms'] or 0.0, moved)
                if moved:
                    self.assertEqual(self.first(Path(held.call_args.args[2]).read_text(encoding='utf-8')), 30.0 - offset / 1000.0)
                if known.get('own_fix'):
                    self.assertEqual(self.kept[key], known)

    def test_ranking_the_rows_forgets_nothing(self):
        # Before the automatic pick every row that is ready is judged by the file, and the answers are stored.
        row = {'type': 'engine', 'source': 'opensubtitles', 'language': 'Hebrew', 'filename': 'B'}
        key = self.sub._cache_key(TEXT, PLAYING, CUT)
        fits, hand = self.verdict('CONFIRMED', 0.0), {'hand_delay_ms': -700.0, 'hand_on': [1.0, 0.0]}
        self.store(**{key: dict(fits, **hand)})
        with patch.object(self.sub, 'playing_release', return_value=PLAYING), \
                patch.object(self.sub, '_cached_reference_bundle', return_value={'cues': [1], 'cut_signature': CUT}), \
                patch.object(self.sub, '_ready_candidate_text', return_value=(TEXT, row)), \
                patch.object(self.sub, '_verify_file_bundle', return_value=(fits, 'TRACK', 9)):
            self.sub.rank_ready_candidates({}, [dict(row), dict(row, filename='C')])
            self.assertEqual(self.notes(self.kept[key]), {'hand_delay_ms': -700.0})
            # the viewer's own fix is not written over, and it is what the list goes by (30: made with 0.3.128)
            for version in (30, self.sub._VERDICT_VERSION):
                own = dict(self.own(), v=version)
                self.store(**{key: own})
                rows = [dict(row), dict(row, filename='C')]
                self.sub.rank_ready_candidates({}, rows)
                self.assertEqual(self.kept[key], own)
                rows = self.sub.rank_ready_candidates({}, rows, cached_only=True)
                self.assertEqual({r['_subsync_state'] for r in rows}, {'fixable'}, version)

    def test_what_is_shared_with_other_viewers_knows_no_delay(self):
        pool = Mock()
        self.kind = {}
        with patch.dict(sys.modules, {'resources.lib.pool': pool}):
            sys.modules['resources.lib'].pool = pool
            self.job(self.verdict('FIXABLE', 2000.0), '1.500 s')
        self.assertEqual(pool.report_sync.call_args.args[3:5], (1.0, 2000.0))


del Base          # (its own tests run in their own file)

if __name__ == '__main__':
    unittest.main()
