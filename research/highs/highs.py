"""One-off research (28/12/2026): older price highs above the bullish patterns. Not part of the live portal.
Full daily history from Yahoo, split-adjusted but not dividend-adjusted (the prices people actually saw).
A swing high = the highest intraday price within 20 trading days on each side, followed by a fall of 8% or more within 60 days."""
import json, sys, time
import numpy as np, pandas as pd, yfinance as yf

P = json.load(open("data/patterns.json")); A = json.load(open("data/all.json")); C = A["cols"]
bull = [x["s"] for x in P["pats"] if x["k"] not in ("hs", "dt")]
rows = {s: dict(zip(C, r)) for s, r in A["d"].items()}
syms = [x["s"] for x in P["pats"] if x["k"] not in ("hs", "dt") and not x.get("sm")]; out = {}
for i in range(0, len(syms), 40):
    ch = syms[i:i + 40]; k = [s.replace(".", "-") for s in ch]
    df = yf.download(k, period="max", auto_adjust=False, group_by="ticker", threads=True, progress=False)
    for s, y in zip(ch, k):
        try:
            d = df[y].dropna(subset=["Close"]); q = d.iloc[-540:]
            j = d["High"].idxmax(); old = d[d.index < pd.Timestamp("2024-12-28")]
            w = old["High"].resample("ME").max().dropna()
            out[s] = {"from": str(d.index[0].date()), "ath": [str(j.date()), round(float(d["High"].max()), 2)],
                      "d": [str(x.date()) for x in q.index], "h": [round(float(v), 2) for v in q["High"]], "l": [round(float(v), 2) for v in q["Low"]], "c": [round(float(v), 2) for v in q["Close"]],
                      "m": [[str(a.date())[:7], round(float(v), 2)] for a, v in w.items()]}
        except Exception as e: print("miss", s, type(e).__name__, e)
for s in out:
    try: out[s]["earn"] = [str(x) for x in (yf.Ticker(s.replace(".", "-")).calendar or {}).get("Earnings Date") or []]
    except Exception as e: print("earn", s, type(e).__name__)
json.dump({"updated": P["updated"], "d": out}, open("research/highs/daily.json", "w"), separators=(",", ":"))
print("done", len(out), "of", len(syms))
