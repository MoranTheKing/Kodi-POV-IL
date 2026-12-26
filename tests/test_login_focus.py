"""The first press of OK on "who is watching" opens the profile: Kodi opens that window at its own start with nothing focused."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

WIZARD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard'


class Focus(unittest.TestCase):
    def opens(self, focused):
        done, props = [], {}
        window = types.SimpleNamespace(getProperty=lambda k: props.get(k, ''), setProperty=props.__setitem__)
        monitor = types.SimpleNamespace(waitForAbort=lambda s: False, abortRequested=lambda: False)

        def visible(condition):
            if condition == 'Window.IsVisible(loginscreen)':
                return False                        # (the picker closes at once: nothing is read here)
            self.assertEqual(condition, 'Window.IsActive(loginscreen) + String.IsEmpty(System.CurrentControlID)')
            return not focused
        xbmc = types.SimpleNamespace(Monitor=lambda: monitor, getCondVisibility=visible, executebuiltin=done.append)
        gui = types.SimpleNamespace(Window=lambda number: window)
        with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': gui, 'xbmcvfs': types.SimpleNamespace()}):
            spec = importlib.util.spec_from_file_location('login_focus_under_test', WIZARD / 'login_warm.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.main()
        return done

    def test_the_list_of_profiles_is_focused_when_nothing_is(self):
        self.assertEqual(self.opens(focused=False), ['SetFocus(52)'])

    def test_whoever_already_moved_keeps_the_place(self):
        self.assertEqual(self.opens(focused=True), [])


if __name__ == '__main__':
    unittest.main()
