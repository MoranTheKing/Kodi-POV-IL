"""A cue's second line from an embedded MKV text track (field report, 28 Nov 2026).

A Dexter episode translated from the video's own English track came out with
only the FIRST line of every two-line cue, and with no entry at all where the
first line was a speaker tag ("[Charley]" / "What I have is an offer.").

The track stores the two lines with CR LF between them. The extracted text kept
the CR, so the file written from it on Windows held CR CR LF. Read back, that is
a blank line inside the cue: the second line became a block with no timecode
and was dropped before the translation was asked for.
"""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'service.subtitles.kodipovilai/resources/lib'


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, LIB / filename)
    module = importlib.util.module_from_spec(spec)
    stubs = {n: types.ModuleType(n) for n in ('xbmc', 'xbmcaddon', 'xbmcvfs', 'xbmcgui')}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


EXTRACT = load('embedded_crlf_lines_test', 'embedded_extract.py')
SRT = load('embedded_crlf_lines_srt', 'srt.py')

CUES = [b'Well, that\r\nconfirms that you definitely',
        b'need reading glasses.',
        b'[Charley]\r\n<i>What I have is an offer.</i>',
        b"I'm here to help\rtie up some loose ends.",
        b'- Hey.\r\n<i>- ...as a facilitator.</i>']


def extracted():
    entries = [(1000 * (2 * i + 1), 1500, frame) for i, frame in enumerate(CUES)]
    return EXTRACT._entries_to_srt(entries, 1.0, 0.0, 'S_TEXT/UTF8')


class CrLfInsideACue(unittest.TestCase):
    def test_a_frame_keeps_both_lines_with_one_line_break(self):
        for codec in ('S_TEXT/UTF8', 'S_TEXT/WEBVTT'):
            self.assertEqual(EXTRACT._decode_frame(CUES[0], codec),
                             'Well, that\nconfirms that you definitely')
        self.assertEqual(EXTRACT._decode_frame(CUES[3], 'S_TEXT/UTF8'),
                         "I'm here to help\ntie up some loose ends.")

    def test_the_extracted_subtitle_has_no_carriage_return(self):
        self.assertNotIn('\r', extracted())

    def test_written_on_windows_and_read_back_every_line_is_translated(self):
        # translate.py writes embedded_<lang>.srt in text mode; newline='\r\n'
        # is what text mode does on Windows. It reads the source back in text
        # mode, then prepares it exactly as _prepare_source does.
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'embedded_en.srt')
            with open(path, 'w', encoding='utf-8', newline='\r\n') as f:
                f.write(extracted())
            with open(path, 'rb') as f:
                self.assertNotIn(b'\r\r\n', f.read())
            with open(path, 'r', encoding='utf-8') as f:
                back = f.read()
        prepared = SRT.strip_hi_annotations(
            SRT.merge_same_time_cues(SRT.strip_vtt_class_tags(back)), keep_speaker_prefixes=True)
        bodies = [[line for line in block.split('\n')[2:] if line.strip()]
                  for block in SRT.parse_blocks(prepared)]
        self.assertEqual(bodies, [
            ['Well, that', 'confirms that you definitely'],
            ['need reading glasses.'],
            ['<i>What I have is an offer.</i>'],
            ["I'm here to help", 'tie up some loose ends.'],
            ['- Hey.', '<i>- ...as a facilitator.</i>']])


if __name__ == '__main__':
    unittest.main()
