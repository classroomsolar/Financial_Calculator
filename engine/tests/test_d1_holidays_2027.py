"""D-1 (G052 holidays, G218): the 2027 NSE holiday list in the LIVE engine/config/nse_holidays.json.

Every date below is copied from NSE circular 173/2026 (NSE/CMTR/78111, 22 Dec 2026, read 26 Dec 2026).
Behaviour tests run on the frozen config with the holiday file (and, for the tick, costs_tax.json) from the live config, so a later routine
renewal of another constant cannot turn them red; a later year appended to the list leaves them true."""
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ENGINE = TESTS.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(TESTS))
import frozen_config as frozen  # noqa: E402
import run_daily  # noqa: E402
from decision import calendar as cal  # noqa: E402
from decision import pipeline  # noqa: E402
from ops import benchmarks_refresh as br  # noqa: E402
from sources.nse_mcp import IST  # noqa: E402

LIVE = ENGINE / "config" / "nse_holidays.json"
HOLIDAYS = cal.load_holidays(LIVE)
CIRCULAR = "https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf"
WEEKDAY_2027 = ["2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14", "2027-04-15",
                "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29"]
WEEKEND_2027 = ["6 Mar", "1 May", "15 Aug", "4 Sep", "2 Oct", "9 Oct", "30 Oct", "14 Nov", "25 Dec"]
MUHURAT = dt.date(2027, 10, 29)


def d(x: str) -> dt.date:
    return dt.date.fromisoformat(x)


def test_2027_weekday_holidays_are_exactly_the_circulars():
    doc = json.loads(LIVE.read_text(encoding="utf-8"))
    assert [r["date"] for r in doc["years"]["2027"]] == WEEKDAY_2027
    assert doc["valid_until"]["2027"] == "2027-12-31" and doc["status"] == "VERIFIED"
    cited = [a for a in doc["amendments"] if a["source_url"] == CIRCULAR]
    assert len(cited) == 1 and "2027" in cited[0]["source_title"] and "NSE/CMTR/78111" in cited[0]["source_title"]
    assert "read 26 Dec 2026" in doc["notes"]
    assert all(day in doc["notes"] for day in WEEKEND_2027)      # weekend holidays: notes only, never in the list


def test_2026_and_its_source_are_unchanged():
    doc, old = json.loads(LIVE.read_text(encoding="utf-8")), frozen.doc("nse_holidays.json")
    for key in ("source_url", "source_title"):
        assert doc[key] == old[key]
    assert doc["years"]["2026"] == old["years"]["2026"]
    assert doc["special_sessions"]["2026"] == old["special_sessions"]["2026"]
    assert doc["amendments"][:len(old["amendments"])] == old["amendments"]


def test_the_missing_list_note_is_gone_for_2027():
    for day in ("2026-11-16", "2026-12-31", "2027-01-01", "2027-10-29"):
        assert cal.holiday_list_note(day, HOLIDAYS) is None, day


def test_next_session_after_31_dec_2026_is_1_jan_2027():
    assert cal.next_session("2026-12-31", HOLIDAYS) == d("2027-01-01")


def test_muhurat_friday_is_a_holiday_and_a_listed_special_session():
    assert MUHURAT.weekday() == 4 and MUHURAT in HOLIDAYS["dates"] and MUHURAT in HOLIDAYS["special"]
    assert "2027-10-29" in br.special_sessions(json.loads(LIVE.read_text(encoding="utf-8")))


def test_muhurat_day_is_never_a_session_for_signals_or_orders():
    assert cal.is_session(MUHURAT, HOLIDAYS) is False
    assert cal.next_session("2027-10-28", HOLIDAYS) == d("2027-11-01")            # no order on the 29th
    assert cal.is_week_end_session("2027-10-28", HOLIDAYS) is True                 # Thursday takes the weekly check
    assert cal.week_end_on_or_before("2027-10-30", HOLIDAYS) == d("2027-10-28")
    for t in (dt.datetime(2027, 10, 29, 8, 0), dt.datetime(2027, 10, 29, 19, 30), dt.datetime(2027, 11, 1, 7, 30)):
        assert cal.session_dates(t.replace(tzinfo=IST), {}, HOLIDAYS)[0] == d("2027-10-28"), t
    assert pipeline.next_open_after(dt.datetime(2027, 10, 29, 8, 0, tzinfo=IST), HOLIDAYS) == d("2027-11-01")


@pytest.mark.parametrize("has_bars", [True, False])
def test_muhurat_day_passes_the_session_check_with_or_without_bars(has_bars):
    store = [f"2027-10-{n}" for n in (20, 21, 22, 25, 26, 27, 28)] + (["2027-10-29"] if has_bars else []) \
        + ["2027-11-01"]
    r = cal.session_check("2027-11-01", store, "2027-11-01", HOLIDAYS)
    assert r["status"] == "ok" and r["mismatches"] == [] and r["blocking"] is False


def _dry_run(tmp_path, monkeypatch, now: str, live=()) -> dict:
    cfg = tmp_path / "cfg"
    shutil.copytree(frozen.FROZEN, cfg)
    for name in ("nse_holidays.json", *live):
        shutil.copy(LIVE.parent / name, cfg / name)
    frozen.use(monkeypatch, cfg)
    out = tmp_path / "latest.json"
    assert run_daily.main(["--dry-run", "--now", now, "--out", str(out)]) == 0
    return json.loads(out.read_text(encoding="utf-8"))


def test_evening_run_for_31_dec_has_an_order_day_and_a_tick(tmp_path, monkeypatch):
    # the tick table (DH-2b, 17 Dec 2026) is newer than the frozen config; costs_tax entries are dated and append-only,
    # so a later renewal does not change what applies on 31 Dec 2026
    doc = _dry_run(tmp_path, monkeypatch, "2026-12-31T19:30:00+05:30", live=("costs_tax.json",))
    sources = doc["pipeline_status"]["sources"]
    # the SYNTHETIC paper book holds no ranks of a weekly check, and a list without them says so (LA12-8); no other note
    assert doc["data_asof"] == "2026-12-31" and [n["code"] for n in doc["freshness"]["notes"]] == ["WEEKLY_RANKS_MISSING"]
    assert sources["nse_holiday_calendar"] == {"status": "ok", "error": None}
    assert sources["order_helpers"]["order_day"] == "2027-01-01"
    # every BUY candidate has its tick, for the month of the order day. Today's-list BUY rows copy it; 31 Dec is a
    # Thursday, so without the daily Buy list (BL-2) that list is empty and with it every row must carry the tick
    helpers = sources["order_helpers"]
    assert helpers["symbols"] > 0 and helpers["with_tick"] == helpers["symbols"]
    for row in doc["todays_list"]["buy"]:
        assert row["nse_tick"]["tick"] > 0 and row["nse_tick"]["for_month"] == "2027-01", row["symbol"]


@pytest.mark.parametrize("now,asof", [("2027-10-28T19:30:00+05:30", "2027-10-28"),     # evening before Muhurat
                                      ("2027-10-29T19:30:00+05:30", "2027-10-28")])    # Muhurat evening itself
def test_no_run_around_muhurat_takes_29_oct_as_signal_or_order_day(tmp_path, monkeypatch, now, asof):
    doc = _dry_run(tmp_path, monkeypatch, now)
    assert doc["data_asof"] == asof
    assert doc["pipeline_status"]["sources"]["order_helpers"]["order_day"] == "2027-11-01"
    assert doc["actions_valid_from"]["session_date"] == "2027-11-01"
