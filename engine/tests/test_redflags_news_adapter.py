"""Step 2D <- 2B contract (C1, C3, C4 of the shared Step 2 contract, 8 Dec 2026): the 2B facts_file adapter,
run.py --newspaper-facts with either shape, paper codes FE/ET/Mint/BS and the `evidence` field name.
SYNTHETIC inputs only (fixtures/redflags/news_facts_2B_SYNTHETIC.json)."""
import copy
import datetime as dt
import json
from pathlib import Path

import pytest

from build_latest import load_red_flags
from redflags import company_map, news_adapter, rules, run as rf_run, sources

ENGINE = Path(__file__).resolve().parents[1]
FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
NOW = dt.datetime(2026, 12, 8, 7, 30, tzinfo=sources.IST)
UNI = company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")
DOC_2B = json.loads((FIX / "news_facts_2B_SYNTHETIC.json").read_text(encoding="utf-8"))


def _build(facts, ignored=(), mode="off"):
    return rf_run.build({**CFG, "newspaper_link_mode": mode}, now=NOW, official_items=[], source_status={},
                        newspaper_facts=facts, universe=UNI, universe_info={"status": "ok", "symbols": len(UNI)},
                        synthetic=True, pre_ignored=list(ignored))


def test_paper_codes_are_the_contract_codes():
    assert set(rules.PAPERS) == {"FE", "ET", "Mint", "BS"}           # C1: "MINT" is retired
    assert news_adapter.normalise_paper("MINT") == "Mint"
    assert news_adapter.normalise_paper("Mint") == "Mint"
    assert news_adapter.normalise_paper("FE") == "FE"


def test_adapter_gives_the_expected_flat_facts():
    facts, ignored = news_adapter.from_news_facts(DOC_2B)
    assert [f["id"] for f in facts] == ["Mint-p3-red_flags-1", "ET-p9-red_flags-1", "MINT-p7-red_flags-1"]
    alpha = facts[0]
    assert {k: alpha[k] for k in ("type", "company", "symbol", "hard_event", "paper", "page", "edition_date")} == {
        "type": "auditor_resignation", "company": "Synthalpha Steel", "symbol": "SYN_ALPHA", "hard_event": True,
        "paper": "Mint", "page": 3, "edition_date": "2026-12-08"}
    assert alpha["summary"].startswith("SYNTHETIC: statutory auditor")
    assert facts[1]["symbol"] is None and facts[1]["unresolved_reason"].startswith("2B resolver: UNRESOLVED")
    assert facts[2]["paper"] == "Mint"                                   # legacy MINT normalised
    assert [f for f in facts if rules.validate_newspaper_fact(f)] == []
    assert len(ignored) == 1 and ignored[0]["reason"].startswith("OTHER_TYPE")
    assert ignored[0]["id"] == "FE-p6-red_flags-1" and ignored[0]["paper"] == "FE"


def test_adapter_end_to_end_levels_and_c3_rows(tmp_path):
    facts, ignored = news_adapter.from_news_facts(DOC_2B)
    doc = _build(facts, ignored)
    rows = {r["symbol"]: r for r in doc["newspaper_only"]}
    assert set(rows) == {"SYN_ALPHA", "SYN_GAMMA"}
    assert rows["SYN_ALPHA"]["level"] == rules.CONFIRMED and rows["SYN_ALPHA"]["hard_event"] is True
    assert rows["SYN_GAMMA"]["level"] == rules.SUSPECTED and rows["SYN_GAMMA"]["type"] == "guidance_cut"
    assert rows["SYN_ALPHA"]["source_ref"] == ["Mint 2026-12-08 p.3"]
    assert rows["SYN_GAMMA"]["source_ref"] == ["Mint 2026-12-08 p.7"]
    for r in rows.values():                                               # C3 row shape
        assert {"symbol", "type", "level", "evidence"} <= set(r) and "sources" not in r
        assert "link" not in r                                            # no link while newspaper_link_mode is off
        for e in r["evidence"]:
            assert e["source_kind"] == "newspaper" and e["source"] == "Mint" and e["paper"] == "Mint"
    assert [u["types"] for u in doc["unresolved"]] == [["pledge_increase"]]
    assert doc["unresolved"][0]["reason"].startswith("2B resolver: UNRESOLVED")
    assert any(i["reason"].startswith("OTHER_TYPE") and i.get("id") == "FE-p6-red_flags-1" for i in doc["ignored"])
    assert doc["counts"]["ignored"] == len(doc["ignored"])
    # Step 3 switch on: the same flags reach load_red_flags and veto buys
    doc = _build(facts, ignored, mode="nse_quote")
    p = tmp_path / "rf.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    by_sym, _, status = load_red_flags(p, NOW, 96)
    assert status["error"] is None
    assert by_sym == {"SYN_ALPHA": [{"type": "auditor_resignation"}], "SYN_GAMMA": [{"type": "guidance_cut"}]}


def test_adapter_rejects_other_shapes():
    with pytest.raises(ValueError):
        news_adapter.from_news_facts({"kind": "newspaper_facts", "schema_version": "news-facts-9.9", "items": {}})
    with pytest.raises(ValueError):
        news_adapter.from_news_facts([])
    bad = copy.deepcopy(DOC_2B)
    bad["items"]["red_flags"][0] = {"id": "Mint-p3-red_flags-1"}            # malformed item -> ignored, not a crash
    facts, ignored = news_adapter.from_news_facts(bad)
    assert len(facts) == 2 and any(i["reason"].startswith("MALFORMED") for i in ignored)


@pytest.mark.parametrize("shape", ["facts_file", "flat_list", "flat_dict"])
def test_run_cli_accepts_2b_facts_file_or_flat_list(tmp_path, shape):
    flat, _ = news_adapter.from_news_facts(DOC_2B)
    payload = {"facts_file": DOC_2B, "flat_list": flat, "flat_dict": {"red_flags": flat}}[shape]
    src = tmp_path / "facts.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    out = tmp_path / "rf.json"
    rc = rf_run.main(["--out", str(out), "--now", NOW.isoformat(), "--universe", str(FIX / "SYNTHETIC_universe.csv"),
                      "--newspaper-facts", str(src)], http=lambda url: (500, {}, ""))
    assert rc == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    levels = {(r["symbol"], r["type"]): r["level"] for r in doc["newspaper_only"]}
    assert levels == {("SYN_ALPHA", "auditor_resignation"): rules.CONFIRMED,
                      ("SYN_GAMMA", "guidance_cut"): rules.SUSPECTED}
    assert doc["counts"]["unresolved"] == 1


def test_run_cli_rejects_unknown_facts_file_version(tmp_path):
    src = tmp_path / "facts.json"
    src.write_text(json.dumps({**DOC_2B, "schema_version": "news-facts-0.1"}), encoding="utf-8")
    rc = rf_run.main(["--out", str(tmp_path / "rf.json"), "--now", NOW.isoformat(),
                      "--newspaper-facts", str(src)], http=lambda url: (500, {}, ""))
    assert rc == 4
