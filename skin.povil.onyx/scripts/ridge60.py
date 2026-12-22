"""Draws the film's landscape as two small PNG masks. Standard library only, so it runs on every box."""
import math, os, struct, zlib

W, H, BASE = 870, 62, 60


def _write(path, rows):
    raw = b''.join(b'\0' + bytes(b for v in r for b in (255, v)) for r in rows)
    def part(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    data = b'\x89PNG\r\n\x1a\n' + part(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 4, 0, 0, 0)) + part(b'IDAT', zlib.compress(raw, 4)) + part(b'IEND', b'')
    tmp = path + '.tmp'
    with open(tmp, 'wb') as out:
        out.write(data)
    os.replace(tmp, path)


def _soft(values, sigma):
    r = int(sigma * 3) + 1
    k = [math.exp(-i * i / (2 * sigma * sigma)) for i in range(-r, r + 1)]
    total = sum(k)
    n = len(values)
    v = [sum(values[min(n - 1, max(0, i + j - r))] * k[j] for j in range(2 * r + 1)) / total for i in range(n)]
    top = max(v) or 1.0
    return [x / top for x in v]


def draw(values, lit, dark, marks=(), rest=None):
    """values 0..1 along the film; marks: positions 0..1 of the story's end and a scene after the credits."""
    layers = ((_soft(values, 4.5), 1.0, .24, .55), (_soft(values, 1.9), .86, .36, .80), (_soft(values, .75), .70, .72, 1.0))
    n = len(values)
    bright = [bytearray(W) for _ in range(H)]
    dim = [bytearray(W) for _ in range(H)]
    for x in range(W):
        if rest and x % 40 == 0 and rest():
            return False
        p = x / (W - 1) * (n - 1)
        i = min(n - 2, int(p))
        f = p - i
        f = f * f * (3 - 2 * f)
        col = [0.0] * H
        for curve, height, body, edge in layers:
            top = BASE - 1 - (curve[i] + (curve[i + 1] - curve[i]) * f) * (BASE - 4) * height
            a = max(0, int(top))
            span = BASE - top + .01
            for y in range(a, BASE):
                v = body * (1 - (y - top) / span * .82)
                if y == a:
                    v = edge * (1 - (top - a))
                elif y == a + 1:
                    v = max(v, edge * (top - a))
                col[y] += (1 - col[y]) * v
        for y in range(BASE):
            bright[y][x] = int(min(1, col[y]) * 255)
            dim[y][x] = int(min(1, col[y]) * 96)
    for m in marks:
        x = min(W - 2, max(1, int(m * (W - 1))))
        for y in range(6, BASE):
            bright[y][x] = 255
            dim[y][x] = max(dim[y][x], 190)
    _write(lit, bright)
    _write(dark, dim)
    return True
