"""Totals for the active profile. Read local lists, never start a provider sync.

Outside a personal menu the display path is idle. A missing cache entry, a partial
response, and a verified empty list are three different states. Only the last is 0.
"""
import os
from _thread import _local as _thread_local

TOTAL = 'povil.saved'
_LOCAL = {'favorites_movies': 'movie', 'favorites_tvshows': 'tvshow'}
_TRAKT = ('trakt_favorites', 'trakt_collection', 'trakt_watchlist')
_MDB = ('mdblist_watchlist', 'mdblist_collection')
_FOLDERS = {'getFavouritesMovies': 'movies', 'getFavouritesTVShows': 'tvshows',
            'getFavouritesEpisodes': 'episode'}
_POV_MENUS = ('navigator.favorites', 'navigator.trakt_favorites', 'navigator.trakt_collections',
              'navigator.trakt_watchlists', 'navigator.my_content')
_UM_MENUS = ('favouriteNavigator', 'movieNavigator', 'tvNavigator', 'mymovieNavigator',
             'mytvNavigator', 'mymovieliteNavigator', 'mytvliteNavigator', 'mymovies_traktNavigator',
             'mytvshows_traktNavigator', 'mymovies_mdblistNavigator', 'mytvshows_mdblistNavigator')
_REQUEST = _thread_local()


def _scope(service):
    # Same local cache lifetime as the provider. No account names or tokens in labels or logs.
    import hashlib
    import sys
    setting = 'trakt_user' if service == 'trakt' else 'mdblist.token'
    # Snapshot replay can open a menu without loading POV's Python stack.
    # Read only this setting in that case. Native requests retain POV's
    # own in-memory settings view for the current response.
    provider = sys.modules.get('modules.kodi_utils')
    if provider is None:
        import xbmcaddon
        value = xbmcaddon.Addon('plugin.video.pov').getSetting(setting)
    else:
        value = provider.get_setting(setting, '')
    return hashlib.sha256(value.encode('utf8')).hexdigest() if value else None


def start_trakt_list():
    _REQUEST.trakt = None


def trakt_page(path, headers, rows):
    """Called on POV's own first-page response, on the same thread as cache_trakt_object."""
    parts = path.split('/')
    if len(parts) != 5 or parts[1:3] != ['users', 'me']:
        return
    action = 'trakt_' + parts[3]
    media = {'movies': 'movie', 'shows': 'tvshow'}.get(parts[4])
    if action not in _TRAKT or not media:
        return
    _REQUEST.trakt = None
    total = int(headers.get('X-Pagination-Item-Count', -1))
    pages = int(headers.get('X-Pagination-Page-Count', -1))
    if (isinstance(rows, list) and int(headers.get('X-Pagination-Page', 1)) == 1
            and pages >= 0 and total >= len(rows) and (total == len(rows) if pages <= 1 else total > len(rows))):
        key = action + '_' + media
        _REQUEST.trakt = (key, total, _scope('trakt'))
        # The host deliberately never persists an empty Trakt response. Only
        # use a confirmed zero for this directory, including a merged request.
        if not total and pages <= 1:
            import xbmcplugin
            state = getattr(xbmcplugin, '_povil_rtl_state', {})
            state.setdefault('verified_empty', set()).add((key, _REQUEST.trakt[2]))


def _save(cur, service, key, scope, counts):
    # A small companion to the existing cache row, written on the same connection.
    # JOIN with the original rowid: deletion/replacement invalidates the count as well.
    if not scope or not counts:
        return
    import json
    table = service + '_data'
    cur.execute('INSERT OR REPLACE INTO ' + table +
                " (id,data) SELECT ?,CAST(rowid AS TEXT)||':'||? FROM " + table + " WHERE id=?",
                ('povil_total_' + key, json.dumps([scope, counts]), key))


def remember_trakt(cur, key, result):
    proof = getattr(_REQUEST, 'trakt', None)
    _REQUEST.trakt = None
    if key not in {action + '_' + kind for action in _TRAKT for kind in ('movie', 'tvshow')}:
        return
    if not proof or proof[0] != key or not isinstance(result, list) or proof[1] != len(result):
        cur.execute('DELETE FROM trakt_data WHERE id=?', ('povil_total_' + key,))
        return
    _save(cur, 'trakt', key, proof[2], {key.rsplit('_', 1)[1]: len(result)})


def _mdb_totals(key, data):
    if key == 'mdbl_collection':
        if not any(isinstance(data.get(bucket), list) for bucket in ('movies', 'shows', 'seasons', 'episodes')):
            return {}
        from pov_mdblist_patch_logic import collection_items
        return {kind: len(collection_items(data, kind)) for kind in ('movie', 'tvshow')}
    return {kind: len({str(row['id']) for row in data[field] if row.get('id')})
            for kind, field in (('movie', 'movies'), ('tvshow', 'shows'))
            if isinstance(data.get(field), list)}


def remember_mdbl(cur, key, result, epoch):
    if key in ('mdbl_watchlist', 'mdbl_collection') and isinstance(result, dict):
        _save(cur, 'mdbl', key, epoch, _mdb_totals(key, result))


def _cached(db, service, keys):
    scope = _scope(service)
    if not scope:
        return {}
    if service == 'mdbl':
        scope = 'v3:' + scope
        row = db.execute("SELECT data FROM mdbl_data WHERE id='povil_mdbl_cache_epoch'").fetchone()
        if not row or row[0] != scope:
            return {}
    import json
    table = service + '_data'
    out = {}
    for key in keys:
        row = db.execute("SELECT a.rowid, b.data FROM " + table + " a LEFT JOIN " + table +
                         " b ON b.id=? WHERE a.id=?", ('povil_total_' + key, key)).fetchone()
        if not row:
            if service == 'trakt':
                import xbmcplugin
                state = getattr(xbmcplugin, '_povil_rtl_state', {})
                if (key, scope) in state.get('verified_empty', ()):
                    out[key] = {key.rsplit('_', 1)[1]: 0}
            continue
        if row[1]:
            rid, raw = row[1].split(':', 1)
            owner, counts = json.loads(raw)
            if str(row[0]) == rid and owner == scope and isinstance(counts, dict):
                out[key] = counts
        elif service == 'mdbl':
            # Existing v3 entries were already checked page by page. Avoid decoding large lists on menu open.
            raw = db.execute('SELECT data FROM mdbl_data WHERE id=? AND length(CAST(data AS BLOB))<=262144',
                             (key,)).fetchone()
            if raw:
                out[key] = _mdb_totals(key, json.loads(raw[0]))
    return out


def _read(path, fn):
    if not os.path.isfile(path):
        return {}
    # Kodi may start a fresh interpreter for each menu. Use the native
    # connector for these scalar queries, without importing pathlib or DB-API
    # date converters. Escape reserved characters before adding mode=ro.
    try:
        from _sqlite3 import connect
    except ImportError:
        from sqlite3 import connect
    filename = os.path.abspath(path).replace(os.sep, '/')
    if filename.startswith('//'):
        return {}
    escaped = filename.lstrip('/').replace('%', '%25').replace('?', '%3F').replace('#', '%23')
    uri = 'file:/' + escaped + '?mode=ro'
    db = connect(uri, uri=True, timeout=0)
    try:
        db.execute('BEGIN')
        return fn(db)
    finally:
        db.close()


def _local(db):
    return dict(db.execute("SELECT db_type,count(*) FROM favorites WHERE db_type IN ('movie','tvshow') GROUP BY db_type"))


def _umbrella(db, keys, synced):
    # Only count the plugin's own stored titles. No evaluation of the serialized metadata.
    available = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if synced and 'service' not in available:
        return {}
    out = {}
    for table in keys:
        if table not in available:
            continue
        if synced:
            stamp = 'last_watchlisted_at' if table.endswith('_watchlist') else 'last_collected_at'
            if not db.execute("SELECT 1 FROM service WHERE setting=? AND value NOT IN ('','0')", (stamp,)).fetchone():
                continue
        out[table] = db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
    return out


def route(addon, params):
    action = params.get('action', '')
    if addon == 'pov':
        kind = {'build_movie_list': 'movie', 'build_tvshow_list': 'tvshow'}.get(params.get('mode'))
        if not kind:
            return
        if _LOCAL.get(action) == kind:
            return 'pov', kind, kind
        if action in _TRAKT:
            return 'trakt', action + '_' + kind, kind
        if action in _MDB:
            return 'mdbl', action.replace('mdblist_', 'mdbl_'), kind
    elif addon == 'umbrella':
        if action in _FOLDERS:
            return 'umbrella', _FOLDERS[action], ''
        path = params.get('url', '').split('?')[0]
        if action in ('movies', 'tvshows') and path in ('traktcollection', 'traktwatchlist'):
            return 'traktSync', ('movies_' if action == 'movies' else 'shows_') + path[5:], ''
        for suffix, prefix in (('Movies', 'movies_'), ('TVShows', 'shows_')):
            if action in ('mdbUserWatchList' + suffix, 'mdbUserCollection' + suffix):
                return 'mdbSync', prefix + ('watchlist' if 'WatchList' in action else 'collection'), ''


def _totals(addon, requested):
    import xbmcvfs
    base = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.' + addon + '/')
    out = {}
    for service in {k[0] for k in requested}:
        keys = {k[1] for k in requested if k[0] == service}
        try:
            if service == 'pov':
                path = os.path.join(base, 'watched.db')
                if not os.path.isfile(path):
                    continue
                found = _read(path, _local)
                results = {k: found.get(k, 0) for k in keys}
            elif service in ('trakt', 'mdbl'):
                results = _read(os.path.join(base, service + 'cache.db'), lambda db: _cached(db, service, keys))
            else:
                name = 'favourites' if service == 'umbrella' else service
                results = _read(os.path.join(base, name + '.db'),
                                lambda db: _umbrella(db, keys, service != 'umbrella'))
            for ref in requested:
                if ref[0] != service:
                    continue
                n = results.get(ref[1])
                if isinstance(n, dict):
                    n = n.get(ref[2])
                if type(n) is int and n >= 0:
                    out[ref] = n
        except Exception:
            continue  # unavailable/locked is not an empty list
    return out


def _params(query):
    # The host uses ASCII action and mode names. Do not decode translated
    # titles, artwork or metadata to read just these routing fields.
    fields = {}
    for pair in query.lstrip('?').split('&'):
        key, sep, value = pair.partition('=')
        if key not in ('mode', 'action', 'url') or not sep:
            continue
        if key in fields:
            return {}
        if '%' in value or '+' in value:
            from urllib.parse import unquote_plus
            value = unquote_plus(value)
        fields[key] = value
    return fields


def _restricted():
    import sys
    import xbmcvfs
    if "profile_age_guard" in sys.modules:
        import profile_age_guard
        return profile_age_guard.active_policy() is not None
    profile = xbmcvfs.translatePath('special://profile/')
    if profile and profile == xbmcvfs.translatePath('special://masterprofile/'):
        # Equivalent to profile_age_guard's master fast path. Check the
        # live child flag on every call, including reused interpreters.
        import xbmc
        return (xbmc.getCondVisibility('Skin.HasSetting(POVILChild)') or
                os.path.isfile(os.path.join(profile, 'povil.child-profile')))
    import profile_age_guard
    return profile_age_guard.active_policy() is not None


def decorate(plugin, handle, addon, query, items):
    params = _params(query)
    menu = (params.get('mode') in _POV_MENUS if addon == 'pov' else params.get('action') in _UM_MENUS)
    own = route(addon, params)
    if not menu and not own:
        return
    if _restricted():
        return
    matched = []
    if menu:
        for url, item, folder in items:
            if not folder or not isinstance(url, str) or not url.startswith('plugin://plugin.video.' + addon + '/'):
                continue
            ref = route(addon, _params(url.partition('?')[2].partition('#')[0]))
            if ref:
                matched.append((ref, item))
    totals = _totals(addon, {own} if own else {ref for ref, item in matched})
    for ref, item in matched:
        if ref in totals:
            item.setLabel('%s   ·   %s' % (item.getLabel(), totals[ref]))
    if own in totals:
        plugin.setProperty(handle, TOTAL, str(totals[own]))


def merged(media_type, sources, count):
    """Publish only the deduplicated, pre-slice size of a complete merge."""
    import xbmcplugin
    from modules import kodi_utils
    state = getattr(xbmcplugin, '_povil_rtl_state', {})
    if not state.get('active') or _restricted():
        return
    mode = 'build_movie_list' if media_type in ('movie', 'movies') else 'build_tvshow_list'
    refs = {route('pov', {'mode': mode, 'action': action}) for fn, action in sources}
    if None not in refs and refs and len(_totals('pov', refs)) == len(refs):
        xbmcplugin.setProperty(int(kodi_utils.argv1()), TOTAL, str(count))
