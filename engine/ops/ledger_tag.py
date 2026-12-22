"""Batch O, step O.8: a daily annotated git tag on the paper ledger - the free substitute for branch protection
(chosen when the repo was private).

After the evening run has pushed branch paper-ledger (ledger first, CODE-07), this tool creates the annotated tag
`ledger-<data_asof>` on that paper-ledger commit and pushes it. Its message holds the ledger's chain head hash, the
close date, the number of events and the MODEL portfolio's NAV (from ledger_anchor.json, written by run_daily):

    paper ledger anchor (MODEL portfolio only; engine/ops/ledger_tag.py)
    date 2026-12-10
    events 42
    head_sha 3f5a...
    nav_inr 1004321.55

A later rewrite of the branch cannot also rewrite the tag without a visible failure: the tag is never moved.
Idempotent: the tag already exists (here or on origin) with the same target commit and the same message -> skip
(exit 0). Also skipped (exit 0, logged "exists-same-ledger"; AUD-A-02): same message and the HEAD commit holds the
identical ledger.jsonl as the tagged commit (a second evening run on the same close that appended nothing). Same name with other content -> FAIL loudly (exit 1) and change nothing; never `git tag -f`, never a
force push. The tag holds no personal data (MODEL ledger only).

CLI:  python engine/ops/ledger_tag.py tag --repo .data/paper-ledger [--push]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ANCHOR = "ledger_anchor.json"
LEDGER = "ledger.jsonl"
PREFIX = "ledger-"


class TagError(RuntimeError):
    pass


def git(repo, *args, check=True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise TagError(f"git {' '.join(args[:2])}: {r.stderr.strip()[:300]}")
    return r


def message(anchor: dict) -> str:
    date, sha = anchor.get("data_asof"), anchor.get("head_sha")
    if not (isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)):
        raise TagError(f"{ANCHOR}: data_asof missing or not a date")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}|", sha)):
        raise TagError(f"{ANCHOR}: head_sha missing or not a sha256 hex")
    nav = anchor.get("nav_inr")
    nav_txt = f"{nav:.2f}" if isinstance(nav, (int, float)) and not isinstance(nav, bool) else "unknown"
    return (f"paper ledger anchor (MODEL portfolio only; engine/ops/ledger_tag.py)\n"
            f"date {date}\nevents {anchor.get('events')}\nhead_sha {sha or 'empty'}\nnav_inr {nav_txt}\n")


def _existing(repo, name: str, push: bool) -> tuple[str, str] | None:
    """(target commit, message) of tag `name`, looked up locally and - when pushing - on origin first."""
    if push:
        r = git(repo, "ls-remote", "--tags", "origin", f"refs/tags/{name}", check=False)
        if r.returncode == 0 and r.stdout.strip():
            git(repo, "fetch", "-q", "origin", f"+refs/tags/{name}:refs/tags/{name}")
    r = git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{name}", check=False)
    if r.returncode != 0:
        return None
    if git(repo, "cat-file", "-t", f"refs/tags/{name}").stdout.strip() != "tag":
        raise TagError(f"{name} exists but is not an annotated tag: not touched")
    target = git(repo, "rev-parse", f"refs/tags/{name}^{{commit}}").stdout.strip()
    msg = git(repo, "for-each-ref", "--format=%(contents)", f"refs/tags/{name}").stdout
    return target, msg


def _same_ledger(repo, a: str, b: str) -> bool:
    """True when commits a and b hold the byte-identical ledger.jsonl (same blob id). No ancestry test: the daily
    run clones paper-ledger with depth 1, and an identical ledger file with the same anchor values is the same
    ledger whatever else changed in the commit."""
    blobs = [git(repo, "rev-parse", "-q", "--verify", f"{c}:{LEDGER}", check=False) for c in (a, b)]
    return all(r.returncode == 0 and r.stdout.strip() for r in blobs) and blobs[0].stdout.strip() == blobs[1].stdout.strip()


def tag(repo, push: bool = False) -> dict:
    repo = Path(repo)
    head = git(repo, "rev-parse", "HEAD").stdout.strip()
    try:
        anchor = json.loads(git(repo, "show", f"HEAD:{ANCHOR}").stdout)
    except ValueError as e:
        raise TagError(f"{ANCHOR} at HEAD unreadable: {e}") from e
    msg = message(anchor)
    name = PREFIX + anchor["data_asof"]
    old = _existing(repo, name, push)
    if old is not None:
        if old[0] == head and old[1].strip() == msg.strip():
            return {"tag": name, "status": "exists-same", "commit": head}
        if old[1].strip() == msg.strip() and _same_ledger(repo, old[0], head):
            # AUD-A-02: a second evening run on the same close moved the branch head (side files, anchor time) but
            # the ledger file and its chain head, events, date and NAV are what the tag already holds: skip, logged.
            return {"tag": name, "status": "exists-same-ledger", "commit": old[0], "head": head,
                    "note": "a later paper-ledger commit with the same ledger.jsonl and anchor values; tag kept"}
        raise TagError(f"tag {name} already exists with OTHER content (commit {old[0][:12]} vs {head[:12]}, "
                       f"message {'same' if old[1].strip() == msg.strip() else 'different'}): never overwritten - "
                       "the paper-ledger history or its anchor changed after the tag; check branch paper-ledger")
    git(repo, "-c", "user.name=daily-run-bot", "-c", "user.email=daily-run-bot@users.noreply.github.com",
        "tag", "-a", name, "-m", msg, head)
    out = {"tag": name, "status": "created", "commit": head, "pushed": False}
    if push:
        for _ in range(3):
            if git(repo, "push", "-q", "origin", f"refs/tags/{name}", check=False).returncode == 0:
                out["pushed"] = True
                break
        if not out["pushed"]:
            raise TagError(f"push of tag {name} failed")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tag")
    t.add_argument("--repo", required=True)
    t.add_argument("--push", action="store_true")
    a = ap.parse_args(argv)
    try:
        out = tag(a.repo, a.push)
    except TagError as e:
        print(f"::error::ledger tag: {e}")
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
