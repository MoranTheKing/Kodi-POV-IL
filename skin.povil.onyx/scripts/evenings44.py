"""Season planning is a projection. Never write watched markers, schedules or playback queues."""
def groups(d,cache,requested):
    if d['kind']!='tvshow' or not d['s'] or not d['complete'] or not 2<=requested<=5:return []
    count=d['count']
    if count<requested:return []
    span,remainder=divmod(count,requested)
    known=cache.get('_episodes',{}).get(d['num'],set())
    rows=[]
    first=1
    for i in range(requested):
        size=span+int(i<remainder)
        end=first+size-1
        minutes=round(size*d['duration']/60) if 60<=d['duration']<=14400 else 0
        matches=sum(1 for n in range(first,end+1) if (d['s'],n) in known)
        rows.append((first,end,minutes,matches))
        first=end+1
    return rows

def lines(rows):
    for i,(start,end,minutes,hits) in enumerate(rows):
        span='פרק %d'%start if start==end else 'פרקים %d עד %d'%(start,end)
        mins='כ־%d דק׳'%minutes if minutes else ''
        size=end-start+1
        label='עברית מלאה' if hits==size else '%d/%d בעברית'%(hits,size) if hits else 'אין עדיין מידע על עברית'
        yield '    ·    '.join(p for p in [span,mins,label] if p)
