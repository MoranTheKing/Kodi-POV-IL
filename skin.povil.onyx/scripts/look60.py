"""The looks of Onyx. The skin starts with the new one ("living", version 5). looks/onyx4.zip holds the files of version 4 that differ from it,
looks/onyx3.zip the ones of version 3 that differ from version 4, looks/classic.zip the ones of the look before that. They are packed because most viewers never
open them, and the installer on every device takes 30 MB of a skin and not more.
The first switch keeps the files it replaces in looks/living, so the way back never needs a download.
    RunScript(special://skin/scripts/look60.py,ask)              the viewer chooses
    RunScript(special://skin/scripts/look60.py,living|onyx4|onyx3|classic)   Home asks for it when this profile chose another look
The choice is a skin setting, so it is kept for each profile and stays after an update of the skin.
    RunScript(special://skin/scripts/look60.py,resume)          Home asks once in every run of Kodi
A switch leaves a note (looks/.swap) until its last file is in. A switch that was cut (power, Android closing Kodi) is
finished from that note the next time Home opens, and files of a half-switched skin are never kept as a look.
    RunScript(special://skin/scripts/look60.py,safe)            the new look did not open here (Startup.xml): the one before it
    RunScript(special://skin/scripts/look60.py,guests)          the add-ons' own search and source windows
Kodi looks for an add-on's window first in its folder resources/skins/<skin id>/xml. Ours go there: no file of the add-on
changes, another skin never sees them, and a window is used only while everything it shows still exists in the add-on's own."""
import io, os, re, sys, zipfile, zlib, time
import povil_place
import xbmc, xbmcgui, xbmcvfs
import ask62              # (before anything is read)

SKIN = 'skin.povil.onyx'
NAMES = ('living', 'onyx4', 'onyx3', 'classic')
FROM = {'living': ('living',), 'onyx4': ('onyx4', 'living'), 'onyx3': ('onyx3', 'onyx4', 'living'), 'classic': ('classic', 'onyx3', 'onyx4', 'living')}   # where the files of a look come from: the first folder that has it
CHOICE = {'onyx4': 'LivingOnyx4', 'onyx3': 'LivingOnyx3', 'classic': 'LivingClassic'}   # what a profile has chosen; neither of them: the new look
HOME = 'xml/Home.xml'
# the add-on's own code that fills each window
DRIVERS = {'sources_results.xml': 'sources.py', 'sources_info.xml': 'sources.py', 'contextmenu.xml': 'sources.py',
           'progress_media.xml': 'progress.py', 'source_results.xml': 'source_results.py', 'source_progress.xml': 'source_progress.py',
           'episodes.xml': 'episodes.py', 'playnext.xml': 'playnext.py', 'playnext_stillwatching.xml': 'playnext_stillwatching.py',
           'skip_intro.xml': 'skip_intro.py', 'script.moransubs.chooser.xml': 'subs_chooser.py'}


def packs(root):
    """The older looks. Each is read whole: nothing stays open while an update replaces the folder."""
    found = {}
    for name in NAMES[1:]:
        with open(os.path.join(root, 'looks', name + '.zip'), 'rb') as f:
            data = f.read()
        try:
            found[name] = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise OSError('a damaged pack')
    return found


def read(name):
    with open(name, 'rb') as f:
        return f.read()


def write_whole(data, target):
    """Whole. (On the disk as well after settle().)"""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as f:
        f.write(data)
    if os.path.getsize(target) != len(data):
        raise OSError('short copy')


def settle(files):
    """All of it is on the disk before anybody counts on it: first everything is written, then the disk is asked, several files at a time."""
    from concurrent.futures import ThreadPoolExecutor

    def flush(name):
        with open(name, 'rb+') as f:
            os.fsync(f.fileno())
    with ThreadPoolExecutor(8) as pool:
        for _ in pool.map(flush, files):
            pass


def tell(percent):
    """How far the switch is (change() puts a bar on the screen)."""


def swap(temp, target):
    """In one step: the file is the old one or the new one. Windows refuses while somebody reads it, so it is asked again."""
    for left in (3, 2, 1, 0):
        try:
            return os.replace(temp, target)
        except PermissionError:
            if not left:
                raise
            xbmc.sleep(120)


def remove(name):
    try:
        os.remove(name)
    except OSError:
        pass


def version(root):
    found = re.search(r'<addon\b[^>]*?\sversion="([^"]+)"', text(os.path.join(root, 'addon.xml')))
    return found.group(1) if found else ''


def note(root, *name):
    """What a note of the switch says, when this version of the skin wrote it. After an update every file is new."""
    path = os.path.join(root, 'looks', *name)
    try:
        said = text(path).split()
    except OSError:
        return ''
    return said[0] if said[1:] == [version(root)] else ''


def write(root, word, *name):
    path = os.path.join(root, 'looks', *name)
    try:
        with open(path + '.new', 'w') as f:
            f.write('%s %s' % (word, version(root)))
            f.flush()
            os.fsync(f.fileno())
        swap(path + '.new', path)
    except OSError:
        remove(path + '.new')
        raise


def every(old):
    """All the files that change when the look does."""
    return sorted({rel for pack in old.values() for rel in pack.namelist()})


def has(root, old, folder, rel):
    return rel in old[folder].namelist() if folder in old else os.path.isfile(os.path.join(root, 'looks', folder, rel))


def content(root, old, name, rel):
    """What this file holds in the look: its own, or else the one of the look after it."""
    folder = next((x for x in FROM[name] if has(root, old, x, rel)), None)
    if folder is None:
        raise OSError('gone')
    if folder not in old:
        return read(os.path.join(root, 'looks', folder, rel))
    try:
        return old[folder].read(rel)
    except (zipfile.BadZipFile, zlib.error, EOFError):
        raise OSError('a damaged pack')


def inside(root):
    """The look whose Home is in now."""
    found = re.search(r'<window\b[^>]*\spovil_look="(\w+)"', text(os.path.join(root, HOME)))
    return found.group(1) if found and found.group(1) in NAMES else 'classic'


def keep(root, old):
    """The new look's files are kept beside the older ones before one of those comes in. Each time, not once: after an update of the
    skin the copy from last time is out of date. Never from a skin that is half-way between the looks."""
    whole = note(root, 'living', '.whole')
    if note(root, '.swap') or inside(root) != 'living':   # cut, or an older look is in
        if whole:
            return
        raise OSError('nothing to keep')
    new = os.path.join(root, 'looks', 'living')
    os.makedirs(new, exist_ok=True)
    remove(os.path.join(new, '.whole'))
    before, todo = version(root), [rel for rel in every(old) if os.path.isfile(os.path.join(root, rel))]
    for rel in todo:
        write_whole(read(os.path.join(root, rel)), os.path.join(new, rel))
    tell(25)
    settle([os.path.join(new, rel) for rel in todo])
    if version(root) != before or not all(os.path.isfile(os.path.join(new, rel)) for rel in todo):
        raise OSError('an update came in the middle')
    write(root, 'living', 'living', '.whole')


def text(name):
    with open(name, encoding='utf-8-sig', errors='replace') as f:
        return f.read()


OURS, LOOP = ('d.', 'five.', 'inf.', 'studio.', 'povil.', 'living.'), {'7760', '7770', '7790'}      # what the skin fills itself in these windows; the lines its own loop reads, and a scroll bar


def fits(ours, theirs, code):
    """Everything our window shows is still filled by the add-on, and every control it looks for is still ours."""
    try:
        a, b = text(ours), text(theirs)
    except OSError:
        return False
    code = re.sub(r'#.*', '', code)
    names = {n for n in re.findall(r'Property\(([A-Za-z_]+\.[^)]*)\)', a) if not n.startswith(OURS)}
    ids = {i for i in re.findall(r'<control[^>]* id="(\d+)"', a) if not re.match(r'87\d{4}$', i)} - LOOP
    asked = set(re.findall(r'(?:getControl|setFocusId)\((\d+)\)|_id\s*=\s*(\d+)|\bcontrolId\s*==\s*(\d+)', code))
    asked = {x for pair in asked for x in pair if x} & set(re.findall(r' id="(\d+)"', b))
    return bool(names) and all(n in b or n in code for n in names) and ids <= set(re.findall(r' id="(\d+)"', b)) and asked <= ids


def guests(root, on):
    n = 0
    base = os.path.join(root, 'resources', 'guests')
    for addon in (os.listdir(base) if os.path.isdir(base) else ()):
        skins = os.path.join(povil_place.under(xbmcvfs.translatePath('special://home/addons/'), addon), 'resources', 'skins')
        default = os.path.join(skins, 'Default', '1080i')
        if not os.path.isdir(default):
            continue
        folder = os.path.join(skins, SKIN, 'xml')
        lib = os.path.join(os.path.dirname(skins), 'lib')
        for name in os.listdir(os.path.join(base, addon)):
            ours, target = os.path.join(base, addon, name), os.path.join(folder, name)
            driver = next((d for d in (os.path.join(lib, 'windows', DRIVERS.get(name, '')), os.path.join(lib, DRIVERS.get(name, ''))) if os.path.isfile(d)), '')
            try:
                if on and driver and fits(ours, os.path.join(default, name), text(driver)):
                    with open(ours, 'rb') as f:
                        new = f.read()
                    if os.path.exists(target):
                        with open(target, 'rb') as f:
                            if f.read() == new:
                                n += 1
                                continue
                    os.makedirs(folder, exist_ok=True)
                    with open(target + '.new', 'wb') as f:
                        f.write(new)
                    os.replace(target + '.new', target)
                    n += 1
                elif os.path.exists(target):
                    os.remove(target)
            except OSError as exc:
                xbmc.log('[Onyx look] %s for %s' % (type(exc).__name__, name), xbmc.LOGWARNING)
    return n


def seen():
    """Which versions of the add-ons were checked. A skin timer compares it: an update of an add-on replaces its whole folder."""
    home = xbmcgui.Window(10000)
    for key, addon in (('pov', 'plugin.video.pov'), ('umb', 'plugin.video.umbrella'), ('subs', 'service.subtitles.kodipovilai')):
        home.setProperty('living.guests.' + key, xbmc.getInfoLabel('System.AddonVersion(%s)' % addon))


def lay(root, old, name, only=None):
    """Every file first lands beside the one it replaces: a full disk is found before anything changes. Then one by one,
    Home first, because Home is what notices that this profile chose another look. Returns what is in."""
    todo = [rel for rel in every(old) if (only is None or rel in only) and any(has(root, old, x, rel) for x in FROM[name])]   # a drawing only an older look uses may stay where it is
    todo.sort(key=lambda rel: (rel != HOME, rel))
    done = []
    try:
        for rel in todo:
            write_whole(content(root, old, name, rel), os.path.join(root, rel) + '.new')
        tell(70)
        settle([os.path.join(root, rel) + '.new' for rel in todo])
        tell(90)
        if not (note(root, '.swap') and note(root, 'living', '.whole')):   # no way back: an update replaced the folder
            raise OSError('an update came in the middle')
        for rel in todo:
            swap(os.path.join(root, rel) + '.new', os.path.join(root, rel))
            done.append(rel)
    except OSError as exc:
        xbmc.log('[Onyx look] %s after %d of %d files' % (type(exc).__name__, len(done), len(todo)), xbmc.LOGWARNING)
        for rel in todo:
            remove(os.path.join(root, rel) + '.new')
    return done, len(done) == len(todo)


def put(root, name):
    """1 = the look is in, 0 = nothing changed, -1 = half-way: the note stays, and the next Home finishes it."""
    try:
        before, old = inside(root), packs(root)
        if name != 'living':
            keep(root, old)
        elif not note(root, 'living', '.whole'):
            raise OSError('no whole copy')
        if sum(has(root, old, name, rel) for rel in every(old)) < 10:
            raise OSError('no files')
        cut = note(root, '.swap')
        write(root, name, '.swap')
    except OSError as exc:
        xbmc.log('[Onyx look] %s before the switch' % type(exc).__name__, xbmc.LOGWARNING)
        return 0
    done, whole = lay(root, old, name)
    if not whole and not note(root, '.swap'):   # an update replaced the whole skin meanwhile: its files stay
        return 0
    if not whole and (cut or not lay(root, old, before, set(done))[1]):
        return -1
    for rel in every(old):   # a switch that was cut can have left one beside a file which this look does not have
        if os.path.exists(os.path.join(root, rel) + '.new'):
            remove(os.path.join(root, rel) + '.new')
    remove(os.path.join(root, 'looks', '.swap'))
    return 1 if whole else 0


def change(name, quiet, chose=True):
    """chose: somebody has chosen it this moment, and that is written down. A home only asks for what this profile chose long ago, and then no choice is written:
    behind the "who is watching" screen the first home still opens with the settings of the profile before, and what is written then can land with the wrong one."""
    if name not in NAMES or xbmc.getSkinDir() != SKIN:
        return
    mon = xbmc.Monitor()
    home = xbmcgui.Window(10000)
    if home.getProperty('living.look'):
        return
    me = '%d.%d' % (os.getpid(), id(mon))
    home.setProperty('living.look', me)   # from here a trailer of the home is stopped and none starts (Timers.xml)
    xbmc.sleep(60)   # two of Home's questions may come together: the last one to write goes on alone
    if home.getProperty('living.look') != me:
        return
    try:
        for _ in range(24):   # a trailer takes a moment to end
            if not xbmc.getCondVisibility('Player.HasVideo'):
                break
            if mon.waitForAbort(.25):
                return
        else:
            if not quiet:
                xbmcgui.Dialog().notification('Onyx', 'אפשר להחליף מראה כשלא מתנגן סרטון', time=3500, sound=False)
            return
        if not chose and chosen() != name:   # another profile has come in: its own home asks for itself
            return
        root = xbmcvfs.translatePath('special://skin/')
        global tell
        bar, was = None if quiet else xbmcgui.DialogProgressBG(), tell
        if bar:
            bar.create('אוניקס', 'מחליפים עיצוב, עוד רגע')
            tell = bar.update
        try:
            did = put(root, name)
        finally:
            tell = was
            if bar:
                bar.close()
        if did == -1:
            home.clearProperty('living.whole')   # the next Home asks to finish it
        if did == 1:
            if chose:
                for look, choice in CHOICE.items():
                    finish('Skin.%s(%s)' % ('SetBool' if look == name else 'Reset', choice))
            if name == 'onyx4' and chose:          # (no tour of what was there yesterday)
                finish('Skin.SetBool(DeepHello)')
            if xbmc.getCondVisibility('Integer.IsEqual(System.ProfileCount,1) + !String.IsEmpty(Skin.String(LivingStarts))'):
                finish('Skin.Reset(LivingStarts)')   # another look begins with a clean count (Startup.xml)
            home.clearProperty('living.count')
            if name != 'living':
                unhang()
                if chose:                        # (the older looks have no button for the night: what was lifted goes back by their timer povil_day)
                    finish('Skin.Reset(Night5)')
                home.clearProperty('d.run')      # the loops behind the new look's stage end (deep62.py, five5.py)
                home.clearProperty('five.run')
            for k in ('state', 'par', 'A', 'B', 'tab'):
                home.clearProperty('living.' + k)
            home.clearProperty('povil.touchmap')     # (3.0.2 and the look before)
            home.clearProperty('povil.touch')        # every look has its own rules for a finger: its home writes them again
            guests(root, name != 'classic')
            seen()
            xbmc.sleep(800)            # Kodi writes what was just set half a second later: not while it reads it
            finish('ReloadSkin()')
            xbmc.sleep(700)
        elif not quiet:
            xbmcgui.Dialog().notification('Onyx', 'לא הצלחנו להחליף מראה. לא השתנה כלום' if did == 0 else
                                          'ההחלפה נקטעה. המראה הנוכחי יחזור לעצמו בכניסה הבאה למסך הבית', time=3500, sound=False)
    finally:
        home.clearProperty('living.look')


def unhang():
    """The home as it was hangs where Kodi takes its first picture from (wake12.py, camera)."""
    path = xbmcvfs.translatePath('special://home/media/splash.jpg')
    try:
        with open(path, 'rb') as one:
            ours = b'povil:home ' in one.read(4096)
    except OSError:
        return
    if ours:
        remove(path)


def chosen():
    return next((look for look in ('classic', 'onyx3', 'onyx4') if xbmc.getCondVisibility('Skin.HasSetting(%s)' % CHOICE[look])), 'living')


def resume():
    """A switch that was cut is finished, to the look this profile chose. Asked again by the next Home until it is whole."""
    root = xbmcvfs.translatePath('special://skin/')
    if note(root, '.swap'):
        change(chosen(), True, False)
    home = xbmcgui.Window(10000)
    if not note(root, '.swap') and not home.getProperty('living.look'):
        for name in ('.swap', '.swap.new', os.path.join('living', '.whole.new')):   # a note from before an update, or one that was cut itself
            remove(os.path.join(root, 'looks', name))
        home.setProperty('living.whole', '1')


def finish(command, seconds=60):
    """One of Kodi's own commands, done to its end, with the lock of all of Kodi's Python left free meanwhile."""
    home, mon = xbmcgui.Window(10000), xbmc.Monitor()
    mark = 'povil.done.look.%x' % id(mon)
    xbmc.executebuiltin(command)
    xbmc.executebuiltin('SetProperty(%s,1,home)' % mark)
    end = time.monotonic() + seconds
    while not home.getProperty(mark):
        if time.monotonic() > end or mon.waitForAbort(.02):
            return
    home.clearProperty(mark)


def ordinary():
    """Kodi keeps the log of the run before this one, and writes this into it last, when somebody has closed it."""
    try:
        with open(xbmcvfs.translatePath('special://logpath/kodi.old.log'), 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            return b'Exiting the application' in f.read()
    except OSError:
        return False


def safe():
    """Twice in a row Kodi had closed before the new look's home stood. Now a quiet window is open, and no home yet.
    Behind the "who is watching" screen Kodi loads the skin once more; that window says "go" when this is over."""
    home, mon = xbmcgui.Window(10000), xbmc.Monitor()
    for _ in range(100):
        if home.getProperty('living.safe') == 'go':
            break
        if mon.waitForAbort(.05):
            return
    finish('Skin.Reset(LivingStarts)')   # first of all: whatever happens here, the next start counts from the beginning
    home.setProperty('living.safe', 'done')   # from here the window opens the home as soon as Kodi shows it again
    before = chosen()
    if not ordinary():
        change(before if before != 'living' else 'onyx4', True)
    if xbmc.getCondVisibility('Window.IsActive(1175)'):   # (after the change the window opens the home itself)
        finish('ReplaceWindow(home)')
    if before == 'living' and chosen() != before:
        for _ in range(60):
            if xbmc.getCondVisibility('Window.IsVisible(home) + !System.HasActiveModalDialog'):
                break
            if mon.waitForAbort(.5):
                return
        xbmcgui.Dialog().ok('אוניקס', 'בשתי הפעמים האחרונות קודי נסגר כשהעיצוב החדש עלה, אז חזרנו לעיצוב הקודם.[CR]'
                            'רוצים לנסות שוב? הגדרות, ואז "החלפת מראה".')


def ask():
    # the files are everyone's: a child does not change them
    if xbmc.getCondVisibility('Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)'):
        return
    now = chosen()
    rows = [('living', 'אוניקס 5, העיצוב החדש'), ('onyx4', 'אוניקס 4'), ('onyx3', 'אוניקס 3'), ('classic', 'אוניקס 2')]
    k = xbmcgui.Dialog().select('איזה עיצוב תרצו?', [text + ('  \u00b7  פעיל עכשיו' if look == now else '') for look, text in rows],
                                preselect=[look for look, _ in rows].index(now))
    if k >= 0 and rows[k][0] != now:
        change(rows[k][0], False)


if __name__ == '__main__':
    what = (sys.argv[1:2] or [''])[0]
    if what == 'guests':
        if xbmc.getSkinDir() == SKIN:
            seen()   # first: an update that lands in the middle is noticed again
            guests(xbmcvfs.translatePath('special://skin/'), chosen() != 'classic')
    elif what == 'ask':
        ask()
    elif what in ('resume', 'safe'):
        if xbmc.getSkinDir() == SKIN:
            (resume if what == 'resume' else safe)()
    else:
        say = sys.argv[2:3] == ['say']   # the viewer chose it a moment ago and waits for an answer; a home asks without it
        change(what, not say, say)
