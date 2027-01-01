"""A helper of old builds that greeted the viewer with an error nobody could find in a log (old_cache.py; a viewer, 1 Jan 2027)."""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
CACHE, OLD = 'script.common.plugin.cache', 'service.subtitles.all_subs_plus'


class OldCache(unittest.TestCase):
    def setUp(self):
        self.settings, self.enabled, self.answers, self.asked = {'autostart': 'true', 'port': '59994'}, {'plugin.video.pov': ['script.module.requests'], CACHE: []}, True, []

        def rpc(text):
            self.asked.append(json.loads(text))
            addons = [{'addonid': ident, 'type': 'x', 'dependencies': [{'addonid': other, 'optional': False} for other in needs]} for ident, needs in self.enabled.items()]
            return json.dumps({'result': {'addons': addons}} if self.answers else {'error': {'code': -32602}})
        xbmc = types.SimpleNamespace(LOGINFO=1, log=mock.Mock(), executeJSONRPC=rpc, getCondVisibility=lambda what: what == 'System.HasAddon(%s)' % CACHE and CACHE in self.enabled)
        addon = lambda ident: types.SimpleNamespace(getSetting=self.settings.get, setSetting=self.settings.__setitem__) if ident == CACHE else self.fail(ident)
        with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcaddon': types.SimpleNamespace(Addon=addon)}):
            spec = importlib.util.spec_from_file_location('old_cache_tested', LIBS / 'old_cache.py')
            self.it = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.it)

    def test_nobody_uses_it(self):
        self.enabled[OLD] = [CACHE]                     # (it names the helper and never asks it for anything)
        self.assertTrue(self.it.rest())
        self.assertEqual(self.settings, {'autostart': 'false', 'port': '59994'})
        self.assertEqual(self.asked[0]['params'], {'enabled': True, 'properties': ['dependencies']})
        self.assertFalse(self.it.rest())                # (once is enough)

    def test_somebody_uses_it_or_it_is_not_there_or_kodi_does_not_say(self):
        self.enabled['plugin.video.mine'] = ['xbmc.python', CACHE]
        self.assertFalse(self.it.rest())
        del self.enabled['plugin.video.mine']
        self.answers = False
        self.assertFalse(self.it.rest())
        del self.enabled[CACHE]
        self.answers, count = True, len(self.asked)
        self.assertFalse(self.it.rest())
        self.assertEqual((self.settings['autostart'], len(self.asked)), ('true', count))

    def test_what_comes_from_an_older_build_is_quiet_from_its_first_start(self):
        with tempfile.TemporaryDirectory() as room:
            new = Path(room)

            def put(name, text=''):
                (new / name).parent.mkdir(parents=True, exist_ok=True)
                (new / name).write_text(text, encoding='utf-8')
            put('userdata/guisettings.xml')
            put('addons/%s/addon.xml' % OLD, '<import addon="%s" version="2.5.5"/>' % CACHE)
            self.assertFalse(self.it.rest_there(room))
            put('addons/%s/addon.xml' % CACHE, '<addon id="%s"/>' % CACHE)
            place = 'addon_data/%s/settings.xml' % CACHE
            put('userdata/' + place, '<settings version="2">\n    <setting id="autostart" default="true">true</setting>\n    <setting id="port">59994</setting>\n</settings>\n')
            put('userdata/profiles/ילדים/guisettings.xml')
            put('userdata/profiles/desktop.ini')            # (a file among the profiles is no profile)
            self.assertTrue(self.it.rest_there(room))
            self.assertTrue(self.it.rest_there(room))
            own, child = (ET.parse(new / data / place).getroot() for data in ('userdata', 'userdata/profiles/ילדים'))
            self.assertEqual([(one.get('id'), one.text) for one in own], [('port', '59994'), ('autostart', 'false')])
            self.assertEqual([(one.get('id'), one.text) for one in child], [('autostart', 'false')])
            put('userdata/' + place, '<settings version="2"></settings>')
            put('addons/plugin.video.mine/addon.xml', '<import addon="%s"/>' % CACHE)
            self.assertFalse(self.it.rest_there(room))
            self.assertEqual((new / 'userdata' / place).read_text(encoding='utf-8'), '<settings version="2"></settings>')
        for folder in ('moving', 'nothing here'):
            self.assertFalse(self.it.rest_there(os.path.join(room, folder)))

    def test_both_are_asked_for(self):
        startup = (ROOT / 'plugin.program.kodipovilwizard' / 'startup.py').read_text(encoding='utf-8')
        self.assertLess(startup.index('_settled_in.append(True)'), startup.index("_start_watch('POVILOldCache', _old_cache)"))      # (the profile is the right one by then)
        talk = (LIBS / 'moving_talk.py').read_text(encoding='utf-8')
        self.assertLess(talk.index('old_cache.rest_there('), talk.index("step='ready', source=where"))


if __name__ == '__main__':
    unittest.main()
