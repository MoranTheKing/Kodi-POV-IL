"""הטלפון כשלט ומקלדת -- the phone as the remote and the keyboard, on the home network.

The owner picked it in Dec 2026 ("נשמע מושלם"). While it is asked for, this device serves one small page on the home
network: a QR on the television opens it on the phone. What is typed there goes into Kodi's keyboard as it is typed
(Input.SendText; "שליחה" closes the keyboard with it), and the page's buttons are a remote: the arrows and OK, back,
home, the menu and the details, play/pause, skips, the volume and the subtitles.

- Nothing leaves the home network: the page comes from this device and has nothing from outside (no fonts, no scripts
  from elsewhere); Kodi's own web server is not needed and not touched.
- Each start draws a new secret address (a random token in the path); a request without it gets 404. The server stops
  after IDLE_SECONDS without a request, when asked (mode=phone_remote&action=stop), and with Kodi.
- One server per device: a second start while one runs shows the same QR (the home window's povil.phone.*).
- Onyx shows the QR in its own window (1171, gen_phone.py) and, while it runs, in the keyboard (patch_onyx.py: the
  keyboard's "מהטלפון" button starts it without a window); another skin gets the Wizard's QR dialog.
"""
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORTS = tuple(range(8686, 8696))
IDLE_SECONDS = 30 * 60
WINDOW = 1171
# url (the address shown), link (with its token), qr (the picture), beat (alive), id (this remote), stop (the id to stop)
PROP = 'povil.phone.%s'
BEAT_EVERY = 2
MAX_BODY = 4096
MAX_TEXT = 500
# a connection that says nothing (a phone browser's preconnect, anything on the network) ends after this many seconds:
# without it its thread waited forever and kept the Wizard -- and Kodi's exit -- waiting (reviewer, Dec 2026)
REQUEST_TIMEOUT = 10

# a page button -> Kodi's JSON-RPC (method, params)
KEYS = {
    'up': ('Input.Up', {}), 'down': ('Input.Down', {}), 'left': ('Input.Left', {}), 'right': ('Input.Right', {}),
    'ok': ('Input.Select', {}), 'back': ('Input.Back', {}), 'home': ('Input.Home', {}),
    'menu': ('Input.ContextMenu', {}), 'info': ('Input.Info', {}), 'osd': ('Input.ShowOSD', {}),
    'playpause': ('Input.ExecuteAction', {'action': 'playpause'}),
    'rewind': ('Input.ExecuteAction', {'action': 'stepback'}),
    'forward': ('Input.ExecuteAction', {'action': 'stepforward'}),
    'volup': ('Input.ExecuteAction', {'action': 'volumeup'}),
    'voldown': ('Input.ExecuteAction', {'action': 'volumedown'}),
    'mute': ('Input.ExecuteAction', {'action': 'mute'}),
    'subtitles': ('Input.ExecuteAction', {'action': 'showsubtitles'}),
}

_IP = re.compile(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$')


class Kodi(object):
    """What the page asks of Kodi (a stand-in in the tests)."""

    def __init__(self):
        import xbmc
        self._xbmc = xbmc

    def rpc(self, method, params):
        self._xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}))

    def label(self, name):
        return self._xbmc.getInfoLabel(name)

    def cond(self, name):
        return bool(self._xbmc.getCondVisibility(name))


def state(kodi):
    """What the page shows: is the keyboard open (its heading, its text unless hidden), what is playing."""
    out = {'keyboard': kodi.cond('Window.IsActive(virtualkeyboard)'), 'heading': '', 'text': '', 'title': '',
           'paused': False}
    if out['keyboard']:
        out['heading'] = kodi.label('Control.GetLabel(311)')
        if not kodi.cond('System.HasHiddenInput'):
            out['text'] = kodi.label('Control.GetLabel(312).index(1)')
    if kodi.cond('Player.HasVideo'):
        title, show = kodi.label('VideoPlayer.Title'), kodi.label('VideoPlayer.TVShowTitle')
        out['title'] = '%s · %s' % (show, title) if show and title and show != title else (show or title)
        out['paused'] = kodi.cond('Player.Paused')
    return out


def handler(token, kodi, seen):
    """The page's requests: GET /<token> (the page), GET /<token>/state, POST /<token>/key and /<token>/text."""
    secret = token.encode('ascii')

    class Handler(BaseHTTPRequestHandler):
        server_version = 'povil'
        sys_version = ''
        timeout = REQUEST_TIMEOUT

        def log_message(self, *args):
            pass

        def _what(self):
            parts = self.path.split('?', 1)[0].strip('/').split('/')
            if len(parts) > 2 or not hmac.compare_digest(parts[0].encode('utf-8', 'replace'), secret):
                return None
            return parts[1] if len(parts) == 2 else ''

        def _send(self, code, body=b'', kind='application/json; charset=utf-8'):
            data = body if isinstance(body, bytes) else body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            what = self._what()
            if what == '':
                seen[0] = time.time()
                return self._send(200, PAGE, 'text/html; charset=utf-8')
            if what == 'state':
                seen[0] = time.time()
                try:
                    return self._send(200, json.dumps(state(kodi)))
                except Exception:
                    return self._send(500, '{}')
            return self._send(404, '{}')

        def do_POST(self):
            what = self._what()
            if what not in ('key', 'text'):
                return self._send(404, '{}')
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                # read a modest body first (within the timeout): a socket closed with unread data is reset on Windows
                # and the answer is lost; then close the connection
                if 0 < length <= 16 * MAX_BODY:
                    self.rfile.read(length)
                self.close_connection = True
                return self._send(413, '{}')
            try:
                body = json.loads(self.rfile.read(length).decode('utf-8') or '{}')
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._send(400, '{}')
            seen[0] = time.time()
            if what == 'key':
                key = KEYS.get(str(body.get('k')))
                if not key:
                    return self._send(400, '{}')
                kodi.rpc(*key)
            else:
                kodi.rpc('Input.SendText', {'text': str(body.get('text') or '')[:MAX_TEXT], 'done': body.get('done') is True})
            return self._send(200, '{"ok":true}')

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # not SO_REUSEADDR: on Windows it lets a second server take a port that is already in use
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        # a phone that leaves in the middle of an answer: nothing to report (it printed a traceback into Kodi's log)
        pass


def serve(token, kodi, host='0.0.0.0', ports=PORTS):
    """Start serving on the first free port; (server, port, seen) or (None, 0, seen). `seen` holds the time of the
    last request."""
    seen = [time.time()]
    for port in ports:
        try:
            server = Server((host, port), handler(token, kodi, seen))
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.5}, daemon=True).start()
        return server, port, seen
    return None, 0, seen


def lan_ip(reported=''):
    """This device's address on the home network: Kodi's (Network.IPAddress), else the one the system would use to
    reach the network (a UDP socket sends nothing on connect)."""
    match = _IP.match(reported or '')
    if match and all(int(n) < 256 for n in match.groups()) and not reported.startswith(('127.', '0.', '169.254.')):
        return reported
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(('192.0.2.1', 9))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        return '127.0.0.1'


def _beating(home, now=None):
    try:
        return (now or time.time()) - float(home.getProperty(PROP % 'beat') or 0) < 3 * BEAT_EVERY
    except ValueError:
        return False


def alive(home, now=None):
    """A remote serves (its beat is recent) and was not asked to stop. Each remote has its own id (povil.phone.id, not
    the token): a stop names the one it stops, and a remote that ends clears only what is still its own -- in the QA
    Kodi a start right after "כיבוי השלט" showed the stopping remote's window, which then lost its QR."""
    ident = home.getProperty(PROP % 'id')
    return bool(ident) and home.getProperty(PROP % 'stop') != ident and _beating(home, now)


def _qr(url, token):
    """The QR's picture, under a new name each start (Kodi keeps a picture it has shown by its name)."""
    import xbmcvfs
    import segno
    folder = xbmcvfs.translatePath('special://temp/povil_phone/')
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass
    path = os.path.join(folder, 'qr_%s.png' % token[:8])
    # (the Wizard's segno is an older one: color/background, not dark/light)
    segno.make_qr(url, error='m').save(path, scale=10, border=2, color='#101012', background='#ffffff')
    return path


def show(home):
    """The QR, big: Onyx's window, or the Wizard's QR dialog on another skin."""
    import xbmc
    if xbmc.getSkinDir() in ('skin.povil.onyx', 'skin.povil.onyx2'):
        xbmc.executebuiltin('ActivateWindow(%d)' % WINDOW)
        return
    from resources.libs.gui import window
    window.show_qr_code('loguploader.xml', home.getProperty(PROP % 'qr'),
                        'סרקו את הקוד בטלפון שמחובר לאותה רשת: מה שתקלידו בו יופיע במקלדת של קודי, '
                        'והכפתורים בו הם שלט.[CR][CR]%s' % home.getProperty(PROP % 'url'))


def run(query=None):
    import xbmc
    import xbmcgui
    query = query or {}
    home = xbmcgui.Window(10000)
    if query.get('action') == 'stop':
        if home.getProperty(PROP % 'id'):
            home.setProperty(PROP % 'stop', home.getProperty(PROP % 'id'))
        return
    quiet = query.get('quiet') == '1'
    if alive(home):
        if not quiet:
            show(home)
        return
    monitor = xbmc.Monitor()
    # a remote that is stopping: let it end first (a few seconds at most)
    for _wait in range(4 * BEAT_EVERY):
        if not (home.getProperty(PROP % 'id') and _beating(home)):
            break
        if monitor.waitForAbort(0.5):
            return
    token = secrets.token_urlsafe(12)
    ident = secrets.token_hex(4)
    # the QA Kodi serves itself only (no firewall question on the owner's desktop)
    host = '127.0.0.1' if home.getProperty(PROP % 'bind') == '127.0.0.1' else '0.0.0.0'
    server, port, seen = serve(token, Kodi(), host)
    if server is None:
        xbmcgui.Dialog().ok('הטלפון כשלט ומקלדת', 'לא נמצאה כתובת פנויה במכשיר (%d-%d). נסו שוב אחרי הפעלה מחדש.'
                            % (PORTS[0], PORTS[-1]))
        return
    address = '127.0.0.1' if host == '127.0.0.1' else lan_ip(xbmc.getInfoLabel('Network.IPAddress'))
    url = 'http://%s:%d/%s' % (address, port, token)
    try:
        home.setProperty(PROP % 'id', ident)
        home.clearProperty(PROP % 'stop')
        home.setProperty(PROP % 'url', '%s:%d' % (address, port))
        # the whole address, for the QR's alternative (the Wizard's QR dialog) -- never written to the log
        home.setProperty(PROP % 'link', url)
        home.setProperty(PROP % 'beat', str(time.time()))
        home.setProperty(PROP % 'qr', _qr(url, token))
        xbmc.log('[povil] phone remote: serving on port %d' % port, xbmc.LOGINFO)
        if not quiet:
            show(home)
        while not monitor.abortRequested():
            if home.getProperty(PROP % 'stop') == ident or home.getProperty(PROP % 'id') != ident:
                break
            if time.time() - seen[0] > IDLE_SECONDS:
                break
            home.setProperty(PROP % 'beat', str(time.time()))
            if monitor.waitForAbort(BEAT_EVERY):
                break
    finally:
        server.shutdown()
        server.server_close()
        if home.getProperty(PROP % 'id') == ident:
            for name in ('url', 'link', 'qr', 'beat', 'stop', 'id'):
                home.clearProperty(PROP % name)
        xbmc.log('[povil] phone remote: stopped', xbmc.LOGINFO)


PAGE = r'''<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#0c0c0e"><meta name="referrer" content="no-referrer">
<title>השלט של הבילד</title>
<style>
:root{--bg:#0c0c0e;--card:#17171a;--line:#2a2a2f;--gold:#d9b77e;--gold2:#f2dcaa;--ink:#141210;--text:#f4f1ea;--dim:#9a968e}
*{box-sizing:border-box;margin:0;-webkit-tap-highlight-color:transparent}
html{background:var(--bg)}
body{min-height:100vh;display:flex;flex-direction:column;gap:16px;max-width:460px;margin:0 auto;
 padding:18px 16px calc(18px + env(safe-area-inset-bottom));color:var(--text);
 font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;
 background:radial-gradient(130% 55% at 50% -5%,#2a2318 0%,var(--bg) 62%);user-select:none;-webkit-user-select:none}
header{display:flex;align-items:center;justify-content:space-between;gap:12px}
.brand{font-size:21px;font-weight:800;letter-spacing:.01em}
.brand b{color:var(--gold)}
.dot{width:11px;height:11px;border-radius:50%;background:#6b4a4a;box-shadow:0 0 0 4px #ffffff0d;transition:background .3s}
.dot.on{background:#57d38c}
.now{min-height:20px;font-size:14px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.now b{color:var(--gold);font-weight:600}
form{background:#141416e6;border:1px solid var(--line);border-radius:22px;padding:14px;transition:border-color .25s,box-shadow .25s}
form.live{border-color:var(--gold);box-shadow:0 0 0 4px #d9b77e1f}
form label{display:block;font-size:13px;color:var(--dim);margin-bottom:9px}
form.live label{color:var(--gold)}
.row{display:flex;gap:10px}
input{flex:1;min-width:0;font:inherit;font-size:18px;color:var(--text);background:#0e0e10;border:1px solid var(--line);
 border-radius:14px;padding:12px 14px;outline:none;user-select:text;-webkit-user-select:text}
input:focus{border-color:var(--gold)}
button{font:inherit;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:16px;cursor:pointer;
 touch-action:manipulation;transition:transform .08s,background .15s}
button:active,button.hit{transform:scale(.95);background:#25252a}
.send{border:0;padding:0 18px;font-weight:800;color:var(--ink);background:linear-gradient(180deg,var(--gold2),var(--gold))}
.pad{position:relative;width:min(80vw,310px);aspect-ratio:1;margin:2px auto;border-radius:50%;
 background:radial-gradient(circle at 50% 35%,#222226,#131315 70%);border:1px solid var(--line);
 box-shadow:inset 0 1px 0 #ffffff12,0 20px 44px #000a}
.pad button{position:absolute;width:33%;height:33%;border:0;background:transparent;border-radius:50%;font-size:24px;color:#ddd8cf}
.pad button:active,.pad button.hit{background:#ffffff10}
.pad .u{top:1%;left:33.5%}.pad .d{bottom:1%;left:33.5%}.pad .l{left:1%;top:33.5%}.pad .r{right:1%;top:33.5%}
.pad .ok{top:29%;left:29%;width:42%;height:42%;font-size:20px;font-weight:900;color:var(--ink);
 background:linear-gradient(180deg,var(--gold2),var(--gold));box-shadow:0 8px 22px #d9b77e40}
.pad .ok:active,.pad .ok.hit{background:var(--gold)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.grid button{height:62px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;font-size:13px;color:var(--dim)}
.grid button i{font-style:normal;font-size:21px;line-height:1;color:var(--text)}
.grid button i.big{font-size:30px;line-height:.8}
.grid .pp{background:#201c15;border-color:#d9b77e59}
.grid .pp i{color:var(--gold)}
footer{margin-top:auto;padding-top:6px;text-align:center;font-size:12px;color:#77736b}
</style></head>
<body>
<header><div class="brand">השלט של <b>הבילד</b></div><div class="dot" id="dot" title="חיבור"></div></header>
<div class="now" id="now"></div>
<form id="form" autocomplete="off">
 <label id="lab" for="inp">הקלדה לטלוויזיה (כשהמקלדת פתוחה בה)</label>
 <div class="row"><input id="inp" type="text" enterkeyhint="send" autocomplete="off" autocorrect="off" spellcheck="false"
  placeholder="מה מחפשים?"><button class="send" type="submit">שליחה</button></div>
</form>
<div class="pad">
 <button class="u" data-k="up" data-rep aria-label="למעלה">&#9650;</button>
 <button class="l" data-k="left" data-rep aria-label="שמאלה">&#9664;</button>
 <button class="ok" data-k="ok">OK</button>
 <button class="r" data-k="right" data-rep aria-label="ימינה">&#9654;</button>
 <button class="d" data-k="down" data-rep aria-label="למטה">&#9660;</button>
</div>
<div class="grid">
 <button data-k="back"><i>&#8617;</i>חזרה</button>
 <button data-k="home"><i>&#8962;</i>בית</button>
 <button data-k="menu"><i>&#9776;</i>תפריט</button>
 <button data-k="info"><i>&#9432;</i>פרטים</button>
 <!-- the player's buttons are not mirrored (a timeline runs left to right in Hebrew too): back on the left -->
 <button data-k="forward"><i class="big" dir="ltr">&#187;</i>קדימה</button>
 <button class="pp" data-k="playpause"><i>&#9199;&#65038;</i>הפעלה</button>
 <button data-k="rewind"><i class="big" dir="ltr">&#171;</i>אחורה</button>
 <button data-k="subtitles"><i>&#9636;</i>כתוביות</button>
 <button data-k="voldown" data-rep><i>&#8722;</i>ווליום</button>
 <button data-k="mute"><i>&#215;</i>השתקה</button>
 <button data-k="volup" data-rep><i>+</i>ווליום</button>
 <button data-k="osd"><i>&#9881;</i>בקרת נגן</button>
</div>
<footer>עובד ברשת של הבית בלבד · נסגר מעצמו אחרי חצי שעה בלי שימוש</footer>
<script>
(function(){
var base='/'+location.pathname.split('/')[1]+'/';
var $=function(id){return document.getElementById(id)};
var dot=$('dot'),now=$('now'),form=$('form'),lab=$('lab'),inp=$('inp');
function ok(v){dot.className=v?'dot on':'dot'}
function post(path,body){return fetch(base+path,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},
 body:JSON.stringify(body)}).then(function(r){ok(r.ok);return r}).catch(function(){ok(false)})}
function key(k){if(navigator.vibrate){navigator.vibrate(8)}post('key',{k:k})}
Array.prototype.forEach.call(document.querySelectorAll('[data-k]'),function(b){
 var t1,t2,k=b.getAttribute('data-k'),rep=b.hasAttribute('data-rep');
 function stop(){clearTimeout(t1);clearInterval(t2);b.classList.remove('hit')}
 b.addEventListener('pointerdown',function(e){e.preventDefault();b.classList.add('hit');key(k);
  if(rep){t1=setTimeout(function(){t2=setInterval(function(){key(k)},140)},420)}});
 ['pointerup','pointerleave','pointercancel'].forEach(function(n){b.addEventListener(n,stop)});
 b.addEventListener('contextmenu',function(e){e.preventDefault()});
});
var sent='',timer;
inp.addEventListener('input',function(){clearTimeout(timer);timer=setTimeout(function(){
 if(inp.value!==sent){sent=inp.value;post('text',{text:sent,done:false})}},160)});
form.addEventListener('submit',function(e){e.preventDefault();clearTimeout(timer);sent=inp.value;
 post('text',{text:sent,done:true}).then(function(){inp.value='';sent='';inp.blur()})});
var was=false;
function poll(){fetch(base+'state',{cache:'no-store'}).then(function(r){return r.json()}).then(function(s){ok(true);
 form.className=s.keyboard?'live':'';
 lab.textContent=s.keyboard?('המקלדת פתוחה בטלוויזיה'+(s.heading?': '+s.heading:'')+' · הקלידו כאן'):'הקלדה לטלוויזיה (כשהמקלדת פתוחה בה)';
 if(s.keyboard&&!was&&document.activeElement!==inp){inp.value=s.text||'';sent=inp.value}
 was=s.keyboard;
 now.innerHTML='';if(s.title){var b=document.createElement('b');b.textContent=s.paused?'מושהה':'מתנגן';
  now.appendChild(b);now.appendChild(document.createTextNode(' · '+s.title))}
}).catch(function(){ok(false)}).then(function(){setTimeout(poll,1500)})}
poll();
})();
</script>
</body></html>
'''
