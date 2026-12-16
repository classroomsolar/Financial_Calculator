"""Validator checks of optional latest.json 2.1 fields (engine/validate_latest_json.py). SYNTHETIC data only.

DH-1 (G145): todays_list.buy[].case_against is optional (a file written before DH-1 still validates); when present it
is checked: 1 or 2 lines, known codes in the fixed order, number and source on every line, the MARKET_FALL line only
alone and equal to the row's stop reference, the re-derivable numbers (NIFTY 50 distance to its 200-day EMA, quality
score 0, BUY rows per sector) match the raw sections, and only BUY candidates carry it.
"""
from __future__ import annotations

import copy
import datetime as dt

import pytest

import decision_helpers as H
import validate_latest_json as V
from decision import todays_list as tl

NOW = dt.datetime(2026, 12, 7, 10, 35, tzinfo=H.IST)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    e = H.env(tmp_path_factory.mktemp("val_env"), now=NOW)
    doc = H.run(e, now=NOW, mode="morning", clock=lambda: NOW)["doc"]
    assert doc["todays_list"]["buy"] and V.validate(doc, "2.1") == []
    return doc


def _tamper(doc, fn):
    d = copy.deepcopy(doc)
    fn(d["todays_list"])
    d["todays_list"]["list_hash"] = tl.recompute_hash(d["todays_list"])
    return V.validate(d, "2.1")


def _line(code, number, text="x", source="s"):
    return {"code": code, "check": tl.case_against.CHECK_OF.get(code, 9), "text": text, "number": number, "source": source,
            "asof": "2026-12-04"}


def test_case_against_optional_field(base):
    # 1. optional: a list written before DH-1 (no case_against anywhere, no rule text) is valid
    def strip(t):
        t["rules"].pop("case_against", None)
        for r in t["buy"]:
            r.pop("case_against", None)
            r.pop("case_against_skipped", None)
    assert _tamper(base, strip) == []

    # 2. checked when present
    def errs(fn):
        e = _tamper(base, fn)
        assert e, "the validator let a bad case_against through"
        return " ".join(e)

    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__("case_against", []))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("STRETCHED", 1.0), _line("HIGH_VOLATILITY", 2.0), _line("NEGATIVE_NEWS", 1)]))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__("case_against", [_line("NOT_A_CODE", 1.0)]))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("NEGATIVE_NEWS", 1), _line("STRETCHED", 1.0)]))            # order broken
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__("case_against", [_line("STRETCHED", 1.0, source="")]))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__("case_against", [_line("STRETCHED", None)]))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("STRETCHED", 1.0), _line("MARKET_FALL", t["buy"][0]["stop_reference"])]))
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("MARKET_FALL", 1.0)]))                                       # != stop_reference
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("REGIME_NEAR", 0.5)]))                                       # not the regime's distance
    assert "case_against" in errs(lambda t: t["buy"][0].__setitem__(
        "case_against", [_line("SECTOR_CROWDED", 9)]))                                      # not the day's count
    # 3. every BUY row carries it once the list says so (rules.case_against)
    assert "case_against" in errs(lambda t: t["buy"][0].pop("case_against"))
    # 4. only BUY candidates carry it (a WATCH row moved by the live-price guard keeps its lines)
    if base["todays_list"]["watch"]:
        assert "case_against" in errs(lambda t: t["watch"][0].__setitem__("case_against", [_line("MARKET_FALL", 1.0)]))
    # 5. a skipped check is never also a line
    assert "case_against" in errs(lambda t: (
        t["buy"][0].__setitem__("case_against", [_line("STRETCHED", 1.0)]),
        t["buy"][0].__setitem__("case_against_skipped", [{"code": "STRETCHED", "check": 3, "reason": "r"}])))


# ---------------------------------------------------------------- DH-3 (G166): the optional sector_trend field
def _trend(state="FALLING", close=90.0, average=99.8, average_prev=108.0, date="2026-12-04", **kw):
    v = {"state": state, "tag": "against" if state == "FALLING" else None, "kind": "INDEX",
         "index": "Nifty Auto", "close": close, "average": average, "average_prev": average_prev,
         "sessions": 70, "date": date, "source": "market-data store index/ (NSE MCP get_index_history)",
         "basis": "b", "reason": None}
    v.update(kw)
    return v


def test_sector_trend_optional_field(base):
    asof = base["data_asof"]

    # 1. optional: a list written before DH-3 (no sector_trend anywhere) is valid
    def strip(t):
        for r in t["buy"]:
            r.pop("sector_trend", None)
    assert _tamper(base, strip) == []
    # a good FALLING row with its line passes
    sa = {"code": "SECTOR_AGAINST", "check": tl.case_against.CHECK_OF["SECTOR_AGAINST"], "number": -9.82,
          "text": "Sector against: Nifty Auto below a falling 50-day average.", "source": "s", "asof": asof}

    def good(t):
        r = t["buy"][0]
        r["sector_trend"] = _trend(date=asof)
        r["case_against"] = [sa]
        r["case_against_skipped"] = [k for k in r.get("case_against_skipped") or [] if k["code"] != "SECTOR_AGAINST"]
    assert _tamper(base, good) == []

    def errs(fn):
        e = _tamper(base, fn)
        assert e, "the validator let a bad sector_trend through"
        return " ".join(e)

    def put(**kw):
        kw.setdefault("date", asof)
        return lambda t: t["buy"][0].__setitem__("sector_trend", _trend(**kw))
    # 2. checked when present
    assert "sector_trend" in errs(put(state="DOWN"))                                   # unknown state
    assert "sector_trend" in errs(put(tag=None))                                       # FALLING without its tag
    assert "sector_trend" in errs(put(state="UP"))                                     # UP numbers that fall
    assert "sector_trend" in errs(put(close=100.0))                                    # FALLING but close above average
    assert "sector_trend" in errs(put(date="2026-12-01"))                              # not the signal close
    assert "sector_trend" in errs(put(source=""))                                      # no source
    assert "sector_trend" in errs(put(state="SHORT_HISTORY", tag=None, reason=None))   # no reason given
    assert "sector_trend" in errs(put(state="NO_DATA", tag=None, reason="r"))          # numbers on a no-data row
    assert "sector_trend" in errs(put(kind="PROXY"))                                   # a PROXY names no index
    # 3. only BUY candidates carry it
    if base["todays_list"]["watch"]:
        assert "sector_trend" in errs(lambda t: t["watch"][0].__setitem__("sector_trend", _trend(date=asof)))
    # 4. the SECTOR_AGAINST line: only with the tag, number = % of the close below its average (re-derived)
    assert "SECTOR_AGAINST" in errs(lambda t: (t["buy"][0].__setitem__("case_against", [sa]),
                                               t["buy"][0].pop("sector_trend", None)))
    assert "SECTOR_AGAINST" in errs(lambda t: (t["buy"][0].__setitem__("sector_trend", _trend(date=asof)),
                                               t["buy"][0].__setitem__("case_against", [dict(sa, number=-5.0)])))


# ---------------------------------------------------------------- DH-3b: the validator follows the new fixed order
def test_case_against_new_fixed_order_6_to_9(base):
    """DH-3b (16 Dec 2026): 6 NEGATIVE_NEWS, 7 SECTOR_AGAINST, 8 SECTOR_CROWDED, 9 MOMENTUM_ONLY. A row in the new order
    passes; the order of main before DH-3b (SECTOR_CROWDED before NEGATIVE_NEWS) and the old check numbers fail."""
    asof = base["data_asof"]
    sa = dict(_line("SECTOR_AGAINST", -9.82), asof=asof)

    def new_order(t):
        r = t["buy"][0]
        r["sector_trend"] = _trend(date=asof)
        r["case_against"] = [_line("NEGATIVE_NEWS", 1), sa]
        r["case_against_skipped"] = [k for k in r.get("case_against_skipped") or []
                                     if k["code"] not in ("SECTOR_AGAINST", "NEGATIVE_NEWS")]
    assert [x["check"] for x in [_line("NEGATIVE_NEWS", 1), sa]] == [6, 7]
    assert _tamper(base, new_order) == []

    def errs(fn):
        e = _tamper(base, fn)
        assert e, "the validator let an out-of-order case_against through"
        return " ".join(e)

    def crowded_first(t):
        r = t["buy"][0]
        n = sum(1 for x in t["buy"] if x.get("sector") == r.get("sector"))
        r["case_against"] = [_line("SECTOR_CROWDED", n), _line("NEGATIVE_NEWS", 1)]
        r["case_against_skipped"] = [k for k in r.get("case_against_skipped") or []
                                     if k["code"] not in ("SECTOR_CROWDED", "NEGATIVE_NEWS")]
    assert "fixed check order" in errs(crowded_first)

    def old_numbers(t):
        r = t["buy"][0]
        r["case_against"] = [dict(_line("NEGATIVE_NEWS", 1), check=8)]
        r["case_against_skipped"] = [k for k in r.get("case_against_skipped") or [] if k["code"] != "NEGATIVE_NEWS"]
    assert "check number" in errs(old_numbers)
