"""Audit 1, Part 07, step 2 (P7-1): a renamed company keeps its place on the quality lists."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_helpers as H  # noqa: E402
import quality_lists as ql  # noqa: E402
from decision import ledger as led, prices  # noqa: E402

ENGINE = Path(__file__).resolve().parents[1]
SNAP = ql.load_snapshot(ENGINE / "config" / "quality_lists" / "2026-12-08", today=dt.date(2026, 12, 30))
ISIN = {r["symbol"]: r["isin"] for r in prices.load_universe(ENGINE / "config" / "universe" / "nifty500.csv")}
KEEP = ("score", "status", "members", "applicable")


def score(sym, **kw):
    return {k: ql.score([sym], SNAP, **kw)[sym][k] for k in KEEP}


BEFORE = score("ANANDRATHI")


def test_the_universe_file_gives_the_isin():
    assert ISIN["ANANDRATHI"].startswith("INE") and all(ISIN.values())


@pytest.mark.parametrize("kw", [dict(renames={"ANANDRATHI": "ARWEALTH"}), dict(isins={"ARWEALTH": ISIN["ANANDRATHI"]}),
                                dict(renames={"ANANDRATHI": "ARWEALTH"}, isins={"ARWEALTH": "INE000000000"})], ids=["rename row", "ISIN", "rename and split"])
def test_a_renamed_member_keeps_its_score(kw):
    assert BEFORE["score"] == 1.0 and score("ARWEALTH")["score"] == 0.0 and score("ARWEALTH", **kw) == BEFORE


def test_lists_that_already_have_the_new_name_count_for_the_old_row():
    """The other order: NSE's new lists are in use (after 7 days, D163) while the company file still has the old symbol."""
    new = {**SNAP, "lists": {k: {"ARWEALTH" if s == "ANANDRATHI" else s for s in v} for k, v in SNAP["lists"].items()}}
    got = ql.score(["ANANDRATHI"], new, renames={"ANANDRATHI": "ARWEALTH"})["ANANDRATHI"]
    assert {k: got[k] for k in KEEP} == BEFORE


def test_a_split_that_changes_the_isin_and_a_stock_without_isin_change_nothing():
    assert score("ANANDRATHI", isins={"ANANDRATHI": "INE000000000"}) == BEFORE == score("ANANDRATHI", isins={"ANANDRATHI": None})


def test_no_score_of_today_moves():
    syms = sorted(ISIN)
    old, new = ql.score(syms, SNAP), ql.score(syms, SNAP, isins=ISIN, renames=led.rename_map())
    assert {s: {k: old[s][k] for k in KEEP} for s in syms} == {s: {k: new[s][k] for k in KEEP} for s in syms}


def test_members_without_a_row_are_named():
    assert ql.members_without_row(sorted(ISIN), SNAP, isins=ISIN) == ["3MINDIA", "JSWDULUX", "LATENTVIEW", "MAPMYINDIA", "SAREGAMA", "SONATSOFTW"]
    less = [s for s in ISIN if s != "ANANDRATHI"]
    assert "ANANDRATHI" in ql.members_without_row(less, SNAP, isins=ISIN)
    assert "ANANDRATHI" not in ql.members_without_row(less + ["ARWEALTH"], SNAP, isins={"ARWEALTH": ISIN["ANANDRATHI"]})
    assert ql.members_without_row(less, {"status": "QUALITY_LISTS_STALE", "lists": {}}) == []


def test_the_daily_run_hands_isin_and_renames_over_and_names_the_members(tmp_path, monkeypatch):
    e = H.env(tmp_path)
    syms = [r["symbol"] for r in prices.load_universe(e["universe"])]
    lists = {k: set(syms[:40]) | {"GONEAWAY"} for k in ql.load_config()["lists"]}
    snap = {"status": "ok", "error": None, "lists": lists, "manifest": {"snapshot_date": "2026-12-01", "effective_from": "2026-12-01"}, "dir": None}
    seen = {}
    real = ql.score
    monkeypatch.setattr(ql, "select_snapshot", lambda *a, **k: snap)
    monkeypatch.setattr(ql, "score", lambda *a, **k: seen.update(k) or real(*a, **k))
    res = H.run(e, quality_scores=None)
    assert seen["renames"]["ZOMATO"] == "ETERNAL" and set(seen["isins"]) == set(syms)
    st = res["doc"]["pipeline_status"]["sources"]["quality_lists"]
    assert st["members_without_row"] == ["GONEAWAY"] and any("GONEAWAY" in n and "QUALITY_MEMBER_WITHOUT_ROW" in n for n in res["notes"])
    import validate_latest_json as v
    assert v.validate(json.loads(json.dumps(res["doc"])), require_version="2.1") == []
