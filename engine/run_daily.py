"""Daily engine run (Step 3): latest.json schema 2.1 from the market-data store, newspaper facts, official
red flags and the paper ledger; validate it; then write it.

  python engine/run_daily.py --dry-run          # offline, SYNTHETIC data, writes engine/reports/
  python engine/run_daily.py --mode evening --persist     # after market_data: today's close; records the paper
                                                          # ledger's buys/sells/trims (fill at the next open)
  python engine/run_daily.py --mode morning --persist     # ~10:30 IST (market hours): news + red flags; records
                                                          # only red-flag exits (fill at the next open after it)
  python engine/run_daily.py --mode weekly --persist      # GitHub Saturday: rank-exit list, scorecard
  python engine/run_daily.py --out /tmp/x.json  # real run written elsewhere (CI live check on PRs);
                                                # website/data/latest.json is then not touched

Data-branch checkouts (made by .github/workflows/daily_run.yml; git-ignored):
  .data/market-data   price store (engine/universe/store.py)      --store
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

Exit codes: 0 written and PASS | 1 validator FAIL (nothing written, ledger untouched) or the ledger could not be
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
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE))

import build_latest  # noqa: E402
import costs_tax  # noqa: E402
import validate_latest_json  # noqa: E402
from build_latest import load_holidays, load_model, session_dates  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import latest21, pipeline, prices, redfeed  # noqa: E402
from news import feeds as news_feeds  # noqa: E402
from sources import mf_nav  # noqa: E402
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
        lines.append(f"todays_list {t['status']} ({t['built_by_mode']}): BUY {len(t['buy'])} "
                     f"[{top or 'none'}{' ...' if len(t['buy']) > 10 else ''}] (checks passed) | weekly check "
                     f"{'yes' if t.get('weekly_check') else 'no'} | WATCH {len(t['watch'])} "
                     f"(NEXT_WEEKLY_CHECK {t['counts'].get('watch_next_weekly_check', 0)}, SURVEILLANCE_SERIES "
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
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=True) if compact else \
        json.dumps(obj, indent=1, ensure_ascii=True)
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)


def price_history_path(out: Path) -> Path:
    """SW-2 (G082 part 2): where price_history.json goes - next to latest.json (website/data/price_history.json for
    the public file), else <out stem>.price_history.json next to the other output file."""
    out = Path(out)
    return out.with_name("price_history.json") if out.name == "latest.json" else \
        out.with_name(out.stem + ".price_history.json")


def write_price_history(out: Path, doc: dict) -> str:
    """Write the separate price_history.json for this latest.json (validated first). Never stops the run: any fault
    is a WARNING line and the file is not written (latest.json still carries its own copy until SW-3)."""
    path = price_history_path(out)
    try:
        ph = latest21.price_history_doc(doc)
        errs = validate_latest_json.validate_price_history(ph, latest=doc)
        if errs:
            return f"WARNING price_history.json not written ({len(errs)} problem(s): {errs[0][:160]})"
        _write_json(path, ph, compact=True)
        h = ph.get("price_history") or {}
        return (f"price_history.json written: {path} ({len(h.get('closes') or {})} symbols x "
                f"{len(h.get('dates') or [])} sessions)")
    except Exception as e:                           # noqa: BLE001 - a side file never stops the run
        return f"WARNING price_history.json not written ({type(e).__name__}: {str(e)[:160]}); the run continues"


DRY_RUN_FOLDER_FLAGS = (("--store", "store"), ("--news-facts", "news_facts"), ("--ledger", "ledger"),
                        ("--news-feeds", "news_feeds"), ("--redflag-archive", "redflag_archive"),
                        ("--filings-facts", "filings_facts"))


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
    ap.add_argument("--universe", help="universe CSV (default engine/config/universe/nifty500.csv)")
    ap.add_argument("--persist", action="store_true", help="append to the paper ledger (evening: fills + buy/sell/trim "
                                                           "orders; morning: fills + red-flag exits) and save "
                                                           "rank / weekly files (morning, weekly)")
    ap.add_argument("--red-flags", help="use this 2D red_flags.json instead of reading the sources (tests)")
    ap.add_argument("--red-flags-out", help="also write the 2D red-flags document here (run log)")
    ap.add_argument("--now", help="ISO time with offset, for tests (default: now in IST)")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    mode = a.mode or pipeline.default_mode(now)
    model = load_model(ENGINE / "config" / "model.json")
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
                  quality_scores=synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()],
                                                          now.date()),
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
        kw = dict(universe_csv=a.universe or ENGINE / "config" / "universe" / "nifty500.csv",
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
    try:
        # the real clock (not --now) is the finish/recording time: actions_valid_from.reason and the open paper orders fill at (S9)
        clock = None if a.now else (lambda: dt.datetime.now(IST))
        res = pipeline.run(now=now, mode=mode, model=model, holidays=holidays, costs=costs, redflag_cfg=rf_cfg,
                           red_flags_file=a.red_flags, benchmarks_dir=BENCHMARKS_DIR, clock=clock,
                           news_feeds_cfg=nf_cfg, **kw)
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
        from decision import live_quotes, todays_list as tl_mod
        checked = (dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST))
        lg_cfg = live_quotes.load_cfg()
        # SW-2 (G074): one live-price snapshot of the universe for Jay's SELL / TRIM tickets (market hours only);
        # the BUY guard reuses it. A fault leaves the block out (status failed) and never stops the run.
        raw_live = {}
        try:
            lp, raw_live = live_quotes.live_prices(doc, lg_cfg, checked.isoformat(timespec="seconds"),
                                                   fetch_bulk=live_quotes.fetch_bulk, fetch=live_quotes.fetch,
                                                   dry_run=a.dry_run)
            doc["live_prices"] = lp
            doc["pipeline_status"]["sources"]["live_prices"] = {
                "status": {"CHECKED": "ok", "PARTIAL": "stale", "NOT_CHECKED": "failed"}.get(lp["status"], "disabled"),
                "error": None if lp["status"] == "CHECKED" else lp.get("reason"), "asof": lp.get("signal_close"),
                "asked": lp.get("asked"), "priced": len(lp.get("prices") or {}), "calls": lp.get("calls")}
            print(f"live prices {lp['status']}: {lp.get('reason')}")
        except Exception as e:                       # noqa: BLE001 - a display block never stops the list
            doc.pop("live_prices", None)
            raw_live = {}
            doc["pipeline_status"]["sources"]["live_prices"] = {
                "status": "failed", "asof": None, "error": f"live prices not built ({type(e).__name__}: {str(e)[:120]})"}
            print(f"WARNING live prices not built ({type(e).__name__}); tickets say price not checked")
        doc["todays_list"] = tl_mod.publish_guard(doc, cfg=lg_cfg, checked_ist=checked.isoformat(timespec="seconds"),
                                                  fetch=live_quotes.fetch, dry_run=a.dry_run, prefetched=raw_live)
        st_tl = (doc.get("pipeline_status") or {}).get("sources", {}).get("todays_list")
        if isinstance(st_tl, dict) and st_tl.get("status") == "ok":
            st_tl.update(buy=doc["todays_list"]["counts"]["buy"], watch=doc["todays_list"]["counts"]["watch"],
                         list_hash=doc["todays_list"]["list_hash"])
        lg = doc["todays_list"].get("live_guard") or {}
        print(f"live-price guard {lg.get('status')}: {lg.get('reason')}"
              + (f"; moved too far: {', '.join(lg.get('moved') or [])}" if lg.get("moved") else ""))
    if a.red_flags_out:
        redfeed.write(res["red_flags_doc"], a.red_flags_out)
    errors = validate_latest_json.validate(doc, require_version="2.1")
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
    _write_json(out, doc, compact=True)
    print(write_price_history(out, doc))
    print(f"mode {mode}")
    for n in res["notes"]:
        print("NOTE " + n)
    for line in _summary(doc):
        print(line)
    return validate_latest_json.main(["--require", "2.1", str(out)])


if __name__ == "__main__":
    sys.exit(main())
