// Paper tracking: logs the day's picks (with their setup levels) and the stocks marked "לא",
// then records each following trading day's closing price, so the portal can show what happened.
// Runs after every scan; the last scan of the day leaves the closing values.
// A scan whose newest prices are not from that same day (before the open, or while a data site is down) is not recorded,
// so an outage can never save yesterday's prices as today's. "asof" says when the saved prices were taken.
// Usage: node scanner/track.js [repoDir] [YYYY-MM-DD cut for history, backfill only]
const {chromium}=require('playwright');
const http=require('http'),fs=require('fs'),path=require('path');
const ROOT=path.resolve(process.argv[2]||'.'),CUT=process.argv[3]||'';
const TYPES={'.html':'text/html','.json':'application/json','.js':'text/javascript','.png':'image/png'};
// the last trading day inside the price history this run downloaded (most common date), or '' when there is none
const histDay=()=>{const d=path.join(ROOT,'hist/h');if(!fs.existsSync(d))return'';const n={};
  for(const f of fs.readdirSync(d)){const m=/"t":\s*"(\d{4}-\d\d-\d\d)"/.exec(fs.readFileSync(path.join(d,f),'utf8').slice(0,60));if(m)n[m[1]]=(n[m[1]]||0)+1}
  return Object.keys(n).sort((a,b)=>n[b]-n[a])[0]||''};
const srv=http.createServer((q,r)=>{const f=path.join(ROOT,decodeURIComponent(q.url.split('?')[0]));
  if(!f.startsWith(ROOT)||!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.writeHead(404);return r.end()}
  r.writeHead(200,{'content-type':TYPES[path.extname(f)]||'application/octet-stream'});fs.createReadStream(f).pipe(r)});
(async()=>{
  await new Promise(ok=>srv.listen(0,ok));const U=`http://127.0.0.1:${srv.address().port}/index.html`;
  const b=await chromium.launch();const p=await b.newPage();
  await p.route(/tradingview|googleapis|gstatic/,r=>r.abort());
  if(fs.existsSync(path.join(ROOT,'hist/h')))await p.route(/raw\.githubusercontent\.com\/.*\/hist\/h\//,r=>{const f=path.join(ROOT,'hist/h',decodeURIComponent(r.request().url().split('/').pop()));fs.existsSync(f)?r.fulfill({path:f,contentType:'application/json'}):r.fulfill({status:404})});
  await p.addInitScript(()=>{try{localStorage.clear()}catch(e){}});
  await p.goto(U+'#top');
  await p.waitForFunction(()=>document.querySelector('#top5 [data-go]')||document.querySelector('#top5 .note'),null,{timeout:90000});
  const day=await p.evaluate(async cut=>{
    const {SCAN,ALL}=trackState();const ny=d=>new Date(d).toLocaleDateString('en-CA',{timeZone:'America/New_York'});
    const D=ny(SCAN.updated),spy=(SCAN.market||[]).find(x=>x.s==='SPY');
    const row=s=>{const r=ALL.d[s];if(!r)return null;const o={};ALL.cols.forEach((c,i)=>o[c]=r[i]);return o};
    const trim=(h,cut)=>{if(!h||!h.c)return null;if(!cut||h.t<=cut)return h.c;let d=new Date(h.t+'T12:00:00Z'),n=0;const e=new Date(cut+'T12:00:00Z');
      while(d>e){d=new Date(d-864e5);const w=d.getUTCDay();if(w&&w<6)n++}return h.c.slice(0,h.c.length-n)};
    const picks=[];
    for(const el of document.querySelectorAll('#top5 [data-go]')){const s=el.dataset.go,o=row(s);if(!o)continue;
      const S=setupOf(o,trim(await trackHist(s),cut));picks.push({s,p:o.p,e:S.e,st:S.st,t:S.t,src:S.src,rr:Math.round(S.rr*100)/100})}
    // "short" paper test: the mirror of a "כן" — large, liquid companies under all four averages, in a falling trend; the 20 weakest
    const no=Object.keys(ALL.d).map(row).map((o,i)=>o&&Object.assign(o,{s:Object.keys(ALL.d)[i]}))
      .filter(o=>o&&o.sector&&o.mcapB>=2&&o.p>=10&&o.mom<=-1&&o.risk<3&&['ma50','ma100','ma150','ma200'].every(k=>o[k]&&o.p<o[k]))
      .sort((a,b)=>a.rs-b.rs).slice(0,20).map(o=>({s:o.s,p:o.p}));
    // timing test (21/12): large, liquid companies split by the stock-page timing answer; up to 30 per group, the biggest first
    const tm={g:[],y:[],r:[]};
    if(typeof timingOf==='function')for(const s of Object.keys(ALL.d).sort((a,b)=>(row(b).mcapB||0)-(row(a).mcapB||0))){const o=row(s);
      if(!o||!o.sector||!(o.mcapB>=2)||!(o.p>=10)||o.risk>=3||o.ma10==null)continue;const T=timingOf(o,null);if(T&&tm[T.k].length<30)tm[T.k].push({s,p:o.p})}
    const px={};for(const s of Object.keys(ALL.d))px[s]=row(s).p;
    return{D,asof:SCAN.updated,spy:spy&&spy.p,picks,no,tm,px};
  },CUT);
  await b.close();srv.close();
  const F=path.join(ROOT,'data/track.json');
  const T=fs.existsSync(F)?JSON.parse(fs.readFileSync(F,'utf8')):{days:{},px:{}};
  if(!CUT){const h=histDay(),prev=Object.keys(T.days).filter(d=>d<day.D).sort().pop();
    const why=h!==day.D?`newest prices are from ${h||'an unknown day'}`:prev&&day.spy!=null&&T.days[prev].spy===day.spy?`S&P 500 is identical to ${prev}`:'';
    if(why){console.log(`track ${day.D}: skipped, ${why}`);return}}
  // closing prices for every stock still inside a tracking window (picks 5 days, "לא" 20 days)
  const dates=Object.keys(T.days).filter(d=>d<day.D).sort();
  const need=new Set();
  for(const d of dates){const later=Object.keys(T.px).filter(x=>x>d&&x<day.D).length;const r=T.days[d];
    if(later<5)r.picks.forEach(x=>need.add(x.s));if(later<20){r.no.forEach(x=>need.add(x.s));if(r.tm)['g','y','r'].forEach(k=>r.tm[k].forEach(x=>need.add(x.s)))}}
  if(need.size){const c={};for(const s of need)if(day.px[s]!=null)c[s]=day.px[s];T.px[day.D]={spy:day.spy,asof:day.asof,c}}
  T.days[day.D]={spy:day.spy,asof:day.asof,picks:day.picks,no:day.no,tm:day.tm};
  T.updated=new Date().toISOString();
  fs.writeFileSync(F,JSON.stringify(T));
  console.log(`track ${day.D}: ${day.picks.length} picks, ${day.no.length} "לא", timing ${day.tm.g.length}/${day.tm.y.length}/${day.tm.r.length}, prices for ${need.size}`);
})().catch(e=>{console.error('track failed',e);process.exit(1)});
