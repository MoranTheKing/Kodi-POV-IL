"""MoranSubs 0.3.123: the current subtitle belongs to the video it was picked on.

Field (11 Dec 2026): a viewer had Dexter: Resurrection translated by AI from the video's own English track, then
played How I Met Your Mother S02E01. Four Ktuvit subtitles were found, yet the automatic subtitle translated
the episode again. The "current subtitle" record (Kodi home-window properties, alive for the whole session)
still named Dexter's row, and the row for "translate the built-in English track" is the same in every video, so
the new list floated it to first place as "» נוכחית" and the automatic subtitle took the first row."""
import ast
import importlib.util
import json
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'

EMB_AI = urllib.parse.quote(json.dumps({'type': 'embedded_ai', 'src_lang': 'en', 'stream_index': 0}))


def row(name, link):
    return {'filename': name, 'language': 'he', 'link': link}


class CurrentSubtitlePerVideo(unittest.TestCase):

    def setUp(self):
        props = self.props = {}
        stream = self.stream = {'url': 'https://media.invalid/dexter.s02e07.mkv?token=one', 'fail': False}

        def playing():
            if stream['fail']:
                raise RuntimeError('Kodi is not playing any file')
            return stream['url']

        xbmc = types.ModuleType('xbmc')
        xbmc.Player = lambda: types.SimpleNamespace(getPlayingFile=playing)
        xbmc.sleep = lambda _ms: None
        xbmc.getInfoLabel = lambda _label: ''
        xbmcgui = types.ModuleType('xbmcgui')
        xbmcgui.Window = lambda _wid: types.SimpleNamespace(
            getProperty=lambda key: props.get(key, ''),
            setProperty=lambda key, value: props.__setitem__(key, value),
            clearProperty=lambda key: props.pop(key, None))
        mods = patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': xbmcgui,
                                        'xbmcaddon': types.ModuleType('xbmcaddon'),
                                        'xbmcvfs': types.ModuleType('xbmcvfs')})
        mods.start()
        self.addCleanup(mods.stop)
        spec = importlib.util.spec_from_file_location('kodi_utils_current_per_video', LIB / 'kodi_utils.py')
        self.ku = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ku)
        self.ku.KODI_AVAILABLE = True
        # translate._mark_current as shipped, run against this kodi_utils
        src = (LIB / 'translate.py').read_text(encoding='utf-8')
        fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == '_mark_current')
        ns = {'kodi_utils': self.ku}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'translate._mark_current', 'exec'), ns)
        self.mark_current = ns['_mark_current']

    def himym_list(self):
        return [row('Ktuvit · 92%  —  How.I.Met.Your.Mother.S02E01.HDTV.XviD-XOR', 'ktuvit-1'),
                row('Ktuvit · 88%  —  How.I.Met.Your.Mother.S02E01.720p.WEB-DL', 'ktuvit-2'),
                row('תרגום מובנה לעברית (AI) · English', EMB_AI)]

    def test_the_previous_videos_ai_pick_does_not_lead_the_next_videos_list(self):
        self.ku.set_current_subtitle(EMB_AI)                       # Dexter: translated from its own English track
        self.stream['url'] = 'https://media.invalid/himym.s02e01.mkv?token=two'
        self.assertFalse(self.ku.current_subtitle_on_this_video())
        listed = self.mark_current(self.himym_list())
        self.assertEqual([r['link'] for r in listed], ['ktuvit-1', 'ktuvit-2', EMB_AI])
        self.assertFalse(any('נוכחית' in r['filename'] for r in listed))

    def test_the_pick_on_this_video_still_leads_its_list(self):
        self.ku.set_current_subtitle(EMB_AI)
        self.assertTrue(self.ku.current_subtitle_on_this_video())
        listed = self.mark_current(self.himym_list())
        self.assertEqual(listed[0]['link'], EMB_AI)
        self.assertTrue(listed[0]['filename'].startswith('» נוכחית · '))

    def test_the_same_row_on_another_video_is_a_new_selection(self):
        self.ku.set_current_subtitle(EMB_AI)
        first = self.ku.get_subtitle_selection_token()
        self.assertTrue(self.ku.set_subtitle_sync_status('confirmed', source='embedded'))
        self.ku.set_current_subtitle(EMB_AI)                       # the same video again: kept
        self.assertEqual(self.ku.get_subtitle_selection_token(), first)
        self.assertEqual(self.ku.get_subtitle_sync_status(EMB_AI).get('state'), 'confirmed')
        self.stream['url'] = 'https://media.invalid/himym.s02e01.mkv?token=two'
        self.ku.set_current_subtitle(EMB_AI)                       # the next video: its own selection
        self.assertNotEqual(self.ku.get_subtitle_selection_token(), first)
        self.assertFalse(self.ku.get_subtitle_sync_status(EMB_AI))
        self.assertTrue(self.ku.current_subtitle_on_this_video())

    def test_nothing_readable_playing_keeps_the_selection(self):
        self.ku.set_current_subtitle(EMB_AI)
        first = self.ku.get_subtitle_selection_token()
        picked_on = self.props[self.ku._CURRENT_SUB_STREAM_PROP]
        self.stream['fail'] = True
        self.ku.set_current_subtitle(EMB_AI)
        self.assertEqual(self.ku.get_subtitle_selection_token(), first)
        self.assertEqual(self.props[self.ku._CURRENT_SUB_STREAM_PROP], picked_on)
        self.assertTrue(self.ku.current_subtitle_on_this_video())
        self.ku.set_current_subtitle('')
        self.assertEqual(self.props.get(self.ku._CURRENT_SUB_STREAM_PROP, ''), '')

    def test_a_pick_made_before_the_update_keeps_the_old_marking(self):
        self.ku.set_current_subtitle(EMB_AI)
        self.props.pop(self.ku._CURRENT_SUB_STREAM_PROP)           # a selection 0.3.122 made in this session
        self.stream['url'] = 'https://media.invalid/himym.s02e01.mkv?token=two'
        self.assertTrue(self.ku.current_subtitle_on_this_video())
        self.assertEqual(self.mark_current(self.himym_list())[0]['link'], EMB_AI)


if __name__ == '__main__':
    unittest.main()
