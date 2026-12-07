"""Build the Wizard's episode_order.json: the series whose TMDb seasons merged two-part episodes, and the release
numbers (the aired order -- IMDb's, TVDB's, the files') of their episodes (patches/pov_episode_order.py).

For each series: TMDb's seasons beside TVmaze's (aired order, public, no key), aired episodes only. A season where
TVmaze has more episodes is aligned by air date -- each TMDb episode is one TVmaze episode (aired within 3 days of it)
or two consecutive ones aired with it (within a day: a two-part episode); the alignment with the fewest merges that
covers both lists exactly. A season that does not align is left out (played as it always was). Only the episodes
whose numbers differ are written.

    TMDB_API_KEY=... python tools/episode_order_build.py [--top 1000] [--ids 1668,1400] [--out PATH]

The key is read from the environment (or --key-file, a file holding just the key) and never printed.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'plugin.program.kodipovilwizard', 'resources', 'libs', 'patches', 'episode_order.json')
TMDB = 'https://api.themoviedb.org/3/'
TVMAZE = 'https://api.tvmaze.com/'
AGENT = {'User-Agent': 'episode-order-build'}
# classic series the top lists may miss (sitcoms with two-part episodes)
EXTRA = (1668, 1400, 2316, 1418, 1421, 1434, 1622, 4556, 1100, 456, 2190, 4614, 1408, 60735, 1403, 2691, 1667,
         4087, 46952, 63174, 615, 1395, 1396, 2288, 4194, 1405, 1416, 1399, 1398, 4607, 2734)


def _day(value):
    try:
        return datetime.date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except (TypeError, ValueError):
        return None


def _near(a, b, slack):
    return a is not None and b is not None and abs((a - b).days) <= slack


def align(tmdb_eps, tvm_eps, today=None):
    """tmdb_eps / tvm_eps: [(episode, air_date)] of one season. -> {tmdb_episode: [release episodes]} for the aired
    episodes, or None when they cannot be aligned (or TVmaze has no more episodes than TMDb)."""
    today = today or datetime.date.today()
    a = [(e, _day(d)) for e, d in sorted(tmdb_eps) if _day(d) and _day(d) <= today]
    b = [(e, _day(d)) for e, d in sorted(tvm_eps) if _day(d) and _day(d) <= today]
    n, m = len(a), len(b)
    if not n or m <= n or m > 2 * n:
        return None
    # best[i][j]: the fewest merges that align a[i:] with b[j:] (None: impossible)
    best = [[None] * (m + 1) for _ in range(n + 1)]
    best[n][m] = 0
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            options = []
            if _near(a[i][1], b[j][1], 3) and best[i + 1][j + 1] is not None:
                options.append(best[i + 1][j + 1])
            if (j + 1 < m and _near(a[i][1], b[j][1], 1) and _near(a[i][1], b[j + 1][1], 1)
                    and best[i + 1][j + 2] is not None):
                options.append(best[i + 1][j + 2] + 1)
            best[i][j] = min(options) if options else None
    if best[0][0] is None:
        return None
    out, i, j = {}, 0, 0
    while i < n:
        if _near(a[i][1], b[j][1], 3) and best[i + 1][j + 1] is not None and best[i][j] == best[i + 1][j + 1]:
            out[a[i][0]] = [b[j][0]]
            j += 1
        else:
            out[a[i][0]] = [b[j][0], b[j + 1][0]]
            j += 2
        i += 1
    return out


def _base(name):
    name = re.sub(r'\(\s*\d+\s*\)|\bpart\s*(\d+|one|two|i+)\b', '', (name or '').lower())
    return re.sub(r'[^\w]+', ' ', name).strip()


def parts_named(first, second, tmdb_name=''):
    """Two TVmaze episodes one TMDb episode covers are a two-part episode by their names: "(1)" / "Part 2", or the
    same name (La Reina del Sur's or El Chapo's chapters are not: another cut of the series, left out)."""
    if re.search(r'\(\s*\d\s*\)|\bpart\b', '%s %s' % (first, second), re.I):
        return True
    a, b = _base(first), _base(second)
    return bool(a) and (a == b or (bool(_base(tmdb_name)) and a in _base(tmdb_name) and b in _base(tmdb_name)))


def changed(mapping):
    """Only the episodes whose numbers differ ({"15": [15, 16], "16": [17]})."""
    return {str(k): v for k, v in sorted(mapping.items()) if v != [k]}


class Client(object):
    def __init__(self, key, pause=0.55):
        self.key, self.pause = key, pause

    def _get(self, url, headers=None):
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers=headers or AGENT)
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read().decode('utf-8'))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                if exc.code == 429:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise RuntimeError('HTTP %s' % exc.code)    # (never the address: it holds the key)
            except (urllib.error.URLError, OSError):
                time.sleep(2)
        return None

    def tmdb(self, path, **params):
        params['api_key'] = self.key
        return self._get(TMDB + path + '?' + urllib.parse.urlencode(params))

    def tvmaze(self, path):
        time.sleep(self.pause)                               # TVmaze: 20 calls in 10 s
        return self._get(TVMAZE + path)


def show_order(client, tmdb_id, today=None):
    """{season: changed mapping} for one series ({} when nothing differs or it cannot be told)."""
    show = client.tmdb('tv/%d' % tmdb_id, append_to_response='external_ids')
    if not show:
        return {}
    ext = show.get('external_ids') or {}
    tvm = client.tvmaze('lookup/shows?imdb=%s' % ext['imdb_id']) if ext.get('imdb_id') else None
    if not tvm and ext.get('tvdb_id'):
        tvm = client.tvmaze('lookup/shows?thetvdb=%s' % ext['tvdb_id'])
    if not tvm or not tvm.get('id'):
        return {}
    # the same series: its first year within a year of TMDb's
    y1, y2 = _day(show.get('first_air_date') or ''), _day(tvm.get('premiered') or '')
    if not y1 or not y2 or abs(y1.year - y2.year) > 1:
        return {}
    episodes = client.tvmaze('shows/%d/episodes' % tvm['id']) or []
    tvm_by_season, names = {}, {}
    for e in episodes:
        if e.get('number') is not None and e.get('type', 'regular') == 'regular' and e.get('season'):
            tvm_by_season.setdefault(int(e['season']), []).append((int(e['number']), e.get('airdate') or ''))
            names[(int(e['season']), int(e['number']))] = e.get('name') or ''
    out = {}
    for s in show.get('seasons') or []:
        number = s.get('season_number')
        if not number or number not in tvm_by_season or len(tvm_by_season[number]) <= (s.get('episode_count') or 0):
            continue
        season = client.tmdb('tv/%d/season/%d' % (tmdb_id, number))
        if not season:
            continue
        tmdb_names = {e['episode_number']: e.get('name') or '' for e in season.get('episodes') or []}
        mapping = align([(e['episode_number'], e.get('air_date') or '') for e in season.get('episodes') or []],
                        tvm_by_season[number], today)
        if mapping and not all(parts_named(names.get((number, rel[0]), ''), names.get((number, rel[1]), ''),
                                           tmdb_names.get(ep, ''))
                               for ep, rel in mapping.items() if len(rel) == 2):
            continue                                         # not two-part episodes: another cut, left out
        if mapping and changed(mapping):
            out[str(number)] = changed(mapping)
    return out


def top_ids(client, count):
    ids, page = [], 1
    while len(ids) < count and page <= 500:
        data = client.tmdb('discover/tv', sort_by='vote_count.desc', page=page) or {}
        results = data.get('results') or []
        if not results:
            break
        ids.extend(r['id'] for r in results if r['id'] not in ids)
        page += 1
    return ids[:count]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--top', type=int, default=1000)
    ap.add_argument('--ids', default='')
    ap.add_argument('--key-file')
    ap.add_argument('--out', default=OUT)
    args = ap.parse_args(argv)
    key = os.environ.get('TMDB_API_KEY', '').strip()
    if args.key_file:
        with open(args.key_file, encoding='utf-8') as f:
            key = f.read().strip()
    if not key:
        sys.exit('TMDB_API_KEY is not set')
    client = Client(key)
    ids = [int(x) for x in args.ids.split(',') if x.strip()] or top_ids(client, args.top)
    ids += [i for i in EXTRA if i not in ids and not args.ids]
    shows = {}
    for n, tmdb_id in enumerate(ids, 1):
        try:
            order = show_order(client, tmdb_id)
        except Exception as exc:
            print('%d: skipped (%s)' % (tmdb_id, type(exc).__name__))
            continue
        if order:
            shows[str(tmdb_id)] = order
            print('%d: %s' % (tmdb_id, ', '.join('season %s: %d' % (s, len(v)) for s, v in order.items())))
        if n % 100 == 0:
            print('... %d of %d' % (n, len(ids)))
    data = {'built': datetime.date.today().isoformat(), 'series_checked': len(ids),
            'source': 'TMDb seasons aligned with TVmaze (aired order) by air date; tools/episode_order_build.py',
            'shows': dict(sorted(shows.items(), key=lambda kv: int(kv[0])))}
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'), sort_keys=False)
        f.write('\n')
    print('%d series with merged episodes, of %d' % (len(shows), len(ids)))


if __name__ == '__main__':
    main()
