"""G267 (G050 rest, D141 (1)): the exit load of each of the 14 index funds of engine/config/mf_watchlist.csv, read
from the scheme's own SID / KIM on 20 and 27 Dec 2026 (URL, document title and date, the exact words of
the clause). A value is filled only from that document; a fund whose clause could not be read stays null with status
MISSING and the reason (missing, never zero and never guessed - CLAUDE.md rule 2). The index-fund tax shadow
(engine/backtest.py index_fund_shadow) computes only when every input of the fund is VERIFIED. SYNTHETIC TRI curves.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
from pathlib import Path

import pytest

import backtest as bt

ENGINE = Path(__file__).resolve().parents[1]
LIVE = json.loads((ENGINE / "config" / "costs_tax.json").read_text(encoding="utf-8"))
SH = LIVE["index_fund_tax_shadow"]
WATCH = [l.split(",")[0] for l in (ENGINE / "config" / "mf_watchlist.csv").read_text(encoding="utf-8").splitlines()[1:]
         if l.strip()]
LOAD_FIELDS = ("exit_load_pct", "exit_load_within_days")
READ_ON = ("2026-12-20", "2026-12-27")                                    # the two reading days (G267, G050)
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PRIMARY_HOSTS = ("https://www.sebi.gov.in/sebi_data/", "https://portal.amfiindia.com/spages/",
                 "https://www.barodabnpparibasmf.in/", "https://www.motilaloswalmf.com/", "https://www.icicipruamc.com/")
AGGREGATORS = ("valueresearch", "moneycontrol", "groww", "etmoney", "personalfn", "advisorkhoj", "angelone",
               "kotakneo", "tickertape", "5paisa", "indmoney", "factsheet")


def _shadow_code(fund_block: dict) -> str:
    return fund_block["expense_ratio_pct"]["shadow_fund"].split("scheme code ")[1].rstrip(")")


SHADOW_CODES = {_shadow_code(f) for f in SH["funds"].values()}


def _tri(start="2023-01-02", end="2025-01-02", v0=100.0, v1=121.0, n=12):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    step = (d1 - d0) / n
    return [[(d0 + step * i).isoformat() if i < n else end, v0 + (v1 - v0) * i / n] for i in range(n + 1)]


def _check_sourced(e: dict, where: str) -> None:
    """A filled exit-load entry: VERIFIED, dated, the document named by URL, read on a reading day, the clause quoted."""
    assert e["status"] == "VERIFIED", where
    assert ISO.match(str(e["effective_from"])) and e["effective_from"] <= e["checked_on"], where
    assert e["checked_on"] in READ_ON, where
    assert ISO.match(str(e["review_by"])) and e["review_by"] > e["checked_on"], where
    src = str(e["source"])
    assert any(h in src for h in PRIMARY_HOSTS), where                      # the scheme's own SID / KIM
    assert not any(a in src.lower() for a in AGGREGATORS), where           # never a factsheet or an aggregator
    assert "Scheme Information Document" in src or "Key Information Memorandum" in src, where
    q = str(e.get("source_text") or "")
    assert 0 < len(q) <= 220, where                                         # the clause only, short


def _check_missing(e: dict, where: str) -> None:
    assert e["status"] == "MISSING", where
    assert len(str(e.get("reason") or "")) > 40, where                     # what was tried
    assert e["checked_on"] in READ_ON, where


def _check_words_match_value(pct, days, quote: str, where: str) -> None:
    """The number in the file is the number in the quoted words: NIL -> 0 % within 0 days; otherwise the percent and
    the day count both appear in the clause."""
    q = quote.lower()
    if not re.search(r"\d\s*%", q):                                         # 'Exit Load (As % of NAV) Nil' is NIL
        assert "nil" in q or "not applicable" in q, where
        assert pct == 0 and days == 0, where
    else:
        assert re.search(rf"(?<![\d.]){re.escape(format(pct, 'g'))}\s*%", q), where
        assert re.search(rf"(?<!\d){days}\s+days", q), where
        assert pct > 0 and days > 0, where


# ------------------------------------------------------------------ the three shadow funds
@pytest.mark.parametrize("index_key", bt.BENCH_KEYS)
def test_shadow_fund_exit_load_entries_are_sourced_or_missing(index_key):
    f = SH["funds"][index_key]
    for field in LOAD_FIELDS:
        e = f[field]
        where = f"{index_key}.{field}"
        if e["value"] is None:
            _check_missing(e, where)
        else:
            assert isinstance(e["value"], (int, float)) and not isinstance(e["value"], bool) and e["value"] >= 0
            _check_sourced(e, where)
            assert e["shadow_fund"] == f["expense_ratio_pct"]["shadow_fund"], where
    pct, days = f["exit_load_pct"], f["exit_load_within_days"]
    assert (pct["value"] is None) == (days["value"] is None)               # filled together or missing together
    if pct["value"] is not None:
        assert pct["source"] == days["source"] and pct["source_text"] == days["source_text"]
        _check_words_match_value(pct["value"], days["value"], pct["source_text"], index_key)


def test_the_three_shadow_funds_have_their_exit_load_read_from_the_sid():
    """20 Dec 2026: the SID of each shadow fund was read (UTI Nifty 50, Kotak Momentum 30, Kotak Quality 30)."""
    for index_key in bt.BENCH_KEYS:
        assert SH["funds"][index_key]["exit_load_pct"]["status"] == "VERIFIED", index_key


# ------------------------------------------------------------------ the other 11 funds
def test_all_funds_block_covers_the_other_eleven_watchlist_funds():
    blk = SH["exit_loads_all_funds"]
    codes = set(blk) - {"_about"}
    assert codes == set(WATCH) - SHADOW_CODES and len(codes) == 11
    for code in codes:
        e = blk[code]
        where = f"exit_loads_all_funds.{code}"
        assert e["scheme"] and e["tracks"] in ("NIFTY 50", "NIFTY200 Momentum 30", "NIFTY200 Quality 30"), where
        assert (e["exit_load_pct"] is None) == (e["exit_load_within_days"] is None), where
        if e["exit_load_pct"] is None:
            _check_missing(e, where)
            assert e["effective_from"] is None and e.get("source_text") in (None, ""), where
        else:
            _check_sourced(e, where)
            _check_words_match_value(e["exit_load_pct"], e["exit_load_within_days"], e["source_text"], where)


def test_status_line_counts_verified_and_missing_honestly():
    blk = SH["exit_loads_all_funds"]
    rows = [blk[c] for c in blk if c != "_about"] + [SH["funds"][k]["exit_load_pct"] for k in bt.BENCH_KEYS]
    n_ok = sum(1 for r in rows if r["status"] == "VERIFIED")
    n_miss = sum(1 for r in rows if r["status"] == "MISSING")
    assert n_ok + n_miss == 14
    assert f"{n_ok} of 14" in SH["_status"] and f"{n_miss} MISSING" in SH["_status"]


# ------------------------------------------------------------------ the shadow computes only on VERIFIED inputs
@pytest.mark.parametrize("index_key", bt.BENCH_KEYS)
def test_shadow_computes_from_the_live_config_when_every_input_is_verified(index_key):
    f = SH["funds"][index_key]
    assert all(f[k]["status"] == "VERIFIED" and f[k]["value"] is not None for k in bt.SHADOW_FIELDS)
    r = bt.index_fund_shadow(_tri(), index_key=index_key, costs=LIVE, start_value=1_000_000.0)
    assert r["status"] == "ok" and r["reason"] is None, r["reason"]
    assert r["exit_load_inr"] == 0.0                                        # NIL per the SID; held 2 years anyway
    assert r["term"] == "LONG_TERM" and r["tax_inr"] > 0                    # gain above the yearly LTCG exemption
    assert r["end_value_after_tax"] < r["end_value_before_tax"]
    assert r["sources"]["exit_load_pct"] == f["exit_load_pct"]["source"]


@pytest.mark.parametrize("field", bt.SHADOW_FIELDS)
def test_a_missing_input_keeps_the_shadow_not_computed(field):
    costs = copy.deepcopy(LIVE)
    e = costs["index_fund_tax_shadow"]["funds"]["NIFTY 50 TRI"][field]
    e.update(value=None, status="MISSING")
    r = bt.index_fund_shadow(_tri(), index_key="NIFTY 50 TRI", costs=costs)
    assert r["status"] == "NOT_COMPUTED" and field in r["reason"] and r["end_value_after_tax"] is None


@pytest.mark.parametrize("status", ["TO_FILL", "MISSING", "SECONDARY", "ASSUMPTION", None])
def test_a_value_that_is_not_verified_keeps_the_shadow_not_computed(status):
    """A number sitting in the file without a VERIFIED status (e.g. typed in but not read from the SID) is not used."""
    costs = copy.deepcopy(LIVE)
    e = costs["index_fund_tax_shadow"]["funds"]["NIFTY200 QUALITY 30 TRI"]["exit_load_pct"]
    e["value"] = 0.0
    e["status"] = status
    r = bt.index_fund_shadow(_tri(), index_key="NIFTY200 QUALITY 30 TRI", costs=costs)
    assert r["status"] == "NOT_COMPUTED" and "exit_load_pct" in r["reason"] and "not VERIFIED" in r["reason"]
    assert r["inputs"]["exit_load_pct"] is None


def test_test_inputs_passed_directly_still_bypass_the_config_status():
    """fund = {field: value} is the test override (SYNTHETIC values); it never reads the config status."""
    costs = copy.deepcopy(LIVE)
    for k in bt.SHADOW_FIELDS:
        costs["index_fund_tax_shadow"]["funds"]["NIFTY 50 TRI"][k].update(value=None, status="TO_FILL")
    r = bt.index_fund_shadow(_tri(), index_key="NIFTY 50 TRI", costs=costs,
                             fund={"expense_ratio_pct": 0.5, "exit_load_pct": 0.0, "exit_load_within_days": 0})
    assert r["status"] == "ok" and set(r["sources"].values()) == {"test input"}


def test_exit_load_applies_on_the_last_day_of_the_load_period():
    """Lead fix: the SIDs say 'on or before N days' - a redemption ON day N still pays the load (held_days <= N);
    day N+1 does not. SYNTHETIC inputs (test override)."""
    for days, held_end, charged in ((15, "2023-01-17", True), (15, "2023-01-18", False)):
        r = bt.index_fund_shadow(_tri(end=held_end, n=1), index_key="NIFTY 50 TRI", costs=LIVE,
                                 fund={"expense_ratio_pct": 0.0, "exit_load_pct": 1.0, "exit_load_within_days": days})
        assert r["status"] == "ok"
        assert (r["exit_load_inr"] > 0) is charged, (held_end, r["exit_load_inr"])
