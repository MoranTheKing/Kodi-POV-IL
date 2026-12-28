"""The looks before the newest one ship packed (skin.povil.onyx/looks/<name>.zip): most viewers never open them, and the installer
on a device takes only so much of a skin. Each pack holds what differs from the look after it.
opened('classic') is the folder of that pack, for a test that reads one of its files; whole('onyx4') is the skin as a viewer
who chose that look has it, for a test that follows a drawing through several files."""
import atexit
import re
import shutil
import sys
import tempfile
import types
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
LOOKS = ('onyx4', 'onyx3', 'classic')          # from the newest of them to the oldest
_folders = {}


def _folder(key, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(shutil.rmtree, str(folder), True)
    _folders[key] = folder
    return folder


def opened(name):
    if name not in _folders:
        with zipfile.ZipFile(SKIN / 'looks' / (name + '.zip')) as pack:
            pack.extractall(_folder(name, 'onyx_look_'))
    return _folders[name]


def whole(name):
    key = 'whole ' + name
    if key not in _folders:
        folder = _folder(key, 'onyx_whole_') / SKIN.name
        # (the pictures of the newest look stay out: an older one which needs them would not be whole)
        shutil.copytree(SKIN, folder, ignore=lambda at, names: [n for n in names if n == '__pycache__' or (n == 'five' and Path(at).name == 'povil')])
        for look in LOOKS[:LOOKS.index(name) + 1]:
            with zipfile.ZipFile(SKIN / 'looks' / (look + '.zip')) as pack:
                pack.extractall(folder)
        _folders[key] = folder
    return _folders[key]


def _twin(path):
    """The same tests once more, with the look before the newest one as their skin: the name of that module."""
    name = path.stem + '__onyx4'
    if name not in sys.modules:
        text = path.read_text(encoding='utf-8')
        text = re.sub(r"/ '%s(?=[/'])" % re.escape(SKIN.name), lambda m: "/ '" + whole('onyx4').as_posix(), text)
        text = re.sub(r'^from (test_\w+) import', lambda m: 'from %s import' % _twin(path.with_name(m[1] + '.py')), text, flags=re.M)
        module = types.ModuleType(name)
        module.__file__ = str(path)
        sys.modules[name] = module
        exec(compile(text, str(path), 'exec'), module.__dict__)
    return name


def of_the_look_before(space, *names):
    """The last line of a test file. These tests ("Class.test") say how the home of Onyx 4 is drawn. It still ships, one choice away,
    so they are asked of that look and no longer of the newest one; all the others in the file are asked here as always."""
    if space['__name__'].endswith('__onyx4'):
        return
    twin = _twin(Path(space['__file__']))
    chosen = {}
    for name in names:
        kind, test = name.split('.')
        if not callable(getattr(space[kind], test, None)):
            raise AssertionError('no such test: ' + name)
        chosen.setdefault(kind, set()).add(test)
    for kind, tests in chosen.items():
        there = getattr(sys.modules[twin], kind)
        others = {test: None for test in dir(there) if test.startswith('test') and test not in tests}
        space[kind + 'OfOnyx4'] = type(kind + 'OfOnyx4', (there,), dict(others, __module__=twin))
        for test in tests:
            setattr(space[kind], test, None)


def moves(animation):
    """The movements of one <animation>, written on it or as <effect> lines in it: a dict for each, 'kind' (fade, slide, zoom, ...) and the rest as it stands there.
    The skin's files do not say what Kodi assumes anyway (build of 28 Dec 2026): no time and no delay are 0."""
    return [dict({'time': '0', 'delay': '0'}, **e.attrib, kind=e.get('effect') or e.get('type')) for e in animation.findall('effect') or [animation]]


def when(animation):
    """Conditional, Visible, Hidden, Focus, ..."""
    return (animation.get('type') if animation.find('effect') is not None else (animation.text or '').strip()) or ''


def number(control, name):
    """A place or a size of a control: nothing is said where it is 0."""
    return int(control.findtext(name) or 0)


def variables(*files):
    """The skin's variables, {name: [(condition, text)]}."""
    roots = [ET.parse(SKIN / 'xml' / name).getroot() for name in files or ('Includes_POVIL_Home.xml',)]
    return {v.get('name'): [(line.get('condition') or '', line.text or '') for line in v] for root in roots for v in root.iter('variable')}


def _part(base, text):
    found = re.fullmatch(r'\$VAR\[(%s_(?:\d+|z))\]' % re.escape(base), text or '')
    return found[1] if found else None


def written_out(variables, name):
    """The lines of a skin variable [(condition, text)]. A long one is kept in several ($VAR[name_1], $VAR[name_2] ... and what they all end with, $VAR[name_z]:
    Kodi looks through all the lines of a variable each time it draws it). Here they stand one after another again."""
    lines, last = [], []

    def add(one):
        for condition, text in variables[one]:
            part = _part(name, text)
            if part and part.endswith('_z'):
                last.append(part)
            elif part:
                add(part)
            else:
                lines.append((condition, text))
    add(name)
    while last:
        add(last.pop())
    return list(dict.fromkeys(lines))


def answer(variables, name, true, base=None):
    """What such a variable says when this is true: the first line that holds, and in the part it leads to the first again."""
    base = base or name
    for condition, text in variables[name]:
        if not condition or holds(condition, true):
            part = _part(base, text)
            return answer(variables, part, true, base) if part else text
    return ''


def picture(name):
    """A picture's own name. Many begin with a property that is always empty: so Kodi loads them when they are first seen and not together with the window."""
    return (name or '').replace('$INFO[Window(home).Property(inf.none)]', '')


def holds(condition, true):
    """The condition as Kodi reads it: + binds before |, ! before both; every bare part is looked up in what is true."""
    text = re.sub(r'!?[A-Za-z][\w.]*(?:\((?:[^()]|\([^()]*\))*\))?(?:\.\w+(?:\([^()]*\))?)*', lambda m: ('(not %s)' if m[0].startswith('!') else '%s') % (m[0].lstrip('!') in true), condition)
    text = text.replace('![', ' not [').replace('[', '(').replace(']', ')').replace('+', ' and ').replace('|', ' or ')
    if not re.fullmatch(r'(?:[\s()]|True|False|and|or|not)+', text):
        raise ValueError(condition)
    return eval(text)
