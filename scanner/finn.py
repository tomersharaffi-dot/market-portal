"""Finnhub (free tier) enrichment: analyst trend, insider transactions, company news.
Runs only when FINNHUB_API_KEY is set. Key stays in GitHub Actions secrets, never in the site.
Free tier allows 60 calls/min: we space calls ~1.1s apart and cap the tickers per run."""
import json, os, re, sys, time, datetime as dt
import requests
sys.path.insert(0, os.path.dirname(__file__))
from fund import he

KEY = os.environ.get("FINNHUB_API_KEY", "").strip()
DIR = "data/f"
EXTRA = int(os.environ.get("FINN_EXTRA", "60"))
B = "https://finnhub.io/api/v1"

def get(path, **params):
    params["token"] = KEY
    err = None
    for _ in range(3):
        try:
            r = requests.get(B + path, params=params, timeout=20)
        except requests.RequestException as e:
            err = e; time.sleep(5); continue
        time.sleep(1.1)
        if r.status_code == 429:
            time.sleep(30); continue
        if r.ok:
            return r.json()
        return None
    if err: raise err  # no answer at all: keep what the stock already has
    return None

MOVE = re.compile(r"\b(why|jump|surge|soar|rall|climb|gain|rise|rose|pop|spike|drop|fall|fell|sink|slide|tumble|plunge|upgrade|downgrade|beat|raises? (guidance|outlook|forecast)|buyout|acquir|takeover|approv|trial)\w*", re.I)
SKIP = re.compile(r"\b(vs\.?|versus|top \d+|\d+ (best|stocks?|top)|stocks to|should you|is it too late|here's what|how much|etf)\b", re.I)

def reason(news, sym, name):
    """The headline that best explains the move: names this company, has a movement word, is not a list. None if there is no such headline."""
    first = re.sub(r"[^A-Za-z0-9&-].*", "", name or "") if name else ""
    best, bs = None, 0
    for n in news:
        t = n.get("headline") or ""
        if not (re.search(rf"\b{re.escape(sym)}\b", t) if len(sym) > 2 else False) and not (len(first) > 3 and re.search(rf"\b{re.escape(first)}\b", t, re.I)):
            continue
        m = MOVE.search(t)
        if not m or SKIP.search(t):
            continue
        sc = 2 + (len(first) > 3 and t.lower().startswith(first.lower())) + bool(re.search(r"\b(after|on|as|following)\b", t[m.end():], re.I))
        if sc > bs or (sc == bs and (n.get("datetime") or 0) > (best.get("datetime") or 0)):
            best, bs = n, sc
    return best

def enrich(s, today):
    fp = f"{DIR}/{s}.json"
    try: rec = json.load(open(fp))
    except Exception: rec = {"asof": today.isoformat()}
    old_news = {n["url"]: n.get("he") for n in rec.get("news", []) if n.get("url")}
    tr = get("/stock/recommendation", symbol=s) or []
    rec["rec"] = [{"m": (t.get("period") or "")[:7], "sb": t.get("strongBuy", 0), "b": t.get("buy", 0), "h": t.get("hold", 0),
                   "s": t.get("sell", 0), "ss": t.get("strongSell", 0)} for t in tr[:4]]
    ins = (get("/stock/insider-transactions", symbol=s, **{"from": (today - dt.timedelta(days=180)).isoformat()}) or {}).get("data") or []
    buys = [t for t in ins if t.get("transactionCode") == "P"]
    sells = [t for t in ins if t.get("transactionCode") == "S"]
    rec["ins"] = {"buyN": len(buys), "sellN": len(sells),
                  "buyUsd": round(sum((t.get("change") or 0) * (t.get("transactionPrice") or 0) for t in buys)),
                  "sellUsd": round(-sum((t.get("change") or 0) * (t.get("transactionPrice") or 0) for t in sells)),
                  "top": [{"n": (t.get("name") or "")[:40], "d": t.get("transactionDate"), "q": t.get("change"),
                           "p": t.get("transactionPrice")} for t in sorted(buys, key=lambda t: (t.get("transactionDate") or ""), reverse=True)[:30]],
                  "sells": [{"n": (t.get("name") or "")[:40], "d": t.get("transactionDate"), "q": t.get("change"),
                             "p": t.get("transactionPrice")} for t in sorted(sells, key=lambda t: (t.get("transactionDate") or ""), reverse=True)[:30]]}
    news = get("/company-news", symbol=s, **{"from": (today - dt.timedelta(days=10)).isoformat(), "to": today.isoformat()}) or []
    items = []
    for n in sorted(news, key=lambda n: (n.get("datetime") or 0), reverse=True)[:5]:
        url = n.get("url", "")
        items.append({"t": (n.get("headline") or "")[:200], "he": old_news.get(url) or he((n.get("headline") or "")),
                      "src": n.get("source", ""), "url": url, "ts": n.get("datetime")})
    rec["news"] = items
    w = reason(news, s, rec.get("longName"))
    old = rec.get("why") or {}
    rec["why"] = {"t": w["headline"][:200], "he": old.get("he") if old.get("url") == w.get("url") else he(w["headline"]),
                  "src": w.get("source", ""), "url": w.get("url", ""), "ts": w.get("datetime")} if w else None
    rec["fh_asof"] = today.isoformat()
    json.dump(rec, open(fp, "w"), ensure_ascii=False, separators=(",", ":"))

def main():
    if not KEY:
        print("finnhub: no key, skipping", file=sys.stderr); return
    scan = json.load(open("data/scan.json"))
    picks = list(dict.fromkeys(x["s"] for b in scan["buckets"] for x in b["items"]))
    try:  # the hot stocks and the chart patterns need their news too
        P = json.load(open("data/patterns.json"))
        picks = list(dict.fromkeys([x["s"] for x in P["hot"] + P["pats"]] + picks))
    except Exception:
        pass
    idx = json.load(open("data/fund_index.json")).get("d", {}) if os.path.exists("data/fund_index.json") else {}
    # rotate through the rest by oldest Finnhub refresh
    def fdate(s):
        try: return json.load(open(f"{DIR}/{s}.json")).get("fh_asof", "")
        except Exception: return ""
    rest = sorted((s for s in idx if s not in picks), key=fdate)[:EXTRA]
    today = dt.date.today()
    if "hot" in sys.argv[1:]:  # after every scan: only hot stocks that had no news round today, so a new name gets its reason right away
        try: hot = [x["s"] for x in json.load(open("data/patterns.json"))["hot"]]
        except Exception: hot = []
        picks, rest = [s for s in hot if fdate(s) != today.isoformat()], []
    os.makedirs(DIR, exist_ok=True)
    bad = 0
    for s in picks + rest:
        try:
            enrich(s, today)
        except Exception as e:  # one bad answer must not stop the stocks after it
            bad += 1; print("finnhub", s, type(e).__name__, str(e).replace(KEY, "***"), file=sys.stderr)
    print("finnhub done", len(picks) + len(rest) - bad, "failed", bad, file=sys.stderr)

if __name__ == "__main__":
    main()
