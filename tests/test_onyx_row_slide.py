"""Onyx 1.0.46: the home's rows slide one step at a time -- no overshoot on Down, no wrong way on Up.

A viewer, Dec 2026, with a video of the kids' screen: "can the scrolling not jump like this? it is in every screen". Each row
had its own slide from 0 to its place, on its own condition. Kodi runs a conditional animation backwards when its condition
ends, at the same time as the one that starts, and the two added up: from the second row on, a Down rose past the place
and dropped back (30 frames a second: the third row a fifth of the screen too high), an Up first went the wrong way. Now
each step between two rows has its own slide, while the focus is on the row under it or further down: a Down starts the
steps it passes, an Up runs them back, never one against another; in and out alike (easing inout).
"""
import re
import unittest
from pathlib import Path
from onyx_looks import of_the_look_before

ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / 'skin.povil.onyx/xml/Home.xml').read_text(encoding='utf-8')
GROUP = re.compile(r'<control type="group" description="rows ([^"]+)">\s*<left>0</left><top>\d+</top>\s*<visible>[^<]*</visible>'
                   r'((?:\s*<animation [^>]*>Conditional</animation>)*)')
SLIDE = re.compile(r'<animation effect="slide" end="0,-(\d+)" time="(\d+)" tween="(\w+)" easing="(\w+)" condition="([^"]*)">')


def screens():
    found = {}
    for m in GROUP.finditer(HOME):
        found[m.group(1)] = [(int(y), int(t), tween, easing, cond) for y, t, tween, easing, cond in SLIDE.findall(m.group(2))]
    return found


def focused(cond):
    return set(int(r) for r in re.findall(r'Control\.HasFocus\((\d+)\)', cond))


class RowSlide(unittest.TestCase):
    def test_every_screen_slides_in_and_out_alike(self):
        found = screens()
        self.assertGreaterEqual(len(found), 9)
        for name, slides in found.items():
            for _y, time, tween, easing, _c in slides:
                self.assertEqual((time, tween, easing), (320, 'cubic', 'inout'), name)

    def test_a_down_or_an_up_never_runs_one_slide_against_another(self):
        for name, slides in screens().items():
            rows = sorted(set().union(*(focused(c) for *_r, c in slides))) if slides else []
            if not rows:
                continue
            rows = [rows[0] - 1] + rows          # the first row has no step of its own
            for a, b in zip(rows, rows[1:]):
                on_a = [a in focused(c) for *_r, c in slides]
                on_b = [b in focused(c) for *_r, c in slides]
                starts = sum(1 for x, y in zip(on_a, on_b) if y and not x)
                stops = sum(1 for x, y in zip(on_a, on_b) if x and not y)
                self.assertFalse(starts and stops, '%s: %d -> %d' % (name, a, b))
                self.assertLessEqual(starts, 1, '%s: one step for a Down' % name)

    def test_each_step_holds_while_the_focus_is_on_its_row_or_further_down(self):
        for name, slides in screens().items():
            if not slides:
                continue
            last = max(set().union(*(focused(c) for *_r, c in slides)))
            for k, (_y, _t, _tw, _e, cond) in enumerate(slides):
                rows = sorted(focused(cond))
                self.assertEqual(rows, list(range(rows[0], last + 1)), name)
                self.assertEqual(rows[0], min(focused(slides[0][4])) + k, '%s: the steps in order' % name)


of_the_look_before(globals(),
                   'RowSlide.test_every_screen_slides_in_and_out_alike')


if __name__ == '__main__':
    unittest.main()
