"""Onyx 5.0.10: whoever stops a film to look at something on the screen gets the picture itself.

The scene of a stopped film stays the default. The player's bar, opened while the film stands and closed again,
leaves the clean picture until the film goes on; a switch in Onyx's settings takes the scene away for good.
"""
import re
import unittest
import zipfile
from pathlib import Path

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
FIVE = 'Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(povil_pause),5)'
CLEAN = 'String.IsEmpty(Window(home).Property(five.clean))'


def _xml(name):
    return (SKIN / 'xml' / name).read_text(encoding='utf-8')


class TheCleanPicture(unittest.TestCase):
    def test_every_place_that_knows_the_scene_asks_for_the_word(self):
        """The scene, what is read aloud about it, and the seek bar of the first five seconds."""
        seen = 0
        for path in (SKIN / 'xml').glob('*.xml'):
            text = path.read_text(encoding='utf-8')
            for m in re.finditer(r'(!?)' + re.escape(FIVE), text):
                rest = text[m.end():m.end() + 140]
                self.assertTrue(rest.startswith(' + ' + CLEAN), path.name)
                if not m.group(1):
                    self.assertTrue(rest.startswith(' + ' + CLEAN + ' + !Skin.HasSetting(PauseClean)'), path.name)
                seen += 1
        self.assertGreaterEqual(seen, 3)

    def test_the_bar_says_it_only_while_the_film_stands(self):
        osd = _xml('VideoOSD.xml')
        self.assertIn('<onload condition="Player.Paused">SetProperty(five.clean,1,home)</onload>', osd)
        self.assertEqual(osd.count('five.clean'), 1)

    def test_the_word_goes_when_a_pause_begins_and_when_it_ends(self):
        text = _xml('Timers.xml')
        timer = text[text.index('<name>povil_pause</name>'):]
        timer = timer[:timer.index('</timer>')]
        self.assertIn('<onstart>ClearProperty(five.clean,home)</onstart>', timer)
        self.assertIn('<onstop>ClearProperty(five.clean,home)</onstop>', timer)

    def test_the_switch_is_on_from_the_start(self):
        text = _xml('SkinSettings.xml')
        self.assertEqual(text.count('id="3992"'), 1)
        part = text[text.index('id="3992"'):][:500]
        self.assertIn('Skin.ToggleSetting(PauseClean)', part)
        self.assertIn('<selected>!Skin.HasSetting(PauseClean)</selected>', part)

    def test_the_scene_tells_how(self):
        text = _xml('VideoFullScreen.xml')
        scene = text[text.index('id="8700"'):]
        self.assertIn('לוחצים OK ואז חזרה', scene)
        self.assertIn('נוגעים במסך פעמיים', scene)

    def test_the_looks_before_learn_it_too(self):
        for name in ('onyx4.zip', 'onyx3.zip', 'classic.zip'):
            with zipfile.ZipFile(SKIN / 'looks' / name) as z:
                for member in z.namelist():
                    if member.endswith('.xml'):
                        text = z.read(member).decode('utf-8')
                        for m in re.finditer(re.escape(FIVE), text):
                            self.assertTrue(text[m.end():].startswith(' + ' + CLEAN), (name, member))
                # the switch stands only where there is a scene to switch off (only Onyx 4 of the looks before)
                scene = FIVE in z.read('xml/VideoFullScreen.xml').decode('utf-8')
                self.assertEqual('PauseClean' in z.read('xml/SkinSettings.xml').decode('utf-8'), scene, name)
                self.assertEqual(scene, name == 'onyx4.zip')


if __name__ == '__main__':
    unittest.main()
