"""SubSync and the cues a release has BEFORE the playing file begins.

Field log (28 Nov 2026, Strike Back S02E02, 'Strike.Back.S02E02.Project.Dawn.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-EPSiLON'):
every HDTV Hebrew file opens with 12 "Previously on..." cues (0-34 s) the Blu-ray does not have. Against the file's own
track they were FIXABLE at +33,733 ms (vote 100%, overlap 98%), but applying the map refused the whole subtitle
("retime would create invalid/negative cue"), so a hand-picked HDTV file stayed 34 s late. The ITSat file of the
episode is that HDTV file re-timed by hand for a 4% faster Blu-ray, its recap left at NEGATIVE times
("-00:00:32,845 --> -00:00:31,536"): the strict preflight refused it at block 1 and it could not be checked at all.

A small LEADING run that lies before the playing file begins is now left out; anything else stays as strict as before.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'service.subtitles.kodipovilai' / 'resources' / 'lib'))
import sync_align as sa  # noqa: E402


def stamp(ms):
    neg = ms < 0
    return ('-' if neg else '') + sa._ms_to_stamp(abs(ms))


def srt(cues, eol='\n'):
    return (eol + eol).join('%d%s%s --> %s%s%s' % (i + 1, eol, stamp(s), stamp(e), eol, t)
                            for i, (s, e, t) in enumerate(cues)) + eol


def hdtv(n=300, recap=12):
    """A broadcast file: `recap` cues in its first 34 s, then the episode from 55.8 s on."""
    out = [(200 + i * 2800, 200 + i * 2800 + 2000, 'ראינו בפרק הקודם %d' % i) for i in range(recap)]
    t = 55770
    for i in range(n - recap):
        out.append((t, t + 1800 + (i % 5) * 300, 'שורה %d של הפרק' % i))
        t += 2400 + (i * 37) % 2600
    return out


FIELD = {'status': sa.STATUS_FIXABLE, 'scale': 1.0, 'offset_ms': 33733.0, 'mode': 'global', 'diag': 'field map'}


class LeadingNegativeRun(unittest.TestCase):
    def test_a_leading_negative_run_is_left_out(self):
        cues = [(s - 33733, e - 33733, t) for s, e, t in hdtv()]
        text = srt(cues, '\r\n')
        self.assertTrue(text.startswith('1\r\n-00:00:33,533 --> -00:00:31,533'))
        rest, dropped = sa._without_pre_zero_lead(text)
        self.assertEqual(dropped, 12)
        self.assertTrue(rest.startswith('13\r\n00:00:22,037 --> '), rest[:40])
        self.assertTrue(text.endswith(rest))          # the rest byte for byte
        # with a BOM too
        rest2, dropped2 = sa._without_pre_zero_lead('﻿' + text)
        self.assertEqual((rest2, dropped2), (rest, 12))

    def test_the_candidate_preflight_reads_it_the_reference_stays_strict(self):
        text = srt([(s - 33733, e - 33733, t) for s, e, t in hdtv()])
        cues, err = sa._preflight_srt(text, True)
        self.assertEqual(err, '')
        self.assertEqual(len(cues), 288)
        self.assertEqual(sa._preflight_srt(text)[1], 'unparseable timing block 1')

    def test_untouched_when_it_is_not_a_small_leading_run(self):
        base = hdtv()
        # a negative cue later in the file
        later = [(s - 33733, e - 33733, t) for s, e, t in base[:12]] + base[12:40] + [(-5000, -4000, 'x')] + base[40:]
        text = srt(later)
        self.assertEqual(sa._without_pre_zero_lead(text), (text, 0))
        self.assertTrue(sa._preflight_srt(text, True)[1])
        # a run above 15% of the cues
        big = [(s - 600000, e - 600000, t) for s, e, t in base[:60]] + base[60:]
        text = srt(big)
        self.assertEqual(sa._without_pre_zero_lead(text), (text, 0))
        # a run above 60 cues, though under 15%
        many = [(-700000 + i * 1000, -700000 + i * 1000 + 500, 'r%d' % i) for i in range(61)] + hdtv(n=600, recap=0)
        text = srt(many)
        self.assertEqual(sa._without_pre_zero_lead(text), (text, 0))
        # nothing negative: the same object back
        text = srt(base)
        self.assertIs(sa._without_pre_zero_lead(text)[0], text)
        # nothing but negative cues
        text = srt([(-3000, -2000, 'a'), (-1500, -1000, 'b')])
        self.assertEqual(sa._without_pre_zero_lead(text), (text, 0))

    def test_verify_checks_it_now(self):
        ref = srt([(s - 33733, e - 33733, t) for s, e, t in hdtv() if s >= 33733])
        cand = srt([(s - 33733, e - 33733, t) for s, e, t in hdtv()])
        v = sa.verify(ref, cand)
        self.assertEqual(v['status'], sa.STATUS_CONFIRMED, v.get('diag'))


class MapBeforeZero(unittest.TestCase):
    def test_the_recap_the_map_puts_before_zero_is_left_out(self):
        base = hdtv()
        text = srt(base, '\r\n')
        out = sa.apply_verdict(text, FIELD)
        got = sa._timed_signature(out)
        self.assertEqual(len(got), 288)
        want = [(round(s - 33733), round(e - 33733), t) for s, e, t in base[12:]]
        self.assertEqual(got, want)

    def test_a_cue_across_zero_is_part_of_the_run(self):
        base = hdtv()
        base[11] = (33000, 34400, base[11][2])          # ends after 33.7 s: starts before the file
        got = sa._timed_signature(sa.apply_verdict(srt(base), FIELD))
        self.assertEqual(len(got), 288)
        self.assertEqual(got[0][2], base[12][2])

    def test_both_at_once_the_negative_run_and_a_map(self):
        # the ITSat case: negative recap + a 4% clock: what is kept is the episode on the new clock
        cues = [(round((s - 33733) * 0.959041) - 780, round((e - 33733) * 0.959041) - 780, t) for s, e, t in hdtv()]
        text = srt(cues)
        v = {'status': sa.STATUS_FIXABLE, 'scale': 0.959041, 'offset_ms': -780.0, 'mode': 'global', 'diag': 'x'}
        got = sa._timed_signature(sa.apply_verdict(text, v))
        self.assertEqual(len(got), 288)
        for (s, e, t), (s0, e0, t0) in zip(got, hdtv()[12:]):
            self.assertEqual(t, t0)
            self.assertLessEqual(abs(s - (s0 - 33733)), 2)

    def test_still_refused_above_the_cap(self):
        base = hdtv()
        # a map that puts 20% of the cues before 0
        cut = base[60][0] + 1
        v = dict(FIELD, offset_ms=float(cut))
        with self.assertRaises(ValueError):
            sa.apply_verdict(srt(base), v)
        # the whole subtitle before zero (the tournament test's single cue)
        with self.assertRaises(ValueError):
            sa.apply_verdict('1\n00:00:01,000 --> 00:00:02,000\nHDTV line\n', dict(FIELD, offset_ms=103787.0))

    def test_the_two_runs_share_one_cap(self):
        base = hdtv(n=300, recap=0)
        # 30 cues already negative + 20 more the map puts before 0 = 50 of 300 (16.7%): refused
        cues = [(-90000 + i * 2000, -90000 + i * 2000 + 1000, 'n%d' % i) for i in range(30)] + base
        v = dict(FIELD, offset_ms=float(base[19][0] + 1))
        with self.assertRaises(ValueError):
            sa.apply_verdict(srt(cues), v)
        # 30 + 10 = 40 of 330 (12%): applied
        v = dict(FIELD, offset_ms=float(base[9][0] + 1))
        got = sa._timed_signature(sa.apply_verdict(srt(cues), v))
        self.assertEqual(len(got), 290)
        self.assertEqual(got[0][2], base[10][2])

    def test_at_most_five_minutes_before_zero(self):
        base = hdtv(n=600, recap=0)
        # a wild map that would put the first cues 6 minutes back (5 cues, then the file from 6:10): refused, as before
        sparse = [(1000 + i * 3000, 3000 + i * 3000, 'e%d' % i) for i in range(5)] + [
            (s + 370000, e + 370000, t) for s, e, t in base]
        v = dict(FIELD, offset_ms=365000.0)
        self.assertEqual(sum(1 for s, _e, _t in sparse if s < 365000), 5)
        with self.assertRaises(ValueError):
            sa.apply_verdict(srt(sparse), v)
        # the same 5 cues 4 minutes back are left out
        got = sa._timed_signature(sa.apply_verdict(srt(sparse), dict(FIELD, offset_ms=245000.0)))
        self.assertEqual(len(got), 600)
        self.assertEqual(got[0][2], base[0][2])
        # text already 6 minutes below zero: left untouched (and so refused by the strict check)
        far = [(-360000 + i * 3000, -360000 + i * 3000 + 2000, 'f%d' % i) for i in range(5)] + base
        text = srt(far)
        self.assertEqual(sa._without_pre_zero_lead(text), (text, 0))
        # 4 minutes back is a recap: left out
        near = [(-240000 + i * 3000, -240000 + i * 3000 + 2000, 'f%d' % i) for i in range(5)] + base
        self.assertEqual(sa._without_pre_zero_lead(srt(near))[1], 5)

    def test_an_ordinary_map_is_unchanged(self):
        base = hdtv(recap=0)
        text = srt(base)
        out = sa.apply_verdict(text, dict(FIELD, offset_ms=-1500.0))
        got = sa._timed_signature(out)
        self.assertEqual(len(got), len(base))
        self.assertEqual(got[0], (base[0][0] + 1500, base[0][1] + 1500, base[0][2]))

    def test_retime_without_drop_lead_is_as_before(self):
        text = srt(hdtv())
        with self.assertRaises(ValueError):
            sa.retime(text, 1.0, 33733.0, strict=True)
        loose = sa._timed_signature(sa.retime(text, 1.0, 33733.0))
        # the loose retime keeps a cue that ends after 0 (as before)
        self.assertGreaterEqual(len(loose), 288)


if __name__ == '__main__':
    unittest.main()
