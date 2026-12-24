"""Chart patterns, hot stocks and industry trends for the whole market -> data/patterns.json.
Runs after every scan (live.sh) on what scan.py just wrote: data/all.json + hist/h/<SYM>.json (daily closes).
Free, no network. The pattern rules are strict, but every stock that meets them is listed: nothing is cut off or hidden.
Small, cheap or thinly traded companies are listed last and marked (sm), and are left out of the hot list and the trends.
Usage: python scanner/patterns.py [hist/h dir]"""
import datetime as dt, json, math, os, re, statistics as st, sys

H = sys.argv[1] if len(sys.argv) > 1 else "hist/h"
HOT_N = 12
NOT_STOCK = re.compile(r"preferred|depositary shares?,? (each )?represent|notes? due|debenture|warrant|\bunits?\b|\brights?\b|\d%|acquisition corp", re.I)
BEAR = {"hs", "dt"}

def load(p):
    try:
        return json.load(open(p))
    except Exception:
        return None

def universe():
    A = load("data/all.json")
    out, last = {}, ""
    for s, r in A["d"].items():
        o = dict(zip(A["cols"], r))
        if not o["p"] or NOT_STOCK.search(o["name"] or ""):
            continue
        f, h = load(f"data/f/{s}.json") or {}, load(f"{H}/{s}.json")
        if not h or len(h["c"]) < 64:
            continue
        adv = (f.get("averageVolume") or 0) * o["p"]
        ok = o["p"] >= 5 and (o["mcapB"] or 0) >= 1 and adv >= 30e6      # at least $30M traded on an average day
        o.update(s=s, adv=adv, ok=ok, ind=f.get("industry") or "", c=h["c"], t=h["t"], why=f.get("why"))
        last = max(last, h["t"])
        out[s] = o
    # two share classes of one company (GOOG/GOOGL): keep the more traded one
    by = {}
    for s, o in out.items():
        if o["t"] == last:
            k = o["name"].split(" Class ")[0].split(" Capital Stock")[0].strip().lower()
            if k not in by or by[k]["adv"] < o["adv"]:
                by[k] = o
    return {o["s"]: o for o in by.values()}, last

def pivots(c, th):
    """Zigzag: alternating highs (+1) and lows (-1), each at least th away from the one before."""
    P, d, hi, lo = [], 0, 0, 0
    for i in range(1, len(c)):
        if d >= 0:
            if c[i] > c[hi]:
                hi = i
            elif c[i] < c[hi] * (1 - th):
                P.append((hi, 1)); d, lo = -1, i
                continue
        if d <= 0:
            if c[i] < c[lo]:
                lo = i
            elif c[i] > c[lo] * (1 + th):
                P.append((lo, -1)); d, hi = 1, i
    P.append((hi, 1) if d >= 0 else (lo, -1))
    Q = []
    for p in P:
        if Q and Q[-1][1] == p[1]:
            if (c[p[0]] - c[Q[-1][0]]) * p[1] > 0:
                Q[-1] = p
        else:
            Q.append(p)
    return Q

def first_cross(c, line, sgn, start):
    for k in range(start + 1, len(c)):
        if (c[k] - line(k)) * sgn > 0:
            return k
    return None

def is_extreme(c, i, sgn, back):
    """c[i] is the highest (sgn 1) / lowest (sgn -1) close of the `back` days before it."""
    w = c[max(0, i - back):i]
    return len(w) >= 40 and all((c[i] - x) * sgn >= 0 for x in w)

def setup(kind, level, stop, height, p, broken):
    """Levels in dollars. Bullish: entry / stop loss / target. Bearish: break level / cancelled above / fall target."""
    sgn = -1 if kind in BEAR else 1
    entry = p if broken else level
    target = level + sgn * height
    risk, gain = (entry - stop) * sgn, (target - entry) * sgn
    if risk <= 0 or gain <= 0 or target <= 0:
        return None
    return {"e": round(entry, 2), "st": round(stop, 2), "t": round(target, 2), "rr": round(gain / risk, 2)}

def second_head(side, head, ht, sgn):
    """Walking away from the head: did the price fall well below it and then climb back almost to its height?"""
    away = False
    for x in side:
        d = (head - x) * sgn / ht
        if d > .4:
            away = True
        elif away and d < .22:
            return True
    return False

def head_shoulders(c, Q, sgn):
    n, p, best = len(c), c[-1], None
    for a in range(len(Q) - 4):
        q = Q[a:a + 5]
        i = [x[0] for x in q]
        if q[0][1] != sgn or i[0] < n - 170 or not 2 <= n - 1 - i[4] <= 30 or i[4] - i[0] < 25:
            continue
        v = [c[j] for j in i]
        mid = (v[1] + v[3]) / 2
        ht = (v[2] - mid) * sgn
        if ht / v[2] < .1:
            continue
        L, R = (v[2] - v[0]) * sgn / ht, (v[2] - v[4]) * sgn / ht       # how far each shoulder is from the head
        if not (.25 <= L <= .75 and .25 <= R <= .75) or abs(L - R) > .3 or abs(v[1] - v[3]) > .22 * ht:
            continue
        if second_head(c[i[2]:i[3] + 1], v[2], ht, sgn) or second_head(c[i[1]:i[2] + 1][::-1], v[2], ht, sgn):
            continue
        r = (i[4] - i[2]) / (i[2] - i[0])
        if not .4 < r < 2.5 or not is_extreme(c, i[2], sgn, 100):
            continue
        prior = c[max(0, i[0] - 80):i[0]]
        run = (v[0] - (min(prior) if sgn > 0 else max(prior))) * sgn / v[0] if len(prior) >= 20 else 0
        if run < .12:                                                    # there must be a trend to reverse
            continue
        if any((x - v[4]) * sgn > 0 for x in c[i[4] + 1:]):
            continue
        sl = (v[3] - v[1]) / (i[3] - i[1])
        line = lambda k: v[3] + sl * (k - i[3])
        now, k = line(n - 1), first_cross(c, line, -sgn, i[4])
        d = (p / now - 1) * -sgn * 100                                   # + = already through the neckline
        if k and (n - 1 - k > 10 or d < -.5) or not -4 <= d <= 5:
            continue
        S = setup("hs" if sgn > 0 else "ihs", now, v[4] * (1 + sgn * .01), abs(ht), p, bool(k))
        if not S or S["rr"] < 1:
            continue
        q_ = 1 - abs(L - R) - abs(v[1] - v[3]) / ht - .3 * abs(math.log(r)) + (.15 if k else 0)
        cand = {"q": q_, "i": i, "nk": [[i[1], line(i[1])], [n - 1, now]], "lv": round(now, 2), "br": n - 1 - k if k else None, "d": d, **S}
        if not best or q_ > best["q"]:
            best = cand
    return best

def double(c, Q, sgn):
    n, p, best = len(c), c[-1], None
    for a in range(len(Q) - 2):
        q = Q[a:a + 3]
        i = [x[0] for x in q]
        if q[0][1] != sgn or not 15 <= i[2] - i[0] <= 90 or not 2 <= n - 1 - i[2] <= 30:
            continue
        v = [c[j] for j in i]
        ht = (v[0] - v[1]) * sgn
        if ht / v[0] < .1 or abs(v[0] - v[2]) > .12 * ht or not is_extreme(c, i[0], sgn, 100):
            continue
        prior = c[max(0, i[0] - 80):i[0]]
        if (v[0] - (min(prior) if sgn > 0 else max(prior))) * sgn / v[0] < .15:
            continue
        edge = max(v[0], v[2]) if sgn > 0 else min(v[0], v[2])
        if any((x - edge) * sgn > 0 for x in c[i[2] + 1:]):
            continue
        k = first_cross(c, lambda _: v[1], -sgn, i[2])
        d = (p / v[1] - 1) * -sgn * 100
        if k and (n - 1 - k > 10 or d < -.5) or not -4 <= d <= 5:
            continue
        S = setup("dt" if sgn > 0 else "db", v[1], v[1] + sgn * ht / 2, ht, p, bool(k))
        if not S or S["rr"] < 1:
            continue
        q_ = 1 - 4 * abs(v[0] - v[2]) / ht + (.15 if k else 0)
        cand = {"q": q_, "i": i, "nk": [[i[1], v[1]], [n - 1, v[1]]], "lv": round(v[1], 2), "br": n - 1 - k if k else None, "d": d, **S}
        if not best or q_ > best["q"]:
            best = cand
    return best

def cup(c):
    n, p, best = len(c), c[-1], None
    for r in range(n - 26, n - 5):
        if c[r] != max(c[r - 8:min(n, r + 6)]):
            continue
        a = max(3, r - 150)
        if r - 35 <= a:
            continue
        l = max(range(a, r - 35), key=lambda x: c[x])
        lo = min(range(l, r), key=lambda x: c[x])
        dep = 1 - c[lo] / c[l]
        if l < a + 3 or not .12 <= dep <= .4 or abs(c[r] / c[l] - 1) > .05 or not .3 < (lo - l) / (r - l) < .7:
            continue
        if max(c[l + 1:r]) > c[l] * 1.02 or min(c[max(0, l - 90):l]) > c[l] * .8:
            continue
        if max(abs(c[j] - c[j - 1]) for j in range(l + 1, r + 1)) > .45 * (c[l] - c[lo]):          # one jump did most of the way: news, not a cup
            continue
        dwell = sum(x < c[lo] + .4 * (c[l] - c[lo]) for x in c[l:r]) / (r - l)   # a round bottom, not a V
        hl = min(c[r:])
        hd = 1 - hl / c[r]
        if dwell < .35 or not .025 < hd < .45 * dep:
            continue
        piv = max(c[l], c[r])
        k = first_cross(c, lambda _: piv, 1, r)
        d = (p / piv - 1) * 100
        if k and d < -.5 or not -4 <= d <= 5:
            continue
        S = setup("cup", piv, hl * .99, piv - c[lo], p, bool(k))
        if not S or S["rr"] < 1:
            continue
        cand = {"q": dwell + (.1 if k else 0), "i": [l, lo, r], "nk": [[l, piv], [n - 1, piv]], "lv": round(piv, 2), "br": n - 1 - k if k else None, "d": d, **S}
        if not best or cand["q"] > best["q"]:
            best = cand
    return best

def flag(c, o):
    n, p, best = len(c), c[-1], None
    if n < 80 or (o["mom"] or 0) < 1:
        return None
    for L in (10, 15, 20, 25):
        x, pole = c[-L - 1:-1], c[-L - 41:-L - 1]
        hi, lo = max(x), min(x)
        w, base = hi / lo - 1, min(pole)
        rise = max(x[0], pole[-1]) / base - 1
        if not .03 <= w <= .12 or rise < .25 or w > rise * .4 or x.index(hi) > L * .6 and p <= hi:   # under 3% wide = usually a takeover price
            continue
        b0 = n - L - 41 + pole.index(base)
        d = (p / hi - 1) * 100
        if not -3 <= d <= 4:
            continue
        broken = p > hi
        S = setup("flag", hi, lo * .99, max(2 * (hi - lo * .99), hi * .08), p, broken)
        if not S or S["rr"] < 1:
            continue
        i0 = n - 1 - L
        cand = {"q": rise - 2 * w + (.1 if broken else 0), "i": [b0, i0], "box": [i0, n - 1, round(lo, 2), round(hi, 2)], "nk": [[i0, hi], [n - 1, hi]],
                "lv": round(hi, 2), "br": 0 if broken else None, "d": d, **S}
        if not best or cand["q"] > best["q"]:
            best = cand
    return best

def ceiling(c):
    """A ceiling that stopped the price at least 3 separate times in 4-9 months, broken in the last 5 days."""
    n, p = len(c), c[-1]
    for L in (180, 130, 85):
        if n < L + 6:
            continue
        x = c[-L - 5:-5]
        hi, lo = max(x), min(x)
        if hi / lo - 1 > .4 or not hi * 1.003 < p < hi * 1.05:
            continue
        T, away = [], True                                              # a touch counts only after a real step back
        for j, y in enumerate(x):
            if y >= hi * .975 and away:
                T.append(j); away = False
            elif y < hi * .93:
                away = True
        if len(T) < 3 or T[-1] - T[0] < L * .4:
            continue
        off = n - L - 5
        T = [off + max(range(j, min(L, j + 8)), key=lambda z: x[z]) for j in T]
        k = next(j for j in range(n - 5, n) if c[j] > hi)
        S = setup("base", hi, hi * .96, min(hi - lo, hi * .2), p, True)
        if S and S["rr"] >= 1:
            return {"q": len(T) - (p / hi - 1) * 10, "i": T[-5:], "nk": [[T[0], hi], [n - 1, hi]], "lv": round(hi, 2), "br": n - 1 - k, "d": (p / hi - 1) * 100, "tn": len(T), **S}
    return None

def pinned(c):
    """A takeover: one big jump, and since then the price hardly moves (it sits on the offer). Its chart is not a pattern."""
    r = [b / a - 1 for a, b in zip(c, c[1:])][-90:]
    j = max(range(len(r) - 8), key=lambda x: r[x])
    after, before = [abs(x) for x in r[j + 1:]], [abs(x) for x in r[:j]]
    return r[j] >= .12 and len(before) > 10 and st.median(after) < min(.007, .5 * st.median(before))

def ret(c, k):
    return round((c[-1] / c[-1 - k] - 1) * 100, 1)

def trend(o):
    """1 up / -1 down / 0 none, by the 50 and 200 day averages."""
    if o["ma200"] is None or o["ma50"] is None:
        return None
    return 1 if o["p"] > o["ma50"] > o["ma200"] else -1 if o["p"] < o["ma50"] < o["ma200"] else 0

def fresh(w):
    """The news reason found by finn.py is shown for 10 days."""
    return bool(w and w.get("ts") and dt.datetime.now().timestamp() - w["ts"] < 10 * 86400)

def main():
    U, last = universe()
    found = {}
    for s, o in U.items():
        c = o["c"]
        if len(c) < 130 or pinned(c):
            continue
        sd = st.pstdev([math.log(b / a) for a, b in zip(c[-121:], c[-120:])])
        def add(k, r):
            if r and (k not in found.setdefault(s, {}) or r["q"] > found[s][k]["q"]):
                found[s][k] = r
        for m in (1.8, 2.4, 3.2):
            Q = pivots(c, max(.03, sd * m))
            add("hs", head_shoulders(c, Q, 1)); add("ihs", head_shoulders(c, Q, -1))
            add("dt", double(c, Q, 1)); add("db", double(c, Q, -1))
        add("cup", cup(c)); add("flag", flag(c, o)); add("base", ceiling(c))
    rank = ["hs", "ihs", "cup", "dt", "db", "base", "flag"]             # one pattern per stock: the more specific one wins
    by = {k: [] for k in rank}
    for s, d in found.items():
        k = next((k for k in rank if k in d), None)
        if k:
            by[k].append((s, d[k]))
    def row(o):
        c = o["c"]
        return {"s": o["s"], "n": o["name"], "ind": o["ind"], "p": o["p"], "chg": o["chg"], "r5": ret(c, 5), "r21": ret(c, 21), "r63": ret(c, 63) if len(c) > 63 else None,
                "tr": trend(o), "ma50": o["ma50"], "ma200": o["ma200"], "earn": o["earn"], "adv": round(o["adv"] / 1e6) or None, "sm": 0 if o["ok"] else 1, "cap": o["mcapB"], **({"y": o["why"]} if fresh(o["why"]) else {})}
    pats, total = [], {}
    for k in rank:
        L = sorted(by[k], key=lambda x: (not U[x[0]]["ok"], -x[1]["q"]))
        total[k] = len(L)
        for s, r in L:
            c = U[s]["c"]
            i0 = r["i"][0]
            f = max(0, min(len(c) - 80, i0 - max(25, round((len(c) - i0) * .6))))   # the slice of closes the chart draws
            r = {**r, "q": round(r["q"], 2), "d": round(r["d"], 1), "i": [x - f for x in r["i"]], "nk": [[x - f, round(y, 2)] for x, y in r["nk"]]}
            if "box" in r:
                r["box"] = [r["box"][0] - f, r["box"][1] - f, *r["box"][2:]]
            pats.append({**row(U[s]), "k": k, **r, "c": [round(x, 2) for x in c[f:]]})
    # hot = rose the most over 5 days and a month together, big enough to trade
    big = [o for o in U.values() if o["ok"] and o["mcapB"] >= 2 and o["adv"] >= 50e6]
    r5 = {o["s"]: x for x, o in enumerate(sorted(big, key=lambda o: ret(o["c"], 5)))}
    r21 = {o["s"]: x for x, o in enumerate(sorted(big, key=lambda o: ret(o["c"], 21)))}
    hot = sorted((o for o in big if ret(o["c"], 5) >= 5), key=lambda o: -(r5[o["s"]] * .6 + r21[o["s"]] * .4))[:HOT_N]
    hot.sort(key=lambda o: -r5[o["s"]])      # listed by the number the page shows
    hot = [{**row(o), "vr": o["vr"], "rsi": o["rsi"], "c": [round(x, 2) for x in o["c"][-64:]]} for o in hot]
    # industries: the middle stock's change over a month
    g = {}
    for o in U.values():
        if o["ind"] and o["ok"]:
            g.setdefault(o["ind"], []).append(o)
    T = []
    for ind, L in g.items():
        if len(L) >= 6:
            L.sort(key=lambda o: -ret(o["c"], 21))
            T.append({"ind": ind, "n": len(L), "up": sum(ret(o["c"], 21) > 0 for o in L), "r21": round(st.median(ret(o["c"], 21) for o in L), 1), "r63": round(st.median(ret(o["c"], 63) for o in L if len(o["c"]) > 63), 1),
                      "top": [[o["s"], o["name"], ret(o["c"], 21), o["p"]] for o in L[:5]], "bot": [[o["s"], o["name"], ret(o["c"], 21), o["p"]] for o in L[-5:][::-1]]})
    T.sort(key=lambda x: -x["r21"])
    A = load("data/all.json")
    json.dump({"updated": A["updated"], "day": last, "scanned": len(A["d"]), "checked": len(U), "total": total, "pats": pats, "hot": hot, "up": T[:6], "down": T[-6:][::-1]},
              open("data/patterns.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("patterns", total, "hot", len(hot), file=sys.stderr)

if __name__ == "__main__":
    main()
