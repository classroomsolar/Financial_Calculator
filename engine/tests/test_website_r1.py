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
    assert missed.startswith("Not a weekly-check list") and "The weekly check of 2026-12-18 was missed" in missed and "paper portfolio makes no buys for that week" in missed
    for asof, session in (("2026-12-21", "2026-12-22"), ("2026-12-22", "2026-12-23"), ("2026-12-21", None)):    # normal midweek lists
        t = tl.weekly_check_text(asof, session)
        assert "missed" not in t and "once a week" in t and "The Buy list itself is made every trading day" in t, (asof, session)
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
    """The paper-ledger anchor's run list (one row per persisted run) shows whether a run that records the weekly buys (evening,
    or the morning catch-up) ever used the week-end close (D195: the sentence is about the paper portfolio, the list is daily). The rows are those of the real branch paper-ledger on 21 Dec 2026: Friday 18 Dec has only the weekly run."""
    from decision import todays_list as tl
    row = lambda day, mode: {"data_asof": day, "mode": mode, "recorded_ist": day + "T19:00:00+05:30", "orders": 0, "fills": 0}   # noqa: E731
    runs = [row("2026-12-17", "evening"), row("2026-12-17", "morning"), row("2026-12-18", "weekly"), row("2026-12-21", "evening")]
    for asof, session in (("2026-12-21", "2026-12-22"), ("2026-12-23", "2026-12-24")):
        t = tl.weekly_check_text(asof, session, runs)
        assert "The weekly check of 2026-12-18 was missed" in t and "makes no buys this week" in t, asof
    assert "missed" not in tl.weekly_check_text("2026-12-21", "2026-12-22", runs + [row("2026-12-18", "morning")])     # Monday's run was made
    assert "missed" not in tl.weekly_check_text("2026-12-21", "2026-12-22", runs + [row("2026-12-18", "evening")])     # Friday evening recorded the buys
    # a run that did not know its close ended the week recorded no weekly buys (01-3)
    assert "was missed" in tl.weekly_check_text("2026-12-21", "2026-12-22", runs + [{**row("2026-12-18", "evening"), "weekly_check": False}])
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


# ---------- AS-85 (audit 22 Dec 2026): help texts that no longer matched the rules in the code ----------
def test_as85_help_texts_match_the_engine():
    import scoring
    from redflags import rules
    learn = lambda i: INDEX_HTML.split(f'id="{i}"')[1].split("</article>")[0]  # noqa: E731
    t = {k: " ".join(str(v) for v in e.values() if v) for k, e in GLOSSARY.items()}
    # D12 as amended: pledge only through the red flag pledge_increase; scoring.py lists mode needs a quality score + 252 + 1 closes
    need = max(scoring.DEFAULTS["window_12m"], scoring.DEFAULTS["ema_span"]) + 1
    assert "unknown pledge" not in t["decision_insufficient"] and "80%" not in t["decision_insufficient"] and "peer group" not in t["decision_insufficient"]
    for k in ("decision_insufficient", "completeness_gate"):
        assert f"fewer than {need} sessions" in t[k], k
    assert "pledge" not in t["decision_avoid"]
    row = scoring.rank_universe([{"symbol": "S", "quality": {"score": 1.0}, "closes": [100.0 + i % 7 + i for i in range(need)]}],
                                regime={"state": "RISK_ON"}, cfg={**scoring.DEFAULTS, "quality_source": "nse_quality_lists"})
    assert "COMPLETENESS_GATE" not in json.dumps(row)                     # a known pledge is not needed for a rank
    # pipeline.py records ranks/<close>.json on every morning run, and prev_rank is the newest one before this close
    assert "weekly" not in t["prev_rank"] and "Saturday" not in t["prev_rank"]
    # every optional holdings.csv column is named; the Momentum 30 constituent list is in the repo (index_lists)
    for col in ("cost_basis", "mf_kind", "algo_strategy", "cost_basis_checked", "account"):
        assert col in t["holdings_file"], col
        assert col in learn("learn-portfolio"), col
    assert list((SITE.parent / "engine" / "config" / "index_lists").glob("*/ind_nifty200Momentum30_list.csv")) and "not in the repo yet" not in t["pick_fund_overlap"]
    # D93, D96, D142: from 24 Dec 2026 Gemini reads the papers, every day; a paper's red flag it reads stays SUSPECTED (rules.copy_check_why)
    assert rules.copy_check_why({"reader": "gemini", "copy_check_status": "PASS"}) and "D96" in t["red_flag_confirmed"]
    assert "09:30" not in t["papers_read"] and "09:30" not in learn("learn-experts") and "Newspaper reader (09:30 task)" not in APP
