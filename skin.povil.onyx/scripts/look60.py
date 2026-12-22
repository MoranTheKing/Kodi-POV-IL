"""The two looks of Onyx. The skin starts with the new one; looks/classic holds the files of the previous one that differ.
The first switch keeps the files it replaces in looks/living, so the way back never needs a download.
    RunScript(special://skin/scripts/look60.py,ask)              the viewer chooses
    RunScript(special://skin/scripts/look60.py,living|classic)   Home asks for it when this profile chose the other look
The choice is a skin setting, so it is kept for each profile and stays after an update of the skin.
    RunScript(special://skin/scripts/look60.py,resume)          Home asks once in every run of Kodi
A switch leaves a note (looks/.swap) until its last file is in. A switch that was cut (power, Android closing Kodi) is
finished from that note the next time Home opens, and files of a half-switched skin are never kept as a look.
    RunScript(special://skin/scripts/look60.py,guests)          the add-ons' own search and source windows
Kodi looks for an add-on's window first in its folder resources/skins/<skin id>/xml. Ours go there: no file of the add-on
changes, another skin never sees them, and a window is used only while everything it shows still exists in the add-on's own."""
import os, re, shutil, sys
import xbmc, xbmcgui, xbmcvfs

SKIN = 'skin.povil.onyx'
NAMES = ('living', 'classic')
HOME = os.path.join('xml', 'Home.xml')
# the add-on's own code that fills each window
DRIVERS = {'sources_results.xml': 'sources.py', 'sources_info.xml': 'sources.py', 'contextmenu.xml': 'sources.py',
           'progress_media.xml': 'progress.py', 'source_results.xml': 'source_results.py', 'source_progress.xml': 'source_progress.py',
           'episodes.xml': 'episodes.py', 'playnext.xml': 'playnext.py', 'playnext_stillwatching.xml': 'playnext_stillwatching.py',
           'skip_intro.xml': 'skip_intro.py'}


def files(folder):
    for base, _, names in os.walk(folder):
        for n in names:
            if n[0] == '.' or n.endswith('.new'):   # notes of the switch itself, and a copy that was cut
                continue
            f = os.path.join(base, n)
            yield f, os.path.relpath(f, folder)


def copy(source, target):
    """Whole and on the disk before anybody counts on it."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(source, 'rb') as f:
        data = f.read()
    with open(target, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if os.path.getsize(target) != len(data):
        raise OSError('short copy')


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


def keep(root):
    """The new look's files are kept beside the previous one's before it comes in. Each time, not once: after an update of the
    skin the copy from last time is out of date. Never from a skin that is half-way between the looks."""
    whole = note(root, 'living', '.whole')
    if note(root, '.swap') or 'povil_child=' not in text(os.path.join(root, HOME)):   # cut, or the previous look is in
        if whole:
            return
        raise OSError('nothing to keep')
    new = os.path.join(root, 'looks', 'living')
    os.makedirs(new, exist_ok=True)
    remove(os.path.join(new, '.whole'))
    before, todo = version(root), [rel for _, rel in files(os.path.join(root, 'looks', 'classic'))]
    for rel in todo:
        copy(os.path.join(root, rel), os.path.join(new, rel))
    if version(root) != before or not all(os.path.isfile(os.path.join(new, rel)) for rel in todo):
        raise OSError('an update came in the middle')
    write(root, 'living', 'living', '.whole')


def text(name):
    with open(name, encoding='utf-8-sig', errors='replace') as f:
        return f.read()


def fits(ours, theirs, code):
    """Everything our window shows is still filled by the add-on, and every control it looks for is still ours."""
    try:
        a, b = text(ours), text(theirs)
    except OSError:
        return False
    code = re.sub(r'#.*', '', code)
    names = set(re.findall(r'Property\(([A-Za-z_]+\.[^)]*)\)', a))
    ids = set(re.findall(r'<control[^>]* id="(\d+)"', a))
    asked = set(re.findall(r'(?:getControl|setFocusId)\((\d+)\)|_id\s*=\s*(\d+)', code))
    asked = {x for pair in asked for x in pair if x} & set(re.findall(r' id="(\d+)"', b))
    return bool(names) and all(n in b or n in code for n in names) and ids <= set(re.findall(r' id="(\d+)"', b)) and asked <= ids


def guests(root, on):
    n = 0
    base = os.path.join(root, 'resources', 'guests')
    for addon in (os.listdir(base) if os.path.isdir(base) else ()):
        skins = os.path.join(xbmcvfs.translatePath('special://home/addons/'), addon, 'resources', 'skins')
        default = os.path.join(skins, 'Default', '1080i')
        if not os.path.isdir(default):
            continue
        folder = os.path.join(skins, SKIN, 'xml')
        lib = os.path.join(os.path.dirname(skins), 'lib', 'windows')
        for name in os.listdir(os.path.join(base, addon)):
            ours, target = os.path.join(base, addon, name), os.path.join(folder, name)
            driver = os.path.join(lib, DRIVERS.get(name, ''))
            try:
                if on and os.path.isfile(driver) and fits(ours, os.path.join(default, name), text(driver)):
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
    for key, addon in (('pov', 'plugin.video.pov'), ('umb', 'plugin.video.umbrella')):
        home.setProperty('living.guests.' + key, xbmc.getInfoLabel('System.AddonVersion(%s)' % addon))


def lay(root, name, only=None):
    """Every file first lands beside the one it replaces: a full disk is found before anything changes. Then one by one,
    Home first, because Home is what notices that this profile chose the other look. Returns what is in."""
    source = os.path.join(root, 'looks', name)
    todo = sorted((rel for _, rel in files(source) if only is None or rel in only), key=lambda rel: (rel != HOME, rel))
    done = []
    try:
        for rel in todo:
            copy(os.path.join(source, rel), os.path.join(root, rel) + '.new')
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
    other = NAMES[1 - NAMES.index(name)]
    try:
        if name == 'classic':
            keep(root)
        elif not note(root, 'living', '.whole'):
            raise OSError('no whole copy')
        if len(list(files(os.path.join(root, 'looks', name)))) < 10:
            raise OSError('no files')
        cut = note(root, '.swap')
        write(root, name, '.swap')
    except OSError as exc:
        xbmc.log('[Onyx look] %s before the switch' % type(exc).__name__, xbmc.LOGWARNING)
        return 0
    done, whole = lay(root, name)
    if not whole and not note(root, '.swap'):   # an update replaced the whole skin meanwhile: its files stay
        return 0
    if not whole and (cut or not lay(root, other, set(done))[1]):
        return -1
    remove(os.path.join(root, 'looks', '.swap'))
    return 1 if whole else 0


def change(name, quiet):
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
        root = xbmcvfs.translatePath('special://skin/')
        did = put(root, name)
        if did == -1:
            home.clearProperty('living.whole')   # the next Home asks to finish it
        if did == 1:
            xbmc.executebuiltin('Skin.SetBool(LivingClassic)' if name == 'classic' else 'Skin.Reset(LivingClassic)', True)
            for k in ('state', 'par', 'A', 'B', 'tab'):
                home.clearProperty('living.' + k)
            guests(root, name == 'living')
            seen()
            xbmc.sleep(250)
            xbmc.executebuiltin('ReloadSkin()', True)
            xbmc.sleep(700)
        elif not quiet:
            xbmcgui.Dialog().notification('Onyx', 'לא הצלחנו להחליף מראה. לא השתנה כלום' if did == 0 else
                                          'ההחלפה נקטעה. המראה הנוכחי יחזור לעצמו בכניסה הבאה למסך הבית', time=3500, sound=False)
    finally:
        home.clearProperty('living.look')


def classic():
    return xbmc.getCondVisibility('Skin.HasSetting(LivingClassic)')


def resume():
    """A switch that was cut is finished, to the look this profile chose. Asked again by the next Home until it is whole."""
    root = xbmcvfs.translatePath('special://skin/')
    if note(root, '.swap'):
        change('classic' if classic() else 'living', True)
    home = xbmcgui.Window(10000)
    if not note(root, '.swap') and not home.getProperty('living.look'):
        for name in ('.swap', '.swap.new', os.path.join('living', '.whole.new')):   # a note from before an update, or one that was cut itself
            remove(os.path.join(root, 'looks', name))
        home.setProperty('living.whole', '1')


def ask():
    # the files are everyone's: a child does not change them
    if xbmc.getCondVisibility('Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)'):
        return
    now = classic()
    title = 'לעבור לאוניקס החדש?' if now else 'לחזור לאוניקס הקודם?'
    if xbmcgui.Dialog().select(title, ['כן, להחליף עכשיו', 'להשאיר כמו שזה']) == 0:
        change('living' if now else 'classic', False)


if __name__ == '__main__':
    what = (sys.argv[1:2] or [''])[0]
    if what == 'guests':
        if xbmc.getSkinDir() == SKIN:
            seen()   # first: an update that lands in the middle is noticed again
            guests(xbmcvfs.translatePath('special://skin/'), not classic())
    elif what == 'ask':
        ask()
    elif what == 'resume':
        if xbmc.getSkinDir() == SKIN:
            resume()
    else:
        change(what, sys.argv[2:3] != ['say'])   # 'say': the viewer chose it a moment ago and waits for an answer
