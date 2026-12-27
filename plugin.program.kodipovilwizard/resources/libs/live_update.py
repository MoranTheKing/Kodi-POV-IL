# -*- coding: utf-8 -*-
"""Updates that come in while Kodi goes on running (the Kodi 22 app that carries the build inside; on Kodi 21 modular_updater.py).

An update is downloaded, checked and laid out beside the add-ons folder (staged_addon_install.py) with nobody noticing. It
goes to its place when it bothers no one: on the home screen, nothing plays, no window is open and nobody has touched the
remote for a while. live_swap.py then does it in about a second. Whoever closes Kodi before that has it done on the way out,
and the next start opens with the new version. Nobody is ever asked to leave and come back."""
import json
import os
import shutil
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

from resources.libs import staged_addon_install as staged
from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

POV, UMBRELLA = 'plugin.video.pov', 'plugin.video.umbrella'
PINS = {POV: 'pov_host_migration', UMBRELLA: 'umbrella_pin'}      # somebody else's: only the version the build was checked with
SETTLED = 60                # Kodi's first minute belongs to whoever opened it
REST, REST_SKIN = 5, 30     # nobody has pressed anything for so many seconds; a new skin draws the whole screen again
AGAIN = 6 * 3600            # a streamer that is never switched off looks again
STARTED = time.time()


def say(text, level=xbmc.LOGINFO):
    logging.log('[LiveUpdate] ' + text, level=level)


def plan_path():
    return os.path.join(CONFIG.PLUGIN_DATA, 'live_swap.json')


def in_use(ident):
    """The version of the copy Kodi uses, '' when there is none."""
    return povil_place.version(povil_place.addon(ident))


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
        ModularUpdater._download_background_zip(entry['zip'], package, entry)
        staged.install(package, CONFIG.ADDONS, ident, version, sha, defer_swap=True, dress=dress)
    finally:
        if os.path.isfile(package):
            os.remove(package)


def dress(folder, ident):
    """Before it counts as ready: the addresses, the first settings, and the build's hooks in somebody else's add-on."""
    from resources.libs import inside_dress
    with open(os.path.join(folder, 'povil-live.txt'), 'w', encoding='utf-8') as out:    # (the hooks look for it: patch_engine.app_hook)
        out.write('A live update of the Kodi POV IL app.\n')
    inside_dress.addresses(folder, ident, povil_place.settle, False)
    inside_dress.ready_databases(folder, ident)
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


def quiet(skin):
    """Would nobody notice now?"""
    home = xbmcgui.Window(10000)
    return (time.time() - STARTED > SETTLED and
            not any(home.getProperty(p) for p in ('living.hello', 'POVIL.ProfilesBusy', 'POVIL.RequestedSkin')) and
            xbmc.getCondVisibility('Window.IsActive(home) + !System.HasActiveModalDialog + !Player.HasMedia + '
                                   '!Window.IsActive(busydialog) + System.IdleTime(%d)' % (REST_SKIN if skin else REST)))


class Closing(xbmc.Monitor):
    """Says whether Kodi itself is closing: a profile that changes, or a Wizard that is switched off, stops us just the same."""
    closing = False

    def onNotification(self, sender, method, data):
        if method == 'System.OnQuit':
            self.closing = True


def put_in(entries, monitor):
    """The updates that are ready, in their places. Returns whether they are."""
    skin = any(e['id'] == xbmc.getSkinDir() for e in entries)
    while not quiet(skin):
        if monitor.waitForAbort(1):
            if monitor.closing:
                on_the_way_out(entries)
            return False
    if skin:
        xbmcgui.Dialog().notification(CONFIG.ADDONTITLE, 'נכנס עדכון קטן. עוד רגע ממשיכים.', time=4000, sound=False)
        if monitor.waitForAbort(1.5):
            return False
    stage = os.path.join(CONFIG.PLUGIN_DATA, 'live')
    os.makedirs(stage, exist_ok=True)
    for source in (povil_place.addon(CONFIG.ADDON_ID, 'live_swap.py'), staged.__file__,
                   povil_place.addon(CONFIG.ADDON_ID, 'resources', 'libs', 'loaded_skin.py')):
        shutil.copyfile(source, os.path.join(stage, os.path.basename(source)))
    with open(plan_path(), 'w', encoding='utf-8') as out:
        json.dump({'addons': [{'id': e['id'], 'version': str(e['version']), 'sha256': str(e['sha256']).lower()} for e in entries],
                   # MoranSubs has hooks of its own in these two, and puts them in when it starts
                   'restart': ['service.subtitles.kodipovilai'] if any(e['id'] in PINS for e in entries) else []}, out)
    home = xbmcgui.Window(10000)
    home.clearProperty('povil.live.report')
    root = 'special://profile/addon_data/%s/' % CONFIG.ADDON_ID
    xbmc.executebuiltin('RunScript(%slive/live_swap.py,%s)' % (root, xbmcvfs.translatePath(root + 'live_swap.json').replace('\\', '/')))
    for _ in range(120):                # when the Wizard is one of them this copy ends here, and the new one goes on
        report = home.getProperty('povil.live.report')
        if report:
            return not json.loads(report).get('refused')
        if monitor.waitForAbort(.5):
            return False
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


def watch(current=None):
    """The Wizard's thread for it. `current` is called once, when everything on this device is the newest (the news of an
    update are told only to whoever has it)."""
    monitor, pause = Closing(), 15
    try:
        heal()
    except Exception as error:
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
    if monitor.waitForAbort(8):
        return
    while True:
        try:
            state = once(monitor)
        except Exception as error:
            state = None
            say('%s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
        if state and current:
            threading.Thread(target=current, name='POVILNews', daemon=True).start()
            current = None
        # no answer (a network that is not up yet): soon again, then less and less often
        pause = AGAIN if state is not None else min(pause * 4, AGAIN)
        if monitor.waitForAbort(pause):
            return
