"""השנה שלך בבילד -- the viewer's year in numbers, from what POV remembers watching.

The owner approved the idea in Dec 2026. Everything is read on the device, from POV's own databases in the profile that
asks: what was watched (watched.db -- the local record -- and traktcache.db -- Trakt's, for a viewer who keeps it there;
both, each title once) and what POV knows of each title (metacache.db: its name, pictures, runtime in seconds, genres).
Nothing is sent anywhere.

The numbers go to the home window as properties (povil.year.*) and Onyx shows them in its own window (1170,
Custom_POVILYear.xml); another skin gets the same numbers as text.
"""
import json
import os
import sqlite3
from collections import Counter
from datetime import datetime

POV_DATA = 'special://profile/addon_data/plugin.video.pov/'
WINDOW = 1170
MONTHS = ('ינואר', 'פברואר', 'מרץ', 'אפריל', 'מאי', 'יוני', 'יולי', 'אוגוסט', 'ספטמבר', 'אוקטובר', 'נובמבר', 'דצמבר')
PROPS = ('year', 'films', 'episodes', 'shows', 'hours', 'top_show', 'top_show_count', 'top_show_poster', 'top_show_fanart',
         'month', 'month_count', 'genre', 'first_film', 'first_film_poster', 'backdrop', 'ready')


def _rows(path):
    """watched_status rows (db_type, media_id, season, episode, last_played) of one of POV's databases; [] if none."""
    if not os.path.isfile(path):
        return []
    try:
        con = sqlite3.connect('file:%s?mode=ro' % path.replace('\\', '/'), uri=True, timeout=3)
        try:
            return con.execute('select db_type, media_id, season, episode, last_played from watched_status').fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def _meta(path, wanted):
    """{(db_type, tmdb_id): meta} of the titles in `wanted` that POV has kept."""
    found = {}
    if not wanted or not os.path.isfile(path):
        return found
    try:
        con = sqlite3.connect('file:%s?mode=ro' % path.replace('\\', '/'), uri=True, timeout=3)
        try:
            for db_type, tmdb_id, meta in con.execute('select db_type, tmdb_id, meta from metadata'):
                key = (db_type, str(tmdb_id))
                if key in wanted:
                    try:
                        info = json.loads(meta)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(info, dict):
                        found[key] = info
        finally:
            con.close()
    except sqlite3.Error:
        pass
    return found


def _when(text):
    """"2026-11-03 21:00:00" -> a datetime. By hand: Kodi's Python fails datetime.strptime from the second run of an
    add-on in the same interpreter on ("'NoneType' object is not callable") -- the second open of the year said
    "nothing watched" in the QA Kodi."""
    t = str(text or '')
    try:
        return datetime(int(t[0:4]), int(t[5:7]), int(t[8:10]), int(t[11:13] or 0), int(t[14:16] or 0), int(t[17:19] or 0))
    except (TypeError, ValueError):
        return None


def _genres(info):
    """A title's genres: POV writes them as one line, "דרמה, אקשן והרפתקאות" (or with " / "); a list is read too."""
    genre = (info or {}).get('genre') or ''
    if isinstance(genre, (list, tuple)):
        genre = ','.join(str(g) for g in genre)
    text = str(genre).replace('/', ',')
    return [g.strip() for g in text.split(',') if g.strip()]


def _seconds(info):
    """A title's runtime in seconds (POV writes an int; anything else counts as 0, never an error)."""
    try:
        return max(0, int(float((info or {}).get('duration') or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def summary(rows, meta, year):
    """The year's numbers from watched rows [(db_type, media_id, season, episode, last_played)] and POV's metadata
    {(db_type, tmdb_id): meta}. Each film or episode counts once, on the day it was watched last."""
    seen, first = {}, {}
    for db_type, media_id, season, episode, played in rows:
        when = _when(played)
        if when is None or when.year != year or db_type not in ('movie', 'episode'):
            continue
        key = (db_type, str(media_id), season if db_type == 'episode' else None, episode if db_type == 'episode' else None)
        if key not in seen or when > seen[key]:
            seen[key] = when
        if key not in first or when < first[key]:
            first[key] = when
    films = sorted((when, key[1]) for key, when in seen.items() if key[0] == 'movie')
    episodes = [(when, key[1]) for key, when in seen.items() if key[0] == 'episode']
    per_show = Counter(show for _when_, show in episodes)
    months = Counter(when.month for when in seen.values())
    seconds = sum(_seconds(meta.get(('movie', film))) for _w, film in films)
    seconds += sum(_seconds(meta.get(('tvshow', show))) for _w, show in episodes)
    genres = Counter()
    for _w, film in films:
        genres.update(_genres(meta.get(('movie', film))))
    for show, count in per_show.items():
        genres.update({g: count for g in _genres(meta.get(('tvshow', show)))})
    out = {'year': str(year), 'films': str(len(films)), 'episodes': str(len(episodes)), 'shows': str(len(per_show)),
           'hours': str(int(round(seconds / 3600.0)))}
    if per_show:
        show, count = per_show.most_common(1)[0]
        info = meta.get(('tvshow', show)) or {}
        out.update(top_show=info.get('title') or '', top_show_count=str(count),
                   top_show_poster=info.get('poster') or '', top_show_fanart=info.get('fanart') or '')
    if months:
        month, count = months.most_common(1)[0]
        out.update(month=MONTHS[month - 1], month_count=str(count))
    if genres:
        out['genre'] = genres.most_common(1)[0][0]
    if films:
        # the first film of the year: the one watched earliest this year (a film watched in January and again in
        # December is still January's)
        earliest = min((when, key[1]) for key, when in first.items() if key[0] == 'movie')
        info = meta.get(('movie', earliest[1])) or {}
        out.update(first_film=info.get('title') or '', first_film_poster=info.get('poster') or '')
    # the screen's picture: the year's series, else the last film of the year
    out['backdrop'] = out.get('top_show_fanart') or ''
    if not out['backdrop'] and films:
        out['backdrop'] = (meta.get(('movie', films[-1][1])) or {}).get('fanart') or ''
    return out


def text(numbers):
    """The same numbers as lines of text (a skin other than Onyx)."""
    lines = ['[B]%s סרטים · %s פרקים · %s סדרות · כ-%s שעות צפייה[/B]' % (
        numbers['films'], numbers['episodes'], numbers['shows'], numbers['hours'])]
    if numbers.get('top_show'):
        lines.append('הסדרה שלך: %s (%s פרקים)' % (numbers['top_show'], numbers['top_show_count']))
    if numbers.get('month'):
        lines.append('החודש הכי עמוס: %s' % numbers['month'])
    if numbers.get('genre'):
        lines.append('הז\'אנר שלך: %s' % numbers['genre'])
    if numbers.get('first_film'):
        lines.append('הסרט הראשון של השנה: %s' % numbers['first_film'])
    return '\n'.join(lines)


def run(now=None):
    import xbmc
    import xbmcgui
    import xbmcvfs
    base = xbmcvfs.translatePath(POV_DATA)
    rows = _rows(os.path.join(base, 'watched.db')) + _rows(os.path.join(base, 'traktcache.db'))
    year = (now or datetime.now()).year
    wanted = {('movie', str(r[1])) for r in rows if r[0] == 'movie'} | {('tvshow', str(r[1])) for r in rows if r[0] == 'episode'}
    numbers = summary(rows, _meta(os.path.join(base, 'metacache.db'), wanted), year)
    heading = 'השנה שלך בבילד · %d' % year
    if numbers['films'] == '0' and numbers['episodes'] == '0':
        xbmcgui.Dialog().ok(heading, 'עוד לא נצפה השנה שום סרט או פרק דרך POV בפרופיל הזה.')
        return numbers
    if xbmc.getSkinDir() in ('skin.povil.onyx', 'skin.povil.onyx2'):
        home = xbmcgui.Window(10000)
        for name in PROPS:
            home.clearProperty('povil.year.' + name)
        numbers['ready'] = '1'
        for name, value in numbers.items():
            home.setProperty('povil.year.' + name, value)
        xbmc.executebuiltin('ActivateWindow(%d)' % WINDOW)
    else:
        xbmcgui.Dialog().textviewer(heading, text(numbers))
    return numbers
