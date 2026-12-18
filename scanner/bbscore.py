"""Outcome judge for the daily bull vs bear analyses.
Keeps debate/log.json (every verdict with its price) and writes debate/score.json:
after 5 trading days the short-term winner is checked, after 20 the long-term winner.
Right = the price moved toward the side that won the debate (more than 50%).
Prices: the scanner's price history (branch "hist") or, for tickers outside the scanner, debate/px.json.
Usage: python3 scanner/bbscore.py [SYM=close@YYYY-MM-DD ...]   (adds closes to px.json first)"""
import json, glob, os, subprocess, sys
import numpy as np
HOL = ["2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
       "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"]
bd = lambda a, b: int(np.busday_count(a, b, holidays=HOL))
def nth(d, n): return str(np.busday_offset(d, n, roll="forward", holidays=HOL))
def dmy(d): return f"{d[8:10]}/{d[5:7]}/{d[0:4]}"
def load(p, dflt):
    try: return json.load(open(p))
    except Exception: return dflt
px = load("debate/px.json", {})
for a in sys.argv[1:]:
    s, v = a.split("="); p, d = v.split("@"); px.setdefault(s, {})[d] = float(p)
json.dump(px, open("debate/px.json", "w"), separators=(",", ":"), sort_keys=True)
log = load("debate/log.json", [])
have = {(r["s"], r["d"]) for r in log}
for f in glob.glob("debate/*.json"):
    if os.path.basename(f) in ("log.json", "score.json", "px.json"): continue
    j = json.load(open(f))
    if (j["s"], j["d"]) not in have:
        log.append({"s": j["s"], "d": j["d"], "p0": j["p"], "short": j["short"], "long": j["long"]})
log.sort(key=lambda r: (r["d"], r["s"]))
json.dump(log, open("debate/log.json", "w"), ensure_ascii=False, separators=(",", ":"))
hist = {}
def series(s):
    if s not in hist:
        try: hist[s] = json.loads(subprocess.run(["git", "show", f"origin/hist:h/{s}.json"], capture_output=True, text=True, check=True).stdout)
        except Exception: hist[s] = None
    return hist[s]
def price_on(s, d):
    """Close of sym on trading day d, or None if not known yet."""
    if s in px and d in px[s]: return px[s][d]
    h = series(s)
    if not h or d > h["t"]: return None
    i = len(h["c"]) - 1 - bd(d, h["t"])
    return h["c"][i] if 0 <= i < len(h["c"]) else None
side = lambda v: "bull" if v > 50 else "bear" if v < 50 else ""
rows, n5 = {}, [0, 0, 0, 0]
for r in log:
    o = {"d": r["d"], "p0": r["p0"], "s5": side(r["short"]), "s20": side(r["long"])}
    for n, k in ((5, "5"), (20, "20")):
        p = price_on(r["s"], nth(r["d"], n - 1 if np.is_busday(r["d"], holidays=HOL) else n))
        if p is not None:
            o["p" + k] = p
            if o["s" + k]:
                ok = p > r["p0"] if o["s" + k] == "bull" else p < r["p0"]
                o["ok" + k] = ok
                j = 0 if k == "5" else 2
                n5[j] += 1; n5[j + 1] += ok
    rows.setdefault(r["s"], []).append(o)
first = min(r["d"] for r in log)
out = {"n5": n5[0], "h5": n5[1], "n20": n5[2], "h20": n5[3], "first5": dmy(nth(first, 4)), "first20": dmy(nth(first, 19)), "rows": rows}
json.dump(out, open("debate/score.json", "w"), ensure_ascii=False, separators=(",", ":"))
print("checked 5d:", n5[0], "right:", n5[1], "| 20d:", n5[2], "right:", n5[3], "| verdicts:", len(log))
