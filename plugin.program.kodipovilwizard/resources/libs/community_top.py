"""הכי נצפים אצלנו -- the build's own Top 10: what the build's viewers watched this week, counted anonymously.

The owner's choice, 5 Dec 2026: anonymous and on for everyone (an off switch in the Wizard's settings,
community_share), a film or an episode counts after 10 minutes of watching -- in POV or in Umbrella (both give the
playing item TMDb's id: a film's own, an episode its series'). Trailers do not count (povil.tr.on, and they are short).

- What is sent, once a day per title: the kind (film / series), its TMDb id and a value made on the device from its
  own random id, the day and the title (two titles or two days of a device cannot be linked by it). Nothing else: no
  account, no name, no list. The server counts a title once per network a day and lists it from 3 network-days in the
  week. Items of Kodi's own library are not counted (a library
  episode's TMDb id is the episode's, not its series'). The address of the pool's server is read from the installed MoranSubs (its
  POOL_URL), never written here or into the log.
- What comes back, every 3 hours: the week's ten most watched films and series (GET /top). Fetched
  in a background thread on launch when no usable chart is cached, then at most
  once per refresh interval while healthy. Kept in community_top.json,
  which the Wizard's pov_my_lists patch hands to POV for the actions povil_community_movies / povil_community_tvshows.
  From FULL titles the home window says so (povil.community.movie / .tv) and Onyx's pinned Top 10 row shows it
  instead of Trakt's (gen_home.py COMMUNITY). The server lists a title from 3 network-days in the week (the owner's
  choice, Dec 2026: soon -- one home cannot list a title alone on one day).
- A new answer that changes a list already on the home asks the home rows again (REFRESH_ROWS): the row's address
  stays the same, so Kodi would keep the titles it has (and the saved copy of the list follows community_top.json,
  pov_list_snapshot.COMMUNITY_FILE). The owner's phone, 7 Dec 2026, still showed the day before's 8 films and 5 series
  while the server had 10 and 10 -- "I cannot scroll past 8 in films, and not at all in series".
"""
import hashlib
import json
import os
import re
import secrets
import time

WIZARD = 'plugin.program.kodipovilwizard'
DATA = 'special://profile/addon_data/plugin.program.kodipovilwizard/'
STATE_FILE = 'community.json'       # the device's random id and what was sent the last days
TOP_FILE = 'community_top.json'     # the last answers: {"at": ..., "movie": [ids], "tv": [ids]}
POOL_PY = 'special://home/addons/service.subtitles.kodipovilai/resources/lib/pool.py'
SETTING = 'community_share'
WATCH_S = 600                       # ten minutes of watching
TICK_S = 15
TOP_EVERY_S = 3 * 3600             # (the owner, Dec 2026: often, for every viewer)
TOP_RETRY_S = 1800
FIRST_TOP_S = 0                     # An empty chart should not wait for the first playback tick.
FULL = 5                            # a list shows on the home from five titles (the owner's choice: soon rather than full)
TOP_N = 10                          # ... and holds ten at most
PROP = 'povil.community.%s'
# POV's own widget refresh, as pov_list_snapshot asks it (a test keeps them equal): every home row asks again; no
# dialog (the third word) -- Kodi's scan progress would stop a trailer over the home (Wizard 0.5.41)
REFRESH_ROWS = 'UpdateLibrary(video,special://skin/foo,false)'
# ... a few seconds after the file is written: a saved list proves "nothing changed" by its files' times only for a
# file older than 2 s (pov_list_snapshot.FRESH_STAT_S), else every row asked would read the watch databases again
REFRESH_AFTER_S = 3
ONYX = 'skin.povil.onyx'            # the one skin with the row (gen_home.py COMMUNITY)
KINDS = {'movie': 'movie', 'episode': 'tv'}
TIMEOUT_S = 5                       # (a thread of the start-up service: Kodi's exit waits for it)
_POOL_URL = re.compile(r'''^POOL_URL\s*=\s*['"](https://[^'"\s]+)['"]''', re.M)


def worker_base(pool_py_text):
    """The pool server's address as the installed MoranSubs has it; '' when it cannot be read."""
    match = _POOL_URL.search(pool_py_text or '')
    return match.group(1).rstrip('/') if match else ''


def base_of(home, xbmcvfs):
    """The pool server's address: the installed MoranSubs'. The QA Kodi may name a server on this computer instead
    (povil.community.base, only http://127.0.0.1:...): the counts of a test never reach the real list."""
    test = home.getProperty('povil.community.base')
    if test.startswith('http://127.0.0.1:'):
        return test.rstrip('/')
    try:
        from resources.libs.patches import povil_place
        with open(povil_place.path(POOL_PY), encoding='utf-8') as f:
            return worker_base(f.read())
    except OSError:
        return ''


def day_of(now):
    return int(now // 86400)


def device_value(secret, day, what):
    """This device's value for a title on a day: its own random id, the day and the title, hashed here -- two titles or
    two days of one device cannot be linked by it (the server keys its own "once" on the network anyway)."""
    return hashlib.sha256(('%s:%d:%s:%d' % (secret, day, what[0], what[1])).encode('utf-8')).hexdigest()[:16]


def what_plays(media_type, tmdb, dbid=0):
    """(kind, TMDb id) of what plays, or None: a film or an episode (its series) with a TMDb id. Not an item of Kodi's
    own library (dbid): a library episode's TMDb id is the episode's own, not its series' (reviewer, Dec 2026)."""
    if dbid and dbid > 0:
        return None
    kind = KINDS.get(str(media_type or ''))
    text = str(tmdb or '').strip()
    if not kind or not text.isdigit():
        return None
    number = int(text)
    return (kind, number) if 0 < number < 100000000 else None


class State(object):
    """The device's random id and what it sent (kind:id per day, the last two days)."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        self.secret = data.get('secret') if re.match(r'^[0-9a-f]{32}$', str(data.get('secret') or '')) else ''
        self.sent = data.get('sent') if isinstance(data.get('sent'), dict) else {}
        if not self.secret:
            self.secret = secrets.token_hex(16)
            self.save()

    def due(self, what, day):
        return '%s:%d' % what not in (self.sent.get(str(day)) or [])

    def mark(self, what, day):
        self.sent = {k: v for k, v in self.sent.items() if k.isdigit() and int(k) >= day - 1}
        self.sent.setdefault(str(day), []).append('%s:%d' % what)
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, 'w', encoding='utf-8') as f:
                json.dump({'secret': self.secret, 'sent': self.sent}, f)
        except OSError:
            pass


def _request(url, version, body=None):
    import urllib.request
    data = json.dumps(body).encode('utf-8') if body is not None else None
    # (Cloudflare refuses Python's own User-Agent: "error code 1010")
    req = urllib.request.Request(url, data=data, method='POST' if body is not None else 'GET',
                                 headers={'User-Agent': 'KodiPOVIL-Wizard/%s' % version, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as response:
        return response.status, response.read(65536)


def report(base, what, state, now, version, send=_request):
    """Send one watch (once a day per title). True when the server took it."""
    day = day_of(now)
    if not base or not state.due(what, day):
        return False
    status, _body = send(base + '/watch', version, {'k': what[0], 'id': what[1], 'd': device_value(state.secret, day, what)})
    if status == 200:
        state.mark(what, day)
        return True
    return False


def fetch_top(base, version, send=_request, stop=lambda: False, kinds=('movie', 'tv')):
    """{'movie': [ids], 'tv': [ids]} from the server; a kind it did not answer is left out. `stop`: Kodi is closing
    (asked before each request, so an exit never waits for both)."""
    found = {}
    for kind in kinds:
        if stop():
            break
        try:
            status, body = send(base + '/top?k=' + kind, version)
            data = json.loads(body.decode('utf-8')) if status == 200 else {}
        except Exception:
            continue
        if not isinstance(data, dict) or data.get('ok') is False or data.get('k', kind) != kind:
            continue
        items = data.get('items')
        if isinstance(items, list):
            ids = valid_ids([i.get('id') for i in items if isinstance(i, dict)])
            if 'closes' in data:
                # Treat the chart and its public history as one version.
                if (type(data.get('at')) is not int or data.get('days') != 7
                        or data.get('k') != kind or data.get('ok') is not True
                        or not isinstance(data['closes'], list) or len(data['closes']) > 6
                        or len(items) != len(ids)):
                    continue
                found[kind + '_public'] = {'at': data['at'], 'closes': data['closes']}
                if 'pulse' in data:
                    found[kind + '_public']['pulse'] = data['pulse']
            found[kind] = ids
    return found


def valid_ids(items):
    if not isinstance(items, list):
        return []
    return list(dict.fromkeys(i for i in items if type(i) is int and 0 < i < 100000000))[:TOP_N]


def read_top(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember_days(data, kind, old, at, new, now):
    """One complete closing observation per local calendar day, no invented values for gaps."""
    key = kind + '_days'
    snapshots = data.get(key)
    if not isinstance(snapshots, list):
        snapshots = []
    latest = {}
    for entry in snapshots[-7:] + [{'at': at, 'ids': old}, {'at': int(now), 'ids': new}]:
        if not isinstance(entry, dict):
            continue
        stamp, ids = entry.get('at'), entry.get('ids')
        if type(stamp) is not int or not 0 < stamp <= now or now - stamp > 8 * 86400:
            continue
        if not isinstance(ids, list) or len(ids) != TOP_N or valid_ids(ids) != ids:
            continue
        day = time.strftime('%Y-%m-%d', time.localtime(stamp))
        if day not in latest or stamp >= latest[day]['at']:
            latest[day] = {'at': stamp, 'ids': ids}
    if latest:
        data[key] = [latest[d] for d in sorted(latest)[-7:]]
    else:
        data.pop(key, None)


def _pulse(version, stamp, current):
    """An optional public sample. Discard malformed comparisons independently."""
    sample = version.get('pulse')
    if not isinstance(sample, dict) or len(current) != TOP_N:
        return {}
    edge, before = sample.get('edge'), sample.get('before')
    out = {}
    if isinstance(edge, list) and len(edge) <= 3 and edge == valid_ids(edge) and not set(edge).intersection(current):
        out['edge'] = edge
    if isinstance(before, dict):
        then, order = before.get('at'), before.get('ids')
        if (type(then) is int and 3600 <= stamp - then <= 7 * 3600 and isinstance(order, list)
                and TOP_N <= len(order) <= TOP_N + 3 and order[:TOP_N] == valid_ids(order[:TOP_N])
                and order[TOP_N:] == valid_ids(order[TOP_N:]) and len(set(order)) == len(order)):
            out['before'] = {'at': then, 'ids': order}
    return out


def _public_chart(data, kind, new, version, now):
    """Use yesterday's complete closing chart in UTC on every device. Never fill holes locally."""
    stamp = version.get('at')
    if type(stamp) is not int or not 0 < stamp <= now or now - stamp >= 7 * 86400:
        return
    old_stamp = data.get(kind + '_at')
    if data.get(kind + '_shared') and type(old_stamp) is int and stamp < old_stamp:
        return
    day = day_of(stamp)
    days = {}
    for row in version.get('closes', []):
        if not isinstance(row, dict):
            continue
        t, ids = row.get('at'), row.get('ids')
        if (type(t) is int and t > 0 and day - 6 <= day_of(t) < day
                and valid_ids(ids) == ids and len(ids) == TOP_N):
            bucket = day_of(t)
            if bucket not in days or t > days[bucket]['at']:
                days[bucket] = {'ids': ids, 'at': t}
    # An empty object explicitly prevents legacy arrow code using an unrelated local chart.
    data[kind + '_previous'] = days.get(day - 1, {})
    data[kind + '_days'] = [days[d] for d in sorted(days)]
    data[kind + '_pulse'] = _pulse(version, stamp, new)
    data[kind + '_shared'] = True
    data[kind + '_at'] = stamp
    data[kind + '_received'] = int(now)
    data[kind] = new


def write_top(path, found, now):
    data = read_top(path)
    # Keep the last two distinct full charts per kind. A missing TV answer
    # must not advance the timestamp or erase the history of the TV chart.
    for kind in ('movie', 'tv'):
        if kind in data:
            data.setdefault(kind + '_at', data.get('at', 0))
        if kind not in found:
            continue
        new = valid_ids(found[kind])
        old = valid_ids(data.get(kind))
        if len(new) < FULL and len(old) >= FULL:
            continue
        at = data.get(kind + '_at', data.get('at'))
        version = found.get(kind + '_public')
        if isinstance(version, dict):
            if len(new) >= FULL:
                _public_chart(data, kind, new, version, now)
            continue
        if data.get(kind + '_shared'):
            # An older cached server response cannot roll back a published revision.
            if type(at) is int and 0 <= now - at < 86400:
                continue
            for suffix in ('_shared', '_days', '_previous', '_received', '_pulse'):
                data.pop(kind + suffix, None)
            old, at = [], None
        _remember_days(data, kind, old, at, new, now)
        if old != new:
            data.pop(kind + '_previous', None)
            if (len(old) == len(new) == TOP_N and type(at) is int and 0 < int(now) - at < 7 * 86400):
                data[kind + '_previous'] = {'ids': old, 'at': at}
        data[kind] = new
        data[kind + '_at'] = int(now)
    data['at'] = int(now)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(path + '.tmp', path)
    except OSError:
        return read_top(path)  # Only advertise what POV can read.
    return data


def may_ask(has_video, trailer_on):
    """Whether the list may be asked for now: not while a film or an episode plays, but a trailer over the home is no
    reason to wait -- the owner's phone, 6 Dec 2026: a home trailer played for a minute and a half, and the answer came
    only when he left that screen (Player.HasVideo is true under a trailer too)."""
    return not has_video or bool(trailer_on)


def changed_on_home(before, after):
    """A list that was on the home and still is, with other titles (or another order): its row's address is the same,
    so the home rows must be asked again to show it. A list that turns on or off changes the address itself."""
    for kind in ('movie', 'tv'):
        old, new = before.get(kind), after.get(kind)
        if after.get(kind + '_shared') and before.get(kind + '_previous') != after.get(kind + '_previous'):
            return True
        if isinstance(old, list) and isinstance(new, list) and len(old) >= FULL and len(new) >= FULL and old != new:
            return True
    return False


def show_props(home, top):
    """The home window says which of the build's own lists is full (Onyx's Top 10 row follows)."""
    for kind in ('movie', 'tv'):
        ids = valid_ids(top.get(kind))
        home.setProperty(PROP % kind, '1' if len(ids) >= FULL else '')


def next_query(top, kind, now):
    stamp = top.get(kind + '_received', top.get(kind + '_at', top.get('at')))
    if (len(valid_ids(top.get(kind))) >= FULL and type(stamp) in (int, float)
            and 0 <= now - stamp < TOP_EVERY_S):
        return stamp + TOP_EVERY_S
    return now + FIRST_TOP_S


def watch():
    """The Wizard's start-up service runs this as one of its threads."""
    import xbmc
    import xbmcaddon
    import xbmcgui
    import xbmcvfs

    def log(text):
        xbmc.log('[POV IL community] %s' % text, xbmc.LOGINFO)

    monitor = xbmc.Monitor()
    home = xbmcgui.Window(10000)
    folder = xbmcvfs.translatePath(DATA)
    top_path = os.path.join(folder, TOP_FILE)
    last = read_top(top_path)
    show_props(home, last)
    home.setProperty('povil.community.session', str(time.time_ns()))
    state = State(os.path.join(folder, STATE_FILE))
    player = xbmc.Player()
    # What plays is read on every tick, not from Kodi's playback events: this thread starts only after the start-up
    # service's first steps, and a film already playing then had no event for it (QA Kodi: nothing was counted).
    # A new file is a new playback. The trailer's mark is read on every tick too: a film started over a home trailer
    # may begin before the trailer desk clears it (and a trailer never reaches ten minutes anyway).
    playing = {'file': None, 'what': None, 'seen': 0}
    now = time.time()
    due = {kind: next_query(last, kind, now) for kind in ('movie', 'tv')}
    for kind in due:
        home.clearProperty('povil.community.fallback.' + kind)
    initial = True
    while not monitor.abortRequested():
        if not initial and monitor.waitForAbort(TICK_S):
            break
        if xbmcvfs.translatePath(DATA) != folder:
            return
        first, initial = initial, False
        try:
            addon = xbmcaddon.Addon(WIZARD)
            share = addon.getSetting(SETTING) != 'false'
            version = addon.getAddonInfo('version')
            try:
                playing_file = player.getPlayingFile() if player.isPlayingVideo() else None
            except RuntimeError:                     # it stopped in between
                playing_file = None
            if playing_file != playing['file']:
                what = None
                if playing_file:
                    tag = player.getVideoInfoTag()
                    what = what_plays(tag.getMediaType(), tag.getUniqueID('tmdb'), tag.getDbId())
                playing.update(file=playing_file, what=what, seen=0)
            what = playing['what']
            if not first and what and not xbmc.getCondVisibility('Player.Paused') and not home.getProperty('povil.tr.on'):
                playing['seen'] += TICK_S
                if playing['seen'] >= WATCH_S:
                    playing['what'] = None           # once a playback
                    if share and not monitor.abortRequested() and report(base_of(home, xbmcvfs), what, state, time.time(), version):
                        log('counted a %s' % ('film' if what[0] == 'movie' else 'series'))
            if time.time() >= min(due.values()) and may_ask(xbmc.getCondVisibility('Player.HasVideo'), home.getProperty('povil.tr.on')):
                base = base_of(home, xbmcvfs)
                before = last
                # Let the visible tab render before the second request completes.
                order = ('tv', 'movie') if home.getProperty('povil.tab') == 'tv' else ('movie', 'tv')
                for kind in order:
                    if time.time() < due[kind] or monitor.abortRequested():
                        continue
                    if xbmcvfs.translatePath(DATA) != folder:
                        return
                    due[kind] = time.time() + TOP_RETRY_S
                    found = fetch_top(base, version, stop=monitor.abortRequested, kinds=(kind,)) if base else {}
                    if monitor.abortRequested() or xbmcvfs.translatePath(DATA) != folder:
                        return
                    if len(found.get(kind, [])) >= FULL:
                        last = write_top(top_path, found, time.time())
                        if last.get(kind) == found[kind]:
                            due[kind] = time.time() + TOP_EVERY_S
                        show_props(home, last)
                    # Never start Trakt speculatively. Only permit it after a
                    # failed request on a profile with no usable saved chart.
                    missing = len(valid_ids(last.get(kind))) < FULL
                    home.setProperty('povil.community.fallback.' + kind, '1' if missing else '')
                if changed_on_home(before, last) and xbmc.getSkinDir() in (ONYX, 'skin.povil.onyx2'):
                    if monitor.waitForAbort(REFRESH_AFTER_S):
                        break
                    if xbmcvfs.translatePath(DATA) == folder:
                        xbmc.executebuiltin(REFRESH_ROWS)
                        log('the home rows asked again: a list changed')
        except Exception as exc:
            # (never the address: only the kind of failure)
            log('skipped: %s' % type(exc).__name__)
