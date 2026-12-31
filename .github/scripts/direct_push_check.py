#!/usr/bin/env python3
"""G279 / G102 (AD16): is EVERY commit of this push to main in a merged pull request?

GitHub Free cannot block a direct push to main, so the workflow direct_push_check.yml detects it. It runs on every
push to main, in its own workflow with no concurrency group (never cancelled by a later push - AR-O32), and checks
every commit in github.event.before..github.event.after:

* the commits come from the compare API (`/compare/{before}...{after}`, every page). before = all zeros (a new ref),
  a force push, a compare answer that is not "ahead", or a failed compare call -> the head commit only, and it says so;
* each commit is asked `GET /commits/{sha}/pulls` (the same API rule as the old ci.yml step); it passes when at least
  one listed pull request is merged (merged_at set). An open, unmerged PR does not count;
* audit M6: right after a merge GitHub may not have linked the commit yet, so commits with no merged PR are asked once
  more after 30 s;
* an API or network error on a commit is a warning (listed as unknown), never a red run: only a successful answer
  with no merged PR fails;
* the bot's own pushes (push actor github-actions[bot]: daily-run, algo-stats, benchmarks-weekly commit to main with
  the GITHUB_TOKEN) are exempt exactly as in the old step - by the push actor only, never by commit author.

Stdlib only. Env: REPO, BEFORE, AFTER, FORCED, ACTOR, GITHUB_TOKEN, optional GITHUB_API_URL / GITHUB_STEP_SUMMARY.
Exit 1 when a commit is in no merged PR (every such sha listed), else 0.
"""
import json
import os
import re
import sys
import time
import urllib.request

EXEMPT_ACTORS = ("github-actions[bot]",)
ZERO = "0" * 40
SHA_RE = re.compile(r"[0-9a-f]{40}")
PER_PAGE = 100
MAX_PAGES = 10          # 1000 commits; a longer push is cut and said so (the compare API itself stops at 250 per page)
WAIT_SECONDS = 30


def _commits(get_json, repo, before, after, forced, notes):
    """The shas to check, oldest first."""
    if before == ZERO:
        notes.append("before is all zeros (a new ref): checking the head commit only")
        return [after]
    if str(forced).lower() == "true":
        notes.append("force push: the old head is not an ancestor, checking the head commit only")
        return [after]
    shas, total = [], None
    try:
        for page in range(1, MAX_PAGES + 1):
            data = get_json(f"/repos/{repo}/compare/{before}...{after}?per_page={PER_PAGE}&page={page}")
            if data.get("status") != "ahead":
                notes.append(f"compare status {data.get('status')!r}, not 'ahead': checking the head commit only")
                return [after]
            total = data.get("total_commits")
            got = [c.get("sha") for c in data.get("commits") or []]
            if not got or not all(isinstance(s, str) and SHA_RE.fullmatch(s) for s in got):
                break
            # audit #4 C9: each commit once. A page that brings nothing new means that GitHub did not page the list
            new = [s for s in dict.fromkeys(got) if s not in shas]
            shas.extend(new)
            if not new or not isinstance(total, int) or len(shas) >= total:
                break
    except Exception as e:  # noqa: BLE001 - any compare failure: still check the head commit
        notes.append(f"compare call failed ({type(e).__name__}): checking the head commit only")
        return [after]
    if not shas:
        notes.append("compare listed no commits: checking the head commit only")
        return [after]
    if isinstance(total, int) and len(shas) < total:
        notes.append(f"push of {total} commits: only the first {len(shas)} were listed and checked")
    if after not in shas:
        shas.append(after)
    return shas


def _merged_prs(get_json, repo, sha):
    """Numbers of merged PRs listing `sha`; raises on an API error or an unreadable answer."""
    data = get_json(f"/repos/{repo}/commits/{sha}/pulls")
    if not isinstance(data, list):
        raise ValueError("pulls answer is not a list")
    return [p.get("number") for p in data if isinstance(p, dict) and p.get("merged_at")]


def check(get_json, repo, before, after, forced, actor, sleep=time.sleep):
    """{'ok', 'checked', 'no_pr', 'unknown', 'prs', 'notes'} for this push."""
    if not SHA_RE.fullmatch(after or "") or not SHA_RE.fullmatch(before or ""):
        raise ValueError(f"before/after must be 40-character shas (got {before!r}, {after!r})")
    notes = []
    res = {"ok": True, "checked": [], "no_pr": [], "unknown": [], "prs": {}, "notes": notes}
    if actor in EXEMPT_ACTORS:
        notes.append(f"push by {actor}: the bot's own commit to main, exempt (same rule as before G279)")
        return res
    shas = _commits(get_json, repo, before, after, forced, notes)
    res["checked"] = shas
    pending = []
    for sha in shas:
        try:
            prs = _merged_prs(get_json, repo, sha)
        except Exception as e:  # noqa: BLE001
            res["unknown"].append(sha)
            notes.append(f"{sha}: pulls API call failed ({type(e).__name__}) - not checked, not a red run")
            continue
        if prs:
            res["prs"][sha] = prs
        else:
            pending.append(sha)
    if pending:
        sleep(WAIT_SECONDS)              # M6: GitHub may not have linked a fresh merge commit to its PR yet
        for sha in pending:
            try:
                prs = _merged_prs(get_json, repo, sha)
            except Exception as e:  # noqa: BLE001
                res["unknown"].append(sha)
                notes.append(f"{sha}: pulls API call failed on the second ask ({type(e).__name__}) - not a red run")
                continue
            if prs:
                res["prs"][sha] = prs
            else:
                res["no_pr"].append(sha)
    res["ok"] = not res["no_pr"]
    return res


def _real_api(token, api):
    def get_json(path):
        req = urllib.request.Request(api + path, headers={"Authorization": f"Bearer {token}",
                                                          "Accept": "application/vnd.github+json",
                                                          "X-GitHub-Api-Version": "2022-11-28"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    raise
                time.sleep(5)
    return get_json


def main(env=None, get_json=None, sleep=time.sleep):
    env = os.environ if env is None else env
    repo, before, after = env.get("REPO", ""), env.get("BEFORE", ""), env.get("AFTER", "")
    forced, actor = env.get("FORCED", "false"), env.get("ACTOR", "")
    if get_json is None:
        if not env.get("GITHUB_TOKEN"):
            print("::warning::direct-push check skipped: no GITHUB_TOKEN (not a red run)")
            return 0
        get_json = _real_api(env["GITHUB_TOKEN"], env.get("GITHUB_API_URL", "https://api.github.com"))
    try:
        res = check(get_json, repo, before, after, forced, actor, sleep=sleep)
    except ValueError as e:
        print(f"::warning::direct-push check skipped: {e} (not a red run)")
        return 0
    lines = [f"push to main by {actor}: {before[:12]}..{after[:12]}, {len(res['checked'])} commit(s) checked"]
    lines += [f"note: {n}" for n in res["notes"]]
    lines += [f"{sha}: merged PR #{', #'.join(map(str, prs))}" for sha, prs in res["prs"].items()]
    lines += [f"{sha}: IN NO MERGED PULL REQUEST" for sha in res["no_pr"]]
    print("\n".join(lines))
    for sha in res["unknown"]:
        print(f"::warning::direct-push check: commit {sha} could not be checked (API error)")
    if not res["ok"]:
        print(f"::error::direct push to main without a PR (AD16): {len(res['no_pr'])} commit(s) pushed by {actor} "
              f"are in no merged pull request: {' '.join(res['no_pr'])}")
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Direct-push check (G279, G102, AD16)\n```\n" + "\n".join(lines) + "\n```\n")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
