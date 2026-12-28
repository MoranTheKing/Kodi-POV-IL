"""What Idan Plus does by itself at every start of Kodi and after every change of person (its service asks for mode 7).

28 Dec 2026, Kodi 22: a log-off a few seconds after somebody was chosen, and Kodi stood still for good. The threads of the stopped Kodi: Idan Plus
in executebuiltin("Extract(...)", True), which waits for the main thread with the lock of all of Kodi's Python in its hand -- and the main thread
waiting for that lock to stop the services. It also wrote its channels' guide anew at every start, 4,200 programmes, although nothing had changed."""
import importlib.util
import io
import json
import os
import re
import runpy
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

LIBS = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs'

# Idan Plus 4.0.6: resources/lib/common.py and resources/main.py, the lines the hooks stand by
COMMON = '''import sys, os, io, random, re, json, urllib, shutil, time
def GetUpdatedList(listFile, listUrl, headers={}, deltaInSec=86400, isZip=False, sort=False, decode_text=None):
	if isFileOld(listFile, deltaInSec=deltaInSec):
		try:
			if isZip:
				aFile = '{0}.zip'.format(listFile)
				DelFile(aFile)
			else:
				aFile = listFile
			data = OpenURL(listUrl, headers=headers, responseMethod='content')
			with io.open(aFile, 'wb') as f:
				if decode_text is not None:
					data = data.decode(decode_text).encode('utf-8')
				f.write(data)
			if isZip:
				xbmc.executebuiltin("Extract({0}, {1})".format(aFile, profileDir), True)
				DelFile(aFile)
		except Exception as ex:
			xbmc.log("{0}".format(ex), xbmc.LOGERROR)
	items = ReadList(listFile)
	return sorted(items,key=lambda items: items['name']) if sort else items
'''
MAIN = '''def MakeIPTVfiles():
	iptv.MakeIPTVlist(GetUserChannels(type='tv') + GetUserChannels(type='radio'))
	if common.isFileOld(common.epgFile):
		epg.GetEPG()
	iptv.MakeChannelsGuide()

'''


def engine():
    stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3), 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: '/nowhere/'),
             'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda *a, **k: None))}
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location('povil_engine_idan', LIBS / 'patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.PatchEngine.__new__(module.PatchEngine)


def patched(ident, target, text, newline='\n'):
    entry = next(p for p in runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG'] if p['id'] == ident)
    assert (entry['addon_id'], entry['target_file'], entry['optional'], entry.get('only_inside')) == ('plugin.video.idanplus', target, True, None), entry
    machine, text = engine(), text.replace('\n', newline)
    once, _changed, said = machine._apply_single_patch(text, dict(entry), newline)
    assert said == 'applied', said
    assert machine._apply_single_patch(once, dict(entry), newline)[2] == 'skipped_current'
    assert newline == '\n' or '\n' not in once.replace('\r\n', '')
    return once


class TheGuideIsUnpacked(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.list, self.said, self.asked = self.dir / 'epg.json', [], []

    def get(self, answer, newline='\n', **more):
        xbmc = types.SimpleNamespace(LOGERROR=4, log=lambda text, level: self.said.append(text), executebuiltin=lambda *a: self.asked.append(a))
        scope = {'xbmc': xbmc, 'profileDir': str(self.dir), 'OpenURL': lambda url, headers, responseMethod: answer, 'isFileOld': lambda path, deltaInSec: True,
                 'DelFile': lambda path: os.path.exists(path) and os.remove(path), 'ReadList': lambda path: json.loads(Path(path).read_text(encoding='utf8')) if os.path.exists(path) else []}
        exec(compile(patched('idanplus_list_unpacked', 'resources/lib/common.py', COMMON, newline), 'common.py', 'exec'), scope)
        return scope['GetUpdatedList'](str(self.list), 'https://example.invalid/epg.zip', **more)

    @staticmethod
    def packed(**files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, text in files.items():
                z.writestr(name.replace('__', '/').replace('_', '.'), text)
        return out.getvalue()

    def test_python_unpacks_it_and_kodi_is_not_asked(self):
        for newline in ('\n', '\r\n'):
            self.list.unlink(missing_ok=True)
            self.assertEqual(self.get(self.packed(epg_json='{"כאן 11": []}'), newline, isZip=True), {'כאן 11': []})
            self.assertEqual((self.asked, self.said, os.listdir(self.dir)), ([], [], ['epg.json']))      # no waiting with the lock, no package left behind

    def test_whatever_else_is_in_the_package_comes_out_too(self):
        self.assertEqual(self.get(self.packed(more_txt='x', epg_json='[1]', a__b_txt='y'), isZip=True), [1])
        self.assertEqual(sorted(str(p.relative_to(self.dir)).replace('\\', '/') for p in self.dir.rglob('*.*')), ['a/b.txt', 'epg.json', 'more.txt'])

    def test_an_answer_that_is_no_package_leaves_the_list_as_it_was(self):
        self.list.write_text('[7]', encoding='utf8')
        for answer in (b'<html>503</html>', b'', self.packed(other_json='[8]')):
            self.assertEqual(self.get(answer, isZip=True), [7])
        self.assertEqual((self.asked, len(self.said), os.listdir(self.dir)), ([], 3, ['epg.json']))

    def test_a_list_that_comes_unpacked_is_written_as_before(self):
        self.assertEqual(self.get(b'[{"name": "b"}, {"name": "a"}]', sort=True), [{'name': 'a'}, {'name': 'b'}])
        self.assertEqual(self.get('\ufeff[3]'.encode('utf8'), decode_text='utf-8-sig'), [3])
        self.assertEqual((self.asked, self.said), ([], []))


class TheGuideIsKept(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.json, self.xml = Path(folder.name) / 'epg.json', Path(folder.name) / 'epg.xml'
        self.json.write_text('{}', encoding='utf8')
        self.zone, self.written = '+0200', 0
        self.guide()

    def guide(self, text=None, at=5):
        self.xml.write_bytes((text or '<tv>\n%s</tv>' % ''.join('\t<programme start="202612280%d0000 +0200" stop="20261228090000 +0200" channel="כאן 11">\n\t\t<title>חדשות</title>\n\t</programme>\n' % i
                                                               for i in range(9))).encode('utf8'))
        now = time.time()
        os.utime(self.json, (now, now))
        os.utime(self.xml, (now + at, now + at))

    def start(self, newline='\n'):
        def write():
            self.written += 1
        iptv = types.SimpleNamespace(xmlFile=str(self.xml), MakeIPTVlist=lambda channels: None, MakeChannelsGuide=write, timeZone=None)
        iptv.GetTZtime = lambda stamp: '19700102020000 ' + (self.zone if iptv.timeZone == '' else 'no zone was read')
        common = types.SimpleNamespace(epgFile=str(self.json), isFileOld=lambda path: False, GetAddonSetting=lambda name: {'timeZone': ''}[name])
        scope = {'iptv': iptv, 'common': common, 'GetUserChannels': lambda type: []}
        exec(compile(patched('idanplus_guide_kept', 'resources/main.py', MAIN, newline), 'main.py', 'exec'), scope)
        before = self.written
        scope['MakeIPTVfiles']()
        return self.written - before

    def test_nothing_changed(self):
        self.assertEqual((self.start(), self.start('\r\n')), (0, 0))

    def test_the_list_is_newer(self):
        self.guide(at=-5)
        self.assertEqual(self.start(), 1)

    def test_the_clock_was_moved(self):
        self.zone = '+0300'
        self.assertEqual(self.start(), 1)

    def test_a_writing_that_was_cut(self):
        whole = self.xml.read_text(encoding='utf8')
        for text in (whole[:-30], '<tv>\n</tv>', ' '):
            self.guide(text)
            self.assertEqual(self.start(), 1, text[-20:])

    def test_no_guide_yet(self):
        self.xml.unlink()
        self.assertEqual(self.start(), 1)

    def test_a_long_guide_is_not_read_whole(self):
        one = '\t<programme start="20261228010000 +0200" stop="20261228020000 +0200" channel="a">\n\t\t<desc>%s</desc>\n\t</programme>\n' % ('ארוך ' * 400)
        self.guide('<tv>\n' + one * 400 + '</tv>')
        self.assertGreater(self.xml.stat().st_size, 1000000)
        self.assertEqual(self.start(), 0)


class NobodyElse(unittest.TestCase):
    def test_no_patch_of_ours_waits_with_the_lock_in_its_hand(self):
        for entry in runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG']:
            self.assertIsNone(re.search(r'executebuiltin\([^\n]*,\s*(?:wait\s*=\s*)?True\s*\)', entry.get('hook') or ''), entry['id'])


if __name__ == '__main__':
    unittest.main()
