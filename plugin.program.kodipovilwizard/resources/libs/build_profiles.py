"""Profile cards backed by Kodi's native profile creation, locks and loader."""
import json
import os
import time
import xml.etree.ElementTree as ET
import zipfile

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from resources.libs.patches import povil_place

from resources.libs import kodi_command, profile_store
from resources.libs.patches import profile_age_guard

WIZARD = 'plugin.program.kodipovilwizard'
SKINS = (('skin.povil.onyx', 'Onyx'), ('skin.fentastic', 'FENtastic'),
         ('skin.estuary', 'Estuary'), ('skin.arctic.fuse.3', 'Arctic Fuse 3'))


def _rpc(method, params=None):
    request = dict(jsonrpc='2.0', id=1, method=method)
    if params is not None:
        request['params'] = params
    reply = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    if 'error' in reply or 'result' not in reply:
        raise RuntimeError('Profile API failed: ' + method)
    return reply['result']


def _master_path():
    return xbmcvfs.translatePath('special://masterprofile/')


def is_master():
    # JSON-RPC returns a label, not a stable id. Native paths distinguish the
    # master even if someone creates another profile with the same name.
    return (os.path.normcase(os.path.realpath(xbmcvfs.translatePath('special://profile/'))) ==
            os.path.normcase(os.path.realpath(_master_path())))


def _require_master():
    if not is_master():
        xbmcgui.Dialog().ok('פרופילים', 'רק המשתמש הראשי יכול להוסיף ולנהל פרופילים.')
        return False
    return True


def _seed(profile):
    archive = os.path.join(xbmcaddon.Addon(WIZARD).getAddonInfo('path'),
                           'resources', 'bootstrap', 'config.zip')
    result = profile_store.seed_profile(_master_path(), profile, archive, prepare_login=is_master())
    if is_master():
        from resources.libs import profile_home
        profile_home.prepare(_master_path(), profile)
    return result


def repair_active():
    """Repair a native-created secondary profile before fresh-install gating."""
    if is_master():
        return
    active = os.path.realpath(xbmcvfs.translatePath('special://profile/'))
    for profile in profile_store.registered_profiles(_master_path()):
        try:
            target = profile_store.profile_path(_master_path(), profile)
        except ValueError:
            continue
        if profile['id'] == 0 or target != active:
            continue
        was_ready = os.path.isfile(os.path.join(active, 'kodipovil.profile_addons_ready'))
        _seed(profile)
        if not was_ready:
            # Addon settings may have been cached before the missing file was
            # seeded. Apply the small wizard bootstrap through Kodi's API.
            addon = xbmcaddon.Addon(WIZARD)
            root = ET.parse(os.path.join(active, 'addon_data', WIZARD, 'settings.xml')).getroot()
            for item in root.findall('setting'):
                if item.get('id') in ('buildname', 'buildversion', 'installed',
                                      'config_applied_version', 'build_skin_switch_notifcation_dismiss'):
                    addon.setSetting(item.get('id'), item.text or '')
        return


def prepare_inactive():
    """Repair unfinished existing profiles before the next native login."""
    if not is_master():
        return
    master = _master_path()
    if not os.path.isfile(os.path.join(master, 'kodipovil.provisioned')):
        return
    for profile in profile_store.registered_profiles(master):
        if profile['id'] == 0:
            continue
        try:
            path = profile_store.profile_path(master, profile)
            if not os.path.isfile(os.path.join(path, 'kodipovil.profile_home_ready')):
                _seed(profile)
        except (OSError, ValueError, ET.ParseError, zipfile.BadZipFile):
            xbmc.log('[Profiles] inactive home preparation deferred', xbmc.LOGWARNING)


def install_bootstrap(path):
    """The home screen of a skin starts profile_bootstrap.py with it."""
    import re
    import tempfile
    with open(path, encoding='utf-8-sig') as source:
        text = source.read()
    if 'profile_bootstrap.py' not in text:
        bootstrap = '<onload>RunScript(%sprofile_bootstrap.py)</onload>' % povil_place.special('special://home/addons/plugin.program.kodipovilwizard/')
        changed, count = re.subn(r'(<window(?:\s[^>]*)?>)', r'\1\n    ' + bootstrap, text, count=1)
        if count == 1:
            ET.fromstring(changed)
            fd, temporary = tempfile.mkstemp(prefix='.povil-profile-', dir=os.path.dirname(path))
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    output.write(changed)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)


LOOKED_AT = tuple('%s/%s' % (folder, name) for folder in ('xml', '1080i', '720p')
                  for name in ('Home.xml', 'Home_child.xml', 'LoginScreen.xml', 'Font.xml', 'Includes_Font.xml')) + (
                      'resources/ChildHome.xml', 'resources/login/ProfileLogin.xml')


def _skins_stand(addons):
    """The files install_login_hooks() goes by, as they stand: where, how long, since when."""
    found = [xbmcaddon.Addon(WIZARD).getAddonInfo('version')]
    for ident, _label in SKINS:
        skin = povil_place.under(addons, ident)
        for part in LOOKED_AT if os.path.isdir(skin) else ():
            try:
                file = os.stat(os.path.join(skin, *part.split('/')))
            except OSError:
                continue
            found.append('%s/%s %d %d' % (skin, part, file.st_size, file.st_mtime_ns))
    return '\n'.join(found)


def install_login_hooks():
    """Keep profile bootstrap and the native branded picker in build skins.

    It reads every window it looks after (Onyx's home alone is 2 MB), at every
    start of Kodi, and finds the same each time: a tenth of a second on a PC,
    a second and more of a weak streamer, just when its home comes up. What was
    in order is written down, and only looked at again when a file has changed."""
    addons = xbmcvfs.translatePath('special://home/addons/')
    receipt = os.path.join(xbmcvfs.translatePath('special://masterprofile/addon_data/'), WIZARD, 'skins_in_order.txt')
    try:
        with open(receipt, encoding='utf-8') as kept:
            if kept.read() == _skins_stand(addons):
                return
    except (OSError, ValueError):
        pass
    active_home_changed, deferred = False, False
    for ident, _label in SKINS:
        for folder in ('xml', '1080i', '720p'):
            path = os.path.join(povil_place.under(addons, ident), folder, 'Home.xml')
            if not os.path.isfile(path):
                continue
            try:
                from resources.libs import child_profiles
                if child_profiles.install_home(path) and ident == xbmc.getSkinDir():
                    active_home_changed = True
                install_bootstrap(path)
            except (OSError, ValueError, ET.ParseError):
                deferred = True
                xbmc.log('[Profiles] startup hook deferred for ' + ident, xbmc.LOGWARNING)
        for folder in ('xml', '1080i', '720p'):
            path = os.path.join(povil_place.under(addons, ident), folder, 'LoginScreen.xml')
            if not os.path.isfile(path):
                continue
            try:
                install_login_design(path)
            except (OSError, ValueError, ET.ParseError):
                deferred = True
                xbmc.log('[Profiles] login hook deferred for ' + ident, xbmc.LOGWARNING)
    if not deferred:
        try:
            os.makedirs(os.path.dirname(receipt), exist_ok=True)
            with open(receipt, 'w', encoding='utf-8', newline='') as kept:
                kept.write(_skins_stand(addons))
        except OSError:
            pass
    if active_home_changed and profile_age_guard.active_policy() is not None:
        xbmc.executebuiltin('ReloadSkin()')


def install_login_design(path):
    """Replace presentation only; native list 52 still owns loading and PINs.
    A skin may bring its own picker, resources/login/ProfileLogin.xml (Onyx does since 4.0, for its
    new look). One that cannot be read or has no list 52 is passed over: ours comes instead."""
    import tempfile
    original = ET.parse(path).getroot()
    if original.find(".//control[@id='52']") is None:
        return False  # unknown third-party login contract
    own = os.path.join(os.path.dirname(os.path.dirname(path)), 'resources', 'login', 'ProfileLogin.xml')
    try:
        design = ET.parse(own).getroot()
        if design.tag != 'window' or design.find(".//control[@id='52']") is None:
            design = None
    except (OSError, ET.ParseError):    # an older look of the skin has an empty file there
        design = None
    skins_own = design is not None
    if not skins_own:
        source = os.path.join(xbmcaddon.Addon(WIZARD).getAddonInfo('path'),
                              'resources', 'skins', 'Default', '1080i', 'ProfileLogin.xml')
        design = ET.parse(source).getroot()
    # Keep skin-owned startup actions, excluding the obsolete auto-login hook
    # and the design's own warm-up action (it would be added once per pass).
    actions = [action for action in original.findall('onload')
               if 'single_profile_login.py' not in (action.text or '')
               and 'login_warm.py' not in (action.text or '')]
    for index, action in enumerate(actions):
        design.insert(index, action)
    if not skins_own:       # the skin's own is written in its own fonts
        from resources.libs import child_profiles
        child_profiles.adapt_fonts(design, path)
    changed = ET.tostring(design, encoding='utf-8', xml_declaration=True)
    if ET.tostring(original) == ET.tostring(design):
        return False
    fd, temporary = tempfile.mkstemp(prefix='.povil-login-', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(changed)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


def addon_enabled(ident):
    # System.HasAddon includes installed-but-disabled add-ons in Kodi 21.
    # The native Addons API exposes the actual profile-local enabled state.
    try:
        return _rpc('Addons.GetAddonDetails', dict(addonid=ident, properties=['enabled']))['addon']['enabled'] is True
    except (RuntimeError, KeyError, TypeError):
        return False


def prepare_first_login(monitor=None):
    """Register/enable installed build add-ons in the new profile's own DB.

    Kodi creates a separate Addons DB and initially disables third-party
    add-ons. Never copy the master's DB or undo an established user's choices.
    Dependencies are enabled before their consumers through Kodi's API.
    """
    if is_master():
        return True
    active = xbmcvfs.translatePath('special://profile/')
    receipt = os.path.join(active, 'kodipovil.profile_addons_ready')
    if os.path.isfile(receipt):
        return True
    required = (WIZARD, 'plugin.video.pov', 'skin.povil.onyx',
                'script.fentastic.helper', 'service.subtitles.kodipovilai',
                'plugin.program.orderfavourites-hebrew')
    addons = xbmcvfs.translatePath('special://home/addons/')
    graph = {}
    names = set(os.listdir(addons))
    if povil_place.inside():
        names.update(os.listdir(xbmcvfs.translatePath(povil_place.APP)))
    for name in names:
        manifest = os.path.join(povil_place.under(addons, name), 'addon.xml')
        if not os.path.isfile(manifest):
            continue
        try:
            root = ET.parse(manifest).getroot()
            if root.get('id') != name:
                continue
            graph[name] = [row.get('addon') for row in root.findall('requires/import')
                           if row.get('optional') != 'true']
        except (OSError, ET.ParseError):
            continue
    # Enable the installed build and its dependency closure, not arbitrary
    # third-party services the master may have intentionally disabled.
    build_addons = ('script.module.acctmgr', 'plugin.video.umbrella',
                    'plugin.video.idanplus', 'plugin.video.youtube',
                    'plugin.video.themoviedb.helper', 'resource.language.he_il',
                    'skin.estuary', 'skin.fentastic', 'repository.kodipovil')
    required += tuple(ident for ident in build_addons if ident in graph)
    if povil_place.inside() and 'script.fentastic.helper' not in graph:     # there it comes with FENtastic, when chosen
        required = tuple(ident for ident in required if ident != 'script.fentastic.helper')
    if all(addon_enabled(ident) for ident in required):
        profile_store.write_missing(active, 'kodipovil.profile_addons_ready', b'1')
        return True
    xbmc.executebuiltin('UpdateLocalAddons')
    monitor = monitor or xbmc.Monitor()
    if monitor.waitForAbort(0.5):
        return False
    done, visiting = set(), set()
    def enable(ident):
        if ident in done or ident not in graph or ident in visiting:
            return
        visiting.add(ident)
        for dependency in graph[ident]:
            enable(dependency)
        visiting.remove(ident)
        try:
            if not addon_enabled(ident):
                if not kodi_command.may_switch(monitor):
                    return
                _rpc('Addons.SetAddonEnabled', dict(addonid=ident, enabled=True))
        except RuntimeError:
            return  # failed dependencies can be retried on the next pass
        done.add(ident)
    for ident in required:
        enable(ident)
    for _ in range(15):
        if all(addon_enabled(ident) for ident in required):
            profile_store.write_missing(active, 'kodipovil.profile_addons_ready', b'1')
            return True
        for ident in required:
            done.discard(ident)
            enable(ident)
        if monitor.waitForAbort(0.5):
            return False
    return False


def _native_settings(monitor=None):
    monitor = monitor or xbmc.Monitor()
    # Dialog.ok/select return before their close animation releases Kodi's
    # modal window. ActivateWindow during that interval is silently refused.
    closing = time.monotonic() + 3
    while xbmcgui.getCurrentWindowDialogId() not in (0, 9999, 10000):
        if time.monotonic() >= closing or monitor.waitForAbort(0.1):
            return False
    xbmc.executebuiltin('ActivateWindow(10034)')
    deadline = time.monotonic() + 5
    lock_deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if xbmcgui.getCurrentWindowDialogId() in (10103, 10109, 10110):
            # Native profile locks can need more than five seconds of human
            # input. Wait for Kodi's own authorization without answering it.
            if time.monotonic() >= lock_deadline:
                return False
            deadline = time.monotonic() + 5
        elif xbmc.getCondVisibility('Window.IsActive(10034)'):
            return True
        if monitor.waitForAbort(0.1):
            break
    return False


LOGIN_ONCE = 'kodipovil.login_default_v2'       # until Wizard 0.5.117 the picker was switched on once, for everybody
LOGIN_FITS = 'kodipovil.login_fits'             # what the build itself made of the picker last: on / off
NO_DIALOG = (0, 9999, 10000)


def _login_plan(profiles, shown, last, once, here=False):
    """The picker "who is watching" belongs to a device with two profiles or more. Somebody alone gets the home at once.

    Returns (whether Kodi's switch has to be turned, what to remember). What somebody has set by hand against that stays:
    then the switch does not stand where the build left it. Where the first profile has a lock nothing is touched: its code
    is asked for in the picker, and before the window with the switch opens (`here`: it is open)."""
    if profiles[0]['lockmode'] and not here:
        return False, None
    want = 'on' if len(profiles) > 1 else 'off'
    if shown == (want == 'on'):
        return False, want
    if last == want:
        return False, None
    if want == 'on' and once and not last and not here:
        return False, want          # (two profiles, and the picker was switched off after the build had switched it on)
    return True, want


def _login_state(master):
    """The profiles, whether Kodi shows the picker, and what the build made of it last."""
    try:
        profiles = profile_store.registered_profiles(master)
    except FileNotFoundError:                   # Kodi writes it when there is something to write
        profiles = [{'id': 0, 'lockmode': 0}]
    except (OSError, ValueError, ET.ParseError):
        profiles = []
    try:
        with open(os.path.join(master, LOGIN_FITS), encoding='utf-8') as note:
            last = note.read(8).strip()
    except (OSError, ValueError):
        last = ''
    return (profiles, bool(xbmc.getCondVisibility('System.HasLoginScreen')), last,
            os.path.isfile(os.path.join(master, LOGIN_ONCE)))


def _turn_login(monitor, on):
    """Kodi's own switch, control 4 of its profile settings: it changes Kodi's memory and profiles.xml in one go."""
    if (_native_settings(monitor) and is_master() and xbmc.getCondVisibility('Window.IsActive(10034)') and
            xbmcgui.getCurrentWindowDialogId() in NO_DIALOG and
            bool(xbmc.getCondVisibility('System.HasLoginScreen')) != on):
        kodi_command.finish('SendClick(10034,4)')
    return bool(xbmc.getCondVisibility('System.HasLoginScreen')) == on


def _back_home(monitor):
    """Nobody is left standing in that window. On a slow box it may still be on its way; a dialog over it holds it for as long
    as it stands there; and a skin that is loaded anew in that moment brings it back."""
    came, end = False, time.monotonic() + 5
    while True:
        if xbmc.getCondVisibility('Window.IsActive(10034)'):
            came, end = True, time.monotonic() + 5
            if xbmcgui.getCurrentWindowDialogId() in NO_DIALOG:
                kodi_command.finish('ActivateWindow(home)', 5)
        elif came and xbmc.getCondVisibility('Window.IsActive(home)') or time.monotonic() >= end:
            return
        if monitor.waitForAbort(0.1):
            # Only this service stops (an update of the Wizard in the Kodi 22 app): Kodi does its orders one after the other,
            # so this one comes after the one that opens the window
            xbmc.executebuiltin('ActivateWindow(home)')
            return


def fit_login(monitor=None, here=False):
    """The picker follows the number of profiles (_login_plan). True when it was changed just now, None when that has to be
    tried again. `here`: Kodi's profile settings are open already, and stay open."""
    monitor = monitor or xbmc.Monitor()
    if not is_master():
        return False
    master = _master_path()
    profiles, shown, last, once = _login_state(master)
    if not profiles:
        return None                 # (profiles.xml cannot be read just now: looked at again)
    change, keep = _login_plan(profiles, shown, last, once, here)
    if change:
        # Onyx draws only its background in that window meanwhile: half a second of a settings screen looked like a fault
        if not here:
            xbmc.executebuiltin('SetProperty(povil.quiet,1,home)')
        try:
            if not _turn_login(monitor, keep == 'on'):
                return None
        finally:
            if not here:
                _back_home(monitor)
                xbmc.executebuiltin('ClearProperty(povil.quiet,home)')
        if keep == 'on':
            profile_store.forget_first_picture(master)
        xbmc.log('[Profiles] "who is watching" is %s now: %d profile(s)' % (keep, len(profiles)), xbmc.LOGINFO)
    if keep and keep != last:
        profile_store.put(master, LOGIN_FITS, keep.encode('ascii'))
    return change


def watch_login():
    """In a thread of the Wizard's service, in the first profile. A second profile brings the picker, however it was made, and
    takes it along when it leaves. Who is alone loses it at the first moment the home rests, before a trailer begins there:
    that is why the first minutes are looked at closely."""
    if not is_master():
        return                      # (every profile starts the services anew)
    monitor, since, answered, tries, again = xbmc.Monitor(), time.monotonic(), None, 3, 0
    young = True
    while tries and not monitor.waitForAbort(0.5 if young else 5):
        now = time.monotonic()
        young = now - since < 180
        if now < again:
            continue
        several = bool(xbmc.getCondVisibility('Integer.IsGreater(System.ProfileCount,1)'))
        shown = bool(xbmc.getCondVisibility('System.HasLoginScreen'))
        if monitor.abortRequested():    # (nobody answered any more: common/closing.py, patient)
            return
        if (several, shown) == answered:
            continue
        # (a key pressed while that window is open would be meant for the home. After the first minute one second has to do:
        # in Onyx the next trailer begins right after it)
        idle = 2 if now - since < 60 else 1 if young else 3
        if several != shown and (
                not xbmc.getCondVisibility('Window.IsActive(home) + !Player.HasMedia + System.IdleTime(%d)' % idle) or
                xbmcgui.getCurrentWindowDialogId() not in NO_DIALOG):
            continue
        try:
            changed = fit_login(monitor)
        except Exception as error:
            xbmc.log('[Profiles] the picker: %s' % type(error).__name__, xbmc.LOGWARNING)
            changed = None
        if changed is None:         # (what stood in the way may stand there for a while)
            tries, again = tries - 1, time.monotonic() + 30
        else:                       # it stays as it is: somebody's own choice, or a lock (and what was changed is looked at again)
            answered = (several, shown)


def resume_single_login():
    """Compatibility with older startup scripts; never skip explicit login."""
    return False


def copy_native_profile_defaults():
    """Answer only Kodi's two copy-default questions during add_profile()."""
    if not is_master() or xbmcgui.getCurrentWindowDialogId() != 10100:
        return False
    if xbmc.getInfoLabel('Control.GetLabel(1)') != xbmc.getLocalizedString(20058):
        return False
    if xbmc.getInfoLabel('Control.GetLabel(9)') not in (
            xbmc.getLocalizedString(20048), xbmc.getLocalizedString(20071)):
        return False
    if xbmc.getInfoLabel('Control.GetLabel(11)') != xbmc.getLocalizedString(20064):
        return False
    # Kodi ShowForProfile: no=20044 (start fresh), yes=20064 (copy default).
    kodi_command.finish('SendClick(10100,11)')
    return True


def choose_skin():
    policy = profile_age_guard.active_policy()
    if policy is not None and policy.get('blocked'):
        xbmcgui.Dialog().ok('סקין הפרופיל', 'יש להשלים קודם את בקרת ההורים במשתמש הראשי.')
        return
    if xbmc.getCondVisibility('Player.Playing'):
        xbmcgui.Dialog().ok('סקין הפרופיל', 'יש לעצור את הניגון לפני החלפת סקין.')
        return
    if not _wait_dialogs():
        return
    # The same picker/install path as the master includes on-demand AF3.
    # An installed-only menu made secondary profiles look like another build.
    from resources.libs import wizard
    wizard.build_switch_skin()


def _manage_profiles():
    """Use Kodi's native editor, including its lock checks and in-memory name updates."""
    if not _require_master() or not _native_settings():
        return
    xbmc.executebuiltin('SetFocus(9000,1,absolute)')
    if xbmc.Monitor().waitForAbort(0.2) or not is_master():
        return
    if xbmc.getCondVisibility('Window.IsActive(10034)'):
        xbmc.executebuiltin('SetFocus(2)')
        xbmcgui.Dialog().notification('שינוי שם', 'בחרו פרופיל ואז בחרו בשם שלו')


def add_profile():
    if not _require_master():
        return
    master = _master_path()
    before = profile_store.registered_profiles(master)
    if not os.path.isfile(os.path.join(master, 'kodipovil.provisioned')):
        xbmcgui.Dialog().ok('פרופילים', 'יש להשלים קודם את התקנת הבילד במשתמש הראשי.')
        return
    kind = xbmcgui.Dialog().select('איזה פרופיל להוסיף?', ['פרופיל רגיל', 'פרופיל ילדים עם הגבלת גיל'])
    if kind < 0:
        return
    from resources.libs import profile_connections
    connections = profile_connections.choose(master)
    if connections is None:
        return
    xbmcgui.Dialog().ok('הוספת פרופיל',
        'בחר שם ושמור את הפרופיל בחלון שייפתח. אפשר להשאיר את תיקיית הפרופיל המוצעת.\n'
        'המועדפים והבילד יתווספו אוטומטית, יחד עם החיבורים שסימנת.')
    if not _native_settings():
        return
    # Estuary-based skins show the profile list only on the second left-hand
    # category. Focus that native category before trying to focus its list.
    xbmc.executebuiltin('SetFocus(9000,1,absolute)')
    if xbmc.Monitor().waitForAbort(0.2):
        return
    xbmc.executebuiltin('SetFocus(2,{},absolute)'.format(len(before)))
    monitor = xbmc.Monitor()
    if monitor.waitForAbort(0.2):
        return
    if (not is_master() or not xbmc.getCondVisibility('Window.IsActive(10034)') or
            not xbmc.getCondVisibility('Control.HasFocus(2)') or
            xbmc.getInfoLabel('Container(2).CurrentItem') != str(len(before) + 1)):
        return
    # SendClick has no SELECT action code and cannot activate a native list
    # item. Action(Select) follows Kodi's actual add-profile path instead.
    xbmc.executebuiltin('Action(Select,10034)')
    deadline = time.monotonic() + 600
    saw_dialog = False
    child_locks = {}
    started = time.monotonic()
    idle_since = None
    while not monitor.abortRequested() and time.monotonic() < deadline:
        after = profile_store.registered_profiles(master)
        new = [p for p in after if p['id'] not in {v['id'] for v in before}]
        dialog = xbmcgui.getCurrentWindowDialogId()
        if dialog not in (0, 9999, 10034, 10000):
            saw_dialog = True
            idle_since = None
            copy_native_profile_defaults()
            if kind == 1:
                from resources.libs import child_profiles
                child_profiles.preset_native_locks(child_locks)
        elif saw_dialog:
            idle_since = idle_since or time.monotonic()
            if time.monotonic() - idle_since > 0.8:
                if not new or not is_master():
                    return
                try:
                    if kind == 1:
                        # An unfinished child setup must never become an unrestricted profile, because the parent cancels
                        # or because Kodi closes in the middle: this comes first.
                        profile_store.write_missing(profile_store.profile_path(master, new[0]),
                                                    profile_age_guard.CHILD_MARKER, b'1')
                    _seed(new[0])
                    profile_connections.copy_selected(master, new[0], connections)
                except (OSError, ValueError, ET.ParseError, zipfile.BadZipFile):
                    xbmcgui.Dialog().ok('פרופילים', 'לא ניתן להשלים את הפרופיל. חזור למשתמש הראשי ונסה שוב.')
                    return
                try:
                    fit_login(monitor, here=True)       # from the second one on Kodi asks at its start who is watching
                except Exception as error:                      # (the service looks again)
                    xbmc.log('[Profiles] "who is watching" waits: ' + type(error).__name__, xbmc.LOGWARNING)
                xbmc.executebuiltin('ActivateWindow(home)')
                if kind == 1:
                    from resources.libs import parental_profiles
                    parental_profiles.setup(new[0])
                    policy = profile_age_guard.policy_for(master, profile_store.profile_path(master, new[0]))
                    if not policy or policy.get('blocked'):
                        xbmcgui.Dialog().ok('פרופיל ילדים', 'הפרופיל נוצר, אך הגבלת הגיל עדיין לא הושלמה. השלם את בקרת ההורים מהמשתמש הראשי לפני השימוש.')
                        return
                if xbmcgui.Dialog().yesno('הפרופיל מוכן', 'לעבור עכשיו לפרופיל החדש?'):
                    load_profile(new[0]['name'])
                return
        elif time.monotonic() - started > 3:
            return  # native creation was not opened (skin navigation/lock)
        if monitor.waitForAbort(0.2):
            return


def load_profile(name):
    profiles = _rpc('Profiles.GetProfiles', dict(properties=['thumbnail', 'lockmode']))['profiles']
    if sum(p['label'] == name for p in profiles) > 1:
        xbmcgui.Dialog().ok('פרופילים', 'יש כמה פרופילים בשם הזה. שנו שם דרך ניהול הפרופילים במשתמש הראשי.')
        return
    if name not in [p['label'] for p in profiles]:
        return
    if name == _rpc('Profiles.GetCurrentProfile')['label']:
        return
    if xbmc.getCondVisibility('Player.Playing') and not xbmcgui.Dialog().yesno(
            'החלפת פרופיל', 'הניגון ייעצר במעבר לפרופיל אחר. להמשיך?'):
        return
    # Seed only as master, before target startup loads addon settings/favourites.
    if is_master():
        for profile in profile_store.registered_profiles(_master_path()):
            if profile['name'] == name and profile['id'] != 0:
                try:
                    profile_store.profile_path(_master_path(), profile)
                except ValueError:
                    break  # native external profiles remain usable as-is
                _seed(profile)
                break
    if not _wait_dialogs():
        return
    from resources.libs import build_skin
    if not build_skin.persist_live_settings():
        xbmcgui.Dialog().notification('החלפת פרופיל', 'שמירת ההגדרות לא הושלמה. נסה שוב.')
        return
    _rpc('Profiles.LoadProfile', dict(profile=name, prompt=True))
    # Profiles.LoadProfile posts a native GUI message. Return immediately:
    # waiting here races Kodi's shutdown of the departing Python services.
    # The skin's bootstrap hook enables startup in the destination profile.


def _wait_dialogs():
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + 3
    while xbmcgui.getCurrentWindowDialogId() not in (0, 9999, 10000):
        if time.monotonic() >= deadline or monitor.waitForAbort(0.1):
            return False
    return True


def open_child_content(kind):
    import xbmcvfs
    policy = profile_age_guard.active_policy()
    if policy is None:
        return
    if policy.get('blocked') or not profile_age_guard.host_integrity(xbmcvfs.translatePath('special://home/addons/')):
        xbmcgui.Dialog().ok('פרופיל ילדים', 'הסינון אינו מוכן. עבור למשתמש הראשי להשלמת העדכון או הגדרות הנעילה.')
        return
    routes = {
        'movie': 'mode=build_movie_list&action=tmdb_movies_genres&genre_id=10751&name=סרטים',
        'tv': 'mode=build_tvshow_list&action=tmdb_tv_genres&genre_id=10762&name=סדרות'}
    if kind == 'search':
        choice = xbmcgui.Dialog().select('מה לחפש?', ['סרט', 'סדרה'])
        if choice < 0:
            return
        routes['search'] = 'mode=get_search_term&mediatype=' + ('movie', 'tvshow')[choice]
    if kind not in routes or not _wait_dialogs():
        return
    xbmc.executebuiltin('ActivateWindow(10025,"plugin://plugin.video.pov/?{}",return)'.format(routes[kind]))


class ProfileCards(xbmcgui.WindowXMLDialog):
    def onInit(self):
        current = _rpc('Profiles.GetCurrentProfile')['label']
        self.profiles = _rpc('Profiles.GetProfiles', dict(properties=['thumbnail', 'lockmode']))['profiles']
        self.setProperty('master', 'true' if is_master() else 'false')
        self.setProperty('current', current)
        child = profile_age_guard.active_policy() is not None
        self.setProperty('child', 'true' if child else 'false')
        self.setProperty('settings_label', 'בחירת סקין' if child else 'סקין וחיבורים')
        items = []
        for profile in self.profiles:
            item = xbmcgui.ListItem(label=profile['label'])
            item.setArt({'thumb': profile.get('thumbnail') or 'DefaultUser.png'})
            item.setProperty('status', 'הפרופיל הפעיל' if profile['label'] == current else 'לחץ למעבר')
            items.append(item)
        self.getControl(100).addItems(items)
        self.getControl(100).selectItem(next((i for i, p in enumerate(self.profiles) if p['label'] == current), 0))
        self.setFocusId(100)

    def onClick(self, control):
        if control == 100:
            self.result = ('load', self.profiles[self.getControl(100).getSelectedPosition()]['label'])
        elif control == 201:
            self.result = ('add', None)
        elif control == 202:
            self.result = ('settings', None)
        elif control == 203:
            self.result = ('native', None)
        elif control == 205:
            self.result = ('parental', None)
        elif control != 204:
            return
        self.close()

    def onAction(self, action):
        if action.getId() in (9, 10, 92):
            self.close()


def show():
    home = xbmcgui.Window(10000)
    # A skin reload/profile transition can abort the previous interpreter
    # before its finally block. A leftover property alone cannot lock the
    # picker forever when no dialog is actually open.
    if (home.getProperty('POVIL.ProfilesBusy') and
            xbmcgui.getCurrentWindowDialogId() not in (0, 9999, 10000)):
        return
    home.setProperty('POVIL.ProfilesBusy', 'true')
    try:
        addon = xbmcaddon.Addon(WIZARD)
        dialog = ProfileCards('Profiles.xml', addon.getAddonInfo('path'), 'Default', '1080i')
        dialog.result = None
        dialog.doModal()
        result = dialog.result
        del dialog
        # Native loading stops this interpreter. Release ownership before
        # posting that message, rather than relying on finally after loading.
        home.clearProperty('POVIL.ProfilesBusy')
        if xbmc.Monitor().waitForAbort(0.2) or not result:
            return
        action, name = result
        if action == 'load':
            load_profile(name)
        elif action == 'add':
            add_profile()
        elif action == 'native':
            _manage_profiles()
        elif action == 'parental':
            from resources.libs import parental_profiles
            parental_profiles.setup()
        elif action == 'settings':
            if profile_age_guard.active_policy() is not None:
                choose_skin()
                return
            choice = xbmcgui.Dialog().select('הפרופיל הזה', ['בחירת סקין', 'חיבור שירותים', 'הגדרות כתוביות'])
            if choice == 0:
                choose_skin()
            elif choice == 1:
                xbmc.executebuiltin('RunPlugin(plugin://plugin.video.pov/?mode=myservices)')
            elif choice == 2:
                xbmcaddon.Addon('service.subtitles.kodipovilai').openSettings()
    except Exception as exc:
        import traceback
        action = locals().get('action', 'open')
        frames = traceback.extract_tb(exc.__traceback__)
        # Log code locations only. Native RPC errors may contain profile names.
        where = ' > '.join('{}:{}'.format(f.name, f.lineno) for f in frames[-6:])
        xbmc.log('[Profiles] operation failed: {} {} {}'.format(type(exc).__name__, action, where), xbmc.LOGERROR)
        message = {'add': 'הוספת הפרופיל נעצרה. בדקו בניהול הפרופילים אם הוא כבר נוצר.',
                   'load': 'המעבר לפרופיל לא הושלם. נסו לעבור דרך מסך הכניסה של קודי.',
                   'native': 'מסך הניהול של קודי לא נפתח. נסו שוב מהמשתמש הראשי.'}.get(
                       action, 'מסך הפרופילים לא נטען. נסו לפתוח את הפרופילים דרך הגדרות קודי.')
        xbmcgui.Dialog().ok('פרופילים', message + '\nאם התקלה חוזרת, אפשר לשלוח לוג דרך הוויזרד.')
    finally:
        home.clearProperty('POVIL.ProfilesBusy')
