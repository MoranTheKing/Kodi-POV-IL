"""The live channels of Idan Plus came up as an empty list (MoranSubs 0.3.142).

1 Jan 2027, a viewer's Shield: "הרשימה ריקה". The log: "Expecting value: line 1 column 1 (char 0)", and 2 ms later "No such file or
directory: …/displayChannels.json". Idan Plus makes its list of channels anew every three hours and empties the file before it writes it; the
home's rows of television and radio ask in the same moment. The one that read nothing removed the file (our own cure of a broken one), with the
viewer's own order of the channels in it, and a row stood there empty, or "{}" was written, which counted as a list for three hours.

The functions below are Idan Plus 4.0.6's own, word for word, and the tests run them as the patcher leaves them.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'
COMMON = '''# -*- coding: utf-8 -*-
import sys, os, io, random, re, json, shutil, time

def items(d):
	if py2:
		return d.iteritems()
	else:
		return d.items()

def ReadList(fileName):
	import collections
	try:
		with io.open(fileName, 'r', encoding='utf-8') as f:
			content = json.load(f, object_pairs_hook=collections.OrderedDict) if NewerThanPyVer('2.6.99') else json.load(f)
	except Exception as ex:
		xbmc.log(str(ex), xbmc.LOGERROR)
		content=[]
	return content

def WriteList(filename, list):
	try:
		with io.open(filename, 'w', encoding='utf-8') as f:
			f.write(uni_code(json.dumps(list, indent='\\t', ensure_ascii=False)))
		success = True
	except Exception as ex:
		xbmc.log(str(ex), xbmc.LOGERROR)
		success = False
	return success

def isFileOld(filename, deltaInSec=86400):
	import time
	lastUpdate = 0 if not os.path.isfile(filename) else int(os.path.getmtime(filename))
	return (time.time() - lastUpdate) > deltaInSec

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

def GetDisplayChannels(displayChannelsFile):
	if not os.path.isfile(displayChannelsFile):
		WriteList(displayChannelsFile, {})
	return ReadList(displayChannelsFile)

def GetChannels(type=None, downloadOnly=False):
	deltaInSec = 0 if downloadOnly else Addon.getSettingInt("updateChannelsLinksInterval")*3600
	if downloadOnly or isFileOld(displayChannelsFile, deltaInSec=deltaInSec):
		fileName = 'channels.json'
		channelsFile = os.path.join(profileDir, fileName)
		channelsUrl = 'https://raw.githubusercontent.com/Fishenzon/repo/master/plugin.video.idanplus/{0}'.format(fileName)
		channels = GetUpdatedList(channelsFile, channelsUrl, deltaInSec=deltaInSec)
		if len(channels) == 0:
			channels = ReadList(os.path.join(resourcesDir, fileName))
			if len(channels) == 0:
				return {}
		displayChannels = GetDisplayChannels(displayChannelsFile)
		for channelID, channel in items(channels):
			displayChannel = displayChannels.get(channelID)
			if displayChannel is None:
				displayChannels[channelID] = channel
			else:
				for key, value in channel.items():
					#if displayChannels[channelID].get(key) != value:
					displayChannels[channelID][key] = value
		channelsToDel = []
		for channelID, channel in items(displayChannels):
			if channels.get(channelID) is None:
				channelsToDel.append(channelID)
		for channelID in channelsToDel:
			displayChannels.pop(channelID, None)
		WriteList(displayChannelsFile, displayChannels)
	if (downloadOnly):
		return
	displayChannels = GetDisplayChannels(displayChannelsFile)
	if type is None:
		return displayChannels
	return [[chID, item] for chID, item in items(displayChannels) if item['type'] == type]
'''
LIST = {'ch%d' % i: {'type': 'tv' if i < 7 else 'radio', 'index': i + 1, 'link': 'new'} for i in range(10)}


class Files:
    """xbmcvfs, as far as the patcher needs it."""
    translatePath = staticmethod(lambda path: path)
    exists = staticmethod(os.path.exists)

    @staticmethod
    def delete(path):
        os.remove(path)
        return True

    @staticmethod
    def rename(old, new):
        os.replace(old, new)
        return True

    class File:
        def __init__(self, path, mode='r'):
            self.f = open(path, mode, encoding='utf8', newline='')
            self.read, self.close = self.f.read, self.f.close

        def write(self, text):
            self.f.write(text)
            return True

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.f.close()


class Channels(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.box = Path(box.name)
        for name in ('profile', 'resources'):
            (self.box / name).mkdir()
        spec = importlib.util.spec_from_file_location('idanplus_channels_for_test', LIB / 'idanplus_channels_patcher.py')
        self.patcher = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'xbmcvfs': Files, 'resources': types.ModuleType('resources'), 'resources.lib': types.ModuleType('resources.lib')}):
            spec.loader.exec_module(self.patcher)
        self.common = self.box / 'common.py'
        self.shown, self.fetched = self.box / 'profile/displayChannels.json', self.box / 'profile/channels.json'
        self.patcher.COMMON_PY, self.patcher.DISPLAY_CHANNELS_JSON = str(self.common), str(self.shown)
        self.patcher.DISPLAY_CHANNELS_BAK = str(self.shown) + '.povil-bak'
        self.answer = json.dumps(LIST).encode()
        self.asked = 0
        self.log = []
        (self.box / 'resources/channels.json').write_text(json.dumps({'inside': {'type': 'tv', 'index': 1}}), 'utf8')

    def idan(self, text=COMMON, patch=True, newline='\n'):
        self.common.write_bytes(text.replace('\n', newline).encode())
        if patch:
            self.assertEqual(self.patcher.harden_common_py(), 'patched')
        scope = {}

        def get(url, **_):
            self.asked += 1
            return self.answer
        exec(compile(self.common.read_bytes().decode(), 'common.py', 'exec'), scope)
        scope.update(py2=False, uni_code=str, OpenURL=get, NewerThanPyVer=lambda _: True, profileDir=str(self.box / 'profile'), DelFile=os.remove,
                     resourcesDir=str(self.box / 'resources'), displayChannelsFile=str(self.shown), time=types.SimpleNamespace(sleep=lambda s: time.sleep(s / 10), time=time.time),
                     xbmc=types.SimpleNamespace(LOGERROR=4, log=lambda text, level=0: self.log.append(text)), Addon=types.SimpleNamespace(getSettingInt=lambda _: 3))
        return scope

    def mine(self, hours=4):
        """the viewer's own order, in a list of four hours ago"""
        own = json.loads(json.dumps(LIST))
        for one in own.values():
            one['link'] = 'old'
        own['ch3']['my_index'] = 1
        self.shown.write_text(json.dumps(own), 'utf8')
        self.fetched.write_text(json.dumps(LIST), 'utf8')
        then = time.time() - hours * 3600
        for path in (self.shown, self.fetched):
            os.utime(path, (then, then))

    def left(self):
        return sorted(p.name for p in (self.box / 'profile').iterdir())

    def whole(self, own=True):
        shown = json.loads(self.shown.read_text('utf8'))
        self.assertEqual(set(shown), set(LIST))
        self.assertEqual({c['link'] for c in shown.values()}, {'new'})
        self.assertEqual(shown['ch3'].get('my_index'), 1 if own else None)
        self.assertEqual(self.left(), ['channels.json', 'displayChannels.json'])

    def test_nobody_ever_reads_half_of_what_is_written(self):
        """somebody else looks in the middle of every writing"""
        def looked(idan, write):
            seen, real = [], io.open

            def opened(path, mode='r', **more):
                f = real(path, mode, **more)
                if 'w' in mode:
                    put = f.write

                    class Out:
                        def write(self, data):
                            put(data[:5])
                            f.flush()
                            seen.append(json.loads(real(self_file, 'r', encoding='utf8').read() or 'null'))
                            put(data[5:])

                        def __enter__(self):
                            return self

                        def __exit__(self, *_):
                            f.close()
                    return Out()
                return f
            idan['io'] = types.SimpleNamespace(open=opened, BytesIO=io.BytesIO)
            self_file = write(idan)[0]
            try:
                write(idan)[1]()
            except ValueError:
                seen.append('half')
            return seen
        for name, write in (('WriteList', lambda i: (self.shown, lambda: i['WriteList'](str(self.shown), LIST))),
                            ('GetUpdatedList', lambda i: (self.fetched, lambda: i['GetUpdatedList'](str(self.fetched), 'x')))):
            with self.subTest(name):
                self.mine(hours=40)
                was = json.loads(write({})[0].read_text('utf8'))
                self.assertEqual(looked(self.idan(), write), [was])
                self.assertEqual(json.loads(write({})[0].read_text('utf8')), LIST)
                self.mine(hours=40)
                self.assertNotEqual(looked(self.idan(patch=False), write)[:1], [was], 'the fault itself')

    def test_two_rows_ask_in_the_same_moment(self):
        idan = self.idan()
        for start in ('old', 'none', 'nothing in it'):
            for _ in range(25):
                self.mine()
                if start == 'none':
                    self.shown.unlink()
                elif start != 'old':
                    self.shown.write_text('{}')
                got, go = {}, threading.Barrier(2)

                def ask(kind):
                    go.wait()
                    got[kind] = len(idan['GetChannels'](kind))
                rows = [threading.Thread(target=ask, args=(kind,)) for kind in ('tv', 'radio')]
                [row.start() for row in rows]
                [row.join() for row in rows]
                self.assertEqual(got, {'tv': 7, 'radio': 3}, start)
                self.whole(own=start == 'old')

    def test_a_list_without_one_channel_is_made_anew_at_once(self):
        """what the fault has left behind on the devices"""
        self.mine()
        self.shown.write_text('{}')
        self.assertEqual(self.idan(patch=False)['GetChannels']('tv'), [], 'the fault itself')
        self.assertEqual(len(self.idan()['GetChannels']('tv')), 7)
        self.whole(own=False)
        for broken in ('', '[]', '{"ch1": {"ty'):
            self.shown.write_text(broken)
            self.assertEqual(len(self.idan()['GetChannels']('tv')), 7, broken)

    def test_what_cannot_be_read_just_now_is_looked_at_again(self):
        self.mine()
        idan = self.idan()
        real, turns = idan['ReadList'], []

        def read(path):
            if path == str(self.shown) and len(turns) < 3:
                turns.append(1)
                return []
            return real(path)
        idan['ReadList'] = read
        self.assertEqual(len(idan['GetChannels']('radio')), 3)
        self.whole()

    def test_a_list_that_may_not_be_read_holds_nobody_up_for_long(self):
        self.mine(hours=1)
        idan, slept = self.idan(), []
        idan['time'].sleep = slept.append

        def refuse(*_, **__):
            raise PermissionError(13, 'no')
        idan['io'] = types.SimpleNamespace(open=refuse, BytesIO=io.BytesIO)
        for system, most in (('posix', .7), ('nt', 30)):
            del slept[:]
            idan['os'] = types.SimpleNamespace(**dict(vars(os), name=system))
            self.assertEqual(len(idan['GetChannels']('tv')), 0)
            self.assertLess(sum(slept), most)

    def test_a_fresh_list_is_only_read(self):
        self.mine(hours=1)
        was = self.shown.stat().st_mtime_ns
        self.assertEqual(len(self.idan()['GetChannels']('tv')), 7)
        self.assertEqual((self.asked, self.shown.stat().st_mtime_ns), (0, was))

    def test_without_an_answer_the_list_of_last_time_stays(self):
        for self.answer in (b'<html>503</html>', b'{"ch1": {"type": "t', b'\xff\xfe', b'', ''):
            self.mine()
            idan = self.idan()
            self.assertEqual(len(idan['GetChannels']('tv')), 7)
            self.whole()
        self.asked = 1
        self.shown.unlink()
        self.assertEqual((len(idan['GetChannels']('tv')), self.asked), (7, 1), 'not asked again by every row')
        self.fetched.unlink()
        self.shown.unlink()
        self.assertEqual([c for c, _ in idan['GetChannels']('tv')], ['inside'], 'never any: the one that came with the add-on')

    def test_what_is_written_is_what_it_wrote_itself(self):
        self.mine()
        for patch in (False, True):
            self.idan(patch=patch)['WriteList'](str(self.shown), {'א': 'שלום', 'b': [1, None]})
            self.assertEqual(self.shown.read_bytes().replace(b'\r\n', b'\n'), '{\n\t"א": "שלום",\n\t"b": [\n\t\t1,\n\t\tnull\n\t]\n}'.encode())

    def test_what_was_patched_before_is_brought_up_to_date(self):
        before = COMMON.replace(self.patcher._GDC_OLD, self.patcher._GDC_NEW).replace(self.patcher._ITEMS_OLD, self.patcher._ITEMS_NEW)
        self.assertNotEqual(before, COMMON)
        self.idan(before)
        self.assertEqual(self.patcher.harden_common_py(), 'already')
        now = self.common.read_bytes()
        self.idan()
        self.assertEqual(self.common.read_bytes(), now)
        self.assertNotIn(b'os.remove(displayChannelsFile)', now)

    def test_an_add_on_that_writes_otherwise_is_not_left_half_changed(self):
        idan = self.idan(COMMON.replace("with io.open(filename, 'w', encoding='utf-8') as f:", "with io.open(filename, 'w+', encoding='utf-8') as f:"))
        self.mine()
        self.assertNotIn(b'_povil_put(', self.common.read_bytes())
        self.assertNotIn(b'_povil_open(', self.common.read_bytes())
        self.assertEqual(len(idan['GetChannels']('tv')), 7)
        self.assertEqual(self.patcher.harden_common_py(), 'no_match')

    def test_the_start_does_not_take_a_list_away_that_is_being_written(self):
        self.mine()
        text, turns = self.shown.read_text('utf8'), []
        with mock.patch.object(self.patcher, '_read', side_effect=lambda path: turns.append(1) or ('' if len(turns) < 3 else text)), \
                mock.patch.object(self.patcher.time, 'sleep'):
            self.assertEqual(self.patcher.heal_display_channels(), 'ok')
        self.assertTrue(self.shown.exists())
        self.shown.write_text('{"half')
        with mock.patch.object(self.patcher.time, 'sleep'):
            self.assertEqual(self.patcher.heal_display_channels(), 'healed')
        self.assertEqual(self.left(), ['channels.json', 'displayChannels.json.povil-bak'])


class TheCheckOfOurRepairs(unittest.TestCase):
    """patcher_health reads every file of four big add-ons, for half a minute on a weak device: Kodi 21 waited five seconds for it at every closing."""

    def test_it_leaves_when_kodi_closes(self):
        spec = importlib.util.spec_from_file_location('patcher_health_for_test', LIB / 'patcher_health.py')
        health = importlib.util.module_from_spec(spec)
        closing = types.SimpleNamespace(now=lambda: bool(read) and len(read) > 2)
        read, real = [], io.open
        package = types.ModuleType('resources.lib')
        package.closing = closing
        with tempfile.TemporaryDirectory() as box, mock.patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.lib': package, 'resources.lib.closing': closing}):
            spec.loader.exec_module(health)
            lib, host = Path(box, 'lib'), Path(box, 'addons/plugin.video.idanplus')
            lib.mkdir()
            host.mkdir(parents=True)
            (host / 'addon.xml').write_text('<addon id="plugin.video.idanplus" version="4.0.6"/>')
            for i in range(20):
                (host / ('m%d.py' % i)).write_text('x = 1\n')
            (lib / 'a_patcher.py').write_text("HOST = 'plugin.video.idanplus'\nMARK = '# povil_made_up_v1'\n")
            health.io = types.SimpleNamespace(open=lambda path, *a, **k: read.append(path) or real(path, *a, **k))
            with mock.patch.object(health, '_write_state') as state, mock.patch.object(health, '_read_state', return_value={}):
                self.assertEqual(health.run(str(lib), str(Path(box, 'addons')), notify=False), 'left: Kodi closes')
                self.assertFalse(state.called, 'what was not looked at is not missing')
                self.assertLess(len(read), 6)
                closing.now = lambda: False
                with mock.patch.object(health, '_report_path', return_value=''):
                    self.assertTrue(health.run(str(lib), str(Path(box, 'addons')), notify=False).startswith('checked='))
                self.assertGreater(len(read), 20)


if __name__ == '__main__':
    unittest.main()
