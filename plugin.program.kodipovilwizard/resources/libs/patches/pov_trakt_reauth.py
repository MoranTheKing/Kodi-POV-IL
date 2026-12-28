# File: plugin.program.kodipovilwizard/resources/libs/patches/pov_trakt_reauth.py

import threading
import time
import xbmcgui

_AI_TRAKT_REFRESH_LOCK = 'pov_ai_trakt_refreshing'

# ONE TRAKT AUTHORISATION IN SEVERAL PLACES (Wizard 0.5.85, a viewer, Dec 2026: "the Trakt connection keeps
# disappearing although My Services shows it connected").
#
# Trakt retires a refresh token the moment it is used: the refresh hands back a new access token AND a new
# refresh token. This build puts the same authorisation in more than one place on purpose -- the Wizard copies
# it into a new Kodi profile when the viewer ticks Trakt ("accounts will share the same lists"), and MoranSubs
# shares POV's with Umbrella (trakt_umbrella_mirror). Whichever copy renews first retires every other copy's
# refresh token; the next renewal there gets invalid_grant, POV keeps the dead token (so My Services still
# reads "connected") and the viewer sees "the connection expired". A profile is the case nothing healed: the
# Umbrella mirror adopts Umbrella's newer pair within a minute, but nothing ever read another profile.
#
# So when OUR renewal is refused, look for the newer pair before giving up: Umbrella in this profile (only a
# token issued to POV's own Trakt app -- trakt.authed.clientid -- for the same account), then POV in every
# other Kodi profile on this device (same app, same account). Kodi runs one profile at a time, so the newest
# pair is the live one: take it and retry. Only a renewal Trakt refused (400/401) looks; a network error does
# not. A separate authorisation in another profile is never taken while ours still renews.
_POV = 'plugin.video.pov'
_UMBRELLA = 'plugin.video.umbrella'


def _read_settings(path):
    """{id: value} of a Kodi settings.xml (v2 text or v1 value=); {} when it cannot be read."""
    try:
        import xml.etree.ElementTree as ET
        out = {}
        for row in ET.parse(path).getroot().iter('setting'):
            ident = row.get('id')
            if ident:
                value = row.get('value')
                out[ident] = (row.text if value is None else value) or ''
        return out
    except Exception:
        return {}


def _expiry(value):
    """POV writes int(created_at + expires_in), Umbrella str(time.time() + expires_in)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _profile_dirs():
    """(this profile's folder, [the other Kodi profiles' folders on this device])."""
    try:
        import os
        import xbmcvfs
        master = os.path.realpath(xbmcvfs.translatePath('special://masterprofile/'))
        current = os.path.realpath(xbmcvfs.translatePath('special://profile/'))
    except Exception:
        return None, []
    dirs = [master]
    try:
        import xml.etree.ElementTree as ET
        for row in ET.parse(os.path.join(master, 'profiles.xml')).getroot().iter('directory'):
            text = (row.text or '').strip()
            if text:
                dirs.append(os.path.realpath(xbmcvfs.translatePath(text) if '://' in text
                                             else os.path.join(master, text)))
    except Exception:
        pass
    others = []
    for path in dirs:
        if path != current and path not in others:
            others.append(path)
    return current, others


def _pairs_elsewhere(get_setting):
    """[(token, refresh, expiry, where)] of POV's Trakt app and account held elsewhere on this device."""
    import os
    client, user = get_setting('trakt.client_id') or '', get_setting('trakt_user') or ''
    if not (client and user):
        return []
    current, others = _profile_dirs()
    found = []
    if current:
        umb = _read_settings(os.path.join(current, 'addon_data', _UMBRELLA, 'settings.xml'))
        if umb.get('trakt.authed.clientid') == client and umb.get('trakt.user.name') == user:
            found.append((umb.get('trakt.user.token'), umb.get('trakt.refreshtoken'),
                          _expiry(umb.get('trakt.token.expires')), 'Umbrella'))
    for path in others:
        pov = _read_settings(os.path.join(path, 'addon_data', _POV, 'settings.xml'))
        if pov.get('trakt.client_id') == client and pov.get('trakt_user') == user:
            found.append((pov.get('trakt.token'), pov.get('trakt.refresh'), _expiry(pov.get('trakt.expires')),
                          'another profile'))
        # that profile's Umbrella may hold the newest pair: it renewed after the profile's last mirror pass
        umb = _read_settings(os.path.join(path, 'addon_data', _UMBRELLA, 'settings.xml'))
        if umb.get('trakt.authed.clientid') == client and umb.get('trakt.user.name') == user:
            found.append((umb.get('trakt.user.token'), umb.get('trakt.refreshtoken'),
                          _expiry(umb.get('trakt.token.expires')), 'another profile'))
    return [row for row in found if row[0] and row[1]]


def _renew_the_copy(target_module):
    """POV reads its settings from a copy that its service makes anew a moment after each change. The call that is tried
    again at once went out with the token that had just been refused; now the copy is new before anybody reads it."""
    try:
        target_module.kodi_utils.make_settings_dict()
    except Exception:
        pass


def _adopt_newer(target_module, get_setting):
    """Take the newest pair held elsewhere when it is newer than ours; where it came from, or ''."""
    try:
        own_token, own_refresh = get_setting('trakt.token'), get_setting('trakt.refresh')
        own_expiry = _expiry(get_setting('trakt.expires'))
        best = None
        for row in _pairs_elsewhere(get_setting):
            # the refresh token decides, not the access token: a copy taken between the two writes can share
            # our access token with a newer refresh token, and the later expiry is the live one
            if row[1] == own_refresh or row[2] <= own_expiry:
                continue
            if best is None or row[2] > best[2]:
                best = row
        if best is None:
            return ''
        target_module.set_setting('trakt.token', best[0])
        target_module.set_setting('trakt.refresh', best[1])
        target_module.set_setting('trakt.expires', str(int(best[2])))
        _renew_the_copy(target_module)
        try:
            import xbmc
            xbmc.log('[Wizard] POV Trakt: the renewal was refused; took the newer authorisation from %s'
                     % best[3], xbmc.LOGINFO)
        except Exception:
            pass
        return best[3]
    except Exception:
        return ''


class _SessionView:
    """Observe Trakt requests without wrapping other providers' shared client."""
    def __init__(self, session, request):
        object.__setattr__(self, '_session', session)
        object.__setattr__(self, 'request', request)

    def __getattr__(self, name):
        return getattr(self._session, name)

    def __setattr__(self, name, value):
        if name in ('_session', 'request'):
            object.__setattr__(self, name, value)
        else:
            setattr(self._session, name, value)

def run(target_module):
    """
    Applies non-destructive namespace proxy patches to Trakt API module
    to gracefully recover from 401 Unauthorized errors.
    """

    # Prevent double-patching if the module is reloaded
    if hasattr(target_module, '_ai_trakt_tls'):
        return

    # Setup Thread-Local Storage for tracking 401s across concurrent threads
    target_module._ai_trakt_tls = threading.local()
    target_module._ai_trakt_tls.status = 0

    # Extract original unpatched references
    _orig_request = target_module.session.request
    _orig_call_trakt = target_module.call_trakt
    get_setting = target_module.get_setting
    sleep = target_module.kodi_utils.sleep

    # 1. Proxy session.request to silently record HTTP status codes
    def _wrapper_request(*args, **kwargs):
        try:
            resp = _orig_request(*args, **kwargs)
            if not resp.ok:
                target_module._ai_trakt_tls.status = getattr(resp, 'status_code', 0)
            return resp
        except Exception as e:
            # Catch standard RequestsException and inspect attached response object
            target_module._ai_trakt_tls.status = getattr(getattr(e, 'response', None), 'status_code', 0)
            raise

    # 2. Thread-safe & Multi-process safe Token Refresher
    def _ai_trakt_refresh_once():
        try:
            window = xbmcgui.Window(10000)
        except Exception:
            window = None

        before = get_setting('trakt.token')

        if window is not None:
            # Poll GUI lock property to prevent simultaneous refreshes
            for _ in range(60):
                if window.getProperty(_AI_TRAKT_REFRESH_LOCK) != 'true':
                    break
                sleep(250)

            # Did someone else successfully refresh while we waited?
            if get_setting('trakt.token') != before:
                return True

            window.setProperty(_AI_TRAKT_REFRESH_LOCK, 'true')

            # Secondary verification against race conditions across processes
            if get_setting('trakt.token') != before:
                window.clearProperty(_AI_TRAKT_REFRESH_LOCK)
                return True

        try:
            # attempt 0: our own pair; attempt 1 only after a refused renewal adopted a pair that is
            # already past its expiry (_adopt_newer) -- renew that one now, so the retried call works
            for attempt in (0, 1):
                # A failed OAuth response is an error object, not token data.
                # Validate the complete response before replacing either token.
                response = _orig_request('post', 'https://auth.trakt.tv/oauth/token',
                    json=dict(grant_type='refresh_token', redirect_uri='urn:ietf:wg:oauth:2.0:oob',
                              refresh_token=get_setting('trakt.refresh'),
                              client_secret=get_setting('trakt.client_secret'),
                              client_id=get_setting('trakt.client_id')),
                    timeout=target_module.timeout)
                data = response.json()
                if not response.ok or not isinstance(data, dict):
                    if attempt:
                        break   # the adopted pair stays; the next refused call decides
                    if getattr(response, 'status_code', 0) in (400, 401) and _adopt_newer(target_module, get_setting):
                        if _expiry(get_setting('trakt.expires')) > time.time() + 60:
                            return True
                        continue
                    if getattr(response, 'status_code', 0) in (400, 401) and window is not None:
                        key = 'POVIL.TraktReconnectNotice'
                        if not window.getProperty(key):
                            window.setProperty(key, '1')
                            xbmcgui.Dialog().notification('Trakt', 'החיבור פג. יש לחבר מחדש דרך חיבור שירותים.', time=6000)
                    return False
                token, refresh = data.get('access_token'), data.get('refresh_token')
                lifetime = int(data.get('expires_in', 0))
                created = int(data.get('created_at', time.time()))
                if not isinstance(token, str) or not token or not isinstance(refresh, str) or not refresh or lifetime <= 0:
                    if attempt:
                        break
                    return False
                target_module.set_setting('trakt.token', token)
                target_module.set_setting('trakt.refresh', refresh)
                target_module.set_setting('trakt.expires', str(created + lifetime))
                _renew_the_copy(target_module)
                break
        except Exception:
            return get_setting('trakt.token') != before
        finally:
            if window is not None:
                window.clearProperty(_AI_TRAKT_REFRESH_LOCK)

        return get_setting('trakt.token') != before

    # 3. Proxy Wrapper for `call_trakt` ensuring clean retry
    def _wrapper_call_trakt(path, params=None, data=None, with_auth=True, method=None, pagination=False, page=1):
        # POV recursively unpacks dictionary payloads. Doing so directly deletes data
        # from the parent's pointer, killing it for retries. Unpack via proxy clone.
        if isinstance(path, dict):
            p = dict(path)
            return _wrapper_call_trakt(str(p.pop('path')), **p)

        target_module._ai_trakt_tls.status = 0

        # Dispatch pristine execution
        result = _orig_call_trakt(
            path, params=params, data=data, with_auth=with_auth,
            method=method, pagination=pagination, page=page
        )

        # Allow valid return or standard error (other than 401) to propagate
        if not with_auth or result is not None or getattr(target_module._ai_trakt_tls, 'status', 0) != 401:
            return result

        # Check if an active refresh token even exists before attempting
        if not get_setting('trakt.refresh', ''):
            return result

        # Attempt recovery logic; if it fails, yield the original bad result
        if not _ai_trakt_refresh_once():
            return result

        # Clear state and retry the exact same original call since auth succeeded
        target_module._ai_trakt_tls.status = 0
        return _orig_call_trakt(
            path, params=params, data=data, with_auth=with_auth,
            method=method, pagination=pagination, page=page
        )

    # 4. Apply non-destructive variable shadowing overrides
    target_module.session = _SessionView(target_module.session, _wrapper_request)
    target_module.call_trakt = _wrapper_call_trakt
    target_module.trakt_refresh = _ai_trakt_refresh_once
