"""The nearest high of the last two years above each bullish pattern, and stocks that are being bought or merged -> added to data/patterns.json.
Runs after patterns.py (live.sh). One Yahoo download, only for the stocks in the pattern list (daily highs and lows, not adjusted for dividends).
Per pattern: hi = [price, date] of the nearest such high, 0 = none, missing = Yahoo did not answer (the page then says nothing).
Per pattern and hot stock: deal = {k: buy/merge, h, url, src}, from data/deals.json (checked by hand, first) or from a news headline.
Usage: python scanner/highs.py"""
import datetime as dt, json, re, sys

DAYS, FALL, SIDE = 40, .05, 10          # a high: the top of the 10 days on each side, and the price then fell 5% within 40 days
KEEP = 150                              # a deal found in a headline stays marked this many days
GENERIC = {"general", "united", "first", "american", "national", "international", "global", "the", "new", "applied", "advanced", "universal", "western", "southern", "northern"}

def load(p, d=None):
    try:
        return json.load(open(p))
    except Exception:
        return d

def highs(H, L, D):
    """All the real highs, as (price, date). One from the last 10 days counts as it is."""
    n, out = len(H), []
    for i in range(n):
        if H[i] < max(H[max(0, i - SIDE):i + SIDE + 1]):
            continue
        if i >= n - SIDE or min(L[i + 1:i + DAYS + 1]) <= H[i] * (1 - FALL):
            out.append((H[i], D[i]))
    return out

def nearest(peaks, x):
    entry = x["p"] if x.get("br") is not None else max(x["p"], x["lv"])
    up = [z for z in peaks if z[0] > entry * 1.005 and z[0] > x["lv"] * 1.01]     # closer than that is the breakout line itself
    return [round(min(up)[0], 2), min(up)[1]] if up else 0

def headline_deal(title, name):
    """True only when the headline says that this company is the one being bought or merged."""
    w = re.findall(r"[\w&'-]+", name or "")
    if not w:
        return None
    key = " ".join(w[:2]) if w[0].lower() in GENERIC else w[0]
    if len(key) < 4 or re.search(r"\b(talks?|rumou?rs?|report(ed|s)?|explor\w+|consider\w*|den(y|ies|ied)|stake|terminat\w+)\b", title, re.I):
        return None
    k = re.escape(key) + r"\b(?!['’]s|\s+(stock|shares|unit|business|assets))"
    if re.search(r"\b(acquires?|to acquire|acquisition of|takeover of|buyout of)\s+(the\s+)?" + k, title, re.I) or \
       re.search(k + r".{0,40}\b(to be acquired|be taken private|to go private|agrees to be bought)\b", title, re.I):
        return "buy"
    if re.search(r"\b(merger|merge|combine|merger of equals) with\s+" + k, title, re.I):
        return "merge"
    return None

def deals(rows, today):
    hand, auto = (load("data/deals.json", {}) or {}).get("d", {}), load("data/deals_auto.json", {}) or {}
    for s in {x["s"] for x in rows}:
        f = load(f"data/f/{s}.json", {}) or {}
        name = f.get("longName") or next(x["n"] for x in rows if x["s"] == s)
        for n in f.get("news") or []:
            k = headline_deal(n.get("t") or "", name)
            if k:
                auto[s] = {"k": k, "h": n.get("he") or n["t"], "src": n.get("src") or "", "url": n.get("url") or "", "seen": today}
                break
    old = (dt.date.fromisoformat(today) - dt.timedelta(days=KEEP)).isoformat()
    auto = {s: v for s, v in sorted(auto.items()) if v["seen"] >= old}
    json.dump(auto, open("data/deals_auto.json", "w"), ensure_ascii=False, indent=1)
    good = {s: v for s, v in hand.items() if v["until"] >= today}
    return {**{s: v for s, v in auto.items() if s not in hand}, **good}      # a hand entry past its date also silences the headline

def main():
    P, today = load("data/patterns.json"), dt.datetime.now(dt.timezone.utc).date().isoformat()
    rows = P["pats"] + P["hot"]
    G = deals(rows, today)
    for x in rows:
        x.pop("deal", None)
        if x["s"] in G:
            x["deal"] = {k: G[x["s"]][k] for k in ("k", "h", "url", "src")}
    B, ok = [x for x in P["pats"] if x["k"] not in ("hs", "dt")], 0
    try:
        import yfinance as yf
        start = (dt.date.today() - dt.timedelta(days=730)).isoformat()
        df = yf.download([x["s"].replace(".", "-") for x in B], start=start, auto_adjust=False, group_by="ticker", threads=True, progress=False)
        for x in B:
            x.pop("hi", None)
            try:
                q = df[x["s"].replace(".", "-")].dropna(subset=["High", "Low"])
                if len(q) < 60:
                    continue
                x["hi"] = nearest(highs([float(v) for v in q["High"]], [float(v) for v in q["Low"]], [d.date().isoformat() for d in q.index]), x)
                ok += 1
            except Exception as e:
                print("highs", x["s"], type(e).__name__, file=sys.stderr)
    except Exception as e:
        print("highs download", e, file=sys.stderr)
    json.dump(P, open("data/patterns.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("highs", ok, "of", len(B), "deals", sorted(s for s in G), file=sys.stderr)

if __name__ == "__main__":
    main()
