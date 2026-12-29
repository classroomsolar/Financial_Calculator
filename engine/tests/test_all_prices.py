"""Batch 4 (points 4 and 5; D216, D240; G386): the first load of the prices of all companies outside the 500. All bars SYNTHETIC."""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest
from test_universe_store import F, SyntheticMcp, manifest

from ops import nodeploy
from sources.nse_mcp import IST
from universe import all_prices as ap
from universe import backfill, store

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / ".github" / "scripts" / "all_prices_store.sh"
WF = (REPO / ".github" / "workflows" / "all_prices.yml").read_text(encoding="utf-8")
quiet = lambda *_: None  # noqa: E731


def test_the_list_is_every_company_outside_the_500():
    rows = ap.others()
    with open(ap.LIST, encoding="utf-8", newline="") as fh:
        everyone = list(csv.DictReader(fh))
    assert len(rows) == len(everyone) - 500 > 2000 and all(r["in_nifty500"] != "yes" for r in rows)


class FromSme(SyntheticMcp):
    """X traded on the SME platform (series SM) until `until`, then on the main market."""
    until = dt.date(2025, 6, 30)

    def call(self, tool, a):
        out = super().call(tool, a)
        if tool == "get_stock_history" and a["symbol"] == "X":
            for r in out.get("data") or []:
                if r["date"] <= self.until.isoformat():
                    r["series"] = "SM"
        return out


def test_the_sme_time_of_a_company_does_not_count_and_is_not_asked_again(tmp_path):
    plain, sme = F(SyntheticMcp()), F(FromSme())
    backfill.run(tmp_path / "a", ["X"], plain, log=quiet)
    backfill.run(tmp_path / "b", ["X"], sme, log=quiet)
    e = manifest(tmp_path / "b")["symbols"]["X"]
    bars = store.read_bars(store.raw_path(tmp_path / "b", "X"))
    assert e["status"] == "ok" and bars[0]["date"] > "2025-06-30" and {b["series"] for b in bars} == {"EQ"}
    assert e["sme_sessions"]["last"] <= "2025-06-30" and e["sme_sessions"]["rows"] > 200
    assert sme.calls == plain.calls                                    # not one repair call
    assert e["series_unresolved_dates"] == [] and not [f for f in e["flags"] if "COLLISION" in f]


def ist(h, m, day=30):
    return dt.datetime(2026, 12, day, h, m, tzinfo=IST)


@pytest.mark.parametrize("now, minutes, wait", [
    (ist(23, 30, 29), 470, 0), (ist(3, 0), 260, 0), (ist(7, 19), 1, 0), (ist(7, 20), 0, 251), (ist(9, 0), 0, 151),
    (ist(11, 30), 440, 0), (ist(18, 49), 1, 0), (ist(18, 50), 0, 281), (ist(22, 0), 0, 91)])
def test_the_window_stays_out_of_both_chains(now, minutes, wait):
    assert ap.window(now) == (minutes, wait)
    assert ap.window(now.astimezone(dt.timezone.utc)) == (minutes, wait)          # GitHub's clock is UTC


def test_never_stored_first_and_a_failure_is_asked_twice(tmp_path):
    mcp = SyntheticMcp(ca_fail=())
    real = mcp.call

    def call(tool, a):
        if a.get("symbol") == "Z":
            raise backfill.SourceDataError("Symbol not found: Z")
        return real(tool, a)
    mcp.call = call
    syms = ["X", "Y", "Z"]
    assert ap.left(syms, ap.manifest(tmp_path)) == syms
    backfill.run(tmp_path, syms, F(mcp), max_symbols=1, log=quiet, run_id="r")
    man = ap.manifest(tmp_path)
    assert ap.left(syms, man) == ["Y", "Z"] and ap.in_order(syms, man) == ["Y", "Z", "X"]
    n = 0
    while ap.left(syms, ap.manifest(tmp_path)):
        backfill.run(tmp_path, ap.in_order(syms, ap.manifest(tmp_path)), F(mcp), max_symbols=2, log=quiet, run_id="r")
        n += 1
        assert n < 5
    table, s = ap.coverage(tmp_path, [{"symbol": x, "company_name": x} for x in syms + ["NEW"]], {})
    by = {r["symbol"]: r for r in table}
    assert by["X"]["status"] == "ok" and by["X"]["sessions"] > 253 and by["Z"]["status"] == "failed" and by["Z"]["error"]
    assert by["NEW"]["status"] == "not asked" and s["not_ok"] == ["Z", "NEW"] and s["with_253_sessions"] == 2
    assert list(table[0]) == ap.COLUMNS


def test_command_line(tmp_path, capsys):
    out = tmp_path / "s.csv"
    assert ap.main(["symbols", "--store", str(tmp_path), "--out", str(out)]) == 0
    assert backfill.read_universe_symbols(out) == [r["symbol"] for r in ap.others()]
    capsys.readouterr()
    assert ap.main(["left", "--store", str(tmp_path)]) == 0 and int(capsys.readouterr().out) == len(ap.others())
    assert ap.main(["window"]) == 0 and int(capsys.readouterr().out) >= 0
    assert ap.main(["coverage", "--store", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out.split("COVERAGE ")[1])["status"] == {"not asked": len(ap.others())}
    assert len((tmp_path / "coverage.csv").read_text().splitlines()) == len(ap.others()) + 1


def test_the_store_script_opens_pushes_and_opens_again(tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "r.git")], check=True)
    env = {**os.environ, "STORE_REMOTE": str(tmp_path / "r.git"), "STORE_SLEEP_S": "0", "BRANCH_SLEEP_S": "0"}

    def sh(*a):
        return subprocess.run(["bash", str(SCRIPT), *a], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert sh("open", "one").returncode == 0
    for text in ("a", "b"):
        (tmp_path / "one" / "f.txt").write_text(text)
        r = sh("push", "one", f"pass {text}")
        assert r.returncode == 0, r.stderr
    assert sh("open", "two").returncode == 0
    assert (tmp_path / "two" / "f.txt").read_text() == "b"
    assert (tmp_path / "two" / nodeploy.VERCEL_PATH).read_text() == nodeploy.VERCEL_TEXT
    log = subprocess.run(["git", "-C", str(tmp_path / "r.git"), "for-each-ref", "--format=%(refname) %(subject)"],
                         capture_output=True, text=True).stdout
    assert log == "refs/heads/market-data-all pass b\n"
    n = subprocess.run(["git", "-C", str(tmp_path / "r.git"), "rev-list", "--count", "market-data-all"], capture_output=True, text=True)
    assert n.stdout.strip() == "1"
    env["STORE_REMOTE"] = str(tmp_path / "nowhere.git")                    # not reachable is not "no such branch"
    assert sh("open", "three").returncode == 1 and not (tmp_path / "three").exists()


def test_the_job_writes_only_its_own_branch():
    assert "BRANCH=market-data-all\n" in SCRIPT.read_text(encoding="utf-8") and "market-data-all" in nodeploy.NO_DEPLOY_BRANCHES
    assert "git push" not in WF and "daily-run" not in WF and "schedule:" not in WF and "pull_request" not in WF
    assert "max-parallel: 1" in WF and "branches: [all-companies]" in WF
