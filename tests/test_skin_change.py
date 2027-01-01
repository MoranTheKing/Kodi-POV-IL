"""Another skin of the build is chosen (Wizard 0.5.115): everything it reads is laid out before it comes, and it is loaded once."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import kodi_command_for_tests
import povil_place_for_tests
from test_build_profiles import ARCHIVE, store
from test_provisioning_gate import _load_function

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
MS = ROOT / 'service.subtitles.kodipovilai'
FAVOURITES = ROOT / 'plugin.program.orderfavourites-hebrew/resources/lib/media_installer.py'
ONYX, FENTASTIC, ARCTIC, ESTUARY = 'skin.povil.onyx', 'skin.fentastic', 'skin.arctic.fuse.3', 'skin.estuary'


def load(name, path, modules):
    with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'dont_write_bytecode', True):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def settings(path):
    return {row.get('id').lower(): (row.get('type'), row.text or '') for row in ET.parse(path).getroot()}


class Kodi:
    """As much of Kodi as a change of skin asks for. `told` is what happened, in its order."""

    def __init__(self, test, skin=ONYX):
        raw = tempfile.TemporaryDirectory()
        test.addCleanup(raw.cleanup)
        self.root, self.skin, self.told, self.home, self.true = Path(raw.name), skin, [], {}, {'Window.IsActive(home)'}
        self.profile = self.root / 'userdata'
        self.profile.mkdir()
        self.refuses, self.moransubs = False, lambda more: 'ready'
        self.xbmc = types.SimpleNamespace(
            getSkinDir=lambda: self.skin, executebuiltin=self.do, getCondVisibility=lambda what: what in self.true,
            sleep=lambda ms: self.told.append('sleep %d' % ms), log=lambda *a: None, LOGWARNING=2, LOGINFO=1, LOGERROR=3,
            Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda s: False, abortRequested=lambda: False),
            executeJSONRPC=lambda q: '{"result": {}}')
        window = types.SimpleNamespace(getProperty=lambda k: self.home.get(k, ''), setProperty=self.home.__setitem__,
                                       clearProperty=lambda k: self.home.pop(k, None))
        self.gui = types.SimpleNamespace(Window=lambda n: window)
        self.vfs = types.SimpleNamespace(translatePath=self.place)
        self.child = types.SimpleNamespace(sync_active=lambda: self.told.append('child?') or False, seed_skin_flags=mock.Mock(),
                                           write_xml=_load_function(LIBS / 'child_profiles.py', 'write_xml', dict(os=os, ET=ET, tempfile=tempfile)))
        self.guard = types.SimpleNamespace(active_policy=lambda: None)
        libs = types.SimpleNamespace(
            profile_store=store, child_profiles=self.child, build_profiles=types.SimpleNamespace(install_login_hooks=lambda: self.told.append('hooks')),
            fentastic_widgets=types.SimpleNamespace(repair=lambda reload_skin: self.told.append('widgets')),
            host_patch_watch=types.SimpleNamespace(remember_skin=lambda skin: self.told.append('remember ' + skin)))
        self.modules = dict(povil_place_for_tests.modules(), xbmc=self.xbmc, xbmcgui=self.gui, xbmcvfs=self.vfs)
        self.modules.update({'resources.libs': libs, 'resources.libs.kodi_command': kodi_command_for_tests.of(self.xbmc)})
        self.modules['resources.libs.patches'].profile_age_guard = self.guard
        libs.kodi_command, libs.patches = self.modules['resources.libs.kodi_command'], self.modules['resources.libs.patches']
        libs.skin_keeper = load('skin_keeper_for_a_change', LIBS / 'skin_keeper.py', self.modules)
        self.build = load('build_skin_for_tests', LIBS / 'build_skin.py', self.modules)
        self.build.povil_place = types.SimpleNamespace(path=self.place)
        self.build.pictures_and_shortcuts = lambda coming=None: self.told.append('pictures %s' % coming) or True
        self.build.activate = self.activate
        self.libs = libs

    def place(self, path):
        if path.endswith('config.zip'):
            return str(ARCHIVE)
        return str(self.root / path.replace('special://profile/', 'userdata/').replace('special://home/', 'home/'))

    def do(self, command, wait=False):
        if command.startswith('RunScript(service.subtitles.kodipovilai'):
            key, more = re.search(r'request=(POVIL\.BuildSkin\.[0-9a-f]{32})(.*)\)$', command).groups()
            self.told.append('moransubs' + more)
            self.home[key] = self.moransubs(more)
        else:
            self.told.append(command)

    def activate(self, skin):
        self.told.append('LOAD ' + skin)
        if self.refuses:
            return False
        self.skin = skin
        path = self.profile / 'addon_data' / skin / 'settings.xml'
        if path.is_file():                          # (Kodi reads it now, and only now)
            self.true |= {'Skin.HasSetting(%s)' % row.get('id') for row in ET.parse(path).getroot() if row.text == 'true'}
        return True

    def switch(self, skin, begins=None):
        with mock.patch.dict(sys.modules, self.modules):
            return self.build.switch(skin, begins)


class OneLoading(unittest.TestCase):
    def test_everything_stands_before_the_skin_comes_and_it_is_loaded_once(self):
        for skin, made in ((FENTASTIC, ['widgets']), (ESTUARY, []), (ONYX, []), (ARCTIC, ['moransubs,skin=' + ARCTIC])):
            with self.subTest(skin=skin):
                kodi = Kodi(self, FENTASTIC if skin == ONYX else ONYX)
                self.assertTrue(kodi.switch(skin, lambda: kodi.told.append('window closed') or True))
                after = ['remember ' + skin, 'child?'] + (['moransubs,prepared=true'] if skin == ARCTIC else [])
                self.assertEqual(kodi.told, ['pictures ' + skin, 'hooks'] + made + ['window closed', 'LOAD ' + skin] + after)
                self.assertTrue((kodi.profile / 'addon_data/script.fentastic.helper/cpath_cache.db').is_file())

    def test_a_skin_that_is_here_already_is_mended_as_before(self):
        kodi = Kodi(self, FENTASTIC)
        self.assertTrue(kodi.switch(FENTASTIC))
        self.assertEqual(kodi.told, ['LOAD ' + FENTASTIC, 'remember ' + FENTASTIC, 'pictures None', 'hooks', 'child?', 'widgets',
                                     'ActivateWindow(home)', 'sleep 700', 'ReloadSkin()'])

    def test_whoever_changes_their_mind_keeps_what_they_had(self):
        kodi = Kodi(self)
        self.assertFalse(kodi.switch(FENTASTIC, lambda: False))
        self.assertEqual((kodi.skin, [t for t in kodi.told if t.startswith('LOAD')]), (ONYX, []))
        self.assertEqual((kodi.told[0], kodi.told[-1]), ('pictures ' + FENTASTIC, 'pictures ' + ONYX))       # (its shortcuts)

    def test_a_film_or_a_blocked_profile_changes_nothing(self):
        kodi = Kodi(self)
        kodi.true.add('Player.Playing')
        self.assertFalse(kodi.switch(FENTASTIC))
        kodi.true.remove('Player.Playing')
        kodi.guard.active_policy = lambda: {'blocked': True}
        self.assertFalse(kodi.switch(FENTASTIC))
        self.assertEqual(kodi.told, [])

    def test_a_childs_flag_the_skin_did_not_have_needs_a_second_loading(self):
        kodi = Kodi(self)
        kodi.child.sync_active = lambda: True
        self.assertTrue(kodi.switch(FENTASTIC))
        self.assertEqual(kodi.told[-2:], ['sleep 700', 'ReloadSkin()'])

    def test_the_home_is_opened_only_where_kodi_did_not(self):
        kodi = Kodi(self)
        self.assertTrue(kodi.switch(ESTUARY))
        self.assertNotIn('ActivateWindow(home)', kodi.told)
        kodi = Kodi(self)
        kodi.true.clear()
        self.assertTrue(kodi.switch(ESTUARY))
        self.assertEqual(kodi.told[-1], 'ActivateWindow(home)')

    def test_a_moransubs_that_does_not_know_the_question_works_after_the_skin_came(self):
        kodi = Kodi(self)
        kodi.moransubs = lambda more: 'ready' if 'prepared' in more else 'failed'
        self.assertTrue(kodi.switch(ARCTIC))
        self.assertEqual([t for t in kodi.told if t.startswith(('moransubs', 'LOAD'))],
                         ['moransubs,skin=' + ARCTIC, 'LOAD ' + ARCTIC, 'moransubs,prepared=true'])

    def test_a_missing_picture_does_not_keep_the_skin_away_but_a_missing_layout_does(self):
        kodi = Kodi(self)
        kodi.build.pictures_and_shortcuts = lambda coming=None: False
        self.assertTrue(kodi.switch(FENTASTIC))
        kodi = Kodi(self)
        kodi.build.prepare_layout = lambda coming=None: False
        self.assertFalse(kodi.switch(FENTASTIC))
        self.assertEqual(kodi.skin, ONYX)

    def test_kodi_saves_its_settings_without_a_word_to_the_skins_own_file(self):
        """Skin.SetBool has it written half a second later: right when Arctic Fuse 3 loads itself anew."""
        kodi = Kodi(self, ARCTIC)
        (kodi.profile / 'guisettings.xml').write_text('<settings><setting id="lookandfeel.skin">%s</setting></settings>' % ARCTIC)
        with mock.patch.dict(sys.modules, kodi.modules):
            self.assertTrue(kodi.build.persist_live_settings())
        self.assertEqual(kodi.told, ['Skin.Reset(POVIL.NothingToReset)'])
        for skin in (ONYX, FENTASTIC, ESTUARY):
            for path in (ROOT / skin).rglob('*.xml'):
                self.assertNotIn(b'NothingToReset', path.read_bytes())

    def test_a_busy_disk_is_waited_for(self):
        """Kodi 21 on a slow disk: the file was still being written when we looked, once, and a change that had worked ended with
        "it could not be completed"."""
        half, whole = '<settings><setting id="lookandfeel.sk', '<settings><setting id="lookandfeel.skin">%s</setting></settings>'
        for texts, saved, looks in (([half, whole % ONYX, whole % ARCTIC], True, 2), ([half], False, 15), ([None], False, 15)):
            with self.subTest(texts=texts):
                kodi, waits = Kodi(self, ARCTIC), []
                path = kodi.profile / 'guisettings.xml'

                def write(_seconds=0):
                    text = texts[min(len(waits), len(texts) - 1)]
                    path.write_text(text) if text else path.unlink(missing_ok=True)

                def wait(seconds):
                    waits.append(seconds)
                    write()
                    return False
                write()
                kodi.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=wait, abortRequested=lambda: False)
                with mock.patch.dict(sys.modules, kodi.modules):
                    self.assertIs(kodi.build.persist_live_settings(), saved)
                self.assertEqual(len(waits), looks)
                self.assertLessEqual(sum(waits), 3.1)


class EstuarysSidebar(unittest.TestCase):
    def setUp(self):
        self.kodi = Kodi(self)
        self.path = self.kodi.profile / 'addon_data' / ESTUARY / 'settings.xml'

    def told_later(self):
        """What the same Wizard would still say to an Estuary that reads this file."""
        rows = settings(self.path)
        self.kodi.skin = ESTUARY
        self.kodi.true = {'Skin.HasSetting(%s)' % name for name in (self.kodi.build.SIDEBAR_V1, self.kodi.build.SIDEBAR_V2)
                          if rows.get(name.lower(), ('', ''))[1] == 'true'}
        self.kodi.told.clear()
        with mock.patch.dict(sys.modules, self.kodi.modules):
            return self.kodi.build.prepare_active_skin_defaults(), [t for t in self.kodi.told if t.startswith('Skin.')]

    def test_it_reads_the_builds_sidebar_when_it_comes_the_first_time(self):
        self.assertTrue(self.kodi.switch(ESTUARY))
        rows = settings(self.path)
        for name in self.kodi.build.NO_PAGES + self.kodi.build.NO_LIBRARY:
            self.assertEqual(rows[name.lower()], ('bool', 'true'))
        for name in self.kodi.build.PAGES:
            self.assertEqual(rows[name.lower()], ('bool', 'false'))
        self.assertEqual(self.told_later(), (False, []))        # (it was loaded a third time for this)

    def test_what_the_viewer_chose_stays(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('<settings><setting id="povil.buildsidebarready" type="bool">true</setting>'
                             '<setting id="homemenunomusicbutton" type="bool">false</setting><setting id="Mine" type="string">x</setting></settings>')
        self.assertTrue(self.kodi.switch(ESTUARY))
        rows = settings(self.path)
        self.assertEqual((rows['homemenunomusicbutton'][1], rows['mine'][1], rows['homemenunomoviebutton'][1]), ('false', 'x', 'true'))
        before = self.path.read_bytes().replace(b'"HomeMenuNoMovieButton" type="bool">true', b'"HomeMenuNoMovieButton" type="bool">false')
        self.path.write_bytes(before)
        self.kodi.skin = ONYX
        self.assertTrue(self.kodi.switch(ESTUARY))
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_file_that_was_cut_begins_anew(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('<settings><setting id=')
        self.assertTrue(self.kodi.switch(ESTUARY))
        self.assertEqual(self.told_later(), (False, []))


class ACopyFromTheFirstMoment(unittest.TestCase):
    def setUp(self):
        self.kodi = Kodi(self)
        self.keeper = self.kodi.libs.skin_keeper
        self.copy = Path(self.keeper.copy_of(ARCTIC))

    def test_the_settings_laid_out_for_a_skin_are_kept_before_it_comes(self):
        self.assertTrue(self.kodi.switch(ARCTIC))
        path = Path(self.keeper.path_of(ARCTIC))
        self.assertEqual(self.copy.read_bytes(), path.read_bytes())
        self.assertTrue(self.keeper.whole(path))
        self.assertGreater(len(settings(path)), 20)             # (the build's own settings for it, and the mark)

    def test_a_better_copy_is_not_written_over(self):
        path = Path(self.keeper.path_of(ARCTIC))
        path.parent.mkdir(parents=True)
        self.copy.parent.mkdir(parents=True)
        good = '<settings><setting id="POVILKept" type="bool">true</setting><setting id="Mine" type="string">x</setting></settings>'
        self.copy.write_text(good)
        path.write_text('<settings><setting id="other" type="bool">false</setting></settings>')     # (Kodi had refused it)
        self.keeper.begin(ARCTIC)
        self.assertEqual((self.copy.read_text(), 'POVILKept' in path.read_text()), (good, False))
        for text in ('<settings', ''):
            path.write_text(text)
            self.keeper.begin(ARCTIC)
            self.assertEqual((self.copy.read_text(), path.read_text()), (good, text))


class TheWindow(unittest.TestCase):
    """wizard.py, change_skin(): one window from the yes to the new skin."""

    def run_it(self, skin=FENTASTIC, inside=True, here=True, brings=(), cancel_at=None, blocked=False, switch=None, now=ONYX, full=False, plays=0):
        told, state = [], {'skin': now, 'cancel': False, 'plays': plays}
        installer = types.SimpleNamespace(full=not full)        # (what an earlier one said does not count)
        window = types.SimpleNamespace(
            create=lambda head, text: told.append(text), close=lambda: told.append('closed'), iscanceled=lambda: state['cancel'],
            update=lambda percent, text: told.append((percent, text)))

        def playing(what):
            self.assertEqual(what, 'Player.Playing')
            state['plays'] -= 1
            return state['plays'] >= 0

        def bring(part, step=None):
            installer.full = full
            for number, share in enumerate(brings):
                state['cancel'] = state['cancel'] or number == cancel_at
                if not step(*share):
                    return False
            return bool(brings)

        def change(target, begins):
            if not begins():
                return False
            told.append('CHANGE ' + target)
            state['skin'] = target
            return True
        place = povil_place_for_tests.place()
        place.inside = lambda: inside
        libs = types.SimpleNamespace(
            build_profiles=types.SimpleNamespace(_wait_dialogs=lambda: told.append('no dialog?') or not blocked),
            headless_installer=types.SimpleNamespace(HeadlessInstaller=installer),
            patches=types.SimpleNamespace(povil_place=place),
            live_update=types.SimpleNamespace(PARTS=(FENTASTIC, ARCTIC, ESTUARY), here=lambda part: here, bring=bring))
        gui = types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(ok=lambda head, text: told.append('BOX ' + text)),
                                    DialogProgress=lambda: window, getCurrentWindowDialogId=lambda: 10100)
        fn = _load_function(LIBS / 'wizard.py', 'change_skin', dict(
            xbmcgui=gui, xbmc=types.SimpleNamespace(getSkinDir=lambda: state['skin'], getCondVisibility=playing, sleep=lambda ms: None, LOGWARNING=2, LOGERROR=3),
            CONFIG=types.SimpleNamespace(ADDONTITLE='x'),
            logging=types.SimpleNamespace(log=lambda *a, **k: None), ensure_onyx_installed=lambda: here,
            ensure_arctic_fuse_3_installed=lambda step: here or bring(ARCTIC, step),
            switch_skin_in_gui_settings=(lambda target, begins: switch(state, told, target, begins)) if switch else change))
        with mock.patch.dict(sys.modules, {'resources.libs': libs, 'resources.libs.patches': libs.patches}):
            fn(skin, 'השם')
        self.assertEqual(told.count('closed'), plays < 20)
        return told

    def test_a_skin_that_is_here_changes_at_once(self):
        for inside in (True, False):
            for skin in (FENTASTIC, ARCTIC, ESTUARY, ONYX):
                self.assertEqual(self.run_it(skin, inside), ['מכינים את השם…', (100, 'מכינים את השם…'), 'closed', 'no dialog?', 'CHANGE ' + skin])

    def test_the_download_is_shown_and_never_goes_backwards(self):
        for inside in (True, False):
            told = self.run_it(ARCTIC, inside, here=False, brings=[(0, 2), (.7, 2), (.9, 2), (0, 12), (3, 12), (11.5, 12), (12, 12)])
            percents = [row[0] for row in told if isinstance(row, tuple)]
            self.assertEqual(percents, sorted(percents))
            self.assertEqual((percents[-2:], told[-1]), ([99, 100], 'CHANGE ' + ARCTIC))

    def test_cancel_is_quiet_wherever_it_comes(self):
        for inside in (True, False):
            told = self.run_it(ARCTIC, inside, here=False, brings=[(0, 12), (1, 12), (2, 12)], cancel_at=1)
            self.assertEqual(told[-1], 'closed')

        def late(state, told, target, begins):
            state['cancel'] = True                  # (while the last things are laid out)
            return begins()
        self.assertEqual(self.run_it(switch=late)[-1], 'closed')

    def test_each_failure_says_what_to_do(self):
        for inside in (True, False):
            self.assertIn('בדקו את החיבור לאינטרנט', self.run_it(ARCTIC, inside, here=False)[-1])
            self.assertIn('אין מספיק מקום פנוי', self.run_it(ARCTIC, inside, here=False, full=True)[-1])
        self.assertIn('סגרו אותו', self.run_it(blocked=True)[-1])
        self.assertIn('לא הצלחנו להחליף', self.run_it(switch=lambda state, told, target, begins: False)[-1])

        def falls(state, told, target, begins):
            raise RuntimeError('x')
        self.assertIn('לא הצלחנו להחליף', self.run_it(switch=falls)[-1])

        def half(state, told, target, begins):      # the skin came, and something of it was not in order: the next start mends it
            begins()
            state['skin'] = target
            return False
        self.assertFalse([row for row in self.run_it(switch=half) if str(row).startswith('BOX')])

    def test_a_film_that_plays_is_told_before_anything_comes_down(self):
        self.assertEqual([row.split('\n')[0] for row in self.run_it(plays=99)], ['BOX משהו מתנגן עכשיו.'])
        self.assertEqual(self.run_it(plays=5)[-1], 'CHANGE ' + FENTASTIC)       # a trailer of the home that was just ending


class APartThatIsChosen(unittest.TestCase):
    """live_update.bring(): what a skin is made of, from the yes to where Kodi knows it."""
    PARTS = {FENTASTIC: (('script.fentastic.helper', FENTASTIC), ()), ARCTIC: (('repository.jurialmunkey',), (ARCTIC,))}

    def bring(self, part, step=None, provisions=True, known_after=0, error=None):
        """known_after: so many times Kodi says that it does not know it yet. Returns the answer, what was done, the seconds waited."""
        done, waited, here, asked = [], [0.], set(), [0]

        def provision(per_addon_timeout, ids, step):
            done.append('provision ' + ids[0])
            here.update(ids if provisions else ())
            return provisions

        def get(entry):
            done.append('get ' + entry['id'])
            if error:
                raise error

        def knows(what):
            asked[0] += 1
            return asked[0] > known_after and what in here
        updater = types.SimpleNamespace(_load_manifest=lambda: {'addons': {i: {'version': '1', 'sha256': 'AB', 'size': 1} for i in self.PARTS[part][0]}},
                                        post_install_provisioning=provision)
        self.installer = types.SimpleNamespace(full=None)
        libs = types.SimpleNamespace(build_skin=types.SimpleNamespace(enable_skin=lambda ident: ident in here),
                                     headless_installer=types.SimpleNamespace(HeadlessInstaller=self.installer, no_room=lambda e: e.errno == 28))
        fn = _load_function(LIBS / 'live_update.py', 'bring', dict(
            here=knows, PARTS=self.PARTS, povil_place=None, CONFIG=types.SimpleNamespace(PLUGIN_DATA='', ADDONS=''), get=get, in_use=lambda ident: '', os=os,
            coming_down=lambda path, size, tell: tell(.5) and None, hooks_in=lambda idents: done.append('hooks ' + ' '.join(idents)), first_files=lambda ident: done.append('first files'), say=lambda text, level=None: None,
            ESTUARY='skin.estuary', Stopped=type('Stopped', (Exception,), {}), staged=types.SimpleNamespace(activate_prepared=lambda to, ident, *more: here.add(ident)),
            xbmc=types.SimpleNamespace(executebuiltin=done.append, getCondVisibility=lambda what: False, LOGERROR=3, LOGWARNING=2, Monitor=lambda: types.SimpleNamespace(
                waitForAbort=lambda s: waited.__setitem__(0, waited[0] + s)))))
        with mock.patch.dict(sys.modules, {'resources.libs': libs, 'resources.libs.modular_updater': types.SimpleNamespace(ModularUpdater=lambda background: updater)}):
            return fn(part, step), done, waited[0]

    def test_it_comes_and_kodi_is_waited_for(self):
        for step in (None, lambda done, of: True):
            self.assertEqual(self.bring(FENTASTIC, step), (True, ['get script.fentastic.helper', 'get ' + FENTASTIC, 'UpdateLocalAddons'], 0))
            self.assertEqual(self.bring(FENTASTIC, step, known_after=5)[::2], (True, 2))
            self.assertEqual(self.bring(ARCTIC, step)[:2], (True, ['get repository.jurialmunkey', 'UpdateLocalAddons', 'first files', 'provision ' + ARCTIC, 'hooks ' + ARCTIC]))

    def test_whoever_looks_at_the_window_hears_at_once_that_it_did_not_come(self):
        self.assertEqual(self.bring(ARCTIC, lambda done, of: True, provisions=False)[::2], (False, 0))
        self.assertEqual(self.bring(ARCTIC, None, provisions=False)[::2], (False, 30))      # nobody waits here: as before

    def test_cancel_is_heard_while_kodi_looks_at_its_folder(self):
        for part in (FENTASTIC, ARCTIC):
            presses = iter([True] * 5 + [False] * 99)
            self.assertLess(self.bring(part, lambda done, of: next(presses), known_after=99)[2], 3)

    def test_a_full_device_is_told_as_one(self):
        for error, full in ((OSError(28, 'No space left on device'), True), (OSError(110, 'timed out'), False)):
            self.assertFalse(self.bring(FENTASTIC, lambda done, of: True, error=error)[0])
            self.assertIs(self.installer.full, full)


class Packages(unittest.TestCase):
    """headless_installer.py: what a chosen skin needs comes side by side, and its services are started."""

    def setUp(self):
        raw = tempfile.TemporaryDirectory()
        self.addCleanup(raw.cleanup)
        self.root = Path(raw.name)
        (self.root / 'addons').mkdir()
        (self.root / 'packages').mkdir()
        self.asked, self.usual, self.unpacked, self.breaks, self.known = [], [], [], set(), set()
        self.by_kodi, self.dead, self.full, self.rows = [], set(), set(), []
        xbmc = types.SimpleNamespace(executeJSONRPC=self.rpc, executebuiltin=self.do, sleep=lambda ms: None, log=lambda *a: None, LOGINFO=1, LOGWARNING=2, LOGERROR=3,
                                     getCondVisibility=lambda what: what[17:-1] in self.known,
                                     Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda s: threading.Event().wait(min(s, .02))))
        config = types.SimpleNamespace(ADDONS=str(self.root / 'addons'), PACKAGES=str(self.root / 'packages'), USER_AGENT='x', DATABASE='')
        tools = types.SimpleNamespace(remove_file=lambda p: os.path.exists(p) and os.remove(p), ensure_folders=lambda p: None,
                                      remove_folder=lambda p: shutil.rmtree(p, ignore_errors=True))
        common = types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda *a, **k: None), tools=tools)
        this = self

        class Downloader:
            def __init__(self, **_):
                pass

            def download(self, url, path):
                this.usual.append(url.split('/')[-2])
                Path(path).write_bytes(this.package(url))
        extract = types.SimpleNamespace(all=lambda path, to, **k: self.unpack(path, to), all_with_progress=lambda path, to, bar, *more: (bar.update(50, ''), self.unpack(path, to))[1])
        libs = types.SimpleNamespace(common=common, extract=extract, db=types.SimpleNamespace(addon_database=lambda *a: self.rows.append(a[:2]), latest_db=lambda name: name),
                                     addon_origins=types.SimpleNamespace(register=lambda *a, **k: None))
        modules = {'xbmc': xbmc, 'xbmcvfs': types.SimpleNamespace(File=self.kodis_reader), 'resources.libs': libs, 'resources.libs.common': common,
                   'resources.libs.common.config': types.SimpleNamespace(CONFIG=config), 'resources.libs.downloader': types.SimpleNamespace(Downloader=Downloader)}
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.module = load('headless_for_tests', LIBS / 'headless_installer.py', {})
        self.installer = self.module.HeadlessInstaller()
        self.needs = {'one': [], 'two': ['one'], 'three': ['two'], 'four': [], 'skin': ['three', 'four']}
        self.installer.index = {name: dict(version='1', requires=needs, datadir='https://x/') for name, needs in self.needs.items()}
        self.installer.load_index = lambda wanted: None
        self.installer._installed = lambda ident: ident in self.known
        web = types.SimpleNamespace(get=self.get, head=lambda url, **_: types.SimpleNamespace(headers={'content-length': str(len(self.package(url)))}))
        patcher = mock.patch.dict(sys.modules, {'requests': web})
        patcher.start()
        self.addCleanup(patcher.stop)

    def package(self, url):
        name = url.split('/')[-2]
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr(name + '/addon.xml', '<addon id="%s">%s</addon>' % (name, '<extension point="xbmc.service" library="s.py"/>' if name == 'two' else ''))
        return out.getvalue()

    def get(self, url, **_):
        name, body = url.split('/')[-2], self.package(url)
        if name in self.breaks:
            body = body[:-9]                # (the line was cut)
        answer = types.SimpleNamespace(headers={'content-length': str(len(self.package(url)))}, raise_for_status=lambda: None, iter_content=lambda n: [body[:50], body[50:]])
        return mock.MagicMock(__enter__=lambda s: answer, __exit__=lambda *a: False)

    def kodis_reader(self, url):
        name = url.split('/')[-2]
        self.by_kodi.append(name)
        body = io.BytesIO(b'' if name in self.dead else self.package(url))
        return types.SimpleNamespace(size=lambda: -1 if name in self.dead else len(body.getvalue()), readBytes=lambda n: bytearray(body.read(n)), close=lambda: None)

    def unpack(self, path, to):
        with zipfile.ZipFile(path) as z:
            z.extractall(to)
            name = z.namelist()[0].split('/')[0]
        if name in self.full:
            return 100, 3, '[COLOR x]Error:[/COLOR] [Errno 28] No space left on device'
        self.unpacked.append(name)
        return 100, 0, ''

    def do(self, command):
        if command == 'UpdateLocalAddons':      # to Kodi every folder with an addon.xml is an add-on
            self.known.update(path.parent.name for path in (self.root / 'addons').glob('*/addon.xml'))

    def on_the_disk(self):
        for thread in threading.enumerate():
            if thread.name.startswith('POVIL'):
                thread.join(5)
        self.assertFalse((self.root / '.povil-new').exists())
        self.assertEqual(list((self.root / 'packages').iterdir()), [])
        return {path.name for path in (self.root / 'addons').iterdir()}

    def rpc(self, question):
        question = json.loads(question)
        ident = question['params']['addonid']
        self.asked.append((question['method'].split('.')[-1], ident, question['params'].get('enabled')))
        return json.dumps({'result': 'OK'} if ident in self.known else {'error': {}})

    def test_they_come_side_by_side_and_in_their_order(self):
        steps = []
        self.installer.step = lambda done, of: steps.append(done / of)
        self.assertEqual(self.installer.install(['skin']), (sorted(self.needs), []))
        self.assertEqual((self.usual, self.unpacked[-1], len(self.unpacked)), ([], 'skin', 5))
        self.assertLess(self.unpacked.index('one'), self.unpacked.index('two'))
        self.assertEqual(steps, sorted(steps))
        self.assertTrue(0 <= steps[0] and .9 < steps[-1] <= 1, steps)
        self.assertEqual(self.installer.ahead.share(), 1)
        self.assertEqual(list((self.root / 'packages').iterdir()), [])

    def test_a_package_that_was_cut_is_fetched_once_more_through_kodi(self):
        self.breaks = {'three'}
        self.installer.step = lambda done, of: True
        self.assertEqual(self.installer.install(['skin'])[1], [])
        self.assertEqual((self.by_kodi, self.usual, self.on_the_disk()), (['three'], [], set(self.needs)))
        self.assertEqual(self.rows, [(sorted(self.needs), 1)])

    def test_one_that_does_not_come_ends_it_and_what_came_waits_switched_off(self):
        self.breaks = self.dead = {'three'}
        self.installer.step = lambda done, of: True
        self.assertEqual(self.installer.install(['skin']), ([], ['skin']))
        self.assertTrue(self.installer.broken)
        self.assertFalse(self.module.HeadlessInstaller.full)
        self.assertEqual((self.on_the_disk(), self.rows, self.usual), ({'one', 'two'}, [(['one', 'two'], 0)], []))
        self.assertFalse([row for row in self.asked if row[0] == 'SetAddonEnabled'])
        self.breaks = self.dead = set()                         # the line is back: only the rest comes now
        again = self.module.HeadlessInstaller()
        again.index, again.load_index, again._installed, again.step = self.installer.index, lambda wanted: None, self.installer._installed, self.installer.step
        self.assertEqual(again.install(['skin']), (['four', 'skin', 'three'], []))
        self.assertEqual((self.unpacked, self.on_the_disk()), (['one', 'two', 'three', 'four', 'skin'], set(self.needs)))

    def test_a_full_device_is_told_and_no_half_add_on_stays(self):
        self.full = {'two'}
        self.installer.step = lambda done, of: True
        self.assertEqual(self.installer.install(['skin']), ([], ['skin']))
        self.assertEqual((self.on_the_disk(), self.installer.broken, self.module.HeadlessInstaller.full), ({'one'}, True, True))
        # while it comes down, too: nobody tries a second time then
        self.setUp()
        self.installer.step = lambda done, of: True
        with mock.patch.object(self.module.Ahead, 'lay', side_effect=OSError(28, 'No space left on device')):
            self.assertEqual(self.installer.install(['skin']), ([], ['skin']))
        self.assertEqual((self.on_the_disk(), self.by_kodi, self.module.HeadlessInstaller.full), (set(), [], True))
        # and a first installation does not take half of one for a whole one either
        self.setUp()
        self.full = {'two'}
        self.assertEqual(self.installer.install(['skin']), (['four', 'one'], ['skin']))
        self.assertEqual((self.on_the_disk(), self.module.HeadlessInstaller.full), ({'one', 'four'}, False))

    def an_addon(self, ident, needs=''):
        (self.root / 'addons' / ident).mkdir()
        (self.root / 'addons' / ident / 'addon.xml').write_text('<addon id="%s"><requires>%s</requires></addon>' % (ident, needs), encoding='utf-8')
        self.known.add(ident)

    def test_without_certifi_kodi_itself_brings_the_packages(self):
        """1 Jan 2027: no certifi, so no "requests", so no downloader, and not one package came: with no word in the log."""
        self.module.Downloader, asked = None, []

        def copy(url, path):
            asked.append(url)
            return 'two' not in url and bool(Path(path).write_bytes(self.package(url)))
        self.module.xbmcvfs = types.SimpleNamespace(copy=copy)
        self.assertEqual([sorted(names) for names in self.installer.install(['one', 'four', 'two'])], [['four', 'one'], ['two']])
        self.assertEqual((len(asked), self.usual), (3, []))
        self.assertEqual(self.on_the_disk(), {'one', 'four'})

    def test_modules_that_are_gone_are_found(self):
        self.module.CONFIG.PLUGIN_DATA = str(self.root)
        self.module.xbmc.getCondVisibility = lambda what: what.split('(')[1][:-1] in self.known
        one = '<import addon="%s" version="1.0"%s/>'
        self.an_addon('script.module.requests', one % ('script.module.certifi', '') + one % ('script.module.six', ''))
        self.an_addon('script.module.six', one % ('xbmc.python', ''))
        self.an_addon('plugin.video.a', one % ('script.module.extra', ' optional="true"') + one % ('plugin.video.b', '')
                      + '<!-- ' + one % ('script.module.old', '') + ' -->' + one % ('script.module.inside', ''))
        self.an_addon('plugin.video.off', one % ('script.module.never', ''))
        self.known.discard('plugin.video.off')
        self.known.add('script.module.inside')                  # Kodi's own folder has it
        self.assertEqual(self.module.lost_modules(), ['script.module.certifi'])
        self.assertEqual(self.module.lost_modules(), [], 'not at every start, where nobody has it')
        self.assertEqual(self.module.lost_modules(again=-1), ['script.module.certifi'])
        self.an_addon('script.module.certifi')
        self.assertEqual(self.module.lost_modules(again=-1), [])

    def test_to_its_place_in_one_step(self):
        real, refused = os.replace, []

        def scanner(times):
            def replace(a, b):
                refused.append(a)
                if len(refused) <= times:
                    raise PermissionError(13, 'somebody reads in it')
                return real(a, b)
            return replace
        for before in (False, True):
            for times in (0, 3, 99):
                new, place, old = (self.root / name for name in ('new', 'place', 'old'))
                new.mkdir()
                (new / 'addon.xml').write_text('new')
                if before:
                    place.mkdir()
                    (place / 'addon.xml').write_text('old')
                refused.clear()
                stays = before and times == 99          # (never over what stands there)
                with mock.patch.object(self.module.os, 'replace', scanner(times)):
                    with self.assertRaises(OSError) if stays else contextlib.nullcontext():
                        self.module._to_its_place(str(new), str(place), str(old))
                self.assertEqual((place / 'addon.xml').read_text(), 'old' if stays else 'new')
                for path in (new, place, old):
                    shutil.rmtree(path, ignore_errors=True)
        for before, which in ((False, 'new'), (True, 'new'), (True, 'place')):      # no room for the copy either, or the old one stays where it is
            new.mkdir()
            refused.clear()
            if before:
                place.mkdir()
                (place / 'addon.xml').write_text('old')
            took = lambda a, b: real(a, b) if Path(a).name != which else refused.append(a) or (_ for _ in ()).throw(PermissionError(13, 'x'))
            with mock.patch.object(self.module.os, 'replace', took), mock.patch.object(self.module.shutil, 'copytree', side_effect=OSError(28, 'x')) as copied:
                with self.assertRaises(OSError):
                    self.module._to_its_place(str(new), str(place), str(old))
            self.assertEqual((len(refused), place.exists(), old.exists(), copied.called), (10, before, False, which == 'new'))
            if before:
                self.assertEqual((place / 'addon.xml').read_text(), 'old')
                shutil.rmtree(place)
            shutil.rmtree(new)

    def test_a_reader_of_a_try_that_was_cancelled_touches_nothing_of_the_next_one(self):
        first, second = self.module.HeadlessInstaller(), self.module.HeadlessInstaller()
        names = {i._package('skin') for i in (first, second)}
        self.assertEqual(len(names), 2)
        for name in names:                      # (storage_guard.py clears both kinds when they are old)
            self.assertRegex(Path(name).name, r'^skin_[0-9a-f]{6}_provision\.zip$')

    def test_two_that_unpack_at_the_same_time_do_not_meet(self):
        other = self.root / '.povil-new' / 'abcdef' / 'good'        # what the build itself is bringing back right now, half of it
        other.mkdir(parents=True)
        (other / 'addon.xml').write_text('half')
        (self.root / 'addons' / 'good').mkdir(parents=True)
        (self.root / 'addons' / 'good' / 'addon.xml').write_text('whole')
        self.installer.step = lambda done, of: True
        self.assertEqual(self.installer.install(['skin'])[1], [])
        self.assertEqual((self.root / 'addons' / 'good' / 'addon.xml').read_text(), 'whole')
        self.assertEqual([str(p.relative_to(self.root / '.povil-new')).replace('\\', '/') for p in sorted((self.root / '.povil-new').rglob('*'))],
                         ['abcdef', 'abcdef/good', 'abcdef/good/addon.xml'])

    def test_cancel_is_heard_while_a_package_is_unpacked_and_while_the_lists_are_read(self):
        half = []
        self.installer.step = lambda done, of: not half
        with mock.patch.object(self, 'unpack', lambda path, to: self.fail('it went on')):
            with mock.patch.object(self.module.Share, 'update', autospec=True, side_effect=lambda share, percent, *_: half.append(1) or share.tell(.5) is False and (_ for _ in ()).throw(self.module.Stopped())):
                self.assertEqual(self.installer.install(['skin']), ([], []))
        self.assertEqual((self.on_the_disk(), self.installer.broken), (set(), False))
        self.setUp()
        with self.assertRaises(self.module.Stopped):
            self.module.Share(lambda share: False).update(50, '')
        never = threading.Event()
        self.addCleanup(never.set)
        self.installer.load_index, self.installer.step = lambda wanted: never.wait(9), lambda done, of: False
        began = time.monotonic()
        self.assertEqual(self.installer.install(['skin']), ([], []))
        self.assertLess(time.monotonic() - began, 3)

    def test_a_line_that_is_silent_is_asked_once(self):
        """A list was asked for six times, one after the other, on a line that let everybody wait: 56 seconds until the word."""
        for patience, step, asked_for in ((13, lambda done, of: True, ['j1']), (13, None, ['j1', 'j2', 'o']), (1, lambda done, of: True, ['j1', 'j2'])):
            installer, asked, clock = self.module.HeadlessInstaller(), [], [0.]
            installer._iter_installed_repos = lambda: [('repository.other', [('o', '')]), ('repository.jurialmunkey', [('j1', ''), ('j2', '')])]
            installer._fetch_text, installer.step = lambda url: asked.append(url) or clock.__setitem__(0, clock[0] + patience), step
            with mock.patch.dict(sys.modules, time=types.SimpleNamespace(time=lambda: clock[0])):
                installer.load_index([ARCTIC])
            self.assertEqual((asked, installer.broken), (asked_for, step is not None))
        # and one list has two readers, a third only where they were quick to say no
        for patience, step, opened in ((6, lambda done, of: True, 0), (1, lambda done, of: True, 1), (6, None, 2)):
            installer, clock, asked = self.module.HeadlessInstaller(), [0.], []
            installer.step = step
            waits = lambda *a, **k: clock.__setitem__(0, clock[0] + patience) or (_ for _ in ()).throw(OSError('timed out'))
            with mock.patch.dict(sys.modules, time=types.SimpleNamespace(time=lambda: clock[0], sleep=lambda s: None)), \
                    mock.patch('urllib.request.build_opener', waits), mock.patch.object(self.module, 'xbmcvfs', types.SimpleNamespace(File=waits)), \
                    mock.patch.object(self.module, 'tools', types.SimpleNamespace(open_url=asked.append)):
                self.assertFalse(installer._fetch_text('https://x/addons.xml'))
            self.assertEqual(len(asked), opened)
        # and none of them begins once nobody wants it
        installer, asked = self.module.HeadlessInstaller(), []

        def first(url):
            installer.unwanted = True
            raise OSError('timed out')
        with mock.patch('urllib.request.build_opener', asked.append), mock.patch.object(self.module, 'xbmcvfs', types.SimpleNamespace(File=first)), \
                mock.patch.object(self.module, 'tools', types.SimpleNamespace(open_url=asked.append)):
            self.assertFalse(installer._fetch_text('https://x/addons.xml'))
        self.assertEqual(asked, [])

    def test_a_repository_that_does_not_answer(self):
        for step, asked_for in ((lambda done, of: True, ['j1', 'j2']), (None, ['j1', 'j2', 'x', 'o'])):
            installer, asked = self.module.HeadlessInstaller(), []
            installer._iter_installed_repos = lambda: [('repository.other', [('o', '')]), ('repository.jurialmunkey', [('j1', ''), ('j2', '')]), ('repository.xbmc.org', [('x', '')])]
            installer._fetch_text, installer.step = asked.append, step
            self.assertEqual(installer.install([ARCTIC]), ([], [ARCTIC]))
            self.assertEqual((asked, installer.broken), (asked_for, step is not None))

    def test_not_wanted_any_more(self):
        # after two of the five: nothing that came until then stays, but for what was there before (switched off)
        for before in (set(), {'one'}):
            for ident in before:
                (self.root / 'addons' / ident).mkdir(parents=True)
            self.installer._tell = lambda place, of: len(self.unpacked) < 2 or setattr(self.installer, 'unwanted', True) is not None
            self.installer.step = lambda done, of: True
            self.assertEqual((self.installer.install(['skin']), self.usual), (([], []), []))     # (Kodi's own installer does not ask either)
            self.assertEqual((len(self.unpacked), {p.name for p in (self.root / 'addons').iterdir()}), (2, before))
            self.setUp()
        # in the middle of a package that takes long, too
        self.setUp()
        never = threading.Event()
        self.installer.step = lambda done, of: not never.wait(.3)
        with mock.patch.object(self.module.Ahead, 'work', lambda ahead: None):
            threading.Timer(.5, never.set).start()
            self.assertEqual((self.installer.install(['skin']), self.usual), (([], []), []))

    def test_a_first_installation_goes_its_usual_way(self):
        self.assertEqual(self.installer.install(['skin'])[1], [])
        self.assertEqual((sorted(self.usual), self.installer.ahead), (sorted(self.needs), None))

    def test_only_what_has_a_service_is_switched_off_and_on(self):
        self.installer.install(['skin'])
        self.asked.clear()
        self.assertEqual(self.module.start_services(['one', 'two', 'skin', 'not here']), ['two'])
        self.assertEqual(self.asked, [('SetAddonEnabled', 'two', False), ('SetAddonEnabled', 'two', True)])

    def test_services_are_started_for_what_somebody_chose_only(self):
        source = (LIBS / 'modular_updater.py').read_text('utf-8')
        body = source[source.index('def post_install_provisioning'):source.index('def ', source.index('def post_install_provisioning') + 9)]
        self.assertIn('if ids is not None:\n                start_services(installed)', body.replace('\r\n', '\n'))


class ArcticUnseen(unittest.TestCase):
    """MoranSubs' af3_home_patcher.py lays out Arctic Fuse 3's rows and Hebrew while another skin is on the screen."""

    def setUp(self):
        self.kodi = Kodi(self)
        place = self.kodi.place
        self.kodi.vfs.translatePath = lambda path: place(path.replace('special://home/addons/', 'home/addons/'))
        self.kodi.vfs.exists = lambda path: os.path.exists(self.kodi.vfs.translatePath(path))
        self.kodi.vfs.mkdirs = lambda path: os.makedirs(self.kodi.vfs.translatePath(path), exist_ok=True) or True
        self.kodi.vfs.File = lambda path, mode='r': open(self.kodi.vfs.translatePath(path), mode, encoding='utf-8')
        self.others = []
        lib = types.SimpleNamespace(**{name: types.SimpleNamespace(ensure_patched=lambda name=name: self.others.append(name))
                                       for name in ('af3_dialog_subtitles_patcher', 'af3_osd_tap_close_patcher')})
        self.modules = {'xbmc': self.kodi.xbmc, 'xbmcvfs': self.kodi.vfs, 'xbmcgui': self.kodi.gui, 'xbmcaddon': types.SimpleNamespace(),
                        'resources': types.SimpleNamespace(lib=lib), 'resources.lib': lib}
        self.modules.update({'resources.lib.' + name: value for name, value in vars(lib).items()})
        self.home = load('af3_unseen', MS / 'resources/lib/af3_home_patcher.py', self.modules)
        self.status, self.home.ensure_patched = 'patched', lambda: self.status
        self.home._seed_af3_empty_submenus = lambda: self.others.append('submenus')
        self.nodes = Path(self.kodi.vfs.translatePath(self.home.AF3_NODES))
        self.nodes.mkdir(parents=True)
        self.xml = Path(self.kodi.vfs.translatePath(self.home.AF3_XML_DIR))
        self.xml.mkdir(parents=True)
        self.path = self.kodi.profile / 'addon_data' / ARCTIC / 'settings.xml'
        self.path.parent.mkdir(parents=True)
        with zipfile.ZipFile(ARCHIVE) as config:
            self.path.write_bytes(config.read('addon_data/skin.arctic.fuse.3/settings.xml'))

    def call(self, name, *args):
        with mock.patch.dict(sys.modules, self.modules):
            return getattr(self.home, name)(*args)

    def test_it_is_told_through_its_file_and_builds_its_rows_itself(self):
        before = settings(self.path)
        self.assertTrue(self.call('prepare_unseen'))
        after = settings(self.path)
        self.assertEqual(self.kodi.told, [])                    # no Skin.* command: they would go to the skin on the screen
        self.assertEqual(self.others, ['af3_dialog_subtitles_patcher', 'af3_osd_tap_close_patcher', 'submenus'])
        self.assertRegex(after['shortcuts.rebuilddatetime'][1], '^%s-[0-9]+$' % re.escape(self.home.PATCH_VERSION))
        for name in ('tmdbhelper.service', 'widgets.enableshowmore', 'textboxes.disablefakebox'):
            self.assertEqual(after[name], ('bool', 'true'))
        self.assertEqual(set(before) - set(after), set())
        self.assertTrue(self.call('was_prepared'))
        self.assertTrue(all((self.nodes / name).is_file() for name in ('.pov_home_version', '.pov_layout_seeded', '.pov_spotlight_seeded')))

    def test_what_is_told_through_the_file_is_what_the_commands_say(self):
        commands = self.home._RUNTIME_COMMANDS + self.home._LAYOUT_COMMANDS + self.home._SPOTLIGHT_COMMANDS
        for command in commands:
            self.assertTrue(command.startswith('ClearProperty(') or self.home._SKIN_COMMAND.match(command), command)
        self.call('_tell_the_file', ['Skin.SetString(A,a,b (c))', 'Skin.SetBool(b)', 'Skin.Reset(Widgets.EnableShowMore)', 'Skin.Reset(NobodyKnows)', 'ClearProperty(x,Home)'])
        rows = settings(self.path)
        self.assertEqual((rows['a'], rows['b'], rows['widgets.enableshowmore'][1]), (('string', 'a,b (c)'), ('bool', 'true'), 'false'))
        self.assertNotIn('nobodyknows', rows)

    def test_what_the_viewer_arranged_stays(self):
        (self.nodes / '.pov_home_version').write_text('an older one')
        text = self.path.read_text('utf-8')
        self.path.write_text(re.sub(r'(<setting id="[^"]*spotlight[^"]*" type="string">)[^<]*', r'\1mine', text, flags=re.I), 'utf-8')
        mine = {name: value for name, value in settings(self.path).items() if value[1] == 'mine'}
        self.assertTrue(mine)
        self.assertTrue(self.call('prepare_unseen'))
        after = settings(self.path)
        self.assertEqual({name: after[name] for name in mine}, mine)

    def test_nothing_new_is_nothing_to_build(self):
        self.status = 'already_patched'
        before = self.path.read_bytes()
        self.assertTrue(self.call('prepare_unseen'))
        self.assertEqual(self.path.read_bytes(), before)

    def test_not_while_it_is_on_the_screen_and_not_without_it(self):
        for self.status in ('no_af3', 'write_failed', 'patched_rebuilt'):
            self.assertFalse(self.call('prepare_unseen'))
        self.status, self.kodi.skin = 'patched', ARCTIC
        self.assertFalse(self.call('prepare_unseen'))
        self.assertFalse(self.call('was_prepared'))

    def test_the_rows_are_looked_for_and_only_then_forced(self):
        self.assertTrue(self.call('prepare_unseen'))
        self.kodi.skin, forced = ARCTIC, []
        self.home._rebuild_af3_shortcuts = lambda: forced.append(1) or True
        old = self.xml / 'script-skinvariables-generator-includes-a.xml'
        old.write_text('plugin.video.pov')
        os.utime(old, (1e9, 1e9))                               # from before
        (self.xml / 'script-skinvariables-generator-includes-b.xml').write_text('its own rows')
        self.assertTrue(self.call('rows_stand', 2))
        self.assertEqual(forced, [1])
        (self.xml / 'script-skinvariables-generator-includes-c.xml').write_text('plugin://plugin.video.pov/')
        self.assertTrue(self.call('rows_stand', 2))
        self.assertEqual(forced, [1])
        old.unlink()
        for path in self.xml.iterdir():
            path.unlink()
        self.kodi.skin = ONYX                                   # they have already gone on to another skin
        self.assertFalse(self.call('rows_stand', 2))
        self.assertEqual(forced, [1])

    def test_the_question_of_the_wizard(self):
        asked, state = [], {}
        lib = types.SimpleNamespace(af3_home_patcher=types.SimpleNamespace(
            prepare_unseen=lambda: asked.append('unseen') or True, was_prepared=lambda: state['prepared'],
            rows_stand=lambda: asked.append('stand') or True, ensure_patched=lambda: asked.append('patched') or 'already_patched'))
        key = 'POVIL.BuildSkin.' + '0' * 32
        fn = _load_function(MS / 'default.py', '_handle_prepare_build_skin', dict(xbmc=self.kodi.xbmc, xbmcgui=self.kodi.gui))
        for skin, more, prepared, done, answer in (
                (ONYX, {'skin': ARCTIC}, False, ['unseen'], 'ready'), (ONYX, {}, False, [], 'failed'), (ONYX, {'skin': FENTASTIC}, False, [], 'failed'),
                (ARCTIC, {'prepared': 'true'}, True, ['stand'], 'ready'), (ARCTIC, {'prepared': 'true'}, False, ['patched'], 'ready'),
                (ARCTIC, {}, True, ['patched'], 'ready')):
            asked.clear()
            self.kodi.skin, state['prepared'] = skin, prepared
            with mock.patch.dict(sys.modules, {'resources': types.SimpleNamespace(lib=lib), 'resources.lib': lib}):
                fn(dict(more, request=key))
            self.assertEqual((asked, self.kodi.home[key]), (done, answer))


class PicturesAndShortcuts(unittest.TestCase):
    """The favourites add-on goes by the skin that is about to come."""

    def test_onyxs_own_first_picture_gives_way_to_the_builds(self):
        media = load('media_for_a_change', FAVOURITES, {})
        media.xbmcvfs = types.SimpleNamespace(exists=lambda path: path.endswith('povil-inside.json'))
        with tempfile.TemporaryDirectory() as raw:
            hung = Path(raw) / 'splash.jpg'
            hung.write_bytes(b'\xff\xd8\xff\xfe\x00\x18povil:home 0123abcd\x00 the home')
            media.xbmc = types.SimpleNamespace(getSkinDir=lambda: ONYX, getCondVisibility=lambda what: True)
            for skin, stays in ((None, True), (ONYX, True), (FENTASTIC, False), (ARCTIC, False)):
                self.assertEqual(bool(media._hung_by_the_skin('splash.jpg', str(hung), skin)), stays, skin)

    def test_the_wizard_names_the_skin_only_to_one_that_knows_the_question(self):
        kodi = Kodi(self)
        fn = _load_function(LIBS / 'build_skin.py', 'pictures_and_shortcuts', dict(importlib=importlib))
        path = kodi.root / 'media_installer.py'
        fn.__globals__['povil_place'] = types.SimpleNamespace(path=lambda _: str(path))
        with mock.patch.object(sys, 'dont_write_bytecode', True):
            path.write_text('def for_a_skin(skin): return skin\ndef install_and_verify_global_media_assets(): return "here"')
            self.assertEqual((fn(FENTASTIC), fn()), (FENTASTIC, 'here'))
            path.write_text('# an older one, of another length\ndef install_and_verify_global_media_assets(): return "old"')
            self.assertEqual((fn(FENTASTIC), fn()), ('old', 'old'))
        self.assertIn('def for_a_skin(skin):', FAVOURITES.read_text('utf-8'))


class TileOfTheLastUpdates(unittest.TestCase):
    """Its picture stood in a folder that nobody has who installed the build since its add-ons came one by one."""

    def mend(self, folder, before):
        name = ROOT / 'service.subtitles.kodipovilai/resources/lib/recent_updates_tile_patcher.py'
        tile = load('recent_updates_tile', name, {'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: str(folder / path.split('://')[1]))})
        path = folder / 'favourites.xml'
        path.write_text(before(tile), 'utf-8')
        tile._give_it_its_picture(str(path), path.read_text('utf-8'))
        return tile, path.read_text('utf-8')

    def test_it_has_a_picture_that_exists(self):
        with tempfile.TemporaryDirectory() as raw:
            tile, text = self.mend(Path(raw), lambda tile: '<favourites>' + tile.TILE + '</favourites>')
            self.assertEqual(text, '<favourites>' + tile.TILE + '</favourites>')
            self.assertTrue((ROOT / 'plugin.program.orderfavourites-hebrew/resources/media' / tile.TILE_THUMB[len('special://home/media/'):]).is_file())
            self.assertIn('thumb="%s"' % tile.TILE_THUMB, (ROOT / 'tools/kodi22/favourites.xml').read_text('utf-8'))

    def test_a_tile_without_one_gets_it_and_nothing_else_changes(self):
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            old = lambda tile: ('<favourites>\n    <favourite name="Mine" thumb="%s">RunAddon("x")</favourite>\n%s</favourites>'
                                % (tile.OLD_THUMB, tile.TILE.replace(tile.TILE_THUMB, tile.OLD_THUMB)))
            tile, text = self.mend(folder, old)
            self.assertEqual(text, old(tile).replace(tile.OLD_THUMB, tile.TILE_THUMB).replace(tile.TILE_THUMB, tile.OLD_THUMB, 1))
            # the build from before has the old folder: its tile is as it was
            picture = folder / tile.OLD_THUMB.split('://')[1]
            picture.parent.mkdir(parents=True)
            picture.write_bytes(b'png')
            self.assertEqual(self.mend(folder, old)[1], old(tile))


class ArcticsTools(unittest.TestCase):
    """The row of tools in Arctic Fuse 3's home: every button there wore the same logo, and one had a picture that does not exist."""
    PICTURES = ROOT / 'plugin.program.orderfavourites-hebrew/resources/media'

    def setUp(self):
        import ast
        tree = ast.parse((LIBS / 'wizard.py').read_text('utf-8'))
        node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'AF3_TOOLS')
        scope = {'povil_place': types.SimpleNamespace(special=lambda path: path)}
        exec(compile(ast.Module([node], []), 'wizard.py', 'exec'), scope)
        self.tools = scope['AF3_TOOLS']

    def test_every_button_has_a_picture_of_its_own_that_exists(self):
        pictures = [tool['icon'] for tool in self.tools]
        self.assertEqual(len(set(pictures)), len(pictures), 'no two buttons look the same')
        for picture in pictures:
            if picture.startswith('special://home/media/'):
                self.assertTrue((self.PICTURES / picture[len('special://home/media/'):]).is_file(), picture)
            elif picture.startswith('special://home/addons/'):
                self.assertTrue((ROOT / picture[len('special://home/addons/'):]).is_file(), picture)
            else:           # (the skin's own, looked up in 3.8.8, and one that Kodi's every skin has)
                self.assertIn(picture, {'special://skin/extras/icons/%s.png' % name for name in ('arrows-rotate', 'settings', 'power')} | {'DefaultUser.png'})

    def test_the_wide_cards_show_it(self):
        shown = []

        def item(label):
            return types.SimpleNamespace(setArt=lambda art: shown.append((label, art)), setProperty=lambda *a: None)
        listed = mock.Mock()
        menu = _load_function(LIBS / 'wizard.py', 'af3_tools_menu', dict(
            sys=types.SimpleNamespace(argv=['plugin://x', '7']), AF3_TOOLS=self.tools, xbmcgui=types.SimpleNamespace(ListItem=item),
            xbmcplugin=listed, _plugin_url=lambda action, **more: more['tool']))
        menu()
        self.assertEqual([(label, set(art.values())) for label, art in shown], [(tool['label'], {tool['icon']}) for tool in self.tools])
        self.assertTrue(all('landscape' in art for _label, art in shown), 'without it a wide card shows the background')
        self.assertEqual([row[0] for row in listed.addDirectoryItems.call_args.args[1]], [tool['id'] for tool in self.tools])


class PicturesOfPovsFolders(unittest.TestCase):
    def test_a_name_without_an_ending_gets_one(self):
        """The build's own folders in POV name its pictures "player": a plain folder stood in their place."""
        import ast
        import textwrap
        tree = ast.parse((LIBS / 'patches/patches_config.py').read_text('utf-8'))
        config = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == 'PATCH_CONFIG')
        patch = next(p for p in config if p['id'] == 'pov_shortcut_absolute_paths')
        for named, network, icon in (('player', '', 'pov/player.png'), ('player.png', '', 'pov/player.png'), ('', '', 'pov/'), (None, '', 'pov/None'),
                                     ('special://home/media/x.png', '', 'special://home/media/x.png'), ('https://x/y', '', 'https://x/y'),
                                     ('https://x/z.png', '7', 'https://x/z.png')):
            row = {'iconImage': named, 'network_id': network}
            scope = {'icon_path': 'pov/', 'item_get': lambda key, default=None: row.get(key, default)}
            exec(textwrap.dedent(patch['anchor']) + '\n' + textwrap.dedent(patch['hook']), scope)
            self.assertEqual(scope['icon'], icon, named)


class EstuarysPowerMenu(unittest.TestCase):
    def test_the_builds_lines_look_alike(self):
        """Five of them stood in white between the blue ones."""
        menu = next(c for c in ET.parse(ROOT / ESTUARY / 'xml/DialogButtonMenu.xml').getroot().iter('control') if c.get('id') == '9000')
        ours = [item for item in menu.find('content') if any(ident in (click.text or '') for click in item.findall('onclick')
                                                             for ident in ('kodipovilwizard', 'plugin.video.pov'))]
        self.assertGreaterEqual(len(ours), 8)
        for item in ours:
            self.assertRegex(item.findtext('label'), r'^\[B\]\[COLOR blue\][^\[$]*(\$LOCALIZE\[\d+\])?[^\[$]*\[/COLOR\]\[/B\]$')


class TextNumbers(unittest.TestCase):
    def test_our_skins_use_only_the_numbers_kodi_22_gives_a_skin(self):
        """CGUIUtils::GetLocalizedString asks the skin's own texts only for 31000-31999. A hundred texts of FENtastic and our
        Estuary had 70000 and 700010: in Kodi 22 their power menu, search and player buttons had no words."""
        for skin in (ONYX, FENTASTIC, ESTUARY):
            own = set()
            for path in (ROOT / skin / 'language').rglob('strings.po'):
                numbers = {int(n) for n in re.findall(r'msgctxt "#(\d+)"', path.read_text('utf-8'))}
                self.assertEqual([n for n in sorted(numbers) if not 31000 <= n <= 31999], [], '%s %s' % (skin, path.parent.name))
                own |= numbers
            for path in (ROOT / skin).rglob('*.xml'):
                asked = {int(n) for n in re.findall(rb'\$LOCALIZE\[(\d+)\]', path.read_bytes())}
                self.assertEqual([n for n in sorted(asked) if n >= 50000], [], path.name)     # (Kodi's own end at 40803)
                self.assertEqual([n for n in sorted(asked) if 31800 <= n <= 31999 and n not in own], [], path.name)


if __name__ == '__main__':
    unittest.main()
