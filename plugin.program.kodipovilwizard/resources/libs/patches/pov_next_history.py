"""Where the viewer is in every show, read from POV's watched history through its own index.

POV itself takes the HIGHEST episode ever watched, and the time of that one. Whoever watches on other devices too sees
what this leaves out (a viewer, 28 Dec 2026: "most of the time it is not the last episode I watched"): an episode that
was begun and not finished does not count, one far ahead that was marked by mistake holds its show for ever, and a show
that is being watched again from its beginning is never offered. So the place is after the episode watched LAST, unless
somebody only looked again at an old one (_place), and an episode begun after that is the place itself (_begun).
Each row stays what POV expects: the episode BEFORE the one to offer; POV adds one.
"""
import time
from calendar import timegm

TOGETHER_S = 600            # marked in one go (a season, an import): one moment, and the highest of them counts
AGAIN_S = 3 * 86400         # watched so long after the episode that follows it: the show is being watched again
BEGUN, DONE = 2.0, 90.0     # per cent of an episode: less was opened by mistake, more was seen to its end

WINDOW_QUERY = '''
    SELECT media_id, title, last_played, season, episode
    FROM (
        SELECT *, ROW_NUMBER() OVER (
            PARTITION BY media_id ORDER BY season DESC, episode DESC
        ) AS r
        FROM watched_status
        WHERE db_type = ?
    ) AS t
    WHERE r = 1
'''

SEEK_QUERY = '''
    SELECT media_id, title, last_played, season, episode
    FROM watched_status
    WHERE rowid IN (
        SELECT (
            SELECT rowid FROM watched_status AS history
            WHERE history.db_type = ? AND history.media_id IS shows.media_id
            ORDER BY history.season DESC, history.episode DESC, history.rowid ASC
            LIMIT 1
        )
        FROM (SELECT DISTINCT media_id FROM watched_status WHERE db_type = ?) AS shows
    )
    ORDER BY media_id
'''


def _has_seek_index(cursor):
    if any(str(row[1]).lower() in ('rowid', '_rowid_', 'oid')
           for row in cursor.execute('PRAGMA table_info(watched_status)').fetchall()):
        return False
    expected = ('db_type', 'media_id', 'season', 'episode')
    for row in cursor.execute('PRAGMA index_list(watched_status)').fetchall():
        if not row[2] or (len(row) > 4 and row[4]):
            continue
        name = str(row[1]).replace('"', '""')
        columns = tuple(item[2] for item in cursor.execute('PRAGMA index_info("' + name + '")').fetchall())
        if columns == expected:
            # Preserve native tie order for legacy NULL episode rows. A custom
            # descending or collated index is not the official schema.
            keys = [item for item in cursor.execute('PRAGMA index_xinfo("' + name + '")').fetchall()
                    if len(item) > 5 and item[5]]
            if (len(keys) == 4 and all(not item[3] and item[4] == 'BINARY' for item in keys)):
                return True
    return False


def _epoch(text):
    """Seconds, from a time as POV keeps it: UTC in the services' histories (2026-12-29T02:35:07Z), the device's own
    time in the local one (2026-12-29 02:35:07). 0: it cannot be read."""
    try:
        text = str(text)
        parts = tuple(int(text[a:b]) for a, b in ((0, 4), (5, 7), (8, 10), (11, 13), (14, 16), (17, 19)))
        return timegm(parts + (0, 0, 0)) if text[10:11] == 'T' else int(time.mktime(parts + (0, 0, -1)))
    except (ValueError, OverflowError):
        return 0


def _place(watched, episodes_in):
    """The episode that counts as the last one watched, for a show whose highest episode is not its newest.
    watched: {(season, episode): seconds}. episodes_in(season): how many it has, None when nobody knows here."""
    def following(season, episode):
        """The episode after this one when it was watched too. None: that is the one to offer."""
        if (season, episode + 1) in watched:
            return season, episode + 1
        if (season + 1, 1) not in watched or any(s == season and e > episode for s, e in watched):
            return None
        count = episodes_in(season)
        return (season + 1, 1) if count is None or episode >= count else None

    def before(season, episode):
        if episode > 1:
            return season, episode - 1
        return max((key for key in watched if key[0] == season - 1), default=None)

    left = dict(watched)
    while left:
        newest = max(left.values())
        together = [key for key, at in left.items() if newest - at <= TOGETHER_S]
        last = max(together)
        after = following(*last)
        if after is None:
            return last
        if (len(together) == 1 and watched[after] and newest - watched[after] > AGAIN_S
                and watched.get(before(*last), 0) > watched[after]):
            return last                 # two in a row, both long after the one that follows: from here once more
        for key in together:            # somebody looked again at an old one: the place is where it was before
            del left[key]
    return max(watched)


def _begun(cursor):
    """{show: (seconds, season, episode, per cent, time as written)}: the episode of each show begun last."""
    found = {}
    for show, season, episode, percent, at in cursor.execute(
            'SELECT media_id, season, episode, resume_point, last_played FROM progress WHERE db_type = ?', ('episode',)):
        try:
            percent, season, episode, when = float(percent), int(season), int(episode), _epoch(at)
        except (TypeError, ValueError):
            continue
        if percent >= BEGUN and season > 0 and episode > 0 and when > found.get(show, (0,))[0]:     # (a special is no place in a show)
            found[show] = when, season, episode, percent, at
    return found


def _places(native, cursor, rows):
    """POV's rows (show, title, time, season, episode), each at the viewer's own place."""
    newest = dict(cursor.execute('SELECT media_id, max(last_played) FROM watched_status '
                                 'WHERE db_type = ? AND season > 0 GROUP BY media_id', ('episode',)).fetchall())
    try:
        begun = _begun(cursor)
    except Exception:
        begun = {}                      # a history without the table of places

    def episodes_in(show):
        def count(season):
            try:
                meta = native['metadata'].tvshow_meta({'id': show}, native['settings'].metadata_user_info(), native['get_datetime']())
                return next(int(row['episode_count']) for row in meta['season_data'] if row['season_number'] == season)
            except Exception:
                return None
        return count

    out = []
    for show, title, at, season, episode in rows:
        try:
            latest = newest.get(show)
            when, last = _epoch(at), _epoch(latest) if latest and latest != at else 0
            if last > when:
                if last - when > TOGETHER_S:
                    watched = {(int(s), int(e)): _epoch(t) for s, e, t in cursor.execute(
                        'SELECT season, episode, last_played FROM watched_status WHERE db_type = ? AND media_id = ? '
                        'AND season > 0 AND episode > 0', ('episode', show)).fetchall()}
                    season, episode = _place(watched, episodes_in(show))
                at, when = latest, last
            started = begun.pop(show, None)
            if started and started[0] > when:
                season, episode, at = started[1], started[2] - (started[3] < DONE), started[4]
        except Exception:
            pass                        # this show as POV itself has it
        out.append((show, title, at, season, episode))
    # A show whose first episode was begun and never finished has no place in the history at all.
    out.extend((show, '', at, season, episode - (percent < DONE))
               for show, (when, season, episode, percent, at) in begun.items())
    return out


def _hidden(show, dropped):
    try:
        return int(show) in dropped
    except (TypeError, ValueError):
        return True                     # (no show: POV has nothing to build from it)


def next_episodes(native, watched_indicators):
    """Keep fresh provider state and full rows; add no watched-state cache or index."""
    dropped = native['get_dropped_info_tv'](watched_indicators)
    connection = native['_database_connect'](watched_indicators)
    try:
        cursor = native['set_PRAGMAS'](connection)
        try:
            if _has_seek_index(cursor):
                rows = cursor.execute(SEEK_QUERY, ('episode', 'episode')).fetchall()
            else:
                rows = cursor.execute(WINDOW_QUERY, ('episode',)).fetchall()
        except Exception as error:
            if 'no such table' in str(error):
                return []               # a new device: POV has not made its tables yet
            # Older/custom schemas (including WITHOUT ROWID) retain the native query.
            rows = cursor.execute(WINDOW_QUERY, ('episode',)).fetchall()
        try:
            rows = _places(native, cursor, rows)
        except Exception:
            pass                        # POV's own rows
        # POV 6.12.04 reads the show as {'id': ...}; 6.12.03 read {'media_ids': {'tmdb': ...}}. Both keys, so
        # either POV builds every row.
        return [{'id': row[0], 'media_ids': {'tmdb': row[0]}, 'last_played': row[2],
                 'season': row[3], 'episode': row[4]}
                for row in rows if not _hidden(row[0], dropped)]
    finally:
        connection.close()
