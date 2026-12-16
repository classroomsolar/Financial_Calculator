"""Step 2D output: red_flags.json must load through build_latest.load_red_flags UNCHANGED and give the
right veto. SYNTHETIC inputs plus the recorded official replies (fixtures/redflags, 7 Dec 2026)."""
import datetime as dt
import json
from pathlib import Path

import pytest

import scoring
from build_latest import load_red_flags
from redflags import company_map, output, rules, run as rf_run, sources

ENGINE = Path(__file__).resolve().parents[1]
FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
SRC = {s["id"]: s for s in CFG["sources"]}
IST = sources.IST
NOW = dt.datetime(2026, 12, 8, 7, 30, tzinfo=IST)
UNI = company_map.Universe.load(FIX / "SYNTHETIC_universe.csv")
UINFO = {"file": "SYNTHETIC_universe.csv", "status": "ok", "symbols": len(UNI)}


def _official_items():
    items = []
    for name, sid in (("sebi_rss_2026-12-07.xml", "sebi_rss"), ("ibbi_public_announcements_2026-12-07.html",
                                                                  "ibbi_public_announcements"),
                      ("rbi_press_releases_2026-12-07.xml", "rbi_press_releases")):
        items += sources.parse((FIX / name).read_text(encoding="utf-8"), SRC[sid])[0]
    return items


FACTS = [  # SYNTHETIC newspaper red flags (Step 2B shape)
    {"type": "guidance_cut", "company": "Synthgamma Power", "symbol": "SYN_GAMMA", "hard_event": False,
     "paper": "ET", "page": 4, "edition_date": "2026-12-08", "copy_check_status": "PASS", "summary": "SYNTHETIC: company cut its volume guidance."},
    {"type": "auditor_resignation", "company": "Synthalpha Steel", "symbol": "SYN_ALPHA", "hard_event": True,
     "paper": "FE", "page": 5, "edition_date": "2026-12-08", "copy_check_status": "PASS", "summary": "SYNTHETIC: statutory auditor resigned."},
    {"type": "insolvency_or_nclt", "company": "International Amusement Limited", "symbol": None, "hard_event": True,
     "paper": "BS", "page": 2, "edition_date": "2026-12-08", "copy_check_status": "PASS", "summary": "SYNTHETIC: insolvency process started."},
]


def _doc(mode="off", facts=FACTS):
    cfg = {**CFG, "newspaper_link_mode": mode}
    return rf_run.build(cfg, now=NOW, official_items=_official_items(), source_status={"sebi_rss": {"status": "ok"}},
                        newspaper_facts=facts, universe=UNI, universe_info=UINFO, synthetic=True)


def _load(doc, tmp_path):
    p = tmp_path / "red_flags.json"
    output.write(doc, p)
    return load_red_flags(p, NOW, 96)


def test_output_loads_through_build_latest_unchanged(tmp_path):
    doc = _doc()
    by_sym, news, status = _load(doc, tmp_path)
    assert status["status"] == "ok" and status["error"] is None          # nothing skipped, no unknown types
    assert len(news) == len(doc["items"]) and doc["items"]
    for it in doc["items"]:
        assert it["link"].startswith("https://") and it["type"] in scoring.ADVERSE_EVENT_TYPES
        assert dt.datetime.fromisoformat(it["published_ist"]).tzinfo is not None
        assert len(it["summary"].split()) <= 40
        assert it["level"] in (rules.SUSPECTED, rules.CONFIRMED) and isinstance(it["evidence"], list)
    assert dt.datetime.fromisoformat(doc["generated_at_ist"]).tzinfo is not None


def test_veto_mapping(tmp_path):
    doc = _doc()
    by_sym, _, _ = _load(doc, tmp_path)
    levels = {(i["symbol"], i["type"]): i["level"] for i in doc["items"]}
    # official items: IBBI insolvency (CONFIRMED, also reported by BS), SEBI Four Season Farms conviction (CONFIRMED),
    # Brightcom person-level order and V-Marc settlement (SUSPECTED)
    assert levels[("SYN_INTAMU", "insolvency_or_nclt")] == rules.CONFIRMED
    assert levels[("SYN_FOURS", "sebi_or_regulator_order")] == rules.CONFIRMED
    assert levels[("SYN_BRIGHT", "sebi_or_regulator_order")] == rules.SUSPECTED
    assert levels[("SYN_VMARC", "sebi_or_regulator_order")] == rules.SUSPECTED
    # every item, SUSPECTED or CONFIRMED, vetoes a BUY through scoring's adverse-event check
    for sym in ("SYN_INTAMU", "SYN_FOURS", "SYN_BRIGHT", "SYN_VMARC"):
        assert scoring._adverse({"feed_available": True, "events": by_sym[sym]}), sym
    assert by_sym["SYN_INTAMU"] == [{"type": "insolvency_or_nclt"}]
    # exemption orders and the voluntary liquidation give no veto
    for sym in ("SYN_CENTUM", "SYN_KIRLFER", "SYN_GREENSQ", "SYN_INDLTD"):
        assert sym not in by_sym
    intamu = next(i for i in doc["items"] if i["symbol"] == "SYN_INTAMU")
    assert {e["source_kind"] for e in intamu["evidence"]} == {"official", "newspaper"}
    assert intamu["link"].startswith("https://ibbi.gov.in/")


def test_newspaper_only_flags_stay_out_of_items_while_link_mode_is_off(tmp_path):
    doc = _doc("off")
    assert {r["symbol"] for r in doc["newspaper_only"]} == {"SYN_ALPHA", "SYN_GAMMA"}
    alpha = next(r for r in doc["newspaper_only"] if r["symbol"] == "SYN_ALPHA")
    assert alpha["level"] == rules.CONFIRMED and alpha["hard_event"] and "link" not in alpha
    assert alpha["source_ref"] == ["FE 2026-12-08 p.5"]
    gamma = next(r for r in doc["newspaper_only"] if r["symbol"] == "SYN_GAMMA")
    assert gamma["level"] == rules.SUSPECTED
    by_sym, _, _ = _load(doc, tmp_path)
    assert "SYN_ALPHA" not in by_sym and "SYN_GAMMA" not in by_sym


def test_step3_switch_links_newspaper_only_flags_to_the_nse_quote_page(tmp_path):
    doc = _doc("nse_quote")
    assert doc["newspaper_only"] == []
    alpha = next(i for i in doc["items"] if i["symbol"] == "SYN_ALPHA")
    assert alpha["link"] == "https://www.nseindia.com/get-quotes/equity?symbol=SYN_ALPHA"
    assert alpha["title"].startswith("SYN_ALPHA: auditor resignation reported in FE 2026-12-08 p.5")
    by_sym, news, status = _load(doc, tmp_path)
    assert by_sym["SYN_ALPHA"] == [{"type": "auditor_resignation"}] and by_sym["SYN_GAMMA"] == [{"type": "guidance_cut"}]
    assert status["error"] is None


def test_newspaper_link_function():
    assert output.newspaper_link("ABC", {"newspaper_link_mode": "off"}) is None
    assert output.newspaper_link("ABC", {"newspaper_link_mode": "nse_quote",
                                         "nse_quote_url_pattern": "http://insecure/{symbol}"}) is None
    assert output.newspaper_link("ABC", CFG | {"newspaper_link_mode": "nse_quote"}).endswith("symbol=ABC")


def test_summaries_are_own_words():
    doc = _doc("nse_quote")
    for it in doc["items"]:
        words = it["summary"].lower().split()
        for ev in it["evidence"]:
            src = (ev.get("title") or "").lower().split()
            # no run of more than 12 consecutive source words in the summary
            runs = {" ".join(src[i:i + 13]) for i in range(max(0, len(src) - 12))}
            assert not any(r in " ".join(words) for r in runs)


def test_empty_inputs_still_give_a_loadable_file(tmp_path):
    doc = rf_run.build(CFG, now=NOW, official_items=[], source_status={}, newspaper_facts=[], universe=None,
                       universe_info={"status": "missing", "symbols": 0}, synthetic=True)
    by_sym, news, status = _load(doc, tmp_path)
    assert by_sym == {} and news == [] and status["status"] == "ok"


def test_run_cli_end_to_end_with_recorded_replies(tmp_path, monkeypatch):
    bodies = {SRC["sebi_rss"]["url"]: (FIX / "sebi_rss_2026-12-07.xml").read_text(encoding="utf-8"),
              SRC["rbi_press_releases"]["url"]: (FIX / "rbi_press_releases_2026-12-07.xml").read_text(encoding="utf-8"),
              SRC["ibbi_public_announcements"]["url"]:
                  (FIX / "ibbi_public_announcements_2026-12-07.html").read_text(encoding="utf-8")}
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"red_flags": FACTS}), encoding="utf-8")
    out = tmp_path / "rf.json"
    rc = rf_run.main(["--out", str(out), "--now", NOW.isoformat(), "--universe", str(FIX / "SYNTHETIC_universe.csv"),
                      "--newspaper-facts", str(facts)], http=lambda url: (200, {}, bodies[url]))
    assert rc == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert {k: v["status"] for k, v in doc["sources"].items()} == {
        "sebi_rss": "ok", "rbi_press_releases": "ok", "ibbi_public_announcements": "ok",
        "nse_rss_announcements": "disabled", "nse_rss_encumbrance": "disabled"}
    assert doc["counts"]["confirmed"] >= 2 and load_red_flags(out, NOW, 96)[2]["status"] == "ok"


def test_run_cli_refuses_engine_inputs(tmp_path):
    assert rf_run.main(["--out", str(ENGINE / "inputs" / "red_flags.json")], http=lambda url: pytest.fail("fetched")) == 2


def test_run_cli_without_universe_resolves_nothing(tmp_path):
    out = tmp_path / "rf.json"
    body = (FIX / "sebi_rss_2026-12-07.xml").read_text(encoding="utf-8")
    rc = rf_run.main(["--out", str(out), "--now", NOW.isoformat(), "--universe", str(tmp_path / "missing.csv")],
                     http=lambda url: (200, {}, body if "sebi" in url else "<html>down</html>"))
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0 and doc["items"] == [] and doc["universe"]["status"] == "missing"
    assert doc["sources"]["rbi_press_releases"]["status"] == "failed"


# ---------------------------------------------------------------- NF-1 (G006, G120, G027): NSE filings facts
import re  # noqa: E402

from redflags import filings as rf_filings  # noqa: E402

FDATE = "2026-12-12"
ENC_FEED = "https://nsearchives.nseindia.com/content/RSS/Sast_ReasonForEncumbrance.xml"


def _filing(**over):
    it = {"symbol": "SYNX", "company": "Synthetic Xylo Limited", "type": "auditor_resignation",
          "title": "Synthetic Xylo Limited - Resignation of Statutory Auditor",
          "link": "https://nsearchives.nseindia.in/corporate/SYNX_12122026_auditor.pdf",
          "published_ist": "2026-12-12T09:05:00+05:30", "summary": "SYNTHETIC: the statutory auditor resigned.",
          "source": "NSE-RSS Announcements"}
    it.update(over)
    return it


def _resolve(**kw):
    return {"status": "resolved", "symbols": ["SYNX"], "how": "symbol"}


def test_quiet_feed_status_ok():
    """G006: quiet (no new filing), undated (Encumbrance) and stale_source (frozen Financial Results) feeds are not
    failures: the file is OK, and only a really failed feed makes it PARTIAL."""
    feeds = {"Announcements": "ok", "Financial Results": "stale_source", "Corporate Actions": "quiet",
             "Board Meetings": "quiet", "Reason For Encumbrance": "undated", "Insider Trading": "quiet"}
    probs, items = rf_filings.check_input({"date": FDATE, "items": [], "feeds": feeds}, FDATE)
    assert probs == [] and rf_filings.run_status(feeds, items) == "OK"
    assert rf_filings.run_status({**feeds, "Insider Trading": "failed"}, []) == "PARTIAL"
    assert rf_filings.run_status({k: "failed" for k in feeds}, []) == "FAILED"
    assert rf_filings.run_status({"Announcements": "ok", "Board Meetings": "empty"}, []) == "OK"   # old files


def test_feed_reasons_are_published():
    """G006: the reason per feed (quiet since..., frozen feed, truncated, cut body) reaches the published file;
    before, filings.check_input refused any extra key, so the reasons were thrown away."""
    notes = {"Financial Results": "newest item 2026-11-03T10:29+05:30 is more than 7 days old (frozen feed)"}
    doc_in = {"date": FDATE, "items": [], "feeds": {"Financial Results": "stale_source"}, "feed_notes": notes}
    probs, items = rf_filings.check_input(doc_in, FDATE)
    assert probs == []
    doc = rf_filings.build_doc(FDATE, items, doc_in["feeds"], NOW, feed_notes=notes)
    assert doc["feed_notes"] == notes and rf_filings.check_doc(doc) == []
    bad = rf_filings.check_input({**doc_in, "feed_notes": {"Financial Results": 5}}, FDATE)[0]
    assert any("feed_notes" in p for p in bad)


def test_undated_feed_item_is_suspected_not_rejected():
    """G120: a Reason For Encumbrance item has no link and no pubDate (20 of 20 on 12 Dec). It is accepted with the
    feed URL (link_kind feed) and the fetch time (date_kind fetched) and can only be SUSPECTED (blocks new buys,
    never a forced sale) - even for a hard event type."""
    it = _filing(type="pledge_increase", title="Synthetic Xylo Limited - creation of pledge (encumbrance)",
                 link=ENC_FEED, link_kind="feed", date_kind="fetched", published_ist="2026-12-12T09:35:00+05:30",
                 summary="SYNTHETIC: promoter pledge created on shares.", source="NSE-RSS Reason For Encumbrance")
    assert rf_filings.check_item(it, FDATE) == []
    probs, items = rf_filings.check_input({"date": FDATE, "items": [it],
                                           "feeds": {"Reason For Encumbrance": "undated"}}, FDATE)
    assert probs == [] and items[0]["link_kind"] == "feed" and items[0]["date_kind"] == "fetched"
    doc = rf_filings.build_doc(FDATE, items, {"Reason For Encumbrance": "undated"}, NOW)
    assert rf_filings.check_doc(doc) == [] and doc["status"] == "OK"
    hard = _filing(link=ENC_FEED, link_kind="feed")                       # auditor resignation is a hard event
    ev, _, _ = rules.filing_evidence(hard, _resolve)
    assert ev and ev[0]["unverified"] and not ev[0]["hard"] and "feed" in ev[0]["unverified_why"]
    assert rules.level_for(ev)[0] == "SUSPECTED"
    dated = rules.filing_evidence(_filing(date_kind="fetched"), _resolve)[0]
    assert dated[0]["unverified"] and rules.level_for(dated)[0] == "SUSPECTED"
    own = rules.filing_evidence(_filing(), _resolve)[0]                   # the filing's own link: unchanged
    assert rules.level_for(own)[0] == "CONFIRMED"
    for k, v in (("link_kind", "pdf"), ("date_kind", "guessed")):
        assert any(k in e for e in rf_filings.check_item(_filing(**{k: v}), FDATE))


def test_listing_page_link_is_not_a_filing_link():
    """G120: Financial Results / Corporate Actions items link to an NSE listing page, not to the filing. Such a link
    (or the RSS feed itself) must be declared link_kind feed, so it can never back a CONFIRMED flag."""
    listing = "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"
    errs = rf_filings.check_item(_filing(link=listing), FDATE)
    assert any("link_kind" in e for e in errs)
    assert any("link_kind" in e for e in rf_filings.check_item(_filing(link=ENC_FEED), FDATE))
    assert rf_filings.check_item(_filing(link=listing, link_kind="feed"), FDATE) == []
    assert rf_filings.check_item(_filing(link="https://example.invalid/x.pdf", link_kind="feed"), FDATE)


def test_two_feed_link_items_are_not_merged():
    """Two different pledge filings of one company share the feed URL; the title keeps them apart."""
    a = _filing(type="pledge_increase", link=ENC_FEED, link_kind="feed", title="Synthetic Xylo Limited - pledge A")
    b = dict(a, title="Synthetic Xylo Limited - pledge B")
    probs, items = rf_filings.check_input({"date": FDATE, "items": [a, b, dict(a)]}, FDATE)
    assert probs == [] and len(items) == 2


def test_no_false_nse_blocks_text():
    """G027: a GitHub runner got HTTP 200 on all six NSE filing feeds on 11 and 12 Dec 2026, and the reader reached
    nsearchives on 10-12 Dec: no file may still say NSE blocks GitHub (the NOTE is copied into every filings file)."""
    files = ["engine/redflags/filings.py", "engine/news/filings_mode.py", "engine/news/filings_fetch.py",
             "engine/config/nse_filings_feeds.json", "engine/ops/health_report.py"]
    bad = ("blocks github", "blocked from github", "blocks nse's sites", "blocked by nse", "nse blocks")
    for f in files:
        text = " ".join((ENGINE.parent / f).read_text(encoding="utf-8").lower().split())
        hits = [b for b in bad if b in text]
        assert not hits, f"{f}: {hits}"
    assert "HTTP 200" in rf_filings.NOTE and "RU-2" in rf_filings.NOTE
    assert re.search(r"blocked", rf_filings.NOTE, re.I) is None
