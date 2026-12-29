#!/usr/bin/env python3
"""The whole build inside Kodi 22's own program folder: the first start opens Onyx in Hebrew, with nothing to download and
nothing to restart.

  build_inside.py <Kodi's folder> <packages> <out> --build 22.0-povil.1 --platform windows
  build_inside.py --fetch <packages> --platform android-armv7        (what the first line needs: checked, and only once)

<Kodi's folder> is an installed Kodi 22 for Windows, or the assets/ of its Android package. <out> gets addons/, system/ and
userdata/, and on Android python3.14/, to be laid over it (pack_apk.py for Android, light.py for Windows): both leave out
what light.py says nobody needs.

The build's add-ons are the very packages of the last release (manifest.json), other people's are those of bundle.json;
each is checked against its sha256. What is done to them here is what a viewer's Kodi 21 does at its first starts:
the build's hooks, the first settings, the addresses. For the lab: --tree <work tree> takes the build's own add-ons as they
are there, --installed <addons folder> takes other people's from a finished installation."""
import argparse
import hashlib
import importlib
import importlib.util
import io
import json
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
import types
import urllib.request
import warnings
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import first_lists  # noqa: E402  (what a new device's home shows in its first moment)
import light  # noqa: E402  (what of all this nobody needs)

WIZARD, SUBTITLES, SKIN = 'plugin.program.kodipovilwizard', 'service.subtitles.kodipovilai', 'skin.povil.onyx'
MEDIA, POV, YOUTUBE = 'plugin.program.orderfavourites-hebrew', 'plugin.video.pov', 'plugin.video.youtube'
OURS = (WIZARD, SUBTITLES, SKIN, MEDIA, 'plugin.program.autocompletion', 'script.module.autocompletion', 'repository.Fishenzon')
# Not in Kodi's list of system add-ons: an add-on of that list is updated from Kodi's own repository only, and this one has
# its maker's. The first start switches it on (inside_app.py).
FROM_ITS_MAKER = ('plugin.video.idanplus',)
CHANGED = (WIZARD, SUBTITLES, SKIN, MEDIA, POV, 'plugin.video.idanplus', YOUTUBE)
LEFT_OUT = ('genres.psd',)          # 6 MB of a drawing's source, nothing opens it
# Nothing of the build is ever hooked into these, and an update brings a whole new folder: they go in compiled, without the scripts
LIBRARIES = re.compile(r'(?:script\.module|metadata)\.')
NOT_A_DEFAULT = {'general.addonnotifications', 'videoscreen.resolution', 'pictures.displayresolution', 'audiooutput.config',
                 'system.playlistspath'}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wanted(platform):
    """{id: (version, address, sha256)} of every add-on that goes inside."""
    manifest = json.loads((ROOT / 'manifest.json').read_text('utf-8'))
    bundle = json.loads((HERE / 'bundle.json').read_text('utf-8'))
    take = {i: manifest['addons'][i] for i in OURS}
    take[POV] = manifest['pov_host_migration']
    for ident, entry in bundle['addons'].items():
        entry = entry.get(platform) if 'version' not in entry else entry
        if entry:
            take[ident] = entry
    return {i: (e['version'], e['zip'], e['sha256']) for i, e in take.items()}


def fetch(packages, platform):
    packages.mkdir(parents=True, exist_ok=True)
    for ident, (version, address, sha) in wanted(platform).items():
        path = packages / ('%s-%s.zip' % (ident, version))
        if not path.is_file():
            with urllib.request.urlopen(urllib.request.Request(address, headers={'User-Agent': 'kodi-build'}), timeout=60) as answer:
                data = answer.read(80 * 1024 * 1024)
            if hashlib.sha256(data).hexdigest() != sha:
                raise SystemExit('%s %s is not the file that was checked' % (ident, version))
            path.write_bytes(data)


def unpack(package, sha, ident, addons):
    data = package.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit('%s is not the file that was checked' % package.name)
    with zipfile.ZipFile(package) as archive:
        for name in archive.namelist():
            if not name.startswith(ident + '/') or '..' in name.split('/') or '\\' in name:
                raise SystemExit('%s: unexpected %s' % (package.name, name))
        archive.extractall(addons)


def collect(args, addons):
    skip = shutil.ignore_patterns('__pycache__', '*.pyc', '.git*')
    for ident, (version, _, sha) in wanted(args.platform).items():
        ours = args.tree and Path(args.tree) / ident
        package = Path(args.packages) / ('%s-%s.zip' % (ident, version))
        theirs = args.installed and not package.is_file() and Path(args.installed) / ident
        if (Path(args.kodi) / 'addons' / ident).is_dir():
            print('Kodi brings its own', ident)
        elif ours and ours.is_dir():
            shutil.copytree(ours, addons / ident, ignore=skip)
        elif theirs and theirs.is_dir():
            shutil.copytree(theirs, addons / ident, ignore=skip)
        else:
            unpack(package, sha, ident, addons)
    for path in addons.rglob('*'):
        if path.name in LEFT_OUT:
            path.unlink()


def hooks(addons, profile):
    """The build's hooks in other people's add-ons, as every start of the build puts them in: the Wizard's, then MoranSubs'."""
    audit = load(ROOT / '.github/scripts/moransubs_host_audit.py', 'povil_host_audit')
    audit.stub_kodi(addons.parent, profile, POV)
    logger = types.SimpleNamespace(log=lambda *a, **k: None)
    sys.modules['resources.libs.common'] = types.SimpleNamespace(logging=logger)
    engine = load(addons / WIZARD / 'resources/libs/patch_engine.py', 'povil_engine')
    engine._place()._bundle = {'addons': {}}            # hooks for the app: they look for the Wizard in both places
    engine.STAGED.update({i: str(addons / i) for i in (POV, 'plugin.video.idanplus', 'plugin.video.youtube', 'script.xbmc.unpausejumpback')})
    config = runpy.run_path(str(addons / WIZARD / 'resources/libs/patches/patches_config.py'))['PATCH_CONFIG']
    runner = engine.PatchEngine([p for p in config if (p.get('addon_id') or POV) in engine.STAGED])
    stats = runner.run()
    bad = {k: v for k, v in stats.items() if v and k in ('failed', 'missing', 'anchor_missing', 'malformed', 'legacy_host_deferred')}
    if bad or stats['applied'] + stats['upgraded'] < 80:
        raise SystemExit('hooks that do not fit: %s' % stats)
    del sys.modules['resources.libs.common']
    sys.path.insert(0, str(addons / SUBTITLES))
    said = {}
    for host in (POV, 'plugin.video.idanplus'):
        for module, function in audit.HOSTS[host]:
            said[module] = str(getattr(importlib.import_module('resources.lib.' + module), function)())
            if not all(part in audit.DONE for part in audit._parts(said[module])):
                raise SystemExit('%s: %s' % (module, said[module]))
    sys.path.remove(str(addons / SUBTITLES))
    return stats, said


def versioned(folder):
    """One step above the same release in a viewer's folder: whoever comes from Kodi 21 gets the app's copy."""
    path = folder / 'addon.xml'
    data = path.read_bytes()
    new, count = re.subn(rb'(<addon\b[^>]*?\sversion=["\'])([^"\']+)', lambda m: m.group(1) + m.group(2) + b'.1', data, count=1, flags=re.S)
    if count != 1:
        raise SystemExit('no version in ' + str(path))
    path.write_bytes(new)


def kodi_defaults(kodi, out, pack, where):
    """The build's choices among Kodi's own settings as Kodi's defaults. Returns {setting: what Kodi itself has}."""
    wants = {}
    for node in ET.fromstring(pack.read('guisettings.xml')).iter('setting'):
        ident = node.get('id')
        if node.get('default') != 'true' and not ident.startswith('services.') and ident not in NOT_A_DEFAULT:
            wants[ident] = node.text or ''
    wants['general.addonupdates'] = '2'         # not in the first minute: quiet_updates.py switches it on
    if where == 'windows':
        # Kodi listens for other computers' folders, and Windows asks about its firewall over the very first home. Whoever browses
        # the network for a folder switches it on where it always was: Settings, Services, SMB client.
        wants['services.wsdiscovery'] = 'false'
    text, was = (kodi / 'system/settings/settings.xml').read_text('utf-8'), {}
    for ident, value in wants.items():
        found = re.search(r'<setting id="%s"[^>]*>.*?</setting>' % re.escape(ident), text, re.S)
        default = found and re.search(r'<default>(.*?)</default>|<default\s*/>', found.group(0), re.S)
        if not default or (default.group(1) or '') == value:
            continue
        if ident == 'videoplayer.seeksteps':
            value = value.replace('|', ',')
        body = found.group(0)
        body = body[:default.start()] + '<default>%s</default>' % value.replace('&', '&amp;') + body[default.end():]
        text = text[:found.start()] + body + text[found.end():]
        was[ident] = default.group(1) or ''
    ET.fromstring(text.encode('utf-8'))
    (out / 'system/settings').mkdir(parents=True, exist_ok=True)
    (out / 'system/settings/settings.xml').write_bytes(text.encode('utf-8'))
    return was


def no_question_first(addons, dress):
    """YouTube asks "Setup Wizard?" once, at its first use: here that is the first trailer somebody opens from a film's window. Its own settings are
    what a viewer who says no is left with, so in a new app the question counts as asked. (The number is YouTube's: a newer one may ask again.)"""
    folder, asked = addons / YOUTUBE, io.BytesIO()
    code = (folder / 'resources/lib/youtube_plugin/kodion/settings/abstract_settings.py').read_text('utf-8')
    since = re.findall(r'^        run_required = (\d+)$', code, re.M)
    if len(since) != 1:
        raise SystemExit("YouTube's first question is asked in another way now")
    with zipfile.ZipFile(asked, 'w') as pack:
        pack.writestr('addon_data/%s/settings.xml' % YOUTUBE, '<settings version="2"><setting id="kodion.setup_wizard">false</setting>'
                      '<setting id="kodion.setup_wizard.forced_runs">%s</setting></settings>' % since[0])
    if dress.first_settings(str(folder), YOUTUBE, asked) != 2:
        raise SystemExit("YouTube's first question has other settings now")


def advanced_settings(pack, path, addons, platform, dress):
    """Kodi's advanced settings: the build's, the app's own door on Android, and the lines that the build writes while it runs. Kodi reads
    them only when it starts, so in a new app those came one start late, and its first film ended with "הניגון נכשל"."""
    text = pack.read('advancedsettings.xml').decode('utf-8')
    if platform != 'windows' and not (text := dress.door(text, dress.OWN_DOOR)):
        raise SystemExit("Kodi's advanced settings in the config pack cannot be read")
    path.write_bytes(text.encode('utf-8'))
    theirs = addons / SUBTITLES / 'resources/lib'
    said = [load(addons / WIZARD / 'resources/libs/stream_reconnect.py', 'povil_stream_reconnect').ensure(str(path)),
            load(theirs / 'kodi_playlist_timeout_patcher.py', 'povil_playlist_timeout').ensure_patched(str(path), str(path)),
            load(theirs / 'kodi_32bit_artwork.py', 'povil_artwork').ensure_build_default(str(path))]      # (pictures of Kodi's usual size, on every device)
    if set(said) != {'patched'}:
        raise SystemExit("the build's lines do not fit into Kodi's advanced settings: %s" % said)


def subtitles_on_every_box(kodi, out, libs):
    """Android: the cure for the streamers on which Kodi 22 draws no subtitles (the Wizard's mali_subtitles.py: a Mi Box S). Kodi reads these
    two files only when it starts, so in a new app the cure came one start late and asked to close Kodi. On any other device it decides nothing
    (but where somebody switched fronttobackrendering on in Kodi's advanced settings, and there it is one part in a hundred of the depth)."""
    mali = load(libs / 'mali_subtitles.py', 'povil_mali')
    folder = Path(*mali.FOLDER)
    (out / folder).mkdir(parents=True, exist_ok=True)
    for name in mali.FILES:
        shutil.copy2(kodi / folder / name, out / folder / name)
    said = mali.fix(str(out))
    if set(said.values()) != {'patched'}:
        raise SystemExit("Kodi draws its texts in another way now (mali_subtitles.py): %s" % said)


def compiled(kodi, out, where, python, inside):
    """Every script that is imported goes in compiled, Kodi's own library of Python too: Kodi's package has only the scripts."""
    alone = [light.LIBRARY[where].rstrip('/')] + ['addons/' + p.name for p in sorted((kodi / 'addons').iterdir()) if LIBRARIES.match(p.name)]
    for folder in alone:
        for path in (kodi / folder).rglob('*'):
            name = path.relative_to(kodi).as_posix()
            if path.is_file() and (path.suffix == '.py' or path.name == 'addon.xml') and not light.needless(name, where):
                (out / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, out / name)
    light.lighten(out, where)
    if not any((out / alone[0]).rglob('*.py')):
        raise SystemExit("Kodi's own library of Python is not in %s" % (kodi / alone[0]))
    alone = [a for a in alone if (out / a).is_dir()] + ['addons/' + i for i in inside if LIBRARIES.match(i) and i not in OURS]
    for what in (['--alone'] + alone, ['addons']):
        subprocess.run([python, '-I', str(HERE / 'compile_all.py')] + what, check=True, cwd=out)


def build(args):
    kodi, out, where = Path(args.kodi), Path(args.out), 'windows' if args.platform == 'windows' else 'android'
    if out.exists() and any(out.iterdir()):
        raise SystemExit('%s is not empty' % out)
    addons, scrap = out / 'addons', out / '_scrap'
    addons.mkdir(parents=True)
    collect(args, addons)
    inside = sorted(p.name for p in addons.iterdir())
    stats, said = hooks(addons, scrap)
    shutil.rmtree(scrap, ignore_errors=True)
    libs = addons / WIZARD / 'resources/libs'
    dress, place = load(libs / 'inside_dress.py', 'povil_dress'), load(libs / 'patches/povil_place.py', 'povil_place_here')
    carried = dict.fromkeys(inside)
    pack_path = addons / WIZARD / 'resources/bootstrap/config.zip'
    first = {}
    for ident in inside:
        folder = str(addons / ident)
        dress.addresses(folder, ident, lambda text, but=None: place.settle(text, but, carried), True)
        if ident not in OURS:
            dress.own_python(folder, ident)
        first[ident] = dress.first_settings(folder, ident, pack_path)
        if dress.ready_databases(folder, ident):
            first_databases(addons / ident, pack_path)
        if ident == YOUTUBE:
            no_question_first(addons, dress)
        if ident in CHANGED:
            versioned(addons / ident)
    lists, gone, days = first_lists.lay(addons / POV / 'resources/first', addons / SKIN)
    print('the home of a new device: %d lists, %.0f days old%s; the skin asks for them %s' % (
        lists, days, ', %d that this skin does not ask for' % gone if gone else '', 'at once (%d places)' % n if (n := at_once(addons / SKIN)) else 'LATE'))
    if days > 45 or gone:
        print('::warning::take the lists of a new device again (tools/kodi22/first_lists.py) before this app goes out')
    with zipfile.ZipFile(pack_path) as pack:
        was = kodi_defaults(kodi, out, pack, where)
        advanced_settings(pack, out / 'system/advancedsettings.xml', addons, args.platform, dress)
    if where == 'android':
        subtitles_on_every_box(kodi, out, libs)
    (out / 'userdata').mkdir()
    shortcuts = place.settle((HERE / 'favourites.xml').read_text('utf-8'), carried=carried)
    (out / 'userdata/favourites.xml').write_bytes(shortcuts.encode('utf-8'))
    listed = (kodi / 'system/addon-manifest.xml').read_text('utf-8')
    new = ''.join('  <addon optional="true">%s</addon>\n' % i for i in inside if i not in FROM_ITS_MAKER and '>%s<' % i not in listed)
    (out / 'system/addon-manifest.xml').write_bytes(listed.replace('</addons>', new + '</addons>').encode('utf-8'))
    manifest = json.loads((ROOT / 'manifest.json').read_text('utf-8'))
    notice = (ROOT / 'wizard/assets/notification_files/quick_update.txt').read_text('utf-8').split('|||')[0].strip()
    mark = {'build': args.build, 'config': manifest['config']['config_version'], 'notice': int(notice), 'kodi': was, 'switch_on': [i for i in FROM_ITS_MAKER if i in inside],
            'addons': {i: place.version(str(addons / i)) for i in inside}}
    (out / 'system/povil-inside.json').write_text(json.dumps(mark, indent=1, sort_keys=True), encoding='utf-8')
    light.lighten(out, where)
    if args.python:
        compiled(kodi, out, where, args.python, inside)
    size = sum(p.stat().st_size for p in out.rglob('*') if p.is_file())
    print('inside: %d add-ons, %.0f MB; hooks %s; %s; first settings %s; Kodi defaults %d' % (
        len(inside), size / 1e6, {k: v for k, v in stats.items() if v}, said, {i: n for i, n in first.items() if n}, len(was)))
    return mark


def at_once(skin):
    """Onyx asks for the home's first row at once where it knows the build's own chart, and for somebody new only here: in the app the
    chart is there from the first moment. (Its updates come without this, and by then it knows the chart.)"""
    n = 0
    for name in ('Startup.xml', 'Home.xml'):
        path = skin / 'xml' / name
        data = path.read_bytes()
        n += data.count(b'Skin.HasSetting(PovilApp)')
        path.write_bytes(data.replace(b'Skin.HasSetting(PovilApp)', b'!Skin.HasSetting(Hello5)'))
    return n


def first_databases(folder, pack_path):
    """POV's databases as POV itself makes them, empty, but for the build's shortcuts and views (inside_dress.READY)."""
    lib, ready = folder / 'resources/lib/modules', folder / 'resources/first'
    ready.mkdir()
    names = dict(re.findall(r"^(\w+)\s*=\s*'special://profile/addon_data/plugin\.video\.pov/(\w*(?:\.db)?)'", (lib / 'kodi_utils.py').read_text('utf-8'), re.M))
    kodi_utils = types.SimpleNamespace(path_exists=lambda path: True, make_directory=None, **{k: str(ready / v) for k, v in names.items()},
                                       database_connect=lambda path: sqlite3.connect(path, isolation_level=None))
    told = {}
    exec(compile((lib / 'cache.py').read_text('utf-8').replace('from modules import kodi_utils', ''), 'cache.py', 'exec'), dict(kodi_utils=kodi_utils), told)
    types.FunctionType(told['check_databases'].__code__, {**told, 'kodi_utils': kodi_utils})()
    with zipfile.ZipFile(pack_path) as pack:
        for name in ('navigator.db', 'views.db'):
            (ready / name).write_bytes(pack.read('addon_data/plugin.video.pov/' + name))
    if len(list(ready.glob('*.db'))) < 9:
        raise SystemExit('POV makes other databases now: %s' % sorted(p.name for p in ready.iterdir()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('kodi', 'packages', 'out'):
        parser.add_argument(name, nargs='?')
    parser.add_argument('--fetch')
    parser.add_argument('--build', default='22.0-povil.1')
    parser.add_argument('--platform', required=True, choices=('windows', 'android-armv7', 'android-aarch64'))
    parser.add_argument('--tree')
    parser.add_argument('--installed')
    parser.add_argument('--python', help='a Python 3.14: the scripts go in compiled')
    given = parser.parse_args()
    warnings.simplefilter('ignore', SyntaxWarning)         # (other people's Python)
    if given.fetch:
        fetch(Path(given.fetch), given.platform)
    if given.kodi:
        build(given)
