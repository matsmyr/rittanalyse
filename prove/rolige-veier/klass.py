import json,re,collections
from pyproj import Transformer
T=Transformer.from_crs(25833,4326,always_xy=True)
D='/root/segdata/rolig/'
def idx(fil,felt):
    ix=collections.defaultdict(list)
    for l in open(D+fil):
        o=json.loads(l);v={e['navn']:e.get('verdi') for e in o['egenskaper']}
        val=tuple(v.get(f) for f in felt)
        if val[0] is None: continue
        for s in o['lokasjon'].get('stedfestinger',[]):
            if s.get('type')=='Linje':ix[s['veglenkesekvensid']].append((s['startposisjon'],s['sluttposisjon'],val))
    return ix
ADT=idx('adt.jsonl',['ÅDT, total','ÅDT, andel lange kjøretøy','År, gjelder for'])
FART=idx('fart.jsonl',['Fartsgrense'])
def finn(ix,sid,a,b):
    m=(a+b)/2;best=None
    for s,e,v in ix.get(sid,[]):
        if s<=m<=e:return v
        ov=min(b,e)-max(a,s)
        if ov>0 and (best is None or ov>best[0]):best=(ov,v)
    return best[1] if best else None
def pts(w):
    return [tuple(map(float,p.split()[:2])) for p in w[w.index('(')+1:w.rindex(')')].replace('(','').replace(')','').split(',')]
def forenkle(p,tol=8):
    if len(p)<3:return p
    out=[p[0]]
    for q in p[1:-1]:
        if (q[0]-out[-1][0])**2+(q[1]-out[-1][1])**2>tol*tol:out.append(q)
    out.append(p[-1]);return out
ut=[];km=collections.Counter();kilde=collections.Counter()
for l in open(D+'veglenker.jsonl'):
    o=json.loads(l)
    if o.get('detaljnivå')=='Kjørebane' : pass
    sid=o['veglenkesekvensid'];a,b=o['startposisjon'],o['sluttposisjon']
    kat=o.get('vegsystemreferanse',{}).get('vegsystem',{}).get('vegkategori','?')
    adt=finn(ADT,sid,a,b);f=finn(FART,sid,a,b);fart=f[0] if f else None
    L=o.get('lengde',0)/1000
    if kat in('P','S'):c,k='r','veitype'
    elif adt:
        n,lange=adt[0],adt[1] or 0
        c='r' if n<500 else 'm' if n<=2000 else 't'
        if lange>=25:c={'r':'m','m':'t'}.get(c,c)
        k='ÅDT'
    elif kat=='K':c='r' if (fart or 50)<=60 else 'm';k='kommunal uten ÅDT'
    else:c='t';k='riks/fylke uten ÅDT'
    km[c]+=L;kilde[k]+=L
    g=[(round(la,5),round(lo,5)) for lo,la in (T.transform(x,y) for x,y in forenkle(pts(o['geometri']['wkt'])))]
    ut.append({'c':c,'a':adt[0] if adt else None,'f':fart,'k':kat,'g':g})
gs=[]
for l in open(D+'gs.jsonl'):
    o=json.loads(l);gs.append([(round(la,5),round(lo,5)) for lo,la in (T.transform(x,y) for x,y in forenkle(pts(o['geometri']['wkt'])))])
json.dump({'veier':ut,'gs':gs},open('/tmp/run/rolig/rolig.json','w'),separators=(',',':'))
tot=sum(km.values());print('km',{k:f'{v:.0f} km ({v/tot*100:.0f} %)' for k,v in km.items()})
print('grunnlag',{k:f'{v:.0f} km' for k,v in kilde.items()})
