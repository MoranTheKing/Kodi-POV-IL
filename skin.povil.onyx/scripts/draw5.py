# -*- coding: utf-8 -*-
"""What one film brings to the world of the giants, drawn on the viewer's own device, once, in the background. It needs two things only: the film's official picture and the bare outline of whoever stands in it,
and with them it works for every film there is and every film to come. Only Pillow, which every Kodi brings along (5.1 is enough); opens no address and writes nothing by itself.
    film = Film(picture, outline, name)      outline None: nobody stands in it
    film.small()     whoever stands there, for a place on the slope       768 x 462      (None when nobody does)
    film.giant()     the same one as the giant                            1240 x 746
    film.sky()       the sky with its light and the far ridges            960 x 350, shown twice as large
    film.air()       the colour of the air between the giant and the rest 8 x 175
    film.floor()     the black mirror under all of it                     990 x 190, shown twice as large
    film.name_()     the name in solid letters                            1920 x 480
Everything that is the same for all films lies ready in KIT (made by kit5.py)."""
import colorsys, json, os, unicodedata
from PIL import Image, ImageChops, ImageFilter
BOX, LIN, CUB, LAN = Image.BOX, Image.BILINEAR, Image.BICUBIC, Image.LANCZOS
KIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kit')
CW, CH, SW, SH, W, HZ, BASE, VX = 1240, 850, 768, 526, 1920, 700, 744, 960          # (their box goes from the upper edge of the screen to line 850)
NT, NH = 340, 480             # the picture with the name: from this line of the screen on, and how high it is (two lines and the dark round them have room)
HIGH = 746 / 850.            # as high as somebody is; whoever is cut off by the upper edge of the picture is higher than the screen
LOWER = .92                 # ... unless that is only a head: then the face stands under the tabs, and the hair goes softly into the dark above
INK, HAVE = (5, 5, 8), {}


def kit(n):
    if n not in HAVE:
        HAVE[n] = Image.open(os.path.join(KIT, n + '.png'))
        HAVE[n].load()
    return HAVE[n]


def ss(t):
    t = max(0., min(1., t))
    return t * t * (3 - 2 * t)


lim = lambda v: 0 if v < 0 else 255 if v > 255 else int(v + .5)
ints = lambda c: tuple(lim(v) for v in c)
curve = lambda fn: [lim(fn(v)) for v in range(256)]
blur = lambda im, r: im.filter(ImageFilter.GaussianBlur(r))


def down(size, fn):
    """A grey picture in which every line has one value, fn(line) between 0 and 1."""
    return Image.frombytes('L', (1, size[1]), bytes(bytearray(lim(255 * fn(y)) for y in range(size[1])))).resize(size, Image.NEAREST)


def across(size, fn):
    return Image.frombytes('L', (size[0], 1), bytes(bytearray(lim(255 * fn(x)) for x in range(size[0])))).resize(size, Image.NEAREST)


def tint(g, c):
    """Grey light in one colour."""
    return Image.merge('RGB', [g.point(curve(lambda v, q=q: v * q / 255.)) for q in c])


def shine(im, g, c):
    return ImageChops.screen(im, tint(g, c))


def dim(im, g):
    return ImageChops.multiply(im, Image.merge('RGB', (g, g, g)))


def lay(im, c, m):
    im.paste(ints(c), (0, 0) + im.size, m)
    return im


def matrix(sat, k=1.):
    a, b = k * (sat + (1 - sat) / 3.), k * (1 - sat) / 3.
    return (a, b, b, 0, b, a, b, 0, b, b, a, 0)


def stone(im):
    """Whoever is not chosen: a giant of grey stone. Colour is only for the one who is. (A viewer, 26 Dec 2026: 'the one I am on is not set apart enough from the others, and all those figures confuse the eye'.)"""
    out = im.convert('RGB').convert('RGB', matrix(0)).point(curve(lambda v: v * .92 - 22) * 3)
    out.putalpha(im.getchannel('A'))
    return out


def over(im):
    """im: a small picture. Beside whoever stands on the slope the names of others are written over their heads: which of those would be written on somebody in here -> 'a' 'b' (it stands left, right of the middle: the one behind it on that side), 'c' 'd' (it stands in the middle: the one on its left, its right)"""
    k, al = SW / float(CW), im.getchannel('A')
    o = ''
    for n, (x0, y0, x1, y1) in (('a', (197, 157, 483, 257)), ('b', (757, 157, 1043, 257)), ('c', (0, 98, 225, 176)), ('d', (1015, 98, 1240, 176))):
        z = al.crop((int(x0 * k), int(y0 * k), int(x1 * k), int(y1 * k))).tobytes()
        if sum(v > 70 for v in z) > .05 * len(z):
            o += n
    return o


def crisp(a):
    """An outline goes from nobody to somebody within a few pixels, and lies on the edge (see cut62.py)."""
    m = a.filter(ImageFilter.MaxFilter(5))
    return ImageChops.darker(ImageChops.subtract(a, m.point(curve(lambda v: v * .05))).point(curve(lambda v: v / .47)), m)


def pieces(im, limit):
    """What hangs together: [(how much, [(row, from, to), ...]), ...]"""
    w, h = im.size
    data, boss, runs, before = im.point([255 if v > limit else 0 for v in range(256)]).tobytes(), [], [], []

    def find(i):
        while boss[i] != i:
            boss[i] = boss[boss[i]]
            i = boss[i]
        return i
    for y in range(h):
        row, x, now = data[y * w:(y + 1) * w], 0, []
        while True:
            a = row.find(b'\xff', x)
            if a < 0:
                break
            b = row.find(b'\x00', a)
            b, i = w if b < 0 else b, len(boss)
            boss.append(i), runs.append((y, a, b)), now.append((a, b, i))
            for c, d, j in before:
                if c < b and a < d:
                    p, q = find(i), find(j)
                    if p != q:
                        boss[max(p, q)] = min(p, q)
            x = b
        before = now
    out = {}
    for i, r in enumerate(runs):
        out.setdefault(find(i), []).append(r)
    return [(sum(b - a for _, a, b in r), r) for r in out.values()]


def wrap(al, r, at=None, size=None, cut={}):
    """How much of the light behind somebody comes round their edge: all of it at the outline, nothing a little further in, less towards the feet. al stands at `at` in a place of `size`;
    cut: where it is only the picture that ends (l, r, t) and not they themselves: no light comes from there."""
    at, size, p = at or (0, 0), size or al.size, int(4 * r + 1)
    b = Image.new('L', (size[0] + 2 * p, size[1] + 2 * p), 0)
    x, y, w, h = at[0] + p, at[1] + p, al.width, al.height
    b.paste(al, (x, y))
    if cut.get('l') and x > 0:
        b.paste(al.crop((0, 0, 1, h)).resize((x, h)), (0, y))
    if cut.get('r') and x + w < b.width:
        b.paste(al.crop((w - 1, 0, w, h)).resize((b.width - x - w, h)), (x + w, y))
    if cut.get('t') and y > 0:
        b.paste(b.crop((0, y + 1, b.width, y + 2)).resize((b.width, y + 1)), (0, 0))
    e = blur(b, r).point(curve(lambda v: 255 * max(0., min(1., (.93 - v / 255.) / .43)) ** 1.5))
    u = blur(ImageChops.offset(b, 0, int(3 * r)), 2 * r).point(curve(lambda v: 255 * max(.35, min(1., 1.25 - .75 * v / 255.))))
    return ImageChops.multiply(e, u).crop((p, p, p + size[0], p + size[1]))


# ---------------------------------------------------------------- letters
def seen(t, right=None):
    """A line as it stands on the screen, from left to right (the part of the Unicode rules that names of films need)."""
    kind = lambda c: 'R' if '\u0590' <= c <= '\u08ff' else 'N' if c.isdigit() else 'L' if c.isalpha() else '%' if c in '%$\u20ac\u20aa\u00b0#+-' else ',' if c in ',.:/' else ' '
    k = [kind(c) for c in t]
    if right is None:
        right = next((x for x in k if x in 'RL'), 'R') == 'R'
    n, last = len(t), 'R' if right else 'L'
    for i in range(n):              # numbers and what belongs to them
        if k[i] in ',+' or t[i] in '+-' and k[i] == '%':
            k[i] = 'N' if 0 < i < n - 1 and k[i - 1] == 'N' and t[i + 1].isdigit() else ' '
    for i in range(n):
        if k[i] == '%':
            j = i
            while j < n and k[j] == '%':
                j += 1
            k[i] = 'N' if i and k[i - 1] == 'N' or j < n and k[j] == 'N' else ' '
    for i in range(n):
        if k[i] in 'RL':
            last = k[i]
        elif k[i] == 'N' and last == 'L':
            k[i] = 'L'
    i = 0
    while i < n:
        if k[i] == ' ':
            j = i
            while j < n and k[j] == ' ':
                j += 1
            a, b = (('R' if right else 'L') if not 0 <= q < n else 'R' if k[q] in 'RN' else 'L' for q in (i - 1, j))
            k[i:j] = [a if a == b else 'R' if right else 'L'] * (j - i)
            i = j
        else:
            i += 1
    at = [{'R': 1, 'L': 2 if right else 0, 'N': 2}[x] for x in k]
    c = [{'(': ')', ')': '(', '[': ']', ']': '[', '<': '>', '>': '<'}.get(x, x) if a % 2 else x for x, a in zip(t, at)]
    for level in (2, 1):
        i = 0
        while i < n:
            if at[i] >= level:
                j = i
                while j < n and at[j] >= level:
                    j += 1
                c[i:j], at[i:j] = c[i:j][::-1], at[i:j][::-1]
                i = j
            else:
                i += 1
    return ''.join(c)


ALIKE = {'`': "'", '\u00b4': "'", '\u02bc': "'", '\u02bb': "'", '\u05be': '-', '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2212': '-', '\u2015': '\u2014', '|': '\u00b7', '\u2022': '\u00b7', '\\': '/', '_': ' ', '~': '-'}


class Letters:
    def __init__(self):
        with open(os.path.join(KIT, 'letters.json'), encoding='utf8') as f:
            d = json.load(f)
        self.size, self.at = float(d['size']), d['at']

    def known(self, t):
        """The name in letters that are there: signs nobody sees go, an accent that was never cut is left out. None: it is written in others."""
        out = ''
        for c in unicodedata.normalize('NFC', t):
            if unicodedata.category(c) in ('Cf', 'Mn', 'Cc') and c not in ' \t\n':      # (marks that only steer the direction, vowel points)
                continue
            c = ' ' if c.isspace() else c
            c = c if c in self.at else ALIKE.get(c) or unicodedata.normalize('NFKD', c)[:1]
            if c not in self.at:
                return None
            out += c
        return ' '.join(out.split())

    def long(self, t):
        return sum(self.at[c][6] for c in t) / self.size

    def broken(self, t, wide, one=300, two=336):
        """-> (how high the letters are, the lines): one line or two, whichever shows the name larger"""
        fit = lambda ls, high: min(400, wide / max(self.long(x) for x in ls), high / (.80 * len(ls)))
        w = t.split()
        best = (fit([t], one if len(w) < 2 else two - 6), [t])
        for k in range(1, len(w)):
            ls = [' '.join(x).strip(' -\u2013\u2014') or ' '.join(x) for x in (w[:k], w[k:])]           # (a line neither starts nor ends with a dash)
            s = fit(ls, two * 1.10)
            told = s * (1.3 if w[k - 1][-1:] in ':-\u2013\u2014\u00b7,' or w[k][0] in '-\u2013\u2014\u00b7(' else 1.)          # (it reads best where the name itself takes a breath)
            if s > best[0] * 1.18 if len(best[1]) == 1 else told > tell:
                best, tell = (s, ls), told
        return best

    def drawn(self, t, wide=1640, one=300, two=336):
        """The name as a grey picture, just as large as it is -> (picture, how far it goes below the line it stands on, height of the letters)"""
        size, ls = self.broken(t, wide, one, two)
        right, k = any('\u0590' <= c <= '\u05ff' for c in t), size / self.size
        wide, base, rows, step, n = int(max(self.long(x) for x in ls) * self.size) + 80, int(self.size), [], 0, 48
        for x in ls:
            row, at = Image.new('L', (wide, int(self.size * 1.5)), 0), (wide - self.long(x) * self.size) / 2.
            for c in seen(x, right):
                gx, gy, gw, gh, ox, oy, go, rare = self.at[c]
                if gw:
                    g = kit('letters2' if rare else 'letters').crop((gx, gy, gx + gw, gy + gh))
                    row.paste(255, (int(at + ox), base + oy), g)
                at += go
            rows.append(row)
        full = rows[0]
        if len(rows) > 1:                               # as near as they come without a leg of the upper line standing on a letter of the lower one
            for i in range(n):
                a, b = (q.crop((max(0, wide * i // n - 8), 0, min(wide, wide * (i + 1) // n + 8), q.height)).getbbox() for q in rows)
                if a and b:
                    step = max(step, a[3] - b[1])
            step = max(step + int(self.size * .07), int(self.size * .80))
            full = Image.new('L', (wide, rows[1].height + step), 0)
            full.paste(rows[0], (0, 0))
            full.paste(255, (0, step), rows[1])
            base += step
        b = full.getbbox()
        if not b:
            return None, 0, size
        g, k = full.crop(b), min(k, 372. / (b[3] - b[1]))
        return g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))), LAN), max(0, int(round((b[3] - base) * k))), k * self.size


def plane(q, w, h):
    """The eight numbers with which a picture of w x h comes to lie in the four corners q (from the upper left, clockwise)."""
    m = []
    for (x, y), (u, v) in zip(q, ((0, 0), (w, 0), (w, h), (0, h))):
        m += [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]]
    for i in range(8):
        p = max(range(i, 8), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        m[i] = [v / float(m[i][i]) for v in m[i]]
        for r in range(8):
            if r != i and m[r][i]:
                m[r] = [a - m[r][i] * b for a, b in zip(m[r], m[i])]
    return [r[8] for r in m]


# ---------------------------------------------------------------- one film
def scale(box, cw, ch, tall=False):
    """As high as the place; a wide group may lose something at its sides, but nobody becomes small."""
    w, h = box[2] - box[0], box[3] - box[1]
    if tall:
        return min(ch / float(h), cw * 1.45 / w)
    ch *= HIGH
    return max(min(cw / float(w), ch / float(h)), min(ch * .80 / h, cw * 1.32 / w))


def nearer(p):
    """Nobody stands there with a hole in the middle: whoever stands apart comes nearer -> [(how far to the left, its pieces)], in 320ths"""
    units = []
    for x in sorted(p, key=lambda x: min(a for _, a, _ in x[1])):
        a, b = min(v for _, v, _ in x[1]), max(v for _, _, v in x[1])
        if units and units[-1][1] - a > .35 * min(b - a, units[-1][1] - units[-1][0]):         # stands in front of the one before, or above them
            units[-1][1] = max(units[-1][1], b)
            units[-1][2].append(x)
        else:
            units.append([a, b, [x]])
    edge, gone, out, wide = {}, 0, [], None
    for a, b, l in units:
        left, right = {}, {}
        for _, r in l:
            for y, s, e in r:
                left[y], right[y] = min(s, left.get(y, 999)), max(e, right.get(y, 0))
        if edge:
            room = min(left[y] - gone - max(edge.get(y + k, -999) for k in (-6, -4, -2, 0, 2, 4, 6)) for y in left) - 13
            gone += max(0, min(room, a - gone - wide[1] + int(.20 * min(b - a, wide[1] - wide[0]))))          # they may overlap a little, one over the other, but never touch
        for y in right:
            edge[y] = max(edge.get(y, -999), right[y] - gone)
        wide = (a - gone, b - gone)
        out.append((gone, l))
    cut = lambda l, left: sum(1 for _, r in l for _, a, b in r if (a <= 2 if left else b >= 318)) > 30
    if gone < 8 or cut(units[0][2], True) and cut(units[-1][2], False):        # (cut by both sides of the picture: then the hole is how it was meant)
        return [(0, p)]
    return out


def region(l, size, more=5):
    """Pieces -> where they are, as a mask"""
    im = Image.new('L', (320, 180), 0)
    for _, r in l:
        for y, a, b in r:
            im.paste(255, (a, y, b, y + 1))
    return im.filter(ImageFilter.MaxFilter(more)).resize(size, LIN).point([255 if v > 60 else 0 for v in range(256)])


def shifted(im, dx):
    return ImageChops.offset(im, -4 * dx, 0) if dx else im


def stands(outline):
    """The bare outline -> (outline of whoever can stand there, the place in the picture, why nobody can ('': somebody can), numbers, how they come nearer to each other)"""
    m = outline.getchannel('A') if 'A' in outline.getbands() else outline.convert('L')
    m = crisp(m.resize((960, 540), CUB))
    p = pieces(m.resize((320, 180), BOX), 90)
    many = sum(n for n, _ in p)
    if many < 700:
        return None, None, 'nobody', (many / 57600.,), None
    about = lambda ps, dx=0: (min(a for _, r in ps for _, a, _ in r) - dx, min(r[0][0] for _, r in ps), max(b for _, r in ps for _, _, b in r) - dx, max(r[-1][0] for _, r in ps) + 1)
    together = lambda us: tuple(f(v) for f, v in zip((min, min, max, max), zip(*(about(l, dx) for dx, l in us))))
    x0, y0, x1, y1 = about([x for x in p if x[0] > .04 * many] or p)          # (a crowd of thirty equal ones: all of them)
    # a hand, a head, a bird: what hangs in the air by itself goes, whoever reaches the ground stays
    stay = [(n, r) for n, r in p if n >= .02 * many and not (n < .20 * many and r[-1][0] + 1 < y1 - (.22 if r[-1][0] - r[0][0] > .35 * (y1 - y0) else .13) * (y1 - y0))]
    high = lambda b: min(1., min(CW * 1.32 / (b[2] - b[0]) / 4, CH * HIGH / (b[3] - b[1]) / 4) * 4 * (b[3] - b[1]) / (CH * HIGH))
    alone, units = False, nearer(stay) if stay else []
    if stay and high(together(units)) < .74 and len(stay) > 1:      # a wide row of them would be low: then the one who fills the place best stands there alone
        best = max(stay, key=lambda x: x[0] * high(about([x])) * (scale([4 * v for v in about([x])], CW, CH) <= 2.7))
        if best[0] > .18 * many and scale([4 * v for v in about([best])], CW, CH) <= 2.7:
            stay, alone, units = [best], True, [(0, [best])]
    if len(stay) < len(p) and stay:
        keep = Image.new('L', (320, 180), 0)
        for _, r in stay:
            for y, a, b in r:
                keep.paste(255, (a, y, b, y + 1))
        gone = Image.new('L', (320, 180), 0)
        for x in p:
            if x not in stay:
                for y, a, b in x[1]:
                    gone.paste(255, (a, y, b, y + 1))
        gone = ImageChops.subtract(gone.filter(ImageFilter.MaxFilter(5)), keep.filter(ImageFilter.MaxFilter(3))).resize((960, 540), LIN)
        m = ImageChops.multiply(m, ImageChops.invert(gone.point(curve(lambda v: v * 3))))
    air, ground = False, about(stay)[3] if stay else 0
    for n, r in stay:                   # a straight line in mid-air: the picture is put together out of several, one over the other
        rows = {}
        for y, a, b in r:
            rows[y] = rows.get(y, 0) + b - a
        low = max(rows)
        air = air or n > .20 * many and low < ground - .45 * (ground - about(stay)[1]) and rows.get(low - 2, 0) > .55 * max(rows.values()) and rows[low] > .40 * max(rows.values())
    m = m.resize((1280, 720), CUB)
    if not any(dx for dx, _ in units):
        units = None
    else:
        first = [ImageChops.multiply(m, region(l, m.size)) for _, l in units]
        near = shifted(first[0], units[0][0])
        for f, (dx, _) in zip(first[1:], units[1:]):
            near = ImageChops.lighter(near, shifted(f, dx))
    before = m
    m = near if units else m
    box = m.point([255 if v > 110 else 0 for v in range(256)]).getbbox()
    if not stay or not box:
        return None, None, 'nobody', (0,), None
    w, h, k = box[2] - box[0], box[3] - box[1], scale(box, CW, CH)
    full = sum(m.crop(box).resize((64, 36), BOX).tobytes()) / 255. / 2304
    few = m.resize((320, 180), BOX)
    half = few.point([255 if 45 < v < 205 else 0 for v in range(256)]).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))          # (wider than hair or an edge: whoever cut them out did not know whether that is still them)
    few = few.point([255 if v > 110 else 0 for v in range(256)])          # a strip, a signature, a splinter: as large as it would stand there, there is no body in it
    body = sum(few.filter(ImageFilter.MinFilter(max(3, int(round(12 / k)) | 1))).tobytes()) / float(max(1, sum(few.tobytes())))
    why = 'too small' if k > 2.9 else 'too low' if h * k < .74 * CH * HIGH else 'thin' if full < .16 or body < .155 else 'in the air' if air else 'not sure' if sum(half.tobytes()) > .05 * sum(few.tobytes()) else ''
    return m, box, why, (many / 57600., k, h * k / CH / HIGH, w * k / CW, full, box[3] / 720., int(alone), units[-1][0] if units else 0), (before, units)


class Film:
    def __init__(self, picture, outline=None, name='', poster=None):
        self.pic = picture.convert('RGB')
        if self.pic.size != (1280, 720):
            self.pic = self.pic.resize((1280, 720), LAN)
        self.name, self.mask, self.box, self.why, self.poster, self.tall, self.head = name, None, None, 'no outline', poster, False, False
        self.sure = True          # (whoever draws says so when the outline has not come yet)
        self.no, self.fig, self.there = Image.new('L', (1280, 720), 0), self.pic, None          # there: where they are in the picture itself
        if outline is not None:
            self.mask, self.box, self.why, _, came = stands(outline)
            if self.why:
                self.mask = None
            else:
                self.there, units = came
                x0, y0, x1, y1 = self.box
                if units:
                    self.fig = self.pic.copy()
                    for dx, l in units:
                        if dx:
                            self.fig.paste(shifted(self.pic, dx), (0, 0), shifted(region(l, (1280, 720)), dx))
                    x0, _, x1, _ = self.there.point([255 if v > 110 else 0 for v in range(256)]).getbbox()
                self.cut = dict(l=x0 <= 6, r=x1 >= 1274, b=y1 >= 714, t=y0 <= 4)
                wide = sum(v > 120 for v in self.there.crop((x0, 3, x1, 4)).tobytes()) / float(x1 - x0) if self.cut['t'] else 0
                self.tall, self.head = wide > .05, .05 < wide < .4
        self.h, self.c, self.deep, self.pale = self.light()
        self.lit = self.big = self.word = self.room = None

    def light(self):
        """The colour the light has in this film: the strongest one in its picture (what somebody wears counts twice, a face does not), made bright."""
        a, k, bins = self.pic.resize((96, 54), BOX).tobytes(), (self.there or self.no).resize((96, 54), BOX).tobytes(), [0.] * 60
        for i in range(5184):
            r, g, b = a[3 * i], a[3 * i + 1], a[3 * i + 2]
            mx, mn = max(r, g, b), min(r, g, b)
            d = mx - mn
            if mx <= 40 or d <= .18 * mx:
                continue
            sat, d = d / float(mx), float(d)
            hue = (((g - b) / d) % 6 if mx == r else (b - r) / d + 2 if mx == g else (r - g) / d + 4) / 6.
            v = sat ** 2.4 * (mx / 255.) ** 1.1 * (1 + 1.2 * k[i] / 255.)
            bins[int(hue * 60) % 60] += v * .15 if abs(hue - .065) < .035 and sat < .62 and k[i] > 127 else v
        near = [sum(bins[(j + q) % 60] * (3 - abs(q)) for q in range(-2, 3)) for j in range(60)]
        top = max(near)
        h, s = (near.index(top) + .5) / 60., .10 + .56 * min(1., top / 9. / 5184 * 60) ** .6
        if h < .035 or h > .94:
            h = .045                    # (red light: an orange that glows, not a pink)
        rgb = lambda *a: tuple(255 * v for v in colorsys.hsv_to_rgb(*a))
        return h, rgb(h, s, 1.), rgb(h, min(1., s * 1.42), .72), rgb(h, s * .34, 1.)

    # ------------------------------------------------ whoever stands there
    def body(self, cw, ch):
        """They alone, in a box of cw x ch, without the light of the place they were taken from at their edges -> (picture, outline)"""
        x0, y0, x1, y1 = self.box
        w, h, k = x1 - x0, y1 - y0, scale(self.box, cw, ch * LOWER if self.head else ch, self.tall)
        size = max(2, int(w * k)), max(2, int(h * k))
        im, m = self.fig.crop(self.box), self.mask.crop(self.box)
        inner = m.point([255 if v > 250 else 0 for v in range(256)]).filter(ImageFilter.MinFilter(5))
        q = max(1, w // 4), max(1, h // 4)
        few = im.copy()
        few.putalpha(inner)
        few = few.resize(q, BOX)
        base = Image.new('RGB', q, im.resize((1, 1), BOX).getpixel((0, 0)))
        for d in (48, 24, 12, 4, 2, 1):             # the colours of what lies further inside go on to the edge and beyond it (where next to nothing of it is in a place, its colour is only guessed: not from there)
            s = few.resize((max(1, q[0] // d), max(1, q[1] // d)), BOX).resize(q, CUB if d > 1 else BOX) if d > 1 else few
            base = Image.composite(s.convert('RGB'), base, s.getchannel('A').point(curve(lambda v: (v - 24) * 4)))
        # further from there than hair reaches it is not an edge any more but something dim: that keeps its own colours
        far = blur(inner.resize(q, BOX).point([255 if v else 0 for v in range(256)]).filter(ImageFilter.MaxFilter(11)), 2).point([255 - v for v in range(256)]).resize(size, LIN)
        out = Image.composite(im.resize(size, LAN), base.resize(size, CUB), ImageChops.lighter(far, blur(inner.resize((max(1, size[0] // 2), max(1, size[1] // 2)), LIN), .6 * k).resize(size, LIN)))
        if k > 1:
            out = out.filter(ImageFilter.UnsharpMask(2, 45, 2))
        m = m.resize(size, CUB)
        at = ((cw - size[0]) // 2, ch - size[1])
        few = m.resize((max(1, size[0] // 2), max(1, size[1] // 2)), BOX)
        edge = wrap(few, 3.5 * cw / 1240., (at[0] // 2, at[1] // 2), (cw // 2, ch // 2), dict(self.cut, t=self.tall)).resize((cw, ch), LIN)
        if self.cut['b']:
            m = ImageChops.multiply(m, down(size, lambda y: ss((size[1] - 1 - y) / (.02 * size[1]))))
        if self.cut['l'] or self.cut['r']:
            far = {}                    # how much of them the side of the picture cuts: a sleeve ends softly, half a face goes into the light bit by bit
            for side, x in (('l', 0), ('r', w - 1)):
                far[side] = (.10 + .20 * min(1., sum(v > 127 for v in self.mask.crop((x0 + x, y0, x0 + x + 1, y1)).tobytes()) / (.55 * h))) * size[0] if self.cut[side] else 0
                far[side] = min(far[side], .30 * size[1])
            m = ImageChops.multiply(m, across(size, lambda x: (ss(x / far['l']) if far['l'] else 1) * (ss((size[0] - 1 - x) / far['r']) if far['r'] else 1)))
        if self.tall:                   # the one in the middle is higher than the screen; on the slope the haze takes the head
            m = ImageChops.multiply(m, down(size, lambda y: ss(y / ((.055 if self.head else .035) * ch if cw == CW else .22 * ch))))
        pic, al = Image.new('RGB', (cw, ch)), Image.new('L', (cw, ch), 0)
        pic.paste(out, at)
        al.paste(m, at)
        if at[0] < 0:
            al = ImageChops.multiply(al, across((cw, ch), lambda x: ss(min(x, cw - 1 - x) / (.105 * cw))))
        return pic, al, edge

    def slab(self):
        """Nobody can stand there: then it is the film's poster, as high as a tower, cut out of thick stone and turned a little -> (picture, outline)"""
        if self.poster:
            p = self.poster.convert('RGB')
        else:                                       # without a poster the most lively upright part of the picture
            e = self.pic.convert('L').resize((128, 72), BOX).filter(ImageFilter.FIND_EDGES).resize((128, 1), BOX).tobytes()
            x = max(range(0, 81, 4), key=lambda x: sum(e[x:x + 48]) - abs(x - 40) * 2) * 10
            p = self.pic.crop((x, 0, x + 480, 720))
        w, h = p.size
        if w > .8 * h:
            p = p.crop(((w - int(h * .667)) // 2, 0, (w + int(h * .667)) // 2, h))
        p = p.resize((500, 750), LAN)
        x0, x1, x2, y0, d = 392., 822., 868., 104., 20.            # its left edge, its right edge, how thick it is, its top, and how much lower the far edge is
        low = float(CH + 60)
        front = p.transform((CW, CH), Image.PERSPECTIVE, plane(((x0, y0 + d), (x1, y0), (x1, low), (x0, low - 14)), 500, 750), CUB)
        a = Image.new('L', (500, 750), 255).transform((CW, CH), Image.PERSPECTIVE, plane(((x0, y0 + d), (x1, y0), (x1, low), (x0, low - 14)), 500, 750), LIN)
        shade = across((CW, CH), lambda x: .78 + .22 * ss((x - x0) / (x1 - x0)))
        front = dim(front, shade)
        side = Image.new('L', (46, 750), 255).transform((CW, CH), Image.PERSPECTIVE, plane(((x1, y0), (x2, y0 + 9), (x2, low), (x1, low)), 46, 750), LIN)
        out = Image.new('RGB', (CW, CH), ints(v * .16 for v in self.deep))
        out.paste(ints(v * .30 + 6 for v in self.deep), (0, 0, CW, CH), side)
        out.paste(front, (0, 0), a)
        edge = ImageChops.subtract(a, ImageChops.offset(a, -3, 2))                  # light on the edge that is nearest
        out = Image.composite(Image.new('RGB', out.size, ints(v * .5 + 128 for v in self.c)), out, edge.point(curve(lambda v: v * .8)))
        al = ImageChops.lighter(a, side)
        return out, al, wrap(al.resize((CW // 2, CH // 2), BOX), 3.5).resize((CW, CH), LIN)

    def small(self):
        if self.mask:
            im, al, e = self.body(SW, SH)
        else:
            im, al, e = (x.resize((SW, SH), LAN) for x in self.big or self.slab())
        im = im.convert('RGB', matrix(.78, .90))
        e = ImageChops.multiply(e, down((SW, SH), lambda y: .60 * max(0., min(1., 1.15 - 1.1 * y / SH))))
        im = Image.composite(Image.new('RGB', im.size, ints(min(255, v * .55 + 92) for v in self.c)), im, e)
        im.putalpha(al)
        return stone(im)

    def giant(self):
        self.big = im, al, e = self.body(CW, CH) if self.mask else self.slab()
        im = im.point(curve(lambda v: (v - 118) * 1.08 + 118) * 3)
        im = Image.composite(Image.new('RGB', im.size, ints(min(255, v * .9 + 34) for v in self.c)), im, e.point(curve(lambda v: v * .86)))
        im = dim(im, down((CW, CH), lambda y: max(.30, min(1., 1.06 - (y - 420) / 420.))))
        lay(im, [v * 1.02 for v in self.deep], kit('mist1').resize((CW, CH), LIN))
        im.putalpha(al)
        self.stood = im.resize((CW // 2, CH // 2), BOX)
        return im

    # ------------------------------------------------ the world
    def without(self):
        """The picture with whoever stands in it painted over: what lies round them goes on behind them."""
        im = self.pic.resize((480, 270), BOX)
        if not self.mask:
            return im
        m = self.there.point([0 if v > 3 else 255 for v in range(256)]).resize((480, 270), BOX).point([255 if v > 254 else 0 for v in range(256)]).filter(ImageFilter.MinFilter(5))
        im.putalpha(m)
        out = None
        for w, h in ((8, 5), (15, 8), (30, 17), (60, 34), (120, 68), (240, 135), (480, 270)):
            s = im.resize((w, h), BOX) if w < 480 else im
            s = s.resize((480, 270), CUB) if w < 480 else s
            c = s.convert('RGB')
            out = c if out is None else Image.composite(c, out, s.getchannel('A').point(curve(lambda v: v * 2)))
        return out

    def sky(self):
        if self.mask:
            im = blur(self.without(), 1.2).resize((1080, 608), CUB)
        elif self.sure:
            im = self.pic.resize((1080, 608), LAN)
        else:           # nobody knows yet who stands there: only the light of the picture, or they would stand in it a second time when they step out
            im = blur(blur(self.pic.resize((120, 68), BOX), 5), 4).resize((1080, 608), CUB)
        im = im.crop((60, 45, 1020, 395)).convert('RGB', matrix(1.30))
        g = im.convert('L').histogram()
        n, m = 0, 0
        while n < .70 * 960 * 350:
            n, m = n + g[m], m + 1
        k = min(1.5, max(.55, 84. / max(30., m)))
        u = lambda v: min(1., v * k / 255.)
        im = im.point(curve(lambda v: 255 * 1.12 * (u(v) ** 2 * (3 - 2 * u(v)) * .65 + u(v) * .35)) * 3)
        im = dim(im, down((960, 350), lambda y: (.50 + .62 * max(0., min(1., (2 * y - 60) / 560.))) / 1.12))
        for n, c in (('low', self.deep), ('sun', self.deep), ('core', self.pale)):
            im = shine(im, kit(n), c)
        dark = im.convert('L').point(curve(lambda v: 255 - v * 1.7))
        im = dim(im, dark.point(curve(lambda v: 255 - .55 * v)))
        other = [255 * .20 * v for v in colorsys.hsv_to_rgb((self.h + .5) % 1, .55, 1.)]
        im = ImageChops.add(im, tint(ImageChops.multiply(dark, down((960, 350), lambda y: .45 + .55 * max(0., 1 - y / 320.))), other))
        lay(im, [v * 1.05 for v in self.deep], kit('cloud'))
        im = dim(im, kit('shade'))
        self.clear = im.copy()
        for n, hazy, bright in (('ridge1', .72, .55), ('ridge2', .50, .44)):
            r, e, _, a = kit(n).split()
            t = Image.merge('RGB', [r.point(curve(lambda v, c=c, d=d: v * (c / 255. * .9 + .1) * bright * (1 - hazy) + d * .92 * hazy)) for c, d in zip(self.c, self.deep)])
            t = Image.composite(Image.new('RGB', t.size, ints(v * 1.05 + 16 for v in self.c)), t, e.point(curve(lambda v: v * .55)))
            im.paste(t, (0, 0), a)
        lay(im, [v * .92 for v in self.deep], kit('haze'))
        gm = Image.new('L', (960, 350), 0)
        if self.mask or self.big:
            al = (self.big or self.body(CW // 2, CH // 2))[1]
            gm.paste(al.resize((CW // 2, CH // 2), BOX), ((960 - CW // 2) // 2, 0))
        ray = ImageChops.multiply(ImageChops.multiply(self.clear.convert('L').point(curve(lambda v: v * 1.25 - 25)), kit('rayw')), ImageChops.invert(gm)).resize((480, 175), BOX)
        for z in (1.018, 1.037, 1.075, 1.15, 1.30):             # light that streams outwards
            ray = Image.blend(ray, ray.transform(ray.size, Image.AFFINE, (1 / z, 0, 240 * (1 - 1 / z), 0, 1 / z, 107 * (1 - 1 / z)), LIN), .5)
        if self.mask or self.big:
            im = shine(im, blur(gm, 21).point(curve(lambda v: v * .62)), self.c)
        im = shine(im, ray.resize((960, 350), CUB).point(curve(lambda v: v * .85)), self.c)
        self.lit = im
        return self.grained(dim(im, kit('frame')))

    def grained(self, im):
        g = kit('grain').resize(im.size) if kit('grain').size[1] < im.size[1] else kit('grain').crop((0, 0, min(960, im.width), im.height)).resize(im.size)
        return ImageChops.add(im, Image.merge('RGB', (g, g, g)), 1, -2)

    def air(self):
        def at(y, xs, ys):
            for (a, b), (c, d) in zip(zip(xs, xs[1:]), zip(ys, ys[1:])):
                if y <= b:
                    return c + (d - c) * max(0., (y - a)) / float(b - a)
            return ys[-1]
        rows = b''
        for i in range(175):
            y = 4 * i + 2
            br = at(y, (0, 400, 600, 700), (.50, .62, .86, 1.))
            rows += bytes(bytearray(ints(v * .95 * br for v in self.deep) + (lim(255 * at(y, (0, 110, 170, 400, 560, 640, 700), (0, 0, .20, .30, .42, .55, .64))),))) * 8
        return Image.frombytes('RGBA', (8, 175), rows)

    def floor(self):
        """Sky, giant and name once more, upside down on black stone; light falls through between the letters towards whoever looks."""
        if not self.lit:
            self.sky()
        b = self.lit.copy()
        g = getattr(self, 'stood', None) or self.giant() and self.stood
        if g:
            b.paste(g, ((960 - CW // 2) // 2, 0), g)
        glow = down((960, 350), lambda y: .55 * 2.718281828 ** (-((2 * y - HZ) / 26.) ** 2))
        b = shine(b, ImageChops.multiply(glow, kit('rayw')), self.c)
        w, h = 960, 190
        up = b.crop((0, 350 - h, w, 350)).transpose(Image.FLIP_TOP_BOTTOM)
        q = lambda y: y / float(h - 1)
        im = Image.composite(blur(up, 7), blur(up, 1.5), down((w, h), q))
        im = dim(im, down((w, h), lambda y: .80 * (1 - q(y)) ** 2.1 + .03))
        im = ImageChops.add(im, Image.new('RGB', im.size, INK))
        side = across((w, h), lambda x: 1 - .42 * min(1., abs(2 * x + 1 - VX) / 960.) ** 3.2)
        if self.name_():
            word, al, base = self.word                  # half as large as on the screen, from line NT on
            at = (base - HZ) // 2                       # where they stand, on this picture
            foot = al.crop((0, (base - NT) // 2 - 30, w, (base - NT) // 2)).resize((w, 1), BOX).filter(ImageFilter.BoxBlur(2)).resize((w, 4), Image.NEAREST)
            sh = foot.transform((w, h - at), Image.PERSPECTIVE, (1, 480 / 190., 0, 0, 0, 2, 0, 1 / 190.), LIN)
            full = Image.new('L', (w, h), 0)
            full.paste(sh, (0, at))
            dn = lambda y: max(0., min(1., (y - at) / 150.))
            beam = Image.new('L', (w, h), 0)
            beam.paste(ImageChops.invert(sh), (0, at))
            beam = ImageChops.multiply(ImageChops.multiply(beam, down((w, h), lambda y: .30 * (1 - dn(y)) ** 1.7 if y >= at else 0)), across((w, h), lambda x: 2.718281828 ** (-((2 * x - VX) / 620.) ** 2)))
            im = shine(im, blur(beam, 1.5), self.c)
            im = dim(im, ImageChops.invert(ImageChops.multiply(full, down((w, h), lambda y: .55 * (1 - dn(y)) ** 1.3 if y >= at else 0))))
            top = (base - NT) // 2
            r, a = (x.crop((0, 0, w, top)).transpose(Image.FLIP_TOP_BOTTOM).crop((0, 0, w, h - at)) for x in (word, al))
            a = ImageChops.multiply(blur(a, 1.2), down(a.size, lambda y: .72 * max(0., 1 - 2 * y / 250.) ** 1.5))
            im.paste(blur(r, 1.2).point(curve(lambda v: v * .75) * 3), (0, at), a)
        im = lay(dim(im, side), INK, down((w, h), lambda y: .55 * max(0., min(1., (2 * y - 70) / 170.))))
        full = Image.new('RGB', (990, h))
        full.paste(im.resize((990, h)), (0, 0))
        full.paste(im, (15, 0))
        return self.grained(full)

    def name_(self):
        """The name as solid letters which stand on the floor, seen from low down: whatever is further away goes to the point on the horizon. None when it is written in letters that are not in KIT."""
        if self.word is not None:
            return self.named
        self.word, self.named = (), None
        L = Letters()
        name = L.known(self.name)
        if not name:
            return None
        m, under, size = L.drawn(name, 1640, *(self.room or ()))
        if not m:
            return None
        base = BASE - max(0, under - 38)
        lx, ly = VX - m.width // 2, base + under - m.height - NT
        face = Image.new('L', (W, NH), 0)
        face.paste(m, (lx, ly))
        # ---- how thick they are
        half = face.resize((960, NH // 2), BOX)
        rgb, al, n = Image.new('RGB', half.size), Image.new('L', half.size, 0), 18
        for k in range(n, 0, -1):
            q = k / float(n)
            z = 1 - .080 * q
            b = half.transform(half.size, Image.AFFINE, (1 / z, 0, 480 * (1 - 1 / z), 0, 1 / z, (HZ - NT) / 2. * (1 - 1 / z)), LIN)
            rgb.paste(ints(v * (.12 + .74 * q ** 1.6) for v in self.deep), (0, 0) + half.size, b)
            al = ImageChops.lighter(al, b)
        # ---- a wall of light stone, lit from above, with the film's light coming up from the floor
        t = lambda y: max(0., min(1.2, (y - ly) / float(max(1, base - NT - ly))))
        g = ImageChops.multiply(kit('stone'), down((W, NH), lambda y: 1 - .30 * t(y) ** 1.7)).point(curve(lambda v: v * 1.10))
        s = blur(face, .9)
        g = ImageChops.add(g, ImageChops.subtract(s, ImageChops.offset(s, 0, 2)).point(curve(lambda v: v * .30)))
        g = ImageChops.multiply(g, ImageChops.invert(ImageChops.subtract(s, ImageChops.offset(s, 0, -2)).point(curve(lambda v: v * .45))))
        top = max(self.c)
        im = Image.merge('RGB', [g.point(curve(lambda v, c=c: v * (c / top * .15 + .85))) for c in self.c])
        low = lambda y: max(0., min(1., (t(y) - .70) / .4))
        im = dim(im, down((W, NH), lambda y: 1 - .30 * low(y)))
        im = ImageChops.add(im, tint(down((W, NH), low), [v * .34 for v in self.deep]))
        # ---- together, with the dark they make round themselves
        body, ba = rgb.resize((W, NH), CUB), al.resize((W, NH), CUB)
        body.paste(im, (0, 0), face)
        ba = ImageChops.lighter(ba, face)
        small = ba.resize((960, NH // 2), BOX)
        dark = ImageChops.multiply(blur(small, 15), down((960, NH // 2), lambda y: .42 * min(1., y / 24.) * max(0., min(1., (HZ + 60 - NT - 2 * y) / 60.)))).resize((W, NH), LIN)
        whole = ImageChops.add(ba, ImageChops.multiply(dark, ImageChops.invert(ba)))
        self.word = body.resize((960, NH // 2), BOX), small, base
        black = Image.new('RGB', body.size)
        black.paste(body, (0, 0), ba.point(curve(lambda v: 255. * v / (v + .30 * (255 - v)) if v else 0)))
        black.putalpha(whole)
        self.named = black
        return black


class Place(Film):
    """Where no film is: a channel, a tile of the settings, a question. The sky and the giant of gold came with the skin; its name is drawn here, and what the floor shows of it."""
    def __init__(self, name, light, sky, figure, room):
        self.name, self.room, self.sure, self.why, self.mask, self.poster, self.tall, self.head = name, room, True, '', None, None, False, False
        self.h, self.c, self.deep, self.pale = light
        self.lit, self.stood, self.big, self.word = sky.convert('RGB'), figure, None, None


def save(im, path, kind=''):
    """jpg for what fills its place, png for what stands free."""
    if (kind or path)[-3:] == 'jpg':
        im.save(path, 'JPEG', quality=92, subsampling=0)
    else:
        im.save(path, 'PNG', compress_level=2)
