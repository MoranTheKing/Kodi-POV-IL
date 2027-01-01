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
    TMDB_API_KEY=... python tools/episode_order_build.py --all --state PATH [--out PATH]

--all checks every series on TVmaze that has a TVDB or IMDb id (about 68,000 in Dec 2026; TVmaze allows 20 calls in
10 s, so about 8 hours), then the --top list for any series TVmaze's index did not lead to. --state keeps the progress:
the same command again continues where it stopped.

The key is read from the environment (or --key-file, a file holding just the key) and never printed.
"""
import argparse
import concurrent.futures
import datetime
import difflib
import html
import json
import os
import re
import sys
import threading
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
    42680: 'Sitio do Picapau Amarelo: a daily serial, every chapter one title + "(n)"; TMDb lacks the last one',
}
# web-era children's series whose every TMDb episode is "A / B", two segments TVmaze and TVDB number on their own: the
# platform's unit (and so a WEB file, often named by the platform's count) is TMDb's -- the split could shift whole
# seasons (0.5.75's reviewer); the broadcast-era ones (Clifford's Puppy Days, Mighty Mouse ...) stay
WEB_SEGMENTS = 'web-era segments: the files may follow the platform\'s "A / B" episodes, not TVDB\'s segments'
LEFT_OUT.update((tmdb_id, WEB_SEGMENTS) for tmdb_id in (
    111834, 112148, 133152, 156746, 195352,      # Apple TV+: Stillwater, Doug Unplugs, Get Rolling with Otis,
                                                 # Pretzel and the Puppies, Pinecone & Pony
    158694, 235995,                              # Netflix: Big Tree City, Hot Wheels Let's Race
    68046, 77379))                               # PBS (web era): Nature Cat, Pinkalicious & Peterrific


# seasons where TVDB keeps one episode and nearly all the files are cut as on TVmaze (names and counts of the releases looked at by hand,
# 1 Jan 2027, after a viewer: "Lost, season 1: episode 25 is missing"): 71 files of Lost S01E25 beside 80 of S01E24; "Children of
# Jamestown" is S01E03 in 17 files of 18, and TMDb's second. The other seasons that TVDB took out on 8 Dec 2026 stay out: theirs are not.
BY_THE_FILES = {
    1516: (1, 4),       # The A-Team
    4607: (1,),         # Lost
    32754: (1,),        # Terra Nova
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


def by_name(mapping, tmdb_names, tvm_names):
    """The air dates put TMDb's episodes on TVmaze's in order; where TMDb has two the other way round (Deep Space
    Nine S04: "Little Green Men" on 6 Nov, "Starship Down" on 13 Nov -- the other way on TVmaze and TVDB, the files'
    order), the names put each on its own. Only when every single episode whose name differs finds exactly one of
    the others' places by name; else the dates' order stays."""
    single = {ep: rel[0] for ep, rel in mapping.items() if len(rel) == 1}
    wrong = [ep for ep, r in sorted(single.items())
             if tmdb_names.get(ep) and tvm_names.get(r) and not _same_name(tmdb_names[ep], tvm_names[r])]
    places = sorted(single[ep] for ep in wrong)
    moved = {}
    for ep in wrong:
        hits = [r for r in places if _same_name(tmdb_names[ep], tvm_names.get(r))]
        if len(hits) != 1:
            return mapping
        moved[ep] = hits[0]
    if sorted(moved.values()) != places:
        return mapping
    out = dict(mapping)
    out.update((ep, [r]) for ep, r in moved.items())
    return out


def changed(mapping):
    """Only the episodes whose numbers differ ({"15": [15, 16], "16": [17]})."""
    return {str(k): v for k, v in sorted(mapping.items()) if v != [k]}


class Pace(object):
    """One call every `interval` seconds, across threads."""
    def __init__(self, interval):
        self.interval, self.lock, self.next = interval, threading.Lock(), 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.interval
        time.sleep(max(0.0, at - now))


class Client(object):
    def __init__(self, key, pause=0.55):
        self.key, self.pause, self.slugs = key, pause, {}
        self.tvm_pace, self.page_pace, self.tmdb_pace = Pace(pause), Pace(pause), Pace(0.05)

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
        raise RuntimeError('no answer')                      # not "nothing there": the series is skipped, not empty

    def tmdb(self, path, **params):
        self.tmdb_pace.wait()
        params['api_key'] = self.key
        return self._get(TMDB + path + '?' + urllib.parse.urlencode(params))

    def tvmaze(self, path):
        self.tvm_pace.wait()                                 # TVmaze: 20 calls in 10 s
        return self._get(TVMAZE + path)

    def _page(self, url):
        """(final address, text) of a web page, (None, None) when it cannot be read."""
        for attempt in range(3):
            try:
                self.page_pace.wait()
                with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as r:
                    return r.geturl(), r.read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None, None
                time.sleep(3 * (attempt + 1))
            except (urllib.error.URLError, OSError):
                time.sleep(2)
        raise RuntimeError('TVDB did not answer')            # skipped, not "TVDB keeps it whole"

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


def show_order(client, tmdb_id, today=None, tvm=None):
    """{season: changed mapping} for one series ({} when nothing differs or it cannot be told). tvm: the series' TVmaze
    show when already known (--all), else it is looked up by TMDb's IMDb / TVDB id."""
    show = client.tmdb('tv/%d' % tmdb_id, append_to_response='external_ids')
    if not show:
        return {}
    if not any((s.get('season_number') or 0) > 0 and (s.get('episode_count') or 0) > 0
               for s in show.get('seasons') or []):
        return {}                                            # no episodes on TMDb: nothing to align
    ext = show.get('external_ids') or {}
    if tvm is None:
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
    # a season where TVmaze lists one number twice (Half & Half's 2x10, every Wild Kingdom episode of seasons 3-19):
    # its numbering cannot be told -- 0.5.75's first --all run made "two parts" of one episode there
    repeated = {s for s, eps in tvm_by_season.items() if len({e for e, _ in eps}) != len(eps)}
    out = {}
    for s in show.get('seasons') or []:
        number = s.get('season_number')
        if (not number or number not in tvm_by_season or number in repeated
                or len(tvm_by_season[number]) <= (s.get('episode_count') or 0)):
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
            mapping = by_name(mapping, tmdb_names, tvm_names)
            # TMDb's TVDB id, else TVmaze's (a wrong one is harmless: its counts and names do not match)
            tvdb_id = ext.get('tvdb_id') or (tvm.get('externals') or {}).get('thetvdb')
            if number not in BY_THE_FILES.get(int(tmdb_id), ()) and not files_split(client.tvdb_season(tvdb_id, number), tvm_names, mapping):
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


def tvmaze_index(client):
    """Every show on TVmaze (its index, 250 a page), the most followed first."""
    shows, page = [], 0
    while True:
        data = client.tvmaze('shows?page=%d' % page)
        if data is None:                                     # 404: past the last page
            break
        shows.extend(data)
        page += 1
    return sorted(shows, key=lambda s: -(s.get('weight') or 0))


def tmdb_for(client, tvm):
    """TMDb's id of a TVmaze show, by its TVDB id, else its IMDb id (None: not on TMDb)."""
    ext = tvm.get('externals') or {}
    for source, value in (('tvdb_id', ext.get('thetvdb')), ('imdb_id', ext.get('imdb'))):
        if value:
            found = (client.tmdb('find/%s' % value, external_source=source) or {}).get('tv_results') or []
            if found:
                return found[0]['id']
    return None


def _say(order):
    return ', '.join('season %s: %d' % (s, len(v)) for s, v in order.items())


def check_all(client, top, state_path, workers=6):
    """--all: every TVmaze show with a TVDB or IMDb id, then the `top` TMDb ids none of them led to.
    -> (shows, the count of TMDb series checked). Two TVmaze shows of one TMDb series are both tried until one finds
    merged episodes: a wrong pairing (another series of the same id, a year apart) does not keep the right one out."""
    state = {'tvmaze_done': [], 'tmdb_done': [], 'shows': {}}
    if state_path and os.path.exists(state_path):
        with open(state_path, encoding='utf-8') as f:
            state = json.load(f)
    tvm_done, tmdb_done, shows = set(state['tvmaze_done']), set(state['tmdb_done']), state['shows']
    lock, skipped = threading.Lock(), []

    def save():
        if not state_path:
            return
        with lock:
            data = {'tvmaze_done': sorted(tvm_done), 'tmdb_done': sorted(tmdb_done), 'shows': dict(shows)}
        with open(state_path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(state_path + '.tmp', state_path)

    def wanted(tmdb_id):
        with lock:
            return bool(tmdb_id) and tmdb_id not in LEFT_OUT and str(tmdb_id) not in shows

    def record(tmdb_id, order, tvm_id=None):
        with lock:
            if tvm_id is not None:
                tvm_done.add(tvm_id)
            if tmdb_id:
                tmdb_done.add(tmdb_id)
            if order and str(tmdb_id) not in shows:
                shows[str(tmdb_id)] = order
                print('%d: %s' % (tmdb_id, _say(order)), flush=True)

    def skip(what, exc):                                     # left undone: the next run with --state tries it again
        with lock:
            skipped.append(what)
        print('%s: skipped (%s)' % (what, exc if isinstance(exc, RuntimeError) else type(exc).__name__), flush=True)

    def one(tvm):
        try:
            tmdb_id = tmdb_for(client, tvm)
            order = show_order(client, tmdb_id, tvm=tvm) if wanted(tmdb_id) else {}
        except Exception as exc:
            skip('tvmaze %s' % tvm.get('id'), exc)
            return
        record(tmdb_id, order, tvm['id'])

    index = [s for s in tvmaze_index(client) if (s.get('externals') or {}).get('thetvdb')
             or (s.get('externals') or {}).get('imdb')]
    todo = [s for s in index if s['id'] not in tvm_done]
    print('TVmaze: %d shows with a TVDB or IMDb id, %d to check' % (len(index), len(todo)), flush=True)
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for n, _ in enumerate(pool.map(one, todo), 1):
            if n % 500 == 0:
                save()
                print('... %d of %d, %d series' % (n, len(todo), len(shows)), flush=True)
    save()
    rest = [i for i in top_ids(client, top) + list(EXTRA) if i not in tmdb_done]
    print("TMDb top list: %d series TVmaze's index did not lead to" % len(rest), flush=True)
    for tmdb_id in rest:
        try:
            order = show_order(client, tmdb_id) if wanted(tmdb_id) else {}
        except Exception as exc:
            skip(str(tmdb_id), exc)
            continue
        record(tmdb_id, order)
    save()
    if skipped:
        print('%d skipped (no answer): run the same command again to check them' % len(skipped), flush=True)
    return shows, len(tmdb_done)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--top', type=int, default=1000)
    ap.add_argument('--ids', default='')
    ap.add_argument('--all', action='store_true', help='every TVmaze series with a TVDB or IMDb id (hours)')
    ap.add_argument('--state', help='--all: the progress file (run again to continue)')
    ap.add_argument('--key-file')
    ap.add_argument('--out', default=OUT)
    args = ap.parse_args(argv)
    key = os.environ.get('TMDB_API_KEY', '').strip()
    if args.key_file:
        with open(args.key_file, encoding='utf-8') as f:
            key = f.read().strip()
    if not key:
        sys.exit('TMDB_API_KEY is not set')
    client = Client(key, pause=0.5 if args.all else 0.55)
    if args.all:
        shows, checked = check_all(client, args.top, args.state)
    else:
        ids = [int(x) for x in args.ids.split(',') if x.strip()] or top_ids(client, args.top)
        ids += [i for i in EXTRA if i not in ids and not args.ids]
        shows, checked = {}, len(ids)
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
                print('%d: %s' % (tmdb_id, _say(order)))
            if n % 100 == 0:
                print('... %d of %d' % (n, len(ids)))
    data = {'built': datetime.date.today().isoformat(), 'series_checked': checked,
            'source': 'TMDb seasons aligned with TVmaze (aired order) by air date, kept where TVDB\'s official order '
                      'splits them the same; tools/episode_order_build.py',
            'shows': dict(sorted(shows.items(), key=lambda kv: int(kv[0])))}
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'), sort_keys=False)
        f.write('\n')
    print('%d series with merged episodes, of %d' % (len(shows), checked))


if __name__ == '__main__':
    main()
