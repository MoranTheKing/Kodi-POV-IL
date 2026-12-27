"""When may the start ask Kodi to look for add-on updates?

UpdateAddonRepos waits ON THE SCREEN'S OWN THREAD for the lock of Kodi's updater, and Kodi holds that lock from the moment
its last repository has answered until everything it found is downloaded and installed (CRepositoryUpdater::OnJobComplete,
the same in 21.3 and 22.0-RC2). Kodi begins such a check by itself as it starts, whenever a repository was last asked more
than its hours ago: every evening, on a box that slept through the day. A question asked in the middle of it stopped the
whole screen until the last download was in: 10.4 seconds on a fast PC (27 Dec 2026).

So the start asks only while Kodi is not at it, and otherwise looks again, from a thread of its own."""
import os
import re
import time

RECENT = 600        # a repository that answered this lately: Kodi may still be installing what it found
FAILED = 3700       # Kodi comes back after an hour to a repository that did not answer; after 6 or 24 hours to one that did
AHEAD = 120         # Kodi's own check begins this soon: leave it to Kodi
STEP, TRIES = 30, 40


def _clock(text):
    """Kodi writes local time, 'YYYY-MM-DD HH:MM:SS'. None for anything else."""
    # by hand: strptime is known to fail in a Kodi that has started many Pythons
    found = re.match(br'(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)', bytes(text or b''))
    try:
        return time.mktime(tuple(int(x) for x in found.groups()) + (0, 0, -1)) if found else None
    except (ValueError, OverflowError):
        return None


def _version(folders, addon_id):
    for folder in folders:
        try:
            with open(os.path.join(folder, addon_id, 'addon.xml'), 'rb') as f:
                found = re.search(br'<addon\b[^>]*?\bversion="([^"]+)"', f.read(), re.S)
            return found.group(1) if found else None
        except OSError:
            continue
    return None


def state(database_file, folders, now=None):
    """'ask': Kodi is idle, and stays so for the next minutes. 'done': Kodi has just looked by itself. 'wait': cannot tell yet."""
    import sqlite3
    now = now or time.time()
    db = sqlite3.connect('file:%s?mode=ro' % database_file.replace('\\', '/').replace('%', '%25').replace('?', '%3f').replace('#', '%23'), uri=True, timeout=1)
    try:
        db.text_factory = bytes             # a checksum there is not always text
        on = {bytes(i).decode('utf-8', 'replace') for i, in db.execute("SELECT addonID FROM installed WHERE enabled=1 AND addonID LIKE 'repository.%'")}
        rows = {bytes(i or b'').decode('utf-8', 'replace'): (v, _clock(last), _clock(following))
                for i, v, last, following in db.execute('SELECT addonID, version, lastcheck, nextcheck FROM repo')}
    finally:
        db.close()
    if not on:
        return 'done'                       # nobody to ask
    late, seen, answered = False, False, False
    for i in on:
        version, last, following = rows.get(i, (None, None, None))
        if last is not None and last > now + 60:
            return 'wait'                   # the box's clock is not set yet
        if last is not None and last > now - RECENT:
            seen = True
            answered = answered or following is None or following - last > FAILED
        # Kodi asks at once when a repository was never asked, or has another version than when it was
        late = late or following is None or following < now + AHEAD or bytes(version or b'') != _version(folders, i)
    if seen:
        return 'done' if answered else 'wait'       # none answered (no network yet): ask once more, in ten minutes
    return 'wait' if late else 'ask'


def kodi_never_looks():
    """Updates set to "never": Kodi starts no check and installs nothing, so a question holds nothing up."""
    import json
    import xbmc
    answer = json.loads(xbmc.executeJSONRPC('{"jsonrpc":"2.0","id":1,"method":"Settings.GetSettingValue","params":{"setting":"general.addonupdates"}}'))
    return (answer.get('result') or {}).get('value') == 2


def run(monitor=None):
    """The start's one question, in a thread of the Wizard's service."""
    import xbmc
    import xbmcvfs
    from resources.libs import db
    from resources.libs.common import logging
    from resources.libs.common.config import CONFIG
    monitor = monitor or xbmc.Monitor()
    folders = [CONFIG.ADDONS, xbmcvfs.translatePath('special://xbmc/addons')]
    readable = False
    for turn in range(TRIES + 1):
        try:
            answer = 'ask' if kodi_never_looks() else state(os.path.join(CONFIG.DATABASE, db.latest_db('Addons')), folders)
            readable = True
        except Exception as e:
            answer = 'wait'
            if not turn:
                logging.log('[Updates] cannot read when Kodi checks: {0}'.format(type(e).__name__), level=xbmc.LOGWARNING)
        if turn == TRIES and answer == 'wait' and readable:
            answer = 'ask'                  # due for twenty minutes and Kodi has not looked: its timer started with a wrong clock
        if answer == 'ask' and turn and xbmc.getCondVisibility('Player.HasMedia'):
            answer = 'wait'                 # late: never into a film
        if answer == 'done':
            logging.log('[Updates] Kodi has looked by itself; not asked again', level=xbmc.LOGINFO)
            return False
        if answer == 'ask':
            logging.log('[Updates] asked Kodi to look (after {0} s)'.format(turn * STEP), level=xbmc.LOGINFO)
            db.forceUpdate(startup=True)
            return True
        if turn == TRIES or monitor.waitForAbort(STEP):
            return False
    return False
