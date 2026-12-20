"""
pov_my_lists.py
Engine V2 decoupled patch module -- "My Movies" / "My Series" feature.

Populates self.list for the four merged personal-list actions the
home-screen tiles point at:
    tmdb_my_movies / trakt_my_movies / mdblist_my_movies (movies.py)
    tmdb_my_tvshows / trakt_my_tvshows / mdblist_my_tvshows (tvshows.py)

POV has no native action by these names, so without this module the
tiles build an empty directory.

FIXES vs. the legacy in-memory patcher this replaces
------------------------------------------------------
1. No blanket `except Exception: pass` around the whole fetch. Each
   source is fetched independently and a failure there is logged via
   xbmc.log (source, media type, page, exception) and treated as "zero
   items from this source" rather than aborting the merge entirely --
   e.g. if Trakt watchlist times out but favorites succeeds, the user
   still sees favorites instead of a blank tile with no signal at all.
   This logging is self-contained (doesn't import pov_content_logger),
   so it still works even if that module's patch didn't apply this
   boot. The functions below are also on pov_content_logger's
   TRACE_TARGETS list, so anything NOT caught here (e.g. a bug in the
   merge/dedup logic itself) is still caught by that settrace hook
   before POV's own untouched `except: pass` in run() swallows it.
2. Recent Trakt/MDBList views merge full cached native lists, order by
   addition time and deduplicate BEFORE the combined page slice. A newer
   watchlist entry therefore precedes an older collection entry, and
   duplicate entries cannot leak onto another page. Native filters remain
   in use. Explicit release sorting, TMDB and an unpatched host keep the
   original per-source merge path during staggered updates.
"""
try:
	import xbmc
except Exception:
	xbmc = None

MOVIE_ACTIONS = ('tmdb_my_movies', 'trakt_my_movies', 'mdblist_my_movies')
TVSHOW_ACTIONS = ('tmdb_my_tvshows', 'trakt_my_tvshows', 'mdblist_my_tvshows')

_LOG_PREFIX = '[POV Wizard][MyLists]'


def _log(msg):
	if xbmc is None:
		return
	try:
		xbmc.log('%s %s' % (_LOG_PREFIX, msg), xbmc.LOGWARNING)
	except Exception:
		pass


def _safe_fetch(fn, media_type, page_no, source_label):
	"""Call fn(media_type, page_no) -> (data, total_pages). On failure,
	log with enough context to act on and return an empty contribution
	instead of aborting the whole merge."""
	try:
		data, total_pages = fn(media_type, page_no)
		if source_label.startswith('mdblist_'):
			_log('%s media=%s page=%s rows=%d pages=%s' % (
				source_label, media_type, page_no, len(data or []), total_pages))
		return data or [], total_pages or 0
	except Exception as e:
		if source_label.startswith('mdblist_'):
			from pov_mdblist_patch_logic import MDBListUnavailable, notify_unavailable
			if isinstance(e, MDBListUnavailable):
				notify_unavailable()
		_log('%s fetch failed (media_type=%r, page=%r): %r' % (
			source_label, media_type, page_no, e))
		return [], 0


def _recent_merge_enabled(media_type, page_no):
	"""Use full cached native lists only when the host supports our sentinel."""
	if not isinstance(page_no, int) or page_no < 1:
		return False
	try:
		from modules import settings, utils
		return (settings.lists_sort_order('collection') == 1
		        and settings.lists_sort_order('watchlist', media_type) == 1
		        and utils.paginate_list([], 'povil_merge_all')[1] == 1)
	except Exception:
		return False


def _host_takes_items():
	"""POV 6.12.04 builds a row from the list item itself: movie_meta / tvshow_meta(media_obj, ...) read {'id': tmdb}
	or {'movie'|'show': {'ids': ...}}. Before, (id_type, id), with self.id_type naming the kind of id. The bare ids
	this module gave built nothing on 6.12.04 (my lists and "הכי נצפים בבילד" empty; found 6 Dec 2026)."""
	try:
		from indexers import metadata
		return metadata.movie_meta.__code__.co_varnames[:1] == ('media_obj',)
	except Exception:
		return False


def _trakt_ids(item):
	"""A Trakt row's ids: 'media_ids' before POV 6.12.04, {'movie'|'show': {'ids': ...}} from it."""
	ids = item.get('media_ids')
	if not isinstance(ids, dict):
		inner = item.get('movie') or item.get('show')
		ids = inner.get('ids') if isinstance(inner, dict) else None
	return ids if isinstance(ids, dict) else {}


def _as_items(rows, kind, trakt=False):
	"""`rows` (TMDb ids, or Trakt ids dicts) as the host's list items; unchanged for a POV before 6.12.04."""
	if not _host_takes_items():
		return rows
	if trakt:
		key = 'movie' if kind == 'movie' else 'show'
		return [{key: {'ids': ids}} for ids in rows]
	return [{'id': item} for item in rows]


def _show_total(sources, media_type, merged, complete):
	if complete and sources and not sources[0][1].startswith('tmdb_'):
		try:
			import povil_saved_counts
			povil_saved_counts.merged(media_type, sources, len(merged))
		except Exception:
			pass


def _merge_recent(fns_and_labels, media_type, page_no, trakt=False):
	"""Deduplicate the newest occurrence, then paginate the combined timeline.

	Native provider methods retain their filters and caches. The sentinel only
	defers their local page slice; it does not fetch additional provider pages.
	"""
	from modules import settings
	from pov_mdblist_patch_logic import newest_personal_items
	rows = []
	complete = True
	for fn, label in fns_and_labels:
		data, _pages = _safe_fetch(fn, media_type, 'povil_merge_all', label)
		complete = complete and _pages == 1
		rows.extend(item for item in data if isinstance(item, dict))
	seen, merged = set(), []
	for item in newest_personal_items(rows):
		value = _trakt_ids(item) if trakt else item.get('id')
		key = (value.get('tmdb') or value.get('imdb') or value.get('trakt')) if trakt else value
		if key is not None and key not in seen:
			seen.add(key)
			merged.append(value)
	_show_total(fns_and_labels, media_type, merged, complete)
	if not settings.paginate():
		return merged, 1 if merged else 0
	limit = max(1, settings.page_limit())
	pages = (len(merged) + limit - 1) // limit
	start = (page_no - 1) * limit
	return merged[start:start + limit], pages


def _merge_tmdb_or_mdblist(fns_and_labels, media_type, page_no):
	"""Used for both TMDB and MDBList as both expect native TMDB IDs in the final list."""
	if (all(label.startswith('mdblist_') for _fn, label in fns_and_labels)
	        and _recent_merge_enabled(media_type, page_no)):
		return _merge_recent(fns_and_labels, media_type, page_no)
	complete = page_no == 1
	seen, merged, total_pages = set(), [], 0
	for fn, label in fns_and_labels:
		data, pages = _safe_fetch(fn, media_type, page_no, label)
		complete = complete and pages == 1
		total_pages = max(total_pages, pages)
		for item in data:
			item_id = item.get('id') if isinstance(item, dict) else item
			if item_id is not None and item_id not in seen:
				seen.add(item_id)
				merged.append(item_id)
	_show_total(fns_and_labels, media_type, merged, complete)
	return merged, total_pages


def _merge_trakt(fns_and_labels, media_type, page_no):
	if _recent_merge_enabled(media_type, page_no):
		return _merge_recent(fns_and_labels, media_type, page_no, trakt=True)
	complete = page_no == 1
	seen, merged, total_pages = set(), [], 0
	for fn, label in fns_and_labels:
		data, pages = _safe_fetch(fn, media_type, page_no, label)
		complete = complete and pages == 1
		total_pages = max(total_pages, pages)
		for item in data:
			if isinstance(item, dict):
				ids = _trakt_ids(item)
				key = ids.get('tmdb') or ids.get('imdb') or ids.get('trakt')
				if key is not None and key not in seen:
					seen.add(key)
					merged.append(ids)
	_show_total(fns_and_labels, media_type, merged, complete)
	return merged, total_pages


def _populate(instance, page_no, actions, tmdb_media_type, trakt_mdblist_media_type):
	if instance.action not in actions:
		return

	# Check service status early to prevent redundant API calls / timeouts
	try:
		import pov_visibility_mgr
		if instance.action.startswith('tmdb_'):
			service = 'tmdb'
		elif instance.action.startswith('mdblist_'):
			service = 'mdblist'
		else:
			service = 'trakt'

		if not pov_visibility_mgr.is_service_active(service):
			instance.list = []
			return
	except Exception:
		if xbmc:
			xbmc.log('[POV Wizard][MyLists] pov_visibility_mgr unavailable, skipping service status check', xbmc.LOGWARNING)

	total_pages = 0
	if instance.action.startswith('tmdb_'):
		from indexers.tmdb_api import tmdb_favorites, tmdb_watchlist
		merged, total_pages = _merge_tmdb_or_mdblist(
			((tmdb_favorites, 'tmdb_favorites'), (tmdb_watchlist, 'tmdb_watchlist')),
			tmdb_media_type, page_no
		)
		instance.list = _as_items(merged, tmdb_media_type)

	elif instance.action.startswith('mdblist_'):
		from indexers.mdblist_api import mdblist_watchlist, mdblist_collection
		# MDBList uses 'movies'/'shows' like Trakt, and returns dicts where 'id' is TMDB
		merged, total_pages = _merge_tmdb_or_mdblist(
			((mdblist_collection, 'mdblist_collection'), (mdblist_watchlist, 'mdblist_watchlist')),
			trakt_mdblist_media_type, page_no
		)
		instance.list = _as_items(merged, tmdb_media_type)

	elif instance.action.startswith('trakt_'):
		instance.id_type = 'trakt_dict'
		from indexers.trakt_api import trakt_collection, trakt_watchlist, trakt_favorites
		merged, total_pages = _merge_trakt(
			((trakt_collection, 'trakt_collection'),
			 (trakt_watchlist, 'trakt_watchlist'),
			 (trakt_favorites, 'trakt_favorites')),
			trakt_mdblist_media_type, page_no
		)
		instance.list = _as_items(merged, tmdb_media_type, trakt=True)

	if total_pages > 2:
		instance.total_pages = total_pages
	if isinstance(page_no, int) and total_pages > page_no:
		instance.new_page = {'new_page': str(page_no + 1)}


# "הכי נצפים אצלנו" (Wizard 0.5.64, community_top.py): the build's own Top 10, TMDb ids the Wizard keeps in its
# community_top.json; POV builds them as any TMDb list (no action of POV's has these names: its own lookup of the
# action fails quietly and none of its branches touch the list).
COMMUNITY_ACTIONS = {'povil_community_movies': 'movie', 'povil_community_tvshows': 'tv'}
COMMUNITY_FILE = 'special://profile/addon_data/plugin.program.kodipovilwizard/community_top.json'


def community_ids(kind, path=None):
	"""The build's own list of `kind` ('movie' / 'tv'): TMDb ids, at most 20; [] when there is none."""
	import json
	try:
		if path is None:
			import xbmcvfs
			path = xbmcvfs.translatePath(COMMUNITY_FILE)
		with open(path, encoding='utf-8') as f:
			data = json.load(f)
		ids = data.get(kind) if isinstance(data, dict) else None
		return [i for i in ids if isinstance(i, int) and 0 < i < 100000000][:20] if isinstance(ids, list) else []
	except Exception:
		return []


def _community(instance):
	kind = COMMUNITY_ACTIONS.get(instance.action)
	if not kind:
		return False
	instance.id_type = 'tmdb_id'
	instance.list = _as_items(community_ids(kind), kind)
	instance.new_page = {}
	return True


def maybe_populate_movies(instance, page_no):
	if _community(instance):
		return
	if instance.action not in MOVIE_ACTIONS:
		return
	_populate(instance, page_no, MOVIE_ACTIONS, 'movie', 'movies')


def maybe_populate_tvshows(instance, page_no):
	if _community(instance):
		return
	if instance.action not in TVSHOW_ACTIONS:
		return
	_populate(instance, page_no, TVSHOW_ACTIONS, 'tv', 'shows')
