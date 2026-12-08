"""Build the Wizard's episode_order.json: the series whose TMDb seasons merged two-part episodes, and the release
numbers (the aired order -- IMDb's, TVDB's, the files') of their episodes (patches/pov_episode_order.py).

For each series: TMDb's seasons beside TVmaze's (aired order, public, no key), aired episodes only. A season where
TVmaze has more episodes is aligned by air date -- each TMDb episode is one TVmaze episode (aired within 3 days of it)
or two consecutive ones aired with it (within a day: a two-part episode); the alignment with the fewest merges that
covers both lists exactly. A season that does not align is left out (played as it always was). Only the episodes
whose numbers differ are written.

TVmaze only finds the candidates: it often cuts a double-length episode in two where the files do not (The Good
Place S02E01, Shrinking S03E01 -- one episode on TVDB and IMDb, two on TVmaze; 0.5.72 searched those seasons one
episode too far). A season is kept only when TVDB's official order -- the one the files are named by -- has
TVmaze's count and TVmaze's names at the release numbers of every merged episode (its public season page, no key).

    TMDB_API_KEY=... python tools/episode_order_build.py [--top 1000] [--ids 1668,1400] [--out PATH]

The key is read from the environment (or --key-file, a file holding just the key) and never printed.
"""
import argparse
import datetime
import difflib
import html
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
TVDB = 'https://thetvdb.com/'
AGENT = {'User-Agent': 'episode-order-build'}
# classic series the top lists may miss (sitcoms with two-part episodes)
EXTRA = (1668, 1400, 2316, 1418, 1421, 1434, 1622, 4556, 1100, 456, 2190, 4614, 1408, 60735, 1403, 2691, 1667,
         4087, 46952, 63174, 615, 1395, 1396, 2288, 4194, 1405, 1416, 1399, 1398, 4607, 2734)
# series whose names pass but the files do not follow TVmaze's split (reviewed by hand, 8 Dec 2026): left out
LEFT_OUT = {
    1998: 'Moonlighting: a feature-length pilot TVmaze cut in two, both halves named "Moonlighting"',
    2527: 'Emmerdale: a daily soap, its same-day double episodes are not two-parters the files split',
    4318: 'Night Gallery: an anthology, TVmaze lists the segments of one episode on their own',
    46195: 'Monogatari: anime, the files follow the fansub numbering, not TVmaze\'s',
    57389: 'Klondike: another cut of the miniseries (three nights on TMDb, six hours on TVmaze)',
    84910: 'The Masked Singer: a two-hour finale TVmaze cut in two, both halves named "Finale"',
}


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

    def gap(x, y):
        return abs((x - y).days)
    # best[i][j]: (the fewest merges, then the fewest days apart) that align a[i:] with b[j:] (None: impossible).
    # The days decide between merges of the same count: Dr. Quinn's two-hour pilot (1 Jan) is TVmaze's "Pilot (1)"
    # and "Pilot (2)" (1 Jan), not "Pilot (2)" with the next day's "Epidemic".
    best = [[None] * (m + 1) for _ in range(n + 1)]
    choice = {}
    best[n][m] = (0, 0)
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            options = []
            if _near(a[i][1], b[j][1], 3) and best[i + 1][j + 1] is not None:
                rest = best[i + 1][j + 1]
                options.append(((rest[0], rest[1] + gap(a[i][1], b[j][1])), 1))
            if (j + 1 < m and _near(a[i][1], b[j][1], 1) and _near(a[i][1], b[j + 1][1], 1)
                    and best[i + 1][j + 2] is not None):
                rest = best[i + 1][j + 2]
                options.append(((rest[0] + 1, rest[1] + gap(a[i][1], b[j][1]) + gap(a[i][1], b[j + 1][1])), 2))
            best[i][j] = min(options)[0] if options else None
            choice[(i, j)] = min(options)[1] if options else None
    if best[0][0] is None:
        return None
    out, i, j = {}, 0, 0
    while i < n:
        take = choice[(i, j)]
        out[a[i][0]] = [b[k][0] for k in range(j, j + take)]
        j += take
        i += 1
    return out


def _base(name):
    name = re.sub(r'\(\s*\d+\s*\)|\bpart\s*(\d+|one|two|i+)\b', '', (name or '').lower())
    return re.sub(r'[^\w]+', ' ', name).strip()


PART = re.compile(r'\(\s*\d\s*\)|\bpart\b', re.I)


def parts_named(first, second, tmdb_name=''):
    """Two TVmaze episodes one TMDb episode covers are a two-part episode by their names: "(1)" / "Part 2" on both, or
    the same name (La Reina del Sur's or El Chapo's chapters are not: another cut of the series, left out). A part
    beside an episode of another name is not one either (a recap before "Live Finale, Part 2", a special's "Part 1"
    after a season's last episode, "Bootcamp: Part 2" with "Judges' Houses")."""
    a, b, t = _base(first), _base(second), _base(tmdb_name)
    marked = (bool(PART.search(first or '')), bool(PART.search(second or '')))
    if all(marked):
        return True
    # one name marked, or none: the same name, or both inside TMDb's name of the merged episode
    return bool(a) and bool(b) and (a == b or (bool(t) and a in t and b in t))


def tvdb_names(page, season):
    """{episode: name} of one season from TVDB's official-order season page (None: no such page)."""
    if not page:
        return None
    rows = re.findall(r'<td>S(\d+)E(\d+)</td>\s*<td>\s*<a [^>]*>\s*(.*?)\s*</a>', page, re.S)
    return {int(e): html.unescape(n).strip() for s, e, n in rows if int(s) == int(season)} or None


def _same_name(x, y):
    """One episode's name on TVDB and on TVmaze ("Chandler and Monica's Wedding (1)" / "Monica and Chandler's
    Wedding, Part 1"; "A Regular Epic Final Battle (3)" / "A Regular Show Epic Final Battle: The Power (Part 3)")."""
    x, y = _base(x), _base(y)
    if not x or not y:
        return False
    wx, wy = set(x.split()), set(y.split())
    return (x == y or x in y or y in x or wx <= wy or wy <= wx
            or difflib.SequenceMatcher(None, x, y).ratio() > 0.8)


def files_split(tvdb, tvm_names, mapping):
    """TVDB's official order (the files') splits the season as TVmaze does: the same count of episodes, and at the
    release numbers of every merged TMDb episode the episodes TVmaze has there (tvm_names: {episode: name})."""
    if not tvdb or len(tvdb) != len(tvm_names):
        return False
    return all(_same_name(tvdb.get(r), tvm_names.get(r)) for rel in mapping.values() if len(rel) == 2 for r in rel)


def changed(mapping):
    """Only the episodes whose numbers differ ({"15": [15, 16], "16": [17]})."""
    return {str(k): v for k, v in sorted(mapping.items()) if v != [k]}


class Client(object):
    def __init__(self, key, pause=0.55):
        self.key, self.pause, self.slugs = key, pause, {}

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

    def _page(self, url):
        """(final address, text) of a web page, (None, None) when it cannot be read."""
        for attempt in range(3):
            try:
                time.sleep(self.pause)
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as r:
                    return r.geturl(), r.read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None, None
                time.sleep(3 * (attempt + 1))
            except (urllib.error.URLError, OSError):
                time.sleep(2)
        return None, None

    def tvdb_season(self, tvdb_id, season):
        """{episode: name} of TVDB's official order for one season (None: not found)."""
        if not tvdb_id:
            return None
        if tvdb_id not in self.slugs:
            final, _ = self._page(TVDB + 'dereferrer/series/%s' % tvdb_id)
            slug = re.search(r'/series/([^/?#]+)', final or '')
            self.slugs[tvdb_id] = slug.group(1) if slug else None
        if not self.slugs[tvdb_id]:
            return None
        return tvdb_names(self._page(TVDB + 'series/%s/seasons/official/%s' % (self.slugs[tvdb_id], season))[1], season)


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
            tvm_names = {e: n for (s_, e), n in names.items() if s_ == number}
            if not files_split(client.tvdb_season(ext.get('tvdb_id'), number), tvm_names, mapping):
                continue                                     # the files keep TMDb's episode: nothing to change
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
        if tmdb_id in LEFT_OUT:
            continue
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
            'source': 'TMDb seasons aligned with TVmaze (aired order) by air date, kept where TVDB\'s official order '
                      'splits them the same; tools/episode_order_build.py',
            'shows': dict(sorted(shows.items(), key=lambda kv: int(kv[0])))}
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'), sort_keys=False)
        f.write('\n')
    print('%d series with merged episodes, of %d' % (len(shows), len(ids)))


if __name__ == '__main__':
    main()
