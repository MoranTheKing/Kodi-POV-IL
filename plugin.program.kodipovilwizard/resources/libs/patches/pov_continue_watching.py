"""Persistent explicit exclusions and verified, bounded dropped-list reads.

Watched history and bookmarks are never deleted to hide a show. Snapshots
contain only the active account's successfully read dropped list, not history
or credentials; a failed read cannot turn it into an apparently empty list.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time

TTL = 300
READ_BUDGET = 5
_pending = set()
_pending_lock = threading.Lock()


class HiddenUnavailable(Exception):
    def __init__(self, status=0, retry_after=60):
        super().__init__('Dropped list unavailable')
        self.status = status
        self.retry_after = retry_after


class _UnknownHidden(set):
    # A first failed read gives no evidence that any show is allowed back.
    # Existing watched/progress data stays intact and the next read can retry.
    def __contains__(self, item):
        return True


def _id(value):
    if isinstance(value, bool):
        raise ValueError('invalid show id')
    result = int(value)
    if result <= 0 or str(value).strip() != str(result):
        raise ValueError('invalid show id')
    return result


def _identity(provider):
    from modules import kodi_utils
    token = kodi_utils.get_setting(provider + '.token') or ''
    user = kodi_utils.get_setting('trakt_user' if provider == 'trakt' else 'mdblist_user') or ''
    if not token:
        raise HiddenUnavailable(401)
    # Stable named accounts survive OAuth token rotation. Unnamed connections
    # use the token digest, so a different account never inherits exclusions.
    value = provider + '\0' + ('user:' + user.casefold() if user else 'token:' + token)
    return hashlib.sha256(value.encode('utf8')).hexdigest()


def _path(provider):
    from modules import kodi_utils
    return kodi_utils.translate_path(kodi_utils.databases_path + 'povil_dropped_' + provider + '.json')


def _load(path, identity):
    try:
        with open(path, encoding='utf8') as source:
            state = json.load(source)
        if (state.get('version') != 1 or state.get('identity') != identity
                or not isinstance(state.get('items'), list)):
            return {}
        state['items'] = [_id(item) for item in state['items']]
        if type(state.get('complete')) is not bool:
            return {}
        for key in ('checked', 'retry_at'):
            if not isinstance(state.get(key), (int, float)):
                return {}
        return state
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _save(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.dropped-', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as target:
            json.dump(state, target, separators=(',', ':'))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _lock(path, timeout=.1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path + '.lock.db', timeout=timeout)
    try:
        connection.execute('BEGIN IMMEDIATE')
        yield
    finally:
        connection.rollback()
        connection.close()


def _refresh(path, identity, reader, now=None, lock_wait=.1):
    now = time.time() if now is None else now
    try:
        with _lock(path, lock_wait):
            state = _load(path, identity)
            if state.get('retry_at', 0) > now:
                return state
            if state.get('complete') and now - state.get('checked', 0) < TTL:
                return state
            try:
                items = sorted({_id(item) for item in reader()})
                state = dict(version=1, identity=identity, items=items,
                             complete=True, checked=now, retry_at=0)
            except HiddenUnavailable as error:
                state = dict(version=1, identity=identity, items=state.get('items', []),
                             complete=state.get('complete', False), checked=state.get('checked', 0),
                             retry_at=now + max(30, error.retry_after))
            _save(path, state)
            return state
    except (OSError, sqlite3.Error):
        return _load(path, identity)


def snapshot(path, identity, reader, background=True, now=None):
    """Valid empty lists are cached; failed/partial lists never replace them."""
    now = time.time() if now is None else now
    state = _load(path, identity)
    if state.get('complete'):
        if state.get('retry_at', 0) > now or now - state.get('checked', 0) < TTL:
            return set(state['items'])
        if background:
            key = (path, identity)
            with _pending_lock:
                if key not in _pending:
                    _pending.add(key)
                    def run():
                        try:
                            _refresh(path, identity, reader)
                        finally:
                            with _pending_lock:
                                _pending.discard(key)
                    threading.Thread(target=run).start()
            return set(state['items'])
    # If the service is preparing the very first list, reuse its verified
    # result instead of briefly presenting an unknown/empty directory.
    # Warm snapshots above never wait for that cross-interpreter lock.
    state = _refresh(path, identity, reader, now, lock_wait=READ_BUDGET)
    if state.get('complete'):
        return set(state['items'])
    raise HiddenUnavailable(retry_after=max(30, state.get('retry_at', now + 60) - now))


def _retry_after(headers):
    value = headers.get('Retry-After', '60')
    try:
        return max(30, float(value))
    except (ValueError, TypeError):
        try:
            stamp = parsedate_to_datetime(value)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            return max(30, (stamp - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 60


def _read_remote(provider, identity):
    """Use native HTTP types/auth; no automatic 429 retries or Retry-After sleep.

The small dropped-list read has its own client. Other API requests, mutations,
provider adapters, cookies and retry policies remain untouched.
"""
    from modules import kodi_utils
    try:
        # POV 6.10.16 moved session.py into modules/.
        from modules.session import TimeoutSession, HTTPAdapter
    except ImportError:
        from session import TimeoutSession, HTTPAdapter
    from indexers import trakt_api, mdblist_api
    api = trakt_api if provider == 'trakt' else mdblist_api
    client = TimeoutSession()
    client.mount(api.base_url, HTTPAdapter(max_retries=0))
    start = time.monotonic()
    try:
        params = {'limit': 250, 'page': 1} if provider == 'trakt' else {'limit': 1000}
        url = '/users/hidden/dropped?type=show' if provider == 'trakt' else '/sync/dropped'
        ids, cursors, refreshed = set(), set(), False
        while True:
            remaining = READ_BUDGET - (time.monotonic() - start)
            if remaining <= 0:
                raise HiddenUnavailable()
            headers = {'Content-Type': 'application/json'}
            token = kodi_utils.get_setting(provider + '.token') or ''
            values = dict(params)
            if provider == 'trakt':
                headers.update({'trakt-api-key': api.READ_TOKEN, 'trakt-api-version': '2',
                                'Authorization': 'Bearer ' + token})
            elif kodi_utils.get_setting('mdblist.refresh'):
                headers['Authorization'] = 'Bearer ' + token
            else:
                values['apikey'] = token
            try:
                response = client.request('get', api.base_url + url, params=values,
                                          headers=headers, timeout=(min(2, remaining), min(3, remaining)))
            except Exception:
                raise HiddenUnavailable() from None
            if response.status_code == 401 and not refreshed:
                refreshed = True
                before = token
                from pov_mdblist_patch_logic import renew_the_copy, repair_api_key_auth
                if provider == 'trakt':
                    api.trakt_refresh()
                else:
                    remaining = READ_BUDGET - (time.monotonic() - start)
                    repaired = remaining > 0 and repair_api_key_auth(client, (min(2, remaining), min(3, remaining)))
                    if repaired:
                        continue
                    if kodi_utils.get_setting('mdblist.refresh'):
                        api.mdbl_refresh()
                renew_the_copy(kodi_utils)
                if kodi_utils.get_setting(provider + '.token') != before:
                    continue
            if not response.ok:
                raise HiddenUnavailable(response.status_code, _retry_after(response.headers))
            try:
                data = response.json()
                if provider == 'trakt':
                    if not isinstance(data, list):
                        raise ValueError()
                    rows = data
                    pages = int(response.headers['X-Pagination-Page-Count'])
                    empty = params['page'] == 1 and pages == 0 and not rows
                    if (pages < params['page'] and not empty) or pages > 1000:
                        raise ValueError()
                    more = params['page'] < pages
                else:
                    from pov_mdblist_patch_logic import list_response_pagination
                    if isinstance(data, list):
                        if response.headers.get('X-Has-More') not in ('true', 'false'):
                            raise ValueError()
                        data = {'shows': data, 'pagination': {
                            'has_more': response.headers.get('X-Has-More') == 'true',
                            'next_cursor': response.headers.get('X-Next-Cursor')}}
                    data = list_response_pagination(data, response)
                    rows = data['shows']
                    if not isinstance(rows, list):
                        raise ValueError()
                    paging = data['pagination']
                    if 'has_more' in paging:
                        more = paging['has_more']
                        if type(more) is not bool:
                            raise ValueError()
                    elif 'next_cursor' in paging:
                        more = bool(paging['next_cursor'])
                    else:
                        more = paging['total'] != paging.get('offset', 0) + len(rows)
                    cursor = paging.get('next_cursor')
                    if more and (not isinstance(cursor, str) or not cursor or cursor in cursors):
                        raise ValueError()
                    if not more and cursor:
                        raise ValueError()
                for row in rows:
                    ids.add(_id(row['show']['ids']['tmdb']))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                raise HiddenUnavailable() from None
            if not more:
                if _identity(provider) != identity:
                    raise HiddenUnavailable()
                return ids
            if provider == 'trakt':
                params['page'] += 1
            else:
                cursors.add(cursor)
                params['cursor'] = cursor
    finally:
        client.close()


def _notice(provider):
    from modules import kodi_utils
    kodi_utils.logger('continue watching', provider + ' dropped read unavailable; exclusions preserved')
    try:
        import xbmcgui
        window = xbmcgui.Window(10000)
        key = 'povil.dropped.notice.' + provider
        now = time.time()
        if now - float(window.getProperty(key) or '0') < 60:
            return
        window.setProperty(key, str(now))
        kodi_utils.notification('רשימת ההמשך אינה זמינה כרגע. ההסרות שלך נשמרו.')
    except Exception:
        pass


def remote_hidden(provider):
    identity = _identity(provider)
    try:
        def reader():
            try:
                return _read_remote(provider, identity)
            except HiddenUnavailable:
                raise
            except Exception:
                raise HiddenUnavailable() from None
        return snapshot(_path(provider), identity, reader)
    except HiddenUnavailable:
        _notice(provider)
        raise


def prefetch_once(indicator=None):
    """Prepare the small verified exclusion list in POV's service interpreter."""
    from modules import kodi_utils, settings
    indicator = settings.watched_indicators() if indicator is None else indicator
    if indicator not in (1, 2):
        return False
    provider = 'trakt' if indicator == 1 else 'mdblist'
    try:
        profile = kodi_utils.translate_path('special://profile/')
        path, identity = _path(provider), _identity(provider)
        before = _load(path, identity)
        def reader():
            if kodi_utils.translate_path('special://profile/') != profile:
                raise HiddenUnavailable()
            result = _read_remote(provider, identity)
            if kodi_utils.translate_path('special://profile/') != profile:
                raise HiddenUnavailable()
            return result
        state = _refresh(path, identity, reader)
        return bool(state.get('complete') and (not before.get('complete') or
                    state.get('items') != before.get('items')))
    except (HiddenUnavailable, OSError, sqlite3.Error):
        return False


def service_prefetch(monitor):
    """No directory work, history reads, metadata fetches or GUI busy dialog.

    Owned and joined by the existing native service, never a detached Kodi
    interpreter. A profile change or normal exit stops the worker.
    """
    from modules import kodi_utils
    profile = kodi_utils.translate_path('special://profile/')
    while not monitor.abortRequested():
        if kodi_utils.translate_path('special://profile/') != profile:
            return
        try:
            changed = prefetch_once()
            if changed and kodi_utils.translate_path('special://profile/') == profile:
                kodi_utils.widget_refresh()
        except Exception as error:
            kodi_utils.logger('continue watching prefetch', type(error).__name__)
        if monitor.waitForAbort(30):
            return


def invalidate(provider):
    try:
        path, identity = _path(provider), _identity(provider)
        with _lock(path):
            state = _load(path, identity)
            if state:
                state['checked'] = 0
                _save(path, state)
    except (OSError, sqlite3.Error, HiddenUnavailable):
        pass


def dropped_info(native, indicator):
    from indexers.local_api import local_droplist
    hidden = {_id(row['tmdb_id']) for row in local_droplist(None, 'tvshow', 'all')}
    if indicator in (1, 2):
        try:
            hidden.update(remote_hidden('trakt' if indicator == 1 else 'mdblist'))
        except HiddenUnavailable:
            return _UnknownHidden(hidden)
    return hidden


def _note_left_out(what, total, rows, left, hidden, unread=0):
    """One line in the log for each list the filter saw: how many rows came, and which shows the hidden list
    left out. A viewer (Nov 2026) had a saved place in an episode that never showed in "פרקים שהתחלתם",
    and his log could not say whether the show was hidden or the row failed later. TMDb ids only."""
    try:
        import xbmc
        why = 'the hidden list could not be read' if isinstance(hidden, _UnknownHidden) else 'hidden'
        xbmc.log('[POV IL continue] %s: %d row(s), %d kept%s%s' % (
            what, total, rows, (', left out (%s): %s' % (why, ','.join(sorted(left))[:300])) if left else '',
            (', %d without a readable id (kept)' % unread) if unread else ''),
            xbmc.LOGINFO)
    except Exception:
        pass


def _row_tmdb(row):
    """The show's TMDb id in a continue-watching row, in either POV's shape.

    POV 6.12.04 (5 Dec 2026) sends {'id': ...} for next and in-progress episodes and {'id', 'title', 'last_played'}
    for the shows in progress; 6.12.03 sent {'media_ids': {'tmdb': ...}} and the bare id. The filter read only the
    old shape, so on 6.12.04 every row failed to read and was dropped: the continue tab showed films only (a viewer,
    6 Dec 2026: "next_episode_pov: 45 row(s), 0 kept")."""
    if isinstance(row, dict):
        ids = row.get('media_ids')
        if isinstance(ids, dict) and ids.get('tmdb') is not None:
            return _id(ids['tmdb'])
        return _id(row['id'])
    return _id(row)


def _filter_rows(what, source, hidden):
    """Leave out the hidden shows. A row whose id cannot be read stays: POV builds or skips it as it always did,
    and a future shape change can no longer empty the whole row in silence."""
    rows, left, unread = [], set(), 0
    for row in source:
        try:
            tmdb = _row_tmdb(row)
        except (TypeError, ValueError, KeyError, AttributeError):
            unread += 1
            rows.append(row)
            continue
        if tmdb in hidden:
            left.add(str(tmdb))
        else:
            rows.append(row)
    _note_left_out(what, len(source), len(rows), left, hidden, unread)
    return rows


def _favorite_episodes(menu, hidden):
    """Add missing POV shows without changing the user's watched history.

    The history rows include finished shows. Reserve their IDs even when POV
    will find no next episode, so a finale never wraps back to the pilot.
    """
    if isinstance(hidden, _UnknownHidden):
        return
    try:
        from indexers.local_api import local_favorites
        favorites = local_favorites(None, 'tvshow', 'all')
    except Exception:
        return  # a locked/unavailable favorites table must not cost the history
    if not favorites:
        return
    seen = set(hidden)
    # A cloud watchlist can contain the same show as history or local favorites.
    # Keep history in preference to either unstarted entry.
    for row in menu.list:
        if isinstance(row, dict) and row.get('unwatched'):
            continue
        try:
            seen.add(_row_tmdb(row))
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
    resumes = {}
    for mark in (getattr(menu, 'bookmarks', None) or {}).values():
        try:
            if mark[0] != 'episode':
                continue
            key = _id(mark[1])
            season, episode = _id(mark[2]), _id(mark[3])
            stamp = str(mark[6] or '')
            if key not in resumes or stamp > resumes[key][0]:
                resumes[key] = (stamp, season, episode)
        except (IndexError, KeyError, TypeError, ValueError):
            continue

    def starter(key, row):
        if key not in resumes:
            return row
        stamp, season, episode = resumes[key]
        # POV advances the pointer by one, then applies its normal resume data.
        return dict(id=key, media_ids={'tmdb': key}, season=season,
                    episode=episode - 1, last_played=stamp)

    merged = []
    for row in menu.list:
        if isinstance(row, dict) and row.get('unwatched'):
            try:
                key = _row_tmdb(row)
                if key in seen:
                    continue
                seen.add(key)
                row = starter(key, row)
            except (KeyError, ValueError, TypeError, AttributeError):
                pass
        merged.append(row)
    for fav in favorites:
        try:
            key = _id(fav['tmdb_id'])
        except (KeyError, ValueError, TypeError):
            continue
        if key in seen:
            continue
        seen.add(key)
        merged.append(starter(key, dict(id=key, media_ids={'tmdb': key},
                                        season=1, episode=0, unwatched=True)))
    menu.list = merged


def filter_episode_sources(menu):
    # Also cover optional watchlist additions and partially watched bookmarks;
    # the native last-watched query alone cannot filter these extra sources.
    if not (menu.list_type.startswith('next_episode') or menu.list_type == 'in_progress'):
        return
    hidden = dropped_info({}, menu.watched_indicators)
    if menu.list_type == 'next_episode_pov':
        _favorite_episodes(menu, hidden)
    menu.list = _filter_rows(menu.list_type, menu.list, hidden)


def season_mode():
    """POV's route that marks a season: mark_season from POV 6.12.04, mark_as_watched_unwatched_season before."""
    try:
        from caches import watched_cache
        return 'mark_season' if hasattr(watched_cache, 'mark_season') else 'mark_as_watched_unwatched_season'
    except Exception:
        return 'mark_as_watched_unwatched_season'


def append_episode_actions(scope, build_url=None, run_plugin=None):
    menu = scope['self']
    build_url = build_url or scope['build_url']
    run_plugin = run_plugin or scope['run_plugin']
    if int(scope['season'] or 0) > 0 and not scope['unaired']:
        params = dict(mode=season_mode(), action='mark_as_watched',
                      year=scope['year'], tmdb_id=scope['tmdb_id'], tvdb_id=scope['tvdb_id'],
                      season=scope['season'], title=scope['title'])
        scope['cm_append']((menu.cm_sort['mark'] or 1, '[B]סמן את העונה כנצפתה (%s)[/B]' % menu.watched_title,
                            run_plugin % build_url(params)))
    if menu.list_type.startswith('next_episode') or menu.list_type == 'in_progress':
        params = dict(mode='dropped_choice', action='hide', mediatype='tvshow',
                      tmdb_id=scope['tmdb_id'], title=scope['title'])
        # Explicit removal is available even if optional provider CM groups
        # were disabled. It hides a show; it does not mark unwatched episodes.
        scope['cm_append']((1, '[B]הסר מהמשך צפייה[/B]',
                            run_plugin % build_url(params)))


def append_show_actions(scope, build_url, run_plugin):
    """Use the same explicit hide on show cards, including cloud watchlists.

    Optional provider/favourites groups do not control this basic action.
    Retain the native restore toggle in the local hidden-shows directory.
    """
    menu = scope['self']
    if scope.get('meta', {}).get('season_data'):
        params = dict(mode=season_mode(), action='mark_as_watched',
                      season='choose', tmdb_id=scope['tmdb_id'], title=scope['title'],
                      year=scope.get('year', 0), tvdb_id=scope.get('tvdb_id', 0))
        scope['cm_append']((1, '[B]סמן עונה כנצפתה…[/B]', run_plugin % build_url(params)))
    if menu.action in ('dropped_tvshows', 'trakt_droplist', 'mdblist_droplist'):
        original = run_plugin % scope['drop_manager_params']
        scope['cm'][:] = [(priority or 1, label, command) if command == original else (priority, label, command)
                         for priority, label, command in scope['cm']]
        return
    original = run_plugin % scope['drop_manager_params']
    scope['cm'][:] = [row for row in scope['cm'] if row[2] != original]
    params = dict(mode='dropped_choice', action='hide', mediatype='tvshow',
                  tmdb_id=scope['tmdb_id'], title=scope['title'])
    scope['cm_append']((1, '[B]הסר מהמשך צפייה[/B]', run_plugin % build_url(params)))


def complete_show_list(rows, watched, hidden, indicator, get_bookmarks):
    """Fill gaps in the series directory before POV slices it into pages.

    A bookmark can precede the first watched credit. Keep completed shows
    reserved, just as in Next episode. Never fabricate a resume point.
    """
    if isinstance(hidden, _UnknownHidden):
        return rows
    reserved = set(hidden)
    for key in watched:
        try:
            reserved.add(_id(key))
        except (ValueError, TypeError):
            continue
    for row in rows:
        try:
            reserved.add(_row_tmdb(row))
        except (KeyError, ValueError, TypeError):
            continue
    extra = {}
    try:
        bookmarks = get_bookmarks(indicator, 'episode') or {}
    except Exception:
        bookmarks = {}
    for mark in bookmarks.values():
        try:
            if mark[0] != 'episode':
                continue
            key, stamp = _id(mark[1]), str(mark[6] or '')
            if key in reserved or (key in extra and extra[key]['last_played'] >= stamp):
                continue
            extra[key] = dict(id=str(key), title=str(mark[8] or ''), last_played=stamp)
        except (IndexError, ValueError, TypeError):
            continue
    try:
        from indexers.local_api import local_favorites
        favorites = local_favorites(None, 'tvshow', 'all') or []
    except Exception:
        favorites = []
    for fav in favorites:
        try:
            key = _id(fav['tmdb_id'])
            if key not in reserved and key not in extra:
                extra[key] = dict(id=str(key), title=str(fav.get('title') or ''), last_played='')
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return list(rows) + list(extra.values()) if extra else rows


def filter_show_sources(menu):
    if menu.action != 'in_progress_tvshows':
        return
    hidden = dropped_info({}, menu.watched_indicators)
    menu.list = _filter_rows(menu.action, menu.list, hidden)


def choose_season(params, native):
    """A show card offers a picker, then delegates to the native season write."""
    from modules import kodi_utils, settings
    current = native['get_datetime']()
    tvshow_meta = native['metadata'].tvshow_meta
    # POV 6.12.04: tvshow_meta(media_obj, user_info, current_date); before: (id_type, media_id, user_info, ...).
    # The old call raised TypeError there and the picker never opened (found 6 Dec 2026).
    try:
        takes_item = tvshow_meta.__code__.co_varnames[:1] == ('media_obj',)
    except AttributeError:
        takes_item = False
    if takes_item:
        meta = tvshow_meta({'id': params['tmdb_id']}, settings.metadata_user_info(), current)
    else:
        meta = tvshow_meta('tmdb_id', params['tmdb_id'], settings.metadata_user_info(), current)
    seasons = sorted({int(row['season_number']) for row in meta.get('season_data', [])
                      if row.get('season_number', 0) > 0 and row.get('episode_count', 0) > 0
                      and row.get('air_date') and row['air_date'] <= str(current)[:10]})
    if not seasons:
        return kodi_utils.notify_error()
    import xbmcgui
    index = xbmcgui.Dialog().select('סמן עונה כנצפתה', ['עונה %s' % number for number in seasons])
    if index < 0 or index >= len(seasons):
        return
    # (POV 6.12.04's name first; the one before it otherwise)
    mark = native.get('mark_season') or native.get('mark_as_watched_unwatched_season')
    if mark is None:
        return kodi_utils.notify_error()
    return mark(dict(params, season=seasons[index]))


def dropped_choice(params, native):
    from indexers.local_api import local_droplist, add_to_sync, remove_from_sync
    from modules import kodi_utils
    mediatype, tmdb_id, title = params['mediatype'], _id(params['tmdb_id']), params['title']
    current = {_id(row['tmdb_id']) for row in local_droplist(None, mediatype, 'all')}
    action = params.get('action')
    remove = action == 'unhide' if action in ('hide', 'unhide') else tmdb_id in current
    text = ('להחזיר להמשך צפייה?' if remove else 'להסיר מהמשך צפייה?') + '[CR]' + title
    # POV 6.11.03 stopped importing confirm_dialog into modules.dialogs (it
    # calls ku.confirm_dialog), and the name asked of that module's globals
    # raised KeyError: every removal ended in "POV error".  The dialog is
    # POV's kodi_utils function in every version, so it is taken from there;
    # a caller's own one (the tests') still wins.
    confirm = native.get('confirm_dialog') or kodi_utils.confirm_dialog
    if not confirm(text=text):
        return
    mutation = remove_from_sync if remove else add_to_sync
    already_done = action in ('hide', 'unhide') and ((tmdb_id not in current) if remove else (tmdb_id in current))
    ok = already_done or mutation('dropped', mediatype, tmdb_id, title)
    if ok:
        kodi_utils.notify_success()
        kodi_utils.widget_refresh()
        if not kodi_utils.external_browse():
            kodi_utils.container_refresh()
    else:
        kodi_utils.notify_error()
    return ok


def remote_toggle(native, provider, action, mediatype, media_id, list_type):
    """Verify the native cloud write before changing its exclusion snapshot."""
    from modules import kodi_utils
    from indexers.local_api import call_local, local_droplist
    if mediatype not in ('show', 'shows', 'tvshow') or list_type != 'dropped':
        return kodi_utils.notify_error()
    try:
        # Native manager passes the TMDb ID in `action` and IMDb in media_id.
        # Prefer the known TMDb ID rather than missing or mismatched IMDb data.
        tmdb_id = _id(action if action not in ('hide', 'unhide') else media_id)
        identity = _identity(provider)
        hidden = remote_hidden(provider)
        local = {_id(row['tmdb_id']) for row in local_droplist(None, 'tvshow', 'all')}
        if action not in ('hide', 'unhide'):
            action = 'unhide' if tmdb_id in hidden or tmdb_id in local else 'hide'
        path = ('/users/hidden/dropped' if provider == 'trakt' else '/sync/dropped')
        if action == 'unhide':
            path += '/remove'
        data = {'shows': [{'ids': {'tmdb': tmdb_id}}]}
        if provider == 'trakt':
            result = native['call_trakt'](path, data=data)
        else:
            result = native['call_mdblist'](path, json=data, method='post')
        keys = ('added', 'updated') if action == 'hide' else ('deleted', 'removed')
        not_found = result.get('not_found', {}) if isinstance(result, dict) else None
        if (not isinstance(result, dict) or not any(
                isinstance(result.get(key), dict) and type(result[key].get('shows')) is int
                and result[key]['shows'] >= 0 for key in keys)
                or not isinstance(not_found, dict) or not_found.get('shows')
                or _identity(provider) != identity):
            return kodi_utils.notify_error()
        if action == 'hide':
            call_local('INSERT OR IGNORE INTO dropped VALUES (?, ?, ?)',
                       ('tvshow', str(tmdb_id), str(tmdb_id)))
            hidden.add(tmdb_id)
        else:
            call_local('DELETE FROM dropped WHERE db_type=? AND tmdb_id=?', ('tvshow', str(tmdb_id)))
            hidden.discard(tmdb_id)
        from caches import trakt_cache, mdbl_cache
        if provider == 'trakt':
            trakt_cache.clear_trakt_hidden_data('dropped')
        else:
            mdbl_cache.clear_mdbl_hidden_data('dropped')
        with _lock(_path(provider)):
            _save(_path(provider), dict(version=1, identity=identity, complete=True,
                items=sorted(hidden), checked=time.time(), retry_at=0))
        kodi_utils.notify_success()
        kodi_utils.widget_refresh()
        if not kodi_utils.external_browse():
            kodi_utils.container_refresh()
        return True
    except (OSError, ValueError, TypeError, sqlite3.Error, HiddenUnavailable):
        return kodi_utils.notify_error()
