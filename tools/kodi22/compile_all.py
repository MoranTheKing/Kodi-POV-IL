"""Run by the Python that Kodi 22 itself has inside (3.14): compiled copies of every script in a folder, so that a slow box
does not make them in the viewer's first minute. A copy is tied to the script's own words and not to its date (Android gives
the files other dates): a script that is changed later, by the build's hooks or by an update, is compiled anew.

  python3.14 compile_all.py <addons folder>      (Kodi runs Python with one -O, hence .opt-1.pyc)"""
import os
import py_compile
import sys
import warnings

warnings.simplefilter('ignore')
if sys.version_info[:2] != (3, 14):
    raise SystemExit('Kodi 22 has Python 3.14, this is %d.%d' % sys.version_info[:2])
made = left = size = 0
for folder, _, files in os.walk(sys.argv[1]):
    for name in sorted(files):
        if not name.endswith('.py'):
            continue
        path = os.path.join(folder, name)
        shown = 'special://xbmc/addons/' + os.path.relpath(path, sys.argv[1]).replace(os.sep, '/')
        try:
            size += os.path.getsize(py_compile.compile(path, dfile=shown, doraise=True, optimize=1, quiet=2,
                                                       invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH))
            made += 1
        except (py_compile.PyCompileError, ValueError, SyntaxError):
            left += 1                                   # (somebody's Python 2 file: Kodi would not run it either)
print('compiled %d scripts, %.1f MB; %d could not be' % (made, size / 1e6, left))
