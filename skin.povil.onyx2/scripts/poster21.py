"""Bounded colour reading of Kodi's own baseline JPEG thumbnails. Never opens a URL."""
import colorsys,os,time
from pathlib import Path
from studio_core21 import rows
def blocks(data,deadline):
 # Read only the first few MCU rows. DC terms give mean chroma, no pixel buffer.
 if data[:2]!=b'\xff\xd8':return
 p=2;tables={};components={};quant={};layout=[]
 while p+4<len(data):
  if data[p]!=255:return
  mark=data[p+1];n=int.from_bytes(data[p+2:p+4],'big')
  if n<2:return
  chunk=data[p+4:p+2+n];p+=n+2
  if mark==0xdb:
   j=0
   while j<len(chunk):
    if chunk[j]>3:return
    quant[chunk[j]]=chunk[j+1];j+=65
  if mark==0xc0:
   if chunk[0]!=8 or chunk[5]!=3:return
   for j in (6,9,12):
    components[chunk[j]]=((chunk[j+1]>>4)*(chunk[j+1]&15),chunk[j+2])
  if mark==0xc4:
   j=0
   while j<len(chunk):
    key=chunk[j];counts=chunk[j+1:j+17];j+=17
    lookup={};code=0
    for bits,num in enumerate(counts,1):
     for _ in range(num):
      lookup[(1<<bits)+code]=chunk[j];j+=1;code+=1
     code*=2
    tables[key]=lookup
  if mark==0xda:
   if chunk[0]!=3 or not components:return
   for j in [1,3,5]:
    count,q=components[chunk[j]];v=chunk[j+1]
    if not 1<=count<=4:return
    layout.append((count,tables[v>>4],tables[16+(v&15)],quant[q]))
   break
 if len(layout)!=3:return
 payload=data[p:].replace(b'\xff\x00',b'\xff')
 bit=0
 def read(n):
  nonlocal bit
  pos=bit>>3;shift=bit%8;bit+=n
  if n>15 or pos+3>=len(payload):raise ValueError()
  return (int.from_bytes(payload[pos:pos+3],'big')>>(24-shift-n))&((1<<n)-1)
 def code(t):
  nonlocal bit
  value=1
  for i in range(16):
   value=value*2+((payload[bit>>3]>>(7-bit%8))&1);bit+=1
   if value in t:return t[value]
  raise ValueError()
 dc=[0,0,0]
 for m in range(168):
  if m%4==0 and time.monotonic()>deadline:return
  means=[]
  for k,(number,a,b,q) in enumerate(layout):
   tot=0
   for _ in range(number):
    n=code(a)
    if n:
     delta=read(n)
     dc[k]+=delta if delta>=1<<(n-1)else delta-(1<<n)+1
    tot+=dc[k]
    j=1
    while j<64:
     symbol=code(b)
     if not symbol:break
     j+=1+(symbol>>4);bit+=symbol&15
   means.append(tot*q/(8*number))
  yield means
def accent(file,ms=11):
 try:
  with open(file,'rb')as stream:payload=stream.read(32768)
  bins={}
  for y,u,v in blocks(payload,time.monotonic()+ms/1000):
   rgb=[min(1,max(0,(y+128+c)/255)) for c in (1.402*v,-.344*u-.714*v,1.772*u)]
   h,s,b=colorsys.rgb_to_hsv(*rgb)
   if b<.10 or s<.11:continue
   k=round(h*24)%24;bins[k]=bins.get(k,0)+s*(.2+b)
  if not bins:return ''
  h=max(bins,key=bins.get)/24
  return 'FF'+''.join('%02X'%round(c*255)for c in colorsys.hsv_to_rgb(h,.48,1))
 except (OSError,IndexError,KeyError,ValueError,OverflowError):return ''
def cached(profile,url):
 if not url.startswith('https://image.tmdb.org/t/p/') or '?'in url or len(url)>256:return ''
 p=Path(profile)
 db=next((p/'Database').glob('Textures*.db'),None)
 if not db:return ''
 data=rows(db,'SELECT cachedurl FROM texture WHERE url=? LIMIT 1',(url,))
 if not data:return ''
 root=(p/'Thumbnails').resolve()
 file=(root/data[0][0]).resolve()
 if file.suffix.lower()!='.jpg' or file.parent.parent!=root:return ''
 return accent(file)

