"""The arrows of the home, as Kodi follows them: which control has the eye, what a key does there, and what is shown for it.

Only what the skin itself says is read here (Home.xml, its includes and its variables); a condition nobody has made true is false."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

XML = Path(__file__).resolve().parents[1] / 'skin.povil.onyx/xml'
ROWS = {'movies': range(5011, 5018), 'tv': range(5021, 5028), 'continue': range(5101, 5104), 'israeli': range(5031, 5034),
        'live': range(5041, 5044), 'kids': range(5051, 5057), 'favourites': range(5061, 5069), 'hub': range(5091, 5100)}
KEYS = {'Down': 'ondown', 'Up': 'onup', 'Back': 'onback'}


def tokens(condition):
    """The signs [ ] + | ! and between them the bare questions, whatever stands in their own brackets."""
    out, k = [], 0
    while k < len(condition):
        c = condition[k]
        if c in '[]+|!':
            out.append(c)
            k += 1
        elif c.isspace():
            k += 1
        else:
            start, deep = k, 0
            while k < len(condition) and (deep or condition[k] not in '[]+|!') or condition[start:k] == '$EXP':
                deep += {'(': 1, '[': 1, ')': -1, ']': -1}.get(condition[k], 0)
                k += 1
                if condition.startswith('$EXP', start) and k > start + 5 and not deep:
                    break
            out.append(condition[start:k].strip())
    return out


def read(condition):
    """What Kodi makes of a condition: ('|' or '+', the parts), ('!', one part) or a bare question. + binds before |, ! before both."""
    left = tokens(condition)

    def either():
        parts = [both()]
        while left and left[0] == '|':
            left.pop(0)
            parts.append(both())
        return parts[0] if len(parts) == 1 else ('|', parts)

    def both():
        parts = [one()]
        while left and left[0] == '+':
            left.pop(0)
            parts.append(one())
        return parts[0] if len(parts) == 1 else ('+', parts)

    def one():
        t = left.pop(0)
        if t == '!':
            return '!', [one()]
        if t == '[':
            inner = either()
            if left.pop(0) != ']':
                raise ValueError(condition)
            return inner
        if t in ']+|':
            raise ValueError(condition)
        return t
    whole = either()
    if left:
        raise ValueError(condition)
    return whole


class Skin:
    """What does not change from one press to the next."""

    def __init__(self):
        self.root = ET.parse(XML / 'Home.xml').getroot()
        self.group = {c: p for p in self.root.iter() for c in p}
        self.controls = {}
        for c in self.root.iter('control'):
            self.controls.setdefault(c.get('id'), c)
        more = ET.parse(XML / 'Includes_POVIL_Home.xml').getroot()
        self.variables = {v.get('name'): [(x.get('condition') or '', x.text or '') for x in v] for v in more.iter('variable')}
        self.sayings = {e.get('name'): e.text or 'false' for f in ('Includes.xml', 'Includes_POVIL_Home.xml') for e in ET.parse(XML / f).getroot().iter('expression')}
        self.tabs = {i.get('name')[10:]: i.find('.//control') for i in more.iter('include') if (i.get('name') or '').startswith('POVIL_Tab_')}
        self.reads = {}

    def read(self, condition):
        if condition not in self.reads:
            self.reads[condition] = read(condition)
        return self.reads[condition]


class Home:
    """The home with these rows filled ({list: how many}); extra = what else is true."""

    def __init__(self, skin, tab, full, extra=(), empty=False):
        self.skin, self.full, self.extra, self.empty = skin, set(full), set(extra), empty
        self.props, self.eye, self.known = {'povil.tab': tab}, '', {}
        self.tab = tab
        self.place('9000' if tab == 'hub' else self.text('$VAR[POVIL_TabButton_%s]' % tab))
        if tab == 'hub':
            self.enter('movie')

    def enter(self, kind):
        """A room of a streaming service: Timers.xml (povil_hub_enter) puts the eye on the button of what was asked for."""
        self.props.update({'povil.hub.type': kind, 'povil.hub.name': 'Netflix'})
        self.place({'all': '9208', 'movie': '9209', 'tv': '9210'}[kind])

    # ---- what Kodi would answer
    def true(self, condition):
        def ask(t):
            if isinstance(t, tuple):
                return not ask(t[1][0]) if t[0] == '!' else (any if t[0] == '|' else all)(ask(x) for x in t[1])
            if t.startswith('$EXP['):
                return ask(self.skin.read(self.skin.sayings[t[5:-1]]))
            return self.asked(t)
        return ask(self.skin.read(condition))

    def asked(self, atom):
        m = re.fullmatch(r'Control\.IsVisible\((\d+)\)', atom)
        if m:
            return self.seen(m[1])
        m = re.fullmatch(r'Integer\.IsGreater\(Container\((\d+)\)\.NumItems,0\)', atom)
        if m:
            return int(m[1]) in self.full
        m = re.fullmatch(r'String\.IsEqual\(Window\(home\)\.Property\(([^()]*)\),([^()]*)\)', atom)
        if m:
            return self.props.get(m[1], '') == m[2]
        m = re.fullmatch(r'String\.IsEmpty\(Window\(home\)\.Property\(([^()]*)\)\)', atom)
        if m:
            return not self.props.get(m[1])
        m = re.fullmatch(r'String\.IsEmpty\(Control\.GetLabel\((\d+)\)\)', atom)
        if m:
            return not self.text(self.skin.controls[m[1]].findtext('label') or '')
        m = re.fullmatch(r'Control(?:Group)?\((\d+)\)\.HasFocus(?:\(\))?', atom) or re.fullmatch(r'Control\.HasFocus\((\d+)\)', atom)
        if m:
            return self.within(m[1])
        return atom == 'true' or atom in self.extra

    def seen(self, i):
        if i == '870097':                       # nothing is there and nothing comes any more (it knows nothing of these two tabs)
            return self.empty and self.tab not in ('continue', 'favourites')
        if i not in self.known:
            self.known[i] = False               # (one that asks for itself)
            c = self.skin.controls.get(i)
            self.known[i] = c is not None and all(self.true(v.text) for v in c.findall('visible') if (v.text or '').strip())
        return self.known[i]

    def within(self, i):
        c = self.skin.controls.get(self.eye)
        while c is not None:
            if c.get('id') == i:
                return True
            c = self.skin.group.get(c)
        return i == '9000' and self.on_tab()

    def text(self, t, deep=0):
        t = re.sub(r'\$INFO\[Window\(home\)\.Property\(([^()\]]*)\)\]', lambda m: self.props.get(m[1], ''), t)

        def one(m):
            for condition, value in self.skin.variables[m[1]]:
                if not condition or self.true(condition):
                    return self.text(value, deep + 1)
            return ''
        return re.sub(r'\$VAR\[(\w+)\]', one, t) if deep < 9 else t

    # ---- what the viewer does
    def on_tab(self):
        return self.eye == '9000' or self.eye not in self.skin.controls

    def control(self):
        return self.skin.tabs[self.props['povil.tab']] if self.on_tab() and self.eye != '9000' else self.skin.controls[self.eye]

    def place(self, i):
        self.eye, self.known = i, {}
        for k in self.control().findall('onfocus') if i != '9000' else ():
            if k.get('condition') and not self.true(k.get('condition').replace('$PARAM[id]', i)):
                continue
            m = re.fullmatch(r'(Set|Clear)Property\(([^,()]*)(?:,(.*))?,home\)', (k.text or '').strip().replace('$PARAM[id]', i))
            if m:
                self.props[m[2]] = self.text(m[3] or '') if m[1] == 'Set' else ''
            self.known = {}
        if i == '9000':
            self.props['living.state'] = 'top'
        self.known = {}

    def press(self, key):
        """The first of the ways that is open now; Back comes from the group when the control itself has none."""
        c, ways = self.control(), []
        while c is not None and not ways:
            ways = c.findall(KEYS[key])
            c = self.skin.group.get(c) if key == 'Back' else None
        if key == 'Back' and self.on_tab():
            ways = self.skin.controls['9000'].findall('onback')
        for k in ways:
            if not k.get('condition') or self.true(k.get('condition')):
                m = re.fullmatch(r'(?:SetFocus\()?(.*?)\)?', (k.text or '').strip())
                to = self.text(m[1])
                if to.isdigit():
                    self.place(to)
                    return self.eye
        return self.eye

    def where(self):
        """'tab', 'buttons' or the row the eye is on"""
        if self.on_tab():
            return 'tab'
        return 'buttons' if self.within('9100') else int(self.eye)

    def shown(self):
        """whose giants stand there"""
        return self.text('$VAR[LvCur]')
