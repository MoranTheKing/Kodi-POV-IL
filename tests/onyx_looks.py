"""The two looks before the stage ship packed (skin.povil.onyx/looks/onyx3.zip and classic.zip): most viewers never open them,
and the installer on every device takes 30 MB of a skin and not more. opened('classic') is the folder of that look, for the
tests that read its files."""
import atexit
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
LOOKS = ('onyx3', 'classic')
_folders = {}


def opened(name):
    if name not in _folders:
        folder = Path(tempfile.mkdtemp(prefix='onyx_look_'))
        atexit.register(shutil.rmtree, str(folder), True)
        with zipfile.ZipFile(SKIN / 'looks' / (name + '.zip')) as pack:
            pack.extractall(folder)
        _folders[name] = folder
    return _folders[name]


def holds(condition, true):
    """The condition as Kodi reads it: + binds before |, ! before both; every bare part is looked up in what is true."""
    text = re.sub(r'!?[A-Za-z][\w.]*(?:\((?:[^()]|\([^()]*\))*\))?(?:\.\w+(?:\([^()]*\))?)*', lambda m: ('(not %s)' if m[0].startswith('!') else '%s') % (m[0].lstrip('!') in true), condition)
    text = text.replace('![', ' not [').replace('[', '(').replace(']', ')').replace('+', ' and ').replace('|', ' or ')
    if not re.fullmatch(r'(?:[\s()]|True|False|and|or|not)+', text):
        raise ValueError(condition)
    return eval(text)
