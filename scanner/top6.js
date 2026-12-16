// Prints today's 6 home-page picks exactly as the portal shows them (default price range "all").
// Usage: serve the repo root on a local port, then: node scanner/top6.js http://localhost:8765/
const {chromium}=require('playwright');
(async()=>{const u=process.argv[2]||'http://localhost:8765/';const b=await chromium.launch();const p=await b.newPage();
await p.route(/tradingview|googleapis|gstatic/,r=>r.abort());
await p.addInitScript(()=>{try{for(const k of Object.keys(localStorage))if(/pr$/.test(k))localStorage.removeItem(k)}catch(e){}});
await p.goto(u+'#home');await p.waitForFunction(()=>document.querySelectorAll('#top5 [data-go]').length>0,null,{timeout:60000}).catch(()=>{});
console.log((await p.$$eval('#top5 [data-go]',a=>a.map(x=>x.dataset.go))).join(' '));await b.close()})();
