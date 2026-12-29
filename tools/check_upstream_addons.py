"""Report upstream add-on releases the build's patches were not verified on.

Usage: python3 tools/check_upstream_addons.py [UPSTREAM_VERSIONS.txt]

The content add-ons below update themselves on users' devices straight from
their developers' repositories (the wizard registers each to its repository
so Kodi offers the update), and the build patches several of them at
startup. A new upstream version is therefore the moment to re-run the
patchers against it -- before devices find a moved anchor. This prints one
line per watched add-on whose newest published version differs from the
marker file:

    plugin.video.pov: 6.10.05 -> 6.10.06

and nothing when all match. A repository that cannot be read is reported
on stderr and skipped; it never fails the check.
"""
import gzip
import re
import sys
import urllib.request

# (addon id, repository indexes that publish it -- the newest version wins,
# as it does in Kodi)
WATCH = (
    ('plugin.video.pov', (
        'https://kodifitzwell.github.io/repo/packages/addons.xml',
        'https://kodiyashimaru.github.io/repo/packages/addons.xml')),
    ('plugin.video.idanplus', (
        'https://raw.githubusercontent.com/fishenzon/repo/master/addons.xml',)),
    ('skin.arctic.fuse.3', (
        'https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey'
        '/master/omega/zips/addons.xml',
        'https://raw.githubusercontent.com/jurialmunkey/repository.jurialmunkey'
        '/master/repo/zips/addons.xml')),
    # (28 Dec 2026, 6.8.05: one folder for every Kodi; the old one lists only his repository)
    ('plugin.video.umbrella', (
        'https://raw.githubusercontent.com/umbrellaplug/umbrellaplug.github.io'
        '/master/zips/addons.xml',
        'https://raw.githubusercontent.com/umbrellaplug/umbrellaplug.github.io'
        '/master/omega/zips/addons.xml')),
    ('plugin.video.otaku', (
        'https://raw.githubusercontent.com/Goldenfreddy0703/repository.otaku'
        '/master/repo/zips/addons.xml',)),
    # (Account Manager: retired by its developer on 24 Nov 2026 and removed from his
    # repositories; the build ships its last version, 1.2.1a, from this repo since then)
    # (Kodi's own repository: the build patches it since Wizard 0.5.13, patches_config youtube_whole_streams)
    ('plugin.video.youtube', (
        'https://mirrors.kodi.tv/addons/omega/addons.xml.gz',)),
    ('script.xbmc.unpausejumpback', (
        'https://mirrors.kodi.tv/addons/omega/addons.xml.gz',)),
)

_ADDON = re.compile(r'<addon\b[^>]*>', re.S)
_ATTR = re.compile(r'\b(id|version)\s*=\s*"([^"]*)"')


def version_key(version):
    """Kodi-like ordering: numeric parts compared as numbers."""
    parts = re.split(r'[.\-+~]', version or '')
    return [(0, int(p)) if p.isdigit() else (1, p) for p in parts]


def versions_in(index_xml):
    """{addon id: newest version} from one repository addons.xml."""
    found = {}
    for tag in _ADDON.findall(index_xml or ''):
        attrs = dict(_ATTR.findall(tag))
        aid, ver = attrs.get('id'), attrs.get('version')
        if aid and ver and (aid not in found
                            or version_key(ver) > version_key(found[aid])):
            found[aid] = ver
    return found


def read_marker(text):
    marker = {}
    for line in (text or '').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or ':' not in line:
            continue
        aid, ver = line.split(':', 1)
        marker[aid.strip()] = ver.strip()
    return marker


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'kodi-povil-upstream-check'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if url.endswith('.gz'):
        data = gzip.decompress(data)    # (Kodi's own index: a tenth of the 12 MB)
    return data.decode('utf-8', 'replace')


def _taken_away(exc):
    return getattr(exc, 'code', None) in (404, 410)


def _error(fetcher, url):
    try:
        fetcher(url)
    except Exception as exc:
        return exc
    return None


def upstream_versions(fetcher=fetch, warn=None, gone=None):
    """{add-on: its newest published version}.

    `gone` (a list) gets the add-ons that none of their developers' lists names although every one of them answered: could be
    read, or is not there any more (404 / 410, asked twice; any other error leaves the add-on out of it: nothing is known).
    Umbrella's developer moved his packages to another folder on 28 Dec 2026 and left the old list standing, without
    Umbrella: this check read "nothing newer" out of it while 6.8.05 cured sources that did not play."""
    cache, newest, taken = {}, {}, set()
    for aid, urls in WATCH:
        for url in urls:
            if url not in cache:
                try:
                    cache[url] = versions_in(fetcher(url))
                except Exception as exc:
                    cache[url] = {}
                    if gone is not None and _taken_away(exc) and _taken_away(_error(fetcher, url)):
                        taken.add(url)
                    if warn:
                        warn('could not read {0}: {1}'.format(url, exc))
            ver = cache[url].get(aid)
            if ver and (aid not in newest
                        or version_key(ver) > version_key(newest[aid])):
                newest[aid] = ver
    if gone is not None:
        gone += [aid for aid, urls in WATCH if aid not in newest and all(cache[url] or url in taken for url in urls)]
    return newest


def changes(marker, newest):
    return ['{0}: {1} -> {2}'.format(aid, marker.get(aid, '?'), newest[aid])
            for aid, _urls in WATCH
            if aid in newest and newest[aid] != marker.get(aid)]


def main(argv):
    path = argv[1] if len(argv) > 1 else 'UPSTREAM_VERSIONS.txt'
    with open(path, encoding='utf-8') as handle:
        marker = read_marker(handle.read())
    gone = []
    for line in changes(marker, upstream_versions(
            warn=lambda m: sys.stderr.write(m + '\n'), gone=gone)):
        print(line)
    for aid in gone:
        print('{0}: in none of its developer\'s lists'.format(aid))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
