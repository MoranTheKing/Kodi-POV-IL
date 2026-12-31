"""An add-on that came into an open Kodi has its texts at once (Wizard 0.5.123).

Kodi reads the texts of an add-on when it starts, or when its own installer brings the add-on. One that our build lays
into its folder while Kodi is open gets an empty text for every number until the next start: whoever added Otaku in the
Kodi 22 app saw "airing_calendar" and "trending" where the names of its menu belong (31 Dec 2026).

So while Kodi has none, the add-on's own English file is asked. It is read once in a run, and never when Kodi knows them.
"""
import os
import re

PIECE = r'"((?:[^"\\]|\\.)*)"'
ONE = re.compile(r'msgctxt\s+"#(\d+)"\s+msgid\s+((?:"(?:[^"\\]|\\.)*"\s*)+)')
FILE = os.path.join('resources', 'language', 'resource.language.en_gb', 'strings.po')
SIGNS = {'n': '\n', 't': '\t', 'r': ''}


def read(folder):
    """{number: English text} of the add-on in this folder; nothing where there is no such file."""
    try:
        with open(os.path.join(folder, FILE), encoding='utf-8') as f:
            found = [(number, ''.join(re.findall(PIECE, lines))) for number, lines in ONE.findall(f.read())]        # (a long text stands in several lines)
    except (OSError, ValueError):
        return {}
    return {int(number): re.sub(r'\\(.)', lambda sign: SIGNS.get(sign.group(1), sign.group(1)), text) for number, text in found}


def with_own(kodi, folder):
    """kodi: the add-on's getLocalizedString. The same question, with an answer also where Kodi has none yet."""
    own = []

    def text(number):
        said = kodi(number)
        if said:
            return said
        if not own:
            own.append(read(folder))
        return own[0].get(number) or said
    return text
