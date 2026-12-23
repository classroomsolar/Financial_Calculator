"""G346 (22 Dec 2026 filings check, before the runner became the source): two NSE wordings that are no red flag at all.
THOMASCOOK "NCLT Convened Meeting" (shareholders vote on a merger scheme) was an insolvency flag; GPIL's flag came from NSE's
fixed subject line "Granting/withdrawal/surrender/cancellation/suspension of key licenses", which also covers a grant."""
import pytest

from news import filings_build as fb
from redflags import rules

LABEL = "|SUBJECT: Granting/withdrawal/surrender/cancellation/suspension of key licenses"
MEETING = "Synthetic Tours Limited has informed the Exchange about Proceedings of the NCLT Convened meeting of the Equity Shareholders held on December 21, 2026"
GRANT = "Synthetic Tours Limited has informed the Exchange about the grant of a mining lease at Village Example " + LABEL


def types(desc):
    return [t for t, _ in fb.item_types({"feed": "Announcements", "title": "Synthetic Tours Limited", "description": desc})]


def evidence(typ, desc, kw):
    """The same fact as the runner had already published it before the fix (the switch carries it over, 06-7)."""
    item = {"symbol": "SYNTHEX", "company": "Synthetic Tours Limited", "type": typ, "source": "NSE-RSS Announcements",
            "title": fb.title_for("Synthetic Tours Limited", desc, "Announcements", kw), "summary": fb.summary_for("Announcements", typ, kw),
            "link": "https://nsearchives.nseindia.com/x.pdf", "published_ist": "2026-12-22T18:00:00+05:30", "link_kind": "filing",
            "date_kind": "published", "text_status": "plain"}
    return rules.filing_evidence(item, lambda **k: {"status": "resolved", "symbols": ["SYNTHEX"], "how": "symbol", "names": []})


@pytest.mark.parametrize("desc", [MEETING, MEETING.replace("NCLT Convened", "NCLT-convened"),
                                  "Outcome of the NCLT Convened Meeting of the Unsecured Creditors", GRANT])
def test_the_two_wordings_are_no_red_flag(desc):
    assert types(desc) == []


@pytest.mark.parametrize("typ,desc,kw", [("insolvency_or_nclt", MEETING, "NCLT"),
                                         ("sebi_or_regulator_order", GRANT, "suspension of key licenses")])
def test_a_flag_published_before_the_fix_is_dropped_too(typ, desc, kw):
    ev, unresolved, ignored = evidence(typ, desc, kw)
    assert ev == [] and unresolved == [] and len(ignored) == 1


@pytest.mark.parametrize("typ,desc", [
    ("insolvency_or_nclt", "NCLT has admitted the petition of a financial creditor against the Company"),
    ("insolvency_or_nclt", "Proceedings of the NCLT Convened Meeting; the NCLT also admitted an insolvency petition against the Company"),
    ("sebi_or_regulator_order", "The drug authority has suspended the licence of the Baddi unit " + LABEL),
    ("sebi_or_regulator_order", "The regulator ordered cancellation/suspension of the licence of the Company"),
    ("sebi_or_regulator_order", "Order for suspension of key licences of the Company")])
def test_the_real_events_are_still_flagged(typ, desc):
    assert typ in types(desc)
    kw = dict(fb.item_types({"feed": "Announcements", "title": "Synthetic Tours Limited", "description": desc}))[typ]
    ev, _, _ = evidence(typ, desc, kw)
    assert len(ev) == 1 and ev[0]["type"] == typ
