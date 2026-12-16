"""B4-7 (PROJECT_MASTER 10.18): the NSE holiday list of a year that is over is history, never "out of date".

Only the CURRENT calendar year matters: its list present -> OK; missing -> the amber HOLIDAY_LIST_MISSING_<year>
note (sessions are then confirmed from the NSE MCP data alone, O.3), never CONSTANT_OUT_OF_DATE and never a red
health line. No 2027 dates are added anywhere: the 2027 list below is a SYNTHETIC fixture in a temp config."""
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from ops import expiry  # noqa: E402
from ops import health_report as H  # noqa: E402
import frozen_config as frozen  # noqa: E402  (AUD-B-01: the config as on 11 Dec 2026, never the live files)

IST = H.IST
S = dt.date(2027, 1, 4)
MAN = {"target_session": "2027-01-04", "pending": []}
SUBJ = "market data run 7 2027-01-04 VERIFIED-OK"
HOLIDAY_FAMILY = "holiday_list"


def keyed(day, config=frozen.FROZEN):
    return {r["key"]: r for r in expiry.report(day, config=config)}


def temp_config(tmp_path, mutate):
    cfg = tmp_path / "config"
    shutil.copytree(frozen.FROZEN, cfg)
    doc = json.loads((cfg / "nse_holidays.json").read_text(encoding="utf-8"))
    mutate(doc)
    (cfg / "nse_holidays.json").write_text(json.dumps(doc), encoding="utf-8")
    return cfg


def add_synthetic_2027(doc):
    doc["years"]["2027"] = [{"date": "2027-12-31", "description": "SYNTHETIC_TEST_ONLY placeholder, not an NSE date"}]
    doc["valid_until"]["2027"] = "2027-12-31"


def health(now, ce):
    latest = {"generated_at_ist": now.isoformat(), "data_asof": S.isoformat(), "red_flags": [],
              "todays_list": {"built_by_mode": "morning", "published_ist": now.isoformat(), "status": "FINAL",
                              "counts": {}, "news_status": {"filings_state": "MISSING"}},
              "pipeline_status": {"sources": {"constants_expiry": ce}}}
    logs = [{"date": now.date().isoformat(), "run_id": "1", "file": "x", "status": "success", "mode": m,
             "data_asof": S.isoformat()} for m in ("evening", "morning")]
    runs = [{"date": now.date().isoformat(), "status": "READ", "kind": "claude_session", "at": "x"}]
    return H.build(now, expected=S, holidays=set(), logs=logs, runs=runs, manifest=MAN, md_subject=SUBJ,
                   latest=latest, run_status={"status": "NONE"}, tags={f"ledger-{S}"}, trigger="test",
                   filings=[{"date": now.date().isoformat(), "status": "OK", "failed": []}])   # filed (NF-1 G012)


def test_2026_12_11_with_the_2026_list_is_ok():
    rs = keyed(dt.date(2026, 12, 11))
    r = rs["nse_holidays_2026"]
    assert r["expired"] is False and r["end"] == "2026-12-31" and not r.get("history") and not r.get("missing")
    assert "nse_holidays_2027" not in rs
    ce = expiry.summary(list(rs.values()), dt.date(2026, 12, 11))
    assert ce["holiday_list_missing"] is None and not [x for x in ce["expired"] if x["family"] == HOLIDAY_FAMILY]


def test_2027_01_05_with_only_the_2026_list(tmp_path):
    day = dt.date(2027, 1, 5)
    rows = expiry.report(day, config=frozen.FROZEN)
    rs = {r["key"]: r for r in rows}
    old, new = rs["nse_holidays_2026"], rs["nse_holidays_2027"]
    assert old["expired"] is False and old["out_of_date_since"] is None and old["history"] is True
    assert new["missing"] is True and new["expired"] is False and new["note_code"] == "HOLIDAY_LIST_MISSING_2027"
    ce = expiry.summary(rows, day)
    assert ce["holiday_list_missing"] == "HOLIDAY_LIST_MISSING_2027"
    assert not [x for x in ce["expired"] if x["family"] == HOLIDAY_FAMILY]
    assert "nse_holidays_2026" not in ce["without_end_date"] and "nse_holidays_2027" not in ce["without_end_date"]
    assert "nse_holidays_2026" not in (ce["error"] or "")
    # the health check: a note, not a red line, for the holiday list
    rec = health(dt.datetime(2027, 1, 5, 11, 30, tzinfo=IST), ce)
    assert not [p for p in rec["problems"] if "HOLIDAY" in p["text"] or "NSE_HOLIDAYS" in p["text"]]
    assert any(n.startswith("HOLIDAY_LIST_MISSING_2027") for n in rec["notes"])
    assert rec["checks"]["constants"]["holiday_list"] == "HOLIDAY_LIST_MISSING_2027"
    const = [p["text"] for p in rec["problems"] if p["check"] == "constants"]
    assert const == ["CONSTANT_OUT_OF_DATE_PPF_RATE: a hand-kept constant is past its date and blocks the numbers "
                     "it feeds"]                      # the other families stay as they are (ppf_rate ends 31 Dec 2026)


def test_dry_run_on_2027_01_05_has_no_out_of_date_2026_holiday_note(tmp_path, monkeypatch):
    import run_daily
    frozen.use(monkeypatch)
    out = tmp_path / "d.json"
    assert run_daily.main(["--dry-run", "--now", "2027-01-05T19:30:00+05:30", "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    codes = [n["code"] for n in doc["freshness"]["notes"]]
    assert "CONSTANT_OUT_OF_DATE_NSE_HOLIDAYS_2026" not in codes and "HOLIDAY_LIST_MISSING_2027" in codes
    ce = doc["pipeline_status"]["sources"]["constants_expiry"]
    assert not [x for x in ce["expired"] if x["family"] == HOLIDAY_FAMILY]
    assert ce["holiday_list_missing"] == "HOLIDAY_LIST_MISSING_2027"


def test_2027_01_05_with_a_synthetic_2027_list_flags_nothing(tmp_path):
    day = dt.date(2027, 1, 5)
    cfg = temp_config(tmp_path, add_synthetic_2027)
    rows = expiry.report(day, config=cfg)
    hol = {r["key"]: r for r in rows if r["family"] == HOLIDAY_FAMILY}
    assert set(hol) == {"nse_holidays_2026", "nse_holidays_2027"}
    assert hol["nse_holidays_2026"]["history"] is True and hol["nse_holidays_2026"]["expired"] is False
    assert hol["nse_holidays_2027"]["expired"] is False and not hol["nse_holidays_2027"].get("missing")
    assert hol["nse_holidays_2027"]["end"] == "2027-12-31"
    ce = expiry.summary(rows, day)
    assert ce["holiday_list_missing"] is None and not [x for x in ce["expired"] if x["family"] == HOLIDAY_FAMILY]
    rec = health(dt.datetime(2027, 1, 5, 11, 30, tzinfo=IST), ce)
    assert rec["checks"]["constants"]["holiday_list"] == "ok"
    assert not [n for n in rec["notes"] if "holiday" in n.lower()]


def test_a_past_year_list_with_a_later_valid_until_is_still_history(tmp_path):
    """Edge case: a past year whose valid_until runs into the next year (e.g. an erratum). It is history either way:
    never expired, never an upcoming end, never 'without end date'."""
    def later(doc):
        doc["valid_until"]["2026"] = "2027-03-31"
    cfg = temp_config(tmp_path, later)
    for day in (dt.date(2027, 2, 1), dt.date(2027, 5, 1)):
        rows = expiry.report(day, config=cfg)
        r = {x["key"]: x for x in rows}["nse_holidays_2026"]
        assert r["history"] is True and r["expired"] is False and r["end"] == "2027-03-31"
        ce = expiry.summary(rows, day)
        assert not [x for x in ce["expired"] if x["family"] == HOLIDAY_FAMILY]
        assert (ce["next_end"] or {}).get("key") != "nse_holidays_2026"
    # and a past year with no valid_until at all is not a "constant without end date" (the CLI stays exit 0)
    def none(doc):
        doc["valid_until"].pop("2026")
    cfg2 = temp_config(tmp_path / "b", none)
    ce = expiry.summary(expiry.report(dt.date(2027, 1, 5), config=cfg2), dt.date(2027, 1, 5))
    assert "nse_holidays_2026" not in ce["without_end_date"]


def test_health_ignores_a_past_year_holiday_key_from_an_older_latest_json():
    """A latest.json written before B4-7 lists nse_holidays_2026 as expired: the health check treats it as history
    (no problem, no note); every other constant family stays OPERATIONAL exactly as before."""
    now = dt.datetime(2027, 1, 5, 11, 30, tzinfo=IST)
    rec = health(now, {"expired": [{"family": "holiday_list", "key": "nse_holidays_2026"}]})
    assert not [p for p in rec["problems"] if p["check"] == "constants"] and rec["ok"]
    rec = health(now, {"expired": [{"family": "holiday_list", "key": "nse_holidays_2027"}]})
    assert not [p for p in rec["problems"] if p["check"] == "constants"]
    assert any("nse_holidays_2027" in n for n in rec["notes"])
    rec = health(now, {"expired": [{"family": "other_rates", "key": "ppf_rate"}]})
    assert ("OPERATIONAL", "constants") in [(p["class"], p["check"]) for p in rec["problems"]] and not rec["ok"]


def test_other_families_unchanged_on_2027_01_05():
    rs = keyed(dt.date(2027, 1, 5))
    assert rs["ppf_rate"]["expired"] is True and rs["ppf_rate"]["out_of_date_since"] == "2026-12-31"
    assert {r["family"] for r in rs.values()} == {"trading_fees", "tax_rates", "other_rates", "cash_yield",
                                                  "holiday_list", "benchmarks", "quality_lists"}
    assert all(not r.get("history") and not r.get("missing") for r in rs.values() if r["family"] != HOLIDAY_FAMILY)
