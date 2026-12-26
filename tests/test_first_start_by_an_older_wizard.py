"""The installers on the site carry Wizard 0.5.0, whose checked installer refuses a skin of more than 25 MB (30 MB unpacked, 2,000 files) and stays in memory
for the whole first start. Its second try has to read the installer of the Wizard that has just taken its place on the disk."""
import subprocess
import sys
import unittest
from pathlib import Path

WIZARD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard'
START = '''
import sys, types
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import resources.libs
NAME = 'resources.libs.staged_addon_install'
'''


class FirstStart(unittest.TestCase):
    def run_it(self, code):
        done = subprocess.run([sys.executable, '-c', START + code, str(WIZARD)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def test_the_older_installer_is_let_go(self):
        self.run_it('''
old = types.ModuleType(NAME); sys.modules[NAME] = old; resources.libs.staged_addon_install = old
from resources.libs import staged_addon_install
assert staged_addon_install is old
from resources.libs import fentastic_widgets
from resources.libs import staged_addon_install as now
assert now is not old and now is sys.modules[NAME]
assert now.MAX_PACKAGE >= 40 * 1024 * 1024 and now.MAX_UNPACKED >= 60 * 1024 * 1024 and now.MAX_FILES >= 4000
''')

    def test_the_present_installer_stays(self):
        self.run_it('''
from resources.libs import staged_addon_install as now
from resources.libs import fentastic_widgets
from resources.libs import staged_addon_install as later
assert now is later is sys.modules[NAME]
''')

    def test_nothing_was_loaded_yet(self):
        self.run_it('''
from resources.libs import fentastic_widgets
assert NAME not in sys.modules
''')


if __name__ == '__main__':
    unittest.main()
