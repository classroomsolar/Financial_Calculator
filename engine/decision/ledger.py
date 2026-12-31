"""Append-only paper ledger of the MODEL portfolio (AD17: borrowed from ai-hedge-fund; D20-D24).

It records what the model would have done, never what Jay owns. It lives on the data branch
`paper-ledger` (file ledger.jsonl) and is public research. Who writes it (Jay, 9 Dec 2026): the EVENING run
(after the market_data job, on that day's close) records buys, sells and trims; the MORNING run (before 09:00 IST)
records only red-flag exits (D22c); both may record fills of earlier orders; the weekly job records
nothing here. Every order fills at the next NSE open after it was recorded (pipeline.orders_to_record): never at
an open that had already passed (S9), which is the backtest's T+1 open (D24) for an on-time evening run.

File format: one JSON object per line, hash-chained so an edited or deleted line is detected:
  {"seq": n, "prev": sha of line n-1 ("" for the first), "event": ..., ..., "sha": sha256(prev + body)}
  body = the canonical JSON of the line without "sha".
Events
  ORDER   {order_id, side BUY|SELL|TRIM, symbol, rule, reason, signal_date, execute_date,
           value_inr (BUY: 5% of model value at the signal close), fraction (SELL 1.0, TRIM share to sell),
           sector, recorded_ist (when the run recorded it; execute_date's 09:15 open is after it),
           recorded_by (evening | morning), rank (BUY, since 22 Dec 2026, 01-8: the fill order when cash is short)}
           (orders written before 9 Dec 2026 have no recorded_* fields)
  FILL    {order_id, symbol, side, date, raw_open, adj_open, value_inr (BUY invested / SELL+TRIM proceeds),
           cost_inr, fraction; an exit whose cost used an out-of-date constant also carries cost_status OUT_OF_DATE
           and cost_note (AUD-B-08) - counted by out_of_date_fills() into pipeline_status.sources.paper_ledger and
           the health report (G063); an exit of a holding still gated by an unadjusted demerger is valued on the
           pre-ex basis and carries value_status ESTIMATED_DEMERGER <ex-date> and value_note (G156)}
  CANCEL  {order_id, symbol, reason}
  DH-4 (G167, additive): a BUY ORDER recorded since DH-4 and its FILL carry setup_grade {grade, weak, missing,
  incomplete} - the grade of its row on that day's list (information only; older lines have none and stay valid).
Nothing is ever rewritten; append() refuses when the file on disk no longer matches what was loaded, and writes
the longer file through a temporary file + os.replace, so a crash cannot leave half a line (audit 9 Dec 2026,
CODE-08).

Anchor (CODE-08): the hash chain alone cannot see lines deleted from the END of the file, or a whole file written
again with fresh hashes. Every persisted run therefore also writes `ledger_anchor.json` next to the ledger
({events, head_sha, ...}; the same two values go into latest.json pipeline_status.sources.paper_ledger and into
the branch's commit message). On load, a ledger that is shorter than the anchor, or whose line number `events`
has another hash, is refused (LedgerError -> LEDGER_INVALID: no actions, no new buys). A longer ledger is fine
(the anchor is written after the append). No anchor file = first run: accepted. The anchor's `runs` list (newest
60) records which run mode persisted on which close; every run uses it to see a lost evening run (CODE-07; P12-1, D250).

Renames (01-1): a line keeps the symbol it was written with. The engine reads the events through Ledger.current(), which
shows a company renamed by an accepted engine/config/symbol_renames.json row under its current symbol; nothing on disk
changes.

A folder holding SYNTHETIC_MARK was written by `run_daily.py --dry-run` (made-up orders): a real run refuses it.
Value model: a position is tracked in rupees at its entry open, valued by the ratio of ADJUSTED prices
(current adj file), so a later split/bonus never changes its value (both prices scale by the same factor).
No quantities or holdings keys appear in latest.json (validator FORBIDDEN_KEYS).

Income (G041, MB-3): dividends and idle-cash interest are never written as events (nothing is back-dated); replay()
derives them when given an Income source: every NSE DIVIDEND row with buy fill < ex-date <= exit fill (or the as-of
date) per raw share (adjusted shares x the split / bonus factor on the ex-date, backtest rule 6C-M1), credited on the
first session on or after the ex-date before that session's fills; positive cash earns the 91-day T-bill yield in
force on the previous session for the calendar days between sessions (backtest W3.5 / 6C-M5), from the first fill.
No dividend list (or a list that ends earlier) -> DIVIDENDS_NOT_INCLUDED:<symbol>; no sourced yield ->
CASH_YIELD_NOT_SOURCED; never a guess.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path

FILE = "ledger.jsonl"
ANCHOR = "ledger_anchor.json"
SYNTHETIC_MARK = "SYNTHETIC_DRY_RUN_ONLY.txt"
SIDES = ("BUY", "SELL", "TRIM")
ANCHOR_RUNS_KEPT = 60
NOT_USED = ("the ledger is not used today: no model-portfolio actions (sells and trims included) and no new buys "
            "until it is repaired")


class LedgerError(Exception):
    """The ledger file is broken (bad JSON, broken hash chain, or changed under us)."""


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + _canon(body)).encode("utf-8")).hexdigest()


def grouped(sha: str) -> str:
    """A hash for latest.json: 4 characters, a hyphen, 4 characters ... The public file's privacy check refuses
    any run of 9 or more digits (account-number pattern), which a plain 64-character hex hash often contains."""
    return "-".join(sha[i:i + 4] for i in range(0, len(sha), 4))


def load_anchor(folder) -> dict | None:
    """ledger_anchor.json of a paper-ledger folder -> dict, or None when there is none. Unreadable -> LedgerError."""
    p = Path(folder) / ANCHOR
    if not p.exists():
        return None
    try:
        a = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(a, dict) or isinstance(a.get("events"), bool) or not isinstance(a.get("events"), int) \
                or a["events"] < 0 or not isinstance(a.get("head_sha"), str):
            raise ValueError("events / head_sha missing or of the wrong type")
    except (OSError, ValueError) as e:
        raise LedgerError(f"{ANCHOR} unreadable ({type(e).__name__}: {str(e)[:60]}); {NOT_USED}") from e
    return a


def evening_recorded(anchor: dict | None, asof: str) -> bool | None:
    """True when the anchor's run list shows a persisted EVENING run on the close `asof` that did (or may have done) the
    weekly check, False when every such run was marked weekly_check false (01-3), None when the list shows none."""
    seen = [r for r in (anchor or {}).get("runs") or []
            if isinstance(r, dict) and r.get("mode") == "evening" and r.get("data_asof") == asof]
    return any(r.get("weekly_check") is not False for r in seen) if seen else None


def last_recorded_close(anchor: dict | None) -> str | None:
    """P12-1 (D250): the newest close whose paper orders a run has recorded (an evening run, or a morning run that made up for
    it), from the anchor's run list. None = the list names no such run: not known, and nothing is caught up from it."""
    return max((r["data_asof"] for r in (anchor or {}).get("runs") or [] if isinstance(r, dict)
                and isinstance(r.get("data_asof"), str) and (r.get("mode") == "evening" or r.get("catch_up"))), default=None)


class Ledger:
    def __init__(self, folder, allow_synthetic: bool = False):
        self.folder = Path(folder)
        self.path = self.folder / FILE
        self.events: list[dict] = []
        self.renames: dict[str, str] = {}           # 01-1: {old: current symbol}, set by the caller (rename_map)
        self._raw = b""
        if not allow_synthetic and (self.folder / SYNTHETIC_MARK).exists():
            raise LedgerError(f"this folder holds SYNTHETIC dry-run orders ({SYNTHETIC_MARK}); a real run never "
                              f"reads them; {NOT_USED}")
        if self.path.exists():
            self._raw = self.path.read_bytes()
            self.events = self._parse(self._raw)
        self.anchor = load_anchor(self.folder)
        self._check_anchor()

    @staticmethod
    def _parse(raw: bytes) -> list[dict]:
        out, prev = [], ""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise LedgerError(f"{FILE} is not UTF-8 text ({str(e)[:60]}); {NOT_USED}") from e
        lines = text.splitlines()
        for i, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise json.JSONDecodeError("not an object", line, 0)
            except json.JSONDecodeError as e:
                half = (" - the LAST line is cut off (an append that crashed half-way?)"
                        if i == len(lines) and not text.endswith("\n") else "")
                raise LedgerError(f"line {i}: not JSON ({str(e)[:50]}){half}; {NOT_USED}") from e
            body = {k: v for k, v in rec.items() if k != "sha"}
            if rec.get("seq") != len(out) + 1 or rec.get("prev") != prev or rec.get("sha") != _sha(prev, body):
                raise LedgerError(f"line {i}: hash chain broken (edited, deleted or reordered line); {NOT_USED}")
            out.append(rec)
            prev = rec["sha"]
        return out

    def _check_anchor(self) -> None:
        a = self.anchor
        if a is None:
            return                                  # first run: nothing to compare with
        n, sha = a["events"], a["head_sha"]
        if len(self.events) < n:
            raise LedgerError(f"the ledger has {len(self.events)} event(s) but the previous run's anchor recorded "
                              f"{n}: lines were deleted from the end; {NOT_USED}")
        if (self.events[n - 1]["sha"] if n else "") != sha:
            raise LedgerError(f"event {n} does not have the hash the previous run's anchor recorded: the ledger "
                              f"was written again; {NOT_USED}")

    def anchor_after(self, new_events: list[dict]) -> dict:
        """{events, head_sha} of the ledger once new_events (not yet chained) are appended."""
        recs = self.make(new_events)
        return {"events": len(self.events) + len(recs), "head_sha": recs[-1]["sha"] if recs else self.last_sha}

    @property
    def last_sha(self) -> str:
        return self.events[-1]["sha"] if self.events else ""

    def make(self, events: list[dict]) -> list[dict]:
        """Chain new events after the loaded ones (not written)."""
        out, prev, seq = [], self.last_sha, len(self.events)
        for ev in events:
            seq += 1
            body = {"seq": seq, "prev": prev, **{k: v for k, v in ev.items() if k not in ("seq", "prev", "sha")}}
            rec = {**body, "sha": _sha(prev, body)}
            out.append(rec)
            prev = rec["sha"]
        return out

    def append(self, events: list[dict]) -> list[dict]:
        if not events:
            return []
        on_disk = self.path.read_bytes() if self.path.exists() else b""
        if on_disk != self._raw:
            raise LedgerError("ledger file changed since it was loaded; nothing appended")
        recs = self.make(events)
        self.folder.mkdir(parents=True, exist_ok=True)
        data = "".join(_canon(r) + "\n" for r in recs).encode("utf-8")
        # the longer file is written next to the ledger and swapped in: a crash leaves the old file, never half a line
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(on_disk + data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        self._raw = on_disk + data
        self.events += recs
        return recs

    # ---------- queries ----------
    def orders(self) -> list[dict]:
        return [e for e in self.events if e["event"] == "ORDER"]

    def current(self) -> list[dict]:
        """The events as every rule reads them: a renamed company under its current symbol (01-1). Read-time copies only;
        `events` and the file keep the symbol each line was written with."""
        if not self.renames:
            return self.events
        return [{**e, "symbol": self.renames[e["symbol"]]} if e.get("symbol") in self.renames else e
                for e in self.events]

    def has_order(self, order_id_: str) -> bool:
        return any(e["event"] == "ORDER" and (e["order_id"] == order_id_ or (
            e.get("symbol") in self.renames
            and order_id(e["signal_date"], e["side"], self.renames[e["symbol"]]) == order_id_)) for e in self.events)

    def signal_dates(self) -> set[str]:
        return {e["signal_date"] for e in self.orders()}


def order_id(signal_date: str, side: str, symbol: str) -> str:
    return f"{signal_date}:{side}:{symbol}"


def rename_map(symbols=None, path=None) -> dict[str, str]:
    """01-1: {old symbol: current symbol} from the ACCEPTED rows of engine/config/symbol_renames.json (the rows the price
    job stitches; a chain A -> B -> C gives C). symbols = the universe file: a row whose old symbol is still in it and
    whose new one is not is not used yet (the reviewed universe change is not merged)."""
    from universe import renames
    rows = renames.load(path or renames.RENAMES_FILE)["accepted"]
    step = {r["old"]: new for new, r in rows.items()}
    have = set(symbols or ())
    out = {}
    for old in step:
        new, seen = step[old], {old}
        while new in step and new not in seen:
            seen.add(new)
            new = step[new]
        if not (old in have and new not in have):
            out[old] = new
    return out


def open_symbols(folder, symbols=None, allow_synthetic: bool = False) -> list[str]:
    """01-1: the symbols the MODEL holds or has an order waiting for, under their current names, sorted (LedgerError for
    a broken ledger). The price job must keep fetching them when they leave the universe file."""
    lg = Ledger(folder, allow_synthetic=allow_synthetic)
    lg.renames = rename_map(symbols)
    st = replay(lg.current(), 0.0)
    return sorted(set(st["positions"]) | {o["symbol"] for o in st["pending"]})


class Income:
    """Where the replay reads income (G041): built by rules.store_income from the price store and costs_tax.json.
    asof: last day income is derived for; sessions: sorted NSE sessions; dividends(sym) -> universe.dividends.
    dividend_events() dict; factor(sym, day) -> share-basis factor; adj_open(sym, day) -> adjusted open of the
    current file on that day or None; cash_rate(day) -> annual decimal yield in force or None."""

    def __init__(self, *, asof, sessions, dividends, factor, adj_open, cash_rate):
        self.asof, self.sessions = str(asof), sorted(str(d) for d in sessions or [])
        self.dividends, self.factor, self.adj_open, self.cash_rate = dividends, factor, adj_open, cash_rate


def out_of_date_fills(events: list[dict]) -> dict:
    """G063 (AUD-B-08): exits booked at an out-of-date cost constant -> {count, last_date}."""
    ds = sorted(str(e.get("date") or "") for e in events
                if e.get("event") == "FILL" and e.get("cost_status") == "OUT_OF_DATE")
    return {"count": len(ds), "last_date": ds[-1] if ds else None}


def estimated_fills(events: list[dict]) -> dict:
    """G156: exits valued on the pre-ex basis across an unadjusted demerger -> {count, last_date, symbols}."""
    rows = [e for e in events if e.get("event") == "FILL" and str(e.get("value_status") or "").startswith("ESTIMATED")]
    return {"count": len(rows), "last_date": max((str(e.get("date")) for e in rows), default=None),
            "symbols": sorted({e["symbol"] for e in rows})}


def _apply_fill(ev: dict, st: dict) -> None:
    sym, side = ev["symbol"], ev["side"]
    positions = st["positions"]
    if side == "BUY":
        st["cash"] -= ev["value_inr"] + ev["cost_inr"]
        positions[sym] = {"entry_date": ev["date"], "invested_inr": ev["value_inr"], "fraction": 1.0,
                          "order_id": ev["order_id"], "raw_open": ev["raw_open"],
                          "sector": ev.get("sector"), "buy_cost_inr": ev["cost_inr"],
                          **({"setup_grade": ev["setup_grade"]} if ev.get("setup_grade") else {})}   # DH-4 (G167)
        return
    st["cash"] += ev["value_inr"] - ev["cost_inr"]
    p = positions.get(sym)
    if p is None:
        return
    share = p["fraction"] * float(ev["fraction"] if side == "TRIM" else 1.0)     # of the original lot
    st["realised"].append({"symbol": sym, "buy_date": p["entry_date"], "sell_date": ev["date"],
                           "value_inr": ev["value_inr"], "cost_inr": ev["cost_inr"], "share": share,
                           "invested_inr": p["invested_inr"], "buy_cost_inr": p.get("buy_cost_inr") or 0.0,
                           **({"value_status": ev["value_status"]} if ev.get("value_status") else {})})
    p["fraction"] = round(p["fraction"] * (1.0 - ev["fraction"]), 12)
    if side == "SELL" or p["fraction"] <= 1e-9:
        st["closed"].append({**p, "symbol": sym, "exit_date": ev["date"]})
        positions.pop(sym)


def _income_step(st: dict, prev: str, day: str, inc: Income, out: dict) -> None:
    """Interest on the cash held at the previous session, then the dividends of the stocks held at its close."""
    cash = st["cash"]
    if cash > 0:
        r = inc.cash_rate(prev)
        if r is None:
            out["flags"].add("CASH_YIELD_NOT_SOURCED")
            m = out["cash_yield_missing"]
            m["sessions"] += 1
            m["from"] = m["from"] or day
            m["to"] = day
        elif r:
            g = cash * float(r) * (dt.date.fromisoformat(day) - dt.date.fromisoformat(prev)).days / 365.0
            st["cash"] += g
            out["interest_inr"] += g
            out["interest_by_day"].append((day, g))
    for sym in sorted(st["positions"]):
        p = st["positions"][sym]
        dv = inc.dividends(sym) or {"status": "MISSING", "through": None, "events": [], "unparsed": []}
        why = None
        if dv.get("status") != "OK":
            why = "no dividend rows in the store"
        elif not dv.get("through") or day > str(dv["through"]):
            why = f"dividend lookup covers only to {dv.get('through')}"
        if why:
            out["flags"].add(f"DIVIDENDS_NOT_INCLUDED:{sym}")
            m = out["dividends_missing"].setdefault(sym, {"sessions": 0, "from": day, "to": day, "reason": why})
            m["sessions"], m["to"] = m["sessions"] + 1, day
            continue
        for u in dv.get("unparsed") or ():
            if prev < str(u.get("exDate"))[:10] <= day:
                # AR-D32 (Check 2; D112 (1), G041): a row with no readable amount for a HELD stock is a visible gap
                # (as the backtest's DIVIDEND_AMOUNT_UNPARSED), kept once per symbol / ex-date - never a silent zero
                out["flags"].add(f"DIVIDEND_AMOUNT_UNPARSED:{sym}")
                if not any(x["symbol"] == sym and str(x.get("exDate"))[:10] == str(u.get("exDate"))[:10]
                           for x in out["unparsed"]):
                    out["unparsed"].append({"symbol": sym, **u})
        for ex, amt, purpose in dv.get("events") or ():
            if not prev < ex <= day:
                continue
            a0 = inc.adj_open(sym, p["entry_date"])
            if not a0:
                out["flags"].add(f"DIVIDEND_SHARES_UNKNOWN:{sym}")
                continue
            raw_shares = p["invested_inr"] * p["fraction"] / a0 * inc.factor(sym, ex)
            cr = raw_shares * amt
            st["cash"] += cr
            out["dividends_inr"] += cr
            out["credits"].append({"symbol": sym, "ex_date": ex, "credited_on": day, "inr_per_share": amt,
                                   "raw_shares": round(raw_shares, 6), "amount_inr": round(cr, 2),
                                   "purpose": purpose})


def _empty_income(asof, flag: str) -> dict:
    return {"dividends_inr": 0.0, "interest_inr": 0.0, "credits": [], "flags": [flag], "dividends_missing": {},
            "cash_yield_missing": {"sessions": 0, "from": None, "to": None}, "unparsed": [], "interest_by_day": [],
            "cum_by_day": {}, "from": None, "to": asof}


def replay(events: list[dict], start_value: float, income: Income | None = None) -> dict:
    """Lead review (MB-3): a fault while deriving income must never stop the daily run - the replay is done again
    without income and its income block carries INCOME_ERROR (missing, never a guess)."""
    if income is None:
        return _replay(events, start_value, None)
    try:
        return _replay(events, start_value, income)
    except Exception as e:  # noqa: BLE001
        print(f"::warning::model income replay failed ({type(e).__name__}: {e}); NAV shown without income")
        st = _replay(events, start_value, None)
        st["income"] = _empty_income(getattr(income, "asof", None), "INCOME_ERROR")
        return st


def _replay(events: list[dict], start_value: float, income: Income | None = None) -> dict:
    """Events (persisted + in-memory) -> state.

    positions {symbol: {entry_date, invested_inr, fraction, order_id, raw_open, sector, buy_cost_inr}}
    pending   [ORDER without FILL/CANCEL]   cash   closed [...]
    realised  [{symbol, buy_date, sell_date, value_inr, cost_inr, share (of the original lot), invested_inr,
               buy_cost_inr}] - the sales the after-tax value taxes (G047)
    income    (only with an Income source, G041) {dividends_inr, interest_inr, credits, flags, dividends_missing,
               cash_yield_missing, unparsed, from, to, cum_by_day {day: dividends + interest so far}}"""
    cancels = {e["order_id"] for e in events if e["event"] == "CANCEL"}
    fill_ids = {e["order_id"] for e in events if e["event"] == "FILL"}
    st = {"cash": float(start_value), "positions": {}, "pending": [], "closed": [], "realised": []}
    fills = sorted((e for e in events if e["event"] == "FILL"),
                   key=lambda e: (e.get("date") or e.get("execute_date") or "", e.get("seq") or 0))
    if income is None:
        for ev in fills:
            _apply_fill(ev, st)
    else:
        out = {"dividends_inr": 0.0, "interest_inr": 0.0, "credits": [], "flags": set(), "dividends_missing": {},
               "cash_yield_missing": {"sessions": 0, "from": None, "to": None}, "unparsed": [],
               "interest_by_day": [], "cum_by_day": {}, "from": None, "to": income.asof}
        dated = [e for e in fills if str(e.get("date") or "") <= income.asof]
        later = [e for e in fills if str(e.get("date") or "") > income.asof]
        if dated:
            first = str(dated[0]["date"])
            out["from"] = first
            days = sorted({d for d in income.sessions if first <= d <= income.asof} | {str(e["date"]) for e in dated})
            by_day: dict[str, list] = {}
            for e in dated:
                by_day.setdefault(str(e["date"]), []).append(e)
            for i, day in enumerate(days):
                if i:
                    _income_step(st, days[i - 1], day, income, out)
                for ev in by_day.get(day, ()):
                    _apply_fill(ev, st)
                out["cum_by_day"][day] = out["dividends_inr"] + out["interest_inr"]
        for ev in later:
            _apply_fill(ev, st)
        out["flags"] = sorted(out["flags"])
        st["income"] = out
    for o in (e for e in events if e["event"] == "ORDER"):
        if o["order_id"] not in fill_ids and o["order_id"] not in cancels:
            st["pending"].append(o)
    return st
