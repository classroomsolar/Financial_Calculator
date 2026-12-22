"""GR-3 (plan item 5, gap G170; register D101): the two newspaper readers side by side.

engine/research/reader_compare.py matches the Claude reader's edition (news-facts <date>/facts_<date>.json) with the
Gemini reader's facts (news-facts gemini/<date>/facts_<date>.json + run_report) by company + number + page and lists
what each found and missed. Offline only: every facts file below is a FIXTURE written for these tests (invented
companies and numbers)."""
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from research import reader_compare as rc  # noqa: E402

REPO = ENGINE.parent
WF_PATH = REPO / ".github" / "workflows" / "reader_compare.yml"
D = "2026-12-17"          # a Thursday


# ---------------------------------------------------------------- fixture builders
def res(symbol=None, matched=None):
    if symbol:
        return {"status": "EXACT_NAME", "nse_symbol": symbol, "matched_name": matched or symbol, "in_master": True,
                "detail": None}
    return {"status": "UNRESOLVED", "nse_symbol": None, "matched_name": None, "in_master": None, "detail": "no match"}


def item(kind, paper, page, fact, *, symbol=None, matched=None, unit="pdf_page", printed_page=None, gemini=False,
         n=1):
    src = {"paper": paper, "date": D, "page": page, "unit": unit}
    if printed_page is not None:
        src["printed_page"] = printed_page
    if gemini:
        src["reader"] = "gemini"
    derived = {"resolution": res(symbol, matched)} if kind in ("stock_calls", "company_news", "red_flags") else {}
    return {"id": f"{paper}-p{page}-{kind}-{n}", "source": src, "fact": {"page": page, **fact}, "derived": derived,
            "copy_check": {"status": "PASS", "detail": None}}


def call(company, target, entry=None, action="BUY"):
    return {"company_text": company, "ticker_text": None, "action_text": action.lower(), "action": action,
            "entry_text": entry, "target_text": target, "stop_loss_text": None, "horizon_text": None,
            "expert_name": "A Analyst", "firm": "Example Broking", "call_type": "technical",
            "summary": f"{company} call with target {target}."}


def flag(company, typ="auditor_resignation"):
    return {"company_text": company, "ticker_text": None, "type": typ, "other_text": None,
            "below_investment_grade_or_default": None, "alleged_by_regulator": None,
            "summary": f"{company} red flag of type {typ}."}


def news(company):
    return {"company_text": company, "ticker_text": None, "category": "OTHER", "sentiment": "NEUTRAL",
            "summary": f"{company} news item."}


def macro(name, value):
    return {"name": name, "value_text": value, "unit_text": None, "period_text": None, "summary": f"{name} {value}."}


def paper(code, status="READ", total=30, read=None, unconfirmed=None, note=None, unit="pages"):
    return {"paper": code, "status": status, "pages_total": total,
            "pages_read": total if read is None and total else (read or 0), "pages_unconfirmed": unconfirmed or [],
            "note": note, "unit": unit}


def doc(items, papers=None, *, mode="claude_session", extra=None, status="PARTIAL"):
    papers = papers or {}
    out = {k: [] for k in rc.ALL_KINDS}
    for kind, it in items:
        out[kind].append(it)
    return {"schema_version": "news-facts-1.1", "kind": "newspaper_facts", "date": D, "mode": mode,
            "synthetic": False, "status": status,
            "papers": [papers.get(p) or paper(p) for p in ("FE", "ET", "Mint", "BS")],
            "extra_sources": extra or [], "items": out, "note": "fixture"}


def gdoc(items, papers=None, **kw):
    return doc(items, papers, mode="gemini_script", **kw)


# ---------------------------------------------------------------- the core test named in the plan (G170)
def test_match_and_miss_counts():
    claude = doc([
        ("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "Rs 1,500"), symbol="RELIANCE")),
        ("stock_calls", item("stock_calls", "BS", 4, call("Tata Consultancy Services", "4,000"), symbol="TCS")),
        ("red_flags", item("red_flags", "BS", 5, flag("Xyzon Ltd"), symbol="XYZON")),
        ("company_news", item("company_news", "BS", 7, news("Abcor Ltd"), symbol="ABCOR")),
        ("macro_figures", item("macro_figures", "BS", 2, macro("GDP growth Q2", "7.4%"))),
    ])
    gemini = gdoc([
        ("stock_calls", item("stock_calls", "BS", 3, call("Reliance Inds", "1500"), symbol="RELIANCE", gemini=True)),
        ("stock_calls", item("stock_calls", "BS", 4, call("TCS", "4,200"), symbol="TCS", gemini=True)),
        ("stock_calls", item("stock_calls", "BS", 9, call("Infosys", "2,000"), symbol="INFY", gemini=True)),
        ("red_flags", item("red_flags", "BS", 5, flag("Xyzon"), symbol="XYZON", gemini=True)),
        ("macro_figures", item("macro_figures", "BS", 2, macro("Q2 GDP growth", "7.4 per cent"), gemini=True)),
    ])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["state"] == "BOTH"
    k = day["kinds"]
    assert list(k)[:2] == ["stock_calls", "red_flags"]              # stock calls and red flags first
    sc = k["stock_calls"]
    assert (sc["claude"], sc["gemini"], sc["matched"], sc["numbers_differ"], sc["only_claude"], sc["only_gemini"]) \
        == (2, 3, 1, 1, 0, 1)
    assert sc["gemini_found_pct"] == 100.0 and sc["number_agree_pct"] == 50.0
    assert round(sc["claude_found_pct"], 1) == 66.7
    assert (k["red_flags"]["matched"], k["red_flags"]["only_claude"]) == (1, 0)
    assert (k["company_news"]["matched"], k["company_news"]["only_claude"]) == (0, 1)
    assert k["company_news"]["gemini_found_pct"] == 0.0
    assert k["macro_figures"]["matched"] == 1
    for kind, c in k.items():                                       # every item lands in exactly one bucket
        paired = c["matched"] + c["numbers_differ"] + c["numbers_one_sided"] + c["action_type_differs"]
        assert paired + c["only_claude"] + c["not_comparable_claude"] == c["claude"], kind
        assert paired + c["only_gemini"] + c["not_comparable_gemini"] == c["gemini"], kind
    assert [x["company_text"] for x in day["only_claude"]] == ["Abcor Ltd"]
    assert [x["company_text"] for x in day["only_gemini"]] == ["Infosys"]
    diff = day["numbers_differ"][0]
    assert diff["kind"] == "stock_calls" and diff["claude"]["numbers"] == [4000.0] and diff["gemini"]["numbers"] == [4200.0]
    assert day["only_claude"][0]["kind"] == "company_news"


def test_lists_put_stock_calls_and_red_flags_first():
    claude = doc([("macro_figures", item("macro_figures", "ET", 2, macro("CPI inflation", "5.1%"))),
                  ("company_news", item("company_news", "ET", 6, news("Mnop Ltd"), symbol="MNOP")),
                  ("red_flags", item("red_flags", "ET", 8, flag("Qrst Ltd"), symbol="QRST")),
                  ("stock_calls", item("stock_calls", "ET", 9, call("Uvwx Ltd", "250"), symbol="UVWX"))])
    day = rc.compare_day(D, claude, gdoc([]), None)
    assert [x["kind"] for x in day["only_claude"]] == ["stock_calls", "red_flags", "company_news", "macro_figures"]


# ---------------------------------------------------------------- edge case: only one reader ran
@pytest.mark.parametrize("side", ["claude", "gemini"])
def test_only_one_reader_ran_is_not_counted(side):
    one = doc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "1500"), symbol="RELIANCE"))])
    day = rc.compare_day(D, one if side == "claude" else None, one if side == "gemini" else None, None)
    assert day["state"] == ("CLAUDE_ONLY" if side == "claude" else "GEMINI_ONLY")
    assert day["kinds"] == {} and day["only_claude"] == [] and day["only_gemini"] == []
    assert "not compared" in " ".join(day["notes"])


def test_neither_reader_ran():
    day = rc.compare_day(D, None, None, None)
    assert day["state"] == "NEITHER" and day["kinds"] == {}


# ---------------------------------------------------------------- edge case: different page numbering
def test_text_route_section_is_compared_by_its_pdf_page():
    claude = doc([("red_flags", item("red_flags", "ET", 26, flag("Spicejet"), unit="text_section", printed_page=16))],
                 {"ET": paper("ET", "PARTIAL", 42, unit="text sections")})
    gemini = gdoc([("red_flags", item("red_flags", "ET", 16, flag("SpiceJet Ltd"), gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["kinds"]["red_flags"]["matched"] == 1


def test_text_section_without_pdf_page_matches_on_company_and_number_only():
    claude = doc([("stock_calls", item("stock_calls", "Mint", 31, call("Kappa Ltd", "640"), symbol="KAPPA",
                                       unit="text_section"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "Mint", 12, call("Kappa", "640"), symbol="KAPPA", gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["kinds"]["stock_calls"]["matched"] == 1
    assert day["kinds"]["stock_calls"]["matched_page_unknown"] == 1


def test_page_tolerance_is_one_page():
    near = rc.compare_day(D, doc([("company_news", item("company_news", "FE", 3, news("Lambda Ltd"), symbol="LAMBDA"))]),
                          gdoc([("company_news", item("company_news", "FE", 4, news("Lambda"), symbol="LAMBDA",
                                                      gemini=True))]), None)
    far = rc.compare_day(D, doc([("company_news", item("company_news", "FE", 3, news("Lambda Ltd"), symbol="LAMBDA"))]),
                         gdoc([("company_news", item("company_news", "FE", 7, news("Lambda"), symbol="LAMBDA",
                                                     gemini=True))]), None)
    assert near["kinds"]["company_news"]["matched"] == 1
    assert far["kinds"]["company_news"]["matched"] == 0
    assert (far["kinds"]["company_news"]["only_claude"], far["kinds"]["company_news"]["only_gemini"]) == (1, 1)


def test_a_constant_page_offset_in_one_paper_is_found_and_applied():
    names = [("Alpha", "ALPHA", 3), ("Beta", "BETA", 6), ("Gamma", "GAMMA", 9), ("Delta", "DELTA", 12)]
    claude = doc([("company_news", item("company_news", "Mint", p, news(f"{n} Ltd"), symbol=s)) for n, s, p in names])
    gemini = gdoc([("company_news", item("company_news", "Mint", p + 4, news(n), symbol=s, gemini=True))
                   for n, s, p in names])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["page_offsets"] == {"Mint": 4}
    assert day["kinds"]["company_news"]["matched"] == 4
    assert any("Mint" in n and "offset" in n for n in day["notes"])


def test_no_offset_from_too_few_pairs():
    claude = doc([("company_news", item("company_news", "Mint", 3, news("Alpha Ltd"), symbol="ALPHA"))])
    gemini = gdoc([("company_news", item("company_news", "Mint", 8, news("Alpha"), symbol="ALPHA", gemini=True))])
    assert rc.compare_day(D, claude, gemini, None)["page_offsets"] == {}


# ---------------------------------------------------------------- edge case: unresolved names
def test_unresolved_names_match_by_name():
    claude = doc([("red_flags", item("red_flags", "ET", 8, flag("SpiceJet", "sebi_or_regulator_order")))])
    gemini = gdoc([("red_flags", item("red_flags", "ET", 8, flag("Spicejet Ltd", "sebi_or_regulator_order"),
                                      gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["kinds"]["red_flags"]["matched"] == 1 and day["kinds"]["red_flags"]["matched_by_name"] == 1


def test_name_matches_the_other_sides_resolved_name():
    claude = doc([("stock_calls", item("stock_calls", "BS", 5, call("Infosys Limited", "2,000"), symbol="INFY",
                                       matched="Infosys Limited"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 5, call("Infosys", "2000"), gemini=True))])
    assert rc.compare_day(D, claude, gemini, None)["kinds"]["stock_calls"]["matched"] == 1


def test_same_group_different_companies_do_not_match():
    claude = doc([("company_news", item("company_news", "BS", 5, news("Tata Motors")))])
    gemini = gdoc([("company_news", item("company_news", "BS", 5, news("Tata Steel"), gemini=True))])
    k = rc.compare_day(D, claude, gemini, None)["kinds"]["company_news"]
    assert (k["matched"], k["only_claude"], k["only_gemini"]) == (0, 1, 1)


def test_two_different_resolved_symbols_never_match_by_name():
    claude = doc([("company_news", item("company_news", "BS", 5, news("Bajaj Finance"), symbol="BAJFINANCE"))])
    gemini = gdoc([("company_news", item("company_news", "BS", 5, news("Bajaj Finance"), symbol="BAJAJFINSV",
                                         gemini=True))])
    assert rc.compare_day(D, claude, gemini, None)["kinds"]["company_news"]["matched"] == 0


def test_items_unresolved_on_both_sides_are_counted():
    claude = doc([("company_news", item("company_news", "BS", 5, news("Omicron Ltd")))])
    gemini = gdoc([("company_news", item("company_news", "BS", 5, news("Omicron"), gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["unresolved"] == {"claude": 1, "gemini": 1}


# ---------------------------------------------------------------- fairness: not read is not missed
def test_paper_the_other_reader_did_not_read_is_not_a_miss():
    claude = doc([("company_news", item("company_news", "ET", 4, news("Sigma Ltd"), symbol="SIGMA"))],
                 {"FE": paper("FE", "FAILED", 21, read=0, note="21 of 21 section(s) UNREADABLE")})
    gemini = gdoc([("red_flags", item("red_flags", "FE", 6, flag("Theta Ltd"), symbol="THETA", gemini=True))],
                  {"ET": paper("ET", "MISSING", None, read=0, note="ET.pdf: TOO_BIG (63 MB) - not read; nothing guessed")})
    day = rc.compare_day(D, claude, gemini, None)
    assert day["kinds"]["red_flags"]["only_gemini"] == 0 and day["kinds"]["red_flags"]["not_comparable_gemini"] == 1
    assert day["kinds"]["company_news"]["only_claude"] == 0 and day["kinds"]["company_news"]["not_comparable_claude"] == 1
    assert [x["company_text"] for x in day["gemini_on_papers_claude_did_not_read"]] == ["Theta Ltd"]
    et = next(p for p in day["papers"] if p["paper"] == "ET")
    assert et["gemini"]["too_big"] is True and et["claude"]["too_big"] is False


def test_unread_pages_are_listed_on_each_side_and_excuse_the_item():
    claude = doc([("stock_calls", item("stock_calls", "BS", 14, call("Zeta Ltd", "300"), symbol="ZETA"))],
                 {"BS": paper("BS", "PARTIAL", 30, read=28, unconfirmed=[10, 11])})
    gemini = gdoc([], {"BS": paper("BS", "PARTIAL", 30, read=18, unconfirmed=list(range(13, 25)))})
    report = {"unread_blocks": [{"code": "BS", "first": 13, "last": 24, "reason": "BUDGET_USED"}],
              "gemini_state": "BUDGET_USED"}
    day = rc.compare_day(D, claude, gemini, report)
    bs = next(p for p in day["papers"] if p["paper"] == "BS")
    assert bs["claude"]["unread_pages"] == "10-11"
    assert bs["gemini"]["unread_pages"] == "13-24"
    assert bs["gemini"]["unread_blocks"] == ["13-24 BUDGET_USED"]
    assert day["gemini_state"] == "BUDGET_USED"
    k = day["kinds"]["stock_calls"]
    assert (k["only_claude"], k["not_comparable_claude"]) == (0, 1)


def test_extra_sources_are_paired_by_name():
    ex_c = [{"paper": "MAG1", "status": "READ", "pages_total": 20, "pages_read": 20, "pages_unconfirmed": [],
             "note": None, "name": "ET Wealth"}]
    ex_g = [{**ex_c[0], "paper": "MAG2"}, {**ex_c[0], "paper": "MAG1", "name": "Outlook Money"}]
    claude = doc([("stock_calls", item("stock_calls", "MAG1", 5, call("Eta Ltd", "90"), symbol="ETA"))], extra=ex_c)
    gemini = gdoc([("stock_calls", item("stock_calls", "MAG2", 5, call("Eta", "90"), symbol="ETA", gemini=True)),
                   ("stock_calls", item("stock_calls", "MAG1", 5, call("Iota", "50"), symbol="IOTA", gemini=True))],
                  extra=ex_g)
    day = rc.compare_day(D, claude, gemini, None)
    k = day["kinds"]["stock_calls"]
    assert k["matched"] == 1 and k["only_gemini"] == 0 and k["not_comparable_gemini"] == 1   # Outlook Money: Claude had none


def test_summaries_are_cut_short_in_the_report():
    long = "word " * 60
    f = news("Kappa Ltd")
    f["summary"] = long
    day = rc.compare_day(D, doc([("company_news", item("company_news", "BS", 5, f, symbol="KAPPA"))]), gdoc([]), None)
    assert len(day["only_claude"][0]["summary"]) <= rc.SUMMARY_CHARS


# ---------------------------------------------------------------- the news-facts layout, totals and the CLI
def _write(base: Path, rel: str, obj):
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj), encoding="utf-8")


def _tree(tmp_path):
    claude = doc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "1500"), symbol="RELIANCE")),
                  ("company_news", item("company_news", "BS", 7, news("Abcor Ltd"), symbol="ABCOR"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance", "1500"), symbol="RELIANCE", gemini=True))])
    _write(tmp_path, f"{D}/facts_{D}.json", claude)
    _write(tmp_path, f"gemini/{D}/facts_{D}.json", gemini)
    _write(tmp_path, f"gemini/{D}/run_report_{D}.json", {"gemini_state": "DONE", "unread_blocks": []})
    _write(tmp_path, "2026-12-18/facts_2026-12-18.json", {**claude, "date": "2026-12-18"})
    _write(tmp_path, "gemini/runs.log", {"x": 1})                   # not a date folder: ignored
    return tmp_path


def test_compare_dir_reads_the_news_facts_layout(tmp_path):
    rep = rc.compare_dir(_tree(tmp_path), today="2026-12-18")
    assert rep["schema_version"] == rc.SCHEMA_VERSION and rep["research_only"] is True
    assert [(d["date"], d["state"]) for d in rep["dates"]] == [(D, "BOTH"), ("2026-12-18", "CLAUDE_ONLY")]
    assert rep["weekdays_compared"] == 1 and rep["weekdays_target"] == 3 and rep["ready_for_gr4_review"] is False
    assert rep["total"]["stock_calls"]["matched"] == 1 and rep["total"]["company_news"]["only_claude"] == 1
    assert rep["today"] == {"date": "2026-12-18", "state": "CLAUDE_ONLY"}
    assert "Jay" in rep["gr4_note"]                                  # Jay decides GR-4 (D96)


def test_five_weekdays_make_the_report_ready_for_review(tmp_path):
    days = ["2026-12-17", "2026-12-18", "2026-12-19", "2026-12-21", "2026-12-22", "2026-12-23"]  # 19 Dec = Saturday
    for d in days:
        _write(tmp_path, f"{d}/facts_{d}.json", {**doc([]), "date": d})
        _write(tmp_path, f"gemini/{d}/facts_{d}.json", {**gdoc([]), "date": d})
    rep = rc.compare_dir(tmp_path, today="2026-12-23")
    assert rep["days_compared"] == 6 and rep["weekdays_compared"] == 5 and rep["ready_for_gr4_review"] is True


def test_an_unreadable_file_is_a_note_not_a_crash(tmp_path):
    (tmp_path / D).mkdir()
    (tmp_path / D / f"facts_{D}.json").write_text("{not json", encoding="utf-8")
    rep = rc.compare_dir(tmp_path, today=D)
    assert rep["dates"][0]["state"] == "NEITHER"
    assert any("not readable" in n for n in rep["dates"][0]["notes"])


def test_after_the_switch_a_gemini_edition_is_never_taken_for_the_claude_reader(tmp_path):
    _write(tmp_path, f"{D}/facts_{D}.json", gdoc([]))               # GR-4: the edition itself is Gemini's
    day = rc.compare_dir(tmp_path, today=D)["dates"][0]
    assert day["state"] == "GEMINI_ONLY"
    assert any("not the Claude reader" in n for n in day["notes"])


def test_identical_subjects_pair_with_each_other_first():
    v = lambda subj, gem=False: item("views", "ET", 4, {"kind": "SECTOR", "subject_text": subj, "stance": "POSITIVE",
                                                       "horizon_text": None, "expert_name": None, "firm": None,
                                                       "summary": subj}, gemini=gem)
    claude = doc([("views", v("Private sector banks outlook")), ("views", v("Private banks"))])
    gemini = gdoc([("views", v("Private banks", True))])
    day = rc.compare_day(D, claude, gemini, None)
    assert day["kinds"]["views"]["matched"] == 1
    assert [x["subject_text"] for x in day["only_claude"]] == ["Private sector banks outlook"]


def test_cli_writes_report_and_github_output(tmp_path, capsys):
    out, gho = tmp_path / "r.json", tmp_path / "gho.txt"
    assert rc.main(["--facts-dir", str(_tree(tmp_path / "nf")), "--out", str(out), "--today", D,
                    "--github-output", str(gho)]) == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["today"]["state"] == "BOTH"
    assert "today_state=BOTH" in gho.read_text(encoding="utf-8").splitlines()
    printed = capsys.readouterr().out
    assert "stock_calls" in printed and D in printed


# ---------------------------------------------------------------- the workflow (pinned as text; CI has no PyYAML guarantee)
def test_workflow_runs_after_the_gemini_import_and_on_a_weekday_cron():
    wf = WF_PATH.read_text(encoding="utf-8")
    assert re.search(r"workflow_run:\s*\n\s*workflows: \[gemini-import\]\s*\n\s*types: \[completed\]", wf)
    assert '- cron: "17 7 * * 1-5"' in wf                            # 12:47 IST, after the Gemini hard stop 12:30
    assert "workflow_dispatch:" in wf
    assert "news-facts" in wf and "python engine/research/reader_compare.py" in wf
    assert "secrets." not in wf                                      # no key, no paid service: only github.token


def test_workflow_pushes_only_through_push_log_in_a_job_that_runs_no_compare_code():
    wf = WF_PATH.read_text(encoding="utf-8")
    compare, push = wf.split("\n  push:\n", 1)
    assert "contents: write" not in compare
    assert "contents: write" in push and "reader_compare.py" not in push
    assert re.search(r"bash \.github/scripts/push_log\.sh probe-results \S+ reader_compare_latest\.json\n", push)
    assert "LOG_DIR: reader_compare" in push
    # an early workflow_run with only one reader published pushes nothing; the cron and a manual run always push
    assert "today_state == 'BOTH'" in push and "github.event_name != 'workflow_run'" in push


def test_a_subject_of_short_words_still_pairs():
    v = lambda gem=False: item("views", "ET", 14, {"kind": "THEME", "subject_text": "US AI stocks", "stance": "NEGATIVE",
                                                  "horizon_text": None, "expert_name": None, "firm": None,
                                                  "summary": "x"}, gemini=gem)
    assert rc.compare_day(D, doc([("views", v())]), gdoc([("views", v(True))]), None)["kinds"]["views"]["matched"] == 1


def test_pages_missing_from_the_claude_text_are_not_comparable():
    """NF-2 (G003, register D102): PDF pages the Drive text skipped (`pages_missing`, from the page markers) were
    never seen by the Claude reader - a Gemini item there is not a Claude miss."""
    bs = {**paper("BS", "PARTIAL", 42, unit="text sections"), "pages_missing": [7, 8]}
    claude = doc([], {"BS": bs})
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 7, call("Zeta Ltd", "300"), symbol="ZETA", gemini=True)),
                   ("stock_calls", item("stock_calls", "BS", 12, call("Eta Ltd", "90"), symbol="ETA", gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    k = day["kinds"]["stock_calls"]
    assert (k["only_gemini"], k["not_comparable_gemini"]) == (1, 1)
    assert next(p for p in day["papers"] if p["paper"] == "BS")["claude"]["unread_pages"] == "7-8"


# ---------------------------------------------------------------- Check 2 fixes (AR-N38, AR-N39, AR-N40)
ALL_MISSING = {p: paper(p, "MISSING", None, read=0, note="not uploaded") for p in ("FE", "ET", "Mint", "BS")}


def test_no_upload_weekdays_do_not_count(tmp_path):
    """AR-N38 (Check 2; D101 (1), Plan P3): five weekdays where both readers publish a NO_PAPERS file (every paper
    MISSING) are not compared days and never make the report ready."""
    days = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"]
    for d in days:
        _write(tmp_path, f"{d}/facts_{d}.json", {**doc([], ALL_MISSING, status="NO_PAPERS"), "date": d})
        _write(tmp_path, f"gemini/{d}/facts_{d}.json", {**gdoc([], ALL_MISSING, status="NO_PAPERS"), "date": d})
    rep = rc.compare_dir(tmp_path, today="2026-12-23")
    assert rep["days_compared"] == 0 and rep["weekdays_compared"] == 0
    assert rep["ready_for_gr4_review"] is False
    assert all(d["state"] == "BOTH" and d["counted"] is False for d in rep["dates"])
    assert rep["days_both_published"] == 5
    assert rep["gr4_pass"]["enough_days"] is False and rep["gr4_pass"]["met"] is False


def test_a_day_counts_only_when_one_paper_is_read_on_both_sides():
    """AR-N38: Claude read only FE, Gemini read only ET -> nothing read by both -> not counted; PARTIAL on both
    sides counts."""
    c_only_fe = {**ALL_MISSING, "FE": paper("FE")}
    g_only_et = {**ALL_MISSING, "ET": paper("ET")}
    assert rc.compare_day(D, doc([], c_only_fe), gdoc([], g_only_et), None)["counted"] is False
    c_part = {**ALL_MISSING, "BS": paper("BS", "PARTIAL", 30, read=20)}
    g_part = {**ALL_MISSING, "BS": paper("BS", "PARTIAL", 30, read=25)}
    assert rc.compare_day(D, doc([], c_part), gdoc([], g_part), None)["counted"] is True
    assert rc.compare_day(D, doc([]), None, None)["counted"] is False


def test_target_differs_with_same_entry_is_not_agree():
    """AR-N39 (Check 2; D101 (4), D106 (3)): entry, target and stop are compared field by field - the same entry
    with target 1500 vs 1600 is 'numbers differ', never a match."""
    claude = doc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "1500", entry="1400"),
                                       symbol="RELIANCE"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance", "1600", entry="1400"),
                                        symbol="RELIANCE", gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    k = day["kinds"]["stock_calls"]
    assert (k["matched"], k["numbers_differ"]) == (0, 1)
    assert k["number_agree_pct"] == 0.0
    assert day["numbers_differ"][0]["fields"] == {"entry_text": "agree", "target_text": "differ",
                                                  "stop_loss_text": "none"}


def test_gemini_with_no_numbers_is_one_sided_not_agree():
    """AR-N39: a number printed on one side only goes into its own bucket, never 'agree'."""
    claude = doc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "1500", entry="1400"),
                                       symbol="RELIANCE"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance", None), symbol="RELIANCE",
                                        gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    k = day["kinds"]["stock_calls"]
    assert (k["matched"], k["numbers_differ"], k["numbers_one_sided"]) == (0, 0, 1)
    assert k["gemini_found_pct"] == 100.0 and k["number_agree_pct"] == 0.0
    assert len(day["numbers_one_sided"]) == 1


def test_buy_vs_sell_is_action_differs():
    """AR-N39: stock-call action is compared; BUY vs SELL counts against the pass mark (not a match)."""
    claude = doc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance Industries", "1500"), symbol="RELIANCE"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 3, call("Reliance", "1500", action="SELL"),
                                        symbol="RELIANCE", gemini=True))])
    day = rc.compare_day(D, claude, gemini, None)
    k = day["kinds"]["stock_calls"]
    assert (k["matched"], k["action_type_differs"], k["only_claude"], k["only_gemini"]) == (0, 1, 0, 0)
    assert k["number_agree_pct"] == 0.0
    x = day["action_type_differs"][0]
    assert (x["claude"]["note"], x["gemini"]["note"]) == ("BUY", "SELL")


def test_red_flag_type_differs_is_counted():
    """AR-N39: red-flag type is compared; a different type is its own bucket, not a match."""
    claude = doc([("red_flags", item("red_flags", "ET", 8, flag("Xyzon Ltd", "auditor_resignation"), symbol="XYZON"))])
    gemini = gdoc([("red_flags", item("red_flags", "ET", 8, flag("Xyzon", "sebi_or_regulator_order"), symbol="XYZON",
                                      gemini=True))])
    k = rc.compare_day(D, claude, gemini, None)["kinds"]["red_flags"]
    assert (k["matched"], k["action_type_differs"], k["only_claude"]) == (0, 1, 0)


def test_every_item_lands_in_exactly_one_bucket_with_the_new_buckets():
    claude = doc([("stock_calls", item("stock_calls", "BS", 3, call("Alpha Ltd", "100"), symbol="ALPHA")),
                  ("stock_calls", item("stock_calls", "BS", 5, call("Beta Ltd", "200"), symbol="BETA")),
                  ("stock_calls", item("stock_calls", "BS", 7, call("Gamma Ltd", "300"), symbol="GAMMA"))])
    gemini = gdoc([("stock_calls", item("stock_calls", "BS", 3, call("Alpha", None), symbol="ALPHA", gemini=True)),
                   ("stock_calls", item("stock_calls", "BS", 5, call("Beta", "200", action="SELL"), symbol="BETA",
                                        gemini=True)),
                   ("stock_calls", item("stock_calls", "BS", 7, call("Gamma", "300"), symbol="GAMMA", gemini=True))])
    c = rc.compare_day(D, claude, gemini, None)["kinds"]["stock_calls"]
    paired = c["matched"] + c["numbers_differ"] + c["numbers_one_sided"] + c["action_type_differs"]
    assert (c["matched"], c["numbers_one_sided"], c["action_type_differs"]) == (1, 1, 1)
    assert paired + c["only_claude"] + c["not_comparable_claude"] == c["claude"]
    assert paired + c["only_gemini"] + c["not_comparable_gemini"] == c["gemini"]


# ---- AR-N40: the D106 (3) pass mark, over the last 5 counted weekdays, unrounded
def _kinds(**over):
    base = {f: 0 for f in ("claude", "gemini", "matched", "matched_by_name", "matched_page_unknown", "numbers_differ",
                           "numbers_one_sided", "action_type_differs", "only_claude", "only_gemini",
                           "not_comparable_claude", "not_comparable_gemini")}
    out = {k: dict(base) for k in rc.KIND_ORDER}
    for kind, vals in over.items():
        out[kind].update(vals)
    return {k: rc._rates(v) for k, v in out.items()}


def _day(date, *, counted=True, fully=True, **over):
    return {"date": date, "weekday": rc._is_weekday(date), "state": "BOTH", "counted": counted,
            "gemini_fully_read": fully, "kinds": _kinds(**over)}


THREE = ["2026-12-17", "2026-12-18", "2026-12-21"]   # Jay's fast track (18 Dec 2026, D135): 3 counted weekdays


def test_gr4_pass_ratios_are_not_rounded_before_comparison():
    """AR-N40: 359/399 = 89.97% must fail >= 90% and 379/399 = 94.99% must fail >= 95% (rounded they show 90.0 /
    95.0)."""
    days = [_day(d) for d in THREE[:2]] + [_day(THREE[2], stock_calls={"matched": 379, "only_claude": 40,
                                                                        "numbers_differ": 20})]
    p = rc.gr4_pass(days)
    gf, na = p["stock_calls"]["gemini_found"], p["stock_calls"]["number_agree"]
    assert (gf["numerator"], gf["denominator"]) == (399, 439)
    assert (na["numerator"], na["denominator"]) == (379, 399)
    assert na["ratio"] == 379 / 399 and p["criteria"]["stock_calls_number_agree_ge_0_95"] is False
    days[2] = _day(THREE[2], stock_calls={"matched": 359, "only_claude": 40})
    p = rc.gr4_pass(days)
    assert (p["stock_calls"]["gemini_found"]["numerator"], p["stock_calls"]["gemini_found"]["denominator"]) == (359, 399)
    assert p["criteria"]["stock_calls_gemini_found_ge_0_90"] is False
    assert p["criteria"]["stock_calls_number_agree_ge_0_95"] is True
    assert p["met"] is False
    days[2] = _day(THREE[2], stock_calls={"matched": 360, "only_claude": 40})      # 360/400 = 0.90 exactly: passes
    assert rc.gr4_pass(days)["criteria"]["stock_calls_gemini_found_ge_0_90"] is True


def test_gr4_pass_uses_only_the_last_three_counted_weekdays():
    """AR-N40 + D135 (fast track): older counted days, a Saturday and an uncounted (no-upload) day are outside the
    window of the last 3 counted weekdays."""
    days = [_day("2026-12-14", red_flags={"only_claude": 3}),                 # older: outside the last 3
            _day("2026-12-15", fully=False),
            _day("2026-12-16", stock_calls={"matched": 1}),
            _day("2026-12-19", red_flags={"only_claude": 1}),                 # Saturday: never in the window
            _day("2026-12-22", counted=False, red_flags={"only_claude": 1})]  # no upload: not counted
    days += [_day(d, stock_calls={"matched": 10}) for d in THREE]
    p = rc.gr4_pass(days)
    assert p["window"] == THREE and p["enough_days"] is True
    assert p["red_flags"]["only_claude"] == 0 and p["criteria"]["red_flags_only_claude_zero"] is True
    assert p["stock_calls"]["number_agree"] == {"numerator": 30, "denominator": 30, "ratio": 1.0}
    assert all(p["criteria"].values()) and p["met"] is True


def test_gr4_pass_red_flag_missed_or_type_differs_fails():
    days = [_day(d, stock_calls={"matched": 10}) for d in THREE]
    days[2] = _day(THREE[2], stock_calls={"matched": 10}, red_flags={"only_claude": 1})
    p = rc.gr4_pass(days)
    assert p["criteria"]["red_flags_only_claude_zero"] is False and p["met"] is False
    days[2] = _day(THREE[2], stock_calls={"matched": 10}, red_flags={"action_type_differs": 1, "matched": 2})
    p = rc.gr4_pass(days)
    assert p["criteria"]["red_flags_only_claude_zero"] is True
    assert p["criteria"]["red_flags_type_differs_zero"] is False and p["met"] is False


def test_gr4_pass_fully_read_on_all_three_days():
    """D135 (fast track): with 3 days the fully-read rule is every paper fully read on all 3 (was 4 of 5)."""
    days = [_day(d, stock_calls={"matched": 10}) for d in THREE]
    p = rc.gr4_pass(days)
    assert p["papers_fully_read"]["days"] == 3 and p["criteria"]["papers_fully_read_on_every_day"] is True
    days[0]["gemini_fully_read"] = False
    p = rc.gr4_pass(days)
    assert p["criteria"]["papers_fully_read_on_every_day"] is False and p["met"] is False
    assert p["papers_fully_read"]["dates_not_fully_read"] == THREE[:1]


def test_gr4_pass_not_met_with_fewer_than_three_counted_weekdays():
    p = rc.gr4_pass([_day(d, stock_calls={"matched": 10}) for d in THREE[:2]])
    assert p["enough_days"] is False and p["met"] is False
    p = rc.gr4_pass([_day(d) for d in THREE])                                  # no stock calls at all: no ratio
    assert p["stock_calls"]["gemini_found"]["ratio"] is None
    assert p["criteria"]["stock_calls_gemini_found_ge_0_90"] is False and p["met"] is False


def test_gemini_fully_read_flag_per_day():
    """AR-N40: a day is 'every paper fully read' only when no Gemini paper has unread pages, TOO_BIG, or is
    missing while the Claude reader read it; a paper nobody uploaded does not spoil the day."""
    up = {**ALL_MISSING, "BS": paper("BS"), "ET": paper("ET")}
    assert rc.compare_day(D, doc([], up), gdoc([], up), None)["gemini_fully_read"] is True
    g_unread = {**up, "BS": paper("BS", "PARTIAL", 30, read=18, unconfirmed=list(range(13, 25)))}
    assert rc.compare_day(D, doc([], up), gdoc([], g_unread), None)["gemini_fully_read"] is False
    g_big = {**up, "ET": paper("ET", "MISSING", None, read=0, note="ET.pdf: TOO_BIG (63 MB) - not read")}
    day = rc.compare_day(D, doc([], up), gdoc([], g_big), None)
    assert day["gemini_fully_read"] is False and any("ET" in x for x in day["gemini_not_fully_read"])
    g_missing = {**up, "ET": paper("ET", "MISSING", None, read=0)}
    assert rc.compare_day(D, doc([], up), gdoc([], g_missing), None)["gemini_fully_read"] is False


def test_report_carries_the_gr4_pass_block(tmp_path):
    rep = rc.compare_dir(_tree(tmp_path), today="2026-12-18")
    p = rep["gr4_pass"]
    assert p["window"] == [D] and p["enough_days"] is False and p["met"] is False
    assert set(p["criteria"]) == {"red_flags_only_claude_zero", "red_flags_type_differs_zero",
                                  "stock_calls_gemini_found_ge_0_90", "stock_calls_number_agree_ge_0_95",
                                  "papers_fully_read_on_every_day"}


def test_identical_short_names_pair():
    """RU-1 lead fix (G259, 17 Dec 2026): TVS and GMR on the same page never paired - every word was under 4 letters."""
    base = {"kind": "stock_calls", "resolved": False, "ticker": None, "symbol": None}
    a = dict(base, names=[rc.name_core("TVS")])
    b = dict(base, names=[rc.name_core("TVS")])
    c = dict(base, names=[rc.name_core("GMR")])
    assert a["names"] and rc.same_company(a, b) == "name"
    assert rc.same_company(a, c) is None


def test_after_the_switch_the_automatic_compare_runs_push_nothing(tmp_path):
    """GR-4 (05-10): no second reader any more. The mode step decides; every later step and the push job follow it."""
    import subprocess
    import yaml
    wf = yaml.safe_load(WF_PATH.read_text(encoding="utf-8"))
    steps = wf["jobs"]["compare"]["steps"]
    script = next(s["run"] for s in steps if s.get("id") == "mode")
    later = steps[[s.get("id") for s in steps].index("mode") + 1:]
    assert later and all(s["if"] == "steps.mode.outputs.go == 'yes'" for s in later)
    assert wf["jobs"]["push"]["if"].startswith("needs.compare.outputs.json_b64 != '' && (")
    (tmp_path / "engine" / "config").mkdir(parents=True)
    for mode, event, want in (("claude_session", "schedule", "yes"), ("gemini_script", "schedule", "no"),
                              ("gemini_script", "workflow_run", "no"), ("gemini_script", "workflow_dispatch", "yes")):
        (tmp_path / "engine" / "config" / "news_reader.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
        out = tmp_path / "out"
        out.write_text("")
        subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, check=True, capture_output=True,
                       env={"PATH": __import__("os").environ["PATH"], "EVENT": event, "GITHUB_OUTPUT": str(out)})
        assert out.read_text().strip() == f"go={want}", (mode, event)
