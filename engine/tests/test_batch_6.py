"""Batch 6, a quick site (G400, P3-3): the list file in two parts. The highest closes for the stop 20% below the highest close (D22b) go into
website/data/latest_part2.json and are never left out for their size. SYNTHETIC data only. The page itself: website/tests/playwright_check.py
(part2_scenarios) and test_wealth_core.mjs."""
from __future__ import annotations

import copy
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402

import jsonschema_lite  # noqa: E402
import run_daily  # noqa: E402
import validate_latest_json as V  # noqa: E402
from decision import latest21  # noqa: E402
from ops import health_report as hr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))
NAME = "latest_part2.json"


@pytest.fixture(scope="module")
def morning(tmp_path_factory):
    return H.run(H.env(tmp_path_factory.mktemp("batch6")))["doc"]


@pytest.fixture()
def doc(morning):
    return copy.deepcopy(morning)


# ---------------------------------------------------------------- the shorter way of writing
def test_the_steps_give_back_every_price_to_the_paisa():
    rng = random.Random(6)
    for _ in range(300):
        n = rng.randint(1, 60)
        idx = sorted(rng.sample(range(1300), n))
        paise = sorted(rng.sample(range(1, 20_000_000), n), reverse=True)
        points = [(i, round(p / 100, 2)) for i, p in zip(idx, paise)]
        steps = latest21._peak_steps([(i, round(v * 100)) for i, v in points])
        assert latest21.peak_points({"p": steps}, 1300) == points
        assert all(type(x) is int and x >= 0 for x in steps)


@pytest.mark.parametrize("p", [None, [], [0], [0, 100, 1], [0.0, 100], [0, 100.5], [True, 100], [-1, 100], [0, 0], [0, 100, 0, 5], [0, 100, 1, 0],
                               [0, 100, 1, -5], [0, 100, 1, 100], [5, 100], [0, 100, 5, 1], [[0, 0.0]], [[1, 5.0], [0, 4.0]], [[0, 5.0], [1, 5.0]], [[0, "5"]]])
def test_a_broken_list_of_points_is_refused(p):
    with pytest.raises(ValueError):
        latest21.peak_points({"p": p}, 5)


def test_a_list_from_before_this_batch_still_counts():
    """Its points are [index, rupees] pairs, inside latest.json: on the day of the change it is the list on the site until the next run."""
    assert latest21.peak_points({"p": [[0, 420.0], [3, 300.05], [4, 250]]}, 5) == [(0, 420.0), (3, 300.05), (4, 250.0)]


# ---------------------------------------------------------------- never left out
def test_no_size_leaves_the_highest_closes_out(tmp_path, monkeypatch):
    """P3-3: with all companies the block was 1.42 MB, over its limit of 450,000 bytes, and went as a whole."""
    real = latest21.peak_staircase_block

    def big(st, asof):
        b = real(st, asof)
        one = next(iter(b["symbols"].values()))
        b["symbols"].update({f"SYN{i:05d}": one for i in range(12000)})
        return b
    monkeypatch.setattr(latest21, "peak_staircase_block", big)
    d = H.run(H.env(tmp_path))["doc"]
    assert d["pipeline_status"]["sources"]["peak_staircase"]["status"] == "ok"
    assert latest21.compact_size(d["peak_staircase"]) > 450_000 and not any("size" in e for e in V._check_sw2(d))
    assert not hasattr(latest21, "PEAK_STAIRCASE_MAX_BYTES")


def test_a_fault_of_one_stock_takes_out_only_that_stock(doc):
    b = doc["peak_staircase"]
    a, c = sorted(b["symbols"])[:2]
    n = len(b["symbols"])
    b["symbols"][a]["p"][1] *= 10                             # its last point is no longer its close
    b["symbols"][c]["p"] = [0, 100, 0, 5]                     # no list of points
    errors, lines = run_daily.publish_gate(doc)
    assert errors == [] and any("peak_staircase" in x for x in lines)
    assert len(b["symbols"]) == n - 2 and {a, c} <= set(b["skipped"]) and doc["peak_staircase"] is b
    assert b["skipped"][a].startswith("NOT_PLAUSIBLE") and V.validate(doc, "2.1") == []
    src = doc["pipeline_status"]["sources"]["peak_staircase"]
    assert src["status"] == "ok" and src["symbols"] == n - 2


def test_a_fault_of_the_block_itself_still_takes_it_out(doc):
    doc["peak_staircase"]["asof"] = "2020-01-01"
    errors, _ = run_daily.publish_gate(doc)
    assert errors == [] and "peak_staircase" not in doc
    assert doc["pipeline_status"]["sources"]["peak_staircase"]["status"] == "failed"


# ---------------------------------------------------------------- the two files
def test_the_run_writes_two_parts_of_the_same_run(tmp_path, capsys):
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", H.NOW.isoformat(), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    d, p2 = (json.loads((tmp_path / f).read_text(encoding="utf-8")) for f in ("latest.json", NAME))
    assert "peak_staircase" not in d and "weekly_ranks" not in p2                     # D250: that one stays in the first part
    assert p2["peak_staircase"]["symbols"] and p2["schema"] == latest21.PART2_SCHEMA and p2["synthetic"] is True
    assert (p2["data_asof"], p2["generated_at_ist"]) == (d["data_asof"], d["generated_at_ist"])
    assert V.validate_part2(p2, latest=d) == [] and jsonschema_lite.check(p2, CONTRACT["x-part2-file"]) == []
    assert f"{NAME} written" in text and text.rstrip().splitlines()[-1].startswith("PASS ")
    cli = lambda *a: subprocess.run([sys.executable, str(ROOT / "engine" / "validate_latest_json.py"), *a], capture_output=True, text=True)  # noqa: E731
    r = cli("--part2", str(tmp_path / NAME), "--latest", str(out))
    assert r.returncode == 0 and r.stdout.startswith("PASS ") and "highest closes of" in r.stdout
    (tmp_path / NAME).write_text(json.dumps(dict(p2, generated_at_ist="2026-01-01T00:00:00+05:30")), encoding="utf-8")
    assert cli("--part2", str(tmp_path / NAME), "--latest", str(out)).returncode == 1


def test_the_check_of_the_second_part(doc):
    p2 = latest21.part2_doc(doc)
    d = {k: v for k, v in doc.items() if k != "peak_staircase"}
    assert V.validate_part2(p2, latest=d) == []
    assert any("generated_at_ist" in e for e in V.validate_part2(dict(p2, generated_at_ist="x"), latest=d))
    assert any("data_asof" in e for e in V.validate_part2(dict(p2, data_asof="2026-01-01"), latest=d))
    assert V.validate_part2(dict(p2, schema="nope")) and V.validate_part2(dict(p2, holdings=[1])) and V.validate_part2([])
    bad = copy.deepcopy(p2)
    s = next(iter(bad["peak_staircase"]["symbols"]))
    bad["peak_staircase"]["symbols"][s]["p"][1] += 500
    assert any(s in e and "is not the close" in e for e in V.validate_part2(bad, latest=d))
    assert V.validate_part2(dict(p2, peak_staircase=None), latest=d) == []              # this run built none: the list says so


def test_a_second_part_that_cannot_be_written_is_named_in_the_list(doc, tmp_path, monkeypatch):
    """The old file goes, the list still comes out, and it says itself that the stop is checked only in part."""
    out = tmp_path / "latest.json"
    (tmp_path / NAME).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(latest21, "part2_doc", lambda d: (_ for _ in ()).throw(OSError("SYNTHETIC")))
    lines = run_daily.write_list_files(out, doc)
    d = json.loads(out.read_text(encoding="utf-8"))
    assert any(x.startswith(f"WARNING {NAME} not written") for x in lines) and not (tmp_path / NAME).exists()
    assert d["pipeline_status"]["sources"]["peak_staircase"]["status"] == "failed" and V.validate(d, "2.1") == []


def test_both_parts_are_published_together():
    flow = (ROOT / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
    assert 'FILES="website/data/latest.json website/data/latest_part2.json website/data/price_history.json"' in flow
    assert "--part2 website/data/latest_part2.json" in (ROOT / ".github" / "workflows" / "health_check.yml").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the health check
def test_the_health_check_misses_the_second_part(doc):
    p2 = latest21.part2_doc(doc)
    d = {k: v for k, v in doc.items() if k != "peak_staircase"}
    assert hr.part2_check(d, p2)["state"] == "OK"
    assert "missing" in hr.part2_check(d, {})["reason"]
    assert "another run" in hr.part2_check(d, dict(p2, generated_at_ist="2026-01-01T00:00:00+05:30"))["reason"]
    assert "no highest closes" in hr.part2_check(d, dict(p2, peak_staircase=None))["reason"]
    failed = copy.deepcopy(d)
    failed["pipeline_status"]["sources"]["peak_staircase"] = {"status": "failed", "error": "SYNTHETIC", "asof": None}
    assert "SYNTHETIC" in hr.part2_check(failed, p2)["reason"]
    assert hr.part2_check(doc, {})["state"] == "OK"                                     # a list from before Batch 6 carries them itself


def test_a_missing_second_part_is_a_red_problem(doc):
    d = {k: v for k, v in doc.items() if k != "peak_staircase"}
    rec = hr.build(H.NOW, expected=H.NOW.date(), holidays=set(), logs=[], runs=[], manifest=None, md_subject=None, latest=d, run_status=None,
                   tags=set(), trigger="test", part2={})
    assert [p["class"] for p in rec["problems"] if NAME in p["text"]] == ["OPERATIONAL"]
    rec = hr.build(H.NOW, expected=H.NOW.date(), holidays=set(), logs=[], runs=[], manifest=None, md_subject=None, latest=d, run_status=None,
                   tags=set(), trigger="test")
    assert not [p for p in rec["problems"] if NAME in p["text"]]                       # not asked for


# ---------------------------------------------------------------- the page: only what it needs
def test_the_page_opens_without_the_big_files():
    app = (ROOT / "website" / "assets" / "app.js").read_text(encoding="utf-8")
    start = app[app.index("  function start() {"):app.index("  function loadLive(")]
    assert "price_history" not in start and "KEEP.read('file').raw ? { high: readSide('high') } : {}" in start
    assert "return S.real ? null : needSample();" in start
    # no request may ever name a stock: the big files are fetched by a fixed name
    assert "high: ['data/latest_part2.json', W.part2Pair], hist: ['data/price_history.json', W.priceHistoryPair]" in app
