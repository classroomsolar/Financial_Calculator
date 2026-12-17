"""PF-1 (G011): the Z.1 spot-check record format (engine/ops/spotcheck.py). Counts only, no text; checks timed
11:15-23:59 IST (D74); a Z.1 record needs >= 40 facts checked."""
from __future__ import annotations

import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import spotcheck as sc  # noqa: E402


def paper(code="FE", reader="gemini", checked=10, company=0, number=1, page=0):
    return {"paper": code, "reader": reader, "facts_checked": checked,
            "facts_wrong": {"company": company, "number": number, "page": page}}


def rec(**kw):
    papers = kw.pop("papers", [paper("FE"), paper("ET"), paper("Mint"), paper("BS", number=0)])
    return sc.build_record("2026-12-24", papers, checked_by="claude-session", checked_at_ist="2026-12-24T14:30+05:30", **kw)


def test_a_good_record_validates_and_has_rates():
    r = rec(z1=True)
    sc.validate(r)
    assert r["facts_checked"] == 40 and r["facts_wrong"] == {"company": 0, "number": 3, "page": 0}
    assert r["error_rate"] == 0.075 and r["papers"][0]["error_rate"] == 0.1
    assert r["z1"] is True and r["schema"] == "spotcheck 1"
    json.dumps(r)


def test_text_fields_are_refused():
    r = rec()
    for bad in ("note", "fact_text", "quote", "headline"):
        d = copy.deepcopy(r); d[bad] = "Reliance said revenue rose"
        with pytest.raises(sc.SpotcheckError, match="unknown key"):
            sc.validate(d)
    d = copy.deepcopy(r); d["papers"][0]["note"] = "x"
    with pytest.raises(sc.SpotcheckError, match="unknown key"):
        sc.validate(d)
    d = copy.deepcopy(r); d["checked_by"] = "Jay said the number on page 3 was wrong"
    with pytest.raises(sc.SpotcheckError, match="checked_by"):
        sc.validate(d)
    d = copy.deepcopy(r); d["papers"][0]["facts_checked"] = "ten"
    with pytest.raises(sc.SpotcheckError):
        sc.validate(d)
    d = copy.deepcopy(r); d["papers"][0]["facts_wrong"]["company"] = "Infosys"
    with pytest.raises(sc.SpotcheckError):
        sc.validate(d)


@pytest.mark.parametrize("t", ["2026-12-24T09:15+05:30", "2026-12-24T10:00+05:30", "2026-12-24T11:14+05:30",
                               "2026-12-24T11:00:00+05:30"])
def test_checks_inside_the_quiet_window_or_before_are_refused(t):
    with pytest.raises(sc.SpotcheckError, match="11:15"):
        sc.build_record("2026-12-24", [paper()], checked_by="s", checked_at_ist=t)


def test_window_edges_and_other_rules_on_time():
    sc.build_record("2026-12-24", [paper()], checked_by="s", checked_at_ist="2026-12-24T11:15+05:30")
    sc.build_record("2026-12-24", [paper()], checked_by="s", checked_at_ist="2026-12-24T23:59+05:30")
    for t in ("2026-12-25T00:00+05:30",            # next day: after 23:59
              "2026-12-24T14:30",                  # no zone: IST must be explicit
              "2026-12-24T09:00Z",                 # UTC: refused, not converted silently
              "2026-12-23T14:30+05:30",            # not the paper's day
              "tomorrow"):
        with pytest.raises(sc.SpotcheckError):
            sc.build_record("2026-12-24", [paper()], checked_by="s", checked_at_ist=t)


def test_z1_record_needs_at_least_40_facts():
    with pytest.raises(sc.SpotcheckError, match="40"):
        rec(z1=True, papers=[paper("FE"), paper("ET"), paper("Mint", checked=9)])
    r = rec(z1=False, papers=[paper("FE")])         # a small non-Z.1 check is fine
    sc.validate(r)
    d = rec(z1=True); d["papers"][0]["facts_checked"] = 5; d["facts_checked"] = 35
    with pytest.raises(sc.SpotcheckError):
        sc.validate(d)


def test_counts_must_add_up_and_be_sane():
    r = rec()
    d = copy.deepcopy(r); d["error_rate"] = 0.5
    with pytest.raises(sc.SpotcheckError, match="error_rate"):
        sc.validate(d)
    d = copy.deepcopy(r); d["facts_checked"] = 41
    with pytest.raises(sc.SpotcheckError, match="facts_checked"):
        sc.validate(d)
    with pytest.raises(sc.SpotcheckError, match="more wrong"):
        rec(papers=[paper(checked=2, company=1, number=1, page=1)])
    with pytest.raises(sc.SpotcheckError):
        rec(papers=[paper(checked=0, number=0)])
    with pytest.raises(sc.SpotcheckError):
        rec(papers=[paper(number=-1)])
    with pytest.raises(sc.SpotcheckError):
        rec(papers=[paper(checked=True)])


def test_paper_reader_and_duplicates():
    with pytest.raises(sc.SpotcheckError, match="paper"):
        rec(papers=[paper("TOI")])
    with pytest.raises(sc.SpotcheckError, match="reader"):
        rec(papers=[paper(reader="gpt")])
    with pytest.raises(sc.SpotcheckError, match="twice"):
        rec(papers=[paper("FE"), paper("FE")])
    with pytest.raises(sc.SpotcheckError, match="date"):
        sc.build_record("24 Dec", [paper()], checked_by="s", checked_at_ist="2026-12-24T14:30+05:30")


def test_cli_prints_json_and_refuses(capsys, tmp_path):
    args = ["write", "--date", "2026-12-24", "--checked-by", "claude-session", "--checked-at", "2026-12-24T14:30+05:30",
            "--z1", "--paper", "FE:gemini:10:0:1:0", "--paper", "ET:gemini:10:0:0:0",
            "--paper", "Mint:gemini:10:1:0:0", "--paper", "BS:gemini:10:0:0:0"]
    assert sc.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["facts_checked"] == 40 and out["error_rate"] == 0.05 and out["z1"] is True
    f = tmp_path / "spotcheck_2026-12-24.json"
    assert sc.main(args + ["--out", str(f)]) == 0
    capsys.readouterr()
    assert sc.main(["check", str(f)]) == 0
    # refused: quiet window, bad spec
    assert sc.main(["write", "--date", "2026-12-24", "--checked-by", "s", "--checked-at", "2026-12-24T10:00+05:30",
                    "--paper", "FE:gemini:10:0:0:0"]) == 2
    assert sc.main(["write", "--date", "2026-12-24", "--checked-by", "s", "--checked-at", "2026-12-24T12:00+05:30",
                    "--paper", "FE:gemini:ten"]) == 2
    bad = tmp_path / "bad.json"; bad.write_text(json.dumps({"schema": "spotcheck 1", "note": "x"}))
    assert sc.main(["check", str(bad)]) == 2
    assert sc.main(["check", str(tmp_path / "missing.json")]) == 2


def test_checked_by_with_newline_is_refused():
    # M8 (audit Q1): "$" matched before a trailing newline, so "claude-session\n" was accepted.
    r = rec(z1=True)
    r["checked_by"] = "claude-session\n"
    with pytest.raises(sc.SpotcheckError):
        sc.validate(r)


def test_date_with_newline_is_refused_by_the_pattern():
    r = rec(z1=True)
    r["date"] = "2026-12-24\n"
    with pytest.raises(sc.SpotcheckError, match="YYYY-MM-DD"):
        sc.validate(r)
