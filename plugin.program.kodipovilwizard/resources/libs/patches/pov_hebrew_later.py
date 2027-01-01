"""A title TMDb has no Hebrew for yet is asked again soon (Wizard 0.5.126).

The owner, 1 Jan 2027: a film on the home of the TV stood there in English, and the phone had it in Hebrew. TMDb's
people write the Hebrew name and plot days or months after a film comes out; POV keeps what it was told for half a year
once a film is 30 days old, or a series has ended, and up to the day a film comes out before that. So the device that
met the film first kept its English until summer. In a test Kodi that had been in use for months it was one film in ten.

So what POV keeps without a Hebrew name or plot it keeps for SOON_D days, and when the title is older than YEAR_D for
LATER_D (most of those never get any): never for longer than POV itself would. What came in before is let go once per
profile (purge_once), from POV's database and from its copy in the home window's properties.
"""
import re

SOON_D, LATER_D, YEAR_D = 3, 30, 365
PURGE_FLAG = 'povil_hebrew_later_v1'
MARK = '# WIZARD_POV_HEBREW_LATER_v1'       # in POV's metadata.py, once the hook is in
KINDS = ('movie', 'tvshow')
_HEBREW = re.compile('[\u05d0-\u05ea]')


def days(meta, today):
    """How long this title may be kept, in days; None: as POV says (it is all there, or POV asks in another language)."""
    if not str(meta.get('meta_language') or '').startswith('he') or all(_HEBREW.search(str(meta.get(k) or '')) for k in ('title', 'plot')):
        return None
    try:
        year, month, day = (int(part) for part in str(meta.get('premiered')).split('-'))
        age = (today - today.replace(year=year, month=month, day=day)).days
    except Exception:       # (no date yet, or 29 February)
        return SOON_D
    return LATER_D if age > YEAR_D else SOON_D


def sooner(expiry):
    """POV's movie_expiry / tvshow_expiry (today, meta) -> days, and no longer than days() allows."""
    def kept(current_date, meta):
        own = expiry(current_date, meta)
        try:
            limit = days(meta, current_date)
            return own if limit is None else min(own, limit)
        except Exception:
            return own
    return kept


def held_in_memory(kind, tmdb, meta):
    """POV's copies in the home window's properties (caches/meta_cache.py), read before the database."""
    ids = (('tmdb_id', tmdb), ('imdb_id', meta.get('imdb_id')), ('tvdb_id', meta.get('tvdb_id')))
    return ['pov_meta_%s_%s_%s' % (kind, name, value) for name, value in ids if value not in (None, '')]


def purge_once(folder, log=lambda text: None, forget=None, ready=None, now=None):
    """Once per profile: what POV kept without Hebrew, and would keep for longer than days() allows from today on, is let
    go and asked again when it is next shown. forget(property): the copy in the home window too. ready(): the hook is in
    POV -- else nothing is done, and it is tried at the next start. Returns how many, None when there was nothing to do."""
    import os
    flag, cache = os.path.join(folder, PURGE_FLAG), os.path.join(folder, 'metacache.db')
    if os.path.exists(flag) or not os.path.isfile(cache) or ready is not None and not ready():
        return None
    import datetime
    import json
    import sqlite3
    now = now or datetime.datetime.now()
    gone = []
    con = sqlite3.connect(cache, timeout=10.0)
    try:
        for kind, tmdb, expires, text in con.execute('SELECT db_type, tmdb_id, expires, meta FROM metadata'):       # (one at a time: a streamer has little memory)
            try:
                meta = json.loads(text)
                limit = days(meta, now.date()) if kind in KINDS else None
                if limit is not None and float(expires) > (now + datetime.timedelta(days=limit)).timestamp():
                    gone.append((kind, tmdb, {name: meta.get(name) for name in ('imdb_id', 'tvdb_id')}))
            except Exception:       # (a row nobody can read stays as it is)
                continue
        con.executemany('DELETE FROM metadata WHERE db_type = ? AND tmdb_id = ?', [(kind, tmdb) for kind, tmdb, _m in gone])
        con.commit()
    finally:
        con.close()
    for name in [name for title in gone for name in held_in_memory(*title)] if forget else ():
        forget(name)
    with open(flag, 'w') as handle:
        handle.write('1')
    log('Hebrew later: %d titles kept without Hebrew will be asked again' % len(gone))
    return len(gone)
