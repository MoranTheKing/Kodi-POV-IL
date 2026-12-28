"""The Wizard's kodi_command.py for a test that brings its own Kodi: what is to be finished goes to that Kodi at once."""
import sys
import types


def of(xbmc=None):
    """`xbmc`: the test's stand-in; without it the one in sys.modules by then."""
    def finish(command, seconds=60):
        (xbmc or sys.modules['xbmc']).executebuiltin(command)
        return True
    return types.SimpleNamespace(finish=finish, may_switch=lambda monitor=None: True)


def modules(xbmc=None):
    """For sys.modules, where nothing else of the Wizard is asked for."""
    return {'resources': types.ModuleType('resources'), 'resources.libs': types.SimpleNamespace(kodi_command=of(xbmc))}
