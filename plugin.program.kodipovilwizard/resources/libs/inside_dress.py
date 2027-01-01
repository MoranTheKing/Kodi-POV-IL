# -*- coding: utf-8 -*-
"""What an add-on needs for its life with the Kodi 22 app that carries the build inside.

Files only, nothing of Kodi: tools/kodi22/build_inside.py does this to every add-on it puts into the app, live_update.py
to every update before it goes to the viewer's folder, so both copies behave the same."""
import os
import re
import xml.etree.ElementTree as ET
import zipfile

READ_BY_KODI = ('.xml', '.json')
# Where programs talk to Kodi: everybody's number, and this app's own on Android. The build of Kodi 21 lives on behind the app there, and
# whoever of the two came second greeted the viewer with "שרת תקשורת מרוחקת: הפעלה נכשלה" (the owner's phone, 29 Dec 2026).
KODIS_DOOR, OWN_DOOR = 9090, 9022


def _files(folder, endings):
    for here, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for name in names:
            if name.endswith(endings):
                yield os.path.join(here, name)


def _rewrite(path, change):
    with open(path, 'rb') as source:
        old = source.read()
    new = change(old)
    if new == old:
        return 0
    with open(path + '.povil-tmp', 'wb') as out:
        out.write(new)
    os.replace(path + '.povil-tmp', path)
    return 1


def addresses(folder, ident, settle, in_app):
    """The texts Kodi reads by itself name an add-on's folder in full: the app's for whatever the app carries. The add-on's
    own folder too, unless this copy is on its way to the viewer's folder. Returns how many files changed."""
    def change(raw):
        if b'special://home/addons/' not in raw:
            return raw
        return settle(raw.decode('utf-8'), None if in_app else ident).encode('utf-8')
    return sum(_rewrite(path, change) for path in _files(folder, READ_BY_KODI))


def stand_before(folder, mark):
    """An add-on of the build that Kodi has a newer one of: `mark` before its version makes it the one Kodi takes."""
    def change(raw):
        return re.sub(rb'(<addon\b[^>]*?\bversion=")(?!%s)' % re.escape(mark.encode()), lambda m: m.group(1) + mark.encode(), raw, count=1, flags=re.S)
    return _rewrite(os.path.join(folder, 'addon.xml'), change)


def stand_aside(folder, mark):
    """The same add-on in a Kodi that has no newer one: its own number again, or no update of the build's would ever reach it."""
    def change(raw):
        return re.sub(rb'(<addon\b[^>]*?\bversion=")%s(?=\d+\.\d+\.\d+")' % re.escape(mark.encode()), rb'\1', raw, count=1, flags=re.S)
    return _rewrite(os.path.join(folder, 'addon.xml'), change)


def give_back(folder, settle, hooks):
    """What the app did to a copy in the viewer's folder (addresses above, patch_engine.app_hook), undone: that folder is Kodi 21's."""
    def change(way):
        return lambda raw: way(raw.decode('utf-8')).encode('utf-8') if b'special://xbmc/addons/' in raw or b'povil-live.txt' in raw else raw
    return sum(_rewrite(path, change(settle)) for path in _files(folder, READ_BY_KODI)) + sum(_rewrite(path, change(hooks)) for path in _files(folder, ('.py',)))


def hooks_here(folder, hooks):
    """An add-on that comes along from the build of Kodi 21 asks the app's own Wizard from its first start on (patch_engine.app_hook), not the
    Wizard that stood beside it there: Umbrella's service fell over it in the first start after a move, with Kodi's message on the screen."""
    return sum(_rewrite(path, lambda raw: hooks(raw.decode('utf-8', 'surrogateescape')).encode('utf-8', 'surrogateescape') if b'special://home/addons/plugin.program.kodipovilwizard/' in raw else raw)
               for path in _files(folder, ('.py',)))


def own_python(folder, ident):
    """Somebody else's add-on that opens its own files by their full address, in the app's copy of it: written out,
    put together from its id ('special://home/addons/%s/...', '...addons/' + ADDON_ID), or written backwards, as POV does
    ('vop.oediv.nigulp/snodda/emoh//:laiceps'[::-1]): apps 7 to 9 went out without that, and no window of POV's opened."""
    own = re.compile(rb'special://home/addons/(?=%s(?![A-Za-z0-9_.\-])|%%s|\{|["\'])' % re.escape(ident.encode()))
    backwards = re.compile(rb'(?<![A-Za-z0-9_.\-])(%s/snodda/)emoh(//:laiceps)' % re.escape(ident[::-1].encode()))
    return sum(_rewrite(path, lambda raw: backwards.sub(rb'\1cmbx\2', own.sub(b'special://xbmc/addons/', raw))) for path in _files(folder, ('.py',)))


def door(text, number):
    """Kodi's advanced settings with this number for the door at which programs talk to Kodi. '' when the text is none of them."""
    try:
        if ET.fromstring(text).tag != 'advancedsettings':
            return ''
    except ET.ParseError:
        return ''
    own = '<jsonrpc><tcpport>%d</tcpport></jsonrpc>' % number
    if re.search(r'<jsonrpc>\s*<tcpport>\d+</tcpport>\s*</jsonrpc>', text):
        return re.sub(r'<jsonrpc>\s*<tcpport>\d+</tcpport>\s*</jsonrpc>', own, text)
    return text.replace('</advancedsettings>', '\t%s\n</advancedsettings>' % own) if '<jsonrpc' not in text else text


def pictures(text):
    """Kodi's advanced settings with pictures of Kodi's usual size and not of their own, as MoranSubs settles it in the viewer's own file
    (kodi_32bit_artwork.py). In the app the build's 9999 stands in Kodi's file, and there nobody had looked."""
    return re.sub(r'(?s)<!--.*?-->|(<imageres>\s*)9999(?=\s*</imageres>)', lambda m: m.group(1) + '720' if m.group(1) else m.group(0), text)   # (the build's remark beside it has the same words)


def first_settings(folder, ident, pack):
    """The build's first settings for an add-on (the config pack) as that add-on's own defaults: right from its first moment,
    with no file to be written before its service looks. Returns how many defaults changed."""
    path = os.path.join(folder, 'resources', 'settings.xml')
    try:
        with zipfile.ZipFile(pack) as archive:
            chosen = archive.read('addon_data/%s/settings.xml' % ident)
        with open(path, 'rb') as source:
            text = source.read().decode('utf-8')
    except (KeyError, OSError, zipfile.BadZipFile):
        return 0
    count = 0
    for node in ET.fromstring(chosen).iter('setting'):
        if node.get('default') == 'true' or not node.get('id'):
            continue
        value = (node.text or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        found = re.search(r'<setting\b[^>]*?\bid="%s"[^>]*>' % re.escape(node.get('id')), text)
        if not found:
            continue
        tag = found.group(0)
        if re.search(r'\sdefault="', tag):                  # the old way of writing settings
            new = re.sub(r'(\sdefault=")[^"]*', lambda m: m.group(1) + value.replace('"', '&quot;'), tag, count=1)
            changed = text[:found.start()] + new + text[found.end():]
        elif not tag.endswith('/>'):
            end = text.index('</setting>', found.end())
            body = re.sub(r'<default\s*/>|<default>.*?</default>', lambda m: '<default>%s</default>' % value,
                          text[found.end():end], count=1, flags=re.S)
            changed = text[:found.end()] + body + text[end:]
        else:
            continue
        count += changed != text
        text = changed
    if count:
        ET.fromstring(text.encode('utf-8'))
        _rewrite(path, lambda raw: text.encode('utf-8'))
    return count


POV = 'plugin.video.pov'
READY = '''

# WIZARD_POV_READY_DATABASES_v2
def _povil_ready():
	"""The Kodi 22 app: a new profile starts with databases that are there already, the build's shortcuts and views in them."""
	import os, shutil, time
	there, ready = translate_path(databases_path), translate_path('special://xbmc/addons/plugin.video.pov/resources/first/')
	if not os.path.isdir(ready): return
	# (each one that is missing: a single one that somebody else had laid first was taken for all of them, and the home's first row found no tables)
	missing = lambda: [n for n in sorted(os.listdir(ready)) if n.endswith('.db') and not os.path.exists(os.path.join(there, n))]
	if not missing(): return
	os.makedirs(there, exist_ok=True)
	lock = os.path.join(there, 'first.lock')
	try: os.mkdir(lock)
	except OSError:			# (the service and the home's first row start together: one of them does it)
		end = time.time() + 3
		while os.path.isdir(lock) and time.time() < end: time.sleep(0.02)
		if os.path.isdir(lock) and time.time() - os.path.getmtime(lock) > 60: os.rmdir(lock)	# (left by a Kodi that was ended in the middle)
		return
	try:
		for name in missing():
			shutil.copyfile(os.path.join(ready, name), os.path.join(there, name + '.new'))
			os.replace(os.path.join(there, name + '.new'), os.path.join(there, name))	# (whole, or not there)
	finally: os.rmdir(lock)

try: _povil_ready()
except Exception: pass
'''


def ready_databases(folder, ident):
    """POV takes its first databases ready-made out of the app (the builder puts them there: resources/first). Making ten
    of them one by one took five seconds of the first start, before the home could have its first row."""
    if ident != POV:
        return 0
    return _rewrite(os.path.join(folder, 'resources', 'lib', 'modules', 'kodi_utils.py'),
                    lambda raw: raw if b'WIZARD_POV_READY_DATABASES' in raw else raw.rstrip() + b'\n' + READY.encode('utf-8'))
