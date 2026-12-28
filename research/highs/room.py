import json
P=json.load(open('/home/claude/market-portal/data/patterns.json'));H=json.load(open('/home/claude/market-portal/research/highs/daily.json'));assert H['updated']==P['updated'];H=H['d']
B=[x for x in P['pats'] if x['k'] not in('hs','dt') and not x.get('sm')];R=[]
def highs(q,W,fall):
    h,l,d=q['h'],q['l'],q['d'];n=len(h);out=[]
    for i in range(n):
        if d[i]<'2024-12-28' :continue
        a,b=max(0,i-W),min(n,i+W+1)
        if h[i]<max(h[a:b]):continue
        if i>=n-W:                       # still fresh: counts as it is
            out.append([d[i],h[i],'new']);continue
        if min(l[i+1:min(n,i+41)])/h[i]-1<=-fall:out.append([d[i],h[i],'']) 
    return out
for x in B:
    q=H[x['s']];br=x.get('br') is not None;e=x['p'] if br else max(x['p'],x['lv']);dn=e-x['st']
    f=lambda W,fall:sorted((z for z in highs(q,W,fall) if z[1]>e*1.005 and z[1]>x['lv']*1.01),key=lambda z:z[1])
    a,b=f(10,.05),f(20,.08);old=sorted((z for z in q['m'] if z[1]>max(e*1.005,x['lv']*1.01)),key=lambda z:z[0])
    omin=min((z for z in q['m'][-96:] if z[1]>e*1.005),key=lambda z:z[1],default=None); last=old[-1] if old else None
    rr=(x['t']-e)/dn
    R.append(dict(s=x['s'],n=x['n'],k=x['k'],br=x.get('br'),p=x['p'],lv=x['lv'],e=e,st=x['st'],t=x['t'],i=x['i'],nk=x['nk'],box=x.get('box'),rr=round(rr,2),stp=round(dn/e*100,1),tp=round((x['t']/e-1)*100,1),first=a[0] if a else None,room=round((a[0][1]-e)/dn,2) if a else None,first2=b[0] if b else None,room2=round((b[0][1]-e)/dn,2) if b else None,lastold=last,ath=q['ath'],frm=q['from'],earn=q.get('earn'),ind=x['ind'],cap=x['cap'],r63=x['r63'],r21=x['r21'],tr=x['tr'],c=x['c'],q=x['q'],y=(x.get('y') or {}).get('he')))
json.dump(R,open('/tmp/R2.json','w'))
if __name__=='__main__':
    ok=[r for r in R if r['room'] is None or r['room']>=2]
    print(P['updated'],len(B),'high above',sum(r['room'] is not None for r in R),'none',sum(r['room'] is None for r in R),'pass',len(ok),'target>=2',sum(r['rr']>=1.95 for r in ok),'short history',[(r['s'],r['frm']) for r in R if r['frm']>'2021-12-28'])
    for r in sorted(ok,key=lambda r:(r['br'] is None,-r['rr'])):
        print(r['s'],r['k'],'br',r['br'],'p',r['p'],'lv',r['lv'],'st',r['st'],f"-{r['stp']}%",'t',r['t'],f"+{r['tp']}%",'rr',r['rr'],'|1st',r['first'],r['room'],'|2nd',r['first2'] and r['first2'][:2],'|old',r['lastold'],'ath',r['ath'],r['earn'],r['ind'],r['cap'],'|',r['y'])
    for s in('WMG','VRSK','NOK','AXTA'):print([ (r['s'],r['e'],r['st'],r['t'],r['rr'],r['first'],r['room'],r['lastold']) for r in R if r['s']==s])
