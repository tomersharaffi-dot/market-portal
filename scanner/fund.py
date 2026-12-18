"""Fundamentals cache for the portal's beginner stock page.
Refreshes the picks every run and rotates through the rest of the liquid universe, oldest first.
Free sources only: Yahoo Finance (yfinance) + Google's public translate endpoint for a Hebrew blurb."""
import json, os, time, datetime as dt, sys, re
import requests, yfinance as yf

PER_RUN = int(os.environ.get("FUND_PER_RUN", "350"))
MAX_AGE_DAYS = 10
PATH = "data/fund_index.json"
DIR = "data/f"

KEYS = ["longName", "sector", "industry", "country", "website", "fullTimeEmployees", "totalRevenue", "revenueGrowth",
        "earningsGrowth", "grossMargins", "operatingMargins", "profitMargins", "trailingPE", "forwardPE",
        "priceToSalesTrailing12Months", "totalCash", "totalDebt", "freeCashflow", "sharesOutstanding",
        "heldPercentInsiders", "heldPercentInstitutions", "shortPercentOfFloat", "recommendationKey",
        "targetMeanPrice", "numberOfAnalystOpinions", "netIncomeToCommon", "mostRecentQuarter", "dividendYield",
        "trailingEps", "forwardEps", "currentPrice", "financialCurrency", "averageVolume", "floatShares"]

def he(text):
    if not text:
        return ""
    sents = re.split(r"(?<=[.!?])\s+", text)
    short = ""
    for s in sents:
        if len(short) + len(s) > 420:
            break
        short += s + " "
    short = short.strip() or text[:420]
    try:
        r = requests.get("https://translate.googleapis.com/translate_a/single",
                         params={"client": "gtx", "sl": "en", "tl": "iw", "dt": "t", "q": short}, timeout=20)
        return "".join(p[0] for p in r.json()[0] if p and p[0]).strip()
    except Exception as e:
        print("translate", e, file=sys.stderr)
        return ""

def clean(v):
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        return round(v, 4)
    return v

def firms(t):
    """Latest rating per brokerage in the last 12 months: firm name, grade, action, date, price target."""
    try:
        df = t.upgrades_downgrades
    except Exception as e:
        print("ud", e, file=sys.stderr)
        return None
    if df is None or len(df) == 0:
        return []
    out, seen = [], set()
    cut = dt.datetime.now() - dt.timedelta(days=365)
    try:
        df = df.sort_index(ascending=False)
    except Exception:
        pass
    for idx, row in df.iterrows():
        try:
            d = idx.to_pydatetime().replace(tzinfo=None)
        except Exception:
            continue
        if d < cut:
            break
        firm = str(row.get("Firm") or "").strip()
        if not firm or firm in seen:
            continue
        seen.add(firm)
        pt = clean(row.get("currentPriceTarget")) if "currentPriceTarget" in row else None
        out.append({"f": firm, "g": str(row.get("ToGrade") or ""), "fr": str(row.get("FromGrade") or ""),
                    "a": str(row.get("Action") or ""), "d": d.date().isoformat(),
                    "pt": pt if isinstance(pt, (int, float)) and pt > 0 else None})
        if len(out) >= 15:
            break
    return out

def shares_history(t):
    """Red flags on the stock page: splits in the last year (a ratio below 1 is a reverse split),
    and the share count a year ago vs now (more shares = the company sold new ones, dilution)."""
    cut = dt.datetime.now() - dt.timedelta(days=365)
    sp, sh = [], None
    try:
        for d, r in t.splits.items():
            d0 = d.tz_localize(None) if getattr(d, "tzinfo", None) else d
            if d0 >= cut:
                sp.append([str(d0.date()), round(float(r), 4)])
    except Exception as e:
        print("splits", e, file=sys.stderr)
    try:
        x = t.get_shares_full(start=(dt.date.today() - dt.timedelta(days=400)).isoformat())
        if x is not None and len(x):
            x = x[~x.index.duplicated(keep="last")].sort_index()
            idx = [i.tz_localize(None) if getattr(i, "tzinfo", None) else i for i in x.index]
            old = [float(v) for i, v in zip(idx, x.values) if i <= cut]
            then = old[-1] if old else float(x.values[0])
            first = str((idx[len(old) - 1] if old else idx[0]).date())
            sh = [then, float(x.values[-1]), first, str(idx[-1].date())]
    except Exception as e:
        print("shares", e, file=sys.stderr)
    return sp, sh

def main():
    cache = {}
    if os.path.exists(PATH):
        try:
            cache = {k: {"asof": v} for k, v in json.load(open(PATH)).get("d", {}).items()}
        except Exception:
            cache = {}
    scan = json.load(open("data/scan.json"))
    allj = json.load(open("data/all.json"))
    cols = allj["cols"]
    picks = {x["s"] for b in scan["buckets"] for x in b["items"]}
    # rest of universe: stocks >= $1B, biggest first
    mi = cols.index("mcapB")
    rest = sorted((s for s, r in allj["d"].items() if (r[mi] or 0) >= 1), key=lambda s: -(allj["d"][s][mi] or 0))
    today = dt.date.today()
    def stale(s):
        c = cache.get(s)
        if not c or (today - dt.date.fromisoformat(c["asof"])).days >= MAX_AGE_DAYS:
            return True
        # files written before the price/EPS fields existed get refreshed early, so P/E can follow today's price
        try:
            j = json.load(open(os.path.join(DIR, s + ".json")))
            return "currentPrice" not in j or "ud" not in j or "sh1y" not in j
        except Exception:
            return True
    todo = [s for s in picks if stale(s)] + [s for s in rest if s not in picks and stale(s)]
    todo = list(dict.fromkeys(todo))[:PER_RUN]
    print("fund todo", len(todo), "cached", len(cache), file=sys.stderr)
    for i, s in enumerate(todo):
        try:
            tk = yf.Ticker(s.replace(".", "-"))
            info = tk.info or {}
        except Exception as e:
            print("info", s, e, file=sys.stderr)
            time.sleep(5)
            continue
        if not info.get("longName") and not info.get("shortName"):
            continue
        rec = {k: clean(info.get(k)) for k in KEYS}
        rec["longName"] = rec["longName"] or info.get("shortName")
        old = {}
        fp = f"{DIR}/{s}.json"
        if os.path.exists(fp):
            try: old = json.load(open(fp))
            except Exception: old = {}
        rec["he"] = old.get("he") or he(info.get("longBusinessSummary"))
        rec["en"] = (info.get("longBusinessSummary") or "")[:600]
        u = firms(tk)
        rec["ud"] = u if u is not None else old.get("ud", [])
        rec["splits"], rec["sh1y"] = shares_history(tk)
        for k in ("rec", "ins", "news", "fh_asof"):
            if k in old:
                rec[k] = old[k]
        rec["asof"] = today.isoformat()
        os.makedirs(DIR, exist_ok=True)
        json.dump(rec, open(fp, "w"), ensure_ascii=False, separators=(",", ":"))
        cache[s] = {"asof": rec["asof"]}
        if i % 25 == 0:
            print(f"fund {i}/{len(todo)}", file=sys.stderr)
        time.sleep(0.4)
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "d": {k: v["asof"] for k, v in cache.items()}},
              open(PATH, "w"), ensure_ascii=False, separators=(",", ":"))
    print("fund done", len(cache), file=sys.stderr)

if __name__ == "__main__":
    main()
