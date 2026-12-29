# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
"""An AI translation comes in parts: what the viewer sees while one is late
(0.3.136).

A viewer's log, 28 Dec 2026 ("shows Hebrew properly and then goes back to
English"), an episode in 9 parts: eight came within a minute. The third was
turned away as busy, refused by our own check over three lines, turned away
again, and then slept 30, 60 and 120 seconds between tries while Gemini was
answering the others. Its lines stood in English all that time, and the viewer
had reached them. Picking the same subtitle again threw the eight finished
parts away and began from nothing.

Screen     each line in the best Hebrew there is for it at the moment.
LateLines  asks Google for the lines the viewer is about to reach and the AI
           has not translated yet. A stand-in, on the screen only: never in
           the saved file, the pool or the counts.
Answers    when the model last answered this job, so a part it turned away as
           busy is asked for again then and not at the end of a long wait:
           one part for one answer, and no part more than a few times.
Kept       the finished parts on disk, for the next pick of the same subtitle.
"""
import hashlib
import json
import os
import shutil
import threading
import time

from . import kodi_utils
from . import srt


def _hebrew(text):
    return any(u'\u05d0' <= c <= u'\u05ea' for c in text or '')


class Screen(object):
    """What the job shows while it runs. The job's thread and LateLines both
    change it; one view goes out at a time, and none after close()."""

    def __init__(self, source, done, show, had=None):
        """`source`: the subtitle's blocks. `done`: {part number: its blocks},
        the job's own table. `show(blocks)` hands a view to the player.
        `had`: {place in the subtitle: block}, Hebrew from before this job."""
        self._source = list(source)
        self._times = [srt._block_times(b) for b in self._source]
        self._words = [any(c.isalpha() for c in srt.block_text_only(b))
                       for b in self._source]
        self._done, self._show = done, show
        self._had = dict(had or {})
        self._google = {}                # {place: block}, the stand-ins
        self._asked = set()              # places Google has answered about
        self._parts = [(0, len(self._source))]
        self._lock = threading.Lock()
        self._closed = False

    def cut(self, parts):
        """The job cut the subtitle into `parts` (lists of blocks, in order)."""
        spans, at = [], 0
        for part in parts:
            spans.append((at, at + len(part)))
            at += len(part)
        with self._lock:
            self._parts = spans

    def blocks(self):
        """The view: a finished part as the AI wrote it, any other line in the
        Hebrew there is for it, else in its source language."""
        out = []
        for number, (first, end) in enumerate(self._parts, 1):
            ready = self._done.get(number)
            if ready is not None:
                out.extend(ready)
                continue
            for i in range(first, end):
                out.append(self._had.get(i) or self._google.get(i)
                           or self._source[i])
        return out

    def show(self):
        with self._lock:
            if self._closed:
                return False
            self._show(self.blocks())
            return True

    def close(self):
        """Waits for a view that is on its way; the job's own events follow."""
        with self._lock:
            self._closed = True

    # -- the lines still in their source language

    def _open_lines(self, first=0):
        for number, (start, end) in enumerate(self._parts, 1):
            if number in self._done:
                continue
            for i in range(max(start, first), end):
                if (self._words[i] and self._times[i] is not None
                        and i not in self._had and i not in self._google
                        and i not in self._asked):
                    yield i

    def late(self, start, end):
        """The first line between two moments (ms) the viewer would see in the
        source language, as its place in the subtitle; None when there is
        none."""
        with self._lock:
            for i in self._open_lines():
                if self._times[i][1] >= start and self._times[i][0] <= end:
                    return i
        return None

    def ahead(self, first, lines, chars, span):
        """[(place, block)] to ask for in one request: from the line `first`
        on, those still in the source language, `span` ms of the film at
        most."""
        out, size = [], 0
        with self._lock:
            begin = self._times[first][0]
            for i in self._open_lines(first):
                size += len(self._source[i]) + 2
                if out and (len(out) >= lines or size > chars
                            or self._times[i][0] - begin > span):
                    break
                out.append((i, self._source[i]))
        return out

    def stand_in(self, asked, got):
        """`got`: Google's blocks for lines of `asked`, on their start times.
        How many lines of the view it changes."""
        by_start = {}
        for block in got:
            by_start.setdefault(srt._block_start(block), []).append(block)
        changed = 0
        with self._lock:
            out = set(self._open_lines())
            for place, block in asked:
                self._asked.add(place)
                same = by_start.get(srt._block_start(block))
                if same:
                    self._google[place] = same.pop(0)
                    changed += place in out
        return changed


class _WhileHeld(object):
    def __init__(self, over):
        self._over = over

    def __del__(self):
        self._over.set()


class LateLines(object):
    """Beside the job: where is the viewer, and is there Hebrew there?"""
    LOOK = 1.5              # seconds between two looks
    PATIENCE = 25.0         # the first part is on the screen after 10-25 s
    HURRY = 5.0             # ...when the model is known to be busy, or this
                            # subtitle was just picked again
    BEHIND_MS, AHEAD_MS = 4000, 25000
    LINES, CHARS, SPAN_MS = 60, 2800, 360000      # one request to Google
    REFUSALS = 3            # Google does not answer: leave it...
    AGAIN = 20.0            # ...after waiting this long, then twice this long
    GONE = 40               # looks in a row with no video playing
    LONGEST = 3600.0

    def __init__(self, screen, where, ask, stop, tell=None, since=None):
        """`where()`: the viewer's place in this subtitle's time (ms) or None.
        `ask(blocks)`: Google's blocks, None when it did not answer. `stop()`:
        the job is over. `tell()`: once, at the first stand-in. `since`: when
        the source language went on the screen (time.monotonic)."""
        self._screen, self._where, self._ask = screen, where, ask
        self._stop, self._tell = stop, tell
        self._since = time.monotonic() if since is None else since
        self._over = threading.Event()
        self._hurried = False
        self._thread = None

    def start(self):
        """It ends with end(), and with whatever this returns: the job keeps
        that in a name of its own, so a job left by an exception does not
        leave a thread behind."""
        self._thread = threading.Thread(target=self._run, name='povil-late-lines')
        self._thread.daemon = True
        self._thread.start()
        return _WhileHeld(self._over)

    def hurry(self):
        self._hurried = True

    def end(self):
        self._over.set()

    def _run(self):
        try:
            self._watch()
        except Exception as e:
            kodi_utils.log('late lines: stopped ({0})'.format(e), level='WARNING')

    def _watch(self):
        refused, gone, told = 0, 0, False
        while not self._over.wait(self.LOOK):
            waited = time.monotonic() - self._since
            if self._stop() or waited > self.LONGEST:
                return
            if waited < (self.HURRY if self._hurried else self.PATIENCE):
                continue
            at = self._where()
            if at is None:
                gone += 1
                if gone >= self.GONE:
                    return
                continue
            gone = 0
            first = self._screen.late(at - self.BEHIND_MS, at + self.AHEAD_MS)
            if first is None:
                continue
            asked = self._screen.ahead(first, self.LINES, self.CHARS, self.SPAN_MS)
            got = self._ask([block for _place, block in asked])
            if self._over.is_set() or self._stop():
                return
            if got is None:
                refused += 1
                if refused >= self.REFUSALS:
                    kodi_utils.log('late lines: Google does not answer -- the '
                                   'source stays until the AI\'s part comes',
                                   level='WARNING')
                    return
                self._over.wait(self.AGAIN * refused)
                continue
            refused = 0
            changed = self._screen.stand_in(asked, got)
            if not changed:
                continue
            if not self._screen.show():
                return
            start = srt._block_start(asked[0][1]) or 0
            kodi_utils.log(
                'late lines: the viewer is at {0}:{1:02d}; {2} line(s) from '
                '{3}:{4:02d} on in Google\'s Hebrew until the AI\'s part '
                'comes'.format(at // 60000, at // 1000 % 60, changed,
                               start // 60000, start // 1000 % 60), level='INFO')
            if not told and self._tell is not None:
                told = True
                self._tell()


class Answers(object):
    """The model's answers to this job, whichever part they were for."""
    LATELY = 90.0

    def __init__(self):
        self.count = 0
        self._last = None
        self._turn = False
        self._lock = threading.Lock()

    def came(self):
        with self._lock:
            self.count += 1
            self._turn = True
            self._last = time.monotonic()

    def turn(self, since):
        """An answer came after the first `since`. True for one of the parts
        that wait, so that each answer brings one more request and not one
        from each of them."""
        with self._lock:
            if self._turn and self.count > since:
                self._turn = False
                return True
        return False

    def lately(self):
        """It is serving this key now: what it turned away as busy was one
        request, not the model."""
        return (self._last is not None
                and time.monotonic() - self._last < self.LATELY)


class Kept(object):
    """The finished parts of one subtitle's AI translation, from the moment
    each is ready until the whole file is saved.

    A small file a part, named by the part's own source text and put in place
    whole: the job that was left and the one that took its place may both be
    writing."""
    FOLDER = 'parts'
    OLD = 14 * 86400
    NO_REFERENCE = 6 * 3600     # how long a search that found none holds
    GOOGLE = 'google.'

    def __init__(self, source_hash):
        self.folder = os.path.join(kodi_utils.cache_dir(), self.FOLDER,
                                   str(source_hash))

    def _file(self, part):
        text = '\n\n'.join(part).encode('utf-8', 'replace')
        return os.path.join(self.folder,
                            hashlib.sha1(text).hexdigest()[:16] + '.json')

    def save(self, part, blocks, sign, counts=None, ref=False, by=()):
        """`sign`: how it was made (the model chosen, the reference...); `by`:
        the models that answered, another one when the chosen was busy. A part
        with more than a line or two left in its source language is good for
        the screen only: the next pick asks for it again."""
        left = sum(1 for before, after in zip(part, blocks)
                   if srt.block_text_only(before) == srt.block_text_only(after)
                   and any(c.isalpha() for c in srt.block_text_only(before)))
        if left * 10 > len(part):
            sign = ''
        return self._write(self._file(part), {
            'sign': sign, 'blocks': list(blocks),
            'counts': dict(counts or {}), 'ref': bool(ref),
            'by': sorted(by)})

    def save_stand_in(self, blocks):
        """Google's Hebrew for lines whose part had not come: good for the
        screen of the next pick, and only where the AI's is not there."""
        name = self.GOOGLE + os.path.basename(self._file(blocks))
        return self._write(os.path.join(self.folder, name),
                           {'sign': '', 'blocks': list(blocks)})

    def _write(self, path, what):
        try:
            if not os.path.isdir(self.folder):
                os.makedirs(self.folder)
            beside = '{0}.{1}.tmp'.format(path, threading.get_ident())
            with open(beside, 'w', encoding='utf-8') as f:
                json.dump(what, f, ensure_ascii=False)
            os.replace(beside, path)
            return True
        except Exception as e:
            kodi_utils.log('a finished part could not be kept: {0}'.format(e),
                           level='DEBUG')
            return False

    @staticmethod
    def _read(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                got = json.load(f)
            blocks = got['blocks']
            if (isinstance(blocks, list)
                    and all(isinstance(b, str) for b in blocks)):
                return got
        except Exception:
            pass
        return None

    def part(self, part, sign):
        """{'blocks', 'counts', 'ref', 'by'} of a finished part made as `sign`
        says, else None."""
        got = self._read(self._file(part))
        if (not sign or not got or got.get('sign') != sign
                or len(got['blocks']) != len(part)
                or srt.missing_blocks(part, got['blocks'])):
            return None
        counts = got.get('counts')
        got['counts'] = dict(
            (k, int(n)) for k, n in (counts if isinstance(counts, dict)
                                     else {}).items()
            if isinstance(n, int))
        by = got.get('by')
        got['by'] = [m for m in (by if isinstance(by, list) else [])
                     if isinstance(m, str)]
        return got

    def hebrew(self):
        """{start ms: Hebrew} of every line finished so far, however it was
        made; the AI's before Google's."""
        out = {}
        try:
            names = sorted(os.listdir(self.folder),
                           key=lambda n: (not n.startswith(self.GOOGLE), n))
        except OSError:
            return out
        for name in names:
            if not name.endswith('.json'):
                continue
            got = self._read(os.path.join(self.folder, name)) or {}
            for block in got.get('blocks', ()):
                start = srt._block_start(block)
                text = srt.block_text_only(block)
                if start is not None and _hebrew(text):
                    out[start] = text
        return out

    def note_no_reference(self):
        """The search for a gender reference compared what there is and none
        fits: up to a minute of work and 50 downloads, not to be done again by
        the job that goes on from this one."""
        self._note('no_reference')

    def no_reference(self):
        # a file's time can be a moment ahead of the clock
        age = self._age('no_reference')
        return age is not None and -60 < age < self.NO_REFERENCE

    def whole_again(self):
        """Every part is there at the start of a run. True when so it was for
        an earlier one too, more than a minute ago: what comes after the last
        part fails with these parts, and the next run should make its own."""
        age = self._age('whole')
        if age is None:
            self._note('whole')
        return age is not None and age > 60

    def _note(self, name):
        try:
            if not os.path.isdir(self.folder):
                os.makedirs(self.folder)
            open(os.path.join(self.folder, name), 'w').close()
        except OSError:
            pass

    def _age(self, name):
        try:
            return time.time() - os.path.getmtime(
                os.path.join(self.folder, name))
        except OSError:
            return None

    def drop(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    @classmethod
    def sweep(cls):
        """The parts of translations nobody came back to."""
        root = os.path.join(kodi_utils.cache_dir(), cls.FOLDER)
        try:
            names = os.listdir(root)
        except OSError:
            return
        for name in names:
            path = os.path.join(root, name)
            try:
                if time.time() - os.path.getmtime(path) > cls.OLD:
                    shutil.rmtree(path, ignore_errors=True)
            except OSError:
                pass
