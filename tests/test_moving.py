# -*- coding: utf-8 -*-
"""A viewer's things move from the build of Kodi 21 into the Kodi 22 app beside it (moving.py, moving_talk.py; Windows: moving_pc.py)."""
import ast
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
WIZARD = 'plugin.program.kodipovilwizard'


def load(name, modules=None):
    spec = importlib.util.spec_from_file_location('under_test_' + name, LIBS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules or {}):
        spec.loader.exec_module(module)
    return module


moving = load('moving')
HOOK = load('patch_engine', {**{name: types.ModuleType(name) for name in ('xbmc', 'xbmcaddon', 'xbmcvfs', 'resources', 'resources.libs')},
                             'resources.libs.common': types.SimpleNamespace(logging=None)}).app_hook
PARTS = (('script.fentastic.helper', 'skin.fentastic'), ('plugin.video.otaku', 'repository.otaku'), ('skin.arctic',))


def write(root, name, data=b'x'):
    path = os.path.join(root, *name.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as out:
        out.write(data if isinstance(data, bytes) else data.encode('utf-8'))
    return path


def read(root, name):
    with open(os.path.join(root, *name.split('/')), 'rb') as source:
        return source.read()


def addon(root, ident, point='xbmc.python.pluginsource', needs=(), more='', own=None):
    write(root, 'addons/%s/addon.xml' % ident, '<addon id="%s" version="1.0.0"><requires>%s</requires><extension point="%s" %s/>'
          '<extension point="xbmc.addon.metadata"/></addon>' % (own or ident, ''.join('<import addon="%s"/>' % n for n in needs), point, more))
    write(root, 'addons/%s/default.py' % ident, ident)


def database(path, rows, wal=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    base = sqlite3.connect(path)
    if wal:
        base.execute('PRAGMA journal_mode=WAL')
        base.execute('PRAGMA wal_autocheckpoint=0')
    base.execute('CREATE TABLE seen (name TEXT)')
    base.executemany('INSERT INTO seen VALUES (?)', [(row,) for row in rows])
    base.commit()
    return base


def rows(path):
    base = sqlite3.connect(path)
    try:
        return [row[0] for row in base.execute('SELECT name FROM seen ORDER BY name')]
    finally:
        base.close()


def guisettings(skin='skin.povil.onyx'):
    return '<settings version="2"><setting id="lookandfeel.skin">%s</setting></settings>' % skin


class Folders(unittest.TestCase):
    """An old build and a new app, each in a folder of its own, and the shared one between them."""
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.old = os.path.join(self.root, 'org.xbmc.povi', '.kodi')
        self.new = os.path.join(self.root, 'org.xbmc.povb', '.kodi')
        self.music = os.path.join(self.root, 'Music')
        os.makedirs(self.music)
        write(self.old, 'userdata/guisettings.xml', guisettings())
        write(self.old, 'userdata/kodipovil.provisioned', b'1')
        write(self.old, 'userdata/favourites.xml', '<favourites><favourite name="a" thumb="%s/addons/x/a.png">RunAddon(plugin.video.otaku)'
              '</favourite></favourites>' % self.old)
        write(self.old, 'userdata/addon_data/plugin.video.pov/settings.xml', '<settings/>')
        database(os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'watched.db'), ['film']).close()
        addon(self.old, 'plugin.video.mine', needs=('script.module.mine', 'script.module.requests'))
        addon(self.old, 'script.module.mine', 'xbmc.python.module')
        addon(self.old, 'plugin.video.otaku', needs=('script.module.anime',))
        addon(self.old, 'script.module.anime', 'xbmc.python.module')
        self.carried = {'plugin.video.pov', 'script.module.requests', 'skin.povil.onyx'}
        write(self.new, 'userdata/guisettings.xml', guisettings('fresh'))
        write(self.new, 'userdata/addon_data/fresh/settings.xml', 'fresh')
        os.makedirs(os.path.join(self.new, 'addons'))

    def names(self, **more):
        files, made = moving.collect(self.old, self.carried, **more)
        return {name for name, _, _ in files}, made

    def staged(self, name):
        return os.path.join(moving.staging(self.new), *name.split('/'))


class WhatMoves(Folders):
    def test_the_viewers_things_move_and_pictures_and_caches_stay(self):
        stay = ('Thumbnails/a/a.jpg', 'Database/Textures13.db', 'kodipovil.inside', 'addon_data/plugin.video.pov/metacache.db',
                'addon_data/plugin.video.pov/metacache.db-wal', 'addon_data/plugin.video.pov/povil_snapshots/a.snap',
                'addon_data/plugin.video.umbrella/cache.db', 'addon_data/service.subtitles.kodipovilai/engine_cache/a',
                'addon_data/service.subtitles.kodipovilai/telethon/lib/a.py', 'addon_data/plugin.video.youtube/1100/requests_cache.sqlite',
                'addon_data/plugin.program.kodipovilwizard/ota-packages/a.zip', 'addon_data/plugin.program.kodipovilwizard/wizard.log',
                'addon_data/anything/cache/a', 'addon_data/anything/temp/a')
        move = ('Database/MyVideos131.db', 'Database/Addons33.db', 'profiles.xml', 'keymaps/mine.xml', 'playlists/video/a.xsp',
                'addon_data/plugin.video.umbrella/favourites.db', 'addon_data/service.subtitles.kodipovilai/settings.xml',
                'addon_data/service.subtitles.kodipovilai/trans_subs/film.srt', 'addon_data/plugin.video.youtube/1100/history.sqlite',
                'addon_data/plugin.program.kodipovilwizard/kodi21_settings.json', 'addon_data/pvr.iptvsimple/settings.xml',
                'addon_data/script.module.acctmgr/settings.xml')
        for where in ('', 'profiles/Kids/'):
            for name in stay + move:
                write(self.old, 'userdata/' + where + name)
        names, _ = self.names()
        for where in ('', 'profiles/Kids/'):
            for name in stay:
                self.assertNotIn('userdata/' + where + name, names)
            for name in move:
                self.assertIn('userdata/' + where + name, names)

    def test_addons_that_the_app_does_not_carry(self):
        addon(self.old, 'plugin.video.pov')
        addon(self.old, 'pvr.iptvsimple', 'kodi.pvrclient', more='library_android="libpvr.so"')
        addon(self.old, 'service.xbmc.versioncheck', 'xbmc.service')
        addon(self.old, 'script.module.nobody', 'xbmc.python.module')
        addon(self.old, 'resource.images.nobody', 'kodi.resource.images')
        addon(self.old, 'skin.theirs', 'xbmc.gui.skin', needs=('resource.font.theirs',))
        addon(self.old, 'resource.font.theirs', 'kodi.resource.font')
        addon(self.old, '.rollback', own='plugin.video.mine')
        write(self.old, 'addons/packages/a.zip')
        write(self.old, 'addons/temp/half/addon.xml', '<addon id="half"/>')
        write(self.old, 'addons/broken/addon.xml', '<addon id="broken"')
        names, made = self.names()
        self.assertEqual({name.split('/')[1] for name in names if name.startswith('addons/')},
                         {'plugin.video.mine', 'script.module.mine', 'plugin.video.otaku', 'script.module.anime', 'skin.theirs', 'resource.font.theirs'})
        self.assertEqual(made, ['pvr.iptvsimple'])

    def test_a_part_of_the_build_moves_only_when_somebody_uses_it(self):
        addon(self.old, 'skin.fentastic', 'xbmc.gui.skin', needs=('script.fentastic.helper', 'script.module.mine'))
        addon(self.old, 'script.fentastic.helper', 'xbmc.python.script')
        addon(self.old, 'skin.arctic', 'xbmc.gui.skin', needs=('plugin.video.helper',))
        addon(self.old, 'plugin.video.helper')
        moves = lambda: {name.split('/')[1] for name in self.names(parts=PARTS)[0] if name.startswith('addons/')}
        mine = {'plugin.video.mine', 'script.module.mine', 'plugin.video.otaku', 'script.module.anime'}
        self.assertEqual(moves(), mine)                     # (Otaku: a shortcut leads there)
        write(self.old, 'userdata/profiles/Dana/guisettings.xml', guisettings('skin.fentastic'))
        self.assertEqual(moves(), mine | {'skin.fentastic', 'script.fentastic.helper'})
        write(self.old, 'userdata/favourites.xml', '<favourites/>')
        self.assertEqual(moves(), {'plugin.video.mine', 'script.module.mine', 'skin.fentastic', 'script.fentastic.helper'})

    def test_is_there_a_build(self):
        self.assertTrue(moving.is_build(self.old))
        self.assertFalse(moving.is_build(self.new))         # (a Kodi without the build)
        self.assertFalse(moving.is_build(os.path.join(self.root, 'nothing')))
        os.remove(os.path.join(self.old, 'userdata', 'kodipovil.provisioned'))
        self.assertFalse(moving.is_build(self.old))
        write(self.old, 'userdata/addon_data/%s/settings.xml' % WIZARD, '<settings/>')
        self.assertTrue(moving.is_build(self.old))


class Pictures(Folders):
    """The owner's phone, 29 Dec 2026: ten shortcuts from the build's first days had no picture in the new app."""
    OLD = 'media/build_icons/Order_Favorites/Order_Favorites.png'

    def setUp(self):
        super().setUp()
        there = (self.OLD, 'media/build_icons/a & b.jpg', 'media/build_icons/nobody.png', 'media/povil_icons/ours.png', 'media/mine/wall.jpg', 'media/kid.png',
                 'media/full.png', 'media/notes.txt', 'userdata/passwords.png')
        for name in there:
            write(self.old, name, name)
        write(self.old, 'userdata/favourites.xml', '<favourites><favourite name="1" thumb="special://home/%s">a</favourite>'
              '<favourite name="2" thumb="special://home/media/build_icons/a &amp; b.jpg">a</favourite>'
              '<favourite name="3" thumb="special://home/media/povil_icons/ours.png">a</favourite>'
              '<favourite name="4" thumb="special://home/media/build_icons/gone.png">a</favourite>'
              '<favourite name="5" thumb="special://home/media/../userdata/passwords.png">a</favourite>'
              '<favourite name="6" thumb="%s/media/full.png">a</favourite>'
              '<favourite name="7" thumb="special://home/media/notes.txt">a</favourite></favourites>' % (self.OLD, self.old))
        write(self.old, 'userdata/addon_data/skin.povil.onyx/settings.xml', '<settings><setting id="Wall">special://home/media/mine/wall.jpg</setting></settings>')
        write(self.old, 'userdata/profiles/kid/favourites.xml', '<favourites><favourite name="k" thumb="special://home/media/kid.png">a</favourite></favourites>')
        write(self.old, 'userdata/addon_data/plugin.video.mine/log.xml', '<a>special://home/media/build_icons/nobody.png</a>')
        self.wanted = {self.OLD, 'media/build_icons/a & b.jpg', 'media/mine/wall.jpg', 'media/kid.png', 'media/full.png'}

    def test_what_the_viewers_things_show_comes_along_and_nothing_else(self):
        names, _ = self.names()
        self.assertEqual({name for name in names if name.startswith('media')}, self.wanted)

    def test_from_the_folder(self):
        moving.copy(self.old, self.new, self.carried)
        write(self.new, 'media/kid.png', 'the one that is here already')
        moving.lay_in(self.new)
        for name in self.wanted - {'media/kid.png'}:
            self.assertEqual(read(self.new, name).decode(), name)
        self.assertEqual(read(self.new, 'media/kid.png'), b'the one that is here already')
        self.assertIn(self.new + '/media/full.png', read(self.new, 'userdata/favourites.xml').decode('utf-8'))

    def test_a_picture_that_has_no_place_holds_nobody_up(self):
        moving.copy(self.old, self.new, self.carried)
        write(self.new, 'media/build_icons', 'a file where the folder has to be')
        moving.lay_in(self.new)
        self.assertEqual(read(self.new, 'media/mine/wall.jpg'), b'media/mine/wall.jpg')
        self.assertIn('build_icons', read(self.new, 'userdata/favourites.xml').decode('utf-8'), 'everything else is in its place')

    def test_through_the_shared_folder(self):
        ident, mine = moving.ask(self.music, self.carried)
        moving.pack(self.old, self.music, moving.notes(self.music)[0], os.path.join(self.root, 'temp'))
        moving.unpack(self.new, self.music, ident, mine)
        moving.lay_in(self.new)
        for name in self.wanted:
            self.assertEqual(read(self.new, name).decode(), name)

    def test_an_app_before_this_one_gets_a_package_that_it_knows(self):
        """It refuses the whole package when a name in it leads anywhere but userdata and addons (Wizard 0.5.119)."""
        ident, mine = moving.ask(self.music, self.carried)
        note = moving.notes(self.music)[0]
        for said in (None, 'yes', 1):
            note['pictures'] = said
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
            moving.unpack(self.new, self.music, ident, mine)
            self.assertEqual(sorted(os.listdir(moving.staging(self.new))), ['addons', 'userdata'], said)


class FromTheFolder(Folders):
    """Up to Android 10."""
    def test_a_whole_copy_whose_addresses_are_the_new_apps(self):
        seen = []
        made = moving.copy(self.old, self.new, self.carried, PARTS, step=lambda done, total: seen.append((done, total)))
        self.assertEqual(made, [])
        self.assertIn(self.new + '/addons/x/a.png', read(self.new, 'moving/new/userdata/favourites.xml').decode('utf-8'))
        self.assertIn(self.old + '/addons/x/a.png', read(self.old, 'userdata/favourites.xml').decode('utf-8'))
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/watched.db')), ['film'])
        self.assertTrue(os.path.isfile(self.staged('addons/plugin.video.mine/default.py')))
        self.assertEqual(seen[-1][0], seen[-1][1])
        self.assertTrue(moving.ready(self.new))

    def test_what_the_old_build_had_not_written_into_its_database_yet_comes_along(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db')
        base = database(path, ['one', 'two'], wal=True)
        self.addCleanup(base.close)
        self.assertTrue(os.path.getsize(path + '-wal'))
        moving.copy(self.old, self.new, self.carried)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one', 'two'])

    def test_what_stands_beside_a_database_comes_only_with_it(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db')
        base = database(path, ['one'], wal=True)
        self.addCleanup(base.close)
        write(self.old, 'userdata/addon_data/plugin.video.pov/letter-wal', b'not of a database')
        real, taken = moving._copy, []

        def later(source, target, step):
            real(source, target, step)
            taken.append(os.path.basename(source))
            if source.endswith('traktcache.db-wal'):       # (the old build goes on writing in the background)
                base.execute('INSERT INTO seen VALUES (?)', ('later',))
                base.commit()
        with mock.patch.object(moving, '_copy', later):
            moving.copy(self.old, self.new, self.carried)
        self.assertEqual([name for name in taken if name.startswith('traktcache')], ['traktcache.db', 'traktcache.db-wal'])
        self.assertIn('letter-wal', taken)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one'])

    def test_a_database_that_was_copied_while_somebody_wrote_is_copied_again(self):
        name, real, count = 'watched.db', moving._copy, []

        def torn(source, target, step):
            real(source, target, step)
            if target.endswith(name):
                count.append(1)
                if len(count) == 1:
                    with open(target, 'r+b') as out:
                        out.seek(100)
                        out.write(b'\xff' * 3000)
        with mock.patch.object(moving, '_copy', torn):
            moving.copy(self.old, self.new, self.carried)
        self.assertEqual(len(count), 2)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/' + name)), ['film'])

    def test_what_stood_beside_a_database_is_gone_when_its_turn_comes(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db')
        base, looked = database(path, ['one'], wal=True), []

        def whole(target):
            if not target.endswith('traktcache.db'):
                return True
            looked.append(sorted(name for name in os.listdir(os.path.dirname(target)) if name.startswith('traktcache')))
            base.close()                    # (torn; and the old build closes it: its -wal goes into it and leaves)
            return len(looked) > 1
        with mock.patch.object(moving, '_whole', whole):
            moving.copy(self.old, self.new, self.carried)
        self.assertEqual(looked, [['traktcache.db', 'traktcache.db-wal'], ['traktcache.db']])
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one'])

    def test_a_full_device_and_a_cancel(self):
        with mock.patch.object(moving.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=moving.ROOM - 5)):
            with self.assertRaises(moving.NoRoom):
                moving.copy(self.old, self.new, self.carried)
        self.assertFalse(moving.ready(self.new))

        def cancel(done, total):
            raise moving.Stopped()
        with self.assertRaises(moving.Stopped):
            moving.copy(self.old, self.new, self.carried, step=cancel)


class ThroughTheSharedFolder(Folders):
    """Since Android 11."""
    def ask(self):
        self.ident, self.mine = moving.ask(self.music, self.carried)
        return moving.notes(self.music)[0]

    def pack(self, **more):
        note = self.ask()
        return moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'), **more)

    def test_the_prime_is_the_one_of_the_rfc(self):
        """RFC 3526, group 14: 2^2048 - 2^1984 - 1 + 2^64 * ([2^1918 pi] + 124476)"""
        def arctan(x, one):
            total = term = one // x
            n, sign = 3, -1
            while term:
                term //= x * x
                total += sign * (term // n)
                n, sign = n + 2, -sign
            return total
        one = 1 << 1982
        pi = 4 * (4 * arctan(5, one) - arctan(239, one)) >> 64
        self.assertEqual(moving.PRIME, 2 ** 2048 - 2 ** 1984 - 1 + 2 ** 64 * (pi + 124476))

    def test_there_and_back(self):
        addon(self.old, 'pvr.iptvsimple', 'kodi.pvrclient', more='library_android="libpvr.so"')
        write(self.old, 'userdata/addon_data/big/films.bin', os.urandom(moving.PIECE * 2 + 17))
        steps = []
        self.assertEqual(self.pack(parts=PARTS, step=lambda done, total: steps.append(done / total)), ['pvr.iptvsimple'])
        self.assertTrue(0 < max(steps) <= 1.0)
        self.assertEqual(os.listdir(os.path.join(self.root, 'temp')), [])
        raw = open(moving.pack_path(self.music, self.ident), 'rb').read()
        for secret in (b'userdata', b'plugin.video', b'PK\x03\x04', b'favourite'):
            self.assertNotIn(secret, raw.split(b'\n', 1)[1])
        self.assertEqual(moving.unpack(self.new, self.music, self.ident, self.mine), ['pvr.iptvsimple'])
        self.assertTrue(moving.ready(self.new))
        for name, path, _ in moving.collect(self.old, self.carried, PARTS)[0]:
            if name.endswith(('favourites.xml', '.db')):
                continue
            self.assertEqual(read(self.new, 'moving/new/' + name), open(path, 'rb').read(), name)
        self.assertIn(self.new + '/addons/x/a.png', read(self.new, 'moving/new/userdata/favourites.xml').decode('utf-8'))
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/watched.db')), ['film'])
        self.assertEqual(os.listdir(os.path.join(self.new, 'moving')), ['new'])

    def test_a_database_in_use_is_packed_as_it_is_at_that_moment(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db')
        base = database(path, ['one', 'two'], wal=True)
        self.addCleanup(base.close)
        self.pack()
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one', 'two'])
        self.assertFalse(os.path.exists(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db-wal')))

    def test_the_build_s_estuary_comes_along_with_whoever_uses_it(self):
        """Kodi has an Estuary of its own, under the same name: whoever used the build's had an empty Kodi 22 (a viewer, 1 Jan 2027)."""
        from test_provisioning_gate import _load_function
        parts = [('skin.estuary',), ('skin.fentastic',)]
        for ident in ('skin.estuary', 'skin.fentastic'):
            addon(self.old, ident, 'xbmc.gui.skin')
        fn = _load_function(Path(moving.__file__).with_name('moving_talk.py'), '_carried', dict(
            os=types.SimpleNamespace(listdir=lambda path: ['skin.estuary', 'skin.povil.onyx', 'repository.xbmc.org']), xbmcvfs=types.SimpleNamespace(translatePath=str),
            povil_place=types.SimpleNamespace(bundle=lambda: {'addons': {'plugin.video.pov': '6.12.16.1'}})))
        with mock.patch.dict(sys.modules, {'resources.libs.live_update': types.SimpleNamespace(ESTUARY='skin.estuary'),
                                           'resources.libs.skin_retirement': types.SimpleNamespace(RETIRED=('skin.old',))}):
            self.carried = fn()
        self.assertEqual(self.carried, {'skin.povil.onyx', 'repository.xbmc.org', 'plugin.video.pov', 'skin.old'})
        for skin, comes in (('skin.estuary', True), ('skin.povil.onyx', False), ('skin.fentastic', False)):
            write(self.old, 'userdata/guisettings.xml', guisettings(skin))
            self.assertEqual('addons/skin.estuary/addon.xml' in self.names(parts=parts)[0], comes, skin)

    def test_only_a_whole_package_of_whoever_was_asked_is_opened(self):
        self.pack()
        path = moving.pack_path(self.music, self.ident)
        whole = open(path, 'rb').read()
        self.assertTrue(moving.answered(self.music, self.ident))
        for some in (whole[:-1], whole[:100], b'', b'{}\n', b'[]\n', b'\xff\n'):    # (it is still being written, or something else)
            with open(path, 'wb') as out:
                out.write(some)
            self.assertIsNone(moving.answered(self.music, self.ident), some[:20])
        line = whole.index(b'\n') + 1
        for place in (line - 3, line + 5, len(whole) - 1):
            bad = bytearray(whole)
            bad[place] ^= 1
            with open(path, 'wb') as out:
                out.write(bytes(bad))
            if moving.answered(self.music, self.ident):
                with self.assertRaises(ValueError):
                    moving.unpack(self.new, self.music, self.ident, self.mine)
            self.assertFalse(moving.ready(self.new))
        with open(path, 'wb') as out:
            out.write(whole)
        with self.assertRaises(ValueError):
            moving.unpack(self.new, self.music, self.ident, self.mine + 1)          # (another key)
        self.assertEqual(moving.unpack(self.new, self.music, self.ident, self.mine), [])

    def test_a_name_that_leads_out_of_the_folder(self):
        for name in ('../a', 'userdata/../../a', '/etc/a', 'addons/a\\..\\b', 'userdata/', 'else/a', 'userdata/c:/a'):
            files = io.BytesIO()
            with zipfile.ZipFile(files, 'w') as out:
                out.writestr('userdata/guisettings.xml', b'<settings/>')
                out.writestr('userdata/x', b'x')
                out.filelist[1].filename = name
                out.NameToInfo = {one.filename: one for one in out.filelist}
            real = zipfile.ZipFile

            def packed(path, mode='r', *a, **k):
                if mode == 'w':
                    write(self.root, 'temp/moving.zip', files.getvalue())
                    return real(io.BytesIO(), 'w')
                return real(path, mode, *a, **k)
            note = self.ask()
            with mock.patch.object(moving.zipfile, 'ZipFile', packed), mock.patch.object(moving.os.path, 'getsize', side_effect=lambda p: (
                    len(files.getvalue()) if p.endswith('moving.zip') else os.stat(p).st_size)):
                moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
            with self.assertRaises(ValueError, msg=name):
                moving.unpack(self.new, self.music, self.ident, self.mine)
            self.assertFalse(os.path.exists(os.path.join(self.root, 'a')))

    def test_what_a_package_that_was_cut_left_is_not_packed(self):
        temp = os.path.join(self.old, 'userdata', 'addon_data', moving.WIZARD, 'moving')
        for name in ('moving.zip', 'moving.db', 'moving.of-an-older-version'):
            write(temp, name, b'everything, and not closed')
        self.assertFalse([name for name in self.names()[0] if '/moving/' in name])
        note = self.ask()
        moving.pack(self.old, self.music, note, temp)
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertFalse(os.path.exists(self.staged('userdata/addon_data/%s/moving' % moving.WIZARD)))
        self.assertEqual(os.listdir(temp), [])

    def test_a_device_whose_clock_had_not_been_set_yet(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'settings.xml')
        for when in (86400 * 3, 4600000000):               # (January 1970, and a year that no zip knows)
            with self.subTest(when):
                os.utime(path, (when, when))
                note = self.ask()
                moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
                moving.unpack(self.new, self.music, self.ident, self.mine)
                self.assertEqual(read(self.new, 'moving/new/userdata/addon_data/plugin.video.pov/settings.xml'), b'<settings/>')

    def test_a_name_that_no_package_can_hold_stays_and_the_rest_comes(self):
        real = moving.collect

        def collect(*a, **k):
            files, made = real(*a, **k)
            path = files[0][1]
            return [('userdata/%s' % name, path, 1) for name in ('a:b.xml', 'a\\b.xml', 'a\udce9.xml', '../b.xml')] + files, made
        note = self.ask()
        with mock.patch.object(moving, 'collect', collect):
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertTrue(moving.ready(self.new))
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/watched.db')), ['film'])

    def test_a_large_database_may_take_its_time(self):
        base = database(os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db'), ['one', 'two'], wal=True)
        self.addCleanup(base.close)
        note = self.ask()
        with mock.patch.object(moving, 'PATIENCE', 0):          # (it counts only while somebody holds it)
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertEqual([name for name in os.listdir(self.staged('userdata/addon_data/plugin.video.pov')) if name.startswith('trakt')], ['traktcache.db'])
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one', 'two'])

    def test_a_database_that_somebody_holds(self):
        path = os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'watched.db')
        holder = sqlite3.connect(path, isolation_level=None)
        self.addCleanup(holder.close)
        holder.execute('begin exclusive')
        note, begun = self.ask(), time.monotonic()
        real = open

        def reads(name, *a, **k):          # (Android has no locks that keep others from reading; Windows has)
            if str(name) == path and time.monotonic() - begun > .3:
                holder.execute('rollback') if holder.in_transaction else None
            return real(name, *a, **k)
        with mock.patch.object(moving, 'PATIENCE', .3), mock.patch.object(moving, 'open', reads, create=True), \
                mock.patch.object(moving, '_is_database', lambda p: str(p).endswith('.db')):
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
        self.assertLess(time.monotonic() - begun, 8)
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/watched.db')), ['film'])

    def test_a_database_that_sqlite_cannot_copy_comes_as_it_lies_there(self):
        base = database(os.path.join(self.old, 'userdata', 'addon_data', 'plugin.video.pov', 'traktcache.db'), ['one', 'two'], wal=True)
        self.addCleanup(base.close)
        note = self.ask()
        with mock.patch.object(moving, '_snapshot', side_effect=sqlite3.OperationalError('somebody holds it')):
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
        moving.unpack(self.new, self.music, self.ident, self.mine)
        self.assertEqual(rows(self.staged('userdata/addon_data/plugin.video.pov/traktcache.db')), ['one', 'two'])

    def test_a_package_that_could_not_be_finished_leaves_nothing(self):
        note = self.ask()

        def cancel(done, total):
            if os.path.exists(moving.pack_path(self.music, self.ident)):
                raise moving.Stopped()
        with self.assertRaises(moving.Stopped):
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'), step=cancel)
        self.assertEqual(os.listdir(self.music), [os.path.basename(moving.note_path(self.music, self.ident))])
        self.assertEqual(os.listdir(os.path.join(self.root, 'temp')), [])

    def test_the_notes_that_count(self):
        note = self.ask()
        self.assertEqual((note['id'], note['has']), (self.ident, self.carried))
        self.assertEqual(moving.notes(self.music, time.time() + moving.FRESH + 5), [])
        good = json.loads(read(self.music, os.path.basename(moving.note_path(self.music, self.ident))))
        for n, change in enumerate(({'to': 'org.else'}, {'what': 'else'}, {'key': '1'}, {'key': 'zz'}, {'has': None}, {'id': '0' * 16})):
            ident = '%016x' % (n + 1)
            write(self.music, 'kodi-povil-%s-ask.mp3' % ident, json.dumps(dict(dict(good, id=ident), **change)))
        write(self.music, 'kodi-povil-%s-ask.mp3' % ('a' * 16), b'\xff\xfe not a note')
        write(self.music, 'song.mp3')
        self.assertEqual([one['id'] for one in moving.notes(self.music)], [self.ident])
        self.assertEqual(moving.notes(os.path.join(self.root, 'no folder')), [])
        time.sleep(.02)
        later, _ = moving.ask(self.music, self.carried)
        os.utime(moving.note_path(self.music, later), (time.time() + 5,) * 2)
        self.assertEqual([one['id'] for one in moving.notes(self.music)], [later, self.ident])


class TheExchange(Folders):
    def test_the_copy_takes_the_place(self):
        addon(self.new, 'plugin.video.otaku')
        write(self.new, 'addons/plugin.video.otaku/default.py', 'the one for Kodi 22')
        moving.copy(self.old, self.new, self.carried)
        moving.keep_state(self.new, step='ready', source='org.xbmc.povi')
        moving.lay_in(self.new)
        self.assertIn('skin.povil.onyx', read(self.new, 'userdata/guisettings.xml').decode())
        self.assertFalse(os.path.exists(os.path.join(self.new, 'userdata', 'addon_data', 'fresh')))
        self.assertEqual(read(self.new, 'moving/before/addon_data/fresh/settings.xml'), b'fresh')
        self.assertEqual(read(self.new, 'addons/plugin.video.mine/default.py'), b'plugin.video.mine')
        self.assertEqual(read(self.new, 'addons/plugin.video.otaku/default.py'), b'the one for Kodi 22')
        self.assertFalse(moving.ready(self.new))
        self.assertEqual(moving.state(self.new)['step'], 'ready')
        self.assertFalse(moving.forget(self.new))
        self.assertEqual(os.listdir(os.path.join(self.new, 'moving')), ['before'])
        self.assertTrue(moving.forget(self.new, everything=True))
        self.assertEqual(sorted(os.listdir(self.new)), ['addons', 'userdata'])

    def test_cut_between_the_two_renamings(self):
        moving.copy(self.old, self.new, self.carried)
        real, calls = os.replace, []

        def cut(source, target):
            calls.append(source)
            if source.endswith(os.path.join('new', 'userdata')):
                raise KeyError('the power went')
            real(source, target)
        with mock.patch.object(moving.os, 'replace', cut), self.assertRaises(KeyError):
            moving.lay_in(self.new)
        self.assertFalse(os.path.exists(os.path.join(self.new, 'userdata')))
        write(self.new, 'userdata/guisettings.xml', guisettings('fresh again'))         # (what Kodi makes at the next start)
        self.assertTrue(moving.ready(self.new))
        moving.lay_in(self.new)
        self.assertIn('skin.povil.onyx', read(self.new, 'userdata/guisettings.xml').decode())
        self.assertIn('fresh<', read(self.new, 'moving/before/guisettings.xml').decode())   # (the first one is kept)

    def test_somebody_makes_the_folder_anew_between_the_two_renamings(self):
        moving.copy(self.old, self.new, self.carried)
        real, made = os.replace, []

        def replace(source, target):
            real(source, target)
            if source.endswith('userdata') and len(made) < 2:              # (an add-on that still runs)
                made.append(1)
                write(self.new, 'userdata/addon_data/busy/settings.xml', b'late')
        with mock.patch.object(moving.os, 'replace', replace):
            moving.lay_in(self.new)
        self.assertEqual(len(made), 2)
        self.assertIn('skin.povil.onyx', read(self.new, 'userdata/guisettings.xml').decode())
        self.assertFalse(os.path.exists(os.path.join(self.new, 'userdata', 'addon_data', 'busy')))
        self.assertEqual(read(self.new, 'moving/before/addon_data/fresh/settings.xml'), b'fresh')
        self.assertTrue(moving.forget(self.new, everything=True))

    def test_a_copy_that_cannot_take_its_place(self):
        moving.copy(self.old, self.new, self.carried)
        real = os.replace

        def replace(source, target):
            if source.endswith(os.path.join('new', 'userdata')):
                raise OSError(13, 'no')
            real(source, target)
        with mock.patch.object(moving.os, 'replace', replace), self.assertRaises(OSError):
            moving.lay_in(self.new)
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')       # (as it was)
        self.assertTrue(moving.ready(self.new))
        self.assertTrue(moving.forget(self.new))

    def test_what_stood_there_stays_while_the_copy_has_not_come(self):
        moving.copy(self.old, self.new, self.carried)
        moving.keep_state(self.new, step='ready')
        os.replace(os.path.join(self.new, 'userdata'), os.path.join(self.new, 'moving', 'before'))       # (and the power went)
        for again in range(3):                      # (three failed closings, the start after them, and a new try from the menu)
            self.assertFalse(moving.forget(self.new))
            self.assertEqual(os.listdir(os.path.join(self.new, 'moving')), ['before'])
            self.assertEqual(read(self.new, 'moving/before/addon_data/fresh/settings.xml'), b'fresh')
            self.assertEqual(moving.state(self.new), {})

    def test_ended_while_it_forgets(self):
        """'ready' without a copy means that the copy took its place: so the state goes first."""
        moving.copy(self.old, self.new, self.carried)
        moving.keep_state(self.new, step='ready')
        with mock.patch.object(moving.shutil, 'rmtree', side_effect=KeyError('ended')), self.assertRaises(KeyError):
            moving.forget(self.new)
        self.assertEqual(moving.state(self.new), {})
        self.assertTrue(moving.ready(self.new))

    def test_the_state(self):
        self.assertEqual(moving.state(self.new), {})
        moving.keep_state(self.new, step='waiting', id='a')
        self.assertEqual(moving.state(self.new), {'step': 'waiting', 'id': 'a'})
        write(self.new, 'moving/state.json', b'[1]')
        self.assertEqual(moving.state(self.new), {})


class Killed(BaseException):
    """The app has ended itself."""


class Kodi:
    """A Kodi with the Wizard's side of the move in it. Its clock goes only as fast as somebody waits."""
    def __init__(self, test, home, storage, inside, apps=(), folders=True):
        self.test, self.home, self.storage, self.inside = test, home, storage, inside
        self.now, self.waits, self.later, self.orders, self.asked, self.told, self.windows = 0.0, 0, [], [], [], [], []
        self.answers, self.props, self.ears, self.conditions, self.idle, self.settled = [], {}, [], {}, 0, True
        self.master, self.child, self.apps, self.abort, self.front = True, False, list(apps), False, '0'
        self.tells, self.stops, self.leaves, self.writes_at = True, True, .5, 1.5       # (it closes: tells = its word comes through; stops = the script is told to stop)
        self.log, self.wrong = os.path.join(home, 'temp', 'kodi.log'), []
        write(home, 'temp/kodi.log', b'begin\n')
        kodi, begun = self, time.time()

        class Monitor:
            def __new__(cls):
                one = object.__new__(cls)
                kodi.ears.append(one)
                return one

            def waitForAbort(self, seconds):
                kodi.test.assertGreater(seconds, 0, 'waitForAbort(0) waits for ever')
                kodi.wait(seconds)
                return kodi.abort

            def abortRequested(self):
                return kodi.abort

        class Dialog:
            def yesno(self, heading, text, no, yes, defaultbutton=None):
                kodi.test.assertFalse([one for one in kodi.windows if one.open], 'a question under a window')
                kodi.asked.append(text)
                kodi.buttons.append((no, yes, defaultbutton))
                answer = kodi.answers.pop(0)
                kodi.idle = 30 if answer is None else 0         # (None: Kodi loaded the skin anew, nobody pressed anything)
                return bool(answer)

            def ok(self, heading, text):
                kodi.told.append(text)

            def notification(self, heading, text, *more):
                kodi.told.append(text)

        class DialogProgress:
            def create(self, heading, text):
                self.heading, self.texts, self.open, self.cancel = heading, [text], True, False
                kodi.windows.append(self)

            def update(self, percent, text=None):
                self.texts += [text] if text else []

            def iscanceled(self):
                return self.cancel

            def close(self):
                self.open = False
        window = types.SimpleNamespace(setProperty=self.props.__setitem__, clearProperty=lambda name: self.props.pop(name, None),
                                       getProperty=lambda name: self.props.get(name, ''))
        self.buttons, self.system, self.dialog, self.window = [], 'Android 11.0.0 API level 30', 9999, 10000
        self.xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, Monitor=Monitor, executebuiltin=self.order,
                                          getGlobalIdleTime=lambda: self.idle, getInfoLabel=lambda what: self.system,
                                          getCondVisibility=lambda what: self.conditions.get(what, 'HasAddon' not in what if what != 'System.Platform.Windows'
                                                                                            else not self.conditions.get('System.Platform.Android', True)))
        self.xbmcgui = types.SimpleNamespace(Dialog=Dialog, DialogProgress=DialogProgress, Window=lambda number: window,
                                             getCurrentWindowDialogId=lambda: self.dialog, getCurrentWindowId=lambda: self.window, DLG_YESNO_YES_BTN=11, DLG_YESNO_NO_BTN=10)
        self.xbmcvfs = types.SimpleNamespace(translatePath=self.where, listdir=lambda path: ([], self.apps))
        self.lines = []
        config = types.SimpleNamespace(CONFIG=types.SimpleNamespace(
            USERDATA=os.path.join(home, 'userdata'), ADDON_ID=WIZARD, ADDONTITLE='Wizard', ADDON_ICON='icon',
            PLUGIN_DATA=os.path.join(home, 'userdata', 'addon_data', WIZARD)))
        logging = types.SimpleNamespace(log=lambda text, level=1: self.lines.append(text))
        place = types.SimpleNamespace(bundle=lambda: {'addons': {'plugin.video.pov': '1'}} if inside else {}, inside=lambda: inside)
        guard = types.SimpleNamespace(active_policy=lambda: 'child' if self.child else None)
        self.kept = []
        libs = types.SimpleNamespace(
            moving=moving, live_update=types.SimpleNamespace(ESTUARY='skin.estuary', PARTS={one[0]: (one, ()) for one in PARTS}),
            build_profiles=types.SimpleNamespace(is_master=lambda: self.master),
            build_skin=types.SimpleNamespace(persist_live_settings=lambda: self.kept.append('settings')),
            inside_app=types.SimpleNamespace(remember=lambda: self.kept.append('remembered'), settle_kept=lambda folder: self.kept.append(
                (folder, moving.state(home).get('step'), os.path.isfile(os.path.join(folder, 'favourites.xml'))))))
        self.modules = {
            'xbmc': self.xbmc, 'xbmcgui': self.xbmcgui, 'xbmcvfs': self.xbmcvfs, 'resources': types.ModuleType('resources'), 'resources.libs': libs,
            'resources.libs.common': types.SimpleNamespace(logging=logging), 'resources.libs.common.config': config,
            'resources.libs.live_update': libs.live_update, 'resources.libs.skin_retirement': types.SimpleNamespace(RETIRED=('skin.that.left',)),
            'resources.libs.patches': types.SimpleNamespace(povil_place=place, profile_age_guard=guard)}
        self.builds, self.started = [], []              # (Windows: the folders it looks in, never the real ones of this computer)
        libs.old_cache = types.SimpleNamespace(IDENT='script.common.plugin.cache', rest_there=lambda new: os.listdir(os.path.join(new, 'no such folder')))      # (it fails, and the move goes on)
        libs.inside_dress, libs.patch_engine = load('inside_dress'), types.SimpleNamespace(app_hook=HOOK)
        self.anew = []
        libs.made_anew = types.SimpleNamespace(run=lambda monitor, at_rest: self.anew.append(sorted(moving.state(home))))
        libs.own_folder = types.SimpleNamespace(program=lambda: os.path.join(storage, 'app', 'kodi.exe'), surroundings=lambda **more: more)
        self.pc = libs.moving_pc = load('moving_pc', self.modules)
        self.there, self.ended = None, []               # (what the old build says through its door, and when it was told to end)
        door = load('old_build', {})

        def close(wait):
            self.ended.append(self.now)
            for _ in range(5):
                wait(1)
            self.there = None
            return True

        def hand(port, word, path, stays, given=lambda: None):
            if port == 9023:
                self.test.assertIsNone(self.abort or None)
            self.test.doors[port] = (word, path, given)     # (it lives on behind the app: what it gives is there after this stand-in has ended)
            while port == 9023 and stays():
                self.wait(1)

        def fetch(port, word, path, most=0):
            here = self.test.doors.get(port)
            if not here or here[0] != word or not os.path.exists(here[1]):
                return False
            shutil.copyfile(here[1], path)
            here[2]()
            return True
        libs.old_build = types.SimpleNamespace(**dict(vars(door), there=lambda package: self.there, close=close, hand=hand, fetch=fetch))
        waits = types.SimpleNamespace(wait=mock.Mock(side_effect=subprocess.TimeoutExpired('cmd', 1.5)))
        self.pc.subprocess = types.SimpleNamespace(Popen=lambda *what, **how: self.started.append((what, how)) or waits, DEVNULL=-3, TimeoutExpired=subprocess.TimeoutExpired)
        self.talk = load('moving_talk', self.modules)
        self.talk.time = types.SimpleNamespace(monotonic=lambda: self.now, time=lambda: begun + self.now, sleep=self.wait)
        self.talk.signal = types.SimpleNamespace(SIGKILL=9)
        self.talk._in_front = lambda: self.front == '0'
        if not folders:             # (Android 11 and later: nobody looks into the folders of others)
            real = os.listdir

            def listdir(path):
                if str(path).replace('\\', '/').endswith('Android/data'):
                    raise PermissionError(13, 'closed')
                return real(path)
            self.talk.os = types.SimpleNamespace(**{name: getattr(os, name) for name in ('path', 'remove', 'replace', 'makedirs', 'stat', 'getpid')}, listdir=listdir)
        else:
            self.talk.os = types.SimpleNamespace(**{name: getattr(os, name) for name in ('path', 'remove', 'replace', 'makedirs', 'stat', 'getpid', 'listdir')})
        self.talk.os.sync = lambda: None
        self.talk.os.kill = self.end

    def where(self, path):
        for special, folder in (('special://home/', self.home), ('special://logpath/', os.path.join(self.home, 'temp')),
                                ('special://xbmc/addons/', os.path.join(self.storage, 'app'))):
            if path.startswith(special):
                return os.path.join(folder, path[len(special):])
        raise AssertionError(path)

    def wait(self, seconds):
        self.now += seconds
        self.waits += 1
        self.test.assertLess(self.waits, 200000, 'it waits for ever')
        for one in [one for one in self.later if one[0] <= self.now]:
            self.later.remove(one)
            try:
                one[1]()
            except AssertionError as wrong:         # (watch() catches everything, so this has to be said again at the end)
                self.wrong.append(wrong)

    def after(self, seconds, what):
        self.later.append((self.now + seconds, what))

    def order(self, what):
        self.orders.append(what)
        if what == 'Dialog.Close(1166,true)':
            self.dialog = 9999
        if what == 'Quit':
            def leaves():
                self.abort = self.stops
                for ear in self.ears:
                    if hasattr(ear, 'onNotification') and self.tells:
                        ear.onNotification('xbmc', 'System.OnQuit', '{}')

            def writes():           # Kodi's last words: over whatever stands there
                write(self.home, 'userdata/guisettings.xml', guisettings('written at the end'))
                with open(self.log, 'ab') as out:
                    out.write(b'Saving settings\nSaving skin settings\nStopping all\n')
            self.test.assertEqual(self.front, '0', 'Android would not open it again')
            self.writes = writes
            self.after(self.leaves, leaves)
            if self.writes_at:
                self.after(self.writes_at, writes)

    def end(self, pid, sign):
        self.test.assertEqual((pid, sign), (os.getpid(), 9))
        if any(what is self.writes for _, what in self.later):      # (it was just about to: half a file)
            write(self.home, 'userdata/guisettings.xml', b'<set')
        raise Killed()

    def run(self, what=None, *args):
        """The Wizard's thread, or one call. Returns 'killed' when the app ended itself."""
        self.abort = False
        with mock.patch.dict(sys.modules, self.modules), mock.patch.dict(os.environ, {'POVIL_OLD_BUILDS': os.pathsep.join(self.builds)}):
            try:
                return (what or self.talk.watch)(*(args or (() if what else (lambda: self.settled,))))
            except Killed:
                return 'killed'
            finally:
                if self.wrong:
                    raise self.wrong[0]


class Both(Folders):
    """A stand-in for Kodi on both sides."""
    def setUp(self):
        super().setUp()
        self.doors = {}             # (what each of the two gives the other one straight: port -> word, file, what comes after)
        data = os.path.join(self.root, 'Android', 'data')
        os.makedirs(data)
        for name in ('org.xbmc.povi', 'org.xbmc.povb'):
            os.makedirs(os.path.join(data, name))
            os.replace(os.path.join(self.root, name, '.kodi'), os.path.join(data, name, 'files', '.kodi') if os.makedirs(
                os.path.join(data, name, 'files')) is None else '')
        self.old, self.new = (os.path.join(data, name, 'files', '.kodi') for name in ('org.xbmc.povi', 'org.xbmc.povb'))
        write(self.root, 'app/skin.povil.onyx/addon.xml')
        self.moved = os.path.join(self.new, 'userdata', 'addon_data', WIZARD, 'moved.json')

    def app(self, folders=False, apps=('org.xbmc.povi', 'com.else')):
        kodi = Kodi(self, self.new, self.root, True, apps, folders)
        kodi.talk._places = lambda: (self.new, self.root)
        return kodi

    def build(self, apps=('org.xbmc.povb',)):
        kodi = Kodi(self, self.old, self.root, False, apps)
        kodi.talk._places = lambda: (self.old, self.root)
        return kodi


class Talk(Both):
    """The whole way."""
    def here(self):
        self.assertIn('skin.povil.onyx', read(self.new, 'userdata/guisettings.xml').decode())
        self.assertEqual(rows(os.path.join(self.new, 'userdata', 'addon_data', 'plugin.video.pov', 'watched.db')), ['film'])
        self.assertEqual(json.loads(read(self.new, 'userdata/addon_data/%s/moved.json' % WIZARD))['answer'], 'yes')
        self.assertFalse(moving.ready(self.new))
        self.assertTrue(os.path.isdir(os.path.join(self.new, 'moving', 'before')))
        self.assertLessEqual(moving.state(self.new)['tries'], 3)

    def nothing_changed(self):
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')
        self.assertFalse(moving.ready(self.new))
        self.assertEqual(moving.state(self.new), {})
        self.assertEqual(os.listdir(self.music), [])

    def test_android_10_one_question_and_kodi_comes_back_with_everything(self):
        write(self.old, 'addons/skin.that.left/addon.xml')
        app = self.app(folders=True)
        app.answers = [True]
        self.assertEqual(app.run(), 'killed')
        self.here()
        self.assertFalse(os.path.exists(os.path.join(self.new, 'addons', 'skin.that.left')))
        self.assertEqual(len(app.asked), 1)
        self.assertIn(app.talk.AS_IT_WAS, app.asked[0])
        self.assertNotIn(app.talk.INSTEAD, app.asked[0])
        self.assertEqual(app.orders[-2:], ['Quit', 'StartAndroidActivity(org.xbmc.povb)'])
        self.assertEqual(app.props, {'povil.asks': '0'})
        self.assertFalse(any(window.open for window in app.windows))
        self.assertEqual(app.kept, [(os.path.join(self.new, 'moving', 'new', 'userdata'), None, True)])       # (before it counts as whole)

    def test_somebody_else_s_add_on_finds_the_app_s_wizard_at_once(self):
        """Its hooks name the Wizard of the old build's folder, and there is none in the app's: Umbrella's service fell over that."""
        old = ("# ישן\r\nguards = xbmcvfs.translatePath('special://home/addons/%s/resources/libs/patches/')\n" % WIZARD).encode()
        write(self.old, 'addons/plugin.video.umbrella/addon.xml', '<addon id="plugin.video.umbrella"><extension point="xbmc.service"/></addon>')
        write(self.old, 'addons/plugin.video.umbrella/resources/control.py', old)
        write(self.old, 'addons/plugin.video.umbrella/service.py', b"nothing = 'special://home/addons/'\r\n")
        write(self.old, 'addons/plugin.video.umbrella/odd.py', b'# \xe9\n' + old[old.index(b'guards'):])      # (not utf-8)
        app = self.app(folders=True)
        app.answers = [True]
        self.assertEqual(app.run(), 'killed')
        self.here()
        new = read(self.new, 'addons/plugin.video.umbrella/resources/control.py')
        self.assertEqual(new.decode(), HOOK(old.decode()))
        self.assertIn(b"else 'xbmc'", new)
        self.assertIn(b'\r\n', new)
        self.assertEqual(read(self.new, 'addons/plugin.video.umbrella/service.py'), b"nothing = 'special://home/addons/'\r\n")
        self.assertEqual(read(self.old, 'addons/plugin.video.umbrella/resources/control.py'), old)
        self.assertEqual(read(self.new, 'addons/plugin.video.umbrella/odd.py'), b'# \xe9\n' + new[new.index(b'guards'):])
        self.assertFalse(any('keeps its old hooks' in line for line in app.lines))

    def test_old_hooks_hold_no_move_up(self):
        write(self.old, 'addons/plugin.video.umbrella/addon.xml', '<addon id="plugin.video.umbrella"><extension point="xbmc.service"/></addon>')
        app = self.app(folders=True)
        app.answers = [True]
        with mock.patch.object(app.modules['resources.libs'].inside_dress, 'hooks_here', side_effect=PermissionError()):
            self.assertEqual(app.run(), 'killed')
        self.here()
        self.assertTrue(any('plugin.video.umbrella keeps its old hooks for now: PermissionError' in line for line in app.lines))

    def test_android_11_the_two_talk_through_the_shared_folder(self):
        app, build = self.app(), self.build()
        app.answers, build.answers = [True], [True]
        build.after(600, lambda: setattr(build, 'abort', True))

        def opened():
            self.assertIn('StartAndroidActivity(org.xbmc.povi)', app.orders)
            app.front = '700'
            build.run()
            self.assertEqual(build.orders, ['StartAndroidActivity(org.xbmc.povb)'])
            self.assertEqual(build.kept, ['settings', 'remembered'])
            app.after(3, lambda: setattr(app, 'front', '0'))
        app.after(8, opened)
        self.assertEqual(app.run(), 'killed')
        self.here()
        self.assertEqual((len(app.asked), len(build.asked)), (1, 1))
        self.assertIn(app.talk.THERE, app.asked[0])
        self.assertEqual(os.listdir(self.music), [])
        again = self.build()                        # the same note is not asked twice, and nothing is left there
        again.after(60, lambda: setattr(again, 'abort', True))
        again.run()
        self.assertEqual(again.asked, [])

    def shut(self, module, end=r'kodi-povil-[0-9a-f]{16}\.mp3$'):
        """Android lets this module see the files of the other one in the Music folder, and open none of them."""
        def opens(path, mode='r', *more, **how):
            if str(path).startswith(self.music) and re.search(end, str(path)) and 'r' in mode:
                raise PermissionError(13, 'Permission denied')
            return open(path, mode, *more, **how)
        return mock.patch.object(module, 'open', opens, create=True)

    def test_an_answer_that_android_does_not_let_the_app_open_comes_straight(self):
        """A television with Android 11: the old build asked, packed and came back, three times, and the app said each time that it had not answered."""
        app, build = self.app(), self.build()
        app.answers, build.answers = [True], [True]
        build.after(600, lambda: setattr(build, 'abort', True))

        def opened():
            app.front = '700'
            build.run()
            app.after(3, lambda: setattr(app, 'front', '0'))
        app.after(8, opened)
        with self.shut(moving), self.shut(app.talk):
            self.assertEqual(app.run(), 'killed')
        self.here()
        self.assertEqual((len(app.asked), len(build.asked)), (1, 1))
        self.assertTrue([line for line in app.lines if 'came straight' in line and 'does not let' in line], app.lines)
        self.assertEqual(os.listdir(self.music), [])
        self.assertFalse(os.path.isdir(app.talk._post()) and os.listdir(app.talk._post()))

    def test_one_that_has_answered_is_left_in_peace_for_a_shorter_while(self):
        for since, ends in ((60, 0), (100, 1)):
            self.setUp()
            ident, mine = moving.ask(self.music, self.carried)
            moving.pack(self.old, self.music, moving.notes(self.music)[0], os.path.join(self.root, 'temp'))
            moving.keep_state(self.new, step='waiting', id=ident, mine='%x' % mine, source='org.xbmc.povi', time=time.time(), opened=time.time() - since)
            app = self.app()
            app.there, app.answers = {'version': (0, 5, 131), 'window': 10000, 'hears': False}, [True, False]
            app.after(30, lambda: setattr(app, 'front', '700'))
            app.after(60, lambda: setattr(app, 'front', '0'))
            with self.shut(moving), self.shut(app.talk):
                app.run()
            self.assertEqual((app.asked, len(app.ended)), ([app.talk.STILL_SHUT] * 2, ends))

    def test_an_answer_of_an_older_wizard_that_the_app_may_not_open(self):
        """That one gives nothing straight: it has to bring its update, and then it does not ask again, and gives what it has made."""
        app = self.app()
        app.there, app.answers = {'version': (0, 5, 131), 'window': 10000, 'hears': False}, [True, True]
        self.opens(app, 20, 60)
        builds = []

        def packed():
            note = moving.notes(self.music)[0]
            moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp'))
            os.makedirs(self.build().talk.CONFIG.PLUGIN_DATA, exist_ok=True)
            self.build().talk._settled(note['id'])

        def updated():
            self.assertEqual(app.asked[1:], [app.talk.STILL_SHUT])
            app.front = '700'
            builds.append(self.build())
            builds[0].after(100, lambda: setattr(builds[0], 'abort', True))
            builds[0].run()
            self.assertEqual(builds[0].asked, [])
            app.after(3, lambda: setattr(app, 'front', '0'))
        app.after(40, packed)
        app.after(90, updated)
        with self.shut(moving), self.shut(app.talk):
            self.assertEqual(app.run(), 'killed')
        self.here()
        self.assertEqual(builds[0].orders, ['StartAndroidActivity(org.xbmc.povb)'])

    def test_somebody_else_at_the_old_build_s_port(self):
        """Any app of the device can read the note there, and answer it. What the old build does not know of is not opened."""
        for knows in (False, True):                 # (and where the package is not even seen in the Music folder, the old build's own word counts)
            self.setUp()
            app = self.app()
            app.there, app.answers = {'version': (0, 5, 132), 'window': 10000, 'hears': True, 'gives': ''}, [True, False]
            self.opens(app, 20, 60)
            away = os.path.join(self.root, 'away')
            os.makedirs(away)

            def gives():
                note = moving.notes(self.music)[0]
                moving.pack(self.old, away, note, os.path.join(self.root, 'temp'))
                path = moving.pack_path(away, note['id'])
                if knows:
                    app.there['gives'] = '%s:%d' % (note['id'], os.path.getsize(path))
                self.doors[9023] = (note['id'], path, lambda: None)
            app.after(30, gives)
            if knows:
                self.assertEqual(app.run(), 'killed')
                self.here()
            else:
                self.assertIsNone(app.run())
                self.assertEqual(app.asked[1:], [app.talk.STILL_BEGINS if app.talk._begins() else app.talk.STILL_OPEN])
                self.assertEqual(len([line for line in app.lines if 'does not know of' in line]), 1)
                self.assertEqual(os.listdir(app.talk._post()), [])
                self.nothing_changed()

    def test_a_second_note_that_the_old_build_can_not_open(self):
        """The app was left and began anew: its new note is there a while before it gives it itself."""
        build, idents = self.build(), []

        def asks(late):
            for name in os.listdir(self.music):
                os.remove(os.path.join(self.music, name))
            idents.append(moving.ask(self.music, self.carried)[0])
            note = os.path.join(self.root, 'note')
            shutil.copyfile(moving.note_path(self.music, idents[-1]), note)
            self.doors.pop(9024, None)
            build.after(late, lambda: self.doors.__setitem__(9024, ('note', note, lambda: None)))
        build.answers = [True, True]
        build.after(5, lambda: asks(1))
        build.after(200, lambda: asks(8))
        build.after(500, lambda: setattr(build, 'abort', True))
        with self.shut(moving, r'-ask\.mp3$'):
            build.run()
        self.assertEqual([line for line in build.lines if 'asked (' in line], ['[Moving] the app asked (%s): yes' % ident for ident in idents])
        stranger = self.build()                     # and a note that is not in the Music folder is nobody's
        os.remove(moving.note_path(self.music, idents[-1]))
        shutil.rmtree(stranger.talk._post())
        stranger.after(200, lambda: setattr(stranger, 'abort', True))
        stranger.run()
        self.assertEqual(stranger.asked, [])

    def test_a_note_that_android_does_not_let_the_old_build_open(self):
        build = self.build()
        ident, _ = moving.ask(self.music, self.carried)
        note = os.path.join(self.root, 'note')
        shutil.copyfile(moving.note_path(self.music, ident), note)
        self.doors[9024] = ('note', note, lambda: None)
        build.answers = [True]
        gives = []

        def fetched():              # (and asks only then, through Kodi's own door, whether that was this build's)
            self.doors[9023][2]()
            build.after(5, lambda: gives.append((build.props['povil.hears'], os.path.getsize(moving.pack_path(post, ident)))))
            build.after(20, lambda: os.remove(moving.note_path(self.music, ident)))
        build.after(200, fetched)
        build.after(400, lambda: setattr(build, 'abort', True))
        post = build.talk._post()
        with self.shut(moving, r'-ask\.mp3$'):
            build.after(150, lambda: self.assertEqual((self.doors[9023][:2], bool(moving.answered(post, ident))), ((ident, moving.pack_path(post, ident)), True)))
            build.run()
        self.assertEqual(len(build.asked), 1)
        self.assertEqual([word for word, _ in gives], ['%s:%d' % (ident, size) for _, size in gives])
        self.assertEqual((len(gives), [name for name in os.listdir(post) if name != 'note']), (1, []))

    def test_the_old_build_takes_its_package_away_when_the_app_could_not(self):
        build = self.build()
        ident, _ = moving.ask(self.music, self.carried)
        build.answers = [True]
        build.after(100, lambda: (self.assertTrue(moving.answered(self.music, ident)), os.remove(moving.note_path(self.music, ident))))
        build.after(200, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual(os.listdir(self.music), [])
        ident, _ = moving.ask(self.music, self.carried)
        no = self.build()
        no.answers = [False]
        no.after(100, lambda: (self.assertTrue(moving.answered(self.music, ident)[1]['no']), os.remove(moving.note_path(self.music, ident))))
        no.after(200, lambda: setattr(no, 'abort', True))
        no.run()
        self.assertEqual(os.listdir(self.music), [])
        write(self.music, 'kodi-povil-%s.mp3' % ('b' * 16))      # one that was left when the old build was ended in the middle
        write(self.music, 'kodi-povil-mine.mp3')
        write(self.music, 'song.mp3')
        last = self.build()
        last.after(20, lambda: setattr(last, 'abort', True))
        last.run()
        self.assertEqual(sorted(os.listdir(self.music)), ['kodi-povil-mine.mp3', 'song.mp3'])

    def test_no_there_and_no_here(self):
        build = self.build()
        ident, _ = moving.ask(self.music, self.carried)
        build.answers = [False]
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual((len(build.asked), build.orders), (1, []))
        self.assertTrue(moving.answered(self.music, ident)[1]['no'])
        with self.assertRaises(ValueError):
            moving.unpack(self.new, self.music, ident, 5)
        for name in os.listdir(self.music):
            os.remove(os.path.join(self.music, name))
        app = self.app()
        app.answers = [False]
        app.run()
        self.assertEqual(app.told, [app.talk.ANY_TIME])
        self.assertEqual(json.loads(read(self.new, 'userdata/addon_data/%s/moved.json' % WIZARD))['answer'], 'no')
        self.assertEqual(app.orders, [])
        app.run()                                   # the next start
        self.assertEqual(len(app.asked), 1)
        app.answers = [False]
        app.run(app.talk.by_hand)                   # the menu's line asks all the same
        self.assertEqual(len(app.asked), 2)

    def test_somebody_who_uses_the_app_for_a_while_hears_what_is_replaced(self):
        app = self.app()
        begun = write(self.new, 'userdata/kodipovil.inside', b'22.0-povil.7')
        app.answers = [False, False]
        app.run()
        self.assertNotIn(app.talk.INSTEAD, app.asked[0])
        os.remove(self.moved)
        os.utime(begun, (time.time() - 7200,) * 2)
        app.run()
        self.assertIn(app.talk.INSTEAD, app.asked[1])

    def test_cancelled_while_it_waits(self):
        app = self.app()
        app.answers = [True, False, None, True]
        for seconds in (2, 5, 8):                   # (a second OK presses the only button there: cancel)
            app.after(seconds, lambda: setattr(app.windows[-1], 'cancel', True))
        app.run()
        self.nothing_changed()
        self.assertEqual(app.asked[1:], [app.talk.STOP] * 3)
        self.assertEqual(app.buttons[1:], [(app.talk.GO_ON, app.talk.END, 10)] * 3)
        self.assertEqual([window.texts[0] for window in app.windows], [app.talk.WAITS] * 3)
        self.assertEqual(app.told, [])
        self.assertFalse(app.windows[-1].open)
        self.assertFalse(os.path.exists(self.moved))

    def test_what_goes_wrong_changes_nothing_and_is_told(self):
        for kind, wrong, text in (('folder', moving.NoRoom(5000000), 'מקום פנוי'), ('folder', OSError(28, 'full'), 'מקום פנוי'), ('app', KeyError('x'), 'לא הצליחה')):
            app = self.app(folders=kind == 'folder')
            app.answers = [True]
            with mock.patch.object(moving, 'copy' if kind == 'folder' else 'ask', side_effect=wrong):
                app.run()
            self.assertEqual(len(app.told), 1)
            self.assertIn(text, app.told[0])
            self.nothing_changed()
            self.assertFalse(app.windows[-1].open)

    def test_the_app_was_ended_while_the_old_build_was_on_the_screen(self):
        app = self.app()
        app.answers = [True]
        app.after(20, lambda: setattr(app, 'abort', True))
        app.run()
        self.assertEqual(moving.state(self.new)['step'], 'waiting')
        note = moving.notes(self.music)[0]
        later = self.app()                          # it has not answered yet: opening it again is offered
        later.answers = [None, True]
        later.after(30, lambda: moving.pack(self.old, self.music, note, os.path.join(self.root, 'temp')))
        self.assertEqual(later.run(), 'killed')
        self.assertEqual(later.asked, [later.talk.STILL] * 2)
        self.assertEqual(later.orders[0], 'StartAndroidActivity(org.xbmc.povi)')
        self.here()

    def test_the_app_was_ended_and_the_answer_is_there_already(self):
        ident, mine = moving.ask(self.music, self.carried)
        moving.keep_state(self.new, step='waiting', id=ident, mine='%x' % mine, source='org.xbmc.povi', time=time.time())
        moving.pack(self.old, self.music, moving.notes(self.music)[0], os.path.join(self.root, 'temp'))
        app = self.app()
        app.after(.2, lambda: self.assertEqual(app.props, {'povil.asks': '1'}))
        self.assertEqual(app.run(), 'killed')
        self.assertEqual(app.asked, [])
        self.here()

    def test_ended_right_after_the_package_was_opened(self):
        ident, mine = moving.ask(self.music, self.carried)
        moving.keep_state(self.new, step='waiting', id=ident, mine='%x' % mine, source='org.xbmc.povi', time=time.time())
        moving.pack(self.old, self.music, moving.notes(self.music)[0], os.path.join(self.root, 'temp'))
        app = self.app()
        with mock.patch.object(app.modules['resources.libs'].inside_app, 'settle_kept', side_effect=Killed()):
            self.assertEqual(app.run(), 'killed')
        self.assertEqual((moving.state(self.new)['step'], len(os.listdir(self.music))), ('waiting', 2))
        later = self.app()                          # it is opened once more, and nobody is asked anything
        self.assertEqual((later.run(), later.asked, os.listdir(self.music)), ('killed', [], []))
        self.here()

    def test_what_it_laid_out_leaves_in_the_end_all_the_same(self):
        """Ended between the last word in its state and the removing."""
        ident, _ = moving.ask(self.music, self.carried)
        write(self.new, 'moving/before/a')
        moving.keep_state(self.new, step='ready', made=[], id=ident)
        self.app().run()
        self.assertEqual(os.listdir(self.music), [])
        self.assertFalse(os.path.exists(os.path.join(self.new, 'moving')))

    def test_back_without_an_answer(self):
        """The old build brought its own update first, and closed."""
        app = self.app()
        app.answers = [True, True, False]
        app.after(5, lambda: setattr(app, 'front', '700'))
        app.after(60, lambda: setattr(app, 'front', '0'))
        app.after(80, lambda: setattr(app, 'front', '700'))
        app.after(90, lambda: setattr(app, 'front', '0'))
        app.run()
        self.assertEqual(app.asked[1:], [app.talk.STILL] * 2)
        self.assertEqual(app.orders, ['PlayerControl(Stop)'] + ['StartAndroidActivity(org.xbmc.povi)'] * 2)
        self.nothing_changed()

    def opens(self, app, at, until):
        app.after(at, lambda: setattr(app, 'front', '700'))
        app.after(until, lambda: setattr(app, 'front', '0'))

    def test_one_that_stood_open_behind_begins_anew(self):
        """It runs with the Wizard it was started with, and that one has never heard of the app: to open it brings it to the front, and no more."""
        for there, ends in (({'version': (0, 5, 114), 'window': 10000, 'hears': False}, 1), ({'version': (0, 5, 132), 'window': 10000, 'hears': False}, 1),
                            ({'version': (0, 5, 132), 'window': 10000, 'hears': True}, 0), ({'version': (0, 5, 114), 'window': 10100, 'hears': False}, 0),
                            ({'version': (0, 5, 114), 'window': 10029, 'hears': False}, 0), (None, 0)):
            app = self.app()
            app.there, app.answers = there, [True, False]
            self.opens(app, 20, 60)
            app.run()
            self.assertEqual(len(app.ended), ends, there)
            self.assertEqual(app.talk.ANEW in app.windows[0].texts, bool(ends))
            self.assertEqual(app.windows[0].texts[-1], app.talk.WAITS)
            self.assertEqual(app.orders[0], 'PlayerControl(Stop)')
            self.assertEqual(set(app.orders[1:]), {'StartAndroidActivity(org.xbmc.povi)'})
            self.assertEqual(len(app.orders) > 2, bool(ends), 'opened in its last second: once more')
            self.nothing_changed()

    def test_back_and_it_is_still_open(self):
        for window, text, ends in ((10000, 'STILL_OPEN', 1), (10025, 'STILL_OPEN', 1), (10100, 'STILL_ASKS', 0), (10101, 'STILL_WORKS', 0), (10029, 'STILL_PICKS', 0)):
            app = self.app()
            app.there, app.answers = {'version': (0, 5, 132), 'window': 10000, 'hears': True}, [True, True, False]
            app.after(6, lambda: app.there.update(window=window))
            self.opens(app, 5, 60)
            app.after(61, lambda: self.opens(app, 15, 40))
            app.run()
            self.assertEqual(app.asked[1:2], [getattr(app.talk, text)])
            self.assertEqual(app.asked[2:], [app.talk.STILL if ends else getattr(app.talk, text)])
            self.assertEqual(len(app.ended), ends)
            self.nothing_changed()

    def test_one_that_has_just_begun_is_left_in_peace(self):
        """It may be bringing its update: whoever comes back after half a minute goes there once more, and it is not ended in the middle."""
        for stays, ends in ((30, 1), (400, 2)):
            app = self.app()
            app.there, app.answers = {'version': (0, 5, 114), 'window': 10000, 'hears': False}, [True, True, False]
            begun = dict(app.there)
            app.after(20, lambda: app.__dict__.update(there=begun, front='700'))
            app.after(20 + stays, lambda: setattr(app, 'front', '0'))
            app.after(20 + stays + 20, lambda: app.__dict__.update(there=begun, front='700'))
            app.after(20 + stays + 50, lambda: setattr(app, 'front', '0'))
            app.run()
            self.assertEqual(app.asked[1:], [app.talk.STILL_BEGINS if ends == 1 else app.talk.STILL_OPEN, app.talk.STILL_BEGINS])
            self.assertEqual(len(app.ended), ends)
            self.nothing_changed()
        ident, mine = moving.ask(self.music, self.carried)      # the same after this app was ended meanwhile
        moving.keep_state(self.new, step='waiting', id=ident, mine='%x' % mine, source='org.xbmc.povi', time=time.time(), opened=time.time() - 60)
        app = self.app()
        app.there, app.answers = {'version': (0, 5, 114), 'window': 10000, 'hears': False}, [False]
        app.run()
        self.assertEqual((app.asked, app.ended), ([app.talk.STILL_BEGINS], []))

    def test_a_second_try_from_the_menu_knows_it_as_well(self):
        home, ended, now = {}, [], 0
        for _ in range(2):                          # (each line of the menu is a Python of its own, and only the home's words stay)
            app = self.app()
            app.props.update(home)
            app.now = now
            app.there, app.answers = {'version': (0, 5, 114), 'window': 10000, 'hears': False}, [False]
            begun = dict(app.there)
            self.opens(app, 20, 40)
            app.after(21, lambda: setattr(app, 'there', begun))
            app.run(app.talk.move, ('app', 'org.xbmc.povi'))
            self.assertEqual((moving.state(self.new), app.asked), ({}, [app.talk.STILL_BEGINS]))
            home, ended, now = dict(app.props), ended + app.ended, app.now
        self.assertEqual(len(ended), 1)

    def test_the_answer_comes_while_the_question_stands(self):
        for answer in (True, False):
            self.setUp()
            app = self.app()
            app.there, app.answers = {'version': (0, 5, 132), 'window': 10000, 'hears': True}, [True, answer]
            real, packed = app.talk._question, []

            def question(heading, text, *more, **how):
                if text == app.talk.STILL_OPEN:
                    packed.append(moving.pack(self.old, self.music, moving.notes(self.music)[0], os.path.join(self.root, 'temp')))
                return real(heading, text, *more, **how)
            app.talk._question = question
            self.opens(app, 5, 40)
            self.assertEqual(app.run(), 'killed')
            self.assertEqual((len(packed), app.ended, app.orders.count('StartAndroidActivity(org.xbmc.povi)')), (1, [], 1))
            self.here()

    def test_the_note_is_written_once_more(self):
        """It counts for two hours. Somebody who comes back after that, or whose old build has looked already, is heard all the same."""
        app, seen = self.app(), []
        app.there, app.answers = {'version': (0, 5, 132), 'window': 10000, 'hears': True}, [True, True, False]

        def old():
            (name,) = os.listdir(self.music)
            os.utime(os.path.join(self.music, name), (time.time() - 9000,) * 2)
            seen.append((moving.notes(self.music), open(os.path.join(self.music, name), 'rb').read(), dict({'opened': None}, **moving.state(self.new))))
        self.opens(app, 5, 9000)
        app.after(8000, old)
        app.after(9015, lambda: seen.append((moving.notes(self.music), b'', moving.state(self.new))))
        app.run()
        (before, data, had), (after, _, has) = seen
        self.assertEqual((before, len(after), after[0]['id'], after[0]['key']), ([], 1, had['id'], json.loads(data)['key']))
        self.assertEqual(({**had, 'time': 0}, has['time'] - had['time'] > 8000), ({**has, 'time': 0, 'opened': had['opened']}, True))

    def test_the_old_build_says_that_it_hears(self):
        for child, hears in ((False, '1'), (True, '')):
            build = self.build()
            build.child, build.props['povil.hears'] = child, 'from before'
            build.after(1, lambda: setattr(build, 'abort', True))
            build.run()
            self.assertEqual(build.props['povil.hears'], hears)
        build = self.build()
        build.props['povil.hears'] = '1'
        with mock.patch.object(build.talk, '_clean', side_effect=ValueError('x')):
            build.run()
        self.assertEqual(build.props['povil.hears'], '')

    def test_it_did_not_open(self):
        app = self.app()
        app.answers = [True, False]
        app.run()
        self.assertEqual(app.asked[1:], [app.talk.STILL])
        self.assertLess(app.now, 40)
        self.nothing_changed()

    def test_a_no_there_is_heard_here(self):
        for answers, wrong in (([False], None), ([True], KeyError('x')), ([True], OSError(28, 'full')), ([True, True], moving.Stopped())):
            app, build = self.app(), self.build()
            app.answers, build.answers = [True], list(answers)
            build.after(600, lambda: setattr(build, 'abort', True))
            app.after(8, lambda: setattr(app, 'front', '700'))
            app.after(9, lambda: mock.patch.object(moving, 'collect', side_effect=wrong).__enter__() if wrong else None)
            app.after(10, build.run)
            build.after(500, lambda: app.after(1, lambda: None))
            real = moving.collect
            try:
                app.run()
            finally:
                moving.collect = real
            self.assertEqual(app.told, [app.talk.REFUSED], answers)
            self.assertEqual(build.orders, [])
            self.assertEqual(len(build.told), 1 if isinstance(wrong, (KeyError, OSError)) else 0)
            build.talk._clean(self.music)
            self.nothing_changed()

    def test_a_window_that_kodi_closed_is_no_answer(self):
        """The skin is loaded anew at the first start after an update, and that closes every window."""
        build = self.build()
        ident, _ = moving.ask(self.music, self.carried)
        build.answers = [None, None, True]
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual(len(build.asked), 3)
        self.assertFalse(moving.answered(self.music, ident)[1].get('no'))
        app = self.app()
        app.answers = [None, False]
        app.run()
        self.assertEqual(len(app.asked), 2)

    def test_nobody_answers_at_all(self):
        """Three times in one start, and at the next start again: nobody has said no."""
        build = self.build()
        moving.ask(self.music, self.carried)
        for asked in (3, 6):
            build.answers = [None] * 9
            build.after(20, lambda: write(self.music, 'song%d.mp3' % asked))        # (something else is laid into that folder)
            build.after(300, lambda: setattr(build, 'abort', True))
            build.run()
            self.assertEqual(len(build.asked), asked)
        app = self.app()
        for asked in (3, 6):
            app.answers = [None] * 9
            app.run()
            self.assertEqual(len(app.asked), asked)
        self.assertFalse(os.path.exists(self.moved))
        waits = self.app()                          # it has a note out there, and nobody says whether to open the old build again
        waits.answers = [True] + [None] * 9
        waits.run()
        self.assertEqual(waits.asked[1:], [waits.talk.STILL] * 3)
        self.assertEqual(moving.state(self.new), {})

    def test_kodi_closes_in_the_middle_of_it(self):
        """Nobody has said stop: nothing is told, and the next start asks again or goes on."""
        real = moving._copy

        def closes(kodi):
            def copy(source, target, step):
                kodi.abort = True
                real(source, target, step)
            return copy
        app = self.app(folders=True)
        app.answers = [True]
        with mock.patch.object(moving, '_copy', closes(app)):
            self.assertNotEqual(app.run(), 'killed')
        self.assertEqual((app.told, app.orders), ([], ['PlayerControl(Stop)']))
        self.assertFalse(any(window.open for window in app.windows))
        self.assertTrue(os.path.isdir(os.path.join(self.new, 'moving', 'new')))
        app = self.app(folders=True)
        app.answers = [None] * 3                    # (what is half there leaves, whatever the answer is)
        app.run()
        self.assertFalse(os.path.exists(os.path.join(self.new, 'moving')))
        app = self.app(folders=True)
        app.answers = [True]
        self.assertEqual(app.run(), 'killed')
        self.here()

    def test_the_old_build_closes_while_it_packs(self):
        build = self.build()
        ident, _ = moving.ask(self.music, self.carried)
        build.answers = [True]
        with mock.patch.object(moving, '_snapshot', side_effect=lambda path, spare: setattr(build, 'abort', True) or path):
            build.run()
        self.assertEqual((build.told, build.orders), ([], []))
        self.assertIsNone(moving.answered(self.music, ident))           # (no 'no' either)
        self.assertFalse(os.path.exists(os.path.join(self.old, 'userdata', 'addon_data', WIZARD, 'moving')))
        again = self.build()
        again.answers = [True]
        again.after(100, lambda: setattr(again, 'abort', True))
        again.run()
        self.assertFalse(moving.answered(self.music, ident)[1].get('no'))

    def test_what_a_package_that_was_cut_left_leaves_at_the_next_start(self):
        left = write(self.old, 'userdata/addon_data/%s/moving/moving.zip' % WIZARD, b'everything, and not closed')
        build = self.build()
        build.after(1, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertFalse(os.path.exists(os.path.dirname(left)))

    def test_the_copy_cannot_take_its_place(self):
        """Kodi has closed by then, so it opens again all the same, with what was there, and tries once more."""
        app = self.app(folders=True)
        app.answers = [True]
        with mock.patch.object(moving, 'lay_in', side_effect=OSError(39, 'not empty')):
            self.assertEqual(app.run(), 'killed')
        self.assertEqual((moving.state(self.new)['step'], moving.state(self.new)['tries']), ('ready', 1))
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')
        again = self.app(folders=True)
        self.assertEqual(again.run(), 'killed')
        self.here()

    def test_the_old_build_was_closed_in_the_middle(self):
        build = self.build()
        moving.ask(self.music, self.carried)
        build.answers = [True]
        with mock.patch.object(moving, 'pack', side_effect=Killed()):
            self.assertEqual(build.run(), 'killed')
        for asked in (1, 0):                        # (and once it has answered it does not ask again, though the note is still there)
            again = self.build()
            again.answers = [True]
            again.after(100, lambda: setattr(again, 'abort', True))
            again.run()
            self.assertEqual(len(again.asked), asked)
            self.assertEqual(again.orders, ['StartAndroidActivity(org.xbmc.povb)'] * asked)

    def test_a_note_of_nobody(self):
        build = self.build(apps=('com.else',))
        moving.ask(self.music, self.carried)
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual(build.asked, [])

    def test_the_app_was_installed_while_the_old_build_stood_behind_it(self):
        """Kodi remembers which apps there are until it comes back to the screen, and the note is there a moment before."""
        build = self.build(apps=('com.else',))
        moving.ask(self.music, self.carried)
        build.answers = [False]
        build.after(7, lambda: build.apps.append('org.xbmc.povb'))
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual(len(build.asked), 1)

    def test_the_old_build_asks_wherever_the_viewer_left_it(self):
        build = self.build()                        # in the Wizard's menu, whose line brought the app
        moving.ask(self.music, self.carried)
        build.conditions, build.answers = {build.talk.QUIET: False}, [False]
        build.after(20, lambda: self.assertEqual(len(build.asked), 1))
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual((len(build.asked), build.orders), (1, []))
        build = self.build()                        # at the home for a long time: the clock stands over it
        moving.ask(self.music, self.carried)
        build.dialog, build.answers = 11166, [False]
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual((len(build.asked), build.orders), (1, ['Dialog.Close(1166,true)']))
        build = self.build()                        # in the middle of a film: when that is over
        moving.ask(self.music, self.carried)
        build.conditions, build.answers = {build.talk.ANYWHERE: False}, [False]
        build.after(300, lambda: (self.assertEqual(build.asked, []), build.conditions.clear()))
        build.after(400, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual(len(build.asked), 1)

    def test_no_question_while_a_skin_or_a_profile_is_loaded(self):
        for side in (self.build, self.app):
            if side == self.build:
                moving.ask(self.music, self.carried)
            kodi = side()
            kodi.window, kodi.answers = 9999, [False]
            kodi.after(50, lambda: (self.assertEqual(kodi.asked, []), setattr(kodi, 'window', 10000)))
            kodi.after(150, lambda: setattr(kodi, 'abort', True))
            kodi.run()
            self.assertEqual(len(kodi.asked), 1)
            for name in os.listdir(self.music):
                os.remove(os.path.join(self.music, name))

    def test_what_the_two_conditions_say(self):
        talk = self.build().talk
        self.assertEqual(talk.QUIET, 'Window.IsActive(home) + !System.HasActiveModalDialog')
        self.assertEqual(talk.ANYWHERE, '!System.HasActiveModalDialog + !Window.IsActive(startup) + !Window.IsActive(loginscreen) + '
                         '!Window.IsActive(profiles) + !Window.IsActive(fullscreenvideo) + !Window.IsActive(visualisation)')
        gallery = (ROOT / 'skin.povil.onyx/xml/Custom_LivingGallery.xml').read_text('utf-8')
        self.assertIn('id="%d"' % (talk.GALLERY - 10000), gallery[:200])

    def test_the_welcome_hears_at_once_whether_there_is_a_question(self):
        for apps, word in ((('org.xbmc.povi',), '1'), (('com.else',), '0')):
            app = self.app(apps=apps)
            app.answers, app.settled = [False], False           # (the app's own first start is still laying its files)
            app.after(.5, lambda: self.assertEqual((app.props, app.asked), ({'povil.asks': word}, [])))
            app.after(50, lambda: self.assertEqual((app.props, app.asked), ({'povil.asks': word}, [])))
            app.after(51, lambda: setattr(app, 'settled', True))
            app.run()
            self.assertGreaterEqual(app.now, 51)
            self.assertEqual(app.props, {'povil.asks': '0'})
            self.assertEqual(len(app.asked), int(word))

    def test_a_note_that_nobody_answered_leaves_and_the_question_comes_again(self):
        app = self.app()
        app.answers = [True]
        app.after(20, lambda: setattr(app, 'abort', True))
        app.run()
        moving.keep_state(self.new, **dict(moving.state(self.new), time=time.time() - moving.FRESH - 1))
        later = self.app()
        later.answers = [False]
        later.run()
        self.assertEqual(len(later.asked), 1)
        self.nothing_changed()

    def test_cut_before_the_copy_took_its_place(self):
        moving.copy(self.old, self.new, self.carried)
        write(moving.staging(self.new), 'userdata/addon_data/%s/moved.json' % WIZARD, json.dumps({'answer': 'yes'}))
        moving.keep_state(self.new, step='ready', made=[])
        app = self.app()
        self.assertEqual(app.run(), 'killed')
        self.assertEqual(app.asked, [])
        self.assertEqual([window.texts[0] for window in app.windows], [app.talk.AGAIN])         # (nobody sees it close without a word)
        self.here()

    def test_a_service_knows_that_kodi_closes_before_it_is_told(self):
        """29 Dec 2026, the first run between two real apps: the monitors of the app's services know it by themselves (home_first.py), and from then on
        none of them waits any more, so Kodi's own word never came. It waited for that word until Kodi ended it, and the app opened again with nothing."""
        app = self.app(folders=True)
        app.answers, app.tells, app.writes_at = [True], False, 9        # (a slow box: Kodi writes its settings long after that)
        self.assertEqual(app.run(), 'killed')
        self.here()

    def test_from_the_menu_only_kodi_s_word_comes(self):
        """Nobody tells a script that is no service to stop."""
        app = self.app(folders=True)
        app.answers, app.stops = [True], False
        self.assertEqual(app.run(app.talk.by_hand), 'killed')
        self.here()

    def test_it_does_not_try_for_ever(self):
        """Kodi ends its scripts before they have done it, or only the Wizard had to stop: each start tries again, but not a fourth time."""
        app = self.app(folders=True)
        app.answers, app.tells, app.writes_at = [True], False, None
        self.assertNotEqual(app.run(), 'killed')
        self.assertEqual((moving.state(self.new)['step'], moving.state(self.new)['tries']), ('ready', 1))
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')
        moving.keep_state(self.new, **dict(moving.state(self.new), tries=2))
        third = self.app(folders=True)
        third.xbmc.executebuiltin = third.orders.append                 # (it does not close at all)
        self.assertNotEqual(third.run(), 'killed')
        self.assertEqual((third.orders[-2:], moving.state(self.new)['tries']), (['Quit', 'StartAndroidActivity(org.xbmc.povb)'], 3))
        last = self.app(folders=True)
        self.assertNotEqual(last.run(), 'killed')
        self.assertEqual((last.orders, last.told), ([], [last.talk.FAILED]))
        self.nothing_changed()

    def test_the_second_time_it_does_not_insist_on_the_log(self):
        moving.copy(self.old, self.new, self.carried)
        write(moving.staging(self.new), 'userdata/addon_data/%s/moved.json' % WIZARD, json.dumps({'answer': 'yes'}))
        moving.keep_state(self.new, step='ready', made=[], tries=1)
        app = self.app()
        app.tells, app.writes_at = False, None
        self.assertEqual(app.run(), 'killed')
        self.here()

    def test_the_first_start_with_everything_here(self):
        write(self.new, 'moving/before/a')          # ('ready' with nothing that waits: it took its place)
        moving.keep_state(self.new, step='ready', made=['inputstream.adaptive', 'pvr.iptvsimple'])
        app = self.app()
        app.run()
        self.assertEqual(app.told, [app.talk.HERE])
        self.assertGreater(app.now, 60)             # (what was here before leaves after a good minute)
        self.assertFalse(os.path.exists(os.path.join(self.new, 'moving')))
        self.assertEqual((app.orders, app.anew), ([], [[]]))             # (what is made anew for each Kodi comes after that: made_anew.py)

    def test_kodi_that_does_not_close_changes_nothing(self):
        app = self.app(folders=True)
        app.answers = [True]
        app.order = app.orders.append
        app.xbmc.executebuiltin = app.orders.append
        self.assertNotEqual(app.run(), 'killed')
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')
        self.assertEqual(moving.state(self.new)['step'], 'ready')       # (the next start does it)

    def test_who_is_never_asked(self):
        build = self.build()                        # (the old build answers in every profile that is not a child's)
        moving.ask(self.music, self.carried)
        build.master, build.answers = False, [True]
        build.after(100, lambda: setattr(build, 'abort', True))
        build.run()
        self.assertEqual((len(build.asked), build.kept), (1, ['settings']))
        build = self.build()
        moving.ask(self.music, self.carried)
        build.child = True
        build.run()
        self.assertEqual(build.asked, [])
        for change in ({'master': False}, {'child': True}, {'conditions': {'System.Platform.Android': False}}, {'apps': ['com.else']}):
            app = self.app()
            for name, value in change.items():
                setattr(app, name, value)
            app.run()
            self.assertEqual((app.asked, app.orders), ([], []), change)
        app = self.app(folders=True)                # Android 10, and a Kodi without the build in it
        shutil.rmtree(os.path.join(self.old, 'userdata'))
        app.run()
        self.assertEqual(app.asked, [])

    def test_the_question_waits_for_a_quiet_home(self):
        app = self.app()
        app.answers = [False]
        app.conditions = {app.talk.QUIET: False}
        app.after(100, lambda: app.conditions.clear())
        app.after(60, lambda: self.assertEqual((app.asked, app.props), ([], {'povil.asks': '1'})))
        app.run()
        self.assertEqual(len(app.asked), 1)
        self.assertEqual(app.props, {'povil.asks': '0'})


def account(root, ident, **has):
    write(root, 'userdata/addon_data/%s/settings.xml' % ident, '<settings version="2">%s</settings>' % ''.join(
        '<setting id="%s">%s</setting>' % (name.replace('_', '.', 1), value) for name, value in has.items()))


class OnWindows(Both):
    """The installer asks when the app is new. After that the app itself: from the menu, and once when the accounts are connected there and not here."""
    def setUp(self):
        super().setUp()
        account(self.old, 'plugin.video.pov', rd_token='lab', mdblist_token='lab')
        self.before = os.path.join(self.root, 'an older one', 'portable_data')
        for name, text in (('guisettings.xml', guisettings()), ('kodipovil.provisioned', '1')):
            write(self.before, 'userdata/' + name, text)
        self.closed = 1767225600 + 12 * 3600          # (1 Jan 2026, noon)
        os.utime(os.path.join(self.old, 'userdata', 'guisettings.xml'), (self.closed, self.closed))
        os.utime(os.path.join(self.before, 'userdata', 'guisettings.xml'), (self.closed - 30 * 86400,) * 2)

    def pc(self, *answers, **more):
        kodi = self.app(folders=True)
        kodi.conditions, kodi.answers = {'System.Platform.Android': False}, list(answers)
        kodi.builds = more.get('builds', [self.before, self.old, self.new])
        kodi.writes_at, kodi.stops = None, True
        return kodi

    def exchanged(self, kodi):
        """What the lines of moving_pc.py do when Kodi has ended."""
        (what, how), = kodi.started
        self.assertEqual(how['cwd'], self.new)
        os.replace(os.path.join(self.new, 'userdata'), how['env']['POVIL_ASIDE'])
        os.replace(os.path.join(moving.staging(self.new), 'userdata'), os.path.join(self.new, 'userdata'))

    def test_the_accounts_are_there_and_not_here(self):
        kodi = self.pc(True)
        kodi.run()
        self.assertEqual((len(kodi.asked), kodi.orders[-1], len(kodi.started)), (1, 'Quit', 1))
        self.assertTrue(kodi.asked[0].startswith(kodi.talk.WAITS_PC), kodi.asked)
        self.assertIn(kodi.talk.AS_IT_WAS, kodi.asked[0])
        self.assertFalse(any('StartAndroidActivity' in order for order in kodi.orders))
        self.assertEqual(moving.state(self.new)['step'], 'ready')
        self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')        # (not before Kodi has ended)
        self.assertTrue(os.path.isdir(os.path.join(self.new, 'addons', 'plugin.video.mine')))
        self.exchanged(kodi)
        Talk.here(self)
        self.assertEqual(kodi.pc.connected(self.new), {'debrid', 'mdblist'})
        again = self.pc()
        again.run()                                     # the next start: nobody is asked, and what stood here leaves
        self.assertEqual((again.asked, again.told, os.path.exists(os.path.join(self.new, 'moving'))), ([], [again.talk.HERE], False))

    def test_a_no_is_heard_once_and_the_menu_has_it_any_time(self):
        kodi = self.pc(False)
        kodi.run()
        self.assertEqual((len(kodi.asked), kodi.told, kodi.started), (1, [kodi.talk.ANY_TIME], []))
        again = self.pc(True)
        again.run()
        self.assertEqual(again.asked, [])
        again.run(again.talk.by_hand)
        self.assertEqual((len(again.asked), len(again.started)), (1, 1))

    def test_the_question_waits_until_nobody_presses_anything(self):
        kodi = self.pc(False)
        kodi.conditions[kodi.talk.STILL_PC] = False
        kodi.after(60, lambda: self.assertEqual((kodi.asked, kodi.props), ([], {'povil.asks': '1'})))
        kodi.after(100, lambda: kodi.conditions.pop(kodi.talk.STILL_PC))
        kodi.run()
        self.assertEqual(len(kodi.asked), 1)
        self.assertTrue(kodi.talk.STILL_PC.startswith(kodi.talk.QUIET) and 'System.IdleTime(' in kodi.talk.STILL_PC)

    def test_who_is_not_asked(self):
        for name, build in (('a debrid is connected here', lambda: account(self.new, 'script.module.acctmgr', torbox_token='lab')),
                            ('nothing is connected there', lambda: [account(self.old, 'plugin.video.pov', rd_token='', mdblist_token='0', trakt_user='empty_setting'),
                                                                    os.remove(os.path.join(self.new, 'userdata', 'addon_data', 'script.module.acctmgr', 'settings.xml'))])):
            build()
            kodi = self.pc()
            kodi.run()
            self.assertEqual((kodi.asked, kodi.started), ([], []), name)
        kodi = self.pc(builds=[])
        kodi.run()
        self.assertEqual(kodi.asked, [])
        account(self.old, 'plugin.video.pov', rd_token='lab')
        kodi = self.pc()
        kodi.inside = False
        kodi.talk.povil_place = types.SimpleNamespace(inside=lambda: False)         # (the build of Kodi 21)
        kodi.run()
        self.assertEqual(kodi.asked, [])

    def test_what_counts_as_connected(self):
        kodi = self.pc()
        for ident, has, kinds in (('plugin.video.pov', {'tb_token': 'x'}, {'debrid'}), ('script.module.acctmgr', {'mdblist_apikey': 'x', 'trakt_token': 'x'}, {'mdblist', 'trakt'}),
                                  ('plugin.video.umbrella', {'realdebridtoken': 'x'}, {'debrid'}), ('plugin.video.pov', {'tmdb_account_id': '7'}, {'tmdb'}),
                                  ('plugin.video.pov', {'rd_token': ' ', 'mdblist_client_id': 'x', 'trakt_client_id': 'x'}, set())):
            root = tempfile.mkdtemp(dir=self.root)
            account(root, ident, **has)
            self.assertEqual(kodi.pc.connected(root), kinds, has)
        self.assertEqual(kodi.pc.connected(os.path.join(self.root, 'nowhere')), set())
        # only a trakt here, and a debrid there: that is missed. A trakt there and another thing here: nothing is
        account(self.new, 'plugin.video.pov', trakt_token='x')
        with mock.patch.dict(os.environ, {'POVIL_OLD_BUILDS': self.old}):
            self.assertEqual(kodi.pc.waits_there()[1], self.old)
            account(self.old, 'plugin.video.pov', tmdb_account_id='7')
            self.assertIsNone(kodi.pc.waits_there())

    def test_the_names_are_those_that_the_add_ons_use(self):
        known = Path(LIBS, 'patches', 'pov_visibility_mgr.py').read_text(encoding='utf-8')
        kodi = self.pc()
        for ident in ('plugin.video.pov', 'script.module.acctmgr'):
            for names in kodi.pc.ACCOUNTS[ident].values():
                for name in names:
                    if not name.startswith(('oc.', 'offcloud.')):           # (that one has no row of its own in POV)
                        self.assertIn("'%s'" % name, known)
        settings = Path(ROOT, 'script.module.acctmgr', 'resources', 'settings.xml').read_text(encoding='utf-8')
        for names in kodi.pc.ACCOUNTS['script.module.acctmgr'].values():
            for name in names:
                self.assertIn('id="%s"' % name, settings)

    def test_from_the_menu_the_one_that_was_open_last_comes_first(self):
        kodi = self.pc(False, True)
        kodi.run(kodi.talk.by_hand)
        self.assertEqual([text.split('. ')[0] for text in kodi.asked], [(kodi.talk.FOUND_PC % day).split('. ')[0] for day in ('1.1.2026', '2.12.2025')])
        self.assertEqual(moving.state(self.new)['source'], self.before)
        self.assertEqual(kodi.told, [])                 # (a no to one of two is no answer to everything)
        kodi = self.pc(False, False)
        kodi.run(kodi.talk.by_hand)
        self.assertEqual((len(kodi.asked), kodi.told), (2, [kodi.talk.ANY_TIME]))
        kodi = self.pc(builds=[self.new, os.path.join(self.root, 'nowhere')])
        kodi.run(kodi.talk.by_hand)
        self.assertEqual((kodi.asked, kodi.told), ([], [kodi.talk.NOBODY_PC]))

    def test_what_waits_for_the_end_does_not_run(self):
        for fault in ({'Popen': mock.Mock(side_effect=PermissionError(5, 'refused'))},
                      {'Popen': lambda *a, **k: types.SimpleNamespace(wait=lambda seconds: 1)}):
            kodi = self.pc(True)
            kodi.pc.subprocess = types.SimpleNamespace(**dict(vars(kodi.pc.subprocess), **fault))
            kodi.run(kodi.talk.by_hand)
            self.assertEqual((kodi.told, 'Quit' in kodi.orders, moving.state(self.new)), ([kodi.talk.FAILED], False, {}))
            self.assertEqual(read(self.new, 'userdata/addon_data/fresh/settings.xml'), b'fresh')
            self.assertFalse(any(window.open for window in kodi.windows))

    def test_the_exchange_did_not_come(self):
        """It was held up (a program had a file in there open): the next starts try again, three times in all."""
        kodi = self.pc(True)
        kodi.run()
        for tries in (2, 3):
            kodi = self.pc()
            kodi.run()
            self.assertEqual((kodi.asked, kodi.orders[-1], moving.state(self.new)['tries']), ([], 'Quit', tries))
        kodi = self.pc()
        kodi.run()
        self.assertEqual((kodi.told, kodi.orders, moving.state(self.new)), ([kodi.talk.FAILED], [], {}))

    def test_texts_that_name_the_old_folder_in_each_way(self):
        was, now = 'C:\\Program Files\\Kodi POV IL\\portable_data', 'C:\\Users\\me\\Kodi POV IL 22\\portable_data'
        for sign in ('\\', '\\\\', '/'):
            old, new = (folder.replace('\\', sign) + sign for folder in (was, now))
            self.assertEqual(moving._settled('a.xml', ('<a>%sx</a>' % old).encode(), was, now), ('<a>%sx</a>' % new).encode())
        self.assertEqual(moving._settled('a.db', was.encode(), was, now), was.encode())

    @unittest.skipUnless(os.name == 'nt', "the lines are Windows' own")
    def test_the_lines(self):
        """In a folder with Hebrew letters and every sign that means something to them. A copy of a small program of Windows plays Kodi.
        Somebody opens Kodi again while it ends: two of these wait. A file is held open. Another userdata is made between the two renamings."""
        system = os.path.join(os.environ['SystemRoot'], 'System32')
        lines = self.pc().pc.LINES
        opens = 'start "" /d "%POVIL_APP%" "%POVIL_APP%\\kodi.exe" -p'
        self.assertEqual((lines.count(opens), lines.count(':lay\n')), (1, 1))
        hidden = {'creationflags': 0x08000000, 'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL}
        at_work = []
        for case, scripts in (('usual', 1), ('two', 2), ('held', 2), ('anew', 1)):
            app = os.path.join(self.root, case, 'אפליקציה & 100% (x)')
            home = os.path.join(app, 'portable_data')
            write(home, 'userdata/guisettings.xml', 'fresh')
            write(home, 'moving/new/userdata/guisettings.xml', 'moved')
            text = lines.replace(opens, 'echo opened>>"%POVIL_HOME%\\opened.txt"')
            write(home, 'moving/exchange.cmd', (text.replace(':lay\n', ':lay\nmd "userdata"\n') if case == 'anew' else text).replace('\n', '\r\n'))
            kodi = shutil.copyfile(os.path.join(system, 'PING.EXE'), os.path.join(app, 'kodi.exe'))
            size, runs = os.path.getsize(kodi), subprocess.Popen([kodi, '-n', '3', '127.0.0.1'], **hidden)
            waits = []
            for _ in range(scripts):
                waits.append(subprocess.Popen('"%s" /d /c "moving\\exchange.cmd"' % os.path.join(system, 'cmd.exe'), cwd=home, env=dict(
                    os.environ, POVIL_HOME=home, POVIL_APP=app, POVIL_ASIDE=moving.aside(home)), **hidden))
                time.sleep(.15)
            at_work.append((case, home, kodi, size, runs, waits, open(os.path.join(home, 'userdata', 'guisettings.xml'), 'rb') if case == 'held' else None))
        for case, home, kodi, size, runs, waits, held in at_work:
            while runs.poll() is None:
                self.assertFalse(os.path.exists(os.path.join(home, 'moving', 'before')), case)
                time.sleep(.05)
        time.sleep(2)
        for case, home, kodi, size, runs, waits, held in at_work:
            if held:
                self.assertEqual((held.read(), os.path.exists(os.path.join(home, 'opened.txt'))), (b'fresh', False))
                held.close()
            self.assertEqual({script.wait(40) for script in waits}, {0}, case)
            self.assertEqual([read(home, name) for name in ('moving/before/guisettings.xml', 'opened.txt')], [b'fresh', b'opened\r\n'], case)
            self.assertEqual(moving.ready(home), case == 'anew')        # (then the copy waits whole, for the next start)
            self.assertEqual(os.listdir(os.path.join(home, 'userdata')), ['guisettings.xml'] if case != 'anew' else [], case)
            if case != 'anew':
                self.assertEqual(read(home, 'userdata/guisettings.xml'), b'moved', case)
            self.assertEqual(os.path.getsize(kodi), size)

    @unittest.skipUnless(os.name == 'nt', "only Windows has such an end")
    def test_a_place_with_more_letters_than_windows_gives_kodi(self):
        name = 'userdata/addon_data/plugin.video.mine/' + '/'.join('d%02d' % n * 12 for n in range(5)) + '/' + 'f' * 60 + '.db'
        source = os.path.join(self.root, 'x.db')
        base = sqlite3.connect(source)
        base.execute('CREATE TABLE a (b)')
        base.commit()
        base.close()
        far = moving._far(os.path.join(self.old, *name.split('/')))
        os.makedirs(os.path.dirname(far))
        shutil.copyfile(source, far)
        asked = []
        with mock.patch.object(moving, '_copy', lambda a, b, step, real=moving._copy: (asked.extend((a, b)), real(a, b, step))[1]):
            moving.copy(self.old, self.new, ())
        self.assertTrue(asked and all(path.startswith('\\\\?\\') for path in asked), asked[:2])
        self.assertTrue(moving._whole(moving._far(os.path.join(moving.staging(self.new), *name.split('/')))))
        self.assertTrue(moving.ready(self.new))
        moving.forget(self.new)
        self.assertFalse(os.path.exists(os.path.join(self.new, 'moving')))


class TheWayToTheApp(Both):
    """The build of Kodi 21: the line in its menu that brings the app, and the word at once when the app has opened it."""
    def test_there_already(self):
        build = self.build()
        build.answers = [True, False]
        for _ in range(2):
            build.run(build.talk.new_app)
        self.assertEqual((build.asked, build.orders), ([build.talk.ALREADY] * 2, ['StartAndroidActivity(org.xbmc.povb)']))

    def test_the_address_goes_to_whatever_opens_addresses(self):
        page = Path(ROOT, 'downloads', 'kodi22', 'index.html').read_text(encoding='utf-8')
        for bits, size in ((32, 4), (64, 8)):
            build = self.build(apps=('com.else',))
            build.answers, build.talk.struct = [True], types.SimpleNamespace(calcsize=lambda what: size)
            build.after(2, lambda: setattr(build, 'front', '700'))          # (a browser, or Downloader)
            build.run(build.talk.new_app)
            address = build.talk.APK % bits
            self.assertEqual(build.orders, ['StartAndroidActivity("","android.intent.action.VIEW","","%s")' % address])
            self.assertIn('href="%s"' % address, page)
            self.assertEqual((build.asked, build.told), ([build.talk.BESIDE], []))

    def test_nothing_opens_addresses_here(self):
        build = self.build(apps=())
        build.answers = [True]
        build.run(build.talk.new_app)
        self.assertEqual(build.told, [build.talk.BY_HAND])
        folder = build.talk.PAGE.split('Kodi-POV-IL/')[1]
        self.assertTrue(Path(ROOT, folder, 'index.html').is_file(), 'an address that nobody serves')

    def test_not_now_and_an_android_that_is_too_old(self):
        build = self.build(apps=())
        build.answers = [False]
        build.run(build.talk.new_app)
        self.assertEqual((build.orders, build.told), ([], []))
        build.system = 'Android 6.0.1 API level 23'
        build.run(build.talk.new_app)
        self.assertEqual((build.orders, build.told, len(build.asked)), ([], [build.talk.TOO_OLD], 1))

    def windows(self, listed, came=True, here=False, fits=True, store=False):
        build = self.build(apps=())
        build.conditions, build.brought, build.opened = {'System.Platform.Android': False}, [], []
        build.modules['resources.libs'].app_update = types.SimpleNamespace(
            fits=lambda: fits, of_the_store=lambda: store, read=lambda: listed, bring=lambda *what: build.brought.append((what[0], what[2])) or came)
        build.talk._new_app_here_pc = lambda: here
        return build

    def ask(self, build, *what):
        with mock.patch('webbrowser.open', build.opened.append):
            build.run(*(what or (build.talk.new_app,)))

    def test_windows_brings_the_installer_itself(self):
        build = self.windows({'number': 13})
        build.answers = [True, False]
        self.ask(build)
        self.ask(build)
        self.assertEqual((build.opened, build.brought), ([], [({'number': 13}, build.talk.NEW_BUILD)]))
        self.assertEqual(build.asked, [build.talk.BESIDE_PC % build.talk.BRING_PC] * 2)

    def test_windows_opens_the_page_where_that_does_not_work(self):
        page = ['https://%s/' % self.build().talk.PAGE]
        silent = self.windows(None)
        silent.answers = [True, False]
        self.ask(silent)
        self.ask(silent)
        self.assertEqual((silent.opened, silent.brought, silent.asked), (page, [], [silent.talk.BESIDE_PC % silent.talk.PAGE_PC] * 2))
        for came, opens in ((None, page), (False, [])):           # (it did not work; they stopped it themselves)
            build = self.windows({'number': 13}, came)
            build.answers = [True]
            self.ask(build)
            self.assertEqual(build.opened, opens)

    def test_a_windows_that_the_installer_refuses(self):
        build = self.windows({'number': 13}, fits=False)
        self.ask(build)
        self.assertEqual((build.told, build.asked, build.brought), ([build.talk.TOO_OLD_PC], [], []))
        build.system, build.told[:] = '21.3 (21.3.0) Git:x', []
        self.ask(build, build.talk.after_note, build.talk.NOTE)
        self.assertEqual((build.told, build.asked), ([], []))       # (the news say nothing about it to whoever cannot have it)

    def test_a_kodi_of_the_store_opens_the_page(self):
        """What such a Kodi starts is shut into its own box, and so would be the new build."""
        build = self.windows({'number': 13}, store=True)
        build.answers = [True]
        self.ask(build)
        self.assertEqual((build.asked, build.brought, len(build.opened)), ([build.talk.BESIDE_PC % build.talk.PAGE_PC], [], 1))

    def test_windows_that_has_it(self):
        build = self.windows({'number': 13}, here=True)
        self.ask(build)
        self.assertEqual((build.told, build.asked, build.brought), ([build.talk.ALREADY_PC], [], []))

    def test_the_news_that_tell_about_it_bring_it_too(self):
        """Nobody has to look for a line in a menu: whoever reads the news of the new app gets it from there."""
        build = self.build(apps=())
        build.system, build.answers = '21.3 (21.3.0) Git:x Android 11.0.0 API level 30', [False]
        build.run(build.talk.after_note, build.talk.NOTE)
        self.assertEqual(build.asked, [build.talk.BESIDE])
        build.run(build.talk.after_note, build.talk.NOTE - 1)
        build.run(build.talk.after_note, build.talk.NOTE + 1)
        self.assertEqual(len(build.asked), 1)
        os.remove(os.path.join(build.talk.CONFIG.PLUGIN_DATA, 'new_app_asked'))         # (another device)
        pc = self.windows({'number': 13})
        pc.system, pc.answers = '21.3 (21.3.0) Git:x', [False]
        self.ask(pc, pc.talk.after_note, pc.talk.NOTE)
        self.assertEqual(len(pc.asked), 1)

    def test_whoever_read_the_news_with_an_older_wizard_is_asked_at_the_next_start(self):
        """1 Jan 2027: the Wizard of 0.5.122 brought 0.5.124, showed the news in the same start and asked nothing."""
        for number in (0, 1):                   # (806 itself, or the next news came before that start)
            build, moment = self.build(apps=()), []
            build.system, build.answers = '21.3 (21.3.0) Git:x Android 11.0.0 API level 30', [False]
            build.modules['resources.libs'].mali_subtitles = types.SimpleNamespace(
                _at_rest=lambda is_true, home: moment.append(len(build.asked)) or len(moment) > 3)
            build.run(build.talk.after_note, build.talk.NOTE - 1, True)
            self.assertEqual((build.asked, moment), ([], []))
            build.run(build.talk.after_note, build.talk.NOTE + number, True)
            self.assertEqual((build.asked, moment), ([build.talk.BESIDE], [0, 0, 0, 0]))        # (it waited for a quiet home)
            for later in (True, False):
                build.run(build.talk.after_note, build.talk.NOTE + number, later)
            self.assertEqual(len(build.asked), 1)
            os.remove(os.path.join(build.talk.CONFIG.PLUGIN_DATA, 'new_app_asked'))

    def test_a_device_on_which_nothing_can_be_written_is_not_asked_at_every_start(self):
        build = self.build(apps=())
        build.system, build.answers = '21.3 (21.3.0) Git:x Android 11.0.0 API level 30', [False]
        build.modules['resources.libs'].mali_subtitles = types.SimpleNamespace(_at_rest=lambda is_true, home: True)
        write(self.root, 'no')
        with mock.patch.object(build.talk.CONFIG, 'PLUGIN_DATA', os.path.join(self.root, 'no', 'such')):
            build.run(build.talk.after_note, build.talk.NOTE, True)
            self.assertEqual(build.asked, [])
            build.run(build.talk.after_note, build.talk.NOTE)
            self.assertEqual(build.asked, [build.talk.BESIDE])      # (the news have just promised it)

    def test_who_is_not_asked_after_the_news(self):
        for system, apps in (('21.3 Android 6.0.1 API level 23', ()), ('22.0 (21.90.901) Android 11 API level 30', ()), ('21.3 Android 11 API level 30', ('org.xbmc.povb',))):
            build = self.build(apps=apps)
            build.system = system
            build.run(build.talk.after_note, build.talk.NOTE)
            self.assertEqual((build.asked, build.told, build.orders), ([], [], []), system)
        for here, windows in ((True, True), (False, False)):            # (there already; a Kodi on something else: the app is not for it)
            pc = self.windows({'number': 13}, here=here)
            pc.system, pc.conditions['System.Platform.Windows'] = '21.3', windows
            self.ask(pc, pc.talk.after_note, pc.talk.NOTE)
            self.assertEqual((pc.asked, pc.told), ([], []))

    def test_the_wizard_asks_right_after_the_news(self):
        code = Path(ROOT, 'plugin.program.kodipovilwizard', 'startup.py').read_text(encoding='utf-8')
        tells = code.split('def show_notification(')[1].split('\ndef ')[0]
        asks = ['window.show_notification(msg)', '_after_note(remote_id)']
        self.assertEqual([line.strip() for line in tells.splitlines() if 'window.show_notification(' in line or '_after_note(' in line],
                         asks + ['_after_note(remote_id, True)'] + asks)
        for name in ('quick_update.txt', 'recent_updates.txt'):         # the number is the one that tells about the app
            news = Path(ROOT, 'wizard', 'assets', 'notification_files', name).read_text(encoding='utf-8')
            for number, text in re.findall(r'(?ms)^(\d+)\|\|\|(.*?)(?=^\d+\|\|\||\Z)', news):
                if int(number) == self.build().talk.NOTE:
                    self.assertIn('קודי 22', text.split('\n\n')[0])

    def test_the_menu_of_the_old_build_leads_there(self):
        wizard = Path(ROOT, 'plugin.program.kodipovilwizard', 'resources', 'libs')
        menu, router = ((wizard / name).read_text(encoding='utf-8') for name in ('gui/main_menu.py', 'common/router.py'))
        inside, old = menu.split('def app_listing(')[1].split('def get_listing(')
        self.assertEqual((inside.count("'mode': 'new_app'"), old.count("'mode': 'new_app'")), (0, 1))
        self.assertIn("mode == 'new_app'", router)
        self.assertIn('moving_talk.new_app()', router)

    def test_a_word_at_once_when_the_app_waits(self):
        source = Path(ROOT, 'plugin.program.kodipovilwizard', 'startup.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == '_somebody_waits']
        self.assertLess(source.index('    _somebody_waits()\n'), source.index('import CONFIG\n'), 'it waits for all that is loaded')
        told, there, android = [], set(), [True]
        dialog = types.SimpleNamespace(notification=lambda heading, text, *more: told.append(text))
        scope = {'xbmc': types.SimpleNamespace(getCondVisibility=lambda what: android[0]),
                 'xbmcgui': types.SimpleNamespace(Dialog=lambda: dialog, NOTIFICATION_INFO='info')}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'startup.py', 'exec'), scope)
        place = types.SimpleNamespace(exists=lambda path: path.rsplit('/', 1)[1] in there, translatePath=lambda path: self.old.replace(os.sep, '/'))

        def words():
            told.clear()
            with mock.patch.dict(sys.modules, {'xbmcvfs': place}):
                scope['_somebody_waits']()
            return len(told)
        self.assertEqual(words(), 0)
        write(self.music, 'a song.mp3', b'')
        self.assertEqual(words(), 0)
        ident, _ = moving.ask(self.music, self.carried)
        self.assertEqual(words(), 1)
        for name in ('povil-inside.json', 'povil.child-profile'):       # the app itself; a child's profile, where nothing is asked
            there.add(name)
            self.assertEqual(words(), 0)
            there.clear()
        android[0] = False
        self.assertEqual(words(), 0)
        android[0] = True
        old = time.time() - 3600
        os.utime(moving.note_path(self.music, ident), (old, old))
        self.assertEqual(words(), 0)
        shutil.rmtree(self.music)
        self.assertRaises(OSError, words)                               # (whoever calls it goes on)


if __name__ == '__main__':
    unittest.main()
