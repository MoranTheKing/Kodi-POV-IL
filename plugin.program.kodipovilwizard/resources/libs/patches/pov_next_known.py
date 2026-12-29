"""What comes next in every show, remembered: the home's "next episode" row is built from the shows that belong in it.

To find out, POV reads one show after another, and most of the shows somebody ever watched have no next episode: with
304 shows it looked at all of them for 40 tiles, at every build (2-20 seconds on viewers' streamers, Dec 2026). And an
episode that came out today stood where its show had been watched last, behind forty others (counted_from).

POVs_folder/povil_next.json keeps for each show
    [season, episode, state, date, checked, ended, next season, next episode]
season/episode: the place it was found for (pov_next_history) -- at another place the show is simply not known, and is
looked at as POV does. state: a = there is a next episode, out since `date`; w = it comes out on `date`; n = there is
none; ? = it could not be read. The rows write it down as they are built (learn_from). The shows no row has looked at
are looked at while nobody touches anything (look, asked for by the keeper of POV's service, pov_watch_sync).
povil_next_front names the shows whose next episode came out lately: when that changes, a saved copy of the row is
built anew (pov_list_snapshot; a small text of its own, because reading json costs a lot while Kodi starts).
"""
import json
import os
import threading
import time

FILE, FRONT = 'povil_next.json', 'povil_next_front'
RUNNING_S, ENDED_S = 4 * 86400, 30 * 86400      # how long "none" and "comes out on" are believed: POV asks TMDb again after 4 days
TRIED_S = 6 * 3600                              # what could not be read is tried again after this
FRONT_DAYS = 60
FINISHED = ('Ended', 'Canceled')
NOBODY_KNOWS = (None, '', 0, 0)
PLAYED, AIRED, UNAIRED = 'pov_last_played', 'pov_first_aired', 'pov_unaired'        # what POV writes on a tile


def _day(at):
    return time.strftime('%Y-%m-%d', time.localtime(at))


class Known(object):
    def __init__(self, folder, now=None):
        self.path, self.front = os.path.join(folder, FILE), os.path.join(folder, FRONT)
        self.now = time.time() if now is None else now
        self.today = _day(self.now)
        self.rows, self.mine = self._read(), set()

    def _read(self):
        try:
            with open(self.path, encoding='utf-8') as source:
                rows = json.load(source)
            return {show: row for show, row in rows.items() if len(row) == 8}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def of(self, show, season, episode):
        """(state, date, next season, next episode) after this place; NOBODY_KNOWS, or not any more."""
        row = self.rows.get(str(show))
        if not row or row[:2] != [season, episode]:
            return NOBODY_KNOWS
        state, date, checked, ended = row[2:6]
        if state == 'w' and date and date <= self.today:
            state = 'a'                         # it has come out since
        elif state == '?' or state != 'a' and not 0 <= self.now - checked < (ENDED_S if ended else RUNNING_S):
            return NOBODY_KNOWS
        return state, date, row[6], row[7]

    def unknown(self, rows):
        """The places nobody knows about, and nobody has just tried to read."""
        for row in rows:
            place = str(row.get('id')), row.get('season'), row.get('episode')
            if self.of(*place)[0] is None:
                said = self.rows.get(place[0])
                if not (said and said[2] == '?' and said[:2] == list(place[1:]) and 0 <= self.now - said[4] < TRIED_S):
                    yield place

    def learn(self, show, season, episode, state, date='', ended=False, following=(0, 0)):
        row = [season, episode, state, date or '', int(self.now), int(bool(ended))] + list(following)
        old = self.rows.get(str(show))
        if old and old[:4] + old[5:] == row[:4] + row[5:] and (
                state == 'a' or state != '?' and 0 <= self.now - old[4] < 86400):
            return
        self.rows[str(show)] = row
        self.mine.add(str(show))

    def save(self):
        """Write down what is new. True: what stands in front has changed."""
        if self.mine:
            fresh = self._read()                # another row may have written meanwhile
            fresh.update((show, self.rows[show]) for show in self.mine)
            self.rows, self.mine = fresh, set()
            self._write(self.path, json.dumps(fresh, separators=(',', ':')))
        lately = _day(self.now - FRONT_DAYS * 86400)
        front = '\n'.join(sorted('%s %s' % (show, row[3]) for show, row in self.rows.items()
                                 if row[2] in 'aw' and lately <= row[3] <= self.today))
        try:
            with open(self.front, encoding='utf-8') as source:
                said = source.read()
        except (OSError, ValueError):
            said = ''
        if said == front:
            return False
        self._write(self.front, front)
        return True

    @staticmethod
    def _write(path, text):
        part = '%s.%d.tmp' % (path, threading.get_ident())
        try:
            with open(part, 'w', encoding='utf-8') as target:
                target.write(text)
            os.replace(part, path)
        except OSError:                         # somebody reads it just now: the next one writes it
            try:
                os.remove(part)
            except OSError:
                pass


def folder():
    import xbmcvfs
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/')


def _written_like(at, like):
    """A time as POV writes it in the history that `like` comes from."""
    if 'T' not in like:
        return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at))
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + ('.000Z' if like.endswith('.000Z') else 'Z')


def _midnight(date, like):
    """When the day began on which an episode came out, written like the times of the history. '' without a date."""
    try:
        return _written_like(time.mktime((int(date[:4]), int(date[5:7]), int(date[8:10]), 0, 0, 0, 0, 0, -1)), like)
    except (TypeError, ValueError, OverflowError):
        return ''


def counted_from(shows, never):
    """[(last watched, next episode came out on)] -> the time each of these shows counts from in the row.

    An episode that came out after its show was watched last counts from that day: whoever is up to date sees it among
    the first, wherever the show stood; those of one day stand by when their shows were watched. What was watched last of
    all keeps the first place -- tonight's second episode does not go behind what came out this morning.
    never: what stands for "last watched" where nothing was (a favourite, the watchlist); those stay where they are."""
    from pov_next_history import _epoch
    times = [played for played, _ in shows]
    last = max((played for played in times if played != never), default='')
    fresh = []
    for number, (played, date) in enumerate(shows):
        since = _midnight(date, never) if played and played not in (never, last) else ''
        if since > played:
            fresh.append((since, played, -number))
    for behind, (since, _, number) in enumerate(sorted(fresh, reverse=True), 1):
        times[-number] = _written_like(min(_epoch(since), _epoch(last)) - behind, never)
    return times


def plan(known, rows, never, newest_first=True):
    """The rows in the order their episodes will stand in; and those whose episode is still to come."""
    ready, waiting, week = [], [], _day(known.now + 8 * 86400)
    for row in rows:
        played = row.get('last_played', never)
        state, date, season, episode = known.of(row.get('id'), row.get('season'), row.get('episode'))
        if state == 'w' and not (season != row.get('season') and date > week):     # (POV shows a new season a week ahead)
            waiting.append((played, row))
        elif state in ('a', None):
            ready.append((played, date, row))
    times = counted_from([entry[:2] for entry in ready], never) if newest_first else [entry[0] for entry in ready]
    return [[row for _, row in sorted(entries, key=lambda entry: entry[0], reverse=newest_first)]
            for entries in (zip(times, (entry[2] for entry in ready)), waiting)]


def more(known, rows, missing):
    """How many of these rows to look at next, when some shows had no title to give: just as many as are missing where it is
    known that they have one, else ten at least (POV builds ten side by side)."""
    if missing > 0 and any(known.of(row.get('id'), row.get('season'), row.get('episode'))[0] is None for row in rows[:missing]):
        return max(missing, 10)
    return missing


def in_order(tiles, rows, never, newest_first=True):
    """The finished tiles as POV sorts them -- by the time of their show, what is still to come at the end -- each by the
    time it counts from. Shows with the same time stand as they do in the rows."""
    place = {str(row.get('id')): number for number, row in enumerate(rows)}
    tiles = sorted(tiles, key=lambda tile: place.get(_offers(tile[0])[0], len(place)))
    if newest_first:
        out = [tile for _, tile, _ in tiles if tile.getProperty(UNAIRED) != 'true']
        for tile, at in zip(out, counted_from([(tile.getProperty(PLAYED), tile.getProperty(AIRED)) for tile in out], never)):
            if at != tile.getProperty(PLAYED):
                tile.setProperty(PLAYED, at)
    tiles.sort(key=lambda tile: tile[1].getProperty(PLAYED), reverse=newest_first)
    tiles.sort(key=lambda tile: tile[1].getProperty(UNAIRED) == 'true')
    return tiles


def _offers(url):
    """(show, season, episode) that a tile plays, from its address."""
    parts = dict(part.partition('=')[::2] for part in url.partition('?')[2].split('&'))
    try:
        return parts['tmdb_id'], int(parts['season']), int(parts['episode'])
    except (KeyError, ValueError):
        return '', 0, 0


def learn_from(known, rows, tiles):
    """What the tiles that were just built say about their shows."""
    places = {str(row.get('id')): row for row in rows}
    for url, tile, _ in tiles:
        show, season, episode = _offers(url)
        row = places.get(show)
        if row:
            known.learn(show, row['season'], row['episode'], 'w' if tile.getProperty(UNAIRED) == 'true' else 'a',
                        tile.getProperty(AIRED), following=(season, episode))


def _ahead(meta, season, episode, episodes_of, today, hours):
    """(state, date, ended, next season, next episode) after this place, by POV's own rules (menus/episodes.py).
    None: it could not be read now."""
    from modules.utils import adjust_premiered_date, get_next_episode_pointer
    if not meta or meta.get('blank_entry'):
        return None
    ended = meta.get('status') in FINISHED
    season, episode, new = get_next_episode_pointer(meta, season, episode)
    if new and season > int(meta.get('total_seasons') or 0):
        return 'n', '', ended, 0, 0
    if any(row.get('season_number') == season and row.get('episode_count') == 0 for row in meta.get('season_data') or ()):
        return 'n', '', False, 0, 0             # a season that has only been announced (POV asks for it at every build)
    episodes = episodes_of(season, meta)
    if not episodes:
        return None
    found = next((row for row in episodes if row['episode'] == episode), None)
    date, text = adjust_premiered_date((found or {}).get('premiered'), hours(meta))
    if not date:
        return 'n', '', False, 0, 0             # announced, without a day yet
    return ('w' if today < date else 'a'), text, ended, season, episode


def look_ahead(known, rows, go_on):
    """Look at the shows nobody knows about, one after another. rows: POV's places. go_on(how long the last one took): False
    to stop."""
    from indexers.metadata import season_episodes_meta, tvshow_meta
    from modules import settings
    from modules.utils import get_datetime
    today, user, silent = get_datetime(), settings.metadata_user_info(), []

    def hours(meta):
        offset = settings.date_offset()
        try:
            import pov_air_time
            return pov_air_time.hours(meta, offset)
        except ImportError:
            return offset

    for place in list(known.unknown(rows)):
        begun = time.monotonic()
        try:
            found = _ahead(tvshow_meta({'id': place[0]}, user, today), place[1], place[2],
                           lambda season, meta: season_episodes_meta(season, meta, user), today, hours)
        except Exception:
            found = None
        if found:
            while silent:
                known.learn(*silent.pop(), '?')
            known.learn(*place, *found[:3], following=found[3:])
        else:
            silent.append(place)
            if len(silent) > 3:
                return                          # TMDb does not answer: that says nothing about these shows
        if not go_on(time.monotonic() - begun):
            break
    for place in silent:
        known.learn(*place, '?')


LOOK_S, STILL_S = 60, 3


def look(xbmc):
    """The keeper of POV's service saw shows nobody knows about (pov_watch_sync): POV was started to look at them, for a
    minute at most, half of the time resting, and until somebody touches the remote control or a film begins. When one of
    them turns out to have a new episode, the keeper has the row built (povil_next_front)."""
    import xbmcgui
    import pov_list_snapshot as saved
    from caches import watched_cache
    from modules import settings
    monitor, home, end = xbmc.Monitor(), xbmcgui.Window(10000), time.monotonic() + LOOK_S

    def go_on(took):
        # (0 seconds are for ever in Kodi)
        return (not monitor.waitForAbort(max(.01, min(took, 1.0))) and time.monotonic() < end
                and xbmc.getGlobalIdleTime() >= STILL_S
                and not saved._play_starting(home) and not saved._film_plays(xbmc.Player(), home))

    known, begun = Known(folder()), time.monotonic()
    rows = watched_cache.get_next_episodes(settings.watched_indicators())
    if go_on(0):
        look_ahead(known, rows, go_on)
    looked, news = len(known.mine), known.save()
    xbmc.log('[POV IL next] looked at %d of %d shows in %.1f s, %d left%s' % (
        looked, len(rows), time.monotonic() - begun, len(list(known.unknown(rows))), ', news' if news else ''), xbmc.LOGINFO)
