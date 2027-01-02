"""Batch O, step O.4: an expiry date on every hand-maintained constant, and one report of what is out of date.

Families (each date lives in its own config file, next to the value; values are never changed by this):
  trading_fees    engine/config/costs_tax.json trading_costs_equity_delivery_nse   review_by (judgement) / STT valid_until
  tax_rates       engine/config/costs_tax.json capital_gains_listed_equity_and_equity_mf   valid_until = FY end
  other_rates     engine/config/costs_tax.json other_instruments (PPF quarter end, FD TDS threshold FY end)
  fund_charges    engine/config/costs_tax.json index_fund_tax_shadow (TER, exit loads): one row, the earliest end
  cash_yield      engine/config/costs_tax.json risk_free_and_cash_yield (91-day T-bill: 91 days)
  holiday_list    engine/config/nse_holidays.json valid_until per year (31 Dec of that year). Only the CURRENT
                  calendar year counts (B4-7): a list of a year that is over is history (never expired); the
                  current year's list missing is a row with missing=True and the HOLIDAY_LIST_MISSING_<year> note
                  code (amber, never CONSTANT_OUT_OF_DATE, never a red health line).
  benchmarks      engine/config/benchmarks/manifest.json review_by
  quality_lists   the last day on which NSE's quality lists count: max_age_months after the later of the folder's date and the last
                  download that still matched it (S3). Not for the own score, which does not use them
  live_guard      engine/config/live_guard.json review_by: after it no live price is checked (audit 1, P8-7)
  index_lists     engine/config/index_lists/<newest>: the last day on which its lists count (max_age_months of
                  quality_lists.json, as mf_tracking._expire_lists; P8-7). Its pull request normally renews it months before

Only the entry IN FORCE on the day carries an end date (a superseded entry ends at the next entry).
expired = the day is after the earlier of valid_until / review_by. What blocks what (O.4):
  * costs_tax values: costs_tax.rate_on -> expired; trade_cost flags EXPIRED_RATE (rules.py cancels a paper fill
    instead of booking it at an old cost); cash_yield_on -> None; latest.json tax_constants.<key>.expired -> the
    website shows the value as missing (wealth_core.js tcv) and every number it feeds is missing.
  * holiday_list: the session check (O.3) uses the NSE MCP data alone (UNCHECKED) and HOLIDAY_LIST_MISSING_<year>.
  * benchmarks: latest21.benchmark_tri -> failed (the Performance comparison is not computed).
  * company_figures (Batch 7, only when model.json quality_source is own_score): the day by which the next file of June or December is
    due (manifest review_by). Its years go on counting until they are 24 months old (D237 (7)).
  * quality_lists: the S3 staleness rule (QUALITY_LISTS_STALE: no quality score, no new buys).
Every expired row becomes an amber freshness note CONSTANT_OUT_OF_DATE_<KEY> ("out of date since <date>").

CLI:  python engine/ops/expiry.py [--today YYYY-MM-DD]   -> one line per constant; exit 1 when one has no end date
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
CONFIG = ENGINE / "config"
COSTS_FAMILIES = {"trading_costs_equity_delivery_nse": "trading_fees",
                  "capital_gains_listed_equity_and_equity_mf": "tax_rates",
                  "other_instruments": "other_rates",
                  "risk_free_and_cash_yield": "cash_yield"}


def _d(x) -> dt.date:
    return x if isinstance(x, dt.date) else dt.date.fromisoformat(str(x)[:10])


def _end(e: dict) -> tuple[dt.date | None, str | None]:
    ends = [(_d(e[k]), k) for k in ("valid_until", "review_by") if e.get(k)]
    return min(ends) if ends else (None, None)


def _row(family, key, end, kind, day, source, basis=None) -> dict:
    expired = end is not None and day > end
    return {"family": family, "key": key, "end": end.isoformat() if end else None, "kind": kind,
            "expired": expired, "out_of_date_since": end.isoformat() if expired else None,
            "source_file": source, "basis": basis}


def costs_rows(costs: dict, day: dt.date) -> list[dict]:
    rows = []
    for section, family in COSTS_FAMILIES.items():
        for key, entries in (costs.get(section) or {}).items():
            if not isinstance(entries, list):
                continue
            usable = [e for e in entries if isinstance(e, dict) and e.get("effective_from")]
            inforce = [e for e in sorted(usable, key=lambda e: e["effective_from"]) if _d(e["effective_from"]) <= day]
            if not inforce:
                continue
            e = inforce[-1]
            end, kind = _end(e)
            rows.append(_row(family, key, end, kind, day, "engine/config/costs_tax.json", e.get("expiry_basis")))
    # audit #2 B3: the index funds' charges carry one entry per fund; the earliest end counts, so the reminder comes in time
    sh = costs.get("index_fund_tax_shadow") or {}
    used = [e for f in (sh.get("funds") or {}).values() if isinstance(f, dict) for e in f.values()]
    used += list((sh.get("scheme_ter") or {}).values())
    ends = [x for x in (_end(e) for e in used if isinstance(e, dict) and e.get("status") == "VERIFIED") if x[0]]
    if ends:
        end, kind = min(ends)
        rows.append(_row("fund_charges", "index_fund_charges", end, kind, day, "engine/config/costs_tax.json",
                         "TER and exit load of the index funds (index_fund_tax_shadow); the earliest end of all entries"))
    return rows


def holiday_rows(doc: dict, day: dt.date) -> list[dict]:
    """B4-7: only the list of the CURRENT calendar year matters.
      * a year before day.year: history (history=True, never expired, whatever its valid_until says);
      * the current year present: its own valid_until (31 Dec) as before;
      * the current year missing: one row missing=True, expired False, note HOLIDAY_LIST_MISSING_<year> (the session
        check O.3 then confirms sessions from the NSE MCP data alone). Dates are never guessed;
      * a later year (published in advance): listed, judged on its own valid_until."""
    rows = []
    src = "engine/config/nse_holidays.json"
    vu = doc.get("valid_until") or {}
    years = sorted(str(y) for y in (doc.get("years") or {}))
    for year in years:
        end = _d(vu[year]) if vu.get(year) else None
        r = _row("holiday_list", f"nse_holidays_{year}", end, "valid_until" if end else None, day, src,
                 doc.get("valid_until_note"))
        if year.isdigit() and int(year) < day.year:
            r.update(expired=False, out_of_date_since=None, history=True)
        rows.append(r)
    if str(day.year) not in years:
        r = _row("holiday_list", f"nse_holidays_{day.year}", None, None, day, src, doc.get("valid_until_note"))
        r.update(missing=True, note_code=f"HOLIDAY_LIST_MISSING_{day.year}")
        rows.append(r)
    return rows


def benchmark_rows(manifest: dict, day: dt.date) -> list[dict]:
    end, kind = _end(manifest)
    return [_row("benchmarks", "benchmark_files", end, kind, day, "engine/config/benchmarks/manifest.json",
                 manifest.get("expiry_basis"))]


def newest_quality_snapshot(root: Path = CONFIG / "quality_lists") -> Path | None:
    snaps = sorted(p for p in Path(root).glob("*/manifest.json") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.parent.name))
    return snaps[-1] if snaps else None


def _last_counted_day(made) -> dt.date | None:
    """The last day on which a list of the day `made` counts, by the engine's own rule (quality_lists.max_age_months). None = no date."""
    import quality_lists
    try:
        made, most = _d(made), quality_lists.load_config().get("max_age_months", 7)
    except ValueError:
        return None
    end = made
    while quality_lists._months_between(made, end + dt.timedelta(days=1)) <= most:
        end += dt.timedelta(days=1)
    return end


def quality_rows(day: dt.date, root: Path, used: dict | None = None) -> list[dict]:
    """Last audit 1, LA08-4: a folder written by the weekly refresh names no end date, so the end is worked out. used = pipeline_status
    .sources.quality_lists of the list (snapshot, verified_on): what the engine goes by. Without it the newest committed folder."""
    snap = newest_quality_snapshot(root)
    dates = [str((used or {}).get(k) or "")[:10] for k in ("snapshot", "verified_on")]
    made = max(dates) or (_load(snap) or {}).get("snapshot_date") if snap or any(dates) else None
    end = _last_counted_day(made)
    return [_row("quality_lists", "quality_list_snapshot", end, "valid_until" if end else None, day,
                 f"engine/config/quality_lists/{snap.parent.name}/manifest.json" if snap else "engine/config/quality_lists",
                 "the later of the folder's date and its last matching download + max_age_months")]


def guard_rows(doc: dict, day: dt.date) -> list[dict]:
    end, kind = _end(doc)
    return [_row("live_guard", "live_guard", end, kind, day, "engine/config/live_guard.json", doc.get("basis"))]


def index_list_rows(snap: Path, day: dt.date) -> list[dict]:
    """P8-7: the constituent lists of the fund overlap (G227, G240) say no end date; the last day on which they count is worked
    out with the engine's own rule. A snapshot without a date gives end None."""
    end = _last_counted_day((_load(snap / "manifest.json") or {}).get("snapshot_date"))
    return [_row("index_lists", "index_lists", end, "valid_until" if end else None, day,
                 f"engine/config/index_lists/{snap.name}/manifest.json", "snapshot_date + max_age_months")]


def _load(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def report(day, config: Path = CONFIG, costs: dict | None = None, quality: dict | None = None) -> list[dict]:
    """Every hand-maintained constant in force on `day` with its end date and whether it has expired. A config
    file that cannot be read gives one row with end None (reported, never skipped). quality: see quality_rows."""
    day = _d(day)
    config = Path(config)
    rows = costs_rows(costs if costs is not None else (_load(config / "costs_tax.json") or {}), day)
    hol = _load(config / "nse_holidays.json")
    rows += holiday_rows(hol, day) if hol else [_row("holiday_list", "nse_holidays", None, None, day,
                                                     "engine/config/nse_holidays.json")]
    bm = _load(config / "benchmarks" / "manifest.json")
    rows += benchmark_rows(bm, day) if bm else [_row("benchmarks", "benchmark_files", None, None, day,
                                                    "engine/config/benchmarks/manifest.json")]
    if (_load(config / "model.json") or {}).get("quality_source") == "own_score":
        end, kind = _end(_load(config / "company_figures" / "manifest.json") or {})
        rows.append(_row("company_figures", "company_figures", end, kind, day, "engine/config/company_figures/manifest.json", "D238"))
    else:
        rows += quality_rows(day, config / "quality_lists", quality)
    # P8-7: these two only when they are there (the frozen folder of the tests has neither); an unreadable file is a row without an end
    if (config / "live_guard.json").exists():
        rows += guard_rows(_load(config / "live_guard.json") or {}, day)
    lists = sorted(p.parent for p in (config / "index_lists").glob("????-??-??/manifest.json"))
    if lists:
        rows += index_list_rows(lists[-1], day)
    return rows


def note_code(row: dict) -> str:
    return ("CONSTANT_OUT_OF_DATE_" + re.sub(r"[^A-Z0-9]+", "_", row["key"].upper())).strip("_")[:61]


def note_text(row: dict) -> str:
    if row["family"] == "company_figures":
        return (f"company_figures ({row['source_file']}): the new file of yearly company figures is due since {row['out_of_date_since']} (README.md "
                "5.2 part C). The saved years go on counting until they are 24 months old.")[:400]
    what = {"trading_fees": "trading cost", "tax_rates": "tax rule", "other_rates": "rate",
            "cash_yield": "idle-cash yield", "fund_charges": "index-fund charges", "holiday_list": "NSE holiday list", "benchmarks": "benchmark files",
            "quality_lists": "quality-list snapshot", "live_guard": "limits of the live-price check",
            "index_lists": "lists of the fund overlap"}.get(row["family"], "constant")
    return (f"{row['key']} ({what}, {row['source_file']}): out of date since {row['out_of_date_since']} "
            f"({row['kind']}). Every number it feeds is shown as missing until a new dated entry is added from the "
            f"official source.")[:400]


def summary(rows: list[dict], day) -> dict:
    """pipeline_status.sources.constants_expiry: ok | stale (something expired), the expired rows, the next end."""
    day = _d(day)
    exp = [r for r in rows if r["expired"]]
    live = [r for r in rows if not r.get("history") and not r.get("missing")]
    upcoming = sorted((r["end"], r["key"]) for r in live if r["end"] and not r["expired"])
    no_end = [r["key"] for r in live if r["end"] is None]
    hol_missing = [r["note_code"] for r in rows if r.get("missing")]
    return {"status": "stale" if exp else "ok",
            "error": ("; ".join(f"{r['key']} since {r['out_of_date_since']}" for r in exp)[:400] or None),
            "asof": day.isoformat(),
            "expired": [{"family": r["family"], "key": r["key"], "since": r["out_of_date_since"], "kind": r["kind"]}
                        for r in exp],
            "next_end": {"date": upcoming[0][0], "key": upcoming[0][1]} if upcoming else None,
            "without_end_date": no_end,
            # B4-7 (additive): the current year's NSE holiday list is not in the config -> amber note, not expired
            "holiday_list_missing": hol_missing[0] if hol_missing else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--today")
    a = ap.parse_args(argv)
    day = _d(a.today) if a.today else dt.date.today()
    rows = report(day)
    for r in rows:
        state = (f"MISSING ({r['note_code']}, amber note)" if r.get("missing") else
                 f"EXPIRED since {r['out_of_date_since']}" if r["expired"] else
                 "history (past year)" if r.get("history") else ("NO END DATE" if not r["end"] else "ok"))
        print(f"{r['family']:14} {r['key']:42} {r['kind'] or '-':12} {r['end'] or '-':10}  {state}")
    return 1 if any(r["end"] is None and not r.get("missing") and not r.get("history") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
