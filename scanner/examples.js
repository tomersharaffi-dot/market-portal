// Real examples for the glossary: finds each chart pattern on real large companies in the price history,
// measures what happened next, and writes data/examples.json. Numbers only from our own data files.
// Usage: node scanner/examples.js <histDir> [repoDir]
const fs=require('fs'),path=require('path');
const HD=process.argv[2]||'hist/h',ROOT=process.argv[3]||'.';
const src=fs.readFileSync(path.join(ROOT,'index.html'),'utf8');
eval(src.slice(src.indexOf('function detectPattern('),src.indexOf('const PATN=')));
const ALL=JSON.parse(fs.readFileSync(path.join(ROOT,'data/all.json'),'utf8'));
const row=s=>{const r=ALL.d[s];if(!r)return null;const o={s};ALL.cols.forEach((c,i)=>o[c]=r[i]);return o};
const HOL=new Set(['2025-01-01','2025-01-09','2025-01-20','2025-02-17','2025-04-18','2025-05-26','2025-06-19','2025-07-04','2025-09-01','2025-11-27','2025-12-25','2026-01-01','2026-01-19','2026-02-16','2026-04-03','2026-05-25','2026-06-19','2026-07-03','2026-09-07','2026-11-26','2026-12-25']);
function dates(f,n){const D=[];let d=new Date(f+'T12:00:00Z');while(D.length<n){const k=d.toISOString().slice(0,10),w=d.getUTCDay();if(w&&w<6&&!HOL.has(k))D.push(k);d=new Date(d.getTime()+864e5)}return D}
const R2=v=>Math.round(v*100)/100,pc=(a,b)=>R2((b/a-1)*100);
// recognisable large companies only
const BIG=Object.keys(ALL.d).map(row).filter(o=>o&&o.mcapB>=30&&o.sector&&fs.existsSync(path.join(HD,o.s+'.json'))).sort((a,b)=>b.mcapB-a.mcapB);
const H={};for(const o of BIG){const h=JSON.parse(fs.readFileSync(path.join(HD,o.s+'.json'),'utf8'));if(h.c.length>=300)H[o.s]={c:h.c,D:dates(h.f,h.c.length),o}}
const SY=Object.keys(H);
console.error('big stocks',SY.length);
const maArr=(c,n)=>c.map((_,i)=>i>=n-1?R2(c.slice(i-n+1,i+1).reduce((a,b)=>a+b,0)/n):null);
const rsi=(c,i,n=14)=>{let g=0,l=0;for(let k=i-n+1;k<=i;k++){const d=c[k]-c[k-1];if(d>0)g+=d;else l-=d}return l===0?100:100-100/(1+g/l)};
function win(s,a,b){const h=H[s];a=Math.max(0,a);b=Math.min(h.c.length-1,b);return{s,name:h.o.name,a,b,c:h.c.slice(a,b+1),d0:h.D[a],d1:h.D[b],D:h.D.slice(a,b+1)}}
const EX={},STAT={};
/* 1. patterns from the portal's own detector, found day by day in the past */
const PK=['breakout','cup-handle','flag','double-bottom','pullback','double-top'];
const occ={};PK.forEach(k=>occ[k]=[]);
for(const s of SY){const c=H[s].c,last={};
  for(let k=200;k<=c.length-31;k+=2){const r=detectPattern(c.slice(0,k+1),H[s].o);
    for(const m of [r.main,r.warn].filter(Boolean)){const near=m.k==='cup-handle'||m.k==='pullback';if(m.state!=='done'&&!near)continue;if(last[m.k]&&k-last[m.k]<40)continue;
      let k0=k;if(m.k==='cup-handle'){k0=-1;for(let j=k+1;j<Math.min(k+21,c.length-31);j++)if(c[j]>=m.entry){k0=j;break}if(k0<0)continue}
      last[m.k]=k;const nx=c.slice(k0+1,k0+31);let res='none',at=null;const kk=k0;
      if(m.k==='double-top'){const lo=Math.min(...nx);res=lo<=c[k]*0.95?'fell':'held';at=nx.indexOf(lo)+k+1}
      else for(let j=0;j<nx.length;j++){if(nx[j]<=m.stop){res='stop';at=kk+1+j;break}if(nx[j]>=m.target){res='target';at=kk+1+j;break}}
      occ[m.k].push({s,k:kk,m,res,at,mc:H[s].o.mcapB})}}}
for(const k of PK){const L=occ[k];const good=k==='double-top'?L.filter(x=>x.res==='fell'):L.filter(x=>x.res==='target');const bad=k==='double-top'?L.filter(x=>x.res==='held'):L.filter(x=>x.res==='stop');
  STAT[k]={n:L.length,good:good.length,bad:bad.length,open:L.length-good.length-bad.length};
  const pick=good.sort((a,b)=>b.mc-a.mc)[0];if(!pick)continue;
  const w=win(pick.s,Math.max(pick.m.from,pick.k-90),Math.min(pick.at+10,pick.k+40)),off=w.a,m=pick.m;
  const lines=k==='double-top'?[{y:R2(m.neck),l:'קו אזהרה',t:'r'},{y:R2(m.top),l:'הפסגות',t:'n'}]:[{y:R2(m.entry),l:'כניסה',t:'b'},{y:R2(m.stop),l:'סטופ',t:'r'},{y:R2(m.target),l:'יעד',t:'g'}];
  EX[k]={...w,lines,pts:[{i:pick.k-off,l:k==='double-top'?'שבירה':'אישור'},{i:pick.at-off,l:k==='double-top'?'הנמוך':'יעד'}],
    meta:{k:pick.k,at:pick.at,day:H[pick.s].D[pick.k],atday:H[pick.s].D[pick.at],p:H[pick.s].c[pick.k],pat:H[pick.s].c[pick.at],entry:R2(m.entry||0),stop:R2(m.stop||0),target:R2(m.target||0),neck:R2(m.neck||0),days:pick.at-pick.k}}}
/* 2. head and shoulders (and inverse), triangle, fibonacci: simple detectors, same honesty: count all, show one */
const ext=(c,a,b,cmp,W=5)=>{const L=[];for(let i=a+W;i<b-W;i++){let ok=true;for(let j=i-W;j<=i+W;j++)if(j!==i&&!cmp(c[i],c[j])){ok=false;break}if(ok)L.push(i)}return L};
function hs(inv){const L=[];for(const s of SY){const c0=H[s].c,c=inv?c0.map(v=>1/v):c0;let lastK=-99;
  const P=ext(c,0,c.length-31,(a,b)=>a>=b);
  for(let q=0;q+2<P.length;q++){const [a,b,d]=[P[q],P[q+1],P[q+2]];if(b-a<10||d-b<10||b-a>60||d-b>60)continue;
    if(!(c[b]>c[a]*1.04&&c[b]>c[d]*1.04&&Math.abs(c[a]/c[d]-1)<.05))continue;
    const n1=Math.min(...c.slice(a,b)),n2=Math.min(...c.slice(b,d)),neck=Math.min(n1,n2);let k=-1;for(let j=d;j<Math.min(d+15,c.length-31);j++)if(c[j]<neck){k=j;break}
    if(k<0||k-lastK<40)continue;lastK=k;const goal=neck-(c[b]-neck);const nx=c.slice(k+1,k+31);let res='none',at=null;
    for(let j=0;j<nx.length;j++){if(nx[j]<=goal){res='good';at=k+1+j;break}if(nx[j]>=c[d]){res='bad';at=k+1+j;break}}
    L.push({s,a,b,d,k,neck,goal,res,at,mc:H[s].o.mcapB})}}return L}
for(const [key,inv] of [['head-shoulders',false],['inverse-head-shoulders',true]]){const L=hs(inv),g=L.filter(x=>x.res==='good');
  STAT[key]={n:L.length,good:g.length,bad:L.filter(x=>x.res==='bad').length,open:L.filter(x=>x.res==='none').length};
  const x=g.sort((a,b)=>b.mc-a.mc)[0];if(!x)continue;const c=H[x.s].c,iv=v=>inv?R2(1/v):R2(v);
  const w=win(x.s,x.a-15,x.at+8),o=w.a;
  EX[key]={...w,lines:[{y:iv(x.neck),l:'קו צוואר',t:'r'}],pts:[{i:x.a-o,l:'כתף'},{i:x.b-o,l:'ראש'},{i:x.d-o,l:'כתף'},{i:x.k-o,l:'שבירה'}],
    meta:{day:H[x.s].D[x.k],atday:H[x.s].D[x.at],p:c[x.k],pat:c[x.at],neck:iv(x.neck),goal:iv(x.goal),head:c[x.b],days:x.at-x.k}}}
{const L=[];for(const s of SY){const c=H[s].c;let lastK=-99;
  for(let k=60;k<c.length-31;k++){const A=c.slice(k-40,k-20),B=c.slice(k-20,k);const ha=Math.max(...A),hb=Math.max(...B),la=Math.min(...A),lb=Math.min(...B);
    if(!(hb<ha&&lb>la&&(hb-lb)<(ha-la)*.6&&c[k]>hb&&c[k-1]<=hb))continue;if(k-lastK<40)continue;lastK=k;
    const goal=c[k]+(ha-la);const nx=c.slice(k+1,k+31);let res='none',at=null;for(let j=0;j<nx.length;j++){if(nx[j]>=goal){res='good';at=k+1+j;break}if(nx[j]<=lb){res='bad';at=k+1+j;break}}
    L.push({s,k,ha,la,hb,lb,goal,res,at,mc:H[s].o.mcapB})}}
  const g=L.filter(x=>x.res==='good');STAT.triangle={n:L.length,good:g.length,bad:L.filter(x=>x.res==='bad').length,open:L.filter(x=>x.res==='none').length};
  const x=g.sort((a,b)=>b.mc-a.mc)[0];if(x){const w=win(x.s,x.k-50,x.at+8),o=w.a;
    EX.triangle={...w,lines:[{y:R2(x.hb),l:'תקרה',t:'r'},{y:R2(x.lb),l:'רצפה',t:'g'}],pts:[{i:x.k-o,l:'פריצה'},{i:x.at-o,l:'יעד'}],meta:{day:H[x.s].D[x.k],atday:H[x.s].D[x.at],p:H[x.s].c[x.k],pat:H[x.s].c[x.at],top:R2(x.hb),bot:R2(x.lb),goal:R2(x.goal),days:x.at-x.k}}}}
{const L=[];for(const s of SY){const c=H[s].c;let lastJ=-99;
  for(let j=80;j<c.length-41;j++){const back=c.slice(j-60,j),lo=Math.min(...back),i=j-60+back.indexOf(lo);if(!(c[j]>=Math.max(...c.slice(j-60,j+11))&&c[j]/lo>=1.3))continue;if(j-lastJ<60)continue;
    const nx=c.slice(j+1,j+41),m=Math.min(...nx),mi=j+1+nx.indexOf(m),r=(c[j]-m)/(c[j]-lo);if(r<.3||r>.7)continue;lastJ=j;
    const after=c.slice(mi+1,mi+31),hi2=Math.max(...after);const res=hi2>c[j]?'good':m<lo+(c[j]-lo)*.214?'bad':'none';
    L.push({s,i,j,mi,lo,hi:c[j],m,r,res,at:mi+1+after.indexOf(hi2),mc:H[s].o.mcapB})}}
  const g=L.filter(x=>x.res==='good');STAT.fibonacci={n:L.length,good:g.length,bad:L.filter(x=>x.res==='bad').length,open:L.filter(x=>x.res==='none').length};
  const x=g.sort((a,b)=>b.mc-a.mc)[0];if(x){const w=win(x.s,x.i-10,Math.min(x.at+5,H[x.s].c.length-1)),o=w.a,lv=f=>R2(x.hi-(x.hi-x.lo)*f);
    EX.fibonacci={...w,lines:[{y:lv(.382),l:'38.2%',t:'n'},{y:lv(.5),l:'50%',t:'n'},{y:lv(.618),l:'61.8%',t:'n'}],pts:[{i:x.i-o,l:'נמוך'},{i:x.j-o,l:'שיא'},{i:x.mi-o,l:'תיקון'}],
      meta:{lo:x.lo,hi:x.hi,m:x.m,r:R2(x.r*100),day:H[x.s].D[x.j],mday:H[x.s].D[x.mi],atday:H[x.s].D[x.at],pat:H[x.s].c[x.at]}}}}
/* 3. averages, momentum, RSI on real charts */
{const s=SY.find(s=>H[s].o.mom===2&&H[s].o.rs>=80)||SY[0],h=H[s],w=win(s,h.c.length-160,h.c.length-1),o=h.o;
  const M={};for(const n of [50,100,150,200])M[n]=maArr(h.c,n).slice(w.a);
  EX.ma={...w,mas:{50:M[50],200:M[200]},meta:{p:o.p,ma50:o.ma50,ma200:o.ma200}};
  EX.ma4={...w,mas:M,meta:{p:o.p,ma50:o.ma50,ma100:o.ma100,ma150:o.ma150,ma200:o.ma200}};
  EX.mom={...w,mas:{50:M[50]},meta:{p:o.p,c0:w.c[0],ch:pc(w.c[0],o.p),mom:o.mom}}}
{let best=null;for(const s of SY){const c=H[s].c;for(let k=40;k<c.length-11;k++){const r=rsi(c,k);if(r>=80&&(!best||H[s].o.mcapB>best.mc)){const nx=c.slice(k+1,k+11),m=Math.min(...nx);best={s,k,r,m,mi:k+1+nx.indexOf(m),mc:H[s].o.mcapB};break}}}
  if(best){const w=win(best.s,best.k-40,best.k+15),o=w.a;EX.rsi={...w,pts:[{i:best.k-o,l:'RSI '+Math.round(best.r)},{i:best.mi-o,l:'הנמוך'}],meta:{day:H[best.s].D[best.k],r:R2(best.r),p:H[best.s].c[best.k],m:best.m,mday:H[best.s].D[best.mi],ch:pc(H[best.s].c[best.k],best.m)}}}}
/* 4. today's numbers from the scan (volume has no history in our files, so these are snapshots) */
const big=Object.keys(ALL.d).map(row).filter(o=>o&&o.mcapB>=30);
const top=(f,k)=>big.filter(f).sort((a,b)=>b[k]-a[k])[0];
// Volume counts are only whole after the close (or before the open): mid-session they are a fraction of the day.
const hm=+ALL.updated.slice(11,13)*60+ +ALL.updated.slice(14,16),whole=hm>=21*60||hm<13*60+30;
const plain=o=>!/Depositary|Preferred|Warrant|Notes|Units/i.test(o.name||'');
const vrX=whole&&top(o=>o.vr!=null&&plain(o)&&Math.abs(o.chg||0)>=3,'vr'),udX=whole&&top(o=>plain(o)&&o.ud!=null&&o.vr>=0.8,'ud'),rsX=top(o=>o.rs!=null,'rs'),rsLo=big.filter(o=>o.rs!=null).sort((a,b)=>a.rs-b.rs)[0];
const snap={asof:ALL.updated,vr:vrX&&{s:vrX.s,name:vrX.name,v:vrX.vr,p:vrX.p,chg:vrX.chg},ud:udX&&{s:udX.s,name:udX.name,v:udX.ud,p:udX.p},rs:rsX&&{s:rsX.s,name:rsX.name,v:rsX.rs,p:rsX.p},rsLo:rsLo&&{s:rsLo.s,name:rsLo.name,v:rsLo.rs,p:rsLo.p}};
const F=s=>{try{return JSON.parse(fs.readFileSync(path.join(ROOT,'data/f',s+'.json'),'utf8'))}catch(e){return null}};
for(const s of ['NVDA','AAPL','MSFT']){const f=F(s),o=row(s);if(f&&o&&f.trailingPE&&f.trailingEps){snap.pe={s,name:o.name,p:o.p,pe:R2(f.trailingPE),eps:R2(f.trailingEps),mcapB:o.mcapB,shares:f.sharesOutstanding,asof:f.asof};break}}
{const small=Object.keys(ALL.d).map(row).filter(o=>o&&o.mcapB<0.3&&o.mcapB>=0.1&&o.p>=1).sort((a,b)=>a.mcapB-b.mcapB)[0];const f=small&&F(small.s);snap.small=small&&{s:small.s,name:small.name,mcapB:small.mcapB,p:small.p,shares:f&&f.sharesOutstanding}}
// a real insider purchase from Finnhub data in our files, the largest by value among big companies
{let b=null;for(const o of big){const f=F(o.s);const L=(f&&f.ins&&f.ins.top)||[];for(const t of L){const v=Math.abs((t.ch||t.change||0)*(t.p||t.price||0));if(v>0&&(!b||v>b.v))b={s:o.s,name:o.name,t,v}}}snap.ins=b}
// sector examples: the biggest scanned company in each sector
snap.sect={};for(const o of big.sort((a,b)=>b.mcapB-a.mcapB))if(!snap.sect[o.sector])snap.sect[o.sector]={s:o.s,name:o.name,p:o.p,mcapB:o.mcapB};
// industries for the sector terms: biggest company in each, from the fundamentals cache
{const want={biotech:/^Biotechnology$/,fintech:/^Credit Services$/,semis:/^Semiconductors$/,saas:/^Software - Application$/,reit:/^REIT/,staples:/^__S:Consumer Defensive$/,cyc:/^__S:Consumer Cyclical$/,util:/^__S:Utilities$/};
  snap.ind={};for(const o of big.sort((a,b)=>b.mcapB-a.mcapB)){const f=F(o.s);if(!f)continue;for(const [k,re] of Object.entries(want)){if(snap.ind[k])continue;const v=String(re.source).startsWith('^__S:')?'__S:'+(f.sector||''):(f.industry||'');if(re.test(v))snap.ind[k]={s:o.s,name:o.name,p:o.p,mcapB:o.mcapB,ind:f.industry,rg:f.revenueGrowth,dy:f.dividendYield,pm:f.profitMargins}}}}
// a company that loses money and burns cash: negative free cash flow larger than half its cash
{let b=null;for(const o of Object.keys(ALL.d).map(row).filter(o=>o&&o.mcapB>=0.3)){const f=F(o.s);if(!f||!(f.freeCashflow<0)||!(f.totalCash>0)||!(f.netIncomeToCommon<0))continue;const m=f.totalCash/(-f.freeCashflow)*12;if(m<12&&(!b||o.mcapB>b.mcapB))b={s:o.s,name:o.name,p:o.p,mcapB:o.mcapB,cash:f.totalCash,fcf:f.freeCashflow,ni:f.netIncomeToCommon,months:R2(m)}}snap.burn=b}
// growing revenue: the big company with the highest revenue growth
{let b=null;for(const o of big){const f=F(o.s);if(f&&f.revenueGrowth!=null&&f.netIncomeToCommon>0&&(!b||f.revenueGrowth>b.rg))b={s:o.s,name:o.name,p:o.p,rg:f.revenueGrowth,rev:f.totalRevenue}}snap.grow=b}
// penny and small: the cheapest liquid stock under $5 with the widest swing over 3 months, and a small company
function swing(s){let h;try{h=JSON.parse(fs.readFileSync(path.join(HD,s+'.json'),'utf8'))}catch(e){return null}const c=h.c.slice(-63);if(c.length<40)return null;const D=dates(h.f,h.c.length).slice(-63);const hi=Math.max(...c),lo=Math.min(...c);return{c:c.map(R2),d0:D[0],d1:D.at(-1),hi,lo,hiD:D[c.indexOf(hi)],loD:D[c.indexOf(lo)],r:hi/lo}}
{let b=null;for(const o of Object.keys(ALL.d).map(row).filter(o=>o&&o.p<5&&o.p>=1&&o.mcapB>=0.1)){const w=swing(o.s);if(w&&(!b||w.r>b.w.r))b={o,w}}if(b)snap.penny={s:b.o.s,name:b.o.name,p:b.o.p,mcapB:b.o.mcapB,...b.w}}
{let b=null;for(const o of Object.keys(ALL.d).map(row).filter(o=>o&&o.mcapB<0.3&&o.mcapB>=0.1&&o.p>=5)){const w=swing(o.s);if(w&&(!b||w.r>b.w.r))b={o,w}}if(b)snap.smallc={s:b.o.s,name:b.o.name,p:b.o.p,mcapB:b.o.mcapB,...b.w}}
for(const k in EX){delete EX[k].D;EX[k].c=EX[k].c.map(R2)}
fs.writeFileSync(path.join(ROOT,'data/examples.json'),JSON.stringify({built:new Date().toISOString(),histTo:H[SY[0]].D.at(-1),big:SY.length,stat:STAT,ex:EX,snap}));
console.error('examples',Object.keys(EX).join(','),JSON.stringify(STAT));
