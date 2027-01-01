"""Open POV lists from the finished list saved last time ("saved lists").

Every POV list -- home rows, tiles, categories, "Continue watching" -- is built
from scratch on each visit: per-title metadata from SQLite in ~20 threads,
then ~60 ListItem/InfoTag calls per title. On an Android box that is 0.6-3 s
per list, and 10 s for "Continue watching" right after Kodi starts while a
dozen add-on services start beside it (field logs, Oct 2026).

A list built normally is RECORDED: every ListItem/InfoTag call POV makes and
every xbmcplugin call for the handle, in order, as plain data (marshal). The next visit
REPLAYS that record -- the same calls on fresh ListItems -- without importing
POV's menus, without metadata, threads or network.

When a saved list may be used:
* never after a change -- POV's settings or watch-state databases
  (watched/progress/Trakt/MDBList, dropped shows) differ from when it was
  saved: watching an episode, marking something watched, a setting or a sync
  makes every saved list rebuild at once (personal lists also follow POV's
  list cache); a POV or Wizard update starts over as well. A film or an
  episode the viewer marks from a list is the one exception that is not
  waited for: the copy is shown at once with the mark applied, and rebuilt
  behind it (see "a mark shown at once");
* while fresh (general lists such as popular/new 3 hours, personal lists 30
  minutes) it is simply shown;
* while merely old (up to a week -- e.g. the first list after Kodi starts
  in the morning) or saved on an earlier day (next/in-progress episodes
  depend on the date) it is shown at once AND rebuilt right after, in the
  same call; when the rebuilt list differs, the open list or the home rows
  refresh themselves (POV's own widget refresh), already from the new copy;
* older than that, the list is built as before.
Search/discover routes and child profiles are never saved. Anything the
recorder cannot reproduce exactly (an unknown argument type, a ListItem it did
not create) leaves the list unsaved: it simply keeps working as before.

Start-up cost matters more than the replay: every home row is a new Python
interpreter, and while Kodi starts a dozen add-on services, importing json
took 0.3-1.2 s, hashlib and sqlite3 0.1-0.3 s each (QA log, Oct 2026). The
path that serves a saved list therefore imports none of them: the record is
read with marshal (built in), and "nothing changed" is first proven by the
files' sizes and times. Only when a file was written since does it fall back
to the content checks below (and records the new times once they match).
"""
import marshal
import os
import zlib
import sys
import time

FORMAT = 5
SUFFIX = '.snap'
# A file written this recently may be written again within the same tick of
# its modification time, so its time proves nothing yet.
FRESH_STAT_S = 2.0
# POV's own menus (genres, years, networks, "My content", the main menus,
# shortcut folders): what skins open as categories. Built from POV's menu
# database, its settings and the account manager's (the Wizard hides rows of
# services that are not connected); the years list follows the date.
NAVIGATOR_MODES = frozenset((
    'navigator.main', 'navigator.genres', 'navigator.years', 'navigator.networks',
    'navigator.anime_genres', 'navigator.anime_years', 'navigator.my_content',
    'navigator.because_you_watched', 'navigator.favorites',
    'navigator.shortcut_folders', 'navigator.build_shortcut_folder_list'))
# A show's seasons and a season's episodes: rebuilt from scratch on every
# visit -- 3-4.5 s on a Shield when the player returns to them (field log and
# video, Oct 2026). They follow the show's rows in POV's metadata cache and the
# watch state (a watched episode or a resume point: shown, then refreshed).
SHOW_MODES = frozenset(('build_season_list', 'build_episode_list'))
META_DB = 'metacache.db'
ROUTES = frozenset(('build_movie_list', 'build_tvshow_list',
                    'build_next_episode', 'build_in_progress_episode')) | NAVIGATOR_MODES | SHOW_MODES
NAVIGATOR_DB = 'navigator.db'
ACCTMGR_SETTINGS = os.path.join(os.pardir, 'script.module.acctmgr', 'settings.xml')
GENERAL_TTL_S = 3 * 3600
PERSONAL_TTL_S = 30 * 60
# Shown at once up to a week old (rebuilt right after when old): people come
# back to Kodi after half a day or a day, and that first screen matters most.
MAX_AGE_S = 7 * 24 * 3600
MAX_FILES = 400
# How long a dependency read waits for a locked database (shorter on exit).
DB_TIMEOUT = 2.0
# Lists built ahead of a first visit stop here, leaving room for visited ones.
PREBUILD_MAX_FILES = 300
# What a list depends on, by CONTENT: Kodi and POV's syncs rewrite these files
# at every start without changing them, so file times would discard every
# saved list. Watch state = row count, last row and last watch per table.
WATCH_DBS = ('watched.db', 'traktcache.db', 'mdblcache.db')
WATCH_TABLES = ('watched_status', 'progress', 'dropped', 'favorites')
# (povil_favorites_order: the viewer's order for POV's own favourites, pov_favorites_order.py)
# (povil_trailer_pick_v2: written once the series POV had cached were let go for the new choice of trailers,
# pov_trailer_pick.purge_once -- the saved lists then build again behind their first showing)
# (povil_rating_v1: written once POV's lists give their items the average of the sites' ratings, pov_rating.lists_once
# -- the lists saved before were built by the POV of before)
# (povil_hebrew_later_v1: written once the titles POV had kept without Hebrew were let go, pov_hebrew_later.purge_once)
HASHED_FILES = ('settings.xml', 'povil_dropped_trakt.json', 'povil_dropped_mdblist.json', 'povil_favorites_order',
                'povil_trailer_pick_v2', 'povil_rating_v1', 'povil_hebrew_later_v1')
# The build's own Top 10 (the Wizard's community_top.py): TMDb ids the Wizard keeps in its community_top.json and
# pov_my_lists hands to POV for these actions -- a saved copy of one follows that file (its kind's ids), not POV's
# caches. Wizard 0.5.71: the copy of the day before was shown while the file had a new list (the owner's phone, 7 Dec
# 2026: 8 films and 5 series on the home, 10 and 10 in the file).
COMMUNITY_FILE = os.path.join(os.pardir, 'plugin.program.kodipovilwizard', 'community_top.json')
COMMUNITY_ACTIONS = {'povil_community_movies': 'movie', 'povil_community_tvshows': 'tv'}
COMMUNITY = 'community'
# Sizes and times of every file above (and POV's list cache): unchanged files
# mean unchanged dependencies, without opening a database.
STAT_FILES = HASHED_FILES + (ACCTMGR_SETTINGS, COMMUNITY_FILE, 'povil_next_front') + tuple(
    name + suffix for name in WATCH_DBS + ('maincache.db', NAVIGATOR_DB, META_DB)
    for suffix in ('', '-wal'))
# profile_age_guard's files (a test keeps these equal to its constants).
GUARD_POLICY_FILE = 'povil_profiles.json'
GUARD_CHILD_MARKER = 'povil.child-profile'
# Emergency switch: this file in the Wizard's profile folder turns saved lists off.
KILL_SWITCH = 'special://profile/addon_data/plugin.program.kodipovilwizard/povil_snapshots_off'
# Account lists (Trakt/MDBList/TMDb lists) also follow POV's list caches;
# "Continue watching" / in-progress read watch state only.
ACCOUNT_CACHES = (('maincache.db', 'maincache'), ('traktcache.db', 'trakt_data'),
                  ('mdblcache.db', 'mdbl_data'))
# TMDb account lists are cached as tmdblist_<list>_<type>, not under the action.
TMDB_ACCOUNT_CACHE = 'tmdblist'
PERSONAL_PREFIXES = ('tmdb_my', 'trakt_', 'mdblist_', 'in_progress', 'next_episode',
                     'tmdb_watchlist', 'tmdb_favorites', 'tmdb_recommendations',
                     'favorites_', 'watched_')
EPISODE_ROUTES = ('build_next_episode', 'build_in_progress_episode')
# Trakt's public charts (POV's trakt_main: trending, most watched, ...) are
# the same for everyone; only the account's own Trakt lists follow its syncs.
TRAKT_PUBLIC_PREFIXES = ('trakt_movies_', 'trakt_tv_', 'trakt_moviesanime_', 'trakt_tvanime_')
# POV's own saved movies / shows (action favorites_movies, favorites_tvshows)
# and the dependency that carries their rows.
OWN_FAVOURITES_PREFIX = 'favorites_'
OWN_FAVOURITES = 'favorites'
NEXT_FAVOURITES = 'next_favorites'
NEXT_FRONT = 'povil_next_front'     # pov_next_known.FRONT (a test keeps them equal): whose next episode came out lately
RETRY = '&povil_retry='             # Onyx asks a row that came back empty once more, under another address: for POV it is the same list
LISTS_TOKEN = '$INFO[Window(home).Property(povil.lists.t)]'
# (Onyx 1.0.26: a row that changes after a film -- continue watching, the next episode -- carries the time the last
# film or episode ended, gen_home.py PLAY_TOKEN; empty at start, like the lists' token)
PLAY_TOKEN = '$INFO[Window(home).Property(povil.play.t)]'
# (Onyx 5.0.9: every address of POV's carries the time the rows were asked again last; rows_again.TOKEN, a test keeps them equal)
ROWS_TOKEN = '$INFO[Window(home).Property(povil.rows.t)]'
AHEAD = 'povil_ahead'               # pov_watch_sync's keeper asks for a row before somebody opens it (in_advance)
_LISTITEM_RECORDED = ('set', 'add', 'select')
RATING_SOURCE = 'povil_avg_src'     # pov_rating.SOURCE (a test keeps them equal): what an item's average is worked out from
RATING_AVERAGE = 'povil_avg'        # pov_rating.PROPERTY: the average itself


class Unsupported(Exception):
    pass


def _plain(value):
    """Plain-data copy of a call argument, or Unsupported."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, tuple):
        # Kodi wants real tuples in places (context-menu entries).
        return {'__tuple__': [_plain(v) for v in value]}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise Unsupported('dict key %r' % type(k).__name__)
            out[k] = _plain(v)
        return out
    getter = getattr(value, 'getName', None)
    if callable(getter) and hasattr(value, 'getRole'):        # xbmc.Actor
        return {'__actor__': [value.getName(), value.getRole(), value.getOrder(),
                              value.getThumbnail()]}
    raise Unsupported(type(value).__name__)


def _live(value, xbmc):
    if isinstance(value, list):
        return [_live(v, xbmc) for v in value]
    if isinstance(value, dict):
        if set(value) == {'__tuple__'}:
            return tuple(_live(v, xbmc) for v in value['__tuple__'])
        if set(value) == {'__actor__'}:
            name, role, order, thumb = value['__actor__']
            return xbmc.Actor(name, role, order, thumb)
        return {k: _live(v, xbmc) for k, v in value.items()}
    return value


class _RecTag(object):
    """InfoTagVideo stand-in: records setters, forwards everything."""

    def __init__(self, real, ops, state):
        self._real, self._ops, self._state = real, ops, state

    def __getattr__(self, name):
        attr = getattr(self._real, name)
        if not callable(attr) or not name.startswith(('set', 'add')):
            return attr

        def call(*args, **kwargs):
            try:
                self._ops.append(['t', name, _plain(list(args)), _plain(kwargs)])
            except Unsupported as exc:
                self._state['unsupported'] = 'tag.%s(%s)' % (name, exc)
            return attr(*args, **kwargs)
        return call


class _RecItem(object):
    """ListItem stand-in: records state-changing calls, forwards everything."""

    def __init__(self, real, state):
        self._real, self._state, self._ops = real, state, []

    def getVideoInfoTag(self, *args, **kwargs):
        try:
            self._ops.append(['L', 'getVideoInfoTag', _plain(list(args)), _plain(kwargs)])
        except Unsupported as exc:
            self._state['unsupported'] = 'getVideoInfoTag(%s)' % exc
        return _RecTag(self._real.getVideoInfoTag(*args, **kwargs), self._ops, self._state)

    def __getattr__(self, name):
        attr = getattr(self._real, name)
        if not callable(attr) or not name.startswith(_LISTITEM_RECORDED):
            return attr

        def call(*args, **kwargs):
            try:
                self._ops.append(['L', name, _plain(list(args)), _plain(kwargs)])
            except Unsupported as exc:
                self._state['unsupported'] = '%s(%s)' % (name, exc)
            return attr(*args, **kwargs)
        return call


def _build(item_ops, xbmc, xbmcgui):
    if item_ops and item_ops[0][0] == 'N':      # recorded constructor call
        kwargs = _live(item_ops[0][3], xbmc)
        # offscreen: the item is only handed to the directory; without it every
        # setter waits for Kodi's GUI lock (0.4-0.8 s for a 662-entry row on a
        # phone at start-up, field log).
        kwargs.setdefault('offscreen', True)
        li = xbmcgui.ListItem(*_live(item_ops[0][2], xbmc), **kwargs)
        item_ops = item_ops[1:]
    else:
        li = xbmcgui.ListItem(offscreen=True)
    tag = None
    rated = None
    for kind, name, args, kwargs in item_ops:
        args, kwargs = _live(args, xbmc), _live(kwargs, xbmc)
        if kind == 'L' and name == 'getVideoInfoTag':
            tag = li.getVideoInfoTag(*args, **kwargs)
        elif kind == 'L':
            getattr(li, name)(*args, **kwargs)
            if name == 'setProperty' and len(args) == 2 and args[0] == RATING_SOURCE:
                rated = args[1]
        elif tag is not None:
            getattr(tag, name)(*args, **kwargs)
    if rated:
        # The number on the picture's corner is the average of the sites' ratings (pov_rating.py), and the
        # Wizard learns more of them while a saved list waits: worked out again from what is known now.
        try:
            import pov_rating
            li.setProperty(pov_rating.PROPERTY, pov_rating.replayed(rated))
        except Exception:
            pass
    return li


# ---------------------------------------------------------------- freshness --

def _profile_dir(xbmcvfs):
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/')


def _personal_action(action):
    return action.startswith(PERSONAL_PREFIXES) and not action.startswith(TRAKT_PUBLIC_PREFIXES)


def _personal(params):
    mode = params.get('mode', '')
    action = params.get('action', '') or ''
    return mode in EPISODE_ROUTES or _personal_action(action)


def _account_list(params):
    action = params.get('action', '') or ''
    return params.get('mode') in ('build_movie_list', 'build_tvshow_list') and _personal_action(action)


def eligible(params):
    if params.get('mode') not in ROUTES:
        return False
    if params.get('mode') in SHOW_MODES and not (params.get('tmdb_id') or '').isdigit():
        return False
    action = (params.get('action') or '')
    if action == 'tmdb_media_discover' and params.get('povil_hub') == '1':
        # The rows of a streaming service's page in Onyx's home (gen_home.py "service hubs"): a fixed
        # set of discover lists the skin asks for, not a search the viewer typed -- kept like any list
        return True
    return not any(word in action for word in ('search', 'discover'))


def _db_module():
    """The C sqlite module alone: sqlite3/dbapi2 also imports datetime and
    friends, 0.1-0.3 s in a fresh interpreter while Kodi starts."""
    try:
        import _sqlite3 as db
        db.connect
        return db
    except (ImportError, AttributeError):
        import sqlite3 as db
        return db


def _crc(data):
    import binascii
    return '%08x' % binascii.crc32(data)


def _json_items(raw):
    """The "items" of a dropped-shows file, which its writer stores compactly
    as {...,"items":[...],"complete":...}; json only if that ever changes."""
    text = raw.decode('utf-8')
    start = text.find('"items":')
    end = text.find(',"complete"', start) if start >= 0 else -1
    if end > start >= 0:
        return text[start + 8:end].encode('utf-8')
    import json
    return json.dumps(json.loads(text).get('items')).encode('utf-8')


# What POV's services renew by themselves, every few hours or days: each time all saved lists were thrown away.
RENEWED = (b'.token', b'.refresh', b'trakt.expires', b'mdblist.expires', b'database.maintenance.due')


def _settings_crc(raw):
    """POV's settings. Of a key to a service it only counts whether there is one."""
    lines = raw.split(b'\n')
    for number, line in enumerate(lines):
        name = line.partition(b' id="')[2].partition(b'"')[0]
        if name.endswith(RENEWED):
            lines[number] = name + (b' set' if line.partition(b'>')[2].partition(b'<')[0].strip() else b'')
    return _crc(b'\n'.join(lines))


def _rows_crc(path, table, kind=None):
    """Every row of a small table (POV's menus; kind: of its favourites only these), as one checksum."""
    sqlite3 = _db_module()
    if not os.path.isfile(path):
        return None
    con = sqlite3.connect(path, timeout=0.08 if table == 'navigator' else DB_TIMEOUT)
    try:
        only, what = (' WHERE db_type = ?', (kind,)) if kind else ('', ())
        return _crc(repr(con.execute('SELECT * FROM "%s"%s ORDER BY 1, 2' % (table, only), what).fetchall()).encode('utf-8'))
    except sqlite3.Error:
        return 'error'
    finally:
        con.close()


def _show_meta(path, params):
    """The show's metadata row and, for an episode list, its season row(s), as
    one checksum (POV refetches them when they expire or a new episode airs)."""
    sqlite3 = _db_module()
    if not os.path.isfile(path):
        return None
    tmdb_id = params.get('tmdb_id') or ''
    season = params.get('season') or ''
    con = sqlite3.connect(path, timeout=DB_TIMEOUT)
    try:
        rows = con.execute("SELECT meta FROM metadata WHERE db_type = 'tvshow' AND tmdb_id = ?",
                           (tmdb_id,)).fetchall()
        if params.get('mode') == 'build_episode_list':
            if season == 'all':
                rows += con.execute("SELECT tmdb_id, meta FROM season_metadata WHERE tmdb_id LIKE ? "
                                    "ESCAPE '\\' ORDER BY tmdb_id", (tmdb_id + '\\_%',)).fetchall()
            else:
                rows += con.execute('SELECT meta FROM season_metadata WHERE tmdb_id = ?',
                                    ('%s_%s' % (tmdb_id, season),)).fetchall()
        return _crc(repr(rows).encode('utf-8'))
    except sqlite3.Error:
        return 'error'
    finally:
        con.close()


def _table_marks(con, table, episodes=False):
    cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % table)]
    if not cols:
        return None
    extra = ', max(last_played)' if 'last_played' in cols else ''
    only = " WHERE db_type = 'episode'" if episodes and extra and 'db_type' in cols else ''
    return list(con.execute('SELECT count(*), max(rowid)%s FROM "%s"%s' % (extra, table, only)).fetchone())


def _db_marks(path, tables, hidden=False, episode_rows=False, episodes=False):
    """episodes: a film that was watched, or stopped in its middle, changes nothing in the list."""
    sqlite3 = _db_module()
    if not os.path.isfile(path):
        return None
    con = sqlite3.connect(path, timeout=DB_TIMEOUT)
    try:
        out = {t: _table_marks(con, t, episodes) for t in tables if not (episodes and t == 'favorites')}
        if episode_rows and out.get('progress'):
            # A same-count replacement can preserve both max(rowid) and
            # last_played. Reuse the connection and only read episode rows
            # (without the number the service gives a place: no list shows it).
            rows = con.execute("SELECT media_id, season, episode, resume_point, curr_time, last_played FROM progress "
                               "WHERE db_type='episode' ORDER BY 1, 2, 3")
            out['resume'] = _crc(repr(rows.fetchall()).encode('utf-8'))
        if hidden:
            # Trakt shows hidden from progress steer "Continue watching".
            rows = con.execute("SELECT id, data FROM trakt_data WHERE id LIKE '%hidden%' ORDER BY id").fetchall()
            out['hidden'] = _crc(repr(rows).encode('utf-8'))
        return out
    except sqlite3.Error:
        return 'error'
    finally:
        con.close()


def _list_marks(path, action):
    """POV's own cache rows for this list (every page/variant), unexpired.

    POV re-fetching the list (its data lives 2 days), a cleared cache or an
    expired row all change this, so the saved list is rebuilt from fresh data
    exactly when POV's list changes."""
    sqlite3 = _db_module()
    if not os.path.isfile(path):
        return None
    pattern = action.replace('\\', '\\\\').replace('_', '\\_').replace('%', '\\%') + '\\_%'
    con = sqlite3.connect(path, timeout=DB_TIMEOUT)
    try:
        return [list(r) for r in con.execute(
            "SELECT id, expires FROM maincache WHERE id LIKE ? ESCAPE '\\' AND expires > ? ORDER BY id",
            (pattern, int(time.time())))]
    except sqlite3.Error:
        return 'error'
    finally:
        con.close()


# POV caches a parameterised list under action_<value>_<page>
# (tmdb_movies_genres_28_1, tmdb_tv_year_2024_1, tmdb_tv_networks_213_1):
# each genre/year/network is its own list, so browsing one leaves the others.
LIST_PARAMS = ('genre_id', 'year', 'network_id', 'collection_id', 'tmdb_id', 'company_id', 'key_id')


def _list_rows(path, action, params):
    value = next((params[k] for k in LIST_PARAMS if params.get(k)), '')
    if value and value.replace(',', '').isalnum():
        rows = _list_marks(path, '%s_%s' % (action, value))
        if rows:          # else: the list's rows are gone (cache cleared) or named differently
            return rows
    return _list_marks(path, action)


def _community_ids(path, kind):
    """The ids of `kind` in the Wizard's community_top.json ({"movie": [..], "tv": [..], "at": ..}), as text -- read
    without json (the module's note: an import costs 0.3-1.2 s while Kodi starts). None without the file or the kind."""
    try:
        with open(path, 'rb') as fh:
            text = fh.read().decode('utf-8')
    except (OSError, UnicodeDecodeError):
        return None
    start = text.find('"%s":' % kind)
    start = text.find('[', start) if start >= 0 else -1
    end = text.find(']', start) if start >= 0 else -1
    if end < 0:
        return None
    return ','.join(p.strip() for p in text[start + 1:end].split(',') if p.strip())


def _dep_file(key):
    """The file a dependency is read from (its -wal file counts too)."""
    if key in ('list', 'tmdblist'):
        return 'maincache.db'
    if key == 'acctmgr':
        return ACCTMGR_SETTINGS
    if key == COMMUNITY:
        return COMMUNITY_FILE
    if key in (OWN_FAVOURITES, NEXT_FAVOURITES):
        return WATCH_DBS[0]
    return key.split(':')[0]


def _changed_keys(old_sig, new_sig, deps):
    """Dependencies whose file changed between two file-time signatures."""
    changed = {name[:-4] if name.endswith('-wal') else name
               for name in set(old_sig) | set(new_sig) if old_sig.get(name) != new_sig.get(name)}
    return {key for key in deps if _dep_file(key) in changed}


def _deps(profile, params, keep=None, fresh=None):
    """Everything a list depends on. With keep (the record's dependencies)
    and fresh (the keys to read again), only those are read; the rest are
    taken from keep -- their files have not changed."""
    def reuse(key):
        return keep is not None and fresh is not None and key not in fresh and key in keep
    out = {}
    # Continuation rows can gain/lose titles even if the count, last
    # row and latest timestamp stay unchanged. Recheck only changed DBs.
    mode, action = params.get('mode'), params.get('action') or ''
    shows = action == 'in_progress_tvshows'
    if mode == 'build_next_episode' or shows:
        out[NEXT_FAVOURITES] = keep[NEXT_FAVOURITES] if reuse(NEXT_FAVOURITES) else _rows_crc(
            os.path.join(profile, WATCH_DBS[0]), 'favorites', 'tvshow')
    if mode == 'build_next_episode':
        try:
            with open(os.path.join(profile, NEXT_FRONT), 'rb') as fh:
                out[NEXT_FRONT] = _crc(fh.read())
        except OSError:
            out[NEXT_FRONT] = None
    continuation = mode in EPISODE_ROUTES or shows
    if continuation:
        out['continuation'] = True
    if action:
        out['list'] = keep['list'] if reuse('list') else _list_rows(
            os.path.join(profile, 'maincache.db'), action, params)
        if action.startswith(('tmdb_watchlist', 'tmdb_favorites', 'tmdb_recommendations')):
            out['tmdblist'] = keep['tmdblist'] if reuse('tmdblist') else _list_marks(
                os.path.join(profile, 'maincache.db'), TMDB_ACCOUNT_CACHE)
        if action.startswith(OWN_FAVOURITES_PREFIX):
            # POV's own saved lists ARE its favourites table. To every other
            # list that table is watch state (count and last row, below): a
            # change shows the saved copy and rebuilds it behind. Here a
            # change is the list itself, so it is rebuilt BEFORE it is shown;
            # and the rows themselves, not their count: remove the only
            # favourite and add another, and the count and the last row are
            # what they were.
            out[OWN_FAVOURITES] = keep[OWN_FAVOURITES] if reuse(OWN_FAVOURITES) else _rows_crc(
                os.path.join(profile, WATCH_DBS[0]), 'favorites')
        if action in COMMUNITY_ACTIONS:
            out[COMMUNITY] = keep[COMMUNITY] if reuse(COMMUNITY) else _community_ids(
                os.path.join(profile, COMMUNITY_FILE), COMMUNITY_ACTIONS[action])
    for name in HASHED_FILES:
        if reuse(name):
            out[name] = keep[name]
            continue
        try:
            with open(os.path.join(profile, name), 'rb') as fh:
                raw = fh.read()
        except OSError:
            out[name] = None
            continue
        if name.endswith('.json'):
            # Only the dropped shows themselves; retry/check stamps change
            # on every check without changing any list.
            try:
                raw = _json_items(raw)
            except (ValueError, AttributeError, UnicodeDecodeError):
                pass
        out[name] = _settings_crc(raw) if name == 'settings.xml' else _crc(raw)
    for name in WATCH_DBS:
        out[name] = keep[name] if reuse(name) else _db_marks(
            os.path.join(profile, name), WATCH_TABLES, hidden=(name == 'traktcache.db'), episode_rows=continuation,
            episodes=mode in EPISODE_ROUTES)
    if (params.get('mode') or '').startswith('navigator.'):
        out[NAVIGATOR_DB] = keep[NAVIGATOR_DB] if reuse(NAVIGATOR_DB) else _rows_crc(
            os.path.join(profile, NAVIGATOR_DB), 'navigator')
        if reuse('acctmgr'):
            out['acctmgr'] = keep['acctmgr']
        else:
            try:
                with open(os.path.join(profile, ACCTMGR_SETTINGS), 'rb') as fh:
                    out['acctmgr'] = _crc(fh.read())
            except OSError:
                out['acctmgr'] = None
    if params.get('mode') in SHOW_MODES:
        out[META_DB] = keep[META_DB] if reuse(META_DB) else _show_meta(
            os.path.join(profile, META_DB), params)
    if _account_list(params):
        for name, table in ACCOUNT_CACHES:
            key = name + ':' + table
            out[key] = keep[key] if reuse(key) else _db_marks(os.path.join(profile, name), (table,))
    return out


def _versions(xbmcaddon):
    out = []
    for aid in ('plugin.video.pov', 'plugin.program.kodipovilwizard'):
        try:
            out.append(xbmcaddon.Addon(aid).getAddonInfo('version'))
        except Exception:
            out.append('?')
    return out


PINNED_LABELS = ('Container.PluginName', 'Container.FolderPath')
MENU_MODULES = ('menus.movies', 'menus.tvshows')


PREBUILD_PROPERTY = 'povil.prebuild'
_named = set()


def _name(xbmc, question):
    """Kodi 21 can fall over a question nobody has asked it before (safe_labels.py), and the home's first rows are built before
    the Wizard's service has named what POV asks (known_labels.py): so this one is named here, once."""
    if question not in _named:
        _named.add(question)
        try:
            xbmc.getCondVisibility('String.IsEmpty(%s)' % question)
        except Exception:
            pass
    return question


def _labels(xbmc, argv=None, consume=False):
    """What POV reads from the screen while it builds a list:
    * Container.PluginName -- external_browse(): a home row or another
      add-on's list is built differently (context menus, hidden watched
      titles, view mode, paging);
    * Container.FolderPath -- full-screen lists keep it as their way back
      (exit_list_params) unless the request already carries one.
    Read once per request; the build sees exactly these values (Recorder
    pins them until endOfDirectory), because Kodi switches both the moment
    a list -- or a saved copy -- reaches the screen.
    A list built ahead of its first visit (prebuild) is built for the screen
    it will be opened from, which the Wizard names in PREBUILD_PROPERTY."""
    if argv is not None:
        mark = xbmc.getInfoLabel(_name(xbmc, 'Window(10000).Property(%s)' % PREBUILD_PROPERTY))
        if mark:
            parts = mark.split('\x1f')
            try:
                if len(parts) == 4 and float(parts[0]) > time.time() and parts[1] == (
                        argv[2] if len(argv) > 2 else ''):
                    if consume:
                        # Read by the build itself (wrap), one request only: a
                        # real click on the same entry from another screen
                        # must read its own screen. serve_early must not clear
                        # it -- POV builds after it, in the same request.
                        xbmc.executebuiltin('ClearProperty(%s,home)' % PREBUILD_PROPERTY)
                    return {'Container.PluginName': parts[2], 'Container.FolderPath': parts[3]}
            except ValueError:
                pass
    return {name: xbmc.getInfoLabel(name) for name in PINNED_LABELS}


def _context(labels, params):
    widget = 'pov' not in labels['Container.PluginName']
    folder = '' if params.get('exit_list_params') else labels['Container.FolderPath']
    return [widget, folder]


def _fnv64(text):
    h = 0xcbf29ce484222325
    for byte in text.encode('utf-8'):
        h = ((h ^ byte) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return '%016x' % h


def _asked(argv):
    """The list a request asks for, without what only makes Kodi ask once more: a second try, the time of the last film or
    of the last change of the viewer's lists. With them a row was saved under another name after every film, and the next
    start found the copy from before the evening (Dec 2026)."""
    query = (argv[2] if len(argv) > 2 else '').split(RETRY)[0]
    return '&'.join(part for part in query.split('&') if not part.startswith(('povil_t=', 'povil_p=', AHEAD + '=')))


def _key(argv, versions, context):
    """(file name, full key). The name is a short hash; the full key is kept
    in the file and compared on load, so a hash collision is just a miss."""
    raw = repr([FORMAT, argv[0], _asked(argv), versions, context])
    return _fnv64(raw), raw


def _path(profile, argv, versions, context):
    name, raw = _key(argv, versions, context)
    return os.path.join(_store_dir(profile), name + SUFFIX), raw


def _stat_sig(profile, now=None):
    """Size and modification time of every dependency file, or None when one
    was written too recently to prove anything."""
    now = time.time() if now is None else now
    out = {}
    for name in STAT_FILES:
        try:
            st = os.stat(os.path.join(profile, name))
        except OSError:
            out[name] = None
            continue
        if now - st.st_mtime < FRESH_STAT_S:
            return None
        out[name] = (st.st_mtime_ns, st.st_size)
    return out


def _expiry(deps):
    """When POV's cached rows for this list start expiring (they leave the
    'list' dependency without any file being written)."""
    ends = [row[1] for key in ('list', 'tmdblist') if isinstance(deps.get(key), list)
            for row in deps[key] if isinstance(row, (list, tuple)) and len(row) > 1]
    return min(ends) if ends else None


def _settled_sig(profile, take_deps):
    """(deps, sig): sig only when no file changed while deps were read."""
    before = _stat_sig(profile)
    deps = take_deps()
    after = _stat_sig(profile)
    return deps, (before if before is not None and before == after else None)


def _store_dir(profile):
    return os.path.join(profile, 'povil_snapshots')


def _trusted(deps):
    """A dependency that could not be read (locked database) proves nothing."""
    if deps == 'error':
        return False
    if isinstance(deps, dict):
        return all(_trusted(v) for v in deps.values())
    return True


def _today():
    return time.strftime('%Y-%m-%d')


def _pagination_only(calls):
    # A failed metadata lookup can leave the Next Page link as the only
    # result. Do not freeze that state across future visits.
    found = False
    try:
        for name, args, _ in calls:
            if name == 'addDirectoryItems':
                urls = (row[0] for row in args[0])
            elif name == 'addDirectoryItem':
                urls = (args[0],)
            else:
                continue
            for url in urls:
                if not isinstance(url, str) or not url.startswith('plugin://plugin.video.pov/?new_page='):
                    return False
                if '&mode=build_movie_list&' not in url and '&mode=build_tvshow_list&' not in url:
                    return False
                found = True
    except (ValueError, IndexError, KeyError, TypeError):
        return False
    return found


def read(path, raw):
    """The saved record for this full key, or None."""
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
        snap = marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)
    except (OSError, ValueError, EOFError, TypeError, zlib.error):
        return None
    if not isinstance(snap, dict) or snap.get('format') != FORMAT or snap.get('key') != raw:
        return None
    return None if _pagination_only(snap.get('calls', ())) else snap


def _age(snap, now, longest=MAX_AGE_S):
    age = now - float(snap.get('created', 0))
    return age if 0 <= age < longest else None


def load(path, raw, deps, now=None):
    """(snapshot, age_s) when the saved list may be shown, else (None, None)."""
    now = time.time() if now is None else now
    if not _trusted(deps):
        return None, None
    snap = read(path, raw)
    if snap is None or snap.get('deps') != deps:
        return None, None
    age = _age(snap, now)
    return (snap, age) if age is not None else (None, None)


def proven(snap, sig, now=None):
    """True when the files show nothing changed since the record was taken,
    so its dependencies need not be read again."""
    now = time.time() if now is None else now
    if sig is None or snap.get('sig') is None or snap['sig'] != sig:
        return False
    expires = snap.get('expires')
    return expires is None or now < expires


MENUS_INDEX = '_menus.idx'


def _note_menu(folder, path, snap):
    """Remember which records are POV menus, so building lists ahead reads
    those few instead of every record."""
    if not snap.get('menu'):
        return
    index = os.path.join(folder, MENUS_INDEX)
    name = os.path.basename(path)
    try:
        with open(index, 'r', encoding='utf-8') as fh:
            if name in fh.read().split():
                return
    except OSError:
        pass
    with open(index, 'a', encoding='utf-8') as fh:
        fh.write(name + '\n')


def save(path, snap):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    # Two interpreters may save at once: a private temporary name each.
    tmp = '%s.%d.%d.tmp' % (path, os.getpid(), int(time.perf_counter() * 1e9) ^ id(snap))
    try:
        with open(tmp, 'xb') as fh:
            # ~5x smaller; decompressing a list costs about a millisecond.
            fh.write(b'Z' + zlib.compress(marshal.dumps(snap), 1))
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        _note_menu(folder, path, snap)
    except OSError:
        pass
    try:
        now = time.time()
        entries = [os.path.join(folder, n) for n in os.listdir(folder)]
        for stray in [e for e in entries if (e.endswith('.tmp') and now - os.path.getmtime(e) > 600)
                      or e.endswith('.json')]:        # format 3 and older
            os.remove(stray)
        names = [e for e in entries if e.endswith(SUFFIX)]
        if len(names) > MAX_FILES:
            for old in sorted(names, key=os.path.getmtime)[:len(names) - MAX_FILES]:
                os.remove(old)
    except OSError:
        pass


# ------------------------------------------------------------ record/replay --

class Recorder(object):
    """Swaps POV's list-building entry points for recording ones."""

    PLUGIN_CALLS = ('addDirectoryItems', 'addDirectoryItem', 'setContent',
                    'setPluginCategory', 'setProperty', 'addSortMethod', 'endOfDirectory', 'setResolvedUrl')
    UTIL_CALLS = ('set_view_mode', 'focus_index')

    def __init__(self, kodi_utils, xbmcplugin, xbmcgui, handle, shadow=False, labels=None,
                 listitem_class=False):
        # shadow: rebuild after a replay already ended this handle -- record
        # only, nothing reaches Kodi. labels: screen labels POV is shown
        # while it builds (see _labels).
        self.ku, self.xp, self.xg, self.handle = kodi_utils, xbmcplugin, xbmcgui, handle
        self.shadow, self.labels = shadow, labels or {}
        # listitem_class: the host builds xbmcgui.ListItem(...) itself (Idan
        # Plus) instead of POV's kodi_utils.make_listitem().
        self.listitem_class = listitem_class
        self.state = {'unsupported': None, 'ended': False}
        self.items, self.calls, self.saved, self.menus, self.pinned = [], [], {}, [], None

    def _index(self, li):
        if not isinstance(li, _RecItem):
            raise Unsupported('ListItem not built by make_listitem')
        # The item carries its own index: a host that drops each ListItem
        # after adding it (Idan Plus) lets Python reuse id() values, so an
        # id-keyed table replayed later items as earlier ones.
        index = li.__dict__.get('_index')
        if index is None:
            index = li.__dict__['_index'] = len(self.items)
            self.items.append(li._ops)
        return index

    def __enter__(self):
        ku, xp, xg, state = self.ku, self.xp, self.xg, self.state
        if ku is not None:
            self.saved['ku.make_listitem'] = ku.make_listitem
            ku.make_listitem = lambda: _RecItem(xg.ListItem(offscreen=True), state)
        if self.listitem_class:
            real_cls = xg.ListItem
            self.saved['xg.ListItem'] = real_cls

            def listitem(*args, **kwargs):
                li = _RecItem(real_cls(*args, **kwargs), state)
                try:
                    li._ops.append(['N', 'ListItem', _plain(list(args)), _plain(kwargs)])
                except Unsupported as exc:
                    state['unsupported'] = 'ListItem(%s)' % exc
                return li
            xg.ListItem = listitem
        if self.labels and ku is not None and hasattr(ku, 'get_infolabel'):
            real_label, labels = ku.get_infolabel, self.labels
            self.saved['ku.get_infolabel'] = real_label
            pinned = lambda name: (labels[name] if name in labels and not state['ended']
                                   else real_label(name))
            ku.get_infolabel = pinned
            self.pinned = (pinned, real_label)
            # POV's menus keep their own alias (get_infolabel =
            # kodi_utils.get_infolabel); with "fast navigation" the add-on's
            # interpreter is reused and those modules stay imported.
            for name in MENU_MODULES:
                menu = sys.modules.get(name)
                if menu is not None and hasattr(menu, 'get_infolabel'):
                    self.menus.append((menu, menu.get_infolabel))
                    menu.get_infolabel = pinned
        if 'Container.PluginName' in self.labels and ku is not None and hasattr(ku, 'external_browse'):
            # POV 6.12 reads Container.PluginName in external_browse() through
            # xbmc itself (is_widget of every menu, set_view_mode); before, it
            # went through the pinned get_infolabel above. Same answer either way.
            real_browse, labels = ku.external_browse, self.labels
            self.saved['ku.external_browse'] = real_browse
            ku.external_browse = lambda: ('pov' not in labels['Container.PluginName']
                                          if not state['ended'] else real_browse())

        def plugin_call(name, original):
            def call(handle, *args, **kwargs):
                if name == 'setResolvedUrl':
                    # Playback, never a list: Kodi gets the real item.
                    state['unsupported'] = 'playback'
                    args = tuple(getattr(a, '_real', a) for a in args)
                    kwargs = {k: getattr(v, '_real', v) for k, v in kwargs.items()}
                    return original(handle, *args, **kwargs)
                if handle != self.handle:
                    return original(handle, *args, **kwargs)
                if name == 'addDirectoryItem' and not args and 'url' in kwargs:
                    # Keyword call (Idan Plus): record it in positional form.
                    args = [kwargs.pop('url'), kwargs.pop('listitem')]
                    if 'isFolder' in kwargs or 'totalItems' in kwargs:
                        args.append(kwargs.pop('isFolder', False))
                    if 'totalItems' in kwargs:
                        args.append(kwargs.pop('totalItems'))
                    args = tuple(args)
                elif name == 'addDirectoryItems' and not args and 'items' in kwargs:
                    args = (kwargs.pop('items'),)
                try:
                    if name == 'addDirectoryItems':
                        rows = [[url, self._index(li), bool(folder)] for url, li, folder in args[0]]
                        self.calls.append([name, [rows], _plain(kwargs)])
                        args = ([(url, li._real, folder) for url, li, folder in args[0]],) + args[1:]
                    elif name == 'addDirectoryItem':
                        url, li = args[0], args[1]
                        self.calls.append([name, [url, self._index(li)] + _plain(list(args[2:])), _plain(kwargs)])
                        args = (url, li._real) + args[2:]
                    else:
                        self.calls.append([name, _plain(list(args)), _plain(kwargs)])
                except Exception as exc:
                    state['unsupported'] = '%s(%s)' % (name, exc)
                    if name == 'addDirectoryItems' and args:
                        args = ([tuple(getattr(v, '_real', v) for v in row) for row in args[0]],) + tuple(args[1:])
                    else:
                        args = tuple(getattr(a, '_real', a) for a in args)
                if name == 'endOfDirectory':
                    state['ended'] = True      # the list goes on screen: real labels again
                if self.shadow:
                    return True
                return original(handle, *args, **kwargs)
            return call

        for name in self.PLUGIN_CALLS:
            if not hasattr(xp, name):
                continue
            self.saved['xp.' + name] = getattr(xp, name)
            setattr(xp, name, plugin_call(name, self.saved['xp.' + name]))

        def util_call(name, original):
            def call(*args, **kwargs):
                try:
                    self.calls.append(['ku.' + name, _plain(list(args)), _plain(kwargs)])
                except Unsupported as exc:
                    state['unsupported'] = '%s(%s)' % (name, exc)
                if self.shadow:
                    return None
                return original(*args, **kwargs)
            return call

        for name in self.UTIL_CALLS:
            if ku is not None and hasattr(ku, name):
                self.saved['ku.' + name] = getattr(ku, name)
                setattr(ku, name, util_call(name, self.saved['ku.' + name]))
        return self

    def stop_listitems(self, reason):
        """From here on the host gets real ListItems (it is about to play
        one); this request is not a list and is never saved."""
        self.state['unsupported'] = reason
        if 'xg.ListItem' in self.saved:
            self.xg.ListItem = self.saved['xg.ListItem']

    def __exit__(self, *exc):
        for menu, real in self.menus:
            menu.get_infolabel = real
        self.menus = []
        if self.pinned:
            # A menu first imported during this build took the pinned alias.
            pinned, real_label = self.pinned
            for name in MENU_MODULES:
                menu = sys.modules.get(name)
                if menu is not None and getattr(menu, 'get_infolabel', None) is pinned:
                    menu.get_infolabel = real_label
            self.pinned = None
        for key, value in self.saved.items():
            owner = {'xp.': self.xp, 'xg.': self.xg, 'ku.': self.ku}[key[:3]]
            setattr(owner, key[3:], value)
        self.saved = {}
        return False

    def snapshot(self, deps):
        ended = any(c[0] == 'endOfDirectory' for c in self.calls)
        if self.state['unsupported'] or not ended or not self.items or not _trusted(deps) or _pagination_only(self.calls):
            return None
        return {'format': FORMAT, 'created': time.time(), 'day': _today(), 'deps': deps,
                'items': self.items, 'calls': self.calls}


class BadRecord(Exception):
    """The saved record cannot be replayed; nothing was sent to Kodi yet."""


def replay(snap, handle, kodi_utils, xbmc, xbmcgui, xbmcplugin, widget=False):
    """kodi_utils may be a zero-argument loader: POV's view-mode helpers run
    after endOfDirectory, so the list is on screen before POV is imported.
    Everything is built and checked before the first call reaches Kodi: a
    damaged record raises BadRecord and the list is simply built as usual."""
    try:
        items = [_build(ops, xbmc, xbmcgui) for ops in snap['items']]
        for name, args, kwargs in snap['calls']:
            if not isinstance(args, list) or not isinstance(kwargs, dict):
                raise ValueError(name)
            if name == 'addDirectoryItems':
                [items[row[1]] for row in args[0]]
            elif name == 'addDirectoryItem':
                items[args[1]]
    except Exception as exc:
        raise BadRecord('%s: %s' % (type(exc).__name__, exc))
    pending = []        # consecutive single items, sent as one addDirectoryItems call
    for name, args, kwargs in snap['calls']:
        args, kwargs = _live(args, xbmc), _live(kwargs, xbmc)
        if name == 'addDirectoryItem' and len(args) <= 3 and not kwargs:
            pending.append((args[0], items[args[1]], bool(args[2]) if len(args) > 2 else False))
            continue
        if pending:
            xbmcplugin.addDirectoryItems(handle, pending, len(pending))
            pending = []
        if name == 'addDirectoryItems':
            xbmcplugin.addDirectoryItems(handle, [(url, items[i], folder) for url, i, folder in args[0]], **kwargs)
        elif name == 'addDirectoryItem':
            xbmcplugin.addDirectoryItem(handle, args[0], items[args[1]], *args[2:], **kwargs)
        elif name.startswith('ku.'):
            is_widget = args[2] if len(args) > 2 else kwargs.get('is_widget')
            if name == 'ku.set_view_mode' and (is_widget is True or (
                    is_widget is None and widget and xbmcgui.getCurrentWindowId() != 10025)):
                continue      # POV returns at once for home rows; importing it costs ~0.6 s
            if callable(kodi_utils) and not hasattr(kodi_utils, name[3:]):
                kodi_utils = kodi_utils()
            getattr(kodi_utils, name[3:])(*args, **kwargs)
        else:
            getattr(xbmcplugin, name)(handle, *args, **kwargs)
    if pending:
        xbmcplugin.addDirectoryItems(handle, pending, len(pending))
    return len(items)


# ------------------------------------------------------------------ install --

ROWS_PROPERTY = 'povil.rows.last'
HOLD_PROPERTY = 'povil.hold'            # the number of Onyx's dialog that holds the services back
PLAY_PROPERTY = 'povil.play.started'   # pov_play_guard.PROPERTY
PLAY_WINDOW_S = 60.0


def stamp(xbmcgui):
    """Tell the build's own services a list was just served: they hold
    their start-up work until the home rows stop arriving (shared CPU).
    And Onyx, whose home keeps the add-ons' services waiting for its first
    row behind a dialog nobody sees (Startup.xml), hears that it is there."""
    try:
        home = xbmcgui.Window(10000)
        home.setProperty(ROWS_PROPERTY, '%.3f' % time.time())
        held = home.getProperty(HOLD_PROPERTY)
        if held.isdigit():
            import xbmc
            xbmc.executebuiltin('Dialog.Close(%s,true)' % held)
    except Exception:
        pass


def _wait_rows_quiet(xbmc, quiet=1.5, cap=20.0):
    """Before rebuilding a list that is already on screen: let the other home
    rows load first (they share one CPU), and skip it while a film plays or
    an episode is starting (its source search needs the CPU; the old copy
    stays until the next visit). False: do not rebuild now."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        monitor = xbmc.Monitor()
    except Exception:
        return True
    start = time.time()
    while time.time() - start < cap:
        if _play_starting(win):
            return False
        try:
            last = float(win.getProperty(ROWS_PROPERTY) or 0)
        except ValueError:
            last = 0.0
        if time.time() - last >= quiet:
            break
        if monitor.waitForAbort(0.25):
            return False
    if _play_starting(win):
        return False
    try:
        return not _film_plays(xbmc.Player(), win)
    except Exception:
        return True


def _film_plays(player, win):
    """A film or an episode is on the player. The trailer behind the posters is
    neither (pov_play_guard.film_plays): it is there most of the time, and
    until 0.5.103 an old copy shown while one played stayed on the screen as it
    was (QA Kodi, 23 Dec 2026: after a start, 3 of the home's 4 rows of movies
    were still from hours before, and a film stopped in its middle was not in
    the row of films in progress a minute and a half later)."""
    if not player.isPlayingVideo():
        return False
    try:
        import pov_play_guard
        return pov_play_guard.film_plays(win, player)
    except Exception:
        return True


def _play_starting(win):
    """An episode or movie was picked less than a minute ago and is still
    looking for sources (pov_play_guard sets the mark; it is cleared once the
    request ends or a video plays)."""
    try:
        started = float(win.getProperty(PLAY_PROPERTY) or 0)
    except ValueError:
        return False
    return 0 <= time.time() - started < PLAY_WINDOW_S


def _discard(path, xbmc):
    try:
        os.remove(path)
    except OSError:
        pass
    xbmc.log('[POV IL snapshot] damaged record removed; building the list', xbmc.LOGWARNING)


def _adult_profile():
    try:
        import profile_age_guard
        return profile_age_guard.active_policy() is None
    except Exception:
        return False


# handle -> the stale copy serve_early() already put on screen; the route then
# only rebuilds it (same interpreter: router.py's hook and POV share modules).
EARLY = {}

# One script builds a list anew, however often it is asked for meanwhile. Every row that has changed makes Kodi ask for all
# of the home's rows again; each of these scripts showed the old copy and then built the same list too, five and six of them
# side by side in the first minute (test Android, 28 Dec 2026). Now the first one says so in a small file beside the copy,
# and the others leave: when it is done, the rows are asked again anyway.
BUSY = '.busy.tmp'                  # (a file somebody left behind goes with save()'s old .tmp files)
BUSY_S = 90.0                       # after that somebody else may try
HELD = []                           # what this script has said
AT_ONCE = b'!'                      # ...and that it is at it now, not when the home has come to rest: worth waiting for
WAIT_S = 25.0                       # but not longer than this after it began


def _claim(path, at_once=b''):
    """True: this script builds the list anew. False: another one is at it."""
    name, mine = path + BUSY, str(os.getpid()).encode()
    if name in HELD:
        return True
    for _ in range(2):
        try:
            with open(name, 'xb') as out:
                out.write(mine + at_once)
            HELD.append(name)
            return True
        except FileExistsError:
            try:
                with open(name, 'rb') as source:
                    whose = source.read()
                if whose.rstrip(AT_ONCE) in (mine, b'') and abs(time.time() - os.path.getmtime(name)) < BUSY_S:
                    return False
                os.remove(name)     # (of a Kodi that is gone, or of a script that was cut off)
            except OSError:
                pass
        except OSError:
            break
    return True


def _built_by_another(path, xbmc):
    """Kodi asks for a row twice when its tab opens while a trailer ends, and both built the same list side by side. True:
    another script was building it and is done. False: nobody is, or it takes too long; this one builds."""
    if _claim(path, AT_ONCE):
        return False
    name, monitor = path + BUSY, xbmc.Monitor()
    try:
        with open(name, 'rb') as source:
            if not source.read().endswith(AT_ONCE):
                return False
        while abs(time.time() - os.path.getmtime(name)) < WAIT_S:
            if monitor.waitForAbort(.1):
                return False
    except OSError:
        return True                 # it is gone
    return False


def _nothing_begun(profile, params):
    """A row of what was stopped in its middle, and nothing was. An empty list is never saved, for it may be a fault: all of
    POV was started at every visit of the home to say it once more, beside the row that has something to show."""
    kind = {'build_in_progress_episode': 'episode', 'in_progress_movies': 'movie'}.get(params.get('action') or params.get('mode'))
    if kind is None:
        return False
    import re
    sqlite3 = _db_module()
    try:
        with open(os.path.join(profile, 'settings.xml'), 'rb') as source:
            said = dict(re.findall(rb'<setting id="(trakt_user|mdblist_user|watched_indicators)"[^>/]*>([^<]*)<', source.read()))
        # (which service counts, as POV's settings.watched_indicators() has it)
        name = WATCH_DBS[int(said.get(b'watched_indicators') or 0) if said.get(b'trakt_user') or said.get(b'mdblist_user') else 0]
        path = os.path.join(profile, name)
        if not os.path.isfile(path):
            return True                 # a new device: POV has not made its files yet
        con = sqlite3.connect(path, timeout=DB_TIMEOUT)
        try:
            return con.execute('SELECT 1 FROM progress WHERE db_type = ? LIMIT 1', (kind,)).fetchone() is None
        finally:
            con.close()
    except (OSError, ValueError, IndexError):
        return False
    except sqlite3.Error as error:
        return 'no such table' in str(error)


def _stands_empty(xbmcgui):
    """A row of what is being watched stands on the home with nothing in it. Kodi passes the news of its library on only to
    lists that hold something of that kind (CDirectoryProvider), so nothing would ever fill this one: _refresh_widgets asks
    it under another address."""
    try:
        xbmcgui.Window(10000).setProperty(EMPTY_PROPERTY, '1')
    except Exception:
        pass


def _let_go():
    while HELD:
        try:
            os.remove(HELD.pop())
        except OSError:
            pass


def _others_build(store):
    """Whether other lists are being built anew just now."""
    try:
        return any(name.endswith(BUSY) and abs(time.time() - os.path.getmtime(os.path.join(store, name))) < BUSY_S
                   for name in os.listdir(store))
    except OSError:
        return False


def _watch_only_change(old, new):
    """True when the only dependencies that differ are watch-state marks
    (watched/progress in POV's, Trakt's and MDBList's databases)."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False
    changed = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
    # Never serve the previous membership first on a continuation screen.
    if new.get('continuation'):
        return False
    return bool(changed) and changed <= set(WATCH_DBS)


def _ended_empty(recorder):
    """The build finished its directory and put nothing in it."""
    return not recorder.items and any(c[0] == 'endOfDirectory' for c in recorder.calls)


def _stale(snap, age, personal):
    if personal and (snap.get('deps') or {}).get('continuation'):
        personal = False            # nothing it is made of changes unseen: only POV's texts and pictures grow old
    return age >= (PERSONAL_TTL_S if personal else GENERAL_TTL_S) or snap.get('day') != _today()


def _unrated(items):
    """The items without their corner's average: a copy shows the average of the moment whatever it recorded
    (_build), so two records that differ only there show the same list."""
    return [[op for op in ops if not (op[0] == 'L' and op[1] == 'setProperty' and op[2][:1] == [RATING_AVERAGE])]
            for ops in items]


def _same(a, b):
    if a['calls'] != b['calls']:
        return False
    return a['items'] == b['items'] or _unrated(a['items']) == _unrated(b['items'])


REFRESHED_PROPERTY = 'povil.rows.refreshed'
SCANNED_PROPERTY = 'povil.rows.scanned'     # (the last time in Kodi's own way, which the rows of other add-ons hear too)
EMPTY_PROPERTY = 'povil.next.empty'
PLAY_ENDED = 'povil.play.t'         # in the address of every such row (the skin changes it when a film has ended)
TOGETHER_S = 4.0


def _refresh_widgets(xbmc, saved_at, store=None, wait=1.0, word=True):
    """POV's widget_refresh(), once for every row that changed around the
    same time: each refresh asks every home row again. While other rows are
    still being built anew (store: where they say so) it waits a moment more.
    word=False: a row without the word that asks again (rows_again.py)."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        monitor = xbmc.Monitor()
    except Exception:
        win = monitor = None
    if win is not None:
        end = time.time() + TOGETHER_S
        if wait and monitor.waitForAbort(wait):
            return 'abort'
        while True:
            try:
                if float(win.getProperty(REFRESHED_PROPERTY if word else SCANNED_PROPERTY) or 0) >= saved_at:
                    return 'joined'      # another row's refresh already covers this one
            except ValueError:
                pass
            if store is None or time.time() > end or not _others_build(store):
                break
            if monitor.waitForAbort(.25):
                return 'abort'
        win.setProperty(REFRESHED_PROPERTY, repr(time.time()))
        if not word:
            win.setProperty(SCANNED_PROPERTY, repr(time.time()))
    import rows_again
    rows_again.ask(xbmc, win if word else None)
    if win is not None and win.getProperty(EMPTY_PROPERTY):
        win.clearProperty(EMPTY_PROPERTY)
        win.setProperty(PLAY_ENDED, repr(time.time()))
    return 'widgets'


def _refresh_shown(xbmc, argv, context, saved_at=None, store=None):
    """The rebuilt list differs from the copy on screen: show the new one --
    the open list (also when a home tile opened it) or the home rows."""
    shown = xbmc.getInfoLabel('Container.FolderPath')
    if shown and shown.rstrip('/') == (argv[0] + (argv[2] if len(argv) > 2 else '')).rstrip('/'):
        xbmc.executebuiltin('Container.Refresh')
        return 'container'
    if context[0]:
        return _refresh_widgets(xbmc, time.time() if saved_at is None else saved_at, store)
    return 'none'


def _query(argv):
    """mode/action/exit_list_params without importing urllib (and re): None
    when they are percent-encoded, so the normal route decides instead."""
    out = {}
    for part in (argv[2] if len(argv) > 2 else '').lstrip('?').split('&'):
        name, _, value = part.partition('=')
        if name:
            out[name] = value
    if any(c in out.get(k, '') for k in ('mode', 'action') for c in '%+'):
        return None
    return out


def _adult_fast(xbmc, xbmcvfs, ahead=False):
    """profile_age_guard.active_policy() is None, decided without importing
    it (json, re, urllib) where that is certain: no profile policy or child
    marker anywhere, so only the skin's child flag decides. None: undecided.
    (ahead: the skin has looked at its flag itself before it started first_row.py.)"""
    master = os.path.realpath(xbmcvfs.translatePath('special://masterprofile/'))
    active = os.path.realpath(xbmcvfs.translatePath('special://profile/'))
    if master != active and (os.path.isfile(os.path.join(master, GUARD_POLICY_FILE)) or
                             os.path.isfile(os.path.join(active, GUARD_CHILD_MARKER))):
        return None
    return True if ahead else not xbmc.getCondVisibility('Skin.HasSetting(POVILChild)')


# ------------------------------------------------- a mark shown at once --
# The owner (Nov 2026): "marking watched in POV takes a while to show -- I want it
# at once". What it took (QA Kodi, a fast PC, 2.3 s; a box several times that):
# POV loads to write the mark, asks the list again, the saved copy -- still without
# the mark -- is shown, the rebuild waits 1.5 s for the home rows to be quiet, POV
# loads again and builds, and only its refresh shows the mark.
#
# Now the route that marks is seen HERE, before POV is loaded (every POV call comes
# through serve_early): the mark is noted in a home-window property and the list is
# asked again at once. Every saved list shown while a mark is pending is shown with
# it applied -- the title's play count, its resume point, its menu entry -- so the
# mark is on the screen one replay after the press. POV then does its own work
# (database, Trakt) and asks again as it always did; the rebuild behind that copy
# runs without the wait, and refreshes only if it differs from what is shown.
MARK_PROPERTY = 'povil.mark.pending'
MARK_LABELS_PROPERTY = 'povil.mark.labels.'
# (POV 6.12.04 renamed the routes mark_movie / mark_episode; both names are read)
MARK_MODES = {'mark_as_watched_unwatched_movie': 'movie', 'mark_as_watched_unwatched_episode': 'episode',
              'mark_movie': 'movie', 'mark_episode': 'episode'}
MARK_ACTIONS = {'mark_as_watched': True, 'mark_as_unwatched': False}


def _marks_route(url, kind):
    """Does a menu entry's address mark a `kind` (movie / episode) -- in either POV's names?"""
    return ('mode=mark_as_watched_unwatched_%s&' % kind) in url or ('mode=mark_%s&' % kind) in url
MARK_LIFE_S = 30.0
MARK_KEEP = 8


def _mark_of(params):
    """(kind, tmdb, season, episode, watched) for a route that marks one film or one episode
    and refreshes the list, else None."""
    kind = MARK_MODES.get(params.get('mode'))
    watched = MARK_ACTIONS.get(params.get('action'))
    tmdb = params.get('tmdb_id', '')
    if kind is None or watched is None or not tmdb.isdigit():
        return None
    if params.get('refresh', 'true') != 'true' or params.get('from_playback', 'false') == 'true':
        return None           # the player's own mark at the end of a video: no list is waiting on it
    season, episode = params.get('season', ''), params.get('episode', '')
    if kind == 'episode':
        if not (season.isdigit() and episode.isdigit()) or int(season) == 0:
            return None
        return kind, tmdb, str(int(season)), str(int(episode)), watched
    return kind, tmdb, '', '', watched


def _pending_marks(win, now=None):
    """The marks noted in the last MARK_LIFE_S seconds, oldest first."""
    now = time.time() if now is None else now
    marks = []
    for part in (win.getProperty(MARK_PROPERTY) or '').split(';'):
        fields = part.split('|')
        if len(fields) != 6:
            continue
        try:
            at = float(fields[5])
        except ValueError:
            continue
        # (the time is kept to a millisecond, rounded: a mark read at once may seem a moment ahead)
        if -1.0 <= now - at < MARK_LIFE_S and fields[0] in ('movie', 'episode') and fields[4] in ('0', '1'):
            marks.append((fields[0], fields[1], fields[2], fields[3], fields[4] == '1', at))
    return marks


def _note_mark(xbmc, win, params, now=None):
    """A route that marks a title is starting: note it and ask for the list again now, not after
    POV has loaded and written it. True when a mark was noted."""
    mark = _mark_of(params)
    if mark is None:
        return False
    now = time.time() if now is None else now
    kept = [m for m in _pending_marks(win, now) if m[:4] != mark[:4]][-(MARK_KEEP - 1):]
    kept.append(mark + (now,))
    win.setProperty(MARK_PROPERTY, ';'.join(
        '%s|%s|%s|%s|%d|%.3f' % (m[0], m[1], m[2], m[3], 1 if m[4] else 0, m[5]) for m in kept))
    # as POV itself chooses between its two refreshes
    if 'pov' in xbmc.getInfoLabel('Container.PluginName'):
        xbmc.executebuiltin('Container.Refresh')
    else:
        import rows_again
        rows_again.ask(xbmc, win)
    return True


def _entry(entry):
    """A recorded context-menu entry as [label, action], whichever way it was recorded."""
    if isinstance(entry, dict) and set(entry) == {'__tuple__'}:
        entry = entry['__tuple__']
    if isinstance(entry, list) and len(entry) == 2 and all(isinstance(v, str) for v in entry):
        return entry
    return None


def _same_shape(entry, pair):
    return {'__tuple__': pair} if isinstance(entry, dict) else pair


def _op_value(ops, kind, name):
    for op in ops:
        if op[0] == kind and op[1] == name and op[2]:
            return op[2][0]
    return None


def _is_title(ops, mark):
    kind, tmdb, season, episode = mark[:4]
    if _op_value(ops, 't', 'setMediaType') != kind:
        return False
    ids = _op_value(ops, 't', 'setUniqueIDs')
    if not isinstance(ids, dict) or str(ids.get('tmdb')) != tmdb:
        return False
    if kind == 'episode':
        return (str(_op_value(ops, 't', 'setSeason')) == season and
                str(_op_value(ops, 't', 'setEpisode')) == episode)
    return True


def _mark_labels(items, kind, win=None):
    """{True: the menu label that marks watched, False: the one that marks unwatched} as far as the
    lists seen in this Kodi session showed them (POV's words, in the viewer's language)."""
    labels = {}
    if win is not None:
        known = (win.getProperty(MARK_LABELS_PROPERTY + kind) or '').split('\x1f')
        if len(known) == 2:
            labels = {True: known[0], False: known[1]}
            labels = {k: v for k, v in labels.items() if v}
    for ops in items:
        if len(labels) == 2:
            break
        menu = _op_value(ops, 'L', 'addContextMenuItems')
        for entry in menu if isinstance(menu, list) else []:
            pair = _entry(entry)
            if pair and _marks_route(pair[1], kind):
                labels.setdefault('action=mark_as_watched&' in pair[1] + '&', pair[0])
    if win is not None and labels:
        win.setProperty(MARK_LABELS_PROPERTY + kind, '%s\x1f%s' % (labels.get(True, ''), labels.get(False, '')))
    return labels


def _mark_ops(ops, mark, labels):
    """One title's recorded calls with the mark applied: its play count, no resume point, and the
    menu entry turned into its opposite (as POV builds a title in that state)."""
    kind, watched = mark[0], mark[4]
    out, counted = [], False
    for op in ops:
        if op[0] == 't' and op[1] == 'setPlaycount':
            op, counted = ['t', 'setPlaycount', [1 if watched else 0], {}], True
        elif op[0] == 't' and op[1] == 'setResumePoint':
            continue                # marking either way clears the place the title was stopped at
        elif op[0] == 'L' and op[1] == 'setProperties' and op[2] and isinstance(op[2][0], dict) and 'watchedprogress' in op[2][0]:
            op = ['L', 'setProperties', [dict(op[2][0], watchedprogress='0')] + list(op[2][1:]), op[3]]
        elif op[0] == 'L' and op[1] == 'addContextMenuItems' and op[2] and isinstance(op[2][0], list):
            menu = []
            for entry in op[2][0]:
                pair = _entry(entry)
                # erase_bookmark from POV 6.12.04, watched_unwatched_erase_bookmark before
                if pair and ('mode=watched_unwatched_erase_bookmark&' in pair[1] or 'mode=erase_bookmark&' in pair[1]):
                    continue        # the title's "clear progress": there is none now
                if pair and _marks_route(pair[1], kind):
                    old, new = ('action=mark_as_watched&', 'action=mark_as_unwatched&') if watched else (
                        'action=mark_as_unwatched&', 'action=mark_as_watched&')
                    if old in pair[1]:
                        # the entry now offers the opposite; its label too when POV's word for it is known
                        entry = _same_shape(entry, [labels.get(not watched, pair[0]), pair[1].replace(old, new)])
                menu.append(entry)
            op = ['L', 'addContextMenuItems', [menu] + list(op[2][1:]), op[3]]
        out.append(op)
    if watched and not counted:
        out.append(['t', 'setPlaycount', [1], {}])     # (POV sets no play count on an unwatched episode)
    return out


def _marked(snap, marks, win=None):
    """The saved list as it is with the pending marks applied: a copy when something changed, the
    record itself when nothing did (the title is not in this list, or already shows the mark)."""
    out = None
    try:
        for mark in marks:
            items = (out or snap)['items']
            labels = None
            for index, ops in enumerate(items):
                if not _is_title(ops, mark):
                    continue
                if labels is None:
                    labels = _mark_labels(items, mark[0], win)
                new = _mark_ops(ops, mark, labels)
                if new != ops:
                    if out is None:
                        out = dict(snap)
                        out['items'] = list(snap['items'])
                    out['items'][index] = new
    except Exception:
        return snap           # a record of another shape: shown as it is
    return out or snap


ACTION_PROPERTY = 'povil.pov.action'       # when POV was last asked to do something that is not a list


# --------------------------------------- the lists that came with the app --
# The Kodi 22 app brings the home's lists as they were on the day it was made (tools/kodi22/first_lists.py). On a new
# device nothing is saved yet, and the home had no film until each one had been asked for at TMDb: close to a minute on
# a slow box (test Android, 28 Dec 2026). A list that was brought is shown like a copy that has grown old: at once, and
# built anew right behind it, so it is seen once, for a moment. Only while the profile itself is new: whoever has saved
# lists already, or came from Kodi 21, has settings and marks that these lists know nothing of.
BROUGHT = 'special://xbmc/addons/plugin.video.pov/resources/first/'
BROUGHT_LISTS = 'lists.bin'
BROUGHT_CHART = 'community_top.json'
BROUGHT_MAGIC = b'PVL1'
BROUGHT_S = 170 * 24 * 3600         # (TMDb lets nobody keep its texts for longer than six months)
NEWCOMER = 'newcomer'               # beside the saved copies: this profile began with the app's lists, when this file was made
NEWCOMER_S = 2 * 24 * 3600
# What is done once on a device that had an older build before (pov_rating.lists_once, pov_trailer_pick.purge_once,
# pov_air_time.purge_once, pov_hebrew_later.purge_once -- a test keeps the names equal): here there is nothing old. Without these the marks came a minute
# after the first start, every list saved until then counted as one of before, and at the second start the home came up
# without a film (test Android, 28 Dec 2026).
NOTHING_OLD = ('povil_rating_v1', 'povil_trailer_pick_v2', 'povil_air_networks_v1', 'povil_hebrew_later_v1')


def _newcomer(profile, folder):
    """Whether this profile is new to the app. The first list it is asked for makes it one, and lays the build's own chart
    as it was when the lists were made (community_top.py asks for today's as soon as it runs)."""
    store = _store_dir(profile)
    mark = os.path.join(store, NEWCOMER)
    try:
        return abs(time.time() - os.path.getmtime(mark)) < NEWCOMER_S
    except OSError:
        pass
    if os.path.isdir(store) or not os.path.isfile(os.path.join(folder, BROUGHT_LISTS)):
        return False
    # The folder appears with its mark inside, or not at all: two rows may ask in the same moment.
    made = '%s.%d' % (store, int(time.perf_counter() * 1e9))
    try:
        os.makedirs(made)
        with open(os.path.join(made, NEWCOMER), 'wb'):
            pass
        os.rename(made, store)
    except OSError:
        for gone, leave in ((os.path.join(made, NEWCOMER), os.remove), (made, os.rmdir)):
            try:
                leave(gone)
            except OSError:
                pass
        return os.path.isfile(mark)
    for flag in NOTHING_OLD:
        try:
            with open(os.path.join(profile, flag), 'x') as out:
                out.write('1')
        except OSError:
            pass
    chart = os.path.join(profile, COMMUNITY_FILE)
    if not os.path.exists(chart):
        try:
            with open(os.path.join(folder, BROUGHT_CHART), 'rb') as source:
                data = source.read()
            os.makedirs(os.path.dirname(chart), exist_ok=True)
            with open(chart + '.new', 'wb') as out:
                out.write(data)
            os.replace(chart + '.new', chart)
        except OSError:
            pass
    return True


def _brought_index(source):
    if source.read(4) != BROUGHT_MAGIC:
        raise ValueError('not the lists of the app')
    index = marshal.loads(source.read(int.from_bytes(source.read(4), 'little')))
    if index['format'] != FORMAT:
        raise ValueError('lists of another format')
    return index


def brought_first(profile, folder):
    """What a new home asks for first, if the app brought it to somebody new."""
    try:
        if not _newcomer(profile, folder):
            return None
        with open(os.path.join(folder, BROUGHT_LISTS), 'rb') as source:
            return _brought_index(source)['first']
    except (OSError, ValueError, EOFError, TypeError, KeyError):
        return None


def _brought(profile, query, context, now, xbmcvfs):
    """The app's copy of this list, for somebody new; None to go on without."""
    if context != [True, '']:
        return None                 # (only what stands on the home)
    try:
        folder = xbmcvfs.translatePath(BROUGHT)
        if not _newcomer(profile, folder):
            return None
        with open(os.path.join(folder, BROUGHT_LISTS), 'rb') as source:
            index = _brought_index(source)
            here = source.tell()
            at, size = index['lists'][_asked([None, None, query])]
            if now - index['made'] > BROUGHT_S:
                return None
            source.seek(here + at)
            snap = marshal.loads(zlib.decompress(source.read(size)))
        snap.update(format=FORMAT, created=index['made'], day='')
        return snap
    except (OSError, ValueError, EOFError, TypeError, KeyError, zlib.error):
        return None


# ------------------------------------------- the home's first row at a start --
# Nothing else is on the screen yet, and what stands there is the build's chart or another public list: it is shown even
# when something has changed since it was saved -- an add-on was updated, a setting, the chart itself -- or when nobody has
# been here for weeks, and built anew right behind it. A home without a film for as long as POV needs (fourteen seconds on
# the slow box) was the answer before. The viewer's own lists keep the strict rule.
FIRST_ROW = 'first_row.txt'         # first_row.LAST (a test keeps them equal): base, query, the versions it was saved under


def _last_version(profile, argv, context):
    """The copy that the last start showed, saved under the add-ons' versions of then."""
    try:
        with open(os.path.join(_store_dir(profile), FIRST_ROW), encoding='utf-8') as source:
            versions = source.read().split('\n')[2].split(' ')
    except (OSError, ValueError, IndexError):
        return None
    return read(*_path(profile, argv, versions, context))


def saved_under(profile, base, query, before=''):
    """For first_row.py: the versions this home row is saved under -- today's, or those of before while today's is still
    being built."""
    import xbmcaddon
    versions = _versions(xbmcaddon)
    today = ' '.join(versions)
    return today if not before or os.path.exists(_path(profile, [base, '', query], versions, [True, ''])[0]) else before


def serve_early(argv, ahead=False):
    """From POV's router.py, BEFORE POV is imported: True when a fresh saved
    list was shown (the caller exits), False to continue as usual. Importing
    POV's entry costs 0.3-2.5 s per row on a busy Android box at start-up --
    more than the replay itself. An old copy (yesterday's, the first click
    after Kodi starts) is shown here too; False then lets POV load and
    rebuild it behind the scenes (EARLY).
    ahead: first_row.py makes the home's first row before Kodi asks for it, and nothing may be asked of
    Kodi's screen yet. What comes back is then a function for the moment the row has been handed over: it
    says whether the copy has to be renewed. The router comes here after it (first_row.shown) and renews."""
    begun = time.perf_counter()
    already = not ahead and getattr(sys.modules.get('first_row'), 'shown', False)
    first = ahead or already
    try:
        import xbmc, xbmcgui, xbmcplugin, xbmcvfs, xbmcaddon
        argv = list(argv)
        params = _query(argv)
        handle = int(argv[1]) if len(argv) > 1 else -1
        if handle < 0 and params is not None and AHEAD in params:
            return False
        if handle < 0:
            # POV was asked to DO something (a menu's action, a title pressed): the home's trailers stay
            # away for a moment (trailers.py) -- an action that asks a question, or a film about to start,
            # must not find a trailer opening under it
            try:
                xbmcgui.Window(10000).setProperty(ACTION_PROPERTY, '%.3f' % time.time())
            except Exception:
                pass
        if params is not None and handle < 0 and params.get('mode') in MARK_MODES:
            # A title is being marked (a RunPlugin, no list to answer): note it and show it now.
            # Only where saved lists are shown at all; POV goes on and does the marking itself.
            if not os.path.exists(xbmcvfs.translatePath(KILL_SWITCH)):
                adult = _adult_fast(xbmc, xbmcvfs)
                if (_adult_profile() if adult is None else adult):
                    _note_mark(xbmc, xbmcgui.Window(10000), params)
            return False
        if (params is None or handle < 0 or not eligible(params)
                or os.path.exists(xbmcvfs.translatePath(KILL_SWITCH))):
            return False
        adult = _adult_fast(xbmc, xbmcvfs, ahead)
        if ahead and adult is None:
            return False
        if not (_adult_profile() if adult is None else adult):
            return False
        profile = _profile_dir(xbmcvfs)
        personal = _personal(params)
        labels = {name: '' for name in PINNED_LABELS} if ahead else _labels(xbmc, argv)
        context = _context(labels, params)
        if context[0] and not first and _nothing_begun(profile, params):
            xbmcplugin.setContent(handle, 'movies' if params.get('action') else 'episodes')
            xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
            stamp(xbmcgui)
            _stands_empty(xbmcgui)
            xbmc.log('[POV IL snapshot] nothing begun mode=%s action=%s check_ms=%d' % (
                params.get('mode'), params.get('action'), round((time.perf_counter() - begun) * 1000)), xbmc.LOGINFO)
            return True
        path, raw = _path(profile, argv, _versions(xbmcaddon), context)
        now = time.time()
        if already:                 # it stands on the home: whatever turns out below, POV only builds it anew
            EARLY[handle] = ({'calls': (), 'items': (), 'created': now}, labels, False)
        sig = _stat_sig(profile, now)
        snap = read(path, raw)
        older = snap is None and first
        if older:
            snap = _last_version(profile, argv, context)
        age = _age(snap, now, BROUGHT_S if first and not personal else MAX_AGE_S) if snap is not None else None
        came = None
        if age is None:
            # missing or too old: the normal route builds it -- unless somebody new has it from the app
            came = _brought(profile, argv[2] if len(argv) > 2 else '', context, now, xbmcvfs)
            if came is None:
                return False
            snap, age = came, max(0, now - came['created'])
        checked = None
        watch_changed = changed = False
        if came is None and not proven(snap, sig, now):
            fresh = None
            if sig is not None and snap.get('sig') is not None and isinstance(snap.get('deps'), dict):
                # Only what the changed files feed (often just POV's list
                # cache) -- plus the list rows once they have expired.
                fresh = _changed_keys(snap['sig'], sig, snap['deps'])
                if snap.get('expires') is not None and now >= snap['expires']:
                    fresh |= {'list', 'tmdblist'}
            deps, sig = _settled_sig(profile, lambda: _deps(profile, params, snap.get('deps'), fresh))
            if _trusted(deps) and snap.get('deps') == deps:
                checked = (deps, sig)
            elif _trusted(deps) and _watch_only_change(snap.get('deps'), deps):
                watch_changed = True  # shown now, rebuilt and refreshed right after
            elif first and not personal:
                changed = True        # (the same, at a start)
            elif not ahead and _built_by_another(path, xbmc):
                return serve_early(argv)
            else:
                return False          # changed: the normal route builds it
        stale = watch_changed or changed or older or _stale(snap, age, personal)
        # titles marked a moment ago: shown with their marks (the databases may not have them yet)
        try:
            home = None if ahead else xbmcgui.Window(10000)
            marks = [] if ahead else _pending_marks(home, now)
        except Exception:
            home, marks = None, []
        shown = _marked(snap, marks, home) if marks else snap
    except Exception:
        return False
    started = time.perf_counter()

    def pov_utils():
        if ahead:
            raise LookupError('POV is not loaded yet')
        from modules import kodi_utils
        return kodi_utils
    try:
        count = 0 if already else replay(shown, handle, pov_utils, xbmc, xbmcgui, xbmcplugin,
                                         widget=context[0])
    except BadRecord:
        if ahead:
            return False
        _discard(path, xbmc)
        return False          # nothing sent: POV builds it as usual
    except Exception as exc:
        if ahead:
            return False
        try:
            os.remove(path)
        except OSError:
            pass
        xbmc.log('[POV IL snapshot] early replay failed: %s' % type(exc).__name__, xbmc.LOGWARNING)
        return True           # this handle was already answered (partly)
    took = round((time.perf_counter() - started) * 1000)

    def on_screen():
        stamp(xbmcgui)
        if context[0] and snap.get('deps') and snap['deps'].get('continuation'):
            _note_row(_store_dir(profile), _asked(argv))
        xbmc.log('[POV IL snapshot] hit early mode=%s items=%d age_s=%d ms=%d check_ms=%d%s%s%s%s' % (
            params.get('mode'), count, age, took, round((started - begun) * 1000),
            ' (from the app)' if came else ' (of before)' if changed or older else ' (files)' if checked is None else ' (content)',
            ' (refreshing)' if stale else '',
            ' (marked)' if shown is not snap else '', ' (ahead)' if ahead else ''), xbmc.LOGINFO)
        if checked is not None and checked[1] is not None and not stale:
            # Same content, newer file times: record them so the next visit is
            # proven by the files alone. Already on screen; best effort.
            try:
                snap['sig'], snap['expires'] = checked[1], _expiry(checked[0])
                save(path, snap)
            except Exception:
                pass
        return stale
    if ahead:
        return on_screen
    if not already:
        on_screen()
    if stale and (_claim(path) or watch_changed):       # (who builds it already may not know of this change yet)
        # After a mark the viewer just made, the rebuild does not wait for the home rows to be
        # quiet (1.5 s at least): the copy on screen already shows the mark, the rest should follow.
        if _wait_rows_quiet(xbmc, quiet=0.0 if (marks and watch_changed) else 1.5):
            EARLY[handle] = (shown, labels, watch_changed)
            return False      # POV loads and rebuilds it; nothing more is shown
        _let_go()             # shown; rebuilt on a later visit
    EARLY.pop(handle, None)
    return True


IDANPLUS = 'plugin.video.idanplus'
# Idan Plus lists come from the broadcasters' sites (no local dependency to
# watch), so its saved rows work as "show, then refresh": shown at once, and
# rebuilt behind the scenes once older than this or after a change to Idan
# Plus's own data.  A live row is the exception: once stale it is built first
# and shown after (see idanplus()).
IDANPLUS_FRESH_S = 6 * 3600       # broadcasters' programme lists change slowly
IDANPLUS_LIVE_FRESH_S = 2 * 60      # live TV/radio rows show what is on now
# When a live row's build could not be used (it raised, came out empty or
# could not be recorded), the last copy is served without another build for
# as long as a good build would have stayed fresh: otherwise every home load
# would run the whole failing build again before showing that same copy.
LIVE_FAILED_PROPERTY = 'povil.idanplus.live.failed.'
# Listings only (no playback, dialogs, favourites editing or channel edits).
IDANPLUS_LIST_MODES = frozenset(('-1', '1', '2', '3', '10', '12', '13', '14'))


# Idan Plus's own data a row is built from: settings, favourites (mode 10),
# the channel list and the user's channel edits (order, names, logos).
IDANPLUS_FILES = ('settings.xml', 'favorites.json', 'channels.json', 'displayChannels.json')


def _idanplus_deps(profile):
    deps = {}
    for name in IDANPLUS_FILES:
        try:
            with open(os.path.join(profile, name), 'rb') as fh:
                deps[name] = _crc(fh.read())
        except OSError:
            deps[name] = None
    try:
        logos = os.path.join(profile, 'logos')
        deps['logos'] = _crc(repr(sorted((n, os.stat(os.path.join(logos, n)).st_mtime_ns)
                                         for n in os.listdir(logos))).encode('utf-8'))
    except OSError:
        deps['logos'] = None
    return deps


def _idanplus_eligible(params):
    if params.get('module'):
        return True     # a broadcaster's listing; its playback items never end a directory
    return params.get('mode', '-1') in IDANPLUS_LIST_MODES


def idanplus(argv):
    """From Idan Plus's default.py (after its child-profile guard): serve a
    home row from the copy saved last time and/or build it under the
    recorder. True when this request was answered here (the caller exits);
    False for everything else -- full-screen browsing, searches, playback --
    which runs exactly as before."""
    begun = time.perf_counter()
    try:
        import xbmc, xbmcgui, xbmcplugin, xbmcvfs, xbmcaddon
        argv = list(argv)
        handle = int(argv[1]) if len(argv) > 1 else -1
        query = argv[2] if len(argv) > 2 else ''
        params = _query([None, None, query]) or {}
        if (handle < 0 or 'search' in query.lower() or not _idanplus_eligible(params)
                or os.path.exists(xbmcvfs.translatePath(KILL_SWITCH))):
            return False
        labels = _labels(xbmc)
        if 'idanplus' in labels['Container.PluginName']:
            return False      # browsing Idan Plus itself: not a home row
        adult = _adult_fast(xbmc, xbmcvfs)
        if not (_adult_profile() if adult is None else adult):
            return False
        profile = xbmcvfs.translatePath('special://profile/addon_data/%s/' % IDANPLUS)
        versions = [xbmcaddon.Addon(IDANPLUS).getAddonInfo('version'),
                    xbmcaddon.Addon('plugin.program.kodipovilwizard').getAddonInfo('version')]
        path, raw = _path(profile, argv, versions, ['idanplus-row', 2])   # 2: per-item records
        deps = _idanplus_deps(profile)
        now = time.time()
        snap = read(path, raw)
        age = _age(snap, now) if snap is not None else None
        live = params.get('mode') in ('1', '3') and not params.get('module')
        limit = IDANPLUS_LIVE_FRESH_S if live else IDANPLUS_FRESH_S
        fresh = age is not None and age < limit and snap.get('deps') == deps
    except Exception:
        return False
    # A live row that is no longer fresh is never shown old and then
    # refreshed.  Its lines carry what is on now, so the saved copy differed
    # on practically every start (36 of 48 channels between two days' copies;
    # a start 30 minutes after the last one: changed), and the refresh that
    # follows a changed row asks EVERY home row again: about ten seconds into
    # each start, and after each return from a video, the visible movie rows
    # loaded a second time for a row in a section that was not even on
    # screen.  It is built off screen and sent when ready; the last copy is
    # what is sent if that build fails or comes out empty, and what is served
    # as it is while a film plays, a play is starting, or a build has just
    # failed (no build then).
    held = None
    if age is not None and live and not fresh:
        try:
            win = xbmcgui.Window(10000)
            busy = bool(_play_starting(win) or _film_plays(xbmc.Player(), win))
            if not busy:
                failed_at = float(win.getProperty(LIVE_FAILED_PROPERTY + os.path.basename(path)) or 0)
                busy = 0 <= time.time() - failed_at < IDANPLUS_LIVE_FRESH_S
        except Exception:
            busy = False
        if not busy:
            held, age = snap, None
    shown = None
    if age is not None:
        started = time.perf_counter()
        try:
            count = replay(snap, handle, None, xbmc, xbmcgui, xbmcplugin, widget=True)
        except BadRecord:
            _discard(path, xbmc)
            age = None        # nothing sent: build it below as usual
        except Exception as exc:
            try:
                os.remove(path)
            except OSError:
                pass
            xbmc.log('[POV IL snapshot] idanplus replay failed: %s' % type(exc).__name__, xbmc.LOGWARNING)
            return True
    if age is not None:
        stamp(xbmcgui)
        xbmc.log('[POV IL snapshot] hit idanplus items=%d age_s=%d ms=%d check_ms=%d%s' % (
            count, age, round((time.perf_counter() - started) * 1000),
            round((started - begun) * 1000),
            '' if fresh else (' (old copy, no build now)' if live else ' (refreshing)')), xbmc.LOGINFO)
        if fresh or live or not _wait_rows_quiet(xbmc):
            return True
        shown = snap
    if held is not None:
        stamp(xbmcgui)        # a row is on its way: the services keep waiting
    quiet = shown is not None or held is not None
    built = time.perf_counter()
    from resources.main import route
    from resources.lib import common as idan_common
    recorder = Recorder(None, xbmcplugin, xbmcgui, handle, shadow=quiet, listitem_class=True)
    play_stream = idan_common.PlayStream

    def playing(*args, **kwargs):
        recorder.stop_listitems('playback')
        return play_stream(*args, **kwargs)
    idan_common.PlayStream = playing
    failed = ''
    try:
        with recorder:
            try:
                route(argv[2])
            except Exception as exc:
                if not quiet:
                    raise
                failed = type(exc).__name__
    finally:
        idan_common.PlayStream = play_stream
    if held is not None:
        return _idanplus_send_live(recorder, held, path, raw, deps, handle, built, failed,
                                   xbmc, xbmcgui, xbmcplugin)
    if shown is None:
        stamp(xbmcgui)
    try:
        new = recorder.snapshot(deps)
        if new is not None:
            new.update(key=raw, sig=None, expires=None)
            prev = read(path, raw)
            # The same row asked twice (Kodi loads the home twice after a
            # profile login): the first rebuild already refreshed the rows.
            done = (shown is not None and prev is not None and
                    prev.get('created', 0) > shown.get('created', 0) and _same(prev, new))
            save(path, new)
            saved_at = time.time()          # the refresh must come after the file is in place
            if shown is not None and not done and not _same(new, shown):
                how = _refresh_widgets(xbmc, saved_at, word=False)
                xbmc.log('[POV IL snapshot] changed idanplus refresh=%s' % how, xbmc.LOGINFO)
        elif recorder.state['unsupported']:
            xbmc.log('[POV IL snapshot] idanplus not saved: %s' % recorder.state['unsupported'][:80],
                     xbmc.LOGINFO)
    except Exception:
        pass
    return True


def _idanplus_send_live(recorder, held, path, raw, deps, handle, built, failed,
                        xbmc, xbmcgui, xbmcplugin):
    """A stale live row was just built off screen: send the new list, or the
    last copy when the build failed or came out empty, and save the new one.
    No other row is asked again.  Always answers the request."""
    new = None
    try:
        new = recorder.snapshot(deps)
        if new is not None:
            new.update(key=raw, sig=None, expires=None)
    except Exception:
        new = None
    why = ''
    if new is None:
        # Why the new list cannot be used: the line a field log needs.
        why = failed or recorder.state.get('unsupported') or (
            'empty' if not recorder.items else 'not recorded')
    sent, count, send_error = None, 0, ''
    for name, record in (('new', new), ('last copy', held)):
        if record is None:
            continue
        try:
            count = replay(record, handle, None, xbmc, xbmcgui, xbmcplugin, widget=True)
            sent = name
            break
        except BadRecord:
            continue                  # nothing was sent: try the other one
        except Exception as exc:
            # Part of the list may have reached Kodi; the request is ended
            # as failed below and this record is not kept.
            send_error = '%s: %s' % (name, type(exc).__name__)
            break
    if sent is None:
        try:
            xbmcplugin.endOfDirectory(handle, False)
        except Exception:
            pass
    stamp(xbmcgui)
    if sent == 'new':
        try:
            save(path, new)
        except Exception:
            pass
    else:
        try:
            xbmcgui.Window(10000).setProperty(
                LIVE_FAILED_PROPERTY + os.path.basename(path), repr(time.time()))
        except Exception:
            pass
    xbmc.log('[POV IL snapshot] built idanplus live items=%d ms=%d sent=%s%s%s' % (
        count, round((time.perf_counter() - built) * 1000), sent or 'nothing',
        (' (new list: %s)' % str(why)[:80]) if why else '',
        (' (send failed, %s)' % send_error) if send_error else ''), xbmc.LOGINFO)
    return True


# Built ahead of a first visit: POV's catalogue lists (not personal ones,
# searches or episode lists), at most this many children per menu.
PREBUILD_PER_MENU = 40
PREBUILD_IDLE_S = 15
# Targets tried this session (argv2 + screen -> time). A list that saves
# nothing (empty, an expired account, offline) must not be requested again on
# every idle poll and hold up the others.
_TRIED = {}
PREBUILD_RETRY_S = 3600
HOME_LABELS = {'Container.PluginName': '', 'Container.FolderPath': ''}
_SKIN_URLS = {}


def _children(snap):
    """Folder entries of a saved list: (argv0, argv2) of each."""
    out = []
    for name, args, _kwargs in snap.get('calls', ()):
        rows = args[0] if name == 'addDirectoryItems' else ([[args[0], None, args[2]]]
                                                              if name == 'addDirectoryItem' and len(args) > 2 else [])
        for url, _index, folder in rows:
            if folder and isinstance(url, str) and url.startswith('plugin://plugin.video.pov/?'):
                out.append(('plugin://plugin.video.pov/', url[len('plugin://plugin.video.pov/'):]))
    return out


def _prebuild_eligible(argv2):
    # Episode lists (next/in-progress) are left out: they follow the date and
    # every watch, and Kodi stalled fetching them over JSON-RPC in QA.
    params = _query([None, None, argv2])
    if not params or not eligible(params):
        return False
    return params.get('mode') in NAVIGATOR_MODES or params.get('mode') in ('build_movie_list', 'build_tvshow_list')


def skin_targets(skin_dir):
    """POV lists the active skin opens from its home screen (rows and tiles),
    read once per skin version from its XML."""
    import re
    try:
        stamp = os.path.getmtime(os.path.join(skin_dir, 'addon.xml'))
    except OSError:
        return []
    cached = _SKIN_URLS.get(skin_dir)
    if cached and cached[0] == stamp:
        return cached[1]
    found = []
    pattern = re.compile(r'plugin://plugin\.video\.pov/(\?[^"<\s,)]+)')
    for root, _dirs, files in os.walk(skin_dir):
        for name in files:
            if not name.endswith('.xml'):
                continue
            try:
                with open(os.path.join(root, name), encoding='utf-8', errors='replace') as fh:
                    text = fh.read()
            except OSError:
                continue
            # the rows of the viewer's own saved titles carry a refresh token
            # (Onyx): at start it is empty, and so is the address asked then
            for argv2 in pattern.findall(text.replace(LISTS_TOKEN, '').replace(PLAY_TOKEN, '').replace(ROWS_TOKEN, '')):
                argv2 = argv2.replace('&amp;', '&')
                if '$' not in argv2 and '[' not in argv2 and argv2 not in found:
                    found.append(argv2)
    _SKIN_URLS[skin_dir] = (stamp, found)
    return found


def prebuild_targets(profile, versions, limit=PREBUILD_PER_MENU, skin_dir=None):
    """Lists with no saved copy yet, each with the screen it would be opened
    from: the skin's home rows and tiles (the home screen), and the entries
    of saved POV menus (the menu itself, in the Videos window)."""
    import ast
    folder = _store_dir(profile)
    try:
        names = [n for n in os.listdir(folder) if n.endswith(SUFFIX)]
    except OSError:
        names = []
    index = os.path.join(folder, MENUS_INDEX)
    if names and not os.path.exists(index):
        # Records saved before the index existed: find the menus once.
        found = []
        for name in names:
            try:
                with open(os.path.join(folder, name), 'rb') as fh:
                    data = fh.read()
                snap = marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)
                if (_query([None, None, ast.literal_eval(snap['key'])[2]]) or {}).get(
                        'mode', '').startswith('navigator.'):
                    found.append(name)
            except Exception:
                continue
        try:
            with open(index, 'w', encoding='utf-8') as fh:
                fh.write(''.join(n + '\n' for n in found))
        except OSError:
            pass
    try:
        with open(index, 'r', encoding='utf-8') as fh:
            menus = sorted(set(fh.read().split()) & set(names))
    except OSError:
        menus = []
    targets, seen = [], set()
    # The skin's own home rows and tiles, opened from the home screen.
    for argv2 in (skin_targets(skin_dir) if skin_dir else [])[:60]:
        if not _prebuild_eligible(argv2) or ('', argv2) in seen:
            continue
        seen.add(('', argv2))
        child, _raw = _path(profile, ['plugin://plugin.video.pov/', '0', argv2], versions,
                            _context(HOME_LABELS, _query([None, None, argv2]) or {}))
        if not os.path.exists(child):
            targets.append(('plugin://plugin.video.pov/' + argv2, argv2, dict(HOME_LABELS)))
    for name in menus:
        path = os.path.join(folder, name)
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
            snap = marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)
            key = ast.literal_eval(snap['key'])
        except Exception:
            continue
        parent_argv2 = key[2]
        if not (_query([None, None, parent_argv2]) or {}).get('mode', '').startswith('navigator.'):
            continue
        parent = key[1] + parent_argv2
        for argv0, argv2 in _children(snap)[:limit]:
            if (argv0, argv2, parent) in seen or not _prebuild_eligible(argv2):
                continue
            seen.add((argv0, argv2, parent))
            labels = {'Container.PluginName': 'plugin.video.pov', 'Container.FolderPath': parent}
            child, _raw = _path(profile, [argv0, '0', argv2], versions,
                                _context(labels, _query([None, None, argv2]) or {}))
            if not os.path.exists(child):
                targets.append((argv0 + argv2, argv2, labels))
    return targets, len(names)


def resign(profile, limit=40, budget_s=3.0, stop=lambda: False):
    """Records whose dependency files were written since they were checked
    (Trakt syncs, POV's caches, settings saved on exit) pay the content check
    on their next visit -- half a second each for the first home rows on a
    phone at start-up. While Kodi is idle, check them now and record the new
    file times when nothing really changed. Returns how many were updated."""
    import ast
    folder = _store_dir(profile)
    try:
        names = sorted((n for n in os.listdir(folder) if n.endswith(SUFFIX)),
                       key=lambda n: os.path.getmtime(os.path.join(folder, n)), reverse=True)[:limit]
    except OSError:
        return 0
    started, done = time.time(), 0
    for name in names:
        if time.time() - started > budget_s or stop():
            break
        path = os.path.join(folder, name)
        try:
            with open(path, 'rb') as fh:
                data = fh.read()
            snap = marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)
            if snap.get('format') != FORMAT or 'deps' not in snap:
                continue
            if proven(snap, _stat_sig(profile)):
                continue
            params = _query([None, None, ast.literal_eval(snap['key'])[2]]) or {}
            deps, sig = _settled_sig(profile, lambda: _deps(profile, params))
            if sig is not None and _trusted(deps) and deps == snap['deps']:
                snap['sig'], snap['expires'] = sig, _expiry(deps)
                save(path, snap)
                done += 1
        except Exception:
            continue
    return done


def prebuild_tick(xbmc, budget=1):
    """From the Wizard's idle loop: build up to `budget` lists ahead of their
    first visit, while Kodi is idle (no video, no key press for a while).
    Returns how many were requested."""
    try:
        import xbmcaddon, xbmcgui, xbmcvfs
        if (xbmc.Player().isPlayingVideo() or xbmc.getGlobalIdleTime() < PREBUILD_IDLE_S
                or os.path.exists(xbmcvfs.translatePath(KILL_SWITCH)) or not _adult_profile()):
            return 0
        win, monitor = xbmcgui.Window(10000), xbmc.Monitor()
        def stop():
            # An update is going in: Kodi waits for whoever it stops, and would not begin with a list before that one is gone
            return bool(win.getProperty('povil.live.on')) or monitor.abortRequested()
        if stop():
            return 0
        profile = _profile_dir(xbmcvfs)
        if time.time() >= _float(win.getProperty(PREBUILD_PROPERTY + '.signed')):
            # Re-check saved lists whose files changed since (a sync, a cache
            # write), so the next start shows them by file times alone.
            win.setProperty(PREBUILD_PROPERTY + '.signed', repr(time.time() + 600))
            resign(profile, stop=stop)
        if time.time() < _float(win.getProperty(PREBUILD_PROPERTY + '.next')):
            return 0              # nothing was left to build a few minutes ago
        targets, count = prebuild_targets(profile, _versions(xbmcaddon),
                                          skin_dir=xbmcvfs.translatePath('special://skin/'))
        if count >= PREBUILD_MAX_FILES or not targets:
            win.setProperty(PREBUILD_PROPERTY + '.next', repr(time.time() + 600))
            return 0
        done = 0
        now = time.time()
        fresh_targets = [t for t in targets
                         if now - _TRIED.get((t[1], t[2]['Container.FolderPath']), 0) > PREBUILD_RETRY_S]
        if not fresh_targets:
            win.setProperty(PREBUILD_PROPERTY + '.next', repr(time.time() + 600))
            return 0
        for url, argv2, labels in fresh_targets[:budget]:
            if stop():
                break
            _TRIED[(argv2, labels['Container.FolderPath'])] = time.time()
            win.setProperty(PREBUILD_PROPERTY, '\x1f'.join((
                repr(time.time() + 30), argv2, labels['Container.PluginName'],
                labels['Container.FolderPath'])))
            try:
                xbmc.executeJSONRPC('{"jsonrpc": "2.0", "id": 1, "method": "Files.GetDirectory", '
                                    '"params": {"directory": %s, "media": "files"}}' % _json_string(url))
            finally:
                win.clearProperty(PREBUILD_PROPERTY)
            done += 1
            xbmc.log('[POV IL snapshot] prebuilt %s' % (_query([None, None, argv2]) or {}).get('mode'),
                     xbmc.LOGINFO)
        return done
    except Exception as exc:
        try:
            xbmc.log('[POV IL snapshot] prebuild skipped: %s' % type(exc).__name__, xbmc.LOGWARNING)
        except Exception:
            pass
        return 0


def _float(text):
    try:
        return float(text or 0)
    except ValueError:
        return 0.0


def _json_string(text):
    import json
    return json.dumps(text)


# ---------------------------------------- the row of the next episodes --
class Titles(object):
    """The titles of the row's last copy that POV would build the same way now (pov_widget_budget takes them over and has
    POV build the others). After an episode, or a sync that brought one, a single title is new; building all 40 took 2-20 s
    on viewers' streamers, seven times as long as showing them (Dec 2026)."""

    def __init__(self, recorder, snap, deps):
        self.recorder, self.rows, self.taken, self.created = recorder, {}, 0, 0
        try:
            if snap['day'] == _today() and all(snap['deps'][name] == deps[name] for name in HASHED_FILES
                                               if not name.startswith('povil_dropped')):
                from pov_next_known import _offers
                self.created = snap['created']
                self.rows = {_offers(url): (url, snap['items'][index], folder) for name, args, _ in snap['calls']
                             if name == 'addDirectoryItems' for url, index, folder in args[0]}
        except (KeyError, IndexError, TypeError, ValueError):
            pass

    def take(self, offer, played, never, second, percent):
        """(address, title, folder) of this (show, season, episode), as watched last at `played` and stopped at this second
        and percent (watched_cache.get_resumetime); None: POV builds it."""
        import xbmc, xbmcgui
        from pov_next_known import PLAYED
        url, ops, folder = self.rows.get(offer, ('', (), False))
        same, now, begun = False, [], bool(float(second) or float(percent))
        for op in ops:
            kind, name, args = op[:3]
            if name == 'setResumePoint':
                if args[0] != (float(second) or float(percent) * args[1] / 100):      # (as set_resumetime has it)
                    return None
                begun = False
            if name == 'setProperty' and args[:1] == [PLAYED]:
                continue                # where the last row put it
            if name == 'setProperties' and PLAYED in args[0]:
                # (a show that was never watched is written in another colour)
                if args[0].get('watchedprogress') != percent or (args[0][PLAYED] == never) != (played == never):
                    return None
                same, op = True, [kind, name, [dict(args[0], **{PLAYED: played})], op[3]]
            now.append(op)
        if begun or not same:
            return None
        tile = _RecItem(_build(now, xbmc, xbmcgui), self.recorder.state)
        tile._ops = now
        self.taken += 1
        return url, tile, folder


TITLES = []             # those of the row this script builds


# The rows of what is being watched, as the skin asks for them, with the day they were asked for last. When what they are
# made of has changed and nobody has them on the screen, the keeper of POV's service has them built (pov_watch_sync): the
# tab "continue" opened on an empty row for as long as POV needed, whenever something had been watched since.
GOING_ON = '_going_on.txt'
GOING_ON_DAYS, GOING_ON_ROWS = 14, 8


def _going_on(folder):
    """{query: day}"""
    try:
        with open(os.path.join(folder, GOING_ON), encoding='utf-8') as source:
            return {line[11:]: line[:10] for line in source.read().split('\n') if line[10:11] == ' '}
    except (OSError, ValueError):
        return {}


def _note_row(folder, query):
    rows = _going_on(folder)
    if rows.get(query) == _today():
        return
    rows.pop(query, None)
    newest = sorted([(query, _today())] + list(rows.items()), key=lambda row: row[1], reverse=True)[:GOING_ON_ROWS]
    try:
        with open(os.path.join(folder, GOING_ON), 'w', encoding='utf-8') as out:
            out.write('\n'.join('%s %s' % (day, row) for row, day in newest))
    except OSError:
        pass


def outdated(profile, versions):
    """{query: what it would be made of} for the home's rows of what is being watched whose copy is not what the history
    says now."""
    out, oldest = {}, time.strftime('%Y-%m-%d', time.localtime(time.time() - GOING_ON_DAYS * 86400))
    for query, day in _going_on(_store_dir(profile)).items():
        if day < oldest:
            continue
        path, raw = _path(profile, ['plugin://plugin.video.pov/', '', query], versions, [True, ''])
        snap, deps = read(path, raw), _deps(profile, _query(['', '', query]) or {})
        if _trusted(deps) and (snap is None or snap.get('deps') != deps or snap.get('day') != _today()):
            out[query] = _today() + _crc(repr(sorted(deps.items())).encode('utf-8'))
    return out


def wrap(original, native):
    """routing(sys_obj) that serves saved lists; install() order: before the
    latency wrapper, so timing lines also measure replays."""
    if getattr(original, '_povil_snapshot', False):
        return original

    def routing(sys_obj):
        try:
            return answer(sys_obj)
        finally:
            _let_go()
            del TITLES[:]

    def answer(sys_obj):
        try:
            import xbmc, xbmcgui, xbmcplugin, xbmcvfs, xbmcaddon
            ku = native['kodi_utils']
            argv = list(sys_obj.argv)
            params = ku.parsed_query(argv[2]) if len(argv) > 2 else {}
            handle = int(argv[1]) if len(argv) > 1 else -1
        except Exception:
            return original(sys_obj)
        ahead = handle < 0 and AHEAD in params       # nobody waits for it: it is built, and only saved
        if (handle < 0 and not ahead or not eligible(params) or os.path.exists(xbmcvfs.translatePath(KILL_SWITCH))
                or not _adult_profile()):
            return None if ahead else original(sys_obj)
        if ahead and params[AHEAD] == 'look':
            try:
                import pov_next_known
                pov_next_known.look(xbmc)
            except Exception as exc:
                xbmc.log('[POV IL next] nothing looked at: %s: %s' % (type(exc).__name__, exc), xbmc.LOGWARNING)
            return None
        early = EARLY.pop(handle, None)
        # the copy on screen is being rebuilt because the viewer's own state
        # changed just now (not because it is old)
        watch_stale = bool(early and early[2])
        try:
            profile = _profile_dir(xbmcvfs)
            personal = _personal(params)
            # After serve_early() the copy is on screen and the labels show
            # it, so the rebuild uses what was read before it was shown.
            labels = early[1] if early else dict(HOME_LABELS) if ahead else _labels(xbmc, argv, consume=True)
            context = _context(labels, params)
            deps = _deps(profile, params)
            path, raw = _path(profile, argv, _versions(xbmcaddon), context)
            if ahead and not _claim(path, AT_ONCE):
                return None
            snap, age = (None, None) if early or ahead else load(path, raw, deps)
            old = read(path, raw) if snap is None and not early else None
            if snap is None and not early and not ahead and _trusted(deps):
                # Only the watch state changed (an episode was just watched and
                # Kodi returns to this list): show the saved copy at once and
                # rebuild it right after -- it refreshes in place.
                old_age = _age(old, time.time()) if old is not None else None
                if old_age is not None and _watch_only_change(old.get('deps'), deps):
                    snap, age, watch_stale = old, old_age, True
                elif _built_by_another(path, xbmc):
                    deps = _deps(profile, params)
                    snap, age = load(path, raw, deps)
        except Exception:
            snap, age, path, context, labels, old = None, None, None, None, None, None
            if ahead:
                return None
        shadow = ahead
        shown = None
        if early is not None:
            if not path:
                return None    # shown already and nothing to rebuild with
            shadow = True      # serve_early() showed the old copy; only rebuild
            shown = early[0]
        elif snap is not None:
            started = time.perf_counter()
            marks = []
            try:
                marks = _pending_marks(xbmcgui.Window(10000))
                if marks:
                    snap = _marked(snap, marks, xbmcgui.Window(10000))
            except Exception:
                pass
            try:
                count = replay(snap, handle, ku, xbmc, xbmcgui, xbmcplugin, widget=context[0])
            except BadRecord:
                _discard(path, xbmc)
                snap = count = None   # nothing sent: build it as usual
            except Exception as exc:
                # A partial replay already talked to Kodi for this handle;
                # drop the record and let Kodi's next request build it fresh.
                try:
                    os.remove(path)
                except OSError:
                    pass
                xbmc.log('[POV IL snapshot] replay failed: %s' % type(exc).__name__, xbmc.LOGWARNING)
                return None
            if snap is not None:
                stale = watch_stale or _stale(snap, age, personal)
                stamp(xbmcgui)
                xbmc.log('[POV IL snapshot] hit mode=%s items=%d age_s=%d ms=%d%s' % (
                    params.get('mode'), count, age, round((time.perf_counter() - started) * 1000),
                    ' (refreshing)' if stale else ''), xbmc.LOGINFO)
                if not stale or not (_claim(path) or watch_stale):
                    return None
                if not _wait_rows_quiet(xbmc, quiet=0.0 if (marks and watch_stale) else 1.5):
                    return None
                shadow = True      # shown already; rebuild today's list
                shown = snap
        recorder = Recorder(ku, xbmcplugin, xbmcgui, handle, shadow=shadow, labels=labels)
        awaited = bool(path and context[0] and deps.get('continuation') and not shadow)
        if path and shown is None and params.get('mode') == 'build_next_episode':
            TITLES[:] = [Titles(recorder, old, deps)]
        with recorder:
            try:
                result = original(sys_obj)
            except Exception:
                if awaited:
                    _stands_empty(xbmcgui)
                if not shadow:
                    raise
                result = None
        if awaited and _ended_empty(recorder):
            _stands_empty(xbmcgui)
        if not shadow:
            stamp(xbmcgui)
        if params.get('mode') == 'navigator.main' and getattr(sys.modules.get('pov_nav_read_fix'), 'temporary', False):
            return result
        try:
            # Taken after the build: POV writes its own caches while building.
            new = None
            if path:
                deps, sig = _settled_sig(profile, lambda: _deps(profile, params))
                new = recorder.snapshot(deps)
                if new is not None:
                    new.update(key=raw, sig=sig, expires=_expiry(deps),
                               menu=(params.get('mode') or '').startswith('navigator.'))
                    if TITLES and TITLES[0].taken:
                        new['created'] = TITLES[0].created      # as old as the oldest title in it
            if new is not None:
                prev = read(path, raw)
                # Another request may have rebuilt (and refreshed) this list
                # meanwhile -- e.g. a home row asked for twice at start-up.
                done = (shown is not None and isinstance(prev, dict) and
                        prev.get('created', 0) > shown.get('created', 0) and _same(prev, new))
                save(path, new)
                saved_at = time.time()      # the refresh must come after the file is in place
                _let_go()
                if context[0] and not ahead and deps.get('continuation'):
                    _note_row(_store_dir(profile), _asked(argv))
                if ahead:
                    # What the viewer's own doing changed has asked the rows on the screen again already; a new day, or an
                    # episode that came out, has not.
                    news = old is not None and (old.get('day') != new['day'] or
                                                old.get('deps', {}).get(NEXT_FRONT) != deps.get(NEXT_FRONT))
                    how = _refresh_widgets(xbmc, saved_at) if news and not _same(new, old) else 'none'
                    xbmc.log('[POV IL snapshot] ahead mode=%s items=%d taken=%d refresh=%s' % (
                        params.get('mode'), len(new['items']), TITLES[0].taken if TITLES else 0, how), xbmc.LOGINFO)
                elif shown is not None and not done and not _same(new, shown):
                    how = _refresh_shown(xbmc, argv, context, saved_at, _store_dir(profile))
                    xbmc.log('[POV IL snapshot] changed mode=%s refresh=%s' % (params.get('mode'), how), xbmc.LOGINFO)
            elif recorder.state['unsupported']:
                xbmc.log('[POV IL snapshot] not saved: %s' % recorder.state['unsupported'][:80], xbmc.LOGINFO)
            elif path and _ended_empty(recorder) and (shown is None or watch_stale) and not ahead:
                # The list is empty now, and an empty list is never saved: the
                # copy saved before would stay, and come back -- at once when
                # it was shown first and rebuilt behind (a watch-state change:
                # the last in-progress title was finished), later when the
                # marks it was saved under return (the only title of an account
                # list was removed and its cache refilled). Field report, Nov
                # 2026: "removing a favourite leaves it in the favourites". A
                # copy rebuilt only because it is old keeps its file: an empty
                # answer may then be a service that did not answer.
                try:
                    os.remove(path)
                    removed = True
                except OSError:
                    removed = False
                how = _refresh_shown(xbmc, argv, context, time.time()) if shown is not None else 'none'
                xbmc.log('[POV IL snapshot] empty now mode=%s saved copy %s refresh=%s' % (
                    params.get('mode'), 'removed' if removed else 'absent', how), xbmc.LOGINFO)
        except Exception:
            pass
        return result
    routing._povil_snapshot = True
    return routing
