"""Tonight uses the build's exact rating math and only reads the active profile's existing snapshots."""
import re,struct,time
from studio_core21 import rows,load
SITES = (('tmdb', 10.0), ('imdb', 10.0), ('trakt', 1.0), ('tomato', 1.0), ('popcorn', 1.0), ('meta', 1.0),
         ('letterboxd', 20.0))

def tenths(text, scale=10.0):
    """'6.6' -> 66, '71%' -> 71 (scale 1), '' or nonsense or nothing above zero -> 0."""
    try:
        value = float(str(text).strip().rstrip('%'))
    except (TypeError, ValueError):
        return 0
    if not 0 < value * scale <= 100:
        return 0
    return int(value * scale + 0.5)

def shown(rating):
    """POV's figure as Kodi writes it on the screen: 6.634 -> '6.6'; '' for none. Kodi keeps a rating in four
    bytes, so 6.05 is a hair above itself there and shows as 6.1 (the reviewer): rounded from the same four."""
    try:
        value = struct.unpack('f', struct.pack('f', float(rating)))[0]
    except (TypeError, ValueError, OverflowError, struct.error):
        return ''
    return '%.1f' % value if 0 < value <= 10 else ''

def entry_of(ratings):
    """[sum in tenths, how many, is TMDb's among them] for one title's figures as ratings.shape() gives them;
    None when the title has none."""
    total = count = 0
    has_tmdb = False
    for site, scale in SITES:
        value = tenths((ratings or {}).get(site), scale)
        if value:
            total, count = total + value, count + 1
            has_tmdb = has_tmdb or site == 'tmdb'
    return [total, count, has_tmdb] if count else None

def average(entry, own=''):
    """'6.7' for a title's entry and POV's own figure (TMDb's: counted when Trakt gave none for TMDb -- the
    row shows it then too); '' when there is nothing to average."""
    total, count, has_tmdb = 0, 0, False
    if isinstance(entry, (list, tuple)) and len(entry) == 3:
        try:
            total, count, has_tmdb = int(entry[0]), int(entry[1]), bool(entry[2])
        except (TypeError, ValueError):
            total, count, has_tmdb = 0, 0, False
    if count <= 0 or total <= 0:
        total, count, has_tmdb = 0, 0, False
    mine = tenths(own)
    if mine and not has_tmdb:
        total, count = total + mine, count + 1
    if not count:
        return ''
    return '%d.%d' % divmod((2 * total + count) // (2 * count), 10)

_STATES={'tomato_state':('certified','fresh','rotten'),'popcorn_state':('upright','spilled'),'meta_tone':('mixed','bad','good')}
_VALUE=re.compile(r'[0-9]{1,3}(?:\.\d)?%?')
def ratings(item,data,now):
 at=data.get('at')
 grades=data.get('ratings')
 row={}
 if data.get('ok') is True and isinstance(at,(int,float)) and 0<=now-at<259200 and isinstance(grades,dict):
  for site,scale in SITES:
   value=grades.get(site)
   if not isinstance(value,str)or not _VALUE.fullmatch(value):continue
   if value.endswith('%')!=(site in ('trakt','tomato','popcorn'))or not tenths(value,scale):continue
   row[site]=value
  for site,suffix in [('tomato','_state'),('popcorn','_state'),('meta','_tone')]:
   if site not in row:continue
   field=site+suffix;state=grades.get(field);points=tenths(row[site],1.)
   if state not in _STATES[field]:
    if site=='meta':state='good'if points>=61 else 'mixed'if points>=40 else 'bad'
    elif site=='tomato':state='fresh'if points>=60 else 'rotten'
    else:state='upright'if points>=60 else 'spilled'
   row[field]=state
 own=shown(item.get('own')) or shown(item.get('grade'))
 row['avg']=average(entry_of(row),own)
 if own and 'tmdb'not in row:row['tmdb']=own
 return row

def select(u,items,cache,minimum,combined,valid):
 """Filter before the display cap. Never issue another catalog request to fill a short page."""
 if not items or not valid():return []
 folder=u.root/'addon_data/plugin.program.kodipovilwizard/ratings'
 chosen=[];now=time.time()
 for i in range(0,len(items),40):
  if not valid():raise InterruptedError
  batch=items[i:i+40]
  def identity(d):return (d['kind'],d['num'],d.get('own'),d.get('grade'))
  missing=[d['num']for d in batch if identity(d)not in cache]
  mapping={}
  if missing:
   query="SELECT tmdb_id,imdb_id FROM metadata WHERE db_type=? AND tmdb_id IN ("+','.join('?'for _ in missing)+')'
   mapping={str(n):k for n,k in rows(u.pov/'metacache.db',query,[batch[0]['kind']]+missing)}
  for item in batch:
   k=identity(item)
   row=cache.get(k)
   if row is None:
    tag=mapping.get(item['num']);data={}
    if isinstance(tag,str)and re.fullmatch(r'tt[0-9]{1,10}',tag):
     name=('movie-' if item['kind']=='movie'else 'show-')+tag+'.json'
     data=load(folder/name,4096)
    row=ratings(item,data,now)
    if len(cache)>=256:cache.pop(next(iter(cache)))
    cache[k]=row
   if combined and tenths(row.get('avg'))<tenths(combined):continue
   if minimum and tenths(row.get('tmdb'))<tenths(minimum):continue
   item['rt']=row;chosen.append(item)
   if len(chosen)==40:return chosen
 return chosen
