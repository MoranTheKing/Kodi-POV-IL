"""scripts/look60.py of the skin: three looks. Whatever stops a switch, the viewer ends with one whole look.
ONYX_EVERY=1 stops it at every single step (minutes); without it at every fourth, each pair of looks at others."""
import importlib.util, os, re, shutil, sys, tempfile, types, unittest, zipfile
from pathlib import Path
from unittest import mock

import povil_place_for_tests
SUT = Path(__file__).resolve().parents[1] / 'skin.povil.onyx/scripts/look60.py'
EVERY = int(os.environ.get('ONYX_EVERY') or 4)   # 1: a switch is stopped at every one of its steps


def spots(k, count, step=1):
    """Where a switch is stopped. With EVERY above 1 each pair of looks starts at another place, so together they cover them."""
    return range(1 + k % (step * EVERY), count + 1, step * EVERY)


class Cut(BaseException):
    """The power went."""


class Switch(unittest.TestCase):
    """The look switch replaces files of the running skin. Whatever stops it, the viewer ends with one whole look."""
    COUNT = 10   # the fewest a look may have; every step of the switch is stopped once

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'skin'
        self.names = ['xml/Home.xml', 'xml/Font.xml', 'scripts/a.py'] + ['xml/w%d.xml' % n for n in range(self.COUNT + 1)]
        self.own = {'living': set(self.names), 'onyx4': set(self.names) - {'xml/w4.xml', 'xml/w1.xml'} | {'media/four.png'}, 'onyx3': set(self.names) - {'xml/w1.xml', 'xml/w2.xml'} | {'media/old.png'}, 'classic': set(self.names) - {'xml/w2.xml', 'xml/w3.xml', 'scripts/a.py'} | {'media/older.png'}}
        self.files = {look: {n: ('%s of %s ' % (n, look) + ('<window povil_child="x"%s>' % ('' if look == 'classic' else ' povil_look="%s"' % look) if n == 'xml/Home.xml' else '') + 'x' * 90).encode()
                             for n in self.own[look]} for look in LOOKS}
        self.compose()
        self.fresh()
        self.props, self.chosen, self.notes = {}, 'living', []
        self.at, self.fault, self.counted = 0, None, False
        home = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__,
                                     clearProperty=lambda k: self.props.pop(k, None))
        fake = dict(
            xbmc=types.SimpleNamespace(LOGWARNING=2, log=lambda *a: None, sleep=lambda n: None, getSkinDir=lambda: 'skin.povil.onyx',
                                       getInfoLabel=lambda n: '1', getCondVisibility=self.has,
                                       executebuiltin=self.builtin, Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda n: False)),
            xbmcgui=types.SimpleNamespace(Window=lambda n: home, DialogProgressBG=lambda: types.SimpleNamespace(create=lambda *a: None, update=lambda *a: None, close=lambda: None), Dialog=lambda: types.SimpleNamespace(notification=lambda *a, **k: self.notes.append(a[1]))),
            xbmcvfs=types.SimpleNamespace(translatePath=lambda n: str(self.root if n == 'special://skin/' else self.root.parent / 'addons')))
        spec = importlib.util.spec_from_file_location('look62_under_test', SUT)
        self.sut = importlib.util.module_from_spec(spec)
        fake['ask62'] = types.ModuleType('ask62')
        fake['povil_place'] = povil_place_for_tests.place()
        with mock.patch.dict(sys.modules, fake), mock.patch.object(sys, 'dont_write_bytecode', True):   # nothing of a test stays in the skin's folder
            spec.loader.exec_module(self.sut)
        self.finish, self.sut.finish = self.sut.finish, lambda command, seconds=60: self.sut.xbmc.executebuiltin(command)          # (Kodi has done it by the time it answers: test_what_it_asks_of_kodi_is_done_when_it_goes_on)
        real = types.SimpleNamespace(replace=os.replace, fsync=lambda fd: None, remove=os.remove)   # (waiting for a real disk thousands of times proves nothing)

        def step(kind, act, *args):
            self.at += 1
            if self.fault:
                self.fault(kind, self.at, args)
            return act(*args)
        patches = [mock.patch.object(self.sut.os, kind, lambda *a, kind=kind: step(kind, getattr(real, kind), *a)) for kind in ('replace', 'fsync', 'remove')]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_what_it_asks_of_kodi_is_done_when_it_goes_on(self):
        """executebuiltin(command, True) would keep the lock of all of Kodi's Python while it waits, and Kodi may stand still for good."""
        asked = []

        def kodi(command, wait=False):
            asked.append((command, wait))
            if len(asked) == 2:                 # (what was asked for first is done, and the word behind it is said)
                name, value, where = command[len('SetProperty('):-1].split(',')
                self.props[name] = value
        with mock.patch.object(self.sut.xbmc, 'executebuiltin', kodi):
            self.finish('ReloadSkin()')
        self.assertEqual([command.split('(')[0] for command, wait in asked], ['ReloadSkin', 'SetProperty'])
        self.assertFalse(any(wait for command, wait in asked))
        self.assertEqual(self.props, {}, 'nothing stays behind')
        self.assertNotRegex(SUT.read_text('utf-8'), r'executebuiltin\(.*, True\)')

    def compose(self):
        # what the viewer has to see: a file which a look does not bring is the one of the look after it
        f = self.files
        self.look = {'living': dict(f['living'])}
        for before, look in zip(LOOKS, LOOKS[1:]):
            self.look[look] = {**self.look[before], **f[look]}

    def fresh(self, version='3.0.0'):
        shutil.rmtree(self.root, ignore_errors=True)
        for name, data in self.files['living'].items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(data)
        (self.root / 'looks').mkdir(exist_ok=True)
        for look in LOOKS[1:]:
            with zipfile.ZipFile(self.root / 'looks' / (look + '.zip'), 'w', zipfile.ZIP_DEFLATED) as pack:
                for name, data in self.files[look].items():
                    pack.writestr(name, data)
        (self.root / 'addon.xml').write_text('<?xml version="1.0"?>\n<addon id="skin.povil.onyx" version="%s"/>' % version)

    def builtin(self, name, wait=False):
        self.assertFalse(wait, 'it would keep the lock of all of Kodi\'s Python while it waits: ' + name)
        for look, choice in CHOICE.items():
            if name == 'Skin.SetBool(%s)' % choice:
                self.chosen = look
            elif name == 'Skin.Reset(%s)' % choice and self.chosen == look:
                self.chosen = 'living'

    def has(self, c):
        if c == 'Integer.IsEqual(System.ProfileCount,1) + !String.IsEmpty(Skin.String(LivingStarts))':
            return self.counted
        return any(c == 'Skin.HasSetting(%s)' % choice and self.chosen == look for look, choice in CHOICE.items())

    def start(self):
        """Kodi starts again and Home opens: what its onload lines ask for."""
        self.props.clear()
        found = re.search(rb'povil_look="(\w+)"', (self.root / 'xml/Home.xml').read_bytes())
        if (found[1].decode() if found else 'classic') != self.chosen:
            self.sut.change(self.chosen, True, False)
        if not self.props.get('living.whole'):
            self.sut.resume()

    def assertLook(self, look, why=''):
        wrong = [n for n in self.look[look] if not (self.root / n).is_file() or (self.root / n).read_bytes() != self.look[look][n]]
        self.assertEqual(wrong, [], why)

    def assertClean(self, why=''):
        self.assertEqual([str(f) for f in self.root.rglob('*') if f.name.endswith('.new') or f.name == '.swap'], [], why)

    def round_trip(self, why):
        for look in ('onyx4', 'onyx3', 'classic', 'onyx4', 'living', 'onyx3', 'onyx4', 'classic', 'living'):
            self.sut.change(look, False)
            self.assertLook(look, why)
        self.assertClean(why)

    def begin(self, look):
        self.fresh()
        self.fault, self.chosen, self.notes = None, 'living', []
        self.props.clear()
        if look != 'living':
            self.sut.change(look, True)
            self.assertLook(look)
        self.at = 0

    def steps(self, look, was='living'):
        self.begin(was)
        self.sut.change(look, False)
        self.assertLook(look)
        return self.at

    def test_there_and_back(self):
        self.round_trip('nothing stopped it')
        self.assertEqual(self.notes, [])

    def test_a_trailer_is_told_to_stop_before_the_wait_for_its_end(self):
        said = []

        def video(c):
            if c == 'Player.HasVideo':
                said.append(bool(self.props.get('living.look')))
                return self.playing > len(said)
            return self.has(c)
        with mock.patch.object(self.sut.xbmc, 'getCondVisibility', video):
            self.playing = 3
            self.sut.change('classic', False)
            self.assertLook('classic', 'after the trailer ended')
            said.clear()
            self.playing = 999
            self.sut.change('living', False)
        self.assertLook('classic', 'a film that goes on')
        self.assertTrue(all(said))
        self.assertEqual(self.notes, ['אפשר להחליף מראה כשלא מתנגן סרטון'])
        self.assertNotIn('living.look', self.props)

    def test_a_cut_at_any_moment_is_put_right_by_the_next_home(self):
        for k, (was, look) in enumerate(PAIRS):
            count = self.steps(look, was)
            self.assertGreater(count, 2 * self.COUNT)
            for stop in spots(k, count):
                with self.subTest(was=was, to=look, stop=stop):
                    self.begin(was)

                    def cut(kind, at, args):
                        if at == stop:
                            if kind == 'fsync':
                                os.ftruncate(args[0], 20)   # and half of what was written is lost
                            raise Cut
                    self.fault = cut
                    with self.assertRaises(Cut):
                        self.sut.change(look, False)
                    self.fault = None
                    self.start()
                    self.assertEqual(self.chosen, was, 'the choice itself was not made yet')
                    self.assertLook(was, 'the look the viewer still has')
                    self.assertClean()
                    if EVERY == 1 or stop % 8 < EVERY:
                        self.round_trip('after a cut')

    def test_a_cut_is_put_right_for_a_profile_that_chose_another_look(self):
        for k, (was, look) in enumerate(PAIRS):
            for chosen in LOOKS:
                for stop in spots(k, self.steps(look, was), 3):
                    with self.subTest(was=was, to=look, chosen=chosen, stop=stop):
                        self.begin(was)

                        def cut(kind, at, args):
                            if at == stop:
                                raise Cut
                        self.fault = cut
                        with self.assertRaises(Cut):
                            self.sut.change(look, False)
                        self.fault, self.chosen = None, chosen
                        for _ in range(2):
                            self.start()
                        self.assertLook(chosen)
                        self.assertClean()

    def test_a_full_disk_never_leaves_an_empty_file(self):
        for k, (was, look) in enumerate(PAIRS):
            for stop in spots(k, self.steps(look, was)):
                with self.subTest(was=was, to=look, stop=stop):
                    self.begin(was)

                    def full(kind, at, args):
                        if at >= stop and kind == 'fsync':
                            os.ftruncate(args[0], 0)
                            raise OSError(28, 'No space left on device')
                    self.fault = full
                    self.sut.change(look, False)
                    self.assertEqual([n for n in self.names if not (self.root / n).stat().st_size], [])
                    if self.chosen == was:
                        self.assertEqual(len(self.notes), 1)
                        self.assertLook(was)
                    else:
                        self.assertLook(look)
                    self.assertClean()
                    self.fault = None
                    if EVERY == 1 or stop % 8 < EVERY:
                        self.round_trip('there is room again')

    def test_a_file_somebody_holds_puts_the_look_back(self):
        def held(kind, at, args):
            if kind == 'replace' and str(args[1]).endswith('w5.xml') and 'looks' not in str(args[1]):
                raise PermissionError(13, 'in use')
        self.fault = held
        self.sut.change('classic', False)
        self.assertEqual(self.chosen, 'living')
        self.assertLook('living')
        self.assertClean()
        self.assertEqual(self.notes, ['לא הצלחנו להחליף מראה. לא השתנה כלום'])

    def test_when_even_the_way_back_fails_it_is_finished_later(self):
        self.held = 0

        def held(kind, at, args):
            self.held += kind == 'replace' and str(args[1]).endswith('w5.xml') and 'looks' not in str(args[1])
            if kind == 'replace' and re.search(r'xml.w[45]\.xml$', str(args[1])) and 'looks' not in str(args[1]) and (
                    str(args[1]).endswith('w5.xml') or self.held > 3):
                raise PermissionError(13, 'in use')
        self.fault = held
        self.sut.change('classic', False)
        self.assertEqual(self.chosen, 'living')
        self.assertEqual(len(self.notes), 1)
        self.assertNotIn('לא השתנה כלום', self.notes[0])
        self.assertTrue((self.root / 'looks/.swap').is_file())
        self.assertNotIn('living.whole', self.props, 'the next Home asks')
        self.fault = None
        self.sut.resume()
        self.assertLook('living')
        self.assertClean()
        self.round_trip('finished')

    def test_an_update_of_the_skin_makes_the_kept_look_and_the_note_old(self):
        self.sut.change('classic', True)
        kept = {n: (self.root / 'looks/living' / n).read_bytes() for n in self.names if (self.root / 'looks/living' / n).is_file()}
        self.files['living'] = {n: d + b' newer' for n, d in self.files['living'].items()}
        self.compose()
        self.fresh('3.0.1')
        for n, data in kept.items():   # an update that lays the files over the folder
            (self.root / 'looks/living' / n).parent.mkdir(parents=True, exist_ok=True)
            (self.root / 'looks/living' / n).write_bytes(data)
        (self.root / 'looks/living/.whole').write_text('living 3.0.0')
        (self.root / 'looks/.swap').write_text('classic 3.0.0')
        self.start()
        self.assertLook('classic')
        self.sut.change('living', False)
        self.assertLook('living', 'the files of the update, not the ones kept before it')


    def test_an_update_that_lands_in_the_middle_leaves_the_updated_skin_whole(self):
        for k, (was, look) in enumerate(PAIRS):
            count = self.steps(look, was)
            for chosen in LOOKS:   # what the profile that opens next has chosen
                for stop in spots(k, count, 2):
                    with self.subTest(was=was, to=look, stop=stop, chosen=chosen):
                        self.begin(was)

                        def update(kind, at, args):
                            if at == stop:
                                self.fresh('3.0.1')
                        self.fault = update
                        try:
                            self.sut.change(look, True)
                        except OSError:   # the script itself may fall; the files are what matters
                            pass
                        self.fault, self.chosen = None, chosen
                        for _ in range(2):
                            self.start()
                        self.assertLook(chosen)
                        self.assertClean()

    def test_a_pack_that_cannot_be_read_changes_nothing(self):
        for look in LOOKS[1:]:
            for how in ('gone', 'half', 'rotten'):
                with self.subTest(look=look, how=how):
                    self.begin('living')
                    pack = self.root / 'looks' / (look + '.zip')
                    data = pack.read_bytes()
                    if how == 'gone':
                        pack.unlink()
                    elif how == 'half':
                        pack.write_bytes(data[:len(data) // 2])
                    else:   # one file of it: found only when it is opened
                        with zipfile.ZipFile(pack) as z:
                            i = z.getinfo('xml/w5.xml')
                        at = i.header_offset + 30 + len(i.filename)
                        pack.write_bytes(data[:at] + bytes(b ^ 0x5a for b in data[at:at + i.compress_size]) + data[at + i.compress_size:])
                    self.sut.change(look, False)
                    self.assertLook('living')
                    self.assertClean()
                    self.assertEqual((self.chosen, self.notes), ('living', ['לא הצלחנו להחליף מראה. לא השתנה כלום']))

    def test_an_update_in_the_middle_is_not_told_as_a_cut(self):
        """The skin is whole, only another one: nothing "comes back at the next opening"."""
        for k, (was, look) in enumerate(PAIRS):
            for stop in spots(k, self.steps(look, was), 3):
                with self.subTest(was=was, to=look, stop=stop):
                    self.begin(was)

                    def update(kind, at, args):
                        if at == stop:
                            self.fresh('3.0.1')
                    self.fault = update
                    try:
                        self.sut.change(look, False)
                    except OSError:
                        pass
                    self.assertNotIn('נקטעה', ' '.join(self.notes))

    def test_every_look_from_every_look(self):
        for was, look in PAIRS:
            with self.subTest(was=was, to=look):
                self.steps(look, was)
                self.assertEqual(self.chosen, look)
                self.assertClean()

    def test_the_viewer_is_asked(self):
        for now in LOOKS:
            for k in range(-1, len(LOOKS)):
                with self.subTest(now=now, k=k):
                    self.begin(now)
                    asked = []
                    self.sut.xbmcgui.Dialog = lambda: types.SimpleNamespace(select=lambda *a, **o: asked.append((a, o)) or k, notification=lambda *a, **o: None)
                    self.sut.ask()
                    self.assertEqual(asked[0][1]['preselect'], LOOKS.index(now))
                    self.assertEqual([('עכשיו' in row) for row in asked[0][0][1]], [look == now for look in LOOKS])
                    self.assertLook(LOOKS[k] if k >= 0 else now)
                    self.assertEqual(self.chosen, LOOKS[k] if k >= 0 else now)

    def third(self, log, chosen='living', fault=None):
        """Kodi has closed twice while the new look opened. Now it starts again, into the quiet window. Returns what was asked of Kodi, and what the viewer was told."""
        self.fresh()
        self.fault, self.chosen, self.notes, asked, told = fault, chosen, [], [], []
        self.props.clear()
        self.props['living.safe'] = 'first'       # behind the login screen the skin is about to be loaded once more
        waits = []

        def wait(n):
            waits.append(n)
            if len(waits) == 3:
                self.assertEqual(asked, [], 'nothing is touched before that')
                self.props['living.safe'] = 'go'
            return False
        old = self.root.parent / 'kodi.old.log'
        old.write_bytes(log) if log is not None else old.unlink(missing_ok=True)

        def builtin(name, wait=False):
            asked.append(name)
            self.builtin(name, wait)

        def has(c):
            if c == 'Window.IsActive(1175)':        # (the window itself opens the home as soon as the skin is loaded again)
                return not {'ReloadSkin()', 'ReplaceWindow(home)'} & set(asked)
            return c == 'Window.IsVisible(home) + !System.HasActiveModalDialog' or self.has(c)
        path = lambda n: str(old) if n == 'special://logpath/kodi.old.log' else str(self.root if n == 'special://skin/' else self.root.parent / 'addons')
        with mock.patch.object(self.sut.xbmc, 'executebuiltin', builtin), mock.patch.object(self.sut.xbmc, 'getCondVisibility', has), \
                mock.patch.object(self.sut.xbmcvfs, 'translatePath', path), mock.patch.object(self.sut.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(ok=lambda *a: told.append(a))), \
                mock.patch.object(self.sut.xbmc, 'Monitor', lambda: types.SimpleNamespace(waitForAbort=wait)):
            self.sut.safe()
        self.assertEqual(asked[0], 'Skin.Reset(LivingStarts)', 'whatever happens then, the next start counts from the beginning')
        self.assertEqual(self.props['living.safe'], 'done', 'the window opens the home when Kodi shows it again')
        return asked, told

    def test_two_starts_that_broke_off_bring_the_look_before_it_back(self):
        for log in (None, b'', b'info <general>: Loading skin file: Home.xml', b'Exiting the application...' + b' ' * 70000):
            with self.subTest(log=log and log[:20]):
                asked, told = self.third(log)
                self.assertLook('onyx4')
                self.assertEqual(self.chosen, 'onyx4')
                self.assertIn('ReloadSkin()', asked)
                self.assertEqual(len(told), 1)
                self.assertIn('החלפת מראה', told[0][1])
                self.assertClean()

    def test_another_look_begins_with_a_clean_count(self):
        for self.counted in (True, False):
            self.begin('living')
            self.props['living.count'] = '1'
            asked = self.asked(lambda: self.sut.change('onyx3', False))
            self.assertEqual(asked[-1], 'ReloadSkin()')
            self.assertEqual('Skin.Reset(LivingStarts)' in asked, self.counted, 'with several profiles there is no count, and nothing is written for nothing')
            self.assertNotIn('living.count', self.props)

    def asked(self, act):
        said = []
        with mock.patch.object(self.sut.xbmc, 'executebuiltin', lambda name, wait=False: said.append(name) or self.builtin(name, wait)):
            act()
        return said

    def test_a_home_that_asks_writes_no_choice(self):
        """An update had put the files of the new look in, and this profile chose an older one long ago."""
        self.begin('living')
        self.chosen = 'onyx3'
        self.assertEqual(self.asked(lambda: self.sut.change('onyx3', True, False)), ['ReloadSkin()'])
        self.assertLook('onyx3')

    def test_another_profile_comes_in_while_a_home_asks(self):
        """Behind the "who is watching" screen the first home opens with the settings of the profile before: it asks for the look of somebody else.
        What is written after the right profile has come in would take away what this one chose, or all of its settings."""
        steps = self.steps('living', 'onyx3')
        for moment in (0, 1, steps // 2, steps):
            with self.subTest(moment=moment):
                self.begin('onyx3')
                self.chosen = 'living'

                def comes(kind, at, args):
                    if at == moment:
                        self.chosen = 'onyx3'

                def rest(n):
                    if not moment:
                        self.chosen = 'onyx3'
                self.fault = comes
                with mock.patch.object(self.sut.xbmc, 'sleep', rest):
                    asked = self.asked(lambda: self.sut.change('living', True, False))
                self.fault = None
                self.assertEqual(asked, ['ReloadSkin()'] if moment else [], 'the next home asks again, for the right one')
                self.assertEqual(self.chosen, 'onyx3')
                if not moment:
                    self.assertLook('onyx3')
                self.start()
                self.assertLook('onyx3')
                self.assertEqual(self.chosen, 'onyx3')
                self.assertClean()

    def test_who_writes_the_choice(self):
        """The viewer in the settings and in the welcome window, and the quiet window; never a home."""
        source = SUT.read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'(?<!def )change\((.+)\)\s', source.replace('change(before if', 'change(before if')), ["chosen(), True, False", "before if before != 'living' else 'onyx4', True", 'rows[k][0], False', 'what, not say, say'])

    def test_when_the_window_never_says_go_it_goes_on(self):
        self.fresh()
        self.chosen, asked = 'living', []
        self.props.clear()
        with mock.patch.object(self.sut.xbmc, 'executebuiltin', lambda name, wait=False: asked.append(name) or self.builtin(name, wait)), mock.patch.object(self.sut.xbmcgui, 'Dialog', lambda: types.SimpleNamespace(ok=lambda *a: None)):
            self.sut.safe()
        self.assertLook('onyx4')

    def test_somebody_who_closed_kodi_at_once_keeps_the_new_look(self):
        asked, told = self.third(b'x' * 9000 + b'info <general>: unload sections\ninfo <general>: Exiting the application...\n')
        self.assertLook('living')
        self.assertEqual((asked, told, self.chosen), (['Skin.Reset(LivingStarts)', 'ReplaceWindow(home)'], [], 'living'))

    def test_a_profile_with_an_older_look_gets_its_own(self):          # an update had put the files of the new one in
        asked, told = self.third(None, 'classic')
        self.assertLook('classic')
        self.assertEqual((told, self.chosen), ([], 'classic'), 'nothing to tell: this is what was chosen')

    def test_when_the_look_cannot_be_changed_a_home_is_opened_all_the_same(self):
        def full(kind, at, args):
            raise OSError(28, 'no space left')
        asked, told = self.third(None, fault=full)
        self.assertLook('living')
        self.assertEqual((asked[-1], told, self.chosen), ('ReplaceWindow(home)', [], 'living'))


LOOKS = ('living', 'onyx4', 'onyx3', 'classic')
CHOICE = {'onyx4': 'LivingOnyx4', 'onyx3': 'LivingOnyx3', 'classic': 'LivingClassic'}
PAIRS = [(a, b) for a in LOOKS for b in LOOKS if a != b]
if __name__ == '__main__': unittest.main()
