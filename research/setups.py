"""Tests which setups beat S&P 500. The plan, fixed in advance, is in PLAN.md. Analysis only: the portal does not use this.
python setups.py download   -> px.npz
python setups.py run        -> results.json / results.txt"""
import sys, io, json, time, datetime as dt
import numpy as np, pandas as pd
from numba import njit

START = "2015-01-01"
IDX = ["SPY", "QQQ", "IWM"]

# ---------- data ----------
def members():
    """dates -> set of S&P 500 tickers, from a public GitHub list."""
    import requests
    fs = requests.get("https://api.github.com/repos/fja05680/sp500/contents/", timeout=60).json()
    c = [f for f in fs if f["name"].lower().startswith("s&p 500 historical components") and f["name"].endswith(".csv")]
    c.sort(key=lambda f: ("(" in f["name"], f["name"]))
    best = None
    for f in c:
        d = pd.read_csv(io.StringIO(requests.get(f["download_url"], timeout=60).text))
        if best is None or str(d["date"].max()) > str(best["date"].max()): best = d
    print("members list until", best["date"].max(), "rows", len(best))
    return [(str(a), str(b).split(",")) for a, b in zip(best["date"], best["tickers"])]

def download():
    import yfinance as yf
    al = json.load(open("data/all.json")); ci = {c: i for i, c in enumerate(al["cols"])}
    now = [s for s, r in al["d"].items() if r[ci["sector"]]]
    try: mem = members()
    except Exception as e: print("members failed", repr(e)); mem = []
    old = set()
    prev = None
    for d, L in mem:
        if d < START: prev = L
        else: old |= set(L)
    if prev: old |= set(prev)
    y = lambda s: s.replace(".", "-")
    syms = sorted({y(s) for s in now} | {y(s) for s in old})
    syms = IDX + [s for s in syms if s not in IDX]
    print("current", len(now), "S&P members since 2015", len(old), "total", len(syms))
    P = {k: {} for k in "OHLCVS"}
    for i in range(0, len(syms), 100):
        ch = syms[i:i + 100]
        for a in range(4):
            try:
                df = yf.download(ch, start=START, auto_adjust=True, actions=True, group_by="ticker", threads=True, progress=False)
                if len(df): break
            except Exception as e: print("retry", i, repr(e))
            time.sleep(30)
        else: continue
        for s in ch:
            try: q = df[s].dropna(subset=["Close"])
            except KeyError: continue
            if len(q) < 60: continue
            q = q[~q.index.duplicated()]
            for k, n in zip("OHLCVS", ["Open", "High", "Low", "Close", "Volume", "Stock Splits"]): P[k][s] = q[n]
        print(i + len(ch), "ok", len(P["C"]), flush=True); time.sleep(1.5)
    idx = P["C"]["SPY"].index; cols = list(P["C"])
    M = {k: pd.DataFrame(P[k]).reindex(index=idx, columns=cols).to_numpy(np.float64) for k in P}
    D = np.array([str(x.date()) for x in idx])
    mm = np.zeros((len(D), len(cols)), bool); pos = {c: i for i, c in enumerate(cols)}; j = -1; cover = []
    for t, d in enumerate(D):
        while j + 1 < len(mem) and mem[j + 1][0] <= d: j += 1
        if j >= 0:
            L = [y(s) for s in mem[j][1]]; hit = [pos[s] for s in L if s in pos and not np.isnan(M["C"][t, pos[s]])]
            mm[t, hit] = True; cover.append(len(hit) / len(L))
        else: cover.append(np.nan)
    np.savez_compressed("px.npz", D=D, cols=np.array(cols), mem=mm, cover=np.array(cover), **M)
    print("saved", M["C"].shape, D[0], D[-1])

# ---------- indicators (columns = stocks; stocks have no gaps after listing except rare missing days) ----------
def sma(x, n): return pd.DataFrame(x).rolling(n, min_periods=n).mean().to_numpy()
def rmax(x, n): return pd.DataFrame(x).rolling(n, min_periods=n).max().to_numpy()
def rmin(x, n): return pd.DataFrame(x).rolling(n, min_periods=n).min().to_numpy()
def lag(x, n):
    y = np.full_like(x, np.nan); y[n:] = x[:-n]; return y
def rsi(C, n):
    d = pd.DataFrame(C).diff()
    u = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); v = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + u / v.replace(0, np.nan))).where(v > 0, 100.0).where(d.notna()).to_numpy()

@njit(cache=True)
def near(L, H, p):
    """portal levels(): nearest 3 supports and 3 resistances from swing lows/highs of 252 days, grouped within 2.5%."""
    n = len(L); piv = np.empty(2 * n + 2); k = 0
    for i in range(5, n - 5):
        lo = hi = True
        for j in range(i - 5, i + 6):
            if L[j] < L[i]: lo = False
            if H[j] > H[i]: hi = False
        if lo: piv[k] = L[i]; k += 1
        if hi: piv[k] = H[i]; k += 1
    piv[k] = L.min(); piv[k + 1] = H.max(); k += 2
    a = np.sort(piv[:k]); m = np.empty(k); c = 0; s = a[0]; q = 1; m[0] = a[0]
    for x in a[1:]:
        if x <= m[c] * 1.025: s += x; q += 1; m[c] = s / q
        else: c += 1; m[c] = x; s = x; q = 1
    m = m[:c + 1]; sup = np.nan; r1 = np.nan; r2 = np.nan; cnt = 0
    for x in m:
        if x < p * .995: sup = x
    for x in m:
        if x > p * 1.005 and cnt < 3:
            cnt += 1
            if np.isnan(r1): r1 = x
            if np.isnan(r2) and x > p * 1.02: r2 = x
    return sup, r1, r2

@njit(cache=True)
def portal(L, H, p, ma20, ma20p, ma10, ma50, ma200, rs, ud, rs14, hi, weak):
    """bottomLine + setupOf + timingOf for a stock already above all 4 averages. Returns ok, stop, target, supports."""
    sup, r1, r2 = near(L, H, p)
    P = 1; N = 0
    if rs >= 70: P += 1
    elif rs < 40: N += 1
    if ud >= 1.1: P += 1
    elif ud <= .9: N += 1
    d200 = (p / ma200 - 1) * 100; hot = rs14 >= 75 or d200 > 50
    if hot or d200 > 40: N += 1
    if r1 / p - 1 < .03: N += 1
    elif 1 - sup / p < .06: P += 1
    fl = np.nan
    if sup < p * .995: fl = sup
    if ma20 < p * .995 and not (fl >= ma20): fl = ma20
    st = fl * .99 if fl == fl else (ma50 * .97 if ma50 < p else p * .93)
    two = False
    if r2 == r2: tg = r2
    elif hi > p * 1.02: tg = hi
    else: tg = p + 2 * (p - st); two = True
    rr = 2. if two else (tg - p) / (p - st)
    yes = P - N >= 2 and not hot and rr >= 2
    dist = (p / fl - 1) * 100 if fl == fl else np.nan
    now = not (p < ma20 and ma20 <= ma20p) and not (rs14 > 70 or dist > 8) and p >= ma10 and p >= ma20 and (two or rr >= (3 if weak else 2)) and ma20 > ma20p and dist <= 5
    return yes, now, st, tg

@njit(cache=True)
def retest(c):
    """portal detectPattern 'retest': broke an old ceiling in the last 15 days, rose 5%+, came back to it."""
    n = len(c); p = c[n - 1]
    for i0 in range(n - 2, max(1, n - 15) - 1, -1):
        R = -np.inf
        for j in range(max(0, i0 - 60), i0): R = max(R, c[j])
        if not (c[i0] > R * 1.02 and c[i0 - 1] <= R): continue
        h = c[i0:].max()
        return h >= R * 1.05 and p <= R * 1.05 and p >= R * .97
    return False

# ---------- trades ----------
@njit(cache=True)
def trade(O, H, L, C, t, st, tg, atr, cap, mode, m5):
    """buy at open of t+1. mode 0: fixed stop/target; 1: trailing stop 3 ATR; 2: exit at close above 5-day average.
    returns exit day, exit price, reason (0 stop, 1 target, 2 time, 3 open), filled-at-open flag"""
    T = len(C); i = t + 1; e = O[i]; top = e; last = i
    for k in range(i, min(T, i + cap)):
        if np.isnan(C[k]): continue
        last = k
        s = top - 3 * atr if mode == 1 else st
        if mode != 2:
            if k > i and O[k] <= s: return k, O[k], 0, 1
            if L[k] <= s: return k, s, 0, 0
        if mode == 0:
            if k > i and O[k] >= tg: return k, O[k], 1, 1
            if H[k] >= tg: return k, tg, 1, 0
        if mode == 2 and C[k] > m5[k]: return k, C[k], 1, 0
        top = max(top, C[k])
    return last, C[last], (2 if i + cap <= T else 3), 0

def run():
    z = np.load("px.npz"); D = z["D"]; cols = z["cols"]; O, H, L, C, V, S = (z[k] for k in "OHLCVS"); mem = z["mem"]
    T, N = C.shape; O = np.where(np.isnan(O), C, O); H = np.fmax(H, np.fmax(O, C)); L = np.fmin(L, np.fmin(O, C))
    out = []; say = lambda *a: (print(*a, flush=True), out.append(" ".join(map(str, a))))
    ix = {s: i for i, s in enumerate(cols)}; spy = ix["SPY"]; stock = np.ones(N, bool); stock[[ix[s] for s in IDX if s in ix]] = False
    f = np.where((S > 0) & np.isfinite(S), S, 1.0); fut = np.ones_like(f); fut[:-1] = np.cumprod(f[::-1], 0)[::-1][1:]
    raw = C * fut                                    # price before later splits (dividends still taken out, a little low)
    m5, m10, m20, m50, m100, m150, m200 = (sma(C, n) for n in (5, 10, 20, 50, 100, 150, 200))
    m20p, m200p, m50p = lag(m20, 5), lag(m200, 20), lag(m50, 20)
    v50 = lag(sma(V, 50), 1); dvol = v50 * m50; vr = V / np.where(v50 > 0, v50, np.nan)
    d = np.diff(C, axis=0, prepend=np.nan); up50 = pd.DataFrame(np.where(d > 0, V, 0.)).rolling(50).sum().to_numpy(); dn50 = pd.DataFrame(np.where(d < 0, V, 0.)).rolling(50).sum().to_numpy()
    ud = up50 / np.where(dn50 > 0, dn50, np.nan)
    r14, r2 = np.round(rsi(C, 14)), rsi(C, 2); hi = rmax(C, 252); pc = lag(C, 1)
    atr = pd.DataFrame(np.fmax(H - L, np.fmax(abs(H - pc), abs(L - pc)))).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
    ret = lambda n: (C / lag(C, n) - 1) * 100
    w = .4 * ret(63) + .2 * ret(126) + .4 * ret(250); w[:, ~stock] = np.nan
    rs = np.round(pd.DataFrame(w).rank(axis=1, pct=True).to_numpy() * 99)
    el = stock & (raw >= 5) & (dvol >= 10e6) & np.isfinite(hi) & np.isfinite(rs) & np.isfinite(atr) & np.isfinite(m200p)
    def mom(i): return (C[:, i] < m50[:, i]) & (C[:, i] < m200[:, i])
    weak = np.all([mom(ix[s]) for s in IDX if s in ix], axis=0)
    # benchmarks: S&P 500 and the average tradable stock (open->close on the first day, close->close after)
    cc = np.clip(C / pc - 1, -.5, .5); oc = np.clip(C / O - 1, -.5, .5); on = np.clip(O / pc - 1, -.5, .5); e1 = np.vstack([np.zeros((1, N), bool), el[:-1]])
    avg = lambda x: np.nan_to_num(np.nanmean(np.where(e1, x, np.nan), axis=1))
    import warnings; warnings.simplefilter("ignore")
    acc, aoc, aon = avg(cc), avg(oc), avg(on); cum = np.cumprod(1 + acc)
    def bench(i, k, o):   # buy at open i, leave on day k at the close (or at the open)
        s = (O[k, spy] if o else C[k, spy]) / O[i, spy] - 1
        if k == i: a = aoc[i]
        else: a = (1 + aoc[i]) * cum[k - 1] / cum[i] * (1 + (aon[k] if o else acc[k])) - 1
        return s * 100, a * 100
    # ---------- signals ----------
    up4 = el & (C > m50) & (C > m100) & (C > m150) & (C > m200)
    strong = up4 & (m50 > m150) & (m150 > m200) & (m200 > m200p)
    off = (C / hi - 1) * 100
    pre = up4 & (m20 > m20p) & (C >= m10) & (C >= m20) & (r14 <= 70)
    pst = np.full((T, N), np.nan); ptg = pst.copy(); p1 = np.zeros((T, N), bool)
    for t, j in zip(*np.nonzero(pre)):
        a = t - 251; l, h = L[a:t + 1, j], H[a:t + 1, j]
        if np.isnan(l).any(): continue
        y, n_, s_, g_ = portal(l, h, C[t, j], m20[t, j], m20p[t, j], m10[t, j], m50[t, j], m200[t, j], rs[t, j], ud[t, j], r14[t, j], hi[t, j], weak[t])
        if y and n_: p1[t, j] = True; pst[t, j] = s_; ptg[t, j] = g_
    say("portal signals", int(p1.sum()), "weak-market days", int(weak.sum()))
    q = strong & (raw >= 10) & (off >= -15) & (rs >= 80); b = el & (C > m50) & (C > m200) & (off >= -3) & (vr >= 1.5)
    rank = lambda m, x: (-np.where(m, x, -np.inf)).argsort(1, kind="stable").argsort(1, kind="stable")
    qk = q & (rank(q, rs) < 40); bk = b & (rank(b, vr) < 25)
    order2 = np.where(qk, 1000 + rs, np.where(bk, np.fmin(vr, 900), -np.inf))
    ph = lag(rmax(C, 252), 1); newhi = C > ph; recent = pd.DataFrame(newhi.astype(float)).shift(1).rolling(20, min_periods=1).max().to_numpy() > 0
    rh, rl, bl = lag(rmax(C, 25), 1), lag(rmin(C, 25), 1), lag(rmin(C, 45), 26)
    s7 = el & (C > pc) & (C > m50)
    for t, j in zip(*np.nonzero(s7)):
        c = C[t - 99:t + 1, j]; s7[t, j] = not np.isnan(c).any() and retest(c)
    SG = {"P1": p1, "P2": p1 & (qk | bk), "S1": el & newhi & ~recent & (vr >= 1.5), "S2": el & (rs >= 95) & (C > m50) & (m50 > m200),
          "S3": el & (C > m200) & (r2 < 10), "S4": el & (m50 > m200) & (m50 > m50p) & (rs >= 70) & (pd.DataFrame(L).rolling(3).min().to_numpy() <= m50 * 1.01) & (C > m50) & (C > lag(H, 1)),
          "S5": el & (rh / rl <= 1.12) & (rh / bl >= 1.25) & (C > rh) & (vr >= 1.5), "S6": el & (O >= pc * 1.05) & (C >= O) & (vr >= 3), "S7": s7}
    tests = [("P1", "own"), ("P2", "own")] + [(s, x) for s in ("S1", "S2", "S3", "S4", "S5", "S6", "S7") for x in "AB"] + [("S3", "C")]
    y0 = int(np.searchsorted(D, "2016-01-01")); cut = int(np.searchsorted(D, "2023-01-01"))
    def sim(name, ex, a, b_, sig=None):
        g = SG[name] if sig is None else sig; key = order2 if name == "P2" else w; busy = np.full(N, -1); R = []
        for t in range(a, min(b_, T - 1)):
            J = np.nonzero(g[t] & (busy <= t) & np.isfinite(O[t + 1]))[0]
            if not len(J): continue
            J = J[np.argsort(-key[t, J], kind="stable")]; k6 = 0
            for j in J:
                if k6 == 6: break
                e = O[t + 1, j]; A = atr[t, j]
                if ex == "own": st, tg, cap, md = pst[t, j], ptg[t, j], 20, 0
                elif ex == "A": st, tg, cap, md = e - 2 * A, e + 4 * A, 20, 0
                elif ex == "B": st, tg, cap, md = np.nan, np.nan, 60, 1
                else: st, tg, cap, md = np.nan, np.nan, 10, 2
                if md == 0 and (e <= st or e >= tg): continue
                k, x, why, o = trade(O[:, j], H[:, j], L[:, j], C[:, j], t, st, tg, A, cap, md, m5[:, j]); k6 += 1; busy[j] = k
                s, m = bench(t + 1, k, o); R.append((t, j, (x / e - 1) * 100, s, m, why, k - t))
        return pd.DataFrame(R, columns=["t", "j", "g", "spy", "avg", "why", "n"])
    rng = np.random.default_rng(7)
    def pval(R, x):   # one-sided: chance that the true average is not above zero; months resampled whole
        mo = pd.Series([D[t][:7] for t in R.t]); G = pd.DataFrame({"m": mo, "x": np.asarray(x)}).groupby("m").x.agg(["sum", "size"]).to_numpy()
        i = rng.integers(0, len(G), (20000, len(G))); b = G[i, 0].sum(1) / G[i, 1].sum(1); mu = np.mean(x)
        return float((np.sum(b - mu >= mu) + 1) / 20001), np.percentile(b, [2.5, 97.5]).round(2).tolist()
    def stats(R, cost=.2):
        r = R.g - cost; W, Z = r[r > 0], r[r <= 0]; b = m = 0
        for v in r: b = b + 1 if v <= 0 else 0; m = max(m, b)
        yr = pd.Series([D[t][:4] for t in R.t]); ye = (r - R.spy).groupby(yr).mean()
        ps, ci = pval(R, r - R.spy); pa, ca = pval(R, r - R.avg)
        return dict(n=len(R), win=round(100 * len(W) / len(R), 1), avgwin=round(W.mean(), 2), avgloss=round(Z.mean(), 2), net=round(r.mean(), 2), median=round(r.median(), 2), spy=round(R.spy.mean(), 2), avgstock=round(R["avg"].mean(), 2),
                    vs_spy=round((r - R.spy).mean(), 3), p_spy=round(ps, 5), ci_spy=ci, vs_avg=round((r - R["avg"]).mean(), 3), p_avg=round(pa, 5), ci_avg=ca, days=round(R.n.mean(), 1), streak=m, best=round(r.max(), 1), worst=round(r.min(), 1),
                    years={k: round(v, 2) for k, v in ye.items()}, why=R.why.map({0: "stop", 1: "target", 2: "time", 3: "open"}).value_counts(normalize=True).round(2).to_dict())
    def holm(ps):
        o = np.argsort(ps); a = np.empty(len(ps)); m = 0
        for r, i in enumerate(o): m = max(m, min(1, ps[i] * (len(ps) - r))); a[i] = m
        return a
    cov = z["cover"]; say("data", D[0], D[-1], "stocks", int(stock.sum()), "tradable per day 2016/2022/2026:", *[int(el[min(np.searchsorted(D, x), T - 1)].sum()) for x in ("2016-06-01", "2022-06-01", "2026-06-01")])
    say("S&P members with prices on Yahoo, by year:", {y: round(float(np.nanmean(cov[[i for i, d in enumerate(D) if d[:4] == y]])), 3) for y in map(str, range(2016, 2027))})
    res = {"stage1": {}, "stage2": {}}
    say("\nSTAGE 1 (2016-2022)"); rows = []
    for nm, ex in tests:
        R = sim(nm, ex, y0, cut); s = stats(R) if len(R) > 20 else dict(n=len(R), p_spy=1., p_avg=1., vs_spy=0, vs_avg=0, years={}); rows.append(s); res["stage1"][nm + "-" + ex] = s
    for (nm, ex), s, h in zip(tests, rows, holm([s["p_spy"] for s in rows])):
        s["holm"] = round(float(h), 4); s["yrs_ahead"] = sum(v > 0 for v in s["years"].values())
        s["pass"] = bool(s["n"] >= 300 and s["vs_spy"] > 0 and h < .05 and s["vs_avg"] > 0 and s["p_avg"] < .05 and s["yrs_ahead"] >= 5)
        say(nm + "-" + ex, json.dumps(s))
    go = [t for t, s in zip(tests, rows) if s["pass"]]; say("\npassed stage 1:", go or "none")
    if go:
        say("\nSTAGE 2 (from 2023), only for the above"); L2 = []
        for nm, ex in go:
            R = sim(nm, ex, cut, T); s = stats(R); s["vs_spy_cost04"] = round(float((R.g - .4 - R.spy).mean()), 3)
            M = sim(nm, ex, cut, T, SG[nm] & mem); s["members_only"] = stats(M) if len(M) > 20 else {"n": len(M), "vs_spy": 0}; L2.append(s)
        for (nm, ex), s, h in zip(go, L2, holm([s["p_spy"] for s in L2])):
            s["holm"] = round(float(h), 4); s["pass"] = bool(s["net"] > 0 and s["vs_spy"] > 0 and h < .05 and s["vs_avg"] > 0 and s["vs_spy_cost04"] > 0 and s["members_only"]["vs_spy"] > 0)
            res["stage2"][nm + "-" + ex] = s; say(nm + "-" + ex, json.dumps(s))
        say("\npassed both stages:", [t for t, s in zip(go, L2) if s["pass"]] or "none")
    json.dump(res, open("research/results.json", "w"), indent=1); open("research/results.txt", "w").write("\n".join(out) + "\n")

if __name__ == "__main__":
    {"download": download, "run": run}[sys.argv[1]]()
