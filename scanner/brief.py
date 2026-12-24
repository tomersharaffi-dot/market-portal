# Numbers for the daily pre-market brief ("פתיחת היום"). Runs in GitHub Actions (Yahoo and FINRA are reachable there).
# Writes data/pre.json: world markets, pre-market moves of radar stocks, and off-exchange volume flags.
# Radar = every stock in the scanner's opportunity buckets + tickers in darkpool/data.json calls.
import json, datetime as dt, io, sys, time
import requests, yfinance as yf

UA = {"User-Agent": "market-portal-brief/1.0"}
now = dt.datetime.now(dt.timezone.utc)

def radar():
    s = json.load(open("data/scan.json"))
    r = []
    for b in s.get("buckets", []):
        for i in b.get("items", []):
            if i["s"] not in r: r.append(i["s"])
    try:
        for c in json.load(open("darkpool/data.json")).get("calls", []):
            t = c.get("t")
            if t and t.isalpha() and t not in r: r.append(t)
    except Exception as e: print("darkpool read failed", e)
    return r

WORLD = [("ES=F","S&P 500 לפני הפתיחה"),("NQ=F","נאסד\"ק 100 לפני הפתיחה"),("YM=F","דאו ג'ונס לפני הפתיחה"),("RTY=F","ראסל 2000 לפני הפתיחה"),
         ("^N225","ניקיי (יפן)"),("^KS11","קוספי (קוריאה)"),("^HSI","האנג סנג (הונג קונג)"),("^TWII","טייוואן"),
         ("^GDAXI","DAX (גרמניה)"),("^FTSE","FTSE (בריטניה)"),("^STOXX50E","יורו סטוקס 50"),
         ("^VIX","VIX (מדד הפחד)"),("^TNX","תשואת אג\"ח 10 שנים"),("DX-Y.NYB","מדד הדולר"),
         ("CL=F","נפט WTI"),("GC=F","זהב"),("BTC-USD","ביטקוין")]

def world():
    out = []
    for sym, label in WORLD:
        try:
            h = yf.Ticker(sym).history(period="7d", interval="1d", prepost=True)
            h = h.dropna(subset=["Close"])
            if len(h) < 2: continue
            fi = yf.Ticker(sym).fast_info
            last = float(fi.get("lastPrice") or h["Close"].iloc[-1]); prev = float(fi.get("previousClose") or h["Close"].iloc[-2])
            out.append({"s": sym, "l": label, "p": round(last, 2), "pc": round(prev, 2), "chg": round((last/prev-1)*100, 2)})
        except Exception as e: print("world", sym, e)
    return out

def premarket(syms):
    out = []
    for s in syms:
        try:
            i = yf.Ticker(s).info
            pm, pc = i.get("preMarketPrice"), i.get("regularMarketPrice") or i.get("previousClose")
            if pm and pc: out.append({"s": s, "pm": round(pm, 2), "pc": round(pc, 2), "chg": round((pm/pc-1)*100, 2)})
        except Exception as e: print("pm", s, e)
        time.sleep(0.3)
    out.sort(key=lambda x: -abs(x["chg"]))
    return out

def finra_days(n=21):
    days, d = {}, now.date()
    tries = 0
    while len(days) < n and tries < 40:
        d -= dt.timedelta(days=1); tries += 1
        if d.weekday() > 4: continue
        u = f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d:%Y%m%d}.txt"
        try:
            r = requests.get(u, headers=UA, timeout=30)
            if r.status_code != 200: continue
            m = {}
            for line in r.text.splitlines()[1:]:
                p = line.split("|")
                if len(p) >= 5 and p[4].replace(".", "").isdigit(): m[p[1]] = float(p[4])
            if m: days[d.isoformat()] = m
        except Exception as e: print("finra", d, e)
    return days  # newest first

def offex(syms):
    fd = finra_days()
    if len(fd) < 6: return {"ok": False, "why": "FINRA files missing", "flags": []}
    dates = sorted(fd)  # oldest..newest
    last = dates[-1]
    flags, seen = [], []
    for s in syms:
        try:
            h = yf.Ticker(s).history(start=dates[0], end=(dt.date.fromisoformat(last)+dt.timedelta(days=1)).isoformat(), interval="1d")
            vol = {str(ix.date()): float(v) for ix, v in h["Volume"].items() if v > 0}
            rows = [(d, fd[d].get(s), vol.get(d)) for d in dates if fd[d].get(s) and vol.get(d)]
            if len(rows) < 6 or rows[-1][0] != last: continue
            share = [min(o/v, 1.0)*100 for _, o, v in rows]
            vols = [v for _, _, v in rows]
            base_s = sum(share[:-1])/len(share[:-1]); base_v = sum(vols[:-1])/len(vols[:-1])
            rec = {"s": s, "d": last, "sh": round(share[-1], 1), "avg": round(base_s, 1), "v": int(vols[-1]), "avgv": int(base_v), "x": round(vols[-1]/base_v, 2), "n": len(rows)-1}
            seen.append(rec)
            if share[-1] >= base_s + 15 and vols[-1] >= 1.5*base_v: flags.append(rec)
        except Exception as e: print("offex", s, e)
    flags.sort(key=lambda r: -(r["sh"]-r["avg"]))
    return {"ok": True, "day": last, "checked": len(seen), "flags": flags, "rule": "off-exchange share >= own 20d avg + 15 pts AND volume >= 1.5x 20d avg"}

if __name__ == "__main__":
    R = radar()
    out = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "radar": R, "world": world(), "pre": premarket(R), "offex": offex(R)}
    json.dump(out, open("data/pre.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print("radar", len(R), "world", len(out["world"]), "pre", len(out["pre"]), "offex flags", len(out["offex"].get("flags", [])))
