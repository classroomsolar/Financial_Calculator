"""Batch 5 (points 4, 5 and 8; D216, D217, D220, D240): which companies the daily check follows, and what the night job adds for the list of
all companies.

THE SWITCH is `companies.active` in engine/config/model.json: "nifty500" (today) or "all" (Batch 9). It decides three things at once: the
list, the price stores and the trading rule. The 500: nifty500.csv, branch market-data, the lowest 10% go. All: the list of
all_companies.py, the stores of market-data AND market-data-all, Rs 5 crore a day. Nothing else in the engine asks which one it is.

THE LIST OF ALL COMPANIES is made new every night (a company listed today must not wait for a person) and kept on branch
market-data-all: all_companies.csv + all_companies_manifest.json. choice() takes that one when it is whole and not older than the
committed one of engine/config/universe/, else the committed one, and says so.
  first_quotes.json   NSE's first session and first previous close of every symbol nobody knows yet, asked once and kept. With the last
                      closes of the two stores a new symbol of an old company is named the same night (audit 1, P7-2, D254 (4)).

CLI (used by .github/scripts/all_companies_night.sh and the workflows):
  python engine/universe/companies.py active                                         prints nifty500 | all
  python engine/universe/companies.py first-quotes --symbols CSV --list CSV --out JSON   asks NSE; keeps what is there already
  python engine/universe/companies.py sme --out JSON                                 NSE's own list of SME shares, for all_companies.py --sme
  python engine/universe/companies.py outside --list CSV --out CSV                   the companies outside the 500, for backfill.py
  python engine/universe/companies.py coverage --list CSV --store DIR                writes DIR/coverage.csv, one row per company
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from universe import all_companies, constituents, store  # noqa: E402

MODEL = ENGINE / "config" / "model.json"
SECOND = "market-data-all"                         # the branch, and the folder of its checkout beside .data/market-data
NAMES = ("nifty500", "all")
MAX_AGE_DAYS = 10                                  # an older list of the night is still used, and said to be old
MAX_NAMED = 40                                     # waiting symbols named in latest.json (the count is always whole)
COVERAGE_COLUMNS = ["symbol", "company_name", "status", "first_date", "last_date", "sessions", "starts_late", "sme_until", "missing_sessions",
                    "days_without_trade", "corporate_actions", "flags", "error"]


def active(model: dict | None = None, override: str | None = None) -> str:
    """The name of the set in use; an unknown word stops the run (it would silently follow the wrong companies)."""
    model = json.loads(MODEL.read_text(encoding="utf-8")) if model is None else model
    name = override or (model.get("companies") or {}).get("active") or "nifty500"
    if name not in NAMES:
        raise ValueError(f"companies.active is {name!r}, expected one of {NAMES}")
    return name


def checked_list(folder) -> tuple[Path | None, dict, str | None]:
    """The night's list in `folder` -> (file, its manifest, None), or (None, {}, why it is not used)."""
    f, m = Path(folder) / all_companies.OUT.name, Path(folder) / all_companies.MANIFEST.name
    try:
        man = json.loads(m.read_text(encoding="utf-8"))
        if constituents.sha256(f.read_bytes()) != man["sha256"]:
            return None, {}, f"{f.name} is not the file its manifest speaks of"
        if len(all_companies.read_rows(f)) < all_companies.MIN_COMPANIES:
            return None, {}, f"{f.name} has too few companies"
        return f, man, None
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, {}, f"{f.name} not readable ({type(e).__name__})"


def choice(model: dict, override: str | None = None, second_store=None, today: dt.date | None = None) -> dict:
    """-> {"name", "universe_csv", "more_stores", "min_value_rs", "text", "status"} for run_daily. status = pipeline_status entry of
    the list of all companies (None for the 500)."""
    name = active(model, override)
    if name == "nifty500":
        return {"name": name, "universe_csv": constituents.CONFIG_DIR / "nifty500.csv", "more_stores": [], "min_value_rs": None,
                "text": model.get("universe"), "status": None}
    cfg = model["companies"]["all"]
    limit = float(cfg["min_avg_daily_value_rs"])
    if not limit > 0:
        raise ValueError("companies.all.min_avg_daily_value_rs must be above 0")
    own_man = json.loads(all_companies.MANIFEST.read_text(encoding="utf-8"))
    f, man, why = checked_list(second_store) if second_store else (None, {}, "no second store given")
    if f is not None and str(man.get("asof") or "") < str(own_man["asof"]):
        f, why = None, f"the list of the night ({man.get('asof')}) is older than the committed one ({own_man['asof']})"
    if f is None:
        f, man = all_companies.OUT, own_man
    if not why and today and (today - dt.date.fromisoformat(man["asof"])).days > MAX_AGE_DAYS:
        why = f"it was not made new for more than {MAX_AGE_DAYS} days"
    waiting = list((man.get("left_out") or {}).get("waiting") or [])
    status = {"status": "stale" if why else "ok", "error": f"the list of {man['asof']} is used: {why}" if why else None,
              "asof": man["asof"], "companies": man["companies"], "not_known_yet": waiting[-MAX_NAMED:], "not_known_yet_count": len(waiting),
              "without_industry": len(man.get("no_industry") or []), "left_tonight": list(man.get("left_the_list") or []),
              "rename_to_review": [{k: r.get(k) for k in ("old", "new", "first_new_session")} for r in man.get("rename_to_review") or []]}
    return {"name": name, "universe_csv": f, "more_stores": [Path(second_store)] if second_store else [], "min_value_rs": limit,
            "text": cfg["text"], "status": status}


def rename_note(status: dict | None) -> str | None:
    """The line for the list when a company seems to have a new symbol that no reviewed row names yet."""
    rows = (status or {}).get("rename_to_review") or []
    if not rows:
        return None
    return ("New NSE symbol, not joined yet: " + ", ".join(f"{r['old']} is now {r['new']}" for r in rows[:5])
            + (f" and {len(rows) - 5} more" if len(rows) > 5 else "") + ". Until a person has looked, the company has no price here under its old symbol: "
            "no Buy and no Sell comes from that.")[:400]


# ---------------------------------------------------------------- the night
def first_quotes(waiting: list[str], known: dict, history, log=print) -> dict:
    """{symbol: {"date", "prev_close"}} of the waiting symbols: kept when known, else the oldest row of NSE's last three months. A lookup
    that fails is asked again the next night. history(symbol) -> rows with date and prevClose."""
    out = {s: known[s] for s in waiting if s in known}
    for s in waiting:
        if s in out:
            continue
        try:
            rows = sorted((r for r in history(s) if r.get("date")), key=lambda r: r["date"])
        except Exception as e:  # noqa: BLE001 - one symbol without an answer never stops the night
            log(f"first quote of {s}: no answer ({type(e).__name__}: {str(e)[:100]}); asked again next time")
            continue
        if rows and isinstance(rows[0].get("prevClose"), (int, float)):
            out[s] = {"date": rows[0]["date"], "prev_close": rows[0]["prevClose"]}
    return out


def waiting_symbols(symbols_csv, asof: str) -> list[str]:
    from universe import symbol_master
    _, rep = all_companies.build(symbol_master.read_csv(symbols_csv), asof=asof, **all_companies.committed_inputs())
    return rep["left_out"]["waiting"]


MIN_SME = 400                                      # 573 on 29 Dec 2026; far fewer = a broken answer


def sme_shares(call) -> dict:
    """NSE's own list of SME shares (cm_get_sme_stocks, asked letter by letter, at most 500 rows an answer)."""
    from universe.symbol_master import PAGE_MAX
    out, read_at = {}, ""
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
        data = call("cm_get_sme_stocks", {"limit": PAGE_MAX, "symbolFilter": c})
        rows = data.get("stocks") if isinstance(data, dict) else None
        if rows is None and isinstance(data, dict) and data.get("returned") == 0:
            rows = []                                                       # no share begins with this letter
        if not isinstance(rows, list) or data.get("segment") != "SME" or len(rows) >= PAGE_MAX:
            raise ValueError(f"cm_get_sme_stocks({c}): no whole list of the SME segment")
        out.update({r["symbol"]: r["series"] for r in rows})
        read_at = data.get("updatedAt") or read_at
    if len(out) < MIN_SME:
        raise ValueError(f"only {len(out)} SME shares")
    return {"read_at": read_at, "stocks": dict(sorted(out.items()))}


def outside(path) -> list[dict]:
    return [r for r in all_companies.read_rows(Path(path)) if r["in_nifty500"] != "yes"]


def coverage(st, rows: list[dict], report: dict | None = None) -> tuple[list[dict], dict]:
    """One row per company of the store (first and last day, sessions, gaps, corporate actions, flags) and the counts."""
    st = Path(st)
    man = store.load_json(st / "manifest.json", {"symbols": {}})
    gaps = (report if report is not None else store.load_json(st / "coverage_report.json", {})).get("gaps") or {}
    out = []
    for r in rows:
        e, g = man["symbols"].get(r["symbol"]) or {}, gaps.get(r["symbol"]) or {}
        out.append({"symbol": r["symbol"], "company_name": r["company_name"], "status": e.get("status") or "not asked",
                    "first_date": e.get("first_date") or "", "last_date": e.get("last_date") or "", "sessions": e.get("rows") or 0,
                    "starts_late": "yes" if e.get("history_starts_late") else "no" if e.get("first_date") else "",
                    "sme_until": (e.get("sme_sessions") or {}).get("last", ""),
                    "missing_sessions": g.get("missing_sessions") or 0, "days_without_trade": g.get("not_traded_sessions") or 0,
                    "corporate_actions": (e.get("corporate_actions") or {}).get("status", ""),
                    "flags": "; ".join(e.get("flags") or []), "error": e.get("error") or ""})
    need = json.loads(MODEL.read_text(encoding="utf-8"))["lookback_sessions"]
    return out, {"target_session": man.get("target_session"), "companies": len(out), "status": dict(Counter(r["status"] for r in out)),
                 "with_enough_sessions": sum(1 for r in out if r["sessions"] >= need and r["status"] == "ok"),
                 "full_five_years": sum(1 for r in out if r["starts_late"] == "no"),
                 "corporate_actions_unverified": sum(1 for r in out if r["status"] == "ok" and r["corporate_actions"] != "ok"),
                 "not_ok": [r["symbol"] for r in out if r["status"] != "ok"]}


def main(argv=None, history=None, call=None) -> int:
    ap = argparse.ArgumentParser(description="Which companies the daily check follows")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("active")
    q, s, o, c = (sub.add_parser(n) for n in ("first-quotes", "sme", "outside", "coverage"))
    s.add_argument("--out", required=True)
    q.add_argument("--symbols", required=True, help="nse_equity_symbols.csv of tonight")
    q.add_argument("--asof", required=True)
    q.add_argument("--out", required=True, help="first_quotes.json; what stands in it is kept")
    o.add_argument("--list", required=True)
    o.add_argument("--out", required=True)
    c.add_argument("--list", required=True)
    c.add_argument("--store", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "active":
        print(active())
    elif a.cmd == "first-quotes":
        if history is None:
            from sources.nse_mcp import NseMcpClient
            client = NseMcpClient()

            def history(s):
                return client.series_rows(s, 3, "today")
        known = store.load_json(Path(a.out), {})
        waiting = waiting_symbols(a.symbols, a.asof)
        got = first_quotes(waiting, known, history)
        store.save_json(Path(a.out), got)
        print(f"FIRST_QUOTES {len(waiting)} symbols nobody knows yet, {len(got)} with NSE's first quote, {len(set(got) - set(known))} new")
    elif a.cmd == "sme":
        if call is None:
            from universe.symbol_master import _client_call
            call = _client_call()
        try:
            got = sme_shares(call)
        except Exception as e:  # noqa: BLE001 - the list is then made without this check
            print(f"SME list not read: {type(e).__name__}: {str(e)[:200]}")
            return 1
        store.save_json(Path(a.out), got)
        print(f"SME {len(got['stocks'])} shares, {got['read_at']}")
    elif a.cmd == "outside":
        rows = outside(a.list)
        Path(a.out).write_text("symbol,\n" + "".join(f"{r['symbol']},\n" for r in rows), encoding="utf-8")
        print(f"{len(rows)} companies outside the 500")
    else:
        table, summary = coverage(a.store, outside(a.list))
        with open(Path(a.store) / "coverage.csv", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COVERAGE_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(table)
        print("COVERAGE " + json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
