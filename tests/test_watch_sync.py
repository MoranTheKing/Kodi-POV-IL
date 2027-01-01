"""What was watched on another device: taken whole or not at all, written in one piece, soon, and told to the rows."""
import contextlib
import functools
import http.server
import importlib.util
import json
import runpy
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

PATCHES = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location(name, PATCHES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


watch, strict = load('pov_watch_sync'), load('pov_mdblist_patch_logic')
NOW = time.time()       # of each test anew (Case.setUp): the whole suite comes to these minutes after it has loaded them


def ago(seconds):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(NOW - seconds))


DAY = 86400
TABLES = ('CREATE TABLE watched_status (db_type text, media_id text, season integer, episode integer, last_played text, title text,'
          ' unique(db_type, media_id, season, episode));'
          'CREATE TABLE progress (db_type text, media_id text, season integer, episode integer, resume_point text, curr_time text,'
          ' last_played text, resume_id integer, title text, unique(db_type, media_id, season, episode));'
          'CREATE TABLE %s (id text unique, data text);')

# How POV's two files are made: the same names, the same steps in the same order (6.12.14 and 6.12.16).
CACHE = '''
import json, sqlite3
class KEEPER:
    def _write(self, table, kind, rows):
        with contextlib.closing(sqlite3.connect(PATH, isolation_level=None)) as con:
            con.execute('PRAGMA synchronous = OFF')
            con.execute('DELETE FROM %s WHERE db_type = ?' % table, (kind,))
            for row in rows: con.execute('INSERT OR IGNORE INTO %s VALUES (%s)' % (table, ', '.join('?' * len(row))), row)
    def set_bulk_movie_watched(self, rows): self._write('watched_status', 'movie', rows)
    def set_bulk_tvshow_watched(self, rows): self._write('watched_status', 'episode', rows)
    def set_bulk_movie_progress(self, rows): self._write('progress', 'movie', rows)
    def set_bulk_tvshow_progress(self, rows): self._write('progress', 'episode', rows)
def reset_activity(latest):
    with contextlib.closing(sqlite3.connect(PATH, isolation_level=None)) as con:
        row = con.execute('SELECT data FROM DATA WHERE id = ?', (ACTIVITY,)).fetchone()
        con.execute('INSERT OR REPLACE INTO DATA (id, data) VALUES (?, ?)', (ACTIVITY, json.dumps(latest)))
    return json.loads(row[0]) if row else FIRST
def default_activities(): return json.loads(json.dumps(FIRST))
def clear_all():
    with contextlib.closing(sqlite3.connect(PATH, isolation_level=None)) as con:
        for table in ('watched_status', 'progress', 'DATA'): con.execute('DELETE FROM ' + table)
'''
MDBLIST = '''
base_url = ''
def call_mdblist(path, params=None): return line(path, params or {})
def _get_mdbl_paginated_list(url): return paginated_list(url)
def _row(item, *more): return (str(item['show']['ids'].get('tmdb')), item['season'], item['number']) + more
def mdbl_indicators_movies():
    items = _get_mdbl_paginated_list({'path': '/sync/watched', 'params': {'mediatype': 'movie'}})['movies']
    mdbl_cache.MDBLCache().set_bulk_movie_watched([('movie', str(x['movie']['ids']['tmdb']), '', '', x['last_watched_at'], 'film') for x in items])
def mdbl_indicators_tv():
    items = _get_mdbl_paginated_list({'path': '/sync/watched', 'params': {'mediatype': 'episode'}})['episodes']
    mdbl_cache.MDBLCache().set_bulk_tvshow_watched([('episode',) + _row(x['episode'], x['last_watched_at'], 'show') for x in items])
def mdbl_progress_movies(items):
    mdbl_cache.MDBLCache().set_bulk_movie_progress([('movie', str(x['movie']['ids']['tmdb']), '', '', str(x['progress']), 0, x['paused_at'], x['id'], 'film')
                                                    for x in items if x['type'] == 'movie'])
def mdbl_progress_tv(items):
    mdbl_cache.MDBLCache().set_bulk_tvshow_progress([('episode', str(x['show']['ids'].get('tmdb')), x['episode']['season'], x['episode']['number'],
                                                      str(x['progress']), 0, x['paused_at'], x['id'], 'show') for x in items if x['type'] == 'episode'])
def mdbl_playback_progress(): return call_mdblist('/sync/playback')
def mdbl_get_activity(): return call_mdblist('/sync/last_activities', params={'append_to_response': 'liked_lists'})
def mdbl_sync_activities(force_update=False, init_callback=None):
    if not get_setting('mdblist_user', ''): return 'no account'
    if callable(init_callback): init_callback()
    latest = mdbl_get_activity()
    if not (isinstance(latest, dict) and 'journal_at' in latest): return 'failed'
    cached = mdbl_cache.reset_activity(latest)
    new = lambda key: (latest[key] or '') > (cached[key] or '')
    success = 'not needed'
    if new('collected_at') or new('watchlisted_at') or new('dropped_at'): success = 'success'
    if new('list_updated_at') or new('external_lists_updated_at') or new('liked_lists_updated_at'): success = 'success'
    if new('watched_at'): success = 'success'; mdbl_indicators_movies()
    if new('episode_watched_at'): success = 'success'; mdbl_indicators_tv()
    if new('paused_at') or new('episode_paused_at'):
        success = 'success'; info = mdbl_playback_progress()['items']
        if new('paused_at'): mdbl_progress_movies(info)
        if new('episode_paused_at'): mdbl_progress_tv(info)
    return success
'''
TRAKT = '''
base_url, READ_TOKEN = '', 'client-id'
def call_trakt(path, params=None, pagination=False): return line(path, dict(params or {}), pagination)
def _get_trakt_paginated_list(url):
    if isinstance(url, dict): url, params = url['path'], url.get('params') or {}
    else: params = {}
    params.setdefault('limit', 250)
    try: items, pages = call_trakt(url, params=params, pagination=True)
    except: return []
    for page in range(2, pages + 1):
        more = call_trakt(url, params=dict(params, page=page), pagination=False)
        if isinstance(more, list): items.extend(more)
    return items
def trakt_indicators_movies():
    items = _get_trakt_paginated_list('/sync/watched/movies')
    trakt_cache.TraktCache().set_bulk_movie_watched([('movie', str(x['movie']['ids']['tmdb']), '', '', x['last_watched_at'], 'film') for x in items])
def trakt_indicators_tv():
    items = _get_trakt_paginated_list({'path': '/sync/watched/shows', 'params': {'extended': 'progress'}})
    trakt_cache.TraktCache().set_bulk_tvshow_watched([('episode', str(x['show']['ids'].get('tmdb')), s['number'], e['number'], e['last_watched_at'], 'show')
                                                      for x in items for s in x['seasons'] for e in s['episodes']])
def trakt_progress_movies(items):
    trakt_cache.TraktCache().set_bulk_movie_progress([('movie', str(x['movie']['ids']['tmdb']), '', '', str(x['progress']), 0, x['paused_at'], x['id'], 'film')
                                                      for x in items if x['type'] == 'movie'])
def trakt_progress_tv(items):
    trakt_cache.TraktCache().set_bulk_tvshow_progress([('episode', str(x['show']['ids'].get('tmdb')), x['episode']['season'], x['episode']['number'],
                                                        str(x['progress']), 0, x['paused_at'], x['id'], 'show') for x in items if x['type'] == 'episode'])
def trakt_playback_progress(): return call_trakt('/sync/playback')
def trakt_get_activity(): return call_trakt('/sync/last_activities')
def trakt_sync_activities(force_update=False, init_callback=None):
    if not get_setting('trakt_user', ''): return 'no account'
    if callable(init_callback): init_callback()
    latest = trakt_get_activity()
    if not (isinstance(latest, dict) and 'all' in latest):
        trakt_cache.clear_all()
        return 'failed'
    cached = trakt_cache.reset_activity(latest)
    if not latest['all'] > cached['all']: return 'not needed'
    new = lambda part, key: latest[part][key] > cached[part][key]
    if new('shows', 'recommendations_at') or new('lists', 'updated_at') or new('lists', 'liked_at'): pass
    if new('movies', 'watched_at'): trakt_indicators_movies()
    if new('episodes', 'watched_at'): trakt_indicators_tv()
    if new('movies', 'paused_at') or new('episodes', 'paused_at'):
        info = trakt_playback_progress()
        if new('movies', 'paused_at'): trakt_progress_movies(info)
        if new('episodes', 'paused_at'): trakt_progress_tv(info)
    return 'success'
'''


class Account:
    """What a made-up viewer has watched, as each of the two services tells it."""

    def __init__(self, name):
        self.name, self.asked, self.hurt = name, [], []
        self.watched, self.places, self.page = {}, {}, 100
        self.films, self.film_places = {}, {}
        self.odd = []                   # films without their numbers
        self.knows_since = True
        self.times = dict.fromkeys(('films', 'episodes', 'film_places', 'places', 'lists', 'dropped'), ago(9 * DAY))

    def tell(self, *what, at=None):
        for one in what: self.times[one] = at or ago(0)

    def activities(self):
        t = self.times
        if self.name == 'mdblist':
            return {'watched_at': t['films'], 'episode_watched_at': t['episodes'], 'paused_at': t['film_places'], 'episode_paused_at': t['places'],
                    'collected_at': ago(9 * DAY), 'watchlisted_at': t['lists'], 'dropped_at': t['dropped'], 'list_updated_at': ago(9 * DAY),
                    'external_lists_updated_at': '', 'liked_lists_updated_at': '', 'journal_at': max(t.values())}
        more = dict.fromkeys(('collected_at', 'favorited_at', 'recommendations_at'), ago(9 * DAY))
        return {'all': max(t.values()), 'movies': dict(more, watched_at=t['films'], paused_at=t['film_places'], watchlisted_at=t['lists']),
                'episodes': {'watched_at': t['episodes'], 'paused_at': t['places'], 'collected_at': ago(9 * DAY)},
                'shows': dict(more, dropped_at=t['dropped'], watchlisted_at=t['lists']), 'lists': {'updated_at': ago(9 * DAY), 'liked_at': ''}}

    def line(self, path, params, pagination=False):
        self.asked.append((path, params))
        for row in self.hurt:
            if row[0] in path + '?' + json.dumps(params) and row[1] > 0:
                row[1] -= 1
                return None
        if 'last_activities' in path: return self.activities()
        if 'playback' in path:
            rows = [{'type': 'episode', 'show': {'ids': {'tmdb': k[0]}}, 'episode': {'season': k[1], 'number': k[2]}, 'progress': v[0], 'paused_at': v[1],
                     'id': v[2]} for k, v in self.places.items()]
            rows += [{'type': 'movie', 'movie': {'ids': {'tmdb': k}}, 'progress': v[0], 'paused_at': v[1], 'id': v[2]} for k, v in self.film_places.items()]
            return rows if self.name == 'trakt' else {'items': rows}
        films = [{'last_watched_at': at, 'movie': {'ids': {'tmdb': k}}} for k, at in self.films.items()] + self.odd
        if self.name == 'mdblist':
            film = params['mediatype'] == 'movie'
            rows = films if film else [{'last_watched_at': at, 'episode': {'season': k[1], 'number': k[2], 'show': {'ids': {'tmdb': k[0]}}}}
                                       for k, at in sorted(self.watched.items())]
            if params.get('since'):
                if not self.knows_since: return None
                rows = [x for x in rows if x['last_watched_at'] > params['since']]
            begin = int(params.get('cursor') or 0); more = begin + self.page < len(rows)
            return {'movies' if film else 'episodes': rows[begin:begin + self.page], 'pagination': {'next_cursor': str(begin + self.page) if more else None}}
        shows = {}
        for (show, season, episode), at in sorted(self.watched.items()):
            shows.setdefault(show, {}).setdefault(season, []).append({'number': episode, 'last_watched_at': at})
        rows = films if 'movies' in path else [{'show': {'ids': {'tmdb': k}}, 'seasons': [{'number': n, 'episodes': e} for n, e in v.items()]} for k, v in shows.items()]
        page, size = params.get('page', 1), 2
        got = rows[(page - 1) * size:page * size]
        return (got, -(-len(rows) // size)) if pagination else got


class Kodi:
    """One interpreter of POV on one device."""

    def __init__(self, folder, name, account=None):
        self.name, self.account = name, account or Account(name)
        self.db = str(Path(folder) / (name + '.db'))
        what = watch.SERVICES[name]
        self.settings = {name + '_user': 'viewer', name + '.token': 'token'}
        self.utils = types.SimpleNamespace(get_setting=lambda key, fallback=None: self.settings.get(key, fallback), translate_path=lambda p: p,
                                           mdbl_db=self.db, trakt_db=self.db, get_property=lambda name: 'there', logger=Mock())
        first = {'collected_at': '', 'all': '', 'movies': {'watched_at': '', 'paused_at': ''}, 'episodes': {'watched_at': '', 'paused_at': ''}}     # (POV's is whole)
        self.cache = types.ModuleType(what.cache)
        self.cache.__dict__.update(PATH=self.db, ACTIVITY=what.activity, FIRST=first, contextlib=contextlib)
        exec(CACHE.replace('KEEPER', what.keeper).replace('DATA', what.table), self.cache.__dict__)
        self.api = types.ModuleType('indexers.' + what.module)
        self.api.__dict__.update({what.cache: self.cache, 'line': self.account.line, 'get_setting': self.utils.get_setting, 'paginated_list': strict.paginated_list})
        exec(MDBLIST if name == 'mdblist' else TRAKT, self.api.__dict__)
        self.modules = {'modules': types.SimpleNamespace(kodi_utils=self.utils, settings=types.SimpleNamespace(watched_indicators=lambda: what.number)),
                        'modules.kodi_utils': self.utils, 'indexers': types.SimpleNamespace(**{what.module: self.api}), 'indexers.' + what.module: self.api}
        if not Path(self.db).exists():
            with self.con() as con: con.executescript(TABLES % what.table)

    @contextlib.contextmanager
    def con(self):
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as con: yield con

    def sync(self, **more):
        monitor, latest = more.pop('monitor', None), more.pop('latest', None)
        with patch.dict(sys.modules, self.modules), patch.object(watch.time, 'sleep'):
            self.last = watch._Sync(self.name, self.api.__dict__, monitor, **more)
            self.last.latest = latest
            return self.last.run()

    def history(self, kind='episode'):
        with self.con() as con:
            return {row[:3]: row[3] for row in con.execute('SELECT CAST(media_id AS INTEGER), season, episode, last_played FROM watched_status WHERE db_type = ?', (kind,))}

    def places(self, kind='episode'):
        with self.con() as con:
            return {row[:3]: row[3:] for row in con.execute('SELECT CAST(media_id AS INTEGER), season, episode, resume_point, curr_time, last_played, resume_id'
                                                            ' FROM progress WHERE db_type = ?', (kind,))}

    def times(self):
        with self.con() as con:
            row = con.execute('SELECT data FROM %s WHERE id = ?' % watch.SERVICES[self.name].table, (watch.SERVICES[self.name].activity,)).fetchone()
        return row and row[0]

    def mark(self, show, season, episode, at):
        with self.con() as con: con.execute('INSERT OR REPLACE INTO watched_status VALUES ("episode", ?, ?, ?, ?, "")', (str(show), season, episode, at))

    def stop_at(self, show, season, episode, percent, second, at, number=0):
        with self.con() as con:
            con.execute('INSERT OR REPLACE INTO progress VALUES ("episode", ?, ?, ?, ?, ?, ?, ?, "")', (str(show), season, episode, percent, second, at, number))


def both(test):
    """For each of the two services, on a device that has read the whole account once."""
    @functools.wraps(test)
    def run(self):
        for name in ('mdblist', 'trakt'):
            with self.subTest(service=name):
                kodi = self.device(name)
                test(self, kodi, kodi.account)
    return run


class Case(unittest.TestCase):
    def setUp(self):
        global NOW
        NOW = time.time()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.addCleanup(patch.stopall)
        self.log = patch.object(watch, '_log').start()

    def device(self, name):
        kodi = Kodi(self.folder, name)
        there = kodi.account
        for show in range(1, 6):
            for episode in range(1, 61): there.watched[show, 1 + episode // 31, episode] = ago((show + 1) * DAY + (60 - episode) * 3600)
        there.films[700] = ago(3 * DAY)
        there.tell('films', 'episodes', 'places', at=ago(DAY))
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual((kodi.history(), kodi.history('movie')), (there.watched, {(700, '', ''): there.films[700]}))
        there.asked.clear()
        return kodi


class WholeOrNotAtAll(Case):
    @both
    def test_one_episode_from_elsewhere_and_one_taken_back(self, kodi, there):
        there.watched[3, 2, 61] = ago(60)
        del there.watched[1, 1, 7]
        there.tell('episodes')
        before = kodi.history()
        with kodi.con() as con: numbers = dict(con.execute('SELECT media_id || season || "x" || episode, rowid FROM watched_status').fetchall())
        seen, real = [], watch._Sync._store
        def store(sync, con, table, *more):
            seen.append(kodi.history() == before); real(sync, con, table, *more); seen.append(kodi.history() == before)
        with patch.object(watch._Sync, '_store', store): self.assertEqual(kodi.sync(), 'success')
        self.assertEqual(seen, [True, True])         # a row that is built meanwhile sees all of the old history
        self.assertEqual(kodi.history(), there.watched)
        with kodi.con() as con: now = dict(con.execute('SELECT media_id || season || "x" || episode, rowid FROM watched_status').fetchall())
        self.assertEqual({k: v for k, v in now.items() if k != '32x61'}, {k: v for k, v in numbers.items() if k != '11x7'})   # the others are not written anew
        self.assertGreater(now['32x61'], max(numbers.values()))
        self.assertEqual((kodi.last.changed, kodi.last.visible), (2, True))
        self.assertEqual(kodi.sync(), 'not needed')

    @both
    def test_all_of_it_anew_though_no_time_has_moved(self, kodi, there):
        del there.watched[3, 1, 30]
        self.assertEqual((kodi.sync(), len(kodi.history())), ('not needed', len(there.watched) + 1))
        with patch.dict(sys.modules, kodi.modules), patch.object(watch.time, 'sleep'):
            sync, before = watch._Sync(kodi.name, kodi.api.__dict__), watch._times(kodi.times())
            sync.again = ('episode',)
            self.assertEqual((sync.run(), kodi.history(), sync.old), ('success', there.watched, before))
        self.assertEqual(kodi.sync(), 'not needed')

    @both
    def test_a_page_that_does_not_come_changes_nothing_and_is_asked_for_again(self, kodi, there):
        before, times = kodi.history(), kodi.times()
        there.watched[5, 2, 61] = ago(60)
        there.places[5, 2, 62] = (40.0, ago(30), 11)
        there.tell('episodes', 'places')
        for hurt, left in (('"cursor": "100"' if kodi.name == 'mdblist' else '"page": 2', before),
                           ('playback', there.watched), ('last_activities', there.watched)):
            there.hurt = [[hurt, 2]]
            self.assertEqual(kodi.sync(), 'failed')
            self.assertEqual(kodi.times(), times)
            self.assertEqual(kodi.history(), left)
            there.hurt = []
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual((kodi.history(), list(kodi.places())), (there.watched, [(5, 2, 62)]))

    @both
    def test_povs_own_body_goes_on_inside_our_run_and_when_all_is_wanted_anew(self, kodi, there):
        name, api, said = watch.SERVICES[kodi.name].sync, kodi.api.__dict__, []
        native = api[name]
        def hooked(force_update=False, init_callback=None):
            said.append(watch.enter(kodi.name, api, force_update, init_callback))
            return native(force_update, init_callback) if said[-1] is None else said[-1]
        api[name] = hooked
        there.watched[4, 2, 61] = ago(60); there.tell('episodes')
        with patch.dict(sys.modules, dict(kodi.modules, xbmc=types.SimpleNamespace(Monitor=lambda: None))):
            self.assertEqual((hooked(force_update=True), said), ('success', [None]))
            there.watched[4, 2, 62] = ago(50); there.tell('episodes', at=ago(-2))
            self.assertEqual((hooked(), said), ('success', [None, None, 'success']))
        self.assertEqual(kodi.history(), there.watched)

    @both
    def test_cut_off_in_the_middle(self, kodi, there):
        """Kodi ends a script that takes too long with SystemExit, and a streamer is switched off at the wall."""
        there.watched[5, 2, 61] = ago(60); there.places[5, 2, 62] = (40.0, ago(30), 11)
        there.tell('episodes', 'places')
        times, line, seen = kodi.times(), there.line, []
        for where in ('/sync/watched', 'playback'):
            def cut(path, params, *more):
                if where in path: seen.append(kodi.times()); raise SystemExit(where)
                return line(path, params, *more)
            kodi.api.line = cut
            with self.assertRaises(SystemExit): kodi.sync()
        kodi.api.line = line
        self.assertEqual((seen, kodi.times()), ([times, times], times))      # (nothing says yet that it was taken)
        self.assertEqual((kodi.sync(), kodi.history(), list(kodi.places())), ('success', there.watched, [(5, 2, 62)]))
        self.assertEqual((json.loads(kodi.times()), kodi.sync()), (there.activities(), 'not needed'))

    def test_a_page_that_fails_once_is_asked_for_again_at_once(self):
        kodi = self.device('trakt')
        kodi.account.watched[2, 2, 61] = ago(60); kodi.account.tell('episodes')
        kodi.account.hurt = [['"page": 2', 1]]
        self.assertEqual((kodi.sync(), kodi.history()), ('success', kodi.account.watched))

    def test_when_one_page_is_lost_the_others_are_not_fetched(self):
        kodi = self.device('trakt')
        there = kodi.account
        for show in range(100, 300): there.watched[show, 1, 1] = ago(show * 3600)          # a hundred pages
        there.tell('episodes')
        there.hurt = [['"page": 3}', 9]]                    # the third is lost while the second is still on its way
        line, tick = there.line, threading.Event()
        def slow(path, params, *more):
            tick.wait({1: 0, 2: .8, 3: 0}.get(params.get('page', 1), .02))
            return line(path, params, *more)
        kodi.api.line = slow
        with patch.object(watch.time, 'sleep', lambda seconds: tick.wait(.05)): self.assertEqual(kodi.sync(), 'failed')
        self.assertLess(len(there.asked), 30)

    @both
    def test_a_first_page_that_failed_is_no_empty_history(self, kodi, there):
        before = kodi.history()
        there.tell('episodes')
        there.hurt = [['/sync/watched', 2]]
        self.assertEqual((kodi.sync(), kodi.history()), ('failed', before))
        there.hurt = []
        there.watched.clear()
        self.assertEqual((kodi.sync(), kodi.history()), ('success', {}))      # (and an empty one is an empty one)

    @both
    def test_a_hundred_shows_more_come_with_all_their_pages(self, kodi, there):
        for show in range(100, 200): there.watched[show, 1, 1] = ago(show * 3600)
        there.tell('episodes')
        self.assertEqual((kodi.sync(), kodi.history()), ('success', there.watched))
        # (more than a hundred shows with their episodes are too many for Trakt)
        self.assertEqual({params['limit'] for path, params in there.asked if path == '/sync/watched/shows'}, {100} if kodi.name == 'trakt' else set())

    def test_the_first_times_of_an_account(self):
        for name in ('mdblist', 'trakt'):
            kodi = Kodi(self.folder, name)
            kodi.account.hurt = [['/sync/watched', 9]]
            kodi.account.watched[1, 1, 1] = ago(DAY)
            self.assertEqual((kodi.sync(), kodi.times()), ('failed', None))
            kodi.account.hurt = []
            with kodi.con() as con:       # a file that was cut short: nobody can read these times
                con.execute('INSERT INTO %s VALUES (?, ?)' % watch.SERVICES[name].table, (watch.SERVICES[name].activity, '[1'))
            self.assertEqual((kodi.sync(), kodi.history(), json.loads(kodi.times())), ('success', kodi.account.watched, kodi.account.activities()))

    @both
    def test_an_answer_pov_cannot_read_is_not_read_over_and_over(self, kodi, there):
        there.watched[2, 2, 61] = ago(60)
        there.tell('episodes')
        with patch.object(kodi.cache.__dict__[watch.SERVICES[kodi.name].keeper], 'set_bulk_tvshow_watched', side_effect=KeyError('a shape nobody knew')):
            kodi.api.__dict__.pop('_povil_watch')
            there.films[701] = ago(50); there.places[2, 2, 7] = (40.0, ago(40), 11); there.tell('films', 'places')
            self.assertEqual(kodi.sync(), 'success')
        self.assertEqual(json.loads(kodi.times()), there.activities())          # as POV did: until the next change
        self.assertEqual((len(kodi.history('movie')), list(kodi.places())), (2, [(2, 2, 7)]))       # and the rest came

    @both
    def test_a_film_nobody_can_read_does_not_keep_the_episodes_away(self, kodi, there):
        there.odd = [{'last_watched_at': ago(5), 'movie': {}}]
        films, read = kodi.history('movie'), []
        keeper = watch.Keeper(types.SimpleNamespace(abortRequested=lambda: False))
        keeper.ask = lambda name, api, utils: there.activities()
        hidden = types.SimpleNamespace(prefetch_once=Mock(return_value=False), still_true=Mock())
        def look(later):
            there.asked.clear(); keeper.__dict__.update(asked=1.0, back=False)
            with patch.dict(sys.modules, dict(kodi.modules, pov_continue_watching=hidden)), patch.object(watch, 'tell') as tell, \
                    patch.object(watch.time, 'time', return_value=NOW + later), patch.object(watch.time, 'sleep'):
                keeper.look()
            with kodi.con() as con: whole = json.loads(con.execute('SELECT data FROM %s WHERE id = ?' % watch.SERVICES[kodi.name].table, (watch.WHOLE,)).fetchone()[0])
            return any('movie' in path + str(params) for path, params in there.asked if 'watched' in path), tell.call_count, whole
        for day in (1, 2):
            for n in range(1, 4):
                later = day * watch.WHOLE_S + 300 * n
                there.watched[2, 2, 60 + 10 * day + n] = ago(-later); there.tell('episodes', at=ago(-later))
                *seen, whole = look(later + 1)
                self.assertEqual((kodi.history(), kodi.history('movie'), keeper.unread, keeper.failed, seen[1]), (there.watched, films, 0, 0, 1))
                read.append(seen[0])
        self.assertEqual(read, [True, False, False] * 2)                        # the films once a day, not at every question
        self.assertEqual(hidden.prefetch_once.call_count + hidden.still_true.call_count, 6)
        there.tell('films', at=ago(-later - 900))
        self.assertEqual(look(later + 901)[::2], (True, dict(whole, movie=int(NOW + later + 901))))     # (and says nothing of the episodes)

    @both
    def test_an_answer_nobody_can_read_keeps_back_what_comes_after_it(self, kodi, there):
        there.watched[2, 2, 61] = ago(60); there.places[2, 2, 7] = (40.0, ago(40), 11); there.tell('episodes', 'places')
        line, kodi.account.line = there.line, None
        kodi.api.line = lambda path, params, *more: ({'items': ['text']} if kodi.name == 'mdblist' else ['text']) if 'playback' in path else line(path, params, *more)
        self.assertEqual((kodi.sync(), kodi.history(), kodi.places()), ('failed', there.watched, {}))
        kodi.api.line = line; there.asked.clear()
        self.assertEqual((kodi.sync(), list(kodi.places())), ('success', [(2, 2, 7)]))
        self.assertFalse([path for path, params in there.asked if 'watched' in path])       # (what came before it is not read again)
        self.assertEqual((kodi.sync(), json.loads(kodi.times())), ('not needed', there.activities()))

    @both
    def test_a_time_that_a_service_leaves_out(self, kodi, there):
        there.watched[2, 2, 61] = ago(60); there.tell('episodes')
        whole = there.activities()
        for now, before in (({}, {'lists': 0, 'shows': None, 'liked_lists_updated_at': 0}), ({'lists': None, 'shows': 0, 'external_lists_updated_at': 0}, {})):
            there.watched[2, 2, 62 + len(now)] = ago(50 - len(now)); there.tell('episodes', at=ago(50 - len(now)))
            left_out = lambda times, names: dict({k: v for k, v in times.items() if k not in names}, **{k: None for k, v in names.items() if v is None and k in times})
            there.activities = lambda now=now: left_out(Account.activities(there), now)
            with kodi.con() as con:
                con.execute('UPDATE %s SET data = ? WHERE id = ?' % watch.SERVICES[kodi.name].table,
                            (json.dumps(left_out(json.loads(kodi.times()), before)), watch.SERVICES[kodi.name].activity))
            self.assertEqual((kodi.sync(), kodi.history(), kodi.sync()), ('success', there.watched, 'not needed'))
        self.assertEqual(watch._times(kodi.times()).keys(), whole.keys())

    @both
    def test_the_cache_is_emptied_in_the_middle(self, kodi, there):
        there.films[701] = ago(50); there.watched[2, 2, 61] = ago(60); there.tell('films', 'episodes')
        line = there.line
        def cleared(path, params, *more):
            if 'episode' in str(params) or 'shows' in path: kodi.cache.clear_all(); kodi.api.line = line
            return line(path, params, *more)
        kodi.api.line = cleared
        kodi.sync()
        self.assertEqual((kodi.history('movie'), kodi.times()), ({}, None))     # half of it, and nothing says that it is whole
        self.assertEqual((kodi.sync(), kodi.history(), len(kodi.history('movie')), kodi.sync()), ('success', there.watched, 2, 'not needed'))

    @both
    def test_a_sync_that_did_not_wait_for_this_one(self, kodi, there):
        """The lock waits ten seconds. The other one has asked later, and is ready first."""
        there.watched[2, 2, 61] = ago(60); there.places[1, 2, 8] = (20.0, ago(70), 5); there.tell('episodes', 'places', at=ago(60))
        line, other, said = there.line, Kodi(self.folder, kodi.name, there), []
        def overtaken(path, params, *more):
            answer = line(path, params, *more)
            if 'playback' in path and not said:                                 # the last question of the first one
                del there.watched[4, 1, 5]; there.watched[2, 2, 62] = ago(10); there.places[3, 2, 7] = (40.0, ago(10), 12)
                there.tell('episodes', 'places', at=ago(10))
                with patch.object(watch, '_one_at_a_time', lambda path: contextlib.nullcontext()):
                    second = threading.Thread(target=lambda: said.append(watch._Sync(kodi.name, other.api.__dict__).run())); second.start(); second.join(10)
                self.assertEqual((said, kodi.history(), set(kodi.places())), (['success'], there.watched, {(1, 2, 8), (3, 2, 7)}))
            return answer
        kodi.api.line = overtaken
        kodi.sync()
        self.assertEqual(set(kodi.places()), {(1, 2, 8)})                       # the older answer came over the newer one...
        self.assertEqual((kodi.sync(), set(kodi.places()), kodi.history()), ('success', set(there.places), there.watched))     # ...till the next question
        self.assertEqual((kodi.sync(), json.loads(kodi.times())), ('not needed', there.activities()))

    @both
    def test_a_fault_of_this_device_is_no_answer(self, kodi, there):
        cut = type('JSONDecodeError', (OSError, ValueError), {})                # (what `requests` says of half an answer)
        for number, fault in enumerate((MemoryError(), RuntimeError("can't start new thread"), OSError('no more files'), cut('half'))):
            there.watched[2, 2, 61 + number] = ago(60 - number); there.tell('episodes', at=ago(60 - number))
            bulk = getattr(kodi.cache, watch.SERVICES[kodi.name].keeper).set_bulk_tvshow_watched
            with patch.object(getattr(kodi.cache, watch.SERVICES[kodi.name].keeper), 'set_bulk_tvshow_watched', side_effect=fault):
                times = kodi.times()
                self.assertEqual((kodi.sync(), kodi.times()), ('failed', times))
            self.assertEqual((kodi.sync(), kodi.history(), kodi.sync()), ('success', there.watched, 'not needed'))

    @both
    def test_nothing_is_read_to_its_end_while_kodi_closes(self, kodi, there):
        there.tell('episodes')
        times, asked = kodi.times(), []
        monitor = types.SimpleNamespace(abortRequested=lambda: asked.append(1) or len(asked) > 2)
        self.assertEqual((kodi.sync(monitor=monitor), kodi.times()), ('failed', times))
        self.assertLessEqual(len(there.asked), 2)

    @both
    def test_two_at_the_same_moment(self, kodi, there):
        there.watched[2, 2, 61] = ago(60)
        there.tell('episodes')
        other = Kodi(self.folder, kodi.name, there)
        inside, go = threading.Event(), threading.Event()
        line = kodi.account.line
        def slow(path, params, *more):
            if 'watched' in path: inside.set(); go.wait(5)
            return line(path, params, *more)
        kodi.api.line = slow
        answers = {}
        with patch.dict(sys.modules, kodi.modules):
            one, two = watch._Sync(kodi.name, kodi.api.__dict__), watch._Sync(kodi.name, other.api.__dict__)
            first = threading.Thread(target=lambda: answers.update(first=one.run())); first.start(); inside.wait(5)
            second = threading.Thread(target=lambda: answers.update(second=two.run())); second.start(); time.sleep(.3)
            self.assertEqual(answers, {})
            go.set(); first.join(10); second.join(10)
        self.assertEqual(answers, {'first': 'success', 'second': 'not needed'})
        self.assertEqual(kodi.history(), there.watched)

    def test_another_pov_goes_on_as_it_is(self):
        for name in ('mdblist', 'trakt'):
            kodi = Kodi(self.folder, name)
            del kodi.api.__dict__[watch.SERVICES[name].paused]
            native = dict(kodi.api.__dict__)
            with patch.dict(sys.modules, dict(kodi.modules, xbmc=types.SimpleNamespace(Monitor=Mock()))):
                self.assertIsNone(watch.enter(name, kodi.api.__dict__))
                self.assertIsNone(watch.enter(name, kodi.api.__dict__, force_update=True))
            self.assertEqual(kodi.api.__dict__, native)

    @both
    def test_everybody_else_has_povs_own_functions(self, kodi, there):
        there.hurt = [['last_activities', 1]]
        self.assertIsNone(kodi.api.__dict__[watch.SERVICES[kodi.name].activity]())
        keeper = getattr(kodi.cache, watch.SERVICES[kodi.name].keeper)()
        keeper.set_bulk_tvshow_watched([])
        self.assertEqual(kodi.history(), {})


class SomebodyElse(Case):
    """The Account Manager and a phone write another account into POV and throw nothing away."""

    def next(self, kodi, name='somebody else', **watched_at):
        other = Account(kodi.name)
        other.watched = dict(watched_at.pop('watched', {}))
        other.times = dict.fromkeys(other.times, '')
        for what, at in watched_at.items(): other.times[what] = at
        kodi.settings.update({kodi.name + '_user': name, kodi.name + '.token': 'token of ' + name})
        kodi.account, kodi.api.line = other, other.line
        return other

    @both
    def test_nothing_of_the_one_before_stays(self, kodi, there):
        kodi.stop_at(3, 2, 61, 40.0, 900, ago(3000))              # never sent: it is the other one's too
        with kodi.con() as con: con.execute('INSERT INTO %s VALUES ("a list of theirs", "[]")' % watch.SERVICES[kodi.name].table)
        for hour, more in enumerate((60, 20 * DAY)):              # watched after the other one's last time, and long before it
            with self.subTest(newest=more), patch.object(watch, 'MANY', 2):
                other = self.next(kodi, 'viewer %d' % hour, watched={(9, 1, n): ago(more + n * 60) for n in range(1, 6)}, episodes=ago(more))
                self.assertEqual((kodi.sync(hurry=True), kodi.history(), kodi.history('movie'), kodi.places()), ('success', other.watched, {}, {}))
                self.assertFalse(any('since' in params for path, params in other.asked))
                self.assertTrue(kodi.last.visible)
                with kodi.con() as con: self.assertEqual(con.execute('SELECT count(*) FROM %s WHERE id LIKE "a list%%"' % watch.SERVICES[kodi.name].table).fetchone(), (0,))
                self.assertEqual(kodi.sync(), 'not needed')

    def test_an_account_that_has_watched_nothing(self):
        kodi = self.device('mdblist')
        other = self.next(kodi)
        other.activities = lambda: dict.fromkeys(Account('mdblist').activities(), '')
        self.assertEqual((kodi.sync(), kodi.history(), kodi.history('movie'), kodi.last.visible), ('not needed', {}, {}, True))
        self.assertEqual((kodi.sync(), kodi.last.visible), ('not needed', False))

    @both
    def test_the_same_one_with_a_new_token(self, kodi, there):
        kodi.stop_at(3, 2, 61, 40.0, 900, ago(3000))
        kodi.settings.update({kodi.name + '.token': 'renewed', kodi.name + '_user': ' Viewer '})
        self.assertEqual((kodi.sync(), kodi.history(), list(kodi.places())), ('not needed', there.watched, [(3, 2, 61)]))

    @both
    def test_a_question_alone_throws_nothing_away(self, kodi, there):
        """The keeper asks beside POV's own round, and before the new history has come."""
        self.next(kodi)
        with patch.dict(sys.modules, kodi.modules):
            for _ in range(2): self.assertTrue(watch._Sync(kodi.name, kodi.api.__dict__).another())
        self.assertEqual(kodi.history(), there.watched)

    @both
    def test_while_nobody_is_connected_everything_stays(self, kodi, there):
        times = kodi.times()
        kodi.settings[kodi.name + '_user'] = ''
        self.assertEqual((kodi.sync(), kodi.times(), kodi.history()), ('no account', times, there.watched))

    @both
    def test_when_the_reading_fails_it_is_read_from_the_beginning(self, kodi, there):
        other = self.next(kodi, watched={(9, 1, 1): ago(20 * DAY)}, episodes=ago(20 * DAY))
        other.hurt = [['/sync/watched', 9]]
        self.assertEqual((kodi.sync(), kodi.history(), kodi.times()), ('failed', {}, None))
        other.hurt = []
        self.assertEqual((kodi.sync(), kodi.history()), ('success', other.watched))

    @both
    def test_a_history_nobody_has_signed_yet(self, kodi, there):
        with kodi.con() as con: con.execute('DELETE FROM %s WHERE id = ?' % watch.SERVICES[kodi.name].table, (watch.WHOSE,))
        self.assertEqual((kodi.sync(), kodi.history()), ('not needed', there.watched))
        other = self.next(kodi, watched={(9, 1, 1): ago(20 * DAY)}, episodes=ago(20 * DAY))
        self.assertEqual((kodi.sync(), kodi.history()), ('success', other.watched))

    @both
    def test_an_account_without_a_name_gets_it_inside_povs_sync(self, kodi, there):
        """pov_mdblist_patch_logic.heal_mdblist_account_if_needed is the first thing in it."""
        api = kodi.api.__dict__
        native, setting = api[watch.SERVICES[kodi.name].sync], kodi.name + '_user'
        for name, whose in (('viewer', there), ('somebody else', None)):
            whose = whose or self.next(kodi, watched={(9, 1, 1): ago(20 * DAY)}, episodes=ago(20 * DAY))
            kodi.settings[setting] = ''
            with patch.dict(sys.modules, kodi.modules): self.assertFalse(watch._Sync(kodi.name, api).another(clear=True))
            def healed(**more):
                kodi.settings[setting] = name
                return native(**more)
            with patch.dict(api, {watch.SERVICES[kodi.name].sync: healed}): kodi.sync()
            self.assertEqual(kodi.history(), whose.watched)

    def test_the_lists_of_the_one_before_are_thrown_away_but_not_whose_history_it_is(self):
        """pov_mdblist_patch_logic empties mdbl_data at a new token, when a list is opened: then nothing says whose history stands beside it."""
        kodi = self.device('mdblist')
        other = self.next(kodi, watched={(9, 1, 1): ago(20 * DAY)}, episodes=ago(20 * DAY))
        cache = types.ModuleType('caches.mdbl_cache')
        cache.MC_BASE_GET, cache.MC_BASE_SET = 'SELECT data FROM mdbl_data WHERE id = ?', 'INSERT OR REPLACE INTO mdbl_data (id, data) VALUES (?, ?)'
        with kodi.con() as con, patch.dict(sys.modules, dict(kodi.modules, caches=types.SimpleNamespace(mdbl_cache=cache), **{'caches.mdbl_cache': cache})):
            self.assertEqual(strict._cache_list_with_cursor(lambda url: {'items': []}, 'mdbl_my_lists', '', con.cursor()), {'items': []})
        self.assertIsNone(kodi.times())
        self.assertEqual((kodi.sync(), kodi.history(), kodi.history('movie')), ('success', other.watched, {}))


class TwoClocks(Case):
    @both
    def test_a_time_that_has_not_come_yet_is_no_moment_ago(self, kodi, there):
        kodi.mark(2, 2, 61, ago(-5 * 3600))                 # the clock of this device was wrong
        there.watched[3, 2, 61] = ago(60); there.tell('episodes')
        self.assertEqual((kodi.sync(), kodi.history(), kodi.sync()), ('success', there.watched, 'not needed'))

    @both
    def test_a_little_further_in_the_same_minutes(self, kodi, there):
        for percent, at in ((40.0, 100), (44.0, 60)):
            there.places[2, 2, 5] = (percent, ago(at), 11); there.tell('places', at=ago(at - 1))
            self.assertEqual(kodi.sync(), 'success')
            self.assertEqual(float(kodi.places()[2, 2, 5][0]), percent)

    @both
    def test_one_playback_is_one_and_the_same_on_both_clocks(self, kodi, there):
        kodi.mark(4, 2, 61, ago(4000))
        there.watched[4, 2, 61] = ago(3800)          # the service noted it when the request came
        there.tell('episodes')
        before = kodi.history()
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual((kodi.history(), kodi.last.visible), (before, False))
        there.watched[4, 2, 61] = ago(200)           # watched again elsewhere
        there.tell('episodes', at=ago(-2))
        self.assertEqual((kodi.sync(), kodi.last.changed, kodi.history()), ('success', 1, there.watched))

    @both
    def test_what_was_marked_here_a_moment_ago_is_not_taken_away(self, kodi, there):
        there.places[1, 2, 61] = (30.0, ago(30), 7)
        there.tell('episodes', 'places')             # (something else moved the time)
        kodi.mark(2, 2, 61, ago(20))
        self.assertEqual(kodi.sync(), 'success')
        self.assertIn((2, 2, 61), kodi.history())
        self.assertIn((1, 2, 61), kodi.places())
        there.watched[2, 2, 61] = ago(20)
        self.assertEqual((kodi.sync(), kodi.last.changed), ('success', 0))      # asked again; the service has it now
        self.assertEqual(kodi.sync(), 'not needed')
        kodi.mark(3, 2, 61, ago(20))
        there.tell('episodes', at=ago(-3))
        with patch.object(watch.time, 'time', return_value=NOW + 400): kodi.sync()
        self.assertNotIn((3, 2, 61), kodi.history())                            # minutes later the service is right

    @both
    def test_the_exact_second_kept_here_stays_and_gets_the_services_number(self, kodi, there):
        kodi.stop_at(2, 2, 61, '41.3', '1234.5', ago(400))
        there.places[2, 2, 61] = (41.0, ago(390), 77)
        there.tell('places')
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual(kodi.places(), {(2, 2, 61): ('41.3', '1234.5', ago(400), 77)})
        self.assertFalse(kodi.last.visible)
        there.places[2, 2, 61] = (78.0, ago(10), 78)                            # seen on further elsewhere
        there.tell('places', at=ago(-2))
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual(kodi.places(), {(2, 2, 61): ('78.0', '0', ago(10), 78)})
        self.assertTrue(kodi.last.visible)
        there.places.clear()
        there.tell('places', at=ago(-4))
        self.assertEqual((kodi.sync(), kodi.places()), ('success', {}))

    @both
    def test_a_place_that_never_reached_the_service_stays(self, kodi, there):
        kodi.stop_at(1, 2, 61, '20', '500', ago(2 * DAY))        # stopped here without a line
        kodi.stop_at(2, 2, 61, '20', '500', ago(20 * DAY))       # long ago
        kodi.stop_at(3, 2, 60, '20', '500', ago(30 * DAY - 1))   # watched since, or at the same time
        kodi.stop_at(4, 2, 60, '20', '500', ago(5 * DAY - 200))
        kodi.stop_at(5, 2, 61, '60', '900', ago(DAY))            # further than what the service has
        there.places[5, 2, 61] = (10.0, ago(3 * DAY), 5)
        there.tell('places')
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual({k: v[1] for k, v in kodi.places().items()}, {(1, 2, 61): '500', (5, 2, 61): '900'})
        self.assertEqual(kodi.sync(), 'not needed')
        there.places[5, 2, 61] = (80.0, ago(100), 6)
        there.tell('places', at=ago(-2)); kodi.sync()
        self.assertEqual(kodi.places()[5, 2, 61][0], '80.0')

    @both
    def test_a_place_kept_here_a_moment_ago_waits_for_the_service(self, kodi, there):
        kodi.stop_at(1, 2, 60, '20', '500', ago(10))             # seen before, begun again now
        there.tell('places')
        self.assertEqual((kodi.sync(), list(kodi.places())), ('success', [(1, 2, 60)]))
        there.places[1, 2, 60] = (20.0, ago(8), 9)
        self.assertEqual((kodi.sync(), kodi.places()[1, 2, 60][3]), ('success', 9))

    @both
    def test_the_same_for_films(self, kodi, there):
        there.films[701] = ago(500)
        there.film_places[702] = (33.0, ago(40), 4)
        there.tell('films', 'film_places')
        self.assertEqual(kodi.sync(), 'success')
        self.assertEqual((set(kodi.history('movie')), kodi.places('movie')), ({(700, '', ''), (701, '', '')}, {(702, '', ''): ('33.0', '0', ago(40), 4)}))
        self.assertEqual(kodi.history(), there.watched)
        there.films.clear(); there.film_places.clear(); there.tell('films', 'film_places', at=ago(-2)); kodi.sync()
        self.assertEqual((kodi.history('movie'), kodi.places('movie')), ({}, {}))

    def test_a_place_with_the_identifier_of_the_documentation(self):
        kodi = Kodi(self.folder, 'mdblist')
        rows = [{'type': 'episode', 'show': {'ids': {'tmdbid': 9}}, 'episode': {'season': 1, 'number': 2}, 'progress': 30.0, 'paused_at': ago(60), 'id': 3}]
        line = kodi.api.line
        kodi.api.line = lambda path, params: {'items': rows} if 'playback' in path else line(path, params)
        self.assertEqual((kodi.sync(), list(kodi.places())), ('success', [(9, 1, 2)]))


class OnlyWhatIsNew(Case):
    """MDBList can say what was watched since a moment: one page in place of fifteen for one episode."""

    def setUp(self):
        super().setUp()
        patch.object(watch, 'MANY', 200).start()
        self.kodi = Kodi(self.folder, 'mdblist')
        self.there = self.kodi.account
        for show in range(1, 6):
            for episode in range(1, 61): self.there.watched[show, 1, episode] = ago((show + 1) * DAY + (60 - episode) * 3600)
        self.there.tell('episodes', at=ago(DAY))
        self.kodi.sync()
        self.there.asked.clear()

    def whole(self):
        return [False] * -(-len(self.there.watched) // self.there.page)

    def reads(self, **more):
        self.there.asked.clear()
        self.assertEqual(self.kodi.sync(**more), 'success')
        return ['since' in params for path, params in self.there.asked if 'watched' in path]

    def test_an_episode_from_elsewhere_costs_one_question(self):
        self.there.watched[3, 2, 1] = ago(60)
        self.there.watched[2, 1, 9] = ago(50)                       # and an old one watched again
        self.there.tell('episodes')
        self.assertEqual(self.reads(), [True])
        self.assertEqual((self.kodi.history(), self.kodi.last.changed), (self.there.watched, 2))

    def test_what_was_watched_on_this_device_explains_the_time(self):
        self.there.watched[3, 2, 1] = ago(60)
        self.kodi.mark(3, 2, 1, ago(61))
        self.there.tell('episodes')
        self.assertEqual((self.reads(), self.kodi.last.visible), ([True], False))

    def test_an_episode_added_with_an_old_date(self):
        self.there.watched[3, 2, 1] = ago(DAY - 30)                 # (between the margin and the stored time)
        self.there.tell('episodes', at=ago(DAY - 40)); self.kodi.sync()
        self.there.watched[3, 2, 2] = ago(DAY - 20)
        self.there.tell('episodes')
        self.assertEqual((self.reads(), self.kodi.history()), ([True], self.there.watched))

    def test_an_episode_taken_back_needs_the_whole_history(self):
        del self.there.watched[3, 1, 60]
        self.there.tell('episodes')
        self.assertEqual(self.reads(), [True] + self.whole())
        self.assertEqual(self.kodi.history(), self.there.watched)

    def test_a_service_that_does_not_know_the_question(self):
        self.there.knows_since = False
        self.there.watched[3, 2, 1] = ago(60)
        self.there.tell('episodes')
        self.assertEqual(self.reads(), [True] + self.whole())
        self.assertEqual(self.kodi.history(), self.there.watched)

    def test_once_a_day_the_whole_but_not_when_the_viewer_has_just_come(self):
        gone = (3, 1, 60)
        self.there.watched[3, 2, 1] = ago(60)
        del self.there.watched[gone]                                # both at once: the new one explains the time
        self.there.tell('episodes')
        self.assertEqual((self.reads(), gone in self.kodi.history()), ([True], True))
        with patch.object(watch.time, 'time', return_value=NOW + watch.WHOLE_S + 60):
            self.there.watched[3, 2, 2] = ago(-5)
            self.there.tell('episodes', at=ago(-5))
            self.assertEqual((self.reads(hurry=True), gone in self.kodi.history()), ([True], True))
            self.there.watched[3, 2, 3] = ago(-10)
            self.there.tell('episodes', at=ago(-10))
            self.assertEqual((self.reads(), gone in self.kodi.history()), (self.whole(), False))
        self.assertEqual(self.kodi.history(), self.there.watched)

    def test_once_a_day_the_whole_also_when_no_time_has_moved(self):
        gone = (3, 1, 60)
        self.there.films[700] = ago(3 * DAY); self.there.tell('films', at=ago(DAY)); self.kodi.sync()
        del self.there.watched[gone]                                # ...in the same second as something else was watched
        keeper = watch.Keeper(types.SimpleNamespace(abortRequested=lambda: False))
        keeper.ask = lambda name, api, utils: self.there.activities()
        hidden = types.SimpleNamespace(prefetch_once=Mock(return_value=False), still_true=Mock())
        def look(later, **more):
            self.there.asked.clear()
            keeper.__dict__.update(asked=1.0, back=False, saving=False); keeper.__dict__.update(more)
            with patch.dict(sys.modules, dict(self.kodi.modules, pov_continue_watching=hidden)), patch.object(watch, 'tell') as tell, \
                    patch.object(watch.time, 'time', return_value=NOW + later):
                keeper.look()
            return [params['mediatype'] for path, params in self.there.asked if 'watched' in path], tell.call_count
        self.assertEqual(look(watch.WHOLE_S - 60), ([], 0))
        for busy in ({'asked': None}, {'back': True}, {'saving': True}):          # just come, or few questions left for today
            self.assertEqual(look(watch.WHOLE_S + 60, **busy), ([], 0))
        self.assertIn(gone, self.kodi.history())
        self.assertEqual(look(watch.WHOLE_S + 60), (['movie'] + ['episode'] * len(self.whole()), 1))
        self.assertEqual(self.kodi.history(), self.there.watched)
        self.assertEqual(look(watch.WHOLE_S + 400), ([], 0))
        self.assertEqual(look(2 * watch.WHOLE_S + 70), (['movie'] + ['episode'] * len(self.whole()), 0))
        with self.kodi.con() as con: con.execute('ALTER TABLE watched_status ADD COLUMN more text')
        native = self.kodi.api._row
        self.kodi.api._row = lambda item, *more: native(item, *more) + ('more',)
        self.kodi.api.mdbl_indicators_movies = lambda: None         # (a POV that keeps more: read once a day all the same)
        self.there.films.clear(); self.there.times['films'] = ''
        self.assertEqual(look(4 * watch.WHOLE_S)[0], ['episode'] * len(self.whole()))
        self.assertEqual(look(4 * watch.WHOLE_S + 400), ([], 0))
        with patch.object(watch._Sync, 'run') as run: look(4 * watch.WHOLE_S + 800)
        self.assertFalse(run.called)                                # (somebody who has never watched a film: nothing of that is missing)

    def test_a_history_of_one_page_is_read_whole(self):
        with patch.object(watch, 'MANY', 1000):
            self.there.watched[3, 2, 1] = ago(60)
            self.there.tell('episodes')
            self.assertEqual(self.reads(), self.whole())

    def test_a_history_povs_own_way_wrote_is_read_whole_once(self):
        for number, hurry in ((1, False), (3, True)):
            with self.kodi.con() as con: con.execute('DELETE FROM mdbl_data WHERE id = ?', (watch.WHOLE,))
            self.there.watched[3, 2, number] = ago(60 - number)
            self.there.tell('episodes', at=ago(-number))
            self.assertEqual(self.reads(hurry=hurry), self.whole())
            self.there.watched[3, 2, number + 1] = ago(-1 - number)
            self.there.tell('episodes', at=ago(-1 - number))
            self.assertEqual(self.reads(hurry=hurry), [True])

    def test_a_pov_that_keeps_more_gets_the_whole_history_and_never_a_part(self):
        native = self.kodi.api._row
        self.kodi.api._row = lambda item, *more: native(item, *more) + ('more',)
        before, times = self.kodi.history(), self.kodi.times()
        self.there.watched[3, 2, 1] = ago(60)
        self.there.tell('episodes')
        self.assertEqual((self.kodi.sync(), self.kodi.history(), self.kodi.times()), ('failed', before, times))
        with self.kodi.con() as con: con.execute('ALTER TABLE watched_status ADD COLUMN more text')
        self.assertEqual((self.reads(hurry=True), self.kodi.history()), (self.whole(), self.there.watched))



class Evening:
    """Kodi's clocks, the viewer's presses and the films, as Keeper.due() sees them."""

    def __init__(self, case):
        self.mono, self.wall, self.idle, self.asleep, self.film, self.then = 1000.0, NOW, 0, False, False, None
        self.settings = json.dumps({'watched_indicators': '0', 'trakt_user': '', 'mdblist_user': '', 'autoplay': 'false'})
        clock = types.SimpleNamespace(monotonic=lambda: self.mono, time=lambda: self.wall,
                                      strftime=lambda form: time.strftime(form, time.localtime(self.wall)))
        case.addCleanup(patch.object(watch, 'time', clock).start() and patch.stopall)
        window = types.SimpleNamespace(getProperty=lambda name: self.settings if name == 'pov_settings' else
                                       'true' if self.asleep and name == 'pov_pause_services' else '')
        patch.dict(sys.modules, {
            'xbmc': types.SimpleNamespace(getGlobalIdleTime=lambda: self.idle, Player=Mock()), 'xbmcgui': types.SimpleNamespace(Window=lambda number: window),
            'pov_list_snapshot': types.SimpleNamespace(_film_plays=lambda player, window: self.film)}).start()
        self.keeper, self.begun, self.asked = watch.Keeper(Mock()), self.mono, []

    def go(self, seconds, press=0, answer=None):
        """`seconds` of Kodi, a key every `press` seconds; when it asked, in seconds since the beginning of this stretch."""
        begun, asked = self.mono, []
        while self.mono - begun < seconds:
            self.mono += 2; self.wall += 2; self.idle += 2
            if press and (self.mono - begun) % press < 2: self.idle = 0
            if self.keeper.due():
                asked.append(int(self.mono - begun))
                self.keeper.missed(answer) if answer else self.keeper.answered()
            if self.then: self.then()
        return asked


class WhenItAsks(Case):
    def setUp(self):
        super().setUp()
        self.evening = Evening(self)
        self.go = self.evening.go

    def test_at_once_and_then_every_five_minutes_of_use(self):
        self.assertEqual(self.go(1000, press=50), [2, 302, 602, 902])

    def test_when_nobody_is_there_it_rests_and_a_key_brings_it_back(self):
        self.go(2, press=1)
        asked = self.go(4 * 3600)
        self.assertEqual((len(asked), asked[-1] <= 1800), (5, True))
        self.evening.idle = 0
        self.assertEqual(self.go(4), [2])

    def test_back_after_two_minutes_but_not_a_moment_after_the_last_question(self):
        self.go(100, press=20)                         # asked at 2
        self.go(130)
        self.evening.idle = 0
        self.assertEqual(self.go(10), [2])
        self.evening.idle = 130; self.go(2); self.evening.idle = 0
        self.assertEqual(self.go(100, press=10), [50])  # the last answer is a minute old by then

    def test_a_streamer_that_wakes_up_asks_before_a_key_is_pressed(self):
        self.go(4, press=1); self.go(200)
        self.evening.wall += 3 * 3600                  # Android's clock of Kodi stands while the device sleeps
        self.assertEqual(self.go(100), [2])
        for frozen in (1000, 100):
            self.evening.mono += frozen; self.evening.wall += frozen  # the app was frozen
            self.assertEqual(self.go(100), [2])

    def test_whoever_ends_the_screensaver_is_back(self):
        self.go(100, press=5)
        self.evening.asleep = True
        self.assertEqual(self.go(20, press=5), [])
        self.evening.asleep = False
        self.assertEqual(self.go(20, press=5), [2])

    def test_not_while_kodi_sleeps_nor_while_a_film_plays(self):
        self.go(4, press=1)
        self.evening.asleep = True
        self.evening.wall += 9000
        self.assertEqual(self.go(400), [])
        self.evening.asleep = False
        self.assertEqual(self.go(4), [2])
        self.evening.film = True
        self.assertEqual(self.go(7200, press=600), [])
        self.evening.film = False
        self.assertEqual(self.go(100, press=10), [30])  # POV tells the service first

    def test_a_question_that_failed_comes_again_soon_and_then_seldom(self):
        self.assertEqual(self.go(500, press=50, answer=OSError()), [2, 8, 24, 54, 114, 414])
        self.assertEqual(self.go(400, press=50), [214])
        self.assertEqual((self.evening.keeper.failed, self.evening.keeper.asked is None), (0, False))
        self.go(400, press=50, answer=OSError()); self.evening.idle = 1800
        self.assertEqual(self.go(3600, answer=OSError()), [])              # nobody waits for it

    def test_nobody_there_and_no_answer(self):
        """The line is down, or the connection ran out: not three hundred questions a day."""
        asked = self.go(86400, answer=OSError())
        self.assertEqual((asked[:5], len(asked), asked[-1] <= 1800), ([2, 8, 24, 54, 114], 10, True))
        self.evening.idle = 0
        self.assertEqual(self.go(4), [2])                                  # whoever comes is answered at once
        self.go(8 * 3600); self.evening.wall += 9 * 3600                   # the same after a night: it woke up, and there is no line
        self.assertEqual(self.go(86400, answer=OSError()), [2, 8, 24, 54, 114])
        self.evening.idle = 0
        self.assertEqual(self.go(4), [2])

    def test_it_keeps_away_as_long_as_the_service_says(self):
        self.assertEqual(self.go(1000, press=50, answer=watch.Unavailable('HTTP 429', 600)), [2, 602])

    def test_an_account_that_has_just_been_connected_is_asked_at_once(self):
        self.go(20, press=5)
        for change, asked in (({'mdblist_user': 'viewer', 'mdblist.token': 'one', 'watched_indicators': '2'}, [4]), ({'autoplay': 'true'}, []),
                              ({'mdblist.token': 'two'}, [4]), ({'watched_indicators': '1'}, [4])):
            with self.subTest(change=sorted(change)):
                before, self.evening.settings = self.evening.settings, ''          # POV is putting them together anew
                self.assertEqual(self.go(4, press=2), [])
                self.evening.settings = json.dumps(dict(json.loads(before), **change))
                self.assertEqual(self.go(30, press=5), asked)

    def test_a_new_account_does_not_wait_for_what_the_one_before_was_told(self):
        self.go(4, answer=watch.Unavailable('HTTP 429', 3600))
        self.assertEqual(self.go(400, press=50), [])
        self.evening.settings = json.dumps({'watched_indicators': '1', 'trakt_user': 'viewer'})
        self.assertEqual(self.go(100, press=50), [4])

    def test_a_new_account_does_not_pay_for_what_failed_before_it(self):
        failed = watch.Unavailable('no line')
        self.assertEqual(self.go(1000, press=50, answer=failed)[-3:], [114, 414, 714])          # (every five minutes by now)
        self.evening.settings = json.dumps({'watched_indicators': '1', 'trakt_user': 'viewer'})
        self.assertEqual(self.go(60, press=50, answer=failed), [4, 10, 26, 56])

    def test_not_in_the_middle_of_an_account(self):
        """Its token, its name and the rest are written one after the other: no question with the one's token and the other's name."""
        self.go(20, press=5)
        asked = []
        for change in ({'mdblist.token': 'two'}, {'mdblist_user': 'somebody else'}, {'watched_indicators': '2'}):
            self.evening.settings = json.dumps(dict(json.loads(self.evening.settings), **change))
            asked.append(self.go(2, press=1))
        self.assertEqual((asked, self.go(2, press=1)), ([[], [], []], [2]))

    def test_settings_nobody_can_read_are_no_new_account(self):
        self.go(20, press=5)
        before = self.evening.settings
        for text in ('not whole {', '[]', before):
            self.evening.settings = text
            self.assertEqual(self.go(20, press=5), [])
        self.evening.settings = json.dumps({'watched_indicators': '1'})
        self.assertEqual(self.go(20, press=5), [4])

    def test_few_questions_left_for_today(self):
        self.go(4, press=1)
        self.evening.keeper.saving = True
        self.assertEqual(self.go(1000, press=50), [])
        self.go(130); self.evening.idle = 0
        self.assertEqual(self.go(4), [2])


class WhatItDoes(Case):
    def setUp(self):
        super().setUp()
        self.kodi = self.device('mdblist')
        self.there = self.kodi.account
        self.hidden = types.SimpleNamespace(prefetch_once=Mock(return_value=False), still_true=Mock())
        patch.dict(sys.modules, dict(self.kodi.modules, pov_continue_watching=self.hidden)).start()
        self.tell = patch.object(watch, 'tell', return_value=True).start()
        self.keeper = watch.Keeper(types.SimpleNamespace(abortRequested=lambda: False))
        self.keeper.ask = Mock(side_effect=lambda name, api, utils: self.there.activities())

    def test_nothing_moved_is_one_small_question(self):
        with patch.object(watch._Sync, 'run') as run: self.keeper.look()
        self.assertFalse(run.called)
        self.assertEqual((self.keeper.ask.call_count, self.there.asked, self.tell.call_count), (1, [], 0))
        self.assertIsNotNone(self.keeper.asked)

    def test_an_episode_from_elsewhere_is_written_and_told_once(self):
        self.there.watched[4, 2, 61] = ago(60); self.there.tell('episodes')
        self.keeper.look()
        self.assertEqual((self.kodi.history(), self.tell.call_count), (self.there.watched, 1))
        self.assertNotIn('/sync/last_activities', [path for path, params in self.there.asked])      # (the answer it has is used)
        self.keeper.look()
        self.assertEqual(self.tell.call_count, 1)

    def test_what_changes_nothing_on_the_screen_is_not_told(self):
        self.there.watched[4, 2, 61] = ago(60); self.there.tell('episodes')
        self.kodi.mark(4, 2, 61, ago(65))
        self.keeper.look()
        self.assertEqual((self.keeper.asked is None, self.tell.call_count), (False, 0))

    def test_a_list_that_changed_elsewhere_is_told(self):
        self.there.tell('lists')
        self.keeper.look()
        self.assertEqual(self.tell.call_count, 1)

    def test_a_history_that_does_not_come_whole_is_asked_for_more_and_more_seldom(self):
        self.there.watched[4, 2, 61] = ago(60); self.there.tell('episodes')
        self.there.hurt = [['/sync/watched', 99]]
        waits = []
        for _ in range(5):
            with self.assertRaises(watch.Unavailable) as said: self.keeper.look()
            waits.append(said.exception.wait); self.keeper.missed(said.exception)
        self.assertEqual(waits, [60, 300, 900, 1800, 1800])
        self.there.hurt = []
        self.keeper.look()
        self.assertEqual((self.kodi.history(), self.keeper.unread, self.keeper.failed), (self.there.watched, 0, 0))

    def test_povs_settings_and_databases_first(self):
        with patch.object(self.kodi.utils, 'get_property', lambda name: ''): self.keeper.look()
        with self.kodi.con() as con: con.execute('ALTER TABLE progress RENAME TO later')
        self.keeper.look()
        with patch.object(self.kodi.utils, 'mdbl_db', self.kodi.db + '.not'): self.keeper.look()
        self.assertEqual((self.keeper.ask.call_count, self.keeper.asked), (0, None))
        self.assertFalse(Path(self.kodi.db + '.not').exists())

    def test_without_an_account_there_is_nobody_to_ask(self):
        with patch.object(self.kodi.modules['modules'].settings, 'watched_indicators', lambda: 0): self.keeper.look()
        self.assertEqual((self.keeper.ask.call_count, self.keeper.asked is None), (0, False))

    def test_the_hidden_shows_are_read_when_they_changed(self):
        self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.hidden.still_true.call_count), (1, 0))
        self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.hidden.still_true.call_args_list[0][0]), (1, ('mdblist',)))
        self.there.tell('dropped')
        self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.tell.call_count), (2, 1))
        self.keeper.hidden_at -= 3601
        self.hidden.prefetch_once.return_value = True
        self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.tell.call_count), (3, 2))      # changed though nothing moved: told
        self.there.tell('dropped', at=ago(-5))
        self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.tell.call_count), (4, 3))      # (once is enough)

    def test_hidden_shows_that_could_not_be_read_are_not_called_good(self):
        self.keeper.look()
        self.there.tell('dropped')
        self.hidden.prefetch_once.return_value = None
        self.keeper.look(); self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.hidden.still_true.call_count), (3, 0))
        self.hidden.prefetch_once.return_value = True
        self.keeper.look(); told = self.tell.call_count; self.keeper.look()
        self.assertEqual((self.hidden.prefetch_once.call_count, self.hidden.still_true.call_count, told, self.tell.call_count), (4, 1, 2, 2))

    def test_another_account_is_read_though_none_of_its_times_is_newer(self):
        self.keeper.look()
        for name, watched in (('somebody else', {(9, 1, 1): ago(20 * DAY)}), ('nobody yet', {})):
            other = Account('mdblist')
            other.watched, other.times = watched, dict.fromkeys(other.times, '')
            if watched: other.tell('episodes', at=ago(20 * DAY))
            self.kodi.settings.update({'mdblist_user': name}); self.there = other; self.kodi.api.line = other.line
            told = self.tell.call_count
            self.keeper.look()
            self.assertEqual((self.kodi.history(), self.kodi.history('movie'), self.tell.call_count), (watched, {}, told + 1))
            self.keeper.look()
            self.assertEqual(self.tell.call_count, told + 1)

    def test_whose_history_it_is_stands_there_before_anything_moves(self):
        """The first question after the update: without the name nobody would know, tomorrow, that it is another one's."""
        with self.kodi.con() as con: con.execute('DELETE FROM mdbl_data WHERE id = ?', (watch.WHOSE,))
        self.keeper.look()
        with self.kodi.con() as con: self.assertEqual(con.execute('SELECT count(*) FROM mdbl_data WHERE id = ?', (watch.WHOSE,)).fetchone(), (1,))
        self.assertEqual((self.kodi.history(), self.tell.call_count), (self.there.watched, 0))

    def test_the_thread_goes_on_after_a_fault_and_ends_with_kodi(self):
        self.keeper.monitor = Mock(waitForAbort=Mock(side_effect=[False, False, True]))
        self.keeper.due, self.keeper.look = Mock(return_value=True), Mock(side_effect=[KeyError('a fault'), None])
        self.keeper.start(); self.keeper.start(); self.keeper.join(5)
        self.assertFalse(self.keeper.thread.is_alive())
        self.assertEqual((self.keeper.look.call_count, self.keeper.failed), (2, 1))
        self.assertEqual([c[0][0] for c in self.keeper.monitor.waitForAbort.call_args_list], [.5] * 3)

    def test_who_comes_back_is_seen_at_once(self):
        self.keeper.asked = 1.0
        for away, film, wait in ((False, None, 2.0), (True, None, .5), (True, self.keeper.now - 9, .5), (True, self.keeper.now, 2.0)):
            self.keeper.away, self.keeper.film_at = away, film
            self.keeper.monitor = Mock(waitForAbort=Mock(return_value=True))
            self.keeper.run()
            self.keeper.monitor.waitForAbort.assert_called_once_with(wait)

    def test_one_for_a_service(self):
        with patch.object(watch, '_keeper', [None]):
            one, two = object(), object()
            self.assertIs(watch.keeper(one), watch.keeper(one))
            self.assertIsNot(watch.keeper(two), watch.keeper(one))
        watch.Keeper(Mock()).join()                    # (never started)


class WhatIsMadeReady(Case):
    """The rows of what is being watched are built while nobody touches anything, before somebody opens them."""
    ROW, OTHER = '?mode=build_next_episode&widget_limit=40&name=x', '?mode=build_in_progress_episode&name=y'

    def setUp(self):
        super().setUp()
        self.evening = Evening(self)
        # (at noon: a quarter of an hour later is another day for whoever runs this shortly before midnight)
        self.evening.wall = time.mktime(time.localtime(NOW)[:3] + (12, 0, 0, 0, 0, -1))
        self.keeper, self.go = self.evening.keeper, self.evening.go
        self.old, self.files, self.served, self.others, self.adult, self.left, self.run = {}, 'a', '', False, True, 0, []
        window = types.SimpleNamespace(getProperty=lambda name: {
            'povil.rows': self.served, 'pov_pause_services': 'true' if self.evening.asleep else ''}.get(name, ''))
        self.saved = types.SimpleNamespace(
            _film_plays=lambda player, window: self.evening.film, _adult_profile=lambda: self.adult, _profile_dir=lambda xbmcvfs: 'profile',
            _store_dir=lambda profile: profile + '/store', _others_build=lambda store: self.others, _stat_sig=lambda profile: self.files,
            _versions=lambda xbmcaddon: 'versions', outdated=Mock(side_effect=lambda profile, versions: dict(self.old)),
            KILL_SWITCH=str(Path(self.kill().name) / 'off'), ROWS_PROPERTY='povil.rows', AHEAD='povil_ahead')
        patch.dict(sys.modules, {
            'pov_list_snapshot': self.saved, 'xbmcaddon': Mock(), 'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: path),
            'xbmcgui': types.SimpleNamespace(Window=lambda number: window),
            'xbmc': types.SimpleNamespace(getGlobalIdleTime=lambda: self.evening.idle, Player=Mock(),
                                          executebuiltin=lambda what: self.run.append((int(self.evening.mono - 1000), what)))}).start()
        self.keeper.unknown = lambda: self.left
        self.go(2, press=1)                            # (asked, and somebody has a finger on the remote)
        self.evening.then = self.keeper.prepare

    def kill(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        return folder

    def built(self):
        """what POV was started for since the last time, and when"""
        said = [(at, what.partition('pov/')[2].rstrip('")')) for at, what in self.run]
        self.assertTrue(all(what.startswith('RunPlugin("plugin://plugin.video.pov/?mode=') for _, what in self.run), self.run)
        self.run.clear()
        return said

    def test_an_old_row_is_built_once_and_when_nobody_touches_anything(self):
        self.old = {self.ROW: 'one'}
        self.go(40, press=2)
        self.assertEqual(self.built(), [])
        self.go(700)
        self.assertEqual(self.built(), [(46, self.ROW + '&povil_ahead=1')])         # (it may be that nothing came of it)
        self.assertEqual(self.saved.outdated.call_args[0], ('profile', 'versions'))

    def test_nothing_is_read_again_as_long_as_no_file_has_changed(self):
        self.go(900)
        self.assertEqual(self.saved.outdated.call_count, 1)
        self.files = 'b'
        self.go(40)
        self.assertEqual(self.saved.outdated.call_count, 2)
        self.evening.wall += 86400                     # another day: other words in the titles
        self.go(40)
        self.assertEqual(self.saved.outdated.call_count, 3)
        self.files = ''                                # (POV writes in them just now)
        self.go(100)
        self.assertEqual(self.saved.outdated.call_count, 3)

    def test_one_at_a_time_and_the_same_one_not_at_every_change(self):
        self.old = {self.ROW: 'one', self.OTHER: 'one'}
        self.go(30)
        first, second = self.built()
        self.assertEqual((first[1], second[1]), (self.ROW + '&povil_ahead=1', self.OTHER + '&povil_ahead=1'))
        self.assertEqual(second[0] - first[0], 10)
        for number in range(6):
            self.files = self.old[self.ROW] = 'change %d' % number
            self.go(20)
        times = [first[0]] + [at for at, _ in self.built()]
        self.assertEqual(len(times), 3)
        self.assertTrue(all(b - a >= 60 for a, b in zip(times, times[1:])), times)
        self.go(100)
        self.assertEqual(len(self.built()), 1)         # and the last change is not forgotten

    def test_not_beside_a_film_nor_beside_another_build_nor_just_when_a_row_was_shown(self):
        self.old = {self.ROW: 'one'}
        self.evening.film = True
        self.go(100)
        self.evening.film, self.evening.asleep = False, True
        self.go(100)
        self.evening.asleep, self.others = False, True
        self.go(100)
        self.assertEqual(self.built(), [])
        self.others, self.served = False, repr(self.evening.wall + 20)
        self.go(21)
        self.assertEqual(self.built(), [])
        self.go(12)
        self.assertEqual(len(self.built()), 1)

    def test_before_the_first_answer_and_where_nothing_is_saved_there_is_nothing_to_do(self):
        self.old, self.left = {self.ROW: 'one'}, 7
        self.keeper.asked = None
        with patch.object(self.keeper, 'due', return_value=False):
            self.keeper.busy, self.keeper.idle = False, 100
            self.go(100)
        self.keeper.asked, self.adult = self.evening.mono, False
        self.go(1000)
        self.assertEqual((self.built(), self.saved.outdated.call_count), ([], 0))
        self.keeper.rows_at, self.adult = 0, True
        Path(self.saved.KILL_SWITCH).touch()
        self.go(1000)
        self.assertEqual((self.built(), self.saved.outdated.call_count), ([], 0))

    def test_shows_nobody_knows_are_looked_at_while_that_helps(self):
        self.left = 50
        at = []
        for left in (50, 30, 10, 10, 10, 10, 10):
            self.left = left
            begun = self.evening.mono
            while not self.run: self.go(10)
            at.append(int(self.evening.mono - begun))
            self.assertEqual(self.built()[0][1], '?mode=build_next_episode&povil_ahead=look')
        self.assertEqual([round(n / 90) for n in at], [0, 1, 1, 1, 2, 4, 8])        # nothing came of the last ones: later each time
        self.left = 12                                 # a new show came
        while not self.run: self.go(10)
        self.built()
        begun, self.left = self.evening.mono, 3
        while not self.run: self.go(10)
        self.assertEqual(round((self.evening.mono - begun) / 90), 1)
        self.built()
        self.left = 0
        self.go(3000)
        self.assertEqual(self.built(), [])

    def test_the_pause_does_not_grow_for_ever(self):
        self.left = 5
        begun, times = self.evening.mono, []
        while self.evening.mono - begun < 5 * 86400: self.go(60)
        times = [at for at, _ in self.built()]
        self.assertAlmostEqual(times[-1] - times[-2], self.keeper.LOOK_MOST, delta=70)

    def test_who_is_unknown(self):
        shows = [{'id': n} for n in range(5)]
        known = types.SimpleNamespace(unknown=lambda rows: iter(rows[:3]))
        with patch.dict(sys.modules, {'pov_next_known': types.SimpleNamespace(Known=lambda folder: known, folder=lambda: 'x'),
                                      'caches': types.SimpleNamespace(watched_cache=types.SimpleNamespace(get_next_episodes=lambda number: shows if number == 2 else [])),
                                      'modules': types.SimpleNamespace(settings=types.SimpleNamespace(watched_indicators=lambda: 2))}):
            self.assertEqual(watch.Keeper.unknown(), 3)

    def test_a_fault_costs_a_pause_and_not_the_questions(self):
        said = patch.object(watch, '_log').start()
        self.keeper.monitor = Mock(waitForAbort=Mock(side_effect=[False] * 3 + [True]))
        self.keeper.look = Mock(side_effect=self.keeper.answered)
        self.keeper.prepare = Mock(side_effect=ZeroDivisionError())
        self.keeper.asked = None
        self.keeper.run()
        self.assertEqual((self.keeper.look.call_count, self.keeper.failed, self.keeper.rows_at), (1, 0, self.evening.mono + 600))
        self.assertIn('ZeroDivisionError', said.call_args[0][0])


class Question(Case):
    def server(self, *answers):
        requests, left = [], list(answers)
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
                status, headers, body = left.pop(0)
                self.send_response(status)
                for name, value in headers.items(): self.send_header(name, value)
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def log_message(self, *args): pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        self.base = 'http://127.0.0.1:%d' % server.server_port
        return requests

    def ask(self, name, *answers, native=None, keeper=None, **settings):
        class Client:                                  # the part of POV's TimeoutSession that is used
            def mount(self, base, adapter): pass
            def close(self): pass
            def request(self, method, url, params=None, headers=None, timeout=None):
                import urllib.error, urllib.parse, urllib.request
                url += '?' + urllib.parse.urlencode(params) if params else ''
                try: got = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(url, headers=headers), timeout=5)
                except urllib.error.HTTPError as error: got = error
                body = got.read()
                return types.SimpleNamespace(status_code=got.status, ok=got.status < 400, headers=got.headers, json=lambda: json.loads(body))
        requests = self.server(*answers)
        what = watch.SERVICES[name]
        api = types.SimpleNamespace(base_url=self.base, READ_TOKEN='client-id', **{what.activity: native or Mock(return_value=None)})
        settings = {name + '.token': 'token', **{k.replace('__', '.'): v for k, v in settings.items()}}
        self.keeper = keeper or watch.Keeper(Mock())
        session = types.SimpleNamespace(TimeoutSession=Client, HTTPAdapter=Mock())
        with patch.dict(sys.modules, {'modules': types.SimpleNamespace(session=session), 'modules.session': session,
                                      'pov_continue_watching': types.SimpleNamespace(_retry_after=lambda headers: float(headers.get('Retry-After', 60)))}):
            try: return self.keeper.ask(name, api, types.SimpleNamespace(get_setting=lambda key, fallback=None: settings.get(key, fallback))), requests
            except watch.Unavailable as error: return error, requests

    def test_it_asks_as_pov_does(self):
        got, requests = self.ask('trakt', (200, {}, {'all': 'x'}))
        self.assertEqual((got, requests[0][0]), ({'all': 'x'}, '/sync/last_activities'))
        self.assertEqual([requests[0][1].get(k) for k in ('authorization', 'trakt-api-key', 'trakt-api-version')], ['Bearer token', 'client-id', '2'])
        got, requests = self.ask('mdblist', (200, {'X-RateLimit-Remaining': '900'}, {'journal_at': 'x'}))
        self.assertEqual((got, requests[0][0]), ({'journal_at': 'x'}, '/sync/last_activities?append_to_response=liked_lists&apikey=token'))
        self.assertFalse(self.keeper.saving)
        got, requests = self.ask('mdblist', (200, {'X-RateLimit-Remaining': '40'}, {'journal_at': 'x'}), mdblist__refresh='r')
        self.assertEqual((requests[0][0], requests[0][1]['authorization']), ('/sync/last_activities?append_to_response=liked_lists', 'Bearer token'))
        self.assertTrue(self.keeper.saving)

    def test_a_connection_that_ran_out_is_renewed_by_povs_own_request(self):
        native = Mock(return_value={'journal_at': 'y'})
        got, requests = self.ask('mdblist', (401, {}, {}), native=native)
        self.assertEqual((got, native.call_count), ({'journal_at': 'y'}, 1))
        got, requests = self.ask('mdblist', (401, {}, {}), native=native, keeper=self.keeper)
        self.assertEqual((str(got), native.call_count), ('HTTP 401', 1))                       # refused for good: not at every question
        got, requests = self.ask('trakt', (401, {}, {}))
        self.assertIsInstance(got, watch.Unavailable)

    def test_no_answer_and_none_that_can_be_used(self):
        for answer, wait in (((429, {'Retry-After': '700'}, {}), 700), ((503, {}, {}), 0), ((200, {}, b'<html>'), 0), ((200, {}, []), 0), ((200, {}, {'x': 1}), 0)):
            got, requests = self.ask('mdblist', answer)
            self.assertEqual((type(got), got.wait, len(requests)), (watch.Unavailable, wait, 1))
            self.assertNotIn('token', str(got))
        got, requests = self.ask('mdblist', mdblist__token='')
        self.assertEqual((got.wait, requests), (watch.Keeper.EVERY, []))


class TheRows(Case):
    def tell(self, quiet=True, window=10000, folder=''):
        saved = types.SimpleNamespace(_wait_rows_quiet=Mock(return_value=quiet), _refresh_widgets=Mock())
        xbmc = types.SimpleNamespace(executebuiltin=Mock(), getInfoLabel=lambda name: folder if name == 'Container.FolderPath' else '')
        with patch.dict(sys.modules, {'pov_list_snapshot': saved, 'xbmc': xbmc, 'xbmcgui': types.SimpleNamespace(getCurrentWindowId=lambda: window)}):
            told = watch.tell()
        self.assertTrue(all(call[1] == {'wait': None} for call in saved._refresh_widgets.call_args_list))
        return told, saved._refresh_widgets.call_count, [c[0][0] for c in xbmc.executebuiltin.call_args_list]

    def test_the_rows_and_an_open_list_of_what_is_being_watched(self):
        self.assertEqual(self.tell(), (True, 1, []))
        self.assertEqual(self.tell(quiet=False), (False, 0, []))
        for folder, again in (('plugin://plugin.video.pov/?mode=build_next_episode&name=x', True), ('plugin://plugin.video.pov/?action=in_progress_movies&mode=build_movie_list', True),
                              ('plugin://plugin.video.pov/?mode=build_season_list', False), ('plugin://plugin.video.umbrella/?mode=build_next_episode', False)):
            self.assertEqual(self.tell(window=10025, folder=folder), (True, 1, ['Container.Refresh'] if again else []))
            self.assertEqual(self.tell(window=10000, folder=folder), (True, 1, []))         # (a row of the home)

    def test_povs_own_round_tells_them_too(self):
        kodi = self.device('mdblist')
        kodi.account.watched[4, 2, 61] = ago(60); kodi.account.tell('episodes')
        told = patch.object(watch, 'tell').start()
        with patch.dict(sys.modules, dict(kodi.modules, xbmc=types.SimpleNamespace(Monitor=lambda: None))):
            self.assertEqual(kodi.api.mdbl_sync_activities.__name__, 'mdbl_sync_activities')
            self.assertEqual(watch.enter('mdblist', kodi.api.__dict__, False, None), 'success')
            self.assertEqual(told.call_count, 0)                       # after a film POV itself asks the rows again
            kodi.account.watched[4, 2, 62] = ago(50); kodi.account.tell('episodes', at=ago(-2))
            self.assertEqual(watch.enter('mdblist', kodi.api.__dict__, False, True), 'success')
            self.assertEqual(watch.enter('mdblist', kodi.api.__dict__, False, True), 'not needed')
            self.assertEqual(told.call_count, 1)


class InPov(unittest.TestCase):
    """The three hooks, written by the Wizard's own engine into POV's lines."""

    @classmethod
    def setUpClass(cls):
        cls.config = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        spec = importlib.util.spec_from_file_location('watch_engine', PATCHES.parent / 'patch_engine.py')
        cls.engine = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=Mock())),
                                      'xbmc': types.SimpleNamespace(LOGERROR=3, LOGINFO=1, LOGWARNING=2), 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace()}):
            spec.loader.exec_module(cls.engine)

    def written(self, name, text):
        text, _, status = self.engine.PatchEngine([])._apply_single_patch(text, self.config[name], '\n')
        self.assertEqual(status, 'applied')
        return text

    def modules(self, ours):
        return patch.dict(sys.modules, {'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: path), 'pov_watch_sync': ours})

    def test_both_syncs_ask_us_first_and_go_on_alone_without_us(self):
        for name, function in (('mdblist', 'mdbl_sync_activities'), ('trakt', 'trakt_sync_activities')):
            text = 'def %s(force_update=False, init_callback=None):\n\tdone.append((force_update, init_callback))\n\treturn "their own"\n' % function
            scope = {'done': []}
            exec(self.written('pov_watch_sync_' + name, text), scope)
            enter = Mock(side_effect=['success', None])
            with self.modules(types.SimpleNamespace(enter=enter)):
                self.assertEqual((scope[function](init_callback=True), scope['done']), ('success', []))
                self.assertEqual((scope[function](True), scope['done']), ('their own', [(True, None)]))
            self.assertEqual([c[0] for c in enter.call_args_list], [(name, scope, False, True), (name, scope, True, None)])
            with self.modules(None): self.assertEqual(scope[function](), 'their own')            # the Wizard is just being exchanged

    def test_the_keeper_begins_with_the_service_and_ends_with_it(self):
        text = ('class Monitor:\n\tdef __call__(self):\n\t\tlogger(\'POV\', \'Settings Monitor Service Starting (%s)\' % ver)\n\t\tsteps.append("first steps")\n'
                '\t\ttry: threads = ()\n\t\texcept: threads = ()\n\t\tfor i in threads: i.start()\n\t\tsteps.append("the night")\n\t\tfor i in threads: i.join()\n')
        text = self.written('pov_continuation_service_prefetch', self.written('pov_watch_keeper', text))
        for ours in (True, False):
            steps = []
            one = types.SimpleNamespace(start=lambda: steps.append('start'), join=lambda: steps.append('join'))
            scope = {'steps': steps, 'logger': Mock(), 'ver': '1'}
            exec(text, scope)
            with self.modules(types.SimpleNamespace(keeper=lambda monitor: one) if ours else None): scope['Monitor']()()
            self.assertEqual(steps, ['start', 'first steps', 'start', 'the night', 'join'] if ours else ['first steps', 'the night'])

    def test_the_hook_of_before_starts_it_too(self):
        """After the update POV's service begins once more with the old hook: the Wizard writes the new one a moment later."""
        old, ours, monitor = load('pov_continue_watching'), Mock(), object()
        with self.modules(ours): old.service_prefetch(monitor)
        ours.keeper.assert_called_once_with(monitor)
        ours.keeper.return_value.run.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
