# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
# SRT parsing + chunking. Kept minimal -- we only need to split a
# file into translatable chunks of N entries and merge the model's
# response back into one document.
#
# An SRT entry block looks like:
#   1
#   00:01:22,082 --> 00:01:22,584
#   Hey, turtle.
#   <blank line>
#
# The model returns the same block shape with the text translated;
# we re-stitch the blocks back into a single SRT body.

import os
import re

BLOCK_SEPARATOR = re.compile(r'\r?\n\r?\n')

# Hearing-impaired annotations. Two flavours:
#  - whole-line annotations like "[breathing heavily]" or "(music
#    swells)" -- we want to drop the whole text line
#  - inline annotations like "Hello! [chuckles] How are you?" --
#    we want to drop just the bracketed part
# Brackets we recognise: [] {} () and unicode equivalents that
# show up in some sources.
_BRACKET_RE = re.compile(
    r'[\[\(\{][^\[\]\(\){}]*?[\]\)\}]'
)
# Also strip ALL-CAPS speaker prefixes like "MABEL: ..." that are
# common in HI subs but redundant for translation.
_SPEAKER_RE = re.compile(
    r'^[A-Z][A-Z0-9 \'\.\-]{1,30}:\s*'
)
# Same ALL-CAPS Latin speaker prefix, matched per-LINE (MULTILINE) with an
# optional leading dialogue dash preserved. Used to strip a prefix the model
# LEAKED into its Hebrew output. It can only ever match an English "NAME:" at a
# line start -- an index line (digits), a timecode line (digits), a Hebrew line,
# and a blank line can none of them match -- so it's applied to the whole text
# without classifying lines, preserving every newline exactly.
_LEAKED_SPEAKER_RE = re.compile(
    r'(?m)^(?P<pre>[ \t]*(?:-[ \t]+)?)[A-Z][A-Z0-9 \'\.\-]{1,30}:[ \t]*'
)
# Same ALL-CAPS speaker tag, but Hebrew-GATED: strip it only when the rest of
# that line contains a Hebrew character -- i.e. the model translated the line
# to Hebrew and merely LEAKED the tag. Used on the shipped Hebrew OUTPUT so a
# line the model deliberately left in English (an on-screen caption / news
# chyron / URL like "WARNING: ...", "PART 2: THE RETURN", "HTTP://...") is
# NEVER corrupted -- those have no Hebrew after the colon, so they don't match.
# An optional leading inline wrapper (<i>/<b>/<font ...>) the tag can hide
# behind is allowed and preserved (kept in the 'pre' group). The [^>\n]{1,40}
# tag body is bounded and '>'-free, so there is no catastrophic backtracking.
_LEAKED_SPEAKER_RE_HE = re.compile(
    r'(?m)^(?P<pre>[ \t]*(?:<[^>\n]{1,40}>[ \t]*)?(?:-[ \t]+)?)'
    r'[A-Z][A-Z0-9 \'\.\-]{1,30}:[ \t]*'
    r'(?=[^\n]*[֐-׿])'
)
# A line that is nothing but dialogue dashes / whitespace. What is left of
# "- (door creaking)" once the bracketed cue is gone.
_DASH_ONLY_RE = re.compile(r'^[-‐-―\s]+$')
# Hebrew combining points + cantillation. U+05BE (MAQAF), U+05C0 (PASEQ),
# U+05C3 (SOF PASUQ), U+05C6 (NUN HAFUKHA), U+05F3/U+05F4 (geresh, gershayim)
# are punctuation, not points, and are deliberately NOT in this class.
_NIQQUD_RE = re.compile('[' + ''.join(
    chr(c) for c in list(range(0x0591, 0x05BE))
    + [0x05BD, 0x05BF, 0x05C1, 0x05C2, 0x05C4, 0x05C5, 0x05C7]) + ']')
_INDEX_RE = re.compile(r'^\d+$')
_TIMECODE_RE = re.compile(
    r'^\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3}\s*-->\s*'
    r'\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3}'
)


# Hebrew letter range for RTL post-processing.
_HEB_LETTER = r'֐-׿'
# Punctuation that goes at the end of a Hebrew sentence but the AI
# sometimes outputs at the start.
_TRAILING_PUNCT_CHARS = '.,;:!?…'

# Match a Hebrew text line that has a misplaced punctuation prefix.
# Supports several common wrappers / decorations we need to ignore:
#   - leading dialogue dash: "- " (single dash + space)
#   - leading HTML tags (italic, bold, color, etc.): "<i>", "<b>"
#   - trailing HTML close tags: "</i>"
# The captured groups let us rebuild the line with the punct moved
# to its correct position while preserving the wrappers around it.
_LEADING_PUNCT_RE = re.compile(
    r'^(?P<dash>-\s+)?'                                 # optional "- " dialogue marker
    r'(?P<open_tags_a>(?:<[a-zA-Z!][^>]*>)*)'           # opening tags BEFORE the punct
    r'(?P<leading>[' + _TRAILING_PUNCT_CHARS + r']+)\s*'  # the misplaced punct
    r'(?P<open_tags_b>(?:<[a-zA-Z!][^>]*>)*)'           # opening tags AFTER the punct
                                                         # (covers ".<i>text</i>")
    r'(?P<rest>[' + _HEB_LETTER + r'][^\n]*?)'          # Hebrew body (non-greedy)
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'        # zero or more closing tags
)
# A second physical-RTL shape seen in human Hebrew subtitle archives puts a
# sentence mark *and its closing quote/bracket* at the byte start.  For
# example, the logical second line of a quotation ``...אלן",`` is stored as
# ``,"...אלן``.  _LEADING_PUNCT_RE intentionally does not accept the quote
# between the mark and the first Hebrew letter, so handle this stronger and
# unambiguous signature separately.  The closer run is reversed when returned
# to logical order: `,"` -> `",`, `.)` -> `).`.
_LEADING_PUNCT_CLOSER_RE = re.compile(
    r'^(?P<dash>-\s+)?'
    r'(?P<open_tags_a>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<leading>[' + _TRAILING_PUNCT_CHARS + r']+)'
    r'(?P<closers>["\'\u05f3\u05f4\u2019\u201d\)\]\}\u00bb]+)\s*'
    r'(?P<open_tags_b>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<rest>[' + _HEB_LETTER + r'][^\n]*?)'
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'
)
# Detect a pure ellipsis (".." or "..." or more) -- legitimate
# continuation marker, don't move it.
_ELLIPSIS_RE = re.compile(r'^(?:\.{2,}|…+)$')


# Invisible BiDi / direction-control / BOM characters that Gemini
# (and other LLMs) sometimes insert at the START of a Hebrew line.
# When they're there, my leading-punct regex misses the punct that
# follows them, so the line never gets corrected. We strip these
# before checking, then drop them entirely from the output (they're
# noise for SRT rendering -- Kodi handles RTL via the text content
# alone).
_INVISIBLE_BIDI = (
    '‎'  # LRM
    '‏'  # RLM
    '‪'  # LRE
    '‫'  # RLE
    '‬'  # PDF
    '‭'  # LRO
    '‮'  # RLO
    '⁦'  # LRI
    '⁧'  # RLI
    '⁨'  # FSI
    '⁩'  # PDI
    '﻿'  # BOM / ZWNBSP
)

# Explicit RTL embedding controls used by the 'rtl_base' rtl_punct_mode (see
# fix_rtl_punctuation). RLE forces a right-to-left BASE direction for the wrapped
# run regardless of the renderer's paragraph base; PDF ends it. Both are in
# _INVISIBLE_BIDI above, so the wrap is idempotent (a re-run strips them first).
_RLE = '‫'   # RIGHT-TO-LEFT EMBEDDING
_PDF = '‬'   # POP DIRECTIONAL FORMATTING


def _fix_one_text_line(line, move_ellipsis=False):
    """Apply the RTL punctuation correction to a single text line
    (not an index or timecode line). Returns the corrected line."""
    stripped = line.strip()
    # Strip any leading invisible BiDi / BOM characters that would
    # otherwise hide the punct from our regex.
    while stripped and stripped[0] in _INVISIBLE_BIDI:
        stripped = stripped[1:]
    # Also strip from the end -- Gemini occasionally appends them too.
    while stripped and stripped[-1] in _INVISIBLE_BIDI:
        stripped = stripped[:-1]
    if not stripped:
        return line
    paired = _LEADING_PUNCT_CLOSER_RE.match(stripped)
    if paired:
        dash = paired.group('dash') or ''
        open_tags = ((paired.group('open_tags_a') or '')
                     + (paired.group('open_tags_b') or ''))
        leading = paired.group('leading') or ''
        closers = paired.group('closers') or ''
        rest = paired.group('rest') or ''
        close_tags = paired.group('close_tags') or ''
        if not rest:
            return stripped if stripped != line.strip() else line
        # ``..."שלום`` can be a perfectly logical continuation that opens a
        # quotation.  Like a bare leading ellipsis, the paired form is
        # ambiguous and may move only after another signature has identified
        # the whole file as physical-order legacy text.
        if _ELLIPSIS_RE.match(leading) and not move_ellipsis:
            return stripped if stripped != line.strip() else line
        # The whole neutral suffix was written in visual order at the start;
        # restore its logical character order at the end.  If the body already
        # ends in the same closer, do not manufacture a duplicate quote or
        # bracket; only the displaced sentence mark still needs to move.
        logical_closers = closers[::-1]
        suffix = (leading if rest.endswith(logical_closers)
                  else logical_closers + leading)
        if rest.endswith(suffix):
            suffix = ''
        return dash + open_tags + rest + suffix + close_tags

    m = _LEADING_PUNCT_RE.match(stripped)
    if not m:
        # No leading punct -- but if we stripped invisible chars,
        # the rewritten stripped line is itself cleaner. Return it
        # so the invisible noise doesn't survive.
        if stripped != line.strip():
            return stripped
        return line
    dash       = m.group('dash')        or ''
    # Tags from EITHER side of the punct -- merge so the punct
    # ends up inside the tag wrap regardless of where Gemini put
    # the tag relative to the punct.
    open_tags  = (m.group('open_tags_a') or '') + \
                 (m.group('open_tags_b') or '')
    leading    = m.group('leading')
    rest       = m.group('rest')        or ''
    close_tags = m.group('close_tags')  or ''
    # Leave legitimate leading ellipses alone in normal text. A caller that
    # KNOWS this file was rewritten by the old built-in engine can opt into the
    # inverse operation: that engine moved a logical trailing ellipsis to this
    # physical leading position before rtl_base ever saw the line.
    if _ELLIPSIS_RE.match(leading) and not move_ellipsis:
        return stripped if stripped != line.strip() else line
    if not rest:
        return stripped if stripped != line.strip() else line
    # If the rest already ends with punctuation, the leading one is
    # redundant -- drop it instead of moving (which would double up).
    if rest[-1] in _TRAILING_PUNCT_CHARS:
        return dash + open_tags + rest + close_tags
    # Otherwise move leading punct to the end, INSIDE any closing
    # tag (so "<i>.לעזאזל</i>" becomes "<i>לעזאזל.</i>", not
    # "<i>לעזאזל</i>.").
    return dash + open_tags + rest + leading + close_tags


# --- encoding repair: SDH music glyphs mangled by a legacy cp1255 mis-decode ---
# A downloaded UTF-8 subtitle whose only non-ASCII char is a music note (e.g.
# U+266A, bytes E2 99 AA) was historically re-decoded as cp1255 by
# subs_engine.extract_sub.convert_to_utf (now fixed at the root), turning
# E2 99 AA into a 3-char garble ('gimel' + 'trademark' + 'multiplication').
# That garble was translated-through and cached/shared to the community pool,
# so we ALSO repair it on READ -- every cache/pool hit runs fix_rtl_punctuation
# -- which fixes entries already in the pool for everyone who downloads them,
# with no re-upload. An SDH music note is a standalone glyph at a line/word
# boundary, never a real word's final letter, so the replacement is anchored to
# a non-Hebrew-letter left boundary (below): it repairs the genuine garble but
# refuses to eat the trailing 'gimel' of a word that merely happens to be
# followed by stacked trademark-style symbols (e.g. "...gimel + TM + (R)").
_MOJIBAKE_MUSIC = {
    'ג™×': '♪',    # gimel ™ ×   -> eighth note
    'ג™«': '♫',    # gimel ™ «   -> beamed eighth notes
    'ג™¬': '♬',    # gimel ™ ¬   -> beamed sixteenth notes
    'ג™©': '♩',    # gimel ™ ©   -> quarter note
    'ג™­': '♭',    # gimel ™ soft-hyphen -> flat
    'ג™®': '♮',    # gimel ™ ®   -> natural
    'ג™¯': '♯',    # gimel ™ ¯   -> sharp
}
_MOJIBAKE_PREFIX = 'ג™'      # gimel + trademark: the shared 2-char signature
# Match a mojibake note ONLY when its leading gimel (U+05D2) is not glued to a
# real Hebrew word -- negative lookbehind on the Hebrew letter block
# U+05D0-U+05EA. The tail class is the exact 3rd char of each of the 7 keys:
# multiplication / << / not-sign / copyright / soft-hyphen / registered / macron.
_MOJIBAKE_RE = re.compile(
    '(?<![א-ת])ג™[×«¬©­®¯]')


def repair_music_mojibake(text):
    """Restore SDH music glyphs mangled to a 'gimel-trademark-x' style garble by
    a legacy cp1255 mis-decode of a UTF-8 source. Surgical: only the exact
    mojibake sequences are replaced, and only at a non-Hebrew-letter left
    boundary, so genuine Hebrew text (even a gimel-final word followed by a
    trademark sign) is never altered. Idempotent. Never raises."""
    try:
        if _MOJIBAKE_PREFIX not in text:   # cheap fast-out; every key has it
            return text
        return _MOJIBAKE_RE.sub(lambda m: _MOJIBAKE_MUSIC[m.group(0)], text)
    except Exception:
        return text


def fix_rtl_punctuation(text, mode=None, legacy_engine=False):
    """Normalize RTL punctuation placement in a Hebrew SRT body.

    `mode` controls the direction of the correction. Pulled from
    the addon's `rtl_punct_mode` setting if not explicitly passed:
      'rtl_base' (default) -- wrap each Hebrew line in an explicit
                             RTL embedding (RLE..PDF) so the
                             renderer gives it a right-to-left BASE
                             direction. Its own BiDi then places
                             embedded LTR runs (numbers, English
                             names, quoted English), parentheses
                             AND end punctuation correctly -- the
                             root-cause fix for setups whose base
                             direction defaults to LTR. Became the
                             default in v0.2.416 after on-device
                             verification; falls back gracefully to
                             logical order if a renderer ignores the
                             marks.
      'reverse'           -- move END-of-sentence punct from line
                             END to line START only. The prior
                             default (through v0.2.415): a lighter
                             fix that corrects the sentence period
                             but not embedded numbers / English /
                             parentheses. Kept for renderers that do
                             not honour the RTL-base marks.
      'legacy'            -- the inverse: move leading punct to
                             the logical end. Was the default in
                             v0.2.0-v0.2.6 under the (wrong)
                             assumption that Kodi reorders. Kept
                             around in case any setup actually
                             does reorder correctly.
      'off'               -- no processing.

    `legacy_engine` is deliberately narrow compatibility metadata for Hebrew
    files previously passed through the vendored sources engine. That engine
    physically moved trailing ellipses to the start and leading dialogue dashes
    to the end. True reverses those shapes before applying rtl_base; 'auto'
    enables it only when another unambiguous legacy-engine signature exists in
    the same file. Normal AI/local text must leave it False, so a genuine
    authored leading ellipsis remains untouched.

    Idempotent. Skips index + timecode lines. Preserves trailing
    newline so a benign re-run doesn't flag the file as changed."""
    if not text:
        return text
    # Encoding repair runs first and independent of RTL mode (even 'off'): a
    # legacy cp1255 mis-decode turned SDH music notes into 'ג™×'-style garble
    # that reached the cache/pool; restore it on every read.
    text = repair_music_mojibake(text)
    if mode is None:
        try:
            from . import kodi_utils
            mode = (kodi_utils.get_setting('rtl_punct_mode', 'rtl_base')
                    or 'rtl_base').lower()
        except Exception:
            mode = 'rtl_base'
    # 'auto' was the v0.2.7 name for what is now 'legacy'. Map for
    # backwards compatibility with users who manually selected it.
    if mode == 'auto':
        mode = 'legacy'
    if mode == 'off':
        return text
    if legacy_engine == 'auto':
        legacy_engine = _looks_like_legacy_engine_text(text)
    else:
        legacy_engine = bool(legacy_engine)
    trailing_nl = '\n' if text.endswith(('\n', '\r')) else ''
    out_lines = []
    cue_hebrew = False   # did an earlier text line of THIS cue carry Hebrew?
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or _INDEX_RE.match(stripped) or \
                _TIMECODE_RE.match(stripped):
            out_lines.append(line)
            cue_hebrew = False   # blank / index / timecode = cue boundary
            continue
        if _HEB_LETTER_RE.search(stripped):
            cue_hebrew = True
        if mode == 'legacy':
            out_lines.append(_fix_one_text_line(line))
        elif mode == 'rtl_base':
            out_lines.append(_wrap_rtl_base_line(
                line, cue_hebrew=cue_hebrew,
                legacy_engine=legacy_engine))
        else:
            # 'reverse' (default) or anything unrecognised
            out_lines.append(_reverse_fix_one_text_line(line, cue_hebrew=cue_hebrew))
    return '\n'.join(out_lines) + trailing_nl


# A dialogue dash with or without its space ("-להתראות.", as the model writes
# it, also before a quote or an ellipsis): the bare one was taken for part of
# the sentence, and only the period moved -- ".-להתראות", the dash beside the
# period on screen (field report, update 756).
_DIALOGUE_DASH = (r'-(?:\s+|(?=[' + _HEB_LETTER
                  + r'<"\'\u05f4\u201c\u201d]|\.\.|\u2026))')
# Match a Hebrew text line that has punctuation at the END (the
# "normal" Hebrew sentence shape). Used by the reverse-mode fix to
# move that punct to the START of the line.
_TRAILING_PUNCT_RE = re.compile(
    r'^(?P<dash>' + _DIALOGUE_DASH + r')?'
    r'(?P<open_tags>(?:<[a-zA-Z!][^>]*>)*)'
    # ... or inside the line's opening tag ("<i>-להתראות.</i>")
    r'(?P<dash2>' + _DIALOGUE_DASH + r')?'
    r'(?P<rest>(?=[^\n]*[' + _HEB_LETTER + r'])[^\n]*?[^'
    + _TRAILING_PUNCT_CHARS + r'\s])'
    r'(?P<trailing>[' + _TRAILING_PUNCT_CHARS + r']+)'
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'
)
# That ".-להתראות" as cached and pooled files still carry it (field report,
# update 756): the sentence mark in front, the bare dash after it.
_DISPLACED_BARE_DASH_RE = re.compile(
    r'^(?P<open_tags>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<leading>[' + _TRAILING_PUNCT_CHARS + r']+)-'
    r'(?P<inner_tags>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<rest>(?:["\'\u05f4\u201c\u201d]|\.\.+|\u2026)?['
    + _HEB_LETTER + r'][^\n]*?)'
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'
)
_REVERSE_DASHED_LEADING_PUNCT_RE = re.compile(
    r'^(?P<dash>-\s+)'
    r'(?P<open_tags>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<leading>[' + _TRAILING_PUNCT_CHARS + r']+)'
    r'(?P<rest>(?=[^\n]*[' + _HEB_LETTER + r'])[^\n]*?[^'
    + _TRAILING_PUNCT_CHARS + r'\s])'
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'
)


# A line that carries a Hebrew letter (used to tell a Hebrew-cue continuation
# line from a genuinely standalone Latin line).
_HEB_LETTER_RE = re.compile('[' + _HEB_LETTER + ']')
# End-of-line sentence punctuation with NO Hebrew-in-line requirement. Only used
# for the Latin-continuation case below (guarded by cue_hebrew), so it never
# touches a standalone Latin line. Mirrors _TRAILING_PUNCT_RE's dash + open/close
# tag groups (minus the Hebrew lookahead) so a dialogue dash is relocated to the
# line end and the moved punct stays INSIDE an italic/tag pair, exactly like the
# Hebrew-line path does -- not scrambled in front of the dash or tag.
_LATIN_TAIL_PUNCT_RE = re.compile(
    r'^(?P<dash>-\s+)?'
    r'(?P<open_tags>(?:<[a-zA-Z!][^>]*>)*)'
    r'(?P<pre>.*?[^' + _TRAILING_PUNCT_CHARS + r'\s])'
    r'(?P<trailing>[' + _TRAILING_PUNCT_CHARS + r']+)'
    r'(?P<close_tags>(?:</[a-zA-Z][^>]*>)*)\s*$'
)


def _reverse_dash_suffix(dash):
    return ' -' if dash else ''


def _reverse_fix_one_text_line(line, cue_hebrew=False):
    """Move END-of-line punctuation to the START. Used by the
    'reverse' rtl_punct_mode for Kodi setups whose subtitle
    renderer doesn't BiDi-reorder Hebrew lines and shows source
    text in physical L-to-R order.

    `cue_hebrew` is True when an EARLIER line of the same cue carried Hebrew.
    It only enables the Latin-continuation case below (a sentence-ending punct
    that wrapped onto a Latin-only line of a Hebrew cue, e.g. a username
    'Modelbehavior36.' on its own line); it never affects a standalone Latin
    line (cue_hebrew stays False there)."""
    stripped = line.strip()
    while stripped and stripped[0] in _INVISIBLE_BIDI:
        stripped = stripped[1:]
    while stripped and stripped[-1] in _INVISIBLE_BIDI:
        stripped = stripped[:-1]
    if not stripped:
        return line
    displaced = _DISPLACED_BARE_DASH_RE.match(stripped)
    if displaced:
        # the mark goes inside the tag, as this fix puts it for "-<i>X.</i>"
        return (displaced.group('open_tags') + displaced.group('inner_tags')
                + displaced.group('leading') + displaced.group('rest')
                + displaced.group('close_tags') + ' -')
    dashed_leading = _REVERSE_DASHED_LEADING_PUNCT_RE.match(stripped)
    if dashed_leading:
        open_tags = dashed_leading.group('open_tags') or ''
        leading = dashed_leading.group('leading')
        rest = dashed_leading.group('rest') or ''
        close_tags = dashed_leading.group('close_tags') or ''
        if rest:
            return open_tags + leading + rest + close_tags + ' -'
    m = _TRAILING_PUNCT_RE.match(stripped)
    if not m:
        # Latin-continuation: the Hebrew cue's sentence-ending punct wrapped
        # onto a line that is itself Latin-only, so the Hebrew-requiring match
        # above skipped it. Move that trailing punct to the line start the same
        # way -- ONLY inside a Hebrew cue (cue_hebrew) and only when the line has
        # no Hebrew of its own, so a genuinely standalone Latin line is untouched.
        if cue_hebrew and not _HEB_LETTER_RE.search(stripped):
            lm = _LATIN_TAIL_PUNCT_RE.match(stripped)
            if lm:
                lat_dash = lm.group('dash') or ''
                lat_open = lm.group('open_tags') or ''
                pre = lm.group('pre') or ''
                lat_trailing = lm.group('trailing')
                lat_close = lm.group('close_tags') or ''
                if pre and pre[0] not in _TRAILING_PUNCT_CHARS:
                    # Move the punct to the start, INSIDE any tag pair, and send a
                    # dialogue dash to the end -- same shape as the Hebrew path.
                    return lat_open + lat_trailing + pre + lat_close + \
                        _reverse_dash_suffix(lat_dash)
        if stripped != line.strip():
            return stripped
        return line
    dash       = m.group('dash') or m.group('dash2') or ''
    open_tags  = m.group('open_tags')  or ''
    rest       = m.group('rest')       or ''
    trailing   = m.group('trailing')
    close_tags = m.group('close_tags') or ''
    if not rest:
        return stripped if stripped != line.strip() else line
    # If a leading punct is already present too, don't double up:
    # the trailing one is redundant, drop it. Detection: rest
    # itself starts with punct (after the optional dash/tag prefix).
    if rest[0] in _TRAILING_PUNCT_CHARS:
        return open_tags + rest + close_tags + _reverse_dash_suffix(dash)
    return open_tags + trailing + rest + close_tags + \
        _reverse_dash_suffix(dash)


# A Latin-only line that is provably SAFE to wrap in RTL base: a single
# username / handle shaped token -- ASCII letter-first, alphanumeric runs joined
# by single hyphens, ending in exactly ONE sentence-punct char ('Modelbehavior36.',
# 'cutie-patotie87.', 'X-Ray.', 'john-doe99!'). Fuzzed at 50k tokens against a
# reference BiDi engine: wrapping this class reorders ONLY the trailing punct (to
# the RTL-correct left side) and NEVER the token body. Anything outside it -- a
# leading digit or symbol ('7-Eleven.' -> '.Eleven-7', '@handle.' -> '.handle@'),
# an internal symbol or dot, a multi-word line ('50 miles.' -> '.miles 50'), a
# double / edge hyphen, or a trailing symbol -- can have its segments swapped
# under the RTL embedding, so it is excluded and left LTR (unwrapped, unmodified).
# \Z (not $) so a stray trailing newline can never sneak a match, even if this
# helper is ever reused somewhere that doesn't pre-split lines.
_WRAPPABLE_LATIN_TAIL_RE = re.compile(
    r'^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*[' + _TRAILING_PUNCT_CHARS + r']\Z')


def _is_wrappable_latin_tail(s):
    """True for a username/handle-shaped Latin token that is the TAIL of a Hebrew
    sentence wrapped onto its own line (see _WRAPPABLE_LATIN_TAIL_RE). Wrapping it
    in RTL base moves ONLY its trailing period to the RTL-correct (left) side; the
    body is provably never reordered. Non-mutating (marks only). Never raises."""
    return bool(_WRAPPABLE_LATIN_TAIL_RE.match(s))


def _looks_like_legacy_engine_text(text):
    """Detect a file rewritten by subs_engine.engine's old punctuation fixer.

    A pure leading ellipsis is ambiguous, so it is never evidence by itself.
    A trailing *bare* dialogue dash after leading sentence punctuation is the
    engine's unique ``- sentence?`` -> ``? sentence-`` shape. A displaced single
    sentence mark is also strong file-level evidence: normal logical Hebrew
    puts it at the end. This lets old pool rows self-identify without a network
    refetch or mass re-upload, while new logical files keep genuine leading
    ellipses intact.
    """
    try:
        for line in (text or '').splitlines():
            st = line.strip()
            while st and st[0] in _INVISIBLE_BIDI:
                st = st[1:]
            while st and st[-1] in _INVISIBLE_BIDI:
                st = st[:-1]
            if not st or not _HEB_LETTER_RE.search(st):
                continue
            paired = _LEADING_PUNCT_CLOSER_RE.match(st)
            if (paired and not _ELLIPSIS_RE.match(
                    paired.group('leading') or '')):
                return True
            bare_body = st[:-1].rstrip() if st.endswith('-') \
                and not st.endswith(' -') else ''
            if bare_body and _LEADING_PUNCT_RE.match(bare_body):
                return True
            m = _LEADING_PUNCT_RE.match(st)
            if m and not _ELLIPSIS_RE.match(m.group('leading') or ''):
                return True
    except Exception:
        return False
    return False


def _rtl_inside_single_style_run(line):
    """Use a single libass shaping run for a Hebrew line with HTML styles.

    A style boundary can reset the bidi base, moving punctuation and even
    reordering separately styled Hebrew phrases. Expand a single styled text
    run over its surrounding dialogue/music ornaments. For mixed substantive
    runs, drop inline emphasis rather than display phrases in the wrong order.
    Visible text and its logical order are preserved; no words are reversed.
    """
    tag = r'(</?(?:i|b|u|font)(?:\s+[^<>]*)?>)'
    parts = re.split(tag, line, flags=re.I)
    if len(parts) == 1:
        return line
    texts = []
    for index in range(0, len(parts), 2):
        value = parts[index]
        if '<' in value or '>' in value:
            return line
        if re.search(r'[A-Za-z0-9\u0590-\u05ff]', value):
            texts.append(index)
    if not texts or not any(_HEB_LETTER_RE.search(parts[i]) for i in texts):
        return line
    # Previous cache repair may have put controls outside or inside styles.
    # Remove only embedding controls here; retain other intentional bidi marks.
    plain = ''.join(parts[::2]).replace(_RLE, '').replace(_PDF, '')
    if len(texts) != 1:
        return plain
    # Preserve only one nested style chain. Collecting sibling openings
    # and closings independently would manufacture crossed tags, e.g.
    # <i></i><b>text</b> -> <i><b>text</i></b>.
    stack = []
    saw_close = False
    for token in parts[1::2]:
        name = re.match(r'</?([a-z]+)', token, re.I).group(1).lower()
        if token.startswith('</'):
            saw_close = True
            if stack:
                if stack.pop() != name:
                    return plain
            # An unmatched close may finish a style from the preceding line.
        else:
            if saw_close:
                return plain
            stack.append(name)
    opens = ''.join(t for t in parts[1::2] if not t.startswith('</'))
    closes = ''.join(t for t in parts[1::2] if t.startswith('</'))
    return opens + _RLE + plain + _PDF + closes



def _wrap_rtl_base_line(line, cue_hebrew=False, legacy_engine=False):
    """Wrap a Hebrew text line in an explicit RTL embedding (RLE .. PDF) so the
    subtitle renderer treats it with a right-to-left BASE direction. Used by the
    'rtl_base' rtl_punct_mode.

    With a correct RTL base, the renderer's own BiDi places embedded LTR runs --
    numbers ('50'), usernames ('cutie-patotie87'), quoted English ('"Model
    behavior"') -- plus parentheses and end-of-sentence punctuation on the
    correct side, so NO manual surgery is needed. This is the root-cause fix for
    setups whose paragraph base defaults to LTR (which shoves that content to the
    wrong edge).

    A Hebrew line is wrapped. A Latin-only line is normally left LTR (an on-screen
    caption / URL stays as-is) -- EXCEPT a single-token username/handle that ends a
    Hebrew sentence on its own line (see _is_wrappable_latin_tail): when it sits
    inside a Hebrew cue (cue_hebrew) it is ALSO wrapped, so its trailing period
    lands on the RTL-correct side. The wrap is non-mutating (marks only), so a
    genuine '.NET' / '.exe' is never corrupted. Index / timecode / blank lines
    never reach here (the caller skips them).

    Crucially, the line is first NORMALIZED back to pristine LOGICAL order before
    wrapping. Cached and pool-shared SRT text was post-processed once already, by
    whatever rtl_punct_mode was active at WRITE time -- and 'reverse' (the
    long-standing default) MOVES end-of-sentence punct to the line START. RTL-base
    rendering needs that punct at its logical END, so we run the inverse
    ('legacy': move a leading sentence-punct back to the end, ellipsis-guarded)
    first. That makes the wrap correct for fresh, reverse-cached AND pool content
    alike -- pool items carry no mode metadata, so a puller must not assume the
    contributor used the same mode. Idempotent: edge BiDi marks (including a prior
    RLE/PDF) are stripped and the normalization converges, so a re-run is a no-op."""
    s = line
    while s and s[0] in _INVISIBLE_BIDI:
        s = s[1:]
    while s and s[-1] in _INVISIBLE_BIDI:
        s = s[:-1]
    if not s.strip():
        return line
    if not _HEB_LETTER_RE.search(s):
        # No Hebrew. A single-token username/handle ending a Hebrew sentence on its
        # own line ('Modelbehavior36.') is wrapped so BiDi moves its trailing period
        # to the RTL-correct side; everything else Latin stays LTR, UNMODIFIED. The
        # wrap is marks-only, so a genuine '.NET'/'.exe' can never be corrupted (and
        # is excluded anyway -- it starts with the punct). We do NOT try to "undo" a
        # possible reverse-mode move, because a leading '.' is indistinguishable
        # from a genuine one.
        if cue_hebrew and _is_wrappable_latin_tail(s):
            return _RLE + s + _PDF
        # Return the cleaned form only if we removed stray edge marks; else verbatim.
        return s if s != line else line
    # 'reverse' also relocates a leading dialogue dash "- " to a TRAILING " -"
    # suffix (and moves the sentence punct to the front) -- e.g. "- שלום?" was
    # cached as "?שלום -", and "- <i>שלום</i>." as "<i>.שלום</i> -". Move that dash
    # back to the front so the normalization below (which only recognizes a LEADING
    # dash) can restore the logical order, matching a fresh rtl_base render. The
    # gate uses _LEADING_PUNCT_RE (which skips a leading open-tag run before the
    # punct) so tag-wrapped cues match too; a genuine trailing interruption dash
    # ("שלום -", no leading punct) fails the match and is left untouched.
    st = s.strip()
    displaced = _DISPLACED_BARE_DASH_RE.match(st)
    if displaced:
        # ".-להתראות" from the old 'reverse' fix: the dash goes back in front
        # and the sentence mark to the end.
        s = (displaced.group('open_tags') + '-' + displaced.group('inner_tags')
             + displaced.group('rest') + displaced.group('leading')
             + displaced.group('close_tags'))
    elif st.endswith(' -') and _LEADING_PUNCT_RE.match(st[:-2].rstrip()):
        s = '- ' + st[:-2].rstrip()
    # The vendored engine used lstrip('-') and appended a BARE dash, producing
    # "? sentence-" (no separating space). Only undo it when the remaining line
    # starts with displaced punctuation; a genuine interruption "sentence-" has
    # no such prefix and is preserved.
    elif legacy_engine and st.endswith('-') and not st.endswith(' -') \
            and _LEADING_PUNCT_RE.match(st[:-1].rstrip()):
        s = '- ' + st[:-1].rstrip()
    # Undo any 'reverse'/'legacy' mutation baked into cached/pool text: move a
    # displaced leading sentence-punct back to the logical end. On pristine
    # (fresh AI) text this is a no-op -- Hebrew never authors a leading . , ; : ! ?
    normalized = _fix_one_text_line(s, move_ellipsis=legacy_engine)
    return _RLE + _rtl_inside_single_style_run(normalized) + _PDF


# --- entries the model welded together -------------------------------------
# Field report (0.2.495): one cue rendered its own Hebrew line AND the raw
# "286" + "00:15:51,284 --> 00:15:54,054" of the cue that should have come
# after it, all on screen at once. The next cue was fine.
#
# A blank line is the ONLY thing that separates SRT entries, so when the model
# omits one while copying a chunk back, two entries arrive as a single block --
# and every stage after this one then treats the second entry's index and
# timecode as TEXT belonging to the first. restore_block_timings hands the
# merged block the first source block's header back and leaves the rest of it
# alone; the reply looks exactly one entry short, which the caller tolerates
# (it accepts up to 15% loss without retrying); and the player draws the lot.
#
# Splitting them back apart is unambiguous, which is what makes this safe to do
# on every parse rather than behind a heuristic:
#   * a digits-only line whose next non-empty line is a timecode is an entry
#     header. A bare number DOES occur in real dialogue -- a year, a score, a
#     countdown -- but never with "00:00:00,000 --> 00:00:00,000" under it.
#   * a timecode line anywhere but at the head of a block is impossible as
#     dialogue on its own.
# A well-formed block holds exactly one timecode line and leaves here untouched,
# so this costs one scan and changes nothing for input that was already correct.
def _has_text_line(lines, lo, hi):
    """True when lines[lo:hi] would still say something on screen.

    A digits-only line counts as TEXT unless it is itself an entry header --
    that is, unless a timecode follows it. The first version treated every
    digits-only line as a header, which meant a cue whose only dialogue IS a
    number could never satisfy this test: asked whether entry 41 (text: "42")
    still had something to say, it answered no, so the cut stayed at the
    timecode and the NEXT entry's index line ("50") was left behind as a second
    line of dialogue that nobody ever wrote. Same disambiguation as the split
    itself uses, and for the same reason -- digits alone are ambiguous, digits
    followed by a timecode are not.
    """
    for j in range(lo, min(hi, len(lines))):
        s = lines[j].strip()
        if not s or _TIMECODE_RE.match(s):
            continue
        if _INDEX_RE.match(s):
            k = j + 1
            while k < len(lines) and not lines[k].strip():
                k += 1
            if k < len(lines) and _TIMECODE_RE.match(lines[k].strip()):
                continue          # a header, not something the viewer reads
        return True
    return False


def _split_welded_block(block):
    """Split a block that carries a LATER entry's header inside its text."""
    lines = block.split('\n')
    tc_at = [i for i, ln in enumerate(lines) if _TIMECODE_RE.match(ln.strip())]
    if len(tc_at) < 2:
        return [block]
    cuts, prev = [], 0
    for i in tc_at[1:]:
        # The index line belongs to the entry its timecode opens, so cut BEFORE
        # the index -- cutting between the two would strand the number as the
        # last line of the previous cue, which is the same defect one line
        # smaller.
        start = i
        if i and _INDEX_RE.match(lines[i - 1].strip()):
            # ...UNLESS taking that line leaves the entry we are closing with
            # no text at all. Then the digits are not the next entry's index,
            # they are this entry's ONLY line of dialogue -- a score, a house
            # number, an answer shouted back -- and cutting in front of them
            # DELETES them: the cue above loses its text and the cue below
            # swallows the number as its index, so the number never reaches the
            # screen at all. Leaving it where it is costs nothing, because the
            # block below gets its index restored from the source either way.
            # Silent deletion is a worse outcome than the weld we came to fix.
            if _has_text_line(lines, prev, i - 1):
                start = i - 1
        if start > prev:
            cuts.append(start)
            prev = start
    if not cuts:
        return [block]
    out, prev = [], 0
    for cut in cuts + [len(lines)]:
        part = '\n'.join(lines[prev:cut])
        if part.strip():
            # rstrip the CR too. Splitting a CRLF block mid-way leaves the last
            # line's '\r' with no '\n' behind it, which a block that came
            # straight from BLOCK_SEPARATOR never carries (the separator eats
            # it), and a caller that rejoins blocks without stripping would
            # carry that artefact into the file.
            out.append(part.strip('\r\n'))
        prev = cut
    return out or [block]


def parse_blocks(text):
    """Return a list of raw entry blocks (still strings). We don't
    bother with a structured parse since the model handles the
    timecodes verbatim -- if we round-trip strings unchanged for
    those, we minimise damage from accidental edits.

    A block that holds more than one entry's header (the model dropped the
    blank line between them) is split back apart first -- see above."""
    if not text:
        return []
    # Some SRTs start with a BOM. Strip it once.
    if text.startswith('﻿'):
        text = text[1:]
    text = text.strip()
    blocks = []
    for b in BLOCK_SEPARATOR.split(text):
        if b.strip():
            blocks.extend(_split_welded_block(b))
    return blocks


# --- Cue-timing integrity ---------------------------------------------------
# The translator hands Gemini whole SRT blocks -- INCLUDING their timecode lines
# -- and stitches the reply back verbatim. The only validation on the reply is an
# ENTRY COUNT check, so a single mistyped digit in a timestamp the model was only
# supposed to copy ships straight to the player. Field reports: one Hebrew line
# frozen on screen while the rest of the dialogue came and went underneath it,
# a DIFFERENT line each re-translation, and clearing the add-on cache did not
# help (a fresh translation just mistypes a different entry). A single hour digit
# is enough: 00:41:22 --> 01:41:24 is a 60-minute cue.
#
# Two defences, deliberately layered:
#   restore_block_timings() -- the real fix. The model is never trusted with
#     timing: each translated block gets the SOURCE block's index + timecode back.
#   clamp_cue_durations()   -- a backstop for what the pairing cannot cover
#     (entry counts that legitimately differ, and a pathological SOURCE cue).
#
# The backstop is deliberately CONSERVATIVE. It is not the primary fix, so it is
# tuned to never damage a correctly-authored subtitle, at the price of leaving a
# corrupt cue a few seconds too long. Real subtitles legitimately contain long
# holds (a 90s ending-credits card, a title card over a silent scene) and
# intentional overlap (a location sign displayed across several dialogue lines,
# ASS-converted dual-speaker tracks) -- an aggressive clamp silently mangles all
# of those, which is a worse outcome than the bug it is guarding against.
_MAX_CUE_MS = 180000       # 3 min: longer than any authored hold, far under an
#                            hour-digit slip. Absolute sanity bound.
_OVERLAP_GRACE_MS = 10000  # how far a cue may outlive the NEXT cue's start before
#                            it is treated as runaway. Covers dual-speaker
#                            overlap and a sign held over roughly one dialogue
#                            turn -- NOT a sign held across many turns, which is
#                            still clipped. Raising it protects more authoring at
#                            the cost of leaving a corrupt cue on screen longer.
_MIN_CUE_MS = 400
_DEFAULT_CUE_MS = 2000
_NEXT_SCAN_MAX = 200           # bound the search for the next later-starting cue
# INVARIANT: _OVERLAP_GRACE_MS and _MAX_CUE_MS must both exceed _MIN_CUE_MS.
# The ceiling is always start+_MAX_CUE_MS or start+_OVERLAP_GRACE_MS(+gap), so
# this is what guarantees the minimum-duration floor can never be pushed past
# the ceiling and re-create the overlap the ceiling exists to prevent.

_TIME_PAIR_RE = re.compile(
    r'^(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*'
    r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})(.*)$')


def _tc_ms(h, m, sec, ms):
    return h * 3600000 + m * 60000 + sec * 1000 + ms


def _fmt_tc(ms):
    if ms < 0:
        ms = 0
    h, rem = divmod(int(ms), 3600000)
    m, rem = divmod(rem, 60000)
    s, msec = divmod(rem, 1000)
    return '{0:02d}:{1:02d}:{2:02d},{3:03d}'.format(h, m, s, msec)


def _block_timecode_index(lines):
    """Index of the timecode line inside a block's lines, or -1."""
    for i, ln in enumerate(lines[:3]):
        if _TIMECODE_RE.match(ln.strip()):
            return i
    return -1


def _block_times(block):
    """(start_ms, end_ms, trailing) for a block, or None when it has no
    parsable timecode line."""
    for ln in block.split('\n')[:3]:
        m = _TIME_PAIR_RE.match(ln.strip())
        if m:
            g = [int(x) for x in m.groups()[:8]]
            return (_tc_ms(*g[:4]), _tc_ms(*g[4:]), m.group(9) or '')
    return None


def _block_start(block):
    t = _block_times(block)
    return None if t is None else t[0]


def _block_declared_index(block):
    """The numeric SRT index attached to a block, or None.

    A generated block may begin directly with a timecode after dropping its
    index. That is still parseable for by-start alignment, but it cannot provide
    the second independent anchor needed to repair a corrupted start time.
    """
    try:
        lines = block.split('\n')
        ti = _block_timecode_index(lines)
        if ti > 0 and lines[ti - 1].strip().isdigit():
            return int(lines[ti - 1].strip())
        return None
    except Exception:
        return None


def _rebuild_block(src_block, out_block):
    """out_block's text under src_block's index + timecode. None if either
    block isn't SRT-shaped (caller keeps the original)."""
    src_lines = src_block.split('\n')
    out_lines = out_block.split('\n')
    si = _block_timecode_index(src_lines)
    oi = _block_timecode_index(out_lines)
    if si < 0 or oi < 0:
        return None
    return '\n'.join(src_lines[:si + 1] + out_lines[oi + 1:])


def missing_blocks(src_blocks, out_blocks):
    """Source blocks the model's reply does NOT account for.

    Identity is the START TIMESTAMP, matched as a MULTISET, because that is the
    only field the model is asked to copy verbatim and the only one that
    survives a renumbered reply. Genuinely simultaneous dialogue (two entries at
    the same start) is handled by the multiset: two wanted and one returned
    leaves one missing.

    Counting alone -- "did we get back roughly as many entries as we asked
    for?" -- cannot see this. A reply that drops ten lines and invents ten
    others has the right count and the wrong content, and at an 85% yield
    threshold a chunk of 50 may quietly lose 7 lines and still be accepted.
    Fully fail-open: anything unparseable returns [] (caller keeps the reply)."""
    try:
        if not src_blocks:
            return []
        have = {}
        for b in out_blocks or ():
            st = _block_start(b)
            if st is not None:
                have[st] = have.get(st, 0) + 1
        out = []
        for b in src_blocks:
            st = _block_start(b)
            if st is None:
                continue
            if have.get(st, 0) > 0:
                have[st] -= 1
            else:
                out.append(b)
        return out
    except Exception:
        return []


def align_blocks(src_blocks, *candidate_lists):
    """Blocks drawn from `candidate_lists` to match `src_blocks` exactly: the
    same start timestamps, with the same MULTIPLICITY, in timeline order.
    Earlier lists win; a start is filled from later lists only while the source
    still calls for more at that start.

    Both halves of that rule are load-bearing, and getting either wrong loses
    subtitle content:

      * Multiplicity, not presence. Two source entries may legitimately share a
        start -- simultaneous dialogue -- and de-duplicating on start alone
        drops the second one PERMANENTLY. Not "left untranslated": gone from the
        subtitle. (Reproduced: a 3-entry chunk with two entries at one start
        came back with 2, while the caller's own bookkeeping reported success.)

      * Only what was asked for. A block whose start the model corrupted --
        a documented, already-observed failure of this model -- answers nothing
        that was requested. Adding it inserts a line at a fabricated time while
        the real slot is ALSO filled from the source, shipping the same dialogue
        twice. (Reproduced: 20 entries in, 21 out, one line at two timestamps.)

    Ordering matters downstream too: restore_block_timings pairs POSITIONALLY
    when the counts match, which only holds if the result is back in timeline
    order. The sort is stable, so entries sharing a start keep the order the
    candidates supplied them in. Fail-open: returns the first list on any
    problem."""
    try:
        wanted = {}
        for b in src_blocks or ():
            st = _block_start(b)
            if st is not None:
                wanted[st] = wanted.get(st, 0) + 1
        taken = {}
        keyed = []
        for lst in candidate_lists:
            for b in lst or ():
                st = _block_start(b)
                if st is None or taken.get(st, 0) >= wanted.get(st, 0):
                    continue
                taken[st] = taken.get(st, 0) + 1
                keyed.append((st, b))
        keyed.sort(key=lambda p: p[0])
        return [b for _st, b in keyed]
    except Exception:
        return list(candidate_lists[0]) if candidate_lists else []


def _repair_pinned_starts(src_blocks, out_blocks, fixed, ambiguous):
    """Give back the source timecode to a block whose START the model corrupted,
    but ONLY where its position is pinned by agreeing neighbours on both sides.

    `fixed` is the by-start repair pass's result (same length as out_blocks);
    blocks it already repaired are left exactly as they are. Fail-open: any
    surprise returns `fixed` untouched.

    The safety argument, in full, because the strictness is the whole point:
      * counts are equal and the declared SRT index still matches, so position i
        in the reply corresponds to source i UNLESS something shifted;
      * a shift (dropped or inserted entry) misaligns every block from the shift
        point onward, so a shifted block can never have an agreeing successor;
      * an adjacent transposition makes both members disagree, so neither has an
        agreeing neighbour on the swapped side;
      * therefore a block that disagrees while BOTH neighbours agree can only be
        an isolated mistyped timestamp, and src_blocks[i] is its source.
    A block at either end is pinned by its single existing neighbour, since there
    is no room on the other side for a block to have come from.
    """
    try:
        n = len(out_blocks)
        if n != len(src_blocks) or len(fixed) != n:
            return fixed
        agrees = []
        for i in range(n):
            ss, os_ = _block_start(src_blocks[i]), _block_start(out_blocks[i])
            agrees.append(ss is not None and os_ is not None and ss == os_)
        out = list(fixed)
        for i in range(n):
            if agrees[i]:
                continue
            if fixed[i] is not out_blocks[i]:
                continue          # the by-start pass already identified it
            src_start = _block_start(src_blocks[i])
            if src_start is None or src_start in ambiguous:
                continue
            # One agreeing neighbour alone cannot distinguish a mistyped start
            # from an invented final block that replaced a missing cue. The SRT
            # index is an independent anchor the model was also asked to copy;
            # without an exact match, keep the output unpaired and let the
            # caller restore the missing source slot instead.
            if (_block_declared_index(src_blocks[i]) is None
                    or _block_declared_index(src_blocks[i])
                    != _block_declared_index(out_blocks[i])):
                continue
            # None means "no neighbour on that side", which happens only at the
            # ends -- and an end has no room on the far side for a block to have
            # come from, so it is pinned by its one existing neighbour. (Both
            # None means n == 1, where equal counts pin the single block on
            # their own.)
            left = agrees[i - 1] if i > 0 else None
            right = agrees[i + 1] if i + 1 < n else None
            if left is False or right is False:
                continue          # a neighbour disagrees -> a shift or a swap
            rebuilt = _rebuild_block(src_blocks[i], out_blocks[i])
            if rebuilt:
                out[i] = rebuilt
        return out
    except Exception:
        return fixed


def restore_block_timings(src_blocks, out_blocks):
    """Give every translated block its SOURCE index + timecode line back.

    The model is asked to copy timings verbatim; it usually does, and when it
    does this is a no-op. When it does not, this is the difference between a
    correct subtitle and one with a line welded to the screen.

    Pairing is positional, but positional pairing is VERIFIED before it is
    trusted: equal block counts are necessary and not sufficient (a stray blank
    line inside the model's reply can split one cue into two while another is
    dropped, keeping the count intact but shifting everything after it). Every
    pair's start timestamps must agree -- not most of them, ALL of them. A
    tolerance is tempting, since a corrupted START would then also be repairable,
    but any tolerance is a window a shift can hide in: transposing the last two
    entries of a 30-entry chunk disagrees on only 6.7% of blocks and would sail
    through a 10% gate, silently swapping two lines' text. A wrong line at the
    right time is a worse defect than a right line at a wrong time, so the strict
    rule wins and a corrupted start is left to the clamp instead.

    When the counts differ, or any pair disagrees, each output block is instead
    matched to the source block with the SAME START. That covers the common
    "Gemini silently dropped an entry" case, which the caller accepts without
    retrying at up to 15% loss, and which a positional pass would otherwise
    mis-pair into corrupting every following cue.

    Blocks whose source start is AMBIGUOUS -- the same start appears more than
    once in the source, as genuinely simultaneous dialogue does -- are left
    untouched on both paths. Neither position nor start can tell such a pair
    apart, so repairing them means guessing, and a wrong guess swaps two lines
    while doing nothing beats leaving the model's own self-consistent timing.

    Fully fail-open: any surprise returns the input unchanged.
    """
    try:
        if not out_blocks or not src_blocks:
            return out_blocks
        by_start = {}
        for i, src in enumerate(src_blocks):
            st = _block_start(src)
            if st is not None:
                by_start.setdefault(st, []).append(i)
        ambiguous = set(st for st, idxs in by_start.items() if len(idxs) > 1)
        if len(src_blocks) == len(out_blocks):
            pairs = list(zip(src_blocks, out_blocks))
            comparable = agree = 0
            for src, out in pairs:
                ss, os_ = _block_start(src), _block_start(out)
                if ss is None or os_ is None:
                    continue
                comparable += 1
                if ss == os_:
                    agree += 1
            if comparable and agree == comparable:
                return [out if _block_start(src) in ambiguous
                        else (_rebuild_block(src, out) or out)
                        for src, out in pairs]
        # Counts differ, or a pair disagreed: repair only what can be identified
        # positively.
        used = set()
        fixed = []
        for out in out_blocks:
            st = _block_start(out)
            idxs = by_start.get(st) if st is not None and st not in ambiguous else None
            pick = None
            if idxs:
                for i in idxs:
                    if i not in used:
                        pick = i
                        break
            if pick is None:
                fixed.append(out)
                continue
            used.add(pick)
            fixed.append(_rebuild_block(src_blocks[pick], out) or out)
        # A block whose START the model corrupted matches nothing above, so it
        # kept the corrupted start -- and the clamp deliberately never moves a
        # start, so nothing downstream fixes it either. That is the "line appears
        # several cues early, then vanishes exactly when it is spoken" defect
        # (field report, 0.2.445): the END was repaired, the START never was.
        #
        # It IS recoverable, in the one case where position cannot be in doubt:
        # equal counts, and the block's IMMEDIATE NEIGHBOURS both agree with the
        # source positionally. A shift cannot hide there -- a shift misaligns
        # every block after it, so no shifted block has two agreeing neighbours.
        # Nor can an adjacent transposition, which makes BOTH members disagree.
        # Only an isolated mistyped timestamp fits, and for that one src_blocks[i]
        # is pinned on both sides. Anything less certain is still left alone.
        # (The equal-counts precondition is enforced inside, in one place.)
        return _repair_pinned_starts(src_blocks, out_blocks, fixed, ambiguous)
    except Exception:
        return out_blocks


def clamp_cue_durations(text, max_ms=None):
    """Bound every cue's END so one bad timestamp cannot pin a line on screen.

    Conservative by design (see the note above): a cue is shortened only when it
    outlives the next cue's start by more than _OVERLAP_GRACE_MS, or exceeds the
    absolute _MAX_CUE_MS sanity bound, or does not end after it starts. That
    leaves authored long holds and intentional overlap alone, while an hour-long
    cue -- the failure this exists for -- is still cut back to a few seconds.

    Starts are never touched: a line that appears early is a far smaller defect
    than a permanent one, and moving starts would desynchronise content that is
    otherwise fine.
    """
    try:
        if not text or '-->' not in text:
            return text
        limit = _MAX_CUE_MS if max_ms is None else max_ms
        blocks = parse_blocks(text)
        times = [_block_times(b) for b in blocks]
        # The next start strictly LATER than this cue's own start. A suffix
        # minimum cannot express that (the smallest following start may be
        # EARLIER than ours in an out-of-order file), so this is a forward scan
        # -- but a HARD-BOUNDED one. In a well-formed subtitle the answer is the
        # very next cue; the bound only matters for a degenerate file, which is
        # exactly where an unbounded rescan-per-cue would go quadratic. Past the
        # bound we simply decline to bound that cue by a neighbour and let the
        # absolute ceiling stand.
        n = len(blocks)
        next_later = [None] * n
        for i in range(n):
            ti = times[i]
            if ti is None:
                continue
            for j in range(i + 1, min(n, i + 1 + _NEXT_SCAN_MAX)):
                tj = times[j]
                if tj is not None and tj[0] > ti[0]:
                    next_later[i] = tj[0]
                    break
        out = []
        changed = 0
        for i, block in enumerate(blocks):
            t = times[i]
            if t is None:
                out.append(block)
                continue
            start, end, trail = t
            ceiling = start + limit
            nxt = next_later[i]
            if nxt is not None and nxt > start:
                ceiling = min(ceiling, nxt + _OVERLAP_GRACE_MS)
            new_end = end
            if new_end <= start:
                new_end = start + _DEFAULT_CUE_MS
            # Order matters: the minimum duration must never push the end back
            # past the ceiling, or the "cannot outlive the next cue" guarantee
            # is silently broken for rapid exchanges.
            new_end = min(max(new_end, start + _MIN_CUE_MS), ceiling)
            if new_end <= start:
                new_end = start + 1
            if new_end == end:
                out.append(block)
                continue
            changed += 1
            lines = block.split('\n')
            ti = _block_timecode_index(lines)
            if ti < 0:
                out.append(block)
                continue
            # Preserve the line's own EOL so a CRLF file stays a CRLF file.
            cr = '\r' if lines[ti].endswith('\r') else ''
            lines[ti] = '{0} --> {1}{2}{3}'.format(
                _fmt_tc(start), _fmt_tc(new_end), trail.rstrip('\r'), cr)
            out.append('\n'.join(lines))
        if not changed:
            return text
        return stitch_blocks(out)
    except Exception:
        return text


def chunk_blocks(blocks, per_chunk=250):
    """Yield groups of `per_chunk` blocks. Last group may be smaller."""
    if per_chunk < 1:
        per_chunk = 1
    for i in range(0, len(blocks), per_chunk):
        yield blocks[i:i + per_chunk]


def block_text_only(block):
    """Return just the dialogue text from a single SRT entry block,
    stripping the entry number and the timecode line. Returns ''
    if the block isn't shaped like SRT.

    Used by the cross-chunk context feature in translate.py: we
    feed the last N source-text lines of the previous chunk to the
    AI as "PREVIOUS DIALOGUE CONTEXT" so the model has the same
    conversational thread it would have had if everything ran in
    one giant chunk -- which catches the cross-chunk gender drift
    that the per-chunk-cast block alone can't prevent.
    """
    if not block:
        return ''
    lines = block.strip().split('\n')
    # First line: entry number. Second line: timecode arrow.
    # Everything from line 3 onward is the dialogue text.
    # We're tolerant: if the entry number is missing (some scrapers
    # emit unnumbered SRT) we accept and start at the timecode.
    start = 0
    if lines and lines[0].strip().isdigit():
        start = 1
    if start < len(lines) and '-->' in lines[start]:
        start += 1
    return '\n'.join(lines[start:]).strip()


def stitch_blocks(blocks):
    """Join blocks back into a single SRT body using CRLF blank lines
    between entries (standard SRT delimiter). Trailing newline so
    Kodi's parser is happy."""
    return '\r\n\r\n'.join(b.strip() for b in blocks) + '\r\n'


def count_entries(text):
    return len(parse_blocks(text))


# WebVTT class spans (<c.white><c.mono_sans>...</c.mono_sans></c.white>) that
# some Netflix rips carry into SRT. They style nothing Kodi renders, and they
# sit in front of the dialogue, where they hide the line's real start from the
# RTL punctuation fix -- measured: the period landed before the first word.
_VTT_CLASS_TAG = re.compile(r'</?c(?:\.[A-Za-z0-9_-]+)*\s*>', re.I)


def strip_vtt_class_tags(text):
    if not text or ('<c' not in text and '</c' not in text
                    and '<C' not in text and '</C' not in text):
        return text
    return _VTT_CLASS_TAG.sub('', text)


# A translator's working note written into the subtitle instead of kept to
# itself -- measured on a real episode: "(Walter speaking to Walter Jr., male
# addressee)" as a second line under the Hebrew. Only a line WITHOUT Hebrew
# that talks about speakers/addressees qualifies; dialogue never does.
_MODEL_NOTE = re.compile(
    r'^\s*[\(\[][^֐-׿]*\b(?:speaking\s+to|speaks\s+to|talking\s+to|'
    r'addressee|addressing|speaker|male|female|masculine|feminine|'
    r'translator|translation\s+note)\b[^֐-׿]*[\)\]]\s*$', re.I)


# ...or just the speaker's name in parentheses under the Hebrew line --
# measured: "(Skyler)" under the Hebrew "Skyler." where the source had
# only "Skyler.". Bracketed text in the source is removed before
# translation, so a Latin name in parentheses beside a Hebrew line is
# always the model's own.
_NAME_NOTE = re.compile(
    r"^\s*\(\s*[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,2}\s*\)\s*$")


def drop_model_notes(block):
    """Remove translator-note lines from one SRT block (keeps index/timecode,
    keeps at least one text line)."""
    lines = (block or '').split('\n')
    ti = _block_timecode_index(lines)
    if ti < 0:
        return block
    text = lines[ti + 1:]
    hebrew = any(_HAS_HEBREW_RE.search(l) for l in text)
    kept = [l for l in text if not (_MODEL_NOTE.match(l)
                                    or (hebrew and _NAME_NOTE.match(l)))]
    if not kept or len(kept) == len(text):
        return block
    return '\n'.join(lines[:ti + 1] + kept)


def merge_same_time_cues(text, max_lines=3):
    """Join consecutive entries that share one exact timecode into one cue.

    Netflix "cc" subtitles split every two-line caption into two entries with
    the same start and end. On screen they are one caption; to the model they
    are two numbered entries, and measured on a real episode it merged pairs
    of them, renumbered, and the stitched result lost 21 lines and doubled 5.
    One entry per caption, renumbered in order, is the shape the model keeps.
    A subtitle with no such pairs is returned byte-for-byte unchanged.
    """
    blocks = parse_blocks(text)
    if len(blocks) < 2:
        return text
    merged, changed = [], False
    prev_tc = None
    for block in blocks:
        lines = block.split('\n')
        ti = _block_timecode_index(lines)
        if ti < 0:
            merged.append([None, block])
            prev_tc = None
            continue
        tc = lines[ti].strip()
        body = [l for l in lines[ti + 1:] if l.strip()]
        if (merged and tc == prev_tc and merged[-1][0] is not None
                and len(merged[-1][2]) + len(body) <= max_lines):
            merged[-1][2].extend(body)
            changed = True
            continue
        merged.append([tc, None, body])
        prev_tc = tc
    if not changed:
        return text
    out = []
    for n, item in enumerate(merged, 1):
        if item[0] is None:
            lines = item[1].split('\n')
            ti = _block_timecode_index(lines)
            out.append('\n'.join([str(n)] + lines[max(ti, 0):] if ti >= 0
                                 else [str(n)] + lines[1:]))
        else:
            out.append('\n'.join([str(n), item[0]] + item[2]))
    return '\n\n'.join(out) + '\n'


def looks_hebrew(text, min_alpha=120, min_ratio=0.5):
    """Rough sanity check that `text` is genuinely a Hebrew translation and not
    a failed / mostly-untranslated one. Among the alphabetic characters, Hebrew
    must dominate. If there's too little text to judge, returns True (never
    block on thin evidence). Used as a pool-upload quality gate."""
    heb = lat = 0
    for c in text or '':
        o = ord(c)
        if 0x0590 <= o <= 0x05FF:
            heb += 1
        elif ('a' <= c <= 'z') or ('A' <= c <= 'Z'):
            lat += 1
    alpha = heb + lat
    if alpha < min_alpha:
        return True
    return heb >= alpha * min_ratio


def untranslated_line_ratio(text, min_cues=10, min_len=8):
    """Fraction of substantial cues that look UNTRANSLATED -- i.e. they carry
    Latin letters but contain no Hebrew at all. Used as a pool-upload quality
    gate to catch a PARTIALLY-failed translation (whole chunks left in English)
    that `looks_hebrew` misses because the document is Hebrew overall.

    A cue with ANY Hebrew counts as translated (mixed Hebrew+English lines are
    fine). Only cues with real text (>= min_len letters) are weighed, so blank
    lines, '♪', numbers and short interjections don't skew it. Returns 0.0 when
    there are too few substantial cues to judge (never block on thin evidence)
    -- so a handful of legitimately-English lines (song lyrics, on-screen
    signs, 'FBI') can't trip the gate; only a large proportion does."""
    substantial = 0
    untranslated = 0
    for block in parse_blocks(text or ''):
        line = block_text_only(block)
        if not line:
            continue
        heb = lat = 0
        for c in line:
            o = ord(c)
            if 0x0590 <= o <= 0x05FF:
                heb += 1
            elif ('a' <= c <= 'z') or ('A' <= c <= 'Z'):
                lat += 1
        if (heb + lat) < min_len:
            continue  # too little text to judge this cue
        substantial += 1
        if heb == 0 and lat > 0:
            untranslated += 1
    if substantial < min_cues:
        return 0.0
    return untranslated / float(substantial)


def strip_hi_annotations(text, keep_speaker_prefixes=False):
    """Remove hearing-impaired noise from an SRT body.

    Drops bracketed sound cues like [breathing], (music playing),
    {chuckles}. If an entry's text was nothing but annotations, the
    whole entry is dropped (its timecode goes too -- there's literally
    no speech in that span, so an empty subtitle would be a visual gap
    with nothing useful).

    ALL-CAPS speaker prefixes like 'MABEL: ' are dropped by default, BUT
    kept when keep_speaker_prefixes=True. The AI translation path keeps
    them on purpose: the model matches the name against the TMDB cast
    block to pick the correct Hebrew gender per line (see prompt.py's
    SPEAKER-PREFIX HINT), then drops the tag from its own Hebrew output
    -- so stripping them here would throw away the best per-line gender
    signal. Any prefix the model fails to drop is removed from the OUTPUT
    by strip_leaked_speaker_prefix().

    Returns the cleaned SRT body. Block order and numbering are
    preserved for surviving entries (we keep the original index
    numbers so the model sees stable references).
    """
    if not text:
        return text
    out_blocks = []
    for block in parse_blocks(text):
        lines = block.split('\n')
        kept_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if _INDEX_RE.match(stripped):
                kept_lines.append(line)
                continue
            if _TIMECODE_RE.match(stripped):
                kept_lines.append(line)
                continue
            # text line -- strip bracketed sound cues. Speaker prefixes are
            # KEPT when keep_speaker_prefixes (the AI uses them for gender and
            # drops them from its output; see the docstring).
            cleaned = _BRACKET_RE.sub('', line)
            if not keep_speaker_prefixes:
                cleaned = _SPEAKER_RE.sub('', cleaned)
            # collapse whitespace runs that the strips may have
            # left behind
            cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip()
            # A line that was ONLY a sound cue behind a dialogue dash
            # ("- (door creaking)") reduces to a bare "-". That dash belongs
            # to the line we just removed, so keeping it ships a visible "-"
            # cue -- 76 of them in one reported file, and the model dutifully
            # copies each one into the Hebrew. Drop the residue, but ONLY when
            # the strip is what emptied the line, so a dash a source
            # deliberately wrote on its own is left exactly as it was.
            if cleaned != line.strip() and _DASH_ONLY_RE.match(cleaned):
                cleaned = ''
            if cleaned:
                kept_lines.append(cleaned)
        # only keep the block if there's actual dialogue text left
        # (more than just the index + timecode)
        text_lines = [ln for ln in kept_lines
                      if ln.strip() and not _INDEX_RE.match(ln.strip())
                      and not _TIMECODE_RE.match(ln.strip())]
        if text_lines and len(kept_lines) >= 3:
            out_blocks.append('\n'.join(kept_lines))
    return '\r\n\r\n'.join(out_blocks) + '\r\n' if out_blocks else ''


def strip_leaked_speaker_prefix(text, hebrew_only=False):
    """Remove any ALL-CAPS Latin speaker prefix (e.g. 'MABEL: ', '- DR. SMITH: ')
    that LEAKED into a line. The prompt tells the model to use such a prefix for
    gender then drop it, but model compliance isn't perfect. Index/timecode/blank
    lines can never match (the pattern needs a leading A-Z Latin run), and the
    exact line/newline structure is preserved (no entries dropped, cue timing
    intact). A leading dialogue dash is kept. Never raises into the caller.

    hebrew_only=True (use on the shipped Hebrew OUTPUT) strips the tag ONLY when
    the rest of that line contains a Hebrew character, so a line the model
    deliberately left in English -- a caption/chyron/URL like 'WARNING: ...' or
    'HTTP://...' -- is never corrupted. The default (un-gated) strips any leading
    ALL-CAPS 'NAME:' and is used on transient ENGLISH placeholders (the interim
    first-chunk fallback, the progressive stitch) and on the pre-Google source,
    matching the historical source-side speaker-prefix stripping."""
    if not text:
        return text
    try:
        rx = _LEAKED_SPEAKER_RE_HE if hebrew_only else _LEAKED_SPEAKER_RE
        return rx.sub(lambda m: m.group('pre'), text)
    except Exception:
        return text


# --- the speaker tag the model TRANSLATED instead of dropping ----------------
# strip_leaked_speaker_prefix covers the tag the model COPIED ("IAN: לא, לא.").
# It cannot see the far more common outcome, because that pattern needs an
# ALL-CAPS LATIN name: the model translates the tag along with the line, and
# "IAN: No, no." comes back as "איאן: לא, לא.". Measured on a file a user
# reported: 60 leaked tags, every one of them Hebrew, zero Latin -- the Latin
# stripper works, the model just rarely gives it anything to do.
#
# Stripping a "word:" prefix from Hebrew on its own evidence would be reckless:
# real dialogue says "תראה: אני לא יודע" and "האמת: לא אכפת לי". So this is
# ANCHORED TO THE SOURCE. An entry's Hebrew may lose a prefix only when the
# SAME entry's source carried an ALL-CAPS speaker tag, and never more of them
# than the source had. Genuine dialogue has no ALL-CAPS tag in the source, so
# it can never match, whatever it does with colons.
# The leading run allows the invisible bidi controls fix_rtl_punctuation adds
# (RLE ... PDF), so this still works on a file that has already been through
# the RTL pass -- the live path runs before it, the repair paths do not.
_HE_TAG_RE = re.compile(
    u'^(?P<pre>[ \t' + _INVISIBLE_BIDI + u']*'
    u'(?:<[^>\n]{1,40}>[ \t]*)?(?:-[ \t]*)?)'
    u'[\u05d0-\u05ea][\u0590-\u05f4 \t\'"]{0,20}?'
    u'[ \t]*:[ \t]*(?=\\S)')
_HE_TAG_WORDS = 2

# Narration and interview subtitles tag the speaker in Title case instead
# ("Celeste: <i>Look at me.</i>", "- Stu:<i> Thing about...</i>" -- measured
# on Big Little Lies, where the model kept "Celeste:" or wrote "סלסט:").
# Title case is also ordinary dialogue ("Look: I don't know"), so such a tag
# is trusted only when the file itself marks it as a name: the tag opens an
# italic narration line, or the same tag opens three or more lines.
_TITLE_TAG_RE = re.compile(
    r"^(?P<name>[A-Z][a-z][A-Za-z'\-]*(?: [A-Z][a-z][A-Za-z'\-]*)?)[ \t]*:[ \t]*(?P<italic><i>)?")
_TITLE_TAG_STOP = frozenset((
    'Look', 'Listen', 'Note', 'Warning', 'Remember', 'Answer', 'Question',
    'Rule', 'Step', 'Lesson', 'Hint', 'Fact', 'Update', 'Okay', 'Well', 'So',
    'Yes', 'No', 'Hey', 'Oh', 'Now', 'Then', 'Example', 'Problem', 'Option',
    'Reason', 'Result', 'Chapter', 'Part', 'Level', 'Round', 'Day', 'Time',
    'Location', 'Subject', 'Breaking', 'News', 'Exhibit', 'Plan', 'Truth',
    'First', 'Second', 'Third', 'Last', 'Also', 'Plus', 'Previously', 'Next',
    'Translation', 'Caution', 'Attention', 'Danger', 'Admit', 'Face', 'Okay'))
_LATIN_TITLE_TAG_RE = re.compile(
    u'^(?P<pre>[ \t' + _INVISIBLE_BIDI + u']*'
    u'(?:<[^>\n]{1,40}>[ \t]*)?(?:-[ \t]*)?)'
    u"(?P<name>[A-Z][a-z][A-Za-z'\\-]*(?: [A-Z][a-z][A-Za-z'\\-]*)?)"
    u'[ \t]*:[ \t]*(?=\\S)')


def _title_tag_names(source_text):
    """The Title-case speaker names this source file itself vouches for."""
    seen, italic = {}, set()
    for line in (source_text or '').split('\n'):
        t = line.strip()
        if t.startswith('-'):
            t = t[1:].lstrip()
        m = _TITLE_TAG_RE.match(t)
        if not m or m.group('name') in _TITLE_TAG_STOP:
            continue
        seen[m.group('name')] = seen.get(m.group('name'), 0) + 1
        if m.group('italic'):
            italic.add(m.group('name'))
    return set(n for n, c in seen.items() if c >= 3 or n in italic)


def strip_hebrew_speaker_prefix(text, source_text):
    """Remove a speaker tag the model rendered in Hebrew ("איאן: לא, לא.").

    `source_text` is the SRT the translation was made from, and it is what
    licenses each removal (see the note above) -- without it nothing is
    touched. Line and newline structure is preserved exactly: only characters
    inside a line are removed, so no cue, line or timing can change. Never
    raises into the caller.
    """
    if not text or not source_text:
        return text
    try:
        # Per source entry: which TEXT-LINE POSITIONS carried an ALL-CAPS
        # speaker tag, and how many text lines that entry had. The positions
        # are what make this precise -- with them, a source entry whose first
        # line is "IAN: No." and whose second is "Look: I don't know." can
        # only ever license a removal on the FIRST Hebrew line.
        #
        # An index number that appears TWICE is dropped rather than merged.
        # The number is the only key there is, so two blocks sharing one would
        # share a licence, and the untagged one would spend the tagged one's.
        src_tags, seen = {}, set()
        names = _title_tag_names(source_text)
        for blk in parse_blocks(source_text):
            lines = blk.split('\n')
            if (len(lines) < 3 or not _INDEX_RE.match(lines[0].strip())
                    or not _TIMECODE_RE.match(lines[1].strip())):
                continue
            n = int(lines[0].strip())
            if n in seen:
                src_tags.pop(n, None)
                continue
            seen.add(n)
            at = set()
            for i, ln in enumerate(lines[2:]):
                s = ln.strip()
                if s.startswith('-'):
                    s = s[1:].lstrip()
                if _SPEAKER_RE.match(s):
                    at.add(i)
                else:
                    tm = _TITLE_TAG_RE.match(s)
                    if tm and tm.group('name') in names:
                        at.add(i)
            if at:
                src_tags[n] = (at, len(lines) - 2)
        if not src_tags:
            return text

        # Which lines of the TRANSLATION are really entry indices: a
        # digits-only line whose next non-empty line is a timecode. Without
        # that second condition a digits-only line of DIALOGUE -- a year, a
        # score, a countdown, and there are plenty in a 2,000-cue file --
        # reads as an entry boundary, and hands the rest of its cue the tag
        # licence belonging to whichever entry happens to share the number.
        lines_all = text.split('\n')
        idx_at, dup = {}, set()
        for i, line in enumerate(lines_all):
            s = line.strip()
            if not _INDEX_RE.match(s):
                continue
            j = i + 1
            while j < len(lines_all) and not lines_all[j].strip():
                j += 1
            if j < len(lines_all) and _TIMECODE_RE.match(lines_all[j].strip()):
                n = int(s)
                if n in idx_at.values():
                    dup.add(n)
                idx_at[i] = n

        # How many text lines each entry of the TRANSLATION has. Positions
        # only mean the same thing on both sides when these agree.
        he_count = {}
        cur, expect_tc = None, False
        for i, line in enumerate(lines_all):
            if i in idx_at:
                cur = idx_at[i]
                he_count[cur] = 0
                expect_tc = True
            elif not line.strip():
                continue
            elif expect_tc:
                expect_tc = False
            elif cur is not None:
                he_count[cur] += 1

        out = []
        tags_at, pos, licensed, expect_tc = set(), -1, False, False
        for i, line in enumerate(lines_all):
            cr = '\r' if line.endswith('\r') else ''
            body = line[:-1] if cr else line
            if i in idx_at:
                n = idx_at[i]
                tags_at, span = src_tags.get(n, (set(), 0))
                # POSITIONAL ONLY. When the two sides split the entry
                # differently -- the model merges two source lines into one
                # often enough -- position 0 of the Hebrew is not position 0
                # of the source, so nothing about the source's positions
                # applies and NOTHING is licensed. Counting instead ("at most
                # this many tags somewhere in the entry") is what would let a
                # merged cue's genuine "תראה:" be read as the tag the source
                # carried on its other line.
                licensed = (bool(tags_at) and n not in dup
                            and he_count.get(n) == span)
                pos = -1
                expect_tc = True
            elif not body.strip():
                pass
            elif expect_tc:
                expect_tc = False
            else:
                pos += 1
                if licensed and pos in tags_at and _HAS_HEBREW_RE.search(body):
                    m = _HE_TAG_RE.match(body)
                    if not m:
                        # the model copied the Title-case tag as it was
                        lm = _LATIN_TITLE_TAG_RE.match(body)
                        if lm and lm.group('name') in names:
                            m = lm
                    # a tag is a NAME, not a sentence: at most two words, and
                    # the line must still have Hebrew left once it is gone
                    # (otherwise the "tag" was the whole line, and removing it
                    # would empty a cue -- never allowed). Counted on the tag
                    # ALONE, with the dash and any bidi control excluded, so
                    # the limit means the same thing on every line shape.
                    tag = m.group(0)[len(m.group('pre')):] if m else ''
                    if m and len(tag.split(':')[0].split()) <= _HE_TAG_WORDS:
                        rest = body[m.end():]
                        if _HAS_HEBREW_RE.search(rest):
                            body = m.group('pre') + rest
            out.append(body + cr)
        return '\n'.join(out)
    except Exception:
        return text


def strip_niqqud(text):
    """Remove Hebrew points and cantillation marks.

    Hebrew subtitles are written unpointed; the model sometimes vocalises a
    word anyway ("בְּסֵדֶר", "מַה?", "דוֹב."), which a user reported as "a lot of
    niqqud that isn't really needed". Every occurrence measured in real output
    was an ordinary word carrying no information the consonants don't already
    have -- no gendered form depended on a point -- so this is a pure display
    cleanup.

    Combining marks ONLY: MAQAF, PASEQ, SOF PASUQ, geresh and gershayim are
    real punctuation and are deliberately outside the class, so a word like
    צה"ל and a hyphenated בֵּית-הַסֵּפֶר keep their spelling. Never raises.
    """
    if not text:
        return text
    try:
        return _NIQQUD_RE.sub('', text)
    except Exception:
        return text


# --- leaked Arabic gender-reference text -------------------------------------
# When the Arabic gender reference is on (forced on for everyone), the prompt
# carries REAL Arabic lines from a human translation of the same scene, as a
# gender oracle. prompt.py tells the model in capitals to take "the gender and
# NOTHING else", but a prompt is an instruction, not a guarantee: field report
# of "Arabic word completions / half words" turning up inside otherwise-correct
# Hebrew lines. The speaker-prefix leak already has a post-processor; this one
# had none, so a leak shipped straight to the player.
#
# Deliberately narrow. It strips Arabic ONLY from a line that also carries
# Hebrew -- i.e. a contaminated translation, which is the reported shape. A line
# that is entirely Arabic is left alone: that is what an on-screen sign or a
# deliberately untranslated line looks like, and destroying it would be worse
# than the leak. Same reasoning as strip_leaked_speaker_prefix(hebrew_only=True).
# Arabic script, EXCLUDING two things that live inside the same Unicode blocks
# and are not leaks: Arabic-Indic DIGITS (U+0660-0669 -- "השעה ١٢:٣٠" is a time,
# not a leaked word) and U+FEFF, the byte-order mark, which is the last
# codepoint of Presentation Forms-B and would otherwise make a stray BOM between
# two Hebrew words look like Arabic. Both were found by review.
_ARABIC_CH = (u'\u0600-\u065f\u066a-\u06ff'      # Arabic (no Arabic-Indic digits)
              u'\u0750-\u077f'                    # Arabic Supplement
              u'\u0870-\u089f'                    # Arabic Extended-B
              u'\u08a0-\u08ff'                    # Arabic Extended-A
              u'\ufb50-\ufdff'                    # Presentation Forms-A
              u'\ufe70-\ufefc')                   # Presentation Forms-B (no BOM)
# Deliberately NOT included: U+1EE00-1EEFF (Arabic Mathematical Alphabetic
# Symbols) -- notation, not text, and outside the BMP; and U+206C/206D, two
# deprecated formatting controls. Everything else Unicode names ARABIC is
# covered; a field report of a stray letter INSIDE a Hebrew word is what turned
# up the Extended-B hole, so this list is now verified against the full
# character database rather than assembled by hand.
_HEBREW_CH = u'\u0590-\u05ff\ufb1d-\ufb4f'
# INVARIANT, and the thing that actually makes strip_leaked_arabic safe:
# these two classes are DISJOINT, and _ARABIC_RUN_RE's continuation class is
# built only from _ARABIC_CH plus blanks/tatweel/Arabic diacritics/Arabic
# punctuation. The regex therefore CANNOT consume a Hebrew character, whatever
# surrounds it -- so a line can never lose part of its Hebrew sentence. The
# 'did the Hebrew survive' check in strip_leaked_arabic is a net under that,
# not the guarantee itself, and it only notices the loss of the LAST Hebrew
# character. Anyone widening either class must keep them disjoint.
# A run of Arabic plus ONLY what belongs to it: surrounding blanks, Arabic
# diacritics/tatweel, and ARABIC punctuation. Latin/Hebrew punctuation is
# deliberately excluded -- the '.' in "קארל מת. ـكِ" and the '?' in
# "מה קורה? ماذا" end the HEBREW sentence, and an earlier version that swallowed
# them turned a leak into a second defect.
_ARABIC_RUN_RE = re.compile(
    u'[ \t]*[' + _ARABIC_CH + u'][' + _ARABIC_CH + u' \t\u0640\u064b-\u0652\u060c\u061b\u061f]*')
_HAS_HEBREW_RE = re.compile(u'[' + _HEBREW_CH + u']')
_HAS_ARABIC_RE = re.compile(u'[' + _ARABIC_CH + u']')


# --- the leak that is a SCRIPT SWAP, not a foreign word ----------------------
# Deleting the Arabic is right when the model pasted a foreign WORD in. It is
# wrong for the commonest shape by far, which measurement on a reported file
# turned up: the model typed the correct HEBREW WORD but rendered part of it in
# Arabic letters. Deletion then mutilates the word --
#     לעצمي     -> לעצ         (wanted: לעצמי)
#     רוمانטיקה -> רוטיקה      (wanted: רומאנטיקה)
#     קريستل    -> ק           (wanted: קריסתל)
# -- which is how a "letters in the middle of a Hebrew word" report becomes a
# "half a word is missing" one. Hebrew and Arabic are cognate alphabets, so the
# fragment can simply be spelled back into Hebrew letters instead.
#
# Restricted to exactly the swap shape, because that is the only shape where
# transliteration is meaningful:
#   * the run must TOUCH a Hebrew letter with no space in between (a run behind
#     a space is a separate token -- a real Arabic word -- and is deleted as
#     before),
#   * and it must be a short, punctuation-free, space-free letter run. A phrase
#     ("وه، لا، يا لقد...") is a genuine pasted sentence; spelling it in Hebrew
#     letters would produce gibberish, so it stays on the deletion path.
# Nothing here can remove Hebrew -- it only ever ADDS Hebrew letters -- so the
# module-level guarantee that a line never loses its Hebrew holds a fortiori.
_AR2HE = {
    u'ا': u'א', u'أ': u'א', u'إ': u'א',
    u'آ': u'א', u'ء': u'א',
    u'ب': u'ב', u'ت': u'ת', u'ث': u'ת',
    u'ة': u'ה',
    u'ج': u'ג', u'ح': u'ח', u'خ': u'ח',
    u'د': u'ד', u'ذ': u'ד',
    u'ر': u'ר', u'ز': u'ז',
    u'س': u'ס', u'ش': u'ש',
    u'ص': u'צ', u'ض': u'צ',
    u'ط': u'ט', u'ظ': u'ט',
    u'ع': u'ע', u'غ': u'ע',
    u'ف': u'פ', u'ق': u'ק', u'ك': u'כ',
    u'ل': u'ל', u'م': u'מ', u'ن': u'נ',
    u'ه': u'ה', u'و': u'ו',
    u'ي': u'י', u'ى': u'י', u'ئ': u'י',
    u'ؤ': u'ו',
}
# Harakat / tatweel carry no consonant, so they simply drop. Built from the
# codepoints _ARABIC_RUN_RE itself allows inside a run (U+064B-U+0652 plus
# tatweel), plus the Quranic marks, so the two cannot drift apart.
_AR_MARKS = frozenset([chr(0x0640)]
                      + [chr(c) for c in range(0x064B, 0x0653)]
                      + [chr(c) for c in range(0x0610, 0x061B)]
                      + [chr(c) for c in range(0x0653, 0x0656)]
                      + [chr(0x0670)])
# Hebrew letters that take a different shape at the end of a word.
_HE_FINAL = {u'כ': u'ך', u'מ': u'ם', u'נ': u'ן',
             u'פ': u'ף', u'צ': u'ץ'}
_MAX_GLUED_RUN = 8


def _transliterate_glued_run(run, before, after, ate_space):
    """Hebrew spelling of an Arabic run that is part of a Hebrew word, or None
    when this run is not that shape and the caller should fall through to the
    existing deletion path. Never raises."""
    try:
        if ate_space:
            return None          # behind a space: a separate token, not a swap
        # _ARABIC_RUN_RE's continuation class includes blanks, so a run can
        # carry the space that FOLLOWS it ("זוכرة כשהיית" matches "رة "). That
        # space belongs to the Hebrew sentence -- keep it, or the two words
        # weld together, which is how one defect used to become another.
        core = run.rstrip(' \t')
        tail = run[len(core):]
        if not core or len(core) > _MAX_GLUED_RUN:
            return None
        # must be glued to Hebrew on at least one side
        ends_word = bool(tail) or not (after and _HAS_HEBREW_RE.match(after))
        touches = ((before and _HAS_HEBREW_RE.match(before))
                   or (not tail and after and _HAS_HEBREW_RE.match(after)))
        if not touches:
            return None
        out = []
        for ch in core:
            if ch in _AR_MARKS:
                continue
            he = _AR2HE.get(ch)
            if he is None:
                return None          # punctuation / anything unmapped: not a swap
            out.append(he)
        if not out:
            return None
        # word-final letters take their sofit form, but only when the word
        # really ends here (the next character is not more of the same word).
        if ends_word:
            out[-1] = _HE_FINAL.get(out[-1], out[-1])
        return u''.join(out) + tail
    except Exception:
        return None


# Markup and explicitly quoted literals are data, not alphabet-slip evidence.
_PROTECTED_RE = re.compile(
    r"<!--.*?-->|</?[A-Za-z][A-Za-z0-9:_-]*(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>"
    r'|"[^"\n]*"|“[^”\n]*”|«[^»\n]*»', re.DOTALL)


def _map_unprotected(text, transform):
    """Keep protected bytes and node-boundary whitespace exactly as supplied."""
    out=[];start=0
    for match in _PROTECTED_RE.finditer(text):
        part=text[start:match.start()]
        if part.strip():
            left=part[:len(part)-len(part.lstrip())]
            right=part[len(part.rstrip()):]
            out.append(left+transform(part.strip())+right)
        else:out.append(part)
        out.append(match.group(0));start=match.end()
    part=text[start:]
    if part.strip():
        left=part[:len(part)-len(part.lstrip())];right=part[len(part.rstrip()):]
        out.append(left+transform(part.strip())+right)
    else:out.append(part)
    return ''.join(out)


def _self_contained_markup(text):
    """Removing a prefix may not strand an opening/closing tag elsewhere."""
    from html.parser import HTMLParser
    class Balance(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False);self.stack=[];self.valid=True
        def handle_starttag(self,tag,attrs):
            if tag not in ('br','hr','wbr','img','meta','link','input'):self.stack.append(tag)
        def handle_startendtag(self,tag,attrs):pass
        def handle_endtag(self,tag):
            if not self.stack or self.stack[-1]!=tag:self.valid=False
            else:self.stack.pop()
    parser=Balance()
    try:parser.feed(text);parser.close()
    except Exception:return False
    return parser.valid and not parser.stack


def _clean_arabic_from_line(body):
    """Repair visible unquoted text; preserve markup and quoted literals."""
    if _PROTECTED_RE.search(body):
        return _map_unprotected(body, _clean_arabic_from_line)
    # Replace a run with a SPACE when it stood between words, but with NOTHING
    # when it sat INSIDE one. A field report showed a single Arabic letter glued
    # into the middle of a Hebrew word ("להא<lam>ל"); substituting a space there
    # splits the word in two, which is a second defect rather than a repair.
    def _sub(m):
        start, end = m.start(), m.end()
        ate_space = m.group(0)[:1] in (' ', '\t')
        after = body[end:end + 1]
        before = body[start - 1:start] if start else ''
        glued = _transliterate_glued_run(m.group(0), before, after, ate_space)
        if glued is not None:
            return glued
        tight = (not ate_space and after and not after.isspace()
                 and before and not before.isspace())
        return '' if tight else ' '

    cleaned = _ARABIC_RUN_RE.sub(_sub, body)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    cleaned = re.sub(r'[ \t]+(</)', r'\1', cleaned)   # no gap before a closing tag
    # A file that already went through fix_rtl_punctuation is wrapped in RLE/PDF,
    # which are not whitespace -- so .strip() cannot reach a space stranded
    # between the text and the closing control. That is exactly the shape of a
    # CACHED subtitle being repaired after the fact, so handle it explicitly.
    #
    # ANCHORED to the two ends, and to RLE/PDF only -- the controls WE insert.
    # An unanchored version of this collapsed blanks around ANY invisible
    # control anywhere in the line, which glued words together across a
    # legitimate space-padded RLM or BOM ("יש 50<RLM> דולר" -> "יש 50<RLM>דולר").
    # Those are zero-width, so the damage is visible in the rendered subtitle.
    _wrap = _RLE + _PDF
    cleaned = re.sub(r'^([' + _wrap + r']*)[ \t]+', r'\1', cleaned)
    cleaned = re.sub(r'[ \t]+([' + _wrap + r']*)$', r'\1', cleaned)
    cleaned = cleaned.strip()
    if body.lstrip().startswith('-') and cleaned and not cleaned.startswith('-'):
        cleaned = '- ' + cleaned
    return cleaned


# --- the same swap, in a script with no reference block behind it -----------
# The Arabic leak has an obvious source (the gender-reference block in the
# prompt). This one does not: the model simply reaches for a letter from
# another alphabet mid-word -- "\u05d0\u05de\u043c" for \u05d0\u05de\u05de, "\u05de\u057a\u0430\u05e6\u05d7\u05ea". It is the same defect the
# user described as "English letters in the middle of a Hebrew word", and the
# same repair applies: the letter stands for a sound, so spell it in Hebrew.
#
# Narrower than the Arabic path in two deliberate ways. Only a run GLUED to a
# Hebrew letter is touched, and a standalone foreign word is NEVER touched --
# there is no reference block here that could have leaked one, so a Cyrillic or
# Greek word standing on its own is far more likely to be a deliberate quote
# than a mistake. And the run is capped at 3 characters: this defect is a
# letter or two, and a longer run is a word, not a slip.
_FOREIGN2HE = {}
for _s, _d in (
        (u'\u0430\u0431\u0432\u0433\u0434\u0435\u0436\u0437\u0438\u0439\u043a\u043b\u043c\u043d\u043e\u043f\u0440\u0441\u0442\u0443\u0444\u0445\u0446\u0447\u0448\u0449\u044b\u044d\u044e\u044f',
         u'\u05d0\u05d1\u05d5\u05d2\u05d3\u05d0\u05d6\u05d6\u05d9\u05d9\u05e7\u05dc\u05de\u05e0\u05d5\u05e4\u05e8\u05e1\u05ea\u05d5\u05e4\u05d7\u05e6\u05e6\u05e9\u05e9\u05d9\u05d0\u05d5\u05d0'),
        (u'\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03b9\u03ba\u03bb\u03bc\u03bd\u03be\u03bf\u03c0\u03c1\u03c2\u03c3\u03c4\u03c5\u03c6\u03c7\u03c8\u03c9',
         u'\u05d0\u05d1\u05d2\u05d3\u05d0\u05d6\u05d0\u05ea\u05d9\u05e7\u05dc\u05de\u05e0\u05e1\u05d5\u05e4\u05e8\u05e1\u05e1\u05ea\u05d5\u05e4\u05d7\u05e4\u05d5'),
        (u'\u0561\u0562\u0563\u0564\u0565\u0566\u0567\u0568\u0569\u056a\u056b\u056c\u056d\u056e\u056f\u0570\u0571\u0572\u0573\u0574\u0575\u0576\u0577\u0578\u0579\u057a\u057b\u057c\u057d\u057e\u057f\u0580\u0581\u0582\u0583\u0584\u0585\u0586',
         u'\u05d0\u05d1\u05d2\u05d3\u05d0\u05d6\u05d0\u05d0\u05ea\u05d6\u05d9\u05dc\u05d7\u05e6\u05e7\u05d4\u05d6\u05e2\u05e6\u05de\u05d9\u05e0\u05e9\u05d5\u05e6\u05e4\u05d2\u05e8\u05e1\u05d5\u05ea\u05e8\u05e6\u05d5\u05e4\u05e7\u05d5\u05e4')):
    for _a, _b in zip(_s, _d):
        _FOREIGN2HE[_a] = _b
        _FOREIGN2HE[_a.upper()] = _b
# UNBOUNDED, like _ARABIC_RUN_RE, and the length check lives inside the
# substitution. A '{1,3}' regex does not cap the run -- it caps each MATCH,
# so a six-letter Cyrillic word glued to Hebrew came back as two matches and
# was transliterated in pieces, half in each script. Matching the whole run
# and rejecting it by length is what actually enforces the cap.
_FOREIGN_RUN_RE = re.compile(u'[' + u''.join(sorted(_FOREIGN2HE)) + u']+')
_MAX_FOREIGN_RUN = 3


def fold_foreign_in_hebrew_word(text):
    """Spell a foreign-alphabet run that sits INSIDE a Hebrew word back into
    Hebrew letters (Cyrillic, Greek, Armenian).

    Only ever touches a run with a Hebrew letter directly against it on at
    least one side, so a foreign word standing on its own -- a quote, a name,
    a title -- is left exactly as written. Adds Hebrew and removes nothing
    else, so no cue, line or Hebrew character can be lost. Never raises.
    """
    if not text:
        return text
    if _PROTECTED_RE.search(text):
        return _map_unprotected(text, fold_foreign_in_hebrew_word)
    try:
        if not _FOREIGN_RUN_RE.search(text):
            return text
        out = []
        for line in text.split('\n'):
            cr = '\r' if line.endswith('\r') else ''
            body = line[:-1] if cr else line
            if _HAS_HEBREW_RE.search(body):
                def _sub(m, _b=body):
                    run = m.group(0)
                    if len(run) > _MAX_FOREIGN_RUN:
                        return run
                    before = _b[m.start() - 1:m.start()] if m.start() else ''
                    after = _b[m.end():m.end() + 1]
                    if not ((before and _HAS_HEBREW_RE.match(before))
                            or (after and _HAS_HEBREW_RE.match(after))):
                        return run
                    he = [_FOREIGN2HE[c] for c in run]
                    if not (after and _HAS_HEBREW_RE.match(after)):
                        he[-1] = _HE_FINAL.get(he[-1], he[-1])
                    return u''.join(he)
                body = _FOREIGN_RUN_RE.sub(_sub, body)
            out.append(body + cr)
        return '\n'.join(out)
    except Exception:
        return text



# The Latin form of the same slip: one English letter standing in for the
# Hebrew letter that sounds like it -- measured in Kodi runs of the free
# Flash-Lite model: "בהTחשב", "חbרה", "בואi". Latin is far more common in a
# Hebrew subtitle than Cyrillic is (a prefix glued to a brand, "בNetflix",
# "הDJ"), so this one is narrower still: exactly ONE Latin letter, either
# between two Hebrew letters or, lower-case, closing a Hebrew word of at
# least two letters. A run of two Latin letters, or one after a lone prefix
# letter ("בA"), is a word and stays. Letters without one clear Hebrew
# counterpart (a, e, j, x) are left as written; c reads as k ("עצמc").
_LATIN2HE = dict(zip(u'bcdfghiklmnopqrstuvwyz',
                     u'בכדפגהיכלמנופקרסתווויז'))
_STRAY_LATIN_RE = re.compile(
    u'(?<=[\u05d0-\u05ea])([A-Za-z])(?=[\u05d0-\u05ea])'
    u'|(?<=[\u05d0-\u05ea]{2})([a-z])(?![A-Za-z\u05d0-\u05ea])')


def fold_stray_latin_letter(text):
    """Spell a single stray Latin letter inside a Hebrew word in Hebrew.
    Adds Hebrew and removes nothing else. Never raises."""
    if not text:
        return text
    if _PROTECTED_RE.search(text):
        return _map_unprotected(text, fold_stray_latin_letter)
    try:
        if not _STRAY_LATIN_RE.search(text):
            return text

        def _sub(m):
            inside, last = m.group(1), m.group(2)
            he = _LATIN2HE.get((inside or last).lower())
            if not he:
                return m.group(0)
            return _HE_FINAL.get(he, he) if last else he
        out = _STRAY_LATIN_RE.sub(_sub, text)
        return text if out == text else out
    except Exception:
        return text


# A stutter repeats one word, so its fragment has the word's gender. Measured
# after a gender repair: "You-you look nice" came back "את-אתה נראה טוב" --
# the full pronoun and the verb were fixed, the fragment kept the old gender.
# Only the tight hyphen form: with a pause between ("לקח את... אתה יודע") the
# first word is just as often the object marker.
_PRONOUN_STUTTER_RE = re.compile(
    u'(?<![\u05d0-\u05ea])(\u05d0\u05ea\u05d4|\u05d0\u05ea)'
    u'(-)(\u05d0\u05ea\u05d4|\u05d0\u05ea)(?![\u05d0-\u05ea])')


def fix_pronoun_stutter(text):
    """'את-אתה' -> 'אתה-אתה' (and the reverse): a stuttered pronoun takes the
    gender of the word it repeats. Never raises."""
    if not text or u'\u05d0\u05ea' not in text:
        return text
    try:
        out = _PRONOUN_STUTTER_RE.sub(lambda m: m.group(3) + m.group(2) + m.group(3), text)
        return text if out == text else out
    except Exception:
        return text


# BBC Subtitle Guidelines 3.4 (bbc.co.uk/accessibility/forproducts/guides/
# subtitles): break lines at natural points -- never split an article or
# preposition from its phrase, a conjunction from its clause, a pronoun from
# its verb or the parts of a verb. Hebrew writes the article and most
# prepositions and conjunctions as prefixes; these are the standalone words
# left to guard. Measured on five AI-translated titles (Oct 2026): 1-3% of
# the two-line single-speaker cues ended their first line on one
# ("היא האביר על / הסוס הלבן שלי", "אפשר לקבל את / תשומת לבכם?").
# Not here: object pronouns (אותו, אותה) and plain זה, which close a verb
# phrase, and comparatives (יותר), which pair with either side.
_BREAK_BEFORE = frozenset(u'''
את של על עם אל אצל מול בין עד בלי לגבי כמו אחרי לפני בגלל בתוך ליד נגד מאז
כי אם או אבל גם רק כל הכי ממש כבר עוד לא
מה מי איך למה איפה מתי כמה איזה איזו
אני אתה הוא היא אנחנו אתם אתן הם הן
שאני שאתה שאת שהוא שהיא שאנחנו שאתם שהם שזה
ואני ואתה ואת והוא והיא ואנחנו והם
'''.split())
# A second line that opens a clause of its own: the break is natural already.
_CLAUSE_OPENERS = frozenset(u'אבל כי אז ואז או אם ואני ואתה ואת והוא והיא ואנחנו והם'.split())
# Netflix's Hebrew timed-text guide: 42 characters a line (BBC 3.1: 37 on
# teletext, 68% of the picture width online).
_LINE_MAX_CHARS = 42
_LINE_ENDS_CLAUSE = u'.,;:!?…"\'״)]-–—♪'
_SPEAKER_DASHES = u'-–—'


def _mend_two_lines(one, two):
    """(line 1, line 2) with the words that belong to line 2 moved down, or
    None. Logical order (before fix_rtl_punctuation); a dialogue line, a
    first line that ends a clause, markup where the words would cross and
    a line opening with its end punctuation are left as they are."""
    a, b = one.strip(), two.strip()
    if not a or not b or a[0] in _SPEAKER_DASHES or b[0] in _SPEAKER_DASHES:
        return None
    # A line still opening with its end punctuation ("?שלום" -- the model's
    # slip that fix_rtl_punctuation repairs after this, also behind a tag:
    # "<i>?שלום") is left alone: a word put in front of it, or moved out from
    # behind it, would strand the mark mid-line.
    if (a[-1] in _LINE_ENDS_CLAUSE
            or _CUE_TAG_RE.sub('', a).lstrip()[:1] in _TRAILING_PUNCT_CHARS
            or b[0] in _TRAILING_PUNCT_CHARS or b[0] in '<{'):
        return None
    if not _HEB_RE.search(a) or not _HEB_RE.search(b):
        return None
    words = a.split(' ')
    moved = []
    while len(moved) < 3 and len(words) > 1 and words[-1] in _BREAK_BEFORE:
        if words[-1] == u'כל' and words[-2] == u'קודם':
            break                       # "קודם כל" (first of all) stays one phrase
        moved.insert(0, words.pop())
    # All or nothing: half a fix ("שהם / כבר הגיעו") is no better.
    if not moved or words[-1] in _BREAK_BEFORE or not _HEB_RE.search(words[-1]):
        return None
    lead, rest = (u'♪ ', b[1:].lstrip()) if b.startswith(u'♪') else ('', b)
    # "♪ <i>..." / "♪ ?...": the words would land between the note and the
    # tag or the misplaced mark.
    if rest[:1] in _TRAILING_PUNCT_CHARS + '<{':
        return None
    if rest.split(' ')[0].rstrip(u',.;:!?…') in _CLAUSE_OPENERS:
        return None
    new_two = lead + ' '.join(moved) + ' ' + rest
    if len(_CUE_TAG_RE.sub('', new_two)) > _LINE_MAX_CHARS:
        return None
    return ' '.join(words), new_two


def mend_line_breaks(text):
    """Two-line cues whose first line ends on a word that belongs with the
    second ("על / הסוס") get it moved down (BBC 3.4). Our translations only,
    in logical order -- before fix_rtl_punctuation. Never raises."""
    if not text or '-->' not in text:
        return text
    try:
        out, changed = [], 0
        for block in parse_blocks(text):
            lines = block.split('\n')
            ti = _block_timecode_index(lines)
            body = lines[ti + 1:] if ti >= 0 else []
            mended = (_mend_two_lines(body[0].rstrip('\r'), body[1].rstrip('\r'))
                      if len(body) == 2 else None)
            if mended is None:
                out.append(block)
                continue
            lines[ti + 1:] = [mended[0] + ('\r' if body[0].endswith('\r') else ''),
                              mended[1] + ('\r' if body[1].endswith('\r') else '')]
            out.append('\n'.join(lines))
            changed += 1
        return stitch_blocks(out) if changed else text
    except Exception:
        return text


# A hearing-impaired sound cue written in capitals without brackets ("HEAVY
# BREATHING", "DOORBELL BUZZES" -- BBC style) gets past the bracket-based HI
# cleaner, and the model hands it back in English. Shouted dialogue in
# capitals is translated, so a cue is dropped only when the model returned
# it VERBATIM: no Hebrew, all capitals, and the very same line is in the
# source cue that starts at the same time. Never in an all-capitals file
# (broadcast captions write every line that way), never one line out of a
# longer cue, and never a line that speaks to or about someone.
_SOUND_CUE_RE = re.compile(r"^[A-Z][A-Z' -]*[A-Z]$")
_SPOKEN_RE = re.compile(r"\b(?:I|I'M|I'LL|ME|MY|WE|US|OUR|YOU|YOUR|YOU'RE|HE|SHE|THEY|"
                        r"IT'S|DON'T|CAN'T|WON'T|WHAT|WHY|WHERE|NO|YES|OK|OKAY|HEY|"
                        r"PLEASE|COME|GET|GO|STOP|LOOK|WAIT)\b")
_CUE_TAG_RE = re.compile(r'<[^>]*>')


def _cue_line(line):
    return re.sub(u'[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '',
                  _CUE_TAG_RE.sub('', line)).strip(' -\r')


def drop_untranslated_sound_cues(text, source_text):
    """Remove capitalised sound cues the model left untranslated. A cue left
    with no text is removed whole. Returns `text` unchanged (the same object)
    when there is nothing to remove. Never raises."""
    try:
        if not text or not source_text:
            return text
        by_start = {}
        latin_lines = mixed_lines = 0
        for block in parse_blocks(source_text):
            lines = block.split('\n')
            ti = _block_timecode_index(lines)
            if ti < 0:
                continue
            text_lines = [_cue_line(l) for l in lines[ti + 1:]]
            for visible in text_lines:
                if re.search(r'[A-Za-z]', visible):
                    latin_lines += 1
                    if re.search(r'[a-z]', visible):
                        mixed_lines += 1
            if (len(text_lines) == 1 and _SOUND_CUE_RE.match(text_lines[0])
                    and len(text_lines[0]) >= 4
                    and not _SPOKEN_RE.search(text_lines[0])):
                by_start.setdefault(lines[ti].strip()[:12], set()).add(text_lines[0])
        if not by_start or mixed_lines < 0.7 * latin_lines:
            return text
        out, changed = [], False
        for block in parse_blocks(text):
            lines = block.split('\n')
            ti = _block_timecode_index(lines)
            cues = by_start.get(lines[ti].strip()[:12]) if ti >= 0 else None
            if not cues:
                out.append(block)
                continue
            body = [l for l in lines[ti + 1:] if _cue_line(l)]
            if len(body) != 1 or _cue_line(body[0]) not in cues:
                out.append(block)
                continue
            changed = True
        return stitch_blocks(out) if changed else text
    except Exception:
        return text


def may_carry_arabic_leak(path=None, pool_kind=None):
    """Whether these bytes could contain a leak from the AI's gender reference.

    The ONE place that rule lives. strip_leaked_arabic() repairs a defect only
    the gender-reference prompt can produce, so it must not run on anything that
    prompt never touched -- and there turned out to be three such sources, each
    found separately, each after the previous fix had been declared complete:

      * a Ktuvit row mirrored into the community pool -- a HUMAN Hebrew subtitle
        (identified by pool_kind, which is why that argument exists);
      * a Google Translate fallback -- no cast/gender mechanism at all, and it
        writes into cache/translated/ alongside real AI output, so only the
        '.google' sidecar tells them apart;
      * a file of unknown origin sitting next to the video, which is exempted at
        its call site because nothing here can identify it.

    Any of them may legitimately quote Arabic ('הוא אמר "אינשאללה" (إن شاء الله)')
    and would come back with the quote deleted and empty brackets left behind.

    It is a shared function rather than a check at each call site because the
    check WAS at each call site, and the fourth, fifth and sixth repair paths
    silently did not get it. A rule with more than one home has no home.
    """
    try:
        if pool_kind is not None and str(pool_kind).strip().lower() == 'ktuvit':
            return False
        if is_google_translated(path):
            return False
    except Exception:
        # Provenance UNKNOWN. Answer no: stripping deletes text, and this
        # module's stated preference throughout is a visible defect over a
        # silent one. Leaving a stray Arabic word on screen is reportable;
        # deleting a quote out of someone's subtitle is not.
        return False
    return True


def is_google_translated(path):
    """True when a '<path>.google' sidecar marks this file as a Google Translate
    fallback. Lives here, next to the rule that consumes it, so there is exactly
    ONE implementation -- translate.py calls this rather than keeping its own
    copy. A signal with two readers drifts the same way a rule with two homes.

    Deliberately does NOT swallow errors, because its two callers want OPPOSITE
    answers when the signal cannot be read: refusing to strip is the safe
    failure for a repair that deletes text, while refusing to SHARE is the safe
    failure for pool contribution. A single fail direction here would be wrong
    for one of them, so each catches and decides. (os.path.exists already
    absorbs ordinary filesystem errors; this is about a malformed path.)
    """
    return bool(path) and os.path.exists(path + '.google')


def strip_leaked_arabic(text):
    """Remove Arabic that leaked from the gender reference into a Hebrew line.

    HARD GUARANTEE, and the reason this is written the narrow way it is: no cue
    is ever removed, no LINE is ever removed, and no line ever loses its Hebrew.
    All this does is rewrite Arabic characters on a line that ALSO contains
    Hebrew -- i.e. a contaminated translation, which is the shape that was
    actually reported ("Arabic word completions / half words" inside otherwise
    correct lines). The Hebrew on that line always survives, so a cue can never
    turn into silence while people are talking.

    Two different rewrites, because there are two different leaks. A run GLUED
    to a Hebrew letter is the model spelling a Hebrew word in the wrong script,
    and is transliterated back into Hebrew letters (see _transliterate_glued_run
    -- that path only adds Hebrew, so it cannot touch the guarantee above). A
    run standing on its own is a pasted Arabic word and is deleted, as before.

    A line that is ENTIRELY Arabic is deliberately left alone. Structurally it
    is indistinguishable from a leaked reference line that happened to land on
    its own wrapped line, and there is no way to tell the two apart from the
    text: one is an on-screen sign or a deliberately untranslated line, the
    other is a leak. Dropping it would fix the leak at the cost of silently
    deleting real content -- and a stray visible line is a defect a user can see
    and report, whereas missing dialogue is one they cannot. An earlier revision
    dropped such lines; review found it destroying a genuine Arabic sign that
    shared a cue with a contaminated line, and it was reverted for this reason.
    That residual is accepted, and it is the ONLY case this does not cover.

    Markup (including multiline attributes) and paired double-quoted literals
    are preserved byte-for-byte. This can deliberately leave a real defect
    inside a quotation rather than risk deleting intended content.
    Index and timecode lines have no Hebrew, so they can never match. Never
    raises into the caller.
    """
    if not text:
        return text
    if _PROTECTED_RE.search(text):
        return _map_unprotected(text, strip_leaked_arabic)
    try:
        if not _HAS_ARABIC_RE.search(text):
            return text            # overwhelmingly the common case: no-op
        out = []
        for line in text.split('\n'):
            cr = '\r' if line.endswith('\r') else ''
            body = line[:-1] if cr else line
            if (_HAS_ARABIC_RE.search(body)
                    and _HAS_HEBREW_RE.search(body)):
                cleaned = _clean_arabic_from_line(body)
                # Only accept the rewrite if the Hebrew came through it. Any
                # other outcome means the cleanup misread the line, and the
                # original is always the safer answer.
                if cleaned and _HAS_HEBREW_RE.search(cleaned):
                    body = cleaned
            out.append(body + cr)
        return '\n'.join(out)
    except Exception:
        return text


# --- content-based SDH detection (Phase 3) -----------------------------------
# Music glyphs an SDH sub uses to mark lyrics.
_SDH_MUSIC_GLYPHS = '♪♫♬♩'
# A bracketed cue that carries a real sound/action description -- REQUIRES two
# consecutive letters inside, so a bare "[2020]" / "(?)" / "(!)" never counts
# (those are not SDH markers). Classes are bracket-free so there is no
# catastrophic backtracking on cue-sized text.
_SDH_BRACKET_RE = re.compile(
    r'[\[\(\{][^\[\]\(\){}]*[A-Za-z]{2,}[^\[\]\(\){}]*[\]\)\}]')


def sdh_content_stats(text):
    """Scan cue entries for hearing-impaired / SDH content markers: a bracketed
    sound/action cue ("[door creaks]"), a leading ALL-CAPS speaker label
    ("MABEL:"), or a music glyph. Returns (total_entries, annotated_entries,
    ratio). A plain sub scores ~0; an SDH sub is heavily annotated. Only counts
    entries that actually have dialogue text. Never raises."""
    try:
        blocks = parse_blocks(text)
    except Exception:
        return (0, 0, 0.0)
    total = 0
    annotated = 0
    for b in blocks:
        try:
            t = block_text_only(b)
        except Exception:
            continue
        if not t:
            continue
        total += 1
        if (any(g in t for g in _SDH_MUSIC_GLYPHS)
                or _SDH_BRACKET_RE.search(t)
                or any(_SPEAKER_RE.match(ln.strip()) for ln in t.split('\n'))):
            annotated += 1
    ratio = (annotated / float(total)) if total else 0.0
    return (total, annotated, ratio)


def is_sdh_content(text, min_entries=20, min_annotated=12, min_ratio=0.12):
    """Conservative content-based SDH classifier. HIGH precision is the explicit
    design goal (zero false positives): it returns True ONLY when a substantial,
    DENSE fraction of entries carry SDH markers -- a regular subtitle (whose
    marker ratio sits well under a couple of percent) can never cross all three
    thresholds, while a genuinely hearing-impaired sub clears them with margin.
    Used AFTER download (the text isn't available when the list is built) to
    learn a release's SDH-ness for future ranking. Never raises."""
    try:
        total, annotated, ratio = sdh_content_stats(text)
    except Exception:
        return False
    return total >= min_entries and annotated >= min_annotated and ratio >= min_ratio


# --- AI output hygiene ------------------------------------------------------
# Two defects reported from the field, both from the same gap: nothing cleans
# the text the model returns before it is written and handed to the player.

# Written with \u escapes ONLY, never with the characters themselves. A
# literal U+FB1D pasted into source is one editor-normalisation away from
# becoming the yod+hiriq PAIR it decomposes to, which silently turns the
# class into a range STARTING AT U+05B4 -- one that swallows Arabic, CJK and
# the Latin ligatures. That exact mistake was made in this file and caught by
# a test. Do not replace these with the characters they stand for.
_HEB_RE = re.compile('[\u0590-\u05FF\uFB1D-\uFB4F]')
# Zero-width and bidi controls. They are invisible, they survive every existing
# repair, and a player that lacks a glyph draws them as a box.
#
# Built from _INVISIBLE_BIDI rather than from a second hand-rolled range. That
# list is this module's existing answer to the same question, _fix_one_text_line
# already strips exactly it, and two character lists that are meant to agree
# will eventually stop agreeing. The zero-width three are the only additions:
# they are not direction controls, so _INVISIBLE_BIDI never needed them, but
# they are invisible and a font without them draws a box just the same.
_ZERO_WIDTH = '\u200B\u200C\u200D'   # ZWSP, ZWNJ, ZWJ
# The Hebrew presentation-form block. NFC handles most of it; the compatibility
# forms in it need NFKC, which is why this range is picked out by itself.
_HEB_PRESENTATION_RE = re.compile('[\uFB1D-\uFB4F]')
# SRT styling tags ('<i>', '</font>') and ASS-style overrides ('{\\an8}'), used
# only to ask whether a line carries any real text of its own.
_MARKUP_RE = re.compile(r'<[^>]*>|\{[^}]*\}')
_INVISIBLE_RE = re.compile('[' + re.escape(_INVISIBLE_BIDI + _ZERO_WIDTH) + ']')

# Gemini occasionally prints its private self-edit after the subtitle line,
# then prints a corrected line as well. This is not ordinary source echo: the
# leak is mixed Hebrew/English inside one generated cue, so strip_source_echo
# quite correctly leaves it alone. Match only an explicitly editorial fragment
# inside brackets/parentheses. A bare "Wait", ordinary stage direction,
# quotation or arrow is insufficient.
_EDITORIAL_FRAGMENT_RE = re.compile(
    r'\[[^\]\r\n]{1,1000}\]|\([^\)\r\n]{1,1000}\)')
_EDITORIAL_ACTION_RE = re.compile(
    r"(?:\blet['’]?s\s+(?:fix|correct|translate|rephrase)\b|"
    r'\btypo\b\s*(?:->|→)|\btranslate\s+naturally\b|'
    r'\bkeep\s+as\s+is\b|'
    r'\bwait\b(?=[^\r\n]{0,300}(?:\bfix\b|\bcorrect\b|\btypo\b|'
    r'\bidiom\b|\bliteral\b|\btranslate\b|->|→)))', re.I)
# The same leak without the brackets the pattern above needs (QA, Oct 2026,
# a Gilmore Girls chunk that passed its retry): draft lines opened by an
# arrow ("-> ...אוקיי"), labelled working lines ("Let's check Arabic: ...",
# "Hebrew: ..."), and English notes on who is male or female ("(Drella is
# female)", "(Wait: Drella to Lorelai, ...)"). A subtitle line never opens
# with an arrow or such a label, and a Hebrew cue has no English note on a
# character's gender; the source check below still lets dialogue through.
_REASONING_LINE_RE = re.compile(
    r"^(?:-+>|=>|→|"
    r"let['’]?s\s+(?:check|see|look|fix|correct|verify)\b|"
    r"(?:hebrew|arabic|english|translation|note|check|correction)\s*:)",
    re.I)
_REASONING_FRAGMENT_RE = re.compile(
    r"\bwait\s*[:,]|"
    r"\b(?:is|are|was)\s+(?:a\s+)?(?:female|male)\b|"
    r"\b(?:feminine|masculine)\s+(?:addressee|speaker|form|verb|plural)\b|"
    r"\b(?:speaking|talking)\s+to\b[^()\r\n]{0,80}\b(?:female|male)\b",
    re.I)
# Field report (Oct 2026, update 756): the working also reached the screen in
# the middle of a line, with no brackets -- 'תודה שבאשת. / ... wait, "Thanks
# for coming." Let's check Spanish ref: ... (masc. singular) ... Let's use:
# ...', and 'X. / Y. / Z. Let's use: X.'. A Hebrew cue carries neither English
# deliberation on how to translate it nor drafts side by side; the source
# check still lets dialogue that says the same through.
_REASONING_INLINE_RE = re.compile(
    r"\blet['’]?s\s+(?:use|check|see|look|fix|correct|verify|do|try|keep|"
    r"say|write|translate|pick|choose|rephrase|go\s+with|stick\s+with)\b|"
    r"\bwait\s*[:,]|"
    r"\b(?:masc|fem)\.|\b(?:masculine|feminine|singular|plural|addressee)\b|"
    r"\bgender[- ]neutral\b|\bif\s+(?:female|male|plural|singular)\b|"
    r"\b(?:spanish|arabic|french|german|hebrew|english|italian|portuguese|"
    r"russian|turkish|greek|dutch|polish|romanian)(?:\s+ref(?:erence)?)?\s*:|"
    r"\bref(?:erence)?\s*:|\bin\s+hebrew\b|"
    r"\bdepending\s+on\s+(?:the\s+)?context\b|\bwho['’]?s\s+speaking\b",
    re.I)
# Drafts side by side: Hebrew, a spaced slash, Hebrew ("ו/או" has no spaces).
_DRAFTS_RE = re.compile(
    '[א-ת][.!?,…"\'״]*\\s+/\\s+[-"\'״]?[א-ת]')
# Where a leaked line's working begins once it is known to be a leak: an arrow
# to the next draft, or English prose (two Latin words in a row).
_DRAFT_CUT_RE = re.compile(
    r"\s(?:-+>|=>|→)|\b[A-Za-z]+['’]?[A-Za-z]*,?\s+[A-Za-z]+\b")
# Leading punctuation the RTL fix moves around; a '-' that opens an arrow
# stays. A bare '>' / '>>' is a caption speaker marker, never an arrow here.
_REASONING_LEAD_RE = re.compile('^(?:[\\s.,!?:;"\'\u05f4\u2013\u2014]|-(?!-*>))+')


_SOURCE_ARROW_RE = re.compile(r'-+>|=>|→')


def _reasoning_line(line, source_has_arrow=False):
    line = ''.join(c for c in line if c not in _INVISIBLE_BIDI)
    line = _MARKUP_RE.sub('', line)
    m = _REASONING_LINE_RE.match(_REASONING_LEAD_RE.sub('', line))
    # A sign or caption arrow the source has anywhere ("Exit ->") may open
    # the Hebrew line once the word order turns around.
    return bool(m) and not (source_has_arrow and _SOURCE_ARROW_RE.match(m.group(0)))


def _plain(text):
    return _MARKUP_RE.sub('', ''.join(c for c in text if c not in _INVISIBLE_BIDI))


def _phrase(text):
    return re.sub(r'\s+', ' ', text.replace('’', "'")).strip().lower()


# Where the model states the line it settled on: "Let's use: ...", "Hebrew:",
# "in Hebrew: ..." -- and, for the answer only, an arrow to the next draft.
_ANSWER_LABEL_RE = re.compile(
    r"let['’]?s\s+(?:use|do|go\s+with|stick\s+with|say|write|keep|translate|"
    r"pick|choose)\b[^:\n]{0,40}:|\b(?:in\s+)?hebrew\s*:", re.I)
_ANSWER_MARK_RE = re.compile(_ANSWER_LABEL_RE.pattern + r"|-+>|=>|→", re.I)


def _inline_reasoning(body, source_clean, strong_only=False):
    """English deliberation, or drafts side by side, anywhere in a Hebrew cue.
    A phrase the aligned source says too (source_clean: lowercased) is
    dialogue -- each phrase on its own: "Wait," in the source does not let a
    "Let's use:" through. strong_only (no source to compare with): one phrase
    alone ("Singular Value", a quoted "Let's check") is not enough; it takes
    a stated answer ("Let's use:") or two different phrases."""
    plain = _plain(body)
    source_clean = _phrase(source_clean)
    said = set(_phrase(m.group(0)) for m in _REASONING_INLINE_RE.finditer(plain))
    said = [p for p in said if p not in source_clean]
    if said and (not strong_only or len(said) > 1 or _ANSWER_LABEL_RE.search(plain)):
        return True
    if _redraft_arrow(plain) and not _SOURCE_ARROW_RE.search(source_clean):
        return True
    return bool(_DRAFTS_RE.search(plain)) and '/' not in source_clean


_MID_ARROW_RE = re.compile(r'\s(?:-+>|=>|→)\s*')
_HE_WORDS_RE = re.compile('[א-ת]+')


def _redraft_arrow(plain):
    """An arrow mid-line to Hebrew the cue already says before it -- the line
    drafted again after a note ("?ולמה שאעשה זאת / ?[Lama she-e'ese zot?] ->
    ולמה שאעשה זאת", QA 31 Oct 2026). An arrow to new words is dialogue."""
    for m in _MID_ARROW_RE.finditer(plain):
        after = ' '.join(_HE_WORDS_RE.findall(plain[m.end():].split('\n')[0]))
        before = ' '.join(_HE_WORDS_RE.findall(plain[:m.start()]))
        if len(after.split()) >= 2 and ' %s ' % after in ' %s ' % before:
            return True
    return False


# What a line may open with before its first word: tags, direction marks, its
# dialogue dash -- and its end mark, where 'reverse' put it.
_LINE_LEAD_RE = re.compile('^(?:<[^>]*>|\\{[^}]*\\}|[\\s.,!?:;…%s]|-(?!-*>))*'
                           % re.escape(_INVISIBLE_BIDI))
_LINE_ENDS = tuple('.!?…,;:')
_END_MARK_RE = re.compile('[.,!?:;…]')
_ARROW_SIGN_RE = re.compile('[>»→⇒➔➜►▶]')
_DRAFTED_AGAIN_RE = re.compile('(?:\\s+|(?<=[א-ת.!?,…"\'״]))(?:-+>|=>|→)\\s*')


def _alike(old, new):
    import difflib
    return difflib.SequenceMatcher(None, ' '.join(old), ' '.join(new), False).ratio()


def _pieces(text):
    """How many pieces with words in them the marks and arrows of `text` make."""
    return sum(1 for piece in re.split('[.!?…,;:]+|-+>|=>|→', text) if re.search(r'\w', piece))


def _settled_line(line, sourced, more):
    """`line` with only the last of the versions the model wrote in it, None when
    it holds no more than one. `sourced`: its source is there, without an arrow;
    `more`: and the cue has more pieces than that ("Where? There." -> "איפה? ->
    שם." is two sentences with an arrow between them, not one written twice)."""
    lead = _LINE_LEAD_RE.match(line).group(0)
    cuts = list(_DRAFTED_AGAIN_RE.finditer(line))
    if not cuts:
        return None
    before = line[cuts[-2].end() if len(cuts) > 1 else len(lead):cuts[-1].start()]
    last = line[cuts[-1].end():]
    words, new = list(_HE_WORDS_RE.finditer(before)), _HE_WORDS_RE.findall(last)
    if (not new or re.search('[A-Za-z]{2}', _plain(last)) or last.count('(') != last.count(')')
            or last.count('[') != last.count(']')):
        return None                 # a note of its working: another matter (_inline_reasoning)
    old = [m.group(0) for m in words]
    if not old:
        # "(Cheryl's got fire inside her.) -> ...": the source line, then its Hebrew
        if len(_LATIN_ECHO_WORD_RE.findall(_plain(before))) < (1 if more else 3):
            return None
    else:
        alike = _alike(old[-len(new) - 1:], new)
        ended = any(_plain(line[:m.start()]).rstrip().endswith(_LINE_ENDS) for m in cuts)
        # Without its source line it must look like one: "ט.ס -> אדריאן" is a line
        # of credits, "יציאה צפונית -> יציאה דרומית" a sign.
        if not (ended and more or alike >= .6 if sourced else
                ended and alike >= .5 or len(old) >= 3 and alike >= .9):
            return None
        if len(new) < .7 * len(old):
            # only its end was written again: "...מדבר ככה, אולי מישהו היה מסתדר. -> אולי מישהו היה מסיים."
            at = [i for i, word in enumerate(old) if word == new[0] and abs(len(old) - i - len(new)) <= 2]
            if at:
                last = before[:words[at[-1]].start()] + last
            elif len(new) < .4 * len(old):
                last = before
    if re.match(r'\s*<', last) or '</' in before and '</' not in last:
        lead = re.sub('<[^>]*>', '', lead)          # (the older version's own)
    if _END_MARK_RE.search(_LINE_LEAD_RE.match(last).group(0)):
        lead = re.sub(r'(<[^>]*>|\{[^}]*\})|[.,!?:;…]', r'\1', lead)      # (it brings its own)
    if '-' in lead or _plain(last).endswith(' -'):
        last = re.sub(r'^([\s%s]*)-\s*' % re.escape(_INVISIBLE_BIDI), r'\1', last)
    return lead + last.lstrip()


def _whole_cue_again(above, row, settled):
    """Whether `settled`, the last version in the line `row`, is the whole cue
    written again: it begins with what the lines `above` it say, and is not just
    `row` put right. Another speaker's line above is never part of it."""
    words = _HE_WORDS_RE.findall
    said, new = words(' '.join(above)), words(settled)
    own = words(row[:[m.start() for m in _DRAFTED_AGAIN_RE.finditer(row)][-1]])
    return (len(said) >= 2 and not any(_SPEAKER_LINE_RE.search(_plain(l)) for l in above)
            and _alike(said, new[:len(said)]) >= .8 > _alike(own[-len(new) - 1:], new))


def settle_redrafts(text, source=None):
    """The model corrects itself now and then, and writes both: "הוא גרים כאן. ->
    הוא גר כאן." (up to five versions in a row). Only the last one stays; the
    cue's other lines are left as they are. `source`: the source subtitle, or a
    callable returning it (read only for a text with an arrow). A cue whose
    source line has an arrow is not touched, and where it has none the versions
    need not be alike. Never raises.

    0.3.139: 18 different lines in 12 of the 253 Hebrew files a test Kodi had
    kept, six of those files from the community pool."""
    try:
        if not any(_SOURCE_ARROW_RE.search(l) and not _TIMECODE_RE.match(l.strip())
                   for l in (text or '').split('\n')):
            return text
        if callable(source):
            source = source()
        blocks, changed = parse_blocks(text), False
        sources = aligned_source_texts(parse_blocks(source) if source else [], blocks)
        for i, block in enumerate(blocks):
            rows, lines = block.split('\n'), []
            if len(rows) < 3 or not _TIMECODE_RE.match(rows[1].strip()) or _ARROW_SIGN_RE.search(_plain(sources[i])):
                continue
            sourced = bool(sources[i].strip())
            more = sourced and (_pieces(_plain('\n'.join(rows[2:])))
                                > _pieces(_SOURCE_NAME_RE.sub(r'\1', _plain(sources[i]))))
            for row in rows[2:]:
                settled = _settled_line(row, sourced, more)
                if settled is not None:
                    if _whole_cue_again(lines, row, settled):
                        settled = ''.join(_MARKUP_RE.findall(_LINE_LEAD_RE.match(lines[0]).group(0))) + settled
                        lines = []
                    row, changed = settled, True
                lines.append(row)
            blocks[i] = '\n'.join(rows[:2] + lines)
        return stitch_blocks(blocks) if changed else text
    except Exception:
        return text


_QUOTED_LINE_RE = re.compile('^["“”״](.+)["“”״]([.!?,…]*)$')
_LINE_LEAD_PUNCT_RE = re.compile('^([.,!?…]+)(?=[א-ת]|\\s*(?:-+>|=>|→|[\\[(]))')
_OPEN_QUOTE_END_RE = re.compile('(?:^|\\s)["“”״\']\\s*$')
_SENTENCE_END = tuple('.!?…')


def _first_of_drafts(line):
    """(line, how): the first of drafts side by side in `line` -- how is ''
    (none), 'sentence' (whole sentences, or a slash closing the line) or
    'word' (a word or phrase swapped mid-sentence: "הקיתארה / הנבל הנהדרת",
    no draft of the whole line to take)."""
    stripped = line.rstrip()
    if stripped.endswith(' /') and _HEB_RE.search(stripped):
        return stripped[:-2].rstrip(), 'sentence'
    m = _DRAFTS_RE.search(line)
    if not m:
        return line, ''
    first = line[:m.start() + m.group(0).index('/')].rstrip()
    return first, ('sentence' if first.rstrip('"\'״').endswith(_SENTENCE_END) else 'word')


def _reasoning_note(text):
    """Whether `text` is one bracketed note of working: "(Drella is female)"."""
    return bool(_EDITORIAL_FRAGMENT_RE.fullmatch(text.strip())
                and (_EDITORIAL_ACTION_RE.search(text) or _REASONING_FRAGMENT_RE.search(text)
                     or _REASONING_INLINE_RE.search(text)))


def _cut_working(line):
    """`line` up to where working begins in it: an English phrase, an arrow,
    English prose or a bracketed note (and the bracket left dangling)."""
    cut = line
    for pattern in (_REASONING_INLINE_RE, _DRAFT_CUT_RE):
        m = pattern.search(cut)
        if m:
            cut = cut[:m.start()]
    for m in _EDITORIAL_FRAGMENT_RE.finditer(cut):
        if (_EDITORIAL_ACTION_RE.search(m.group(0))
                or _REASONING_FRAGMENT_RE.search(m.group(0))):
            cut = cut[:m.start()]
            break
    return cut.rstrip().rstrip('([*').rstrip()


# A dialogue line: a dash in front (not an arrow, not a dash alone) or, as
# 'reverse' writes it, after the line.
_SPEAKER_LINE_RE = re.compile(r'^\s*-(?!-*>)\s*\S|\S\s+-\s*$')
# "PERRY: ..." / "- Narrator: ..." in a source line: a name, not words said.
_SOURCE_NAME_RE = re.compile(r"(?m)^(\s*(?:-\s*)?)[A-Z][A-Za-z0-9 .'\-]{0,30}:\s+")


def _speakers(text):
    return sum(1 for l in text.split('\n') if _SPEAKER_LINE_RE.search(l))


def _cue_speakers(lines):
    """Dialogue lines a leaked cue had before its working: its lines up to
    the first working line, or through the first line stating an answer."""
    head = []
    for line in lines:
        if _reasoning_line(line):
            break
        head.append(line)
        if _ANSWER_MARK_RE.search(line):
            break
    return _speakers('\n'.join(head))


def _complete_answer(answer, source='', speakers=0):
    """Whether `answer` can stand for the whole cue: Hebrew, no quote or
    bracket left open (a piece cut out of a note: "אין לך)", 'הוא כתב "'),
    and as many dialogue lines as the cue's source line -- or, without one,
    as the cue had before its working (`speakers`) -- and, with the source
    line, not a fragment of it (under 40% of its words, names left out)."""
    if not answer or not _HEB_RE.search(answer):
        return False
    if answer.count('(') != answer.count(')') or answer.count('[') != answer.count(']'):
        return False
    # a quote opened and cut off at once; one that opens or closes a
    # quotation spanning cues ('יקבל מענה."') is fine
    if _OPEN_QUOTE_END_RE.search(answer):
        return False
    if not source:
        return speakers < 2 or _speakers(answer) == speakers
    source = _SOURCE_NAME_RE.sub(r'\1', _plain(source))
    if _speakers(source) > 1 and _speakers(answer) != _speakers(source):
        return False
    words = len(_LATIN_ECHO_WORD_RE.findall(source))
    return words < 4 or len(answer.split()) >= 0.4 * words


def reasoning_final_answer(body, source=''):
    """The line a leaked cue's working settled on: the Hebrew after its last
    "Let's use:" / "Hebrew:" / arrow -- not one inside a bracketed note
    ("(Emily is female -> אין לך)" is working, not the answer), unless the
    note closes right after it ("(..., let's keep it accurate:)") -- cut where
    a note starts on its line. '' when there is none, or when it is not a
    whole answer (_complete_answer; `source`: the cue's source line)."""
    plain = '\n'.join(_plain(l) for l in body.split('\n'))
    spans = [(m.start(), m.end()) for m in _EDITORIAL_FRAGMENT_RE.finditer(plain)]
    starts = []
    for m in _ANSWER_MARK_RE.finditer(plain):
        inside = [s for s in spans if s[0] < m.start() < s[1]]
        if not inside:
            starts.append(m.end())
        elif plain[m.end():inside[0][1]].strip() in (')', ']'):
            starts.append(inside[0][1])
    # A note that ends its line, with the corrected line after it:
    # "ע/ עוררת ...? (Wait, Drella is speaking to Lorelai, ...)\n?האם לא רצית ..."
    # -- not when both are dialogue lines: that is the next speaker.
    for a, b in spans:
        line_end = plain.find('\n', b)
        if (line_end > 0 and not plain[b:line_end].strip(' .*')
                and _reasoning_note(plain[a:b])
                and not (_SPEAKER_LINE_RE.search(plain[plain.rfind('\n', 0, a) + 1:line_end])
                         and _SPEAKER_LINE_RE.search(plain[line_end + 1:].split('\n')[0]))):
            starts.append(line_end)
    if not starts:
        return ''
    start = max(starts)
    line_start = plain.rfind('\n', 0, start) + 1
    lead = _LINE_LEAD_PUNCT_RE.match(plain[line_start:].strip())
    keep = []
    for i, line in enumerate(plain[start:].split('\n')):
        line = line.strip().strip('*').strip()
        cut = _cut_working(line)
        working = cut != line
        cut, how = _first_of_drafts(cut)
        if how == 'word':
            return ''
        m = _QUOTED_LINE_RE.match(cut.strip())
        if m:
            cut = m.group(1) + ('' if m.group(1).endswith(tuple('.!?,…')) else m.group(2))
        if not _HEB_RE.search(cut):
            if keep:
                break
            continue
        if i == 0 and lead and not cut.endswith(tuple('.!?,…')):
            # the RTL fix moved this line's end mark to its start
            cut += lead.group(1)
        keep.append(cut.strip())
        if working or how:
            break
    answer = '\n'.join(keep)
    speakers = 0 if source else _cue_speakers(plain.split('\n'))
    return answer if _complete_answer(answer, source, speakers) else ''


def reasoning_free_draft(body, source=''):
    """The Hebrew a leaked cue opened with, before the model's working began:
    the first of drafts side by side (and the next speaker's line after it),
    nothing from a working line or an English note on. '' when no Hebrew
    comes before the working, the drafts differ by a word mid-sentence, or it
    is not a whole answer (_complete_answer)."""
    keep = []
    lines = [_plain(raw).strip() for raw in body.split('\n')]
    for k, plain in enumerate(lines):
        if _reasoning_line(plain):
            break
        cut = _cut_working(plain)
        working = cut != plain
        # only a note ends this speaker's line; the next speaker's follows
        note_only = (working and _reasoning_note(plain[len(cut):].strip().rstrip(' .*'))
                     and _SPEAKER_LINE_RE.search(plain) and k + 1 < len(lines)
                     and _SPEAKER_LINE_RE.search(lines[k + 1])
                     and not _reasoning_line(lines[k + 1]))
        cut, how = _first_of_drafts(cut)
        if how == 'word':
            return ''
        if not _HEB_RE.search(cut):
            break
        if how and plain.endswith(' -') and not cut.endswith('-'):
            cut += ' -'     # the dialogue dash 'reverse' put after the last draft
        keep.append(cut.strip())
        if (working and not note_only) or plain.endswith(' /'):
            break       # the working, or the other draft, goes on from here
    draft = '\n'.join(keep)
    speakers = 0 if source else _cue_speakers(lines)
    return draft if _complete_answer(draft, source, speakers) else ''


def leaked_cue_answer(body, source=''):
    """The model's own Hebrew in a leaked cue: the line its working settled
    on, else the draft it opened with; '' when it wrote no whole Hebrew
    answer. `source`: the cue's source line, when there is one."""
    return reasoning_final_answer(body, source) or reasoning_free_draft(body, source)


_AN_TAG_RE = re.compile(r'^\s*(\{\\an\d\})')


def restyle_like(body, text):
    """`text` with the position tag and whole-cue italics `body` had."""
    m = _AN_TAG_RE.match(body)
    rest = body[m.end():].strip() if m else body.strip()
    if rest.startswith('<i>') and rest.endswith('</i>') and rest.count('<i>') == 1:
        text = '<i>' + text + '</i>'
    return (m.group(1) if m else '') + text


_LATIN_ECHO_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
_LATIN_ECHO_FINITE_VERBS = frozenset((
    'am', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'have', 'has', 'had', 'do', 'does', 'did', 'can', 'could',
    'will', 'would', 'shall', 'should', 'may', 'might', 'must',
))
_SEMANTIC_CLAUSE_SPLIT_RE = re.compile(r'[.!?;,]+|\s+[-–—]\s+')
_NEGATIVE_FUTURE_RE = re.compile(
    r"\b(?:"
    r"i(?:\s+am|['’]m)|"
    r"we(?:\s+(?:are|were)|['’]re)|"
    r"you(?:\s+(?:are|were)|['’]re)|"
    r"he(?:\s+(?:is|was)|['’]s)|"
    r"she(?:\s+(?:is|was)|['’]s)|"
    r"they(?:\s+(?:are|were)|['’]re)"
    r")\s+not\s+(?:going\s+to\s+|gonna\s+)", re.I)
_NEGATIVE_FUTURE_TAIL_EXCEPTION_RE = re.compile(
    r'^(?:not\b|never\b|fail\s+to\b|forget\s+to\b|neglect\s+to\b|'
    r'refuse\s+to\b|be\s+un\w+\b)', re.I)
_NEGATIVE_FUTURE_CONDITIONAL_RE = re.compile(
    r'\b(?:if|unless|until|when|whenever|provided(?:\s+that)?|'
    r'providing(?:\s+that)?|assuming(?:\s+that)?|in\s+case|'
    r'as\s+long\s+as|only\s+if|except\s+(?:if|when))\b', re.I)
# A positive-looking target is not proof by itself: "I'm not going to lie" can
# correctly become "I intend to tell the truth". Require the same concrete
# action on both sides. This intentionally small closed set covers the observed
# high-harm inversion and a few unambiguous equivalents; unknown paraphrases
# abstain rather than consume retries or replace good Hebrew with source text.
_NEGATION_ACTION_EQUIVALENTS = (
    (re.compile(r'^(?:kill|murder|slay)\b', re.I),
     re.compile(r'(?<![א-ת])(?:להרוג|לרצוח|לחסל)(?![א-ת])')),
    (re.compile(r'^(?:hurt|harm|injure)\b', re.I),
     re.compile(r'(?<![א-ת])(?:לפגוע|להכאיב|לפצוע)(?![א-ת])')),
)
_HE_POSITIVE_INTENT_RE = re.compile(
    r'(?<![א-ת])(?:(?:אני|אנחנו|אתה|את|הוא|היא|הם|הן)\s+)?'
    r'(?:הולך|הולכת|הולכים|הולכות|מתכוון|מתכוונת|מתכוונים|מתכוונות|'
    r'עומד|עומדת|עומדים|עומדות)\s+(?:ל|ש)[א-ת]')
_HE_NEGATION_RE = re.compile(
    r'(?<![א-ת])(?:'
    r'ו?(?:ש|כש)?(?:לא|אל)|ו?(?:ללא|בלי)|לעולם\s+לא|'
    r'אינ(?:ני|נו|ך|כם|כן|ו|ה|ם|ן)|אין'
    r')(?![א-ת])')


def generated_editorial_leak_indices(src_blocks, out_blocks, strong_only=False):
    """Indices of generated SRT blocks containing model self-edit prose.

    This is a rejection detector, not a text eraser. The caller retries the
    complete cue; cutting only the parenthesis could leave the known-wrong
    draft before it (the observed negation failure did exactly that).

    A candidate is rejected only when all of these hold:
      * it contains Hebrew, so it is generated target output;
      * an English editorial action sits inside [] or ();
      * the aligned source cue did not itself contain such editorial text.

    The last condition preserves literal dialogue about fixing translations,
    source stage directions and examples. English deliberation and drafts
    side by side count anywhere in the cue, brackets or not. Fully fail-open:
    uncertainty returns no indices and the existing translation path remains
    in control. With no source at all (a cached file whose source is gone)
    every cue is judged as if its source said nothing; strong_only then asks
    more than one English phrase of the inline check (_inline_reasoning).
    """
    try:
        if not out_blocks:
            return []
        sources = aligned_source_texts(src_blocks, out_blocks)
        bad = []
        for index, block in enumerate(out_blocks):
            body = block_text_only(block) or ''
            if not _HEB_RE.search(body):
                continue
            source = sources[index]
            source_clean = re.sub(r'\s+', ' ', source).strip().lower()
            source_is_editorial = bool(_EDITORIAL_ACTION_RE.search(source_clean))
            leaked = False
            for match in _EDITORIAL_FRAGMENT_RE.finditer(body):
                fragment = ''.join(c for c in match.group(0)
                                   if c not in _INVISIBLE_BIDI)
                if not (_EDITORIAL_ACTION_RE.search(fragment)
                        or _REASONING_FRAGMENT_RE.search(fragment)):
                    continue
                fragment_clean = re.sub(
                    r'\s+', ' ', fragment[1:-1]).strip().lower()
                if (source_is_editorial
                        or _REASONING_FRAGMENT_RE.search(source_clean)
                        or (fragment_clean and fragment_clean in source_clean)):
                    continue
                leaked = True
                break
            # A source line that opens the same way ("-> Exit", "Note: ...")
            # makes it dialogue; both sides are cleaned the same way.
            if not leaked and not any(_reasoning_line(l) for l in source.split('\n')):
                arrow = bool(_SOURCE_ARROW_RE.search(source))
                leaked = any(_reasoning_line(l, arrow) for l in body.split('\n'))
            if not leaked:
                leaked = _inline_reasoning(body, source_clean, strong_only)
            if leaked:
                bad.append(index)
        return bad
    except Exception:
        return []


def beside_editorial_leaks(out_blocks, leaked):
    """What the note in the cues `leaked` may have run into, as indices: the
    cues next to each, and any with English words and no Hebrew at all -- a
    model that begins to think aloud in one cue can fill the next one with it,
    and the detector above reads Hebrew cues only."""
    out = set()
    for index in leaked:
        out.update(i for i in (index - 1, index + 1)
                   if 0 <= i < len(out_blocks))
    for index, block in enumerate(out_blocks):
        body = block_text_only(block) or ''
        if not _HEB_RE.search(body) and re.search('[A-Za-z]{2}', body):
            out.add(index)
    return out


# Everything generated_editorial_leak_indices looks for, in one pattern: a
# file with none of it anywhere has no leaked cue. (An arrow, but not the
# one in every timecode line, which may_carry_reasoning leaves out.)
_ANY_REASONING_RE = re.compile('|'.join(p.pattern for p in (
    _REASONING_INLINE_RE, _REASONING_FRAGMENT_RE, _EDITORIAL_ACTION_RE,
    _DRAFTS_RE, _SOURCE_ARROW_RE))
    + r"|let['’]?s\s+(?:check|see|look|fix|correct|verify)\b"
    + r"|(?:hebrew|arabic|english|translation|note|check|correction)\s*:", re.I)


_LATIN_PAIR_RE = re.compile('[A-Za-z]{2}')


def may_carry_reasoning(text):
    """False only when no cue of `text` can be a leak, so a clean cached file
    skips the per-cue scan. Every sign of one has two Latin letters, an arrow
    or a slash, so only the lines with one are searched -- cleaned as the
    scan cleans them, with the lines on either side (drafts side by side can
    break at the slash)."""
    try:
        lines = (text or '').splitlines()
        for i, line in enumerate(lines):
            if not ('/' in line or '>' in line or '→' in line
                    or _LATIN_PAIR_RE.search(line)):
                continue
            if _TIMECODE_RE.match(line.strip()):
                continue
            # each line cleaned on its own, as the scan does ("<3" must not
            # swallow the next line's arrow)
            window = '\n'.join(_plain(l) for l in lines[max(0, i - 1):i + 2]
                               if not _TIMECODE_RE.match(l.strip()))
            if _ANY_REASONING_RE.search(window):
                return True
        return False
    except Exception:
        return True


def aligned_source_texts(src_blocks, out_blocks):
    """The text of the source cue each output block was translated from
    (matched by start time, then by order), '' where there is none."""
    sources = {}
    for block in src_blocks or ():
        start = _block_start(block)
        if start is not None:
            sources.setdefault(start, []).append(block_text_only(block) or '')
    seen = {}
    texts = []
    for block in out_blocks:
        start = _block_start(block)
        occurrence = seen.get(start, 0)
        seen[start] = occurrence + 1
        candidates = sources.get(start, ())
        texts.append(candidates[occurrence] if occurrence < len(candidates) else '')
    return texts


def generated_source_echo_indices(src_blocks, out_blocks):
    """Detect a full English source sentence echoed beside generated Hebrew.

    AI output has appeared as a Hebrew draft followed by ``[and his victim is
    in the wind,]``. The older cleanup only removes non-Hebrew lines *before*
    Hebrew and therefore leaves this trailing form in caches and uploads.

    The existing source-echo cleanup already removes leading English safely.
    This detector targets the surviving shape only: an exact English sentence
    appears *after* generated Hebrew, either on its own line or in brackets.
    It requires the observed continuation shape (source ends in comma, semicolon
    or colon), at least six words, an English finite/auxiliary verb, a
    monolingual and unquoted source, and non-title-like casing. Ordinary complete
    sentences, quoted literals, short codes and untranslated-only cues abstain.
    """
    try:
        if not src_blocks or not out_blocks:
            return []
        sources = {}
        for block in src_blocks:
            start = _block_start(block)
            if start is not None:
                sources.setdefault(start, []).append(block_text_only(block) or '')
        seen = {}
        bad = []
        for index, block in enumerate(out_blocks):
            body = block_text_only(block) or ''
            if not _HEB_RE.search(body):
                continue
            start = _block_start(block)
            occurrence = seen.get(start, 0)
            seen[start] = occurrence + 1
            candidates = sources.get(start, ())
            if occurrence >= len(candidates):
                continue
            source_text = candidates[occurrence]
            source_stripped = source_text.strip()
            if (_HEB_RE.search(source_text)
                    or any(mark in source_text for mark in ('"', '“', '”', '«', '»'))
                    or not source_stripped.endswith((',', ';', ':'))):
                continue
            source_tokens = _LATIN_ECHO_WORD_RE.findall(source_text)
            source_words = tuple(
                word.lower().replace('’', "'") for word in source_tokens)
            if (len(source_words) < 6
                    or not _LATIN_ECHO_FINITE_VERBS.intersection(source_words)):
                continue
            title_case_words = sum(
                bool(word and word[0].isupper()) for word in source_tokens)
            if title_case_words * 5 >= len(source_tokens) * 3:
                continue
            first_hebrew = _HEB_RE.search(body).start()
            fragments = []
            cursor = 0
            for line in body.splitlines(True):
                line_text = line.rstrip('\r\n')
                if cursor > first_hebrew:
                    fragments.append(line_text)
                cursor += len(line)
            fragments.extend(
                match.group(0)[1:-1]
                for match in _EDITORIAL_FRAGMENT_RE.finditer(body)
                if match.start() > first_hebrew
            )
            for fragment in fragments:
                if _HEB_RE.search(fragment):
                    continue
                fragment_words = tuple(
                    word.lower().replace('’', "'")
                    for word in _LATIN_ECHO_WORD_RE.findall(fragment))
                if fragment_words == source_words:
                    bad.append(index)
                    break
        return bad
    except Exception:
        return []


def generated_negation_loss_indices(src_blocks, out_blocks):
    """Detect one narrow, high-confidence polarity-loss suspicion.

    The observed catastrophic result translated ``I'm not gonna kill`` as
    ``אני הולכת להרוג``. General negation counting is unsafe in translation, so
    this detector does much less: source and target must have the same number of
    local clauses; one source clause must contain an explicit negative
    ``not going to/gonna`` future; and the corresponding Hebrew clause must use
    a positive intent construction (``הולך/מתכוון/עומד ל...``) with no Hebrew
    negation. Double-negative/negative-raising tails and conditional source
    cues abstain: Hebrew may preserve their meaning with a positive main verb
    plus ``רק אם``/``עד ש``, so same-action wording is not proof of inversion.

    It returns block indices for retry, never edits text. Anything ambiguous is
    ignored and remains under the ordinary source-fidelity checks.
    """
    try:
        if not src_blocks or not out_blocks:
            return []
        sources = {}
        for block in src_blocks:
            start = _block_start(block)
            if start is not None:
                sources.setdefault(start, []).append(block_text_only(block) or '')
        seen = {}
        bad = []
        for index, block in enumerate(out_blocks):
            target = block_text_only(block) or ''
            if not _HEB_RE.search(target):
                continue
            start = _block_start(block)
            occurrence = seen.get(start, 0)
            seen[start] = occurrence + 1
            candidates = sources.get(start, ())
            if occurrence >= len(candidates):
                continue
            source = candidates[occurrence]
            # Real SRT contractions have no spaces, but the OPUS tokenizer used
            # by a prior audit produced "I 'm". Normalising here makes the
            # invariant independent of that serialization defect.
            source = re.sub(r"\s+(['’])\s*", r'\1', source)
            # Final Kodi-ready subtitles may wrap a cue in RLE/PDF controls.
            # They are presentation metadata, not semantic clauses; leaving the
            # closing PDF after a full stop creates a spurious third clause and
            # silently disables this gate on the exact delivered artifact.
            source = ''.join(c for c in source if c not in _INVISIBLE_BIDI)
            target = ''.join(c for c in target if c not in _INVISIBLE_BIDI)
            if _NEGATIVE_FUTURE_CONDITIONAL_RE.search(source):
                continue
            source_clauses = [part.strip() for part in
                              _SEMANTIC_CLAUSE_SPLIT_RE.split(source)
                              if part.strip()]
            target_clauses = [part.strip() for part in
                              _SEMANTIC_CLAUSE_SPLIT_RE.split(target)
                              if part.strip()]
            if len(source_clauses) != len(target_clauses):
                continue
            for source_clause, target_clause in zip(source_clauses, target_clauses):
                match = _NEGATIVE_FUTURE_RE.search(source_clause)
                if not match:
                    continue
                tail = source_clause[match.end():].lstrip()
                if _NEGATIVE_FUTURE_TAIL_EXCEPTION_RE.match(tail):
                    continue
                same_action = any(
                    source_action.search(tail)
                    and target_action.search(target_clause)
                    for source_action, target_action
                    in _NEGATION_ACTION_EQUIVALENTS)
                if (same_action
                        and _HE_POSITIVE_INTENT_RE.search(target_clause)
                        and not _HE_NEGATION_RE.search(target_clause)):
                    bad.append(index)
                    break
        return bad
    except Exception:
        return []


def generated_output_blocks(src_blocks, response, fill_missing=False):
    """Shape untrusted model output to the exact requested source slots.

    Returns ``(blocks, missing_before_fallback, integrity_rejections)``. Only
    source start-times and multiplicity are admitted, isolated timing typos are
    repaired by restore_block_timings, and high-confidence generated-output
    violations are rejected. With ``fill_missing=True`` every rejected/missing
    slot receives its original source block so progressive display and final
    assembly cannot lose a cue.
    """
    try:
        parsed = parse_blocks(response)
        # Establish source ownership before semantic rejection. The model may
        # mistype one timestamp while retaining the declared SRT index and both
        # neighbours; restore_block_timings can safely pin that cue. Running the
        # detectors first would miss the cue because its wrong timestamp has no
        # source owner, then accept it immediately after the repair.
        restored = restore_block_timings(src_blocks, parsed)
        rejected = sorted(set(
            generated_editorial_leak_indices(src_blocks, restored)
            + generated_source_echo_indices(src_blocks, restored)
            + generated_negation_loss_indices(src_blocks, restored)))
        if rejected:
            rejected_set = set(rejected)
            restored = [block for index, block in enumerate(restored)
                        if index not in rejected_set]
        aligned = align_blocks(src_blocks, restored)
        missing = missing_blocks(src_blocks, aligned)
        if fill_missing and missing:
            aligned = align_blocks(src_blocks, aligned, missing)
        return aligned, missing, len(rejected)
    except Exception:
        # This function is the final ownership gate before output reaches Kodi.
        # An internal helper failure must not turn that gate into a pass-through.
        # During final assembly retain the complete source; during an earlier
        # rung report every source cue as missing so the normal retry ladder can
        # still recover a Hebrew result.
        try:
            source = list(src_blocks or [])
        except Exception:
            source = []
        return (source if fill_missing else []), source, 0


def normalize_glyphs(text):
    """Fold the text to characters the build's fonts can actually draw.

    Reported as "a square instead of one letter, mid-word" -- a box is the
    player saying it has no glyph for that codepoint. The usual culprit is a
    Hebrew PRESENTATION FORM: U+FB1D-U+FB4F holds precomposed letter+niqqud and
    ligature variants (U+FB1D is yod-with-hiriq, which looks like a plain yod
    and is not one), and the fonts shipped here do not cover that block. NFC
    normalisation decomposes those back to ordinary letters, so the same word
    renders with the ordinary glyph the font does have.

    NFC alone is not enough for all of them. It leaves the WIDE letters
    (U+FB21-FB28), ALTERNATIVE AYIN (U+FB20), ALTERNATIVE PLUS (U+FB29) and
    LIGATURE ALEF LAMED (U+FB4F) exactly as they are -- those are compatibility
    forms, not canonical ones, so only NFKC folds them. NFKC is applied to that
    block ALONE and nothing else: run over the whole text it would also rewrite
    unrelated characters a subtitle may legitimately contain (the fi ligature,
    fullwidth forms, superscripts, '½' into '1/2'), which is a different and
    unwanted change. Per-character on U+FB1D-FB4F it can only ever turn a
    Hebrew presentation form into the ordinary Hebrew letters it stands for.

    Also drops zero-width and bidi-control characters. They are invisible by
    definition, so removing them cannot change what a correct line looks like,
    and they are the other thing that shows up as a box.

    Applies to ANY subtitle, whatever produced it: it only ever replaces a
    character with the canonical spelling of that same character. Never raises.

    ORDER MATTERS. The invisible set includes RLE/PDF, which is deliberate --
    _fix_one_text_line strips them too, and that is what makes the rtl_base wrap
    idempotent. But it means this must run BEFORE fix_rtl_punctuation, never
    after: run it after and it removes the very wrap that call just added,
    silently undoing the RTL fix for every line. Both callers order it that way
    and test_wiring pins it.
    """
    if not text:
        return text
    try:
        import unicodedata
        out = unicodedata.normalize('NFC', text)
        if _HEB_PRESENTATION_RE.search(out):
            out = _HEB_PRESENTATION_RE.sub(
                lambda m: unicodedata.normalize('NFKC', m.group(0)), out)
        out = _INVISIBLE_RE.sub('', out)
        return out
    except Exception:
        return text


def strip_source_echo(text):
    """Drop source-language lines the model emitted above its own translation.

    Reported as three English lines followed by three Hebrew ones inside a
    single cue. The model occasionally answers with the original AND the
    translation stacked; it is not deterministic, which is why the same title
    can come back clean on a second run and why a copy fetched from the pool
    (a different run, by a different user) can be clean while a local one is
    not. Nothing on either side removed it.

    Narrow on purpose, in the same spirit as strip_leaked_arabic: a cue is only
    touched when its leading lines carry NO Hebrew at all and a later line
    DOES. That is the echo shape and nothing else -- the Hebrew is always the
    part that survives, so a cue can never become empty, and a subtitle with no
    Hebrew in it (a foreign cue, a sign, a song credit, a line the model
    declined to translate) is never altered, because there is no Hebrew line
    for the non-Hebrew ones to be an echo OF. A line with any Hebrew in it
    counts as Hebrew, so 'נולדתי בChina' is never a candidate either.

    WHAT THIS CAN COST, stated plainly rather than left to be discovered. The
    shape is a heuristic, and these are indistinguishable from an echo:

      * a cue the model translated only PARTLY -- one line rendered, one left
        in the source language;
      * a leading line that is legitimately not Hebrew and not a duplicate --
        a brand name ('STARBUCKS'), an on-screen clock ('12:00 PM'), a chyron.

    Numeric values absent from the Hebrew and quoted literals now veto deletion.
    Unquoted nonnumeric names can still be indistinguishable from an echo. The bet
    is that inside OUR OWN model's output -- which is all this ever sees, via
    the ai_output gate -- a non-Hebrew line sitting directly above a Hebrew one
    is overwhelmingly the echo defect rather than any of the above. Cues with
    no Hebrew, the far more common way untranslated text survives, are exempt
    entirely. Two things are refused outright because the damage would exceed
    the defect: emptying a cue, and orphaning a styling tag.

    Never raises into the caller.

    Cues are separated by scanning for blank lines rather than by splitting on
    '\\n\\n', because SRT is conventionally a CRLF format and in a CRLF file the
    cue separator is '\\r\\n\\r\\n' -- which contains no '\\n\\n' at all. Splitting
    on the literal would hand the whole file back as ONE cue, and the fix would
    then apply to the first cue only and silently skip every echo after it. The
    only caller today reads in text mode, so it never sees a '\\r'; this does not
    depend on that staying true. A line keeps whatever '\\r' it arrived with, so
    the file's line endings come back exactly as they went in.
    """
    if not text:
        return text
    try:
        if not _HEB_RE.search(text):
            return text
        lines = text.split('\n')
        out, cue, changed = [], [], False

        def _flush(cue):
            # Keep the index + timecode lines exactly as they are; the cue body
            # is whatever follows the '-->' line.
            head = 0
            for i, ln in enumerate(cue):
                if '-->' in ln:
                    head = i + 1
                    break
            body = cue[head:]
            if len(body) < 2 or not any(_HEB_RE.search(l) for l in body):
                return cue, False
            first_heb = next(i for i, l in enumerate(body)
                             if _HEB_RE.search(l))
            # Only a LEADING run of non-Hebrew lines counts as an echo. There is
            # no blank-line check here because a blank line cannot reach this
            # point: blanks delimit cues in the loop below, so every line in
            # `cue` is real text. Layout is preserved by never entering a cue
            # that a blank line already ended.
            #
            # A lead line that is PURE MARKUP is not an echo and must not go.
            # '<i>' on its own line above a Hebrew line is formatting, and
            # dropping it strands the matching '</i>' below -- which does not
            # merely lose a line, it corrupts the styling of everything after
            # it. Anything with real text left after tags are removed is still
            # a candidate; only the empty ones veto the cue.
            lead = body[:first_heb]
            if lead and all(_MARKUP_RE.sub('', l).strip() for l in lead):
                removed='\n'.join(lead);kept='\n'.join(body[first_heb:])
                if not _self_contained_markup(removed):return cue, False
                # A clock, amount or identifier is content, even above Hebrew.
                from collections import Counter
                numbers=lambda value:Counter(re.findall(r'\d+(?:[.,:/-]\d+)*',value))
                if numbers(removed)-numbers(kept):return cue, False
                # Quoted foreign text may be a literal/password, not an echo.
                if any(m.group(0)[:1] in ('"','“','«') for m in _PROTECTED_RE.finditer(removed)):
                    return cue, False
                return cue[:head] + body[first_heb:], True
            return cue, False

        for ln in lines:
            if ln.strip():
                cue.append(ln)
                continue
            kept, hit = _flush(cue)
            out.extend(kept)
            out.append(ln)          # the separator, '\r' and all
            cue, changed = [], changed or hit
        kept, hit = _flush(cue)
        out.extend(kept)
        changed = changed or hit
        return '\n'.join(out) if changed else text
    except Exception:
        return text
