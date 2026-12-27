"""In the Kodi 22 app: Kodi looks for add-on updates at a quiet moment, and not while it starts.

Kodi's own check begins the moment it starts, whenever a repository was last asked more than 6 hours ago (the official one;
24 for others): every evening, on a box that slept through the day. On a slow box it held a whole core for 25 seconds of the
first minute (27 Dec 2026), and an update that lands on a service which is just starting is what froze Kodi for many viewers.

- The app's own default is "never" (tools/kodi22/build_inside.py), so the very first start looks for nothing. At the first
  quiet moment it becomes "install by itself", once: whoever changes it later is left alone.
- After every check its next date moves DAYS ahead, so that Kodi's start finds nothing due.
- Once a day, at a quiet moment, the check is asked for here. A box that never has one falls back to Kodi's start, DAYS later.
- When Kodi's own timer is due it is left to it for PATIENCE, and then asked anyway: a box without a clock battery starts
  with an old date, and its timer, set by that date, would not end this evening nor any other."""
import os
import time

SETTING = 'general.addonupdates'        # 0 install by itself, 1 only tell, 2 never
NOTE = 'quiet_updates.json'
EVERY, DAYS = 20 * 3600, 4 * 86400
FIRST, IDLE = 180, 45                   # the home has stood this long, and nobody has pressed a key for this long
LATEST = 1500                           # or simply this long after the start, when nothing plays
STEP = 20
PATIENCE, PAUSE = 1200, 600           # Kodi's timer is due and nothing happened; and between one question and the next
FAILED = 3700                           # (update_question.py: a repository that did not answer is asked again after an hour)


def _setting(value=None):
    import json
    import xbmc
    ask = {'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue', 'params': {'setting': SETTING}}
    if value is not None:
        ask['method'], ask['params']['value'] = 'Settings.SetSettingValue', value
    result = json.loads(xbmc.executeJSONRPC(json.dumps(ask))).get('result')
    return result.get('value') if isinstance(result, dict) else result


def switch_on(folder):
    """The app's "never" becomes "install by itself", once in every profile. True: it was done just now (and Kodi looks)."""
    import json
    note = os.path.join(folder, NOTE)
    if os.path.isfile(note):
        return False
    try:
        with open(os.path.join(folder, 'kodi21_settings.json'), encoding='utf-8') as source:
            chosen = str(json.load(source).get(SETTING)) == '2'         # who moved here with "never" keeps it
    except (OSError, ValueError, AttributeError):
        chosen = False
    did = not chosen and _setting() == 2
    if did and _setting(0) is not True:
        return False                                                    # (Kodi did not take it: at the next quiet moment)
    os.makedirs(folder, exist_ok=True)
    with open(note, 'w', encoding='utf-8') as target:
        json.dump({'chosen': chosen, 'at': int(time.time())}, target)
    return did


def ahead(database_file, now=None):
    """The next check of every repository that answered moves DAYS after its last one. Returns how many moved."""
    import sqlite3
    from resources.libs.update_question import _clock
    now, moved = now or time.time(), []
    db = sqlite3.connect(database_file, timeout=2)
    try:
        db.text_factory = bytes
        for ident, last, following in db.execute('SELECT id, lastcheck, nextcheck FROM repo').fetchall():
            last, following = _clock(last), _clock(following)
            if last and following and last <= now + 60 and FAILED < following - last < DAYS - 60:
                moved.append((time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(last + DAYS)), ident))
        if moved:
            db.executemany('UPDATE repo SET nextcheck=? WHERE id=?', moved)
            db.commit()
    finally:
        db.close()
    return len(moved)


def due(database_file, now=None):
    """Is it a day since any repository was asked?"""
    import sqlite3
    from resources.libs.update_question import _clock
    now = now or time.time()
    db = sqlite3.connect(database_file, timeout=2)
    try:
        db.text_factory = bytes
        asked = [_clock(last) for last, in db.execute('SELECT lastcheck FROM repo')]
    finally:
        db.close()
    asked = [t for t in asked if t]
    return not asked or not -60 < now - max(asked) < EVERY


class Turn:
    """When Kodi is asked. `now` is a clock that nobody sets (time.monotonic)."""

    def __init__(self):
        self.due_since = self.asked = None

    def ask(self, now, state, quiet):
        """state: as update_question.state() says, and 'done' when a day has not passed yet."""
        if state == 'done':
            self.due_since = None
            return False
        if state == 'wait':
            self.due_since = now if self.due_since is None else self.due_since
            if now - self.due_since < PATIENCE:
                return False
        if not quiet or self.asked is not None and now - self.asked < PAUSE:
            return False
        self.asked, self.due_since = now, None
        return True


def run(monitor):
    """In a thread of the Wizard's service, from the moment the home screen stands."""
    import xbmc
    import xbmcvfs
    from resources.libs import db, update_question
    from resources.libs.common import logging
    from resources.libs.common.config import CONFIG
    folder = os.path.join(CONFIG.USERDATA, 'addon_data', CONFIG.ADDON_ID)
    folders = [CONFIG.ADDONS, xbmcvfs.translatePath('special://xbmc/addons')]
    start, told, turn = time.monotonic(), None, Turn()
    while not monitor.waitForAbort(STEP):
        stood = time.monotonic() - start
        if stood < FIRST or xbmc.getCondVisibility('Player.HasMedia'):
            continue
        quiet = stood > LATEST or xbmc.getCondVisibility('System.IdleTime(%d)' % IDLE)
        try:
            path = os.path.join(CONFIG.DATABASE, db.latest_db('Addons'))
            if quiet and switch_on(folder):
                logging.log('[Updates] Kodi keeps the add-ons up to date from now on, at quiet moments', level=xbmc.LOGINFO)
                continue
            ahead(path)
            state = update_question.state(path, folders) if _setting() != 2 and due(path) else 'done'
            if turn.ask(time.monotonic(), state, quiet):
                logging.log('[Updates] a quiet moment: asked Kodi to look', level=xbmc.LOGINFO)
                xbmc.executebuiltin('UpdateAddonRepos()')
        except Exception as e:
            if type(e).__name__ != told:
                told = type(e).__name__
                logging.log('[Updates] not now: %s' % told, level=xbmc.LOGWARNING)
