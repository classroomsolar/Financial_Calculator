#!/usr/bin/env python3
"""Everything GitHub found out about a pull request, in one short text (register D278).

A Claude chat starts this once in place of running the tests itself and of looking again and again: with --wait it sleeps until
every check is done. Use: pr_report.py <pull request number> [--wait] [--repo owner/name]. Needs the `gh` command.
Exit 0 = every check green or skipped, 1 = one is red, 2 = not finished."""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time

REPO = "classroomsolar/financial_calculator"
GOOD = {"success", "skipped", "neutral"}


def api(path: str):
    """GET through gh; a short network fault is tried again, so that a long wait does not end with it."""
    for k in range(4):
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        time.sleep(5 * (k + 1))
    raise SystemExit(f"gh api {path}: {r.stderr.strip()[:300]}")


def minutes(run: dict) -> str:
    try:
        a, b = (dt.datetime.fromisoformat(run[k].replace("Z", "+00:00")) for k in ("started_at", "completed_at"))
    except (KeyError, AttributeError, ValueError, TypeError):
        return ""
    return f"{(b - a).total_seconds() / 60:.1f} min"


def text_of(runs: list[dict], notes: dict) -> str:
    """runs: the check runs of the head commit; notes: {check run id: its annotations}."""
    out = [f"{(r.get('conclusion') or r.get('status') or '?').upper():<12} {r['name']}  {minutes(r)}".rstrip() for r in sorted(runs, key=lambda r: r["name"])]
    for r in sorted(runs, key=lambda r: r["name"]):
        for n in notes.get(r["id"]) or []:
            level, title, msg = n.get("annotation_level"), n.get("title") or "", (n.get("message") or "").strip()
            if title and level == "notice" or level == "failure" or title and level == "warning":
                out.append(f"\n== {title or r['name']}{'' if level == 'notice' else ' (' + str(level) + ')'}\n{msg}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("number", type=int)
    ap.add_argument("--wait", action="store_true", help="until every check is done, at most 60 minutes")
    ap.add_argument("--repo", default=REPO)
    a = ap.parse_args(argv)
    end, same = time.time() + 3600, 0
    while True:
        sha = api(f"repos/{a.repo}/pulls/{a.number}")["head"]["sha"]
        runs = api(f"repos/{a.repo}/commits/{sha}/check-runs?per_page=100")["check_runs"]
        done = bool(runs) and all(r["status"] == "completed" for r in runs)
        # a job that waits for another one is not in the list yet: done counts when it is seen twice, 30 seconds apart
        same = same + 1 if done else 0
        if not a.wait or same >= 2 or time.time() > end:
            break
        time.sleep(30)
    notes = {r["id"]: api(f"repos/{a.repo}/check-runs/{r['id']}/annotations?per_page=50") for r in runs if (r.get("output") or {}).get("annotations_count")}
    print(f"Pull request {a.number}, commit {sha[:8]}\n" + text_of(runs, notes))
    if not done:
        return 2
    return 0 if all(r["conclusion"] in GOOD for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
