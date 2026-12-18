"""NR-3 (G022 rest): surveillance_series - symbols OUTSIDE the market-data store whose NSE series is BE / BZ
(trade-for-trade), from the NF-3 symbol master (engine/config/universe/nse_equity_symbols.csv). A WATCH note for a
holding, never a SELL; a missing master gives no list (never guessed)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))

from decision import surveillance as sv  # noqa: E402
import validate_latest_json as v  # noqa: E402


def _master(tmp_path, rows):
    p = tmp_path / "nse_equity_symbols.csv"
    p.write_text("symbol,name,series\n" + "".join(f"{s},{n},{ser}\n" for s, n, ser in rows), encoding="utf-8")
    return p


def test_surveillance_series_list_from_symbol_master(tmp_path):
    p = _master(tmp_path, [("ZETA", "", "BE"), ("ALPHA", "Alpha Ltd", "EQ"), ("INSTORE", "", "BE"),
                           ("BETA", "", "BZ"), ("GAMMA", "", "BL")])
    assert sv.surveillance_series(p, {"INSTORE", "ALPHA"}) == [{"symbol": "BETA", "series": "BZ"},
                                                                {"symbol": "ZETA", "series": "BE"}]


def test_missing_or_bad_master_gives_no_list(tmp_path):
    assert sv.surveillance_series(tmp_path / "absent.csv", set()) is None
    bad = tmp_path / "bad.csv"
    bad.write_text("ticker,series\nX,BE\n", encoding="utf-8")
    assert sv.surveillance_series(bad, set()) is None
    assert sv.reason_absent(tmp_path / "absent.csv").startswith("NSE equity symbol master not installed")


def test_bad_rows_are_skipped_never_listed(tmp_path):
    p = _master(tmp_path, [("bad sym", "", "BE"), ("OK1", "", "be"), ("OK2", "", "BE"), ("OK2", "", "BE")])
    assert sv.surveillance_series(p, set()) == [{"symbol": "OK2", "series": "BE"}]


def _doc():
    return json.loads((REPO / "website" / "data" / "latest.json").read_text(encoding="utf-8"))


def test_validator_accepts_a_good_list_and_refuses_bad_ones():
    d = _doc()
    d["surveillance_series"] = [{"symbol": "BETA", "series": "BZ"}, {"symbol": "ZETA", "series": "BE"}]
    assert not [e for e in v.validate(d) if "surveillance_series" in e]
    for bad in ([{"symbol": "BETA", "series": "EQ"}],
                [{"symbol": "ZETA", "series": "BE"}, {"symbol": "BETA", "series": "BZ"}],
                [{"symbol": "BETA", "series": "BE"}, {"symbol": "BETA", "series": "BE"}],
                [{"symbol": "beta", "series": "BE"}]):
        d2 = copy.deepcopy(d)
        d2["surveillance_series"] = bad
        assert [e for e in v.validate(d2) if "surveillance_series" in e], bad


def test_validator_refuses_a_listed_symbol_inside_the_store():
    d = _doc()
    inside = next((w.get("symbol") for w in d.get("watchlist") or [] if w.get("symbol")), None)
    if inside is None:
        return
    d["surveillance_series"] = [{"symbol": inside, "series": "BE"}]
    assert [e for e in v.validate(d) if "surveillance_series" in e and "inside" in e]


def test_js_vector_group_present():
    vec = json.loads((REPO / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
    ids = [x["id"] for x in vec["surveillance_position_alerts"]]
    assert "holding_surveillance_series_outside_universe" in ids
    for x in vec["surveillance_position_alerts"]:
        assert all(sev != "SELL" for _code, sev in x["expect"]), x["id"]


def test_pipeline_writes_surveillance_series(tmp_path):
    """NR-3 hookup: the pipeline puts the list on latest.json, leaving out store and watchlist symbols; no master ->
    the list is absent with its reason."""
    from decision import pipeline
    p = tmp_path / "m.csv"
    p.write_text("symbol,name,series\nINSTORE,In,BE\nWATCHED,W,BE\nBETA,B,BE\nGAMMA,G,EQ\n", encoding="utf-8")

    class PS:
        manifest = {"symbols": {"INSTORE": {}}}

    doc = {"watchlist": [{"symbol": "WATCHED"}]}
    pipeline._surveillance_series(doc, PS(), master=p)
    assert doc["surveillance_series"] == [{"symbol": "BETA", "series": "BE"}]
    assert "surveillance_series_reason" not in doc
    doc2 = {"watchlist": []}
    pipeline._surveillance_series(doc2, PS(), master=tmp_path / "absent.csv")
    assert "surveillance_series" not in doc2 and "not installed" in doc2["surveillance_series_reason"]
