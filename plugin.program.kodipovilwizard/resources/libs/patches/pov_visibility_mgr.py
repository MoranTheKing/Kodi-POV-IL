"""
pov_visibility_mgr.py
Engine V2 decoupled patch module -- Dynamic Visibility Manager.

Single authority for "is this external service connected?" used by:
  * POV navigator.py hook  -> filter_navigator_list(contents, list_name)
  * favourites_generator   -> connection('trakt' | 'tmdb' | 'mdblist' | 'umbrella')
  * (optional) AF3 seeder  -> is_item_visible(widget_path)

Design notes
------------
* NEVER touches navigator.db. Rows are hidden in memory, per request.
* Fail-safe: any internal error returns the ORIGINAL list untouched, so a bug
  here can never blank a widget row. What nobody can say right now changes
  nothing: rows stay, favourites stay as they are.
* Only PERSONAL (account-bound) POV actions are gated. Public catalogue rows
  (tmdb_movies_popular, trakt_tv_trending, tmdb_tv_networks, genres ...) are
  never touched, otherwise a fresh install would lose most of its home screen.
* Caching: Kodi runs every plugin call in a fresh interpreter, so a plain
  module dict dies with each call. State is therefore cached in TWO tiers:
    L1  module dict          (same process, 10 s)      -> zero I/O
    L2  Home-window property (Kodi session lifetime)   -> survives across
        plugin invocations; invalidated by a cheap settings.xml stat()
        fingerprint, so connecting/disconnecting an account is picked up
        automatically. Each source's file is read at most once per rebuild,
        never per item.
"""
import json
import os
import re
import time
from urllib.parse import parse_qsl

try:
	import xbmc
except Exception:
	xbmc = None
try:
	import xbmcaddon
except Exception:
	xbmcaddon = None
try:
	import xbmcgui
except Exception:
	xbmcgui = None
try:
	import xbmcvfs
except Exception:
	xbmcvfs = None

_LOG_PREFIX = '[POV Wizard][VisibilityMgr]'
UMBRELLA_ID = 'plugin.video.umbrella'
POV_ID = 'plugin.video.pov'

# --------------------------------------------------------------------------
# Credential sources. A service is "active" when ANY listed setting id holds a
# non-empty value in the FIRST source that has one.
#   1. Account Manager Lite  (source of truth)
#   2. POV's own settings    (the exact ids POV's native My Content menu tests)
# --------------------------------------------------------------------------
STRICT_ACCTMGR = False
_SOURCES = (
	('script.module.acctmgr', {
		'trakt': ('trakt.token', 'trakt.username'),
		'tmdb': ('tmdb.session_id', 'tmdb.account_id'),
		'mdblist': ('mdblist.token', 'mdblist.apikey'),
		'real_debrid': ('realdebrid.token', 'rd.token'),
		'premiumize': ('premiumize.token', 'pm.token'),
		'alldebrid': ('alldebrid.token', 'ad.token'),
		'torbox': ('torbox.token',),
	}),
	('plugin.video.pov', {
		'trakt': ('trakt.token', 'trakt_user'),
		'tmdb': ('tmdb.account_id',),
		'mdblist': ('mdblist.token',),
		'real_debrid': ('rd.token', 'rd.auth'),
		'premiumize': ('pm.token', 'pm.account_id'),
		'alldebrid': ('ad.token',),
		'torbox': ('tb.token', 'torbox.token'),
	}),
)
_SERVICES = ('trakt', 'tmdb', 'mdblist', 'real_debrid', 'premiumize', 'alldebrid', 'torbox')

_WIN_PROP = 'WIZARD.VisibilityMgr.v5'
_L1_TTL = 10.0          # seconds a process trusts its own snapshot
_L2_TTL_NOFP = 60.0     # seconds L2 is trusted when no settings.xml can be stat()ed
_mem = {}

# --------------------------------------------------------------------------
# Personal-action classification. Mirrors POV's own navigator.my_content():
# only account-bound actions/modes are listed. (service, action_re, mode_re)
# --------------------------------------------------------------------------
_RULES = (
	('trakt',
	 re.compile(r'^trakt_(my_|collection|watchlist|favorites|recommendations|progress|dropped)'),
	 re.compile(r'^(navigator\.trakt_(lists|watchlists|collections|favorites|recommendations)|trakt\.trakt_account_info)$')),
	('tmdb',
	 re.compile(r'^tmdb_(my_|favorites$|watchlist$|recommendations$)'),
	 re.compile(r'^build_tmdb_list\.')),
	('mdblist',
	 re.compile(r'^mdblist_'),
	 re.compile(r'^(build_mdbl_list\.|mdblist\.|build_my_calendar_mdbl$)')),
)

# Canonical build personal rows. Repair the historical watchlist-only route
# in memory; never write navigator.db or recreate a row the user removed.
_MDBLIST_ROWS = {
	'FENtastic - סרטים - איזור אישי': {
		'action': 'mdblist_my_movies', 'category_name': 'MDBList Watchlist',
		'iconImage': 'mdblist.png', 'mode': 'build_movie_list',
		'name': '[B]הסרטים שלי (MDBList)[/B]'},
	'FENtastic - סדרות - איזור אישי': {
		'action': 'mdblist_my_tvshows', 'category_name': 'MDBList Watchlist',
		'iconImage': 'mdblist.png', 'mode': 'build_tvshow_list',
		'name': '[B]הסדרות שלי (MDBList)[/B]'},
}


def _log(msg, level=None):
	if xbmc is None:
		return
	try:
		xbmc.log('%s %s' % (_LOG_PREFIX, msg), xbmc.LOGWARNING if level is None else level)
	except Exception:
		pass

def _trigger_favourites_refresh():
	"""Dynamically rebuilds favourites.xml and reloads the skin when a connection changes."""
	if xbmc is None:
		return
	try:
		import os
		import importlib.util
		# This writer already consumes the new snapshot. Avoid a nested refresh.
		window = _home()
		if window and window.getProperty('POVIL.FavouritesRefresh'):
			return

		current_skin = xbmc.getSkinDir()

		addon_path = xbmcvfs.translatePath(
			xbmcaddon.Addon('plugin.program.orderfavourites-hebrew').getAddonInfo('path')
		)
		module_file = os.path.join(addon_path, 'favourites_generator.py')

		if not os.path.isfile(module_file):
			_log('Auto-refresh: generator not found at %s' % module_file)
			return

		spec = importlib.util.spec_from_file_location('povil_favourites_generator', module_file)
		generator = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(generator)

		if generator.generate_favourites_xml(current_skin) is None:
			_log('Auto-refresh skipped: installed favourites could not be merged safely')
			return

		# A reload closes Kodi's keep-skin dialog and makes it revert the
		# first requested profile skin. The profile startup refreshes once
		# activation is confirmed; ordinary account changes still refresh.
		if (os.path.isfile(xbmcvfs.translatePath('special://profile/kodipovil.profile_gui_defaults.xml')) or
				xbmc.getCondVisibility('Window.IsVisible(yesnodialog)')):
			return
		xbmc.executebuiltin('ReloadSkin()')
		_log('Auto-refresh: Favourites regenerated and skin reloaded for %s' % current_skin)
	except Exception as e:
		_log('Auto-refresh failed: %s' % e)

# ---------------------------------------------------------------------------
# Session cache
# ---------------------------------------------------------------------------
def _home():
	try:
		return xbmcgui.Window(10000)
	except Exception:
		return None


def _stat_token(addon_id):
	try:
		path = xbmcvfs.translatePath('special://profile/addon_data/%s/settings.xml' % addon_id)
		st = os.stat(path)
		return '%d:%d' % (st.st_mtime_ns, st.st_size)
	except Exception:
		return '-'


def _fingerprint():
	parts = [_stat_token(addon_id) for addon_id, _ in _SOURCES]
	return '' if all(p == '-' for p in parts) else '|'.join(parts)


def _profile_key():
	try:
		return os.path.normcase(os.path.realpath(xbmcvfs.translatePath('special://profile/')))
	except Exception:
		return ''


def _is_here(addon_id):
	"""Account Manager may have been removed and its settings left behind. POV itself is always here: where it is not found,
	a new version of it is just coming into its place."""
	if addon_id == POV_ID:
		return True
	try:
		return (bool(xbmc.getCondVisibility('System.HasAddon(%s)' % addon_id)) or
				any(os.path.isdir(xbmcvfs.translatePath('special://%s/addons/%s/' % (root, addon_id))) for root in ('home', 'xbmc')))
	except Exception:
		return True


def _saved_settings(addon_id):
	"""{id: value} from the file in which Kodi keeps the add-on's settings for this profile; {} where there is none, None
	where it cannot be read right now (Kodi is just writing it).

	The file, not xbmcaddon.Addon(): Kodi opens no add-on that is switched off, and every one is for a moment while a new
	version comes into its place or POV is started again after a change of ours in it. Its accounts were taken for
	disconnected then: the lists of TMDb went out of the viewer's favourites with an update, and stayed out (a viewer,
	28 Dec 2026)."""
	try:
		from xml.etree import ElementTree
		path = xbmcvfs.translatePath('special://profile/addon_data/%s/settings.xml' % addon_id)
		if not os.path.isfile(path):
			return {}
		return {row.get('id'): row.text or row.get('value') or '' for row in ElementTree.parse(path).getroot().iter('setting')}
	except Exception as e:
		_log('the settings of %s cannot be read now: %r' % (addon_id, e))
		return None


def _read_states():
	"""{service: True | False | None (nobody can say right now)}. One small file per source, never once per item."""
	states = dict.fromkeys(_SERVICES, False)
	for addon_id, id_map in _SOURCES[:1] if STRICT_ACCTMGR else _SOURCES:
		saved = _saved_settings(addon_id) if _is_here(addon_id) else {}
		for svc, setting_ids in id_map.items():
			if states[svc]:
				continue
			if saved is None:
				states[svc] = None
			elif any(saved.get(sid, '').strip() for sid in setting_ids):
				states[svc] = True
	return states


def _is_fresh(cached, fp, now):
	if fp:
		return cached.get('fp') == fp
	return (now - cached.get('ts', 0)) < _L2_TTL_NOFP


def _snapshot():
	now = time.time()
	profile = _profile_key()
	mem = _mem.get('snap')
	if mem and mem.get('profile') == profile and (now - mem['checked']) < _L1_TTL:
		return mem
	fp = _fingerprint()
	win = _home()
	snap = None
	old_svc = None

	if win is not None:
		try:
			raw = win.getProperty(_WIN_PROP)
			cached = json.loads(raw) if raw else None
			if cached and cached.get('profile') == profile:
				old_svc = cached.get('svc')
				if _is_fresh(cached, fp, now):
					snap = cached
		except Exception:
			snap = None
	if snap is None:
		new_svc = _read_states()
		unsure = [svc for svc, on in new_svc.items() if on is None]
		for svc in unsure:          # as it was known last, and asked again next time
			new_svc[svc] = (old_svc or {}).get(svc)
		snap = {'fp': '' if unsure else fp, 'ts': now, 'svc': new_svc, 'profile': profile}
		_log('state rebuilt: %s' % (snap['svc'],), getattr(xbmc, 'LOGINFO', None))
		if win is not None:
			try:
				win.setProperty(_WIN_PROP, json.dumps(snap))
				# one flag per service for skins (Onyx's favourites chips): a
				# condition reads a plain property cheaply, never the JSON
				for _svc, _on in new_svc.items():
					if _on is not None:         # (nobody can say: what the screen shows stays)
						win.setProperty('povil.svc.%s' % _svc, '1' if _on else '')
			except Exception:
				pass

		if old_svc is not None and old_svc != new_svc:
			_log('Service connection state changed! Triggering UI refresh.')
			_trigger_favourites_refresh()

	snap = dict(snap)
	snap['checked'] = now
	_mem['snap'] = snap
	return snap


def invalidate():
	"""Drop both cache tiers. Call right after an account is (dis)connected."""
	_mem.clear()
	win = _home()
	if win is not None:
		try:
			win.clearProperty(_WIN_PROP)
			for _svc in _SERVICES:
				win.clearProperty('povil.svc.%s' % _svc)
		except Exception:
			pass


def _umbrella_installed():
	mem = _mem.get('umbrella')
	now = time.time()
	if mem and (now - mem[0]) < _L1_TTL:
		return mem[1]
	try:
		ok = bool(xbmc.getCondVisibility('System.HasAddon(%s)' % UMBRELLA_ID))
	except Exception:
		ok = False
	_mem['umbrella'] = (now, ok)
	return ok


def is_service_active(service):
	"""True when `service` is usable.
	Empty / unknown names mean "no requirement" (parity with the old
	favourites_generator._check_condition, which returned True)."""
	svc = (service or '').strip().lower()

	# Prefix with '!' to negate (e.g., '!trakt' returns True only if Trakt is disconnected).

	if svc.startswith('!'):
		return not is_service_active(svc[1:])

	if svc == 'umbrella':
		return _umbrella_installed()
	if svc in _SERVICES:
		return bool(_snapshot()['svc'].get(svc, False))
	if svc:
		_log('unknown service %r treated as active' % svc)
	return True


def connection(service):
	"""is_service_active(), or None while nobody can say: then whatever stands on the screen stays as it is."""
	svc = (service or '').strip().lower()
	if svc.startswith('!'):
		on = connection(svc[1:])
		return None if on is None else not on
	return _snapshot()['svc'].get(svc) if svc in _SERVICES else is_service_active(svc)


# ---------------------------------------------------------------------------
# Payload parsing (never eval())
# ---------------------------------------------------------------------------
def _loads(text):
	try:
		return json.loads(text)
	except Exception:
		pass
	try:
		import ast
		return ast.literal_eval(text)
	except Exception:
		return None


def _fields(item):
	"""-> (action, mode) for a dict row, a dict/JSON repr string, or a POV
	plugin:// URL (also inside ActivateWindow(...)/RunPlugin(...) wrappers)."""
	if isinstance(item, dict):
		return str(item.get('action') or ''), str(item.get('mode') or '')
	if isinstance(item, str):
		s = item.strip()
		if s[:1] in ('{', '['):
			obj = _loads(s)
			return _fields(obj) if isinstance(obj, dict) else ('', '')
		if 'plugin://' in s and 'plugin.video.pov' not in s:
			return '', ''
		query = s.split('?', 1)[1] if '?' in s else s
		params = dict(parse_qsl(query, keep_blank_values=True))
		return params.get('action', ''), params.get('mode', '')
	return '', ''


def service_of(item):
	"""Which external service does this row require? None = public/local."""
	action, mode = _fields(item)
	if not action and not mode:
		return None
	for svc, action_re, mode_re in _RULES:
		if (action and action_re.match(action)) or (mode and mode_re.match(mode)):
			return svc
	return None


def is_item_visible(item):
	svc = service_of(item)
	return svc is None or connection(svc) is not False


def _coerce_list(value):
	if isinstance(value, (list, tuple)):
		return list(value)
	if isinstance(value, str):
		obj = _loads(value.strip())
		if isinstance(obj, (list, tuple)):
			return list(obj)
	return None


# ---------------------------------------------------------------------------
# Hook entry point (POV navigator.build_shortcut_folder_list)
# ---------------------------------------------------------------------------
def filter_navigator_list(list_items, list_name=None):
	"""Hide disconnected personal rows and repair known build MDBList routes.
	Input is never mutated; on ANY failure the
	original object is returned unchanged."""
	try:
		items = _coerce_list(list_items)
		if items is None:
			return list_items
		states = _snapshot()['svc']
		kept = []
		for it in items:
			svc = service_of(it)
			if svc is None or states.get(svc, False) is not False:
				canonical = _MDBLIST_ROWS.get(list_name)
				if (canonical and isinstance(it, dict)
						and it.get('action') == 'mdblist_watchlist'
						and it.get('mode') == canonical['mode']
						and it.get('name') == canonical['name']):
					it = dict(it, action=canonical['action'])
				kept.append(it)
		removed = len(items) - len(kept)
		if removed:
			_log('%r: hid %d unauthorised row(s)' % (list_name, removed), getattr(xbmc, 'LOGDEBUG', None))
		return kept
	except Exception as e:
		_log('filter_navigator_list failed, list left untouched: %r' % (e,))
		return list_items
