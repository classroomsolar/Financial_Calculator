"""Job 5 of plan/Plan.md 3x (register D183-D187): the small items G138, G142, G144, G223, G296. SYNTHETIC feeds and prices
only; the T-bill entry planted here is a TEST PLACEHOLDER, never a real yield."""
import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))

import costs_tax  # noqa: E402
import test_filings_build as T  # noqa: E402
import validate_latest_json as V  # noqa: E402
from decision import redfeed, todays_list as tl  # noqa: E402
from news.resolver import SectorMap  # noqa: E402
from ops import expiry, health_report as H  # noqa: E402
from redflags import filings as rf_filings  # noqa: E402
from test_filings_build import remote  # noqa: E402,F401  (fixture)

DAY = "2026-12-17"
SECTION = "trading_costs_equity_delivery_nse"


# ============================================================================ G138: a cut feed is a WARN on the page
def _many(n, day="16-Dec-2026"):
    return tuple((f"Syn{i} Limited", "Newspaper publication", f"{day} {9 + i // 60:02d}:{i % 60:02d}:00", None) for i in range(n))


def _cap(n):
    return {**T._source(), "max_items_per_feed": n}


def _day_file(rem, dest, now=T.MORNING):
    T.subprocess.run(["git", "clone", "-q", "--branch", "filings-facts", str(rem), str(dest)], check=True, capture_output=True)
    return json.loads(T.show(rem, f"{DAY}/filings_{DAY}.json")), rf_filings.load_window(dest, now, 30)[1]


def test_g138_a_cut_late_fetch_is_not_hidden_by_the_small_morning_feed(remote, tmp_path, capsys):  # noqa: F811
    """NSE's feed starts again at midnight, so the morning's own note says nothing about the evening that was cut."""
    rem, clone = remote
    T.run_slot(clone, "evening", T.EVENING, T.bodies(()), cfg=_cap(5))
    T.run_slot(clone, "late", T.LATE, T.bodies(_many(8)), cfg=_cap(5))
    assert "::warning::NSE filings feed Announcements cut: truncated 8>5" in capsys.readouterr().out
    T.run_slot(clone, "morning", T.MORNING, T.bodies(()), cfg=_cap(5))
    doc, st = _day_file(rem, tmp_path / "co")
    assert "truncated" not in json.dumps(doc["feed_notes"])              # the last fetch's notes, as before
    assert doc["truncated_feeds"] == ["Announcements"] and rf_filings.check_doc(doc) == []
    assert (st["state"], st["failed_feeds"], st["truncated_feeds"]) == ("OK", [], ["Announcements"])      # no fault: never red
    assert H.filings_runs(T.show(rem, "runs.log"))[-1]["status"] == "OK"


def test_g138_a_later_full_read_of_the_same_day_clears_it_and_a_failed_one_does_not(remote, tmp_path):  # noqa: F811
    rem, clone = remote
    T.run_slot(clone, "evening", T.EVENING, T.bodies(_many(8)), cfg=_cap(5))
    T.run_slot(clone, "late", T.LATE, T.bodies(_many(8)), cfg=_cap(50))
    T.run_slot(clone, "morning", T.FIRST, T.bodies(_many(8, "17-Dec-2026")), cfg=_cap(5))
    T.run_slot(clone, "morning", T.AGAIN, T.FORBIDDEN, cfg=_cap(5))
    doc, _ = _day_file(rem, tmp_path / "co")
    assert doc["truncated_feeds"] == ["Announcements"]                    # the morning's cut read is the last good one
    late = T.fb.coverage(dt.date(2026, 12, 17), [r for r in T.fb.proof_records(T.show(rem, T.fb.PROOF_LOG))
                                                 if r["slot"] != "morning"])
    assert late is not None and T.fb.cut_feeds(dt.date(2026, 12, 17), [
        r for r in T.fb.proof_records(T.show(rem, T.fb.PROOF_LOG)) if r["slot"] != "morning"]) == []


def test_g138_a_normal_day_has_no_new_field(remote, tmp_path):  # noqa: F811
    rem, clone = remote
    for slot, now in (("evening", T.EVENING), ("late", T.LATE), ("morning", T.MORNING)):
        T.run_slot(clone, slot, now, T.bodies((T.AUD,)), cfg=T._source())
    doc, st = _day_file(rem, tmp_path / "co")
    assert "truncated_feeds" not in doc and st["truncated_feeds"] == []
    assert not any("truncated" in f for r in T.fb.proof_records(T.show(rem, T.fb.PROOF_LOG)) for f in r["feeds"].values())
    # an earlier day's file never warns today
    late = rf_filings.load_window(tmp_path / "co", T.MORNING + dt.timedelta(days=1), 30)[1]
    assert late["state"] == "STALE" and late["truncated_feeds"] == []


@pytest.mark.parametrize("bad", ["Announcements", [""], [5]])
def test_g138_check_doc_refuses_a_bad_list(bad):
    doc = rf_filings.build_doc(DAY, [], {"Announcements": "ok"}, T.MORNING, truncated=["Announcements"])
    assert rf_filings.check_doc(doc) == []
    assert any("truncated_feeds" in e for e in rf_filings.check_doc({**doc, "truncated_feeds": bad}))


def _status(state="OK", failed=(), cut=("Announcements",)):
    return redfeed.filings_status({"filings": {"state": state, "latest": DAY, "files": 1, "items": 0, "bad": [], "error": None,
                                               "failed_feeds": list(failed), "truncated_feeds": list(cut)}})


def test_g138_the_page_status_and_the_note_name_the_cut_feed():
    entry = _status()
    assert entry["status"] == "ok" and entry["truncated_feeds"] == ["Announcements"]
    assert "cut" in entry["note"] and "Announcements" in entry["note"]
    ns = tl.news_status({"date": DAY, "papers": [{"paper": "FE", "status": "READ"}]}, {"extra_sources": []}, entry, {"status": "ok"})
    assert ns["filings_state"] == "OK" and ns["filings_failed_feeds"] == [] and ns["filings_truncated_feeds"] == ["Announcements"]
    assert next(r for r in ns["sources"] if r["source"] == "NSE_FILINGS")["status"] == "PARTIAL"
    assert "Announcements" in ns["note"] and "cut" in ns["note"]
    clean = tl.news_status({"date": DAY, "papers": []}, None, _status(cut=()), {"status": "ok"})
    assert clean["filings_truncated_feeds"] == [] and "cut" not in clean["note"]


def _base():
    return next(v for v in json.loads((REPO / "website/data/test_vectors.json").read_text(encoding="utf-8"))["checks_passed"]
                if v["id"] == "CP1")["inputs"]


def test_g138_the_pill_is_a_warn_and_red_flags_never_say_clear():
    ok = tl.checks_passed(_base())
    cut = tl.checks_passed({**_base(), "filings_truncated": ["Announcements"]})
    p = {x["id"]: x for x in cut["pills"]}
    assert p["NSE_FILINGS"] == {"id": "NSE_FILINGS", "state": "WARN",
                                "text": "NSE filings partly checked: Announcements cut (more items than the tool reads)"}
    assert p["RED_FLAGS"]["text"] == "Red flags: none found (NSE filings partly checked)" and cut["passed"] == ok["passed"] - 1
    both = {x["id"]: x for x in tl.checks_passed({**_base(), "filings": "PARTIAL", "filings_failed": ["Insider Trading"],
                                                  "filings_truncated": ["Announcements"]})["pills"]}["NSE_FILINGS"]
    assert both["text"] == "NSE filings partly checked: Insider Trading failed; Announcements cut (more items than the tool reads)"
    # a day that was not checked at all stays NOT_CHECKED, whatever else is given
    gone = {x["id"]: x for x in tl.checks_passed({**_base(), "filings": "STALE", "filings_truncated": ["Announcements"]})["pills"]}
    assert gone["NSE_FILINGS"]["state"] == "NOT_CHECKED"


def _published(ns_cut, src_cut, state="OK"):
    d = json.loads((REPO / "website/data/sample_latest_2_1.json").read_text(encoding="utf-8"))
    d["pipeline_status"]["sources"]["red_flags_nse_filings_facts"] = {
        "status": "ok" if state == "OK" else "stale", "state": state, "failed_feeds": [], "truncated_feeds": src_cut, "error": None,
        "asof": d["generated_at_ist"][:10]}
    t = d["todays_list"]
    t["news_status"].update(filings_state=state, filings_failed_feeds=[], filings_truncated_feeds=ns_cut)
    for r in t["buy"] + t["watch"]:
        r["checks"] = tl.checks_passed(tl.check_inputs(d, r["symbol"], t["news_status"]))
    t["counts"] = tl.list_counts(t["buy"], t["watch"])
    t["list_hash"] = tl.recompute_hash(t)
    return d


def test_g138_validator_and_contract():
    good = _published(["Announcements"], ["Announcements"])
    assert V.validate(good, "2.1") == []
    row = (good["todays_list"]["buy"] + good["todays_list"]["watch"])[0]
    assert {x["id"]: x["state"] for x in row["checks"]["pills"]}["NSE_FILINGS"] == "WARN"
    assert any("filings_truncated_feeds" in e and "!= pipeline_status" in e for e in V.validate(_published([], ["Announcements"]), "2.1"))
    assert any("filings_truncated_feeds given but" in e for e in V.validate(_published(["Announcements"], ["Announcements"], "STALE"), "2.1"))
    # a row whose pill hides the cut is refused: the pills are worked out again from the public sections
    hidden = copy.deepcopy(good)
    row = (hidden["todays_list"]["buy"] + hidden["todays_list"]["watch"])[0]
    row["checks"] = tl.checks_passed({**tl.check_inputs(hidden, row["symbol"], hidden["todays_list"]["news_status"]),
                                      "filings_truncated": None})
    hidden["todays_list"]["list_hash"] = tl.recompute_hash(hidden["todays_list"])
    assert any("checks" in e for e in V.validate(hidden, "2.1"))
    c = json.loads((REPO / "website/data/contract_latest_2_1.json").read_text(encoding="utf-8"))
    assert c["properties"]["todays_list"]["properties"]["news_status"]["properties"]["filings_truncated_feeds"]["type"] == "array"


def test_g138_facts_of_an_earlier_day_drop_the_cut():
    d = _published(["Announcements"], ["Announcements"])
    tl.filings_not_today(d, "the newest file is of an earlier day")
    assert d["todays_list"]["news_status"]["filings_truncated_feeds"] == []
    assert d["pipeline_status"]["sources"]["red_flags_nse_filings_facts"]["truncated_feeds"] == []


def test_g138_the_vectors_cover_it_for_the_browser_too():
    vec = json.loads((REPO / "website/data/test_vectors.json").read_text(encoding="utf-8"))
    cp = {v["id"]: v for v in vec["checks_passed"]}
    ci = {v["id"]: v for v in vec["check_inputs"]}
    assert cp["CP30"]["inputs"]["filings_truncated"] == ["Announcements"] and ci["CI16"]["expect"]["filings_truncated"] == ["Announcements"]
    assert {"CP30", "CP31"} <= set(cp)


# ============================================================================ G142: GST on the SEBI fee only from 18 Jul 2022
@pytest.mark.parametrize("day,inside", [("2021-06-01", False), ("2022-07-17", False), ("2022-07-18", True), ("2026-12-24", True)])
def test_sebi_fee_gst_only_from_2022_07_18(day, inside):
    for side in ("buy", "sell"):
        p = costs_tax.trade_cost(side, 1e7, day, include_slippage=False)["parts_inr"]
        base = p["brokerage"] + p["exchange_txn"] + p["ipft"] + (p["sebi_fee"] if inside else 0.0)
        assert p["gst"] == pytest.approx(0.18 * base, abs=1e-4)
        assert p["sebi_fee"] == pytest.approx(10.0)


def test_g142_is_a_new_dated_entry_with_its_circular_and_no_old_entry_changed():
    live = costs_tax.load_constants()[SECTION]
    before, now = live["sebi_fee_share_in_gst_base"]
    assert (before["effective_from"], before["value"]) < ("2022-07-18", 1.0) and (now["effective_from"], now["value"]) == ("2022-07-18", 1.0)
    assert before["value"] == 0.0 and "SEBI/HO/GSD/TAD/CIR/P/2022/0097" in now["source_title"]
    assert now["source"].startswith("https://www.sebi.gov.in/") and now["status"] == before["status"] == "VERIFIED"
    assert [(e["effective_from"], e["value"]) for e in live["gst_rate"]] == [("2017-07-01", 0.18)]


def test_g142_a_costs_file_without_the_key_works_as_before():
    old = costs_tax.load_constants()
    del old[SECTION]["sebi_fee_share_in_gst_base"]
    for day in ("2021-06-01", "2026-12-24"):
        p = costs_tax.trade_cost("buy", 1e7, day, constants=old)["parts_inr"]
        assert p["gst"] == pytest.approx(0.18 * (p["exchange_txn"] + p["ipft"] + p["sebi_fee"]), abs=1e-4)


def test_g142_no_backtest_number_can_change():
    """Every published run starts after 18 Jul 2022, and from that day on a trade costs exactly what it did before."""
    cut = "2022-07-18"
    site = json.loads((REPO / "website/data/performance_evidence.json").read_text(encoding="utf-8"))
    algo = json.loads((ENGINE / "config/algo_stats.json").read_text(encoding="utf-8"))
    assert min(site["window"]["from"], algo["data_window"]["from"]) > cut
    old = costs_tax.load_constants()
    del old[SECTION]["sebi_fee_share_in_gst_base"]
    new, d = costs_tax.load_constants(), dt.date(2022, 7, 18)
    while d <= dt.date(2026, 12, 24):
        for side in ("buy", "sell"):
            assert costs_tax.trade_cost(side, 123456.0, d, constants=new) == costs_tax.trade_cost(side, 123456.0, d, constants=old)
        d += dt.timedelta(days=7)


# ============================================================================ G144: the algo statistics say what costs they are after
def test_g144_costs_key_of_the_algo_statistics():
    from algo import algo_backtest as ab
    from research import backtest_evidence as be
    c = ab.costs_meta()
    assert {k: c[k] for k in ("costs", "slippage_status", "label", "source")} == be.costs_block()       # the model's own words
    assert "after all costs" in c["label"] and c["applies_to"].startswith("BUY")
    # an exit signal is judged on prices alone: it must not borrow the "after all costs" label
    assert "no costs" in c["exit_rows"] and "no costs" in ab.BASIS_EXIT


# ============================================================================ G223: "retail" = NSE's own industry Retailing
def test_g223_retail_follows_nses_own_index_list():
    """Info Edge and IndiaMART are in NSE's Nifty Retail list, so the word keeps its meaning (register D186)."""
    import csv
    sm = SectorMap.from_file(ENGINE / "news" / "sector_map.json")
    for word in ("retail", "Retailers", "Retail sales"):
        assert (sm.map(word)["level"], sm.map(word)["name"]) == ("industry", "Retailing"), word
    for word in ("Retail investors", "Retail inflation", "Retail loans"):
        assert sm.map(word)["status"] == "UNMAPPED", word
    assert sm.map("Quick commerce")["name"] == "E-Retail/ E-Commerce"           # a narrower word stays narrower
    folder = max((ENGINE / "config" / "universe").glob("lists_*"))
    official = {r["Symbol"] for f in folder.glob("*etail*") for r in csv.DictReader(f.open(encoding="utf-8-sig", newline=""))}
    assert {"NAUKRI", "INDIAMART", "DMART", "TRENT"} <= official
    rows = {r["symbol"]: r for r in csv.DictReader((ENGINE / "config/universe/nifty500.csv").open(encoding="utf-8", newline=""))}
    assert {s for s, r in rows.items() if r["industry"] == "Retailing"} == official & set(rows)


# ============================================================================ G296: the T-bill step by hand is enough
def test_g296_the_runbook_row_says_how_to_find_and_date_the_next_yield():
    book = (REPO / "PROJECT_MASTER.md").read_text(encoding="utf-8")
    row = next(ln for ln in book.splitlines() if ln.startswith("| 91-day T-bill yield"))
    for x in ("Treasury Bills: Full Auction Result", "91-day column", "START_DATE", "END_DATE", "91 days later"):
        assert x in row, x


def test_g296_a_mail_comes_before_the_end_and_the_entry_by_the_book_carries_on(tmp_path):
    costs = costs_tax.load_constants()
    entries = costs["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"]
    end = dt.date.fromisoformat(entries[-1]["valid_until"])
    for left in (14, 3):
        day = end - dt.timedelta(days=left)
        probs, _ = H.constants_ending(expiry.report(day), day)
        mine = [p for p in probs if "tbill_91d_cutoff_yield" in p["text"]]
        assert len(mine) == 1 and mine[0]["level"] == left
    after = end + dt.timedelta(days=1)
    assert costs_tax.cash_yield_on(after, costs)[0] is None                    # nobody added it: blank, never an old number
    start = end - dt.timedelta(days=2)
    entries.append({"value": 0.0123, "effective_from": start.isoformat(), "valid_until": (start + dt.timedelta(days=91)).isoformat(),
                    "status": "VERIFIED", "source": "TEST PLACEHOLDER"})
    assert costs_tax.cash_yield_on(after, costs)[0] == 0.0123
