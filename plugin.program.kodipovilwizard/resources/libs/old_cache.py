"""script.common.plugin.cache, a helper that builds of earlier years brought. Its service opens a door of its own (127.0.0.1:59994) at every start, and
where something else has that door, another Kodi that is open or Windows itself, it greets the viewer with "Error: Failed to start
script.common.plugin.cache" and writes nothing into the log (a viewer, 1 Jan 2027). Nothing in the build asks it for anything any more: the old
subtitles add-on that brought it only names it. Its own setting keeps the service down; the add-on stays, and with somebody who uses it nothing changes."""
import json
import os
import re

import xbmc
import xbmcaddon

IDENT = 'script.common.plugin.cache'
ONLY_NAME_IT = (IDENT, 'service.subtitles.all_subs_plus')
_SETTING = re.compile(r'\s*<setting id="autostart"[^>]*?(?:/>|>[^<]*</setting>)')


def rest():
    """In this Kodi, from its next start on."""
    if not xbmc.getCondVisibility('System.HasAddon(%s)' % IDENT):
        return False
    here = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddons', 'params': {
        'enabled': True, 'properties': ['dependencies']}}))).get('result', {}).get('addons') or []
    needs = {addon['addonid']: {other.get('addonid') for other in addon.get('dependencies') or ()} for addon in here}
    if IDENT not in needs or any(IDENT in names for ident, names in needs.items() if ident not in ONLY_NAME_IT):
        return False
    addon = xbmcaddon.Addon(IDENT)
    if addon.getSetting('autostart') != 'true':
        return False
    addon.setSetting('autostart', 'false')
    xbmc.log('[Kodi POV IL] %s: nobody uses it, its service rests' % IDENT, xbmc.LOGINFO)
    return True


def rest_there(new):
    """In what has just come from an older build and waits to take its place: its first start here is a quiet one as well."""
    addons, users = os.path.join(new, 'addons'), os.path.join(new, 'userdata')
    if not os.path.isdir(os.path.join(addons, IDENT)):
        return False
    for ident in os.listdir(addons):
        try:
            with open(os.path.join(addons, ident, 'addon.xml'), encoding='utf-8', errors='replace') as source:
                if ident not in ONLY_NAME_IT and '"%s"' % IDENT in source.read():
                    return False
        except OSError:
            pass
    profiles = os.path.join(users, 'profiles')
    each = [os.path.join(profiles, name) for name in (os.listdir(profiles) if os.path.isdir(profiles) else ())]
    for data in [users] + [folder for folder in each if os.path.isdir(folder)]:
        path, text = os.path.join(data, 'addon_data', IDENT, 'settings.xml'), ''
        if os.path.isfile(path):
            with open(path, encoding='utf-8', errors='replace') as source:
                text = source.read()
        if '</settings>' not in text:
            text = '<settings version="2">\n</settings>\n'
        text = _SETTING.sub('', text).replace('</settings>', '    <setting id="autostart">false</setting>\n</settings>')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='\n') as out:
            out.write(text)
    return True
