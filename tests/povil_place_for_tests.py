"""The Wizard's povil_place.py for a test that brings its own Kodi."""
import importlib.util
import types
from pathlib import Path

WHERE = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches/povil_place.py'


def place(translate=None):
    """A fresh copy; `translate` stands in for xbmcvfs.translatePath."""
    spec = importlib.util.spec_from_file_location('povil_place_in_a_test', WHERE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if translate:
        module._disk = lambda where, other=None: (other or translate)(where)
    return module


def modules():
    """For sys.modules, where a file of the Wizard is loaded alone."""
    return {'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
            'resources.libs.patches': types.SimpleNamespace(povil_place=place())}


def for_scope(scope):
    """For a function lifted out of its file: the folders its own stand-ins name."""
    if 'xbmcvfs' in scope:
        return place(lambda where: scope['xbmcvfs'].translatePath(where))
    if hasattr(scope.get('CONFIG'), 'ADDONS'):
        return place(lambda where: where.replace('special://home/addons', scope['CONFIG'].ADDONS))
    return place()
