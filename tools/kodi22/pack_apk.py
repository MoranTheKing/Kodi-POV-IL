#!/usr/bin/env python3
"""Kodi's official Android package made into ours, with the whole build inside. No apktool: the package is edited as it is.

  pack_apk.py <official.apk> <inside folder> <out.apk> --package org.xbmc.povb --name "Kodi POV IL" --version 22.0-povil.1 --code 2200001
              [--icons <folder of ic_launcher-*.png>] [--branding <folder made by platform_branding.py generate>]

<inside folder> is what tools/kodi22/build_inside.py makes: its addons/, system/ and userdata/ are laid over Kodi's own
assets/. The result still has to go through zipalign and apksigner.

Why no apktool: Kodi 22 is built for a newer Android than the apktool of the 21 installers knows, and its resource names are
shortened (res/o-.png), so the icons are found through the resource table and not through a folder name. Three things are
edited in place: the package id (the same length, as in the 21 installers), the texts in the resource table (the label, and
what is asked before Kodi itself starts), and the version in the manifest. One right is added there: the app may hand Android
a newer one of itself (REQUEST_INSTALL_PACKAGES; Kodi 22 has the file provider for it, and Android still asks the viewer).
"""
import argparse
import hashlib
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import light  # noqa: E402  (what of Kodi's own files nobody needs)

OLD = 'org.xbmc.kodi'
VERSION_CODE = 0x0101021b
VERSION_NAME = 0x0101021c
RIGHTS = ('android.permission.REQUEST_INSTALL_PACKAGES',)
STORED = {'.png', '.jpg', '.jpeg', '.webp', '.xbt', '.zip', '.ogg', '.mp3', '.wav', '.gif', '.gz'}
# What Android shows before Kodi itself is there: in the first start, and in the 21 installers in English
TEXTS = {
    '%1$s requires access to your device media and files to function. Please allow this via the following dialogue box or %1$s will exit.':
        'הבילד צריך אישור לגשת לקבצים במכשיר, ובלי זה הוא לא יעבוד.\n\nלוחצים ״המשך״ ומאשרים. אם נפתח מסך הגדרות: מפעילים שם את המתג, וחוזרים לכאן עם כפתור החזרה.',
    '%1$s asks for permission to record audio. This is only used for voice search. Please allow or deny this in the following dialogue box.':
        'רוצים לחפש סרטים בקול? מאשרים את המיקרופון בחלון הבא.\n\nלא צריכים? אפשר לסרב, והכול יעבוד כרגיל.',
    '%1$s requires access to your network to function. Please allow this via the following dialogue box or %1$s will exit.':
        'הבילד צריך אישור להתחבר לרשת, ובלי זה הוא לא יעבוד.\n\nלוחצים ״המשך״ ומאשרים בחלון הבא.',
    'Asking for permissions…': 'מחכים לאישור שלכם…',
    'Cannot find package.': 'משהו חסר בהתקנה. כדאי להתקין שוב.',
    'Cannot read package.': 'משהו חסר בהתקנה. כדאי להתקין שוב.',
    'Cannot write to the application data directory.': 'אין איפה לשמור במכשיר. כדאי לבדוק שיש בו מקום פנוי.',
    'Clearing cache…': 'מנקים קבצים ישנים…',
    'Continue': 'המשך',
    'Error': 'שגיאה',
    'Exit': 'יציאה',
    'External storage OK…': 'הכול מוכן…',
    'Info': 'רגע לפני שמתחילים',
    'Permission denied!! Exiting…': 'בלי האישור הזה אי אפשר להמשיך. יוצאים…',
    'Preparing for first run. Please wait…': 'מכינים את הבילד בפעם הראשונה. זה לוקח רגע…',
    'Starting %1$s…': 'כבר מתחילים…',
    'Waiting for external storage…': 'מחכים לזיכרון של המכשיר…',
}
DENSITY = {120: 'ldpi', 160: 'mdpi', 240: 'hdpi', 320: 'xhdpi', 480: 'xxhdpi', 640: 'xxxhdpi'}


# ---------------------------------------------------------------- Android's binary XML and resource table
class Pool:
    """A string pool: every string stays byte for byte as it was, but for the ones that are replaced."""

    def __init__(self, data, at):
        kind, self.head, self.size = struct.unpack_from('<HHI', data, at)
        if kind != 1:
            raise ValueError('no string pool at %d' % at)
        self.count, self.styles, self.flags, start, style_start = struct.unpack_from('<5I', data, at + 8)
        self.utf8 = bool(self.flags & 0x100)
        offsets = struct.unpack_from('<%dI' % self.count, data, at + self.head)
        self.style_offsets = data[at + self.head + 4 * self.count: at + self.head + 4 * (self.count + self.styles)]
        self.style_data = data[at + style_start: at + self.size] if self.styles else b''
        self.raw, self.text = [], []
        for o in offsets:
            p = b = at + start + o
            if self.utf8:
                _, p = self._len8(data, p)
                n, p = self._len8(data, p)
                self.text.append(data[p:p + n].decode('utf8', 'surrogatepass'))
                p += n + 1
            else:
                n = struct.unpack_from('<H', data, p)[0]
                p += 2
                if n & 0x8000:
                    n = (n & 0x7fff) << 16 | struct.unpack_from('<H', data, p)[0]
                    p += 2
                self.text.append(data[p:p + 2 * n].decode('utf-16-le', 'surrogatepass'))
                p += 2 * n + 2
            self.raw.append(data[b:p])

    @staticmethod
    def _len8(data, p):
        n = data[p]
        return ((n & 0x7f) << 8 | data[p + 1], p + 2) if n & 0x80 else (n, p + 1)

    def put(self, index, text):
        self.text[index] = text
        if self.utf8:
            b = text.encode('utf8')
            units = len(text.encode('utf-16-le')) // 2
            if max(len(b), units) > 0x7fff:
                raise ValueError('too long for this editor: ' + text)
            self.raw[index] = b''.join(bytes((n >> 8 | 0x80, n & 0xff)) if n > 0x7f else bytes((n,)) for n in (units, len(b))) + b + b'\0'
        else:
            self.raw[index] = struct.pack('<H', len(text)) + text.encode('utf-16-le') + b'\0\0'

    def add(self, text):
        self.text.append('')
        self.raw.append(b'')
        self.count += 1
        self.put(self.count - 1, text)
        return self.count - 1

    def bytes(self):
        seen, offsets, body = {}, [], bytearray()
        for r in self.raw:
            if r not in seen:
                seen[r] = len(body)
                body += r
            offsets.append(seen[r])
        body += b'\0' * (-len(body) % 4)
        start = self.head + 4 * (self.count + self.styles)
        style_start = start + len(body) if self.styles else 0
        size = start + len(body) + len(self.style_data)
        return (struct.pack('<HHI5I', 1, self.head, size, self.count, self.styles, self.flags & ~1, start, style_start)
                + struct.pack('<%dI' % self.count, *offsets) + self.style_offsets + bytes(body) + self.style_data)


def edit_manifest(data, code, name):
    """versionCode and versionName of a binary AndroidManifest.xml."""
    head = struct.unpack_from('<H', data, 2)[0]
    pool = Pool(data, head)
    rest = bytearray(data[head + pool.size:])
    p, ids, done = 0, (), set()
    while p < len(rest):
        kind, h, size = struct.unpack_from('<HHI', rest, p)
        if kind == 0x0180:
            ids = struct.unpack_from('<%dI' % ((size - h) // 4), rest, p + h)
        elif kind == 0x0102:                                    # the first element is <manifest>
            first, step, count = struct.unpack_from('<HHH', rest, p + h + 8)
            for i in range(count):
                a = p + h + first + i * step
                key = struct.unpack_from('<I', rest, a + 4)[0]
                if key < len(ids) and ids[key] == VERSION_CODE:
                    struct.pack_into('<I', rest, a + 16, code)
                    done.add('code')
                elif key < len(ids) and ids[key] == VERSION_NAME:
                    value = struct.unpack_from('<I', rest, a + 8)[0]
                    pool.put(value, name)
                    done.add('name')
            break
        p += size
    if done != {'code', 'name'}:
        raise ValueError('the manifest has no version to replace: %s' % done)
    for right in RIGHTS:
        rest = permit(pool, rest, right)
    new = pool.bytes()
    return struct.pack('<HHI', 3, head, head + len(new) + len(rest)) + data[8:head] + new + bytes(rest)


def permit(pool, rest, right, like='android.permission.INTERNET'):
    """One more <uses-permission>: a copy of one that is there (its beginning and its end), with another name."""
    if right in pool.text:
        return rest
    there, p = pool.text.index(like), 0
    while p < len(rest):
        kind, h, size = struct.unpack_from('<HHI', rest, p)
        if kind == 0x0102:
            first, step, count = struct.unpack_from('<HHH', rest, p + h + 8)
            a = h + first                                       # its only attribute: the name, as text and as value
            if count == 1 and {struct.unpack_from('<I', rest, p + a + n)[0] for n in (8, 16)} == {there}:
                closing, _, more = struct.unpack_from('<HHI', rest, p + size)
                if closing != 0x0103:
                    raise ValueError('something stands inside of ' + like)
                piece, new = bytearray(rest[p:p + size + more]), pool.add(right)
                for n in (8, 16):
                    struct.pack_into('<I', piece, a + n, new)
                return rest[:p + len(piece)] + piece + rest[p + len(piece):]
        p += size
    raise ValueError('the manifest does not ask for ' + like)


class Table:
    """What is needed of resources.arsc: its strings, and which file a drawable is at every density."""

    def __init__(self, data):
        self.data = data
        self.head = struct.unpack_from('<H', data, 2)[0]
        self.pool = Pool(data, self.head)

    def rename(self, old, new):
        n = 0
        for i, t in enumerate(self.pool.text):
            if t == old:
                self.pool.put(i, new)
                n += 1
        return n

    def files(self, kind_name, key_name):
        """{density: file in the package} of @kind_name/key_name."""
        d, p, out = self.data, self.head + self.pool.size, {}
        while p < len(d):
            kind, h, size = struct.unpack_from('<HHI', d, p)
            if kind == 0x0200:
                types, _, keys, _ = struct.unpack_from('<4I', d, p + 12 + 256)
                kinds, names = Pool(d, p + types).text, Pool(d, p + keys).text
                q = p + h
                while q < p + size:
                    k, th, ts = struct.unpack_from('<HHI', d, q)
                    if k == 0x0201 and kinds[d[q + 8] - 1] == kind_name:
                        self._type(q, th, names, key_name, out)
                    q += ts
            p += size
        return out

    def _type(self, q, th, names, key_name, out):
        d = self.data
        flags = d[q + 9]
        count, start = struct.unpack_from('<II', d, q + 12)
        density = struct.unpack_from('<H', d, q + 20 + 14)[0]
        for i in range(count):
            if flags & 1:                                       # sparse: (index, offset / 4)
                o = struct.unpack_from('<H', d, q + th + 4 * i + 2)[0] * 4
            elif flags & 2:                                     # 16-bit offsets
                o = struct.unpack_from('<H', d, q + th + 2 * i)[0]
                if o == 0xffff:
                    continue
                o *= 4
            else:
                o = struct.unpack_from('<I', d, q + th + 4 * i)[0]
                if o == 0xffffffff:
                    continue
            e = q + start + o
            size, eflags, key = struct.unpack_from('<HHI', d, e)
            if eflags & 8:                                      # a compact entry: the key where the size is, the value where the key is
                key, value, vtype = size, key, eflags >> 8
            elif eflags & 1:
                continue
            else:
                vtype, value = d[e + size + 3], struct.unpack_from('<I', d, e + size + 4)[0]
            if names[key] == key_name and vtype == 3:
                out[density] = self.pool.text[value]

    def bytes(self):
        new = self.pool.bytes()
        rest = self.data[self.head + self.pool.size:]
        return (struct.pack('<HHI', 2, self.head, self.head + len(new) + len(rest)) + self.data[8:self.head] + new + rest)


# ---------------------------------------------------------------- the package id
def forms(package):
    return [package.replace('.', c) for c in './-_']


def rename_package(name, data, new):
    """The same-length id in every form Kodi uses it, in both encodings of a binary manifest."""
    was = data
    for a, b in zip(forms(OLD), forms(new)):
        data = data.replace(a.encode(), b.encode()).replace(a.encode('utf-16-le'), b.encode('utf-16-le'))
    if data != was and re.fullmatch(r'classes\d*\.dex', name):
        data = bytearray(data)
        data[12:32] = hashlib.sha1(data[32:]).digest()
        data[8:12] = struct.pack('<I', zlib.adler32(bytes(data[12:])) & 0xffffffff)
        data = bytes(data)
    return data


def dex_strings_sorted(data):
    """Android refuses a dex whose strings are out of order, which a renamed package could cause."""
    count, at = struct.unpack_from('<II', data, 0x38)
    last = b''
    for i in range(count):
        p = struct.unpack_from('<I', data, at + 4 * i)[0]
        while data[p] & 0x80:
            p += 1
        s = data[p + 1:data.index(b'\0', p + 1)]
        if s < last and s.isascii() and last.isascii():
            return False
        last = s
    return True


# ---------------------------------------------------------------- the whole package
def pack(official, inside, out, package, name, version, code, icons=None, branding=None):
    if len(package) != len(OLD):
        raise SystemExit('the package id must be as long as ' + OLD)
    inside = Path(inside)
    ours = {'assets/' + p.relative_to(inside).as_posix(): p
            for top in ('addons', 'system', 'userdata', 'python3.14') for p in sorted((inside / top).rglob('*')) if p.is_file()}
    alone = {n[:-1] for n in ours if n.endswith('.pyc') and '/__pycache__/' not in n}      # compiled, instead of Kodi's script
    if branding:
        branding = Path(branding)
        for asset, f in {'banner.png': 'android-tv-banner.png', 'applaunch_screen.png': 'applaunch_screen.png', 'splash.jpg': 'source-splash.jpg'}.items():
            ours['assets/media/' + asset] = branding / f
        for f in (branding / 'media').glob('*.png'):
            ours['assets/media/' + f.name] = f
    counts = {'kept': 0, 'replaced': 0, 'added': 0, 'left out': 0}
    with zipfile.ZipFile(official) as z, zipfile.ZipFile(out, 'w', allowZip64=False) as o:
        table = Table(z.read('resources.arsc'))
        if not table.rename('Kodi', name):
            raise SystemExit('the label "Kodi" is not in the resource table')
        gone = [t for t, ours_ in TEXTS.items() if not table.rename(t, ours_)]
        if gone:
            raise SystemExit('Kodi says these in other words now (TEXTS): %s' % gone)
        res, moved = {}, {}
        if icons:
            for density, path in table.files('mipmap', 'ic_launcher').items():
                f = Path(icons) / ('ic_launcher-%s.png' % DENSITY.get(density, ''))
                if path.endswith('.png') and f.is_file():
                    res[path] = f
        if branding:
            for path in table.files('mipmap', 'banner').values():
                res[path] = branding / 'android-tv-banner.png'
            for path in table.files('drawable', 'applaunch_screen').values():       # behind those texts
                res[path] = branding / 'applaunch_screen.png'
            # Android 8 and newer draws the icon out of layers, which are Kodi's own drawings: a layer may as well be a picture
            for key, f in {'ic_launcher_background': 'background', 'ic_launcher_foreground': 'foreground', 'ic_monochrome_foreground': 'monochrome'}.items():
                for path in table.files('drawable', key).values():
                    moved[path] = Path(path).with_suffix('.png').as_posix()
                    table.rename(path, moved[path])
                    ours[moved[path]] = branding / 'adaptive' / (f + '.png')
            if len(moved) != 3 or set(moved.values()) & set(z.namelist()):
                raise SystemExit('the layers of the round icon are not where they were: %s' % moved)
        if (icons and len(res) < 4) or (branding and not any(f.name == 'android-tv-banner.png' for f in res.values())):
            raise SystemExit('the launcher icons were not found in the resource table: %s' % res)
        special = {'resources.arsc': table.bytes(), 'AndroidManifest.xml': edit_manifest(z.read('AndroidManifest.xml'), code, version)}
        for i in z.infolist():
            n = i.filename
            if n.endswith('/') or n in moved or re.fullmatch(r'META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))', n):
                continue
            if n not in ours and (n in alone or n.startswith('assets/') and light.needless(n[7:], 'android')):
                counts['left out'] += 1
                continue
            if n in ours:
                data = ours.pop(n).read_bytes()
                counts['replaced'] += 1
            elif n in res:
                data = res[n].read_bytes()
                counts['replaced'] += 1
            else:
                data = special.get(n) or z.read(n)
                if re.fullmatch(r'assets/addons/[^/]+/addon\.xml', n):
                    data = light.about(data)
                counts['kept'] += 1
            write(o, n, rename_package(n, data, package), i.compress_type)
        for n, p in ours.items():
            write(o, n, rename_package(n, p.read_bytes(), package), zipfile.ZIP_STORED if p.suffix.lower() in STORED else zipfile.ZIP_DEFLATED)
            counts['added'] += 1
    check(out, package)
    return counts


def write(o, name, data, how):
    i = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    i.compress_type = how
    i.external_attr = 0o644 << 16
    o.writestr(i, data, compresslevel=9 if how else None)


def check(apk, package):
    old = [f.encode() for f in forms(OLD)] + [f.encode('utf-16-le') for f in forms(OLD)]
    main = package.replace('.', '/').encode() + b'/Main'
    found = False
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise SystemExit('a file is in the package twice')
        light.complete([n[7:] for n in names if n.startswith('assets/')], 'android')
        for n in names:
            data = z.read(n)
            for f in old:
                if f in data:
                    raise SystemExit('%s still names %s' % (n, OLD))
            if re.fullmatch(r'classes\d*\.dex', n):
                found = found or main in data
                if not dex_strings_sorted(data):
                    raise SystemExit('the renamed strings of %s are out of order' % n)
    if not found:
        raise SystemExit('Main is in no dex')


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('official')
    a.add_argument('inside')
    a.add_argument('out')
    a.add_argument('--package', required=True)
    a.add_argument('--name', required=True)
    a.add_argument('--version', required=True)
    a.add_argument('--code', type=int, required=True)
    a.add_argument('--icons')
    a.add_argument('--branding')
    a = a.parse_args()
    counts = pack(a.official, a.inside, a.out, a.package, a.name, a.version, a.code, a.icons, a.branding)
    print('%s: %.1f MB, %s' % (a.out, Path(a.out).stat().st_size / 1e6, counts))


if __name__ == '__main__':
    sys.exit(main())
