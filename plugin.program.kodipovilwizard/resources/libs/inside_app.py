# -*- coding: utf-8 -*-
"""The first start of the Kodi 22 app that carries the build inside (tools/kodi22/build_inside.py).

Everything stands in its place before this runs: the add-ons, the skin, the language, the choices. What is left takes a
moment and needs no network and no second start. Somebody new gets the few files that an add-on cannot carry as its
defaults. Whoever comes from Kodi 21 keeps everything; what is put right is what the move itself would have changed."""
import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile

import xbmc
import xbmcvfs

from resources.libs import kodi_command
from resources.libs import own_folder
from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

RECEIPT = 'kodipovil.inside'
REMEMBERED = 'kodi21_settings.json'
_settled = False                # this very start changed texts that Kodi has already read
# carried by the add-ons as their own defaults, by Kodi as its, or of a skin that is fetched when it is chosen
ELSEWHERE = ('guisettings.xml', 'advancedsettings.xml', 'favourites.xml', 'config_policy.json', 'addon_data/skin.',
             'addon_data/plugin.video.pov/',        # (its databases, with the build's shortcuts in them: inside_dress.READY)
             'addon_data/script.fentastic.helper/', 'addon_data/plugin.video.otaku/',
             'addon_data/service.subtitles.kodipovilai/widget_baselines/')
ENGLISH = 'resource.language.en_gb'
GONE = 'kodipovil.skin-gone'        # the skin that the app took out of Kodi 21's folder, until it is back
_IN_APP = re.compile(r'special://xbmc/addons/([A-Za-z0-9_.\-]+)/')
KEPT_TEXTS = ('favourites.xml', 'addon_data/plugin.program.orderfavourites-hebrew/favourites_state.json')


def say(text, level=xbmc.LOGINFO):
    logging.log('[Inside] ' + text, level=level)


def _read(path):
    try:
        with open(path, encoding='utf-8') as source:
            return source.read()
    except (OSError, ValueError):       # (ValueError: not a text at all)
        return ''


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.povil-tmp', 'wb') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(path + '.povil-tmp', path)


def _profiles(master=None):
    """The folders of all the profiles, the first one's first."""
    master = master or xbmcvfs.translatePath('special://masterprofile/')
    more = os.path.join(master, 'profiles')
    return [master] + [os.path.join(more, n) for n in (os.listdir(more) if os.path.isdir(more) else ())
                       if os.path.isdir(os.path.join(more, n))]


def welcome(mark):
    """Somebody new: the remote's keys, and the Wizard's own notes about the build it is."""
    pack = povil_place.addon(CONFIG.ADDON_ID, 'resources', 'bootstrap', 'config.zip')
    made = []
    with zipfile.ZipFile(pack) as archive:
        for name in archive.namelist():
            path = os.path.join(CONFIG.USERDATA, *name.split('/'))
            if name.endswith('/') or name.startswith(ELSEWHERE) or os.path.exists(path):
                continue
            if name.startswith('addon_data/') and name.endswith('/settings.xml'):
                continue
            _write(path, archive.read(name))
            made.append(name)
    if any(name.startswith('keymaps/') for name in made):
        xbmc.executebuiltin('Action(reloadkeymaps)')
    version = CONFIG.BUILDVERSION_DEFAULT
    for key, value in (('buildname', CONFIG.BUILDNAME_DEFAULT), ('installed', 'true'), ('buildversion', version),
                       ('latestversion', version), ('extract', '100'), ('errors', '0'), ('config_applied_version', mark['config']),
                       ('build_skin_switch_notifcation_dismiss', 'true'), ('fresh_build_auto_install_done', version),
                       # the news up to this app are no news to somebody new
                       ('noteid', str(mark.get('notice') or '')), ('notedismiss', 'true')):
        CONFIG.set_setting(key, value)
    CONFIG.BUILDNAME, CONFIG.BUILDVERSION, CONFIG.BUILDLATEST, CONFIG.INSTALLED = CONFIG.BUILDNAME_DEFAULT, version, version, 'true'
    CONFIG.NOTEID, CONFIG.NOTEDISMISS = str(mark.get('notice') or ''), 'true'
    _write(os.path.join(CONFIG.USERDATA, 'kodipovil.provisioned'), b'1')
    xbmc.executebuiltin('Skin.SetBool(PovilNew)')       # Onyx greets somebody new in other words
    say('welcome: %s' % ', '.join(made))


def _same(a, b):
    """Two writings of one value: a list's marks differ between Kodi's files, True is true."""
    def plain(value):
        if isinstance(value, (list, tuple)):
            value = '|'.join(str(v) for v in value)
        return [part.strip().lower() for part in re.split(r'[|,]', str(value))]
    return plain(a) == plain(b)


def _of_the_build():
    """The settings that the build chose: {id: value}."""
    with zipfile.ZipFile(povil_place.addon(CONFIG.ADDON_ID, 'resources', 'bootstrap', 'config.zip')) as archive:
        return {node.get('id'): node.text or '' for node in ET.fromstring(archive.read('guisettings.xml')).iter('setting')
                if node.get('default') != 'true' and not node.get('id').startswith('services.')}


def remember():
    """Kodi 21, at the end of the Wizard's start: what the build's settings are set to on this device, for the day it moves.
    The app cannot find out by itself: Kodi 22 writes the settings anew before any add-on runs, and then a choice that
    equals the app's default looks the same as one never made."""
    if xbmc.getInfoLabel('System.BuildVersion').split('.')[0] != '21':
        return 0
    has = {}
    for ident in _of_the_build():
        answer = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
                                                            'params': {'setting': ident}})))
        if 'value' in (answer.get('result') or {}):
            has[ident] = answer['result']['value']
    path = os.path.join(CONFIG.USERDATA, 'addon_data', CONFIG.ADDON_ID, REMEMBERED)
    text = json.dumps(has, sort_keys=True, ensure_ascii=False)
    if has and text != _read(path):
        _write(path, text.encode('utf-8'))
    return len(has)


def _at_default():
    """The settings that stand at this app's default now. Whatever stands elsewhere came through the move as it was, and may be
    newer than the Wizard's list (somebody who changed it on their last evening with Kodi 21)."""
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettings',
                                                        'params': {'level': 'expert'}})))
    return {s['id'] for s in (answer.get('result') or {}).get('settings') or () if s.get('value') == s.get('default')}


def keep_settings(mark):
    """The build's choices are this app's defaults, and a setting that stood at Kodi 21's own default follows the default.
    Whoever had chosen Kodi's own there (English, another skin) keeps it. Returns how many were put back."""
    try:
        had = json.loads(_read(os.path.join(CONFIG.USERDATA, 'addon_data', CONFIG.ADDON_ID, REMEMBERED)))
    except ValueError:
        return 0                # an older Wizard moved: Kodi kept every choice but these, and they are the build's now
    root, own, moved = ET.Element('settings'), mark.get('kodi') or {}, _at_default()
    for ident, value in had.items():
        if ident != 'general.addonupdates' and ident in moved and own.get(ident, '') != '' and _same(value, own[ident]):
            ET.SubElement(root, 'setting', id=ident).text = own[ident]
    from resources.libs import fresh_install
    changed, refused = fresh_install.apply_live_settings(root) or (0, [])
    if refused:
        say('settings that stay with the build: %s' % refused, xbmc.LOGWARNING)
    skin = had.get('lookandfeel.skin')
    if skin and skin == own.get('lookandfeel.skin') and skin != xbmc.getSkinDir() and 'lookandfeel.skin' in moved:
        from resources.libs import build_skin
        changed += bool(build_skin.activate(skin))
    return changed


def settle_kept(coming=None):
    """Shortcuts that point at an add-on's folder point at the app's: the old copies leave. Returns how many files changed.
    coming: a first profile that Kodi has not read yet (moving_talk.py)."""
    global _settled
    count = 0
    for folder in _profiles(coming):
        for name in KEPT_TEXTS:
            path = os.path.join(folder, *name.split('/'))
            text = _read(path)
            new = povil_place.settle(text)
            if new != text:
                if not os.path.exists(path + '.kodi21'):        # as it came, should anybody ever need it
                    shutil.copyfile(path, path + '.kodi21')
                _write(path, new.encode('utf-8'))
                count += 1
    _settled = _settled or bool(count and not coming)
    return count


def settle_addons():
    """The parts of the build that stay out of the app, in the folder of somebody who comes from Kodi 21: their texts point
    into the app, and the build's Estuary stands before the newer one of Kodi 22. Returns the ones that changed."""
    from resources.libs import inside_dress
    from resources.libs.live_update import ESTUARY, OURS, PARTS
    changed = []
    for ident in sorted({ident for part in PARTS.values() for some in part for ident in some} | {'plugin.video.umbrella', 'context.otaku'}):
        folder = os.path.join(CONFIG.ADDONS, ident)
        if not os.path.isfile(os.path.join(folder, 'addon.xml')) or ident in povil_place.bundle().get('addons', {}):
            continue
        count = inside_dress.addresses(folder, ident, povil_place.settle, False)
        if ident == ESTUARY:
            count += inside_dress.stand_before(folder, OURS)
        if count:
            changed.append(ident)
    if ESTUARY in changed:
        kodi_command.finish('UpdateLocalAddons')
        if xbmc.getSkinDir() == ESTUARY:
            xbmc.executebuiltin('ReloadSkin()')
    return changed


def overtaken():
    """The build's add-ons in the viewer's folder that are older than the app's: Kodi does not look at them any more."""
    found = []
    for ident, own in povil_place.bundle().get('addons', {}).items():
        folder = os.path.join(CONFIG.ADDONS, ident)
        theirs = povil_place.version(folder)
        if theirs and povil_place.newer(own, theirs):
            found.append((ident, folder))
    return found


def came_newer():
    """The build's add-ons that came along from Kodi 21 and are newer than the app's: those run, and nothing had told them that they are in
    the app (POV looked for a module of the Wizard's in the app's older one; a viewer, 1 Jan 2027). Returns the ones that know it now."""
    from resources.libs import live_update
    told = []
    for ident, own in povil_place.bundle().get('addons', {}).items():
        folder = os.path.join(CONFIG.ADDONS, ident)
        theirs = povil_place.version(folder)
        mark = os.path.join(folder, 'povil-live.txt')
        if theirs and povil_place.newer(theirs, own) and ident not in live_update.PINS and not os.path.exists(mark):
            try:
                live_update.dress(folder, ident)
                told.append(ident)
            except Exception as error:          # (the mark is the first thing it writes: the next start tries again)
                say('%s: %s: %s' % (ident, type(error).__name__, error), xbmc.LOGWARNING)
                if os.path.exists(mark):
                    os.remove(mark)
    return told


def own_lines():
    """The app's own lines in Kodi's advanced settings. On Android another number for the door than the build of Kodi 21 has (inside_dress.py),
    unless the viewer lets other devices in (Kodi's settings, "remote control"): those look for the usual one. And everywhere pictures of
    Kodi's usual size, which apps 7 to 10 were built without. Kodi reads both when it starts. True when something changed."""
    from resources.libs import inside_dress
    path = xbmcvfs.translatePath('special://xbmc/system/advancedsettings.xml')
    text = new = _read(path)
    if xbmc.getCondVisibility('System.Platform.Android'):
        others = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
                                                            'params': {'setting': 'services.esallinterfaces'}})))['result']['value']
        new = inside_dress.door(text, inside_dress.KODIS_DOOR if others else inside_dress.OWN_DOOR)
    new = inside_dress.pictures(new)
    if not new or new == text:
        return False
    _write(path, new.encode('utf-8'))
    say("Kodi's advanced settings have the app's own lines now, they count from the next start on")
    return True


def tidy():
    """Those copies leave, once no shortcut that Kodi holds shows a picture out of them: that is at the start after the texts
    were settled, since Kodi reads its shortcuts only when it starts."""
    try:
        own_lines()
    except Exception as error:
        say("the app's lines in Kodi's advanced settings: %s: %s" % (type(error).__name__, error), xbmc.LOGWARNING)
    try:
        if os.name == 'nt':
            own_folder.mend()
        told = came_newer()
        if told:
            say('newer than the app, and they know now that they are in it: %s' % ', '.join(told))
    except Exception as error:
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
    if _settled or xbmc.Monitor().waitForAbort(60) or not overtaken():      # (the first minute belongs to the home)
        return []
    if settle_kept():
        return []
    old = overtaken()
    for ident, folder in old:
        away = os.path.join(CONFIG.ADDONS, 'temp', 'povil-old-' + ident)
        shutil.rmtree(away, ignore_errors=True)
        try:
            os.makedirs(os.path.dirname(away), exist_ok=True)
            os.replace(folder, away)            # at once, and only then the long deleting
        except OSError as error:
            say('%s stays for now: %s' % (ident, error), xbmc.LOGWARNING)
            continue
        shutil.rmtree(away, ignore_errors=True)
    say('older copies that left: %s' % ', '.join(ident for ident, _ in old))
    return [ident for ident, _ in old]


def switch_on(mark):
    """An add-on that is updated by its own maker is not one of Kodi's system add-ons, so Kodi finds it switched off.
    False when somebody is leaving the profile: the next time it is entered this is done from the beginning."""
    for ident in mark.get('switch_on') or ():
        if not kodi_command.may_switch():
            return False
        xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
                                        'params': {'addonid': ident, 'enabled': True}}))
    return True


def give_back():
    """Kodi 21, in whose folder the app of Kodi 22 was open once (own_folder.py; it left its receipt there). What the app carries left that
    folder: the Wizard brings those add-ons again by itself (ModularUpdater.heal_missing_addons), and the skin in skin_back(). Here the
    texts that point into the app point at this folder again, and what the app had dressed for itself goes back to what it was.
    Returns whether there was anything."""
    from resources.libs import inside_dress, patch_engine
    from resources.libs.live_update import ESTUARY, OURS, PARTS
    master = xbmcvfs.translatePath('special://masterprofile/')
    receipt = os.path.join(CONFIG.USERDATA, RECEIPT)            # (every profile has its own, and its own settings)
    if povil_place.inside() or not os.path.isfile(receipt):
        return False
    kodis = xbmcvfs.translatePath('special://xbmc/addons/')

    def back(text):
        return _IN_APP.sub(lambda found: found.group(0) if os.path.isdir(os.path.join(kodis, found.group(1))) else povil_place.HOME + found.group(1) + '/', text)
    count = 0
    for folder in _profiles(master):
        for name in KEPT_TEXTS:
            path = os.path.join(folder, *name.split('/'))
            text = _read(path)
            if back(text) != text:
                _write(path, back(text).encode('utf-8'))
                count += 1
    dressed = {entry.get('addon_id') for entry in patch_engine.PatchEngine()._raw_config} | {ident for ident in os.listdir(CONFIG.ADDONS) if ident.startswith('skin.')}
    dressed |= {ident for part in PARTS.values() for some in part for ident in some} | {'plugin.video.umbrella', 'context.otaku'}
    for ident in os.listdir(CONFIG.ADDONS):
        folder = os.path.join(CONFIG.ADDONS, ident)
        live = os.path.join(folder, 'povil-live.txt')
        if not os.path.isfile(os.path.join(folder, 'addon.xml')):
            continue
        if ident in dressed or os.path.exists(live):
            try:
                count += inside_dress.give_back(folder, back, patch_engine.home_hook)
            except (OSError, ValueError) as error:          # (one file of one add-on; the rest matters as much)
                say('%s: %s' % (ident, error), xbmc.LOGWARNING)
        if ident == ESTUARY:
            count += inside_dress.stand_aside(folder, OURS)
        if os.path.exists(live):
            os.remove(live)
    settings = _settings_back(os.path.getmtime(receipt))
    os.remove(receipt)
    say('the app of Kodi 22 was open on this folder: %d files point here again, %d settings are back' % (count, settings))
    return True


def _settings_back(since):
    """Kodi writes "default" beside a setting that stands at its default, and the next Kodi goes by that word and not by the value. The app's
    defaults are the build's choices: after the app was here, Kodi 21 had them all at its own (English, Estuary). Back to what the Wizard
    last noted in Kodi 21; where it has noted anew since, to the build's. Returns how many."""
    from resources.libs import build_skin, fresh_install
    path, had = os.path.join(CONFIG.USERDATA, 'addon_data', CONFIG.ADDON_ID, REMEMBERED), {}
    if os.path.isfile(path) and os.path.getmtime(path) < since:
        try:
            had = json.loads(_read(path))
        except ValueError:
            pass
    was = had or {ident: value for ident, value in _of_the_build().items() if not ident.startswith(('videoscreen.', 'audiooutput.', 'pictures.'))}
    root, at_default = ET.Element('settings'), _at_default()
    for ident, value in was.items():
        if ident in at_default:
            ET.SubElement(root, 'setting', id=ident).text = '|'.join(map(str, value)) if isinstance(value, list) else str(value)
    changed, refused = fresh_install.apply_live_settings(root) or (0, [])
    if refused:
        say('settings that stay as they are: %s' % refused, xbmc.LOGWARNING)
    skin, now = was.get('lookandfeel.skin'), xbmc.getSkinDir()
    if skin in build_skin.SKINS and skin != now and (had or now == build_skin.ESTUARY):
        _write(os.path.join(CONFIG.USERDATA, GONE), skin.encode('utf-8'))
    if changed:
        build_skin.persist_live_settings()
    return changed


def _language_back(came):
    """Kodi started without its language, which was gone, and speaks English. The setting names the right one already, and Kodi
    loads a language only when the setting changes. came: what this start has brought back. (Only then: what Kodi answers about the
    language it speaks is no answer for some of them, American English for one.)"""
    from resources.libs import build_skin
    if not came:
        return False
    setting = lambda method, **more: build_skin.rpc('Settings.' + method, dict(setting='locale.language', **more))
    wanted = setting('GetSettingValue')['value']
    if (wanted not in came or wanted.split('.')[-1][:2] == xbmc.getLanguage(xbmc.ISO_639_1)
            or not os.path.isdir(os.path.join(CONFIG.ADDONS, wanted)) or not xbmc.getCondVisibility('System.HasAddon(%s)' % wanted)):
        return False
    setting('SetSettingValue', value=ENGLISH)
    try:
        setting('SetSettingValue', value=wanted)
    except RuntimeError:                # (nobody is left in English)
        xbmc.Monitor().waitForAbort(2)
        setting('SetSettingValue', value=wanted)
    return True


def skin_back(updater):
    """The language and the skin that left with them, once the rest is here again and while nobody does anything else.
    Returns whether the skin is back."""
    path = os.path.join(CONFIG.USERDATA, GONE)
    skin = _read(path)
    if not xbmc.getCondVisibility('Window.IsActive(home) + !Player.HasMedia'):
        return False
    from resources.libs import build_skin
    if _language_back(getattr(updater, 'brought', ())):
        say('the language is back')
    if not skin:
        return False
    if not os.path.isdir(os.path.join(CONFIG.ADDONS, skin)):
        entry = ((getattr(updater, '_manifest', None) or {}).get('addons') or {}).get(skin)
        if entry:
            updater.execute_updates([entry])
    if not os.path.isdir(os.path.join(CONFIG.ADDONS, skin)):
        return False                                        # (no network: at the next start)
    monitor = xbmc.Monitor()
    for _ in range(60):                                     # (Kodi looks at its add-ons in its own time)
        if xbmc.getCondVisibility('System.HasAddon(%s)' % skin) or monitor.waitForAbort(.2):
            break
    back = xbmc.getSkinDir() not in (skin, 'skin.estuary') or build_skin.activate(skin)         # (somebody has chosen another one since)
    if back:
        os.remove(path)
    return back


def run():
    """Called first of all by the Wizard's service, in every profile. Returns whether this is the app with the build inside."""
    mark = povil_place.bundle()
    if not mark:
        return False
    try:
        receipt = os.path.join(CONFIG.USERDATA, RECEIPT)
        before = _read(receipt)
        if before == mark['build']:
            return True
        master = os.path.realpath(CONFIG.USERDATA) == os.path.realpath(xbmcvfs.translatePath('special://masterprofile/'))
        provisioned = os.path.isfile(os.path.join(CONFIG.USERDATA, 'kodipovil.provisioned')) or bool(CONFIG.get_setting('buildname'))
        waiting = os.path.join(CONFIG.USERDATA, 'kodipovil.modular_install_started')
        if os.path.isfile(waiting):             # an installation of Kodi 21 that never came to its end: it is all here now
            os.remove(waiting)
            provisioned = False
        if provisioned and not before:
            say('from Kodi 21: %s settings put back to what they were' % keep_settings(mark))
        elif master and not provisioned:
            welcome(mark)
        if provisioned:
            say('texts that point into the app now: %s, %s' % (settle_kept(), settle_addons()))
        if not switch_on(mark):
            return True
        _write(receipt, mark['build'].encode('utf-8'))
        say('%s is ready (%s)' % (mark['build'], 'here before: %s' % (before or 'Kodi 21') if provisioned else 'new'))
    except Exception as error:                  # the next start tries again; Kodi itself is whole without it
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
    return True
