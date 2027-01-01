################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#                                                                              #
#  This Program is free software; you can redistribute it and/or modify        #
#  it under the terms of the GNU General Public License as published by        #
#  the Free Software Foundation; either version 2, or (at your option)         #
#  any later version.                                                          #
#                                                                              #
#  This Program is distributed in the hope that it will be useful,             #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of              #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the                #
#  GNU General Public License for more details.                                #
#                                                                              #
#  You should have received a copy of the GNU General Public License           #
#  along with XBMC; see the file COPYING.  If not, write to                    #
#  the Free Software Foundation, 675 Mass Ave, Cambridge, MA 02139, USA.       #
#  http://www.gnu.org/copyleft/gpl.html                                        #
################################################################################

import xbmc
import xbmcgui


# The home stands and nobody has said yet whether the build's own chart is there (Onyx remembers it, TopOwn_movie, but not in a profile that was left in its
# first seconds): then the first row waits for this add-on, and this add-on must not wait for the row (28 Dec 2026: forty seconds without a film).
NO_CHART = ' + '.join(['Window.IsVisible(home)'] + ['!String.IsEqual(Window(home).Property(povil.community.%s),1)' % name for name in ('movie', 'fallback.movie')])


def _the_row_goes_first():
    """The Kodi 22 app: the home's first row before all that follows here (home_first.py). Not in a start that has something to do before anybody looks:
    the first one of a new app, a child's profile, updates that were cut, a "who is watching" screen. False: Kodi is closing."""
    import xbmcvfs
    from resources.libs.patches import home_first
    home_first.early()
    here, wizard = 'special://profile/', 'special://profile/addon_data/plugin.program.kodipovilwizard/'

    def text(path):
        with open(xbmcvfs.translatePath(path), encoding='utf-8') as source:
            return source.read()
    try:
        ready = '"%s"' % text(here + 'kodipovil.inside') in text('special://xbmc/system/povil-inside.json')
    except (OSError, ValueError):
        return True
    if not ready or any(xbmcvfs.exists(path) for path in (here + 'povil.child-profile', wizard + 'live_swap.json')) or xbmc.getCondVisibility('Window.IsActive(loginscreen)'):
        return True
    if home_first.wait(1, True, NO_CHART):
        return True
    from resources.libs.common import closing
    closing.make_sure()
    return False


# Windows: the app opened on the folder of an ordinary Kodi. It opens anew on its own, before anything here is touched.
from resources.libs import own_folder, whole_settings
if own_folder.go_home():
    raise SystemExit
whole_settings.own()
if not _the_row_goes_first():
    raise SystemExit


def _somebody_waits():
    """Android: the new app has just opened this build and waits for its answer (moving_talk.py). A word at once, for the question itself comes
    after all that is loaded below, and on a small device that takes a good while."""
    import os
    import re
    import time
    import xbmcvfs
    if not xbmc.getCondVisibility('System.Platform.Android') or any(
            xbmcvfs.exists(path) for path in ('special://xbmc/system/povil-inside.json', 'special://profile/povil.child-profile')):
        return
    music = os.path.join(xbmcvfs.translatePath('special://home/').split('/Android/data/')[0], 'Music')
    notes = [name for name in os.listdir(music) if re.match(r'kodi-povil-[0-9a-f]{16}-ask\.mp3$', name)]
    if not [name for name in notes if abs(time.time() - os.path.getmtime(os.path.join(music, name))) < 600]:
        return
    xbmcgui.Dialog().notification('Kodi POV IL', 'עוד רגע תופיע כאן שאלה מהאפליקציה החדשה', xbmcgui.NOTIFICATION_INFO, 12000, False)


try:
    _somebody_waits()
except Exception:       # (no such folder, or no right to look into it)
    pass
from resources.libs.common import safe_labels       # before anything is read: Kodi 21 can fall over a new question
from resources.libs.common import known_labels
known_labels.name_all()                             # and what the other add-ons ask, before they do

import time
from datetime import datetime
from datetime import timedelta

import os
import sys

try:  # Python 3
    from urllib.parse import quote_plus
except ImportError:  # Python 2
    from urllib import quote_plus

from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place
from resources.libs import clear
from resources.libs import check
from resources.libs import db
from resources.libs.gui import window
from resources.libs.common import logging
from resources.libs.common import tools
from resources.libs import skin
from resources.libs import update

# Made before anything else runs: Kodi tells only the monitors it knows that it is closing. One that is made a moment too
# late never hears of it, and whoever waits with it holds Kodi open (27 Dec 2026: 15 seconds, closed in the first start).
_MONITOR = xbmc.Monitor()


def _stop_if_closing():
    """Kodi is closing: the rest of the start is for the next one."""
    if _MONITOR.abortRequested():
        logging.log('[Startup] Kodi is closing: the rest is left for the next start', level=xbmc.LOGINFO)
        from resources.libs.common import closing
        closing.make_sure()
        sys.exit()



# What this Wizard can do for the Onyx skin's settings tiles (Onyx 1.0.26, tools/skin_onyx/gen_home.py WIZARD_MODES):
# a tile asks the Wizard only for what it says here, else the skin's own dialog answers. The skin may be newer
# than the Wizard for a while -- a viewer's CoreELEC box, Nov 2026: the tile "שורות משלי" came with the skin's
# update and did nothing, the Wizard there not knowing it yet. (custom_chips: the rows' dialog has the viewer's own
# chips and a library row's order too -- 0.5.28 / Onyx 1.0.27; an older Wizard is not asked for it; menu_editor: the
# menu editor, 0.5.29 / Onyx 1.0.28; phone_remote: the phone as the keyboard and the remote, 0.5.63 / Onyx 1.0.53 --
# the keyboard's "מהטלפון" button)
try:
    xbmcgui.Window(10000).setProperty('povil.wizard.modes', 'custom_rows home_rows custom_chips menu_editor phone_remote')
except Exception:
    pass


# A new update note announces what the manifest now ships, so it is shown
# only once this device runs it: after the modular update check, and only when
# every module and the config are at the manifest version (no package still
# installing, no MoranSubs swap waiting for the next restart). Until then the
# note waits for a later start; after NOTE_MAX_WAIT_BOOTS starts it shows
# anyway, so a device that cannot finish still learns about the update.
NOTE_MAX_WAIT_BOOTS = 3
NOTE_WAIT_FILE = 'kodipovil.note_wait.json'


def _note_waited(note_id):
    """Count this start against note_id; return how many starts it waited."""
    import json
    path = os.path.join(CONFIG.USERDATA, NOTE_WAIT_FILE)
    try:
        with open(path, 'r', encoding='utf-8') as source:
            state = json.load(source)
    except Exception:
        state = {}
    if not isinstance(state, dict):
        state = {}
    try:
        previous = int(state.get('count', 0))
    except (TypeError, ValueError):
        previous = 0
    count = previous + 1 if state.get('id') == note_id else 1
    try:
        with open(path, 'w', encoding='utf-8') as target:
            json.dump({'id': note_id, 'count': count}, target)
    except Exception:
        # Cannot count starts here: never let the note wait forever.
        return NOTE_MAX_WAIT_BOOTS
    return count


def _after_note(number, later=False):
    from resources.libs import moving_talk
    if later:       # (it waits for its moment, and the steps below do not)
        return _start_watch('POVILNewApp', lambda: moving_talk.after_note(number, True))
    moving_talk.after_note(number)


def show_notification(build_current=True):
    note_id, msg = window.split_notify(CONFIG.NOTIFICATION)
    if note_id:
        try:
            remote_id = int(note_id)
            current_id = int(CONFIG.NOTEID or 0)
        except (TypeError, ValueError):
            logging.log('[Notifications] Invalid note ID: {0}'.format(note_id),
                        level=xbmc.LOGINFO)
            return
        if remote_id == current_id:
            if CONFIG.NOTEDISMISS == 'false':
                window.show_notification(msg)
                _after_note(remote_id)
            else:
                logging.log('[Notifications] No new notifications.', level=xbmc.LOGINFO)
                _after_note(remote_id, True)
        elif remote_id > current_id:
            if not build_current:
                waited = _note_waited(note_id)
                if waited < NOTE_MAX_WAIT_BOOTS:
                    logging.log('[Notifications] Note {0} waits until this device '
                                'runs the update (start {1} of {2})'
                                .format(note_id, waited, NOTE_MAX_WAIT_BOOTS),
                                level=xbmc.LOGINFO)
                    return
            logging.log('[Notifications] Showing notification {0}'
                        .format(note_id))
            CONFIG.set_setting('noteid', note_id)
            CONFIG.set_setting('notedismiss', 'false')
            window.show_notification(msg)
            _after_note(remote_id)
    else:
        logging.log('[Notifications] Notifications file at {0} not formatted correctly.'
                    .format(CONFIG.NOTIFICATION),
                    level=xbmc.LOGINFO)


# Polite Hebrew wait message shown for the whole provisioning run.
PROVISION_WAIT_MSG_HE = 'אנא המתינו עד להשלמת ההתקנה וטעינת מסך הבית.'


def _make_provisioning_banner():
    """Create a persistent, NON-MODAL top banner for the entire fresh-install /
    provisioning run.

    A ``DialogProgressBG`` renders in Kodi's top-right corner and -- unlike a
    modal dialog or a transient notification -- STAYS VISIBLE behind every
    subsequent install dialog / first-run popup until we explicitly close it (or
    Kodi shuts down at the end of setup). It never grabs focus or input, so there
    is NO global watchdog and nothing to fight. Returns the dialog object, which
    the caller MUST keep a reference to (letting it be garbage-collected would
    close it), or ``None`` if it could not be created.
    """
    try:
        banner = xbmcgui.DialogProgressBG()
        banner.create(CONFIG.ADDONTITLE, PROVISION_WAIT_MSG_HE)
        # Indeterminate-ish: keep it near 0 so it never auto-completes/closes.
        banner.update(1, CONFIG.ADDONTITLE, PROVISION_WAIT_MSG_HE)
        return banner
    except Exception:
        return None


def _close_provisioning_banner(banner):
    try:
        if banner is not None:
            banner.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# First-boot stabilizer (race shield)
# ---------------------------------------------------------------------------
# THE RACE: the very first boot after a fresh install / modular update is chaos.
# FENtastic spins up instantly and fires a burst of PARALLEL widget directory
# queries at plugin.video.pov (popular movies, trending TV, ...) at the exact
# moment POV's own background service (Main/Sync Monitor) is registering and
# creating/migrating its databases for the first time. POV is not yet
# responsive, so the queries fail with "Unable to find plugin plugin.video.pov"
# / XFILE::CDirectory::GetDirectory, and Kodi's skin-variable evaluation engine
# can hard-DEADLOCK against the Python interpreter that is mid-addon-init -> a
# freeze/crash. The SECOND boot is always clean because POV finished initialising
# before the skin asked it anything.
#
# THE SHIELD: reproduce that "clean second boot" ON the first boot. A one-shot
# marker (armed at the end of a successful install, same pattern as
# .provisioned) tells the next boot to: hold briefly with a USER-VISIBLE
# countdown banner while POV warms up, then UpdateLocalAddons + ReloadSkin so the
# home widgets re-evaluate against a now-ready POV. It is fully guarded and the
# marker is ALWAYS cleared (finally), so a failure can never trap Kodi in a
# stabilize loop or a black screen. It is non-intrusive: no skin patching, no
# global watchdog, no modal that can steal input.
FIRST_BOOT_MARKER = 'kodipovil.first_boot_stabilize'
FIRST_BOOT_WARMUP_DEFAULT = 25  # seconds (bounded; overridable via setting)


def _first_boot_marker_path():
    return os.path.join(CONFIG.USERDATA, FIRST_BOOT_MARKER)


def arm_first_boot_stabilize():
    """Drop the one-shot marker so the NEXT boot runs the stabilizer. Called at
    the end of a successful install."""
    try:
        with open(_first_boot_marker_path(), 'w') as fh:
            fh.write('1')
        logging.log('[FirstBoot] armed stabilizer marker', level=xbmc.LOGINFO)
    except Exception as e:
        logging.log('[FirstBoot] could not arm marker: {0}'.format(e), level=xbmc.LOGWARNING)


def _first_boot_warmup_seconds():
    """Warm-up budget, overridable by the optional wizard setting
    'first_boot_warmup_seconds' (clamped to a sane 5..120s). Falls back to the
    default when unset/invalid -- so it works whether or not the setting is
    declared."""
    try:
        raw = CONFIG.get_setting('first_boot_warmup_seconds')
        v = int(raw) if raw not in (None, '', False) else 0
        if 5 <= v <= 120:
            return v
    except Exception:
        pass
    return FIRST_BOOT_WARMUP_DEFAULT


def first_boot_stabilize_if_needed():
    """If the one-shot marker is present, warm POV up (bounded, with a live
    countdown banner) then UpdateLocalAddons + ReloadSkin so FENtastic's home
    widgets load against a ready POV instead of a half-initialised one.

    Returns True if the stabilizer ran. NEVER raises. Pending work survives
    until the required add-ons are ready."""
    try:
        if not os.path.exists(_first_boot_marker_path()):
            return False
    except Exception:
        return False

    banner = None
    completed = False
    try:
        total = _first_boot_warmup_seconds()
        header = CONFIG.ADDONTITLE
        pov_id = 'plugin.video.pov'
        # POV gets AT LEAST this long even if HasAddon flips true early -- the
        # addon being "present" is not the same as its DB setup being finished.
        min_warm = max(5, int(total * 0.4))

        try:
            banner = xbmcgui.DialogProgressBG()
            banner.create(header, 'מסיים אתחול ראשוני של הבילד, נא להמתין...')
        except Exception:
            banner = None

        monitor = xbmc.Monitor()
        logging.log('[FirstBoot] stabilizing: warming POV for up to {0}s'.format(total),
                    level=xbmc.LOGINFO)
        pov_present = False
        for elapsed in range(total):
            if monitor.abortRequested():
                break
            remaining = total - elapsed
            pct = int((elapsed + 1) / float(total) * 100)
            if banner is not None:
                try:
                    banner.update(
                        pct, header,
                        'מסיים אתחול ראשוני של הבילד... עוד {0} שניות'.format(remaining))
                except Exception:
                    pass
            try:
                pov_present = bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(pov_id)))
            except Exception:
                pov_present = False
            # Early finish once POV is present AND it has had its minimum warm-up,
            # plus one extra beat for in-flight DB writes to settle.
            if pov_present and elapsed >= min_warm:
                if monitor.waitForAbort(2):
                    break
                break
            if monitor.waitForAbort(1):
                break

        if monitor.abortRequested() or not pov_present:
            logging.log('[FirstBoot] core not ready; retaining retry marker', level=xbmc.LOGWARNING)
            return False

        # POV is warm -> force a clean skin reload so home widgets re-query a
        # responsive POV. Guarded individually so one failing builtin can't abort
        # the rest.
        try:
            xbmc.executebuiltin('UpdateLocalAddons')
        except Exception:
            pass
        if not monitor.waitForAbort(1):
            try:
                xbmc.executebuiltin('ReloadSkin()')
            except Exception:
                pass
            # Let the skin finish redrawing before any first-launch modal below.
            monitor.waitForAbort(3)
        if monitor.abortRequested():
            return False
        completed = True
        logging.log('[FirstBoot] stabilizer completed', level=xbmc.LOGINFO)
        return True
    except Exception as e:
        logging.log('[FirstBoot] stabilizer error: {0}'.format(e), level=xbmc.LOGERROR)
        return False
    finally:
        # Clear only after success; incomplete provisioning retries next startup.
        try:
            mp = _first_boot_marker_path()
            if completed and os.path.exists(mp):
                os.remove(mp)
        except Exception:
            pass
        if banner is not None:
            try:
                banner.close()
            except Exception:
                pass


def _is_existing_pre_modular_build():
    """Recognize a legacy installation without relying on new-only markers."""
    # A failed fresh install may already have copied POV. A persistent
    # in-progress marker distinguishes that case from a genuine old build.
    if os.path.isfile(os.path.join(CONFIG.USERDATA,
                                   'kodipovil.modular_install_started')):
        return False
    # The old quickfix bridge writes this marker even for APK users whose
    # Wizard never recorded buildname/installed. A half-completed modular
    # fresh install has no bridge marker and must still resume provisioning.
    bridge_marker = os.path.isfile(os.path.join(
        CONFIG.USERDATA, 'kodipovil.legacy_migration'))
    recorded_legacy = (CONFIG.get_setting('buildname') and
                       CONFIG.get_setting('installed') == 'true')
    return bool(
        (recorded_legacy or bridge_marker)
        and os.path.isfile(povil_place.addon(
            'service.subtitles.kodipovilai', 'addon.xml'))
        and os.path.isfile(povil_place.addon(
            'plugin.video.pov', 'addon.xml'))
    )


def fresh_build_auto_install_if_needed():
    """Hydrate (or RESUME) the modular build install.

    Gated on the persistent .provisioned marker rather than buildname/installed,
    so a setup the user force-closed mid-provisioning (addons half-installed,
    config.zip never applied) is RESUMED on the next launch instead of being left
    permanently broken. run_fresh_install() is idempotent -- present addons are
    skipped, the config pack self-applies once -- and it writes the marker only
    after the WHOLE sequence completes.
    """
    # The updater writes .provisioned before startup finishes the build flags,
    # media assets and first-boot setup. If Kodi dies in that interval, finish
    # this tail on the next boot instead of treating the install as complete.
    provision_marker = os.path.join(CONFIG.USERDATA, 'kodipovil.provisioned')
    in_progress_marker = os.path.join(CONFIG.USERDATA,
                                      'kodipovil.modular_install_started')
    resume_finalization = (os.path.isfile(provision_marker) and
                           os.path.isfile(in_progress_marker))
    if resume_finalization and not os.path.isfile(os.path.join(
            CONFIG.USERDATA, 'kodipovil.fresh_gui_defaults.xml')):
        resume_finalization = False
    if os.path.isfile(provision_marker) and not os.path.isfile(in_progress_marker):
        return False

    # 2. Migration from the public, pre-modular build: those devices have
    #    buildname/installed and POV on disk, but CANNOT have the new
    #    config_applied_version or .provisioned markers. Requiring either new
    #    marker here misclassifies an existing user's profile as a fresh
    #    install and can replace their configuration. Missing optional content
    #    addons are healed later by OTA; they do not justify a reinstall.
    if not resume_finalization and _is_existing_pre_modular_build():
        logging.log(
            "[Fresh Build Auto Install] Existing pre-modular build detected; "
            "stamping .provisioned marker without reinstalling userdata.",
            level=xbmc.LOGINFO)
        try:
            with open(provision_marker, 'w', encoding='utf-8') as fh:
                fh.write(str(CONFIG.get_setting('buildversion') or
                             CONFIG.BUILDVERSION_DEFAULT))
            bridge_marker = os.path.join(CONFIG.USERDATA,
                                         'kodipovil.legacy_migration')
            if os.path.isfile(bridge_marker):
                os.remove(bridge_marker)
        except Exception as exc:
            logging.log('[Fresh Build Auto Install] could not write migration '
                        'marker: {0}'.format(exc), level=xbmc.LOGERROR)
        return False

    # 3. Marker absent AND setup incomplete -> (re)run the modular fresh install
    #    to FINISH the job. Covers a brand-new device AND a force-closed setup
    #    (pov may already be on disk, but config and/or other addons never
    #    landed -- exactly the case that used to break the build permanently).
    build_name = CONFIG.BUILDNAME_DEFAULT
    build_version = CONFIG.BUILDVERSION_DEFAULT
    from resources.libs.modular_updater import ModularUpdater

    if not resume_finalization:
        try:
            with open(in_progress_marker, 'w', encoding='utf-8') as fh:
                fh.write('1\n')
        except OSError as exc:
            logging.log('[Fresh Build Auto Install] cannot persist resume marker: '
                        '{0}'.format(exc), level=xbmc.LOGERROR)
            return False

    # Persistent "please wait" banner for the whole provisioning. Stays at the top
    # of Kodi, surviving every install dialog/popup, until setup ends (Kodi
    # closes) or we bail to resume next launch.
    wait_banner = _make_provisioning_banner()
    try:
        tools.ensure_folders(CONFIG.PACKAGES)
        logging.log(
            "[Fresh Build Auto Install] Modular fresh install / resume of {0} v{1}".format(
                build_name, build_version), level=xbmc.LOGINFO)

        if resume_finalization:
            logging.log('[Fresh Build Auto Install] resuming post-provision '
                        'finalization.', level=xbmc.LOGINFO)
        else:
            # A transient repository/download failure can recover while the
            # installer remains open; don't require several manual restarts.
            from resources.libs import fresh_install
            ready, issues = fresh_install.provision()
            if not ready:
                _close_provisioning_banner(wait_banner)
                xbmcgui.Dialog().ok(CONFIG.ADDONTITLE, fresh_install.failure_message(issues))
                return False

        # Sanity gate: the build engine must be on disk AND run_fresh_install
        # must have written the .provisioned marker (i.e. it ran to completion
        # and was NOT force-closed mid-provisioning). If either is missing, leave
        # the flags untouched so the next launch resumes.
        if not os.path.exists(povil_place.addon('service.subtitles.kodipovilai')):
            logging.log(
                "[Fresh Build Auto Install] build engine missing after install; "
                "will resume next launch.", level=xbmc.LOGERROR)
            _close_provisioning_banner(wait_banner)
            return False
        if not ModularUpdater.is_provisioned():
            logging.log(
                "[Fresh Build Auto Install] provisioning did not complete (marker "
                "absent); will resume next launch.", level=xbmc.LOGWARNING)
            _close_provisioning_banner(wait_banner)
            return False

        from resources.libs import fresh_install
        completed = fresh_install.finalize()
        _close_provisioning_banner(wait_banner)
        return completed
    except Exception as err:
        logging.log(
            "[Fresh Build Auto Install] Failed: {0}".format(err),
            level=xbmc.LOGERROR,
        )
        _close_provisioning_banner(wait_banner)
        return False


def installed_build_check():
    dialog = xbmcgui.Dialog()

    if not CONFIG.EXTRACT == '100' and CONFIG.EXTERROR > 0:
        logging.log("[Build Installed Check] Build was extracted {0}/100 with [ERRORS: {1}]".format(CONFIG.EXTRACT,
                                                                                                    CONFIG.EXTERROR),
                    level=xbmc.LOGINFO)
        yes = dialog.yesno(CONFIG.ADDONTITLE,
                           '[COLOR {0}]{2}[/COLOR] [COLOR {1}]was not installed correctly![/COLOR]'.format(CONFIG.COLOR1,
                                                                                                   CONFIG.COLOR2,
                                                                                                   CONFIG.BUILDNAME)
                           +'\n'+('Installed: [COLOR {0}]{1}[/COLOR] / '
                            'Error Count: [COLOR {2}]{3}[/COLOR]').format(CONFIG.COLOR1, CONFIG.EXTRACT, CONFIG.COLOR1,
                                                                          CONFIG.EXTERROR)
                           +'\n'+'Would you like to try again?[/COLOR]', nolabel='[B]No Thanks![/B]',
                           yeslabel='[B]Retry Install[/B]')
        CONFIG.clear_setting('build')
        if yes:
            xbmc.executebuiltin("PlayMedia(plugin://{0}/?mode=install&name={1}&url=fresh)".format(CONFIG.ADDON_ID,
                                                                                                  quote_plus(CONFIG.BUILDNAME)))
            logging.log("[Build Installed Check] Fresh Install Re-activated", level=xbmc.LOGINFO)
        else:
            logging.log("[Build Installed Check] Reinstall Ignored")
    elif CONFIG.SKIN in ['skin.confluence', 'skin.estuary', 'skin.estouchy']:
        logging.log("[Build Installed Check] Incorrect skin: {0}".format(CONFIG.SKIN), level=xbmc.LOGINFO)
        defaults = CONFIG.get_setting('defaultskin')
        if not defaults == '':
            if os.path.exists(povil_place.addon(defaults)):
                if skin.skin_to_default(defaults):
                    skin.look_and_feel_data('restore')
        if not CONFIG.SKIN == defaults and not CONFIG.BUILDNAME == "":
            # KODI-POV-IL - the build skin was reset to a stock Kodi skin. The
            # legacy monolithic "GuiFix" zip recovery is gone; instead force the
            # modular updater to RE-APPLY the build-config pack on the next OTA
            # pass (it re-seeds the build skin + look) by clearing the
            # applied-config marker. Silent and non-destructive.
            logging.log("[Build Installed Check] Build skin reset to {0}; clearing "
                        "config marker so ModularUpdater re-applies the build config."
                        .format(CONFIG.SKIN), level=xbmc.LOGWARNING)
            CONFIG.set_setting('config_applied_version', '')
    else:
        logging.log('[Build Installed Check] Install seems to be completed correctly', level=xbmc.LOGINFO)
        
    if CONFIG.get_setting('installed') == 'true':
        CONFIG.clear_setting('install')


def stop_if_duplicate():
    NOW = time.time()
    temp = CONFIG.get_setting('time_started')
    
    if temp:
        if temp > NOW - (60 * 2):
            logging.log('Killing Start Up Script')
            sys.exit()
            
    logging.log("{0}".format(NOW))
    CONFIG.set_setting('time_started', NOW)
    xbmc.sleep(1000)
    
    if not CONFIG.get_setting('time_started') == NOW:
        logging.log('Killing Start Up Script')
        sys.exit()
    else:
        logging.log('Continuing Start Up Script')


def check_for_video():
    while xbmc.Player().isPlayingVideo():
        xbmc.sleep(1000)


ROWS_PROPERTY = 'povil.rows.last'


def wait_for_home_rows(monitor, settle=1.5, first=5.0, cap=15.0):
    """Hold start-up work while the home rows load: every row is a Python
    interpreter of its own, and the build's services starting beside them
    stretched the last home row by ~0.8 s on a PC (QA) -- more on a
    phone. POV's saved lists stamp ROWS_PROPERTY when they serve a row; go
    on once none arrived for `settle` seconds (or none at all within `first`
    seconds of Home), and never wait more than `cap` seconds."""
    import time
    start = time.time()
    home_at = None
    try:
        import xbmc, xbmcgui
        win = xbmcgui.Window(10000)
    except Exception:
        return
    while time.time() - start < cap:
        now = time.time()
        if home_at is None and xbmc.getCondVisibility('Window.IsVisible(home)'):
            home_at = now
        if home_at is not None:
            try:
                last = float(win.getProperty(ROWS_PROPERTY) or 0)
            except ValueError:
                last = 0.0
            if last >= home_at - 1.0:
                if now - last >= settle:
                    break
            elif now - home_at >= first:
                break
        if monitor.waitForAbort(0.25):
            return
    # An episode picked meanwhile is looking for sources: it gets the CPU first.
    end = time.time() + 30.0
    while time.time() < end and _play_starting(win):
        if monitor.waitForAbort(0.25):
            return


def _play_starting(win):
    import time
    try:
        started = float(win.getProperty('povil.play.started') or 0)
    except ValueError:
        return False
    return 0 <= time.time() - started < 60.0


def wait_for_gui_ready(timeout=90):
    """This script is an xbmc.service with start="startup", so it runs
    before Kodi's GUI/Home window exists. Showing a modal dialog
    (doModal) that early deadlocks Kodi: it loads for a few seconds and
    then hangs, and only a force-stop recovers -- after which the
    one-shot dismiss flags are already set, so the next launch is fine.
    That exactly matches the "hang once after every install/quick
    update" symptom. Wait for the Home window to be live before any
    first-launch dialog. Bounded by a timeout so we never wait forever
    (e.g. headless/odd boots); returns True only if Home actually came
    up."""
    logging.log('[GUI Ready] entering Home wait', level=xbmc.LOGINFO)
    try:
        monitor = _MONITOR
        waited = 0
        login_checked = False
        while waited < timeout:
            home_visible = xbmc.getCondVisibility('Window.IsVisible(home)')
            if home_visible:
                # Home is already visible. A timed Kodi sleep here can be
                # starved for tens of seconds while AF3 renders widgets;
                # advancing lets the background update run immediately.
                logging.log('[GUI Ready] Home visible after {0}s'.format(waited),
                            level=xbmc.LOGINFO)
                rows_wait = time.time()
                wait_for_home_rows(monitor)
                if monitor.abortRequested():
                    return False
                logging.log('[GUI Ready] home rows settled after {0:.1f}s'.format(
                    time.time() - rows_wait), level=xbmc.LOGINFO)
                return True
            if not login_checked and xbmc.getCondVisibility('Window.IsActive(loginscreen)'):
                login_checked = True
                from resources.libs import build_profiles
                build_profiles.resume_single_login()
            if monitor.waitForAbort(1):
                return False
            waited += 1
        logging.log(
            '[GUI Ready] Home window not visible after {0}s; '
            'continuing without the wait.'.format(timeout),
            level=xbmc.LOGWARNING)
        return False
    except Exception as gui_err:
        logging.log('[GUI Ready] wait failed: {0}'.format(gui_err),
                    level=xbmc.LOGERROR)
        return False


def _start_watch(name, target):
    """Run a long-lived watch loop as a thread of this service. Kodi tells
    services that it is closing; a script started with RunScript never hears
    it in time and was killed after 5 s each -- 10 s added to every exit
    (QA, Oct 2026). Not a daemon: it keeps this service alive after the
    startup steps below finish or exit early."""
    import threading
    if _MONITOR.abortRequested():
        return
    try:
        worker = threading.Thread(target=target, name=name)
        worker.start()
    except Exception as watch_error:
        logging.log('[{0}] start failed: {1}'.format(name, watch_error), level=xbmc.LOGWARNING)


# The shortcut receipt's Wizard copy (profile_store.RECEIPTS), made as early
# as the Wizard runs. POV's service can start first (QA Kodi: 2.4 s earlier),
# so on the first start after 0.4.82 POV's clean-up may still win once; from
# then on this copy covers the starts where a POV update dropped the patch.
try:
    from resources.libs import profile_store as _profile_store
    _profile_store.shortcuts_seeded(CONFIG.PROFILE)
except Exception as _receipt_error:
    logging.log('[Profiles] shortcut receipt mirror deferred: ' + type(_receipt_error).__name__,
                level=xbmc.LOGWARNING)


def _profile_guard():
    import profile_service
    profile_service.run()


# Don't run the script while video is playing :)
_start_watch('POVILProfileGuard', _profile_guard)


# Expose the local weekly charts before waiting for home rows or doing OTA
# checks. Any network work remains on the existing background thread.
def _community_watch():
    from resources.libs import community_top as _community
    _community.watch()


# Android: the viewer's things move from the build of Kodi 21 to the Kodi 22 app beside it (moving_talk.py). The old build answers
# from its first quiet moment on: the steps below can take a minute after an update, and somebody waits. The app says at once
# whether it has a question (Onyx's welcome waits for that word), and asks after its own first start below. On Windows the app asks when
# the accounts are connected in an older build of this computer and not here (moving_pc.py).
_settled_in = []


def _moving_watch():
    from resources.libs.patches import povil_place
    if xbmc.getCondVisibility('System.Platform.Android') or povil_place.inside():
        from resources.libs import moving_talk
        moving_talk.watch(lambda: bool(_settled_in))


_start_watch('POVILMoving', _moving_watch)
check_for_video()
# The Kodi 22 app that carries the build inside: its first start, before anything asks whether there is a build here.
_inside = False
try:
    from resources.libs import inside_app
    _inside = inside_app.run()
    if not _inside:
        inside_app.give_back()
except Exception as inside_err:
    logging.log('[Inside] {}: {}'.format(type(inside_err).__name__, inside_err), level=xbmc.LOGERROR)
# A native secondary profile does not include build addon_data/favourites.
# Repair missing defaults before interpreting it as a fresh APK installation.
try:
    from resources.libs import build_profiles
    build_profiles.install_login_hooks()
    build_profiles.repair_active()
    if not build_profiles.prepare_first_login(_MONITOR):
        logging.log('[Profiles] add-on registration incomplete; retrying next startup', level=xbmc.LOGWARNING)
except Exception as profile_err:
    logging.log('[Profiles] active repair failed: {}'.format(type(profile_err).__name__), level=xbmc.LOGERROR)
_settled_in.append(True)
# Resolve the active profile before touching its weekly chart. Do not wait
# for home rows or update checks, as the first row needs this worker.
_start_watch('POVILCommunity', _community_watch)
_start_watch('POVILWholeSettings', whole_settings.others)


# "Error: Failed to start script.common.plugin.cache" at every start, from a helper of old builds that nobody uses any more.
def _old_cache():
    from resources.libs import old_cache
    old_cache.rest()


_start_watch('POVILOldCache', _old_cache)
# Ensure that any needed folders are created
tools.ensure_folders()

# Ensure that the wizard's name matches its folder
check.check_paths()

# KODI-POV-IL - Kodi 22 shows no subtitles on a Mali-4xx chip (Mi Box S, Dec
# 2026: see mali_subtitles.py). It counts from Kodi's next start, so it is made
# here, before the steps that wait for the home, an answer or the network (that
# box reached the end of this script 75 s after Kodi started, this place after
# 32), and closing Kodi is offered at the end.
_mali_subtitles_changed = False
try:
    if CONFIG.get_setting('buildname'):
        from resources.libs import mali_subtitles
        _mali_subtitles_changed = mali_subtitles.ensure()
except Exception as _mali_subtitles_err:
    logging.log('[Mali subtitles] skipped: {0}'.format(_mali_subtitles_err), level=xbmc.LOGWARNING)

# AUTO UPDATE WIZARD
if _inside:
    pass            # live_update.py, below
elif CONFIG.AUTOUPDATE == 'Yes':
    logging.log("[Auto Update Wizard] Started", level=xbmc.LOGINFO)
    update.wizard_update()
else:
    logging.log("[Auto Update Wizard] Not Enabled", level=xbmc.LOGINFO)

# KODI-RD-IL - Auto force addon updates on Kodi startup
def _ask_for_updates():
    from resources.libs import update_question
    update_question.run()


if not _inside and getattr(CONFIG, 'FORCEUPDATEFAST_ONSTARTUP', 'false') == "true":
    _start_watch('POVILUpdates', _ask_for_updates)

# KODI-POV-IL - Clean APK/IPK/Windows/wizard first launch hydration.
# This is intentionally before notifications and quick_update: a clean profile
# first needs the full build (userdata + FENtastic + favourites) extracted.
# Apply installed POV fixes before the GUI-ready/modal-dialog wait. On slow
# skins that wait can consume its full 90-second budget; source selection must
# not spend that period using unpatched POV after an upstream self-update.
# The later pass still repeats after a modular update replaces add-on files.
_patches_in_order = False
if os.path.isfile(povil_place.addon('plugin.video.pov', 'addon.xml')):
    try:
        from resources.libs.patch_engine import PatchEngine
        _patches_in_order = bool(PatchEngine().run_if_changed().get('unchanged_targets'))
    except Exception as _early_patch_err:
        logging.log('[PatchEngine] Early boot run failed: {0}'.format(
            _early_patch_err), level=xbmc.LOGERROR)

if not os.path.isfile(os.path.join(CONFIG.USERDATA, 'kodipovil.provisioned')):
    logging.log('[Modular migration] pre-marker state: buildname={0}, '
                'installed={1}, pov={2}'.format(
                    bool(CONFIG.get_setting('buildname')),
                    CONFIG.get_setting('installed') == 'true',
                    os.path.isfile(povil_place.addon('plugin.video.pov', 'addon.xml'))),
                level=xbmc.LOGINFO)

fresh_build_auto_install_if_needed()
if os.path.isfile(os.path.join(CONFIG.USERDATA, 'kodipovil.modular_install_started')):
    # Incomplete setup must not proceed to normal notifications or claim ready.
    logging.log('[FreshInstall] setup remains pending', level=xbmc.LOGWARNING)
    sys.exit()

# Everything below can pop a modal dialog (build first-launch notification,
# skin-switch notification, quick-update prompt). Because this is a
# start="startup" service those modals can fire before Kodi's GUI exists
# and deadlock the boot -- the "hangs once after install/quick update,
# force-stop to recover" symptom. Block here until Home is actually live
# (bounded) so every dialog below has a real parent window.
if not wait_for_gui_ready():
    logging.log('[Startup] GUI unavailable; deferring dialogs', level=xbmc.LOGWARNING)
    sys.exit()

try:
    _stop_if_closing()
    _start_watch('POVILPicker', build_profiles.watch_login)
    _stop_if_closing()
    build_profiles.prepare_inactive()
    profile_defaults = os.path.join(CONFIG.USERDATA, 'kodipovil.profile_gui_defaults.xml')
    if not build_profiles.is_master() and os.path.isfile(profile_defaults):
        from resources.libs import fresh_install
        if fresh_install.apply_live_defaults(defaults_path=profile_defaults):
            from resources.libs import build_skin
            if build_skin.refresh_home() and fresh_install.live_favourites_ready():
                build_profiles.profile_store.write_missing(CONFIG.USERDATA, 'kodipovil.profile_home_ready', b'1')
                os.remove(profile_defaults)
    elif not build_profiles.is_master():
        from resources.libs import build_skin, fresh_install
        if not os.path.isfile(os.path.join(CONFIG.USERDATA, 'kodipovil.profile_home_ready')) and build_skin.refresh_home() and fresh_install.live_favourites_ready():
            build_profiles.profile_store.write_missing(CONFIG.USERDATA, 'kodipovil.profile_home_ready', b'1')
except Exception as profile_err:
    logging.log('[Profiles] login repair failed: {}'.format(type(profile_err).__name__), level=xbmc.LOGERROR)

if not build_profiles.is_master() and not os.path.isfile(os.path.join(CONFIG.USERDATA, 'kodipovil.profile_home_ready')):
    # Keep normal boot dialogs deferred until the live home is verified.
    logging.log('[Profiles] home completion pending; deferring dialogs', level=xbmc.LOGINFO)
    sys.exit()

# FIRST-BOOT STABILIZER (race shield). Runs ONLY when the one-shot marker from a
# just-completed install is present. Warms POV up (user-visible countdown) and
# ReloadSkin()s so the FENtastic home widgets load against a ready POV instead of
# racing its first-run DB setup -> the "first boot freeze". No-op on every normal
# boot. Must run BEFORE the first-launch notification/contact modals below.
first_boot_stabilize_if_needed()

# SHOW NOTIFICATIONS -- decided here, shown after the modular update gate
# below (see show_notification): a note must never announce an update before
# this device has it.
from resources.libs.patches import profile_age_guard
_notes_enabled = bool(
    profile_age_guard.active_policy() is None and CONFIG.ENABLE_NOTIFICATION == 'Yes' and (CONFIG.get_setting('buildname') or
        os.path.isfile(povil_place.addon('plugin.video.pov', 'addon.xml'))))
if not _notes_enabled:
    logging.log('[Notifications] Not Enabled', level=xbmc.LOGINFO)
    
_stop_if_closing()
######################################
# KODI-RD-IL - FIRST BUILD LAUNCH BUILD SKIN SWITCH NOTIFICATION
logging.log('[Startup] first-launch notice gate: buildname={0}, dismissed={1}'.format(
    bool(CONFIG.get_setting('buildname')),
    CONFIG.get_setting('build_skin_switch_notifcation_dismiss')),
    level=xbmc.LOGINFO)
if CONFIG.get_setting('buildname') and CONFIG.get_setting('build_skin_switch_notifcation_dismiss') == 'false':
    window.show_contact(CONFIG.CONTACT)
    CONFIG.set_setting('build_skin_switch_notifcation_dismiss', 'true')
    msg = f"על מנת להחליף סקין יש ללחוץ: כפתור כיבוי --> החלף סקין.\nהסקינים הקיימים בבילד:\n1. Onyx\n2. FENtastic\n3. Arctic Fuse 3\n4. Estuary"
    window.show_notification_with_extra_image(msg, 888, CONFIG.BUILD_SKIN_SWITCH_IMAGE_URL)
#####################################

logging.log('[Startup] first-launch notice gate complete', level=xbmc.LOGINFO)

######################################
# KODI-RD-IL - Auto-set buildname for APK installs where the user
# never ran a wizard-driven Fresh Install. Without this the empty
# 'buildname' setting silently disables the entire auto_quick_update
# path below, so existing APK users would never receive quickfix
# updates. Detect that POV is on disk (so the build really is
# installed, just not registered with the wizard) and populate the
# settings the wizard's update gates check.
try:
    if (not CONFIG.get_setting('buildname') and
            not os.path.isfile(os.path.join(
                CONFIG.USERDATA, 'kodipovil.modular_install_started'))):
        pov_addon_dir = povil_place.addon('plugin.video.pov')
        if os.path.exists(pov_addon_dir):
            CONFIG.set_setting('buildname', CONFIG.BUILDNAME_DEFAULT)
            CONFIG.set_setting('installed', 'true')
            # The skin-switch first-launch notification would otherwise
            # fire on the next startup now that buildname is set. The
            # user has been using the build for a while, so suppress it.
            CONFIG.set_setting('build_skin_switch_notifcation_dismiss', 'true')

            # CRITICAL: also set buildversion. Without this,
            # check.check_build_update sees an empty buildversion and
            # treats every published version as "newer", which fires
            # a Fresh-Install dialog whose default action overwrites
            # the user's entire userdata (wiping Real-Debrid, Trakt
            # and other connected-services state -- happened to the
            # first test user). Try to fetch the current published
            # version from build.txt; fall back to the constant baked
            # into uservar.py.
            current_version = CONFIG.BUILDVERSION_DEFAULT
            try:
                v = check.check_build(CONFIG.BUILDNAME_DEFAULT, 'version')
                if v:
                    current_version = v
            except Exception:
                pass
            CONFIG.set_setting('buildversion', current_version)
            CONFIG.set_setting('latestversion', current_version)

            # Belt-and-suspenders: also push the next build-update
            # check 30 days into the future. Even if buildversion
            # ends up wrong, this gives us a long window to ship a
            # quickfix before any "update available" dialog fires.
            future_check = (datetime.now() + timedelta(days=30)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            CONFIG.set_setting('nextbuildcheck', future_check)

            # Refresh the in-memory cache so other startup steps see
            # the new values immediately.
            CONFIG.BUILDNAME = CONFIG.BUILDNAME_DEFAULT
            CONFIG.BUILDVERSION = current_version
            CONFIG.BUILDLATEST = current_version
            CONFIG.INSTALLED = 'true'
            CONFIG.BUILDCHECK = future_check

            logging.log(
                "[Auto-Set Buildname] APK install detected (plugin.video.pov "
                "present, buildname was empty). Set buildname='{0}', "
                "installed='true', buildversion='{1}', "
                "nextbuildcheck='{2}'.".format(
                    CONFIG.BUILDNAME_DEFAULT, current_version, future_check
                ),
                level=xbmc.LOGINFO,
            )
except Exception as _autoset_err:
    try:
        logging.log(
            "[Auto-Set Buildname] Failed (continuing): {0}".format(_autoset_err),
            level=xbmc.LOGERROR,
        )
    except Exception:
        pass
######################################

######################################
# KODI-POV-IL - MODULAR OTA UPDATE + STRICT MANIFEST ENFORCEMENT.
# Polls manifest.json and updates addons whose version moved (silent background;
# only a Wizard or active-skin update forces a restart). Then heal_missing_addons
# does the bulletproof part: it physically verifies System.HasAddon(id) for EVERY
# required addon in the manifest + every content addon, and silently installs any
# that are missing -- e.g. a YouTube that timed out during a previous provisioning
# pass and was skipped. This is what makes a half-provisioned build self-complete
# on the very next launch instead of staying broken.
try:
    # Heal the current layout before network provisioning can delay startup.
    from resources.libs import fentastic_widgets
    fentastic_widgets.repair()
except Exception as _early_widget_error:
    logging.log('[FENtastic widgets] early repair deferred: ' + type(_early_widget_error).__name__,
                level=xbmc.LOGWARNING)

_mu = None
if CONFIG.get_setting('buildname'):
    try:
        from resources.libs import clear as _clear
        _clear.auto_clean_startup()
    except Exception as _clean_error:
        logging.log('[Auto Clean Up] failed: {0}: {1}'.format(
            type(_clean_error).__name__, _clean_error), level=xbmc.LOGWARNING)
    # Room for the updates below: a full LG TV (field log, 24 Oct 2026) failed
    # every update and had POV answer every search with no results.
    try:
        from resources.libs import storage_guard
        storage_guard.run_at_startup()
    except Exception as _storage_error:
        logging.log('[Storage] start-up check failed: ' + type(_storage_error).__name__,
                    level=xbmc.LOGWARNING)
    # A full disk can leave a POV cache damaged; a damaged results cache makes
    # every search end in "No Results" (field report, LG webOS TV, 24 Oct 2026).
    try:
        from resources.libs import pov_cache_repair
        pov_cache_repair.run_at_startup()
    except Exception as _cache_error:
        logging.log('[POV caches] start-up check failed: {0}: {1}'.format(
            type(_cache_error).__name__, _cache_error), level=xbmc.LOGWARNING)
    logging.log('[Startup] entering modular update gate', level=xbmc.LOGINFO)
    try:
        from resources.libs.patches import pov_source_remember
        pov_source_remember.migrate_legacy_preference()
    except Exception as _remember_migration_error:
        logging.log('[Source Remember] preference migration failed: {0}'.format(
            _remember_migration_error), level=xbmc.LOGWARNING)
    # A favourite whose command leads nowhere any more (POV's old log menu): repointed
    # (favourites_repair.py)
    try:
        from resources.libs import favourites_repair
        favourites_repair.run(log=lambda message: logging.log(message, level=xbmc.LOGINFO))
    except Exception as _favourites_error:
        logging.log('[Favourites] repair failed: {0}: {1}'.format(
            type(_favourites_error).__name__, _favourites_error), level=xbmc.LOGWARNING)
    # The build's colours in POV's and Umbrella's own windows, once, and only where the
    # add-on's own default colour is still set (patches/pov_palette.py)
    try:
        from resources.libs.patches import pov_palette
        pov_palette.apply_once()
    except Exception as _palette_error:
        logging.log('[Palette] {0}: {1}'.format(type(_palette_error).__name__, _palette_error),
                    level=xbmc.LOGWARNING)
    try:
        from resources.libs.modular_updater import ModularUpdater
        if not _inside:
            _mu = ModularUpdater(background=True)
            _mu.run_update_check()        # version bumps for installed addons + config
            _mu.heal_missing_addons()     # strict HasAddon enforcement -> install missing
            inside_app.skin_back(_mu)

    except Exception as _modular_err:
        logging.log("[ModularUpdater] Startup check failed: {0}".format(_modular_err),
                    level=xbmc.LOGERROR)
    # Content add-ons the headless installer registered without a source
    # repository are never offered an update by Kodi (see addon_origins).
    # Register each to the one repository that serves it; the build's own
    # add-ons -- everything the manifest ships -- are never touched.
    try:
        from resources.libs import addon_origins
        from resources.libs import db as _origins_db
        _owned = ()
        try:
            _addons = (getattr(_mu, '_manifest', None) or {}).get('addons') or {}
            _owned = tuple(_addons.keys() if isinstance(_addons, dict)
                           else (a.get('id') for a in _addons))
        except Exception:
            _owned = ()
        if _inside:             # those of the app itself; the rest have their makers' repositories
            _owned = tuple(i for i in povil_place.bundle()['addons'] if i not in povil_place.bundle().get('switch_on', ()))
        addon_origins.repair(
            os.path.join(CONFIG.DATABASE, _origins_db.latest_db('Addons')),
            _owned, log=lambda _m: logging.log(_m, level=xbmc.LOGINFO))
    except Exception as _origins_err:
        logging.log('[AddonOrigins] repair failed: {0}'.format(_origins_err),
                    level=xbmc.LOGWARNING)
    # Repair installed add-ons even when the manifest server is unavailable or
    # the updater raises. An upstream POV update can erase these hooks while
    # the network is down; patching must not depend on OTA success.
    # (In the app nothing was replaced since the look above.)
    try:
        from resources.libs.patch_engine import PatchEngine
        if not (_inside and _patches_in_order):
            PatchEngine().run_if_changed()
    except Exception as _patch_err:
        logging.log("[PatchEngine] Boot-cycle run failed: {0}".format(_patch_err),
                    level=xbmc.LOGERROR)
######################################

_stop_if_closing()
if not _inside and os.path.isdir(__import__('xbmcvfs').translatePath('special://temp/povil-app/')):
    # Windows: the installer of the new app, which this build has brought (moving_talk.py), has done its work (before the news: they may bring it anew)
    from resources.libs import app_update
    app_update.tidy()
if _inside:
    # Updates come in while Kodi goes on running; the news of one are told once it is here.
    def _live_updates():
        from resources.libs import live_update
        live_update.watch(current=show_notification if _notes_enabled else None)
    _start_watch('POVILLiveUpdate', _live_updates)
    # Kodi's own look for add-on updates: at a quiet moment, not while it starts
    def _quiet_updates():
        from resources.libs import quiet_updates
        quiet_updates.run(_MONITOR)
    _start_watch('POVILQuietUpdates', _quiet_updates)
    __import__('threading').Thread(target=inside_app.tidy, name='POVILTidy', daemon=True).start()
elif _notes_enabled:
    try:
        show_notification(build_current=bool(getattr(_mu, 'build_current', False)))
    except Exception as _note_err:
        logging.log('[Notifications] failed: {0}'.format(_note_err), level=xbmc.LOGWARNING)

# KOD-RD-IL - New Kodi ANDROID/WINDOWS version check on startup
try:
    from resources.libs import fentastic_widgets
    fentastic_widgets.repair()
except Exception as _widget_repair_error:
    logging.log('[FENtastic widgets] repair deferred: {}'.format(_widget_repair_error),
                level=xbmc.LOGWARNING)

# (The app brings its Kodi with its own new version: nothing to ask there.)
if not _inside and tools.platform() in ['android', 'windows'] and CONFIG.get_setting('buildname'):
    try:
        from resources.libs import kodi_update
        if kodi_update.due(os.path.join(CONFIG.PLUGIN_DATA, 'kodi_update.json'), time.time()):
            from resources.libs.wizard import kodi_version_update_check
            kodi_version_update_check()
    except Exception as _kodi_version_error:
        logging.log('[Kodi version] start-up check failed: {}'.format(_kodi_version_error),
                    level=xbmc.LOGWARNING)
######################################

_stop_if_closing()
# INSTALLED BUILD CHECK
if CONFIG.get_setting('installed') == 'true':
    logging.log("[Build Installed Check] Started", level=xbmc.LOGINFO)
    installed_build_check()
else:
    logging.log("[Build Installed Check] Not Enabled", level=xbmc.LOGINFO)

# KODI-POV-IL - a skin that left the build (skin_retirement.py): a profile still
# on it moves to the build's default skin, and its files leave the device.
try:
    if CONFIG.get_setting('buildname'):
        from resources.libs import skin_retirement
        _start_watch('POVILSkinRetirement', skin_retirement.run)
except Exception as _skin_retire_err:
    logging.log('[Skin retirement] startup hook failed: {0}'.format(_skin_retire_err),
                level=xbmc.LOGERROR)
# The normal startup patch pass is not enough if Kodi updates POV later in
# this same session. A separate small interpreter watches host identities.
def _host_watch():
    from resources.libs.host_patch_watch import run as _run_host_watch
    _run_host_watch()


_start_watch('POVILHostPatchWatch', _host_watch)


# KODI-POV-IL - ratings from several sites for the title Onyx shows: the skin
# names it and announces the question, this thread answers (ratings.py). It
# sleeps until asked: no polling, and no script started per title.
def _ratings_watch():
    from resources.libs import ratings as _ratings
    _ratings.watch()


_start_watch('POVILRatings', _ratings_watch)


# KODI-POV-IL - a title's trailer behind the home's hero (Onyx): the skin asks once
# the screen rests on a title, this thread has the YouTube add-on name the stream
# and plays it in Kodi's preview mode (trailers.py). It sleeps until asked.
def _trailers_watch():
    from resources.libs import trailers as _trailers
    _trailers.watch()


_start_watch('POVILTrailers', _trailers_watch)


# KODI-POV-IL - the YouTube add-on's own server on a port this device lets it open (youtube_port.py): a
# viewer's Windows kept the add-on's port for itself ([WinError 10013] at every start) and no home trailer
# played. Looked at once its service has had its start; moved to a free port when it cannot be opened.
# And no question of the add-on's before the first trailer: once more after five minutes, when Kodi has
# brought the updates that it looks for at its start (an update of the add-on brings that question back).
def _youtube_port():
    def say(text):
        xbmc.log('[POV IL YouTube] ' + text, xbmc.LOGINFO)
    from resources.libs import youtube_port as _port, youtube_question as _question
    for _wait, _looks in ((15, (_question, _port)), (285, (_question,))):
        if xbmc.Monitor().waitForAbort(_wait):
            return
        for _look in _looks:
            try:
                _look.run(say)
            except Exception as _exc:
                xbmc.log('[POV IL YouTube] %s: %r' % (_look.__name__, _exc), xbmc.LOGWARNING)


_start_watch('POVILYouTubePort', _youtube_port)


# KODI-POV-IL - the device-to-device sync of POV's and Umbrella's own lists through the viewer's own Google Drive
# (cloud_sync/engine.py): nothing at all until the viewer connects this device from the settings tile.
def _cloud_sync_watch():
    from resources.libs.cloud_sync import engine as _sync
    _sync.watch()


_start_watch('POVILSync', _cloud_sync_watch)


# KODI-POV-IL - the trailer POV names for a title (patches/pov_trailer_pick.py): the
# series POV already holds in its cache were asked for Hebrew videos only, and a
# finished series stays there half a year. Once per device they are let go, so
# each is asked again the next time it is shown.
def _trailer_pick_refresh():
    try:
        import xbmcvfs
        from resources.libs.patches import pov_trailer_pick as _pick
        _pick.purge_once(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/'),
                         log=lambda text: xbmc.log('[POV IL] ' + text, xbmc.LOGINFO))
    except Exception as _exc:
        xbmc.log('[POV IL] trailer pick refresh: %r' % (_exc,), xbmc.LOGWARNING)


__import__('threading').Thread(target=_trailer_pick_refresh, name='POVILTrailerPick', daemon=True).start()


# KODI-POV-IL - a streaming service's episode is out on its date (patches/pov_air_time.py): the running series POV saved
# without their networks are asked again, once
def _air_time_refresh():
    try:
        import xbmcgui
        import xbmcvfs
        from resources.libs.patches import pov_air_time as _air

        def _ready():
            # (POV keeps a series' networks only once the patch pov_air_networks is in: until then the one pass waits)
            try:
                _path = povil_place.path('special://home/addons/plugin.video.pov/resources/lib/indexers/metadata.py')
                with open(_path, encoding='utf-8') as _f:
                    return 'WIZARD_POV_AIR_NETWORKS_v1' in _f.read()
            except Exception:
                return False
        _air.purge_once(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/'),
                        log=lambda text: xbmc.log('[POV IL] ' + text, xbmc.LOGINFO),
                        forget=xbmcgui.Window(10000).clearProperty, ready=_ready)
    except Exception as _exc:
        xbmc.log('[POV IL] air times refresh: %r' % (_exc,), xbmc.LOGWARNING)


__import__('threading').Thread(target=_air_time_refresh, name='POVILAirTimes', daemon=True).start()


# KODI-POV-IL - a title TMDb had no Hebrew for when POV first met it stayed in English for half a year: those are asked again,
# once, and the home's rows with them (patches/pov_hebrew_later.py; 1 Jan 2027)
def _hebrew_later():
    try:
        import xbmcgui
        import xbmcvfs
        from resources.libs.patches import pov_hebrew_later as _later
        from resources.libs.patches import rows_again

        def _ready():
            _details = povil_place.path('special://home/addons/plugin.video.pov/resources/lib/indexers/metadata.py')
            if not os.path.isfile(_details):        # (no POV at the moment: at a start that has one)
                return False
            with open(_details, encoding='utf-8') as _f:
                return _later.MARK in _f.read()
        _home = xbmcgui.Window(10000)
        if _later.purge_once(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/'),
                             log=lambda text: xbmc.log('[POV IL] ' + text, xbmc.LOGINFO), forget=_home.clearProperty, ready=_ready):
            rows_again.ask(xbmc, _home)
    except Exception as _exc:
        xbmc.log('[POV IL] Hebrew later: %r' % (_exc,), xbmc.LOGWARNING)


__import__('threading').Thread(target=_hebrew_later, name='POVILHebrewLater', daemon=True).start()

# KODI-POV-IL - the build's subtitles without the box behind them: a device
# whose background and border settings are still the ones the build shipped
# gets the outline (once per profile; see subtitle_style.py).
try:
    if CONFIG.get_setting('buildname'):
        from resources.libs import subtitle_style
        subtitle_style.migrate()
        # ... and on HDR video at full white, not Kodi's 58 % grey.
        subtitle_style.brighten_hdr()
except Exception as _subtitle_style_err:
    logging.log('[Subtitle style] skipped: {0}'.format(_subtitle_style_err), level=xbmc.LOGWARNING)

# KODI-POV-IL - a film that closed about 25 s after a long pause (Dec 2026):
# Kodi finds a dead connection while its cache still has film, and connects
# again from the same byte (see stream_reconnect.py). From the next start.
try:
    if CONFIG.get_setting('buildname'):
        from resources.libs import stream_reconnect
        _stream_reconnect = stream_reconnect.ensure()
        logging.log('[Stream reconnect] advancedsettings.xml curllowspeedtime: {0}'.format(_stream_reconnect),
                    level=xbmc.LOGINFO if _stream_reconnect != 'already_set' else xbmc.LOGDEBUG)
except Exception as _stream_reconnect_err:
    logging.log('[Stream reconnect] skipped: {0}'.format(_stream_reconnect_err), level=xbmc.LOGWARNING)

# KODI-POV-IL - Kodi's own settings back at Kodi's defaults (English, Estuary,
# 12-hour clock: field report 28 Oct 2026): offer the build's settings back.
# Last, so an unanswered question holds nothing else up; never on a kids
# profile, where the Wizard's menu is closed as well.
try:
    if profile_age_guard.active_policy() is None:
        from resources.libs import gui_repair
        gui_repair.offer_after_reset()
except Exception as _gui_repair_err:
    logging.log('[GUI Repair] skipped: {0}'.format(_gui_repair_err), level=xbmc.LOGWARNING)

# KODI-POV-IL - before the move to Kodi 22 (inside_app.py): what the build's settings are set to here.
try:
    if not _inside and CONFIG.get_setting('buildname'):
        inside_app.remember()
except Exception as _remember_err:
    logging.log('[Inside] settings not remembered: {0}'.format(_remember_err), level=xbmc.LOGWARNING)

# KODI-POV-IL - the subtitles fix above was made since Kodi started: offer to
# close Kodi. After everything else, because it waits until nobody is watching;
# not on a kids profile (the fix itself is made there too, and the next
# grown-up profile is asked).
try:
    if _mali_subtitles_changed and profile_age_guard.active_policy() is None:
        mali_subtitles.offer_restart()
except Exception as _mali_subtitles_err:
    logging.log('[Mali subtitles] not offered: {0}'.format(_mali_subtitles_err), level=xbmc.LOGWARNING)
