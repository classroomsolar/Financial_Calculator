"""engine/news/link_filings.py - plan item NR-2 (gap G019, requirement O014): each news item (a newspaper / headline
red flag, a company-news fact) is checked against the NSE filings of the same symbol, from 3 days before to 1 day
after the news date: MATCH (same event type), RELATED (same symbol, another type) or NONE (with its reason).
Evidence only (D20 / Dec21): the linker never changes a red-flag level. Display only: a fault in it gives NONE with
the reason LINKER_FAILED, never a stopped run. SYNTHETIC data only (companies Synth*, links on nsearchives)."""
import copy
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

import validate_latest_json as V  # noqa: E402
from decision import redfeed  # noqa: E402
from news import link_filings as lf  # noqa: E402
from redflags import rules  # noqa: E402

LINK = "https://nsearchives.nseindia.in/corporate/SYNDELTA_16122026221000_pl.pdf"


def filing(sym="SYNDELTA", typ="pledge_increase", day="2026-12-16", link=LINK, feed="Announcements",
           link_kind=None):
    it = {"symbol": sym, "company": "Synthdelta Limited", "type": typ, "title": f"Synthdelta Limited - {typ}",
          "link": link, "published_ist": f"{day}T18:05:00+05:30", "summary": "Built by code (SYNTHETIC).",
          "source": f"NSE-RSS {feed}"}
    if link_kind:
        it["link_kind"] = link_kind
    return it


def news(sym="SYNDELTA", typ="pledge_increase", day="2026-12-17"):
    return {"symbol": sym, "type": typ, "date": day}


# ---------------------------------------------------------------- the spec's five tests (G019, F1-2)
def test_same_event_same_symbol_is_match():
    out = lf.link([news()], [filing()])
    assert out[0]["filing_match"] == "MATCH"
    assert out[0]["filing_ref"] == {"feed": "Announcements", "date": "2026-12-16", "link": LINK,
                                    "type": "pledge_increase"}
    assert "filing_match_reason" not in out[0]


def test_other_type_same_symbol_is_related():
    out = lf.link([news(typ="auditor_resignation")], [filing()])
    assert out[0]["filing_match"] == "RELATED" and out[0]["filing_ref"]["type"] == "pledge_increase"
    # a MATCH in the window wins over a RELATED one, whatever their order
    both = lf.link([news()], [filing(typ="auditor_resignation", link=LINK + "?a"), filing()])
    assert both[0]["filing_match"] == "MATCH" and both[0]["filing_ref"]["link"] == LINK
    # another symbol is never linked
    assert lf.link([news(sym="SYNBETA")], [filing()])[0]["filing_match"] == "NONE"
    # company news carries no red-flag type: a filing of the stock can only be RELATED, never MATCH
    cn = lf.link([{"symbol": "SYNDELTA", "date": "2026-12-17"}], [filing()])
    assert cn[0]["filing_match"] == "RELATED"


def test_outside_window_is_none():
    # window = 3 days before to 1 day after the news date (filing dated 2026-12-13 .. 2026-12-18 for news of the 17th)
    assert lf.link([news()], [filing(day="2026-12-14")])[0]["filing_match"] == "MATCH"
    assert lf.link([news()], [filing(day="2026-12-18")])[0]["filing_match"] == "MATCH"
    for day in ("2026-12-13", "2026-12-19"):
        out = lf.link([news()], [filing(day=day)])[0]
        assert out["filing_match"] == "NONE" and out["filing_ref"] is None
        assert out["filing_match_reason"] == "NO_FILING_IN_WINDOW"
    # a news item without a date cannot be placed in a window: NONE with its reason, never guessed
    nd = lf.link([{"symbol": "SYNDELTA", "type": "pledge_increase", "date": None}], [filing()])[0]
    assert nd["filing_match"] == "NONE" and nd["filing_match_reason"] == "NO_NEWS_DATE"


def test_linker_never_changes_level():
    # a SUSPECTED newspaper flag stays SUSPECTED with a MATCH; the linker only adds the three fields
    row = {"symbol": "SYNDELTA", "type": "pledge_increase", "level": "SUSPECTED", "hard_event": False,
           "reasons": ["one paper only (ET): blocks buys until confirmed"],
           "evidence": [{"source": "Economic Times", "source_kind": "newspaper", "paper": "ET", "page": 4,
                         "edition_date": "2026-12-17", "published_ist": "2026-12-17T00:00:00+05:30"}]}
    before = copy.deepcopy(row)
    out = redfeed.attach_filing_match([row], [filing()], filings_latest="2026-12-17")[0]
    assert out["filing_match"] == "MATCH" and out["level"] == "SUSPECTED"
    assert {k: v for k, v in out.items() if not k.startswith("filing_")} == before
    assert row == before                                       # the input row is not changed
    # a filing's own hard event still CONFIRMs through rules.py, unchanged by the linker
    # (the linker module never imports or calls the level rules)
    ev, _, _ = rules.filing_evidence(
        {**filing(typ="auditor_resignation", link="https://nsearchives.nseindia.in/corporate/SYNDELTA_aud.pdf"),
         "title": "Synthdelta Limited - Resignation of Statutory Auditor"},
        lambda symbol=None, company=None: {"status": "resolved", "symbols": [symbol], "how": "test"})
    assert ev and ev[0]["hard"] is True and ev[0]["unverified"] is False
    src = (ENGINE / "news" / "link_filings.py").read_text(encoding="utf-8")
    assert "redflags" not in src and "rules" not in src.replace("rules.py", "")


def test_filings_missing_gives_reason():
    out = lf.link([news(), news(sym="SYNBETA")], None)
    assert [o["filing_match"] for o in out] == ["NONE", "NONE"]
    assert {o["filing_match_reason"] for o in out} == {"FILINGS_MISSING"}
    # filings read, but the newest file is older than the news date: the reason says so, not "no filing"
    old = lf.link([news(day="2026-12-17")], [filing(day="2026-12-10")], filings_latest="2026-12-15")[0]
    assert old["filing_match"] == "NONE" and old["filing_match_reason"] == "FILINGS_NOT_CURRENT"


# ---------------------------------------------------------------- attaching (engine/decision/redfeed.py)
def test_only_rows_with_news_evidence_are_linked():
    news_row = {"symbol": "SYNDELTA", "type": "pledge_increase", "level": "SUSPECTED",
                "evidence": [{"source_kind": "headline", "source": "Synth Wire",
                              "published_ist": "2026-12-16T21:00:00+05:30"}]}
    filing_row = {"symbol": "SYNDELTA", "type": "pledge_increase", "level": "SUSPECTED",
                  "evidence": [{"source_kind": "official", "source": "nse_filings", "filing": True,
                                "published_ist": "2026-12-16T18:05:00+05:30"}]}
    out = redfeed.attach_filing_match([news_row, filing_row], [filing()], filings_latest="2026-12-17")
    assert out[0]["filing_match"] == "MATCH" and out[0]["filing_ref"]["date"] == "2026-12-16"
    assert "filing_match" not in out[1]                        # a filing row is the filing itself: nothing to check


def test_company_news_in_stock_news_gets_the_fields():
    sn = {"symbols": {"SYNDELTA": {"company_news": [{"id": "ET-p4-news-1", "category": "FUNDRAISE",
                                                     "polarity": "POSITIVE", "paper": "ET", "date": "2026-12-17"}],
                                   "expert_calls": []},
                      "SYNBETA": {"company_news": [{"id": "BS-p2-news-1", "date": "2026-12-17"}], "expert_calls": []}}}
    out = redfeed.attach_to_stock_news(sn, [filing()], filings_latest="2026-12-17")
    assert out["symbols"]["SYNDELTA"]["company_news"][0]["filing_match"] == "RELATED"
    nb = out["symbols"]["SYNBETA"]["company_news"][0]
    assert nb["filing_match"] == "NONE" and nb["filing_match_reason"] == "NO_FILING_IN_WINDOW"
    assert "filing_match" not in sn["symbols"]["SYNDELTA"]["company_news"][0]   # input untouched


def test_a_linker_fault_gives_none_with_reason_never_a_crash(monkeypatch):
    """Lead review: the linker is display only - a fault marks every news item NONE / LINKER_FAILED."""
    def boom(*a, **k):
        raise RuntimeError("bad filing row")
    monkeypatch.setattr(lf, "_best", boom)
    row = {"symbol": "SYNDELTA", "type": "pledge_increase", "level": "SUSPECTED",
           "evidence": [{"source_kind": "newspaper", "paper": "ET", "edition_date": "2026-12-17"}]}
    out = redfeed.attach_filing_match([row], [filing()], filings_latest="2026-12-17")
    assert out[0]["level"] == "SUSPECTED"
    assert out[0]["filing_match"] == "NONE" and out[0]["filing_match_reason"] == "LINKER_FAILED"
    sn = {"symbols": {"SYNDELTA": {"company_news": [{"id": "x", "date": "2026-12-17"}]}}}
    got = redfeed.attach_to_stock_news(sn, [filing()], filings_latest="2026-12-17")
    assert got["symbols"]["SYNDELTA"]["company_news"][0]["filing_match_reason"] == "LINKER_FAILED"


# ---------------------------------------------------------------- validator (optional fields)
@pytest.fixture(scope="module")
def dry_doc(tmp_path_factory):
    import decision_helpers as H
    return H.run(H.env(tmp_path_factory.mktemp("nr2_val")))["doc"]


def test_validator_checks_filing_match_fields(dry_doc):
    doc = copy.deepcopy(dry_doc)
    assert V.validate(doc, require_version="2.1") == []
    i = next(i for i, r in enumerate(doc["red_flags"])
             if any(e.get("source_kind") == "newspaper" for e in r.get("evidence") or []))
    off = next(i for i, r in enumerate(doc["red_flags"])
               if all(e.get("source_kind") == "official" for e in r.get("evidence") or []))
    doc["red_flags"].insert(0, doc["red_flags"].pop(i))       # the news row first, for the lines below
    off = off + 1 if off < i else off
    r = doc["red_flags"][0]
    assert r.pop("filing_match_reason") == "FILINGS_MISSING"
    r.update(filing_match="MATCH", filing_ref={"feed": "Announcements", "date": "2026-12-04", "link": LINK,
                                               "type": r["type"]})
    assert V.validate(doc, require_version="2.1") == []
    bad = copy.deepcopy(doc)
    bad["red_flags"][0]["filing_match"] = "MAYBE"
    assert any("filing_match" in e for e in V.validate(bad, require_version="2.1"))
    bad = copy.deepcopy(doc)
    bad["red_flags"][0]["filing_ref"] = None                   # MATCH / RELATED must name the filing
    assert any("filing_ref" in e for e in V.validate(bad, require_version="2.1"))
    bad = copy.deepcopy(doc)
    bad["red_flags"][0].update(filing_match="NONE", filing_ref=None)          # NONE needs its reason
    assert any("filing_match_reason" in e for e in V.validate(bad, require_version="2.1"))
    ok = copy.deepcopy(doc)
    ok["red_flags"][0].update(filing_match="NONE", filing_ref=None, filing_match_reason="FILINGS_MISSING")
    assert V.validate(ok, require_version="2.1") == []
    bad = copy.deepcopy(doc)
    bad["red_flags"][0]["filing_ref"]["link"] = "http://example.invalid/x"     # https NSE links only
    assert any("filing_ref" in e for e in V.validate(bad, require_version="2.1"))
    bad = copy.deepcopy(doc)
    bad["red_flags"][0]["filing_ref"]["type"] = "fraud_or_forensic" if r["type"] != "fraud_or_forensic" else "pledge_increase"
    assert any("MATCH with a filing of another type" in e for e in V.validate(bad, require_version="2.1"))
    bad = copy.deepcopy(doc)                                   # an official-only row is the record itself
    bad["red_flags"][off].update(filing_match="NONE", filing_ref=None, filing_match_reason="FILINGS_MISSING")
    assert any("only on rows with news evidence" in e for e in V.validate(bad, require_version="2.1"))


def test_dry_run_marks_news_items_and_says_why(dry_doc):
    """The SYNTHETIC dry run has no filings-facts checkout: every news-based red flag says NONE / FILINGS_MISSING;
    company news the same; the run's status names the linker."""
    rows = [r for r in dry_doc["red_flags"]
            if any(e.get("source_kind") in ("newspaper", "headline") for e in r.get("evidence") or [])]
    assert rows
    for r in rows:
        assert r["filing_match"] == "NONE" and r["filing_match_reason"] == "FILINGS_MISSING", r["symbol"]
    st = dry_doc["pipeline_status"]["sources"]["filings_link"]
    assert st["status"] == "disabled" and "FILINGS_MISSING" in st["error"]
    for sym, s in (dry_doc.get("stock_news") or {}).get("symbols", {}).items():
        for n in s.get("company_news") or []:
            assert n["filing_match"] == "NONE" and n["filing_match_reason"] == "FILINGS_MISSING", sym
