// Kodi POV IL -- a key from the phone to the device that shows the QR, through a relay (MoranSubs 0.3.112).
// The QR's address carries, after '#' (never sent to any server): s = the service, t = a random relay topic,
// p = the device's one-time P-256 PUBLIC key. Here: a one-time key pair of our own, ECDH with the device's key
// (WebCrypto), HKDF-SHA256 -> an encryption key and a MAC key, HMAC-SHA256 in counter mode under a random nonce,
// and an HMAC-SHA256 tag (encrypt-then-MAC). Only the device's private key, which never leaves it, opens it.
// Byte for byte what service.subtitles.kodipovilai/resources/lib/pair_relay.py opens (tests/test_pair_relay.py).
// A link to this page is no secret: anyone could make one with THEIR public key and post it. So nothing is sealed
// until the viewer types the 6-digit code their own Kodi shows beside the QR -- a code made from the link's public
// key (pairingCode, as pair_relay.pairing_code); the code of a link someone else made is on no screen of theirs.
'use strict';

var RELAY = 'https://onyx-link-62c4.pages.dev/link';
var INFO = 'povil-pair-v1';
var MAX_KEY_BYTES = 512;
var SERVICES = {
  gemini: {
    title: 'חיבור Gemini AI',
    label: 'Gemini API Key',
    intro: 'הדביקו כאן את ה-Gemini API key שיצרתם ב-',
    site: 'https://aistudio.google.com/apikey',
    siteText: 'aistudio.google.com/apikey',
    tip: 'בטלפון: "Copy" ב-AI Studio, ואז כאן לחיצה ארוכה בשדה והדבקה.',
    placeholder: 'AIza... או AQ.Ab8...',
    check: 'Google'
  },
  mdblist: {
    title: 'חיבור MDBList',
    label: 'MDBList API Key',
    intro: 'הדביקו כאן את ה-MDBList API key מ-',
    site: 'https://mdblist.com/preferences',
    siteText: 'mdblist.com/preferences',
    tip: 'העתיקו את ה-API key מ-mdblist.com/preferences, ואז כאן לחיצה ארוכה בשדה והדבקה.',
    placeholder: 'המפתח מ-mdblist.com/preferences',
    check: 'MDBList'
  }
};

// The same cleaning as the device's _sanitize_key: iOS smart dashes, NFKC, then the key's own characters only.
var DASH = /[‐‑‒–—―⁃−﹘﹣－]/g;
function sanitize(raw) {
  if (!raw) return '';
  return raw.normalize('NFKC').replace(DASH, '-').replace(/[^A-Za-z0-9_.-]/g, '');
}
function fingerprint(k) {
  if (k.length <= 16) return k.length + ' תווים';
  var h = k.slice(0, 8);
  var t = k.length >= 16 ? k.slice(-8) : '';
  return h + (t ? '…' + t : '') + '   (' + k.length + ' chars)';
}

function b64u(bytes) {
  var s = '';
  for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function unb64u(text) {
  if (!/^[A-Za-z0-9_-]+$/.test(text || '')) throw new Error('bad field');
  var s = atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - text.length % 4) % 4));
  var out = new Uint8Array(s.length);
  for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
function concat() {
  var n = 0, i;
  for (i = 0; i < arguments.length; i++) n += arguments[i].length;
  var out = new Uint8Array(n), at = 0;
  for (i = 0; i < arguments.length; i++) { out.set(arguments[i], at); at += arguments[i].length; }
  return out;
}
function u32(i) { return new Uint8Array([(i >>> 24) & 255, (i >>> 16) & 255, (i >>> 8) & 255, i & 255]); }

function subtle() { return globalThis.crypto.subtle; }
function hmac(key, data) {
  return subtle().importKey('raw', key, {name: 'HMAC', hash: 'SHA-256'}, false, ['sign'])
    .then(function (k) { return subtle().sign('HMAC', k, data); })
    .then(function (sig) { return new Uint8Array(sig); });
}
function hkdf(ikm, salt, info, length) {             // RFC 5869, as pair_relay.hkdf
  return hmac(salt, ikm).then(function (prk) {
    var out = new Uint8Array(0);
    function step(block, i) {
      if (out.length >= length) return out.slice(0, length);
      return hmac(prk, concat(block, info, new Uint8Array([i]))).then(function (next) {
        out = concat(out, next);
        return step(next, i + 1);
      });
    }
    return step(new Uint8Array(0), 1);
  });
}
function keystream(key, nonce, length) {
  var out = new Uint8Array(0);
  function step(i) {
    if (out.length >= length) return Promise.resolve(out.slice(0, length));
    return hmac(key, concat(nonce, u32(i))).then(function (b) { out = concat(out, b); return step(i + 1); });
  }
  return step(0);
}

// 'v1.<our public key>.<nonce>.<ciphertext>.<tag>', sealed to the device's public key (raw, 65 bytes).
function seal(devicePub, text) {
  var enc = new TextEncoder();
  var pt = enc.encode(text);
  if (!pt.length || pt.length > MAX_KEY_BYTES) return Promise.reject(new Error('bad length'));
  var algo = {name: 'ECDH', namedCurve: 'P-256'};
  var mine, minePub, nonce = globalThis.crypto.getRandomValues(new Uint8Array(16));
  return subtle().generateKey(algo, true, ['deriveBits'])
    .then(function (kp) { mine = kp; return subtle().exportKey('raw', kp.publicKey); })
    .then(function (raw) {
      minePub = new Uint8Array(raw);
      // importKey refuses a point that is not on the curve
      return subtle().importKey('raw', devicePub, algo, false, []);
    })
    .then(function (peer) { return subtle().deriveBits({name: 'ECDH', public: peer}, mine.privateKey, 256); })
    .then(function (bits) { return hkdf(new Uint8Array(bits), concat(minePub, devicePub), enc.encode(INFO), 64); })
    .then(function (okm) {
      var encKey = okm.slice(0, 32), macKey = okm.slice(32);
      return keystream(encKey, nonce, pt.length).then(function (ks) {
        var ct = new Uint8Array(pt.length);
        for (var i = 0; i < pt.length; i++) ct[i] = pt[i] ^ ks[i];
        return hmac(macKey, concat(enc.encode('v1'), minePub, nonce, ct)).then(function (tag) {
          return ['v1', b64u(minePub), b64u(nonce), b64u(ct), b64u(tag)].join('.');
        });
      });
    });
}

// Six digits from the device's public key: SHA-256, its first 4 bytes as a number, the last 6 digits of it.
function pairingCode(pub) {
  return subtle().digest('SHA-256', pub).then(function (d) {
    var b = new Uint8Array(d);
    var n = (b[0] * 16777216 + b[1] * 65536 + b[2] * 256 + b[3]) % 1000000;
    return ('00000' + n).slice(-6);
  });
}
function digits(raw) { return (raw || '').normalize('NFKC').replace(/[^0-9]/g, ''); }

function readLink(hash) {
  var q = new URLSearchParams((hash || '').replace(/^#/, ''));
  var s = q.get('s'), t = q.get('t'), p = q.get('p');
  if (!Object.prototype.hasOwnProperty.call(SERVICES, s) || !/^povil-pair-[A-Za-z0-9_-]{16,40}$/.test(t || '')) return null;
  var pub;
  try { pub = unb64u(p); } catch (e) { return null; }
  if (pub.length !== 65 || pub[0] !== 4) return null;
  return {service: s, topic: t, pub: pub};
}

// Only the one-use suffix and an opaque envelope go to the relay. The QR fragment,
// key, code and device public key stay out of request URLs and diagnostics.
function send(link, key) {
  if (!/^povil-pair-[A-Za-z0-9_-]{20}$/.test(link.topic)) return Promise.reject(new Error('link'));
  return seal(link.pub, key).catch(function () { throw new Error('seal'); }).then(function (message) {
    var ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    var timer;
    var timeout = new Promise(function (_, reject) {
      timer = setTimeout(function () {
        reject(new Error('timeout'));
        if (ctrl) ctrl.abort();
      }, 12000);
    });
    var opts = {method: 'POST', body: link.topic.slice('povil-pair-'.length) + '\n' + message,
                cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error'};
    if (ctrl) opts.signal = ctrl.signal;
    return Promise.race([fetch(RELAY, opts), timeout]).then(function (r) {
      clearTimeout(timer);
      if (r.status !== 204) throw new Error('relay ' + r.status);
      return true;
    }, function (err) {
      clearTimeout(timer);
      throw err;
    });
  });
}

// The key checked against its service FROM THE PHONE, by status: 400/401/403 = a bad key (false); anything else
// that is not a yes (429, 5xx, no network) = unknown (null), sent anyway -- the device checks it again.
function validate(service, key) {
  var ctrl = (typeof AbortController === 'function') ? new AbortController() : null;
  var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, 9000) : null;
  var opts = {method: 'GET', cache: 'no-store', referrerPolicy: 'no-referrer', credentials: 'omit'};
  if (ctrl) opts.signal = ctrl.signal;
  var url;
  if (service === 'gemini') {
    url = 'https://generativelanguage.googleapis.com/v1beta/models';
    opts.headers = {'x-goog-api-key': key};
  } else {
    url = 'https://api.mdblist.com/user?apikey=' + encodeURIComponent(key);
  }
  return fetch(url, opts).then(function (r) {
    if (timer) clearTimeout(timer);
    if (r.ok) return true;
    if (r.status === 400 || r.status === 401 || r.status === 403) return false;
    return null;
  }).catch(function () { if (timer) clearTimeout(timer); return null; });
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {seal: seal, sanitize: sanitize, readLink: readLink, b64u: b64u, unb64u: unb64u,
                    pairingCode: pairingCode, digits: digits};
} else {
  // public code, no secrets: for checking the page in a browser's console
  globalThis.povilPair = {seal: seal, readLink: readLink};
}

if (typeof document !== 'undefined') {
  (function () {
    var link = readLink(location.hash);
    var el = function (id) { return document.getElementById(id); };
    var elKey = el('key'), elCode = el('code'), elFp = el('fp'), elMsg = el('msg'), form = el('f'), btn = el('go');
    function msg(t, c) { elMsg.textContent = t; elMsg.className = c; }
    if (!link || !globalThis.crypto || !globalThis.crypto.subtle) {
      form.hidden = true;
      msg(link ? 'הדפדפן הזה לא תומך בהצפנה שהחיבור צריך. נסו Chrome, Safari או Firefox מעודכנים.'
               : 'הקישור לא שלם. סרקו שוב את ה-QR שעל המסך.', 'err');
      return;
    }
    var svc = SERVICES[link.service];
    document.title = 'Kodi POV IL - ' + svc.title;
    el('title').textContent = svc.title;
    el('label').textContent = svc.label;
    el('intro').textContent = svc.intro;
    var a = document.createElement('a');
    a.href = svc.site; a.textContent = svc.siteText; a.target = '_blank'; a.rel = 'noopener noreferrer';
    el('intro').appendChild(a);
    el('intro').appendChild(document.createTextNode('. ננסה לאמת מול ' + svc.check + ' שהמפתח תקין. אם אין תשובה, Kodi יבדוק אותו לאחר ההעברה המוצפנת.'));
    el('tip').textContent = svc.tip;
    elKey.placeholder = svc.placeholder;
    // the raw clipboard on paste, before iOS/WebKit can mangle it in the field
    elKey.addEventListener('paste', function (e) {
      try {
        var raw = (e.clipboardData || window.clipboardData).getData('text/plain');
        if (raw) { e.preventDefault(); elKey.value = sanitize(raw); elFp.textContent = fingerprint(elKey.value); }
      } catch (err) { /* the field's value then */ }
    });
    elKey.addEventListener('input', function () {
      elFp.textContent = elKey.value ? fingerprint(sanitize(elKey.value)) : '';
    });
    var sending = false;
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (sending) return;
      var key = sanitize(elKey.value || '');
      elKey.value = key;
      elFp.textContent = key ? fingerprint(key) : '';
      var typed = digits(elCode.value);
      if (typed.length !== 6) { msg('הקלידו את 6 הספרות של קוד האימות שמופיע על המסך של ה-Kodi, ליד ה-QR.', 'err'); return; }
      if (!key) { msg('הזינו API key.', 'err'); return; }
      if (key.length > MAX_KEY_BYTES) { msg('המפתח ארוך מדי. הדביקו רק את מפתח השירות.', 'err'); return; }
      sending = true;
      function unlock() { sending = false; btn.disabled = false; elKey.readOnly = false; elCode.readOnly = false; }
      btn.disabled = true;
      elKey.readOnly = true;
      elCode.readOnly = true;
      // the code first: nothing leaves this page -- not even the check with the key's service -- for a link whose
      // code is not the one on the viewer's own screen
      pairingCode(link.pub).then(function (code) {
        if (typed !== code) {
          msg('הקוד לא תואם, ולא נשלח דבר. סרקו את ה-QR שמופיע עכשיו על המסך שלכם, והקלידו את הקוד שלידו.', 'err');
          unlock();
          return null;
        }
        msg('בודק את המפתח מול ' + svc.check + '…', 'info');
        return validate(link.service, key).then(function (ok) {
          if (ok === false) {
            msg(svc.check + ' דחה את המפתח הזה. העתיקו אותו שוב במלואו (בלי רווח או תו חסר) ונסו שוב.', 'err');
            unlock();
            return null;
          }
          msg((ok ? 'המפתח תקין. ' : 'לא הצלחנו לבדוק מול ' + svc.check + ' (בעיית רשת?), שולחים בכל זאת. ')
              + 'שולח ל-Kodi מוצפן…', 'info');
          return send(link, key).then(function () {
            elKey.value = '';
            elCode.value = '';
            elFp.textContent = '';
            form.hidden = true;
            msg('ההודעה המוצפנת נשלחה. חזרו ל־Kodi ואשרו שם את המפתח ' + fingerprint(key) +
                '. החיבור הושלם רק אחרי האישור בטלוויזיה. אם מסך החיבור נסגר, פתחו אותו וסרקו קוד חדש.', 'ok');
          });
        });
      }).catch(function (err) {
        unlock();
        var code = err && err.message;
        if (code === 'link' || code === 'seal') {
          msg('לא ניתן להצפין עבור הקישור הזה. פתחו את מסך החיבור מחדש וסרקו QR חדש בדפדפן מעודכן.', 'err');
        } else if (code === 'relay 429') {
          msg('היו יותר מדי ניסיונות חיבור. המתינו דקה ואז סרקו QR חדש ב־Kodi.', 'err');
        } else if (code === 'timeout' || code === 'AbortError') {
          msg('לא התקבל אישור שליחה בזמן. בדקו אם הופיעה בקשת אישור ב־Kodi לפני שתנסו שוב.', 'err');
        } else if (code === 'relay 502' || code === 'relay 503') {
          msg('אין אישור משירות ההעברה. בדקו אם הופיעה בקשה ב־Kodi. אם לא, נסו שוב או בחרו ״הזנה ידנית״.', 'err');
        } else {
          msg('לא התקבל אישור שליחה. בדקו ב־Kodi אם הופיעה בקשה, נסו דפדפן אחר או בחרו ״הזנה ידנית״.', 'err');
        }
      });
    });
  })();
}
