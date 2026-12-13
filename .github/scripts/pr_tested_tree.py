#!/usr/bin/env python3
"""G116: was the tree of this push to main already tested by a green `ci` pull_request run?

The pull_request run uploads two small artifacts after green tests: `tested-tree-<tree>` (1 byte) and
`tested-log-<tree>` (its pytest / dry-run tail). This script looks them up through the Actions API
(GITHUB_TOKEN, `actions: read`) and answers only when the artifact belongs to a SUCCESSFUL `ci` pull_request run of
this repository. Any error, missing field or doubt = not tested (fail safe: the caller then runs everything).

Writes to $GITHUB_OUTPUT: tested=true|false, pr_run=<run id>, pr_log_b64=<base64 of the PR run's log text>.
Stdlib only. Usage: pr_tested_tree.py <owner/repo> <tree id>   (env GITHUB_TOKEN)
"""
import base64
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile

API = "https://api.github.com"
LOG_MEMBER = "ci_log.txt"


def _artifact(get_json, repo, name, tree):
    """The newest unexpired artifact called `name` with a workflow run id, or None."""
    data = get_json(f"/repos/{repo}/actions/artifacts?name={name}-{tree}&per_page=100")
    for art in data.get("artifacts") or []:
        run = art.get("workflow_run") or {}
        if art.get("name") == f"{name}-{tree}" and art.get("expired") is False and isinstance(run.get("id"), int):
            return art
    return None


def verify(get_json, get_zip, repo, tree):
    """(run id, log text) when a green ci pull_request run tested exactly `tree`; otherwise None (any doubt)."""
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", tree or ""):
            return None
        mark = _artifact(get_json, repo, "tested-tree", tree)
        logart = _artifact(get_json, repo, "tested-log", tree)
        if not mark or not logart or mark["workflow_run"]["id"] != logart["workflow_run"]["id"]:
            return None
        run_id = mark["workflow_run"]["id"]
        run = get_json(f"/repos/{repo}/actions/runs/{run_id}")
        head = run.get("head_repository") or {}
        if not (run.get("name") == "ci" and run.get("path") == ".github/workflows/ci.yml"
                and run.get("event") == "pull_request" and run.get("status") == "completed"
                and run.get("conclusion") == "success" and head.get("full_name") == repo):
            return None
        with zipfile.ZipFile(io.BytesIO(get_zip(logart["archive_download_url"]))) as z:
            text = z.read(LOG_MEMBER).decode("utf-8", "replace")
        return (run_id, text) if text.strip() else None
    except Exception:  # noqa: BLE001 - fail safe: anything unexpected means "run everything"
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _real_api(token):
    def get_json(path):
        req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {token}",
                                                          "Accept": "application/vnd.github+json",
                                                          "X-GitHub-Api-Version": "2022-11-28"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def get_zip(url):
        """The archive URL answers 302 to a signed blob URL; fetch that one WITHOUT the token."""
        if not url.startswith(API + "/"):
            raise ValueError("unexpected archive host")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            urllib.request.build_opener(_NoRedirect).open(req, timeout=30)
        except urllib.error.HTTPError as e:
            if e.code != 302 or not e.headers.get("Location", "").startswith("https://"):
                raise
            with urllib.request.urlopen(e.headers["Location"], timeout=60) as r:
                return r.read()
        raise ValueError("no redirect from the archive URL")
    return get_json, get_zip


def main(argv):
    repo, tree = argv[1], argv[2]
    found = None
    if os.environ.get("GITHUB_TOKEN"):
        found = verify(*_real_api(os.environ["GITHUB_TOKEN"]), repo, tree)
    lines = ["tested=false"]
    if found:
        run_id, text = found
        lines = ["tested=true", f"pr_run={run_id}", "pr_log_b64=" + base64.b64encode(text.encode()).decode()]
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print(f"tree {tree}: already tested by a green pull_request run: {bool(found)}"
          + (f" (run {found[0]})" if found else " (run everything)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
