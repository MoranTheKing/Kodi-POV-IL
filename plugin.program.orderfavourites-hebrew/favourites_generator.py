# -*- coding: utf-8 -*-
# Dynamic, JSON-driven favourites generator for the Kodi POV IL build.
#
# Builds each skin's defaults from resources/favourites_config.json, then
# three-way merges against the last generated defaults. Kodi user edits remain
# authoritative, including order, icon/action edits, additions and deletions.
#
# Public API:
#   generate_favourites_xml(skin_id, merge=True, write=True) -> str (the XML)
#
# The config defines a dictionary of named tiles plus, per skin, an ordered list
# of tile keys (or an 'inherit' of another skin) and optional per-tile overrides
# (icon/action/name). A tile 'icon' is either a bare filename (joined with the
# config's icon_base, e.g. special://home/media/povil_icons/<file> -- the global
# media folder that media_installer.py deploys/overwrites the icons into) or a
# full special:// / http(s) path used verbatim.
#
# Designed to be import-safe outside Kodi (xbmc* are optional) so it can be unit
# tested, and to be loaded cross-addon by the wizard's skin switcher.

import json
import os
import re
import tempfile
import sqlite3
import uuid
import zlib
from contextlib import closing, contextmanager
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree as ET

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None

try:
    import xbmc
except Exception:
    xbmc = None

try:
    import xbmcgui
except Exception:
    xbmcgui = None


FAVOURITES_PATH = 'special://profile/favourites.xml'
STATE_PATH = ('special://profile/addon_data/'
              'plugin.program.orderfavourites-hebrew/favourites_state.json')
DEFAULT_SKIN_KEY = 'default'
# The shortcuts to the viewer's own lists: they come and go with an account.
ACCOUNTS = ('trakt', 'tmdb', 'mdblist')
LAYOUT = 5

def _log(msg, error=False):
    if xbmc is None:
        return
    try:
        level = xbmc.LOGERROR if error else xbmc.LOGINFO
        xbmc.log('[orderfavourites favourites_generator] ' + msg, level)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Config & Conditionals
# ---------------------------------------------------------------------------
def _config_path():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, 'resources', 'favourites_config.json')


def _load_config(config_path=None):
    path = config_path or _config_path()
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


_VIS_MGR = None


def _version(folder):
    """The version in an add-on's folder as numbers; () when there is no add-on in it."""
    try:
        with open(os.path.join(folder, 'addon.xml'), encoding='utf-8', errors='replace') as source:
            found = re.search(r'<addon\b[^>]*?\sversion\s*=\s*["\']([^"\']+)', source.read(65536), re.S)
    except OSError:
        return ()
    return tuple(int(part) for part in re.findall(r'\d+', found.group(1))) if found else ()


def _folder(ident):
    """The folder of one of the build's add-ons that Kodi runs: the higher version, and the viewer's when they are equal.

    An add-on lying in the app itself says nothing yet. The Kodi 22 app carries the whole build; our Android app of
    Kodi 21 carries the Wizard of the day it was made, and the one in the apps made before October 2026 knows of no
    accounts: every shortcut with a condition was taken away there, because it was asked (27-28 Dec 2026)."""
    home, app = ('special://%s/addons/%s/' % (place, ident) for place in ('home', 'xbmc'))
    return app if _version(xbmcvfs.translatePath(app)) > _version(xbmcvfs.translatePath(home)) else home


def _vis_mgr():
    """Lazy, cross-addon import of the wizard's Dynamic Visibility Manager."""
    global _VIS_MGR
    if _VIS_MGR is None:
        try:
            import sys
            p = xbmcvfs.translatePath(
                _folder('plugin.program.kodipovilwizard') + 'resources/libs/patches/')
            if p not in sys.path:
                sys.path.append(p)
            import pov_visibility_mgr
            _VIS_MGR = pov_visibility_mgr
        except Exception as e:
            _log('visibility manager unavailable: {0}'.format(e), error=True)
            _VIS_MGR = False
    return _VIS_MGR or None


def _conditions(tile_def):
    cond = tile_def.get('condition') or ()
    return tuple(cond) if isinstance(cond, (list, tuple)) else (cond,)


def _check_condition(tile_def):
    """A tile with a "condition" ("trakt" | "tmdb" | "mdblist" | "umbrella", or a
    list of them) is emitted only when every named service is active. None: nobody
    can say right now (the Wizard or the add-on with the account is just being
    exchanged), so the tile stays or stays away, as it was."""
    names = _conditions(tile_def)
    if not names:
        return True
    mgr = _vis_mgr()
    if mgr is None:
        return None
    states = [getattr(mgr, 'connection', mgr.is_service_active)(n) for n in names]
    return None if None in states and False not in states else all(states)


def _resolve_skin(config, skin_id):
    """Return the resolved skin entry {'order': [...], 'overrides': {...}} for
    skin_id, following any 'inherit' chain. Falls back to DEFAULT_SKIN_KEY when
    the skin is unknown (so a brand-new/other skin still gets the full set)."""
    skins = config.get('skins', {}) or {}
    entry = skins.get(skin_id)
    if entry is None:
        entry = skins.get(DEFAULT_SKIN_KEY, {})
    seen = set()
    # Walk inherit links, letting the child's own keys win over the parent's.
    while isinstance(entry, dict) and entry.get('inherit') and entry['inherit'] not in seen:
        parent_key = entry['inherit']
        seen.add(parent_key)
        parent = skins.get(parent_key)
        if not isinstance(parent, dict):
            break
        merged = dict(parent)
        for k, v in entry.items():
            if k != 'inherit':
                merged[k] = v
        entry = merged
    return entry or {}


# ---------------------------------------------------------------------------
# XML building
# ---------------------------------------------------------------------------
def _xml_escape_text(value):
    # Element body: escape &, <, > (a literal " is legal in element text).
    return (value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def _xml_escape_attr(value):
    # Double-quoted attribute: escape &, <, >, ".
    return (value.replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def _thumb_for(config, icon):
    if not icon:
        return ''
    if icon.startswith('special://') or icon.startswith('http://') or icon.startswith('https://'):
        return icon
    return config.get('icon_base', '') + icon


def _tile_xml(config, key, overrides):
    base = (config.get('tiles', {}) or {}).get(key)
    if not base:
        _log('unknown tile key "{0}" -- skipped'.format(key))
        return None

    name = base.get('name', '')
    icon = base.get('icon', '')
    action = base.get('action', '')
    ov = (overrides or {}).get(key)
    if ov:
        name = ov.get('name', name)
        icon = ov.get('icon', icon)
        action = ov.get('action', action)
    thumb = _thumb_for(config, icon)
    return '    <favourite name="{0}" thumb="{1}">{2}</favourite>'.format(
        _xml_escape_attr(name), _xml_escape_attr(thumb), _xml_escape_text(action))


# ---------------------------------------------------------------------------
# Existing-file merge (preserve user choices)
# ---------------------------------------------------------------------------
def _read_existing():
    if xbmcvfs is None:
        return None
    try:
        if not xbmcvfs.exists(FAVOURITES_PATH):
            return None
        fh = xbmcvfs.File(FAVOURITES_PATH)
        try:
            data = fh.read()
        finally:
            fh.close()
        return data or ''
    except Exception as e:
        _log('could not read existing favourites: {0}'.format(e))
        return ''


def _state_file():
    if xbmcvfs is None:
        return None
    try:
        return xbmcvfs.translatePath(STATE_PATH)
    except Exception:
        return None


def _read_state():
    path = _state_file()
    if path and os.path.isfile(path):
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                state = json.load(fh)
            if state.get('version') == 1 and isinstance(state.get('baseline'), str):
                return state
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            _log('could not read favourites state: {0}'.format(exc), error=True)
    return {}


def _load_state():
    state = _read_state()
    return state.get('baseline'), set(state.get('deleted', []))


def _new_state(baseline, deleted, identities=None, seen=None, known=None):
    """`seen`: which of the baseline's tiles Kodi has held since they came. `known`: how each of them looked in the versions before."""
    state = {'version': 1, 'layout_version': 4, 'baseline': baseline,
             'deleted': sorted(deleted), 'identities': identities or {}}
    return state if seen is None else dict(state, layout_version=LAYOUT, seen=sorted(seen), known=known or {})


def _save_state(state):
    path = _state_file()
    if not path:
        return False
    tmp = None
    try:
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.favourites-', dir=folder)
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except (OSError, ValueError) as exc:
        _log('could not save favourites state: {0}'.format(exc), error=True)
        return False
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def seed_previous_defaults(xml):
    """One-time migration hook for the old build's per-skin favourites seed.

    The old build installed its canonical XML under media/builds_favourites_xml.
    Supplying that exact baseline lets the first modular refresh distinguish
    old build defaults from a user's edits. Never replace an existing state.
    """
    path = _state_file()
    if not path or os.path.exists(path):
        return False
    try:
        _parse_favourites(xml, 'legacy default')
    except ValueError as exc:
        _log('legacy baseline rejected: {0}'.format(exc), error=True)
        return False
    return _save_state(_new_state(xml, set()))


def _parse_favourites(xml, label, strict=True):
    """(root, {name: first item}). Files this module generates are strict.
    The installed file is the user's: Kodi lets two favourites share a name
    (two episodes called "Pilot" from different shows), and refusing that
    left every later refresh undone -- a newly connected TorBox never got its
    tile (field log, Oct 2026). With strict=False such an entry is kept in
    place and only the first of each name is matched by name; a copy that
    equals an old build default still follows the build like the first."""
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, TypeError) as exc:
        raise ValueError('{0} favourites.xml is malformed'.format(label)) from exc
    if root.tag != 'favourites':
        raise ValueError('{0} favourites.xml has an unexpected root'.format(label))
    by_name = {}
    for item in root:
        name = item.get('name')
        if (item.tag != 'favourite' or not name or not (item.text or '').strip()
                or len(item) or name in by_name):
            if strict:
                raise ValueError('{0} favourites.xml is ambiguous'.format(label))
            continue
        by_name[name] = item
    return root, by_name


def _same_favourite(left, right):
    return (left.attrib == right.attrib
            and (left.text or '').strip() == (right.text or '').strip())


def _print(item):
    """One short word for how a tile looks and where it leads."""
    return '%08x' % zlib.crc32(repr((sorted(item.attrib.items()), (item.text or '').strip())).encode('utf-8'))


def _ask_kodi(method, params=None):
    return json.loads(xbmc.executeJSONRPC(json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})))['result']


def _held():
    """[(name, address)] of the shortcuts Kodi holds right now; None when that cannot be said.

    Kodi reads favourites.xml only when it loads a profile. From then on it has a list of its own, and whenever the viewer
    adds, moves or removes a shortcut it writes that whole list over the file. A tile that has come into the file meanwhile
    is gone then, and was taken for one that the viewer had removed: it never came back."""
    if xbmc is None or not FAVOURITES_PATH.startswith('special://profile/'):    # (another profile's file: profile_home.py)
        return None
    try:
        rows = _ask_kodi('Favourites.GetFavourites', {'properties': ['windowparameter']}).get('favourites') or []
        return [(row.get('title'), row.get('windowparameter')) for row in rows]
    except Exception as exc:
        _log('Kodi does not say which favourites it holds: {0}'.format(exc))
        return None


def _tell_kodi(items, held, told):
    """Kodi holds these tiles too from now on: they are there without another start, and its next writing keeps them.
    They stand at the end of its list then, as they come into told."""
    for item in items:
        said = re.fullmatch(r'ActivateWindow\((\d+),"([^"]+)",return\)', (item.text or '').strip())
        # (AddFavourite takes a shortcut away where Kodi has one with this address already)
        if said and not any(address == said.group(2) for _, address in held):
            _ask_kodi('Favourites.AddFavourite', {
                'title': item.get('name'), 'type': 'window', 'window': said.group(1),
                'windowparameter': said.group(2), 'thumbnail': item.get('thumb') or ''})
            told.append((item.get('name'), said.group(2)))


def _mdbl_personal(item):
    return 'action=mdblist_my_' in (item.text or '')


def _repair_mdbl_personal(item, desired_by_name):
    """Upgrade known build shortcuts even when the old baseline was lost.

    Earlier installs retained watchlist-only actions as user edits after a
    baseline refresh. The old URL also has a separate Kodi directory cache.
    Use the same full-library URL as the skin menus. Match only the two build
    labels and unfiltered default parameters; custom watchlists stay intact.
    Keep the user's position and thumbnail, and never create a deleted tile.
    """
    name = item.get('name')
    if name not in ('[B]הסרטים שלי (MDBList)[/B]', '[B]הסדרות שלי (MDBList)[/B]'):
        return
    desired = desired_by_name.get(name)
    if desired is None:
        return
    match = re.fullmatch(r'ActivateWindow\(10025,"([^"]+)",return\)',
                         (item.text or '').strip())
    if not match:
        return
    url = urlsplit(match.group(1))
    if (url.scheme != 'plugin' or url.netloc != 'plugin.video.pov'
            or url.path != '/' or url.fragment):
        return
    pairs = parse_qsl(url.query, keep_blank_values=True)
    params = dict(pairs)
    if len(params) != len(pairs) or set(params) - {'action', 'mode', 'name', 'iconImage'}:
        return
    shows = name == '[B]הסדרות שלי (MDBList)[/B]'
    action = 'mdblist_my_tvshows' if shows else 'mdblist_my_movies'
    mode = 'build_tvshow_list' if shows else 'build_movie_list'
    icon = 'special://home/addons/plugin.video.pov/resources/skins/Default/media/mdblist.png'
    if (params.get('action') not in ('mdblist_watchlist', action)
            or params.get('mode') != mode
            or params.get('name') not in ('MDBList', 'MDBList Watchlist')
            or ('iconImage' in params
                and params['iconImage'].replace('special://xbmc/', 'special://home/', 1) != icon)):
        return
    item.text = desired.text


# Kodi's folder of pictures, and in it where those of the build's first days lay. That one does not come along into the Kodi 22 app
# (ten shortcuts without a picture on the owner's phone, 29 Dec 2026). Ours has nearly all of them, under the same names.
PICTURES = 'special://home/media/'
_OTHERWISE = {'genre_tv.png': 'genre_reality.png', 'genre_tvmovie.png': 'genre_reality.png', 'Logo_POV.png': 'Logo_POV_IL.png',
              'twilight_icon.png': 'Logo_POV_IL.png', 'twilight_connect_services.jpg': 'Connect_Services.png',
              'fast_update.png': 'fast_update_pov_il.png', 'wizard.png': 'wizard_pov_il.png'}


def _repair_picture(item, base):
    """A shortcut whose picture is not there any more shows the build's own of that name."""
    thumb = item.get('thumb') or ''
    if xbmcvfs is None or not base.startswith(PICTURES) or not thumb.startswith(PICTURES) or thumb.startswith(base):
        return
    name = thumb.rsplit('/', 1)[-1]
    ours = base + _OTHERWISE.get(name, name)
    if name and not os.path.isfile(xbmcvfs.translatePath(thumb)) and os.path.isfile(xbmcvfs.translatePath(ours)):
        item.set('thumb', ours)


def _insert_in_place(root, item, desired_root):
    """A tile that came with an account or an add-on goes to its own place, without sorting any existing user tiles."""
    order, places = list(desired_root), {}
    for index, existing in enumerate(root):
        places.setdefault(existing.get('name'), index)
    own = order.index(item)
    # After the nearest one of those before it; without any, before the nearest of those after it.
    for step, neighbours in ((1, reversed(order[:own])), (0, order[own + 1:])):
        for neighbour in neighbours:
            if neighbour.get('name') in places:
                root.insert(places[neighbour.get('name')] + step, ET.fromstring(ET.tostring(item)))
                return
    root.append(ET.fromstring(ET.tostring(item)))


def _action_identity(action):
    # Presentation parameters can change with translations and thumbnail fixes.
    # Keep filters, IDs and routing parameters: custom destinations stay custom.
    return re.sub(r'plugin://[^"\s)]+', lambda match: _url_identity(match.group()),
                  (action or '').strip())


def _url_identity(url):
    parsed = urlsplit(url)
    pairs = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key not in ('name', 'iconImage')]
    return repr((parsed.scheme, parsed.netloc, parsed.path, sorted(pairs), parsed.fragment))


def _tile_identities(config, xmls, recorded=None):
    """Match known build tiles across label changes without changing Kodi XML."""
    names, actions = {}, {}
    for key, tile in config.get('tiles', {}).items():
        variants = [tile]
        for skin in config.get('skins', {}).values():
            override = skin.get('overrides', {}).get(key)
            if override:
                variants.append(dict(tile, **override))
        for variant in variants:
            identity = 'povil.tile:' + key
            names[variant.get('name')] = identity
            fingerprint = _action_identity(variant.get('action'))
            actions.setdefault(fingerprint, set()).add(identity)
    names['[B]סדרות חדשים[/B]'] = 'povil.tile:shows_new'
    names.update({name: key for name, key in (recorded if isinstance(recorded, dict) else {}).items()
                  if isinstance(name, str) and isinstance(key, str)
                  and key.startswith('povil.tile:')})
    for xml in xmls:
        if xml is None:
            continue
        _, rows = _parse_favourites(xml, 'identity', strict=False)
        for name, item in rows.items():
            candidates = actions.get(_action_identity(item.text), set())
            if name not in names and len(candidates) == 1:
                names[name] = next(iter(candidates))
    return names


def _tiles_of(config, service=None):
    """The tiles that come and go: with this service, or with any."""
    return {'povil.tile:' + key for key, tile in (config.get('tiles', {}) or {}).items()
            if (service in _conditions(tile) if service else _conditions(tile))}


def _lost(config, installed):
    """The tiles of an account's lists that Kodi may have written over, from the time when nobody knew what Kodi holds.

    Its films and its series came into the file together, and went together. Whoever removed one of the two on purpose
    still has the other: that one stays removed. The rest comes back, once."""
    return {tile for service in ACCOUNTS for tile in _tiles_of(config, service)
            if not _tiles_of(config, service) & installed}


def _merge_favourites(existing, previous, desired, deleted, repair_tail=False, identities=None,
                      seen=None, known=None, come_and_go=(), pictures=''):
    """Three-way merge: preserve user order, edits, additions and deletions.

    `previous` is the last generated *default*, even if the installed file
    was edited later. A service-gated default that disappears is removed only
    when it is still untouched. Explicit user deletions survive reconnection.
    `seen`: a tile that Kodi has not held yet was not removed by the viewer
    either. `known`: Kodi may write a tile as it was a version ago.
    """
    desired_root, desired_by_name = _parse_favourites(desired, 'new default')
    if existing is None:
        return desired, set()
    user_root, user_by_name = _parse_favourites(existing, 'installed', strict=False)
    if previous is None:
        old_by_name = {}
    else:
        _, old_by_name = _parse_favourites(previous, 'previous default')
    deleted = set(deleted)
    identities = identities or {}
    current_ids = {identities.get(name, name) for name in user_by_name}
    desired_by_id = {identities.get(name, name): item for name, item in desired_by_name.items()}
    # Convert old label tombstones before an update renames the same build tile.
    deleted.update(identities[name] for name in tuple(deleted) if name in identities)
    for name in old_by_name:
        identity = identities.get(name, name)
        if identity not in current_ids and (seen is None or identity in seen):
            deleted.add(name)
            deleted.add(identity)
    # An explicit re-add (including a renamed tile) reverses its own deletion.
    deleted = {name for name in deleted if identities.get(name, name) not in current_ids}
    for item in list(user_root):
        name = item.get('name')
        old = old_by_name.get(name)
        if ((old is None or not _same_favourite(item, old))
                and _print(item) not in (known or {}).get(identities.get(name, name), ())):
            continue
        replacement = desired_by_id.get(identities.get(name, name))
        index = list(user_root).index(item)
        user_root.remove(item)
        if replacement is not None:
            user_root.insert(index, ET.fromstring(ET.tostring(replacement)))
    for item in user_root:
        _repair_mdbl_personal(item, desired_by_name)
        _repair_picture(item, pictures)
    if repair_tail:
        # The previous generator appended newly connected MDBList tiles.
        # Repair only that untouched trailing block, once; leave edited tiles,
        # deliberate non-tail positions and other favourites where they are.
        trailing = []
        for item in reversed(list(user_root)):
            name = item.get('name')
            old = old_by_name.get(name)
            if (not _mdbl_personal(item) or old is None
                    or not _same_favourite(item, old)):
                break
            trailing.append(item)
        for item in trailing:
            user_root.remove(item)
    current_names = {item.get('name') for item in user_root}
    current_ids = {identities.get(name, name) for name in current_names}
    for item in desired_root:
        name = item.get('name')
        identity = identities.get(name, name)
        if identity not in current_ids and name not in deleted and identity not in deleted:
            if (_mdbl_personal(item) or identity in come_and_go) and previous is not None:
                _insert_in_place(user_root, item, desired_root)
            else:
                user_root.append(ET.fromstring(ET.tostring(item)))
            current_names.add(name)
            current_ids.add(identity)
    return ET.tostring(user_root, encoding='unicode'), deleted


def _write_favourites(text, still=None):
    """True when it is written, False when that failed. None: not still() any more, right before it (the disk can take its time)."""
    if xbmcvfs is None:
        _log('xbmcvfs unavailable -- not writing favourites', error=True)
        return False
    tmp = None
    try:
        path = xbmcvfs.translatePath(FAVOURITES_PATH)
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.favourites-', dir=folder)
        # (Kodi gives the file back as it is: with Windows' line ends it never equalled the text, and was written again every time)
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if still is not None and not still():
            return None
        os.replace(tmp, path)
        return True
    except Exception as e:
        _log('write failed: {0}'.format(e), error=True)
        return False
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
@contextmanager
def _refresh_lock():
    """Serialize the XML and baseline pair across Kodi script interpreters."""
    path = _state_file()
    if not path:
        raise OSError('Favourites state path unavailable')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    window = None
    token = uuid.uuid4().hex
    with closing(sqlite3.connect(path + '.lock.db', timeout=3)) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            if xbmcgui is not None:
                window = xbmcgui.Window(10000)
                window.setProperty('POVIL.FavouritesRefresh', token)
            yield
        finally:
            if window is not None and window.getProperty('POVIL.FavouritesRefresh') == token:
                window.clearProperty('POVIL.FavouritesRefresh')
            conn.rollback()


def generate_favourites_xml(skin_id, merge=True, write=True, config_path=None):
    if not write:
        return _generate_favourites_xml(skin_id, merge, write, config_path)
    try:
        with _refresh_lock():
            return _generate_favourites_xml(skin_id, merge, write, config_path)
    except (OSError, sqlite3.Error) as exc:
        _log('favourites refresh deferred: ' + type(exc).__name__, error=True)
        return None


def _generate_favourites_xml(skin_id, merge=True, write=True, config_path=None, again=3, held_then=frozenset()):
    """Build favourites.xml for skin_id from favourites_config.json.

    merge=True preserves user order, edits, additions and deletions by
    comparing against the last generated defaults. New defaults are appended.
    write=True writes the result to special://profile/favourites.xml.
    Returns the XML string on success, or None when the installed file was
    invalid or the requested write failed. A rejected write leaves it intact.
    """
    config = _load_config(config_path)
    skin_cfg = _resolve_skin(config, skin_id)
    order = skin_cfg.get('order')
    if not order:
        order = (config.get('skins', {}).get(DEFAULT_SKIN_KEY, {}) or {}).get('order', [])
    overrides = skin_cfg.get('overrides', {})

    state = _read_state() if merge else {}
    previous = state.get('baseline')
    held = _held() if merge and write else None
    existing = _read_existing() if merge else None
    try:
        identities = _tile_identities(config, (previous, existing), state.get('identities')) if merge else {}

        def tiles_in(xml, label):
            return {identities.get(name, name): item for name, item in _parse_favourites(xml, label, strict=False)[1].items()}

        before = tiles_in(previous, 'previous default') if previous is not None else {}
        lines = []
        for key in order:
            wanted = _check_condition((config.get('tiles', {}) or {}).get(key) or {})
            if wanted or (wanted is None and 'povil.tile:' + key in before):
                tile = _tile_xml(config, key, overrides)
                if tile:
                    lines.append(tile)
        xml = desired = '<favourites>\n' + '\n'.join(lines) + '\n</favourites>\n'
        if not merge:
            if write and not _write_favourites(xml):
                return None
            return xml

        deleted, seen, known = set(state.get('deleted', [])), set(state.get('seen', ())), dict(state.get('known') or {})
        layout_version = int(state.get('layout_version', 1))
        if layout_version < LAYOUT:
            lost = _lost(config, set(tiles_in(existing, 'installed')) if existing is not None else set())
            deleted = {name for name in deleted if identities.get(name, name) not in lost}
            seen = set(before) - lost
        holds = {identities.get(name, name) for name, _ in held or ()}
        seen |= holds | held_then
        come_and_go = _tiles_of(config)
        xml, deleted = _merge_favourites(
            existing, previous, desired, deleted, repair_tail=layout_version < 2,
            identities=identities, seen=seen, known=known, come_and_go=come_and_go, pictures=config.get('icon_base') or '')
        after, defaults = tiles_in(xml, 'merged'), tiles_in(desired, 'new default')
    except ValueError as exc:
        _log('leaving existing favourites untouched: {0}'.format(exc), error=True)
        return None
    if not write:
        return xml

    if existing != xml:
        done = _write_favourites(xml, lambda: not again or _read_existing() == existing)
        if done is None:            # the viewer has changed something just now: once more, with it
            return _generate_favourites_xml(skin_id, merge, write, config_path, again - 1, held_then | holds)
        if not done:
            _log('failed to write favourites for skin "{0}"'.format(skin_id), error=True)
            return None
    strangers = come_and_go & set(after) - holds
    if held is not None and strangers and skin_id == xbmc.getSkinDir():
        told = []
        try:
            _tell_kodi([after[tile] for tile in after if tile in strangers], held, told)
        except Exception as exc:
            _log('Kodi did not take a new favourite: {0}'.format(exc))
        # Kodi has written its own list, with the new ones at the end: ours goes over it, unless the viewer has added, moved
        # or removed something in this very moment. That stands in Kodi's list alone.
        if told and _write_favourites(xml, lambda: _held() == held + told) is False:
            return None
        seen |= {identities.get(name, name) for name, _ in _held() or held}
    seen = set(defaults) if xbmc is None else seen & set(defaults)
    for tiles in (before, defaults):
        for tile, item in tiles.items():
            known[tile] = ([look for look in known.get(tile, ()) if look != _print(item)] + [_print(item)])[-6:]
    state_now = _new_state(desired, deleted, identities, seen, known)
    if state_now != state and not _save_state(state_now):
        if existing == xml:
            return None
        _log('favourites written but baseline state was not saved', error=True)
    if existing != xml:
        _log('wrote {0} favourite(s) for skin "{1}"'.format(len(lines), skin_id))
    return xml
