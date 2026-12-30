"""MoranSubs 0.3.141: Umbrella is added from the build's menu while Kodi is open, and nobody closes Kodi for it.

Lab, 30 Dec 2026, the Kodi 22 app: a second after the "yes" Umbrella and CocoScrapers were on the disk, known to
Kodi and switched on, yet Umbrella searched without CocoScrapers, under Hebrew names, and did not see an account that
was connected afterwards. All that waited for the next start of Kodi, which in the app can be days away.
"""
import ast
import importlib
import importlib.util
import json
import runpy
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ADDON = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai'
UMBRELLA, COCO = 'plugin.video.umbrella', 'script.module.cocoscrapers'
ABSENT, SERVICE, COPY = 'moransubs.umbrella_absent', 'umbrella.debug.reversed', 'umbrella_settings'
# What Umbrella 6.8.05 ships, of the settings that matter here.
SHIPPED = {'api.language': 'English', 'useLanguageforOriginal': 'true', 'trakt.useLanguage': 'false',
           'provider.external.enabled': 'false', 'external_provider.module': '', 'external_provider.name': '',
           'sources.retryall': 'false', 'scrapers.timeout': '60', 'imdb.Showmeta.check': 'false',
           'imdb.Showtitle.check': 'false', 'umbrella.externalWarning': 'false'}


class Kodi:
    """As much of Kodi as the set-up touches. A second passes only where somebody waits; then `tick` is told."""

    def __init__(self, folder):
        self.folder, self.words, self.notes, self.log = Path(folder), {}, {}, []
        self.values, self.on, self.did = {}, {}, []
        self.now, self.tick, self.closes_at = 0, lambda second: None, None
        self.dialog = self.leaving = False
        self.film = ''          # the address of what plays
        self.refuse_on = 0      # so many times Kodi does not switch the add-on on again

    # -- what happens on the device
    def lay(self, addon_id, known=True):
        place = self.folder / 'addons' / addon_id
        place.mkdir(parents=True, exist_ok=True)
        (place / 'addon.xml').write_text('<addon id="%s" version="1.0"/>' % addon_id, 'utf8')
        self.values.setdefault(addon_id, dict(SHIPPED) if addon_id == UMBRELLA else {})
        if known:
            self.on[addon_id] = True

    def keep(self, addon_id):
        """The add-on's own settings file, as after its first write."""
        place = self.folder / 'data' / addon_id
        place.mkdir(parents=True, exist_ok=True)
        (place / 'settings.xml').write_text('<settings version="2"/>', 'utf8')

    def remove(self, addon_id, settings=True):
        """The viewer removes it in Kodi's own window; Kodi asks whether its settings go too."""
        self.on.pop(addon_id)
        shutil.rmtree(self.folder / 'addons' / addon_id)
        if settings:
            self.values.pop(addon_id)
            shutil.rmtree(self.folder / 'data' / addon_id)

    # -- what Kodi answers
    def rpc(self, text):
        ask = json.loads(text)
        addon_id = ask['params']['addonid']
        if addon_id not in self.on:
            return json.dumps({'error': {'code': -32602}})
        if ask['method'] == 'Addons.GetAddonDetails':
            return json.dumps({'result': {'addon': {'enabled': self.on[addon_id]}}})
        wanted = ask['params']['enabled']
        if wanted and self.refuse_on:
            self.refuse_on -= 1
            return json.dumps({'result': 'OK'})
        if wanted != self.on[addon_id]:
            self.did.append((self.now, 'on' if wanted else 'off', addon_id))
            self.on[addon_id] = wanted
            if wanted and addon_id == UMBRELLA:
                # its service: what it finds in the settings when it starts, and the page of help
                self.found = dict(self.values[UMBRELLA], copy=self.words.get(COPY, ''))
                self.help = self.values[UMBRELLA]['umbrella.externalWarning'] != 'true'
                self.words[SERVICE] = 'false'
        return json.dumps({'result': 'OK'})

    def ask(self, condition):
        if condition.startswith('System.HasAddon('):
            return condition[len('System.HasAddon('):-1] in self.on
        raise AssertionError(condition)

    def playing(self):
        if not self.film:
            raise RuntimeError('Kodi is not playing any media file')
        return self.film

    def pass_time(self, seconds):
        assert seconds > 0      # Kodi's waitForAbort(0) waits for ever
        self.now += seconds
        self.tick(self.now)
        return self.closes_at is not None and self.now >= self.closes_at

    def modules(self):
        kodi = self

        class Addon:
            def __init__(self, addon_id):
                if addon_id not in kodi.values:
                    raise RuntimeError('Unknown addon id')
                self.at = addon_id

            def getSetting(self, key):
                return kodi.values[self.at].get(key, '')

            def setSetting(self, key, value):
                kodi.values[self.at][key] = value
                kodi.keep(self.at)

        class Window:
            def __init__(self, number):
                assert number == 10000

            def getProperty(self, key):
                return kodi.words.get(key, '')

            def setProperty(self, key, value):
                kodi.words[key] = value

            def clearProperty(self, key):
                kodi.words.pop(key, None)

        def place(path):
            return path.replace('special://home/addons', str(kodi.folder / 'addons')).replace(
                'special://xbmc/addons', str(kodi.folder / 'none')).replace(
                'special://profile/addon_data', str(kodi.folder / 'data'))

        package, library = types.ModuleType('resources'), types.ModuleType('resources.lib')
        package.__path__, library.__path__ = [], [str(ADDON / 'resources/lib')]     # the real modules of the add-on...
        package.lib = library
        library.kodi_utils = types.SimpleNamespace(        # ...except the two that are large
            log=lambda text, level='INFO': kodi.log.append((level, text)),
            get_setting=lambda key, default='': kodi.notes.get(key, default),
            set_setting=lambda key, value: kodi.notes.__setitem__(key, value))
        library.pov_reload = types.SimpleNamespace(
            _dialog_up=lambda: kodi.dialog, leaving_the_profile=lambda: kodi.leaving)
        return {
            'resources': package, 'resources.lib': library, 'resources.lib.kodi_utils': library.kodi_utils,
            'resources.lib.pov_reload': library.pov_reload,
            'xbmc': types.SimpleNamespace(
                Player=lambda: types.SimpleNamespace(isPlayingVideo=lambda: bool(self.film), getPlayingFile=self.playing),
                Monitor=lambda: types.SimpleNamespace(waitForAbort=self.pass_time), getCondVisibility=self.ask,
                executeJSONRPC=self.rpc, sleep=lambda ms: self.pass_time(ms / 1000), ENGLISH_NAME=0,
                getLanguage=lambda kind: 'Hebrew'),
            'xbmcaddon': types.SimpleNamespace(Addon=Addon), 'xbmcgui': types.SimpleNamespace(Window=Window),
            'xbmcvfs': types.SimpleNamespace(translatePath=place)}


class World(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.kodi = Kodi(folder.name)
        modules = mock.patch.dict(sys.modules, self.kodi.modules())
        modules.start()
        self.addCleanup(modules.stop)
        for name in list(sys.modules):      # nothing that another test has loaded
            if name.startswith('resources.lib.') and name.rsplit('.', 1)[1] not in ('kodi_utils', 'pov_reload'):
                del sys.modules[name]
        self.setup = importlib.import_module('resources.lib.umbrella_setup_patcher')
        self.reload = importlib.import_module('resources.lib.source_settings_reload')

    def added(self, start=True):
        """Kodi starts without Umbrella; then it is added from the menu."""
        if start:
            self.setup.note_absent()
        self.kodi.lay(COCO)
        self.kodi.lay(UMBRELLA)


class InOpenKodi(World):
    def test_it_is_connected_and_its_service_runs(self):
        self.added()
        self.kodi.words[COPY] = 'made before'       # the viewer was quicker, and opened Umbrella
        done = self.setup.set_up_in_session()
        self.assertEqual((done['language'], done['defaults'], done['providers'], done['scraper'], done['service']),
                         ('patched',) * 4 + ('started',))
        now = self.kodi.values[UMBRELLA]
        self.assertEqual((now['provider.external.enabled'], now['external_provider.module'],
                          now['external_provider.name']), ('true', COCO, 'cocoscrapers'))
        self.assertEqual((now['api.language'], now['useLanguageforOriginal'], now['imdb.Showtitle.check']),
                         ('Hebrew', 'false', 'true'))
        self.assertEqual(self.kodi.values[COCO]['provider.comet'], 'true')
        self.assertEqual([(what, which) for _when, what, which in self.kodi.did],
                         [('off', UMBRELLA), ('on', UMBRELLA)])
        # The service starts last: it finds all of it, no old copy, and has no page of help to open.
        self.assertEqual(self.kodi.found, dict(now, copy=''))
        self.assertFalse(self.kodi.help)
        self.assertLess(self.kodi.now, 3)       # nothing here is worth a wait
        self.assertEqual(self.kodi.words[ABSENT], '')
        self.assertEqual(self.setup.set_up_in_session(), {})        # and that was that
        self.assertEqual(len(self.kodi.did), 2)

    def test_an_umbrella_that_was_here_is_not_touched(self):
        self.added(start=False)
        self.kodi.keep(UMBRELLA)
        self.assertEqual(self.setup.set_up_in_session(), {})
        self.assertEqual((self.kodi.did, self.kodi.values[UMBRELLA], self.kodi.now), ([], SHIPPED, 0))

    def test_a_second_one_at_the_same_time_does_nothing(self):
        self.added()
        answers = []
        self.kodi.dialog = True

        def tick(second):
            answers.append(self.setup.set_up_in_session())
            self.kodi.dialog = second < 6
        self.kodi.tick = tick
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
        self.assertEqual(answers[:3], [{}, {}, {}])
        self.assertEqual(len(self.kodi.did), 2)

    def test_nor_while_the_first_one_waits_for_the_files(self):
        self.setup.note_absent()
        self.kodi.lay(UMBRELLA, known=False)
        answers = []

        def tick(second):
            if second <= 3:
                answers.append(self.setup.set_up_in_session())
            if second == 3:
                self.kodi.lay(COCO)
                self.kodi.on[UMBRELLA] = True
        self.kodi.tick = tick
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
        self.assertEqual((answers, len(self.kodi.did)), ([{}, {}, {}], 2))

    def test_not_under_an_open_window_nor_beside_a_film(self):
        self.added()
        self.kodi.dialog = True

        def tick(second):
            self.kodi.dialog, self.kodi.film = second < 10, 'a film' if 10 <= second < 30 else ''
        self.kodi.tick = tick
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
        self.assertEqual(self.kodi.did[0][0], 30)
        # its settings did not wait for that
        self.assertEqual(self.kodi.found['external_provider.name'], 'cocoscrapers')

    def test_a_whole_film_is_left_to_the_next_time(self):
        self.added()
        self.kodi.words['povil.tr.file'] = 'the last trailer'
        self.kodi.film = 'a film'       # also behind the menus: whoever plays it is still at work
        self.assertEqual(self.setup.set_up_in_session()['service'], 'later')
        self.assertEqual((self.kodi.did, self.kodi.now), ([], 600))
        self.assertEqual(self.kodi.values[UMBRELLA]['external_provider.name'], 'cocoscrapers')
        self.kodi.film = ''     # the Wizard asks once more after another change of the files
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')

    def test_the_trailer_behind_the_home_is_no_film(self):
        self.added()
        self.kodi.words['povil.tr.file'] = self.kodi.film = 'a trailer'
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
        self.assertLess(self.kodi.now, 3)

    def test_what_has_just_ended_is_no_film(self):
        self.added()
        with mock.patch.object(sys.modules['xbmc'], 'Player', lambda: types.SimpleNamespace(
                isPlayingVideo=lambda: True, getPlayingFile=self.kodi.playing)):
            self.assertEqual(self.setup.set_up_in_session()['service'], 'started')

    def test_kodi_closes_while_it_waits(self):
        self.added()
        self.kodi.film, self.kodi.closes_at = 'a film', 4
        self.assertEqual(self.setup.set_up_in_session()['service'], 'later')
        self.assertEqual((self.kodi.did, self.kodi.now), ([], 4))

    def test_not_while_somebody_leaves_the_profile(self):
        self.added()
        self.kodi.leaving = True        # Kodi 22 stops for ever when an add-on is switched just then
        self.assertEqual(self.setup.set_up_in_session()['service'], 'later')
        self.assertEqual(self.kodi.did, [])

    def test_a_service_that_runs_is_let_run(self):
        self.added()
        self.kodi.words[SERVICE] = 'false'
        self.assertEqual(self.setup.set_up_in_session()['service'], 'runs')
        self.assertEqual((self.kodi.did, self.kodi.words[ABSENT]), ([], ''))

    def test_one_that_was_switched_off_stays_off(self):
        self.added()
        self.kodi.on[UMBRELLA] = False
        self.assertEqual(self.setup.set_up_in_session()['service'], 'off')
        self.assertEqual(self.kodi.did, [])

    def test_the_files_come_first_and_kodi_hears_of_them_later(self):
        self.setup.note_absent()
        self.kodi.lay(UMBRELLA, known=False)

        def tick(second):
            if second == 3:
                self.kodi.on[UMBRELLA] = True
            if second == 5:
                self.kodi.lay(COCO)
        self.kodi.tick = tick
        done = self.setup.set_up_in_session()
        self.assertEqual((done['scraper'], done['service']), ('patched', 'started'))
        self.assertGreaterEqual(self.kodi.did[0][0], 5)

    def test_one_that_never_arrives_is_waited_for_two_minutes(self):
        self.setup.note_absent()
        self.kodi.lay(UMBRELLA)
        self.assertEqual(self.setup.set_up_in_session(), {'umbrella': 'not here yet'})
        self.assertEqual((self.kodi.now, self.kodi.values[UMBRELLA]), (120, SHIPPED))
        self.assertEqual(self.kodi.words[ABSENT], 'true')

    def test_kodi_closes_before_the_files_are_there(self):
        self.setup.note_absent()
        self.kodi.closes_at = 4
        self.assertEqual(self.setup.set_up_in_session(), {'umbrella': 'not here yet'})
        self.assertEqual(self.kodi.now, 4)

    def test_kodi_does_not_switch_it_on_again_at_once(self):
        self.added()
        self.kodi.refuse_on = 3
        self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
        self.assertTrue(self.kodi.on[UMBRELLA])
        self.assertFalse(Path(self.reload._record_path()).exists())

    def test_the_next_start_switches_on_what_stayed_off(self):
        self.added()
        self.kodi.refuse_on = 1000
        self.assertEqual(self.setup.set_up_in_session()['service'], 'failed')
        self.assertFalse(self.kodi.on[UMBRELLA])
        self.kodi.refuse_on = 0
        self.assertTrue(self.reload.heal_interrupted_cycle())       # service.py, at every start
        self.assertTrue(self.kodi.on[UMBRELLA])

    def test_nothing_is_switched_without_a_note_of_it(self):
        self.added()
        with mock.patch.object(self.reload, '_write_record', return_value=False):
            self.assertEqual(self.setup.set_up_in_session()['service'], 'later')
        self.assertEqual(self.kodi.did, [])

    def test_one_step_that_fails_does_not_stop_the_others(self):
        self.added()
        with mock.patch.object(self.setup, 'ensure_umbrella_defaults', side_effect=ValueError):
            done = self.setup.set_up_in_session()
        self.assertEqual((done['defaults'], done['scraper'], done['service']), ('ValueError', 'patched', 'started'))

    def test_without_its_scraper_it_is_asked_for_again(self):
        self.added()
        with mock.patch.object(self.setup, 'ensure_external_provider', return_value='write_failed'):
            self.setup.set_up_in_session()
        self.assertEqual(self.kodi.words[ABSENT], 'true')

    def test_at_kodi_s_start_the_connection_is_looked_at_twice_as_before(self):
        self.added(start=False)     # there Umbrella's service runs, and may blank the names
        self.assertIn(self.setup.ensure_external_provider(), ('patched', 'reenabled'))
        self.assertEqual(self.kodi.now, 10)


class AfterOneThatWasRemoved(InOpenKodi):
    """The notes "done once" stand in MoranSubs' settings, and outlive an Umbrella that was removed."""
    NOTES = {'_umbrella_coco_wired_v1': 'done', '_umbrella_api_language_v1': 'done',
             '_umbrella_lang_filters_v1': 'Hebrew', '_umbrella_coco_providers_v1': 'done',
             '_umbrella_coco_providers_v2': 'provider.comet,provider.mediafusion',
             '_umbrella_defaults_v1': ','.join(('imdb.Showmeta.check', 'imdb.Showtitle.check', 'scrapers.timeout',
                                                'sources.retryall', 'umbrella.externalWarning'))}

    def setUp(self):
        super().setUp()
        self.kodi.notes.update(self.NOTES, he_embedded_report='true')

    # The tests of the class above run here too: a new Umbrella is set up as if there had never been one.

    def test_what_was_kept_of_it_is_kept(self):
        self.kodi.keep(UMBRELLA)
        self.kodi.keep(COCO)
        self.setup.note_absent()
        self.assertEqual(self.kodi.notes, dict(self.NOTES, he_embedded_report='true'))

    def test_each_of_the_two_for_itself(self):
        self.kodi.keep(COCO)        # Kodi keeps the scraper when Umbrella is removed
        self.setup.note_absent()
        self.assertEqual({key for key, value in self.kodi.notes.items() if value},
                         {'_umbrella_coco_providers_v1', '_umbrella_coco_providers_v2', 'he_embedded_report'})


class RemovedAndAddedInOneSession(World):
    """The usual way of "installing it anew": Kodi stays open, and at its start Umbrella was there."""

    def at_home(self):
        """Umbrella and the scraper as they stand after months."""
        self.kodi.notes.update(AfterOneThatWasRemoved.NOTES)
        for addon_id in (COCO, UMBRELLA):
            self.kodi.lay(addon_id)
            self.kodi.keep(addon_id)
        self.kodi.words.update({SERVICE: 'false', COPY: 'with the accounts of before'})

    def test_with_its_settings_it_is_a_new_one(self):
        self.at_home()
        self.kodi.remove(UMBRELLA)
        self.kodi.lay(UMBRELLA)
        done = self.setup.set_up_in_session()
        self.assertEqual((done['language'], done['defaults'], done['scraper'], done['service']),
                         ('patched',) * 3 + ('started',))
        self.assertEqual([what for _when, what, _which in self.kodi.did], ['off', 'on'])
        self.assertEqual((self.kodi.found['api.language'], self.kodi.found['external_provider.name'],
                          self.kodi.found['copy']), ('Hebrew', 'cocoscrapers', ''))
        self.assertFalse(self.kodi.help)
        self.assertEqual(self.setup.set_up_in_session(), {})        # and that was that

    def test_the_scraper_that_stayed_keeps_its_choice(self):
        self.at_home()
        self.kodi.values[COCO]['provider.comet'] = 'false'      # the viewer's own
        self.kodi.remove(UMBRELLA)
        self.kodi.lay(UMBRELLA)
        self.setup.set_up_in_session()
        self.assertEqual(self.kodi.values[COCO]['provider.comet'], 'false')

    def test_as_often_as_somebody_does_it(self):
        self.added()
        self.setup.set_up_in_session()
        for turn in (2, 3):
            self.kodi.remove(UMBRELLA)
            self.kodi.lay(UMBRELLA)
            self.assertEqual(self.setup.set_up_in_session()['service'], 'started')
            self.assertEqual(len(self.kodi.did), 2 * turn)

    def test_with_the_settings_kept_nothing_is_changed(self):
        self.at_home()
        was = dict(self.kodi.values[UMBRELLA])
        self.kodi.remove(UMBRELLA, settings=False)
        self.kodi.lay(UMBRELLA)
        self.assertEqual(self.setup.set_up_in_session(), {})
        self.assertEqual((self.kodi.values[UMBRELLA], self.kodi.did, self.kodi.words[COPY]),
                         (was, [], 'with the accounts of before'))


class NeverOne(World):
    def test_nothing_is_written_for_who_never_had_it(self):
        with mock.patch.object(sys.modules['resources.lib.kodi_utils'], 'set_setting', side_effect=AssertionError):
            self.setup.note_absent()
        self.assertEqual(self.kodi.words, {ABSENT: 'true'})


HEBREW = r"""# Umbrella, the menus' names
msgid ""
msgstr ""
"Language: he_IL\n"

msgctxt "#32001"
msgid "Movies"
msgstr "סרטים"

msgctxt "#32002"
msgid "Series"
msgstr ""
"""
ENGLISH = r"""msgid ""
msgstr ""
"Language: en_GB\n"

msgctxt "#32001"
msgid "Movies"
msgstr ""

msgctxt "#32002"
msgid "TV Shows"
msgstr ""

# "a word of the developers", between two of them
msgctxt "#33001"
msgid "Page %s of %s"
msgstr ""

msgctxt "#33002"
msgid ""
"The \"first\" line\n"
"and the second"
msgstr ""

msgctxt "#33003"
msgid "Clear API Key"
msgstr 

msgctxt "#33004"
msgid ""
msgstr ""

msgctxt "#33005"
msgid "The last one"
msgstr ""
"""
# No more of Umbrella's file than every version of it has: 6.7.85 knew no ADDON_PATH, and its menus stayed without names.
CONTROL = """# -*- coding: utf-8 -*-
import xbmc
import xbmcaddon
import xbmcgui

getLangString = xbmcaddon.Addon().getLocalizedString


execute = xbmc.executebuiltin

def openSettings(query=None, id=xbmcaddon.Addon().getAddonInfo('id')):
	try:
		hide()
		execute('Addon.OpenSettings(%s)' % id)
	except:
		execute('failed')

def hide():
	execute('Dialog.Close(busydialog)')

def lang(language_id):
	return str(getLangString(language_id))
"""


class ItsTexts(World):
    """Kodi 21 and 22 read an add-on's texts when they start: for one that came since, every text is empty."""

    def setUp(self):
        super().setUp()
        self.kodi.lay(UMBRELLA)
        self.place = self.kodi.folder / 'addons' / UMBRELLA
        self.control = self.place / 'resources/lib/modules/control.py'
        self.control.parent.mkdir(parents=True)
        self.lay_control(CONTROL)
        for name, words in (('he_il', HEBREW), ('en_gb', ENGLISH)):
            folder = self.place / 'resources/language' / ('resource.language.' + name)
            folder.mkdir(parents=True)
            (folder / 'strings.po').write_bytes(words.replace('\n', '\r\n' if name == 'en_gb' else '\n').encode('utf8'))

    def lay_control(self, text):
        self.control.write_bytes(text.encode('utf8'))

    def lang(self, language='he_il', knows=(), beside=None, answer=False, function='lang'):
        """Umbrella's own lang(), as its menus and lists ask it; `knows` = what Kodi has read of its texts."""
        self.read, self.did, knows = [], [], dict(knows)

        def reading(path, *how, **more):
            self.read.append(Path(path).parent.name[-5:])
            if beside and self.read == ['he_il', 'en_gb']:
                beside()
            return open(path, *how, **more)

        def rpc(ask):
            assert json.loads(ask)['params'] == {'setting': 'locale.language'}
            return json.dumps({'result': {'value': 'resource.language.' + language}} if language else {'error': {}})

        def yesno(title, text, nolabel, yeslabel):
            self.did.append('question')
            return answer
        addon = types.SimpleNamespace(getAddonInfo=lambda key: UMBRELLA if key == 'id' else str(self.place),
                                      getLocalizedString=lambda number: knows.get(number, ''))
        space = {'open': reading}
        with mock.patch.dict(sys.modules, xbmcaddon=types.SimpleNamespace(Addon=lambda: addon),
                             xbmcgui=types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(yesno=yesno)),
                             xbmc=types.SimpleNamespace(executeJSONRPC=rpc, executebuiltin=self.did.append)):
            exec(compile(self.control.read_text('utf8'), 'control.py', 'exec'), space)
        return space[function]

    def test_a_list_opens_before_kodi_knows_them(self):
        with self.assertRaises(TypeError):
            self.lang()(33001) % (2, 7)         # what the viewer had: no list at all
        self.assertEqual(self.setup.ensure_texts(), 'patched')
        lang = self.lang()
        self.assertEqual(lang(33001) % (2, 7), 'Page 2 of 7')
        self.assertEqual([lang(n) for n in (32001, 32002, 33002, 33003, 33004, 33005)],
                         ['סרטים', 'TV Shows', 'The "first" line\nand the second', 'Clear API Key', '', 'The last one'])

    def test_what_kodi_knows_comes_from_kodi(self):
        self.setup.ensure_texts()
        self.assertEqual(self.lang(knows={32001: 'מה שקודי אומר'})(32001), 'מה שקודי אומר')
        self.assertEqual(self.read, [])

    def test_its_settings_open_with_their_names_or_not_at_all(self):
        """Kodi 22, seen: "Remove video extra" and "Add another version from this disc?" among Umbrella's settings."""
        opened = ['Dialog.Close(busydialog)', 'Addon.OpenSettings(plugin.video.umbrella)']
        self.lang(function='openSettings')()
        self.assertEqual(self.did, opened)
        self.setup.ensure_texts()
        for answer, then in ((False, []), (True, ['Quit'])):
            self.lang(function='openSettings', answer=answer)('6.6')
            self.assertEqual(self.did, opened[:1] + ['question'] + then)
        self.lang(function='openSettings', knows={32001: 'Movies'})()
        self.assertEqual(self.did, opened)
        # should Umbrella give that text up one day, its settings must not be behind the question for ever
        for file in self.place.glob('resources/language/*/strings.po'):
            file.write_bytes(file.read_bytes().replace(b'#32001', b'#31999'))
        self.lang(function='openSettings')()
        self.assertEqual(self.did, opened)

    def test_the_texts_come_also_where_the_settings_open_in_another_way(self):
        self.lay_control(CONTROL.replace('def openSettings(', 'def open_settings('))
        self.assertEqual((self.setup.ensure_texts(), self.setup.ensure_texts()), ('patched', 'unchanged'))
        self.assertEqual(self.lang()(32001), 'סרטים')
        self.assertEqual(self.kodi.log[-1][0], 'WARNING')

    def test_in_the_language_of_kodi(self):
        self.setup.ensure_texts()
        self.assertEqual(self.lang('en_gb')(32001), 'Movies')
        self.assertEqual(self.lang('fr_fr')(32001), 'Movies')           # Umbrella has no French
        self.assertEqual(self.lang('')(32001), 'Movies')                # Kodi did not say

    def test_the_files_are_read_once(self):
        self.setup.ensure_texts()
        lang = self.lang()
        self.assertEqual([lang(n) for n in (32001, 40999, 40999, 33005)], ['סרטים', '', '', 'The last one'])
        self.assertEqual(self.read, ['he_il', 'en_gb'])

    def test_another_thread_does_not_find_half_of_them(self):
        self.setup.ensure_texts()
        found = []
        lang = self.lang(beside=lambda: found.append(lang(33005)))      # it asks while the first one still reads
        self.assertEqual((lang(32001), found), ('סרטים', ['The last one']))

    def test_without_the_files_it_is_as_it_was(self):
        self.setup.ensure_texts()
        for file in self.place.glob('resources/language/*/strings.po'):
            file.unlink()
        lang = self.lang()
        self.assertEqual((lang(32001), lang(32001), self.read), ('', '', ['he_il', 'en_gb']))

    def test_nothing_else_in_the_file_changes(self):
        for ending in ('\r\n', '\n'):
            before = CONTROL.replace('\n', ending)
            self.lay_control(before)
            self.assertEqual((self.setup.ensure_texts(), self.setup.ensure_texts()), ('patched', 'unchanged'))
            after = self.control.read_bytes().decode('utf8')
            self.assertEqual(after.count('\n'), after.count(ending))
            block = after[after.index('# AI_SUBS_UMBRELLA_TEXTS_v1'):after.index(' end' + ending) + 4 + len(ending)]
            door = '\t\tif not settings_have_names(): return  # AI_SUBS_UMBRELLA_TEXTS_v1' + ending
            self.assertEqual(after.replace(block, '').replace(door, ''), before)
            # and a later version of ours takes the place of this one
            self.lay_control(after.replace('TEXTS_v1', 'TEXTS_v0').replace('if text: return text', 'pass'))
            self.assertEqual((self.setup.ensure_texts(), self.control.read_bytes().decode('utf8')), ('patched', after))

    def test_a_file_that_was_built_anew_is_left_alone(self):
        line = 'getLangString = xbmcaddon.Addon().getLocalizedString\n'
        for other in (CONTROL.replace(line, 'from texts import getLangString\n'), CONTROL.replace(line, line * 2)):
            self.lay_control(other)
            self.assertEqual((self.setup.ensure_texts(), self.control.read_bytes().decode('utf8')), ('unmatched', other))
        self.lay_control(CONTROL + 'a line that is no Python\n')
        self.assertEqual(self.setup.ensure_texts(), 'failed')
        self.assertEqual(sorted(p.name for p in self.control.parent.iterdir()), ['control.py'])
        self.control.unlink()
        self.assertEqual(self.setup.ensure_texts(), 'not_installed')

    def test_at_every_start_and_after_every_change_of_umbrella(self):
        for file in ('service.py', 'repair_hosts.py'):
            text = (ADDON / file).read_text('utf8')
            self.assertEqual(text.count('ensure_texts'), 1, file)
        steps = importlib.util.spec_from_file_location(
            'audit', ADDON.parent / '.github/scripts/moransubs_umbrella_audit.py')
        audit = importlib.util.module_from_spec(steps)
        steps.loader.exec_module(audit)
        self.assertIn(('umbrella_setup_patcher', 'ensure_texts'), audit.repair_contract(ADDON)[0])


class TheRepairScript(unittest.TestCase):
    """repair_hosts.py, which the Wizard starts when Umbrella's files changed; it waits 20 seconds for the answer."""

    def run_it(self, set_up, *arguments):
        words, log, seen = {}, [], []
        library = types.ModuleType('resources.lib')
        library.kodi_utils = types.SimpleNamespace(log=lambda text, level='INFO': log.append((level, text)))
        modules = {'resources': types.ModuleType('resources'), 'resources.lib': library,
                   'xbmcgui': types.SimpleNamespace(Window=lambda number: types.SimpleNamespace(
                       setProperty=words.__setitem__))}

        class Patcher(types.ModuleType):
            def __getattr__(self, name):
                if name.startswith('ensure_'):
                    return lambda: 'patched'
                raise AttributeError(name)
        for name in ('umbrella_mdblist_token', 'umbrella_mdblist_sync', 'umbrella_subtitle_match',
                     'umbrella_tmdb_apikey', 'umbrella_source_ux', 'umbrella_language', 'umbrella_hebrew_ui',
                     'umbrella_setup'):
            modules['resources.lib.' + name + '_patcher'] = Patcher(name)

        def step():
            seen.append(dict(words))
            return set_up()
        modules['resources.lib.umbrella_setup_patcher'].set_up_in_session = step
        with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'argv', ['repair_hosts.py', *arguments]):
            runpy.run_path(str(ADDON / 'repair_hosts.py'))
        return seen, words, log

    def test_the_answer_goes_out_before_anything_that_waits(self):
        seen, words, log = self.run_it(lambda: {'service': 'started'}, 'kodipovil.host_repair.7')
        self.assertEqual(json.loads(seen[0]['kodipovil.host_repair.7']), {'ok': True})
        self.assertIn("'service': 'started'", log[-1][1])

    def test_an_update_says_nothing_of_it(self):
        seen, words, log = self.run_it(dict)
        self.assertEqual((len(seen), words, len(log)), (1, {}, 1))

    def test_its_failure_does_not_change_the_answer(self):
        def fails():
            raise ValueError('x')
        seen, words, log = self.run_it(fails, 'kodipovil.host_repair.7')
        self.assertEqual(json.loads(words['kodipovil.host_repair.7']), {'ok': True})
        self.assertEqual(log[-1][0], 'WARNING')


class AtTheStart(unittest.TestCase):
    """service.py says whether Umbrella is here, before the viewer can add it."""
    TREE = ast.parse((ADDON / 'service.py').read_text('utf8'))

    def function(self, name):
        return next(n for n in self.TREE.body if isinstance(n, ast.FunctionDef) and n.name == name)

    def note(self, installed):
        library = types.ModuleType('resources.lib')
        library.umbrella_setup_patcher = types.SimpleNamespace(note_absent=mock.Mock())
        space = {'_umbrella_installed': lambda: installed}
        exec(compile(ast.Module(body=[self.function('_note_umbrella')], type_ignores=[]), 'service.py', 'exec'), space)
        with mock.patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.lib': library}):
            space['_note_umbrella']()
        return library.umbrella_setup_patcher.note_absent.call_count

    def test_only_when_it_is_not_here(self):
        self.assertEqual((self.note(False), self.note(True)), (1, 0))

    def test_first_of_all_and_in_the_build_only(self):
        build = next(n for n in self.function('main').body if isinstance(n, ast.If)
                     and getattr(n.test, 'id', '') == 'build_mode')
        self.assertEqual(ast.unparse(build.body[0]), '_note_umbrella()')
        self.assertEqual(ast.unparse(self.TREE).count('_note_umbrella()'), 2)      # its definition, and this one


if __name__ == '__main__':
    unittest.main()
