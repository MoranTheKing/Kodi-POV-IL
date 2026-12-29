"""What was watched on another device shows here soon, whole, and in the rows
that already stand.

POV asks MDBList or Trakt what has changed after its service's first steps
(5 to 40 seconds on viewers' devices) and then every thirty minutes; while a
streamer sleeps those minutes do not pass, a question that failed is not asked
again before the next round, and no row is told when something came. A viewer,
28 Dec 2026: "Kodi falls behind the other apps in the speed and the accuracy
of 'continue watching': in most cases it is not the last episode I saw in
another app".

enter()  the first thing in POV's two sync functions. One sync at a time. What
         the service answers is taken whole or not at all: POV noted the new
         times BEFORE it read the lists, so one failed page, or the plug
         pulled out in the middle, lost the change until the next one, and a
         failed first question emptied the whole Trakt history. Here they are
         noted last. The history is written in one piece and only where it
         differs: a row that is built meanwhile sees one state or the other
         (with 304 shows it was built from the first 27).
Keeper   a thread of POV's service. One small question (last_activities) when
         Kodi starts, when the viewer is back and every few minutes while
         somebody uses Kodi. POV's own sync runs only when a time in the
         answer has moved, and the rows are asked again only when that changed
         something a viewer can see.
"""
import calendar
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
import sqlite3
import threading
import time

SAME_S = 300                 # the device's clock and the service's: one and the same playback
MINE_S = 180                 # written here a moment ago, the service may not have it yet
UNSENT_S = 14 * 86400        # a place in a film that never reached the service
LOCK_S = 10
MANY = 1000                  # a history of more than one page: only what is new
WHOLE_S = 86400              # ...and once a day everything, also when no time has moved
WHOLE = 'povil_whole'        # when that was, beside the times POV compares
WHOSE = 'povil_account'      # and whose history this is (pov_mdblist_patch_logic.cache_list lets it stand)

_here = threading.local()    # .sync: the _Sync this thread is in


class Unavailable(Exception):
    """The service did not answer, or not with what was asked."""

    def __init__(self, what='', wait=0):
        super().__init__(what)
        self.wait = wait     # seconds it asked us to keep away


class _Service(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def at(self, times, key):
        """The time under `key` ('paused_at', or 'episodes/paused_at')."""
        for part in key.split('/'):
            times = times.get(part) if isinstance(times, dict) else None
        return times if isinstance(times, str) else ''

    def put(self, times, key, value):
        *path, last = key.split('/')
        for part in path:
            if not isinstance(times.get(part), dict):
                times[part] = {}
            times = times[part]
        times[last] = value

    def fill(self, times):
        """POV asks for each time by its name: one that a service leaves out
        (or that nobody knew when the ones of before were stored) stopped
        everything. An empty one has not moved."""
        for key in self.seen() + self.lists:
            self.put(times, key, self.at(times, key))
        return times

    def moved(self, latest, stored, keys):
        return [key for key in keys
                if self.at(latest, key) > self.at(stored, key)]

    def seen(self):
        """In the order of `takes`, POV's functions that read them."""
        return tuple(self.watched.values()) + tuple(self.places.values())


SERVICES = {
    'mdblist': _Service(
        number=2, module='mdblist_api', db='mdbl_db', table='mdbl_data',
        sync='mdbl_sync_activities', activity='mdbl_get_activity',
        paused='mdbl_playback_progress', pages='_get_mdbl_paginated_list',
        call='call_mdblist', cache='mdbl_cache', keeper='MDBLCache',
        proof='journal_at',
        takes=('mdbl_indicators_movies', 'mdbl_indicators_tv',
               'mdbl_progress_movies', 'mdbl_progress_tv'),
        watched={'movie': 'watched_at', 'episode': 'episode_watched_at'},
        places={'movie': 'paused_at', 'episode': 'episode_paused_at'},
        dropped='dropped_at',
        lists=('collected_at', 'watchlisted_at', 'dropped_at',
               'list_updated_at', 'external_lists_updated_at',
               'liked_lists_updated_at')),
    'trakt': _Service(
        number=1, module='trakt_api', db='trakt_db', table='trakt_data',
        sync='trakt_sync_activities', activity='trakt_get_activity',
        paused='trakt_playback_progress', pages='_get_trakt_paginated_list',
        call='call_trakt', cache='trakt_cache', keeper='TraktCache',
        proof='all',
        takes=('trakt_indicators_movies', 'trakt_indicators_tv',
               'trakt_progress_movies', 'trakt_progress_tv'),
        watched={'movie': 'movies/watched_at',
                 'episode': 'episodes/watched_at'},
        places={'movie': 'movies/paused_at', 'episode': 'episodes/paused_at'},
        dropped='shows/dropped_at',
        lists=('movies/collected_at', 'episodes/collected_at',
               'movies/watchlisted_at', 'shows/watchlisted_at',
               'movies/favorited_at', 'shows/favorited_at',
               'shows/dropped_at', 'movies/recommendations_at',
               'shows/recommendations_at', 'lists/updated_at',
               'lists/liked_at')),
}


def _log(text):
    try:
        import xbmc
        xbmc.log('[POV IL watch] ' + text, xbmc.LOGINFO)
    except Exception:
        pass


def _epoch(text):
    """Seconds of '2026-12-28T20:15:00.000Z' (both services write UTC)."""
    try:
        return calendar.timegm((
            int(text[0:4]), int(text[5:7]), int(text[8:10]),
            int(text[11:13]), int(text[14:16]), int(text[17:19]), 0, 0, 0))
    except (TypeError, ValueError):
        return None


def _same_time(one, other):
    if one == other:
        return True
    one, other = _epoch(one), _epoch(other)
    return None not in (one, other) and abs(one - other) <= SAME_S


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _times(text):
    try:
        times = json.loads(text) if text else {}
        return times if isinstance(times, dict) else {}
    except ValueError:
        return {}


ACCOUNT = ('watched_indicators', 'trakt_user', 'mdblist_user', 'trakt.token',
           'mdblist.token')


def _account(kept):
    """Who is connected, from POV's settings as Kodi's memory holds them."""
    try:
        kept = json.loads(kept)
        return tuple(kept.get(key) for key in ACCOUNT)
    except (ValueError, AttributeError):
        return None


def _not_whole(error):
    """The service, the line or this device failed (no memory, no thread): to
    be asked again. An answer that POV cannot read is another matter. It stays
    so today and tomorrow; its new times stay then, or the whole history would
    be read over and over."""
    return isinstance(error, OSError) or not isinstance(
        error, (LookupError, TypeError, AttributeError, ValueError))


def _short(error):
    """No address: it can hold a key."""
    return '%s: %s' % (type(error).__name__, error) if (
        _not_whole(error)) else type(error).__name__


@contextmanager
def _one_at_a_time(path, wait=LOCK_S):
    """The keeper, POV's own round and a film that was just stopped (another
    interpreter) can sync at the same moment: the one that asked first must
    not write last. When it takes too long the other goes on as POV did."""
    lock = None
    try:
        lock = sqlite3.connect(os.path.join(os.path.dirname(path),
                                            'povil_sync.lock.db'),
                               timeout=wait, isolation_level=None)
        lock.execute('BEGIN IMMEDIATE')
    except sqlite3.Error:
        pass
    try:
        yield
    finally:
        if lock is not None:
            lock.close()


# --- one sync ---------------------------------------------------------------

def enter(service, api, force_update=False, init_callback=None):
    """None: POV's function goes on with its own body (it is the one run()
    below called, or everything is to be read anew)."""
    if force_update or getattr(_here, 'sync', None) is not None:
        return None
    try:
        import xbmc
        sync = _Sync(service, api, xbmc.Monitor())
    except Exception as error:
        _log('%s: POV syncs as it always did (%r)' % (service, error))
        return None
    status = sync.run(init_callback)
    if init_callback is True and sync.visible:
        tell()            # POV's own round, every half hour; nobody else will
    return status


class _Sync(object):
    def __init__(self, service, api, monitor=None, hurry=False):
        from modules import kodi_utils
        self.name, self.what = service, SERVICES[service]
        self.api, self.monitor = api, monitor
        self.hurry = hurry        # the viewer has just come: no whole reading for order's sake
        self.path = kodi_utils.translate_path(
            getattr(kodi_utils, self.what.db))
        self.latest = None        # what the service said, when the keeper has asked already
        self.began, self.old = None, {}         # the times of before, as they are stored and read
        self.reached = set()      # the times whose list POV has come to
        self.changed = 0          # rows a viewer can see the difference of
        self.later = set()        # times to go on from at the next question
        self.again = ()           # 'episode': to be read though its time has not moved (stale)
        self.part, self.whole = set(), set()    # 'episode': only what is new was read; all of it
        self.visible = self.broken = self.compared = False
        _stand_in(self.what, api)

    def run(self, init_callback=None):
        with _one_at_a_time(self.path):
            began = time.monotonic()
            self.began = self.stored()
            self.old = _times(self.began)
            _here.sync = self
            try:
                status = self.api[self.what.sync](init_callback=init_callback)
            except Exception as error:
                status = 'failed'
                _log('%s: not taken (%s)' % (self.name, _short(error)))
                if not _not_whole(error):
                    self.later.update(set(self.what.seen()) - self.reached)
                    self.note()
            else:
                self.note()
            finally:
                _here.sync = None
        if status == 'success' or status == 'not needed' and self.changed:
            lists = self.what.moved(self.latest or {}, self.old,
                                    self.what.lists)
            self.visible = bool(self.changed or lists)
            _log('%s: taken in %.1f s%s, %d row(s) differ%s' % (
                self.name, time.monotonic() - began,
                ' (only what is new)' if self.part else '', self.changed,
                ', lists: ' + ' '.join(lists) if lists else ''))
        return status

    def go_on(self):
        """A long history is not read to its end while Kodi closes, nor when
        one of its pages did not come."""
        if self.broken or (self.monitor is not None
                           and self.monitor.abortRequested()):
            raise Unavailable('stopped')

    # the times POV compares the service's answer with

    def _data(self, con, name):
        row = con.execute('SELECT data FROM %s WHERE id = ?'
                          % self.what.table, (name,)).fetchone()
        return row[0] if row else None

    def _set_data(self, con, name, data):
        if data is None:
            con.execute('DELETE FROM %s WHERE id = ?' % self.what.table,
                        (name,))
        else:
            con.execute('INSERT OR REPLACE INTO %s (id, data) VALUES (?, ?)'
                        % self.what.table, (name, data))

    def ready(self):
        """POV makes its databases in its service's first steps."""
        if not os.path.isfile(self.path):
            return False
        con = sqlite3.connect(self.path, timeout=5)
        try:
            return con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND "
                "name IN ('watched_status', 'progress', ?)",
                (self.what.table,)).fetchone()[0] == 3
        except sqlite3.Error:
            return False
        finally:
            con.close()

    def stored(self):
        """As POV keeps them, a text; None when there are none yet."""
        if not os.path.isfile(self.path):
            return None
        con = sqlite3.connect(self.path, timeout=5)
        try:
            return self._data(con, self.what.activity)
        except sqlite3.Error:
            return None
        finally:
            con.close()

    def note(self):
        """The new times, last of all: whatever is cut off before that (a page
        that does not come, Kodi's end, the plug) is asked for once more. So is
        what has to wait: it keeps the time of before. And nothing is noted
        when others are there meanwhile than this sync began with: the cache
        was emptied in its middle, or another sync did not wait for it."""
        if not self.compared:
            return                          # POV came to no comparison: no account
        times = json.loads(json.dumps(self.latest))
        for key in (*self.later, self.what.proof) if self.later else ():
            self.what.put(times, key, self.what.at(self.old, key))
        try:
            con = sqlite3.connect(self.path, timeout=5, isolation_level=None)
            try:
                con.execute('BEGIN IMMEDIATE')
                stand = self._data(con, self.what.activity)
                if stand != self.began:
                    if stand is not None:
                        # What this one has read may be older, and it came
                        # over theirs: the times go back, to be asked again.
                        self._set_data(con, self.what.activity, self.began)
                        con.execute('COMMIT')
                    return _log('%s: somebody else was here, once more at the '
                                'next question' % self.name)
                self._set_data(con, self.what.activity, json.dumps(times))
                if self.whole:
                    whole = _times(self._data(con, WHOLE))
                    whole.update(dict.fromkeys(self.whole, int(time.time())))
                    self._set_data(con, WHOLE, json.dumps(whole))
                con.execute('COMMIT')
            finally:
                con.close()
        except sqlite3.Error as error:
            _log('%s: the times stay as they are, %r' % (self.name, error))

    def another(self, clear=False):
        """Was this history read from another account? POV's own login throws
        away everything of the one before. Whoever is connected by the Account
        Manager or from a phone came to the other one's history, and only what
        is newer than that was read."""
        from modules import kodi_utils
        user = (kodi_utils.get_setting(self.name + '_user') or '').strip()
        if not user:
            return False                    # POV's sync finds out who it is, and comes here again (times)
        user = hashlib.sha256(user.casefold().encode('utf8')).hexdigest()
        con = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            before = self._data(con, WHOSE)
            if before == user or before and not clear:
                return before != user
            con.execute('BEGIN IMMEDIATE')
            if before:
                for table in 'watched_status', 'progress', self.what.table:
                    self.changed += con.execute('DELETE FROM ' + table
                                                ).rowcount
                self.began, self.old = None, {}
            self._set_data(con, WHOSE, user)
            con.execute('COMMIT')
        finally:
            con.close()
        return bool(before)

    def stale(self):
        """What has not been read to its end for a day. Something taken back
        elsewhere in the same minutes as something was watched has no time of
        its own."""
        con = sqlite3.connect(self.path, timeout=5)
        try:
            whole = _times(self._data(con, WHOLE))
        finally:
            con.close()
        return [kind for kind, key in self.what.watched.items()
                if self.what.at(self.latest, key)
                and not 0 <= time.time() - whole.get(kind, 0) < WHOLE_S]

    # what POV reads

    def request(self, native, *args, **kwargs):
        self.go_on()
        return native(*args, **kwargs)

    def times(self, native):
        if self.latest is None:
            self.latest = native()
        if not isinstance(self.latest, dict) or (
                self.what.proof not in self.latest):
            raise Unavailable('last_activities')
        if self.another(clear=True):
            _log('%s: another account, everything is read anew' % self.name)
        return self.what.fill(self.latest)

    def compare(self, native, latest):
        """The times of before, which POV compares the new ones with. Its own
        function writes the new ones down at the same moment (note)."""
        self.compared = True
        times = _times(json.dumps(self.old)) or (
            self.api[self.what.cache].default_activities())
        for kind in self.again:
            self.what.put(times, self.what.watched[kind], '')
            self.what.put(times, self.what.proof, '')
        return self.what.fill(times)

    def take(self, native, key, *args):
        """Each list by itself: a film that POV cannot read (a row without its
        numbers) kept the episodes away, for good."""
        self.reached.add(key)
        try:
            return native(*args)
        except Exception as error:
            if _not_whole(error):
                raise
            _log('%s: POV cannot read %s (%s)' % (self.name, key,
                                                  _short(error)))
            self.whole.update(kind for kind, its in self.what.watched.items()
                              if its == key)        # (tomorrow once more)

    def playback(self, native):
        answer = native()
        items = answer.get('items') if isinstance(answer, dict) else answer
        if not isinstance(items, list):
            raise Unavailable('playback')
        for item in items:
            # MDBList's documentation calls it tmdbid, its answers tmdb
            for of in ('movie', 'show'):
                ids = (item.get(of) or {}).get('ids')
                if isinstance(ids, dict) and not ids.get('tmdb') and (
                        ids.get('tmdbid')):
                    ids['tmdb'] = ids['tmdbid']
        return answer

    def pages(self, native, url):
        if self.name == 'trakt':
            return self._all_pages(url)
        kind = (url.get('params') or {}).get('mediatype') if (
            isinstance(url, dict)) else None
        if kind in self.what.watched:
            since = self._since(kind)
            if since:
                try:
                    news = native({'path': url['path'], 'params': dict(
                        url['params'], since=since)})
                    if self._explains(kind, news):
                        self.part.add(kind)
                        return news
                except Exception as error:
                    _log('%s: all of it then (%s)' % (self.name,
                                                      _short(error)))
        return native(url)                   # (strict already: pov_mdblist_patch_logic)

    def _all_pages(self, url):
        """Every page of a Trakt list, or an error: POV made an empty history
        of a first page that failed, and lost a hundred shows with another."""
        path, params = ((url['path'], dict(url.get('params') or {}))
                        if isinstance(url, dict) else (url, {}))
        params.setdefault('limit', 250)
        if params.get('extended') == 'progress':
            params['limit'] = 100
        call = self.api[self.what.call]

        def page(number):
            for once_more in (True, False):
                self.go_on()
                got = call(path, params=dict(params, page=number),
                           pagination=True)
                if isinstance(got, tuple) and isinstance(got[0], list):
                    return got
                if once_more:
                    time.sleep(1)
            self.broken = True
            raise Unavailable(path)
        items, pages = page(1)
        if pages > 1:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for more, _pages in pool.map(page, range(2, pages + 1)):
                    items.extend(more)
        return items

    def _since(self, kind):
        """A history of thousands is ten pages and more, for one episode. What
        was watched since the last time comes in one; None: all of it."""
        after = _epoch(self.what.at(self.old, self.what.watched[kind]))
        if after is None:
            return None
        con = sqlite3.connect(self.path, timeout=5)
        try:
            whole = _times(self._data(con, WHOLE)).get(kind) or 0
            many = con.execute('SELECT count(*) FROM watched_status WHERE '
                               'db_type = ?', (kind,)).fetchone()[0] > MANY
            if len(con.execute('PRAGMA table_info(watched_status)')
                   .fetchall()) != 6:
                return None                  # a POV that keeps more: it writes, and all of it (write)
        except sqlite3.Error:
            return None
        finally:
            con.close()
        old = not 0 <= time.time() - whole < WHOLE_S
        if not many or not whole or (old and not self.hurry):
            return None                      # (whoever has just come waits for the new episode only)
        return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(after - 60))

    def _explains(self, kind, news):
        """Is what came the reason why the time moved? If not, something was
        marked as not watched, and only the whole history tells what."""
        rows = news['episodes' if kind == 'episode' else 'movies']
        after = _epoch(self.what.at(self.old, self.what.watched[kind]))
        if any((_epoch(row.get('last_watched_at')) or 0) > after
               for row in rows):
            return True
        con = sqlite3.connect(self.path, timeout=5)
        try:
            for row in rows:
                if kind == 'episode':
                    row = dict(row, **row['episode'])
                    key = (row['show']['ids'].get('tmdb'), row['season'],
                           row['number'])
                else:
                    key = (row['movie']['ids'].get('tmdb'), '', '')
                have = con.execute(
                    'SELECT last_played FROM watched_status WHERE '
                    'db_type = ? AND media_id = ? AND season = ? AND '
                    'episode = ?', (kind, str(key[0])) + key[1:]).fetchone()
                if key[0] and not (have and _same_time(
                        have[0], row['last_watched_at'])):
                    return True
        finally:
            con.close()
        return False

    # what POV writes

    def write(self, native, cache, rows, table, kind):
        rows = list(rows)
        if table == 'watched_status' and kind not in self.part:
            self.whole.add(kind)
        if any(len(row) != (6 if table == 'watched_status' else 9)
               for row in rows):
            if kind in self.part:
                raise Unavailable('a POV that keeps more')
            self.changed += 1
            return native(cache, rows)
        con = sqlite3.connect(self.path, timeout=20, isolation_level=None)
        try:
            con.execute('PRAGMA synchronous = OFF')
            con.execute('BEGIN IMMEDIATE')
            try:
                (self._watched if table == 'watched_status'
                 else self._places)(con, kind, rows)
                con.execute('COMMIT')
            except Exception:
                con.execute('ROLLBACK')
                raise
        finally:
            con.close()

    def _watched(self, con, kind, rows):
        fresh, now = {}, time.time()
        for row in rows:
            fresh.setdefault((str(row[1]), row[2], row[3]), tuple(row))
        have = dict(((row[0], row[1], row[2]), row[3]) for row in con.execute(
            'SELECT media_id, season, episode, last_played '
            'FROM watched_status WHERE db_type = ?', (kind,)))
        put = [row for key, row in fresh.items()
               if key not in have or not _same_time(have[key], row[4])]
        gone = []
        if kind not in self.part:
            for key, at in have.items():
                if key in fresh:
                    continue
                if -SAME_S < now - (_epoch(at) or 0) < MINE_S:
                    self.later.add(self.what.watched[kind])
                else:
                    gone.append(key)
        self._store(con, 'watched_status', kind, put, gone)

    def _places(self, con, kind, rows):
        fresh, now = {}, time.time()
        for row in rows:
            fresh.setdefault((str(row[1]), row[2], row[3]), tuple(row))
        have = dict(((row[0], row[1], row[2]), row[3:]) for row in con.execute(
            'SELECT media_id, season, episode, resume_point, last_played, '
            'resume_id FROM progress WHERE db_type = ?', (kind,)))
        put, gone, known = [], [], []
        for key, row in fresh.items():
            if key not in have:
                put.append(row)
                continue
            point, at, number = have[key]
            if abs(_number(point) - _number(row[4])) <= 1 and (
                    _same_time(at, row[6])):
                # The place kept here is the exact second, the service has
                # a percentage: only its number is news.
                if str(number) != str(row[7]):
                    known.append((row[7], kind) + key)
            elif not self._unsent(con, kind, key, number, at, now, row[6]):
                put.append(row)
        for key, (_point, at, number) in have.items():
            if key not in fresh and not self._unsent(
                    con, kind, key, number, at, now, ''):
                gone.append(key)
        con.executemany(
            'UPDATE progress SET resume_id = ? WHERE db_type = ? AND '
            'media_id = ? AND season = ? AND episode = ?', known)
        self._store(con, 'progress', kind, put, gone)

    def _unsent(self, con, kind, key, number, at, now, theirs):
        """A place kept on this device that the service never confirmed (it
        has no number of the service's) and that is newer than what the
        service has: it stays, unless the thing was watched since."""
        if str(number or 0) not in ('0', ''):
            return False
        mine = _epoch(at)
        if mine is None or mine <= (_epoch(theirs) or 0) + SAME_S:
            return False
        if -SAME_S < now - mine < MINE_S:
            self.later.add(self.what.places[kind])
            return True
        seen = con.execute(
            'SELECT last_played FROM watched_status WHERE db_type = ? AND '
            'media_id = ? AND season = ? AND episode = ?',
            (kind,) + key).fetchone()
        return now - mine < UNSENT_S and not (
            seen and (_epoch(seen[0]) or 0) >= mine - SAME_S)

    def _store(self, con, table, kind, put, gone):
        # REPLACE gives a changed row a new number, and the rows go after the
        # new ones have come: a saved list knows a changed table by its
        # highest number and its count (pov_list_snapshot._table_marks).
        con.executemany('INSERT OR REPLACE INTO %s VALUES (%s)' % (
            table, ', '.join('?' * (6 if table == 'watched_status' else 9))),
            put)
        con.executemany(
            'DELETE FROM %s WHERE db_type = ? AND media_id = ? AND '
            'season = ? AND episode = ?' % table,
            [(kind,) + key for key in gone])
        self.changed += len(put) + len(gone)


def _only_here(native, strict):
    """`strict` for the thread that syncs, POV's own for everybody else."""
    def call(*args, **kwargs):
        sync = getattr(_here, 'sync', None)
        if sync is None:
            return native(*args, **kwargs)
        return strict(sync, native, *args, **kwargs)
    return call


def _stand_in(what, api):
    """Once in an interpreter. All of it or nothing: another POV with other
    names goes on as it is."""
    if api.get('_povil_watch') is _here:
        return
    caches = api[what.cache]
    cache, compare = getattr(caches, what.keeper), caches.reset_activity
    caches.default_activities                # (compare needs it)
    bulk = {'set_bulk_movie_watched': ('watched_status', 'movie'),
            'set_bulk_tvshow_watched': ('watched_status', 'episode'),
            'set_bulk_movie_progress': ('progress', 'movie'),
            'set_bulk_tvshow_progress': ('progress', 'episode')}
    natives = dict((name, getattr(cache, name)) for name in bulk)
    reads = {what.activity: _Sync.times, what.paused: _Sync.playback,
             what.pages: _Sync.pages, what.call: _Sync.request}
    reads = dict((name, _only_here(api[name], strict))
                 for name, strict in reads.items())

    def taker(key):
        return lambda sync, native, *args: sync.take(native, key, *args)
    for name, key in zip(what.takes, what.seen()):
        reads[name] = _only_here(api[name], taker(key))

    def writer(table, kind):
        return lambda sync, native, cache, rows: sync.write(
            native, cache, rows, table, kind)
    for name, (table, kind) in bulk.items():
        setattr(cache, name, _only_here(natives[name], writer(table, kind)))
    caches.reset_activity = _only_here(compare, _Sync.compare)
    api.update(reads)
    api['_povil_watch'] = _here


# --- the rows ---------------------------------------------------------------

CONTINUING = ('mode=build_next_episode', 'mode=build_in_progress_episode',
              'action=in_progress_')


def tell():
    """The rows of the home, and an open list of what is being watched, are
    asked again; what they show stays until the new ones have come. Not while
    a film plays or begins: they are asked when it ends."""
    try:
        import xbmc
        import xbmcgui
        import pov_list_snapshot as saved
        since = time.time()
        if not saved._wait_rows_quiet(xbmc):
            return False
        saved._refresh_widgets(xbmc, since, wait=None)
        if xbmcgui.getCurrentWindowId() == 10025:
            shown = xbmc.getInfoLabel('Container.FolderPath') or ''
            if shown.startswith('plugin://plugin.video.pov/') and any(
                    word in shown for word in CONTINUING):
                xbmc.executebuiltin('Container.Refresh')
        return True
    except Exception as error:
        _log('the rows are not told: %r' % error)
        return False


# --- the keeper -------------------------------------------------------------

class Keeper(object):
    """When to ask. One for POV's service, started before its first steps and
    joined at its end."""

    TICK, FIRST = 2.0, 0.5   # (until the first answer: POV's settings stand a second or two after its start; and while
                             # nobody is there: whoever comes back looks at the row at once)
    EVERY = 300              # between two questions while Kodi is in use
    RESTED = 1800            # nobody pressed anything for that long: no more (nor when question after question fails)
    AWAY = 120               # ...and for that long: "back" at the next press
    ASLEEP = 60              # a tick that took so much longer: so did the device
    OLD = 60                 # back: ask, unless we asked just now
    ENDED = 30               # after a film POV itself tells the service
    SETTLE = 1               # token, name and the rest of an account are written one after the other
    AGAIN = (5, 15, 30, 60, 300)     # after a question that failed
    UNREAD = (60, 300, 900, 1800)    # after a history that did not come whole
    DROPPED = 3600           # the hidden shows, also without a sign
    FEW = 100                # requests left for today: only at a return
    STILL = 3                # nobody pressed anything for that long: a moment
    ROWS, APART = 10, 60     # ...for the rows, looked at this often; between two builds of the same one
    LOOK, LOOK_AGAIN, LOOK_MOST = 600, 90, 21600    # and for the shows nobody knows about: when all are known; when
                                                    # some are left; when nothing comes of it, each time later

    def __init__(self, monitor):
        self.monitor = monitor
        self.thread = None
        self.now, self.wall = time.monotonic(), time.time()
        self.asked = None        # when the last good answer came
        self.failed = self.unread = 0
        self.wait_till = 0
        self.away = self.back = False
        self.film_at = None
        self.saving = False
        self.hidden_at = None
        self.renewed = None
        self.idle, self.busy = 0, True
        self.settings = self.account = None
        self.rows_at = self.look_at = 0
        self.profile = self.signed = None
        self.prepared, self.left, self.pause = {}, None, 0

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.run,
                                           name='povil-watch')
            self.thread.start()

    def join(self, *args):
        if self.thread is not None:
            self.thread.join(*args)

    def run(self):
        """Kodi ends the services before it changes the profile: the folder
        of the profile is not asked for here at every tick."""
        while not self.monitor.waitForAbort(self.FIRST if self.asked is None
                or self.away and self.film_at != self.now else self.TICK):
            try:
                if self.due():
                    self.look()
            except Exception as error:
                self.missed(error)
            try:
                self.prepare()
            except Exception as error:
                self.rows_at = self.now + self.LOOK
                _log('the rows are not made ready: %r' % error)

    def due(self):
        """Is it time to ask? Also keeps count of the viewer's coming and
        going: Kodi hears nothing when a streamer wakes up or the viewer
        comes back from another app."""
        import xbmc
        import xbmcgui
        now, wall = time.monotonic(), time.time()
        passed, passed_wall = now - self.now, wall - self.wall
        self.now, self.wall = now, wall
        idle = xbmc.getGlobalIdleTime()
        home = xbmcgui.Window(10000)
        paused = home.getProperty('pov_pause_services') == 'true'
        self.connected(home.getProperty('pov_settings'))
        if passed > self.ASLEEP or passed_wall - passed > self.ASLEEP:
            self.back = True
        if idle >= self.AWAY or paused:
            self.away = True
        elif self.away and idle < 10:
            self.away, self.back = False, True
        self.idle, self.busy = idle, paused
        if self._film():
            self.film_at, self.busy = now, True
            return False
        if paused or now < self.wait_till or (
                self.film_at is not None and now - self.film_at < self.ENDED):
            return False
        if self.back or self.asked is None:
            return (self.asked is None or now - self.asked >= self.OLD) and (
                idle < self.RESTED or self.failed < len(self.AGAIN))
        return idle < self.RESTED and (self.failed > 0 or (
            not self.saving and now - self.asked >= self.EVERY))

    def connected(self, kept):
        """Whoever has just connected an account wants to see it now. (The
        settings are missing for a moment whenever POV reads them anew.)"""
        if kept == self.settings:
            return
        self.settings, account = kept, _account(kept)
        if account not in (None, self.account):
            self.wait_till = self.now + self.SETTLE if self.account else 0
            self.account = account
            self.asked = self.hidden_at = None
            self.failed = self.unread = 0

    def _film(self):
        import xbmc
        import xbmcgui
        import pov_list_snapshot as saved
        return saved._film_plays(xbmc.Player(), xbmcgui.Window(10000))

    def missed(self, error):
        wait = max(self.AGAIN[min(self.failed, len(self.AGAIN) - 1)],
                   getattr(error, 'wait', 0))
        self.failed += 1
        self.wait_till = time.monotonic() + wait
        if self.failed in (1, 5):
            _log('no answer (%s), again in %d s' % (_short(error), wait))

    def answered(self):
        self.asked, self.back = time.monotonic(), False
        self.failed = self.unread = 0

    def look(self):
        """One small question, and POV's sync only when a time has moved."""
        from importlib import import_module
        from modules import kodi_utils, settings
        if not kodi_utils.get_property('pov_settings'):
            return                         # POV puts its settings together first
        number = settings.watched_indicators()
        name = next((name for name, what in SERVICES.items()
                     if what.number == number), None)
        if name is None:
            return self.answered()         # what is watched is kept in POV
        what = SERVICES[name]
        api = import_module('indexers.' + what.module)
        sync = _Sync(name, vars(api), self.monitor,
                     hurry=self.back or self.asked is None)
        if not sync.ready():
            return
        sync.latest = self.ask(name, api, kodi_utils)
        other = sync.another()
        moved = what.moved(sync.latest, _times(sync.stored()),
                           what.seen() + what.lists)
        sync.again = () if sync.hurry or self.saving else sync.stale()
        if moved or other or sync.again:
            _log('%s: moved: %s%s' % (name, ' '.join(moved) or 'nothing',
                 ', once a day everything' if sync.again else ''))
            if sync.run() == 'failed':
                wait = self.UNREAD[min(self.unread, len(self.UNREAD) - 1)]
                self.unread += 1
                raise Unavailable('sync', wait)
        told = sync.visible and tell()
        self.answered()
        self.hidden(what, moved, told)

    def hidden(self, what, moved, told):
        """The shows taken out of the row (pov_continue_watching). They were
        read every five minutes all day long; now when their time moves."""
        import pov_continue_watching as going_on
        now = time.monotonic()
        if what.dropped in moved or self.hidden_at is None or (
                now - self.hidden_at >= self.DROPPED):
            news = going_on.prefetch_once(what.number)
            self.hidden_at = None if news is None else now      # (not read: with the next question)
            if news and not told:
                tell()
        else:
            going_on.still_true('trakt' if what.number == 1 else 'mdblist')

    def prepare(self):
        """The home's rows of what is being watched are made ready while
        nobody touches anything: whoever opens them finds them right, and at
        once. POV is started for it; nothing is asked of the services here."""
        import xbmc
        import xbmcaddon
        import xbmcgui
        import pov_list_snapshot as saved
        if self.asked is None or self.busy or self.idle < self.STILL \
                or self.now < self.rows_at:
            return
        self.rows_at = self.now + self.ROWS
        if self.profile is None:
            import xbmcvfs
            if not saved._adult_profile() or os.path.exists(
                    xbmcvfs.translatePath(saved.KILL_SWITCH)):
                self.rows_at = float('inf')     # nothing is saved here
                return
            self.profile = saved._profile_dir(xbmcvfs)
        served = xbmcgui.Window(10000).getProperty(saved.ROWS_PROPERTY)
        if time.time() - float(served or 0) < self.STILL or \
                saved._others_build(saved._store_dir(self.profile)):
            return
        now = saved._stat_sig(self.profile), time.strftime('%Y-%m-%d')
        if now[0] and now != self.signed:
            later = False
            for row, made_of in saved.outdated(
                    self.profile, saved._versions(xbmcaddon)).items():
                before, at = self.prepared.get(row, ('', 0))
                if before == made_of:
                    continue                    # (once: it may be empty)
                if before and self.now - at < self.APART:
                    later = True
                    continue
                self.prepared[row] = made_of, self.now
                return self.start_pov(xbmc, row, '1')
            if not later:
                self.signed = now
        if self.now >= self.look_at:
            left = self.unknown()
            if left and left == self.left:
                self.pause = min(self.pause * 2, self.LOOK_MOST)
            else:
                self.pause = self.LOOK_AGAIN if left else self.LOOK
            self.left, self.look_at = left, self.now + self.pause
            if left:
                self.start_pov(xbmc, '?mode=build_next_episode', 'look')

    @staticmethod
    def start_pov(xbmc, row, what):
        import pov_list_snapshot as saved
        xbmc.executebuiltin('RunPlugin("plugin://plugin.video.pov/%s&%s=%s")'
                            % (row, saved.AHEAD, what))

    @staticmethod
    def unknown():
        """How many shows there are of which nobody knows what comes next."""
        import pov_next_known
        from caches import watched_cache
        from modules import settings
        known = pov_next_known.Known(pov_next_known.folder())
        rows = watched_cache.get_next_episodes(settings.watched_indicators())
        return sum(1 for _ in known.unknown(rows))

    def ask(self, name, api, kodi_utils):
        """last_activities, with a client of its own: POV's waits and asks
        again by itself, and holds Kodi's closing up meanwhile."""
        try:
            from modules.session import TimeoutSession, HTTPAdapter
        except ImportError:
            from session import TimeoutSession, HTTPAdapter
        token = kodi_utils.get_setting(name + '.token') or ''
        if not token:
            raise Unavailable('no account', self.EVERY)
        headers, params = {'Content-Type': 'application/json'}, {}
        if name == 'trakt':
            headers.update({'trakt-api-key': api.READ_TOKEN,
                            'trakt-api-version': '2',
                            'Authorization': 'Bearer ' + token})
        else:
            params['append_to_response'] = 'liked_lists'
            if kodi_utils.get_setting('mdblist.refresh'):
                headers['Authorization'] = 'Bearer ' + token
            else:
                params['apikey'] = token
        client = TimeoutSession()
        try:
            client.mount(api.base_url, HTTPAdapter(max_retries=0))
            try:
                response = client.request(
                    'get', api.base_url + '/sync/last_activities',
                    params=params, headers=headers, timeout=(3.05, 6))
                status = response.status_code
                answer = response.json() if response.ok else None
            except Exception as error:
                raise Unavailable(type(error).__name__) from None
        finally:
            client.close()
        if status == 401 and (self.renewed is None
                              or time.monotonic() - self.renewed > 600):
            # POV's own request renews the connection and asks once more.
            self.renewed = time.monotonic()
            answer = getattr(api, SERVICES[name].activity)()
        elif answer is None:
            from pov_continue_watching import _retry_after
            raise Unavailable('HTTP %s' % status, _retry_after(
                response.headers) if status == 429 else 0)
        if not isinstance(answer, dict) or SERVICES[name].proof not in answer:
            raise Unavailable('last_activities')
        left = response.headers.get('X-RateLimit-Remaining') or ''
        self.saving = left.isdigit() and int(left) < self.FEW
        return answer


_keeper = [None]


def keeper(monitor):
    """The one of this service: started early, and in its list of threads."""
    if _keeper[0] is None or _keeper[0].monitor is not monitor:
        _keeper[0] = Keeper(monitor)
    return _keeper[0]
