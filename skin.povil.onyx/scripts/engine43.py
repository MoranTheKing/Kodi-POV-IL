"""Opt-in, local source fit for both players. Retains only format buckets, never URLs or hashes."""
import json
import re
import time
from urllib.parse import urlencode

DEVICE='formats43.json'


def traits(row):
    text=' '.join(str(row.get(k) or '')[:180] for k in ('quality','name','URLName','release_title','release','source','info')).lower()
    pixel=2160 if re.search(r'\b(4k|uhd|2160p?)\b',text) else 1080 if '1080' in text else 720 if '720' in text else 0
    hdr='DV' if re.search(r'\b(dv|dovi|dolby.vision)\b',text) else 'HDR' if 'hdr' in text else 'SDR' if 'sdr' in text else '?'
    codec='AV1' if 'av1' in text else 'HEVC' if re.search(r'hevc|[hx].?265',text) else 'AVC' if re.search(r'avc|[hx].?264',text) else '?'
    try:
        size=float(row.get('size',0))
        if size>10**7:size/=1073741824
        if not 0<size<=500:size=0
    except (TypeError,ValueError):size=0
    return '%d/%s/%s/%s'%(pixel,hdr,codec,'large' if size>20 else 'small' if size else '?')


def observe(model,group,delay,stalls,success):
    if not re.fullmatch(r'(0|720|1080|2160)/(DV|HDR|SDR|\?)/(AV1|HEVC|AVC|\?)/(large|small|\?)',group):return
    data=model.setdefault(group,{})
    n=min(18,max(0,int(data.get('n',0))))
    score=round(max(0,100-min(60,stalls*18)-min(30,max(0,delay-2)*3)) if success else 0)
    data.update(n=n+1,value=round((data.get('value',0)*n+score)/(n+1)),last=int(time.time()))


def order(items,model,light=False,skip=None):
    results=[]
    for i,x in enumerate(items[:300]):
        if not isinstance(x,dict) or x.get('cloud_folder') or x.get('povil_double')==2 or x.get('uncached') or x.get('cached') is False:continue
        if 'uncached' in str(x.get('source','')).lower() or (skip and skip(x)):continue
        g=traits(x)
        pixel,hdr,codec,size=g.split('/')
        if pixel=='0':continue
        points={720:9,1080:18,2160:12 if light else 23}[int(pixel)]
        if light:
            points-=14*(size=='large')+12*(codec=='AV1')+9*(hdr in ('DV','HDR'))
        record=model.get(g,{})
        if record.get('n',0)>=2:points+=(record['value']-70)*.68
        if x.get('povil_he_matched') is True:points+=12
        results.append((points,-i))
    return -max(results)[1] if results else None


def promote(items,model,light=False,skip=None):
    n=order(items,model,light,skip)
    if n is None:return
    item=items.pop(n)
    item['onyx43_fit']=True
    items.insert(0,item)
    return item


def route(d,engine):
    kind=d['kind']
    n=d['num']
    if kind not in ('movie','tvshow') or not re.fullmatch('[1-9][0-9]{0,8}',n):return ''
    series=kind=='tvshow'
    if engine=='Umbrella':
        title=str(d.get('original') or d.get('title') or '')[:148]
        year=str(d.get('year') or '')
        if not title or not re.fullmatch('[12][0-9]{3}',year):return ''
        imdb=d.get('imdb') or ''
        if not re.fullmatch('tt[0-9]{5,11}',imdb):imdb=''
        tvdb=str(d.get('tvdb') or '')
        args=dict(action='seasons' if series else 'play_Item',tmdb=n,imdb=imdb,year=year)
        if series:args.update(tvshowtitle=title,tvdb=tvdb if tvdb.isdigit() and tvdb!='0' else '')
        else:args.update(title=title)
        link='plugin://plugin.video.umbrella/?'+urlencode(args)
    elif engine=='POV':
        link='plugin://plugin.video.pov/?mode='+('build_season_list' if series else 'play_media&mediatype=movie')+'&tmdb_id='+n
    else:return ''
    return ('ActivateWindow(Videos,"%s",return)' if series else 'RunPlugin("%s")')%link


def available(u):
    return [e for e in ('POV','Umbrella') if u.vis('System.AddonIsEnabled(plugin.video.'+e.lower()+')')]


def preferred(u):
    try:
        import xbmcaddon
        val=xbmcaddon.Addon('service.subtitles.kodipovilai').getSetting('search_provider')
    except Exception:val=''
    options=available(u)
    if val.lower()=='umbrella' and 'Umbrella' in options:return 'Umbrella'
    return options[0] if options else ''


def launch(u,d,engine=None):
    if not u.allowed():return
    engine=engine or preferred(u)
    if engine not in available(u):return u.note('התוסף שבחרתם אינו פעיל')
    cmd=route(d,engine)
    if cmd and u.allowed():u.call(cmd)
    else:u.note('חסרים פרטים')


def quality(u,d):
    from studio_core21 import load
    if d['kind']!='movie':return 0
    rec=load(u.root/'addon_data/plugin.program.kodipovilwizard/source_memory'/('movie_'+d['num']+'_s0_e0.json'),24000)
    return int(traits(rec).split('/')[0]) if rec else 0


def lighter5(items,home):
    """(Onyx 5, "stuck?") The best file within the limit goes first, and stuck5.py, which waits, is told; or that there is none."""
    try:
        limit=json.loads(home.getProperty('five.lighter'))
        top,px=float(limit['gb']),int(limit['px'])
    except (ValueError,KeyError,TypeError):return
    if type(items)!=list or not 0<=time.time()-limit.get('t',0)<120:return
    best=None
    for i,x in enumerate(items[:900]):
        if not isinstance(x,dict) or x.get('cloud_folder') or x.get('povil_double')==2 or x.get('uncached') or x.get('debrid_uncached') or x.get('cached') is False:continue
        if 'uncached' in (str(x.get('source',''))+str(x.get('cache_provider',''))).lower():continue
        pixel,hdr,codec,_=traits(x).split('/')
        try:
            gb=float(x.get('size') or 0)
            if gb>10**7:gb/=1073741824
        except (TypeError,ValueError):continue
        if pixel=='0' or not .05<gb<=top or int(pixel)>px or (codec=='AV1' and limit.get('v')=='box'):continue
        rank=(x.get('povil_he_matched') is True,int(pixel),gb,-i)
        if best is None or rank>best[0]:best=(rank,i)
    if best is None:return home.setProperty('five.lighter','none')
    item=items.pop(best[1])
    item['onyx43_fit']=True
    items.insert(0,item)
    home.setProperty('five.lighter','found|%d|%.1f'%(best[0][1],best[0][2]))


def hook(items,mode='recommend',engine='POV'):
    """Enabled by a local preference on the Onyx skin."""
    import xbmc,xbmcvfs,xbmcgui
    from pathlib import Path
    if xbmc.getSkinDir()!='skin.povil.onyx':return
    if xbmc.getCondVisibility('Skin.HasSetting(POVILChild)'):return
    profile=Path(xbmcvfs.translatePath('special://profile/'))
    if (profile/'povil.child-profile').exists() or xbmcgui.Window(10000).getProperty('POVIL.ChildProfile').lower()=='true':return
    if mode=='recommend' and xbmcgui.Window(10000).getProperty('five.lighter').startswith('{'):return lighter5(items,xbmcgui.Window(10000))
    directory=profile/'addon_data/skin.povil.onyx'
    def read(f):
        try:
            with (directory/f).open('rb')as handle:return json.loads(handle.read(96000))
        except Exception:return {}
    if read('screen43.json').get('learn') is not True:return
    if mode=='recommend':
        if type(items)!=list or not items:return
        def skip(x):
            if x.get('_pin_top') or x.get('povil_double') or x.get('debrid_uncached'):return True
            if 'uncached' in str(x.get('cache_provider','')).lower():return True
            return False
        i=order(items,read(DEVICE),xbmc.getCondVisibility('Skin.HasSetting(Onyx2LowMotion)'),skip)
        if i is not None:
            items[i]['onyx43_fit']=True
            return i
    elif isinstance(items,dict) and not xbmc.getCondVisibility('Player.HasVideo'):
        group=traits(items)
        if group.startswith('0/'):return
        window=xbmcgui.Window(10000)
        window.setProperty('studio.sample43',group+'|'+str(time.monotonic()))
        xbmc.executebuiltin('RunScript(special://skin/scripts/onyx21.py,sample43)')


def sample(u,start_limit=20,max_time=90):
    """Count format performance only while the chosen, non-trailer media plays."""
    if not u.allowed():return
    from studio_core21 import load
    marker=u.p('studio.sample43')
    if '|' not in marker:return
    group,stamp=marker.rsplit('|',1)
    try:t=float(stamp)
    except ValueError:return
    if not 0<=time.monotonic()-t<start_limit:return
    began=None
    stalls=0
    blocked=False
    while u.same() and u.p('studio.sample43')==marker and not u.mon.waitForAbort(.75):
        if u.child() or u.p('povil.tr.on') or u.p('studio.zap43'):return
        now=time.monotonic()
        if not u.vis('Player.HasVideo'):
            if began is not None or now-t>start_limit:return
            continue
        if began is None:
            began=now
            delay=now-t
        buffering=u.vis('Player.Caching') and not u.vis('Player.Paused')
        if buffering and not blocked:stalls+=1
        blocked=buffering
        if now-began>=max_time:
            if u.allowed() and load(u.store/'screen43.json',96000).get('learn') is True:
                model=load(u.store/DEVICE,48000)
                observe(model,group,delay,stalls,True)
                u.save(u.store/DEVICE,model)
            if u.p('studio.sample43')==marker:u.home.clearProperty('studio.sample43')
            return
