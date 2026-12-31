"""G086 (OH-5): the gate of the two Saturday jobs chained to the weekly daily-run (benchmarks-weekly, algo-stats).

Plain words: GitHub's Saturday crons were not delivered on 12 Dec 2026, so both jobs now also start after every
successful "daily-run mode weekly" run (workflow_run). On a normal Saturday that can happen twice (the 09:05 timer run
and the 09:27 cron fallback, which gates itself out but still ends 'success'), and the cron of the job itself is a
third start. This gate lets the job run only when its file was NOT already refreshed today (IST):
  algo-stats         engine/config/algo_stats.json        "run_date" (YYYY-MM-DD)
  benchmarks-weekly  engine/config/benchmarks/manifest.json top-level "last_checked_ist" or "retrieved_at_ist"
                     (YYYY-MM-DDTHH:MM:SS+05:30), whichever is newer
G086 / AR-O31 (Check 3): on Sat 19 Dec 2026 benchmarks-weekly ran three times - no run found new rows, so the guard
wrote nothing and retrieved_at_ist stayed at 18 Dec. The guard (engine/ops/benchmarks_refresh.py --stamp) now writes
"last_checked_ist" on every COMPLETED run (new rows or none), so the stamp is today after the first completed run.
A manual dispatch is never skipped. A missing or unreadable file never blocks a refresh (fail open: the job's own
guards still decide what is committed).

CLI (workflow gate job):
  python3 engine/ops/weekly_chain.py --kind algo-stats --file engine/config/algo_stats.json --event "$EVENT"
  -> prints the decision and writes run=true|false to $GITHUB_OUTPUT. Standard library only.

Helpers of the benchmarks-weekly commit job (G086):
  python3 engine/ops/weekly_chain.py commit-message --result /tmp/guard_result.json --run-id "$GITHUB_RUN_ID"
      -> one line built from THIS run's guard result (status, rows appended, last date), never from the manifest's
         older refresh record (19 Dec's messages printed an old run's 5 rows and date).
  python3 engine/ops/weekly_chain.py keep-if-only-stamp --file engine/config/benchmarks/mf_tracking.json \
          --key computed_at_ist [--old PATH]
      -> when the file differs from the committed copy (git HEAD, or --old) ONLY in that top-level key, the committed
         bytes are written back, so git sees no change: no commit and no Vercel deploy for a timestamp.

Weekly refresh of the fund-overlap constituent lists (G261; D66, D141), job index_lists of benchmarks-weekly:
  python3 engine/ops/weekly_chain.py index-lists-decide --fetched /tmp/il --committed engine/config/index_lists \
          --rc "$CONSTITUENTS_RC"
      -> open_pr=true|false and snapshot=<dir> to $GITHUB_OUTPUT. A PR is opened only when the fetch is complete
         (engine/sources/index_lists.py exit 0, every committed list present, every file = its manifest sha256) AND a
         list's members (symbol, ISIN) changed, or the newest committed snapshot is REFRESH_AFTER_DAYS (120) days old
         or more - so a renewed list is reviewed about two months before the 7-month expiry (max_age_months,
         mf_tracking._expire_lists) would turn the overlap MISSING. No change -> nothing committed.
  python3 engine/ops/weekly_chain.py index-lists-pr --snapshot <dir> --committed engine/config/index_lists \
          --repo "$GITHUB_REPOSITORY"   (token: GH_TOKEN / GITHUB_TOKEN)
      -> through the GitHub REST API only (no git push): the snapshot's exact files as blobs, one tree on main's tree
         with paths ONLY under engine/config/index_lists/<date>/, one commit whose parent is main's head, the bot branch
         index-lists-refresh set to it (created, or moved with force - it is the bot's own branch, never main), and
         one pull request to main (an open one is reused). Main changes only when a reviewer merges the PR.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KINDS = {"algo-stats": ("run_date",), "benchmarks-weekly": ("last_checked_ist", "retrieved_at_ist")}


def _iso_day(v) -> str | None:
    if not isinstance(v, str) or len(v) < 10:
        return None
    try:
        return dt.date.fromisoformat(v[:10]).isoformat()
    except ValueError:
        return None


def refreshed_on(kind: str, path) -> str | None:
    """The newest IST date (YYYY-MM-DD) the file's top-level keys of this kind name, or None (missing / unreadable /
    no valid field)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    days = [d for d in (_iso_day(doc.get(k)) for k in KINDS[kind]) if d]
    return max(days) if days else None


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


def commit_message(result: dict, run_id) -> str:
    """G086: the benchmarks-weekly commit message, from THIS run's guard result (benchmarks_refresh --result)."""
    status = str(result.get("status") or "UNKNOWN")
    rows = result.get("appended_rows") or {}
    total = sum(int(v) for v in rows.values() if isinstance(v, int))
    last = result.get("last_date") or "unknown"
    on = _iso_day(result.get("checked_at_ist")) or "unknown"
    if status == "UPDATED":
        head = f"UPDATED to {last} (+{total} rows: " + ", ".join(f"{k} {v}" for k, v in sorted(rows.items())) + ")"
    else:
        head = f"{status}: no new rows after {last}; run stamp {on}"
    return f"data: benchmarks weekly {head} (run {run_id})".replace("\n", " ")


def only_key_changed(old_text: str | None, new_text: str | None, key: str) -> bool:
    """G086: True when both texts are JSON objects that are equal once the top-level `key` is left out (a
    timestamp-only rewrite). Anything unreadable or missing -> False (the change is kept)."""
    try:
        old, new = json.loads(old_text), json.loads(new_text)
    except (TypeError, ValueError):
        return False
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False
    return {k: v for k, v in old.items() if k != key} == {k: v for k, v in new.items() if k != key}


def _committed_bytes(path: str) -> bytes | None:
    import subprocess
    try:
        r = subprocess.run(["git", "show", f"HEAD:{path}"], capture_output=True, check=False)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def _cli_commit_message(argv) -> int:
    ap = argparse.ArgumentParser(prog="weekly_chain.py commit-message")
    ap.add_argument("--result", required=True)
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    a = ap.parse_args(argv)
    try:
        res = json.loads(Path(a.result).read_text(encoding="utf-8"))
        if not isinstance(res, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        print(f"data: benchmarks weekly (guard result unreadable: {type(e).__name__}) (run {a.run_id})")
        return 0
    print(commit_message(res, a.run_id))
    return 0


def _cli_keep_if_only_stamp(argv) -> int:
    ap = argparse.ArgumentParser(prog="weekly_chain.py keep-if-only-stamp")
    ap.add_argument("--file", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--old", default=None, help="the committed copy (default: git show HEAD:<file>)")
    a = ap.parse_args(argv)
    if a.old is not None:
        try:
            old = Path(a.old).read_bytes()
        except OSError:
            old = None
    else:
        old = _committed_bytes(a.file)
    try:
        new = Path(a.file).read_bytes()
    except OSError:
        print(f"{a.file}: not there; nothing to do")
        return 0
    if old is not None and old != new and only_key_changed(old.decode("utf-8", "replace"),
                                                           new.decode("utf-8", "replace"), a.key):
        Path(a.file).write_bytes(old)
        print(f"{a.file}: only {a.key} changed; the committed copy is kept (no commit for a timestamp)")
    else:
        print(f"{a.file}: kept as written ({'no committed copy' if old is None else 'content changed or same bytes'})")
    return 0


# ---------------------------------------------------------------- G261: weekly index-list refresh by reviewed PR
REFRESH_AFTER_DAYS = 120
INDEX_LISTS_BRANCH = "index-lists-refresh"
INDEX_LISTS_PREFIX = "engine/config/index_lists/"
_FORBIDDEN_BRANCHES = ("main", "master", "market-data", "market-data-prev", "news-facts", "filings-facts",
                       "news-feeds", "paper-ledger", "redflag-archive", "probe-results", "samples", "web-facts")
_SAFE_NAME = __import__("re").compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")


def _check_branch(b: str) -> None:
    if not b or b in _FORBIDDEN_BRANCHES or b.startswith(("market-data", "refs/", "-")) or b.endswith("-log") \
            or ".." in b or " " in b:
        raise ValueError(f"branch {b!r} refused: never main, never a data or log branch")


def _newest_snapshot(root) -> Path | None:
    try:
        dirs = sorted(d for d in Path(root).iterdir()
                      if d.is_dir() and _iso_day(d.name) == d.name and (d / "manifest.json").exists())
    except OSError:
        return None
    return dirs[-1] if dirs else None


def _snapshot(snap: Path) -> tuple[dict, dict]:
    """-> (manifest, {key: sorted [(symbol, isin)]}). ValueError on a bad date folder, a file name that is not a plain
    name in the folder, a sha256 that does not match, or a file without members."""
    import csv
    import hashlib
    import io
    snap = Path(snap)
    if _iso_day(snap.name) != snap.name:
        raise ValueError(f"{snap.name}: the snapshot folder is not a YYYY-MM-DD date")
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    lists = man.get("lists") if isinstance(man, dict) else None
    if not isinstance(lists, dict) or not lists:
        raise ValueError(f"{snap.name}: the manifest lists nothing")
    members = {}
    for key, e in lists.items():
        f = str((e or {}).get("file") or "")
        if not _SAFE_NAME.match(f):
            raise ValueError(f"{key}: file name {f!r} is not a plain file name in the snapshot")
        data = (snap / f).read_bytes()
        if hashlib.sha256(data).hexdigest() != e.get("sha256"):
            raise ValueError(f"{key}: {f} does not match the sha256 in its manifest")
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        mem = sorted({((r.get("Symbol") or "").strip(), (r.get("ISIN Code") or "").strip())
                      for r in rows if (r.get("Symbol") or "").strip()})
        if not mem:
            raise ValueError(f"{key}: {f} has no members")
        members[key] = mem
    return man, members


def _changes(new: dict, old: dict) -> dict:
    out = {}
    for key, mem in new.items():
        a, b = set(mem), set(old.get(key) or [])
        if a != b:
            # a symbol on both sides = its ISIN changed: shown with the old and the new one, also when other stocks came or
            # went in the same review (audit #2 C14, audit #3 C8)
            both = {s for s, _ in a - b} & {s for s, _ in b - a}
            out[key] = {k: sorted(f"{s} ({i})" if s in both else s for s, i in side)
                        for k, side in (("added", a - b), ("removed", b - a))}
    return out


def fetch_problem(fetched_root, committed_root, today: dt.date, fetch_rc: int) -> tuple[bool, int | None]:
    """audit #3 C4: -> (this week's fetch gave no complete, checked snapshot; age of the committed one in days or None)."""
    csnap, cmem, age = _newest_snapshot(committed_root), {}, None
    if csnap is not None:
        try:
            cman, cmem = _snapshot(csnap)
            on = _iso_day(str(cman.get("effective_from") or cman.get("snapshot_date") or "")) or csnap.name
            age = (today - dt.date.fromisoformat(on)).days
        except (OSError, ValueError):
            pass
    fsnap = _newest_snapshot(fetched_root) if fetch_rc == 0 else None
    try:
        ok = fsnap is not None and not set(cmem) - set(_snapshot(fsnap)[1])
    except (OSError, ValueError):
        ok = False
    return not ok, age


def index_lists_decision(fetched_root, committed_root, today: dt.date, fetch_rc: int = 0) -> dict:
    """G261: should a dated snapshot of the constituent lists be proposed by PR? -> {open_pr, reason, snapshot,
    changes {key: {added, removed}}}. Fail closed: an incomplete or bad fetch never proposes anything."""
    res = {"open_pr": False, "reason": "", "snapshot": None, "changes": {}}
    if fetch_rc != 0:
        res["reason"] = f"fetch failed (engine/sources/index_lists.py exit {fetch_rc}): nothing proposed"
        return res
    fsnap = _newest_snapshot(fetched_root)
    if fsnap is None:
        res["reason"] = "no fetched snapshot: nothing proposed"
        return res
    try:
        _fman, fmem = _snapshot(fsnap)
    except (OSError, ValueError) as e:
        res["reason"] = f"fetched snapshot refused: {e}"[:300]
        return res
    res["snapshot"] = str(fsnap)
    csnap = _newest_snapshot(committed_root)
    if csnap is None:
        res.update(open_pr=True, reason="no committed snapshot yet", changes=_changes(fmem, {}))
        return res
    try:
        cman, cmem = _snapshot(csnap)
    except (OSError, ValueError) as e:              # a broken committed snapshot is replaced through review
        res.update(open_pr=True, reason=f"the committed snapshot {csnap.name} is not usable ({e})"[:300],
                   changes=_changes(fmem, {}))
        return res
    missing = sorted(set(cmem) - set(fmem))
    if missing:
        res.update(snapshot=None, reason=f"lists missing from the fetch: {missing}: nothing proposed")
        return res
    res["changes"] = _changes(fmem, cmem)
    on = _iso_day(str(cman.get("effective_from") or cman.get("snapshot_date") or "")) or csnap.name
    age = (today - dt.date.fromisoformat(on)).days
    if res["changes"]:
        res.update(open_pr=True, reason=f"members changed since the committed snapshot of {on}")
    elif age >= REFRESH_AFTER_DAYS:
        res.update(open_pr=True, reason=f"members unchanged, but the committed snapshot of {on} is {age} days old "
                                        f"(renewed from {REFRESH_AFTER_DAYS} days, before the 7-month expiry)")
    else:
        res.update(snapshot=None, reason=f"members unchanged and the committed snapshot of {on} is {age} days old: "
                                         "nothing committed")
    return res


def _pr_body(day: str, changes: dict, reason: str, run_id) -> str:
    lines = [f"Weekly refresh of the fund-overlap constituent lists (G261; D66, D141), opened by benchmarks-weekly "
             f"run {run_id}.", "",
             f"Why: {reason}.", "",
             f"What: the dated snapshot `engine/config/index_lists/{day}/` (NIFTY 50 and NIFTY200 Momentum 30), fetched "
             "from niftyindices.com by `engine/sources/index_lists.py` - the same route and checks as benchmarks-probe's "
             "constituents step (exact bytes, sha256 in manifest.json, exact header and row count). Only files under "
             "`engine/config/index_lists/` are in this PR. Fund overlap only; never the quality half of the rank.", ""]
    if changes:
        lines.append("Member changes against the newest committed snapshot:")
        for k, c in sorted(changes.items()):
            lines.append(f"- {k}: added {', '.join(c['added']) or 'none'}; removed {', '.join(c['removed']) or 'none'}")
    else:
        lines.append("Members unchanged: this renews the snapshot date so the lists do not expire.")
    lines += ["", "Checks: this PR was opened with the workflow's GITHUB_TOKEN, and GitHub does not start CI for a PR "
              "opened that way. To get the checks, close and reopen this PR, or push an empty commit to the branch "
              f"(`git commit --allow-empty -m 're-run checks'` on `{INDEX_LISTS_BRANCH}`), then review and merge when "
              "green. The bot moves this branch again (force) when a later week brings a newer snapshot.", "",
              "Never an order; research display only (AD8)."]
    return "\n".join(lines)


def index_lists_pr(snapshot, api, repo: str, *, changes: dict, reason: str, run_id, base: str = "main",
                   branch: str = INDEX_LISTS_BRANCH) -> dict:
    """G261: commit the snapshot to the bot branch and open (or reuse) a PR to `base`, through `api(method, path,
    body) -> (status, json)` (the GitHub REST API). Raises ValueError (nothing written) on a bad snapshot or branch;
    RuntimeError on a failed git-data call. -> {status PR_OPENED | PR_UPDATED | BRANCH_ONLY, url, note}."""
    import base64
    _check_branch(branch)
    snap = Path(snapshot)
    man, _mem = _snapshot(snap)
    names = sorted(f.name for f in snap.iterdir() if f.is_file())
    for n in names:
        if not _SAFE_NAME.match(n):
            raise ValueError(f"{n!r}: not a plain file name")
    paths = [f"{INDEX_LISTS_PREFIX}{snap.name}/{n}" for n in names]
    if not paths or any(not p.startswith(INDEX_LISTS_PREFIX) or ".." in p for p in paths):
        raise ValueError("refused: a path outside engine/config/index_lists/")
    r = f"/repos/{repo}"

    def call(method, path, body=None, ok=(200, 201)):
        st, js = api(method, r + path, body)
        if st not in ok:
            raise RuntimeError(f"{method} {path}: HTTP {st} {str((js or {}).get('message', ''))[:160]}")
        return js

    head = call("GET", f"/git/ref/heads/{base}")["object"]["sha"]
    tree0 = call("GET", f"/git/commits/{head}")["tree"]["sha"]
    entries = []
    for n, p in zip(names, paths):
        blob = call("POST", "/git/blobs", {"content": base64.b64encode((snap / n).read_bytes()).decode("ascii"),
                                           "encoding": "base64"})
        entries.append({"path": p, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    tree = call("POST", "/git/trees", {"base_tree": tree0, "tree": entries})["sha"]
    msg = f"data: index constituent lists {snap.name} (weekly refresh, run {run_id}; G261)"
    commit = call("POST", "/git/commits", {"message": msg, "tree": tree, "parents": [head]})["sha"]
    st, _js = api("GET", f"{r}/git/ref/heads/{branch}", None)
    if st == 200:
        call("PATCH", f"/git/refs/heads/{branch}", {"sha": commit, "force": True})
    elif st == 404:
        call("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
    else:
        raise RuntimeError(f"GET ref {branch}: HTTP {st}")
    owner = repo.split("/", 1)[0]
    open_prs = call("GET", f"/pulls?head={owner}:{branch}&base={base}&state=open")
    if isinstance(open_prs, list) and open_prs:
        return {"status": "PR_UPDATED", "url": open_prs[0].get("html_url"),
                "note": f"branch {branch} moved to {commit[:7]}; the open PR now shows snapshot {snap.name}"}
    title = f"data: index constituent lists {snap.name} (G261 weekly refresh)"
    st, js = api("POST", f"{r}/pulls", {"title": title, "head": branch, "base": base,
                                       "body": _pr_body(snap.name, changes, reason, run_id)})
    if st == 201:
        return {"status": "PR_OPENED", "url": js.get("html_url"), "note": f"PR opened from {branch}"}
    return {"status": "BRANCH_ONLY", "url": None,
            "note": (f"the snapshot is on branch {branch}, but the PR could not be opened (HTTP {st}: "
                     f"{str((js or {}).get('message', ''))[:160]}); open it by hand: "
                     f"https://github.com/{repo}/compare/{base}...{branch}")}


def _github_api(token: str):
    import urllib.error
    import urllib.request

    def api(method, path, body=None):
        req = urllib.request.Request("https://api.github.com" + path, method=method,
                                     data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers={"Authorization": f"Bearer {token}",
                                              "Accept": "application/vnd.github+json",
                                              "X-GitHub-Api-Version": "2022-11-28",
                                              "User-Agent": "Financial_Calculator-weekly-chain"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw) if raw else {}
            except ValueError:
                return e.code, {"message": raw[:200].decode("utf-8", "replace")}
    return api


def _cli_index_lists_decide(argv) -> int:
    ap = argparse.ArgumentParser(prog="weekly_chain.py index-lists-decide")
    ap.add_argument("--fetched", required=True)
    ap.add_argument("--committed", required=True)
    ap.add_argument("--rc", type=int, default=1, help="exit code of engine/sources/index_lists.py")
    ap.add_argument("--today", help="YYYY-MM-DD (tests); default today in IST")
    ap.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(IST).date()
    d = index_lists_decision(a.fetched, a.committed, today, a.rc)
    print(("PROPOSE: " if d["open_pr"] else "NO PR: ") + d["reason"])
    # audit #3 C4: a fetch that brought nothing usable was green and silent every week. Now a warning each time; red (GitHub
    # mails it) once the committed snapshot is old enough that a refresh is due, two weeks and more before it expires
    failed, age = fetch_problem(a.fetched, a.committed, today, a.rc)
    if failed:
        old = age is None or age >= REFRESH_AFTER_DAYS
        print(f"::{'error' if old else 'warning'}::index lists (fund overlap) not refreshed: {d['reason']}; the committed snapshot is "
              + (f"{age} days old" if age is not None else "missing"))
    for k, c in sorted(d["changes"].items()):
        print(f"  {k}: added {c['added']} removed {c['removed']}")
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"open_pr={'true' if d['open_pr'] else 'false'}\n")
            fh.write(f"snapshot={d['snapshot'] or ''}\n")
    return 1 if failed and old else 0


def _cli_index_lists_pr(argv) -> int:
    ap = argparse.ArgumentParser(prog="weekly_chain.py index-lists-pr")
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--committed", required=True)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--base", default="main")
    ap.add_argument("--today", help="YYYY-MM-DD (tests); default today in IST")
    a = ap.parse_args(argv)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token or not a.repo:
        print("::error::index-lists-pr needs GH_TOKEN and --repo")
        return 1
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(IST).date()
    d = index_lists_decision(Path(a.snapshot).parent, a.committed, today, 0)
    if not d["open_pr"]:
        print(f"NO PR: {d['reason']}")
        return 0
    try:
        res = index_lists_pr(a.snapshot, _github_api(token), a.repo, changes=d["changes"], reason=d["reason"],
                             run_id=os.environ.get("GITHUB_RUN_ID", ""), base=a.base)
    except (ValueError, RuntimeError) as e:
        print(f"::error::index-lists PR not made: {e}")
        return 1
    print(f"{res['status']}: {res['url'] or ''} {res['note']}")
    if res["status"] == "BRANCH_ONLY":
        print(f"::warning::{res['note']}")
    return 0


SUBCOMMANDS = {"commit-message": _cli_commit_message, "keep-if-only-stamp": _cli_keep_if_only_stamp,
               "index-lists-decide": _cli_index_lists_decide, "index-lists-pr": _cli_index_lists_pr}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in SUBCOMMANDS:
        return SUBCOMMANDS[argv[0]](argv[1:])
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
