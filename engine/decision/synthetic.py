"""SYNTHETIC inputs for `run_daily.py --dry-run` and the Step 3 tests. NEVER market evidence.

Writes, into one temporary folder outside the repo:
  universe.csv                 nifty500.csv-shaped list of made-up SYN* companies
  store/                       a market-data store (engine/universe/store.py layout) with made-up prices
  fundamentals*.csv            made-up quality inputs, source SYNTHETIC_TEST_ONLY
  news-facts/<D>/facts_<D>.json + run_report  made-up newspaper facts (engine/news schema news-facts-1.0)
  paper-ledger/ledger.jsonl    a made-up model portfolio entered earlier (hash-chained, ledger.py)
and gives a fake HTTP function for the official red-flag sources (SEBI, RBI, IBBI shapes).

Scenarios built in (so the dry run exercises every rule):
  SYNCRASH  held, falls 30% from its high       -> SELL D22b (trailing stop)
  SYNROCKT  held, more than doubles             -> TRIM D22d
  SYNFLAG   held, ET reports an auditor resignation (hard event) -> CONFIRMED -> SELL D22c
  SYNWEAK   held, steady decline                -> SELL D22a at the weekly check
  SYNSUSP   held, one paper reports a pledge rise -> SUSPECTED -> WATCH D20
  SYN100    top rank, one paper reports a guidance cut -> SUSPECTED -> WATCH D20, no BUY
  SYN099    SEBI interim order (official)       -> CONFIRMED -> WATCH D20, no BUY
  SYN105    RBI monetary penalty (minor official) -> SUSPECTED
  SYNCAUNV / SYNDEMRG / SYNGAPPY / SYNSTALE / SYNLENDX  data gates; SYNILQ01-15 liquidity bottom 10% (15 of 142).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import random
import tempfile
from pathlib import Path

import company_figures
import costs_tax
import quality_lists
from decision import calendar as cal
from decision import ledger as led
from universe import store

LABEL = "SYNTHETIC_TEST_ONLY"
SECTORS = [("Information Technology", "Information Technology", "IT - Software"),
           ("Healthcare", "Healthcare", "Pharmaceuticals & Biotechnology"),
           ("Capital Goods", "Industrials", "Electrical Equipment"),
           ("Fast Moving Consumer Goods", "Fast Moving Consumer Goods", "Food Products"),
           ("Automobile and Auto Components", "Consumer Discretionary", "Auto Components"),
           ("Chemicals", "Commodities", "Chemicals & Petrochemicals"),
           ("Metals & Mining", "Commodities", "Ferrous Metals"),
           ("Power", "Utilities", "Power"),
           ("Consumer Services", "Consumer Discretionary", "Retailing")]
HELD = {"SYNCRASH": 80, "SYNROCKT": 150, "SYNFLAG": 60, "SYNWEAK": 100, "SYNSUSP": 40,
        "SYN090": 70, "SYN091": 70, "SYN092": 70}   # symbol -> sessions since entry


def _sessions(asof: dt.date, n: int, holidays) -> list[str]:
    out, d = [], asof
    while len(out) < n:
        if cal.is_session(d, holidays):
            out.append(d.isoformat())
        d -= dt.timedelta(days=1)
    return out[::-1]


def universe_rows() -> list[dict]:
    rows = []

    def add(sym, name, k, fin="no", ftype="none"):
        sector, macro, industry = SECTORS[k % len(SECTORS)]
        if fin == "yes":
            sector, macro, industry = "Financial Services", "Financial Services", "Banks" if ftype == "bank" else "Finance"
        rows.append({"symbol": sym, "company_name": name, "isin": "", "series": "EQ", "nifty_industry": sector,
                     "macro_sector": macro, "sector": sector, "industry": industry, "basic_industry": "",
                     "is_financial": fin, "financial_type": ftype,
                     "classification_source": LABEL, "asof": "2026-12-07"})
    for i in range(1, 101):
        add(f"SYN{i:03d}", f"Synthetic Co {i:03d} Ltd", i)
    for i in range(101, 117):
        add(f"SYN{i:03d}", f"Synthetic Lender {i:03d} Ltd", 0, "yes", "bank" if i % 2 else "nbfc")
    add("SYNLENDX", "Synthetic Lender X Ltd", 0, "yes", "")
    add("SYNINSUR", "Synthetic Insurer Ltd", 0, "yes", "insurer")
    for j, s in enumerate(("SYNCAUNV", "SYNDEMRG", "SYNGAPPY", "SYNSTALE", "SYNCRASH", "SYNROCKT", "SYNFLAG",
                           "SYNWEAK", "SYNSUSP")):
        add(s, f"Synthetic {s[3:].title()} Ltd", j + 2)
    for i in range(1, 16):
        add(f"SYNILQ{i:02d}", f"Synthetic Illiquid {i:02d} Ltd", i)
    return rows


def write_universe(path: Path) -> list[dict]:
    rows = universe_rows()
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def _path(sym: str, n: int, rng: random.Random) -> list[float]:
    """Made-up closes for n sessions (oldest first)."""
    if sym.startswith("SYNILQ"):
        drift = 0.0005
    elif sym.startswith("SYN") and sym[3:].isdigit():
        i = int(sym[3:])
        drift = -0.0012 + 0.0032 * ((i * 37) % 100) / 100 if i < 99 else 0.0026
        if i in (90, 91, 92):
            drift = 0.0016
    else:
        drift = {"SYNWEAK": -0.0025, "SYNROCKT": 0.0}.get(sym, 0.0006)
    vol = 0.012 + 0.006 * rng.random()
    p, out = 100.0 + 400 * rng.random(), []
    for k in range(n):
        step = drift + vol * rng.gauss(0, 1)
        if sym == "SYNROCKT" and k >= n - HELD["SYNROCKT"]:
            step = 0.0075 + 0.008 * rng.gauss(0, 1)
        if sym == "SYNCRASH":
            step = (0.004 if k < n - 15 else -0.024) + 0.004 * rng.gauss(0, 1)
        p *= math.exp(step)
        out.append(round(p, 2))
    return out


def write_store(root: Path, asof: dt.date, holidays, n_sessions: int = 330, seed: int = 7) -> dict:
    """-> {"sessions": [...], "symbols": [...]}"""
    rng = random.Random(seed)
    sessions = _sessions(asof, n_sessions, holidays)
    root = Path(root)
    man = {"schema": 1, "source": LABEL, "adjusted_status": store.ADJUSTED_STATUS, "history_months": 60,
           "symbols": {}, "indices": {}, "target_session": sessions[-1], "synthetic": True}
    syms = [r["symbol"] for r in universe_rows()]
    for sym in syms:
        closes = _path(sym, len(sessions), rng)
        bars = []
        for k, (d, c) in enumerate(zip(sessions, closes)):
            if sym == "SYNSTALE" and k >= len(sessions) - 3:
                break
            if sym == "SYNGAPPY" and len(sessions) - 60 <= k < len(sessions) - 48:
                continue
            o = round(c * (1 + 0.004 * rng.gauss(0, 1)), 2)
            vol = 2_000 if sym.startswith("SYNILQ") else 1_000_000 + rng.randint(0, 500_000)
            bars.append({"date": d, "series": "EQ", "open": o, "high": round(max(o, c) * 1.01, 2),
                         "low": round(min(o, c) * 0.99, 2), "close": c,
                         # the real previous session's close (NSE PREVCLOSE): a skipped SYNGAPPY session is a LOST
                         # bar, not a not-traded one (batch B2 gap rule)
                         "prev_close": closes[k - 1] if k else c, "volume": vol,
                         "traded_value": round(c * vol, 2)})
        raw = store.to_csv_bytes(bars, store.RAW_COLUMNS)
        store.write_gz(store.raw_path(root, sym), raw)
        entry = {"status": "ok", "first_date": bars[0]["date"], "last_date": bars[-1]["date"], "rows": len(bars),
                 "source": LABEL, "store_rev": 4, "flags": []}
        ca = {"checked_from": bars[0]["date"], "checked_to": sessions[-1], "source": LABEL, "status": "ok",
              "applied": [], "split_bonus_events": [], "other_events": []}
        if sym == "SYNCAUNV":
            ca.update(status="CORPORATE_ACTIONS_UNVERIFIED", error="SYNTHETIC: factor contradicted by prices")
            entry["flags"] = ["CORPORATE_ACTIONS_UNVERIFIED"]
        else:
            adj = store.adjust(bars, [])
            store.write_gz(store.adj_path(root, sym), store.to_csv_bytes(adj, store.ADJ_COLUMNS))
        if sym == "SYNDEMRG":
            ex = sessions[-40]
            ca["other_events"] = [{"exDate": ex, "actionType": "OTHER", "purpose": "Demerger (SYNTHETIC)"}]
            entry["flags"] = [f"DEMERGER_UNADJUSTED {ex}"]
        if sym == "SYN010":
            ex = sessions[-200]
            ca["split_bonus_events"] = [{"exDate": ex, "actionType": "BONUS", "purpose": "Bonus 1:1 (SYNTHETIC)",
                                         "adjustmentFactor": 0.5}]
        entry["corporate_actions"] = ca
        man["symbols"][sym] = entry
    for name, drift in (("Nifty 50", 0.0005), ("Nifty 500", 0.0006)):
        p, bars = 20000.0 if name == "Nifty 50" else 18000.0, []
        for d in sessions:
            o = p
            p *= math.exp(drift + 0.008 * rng.gauss(0, 1))
            bars.append({"date": d, "open": round(o, 2), "high": round(max(o, p) * 1.003, 2),
                         "low": round(min(o, p) * 0.997, 2), "close": round(p, 2), "volume": 0, "turnover_cr": 0})
        store.write_gz(store.index_path(root, name), store.to_csv_bytes(bars, store.INDEX_COLUMNS))
        man["indices"][name] = {"status": "ok", "first_date": sessions[0], "last_date": sessions[-1], "source": LABEL}
    store.save_json(root / "manifest.json", man)
    return {"sessions": sessions, "symbols": syms}


def write_fundamentals(folder: Path, today: dt.date, seed: int = 11) -> list[Path]:
    rng = random.Random(seed)
    asof = (today - dt.timedelta(days=60)).isoformat()
    nf = folder / "SYNTHETIC_fundamentals.csv"
    ff = folder / "SYNTHETIC_fundamentals_financials.csv"
    rows = universe_rows()
    with open(nf, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["symbol", "roe_pct", "roce_pct", "ocf_to_pat", "debt_to_equity", "promoter_pledge_pct", "pe",
                    "pe_5y_median", "source", "asof"])
        for r in rows:
            if r["is_financial"] == "yes":
                continue
            s = r["symbol"]
            pledge = 2 if s == "SYN007" else 0
            roe = round(8 + 20 * rng.random(), 2)
            vals = [roe, round(roe + 3 * rng.random(), 2), round(0.6 + 0.8 * rng.random(), 2),
                    round(1.2 * rng.random(), 2), pledge, round(15 + 30 * rng.random(), 1), round(18 + 20 * rng.random(), 1)]
            if s == "SYN008":
                vals[0] = vals[1] = vals[2] = ""
            w.writerow([s] + vals + [LABEL, asof])
    with open(ff, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["symbol", "roa_pct", "roe_pct", "gnpa_pct", "nnpa_pct", "crar_pct", "promoter_pledge_pct", "pb",
                    "pb_5y_median", "source", "asof"])
        for r in rows:
            if r["is_financial"] != "yes" or r["financial_type"] in ("", "insurer"):
                continue
            g = round(1 + 4 * rng.random(), 2)
            w.writerow([r["symbol"], round(0.5 + 2 * rng.random(), 2), round(8 + 12 * rng.random(), 2), g,
                        round(g * 0.4, 2), round(13 + 8 * rng.random(), 2), 0, round(1 + 3 * rng.random(), 2),
                        round(1.2 + 3 * rng.random(), 2), LABEL, asof])
    return [nf, ff]


# ---------------- newspaper facts ----------------
def _cc(summary):
    return {"status": "PASS", "words": len(summary.split()), "detail": None} if summary else \
        {"status": "NO_SUMMARY", "words": 0, "detail": None}


def _res(sym, name):
    return {"status": "EXACT_SYMBOL", "nse_symbol": sym, "matched_name": name, "in_master": True, "detail": None}


def _num(text, value):
    return {"text": text, "parse": "SINGLE", "value": value, "low": None, "high": None}


def _paper_rec(p, status="READ", pages=4, note=None):
    return {"paper": p, "status": status, "pages_total": pages if status != "MISSING" else None,
            "pages_read": pages if status == "READ" else 0, "pages_unconfirmed": [], "note": note}


def facts_doc(day: str, *, with_items: bool = True, older: bool = False) -> dict:
    items = {k: [] for k in ("market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures")}
    src = lambda p, pg: {"paper": p, "date": day, "page": pg}  # noqa: E731
    if with_items and older:
        s = "Promoters of the company pledged more of their shares, the paper reports."
        items["red_flags"].append({"id": "BS-p6-flag-1", "source": src("BS", 6),
                                   "fact": {"page": 6, "company_text": "Synthetic Susp", "ticker_text": None,
                                            "type": "pledge_increase", "other_text": None,
                                            "below_investment_grade_or_default": None, "alleged_by_regulator": None,
                                            "summary": s},
                                   "derived": {"resolution": _res("SYNSUSP", "Synthetic Susp Ltd"), "hard_event": False,
                                               "adverse_type_known": True}, "copy_check": _cc(s)})
        s = "Broker recommends buying the IT services firm on steady deal wins."
        items["stock_calls"].append({"id": "FE-p4-call-1", "source": src("FE", 4), "fact": {
            "page": 4, "company_text": "Synthetic Co 095", "ticker_text": None, "action_text": "Buy", "action": "BUY",
            "entry_text": None, "target_text": None, "stop_loss_text": None, "horizon_text": "3 months",
            "expert_name": "A. Example", "firm": "Example Broking", "call_type": "fundamental", "summary": s},
            "derived": {"resolution": _res("SYN095", "Synthetic Co 095 Ltd"), "entry": None, "target": None,
                        "stop_loss": None}, "copy_check": _cc(s)})
    elif with_items:
        s = "The statutory auditor of the company resigned, citing information it did not receive."
        items["red_flags"].append({"id": "ET-p2-flag-1", "source": src("ET", 2),
                                   "fact": {"page": 2, "company_text": "Synthetic Flag", "ticker_text": None,
                                            "type": "auditor_resignation", "other_text": None,
                                            "below_investment_grade_or_default": None, "alleged_by_regulator": None,
                                            "summary": s},
                                   "derived": {"resolution": _res("SYNFLAG", "Synthetic Flag Ltd"), "hard_event": True,
                                               "adverse_type_known": True}, "copy_check": _cc(s)})
        s = "The company lowered its revenue outlook for the year, the paper reports."
        items["red_flags"].append({"id": "FE-p3-flag-1", "source": src("FE", 3),
                                   "fact": {"page": 3, "company_text": "Synthetic Co 100", "ticker_text": None,
                                            "type": "guidance_cut", "other_text": None,
                                            "below_investment_grade_or_default": None, "alleged_by_regulator": None,
                                            "summary": s},
                                   "derived": {"resolution": _res("SYN100", "Synthetic Co 100 Ltd"), "hard_event": False,
                                               "adverse_type_known": True}, "copy_check": _cc(s)})
        for pid, paper, sym, action, tgt, stp, expert in (
                ("FE-p1-call-1", "FE", "SYN095", "BUY", None, None, "A. Example"),
                ("ET-p5-call-1", "ET", "SYN012", "SELL", "Rs 90", "Rs 140", "B. Example"),
                ("Mint-p7-call-1", "Mint", None, "BUY", None, None, None)):
            s = (f"Analyst suggests a {action.lower()} on the company over the coming months."
                 if sym else "A call on a company whose name could not be matched to an NSE symbol.")
            items["stock_calls"].append({"id": pid, "source": src(paper, int(pid.split("-p")[1].split("-")[0])), "fact": {
                "page": int(pid.split("-p")[1].split("-")[0]), "company_text": "Synthetic Co" if sym else "Fictional Widgets",
                "ticker_text": None, "action_text": action.title(), "action": action, "entry_text": None,
                "target_text": tgt, "stop_loss_text": stp, "horizon_text": "1 month", "expert_name": expert,
                "firm": "Example Securities" if expert else None, "call_type": "technical", "summary": s},
                "derived": {"resolution": _res(sym, "Synthetic Co") if sym else
                            {"status": "UNRESOLVED", "nse_symbol": None, "matched_name": None, "in_master": None,
                             "detail": "no match in the NSE master"},
                            "entry": None, "target": _num(tgt, float(tgt.split()[1])) if tgt else None,
                            "stop_loss": _num(stp, float(stp.split()[1])) if stp else None}, "copy_check": _cc(s)})
        for pid, paper, stance in (("FE-p1-market-1", "FE", "BULLISH"), ("ET-p1-market-1", "ET", "NEUTRAL")):
            s = "A strategist expects the index to trade in a range with an upward bias."
            items["market_views"].append({"id": pid, "source": src(paper, 1), "fact": {
                "page": 1, "market_text": "Nifty 50", "stance": stance, "levels_text": None, "horizon_text": None,
                "expert_name": None, "firm": None, "summary": s}, "derived": {}, "copy_check": _cc(s)})
        s = "An economist expects lender margins to narrow as interest rates come down."
        items["views"].append({"id": "FE-p3-view-1", "source": src("FE", 3), "fact": {
            "page": 3, "kind": "SECTOR", "subject_text": "Banks", "stance": "BEARISH", "horizon_text": None,
            "expert_name": None, "firm": None, "summary": s},
            "derived": {"nse_industry": {"status": "MAPPED_EXACT", "level": "industry", "code": "IN050102",
                                         "name": "Banks", "path": ["Financial Services", "Financial Services", "Banks"],
                                         "text": "Banks"}}, "copy_check": _cc(s)})
        s = "Software exporters see steady demand from overseas clients next year."
        items["views"].append({"id": "ET-p9-view-1", "source": src("ET", 9), "fact": {
            "page": 9, "kind": "SECTOR", "subject_text": "IT services", "stance": "BULLISH", "horizon_text": None,
            "expert_name": None, "firm": None, "summary": s},
            "derived": {"nse_industry": {"status": "MAPPED_SYNONYM", "level": "sector", "code": None,
                                         "name": "Information Technology",
                                         "path": ["Information Technology", "Information Technology"],
                                         "text": "IT services"}}, "copy_check": _cc(s)})
        s = "The company won a large order from a state utility."
        items["company_news"].append({"id": "BS-p4-news-1", "source": src("BS", 4), "fact": {
            "page": 4, "company_text": "Synthetic Co 033", "ticker_text": None, "category": "ORDER_WIN",
            "sentiment": "POSITIVE", "summary": s}, "derived": {"resolution": _res("SYN033", "Synthetic Co 033 Ltd")},
            "copy_check": _cc(s)})
        s = "Made-up inflation figure for the dry run."
        items["macro_figures"].append({"id": "BS-p2-macro-1", "source": src("BS", 2), "fact": {
            "page": 2, "name": "CPI inflation", "value_text": "4.0%", "unit_text": "% year on year",
            "period_text": "November", "summary": s}, "derived": {"value": _num("4.0%", 4.0)}, "copy_check": _cc(s)})
    papers = [_paper_rec("FE"), _paper_rec("ET"), _paper_rec("Mint", "PARTIAL", 4, "page 3 unreadable (SYNTHETIC)"),
              _paper_rec("BS")]
    papers[2]["pages_read"] = 3
    return {"schema_version": "news-facts-1.0", "kind": "newspaper_facts", "date": day,
            "generated_at_ist": f"{day}T07:05:00+05:30", "mode": "dry_run", "synthetic": True,
            "status": "PARTIAL", "papers": papers, "items": items,
            "note": "SYNTHETIC test facts - not from any newspaper."}


def write_facts(root: Path, day: str, doc: dict) -> None:
    d = Path(root) / day
    d.mkdir(parents=True, exist_ok=True)
    (d / f"facts_{day}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    rep = {"schema_version": "news-run-report-1.0", "date": day, "mode": "dry_run", "synthetic": True,
           "status": doc["status"], "papers": doc["papers"]}
    (d / f"run_report_{day}.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")


# ---------------- official red-flag sources ----------------
def official_http(now: dt.datetime, fail=()):
    """Fake HTTP for the three enabled official sources; ids in `fail` raise like a network error."""
    from sources import net
    day = now.date() - dt.timedelta(days=1)
    rfc = day.strftime("%d %b, %Y") + " +0530"
    sebi = ("<?xml version='1.0'?><rss version='2.0'><channel><title>SYNTHETIC</title>"
            "<item><title>SEBI interim order against Synthetic Co 099 Limited</title>"
            "<description>SYNTHETIC test item</description>"
            "<link>https://www.sebi.gov.in/enforcement/orders/synthetic-co-099.html</link>"
            f"<pubDate>{rfc}</pubDate></item></channel></rss>")
    # RBI's list goes on for years: the read stops at a release older than it needs, so there is one
    rbi = "".join(f"<li class='results__row'><span class='card__date'>{d:%B %d, %Y}</span>"
                  f"<a class='card__title' href='/press-releases/synthetic-{n}'>{t}</a></li>" for n, d, t in (
        (2, day, "RBI imposes monetary penalty on Synthetic Lender 105 Limited"),
        (1, day - dt.timedelta(days=60), "SYNTHETIC Money Market Operations")))
    ibbi = ("<table><tr><th>Type of PA</th><th>Date of Announcement</th><th>Last date of Submission</th>"
            "<th>Name of Corporate Debtor</th><th>Name of Applicant</th><th>Name of Insolvency Professional</th>"
            "<th>Public Announcement</th><th>Remarks</th></tr>"
            # one row, as the real list is never empty: a private company and no adverse event
            f"<tr><td>Public Announcement of Voluntary Liquidation Process</td><td>{day.strftime('%d-%m-%Y')}</td><td></td>"
            "<td>SYNTHETIC UNLISTED PRIVATE LIMITED</td><td></td><td></td><td></td><td></td></tr></table>")
    bodies = {"sebi.gov.in": ("sebi_rss", sebi), "rbi.org.in": ("rbi_press_releases", rbi),
              "ibbi.gov.in": ("ibbi_public_announcements", ibbi)}

    def http(url):
        for host, (sid, body) in bodies.items():
            if host in url:
                if sid in fail:
                    raise net.HttpError(f"SYNTHETIC outage of {sid}")
                return 200, {}, body
        raise net.HttpError(f"SYNTHETIC: no fake reply for {url}")
    return http


# ---------------- paper ledger ----------------
def seed_ledger(folder: Path, sessions: list[str], holidays, start_value: float, costs: dict,
                evening_ran: bool = True) -> None:
    """Earlier model-portfolio entries (ORDER + FILL at the made-up open) + one order to fill at asof.

    evening_ran (default): the folder also gets a ledger_anchor.json whose run list says the evening run on the
    data-date close was recorded - the normal timeline, in which the morning run records only red-flag exits.
    False = no anchor: the evening run was missed (pipeline.missed_evening_run, audit CODE-07)."""
    lg = led.Ledger(folder, allow_synthetic=True)
    if lg.events:
        return
    adj = {}
    evs = []
    for sym, back in sorted(HELD.items(), key=lambda kv: -kv[1]):
        fill_day = sessions[-back]
        sig_day = sessions[-back - 1]
        oid = led.order_id(sig_day, "BUY", sym)
        value = round(start_value * 0.05, 2)
        evs.append({"event": "ORDER", "order_id": oid, "side": "BUY", "symbol": sym, "rule": "D21",
                    "reason": "SYNTHETIC seed entry", "signal_date": sig_day, "execute_date": fill_day,
                    "value_inr": value, "fraction": 1.0, "sector": None})
        adj[sym] = fill_day
        evs.append({"event": "FILL", "order_id": oid, "symbol": sym, "side": "BUY", "date": fill_day,
                    "raw_open": None, "adj_open": None, "value_inr": value,
                    "cost_inr": costs_tax.trade_cost("buy", value, fill_day, constants=costs)["total_inr"],
                    "fraction": 1.0, "sector": None})
    sig = sessions[-2]
    evs.append({"event": "ORDER", "order_id": led.order_id(sig, "BUY", "SYN093"), "side": "BUY", "symbol": "SYN093",
                "rule": "D21", "reason": "SYNTHETIC seed order executing at the data date open",
                "signal_date": sig, "execute_date": sessions[-1], "value_inr": round(start_value * 0.05, 2),
                "fraction": 1.0, "sector": None})
    lg.append(evs)
    if evening_ran:
        (Path(folder) / led.ANCHOR).write_text(json.dumps({
            "schema": 1, "events": len(lg.events), "head_sha": lg.last_sha, "written_by": "evening",
            "data_asof": sessions[-1], "note": f"{LABEL}: the evening run on this close is taken as recorded",
            "runs": [{"data_asof": sessions[-1], "mode": "evening", "orders": 0, "fills": 0}]}, indent=1) + "\n",
            encoding="utf-8")


def build_all(base: Path, now: dt.datetime, holidays, *, start_value: float, costs: dict, asof: dt.date,
              facts=True, ledger=True, evening_ran=True) -> dict:
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    write_universe(base / "universe.csv")
    info = write_store(base / "store", asof, holidays)
    fund = write_fundamentals(base, now.date())
    news = base / "news-facts"
    if facts:
        ed = cal.edition_date(now.date(), None, holidays).isoformat()
        write_facts(news, ed, facts_doc(ed))
        older = (dt.date.fromisoformat(ed) - dt.timedelta(days=6)).isoformat()
        write_facts(news, older, facts_doc(older, older=True))
    if ledger:
        seed_ledger(base / "paper-ledger", info["sessions"], holidays, start_value, costs, evening_ran=evening_ran)
    return {"universe": base / "universe.csv", "store": base / "store", "fundamentals": fund, "news": news,
            "ledger": base / "paper-ledger", "sessions": info["sessions"]}


# ---------------- own quality score (SYNTHETIC figures; Batch 7) ----------------
def own_scores(symbols: list[str], today: dt.date, seed: int = 5) -> dict:
    """company_figures.score_universe() on made-up yearly figures: every sixth company is a lender, the first one has two years only."""
    rng, rows, syms = random.Random(seed), [], sorted(symbols)
    for i, s in enumerate(syms):
        equity = rng.uniform(200, 9000)
        for y in range(today.year - (6 if i else 2), today.year):
            profit = equity * rng.uniform(-0.05, 0.35)
            rows.append({"symbol": s, "year_end": f"{y}-03-31", "months": 12, "basis": "consolidated", "net_profit_cr": round(profit, 1), "eps_rs": round(profit / 10, 2),
                         "equity_cr": round(equity, 1), "borrowings_cr": round(equity * rng.uniform(0, 1.5), 1) if y >= 2022 else None, "shares_cr": 10, "source": "made up"})
            equity += max(profit, 0) / 2
    with tempfile.TemporaryDirectory() as d:
        company_figures.write(rows, {"sources": {"made up": {"read_on": today.isoformat()}}}, d)
        out = company_figures.score_universe(syms, today=today, lenders={s: "yes" if i % 6 == 0 else "no" for i, s in enumerate(syms)}, folder=d)
    for v in out.values():
        v["source"] = f"{LABEL} yearly company figures"
    return out


# ---------------- NSE Indices quality lists (SYNTHETIC membership) ----------------
def quality_scores(symbols: list[str], today: dt.date, state: str = "ok", seed: int = 5) -> dict:
    """engine/quality_lists.score() on a made-up membership snapshot (same list keys and rules as
    engine/config/quality_lists.json). state QUALITY_LISTS_STALE / QUALITY_LISTS_MISSING gives no score."""
    rng = random.Random(seed)
    cfg = quality_lists.load_config()
    syms = sorted(symbols)
    lists = {"nifty200": set(syms[:60]), "midcap150": set(syms[60:110]), "smallcap250": set(syms[110:])}
    pick = lambda pool, share: {x for x in sorted(pool) if rng.random() < share}  # noqa: E731
    lists["nifty500_quality50"] = pick(syms, 0.3)
    lists["nifty200_quality30"] = pick(lists["nifty200"], 0.35)
    lists["midcap150_quality50"] = pick(lists["midcap150"], 0.35)
    lists["smallcap250_quality50"] = pick(lists["smallcap250"], 0.3)
    for k in ("nifty500_quality50", "nifty200_quality30", "midcap150_quality50", "smallcap250_quality50"):
        lists[k].discard("SYNWEAK")                 # the steady decliner stays a weekly rank exit (D22a demo)
    snap_date = (today - dt.timedelta(days=30)).isoformat()
    snap = {"status": state, "error": None if state == "ok" else f"SYNTHETIC {state}",
            "lists": lists if state == "ok" else {}, "dir": "SYNTHETIC",
            "manifest": {"snapshot_date": snap_date, "effective_from": snap_date}}
    out = quality_lists.score(syms, snap, cfg)
    for v in out.values():
        v["source"] = f"{LABEL} quality-list membership"
    return out
