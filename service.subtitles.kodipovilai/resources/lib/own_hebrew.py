# -*- coding: utf-8 -*-
"""A film's own Hebrew track, drawn the right way round.

Kodi draws a text track that is inside the video by itself, and from left to
right: the full stop of a Hebrew line stands where the line begins and the dash
of a dialogue where it ends (the owner's picture, 29 Dec 2026; Kodi 21.3 and 22
alike -- libass is given no base direction, and no setting changes that). A
subtitle of ours looks right because every line in it carries its direction.

So the track's lines are read out of the playing file, beside the player, and a
copy with the direction in it takes the track's place: the same words at the
same times. The track itself is on screen from the first second, as before, and
it stays there when nothing in it needs mending (many releases carry the marks,
old ones have the punctuation turned round by hand), when the file cannot be
read, and wherever the copy has not been read yet.

This was built and refused in August 2026 (#70) while a stream could be read
from one provider only, and only as a whole. Since then a track is read in
steps from the viewer's place on, and the reading stands aside for the player
(translate._EmbeddedSteps, translate._extract_embedded_srt): both are used here
as they are. No model is asked and nothing is said on screen."""
import hashlib
import json
import os
import re
import threading
import time

from . import closing, kodi_utils, srt, translate

try:
    import xbmc
except ImportError:
    xbmc = None

FLAG = 'povil.own_hebrew'          # the reading that is on is this one, and
STOP = 'povil.own_hebrew.stop'     # it leaves its place to one a viewer waits for
LAST = 'povil.own_hebrew.last'     # the choice of the track that was made last:
DONE = 'done'                      # ...at work, or a copy with all the lines is up
BUSY = 'povil.embedded_extract_active'     # a track of the film is being read
TRIES = 3                          # readings a film (each goes on where the last stopped)
REST_S = 45                        # ...and the time between them
KEEP = 20                          # films whose copy, or "nothing to mend", is kept
ENOUGH = 200                       # lines that do not tell: the rest will not either
PICK_S = 30                        # what was just picked is given so long to come
AGAIN_S = 20                       # the whole copy is handed over again after that
LATE_S = 60                        # a copy that is on its way is waited for so long
OFF_S = 900                        # subtitles that are switched off: no longer than that

_TAGS = re.compile(r'<[^>]*>|\{[^}]*\}')
_HEBREW = re.compile('[\u05d0-\u05ea]')
_WORD = '[\u05d0-\u05ea\u05b0-\u05c70-9%]'
_QUOTES = '\'"\u05f3\u05f4\u201c\u201d\u2019)'
_AT_END = re.compile(_WORD + '[' + _QUOTES + ']*[.,?!:;\u2026]+[' + _QUOTES + ']*$')
_DASH = re.compile('^[-\u2013\u2014]\\s?[' + _QUOTES + '(]*' + _WORD)
_TURNED = re.compile('^(?!\\.\\.)[.,?!:;]\\s?[' + _QUOTES + '-]*' + _WORD)
_LATIN_INSIDE = re.compile('[\u05d0-\u05ea].*[A-Za-z]{2}.*[\u05d0-\u05ea]')
_DIRECTION = '\u202b\u202e\u2067'
_OURS = re.compile(r'\bembedded ([ab])\b')    # what Kodi makes of our files' names
_RLM = '\u200f'


def drawn(text):
    """(wrong, right): Hebrew lines of an SRT that Kodi would draw with a mark
    at the wrong end, and lines it draws right although they have one (they
    carry their direction, or the mark was put at the other end by hand)."""
    wrong = right = 0
    for block in srt.parse_blocks(text or ''):
        for line in srt.block_text_only(block).splitlines():
            line = _TAGS.sub('', line).strip()
            if not _HEBREW.search(line):
                continue
            bare = line.strip('\u200e\u200f\u202a\u202b\u202c\u202d\u202e'
                              '\u2066\u2067\u2068\u2069\ufeff ')
            dash, end = _DASH.search(bare), _AT_END.search(bare)
            mixed = _LATIN_INSIDE.search(bare)
            if _TURNED.search(bare):
                right += 1
            elif dash or end or mixed:
                if line[0] in _DIRECTION or not (
                        mixed or (dash and line[0] != _RLM)
                        or (end and line[-1] != _RLM)):
                    right += 1
                else:
                    wrong += 1
    return wrong, right


def verdict(text, whole=False):
    """Does the track need a copy? None: not enough lines to tell yet."""
    wrong, right = drawn(text)
    if wrong >= 3 and wrong > 2 * right:
        return True
    if right >= 3 and right >= wrong:
        return False
    if whole or (text or '').count('-->') >= ENOUGH:
        return wrong > right
    return None


class _Copy(translate._EmbeddedSteps):
    """The windows, the views and the way back are the parent's. Every line
    that was read is Hebrew already: nothing is asked for."""
    FIRST_MAX_CUES = 20            # enough to tell; a track that is fine costs no more

    def __init__(self, job):
        translate._EmbeddedSteps.__init__(self, _position, None, self._hand_over,
                                          restore=job.restore, log=_log)
        self.job = job
        self.needed = None
        self.has = frozenset()     # the lines in the copy handed over last

    def feed(self, srt_text, translate=True):
        if self.needed is None:
            self.needed = verdict(srt_text, whole=not translate)
        lines = {}
        for block in srt.parse_blocks(srt_text or ''):
            times = srt._block_times(block)
            if times:
                lines[times[0]] = srt.block_text_only(block)
        with self._lock:
            self._he = lines
        super(_Copy, self).feed(srt_text, translate)

    def _may_show(self, pos):
        if not self.needed or not super(_Copy, self)._may_show(pos):
            return False
        now = self.job.look()
        return bool(now and now[1]) and self.job.wanted()

    def _text(self, blocks, source):
        return srt.fix_rtl_punctuation(srt.stitch_blocks(source))

    def _run(self):
        """The parent's worker asks a model. There is nothing to ask here."""

    def _view(self):
        self.job.look()
        if self.job.on_its_way():
            self.job.behind = True         # (check() brings it afterwards)
            return
        super(_Copy, self)._view()

    def _hand_over(self, text):
        with self._lock:
            has = frozenset(c for c in self._cues if self._is_read(c))
        self.job.show(text)
        self.has = has

    def short_of(self, pos):
        """Is the viewer about to reach a line that is not in the copy handed
        over last? (More may have been read since.)"""
        if 0 < self.job.whole <= self.job.handed:
            return False
        if not self._cues:
            lead = self._lead(pos)         # (by its last line)
            return lead is not None and lead < translate._STEPS_HAND_BACK_MS
        for start in self._cues[self._need(pos):]:
            if start - pos >= translate._STEPS_HAND_BACK_MS:
                break
            if start not in self.has:
                return True
        return False

    def check(self):
        """Every two seconds from the first view on, beside the reading. The
        parent goes by what was read; here more may have been read than stands
        there (they were switched off, or the player is late)."""
        job = self.job
        with self._show_lock:
            now = None if self._closed else job.look()
            if now is None or job.other or job.later():
                return
            if now[2] and not job.handed:
                self.on_screen = True
                self._hand_back('it came after the track was asked for')
            wanted = job.wanted()
        if wanted and now[1] and (job.behind if self.on_screen
                                  else self.shown):
            self._view()           # takes the lock itself
        with self._show_lock:
            pos = self._position()
            if self._closed or pos is None or job.all_there():
                return
            if job.over:           # (a service that is stopped has five seconds:
                self._hand_back('the reading ends')        # not for a request)
            elif self.short_of(pos):
                self._hand_back('the viewer is about to reach a line it has '
                                'not')


def _ask(method, **params):
    """What the player answers, or None."""
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': method,
            'params': dict(params, playerid=1)})))['result']
    except Exception:
        return None


def _on_screen():
    """(place of the subtitle in the player's list, is it switched on, the
    letter of the copy when it is one of ours), or None: no answer."""
    now = _ask('Player.GetProperties',
               properties=['currentsubtitle', 'subtitleenabled'])
    if not now:
        return None
    current = now.get('currentsubtitle') or {}
    ours = _OURS.search(current.get('name') or '')
    return (current.get('index'), bool(now.get('subtitleenabled')),
            ours.group(1) if ours else '')


def _position():
    try:
        player = xbmc.Player()
        if not player.isPlayingVideo():
            return None
        return int(float(player.getTime()) * 1000.0)
    except Exception:
        return None


def _log(message, level='INFO'):
    kodi_utils.log('own Hebrew track: ' + message, level=level)


class _Job(object):
    """One choice of the track. The player does what it is asked when it gets
    to it, in the order it was asked: a copy that was handed over can come
    seconds later (it waits for its own data first), so what was asked for and
    what stands there are kept apart."""

    def __init__(self, info, stream_index, selection):
        self.info = info or {}
        self.index = int(stream_index)
        self.selection = dict(selection or {})
        self.me = '{0}.{1}'.format(time.time(), id(self))
        self._looking = threading.RLock()  # one look at the screen at a time
        self.place = 0             # the track among the film's own ones, and
        self.own = []              # their languages, as the player lists them
        self.seen = ''             # two files take turns: the one seen last, and
        self.coming = ''           # the one on its way (never two at a time)
        self.handed = 0            # lines in the copy that was handed over (0: the
        self.handed_at = 0.0       # track itself is what was asked for last)
        self.asked_at = 0.0        # ...and when that was
        self.lines = 0             # lines in the copy that stands there
        self.whole = 0             # lines in all of it, when all of it was read
        self.up = False            # a copy has stood there since the track last did
        self.behind = False        # more was read than the copy there has in it
        self.other = False         # another track was taken in Kodi's own list
        self.over = False          # asked to leave, or the add-on is being stopped

    # -- is it still this choice

    def _chosen(self):
        return bool(kodi_utils.subtitle_selection_matches(
            self.selection.get('token') or '',
            self.selection.get('link_hash') or '',
            self.selection.get('stream_hash') or ''))

    def _same_film(self):
        return (kodi_utils._current_stream_hash()
                == (self.selection.get('stream_hash') or ''))

    def wanted(self):
        """May the work go on?"""
        try:
            if closing.now() or kodi_utils._home_window().getProperty(STOP):
                self.over = True
            return not (self.over or self.other) and self._chosen()
        except Exception:
            return False

    def rest(self, seconds):
        """Wait, while the film goes on with this choice. False: it does not."""
        until = time.time() + seconds
        while time.time() < until:
            if _position() is None or not self.wanted():
                return False
            time.sleep(1.0)
        return True

    # -- the screen

    def ready(self):
        """Is the track on the screen (it was asked for a moment ago), and one
        of the film's own? The files that lie beside a film stand before its
        tracks in the player's list, and what is added while it plays after
        them; Kodi writes "(External)" behind the name of either."""
        asked = time.time()
        until = asked + LATE_S
        while True:
            now = _on_screen()
            if now and now[0] == self.index:
                break
            if (time.time() >= until or _position() is None
                    or not self.wanted()):
                return False
            if now and now[2] and time.time() - asked >= 2.0:
                # the copy of an earlier choice came after the track was asked
                # for (see leave)
                _ask('Player.SetSubtitle', subtitle=self.index, enable=False)
                asked = time.time()
            time.sleep(0.5)
        tracks = (_ask('Player.GetProperties', properties=['subtitles'])
                  or {}).get('subtitles') or []
        beside = xbmc.getLocalizedString(21602)
        own = [t for t in tracks
               if not (beside and (t.get('name') or '').endswith(beside))]
        here = [n for n, t in enumerate(own) if t.get('index') == self.index]
        if not here:
            return False
        self.place = here[0]
        self.own = [t.get('language') or '' for t in own]
        return True

    def look(self):
        """What stands on the screen. Has the viewer taken another track in
        Kodi's own list -- the file's own one in place of the copy, too? It is
        theirs to choose."""
        with self._looking:
            now = _on_screen()
            if now is None or now[0] is None:
                return now
            if now[2]:
                if now[2] == self.coming:
                    self.coming, self.seen = '', now[2]
                if self.handed and not self.coming:
                    self.up, self.lines = True, self.handed
            elif self.up or now[0] != self.index:
                self.other = True
            return now

    def on_its_way(self):
        """Has the player not got to the last copy yet? With two of them on
        their way nobody could tell which one stands there."""
        return (bool(self.coming)
                and time.time() - self.handed_at < AGAIN_S)

    def all_there(self):
        """Does a copy with all the lines stand there?"""
        return 0 < self.whole <= self.lines

    def later(self):
        """The later choice of the same track, when there is one: what stands
        there may be its copy (it has the same names in the player's list)."""
        last = kodi_utils._home_window().getProperty(LAST)
        return '' if last == self.me else last

    def _free(self):
        """Raises when the copy may not go on the screen now."""
        now = self.look()
        if now is None:
            raise RuntimeError('the player does not answer')
        if not self.wanted():
            raise RuntimeError('the choice has changed')
        if not now[1] or self.on_its_way():
            self.behind = True
            raise RuntimeError('the subtitles are switched off' if not now[1]
                               else 'the one before is still on its way')

    def _hold_for_a_gap(self, times):
        """Not in the middle of a line, where it would blink (a few seconds)."""
        until = time.time() + 5.0
        while time.time() < until and not closing.now():
            pos = _position()
            if pos is None or not any(t[0] - 200 <= pos <= t[1] + 50
                                      for t in times):
                return
            time.sleep(0.1)

    def _write(self, slot, text):
        name = kodi_utils.safe_release_filename(
            self.info.get('picked_release') or '', 'own_hebrew')
        path = os.path.join(kodi_utils.cache_dir(),
                            '{0}.embedded-{1}.he.srt'.format(name, slot))
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(path + '.tmp', path)
        return path

    def show(self, text):
        self._free()
        slot = 'b' if self.seen == 'a' else 'a'
        path = self._write(slot, text)
        times = [t for t in map(srt._block_times, srt.parse_blocks(text)) if t]
        self._hold_for_a_gap(times)
        self._free()               # (those seconds were the viewer's, too)
        self.behind = False
        self.coming, self.handed_at = slot, time.time()
        self.handed = text.count('-->')
        if not kodi_utils.apply_subtitle_file(
                path, selection=self.selection, abandon_on_failure=False):
            raise RuntimeError('the choice has changed')
        until = self.handed_at + 3.0
        # (also when the add-on is being stopped: leave() can only take away what has come)
        while time.time() < until and self.coming and not self.other:
            time.sleep(0.1)
            self.look()

    def restore(self):
        """The film's own track again. The subtitles' switch stays as it is.
        True: it stands there, and no copy is on its way -- or a copy does
        that has all the lines."""
        with self._looking:
            now = self.look()
            if self.other:
                raise RuntimeError('another track was chosen')
            if self.all_there():
                return True
            if not self.handed:
                if not (now and now[2]):
                    return not self.coming
                if time.time() - self.asked_at < 2.0:
                    return False   # (the player has not got to it yet)
            if not self._same_film():
                raise RuntimeError('it is another film')
            if _ask('Player.SetSubtitle', subtitle=self.index,
                    enable=False) is None:
                raise RuntimeError('the player does not answer')
            self.asked_at = time.time()
            self.handed = self.lines = 0
            self.up = False
            return False

    def stand(self, copy):
        """All of it was read: until all of it stands there. (The viewer may
        have the subtitles switched off just now.)"""
        begun = time.time()
        while (not self.all_there() and time.time() - begun < OFF_S
               and self.rest(2)):
            now = self.look()
            if now and now[1] and not self.all_there():
                copy._view()

    def leave(self, copy):
        """On every way out. A copy that has not all the lines is not what is
        left on the screen: the film's own track has them. Another subtitle
        that was picked just now gets the time to come first (its file is on
        its way), while the viewer is still among the lines of the copy."""
        now = self.look()
        if self.all_there() or not (self.handed or self.coming
                                    or (now and now[2])):
            return
        try:
            until = time.time() + PICK_S
            while (self.handed and time.time() < until and not self.wanted()
                   and not (self.over or self.other) and self._same_film()
                   and not self.later()
                   and kodi_utils.get_current_subtitle()):
                pos = _position()
                if pos is None or copy.short_of(pos):
                    break
                self.look()
                time.sleep(0.5)
            # The player takes a file in two steps, and what was asked for in
            # between comes between them: a copy that was on its way when the
            # track was asked for stands there in the end.
            until, there = time.time() + LATE_S, False
            while not there and time.time() < until and self._same_film():
                later = self.later()
                if later == DONE:
                    return
                if later:
                    until = time.time() + LATE_S
                else:
                    there = self.restore()
                if closing.now():
                    break                  # (asked for: no time to look again)
                if not there:
                    time.sleep(0.5)
            if there and not self.all_there():
                _log('the film\'s own track is back on the screen')
        except Exception as e:
            _log('the screen is left as it is: {0}'.format(e))

    # -- what is known from another evening

    def _kept(self):
        """Where this film's copy is kept, or '' (no name to know it by). The
        release's name alone will not do: the one from the film before can
        still stand when this one starts. And the same source is written a
        little otherwise when it is taken from the list and when it is played
        again by itself (a full stop at its end, seen with POV)."""
        name = re.sub(r'\.(mkv|mp4|m4v|avi|m2ts|ts)$', '',
                      (self.info.get('picked_release') or '').strip(), flags=re.I)
        name = re.sub(r'[\W_]+', ' ', name).strip().lower()
        try:
            length = int(float(xbmc.Player().getTotalTime()) * 1000)
        except Exception:
            length = 0
        if not name or length <= 0:
            return ''
        folder = os.path.join(kodi_utils.cache_dir(), 'own_hebrew')
        if not os.path.isdir(folder):
            os.makedirs(folder)
        known = [name, str(length), str(self.place),
                 str(self.info.get('imdb_id') or self.info.get('tmdb_id')
                     or self.info.get('title') or ''),
                 str(self.info.get('season') or ''),
                 str(self.info.get('episode') or '')]
        return os.path.join(folder, hashlib.sha1(
            '|'.join(known).encode('utf-8')).hexdigest()[:20])

    @staticmethod
    def _keep(kept, text):
        """The finished copy, or '' for a track with nothing to mend."""
        if not kept:
            return
        try:
            with open(kept + '.tmp', 'w', encoding='utf-8') as f:
                f.write(text)
            os.replace(kept + '.tmp', kept)
            folder = os.path.dirname(kept)
            old = sorted((os.path.join(folder, n) for n in os.listdir(folder)),
                         key=os.path.getmtime, reverse=True)[KEEP:]
            for path in old:
                os.remove(path)
        except OSError as e:
            _log('not kept: {0}'.format(e))

    # -- the work

    def _pick(self, subs):
        """The very track Kodi shows: the film's own ones stand in its list in
        the file's order. Only plain text -- a track with a layout of its own
        (ASS) stays as it is."""
        from . import embedded_extract as ex
        hebrew = [t for t in subs if ex._lang_key(t['lang']) == 'he']
        track = subs[self.place] if len(subs) == len(self.own) else None
        if track not in hebrew:
            listed = [x for x in self.own if ex._lang_key(x) == 'he']
            track = hebrew[0] if len(hebrew) == len(listed) == 1 else None
        if (track is None or not ex._is_text_codec(track['codec'])
                or re.search('ASS|SSA', track['codec'] or '', re.I)):
            return None
        return track

    def run(self):
        policy = translate._embedded_translation_policy()
        url = translate._playing_video_url(self.info)
        if (not url or not policy.get('try_extract')
                or (kodi_utils.get_setting('rtl_punct_mode', 'rtl_base')
                    or 'rtl_base').lower() not in ('rtl_base', 'reverse')):
            return
        remote = '://' in url
        if remote and not policy.get('allow_http'):
            return
        home = kodi_utils._home_window()
        home.clearProperty(STOP)
        home.setProperty(LAST, self.me)
        try:
            self._work(policy, remote)
        finally:
            if home.getProperty(LAST) == self.me:
                home.setProperty(LAST, DONE if self.all_there() else '')

    def _work(self, policy, remote):
        if not self.ready():
            _log('left as it is: not a track of the film\'s own, or not what '
                 'is on the screen')
            return
        copy = _Copy(self)
        try:
            self._mend(copy, policy, remote)
        finally:
            copy.finish()
            self.leave(copy)
            _log('needed={0}, {1} window(s), {2} line(s) on screen, track put '
                 'back {3} time(s)'.format(copy.needed, copy.windows,
                                           self.lines, copy.handed_back))

    def _mend(self, copy, policy, remote):
        kept = self._kept()
        if kept and os.path.isfile(kept):
            with open(kept, encoding='utf-8') as f:
                text = f.read()
            copy.needed = bool(text)
        else:
            text = self._read(copy, policy, remote)
            if text and copy.needed is None:
                copy.needed = verdict(text, whole=True)
            if copy.needed is False:
                self._keep(kept, '')
        if not copy.needed or not text:
            return
        self._keep(kept, text)
        self.whole = copy._text(None, srt.parse_blocks(text)).count('-->')
        if self.wanted():
            copy.feed(text, translate=False)
            self.stand(copy)
            if self.all_there():
                # both places in the player's list have all of it
                self._write('b' if self.seen == 'a' else 'a',
                            copy._text(None, srt.parse_blocks(text)))

    def _read(self, copy, policy, remote):
        home = kodi_utils._home_window()
        why = {}
        for attempt in range(TRIES):
            if attempt and not self.rest(REST_S):
                return None
            until = time.time() + 120
            while (home.getProperty(BUSY) and not home.getProperty(FLAG)
                   and time.time() < until):
                if not self.rest(2):       # somebody waits for that reading
                    return None
            home.setProperty(FLAG, self.me)
            try:
                path = translate._extract_embedded_srt(
                    self.info, 'he', self._pick,
                    allow_http=policy.get('allow_http'),
                    steps=copy if remote else None,
                    cancelled=lambda: not self.wanted(), why=why,
                    reference=lambda stats: (copy.needed is False
                                             or not self.wanted()))
            finally:
                if home.getProperty(FLAG) == self.me:
                    home.clearProperty(FLAG)
            if path and os.path.isfile(path):
                with open(path, encoding='utf-8') as f:
                    return f.read()
            if (copy.needed is False or not self.wanted()
                    or why.get('reason') in ('no_index', 'no_text', 'not_mkv')):
                return None
        return None


def run(info, stream_index, selection):
    """Read, and show when it is needed. Returns when that is done."""
    try:
        _Job(info, stream_index, selection).run()
    except Exception as e:
        _log('left as it is: {0}'.format(e), level='WARNING')


def start(info, stream_index, selection):
    """Beside the automatic choice of the film's own Hebrew track."""
    thread = threading.Thread(target=run, args=(info, stream_index, selection),
                              name='povil-own-hebrew')
    thread.daemon = True
    thread.start()
    return thread


def launch(stream_index, lang, selection):
    """After a pick by hand: the script it was made in ends with its window, so
    the work is a script of its own."""
    try:
        if (lang or 'he').strip().lower()[:2] not in ('he', 'iw'):
            return
        import base64
        chosen = base64.b64encode(json.dumps(
            {k: (selection or {}).get(k, '')
             for k in ('token', 'link_hash', 'stream_hash')}).encode()).decode()
        xbmc.executebuiltin(
            'RunScript(service.subtitles.kodipovilai,action=own_hebrew,'
            'stream={0},sel={1})'.format(int(stream_index), chosen))
    except Exception as e:
        _log('not started: {0}'.format(e), level='WARNING')
