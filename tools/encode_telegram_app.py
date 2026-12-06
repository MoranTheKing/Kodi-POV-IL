#!/usr/bin/env python3
"""Write MoranSubs' Telegram app into telegram_app.py, encoded.

    python -I tools/encode_telegram_app.py <private env file with API_ID= and API_HASH=>

The app is the owner's (my.telegram.org); its id and hash stay out of the readable code, the chat and the
reports. Prints nothing of them: only whether the file changed.
"""
from __future__ import annotations

import base64
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'service.subtitles.kodipovilai/resources/lib/subs_engine/sources/telegram_app.py'
KEY = b'MoranSubs-Telegram'
LINE = re.compile(r"(?m)^_APP = b'[A-Za-z0-9+/=]*'$")


def encode(api_id: int, api_hash: str) -> str:
    raw = ('%d:%s' % (api_id, api_hash)).encode('ascii')
    return base64.b64encode(bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(raw))).decode('ascii')


def main() -> int:
    values = {}
    for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name, _, value = line.partition('=')
            values[name.strip()] = value.strip()
    api_id, api_hash = int(values['API_ID']), values['API_HASH']
    if api_id <= 0 or not re.fullmatch(r'[0-9a-f]{32}', api_hash):
        raise SystemExit('the env file does not hold an app id and a 32-character hash')
    text = TARGET.read_text(encoding='utf-8')
    if len(LINE.findall(text)) != 1:
        raise SystemExit('telegram_app.py: no single _APP line')
    new = LINE.sub(lambda _m: "_APP = b'%s'" % encode(api_id, api_hash), text)
    if new != text:
        TARGET.write_bytes(new.encode('utf-8'))
    print('telegram_app.py', 'updated' if new != text else 'unchanged')
    return 0


if __name__ == '__main__':
    sys.exit(main())
