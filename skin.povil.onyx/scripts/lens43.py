"""Home lens applies to typed movie/TV rows only, never playback, kids, search, or season menus."""
import os
import time
import json

FILE='lens43.json'
def create(cards,filters):
    import datetime,rooms43
    day=datetime.date.today()
    known={rooms43.key(d):rooms43.matches(d,filters,day) for d in cards}
    return dict(day=day.isoformat(),entries=known)

def active():
    import xbmc,xbmcvfs
    if xbmc.getSkinDir()!='skin.povil.onyx' or not xbmc.getCondVisibility('Window.IsActive(home) + Skin.HasSetting(StudioLens43) + !Skin.HasSetting(POVILChild) + !String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)'):return {}
    root=xbmcvfs.translatePath('special://profile/')
    if os.path.isfile(os.path.join(root,'povil.child-profile')):return {}
    try:
        with open(os.path.join(root,'addon_data','skin.povil.onyx',FILE),'rb') as f:obj=json.loads(f.read(60000))
        if obj.get('day')==time.strftime('%Y-%m-%d') and isinstance(obj.get('entries'),dict):return obj['entries']
    except Exception:pass
    return {}

def keep(li,mapping):
    if not mapping:return True
    try:
        tag=li.getVideoInfoTag()
        kind=tag.getMediaType()
        n=str(tag.getUniqueID('tmdb') or '')
        if kind not in ('movie','tvshow') or not n.isdigit():return True
        return mapping.get(kind+':'+n) is not False
    except Exception:return True

def apply(items,mapping):
    if not mapping or type(items)!=list:return items
    # A live row can collapse during an update. Preserve the ordinary row if the lens would strand focus.
    filtered=[it for it in items if not isinstance(it,(tuple,list)) or len(it)<2 or keep(it[1],mapping)]
    return filtered or items
