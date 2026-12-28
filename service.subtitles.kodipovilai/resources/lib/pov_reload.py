# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# Force plugin.video.pov to re-import its patched sources.py after we modify it.
#
# Like DarkSubs, POV declares <reuselanguageinvoker>true</> and warms its Python
# interpreter at boot (its "ReuseLanguageInvokerCheck" service), so editing
# sources.py on disk does NOT take effect until the interpreter is torn down --
# our patch only applies a Kodi-restart later. Cycling POV (disable/enable via
# JSON-RPC, deferred until idle) makes the interpreter relaunch and re-import
# the patched source the same session.
#
# Mirrors darksubs_reload, with one extra guard: callers only arm this when the
# user has actually opted into the feature, so the 499 users who leave it off
# never get POV cycled.

import json
import time

try:
    import xbmc
except Exception:
    xbmc = None

try:
    from resources.lib import kodi_utils
except Exception:
    kodi_utils = None


POV_ADDON_ID = 'plugin.video.pov'

# WHEN THE HOME SCREEN IS ACTUALLY SAFE TO TAKE POV AWAY FROM.
#
# Two field reports, one screenshot of the wizard's error viewer and one log,
# both of them RuntimeError: Unknown addon id 'plugin.video.pov' raised at
# module import inside magneto/modules/control.py -- and the timestamps put
# both tracebacks INSIDE the window this file opens:
#
#     14:59:25.736  traceback (the movies widget)
#     14:59:25.786  traceback (the tv shows widget)
#     14:59:26.271  pov_reload: cycled POV -- resolvable=True
#
# The old wait was `home visible and nothing playing`, eight seconds in. On a
# COLD start those are true almost immediately -- and they are true precisely
# WHILE the home screen is running its first pass of widget queries. Every
# widget that asked POV for content during the disable died, and since the
# rebuild is triggered by the disable, nothing rebuilt them afterwards.
#
# Both reporters 'fixed' it themselves -- one by clearing the cache, one by
# moving to the 64-bit build -- and neither fixed anything: both just move
# startup timing so the widgets finish before we cycle. That is what this
# does deliberately instead of by luck.
#
# There is no infolabel for 'the home widgets have finished'. Container
# .IsUpdating covers only the focused container, and on the home screen that
# is the menu, not a widget. So this is a floor and a quiet stretch, chosen
# against the observed traces, and it is a heuristic -- which is why the
# repair after the cycle exists as well.
_MIN_AGE_SECONDS = 45      # since this module was first imported = service start
_SETTLE_SECONDS = 20       # of continuous quiet before we take POV away
_IMPORTED_AT = time.time()

_cycled = False
_pending = False
# The one disk-probe thread. Not a cached answer -- a handle, so a probe that
# never returns is never started twice. See _probe_path.
_probe_thread = None
try:
    import threading as _threading
    _probe_lock = _threading.Lock()
except Exception:                       # no threads here at all
    class _NoLock(object):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    _probe_lock = _NoLock()
# True from the moment POV is disabled until it can actually be constructed
# again. PUBLISHED ON PURPOSE: while this is set, plugin://plugin.video.pov/
# does not resolve, so anything that would make Kodi re-draw POV's widgets --
# above all ReloadSkin() -- has to wait. A user hit exactly that: the widget
# patcher reloaded the skin 0.6 s into this window, the home screen rebuilt,
# every POV widget raised "Unknown addon id", and POV's own service had to be
# killed for not stopping. The same update applied cleanly on a skin where that
# patcher never runs -- which is what identified the pairing.
_cycling = False
# Raised the moment a cycle is REQUESTED, not when it begins. The cycle waits
# for the user to be idle first -- up to two minutes -- and a reload that asked
# "is POV cycling?" during that wait was told no, went ahead, and then had the
# disable land on the freshly rebuilt screen a few seconds later. Waiting has
# to cover the whole span from armed to finished, or it is just a smaller
# version of the same race.
_armed = False


# HOW WE KNOW POV IS UNUSABLE: WE ASK IT. No shared state, no cross-process
# record -- five validation rounds of a Window(10000) count-and-deadlines
# scheme each found a new way it was wrong, and the question it existed to
# answer needs no coordination at all.
#
# WHAT REPLACED IT FIRST, AND WHY THAT WAS ALSO WRONG. The probe cannot tell
# "POV is mid-cycle" from "POV is not installed", so the first attempt kept a
# sticky "I have seen POV work in this process" flag and treated a failure as a
# cycle only after that. It reads sensibly and it is broken twice over: the
# FIRST call in any process is always told "not cycling", because the flag
# still holds its default -- and the wizard's plugin entry point declares
# reuselanguageinvoker=false, so Kodi hands it a brand-new interpreter on every
# single invocation. The AF3 tools-row guard built on that flag could therefore
# never fire, on any platform, ever, while looking correct on the page.
#
# So there is no flag, and there is no memory. is_cycling() is two questions
# asked fresh every time -- can POV be constructed, and is POV on disk -- and
# both are answered the same way on the first call in a cold process as on the
# thousandth, which is what makes it work in the wizard's throwaway interpreter
# as well as in the long-lived service. The disk is what separates "mid-cycle"
# from "not installed"; see _is_installed for why that question is not put to
# JSON-RPC.



def _is_resolvable():
    """Can plugin.video.pov actually be CONSTRUCTED right now?

    Not the same question as "is it enabled". Addons.GetAddonDetails reports
    enabled=true as soon as the flag is set, while this call -- the one POV's
    own kodi_utils makes on its first line, and the one that raises "Unknown
    addon id" in the field logs -- keeps failing for a moment afterwards.
    """
    try:
        import xbmcaddon
        xbmcaddon.Addon(POV_ADDON_ID)
        return True
    except Exception:
        return False


# Written before POV is disabled, removed once it is verified back on. The
# wizard keeps the same kind of record for the add-ons IT cycles
# (pending_enable.txt) and for the same reason: a cycle that dies between the
# disable and the enable leaves POV off, and a disabled add-on cannot switch
# itself back on.
#
# SEPARATE FILE, NOT THE WIZARD'S. Two processes doing read-modify-write on one
# list can drop an entry, and the entry that would get dropped is the one
# saying "POV is off and somebody has to fix it". One writer per file removes
# that whole class of problem; the healer simply reads both.
CYCLE_PENDING_FILE = ('special://profile/addon_data/'
                      'service.subtitles.kodipovilai/pov_cycle_pending.txt')

# A SECOND RECORD, ANSWERING A DIFFERENT QUESTION. The one above means "POV
# is switched off RIGHT NOW" and exists so a process killed mid-cycle leaves
# evidence that switches it back on. This one means "a cycle is OWED", and it
# exists because the wait can now be minutes long.
#
# Without it, a user who quits Kodi during the wait loses the cycle entirely
# -- and does not get it back, because the next start finds every patch
# already on disk, writes nothing, and therefore never arms. POV would keep
# running the pre-patch code until some future release happened to touch it
# again. The old wait was about ten seconds, so that hole was narrow enough
# to be invisible; at three minutes it is not.
#
# So the guarantee is not "hold the user still until it works". It is "do not
# forget": armed writes this, a cycle that actually ran clears it, and a start
# that finds it arms again even though nothing was patched this time.
CYCLE_OWED_FILE = ('special://profile/addon_data/'
                   'service.subtitles.kodipovilai/pov_cycle_owed.txt')


def _cycle_pending_path():
    import xbmcvfs
    return xbmcvfs.translatePath(CYCLE_PENDING_FILE)


def _owed_path():
    import xbmcvfs
    return xbmcvfs.translatePath(CYCLE_OWED_FILE)


def _mark_owed(owed, applied=True, attempts=0):
    """Record -- or clear -- "a cycle is still owed". Never raises.

    A FAILURE HERE IS SAID OUT LOUD, like its sibling _mark_cycle_pending.
    This used to return False and log nothing, which was survivable while the
    only way to miss a cycle was Kodi shutting down mid-wait. It stopped being
    survivable when running out of patience became an ordinary outcome: a
    read-only profile or a full disk at the wrong second now loses the debt,
    the next start finds every patch already written and arms nothing, and POV
    keeps the pre-patch code with no line anywhere saying why.
    """
    try:
        import os
        import threading
        path = _owed_path()
        if owed:
            directory = os.path.dirname(path)
            if directory and not os.path.isdir(directory):
                os.makedirs(directory)
            # WRITTEN BESIDE AND MOVED INTO PLACE. `open(path, 'w')` truncates
            # the moment it succeeds, so a write that fails after that -- a
            # full disk is the ordinary way -- leaves an empty file: the debt
            # survives, because cycle_owed only asks whether the file exists,
            # but the attempt count silently resets to zero and the escalation
            # starts over. os.replace is atomic, so the file on disk is either
            # the old one or the new one and never a truncated middle.
            # A UNIQUE TEMP NAME, not `path + '.tmp'`. Two writers CAN meet
            # here -- request_reload writes the debt on the main thread and
            # the deferred cycle rewrites it with a new count from its own
            # thread -- and with one shared name the second `open(..., 'w')`
            # truncates the first writer's file before its os.replace runs, so
            # what lands is empty. The atomic rename was added to stop a
            # truncated file existing; a shared name put one back by another
            # route. Found because the test for it failed two runs in eight.
            tmp = '%s.%d.%d.tmp' % (path, os.getpid(),
                                    threading.current_thread().ident or 0)
            try:
                with open(tmp, 'w', encoding='utf-8') as handle:
                    handle.write('%s\n%d\n' % (POV_ADDON_ID, attempts))
                os.replace(tmp, path)
            except Exception:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            _sweep_stale_temps(path)
        elif os.path.exists(path):
            os.remove(path)
        return True
    except Exception as exc:
        # THREE FAILURES, THREE CONSEQUENCES, and one message used to claim
        # the worst of them for all. A failed WRITE means a patch may never
        # land. A failed CLEAR after a real cycle costs one redundant cycle
        # next boot -- the patch already landed, so saying it may not take
        # effect is untrue. And a failed clear on the "POV is gone" path is
        # neither: no cycle ran, nothing landed, and the debt outlives the
        # add-on it was owed to. A review found the middle message being
        # printed for the third case, which is the one place it is a lie.
        #
        # `applied` is what separates them, and it defaults to the common
        # case rather than to the safe-sounding one, so a new caller that
        # forgets it gets the message that matches where _mark_owed(False)
        # is actually called from: after a cycle.
        if owed:
            _log('could not record that a cycle is owed ({0}); a patch may '
                 'not take effect until some later release touches it '
                 'again'.format(exc), level='WARNING')
        elif applied:
            _log('could not clear the owed-cycle record ({0}); the patch DID '
                 'take effect, but the next start will cycle POV once more '
                 'for nothing'.format(exc), level='WARNING')
        else:
            _log('could not clear the owed-cycle record ({0}); no cycle ran, '
                 'so every start will keep trying to pay a debt to an add-on '
                 'that is not here'.format(exc), level='WARNING')
        return False


def _owed_attempts():
    """How many starts in a row have failed to pay the owed cycle.

    A review asked the fair question about the new "never over a dialog"
    rule: what happens on a device where the quiet moment simply never
    comes? The debt is recorded, the next start tries again, and the answer
    is the same -- for ever, with one INFO line a boot and nothing that
    reads as a problem. Nobody would find that except by reading logs.

    The owed FILE carries the count on a second line. The first line is
    still the add-on id and cycle_owed() still only asks whether the file
    exists, so a file written by an older release reads as zero rather than
    breaking anything.
    """
    try:
        import os
        path = _owed_path()
        if not os.path.isfile(path):
            return 0
        with open(path, encoding='utf-8') as handle:
            lines = handle.read().splitlines()
        return int(lines[1]) if len(lines) > 1 else 0
    except Exception:
        return 0


# After this many consecutive starts that could not pay the debt, the line
# stops being INFO. Three is "twice was a coincidence": a device restarted
# three times with somebody browsing through the whole window every time is
# no longer a coincidence, it is a device where this will never happen by
# itself and somebody has to look.
_OWED_SHOUT_AFTER = 3


def _note_owed_attempt(why):
    """Record one more failed attempt, and say so louder as they pile up."""
    n = _owed_attempts() + 1
    _mark_owed(True, attempts=n)
    if n >= _OWED_SHOUT_AFTER:
        _log('{0}; that is {1} starts in a row now. The patch POV is waiting '
             'for has still not taken effect on this device'.format(why, n),
             level='WARNING')
    else:
        _log('{0}; it stays owed and the next start tries again'.format(why))


# An hour. A writer takes milliseconds; anything this old was orphaned by
# a process that died between the write and the rename.
_TEMP_STALE_SECONDS = 3600
# The point past which a temp file is abandoned whatever its pid says.
_TEMP_ABANDON_SECONDS = 82800          # 23h on top of the hour above


def candidate_path(directory, name):
    import os
    return os.path.join(directory, name)


def _mtime(path):
    """The file's mtime, or 0 when it cannot be read (so it sweeps)."""
    try:
        import os
        return os.path.getmtime(path)
    except OSError:
        return 0


def _temp_owner_pid(name, stem):
    """The pid encoded in a temp sibling's name, or None if unreadable."""
    try:
        rest = name[len(stem):]
        return int(rest.split('.')[0])
    except Exception:
        return None


def _pid_alive(pid):
    """True when a process with this pid still exists. Unknown -> True.

    Answering "yes" when we cannot tell is the safe direction: the cost is a
    stale file surviving another boot, and the cost of the other answer is
    deleting a file somebody is writing.
    """
    if not pid or pid < 1:
        return False
    try:
        import os
        # Windows implements non-console signals with TerminateProcess;
        # signal 0 is NOT a harmless existence probe there. Unknown means
        # alive: the sweep still expires sufficiently old abandoned files.
        if os.name == 'nt':
            return True
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True          # exists, owned by somebody else
    except Exception:
        return True


def _sweep_stale_temps(path):
    """Delete temp siblings left behind by a process that was killed.

    The write is `open(tmp) -> os.replace(tmp, path)`, and a kill between the
    two leaves the tmp file for ever: nothing else looks for it, and the name
    carries a pid and a thread id so the next boot picks a different one. Each
    leak is a few bytes and needs a kill inside a millisecond-wide window, so
    this is slow accumulation rather than a problem -- but "nothing ever
    cleans it up" is not a sentence worth leaving true when the sweep is six
    lines and runs where a successful write has just proved the directory is
    writable.

    Never raises, and never touches the record itself: only siblings whose
    name is the record's plus a .tmp suffix, and never the one just renamed.
    """
    try:
        import os
        import time
        directory = os.path.dirname(path) or '.'
        stem = os.path.basename(path) + '.'
        cutoff = time.time() - _TEMP_STALE_SECONDS
        mine = os.getpid()
        for name in os.listdir(directory):
            if not (name.startswith(stem) and name.endswith('.tmp')):
                continue
            # WHOSE IS IT, ASKED BEFORE HOW OLD IT IS. The age test alone
            # assumed a stable wall clock, and this product ships to Android
            # boxes with no RTC battery: an NTP step after boot moves the clock
            # by hours, and a file written one second ago reads as a day old.
            # A review forced that step and watched the sweep delete a live
            # writer's file -- the exact regression the age guard was added to
            # fix, reached by a different road.
            #
            # The name carries the pid that wrote it. Our own process is never
            # swept (the dangerous case is a sibling thread, which shares it),
            # and neither is a pid that is still running. Only then does age
            # matter at all, and only as a backstop for a name we cannot read.
            owner = _temp_owner_pid(name, stem)
            if owner == mine:
                continue
            # A PID IS REUSED EVENTUALLY, and then a stale file's pid belongs
            # to some unrelated live process and this would never sweep it
            # again. So "alive" only protects a file that is also RECENT: a
            # real writer's is milliseconds old, and a day is far beyond any
            # clock skew worth respecting. The leak is a few bytes either way;
            # what matters is that neither test alone can make it permanent.
            if _pid_alive(owner) and _mtime(candidate_path(directory, name)) > (
                    cutoff - _TEMP_ABANDON_SECONDS):
                continue
            candidate = os.path.join(directory, name)
            try:
                # AGE IS WHAT MAKES THIS SAFE. Every temp file shares a
                # recognisable name, so a sweep that deletes them all deletes
                # the one ANOTHER THREAD is between writing and renaming --
                # and that writer's os.replace then fails, its update is lost,
                # and the stress test cannot see it because the file ends up
                # deleted rather than left behind. A review forced exactly
                # that interleaving on the first version of this function.
                #
                # A live writer's temp file is milliseconds old. Anything that
                # has been sitting here for an hour belongs to a process that
                # is not coming back.
                if os.path.getmtime(candidate) > cutoff:
                    continue
                os.remove(candidate)
            except OSError:
                pass
    except Exception:
        pass


def cycle_owed():
    try:
        import os
        return os.path.isfile(_owed_path())
    except Exception:
        return False


def _mark_cycle_pending(pending):
    """Record -- or clear -- "we have POV switched off right now"."""
    try:
        import os
        path = _cycle_pending_path()
        if pending:
            directory = os.path.dirname(path)
            if directory and not os.path.isdir(directory):
                os.makedirs(directory)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(POV_ADDON_ID + '\n')
        elif os.path.exists(path):
            os.remove(path)
        return True
    except Exception as e:
        _log('could not {0} the cycle record: {1}'.format(
            'write' if pending else 'clear', e), level='WARNING')
        return False


def _forget_record_if_pov_works():
    """A record only means anything while POV is actually broken.

    Without this it never expires. A cycle that overran its own budget by a
    second left the record behind, POV came back unnoticed, and days later --
    after the user had switched POV off themselves -- the startup heal read
    that ancient record as authority and switched it back on. Which is the
    silent settings change this whole mechanism exists to stop, reached through
    staleness instead of through a guess.

    So: any time we can see POV working, the record is obsolete by definition.
    Drop it there and then, and the only records that survive are the ones
    describing an outage that is still real.
    """
    try:
        import os
        if not os.path.exists(_cycle_pending_path()):
            return
    except Exception:
        return
    if not _is_resolvable():
        return
    # TWICE, WITH A GAP. _run_cycle writes the record and disables POV on the
    # next line, and in between POV is still constructible. A DIFFERENT Kodi
    # interpreter -- the wizard's, which shares none of this module's flags --
    # asking is_cycling() at that instant reads "working" correctly and would
    # delete the record a moment before it becomes the only thing that brings
    # POV back. The gap is microseconds wide, so a second look after a pause
    # lands the far side of the disable and sees the outage.
    try:
        import time
        time.sleep(0.3)
    except Exception:
        return
    if _is_resolvable():
        _mark_cycle_pending(False)


def cycle_left_pov_off():
    """True when a cycle of ours switched POV off and never switched it back.

    Read by the startup heal. It is the whole difference between "our cycle was
    interrupted, put POV back" and "the user switched POV off", which look
    identical from outside and deserve opposite answers.
    """
    try:
        import os
        return os.path.exists(_cycle_pending_path())
    except Exception:
        return False


def clear_cycle_record():
    _mark_cycle_pending(False)


def _is_installed(budget=None):
    """Does POV exist on disk at all?

    `budget` is the caller's remaining seconds, if it has one. Without it the
    probe uses its own 3s ceiling, which is fine for a one-off question and
    wrong inside a timed loop: a caller that asked for two seconds got three,
    because the probe's ceiling did not know about the caller's. Overshoot was
    measured at 201% for a 1s request. The bound a caller passes is the bound
    it gets; this is how that stays true when the disk is slow.

    This is how "mid-cycle" is told apart from "not installed", and it is
    deliberately NOT a JSON-RPC question. Addons.GetAddonDetails answers the
    same way -- no usable answer -- for an id Kodi has never heard of and for a
    call that failed because Kodi was busy, and Kodi is at its busiest during
    exactly the moment being guarded. Reading absence out of that reply makes
    the guard report SAFE in the middle of a real cycle: measured, a single
    transient RPC failure turned a genuine 5-second outage into an instant
    "go ahead", which is the original fault verbatim.

    Disabling an add-on does not delete its folder, so addon.xml is present
    throughout a cycle and missing only when POV genuinely is not installed.
    Anything that stops us reading the disk answers "installed", so an
    unanswerable question keeps the guard on rather than turning it off.
    """
    # ASKED EVERY TIME, NOT CACHED. A one-directional memo ("once seen on disk,
    # always installed") was tried and removed: it bought only the cost of a
    # stat, and it made the answer wrong for the rest of the session for
    # anyone who removed POV while Kodi was running -- the guard stayed armed
    # against an add-on that no longer existed. The reason the memo looked
    # necessary was a hung probe being paid repeatedly inside the polling loop,
    # and that is fixed where it belongs, by charging the probe's real time
    # against the caller's budget.
    try:
        import xbmcvfs
    except Exception:
        return True
    cap = 3.0 if budget is None else max(0.0, min(3.0, budget))
    for root in ('special://home/addons/', 'special://xbmc/addons/'):
        path = root + POV_ADDON_ID + '/addon.xml'
        # translate-then-exists, the same order the rest of this add-on uses
        # (af3_home_patcher._exists), so one convention covers all of it.
        ok = _probe_path(lambda: xbmcvfs.exists(xbmcvfs.translatePath(path)),
                         timeout=cap)
        if ok is None:
            # No answer -- either it raised or it did not come back. Where
            # _exists reads that as "no file", this reads it as "no idea", and
            # the safe reading of no idea is to keep guarding.
            return True
        if ok:
            return True
    return False


def _probe_path(fn, timeout=3.0):
    """Run a filesystem check that is not allowed to hang. None = no answer.

    `except Exception` covers a call that FAILS. It does nothing for a call
    that never returns, and stat() against a dead NFS or SMB mount is exactly
    that -- a Kodi freeze class in its own right, and reachable here because a
    user can point special://home at a share to run several boxes off one
    config. This function is called from inside wait_until_settled's polling
    loop, whose entire contract is a hard bound on how long the service is
    allowed not to start, so a hang here would quietly void that bound.

    ONE PROBE THREAD, EVER. join() bounds how long the CALLER waits; it cannot
    cancel a thread stuck in a C-level syscall, and nothing in Python can. The
    first version started a fresh one per attempt, so against a mount that
    never answers, a single wait leaked three permanently-blocked threads and
    the count climbed for the rest of the session -- in the module written to
    stop Kodi becoming unstable. If the last probe never came back, the disk is
    still not answering: say so from the thread we already have, and start no
    more. Two callers racing here can each start one before either records it,
    so the true bound is "one per concurrent guard site", not one full stop --
    a handful, once, instead of a count that climbs all session. Not worth a
    lock for a value whose only wrong answer is "probe again in a moment".
    """
    global _probe_thread
    box = {}

    def run():
        try:
            box['v'] = bool(fn())
        except Exception:
            box['v'] = None

    try:
        import threading
        # LOCKED, because "read the handle, then set it" is two steps with
        # thread construction in between. Two callers could both find nothing
        # in flight, both start one, and the faster one's handle land LAST --
        # leaving the slow one running untracked, so the next caller starts
        # yet another against the same dead mount. Measured at about one
        # racing pair in twenty-five, which is not rare on a box where the
        # tile-reload worker and a settings click overlap.
        with _probe_lock:
            if _probe_thread is not None and _probe_thread.is_alive():
                return None
            t = threading.Thread(target=run)
            t.daemon = True  # a stuck stat must not keep Kodi's process alive
            _probe_thread = t
            t.start()
        # Joined OUTSIDE the lock: a probe that never returns must not also
        # block everyone else at the door. They look, see it alive, and get
        # their "no answer" immediately.
        t.join(timeout)
    except Exception:
        return None
    return box.get('v')


def is_cycling():
    """True while POV is installed but cannot be constructed.

    With no Kodi at all there is nothing to guard, and answering "cycling"
    would make every guard in the build block on a machine where none of this
    applies. Absence of Kodi is not a POV cycle, and neither is absence of POV.
    """
    if xbmc is None:
        return False
    if _armed or _cycling:
        return True
    if _is_resolvable():
        # Seen working -> any leftover cycle record is stale. Cleared here
        # because this is the one function every guard calls, so the record
        # cannot outlive the outage it describes by more than a moment.
        _forget_record_if_pov_works()
        return False
    return _is_installed()


def wait_until_settled(timeout=30, alien_timeout=None):
    """Block until POV can be constructed again. True when it is safe to go on.

    NO LATCH. An earlier version remembered "I gave up on POV" for the life of
    the process, to avoid paying a wait for someone who does not have POV. It
    was a single fuse in front of every guarded reload in the build, and
    ordinary things tripped it: one JSON-RPC hiccup while Kodi was busy, or a
    user taking half a minute over a settings toggle. Once tripped it never
    reset, so a later, genuine cycle went completely unguarded -- reproduced,
    with a real ReloadSkin firing against unresolvable POV and the AF3 rebuild
    marked done so it never retried. A guard that silently turns itself off for
    the rest of a session, while logging that it made a deliberate safe choice,
    is worse than no guard at all.

    What replaces it costs nothing and forgets nothing: POV that is not on disk
    is not cycling, so the user who does not have it never waits, on this call
    or any later one, without a flag being kept anywhere.

    THESE NUMBERS ARE A MAIN-THREAD BUDGET, NOT A PATIENCE SETTING. Three of
    the four call sites are steps in _run_build_startup_repairs(), which the
    service runs INLINE on its main thread in build mode, and they do not share
    a budget -- two of them firing in one pass costs the sum. So this is not
    "how late the reload is", it is how long the subtitle service does not
    start, doubled. Measured with both gated on the same skin: 60.9s at a flat
    30s each.

    Hence a cycle WE know about is waited out generously (timeout: it is a real
    outage, it ends, and reloading afterwards is the whole point), while POV
    that is merely unusable and nobody here started (switched off by hand, a
    broken install, another process mid-cycle) gets alien_timeout -- long
    enough for the wizard's cross-process cycle, which is a second and a half
    of downtime plus the construction lag, and short enough that the case that
    NEVER clears costs 10s a site instead of 30. That last one is not
    hypothetical and not one-off: a user who leaves POV switched off pays it on
    every boot where a guarded site has work to do.

    NEITHER BOUND EVER REPORTS SAFE. Running out of patience is not evidence
    that POV came back, and saying so is how the guard would fail open. Every
    caller treats False as "not now": it logs, leaves its work undone and
    unstamped, and the next service run tries again.
    """
    if xbmc is None:
        return True
    # A CLOCK, NOT A COUNT OF SLEEPS. Adding 0.5 per iteration only measures
    # the waiting; it charges nothing for the WORK in each iteration, and the
    # work here includes a disk probe that is allowed to take seconds when a
    # mount is dead. Counted that way, a 10s budget took a minute of real time
    # to run out -- the bound was being kept in units nobody experiences.
    # Monotonic, so a clock adjustment mid-wait cannot extend or void it.
    import time
    # The alien budget is a CAP on the caller's number, never an override of
    # it. Someone who asks for two seconds means two seconds; letting an
    # unrequested ten win would make the argument advisory, which is how the
    # last dead-default finding happened.
    alien = min(timeout, 10) if alien_timeout is None else alien_timeout
    started = time.monotonic()
    ours_before = None
    while True:
        ours = bool(_armed or _cycling)
        if not ours:
            if _is_resolvable():
                return True
            # Hand the probe what is LEFT of this call's budget, so a slow disk
            # cannot push the answer past the bound the caller asked for.
            left = (timeout if ours else alien) - (time.monotonic() - started)
            if not _is_installed(budget=left):
                # Kodi has no such add-on. Nothing to wait for, now or ever.
                return True
        if ours_before is not None and ours != ours_before:
            # The question changed, so the budget does. A caller that spent
            # nine seconds on somebody else's outage and then finds OUR cycle
            # starting should get the cycle's budget, not one second of it.
            # Only on a CHANGE, though: resetting on the first pass too would
            # throw away whatever that pass already spent, and what it spends
            # is the disk probe -- the single most expensive thing in here.
            started = time.monotonic()
        ours_before = ours
        waited = time.monotonic() - started
        if waited >= (timeout if ours else alien):
            _log('POV unresolvable after {0:.0f}s ({1}); telling the caller to '
                 'defer to its next run'.format(
                     waited, 'our cycle' if ours else 'not ours'),
                 level='WARNING')
            return False
        try:
            if xbmc.Monitor().waitForAbort(0.5):
                return False
        except Exception:
            return False


def note_patched():
    global _pending
    _pending = True


def reload_if_patched():
    """Cycle if something was patched this run -- or if one is still owed.

    The second half is what makes the long wait safe. A cycle that never got
    to run leaves a record, and this is the question that reads it: without
    that, a start where every patch is already on disk writes nothing, arms
    nothing, and the owed cycle is lost for good.
    """
    if _pending:
        return request_reload()
    if not cycle_owed():
        return False
    # A DEBT TO SOMETHING THAT IS GONE IS NOT A DEBT. If POV has been
    # uninstalled since the record was written, clearing it here is what stops
    # a background thread waiting three minutes for it on every boot, forever.
    if _is_installed() is False:
        _mark_owed(False, applied=False)
        _log('a cycle was owed but POV is gone; forgetting it', level='INFO')
        return False
    return request_reload()


def _log(msg, level='INFO'):
    if kodi_utils is None:
        return
    try:
        kodi_utils.log('pov_reload: ' + msg, level=level)
    except Exception:
        pass


def leaving_the_profile():
    """Kodi 22: whether somebody is leaving the profile right now. An add-on that is switched in that moment stops Kodi for
    ever: Kodi has locked its profiles, waits for us and then wants its add-ons, while the switch has locked the add-ons
    and asks for the profile. Whoever is refused leaves its record on the disk, and the next start switches on what is
    off. (Kodi 21 asks the services to stop before it locks anything.)"""
    try:
        if int((xbmc.getInfoLabel('System.BuildVersion') or '21').split('.')[0]) < 22:
            return False
        monitor = xbmc.Monitor()
        if not monitor.abortRequested():
            xbmc.getCondVisibility('true')      # answered only when Kodi's main thread is back at its pictures
        return monitor.abortRequested()
    except Exception:
        return False


def _set_enabled(enabled):
    if xbmc is None or leaving_the_profile():
        return False
    payload = json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
        'params': {'addonid': POV_ADDON_ID, 'enabled': bool(enabled)},
    })
    try:
        reply = xbmc.executeJSONRPC(payload) or ''
    except Exception:
        return False
    # A POSITIVE TEST, NOT THE ABSENCE OF A NEGATIVE. This read
    # `'"error"' not in (reply or '')`, which calls an EMPTY reply a success --
    # and since the caller now acts on this answer (a False return means "do
    # not claim the cycle"), a silent empty reply would let _run_cycle believe
    # it switched POV off when it never did, find POV perfectly resolvable a
    # moment later, and clear the owed debt for a cycle that did not happen.
    # Kodi answers a successful Addons.SetAddonEnabled with a "result" member,
    # so require it.
    return '"result"' in reply and '"error"' not in reply


def _is_enabled():
    if xbmc is None:
        return None
    payload = json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddonDetails',
        'params': {'addonid': POV_ADDON_ID, 'properties': ['enabled']},
    })
    try:
        data = json.loads(xbmc.executeJSONRPC(payload) or '{}')
        addon = (data.get('result') or {}).get('addon') or {}
        return bool(addon.get('enabled')) if 'enabled' in addon else None
    except Exception:
        return None



def request_reload():
    global _cycled, _armed
    if _cycled or xbmc is None:
        return False
    _cycled = True
    _armed = True
    # WRITTEN BEFORE THE THREAD STARTS, so a Kodi that dies one second later
    # still leaves the debt behind. Cleared only by a cycle that ran.
    #
    # CARRYING THE COUNT FORWARD, which the first version of the escalation
    # did not: this runs at every start, BEFORE the thread that would call
    # _note_owed_attempt, and a bare _mark_owed(True) defaults attempts to 0.
    # So every boot reset the tally to zero before anything could add to it,
    # the count never got past 1, and _OWED_SHOUT_AFTER was unreachable -- a
    # review drove six simulated boots through the real chain and watched the
    # warning never fire. The whole feature was dead on arrival.
    _mark_owed(True, attempts=_owed_attempts())
    try:
        import threading
        threading.Thread(target=_deferred_cycle, daemon=True).start()
        return True
    except Exception as e:
        _armed = False
        _log('could not start reload thread: {0}'.format(e), level='WARNING')
        return False


def _dialog_up():
    """Is any modal dialog on screen right now?

    Asked as a separate function because the answer must be the SAME in the
    polling loop and in the last-second re-check before the disable -- there
    are two seconds between them, and a scrape can start in two seconds.

    Both conditions, not one. HasVisibleModalDialog covers a dialog that is on
    screen; HasActiveModalDialog covers one that is taking input. They are
    usually the same dialog and occasionally are not, and either one means the
    user has something in front of them.

    Raises nothing: an unreadable screen answers True here, which is the
    cautious direction -- it costs a deferral, never a cycle into somebody's
    source list.
    """
    if xbmc is None:
        return True
    try:
        return bool(xbmc.getCondVisibility('System.HasVisibleModalDialog')
                    or xbmc.getCondVisibility('System.HasActiveModalDialog'))
    except Exception:
        return True


def _wait_until_idle(timeout=180):
    """Wait for the home screen to have SETTLED, not merely appeared.

    Four conditions, and the last two are the ones the old version lacked:
    the home is up, nothing is playing, the focused container is not mid-
    update, and the user has not pressed anything for a few seconds. All four
    have to hold continuously for _SETTLE_SECONDS, and the service has to be
    at least _MIN_AGE_SECONDS old -- the first widget pass is the thing being
    waited out and it happens once, at the beginning.

    Returns False at the cap. It used to return True there -- see the comment
    at the bottom for the field log that settled it. The debt on disk is what
    makes giving up safe: the patch waits for the next start instead of
    landing on top of whatever the user is doing right now.
    """
    try:
        monitor = xbmc.Monitor()
    except Exception:
        return False
    if monitor.waitForAbort(8):
        return False
    waited, quiet_for = 8, 0
    while waited < timeout:
        try:
            quiet = (xbmc.getCondVisibility('Window.IsVisible(home)')
                     and not xbmc.getCondVisibility('Player.HasMedia')
                     and not xbmc.getCondVisibility('Container.IsUpdating')
                     # A DIALOG ON TOP IS NOT AN IDLE SCREEN, and the first
                     # four conditions cannot see one. Every window POV puts
                     # up while it works -- its scrape progress and its source
                     # list -- is an xbmcgui.WindowXMLDialog, which FLOATS
                     # over whatever is beneath it. Start a title from a home
                     # widget and home stays visible, nothing is playing, no
                     # container is updating, and a user reading a list of
                     # sources is not pressing anything: all four say "idle"
                     # while POV is mid-scrape with a dialog in front of the
                     # user's face.
                     #
                     # Two logs, one on each route into it:
                     #
                     #   21:16:06  sources_results.xml   (the list is up)
                     #   21:16:11  cycled POV
                     #   21:16:12  restored home focus -> control 2000
                     #
                     #   21:41:44  progress_media.xml    (a scrape starts)
                     #   21:41:51  home never settled in 180s; cycling anyway
                     #   21:41:52  cycled POV
                     #
                     # The first took POV away from a user choosing a source
                     # and then yanked his focus back to the home screen. The
                     # second killed a scrape seven seconds in, and that is
                     # the scrape he reported as "no results, and there are
                     # definitely results". Both were reported as POV being
                     # slow and unreliable; both were us.
                     and not _dialog_up()
                     and xbmc.getGlobalIdleTime() >= 3)
        except Exception:
            # NOT quiet. A screen we cannot read is not a screen we know is
            # safe to take POV away from, and the old body's equivalent line
            # guessed the other way. Guessing 'quiet' here would re-open the
            # exact race this function was rewritten to close, on precisely
            # the devices too confused to answer. The cap still applies, so
            # the cycle happens either way -- just later, which is the
            # direction that cannot break anything.
            quiet = False
        quiet_for = quiet_for + 2 if quiet else 0
        if (quiet_for >= _SETTLE_SECONDS
                and time.time() - _IMPORTED_AT >= _MIN_AGE_SECONDS):
            # HOW CLOSE THIS RAN, when it was close. The floor is a heuristic
            # fitted to one field trace, and nothing tells us whether a slower
            # box needed more -- a near-miss looks exactly like a comfortable
            # win in the log. Anything past half the budget is worth a line,
            # because the next report of empty widgets should be able to say
            # whether the floor was the problem.
            if waited > timeout // 2:
                _log('home took {0}s to settle, of a {1}s budget'.format(
                    waited, timeout), level='WARNING')
            return True
        if monitor.waitForAbort(2):
            return False
        waited += 2
    # WE DO NOT CYCLE ANYWAY. This used to, on the reasoning that never
    # cycling means the patch never lands -- which was true until the owed
    # record existed. It does now: not cycling here costs the patch one
    # session, and the next start picks the debt up.
    #
    # A field log settled it on the first device that reached the cap. An
    # NVIDIA Shield, three minutes of a user browsing without pause, so the
    # screen was never quiet for twenty seconds together -- and then:
    #
    #     19:56:29.507  home never settled in 180s; cycling anyway
    #     19:56:30.672  Unable to find plugin plugin.video.pov
    #     19:56:30.673  GetDirectory - Error getting plugin://...Disney+...
    #     19:56:31.037  cycled POV -- resolvable=True
    #
    # He pressed a tile 1.2 seconds into the window and Kodi dropped him in
    # the bare Videos root, because it could not resolve the add-on the tile
    # points at. The cap did not protect anyone; it just moved the damage to
    # the one moment the user was certainly watching.
    #
    # 'Never quiet' is a property of a SESSION, not of a device -- it means
    # somebody was using it. The next start has its own chance, and most
    # starts settle in the first minute.
    _log('home never settled in {0}s; NOT cycling this session -- the debt '
         'is recorded and the next start will'.format(timeout),
         level='WARNING')
    return False


def _capture_home_focus():
    # Best-effort snapshot of the focused home control + its item position.
    # Disabling/enabling POV rebuilds every POV-backed home widget/tile, which
    # otherwise dumps the user back on the FIRST tile; we restore this afterward.
    try:
        if not xbmc.getCondVisibility('Window.IsVisible(home)'):
            return None
        cid = (xbmc.getInfoLabel('System.CurrentControlId') or '').strip()
        if not cid or cid == '0':
            return None
        # Use CurrentItem (1-based ABSOLUTE index), not Position. Position is the
        # on-screen SLOT, which on Estuary's home fixedlist (focusposition=0) is
        # pinned to "0" regardless of the selected tile -- so restoring by
        # Position always snapped focus back to the first tile. SetFocus expects
        # a 0-based absolute index, so convert CurrentItem (1-based) to 0-based.
        cur = (xbmc.getInfoLabel('Container(%s).CurrentItem' % cid) or '').strip()
        pos = str(int(cur) - 1) if cur.isdigit() and int(cur) > 0 else ''
        return (cid, pos)
    except Exception:
        return None


def _restore_home_focus(saved):
    """Put focus back, and REPORT whether the container refilled.

    The return value is the only evidence available that the cycle's own
    widget rebuild survived. It is best-effort on purpose: the captured
    container is whichever one had focus, which on the home screen is usually
    the menu rather than a widget, so False is strong evidence of trouble and
    True is weak evidence of health. The repair it gates is cheap and the
    waiting in _wait_until_idle is the actual fix; this is the second line.
    """
    if not saved or xbmc is None:
        return None
    cid, pos = saved
    refilled = False
    try:
        monitor = xbmc.Monitor()
        # Wait (bounded) for home + that container to repopulate after the cycle.
        for _ in range(20):
            if monitor.waitForAbort(0.5):
                return None
            if not xbmc.getCondVisibility('Window.IsVisible(home)'):
                continue
            n = (xbmc.getInfoLabel('Container(%s).NumItems' % cid) or '').strip()
            if n and n != '0':
                refilled = True
                break
        # Restore by ABSOLUTE index so it round-trips on Estuary's home
        # fixedlist (where the on-screen slot is pinned) as well as regular
        # lists/panels on FENtastic.
        cmd = ('SetFocus(%s,%s,absolute)' % (cid, pos)) if pos else ('SetFocus(%s)' % cid)
        xbmc.executebuiltin(cmd)
        _log('restored home focus -> control %s item %s' % (cid, pos),
             level='INFO')
    except Exception:
        return None
    return refilled


def _repair_home_widgets(saved):
    """One skin reload, for the case the widgets rebuilt into a dead add-on.

    THE REBUILD IS TRIGGERED BY THE DISABLE, not by the enable -- which is why
    a widget that asked POV for content during the window stays empty for the
    rest of the session and a user has to clear the cache to get it back. This
    runs only when the captured container came back EMPTY, and only after POV
    is resolvable again.

    That last condition is not a detail. This file's own history records a
    skin reload fired 0.6 s INTO the window: the home screen rebuilt, every
    POV widget raised Unknown addon id, and POV's service had to be killed for
    not stopping. Same operation, opposite outcome, decided entirely by when.
    """
    if xbmc is None:
        return False
    try:
        if not _is_resolvable():
            _log('widgets look empty but POV is not resolvable; not reloading',
                 level='WARNING')
            return False
        _log('home widgets did not come back; reloading the skin once',
             level='WARNING')
        xbmc.executebuiltin('ReloadSkin()')
        monitor = xbmc.Monitor()
        for _ in range(20):
            if monitor.waitForAbort(0.5):
                return False
            if xbmc.getCondVisibility('Window.IsVisible(home)'):
                break
        _restore_home_focus(saved)
        return True
    except Exception as e:
        _log('widget repair failed: {0}'.format(e), level='WARNING')
        return False


def _deferred_cycle():
    # ONE try/finally around the whole body, not one per stage. The flags are
    # cleared on every exit -- returns, exceptions, and the gaps BETWEEN the
    # stages alike. An earlier shape cleared _armed in each branch that could
    # return, which is correct for the branches it lists and silently wrong for
    # anything raised outside them: the flag stays raised, is_cycling() answers
    # "yes" forever, and every guarded skin reload in the session is deferred
    # for a cycle that already ended. Bounded waits kept that from being fatal;
    # it still meant no reload ever ran again.
    global _cycling, _armed
    try:
        _run_cycle()
    finally:
        _cycling = False
        _armed = False


def _run_cycle():
    global _cycling
    if not _wait_until_idle():
        # Abort, or a screen that never settled. Either way the cycle did not
        # run, so the owed record stays and the next start tries again.
        #
        # A LINE EITHER WAY. _wait_until_idle speaks for itself at the cap but
        # not when Kodi is shutting down, and this function used to log for
        # both. A cycle that silently did not happen is the thing hardest to
        # diagnose from a user's log, which is the whole reason the near-miss
        # telemetry above exists.
        _note_owed_attempt('cycle deferred (Kodi is closing, or the screen '
                           'never settled)')
        return
    try:
        if xbmc.getCondVisibility('Player.HasMedia'):
            _note_owed_attempt('media playing; skipping POV cycle')
            return
    except Exception:
        pass
    # ASKED AGAIN, HERE. The loop's last look was up to two seconds ago, and
    # two seconds is long enough for somebody to press a title and start a
    # scrape. The whole cost of being wrong is one deferred cycle.
    if _dialog_up():
        _note_owed_attempt('a dialog is on screen; skipping POV cycle')
        return
    saved_focus = _capture_home_focus()
    try:
        # Raised BEFORE the disable and lowered only once POV can be
        # constructed again, so the flag always covers the whole unresolvable
        # window rather than part of it.
        _cycling = True
        # RECORDED BEFORE THE DISABLE, exactly like the wizard's _cycle_addon,
        # so that a process killed in the next second and a half leaves
        # evidence that POV is off because of us. Without it the startup heal
        # cannot tell our interrupted cycle from a user who switched POV off,
        # and it used to guess -- always healing, which quietly reversed a
        # setting the user had chosen.
        # NO RECORD, NO DISABLE -- the wizard's _cycle_addon says this in as
        # many words and refuses for the same reason. The record is the ONLY
        # thing that brings POV back if this process dies in the next second
        # and a half; disabling without it risks POV stuck off forever with
        # nothing pointing at why. Skipping costs a stale interpreter until the
        # next restart, which is just the old behaviour.
        if not _mark_cycle_pending(True):
            _log('could not record the cycle; not disabling POV',
                 level='WARNING')
            return
        # THE RETURN VALUE IS READ NOW. It used to be discarded, and that is
        # the one way this function could clear the debt without having done
        # anything: if Addons.SetAddonEnabled never lands -- the RPC errors,
        # xbmc raises, the method is refused -- POV is never taken down, so
        # its interpreter never tears down and never re-imports the patch. And
        # then _is_resolvable() below answers True on the very first try,
        # because POV was up the whole time. ok=True, "cycled POV --
        # resolvable=True" in the log, debt paid, patch not applied. Every
        # sign of success and none of the substance.
        if not _set_enabled(False):
            _log('POV would not switch off (the request was refused); not '
                 'claiming a cycle -- the debt stays and the next start '
                 'tries again', level='WARNING')
            return
        try:
            xbmc.sleep(1500)
        except Exception:
            pass
        _set_enabled(True)
        # Never leave POV disabled: verify it came back, retry a few times.
        # THE TEST IS RESOLVABILITY, NOT THE ENABLED FLAG. The flag flips
        # immediately; the add-on stays unusable for a moment after, and
        # reporting success on the flag is what let the rest of the service
        # carry on into that moment.
        ok = False
        for _ in range(12):
            if _is_resolvable():
                ok = True
                break
            if _is_enabled() is not True:
                _set_enabled(True)
            try:
                xbmc.sleep(500)
            except Exception:
                pass
        _log('cycled POV (re-import patched sources); resolvable={0}'.format(ok),
             level='INFO')
        if ok:
            # CLEARED ONLY ON PROOF. The record is what tells the next start to
            # switch POV back on, so it comes off the disk only once POV has
            # actually been constructed -- not when the enable call returned,
            # which it does whether or not the enable took.
            _mark_cycle_pending(False)
            # The debt is paid: POV has re-imported. Every other exit from
            # this function -- aborted, playback, POV never came back, Kodi
            # killed mid-wait -- leaves it standing, and the next start picks
            # it up.
            _mark_owed(False)
        else:
            _set_enabled(True)
            _log('POV did not come back; the cycle record stays so the next '
                 'start switches it on', level='WARNING')
        if _restore_home_focus(saved_focus) is False:
            _repair_home_widgets(saved_focus)
    except Exception as e:
        _log('cycle failed: {0}'.format(e), level='WARNING')
        try:
            _set_enabled(True)
            if _is_resolvable():
                _mark_cycle_pending(False)
        except Exception:
            pass
