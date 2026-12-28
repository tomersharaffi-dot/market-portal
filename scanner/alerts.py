"""Push alerts to Tommy's phone (ntfy) for stocks on the radar.

Radar: opportunities from data/scan.json, today's picks (data/track.json), tickers that
David / Baruch / Shila discussed in Dark Pool (darkpool/data.json), 10 mega caps, SPY/QQQ.

Alert types (info only, never a recommendation):
  pre    before the open: move >= 1.5x normal daily move and >= 4%
  move   in session: move >= 2x normal daily move and >= 4% (again only when the move doubles)
  lvl    price crossed a level: portal pick stop/target, or a Dark Pool price level
  mkt    SPY or QQQ moved >= 2%
  sum    one summary after the close
  night  one message at 08:00 Israel if something moved a lot after hours
"Normal" = median absolute daily move of the last 19 sessions (one wild day can't skew it).

Modes (MODE env): loop (default), dry (print, send nothing, push nothing), test, summary, digest.
The ntfy topic lives only in the NTFY_TOPIC secret; never print it.
"""
import json, os, re, subprocess, sys, time, datetime as dt
from zoneinfo import ZoneInfo
import requests

ET, IL = ZoneInfo("America/New_York"), ZoneInfo("Asia/Jerusalem")
MODE = os.environ.get("MODE", "loop").strip() or "loop"
TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
FKEY = os.environ.get("FINNHUB_API_KEY", "").strip()
SITE = "https://tomersharaffi-dot.github.io/market-portal/"
LOG = "data/alerts.json"
MEGA = ["NVDA", "AMD", "AVGO", "MSFT", "AMZN", "GOOGL", "META", "AAPL", "TSM", "ASML"]
MKT = ["SPY", "QQQ"]
NAMES = {"NVDA": "Nvidia", "AMD": "AMD", "AVGO": "Broadcom", "MSFT": "Microsoft", "AMZN": "Amazon", "GOOGL": "Google", "GOOG": "Google", "META": "Meta", "AAPL": "Apple", "TSM": "TSMC", "ASML": "ASML"}
KEY = set()  # picks, Dark Pool tickers and mega caps go first
WHO = {"d": "דוד אריאל", "b": "ברוך אקילוב", "s": "שילה כהן"}
PER_SWEEP = 3
KINDS = ("pre", "move", "lvl", "mkt")
START = time.time()
RUN_LIMIT = 5 * 3600 + 40 * 60

def now_et(): return dt.datetime.now(ET)
def today(): return now_et().date().isoformat()
def f2(x): return f"{x:.2f}"
def arrow(p): return "▲" if p >= 0 else "▼"
def pct(p): return f"{arrow(p)} {abs(p):.2f}%"

def load(path, default):
    try: return json.load(open(path))
    except Exception: return default

# ---------- radar ----------
def radar():
    names, levels = {}, []
    scan = load("data/scan.json", {})
    for b in scan.get("buckets", []):
        for x in b.get("items", []):
            names.setdefault(x["s"], x.get("name", ""))
    tr = load("data/track.json", {}).get("days", {})
    if tr:
        d = sorted(tr)[-1]
        for p in tr[d].get("picks", []):
            s = p["s"]; names.setdefault(s, ""); KEY.add(s)
            if p.get("st"): levels.append((s, p["st"], f"הסטופ לוס בבחירות היומיות בפורטל ({f2(p['st'])}$)", "stop", -1))
            if p.get("t"): levels.append((s, p["t"], f"הטייק פרופיט בבחירות היומיות בפורטל ({f2(p['t'])}$)", "target", 1))
    dp = load("darkpool/data.json", {})
    cutoff = dt.date.today() - dt.timedelta(days=45)
    for c in dp.get("calls", []):
        if c.get("w") not in WHO or c.get("st") not in ("open", "nofill"): continue
        try:
            if dt.datetime.strptime(c["d"], "%d/%m/%Y").date() < cutoff: continue
        except Exception: pass
        s = c["t"]; names.setdefault(s, ""); KEY.add(s)
        who = WHO[c["w"]]; said = (c.get("said") or "").strip()
        sg = {"L": 1, "S": -1}.get(c.get("dir"), 0)
        nums = {}  # level -> allowed crossing direction (+1 up, -1 down, 0 any)
        if sg and c.get("kind") == "setup":  # entry toward it, stop against, targets with the trade
            if isinstance(c.get("e"), (int, float)): nums[float(c["e"])] = 0
            if isinstance(c.get("s"), (int, float)): nums[float(c["s"])] = -sg
            for v in c.get("tg") or []:
                if isinstance(v, (int, float)): nums[float(v)] = sg
        else:
            txt = re.sub(r"המחיר (אז|אז היה)[^.]*\.", "", said)
            for m in re.findall(r"(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*\$", txt):
                for v in m:
                    if v: nums.setdefault(float(v), 0)
        for v, dr in nums.items():
            levels.append((s, v, f"{who} בדארק פול: \"{said}\"", "dp", dr))
    for s in MEGA + MKT: names.setdefault(s, "")
    KEY.update(MEGA)
    return names, levels

# ---------- prices ----------
def daily(tickers):
    """prev close and median abs daily move (last 19 sessions) per ticker, from yfinance."""
    import yfinance as yf
    out = {}
    df = yf.download(tickers, period="3mo", interval="1d", group_by="ticker", progress=False, threads=True, auto_adjust=False)
    td = now_et().date()
    for s in tickers:
        try:
            c = df[s]["Close"].dropna()
            c = c[[i.date() < td for i in c.index]]
            ch = (c / c.shift(1) - 1).dropna().abs() * 100
            ch = ch.tail(19)
            if len(c) < 2 or len(ch) < 5: continue
            out[s] = {"pc": float(c.iloc[-1]), "med": float(ch.median())}
        except Exception:
            continue
    return out

def yf_last(tickers):
    """latest price incl. pre/after market (5-minute bars)."""
    import yfinance as yf
    out = {}
    df = yf.download(tickers, period="2d", interval="5m", prepost=True, group_by="ticker", progress=False, threads=True, auto_adjust=False)
    for s in tickers:
        try:
            c = df[s]["Close"].dropna()
            if len(c): out[s] = (float(c.iloc[-1]), c.index[-1].to_pydatetime())
        except Exception:
            continue
    return out

def fh_quote(s):
    if not FKEY: return None
    for _ in range(3):
        try:
            r = requests.get("https://finnhub.io/api/v1/quote", params={"symbol": s, "token": FKEY}, timeout=15)
        except Exception:
            time.sleep(3); continue
        if r.status_code == 429: time.sleep(20); continue
        if not r.ok: return None
        j = r.json(); return float(j["c"]) if j.get("c") else None
    return None

def session_prices(tickers):
    out = {}
    if FKEY:
        for s in tickers:
            p = fh_quote(s)
            if p: out[s] = p
            time.sleep(1.05)
    miss = [s for s in tickers if s not in out]
    if miss:
        try:
            for s, (p, _) in yf_last(miss).items(): out[s] = p
        except Exception as e:
            print("yf fallback failed:", type(e).__name__)
    return out

def headline(s):
    if not FKEY or s in MKT: return ""
    d1 = dt.date.today(); d0 = d1 - dt.timedelta(days=2)
    try:
        r = requests.get("https://finnhub.io/api/v1/company-news", params={"symbol": s, "from": d0.isoformat(), "to": d1.isoformat(), "token": FKEY}, timeout=15)
        if r.ok and r.json():
            nm = (NAMES.get(s) or "").split(" ")[0].strip(",.").lower()
            keys = [s.lower()] + ([nm] if len(nm) >= 3 else [])
            ok = [n for n in r.json() if any(k in (n.get("headline") or "").lower() for k in keys)]
            if ok: return max(ok, key=lambda x: x.get("datetime", 0))["headline"].strip()
    except Exception:
        pass
    return ""

# ---------- log + push ----------
def fresh_log():
    subprocess.run(["git", "fetch", "-q", "origin", "main"], check=False)
    r = subprocess.run(["git", "show", f"origin/main:{LOG}"], capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except Exception: return load(LOG, {"days": {}})

def save_log(log):
    keep = sorted(log["days"])[-30:]
    log["days"] = {d: log["days"][d] for d in keep}
    json.dump(log, open(LOG, "w"), ensure_ascii=False, separators=(",", ":"))
    if MODE == "dry": return
    subprocess.run(["git", "config", "user.name", "market-alerts-bot"])
    subprocess.run(["git", "config", "user.email", "actions@users.noreply.github.com"])
    for _ in range(4):
        subprocess.run(["git", "fetch", "-q", "origin", "main"])
        subprocess.run(["git", "reset", "-q", "--soft", "origin/main"]); subprocess.run(["git", "reset", "-q"])
        # merge: keep any entries another run pushed in the meantime
        other = fresh_log()
        for d, items in other.get("days", {}).items():
            mine = log["days"].setdefault(d, {"a": []})
            seen = {(a["k"], a["tm"]) for a in mine["a"]}
            mine["a"] = sorted(mine["a"] + [a for a in items.get("a", []) if (a["k"], a["tm"]) not in seen], key=lambda a: a["tm"])
            for f in ("sum", "night"):
                if items.get(f): mine[f] = items[f]
        json.dump(log, open(LOG, "w"), ensure_ascii=False, separators=(",", ":"))
        subprocess.run(["git", "add", LOG])
        if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0: return
        subprocess.run(["git", "commit", "-q", "-m", f"alerts {now_et():%F_%H%M}"])
        if subprocess.run(["git", "push", "-q", "origin", "HEAD:main"]).returncode == 0: return
        time.sleep(8)
    print("alert log push failed")

def send(title, body, sym=None, prio=4, tags=None):
    msg = {"topic": TOPIC, "title": title, "message": body, "priority": prio}
    if sym: msg["click"] = f"{SITE}?tvwidgetsymbol={sym}"
    else: msg["click"] = SITE
    if tags: msg["tags"] = tags
    if MODE == "dry":
        print("WOULD SEND:", title, "|", body.replace("\n", " / ")); return True
    if not TOPIC:
        print("NTFY_TOPIC secret missing, nothing sent"); return False
    for _ in range(3):
        try:
            r = requests.post("https://ntfy.sh/", data=json.dumps(msg, ensure_ascii=False).encode(), timeout=15)
            if r.ok: return True
        except Exception:
            pass
        time.sleep(5)
    print("ntfy send failed"); return False

# ---------- rules ----------
class Day:
    def __init__(self, log):
        self.log = log
        self.key = today()
        self.d = log["days"].setdefault(self.key, {"a": []})
        self.q = []
    def last(self, key):
        xs = [a for a in self.d["a"] + self.q if a["k"] == key]
        return xs[-1] if xs else None
    def add(self, key, s, title, body, p, ch, prio=4, tags=None, score=1.0):
        self.q.append({"k": key, "s": s, "t": title, "x": body, "p": round(p, 2), "c": round(ch, 2), "prio": prio, "score": score})
    def flush(self):
        """per check: the 3 strongest go out one by one, the rest in one bundled message."""
        if not self.q: return
        q = sorted(self.q, key=lambda a: -a["score"]); self.q = []
        tm = now_et().astimezone(IL).strftime("%H:%M")
        top, rest = q[:PER_SWEEP], q[PER_SWEEP:]
        for a in top:
            if send(a["t"], a["x"], a["s"], a.pop("prio")):
                a.pop("score"); a["tm"] = tm; self.d["a"].append(a)
        if rest:
            body = "\n".join(a["t"] for a in rest)
            if send("ועוד התראה אחת" if len(rest) == 1 else f"ועוד {len(rest)} התראות", body, None, 3):
                for a in rest:
                    a.pop("prio"); a.pop("score"); a["tm"] = tm; a["bundle"] = True; self.d["a"].append(a)
        save_log(self.log)

def check_moves(day, px, base, pre):
    """raw move >= max(4%, k x normal) AND beyond the market (QQQ) by >= max(2%, 1 x normal).
    Strongest first, so the cap never holds back the big one."""
    def chg(s):
        b = base.get(s); p = px.get(s)
        return (p / b["pc"] - 1) * 100 if b and p else None
    mk = chg("QQQ") or 0.0
    for s in MKT:
        c = chg(s)
        if c is not None and abs(c) >= 2 and not day.last("mkt"):
            lab = "S&P 500" if s == "SPY" else "נאסד\"ק 100"
            day.add("mkt", s, f"השוק: {lab} {pct(c)}", f"{s} ב־{f2(px[s])}$, אתמול {f2(base[s]['pc'])}$.", px[s], c, score=100)
    k = "pre" if pre else "move"
    cands = []
    for s, p in px.items():
        b = base.get(s); c = chg(s)
        if s in MKT or c is None: continue
        med = b["med"]; ex = c - mk
        if abs(c) < max(4.0, (1.5 if pre else 2.0) * med) or abs(ex) < max(2.0, med): continue
        last = day.last(f"{k}:{s}")
        if last and abs(c) < 2 * abs(last["c"]): continue
        cands.append((abs(ex) / med, s, p, c, ex, med))
    for sc, s, p, c, ex, med in sorted(cands, reverse=True):
        b = base[s]
        body = f"{f2(p)}$, אתמול {f2(b['pc'])}$.\n{'עלתה' if ex > 0 else 'ירדה'} {abs(ex):.2f}% יותר מהשוק (נאסד\"ק 100 {pct(mk)}). התנועה הרגילה שלה ביום: {med:.2f}%."
        if pre: body += "\nהמסחר נפתח ב־16:30."
        h = headline(s)
        if h: body += f"\nכותרת: {h}"
        day.add(f"{k}:{s}", s, f"{s} {pct(c)} {'לפני הפתיחה' if pre else 'תנועה חריגה'}", body, p, c, prio=5 if abs(ex) >= 3 * med else 4, score=sc + (50 if s in KEY else 0))

def watch_levels():
    """extra price levels from config/watch.json, read from main on every check so edits apply at once."""
    r = subprocess.run(["git", "show", "origin/main:config/watch.json"], capture_output=True, text=True)
    try: items = json.loads(r.stdout)
    except Exception: items = load("config/watch.json", [])
    td = today()
    return [w for w in items if w.get("until", "9999") >= td]

def check_watch(day, px, ref):
    for w in watch_levels():
        s, lv, dr = w["s"], float(w["lv"]), int(w.get("dir", 0))
        p = px.get(s); r = ref.get(s)
        if p is None or r is None: continue
        up = r < lv <= p; down = r > lv >= p
        if not (up or down) or (dr == 1 and not up) or (dr == -1 and not down): continue
        key = f"lvl:{s}:{lv:g}"
        if day.last(key): continue
        day.add(key, s, w.get("t") or f"{s} עברה את {f2(lv)}$", f"עכשיו {f2(p)}$.\n{w.get('x', '')}".strip(), p, 0.0, prio=5, score=200)

def check_levels(day, px, levels, ref):
    for s, lv, why, kind, dr in levels:
        p = px.get(s); r = ref.get(s)
        if p is None or r is None: continue
        if not (0.5 * r <= lv <= 2 * r): continue  # a number in the text that isn't a price level
        up = r < lv <= p; down = r > lv >= p
        if not (up or down) or (dr == 1 and not up) or (dr == -1 and not down): continue
        key = f"lvl:{s}:{lv:g}"
        if day.last(key): continue
        if kind == "stop": title = f"{s} הגיעה לסטופ לוס"
        elif kind == "target": title = f"{s} הגיעה לטייק פרופיט"
        elif up: title = f"{s} עברה את {f2(lv)}$ כלפי מעלה"
        else: title = f"{s} ירדה מתחת ל־{f2(lv)}$"
        body = f"עכשיו {f2(p)}$.\n{why}"
        day.add(key, s, title, body, p, 0.0, score=1.5)

# ---------- modes ----------
def phase(t=None):
    t = t or now_et()
    if t.weekday() >= 5: return "off"
    m = t.hour * 60 + t.minute
    if m < 4 * 60: return "night"
    if m < 9 * 60 + 30: return "pre"
    if m < 16 * 60: return "open"
    if m < 16 * 60 + 30: return "close"
    return "off"

def summary(day, base, names):
    if day.d.get("sum"): return
    try: last = yf_last(list(names))
    except Exception: last = {}
    rows = []
    for s, (p, ts) in last.items():
        b = base.get(s)
        if not b or s in MKT or ts.astimezone(ET).date() != now_et().date(): continue
        rows.append((abs(p / b["pc"] - 1) * 100, s, p, (p / b["pc"] - 1) * 100))
    if not rows:
        print("no trading today, no summary"); day.d["sum"] = "none"; return
    rows.sort(reverse=True)
    lines = [f"{s} {pct(ch)} · {f2(p)}$" for _, s, p, ch in rows[:3]]
    al = [a for a in day.d["a"] if a["k"].split(":")[0] in KINDS]
    body = "הכי חזקות ברדאר היום:\n" + "\n".join(lines)
    body += f"\n\nהתראות היום: {len(al)}."
    if send("סיכום היום", body, None, 3):
        day.d["sum"] = now_et().astimezone(IL).strftime("%H:%M"); save_log(day.log)

def night_digest(day, base, names):
    if day.d.get("night"): return
    try: last = yf_last(list(names))
    except Exception: return
    rows = []
    for s, (p, ts) in last.items():
        b = base.get(s)
        if not b or s in MKT: continue
        ch = (p / b["pc"] - 1) * 100
        if abs(ch) >= max(4.0, 1.5 * b["med"]): rows.append((abs(ch), s, p, ch))
    day.d["night"] = "none"
    if rows:
        rows.sort(reverse=True)
        body = "\n".join(f"{s} {pct(ch)} · {f2(p)}$ (סגירה {f2(base[s]['pc'])}$)" for _, s, p, ch in rows[:5])
        send("מה זז בלילה", body + "\nהמסחר נפתח ב־16:30.", rows[0][1], 4)
        day.d["night"] = now_et().astimezone(IL).strftime("%H:%M")
    save_log(day.log)

def main():
    if MODE == "peek":  # what the ntfy server holds for the channel (last 12 hours)
        r = requests.get(f"https://ntfy.sh/{TOPIC}/json", params={"poll": "1", "since": "12h"}, timeout=20)
        for line in r.text.splitlines():
            m = json.loads(line)
            if m.get("event") == "message":
                print(dt.datetime.fromtimestamp(m["time"], IL).strftime("%d/%m %H:%M"), "|", m.get("title", ""))
        return
    if MODE == "test":
        send("בדיקה: מערכת ההתראות מחוברת", "מכאן יגיעו התראות על מניות ברדאר.\nלחיצה פותחת את הפורטל.", None, 3, ["white_check_mark"]); return
    names, levels = radar()
    for k, v in names.items(): NAMES.setdefault(k, v)
    tickers = sorted(names)
    print(f"radar: {len(tickers)} tickers, {len(levels)} levels")
    base = daily(tickers)
    print(f"history ok for {len(base)}")
    log = fresh_log(); log.setdefault("days", {})
    day = Day(log)
    if TOPIC and MODE == "loop" and not log.get("hello"):
        if send("מערכת ההתראות פועלת", "מכאן יגיעו התראות על מניות ברדאר: תנועה חריגה, רמות מהפורטל ומהדארק פול, וסיכום ב־23:00.\nלחיצה פותחת את הפורטל.", None, 3, ["white_check_mark"]):
            log["hello"] = today(); save_log(log)
    if MODE == "summary": summary(day, base, names); return
    il = dt.datetime.now(IL)
    if MODE == "digest" or (phase() == "night" and il.hour >= 8):
        night_digest(day, base, names)
        if MODE == "digest": return
    ref = {s: b["pc"] for s, b in base.items()}
    if MODE == "dry":  # one pass at the latest prices, whatever the hour, printing instead of sending
        px = {s: p for s, (p, _) in yf_last(tickers).items()}
        print(f"prices ok for {len(px)}")
        check_moves(day, px, base, phase() in ("pre", "night")); check_levels(day, px, levels, ref); day.flush()
        day.d.pop("sum", None); summary(day, base, names); return
    run_loop(names, levels, tickers, base, log, day)

def refresh():
    """new trading day: newest radar files from main, fresh prev closes."""
    subprocess.run(["git", "fetch", "-q", "origin", "main"])
    subprocess.run(["git", "checkout", "-q", "origin/main", "--", "data/scan.json", "data/track.json", "darkpool/data.json"])
    names, levels = radar()
    for k, v in names.items(): NAMES.setdefault(k, v)
    tickers = sorted(names)
    base = daily(tickers)
    print(f"{now_et():%F %H:%M} ET new day: radar {len(tickers)}, levels {len(levels)}, history {len(base)}")
    return names, levels, tickers, base

def seed_ref(ref, px):
    """a ticker seen for the first time (e.g. a new watch level) starts from its current price."""
    for s, p in px.items(): ref.setdefault(s, p)

def run_loop(names, levels, tickers, base, log, day):
    """runs around the clock; hands over to a fresh run before GitHub's 6-hour job limit."""
    ref = {s: b["pc"] for s, b in base.items()}
    pre_at = 0
    while True:
        if day.key != today():
            names, levels, tickers, base = refresh()
            log = fresh_log(); log.setdefault("days", {}); day = Day(log)
            ref = {s: b["pc"] for s, b in base.items()}
        ph = phase()
        if ph in ("off", "night"):
            if ph == "night" and dt.datetime.now(IL).hour >= 8: night_digest(day, base, names)
            if ph == "off" and now_et().weekday() < 5 and now_et().hour >= 16 and len(base): summary(day, base, names)
            time.sleep(300)
        elif ph == "pre":
            if time.time() - pre_at >= 900:
                pre_at = time.time()
                subprocess.run(["git", "fetch", "-q", "origin", "main"])
                tk = sorted(set(tickers) | {w["s"] for w in watch_levels()})
                try: px = {s: p for s, (p, _) in yf_last(tk).items()}
                except Exception as e: px = {}; print("premarket fetch failed:", type(e).__name__)
                seed_ref(ref, px)
                check_moves(day, px, base, True); check_levels(day, px, levels, ref); check_watch(day, px, ref); ref.update(px)
                print(f"{now_et():%H:%M} ET pre: prices {len(px)}, queued {len(day.q)}")
                day.flush()
            time.sleep(60)
        elif ph == "open":
            t0 = time.time()
            subprocess.run(["git", "fetch", "-q", "origin", "main"])
            px = session_prices(sorted(set(tickers) | {w["s"] for w in watch_levels()}))
            seed_ref(ref, px)
            check_moves(day, px, base, False); check_levels(day, px, levels, ref); check_watch(day, px, ref); ref.update(px)
            print(f"{now_et():%H:%M} ET open: prices {len(px)}, queued {len(day.q)}")
            day.flush()
            time.sleep(max(30, 300 - (time.time() - t0)))
        elif ph == "close":
            time.sleep(max(0, (16 * 60 + 5) - (now_et().hour * 60 + now_et().minute)) * 60)
            summary(day, base, names)
            time.sleep(300)
        if time.time() - START > RUN_LIMIT:
            print("handing over to a fresh run")
            subprocess.run(["gh", "workflow", "run", "alerts.yml", "-R", os.environ.get("GITHUB_REPOSITORY", "")])
            break

if __name__ == "__main__":
    main()
