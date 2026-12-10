"""Build the Wizard's season_order.json: the series whose TMDb seasons are cut otherwise than the release's, and the
release numbers of their episodes (patches/pov_episode_order.py; Umbrella: patches/umbrella_release.py).

A viewer, Dec 2026: "why is there no Lupin season 4 in POV? Stremio has it". TMDb cut Lupin into 3 seasons (Netflix's
Parts 1+2, 3, 4); IMDb -- Cinemeta, the numbers Torrentio, Comet and AIOStreams look an episode up by -- and the files
into 4, so the search for TMDb's S03E01 brought Part 3's S03E01. Many anime the same way: TMDb lists two or three
cours as one season (Frieren's S01E38 is IMDb's and the files' S02E10).

For each series: TMDb's seasons beside Cinemeta's (public, no key). Only when they are cut differently: TMDb's aired
regular episodes and Cinemeta's, the same count, paired in order, each pair aired within a day of the other. The files
are weighed at numbers only one numbering has (evidence_points): kept when Torrentio's streams for the release numbers
of the last moved episode TMDb's numbering lacks are mostly (at least half, at least 3) named by those numbers, and
more of them than of the streams named by TMDb's numbers of the last moved episode the release lacks. Foyle's War,
Dec 2026: its release S08E03 is TMDb's S8E3 too, and most files there were TMDb's ("Sunflower", not "Elise"); at
S05E03 3 files follow IMDb, at S09E03 8 follow TMDb -- left out. Only the episodes whose numbers differ are written;
a series in episode_order.json (two-part episodes) is left to that table.

    TMDB_API_KEY=... python tools/season_order_build.py [--top 3000] [--ids 96677,79242] [--state PATH] [--out PATH]
    TMDB_API_KEY=... python tools/season_order_build.py --all --state PATH [--recheck-kept] [--out PATH]

--all: the --top list, then every series on TVmaze with an IMDb id (49,565 in Dec 2026; each found on TMDb by its
TVDB / IMDb id), about 9 hours; a series with fewer than 8 episodes on TMDb is not asked further.
--recheck-kept: the series of the state that came as far as their files (kept or not) are asked again -- new episodes
of a series still airing, or a changed rule; the rest of the state is kept.

The key is read from the environment (or --key-file) and never printed. --state keeps the progress (run again to
continue).
"""
import argparse
import datetime
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

def _sibling(name):
    """A module beside this one, loaded by its path: sys.path is left alone (the test discovery imports this file,
    and tools/ holds test_*.py names of its own)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('povil_' + name, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                                name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eob = _sibling('episode_order_build')   # its TMDb client, pacing and the most-voted list

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCHES = os.path.join(ROOT, 'plugin.program.kodipovilwizard', 'resources', 'libs', 'patches')
OUT = os.path.join(PATCHES, 'season_order.json')
CINEMETA = 'https://v3-cinemeta.strem.io/meta/series/%s.json'
TORRENTIO = 'https://torrentio.strem.fun/stream/series/%s:%d:%d.json'
AGENT = {'User-Agent': 'season-order-build'}
EVIDENCE = (0.5, 3)          # share and count of Torrentio's streams named by the release numbers
MIN_EPISODES = 8             # fewer on TMDb: not asked further (a season cut otherwise needs more)
# reviewed by hand: {tmdb_id: why left out}
LEFT_OUT = {}

_cine_pace, _tio_pace = eob.Pace(0.25), eob.Pace(0.5)


def _json(url, pace):
    for attempt in range(3):
        pace.wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            time.sleep(3 * (attempt + 1))
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(2)
    raise RuntimeError('no answer')


def _day(text):
    try:
        return datetime.date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def pair(tmdb_eps, release_eps):
    """{tmdb season: {episode: [release season, release episode]}} of the episodes whose numbers differ, when the two
    lists ((season, episode, air date), aired, in order) pair one to one within a day; None when they do not."""
    if not tmdb_eps or len(tmdb_eps) != len(release_eps):
        return None
    moved = {}
    for (s, e, d), (rs, re_, rd) in zip(tmdb_eps, release_eps):
        if not d or not rd or abs((d - rd).days) > 1:
            return None
        if (s, e) != (rs, re_):
            moved.setdefault(str(s), {})[str(e)] = [rs, re_]
    return moved or None


def named(streams, season, episode):
    """How many of Torrentio's streams (their titles) are named SxxEyy / NxEE by these numbers."""
    pat = re.compile(r'(?<!\d)s0*%d[ ._-]?e0*%d(?!\d)|(?<!\d)%dx0*%d(?!\d)' % (season, episode, season, episode), re.I)
    return sum(1 for st in streams or [] if pat.search(st.get('title') or ''))


def evidence_points(moved, tmdb_counts, release_counts):
    """(release points, TMDb points), the last first: the release numbers of the moved episodes TMDb's numbering
    lacks (a file named so can only follow the release), and TMDb's numbers of the moved episodes the release's
    numbering lacks (a file named so can only follow TMDb); empty where every moved episode's numbers are in the other
    numbering too."""
    tm, rel = dict(tmdb_counts), dict(release_counts)
    release_pts, tmdb_pts = [], []
    for season in sorted(moved, key=int):
        for episode in sorted(moved[season], key=int):
            rs, re_ = moved[season][episode]
            if rs not in tm or re_ > tm[rs]:
                release_pts.append((rs, re_))
            ts, te = int(season), int(episode)
            if ts not in rel or te > rel[ts]:
                tmdb_pts.append((ts, te))
    return release_pts[::-1], tmdb_pts[::-1]


def weigh(imdb, points):
    """(named, streams, point): Torrentio's streams of the last of the points it has streams for -- an episode aired
    this week may have none yet (up to 3 asked) -- and how many are named by its numbers. A point Torrentio refuses
    (429, Dec 2026: kept for that one address a while, its neighbours answered) is passed over the same way; when it
    answers none of them, the series is skipped (--recheck-kept asks it again)."""
    answered = refused = None
    for point in points[:3]:
        try:
            streams = (_json(TORRENTIO % (imdb, point[0], point[1]), _tio_pace) or {}).get('streams') or []
        except RuntimeError as exc:
            refused = exc
            continue
        if streams:
            return named(streams, *point), streams, point
        answered = answered or point
    if answered is None:
        raise refused
    return 0, [], answered


def show_moves(client, tmdb_id, today, skip=()):
    """(status, record): 'kept' with {'name', 'imdb', 'tmdb_seasons', 'release_seasons', 'files', 'map'}."""
    if str(tmdb_id) in skip:
        return 'in episode_order.json', None
    show = client.tmdb('tv/%d' % tmdb_id, append_to_response='external_ids')
    if not show:
        return 'no tmdb', None
    imdb = (show.get('external_ids') or {}).get('imdb_id')
    if not imdb:
        return 'no imdb', None
    tm_counts = [(s['season_number'], s.get('episode_count') or 0) for s in show.get('seasons') or []
                 if (s.get('season_number') or 0) > 0 and (s.get('episode_count') or 0) > 0]
    if sum(c for _s, c in tm_counts) < MIN_EPISODES:
        return 'too few episodes', None
    meta = (_json(CINEMETA % imdb, _cine_pace) or {}).get('meta') or {}
    vids = [v for v in meta.get('videos') or [] if (v.get('season') or 0) > 0 and v.get('episode')]
    counts = {}
    for v in vids:
        counts[int(v['season'])] = counts.get(int(v['season']), 0) + 1
    if not vids or [c for _s, c in tm_counts] == [counts[s] for s in sorted(counts)]:
        return 'same seasons', None
    if abs(sum(c for _s, c in tm_counts) - len(vids)) > 3:
        return 'other totals', None
    tmdb_eps = []
    for number, _count in tm_counts:
        season = client.tmdb('tv/%d/season/%d' % (tmdb_id, number)) or {}
        for e in season.get('episodes') or []:
            d = _day(e.get('air_date'))
            if d and d <= today and (e.get('episode_type') or 'standard') in ('standard', 'finale', 'mid_season'):
                tmdb_eps.append((number, int(e['episode_number']), d))
    tmdb_eps.sort()
    release_eps = sorted((int(v['season']), int(v['episode']), _day(v.get('released'))) for v in vids
                         if _day(v.get('released')) and _day(v.get('released')) <= today)
    moved = pair(tmdb_eps, release_eps)
    if not moved:
        return 'not paired', None
    record = {'name': show.get('name'), 'imdb': imdb, 'tmdb_seasons': tm_counts,
              'release_seasons': sorted(counts.items()), 'files': '', 'map': moved}
    release_pts, tmdb_pts = evidence_points(moved, tm_counts, counts.items())
    if not release_pts:
        return 'evidence ambiguous', record
    hits, streams, (rs, re_) = weigh(imdb, release_pts)
    record['files'] = '%d of %d named S%02dE%02d' % (hits, len(streams), rs, re_)
    tmdb_hits = 0
    if tmdb_pts:
        tmdb_hits, tmdb_streams, (ts, te) = weigh(imdb, tmdb_pts)
        record['files'] += ", TMDb's %d of %d named S%02dE%02d" % (tmdb_hits, len(tmdb_streams), ts, te)
    if hits < EVIDENCE[1] or hits < EVIDENCE[0] * len(streams):
        return 'files not named so', record
    if tmdb_hits >= hits:
        return 'files follow TMDb', record
    return 'kept', record


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--top', type=int, default=3000)
    ap.add_argument('--ids', default='')
    ap.add_argument('--all', action='store_true', help='every TVmaze series with an IMDb id too (hours)')
    ap.add_argument('--recheck-kept', action='store_true',
                    help="ask again the series of the state that came as far as their files")
    ap.add_argument('--state')
    ap.add_argument('--key-file')
    ap.add_argument('--out', default=OUT)
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')     # 【OSHI NO KO】 on a Windows console
    except (AttributeError, ValueError):
        pass
    key = os.environ.get('TMDB_API_KEY', '').strip()
    if args.key_file:
        with open(args.key_file, encoding='utf-8') as f:
            key = f.read().strip()
    if not key:
        sys.exit('TMDB_API_KEY is not set')
    client = eob.Client(key)
    today = datetime.date.today()
    with open(os.path.join(PATCHES, 'episode_order.json'), encoding='utf-8') as f:
        skip = set((json.load(f) or {}).get('shows', {}))
    ids = [int(x) for x in args.ids.split(',') if x.strip()] or eob.top_ids(client, args.top)
    tvm_shows = []
    if args.all:
        tvm_shows = [s for s in eob.tvmaze_index(client) if (s.get('externals') or {}).get('imdb')]
        print('TVmaze: %d series with an IMDb id' % len(tvm_shows), flush=True)
    state = {}
    if args.state and os.path.exists(args.state):
        with open(args.state, encoding='utf-8') as f:
            state = json.load(f)
    if args.recheck_kept:
        again = [k for k, v in state.items() if not k.startswith('tvm:')
                 and (v.get('record') or str(v.get('status', '')).startswith('skipped'))]
        for k in again:
            del state[k]
        known = set(ids)
        ids += [int(k) for k in again if int(k) not in known]   # without --all too (most came by TVmaze)
        print('asked again: %d' % len(again), flush=True)
    lock = threading.Lock()

    def one(tmdb_id):
        if str(tmdb_id) in state or tmdb_id in LEFT_OUT:
            return
        try:
            status, record = show_moves(client, tmdb_id, today, skip)
        except Exception as exc:
            status, record = 'skipped (%s)' % type(exc).__name__, None
        with lock:
            state[str(tmdb_id)] = {'status': status, 'record': record}
            if status == 'kept':
                print('%d: %s %s -> %s (%s)' % (tmdb_id, record['name'], record['tmdb_seasons'],
                                               record['release_seasons'], record['files']), flush=True)
            if args.state and len(state) % 50 == 0:
                with open(args.state, 'w', encoding='utf-8') as f:
                    json.dump(state, f, ensure_ascii=False)
    def by_tvmaze(tvm):
        key = 'tvm:%s' % tvm.get('id')
        if key in state:
            tmdb_id = state[key].get('tmdb')
        else:
            try:
                tmdb_id = eob.tmdb_for(client, tvm)
            except Exception:
                return
            with lock:
                state[key] = {'tmdb': tmdb_id}
        if tmdb_id:
            one(int(tmdb_id))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, ids))
        list(pool.map(by_tvmaze, tvm_shows))
    if args.state:
        with open(args.state, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False)
    kept = {k: v['record'] for k, v in state.items()
            if not k.startswith('tvm:') and v.get('status') == 'kept' and int(k) not in LEFT_OUT}
    data = {'built': today.isoformat(), 'series_checked': sum(1 for k in state if not k.startswith('tvm:')),
            'source': "TMDb's aired episodes paired in order with IMDb's (Cinemeta) by air date, kept where Torrentio's "
                      "files are named by IMDb's numbers; tools/season_order_build.py",
            'names': {k: '%s: TMDb %s, release %s' % (v['name'], v['tmdb_seasons'], v['release_seasons'])
                      for k, v in sorted(kept.items(), key=lambda kv: int(kv[0]))},
            'shows': {k: v['map'] for k, v in sorted(kept.items(), key=lambda kv: int(kv[0]))}}
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
    statuses = {}
    for k, v in state.items():
        if not k.startswith('tvm:'):
            statuses[v.get('status')] = statuses.get(v.get('status'), 0) + 1
    print(', '.join('%s %d' % (s, n) for s, n in sorted(statuses.items(), key=lambda x: -x[1])))
    print('%d series with seasons cut otherwise, of %d' % (len(kept), data['series_checked']))


if __name__ == '__main__':
    main()
