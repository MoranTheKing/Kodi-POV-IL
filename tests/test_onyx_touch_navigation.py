"""One-finger gestures in the Onyx dialogs, without a Kodi session."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skin.povil.onyx' / 'scripts'
home = NS(getProperty=lambda key: '', setProperty=lambda *a: None)
stubs = dict(xbmc=NS(getInfoLabel=lambda k: '', getCondVisibility=lambda k: False,
                     getSkinDir=lambda: 'skin.povil.onyx', executebuiltin=lambda c: None, Monitor=object),
             xbmcgui=NS(WindowXMLDialog=object, Window=lambda n: home, getScreenHeight=lambda: 720),
             xbmcvfs=NS(translatePath=lambda p: p))
with patch.object(sys, 'dont_write_bytecode', True), patch.object(sys, 'path', [str(SCRIPTS)] + sys.path), \
        patch.dict(sys.modules, stubs):
    for f in SCRIPTS.glob('*.py'):
        sys.modules.pop(f.stem, None)
    import studio_core21 as core
    import onyx21 as ui
    import discover21, discover_local22, shelf21, sync32, tonight23, weekly31


def action(n, x=0, y=0):
    return NS(getId=lambda: n, getAmount1=lambda: x, getAmount2=lambda: y)


def dialog(cls, **values):
    w = cls()
    w.valid = lambda: True
    w.paint = w.draw = w.close = w.select = w.choose = Mock()
    w.u = NS(allowed=lambda: True)
    w.lock = threading.RLock()
    vars(w).update(values)
    return w


class Touch(unittest.TestCase):
    def setUp(self):
        m = patch.dict(sys.modules, stubs)
        m.start()
        self.addCleanup(m.stop)

    def stroke(self, w, *ids):
        for key in ids:
            w.onAction(action(key))

    def test_weekly_drag_and_swipe_are_one_step_then_reverse(self):
        w = dialog(weekly31.Weekly, index=4, page=0, items=list(range(10)), button=None)
        for a in (action(501, 120, 560), action(504, 128, 565), action(504, 250, 560),
                  action(504, 310, 560), action(521, 330, 560), action(599, 2000, 0)):
            w.onAction(a)
        self.assertEqual((w.index, w.draw.call_count), (5, 1))
        self.stroke(w, 511)
        self.assertEqual(w.index, 4)
        self.stroke(w, 541, 521)
        self.assertEqual(w.button, 1)
        w.onAction(action(521, 700, 560))
        self.assertEqual((w.index, w.button), (5, None))
        w.onAction(action(521, 500, 100))
        self.assertEqual((w.index, w.button), (5, 1))

    def test_small_or_diagonal_drag_pinch_and_abort_do_not_select(self):
        for event in [action(504, 102, 102), action(504, 270, 272), action(502), action(503), action(505)]:
            w = dialog(weekly31.Weekly, index=1, page=0, items=[1, 2], button=None)
            for a in (action(501, 100, 100), event, action(599, 2000, 2000)):
                w.onAction(a)
            self.assertEqual((w.index, w.button, w.draw.call_count), (1, None, 0))
        for k in [1, 2, 3, 4, 5, 6, 7, 92, 100, 104, 105, 117]:
            self.assertEqual(core.nav_key(w, action(k)), (k, None))

    def test_tonight_and_catalogue_gestures_never_open_an_options_dialog(self):
        for cls in (tonight23.Tonight, discover21.Discover):
            w = dialog(cls, nav='row', items=[1, 2, 3], page=1, idx=0, more=True,
                       compare=False, pending=False, options=Mock(), turn=Mock(), failed=False)
            self.stroke(w, 521, 521, 511, 531)
            self.assertEqual(w.idx, 1)
            w.options.assert_not_called()
            w.turn.assert_not_called()
            self.stroke(w, 541, 531)
            self.assertEqual(w.nav, 'row')
            self.stroke(w, 1, 2)
            self.assertEqual(w.idx, 1)
        w = dialog(tonight23.Tonight, nav='row', compare=True, idx=0, items=[1, 2, 3])
        self.stroke(w, 521, 521, 511)
        self.assertEqual(w.idx, 1)

    def test_show_people_and_works_and_recommendations(self):
        w = dialog(ui.Credits, focus='actors', i=0, j=0, people=['A', 'B'], works=[1, 2])
        w.onAction(action(521, 710, 240))
        w.onAction(action(521, 650, 510))
        self.assertEqual((w.i, w.j, w.focus), (1, 1, 'works'))
        d = dialog(ui.Desk, gate=False, focus=0, slot=0, items=[1, 2], winner=None, opts=[1, 2])
        self.stroke(d, 521)
        self.assertEqual(d.slot, 1)
        d.onAction(action(521, 300, 130))
        self.assertEqual(d.focus, 2)

    def test_vertical_lists_never_arm_erase_or_remove_an_item(self):
        r = dialog(ui.Recap, erase=False, pos=0, entries=[1, 2, 3])
        self.stroke(r, 521)
        self.assertEqual((r.pos, r.erase), (1, False))
        self.stroke(r, 1)
        self.assertTrue(r.erase)
        q = dialog(ui.Program, focus=-1, sel=0, pool=[1, 2, 3], items=[1, 2, 3])
        self.stroke(q, 521, 521, 511)
        self.assertEqual((q.sel, q.pool), (1, [1, 2, 3]))
        v = dialog(ui.Transcript, index=0, choices=[1, 2, 3, 4])
        b = dialog(ui.TimeBoard, index=0)
        for w in (v, b):
            self.stroke(w, 521, 521, 511)
            self.assertEqual(w.index, 1)

    def test_continue_actions_and_entries_are_separate(self):
        w = dialog(shelf21.Shelf, btn=0, pos=0, items=[1, 2], toggle=Mock())
        w.onAction(action(521, 260, 340))
        self.assertEqual((w.pos, w.btn), (1, 0))
        w.onAction(action(521, 680, 610))
        self.assertEqual((w.pos, w.btn), (1, 1))
        w.toggle.assert_not_called()

    def test_timeline_moves_forward_but_does_not_commit_or_start_playback(self):
        j = dialog(discover_local22.Jump, step=1, target=80, total=300, choice=None)
        self.stroke(j, 521)
        self.assertEqual((j.target, j.choice), (90, None))
        self.stroke(j, 511)
        self.assertEqual(j.target, 80)
        a = dialog(sync32.Align, closed=False, busy=False, phase='browse', lines=[(10, 'x')],
                   index=0, offer=None, finish=Mock(), commit=Mock(), adjust=Mock(return_value=True))
        self.stroke(a, 521)
        self.assertEqual(a.index, 1)
        a.phase = 'check'
        a.applied = 2
        self.stroke(a, 521, 541, 531)
        a.adjust.assert_called_once_with(3)
        a.commit.assert_not_called()
        a.finish.assert_not_called()
