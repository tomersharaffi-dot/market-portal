"""One-off research (28/12/2026): older price highs above the bullish patterns. Not part of the live portal.
Full daily history from Yahoo, split-adjusted but not dividend-adjusted (the prices people actually saw).
A swing high = the highest intraday price within 20 trading days on each side, followed by a fall of 8% or more within 60 days."""
import json, sys, time
import numpy as np, pandas as pd, yfinance as yf

P = json.load(open("data/patterns.json")); A = json.load(open("data/all.json")); C = A["cols"]
bull = [x["s"] for x in P["pats"] if x["k"] not in ("hs", "dt")]
rows = {s: dict(zip(C, r)) for s, r in A["d"].items()}
big = [s for s, o in rows.items() if (o["p"] or 0) >= 5 and (o["mcapB"] or 0) >= 1]
syms = list(dict.fromkeys(bull + big)); out = {}

def one(d):
    d = d.dropna(subset=["Close"]); h, l, c = (d[k].to_numpy(float) for k in ("High", "Low", "Close"))
    dt = [x.date().isoformat() for x in d.index]; n = len(h); W = 20; sw = []
    for i in range(1, n):
        a, b = max(0, i - W), min(n, i + W + 1)
        if i + W >= n or h[i] < h[a:b].max(): continue
        f = l[i + 1:min(n, i + 61)].min() / h[i] - 1
        if f <= -.08 and (not sw or sw[-1][1] != round(h[i], 2)):
            sw.append([dt[i], round(h[i], 2), round(f * 100, 1), round(c[i], 2)])
    j = int(h.argmax())
    keep = [x for x in sw if x[1] > c[-1] * .97]
    return {"from": dt[0], "to": dt[-1], "c": round(c[-1], 2), "ath": [dt[j], round(h[j], 2)], "hi": keep,
            "w": [[k.date().isoformat(), round(v, 2)] for k, v in d["Close"].resample("W").last().dropna().items()][-560:]}

for i in range(0, len(syms), 60):
    ch = syms[i:i + 60]; k = [s.replace(".", "-") for s in ch]
    for t in range(3):
        try:
            df = yf.download(k, period="max", auto_adjust=False, group_by="ticker", threads=True, progress=False); break
        except Exception as e:
            print(e); time.sleep(20)
    for s, y in zip(ch, k):
        try: out[s] = one(df[y])
        except Exception as e: print("miss", s, type(e).__name__)
    print(i + len(ch), len(out), flush=True); time.sleep(1)
for s in bull:
    if s in out:
        try:
            q = yf.Ticker(s.replace(".", "-")).calendar or {}
            out[s]["earn"] = [str(x) for x in q.get("Earnings Date") or []]
        except Exception as e: print("earn", s, type(e).__name__)
for s in out:
    if s not in bull: out[s].pop("w")
json.dump(out, open("research/highs/highs.json", "w"), separators=(",", ":"))
print("done", len(out), "bull", len(bull))
