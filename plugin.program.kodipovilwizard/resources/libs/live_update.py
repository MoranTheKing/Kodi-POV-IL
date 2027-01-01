# -*- coding: utf-8 -*-
"""Updates that come in while Kodi goes on running (the Kodi 22 app that carries the build inside; on Kodi 21 modular_updater.py).

An update is downloaded, checked and laid out beside the add-ons folder (staged_addon_install.py) with nobody noticing. It
goes to its place when it bothers no one: on the home screen, nothing plays, no window is open and nobody has touched the
remote for a while. live_swap.py then does it in about a second. Whoever closes Kodi before that has it done on the way out,
and the next start opens with the new version. Nobody is ever asked to leave and come back."""
import json
import os
import re
import shutil
import sys
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

from resources.libs import staged_addon_install as staged
from resources.libs.common import closing
from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

POV, UMBRELLA = 'plugin.video.pov', 'plugin.video.umbrella'
PINS = {POV: 'pov_host_migration', UMBRELLA: 'umbrella_pin'}      # somebody else's: only the version the build was checked with
# A phone has Kodi open for a minute or two, and then Android ends it without a word: no quiet moment, and no closing either. Until Wizard 0.5.130 an
# update needed a whole minute first, and half a minute without a touch beside a trailer (the owner's phone, 1 Jan 2027: ready after 17 seconds, never in).
SETTLED = 20                # Kodi's first moments belong to whoever opened it
REST, REST_TRAILER, REST_SKIN = 8, 10, 15       # nobody has pressed anything for so many seconds; a trailer has to end for it; a new skin draws the whole screen again
AGAIN = 6 * 3600            # a streamer that is never switched off looks again
BACK, AWAY = 1800, 600      # and so does whoever comes back to a Kodi that stayed open: at most twice an hour, after ten minutes away
NOW = 'povil_update_now'    # NotifyAll of the "quick update" tile
ARCTIC, ARCTIC_ASKED = 'skin.arctic.fuse.3', 'DefaultConfig.InitDone'
ESTUARY, OURS = 'skin.estuary', '22.'       # Kodi 22 has a newer Estuary of its own: the build's stands before it by this
# The parts of the build that stay a choice: what each is made of, out of the build's list and then out of a repository
PARTS = {'skin.fentastic': (('script.fentastic.helper', 'skin.fentastic'), ()),
         ESTUARY: ((ESTUARY,), ()),
         'script.module.acctmgr': (('script.module.acctvwr', 'script.module.acctmgr'), ('script.module.qrcode',)),
         ARCTIC: (('repository.jurialmunkey',), (ARCTIC,)),
         'plugin.video.otaku': (('repository.otaku',), ('plugin.video.otaku',))}
STARTED = time.monotonic()  # (the clock on the wall may be set back meanwhile: a streamer has none of its own)
PLAYED = []                 # when a film was last seen playing: some seconds after its end Onyx asks how it was, and opens a window for that (living60.py)


def say(text, level=xbmc.LOGINFO):
    logging.log('[LiveUpdate] ' + text, level=level)


def tell(text):
    xbmcgui.Dialog().notification(CONFIG.ADDONTITLE, text, time=4000, sound=False)


def plan_path():
    return os.path.join(CONFIG.PLUGIN_DATA, 'live_swap.json')


def in_use(ident):
    """The version of the build's copy that Kodi uses, '' when there is none."""
    found = povil_place.version(povil_place.addon(ident))
    return found[len(OURS):] if ident == ESTUARY and found.startswith(OURS) else found


def wanted(manifest):
    """What this device has in an older version than the build's list: [entry of the list]."""
    entries = list((manifest.get('addons') or {}).values())
    behind = [e for e in entries if e.get('id') and e.get('version') and e.get('zip') and len(str(e.get('sha256'))) == 64
              and in_use(e['id']) and povil_place.newer(e['version'], in_use(e['id']))]
    if any(e['id'] == CONFIG.ADDON_ID for e in behind):
        return behind           # the new Wizard brings the new hooks: it looks again by itself and takes the pinned ones
    from resources.libs import pov_version_gate
    for ident in PINS:
        entry = pov_version_gate.pinned_entry(manifest, ident)
        if entry and in_use(ident) and pov_version_gate.decide(in_use(ident), entry['version'], False) == 'install':
            behind.append(dict(entry, id=ident))
    return behind


def get(entry):
    """One update, checked and dressed, beside the add-ons folder."""
    ident, version, sha = entry['id'], str(entry['version']), str(entry['sha256']).lower()
    if staged.prepared_matches(CONFIG.ADDONS, ident, version, sha):
        return
    from resources.libs.modular_updater import ModularUpdater
    folder = os.path.join(CONFIG.PLUGIN_DATA, 'ota-packages')
    os.makedirs(folder, exist_ok=True)
    package = os.path.join(folder, ident + '_live.zip')
    try:
        try:
            ModularUpdater._download_background_zip(entry['zip'], package, entry)
        except ValueError:              # the list itself says something impossible: no reader brings that
            raise
        except Exception as error:
            if xbmc.Monitor().abortRequested():
                raise
            say('%s: %s: %s. Once more, through Kodi' % (ident, type(error).__name__, error), xbmc.LOGWARNING)
            through_kodi(entry, package)
        staged.install(package, CONFIG.ADDONS, ident, version, sha, defer_swap=True, dress=dress)
    finally:
        if os.path.isfile(package):
            os.remove(package)


def through_kodi(entry, package):
    """The same file by Kodi's own reader, which tries again by itself. On a line that lost a few bytes in every ten million
    Python's failed on every package, and this one brought each of them whole. (staged_addon_install checks the sum.)"""
    size, count, monitor = int(entry.get('size') or 0), 0, xbmc.Monitor()
    source = xbmcvfs.File(entry['zip'])
    try:
        with open(package, 'wb') as out:
            while not monitor.abortRequested():
                piece = bytes(source.readBytes(64 * 1024))
                count += len(piece)
                if not piece or count > (size or 256 * 1024 * 1024):
                    break
                out.write(piece)
    finally:
        source.close()
    if not count or (size and count != size):
        raise IOError('%d bytes of %d' % (count, size))


def dress(folder, ident):
    """Before it counts as ready: the addresses, the first settings, and the build's hooks in somebody else's add-on."""
    from resources.libs import inside_dress
    with open(os.path.join(folder, 'povil-live.txt'), 'w', encoding='utf-8') as out:    # (the hooks look for it: patch_engine.app_hook)
        out.write('A live update of the Kodi POV IL app.\n')
    inside_dress.addresses(folder, ident, povil_place.settle, False)
    inside_dress.ready_databases(folder, ident)
    if ident == ESTUARY:
        inside_dress.stand_before(folder, OURS)
    if ident == 'skin.fentastic':       # its home screen heals a swap that was cut off, from its first picture on
        from resources.libs import build_profiles
        build_profiles.install_bootstrap(os.path.join(folder, 'xml', 'Home.xml'))
    inside_dress.first_settings(folder, ident, povil_place.addon(CONFIG.ADDON_ID, 'resources', 'bootstrap', 'config.zip'))
    if ident not in PINS:
        return
    from resources.libs import patch_engine, pov_version_gate
    if ident == POV:
        try:
            invoker = pov_version_gate.viewer_invoker()
        except Exception:
            invoker = 'false'
        pov_version_gate.align_invoker(os.path.join(folder, 'addon.xml'), invoker)
    patch_engine.STAGED[ident] = folder
    try:
        engine = patch_engine.PatchEngine()
        stats = engine.run([p for p in engine._normalize_patches(engine._raw_config) if p['addon_id'] == ident])
    finally:
        patch_engine.STAGED.pop(ident, None)
    bad = {k: stats[k] for k in ('anchor_missing', 'failed', 'malformed', 'missing', 'legacy_host_deferred') if stats.get(k)}
    if bad or not stats.get('applied'):
        raise ValueError('the hooks do not fit this %s: %s' % (ident, stats))


def trailer():
    """Is what plays the trailer behind the home (trailers.py)?"""
    address = xbmcgui.Window(10000).getProperty('povil.tr.file')
    try:
        return bool(address) and xbmc.getCondVisibility('Window.IsActive(home)') and xbmc.Player().getPlayingFile() == address
    except RuntimeError:                # (it has just ended)
        return False


def quiet(skin, asked=False):
    """Would nobody notice now? Whoever asked for it only wants nothing of theirs closed. The trailer behind the home is no
    film: where trailers play the home hardly ever rests without one, and no update came in (the owner's phone, 29 Dec 2026)."""
    import live_swap
    home, plays = xbmcgui.Window(10000), xbmc.getCondVisibility('Player.HasMedia')
    if plays and not trailer():
        PLAYED[:] = [time.monotonic()]
    if home.getProperty('POVIL.ProfilesBusy') or xbmc.getCondVisibility(live_swap.dialog() + ' | Window.IsActive(busydialog)') or live_swap.looking(asked):
        return False
    if not asked and (time.monotonic() - STARTED <= SETTLED or PLAYED and time.monotonic() - PLAYED[0] <= SETTLED or home.getProperty('living.hello') or home.getProperty('POVIL.RequestedSkin') or
                      not xbmc.getCondVisibility('Window.IsActive(home) + System.IdleTime(%d)' % (REST_SKIN if skin else REST_TRAILER if plays else REST))):
        return False
    return not plays or trailer()


class Closing(xbmc.Monitor):
    """Says whether Kodi itself is closing: a profile that changes, or a Wizard that is switched off, stops us just the same."""
    closing = asked = False
    told = 0                            # when it was last said on the screen that an update goes in

    def onNotification(self, sender, method, data):
        if method == 'System.OnQuit':
            self.closing = True
        elif method == 'Other.' + NOW:
            self.asked = True

    def rest(self, seconds):
        """Waits, until somebody asks for the updates now, or comes back to a Kodi that was left open (a phone puts it to sleep
        meanwhile: then the clock has jumped). Returns whether Kodi wants us to stop."""
        began = before = time.time()
        end, idle = began + seconds, 0
        while before < end and not self.asked:
            if self.waitForAbort(min(2, max(.1, end - before))):
                return True
            now, was, idle = time.time(), idle, xbmc.getGlobalIdleTime()
            if now < before:            # (the clock was set back)
                began, end = began + now - before, end + now - before
            if now - began > BACK and (now - before > AWAY or idle < AWAY < was):
                break
            before = now
        return self.abortRequested()

    def really(self):
        """After the order to stop: Kodi's word that it is closing is delivered a moment later, and only while we sleep."""
        for _ in range(6):
            if self.closing:
                break
            xbmc.sleep(50)
        return self.closing


def fetching():
    """Does somebody wait for an answer of the network (our own threads: the words of a trailer; but all add-ons share one Python, and they are seen here
    too)? Kodi could not stop that one before the answer has come, and the screen would stand still meanwhile."""
    for frame in sys._current_frames().values():
        while frame:
            if frame.f_code.co_filename.replace('\\', '/').endswith('http/client.py'):
                return True
            frame = frame.f_back
    return False


def the_moment(skin, monitor):
    """Waits until it bothers nobody. False: Kodi wants us to stop."""
    import live_swap
    network = 0                                 # seconds of a quiet home that were given to it: a bad one holds no update back for longer than 20
    while True:
        while True:
            if quiet(skin, monitor.asked):
                if monitor.asked or network >= 20 or not fetching():
                    break
                network += 1
            if monitor.waitForAbort(1):
                return False
        if not skin and not xbmc.getCondVisibility('Player.HasMedia'):
            live_swap.hold_the_clock(monitor)
            return not monitor.abortRequested()
        if not 0 <= time.time() - monitor.told <= 60:
            tell('נכנס עדכון קטן. עוד רגע ממשיכים.')
            monitor.told = time.time()
        if monitor.waitForAbort(1.5):
            return False
        if not quiet(skin, monitor.asked):      # (somebody began something meanwhile)
            continue
        if xbmc.getCondVisibility('Player.HasMedia'):
            live_swap.hold_the_clock(monitor)
            xbmc.executebuiltin('NotifyAll(povil.trailer,stop)')        # the trailers' own way: Kodi stands still when a player is stopped from here
            for _ in range(20):
                if monitor.waitForAbort(.25):
                    return False
                if not xbmc.getCondVisibility('Player.HasMedia'):
                    break
            else:
                live_swap.let_the_clock_go()
                continue
            if not quiet(skin, monitor.asked):
                live_swap.let_the_clock_go()
                continue
        live_swap.hold_the_clock(monitor)
        return not monitor.abortRequested()


def put_in(entries, monitor):
    """The updates that are ready, in their places. Returns whether they are."""
    if not the_moment(any(e['id'] == xbmc.getSkinDir() for e in entries), monitor):
        if monitor.really():
            on_the_way_out(entries)
        return False
    import live_swap
    home = xbmcgui.Window(10000)
    if home.getProperty(live_swap.GOING):
        return False                    # an earlier one that takes its time
    try:
        stage = os.path.join(CONFIG.PLUGIN_DATA, 'live')
        os.makedirs(stage, exist_ok=True)
        for source in (povil_place.addon(CONFIG.ADDON_ID, 'live_swap.py'), staged.__file__,
                       *(povil_place.addon(CONFIG.ADDON_ID, 'resources', 'libs', name) for name in ('loaded_skin.py', 'kodi_command.py'))):
            shutil.copyfile(source, os.path.join(stage, os.path.basename(source)))
        home.clearProperty('povil.live.report')
        home.setProperty(live_swap.GOING, 'asked')
        live_swap.save(plan_path(), {
            'addons': [{'id': e['id'], 'version': str(e['version']), 'sha256': str(e['sha256']).lower(),
                        'stands': (OURS if e['id'] == ESTUARY else '') + str(e['version'])} for e in entries],
            # MoranSubs has hooks of its own in these two, and puts them in when it starts
            'restart': ['service.subtitles.kodipovilai'] if any(e['id'] in PINS for e in entries) else [],
            'asked': bool(monitor.asked)})
    except Exception:                   # (a full disk)
        home.clearProperty(live_swap.GOING)
        live_swap.let_the_clock_go()
        raise
    closing.going = any(e['id'] == CONFIG.ADDON_ID for e in entries)
    root = 'special://profile/addon_data/%s/' % CONFIG.ADDON_ID
    xbmc.executebuiltin('RunScript(%slive/live_swap.py,%s)' % (root, xbmcvfs.translatePath(root + 'live_swap.json').replace('\\', '/')))
    for _ in range(120):                # when the Wizard is one of them this copy ends here, and the new one goes on
        report = home.getProperty('povil.live.report')
        if report:
            report = json.loads(report)
            closing.going = CONFIG.ADDON_ID in (report.get('done') or ())
            if report.get('later'):
                return put_in(entries, monitor)         # a film began at the last moment: the next quiet one
            return not report.get('refused')
        if monitor.waitForAbort(.5):
            return False
    if home.getProperty(live_swap.GOING) == 'asked':        # it never began
        home.clearProperty(live_swap.GOING)
        live_swap.let_the_clock_go()
        closing.going = False
        os.remove(plan_path())
    return False


def on_the_way_out(entries):
    """Kodi is closing: two renames for each, and the next start opens with the new version from its first picture on."""
    done = []
    for entry in entries:
        try:
            staged.activate_prepared(CONFIG.ADDONS, entry['id'], str(entry['version']), str(entry['sha256']).lower())
            done.append(entry['id'])
        except Exception:               # Windows holds the skin that is still on the screen: it waits for its quiet moment
            pass
    say('put in while Kodi closes: %s' % ', '.join(done))


def heal():
    """What a power cut may have left in the middle."""
    import live_swap
    if xbmcgui.Window(10000).getProperty(live_swap.GOING):
        return                          # nothing was cut off: it is going on, and we are its new Wizard
    live_swap.let_the_clock_go()        # (somebody changed the profile in the moment before an update)
    back = live_swap.heal(plan_path())
    if back:
        say('started again after a swap that was cut off: %s' % ', '.join(back), xbmc.LOGWARNING)
    for ident in set(povil_place.bundle().get('addons', {})) | set(os.listdir(CONFIG.ADDONS)):
        try:
            if staged._paths(CONFIG.ADDONS, CONFIG.ADDONS, ident)[2].exists():
                staged.recover(CONFIG.ADDONS, CONFIG.ADDONS, ident)
                say('put back after a swap that was cut off: ' + ident, xbmc.LOGWARNING)
        except (OSError, ValueError, RuntimeError):
            pass


def once(monitor):
    """One look at the build's list. True: everything here is current."""
    from resources.libs.modular_updater import ModularUpdater
    updater = ModularUpdater(background=True)
    manifest = updater._load_manifest()
    if not manifest:
        return None
    ready, failed = [], False
    for entry in wanted(manifest):
        if monitor.abortRequested():
            return False
        try:
            get(entry)
            ready.append(entry)
            say('%s %s is ready (here: %s)' % (entry['id'], entry['version'], in_use(entry['id'])))
        except Exception as error:
            failed = True
            say('%s %s: %s: %s' % (entry['id'], entry['version'], type(error).__name__, error), xbmc.LOGWARNING)
    if ready and not put_in(ready, monitor):
        return False
    if updater._config_pending(manifest):
        from resources.libs import config_apply
        if config_apply.apply_config_pack(manifest, background=True).get('failed_files'):
            failed = True
    return not failed


def now():
    """The "quick update" tile: the Wizard's service looks at once, and puts in what there is without leaving Kodi."""
    tell('בודקים אם יש עדכון…')
    xbmc.executebuiltin('NotifyAll(%s,%s)' % (CONFIG.ADDON_ID, NOW))


def here(ident):
    """Is this part of the build here, and switched on? (Kodi's own Estuary is not the build's.)"""
    if ident == ESTUARY and not povil_place.version(povil_place.addon(ident)).startswith(OURS):
        return False
    return bool(xbmc.getCondVisibility('System.HasAddon(%s)' % ident))


def first_files(ident):
    """An add-on that comes from its maker's repository, before it is here: the build's first settings for it are waiting (our
    own carry them: inside_dress.py). Kodi 21 as well, where the installation laid them out."""
    import zipfile

    def whole(path, data):      # beside it first: a power cut leaves what was there, never half a file
        with open(path + '.povil', 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(path + '.povil', path)

    start = 'addon_data/%s/' % ident
    with zipfile.ZipFile(povil_place.addon(CONFIG.ADDON_ID, 'resources', 'bootstrap', 'config.zip')) as pack:
        for name in pack.namelist():
            path = os.path.join(CONFIG.USERDATA, *name.split('/'))
            if name.startswith(start) and not name.endswith('/') and not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                whole(path, pack.read(name))
    if ident == ARCTIC:         # since 3.8 it opens with six pages of questions in English, and puts its own rows on the home
        path = os.path.join(CONFIG.USERDATA, 'addon_data', ident, 'settings.xml')
        with open(path, 'rb') as source:
            text = source.read()
        # (the build's own file has the name in small letters: to Kodi that is the same)
        told, there = re.subn(b'(<setting id="%s" type="bool">)[^<]*' % re.escape(ARCTIC_ASKED.encode()), b'\\1true', text, flags=re.I)
        if not there:
            told = text.replace(b'</settings>', b'    <setting id="%s" type="bool">true</setting>\n</settings>' % ARCTIC_ASKED.encode())
        if told != text:
            whole(path, told)


class Stopped(Exception):
    """Whoever chose it has changed their mind."""


def coming_down(package, size, step):
    """How much of a package is here already, for the window somebody is looking at. set() on what it returns ends it."""
    end = threading.Event()

    def look():
        while not end.wait(.25):
            try:
                step(min(1, os.path.getsize(package + '.part') / max(size, 1)))
            except OSError:         # (not begun yet, or whole and being laid out)
                pass
    threading.Thread(target=look, name='POVILComingDown', daemon=True).start()
    return end


def hooks_in(idents):
    """Our hooks for add-ons that have just come, before anybody opens them (host_patch_watch.py does not look at an Otaku that comes)."""
    from resources.libs import patch_engine
    engine = patch_engine.PatchEngine()
    engine.run([p for p in engine._normalize_patches(engine._raw_config) if p['addon_id'] in idents])


def bring(part, step=None):
    """A part of the build that stays a choice, at the moment somebody chooses it. Returns whether it is here.
    step(done, of): of a window that tells how far it is; its answer False means that it is not wanted any more."""
    if here(part):
        return True
    from resources.libs import build_skin
    from resources.libs.modular_updater import ModularUpdater
    listed, others = PARTS[part]
    updater, monitor = ModularUpdater(background=True), xbmc.Monitor()
    wanted = [True]

    def on(done, of=len(listed) + bool(others)):
        if step is not None and step(done, of) is False:
            wanted[0] = False
        return wanted[0]
    try:
        entries = (updater._load_manifest() or {}).get('addons') or {}
        for place, ident in enumerate(listed):
            entry = dict(entries[ident], id=ident)
            if not in_use(ident) or povil_place.newer(entry['version'], in_use(ident)) or (ident == ESTUARY and not here(ident)):
                shown = coming_down(os.path.join(CONFIG.PLUGIN_DATA, 'ota-packages', ident + '_live.zip'), int(entry.get('size') or 0),
                                    lambda share, place=place: on(place + .7 * share)) if step else None
                try:
                    get(entry)
                finally:
                    if shown:
                        shown.set()
                if not on(place + .9):
                    raise Stopped()
                staged.activate_prepared(CONFIG.ADDONS, ident, str(entry['version']), str(entry['sha256']).lower())
        xbmc.executebuiltin('UpdateLocalAddons')
        others = [ident for ident in others if not xbmc.getCondVisibility('System.HasAddon(%s)' % ident)]
        if others:
            for ident in others:
                try:
                    first_files(ident)
                except Exception as error:      # (it comes all the same, with its maker's first settings)
                    say('first settings of %s: %s: %s' % (ident, type(error).__name__, error), xbmc.LOGWARNING)
            came = updater.post_install_provisioning(per_addon_timeout=240, ids=others, step=on if step else None)
            hooks_in(others)
            if not wanted[0]:
                raise Stopped()
            if step and not came:       # (it has tried everything and waited for Kodi: somebody is waiting for a word now)
                return False
        for _ in range(60):             # Kodi looks at its add-ons folder in its own time
            if all([build_skin.enable_skin(ident) for ident in listed]) and here(part):
                say('%s is here, chosen by the viewer' % part)
                return True
            if not on(len(listed) + bool(others)):
                raise Stopped()
            if monitor.waitForAbort(.5):
                break
    except Stopped:
        say('%s: not wanted any more' % part)
        return False
    except Exception as error:
        say('%s: %s: %s' % (part, type(error).__name__, error), xbmc.LOGERROR)
        from resources.libs import headless_installer
        headless_installer.HeadlessInstaller.full = headless_installer.no_room(error)       # (whoever tells them asks there)
    return here(part)


def estuary_of_the_build(monitor):
    """Kodi's own Estuary on the screen: an empty home, and nothing but "exit" in its power menu. Until Wizard 0.5.127 whoever had the
    build's on an Android device and moved to the app got that one (moving_talk._carried() took Kodi's for it; a viewer, 1 Jan 2027).
    The build's comes by itself and takes its place. Returns False when it could not."""
    if xbmc.getSkinDir() != ESTUARY or here(ESTUARY):
        return True
    if not bring(ESTUARY):
        return False
    # No waiting for the start here (SETTLED): whoever has just opened it stands before an empty home. Only not under a hand that presses, and not
    # over a window or a film. (Who never rests has it from the next start's first picture on.)
    home = xbmcgui.Window(10000)
    while home.getProperty('POVIL.RequestedSkin') or not (xbmc.getCondVisibility('Window.IsActive(home) + System.IdleTime(2)') and quiet(False, True)):
        if monitor.waitForAbort(1):
            return False
    if xbmc.getSkinDir() != ESTUARY:    # (somebody has chosen another one meanwhile)
        return True
    from resources.libs import build_skin
    tell('הסקין של הבילד הגיע. עוד רגע הוא נפתח.')
    return bool(build_skin.refresh_home())


def watch(current=None):
    """The Wizard's thread for it. `current` is called once, when everything on this device is the newest (the news of an
    update are told only to whoever has it)."""
    monitor = Closing()
    closing.patient()
    try:
        _watch(monitor, current)
    finally:
        if monitor.abortRequested():
            closing.make_sure()


def _watch(monitor, current):
    pause = 15
    try:
        heal()
    except Exception as error:
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
    if monitor.waitForAbort(8):
        return
    while True:
        asked = monitor.asked
        try:
            whole = estuary_of_the_build(monitor)
            state = once(monitor) and whole
        except Exception as error:
            state = None
            say('%s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
        if asked and not monitor.abortRequested():
            tell('הכול מעודכן!' if state else 'אין כרגע חיבור לשרת העדכונים. ננסה שוב עוד מעט.' if state is None else
                 'חלק מהעדכון עוד לא נכנס. ננסה שוב עוד מעט.')
            monitor.asked = False
        if state and current:
            threading.Thread(target=current, name='POVILNews', daemon=True).start()
            current = None
        if state and not monitor.abortRequested():      # everything in the build is the newest: and the app itself?
            try:
                from resources.libs import app_update
                app_update.offer(monitor, asked, lambda now: quiet(False, now))
            except Exception as error:
                say('the app: %s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
        # no answer (a network that is not up yet: a phone that has just been woken up), or not all of it came: soon again, then
        # less and less often
        pause = 15 if state else min(pause * 4, AGAIN)
        if monitor.rest(AGAIN if state else pause):
            return
