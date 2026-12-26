# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
"""A subtitle's timing against the playing file's own tracks, as a staircase.

Copies of the same film or episode rarely differ by one shift or one clock.
They differ in the pieces between the parts: another length of black at every
act break, another logo in front, a recap that is there or not.  A subtitle
made for another copy is therefore late (or early) by an amount that stays the
same inside a part and changes only between two parts.  Field log, 21 Dec 2026
(Tulsa King S01E05): 0.15 s late in the first two minutes, then 0.6, 1.15, 1.6
and 2.1 s -- half a second more at every break.  No single shift fits that,
the "1.001 clock" that comes closest is not true either, and the check gave up
("unverified") on a subtitle whose every line has its place in the file.

The question asked here, for every line and every possible delay: how much
likelier are the starts of the file's own track if this line belongs at this
delay than if it has nothing to do with it?  (The logarithm of that ratio; a
line without a counterpart costs a little, a start that fits gives a lot.)
The best path over all the lines, where every change of delay has to be paid
for, is the map.  A subtitle of another episode or another film pays more than
it finds: its score is negative, line for line, on every real pair measured
(tests/test_sync_stairs.py).

Everywhere: subtitle time = scale * file time + offset (ms).
Pure standard library: runs inside Kodi's Python on a TV box as well.
"""
import bisect
import math

GRID_MS = 100              # the delays that are tried
CELLS = 4                  # how many of them around itself a start is felt on
FINE_MS = 25               # the steps in which a distance is read
MATCH = 0.62               # share of lines that have a start of the track
_SHARP_MS, _WIDE_MS, _SHARP = 75.0, 230.0, 0.72   # how starts scatter

STEP_COST = 16.0           # what a change of delay costs: about ten lines
FAR_COST = 26.0            # ... and one of more than FAR_MS
LONE_COST = 45.0           # a far piece between two that agree with each other
FAR_MS = 3000
SAME_MS = 120              # two neighbours closer than this are one part

NEAR_MS = 400              # a line this close to a start has found it
TIGHT_MS = 200
SEARCH_MS = 60000          # how far a delay may be, on both sides
WIDE_SEARCH_MS = 250000    # the second look, when nothing was found nearby
HALF = 12                  # the pieces that are looked at: twice this many lines
BIN_MS = 200
AROUND_MS = 1500           # delays tried around every one that was seen
MAX_STATES = 450

MIN_LINES = 60             # fewer lines, or fewer starts: no answer here
MIN_STARTS = 60
AGREE = 0.25               # share of pieces that see the delay of the next one
# Film speed, the 1000/1001 of television, and the 25 pictures of PAL
CLOCKS = (1000.0 / 1001, 1001.0 / 1000, 25.0 / 24, 24.0 / 25,
          25025.0 / 24000, 24000.0 / 25025)

_MISS = math.log(1.0 - MATCH)
_FELT = CELLS * GRID_MS + GRID_MS // 2
_STEPS = _FELT // FINE_MS


def _nothing():
    return None


def _median(values):
    values = sorted(values)
    n = len(values)
    return (values[(n - 1) // 2] + values[n // 2]) / 2.0


def _bell(d, s):
    return math.exp(-0.5 * (d / s) ** 2) / (s * 2.5066282746)


class _Track(object):
    """One track of the file and the lines of one subtitle on one clock."""

    def __init__(self, ref, xs, half=45000):
        self.ref, self.xs, self._kernels, self.rates = ref, xs, {}, []
        whole = len(ref) / max(1.0, float(ref[-1] - ref[0]))
        for x in xs:          # starts per ms around the line
            k = (bisect.bisect_right(ref, x + half)
                 - bisect.bisect_left(ref, x - half))
            self.rates.append(round(max(k / (2.0 * half), whole * 0.5, 2e-5), 5))

    def kernel(self, i):
        """(what a start adds to line i at a distance of k * FINE_MS, the same
        cut for the grid: one row for each quarter of a grid step)."""
        rate = self.rates[i]
        found = self._kernels.get(rate)
        if found is None:
            fine = [math.log(1.0 + MATCH / (1.0 - MATCH)
                             * (_SHARP * _bell(k * FINE_MS, _SHARP_MS)
                                + (1.0 - _SHARP) * _bell(k * FINE_MS, _WIDE_MS))
                             / rate)
                    for k in range(-_STEPS, _STEPS + 1)]
            per = GRID_MS // FINE_MS
            rows = [[fine[_STEPS + q - per * d] for d in range(-CELLS, CELLS + 1)]
                    for q in range(-(per // 2), per // 2 + 1)]
            found = self._kernels[rate] = (fine, rows)
        return found

    def nearest(self, t):
        """Signed distance from t to the nearest start (t - start)."""
        ref = self.ref
        i = bisect.bisect_left(ref, t)
        if i == len(ref):
            return t - ref[i - 1]
        right = t - ref[i]
        if i and t - ref[i - 1] <= -right:
            return t - ref[i - 1]
        return right

    def scores(self, delay, begin, end):
        """The score of the lines begin..end-1 at one delay."""
        out = []
        for i in range(begin, end):
            k = int(round(self.nearest(self.xs[i] - delay) / float(FINE_MS)))
            out.append((self.kernel(i)[0][k + _STEPS]
                        if -_STEPS <= k <= _STEPS else 0.0) + _MISS)
        return out

    def fine(self, delay, begin, end):
        """The grid's delay measured again on the lines that found their
        start."""
        left = [d for d in (self.nearest(self.xs[i] - delay)
                            for i in range(begin, end)) if abs(d) <= NEAR_MS]
        if len(left) < 6:
            return float(delay)
        mid = _median(left)
        close = [d for d in left if abs(d - mid) <= TIGHT_MS]
        return delay + (_median(close) if len(close) >= 6 else mid)


def _look(ref, xs, reach, breathe):
    """[[(share, delay), (share, delay)]]: for every piece of the subtitle, the
    next one half a piece on, the two delays most of its lines agree about."""
    half = min(HALF, max(6, len(xs) // 6))
    begins = list(range(0, len(xs), half))
    if len(begins) > 1 and len(xs) - begins[-1] < half // 2:
        begins.pop()
    ends = begins[1:] + [len(xs)]
    width, rows = int(2 * reach) // BIN_MS + 2, []
    for begin, end in zip(begins, ends):
        breathe()
        row = [0] * width
        for x in xs[begin:end]:
            far = x + reach
            for r in ref[bisect.bisect_left(ref, x - reach):
                         bisect.bisect_right(ref, far)]:
                row[(far - r) // BIN_MS] += 1
        rows.append(row)
    out = []
    for k in range(len(rows) - 1):
        count = float(ends[k + 1] - begins[k])
        both = [a + b for a, b in zip(rows[k], rows[k + 1])]
        both = [a + b for a, b in zip(both, both[1:])]
        found = []
        for _ in range(2):
            top = max(both)
            if top < 0.2 * count:
                break           # (past the end of the track there is nothing)
            c = both.index(top)
            found.append((min(1.0, top / count), (c + 1) * BIN_MS - reach))
            both[max(0, c - 4):c + 5] = [0] * (min(len(both), c + 5) - max(0, c - 4))
        out.append(found)
    return out


def _agreement(seen):
    """Share of the pieces that saw a delay the next piece saw as well (the
    next one that has no line in common with it)."""
    n = len(seen) - 2
    if n < 1:
        return 0.0
    return sum(1 for k in range(n)
               if any(abs(a[1] - b[1]) <= 2 * BIN_MS
                      for a in seen[k] for b in seen[k + 2])) / float(n)


def _delays_to_try(seen):
    """Windows [(from, to)] on the grid around the delays that were seen: the
    ones two pieces agree about first, then the best supported ones, until
    there are enough."""
    every = []
    for k, found in enumerate(seen):
        others = [d for j in (k - 2, k + 2) if 0 <= j < len(seen)
                  for _s, d in seen[j]]
        for share, delay in found:
            twice = any(abs(delay - d) <= 2 * BIN_MS for d in others)
            every.append((twice, share, delay))
    windows = []
    for _twice, _share, delay in sorted(every, reverse=True):
        lo = (delay - AROUND_MS) // GRID_MS * GRID_MS
        hi = -(-(delay + AROUND_MS) // GRID_MS) * GRID_MS
        merged = [w for w in windows if w[0] <= hi + GRID_MS and lo <= w[1] + GRID_MS]
        new = (min([lo] + [w[0] for w in merged]), max([hi] + [w[1] for w in merged]))
        rest = [w for w in windows if w not in merged]
        if sum((b - a) // GRID_MS + 1 for a, b in rest + [new]) > MAX_STATES:
            break
        windows = rest + [new]
    return sorted(windows)


def _best_path(track, windows, breathe):
    """[[first line, last line, delay]] of the best path.  Only the delays
    that gain something at a line are touched there: every other one is worth
    ``base``, which is the best one so far less the cost of a change."""
    ref, xs = track.ref, track.xs
    delays, begins = [], []
    for a, b in windows:
        begins.append(len(delays))
        delays.extend(range(a, b + 1, GRID_MS))
    value, entered, changes = [0.0] * len(delays), {}, []
    base, top, best = 0.0, 0.0, 0
    middle, quarter = GRID_MS // 2, FINE_MS // 2
    for i, x in enumerate(xs):
        if not i % 16:
            breathe()
        if i and top - STEP_COST > base:
            base = top - STEP_COST
            changes.append((i, best))
        rows, gained = track.kernel(i)[1], {}
        for (lo, hi), begin in zip(windows, begins):
            end = begin + (hi - lo) // GRID_MS
            for r in ref[bisect.bisect_left(ref, x - hi - _FELT):
                         bisect.bisect_right(ref, x - lo + _FELT)]:
                j, rest = divmod(x - r - lo + middle, GRID_MS)
                j += begin - CELLS
                for g in rows[(rest + quarter) // FINE_MS]:
                    if begin <= j <= end and g > gained.get(j, 0.0):
                        gained[j] = g
                    j += 1
        for j, g in gained.items():
            v = value[j]
            if v < base:
                v = base
                entered.setdefault(j, []).append((i, len(changes) - 1))
            v += g
            value[j] = v
            if v > top:
                top, best = v, j
    parts, i, j = [], len(xs) - 1, best
    while i >= 0:
        came = [e for e in entered.get(j, ()) if e[0] <= i]
        since, before = changes[came[-1][1]] if came else (0, None)
        parts.append([since, i, delays[j]])
        i, j = since - 1, before
    return parts[::-1]


def _together(track, parts):
    """Two neighbours that came out alike are one part."""
    out = []
    for a, b, delay in parts:
        if out and abs(out[-1][2] - delay) < SAME_MS:
            n, m = out[-1][1] - out[-1][0] + 1, b - a + 1
            mid = (out[-1][2] * n + delay * m) / float(n + m)
            out[-1] = [out[-1][0], b, track.fine(mid, out[-1][0], b + 1)]
        else:
            out.append([a, b, delay])
    return out


def _pruned(track, parts):
    """A part that is worth little more than its lines would be worth with the
    delays beside it is no part.  A far one has to prove more: over a whole
    minute of possible delays, a few lines find something somewhere."""
    kept = {}

    def scores(delay, a, b):
        key = (delay, a, b)
        if key not in kept:
            kept[key] = track.scores(delay, a, b + 1)
        return kept[key]
    while len(parts) > 1:
        worst = None
        for k, (a, b, delay) in enumerate(parts):
            left = parts[k - 1][2] if k else None
            right = parts[k + 1][2] if k + 1 < len(parts) else None
            if left is None:
                other, cut = sum(scores(right, a, b)), a
            elif right is None:
                other, cut = sum(scores(left, a, b)), b + 1
            else:
                before, after = scores(left, a, b), scores(right, a, b)
                other, cut = sum(after), a
                total = other
                for n in range(b - a + 1):
                    total += before[n] - after[n]
                    if total > other:
                        other, cut = total, a + n + 1
            far = min(abs(delay - z) for z in (left, right) if z is not None) > FAR_MS
            need = STEP_COST
            if far:
                need = (LONE_COST if None not in (left, right)
                        and abs(left - right) <= FAR_MS / 2 else FAR_COST)
            lack = sum(scores(delay, a, b)) - other - need
            if lack < 0 and (worst is None or lack < worst[0]):
                worst = (lack, k, cut)
        if worst is None:
            break
        _lack, k, cut = worst
        if k:
            parts[k - 1][1] = cut - 1
        if k + 1 < len(parts):
            parts[k + 1][0] = cut
        del parts[k]
        parts = _together(track, parts)
    return parts


# How much likelier a silence of this length (ms, in the file) is at a step
# than anywhere else, as a logarithm: 328 steps on real files, 25 Dec 2026.
# Half of the steps lie in more than 13 s of silence, and nearly half of all
# other pauses are shorter than half a second.
_SILENCE = ((0, -2.8), (500, -2.0), (1000, -1.3), (2000, -0.9), (3000, -0.3),
            (5000, 0.3), (8000, 1.3), (15000, 2.2), (25000, 2.5))
SILENCE_WEIGHT = 0.75     # (another language of the same file agrees best with this)
STEP_REACH = 30            # lines around a step that may move to its other side


def _silence(pause):
    if pause < 0:          # one of the two lines would run into the other
        return -6.0
    for (x0, y0), (x1, y1) in zip(_SILENCE, _SILENCE[1:]):
        if pause < x1:
            return y0 + (y1 - y0) * (pause - x0) / float(x1 - x0)
    return _SILENCE[-1][1]


def _steps_in_silence(tracks, lines, parts, scale):
    """A step is between two lines, and hardly ever in the middle of a talk:
    the lines on both sides (heard by every one of ``tracks``: [(track, how
    much later its starts are)]) and the silence decide where."""
    for k in range(1, len(parts)):
        left, right = parts[k - 1], parts[k]
        a = max(left[0] + 1, right[0] - STEP_REACH)
        b = min(right[1], right[0] + STEP_REACH)
        if b <= a:
            continue
        change = [0.0] * (b - a)       # what a line gains on the left side
        for track, later in tracks:
            for n, (one, other) in enumerate(zip(
                    track.scores(left[2] - later, a, b),
                    track.scores(right[2] - later, a, b))):
                change[n] += (one - other) / len(tracks)
        room = max(0.0, (right[2] - left[2]) * scale)
        total, best = 0.0, None
        for n in range(b - a + 1):
            at = a + n
            pause = (lines[at][0] - room
                     - max(end for _start, end in lines[max(0, at - 3):at]))
            value = total + SILENCE_WEIGHT * _silence(pause)
            if best is None or value > best[0]:
                best = (value, at)
            if n < b - a:
                total += change[n]
        left[1], right[0] = best[1] - 1, best[1]
    return parts


def _map(ref, lines, scale, seen, breathe):
    """The staircase on one clock, from the delays its pieces have seen."""
    track = _Track(ref, [int(round(a / scale)) for a, _b in lines])
    parts = [[a, b, track.fine(d, a, b + 1)] for a, b, d in
             _best_path(track, _delays_to_try(seen), breathe)]
    parts = _pruned(track, _together(track, parts))
    parts = [[a, b, track.fine(d, a, b + 1)] for a, b, d in parts]
    parts = _steps_in_silence([(track, 0.0)], lines, parts, scale)
    out, each = [], []
    for a, b, delay in parts:
        left = [abs(track.nearest(x - delay)) for x in track.xs[a:b + 1]]
        scores, count = track.scores(delay, a, b + 1), float(b - a + 1)
        each.extend(scores)
        out.append({
            'first': a, 'last': b, 'offset': delay * scale,
            'near': sum(1 for d in left if d <= NEAR_MS) / count,
            'tight': sum(1 for d in left if d <= TIGHT_MS) / count,
            'per_line': sum(scores) / count})
    whole = sum(each) - STEP_COST * (len(out) - 1)
    # Lines without a place: whole stretches that find nothing where they are
    blocks = [each[k:k + 2 * HALF] for k in range(0, len(each), 2 * HALF)]
    lost = sum(len(b) for b in blocks if sum(b) < 0) / float(len(each))
    return {'scale': scale, 'score': whole, 'per_line': whole / len(lines),
            'lost': lost, 'parts': out, 'lines': lines}


def _drift(found):
    """ms per ms by which the delay runs away, over the whole subtitle."""
    lines, parts = found['lines'], found['parts']
    if len(parts) < 3:
        return 0.0
    mids = [(lines[p['first']][0] + lines[p['last']][0]) / 2.0 for p in parts]
    weights = [p['last'] - p['first'] + 1.0 for p in parts]
    total = sum(weights)
    x0 = sum(w * x for w, x in zip(weights, mids)) / total
    y0 = sum(w * p['offset'] for w, p in zip(weights, parts)) / total
    over = sum(w * (x - x0) ** 2 for w, x in zip(weights, mids))
    return sum(w * (x - x0) * (p['offset'] - y0)
               for w, x, p in zip(weights, mids, parts)) / over if over else 0.0


def match(ref_starts, lines, breathe=None):
    """Where the lines of a subtitle belong on one track of the file.

    ``ref_starts``: the track's starts (ms).  ``lines``: [(start, end)] of the
    subtitle's spoken lines (ms).  Returns None when nothing speaks for it (or
    there is not enough of either), or {'scale', 'score' (all), 'per_line',
    'lost' (share of lines in stretches without a place), 'lines', 'parts':
    [{'first', 'last' (line numbers), 'offset', 'near', 'tight' (shares of its
    lines), 'per_line'}]}.
    """
    breathe = breathe or _nothing
    ref = sorted({int(round(r)) for r in ref_starts})
    lines = sorted((float(a), float(b)) for a, b in lines)
    if len(ref) < MIN_STARTS or len(lines) < MIN_LINES:
        return None

    def look(clock, reach):
        seen = _look(ref, [int(round(a / clock)) for a, _b in lines],
                     reach, breathe)
        return _agreement(seen), clock, seen
    best = look(1.0, SEARCH_MS)
    if best[0] < AGREE:
        for clock, reach in ([(c, SEARCH_MS) for c in CLOCKS]
                             + [(1.0, WIDE_SEARCH_MS)]):
            other = look(clock, reach)
            if other[0] > best[0]:
                best = other
        if best[0] < AGREE:
            return None
    found = _map(ref, lines, best[1], best[2], breathe)
    for clock in (1.0,) + CLOCKS:
        # Delays that run away steadily: one clock may explain what so many
        # steps do.  (Equal steps at the breaks look the same from afar, so
        # it has to do it with half of them.)
        if (clock != found['scale'] and len(found['parts']) >= 4
                and abs(clock / found['scale'] - 1.0 - _drift(found)) < 0.0006):
            other = _map(ref, lines, clock, look(clock, SEARCH_MS)[2], breathe)
            if (other['score'] > found['score']
                    and 2 * len(other['parts']) <= len(found['parts'])):
                found = other
                break
    return found


IN_SYNC_MS = 350           # nobody sees this
NOT_FAR_MS = 600           # ... and this only beside the right one
MAY_BE_MS = 700            # beside English alone: a part so long after its line
#                            may still be in its place, a later one is late
TOGETHER_MS = 100          # tracks that begin together are one witness
STRONG = 0.04              # a line; a pair of strangers never gets above 0
LEAST = 45.0               # and all the lines together
LOST = 0.2
TRACKS = 3                 # tracks that are asked for a map of their own
BESIDE = 8                 # ... and that are laid beside it
VOICES = 4                 # ... and that have a say in where a step is


def _is_strong(found):
    return bool(found and found['per_line'] >= STRONG
                and found['score'] >= LEAST and found['lost'] <= LOST)


def _beside(ref, times, breathe):
    """The constant by which another track of the file differs from the one a
    map was found on (its starts less the lines' places), or None when it does
    not tell the same story."""
    if len(ref) < MIN_STARTS:
        return None
    breathe()
    width = 2 * AROUND_MS // GRID_MS + 1
    row = [0] * width
    for x in times:
        for r in ref[bisect.bisect_left(ref, x - AROUND_MS):
                     bisect.bisect_right(ref, x + AROUND_MS)]:
            row[(x + AROUND_MS - r) // GRID_MS] += 1
    pairs = [a + b for a, b in zip(row, row[1:])]
    delay = (pairs.index(max(pairs)) + 1) * GRID_MS - AROUND_MS
    track = _Track(ref, times)
    delay = track.fine(delay, 0, len(times))
    scores = track.scores(delay, 0, len(times))
    blocks = [scores[k:k + 2 * HALF] for k in range(0, len(scores), 2 * HALF)]
    if (sum(scores) < max(LEAST, STRONG * len(scores))
            or sum(len(b) for b in blocks if sum(b) < 0) > LOST * len(scores)):
        return None
    return -delay


def _place(tracks, constants):
    """(where the lines of this file belong, whether English alone tells it).

    The tracks of one file do not begin together.  By ear (77 tracks of 29
    files against their own sound, 26 Dec 2026): most begin up to 0.3 s before
    the voice, but in 4 of the 25 files with English lines these begin 0.4 to
    0.8 s before it, and a subtitle that was right was moved to them.  So: the
    beginning that most languages share, of two that differ the later one, and
    of more that all differ the one in the middle.
    """
    def language(k):
        return tracks[k][2] if len(tracks[k]) > 2 else tracks[k][1]
    first = min(tracks[k][1] for k in constants)
    if first == 0:                                      # Hebrew knows best
        return _median([c for k, c in constants.items()
                        if tracks[k][1] == 0]), False
    groups = []
    for constant, k in sorted((c, k) for k, c in constants.items()):
        if groups and constant - groups[-1][0][-1] <= TOGETHER_MS:
            groups[-1][0].append(constant)
            groups[-1][1].add(language(k))
        else:
            groups.append(([constant], {language(k)}))
    best = max(groups, key=lambda g: (len(g[1]), g[0][-1]))
    latest = {}                             # of every language its latest track
    for k, constant in constants.items():
        latest[language(k)] = max(constant, latest.get(language(k), constant))
    if len(best[1]) == 1 and len(latest) > 2:
        return sorted(latest.values())[len(latest) // 2], False
    return _median(best[0]), first == 1 and len(latest) == 1


def _beside_english(steps, count, scale):
    """The steps against English lines, when no other language is there.

    How long before the voice such lines begin is not known, and it can change
    by half a second inside one file.  So where nearly all the lines lie close
    to one shift it is one shift, and a small one (the subtitle comes up to
    NOT_FAR_MS after the English line) is none at all.  A part that is really
    elsewhere is still moved -- beside the rest, so that nothing jumps in the
    middle of a film.  And where a part cannot be in its place, because it
    comes before the English line or more than MAY_BE_MS after it, the whole
    is a staircase like any other.
    """
    middle, seen = 0.0, 0
    for offset, n in sorted((s[2], s[1] - s[0] + 1) for s in steps):
        seen += n
        if seen * 2 >= count:
            middle = offset
            break
    if sum(s[1] - s[0] + 1 for s in steps
           if abs(s[2] - middle) <= IN_SYNC_MS) < 0.9 * count:
        return steps
    stays = scale == 1.0 and -IN_SYNC_MS <= middle <= NOT_FAR_MS
    one, near = (0.0, NOT_FAR_MS) if stays else (middle, IN_SYNC_MS)
    if stays and any(b - a + 1 >= 6 and abs(offset - middle) <= near
                     and not -IN_SYNC_MS <= offset <= MAY_BE_MS
                     for a, b, offset in steps):
        return steps
    out = []
    for a, b, offset in steps:
        if abs(offset - middle) <= near or b - a + 1 < 6:
            offset = one
        elif stays:
            offset -= max(0.0, middle)      # (a line does not begin after
            #                                 the voice: no farther from it)
        if out and out[-1][2] == offset:
            out[-1] = (out[-1][0], b, offset)
        else:
            out.append((a, b, offset))
    return out


def _weigh(refs, tracks, order, chosen, found, breathe):
    """(answer, the tracks that tell the same, the tracks that tell of another
    timeline) for the map found on the track ``chosen``."""
    lines, parts, scale = found['lines'], found['parts'], found['scale']
    times = [int(round((lines[i][0] - p['offset']) / scale))
             for p in parts for i in range(p['first'], p['last'] + 1)]
    constants, others = {chosen: 0.0}, []
    for k in order[:BESIDE]:
        if k == chosen:
            continue
        constant = _beside(refs[k], times, breathe)
        if constant is not None and abs(constant) <= NOT_FAR_MS:
            constants[k] = constant
            continue
        if constant is None:
            # Its lines are cut too differently to say anything -- or it lies
            # further off, or has a staircase of its own against the first one.
            again = match(refs[k], [(t, t) for t in times], breathe=breathe)
            if not _is_strong(again):
                continue
            offsets = [0.0] + [p['offset'] for p in again['parts']]
            if (again['scale'] == 1.0
                    and max(offsets) - min(offsets) <= NOT_FAR_MS):
                continue
        others.append(k)
    if len(parts) > 1:
        # Where a step is, the other tracks can hear as well: a line the first
        # one does not have, or cuts elsewhere, has its place in one of them.
        xs = [int(round(a / scale)) for a, _b in lines]
        voices = sorted(constants, key=lambda k: (k != chosen, k))[:VOICES]
        placed = _steps_in_silence(
            [(_Track(refs[k], xs), constants[k]) for k in voices], lines,
            [[p['first'], p['last'], p['offset'] / scale] for p in parts],
            scale)
        parts = [dict(p, first=a, last=b)
                 for p, (a, b, _delay) in zip(parts, placed)]
    main, english = _place(tracks, constants)
    # offset against track k = offset - constant (its starts come that much
    # later than those of the track the map is from)
    seen = [(p['first'], p['last'], p['offset'] - main * scale) for p in parts]
    count = float(len(lines))
    steps = _beside_english(seen, count, scale) if english else seen

    def in_time(place, beside):
        fine = far = 0
        for a, b, offset in steps:
            n = b - a + 1
            if abs(offset + (main - place) * scale) > NOT_FAR_MS:
                far += n if n >= 6 else 0
            elif any(abs(offset + (main - c) * scale) <= IN_SYNC_MS
                     for c in beside):
                fine += n
        return not far and fine >= 0.9 * count
    # (with one of them alone, too: nobody can tell which of them is right)
    synced = scale == 1.0 and (
        in_time(main, constants.values())
        or any(in_time(c, (c,)) for c in constants.values()))
    return {'synced': synced,        # (what stays: as it was measured)
            'scale': scale, 'steps': seen if synced else steps,
            'lines': lines, 'track': chosen,
            'same': len(constants), 'per_line': found['per_line'],
            'lost': found['lost'],
            'near': sum(p['near'] * (p['last'] - p['first'] + 1)
                        for p in parts) / count,
            'tight': sum(p['tight'] * (p['last'] - p['first'] + 1)
                         for p in parts) / count}, constants, others


def judge(tracks, lines, breathe=None):
    """The answer of all the tracks of the file.

    ``tracks``: [(starts, rank, language)], the preferred one first; rank 0 for
    a Hebrew one, 1 for an English one, 2 for the others (the language may be
    left out: then the rank stands for it).  Returns None when they have
    none, or {'synced': bool, 'scale', 'steps': [(first line, last line,
    offset)], 'lines', 'track' (number of the one the map is from), 'same' (how
    many tell the same), 'per_line', 'near', 'tight', 'lost'}; the offsets are
    what has to be taken off.

    Tracks that do not agree with each other (a staircase between them, or one
    that is late from its first line to its last) were not all made for this
    file, and nobody can tell which of them was: a subtitle that is in time
    with one of them stays as it is, and any other gets no answer.
    """
    breathe = breathe or _nothing
    refs = [sorted({int(round(r)) for r in track[0]}) for track in tracks]
    most = max([len(r) for r in refs] or [0])
    order = [k for k in range(len(refs)) if len(refs[k]) >= MIN_STARTS
             and len(refs[k]) * 4 >= most]       # (a forced one has too few)
    best, chosen = None, None
    for k in order[:TRACKS]:
        found = match(refs[k], lines, breathe=breathe)
        if _is_strong(found) and (best is None
                                  or found['per_line'] > best['per_line']):
            best, chosen = found, k
        if best and best['per_line'] >= 0.3:
            break
    if best is None:
        return None
    answer, _same, others = _weigh(refs, tracks, order, chosen, best, breathe)
    if not others or answer['synced']:
        return answer
    while others:
        k = others.pop(0)
        found = match(refs[k], lines, breathe=breathe)
        if _is_strong(found):
            answer, same, _rest = _weigh(refs, tracks, order, k, found, breathe)
            if answer['synced']:
                return answer
            others = [j for j in others if j not in same]
    return None


def segments(answer, cues):
    """The steps as pieces of the subtitle's own time (sync_align.retime).

    ``cues``: [(start, end)] of every cue of the text in its order, songs and
    credits too: a step goes into the longest pause between two of them, so
    that no line is pulled over the one before it.
    """
    lines, steps, out = answer['lines'], answer['steps'], []
    since = None
    for k, (_first, last, offset) in enumerate(steps):
        until = None
        if k + 1 < len(steps):
            low, high = lines[last][0], lines[last + 1][0]
            room = max(0.0, steps[k + 1][2] - offset)
            begin = bisect.bisect_right(cues, (low, float('inf')))
            end = max(c[1] for c in cues[max(0, begin - 4):begin]) if begin else 0
            best = None
            for at in range(begin, len(cues)):
                start, stop = cues[at]
                if start > high:
                    break
                pause = min(start - end - room, 15000.0)
                if best is None or pause > best[0]:
                    best = (pause, start)
                end = max(end, stop)
            until = best[1] if best else high
        out.append({'cand_from_ms': since, 'cand_to_ms': until,
                    'offset_ms': round(offset, 1)})
        since = until
    return out


solve = match
