"""A script of the build's Wizard, from the copy Kodi uses now: RunScript(special://skin/scripts/povil_wizard.py,login_warm.py).
In the Kodi 22 app the Wizard is inside the app until its first update, and in the viewer's folder after it."""
import os
import runpy
import sys

import povil_place

if __name__ == '__main__' and sys.argv[1:] and sys.argv[1] in ('login_warm.py', 'profile_bootstrap.py'):
    wizard = povil_place.addon('plugin.program.kodipovilwizard')
    path = os.path.join(wizard, sys.argv[1])
    if os.path.isfile(path):
        sys.argv = [path] + sys.argv[2:]
        sys.path[0:0] = [wizard]
        runpy.run_path(path, run_name='__main__')
