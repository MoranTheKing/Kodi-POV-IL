"""The Onyx home's favourites row (Wizard favourites_row.py): Kodi's favourites, first on the right."""
import importlib.util
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from urllib.parse import parse_qsl

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'

FAVOURITES = '''<favourites>
    <favourite name="[B]POV[/B]" thumb="special://home/pov.png">ActivateWindow(10025,&quot;plugin://plugin.video.pov/&quot;,return)</favourite>
    <favourite name="Umbrella" thumb="">ActivateWindow(10025,&quot;plugin://plugin.video.umbrella/&quot;,return)</favourite>
    <favourite name="Settings">ActivateWindow(Settings)</favourite>
</favourites>
'''


class _Item:
    def __init__(self, label='', offscreen=False):
        self.label, self.art, self.props = label, {}, {}

    def setArt(self, art):
        self.art.update(art)

    def setProperty(self, key, value):
        self.props[key] = value


class FavouritesRowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='povil-fav-'))
        (self.tmp / 'favourites.xml').write_text(FAVOURITES, encoding='utf-8')
        self.calls = []
        self.child = False
        calls = self.calls
        fake = {
            'xbmc': types.SimpleNamespace(executebuiltin=lambda b: calls.append(('builtin', b))),
            'xbmcgui': types.SimpleNamespace(ListItem=_Item),
            'xbmcplugin': types.SimpleNamespace(
                addDirectoryItems=lambda h, items, n=0: calls.append(('items', items)),
                endOfDirectory=lambda h, **k: calls.append(('end',)),
                setResolvedUrl=lambda h, ok, item: calls.append(('resolved', ok))),
            'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: str(self.tmp / 'favourites.xml')),
        }
        self.saved = {k: sys.modules.get(k) for k in fake}
        sys.modules.update(fake)
        spec = importlib.util.spec_from_file_location('qa_favourites_row', WIZARD / 'resources/libs/favourites_row.py')
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod._child = lambda: self.child

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def row(self):
        self.mod.row(1)
        return next(c[1] for c in self.calls if c[0] == 'items')

    def test_the_first_favourite_is_last_in_the_list_so_on_the_right(self):
        items = self.row()
        self.assertEqual([i[1].label for i in items], ['Settings', 'Umbrella', '[B]POV[/B]'])
        self.assertTrue(all(i[1].props['povil_rtl'] == '1' and i[2] is False for i in items))
        self.assertEqual(items[-1][1].art['thumb'], 'special://home/pov.png')
        # The favourite's own address, as Kodi's favourites list writes it: Kodi then offers "remove",
        # "rename" and "move" on the tile and runs its command on a press. As a link to the Wizard the
        # menu offered "add to favourites" (a second, broken copy) and no way to remove the real one
        # (field report with a video, Nov 2026).
        from urllib.parse import unquote
        self.assertTrue(all(i[0].startswith('favourites://') for i in items))
        self.assertEqual(unquote(items[-1][0][len('favourites://'):]), 'ActivateWindow(10025,"plugin://plugin.video.pov/",return)')
        self.assertNotIn('"', items[-1][0])
        self.assertIn('ActivateWindow(10025', items[-1][0], 'Kodi leaves ( ) as they are, and so does this')

    def test_a_row_kept_from_before_still_runs_the_favourites_own_command(self):
        """mode=favourite_run: the address the tiles had until Wizard 0.5.5 (a row may be older than the Wizard)."""
        self.mod.run(5, {'i': '0', 'n': '[B]POV[/B]'})
        self.assertIn(('resolved', False), self.calls)
        self.assertIn(('builtin', 'ActivateWindow(10025,"plugin://plugin.video.pov/",return)'), self.calls)

    def test_a_moved_favourite_is_found_by_its_name(self):
        self.mod.run(-1, {'i': '0', 'n': 'Settings'})
        self.assertEqual(self.calls[-1], ('builtin', 'ActivateWindow(Settings)'))

    def test_a_removed_favourite_refreshes_the_home(self):
        self.mod.run(-1, {'i': '7', 'n': 'Gone'})
        self.assertEqual(self.calls[-1], ('builtin', 'Container.Refresh'))

    def test_nothing_in_a_kids_profile(self):
        self.child = True
        self.mod.row(1)
        self.assertNotIn('items', [c[0] for c in self.calls])
        self.mod.run(-1, {'i': '0', 'n': '[B]POV[/B]'})
        self.assertFalse([c for c in self.calls if c[0] == 'builtin'])

    def test_home_folder_id(self):
        parse = self.mod._target
        base = 'plugin://plugin.video.pov/?'
        self.assertEqual(parse(base + 'tmdb_id=23&mode=build_season_list&povil_from=favorites'), ('23', None))
        self.assertEqual(parse(base + 'season=0&mode=build_episode_list&tmdb_id=23'), ('23', '0'))
        for path in (None, 'https://example.org/?mode=build_season_list&tmdb_id=23',
                     base + 'mode=play_media&season=4&tmdb_id=23', base + 'mode=build_episode_list&tmdb_id=23',
                     base + 'mode=build_season_list&tmdb_id=0', base + 'mode=build_season_list&tmdb_id=23&tmdb_id=44',
                     base + 'mode=build_episode_list&season=-1&tmdb_id=23'):
            self.assertIsNone(parse(path))

    def _home(self):
        import json
        state = []
        labels = {'TVShowTitle': 'סדרה', 'DBType': 'episode', 'UniqueID(tmdb)': '23', 'Season': '4',
                  'Art(poster)': 'https://image.tmdb.org/t/p/w500/cover.jpg'}

        def rpc(req):
            call = json.loads(req)
            self.calls.append(call['method'])
            if call['method'] == 'Favourites.GetFavourites':
                return json.dumps({'result': {'favourites': state}})
            self.assertEqual(call['method'], 'Favourites.AddFavourite')
            state.append(call['params'])
            return json.dumps({'result': 'OK'})

        self.mod.xbmc.executeJSONRPC = rpc
        self.mod.xbmc.getSkinDir = lambda: 'skin.povil.onyx'
        self.mod.xbmc.getInfoLabel = lambda k: labels.get(k.split('.', 1)[1], '')
        self.mod.xbmcgui.Dialog = lambda: types.SimpleNamespace(notification=lambda *a, **k: None)
        self.mod.xbmcgui.Window = lambda w: types.SimpleNamespace(setProperty=lambda k, v: self.calls.append(k))
        return state

    def test_two_distinct_pins_never_toggle(self):
        state = self._home()
        for season in ({'season': '4'}, {}, {}, {'season': '4'}):
            self.mod.add_series(dict(tmdb_id='23', **season))
        self.assertEqual(self.calls.count('Favourites.AddFavourite'), 2)
        self.assertEqual(self.calls.count('povil.fav.t'), 2)
        self.assertEqual([i['title'] for i in state], ['סדרה · עונה 4', 'סדרה'])
        self.assertEqual([self.mod._target(i['windowparameter']) for i in state], [('23', '4'), ('23', None)])
        self.assertTrue(all(i['type'] == 'window' and i['window'] == 'videos' and i['thumbnail'] for i in state))

    def test_home_refuses_stale_or_child_selection_and_failed_reads(self):
        state = self._home()
        for data in (dict(tmdb_id='12'), dict(tmdb_id='23', season='2'), dict(tmdb_id='23', season='4&x=0')):
            self.mod.add_series(data)
        self.child = True
        self.mod.add_series(dict(tmdb_id='23'))
        self.assertEqual(self.calls, [])
        self.child = False
        self.mod.xbmc.executeJSONRPC = lambda r: self.calls.append(r) or '{}'
        self.mod.add_series(dict(tmdb_id='23'))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(state, [])

    def test_reentering_populated_home_preserves_rtl_position(self):
        import xml.etree.ElementTree as ET
        home = ET.parse(ROOT / 'skin.povil.onyx/xml/Home.xml')
        guards = {n.text: n.get('condition') for n in home.findall('onload')}
        for row in range(5061, 5069):
            self.assertEqual(guards['ClearProperty(povil.rtl.%d,home)' % row],
                             '!Integer.IsGreater(Container(%d).NumItems,0)' % row)

    def test_no_file_no_items(self):
        (self.tmp / 'favourites.xml').unlink()
        self.mod.row(1)
        self.assertEqual(self.calls, [('end',)])

    def test_a_tile_carries_kodis_own_address_so_remove_removes(self):
        """Wizard 0.5.46. Kodi 21 finds the favourite "remove" / "rename" / "move" act on by comparing addresses as
        strings (favourites/ContextMenus.cpp), and writes them favourites:// + CURL::Encode(command): -_.!() and
        letters and digits as they are, every other byte %xx in lower case, nothing after (FavouritesURL.cpp). The
        tiles had %3A, %2F (Python's quote): a viewer, Nov 2026, "I press remove and it doesn't remove"; QA Kodi, 36
        of 42 favourites; after it, removed on the screen."""
        items = self.row()
        self.assertEqual(items[-1][0], 'favourites://ActivateWindow(10025%2c%22plugin%3a%2f%2fplugin.video.pov%2f%22%2creturn)')
        self.assertEqual(items[0][0], 'favourites://ActivateWindow(Settings)')
        url = self.mod.kodi_url
        self.assertEqual(url('PlayMedia("plugin://plugin.video.pov/?mode=play_media&mediatype=movie&tmdb_id=157336")'),
                         'favourites://PlayMedia(%22plugin%3a%2f%2fplugin.video.pov%2f%3fmode%3dplay_media%26mediatype%3dmovie'
                         '%26tmdb_id%3d157336%22)')
        self.assertEqual(url('a b~%-_.!()'), 'favourites://a%20b%7e%25-_.!()')
        self.assertEqual(url('\u05d1'), 'favourites://%d7%91', 'every byte of a UTF-8 letter')
        for _url, _item, _folder in items:
            self.assertFalse(_url.endswith('/'), 'nothing after the command: a "/" is only how Kodi shows it')
            self.assertNotRegex(_url, '%[0-9a-f]?[A-F]')


if __name__ == '__main__':
    unittest.main()
