"""Run by the Python that Kodi 22 itself has inside (3.14): every script compiled in advance, so that a slow box does not do it
in the viewer's first minutes.

  python3.14 compile_all.py <folder>             a compiled copy beside each script. It is tied to the script's own words and not
                                                 to its date (Android gives the files other dates): a script that is changed
                                                 later, by the build's hooks or by an update, is compiled anew
  python3.14 compile_all.py --alone <folder> …   only the compiled form stays: for Python's own library and for other libraries
                                                 that nobody changes at the viewer's. Half the files, and nothing to compare

(Kodi runs Python with one -O, hence .opt-1.pyc.) What an add-on's addon.xml names is left as it is: Kodi runs those files
themselves and Python never keeps a copy of what is run."""
import os
import py_compile
import re
import sys
import warnings

warnings.simplefilter('ignore')
if sys.version_info[:2] != (3, 14):
    raise SystemExit('Kodi 22 has Python 3.14, this is %d.%d' % sys.version_info[:2])
Mode = py_compile.PycInvalidationMode
alone = sys.argv[1] == '--alone'
made = left = size = 0


def run_by_kodi(folder):
    """The scripts that the addon.xml of this folder names."""
    try:
        with open(os.path.join(folder, 'addon.xml'), encoding='utf-8') as f:
            return {os.path.normpath(os.path.join(folder, n)) for n in re.findall(r'''library\s*=\s*["']([^"']+\.py)["']''', f.read())}
    except OSError:
        return set()


for top in sys.argv[2 if alone else 1:]:
    skip = set()
    for folder, _, files in os.walk(top):
        skip |= run_by_kodi(folder)
        for name in sorted(files):
            path = os.path.join(folder, name)
            if not name.endswith('.py') or os.path.normpath(path) in skip:
                continue
            shown = 'special://xbmc/%s' % os.path.relpath(path, os.path.dirname(os.path.abspath(top))).replace(os.sep, '/')
            try:
                done = py_compile.compile(path, cfile=path + 'c' if alone else None, dfile=shown, doraise=True, optimize=1,
                                          invalidation_mode=Mode.UNCHECKED_HASH if alone else Mode.CHECKED_HASH)
            except (py_compile.PyCompileError, ValueError, SyntaxError):
                left += 1                               # (somebody's Python 2 file: Kodi would not run it either)
                continue
            size += os.path.getsize(done)
            made += 1
            if alone:
                os.remove(path)
print('compiled %d scripts%s, %.1f MB; %d could not be' % (made, ' and kept nothing else of them' if alone else '', size / 1e6, left))
