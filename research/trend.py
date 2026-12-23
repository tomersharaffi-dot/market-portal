"""S&P 500 above/below its 200-day average, against holding. Plan, fixed in advance: PLAN-TREND.md. Analysis only.
python trend.py -> trend-results.json / .txt"""
import io, json
import numpy as np, pandas as pd

def data():
    import requests, yfinance as yf
    def y(s): d = yf.download(s, start="1958-01-01", auto_adjust=False, progress=False)["Close"].dropna(); d = d.iloc[:, 0] if hasattr(d, "columns") else d; d.index = pd.to_datetime(d.index).tz_localize(None); return d
    p, tr, bill = y("^GSPC"), y("^SP500TR"), y("^IRX")
    s = pd.read_csv(io.StringIO(requests.get("https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv", timeout=60).text), parse_dates=["Date"]).set_index("Date")
    s = s[s.Dividend > 0]; dy = (s.Dividend / s.SP500).reindex(p.index, method="ffill") / 252
    r = p.pct_change(); t = tr.reindex(p.index).pct_change(fill_method=None); full = t.where(t.notna(), r + dy)
    print("prices", p.index[0].date(), p.index[-1].date(), "total return from", tr.index[0].date(), "bills from", bill.index[0].date(), "dividend table until", s.index[-1].date())
    return pd.DataFrame({"p": p, "r": full, "div": (full - r).clip(lower=0), "bill": bill.reindex(p.index).ffill() / 100})

def rule(d, n=200, monthly=False):
    s = (d.p > d.p.rolling(n).mean()).astype(float)
    if monthly: m = d.index.to_series().dt.to_period("M"); last = m.ne(m.shift(-1)); last.iloc[-1] = False; s = s.where(last).ffill().fillna(0)
    return s.shift(2).fillna(0)      # signal at close t, trade at close t+1, first day it earns is t+2

def path(d, pos, cost=.001, cash=-.005):
    c = ((d.bill + cash).clip(lower=0) if cash is not None else 0 * d.bill) / 252; g = pos * d.r + (1 - pos) * c
    sw = pos.diff().abs().fillna(0); return (1 + g) * (1 - cost * sw)

def taxed(d, pos, rate=.25, cost=.001):
    """yearly return after tax: gains taxed when sold, dividends and interest as received, all sold at the end."""
    v = b = 1.; carry = 0.; prev = pos.iloc[0]
    def sell(v, b, carry):
        g = v - b - carry
        return (v - rate * g, 0.) if g > 0 else (v, -g)
    for x, r, dv, bl in zip(pos.to_numpy(), d.r.to_numpy(), d["div"].to_numpy(), d.bill.to_numpy()):
        if x != prev:
            v *= 1 - cost
            if prev == 1: v, carry = sell(v, b, carry)
            b = v; prev = x
        if x == 1: b += v * dv * (1 - rate); v *= 1 + r - rate * dv
        else: v *= 1 + max(bl - .005, 0) / 252 * (1 - rate); b = v
    if prev == 1: v, carry = sell(v, b, carry)
    return v

def stats(g):
    v = g.cumprod(); y = len(g) / 252; dd = v / v.cummax().clip(lower=1) - 1; lo = dd.idxmin(); hi = v[:lo].idxmax(); back = v[lo:][v[lo:] >= v[hi]]
    return dict(yearly=round((v.iloc[-1] ** (1 / y) - 1) * 100, 2), worst=round(dd.min() * 100, 1), worst_from=str(hi.date()), worst_low=str(lo.date()), back=str(back.index[0].date()) if len(back) else None, x10000=int(round(10000 * v.iloc[-1])))

def exits(d, pos):
    """each exit and the return to the index: missed = what holding made while out, compared with cash."""
    p = pos.to_numpy(); out = np.flatnonzero((p[1:] == 0) & (p[:-1] == 1)) + 1; R = []
    for i in out:
        j = i
        while j < len(p) and p[j] == 0: j += 1
        if j < len(p): R.append((str(d.index[i - 1].date()), str(d.index[j - 1].date()), float(d.p.iloc[j - 1] / d.p.iloc[i - 1] - 1) * 100, float(np.prod(1 + d.r.iloc[i:j]) - 1) * 100, j - i))
    R = pd.DataFrame(R, columns=["out", "in", "price", "missed", "days"]); f = R[R.price > 0]; k = R[R.price <= 0]
    return dict(exits=len(R), per_year=round(len(R) / (len(d) / 252), 1), false=len(f), false_avg_missed=round(f.missed.mean(), 2), false_worst=round(f.missed.max(), 2), good=len(k), good_avg_saved=round(-k.missed.mean(), 2), good_best=round(-k.missed.min(), 2), time_in=round(100 * pos.mean(), 1))

def run(d):
    P = {"1960-1987": ("1960", "1987"), "1988-2026": ("1988", "2026"), "since 2010": ("2010", "2026")}; out = []; say = lambda *a: (print(*a), out.append(" ".join(map(str, a)))); res = {}
    pos = {k: rule(d, *a) for k, a in {"200": (200,), "150": (150,), "250": (250,), "monthly": (200, True)}.items()}; one = pd.Series(1., d.index)
    for nm, (a, b) in P.items():
        q = d[a:b]; yrs = len(q) / 252; at = lambda v: round((v ** (1 / yrs) - 1) * 100, 2); r = res[nm] = {"days": len(q), "hold": stats(path(q, one[a:b])), "hold_after_tax": at(taxed(q, one[a:b]))}
        for k, s in pos.items(): r[k] = stats(path(q, s[a:b])); r[k]["after_tax"] = at(taxed(q, s[a:b])); r[k].update(exits(q, s[a:b]))
        r["200 no interest"] = stats(path(q, pos["200"][a:b], cash=None))
        say("\n" + nm); [say(" ", k, json.dumps(v)) for k, v in r.items()]
    A, B = res["1960-1987"], res["1988-2026"]; less = lambda r, k: r[k]["worst"] >= r["hold"]["worst"] * 2 / 3; near = lambda r, k: r[k]["yearly"] >= r["hold"]["yearly"] - 1
    M = {"1 smaller worst fall": less(A, "200") and less(B, "200"), "2 return within 1 point": near(A, "200") and near(B, "200"), "3 after tax within 1.5": B["200"]["after_tax"] >= B["hold_after_tax"] - 1.5, "4 not one number": all(less(B, k) and near(B, k) for k in ("150", "250", "monthly"))}
    say("\nmarks:", json.dumps({k: bool(v) for k, v in M.items()}), "PASS" if all(M.values()) else "NOT PASSED")
    E = pd.DataFrame({"hold": path(d, one), "rule": path(d, pos["200"])})["1988":]; yr = ((E.groupby(E.index.year).prod() - 1) * 100).round(1); say("\nby year\n" + yr.to_string())
    json.dump(res | {"marks": {k: bool(v) for k, v in M.items()}, "years": yr.to_dict("index")}, open("research/trend-results.json", "w"), indent=1); open("research/trend-results.txt", "w").write("\n".join(out) + "\n")

if __name__ == "__main__": run(data())
