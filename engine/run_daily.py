"""Daily engine run: build latest.json from the NSE MCP + AMFI/MFapi, validate it, then write it.

  python engine/run_daily.py --dry-run          # offline, SYNTHETIC data, writes engine/reports/
  python engine/run_daily.py                    # real run (GitHub Actions), writes website/data/latest.json
  python engine/run_daily.py --out /tmp/x.json  # real run written elsewhere (CI live check on PRs);
                                                # website/data/latest.json is then not touched

Exit codes: 0 written and PASS | 1 validator FAIL (nothing written) | 2 refused (dry run aimed at the
website file) | 3 NSE unavailable (previous file kept).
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

import validate_latest_json  # noqa: E402
from build_latest import (NseUnavailable, build, load_fundamentals_files, load_holidays,  # noqa: E402
                          load_mf_codes, load_model, load_watchlist, session_dates)
from sources.nse_mcp import IST, NseMcpClient  # noqa: E402

REPO = ENGINE.parent


def _summary(doc) -> list[str]:
    st = doc["pipeline_status"]["sources"]
    lines = [f"data_asof {doc['data_asof']} (expected session {doc['pipeline_status']['expected_session']}), "
             f"regime {doc['regime']['state']}"]
    counts = {}
    for w in doc["watchlist"]:
        counts[w["decision"]] = counts.get(w["decision"], 0) + 1
    lines.append("watchlist " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) +
                 f" | ranked {doc['model']['ranked_count']} | MF NAVs {len(doc['mf_navs'])} | news {len(doc['news'])}")
    lines.append("sources " + ", ".join(f"{k}={v['status']}" for k, v in st.items()))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="offline run on SYNTHETIC data")
    ap.add_argument("--out", help="output path (default website/data/latest.json, or engine/reports/latest_dry_run.json)")
    ap.add_argument("--red-flags", help="red-flags file from the 07:45 digest (default engine/inputs/red_flags.json)")
    ap.add_argument("--now", help="ISO time with offset, for tests (default: now in IST)")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    model = load_model(ENGINE / "config" / "model.json")
    holidays = load_holidays(ENGINE / "config" / "nse_holidays.json")

    if a.dry_run:
        from sources.synthetic_mcp import SyntheticNse, synthetic_nav_get, write_red_flags
        asof, _ = session_dates(now, model, holidays)
        samples = ENGINE / "samples"
        out = Path(a.out or ENGINE / "reports" / "latest_dry_run.json")
        if out.resolve() == (REPO / "website" / "data" / "latest.json").resolve():
            print("REFUSED: a dry run (SYNTHETIC data) never writes the public website/data/latest.json")
            return 2
        watchlist = load_watchlist(samples / "SYNTHETIC_ONLY_watchlist.csv")
        fundamentals, fprob, fres = load_fundamentals_files(
            [samples / "SYNTHETIC_ONLY_fundamentals.csv", samples / "SYNTHETIC_ONLY_fundamentals_financials.csv"],
            today=now.date())
        red = a.red_flags
        if not red:
            red = str(Path(tempfile.mkdtemp()) / "SYNTHETIC_red_flags.json")
            write_red_flags(red, now)
        client = NseMcpClient(post=SyntheticNse(asof))
        mf_codes, nav_get, synthetic = ["100001"], synthetic_nav_get(asof), True
        print("DRY RUN: SYNTHETIC data only - nothing here is a real price, NAV or headline.")
    else:
        out = Path(a.out or REPO / "website" / "data" / "latest.json")
        watchlist = load_watchlist(ENGINE / "config" / "watchlist.csv")
        fundamentals, fprob, fres = load_fundamentals_files(
            [ENGINE / "inputs" / "fundamentals.csv", ENGINE / "inputs" / "fundamentals_financials.csv"],
            today=now.date())
        red = a.red_flags or str(ENGINE / "inputs" / "red_flags.json")
        client = NseMcpClient()
        mf_codes, nav_get, synthetic = load_mf_codes(ENGINE / "config" / "mf_watchlist.csv"), None, False

    try:
        doc = build(client, watchlist=watchlist, mf_codes=mf_codes, fundamentals=fundamentals,
                    fundamentals_problems=fprob, red_flags_path=red, model=model, now=now,
                    nav_get=nav_get, synthetic=synthetic, fundamentals_results=fres, holidays=holidays)
    except NseUnavailable as e:
        print(f"NSE UNAVAILABLE: {e}")
        print(f"RESULT not written; previous {out} kept (exit 3)")
        return 3

    errors = validate_latest_json.validate(doc)
    if errors:
        print("\n".join(errors))
        print(f"RESULT FAIL {len(errors)} problem(s); {out} NOT written")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    for line in _summary(doc):
        print(line)
    return validate_latest_json.main([str(out)])


if __name__ == "__main__":
    sys.exit(main())
