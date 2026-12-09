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

Exit codes: 0 written and PASS | 1 validator FAIL (nothing written, ledger untouched) | 2 refused (dry run
aimed at the website file) | 3 no price store / universe (previous file kept).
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
from build_latest import load_holidays, load_mf_codes, load_model, session_dates  # noqa: E402
from decision import ledger as led  # noqa: E402
from decision import pipeline, prices, redfeed  # noqa: E402
from news import feeds as news_feeds  # noqa: E402
from sources.nse_mcp import IST, NseMcpClient  # noqa: E402,F401  (NseMcpClient kept for callers/tests)

REPO = ENGINE.parent
DATA = REPO / ".data"
TRI_FILE = ENGINE / "inputs" / "nifty50_tri.csv"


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
    lines.append("sources " + ", ".join(f"{k}={v['status']}" for k, v in st.items()))
    return lines


def _write_json(path: Path, obj, compact=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=True) if compact else \
        json.dumps(obj, indent=1, ensure_ascii=True)
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)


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
                  mf_codes=load_mf_codes(ENGINE / "config" / "mf_watchlist.csv"), nav_get=None,
                  synthetic=False, persist=a.persist, news_feeds_dir=nfd if nfd.exists() else None)
    try:
        # the real clock (not --now) is the finish/recording time: actions_valid_from.reason and the open paper orders fill at (S9)
        clock = None if a.now else (lambda: dt.datetime.now(IST))
        res = pipeline.run(now=now, mode=mode, model=model, holidays=holidays, costs=costs, redflag_cfg=rf_cfg,
                           red_flags_file=a.red_flags, tri_file=TRI_FILE, clock=clock, news_feeds_cfg=nf_cfg, **kw)
    except prices.StoreError as e:
        print(f"NO PRICE STORE / UNIVERSE: {type(e).__name__}: {e}")
        print(f"RESULT not written; previous {out} kept (exit 3)")
        return 3
    doc = res["doc"]
    if a.red_flags_out:
        redfeed.write(res["red_flags_doc"], a.red_flags_out)
    errors = validate_latest_json.validate(doc, require_version="2.1")
    if errors:
        print("\n".join(errors[:50]))
        print(f"RESULT FAIL {len(errors)} problem(s); {out} NOT written, ledger untouched")
        return 1
    _write_json(out, doc, compact=True)
    ledger_dir = kw["ledger_dir"]
    if res["ledger_events"] and ledger_dir is not None:
        recs = led.Ledger(ledger_dir).append(res["ledger_events"])
        print(f"paper ledger: appended {len(recs)} event(s) "
              f"({sum(1 for r in recs if r['event'] == 'ORDER')} orders, "
              f"{sum(1 for r in recs if r['event'] != 'ORDER')} fills/cancels)")
    for rel, obj in res["side_files"].items():
        if ledger_dir is not None:
            _write_json(Path(ledger_dir) / rel, obj)
    print(f"mode {mode}")
    for n in res["notes"]:
        print("NOTE " + n)
    for line in _summary(doc):
        print(line)
    return validate_latest_json.main(["--require", "2.1", str(out)])


if __name__ == "__main__":
    sys.exit(main())
