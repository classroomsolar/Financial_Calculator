"""Website fixes of the audit of 21 Dec 2026 (09-1 to 09-17, 10-6). app.js runs in the node vm of test_website_v4 with the
real wealth_core.js; the browser proofs are the scenarios in website/tests/playwright_check.py."""
import json
import re

from test_website_v4 import APP, CORE, DATA, INDEX_HTML, SITE, _today_html

GLOSSARY = json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))["terms"]


def test_09_6_daily_chart_skips_a_missing_close(tmp_path):
    """A gap (no close) starts a new line segment; nothing is drawn below the chart; no close at all = said so."""
    dates = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    h = _today_html("dailyChart", {"symbol": "S"}, {"history": {"dates": dates, "closes": {"S": [None, 10, None, 11, 12]}}}, tmp_path)
    d = re.search(r'<path d="([^"]*)" class="line"', h).group(1)
    pts = re.findall(r"([ML])([\d.-]+) ([\d.-]+)", d)
    assert [p[0] for p in pts if p[0] == "M"] == ["M", "M"] and all(0 <= float(p[2]) <= 220 for p in pts), d
    assert "1 day(s) without a close" in h                          # the gap inside the line is said, the days before listing not
    h = _today_html("dailyChart", {"symbol": "S"}, {"history": {"dates": dates, "closes": {"S": [None] * 5}}}, tmp_path)
    assert "<svg" not in h and "No close" in h


def test_09_15_a_term_key_from_the_file_is_escaped(tmp_path):
    """paper_clock lines[].glossary is the one file value that goes into data-term: it can never become markup."""
    from test_website_v4 import _perf_html
    h = _perf_html("clockHtml", {"status": "RUNNING", "lines": [{"key": "k", "label": "L", "status": "ok", "return_since_start_pct": 1,
                                                                 "glossary": '"><b data-xss=1>'}], "marks": []}, tmp_path, core=True)
    assert "<b data-xss" not in h and "&quot;&gt;&lt;b data-xss=1&gt;" in h


def test_09_17_outdated_help_texts_are_gone():
    gl = json.dumps(GLOSSARY)
    for bad in ("the live-price guard (not checked yet", "only suggests starting with 25%", "The planner's suggestion is staged: start with 25%"):
        assert bad not in INDEX_HTML, bad
    assert INDEX_HTML.count("switch-on") >= 2                                              # (b) D39 on Learn 8 and 10
    for k in ("staged_plan", "satellite"):
        assert "D39" in GLOSSARY[k]["definition"] and "0%" in GLOSSARY[k]["definition"], k
    assert "no ISIN-to-symbol list" not in gl and "no ISIN-to-symbol list" not in CORE and "isin_map" in APP       # (c)
    for k in ("sweep_fd", "liquid_fund"):
        assert "{tax:health_education_cess}" in GLOSSARY[k]["formula"], k                  # (d) the cess the code uses
    assert "data/price_history.json" in GLOSSARY["price_chart"]["definition"] and "latest.json" not in GLOSSARY["price_chart"]["formula"]   # (e)
    assert "ot modelled" not in GLOSSARY["surcharge"]["definition"] + GLOSSARY["surcharge"]["formula"] and "Surcharge is not modelled" not in APP   # (f)
    assert "tax.surchargePct" in GLOSSARY["surcharge"]["definition"]
    assert "SHORT_TERM_MONTHS_MISSING:" in APP                                             # (g)


# ---------------- 10-6: when BUY rows really appear (D62 keeps the week's last list on the site all weekend) ----------------
def test_10_6_only_the_next_sessions_morning_list_of_a_week_end_close_is_published():
    import datetime as dt
    from decision import calendar as cal
    from ops import schedule_guard as g
    ist, hol = dt.timezone(dt.timedelta(hours=5, minutes=30)), cal.load_holidays()
    out = {(m, t): g.publish_check(m, dt.datetime.fromisoformat(t).replace(tzinfo=ist), hol, live_status="FINAL", live_close="2026-12-01")["publish"]
           for m, t in (("evening", "2026-12-18T19:30"), ("weekly", "2026-12-19T09:15"), ("morning", "2026-12-21T10:36"))}
    assert list(out.values()) == [False, False, True]


def test_10_6_texts_name_only_the_list_that_is_published():
    from decision import todays_list as tl
    texts = {"rule": tl.WEEKLY_CHECK_RULE, "learn": INDEX_HTML, "app": APP, "core": CORE.split("function sellAlerts(")[1],
             **{k: json.dumps(GLOSSARY[k]) for k in ("todays_buy", "code_next_weekly_check", "rank_exit", "rank_exit_pending")}}
    for k, t in texts.items():
        for bad in ("Friday evening", "Saturday list", "Saturday weekly list", "Saturday and Monday"):
            assert bad not in t, (k, bad)
    for k in ("rule", "learn", "todays_buy", "code_next_weekly_check"):
        assert "first morning list after the week's last close" in texts[k], k


def test_10_6_a_missed_weekly_check_is_said():
    """21 Dec 2026: Monday's list was built on Thursday's close (Friday's was missing) - no BUY list for that week."""
    from decision import todays_list as tl
    missed = tl.weekly_check_text("2026-12-17", "2026-12-21")
    assert missed.startswith("Not a weekly-check list") and "The weekly check of 2026-12-18 was missed" in missed and "no BUY list" in missed
    for asof, session in (("2026-12-21", "2026-12-22"), ("2026-12-22", "2026-12-23"), ("2026-12-21", None)):    # normal midweek lists
        t = tl.weekly_check_text(asof, session)
        assert "missed" not in t and "once a week" in t, (asof, session)
    assert "2026-12-24 was missed" in tl.weekly_check_text("2026-12-23", "2026-12-28")             # Fri 25 Dec is a holiday
    # a blocked day shows it too (a stale Monday is always blocked)
    assert "t.weekly_check === false && t.weekly_check_text ? ' ' + esc(t.weekly_check_text)" in APP


def test_09_14_set_off_vectors_give_the_same_carry_forward_in_the_engine():
    """Browser gainsSetOff and engine fy_tax use the losses in the same order: the shared vectors through fy_tax."""
    import costs_tax
    vectors = [v for v in json.loads((DATA / "test_vectors.json").read_text(encoding="utf-8"))["capital_gains_setoff"] if v["expect"]["ok"]]
    assert "CS5" in {v["id"] for v in vectors}
    for v in vectors:
        p, c, sell = v["position"], v["carried"] or {}, "2026-12-10"
        real = [{"buy_date": b, "sell_date": sell, "gain_inr": s * p.get(k, 0)}
                for k, b, s in (("stcg", "2026-09-01", 1), ("stcl", "2026-09-01", -1), ("ltcg", "2024-01-05", 1), ("ltcl", "2024-01-05", -1)) if p.get(k)]
        r = costs_tax.fy_tax(real, carried_stcl=c.get("stcl", 0), carried_ltcl=c.get("ltcl", 0), surcharge_rate=v["surcharge_pct"] / 100)
        e = v["expect"]
        assert abs(r["tax_inr"] - e["tax"]) < 0.011, v["id"]
        assert (round(r["carry_forward_stcl"], 2), round(r["carry_forward_ltcl"], 2)) == (e["carry_forward"]["stcl"], e["carry_forward"]["ltcl"]), v["id"]


def test_10_6_a_missed_weekly_check_is_named_on_every_later_list_of_the_week():
    """The paper-ledger anchor's run list (one row per persisted run) shows whether a morning run ever used the week-end
    close. The rows are those of the real branch paper-ledger on 21 Dec 2026: Friday 18 Dec has only the weekly run."""
    from decision import todays_list as tl
    row = lambda day, mode: {"data_asof": day, "mode": mode, "recorded_ist": day + "T19:00:00+05:30", "orders": 0, "fills": 0}   # noqa: E731
    runs = [row("2026-12-17", "evening"), row("2026-12-17", "morning"), row("2026-12-18", "weekly"), row("2026-12-21", "evening")]
    for asof, session in (("2026-12-21", "2026-12-22"), ("2026-12-23", "2026-12-24")):
        t = tl.weekly_check_text(asof, session, runs)
        assert "The weekly check of 2026-12-18 was missed" in t and "no BUY list this week" in t, asof
    assert "missed" not in tl.weekly_check_text("2026-12-21", "2026-12-22", runs + [row("2026-12-18", "morning")])     # Monday's list was made
    # not known -> nothing is claimed: no run list, a list that starts after that close, junk rows
    for unknown in (None, [], [row("2026-12-21", "evening")], ["x", {"mode": "morning"}]):
        assert "missed" not in tl.weekly_check_text("2026-12-21", "2026-12-22", unknown), unknown


def test_10_6_the_run_hands_the_anchor_runs_to_the_list():
    src = (SITE.parent / "engine" / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert 'weekly_runs=(ledger.anchor or {}).get("runs") if ledger is not None else None' in src
    assert "weekly_runs=weekly_runs" in src


def test_filings_row_names_who_read_them():
    from decision import todays_list as tl
    papers = {"date": "2026-12-22", "papers": []}
    def name(src):
        return next(r["name"] for r in tl.news_status(papers, None, {"state": "OK", **src}, None)["sources"] if r["kind"] == "filings")
    assert name({"source": "branch filings-facts (GitHub runner)"}) == "NSE filings (branch filings-facts, GitHub runner)"
    assert "09:30 reader task" in name({"source": "branch filings-facts (09:30 reader task, filings step)"})
    assert name({}) == "NSE filings (branch filings-facts)"                      # not known: nobody is named
    assert "reader task" not in APP.split("red_flags_nse_filings_facts: ")[1].split("',")[0]
    assert "reader task" not in GLOSSARY["check_nse_filings"]["definition"]


# ---------------- the algo facts of the audit's core branch (04-1, 04-4, 04-5, 04-6) on the page ----------------
_BLOCK_CODES = ("ALGO_EXIT_ACTIVE", "DATA_CHECK", "LATE_SIGNAL")


def test_algo_outside_screen_and_not_checked_are_in_the_contract_and_on_the_page(tmp_path):
    from test_website_v4 import CONTRACT, _hook_html
    a = CONTRACT["properties"]["algo"]["properties"]
    assert a["signals"]["items"]["properties"]["outside_screen"]["const"] is True
    assert a["exit_not_checked"]["items"]["required"] == ["symbol", "reasons"]
    for part in ("signals", "open_signals"):
        assert set(_BLOCK_CODES) <= set(a[part]["items"]["properties"]["blocked_by"]["items"]["x-known-codes"]), part
    term = dict(re.findall(r"(\w+): '(\w+)'", APP.split("var ALGO_BLOCK_TERM = {")[1].split("};")[0]))
    for c in _BLOCK_CODES:
        assert term[c] in GLOSSARY, c
    h = _hook_html("algo", "notCheckedHtml", [{"exit_not_checked": [
        {"symbol": "AAA", "reasons": ["PRICE_GAPS_IN_LOOKBACK"]}, {"symbol": "BBB", "reasons": ["NO_BAR_OR_DEMERGER_WINDOW"]},
        {"symbol": "C<b>", "reasons": ["PRICE_GAPS_IN_LOOKBACK"]}]}, ["BBB"]], tmp_path)
    assert "3 stock(s)" in h and 'data-term="algo_exit_not_checked"' in h and "C&lt;b&gt;" in h and "PRICE_GAPS_IN_LOOKBACK" in h
    assert "you hold BBB" in h and "no close on this day, or inside a demerger" in h
    assert _hook_html("algo", "notCheckedHtml", [{"exit_not_checked": []}, []], tmp_path) == ""
    assert "not in this file" in _hook_html("algo", "notCheckedHtml", [{}, []], tmp_path)              # an older file: said, not hidden
