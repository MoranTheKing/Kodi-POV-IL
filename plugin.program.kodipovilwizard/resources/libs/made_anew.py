# -*- coding: utf-8 -*-
"""In the Kodi 22 app: the viewer's own television channels come along too.

IPTV Simple, and whatever else is a program and not a script, is made anew for each Kodi, so a move leaves it behind, and only its settings come.
Until 0.5.128 Kodi was asked to install it (InstallAddon): Kodi looks only into the list of its repository that it has at that moment, right after
a move that is the one of Kodi 21, finds nothing for itself and says nothing. So two viewers stood there without their channels (1 Jan 2027).
Here it is fetched as Kodi does it: from Kodi's own list for this Kodi and this device, and only with the sum that Kodi's own server tells.

Who moved with an older Wizard gets it as well: moved.json knows what stayed behind. Where the Windows installer copied the whole older build, Kodi
has switched the old copies off as not made for it (disabledReason 2), and they are replaced. Each of them once: who takes it out later is left alone.

made_anew.json says 'here' of what has come, and a number of what was begun: how many starts have tried. Kodi counts an add-on that it finds lying there
as switched off, so one that was cut off in the middle (Kodi closed, the power went) is not "here" before it is switched on."""
import gzip
import hashlib
import json
import os
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from resources.libs import db, kodi_command, moving
from resources.libs import staged_addon_install as staged
from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

KODIS = 'repository.xbmc.org'
CAME = 'גם ה־IPTV שלכם עבר'
NOT_FOR_IT = 2                  # Kodi's word for "made for another Kodi" (AddonDisabledReason::INCOMPATIBLE)
NOTE = 'made_anew.json'
TRIES = 5                       # (a start whose network failed is none)


def say(text, level=xbmc.LOGINFO):
    logging.log('[MadeAnew] ' + text, level=level)


def _read(name):
    try:
        with open(os.path.join(CONFIG.PLUGIN_DATA, name), encoding='utf-8') as source:
            found = json.load(source)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(done):
    path = os.path.join(CONFIG.PLUGIN_DATA, NOTE)
    with open(path + '.new', 'w', encoding='utf-8') as out:
        json.dump(done, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(path + '.new', path)


def _ask(method, **params):
    return json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))


def _here(ident):
    """(its version, whether it is switched on) as Kodi sees it. ('System.HasAddon' says yes to one that is switched off.)"""
    addon = (_ask('Addons.GetAddonDetails', addonid=ident, properties=['version', 'enabled']).get('result') or {}).get('addon') or {}
    return addon.get('version', ''), bool(addon.get('enabled'))


def _refused():
    """What Kodi has switched off because it was made for another one, as far as it is a program."""
    try:
        base = sqlite3.connect(os.path.join(CONFIG.DATABASE, db.latest_db('Addons')), timeout=2)
        try:
            names = [name for name, in base.execute('SELECT addonID FROM installed WHERE disabledReason = ?', (NOT_FOR_IT,))]
        finally:
            base.close()
    except (sqlite3.Error, OSError):
        return []
    return [name for name in names if (moving._manifest(os.path.join(CONFIG.ADDONS, name), name) or (0, 0, False))[2]]


def _begun(done, name):
    return done[name] if isinstance(done.get(name), int) else 0


def lacking():
    """What the viewer had and this Kodi does not have yet, or has only half. (Whoever brought it by hand meanwhile may also take it out again.)"""
    done, refused, names, here = _read(NOTE), _refused(), [], {}
    for name in dict.fromkeys(refused + [str(one) for one in _read('moved.json').get('made') or ()] + [one for one in done if _begun(done, one)]):
        if name in done and not 0 < _begun(done, name) < TRIES:
            continue
        version, on = _here(name)
        if version and name not in refused and (on or name not in done):
            here[name] = 'here'
        else:
            names.append(name)
    if here:
        _keep(dict(done, **here))
    return names


def device():
    """What Kodi's repository calls this device. (The app is made for these three.)"""
    wide = struct.calcsize('P') == 8
    if xbmc.getCondVisibility('System.Platform.Windows'):
        return 'windows-x86_64' if wide else 'windows-i686'
    return 'android-aarch64' if wide else 'android-armv7'


def _fetch(address, path):
    from resources.libs import live_update
    from resources.libs.modular_updater import ModularUpdater
    entry = {'zip': address}
    try:
        ModularUpdater._download_background_zip(address, path, entry)
    except Exception as error:
        if xbmc.Monitor().abortRequested():
            raise
        say('%s: %s. Once more, through Kodi' % (os.path.basename(path), type(error).__name__), xbmc.LOGWARNING)
        live_update.through_kodi(entry, path)


def _sum(address, path):
    """What Kodi's own server says that this file's sum is. (The files themselves come from whichever mirror is near.)"""
    _fetch(address + '?sha256', path + '.sum')
    try:
        with open(path + '.sum', encoding='ascii', errors='replace') as source:
            return re.match(r'\s*([0-9a-fA-F]{64})\b', source.read(200)).group(1).lower()
    finally:
        os.remove(path + '.sum')


def _entry(text, ident, mine):
    """What the list says about one add-on, the highest version that is made for this device. (It is 18 MB with pictures' names and texts in 60 languages:
    an XML reader needs many seconds for it on a weak box, with the lock of all of Kodi's Python in its hand. So only these few are read.)"""
    best = None
    for found in re.finditer(br'<addon\s[^>]*?\bid="%s"[^>]*>.*?</addon>' % re.escape(ident).encode(), text, re.S):
        node = ET.fromstring(found.group())
        version, systems = node.get('version'), (node.findtext('.//platform') or 'all').split()
        if version and (mine in systems or 'all' in systems) and (best is None or povil_place.newer(version, best['version'])):
            best = {'id': ident, 'version': version, 'zip': (node.findtext('.//path') or '%s/%s-%s.zip' % (ident, ident, version)).strip(),
                    'needs': [one.get('addon') for one in node.iter('import') if one.get('optional') != 'true']}
    return best


def offered(folder, names):
    """{name: {'id', 'version', 'zip', 'needs'}} of these and of what they need, as far as Kodi's own list has them for this Kodi and this device."""
    root = ET.parse(os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon(KODIS).getAddonInfo('path')), 'addon.xml')).getroot()
    address, packages = root.find('.//dir/info').text.strip(), root.find('.//dir/datadir').text.strip().rstrip('/')
    path, mine, found, row = os.path.join(folder, 'kodi-list.gz'), device(), {}, list(names)
    wanted = _sum(address, path)
    _fetch(address, path)
    try:
        with open(path, 'rb') as source:
            text = source.read()
    finally:
        os.remove(path)
    if hashlib.sha256(text).hexdigest() != wanted:
        raise ValueError("the list is not the one of Kodi's server")
    text = gzip.decompress(text)
    for ident in row:                   # (it grows while we go)
        one = _entry(text, ident, mine)
        if one:
            found[ident] = dict(one, zip='%s/%s' % (packages, one['zip']))
            row += [need for need in one['needs'] if need not in row]
    return found


def with_needs(names, listed):
    """In the order in which they have to come: whatever one of them cannot do without is before it."""
    row, seen, done = [], set(), _read(NOTE)

    def add(name, asked=False):
        if name in seen:
            return
        seen.add(name)
        version, on = _here(name)
        if name not in listed or not asked and version and (on or not _begun(done, name)):
            return
        for need in listed[name]['needs']:
            add(need, need in names)
        row.append(name)
    for name in names:
        add(name, True)
    return row


def _stage(entry, folder):
    package = os.path.join(folder, entry['id'] + '_anew.zip')
    entry['sha256'] = _sum(entry['zip'], package)
    if staged.prepared_matches(CONFIG.ADDONS, entry['id'], entry['version'], entry['sha256']):
        return
    try:
        _fetch(entry['zip'], package)
        staged.install(package, CONFIG.ADDONS, entry['id'], entry['version'], entry['sha256'], defer_swap=True, biggest=staged.MAX_UNPACKED)
    finally:
        if os.path.isfile(package):
            os.remove(package)


def _stands(entry, refused=()):
    """Does Kodi have it already, this version or a newer one? (From a start that was cut off, or Kodi's own updates were quicker.)
    refused: the older Kodi's own copies. Whatever their number says, they are not it."""
    version, on = _here(entry['id'])
    return bool(version) and (on or entry['id'] not in refused) and not povil_place.newer(entry['version'], version)


def _switch_on(entry, monitor):
    """Kodi has seen it lying there. Off and on again tells everybody that it is here: the television part of Kodi begins with that word."""
    for _ in range(120):
        if _stands(entry):
            break
        if monitor.waitForAbort(.5):
            return False
    for on in (False, True):
        if not kodi_command.may_switch(monitor):
            return False
        _ask('Addons.SetAddonEnabled', addonid=entry['id'], enabled=on)
    return _stands(entry) and _here(entry['id'])[1]


def _each(entries, what, monitor):
    """Does it with each of them. One that fails, and whatever needs it, stays out; the others come all the same.
    Returns (those it worked with, {the others: whether it was the thing itself and not the network})."""
    good, out = [], {}
    for entry in entries:
        if monitor.abortRequested():
            return [], {}
        missing = [need for need in entry['needs'] if need in out]
        try:
            if missing:
                raise ValueError('it needs %s' % missing)
            what(entry)
            good.append(entry)
        except Exception as error:
            out[entry['id']] = any(out[need] for need in missing) if missing else isinstance(error, ValueError)
            say('%s does not come this time: %s: %s' % (entry['id'], type(error).__name__, error), xbmc.LOGWARNING)
    return good, out


def run(monitor, at_rest):
    """at_rest(): waits for the home with nothing over it; False when that did not come."""
    names = lacking()
    if not names or not at_rest():
        return
    folder = os.path.join(CONFIG.PLUGIN_DATA, 'ota-packages')
    os.makedirs(folder, exist_ok=True)
    say('stayed behind, made for another Kodi: %s' % names)
    listed = offered(folder, names)
    done = _read(NOTE)
    refused = [name for name in _refused() if not _begun(done, name)]
    ready, out = _each([listed[name] for name in with_needs(names, listed)], lambda entry: _stands(entry, refused) or _stage(entry, folder), monitor)
    if monitor.abortRequested() or not at_rest():       # (somebody may have begun a film meanwhile: the next start finds them ready)
        return
    done.update({name: _begun(done, name) + 1 for name in dict.fromkeys(names + [entry['id'] for entry in ready]) if out.get(name, True)})
    _keep(done)                                         # before anything changes its place: the next start has to know what was begun
    if not ready:
        return
    there = [entry['id'] for entry in ready if _stands(entry) and _here(entry['id'])[1]]
    ready, _ = _each(ready, lambda entry: _stands(entry, refused) or staged.activate_prepared(CONFIG.ADDONS, entry['id'], entry['version'], entry['sha256']), monitor)
    xbmc.executebuiltin('UpdateLocalAddons')
    came = [entry['id'] for entry in ready if entry['id'] in there or _switch_on(entry, monitor)]
    say('came: %s' % ['%s %s' % (entry['id'], entry['version']) for entry in ready if entry['id'] in came])
    done.update({name: 'here' for name in came})
    _keep(done)
    if any(name.startswith('pvr.') for name in came):
        for _ in range(60):
            if xbmc.getCondVisibility('PVR.HasTVChannels | PVR.HasRadioChannels'):
                return xbmcgui.Dialog().notification(CONFIG.ADDONTITLE, CAME, CONFIG.ADDON_ICON, 5000, False)
            if monitor.waitForAbort(1):
                return
