"""Daily engine run (Step 3): latest.json schema 2.1 from the market-data store, newspaper facts, official
red flags and the paper ledger; validate it; then write it.

  python engine/run_daily.py --dry-run          # offline, SYNTHETIC data, writes engine/reports/
  python engine/run_daily.py --mode evening --persist     # after market_data: today's close; records the paper
                                                          # ledger's buys/sells/trims (fill at the next open)
  python engine/run_daily.py --mode morning --persist     # before 09:00 IST (D215): news + red flags; records
                                                          # only red-flag exits (fill at the next open after it)
  python engine/run_daily.py --mode weekly --persist      # GitHub Saturday: rank-exit list, scorecard
  python engine/run_daily.py --out /tmp/x.json  # real run written elsewhere (CI live check on PRs);
                                                # website/data/latest.json is then not touched

Data-branch checkouts (made by .github/workflows/daily_run.yml; git-ignored):
  .data/market-data   price store (engine/universe/store.py)      --store
  .data/market-data-all  prices and list of the companies outside the 500, read only when model.json companies.active is "all"
                      (engine/universe/companies.py)              --store-all
  .data/news-facts    newspaper facts (engine/news)               --news-facts
  .data/paper-ledger  model-portfolio ledger (engine/decision/ledger.py)   --ledger
  .data/news-feeds    daily headline feeds (engine/news/feeds.py)  --news-feeds  (missing -> news_feeds MISSING)
  .data/redflag-archive  official red-flag items of the last 30 days (engine/redflags/archive.py, OPS-10)
                      --redflag-archive  (missing -> red_flags_archive disabled; written only with --persist)
  .data/filings-facts NSE filing facts of the reader task's filings step (engine/redflags/filings.py)
                      --filings-facts  (missing -> red_flags_nse_filings_facts MISSING; never written here)

Today's list (W7, audit batch 5): every run adds latest.json todays_list (FINAL from the morning run, PROVISIONAL
from the evening / weekly run), stock_news and experts_themes (engine/decision/todays_list.py). CLAUDE-FREE MODE
(W9): the engine needs no Claude task. Without a news-facts checkout, without a facts file for the edition, or
when every paper FAILED, the list is still built from the quant rank (batch 6A: algo signals are research only,
Algo Lab): news MISSING, NSE filings MISSING, every row's pill 'Newspapers: not read today', and the run still
ends with the PASS line.
The summary line "todays_list ..." below and the PASS line name the list.

Exit codes: 0 written and PASS | 1 validator FAIL (nothing written, ledger untouched; errors only in optional
display fields - OPTIONAL_DISPLAY_FIELDS - are dropped with a WARNING line first, AR-E19) or the ledger could not be
appended (latest.json not written) | 2 refused (a dry run aimed at the website file, or given --store /
--news-facts / --ledger / --news-feeds / --redflag-archive / --filings-facts outside the temporary folder) |
3 no price store / universe (previous file kept).

A dry run is SYNTHETIC from end to end (audit 9 Dec 2026, CODE-09): it builds its own store, news and ledger in a
temporary folder. The four folder options are accepted only for folders inside the system temporary folder
(tests); a ledger folder a dry run writes to gets the marker file decision/ledger.py SYNTHETIC_MARK, and a real
run refuses a folder that has it. Before: `--dry-run --mode evening --ledger <real checkout>` appended 17 made-up
orders to the real paper ledger.

Order of writing (CODE-07): paper ledger first, then its side files (anchor, ranks, weekly), then latest.json -
so the public file never says "N paper orders recorded" for orders that are not in the ledger. The workflow
pushes branch paper-ledger before it commits latest.json for the same reason.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE))

import costs_tax  # noqa: E402
import validate_latest_json  # noqa: E402
from decision.calendar import load_holidays, session_dates  # noqa: E402  (OH-3: moved from build_latest)
from decision import ledger as led  # noqa: E402
from decision import latest21, pipeline, prices, redfeed  # noqa: E402
from loaders import load_model  # noqa: E402
from news import feeds as news_feeds  # noqa: E402
from sources import mf_nav  # noqa: E402
from universe import companies  # noqa: E402
from sources.nse_mcp import IST, NseMcpClient  # noqa: E402,F401  (NseMcpClient kept for callers/tests)

REPO = ENGINE.parent
DATA = REPO / ".data"
# DATA-11: the official NIFTY 50 TRI file lives in engine/config/benchmarks/ and is found through its manifest.json
# (latest21.benchmark_tri). The old constant pointed at engine/inputs/nifty50_tri.csv, a file that never existed.
BENCHMARKS_DIR = ENGINE / "config" / "benchmarks"


def _summary(doc) -> list[str]:
    st = doc["pipeline_status"]["sources"]
    fr = doc["freshness"]
    lines = [f"data_asof {doc['data_asof']} (expected session {fr['expected_session']}), regime {doc['regime']['state']}"
             f", paused {doc['paused']}, no_new_buys {fr['no_new_buys_reasons'] or 'none'}"]
    counts = {}
    for w in doc["watchlist"]:
        counts[w["decision"]] = counts.get(w["decision"], 0) + 1
    acts = {}
    for a in doc["actions"]:
        acts[f"{a['action']} {a['rule']}"] = acts.get(f"{a['action']} {a['rule']}", 0) + 1
    lines.append("watchlist " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) +
                 f" | ranked {doc['model']['ranked_count']} | MF NAVs {len(doc['mf_navs'])} | news {len(doc['news'])}")
    lines.append("actions " + (", ".join(f"{k} x{v}" for k, v in sorted(acts.items())) or "none") +
                 f" | red flags {len(doc['red_flags'])} | newspapers " +
                 " ".join(f"{p['paper']}={p['status']}" for p in doc["newspapers"]["papers"]))
    v = doc.get("actions_valid_from") or {}
    lines.append(f"actions valid {v.get('reason')}: session {v.get('session_date')} (planned "
                 f"{v.get('planned_session')}; signal close {v.get('signal_close')}; finished "
                 f"{v.get('run_finished_ist')}); paper orders fill at {v.get('paper_orders_session') or 'none'}")
    t = doc.get("todays_list")
    if isinstance(t, dict):
        ns = t["news_status"]
        top = ", ".join(f"{r['symbol']}:{(r.get('checks') or {}).get('passed')}/{(r.get('checks') or {}).get('total')}"
                        for r in t["buy"][:10])
        new = t["counts"].get("buy_new")
        lines.append(f"todays_list {t['status']} ({t['built_by_mode']}): BUY {len(t['buy'])} "
                     f"({'no New marks' if new is None else f'{new} new'}) "
                     f"[{top or 'none'}{' ...' if len(t['buy']) > 10 else ''}] (checks passed) | paper portfolio buys on "
                     f"this close (weekly check) {'yes' if t.get('weekly_check') else 'no'} | WATCH {len(t['watch'])} "
                     f"(not good enough {t['counts'].get('watch_not_good_enough', 0)}, SURVEILLANCE_SERIES "
                     f"{t['counts'].get('watch_surveillance_series', 0)}) | buy_status "
                     f"{t['buy_status']} {' '.join(t['buy_blocked_reasons'])}".rstrip()
                     + f" | news {ns['overall']} (" + " ".join(f"{x['source']}={x['status']}" for x in ns["sources"])
                     + ")" + (" | CLAUDE-FREE" if ns.get("claude_free") else "") + f" | {t['list_hash'][:19]}")
    else:
        lines.append("todays_list NOT BUILT: " + str(doc.get("todays_list_reason") or "see pipeline_status todays_list"))
    lines.append("sources " + ", ".join(f"{k}={v['status']}" for k, v in st.items()))
    return lines


def _write_json(path: Path, obj, compact=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    # audit 02-3: the public files (compact) never hold NaN / Infinity - a browser refuses such a file
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=True, allow_nan=False) if compact else \
        json.dumps(obj, indent=1, ensure_ascii=True)
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)


def previous_doc(out: Path, *, dry_run: bool) -> dict | None:
    """D195: the latest.json that is live now, read BEFORE this run writes over it - only for the "New" marks of Today's
    list. Only in a real run and only when the output is a latest.json (a check run written elsewhere compares nothing).
    Never stops the run: no file, or one that can not be read, is None (previous_list MISSING, no mark)."""
    out = Path(out)
    if dry_run or out.name != "latest.json":
        return None
    try:
        doc = json.loads(out.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as e:
        print(f"WARNING the previous {out.name} could not be read ({type(e).__name__}): no New marks on this list")
        return None


# The files that go with latest.json: kind -> (file name, the section that moves there, builder in latest21, check). price_history: SW-3d
# (G082 part 2, D129 (6)). part2: the second part of the list file (G400, P3-3), what the page does not need to open.
SIDE_FILES = {"price_history": ("price_history.json", "price_history", "price_history_doc", "validate_price_history"),
              "part2": ("latest_part2.json", "peak_staircase", "part2_doc", "validate_part2")}


def side_path(out: Path, kind: str) -> Path:
    """Where such a file goes: next to latest.json (website/data/ for the public one), else <out stem>.<file name>."""
    out, name = Path(out), SIDE_FILES[kind][0]
    return out.with_name(name) if out.name == "latest.json" else out.with_name(f"{out.stem}.{name}")


def _remove_side(out: Path, kind: str) -> None:
    """AR-W18 (Check 2): take away the file of this kind (missing = nothing to do)."""
    path = side_path(out, kind)
    path.unlink(missing_ok=True)
    path.with_suffix(path.suffix + ".tmp").unlink(missing_ok=True)


def split_side(doc: dict, kind: str) -> dict | Exception:
    """Build the file from doc, then take its section out of doc, so latest.json does not carry it too. The site pairs the files
    by data_asof AND generated_at_ist (one run writes them); any mismatch -> not available, with the reason. Returns the document
    (its section is None when the run built none), or the exception when it could not be built (write_side then says so)."""
    _, section, build, _ = SIDE_FILES[kind]
    try:
        return getattr(latest21, build)(doc)
    except Exception as e:                           # noqa: BLE001 - a side file never stops the run
        return e
    finally:
        doc.pop(section, None)


def write_side(out: Path, doc: dict, kind: str, side: dict | Exception | None = None) -> str:
    """Write one of SIDE_FILES for this latest.json (validated first). Never stops the run: any fault is a WARNING line and the file
    is not written; the site then says what is not available, with the reason (fail safe, never an older file).
    side = the document of split_side; None = built from doc here.
    AR-W18 (Check 2, D115 (9), G082): the old file is deleted BEFORE the write, so on any fault (validation or write)
    no file of an earlier data date is left beside the new latest.json."""
    name, section, build, check = SIDE_FILES[kind]
    path = side_path(out, kind)
    try:
        _remove_side(out, kind)
        if isinstance(side, Exception):
            raise side
        side = side if side is not None else getattr(latest21, build)(doc)
        errs = getattr(validate_latest_json, check)(side, latest=doc)
        if errs:
            return f"WARNING {name} not written ({len(errs)} problem(s): {errs[0][:160]}); old file removed"
        _write_json(path, side, compact=True)
        rows = side.get(section) or {}
        return (f"{name} written: {path} ({len(rows.get('closes') or rows.get('symbols') or {})} symbols x "
                f"{len(rows.get('dates') or [])} sessions)")
    except Exception as e:                           # noqa: BLE001 - a side file never stops the run
        try:
            _remove_side(out, kind)
        except OSError:
            pass                                     # check_side_asof tries again at publish
        return f"WARNING {name} not written ({type(e).__name__}: {str(e)[:160]}); the run continues"


def check_side_asof(out: Path, doc: dict, kind: str) -> str | None:
    """AR-W18 (Check 2): the publish check - a side file beside latest.json must carry latest.json's
    data_asof; another date (or an unreadable file) is removed with a WARNING line. None = nothing to say."""
    name, path = SIDE_FILES[kind][0], side_path(out, kind)
    if not path.exists():
        return None
    try:
        got = json.loads(path.read_text(encoding="utf-8")).get("data_asof")
        why = None if got == doc.get("data_asof") else f"data_asof {got} != latest.json {doc.get('data_asof')}"
    except (OSError, ValueError, AttributeError) as e:
        why = f"unreadable ({type(e).__name__})"
    if why is None:
        return None
    try:
        _remove_side(out, kind)
    except OSError as e:
        return f"WARNING {name} {why} and NOT removed ({type(e).__name__}: {e})"
    return f"WARNING {name} removed: {why} (AR-W18: never a stale file beside latest.json)"


def write_list_files(out: Path, doc: dict) -> list[str]:
    """The list and the files that go with it. Those come first: when the second part cannot be written, the list itself says so
    (sources.peak_staircase failed), because then the stop from the highest close is checked only in part (P3-3)."""
    lines = []
    for kind, (_, section, _, _) in SIDE_FILES.items():
        built = isinstance(doc.get(section), dict)
        line = write_side(out, doc, kind, split_side(doc, kind))
        lines.append(line)
        if kind == "part2" and built and line.startswith("WARNING"):
            src = doc["pipeline_status"]["sources"]
            src["peak_staircase"] = {**(src.get("peak_staircase") or {"asof": None}), "status": "failed", "error": line[8:208]}
    _write_json(out, doc, compact=True)
    return lines + [x for x in (check_side_asof(out, doc, k) for k in SIDE_FILES) if x]


def write_own_money(out: Path, today: dt.date) -> str | None:
    """G268 / G269 (D178): own_money.json (NIFTY 50 TRI values and fund TERs, public) beside the website's latest.json; no other
    output gets one (None). Never stops the run: on any fault the file of before stays - its values do not change with
    time and it names its own last date - and a WARNING line says so."""
    out = Path(out)
    if out.name != "latest.json":
        return None
    try:
        from decision import own_money
        doc = own_money.build(today=today)
        errs = own_money.validate(doc)
        if errs:
            return f"WARNING own_money.json not written ({len(errs)} problem(s): {errs[0][:160]}); the file of before stays"
        _write_json(out.with_name(own_money.FILE_NAME), doc, compact=True)
        t = doc["tri"]
        return f"own_money.json written: TRI {t['status']} {t['first_date']} to {t['last_date']}" + (f" ({t['reason']})" if t["reason"] else "")
    except Exception as e:                           # noqa: BLE001 - a side file never stops the run
        return f"WARNING own_money.json not written ({type(e).__name__}: {str(e)[:160]}); the file of before stays"


# AR-E19 (Check 2, D120 (8)-(9), D111 (10)): the OPTIONAL DISPLAY fields of latest.json. A validator FAIL whose every
# error touches only these fields must not stop the whole list: the fields are dropped with a WARNING line and the
# doc is validated again (publish_gate). Any other error still fails the run and nothing is written.
# Field -> the words that name it in a validator message (the JSON key itself; contract paths use the same keys).
OPTIONAL_DISPLAY_FIELDS = {
    "sector_trend": ("sector_trend",),
    "case_against": ("case_against_skipped", "case_against"),
    "filing_match": ("filing_match_reason", "filing_match", "filing_ref"),
    "live_prices": ("live_prices",),
    # DH-2b (lead review I1): the order-helper data. nse_tick_size (the tick table in tax_constants) comes before
    # order_helpers so that a message naming the table (its key contains 'nse_tick') is about the table itself.
    "nse_tick_size": ("nse_tick_size",),
    "order_helpers": ("order_helper_skipped", "order_helpers", "lows_10", "atr14", "store_date", "nse_tick"),
    "month_end_closes": ("month_end_closes",),
    "market_context": ("market_context",),            # MG-2 (G114): the display-only market context
    "mf_review": ("mf_review",),                      # RN-5 (G155, G071 page, G132): the MF review block
    # DH-4 (G167): the setup grade (re-derived from sector_trend / case_against, so a drop of either above can expose
    # it - the next round drops the grade too; the site then shows no grade and the switch reads OFF)
    "setup_grade": ("setup_grade_config", "setup_grade"),
    # BL-2 (D195): the New marks. A drop leaves the list with no mark and the note that says so (todays_list.drop_new_marks)
    "new_mark": ("previous_list", "is_new", "buy_new"),
    # Audit 02-12 / 02-9: facts shown next to the list that can make no wrong BUY or SELL. _drop_display_field says
    # what is left out, or put back from its own source file.
    "scorecard": ("scorecard[",),
    "call_levels": ("call_levels",),
    "mf_navs": ("mf_navs[",),
    "paper_clock": ("paper_clock",),
    "peak_staircase": ("peak_staircase",),
    "weekly_ranks": ("weekly_ranks",),                # P12-2 (D250): without it a weak rank of the week is Watch, as before
    "headline_link": ("headline_link",),
    "news_basis": ("news_basis",),
    "filings_basis": ("filings_basis",),
    "tax_constants": ("published_rates", "$.tax_constants.values: "),     # never the tick table's own messages
    "honesty": ("todays_list.honesty",),
    "hard_rules": ("rules.hard_rules",),
    "unknown_section": ("unknown_section",),
    # audit 11-3 / 02-8: one number of a displayed fact outside its limits (a misread price, a negative page count)
    "one_value": ("one_value", " is below the minimum ", " is above the maximum "),
}
_SOURCE_OF_FIELD = {"sector_trend": "sector_trend", "filing_match": "filings_link", "live_prices": "live_prices",
                    "order_helpers": "order_helpers", "month_end_closes": "month_end_closes",
                    "mf_review": "mf_review", "market_context": "market_context", "peak_staircase": "peak_staircase",
                    "weekly_ranks": "weekly_ranks"}
_AUDIT_02_FIELDS = ("scorecard", "call_levels", "mf_navs", "paper_clock", "headline_link", "news_basis", "filings_basis",
                    "tax_constants", "honesty", "hard_rules", "unknown_section", "one_value")


def display_field_of(err: str) -> str | None:
    """AR-E19: the optional display field a validator message is about, else None (= a core error).
    The validator returns plain strings ("FAIL <where>: <what>"), so the rule is: the FIRST key of
    OPTIONAL_DISPLAY_FIELDS named in the message is the field (the place comes before the problem in every message,
    e.g. 'todays_list row X: case_against SECTOR_AGAINST ... sector_trend tag' is about case_against). Keys are
    lower case with underscores, so a symbol or a sentence never matches by accident. The final word is always the
    full validator run after the drop, so a wrong match can only drop a display field, never publish a bad doc."""
    best = None
    for field, keys in OPTIONAL_DISPLAY_FIELDS.items():
        for k in keys:
            i = err.find(k)
            if i >= 0 and (best is None or i < best[0]):
                best = (i, field)
    return best[1] if best else None


def _rehash_todays_list(doc: dict) -> None:
    """Recompute todays_list.list_hash (and its pipeline_status copy) after any in-place edit of the list's content."""
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else None
    if t is None:
        return
    from decision import todays_list as tl_mod
    t["list_hash"] = tl_mod.recompute_hash(t)
    st_tl = ((doc.get("pipeline_status") or {}).get("sources") or {}).get("todays_list")
    if isinstance(st_tl, dict) and "list_hash" in st_tl:
        st_tl["list_hash"] = t["list_hash"]


def _skip_peaks(doc: dict, errors: list[str]) -> bool:
    """P3-3: a fault in the highest closes of some stocks takes only those out (they go to `skipped` with the reason, and the site
    then says for them that this stop is checked in part); every other stock keeps its Sell from the 20% stop. False = a fault of
    the block itself."""
    b = doc.get("peak_staircase") if isinstance(doc.get("peak_staircase"), dict) else {}
    syms = b.get("symbols") if isinstance(b.get("symbols"), dict) else {}
    named = [re.search(r"peak_staircase(?: |\.symbols\.)([^\s.:\[]+)", e) for e in errors]
    if not named or not isinstance(b.get("skipped"), dict) or any(m is None or m.group(1) not in syms for m in named):
        return False
    for sym, e in {m.group(1): e for m, e in zip(named, errors)}.items():
        syms.pop(sym)
        b["skipped"][sym] = f"NOT_PLAUSIBLE: {e}"[:200]
    src = ((doc.get("pipeline_status") or {}).get("sources") or {}).get("peak_staircase")
    if isinstance(src, dict):
        src.update(symbols=len(syms), skipped=len(b["skipped"]))
    return True


def _drop_display_field(doc: dict, field: str, why: str, errors: list[str] = ()) -> None:
    """Take one optional display field out of the whole doc - the same shape the engine publishes when that step
    fails (no field, no rule line, its source 'failed'). errors = all of this round about the field."""
    if field == "peak_staircase" and _skip_peaks(doc, list(errors)):
        return
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else None
    keys = list(OPTIONAL_DISPLAY_FIELDS[field])
    if field in ("live_prices", "month_end_closes", "mf_review", "market_context", "peak_staircase", "weekly_ranks"):
        doc.pop(field, None)
    elif field in _AUDIT_02_FIELDS:
        _drop_audit_02(doc, field, why, t)
    elif field == "new_mark":
        from decision import todays_list as tl_mod
        tl_mod.drop_new_marks(doc)
    elif field == "nse_tick_size":
        vals = (doc.get("tax_constants") or {}).get("values")
        if isinstance(vals, dict):
            vals.pop("nse_tick_size", None)
    elif field == "filing_match":
        for r in doc.get("red_flags") or []:
            for k in keys:
                if isinstance(r, dict):
                    r.pop(k, None)
        sn = doc.get("stock_news") if isinstance(doc.get("stock_news"), dict) else {}
        for s in (sn.get("symbols") or {}).values():
            for n in (s or {}).get("company_news") or [] if isinstance(s, dict) else []:
                for k in keys:
                    if isinstance(n, dict):
                        n.pop(k, None)
    elif t is not None:
        for r in (t.get("buy") or []) + (t.get("watch") or []):
            for k in keys:
                if isinstance(r, dict):
                    r.pop(k, None)
        if isinstance(t.get("rules"), dict):
            t["rules"].pop(field, None)
        if field == "setup_grade":
            t.pop("setup_grade_config", None)
    if t is not None and field in ("sector_trend", "case_against", "order_helpers", "setup_grade", "new_mark"):
        _rehash_todays_list(doc)
    src = _SOURCE_OF_FIELD.get(field)
    sources = (doc.get("pipeline_status") or {}).get("sources")
    if src and isinstance(sources, dict):
        old = sources.get(src) if isinstance(sources.get(src), dict) else {"asof": None}
        sources[src] = {**old, "status": "failed", "error": f"dropped at publish (AR-E19): {why}"[:200]}


def _drop_audit_02(doc: dict, field: str, why: str, t: dict | None) -> None:
    """_drop_display_field for the audit 02-9 / 02-12 fields: only the part at fault goes. Bad rows are left out, a
    tax constant or honesty line is written again from its own config file, news that contradicts itself is 'not read'."""
    from decision import calendar as cal, todays_list as tl_mod
    v = validate_latest_json
    day = str(doc.get("generated_at_ist") or "")[:10]
    if field == "scorecard":
        doc["scorecard"] = []
    elif field == "call_levels":
        for _, c in v.call_rows(doc):
            if v.bad_call_levels(c):
                c.update(target=None, stop_loss=None)
    elif field == "mf_navs":
        rows = [n for n in doc.get("mf_navs") or [] if isinstance(n, dict) and not v.bad_nav(n, day)]
        doc["mf_navs"] = rows if len(rows) < len(doc.get("mf_navs") or []) else []
    elif field == "paper_clock":
        doc["performance"]["paper_clock"] = {"schema": "paper-clock-1", "status": "FAILED", "asof": doc.get("data_asof"),
                                             "reason": f"paper clock dropped at publish (AR-E19): {why}"[:240]}
    elif field == "headline_link":
        doc["news"] = [n for n in doc.get("news") or [] if str(n.get("link") or "").startswith("https://")]
    elif field == "news_basis":
        tl_mod.without_news(doc, cal.edition_date(day, holidays=load_holidays()).isoformat(), why[17:])
        for f in ("case_against", "setup_grade"):            # their news lines came from the same papers
            _drop_display_field(doc, f, why)
        _rehash_todays_list(doc)
    elif field == "filings_basis":
        tl_mod.filings_not_today(doc, why)
        _rehash_todays_list(doc)
    elif field == "tax_constants":
        nts = ((doc.get("tax_constants") or {}).get("values") or {}).get("nse_tick_size") or {}
        doc["tax_constants"] = latest21.tax_constants_for(doc["data_asof"], costs_tax.load_constants(),
                                                          order_day=nts.get("resolved_for"))
    elif field == "one_value":                               # every such value of this round, not only the first
        for e in v.validate(doc, require_version="2.1"):
            if display_field_of(e) == "one_value":
                v.drop_one_value(doc, e)
        _rehash_todays_list(doc)
    elif field == "unknown_section":
        known = json.loads(v.CONTRACT.read_text(encoding="utf-8"))["properties"]
        for k in [k for k in doc if k not in known]:
            doc.pop(k)
    elif t is not None and field == "honesty":
        t["honesty"] = tl_mod.honesty_block(tl_mod.load_verdict(), doc.get("algo"))
    elif t is not None and field == "hard_rules":
        t["rules"]["hard_rules"] = list(tl_mod.HARD_RULES)
        _rehash_todays_list(doc)


def publish_gate(doc: dict) -> tuple[list[str], list[str]]:
    """AR-E19 (Check 2): validate the doc; when every error is about an optional display field
    (OPTIONAL_DISPLAY_FIELDS), drop those fields (WARNING line each: the field and its first error) and validate
    again - a drop can expose the next display error (a SECTOR_AGAINST line without its sector_trend), so at most one
    round per field. -> (errors left, warning lines). errors [] = publish; any core error -> returned unchanged,
    nothing dropped in that round."""
    lines, dropped = [], set()
    n_paths = validate_latest_json.scrub_absolute_paths(doc, REPO)      # OH-4 A: never a runner path in the public file
    if n_paths:
        _rehash_todays_list(doc)      # audit Q1B I1: a scrubbed row text changes the list content -> new hash, never a core FAIL
        lines.append(f"WARNING {n_paths} text(s) held an absolute file path (a runner or temp folder); made repo-relative "
                     f"before publishing (OH-4 A, G082)")
    for _ in range(len(OPTIONAL_DISPLAY_FIELDS) + 1):
        errors = validate_latest_json.validate(doc, require_version="2.1")
        if not errors:
            return [], lines
        fields = [display_field_of(e) for e in errors]
        if None in fields or dropped & set(fields):
            return errors, lines
        for f in dict.fromkeys(fields):
            mine = [e for e, g in zip(errors, fields) if g == f]
            lines.append(f"WARNING optional display field {f} dropped (AR-E19): {len(mine)} validator error(s), "
                         f"first: {mine[0][:300]}")
            _drop_display_field(doc, f, mine[0], mine)
            dropped.add(f)
    return validate_latest_json.validate(doc, require_version="2.1"), lines


def rebuild_without(doc: dict, errors: list[str], lines: list[str]) -> set:
    """audit 1 (P3-9, P3-11): what the list must be built again without, because the gate took it out of the file but something else
    still rests on it: ranks moved by a refused scorecard, or a red-flag check that has no source left once today's papers go (then no
    new buys, rule S7; before, the whole list was refused and the old one stayed)."""
    out = set()
    if any(ln.startswith("WARNING optional display field scorecard dropped") for ln in lines) and any(
            str(f).startswith("SCORECARD_TILT") for w in doc.get("watchlist") or [] for f in w.get("flags") or []):
        out.add("scorecard")
    if any(ln.startswith("WARNING optional display field news_basis dropped") for ln in lines) and any(
            "RED_FLAG_CHECK_INCOMPLETE" in e for e in errors):
        out.add("papers")
    # last audit 1 (LA02-3): a fault in the algo part costs the algo part, never the list; every Buy then says that the exit signals are missing
    core = [e for e in errors if display_field_of(e) is None]
    if core and all(re.match(r"FAIL (contract \$\.)?algo\b", e) for e in core):
        out.add("algo")
    return out


DRY_RUN_FOLDER_FLAGS = (("--store", "store"), ("--news-facts", "news_facts"), ("--ledger", "ledger"),
                        ("--news-feeds", "news_feeds"), ("--redflag-archive", "redflag_archive"),
                        ("--filings-facts", "filings_facts"))


def check_prices(doc: dict, checked: str, *, ticks: dict | None = None, dry_run: bool = False, earlier: dict | None = None) -> None:
    """The live prices and the live-price guard on a finished morning list, in place: by the morning run itself, and by
    engine/ops/open_check.py about 5 minutes after the open for a list from before it (audit 1, P2-6). Never raises. earlier = the
    latest.json that was live before: what its check of the same morning found stands until a newer price comes (last audit 1, LA02-2)."""
    from decision import live_quotes, todays_list as tl_mod
    lg_cfg = live_quotes.load_cfg()
    sources = doc["pipeline_status"]["sources"]
    # SW-2 (G074): one live-price snapshot of the universe for Jay's SELL / TRIM tickets (market hours only);
    # the BUY guard reuses it. A fault leaves the block out (status failed) and never stops the run.
    raw_live = {}
    try:
        lp, raw_live = live_quotes.live_prices(doc, lg_cfg, checked, fetch_bulk=live_quotes.fetch_bulk,
                                               fetch=live_quotes.fetch, dry_run=dry_run, ticks=ticks, earlier=earlier)
        doc["live_prices"] = lp
        sources["live_prices"] = {
            "status": {"CHECKED": "ok", "PARTIAL": "stale", "NOT_CHECKED": "failed"}.get(lp["status"], "disabled"),
            "error": None if lp["status"] == "CHECKED" else lp.get("reason"), "asof": lp.get("signal_close"),
            "asked": lp.get("asked"), "priced": len(lp.get("prices") or {}), "calls": lp.get("calls")}
        print(f"live prices {lp['status']}: {lp.get('reason')}")
    except Exception as e:                       # noqa: BLE001 - a display block never stops the list
        doc.pop("live_prices", None)
        raw_live = {}
        sources["live_prices"] = {
            "status": "failed", "asof": None, "error": f"live prices not built ({type(e).__name__}: {str(e)[:120]})"}
        print(f"WARNING live prices not built ({type(e).__name__}); tickets say price not checked")
    doc["todays_list"] = tl_mod.publish_guard(doc, cfg=lg_cfg, checked_ist=checked, fetch=live_quotes.fetch,
                                              dry_run=dry_run, prefetched=raw_live, earlier=earlier)
    st_tl = sources.get("todays_list")
    if isinstance(st_tl, dict) and st_tl.get("status") == "ok":
        st_tl.update(buy=doc["todays_list"]["counts"]["buy"], watch=doc["todays_list"]["counts"]["watch"],
                     list_hash=doc["todays_list"]["list_hash"])
    lg = doc["todays_list"].get("live_guard") or {}
    print(f"live-price guard {lg.get('status')}: {lg.get('reason')}"
          + (f"; moved too far: {', '.join(lg.get('moved') or [])}" if lg.get("moved") else ""))


def dry_run_refusals(a) -> list[str]:
    """CODE-09: the folder options a dry run must refuse (anything outside the system temporary folder; and a
    ledger folder that already holds a ledger no dry run wrote)."""
    tmp = Path(tempfile.gettempdir()).resolve()
    data = (REPO / ".data").resolve()     # the real data folders, even when the repo copy itself sits under tmp
    out = []
    for flag, attr in DRY_RUN_FOLDER_FLAGS:
        val = getattr(a, attr)
        if not val:
            continue
        p = Path(val).resolve()
        if p == data or data in p.parents:
            out.append(f"{flag} {val}: inside the repo's real data folder {data}")
        elif p != tmp and tmp not in p.parents:
            out.append(f"{flag} {val}: outside the temporary folder {tmp}")
        elif attr == "ledger" and (p / led.FILE).exists() and not (p / led.SYNTHETIC_MARK).exists():
            out.append(f"{flag} {val}: holds a {led.FILE} that no dry run wrote (no {led.SYNTHETIC_MARK})")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="offline run on SYNTHETIC data")
    ap.add_argument("--out", help="output path (default website/data/latest.json, or engine/reports/latest_dry_run.json)")
    ap.add_argument("--mode", choices=pipeline.MODES, help="default: from the IST time (Sat/Sun weekly, 04-13 h morning)")
    ap.add_argument("--store", help="market-data checkout (default .data/market-data)")
    ap.add_argument("--news-facts", help="news-facts checkout (default .data/news-facts)")
    ap.add_argument("--ledger", help="paper-ledger checkout (default .data/paper-ledger)")
    ap.add_argument("--news-feeds", help="news-feeds checkout or folder with news_feeds_<date>.json "
                                         "(default .data/news-feeds)")
    ap.add_argument("--redflag-archive", help="redflag-archive checkout (default .data/redflag-archive when it "
                                              "exists): official items of the 30-day lookback; new items are "
                                              "written there only with --persist, never by a dry run")
    ap.add_argument("--filings-facts", help="filings-facts checkout (default .data/filings-facts when it exists): "
                                            "NSE filing facts of the reader task; read only. Missing -> the run "
                                            "says NSE filings MISSING and carries on (W9)")
    ap.add_argument("--universe", help="universe CSV (default: the list of --companies)")
    ap.add_argument("--companies", choices=companies.NAMES, help="which companies to follow (default: model.json companies.active)")
    ap.add_argument("--quality", choices=("nse_quality_lists", "own_score"), help="the quality half for this run (default: model.json quality_source)")
    ap.add_argument("--store-all", help="market-data-all checkout, read only with the list of all companies (default .data/market-data-all)")
    ap.add_argument("--persist", action="store_true", help="append to the paper ledger (evening: fills + buy/sell/trim "
                                                           "orders; morning: fills + red-flag exits) and save "
                                                           "rank / weekly files (morning, weekly)")
    ap.add_argument("--red-flags", help="use this 2D red_flags.json instead of reading the sources (tests)")
    ap.add_argument("--red-flags-out", help="also write the 2D red-flags document here (run log)")
    ap.add_argument("--store-check", help="G272 (AR-O30): the market-data check written by engine/ops/store_verify.py "
                                          "decide --out (daily_run.yml, morning and weekly). FALLBACK_PREV -> note "
                                          "STORE_FALLBACK_PREV; NOT_VERIFIED or unreadable -> no new buys, "
                                          "STORE_NOT_VERIFIED. Not given -> no check (evening, dry run)")
    ap.add_argument("--now", help="ISO time with offset, for tests (default: now in IST)")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    mode = a.mode or pipeline.default_mode(now)
    model = load_model(ENGINE / "config" / "model.json")
    if a.quality:
        model = {**model, "quality_source": a.quality}
    holidays = load_holidays(ENGINE / "config" / "nse_holidays.json")
    costs = costs_tax.load_constants()
    rf_cfg = redfeed.load_cfg(ENGINE / "config" / "redflag_sources.json")
    nf_cfg = news_feeds.load_config()

    if a.dry_run:
        from decision import synthetic
        from sources.synthetic_mcp import synthetic_nav_get
        out = Path(a.out or ENGINE / "reports" / "latest_dry_run.json")
        if out.resolve() == (REPO / "website" / "data" / "latest.json").resolve():
            print("REFUSED: a dry run (SYNTHETIC data) never writes the public website/data/latest.json")
            return 2
        bad = dry_run_refusals(a)
        if bad:
            print("REFUSED: a dry run (SYNTHETIC data) never reads or writes a real data folder - " + "; ".join(bad)
                  + ". Leave the option out (the dry run builds its own SYNTHETIC folders), or run without "
                    "--dry-run for a real, read-only research run.")
            return 2
        asof, _ = session_dates(now, model, holidays)
        base = Path(tempfile.mkdtemp(prefix="fc_dry_"))
        syn = synthetic.build_all(base, now, holidays, start_value=float(model["paper_ledger"]["start_value_inr"]),
                                  costs=costs, asof=asof)
        kw = dict(universe_csv=a.universe or syn["universe"], store_dir=a.store or syn["store"],
                  news_dir=a.news_facts or syn["news"], ledger_dir=a.ledger or syn["ledger"],
                  fundamentals_files=syn["fundamentals"], mf_codes=["100001"], nav_get=synthetic_nav_get(asof),
                  redflag_http=synthetic.official_http(now), synthetic=True, persist=True,
                  quality_scores=(synthetic.own_scores if model["quality_source"] == "own_score" else synthetic.quality_scores)(
                      [r["symbol"] for r in synthetic.universe_rows()], now.date()),
                  news_feeds_dir=a.news_feeds or news_feeds.write(
                      news_feeds.synthetic_doc(nf_cfg, date=now.date(), now=now, holidays=holidays),
                      base / "news-feeds").parent)
        if a.redflag_archive:
            kw["redflag_archive_dir"] = Path(a.redflag_archive)     # read only; a dry run never writes the archive
        if a.filings_facts:
            kw["filings_dir"] = Path(a.filings_facts)               # read only (inside the temporary folder)
        print("DRY RUN: SYNTHETIC data only - nothing here is a real price, NAV, headline or trade.")
    else:
        out = Path(a.out or REPO / "website" / "data" / "latest.json")
        news = Path(a.news_facts) if a.news_facts else DATA / "news-facts"
        nfd = Path(a.news_feeds) if a.news_feeds else DATA / "news-feeds"
        who = companies.choice(model, a.companies, Path(a.store_all) if a.store_all else DATA / companies.SECOND, now.date())
        kw = dict(universe_csv=a.universe or who["universe_csv"], companies=who,
                  store_dir=a.store or DATA / "market-data", news_dir=news if news.exists() else None,
                  ledger_dir=Path(a.ledger) if a.ledger else DATA / "paper-ledger",
                  fundamentals_files=[ENGINE / "inputs" / "fundamentals.csv",
                                      ENGINE / "inputs" / "fundamentals_financials.csv"],
                  mf_codes=mf_nav.load_watchlist(ENGINE / "config" / "mf_watchlist.csv"), nav_get=None,
                  synthetic=False, persist=a.persist, news_feeds_dir=nfd if nfd.exists() else None)
        arch = Path(a.redflag_archive) if a.redflag_archive else DATA / "redflag-archive"
        kw["redflag_archive_dir"] = arch if (a.redflag_archive or arch.exists()) else None
        ff = Path(a.filings_facts) if a.filings_facts else DATA / "filings-facts"
        kw["filings_dir"] = ff if (a.filings_facts or ff.exists()) else None
    if a.store_check:
        from ops import store_verify
        kw["store_check"] = store_verify.engine_view(store_verify.load_check(a.store_check))
        print(f"market-data store check: {kw['store_check']['state']} "
              f"({(kw['store_check']['source'].get('error') or 'verified')[:160]})")
    leave_out: tuple = ()
    while True:                   # a second round only when the gate took out a part that the list was built on (audit 1, P3-9, P3-11)
        try:
            # the real clock (not --now) is the finish/recording time: actions_valid_from.reason and the open paper orders fill at (S9)
            clock = None if a.now else (lambda: dt.datetime.now(IST))
            res = pipeline.run(now=now, mode=mode, model=model, holidays=holidays, costs=costs, redflag_cfg=rf_cfg,
                               red_flags_file=a.red_flags, benchmarks_dir=BENCHMARKS_DIR, clock=clock,
                               news_feeds_cfg=nf_cfg, prev_doc=previous_doc(out, dry_run=a.dry_run), leave_out=leave_out, **kw)
        except prices.StoreError as e:
            print(f"NO PRICE STORE / UNIVERSE: {type(e).__name__}: {e}")
            print(f"RESULT not written; previous {out} kept (exit 3)")
            return 3
        doc = res["doc"]
        # Batch O (O.3): the NSE MCP sessions and the holiday list disagree on the day this run would publish -> fail
        # closed in a real run: nothing written (no latest.json, no ledger), the previous file stays, the run is red.
        sc = (doc.get("pipeline_status") or {}).get("sources", {}).get("session_check") or {}
        if sc.get("blocking") and not a.dry_run:
            print(f"SESSION_MISMATCH: {sc.get('error')}")
            print(f"RESULT not written; previous {out} kept (exit 5: session check failed closed)")
            return 5
        # Batch B3 (L.2): live-price guard at publish time, morning run only. Live quotes are asked only by a real run
        # whose list is published in market hours; a failed quote says "price not checked" and never blocks the list.
        if mode == "morning" and isinstance(doc.get("todays_list"), dict):
            checked = (dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST))
            check_prices(doc, checked.isoformat(timespec="seconds"), ticks=res.get("live_ticks"), dry_run=a.dry_run,
                         earlier=previous_doc(out, dry_run=a.dry_run))
        if a.red_flags_out:
            redfeed.write(res["red_flags_doc"], a.red_flags_out)
        errors, dropped = publish_gate(doc)            # AR-E19: optional display fields never stop the list
        for line in dropped:
            print(line)
        again = rebuild_without(doc, errors, dropped) - set(leave_out)
        if not again:
            break
        leave_out = tuple(sorted({*leave_out, *again}))
        print(f"WARNING the list is built again without: {', '.join(leave_out)} (audit 1)")
    if errors:
        print("\n".join(errors[:50]))
        print(f"RESULT FAIL {len(errors)} problem(s); {out} NOT written, ledger untouched")
        return 1
    # OPS-10: newly seen official red-flag items + this run's unresolved / ignored lists -> redflag-archive checkout.
    # Only a real, persisting run writes them; a failure here is a warning, never a failed run.
    if a.persist and not a.dry_run and res.get("archive_root") is not None and res.get("archive_files"):
        try:
            from redflags import archive as rf_archive
            done = rf_archive.write_files(res["archive_root"], res["archive_files"])
            print(f"red-flag archive: wrote {len(done)} file(s) ({', '.join(done[:4])}{' ...' if len(done) > 4 else ''})")
        except (OSError, ValueError) as e:
            print(f"WARNING red-flag archive not written ({type(e).__name__}: {e}); the run continues")
    # paper ledger FIRST, then its side files (anchor, ranks, weekly), then latest.json (CODE-07 / CODE-08)
    ledger_dir = kw["ledger_dir"]
    wrote_ledger = ledger_dir is not None and bool(res["ledger_events"] or res["side_files"])
    if a.dry_run and wrote_ledger:
        Path(ledger_dir).mkdir(parents=True, exist_ok=True)
        (Path(ledger_dir) / led.SYNTHETIC_MARK).write_text(
            "Written by `python engine/run_daily.py --dry-run`: every order in this folder is SYNTHETIC (made up).\n"
            "A real run refuses a folder that holds this file.\n", encoding="utf-8")
    if res["ledger_events"] and ledger_dir is not None:
        try:
            recs = led.Ledger(ledger_dir, allow_synthetic=a.dry_run).append(res["ledger_events"])
        except led.LedgerError as e:
            print(f"RESULT FAIL paper ledger not appended ({e}); {out} NOT written")
            return 1
        print(f"paper ledger: appended {len(recs)} event(s) "
              f"({sum(1 for r in recs if r['event'] == 'ORDER')} orders, "
              f"{sum(1 for r in recs if r['event'] != 'ORDER')} fills/cancels)")
    for rel, obj in res["side_files"].items():
        if ledger_dir is not None:
            _write_json(Path(ledger_dir) / rel, obj)
    st_led = doc["pipeline_status"]["sources"].get("paper_ledger") or {}
    if st_led.get("status") == "ok":
        print(f"paper ledger: {st_led.get('events')} event(s), head {st_led.get('head_sha') or 'none'}, "
              f"anchor {st_led.get('anchor')}")
    print("\n".join(write_list_files(out, doc)))
    om = write_own_money(out, now.date())          # G268 / G269
    if om:
        print(om)
    print(f"mode {mode}")
    for n in res["notes"]:
        print("NOTE " + n)
    for line in _summary(doc):
        print(line)
    return validate_latest_json.main(["--require", "2.1", str(out)])


if __name__ == "__main__":
    sys.exit(main())
