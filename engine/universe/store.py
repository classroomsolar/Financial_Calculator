"""The 5-year NSE price store (lives on the orphan branch `market-data`, never on main).

Layout of a store directory:
  raw/<SYM>.csv.gz      unadjusted daily bars exactly as NSE's MCP returned them
  adj/<SYM>.csv.gz      split/bonus back-adjusted with NSE's adjustmentFactor (decision D15). Rights issues are NOT
                        adjusted: every rights ex-date is flagged RIGHTS_UNADJUSTED <date> for review (G211, MB-5).
                        "daily-use adjusted, not backtest-approved": the store alone is not approved
                        for backtests; engine/backtest.py approves history by review-by-exception
                        (D15, ST7-7, G046): every flagged symbol-date is cleared by a reviewed row in
                        engine/config/series_review.json or excluded from the run.
                        Absent when the corporate-action lookup failed or a SPLIT/BONUS had no
                        usable factor (CORPORATE_ACTIONS_UNVERIFIED).
  index/<slug>.csv.gz   index levels (NIFTY 50, NIFTY 500, NIFTY200 MOMENTUM 30, NIFTY200 QUALITY 30)
  manifest.json         per symbol / index: dates, rows, sha256, source, corporate actions applied
  coverage_report.json  gaps, jump check, 20-point spot check against a second NSE MCP tool
  liquidity_screen.json 6-month average traded value screen (liquidity.py)

Files are gzip with mtime 0 so unchanged content gives identical bytes (small git diffs).
Plain functions only; no network here (backfill.py does the fetching).
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
import urllib.parse
import zlib
from pathlib import Path

RAW_COLUMNS = ["date", "series", "open", "high", "low", "close", "prev_close", "volume", "traded_value"]
ADJ_COLUMNS = RAW_COLUMNS + ["adj_factor"]
INDEX_COLUMNS = ["date", "open", "high", "low", "close", "volume", "turnover_cr"]
ADJUSTED_STATUS = "daily-use adjusted, not backtest-approved"   # backtest approval: series_review.json (G046)
SOURCE = "NSE official MCP endpoint https://mcp.nseindia.in/bhavcopy/cm/mcp"
JUMP_LIMIT = 0.40
# Normal-market series kept in the daily store. NSE also reports other series for the same stock
# (BL = block-deal window, T0 = T+0 settlement, etc.) whose prices are NOT the day's close; NSE's MCP
# was seen returning such a row INSTEAD of the EQ row for a date (AUBANK 2024-08-26, BL at 630.0
# while the EQ close was 633.45). Those rows are dropped and the date is re-queried (backfill.py).
NORMAL_SERIES = ("EQ", "BE", "BZ", "RR", "IV")          # day-on-day move that must be explained (brief: list any jump > 40%)
SME_SERIES = ("SM", "ST")          # the share's own time on the SME platform (D216, D240): no main-market bar, and nothing to repair

# MCP field -> store column (stock history). Recorded reply: tests/fixtures/recorded_2026_12_07.
MCP_STOCK_FIELDS = {"date": "date", "series": "series", "open": "open", "high": "high", "low": "low",
                    "close": "close", "prevClose": "prev_close", "volume": "volume",
                    "totalTradedValue": "traded_value"}
MCP_INDEX_FIELDS = {"date": "date", "open": "open", "high": "high", "low": "low", "close": "close",
                    "volume": "volume", "turnoverCr": "turnover_cr"}


def slug(name: str) -> str:
    """File-safe, reversible name: 'M&M' -> 'M%26M', 'Nifty 50' -> 'Nifty%2050'."""
    return urllib.parse.quote(name, safe="")


def unslug(s: str) -> str:
    return urllib.parse.unquote(s)


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except ValueError:
        return None


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.6f}".rstrip("0").rstrip(".")
    return str(v)


def series_rank(bar: dict) -> int:
    """EQ (or no series given) 2, another normal-market series 1, a block deal, bond or T0 row 0."""
    s = bar.get("series")
    return 2 if s in (None, "", "EQ") else 1 if s in NORMAL_SERIES else 0


def _lost_row(new: dict, old: dict | None) -> bool:
    """audit #2 C1: NSE's MCP keeps one row per symbol and date; when it now holds only the block-deal / bond / T0 row of a
    date whose normal-market bar is stored, that is no new price of the share: the stored bar stays."""
    return old is not None and series_rank(new) == 0 < series_rank(old)


def bars_from_mcp(rows: list[dict], fields: dict = MCP_STOCK_FIELDS) -> list[dict]:
    """MCP rows -> store bars (one per date; a normal-market series row wins over another series,
    EQ over any other). Sorted."""
    by_date: dict[str, dict] = {}
    for r in rows:
        d = r.get("date")
        if not d:
            continue
        b = {col: (r.get(src) if col in ("date", "series") else _num(r.get(src))) for src, col in fields.items()}
        old = by_date.get(d)
        if old is None or series_rank(b) > series_rank(old):
            by_date[d] = b
    return [by_date[d] for d in sorted(by_date)]


def normal_series(bars: list[dict]) -> tuple[list[dict], list[dict]]:
    """-> (bars of normal-market series, dropped bars of other series)."""
    keep = [b for b in bars if (b.get("series") or "EQ") in NORMAL_SERIES]
    drop = [b for b in bars if (b.get("series") or "EQ") not in NORMAL_SERIES]
    return keep, drop


def to_csv_bytes(bars: list[dict], columns: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for b in bars:
        w.writerow([_fmt(b.get(c)) for c in columns])
    return buf.getvalue().encode("utf-8")


def write_gz(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "wb") as fh:
        with gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
            gz.write(data)
    os.replace(tmp, path)


def read_bars(path: Path) -> list[dict]:
    """Read a store gzip CSV -> list of dicts with numbers as float (None when empty)."""
    if not Path(path).exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        out = []
        for r in rd:
            out.append({k: (v if k in ("date", "series") else _num(v)) for k, v in r.items()})
        return out


# What a damaged store file raises when it is read: a gzip cut off part-way (EOFError), not a gzip at all
# (gzip.BadGzipFile, an OSError), a broken deflate stream (zlib.error), bytes that are not UTF-8, a broken CSV.
READ_ERRORS = (OSError, EOFError, zlib.error, UnicodeDecodeError, csv.Error, KeyError, TypeError)


def read_bars_checked(path: Path) -> tuple[list[dict], str | None]:
    """read_bars that never raises for a damaged file (audit 9 Dec 2026, CODE-10): -> (bars, None), or
    ([], "ErrorType: text") when the file exists but cannot be read, or holds a row without a date. Used by the
    daily engine, where one bad file must cost one symbol, not the whole run. The market_data job keeps the
    raising read_bars: there a damaged file must be loud."""
    try:
        bars = read_bars(path)
        if any(not b.get("date") for b in bars):
            raise KeyError("a row without a date")
        return bars, None
    except READ_ERRORS as e:
        return [], f"{type(e).__name__}: {str(e)[:80]}"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def raw_path(store: Path, sym: str) -> Path:
    return Path(store) / "raw" / f"{slug(sym)}.csv.gz"


def adj_path(store: Path, sym: str) -> Path:
    return Path(store) / "adj" / f"{slug(sym)}.csv.gz"


def index_path(store: Path, name: str) -> Path:
    return Path(store) / "index" / f"{slug(name)}.csv.gz"


def load_json(path: Path, default):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_json(path: Path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def late_dates(old: list[dict], new: list[dict]) -> list[str]:
    """07-8: dates inside the stored span that the store misses and `new` holds as a normal-market series row."""
    if not old:
        return []
    have = {b["date"] for b in old}
    return sorted({b["date"] for b in new if old[0]["date"] < b["date"] < old[-1]["date"] and b["date"] not in have
                   and (b.get("series") or "EQ") in NORMAL_SERIES})


def merge_bars(old: list[dict], new: list[dict]) -> tuple[list[dict], list[str]]:
    """Append sessions after the last stored date, and (07-8) put in the late_dates() bars NSE added inside the stored
    span. Overlapping dates must agree on the close (a disagreement is returned as a revision; the caller then
    refetches the whole symbol)."""
    if not old:
        return list(new), []
    have = {b["date"]: b for b in old}
    last = old[-1]["date"]
    revisions = [f"{b['date']}: stored close {have[b['date']]['close']} vs new {b['close']}"
                 for b in new if b["date"] in have and not _lost_row(b, have[b["date"]])
                 and _num(have[b["date"]]["close"]) != _num(b["close"])]
    late = set(late_dates(old, new))
    out = list(old) + [b for b in new if b["date"] > last or b["date"] in late]
    return sorted(out, key=lambda b: b["date"]) if late else out, revisions


def merge_refetch(old: list[dict], new: list[dict]) -> tuple[list[dict], int]:
    """A "full" refetch MERGES with the stored bars; it never replaces them (audit 9 Dec 2026, DATA-17).

    NSE's MCP keeps a rolling window (its cache started 2021-12-09 while the store already holds 2021-12-07), so a
    refetch can no longer return the oldest stored sessions. The refetched bar wins on every date it has; a stored
    date the refetch does not return, or returns only as a row of another series (_lost_row), is kept as it was.
    -> (bars sorted by date, stored bars kept)."""
    by = {b["date"]: b for b in old}
    new = [b for b in new if not _lost_row(b, by.get(b["date"]))]
    got = {b["date"] for b in new}
    by.update({b["date"]: b for b in new})
    return [by[d] for d in sorted(by)], sum(1 for b in old if b["date"] not in got)


PRICE_ONLY_EVENTS = ("DEMERGER_PRICE_FACTOR",)     # G044: scale open/high/low/close, never volume


def adjust(raw: list[dict], applied_events: list[dict]) -> list[dict]:
    """Back-adjust store bars using events already validated by nse_mcp.adjust_for_corporate_actions
    (same rule: prices x factor and volume / factor for every bar before the ex-date). Traded value is
    money and is not changed. adj_factor = cumulative price factor applied to that bar.

    A reviewed DEMERGER_PRICE_FACTOR event (actionType, G044 B2-3; ca_overrides) is its own path: it scales the
    prices only and NEVER the volume - a demerger does not change the parent's share count. adj_factor includes it
    (so traded_value / raw volume x adj_factor stays an adjusted price, G030)."""
    out = []
    for b in raw:
        f = vf = 1.0
        for ev in applied_events:
            if b["date"] < ev["exDate"]:
                f *= float(ev["factor"])
                if ev.get("actionType") not in PRICE_ONLY_EVENTS:
                    vf *= float(ev["factor"])
        nb = dict(b)
        for k in ("open", "high", "low", "close", "prev_close"):
            if isinstance(nb.get(k), (int, float)):
                nb[k] = nb[k] * f
        if isinstance(nb.get("volume"), (int, float)) and vf != 1.0:
            nb["volume"] = nb["volume"] / vf
        nb["adj_factor"] = f
        out.append(nb)
    return out


PRICE_BAND = 0.20      # NSE's widest daily price band for a stock without derivatives


def check_factors(raw: list[dict], applied: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Price check of NSE's split/bonus factors (D15 safety net).

    For each ex-date (factors of the same date multiplied), compare the raw close move across the
    ex-date, r = first close on/after ex-date / last close before it, with the factor f. The factor is
    CONFIRMED when adjusting makes the move smaller (|ln(r/f)| < |ln(r)|): a real 1:1 bonus halves the
    price, so r ~ 0.5 ~ f. It is CONTRADICTED when the price did not move that way - e.g. NSE's MCP
    lists TVSMOTOR 2025-08-25 'Bonus NCRPS 4:1' (preference shares) as BONUS factor 0.2 while the
    equity close went 3294.6 -> 3284.7. Without a bar on both sides within a week (e.g. PFC's 2023-09-21
    bonus falls inside a source data gap) it is UNCHECKED: NSE's factor is kept (D15) and noted. 07-10: also UNCHECKED
    when the move left after the factor is one the 20% price band allows (|ln(r/f)| <= ln 1.20): a 1:10 bonus (0.909) on
    a day the stock rises 5% looks closer to "no bonus", but that proves nothing against NSE's factor.
    -> (confirmed or unchecked events, contradicted events, unchecked events)."""
    import math
    by_date: dict[str, list[dict]] = {}
    for ev in applied:
        by_date.setdefault(ev["exDate"], []).append(ev)
    keep, bad, unchecked = [], [], []
    for ex, evs in sorted(by_date.items()):
        f = 1.0
        for ev in evs:
            f *= float(ev["factor"])
        prev = next((b for b in reversed(raw) if b["date"] < ex), None)
        cur = next((b for b in raw if b["date"] >= ex), None)
        import datetime as _dt
        if not prev or not cur or not prev.get("close") or not cur.get("close") or \
                (_dt.date.fromisoformat(cur["date"]) - _dt.date.fromisoformat(prev["date"])).days > 7:
            # no bar on one side, or the two bars are more than a week apart (a data gap): a price
            # move across a gap says nothing about the factor, so NSE's factor is kept unchecked
            note = {"price_check": "unchecked (no adjacent bars around the ex-date)"}
            unchecked += [dict(ev, **note) for ev in evs]
            keep += [dict(ev, **note) for ev in evs]
            continue
        r = cur["close"] / prev["close"]
        info = {"raw_move": round(r, 4), "from": prev["date"], "to": cur["date"], "combined_factor": round(f, 6)}
        if abs(math.log(r / f)) < abs(math.log(r)):
            keep += [dict(ev, price_check="confirmed", **info) for ev in evs]
        elif abs(math.log(r / f)) <= math.log(1 + PRICE_BAND) + 1e-9:
            note = {"price_check": "unchecked (the move left after the factor is inside the 20% price band)"}
            unchecked += [dict(ev, **note, **info) for ev in evs]
            keep += [dict(ev, **note, **info) for ev in evs]
        else:
            bad += [dict(ev, price_check="contradicted", **info) for ev in evs]
    return keep, bad, unchecked


def jumps(bars: list[dict], limit: float = JUMP_LIMIT) -> list[dict]:
    """Day-on-day close moves larger than `limit` (fraction). Uses consecutive stored bars."""
    out = []
    for prev, cur in zip(bars, bars[1:]):
        p, c = _num(prev.get("close")), _num(cur.get("close"))
        if p and c and p > 0:
            ch = c / p - 1.0
            if abs(ch) > limit:
                out.append({"date": cur["date"], "prev_date": prev["date"], "prev_close": p, "close": c,
                            "change_pct": round(ch * 100, 2)})
    return out


def trading_calendar(st: Path, symbols: list[str], min_share: float = 0.5, raw=None) -> list[str]:
    """NSE trading days seen in the store itself: a date is a session when at least `min_share` of the
    symbols whose stored range covers that date have a bar on it. (NSE's MCP index history starts only
    on 2024-10-07, so the NIFTY 50 file cannot serve as a 5-year calendar.) A market holiday has no
    bars at all, so it never qualifies; one suspended stock cannot create or remove a session.
    raw: optional reader symbol -> RAW bars (the daily engine passes its cached, damage-tolerant reader)."""
    counts: dict[str, int] = {}
    spans = []
    for sym in symbols:
        bars = raw(sym) if raw is not None else read_bars(raw_path(st, sym))
        if not bars:
            continue
        spans.append((bars[0]["date"], bars[-1]["date"]))
        for b in bars:
            counts[b["date"]] = counts.get(b["date"], 0) + 1
    cal = []
    for d in sorted(counts):
        alive = sum(1 for a, z in spans if a <= d <= z)
        if alive and counts[d] >= min_share * alive:
            cal.append(d)
    return cal


PREV_CLOSE_TOL = 0.005   # rupees: NSE prices have 2 decimals, so equal closes agree to within half a paisa


def prev_close_gaps(bars: list[dict], calendar: list[str], extra_sessions=None,
                    tol: float = PREV_CLOSE_TOL) -> dict:
    """Batch 6C step 6.2 (audit DATA-04): which calendar sessions a symbol really misses, proven by the data.

    Every NSE bar carries its own previous close (bhavcopy PREVCLOSE = the last traded close before that bar).
    For two stored bars p -> c with calendar sessions between them:
      * c.prev_close == p.close (within `tol`): nothing traded in between (suspension, no trade) - no bar is
        lost, so those sessions are NOT_TRADED, not missing (the "false gaps" of DATA-04);
      * c.prev_close != p.close: a trade happened that the store does not hold - the sessions are MISSING
        (proven);
      * c.prev_close unknown: MISSING but UNPROVEN (counted as missing: fail closed).
    For two bars with NO calendar session between them but a differing previous close, the store calendar
    itself lacks a session: when a date of `extra_sessions` (official NSE Indices trading days the store has
    no bars for, e.g. the 7 special weekend sessions) lies between them it is listed in
    `sessions_without_source_bars` (the "seven missing sessions" of DATA-04). A differing previous close with
    no such date is not counted (NSE's MCP keeps PREVCLOSE unadjusted, so it cannot be read as a corporate
    action either; the residual check of step 6.4 covers price jumps).
    -> {"missing": [...], "not_traded": [...], "unproven": [...], "sessions_without_source_bars": [...]}"""
    extra = sorted(set(extra_sessions or ()))
    cal = list(calendar)
    out = {"missing": [], "not_traded": [], "unproven": [], "sessions_without_source_bars": []}
    import bisect
    for p, c in zip(bars, bars[1:]):
        lo = bisect.bisect_right(cal, p["date"])
        hi = bisect.bisect_left(cal, c["date"])
        between = cal[lo:hi]
        pc, pclose = _num(c.get("prev_close")), _num(p.get("close"))
        same = pc is not None and pclose is not None and abs(pc - pclose) <= tol
        if between:
            if same:
                out["not_traded"] += between
            else:
                out["missing"] += between
                if pc is None or pclose is None:
                    out["unproven"] += between
        elif not same and pc is not None and pclose is not None:
            a, z = bisect.bisect_right(extra, p["date"]), bisect.bisect_left(extra, c["date"])
            out["sessions_without_source_bars"] += extra[a:z]
    return out


def _ranges(days: list[str], calendar: list[str]) -> list[list[str]]:
    ranges, start, prev = [], None, None
    pos = {d: i for i, d in enumerate(calendar)}
    for d in days:
        if start is None:
            start = prev = d
        elif pos.get(d, -9) == pos.get(prev, -9) + 1:
            prev = d
        else:
            ranges.append([start, prev])
            start = prev = d
    if start is not None:
        ranges.append([start, prev])
    return ranges


def gaps(dates: list[str], calendar: list[str], bars: list[dict] | None = None, extra_sessions=None) -> dict:
    """Sessions of the reference calendar missing for a symbol between its first and last stored date, as date
    ranges; plus how it sits against the calendar ends.

    With `bars` (the stored raw bars, batch 6C step 6.2): a session counts as missing only when the data proves
    it (store.prev_close_gaps): sessions before a bar whose previous close equals the last stored close are
    NOT_TRADED (listed apart, not missing). Without `bars` every calendar session without a bar is missing
    (the old rule)."""
    if not dates:
        return {"missing_sessions": None, "ranges": [], "note": "no data"}
    have = set(dates)
    first, last = dates[0], dates[-1]
    inside = [d for d in calendar if first <= d <= last]
    pg = prev_close_gaps(bars, calendar, extra_sessions) if bars else None
    not_traded = set(pg["not_traded"]) if pg else set()
    missing = [d for d in inside if d not in have and d not in not_traded]
    extra = sorted(have - set(calendar)) if calendar else []
    out = {"missing_sessions": len(missing), "ranges": _ranges(missing, calendar),
           "starts_after_calendar_start": bool(calendar) and first > calendar[0],
           "ends_before_calendar_end": bool(calendar) and last < calendar[-1],
           "dates_not_in_calendar": extra[:50]}
    if pg is not None:
        nt = sorted(not_traded)
        out.update(gap_rule="prev_close", not_traded_sessions=len(nt), not_traded_ranges=_ranges(nt, calendar)[:20],
                   unproven_missing_sessions=len(pg["unproven"]),
                   sessions_without_source_bars=sorted(set(pg["sessions_without_source_bars"])))
    return out


RESIDUAL_LIMIT = 0.12   # batch 6C step 6.4 (audit DATA-08): 12% move left after the applied factor


def residuals(raw: list[dict], applied: list[dict], other_events: list[dict] | None = None,
              limit: float = RESIDUAL_LIMIT, tol: float = PREV_CLOSE_TOL) -> list[dict]:
    """Corporate-action ex-dates whose close-to-close move, after the applied split/bonus factor, is still more
    than `limit` (audit DATA-08). Checked on every ex-date of an applied SPLIT/BONUS and of every other listed
    event (demerger, rights, scheme ...; dividends are not passed in). The two bars must be adjacent: the later
    bar's own previous close must equal the earlier close (no proven missing session between), else the date is
    returned as UNCHECKED_GAP, never guessed. A flag is information for a human (and for the reviewed override
    file); it does not change the series.
    -> [{"ex_date", "kind", "purpose", "from", "to", "raw_move", "factor", "residual_pct", "status"}]"""
    events: dict[str, dict] = {}
    for a in applied or []:
        e = events.setdefault(a["exDate"], {"factor": 1.0, "kinds": [], "purposes": []})
        e["factor"] *= float(a["factor"])
        e["kinds"].append(a.get("actionType") or "SPLIT/BONUS")
        e["purposes"].append(a.get("purpose"))
    for a in other_events or []:
        if not a.get("exDate"):
            continue
        e = events.setdefault(a["exDate"], {"factor": 1.0, "kinds": [], "purposes": []})
        e["kinds"].append(a.get("actionType") or "OTHER")
        e["purposes"].append(a.get("purpose"))
    out = []
    if not raw:
        return out
    for ex, e in sorted(events.items()):
        if not (raw[0]["date"] < ex <= raw[-1]["date"]):
            continue
        prev = next((b for b in reversed(raw) if b["date"] < ex), None)
        cur = next((b for b in raw if b["date"] >= ex), None)
        row = {"ex_date": ex, "kind": "+".join(sorted(set(e["kinds"]))),
               "purpose": "; ".join(str(p) for p in e["purposes"] if p)[:200],
               "from": prev["date"] if prev else None, "to": cur["date"] if cur else None,
               "factor": round(e["factor"], 6)}
        pc, p, c = (_num(cur.get("prev_close")) if cur else None, _num(prev.get("close")) if prev else None,
                    _num(cur.get("close")) if cur else None)
        if not p or not c or pc is None or abs(pc - p) > tol:
            out.append(dict(row, raw_move=None, residual_pct=None, status="UNCHECKED_GAP"))
            continue
        move = c / p
        res = move / e["factor"] - 1.0
        if abs(res) > limit:
            out.append(dict(row, raw_move=round(move, 4), residual_pct=round(res * 100, 2),
                            status="RESIDUAL_ABOVE_LIMIT"))
    return out


UNEXPLAINED_LOW, UNEXPLAINED_HIGH = 0.72, 1.40     # 07-2: open AND close beyond this = no market move seen in the store


def _beyond(lost_days: int) -> tuple[float, float]:
    """The limits of unexplained_moves; each session on which NSE's service holds only another paper of the company (the share
    traded, its price is not known) widens them by one 20% band."""
    return (min(UNEXPLAINED_LOW, (1 - PRICE_BAND) ** (lost_days + 1)), max(UNEXPLAINED_HIGH, (1 + PRICE_BAND) ** (lost_days + 1)))


def unexplained_moves(raw: list[dict], adj: list[dict], known=(), dividend_shares: dict | None = None,
                      tol: float = PREV_CLOSE_TOL, other_series=()) -> list[dict]:
    """07-2: jumps between two stored bars that look like a split, a bonus or a merger of shares that NSE's list leaves out
    (INFIBEAM 2022-03-14: close 44.75 -> open and close 21.50, no event). On the adjusted series one of:
      * BOTH the open and the close stand below 0.72 or above 1.40 of the close before (a real crash opens nearer to it, or is
        far smaller). Since audit 1 (P6-2) also when days lie between the two bars or NSE changed the previous close: for a
        merger of shares trading stops for some days and NSE sets a new base (CCAVENUE 13.83 on 12 Oct 2026, base 138.30 and
        open 135.65 on 19 Oct);
      * NSE's own previous close stands beyond the same limits from the close before: NSE changed the base and no listed event
        says why (audit 1, P6-2; TVVISION 2023-10-12). Not asked over a split, bonus or merger of shares that is applied: NSE's
        base after a stop of trading can be anything (SHEKHAWATI 2024-09-10: 2.10, open 86.43).
    other_series = the dates on which NSE's service holds only another paper of the company: the share may have moved on them,
    so each one between the two bars widens the limits by one 20% band (not when the earlier bar is NSE's previous close).
    Not returned: a jump over a date in `known` (demerger dates and dates the residual check already flags). A cash dividend
    whose amount NSE's text gives is taken out first (dividend_shares = date -> share of the T-1 close). A smaller bonus
    (1:3 = 0.75, 1:4 = 0.80 ...) is NOT found. A long suspension that ends far away from the old price is returned too: a
    person looks at it.
    -> [{"date", "prev_date", "prev_close", "open", "close", "open_move", "close_move", "nse_base_move"}] (adjusted prices)."""
    raw_by, out, lost_days = {b["date"]: b for b in raw}, [], sorted(set(other_series or ()))
    for p, c in zip(adj, adj[1:]):
        a, o, k = _num(p.get("close")), _num(c.get("open")), _num(c.get("close"))
        if not a or not o or not k or c["date"] in known:
            continue
        rp, rc, ac = _num(raw_by[p["date"]].get("close")), _num(raw_by[c["date"]].get("prev_close")), _num(c.get("prev_close"))
        moved = bool(rp and rc) and abs(rp - rc) > tol          # else the bar before is NSE's last close: no price is lost between
        low, high = _beyond(sum(1 for d in lost_days if p["date"] < d < c["date"]) if moved else 0)
        base = a * (1 - sum(v or 0.0 for d, v in (dividend_shares or {}).items() if p["date"] < d <= c["date"]))
        if base <= 0:          # audit #2 C4: a payout of the whole price or more is a misread amount: nothing is taken out
            base = a
        mo, mk = o / base, k / base
        same_shares = p.get("adj_factor") == c.get("adj_factor")        # else a known factor lies between them: the prices decide
        based = [x / y for x, y in ((rc, rp), (ac, a), (ac, base)) if x and y] if moved and same_shares else []
        new_base = bool(based) and (max(based) < low or min(based) > high)
        if max(mo, mk) < low or min(mo, mk) > high or new_base:
            out.append({"date": c["date"], "prev_date": p["date"], "prev_close": round(a, 4), "open": round(o, 4),
                        "close": round(k, 4), "open_move": round(o / a, 4), "close_move": round(k / a, 4),
                        "nse_base_move": round(rc / rp, 4) if rp and rc else None})
    return out


# ===================================================================== dividends and rights (G140, B2-3)
# Audit A (AUD-A-09): NSE also prints "Rs - 20 Per Share" (360ONE 2022-06-01) and the short "Per Sh" (ALKEM
# 2022-02-10 "Interim Dividend - Rs 30 Per Sh", ANURAS 2025-07-21 "Rs 0.75 Per Sh", AXISBANK "Re 1 Per Sh").
# "Per Unit" (REIT / InvIT distributions mixing dividend, interest and repayment) is NOT read: it stays unparsed.
# (Moved here from backtest.py in B2-3 so the daily engine reads dividends with the same rule; backtest re-exports.)
DIV_AMOUNT_RE = re.compile(r"(?:Rs\.?|Re\.?|INR|₹)\s*(?:-\s*)?([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*Per\s+(?:Equity\s+)?"
                           r"Sh(?:ares?)?\b", re.IGNORECASE)
# 01-4: the parts of one text ("/" but not the "/-" after an amount, "&"), every rupee amount, every "<n> Per Share"
DIV_PART_RE = re.compile(r"/(?!-)|&")
DIV_ANY_AMOUNT_RE = re.compile(r"(?:\bRs\.?|\bRe\.?|\bINR|₹)\s*(?:-\s*)?([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
DIV_PER_SHARE_RE = re.compile(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*Per\s+(?:Equity\s+)?Sh(?:ares?)?\b", re.IGNORECASE)
# NSE rights text, e.g. "Rights 1:6 @ Premium Rs 2045/-": R new shares for every N held, at a premium (the issue
# price is face value + premium; the face value is not printed, so the premium is a LOWER bound of the price)
RIGHTS_RATIO_RE = re.compile(r"(\d+)\s*:\s*(\d+)")
RIGHTS_PRICE_RE = re.compile(r"@\s*(premium\s*(?:of\s*)?)?(?:Rs\.?|Re\.?|INR|₹)\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)

PREMIUM_INCLUDED_RE = re.compile(r"\bincl(?:uding|usive|udes|uded)?\b\.?\s*(?:(?:of|an?|the|share|securities)\s+)*$", re.IGNORECASE)


def dividend_amount(purpose: str | None) -> float | None:
    """Rupees per share in one NSE DIVIDEND purpose text, e.g. 'Interim Dividend - Rs 6.25 Per Share' -> 6.25.
    Several amounts in one text ('Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share', one ex-date) are
    added, also when NSE prints 'Per Share' or 'Rs' for only one of them ('Dividend - Rs 19/ Special Dividend - Rs 3 Per
    Share' = 22; 01-4). None when no 'Rs <n> Per Share' amount is printed, or when the text holds one more rupee amount
    that is not plainly a dividend per share (a face value, a per-unit part): never guessed; the caller flags it."""
    text = purpose or ""
    if not DIV_AMOUNT_RE.search(text):
        return None
    total = 0.0
    for part in DIV_PART_RE.split(text):
        amounts = DIV_ANY_AMOUNT_RE.findall(part)
        per_share = DIV_PER_SHARE_RE.findall(part)
        if len(amounts) > len(per_share) and (len(amounts) > 1 or not re.search(r"dividend", part, re.IGNORECASE)
                                              or re.search(r"\bper\s+unit\b", part, re.IGNORECASE)):
            return None
        total += sum(float(x) for x in (per_share or amounts))
    return round(total, 6)


# audit 1 (P6-8): "Interim Divdend - Rs 2 Per Share" (AEGISLOG and MOIL, 17 Feb 2022) has the type OTHER at NSE
DIVIDEND_TEXT_RE = re.compile(r"\b(?:interim|final|special)\s+div[a-z]*\b", re.IGNORECASE)


def is_dividend_event(a: dict) -> bool:
    """A corporate-action row that is a dividend: actionType DIVIDEND, or OTHER with a text that says so, also with a spelling mistake."""
    kind = str(a.get("actionType") or "").upper()
    return kind == "DIVIDEND" or (kind == "OTHER" and bool(DIVIDEND_TEXT_RE.search(a.get("purpose") or "")))


def _rights_price(purpose: str | None):
    """The match of RIGHTS_PRICE_RE, or None when the text gives the price in two parts (audit #2 C3): "@ Rs 10/- + Premium
    Rs 190/-" prints the face value first, and Rs 10 alone is not the issue price. "Rs 200 (incl. premium of Rs 190)" is.
    audit #4 C10: only when it is the premium that is included, not "Rs 10 (incl. face value) + Premium Rs 190"."""
    text = purpose or ""
    pm = RIGHTS_PRICE_RE.search(text)
    if pm and not pm.group(1):
        rest = re.search(r"\bpremium\b", text[pm.end():], re.IGNORECASE)
        if rest and not PREMIUM_INCLUDED_RE.search(text[pm.end():pm.end() + rest.start()]):
            return None
    return pm


def rights_price_effect(purpose: str | None, t1_close: float) -> float | None:
    """The largest share of the T-1 close a rights issue can take off the price at the ex-date (theoretical
    ex-rights price, TERP = (N x P + R x S) / (N + R), effect = 1 - TERP / P = R x (P - S) / ((N + R) x P)), from
    NSE's text 'Rights R:N @ [Premium] Rs S'. A premium is a lower bound of the issue price S, so the effect is an
    upper bound. None when the ratio or price cannot be read (the caller flags it: fail closed)."""
    m, pm = RIGHTS_RATIO_RE.search(purpose or ""), _rights_price(purpose)
    if not m or not pm or not t1_close or t1_close <= 0:
        return None
    r, n, s = int(m.group(1)), int(m.group(2)), float(pm.group(2))
    if r <= 0 or n <= 0:
        return None
    return max(0.0, r * (t1_close - s) / ((n + r) * t1_close))


def rights_issue_exact(purpose: str | None) -> bool:
    """G158 (AR-E17): NSE's rights text gives the ratio R:N AND the issue price itself (not only a premium, whose face
    value is not printed), e.g. 'Rights 1:4 @ Rs 20/-'. Only then is the TERP factor exact enough to adjust the
    stop-loss automatically; any other rights text is left unread (WATCH DATA for a limited time)."""
    m, pm = RIGHTS_RATIO_RE.search(purpose or ""), _rights_price(purpose)
    return bool(m and pm and not pm.group(1))


# ===================================================================== rights issues (G211, MB-5)
# Lead's ruling (17 Dec 2026, MB-5 review): FLAG-ONLY. Every rights ex-date in the stored range is flagged
# RIGHTS_UNADJUSTED <date> for review (D15); the store applies NO rights factor and puts nothing in price_factors.
# rights_factor_events below (TERP / P) is a pure, tested function the store does NOT call. It may be applied only
# after the reviewed path is built (new gap): (1) a price-direction check like check_factors (a rights factor the
# ex-date move contradicts, e.g. a non-equity instrument under the equity symbol, must not rescale history);
# (2) the CASH_EVENT_FACTOR interplay - the browser adjusts Jay's lot entry only from that row flag, so a store-adjusted
# rights date must still reach the browser; (3) a dividend on the same ex-date must not be dropped (price_factors is
# keyed by date only in decision/prices.py).
# A rights issue (strict): NSE actionType RIGHTS, or a purpose text (or one '/'-separated part of it) that STARTS with
# "Right(s)" followed by "Issue", a ratio "a:b", "@", "(" or the end - never any text that merely contains the word.
RIGHTS_TEXT_RE = re.compile(r"(?:^|/)\s*rights?\b\s*(?=issue\b|\d+\s*:\s*\d+|@|\(|$)", re.IGNORECASE)
RIGHTS_FACE_VALUE_RE = re.compile(r"(?:face\s*value|\bf\.?\s*v\.?)\s*(?:of\s*)?(?:-\s*)?(?:Rs\.?|Re\.?|INR|₹)\s*"
                                  r"([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
RIGHTS_EVENT = "RIGHTS_PRICE_FACTOR"      # price-only event in store.adjust (volume unchanged, see PRICE_ONLY_EVENTS)


def is_rights_text(purpose: str | None) -> bool:
    return bool(RIGHTS_TEXT_RE.search(purpose or ""))


def is_rights_event(a: dict) -> bool:
    """A corporate-action row that is a rights issue: actionType RIGHTS, or (NSE's MCP lists them as OTHER) a purpose
    text that is a rights issue by the strict RIGHTS_TEXT_RE rule."""
    return str(a.get("actionType") or "").upper() == "RIGHTS" or is_rights_text(a.get("purpose"))


def rights_ex_dates(raw: list[dict], other_events: list[dict] | None) -> list[dict]:
    """G211 (flag-only): every rights ex-date inside (first, last] of the stored bars, with its NSE text(s).
    -> [{"ex_date", "status": "UNADJUSTED", "purpose"}] sorted; the caller flags RIGHTS_UNADJUSTED <ex_date>."""
    if not raw:
        return []
    by: dict[str, list[str]] = {}
    for a in other_events or []:
        ex = str(a.get("exDate") or "")[:10]
        if ex and is_rights_event(a) and raw[0]["date"] < ex <= raw[-1]["date"]:
            p = " ".join(str(a.get("purpose") or "").split())
            if p not in by.setdefault(ex, []):
                by[ex].append(p)
    return [{"ex_date": ex, "status": "UNADJUSTED", "purpose": "; ".join(ps)[:200]} for ex, ps in sorted(by.items())]


def rights_terms(purpose: str | None) -> dict | None:
    """Ratio and issue price of one NSE rights text. -> None when the text is not about rights, else
    {"new": R, "held": N, "issue_price": S or None, "price_basis": ISSUE_PRICE | PREMIUM_PLUS_FACE_VALUE | None,
     "missing": [...]} - S only when the text gives it whole (never a premium alone)."""
    text = purpose or ""
    if not is_rights_text(text):
        return None
    m, pm, fv = RIGHTS_RATIO_RE.search(text), _rights_price(text), RIGHTS_FACE_VALUE_RE.search(text)
    fvs = {float(x) for x in RIGHTS_FACE_VALUE_RE.findall(text)}
    out = {"new": None, "held": None, "issue_price": None, "price_basis": None, "missing": []}
    if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
        out["new"], out["held"] = int(m.group(1)), int(m.group(2))
    else:
        out["missing"].append("ratio")
    if not pm:
        out["missing"].append("issue_price")
    elif not pm.group(1):
        out["issue_price"], out["price_basis"] = float(pm.group(2)), "ISSUE_PRICE"
    elif len(fvs) > 1:
        out["missing"].append("face_value (two different face values in the text)")
    elif fv:
        out["issue_price"], out["price_basis"] = float(pm.group(2)) + float(fv.group(1)), "PREMIUM_PLUS_FACE_VALUE"
    else:
        out["missing"].append("face_value")
    if out["missing"]:
        out["issue_price"] = out["price_basis"] = None
    return out


def rights_factor_events(raw: list[dict], other_events: list[dict] | None,
                         tol: float = PREV_CLOSE_TOL) -> tuple[list[dict], list[dict]]:
    """G211: the rights-issue price factors of one stored raw series. PURE - NOT called by the store (flag-only ruling
    above); kept tested for the reviewed path.

    For each rights ex-date T inside (first, last] of the bars: P = the last raw close before T; the bar on T must
    exist and its own previous close must equal P (adjacent bars, as store.residuals); R:N and S from rights_terms.
    TERP = (N x P + R x S) / (N + R); factor = TERP / P. S >= P: the rights take nothing off the price (NO_DISCOUNT,
    no factor, no flag). Any missing input, or two different texts on one ex-date: UNADJUSTED (factor 1.0; the
    caller flags RIGHTS_UNADJUSTED <T>). -> (events [{"exDate", "actionType": RIGHTS_PRICE_FACTOR, "factor",
    "purpose"}] for store.adjust / store.residuals, rows [{"ex_date", "status", "factor", "terp", "t1_close",
    "issue_price", "price_basis", "ratio", "purpose", "reason"}])."""
    if not raw:
        return [], []
    by: dict[str, list[str]] = {}
    for a in other_events or []:
        ex = str(a.get("exDate") or "")[:10]
        if ex and is_rights_event(a) and raw[0]["date"] < ex <= raw[-1]["date"]:
            p = " ".join(str(a.get("purpose") or "").split())
            if p not in by.setdefault(ex, []):
                by[ex].append(p)
    events, rows = [], []
    for ex, purposes in sorted(by.items()):
        row = {"ex_date": ex, "status": "UNADJUSTED", "factor": 1.0, "terp": None, "t1_close": None,
               "issue_price": None, "price_basis": None, "ratio": None, "purpose": "; ".join(purposes)[:200],
               "reason": None}
        rows.append(row)
        if len(purposes) > 1:
            row["reason"] = "two different rights texts on one ex-date"
            continue
        t = rights_terms(purposes[0]) or {"missing": ["ratio", "issue_price"]}
        if t["missing"]:
            row["reason"] = "not in NSE's text: " + ", ".join(t["missing"])
            continue
        prev = next((b for b in reversed(raw) if b["date"] < ex), None)
        cur = next((b for b in raw if b["date"] >= ex), None)
        p = _num(prev.get("close")) if prev else None
        pc = _num(cur.get("prev_close")) if cur else None
        row.update(ratio=f"{t['new']}:{t['held']}", issue_price=t["issue_price"], price_basis=t["price_basis"], t1_close=p)
        if not p or p <= 0 or pc is None or abs(pc - p) > tol:
            row["reason"] = "no adjacent bars around the ex-date (the ex-date bar's previous close is not the T-1 close)"
            continue
        s, r, n = t["issue_price"], t["new"], t["held"]
        if s >= p:
            row.update(status="NO_DISCOUNT", reason="issue price at or above the T-1 close")
            continue
        terp = (n * p + r * s) / (n + r)
        f = terp / p
        row.update(status="ADJUSTED", factor=round(f, 6), terp=round(terp, 4))
        events.append({"exDate": ex, "actionType": RIGHTS_EVENT, "factor": f, "purpose": purposes[0]})
    return events, rows


def unadjusted_cash_events(raw: list[dict], dividend_events: list[dict] | None, other_events: list[dict] | None,
                           min_share: float, reviewed_dates=()) -> list[dict]:
    """G140 (B2-3): DIVIDEND and RIGHTS (actionType RIGHTS, or OTHER with a rights text - G235) ex-dates the price
    series is NOT adjusted for (only SPLIT / BONUS are, nse_mcp.adjust_for_corporate_actions) whose AMOUNT - read from NSE's corporate-action text, never from the price
    move - is at least `min_share` of the raw T-1 close. Dividends of one ex-date are added. An amount that cannot
    be read is returned with share None (fail closed: the stop-loss is not trusted across it). A date in
    `reviewed_dates` (a reviewed price-factor row applied by the store) is not returned.
    -> [{"ex_date", "kind": DIVIDEND | RIGHTS, "share": float | None, "t1_close", "purpose", "purposes"}] sorted by
    date (purposes = every NSE text of that ex-date and kind, G158 reads each one)."""
    if not raw:
        return []
    by: dict[tuple, dict] = {}
    for a in list(dividend_events or []) + list(other_events or []):
        kind = str(a.get("actionType") or "").upper()
        # G235 (ST13-B2-6): NSE's MCP lists rights as actionType OTHER (every rights row in the market-data store,
        # read 18 Dec 2026: 15 'Rights R:N @ ...' rows, all OTHER, none RIGHTS) - the strict rights-text rule of
        # is_rights_event decides, as for the G211 flag; a dividend with a spelling mistake (P6-8) is one too; any other OTHER row is
        # not a cash event.
        if kind == "OTHER" and is_rights_event(a):
            kind = "RIGHTS"
        elif is_dividend_event(a):
            kind = "DIVIDEND"
        ex = str(a.get("exDate") or "")[:10]
        if kind not in ("DIVIDEND", "RIGHTS") or not ex or ex in set(reviewed_dates):
            continue
        if not (raw[0]["date"] < ex <= raw[-1]["date"]):
            continue
        by.setdefault((ex, kind), []).append(a.get("purpose"))
    out = []
    for (ex, kind), purposes in sorted(by.items()):
        prev = next((b for b in reversed(raw) if b["date"] < ex), None)
        p = _num(prev.get("close")) if prev else None
        if not p or p <= 0:
            continue
        if kind == "DIVIDEND":
            amts = [dividend_amount(x) for x in purposes]
            share = None if any(a is None for a in amts) else sum(amts) / p
        else:
            effs = [rights_price_effect(x, p) for x in purposes]
            share = None if any(e is None for e in effs) else sum(effs)
        if share is None or share >= min_share - 1e-12:
            out.append({"ex_date": ex, "kind": kind, "share": None if share is None else round(share, 6),
                        "t1_close": p, "purpose": "; ".join(str(x) for x in purposes if x)[:200],
                        "purposes": [x for x in purposes]})
    return out
