# -*- coding: utf-8 -*-
"""(Kodi POV IL) What happens when Trakt no longer takes the sign-in Account Manager holds.

Account Manager writes its own Trakt application and token into POV, Umbrella and others. Once Trakt refuses
that sign-in (the refresh token is gone, or the application itself is not approved any more), nothing of Trakt
works in any of them, and the only word about it was an English toast every two minutes. Here the viewer is
asked once. A yes gives the add-ons their own applications back and opens POV's own Trakt sign-in, which this
build shares with Umbrella. Whoever synced other add-ons too signs in with Account Manager again, unless it is
the application that Trakt refuses.
"""
import json
import os
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

from acctmgr.modules import control
from acctmgr.modules import log_utils
from acctmgr.modules import var

POV = 'plugin.video.pov'
UMBRELLA = 'plugin.video.umbrella'
OURS = {'POV', 'Umbrella'}
MASTER = ('trakt.username', 'trakt.expires', 'trakt.expires_in', 'trakt.token', 'trakt.refresh')
LATER = 7 * 86400	# whoever said "not now" is asked again a week later
# (a trailer behind the home is no film: the Wizard says so in povil.tr.*)
QUIET = ('Window.IsActive(home) + !System.HasModalDialog + !Window.IsVisible(fullscreenvideo)'
         ' + !Skin.HasSetting(POVILChild) + [!Player.HasMedia | !String.IsEmpty(Window(home).Property(povil.tr.on))'
         ' | !String.IsEmpty(Window(home).Property(povil.tr.opening))]')

ASK_LOGIN = 'החיבור שלכם ל־Trakt כבר לא בתוקף, אז מה שראיתם לא נשמר שם.[CR]רוצים להתחבר שוב?'
ASK_APP = 'Trakt כבר לא מקבלת את החיבור הישן, אז מה שראיתם לא נשמר שם.[CR]רוצים להתחבר שוב?'
PICK = '[CR]בחלון שייפתח בוחרים Trakt.'
NO, YES = 'לא עכשיו', 'להתחבר'


def _later_file():
    return os.path.join(var.acctmgr_datapath, 'trakt_later.json')


def said_later(token):
    """Did the viewer answer "not now" about this very sign-in less than a week ago?"""
    try:
        with open(_later_file(), encoding='utf-8') as f:
            kept = json.load(f)
        return kept.get('mark') == _mark(token) and 0 <= time.time() - float(kept.get('at', 0)) < LATER
    except Exception:
        return False


def _mark(token):
    import hashlib
    return hashlib.sha256(str(token).encode('utf-8')).hexdigest()[:16]


def _keep_later(token):
    try:
        with open(_later_file(), 'w', encoding='utf-8') as f:
            json.dump({'mark': _mark(token), 'at': int(time.time())}, f)
    except Exception as e:
        log_utils.error('Trakt: the answer was not kept: %s' % e)


def synced():
    """The add-ons the viewer gave Account Manager's Trakt to."""
    try:
        with open(var.tk_sync_list, encoding='utf-8') as f:
            return set(json.load(f).get('addon_list') or [])
    except Exception:
        return set()


def _there(addon_id):
    return xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % addon_id)


def pov_has_its_own():
    """Did the viewer sign in to Trakt in POV itself? Then Trakt works there and in Umbrella, and nothing is to be asked
    or touched. (What Account Manager writes into POV has '1' for a refresh token.)"""
    if not _there(POV):
        return False
    try:
        pov = xbmcaddon.Addon(POV)
        token = pov.getSetting('trakt.token')
        return bool(token) and token != control.setting('trakt.token') and pov.getSetting('trakt.refresh') != '1'
    except Exception as e:
        log_utils.error('Trakt: what POV holds could not be read: %s' % e)
        return True


def _drop(addon_id, token_key, others, token):
    """Take a dead token out of an add-on, only when it is the one Account Manager gave it."""
    try:
        addon = xbmcaddon.Addon(addon_id)
        if token and addon.getSetting(token_key) == token:
            for key in (token_key,) + others:
                addon.setSetting(key, '')
            if addon_id == POV:	# as POV's own "remove" does: until the new sign-in the ticks are kept on the device
                addon.setSetting('trakt_indicators_active', 'false')
                if addon.getSetting('watched_indicators') == '1':
                    addon.setSetting('watched_indicators', '0')
    except Exception as e:
        log_utils.error('Trakt: %s kept the old sign-in: %s' % (addon_id, e))


def to_pov():
    """The add-ons get their own applications back, and POV's own sign-in opens."""
    if pov_has_its_own():	# its token is good only with the application it was made with
        return
    token = control.setting('trakt.token')
    control.setSetting('api.stop', 'true')
    control.setSetting('api.service', 'false')
    for step in (control.unpatch_all_services, control.apply_default_trakt_api_keys, control.delete_synclist):
        try:
            step()
        except Exception as e:
            log_utils.error('Trakt: %s failed: %s' % (getattr(step, '__name__', step), e))
    if _there(POV):
        _drop(POV, 'trakt.token', ('trakt.refresh', 'trakt.expires', 'trakt_user'), token)
    if _there(UMBRELLA):
        _drop(UMBRELLA, 'trakt.user.token', ('trakt.refreshtoken', 'trakt.token.expires', 'trakt.user.name'), token)
    for key in MASTER:
        control.setSetting(key, '')
    control.setSetting('am_trakt_sync_pending', 'false')
    xbmc.log('AM Lite: Trakt handed over to POV\'s own sign-in', xbmc.LOGINFO)
    xbmc.executebuiltin('RunPlugin(plugin://%s/?mode=myservices)' % POV)


def offer_pov():
    """Account Manager's own sign-in was refused by Trakt while the viewer stood in front of it."""
    if not _there(POV):
        xbmcgui.Dialog().ok('Trakt', 'Trakt לא מקבלת כרגע חיבורים דרך AM Lite.')
        return False
    if pov_has_its_own():
        xbmcgui.Dialog().ok('Trakt', 'Trakt לא מקבלת כרגע חיבורים דרך AM Lite.[CR]אבל אתם כבר מחוברים ל־Trakt דרך POV, אז שם הכול עובד.')
        return False
    if not xbmcgui.Dialog().yesno('Trakt', 'Trakt לא מקבלת כרגע חיבורים דרך AM Lite.[CR]רוצים להתחבר דרך POV?' + PICK,
                                  nolabel='ביטול', yeslabel=YES):
        return False
    to_pov()
    return True


def ask(why):
    """One question. True = the viewer went to sign in."""
    token = control.setting('trakt.refresh')
    through_pov = _there(POV) and (why == 'app' or not synced() - OURS)
    text = (ASK_APP if why == 'app' else ASK_LOGIN) + (PICK if through_pov else '')
    if not xbmcgui.Dialog().yesno('Trakt', text, nolabel=NO, yeslabel=YES):
        _keep_later(token)
        return False
    if through_pov:
        to_pov()
    else:
        xbmc.executebuiltin('RunScript(script.module.acctmgr, action=traktAuth)')
    return True


def _quiet(monitor):
    """Three quiet seconds on the home screen, never over a film or another window. False = Kodi closes."""
    quiet = 0
    while quiet < 3:
        if monitor.waitForAbort(1):
            return False
        quiet = quiet + 1 if xbmc.getCondVisibility(QUIET) else 0
    return True


def _watch(monitor):
    from acctmgr.modules.auth import trakt
    look = True
    try:
        while control.setting('trakt.token'):
            why = trakt.refused() or (trakt.Trakt().still_welcome() if look else '')
            look = why == 'doubt'
            if why not in ('login', 'app'):	# later in the session: the monitor of startup.py may meet the refusal
                if monitor.waitForAbort(300 if look else 60):
                    return
                continue
            if pov_has_its_own() or said_later(control.setting('trakt.refresh')):
                return
            if not _quiet(monitor):
                return
            if trakt.refused() and not pov_has_its_own():	# (a whole film may have passed: a new sign-in too)
                ask(why)
                return
    except Exception as e:
        log_utils.error('Trakt: the look at the sign-in failed: %s' % e)


def start(monitor):
    thread = threading.Thread(target=_watch, args=(monitor,), name='povil-trakt-again')
    thread.daemon = True
    thread.start()
    return thread
