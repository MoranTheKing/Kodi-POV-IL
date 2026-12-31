#!/usr/bin/env python3
"""app_list.py <folder with the three files> <number>: the list that tells every device which app is the newest (app.json, to standard output).

The app itself reads it (app_update.py in the Wizard) from the release whose addresses never change. It is made of the files that were built, so that a
device can check what it has brought, and it is put there last (build-kodi22.yml): until then the old list stands beside new files, their sums do not
fit, and a device that brings one in that minute leaves it and asks again later."""
import hashlib
import json
import sys
from pathlib import Path

KINDS = ('32bit.apk', '64bit.apk', 'Setup.exe')


def listed(folder, number, about=None):
    about = about or json.loads(Path(__file__).with_name('app.json').read_text(encoding='utf-8'))
    since, line = about['since'], about['line'].strip()
    if not 1 <= since <= number:
        raise SystemExit('::error::app.json says "since %s", and this is number %s' % (since, number))
    if not line or len(line) > 160 or '[' in line:
        raise SystemExit('::error::The line of app.json has to be one short sentence')
    files = {}
    for kind in KINDS:
        found = [path for path in Path(folder).iterdir() if path.name.endswith('-' + kind)]
        if len(found) != 1:
            raise SystemExit('::error::%d files for %s' % (len(found), kind))
        whole = hashlib.sha256()
        with open(found[0], 'rb') as source:
            for piece in iter(lambda: source.read(1024 * 1024), b''):
                whole.update(piece)
        files[kind] = {'size': found[0].stat().st_size, 'sha256': whole.hexdigest()}
    return {'number': number, 'since': since, 'kodi': about['kodi'], 'line': line, 'files': files}


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(listed(sys.argv[1], int(sys.argv[2])), ensure_ascii=False, indent=1))
