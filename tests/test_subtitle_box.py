"""The box at the top of the film while a subtitle is looked for and loaded (service.subtitles.kodipovilai, subs_engine/general.py).
Until 0.3.129 the line that counts down was a row of 120 underscores in the words themselves: longer than the box, it ran out
of it on the right and ended in three dots, at every loading, for everybody.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ADDON = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai'


class Control:
    def __init__(self, *place, **more):
        self.place, self.more, self.told = list(place), more, []

    def __getattr__(self, name):
        if not name.startswith(('set', 'get')):
            raise AttributeError(name)
        return lambda *a: self.told.append((name,) + a)


class TheBox(unittest.TestCase):
    def setUp(self):
        self.opened = []
        self.window = types.SimpleNamespace(addControls=lambda c: (self.opened.append(1), self.shown.extend(c)), removeControls=lambda c: [self.shown.remove(x) for x in list(c)])
        self.shown = []
        addon = types.SimpleNamespace(getAddonInfo=lambda k: 'C:/addon' if k == 'path' else k, getSetting=lambda k: '')
        self.playing = [True]
        kodi = {'xbmcgui': types.SimpleNamespace(Window=lambda n: self.window, ControlImage=Control, ControlLabel=Control),
                'xbmc': types.SimpleNamespace(Player=lambda: types.SimpleNamespace(isPlaying=lambda: self.playing[0]),
                                              Monitor=lambda: types.SimpleNamespace(abortRequested=lambda: False)),
                'xbmcaddon': types.SimpleNamespace(Addon=lambda *a: addon),
                'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: p)}
        engine = types.ModuleType('resources.lib.subs_engine')
        engine.log = types.SimpleNamespace(warning=lambda *a: None)
        spec = importlib.util.spec_from_file_location('closing_of_the_box', ADDON / 'resources/lib/closing.py')
        self.closing = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.closing)
        kodi.update({'resources': types.ModuleType('resources'), 'resources.lib': types.ModuleType('resources.lib'), 'resources.lib.subs_engine': engine})
        kodi['resources.lib'].closing = self.closing
        spec = importlib.util.spec_from_file_location('resources.lib.subs_engine.general', ADDON / 'resources/lib/subs_engine/general.py')
        self.general = importlib.util.module_from_spec(spec)
        kodi['resources.lib.subs_engine.general'] = engine.general = self.general
        for change in (mock.patch.dict(sys.modules, kodi), mock.patch('os.makedirs'), mock.patch.object(sys, 'dont_write_bytecode', True)):
            change.start()
            self.addCleanup(change.stop)
        spec.loader.exec_module(self.general)

    def box(self):
        box = self.general.OverlayText()
        box.open()
        return box

    def test_everything_stands_inside_the_card(self):
        box = self.general.OverlayText
        (cx, cy, cw, ch), (ix, iy, iw, ih), (wx, wy, ww, wh), (lx, ly, lw, lh) = box.CARD, box.ICON, box.WORDS, box.LINE
        self.assertEqual(960, cx + cw / 2, 'in the middle of the screen')
        for x, y, w, h in (box.ICON, box.WORDS, box.LINE):
            self.assertTrue(cx < x and x + w < cx + cw and cy < y and y + h < cy + ch, (x, y, w, h))
        self.assertLess(wx + ww, ix, 'the words end before the picture')
        self.assertLessEqual(max(iy + ih, wy + wh), ly, 'and the line is under both')
        self.assertEqual((wx, ix + iw), (lx, lx + lw), 'from the first letter to the end of the picture')

    def test_the_words_are_only_the_words(self):
        box = self.box()
        box.setText('כתובית נטענה\nSome.Name.1080p', 1.0)
        self.assertEqual([('setLabel', 'כתובית נטענה\nSome.Name.1080p')], box._label.told)

    def test_the_line_grows_shorter_and_keeps_its_right_end(self):
        box, (x, y, w, h) = self.box(), self.general.OverlayText.LINE
        ends = []
        for left in (1.0, .75, .5, .01, 0.0, -1.0):
            box._line.told.clear()
            box.setText('a', left)
            told = dict((t[0], t[1:]) for t in box._line.told)
            if told:
                ends.append((told['setWidth'][0], told['setPosition'][0] + told['setWidth'][0], told['setPosition'][1]))
        self.assertEqual([w, int(w * .75), int(w * .5), int(w * .01), 1], [e[0] for e in ends])
        self.assertEqual({(x + w, y)}, {e[1:] for e in ends})

    def test_kodi_is_told_only_what_has_changed(self):
        box = self.box()
        for _ in range(9):
            box.setText('a', 1.0)
        box.setText('a', .5)
        self.assertEqual(1, len(box._label.told))
        self.assertEqual(['setColorDiffuse'] + ['setWidth', 'setPosition'] * 2, [t[0] for t in box._line.told])

    def test_it_counts_two_minutes_and_goes(self):
        self.general.with_dp, self.general.show_msg, widths = False, 'מחפש כתוביות', []
        with mock.patch.object(self.general.time, 'sleep', lambda s: widths.append(self.shown[-1].told[-2][1] if self.shown else None)):
            self.general.show_results(False)
        w = self.general.OverlayText.LINE[2]
        self.assertEqual((w, w // 120), (widths[0], min(widths[:-1])), 'a second is a 120th of it')
        self.assertEqual(sorted(widths[:-1], reverse=True), widths[:-1])
        self.assertAlmostEqual(1200, len(widths), delta=3)
        self.assertEqual([], self.shown, 'nothing is left on the film')

    def test_it_goes_when_it_is_told_to(self):
        self.general.with_dp, self.general.show_msg, turns = False, 'מחפש כתוביות', []

        def sleep(_seconds):
            turns.append(len(self.shown))
            if len(turns) == 5:
                self.general.show_msg = 'END'
        with mock.patch.object(self.general.time, 'sleep', sleep):
            self.general.show_results(False)
        self.assertEqual(4, turns[0])
        self.assertLess(len(turns), 9)
        self.assertEqual([], self.shown)
        self.assertEqual(1, len(self.opened), 'closed is closed: it does not flash once more')

    def test_kodi_closes_or_stops_the_add_on(self):
        # Kodi's screen stands still until our script has ended: taking the box away waits for the screen, hiding it does not
        self.general.with_dp, self.general.show_msg, turns = False, 'מחפש כתוביות', []

        def sleep(_seconds):
            turns.append(len(self.shown))
            if len(turns) == 3:
                self.closing._word.set()
        with mock.patch.object(self.general.time, 'sleep', sleep):
            self.general.show_results(False)
        self.assertEqual([4, 4, 4], turns, 'it does not count on to its two minutes')
        self.assertEqual(4, len(self.shown), 'not taken away')
        for control in self.shown:
            self.assertEqual(('setVisible', False), control.told[-1])
        self.general.show_results(False)
        self.assertEqual(1, len(self.opened), 'and none is opened now')

    def test_the_card_is_a_card(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('no Pillow')
        card = Image.open(ADDON / 'resources/art/card.png')
        self.assertEqual(self.general.OverlayText.CARD[2:], card.size)
        alpha = card.getchannel('A')
        self.assertEqual((0, 255, 255), (alpha.getpixel((0, 0)), alpha.getpixel((720, 75)), alpha.getpixel((720, 0))), 'round corners, and full to its edges')


if __name__ == '__main__':
    unittest.main()
