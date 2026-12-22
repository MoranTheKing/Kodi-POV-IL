"""The two looks of Onyx. The skin starts with the new one; looks/classic holds the files of the previous one that differ.
The first switch keeps the files it replaces in looks/living, so the way back never needs a download.
    RunScript(special://skin/scripts/look60.py,ask)              the viewer chooses
    RunScript(special://skin/scripts/look60.py,living|classic)   Home asks for it when this profile chose the other look
The choice is a skin setting, so it is kept for each profile and stays after an update of the skin.
    RunScript(special://skin/scripts/look60.py,guests)          the add-ons' own search and source windows
Kodi looks for an add-on's window first in its folder resources/skins/<skin id>/xml. Ours go there: no file of the add-on
changes, another skin never sees them, and a window is used only while everything it shows still exists in the add-on's own."""
import os, re, shutil, sys
import xbmc, xbmcgui, xbmcvfs

SKIN = 'skin.povil.onyx'
NAMES = ('living', 'classic')
# the add-on's own code that fills each window
DRIVERS = {'sources_results.xml': 'sources.py', 'sources_info.xml': 'sources.py', 'contextmenu.xml': 'sources.py',
           'progress_media.xml': 'progress.py', 'source_results.xml': 'source_results.py', 'source_progress.xml': 'source_progress.py',
           'episodes.xml': 'episodes.py', 'playnext.xml': 'playnext.py', 'playnext_stillwatching.xml': 'playnext_stillwatching.py',
           'skip_intro.xml': 'skip_intro.py'}


def files(folder):
    for base, _, names in os.walk(folder):
        for n in names:
            f = os.path.join(base, n)
            yield f, os.path.relpath(f, folder)


def keep(root):
    """The new look's files are kept beside the previous one's before it comes in. Each time, not once: after an update of the
    skin the copy from last time is out of date."""
    old, new = (os.path.join(root, 'looks', n) for n in ('classic', 'living'))
    done = os.path.join(new, '.whole')
    if 'povil_child=' not in text(os.path.join(root, 'xml', 'Home.xml')):   # the previous look is already in
        if os.path.exists(done):
            return
        raise OSError('nothing to keep')
    if os.path.exists(done):
        os.remove(done)
    for f, rel in list(files(old)):
        target = os.path.join(new, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(root, rel), target)
        if os.path.getsize(target) != os.path.getsize(os.path.join(root, rel)):
            raise OSError('short copy')
    with open(done, 'w') as f:
        f.write('1')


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
    asked = set(re.findall(r'(?:getControl|setFocusId)\((\d+)\)', code)) & set(re.findall(r' id="(\d+)"', b))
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


def put(root, name):
    """Every file is swapped whole. A failure half-way puts the other look back."""
    source = os.path.join(root, 'looks', name)
    todo = list(files(source))
    if len(todo) < 10:
        return False
    done = []
    try:
        if name == 'classic':
            keep(root)
        for f, rel in todo:
            target = os.path.join(root, rel)
            temp = target + '.new'
            shutil.copyfile(f, temp)
            if os.path.getsize(temp) != os.path.getsize(f):
                raise OSError('short copy')
            os.replace(temp, target)
            done.append(rel)
        return True
    except OSError as exc:
        xbmc.log('[Onyx look] %s after %d files' % (type(exc).__name__, len(done)), xbmc.LOGWARNING)
        other = os.path.join(root, 'looks', NAMES[1 - NAMES.index(name)])
        for rel in done:
            try:
                shutil.copyfile(os.path.join(other, rel), os.path.join(root, rel))
            except OSError:
                pass
        return False


def change(name, quiet):
    if name not in NAMES or xbmc.getSkinDir() != SKIN:
        return
    mon = xbmc.Monitor()
    for _ in range(24):   # a trailer behind Home ends by itself a moment after the viewer moves away
        if not xbmc.getCondVisibility('Player.HasVideo'):
            break
        if mon.waitForAbort(.25):
            return
    else:
        if not quiet:
            xbmcgui.Dialog().notification('Onyx', 'אפשר להחליף מראה כשלא מתנגן סרטון', time=3500, sound=False)
        return
    home = xbmcgui.Window(10000)
    if home.getProperty('living.look'):
        return
    home.setProperty('living.look', '1')
    try:
        if put(xbmcvfs.translatePath('special://skin/'), name):
            xbmc.executebuiltin('Skin.SetBool(LivingClassic)' if name == 'classic' else 'Skin.Reset(LivingClassic)', True)
            for k in ('state', 'par', 'A', 'B', 'tab'):
                home.clearProperty('living.' + k)
            guests(xbmcvfs.translatePath('special://skin/'), name == 'living')
            seen()
            xbmc.sleep(250)
            xbmc.executebuiltin('ReloadSkin()', True)
            xbmc.sleep(700)
        elif not quiet:
            xbmcgui.Dialog().notification('Onyx', 'לא הצלחנו להחליף מראה. לא השתנה כלום', time=3500, sound=False)
    finally:
        home.clearProperty('living.look')


def ask():
    classic = xbmc.getCondVisibility('Skin.HasSetting(LivingClassic)')
    title = 'לעבור לאוניקס החדש?' if classic else 'לחזור לאוניקס הקודם?'
    if xbmcgui.Dialog().select(title, ['כן, להחליף עכשיו', 'להשאיר כמו שזה']) == 0:
        change('living' if classic else 'classic', False)


if __name__ == '__main__':
    what = (sys.argv[1:2] or [''])[0]
    if what == 'guests':
        if xbmc.getSkinDir() == SKIN:
            seen()   # first: an update that lands in the middle is noticed again
            guests(xbmcvfs.translatePath('special://skin/'), not xbmc.getCondVisibility('Skin.HasSetting(LivingClassic)'))
    elif what == 'ask':
        ask()
    else:
        change(what, True)
