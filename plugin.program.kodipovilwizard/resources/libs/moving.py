# -*- coding: utf-8 -*-
"""What a viewer has in the build of Kodi 21 moves into the Kodi 22 app that stands beside it on an Android device.

On Windows the installer does this (tools/kodi22/windows.nsi), and later the app itself (moving_pc.py). Here the two Wizards do it, and what comes out is the same: a
whole copy in the new app, the old build as it was, and at the next start inside_app.py puts right what a move changes.

Up to Android 10 the new app may read the old one's folder, and copies it. Since Android 11 no app looks into the folder of
another: the new one leaves a note in the device's Music folder, the old one asks the viewer and leaves a package there
(moving_talk.py). On a television with Android 11 or 12 an app is shown only sound, pictures and films of others: that is why
both are called .mp3. Whoever has the right to files can read that folder, so the package is closed with a key that only the
new app can make: Diffie-Hellman (RFC 3526, 2048 bit), SHAKE-256 for the stream, HMAC-SHA256 over all of it.

There is no Kodi in this module: the tests run every line of it."""
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
import xml.etree.ElementTree as ET
import zipfile

NEW_APP = 'org.xbmc.povb'
OLD_APPS = ('org.xbmc.povi', 'org.xbmc.kodi')       # the build's own app, and Kodi's own one that the build was installed into
WIZARD = 'plugin.program.kodipovilwizard'
GONE = ('service.xbmc.versioncheck',)               # of Kodi 21, and no more in Kodi 22
FRESH = 2 * 3600                                    # so long a note counts
ROOM = 150 * 1000 * 1000                            # and so much has to stay free on the device
MAGIC = 'kodi-povil-move-1'
PIECE = 1 << 20
SEAL = 32
PATIENCE = 10                                       # so many seconds for a database that somebody else holds

# Pictures, and what was kept only to be quick: Kodi and the add-ons make it again
_STAYS = re.compile(r'''(?ix)
    ^(?: thumbnails/ | database/textures | kodipovil\.inside$ )
  | ^addon_data/(?:
        plugin\.video\.pov/(?:metacache|providerscache|debridcache|fenomcache)\.db
      | plugin\.video\.umbrella/(?:cache|providers|metadata|fanarttv|artwork)\.db
      | plugin\.video\.themoviedb\.helper/(?:database_|blur|crop|desaturate|colors)
      | plugin\.video\.youtube/.*cache[^/]*$
      | service\.subtitles\.kodipovilai/(?:telethon|engine_cache|subsync_probe|cached_subs|downloaded_subs|temp_)
      | plugin\.program\.kodipovilwizard/(?:ota-|wizard[^/]*\.log|moving/|moving_post/|moving_answered\.json)
    )
  | (?:^|/)(?:cache|cache_f|\.cache|temp|tmp|__pycache__|povil_snapshots)/
  | \.(?:povil-tmp|pyc)$
''')
_TEXTS = ('.xml', '.json', '.txt', '.m3u', '.xsp')
# Kodi's folder of pictures: what the app has itself lies in povil_icons. Shortcuts from the build's first days show pictures out of
# media/build_icons, and somebody may have a picture of their own there (the owner's phone, 29 Dec 2026: ten tiles without a picture).
_PICTURE = re.compile(r'(?i)special://home/(media/(?!povil_icons/)[^"\'<>|*?\r\n]+?\.(?:png|jpe?g|gif|webp|bmp|tbn))')
_NAMES_PICTURES = re.compile(r'(?i)/(?:favourites|guisettings|sources|mediasources)\.xml$|/addon_data/(?:skin\.|script\.skin(?:shortcuts|variables)/)')


class Stopped(Exception):
    """The viewer pressed cancel."""


class NoRoom(Exception):
    """args[0]: so many bytes are missing."""


# ---------------------------------------------------------------- what moves
def is_build(home):
    """Does the build stand in this folder of a Kodi, and may it be read?"""
    data = os.path.join(home, 'userdata')
    return any(os.path.isfile(os.path.join(data, *name.split('/'))) and os.access(os.path.join(data, *name.split('/')), os.R_OK)
               for name in ('kodipovil.provisioned', 'addon_data/%s/settings.xml' % WIZARD)) and os.path.isfile(
        os.path.join(data, 'guisettings.xml'))


def _in_use(data):
    """What the profiles use, as one text: their skins, and where their shortcuts lead."""
    more, found = os.path.join(data, 'profiles'), []
    for folder in [data] + [os.path.join(more, name) for name in (sorted(os.listdir(more)) if os.path.isdir(more) else ())]:
        try:
            node = ET.parse(os.path.join(folder, 'guisettings.xml')).getroot().find("setting[@id='lookandfeel.skin']")
            found.append((node.text or '').strip())
        except (OSError, ET.ParseError, AttributeError):
            pass
        try:
            with open(os.path.join(folder, 'favourites.xml'), encoding='utf-8', errors='replace') as source:
                found.append(source.read())
        except OSError:
            pass
    return '\n'.join(found)


def _manifest(folder, ident):
    """(whether an add-on is something by itself or a part for others, what it needs, whether it is made for one Kodi) or None."""
    try:
        root = ET.parse(os.path.join(folder, 'addon.xml')).getroot()
    except (OSError, ET.ParseError):
        return None
    if root.get('id') != ident:
        return None
    ends = list(root.iter('extension'))
    alone = any(point not in ('xbmc.addon.metadata', 'kodi.addon.metadata', 'xbmc.python.module') and
                not point.startswith(('kodi.resource.', 'xbmc.resource.')) for point in (end.get('point') or '' for end in ends))
    return (alone, [node.get('addon') for node in root.iter('import')],
            any(key.startswith('library_') for end in ends for key in end.attrib))


def own_addons(addons, carried, used, parts=()):
    """The add-ons of the old build that the app does not carry: (those that move, those made for Kodi 21 alone). `parts`: the
    add-ons of each part of the build that the app fetches when it is chosen; one that nobody uses stays, with what only it needs."""
    has = {}
    for ident in sorted(os.listdir(addons)) if os.path.isdir(addons) else ():
        if ident not in carried and ident not in GONE:
            what = _manifest(os.path.join(addons, ident), ident)
            if what:
                has[ident] = what

    def with_needs(idents):
        found, look = set(), list(idents)
        while look:
            ident = look.pop()
            if ident in has and ident not in found:
                found.add(ident)
                look += has[ident][1]
        return found
    idle = with_needs(ident for part in parts if not any(ident in used for ident in part) for ident in part)
    moves = with_needs(ident for ident, what in has.items() if what[0] and not what[2] and (ident not in idle or ident in used))
    return sorted(ident for ident in moves if not has[ident][2]), sorted(ident for ident, what in has.items() if what[2])


def switched_on(new, idents):
    """Those of them that the viewer had not switched off in the older build, as its own list of add-ons says. (Reason 2: a Kodi 22 that was once
    opened on that folder did it, because they are not made for it.)"""
    folder = os.path.join(new, 'userdata', 'Database')
    found = [int(re.sub(r'\D', '', name)) for name in (os.listdir(folder) if os.path.isdir(folder) else ()) if re.match(r'Addons\d+\.db$', name)]
    try:
        base = sqlite3.connect(os.path.join(folder, 'Addons%d.db' % max(found)))
        try:
            reason = ' AND disabledReason != 2' if 'disabledReason' in [one[1] for one in base.execute('PRAGMA table_info(installed)')] else ''
            off = {name for name, in base.execute('SELECT addonID FROM installed WHERE enabled = 0' + reason)}
        finally:
            base.close()
    except (sqlite3.Error, ValueError):
        off = ()
    return [ident for ident in idents if ident not in off]


def _walk(folder, name):
    folder = _far(folder)
    for root, folders, files in os.walk(folder):
        folders.sort()
        inner = os.path.relpath(root, folder).replace(os.sep, '/')
        for file in sorted(files):
            yield (name + '/' if inner == '.' else '%s/%s/' % (name, inner)) + file, os.path.join(root, file)


def _pictures(home, found):
    """The pictures of Kodi's folder that the texts among these files name: [(name, file)]."""
    named = set()
    for name, path in found:
        if _NAMES_PICTURES.search(name) and name.lower().endswith(_TEXTS):
            try:
                with open(path, encoding='utf-8', errors='replace') as source:
                    named.update(_PICTURE.findall(html.unescape(source.read(4 * PIECE)).replace(home.rstrip('/') + '/', 'special://home/')))
            except OSError:
                pass
    there = [(name, os.path.join(home, *name.split('/'))) for name in sorted(named) if _stays_inside(name)]
    return [(name, path) for name, path in there if os.path.isfile(path)]


def collect(home, carried, parts=(), pictures=True):
    """([(name, file, size)], [add-ons made for Kodi 21 alone]): everything that moves."""
    data, addons = os.path.join(home, 'userdata'), os.path.join(home, 'addons')
    found = []
    for name, path in _walk(data, 'userdata'):
        inner = re.sub(r'^userdata/(?:profiles/[^/]+/)?', '', name)
        if not _STAYS.search(inner):
            found.append((name, path))
    moves, made = own_addons(addons, set(carried), _in_use(data), parts)
    for ident in moves:
        found += [(name, path) for name, path in _walk(os.path.join(addons, ident), 'addons/' + ident)
                  if '/__pycache__/' not in name and not name.endswith('.pyc')]
    if pictures:
        found += _pictures(home, found)
    sized = []
    for name, path in found:
        try:
            sized.append((name, path, os.path.getsize(path)))
        except OSError:                             # (gone since the look)
            pass
    return sized, made


def room_for(folder, size):
    """NoRoom when the device could not hold this and still breathe."""
    missing = size + ROOM - shutil.disk_usage(folder).free
    if missing > 0:
        raise NoRoom(missing)


# ---------------------------------------------------------------- laying it out in the new app
def staging(home):
    return os.path.join(home, 'moving', 'new')


def _far(path):
    """Windows gives Kodi 260 letters for a path, and a file's place here is longer than in the old build. Written so, there is no such end."""
    return path if os.name != 'nt' or path.startswith('\\\\') else '\\\\?\\' + os.path.abspath(path)


def _settled(name, data, was, now):
    """A text that names the old app's folder names the new one's. (Windows has three ways to write it: with its own sign, with two of them
    in a .json, and Kodi's with "/".)"""
    if was and was != now and name.lower().endswith(_TEXTS) and len(data) < 4 * PIECE:
        data = data.replace(was.rstrip('/').encode() + b'/', now.rstrip('/').encode() + b'/')
        for sign in ('/', '\\', '\\\\') if '\\' in was else ():
            old, new = (folder.rstrip('/\\').replace('\\', '/').replace('/', sign) + sign for folder in (was, now))
            data = data.replace(old.encode(), new.encode())
    return data


def _whole(path):
    """Is this copy of a database whole? (Copied while somebody wrote into it, it can be half one, half the other.)"""
    try:
        base = sqlite3.connect(path)
        try:
            return base.execute('PRAGMA quick_check(1)').fetchone()[0] == 'ok'
        finally:
            base.close()
    except sqlite3.Error:
        return False


def _beside(name, path, names):
    """Is this what sqlite keeps beside a database that moves? It comes with that one, never by itself: a newer one would not fit."""
    base = re.sub(r'-(?:wal|shm|journal)$', '', name)
    return base != name and base in names and _is_database(path[:len(base) - len(name)])


def _is_database(path):
    try:
        with open(path, 'rb') as source:
            return source.read(16) == b'SQLite format 3\0'
    except OSError:
        return False


def _copy(source, target, step):
    with open(source, 'rb') as a, open(target, 'wb') as b:
        while True:
            piece = a.read(PIECE)
            if not piece:
                break
            b.write(piece)
            step(len(piece))


def copy(old, home, carried, parts=(), step=lambda done, total: None):
    """Up to Android 10: from the old app's folder. Returns the add-ons made for Kodi 21 alone."""
    files, made = collect(old, carried, parts)
    total, done = sum(size for _, _, size in files), [0]
    room_for(home, total)
    new, names = _far(staging(home)), {name for name, _, _ in files}
    shutil.rmtree(new, ignore_errors=True)

    def on(count):
        done[0] += count
        step(min(done[0], total), total)
    for name, path, size in files:
        if _beside(name, path, names):
            continue
        target = os.path.join(new, *name.split('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        for again in range(4):
            if again:                               # (somebody is writing into it right now)
                time.sleep(.3)
                for more in ('-wal', '-shm', '-journal'):
                    if os.path.exists(target + more):
                        os.remove(target + more)
            try:
                _copy(path, target, on if not again else lambda count: None)
            except FileNotFoundError:               # (a journal that was just closed)
                break
            if not _is_database(target):
                break
            for more in ('-wal', '-journal'):       # what the old build had not written into it yet belongs to it
                try:
                    _copy(path + more, target + more, lambda count: None)
                except FileNotFoundError:
                    pass
            if _whole(target):
                break
        if os.path.isfile(target) and name.lower().endswith(_TEXTS) and size < 4 * PIECE:
            with open(target, 'rb') as source:
                data = source.read()
            better = _settled(name, data, old, home)
            if better != data:
                with open(target, 'wb') as out:
                    out.write(better)
    return made


# ---------------------------------------------------------------- the note and the package
PRIME = int('FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B'
            '302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7EDEE386BFB5A899FA5AE9F24117C4B1FE6'
            '49286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB9ED529077096966D'
            '670C354E4ABC9804F1746C08CA18217C32905E462E36CE3BE39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718'
            '3995497CEA956AE515D2261898FA051015728E5A8AACAA68FFFFFFFFFFFFFFFF', 16)


def new_key():
    """(what stays here, what is told)"""
    mine = secrets.randbits(384) | 1 << 383
    return mine, pow(2, mine, PRIME)


def _seed(mine, theirs, ident):
    if not 1 < theirs < PRIME - 1:
        raise ValueError('not a key')
    return hashlib.sha256(MAGIC.encode() + b'|' + ident.encode() + b'|' + pow(theirs, mine, PRIME).to_bytes(256, 'big')).digest()


def _stream(seed, place, data):
    pad = hashlib.shake_256(seed + b'stream' + place.to_bytes(8, 'big')).digest(len(data))
    return (int.from_bytes(data, 'big') ^ int.from_bytes(pad, 'big')).to_bytes(len(data), 'big')


def _mac(seed):
    return hmac.new(hashlib.sha256(seed + b'seal').digest(), digestmod=hashlib.sha256)


def note_path(music, ident):
    return os.path.join(music, 'kodi-povil-%s-ask.mp3' % ident)


def pack_path(music, ident):
    return os.path.join(music, 'kodi-povil-%s.mp3' % ident)


def ask(music, carried, ident=None, mine=None):
    """The new app's note. Returns (its number, the secret that opens the answer).
    With both of them: the same note once more, as of now. An old one is not read any more, and the old build looks when something new lies in the folder."""
    ident, (mine, told) = ident or secrets.token_hex(8), (mine, pow(2, mine, PRIME)) if mine else new_key()
    os.makedirs(music, exist_ok=True)
    try:
        os.remove(note_path(music, ident))
    except OSError:
        pass
    with open(note_path(music, ident), 'wb') as out:
        # (pictures: an app before Wizard 0.5.120 refuses a package with something else in it than userdata and add-ons)
        out.write(json.dumps({'what': MAGIC, 'id': ident, 'to': NEW_APP, 'key': '%x' % told, 'has': sorted(carried), 'pictures': True}).encode())
    return ident, mine


def notes(music, now=None):
    """The notes that wait for an answer, the newest first."""
    now, found = time.time() if now is None else now, []
    try:
        names = os.listdir(music)
    except OSError:
        return []
    for name in names:
        ident = re.match(r'kodi-povil-([0-9a-f]{16})-ask\.mp3$', name)
        if not ident:
            continue
        try:
            path = os.path.join(music, name)
            written = os.path.getmtime(path)
            if not -600 < now - written < FRESH or os.path.getsize(path) > 200000:
                continue
            with open(path, 'rb') as source:
                note = json.loads(source.read().decode('utf-8'))
            if note['what'] == MAGIC and note['to'] == NEW_APP and note['id'] == ident.group(1) and 1 < int(note['key'], 16) < PRIME - 1:
                note['has'] = {str(one) for one in note['has']}
                found.append((written, note))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return [note for _, note in sorted(found, key=lambda one: -one[0])]


def _snapshot(path, spare):
    """A database as it is at this moment, though the old build is running: a copy that sqlite itself makes."""
    if os.path.exists(spare):
        os.remove(spare)
    end = time.monotonic() + PATIENCE

    def still(status, remaining, total):            # (sqlite tries for ever by itself)
        if status in (5, 6) and time.monotonic() > end:     # (busy, locked)
            raise sqlite3.OperationalError('somebody holds it')
    source = sqlite3.connect(path, timeout=min(5, PATIENCE))
    try:
        target = sqlite3.connect(spare)
        try:
            source.backup(target, progress=still)
        finally:
            target.close()
    finally:
        source.close()
    return spare


def pack(home, music, note, temp, parts=(), step=lambda done, total: None):
    """The old build's answer. Returns the add-ons that stay because they were made for Kodi 21 alone."""
    shutil.rmtree(temp, ignore_errors=True)         # (of one that was cut: everything, and not closed)
    files, made = collect(home, note['has'], parts, note.get('pictures') is True)
    total, done = sum(size for _, _, size in files) or 1, 0
    room_for(home, total)
    os.makedirs(temp, exist_ok=True)
    plain, spare = os.path.join(temp, 'moving.zip'), os.path.join(temp, 'moving.db')
    target = pack_path(music, note['id'])
    try:
        names = {name for name, _, _ in files}
        with zipfile.ZipFile(plain, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as out:
            for name, path, size in files:
                if _beside(name, path, names) or not _stays_inside(name):
                    continue                        # (the first are in the copy that sqlite makes)
                come = [('', path)]
                if _is_database(path):
                    try:
                        come = [('', _snapshot(path, spare))]
                    except sqlite3.Error:           # as it lies there
                        come += [(end, path + end) for end in ('-wal', '-journal') if os.path.exists(path + end)]
                for end, one in come:
                    try:
                        source = open(one, 'rb')
                    except OSError:                 # (gone since the look, or closed to everybody)
                        continue
                    # (by its name alone: a date before 1980, from a device whose clock had not been set yet, is none for a zip)
                    with source, out.open(name + end, 'w', force_zip64=size >= 1 << 30) as into:
                        shutil.copyfileobj(source, into, PIECE)
                done += size
                step(done * .8, total)
        size = os.path.getsize(plain)
        room_for(home, size)
        mine, told = new_key()
        seed = _seed(mine, int(note['key'], 16), note['id'])
        head = json.dumps({'what': MAGIC, 'id': note['id'], 'key': '%x' % told, 'size': size, 'home': home, 'made': made}).encode() + b'\n'
        seal = _mac(seed)
        seal.update(head)
        with open(plain, 'rb') as source, open(target, 'wb') as out:
            out.write(head)
            for place in range((size + PIECE - 1) // PIECE):
                piece = _stream(seed, place, source.read(PIECE))
                seal.update(piece)
                out.write(piece)
                step(total * (.8 + .2 * place * PIECE / size), total)
            out.write(seal.digest())
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        if os.path.exists(target):
            os.remove(target)
        raise
    finally:
        for path in (plain, spare):
            if os.path.exists(path):
                os.remove(path)
    return made


def _stays_inside(name):
    """A name in the package: below userdata, addons or media, with no way out of there, and one that can be written down."""
    parts = name.split('/')
    try:
        name.encode('utf-8')
    except UnicodeError:
        return False
    return parts[0] in ('userdata', 'addons', 'media') and len(parts) > 1 and not any(
        part in ('', '.', '..') or '\\' in part or ':' in part for part in parts)


def refuse(music, ident):
    """The old build's other answer: nothing comes."""
    with open(pack_path(music, ident), 'wb') as out:
        out.write(json.dumps({'what': MAGIC, 'id': ident, 'size': 0, 'no': True}).encode() + b'\n' + bytes(SEAL))


def answered(music, ident):
    """The answer to this note, once the whole of it is there: (its file, its first line read, that line as it is) or None."""
    path = pack_path(music, ident)
    try:
        with open(path, 'rb') as source:
            line = source.readline(PIECE)
        head = json.loads(line.decode('utf-8'))
        if head['what'] == MAGIC and head['id'] == ident and os.path.getsize(path) == len(line) + head['size'] + SEAL:
            return path, head, line
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def unpack(home, music, ident, mine, step=lambda done, total: None):
    """The package becomes a folder of the new app. ValueError when it was not made for this note, or is not whole. (Who made it nobody can
    know: whoever has the right to files could answer in the old build's place, but not read what the old build answers.)"""
    path, head, line = answered(music, ident) or (None, {}, b'')
    if not path or head.get('no'):
        raise ValueError('nothing to open')
    seed = _seed(mine, int(head['key'], 16), ident)
    folder, new = os.path.join(home, 'moving'), staging(home)
    os.makedirs(folder, exist_ok=True)
    room_for(home, head['size'])
    plain, seal, size = os.path.join(folder, 'pack.zip'), _mac(seed), head['size']
    seal.update(line)
    try:
        with open(path, 'rb') as source, open(plain, 'wb') as out:
            source.seek(len(line))
            for place in range((size + PIECE - 1) // PIECE):
                piece = source.read(min(PIECE, size - place * PIECE))
                seal.update(piece)
                out.write(_stream(seed, place, piece))
                step(.3 * place * PIECE, size)
            if not hmac.compare_digest(seal.digest(), source.read(SEAL)):
                raise ValueError('not whole')
        shutil.rmtree(new, ignore_errors=True)
        with zipfile.ZipFile(plain) as pack_:
            total, done = sum(one.file_size for one in pack_.infolist()) or 1, 0
            room_for(home, total)
            for one in pack_.infolist():
                if not _stays_inside(one.filename):
                    raise ValueError('a name that leads elsewhere')
                target = os.path.join(new, *one.filename.split('/'))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with pack_.open(one) as source, open(target, 'wb') as out:
                    if one.file_size < 4 * PIECE:
                        out.write(_settled(one.filename, source.read(), head.get('home'), home))
                    else:
                        shutil.copyfileobj(source, out, PIECE)
                done += one.file_size
                step(size * (.3 + .7 * done / total), size)
    finally:
        if os.path.exists(plain):
            os.remove(plain)
    return [str(one) for one in head.get('made') or ()]


# ---------------------------------------------------------------- the exchange
def state_path(home):
    return os.path.join(home, 'moving', 'state.json')


def state(home):
    """How far the move has come in the new app: {} or {'step': waiting | ready | here, ...}."""
    try:
        with open(state_path(home), encoding='utf-8') as source:
            found = json.load(source)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def keep_state(home, **what):
    path = state_path(home)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.new', 'w', encoding='utf-8') as out:
        json.dump(what, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(path + '.new', path)


def ready(home):
    """Does a whole copy wait to take its place?"""
    return os.path.isfile(os.path.join(staging(home), 'userdata', 'guisettings.xml'))


def beside(home):
    """What comes along and stands beside the viewer's data: add-ons and pictures that are not here yet."""
    new = staging(home)
    addons = os.path.join(new, 'addons')
    for ident in sorted(os.listdir(addons)) if os.path.isdir(addons) else ():
        place = os.path.join(home, 'addons', ident)
        if os.path.isdir(place):                    # (the same one, brought here by the viewer: this Kodi's own stays)
            continue
        os.makedirs(os.path.dirname(place), exist_ok=True)
        os.replace(os.path.join(addons, ident), place)
    for name, path in list(_walk(os.path.join(new, 'media'), 'media')):
        place = os.path.join(home, *name.split('/'))
        try:
            if not os.path.exists(place):
                os.makedirs(os.path.dirname(place), exist_ok=True)
                os.replace(path, place)
        except OSError:                             # (a picture holds nobody up)
            pass


def aside(home):
    """A free name for what the app made for somebody new."""
    return next(path for path in (os.path.join(home, 'moving', name) for name in ['before'] + ['between-%d' % n for n in range(1000)])
                if not os.path.exists(path))


def lay_in(home):
    """The copy takes the place of what the app made for somebody new: a few renamings. This has to come after Kodi has written
    its last file there, right before it ends. A cut in between is no harm: the next start does it once more, from the state."""
    beside(home)
    new, there, before = staging(home), os.path.join(home, 'userdata'), None
    for again in range(20):
        if os.path.isdir(there):
            away = aside(home)
            os.replace(there, away)
            before = before or away
        try:
            return os.replace(os.path.join(new, 'userdata'), there)
        except OSError:                             # (an add-on that still runs has just made that folder anew)
            if again == 19:
                if before and not os.path.exists(there):
                    os.replace(before, there)
                raise


def forget(home, everything=False):
    """What the move left in the new app's folder leaves. What stood in its place before leaves only with `everything`, after a start in which
    all has come: a cut between the two renamings may have left it here alone. The state goes first: 'ready' without a copy means that it took its place."""
    folder = os.path.join(home, 'moving')
    for path in (folder,) if everything else [os.path.join(folder, name) for name in ('state.json', 'state.json.new', 'new', 'pack.zip', 'exchange.cmd', 'busy')]:
        if os.path.isdir(path):
            shutil.rmtree(_far(path), ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    if os.path.isdir(folder) and not os.listdir(folder):
        os.rmdir(folder)
    return not os.path.exists(folder)
