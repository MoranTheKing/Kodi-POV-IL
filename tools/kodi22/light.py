#!/usr/bin/env python3
"""What Kodi's own package brings along and nobody who watches films ever meets.

  light.py <Kodi's folder> --platform windows --over <inside>

Takes it out of the folder and lays over it what build_inside.py made. Every file costs time in the first start: Android
writes all of them out of the package one by one before anything can begin, and on Windows the installer writes them and the
virus scanner reads them. Of the 7,525 files of our Android package of 27 Dec 2026 1,328 were the texts of add-ons in seventy
languages, 870 the tools that build Python packages, 400 a picture library that was there twice, 194 the tests of a cipher
library. None of it is a feature: whatever a viewer can open, choose or switch on stays.

Used by build_inside.py (what we lay over Kodi's folder), by pack_apk.py (Kodi's own files in its Android package) and by the
Windows step of the workflow."""
import argparse
import re
import shutil
from pathlib import Path

# The build speaks Hebrew. English is what Kodi falls back to; Russian and Arabic for whoever changes Kodi's language here
# (the language itself is an add-on that Kodi fetches; only what the add-ons say in it is kept or not)
LANGUAGES = ('en_gb', 'he_il', 'ru_ru', 'ar_sa')
STRINGS = re.compile(r'^addons/[^/]+/(?:.+/)?language/resource\.language\.([\w@]+)/', re.I)
WEB_TEXTS = re.compile(r'^addons/webinterface\.default/(?:lang/_strings/(?!en|he)[^/]+$|lang/(?!_strings|en|he)[^/]+/|screenshots/)')

# Python's own library. It is another folder on every platform; the rest of the name is the same
LIBRARY = {'windows': 'system/Python/Lib/', 'android': 'python3.14/lib/python3.14/'}
TOOLS = re.compile(r'^(?:idlelib|turtledemo|tkinter|ensurepip|venv|pydoc_data|__phello__|test)/|^(?:turtle|antigravity|this|__hello__)\.py$|'
                   r'^ctypes/macholib/|\.rst$|^site-packages/(?:setuptools|pkg_resources|_distutils_hack|pip)/|'
                   r'^site-packages/(?:distutils-precedence\.pth|README\.txt)$|^site-packages/[^/]+\.(?:dist|egg)-info/|^site-packages/.+/SelfTest/')

# Asks whether Kodi itself has a newer version and sends the viewer to fetch it: this app has its own updates
ADDONS = ('service.xbmc.versioncheck',)
OTHERS = {   # drawing instructions and game controllers' buttons as the other platforms have them; a second picture library
    'windows': re.compile(r'^system/shaders/(?:GL|GLES)/|^addons/peripheral\.joystick/resources/buttonmaps/xml/'
                          r'(?:android|cocoa|darwinembedded|GCController|linux|sdl|udev)/'),
    'android': re.compile(r'^system/shaders/(?:GL/|[^/]+\.(?:hlsl|fx)$)|^addons/peripheral\.joystick/resources/buttonmaps/xml/'
                          r'(?:cocoa|darwinembedded|directinput|GCController|linux|sdl|udev|xinput)/|'
                          r'^addons/script\.module\.pil/(?:PIL|[^/]+\.egg-info|lib/EGG-INFO)/')}
FOR_WRITERS = re.compile(r'\.pyi$|/py\.typed$')     # what a program for writing Python reads
COMPILED = re.compile(r'(?:^|/)__pycache__/')       # by another setting of Python than the one Kodi runs with: never read
# After all this these have to be there, by whatever name Python takes them
NEEDED = {'windows': ('system/Python/Lib/os.py', 'system/Python/Lib/site-packages/PIL/Image.py', 'system/Python/Lib/site-packages/Cryptodome/Cipher/AES.py',
                      'system/shaders/guishader_default.hlsl'),
          'android': ('python3.14/lib/python3.14/os.py', 'addons/script.module.pil/lib/PIL/Image.py',
                      'python3.14/lib/python3.14/site-packages/Cryptodome/Cipher/AES.py', 'system/shaders/GLES/2.0/gles_shader.vert')}
ALWAYS = ('addons/skin.estuary/addon.xml', 'addons/skin.estuary/language/resource.language.en_gb/strings.po',
          'addons/webinterface.default/index.html', 'addons/peripheral.joystick/addon.xml', 'system/addon-manifest.xml')


def needless(name, platform):
    """name: a file's place in Kodi's folder, with /. platform: 'windows' or 'android'."""
    if name.startswith('addons/') and name.split('/')[1] in ADDONS:
        return True
    found = STRINGS.match(name)
    if found:
        return found.group(1).lower() not in LANGUAGES
    if any(p.search(name) for p in (WEB_TEXTS, OTHERS[platform], FOR_WRITERS, COMPILED)):
        return True
    library = LIBRARY[platform]
    return name.startswith(library) and bool(TOOLS.search(name[len(library):]))


ABOUT = re.compile(rb'[ \t]*<(summary|description|disclaimer|news)\s+lang(?:uage)?="([\w@]+)"\s*(?:/>|>.*?</\1>)[ \t]*(?:\r?\n)?', re.S)


def about(data):
    """An add-on's addon.xml without what it says of itself in the other languages: Kodi reads all these files in every start."""
    ours = lambda m: m.group(2).decode().lower() in LANGUAGES + ('en_us', 'en', 'he', 'ru', 'ar')
    kept = {m.group(1) for m in ABOUT.finditer(data) if ours(m)}
    return ABOUT.sub(lambda m: m.group(0) if ours(m) or m.group(1) not in kept else b'', data)


def manifest(text):
    """Kodi's list of its own add-ons (system/addon-manifest.xml) without those that are not there."""
    return re.sub(r'[ \t]*<addon\b[^>]*>(?:%s)</addon>[ \t]*\r?\n?' % '|'.join(map(re.escape, ADDONS)), '', text)


def complete(names, platform):
    """Stops the build when Kodi's next version has things in other places."""
    names = set(names)
    gone = [n for n in NEEDED[platform] + ALWAYS if n not in names and not (n.endswith('.py') and n + 'c' in names)]
    if gone:
        raise SystemExit('not in the app any more: %s' % gone)


def lighten(folder, platform):
    """Takes it all out of a folder. Returns how many files and bytes."""
    folder, files, size = Path(folder), 0, 0
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        if needless(path.relative_to(folder).as_posix(), platform):
            files, size = files + 1, size + path.stat().st_size
            path.unlink()
    for path in folder.glob('addons/*/addon.xml'):
        data = path.read_bytes()
        new = about(data)
        if new != data:
            size += len(data) - len(new)
            path.write_bytes(new)
    listed = folder / 'system/addon-manifest.xml'
    if listed.is_file():
        listed.write_bytes(manifest(listed.read_bytes().decode('utf-8')).encode('utf-8'))
    empty(folder)
    return files, size


def empty(folder):
    for path in sorted((p for p in Path(folder).rglob('*') if p.is_dir()), reverse=True):
        if not any(path.iterdir()):
            path.rmdir()


def lay(inside, folder):
    """What build_inside.py made over Kodi's folder. A script that comes compiled alone (x.pyc) takes the place of Kodi's x.py."""
    shutil.copytree(inside, folder, dirs_exist_ok=True)
    for path in Path(inside).rglob('*.pyc'):
        if path.parent.name != '__pycache__':
            (Path(folder) / path.relative_to(inside)).with_suffix('.py').unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder')
    parser.add_argument('--platform', required=True, choices=sorted(LIBRARY))
    parser.add_argument('--over', help='what build_inside.py made')
    given = parser.parse_args()
    out, saved = lighten(given.folder, given.platform)
    if given.over:
        lay(given.over, given.folder)
    left = [p.relative_to(given.folder).as_posix() for p in Path(given.folder).rglob('*') if p.is_file()]
    complete(left, given.platform)
    print('%s: %d files, %.1f MB that nobody needs went out; %d are left' % (given.folder, out, saved / 1e6, len(left)))
