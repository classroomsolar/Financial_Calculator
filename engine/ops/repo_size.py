"""Batch O, step O.5: repository size per data/log branch, and a history-rotation policy that is SAFE by default.

The private free-plan repo grows with every daily commit on the data and log branches. This tool:
  report   size of each branch in a LOCAL clone (objects reachable from the branch: count, bytes on disk; commits;
           days of history) plus `git count-objects -v` for the clone, and optionally GitHub's own number
           (`gh api repos/<repo> --jq .size`, KB) with --gh.
  rotate   keep the last N days of history of ONE branch: the commits older than the cut-off are squashed into one
           root commit that holds the tree of the newest old commit; every newer commit is re-created on top with
           the SAME tree, message, author and dates. The branch's files at its head are byte-for-byte unchanged
           (checked); only old history goes. Without --apply nothing is changed: the new chain is only built under
           refs/rotation/<branch> in the local clone and the plan is printed. With --apply it force-pushes with a
           lease on the old head - and ONLY when the environment variable ROTATE_CONFIRM is exactly
           "rotate <branch>". The tool is run on a local copy (tests use a tmp repo); it never runs in a workflow.

Policy (POLICY below; the last N days of history are kept, history before that is squashed once a month):
  * daily-log, ci-log, news-feeds, news-facts, filings-facts, probe-results, redflag-probe-log,
    market-data-log: keep 90 days.
  * redflag-archive: keep 30 days of history (its day files - the 30-day lookback of D20 - are in the tree and
    are never deleted by a rotation).
  * EXCLUDED, refused always: paper-ledger (hash-chained MODEL ledger + daily tags, O.8), backtest-log (reports are
    cited by commit hash in PROJECT_MASTER), main, market-data and market-data-prev (already one squashed commit
    each, force-pushed by market_data.yml).

CLI:
  python engine/ops/repo_size.py report --repo CLONE [--branches a,b] [--gh classroomsolar/financial_calculator]
  python engine/ops/repo_size.py rotate --repo CLONE --branch daily-log [--keep-days 90] [--now ISO] [--apply]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from ops.nodeploy import NO_DEPLOY_BRANCHES  # noqa: E402

DATA_BRANCHES = NO_DEPLOY_BRANCHES       # 08-15: one list, so a new data branch cannot be missing here
POLICY = {b: 90 for b in ("daily-log", "ci-log", "news-feeds", "news-facts", "filings-facts", "probe-results",
                          "redflag-probe-log", "market-data-log")}
POLICY["redflag-archive"] = 30
EXCLUDED = {"paper-ledger": "hash-chained MODEL ledger with daily tags (O.8): history is the audit trail",
            "backtest-log": "backtest reports are cited by commit hash in PROJECT_MASTER",
            "main": "the code branch", "market-data": "already one squashed commit (market_data.yml)",
            "market-data-prev": "already one squashed commit (copy of a market-data head)",
            "market-data-all": "already one squashed commit (.github/scripts/all_companies_night.sh)"}
CONFIRM_ENV = "ROTATE_CONFIRM"


class RotateError(RuntimeError):
    pass


def git(repo, *args, input=None, env=None) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, input=input,
                       env={**os.environ, **(env or {})})
    if r.returncode != 0:
        raise RotateError(f"git {' '.join(args[:3])}: {r.stderr.strip()[:300]}")
    return r.stdout


def _ref(repo, branch) -> str | None:
    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", ref + "^{commit}"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return ref
    return None


def branch_size(repo, branch) -> dict:
    ref = _ref(repo, branch)
    if ref is None:
        return {"branch": branch, "present": False}
    objs = [ln.split()[0] for ln in git(repo, "rev-list", "--objects", ref).splitlines() if ln.strip()]
    sizes = git(repo, "cat-file", "--batch-check=%(objectsize:disk) %(objectsize)", input="\n".join(objs) + "\n")
    disk = raw = 0
    for ln in sizes.splitlines():
        a, b = ln.split()
        disk, raw = disk + int(a), raw + int(b)
    times = [int(x) for x in git(repo, "log", "--format=%ct", ref).split()]
    first = dt.datetime.fromtimestamp(min(times), dt.timezone.utc).date().isoformat() if times else None
    last = dt.datetime.fromtimestamp(max(times), dt.timezone.utc).date().isoformat() if times else None
    return {"branch": branch, "present": True, "ref": ref, "commits": len(times), "objects": len(objs),
            "disk_bytes": disk, "raw_bytes": raw, "first_commit": first, "last_commit": last,
            "policy_keep_days": POLICY.get(branch), "excluded": EXCLUDED.get(branch)}


def count_objects(repo) -> dict:
    out = {}
    for ln in git(repo, "count-objects", "-v").splitlines():
        k, _, val = ln.partition(":")
        out[k.strip()] = int(val.strip()) if val.strip().isdigit() else val.strip()
    return out


def gh_size_kb(repo_slug: str) -> int | None:
    r = subprocess.run(["gh", "api", f"repos/{repo_slug}", "--jq", ".size"], capture_output=True, text=True)
    return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None


def report(repo, branches=DATA_BRANCHES, gh_repo: str | None = None) -> dict:
    return {"branches": [branch_size(repo, b) for b in branches], "count_objects": count_objects(repo),
            "github_size_kb": gh_size_kb(gh_repo) if gh_repo else None}


# ---------------------------------------------------------------- rotation
def plan(repo, branch, keep_days: int, now: dt.datetime) -> dict:
    if branch in EXCLUDED:
        raise RotateError(f"{branch} is excluded from rotation: {EXCLUDED[branch]}")
    if branch not in POLICY:
        raise RotateError(f"{branch} has no rotation policy (POLICY): refused")
    if keep_days < POLICY[branch]:
        raise RotateError(f"{branch} keeps at least {POLICY[branch]} days of history; {keep_days} refused")
    ref = _ref(repo, branch)
    if ref is None:
        raise RotateError(f"branch {branch} not in this clone")
    head = git(repo, "rev-parse", ref).strip()
    merges = git(repo, "rev-list", "--merges", ref).split()
    if merges:
        raise RotateError(f"{branch} has merge commits: rotation needs a straight history")
    cutoff = int((now - dt.timedelta(days=keep_days)).timestamp())
    chain = git(repo, "rev-list", "--reverse", "--format=%H %ct", ref).splitlines()
    commits = [ln.split() for ln in chain if not ln.startswith("commit ")]
    old = [c for c, t in commits if int(t) < cutoff]
    new = [c for c, t in commits if int(t) >= cutoff]
    return {"branch": branch, "ref": ref, "head": head, "cutoff": dt.datetime.fromtimestamp(cutoff, dt.timezone.utc)
            .isoformat(timespec="seconds"), "old": old, "keep": new, "commits_before": len(commits),
            "commits_after": (1 if old else 0) + len(new)}


def _meta(repo, c) -> dict:
    fmt = "%an%x00%ae%x00%aI%x00%cn%x00%ce%x00%cI%x00%T%x00%B"
    an, ae, ad, cn, ce, cd, tree, msg = git(repo, "log", "-1", f"--format={fmt}", c).split("\x00", 7)
    return {"env": {"GIT_AUTHOR_NAME": an, "GIT_AUTHOR_EMAIL": ae, "GIT_AUTHOR_DATE": ad, "GIT_COMMITTER_NAME": cn,
                    "GIT_COMMITTER_EMAIL": ce, "GIT_COMMITTER_DATE": cd}, "tree": tree, "msg": msg.rstrip("\n") + "\n"}


def build(repo, p: dict) -> str | None:
    """Builds the rotated chain under refs/rotation/<branch>; returns its head (None = nothing to rotate)."""
    if len(p["old"]) <= 1:
        return None
    last_old = _meta(repo, p["old"][-1])
    msg = (f"rotation: {len(p['old'])} commits before {p['cutoff']} squashed (engine/ops/repo_size.py, batch O; "
           f"policy keep {POLICY[p['branch']]} days); tree = {p['old'][-1][:12]}\n")
    parent = git(repo, "commit-tree", last_old["tree"], input=msg, env=last_old["env"]).strip()
    for c in p["keep"]:
        m = _meta(repo, c)
        parent = git(repo, "commit-tree", m["tree"], "-p", parent, input=m["msg"], env=m["env"]).strip()
    if git(repo, "rev-parse", parent + "^{tree}").strip() != git(repo, "rev-parse", p["head"] + "^{tree}").strip():
        raise RotateError("rotated head tree differs from the branch head tree: refused")
    git(repo, "update-ref", f"refs/rotation/{p['branch']}", parent)
    return parent


def rotate(repo, branch, keep_days=None, now=None, apply=False, env=None) -> dict:
    env = os.environ if env is None else env
    now = now or dt.datetime.now(dt.timezone.utc)
    p = plan(repo, branch, keep_days if keep_days is not None else POLICY.get(branch, 0), now)
    new_head = build(repo, p)
    out = {k: p[k] for k in ("branch", "head", "cutoff", "commits_before", "commits_after")}
    out.update(new_head=new_head, applied=False, pushed=False)
    if new_head is None:
        out["note"] = "nothing to rotate (at most one commit older than the cut-off)"
        return out
    if not apply:
        out["note"] = f"dry run: new chain at refs/rotation/{branch}; branch and remote unchanged"
        return out
    if env.get(CONFIRM_ENV) != f"rotate {branch}":
        raise RotateError(f"--apply refused: set {CONFIRM_ENV}='rotate {branch}' to confirm this branch")
    git(repo, "push", f"--force-with-lease=refs/heads/{branch}:{p['head']}", "origin",
        f"{new_head}:refs/heads/{branch}")
    out.update(applied=True, pushed=True)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report")
    r.add_argument("--repo", required=True)
    r.add_argument("--branches")
    r.add_argument("--gh")
    t = sub.add_parser("rotate")
    t.add_argument("--repo", required=True)
    t.add_argument("--branch", required=True)
    t.add_argument("--keep-days", type=int)
    t.add_argument("--now")
    t.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "report":
            bs = tuple(a.branches.split(",")) if a.branches else DATA_BRANCHES
            print(json.dumps(report(a.repo, bs, a.gh), indent=1))
        else:
            now = dt.datetime.fromisoformat(a.now) if a.now else None
            print(json.dumps(rotate(a.repo, a.branch, a.keep_days, now, a.apply), indent=1))
    except RotateError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
