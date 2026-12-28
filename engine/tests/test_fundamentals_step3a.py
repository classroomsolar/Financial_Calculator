"""Lender types of the company list: every one has a source and a review (evidence in fundamentals_sources.json). The old
search for free fundamentals (readers and build tool) was removed on 29 Dec 2026: it never found a source."""
import csv
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import fundamentals as fm  # noqa: E402
from universe import classify  # noqa: E402

CFG = ENGINE / "config"
UNI = CFG / "universe"


def test_sources_config_has_no_forbidden_source():
    cfg = json.loads((CFG / "fundamentals_sources.json").read_text(encoding="utf-8"))
    bad = re.compile(r"(?i)bseindia|screener|tickertape|moneycontrol|yahoo|nseindia\.com/api")
    for c in cfg["candidates"] + cfg["mcp_endpoints"]:
        assert c["url"].startswith("https://") and not bad.search(c["url"])
    for g in cfg["field_groups"].values():
        assert set(g["working_sources"]) <= {c["id"] for c in cfg["candidates"]}


# ---------------------------------------------------------------- lender types
def test_all_23_lender_types_resolved_with_sourced_reviewed_rows():
    cov = json.loads((UNI / "classification_coverage.json").read_text(encoding="utf-8"))
    assert cov["financial"]["type_unresolved"] == 0 and cov["gaps"]["financial_type"] == []
    assert cov["override_problems"] == []
    universe = {r["symbol"]: r for r in classify.read_universe(UNI / "nifty500.csv")}
    with open(UNI / "classification_overrides.csv", encoding="utf-8", newline="") as fh:
        ov = list(csv.DictReader(fh))
    assert len(ov) == 23
    evidence = {e["symbol"]: e for e in json.loads((CFG / "fundamentals_sources.json").read_text(
        encoding="utf-8"))["lender_type_evidence"]}
    for r in ov:
        assert fm.check_source(r["source"]) is None and r["reviewed_by"]
        # G103: the 19 lender rows were confirmed by Jay on 27 Dec 2026; the four banks keep their first review
        assert r["reviewed_on"] == ("2026-12-08" if r["financial_type"] == "bank" else "2026-12-27")
        assert universe[r["symbol"]]["financial_type"] == r["financial_type"]
        assert universe[r["symbol"]]["is_financial"] == "yes"
        assert evidence[r["symbol"]]["financial_type"] == r["financial_type"]
        if r["financial_type"] == "bank":
            assert r["source"] == "https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=3657"
        elif r["financial_type"] == "nbfc":
            assert r["source"].endswith("List_of_NBFCs_and_ARCs_registered_with_the_RBI.XLSX")
            assert evidence[r["symbol"]]["rbi_classification"] in ("ICC", "ICC*", "IFC", "MFI", "CIC")
