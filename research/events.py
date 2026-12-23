"""Do insider purchases or strong reports beat S&P 500? Plan, fixed in advance: PLAN-EVENTS.md. Analysis only.
python events.py fetch -> ev-*.csv.gz (SEC data, no returns; SEC asks for a contact address: env SEC_CONTACT_EMAIL)      python events.py run -> events-results.json / .txt
python events.py final -> insiders-final.json / .txt (one setup on 2023+, plan: PLAN-INSIDERS-FINAL.md)"""
import sys, os, io, re, json, time, zipfile, warnings
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from setups import trade, sma, rmax, lag
warnings.simplefilter("ignore")
UA = {"User-Agent": ("setup-research/1.0 " + os.environ.get("SEC_CONTACT_EMAIL", "")).strip(), "Accept-Encoding": "gzip, deflate"}
BASE = "https://www.sec.gov"
NI = ["NetIncomeLoss", "ProfitLoss"]
REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"]

def get(u):
    import requests
    for i in range(5):
        r = requests.get(u, headers=UA, timeout=300)
        if r.status_code == 200: return r.content
        print("http", r.status_code, u, flush=True); time.sleep(5 * (i + 1))
    raise RuntimeError(f"{r.status_code} {u}")

def links(page, first):
    h = get(BASE + page).decode("utf8", "ignore"); L = {}
    for u in re.findall(r'href="([^"]+?\.zip)"', h):
        m = re.search(r"(20\d\d)[qQ]([1-4])", u)
        if m and int(m[1]) >= first: L[m[1] + "q" + m[2]] = u if u.startswith("http") else BASE + u
    return L

def tsv(z, name, **k):
    n = [x for x in z.namelist() if x.lower().endswith(name.lower())][0]
    return pd.read_csv(z.open(n), sep="\t", dtype=str, encoding_errors="replace", on_bad_lines="skip", quoting=3 if name.endswith(".txt") else 0, **k)

def insider(a):
    q, u = a; z = zipfile.ZipFile(io.BytesIO(get(u)))
    s = tsv(z, "SUBMISSION.tsv"); s = s[s.DOCUMENT_TYPE == "4"][["ACCESSION_NUMBER", "FILING_DATE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"]]
    t = tsv(z, "NONDERIV_TRANS.tsv"); t = t[(t.TRANS_CODE == "P") & (t.TRANS_ACQUIRED_DISP_CD == "A")][["ACCESSION_NUMBER", "TRANS_DATE", "TRANS_SHARES", "TRANS_PRICEPERSHARE"]]
    o = tsv(z, "REPORTINGOWNER.tsv"); o["rel"] = o.RPTOWNER_RELATIONSHIP.fillna("").str.lower(); o["title"] = o.RPTOWNER_TITLE.fillna("").str.lower() if "RPTOWNER_TITLE" in o else ""
    o = o[o.rel.str.contains("director|officer")]
    o["top"] = o.title.str.contains(r"\bceo\b|\bcfo\b|chief executive|chief financial|principal executive|principal financial")
    o = o.groupby("ACCESSION_NUMBER").agg(who=("RPTOWNERCIK", "first"), top=("top", "max")).reset_index()
    d = t.merge(s, on="ACCESSION_NUMBER").merge(o, on="ACCESSION_NUMBER")
    d["filed"] = pd.to_datetime(d.FILING_DATE, errors="coerce", format="mixed"); d["td"] = pd.to_datetime(d.TRANS_DATE, errors="coerce", format="mixed")
    d["sh"] = pd.to_numeric(d.TRANS_SHARES, errors="coerce"); d["px"] = pd.to_numeric(d.TRANS_PRICEPERSHARE, errors="coerce")
    d = d.dropna(subset=["filed", "td", "sh", "px"]); d = d[(d.sh > 0) & (d.px > 0) & ((d.filed - d.td).dt.days.between(0, 30))]
    d["cik"] = pd.to_numeric(d.ISSUERCIK, errors="coerce"); d["sym"] = d.ISSUERTRADINGSYMBOL.fillna("").str.upper().str.strip()
    d["val"] = d.sh * d.px
    g = d.groupby(["ACCESSION_NUMBER", "filed", "cik", "sym", "who", "top"], as_index=False).agg(val=("val", "sum"), sh=("sh", "sum")); g["px"] = g.val / g.sh
    return g.drop(columns="ACCESSION_NUMBER")

def report(a):
    q, u = a; z = zipfile.ZipFile(io.BytesIO(get(u)))
    s = tsv(z, "sub.txt", usecols=["adsh", "cik", "form", "period", "filed"]); s = s[(s.form == "10-Q") & s.period.notna()]
    P = []; n = [x for x in z.namelist() if x.lower().endswith("num.txt")][0]
    for c in pd.read_csv(z.open(n), sep="\t", dtype=str, encoding_errors="replace", on_bad_lines="skip", quoting=3, chunksize=500000):
        c = c[c.tag.isin(NI + REV) & (c.qtrs == "1") & (c.uom == "USD")]
        for k in ("coreg", "segments"):
            if k in c: c = c[c[k].isna() | (c[k] == "")]
        P.append(c[["adsh", "tag", "ddate", "value"]])
    x = pd.concat(P).merge(s, on="adsh"); x["value"] = pd.to_numeric(x.value, errors="coerce"); x = x.dropna(subset=["value"])
    m = lambda v: v.str[:4].astype(int) * 12 + v.str[4:6].astype(int)
    x["d"] = m(x.period) - m(x.ddate); x = x[x.d.isin([0, 11, 12, 13])]; x["k"] = np.where(x.d == 0, "now", "old")
    x["kind"] = np.where(x.tag.isin(NI), "ni", "rev"); x["o"] = x.tag.map({t: i for i, t in enumerate(NI + REV)}); x["o"] += abs(x.d - 12) * .1 * (x.k == "old")
    w = x.sort_values("o").drop_duplicates(["adsh", "kind", "k"]).pivot(index="adsh", columns=["kind", "k"], values="value"); w.columns = ["_".join(c) for c in w.columns]
    w = w.reset_index().merge(s, on="adsh"); w["filed"] = pd.to_datetime(w.filed, format="%Y%m%d"); w["cik"] = w.cik.astype(int)
    return w.drop(columns=["adsh", "form"])

def fetch():
    A = links("/data-research/sec-markets-data/insider-transactions-data-sets", 2015); B = links("/data-research/sec-markets-data/financial-statement-data-sets", 2012)
    print("insider files", len(A), min(A), max(A), "| report files", len(B), min(B), max(B), flush=True)
    with ProcessPoolExecutor(3) as ex:
        I = pd.concat(list(ex.map(insider, sorted(A.items())))); print("insider purchases", len(I), flush=True)
        F = pd.concat(list(ex.map(report, sorted(B.items())))); print("10-Q reports", len(F), flush=True)
    j = json.loads(get(BASE + "/files/company_tickers.json"))
    I.to_csv("ev-insider.csv.gz", index=False); F.to_csv("ev-reports.csv.gz", index=False)
    pd.DataFrame([(int(r["cik_str"]), r["ticker"].upper().replace(".", "-")) for r in j.values()], columns=["cik", "t"]).to_csv("ev-tickers.csv.gz", index=False)

def load(cols):
    """SEC data matched to the price series: by the company's SEC number, else by the symbol it reported then."""
    p = os.path.dirname(os.path.abspath(__file__)) + "/data/ev-"; cols = set(cols)
    I = pd.read_csv(p + "insider.csv.gz", dtype={"sym": str, "who": str}, parse_dates=["filed"], keep_default_na=False, na_values=[""]); F = pd.read_csv(p + "reports.csv.gz", dtype={"period": str}, parse_dates=["filed"])
    K = pd.read_csv(p + "tickers.csv.gz", keep_default_na=False); M = K.groupby("cik").t.agg(list); pick = {c: next((t for t in L if t in cols), None) for c, L in M.items()}
    I["t"] = I.cik.map(pick); s = I.sym.fillna("").str.replace(".", "-", regex=False).str.replace("/", "-", regex=False)
    I["t"] = I.t.where(I.t.notna(), s.where(s.isin(cols) & ~I.cik.isin(set(M.index)))); F["t"] = F.cik.map(pick)
    return I, F

def cover():
    I, F = load(np.load("px.npz")["cols"]); y = lambda d: d.filed.dt.year; print("coverage by filing year (matched = share matched to a price series)")
    print(pd.DataFrame({"insider": I.groupby(y(I)).size(), "matched": I.t.notna().groupby(y(I)).mean().round(3), "reports": F.groupby(y(F)).size(), "matched_r": F.t.notna().groupby(y(F)).mean().round(3),
                        "profit_both": (F.ni_now.notna() & F.ni_old.notna()).groupby(y(F)).mean().round(3), "revenue_both": (F.rev_now.notna() & F.rev_old.notna()).groupby(y(F)).mean().round(3)}).to_string())

def signals(D, cols, raw, el):
    """score matrices per setup (nan = no signal), on the filing day (or the next trading day)."""
    I, F = load(cols); T, N = raw.shape; ix = {s: i for i, s in enumerate(cols)}; days = pd.to_datetime(D)
    at = lambda d: np.searchsorted(days, d.to_numpy(), "left")
    new = lambda: np.full((T, N), np.nan); Z = {k: new() for k in ("I1", "I2", "I3", "F1", "F2")}
    def put(k, t, j, v): Z[k][t, j] = np.fmax(Z[k][t, j], v)
    I = I[I.t.notna()].copy(); I["d"] = at(I.filed); I["j"] = I.t.map(ix); I = I[I.d < T]; r = raw[I.d, I.j]; I = I[(I.px / r).between(.5, 1.5)]
    for j, g in I.sort_values("filed").groupby("j"):
        f = g.filed.to_numpy(); v = g.val.to_numpy(); w = g.who.to_numpy(); d = g.d.to_numpy(); top = g.top.to_numpy()
        for i in range(len(g)):
            m = (f <= f[i]) & (f > f[i] - np.timedelta64(30, "D")); tot = v[m].sum()
            if len(set(w[m])) >= 3: put("I1", d[i], j, tot)
            if tot >= 1e6: put("I3", d[i], j, tot)
        k = g[g.top].groupby(["d", "who"]).val.sum()
        for (dd, _), x in k.items():
            if x >= 1e5: put("I2", dd, j, x)
    F = F[F.t.notna()].copy(); F["d"] = at(F.filed); F["j"] = F.t.map(ix); F = F[F.d < T].sort_values(["filed", "period"]).drop_duplicates(["j", "period"])
    F["dn"] = F.ni_now - F.ni_old; F["gr"] = np.where(F.rev_old > 0, F.rev_now / F.rev_old - 1, np.nan)
    for j, g in F.groupby("j"):
        dn = g.dn.to_numpy(); gr = g.gr.to_numpy(); d = g.d.to_numpy(); ni = g.ni_now.to_numpy(); p = pd.to_datetime(g.period).to_numpy()
        for i in range(1, len(g)):
            h = dn[max(0, i - 8):i]; h = h[np.isfinite(h)]
            if len(h) >= 6 and h.std(ddof=1) > 0 and dn[i] / h.std(ddof=1) >= 2 and gr[i] > 0: put("F1", d[i], j, dn[i] / h.std(ddof=1))
            if gr[i] >= .15 and gr[i] > gr[i - 1] and (p[i] - p[i - 1]) / np.timedelta64(1, "D") < 200 and ni[i] > 0 and dn[i] > 0: put("F2", d[i], j, gr[i])
    return {k: np.where(el, v, np.nan) for k, v in Z.items()}

def holm(ps, m):
    o = np.argsort(ps); a = np.empty(len(ps)); c = 0
    for r, i in enumerate(o): c = max(c, min(1, ps[i] * (m - r))); a[i] = c
    return a

def run(final=False):
    z = np.load("px.npz"); D = z["D"]; cols = z["cols"]; O, H, L, C, V, S = (z[k] for k in "OHLCVS"); T, N = C.shape
    O = np.where(np.isnan(O), C, O); H = np.fmax(H, np.fmax(O, C)); L = np.fmin(L, np.fmin(O, C)); ix = {s: i for i, s in enumerate(cols)}; spy = ix["SPY"]
    stock = np.ones(N, bool); stock[[ix[s] for s in ("SPY", "QQQ", "IWM") if s in ix]] = False
    f = np.where((S > 0) & np.isfinite(S), S, 1.); fut = np.ones_like(f); fut[:-1] = np.cumprod(f[::-1], 0)[::-1][1:]; raw = C * fut
    m50, m200 = sma(C, 50), sma(C, 200); v50 = lag(sma(V, 50), 1); dv = v50 * m50; pc = lag(C, 1)
    atr = pd.DataFrame(np.fmax(H - L, np.fmax(abs(H - pc), abs(L - pc)))).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
    el = stock & (raw >= 5) & (dv >= 2e6) & np.isfinite(rmax(C, 252)) & np.isfinite(atr)
    e1 = np.vstack([np.zeros((1, N), bool), el[:-1]]); avg = lambda x: np.nan_to_num(np.nanmean(np.where(e1, np.clip(x, -.5, .5), np.nan), axis=1))
    acc, aoc, aon = avg(C / pc - 1), avg(C / O - 1), avg(O / pc - 1); cum = np.cumprod(1 + acc)
    Z = signals(D, cols, raw, el); Z["F3"] = np.where((C > m50) & (C > m200), Z["F1"], np.nan)
    y0, cut = (int(np.searchsorted(D, x)) for x in ("2016-01-01", "2023-01-01")); out = []; say = lambda *a: (print(*a, flush=True), out.append(" ".join(map(str, a))))
    m5 = np.zeros(T)
    def sim(nm, ex, a, b, liquid=False):
        cap = 60 if ex == "B" else 120; g = Z[nm]; busy = np.full(N, -1); R = []
        for t in range(a, min(b, T - 1)):
            J = np.nonzero(np.isfinite(g[t]) & (busy <= t) & np.isfinite(O[t + 1]) & (dv[t] >= (10e6 if liquid else 0)))[0]
            for j in J[np.argsort(-g[t, J], kind="stable")][:6]:
                i = t + 1; e = O[i, j]; A = atr[t, j]
                k, x, why, o = trade(O[:, j], H[:, j], L[:, j], C[:, j], t, e - 5 * A, np.inf, A, cap, 1 if ex == "B" else 0, m5); busy[j] = k
                s = (O[k, spy] if o else C[k, spy]) / O[i, spy] - 1; q = aoc[i] if k == i else (1 + aoc[i]) * cum[k - 1] / cum[i] * (1 + (aon[k] if o else acc[k])) - 1
                R.append((t, j, (x / e - 1) * 100, s * 100, q * 100, why, k - t, .2 if dv[t, j] >= 10e6 else .4))
        return pd.DataFrame(R, columns=["t", "j", "g", "spy", "avg", "why", "n", "cost"])
    rng = np.random.default_rng(7)
    def pv(R, x):
        qk = [D[t][:4] + str((int(D[t][5:7]) - 1) // 3) for t in R.t]; G = pd.DataFrame({"q": qk, "x": x.to_numpy()}).groupby("q").x.agg(["sum", "size"]).to_numpy()
        i = rng.integers(0, len(G), (50000, len(G))); b = G[i, 0].sum(1) / G[i, 1].sum(1); mu = x.mean(); return float((np.sum(b - mu >= mu) + 1) / 50001), np.percentile(b, [2.5, 97.5]).round(2).tolist()
    def stats(R, mult=1):
        r = R.g - R.cost * mult; W, X = r[r > 0], r[r <= 0]; b = m = 0
        for v in r: b = b + 1 if v <= 0 else 0; m = max(m, b)
        ps, ci = pv(R, r - R.spy); pa, ca = pv(R, r - R["avg"]); ye = (r - R.spy).groupby([D[t][:4] for t in R.t]).agg(["mean", "size"])
        return dict(n=len(R), stocks=int(R.j.nunique()), win=round(100 * len(W) / len(R), 1), avgwin=round(W.mean(), 2), avgloss=round(X.mean(), 2), net=round(r.mean(), 2), median=round(r.median(), 2), spy=round(R.spy.mean(), 2), avgstock=round(R["avg"].mean(), 2),
                    vs_spy=round((r - R.spy).mean(), 3), p_spy=round(ps, 5), ci_spy=ci, vs_avg=round((r - R["avg"]).mean(), 3), p_avg=round(pa, 5), ci_avg=ca, days=round(R.n.mean(), 1), streak=m, best=round(r.max(), 1), worst=round(r.min(), 1),
                    years={k: [round(v["mean"], 2), int(v["size"])] for k, v in ye.iterrows()}, why=R.why.map({0: "stop", 1: "target", 2: "time", 3: "open"}).value_counts(normalize=True).round(2).to_dict())
    if final:
        old = stats(sim("I1", "H", y0, cut - 121)); say("check, 2016-2022 again:", old["n"], old["net"], old["spy"])
        R = sim("I1", "H", cut, T - 121); s = stats(R); r = R.g - R.cost; s["p_zero"], s["ci_zero"] = pv(R, r)
        s["own_years"] = {k: dict(n=int(len(v)), win=round(100 * float((v > 0).mean()), 1), net=round(float(v.mean()), 2)) for k, v in r.groupby([D[t][:4] for t in R.t])}
        s["spy_years"] = {k: round(float(v), 2) for k, v in R.spy.groupby([D[t][:4] for t in R.t]).mean().items()}
        s["first"], s["last"] = D[R.t.min()], D[R.t.max()]; s["vs_spy_double_cost"] = round(float((R.g - 2 * R.cost - R.spy).mean()), 3); M = sim("I1", "H", cut, T - 121, True); s["liquid_only"] = {k: v for k, v in stats(M).items() if k in ("n", "win", "net", "spy", "vs_spy", "p_spy")}
        base = {}
        for j in R.j.unique():
            b = [t for t in range(cut, T - 121, 5) if el[t, j] and np.isfinite(O[t + 1, j])]
            x = [(trade(O[:, j], H[:, j], L[:, j], C[:, j], t, O[t + 1, j] - 5 * atr[t, j], np.inf, atr[t, j], 120, 0, m5)[1] / O[t + 1, j] - 1) * 100 for t in b]
            if x: base[j] = float(np.mean(x))
        q = R.j.map(base); ok = q.notna(); d = (R.g - q)[ok]; pb, cb = pv(R[ok], d); s["same_stock_ordinary_day"] = dict(trades=int(ok.sum()), avg=round(float((q - R.cost)[ok].mean()), 2), diff=round(float(d.mean()), 2), p=round(pb, 4), ci=cb)
        s["marks"] = {"1 trades": len(R) >= 200, "2 above zero": s["net"] > 0 and s["p_zero"] < .05, "3 years": sum(v["net"] > 0 for v in s["own_years"].values()) >= 3, "4 above S&P": s["vs_spy"] > 0 and s["p_spy"] < .05,
                      "5 above average stock": s["vs_avg"] > 0, "6 double cost": s["vs_spy_double_cost"] > 0, "7 liquid only": s["liquid_only"]["vs_spy"] > 0}
        s["marks"] = {k: bool(v) for k, v in s["marks"].items()}; s["pass"] = all(s["marks"].values())
        for k, v in s.items(): say(k, json.dumps(v))
        json.dump(s, open("research/insiders-final.json", "w"), indent=1); open("research/insiders-final.txt", "w").write("\n".join(out) + "\n"); return
    tests = [(s, x) for s in ("I1", "I2", "I3", "F1", "F2", "F3") for x in "BH"]; res = {"stage1": {}, "stage2": {}}; rows = []
    say("prices", D[0], D[-1], "tradable per day:", {y: int(el[min(np.searchsorted(D, y + "-06-01"), T - 1)].sum()) for y in ("2016", "2019", "2022")}); say("STAGE 1 (2016-2022)")
    for nm, ex in tests:
        R = sim(nm, ex, y0, cut - (61 if ex == "B" else 121)); s = stats(R) if len(R) > 20 else dict(n=len(R), p_spy=1., p_avg=1., vs_spy=0, vs_avg=0, years={}); rows.append(s)
    for (nm, ex), s, h in zip(tests, rows, holm([s["p_spy"] for s in rows], 43)):
        s["holm43"] = round(float(h), 4); s["yrs_ahead"] = int(sum(v[0] > 0 for v in s["years"].values()))
        s["pass"] = bool(s["n"] >= 300 and s["vs_spy"] > 0 and h < .05 and s["vs_avg"] > 0 and s["p_avg"] < .05 and s["yrs_ahead"] >= 5); res["stage1"][nm + "-" + ex] = s; say(nm + "-" + ex, json.dumps(s))
    go = [t for t, s in zip(tests, rows) if s["pass"]]; say("passed stage 1:", go or "none")
    if go:
        say("STAGE 2 (from 2023), only for the above"); L2 = []
        for nm, ex in go:
            R = sim(nm, ex, cut, T); s = stats(R); s["vs_spy_double_cost"] = round(float((R.g - 2 * R.cost - R.spy).mean()), 3); M = sim(nm, ex, cut, T, True); s["liquid_only"] = stats(M) if len(M) > 20 else {"n": len(M), "vs_spy": 0}; L2.append(s)
        for (nm, ex), s, h in zip(go, L2, holm([s["p_spy"] for s in L2], len(go))):
            s["holm"] = round(float(h), 4); s["pass"] = bool(s["net"] > 0 and s["vs_spy"] > 0 and h < .05 and s["vs_avg"] > 0 and s["vs_spy_double_cost"] > 0 and s["liquid_only"]["vs_spy"] > 0); res["stage2"][nm + "-" + ex] = s; say(nm + "-" + ex, json.dumps(s))
        say("passed both stages:", [t for t, s in zip(go, L2) if s["pass"]] or "none")
    json.dump(res, open("research/events-results.json", "w"), indent=1); open("research/events-results.txt", "w").write("\n".join(out) + "\n")

if __name__ == "__main__":
    {"fetch": fetch, "cover": cover, "run": run, "final": lambda: run(True)}[sys.argv[1]]()
