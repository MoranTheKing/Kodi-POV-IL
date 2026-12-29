"""The home's first row is made ahead: Onyx starts first_row.prepare() before the home is read, and POV's router takes the
finished titles from it (first_row.answered). Whatever is not as expected, the router does what it always did."""
import importlib.util
import marshal
import os
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import test_pov_list_snapshot as saved
import test_skin_onyx as skin

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'
BASE = 'plugin://plugin.video.pov/'
QUERY = '?mode=build_movie_list&action=povil_community_movies&povil_rtl=1&povil_top=10'


def load(name):
    spec = importlib.util.spec_from_file_location(name + '_first', PATCHES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FirstRow(unittest.TestCase):
    def setUp(self):
        saved.SnapshotTests.setUp(self)                     # Kodi and a POV that builds three titles, and its saved copies
        env, real = self.env, self.env.xbmcvfs.translatePath
        env.xbmcvfs.translatePath = lambda path: real(path.replace('special://temp/', 'special://home/'))
        env.parent.update({'Container.PluginName': '', 'Container.FolderPath': ''})        # a row of the home, not a window
        env.opens_window = False

        def route(sys_obj):                                 # (POV says itself that a home row is one: no view is set)
            view = env.ku.set_view_mode
            env.ku.set_view_mode = lambda name, content, widget: view(name, content, True)
            try:
                env.route(sys_obj)
            finally:
                env.ku.set_view_mode = view
        self.routing = self.m.wrap(route, {'kodi_utils': env.ku})
        self.closing, self.asked = False, []
        self.told = False                                   # (Kodi 21: nobody hears that it closes who does not wait for it)

        def wait(seconds):
            time.sleep(min(seconds, .05))
            self.told = self.closing
            return self.told
        env.xbmc.Monitor = lambda: types.SimpleNamespace(abortRequested=lambda: self.told, waitForAbort=wait)
        self.properties = {}
        env.xbmcgui.Window = lambda number: types.SimpleNamespace(getProperty=lambda name: self.properties.get(name, ''),
                                                                  setProperty=self.properties.__setitem__)
        self.rtl = []

        def install(pov=False):                             # (povil_rtl: it lies over Kodi's calls, once, and turns the row round)
            self.rtl.append(pov)
            plugin = sys.modules['xbmcplugin']
            if getattr(plugin, 'turned', False):
                return
            plugin.turned = True
            add = plugin.addDirectoryItems
            plugin.addDirectoryItems = lambda handle, items, *more: add(handle, list(reversed(items)), *more)
        change = mock.patch.dict(sys.modules, {'povil_rtl': types.SimpleNamespace(install=install), 'pov_list_snapshot': self.m})
        change.start()
        self.addCleanup(change.stop)
        self.maker, self.router = load('first_row'), load('first_row')        # (two scripts, each with its own)
        for name in self.maker.CALLS:                       # (every one of them is there in Kodi)
            if not hasattr(env.xbmcplugin, name):
                setattr(env.xbmcplugin, name, lambda handle, *args, _name=name, **more: env.sent.append((_name, handle, args, more)))
        self.store = env.profile / 'povil_snapshots'
        self.folder = Path(env.xbmcvfs.translatePath(self.maker.FOLDER))

    open = saved.SnapshotTests.open
    labels = saved.SnapshotTests.labels

    def known(self, query=QUERY):
        """A start before this one: POV built the list, and the list was the first one that Kodi asked for."""
        self.open(query)
        self.assertTrue(list(self.store.glob('*.snap')))
        (self.store / 'first_row.txt').write_text(BASE + '\n' + QUERY, 'utf-8')
        self.env.sent, self.env.built = [], 0

    def start(self, query=QUERY, handle='23', ask=True):
        """What the maker says, what the router was told, and the titles the skin heard of."""
        heard, told = [], []

        def then(titles):
            heard.extend(titles)
            if ask:
                self.asks = threading.Thread(target=lambda: told.append(self.router.answered([BASE, handle, query, 'resume:false'])))
                self.asks.start()
        self.asks = None
        plugin = types.SimpleNamespace(**vars(self.env.xbmcplugin))
        self.maker._real.clear()
        with mock.patch.dict(sys.modules, xbmcplugin=plugin):                 # (the maker's own Python, a new one at every start)
            said = self.maker.prepare(then)
        if self.asks:
            self.asks.join(30)
        return said, told, heard

    def test_the_finished_titles_are_handed_over_at_once(self):
        self.known()
        said, told, heard = self.start()
        self.assertEqual((said, told, self.router.shown), (True, [True], True))
        self.assertEqual(self.env.built, 0, 'POV itself had nothing to do')
        self.assertEqual({call[1] for call in self.env.sent if call[0] != 'view'}, {23}, "under Kodi's own number")
        self.assertEqual([call[0] for call in self.env.sent], ['addDirectoryItems', 'setContent', 'endOfDirectory'])
        self.assertEqual(self.labels(self.env.sent), ['Movie 2', 'Movie 1', 'Movie 0'], 'turned round, as in the router')
        self.assertEqual(self.rtl, [True])
        rows = self.env.sent[0][2][0]
        self.assertEqual(heard, [item for _url, item, _folder in rows], 'the skin hears of the same titles, in the order of the row')
        self.assertIn('povil.rows.last', self.properties, 'the services hear that a row is there')
        self.assertFalse((self.folder / 'ready').exists())

    def test_they_are_what_the_saved_copy_would_have_shown(self):
        self.known()
        with mock.patch.dict(sys.modules, {'modules': types.SimpleNamespace(kodi_utils=self.env.ku), 'modules.kodi_utils': self.env.ku}):
            self.assertTrue(self.m.serve_early([BASE, '7', QUERY]))
        usual, self.env.sent = self.env.sent, []
        self.start()

        def plain(sent):
            sent = [call for call in sent if call[0] != 'view']
            return [(name, [(url, [e for e in item.log if e[:2] != ('tag', 'setCast')], folder) for url, item, folder in args[0]] if name == 'addDirectoryItems' else args, more)
                    for name, _handle, args, more in sent]
        usual, ahead = plain(usual), plain(self.env.sent)
        self.assertEqual(ahead[0][1], usual[0][1][::-1])
        self.assertEqual(ahead[1:], usual[1:])

    def test_nothing_is_asked_of_the_screen(self):
        """Kodi 21 can fall over a new question while the home is being read, and on both the answer would have to wait"""
        self.known()

        def never(*args):
            self.asked.append(args)
            return ''
        self.env.xbmc.getInfoLabel = self.env.xbmc.getCondVisibility = never
        self.assertTrue(self.start()[0])
        self.assertEqual(self.asked, [])

    def test_an_old_copy_is_shown_and_renewed(self):
        self.known()
        path = next(self.store.glob('*.snap'))
        data = saved.rec_load(path)
        data['created'] -= 5 * 3600
        path.write_bytes(marshal.dumps(data))
        said, told, _ = self.start()
        self.assertEqual((said, told, self.router.shown), (True, [False], True), 'the router goes on, with the copy on the screen')
        self.assertEqual(len([1 for call in self.env.sent if call[0] == 'endOfDirectory']), 1)
        self.env.sent, self.env.label = [], 'Today'
        with mock.patch.dict(sys.modules, first_row=self.router):
            self.assertFalse(self.m.serve_early([BASE, '23', QUERY, 'resume:false']))
            self.assertEqual(self.env.sent, [], 'not a second time')
            self.routing(types.SimpleNamespace(argv=[BASE, '23', QUERY, 'resume:false']))
        self.assertEqual((self.env.sent, self.env.built), ([], 1), 'POV builds it behind the scenes')
        self.assertEqual(self.labels(self.open(QUERY))[0], 'Today 0')

    def test_another_list_is_left_to_pov_and_remembered_for_the_next_start(self):
        self.known()
        other = '?mode=build_tvshow_list&action=trakt_tv_trending&povil_rtl=1'
        said, told, _ = self.start(other)
        self.assertEqual((said, told, self.router.shown), (False, [False], False))
        self.assertEqual(self.env.sent, [])
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8'), BASE + '\n' + other + '\n1.0 1.0')

    def renewed(self, said, told, label):
        """The row stood there at once, and POV builds it anew behind it -- once, and nothing is sent to Kodi for it."""
        self.assertEqual((said, told, self.router.shown), (True, [False], True))
        self.assertEqual(self.labels(self.env.sent), ['Movie 2', 'Movie 1', 'Movie 0'])
        self.env.sent, self.env.label, self.env.built, self.env.builtins[:] = [], label, 0, []
        with mock.patch.dict(sys.modules, first_row=self.router):
            self.assertFalse(self.m.serve_early([BASE, '23', QUERY, 'resume:false']))
            self.routing(types.SimpleNamespace(argv=[BASE, '23', QUERY, 'resume:false']))
        self.assertEqual((self.env.sent, self.env.built), ([], 1))
        self.assertEqual(self.env.builtins, ['UpdateLibrary(video,special://skin/foo,false)'], 'and the home hears of it')
        self.assertEqual(list(self.store.glob('*.busy*')), [])
        said, told, _ = self.start()
        self.assertEqual((said, told), (True, [True]), 'the next start has it ready')
        self.assertEqual(self.labels(self.env.sent)[-1], label + ' 0')

    def test_after_an_update_the_row_stands_there_too(self):
        """A copy is kept under the versions of POV and the Wizard: after each update the home came up without a film"""
        self.known()
        self.start()
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8').split('\n')[2], '1.0 1.0')
        self.env.sent = []
        self.env.xbmcaddon.Addon = lambda name: types.SimpleNamespace(getAddonInfo=lambda what: '2.0')
        said, told, _ = self.start()
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8').split('\n')[2], '1.0 1.0', 'as long as there is no other')
        self.renewed(said, told, 'New')
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8').split('\n')[2], '2.0 2.0')

    def test_an_update_and_another_word_in_the_address(self):
        """Onyx 5.0.9 asks with a word more (rows_again.py): the copy of before the update is still found until there is a new one."""
        self.known()
        self.start()
        self.env.sent = []
        self.env.xbmcaddon.Addon = lambda name: types.SimpleNamespace(getAddonInfo=lambda what: '2.0')
        word = QUERY + '&povil_t='
        said, told, _ = self.start(word)
        self.assertEqual((said, told), (True, [False]))
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8').split('\n'), [BASE, word, '1.0 1.0'])

    def test_whatever_has_changed_the_row_stands_there(self):
        def setting():
            (self.env.profile / 'settings.xml').write_text('<settings><setting id="a">1</setting></settings>')

        def weeks():
            path = next(self.store.glob('*.snap'))
            data = saved.rec_load(path)
            data['created'] -= 60 * 24 * 3600
            path.write_bytes(marshal.dumps(data))

        for number, change in enumerate((setting, weeks)):
            with self.subTest(change=change.__name__):
                for path in self.store.glob('*'):
                    path.unlink()
                self.env.label = 'Movie'
                self.known()
                change()
                said, told, _ = self.start()
                self.renewed(said, told, 'New%d' % number)

    def test_a_database_that_is_locked_just_then(self):
        self.known()
        os.utime(self.env.profile / 'watched.db', (time.time() - 100,) * 2)
        with mock.patch.object(self.m, '_trusted', lambda deps: False):
            self.assertEqual(self.start()[:2], (True, [False]), 'the row stands there; whether it still holds is seen after it')
        self.env.sent = []
        with mock.patch.dict(sys.modules, first_row=self.router):
            self.assertTrue(self.m.serve_early([BASE, '23', QUERY, 'resume:false']), 'it does: POV has nothing to do')
        self.assertEqual((self.env.sent, self.m.EARLY), ([], {}))

    def test_after_half_a_year_nothing_of_it_is_shown(self):
        self.known()
        path = next(self.store.glob('*.snap'))
        data = saved.rec_load(path)
        data['created'] -= 171 * 24 * 3600                  # (TMDb's texts may be kept for six months)
        path.write_bytes(marshal.dumps(data))
        self.assertEqual(self.start()[:2], (False, [False]))
        self.assertEqual(self.env.sent, [])

    def test_the_viewer_s_own_list_keeps_the_strict_rule(self):
        """What was removed from the favourites, or finished, must not come back for a moment"""
        own = '?mode=build_movie_list&action=favorites_movies&povil_rtl=1'
        self.open(own)
        self.assertTrue(list(self.store.glob('*.snap')))
        (self.store / 'first_row.txt').write_text(BASE + '\n' + own + '\n1.0 1.0', 'utf-8')
        self.env.sent = []
        self.assertEqual(self.start(own)[:2], (True, [True]))
        (self.env.profile / 'settings.xml').write_text('<settings><setting id="a">1</setting></settings>')
        self.env.sent = []
        self.assertEqual(self.start(own)[:2], (False, [False]))
        self.assertEqual(self.env.sent, [])

    def test_the_two_names_of_the_note(self):
        self.assertEqual(self.m.FIRST_ROW, self.maker.LAST)

    def test_what_is_no_list_of_titles_is_not_remembered(self):
        self.known()
        self.start('?mode=navigator.main')
        self.assertEqual((self.store / 'first_row.txt').read_text('utf-8'), BASE + '\n' + QUERY)

    def test_without_a_copy_pov_builds_the_row(self):
        for remove in ('*.snap', '*'):
            self.known()
            for path in self.store.glob(remove):
                path.unlink()
            said, told, heard = self.start()
            self.assertEqual((said, told, heard, self.env.sent), (False, [False], [], []), remove)

    def test_a_first_start_without_any_folder(self):
        said, told, heard = self.start()
        self.assertEqual((said, told, heard), (False, [False], []))
        self.assertFalse(self.store.exists(), 'nothing is made in a folder that POV has yet to make')

    def test_a_copy_that_cannot_be_read(self):
        self.known()
        next(self.store.glob('*.snap')).write_bytes(b'Znothing')
        said, told, heard = self.start()
        self.assertEqual((said, told, heard, self.env.sent), (False, [False], [], []))

    def test_only_the_first_list_of_a_start(self):
        self.known()
        self.start()
        self.assertFalse(self.router.answered([BASE, '24', QUERY, 'resume:false']), 'nobody is there any more')
        (self.folder / 'ready').write_text(str(os.getpid()))
        begun = time.time()
        self.assertFalse(self.router.answered([BASE, '25', QUERY, 'resume:false']), 'one that comes meanwhile')
        self.assertLess(time.time() - begun, 1)
        self.assertFalse(self.router.shown)

    def test_a_file_of_another_kodi_is_nobodys(self):
        self.folder.mkdir(parents=True)
        (self.folder / 'ready').write_text('1')
        self.assertFalse(self.router.answered([BASE, '9', QUERY]))
        self.assertFalse((self.folder / 'claim').exists())

    def test_something_to_do_is_no_list(self):
        self.folder.mkdir(parents=True)
        (self.folder / 'ready').write_text(str(os.getpid()))
        self.assertFalse(self.router.answered([BASE, '-1', '?mode=mark_as_watched']))
        self.assertFalse(self.router.answered([BASE]))
        self.assertFalse((self.folder / 'claim').exists())

    def test_nobody_answers_in_time(self):
        """The maker fell over: the router takes its question back and does the work itself"""
        self.known()
        self.router.PATIENCE = .05
        self.folder.mkdir(parents=True)
        (self.folder / 'ready').write_text(str(os.getpid()))
        self.assertFalse(self.router.answered([BASE, '9', QUERY]))
        self.assertFalse((self.folder / 'asked').exists(), 'and nobody can answer it any more')

    def test_kodi_closes_meanwhile(self):
        self.known()

        def then(titles):
            self.closing = True
        begun = time.time()
        with mock.patch.dict(sys.modules, xbmcplugin=types.SimpleNamespace(**vars(self.env.xbmcplugin))):
            self.assertFalse(self.maker.prepare(then))
        self.assertLess(time.time() - begun, 2)
        self.assertEqual(self.env.sent, [])
        self.assertFalse((self.folder / 'ready').exists())

    def test_another_profile_was_opened_while_the_row_lay_there(self):
        """Changed directly, without that screen: no other awake script has taken over yet, and the home that asks is somebody else's."""
        self.known()
        told, real = [], self.env.xbmcvfs.translatePath

        def then(titles):
            self.env.xbmcvfs.translatePath = lambda path: 'D:/other/' if path == 'special://profile/addon_data/plugin.video.pov/' else real(path)
            self.asks = threading.Thread(target=lambda: told.append(self.router.answered([BASE, '31', QUERY, 'resume:false'])))
            self.asks.start()
        with mock.patch.dict(sys.modules, xbmcplugin=types.SimpleNamespace(**vars(self.env.xbmcplugin))):
            self.assertFalse(self.maker.prepare(then))
        self.asks.join(30)
        self.assertEqual((told, self.env.sent), ([False], []), 'the router makes it, for whoever is there now')

    # --------------------------------------------------- "who is watching", where most viewers begin
    def choose(self, whose=None, seconds=.6, query=QUERY):
        """That screen stands there for a while; then somebody is chosen, and their home asks for its row."""
        told, heard, first = [], [], time.time()
        root, real = self.env.root, self.env.xbmcvfs.translatePath

        def still():
            if time.time() - first < seconds:
                return True
            if whose:                                       # (Kodi has opened their profile by then)
                self.env.xbmcvfs.translatePath = lambda path: str(whose) + '/' if path == 'special://profile/addon_data/plugin.video.pov/' else real(path)
            self.asks = threading.Thread(target=lambda: (time.sleep(.3), told.append(self.router.answered([BASE, '31', query, 'resume:false']))))
            self.asks.start()
            return False
        plugin = types.SimpleNamespace(**vars(self.env.xbmcplugin))
        with mock.patch.dict(sys.modules, xbmcplugin=plugin):
            said = self.maker.prepare(lambda titles: heard.append([next(e[1] for e in item.log if e[0] == 'setLabel') for item in titles]), still)
        self.asks.join(30)
        return said, told, heard

    def test_the_row_lies_ready_when_somebody_is_chosen(self):
        self.known()
        self.maker.LONGEST = .5                             # (however long they look for themselves)
        said, told, heard = self.choose(seconds=1.2)
        self.assertEqual((said, told, len(heard)), (True, [True], 1), 'made once, and handed over')
        self.assertEqual([call[0] for call in self.env.sent], ['addDirectoryItems', 'setContent', 'endOfDirectory'])
        self.assertEqual({call[1] for call in self.env.sent}, {31})
        self.assertEqual(self.env.built, 0)

    def test_somebody_else_gets_their_own_row(self):
        import shutil
        self.known()
        other = self.env.profile.parent / 'other'
        shutil.copytree(self.env.profile, other)            # (another profile: its copy says something else)
        path = next((other / 'povil_snapshots').glob('*.snap'))
        path.write_bytes(marshal.dumps(saved.rec_load(path)).replace(b'Movie ', b'Other '))
        said, told, heard = self.choose(whose=other)
        self.assertEqual((said, told), (True, [True]))
        self.assertEqual(heard, [['Movie 2', 'Movie 1', 'Movie 0'], ['Other 2', 'Other 1', 'Other 0']])
        self.assertEqual(self.labels(self.env.sent), heard[1], 'and nothing of the one before')
        self.assertEqual(len([call for call in self.env.sent if call[0] == 'addDirectoryItems']), 1)

    def test_a_row_that_has_lain_there_all_night_is_made_again(self):
        self.known()
        self.maker.OLD = .3
        said, told, heard = self.choose()
        self.assertEqual((said, told, len(heard)), (True, [True], 2))
        self.assertEqual(self.labels(self.env.sent), ['Movie 2', 'Movie 1', 'Movie 0'])

    def test_kodi_is_closed_at_that_screen(self):
        self.known()
        threading.Timer(.4, lambda: setattr(self, 'closing', True)).start()
        begun = time.time()
        self.assertFalse(self.maker.prepare(None, lambda: True))
        self.assertLess(time.time() - begun, 3)
        self.assertFalse((self.folder / 'ready').exists())

    def test_whoever_comes_later_takes_over(self):
        self.known()
        said = []
        old = threading.Thread(target=lambda: said.append(self.maker.prepare()))
        old.start()
        time.sleep(.5)
        (self.folder / 'ready').write_text('%d 1.0' % os.getpid(), 'utf-8')
        old.join(5)
        self.assertEqual(said, [False], 'the one before gives up its place')
        self.assertTrue((self.folder / 'ready').exists(), 'and leaves the sign of the other alone')

    def test_the_word_of_another_kodi_does_not_count(self):
        self.known()
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / 'ready').write_text('%d 1.0' % (os.getpid() + 1), 'utf-8')
        begun = time.time()
        self.assertFalse(self.router.answered([BASE, '7', QUERY]))
        self.assertLess(time.time() - begun, 1)

    def test_nobody_asks(self):
        self.known()
        self.maker.LONGEST = .2
        self.assertEqual(self.start(ask=False)[0], False)
        self.assertEqual(self.env.sent, [])

    def test_the_list_was_quicker_than_the_script(self):
        """A device that was busy: the home asked for its first row before this script stood ready, and POV answered. Whoever is awake for the home waited here for half a minute."""
        self.known()
        begun = time.time()
        threading.Timer(.3, self.maker.give_up).start()
        said, told, heard = self.start(ask=False)
        self.assertEqual((said, len(heard), self.env.sent), (False, 3, []))
        self.assertLess(time.time() - begun, 5)
        self.assertFalse((self.folder / 'ready').exists(), 'the next list is not told to wait for us')
        self.assertFalse(self.start(ask=False)[0], 'and when it was said before the script came to it')
        self.assertLess(time.time() - begun, 8)

    def slowly(self, asks, over):
        """The row takes six tenths of a second to be made. The first list asks after so many seconds, and after so many another one of the home has been answered."""
        self.known()
        made, took = self.maker._make, []

        def make(*args):
            time.sleep(.6)
            return made(*args)

        def ask():
            begun = time.time()
            said = self.router.answered([BASE, '23', QUERY, 'resume:false'])
            took.append((said, time.time() - begun))
        list_, other = threading.Timer(asks, ask), threading.Timer(over, self.maker.give_up)
        with mock.patch.object(self.maker, '_make', make):
            list_.start()
            other.start()
            said, _, _ = self.start(ask=False)
        list_.join(30)
        return said, took[0][0], took[0][1]

    def test_two_lists_ask_and_the_second_one_is_answered_first(self):
        """Several rows are asked for at once where the home begins with "continue watching": the first waits for us, the next one is told to help itself, and is quicker. That is no reason to
        go: whoever waits here would wait for eight seconds, and build the row then."""
        said, answered, waited = self.slowly(asks=.2, over=.4)
        self.assertEqual((said, answered, self.labels(self.env.sent)), (True, True, ['Movie 2', 'Movie 1', 'Movie 0']))
        self.assertLess(waited, 3)

    def test_somebody_asks_when_it_is_over(self):
        said, answered, waited = self.slowly(asks=1.2, over=.1)
        self.assertEqual((said, answered, self.env.sent), (False, False, []))
        self.assertLess(waited, 1, 'they are told at once that nobody stands here')

    def test_somebody_was_about_to_ask_and_was_stopped(self):
        """(Kodi ends a script: the first list had its number already and never said its question.)"""
        self.known()
        begun = time.time()
        threading.Timer(.2, lambda: (self.folder / 'claim').write_bytes(b'')).start()
        threading.Timer(.3, self.maker.give_up).start()
        self.assertEqual((self.start(ask=False)[0], self.env.sent), (False, []))
        self.assertLess(time.time() - begun, 8)


class TheRouter(unittest.TestCase):
    """The lines in POV's router.py: first of all the finished titles, and otherwise everything as before."""

    def run_hook(self, answered, name='__main__'):
        config = load('patches_config').PATCH_CONFIG
        hook = next(p['hook'] for p in config if p['id'] == 'pov_rtl_rows')
        seen = []
        first = types.SimpleNamespace(answered=lambda argv: seen.append('asked') or answered())
        modules = {'xbmcvfs': types.SimpleNamespace(translatePath=str), 'first_row': first,
                   'povil_rtl': types.SimpleNamespace(install=lambda pov: seen.append('turned'))}
        with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'path', list(sys.path)):
            try:
                exec(hook, {'__name__': name})
            except SystemExit:
                seen.append('done')
        return seen

    def test_finished_or_as_always(self):
        self.assertEqual(self.run_hook(lambda: True), ['asked', 'done'])
        self.assertEqual(self.run_hook(lambda: False), ['asked', 'turned'])
        self.assertEqual(self.run_hook(lambda: 1 / 0), ['asked', 'turned'])
        self.assertEqual(self.run_hook(lambda: True, 'router'), ['turned'], 'only when Kodi runs the file')


class BeforeItsService(unittest.TestCase):
    """POV's service begins after the home's first row. Whoever is quicker finds all the same what it writes down for the session."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.views = self.folder / 'views.db'
        self.home = {}

    def opened(self, content='episodes', query='?mode=build_episode_list&tmdb_id=1396&season=2', place=None):
        calls, items = skin.RtlPatchTests()._run(query, window=10025, view='', content=content, home=self.home, umbrella_db=str(place or self.views))
        return [c[1] for c in calls if c[0] == 'many']

    def test_the_first_list_opens_from_right_to_left(self):
        database = sqlite3.connect(self.views)
        with database:
            database.execute('CREATE TABLE views (view_type TEXT, view_id TEXT, UNIQUE (view_type))')
            database.executemany('INSERT INTO views VALUES (?, ?)', [('view.episodes', '55'), ('view.movies', '51'), ('view.tvshows', '502')])
        database.close()
        self.assertEqual(self.opened(), [['c', 'b', 'a']])
        self.assertEqual({k: v for k, v in self.home.items() if k.startswith('pov_view')},
                         {'pov_view.episodes': '55', 'pov_view.movies': '51', 'pov_view.tvshows': '502'}, 'and POV opens it in its own view')
        self.assertNotIn(['c', 'b', 'a'], self.opened('tvshows', '?mode=build_tvshow_list&action=tmdb_tv_popular'), 'a view of another kind stays as it is')
        self.views.write_bytes(b'nobody reads this')
        self.assertEqual(self.opened(), [['c', 'b', 'a']], 'it is looked up once')

    def test_nothing_there_yet_or_not_to_be_read(self):
        for what in (None, b'', b'no database at all, and long enough to be looked at' * 40):
            if what is not None:
                self.views.write_bytes(what)
            self.assertNotIn(['c', 'b', 'a'], self.opened(), what)
            self.assertEqual({}, {k: v for k, v in self.home.items() if k.startswith('pov_view')})

    def test_the_first_film_is_searched_without_what_nobody_wants(self):
        (self.folder / 'resources').mkdir()
        (self.folder / 'resources/unwanted.json').write_text('{"undesirables": ["soundtrack"], "unwanted": ["trailer"]}', encoding='utf-8')
        asked = []
        addon = types.SimpleNamespace(Addon=lambda ident: asked.append(ident) or types.SimpleNamespace(getAddonInfo=lambda what: str(self.folder) + os.sep))
        with mock.patch.dict(sys.modules, {'xbmcaddon': addon}):
            self.opened()
            self.assertNotIn('pov_unwanted', self.home, 'a list does not need them')
            for _ in range(2):
                self.opened('movies', '?mode=play_media&mediatype=movie&tmdb_id=603', self.folder)
        self.assertIn('soundtrack', self.home['pov_unwanted'])
        self.assertEqual(asked, ['plugin.video.pov'], 'read once')


class TheHold(unittest.TestCase):
    def test_the_first_list_ends_it(self):
        snapshot = load('pov_list_snapshot')
        for held, closed in (('13186', ['Dialog.Close(13186,true)']), ('', []), ('x),Quit(', [])):
            done, home = [], {'povil.hold': held}
            window = types.SimpleNamespace(getProperty=lambda name: home.get(name, ''), setProperty=home.__setitem__)
            with mock.patch.dict(sys.modules, xbmc=types.SimpleNamespace(executebuiltin=done.append)):
                snapshot.stamp(types.SimpleNamespace(Window=lambda number: window))
            self.assertEqual(done, closed)
            self.assertIn('povil.rows.last', home)


if __name__ == '__main__':
    unittest.main()
