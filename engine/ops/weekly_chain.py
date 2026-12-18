"""G086 (OH-5): the gate of the two Saturday jobs chained to the weekly daily-run (benchmarks-weekly, algo-stats).

Plain words: GitHub's Saturday crons were not delivered on 12 Dec 2026, so both jobs now also start after every
successful "daily-run mode weekly" run (workflow_run). On a normal Saturday that can happen twice (the 09:05 timer run
and the 09:27 cron fallback, which gates itself out but still ends 'success'), and the cron of the job itself is a
third start. This gate lets the job run only when its file was NOT already refreshed today (IST):
  algo-stats         engine/config/algo_stats.json        "run_date" (YYYY-MM-DD)
  benchmarks-weekly  engine/config/benchmarks/manifest.json top-level "retrieved_at_ist" (YYYY-MM-DDTHH:MM:SS+05:30)
A manual dispatch is never skipped. A missing or unreadable file never blocks a refresh (fail open: the job's own
guards still decide what is committed).

CLI (workflow gate job):
  python3 engine/ops/weekly_chain.py --kind algo-stats --file engine/config/algo_stats.json --event "$EVENT"
  -> prints the decision and writes run=true|false to $GITHUB_OUTPUT. Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KINDS = {"algo-stats": "run_date", "benchmarks-weekly": "retrieved_at_ist"}


def refreshed_on(kind: str, path) -> str | None:
    """The IST date (YYYY-MM-DD) the file says it was refreshed, or None (missing / unreadable / no field)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    v = doc.get(KINDS[kind]) if isinstance(doc, dict) else None
    return str(v)[:10] if isinstance(v, str) and len(v) >= 10 else None


def decide(kind: str, path, event: str, today: dt.date | None = None) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    today = today or dt.datetime.now(IST).date()
    if event == "workflow_dispatch":
        return {"run": True, "reason": "started by hand: never skipped"}
    on = refreshed_on(kind, path)
    if on == today.isoformat():
        return {"run": False, "reason": f"{kind}: {Path(path).name} already refreshed today ({on}); skipped ({event})"}
    return {"run": True, "reason": f"{kind}: {Path(path).name} last refreshed {on or 'unknown'}; runs ({event})"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kind", required=True, choices=sorted(KINDS))
    ap.add_argument("--file", required=True)
    ap.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    ap.add_argument("--today", help="YYYY-MM-DD (tests); default today in IST")
    ap.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    a = ap.parse_args(argv)
    res = decide(a.kind, a.file, a.event, dt.date.fromisoformat(a.today) if a.today else None)
    print(res["reason"])
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"run={'true' if res['run'] else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
