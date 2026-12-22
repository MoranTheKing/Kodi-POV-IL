"""Living Onyx story engine. Reads the timing of the verified Hebrew subtitle that is already on the device.
No network, no key. Text is only ever shown for lines that have already been spoken."""
import html, re

BINS = 174
_hebrew = re.compile('[\u05d0-\u05ea]')
_letters = re.compile(r'[^\W\d_]{2}')
QUIET = 14.0      # seconds without a line that count as a pause in the talking


_time = r'((?:\d{1,2}:)?\d\d:\d\d[.,]\d{3})'
_cue = re.compile(_time + r'[ \t]*-->[ \t]*' + _time + r'[^\n]*\n(.*?)(?=\n[ \t]*\n|\Z)', re.S)
_tags = re.compile('<[^>]*>|\\{[^}]*\\}|\\[[^\\]]*\\]|[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]')
_flipped = re.compile(r'^([.,!?\u2026:;-]+)\s*(\S.*?)\s*$')


def _sec(x):
    v = 0.0
    for part in x.replace(',', '.').split(':'):
        v = v * 60 + float(part)
    return v


def tidy(line):
    """Many Hebrew files carry the closing mark at the start of the line. Put it back where it is read."""
    line = _tags.sub('', line).strip()
    m = _flipped.match(line)
    if m and m[1].strip('-') and not m[1].strip('- ').startswith(('..', '\u2026')) and re.match('[\u05d0-\u05ea"\'0-9-]', m[2]) and m[2][-1] not in '.,!?\u2026':
        dash, mark = ('- ' if '-' in m[1] else ''), m[1].replace('-', '')
        line = dash + m[2] + mark
    return line


def hebrew(rows):
    return [r for r in rows if _hebrew.search(r[2])]


def lines(path, delay=0.0):
    """[(start, end, text)] of every spoken line, moved by the viewer's own subtitle delay. A translation that is still being
    made holds the lines it did not reach in the language they came in: they are speech too."""
    try:
        with open(path, 'rb') as f:
            raw = f.read(2500001)
    except OSError:
        return []
    if len(raw) > 2500000:
        return []
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        text = raw.decode('cp1255', 'replace')
    out = []
    for m in _cue.finditer(text.replace('\r', '')):
        start, end = _sec(m[1]) + delay, _sec(m[2]) + delay
        if not start < end or end <= 0:
            continue
        said = html.unescape(' '.join(x for x in map(tidy, m[3].split('\n')) if x))
        said = ' '.join(said.split())
        if len(said) > 2 and (_hebrew.search(said) or _letters.search(said)) and (not out or said != out[-1][2]):
            out.append((max(0.0, start), end, said[:170]))
    return sorted(out)


def ridge(rows, total, bins=BINS):
    """How much talking there is along the film, 0..1. Smoothed so it reads as a landscape."""
    if not rows or total < 300:
        return []
    raw = [0.0] * bins
    step = total / bins
    for a, b, text in rows:
        i = int(min(total - .01, max(0, a)) / step)
        raw[i] += min(8.0, b - a) + len(text) / 40.0
    kernel = (.06, .24, .40, .24, .06)
    out = [sum(k * raw[min(bins - 1, max(0, i + j - 2))] for j, k in enumerate(kernel)) for i in range(bins)]
    inside = sorted(v for v in out if v > 0) or [1.0]
    low, high = inside[int(len(inside) * .06)], inside[min(len(inside) - 1, int(len(inside) * .97))]
    span = max(high - low, high * .2) or 1.0
    # Quiet scenes become valleys and long talks become peaks.
    return [round(.10 + .90 * min(1.0, max(0.0, (v - low) / span)) ** 1.25, 3) if v > 0 else 0.0 for v in out]


def ending(rows, total):
    """(end of the story, start of a scene after the credits) in seconds; 0 where there is no clear answer.
    A subtitle credit line at the very end is not part of the story."""
    if len(rows) < 60 or total < 1200:
        return 0.0, 0.0
    credit = re.compile(r'תרגום|תורגם|סונכרן|סנכרון|כתוביות|הביא|צוות|www\.|http|\.(?:com|co\.il|net|org)\b', re.I)
    real = [r for r in rows if not credit.search(r[2]) and r[0] < total]
    if len(real) < 60:
        return 0.0, 0.0
    # Look for the long silence of the credits in the last part of the film.
    tail = [i for i in range(1, len(real)) if real[i][0] > total * .80]
    gaps = [(real[i][0] - real[i - 1][1], i) for i in tail]
    gap, at = max(gaps) if gaps else (0, 0)
    rest = len(real) - at
    if gap >= 100 and rest <= 45 and total - real[at - 1][1] > 150:
        return real[at - 1][1], real[at][0]
    last = real[-1][1]
    # Without a long tail the file simply ends with the story.
    return (last, 0.0) if 45 < total - last < 1500 and last > total * .75 else (0.0, 0.0)


def pauses(rows, total, quiet=QUIET):
    """Quiet stretches between lines: [(start, length)]"""
    out = []
    for (a, b, _), (c, _d, _t) in zip(rows, rows[1:]):
        if c - b >= quiet:
            out.append((b, c - b))
    return out


def next_break(rows, total, now, near=60, far=1500):
    """The best coming pause: long enough to walk away, close enough to wait for."""
    options = [(length - (start - now) / 60.0, start, length) for start, length in pauses(rows, total)
               if now + near <= start <= now + far and start < total * .92]
    if not options:
        return None
    _, start, length = max(options)
    return start, length


def next_line(rows, now, atleast=6.0):
    """The next spoken line, if the current silence is worth skipping."""
    for a, b, _ in rows:
        if a <= now < b:
            return None
        if a > now:
            return a if a - now >= atleast else None
    return None


def said(rows, now, back=1):
    """Lines already spoken, latest first."""
    done = [r for r in rows if r[0] <= now]
    return done[-back:][::-1] if done else []


_strip = re.compile(r'[\u0591-\u05c7"\'׳״.,!?…:;()\-–—]')


def normal(text):
    return ' '.join(_strip.sub(' ', text).split()).casefold()


def find(rows, words, until):
    """Sentences that contain every word (or its beginning). Never looks past what was watched."""
    want = normal(words).split()
    if not want:
        return []
    hits = []
    for r in rows:
        if r[1] > until:
            break
        have = normal(r[2]).split()
        score = 0
        for w in want:
            best = max((3 if h == w else 2 if h.startswith(w) or (len(w) > 2 and h[1:].startswith(w)) else 1 if len(w) > 3 and w in h else 0 for h in have), default=0)
            if not best:
                break
            score += best
        else:
            hits.append((score, r))
    hits.sort(key=lambda h: (-h[0], -h[1][0]))
    return [r for _, r in hits[:40]]


def stop_near(rows, total, target, slack=360):
    """A natural place to stop around a clock time: the pause closest to it, longer pauses preferred."""
    options = [(abs(start - target) / 60.0 - min(length, 40) / 20.0, start) for start, length in pauses(rows, total, 8.0) if abs(start - target) <= slack]
    return min(options)[1] if options else None
