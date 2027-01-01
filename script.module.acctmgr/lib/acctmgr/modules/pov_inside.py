# -*- coding: utf-8 -*-
"""(Kodi POV IL) A service that was connected in the Kodi 22 app before version 1.2.4 reaches POV after all.

POV lies inside that app, and Account Manager looked for it in the viewer's own folder only: the sign-in was kept here,
POV never heard of it and found no sources (a viewer with Premiumize, 1 Jan 2027). Nobody has to sign in again. This
happens once: whoever takes a service out of POV later does not get it back.
"""
import os

import xbmc
import xbmcaddon

from acctmgr.modules import control
from acctmgr.modules import log_utils
from acctmgr.modules import var

# the sign-in here, and what POV gets of it: the same as sync/*.py write into POV (a test compares them). Only POV is
# touched; Trakt, MDBList and TMDb sign in with POV itself in this build.
SERVICES = {
    'realdebrid.token': {'rd.token': 'realdebrid.token', 'rd.username': 'realdebrid.username', 'rd.client_id': 'realdebrid.client_id',
                         'rd.refresh': 'realdebrid.refresh', 'rd.secret': 'realdebrid.secret', 'rd.enabled': None},
    'premiumize.token': {'pm.token': 'premiumize.token', 'pm.account_id': 'premiumize.username', 'pm.enabled': None},
    'alldebrid.token': {'ad.token': 'alldebrid.token', 'ad.account_id': 'alldebrid.username', 'ad.enabled': None},
    'torbox.token': {'tb.token': 'torbox.token', 'tb.account_id': 'torbox.acct_id', 'tb.enabled': None},
    'offcloud.token': {'oc.token': 'offcloud.token', 'oc.account_id': 'offcloud.userid', 'oc.enabled': None},
    'easynews.username': {'easynews_user': 'easynews.username', 'easynews_password': 'easynews.password', 'provider.easynews': None},
}


def _mark():
    return os.path.join(var.acctmgr_datapath, 'pov_inside.txt')


def once():
    """Gives POV the sign-ins it does not have. Kept as done only when POV has all of them."""
    if os.path.isfile(_mark()) or not os.path.isfile(var.translatePath('special://xbmc/system/povil-inside.json')):
        return
    given, left = [], []
    try:
        pov = xbmcaddon.Addon('plugin.video.pov')
    except RuntimeError as e:   # (POV is being exchanged just now: the next start)
        return log_utils.error('POV inside the app: %s' % e)
    for kept, fields in SERVICES.items():
        first = next(iter(fields))
        if not control.setting(kept) or pov.getSetting(first):
            if control.setting(kept) not in ('', pov.getSetting(first)):
                xbmc.log('AM Lite: POV has another %s, left as it is' % first, xbmc.LOGINFO)
            continue
        for key, source in fields.items():
            pov.setSetting(key, control.setting(source) if source else 'true')
        (given if pov.getSetting(first) == control.setting(kept) else left).append(first)
    if given or left:
        xbmc.log('AM Lite: POV was given %s, still without %s' % (given, left), xbmc.LOGINFO)
    if left:
        return
    try:
        os.makedirs(var.acctmgr_datapath, exist_ok=True)
        with open(_mark(), 'w', encoding='utf-8') as out:
            out.write('1.2.4')
    except OSError as e:
        log_utils.error('POV inside the app, the mark: %s' % e)
