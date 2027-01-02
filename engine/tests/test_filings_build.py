"""engine/news/filings_build.py - plan item RU-2 (gaps G013, G119, G133; register D82 #1 a, R.1b): the GitHub runner
fetches the six NSE filings RSS feeds itself (evening daily run, light evening workflow, morning daily run),
builds the filings facts by code and publishes them to branch filings-facts. SYNTHETIC feeds only; no network.
Until gate P4 passes the runner publishes in PROOF mode under runner/ and the engine keeps reading the Claude
edition (one config switch, runner_route.mode, turns the runner into the source in RU-3)."""
import datetime as dt
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))

from decision.calendar import load_holidays  # noqa: E402
from news import filings_build as fb  # noqa: E402
from news import filings_fetch as ff  # noqa: E402
from news.resolver import Resolver  # noqa: E402
from ops import health_report  # noqa: E402
from redflags import filings as rf_filings  # noqa: E402
from redflags import rules  # noqa: E402

IST = ff.IST
HOL = load_holidays(ENGINE / "config" / "nse_holidays.json")
CFG = ff.load_config()
CFG = {k: v for k, v in CFG.items() if k != "second_try_after_s"}      # G349 has its own tests
CFG = {**CFG, "runner_route": {**CFG["runner_route"], "mode": "proof"}}      # each test names its mode; the committed one is pinned below
URL = {f["name"]: f["url"] for f in CFG["feeds"]}
ENC = URL["Reason For Encumbrance"]
MASTER = [{"symbol": "SYNALPHA", "company_name": "Synthalpha Industries Limited"},
          {"symbol": "SYNBETA", "company_name": "Synthbeta Limited"},
          {"symbol": "SYNGAMMA", "company_name": "Synthgamma Limited"},
          {"symbol": "SYNDELTA", "company_name": "Synthdelta Limited"}]
NAMES = {r["symbol"]: r["company_name"] for r in MASTER}
RES = Resolver(MASTER, [])


def resolve(company):
    return RES.resolve(company)


def rss(*items, cut=False):
    """items: (title, description, pubDate or None, link or None)."""
    body = ""
    for t, d, p, link in items:
        body += f"<item><title>{t}</title>"
        body += f"<link>{link}</link>" if link else "<link></link>"
        body += f"<description>{d}</description>"
        body += f"<pubDate>{p}</pubDate>" if p else ""
        body += "</item>"
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>{body}</channel></rss>'.encode()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_for(bodies):
    def op(req, timeout=None):
        b = bodies.get(req.full_url, rss())
        if isinstance(b, Exception):
            raise b
        return Resp(b)
    return op


AUD = ("Synthalpha Industries Limited", "Resignation of Statutory Auditor of the Company",
       "16-Dec-2026 18:05:00", "https://nsearchives.nseindia.in/corporate/SYNALPHA_16122026180500_aud.pdf")
PLEDGE = ("Synthdelta Limited", "Disclosure of creation of pledge on shares held by the promoter group",
          "16-Dec-2026 22:10:00", "https://nsearchives.nseindia.in/corporate/SYNDELTA_16122026221000_pl.pdf")
BOARD = ("Synthbeta Limited", "Outcome of Board Meeting - interim dividend declared",
         "16-Dec-2026 17:00:00", "https://nsearchives.nseindia.in/corporate/SYNBETA_16122026170000_bm.pdf")
UNKNOWN = ("Unlistedco Private Limited", "Resignation of Statutory Auditor", "16-Dec-2026 18:30:00",
           "https://nsearchives.nseindia.in/corporate/UNL_16122026183000_aud.pdf")
OLD = ("Synthbeta Limited", "Resignation of Statutory Auditor", "15-Dec-2026 11:00:00",
       "https://nsearchives.nseindia.in/corporate/SYNBETA_15122026110000_aud.pdf")
ENC1 = ("Synthgamma Limited", "Gamma Promoters Private Limited", None, None)
ENC2 = ("Synthbeta Limited", "Beta Holdings Private Limited", None, None)


def bodies(announcements=(), encumbrance=()):
    return {URL["Announcements"]: rss(*announcements),
            URL["Financial Results"]: rss(("Synthbeta Limited", "Q2 results", "03-Nov-2026 10:29:23",
                                           "https://www.nseindia.com/companies-listing/corporate-filings-financial-results")),
            URL["Corporate Actions"]: rss(("Synthbeta Limited - Ex-Date: 18-Dec-2026", "Interim dividend",
                                           "16-Dec-2026 17:12:16",
                                           "https://www.nseindia.com/companies-listing/corporate-filings-actions")),
            URL["Board Meetings"]: rss(),
            ENC: rss(*encumbrance),
            URL["Insider Trading"]: rss()}


EVENING = dt.datetime(2026, 12, 16, 19, 35, tzinfo=IST)
LATE = dt.datetime(2026, 12, 16, 23, 44, tzinfo=IST)
MORNING = dt.datetime(2026, 12, 17, 10, 33, tzinfo=IST)
SINCE = dt.datetime(2026, 12, 16, 15, 30, tzinfo=IST)


def raw_evening():
    c = dict(CFG, retries=0)
    return ff.run("2026-12-17", SINCE, c, opener=opener_for(bodies((AUD, BOARD, UNKNOWN, OLD, PLEDGE), (ENC1,))),
                  sleep=lambda s: None, prev=None, now=EVENING)


# ---------------------------------------------------------------- G133: the feed terms, read first
def test_feed_terms_recorded_g133():
    t = CFG["feed_terms"]
    assert t["url"] == "https://www.nseindia.com/rss-feed"
    assert t["served_from"] == "https://www.nseindia.in/static/rss-feed"
    assert t["read_on"] == "2026-12-16" and dt.date.fromisoformat(t["read_on"])
    assert t["verdict"] == "site ToS only; no feed terms"
    assert "systematic or automated data collection" in t["site_terms_clause"]
    assert t["site_terms_url"] == "https://www.nseindia.in/nse-terms-of-use" and t["site_terms_read_on"] == "2026-12-13"
    assert "delay" in t["page_caveat"].lower() and "refresh" in t["page_caveat"].lower()
    assert "D82" in t["decision"] and "(a)" in t["decision"]
    # the page lists the same six feeds this config fetches
    assert t["feeds_listed_match_config"] is True


# ---------------------------------------------------------------- the deterministic builder
def test_fixture_feeds_give_the_exact_facts_file():
    raw = raw_evening()
    doc, rep = fb.build(raw, "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    assert rf_filings.check_doc(doc) == []
    assert doc["mode"] == "runner_rss" and doc["schema_version"] == "filings-facts-1.0"
    assert doc["kind"] == "nse_filing_facts" and doc["synthetic"] is False and doc["status"] == "OK"
    assert doc["feeds"] == {"Announcements": "ok", "Board Meetings": "quiet", "Corporate Actions": "ok",
                            "Financial Results": "stale_source", "Insider Trading": "quiet",
                            "Reason For Encumbrance": "undated"}
    assert doc["feed_notes"] == dict(sorted(raw["feed_notes"].items()))
    assert doc["generated_at_ist"] == "2026-12-16T19:35:00+05:30"
    assert doc["note"] == rf_filings.RUNNER_NOTE
    assert doc["items"] == [
        {"symbol": "SYNALPHA", "company": "Synthalpha Industries Limited", "type": "auditor_resignation",
         "title": "Synthalpha Industries Limited - Resignation of Statutory Auditor of the Company",
         "link": AUD[3], "published_ist": "2026-12-16T18:05:00+05:30",
         "summary": fb.summary_for("Announcements", "auditor_resignation", "Resignation of Statutory Auditor"),
         "source": "NSE-RSS Announcements", "link_kind": "filing", "date_kind": "published", "text_status": "plain",
         "confirms": "full_text"},
        {"symbol": "SYNGAMMA", "company": "Synthgamma Limited", "type": "pledge_increase",
         "title": "Synthgamma Limited - Reason For Encumbrance: Gamma Promoters Private Limited",
         "link": ENC, "published_ist": "2026-12-16T19:35:00+05:30",
         "summary": fb.summary_for("Reason For Encumbrance", "pledge_increase", None),
         "source": "NSE-RSS Reason For Encumbrance", "link_kind": "feed", "date_kind": "fetched",
         "text_status": "plain"},
        {"symbol": "SYNDELTA", "company": "Synthdelta Limited", "type": "pledge_increase",
         "title": "Synthdelta Limited - Disclosure of creation of pledge on shares held by the promoter group",
         "link": PLEDGE[3], "published_ist": "2026-12-16T22:10:00+05:30",
         "summary": fb.summary_for("Announcements", "pledge_increase", "pledge"),
         "source": "NSE-RSS Announcements", "link_kind": "filing", "date_kind": "published", "text_status": "plain"},
    ]
    # the board outcome and the ex-date have no red-flag type; the unlisted company is not guessed
    assert rep["unresolved"] == [{"feed": "Announcements", "company": "Unlistedco Private Limited",
                                  "types": ["auditor_resignation"], "why": rep["unresolved"][0]["why"]}]
    assert rep["flagged"] == 3 and rep["rejected"] == []
    for it in doc["items"]:
        assert len(it["summary"].split()) <= 40 and len(it["title"]) <= 200


def test_summary_is_own_words_within_40():
    for feed, typ, kw in (("Announcements", "fraud_or_forensic", "forensic audit"),
                          ("Reason For Encumbrance", "pledge_increase", None),
                          ("Insider Trading", "promoter_exit_or_large_sale", "promoter " + "x" * 300)):
        s = fb.summary_for(feed, typ, kw)
        assert len(s.split()) <= 40 and "verify" in s.lower()


def _levels(items):
    def res(**kw):
        return {"symbols": [kw["symbol"]], "status": "resolved", "how": "test"}
    out = rules.evaluate([], [], res, now=MORNING, filing_items=items)
    return {(g["symbol"], g["type"]): g["level"] for g in out["groups"]}


def test_pledge_title_is_suspected():
    doc, _ = fb.build(raw_evening(), "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    lv = _levels(doc["items"])
    assert lv[("SYNDELTA", "pledge_increase")] == rules.SUSPECTED
    assert lv[("SYNGAMMA", "pledge_increase")] == rules.SUSPECTED     # feed link + fetch-time date (G120)


def test_auditor_resignation_title_is_confirmed_per_filing_evidence():
    doc, _ = fb.build(raw_evening(), "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    item = next(i for i in doc["items"] if i["type"] == "auditor_resignation")
    ev, un, ig = rules.filing_evidence(item, lambda **kw: {"symbols": [kw["symbol"]], "status": "resolved",
                                                           "how": "test"})
    assert ev and ev[0]["hard"] is True and not ev[0]["unverified"] and not un and not ig
    assert _levels(doc["items"])[("SYNALPHA", "auditor_resignation")] == rules.CONFIRMED


def test_negated_or_other_peoples_trades_are_not_flagged():
    raw = {"date": "2026-12-17", "feeds": {"Announcements": "ok"}, "feed_notes": {}, "items": [
        {"id": "a", "feed": "Announcements", "title": "Synthbeta Limited",
         "description": "Clarification: the statutory auditor has not resigned", "link": AUD[3],
         "link_kind": "filing", "published_ist": "2026-12-16T18:00:00+05:30", "date_kind": "published",
         "flag_words": []},
        {"id": "b", "feed": "Announcements", "title": "Synthbeta Limited",
         "description": "Order in the scrip of Synthbeta Limited against third parties for fraud", "link": AUD[3],
         "link_kind": "filing", "published_ist": "2026-12-16T18:00:00+05:30", "date_kind": "published",
         "flag_words": []}]}
    doc, rep = fb.build(raw, "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    assert doc["items"] == []


def test_fuzzy_names_are_never_used_for_a_filing():
    assert fb.EXACT_ROUTES.isdisjoint({"FUZZY", "UNRESOLVED", "NOT_IN_NSE_EQUITY_LIST"})
    assert fb.company_of("Synthbeta Limited - Ex-Date: 18-Dec-2026") == "Synthbeta Limited"


def test_long_description_keeps_the_keyword_in_the_title():
    long = "Intimation under Regulation 30 " + "regarding various matters " * 20 + "and resignation of statutory auditor"
    t = fb.title_for("Synthalpha Industries Limited", long, "Announcements", "resignation of statutory auditor")
    assert len(t) <= 200 and "resignation of statutory auditor" in t.lower()
    assert t.startswith("Synthalpha Industries Limited - ")


def test_the_full_description_decides_not_the_cut_title():
    """Audit 21 Dec 2026 (06-3): the 200-character title loses 'has sought clarification' / 'denies'."""
    def one(desc):
        raw = {"feeds": {"Announcements": "ok"}, "items": [
            {"feed": "Announcements", "title": "Synthbeta Limited", "description": desc, "link": AUD[3],
             "link_kind": "filing", "published_ist": "2026-12-16T18:00:00+05:30", "date_kind": "published"}]}
        doc, _ = fb.build(raw, "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
        assert rf_filings.check_doc(doc) == []
        (it,) = doc["items"]
        return it, _levels(doc["items"])[("SYNBETA", "auditor_resignation")]
    long = "the statutory auditors of the Company have resigned with immediate effect" + ", as set out in the letter" * 9
    it, level = one(f"The Exchange has sought clarification from Synthbeta Limited with respect to the recent news item "
                    f"captioned on several portals this morning, published after market hours on the previous "
                    f"trading day and repeated since by the other business channels and newspapers, that {long}")
    assert "clarification" not in it["title"] and it["text_status"] == "clarification" and "confirms" not in it
    assert level == rules.SUSPECTED
    it, level = one("Intimation under Regulation 30 of the listing regulations read with the master circular; " * 3 + long)
    assert "..." in it["title"] and it["confirms"] == "full_text" and level == rules.CONFIRMED
    # a file that is not the runner's own cannot carry the answer
    doc = {"mode": "claude_digest", "items": [it]}
    assert _levels(rf_filings.items_from([doc]))[("SYNBETA", "auditor_resignation")] == rules.SUSPECTED


# ---------------------------------------------------------------- the three fetch times (G119)
def test_target_date_and_window():
    def tw(slot, now):
        d = fb.target_date(slot, now, HOL)
        return d.isoformat(), fb.window_start(d, HOL).isoformat(timespec="minutes")
    # audit 21 Dec 2026 (06-4): from morning_from (D215) of the session before when its morning fetch is not on record (was 15:30,
    # which left every filing made in market hours in no file)
    assert tw("evening", EVENING) == ("2026-12-17", "2026-12-16T08:00+05:30")
    assert tw("late", LATE) == ("2026-12-17", "2026-12-16T08:00+05:30")
    assert tw("late", dt.datetime(2026, 12, 17, 0, 40, tzinfo=IST)) == ("2026-12-17", "2026-12-16T08:00+05:30")
    assert tw("morning", MORNING) == ("2026-12-17", "2026-12-16T08:00+05:30")
    fri = dt.datetime(2026, 12, 18, 19, 40, tzinfo=IST)
    assert tw("evening", fri) == ("2026-12-21", "2026-12-18T08:00+05:30")     # Friday evening -> Monday's file
    thu = dt.datetime(2026, 12, 24, 23, 44, tzinfo=IST)
    assert tw("late", thu) == ("2026-12-28", "2026-12-24T08:00+05:30")        # 25 Dec is an NSE holiday
    with pytest.raises(ValueError):
        fb.target_date("noon", MORNING, HOL)


def test_window_starts_at_the_previous_sessions_morning_fetch():
    def r(at, target="2026-12-16", slot="morning", state="ok", published=True):
        return {"slot": slot, "target_date": target, "fetched_at_ist": at, "published": published,
                "feeds": {"Announcements": {"state": state}}}
    thu = dt.date(2026, 12, 17)
    def ws(*recs):
        return fb.window_start(thu, HOL, recs).isoformat(timespec="minutes")
    assert ws(r("2026-12-16T10:22:14+05:30"), r("2026-12-16T09:45:00+05:30")) == "2026-12-16T09:45+05:30"
    # a failed or unpublished fetch read nothing for sure; another day's or slot's fetch is not this one
    assert ws(r("2026-12-16T09:45:00+05:30", state="failed"), r("2026-12-16T09:46:00+05:30", published=False),
              r("2026-12-15T10:00:00+05:30"), r("2026-12-16T09:47:00+05:30", slot="late")) == "2026-12-16T08:00+05:30"


@pytest.fixture
def remote(tmp_path):
    rem = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(rem)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(rem), str(clone)], check=True, capture_output=True)
    (clone / "README.txt").write_text("synthetic")
    for a in (["add", "README.txt"], ["-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "init"],
              ["push", "-q", "origin", "HEAD"]):
        subprocess.run(["git", *a], cwd=str(clone), check=True, capture_output=True)
    return rem, clone


def show(rem, path):
    r = subprocess.run(["git", "show", f"filings-facts:{path}"], cwd=str(rem), capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def tree(rem):
    return sorted(subprocess.run(["git", "ls-tree", "-r", "--name-only", "filings-facts"], cwd=str(rem),
                                 capture_output=True, text=True).stdout.split())


def run_slot(clone, slot, now, b, cfg=None, **kw):
    c = dict(cfg or CFG, retries=0)
    return fb.run(slot, now=now, cfg=c, opener=opener_for(b), repo=clone, sleep=lambda s: None, holidays=HOL,
                  resolve=resolve, names=NAMES, run_id=f"r-{slot}", **kw)


def test_seen_set_merges_evening_late_and_morning(remote):
    rem, clone = remote
    # evening (19:35): the auditor resignation of 18:05 and one undated encumbrance item
    assert run_slot(clone, "evening", EVENING, bodies((AUD, BOARD), (ENC1,)))[0] == 0
    # ~23:43: a pledge filed at 22:10; the encumbrance item is already known (seen-set) and not new again
    assert run_slot(clone, "late", LATE, bodies((AUD, BOARD, PLEDGE), (ENC1,)))[0] == 0
    # morning: NSE's Announcements feed now holds only Thursday's items (AUD and PLEDGE dropped); one new
    # encumbrance item
    code, rep = run_slot(clone, "morning", MORNING, bodies((), (ENC2, ENC1)))
    assert code == 0 and rep["published"] is True
    doc = json.loads(show(rem, "runner/2026-12-17/filings_2026-12-17.json"))
    assert rf_filings.check_doc(doc) == [] and doc["mode"] == "runner_rss"
    got = sorted((i["symbol"], i["type"], i["published_ist"]) for i in doc["items"])
    assert got == [("SYNALPHA", "auditor_resignation", "2026-12-16T18:05:00+05:30"),
                   ("SYNBETA", "pledge_increase", "2026-12-17T10:33:00+05:30"),
                   ("SYNDELTA", "pledge_increase", "2026-12-16T22:10:00+05:30"),
                   ("SYNGAMMA", "pledge_increase", "2026-12-16T19:35:00+05:30")]      # ENC1 once, at the evening
    recs = [json.loads(x) for x in show(rem, "runner/proof.log").splitlines()]
    assert [(r["slot"], r["target_date"], r["published"]) for r in recs] == [
        ("evening", "2026-12-17", True), ("late", "2026-12-17", True), ("morning", "2026-12-17", True)]
    assert recs[1]["feeds"]["Reason For Encumbrance"] == {"state": "undated", "window_items": 0, "new_items": 0}
    assert recs[1]["feeds"]["Announcements"]["new_items"] == 1                       # only the pledge is new
    assert recs[2]["feeds"]["Reason For Encumbrance"]["new_items"] == 1
    assert recs[2]["facts_items"] == 4 and recs[2]["facts_new"] == 1 and recs[2]["mode"] == "proof"
    state = json.loads(show(rem, "runner/state.json"))
    assert len(state["seen"]["Reason For Encumbrance"]) == 2
    # proof mode: the engine's edition (top-level <date>/ and runs.log) is untouched
    assert tree(rem) == ["runner/2026-12-17/filings_2026-12-17.json", "runner/proof.log", "runner/state.json",
                         "website/vercel.json"]


def test_a_filing_made_in_market_hours_or_on_a_saturday_is_in_the_next_file(remote):
    rem, clone = remote
    link = "https://nsearchives.nseindia.in/corporate/SYN_%s.pdf"
    noon = ("Synthalpha Industries Limited", "Resignation of Statutory Auditor", "16-Dec-2026 11:30:00", link % "noon")
    assert run_slot(clone, "morning", dt.datetime(2026, 12, 16, 9, 45, tzinfo=IST), bodies(()))[0] == 0
    code, rep = run_slot(clone, "evening", EVENING, bodies((noon,)))
    assert rep["since"] == "2026-12-16T09:45+05:30"
    doc = json.loads(show(rem, "runner/2026-12-17/filings_2026-12-17.json"))
    assert [(i["symbol"], i["published_ist"][:16]) for i in doc["items"]] == [("SYNALPHA", "2026-12-16T11:30")]
    sat = ("Synthbeta Limited", "Resignation of Statutory Auditor", "19-Dec-2026 12:00:00", link % "sat")
    assert run_slot(clone, "late", dt.datetime(2026, 12, 19, 18, 0, tzinfo=IST), bodies((sat,)))[0] == 0
    doc = json.loads(show(rem, "runner/2026-12-21/filings_2026-12-21.json"))
    assert [i["symbol"] for i in doc["items"]] == ["SYNBETA"]


def test_proof_mode_keeps_the_engine_on_the_claude_edition(remote, tmp_path):
    rem, clone = remote
    assert run_slot(clone, "morning", MORNING, bodies((AUD,), ()))[0] == 0
    co = tmp_path / "co"
    subprocess.run(["git", "clone", "-q", "--branch", "filings-facts", str(rem), str(co)], check=True,
                   capture_output=True)
    docs, st = rf_filings.load_window(co, MORNING, 30)
    assert docs == [] and st["state"] == "MISSING"           # the runner's proof files are not read by the engine
    assert health_report.filings_runs((co / "runs.log").read_text() if (co / "runs.log").exists() else "") == []


def test_source_mode_publishes_the_edition_and_a_runs_log_line(remote):
    rem, clone = remote
    cfg = json.loads(json.dumps(CFG))
    cfg["runner_route"]["mode"] = "source"
    assert run_slot(clone, "morning", MORNING, bodies((AUD,), ()), cfg=cfg)[0] == 0
    doc = json.loads(show(rem, "2026-12-17/filings_2026-12-17.json"))
    assert doc["mode"] == "runner_rss" and doc["items"][0]["symbol"] == "SYNALPHA"
    lines = health_report.filings_runs(show(rem, "runs.log"))
    # audit 21 Dec 2026 (06-5): only the morning fetch ran, so the file says so (this test had pinned OK here)
    assert lines == [{"date": "2026-12-17", "status": "PARTIAL", "failed": ["evening fetch", "late fetch"]}]
    assert "runner_rss" in show(rem, "runs.log")
    assert json.loads(show(rem, "runner/proof.log").splitlines()[0])["mode"] == "source"


def _source():
    cfg = json.loads(json.dumps(CFG))
    cfg["runner_route"]["mode"] = "source"
    return cfg


def test_a_failed_or_missing_fetch_is_partial_not_checked_today(remote, tmp_path):
    """06-5: the published file carried only the last fetch's feed states."""
    rem, clone = remote

    def state(name):
        co = tmp_path / name
        subprocess.run(["git", "clone", "-q", "--branch", "filings-facts", str(rem), str(co)], check=True,
                       capture_output=True)
        st = rf_filings.load_window(co, MORNING, 30)[1]
        return st["state"], st["failed_feeds"]
    bad = bodies(())
    bad[URL["Announcements"]] = TimeoutError("timed out")
    night = dt.datetime(2026, 12, 17, 3, 36, tzinfo=IST)
    run_slot(clone, "evening", EVENING, bad, cfg=_source())
    run_slot(clone, "late", night, bodies(()), cfg=_source())
    run_slot(clone, "morning", MORNING, bodies(()), cfg=_source())
    # NSE's feed was reset at midnight, so the fetch of 03:36 is no late fetch of that evening (audit 1, R3)
    assert state("a") == ("PARTIAL", ["late fetch", "Announcements on 2026-12-16"])
    doc = json.loads(show(rem, "2026-12-17/filings_2026-12-17.json"))
    assert list(doc["coverage"]) == ["evening", "late", "morning"]
    assert doc["coverage"]["evening"]["feeds"]["Announcements"] == "failed"
    assert health_report.filings_runs(show(rem, "runs.log"))[-1] == {
        "date": "2026-12-17", "status": "PARTIAL", "failed": ["late fetch", "Announcements on 2026-12-16"]}


def _state(rem, dest, now, mode="source"):
    """The engine's view of the branch: (red-flag items, events by symbol, status)."""
    from decision import redfeed
    subprocess.run(["git", "clone", "-q", "--branch", "filings-facts", str(rem), str(dest)], check=True,
                   capture_output=True)
    docs, st = rf_filings.load_window(dest, now, 30)
    ev, _ = redfeed.load_events(dest, now, mode=mode, holidays=HOL)
    return {(i["symbol"], i["type"]) for i in rf_filings.items_from(docs)}, set(ev or {}), st


@pytest.mark.parametrize("flip", range(5), ids=["before", "after-evening", "after-late", "after-morning", "after-next-evening"])
def test_the_switch_to_source_at_any_time_loses_nothing(remote, tmp_path, flip):
    """06-7: runner_route.mode goes proof -> source between two fetches; the red flags, the undated pledge items and
    the dated board meetings of the fetches made before it stay readable for the engine (no switch is made here)."""
    rem, clone = remote
    link = "https://nsearchives.nseindia.in/corporate/SYN_%s.pdf"
    fri = lambda h, m: dt.datetime(2026, 12, 18, h, m, tzinfo=IST)  # noqa: E731
    default = ("Synthbeta Limited", "Default in payment of interest on debentures", "17-Dec-2026 18:00:00", link % "def")
    b1 = bodies((AUD,), (ENC1,))
    b1[URL["Board Meetings"]] = rss(BM_RESULTS)
    b4 = bodies((default,), (ENC1,))
    b4[URL["Board Meetings"]] = rss(BM_PLAIN17)
    steps = [("evening", EVENING, b1), ("late", LATE, bodies((AUD, PLEDGE), (ENC1,))), ("morning", MORNING, bodies((), (ENC1,))),
             ("evening", dt.datetime(2026, 12, 17, 19, 30, tzinfo=IST), b4), ("morning", fri(9, 45), bodies((), (ENC1,)))]
    for i, (slot, now, b) in enumerate(steps):
        assert run_slot(clone, slot, now, b, cfg=_source() if i >= flip else None)[0] == 0
    items, events, _ = _state(rem, tmp_path / "co", fri(10, 30))
    want = {("SYNBETA", "debt_default_or_downgrade")}
    if flip <= 2:                      # from the switch on the runner's file is the engine's; before it the Claude edition
        want |= {("SYNALPHA", "auditor_resignation"), ("SYNGAMMA", "pledge_increase"), ("SYNDELTA", "pledge_increase")}
    assert want <= items
    assert events == {"SYNBETA", "SYNDELTA"}                                       # every notice, whenever the switch


def test_the_runners_edition_keeps_the_claude_items_and_is_not_overwritten(remote, tmp_path, capsys):
    from news import filings_mode
    rem, clone = remote
    day = "2026-12-17"
    f = tmp_path / "in.json"
    item = {"symbol": "TITAN", "company": "Titan Company Limited", "type": "pledge_increase", "title": "Titan - pledge created",
            "link": "https://nsearchives.nseindia.com/corporate/t.pdf", "published_ist": "2026-12-17T09:00:00+05:30",
            "summary": "SYNTHETIC: a pledge was created.", "source": "NSE-RSS Announcements", "confirms": "full_text"}
    f.write_text(json.dumps({"date": day, "items": [item], "feeds": {"Announcements": "ok"}}))
    assert filings_mode.publish(f, day, repo=clone, now=MORNING, sleep=lambda s: None) == 0
    assert run_slot(clone, "morning", MORNING, bodies((AUD,)), cfg=_source())[0] == 0
    doc = json.loads(show(rem, f"{day}/filings_{day}.json"))
    assert doc["mode"] == "runner_rss" and {i["symbol"] for i in doc["items"]} == {"TITAN", "SYNALPHA"}
    assert "confirms" not in next(i for i in doc["items"] if i["symbol"] == "TITAN")
    capsys.readouterr()
    assert filings_mode.publish(f, day, repo=clone, now=MORNING, sleep=lambda s: None) == 0
    assert "runner's edition" in capsys.readouterr().out
    assert json.loads(show(rem, f"{day}/filings_{day}.json")) == doc


def test_coverage_rules():
    day = dt.date(2026, 12, 17)

    def r(slot, at, st="ok"):
        return {"slot": slot, "target_date": "2026-12-17", "fetched_at_ist": at + ":00+05:30", "published": True,
                "feeds": {"Announcements": {"state": st}}}
    def gaps(*recs):
        return fb.coverage(day, list(recs))[1]
    ev, late, mo = "2026-12-16T19:35", "2026-12-16T23:20", "2026-12-17T09:45"
    assert gaps(r("evening", ev), r("late", late), r("morning", mo)) == []
    assert gaps(r("evening", ev), r("late", late)) == ["morning fetch"]     # until the morning has run
    assert gaps(r("evening", ev), r("morning", mo)) == ["late fetch"]
    assert gaps(r("late", "2026-12-17T03:36"), r("morning", mo)) == ["evening fetch", "late fetch"]      # audit 1 (R3)
    # the late fetch of the same day read the whole day again: nothing is lost
    assert gaps(r("evening", ev, "failed"), r("late", late), r("morning", mo)) == []
    assert gaps(r("late", late), r("morning", mo)) == []
    # a Sunday run is not Monday's morning fetch
    mon = {**r("morning", "2026-12-20T10:21"), "target_date": "2026-12-21"}
    assert "morning fetch" in fb.coverage(dt.date(2026, 12, 21), [mon])[1]


def test_a_source_run_that_is_not_published_is_an_error_and_exit_1(remote, capsys):
    rem, clone = remote

    def runner(cmd, cwd, **kw):
        if "push" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "rejected")
        return subprocess.run(cmd, cwd=cwd, **kw)
    code, rep = run_slot(clone, "morning", MORNING, bodies((AUD,)), cfg=_source(), runner=runner)
    assert code == 1 and rep["published"] is False and "::error::" in capsys.readouterr().out


def test_unknown_mode_fails_safe_to_proof():
    assert fb.runner_mode({"runner_route": {"mode": "sourc"}}) == "proof"
    assert fb.runner_mode({}) == "proof"


def test_the_committed_switch_is_source_with_both_route_dates_moved_together():
    """RU-3 (Jay, D160): from the evening of Wed 23 Dec 2026 GitHub is the source, without waiting for gate P4."""
    cfg = json.loads((fb.ENGINE / "config" / "nse_filings_feeds.json").read_text(encoding="utf-8"))
    route = cfg["route_expected"]
    assert fb.runner_mode(cfg) == "source"
    assert route["claude_filings_step"]["last_expected_day"] == "2026-12-23"
    assert route["github_runner"] == {"first_day": "2026-12-24", "last_expected_day": None}
    fail = cfg["runner_route"]["proof_rule"]["fail"]                       # 10-2: P4 is counted, it blocks nothing
    assert "D160" in fail and "blocks nothing" in fail and "stays the source" not in fail


def test_failed_feed_is_a_warning_in_proof_mode(remote, capsys):
    rem, clone = remote
    b = bodies((AUD,), ())
    b[URL["Board Meetings"]] = TimeoutError("timed out")
    code, rep = run_slot(clone, "evening", EVENING, b)
    assert code == 0 and rep["published"] is True
    out = capsys.readouterr().out
    assert "::warning::" in out and "Board Meetings" in out
    rec = json.loads(show(rem, "runner/proof.log").splitlines()[-1])
    assert rec["feeds"]["Board Meetings"]["state"] == "failed"


def test_push_rejected_is_retried_from_a_fresh_fetch(remote):
    rem, clone = remote
    state, sleeps = {"n": 0}, []

    def runner(cmd, cwd, **kw):
        if "push" in cmd:
            state["n"] += 1
            if state["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, "", "! [rejected] filings-facts (fetch first)")
        return subprocess.run(cmd, cwd=cwd, **kw)
    c = dict(CFG, retries=0)
    code, rep = fb.run("morning", now=MORNING, cfg=c, opener=opener_for(bodies((AUD,), ())), repo=clone,
                       sleep=sleeps.append, holidays=HOL, resolve=resolve, names=NAMES, runner=runner)
    assert code == 0 and state["n"] == 2 and sleeps == [fb.PUSH_RETRY_SLEEP_S]
    assert show(rem, "runner/2026-12-17/filings_2026-12-17.json")


def test_publish_refuses_extra_files(remote):
    rem, clone = remote

    def runner(cmd, cwd, **kw):
        if cmd[1:3] == ["add", "-A"]:
            (Path(cwd) / "runner" / "raw_feed.xml").write_text("SYNTHETIC filing text")
        return subprocess.run(cmd, cwd=cwd, **kw)
    c = dict(CFG, retries=0)
    code, rep = fb.run("morning", now=MORNING, cfg=c, opener=opener_for(bodies((AUD,), ())), repo=clone,
                       sleep=lambda s: None, holidays=HOL, resolve=resolve, names=NAMES, runner=runner)
    assert rep["published"] is False and tree(rem) == []
    assert code == 0                                       # proof mode: a warning, never a red run


# ---------------------------------------------------------------- the P4 proof rule (decided now)
def rec(day, slot, *, failed=(), published=True, at=None):
    """at = the fetch time; default: 19:21 / 23:20 on the evening of the session before `day`, or 10:22 on `day`."""
    feeds = {n: {"state": "failed" if n in failed else "ok", "window_items": 1, "new_items": 0} for n in URL}
    if at is None:
        eve = fb.window_start(dt.date.fromisoformat(day), HOL).date().isoformat()
        at = {"evening": f"{eve}T19:21:00", "late": f"{eve}T23:20:00", "morning": f"{day}T10:22:00"}[slot] + "+05:30"
    return {"target_date": day, "slot": slot, "published": published, "feeds": feeds, "fetched_at_ist": at}


def full(day, **kw):
    return [rec(day, s, **kw) for s in fb.SLOTS]


def test_proof_passes_after_three_clean_weekdays():
    """Jay's fast track (18 Dec 2026, D135): gate P4 = 3 NSE sessions in a row (was 5, D108), judged Mon 21 Dec."""
    days = ["2026-12-17", "2026-12-18", "2026-12-21"]
    recs = [r for d in days for r in full(d)]
    v = fb.judge_proof(recs, holidays=HOL, now=dt.datetime(2026, 12, 21, 10, 45, tzinfo=IST))
    assert v["verdict"] == "PASS" and v["passed_days"] == days and v["needed"] == 3
    v2 = fb.judge_proof(recs[:-3], holidays=HOL, now=dt.datetime(2026, 12, 18, 20, 0, tzinfo=IST))
    assert v2["verdict"] == "IN_PROGRESS" and v2["streak"] == 2


def test_proof_rule_in_the_config_is_three_sessions():
    import json
    rule = json.loads((fb.ENGINE / "config" / "nse_filings_feeds.json").read_text(encoding="utf-8"))["runner_route"]["proof_rule"]
    assert rule["days"] == 3 and "3 consecutive NSE sessions" in rule["pass"] and "D135" in rule["pass"]


def test_proof_restarts_on_a_failed_feed_or_a_missing_fetch():
    recs = full("2026-12-17") + full("2026-12-18", failed=("Announcements",)) + full("2026-12-21")
    v = fb.judge_proof(recs, holidays=HOL, now=dt.datetime(2026, 12, 21, 12, 0, tzinfo=IST))
    assert v["verdict"] == "IN_PROGRESS" and v["streak"] == 1 and v["restarts"] == 1
    bad = next(d for d in v["days"] if d["date"] == "2026-12-18")
    assert bad["ok"] is False and "Announcements" in bad["why"]
    recs = full("2026-12-17") + [rec("2026-12-18", "evening"), rec("2026-12-18", "morning")]   # no late fetch
    v = fb.judge_proof(recs, holidays=HOL, now=dt.datetime(2026, 12, 18, 12, 0, tzinfo=IST))
    assert v["streak"] == 0 and "late" in next(d for d in v["days"] if d["date"] == "2026-12-18")["why"]
    recs = full("2026-12-17") + [rec("2026-12-18", s, published=(s != "morning")) for s in fb.SLOTS]
    v = fb.judge_proof(recs, holidays=HOL, now=dt.datetime(2026, 12, 18, 12, 0, tzinfo=IST))
    assert v["streak"] == 0


@pytest.mark.parametrize("slot", ["evening", "late"])
def test_proof_counts_an_evening_or_late_fetch_only_before_midnight(slot):
    """Audit findings 08-2 / 10-1: NSE's feed drops the evening's filings at midnight. The real late fetches of 17-19 Dec
    2026 came at 05:35, 03:36 and 03:29 IST and saw 5, 3 and 5 items, yet the day passed."""
    now = dt.datetime(2026, 12, 18, 12, 0, tzinfo=IST)
    others = [rec("2026-12-18", s) for s in fb.SLOTS if s != slot]
    after = rec("2026-12-18", slot, at="2026-12-18T03:36:00+05:30")
    v = fb.judge_proof(others + [after], holidays=HOL, now=now)
    day = next(d for d in v["days"] if d["date"] == "2026-12-18")
    assert day["ok"] is False and f"no {slot} fetch before midnight" in day["why"] and v["streak"] == 0
    # one before midnight counts, also beside an after-midnight one; a record without a readable time does not
    assert fb.judge_proof(others + [after, rec("2026-12-18", slot)], holidays=HOL, now=now)["streak"] == 1
    assert fb.judge_proof(others + [rec("2026-12-18", slot, at="?")], holidays=HOL, now=now)["streak"] == 0
    # Friday's evening serves Monday: a fetch in the small hours of Saturday is after midnight too
    mon = [rec("2026-12-21", s) for s in fb.SLOTS if s != slot] + [rec("2026-12-21", slot, at="2026-12-19T03:29:00+05:30")]
    assert fb.judge_proof(mon, holidays=HOL, now=dt.datetime(2026, 12, 21, 12, 0, tzinfo=IST))["streak"] == 0


def test_proof_day_in_progress_is_pending_not_failed():
    recs = full("2026-12-17") + [rec("2026-12-18", "evening")]
    v = fb.judge_proof(recs, holidays=HOL, now=dt.datetime(2026, 12, 17, 20, 0, tzinfo=IST))
    assert v["streak"] == 1 and v["restarts"] == 0
    assert next(d for d in v["days"] if d["date"] == "2026-12-18")["ok"] is None


def test_stale_source_and_quiet_are_not_faults_for_the_proof():
    r = rec("2026-12-17", "evening")
    r["feeds"]["Financial Results"]["state"] = "stale_source"
    r["feeds"]["Board Meetings"]["state"] = "quiet"
    r["feeds"]["Reason For Encumbrance"]["state"] = "undated"
    v = fb.judge_proof([r, rec("2026-12-17", "late"), rec("2026-12-17", "morning")], holidays=HOL,
                       now=dt.datetime(2026, 12, 17, 12, 0, tzinfo=IST))
    assert v["streak"] == 1


# ---------------------------------------------------------------- MODE, workflows, CLAUDE.md rule 3
def test_runner_mode_is_a_valid_filings_mode():
    assert rf_filings.RUNNER_MODE == "runner_rss" and set(rf_filings.MODES) == {"claude_digest", "runner_rss"}
    doc = rf_filings.build_doc("2026-12-17", [], {"Announcements": "ok"}, MORNING, mode="runner_rss")
    assert rf_filings.check_doc(doc) == [] and doc["note"] == rf_filings.RUNNER_NOTE
    assert rf_filings.check_doc({**doc, "mode": "other"})
    assert rf_filings.build_doc("2026-12-17", [], {}, MORNING)["mode"] == "claude_digest"   # the Claude default


WF = REPO / ".github" / "workflows"


def test_filings_fetch_workflow_is_the_light_evening_job():
    t = (WF / "filings_fetch.yml").read_text(encoding="utf-8")
    assert 'cron: "23 16 * * *"' in t and "workflow_dispatch:" in t        # 08-2: own evening slots, timer first
    assert "runs-on: ubuntu-slim" in t and "timeout-minutes: 5" in t
    assert re.search(r"^permissions:\n  contents: read", t, re.M)               # read-only by default
    fetch, rest = t.split("\n  rbi:\n")                                            # audit 1 (P1-12): job rbi writes redflag-archive
    rbi, headlines = rest.split("\n  headlines:\n")                                # last audit 1 (LA09-3): job headlines writes news-feeds
    assert fetch.count("contents: write") == rbi.count("contents: write") == headlines.count("contents: write") == 1 and "actions: write" not in t
    assert 'python3 engine/news/filings_build.py run --slot "$SLOT" --publish' in t
    assert "workflow_run" not in t.split("\non:\n")[1].split("\npermissions:")[0]      # never waits for the price job
    assert "${{ secrets." not in t and "HEAD:main" not in t
    assert re.search(r"uses: actions/checkout@[0-9a-f]{40} # v\d", t)      # I3: the shape, so a Dependabot bump stays green


def test_daily_run_fetches_before_the_data_branch_checkout():
    t = (WF / "daily_run.yml").read_text(encoding="utf-8")
    i = t.index("- name: NSE filings on the runner (RU-2")
    assert i < t.index("- name: Check out data branches into .data/")
    blk = t[i:t.index("- name: Check out data branches into .data/")]
    assert "if: env.MODE == 'morning'" in blk              # Jay, 22 Dec 2026 (10b): no fetch in the evening run
    assert "continue-on-error: true" in blk and "timeout-minutes: 5" in blk
    assert 'python engine/news/filings_build.py run --slot "$MODE" --publish' in blk
    assert "set -o pipefail" in blk                          # 06-5: tee must not hide exit 1


def test_claude_md_rule_3_names_the_runner_fetch():
    text = " ".join((REPO / "CLAUDE.md").read_text(encoding="utf-8").split())
    rule3 = text.split("3. Allowed data sources")[1].split(" 4. ")[0]
    assert "nsearchives.nseindia.com" in rule3 and "RU-2" in rule3 and "D82" in rule3


# ---------------------------------------------------------------- NR-2 / G173: dated board-meeting events
# SYNTHETIC wording. NSE's real Board Meetings <description> text has NOT been read yet (the runner keeps no raw feed
# text, the probe records keep titles only, and this session could not reach nsearchives): these items test the
# parser's rules - a date tied to the word "meeting" is the meeting date, a period-end / letter date never is, and a
# text without such a date is skipped with its reason. The first live runner files show how the real text parses.
def bm(company, desc, pub, n):
    return (company, desc, pub, f"https://nsearchives.nseindia.in/corporate/SYN_{n}_16122026_bm.pdf")


BM_RESULTS = bm("Synthbeta Limited", "Synthbeta Limited has informed the Exchange about Board Meeting to be held on "
                "22-Dec-2026 to consider the financial results for the quarter ended 30-Sep-2026", "16-Dec-2026 17:20:00", 1)
BM_PLAIN = bm("Synthdelta Limited", "Board meeting scheduled on December 21, 2026 to consider a bonus issue",
              "16-Dec-2026 18:00:00", 2)
BM_PLAIN17 = ("Synthdelta Limited", "Board meeting scheduled on December 28, 2026 to consider a bonus issue",
              "17-Dec-2026 18:00:00", "https://nsearchives.nseindia.in/corporate/SYN_7_17122026_bm.pdf")
BM_NODATE = bm("Synthgamma Limited", "Prior intimation of board meeting under Regulation 29", "16-Dec-2026 18:10:00", 3)
BM_LETTER = bm("Synthalpha Industries Limited", "Board meeting intimation dated 16-Dec-2026 under Regulation 29",
               "16-Dec-2026 18:20:00", 4)
BM_TWO = bm("Synthbeta Limited", "Board meeting on 21/12/2026 or on 23/12/2026 as the chair decides",
            "16-Dec-2026 18:30:00", 5)
BM_UNKNOWN = bm("Unlistedco Private Limited", "Board meeting to be held on 22-Dec-2026", "16-Dec-2026 18:40:00", 6)


def raw_board(*items):
    b = bodies((AUD,))
    b[URL["Board Meetings"]] = rss(*items)
    return ff.run("2026-12-17", SINCE, dict(CFG, retries=0), opener=opener_for(b), sleep=lambda s: None, prev=None,
                  now=EVENING)


def test_meeting_date_rules():
    md = fb.meeting_date
    assert md("Board Meeting to be held on 22-Dec-2026 for results of the quarter ended 30-Sep-2026")[:2] == \
        ("2026-12-22", None)
    assert md("BOARD MEETING DATE: 05/01/2027|PURPOSE: Financial Results")[:2] == ("2027-01-05", None)   # day first
    assert md("meeting scheduled on Monday, December 21, 2026")[:2] == ("2026-12-21", None)
    assert md("Board meeting on 21st December 2026")[:2] == ("2026-12-21", None)
    assert md("Prior intimation of board meeting")[:2] == (None, "NO_DATE_IN_TEXT")
    assert md("Board meeting intimation dated 16-Dec-2026")[:2] == (None, "DATE_NOT_TIED_TO_MEETING")
    assert md("Results for the quarter ended 30-Sep-2026")[:2] == (None, "DATE_NOT_TIED_TO_MEETING")
    assert md("Board meeting on 21/12/2026 or on 23/12/2026")[:2] == (None, "AMBIGUOUS_MEETING_DATE")
    assert md("Board meeting on 31-02-2026")[:2] == (None, "NO_DATE_IN_TEXT")             # not a calendar date
    assert md("")[:2] == (None, "NO_DESCRIPTION")


def test_board_meeting_events_are_separate_from_red_flags():
    raw = raw_board(BM_RESULTS, BM_PLAIN, BM_NODATE, BM_LETTER, BM_TWO, BM_UNKNOWN)
    doc, rep = fb.build(raw, "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    assert rf_filings.check_doc(doc) == [] and fb.check_events(doc) == []
    # never a red flag on its own: the items stay the red-flag facts (the auditor resignation only)
    assert [(i["symbol"], i["type"]) for i in doc["items"]] == [("SYNALPHA", "auditor_resignation")]
    ev = {(e["symbol"], e["kind"], e["meeting_date"]) for e in doc["events"]}
    assert ev == {("SYNBETA", "RESULTS", "2026-12-22"), ("SYNDELTA", "BOARD_MEETING", "2026-12-21")}
    e = next(e for e in doc["events"] if e["symbol"] == "SYNBETA")
    assert e["link"] == BM_RESULTS[3] and e["feed_date"] == "2026-12-16T17:20:00+05:30"
    assert e["source"] == "NSE-RSS Board Meetings" and e["date_text"] == "22-Dec-2026"
    assert len(e["summary"].split()) <= 40 and "SYNTHETIC" not in e["summary"]
    # a meeting date the text does not give is skipped with its reason, never guessed
    sk = {(s["company"], s["reason"]) for s in doc["events_skipped"]}
    assert sk == {("Synthgamma Limited", "NO_DATE_IN_TEXT"), ("Synthalpha Industries Limited", "DATE_NOT_TIED_TO_MEETING"),
                  ("Synthbeta Limited", "AMBIGUOUS_MEETING_DATE"), ("Unlistedco Private Limited", "UNRESOLVED")}
    assert next(s for s in doc["events_skipped"] if s["reason"] == "UNRESOLVED")["symbol"] is None
    assert next(s for s in doc["events_skipped"] if s["reason"] == "NO_DATE_IN_TEXT")["symbol"] == "SYNGAMMA"
    assert rep["events"] == 2 and rep["events_skipped"] == 4
    # no NSE description text beyond the date words is published
    blob = json.dumps(doc)
    assert "has informed the Exchange" not in blob and "Regulation 29" not in blob


def test_events_are_kept_across_fetches(remote):
    rem, clone = remote
    b = bodies((AUD,))
    b[URL["Board Meetings"]] = rss(BM_RESULTS)
    assert run_slot(clone, "evening", EVENING, b)[0] == 0
    # morning: NSE's feed no longer shows the item; the event published by the evening fetch stays
    code, rep = run_slot(clone, "morning", MORNING, bodies(()))
    assert code == 0
    doc = json.loads(show(rem, "runner/2026-12-17/filings_2026-12-17.json"))
    assert [(e["symbol"], e["meeting_date"]) for e in doc["events"]] == [("SYNBETA", "2026-12-22")]
    recs = [json.loads(x) for x in show(rem, "runner/proof.log").splitlines()]
    assert [(r["events"], r["events_skipped"]) for r in recs] == [(1, 0), (1, 0)]


def test_proof_record_keeps_the_masked_shape_of_each_board_meetings_item(remote):
    # NR-3 (G175): every fetch records the masked shape of the Board Meetings descriptions it read (date-like tokens
    # as 9 / A / a, the one word before each, the rule's verdict) - never any other text of NSE's description
    rem, clone = remote
    b = bodies((AUD,))
    b[URL["Board Meetings"]] = rss(BM_RESULTS, BM_LETTER)
    assert run_slot(clone, "evening", EVENING, b)[0] == 0
    rec = json.loads(show(rem, "runner/proof.log").splitlines()[-1])
    assert sorted((s["verdict"], tuple((t["before"], t["shape"], t["tied"]) for t in s["tokens"]))
                  for s in rec["board_shapes"]) == [
        ("DATE_NOT_TIED_TO_MEETING", (("dated", "99-Aaa-9999", False),)),
        ("PARSED", (("on", "99-Aaa-9999", True), ("ended", "99-Aaa-9999", False)))]
    blob = json.dumps(rec["board_shapes"])
    for word in ("Synthbeta", "informed", "Regulation", "Dec", "2026", "consider"):
        assert word not in blob, word


def test_real_board_meetings_shape_of_17_dec_2026_parses():
    # NR-3 (G175): the runner's first real Board Meetings items (evening fetch of Thu 17 Dec 2026, file for Fri 18 Dec,
    # branch filings-facts runner/): 1 of 4 parsed (PARKHOSPS, date words '22-Dec-2026' = shape 99-Aaa-9999, tied to
    # the meeting), the other 3 skipped as UNRESOLVED (the company name, not the date rule). Fixture from that shape:
    # a DD-Mon-YYYY date right after the meeting words parses, as the live item did.
    day, why, words = fb.meeting_date("Board Meeting to be held on 22-Dec-2026", dt.date(2026, 12, 17))
    assert (day, why, fb._token_shape(words)) == ("2026-12-22", None, "99-Aaa-9999")


def test_check_events_refuses_bad_rows():
    raw = raw_board(BM_RESULTS)
    doc, _ = fb.build(raw, "2026-12-17", resolve=resolve, names=NAMES, now=EVENING)
    assert fb.check_events(doc) == []
    for k, v in (("meeting_date", "22-12-2026"), ("kind", "AGM"), ("link", "http://example.invalid/x"),
                 ("symbol", "bad sym"), ("source", "BSE")):
        bad = json.loads(json.dumps(doc))
        bad["events"][0][k] = v
        assert fb.check_events(bad), k
    bad = json.loads(json.dumps(doc))
    bad["events_skipped"] = [{"company": "X", "reason": "GUESSED"}]
    assert fb.check_events(bad)
    # the Claude edition has no events at all: valid
    assert fb.check_events({k: v for k, v in doc.items() if k not in ("events", "events_skipped")}) == []


# ---------------------------------------------------------------- AR-N44 (Check 2): copies inside one feed
def test_proof_record_counts_distinct_items_and_the_duplicates_dropped(remote):
    """AR-N44: 20 raw Reason For Encumbrance items with 6 distinct ids -> the P4 counts and the summary count 6, and
    the proof record names the 14 copies dropped (D108 (8) proof rule unchanged)."""
    rem, clone = remote
    enc = [(f"Synthdup{i % 6} Limited", f"Holder {i % 6} Private Limited", None, None) for i in range(20)]
    code, rep = run_slot(clone, "evening", EVENING, bodies((), enc))
    assert code == 0 and rep["published"] is True
    rec = json.loads(show(rem, "runner/proof.log").splitlines()[-1])
    assert rec["feeds"]["Reason For Encumbrance"] == {"state": "undated", "window_items": 6, "new_items": 6,
                                                      "duplicates_dropped": 14}
    assert "duplicates_dropped" not in rec["feeds"]["Announcements"]  # no copies -> no key (record shape unchanged)
    assert rec["window_items"] == sum(f["window_items"] for f in rec["feeds"].values())
    doc = json.loads(show(rem, "runner/2026-12-17/filings_2026-12-17.json"))
    assert "duplicates dropped: 14" in doc["feed_notes"]["Reason For Encumbrance"]
    v = fb.judge_proof([rec], holidays=HOL, now=dt.datetime(2026, 12, 17, 9, 0, tzinfo=IST))
    assert v["days"][0]["ok"] is None and "late, morning" in v["days"][0]["why"]   # pending, not failed


# a proof.log as the runner writes it (shape of origin/filings-facts:runner/proof.log, SYNTHETIC values): a failed
# day, then five clean sessions with frozen / quiet / undated feeds, a retry and a weekend in between
def _log_line(day, slot, states, published=True, extra=None):
    feeds = {n: {"state": states.get(n, "ok"), "window_items": 3, "new_items": 1, **(extra or {})} for n in URL}
    return json.dumps({"target_date": day, "slot": slot, "mode": "proof", "published": published, "feeds": feeds,
                       "fetched_at_ist": rec(day, slot)["fetched_at_ist"], "window_items": 18}, sort_keys=True)


def _sample_log(extra=None):
    quiet = {"Financial Results": "stale_source", "Board Meetings": "quiet", "Reason For Encumbrance": "undated"}
    lines = [_log_line("2026-12-17", s, quiet, extra=extra) for s in fb.SLOTS]
    lines.append(_log_line("2026-12-17", "morning", {"Announcements": "failed"}, extra=extra))   # a retry that failed
    for d in ("2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"):
        lines += [_log_line(d, s, quiet, extra=extra) for s in fb.SLOTS]
    return "\n".join(lines) + "\nnot json\n"


# Re-pinned 18 Dec 2026 for Jay's fast track (D135: 3 sessions, was 5 under D108 (8)); the rule is otherwise unchanged:
# the same sample log still restarts once on 17 Dec and passes on the first 3 clean sessions after it.
PROOF_SAMPLE_VERDICT = {"verdict": "PASS", "streak": 3, "restarts": 1, "needed": 3,
                        "passed_days": ["2026-12-18", "2026-12-21", "2026-12-22"]}


def test_proof_check_on_a_sample_log_is_locked_in(tmp_path, capsys):
    """AR-N44 lock-in: the D108 (8) proof-check rule (3 sessions since D135) is unchanged - the same verdict on the same sample log as before
    the fix, and the new per-feed duplicates_dropped count never changes a verdict."""
    for extra in (None, {"duplicates_dropped": 14}):
        p = tmp_path / "proof.log"
        p.write_text(_sample_log(extra), encoding="utf-8")
        assert fb.main(["proof-check", "--log", str(p), "--now", "2026-12-24T12:00:00+05:30"]) == 0
        out = capsys.readouterr().out
        v = json.loads(out[:out.rindex("}") + 1])
        assert {k: v[k] for k in PROOF_SAMPLE_VERDICT} == PROOF_SAMPLE_VERDICT
        assert v["days"][0] == {"date": "2026-12-17", "ok": False, "why": "morning: Announcements failed"}
        assert out.rstrip().endswith("proof-check: PASS (3 of 3 days in a row; 1 restart(s))")


def test_the_texts_about_fetch_times_match_the_workflow_and_the_timer():
    """08-1 / 08-2 (rest): the config, CLAUDE.md rule 3 and the glossary named crons that no longer exist (23:43, 11:07)."""
    wf = (WF / "filings_fetch.yml").read_text(encoding="utf-8")
    timer = (REPO / ".github" / "scripts" / "outside_timer.gs").read_text(encoding="utf-8")
    text = (REPO / "engine" / "config" / "nse_filings_feeds.json").read_text(encoding="utf-8")
    cfg = json.loads(text)["runner_route"]
    crons = re.findall(r'- cron: "([^"]+)"', wf)
    assert crons and all(f"'{c}'" in cfg["fetches"] for c in crons) and "before midnight" in cfg["proof_rule"]["pass"]
    slots = re.findall(r"newTrigger\('filings\w+'\)\.timeBased\(\)\.atHour\((\d+)\)\.nearMinute\((\d+)\)", timer)
    rule3 = (REPO / "CLAUDE.md").read_text(encoding="utf-8").split("3. Allowed data sources")[1].split("\n4. ")[0]
    assert slots == [("21", "30"), ("23", "15")]           # Jay, 22 Dec 2026 (10b): with the morning run three a weekday
    assert "three fetches a weekday" in cfg["fetches"] and "19:40" not in text + rule3 and "20:03" not in text + wf
    for h, m in slots:
        assert f"{h}:{m}" in cfg["fetches"] and f"{h}:{m}" in rule3, (h, m)
    glossary = json.loads((REPO / "website" / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]["run_status_failed"]
    assert "until 15:30 IST" in glossary["definition"] and "outside timer checks" in glossary["definition"]
    for t in (text, rule3, glossary["definition"], (REPO / "engine" / "news" / "filings_fetch.py").read_text(encoding="utf-8")):
        assert "23:43" not in t and "13 18 * * 1-5" not in t and "11:07" not in t


# ---------------------------------------------------------------- G349: a failed fetch never replaces a good one
FORBIDDEN = {f["url"]: OSError("HTTP Error 403: Forbidden") for f in CFG["feeds"]}
FIRST = dt.datetime(2026, 12, 17, 9, 28, tzinfo=IST)
AGAIN = dt.datetime(2026, 12, 17, 10, 22, tzinfo=IST)


def _published(rem, dest, now):
    subprocess.run(["git", "clone", "-q", "--branch", "filings-facts", str(rem), str(dest)], check=True, capture_output=True)
    return (json.loads(show(rem, "2026-12-17/filings_2026-12-17.json")), rf_filings.load_window(dest, now, 30)[1],
            health_report.filings_runs(show(rem, "runs.log"))[-1])


def test_a_403_after_a_good_morning_fetch_keeps_it_and_names_the_time_read_until(remote, tmp_path):
    """24 Dec 2026: all six feeds read at 09:28, then 403 on all six at 10:22 -> the edition fell from OK to PARTIAL."""
    from decision import redfeed, todays_list as tl
    rem, clone = remote
    run_slot(clone, "evening", EVENING, bodies((AUD,)), cfg=_source())
    run_slot(clone, "late", LATE, bodies((AUD,)), cfg=_source())
    run_slot(clone, "morning", FIRST, bodies((AUD,)), cfg=_source())
    run_slot(clone, "morning", AGAIN, FORBIDDEN, cfg=_source())
    doc, st, line = _published(rem, tmp_path / "co", AGAIN)
    assert doc["status"] == "OK" and rf_filings.failed_feeds(doc["feeds"]) == [] and doc["coverage_gaps"] == []
    mo = doc["coverage"]["morning"]
    assert mo["fetched_at_ist"][:16] == "2026-12-17T09:28" and mo["feeds"]["Announcements"] == "ok"
    assert mo["failed_try"] == {"fetched_at_ist": AGAIN.isoformat(timespec="seconds"),
                                "read_until": {n: FIRST.isoformat(timespec="seconds") for n in URL}}
    assert "read until 09:28 IST" in doc["feed_notes"]["Announcements"] and "403" in doc["feed_notes"]["Announcements"]
    assert (st["state"], st["failed_feeds"], line["status"], line["failed"]) == ("OK", [], "OK", [])
    row = redfeed.filings_status({"filings": st})
    note = tl.news_status({"date": "2026-12-17", "papers": []}, None, row, {"status": "ok"})["note"]
    assert row["status"] == "ok" and "NSE filings read until 09:28 IST; the try at 10:22 IST failed" in note
    assert line["read_until"] == "09:28"


def test_only_the_feeds_that_failed_again_keep_their_earlier_time(remote, tmp_path):
    rem, clone = remote
    b = bodies((AUD,))
    b[URL["Insider Trading"]] = OSError("HTTP Error 403: Forbidden")
    for slot, now, x in (("evening", EVENING, bodies(())), ("late", LATE, bodies(())), ("morning", FIRST, bodies(())),
                         ("morning", AGAIN, b)):
        run_slot(clone, slot, now, x, cfg=_source())
    mo = _published(rem, tmp_path / "co", AGAIN)[0]["coverage"]["morning"]
    assert mo["fetched_at_ist"][:16] == "2026-12-17T10:22"
    assert mo["failed_try"]["read_until"] == {"Insider Trading": FIRST.isoformat(timespec="seconds")}


def test_a_morning_that_was_never_read_stays_partial(remote, tmp_path):
    """The evening's good fetch is no morning fetch: NSE's feed starts again at midnight."""
    rem, clone = remote
    run_slot(clone, "evening", EVENING, bodies((AUD,)), cfg=_source())
    run_slot(clone, "late", LATE, bodies((AUD,)), cfg=_source())
    run_slot(clone, "morning", AGAIN, FORBIDDEN, cfg=_source())
    doc, st, line = _published(rem, tmp_path / "co", AGAIN)
    assert doc["status"] == st["state"] == line["status"] == "PARTIAL" and len(st["failed_feeds"]) == 6
    assert "failed_try" not in doc["coverage"]["morning"]


def test_a_good_fetch_after_a_failed_one_clears_it(remote, tmp_path):
    rem, clone = remote
    for slot, now, x in (("evening", EVENING, bodies(())), ("late", LATE, bodies(())), ("morning", FIRST, FORBIDDEN),
                         ("morning", AGAIN, bodies(()))):
        run_slot(clone, slot, now, x, cfg=_source())
    doc, st, _ = _published(rem, tmp_path / "co", AGAIN)
    assert doc["status"] == st["state"] == "OK" and "failed_try" not in doc["coverage"]["morning"]


def test_an_evening_feed_whose_last_read_before_midnight_failed_is_still_a_gap():
    """What was filed between the last good read and midnight is in no later feed: a real gap, never hidden."""
    def r(slot, at, st):
        return {"slot": slot, "target_date": "2026-12-17", "fetched_at_ist": at + ":00+05:30", "published": True,
                "feeds": {"Announcements": {"state": st}}}
    recs = [r("evening", "2026-12-16T21:32", "ok"), r("late", "2026-12-16T23:09", "ok"),
            r("late", "2026-12-16T23:40", "failed"), r("morning", "2026-12-17T09:45", "ok")]
    cov, gaps = fb.coverage(dt.date(2026, 12, 17), recs)
    assert gaps == ["Announcements on 2026-12-16"] and cov["late"]["feeds"]["Announcements"] == "ok"
    # a late fetch of the next day never borrows the day before's good read
    recs = [r("late", "2026-12-16T23:09", "ok"), r("late", "2026-12-17T03:36", "failed")]
    assert fb.coverage(dt.date(2026, 12, 17), recs)[0]["late"]["feeds"]["Announcements"] == "failed"


def _tries(clone, script, **kw):
    """One morning fetch whose feeds answer from `script` (a list of bodies per round); -> (report, sleeps, urls asked)."""
    asked, sleeps = [], []

    def op(req, timeout=None):
        asked.append(req.full_url)
        n = asked.count(req.full_url) - 1
        return opener_for(script[min(n, len(script) - 1)])(req)
    cfg = dict(_source(), retries=0, second_try_after_s=90)
    code, rep = fb.run("morning", now=AGAIN, cfg=cfg, opener=op, repo=clone, sleep=sleeps.append, holidays=HOL,
                       resolve=resolve, names=NAMES, run_id="t", **kw)
    assert code == 0
    return rep, sleeps, asked


def test_one_second_try_after_a_403_reads_only_the_failed_feeds(remote):
    rem, clone = remote
    first = bodies(())
    first[URL["Announcements"]] = OSError("HTTP Error 403: Forbidden")
    rep, sleeps, asked = _tries(clone, [first, bodies((("Synthalpha Industries Limited", "Resignation of Statutory Auditor",
                                                        "17-Dec-2026 09:40:00", AUD[3]),))])
    assert sleeps == [90] and asked.count(URL["Announcements"]) == 2 and len(asked) == 7
    assert rep["feeds"]["Announcements"]["state"] == "ok" and rep["flagged"] == 1
    doc = json.loads(show(rem, "2026-12-17/filings_2026-12-17.json"))
    assert "failed" not in doc["feeds"].values() and "403" not in json.dumps(doc["feed_notes"])


def test_there_is_only_one_second_try_and_none_when_every_feed_was_read(remote):
    _, clone = remote
    rep, sleeps, asked = _tries(clone, [FORBIDDEN])
    assert sleeps == [90] and len(asked) == 12 and rep["status"] == "FAILED"
    rep, sleeps, asked = _tries(clone, [bodies(())])
    assert sleeps == [] and len(asked) == 6


def test_no_second_try_when_the_first_round_took_too_long(remote):
    """The workflow step has 5 minutes; six feeds that time out must not be waited for twice."""
    _, clone = remote
    ticks = iter([0.0, 200.0])
    _, sleeps, asked = _tries(clone, [FORBIDDEN], clock=lambda: next(ticks))
    assert sleeps == [] and len(asked) == 6


def test_the_committed_config_has_the_second_try():
    assert ff.load_config()["second_try_after_s"] == 90
