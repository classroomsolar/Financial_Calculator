"""G261 (D66, D141; MB-1b note): the NIFTY 50 and NIFTY200 Momentum 30 constituent lists in engine/config/index_lists/
were committed once and expire after max_age_months (7), after which the fund overlap shows MISSING.

Fix tested here (offline; the GitHub REST API is a fake): benchmarks-weekly also fetches the lists every week through
the SAME route as benchmarks-probe's constituents step (engine/sources/index_lists.py, niftyindices.com) and, only when a
list's members changed or the committed snapshot is older than REFRESH_AFTER_DAYS, commits the dated snapshot to the
bot branch through the REST API and opens a pull request to main for review - never a push to main. No change ->
nothing committed.
"""
import datetime as dt
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import weekly_chain as wc  # noqa: E402

REPO = ENGINE.parent
WF = (REPO / ".github" / "workflows" / "benchmarks_weekly.yml").read_text(encoding="utf-8")
SAT = dt.date(2026, 12, 26)
HEADER = "Company Name,Industry,Symbol,Series,ISIN Code\n"
N50 = [("RELIANCE", "INE002A01018"), ("TCS", "INE467B01029"), ("INFY", "INE009A01021")]
M30 = [("BEL", "INE263A01024"), ("TRENT", "INE849A01020")]


def _csv(members):
    return (HEADER + "".join(f"{s} Ltd.,X,{s},EQ,{i}\n" for s, i in members)).encode()


def snap(root: Path, day: str, n50=N50, m30=M30, with_log=False, tamper=False, bad_name=False):
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    lists = {}
    for key, idx, fname, mem in (("nifty50", "NIFTY 50", "ind_nifty50list.csv", n50),
                                 ("nifty200_momentum30", "NIFTY200 Momentum 30", "ind_nifty200Momentum30_list.csv", m30)):
        if mem is None:
            continue
        data = _csv(mem)
        (d / fname).write_bytes(data)
        lists[key] = {"index": idx, "role": "fund_overlap", "file": ("../" + fname) if bad_name and key == "nifty50" else fname,
                      "source_url": f"https://www.niftyindices.com/IndexConstituent/{fname}",
                      "sha256": hashlib.sha256(data + (b"x" if tamper else b"")).hexdigest(), "bytes": len(data),
                      "rows": len(mem)}
    (d / "manifest.json").write_text(json.dumps({"snapshot_date": day, "effective_from": day, "lists": lists},
                                                indent=1) + "\n")
    if with_log:
        (d / "fetch_log.json").write_text("{}\n")
    return d


# ---------------------------------------------------------------- the decision
def test_same_members_and_fresh_snapshot_opens_nothing(tmp_path):
    snap(tmp_path / "committed", "2026-12-18")
    snap(tmp_path / "fetched", "2026-12-26")
    d = wc.index_lists_decision(tmp_path / "fetched", tmp_path / "committed", SAT, fetch_rc=0)
    assert d["open_pr"] is False and "unchanged" in d["reason"]


def test_changed_members_open_a_pr(tmp_path):
    snap(tmp_path / "committed", "2026-12-18")
    snap(tmp_path / "fetched", "2026-12-26", m30=[("BEL", "INE263A01024"), ("DIXON", "INE935N01020")])
    d = wc.index_lists_decision(tmp_path / "fetched", tmp_path / "committed", SAT, fetch_rc=0)
    assert d["open_pr"] is True and d["snapshot"].endswith("2026-12-26")
    assert d["changes"] == {"nifty200_momentum30": {"added": ["DIXON"], "removed": ["TRENT"]}}


def test_old_snapshot_with_same_members_opens_a_pr(tmp_path):
    old = (SAT - dt.timedelta(days=wc.REFRESH_AFTER_DAYS)).isoformat()
    snap(tmp_path / "committed", old)
    snap(tmp_path / "fetched", "2026-12-26")
    d = wc.index_lists_decision(tmp_path / "fetched", tmp_path / "committed", SAT, fetch_rc=0)
    assert d["open_pr"] is True and "days old" in d["reason"] and d["changes"] == {}
    younger = (SAT - dt.timedelta(days=wc.REFRESH_AFTER_DAYS - 1)).isoformat()
    snap(tmp_path / "c2", younger)
    assert wc.index_lists_decision(tmp_path / "fetched", tmp_path / "c2", SAT, fetch_rc=0)["open_pr"] is False


def test_refresh_age_leaves_time_to_review_before_the_lists_expire():
    import quality_lists
    max_age = quality_lists.load_config().get("max_age_months", 7)
    # a PR opened at REFRESH_AFTER_DAYS still has at least about two months before the 7-month expiry
    assert wc.REFRESH_AFTER_DAYS + 60 <= max_age * 30


@pytest.mark.parametrize("why,kwargs,rc", [
    ("fetch failed", {}, 2),                                                  # index_lists.py exit 2: a list failed
    ("missing", {"m30": None}, 0),                                            # a committed list is not in the fetch
    ("sha256", {"tamper": True}, 0),                                          # the fetched file != its manifest
    ("file name", {"bad_name": True}, 0),                                     # a path outside the snapshot
])
def test_incomplete_or_bad_fetch_opens_nothing(tmp_path, why, kwargs, rc):
    snap(tmp_path / "committed", "2026-06-01")                                # old: would open a PR if the fetch were OK
    snap(tmp_path / "fetched", "2026-12-26", **kwargs)
    d = wc.index_lists_decision(tmp_path / "fetched", tmp_path / "committed", SAT, fetch_rc=rc)
    assert d["open_pr"] is False and why in d["reason"], d


def test_no_fetched_snapshot_opens_nothing(tmp_path):
    snap(tmp_path / "committed", "2026-06-01")
    d = wc.index_lists_decision(tmp_path / "nothing", tmp_path / "committed", SAT, fetch_rc=0)
    assert d["open_pr"] is False and "no fetched snapshot" in d["reason"]


def test_no_committed_snapshot_opens_a_pr(tmp_path):
    snap(tmp_path / "fetched", "2026-12-26")
    d = wc.index_lists_decision(tmp_path / "fetched", tmp_path / "none", SAT, fetch_rc=0)
    assert d["open_pr"] is True


def test_decide_cli_writes_github_output(tmp_path, capsys):
    snap(tmp_path / "committed", "2026-12-18")
    snap(tmp_path / "fetched", "2026-12-26", n50=N50[:2] + [("ITC", "INE154A01025")])
    out = tmp_path / "gh"
    assert wc.main(["index-lists-decide", "--fetched", str(tmp_path / "fetched"), "--committed",
                    str(tmp_path / "committed"), "--rc", "0", "--today", "2026-12-26", "--github-output", str(out)]) == 0
    o = out.read_text()
    assert "open_pr=true\n" in o and f"snapshot={tmp_path / 'fetched' / '2026-12-26'}\n" in o
    assert "INFY" in capsys.readouterr().out


# ---------------------------------------------------------------- the PR (REST API, fake)
class FakeApi:
    def __init__(self, ref_exists=False, open_pr=False, pr_status=201):
        self.calls, self.ref_exists, self.open_pr, self.pr_status = [], ref_exists, open_pr, pr_status
        self.blobs = {}

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.endswith("/git/ref/heads/main"):
            return 200, {"object": {"sha": "m" * 40}}
        if method == "GET" and path.endswith("/git/commits/" + "m" * 40):
            return 200, {"tree": {"sha": "t" * 40}}
        if method == "POST" and path.endswith("/git/blobs"):
            sha = hashlib.sha1(body["content"].encode()).hexdigest()
            self.blobs[sha] = base64.b64decode(body["content"])
            return 201, {"sha": sha}
        if method == "POST" and path.endswith("/git/trees"):
            return 201, {"sha": "n" * 40}
        if method == "POST" and path.endswith("/git/commits"):
            return 201, {"sha": "c" * 40}
        if method == "GET" and path.endswith(f"/git/ref/heads/{wc.INDEX_LISTS_BRANCH}"):
            return (200, {"object": {"sha": "o" * 40}}) if self.ref_exists else (404, {"message": "Not Found"})
        if method in ("PATCH", "POST") and "/git/refs" in path:
            return (200 if method == "PATCH" else 201), {"ref": f"refs/heads/{wc.INDEX_LISTS_BRANCH}"}
        if method == "GET" and "/pulls?" in path:
            return 200, ([{"html_url": "https://github.com/o/r/pull/9", "number": 9}] if self.open_pr else [])
        if method == "POST" and path.endswith("/pulls"):
            if self.pr_status != 201:
                return self.pr_status, {"message": "GitHub Actions is not permitted to create or approve pull requests."}
            return 201, {"html_url": "https://github.com/o/r/pull/10", "number": 10}
        raise AssertionError(f"unexpected call {method} {path}")


def _paths(api):
    tree = next(b for m, p, b in api.calls if m == "POST" and p.endswith("/git/trees"))
    return tree, [e["path"] for e in tree["tree"]]


def test_pr_commits_only_the_snapshot_to_the_bot_branch_and_opens_a_pr(tmp_path):
    s = snap(tmp_path / "fetched", "2026-12-26", with_log=True)
    api = FakeApi()
    r = wc.index_lists_pr(s, api, "o/r", changes={"nifty50": {"added": ["ITC"], "removed": ["INFY"]}},
                          reason="members changed", run_id="55")
    assert r["status"] == "PR_OPENED" and r["url"].endswith("/pull/10")
    tree, paths = _paths(api)
    assert tree["base_tree"] == "t" * 40
    assert sorted(paths) == [f"engine/config/index_lists/2026-12-26/{n}" for n in
                             ("fetch_log.json", "ind_nifty200Momentum30_list.csv", "ind_nifty50list.csv", "manifest.json")]
    assert all(p.startswith("engine/config/index_lists/") for p in paths)       # the staged-path guard
    assert all(e["mode"] == "100644" and e["type"] == "blob" for e in tree["tree"])
    # the exact bytes of the snapshot go up
    assert sorted(api.blobs.values()) == sorted((s / Path(p).name).read_bytes() for p in paths)
    commit = next(b for m, p, b in api.calls if m == "POST" and p.endswith("/git/commits"))
    assert commit["parents"] == ["m" * 40] and "G261" in commit["message"]
    ref = next(b for m, p, b in api.calls if m == "POST" and p.endswith("/git/refs"))
    assert ref == {"ref": f"refs/heads/{wc.INDEX_LISTS_BRANCH}", "sha": "c" * 40}
    pr = next(b for m, p, b in api.calls if m == "POST" and p.endswith("/pulls"))
    assert pr["base"] == "main" and pr["head"] == wc.INDEX_LISTS_BRANCH
    assert pr["title"].startswith("data: index constituent lists 2026-12-26")
    body = pr["body"]
    assert "ITC" in body and "INFY" in body and "niftyindices.com" in body
    assert "does not start" in body and "empty commit" in body and "close and reopen" in body   # how checks run
    # never main: no write call names main
    for m, p, b in api.calls:
        if m in ("POST", "PATCH") and "/git/refs" in p:
            assert "main" not in p and "main" not in json.dumps(b)


def test_pr_updates_an_existing_branch_and_reuses_an_open_pr(tmp_path):
    s = snap(tmp_path / "fetched", "2026-12-26")
    api = FakeApi(ref_exists=True, open_pr=True)
    r = wc.index_lists_pr(s, api, "o/r", changes={}, reason="old", run_id="56")
    assert r["status"] == "PR_UPDATED" and r["url"].endswith("/pull/9")
    patch = next((p, b) for m, p, b in api.calls if m == "PATCH")
    assert patch[0].endswith(f"/git/refs/heads/{wc.INDEX_LISTS_BRANCH}") and patch[1] == {"sha": "c" * 40, "force": True}
    assert not any(m == "POST" and p.endswith("/pulls") for m, p, b in api.calls)


def test_pr_not_allowed_keeps_the_branch_and_says_how_to_open_it(tmp_path):
    s = snap(tmp_path / "fetched", "2026-12-26")
    r = wc.index_lists_pr(s, FakeApi(pr_status=403), "o/r", changes={}, reason="old", run_id="57")
    assert r["status"] == "BRANCH_ONLY"
    assert f"https://github.com/o/r/compare/main...{wc.INDEX_LISTS_BRANCH}" in r["note"]


def test_pr_refuses_a_bad_snapshot(tmp_path):
    for kwargs in ({"tamper": True}, {"bad_name": True}):
        s = snap(tmp_path / str(len(kwargs)) / "x", "2026-12-26", **kwargs)
        api = FakeApi()
        with pytest.raises(ValueError):
            wc.index_lists_pr(s, api, "o/r", changes={}, reason="r", run_id="1")
        assert not any(m in ("POST", "PATCH") for m, p, b in api.calls)          # nothing written
    bad = tmp_path / "notadate"
    bad.mkdir()
    (bad / "manifest.json").write_text("{}")
    with pytest.raises(ValueError):
        wc.index_lists_pr(bad, FakeApi(), "o/r", changes={}, reason="r", run_id="1")


def test_pr_branch_is_never_main_or_a_data_branch():
    for b in ("main", "master", "market-data", "news-facts", "paper-ledger", "daily-log"):
        with pytest.raises(ValueError):
            wc._check_branch(b)
    wc._check_branch(wc.INDEX_LISTS_BRANCH)


# ---------------------------------------------------------------- the workflow text
def _jobs():
    jobs = WF.split("\njobs:\n", 1)[1]
    return {p.lstrip("\n").split(":", 1)[0].strip(): p for p in re.split(r"\n(?=  [a-z_]+:\n)", "\n" + jobs) if p.strip()}


def _code(block):
    return "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("#"))


def test_index_lists_job_follows_the_gate_with_least_permissions():
    jobs = _jobs()
    assert list(jobs) == ["gate", "fetch", "commit", "index_lists"]
    j = _code(jobs["index_lists"])
    assert "needs: gate" in j and "if: needs.gate.outputs.run == 'true'" in j
    perms = re.search(r"    permissions:\n((?:      .+\n)+)", j + "\n").group(1)
    assert sorted(ln.split("#")[0].strip() for ln in perms.splitlines()) == ["contents: write", "pull-requests: write"]
    assert "pull-requests" not in _code(jobs["commit"]) and "pull-requests" not in _code(WF.split("\njobs:\n")[0])
    assert '[ "$GITHUB_REF" = refs/heads/main ] || {' in j and '[ "$GITHUB_EVENT_NAME" != pull_request ]' in j
    assert "persist-credentials: false" in j and "ref: main" in j


def test_index_lists_job_uses_the_probe_route_and_never_pushes():
    j = _code(_jobs()["index_lists"])
    assert "python engine/sources/index_lists.py --out /tmp/il --log /tmp/index_lists_log.json" in j
    assert ("python3 engine/ops/weekly_chain.py index-lists-decide --fetched /tmp/il --committed "
            "engine/config/index_lists --rc \"$CONSTITUENTS_RC\"") in j
    assert "python3 engine/ops/weekly_chain.py index-lists-pr" in j and "--committed engine/config/index_lists" in j
    assert "if: steps.decide.outputs.open_pr == 'true'" in j
    assert "GH_TOKEN: ${{ github.token }}" in j
    assert not re.search(r"\bgit\s+(push|commit|add)\b", j)                     # REST API only, never a push
    assert "HEAD:main" not in j


def test_probe_route_unchanged():
    probe = (REPO / ".github" / "workflows" / "benchmarks_probe.yml").read_text(encoding="utf-8")
    assert "python engine/sources/index_lists.py --out /tmp/il --log /tmp/index_lists_log.json" in probe
