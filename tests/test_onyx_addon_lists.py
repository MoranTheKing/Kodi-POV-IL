"""Wizard 0.5.58 / Onyx 1.0.43: a shortcut, a bar button or a row of one's own from a list INSIDE an add-on.

A viewer, Dec 2026, with a video of another skin's shortcut editor (an add-on -> POV -> My Lists -> Trakt collection ->
TV shows -> "create menu item to here"): "I want to add my series list in POV, and there is no way -- the option to add
the things inside an add-on, not only the add-on itself". custom_rows.addon_list lists a video add-on's folders one
level at a time (JSON-RPC Files.GetDirectory); the first line takes the folder the viewer stands in, Back goes up.
"""
import importlib.util
import json
import pathlib
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
POV = 'plugin://plugin.video.pov/'
LISTS = POV + '?mode=navigator.my_content&name=My%20Lists'
COLLECTION = POV + '?mode=navigator.trakt_collections&name=Collection'
SHOWS = POV + '?mode=build_tvshow_list&action=trakt_collection&name=TV%20Shows'


def load(name):
    spec = importlib.util.spec_from_file_location('povil_%s_lists_under_test' % name, WIZARD / ('resources/libs/%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def folder(label, path):
    return {'label': label, 'file': path, 'filetype': 'directory'}


DIRS = {
    POV: [folder('[B]Favorites[/B]', POV + '?mode=favs'), folder('My Lists', LISTS),
          {'label': 'Play something', 'file': POV + '?mode=play', 'filetype': 'file'}],
    LISTS: [folder('..', POV), folder('[COLOR gold]TRAKT:[/COLOR] Collection', COLLECTION)],
    COLLECTION: [folder('COLLECTION: Movies', POV + '?mode=movies'), folder('COLLECTION: TV Shows', SHOWS)],
    SHOWS: [folder('1923', POV + '?mode=show&id=1'), folder('24', POV + '?mode=show&id=2')],
}


class FakeKodi(object):
    def __init__(self, picks, dirs=DIRS):
        self.picks, self.dirs, self.asked, self.selects, self.oks = list(picks), dirs, [], [], []

    def rpc(self, request):
        req = json.loads(request)
        if req['method'] == 'Addons.GetAddons':
            self.assertParams = req['params']
            return json.dumps({'result': {'addons': [{'addonid': 'plugin.video.umbrella', 'name': 'Umbrella'},
                                                     {'addonid': 'plugin.video.pov', 'name': '[B]POV[/B]'}]}})
        path = req['params']['directory']
        self.asked.append(path)
        if path not in self.dirs:
            return json.dumps({'error': {'code': -32602}})
        return json.dumps({'result': {'files': self.dirs[path]}})

    def select(self, heading, lines, *a, **k):
        self.selects.append((heading, lines))
        return self.picks.pop(0)

    def ok(self, *a):
        self.oks.append(a)


class AddonListTests(unittest.TestCase):
    def setUp(self):
        self.cr = load('custom_rows')

    def test_the_viewer_walks_into_pov_and_takes_the_series_of_his_collection(self):
        # POV (1st by name), My Lists, Collection, TV Shows, then the first line: this folder
        kodi = FakeKodi([0, 2, 1, 2, 0])
        got = self.cr.addon_list(kodi, kodi.rpc)
        self.assertEqual(got, (SHOWS, 'COLLECTION: TV Shows'))
        self.assertEqual(kodi.assertParams['type'], 'xbmc.python.pluginsource', 'add-ons that list folders')
        self.assertEqual(kodi.assertParams['content'], 'video')
        self.assertEqual(kodi.selects[0][1], ['POV', 'Umbrella'], 'by name, without Kodi\'s tags')
        heading, lines = kodi.selects[1]
        self.assertEqual(heading, 'POV')
        self.assertEqual(lines, ['[B]בחירת «POV»[/B]', 'Favorites', 'My Lists'], 'folders only, tags dropped')
        self.assertEqual(kodi.selects[2][1], ['[B]בחירת «My Lists»[/B]', 'TRAKT: Collection'], 'Kodi\'s ".." left out')
        self.assertEqual(kodi.selects[4][0], 'TRAKT: Collection / COLLECTION: TV Shows', 'the last two steps')
        self.assertEqual(kodi.selects[4][1][1:], ['1923', '24'], 'a series is a folder too, but the first line takes the list')

    def test_back_goes_up_a_level_and_back_at_an_add_on_s_top_shows_the_add_ons_again(self):
        kodi = FakeKodi([0, 2, -1, 0])          # into My Lists, Back, then take POV's top
        self.assertEqual(self.cr.addon_list(kodi, kodi.rpc), (POV, 'POV'))
        self.assertEqual(kodi.asked, [POV, LISTS, POV])
        kodi = FakeKodi([0, -1, -1])            # POV, Back -> the add-ons again, Back
        self.assertIsNone(self.cr.addon_list(kodi, kodi.rpc))
        self.assertEqual([heading for heading, _l in kodi.selects], ['מאיזה תוסף?', 'POV', 'מאיזה תוסף?'],
                         'the wrong add-on: back to the list')
        kodi = FakeKodi([-1])
        self.assertIsNone(self.cr.addon_list(kodi, kodi.rpc), 'no add-on picked')

    def test_an_add_on_that_does_not_answer_says_so_and_stays_a_level_up(self):
        dirs = dict(DIRS)
        del dirs[LISTS]
        kodi = FakeKodi([0, 2, 0], dirs)
        self.assertEqual(self.cr.addon_list(kodi, kodi.rpc), (POV, 'POV'))
        self.assertEqual(len(kodi.oks), 1)
        self.assertIn('לא ענה', kodi.oks[0][1])

    def test_no_video_add_ons(self):
        kodi = FakeKodi([])
        kodi.rpc = lambda request: json.dumps({'result': {'addons': []}})
        self.assertIsNone(self.cr.addon_list(kodi, kodi.rpc))
        self.assertEqual(len(kodi.oks), 1)

    def test_a_row_s_source_offers_it_and_names_the_row_after_the_list(self):
        kodi = FakeKodi([len(self.cr.LIBRARY) + 1, 0, 2, 0])  # the add-on line (after the folder), POV, My Lists
        self.assertEqual(self.cr.pick_source(kodi, rpc=kodi.rpc), LISTS)
        self.assertEqual(kodi.selects[0][1][len(self.cr.LIBRARY) + 1], self.cr.ADDON_LIST, 'the folder keeps its place')
        self.assertEqual(self.cr.LAST_PICK['name'], 'My Lists')
        kodi = FakeKodi([0])
        self.assertEqual(self.cr.pick_source(kodi, rpc=kodi.rpc), self.cr.LIBRARY[0][0])
        self.assertEqual(self.cr.LAST_PICK['name'], '', 'a library row keeps the name it had')
        kodi = FakeKodi([-1])
        self.cr.pick_source(kodi, favourites=False, addon_lists=False, rpc=kodi.rpc)
        self.assertNotIn(self.cr.ADDON_LIST, kodi.selects[0][1])

    def test_the_row_is_named_after_the_list_it_took(self):
        strings, done = {}, []

        def run(cmd):
            done.append(cmd)

        kodi = FakeKodi([0, len(self.cr.LIBRARY) + 1])      # "pick a source", the add-on line
        defaults = []
        kodi.input = lambda heading, default='', *a, **k: defaults.append(default) or default
        strings['Skin.String(POVILRow_tv_1_name)'] = 'שם ישן'
        with mock.patch.object(self.cr, 'addon_list', return_value=(LISTS, 'My Lists')):
            self.cr.row(kodi, 'tv', 1, lambda label: strings.get(label, ''), run)
        self.assertEqual(defaults, ['My Lists'], 'the list\'s name, not the row\'s old one')
        self.assertIn('Skin.SetString(POVILRow_tv_1_name,My Lists)', done)
        self.assertIn('Skin.SetString(POVILRow_tv_1_path,%s)' % LISTS, done)


class ButtonTests(unittest.TestCase):
    def setUp(self):
        self.cr = load('custom_rows')
        self.me = load('menu_editor')
        libs = types.SimpleNamespace(custom_rows=self.cr)
        self.modules = mock.patch.dict(sys.modules, {'resources': types.SimpleNamespace(libs=libs), 'resources.libs': libs})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_the_same_words_in_both_editors(self):
        self.assertEqual(self.me.ADDON_LIST, self.cr.ADDON_LIST)

    def test_a_shortcut_from_a_list_inside_pov_right_after_the_add_on_itself(self):
        kodi = FakeKodi([3, 0, 2, 0])
        target = self.me.pick_target(kodi, kodi.rpc, 'מה הקיצור יפתח?')
        self.assertEqual(target, {'path': LISTS, 'name': 'My Lists'})
        kinds = kodi.selects[0][1]
        self.assertEqual(kinds[2:4], ['הפעלת תוסף או תוכנה', self.me.ADDON_LIST])

    def test_the_other_kinds_keep_what_they_did(self):
        kodi = FakeKodi([5, 0])                 # live TV and radio -> the TV channels
        self.assertEqual(self.me.pick_target(kodi, kodi.rpc)['cmd'], 'ActivateWindow(TVChannels)')
        kodi = FakeKodi([4, 0])                 # music -> Kodi's music library
        self.assertEqual(self.me.pick_target(kodi, kodi.rpc)['cmd'], 'ActivateWindow(Music,musicdb://,return)')
        kodi = FakeKodi([0, -1])                # the video library line: no add-on list a second time
        self.me.pick_target(kodi, kodi.rpc)
        self.assertNotIn(self.me.ADDON_LIST, kodi.selects[1][1])
        kodi = FakeKodi([2, 0])                 # the add-on itself, as before
        self.assertEqual(self.me.pick_target(kodi, lambda r: json.dumps({'result': {'addons': [
            {'addonid': 'plugin.video.pov', 'name': 'POV'}]}}))['cmd'], 'RunAddon(plugin.video.pov)')


if __name__ == '__main__':
    unittest.main()
