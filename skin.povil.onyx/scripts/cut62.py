# -*- coding: utf-8 -*-
"""A film nobody has prepared yet: from the bare outline of whoever stands in front (cut once, for everybody, by the server) to what the skin shows.
Runs on the viewer's own device, once for a film, in the background. Needs only Pillow, which every Kodi brings along; opens no address and writes only where it is told to.
    ready(outline, picture) -> (line for the index, mask, soft mask for the shadow); the masks are None when nobody should step out"""
import json, os
from PIL import Image, ImageChops, ImageFilter, ImageStat
W, H, BOX, LIN = 960, 540, Image.BOX, Image.BILINEAR
REACH = 34
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cams.json'), encoding='utf8') as _f:
    CAMS = [tuple(c) for c in json.load(_f)]


def ss(a, b, x):
    t = max(0., min(1., (x - a) / float(b - a)))
    return t * t * (3 - 2 * t)


def across(fn):
    """A picture in which every column has one value, fn(x) between 0 and 1."""
    return Image.frombytes('L', (W, 1), bytes(int(255 * fn(x) + .5) for x in range(W))).resize((W, H), Image.NEAREST)


def down(fn):
    return Image.frombytes('L', (1, H), bytes(int(255 * fn(y) + .5) for y in range(H))).resize((W, H), Image.NEAREST)


def over(im, limit):
    return im.point([255 if v > limit else 0 for v in range(256)])


def pieces(im, limit):
    """What hangs together: [(how much, [(row, from, to), ...]), ...]"""
    w, h = im.size
    data = over(im, limit).tobytes()
    boss, runs, before = [], [], []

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
            b = w if b < 0 else b
            i = len(boss)
            boss.append(i)
            runs.append((y, a, b))
            now.append((a, b, i))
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


def drawn(size, parts):
    w, h = size
    o = bytearray(w * h)
    for r in parts:
        for y, a, b in r:
            o[y * w + a:y * w + b] = b'\xff' * (b - a)
    return Image.frombytes('L', size, bytes(o))


def inside(r, x0, y0, x1, y1):
    return sum(max(0, min(b, x1) - max(a, x0)) for y, a, b in r if y0 <= y < y1)


def specks(a):
    k = a.resize((W // 8, H // 8), BOX).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(7)).resize((W, H), LIN)
    return ImageChops.multiply(a, k.point([min(255, 3 * v) for v in range(256)]))


def crumbs(a):
    """The pieces that would float below or beside the window on their own go."""
    p = pieces(a.resize((320, 180), BOX), 110)
    if len(p) < 2:
        return a
    big = max(n for n, _ in p)
    keep = [r for n, r in p if n == big or (n > 14 and inside(r, 16, 24, 304, 131) > .45 * n)]
    return ImageChops.multiply(a, drawn((320, 180), keep).filter(ImageFilter.MaxFilter(7)).resize((W, H), LIN))


def seams(im):
    """A page made of several pictures: a straight line from side to side both ways."""
    g = im.convert('L').resize((320, 180), BOX)
    o = []
    for dx, dy, size, box, n in ((0, 1, (320, 179), (1, 180), 12), (1, 0, (319, 180), (320, 1), 16)):
        e = over(ImageChops.difference(g.crop((0, 0, size[0], size[1])), g.crop((dx, dy, dx + size[0], dy + size[1]))), 8)
        e = ImageChops.lighter(e, ImageChops.lighter(ImageChops.offset(e, 0, 1), ImageChops.offset(e, 0, -1)) if dy else ImageChops.lighter(ImageChops.offset(e, 1, 0), ImageChops.offset(e, -1, 0)))
        o.append(max(e.resize((1, size[1]) if dy else (size[0], 1), BOX).tobytes()[n:-n]) / 255.)
    return min(o)


def colour(im, m):
    """The strongest colour round whoever stands there: the light of the window."""
    a, k = im.resize((96, 54), BOX).tobytes(), m.resize((96, 54), BOX).tobytes()
    px = [(a[3 * i] / 255., a[3 * i + 1] / 255., a[3 * i + 2] / 255., 1 - k[i] / 255.) for i in range(96 * 54)]
    n, h, seen = float(len(px)), [0.] * 24, []
    for r, g, b, w in px:
        mx, mn = max(r, g, b), min(r, g, b)
        s = (mx - mn) / max(mx, .06)
        d = max(mx - mn, 1e-4)
        hue = ((g - b) / d) % 6 if mx == r else (b - r) / d + 2 if mx == g else (r - g) / d + 4
        i = int(hue * 4) % 24
        v = (s * mx) ** 1.6 * (w + .25)
        h[i] += v
        seen.append((r, g, b, i, v, s * mx))
    if max(x[5] for x in seen) < .12:
        c = [sum(x[j] for x in seen) / n for j in range(3)]
    else:
        t = [h[i] + .6 * (h[i - 1] + h[(i + 1) % 24]) for i in range(24)]
        top = t.index(max(t))
        near = [x for x in seen if min((x[3] - top) % 24, (top - x[3]) % 24) <= 1]
        q = max(sum(x[4] for x in near), 1e-5)
        c = [sum(x[j] * x[4] for x in near) / q for j in range(3)]
    q = max(max(c), .04)
    c = [v / q for v in c]
    up = max(0., min(.5, .62 - (.3 * c[0] + .59 * c[1] + .11 * c[2])))
    return '%02X%02X%02X' % tuple(int(255 * max(0., min(1., v + (1 - v) * up))) for v in c)


def light(im):
    """The first look at a picture nobody has cut: the colour of its light, and where it is quieter."""
    im.draft('RGB', (160, 90))          # an eighth of a jpeg is enough, and takes a hundredth of a second
    im = im.convert('RGB')
    return colour(im, Image.new('L', (8, 8), 0)), quieter(im)


def soften(im, a):
    """Where the picture itself has no edge the outline must not have one either. -> (mask, how much of the outline has none)"""
    w, h = 480, 270
    g, b = im.resize((w, h), BOX), over(a.resize((w, h), BOX), 127)
    thin, fat = b.filter(ImageFilter.MinFilter(3)), b.filter(ImageFilter.MaxFilter(3))
    rim = ImageChops.subtract(b, thin)
    rim.paste(0, (0, 0, w, 4)), rim.paste(0, (0, h - 4, w, h)), rim.paste(0, (0, 0, 4, h)), rim.paste(0, (w - 4, 0, w, h))
    twice = lambda x, r: x.filter(ImageFilter.BoxBlur(r)).filter(ImageFilter.BoxBlur(r))
    side = []
    for r in (thin, ImageChops.invert(fat)):
        side.append((twice(r, 3).tobytes(), twice(ImageChops.multiply(g, Image.merge('RGB', (r, r, r))), 3).tobytes()))
    line, spots, i = rim.tobytes(), [], -1
    (n0, c0), (n1, c1) = side
    count = 0
    while True:
        i = line.find(b'\xff', i + 1)
        if i < 0:
            break
        count += 1
        p, q = max(n0[i], 1), max(n1[i], 1)
        u = [c0[3 * i + k] / p for k in range(3)]
        v = [c1[3 * i + k] / q for k in range(3)]
        if max(abs(x - y) for x, y in zip(u, v)) < .075 and .3 * u[0] + .59 * u[1] + .11 * u[2] > .24:
            spots.append(i)

    def points(l):
        o = bytearray(w * h)
        for j in l:
            o[j] = 255
        return Image.frombytes('L', (w, h), bytes(o))
    if spots:
        x, y = twice(points(spots), 7).tobytes(), twice(rim, 7).tobytes()
        spots = [j for j in spots if x[j] > .55 * y[j]]
    part = len(spots) / float(max(1, count))
    if part < .25:              # a head keeps its outline; it is below that a body ends in mist or in the white
        spots = [j for j in spots if j >= w * (h // 2)]
    if len(spots) > .012 * count:
        p, o = points(spots).resize((w // 2, h // 2), BOX).point([255 if v else 0 for v in range(256)]), Image.new('L', (w // 2, h // 2), 255)
        for k in range(0, REACH, 2):
            v = int(255 * ss(0, REACH, k) + .5)
            o = ImageChops.darker(o, p.point([255 if not x else v for x in range(256)]))
            p = p.filter(ImageFilter.MaxFilter(3))
        a = ImageChops.multiply(a, o.resize((W, H), LIN))
    cut = flat(a)
    if cut >= 0:
        a = ImageChops.multiply(a, down(lambda y: ss(cut, cut + 44, y)))
    return a, part


def flat(a):
    """Heads that all end on one line: the picture was cut there. -> that row, or -1"""
    d, n, best = over(a, 127).transpose(Image.TRANSPOSE).tobytes(), [0] * 100, -1
    for x in range(W):
        y = d.find(b'\xff', x * H, x * H + 96)
        if y >= 0:
            n[y - x * H] += 1
    for r in range(90):
        if sum(n[r:r + 4]) > (.055 if r < 24 else .1) * W:
            best = r
    return best


def place(m, stay=''):
    """-> (number of the camera, side of the words, whether the words are where they were). stay: the side they are read on at this moment; they stay there unless it would look much worse"""
    gw, gh, d = 240, 135, m.resize((240, 135), BOX).tobytes()
    T, rows, cols = [[0.] * (gw + 1)], [], [0.] * gw
    for y in range(gh):
        s, up, now = 0., T[-1], [0.]
        for x in range(gw):
            v = d[y * gw + x]
            if v >= 77:
                s += v / 255.
                cols[x] += v / 255.
            now.append(up[x + 1] + s)
        T.append(now)
        rows.append(now[-1])
    A = T[-1][-1]
    if A < 40:
        return None
    r = lambda v, n: max(0, min(n, int(round(v / 8.))))

    def area(x0, y0, x1, y1):
        x0, x1, y0, y1 = r(x0, gw), r(x1, gw), r(y0, gh), r(y1, gh)
        return T[y1][x1] - T[y0][x1] - T[y1][x0] + T[y0][x0] if x1 > x0 and y1 > y0 else 0.
    first = next(i for i, v in enumerate(rows) if v / A > .006)
    s, half = 0., 0
    for x, v in enumerate(cols):
        s += v
        if s / A > .5:
            half = x
            break
    best = {}
    for k, (S, X, Y) in enumerate(CAMS):
        for left in (0, 1):
            if not (X <= 96 if not left else X + 1920 * S >= 1824):
                continue
            px, py = lambda x: (x - X) / S, lambda y: (y - Y) / S
            word = (area(px(120), py(300), px(870), py(840)) if left else area(px(1050), py(300), px(1800), py(840))) / A
            lost = ((area(px(1920), 0, 1920, 1080) if left else area(0, 0, px(0), 1080)) + area(0, 0, 1920, py(0))) / A
            top = Y + S * 8 * first
            step, high, foot = max(0, min(1, (200 - top) / 90.)), max(0, min(1.5, (44 - top) / 60.)), max(0, min(1, (985 - (Y + 1080 * S)) / 90.))
            wide = max(0, (X - 96) if left else 1824 - (X + 1920 * S)) / 800.
            home = abs(X + S * 8 * half - (1360 if left else 560)) / 500.
            v = 1 - 3.4 * max(0, word - .01) - 2.0 * lost + .30 * step - .5 * high - .12 * foot - .75 * (1 - S) - .10 * wide - .14 * home - .04 * abs(Y - 60) / 200. - .04 * abs(X) / 400.
            side = 'L' if left else 'R'
            if side not in best or v > best[side][0]:
                best[side] = (v, k, side)
    top = max(best.values())
    if stay in best and best[stay][0] > top[0] - .3:
        top = best[stay]
    return top[1], top[2], top[2] == stay


def settle(a, S, X, Y):
    """A wide piece that ends on a hard line in front of the wall, below the window, looks torn off: it goes out softly there."""
    w, h = 240, 135
    d = a.resize((w, h), BOX).tobytes()
    best = run = 0
    low, last = {}, -9
    for x in range(w):
        y = h - 1
        while y >= 0 and d[y * w + x] < 128:
            y -= 1
        if 3 <= y <= h - 3 and d[(y - 2) * w + x] > 200 and d[(y + 2) * w + x] < 55 and Y + S * 8 * y > 800:
            run = run + 1 if abs(y - last) <= 4 else 1
            low[x] = last = y
            best = max(best, run)
        else:
            run, last = 0, -9
    if best < .17 * w:
        return a
    o = bytearray(b'\xff' * (w * h))
    for x, y in low.items():
        for j in range(h):
            o[j * w + x] = int(255 * ss(0, 130, (y - j) * 8 * S) + .5)
    return ImageChops.multiply(a, Image.frombytes('L', (w, h), bytes(o)).filter(ImageFilter.GaussianBlur(1.6)).resize((W, H), LIN))


def strip(im, a, S, Y):
    """A row of little people under the great ones with a dark line between them, as posters have it: under the window they would hang in the air."""
    v = ImageChops.multiply(a.resize((320, 180), BOX), bright(im.resize((320, 180), BOX))).filter(ImageFilter.MaxFilter(3))
    d, gap = v.tobytes(), 0
    for y in range(max(0, int(round((846 - Y) / S / 6)) - 12), 180):
        if max(d[y * 320:(y + 1) * 320]) <= 40:
            gap += 1
        elif gap >= 2 and sum(n > 60 for n, _ in pieces(v.crop((0, y, 320, 180)), 40)) >= 4:
            return ImageChops.multiply(a, down(lambda j: 1 - ss(3 * (y - gap) - 45, 3 * (y - gap), j)))
        else:
            gap = 0
    return a


def bright(im):
    r, g, b = im.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def quieter(im):
    """Nobody steps out: the words go where the picture is quieter."""
    g = im.convert('L').resize((192, 108), BOX)
    e = ImageChops.difference(g.crop((0, 24, 191, 78)), g.crop((1, 24, 192, 78)))
    right, left = (ImageStat.Stat(e.crop((x, 0, y, 54))).mean[0] for x, y in ((105, 179), (13, 87)))
    return 'R' if right <= left * 1.15 else 'L'


def why_not(im, m):
    """Better nobody than a bad cut."""
    s = m.resize((320, 180), BOX).histogram()
    many = float(sum(s[128:]))
    area = many / 57600
    if area < .018 or area > .74:
        return 'nobody'
    if sum(s[31:225]) / many > .4:
        return 'blurred'
    if seams(im) > .965:
        return 'several pictures'
    round_ = ImageStat.Stat(im.convert('L').resize((320, 180), BOX), over(m.resize((320, 180), BOX).filter(ImageFilter.MaxFilter(9)), 40).point([255 - v for v in range(256)])).mean[0] if area < .7 else 99
    if area < .16 and round_ < 3:
        return 'a sign on black'
    g = im.convert('L').resize((320, 180), BOX)
    if all(ImageStat.Stat(g.crop(b)).extrema[0][0] > 250 for b in ((0, 20, 20, 160), (300, 20, 320, 160))):
        return 'a white page'
    return ''


def crisp(a):
    """An outline goes from nobody to somebody over five pixels of a television, and lies two inside the true edge. In between, the same person in the picture behind looks out,
    dark in the shadow: a second outline, and whoever stands in front looks blurred. Here the way takes less than four, and ends nearer to the edge. (Not on it: there the bright
    wall behind somebody's hair would shine round the head.) It is measured against what stands beside it, so whoever goes out softly at the foot still does."""
    m = a.filter(ImageFilter.MaxFilter(5))
    return ImageChops.darker(ImageChops.subtract(a, m.point([int(v * .05 + .5) for v in range(256)])).point([min(255, int(v / .47 + .5)) for v in range(256)]), m)


def ready(raw, im, stay=''):
    """raw: the outline as the server sends it, white or anything where somebody is, clear elsewhere; im: the film's picture"""
    m, im = (raw.getchannel('A') if 'A' in raw.getbands() else raw.convert('L')), im.convert('RGB')
    col, no = colour(im, m), why_not(im, m)
    a = None
    if not no:
        a = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(.8)).resize((W, H), Image.LANCZOS)
        a = crumbs(specks(a.point([max(0, min(255, int((v - 25.5) / .82 + .5))) for v in range(256)])))
        for box, fn in (((0, 60, 4, 420), lambda: across(lambda x: ss(0, 46, x))), ((W - 4, 60, W, 420), lambda: across(lambda x: ss(0, 46, W - 1 - x))), ((0, 0, W, 3), lambda: down(lambda y: ss(0, 34, y)))):
            e = a.crop(box)
            e = e.resize((e.width, 1) if e.width > e.height else (1, e.height), BOX).tobytes()
            if sum(v > 102 for v in e) > (.01 if len(e) == W else .02) * len(e):
                a = ImageChops.multiply(a, fn())        # somebody cut by the side of the picture goes out softly there
        a, part = soften(im, a)
        where = place(a, stay) if part <= .4 else None
        if not where:
            no = 'no outline'
    if no:
        return '%s00%s0-' % (quieter(im), col), None, None, no
    k, side, _ = where
    S, X, Y = CAMS[k]
    p = pieces(a.resize((320, 180), BOX), 90)
    big = max(n for n, _ in p) if p else 0
    box = [int(round(v)) for v in ((96 - X) / S / 6, (200 - Y) / S / 6, (1824 - X) / S / 6, (846 - Y) / S / 6)]
    off = [r for n, r in p if n != big and inside(r, *box) < .08 * n]
    if off:
        a = ImageChops.multiply(a, ImageChops.invert(drawn((320, 180), off).filter(ImageFilter.MaxFilter(5)).resize((W, H), LIN)))
    a = settle(strip(im, a, S, Y), S, X, Y)
    foot = min(1116, Y + 1080 * S - 6)
    a = ImageChops.multiply(a, across((lambda x: 1 - ss(1000, 1130, X + S * 2 * x)) if side == 'R' else (lambda x: ss(790, 920, X + S * 2 * x))))
    a = ImageChops.multiply(a, down(lambda y: 1 - ss(foot - 196, foot, Y + S * 2 * y)))
    a = crisp(a)
    soft = a.resize((160, 90), BOX).filter(ImageFilter.GaussianBlur(2.6))
    y0, y1 = max(0, int((300 - Y) / S / 2) + 1), min(H, int((840 - Y) / S / 2) + 1)
    c = [x for x, v in enumerate(a.crop((0, y0, W, y1)).resize((W, 1), BOX).tobytes()) if v > 7]
    far = (X + S * 2 * c[-1] if side == 'R' else 1920 - (X + S * 2 * c[0])) if c else 0
    cur = side if (X + 1920 * S < 1822 if side == 'R' else X > 98) else '-'
    white = lambda q: Image.merge('LA', (Image.new('L', q.size, 255), q))
    return '%s%d1%s%x%s' % (side, 0 if far <= 1075 else 1, col, k, cur), white(a), white(soft), ''


def card(film, outline, full=False):
    """What of somebody rises above the edge of a film's card (30 of its 180 lines), exactly as it lies in the card's own picture; None when nobody does.
    full: the whole of them, for the larger tiles on the wall of places."""
    w, h, top = (480, 270, 270) if full else (400, 225, 60)
    film.draft('RGB', (w, h))

    def small(im):
        return im.crop((0, 0, im.width, int(round(im.height * top / float(h))))).resize((w, top), Image.LANCZOS)
    a = small(outline.convert('LA').getchannel('A'))
    if not full:
        if a.crop((0, 0, w, 34)).point(lambda v: 255 if v > 150 else 0).histogram()[255] < 40:
            return None
        gone = Image.new('L', (1, top), 255)            # below the edge both are the same picture, so it can end softly
        for y in range(top - 8, top):
            gone.putpixel((0, y), 255 * (top - y) // 9)
        a = Image.composite(a, Image.new('L', a.size, 0), gone.resize(a.size))
    im = small(film.convert('RGB'))
    im.putalpha(a)
    return im
