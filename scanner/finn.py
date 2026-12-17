"""Finnhub (free tier) enrichment: analyst trend, insider transactions, company news.
Runs only when FINNHUB_API_KEY is set. Key stays in GitHub Actions secrets, never in the site.
Free tier allows 60 calls/min: we space calls ~1.1s apart and cap the tickers per run."""
import json, os, sys, time, datetime as dt
import requests
sys.path.insert(0, os.path.dirname(__file__))
from fund import he

KEY = os.environ.get("FINNHUB_API_KEY", "").strip()
DIR = "data/f"
EXTRA = int(os.environ.get("FINN_EXTRA", "60"))
B = "https://finnhub.io/api/v1"

def get(path, **params):
    params["token"] = KEY
    for _ in range(3):
        r = requests.get(B + path, params=params, timeout=20)
        time.sleep(1.1)
        if r.status_code == 429:
            time.sleep(30); continue
        if r.ok:
            return r.json()
        return None
    return None

def main():
    if not KEY:
        print("finnhub: no key, skipping", file=sys.stderr); return
    scan = json.load(open("data/scan.json"))
    picks = list(dict.fromkeys(x["s"] for b in scan["buckets"] for x in b["items"]))
    idx = json.load(open("data/fund_index.json")).get("d", {}) if os.path.exists("data/fund_index.json") else {}
    # rotate through the rest by oldest Finnhub refresh
    def fdate(s):
        try: return json.load(open(f"{DIR}/{s}.json")).get("fh_asof", "")
        except Exception: return ""
    rest = sorted((s for s in idx if s not in picks), key=fdate)[:EXTRA]
    today = dt.date.today()
    os.makedirs(DIR, exist_ok=True)
    for s in picks + rest:
        fp = f"{DIR}/{s}.json"
        try: rec = json.load(open(fp))
        except Exception: rec = {"asof": today.isoformat()}
        old_news = {n["url"]: n.get("he") for n in rec.get("news", []) if n.get("url")}
        tr = get("/stock/recommendation", symbol=s) or []
        rec["rec"] = [{"m": t.get("period", "")[:7], "sb": t.get("strongBuy", 0), "b": t.get("buy", 0), "h": t.get("hold", 0),
                       "s": t.get("sell", 0), "ss": t.get("strongSell", 0)} for t in tr[:4]]
        ins = (get("/stock/insider-transactions", symbol=s, **{"from": (today - dt.timedelta(days=180)).isoformat()}) or {}).get("data") or []
        buys = [t for t in ins if t.get("transactionCode") == "P"]
        sells = [t for t in ins if t.get("transactionCode") == "S"]
        rec["ins"] = {"buyN": len(buys), "sellN": len(sells),
                      "buyUsd": round(sum((t.get("change") or 0) * (t.get("transactionPrice") or 0) for t in buys)),
                      "sellUsd": round(-sum((t.get("change") or 0) * (t.get("transactionPrice") or 0) for t in sells)),
                      "top": [{"n": t.get("name", "")[:40], "d": t.get("transactionDate"), "q": t.get("change"),
                               "p": t.get("transactionPrice")} for t in sorted(buys, key=lambda t: t.get("transactionDate", ""), reverse=True)[:30]],
                      "sells": [{"n": t.get("name", "")[:40], "d": t.get("transactionDate"), "q": t.get("change"),
                                 "p": t.get("transactionPrice")} for t in sorted(sells, key=lambda t: t.get("transactionDate", ""), reverse=True)[:30]]}
        news = get("/company-news", symbol=s, **{"from": (today - dt.timedelta(days=10)).isoformat(), "to": today.isoformat()}) or []
        items = []
        for n in sorted(news, key=lambda n: n.get("datetime", 0), reverse=True)[:5]:
            url = n.get("url", "")
            items.append({"t": n.get("headline", "")[:200], "he": old_news.get(url) or he(n.get("headline", "")),
                          "src": n.get("source", ""), "url": url, "ts": n.get("datetime")})
        rec["news"] = items
        rec["fh_asof"] = today.isoformat()
        json.dump(rec, open(fp, "w"), ensure_ascii=False, separators=(",", ":"))
    print("finnhub done", len(picks) + len(rest), file=sys.stderr)

if __name__ == "__main__":
    main()
