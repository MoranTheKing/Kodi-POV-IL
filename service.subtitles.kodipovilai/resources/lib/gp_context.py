# SPDX-License-Identifier: GPL-3.0-or-later
"""Local proofread inputs for a particular translated file. Never shared."""
from collections import Counter
import hashlib
import json
import os
import re
import tempfile

_SUFFIX = '.gpk1'
_MAX_BYTES = 512 * 1024


def skip(model, reference):
    """The measured skip is specific to 3.8 (including its 3.7 alias) with Arabic."""
    name = (model or '').strip().lower().split('/')[-1]
    return bool(reference == 'ar' and re.fullmatch(r'gemini-3\.[78]-flash(?:-\d+)?', name))


def safe_hints(hints, excluded):
    """Only the existing Arabic reference. Respect the translation's exclusions."""
    return {k: v for k, v in (hints or {}).items()
            if isinstance(k, int) and isinstance(v, str) and 0 < len(v) <= 2000
            and re.search('[ء-ي]', v) and not any(term in v for term in excluded)}


def aligned(source, output, hints):
    """Original SRT ids -> proofread row ids. Never infer by row position."""
    if not hints:
        return {}
    def key(block):
        fields = block.strip().split('\n', 2)
        if len(fields) == 3 and fields[0].strip().isdigit() and '-->' in fields[1]:
            return int(fields[0].strip()), fields[1].strip()
        return None, ''
    src = [key(b) for b in source]
    dst = [key(b) for b in output]
    counts = Counter(n for n, _ in src)
    times = Counter(t for _, t in src)
    targets = Counter(t for _, t in dst)
    by_time = {t: hints[n] for n, t in src if t and n in hints and counts[n] == 1
               and times[t] == targets[t] == 1}
    return {row: by_time[t] for row, (_, t) in enumerate(dst, 1) if t in by_time}


def _digest(text):
    return hashlib.sha256(text.replace('\r\n', '\n').encode('utf-8')).hexdigest()


def clear(path):
    if path:
        try:
            os.remove(path + _SUFFIX)
        except OSError:
            pass


def save(path, translation, source, skipped, hints):
    """Local only, bounded and tied to the saved file. No model/key in metadata."""
    if not path:
        return
    clear(path)
    if not (skipped or hints):
        return
    tmp = None
    try:
        record = {'file': _digest(translation), 'skip': bool(skipped)}
        if hints and not skipped:
            record.update(source=_digest(source), hints=hints)
        data = json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(data) > _MAX_BYTES:
            return
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path) or '.', delete=False) as f:
            tmp = f.name
            f.write(data)
        os.replace(tmp, path + _SUFFIX)
        tmp = None
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def load(path, source=None):
    """Return (skipped, hints). An unknown origin keeps the old plain K1 path."""
    if not path:
        return False, {}
    try:
        with open(path + _SUFFIX, 'rb') as f:
            data = f.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                return False, {}
            record = json.loads(data.decode('utf-8'))
        with open(path, 'r', encoding='utf-8') as f:
            if record['file'] != _digest(f.read()):
                return False, {}
        if record.get('skip') is True:
            return True, {}
        if source and isinstance(record.get('hints'), dict) and record.get('source') == _digest(source):
            return False, {int(n): t for n, t in record['hints'].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return False, {}
