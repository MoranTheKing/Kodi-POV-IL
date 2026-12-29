# -*- coding: utf-8 -*-
"""The home's first row, made while Kodi is still busy with the home itself.

Kodi asks an add-on for a row only when the home's window has been read (half a second on a strong computer, three on a
slow box), and then a new Python has to wake up, find the saved copy and make ten titles of it, some sixty calls each: on
the slow box the home stood without a film for another four seconds (test Android, 27 Dec 2026). None of that needs the
home. So two scripts share the work:

* prepare() -- started by Onyx in the window BEFORE the home (Startup.xml, scripts/wake12.py). It knows which list was
  asked first at the last start, makes the same titles from the saved copy (pov_list_snapshot.serve_early) and keeps them,
  together with every call that would have gone to Kodi, until somebody asks.
* answered() -- the first thing in POV's router.py. It says which list Kodi wants and under which number, and prepare()
  hands the finished titles over at once.

Whenever anything is not as expected (another list, no saved copy, a script that fell over) the router simply does what it
always did. The two talk through small files in Kodi's temp folder: a window property would have to wait for the main
thread, which is reading the home just then. One question per start, and never from a children's profile (its home asks for
other lists).

Most viewers begin at "who is watching" (the build shows that screen to everybody). There prepare() begins with that
screen: the row is made for whoever was there before and lies ready until somebody is chosen; for somebody else, or when
the screen has stood there for a long while, it is made once more at that moment.

Nothing here may ask Kodi for a label or a condition: Kodi 21 falls over a question that is asked while the home is being
read (safe_labels.py)."""
import os
import sys
import time

FOLDER = 'special://temp/povil_first/'
LAST = 'first_row.txt'              # beside the saved copies: the list that was asked first at the last start (its address, its
#                                     question, and the add-ons' versions it was saved under)
LONGEST = 30.0                      # prepare() waits for the question at most this long
OLD = 600.0                         # ("who is watching" may stand there all night: what was made longer ago is made again)
PATIENCE = 8.0                      # and the router for the answer
CALLS = ('addDirectoryItem', 'addDirectoryItems', 'addSortMethod', 'endOfDirectory', 'setContent', 'setPluginCategory',
         'setPluginFanart', 'setProperty')

_real, _into = {}, []               # (in prepare) Kodi's own calls; the list they are kept in now
shown = False                       # (in the router) the saved copy is on the screen already: only its renewal is left


def _put(folder, name, text):
    """A whole file or none."""
    path = os.path.join(folder, name)
    with open(path + '.new', 'w', encoding='utf-8') as out:
        out.write(text)
    os.replace(path + '.new', path)


def _get(folder, name):
    try:
        with open(os.path.join(folder, name), encoding='utf-8') as source:
            return source.read()
    except (OSError, ValueError):
        return None


def _drop(folder, name):
    try:
        os.remove(os.path.join(folder, name))
    except OSError:
        pass


def _claim(folder):
    """True for one only: the first list of this start - or whoever says that nobody may ask any more."""
    try:
        os.close(os.open(os.path.join(folder, 'claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except OSError:
        return False


# ------------------------------------------------------------------------- the router's side

def answered(argv):
    """True: Kodi has its list and nothing is left to do. False: go on as always; first_row.shown says whether a copy that
    has grown old is on the screen meanwhile."""
    global shown
    shown = False
    if len(argv) < 3 or int(argv[1]) < 0:
        return False                # (something to do, not a list to show)
    import xbmcvfs
    folder = xbmcvfs.translatePath(FOLDER)
    if (_get(folder, 'ready') or '').split(' ')[0] != str(os.getpid()):
        return False
    if not _claim(folder):          # the first list of this start, and only that one
        return False
    try:
        _put(folder, 'asked', '\n'.join((argv[1], argv[0], argv[2])))
    except OSError:
        return False
    end = time.time() + PATIENCE
    said = None
    while said is None:
        time.sleep(.004)
        said = _get(folder, 'done')
        if said is None and time.time() > end:
            try:
                os.rename(os.path.join(folder, 'asked'), os.path.join(folder, 'late'))
                return False        # nobody has taken the question, and nobody can any more
            except OSError:
                if time.time() > end + 20:
                    return False
    shown = said in ('fresh', 'stale')
    return said == 'fresh'


# ------------------------------------------------------------------------- made ahead

def _make(base, query):
    """The titles of the list, and send(number) that hands them to Kodi; None when there is no copy that may be shown."""
    import xbmcplugin
    import povil_rtl
    import pov_list_snapshot
    kept, mine = [], sys.argv

    def later(name):
        def call(handle, *args, **kwargs):
            _into[0].append((name, args, kwargs))
            return True
        return call
    _into[:] = [kept]
    for name in CALLS:
        if name not in _real:           # (once: at "who is watching" the row may be made a second time)
            _real[name] = getattr(xbmcplugin, name)
            setattr(xbmcplugin, name, later(name))
    sys.argv = [base, '0', query, 'resume:false']
    try:
        povil_rtl.install(pov=True)     # (it lies over the calls that are kept, as it lies over Kodi's own in the router)
        over = pov_list_snapshot.serve_early(sys.argv, ahead=True)
    finally:
        sys.argv = mine
    if not callable(over) or not kept or kept[-1][0] != 'endOfDirectory':
        return None

    def send(handle):
        for name, args, kwargs in kept:
            _real[name](handle, *args, **kwargs)
        return 'stale' if over() else 'fresh'
    send.kept = kept
    return send


def _titles(name, args):
    """The titles in a call that was kept."""
    if name == 'addDirectoryItems':
        return [entry[1] for entry in args[0]]
    return [args[1]] if name == 'addDirectoryItem' and len(args) > 1 else []


class _Row:
    """The home's first row for whoever's profile is open now."""
    def __init__(self, profile):
        import xbmc
        begun, self.profile, self.send = time.time(), profile, None
        self.store = os.path.join(profile, 'povil_snapshots')
        self.known = (_get(self.store, LAST) or '').split('\n')
        self.last = self.known[:2]
        try:
            if len(self.last) != 2:     # (a new device: the Kodi 22 app has brought the home's lists along)
                import pov_list_snapshot
                import xbmcvfs
                first = pov_list_snapshot.brought_first(profile, xbmcvfs.translatePath(pov_list_snapshot.BROUGHT))
                self.last = ['plugin://plugin.video.pov/', first] if first else []
            if self.last:
                self.send = _make(*self.last)
        except Exception as why:
            xbmc.log('[POV IL first row] not made: %s' % type(why).__name__, xbmc.LOGINFO)
        self.at = time.time()
        self.took = self.at - begun

    def titles(self):
        return [title for name, args, _ in (self.send.kept if self.send else ()) for title in _titles(name, args)]


def _same_list(asked, known):
    """The words that only make Kodi ask once more do not count, as for the saved copies."""
    from pov_list_snapshot import _asked
    return asked[:1] == known[:1] and [_asked([None, None, x]) for x in asked[1:]] == [_asked([None, None, x]) for x in known[1:]]


_over = []


def give_up():
    """A list of the home has been answered. When it was not by us, the first one was quicker than we were (a device that
    was busy), and nobody will ask any more: prepare(), in another thread of this script, ends - unless somebody is just
    waiting for its answer: several lists may ask at the same time."""
    _over.append(True)


def prepare(then=None, still=None):
    """True: the row is on the screen, by this script's hand. then(titles) is called as soon as they are made (none of them
    when there is no copy that may be shown): from there on this script only waits. still() is true as long as "who is
    watching" stands on the screen: nobody can ask yet, and then() may come a second time."""
    import xbmc
    import xbmcvfs
    monitor = xbmc.Monitor()        # (at once: one that is made after Kodi has said that it closes never hears of it)
    folder, me = xbmcvfs.translatePath(FOLDER), '%d %.6f' % (os.getpid(), time.time())
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        _drop(folder, name)
    where = 'special://profile/addon_data/plugin.video.pov/'
    _put(folder, 'ready', me)
    try:
        row = _Row(xbmcvfs.translatePath(where))
        if then:
            then(row.titles())
        since = look = time.time()
        patience = LONGEST
        while not monitor.abortRequested():
            now = time.time()
            if now >= look:
                look = now + .1
                if _get(folder, 'ready') != me:
                    return False    # (the home of somebody else is being prepared: their own script does it)
                if (_over or now - since > patience) and patience:
                    if _claim(folder):
                        return False                # nobody has asked, and nobody can any more
                    patience, since = 0, now        # (somebody is just asking: their question lies there in a moment)
                if still is not None:
                    since = now
                    if not still():
                        still = None
                        profile = xbmcvfs.translatePath(where)
                        if profile != row.profile or not 0 <= now - row.at < OLD:
                            row = _Row(profile)
                            if then:
                                then(row.titles())
                            since = time.time()
            if os.path.exists(os.path.join(folder, 'asked')):
                break
            if not patience and now - since > 2:
                return False
            monitor.waitForAbort(.004 if still is None else .05)       # (Kodi 21 tells a script of the skin only while it waits this way)
        else:
            return False
        try:
            os.rename(os.path.join(folder, 'asked'), os.path.join(folder, 'taken'))
        except OSError:
            return False            # (the router has given up waiting)
        waited = time.time() - row.at
        handle, base, query = (_get(folder, 'taken') or '\n\n').split('\n')
        said = 'no'
        try:
            if row.send is not None and _same_list([base, query], row.last) and xbmcvfs.translatePath(where) == row.profile:        # (whose home asks?)
                said = row.send(int(handle))
        finally:
            _put(folder, 'done', said)
        xbmc.log('[POV IL first row] %s made in %d ms, asked %d ms later' % (said, row.took * 1000, waited * 1000), xbmc.LOGINFO)
        if 'mode=build_' in query and os.path.isdir(row.store):
            import pov_list_snapshot
            before = row.known[2] if len(row.known) > 2 and _same_list([base, query], row.known[:2]) else ''
            now = [base, query, pov_list_snapshot.saved_under(row.profile, base, query, before)]
            if now != row.known:
                _put(row.store, LAST, '\n'.join(now))
        return said != 'no'
    finally:
        if _get(folder, 'ready') == me:
            _drop(folder, 'ready')
