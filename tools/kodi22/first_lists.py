#!/usr/bin/env python3
"""The home's lists that the Kodi 22 app brings along, so that a new device shows films from its first moment.

  first_lists.py take <a new device's addon_data>       first_lists.xz, from the lists that a device made by itself
  first_lists.py say                                    what lies in it

A new device has no saved list yet: each of the home's films had to be asked for at TMDb first, close to a minute on a slow
box. The lists are taken from a device (or a lab's Kodi) that began anew and stood for ten minutes, with no account and
nothing watched: what the Wizard saved there by itself (pov_list_snapshot.py), only the home's own rows and tiles, with no
address of that one device in them. build_inside.py puts them into the app; pov_list_snapshot.py shows each of them once,
as it shows any copy that has grown old, and builds it anew right behind.
They are taken again before an app goes out to people: TMDb lets nobody keep its texts longer than six months, and an old
"now in the cinemas" is no welcome."""
import argparse
import ast
import json
import lzma
import marshal
import re
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches'))
import pov_list_snapshot as saved          # noqa: E402  (the reader of what is written here)

FILE = HERE / 'first_lists.xz'
POV = 'plugin://plugin.video.pov/'
SECRET = re.compile(r'(?i)(?:api_?key|token|secret|password|authorization|client_id)=|\bbearer [\w.-]{12}|\w@\w+\.\w')
AN_ADDRESS = re.compile(r'(?<![\w/:])(?:/(?:data|storage|sdcard|mnt|home|Users)/|[A-Za-z]:[\\/])')


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from strings(v)


def everywhere(value, change):
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {k: everywhere(v, change) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(everywhere(v, change) for v in value)
    return value


def portable(text):
    """An address on that one device, as every Kodi 22 app understands it."""
    return re.sub(r'^(?:/|[A-Za-z]:[\\/]).*?[\\/]addons[\\/]plugin\.video\.pov[\\/](.*)$', lambda m: 'special://xbmc/addons/plugin.video.pov/' + m[1].replace('\\', '/'), text)


def take(folder):
    folder, lists, made = Path(folder), {}, 0
    chart = json.loads((folder / 'plugin.program.kodipovilwizard/community_top.json').read_text('utf-8'))
    for path in sorted((folder / 'plugin.video.pov/povil_snapshots').glob('*' + saved.SUFFIX)):
        data = path.read_bytes()
        snap = marshal.loads(zlib.decompress(data[1:]) if data[:1] == b'Z' else data)
        _, base, query, _, context = ast.literal_eval(snap['key'])
        params = saved._query([None, None, query]) or {}
        if snap['format'] != saved.FORMAT or base != POV or context != [True, ''] or 'povil_retry=' in query \
                or params.get('mode') not in ('build_movie_list', 'build_tvshow_list') or saved._personal(params):
            continue
        one = everywhere({'items': snap['items'], 'calls': snap['calls']}, portable)
        for text in strings(one):
            if SECRET.search(text) or AN_ADDRESS.search(text):
                raise SystemExit('this may not leave the device: %s ... in %s' % (text[:60], params.get('action')))
        for ops in one['items']:
            for op in ops:
                if op[1] in ('setPlaycount', 'setLastPlayed', 'setResumePoint') and any(op[2]):
                    raise SystemExit('something was watched on that device: take the lists from a new one')
        lists[query] = one
        made = max(made, int(snap['created']))
    first = [q for q in lists if 'action=povil_community_movies&' in q]
    if len(first) != 1 or len(lists) < 20:
        raise SystemExit('%d lists, the first of the home %d times: is that device ready?' % (len(lists), len(first)))
    pack = {'format': saved.FORMAT, 'made': made, 'first': first[0], 'chart': {k: chart[k][:10] for k in ('movie', 'tv')}, 'lists': lists}
    FILE.write_bytes(lzma.compress(marshal.dumps(pack, 2), preset=9 | lzma.PRESET_EXTREME))
    return pack


def read():
    return marshal.loads(lzma.decompress(FILE.read_bytes()))


def asked(skin):
    """The lists that the home of this skin asks for, under the names they are saved by."""
    return {saved._asked([None, None, query]) for query in saved.skin_targets(str(skin))}


def lay(folder, skin):
    """What the app carries: lists.bin (each list can be read alone) and the chart they were made from, in POV's resources/first."""
    pack, folder = read(), Path(folder)
    if pack['format'] != saved.FORMAT:
        raise SystemExit('the saved lists are written in another way now (%s): take them again (first_lists.py)' % saved.FORMAT)
    known = asked(skin)
    if pack['first'] not in known:
        raise SystemExit("the home's first row has another address now: take the lists again (first_lists.py)")
    lists = {q: one for q, one in pack['lists'].items() if q in known}
    index, body = {'format': pack['format'], 'made': pack['made'], 'first': pack['first'], 'lists': {}}, b''
    for query, one in sorted(lists.items()):
        packed = zlib.compress(marshal.dumps(one, 2), 9)
        index['lists'][query] = (len(body), len(packed))
        body += packed
    head = marshal.dumps(index, 2)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / saved.BROUGHT_LISTS).write_bytes(saved.BROUGHT_MAGIC + len(head).to_bytes(4, 'little') + head + body)
    # ("at" is long ago: the Wizard asks for today's chart as soon as it runs)
    (folder / saved.BROUGHT_CHART).write_text(json.dumps({**pack['chart'], 'at': 0}), encoding='utf-8')
    return len(lists), len(pack['lists']) - len(lists), (time.time() - pack['made']) / 86400


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('what', choices=('take', 'say'))
    parser.add_argument('folder', nargs='?')
    args = parser.parse_args()
    pack = take(args.folder) if args.what == 'take' else read()
    print('%s: %d KB, made %s' % (FILE.name, FILE.stat().st_size >> 10, time.strftime('%Y-%m-%d %H:%M', time.localtime(pack['made']))))
    for query, one in sorted(pack['lists'].items()):
        print('%4d  %s' % (len(one['items']), re.sub(r'&(name|query)=[^&]*', '', query)[:150]))
