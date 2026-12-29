"""Exercise favourites refresh and skin/service transitions on a fake profile."""

import importlib.util
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'plugin.program.orderfavourites-hebrew/favourites_generator.py'
spec = importlib.util.spec_from_file_location('favourites_generator', MODULE)
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


class _VFS:
    def __init__(self, root):
        self.root = Path(root)

    def translatePath(self, special):
        return str(self.root / special.split('special://', 1)[1])

    def exists(self, special):
        return Path(self.translatePath(special)).exists()

    def File(self, special, mode='r'):
        path = Path(self.translatePath(special))
        path.parent.mkdir(parents=True, exist_ok=True)
        return open(path, mode, encoding='utf-8', newline='')       # (Kodi reads a file as it is)


class _Visibility:
    def __init__(self):
        self.active = {'umbrella', 'mdblist', 'trakt', 'tmdb'}

    def is_service_active(self, name):
        if name.startswith('!'):
            return not self.is_service_active(name[1:])
        return name in self.active


def _items(xml):
    return list(ET.fromstring(xml))


def _names(xml):
    return [i.get('name') for i in _items(xml)]


class _Kodi:
    """The list Kodi holds: read once from the file, written over it whole with every change of the viewer's (21.3 and 22.0rc2)."""
    LOGERROR = LOGINFO = 0

    def __init__(self, installed, skin='skin.fentastic', deaf=False):
        self.installed, self.skin, self.deaf, self.asked = installed, skin, deaf, []
        self.start()

    def start(self):
        self.rows = _items(self.installed.read_text('utf8')) if self.installed.exists() else []

    def write(self):
        root = ET.Element('favourites'); root.extend(self.rows)
        self.installed.parent.mkdir(parents=True, exist_ok=True)
        self.installed.write_text(ET.tostring(root, encoding='unicode'), 'utf8')

    def add(self, name, action, thumb=''):
        self.rows.append(ET.Element('favourite', dict({'name': name}, **({'thumb': thumb} if thumb else {}))))
        self.rows[-1].text = action
        self.write()

    def remove(self, *names):
        self.rows = [i for i in self.rows if i.get('name') not in names]
        self.write()

    def getSkinDir(self):
        return self.skin

    def log(self, *_):
        pass

    def address(self, row):
        said = re.fullmatch(r'ActivateWindow\(10025,"(.+)",return\)', row.text)
        return said and said.group(1)

    def executeJSONRPC(self, text):
        said = json.loads(text); method, params = said['method'], said['params']
        self.asked.append(method)
        if method == 'Favourites.GetFavourites':
            result = {'favourites': [dict({'title': row.get('name'), 'type': 'window' if self.address(row) else 'unknown'},
                                          **({'windowparameter': self.address(row)} if self.address(row) else {})) for row in self.rows]}
        elif self.deaf:
            return json.dumps({'id': 1, 'jsonrpc': '2.0', 'error': {'code': -32602, 'message': 'Invalid params.'}})
        else:                   # AddFavourite takes away what has this address already
            assert params['type'] == 'window' and params['window'] == '10025', params
            there = [row for row in self.rows if self.address(row) == params['windowparameter']]
            if there:
                self.rows.remove(there[0]); self.write()
            else:
                self.add(params['title'], 'ActivateWindow(10025,"%s",return)' % params['windowparameter'], params['thumbnail'])
            result = 'OK'
        return json.dumps({'id': 1, 'jsonrpc': '2.0', 'result': result})


class FavouritesGeneratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_vfs = generator.xbmcvfs
        self.old_visibility = generator._VIS_MGR
        self.vfs = _VFS(self.tmp.name)
        self.visibility = _Visibility()
        generator.xbmcvfs = self.vfs
        generator._VIS_MGR = self.visibility
        self.addCleanup(self._restore)

    def _restore(self):
        generator.xbmcvfs = self.old_vfs
        generator._VIS_MGR = self.old_visibility
        generator.xbmc = None

    def _kodi(self, **kw):
        generator.xbmc = _Kodi(self._installed(), **kw)
        return generator.xbmc

    def _state(self, **change):
        path = Path(generator._state_file())
        state = json.loads(path.read_text('utf8'))
        if change:
            state.update(change)
            path.write_text(json.dumps({k: v for k, v in state.items() if v is not None}), 'utf8')
        return state

    def _installed(self):
        return Path(self.vfs.translatePath(generator.FAVOURITES_PATH))

    def _refresh(self, skin='skin.fentastic'):
        return generator.generate_favourites_xml(skin, merge=True, write=True)

    def test_user_order_edits_additions_and_deletions_survive_all_skin_switches(self):
        first = self._refresh()
        root = ET.fromstring(first)
        pov = root[0]
        root.remove(pov)
        pov.set('thumb', 'special://user/custom.png')
        root.append(pov)
        removed_name = '[B]הסרטים שלי (MDBList)[/B]'
        for item in list(root):
            if item.get('name') == removed_name:
                root.remove(item)
        root.append(ET.fromstring(
            '<favourite name="My own" thumb="mine.png">RunAddon("mine")</favourite>'))
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf-8')

        second = self._refresh()
        self.assertEqual(_items(second)[-2].get('name'), '[B]POV[/B]')
        self.assertEqual(_items(second)[-2].get('thumb'), 'special://user/custom.png')
        self.assertEqual(_items(second)[-1].get('name'), 'My own')
        self.assertNotIn(removed_name, [i.get('name') for i in _items(second)])

        af3 = self._refresh('skin.arctic.fuse.3')
        self.assertEqual(_items(af3)[-2].get('name'), '[B]POV[/B]')
        self.assertNotIn('[B]הסדרות שלי (MDBList)[/B]',
                         [i.get('name') for i in _items(af3)])
        back = self._refresh()
        self.assertIn('[B]הסדרות שלי (MDBList)[/B]',
                      [i.get('name') for i in _items(back)])
        self.assertNotIn(removed_name, [i.get('name') for i in _items(back)])

    def test_conditional_service_tile_goes_and_returns_without_losing_user_tiles(self):
        self._refresh()
        self.visibility.active.remove('umbrella')
        hidden = self._refresh()
        self.assertFalse(any('Umbrella' in i.get('name') for i in _items(hidden)))
        self.visibility.active.add('umbrella')
        visible = self._refresh()
        self.assertEqual(sum('Umbrella' in i.get('name') for i in _items(visible)), 2)

    def test_deletion_before_service_disconnect_survives_reconnection(self):
        first = self._refresh()
        root = ET.fromstring(first)
        for item in list(root):
            if 'Umbrella' in item.get('name') or '(Trakt)' in item.get('name'):
                root.remove(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self.visibility.active -= {'umbrella', 'trakt'}
        self._refresh()
        self.visibility.active |= {'umbrella', 'trakt'}
        restored = _items(self._refresh())
        self.assertEqual(sum('Umbrella' in i.get('name') for i in restored), 0)
        self.assertEqual(sum('(Trakt)' in i.get('name') for i in restored), 0)

    def test_legacy_explicit_deletions_are_not_reset_by_update(self):
        first = self._refresh(); root = ET.fromstring(first)
        names = {i.get('name') for i in root if 'Umbrella' in i.get('name') or i.get('name') in (
            '[B]הסרטים שלי (Trakt)[/B]', '[B]סדרות חדשות[/B]')}
        self.assertEqual(len(names), 4)
        for item in list(root):
            if item.get('name') in names: root.remove(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self._state(layout_version=2, deleted=sorted(names), seen=None, known=None)
        restored=self._refresh()
        self.assertFalse(names & {i.get('name') for i in _items(restored)})
        # Deliberate removals following migration stay removed on later boots.
        root=ET.fromstring(restored)
        for item in list(root):
            if item.get('name') in names: root.remove(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self.assertFalse(names & {i.get('name') for i in _items(self._refresh())})

    def test_an_accounts_lists_that_went_together_come_back_once(self):
        # A viewer, 28 Dec 2026: "the lists of TMDb are gone from the favourites". Kodi had written its own list over them,
        # and that was taken for a removal, for good. From now on it is known what Kodi holds.
        first = self._refresh()
        lists = ['[B]הסדרות שלי (TMDB)[/B]', '[B]הסרטים שלי (TMDB)[/B]']
        gone = lists + ['povil.tile:my_shows_tmdb', 'povil.tile:my_movies_tmdb', '[B]הסרטים שלי (Trakt)[/B]', 'povil.tile:my_movies_trakt']
        for before in (dict(deleted=gone), dict(deleted=gone[4:])):     # already marked as removed, or about to be
            with self.subTest(before=len(before['deleted'])):
                self._installed().write_text(first, 'utf8')
                self._state(layout_version=4, seen=None, known=None, **before)
                kodi = self._kodi()
                kodi.remove(*lists, '[B]הסרטים שלי (Trakt)[/B]')
                back = _names(self._refresh())
                self.assertEqual(back, [n for n in _names(first) if n != '[B]הסרטים שלי (Trakt)[/B]'])      # each in its place
                kodi.start(); kodi.remove(*lists); self._refresh()      # removed on purpose: now for good
                kodi.start(); self.assertFalse(set(lists) & set(_names(self._refresh())))

    def test_a_new_accounts_lists_outlast_the_viewers_next_own_shortcut(self):
        for deaf in (False, True):              # (an old or busy Kodi may not take them)
            with self.subTest(deaf=deaf):
                Path(generator._state_file()).unlink(missing_ok=True); self._installed().unlink(missing_ok=True)
                self.visibility.active.discard('tmdb')
                self._kodi(); before = self._refresh()
                kodi = self._kodi(deaf=deaf)
                self.visibility.active.add('tmdb')
                after = self._refresh()
                new = [n for n in _names(after) if n not in _names(before)]
                self.assertEqual(new, ['[B]הסדרות שלי (TMDB)[/B]', '[B]הסרטים שלי (TMDB)[/B]'])
                self.assertEqual(self._installed().read_text('utf8'), after)        # in their places, whatever Kodi has written
                kodi.add('Mine', 'ActivateWindow(10025,"plugin://x/?my=list",return)')
                self.assertEqual(set(new) <= set(_names(self._installed().read_text('utf8'))), not deaf)
                rows = _names(self._refresh())
                self.assertTrue(set(new + ['Mine']) <= set(rows)); self.assertEqual(len(rows), len(set(rows)))
                self.assertEqual(self._state()['deleted'], [])
                kodi.start(); self._refresh()
                kodi.remove(new[0]); self._refresh(); kodi.start()          # and what the viewer takes away stays away
                self.assertNotIn(new[0], _names(self._refresh())); self.assertIn(new[1], _names(self._refresh()))

    def test_what_the_viewer_changes_in_this_very_moment_stays(self):
        """Kodi writes its list over the file at once.  Whoever had read the file before that wrote the old one back."""
        new = {'tmdb': {'[B]הסדרות שלי (TMDB)[/B]', '[B]הסרטים שלי (TMDB)[/B]'}, 'umbrella': {'[B][COLOR orange]Umbrella[/COLOR][/B]'}}
        # (1: before the first writing, while the disk has it already; 2: the same with the second one, after Kodi has been told)
        for service, nth, moment, change in [('tmdb', 2, moment, change) for moment in ('_merge_favourites', '_tell_kodi', 1, 2)
                                             for change in ('add', 'remove', 'move')] + [
                                             ('umbrella', 1, moment, change) for moment in ('_merge_favourites', 1) for change in ('add', 'remove', 'move')]:
            with self.subTest(service=service, moment=moment, change=change):
                Path(generator._state_file()).unlink(missing_ok=True); self._installed().unlink(missing_ok=True)
                self.visibility.active.update(new); self.visibility.active.discard(service)
                self._kodi(); away = _names(self._refresh())[nth]
                kodi, times = self._kodi(), [moment if type(moment) is int else 1]
                where = (generator.os, 'fsync') if type(moment) is int else (generator, moment)
                native = getattr(*where)
                self.visibility.active.add(service)

                def meanwhile(*args, **kw):
                    times[0] -= 1
                    if not times[0]:
                        if change == 'add': kodi.add('Mine', 'ActivateWindow(10025,"plugin://x/?my=list",return)')
                        elif change == 'remove': kodi.remove(away)
                        else: kodi.rows.insert(0, kodi.rows.pop()); kodi.write(); moved.append(kodi.rows[0].get('name'))
                    return native(*args, **kw)
                moved = []
                with mock.patch.object(*where, meanwhile):
                    self._refresh()
                self.assertLess(times[0], 1)
                for _ in range(2):              # as it stands now, and after another start of Kodi
                    rows = _names(self._installed().read_text('utf8'))
                    self.assertEqual('Mine' in rows, change == 'add', rows)
                    self.assertEqual(away in rows, change != 'remove', rows)
                    self.assertEqual(rows[:1] == moved, change == 'move', rows)
                    self.assertLessEqual(new[service], set(rows)); self.assertEqual(len(rows), len(set(rows)))
                    kodi.start(); self._refresh()

    def test_a_shortcut_of_the_viewers_own_to_the_same_list_is_not_taken_away(self):
        self.visibility.active.discard('tmdb')
        kodi = self._kodi(); first = self._refresh(); kodi.start()
        config = generator._load_config(); action = config['tiles']['my_movies_tmdb']['action']
        kodi.add('My films', action)
        self.visibility.active.add('tmdb')
        rows = self._refresh()
        self.assertIn('My films', [i.get('name') for i in kodi.rows]); self.assertIn('My films', _names(rows))
        self.assertEqual(sum(i.text == action for i in _items(rows)), 1)
        kodi.asked.clear()
        own = next(i for i in kodi.rows if i.get('name') == 'My films')
        told = []
        generator._tell_kodi([i for i in _items(rows) if i.text == action], [('Known to Kodi alone', kodi.address(own))], told)
        self.assertEqual((kodi.asked, told), ([], []))

    def test_the_wizard_that_kodi_runs_is_asked_and_not_an_old_one_inside_the_app(self):
        """Our Android app of Kodi 21 carries the Wizard of the day it was made: every shortcut with a condition was gone at every start."""
        ident = 'plugin.program.kodipovilwizard'
        def put(place, version, answer):
            folder = Path(self.vfs.translatePath('special://%s/addons/%s' % (place, ident)))
            (folder / 'resources/libs/patches').mkdir(parents=True, exist_ok=True)
            (folder / 'addon.xml').write_text('<?xml version="1.0"?>\n<addon id="%s" name="x"\n version="%s"/>' % (ident, version), 'utf8')
            if answer is not None:
                (folder / 'resources/libs/patches/pov_visibility_mgr.py').write_text(
                    'def is_service_active(name): return name in %r\n' % (answer,), 'utf8')
        def rows():
            generator._VIS_MGR = None
            path = list(sys.path)
            with mock.patch.dict(sys.modules):
                sys.modules.pop('pov_visibility_mgr', None)
                sys.path[:] = [p for p in path if not (Path(p) / 'pov_visibility_mgr.py').is_file()]     # (other tests' folders)
                try: return _names(self._refresh())
                finally: sys.path[:] = path
        all_of_them = _names(self._refresh()); lists = [n for n in all_of_them if '(TMDB)' in n]
        with_a_condition = [t['name'] for t in generator._load_config()['tiles'].values() if t.get('condition')]
        put('xbmc', '0.5.0', None); put('home', '0.5.115', ('umbrella', 'mdblist', 'trakt', 'tmdb'))
        self.assertEqual(rows(), all_of_them)
        # what the version before did there: all of them gone, as if no account were connected. They come back, each to its place.
        generator._VIS_MGR = types.SimpleNamespace(is_service_active=lambda name: False)
        self.assertFalse(set(with_a_condition) & set(_names(self._refresh())))
        self.assertEqual(rows(), all_of_them)
        # the Kodi 22 app: the higher version runs, and the viewer's copy when they are equal
        for inside, theirs, lists_there in (('0.5.115.1', '0.5.115', False), ('0.5.115.1', '0.5.116', True), ('0.5.116', '0.5.116', True), ('0.10.0', '0.9.9', False)):
            put('xbmc', inside, ('umbrella',)); put('home', theirs, ('umbrella', 'mdblist', 'trakt', 'tmdb'))
            self.assertEqual(set(lists) <= set(rows()), lists_there, (inside, theirs))
        (Path(self.vfs.translatePath('special://home/addons/' + ident)) / 'addon.xml').unlink()         # only the app has one
        self.assertFalse(set(lists) & set(rows()))

    def test_a_tile_that_comes_back_goes_to_its_own_place_also_at_the_head_of_the_row(self):
        everything = _names(self._refresh()); config = generator._load_config()
        for service in ('umbrella', 'tmdb', 'trakt', 'mdblist'):
            self.visibility.active.discard(service)
            less = _names(self._refresh()); self.assertLess(len(less), len(everything))
            self.visibility.active.add(service)
            self.assertEqual(_names(self._refresh()), everything, service)
        first = [generator._tile_xml(config, key, {}) for key in ('umbrella', 'my_shows_tmdb', 'my_shows_trakt')]
        desired = generator._parse_favourites('<favourites>%s</favourites>' % ''.join(first), 'desired')[0]
        for there, wanted in (('<favourite name="Mine">RunAddon("mine")</favourite>' + first[2], [1]), ('<favourite name="Mine">RunAddon("mine")</favourite>', [1]), ('', [0])):
            root = generator._parse_favourites('<favourites>%s</favourites>' % there, 'existing')[0]
            generator._insert_in_place(root, desired[0], desired)
            self.assertEqual([i for i, row in enumerate(root) if 'Umbrella' in row.get('name')], wanted, there)

    def test_nothing_goes_while_nobody_can_say_whether_the_account_is_connected(self):
        kodi = self._kodi(); first = self._refresh(); kodi.start()
        self.visibility.connection = lambda name: None if name == 'tmdb' else self.visibility.is_service_active(name)
        self.visibility.active.discard('tmdb')
        self.assertEqual(_names(self._refresh()), _names(first))
        self.assertEqual(self._refresh('skin.arctic.fuse.3').count('(TMDB)'), 0)
        self.assertEqual(self._refresh().count('(TMDB)'), 0)            # nor does it come while nobody knows
        del self.visibility.connection
        self.assertEqual(self._refresh().count('(TMDB)'), 0)
        self.visibility.active.add('tmdb'); self.assertEqual(sorted(_names(self._refresh())), sorted(_names(first)))
        with mock.patch.object(generator, '_vis_mgr', return_value=None):        # the Wizard itself is just being exchanged
            self.assertEqual(sorted(_names(self._refresh())), sorted(_names(first)))

    def test_what_kodi_writes_back_as_it_was_before_is_still_the_builds(self):
        self._kodi(); self._refresh(); kodi = self._kodi()
        config = generator._load_config()
        config['tiles']['shows_new']['icon'] = 'New.png'
        with mock.patch.object(generator, '_load_config', return_value=config):
            new = self._refresh()
            self.assertIn('New.png', new)
            self.visibility.active.discard('trakt')
            self.assertNotIn('(Trakt)', self._refresh())
            kodi.add('Mine', 'RunAddon("mine")')            # Kodi's whole list: the old picture, the lists of the account that left
            self.assertIn('(Trakt)', self._installed().read_text('utf8')); self.assertNotIn('New.png', self._installed().read_text('utf8'))
            rows = self._refresh()
            self.assertIn('New.png', rows); self.assertNotIn('(Trakt)', rows); self.assertIn('Mine', _names(rows))

    def test_kodi_is_asked_only_about_the_profile_and_told_only_for_the_skin_that_is_on(self):
        self._kodi(); self._refresh('skin.arctic.fuse.3')
        kodi = self._kodi(skin='skin.arctic.fuse.3'); self._refresh()
        self.assertEqual(kodi.asked, ['Favourites.GetFavourites'])
        kodi.asked.clear()
        with mock.patch.object(generator, 'FAVOURITES_PATH', 'special://another/favourites.xml'), \
                mock.patch.object(generator, 'STATE_PATH', 'special://another/state.json'):
            self._refresh()
        self.assertEqual(kodi.asked, [])

    def test_a_shortcut_whose_picture_has_gone_shows_the_builds_own_of_that_name(self):
        """The owner's phone, 29 Dec 2026: the first builds had their pictures in media/build_icons, and that folder does not come into the new app."""
        old, ours = 'special://home/media/build_icons/', 'special://home/media/povil_icons/'
        for name in ('Order_Favorites.png', 'twilight_send_log.png', 'fast_update_pov_il.png', 'Connect_Services.png'):
            path = Path(self.vfs.translatePath(ours + name)); path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'x')
        still = Path(self.vfs.translatePath(old + 'here/Connect_Services.png')); still.parent.mkdir(parents=True); still.write_bytes(b'x')
        shown = {'gone': (old + 'Order_Favorites/Order_Favorites.png', ours + 'Order_Favorites.png'), 'deeper': (old + 'Twilight/Send_Log/twilight_send_log.png', ours + 'twilight_send_log.png'),
                 'another name': (old + 'fast_update.png', ours + 'fast_update_pov_il.png'), 'another kind': (old + 'x/twilight_connect_services.jpg', ours + 'Connect_Services.png'),
                 'still there': (old + 'here/Connect_Services.png',) * 2, 'nobody has it': (old + 'mine.png',) * 2, 'an address': ('https://example.org/Order_Favorites.png',) * 2,
                 'an add-on': ('special://home/addons/x/Order_Favorites.png',) * 2, 'ours that is on its way': (ours + 'later.png',) * 2, 'a folder': (old,) * 2, 'none': ('',) * 2}
        self._refresh()
        kodi = self._kodi()
        for name, (picture, _) in shown.items():
            kodi.add(name, 'RunAddon(plugin.%s)' % name.replace(' ', '.'), picture)
        now = {item.get('name'): item for item in _items(self._refresh())}
        self.assertEqual({name: now[name].get('thumb') or '' for name in shown}, {name: good for name, (_, good) in shown.items()})
        self.assertEqual({name: now[name].text for name in shown}, {name: 'RunAddon(plugin.%s)' % name.replace(' ', '.') for name in shown})
        self.assertEqual({item.get('name'): item.get('thumb') or '' for item in _items(self._installed().read_text('utf8')) if item.get('name') in shown},
                         {name: good for name, (_, good) in shown.items()}, 'and it is written down: the home of Onyx reads the file')

    def test_the_pictures_of_the_first_builds_are_known(self):
        folder = ROOT / 'plugin.program.orderfavourites-hebrew/resources/media/povil_icons'
        for name in generator._OTHERWISE.values():
            self.assertTrue((folder / name).is_file(), name)
        config = json.loads((ROOT / 'plugin.program.orderfavourites-hebrew/resources/favourites_config.json').read_text('utf8'))
        self.assertEqual(config['icon_base'], 'special://home/media/povil_icons/')

    def test_every_tile_is_one_that_kodi_can_name(self):
        # Kodi leaves an action without a parameter out when it is asked what it holds: such a tile could never be removed.
        for key, tile in generator._load_config()['tiles'].items():
            self.assertRegex(tile['action'], r'^\w+\(.+\)$', key)
            if set(generator._conditions(tile)) & set(generator.ACCOUNTS):
                self.assertRegex(tile['action'], r'^ActivateWindow\(10025,"[^"]+",return\)$', key)

    def test_deleted_tile_stays_deleted_across_label_and_action_update(self):
        import json
        first = self._refresh()
        root = ET.fromstring(first)
        tile = next(i for i in root if i.get('name') == '[B]סדרות חדשות[/B]')
        root.remove(tile)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self._refresh()
        config = generator._load_config()
        config['tiles']['shows_new']['name'] = '[B]סדרות חדשות — מעודכן[/B]'
        config['tiles']['shows_new']['action'] = tile.text.replace('tmdb_tv_premieres', 'tmdb_tv_recent')
        with mock.patch.object(generator, '_load_config', return_value=config):
            for _ in range(3):
                self.assertFalse(any('סדרות חדשות' in i.get('name') for i in _items(self._refresh())))
        state = json.loads(Path(generator._state_file()).read_text('utf8'))
        self.assertIn('povil.tile:shows_new', state['deleted'])

    def test_rename_keeps_user_tile_without_adding_duplicate(self):
        first = self._refresh()
        root = ET.fromstring(first)
        item = next(i for i in root if i.get('name') == '[B]סדרות חדשות[/B]')
        item.set('name', 'My renamed shows')
        item.set('thumb', 'custom.png')
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        rows = _items(self._refresh())
        self.assertEqual(sum('action=tmdb_tv_premieres' in i.text for i in rows), 1)
        self.assertTrue(any(i.get('name') == 'My renamed shows' and i.get('thumb') == 'custom.png' for i in rows))

    def test_untouched_label_upgrade_does_not_duplicate_or_move_tile(self):
        first = self._refresh()
        config = generator._load_config()
        config['tiles']['shows_new']['name'] = '[B]Updated new shows[/B]'
        with mock.patch.object(generator, '_load_config', return_value=config):
            rows = _items(self._refresh())
        old = [i.get('name') for i in _items(first)]
        new = [i.get('name') for i in rows]
        self.assertEqual(new, ['[B]Updated new shows[/B]' if n == '[B]סדרות חדשות[/B]' else n for n in old])

    def test_delete_before_skin_excludes_tile_stays_deleted_on_return(self):
        self._refresh()
        root = ET.fromstring(self._installed().read_text('utf8'))
        name = '[B]הסדרות שלי (MDBList)[/B]'
        root[:] = [i for i in root if i.get('name') != name]
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self._refresh('skin.arctic.fuse.3')
        self.assertNotIn(name, [i.get('name') for i in _items(self._refresh())])

    def test_explicit_readd_clears_stable_deletion(self):
        first = self._refresh()
        root = ET.fromstring(first)
        tile = next(i for i in root if i.get('name') == '[B]סדרות חדשות[/B]')
        root.remove(tile)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self._refresh()
        root = ET.fromstring(self._installed().read_text('utf8'))
        root.append(tile)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        self.assertEqual(_items(self._refresh())[-1].get('name'), tile.get('name'))

    def test_concurrent_refreshes_serialize_xml_and_baseline(self):
        import threading, time
        original=generator._generate_favourites_xml
        active=[0]; peak=[0]; results=[]
        def run(*args):
            active[0]+=1;peak[0]=max(peak[0],active[0]);time.sleep(.08)
            try: return original(*args)
            finally: active[0]-=1
        with mock.patch.object(generator, '_generate_favourites_xml', side_effect=run):
            threads=[threading.Thread(target=lambda:results.append(self._refresh())) for _ in range(2)]
            for thread in threads: thread.start()
            for thread in threads: thread.join(5)
        self.assertEqual(peak[0],1);self.assertEqual(len(results),2)
        self.assertTrue(all(result for result in results))
        baseline,_=generator._load_state()
        self.assertEqual({i.get('name') for i in _items(baseline)},
                         {i.get('name') for i in _items(self._installed().read_text('utf8'))})

    def test_connecting_mdblist_inserts_each_tile_in_its_personal_group(self):
        self.visibility.active.remove('mdblist')
        first = self._refresh('skin.povil.onyx')
        before = [i.get('name') for i in _items(first)]
        self.visibility.active.add('mdblist')
        after = [i.get('name') for i in _items(self._refresh('skin.povil.onyx'))]
        for media in ('הסרטים', 'הסדרות'):
            mdbl = '[B]%s שלי (MDBList)[/B]' % media
            pov = '[B]%s שלי (POV)[/B]' % media
            self.assertEqual(after.index(mdbl), after.index(pov) + 1)
        self.assertEqual([n for n in after if n in before], before)

    def test_legacy_appended_mdblist_tiles_repaired_once_and_edits_preserved(self):
        import json
        first = self._refresh()
        root = ET.fromstring(first)
        for item in list(root):
            if 'action=mdblist_my_' in (item.text or ''):
                root.remove(item)
                root.append(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        state_path = Path(generator._state_file())
        state = json.loads(state_path.read_text('utf8'))
        state.pop('layout_version')
        state_path.write_text(json.dumps(state), 'utf8')
        repaired = self._refresh()
        self.assertEqual([i.get('name') for i in _items(repaired)], [i.get('name') for i in _items(first)])
        root = ET.fromstring(repaired)
        item = next(i for i in root if 'action=mdblist_my_movies' in (i.text or ''))
        root.remove(item)
        root.append(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        # A later deliberate move stays authoritative on every refresh.
        self.assertEqual(_items(self._refresh())[-1].get('name'), item.get('name'))

    def test_legacy_edited_mdblist_tail_is_not_moved(self):
        import json
        first = self._refresh()
        root = ET.fromstring(first)
        item = next(i for i in root if 'action=mdblist_my_movies' in (i.text or ''))
        root.remove(item)
        item.set('thumb', 'my-icon.png')
        root.append(item)
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        path = Path(generator._state_file())
        state = json.loads(path.read_text('utf8')); state.pop('layout_version')
        path.write_text(json.dumps(state), 'utf8')
        self.assertEqual(_items(self._refresh())[-1].get('thumb'), 'my-icon.png')

    def test_user_favourites_sharing_a_name_do_not_block_refresh(self):
        # field log, Oct 2026: two favourites with one name ("ambiguous") made
        # every refresh give up, so a newly connected TorBox never got its tile
        self.visibility.active.discard('torbox')
        root = ET.fromstring(self._refresh())
        for ep in ('a', 'b'):
            ET.SubElement(root, 'favourite', name='Pilot').text = 'PlayMedia("plugin://x/?ep=%s")' % ep
        ET.SubElement(root, 'favourite', name='NoAction').text = ''
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf-8')
        self.visibility.active.add('torbox')
        rows = _items(self._refresh())
        self.assertEqual(sum('TorBox' in (i.get('name') or '') for i in rows), 1)
        pilots = [i.text for i in rows if i.get('name') == 'Pilot']
        self.assertEqual(pilots, ['PlayMedia("plugin://x/?ep=a")', 'PlayMedia("plugin://x/?ep=b")'])
        self.assertEqual(sum(i.get('name') == 'NoAction' for i in rows), 1)
        before = self._installed().read_bytes()
        self.assertIsNotNone(self._refresh())
        self.assertEqual(self._installed().read_bytes(), before)
        self.visibility.active.discard('torbox')
        rows = _items(self._refresh())
        self.assertEqual(sum('TorBox' in (i.get('name') or '') for i in rows), 0)
        self.assertEqual(sum(i.get('name') == 'Pilot' for i in rows), 2)

    def test_bad_existing_xml_is_never_overwritten(self):
        self._refresh()
        self._installed().write_text('<favourites><broken', 'utf-8')
        self.assertIsNone(self._refresh())
        self.assertEqual(self._installed().read_text('utf-8'), '<favourites><broken')

    def test_failed_atomic_replace_keeps_existing_file(self):
        self._refresh()
        before = self._installed().read_bytes()
        with mock.patch.object(generator.os, 'replace', side_effect=OSError('disk busy')):
            self.assertIsNone(self._refresh('skin.arctic.fuse.3'))
        self.assertEqual(self._installed().read_bytes(), before)

    def test_stable_startup_does_not_rewrite_favourites(self):
        self._refresh()
        self._refresh()  # normalise the XML produced by the initial seed
        before = self._installed().read_bytes()
        with mock.patch.object(generator, '_write_favourites',
                               side_effect=AssertionError('unnecessary write')):
            self.assertIsNotNone(self._refresh())
        self.assertEqual(self._installed().read_bytes(), before)

    def test_first_run_preserves_preexisting_named_tile_and_custom_item(self):
        self._installed().parent.mkdir(parents=True, exist_ok=True)
        self._installed().write_text(
            '<favourites><favourite name="[B]POV[/B]" thumb="mine.png">'
            'RunAddon("plugin.video.pov")</favourite><favourite name="Mine" '
            'thumb="mine.png">RunAddon("mine")</favourite></favourites>', 'utf-8')
        rows = _items(self._refresh())
        self.assertEqual(rows[0].get('thumb'), 'mine.png')
        self.assertEqual(rows[1].get('name'), 'Mine')
        self.assertEqual(sum(i.get('name') == '[B]POV[/B]' for i in rows), 1)

    def test_umbrella_search_and_mdblist_routes_across_four_skins(self):
        for skin in ('skin.estuary', 'skin.fentastic', 'skin.povil.onyx'):
            rows = _items(generator.generate_favourites_xml(
                skin, merge=False, write=False))
            actions = [item.text for item in rows]
            self.assertTrue(any('RunAddon("plugin.video.umbrella")' == a
                                for a in actions), skin)
            self.assertTrue(any('action=search_provider' in a for a in actions), skin)
            for kind in ('movies', 'tvshows'):
                self.assertTrue(any('action=mdblist_my_' + kind in a
                                    for a in actions), skin)
                self.assertTrue(any('action=favorites_' + kind in a
                                    for a in actions), skin)

        af3_rows = _items(generator.generate_favourites_xml(
            'skin.arctic.fuse.3', merge=False, write=False))
        af3_actions = [item.text for item in af3_rows]
        self.assertTrue(any('action=search_provider' in a for a in af3_actions))
        af3_file = (ROOT / 'service.subtitles.kodipovilai/resources/lib/'
                    'af3_home_patcher.py')
        spec = importlib.util.spec_from_file_location('af3_home_patcher_test', af3_file)
        af3 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(af3)
        mdblist_widgets = [row['path'] for row in af3.HOME_WIDGETS
                           if 'MDBList' in row['label']]
        self.assertEqual(len(mdblist_widgets), 2)
        self.assertTrue(any('action=mdblist_my_movies' in path for path in mdblist_widgets))
        self.assertTrue(any('action=mdblist_my_tvshows' in path for path in mdblist_widgets))

    def test_legacy_seed_upgrades_untouched_tile_but_keeps_user_edit(self):
        desired = generator.generate_favourites_xml(
            'skin.fentastic', merge=False, write=False)
        desired_rows = _items(desired)
        old_root = ET.fromstring(desired)
        old_root[0].set('thumb', 'old-pov.png')
        old_root[1].set('thumb', 'old-umbrella.png')
        old = ET.tostring(old_root, encoding='unicode')
        self.assertTrue(generator.seed_previous_defaults(old))
        self.assertFalse(generator.seed_previous_defaults(desired))

        old_root[0].set('thumb', 'user-pov.png')
        self._installed().parent.mkdir(parents=True, exist_ok=True)
        self._installed().write_text(ET.tostring(old_root, encoding='unicode'), 'utf-8')
        migrated = _items(self._refresh())
        self.assertEqual(migrated[0].get('thumb'), 'user-pov.png')
        self.assertEqual(migrated[1].get('thumb'), desired_rows[1].get('thumb'))

    def test_stale_build_watchlist_routes_repair_without_baseline_and_keep_order_icons(self):
        import json
        desired = self._refresh('skin.povil.onyx')
        for lost_baseline in (False, True):
            root = ET.fromstring(desired)
            for item in root:
                if 'action=mdblist_my_' in (item.text or ''):
                    item.text = item.text.replace('action=mdblist_my_movies',
                        'action=mdblist_watchlist').replace('action=mdblist_my_tvshows',
                        'action=mdblist_watchlist').replace('name=MDBList', 'name=MDBList%20Watchlist')
                    item.set('thumb', 'my-custom-thumbnail.png')
            root[:] = list(reversed(list(root)))
            self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
            state_path = Path(generator._state_file())
            if lost_baseline:
                state_path.unlink()
            else:
                state = json.loads(state_path.read_text('utf8'))
                # Baseline already canonical, installed legacy route wrongly
                # considered an edit by the previous three-way merge.
                self.assertIn('action=mdblist_my_', state['baseline'])
            repaired = _items(self._refresh('skin.povil.onyx'))
            self.assertEqual([i.get('name') for i in repaired], [i.get('name') for i in root])
            for item in repaired:
                if 'MDBList' in item.get('name'):
                    self.assertEqual(item.get('thumb'), 'my-custom-thumbnail.png')
                    self.assertIn('action=mdblist_my_', item.text)
                    self.assertNotIn('Watchlist', item.text)
            self.assertEqual(_items(self._refresh('skin.povil.onyx'))[-1].get('name'), root[-1].get('name'))

    def test_custom_filtered_watchlist_and_deleted_build_tile_stay_authoritative(self):
        first = self._refresh()
        root = ET.fromstring(first)
        for item in list(root):
            if 'action=mdblist_my_movies' in (item.text or ''):
                root.remove(item)
            elif 'action=mdblist_my_tvshows' in (item.text or ''):
                item.text = item.text.replace('action=mdblist_my_tvshows',
                                              'action=mdblist_watchlist')
                item.text = item.text.replace('&name=MDBList', '&name=MDBList&filter=unwatched')
                custom = item.text
        self._installed().write_text(ET.tostring(root, encoding='unicode'), 'utf8')
        repaired = _items(self._refresh())
        self.assertFalse(any('action=mdblist_my_movies' in i.text for i in repaired))
        self.assertTrue(any(i.text == custom for i in repaired))

    def test_legacy_encoded_icon_route_repairs_but_custom_or_ambiguous_queries_do_not(self):
        from urllib.parse import urlencode
        desired = ET.fromstring(self._refresh())
        target = next(i for i in desired if 'action=mdblist_my_tvshows' in i.text)
        by_name = {i.get('name'): i for i in desired}
        params = dict(action='mdblist_watchlist', mode='build_tvshow_list',
                      name='MDBList Watchlist', iconImage=(
                          'special://home/addons/plugin.video.pov/resources/'
                          'skins/Default/media/mdblist.png'))
        for extra, should_repair in (('', True), ('&action=mdblist_watchlist', False),
                                    ('&list_id=123', False)):
            item = ET.fromstring(ET.tostring(target))
            original = 'ActivateWindow(10025,"plugin://plugin.video.pov/?%s%s",return)' % (urlencode(params), extra)
            item.text = original
            generator._repair_mdbl_personal(item, by_name)
            self.assertEqual(item.text, target.text if should_repair else original)
        # In the Kodi 22 app the build's own shortcuts name the same picture by the program's folder.
        item = ET.fromstring(ET.tostring(target))
        item.text = 'ActivateWindow(10025,"plugin://plugin.video.pov/?%s",return)' % urlencode(
            dict(params, iconImage=params['iconImage'].replace('special://home/', 'special://xbmc/')))
        generator._repair_mdbl_personal(item, by_name)
        self.assertEqual(item.text, target.text)
        for change in ({'iconImage': 'my-icon.png'}, {'mode': 'build_movie_list'},
                       {'name': 'My custom Watchlist'}):
            item = ET.fromstring(ET.tostring(target))
            original = 'ActivateWindow(10025,"plugin://plugin.video.pov/?%s",return)' % urlencode(dict(params, **change))
            item.text = original
            generator._repair_mdbl_personal(item, by_name)
            self.assertEqual(item.text, original)


if __name__ == '__main__':
    unittest.main()
