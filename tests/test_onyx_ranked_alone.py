"""Standalone ranked widgets use the same POV queries as the build, once, in display order."""
import importlib.util
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
spec = importlib.util.spec_from_file_location('ranked_onyx', SKIN / 'scripts/povil_ranked.py')
R = importlib.util.module_from_spec(spec)
# Loading the widget during test discovery must leave the skin package clean.
with patch.object(sys, 'dont_write_bytecode', True):
    spec.loader.exec_module(R)


def entry(n):
    return {'file': R.POV + 'mode=play_media&tmdb_id=%d' % n, 'filetype': 'file', 'label': str(n)}


MORE = {'file': R.POV + 'mode=build_movie_list&new_page=2', 'filetype': 'directory', 'label': 'More'}


class RankedRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        includes = ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml')
        cls.routes = {v.get('name'): list(v) for v in includes.findall('variable')}

    def test_skin_keeps_its_primary_extension_and_owns_only_three_rows(self):
        manifest = ET.parse(SKIN / 'addon.xml')
        self.assertEqual(manifest.find('extension').get('point'), 'xbmc.gui.skin')
        source = manifest.find('extension[@point="xbmc.python.pluginsource"]')
        self.assertEqual(source.get('library'), 'scripts/povil_ranked.py')
        links = [(key, v) for key, values in self.routes.items() for v in values
                 if (v.text or '').startswith('plugin://skin.povil.onyx/')]
        self.assertEqual(len(links), 6)
        for key, v in links:
            row = dict(R.parse_qsl(R.urlsplit(v.text).query))['row']
            self.assertEqual(key, 'POVIL_Path_%s' % R.ROWS[row])
            self.assertIn('!System.AddonIsEnabled(plugin.program.kodipovilwizard)', v.get('condition'))
            self.assertIn('String.IsEmpty(Window(home).Property(povil.rank.native.%s))' % R.ROWS[row], v.get('condition'))
            self.assertEqual('retry=' in v.text, 'povil.retry.' in v.get('condition'))

    def test_real_pov_paths_match_without_asking_pov_to_reverse_again(self):
        rows = [dict(row='movies'), dict(row='tv')] + [dict(row='hub', provider='337', kind=k) for k in R.HUB]
        for args in rows:
            media, path = R.source(args)
            options = self.routes['POVIL_Path_%d' % R.ROWS[args['row']]]
            originals = [v.text.replace('$INFO[Window(home).Property(povil.hub.id)]', '337')
                         .replace('&povil_t=$INFO[Window(home).Property(povil.rows.t)]', '') for v in options if v.text]
            self.assertIn(path + '&povil_rtl=1', originals)
            self.assertIn('mode=build_%s_list' % media, path)
            self.assertNotIn('povil_rtl', path)

    def test_never_forwards_arbitrary_routes(self):
        for args in [dict(row='custom'), dict(row='hub', kind='all', provider='8&mode=other'),
                     dict(row='hub', kind='play_media', provider='8')]:
            with self.assertRaises((ValueError, KeyError)):
                R.source(args)
        self.assertEqual(R.source(dict(row='tv', mode='other', url='other')), R.source(dict(row='tv')))

    def test_first_ten_not_last_ten_and_no_page_tiles(self):
        for size in (0, 1, 3, 10, 16, 31):
            files = [MORE, {'label': '..'}] + [entry(n) for n in range(1, size + 1)]
            wanted = list(range(min(size, 10), 0, -1))
            self.assertEqual([(int(item['label']), rank) for item, rank in R.ordered(files, True)],
                             [(n, n) for n in wanted])

    def test_already_mirrored_page_is_not_reversed_twice(self):
        files = [dict(entry(i), customproperties={'povil_rtl': '1'}) for i in range(16, 0, -1)]
        self.assertEqual([i for i, _ in R.ordered(files, True)], files[-10:])

    def test_service_keeps_more_and_the_original_links(self):
        files = [entry(i) for i in range(1, 21)] + [MORE]
        self.assertEqual(list(R.ordered(files, False)), [(MORE, None)] + [(entry(i), i) for i in range(20, 0, -1)])

    def test_context_progress_and_identity_follow_the_poster(self):
        gui = MagicMock()
        data = dict(entry(2), customproperties={'contextmenulabel(0)': 'Details', 'povil_rank': '9',
                                               'watchedprogress': '20', 'specialsort': 'bottom'},
                    resume={'position': 12, 'total': 60}, art={'poster': 'two'}, uniqueid={'tmdb': '2'})
        path, item, folder = R.tile(gui, data, 2, 'movie')
        self.assertEqual(path, data['file'])
        self.assertFalse(folder)
        item.setProperties.assert_called_once_with({'contextmenulabel(0)': 'Details', 'watchedprogress': '20'})
        item.setArt.assert_called_once_with({'poster': 'two'})
        item.setProperty.assert_any_call('povil_rtl', '1')
        item.setProperty.assert_any_call('povil_rank', '2')
        tag = item.getVideoInfoTag.return_value
        tag.setResumePoint.assert_called_once_with(12, 60)
        tag.setUniqueIDs.assert_called_once_with({'tmdb': '2'}, 'tmdb')

    def test_one_directory_read_and_native_fallback_on_failure(self):
        for response in ({'result': {'files': [entry(1)]}}, {'error': {'code': -32602}}):
            kodi, gui, plugin = MagicMock(), MagicMock(), MagicMock()
            kodi.executeJSONRPC.return_value = json.dumps(response)
            with patch.dict(sys.modules, {'xbmc': kodi, 'xbmcgui': gui, 'xbmcplugin': plugin}), \
                    patch.object(sys, 'argv', ['plugin://skin.povil.onyx/', '9', '?row=movies']):
                R.main()
            kodi.executeJSONRPC.assert_called_once()
            self.assertEqual(json.loads(kodi.executeJSONRPC.call_args[0][0])['method'], 'Files.GetDirectory')
            plugin.endOfDirectory.assert_called_once_with(9, cacheToDisc=False)
            if 'error' in response:
                gui.Window.return_value.setProperty.assert_called_once_with('povil.rank.native.5011', '1')
                plugin.addDirectoryItems.assert_not_called()
            else:
                plugin.addDirectoryItems.assert_called_once()
                gui.Window.assert_not_called()
