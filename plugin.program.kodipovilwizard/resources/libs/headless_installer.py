# -*- coding: utf-8 -*-
"""Headless resolver and installer for third-party CONTENT addons.

WHY THIS EXISTS
---------------
Traditionally, installing 3rd-party addons (POV, YouTube, Otaku) relied on Kodi's native
`InstallAddon(id)`. That triggers intrusive Kodi dialogs (dependency confirmations, progress
bars, first-run popups) which required aggressive, buggy watchdogs to suppress.

This module bypasses native Kodi dialogs entirely by resolving the dependency tree from
locally installed repositories (kodifitzwell, xbmc.org, etc.), downloading the zips directly,
and extracting them into special://home/addons.

NEW UNIFIED ARCHITECTURE (PHASE 2)
----------------------------------
While the extraction remains "headless" (bypassing Kodi's native engine), it is NO LONGER
silent to the user. This module now calculates the total download queue—dynamically resolving
addon types (e.g., `script.module`, `resource.language`) and friendly names—and injects it
directly into the ALREADY RUNNING `install_manager` UI queue.

Any binary/platform-specific dependencies (e.g., inputstream.adaptive) that cannot be resolved
headlessly are returned to the Orchestrator, which safely handles them via a minimal native
Kodi fallback AFTER the custom UI gracefully closes.
"""
import errno
import gzip
import json
import os
import re
import shutil
import threading
import time

try:
    import xbmc
except Exception:
    xbmc = None

try:
    import xbmcvfs
except Exception:
    xbmcvfs = None

from resources.libs.common import logging
from resources.libs.common import tools
from resources.libs.common.config import CONFIG

try:
    from resources.libs import db
except Exception:
    db = None

try:
    from resources.libs import extract
except Exception:
    extract = None

try:
    from resources.libs.downloader import Downloader
except Exception:
    Downloader = None


# Dependencies Kodi provides itself (the python runtime, gui bindings, resources
# virtual packages...). Never something we download.
VIRTUAL_PREFIXES = ('xbmc.', 'kodi.')

# Binary / platform-specific addons. A repo's addons.xml lists one version per
# Kodi codename, but the actual binary must match the device's OS+arch+ABI, so we
# must NEVER blindly extract a zip for these -- we'd risk planting a binary built
# for the wrong platform. They are almost always bundled with Kodi already; if one
# is genuinely missing, we leave its dependent to the native fallback so Kodi
# installs the platform-correct build itself.
BINARY_PREFIXES = ('inputstream.', 'peripheral.', 'vfs.', 'audioencoder.',
                   'audiodecoder.', 'imagedecoder.', 'pvr.', 'game.',
                   'screensaver.', 'visualization.')

_ADDON_RE = re.compile(r'<addon\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</addon>', re.DOTALL)
_VER_RE = re.compile(r'\bversion="([^"]+)"')
_IMPORT_RE = re.compile(r'<import\b[^>]*\baddon="([^"]+)"')
_INFO_RE = re.compile(r'<info\b[^>]*>([^<]+)</info>')
_DATADIR_RE = re.compile(r'<datadir\b[^>]*>([^<]+)</datadir>')


def _log(msg, level=None):
    try:
        logging.log('[HeadlessInstaller] ' + msg,
                    level=level if level is not None else (xbmc.LOGINFO if xbmc else 0))
    except Exception:
        pass


def _version_tuple(v):
    """Loose, never-throwing version compare key (digits only, dotted)."""
    parts = []
    for chunk in re.split(r'[._-]', str(v or '')):
        m = re.match(r'\d+', chunk)
        parts.append(int(m.group(0)) if m else 0)
    return tuple(parts)


# --------------------------------------------------------------------------- #
#  Pure parsing helpers (no Kodi calls -- unit-testable).                      #
# --------------------------------------------------------------------------- #
def _parse_repo_extension(addon_xml_text):
    """From a repository addon's addon.xml, return [(info_url, datadir), ...].

    A repo can declare several <dir> blocks (one per Kodi codename); we pair the
    Nth <info> with the Nth <datadir> positionally, falling back to the last
    datadir when counts differ."""
    infos = [s.strip() for s in _INFO_RE.findall(addon_xml_text)]
    datadirs = [s.strip() for s in _DATADIR_RE.findall(addon_xml_text)]
    out = []
    for i, info in enumerate(infos):
        if i < len(datadirs):
            dd = datadirs[i]
        elif datadirs:
            dd = datadirs[-1]
        else:
            dd = ''
        out.append((info, dd))
    return out


def _dirs_of(addon_xml_text, kodi):
    """The repository's text with only the <dir> blocks that Kodi itself reads in this version ('21.90.902')."""
    def fits(found):
        limits = dict(re.findall(r'\b(minversion|maxversion)="([^"]+)"', found.group(1)))
        low, high = _version_tuple(limits.get('minversion', '0')), _version_tuple(limits.get('maxversion', '9999'))
        return found.group(0) if low <= _version_tuple(kodi) <= high else ''
    return re.sub(r'<dir\b([^>]*)>.*?</dir>', fits, addon_xml_text, flags=re.DOTALL)


def _parse_addons_xml(text):
    """Parse an addons.xml document into {id: {'version':, 'requires':[...]}}.

    Keeps the highest version when an id appears more than once."""
    index = {}
    for m in _ADDON_RE.finditer(text or ''):
        aid, body = m.group(1), m.group(2)
        head = text[m.start():m.start(2)]
        vm = _VER_RE.search(head)
        version = vm.group(1) if vm else '0'
        requires = [d for d in _IMPORT_RE.findall(body)
                    if not d.startswith(VIRTUAL_PREFIXES)]
        prev = index.get(aid)
        if prev and _version_tuple(prev['version']) >= _version_tuple(version):
            continue
        index[aid] = {'version': version, 'requires': requires}
    return index


def _zip_url(datadir, addon_id, version):
    """Standard Kodi repo layout: <datadir>/<id>/<id>-<version>.zip."""
    base = (datadir or '').rstrip('/')
    return '{0}/{1}/{1}-{2}.zip'.format(base, addon_id, version)


def _ask(method, ident, **more):
    reply = json.loads(xbmc.executeJSONRPC(json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': dict(more, addonid=ident)})))
    return 'error' not in reply


def lost_modules(again=3 * 86400):
    """Modules that an add-on in use cannot do without and that are nowhere any more; what was tried is left alone for three days.

    1 Jan 2027: the app of Kodi 22 was opened on the folder of an ordinary Kodi and took its older copies away, certifi among
    them. Nothing that asks the internet by "requests" worked after that, the Wizard's own downloads neither, and Kodi does not
    look for what an add-on already installed is missing."""
    here, needed = set(os.listdir(CONFIG.ADDONS)), {}
    for ident in here:
        try:
            with open(os.path.join(CONFIG.ADDONS, ident, 'addon.xml'), encoding='utf-8', errors='replace') as source:
                text = re.sub(r'<!--.*?-->', '', source.read(), flags=re.DOTALL)
        except OSError:
            continue
        for line in re.findall(r'<import\b[^>]*>', text):
            name = _IMPORT_RE.match(line)
            if name and name.group(1).startswith('script.module.') and name.group(1) not in here and not re.search(r'''optional=["']true''', line):
                needed.setdefault(name.group(1), set()).add(ident)
    has = lambda ident: xbmc.getCondVisibility('System.HasAddon(%s)' % ident)
    lost = [name for name in sorted(needed) if not has(name) and any(has(ident) for ident in needed[name])]
    if not lost:
        return []
    path, now = os.path.join(CONFIG.PLUGIN_DATA, 'lost_modules.json'), time.time()
    try:
        with open(path, encoding='utf-8') as source:
            tried = dict(json.load(source))
    except (OSError, ValueError, TypeError):
        tried = {}
    lost = [name for name in lost if not 0 <= now - tried.get(name, 0) < again]
    if lost:
        tried.update(dict.fromkeys(lost, int(now)))
        with open(path, 'w', encoding='utf-8') as out:
            json.dump(tried, out)
    return lost


def start_services(idents):
    """Add-ons that came while Kodi is running and have a service, which Kodi did not start.

    install() writes them into Kodi's list as switched on before Kodi has seen them. Kodi finds them switched on, tells
    nobody, and starts their services only when it starts itself the next time (Arctic Fuse 3 stood without background
    pictures, logos and ratings until then: they are the work of TMDb Helper's). Off and on again tells it."""
    started = []
    for ident in idents:
        try:
            with open(os.path.join(CONFIG.ADDONS, ident, 'addon.xml'), encoding='utf-8', errors='replace') as source:
                if not re.search(r'''point=["']xbmc\.service["']''', source.read()):
                    continue
            _ask('Addons.SetAddonEnabled', ident, enabled=False)
            if _ask('Addons.SetAddonEnabled', ident, enabled=True):
                started.append(ident)
        except Exception as e:
            _log('service of {0}: {1}'.format(ident, e))
    if started:
        _log('services started: {0}'.format(started))
    return started


def no_room(error):
    """Whether it failed because the device is full. (extract.py tells its errors in words.)"""
    return getattr(error, 'errno', None) == errno.ENOSPC or 'No space left' in str(error)


BESIDE = '.povil-new'       # in Kodi's own folder, so on the same drive, and Kodi does not look for add-ons there (storage_guard.py)


def _to_its_place(new, place, old):
    """In one step, so that there never is half of it. Windows may refuse as long as a virus scanner reads in it: a few more
    times then, and at last file by file, but never over what stands there."""
    for again in range(10):
        try:
            if os.path.exists(place):
                os.replace(place, old)
            return os.replace(new, place)
        except OSError as e:
            _log('{0}: {1}'.format(os.path.basename(place), e))
            xbmc.sleep(200)
    if os.path.exists(place):
        raise IOError('{0}: the one that is here cannot be moved'.format(os.path.basename(place)))
    try:
        shutil.copytree(new, place)
    except Exception:
        tools.remove_folder(place)
        if os.path.exists(old):
            os.replace(old, place)
        raise


class Ahead:
    """The next packages come down while the one before them is being unpacked. (Arctic Fuse 3 and its eleven companions
    took 41 seconds on a quick line, most of it waiting for one file after another.) What does not come this way is
    fetched once more, through Kodi's own reader."""
    AT_ONCE = 3

    def __init__(self, jobs):
        self.jobs, self.lock, self.stopped, self.whole = list(jobs), threading.Lock(), False, set()
        self.full, self.paths = False, [path for _ident, _url, path in self.jobs]
        self.known = {ident: threading.Event() for ident, _url, _path in self.jobs}
        self.sizes, self.got = {}, dict.fromkeys(self.known, 0)
        for ident, url, _path in self.jobs:
            threading.Thread(target=self.measure, args=(ident, url), name='POVILAheadSize', daemon=True).start()
        for number in range(min(self.AT_ONCE, len(self.jobs))):
            threading.Thread(target=self.work, name='POVILAhead%d' % number, daemon=True).start()

    def measure(self, ident, url):
        import requests
        try:
            self.sizes[ident] = int(requests.head(url, headers={'user-agent': CONFIG.USER_AGENT, 'accept-encoding': 'identity'},
                                                  allow_redirects=True, timeout=10).headers['content-length'])
        except Exception:
            self.sizes[ident] = 0       # (it does not count then)

    def share(self):
        """How much of it all is here, 0 to 1, once every size is known. (Two of Arctic's twelve are 170 MB of 200.)"""
        if len(self.sizes) < len(self.known) or not any(self.sizes.values()):
            return 0
        return sum(min(self.got[ident], size) for ident, size in self.sizes.items()) / float(sum(self.sizes.values()))

    def work(self):
        while True:
            with self.lock:
                if self.stopped or not self.jobs:
                    return
                ident, url, path = self.jobs.pop(0)
            for reader in (self.by_python, self.by_kodi):
                try:
                    reader(ident, url, path)
                    self.whole.add(ident)
                    break
                except Exception as e:
                    _log('ahead: {0}: {1}: {2}: {3}'.format(ident, reader.__name__, type(e).__name__, e))
                    self.full = self.full or no_room(e)
                    if self.stopped or self.full:
                        break
            if self.stopped:            # (nobody will ask for it any more)
                tools.remove_file(path)
            self.known[ident].set()

    def by_python(self, ident, url, path):
        import requests
        with requests.get(url, headers={'user-agent': CONFIG.USER_AGENT, 'accept-encoding': 'identity'},
                          stream=True, timeout=10) as answer:
            answer.raise_for_status()
            self.lay(ident, path, int(answer.headers.get('content-length') or 0), answer.iter_content(128 * 1024))

    def by_kodi(self, ident, url, path):
        """It tries again by itself. (On a line that lost a few bytes in every ten million Python's failed on every package.)"""
        source = xbmcvfs.File(url)
        try:
            self.lay(ident, path, max(source.size(), 0) or self.sizes.get(ident, 0),
                     iter(lambda: bytes(source.readBytes(128 * 1024)), b''))
        finally:
            source.close()

    def lay(self, ident, path, size, pieces):
        count = 0
        try:
            with open(path + '.part', 'wb') as out:
                for piece in pieces:
                    if self.stopped:
                        raise IOError('stopped')
                    out.write(piece)
                    count = self.got[ident] = count + len(piece)
            if not count or (size > 0 and count != size):
                raise IOError('{0} bytes of {1}'.format(count, size))
            os.replace(path + '.part', path)
        finally:
            if os.path.isfile(path + '.part'):
                os.remove(path + '.part')

    def end(self):
        """No more of it is needed: what came and was not used goes. (A package in its middle ends itself.)"""
        self.stopped = True
        for path in self.paths:
            if os.path.isfile(path):
                tools.remove_file(path)

    def has(self, ident, go_on):
        """Whether this package came, as soon as that is known."""
        while not self.known[ident].is_set():
            if not go_on():
                self.stopped = True
                return False
        return ident in self.whole


SILENCE = 10        # seconds without an answer, for somebody who is looking at a window


class Stopped(Exception):
    """Whoever chose it does not want it any more."""


class Share:
    """For extract.py in place of a bar of its own: this package's share of the window that somebody is looking at."""

    def __init__(self, tell):
        self.tell = tell

    def update(self, percent, *_texts):
        if self.tell(percent / 100.0) is False:
            raise Stopped('not wanted any more')


# --------------------------------------------------------------------------- #
#  Installer (Kodi-side).                                                       #
# --------------------------------------------------------------------------- #
class HeadlessInstaller:
    step, ahead = None, None    # step(done, of): of a window that somebody who has chosen these is looking at
    unwanted = broken = False   # they pressed "cancel"; it did not come, and trying longer does not help
    full = False                # (of all of them) because this device has no room: whoever tells them of it asks here

    def __init__(self):
        self.index = {}        # id -> {'version', 'requires', 'datadir'}
        self.unresolved = set()
        self._loaded = False
        # Of this try alone, in the names of its files and folders: the build may be bringing something back at the same time,
        # and a reader of a try that was cancelled a moment ago may still be waiting for its line, and clears up after itself
        # when it wakes up.
        self.mark = os.urandom(3).hex()
        # A repository is read as Kodi reads it: every folder that is meant for this version, and no other. (Kodi 21 had
        # to do with the first one that answered: Arctic Fuse 3 stands in the second, so it was left to Kodi's own
        # installer, with its questions and its minutes, and one slow file of the twelve was enough to end in nothing.)
        self.kodi = ''
        try:
            self.kodi = xbmc.getInfoLabel('System.BuildVersionCode')
        except Exception as e:
            _log('which Kodi is this: {0}'.format(e))

    # ---- repo discovery + index -------------------------------------------- #
    def _addon_roots(self):
        roots = []
        for sp in ('special://home/addons', 'special://xbmc/addons'):
            try:
                p = xbmcvfs.translatePath(sp) if xbmcvfs else sp
            except Exception:
                p = None
            if p and os.path.isdir(p) and p not in roots:
                roots.append(p)
        return roots

    def _iter_installed_repos(self):
        """Yield (repo_name, [(info_url, datadir), ...]) for every repository
        addon on disk. The pair list preserves the order declared in addon.xml
        (Kodi lists newest codename first), so callers can stop after the first
        pair that yields a usable index instead of fetching every codename."""
        seen = set()
        for root in self._addon_roots():
            try:
                names = os.listdir(root)
            except Exception:
                continue
            for name in names:
                if not name.startswith('repository.') or name in seen:
                    continue
                axml = os.path.join(root, name, 'addon.xml')
                if not os.path.isfile(axml):
                    continue
                try:
                    with open(axml, 'r', encoding='utf-8', errors='replace') as fh:
                        txt = fh.read()
                except Exception:
                    continue
                if 'xbmc.addon.repository' not in txt:
                    continue
                if self.kodi:
                    txt = _dirs_of(txt, self.kodi)
                pairs = [(i, d) for i, d in _parse_repo_extension(txt) if i and d]
                if pairs:
                    seen.add(name)
                    yield name, pairs

    def _fetch_text(self, url):
        """Fetch a repository index without a separate, slow HEAD probe."""
        import time
        data, began = None, time.time()

        # Kodi's C++ VFS has its own TLS stack. On some 32-bit Windows Kodi
        # builds Python can spend tens of seconds creating an SSL context, so
        # use VFS for HTTPS before entering Python's certificate path.
        if url.startswith('https://') and xbmcvfs is not None:
            try:
                source = xbmcvfs.File(url)
                try:
                    data = bytes(source.readBytes())
                finally:
                    source.close()
            except Exception as e:
                _log('Kodi VFS repository fetch failed for {0}: {1}'.format(url, e),
                     level=xbmc.LOGWARNING)
        if data and len(data) > 8 * 1024 * 1024:
            _log('repository index exceeds 8 MiB: {0}'.format(url),
                 level=xbmc.LOGWARNING)
            return None

        # tools.open_url performs HEAD before GET. On Kodi's embedded Python,
        # the HEAD TLS handshake can occupy the first-install dialog for an
        # entire timeout even when the repository is otherwise reachable.
        # Try one bounded GET if VFS had no data; retain the old proxy-aware
        # route for users whose network needs it.
        if not data and not self.unwanted:
            try:
                from urllib.request import Request, ProxyHandler, build_opener
                request = Request(url, headers={'User-Agent': CONFIG.USER_AGENT,
                                                'Accept-Encoding': 'identity'})
                with build_opener(ProxyHandler({})).open(request, timeout=8) as response:
                    data = response.read(8 * 1024 * 1024 + 1)
                if len(data) > 8 * 1024 * 1024:
                    _log('repository index exceeds 8 MiB: {0}'.format(url),
                         level=xbmc.LOGWARNING)
                    return None
            except Exception as e:
                _log('direct repository fetch failed for {0}: {1}'.format(url, e),
                     level=xbmc.LOGWARNING)

        tries = 0 if data or self.unwanted else 2       # (Kodi cannot close while a reader of ours is waiting for its line)
        if self.step and tries:         # somebody is looking at a window: a line that has let both of them wait does not answer
            tries = 0 if time.time() - began > SILENCE else 1
        for attempt in range(tries):
            try:
                r = tools.open_url(url)
                if r and r.content:
                    data = r.content
                    break
            except Exception as e:
                _log('Python fetch error {0} on {1}: {2}'.format(attempt+1, url, e), level=xbmc.LOGWARNING)

            # SSL/VFS Race Condition Fix: Fallback to Kodi's native C++ VFS engine
            try:
                _log('Falling back to xbmcvfs.File C++ engine for {0}'.format(url), level=xbmc.LOGINFO)
                f = xbmcvfs.File(url)
                read_bytes = f.readBytes()
                f.close()
                if read_bytes:
                    data = bytearray(read_bytes)
                    break
            except Exception as e:
                _log('xbmcvfs fetch failed: {0}'.format(e), level=xbmc.LOGWARNING)

            time.sleep(1)

        if not data:
            _log('Completely failed to fetch: {0}'.format(url), level=xbmc.LOGERROR)
            return None

        if data[:2] == b'\x1f\x8b' or url.endswith('.gz'):
            try:
                data = gzip.decompress(data)
            except Exception as e:
                _log('gunzip failed {0}: {1}'.format(url, e), level=xbmc.LOGERROR)
                return None
        try:
            return data.decode('utf-8', 'replace')
        except Exception:
            return None

    def load_index(self, wanted_ids=None):
        """Load only enough repository metadata to resolve requested addons.

        The old all-repository scan delayed even a single missing addon behind
        unrelated repositories. Keep scanning when a dependency is unknown.
        """
        if self._loaded:
            return
        wanted = tuple(wanted_ids or ())
        hints = {
            'plugin.video.pov': 'repository.kodifitzwell',
            'plugin.video.idanplus': 'repository.Fishenzon',
            'plugin.video.youtube': 'repository.xbmc.org',
            'resource.language.he_il': 'repository.xbmc.org',
            'script.xbmc.unpausejumpback': 'repository.xbmc.org',
            'plugin.video.otaku': 'repository.otaku',
            'skin.arctic.fuse.3': 'repository.jurialmunkey repository.xbmc.org',
        }
        preferred = {repo for aid in wanted for repo in hints.get(aid, '').split()}
        repos = list(self._iter_installed_repos())
        repos.sort(key=lambda entry: entry[0] not in preferred)
        import time
        for repo_name, pairs in repos:
            answered = False
            # Stop at the first pair (codename) that yields a usable index, so the
            # big official repo costs ONE addons.xml(.gz) fetch, not one per
            # codename.
            for info_url, datadir in pairs:
                if self.unwanted:
                    return
                began = time.time()
                text = self._fetch_text(info_url)
                if not text:
                    _log('repo {0}: could not load {1}'.format(repo_name, info_url), level=xbmc.LOGERROR)
                    if self.step and time.time() - began > SILENCE:
                        break           # (its other folders lie behind the same line)
                    continue
                sub = _parse_addons_xml(text)
                if not sub:
                    continue
                answered = True
                added = 0
                for aid, meta in sub.items():
                    prev = self.index.get(aid)
                    if prev and _version_tuple(prev['version']) >= _version_tuple(meta['version']):
                        continue
                    self.index[aid] = {'version': meta['version'],
                                       'requires': meta['requires'],
                                       'datadir': datadir,
                                       'repo': repo_name}
                    added += 1
                _log('repo {0}: indexed {1} addons from {2}'.format(repo_name, added, info_url))
                if not getattr(self, 'kodi', '') or not wanted or self._targets_indexed(wanted):
                    break
            if wanted and self._targets_indexed(wanted):
                break
            if self.step and repo_name in preferred and not answered:
                # The others do not have it, and each of them would take as long to say nothing.
                _log('{0} does not answer: {1} cannot come now'.format(repo_name, ', '.join(wanted)))
                self.broken = True
                return
        self._loaded = True
        _log('union index built: {0} addons across all repos'.format(len(self.index)))

    def _targets_indexed(self, wanted):
        """True when requested addons and non-native dependencies are known."""
        def known(aid, visiting):
            if (aid.startswith(VIRTUAL_PREFIXES) or self._installed(aid) or
                    aid.startswith(BINARY_PREFIXES)):
                return True
            if aid in visiting:
                return True
            meta = self.index.get(aid)
            if not meta:
                return False
            return all(known(dep, visiting | {aid}) for dep in meta['requires'])

        return all(known(aid, set()) for aid in wanted)

    def _read_lists(self, wanted):
        """The repositories' lists. Nothing can interrupt their reading, so it is done beside whoever is waiting for it:
        "cancel" is heard at once on a line that does not answer, too."""
        if not self.step:
            return self.load_index(wanted)
        reader = threading.Thread(target=self.load_index, args=(list(wanted),), name='POVILLists', daemon=True)
        reader.start()
        while reader.is_alive() and not self.unwanted:
            self.unwanted = self.step(0, 1) is False
            reader.join(.2)

    # ---- resolution -------------------------------------------------------- #
    def _installed(self, addon_id):
        """Whether Kodi knows it. (Kodi 21 and 22 say yes for one that is switched off, too, and for half of one.)"""
        if xbmc is None:
            return False
        try:
            return bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)))
        except Exception:
            return False

    def _resolve(self, wanted):
        """Return a deps-first install order containing only fully-resolvable,
        not-yet-installed addons. Records anything missing in self.unresolved."""
        order, order_set = [], set()
        cache, visiting = {}, set()

        def visit(aid):
            if aid.startswith(VIRTUAL_PREFIXES):
                return True
            if self._installed(aid):
                return True
            if aid.startswith(BINARY_PREFIXES):
                # Not installed + binary -> we won't extract it. Treat as
                # unresolved so any dependent drops to the native fallback (Kodi
                # installs the platform-correct binary).
                self.unresolved.add(aid)
                return False
            if aid in cache:
                return cache[aid]
            if aid in visiting:          # dependency cycle -> assume satisfiable
                return True
            meta = self.index.get(aid)
            if not meta:
                self.unresolved.add(aid)
                cache[aid] = False
                return False
            visiting.add(aid)
            ok = all(visit(dep) for dep in meta['requires'])
            visiting.discard(aid)
            cache[aid] = ok
            if ok and aid not in order_set:
                order.append(aid)
                order_set.add(aid)
            elif not ok:
                # LOGIC BUG FIX: The addon was found in index, but a dependency failed.
                # It MUST be added to unresolved so Native Fallback can rescue it.
                _log('Dependency resolution failed for {0}, sending to Native Fallback'.format(aid), level=xbmc.LOGWARNING)
                self.unresolved.add(aid)

            return ok

        for w in wanted:
            visit(w)
        return order

    # ---- download + extract ------------------------------------------------ #
    def _package(self, addon_id):
        return os.path.join(CONFIG.PACKAGES, '{0}_{1}_provision.zip'.format(addon_id, self.mark))

    def _tell(self, place, of):
        """The window hears how far the whole is: two thirds for what came down, a third for what was unpacked.
        False: whoever chose it does not want it any more."""
        if self.step((2 * self.ahead.share() + float(place) / of) / 3, 1) is False:
            self.unwanted = self.ahead.stopped = True
        return not self.unwanted

    def _unpack(self, addon_id, package, tell):
        """Beside the add-ons folder first, then to its place in one step. (Where the room ended or the power went in the
        middle, half an add-on stood in its place and counted as installed from then on.)"""
        beside = os.path.join(os.path.dirname(os.path.abspath(CONFIG.ADDONS)), BESIDE, self.mark)
        new = os.path.join(beside, addon_id)
        try:
            if tell:
                _percent, errors, words = extract.all_with_progress(package, beside, Share(tell), True, None, True)
            else:
                _percent, errors, words = extract.all(package, beside, ignore=True, progress_dialog_bg=True)
            if errors:
                raise IOError('{0} error(s): {1}'.format(errors, words))
            if not os.path.isfile(os.path.join(new, 'addon.xml')):
                raise IOError('no add-on in it')
            _to_its_place(new, os.path.join(CONFIG.ADDONS, addon_id), new + '.old')
        finally:
            tools.remove_folder(beside)
            try:
                os.rmdir(os.path.dirname(beside))       # (not while another try has something in it)
            except OSError:
                pass

    def _download_extract(self, addon_id, meta, tell=None):
        if extract is None:
            return False
        url = _zip_url(meta['datadir'], addon_id, meta['version'])
        zp = self._package(addon_id)
        if tell:
            monitor = xbmc.Monitor()
            if not self.ahead.has(addon_id, lambda: tell(0) and not monitor.waitForAbort(.1)):
                return False
        else:
            tools.remove_file(zp)
            try:
                if Downloader is not None:
                    Downloader(progress_dialog_bg=True).download(url, zp)
                elif not xbmcvfs.copy(url, zp):         # (without certifi there is no "requests": Kodi itself brings it)
                    raise IOError('Kodi could not bring it')
            except Exception as e:
                _log('download failed {0}: {1}'.format(addon_id, e),
                     level=xbmc.LOGERROR if xbmc else 0)
                return False
        if not os.path.exists(zp) or os.path.getsize(zp) == 0:
            _log('download produced no file: {0}'.format(addon_id))
            return False
        try:
            self._unpack(addon_id, zp, tell)
        except Exception as e:
            _log('extract failed {0}: {1}'.format(addon_id, str(e)[:500]),
                 level=xbmc.LOGERROR if xbmc else 0)
            if tell and no_room(e):
                self.ahead.full = True
            return False
        finally:
            tools.remove_file(zp)
        return True

    def _until_known(self, idents, longest=12):
        """Kodi looks at its add-ons folder in its own time: a moment on a PC, seconds on a weak streamer."""
        monitor = xbmc.Monitor()
        for _ in range(longest * 5):
            if all(_ask('Addons.GetAddonDetails', ident) for ident in idents) or monitor.waitForAbort(.2):
                return

    def install(self, wanted_ids):
        """Headlessly install wanted_ids + their resolvable deps.

        Returns (installed_ids, missing_ids) where missing_ids are the REQUESTED
        ids that could not be fully provisioned headlessly (caller may fall back
        to native InstallAddon for those)."""
        try:
            tools.ensure_folders(CONFIG.PACKAGES)
        except Exception:
            pass
        HeadlessInstaller.full = False
        self._read_lists([a for a in wanted_ids if not self._installed(a)])
        if self.unwanted or self.broken:
            return [], [a for a in wanted_ids if not self.unwanted and not self._installed(a)]

        already = [a for a in wanted_ids if self._installed(a)]
        for a in already:
            _log('{0} already present -- skipping'.format(a))

        order = self._resolve(wanted_ids)
        _log('resolved install order ({0}): {1}'.format(len(order), order))
        if self.unresolved:
            _log('unresolved (will need native fallback): {0}'.format(sorted(self.unresolved)),
                 level=xbmc.LOGWARNING if xbmc else 0)

        installed_ok, new = set(), set()
        if self.step and order:
            new = {aid for aid in order if not os.path.exists(os.path.join(CONFIG.ADDONS, aid))}
            for aid in order:
                tools.remove_file(self._package(aid))
            self.ahead = Ahead((aid, _zip_url(self.index[aid]['datadir'], aid, self.index[aid]['version']), self._package(aid))
                               for aid in order)
        for place, aid in enumerate(order):
            if self.ahead and not self._tell(place, len(order)):
                _log('not wanted any more: {0} of {1}'.format(place, len(order)))
                break
            meta = self.index[aid]
            deps_ready = all(
                d.startswith(VIRTUAL_PREFIXES) or self._installed(d) or d in installed_ok
                for d in meta['requires']
            )
            if not deps_ready:
                _log('deferring {0} -- a dependency is not in place'.format(aid),
                     level=xbmc.LOGWARNING if xbmc else 0)
                continue
            _log('installing {0} {1} (headless)'.format(aid, meta['version']))
            if self._download_extract(aid, meta, self.ahead and (lambda share, place=place: self._tell(place + share, len(order)))):
                installed_ok.add(aid)
            elif self.ahead:
                break           # none of them can be left out, and somebody is waiting for a word
        if self.ahead:
            self.ahead.end()
            self.broken = len(installed_ok) < len(order) and not self.unwanted
            HeadlessInstaller.full = self.broken and self.ahead.full
        if self.unwanted:
            # As if nobody had chosen it: what came until now goes again. (TMDb Helper would have gone on working at every
            # start, for a skin that never came.) What was there before, switched off, stays there, and stays switched off.
            for aid in sorted(new & installed_ok):
                tools.remove_folder(os.path.join(CONFIG.ADDONS, aid))
            installed_ok = set()

        # What came of a skin that did not come whole waits for the next try, switched off. (TMDb Helper would work at every
        # start until then.) Choosing the skin again switches on what it needs: build_skin.enable_skin().
        on = not self.step or all(a in installed_ok or self._installed(a) for a in wanted_ids)

        # Register + load everything we extracted, in one pass.
        if installed_ok and db is not None:
            try:
                db.addon_database(sorted(installed_ok), 1 if on else 0, True)
            except Exception as e:
                _log('addon DB register failed: {0}'.format(e),
                     level=xbmc.LOGERROR if xbmc else 0)
            # The row above has no origin, and Kodi never offers an update to
            # an origin-less add-on from a non-official repository. Record
            # the repository each one was downloaded from, as Kodi's own
            # installer would have.
            try:
                from resources.libs import addon_origins
                addon_origins.register(
                    os.path.join(CONFIG.DATABASE, db.latest_db('Addons')),
                    {aid: self.index[aid].get('repo') for aid in installed_ok},
                    log=_log)
            except Exception as e:
                _log('origin register failed: {0}'.format(e),
                     level=xbmc.LOGWARNING if xbmc else 0)
        if installed_ok and xbmc is not None:
            try:
                xbmc.executebuiltin('UpdateLocalAddons')
                if self.step:
                    self._until_known(installed_ok)
                else:
                    xbmc.sleep(1500)
            except Exception:
                pass
            # The sqlite write does not flip Kodi's in-memory state, so enable
            # each extracted addon explicitly -- otherwise it stays DISABLED,
            # System.HasAddon returns false, and the heal/provision pass would
            # re-extract it forever.
            for _aid in sorted(installed_ok) if on else ():
                try:
                    q = ('{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled",'
                         '"params":{"addonid":"%s","enabled":true}}' % _aid)
                    xbmc.executeJSONRPC(q)
                except Exception:
                    pass

        # A requested id is "missing" if it is still not visible to Kodi.
        missing = [a for a in wanted_ids if not self._installed(a) and not self.unwanted]
        _log('headless install done. installed={0} missing={1}{2}'.format(
            sorted(installed_ok), missing, '' if on else ' (what came waits switched off)'))
        return sorted(installed_ok) if on else [], missing

    def _get_type(self, aid):
        if aid.startswith('script.module.'): return 'module'
        if aid.startswith('resource.language.'): return 'language'
        if aid.startswith('plugin.video.'): return 'plugin'
        if aid.startswith('plugin.audio.'): return 'plugin'
        if aid.startswith('plugin.program.'): return 'plugin'
        if aid.startswith('skin.'): return 'skin'
        if aid.startswith('repository.'): return 'repository'
        return 'addon'

    def resolve_and_prepare(self, wanted_ids):
        """Phase 2 Preparer: Headlessly resolve missing dependencies and return jobs
        for dynamic UI injection, avoiding native popups. Unresolvable/Binary items are
        returned as a fallback tuple list for Kodi to handle natively."""
        missing = [aid for aid in wanted_ids if not self._installed(aid)]
        if not missing:
            _log('all requested addons already present; no repo fetch needed')
            return [], []
        self.load_index(missing)
        order = self._resolve(missing)
        _log('resolve_and_prepare calculated install order: {0}'.format(order))

        phase2_jobs = []
        for aid in order:
            if aid in self.unresolved:
                continue
            meta = self.index.get(aid)
            if not meta:
                continue

            phase2_jobs.append({
                'id': aid,
                'name': aid,
                'version': meta['version'],
                'zip': _zip_url(meta['datadir'], aid, meta['version']),
                'type': self._get_type(aid)
            })

        native_missing = [aid for aid in self.unresolved]
        return phase2_jobs, native_missing
