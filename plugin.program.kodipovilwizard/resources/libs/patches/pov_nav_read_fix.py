# File: plugin.program.kodipovilwizard/resources/libs/patches/pov_nav_read_fix.py

import ast
import types
import xbmc

temporary = False


def temporary_menu(nav, cache, ku):
    """Serve read-only categories only when POV would block on an exclusive SQLite lock."""
    global temporary
    temporary = False
    name = nav.list_name
    if name not in ('MovieList', 'TVShowList') or cache.get_memory_cache(name, 'default'):
        return False
    import sqlite3
    from pathlib import Path
    import xbmcvfs
    path = Path(xbmcvfs.translatePath(cache.db_file))
    if not path.is_file():
        return False
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.12)
        try:
            db.execute('SELECT 1 FROM navigator LIMIT 1').fetchone()
        finally:
            db.close()
        return False
    except sqlite3.OperationalError as exc:
        if 'locked' not in str(exc).lower() and 'busy' not in str(exc).lower():
            return False

    from modules import menu_lists
    defaults = [dict(item) for item in menu_lists.main_menus[name]
                if item.get('mode') and item.get('name') and item.get('isFolder') != 'false']
    if not defaults:
        return False
    # Default positions do not describe the viewer's edited menu. Keep edit
    # commands out of this temporary listing and never cache it for later use.
    temporary = True
    handle = nav.params_get('handle')
    for item in defaults:
        item['name'] = ku.local_string(item['name'])
        item['exclude_external'] = 'true'
        nav._add_item(item, item.get('iconImage', ''))
    ku.set_category(handle, ku.local_string(nav.params_get('name')))
    ku.set_content(handle, '')
    ku.end_directory(handle, False)
    xbmc.log('[POV IL] temporary categories while menu database is locked', xbmc.LOGINFO)
    return True


def run(navigator_cache_instance):
    """
    Shadows the jsloads method on the instantiated navigator_cache singleton.
    Provides a safe fallback to ast.literal_eval for legacy Python repr() formatted DB rows.
    """
    try:
        if not hasattr(navigator_cache_instance, 'jsloads'):
            return

        # Capture the original bound method
        original_jsloads = navigator_cache_instance.jsloads

        def safe_jsloads(self, raw):
            try:
                # 1. Attempt standard JSON load (native upstream behavior)
                return original_jsloads(raw)
            except Exception:
                # Catch failures caused by repr() formatted single quotes in SQLite
                pass

            try:
                # 2. Fallback to literal evaluation
                obj = ast.literal_eval(raw)

                # 3. Guard: Raising ensures upstream except blocks correctly handle corrupt records
                if not isinstance(obj, (list, dict)):
                    raise ValueError("Evaluated literal is not a valid menu container")

                return obj
            except Exception as e:
                # If everything fails, re-raise to maintain upstream error handling flows
                raise e

        # Bind the wrapped interceptor directly to the instance, shadowing the base class method
        navigator_cache_instance.jsloads = types.MethodType(safe_jsloads, navigator_cache_instance)

        xbmc.log("[WIZARD] POV Navigator Read Fix applied successfully (jsloads shadowed)", xbmc.LOGINFO)

    except Exception as e:
        xbmc.log(f"[WIZARD] POV Navigator Read Fix failed during injection: {e}", xbmc.LOGERROR)