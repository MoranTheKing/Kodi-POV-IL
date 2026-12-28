"""Activate a complete build skin through Kodi's live settings API."""
import importlib.util
import json
import os
import threading
import hashlib
import uuid
import zipfile
import xml.etree.ElementTree as ET

import xbmc
import xbmcvfs
from resources.libs import kodi_command
from resources.libs.patches import povil_place
import xbmcgui

SKINS = ('skin.estuary', 'skin.fentastic', 'skin.arctic.fuse.3', 'skin.povil.onyx', 'skin.povil.onyx2')
# The skin a new installation and a new profile open with.
DEFAULT_SKIN = 'skin.povil.onyx'
FENTASTIC, ARCTIC, ESTUARY = 'skin.fentastic', 'skin.arctic.fuse.3', 'skin.estuary'
# Estuary's sidebar in this build: no pages of a library of one's own, which is empty here.
NO_PAGES = ('HomeMenuNoMusicButton', 'HomeMenuNoMusicVideoButton', 'HomeMenuNoTVButton', 'HomeMenuNoRadioButton',
            'HomeMenuNoGamesButton', 'HomeMenuNoPicturesButton', 'HomeMenuNoVideosButton', 'HomeMenuNoWeatherButton')
PAGES = ('HomeMenuNoFavButton', 'HomeMenuNoProgramsButton')
NO_LIBRARY = ('HomeMenuNoMovieButton', 'HomeMenuNoTVShowButton')
SIDEBAR_V1, SIDEBAR_V2 = 'POVIL.BuildSidebarReady', 'POVIL.BuildSidebarReadyV2'


def close_switch_menu():
    """Dismiss our power-menu entry point before opening the skin picker."""
    if not xbmc.getCondVisibility('Window.IsVisible(10111)'):
        return True
    xbmc.executebuiltin('Dialog.Close(10111,true)')
    monitor = xbmc.Monitor()
    for _ in range(20):
        if not xbmc.getCondVisibility('Window.IsVisible(10111)'):
            return True
        if monitor.waitForAbort(0.1):
            return False
    xbmc.log('[POV IL] Skin switch deferred: power menu did not close', xbmc.LOGWARNING)
    return False


def rpc(method, params):
    reply = json.loads(xbmc.executeJSONRPC(json.dumps(dict(
        jsonrpc='2.0', id=1, method=method, params=params))))
    if 'error' in reply or 'result' not in reply:
        raise RuntimeError('Build skin API failed: ' + method)
    return reply['result']


def enable_skin(ident, visiting=None):
    """Enable installed dependencies first; never clone an add-on database."""
    visiting = set() if visiting is None else visiting
    if ident in visiting:
        return False
    visiting.add(ident)
    try:
        path = povil_place.path('special://home/addons/' + ident + '/addon.xml')
        if os.path.isfile(path):
            for row in ET.parse(path).getroot().findall('requires/import'):
                dependency = row.get('addon', '')
                # kodi.resource is a native API capability, not an installed
                # add-on returned by JSON-RPC (used by Arctic's font package).
                if (row.get('optional') != 'true' and dependency != 'kodi.resource'
                        and not dependency.startswith('xbmc.')):
                    if not enable_skin(dependency, visiting):
                        return False
        details = rpc('Addons.GetAddonDetails', dict(addonid=ident, properties=['enabled']))['addon']
        if details['enabled'] is not True:
            rpc('Addons.SetAddonEnabled', dict(addonid=ident, enabled=True))
        return rpc('Addons.GetAddonDetails', dict(addonid=ident, properties=['enabled']))['addon']['enabled'] is True
    except (OSError, ET.ParseError, RuntimeError, KeyError) as exc:
        xbmc.log('[POV IL] Skin dependency unavailable: %s (%s)' %
                 (ident, type(exc).__name__), xbmc.LOGWARNING)
        return False
    finally:
        visiting.remove(ident)


def confirm_requested_skin(target):
    """Accept the exact native retention question only during our own request."""
    if target not in SKINS:
        return False
    home = xbmcgui.Window(10000)
    if (home.getProperty('POVIL.RequestedSkin') != target or
            home.getProperty('POVIL.SkinConfirmed') == target or
            xbmcgui.getCurrentWindowDialogId() != 10100 or
            not xbmc.getCondVisibility('Window.IsVisible(yesnodialog)')):
        return False
    try:
        # Kodi's label wrapper returns its Python-side strText, which is empty
        # for native headings. The textbox API reads the real text under the
        # native GUI lock. Discard wrappers before clicking/unloading anything.
        dialog = xbmcgui.Window(10100)
        control = dialog.getControl(9)
        body = control.getText()
        del control, dialog
    except (RuntimeError, AttributeError):
        return False
    if body != xbmc.getLocalizedString(13111):
        return False
    if (xbmcgui.getCurrentWindowDialogId() != 10100 or
            home.getProperty('POVIL.RequestedSkin') != target or
            home.getProperty('POVIL.SkinConfirmed') == target):
        return False
    home.setProperty('POVIL.SkinConfirmed', target)
    xbmc.executebuiltin('SendClick(10100,11)')
    return True


def persist_live_settings():
    """Use Kodi's native save path before a profile unload discards live values."""
    # Settings.SetSettingValue changes memory only in Kodi 21. Every Skin.*
    # command calls CSettings::Save on the GUI thread, preserving all current
    # values. This one names a setting no skin has: Skin.SetBool would also have
    # the skin's own file written half a second later, and Arctic Fuse 3 loads
    # itself anew just then (1 of 5 first starts lost its settings).
    kodi_command.finish('Skin.Reset(POVIL.NothingToReset)')
    path = xbmcvfs.translatePath('special://profile/guisettings.xml')
    monitor = xbmc.Monitor()
    for _ in range(15):         # (a busy disk: the file is still being written when we look)
        try:
            saved = ET.parse(path).getroot().find("setting[@id='lookandfeel.skin']")
            if saved is not None and saved.text == xbmc.getSkinDir():
                return True
        except (OSError, ET.ParseError):
            pass
        if monitor.waitForAbort(0.2):
            break
    return False


def activate(target):
    if target not in SKINS or not enable_skin(target):
        return False
    monitor = xbmc.Monitor()
    if monitor.abortRequested():
        return False
    changed = xbmc.getSkinDir() != target
    if changed:
        selected = rpc('Settings.GetSettingValue', dict(setting='lookandfeel.skin'))['value']
        if selected == target:
            # Force a genuine change after native loading fell back from a
            # disabled skin, even if settings still name the desired skin.
            if rpc('Settings.SetSettingValue', dict(setting='lookandfeel.skin', value=xbmc.getSkinDir())) is not True:
                return False
        home = xbmcgui.Window(10000)
        home.clearProperty('POVIL.SkinConfirmed')
        home.setProperty('POVIL.RequestedSkin', target)
        finished = threading.Event()
        def observe():
            for _ in range(100):
                if finished.is_set() or monitor.abortRequested():
                    return
                if confirm_requested_skin(target):
                    return
                finished.wait(0.2)
        observer = threading.Thread(target=observe, daemon=True)
        observer.start()
        try:
            if rpc('Settings.SetSettingValue', dict(setting='lookandfeel.skin', value=target)) is not True:
                return False
            # JSON-RPC updates the setting before the GUI processes ReloadSkin.
            # Keep the scoped request alive until the native window acknowledges
            # and closes its exact retention question, then verify the result.
            for _ in range(100):
                if monitor.waitForAbort(0.2):
                    return False
                confirm_requested_skin(target)
                if (home.getProperty('POVIL.SkinConfirmed') == target and xbmc.getSkinDir() == target
                        and not xbmc.getCondVisibility('Window.IsVisible(yesnodialog)')):
                    break
            else:
                return False
        finally:
            finished.set()
            observer.join(1)
            home.clearProperty('POVIL.RequestedSkin')
            home.clearProperty('POVIL.SkinConfirmed')
    return xbmc.getSkinDir() == target and persist_live_settings()


def prepare_active_skin_defaults():
    """Initialize the build's Estuary sidebar once in each native profile."""
    from resources.libs import child_profiles
    child_changed = child_profiles.sync_active()
    if xbmc.getSkinDir() != ESTUARY:
        return child_changed
    if xbmc.getCondVisibility('Skin.HasSetting(%s)' % SIDEBAR_V2):
        return child_changed
    # The config pack contains no Estuary settings.xml. New native profiles
    # therefore inherit Kodi's unrelated sidebar items unless initialized
    # through the skin API after activation. Keep later user choices intact.
    # (A skin that is chosen in our menu has them in its file before it comes:
    # estuary_first_settings.)
    if not xbmc.getCondVisibility('Skin.HasSetting(%s)' % SIDEBAR_V1):
        for name in NO_PAGES:
            kodi_command.finish('Skin.SetBool({})'.format(name))
        for name in PAGES:
            kodi_command.finish('Skin.Reset({})'.format(name))
    # Restore the simple tile-based build home. V1 incorrectly enabled stock
    # movie/TV library pages; correct those two flags once in existing profiles.
    for name in NO_LIBRARY + (SIDEBAR_V1, SIDEBAR_V2):
        kodi_command.finish('Skin.SetBool({})'.format(name))
    return True


def estuary_first_settings(profile):
    """What prepare_active_skin_defaults() tells an Estuary that is on the screen, for one that is about to come: into
    its settings file. Kodi reads the file when it loads the skin, so its sidebar is the build's from the first picture on."""
    from resources.libs import child_profiles
    path = os.path.join(profile, 'addon_data', ESTUARY, 'settings.xml')
    try:
        root = ET.parse(path).getroot() if os.path.isfile(path) else ET.Element('settings')
    except ET.ParseError:
        root = ET.Element('settings')           # (Kodi itself would begin with an empty one)
    rows = {(row.get('id') or '').lower(): row for row in root.findall('setting')}

    def on(name):
        return name.lower() in rows and rows[name.lower()].text == 'true'

    def put(name, value):
        row = rows.get(name.lower())
        if row is None:
            row = rows[name.lower()] = ET.SubElement(root, 'setting', id=name)
        row.set('type', 'bool')
        row.text = value

    if on(SIDEBAR_V2):
        return False
    if not on(SIDEBAR_V1):
        for name in NO_PAGES:
            put(name, 'true')
        for name in PAGES:
            put(name, 'false')
    for name in NO_LIBRARY + (SIDEBAR_V1, SIDEBAR_V2):
        put(name, 'true')
    return child_profiles.write_xml(path, root)


def ask_moransubs(more=''):
    """Arctic Fuse 3's rows and Hebrew are MoranSubs' work: its resources namespace stays in an interpreter of its own."""
    key = 'POVIL.BuildSkin.' + uuid.uuid4().hex
    home = xbmcgui.Window(10000)
    home.clearProperty(key)
    xbmc.executebuiltin('RunScript(service.subtitles.kodipovilai,action=prepare_build_skin,request={}{})'.format(key, more))
    monitor = xbmc.Monitor()
    try:
        for _ in range(300):
            result = home.getProperty(key)
            if result:
                return result == 'ready'
            if monitor.waitForAbort(0.2):
                return False
        return False
    finally:
        home.clearProperty(key)


def prepare_layout(coming=None):
    """Seed shipped layout only when absent; use the active profile's paths.

    coming: a skin that was chosen and is not on the screen yet. What it reads while Kodi loads it is laid out before."""
    from resources.libs import profile_store, fentastic_widgets, build_profiles
    archive = povil_place.path('special://home/addons/plugin.program.kodipovilwizard/resources/bootstrap/config.zip')
    with open(archive, 'rb') as handle:
        if hashlib.sha256(handle.read()).hexdigest() != profile_store.BOOTSTRAP_SHA256:
            raise RuntimeError('Build layout defaults failed integrity verification')
    profile = xbmcvfs.translatePath('special://profile/')
    # Include skins installed on demand before their first profile logout.
    build_profiles.install_login_hooks()
    if coming is None:
        prepare_active_skin_defaults()
    with zipfile.ZipFile(archive) as source:
        for name in ('addon_data/script.fentastic.helper/cpath_cache.db',
                     'addon_data/skin.fentastic/settings.xml',
                     'addon_data/skin.arctic.fuse.3/settings.xml'):
            if name in source.namelist():
                profile_store.write_missing(profile, name, source.read(name))
    if coming in (None, FENTASTIC):
        fentastic_widgets.repair(reload_skin=False)
    if coming == ESTUARY:
        estuary_first_settings(profile)
    if (coming or xbmc.getSkinDir()) != ARCTIC:
        return True
    return ask_moransubs(',skin=' + ARCTIC if coming else '')


def pictures_and_shortcuts(coming=None):
    """The build's pictures and shortcuts for the skin on the screen, or for the one that is coming."""
    path = povil_place.path('special://home/addons/plugin.program.orderfavourites-hebrew/resources/lib/media_installer.py')
    spec = importlib.util.spec_from_file_location('povil_skin_media', path)
    media = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(media)
    if coming and hasattr(media, 'for_a_skin'):         # (before 1.4.19 it only knew the skin on the screen)
        return media.for_a_skin(coming)
    return media.install_and_verify_global_media_assets()


def refresh_home():
    """Refresh the active skin's tiles and media without provider requests."""
    if not pictures_and_shortcuts():
        return False
    if not prepare_layout():
        return False
    xbmc.executebuiltin('ActivateWindow(home)')
    xbmc.sleep(700)         # Kodi writes what was just set half a second later: not while it reads it (skin_keeper.py)
    xbmc.executebuiltin('ReloadSkin()')
    return True


def at_home():
    """Kodi opens the home itself when its question about the new skin was answered. Where it did not, we do."""
    monitor = xbmc.Monitor()
    for _ in range(30):
        if xbmc.getCondVisibility('Window.IsActive(home)'):
            return
        if monitor.waitForAbort(0.1):
            return
    xbmc.executebuiltin('ActivateWindow(home)')


def switch(target, begins=None):
    """Another skin of the build, in this profile.

    Everything it reads while Kodi loads it is laid out BEFORE it comes, so that it is loaded once and is right in its
    first picture. (Until 0.5.114 it was loaded, then dressed, then loaded again: FENtastic's rows stood empty for ten
    seconds more, and Arctic Fuse 3 was loaded seven times and began with boxes in place of Hebrew letters.)
    begins: called when all is ready and the change itself begins; the window that told of the preparations closes there."""
    from resources.libs.patches import profile_age_guard
    policy = profile_age_guard.active_policy()
    if xbmc.getCondVisibility('Player.Playing') or (policy is not None and policy.get('blocked')):
        return False
    if policy is not None:
        from resources.libs import child_profiles, build_profiles
        if not profile_age_guard.host_integrity(xbmcvfs.translatePath('special://home/addons/')):
            return False
        child_profiles.seed_skin_flags(xbmcvfs.translatePath('special://profile/'))
        build_profiles.install_login_hooks()
    again = xbmc.getSkinDir() == target     # (only mended where it stands)
    if not again:
        if not pictures_and_shortcuts(target):      # (the next start lays out what is missing)
            xbmc.log('[POV IL] Skin switch: not every picture or shortcut could be laid out', xbmc.LOGWARNING)
        # Arctic Fuse 3's part is MoranSubs'. One that does not know the question yet does its work when the skin is there.
        if not prepare_layout(target) and target != ARCTIC:
            return False
        from resources.libs import skin_keeper
        skin_keeper.begin(target)
    if begins is not None and not begins():
        if not again:           # "cancel" in the last moment: the skin that stays has its own shortcuts
            pictures_and_shortcuts(xbmc.getSkinDir())
        return False
    if not activate(target):
        return False
    try:
        # A deliberate choice: the host watch must not "restore" AF3 over it.
        from resources.libs import host_patch_watch
        host_patch_watch.remember_skin(target)
    except Exception:
        pass
    if again:
        return refresh_home()
    if prepare_active_skin_defaults():      # (a flag of the profile the skin did not know yet, as a child's)
        xbmc.sleep(700)         # Kodi writes what was just set half a second later: not while it reads it (skin_keeper.py)
        xbmc.executebuiltin('ReloadSkin()')
    at_home()
    if target == ARCTIC:        # it builds its rows by itself when its home opens: whether they stand
        return ask_moransubs(',prepared=true')
    return True
