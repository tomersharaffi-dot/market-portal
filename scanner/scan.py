"""Nightly US market scan: moving averages, momentum, opportunity buckets.
Free data only: Nasdaq public screener/earnings endpoints + Yahoo Finance via yfinance.
Writes data/scan.json (top picks) and data/all.json (lookup for every scanned stock)."""
import json, math, os, time, datetime as dt, sys
import requests, pandas as pd, numpy as np, yfinance as yf

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}

def num(s):
    try:
        return float(str(s).replace("$", "").replace(",", "").replace("%", "").strip())
    except Exception:
        return None

def last_all():
    """The previous scan's list, used when Nasdaq's site does not answer (it times out from time to time)."""
    try:
        j = json.load(open("data/all.json"))
        return {s: dict(zip(j["cols"], r)) for s, r in j["d"].items()}
    except Exception:
        return {}

def universe():
    rows = None
    for i in range(3):
        try:
            r = requests.get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=25&offset=0&download=true", headers=UA, timeout=90)
            r.raise_for_status()
            rows = r.json()["data"]["rows"]
            break
        except Exception as e:
            print("universe try", i + 1, e, file=sys.stderr)
            time.sleep(20)
    if rows is None:
        old = last_all()
        print("universe: Nasdaq did not answer, using the previous list of", len(old), file=sys.stderr)
        return {s: {"name": o.get("name") or "", "mcap": (o.get("mcapB") or 0) * 1e9, "sector": o.get("sector") or "", "industry": "", "country": ""}
                for s, o in old.items()}
    out = {}
    for x in rows:
        sym = x["symbol"].strip().upper()
        if not sym or "^" in sym or "/" in sym or " " in sym:
            continue
        price, mcap = num(x.get("lastsale")), num(x.get("marketCap"))
        if not price or price < 1 or not mcap or mcap < 100e6:
            continue
        out[sym] = {"name": x.get("name", "").replace(" Common Stock", "").replace(" Class A", "")[:60],
                    "mcap": mcap, "sector": x.get("sector") or "", "industry": x.get("industry") or "",
                    "country": x.get("country") or ""}
    return out

EHR = {}  # symbol -> "pre" (before the open) / "post" (after the close), from Nasdaq's "time" field

def earnings(days=14):
    res, today = {}, dt.date.today()
    for i in range(days + 1):
        d = today + dt.timedelta(days=i)
        if d.weekday() > 4:
            continue
        try:
            j = requests.get(f"https://api.nasdaq.com/api/calendar/earnings?date={d.isoformat()}", headers=UA, timeout=30).json()
            for row in (j.get("data") or {}).get("rows") or []:
                sym = row["symbol"].upper()
                if sym not in res:
                    res[sym] = d.isoformat()
                    t = (row.get("time") or "").lower()
                    EHR[sym] = "pre" if "pre-market" in t else "post" if "after-hours" in t else ""
        except Exception as e:
            print("earnings", d, e, file=sys.stderr)
        time.sleep(0.5)
    if not res:  # Nasdaq did not answer: keep the dates we already had that are still ahead
        today_s = today.isoformat()
        for sym, o in last_all().items():
            if isinstance(o.get("earn"), str) and o["earn"] >= today_s:
                res[sym] = o["earn"]
        try:
            for b in json.load(open("data/scan.json")).get("buckets", []):
                for x in b.get("items", []):
                    if x.get("eh"):
                        EHR[x["s"]] = x["eh"]
        except Exception:
            pass
        print("earnings: using", len(res), "saved dates", file=sys.stderr)
    return res

def history(syms):
    start = (dt.date.today() - dt.timedelta(days=640)).isoformat()  # ~440 trading days, enough to draw MA 200 for 9 months
    frames = {}
    for i in range(0, len(syms), 200):
        chunk = syms[i:i + 200]
        for attempt in range(3):
            try:
                df = yf.download([s.replace(".", "-") for s in chunk], start=start, auto_adjust=True, group_by="ticker",
                                 threads=True, progress=False)
                break
            except Exception as e:
                print("retry", i, e, file=sys.stderr); time.sleep(20)
        else:
            continue
        for s in chunk:
            k = s.replace(".", "-")
            try:
                sub = df[k] if isinstance(df.columns, pd.MultiIndex) else df
                sub = sub.dropna(subset=["Close"])
                if len(sub) >= 20:  # 21/12: new listings (e.g. IPOs) join after one trading month; long averages stay empty until they have the days
                    frames[s] = sub
            except Exception:
                pass
        print(f"history {i + len(chunk)}/{len(syms)} ok={len(frames)}", file=sys.stderr)
        time.sleep(2)
    return frames

def history_idx():
    start = (dt.date.today() - dt.timedelta(days=420)).isoformat()
    df = yf.download(["SPY", "QQQ", "IWM"], start=start, auto_adjust=True, group_by="ticker", progress=False)
    return {t: df[t].dropna(subset=["Close"]) for t in ("SPY", "QQQ", "IWM")}

def fill_gaps(frames):
    """Yahoo sometimes leaves out yesterday's daily bar during the session (23/12/2026: the daily change of 3,356 stocks was wrong).
    data/prev.json keeps the closes of the last few sessions, and a missing day is put back from it."""
    try:
        prev = json.load(open("data/prev.json"))
    except Exception:
        return
    n = 0
    for s, f in frames.items():
        have, last = {d.date().isoformat() for d in f.index}, f.index[-1].date().isoformat()
        miss = [d for d in sorted(prev) if d < last and d not in have and prev[d].get(s)]
        if not miss: continue
        add = pd.DataFrame(index=pd.DatetimeIndex(miss, tz=f.index.tz), columns=f.columns, dtype="float64")
        for col in ("Open", "High", "Low", "Close"):
            if col in add: add[col] = [prev[d][s] for d in miss]
        frames[s] = pd.concat([f, add]).sort_index(); n += 1
    if n: print(f"put back a missing day for {n} stocks", file=sys.stderr)

def save_closes(frames, least=100):
    """After the close, remember today's closes for fill_gaps (last 5 sessions)."""
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    if now.hour < 21: return
    px = {s: round(float(f["Close"].iloc[-1]), 4) for s, f in frames.items() if f.index[-1].date().isoformat() == today}
    if len(px) < least: return  # no session today
    try:
        prev = json.load(open("data/prev.json"))
    except Exception:
        prev = {}
    prev[today] = {**prev.get(today, {}), **px}
    json.dump({d: prev[d] for d in sorted(prev)[-5:]}, open("data/prev.json", "w"), separators=(",", ":"))

def r2(x, n=2):
    return None if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else round(float(x), n)

def levels(df, p):
    """Support/resistance from swing lows/highs of the last year, grouped when within 2.5%."""
    d = df.iloc[-252:]
    L = d["Low"] if "Low" in d and d["Low"].notna().all() else d["Close"]
    H = d["High"] if "High" in d and d["High"].notna().all() else d["Close"]
    w, n, piv = 5, len(d), []
    for i in range(w, n - w):
        if L.iloc[i] == L.iloc[i - w:i + w + 1].min(): piv.append(float(L.iloc[i]))
        if H.iloc[i] == H.iloc[i - w:i + w + 1].max(): piv.append(float(H.iloc[i]))
    piv.append(float(L.min())); piv.append(float(H.max()))
    piv.sort(); cl = []
    for x in piv:
        if cl and x <= cl[-1][0] * 1.025: cl[-1][1].append(x); cl[-1][0] = sum(cl[-1][1]) / len(cl[-1][1])
        else: cl.append([x, [x]])
    lv = [(c[0], len(c[1])) for c in cl]
    sup = sorted([x for x in lv if x[0] < p * 0.995], key=lambda x: -x[0])[:3]
    res = sorted([x for x in lv if x[0] > p * 1.005], key=lambda x: x[0])[:3]
    f = lambda a: [[round(x, 2), t] for x, t in a]
    return f(sup), f(res)

def metrics(df):
    c, v = df["Close"], df["Volume"]
    p = c.iloc[-1]
    ma = {n: (c.rolling(n).mean().iloc[-1] if len(c) >= n else None) for n in (50, 100, 150, 200)}
    ma200_prev = c.rolling(200).mean().iloc[-21] if len(c) >= 221 else None
    # short averages for entry timing (21/12): 10 and 20 days, and the 20-day average 5 days ago (is it rising?)
    ma10, ma20 = c.iloc[-10:].mean(), c.iloc[-20:].mean()
    ma20p = c.iloc[-25:-5].mean() if len(c) >= 25 else None
    def ret(n):
        return (p / c.iloc[-n - 1] - 1) * 100 if len(c) > n else None
    hi, lo = c.iloc[-252:].max(), c.iloc[-252:].min()
    avgv = v.iloc[-51:-1].mean()
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rsi = 100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]) if dn.iloc[-1] else 100.0
    last = d.iloc[-50:]; vv = v.iloc[-50:]
    upv, dnv = vv[last > 0].sum(), vv[last < 0].sum()
    ud = upv / dnv if dnv else None
    sup, res = levels(df, float(p))
    return {"sup": sup, "res": res, "p": p, "chg": (p / c.iloc[-2] - 1) * 100, "ma50": ma[50], "ma100": ma[100], "ma150": ma[150], "ma200": ma[200],
            "ma10": ma10, "ma20": ma20, "ma20p": ma20p, "ma200up": (ma[200] is not None and ma200_prev is not None and ma[200] > ma200_prev),
            "hi": hi, "lo": lo, "hid": str(c.iloc[-252:].idxmax().date()), "lod": str(c.iloc[-252:].idxmin().date()), "offhi": (p / hi - 1) * 100, "uplo": (p / lo - 1) * 100,
            "r1m": ret(21), "r3m": ret(63), "r6m": ret(126), "r12m": ret(250),
            "vr": (v.iloc[-1] / avgv) if avgv else None, "rsi": rsi, "ud": ud, "vol": v.iloc[-1], "avgv": avgv, "dvol": avgv * c.iloc[-50:].mean() if avgv else None}

def momentum(m):
    p, a50, a150, a200 = m["p"], m["ma50"], m["ma150"], m["ma200"]
    if None in (a50, a150, a200):
        if a50 is None:
            return 0, "אין מספיק היסטוריה"
        return (1, "חיובי") if p > a50 else (-1, "שלילי")
    if p > a50 > a150 > a200 and m["ma200up"]:
        return 2, "חיובי חזק"
    if p > a50 and p > a200:
        return 1, "חיובי"
    if p < a50 < a150 < a200:
        return -2, "שלילי חזק"
    if p < a50 and p < a200:
        return -1, "שלילי"
    return 0, "מעורב"

def risk(m, mcap):
    if m["p"] < 5 or mcap < 300e6 or (m["dvol"] or 0) < 2e6:
        return 3, "סיכון גבוה"
    if mcap < 2e9 or (m["dvol"] or 0) < 20e6:
        return 2, "סיכון בינוני"
    return 1, "סיכון רגיל"

def main():
    uni = universe()
    print("universe", len(uni), file=sys.stderr)
    ern = earnings()
    hist = history(sorted(uni))
    fill_gaps(hist); save_closes(hist)
    # price history for the stock-page chart (price + 4 moving averages, drawn in the browser).
    # Written to hist/, which live.sh force-pushes to the orphan branch "hist" so main never grows.
    os.makedirs("hist/h", exist_ok=True)
    for s_, df_ in hist.items():
        try:
            c_ = df_["Close"].dropna().tail(400)
            json.dump({"t": str(c_.index[-1].date()), "f": str(c_.index[0].date()), "c": [round(float(x), 2) for x in c_]},
                      open(f"hist/h/{s_}.json", "w"), separators=(",", ":"))
        except Exception:
            pass
    rows = []
    for s, df in hist.items():
        try:
            m = metrics(df)
        except Exception:
            continue
        u = uni[s]
        mk, ml = momentum(m)
        rk, rl = risk(m, u["mcap"])
        rows.append({"s": s, **u, **m, "mom": mk, "momL": ml, "risk": rk, "riskL": rl, "earn": ern.get(s) or ""})
    df = pd.DataFrame(rows)
    # business quality from the fundamentals cache: growing, and profitable or cash-generating
    def fq(sym):
        try:
            f = json.load(open(f"data/f/{sym}.json"))
        except Exception:
            return False
        g, m, fcf = f.get("revenueGrowth"), f.get("profitMargins"), f.get("freeCashflow")
        return bool(g is not None and g > 0 and ((m is not None and m > 0) or (fcf is not None and fcf > 0)))
    df["fq"] = df["s"].map(fq)
    w = (0.4 * df["r3m"].fillna(0) + 0.2 * df["r6m"].fillna(0) + 0.4 * df["r12m"].fillna(df["r6m"]).fillna(0))
    df["rs"] = (w.rank(pct=True) * 99).round().astype(int)

    def reasons(x):
        out = []
        if x["mom"] == 2: out.append("מעל כל הממוצעים, והממוצעים בסדר עולה")
        elif x["mom"] == 1: out.append("מעל ממוצע 50 וממוצע 200")
        if x["offhi"] > -1: out.append("בשיא שנתי")
        elif x["offhi"] > -15: out.append(f"{abs(x['offhi']):.0f}% מתחת לשיא השנתי")
        out.append(f"חזקה מ- {x['rs']}% מהמניות בשנה האחרונה")
        if x["vr"] and x["vr"] >= 1.5: out.append(f"נפח מסחר פי {x['vr']:.1f} מהרגיל")
        if x["ud"] and x["ud"] >= 1.3: out.append("לחץ קנייה: יותר נפח בימי עלייה")
        if x["rsi"] >= 75: out.append(f"RSI {x['rsi']:.0f}: מחוממת, עדיף לא לרדוף")
        if x["earn"]: out.append(f"דוחות ב- {x['earn'][8:10]}/{x['earn'][5:7]}/{x['earn'][:4]}")
        return out

    def pick(q, sort, n):
        sub = df.query(q, engine="python").sort_values(sort, ascending=False).head(n)
        return [card(x) for _, x in sub.iterrows()]

    def card(x):
        return {"s": x["s"], "name": x["name"], "sector": x["sector"], "p": r2(x["p"]), "chg": r2(x["chg"], 1),
                "mcap": r2(x["mcap"] / 1e9, 2), "ma50": r2(x["ma50"]), "ma100": r2(x["ma100"]), "ma150": r2(x["ma150"]),
                "ma200": r2(x["ma200"]), "offhi": r2(x["offhi"], 1), "r3m": r2(x["r3m"], 0), "r12m": r2(x["r12m"], 0),
                "vr": r2(x["vr"], 1), "rsi": r2(x["rsi"], 0), "ud": r2(x["ud"], 2), "hi": r2(x["hi"]), "lo": r2(x["lo"]), "rs": int(x["rs"]), "mom": int(x["mom"]), "momL": x["momL"], "risk": int(x["risk"]),
                "riskL": x["riskL"], "earn": x["earn"] or None, "eh": EHR.get(x["s"], "") if x["earn"] else "", "why": reasons(x)}

    buckets = [
        {"id": "quality", "title": "מומנטום חזק ואיכותי",
         "desc": "חברות גדולות ונזילות במגמת עלייה ברורה: מעל כל הממוצעים, עד 15% מהשיא, וחזקות מ- 80% מהשוק. העסק עצמו צומח ומרוויח.",
         "items": pick("mom == 2 and p >= 10 and mcap >= 2e9 and offhi >= -15 and rs >= 80 and fq", "rs", 40)},
        {"id": "breakout", "title": "לפני פריצה",
         "desc": "צמודות לשיא השנתי (עד 3%) עם נפח מסחר של פי 1.5 ומעלה מהרגיל. לעיתים זה הרגע שבו מניה יוצאת לדרך.",
         "items": pick("mom >= 1 and offhi >= -3 and vr >= 1.5 and p >= 5 and mcap >= 300e6 and dvol >= 5e6", "vr", 25)},
        {"id": "catalyst", "title": "זרז קרוב: דוחות בשבועיים הקרובים",
         "desc": "מומנטום חיובי ודוח רבעוני בקרוב. דוח טוב יכול להאיץ, דוח רע יכול להפיל. סיכון אירוע.",
         "items": pick("mom >= 1 and rs >= 70 and mcap >= 1e9 and earn != ''", "rs", 25)},
        {"id": "spec", "title": "ספקולטיבי: סיכון גבוה",
         "desc": "מניות קטנות או זולות עם תנועה חזקה ונפח חריג. כאן נמצאות גם מניות 'פאמפ'. לבדוק דגלים אדומים לפני הכול, ולא לשים כסף שכואב להפסיד.",
         "items": pick("risk == 3 and mom >= 1 and vr >= 2 and dvol >= 1e6", "vr", 15)},
    ]
    market = []
    try:
        ih = history_idx()
        fill_gaps(ih); save_closes(ih, 1)
        for t, label in (("SPY", "S&P 500"), ("QQQ", "נאסד\"ק 100"), ("IWM", "ראסל 2000 (חברות קטנות)")):
            if t in ih:
                m = metrics(ih[t]); mk, ml = momentum(m)
                market.append({"s": t, "label": label, "p": r2(m["p"]), "chg": r2(m["chg"], 2), "mom": mk, "momL": "מומנטום " + ml})
    except Exception as e:
        print("market", e, file=sys.stderr)
    vix = None  # the "fear index", for the glossary example: last close, a month ago, and the year's high and low
    try:
        v = yf.download("^VIX", period="1y", auto_adjust=True, progress=False)["Close"].dropna()
        v = v.iloc[:, 0] if hasattr(v, "columns") else v
        vix = {"p": r2(float(v.iloc[-1])), "d": str(v.index[-1].date()), "m1": r2(float(v.iloc[-22])), "hi": r2(float(v.max())), "hid": str(v.idxmax().date()), "lo": r2(float(v.min())), "lod": str(v.idxmin().date())}
    except Exception as e:
        print("vix", e, file=sys.stderr)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    breadth = {"n": int(len(df)), "pos": int((df["mom"] >= 1).sum()), "neg": int((df["mom"] <= -1).sum()),
               "above200": int((df["p"] > df["ma200"]).sum()), "with200": int(df["ma200"].notna().sum())}
    json.dump({"updated": now, "breadth": breadth, "market": market, "vix": vix, "buckets": buckets}, open("data/scan.json", "w"), ensure_ascii=False, separators=(",", ":"))
    lookup = {x["s"]: [x["name"], r2(x["p"]), r2(x["ma50"]), r2(x["ma100"]), r2(x["ma150"]), r2(x["ma200"]), int(x["mom"]),
                       int(x["rs"]), r2(x["offhi"], 1), int(x["risk"]), r2(x["mcap"] / 1e9, 2), x["earn"] or None, r2(x["rsi"], 0), r2(x["vr"], 1), r2(x["ud"], 2), r2(x["hi"]), r2(x["lo"]), r2(x["chg"], 1), x["sector"], x["hid"], x["lod"], x["sup"], x["res"], r2(x["ma10"]), r2(x["ma20"]), r2(x["ma20p"])] for _, x in df.iterrows()}
    json.dump({"updated": now, "cols": ["name", "p", "ma50", "ma100", "ma150", "ma200", "mom", "rs", "offhi", "risk", "mcapB", "earn", "rsi", "vr", "ud", "hi", "lo", "chg", "sector", "hid", "lod", "sup", "res", "ma10", "ma20", "ma20p"],
               "d": lookup}, open("data/all.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("done", breadth, [len(b["items"]) for b in buckets], file=sys.stderr)

if __name__ == "__main__":
    main()
