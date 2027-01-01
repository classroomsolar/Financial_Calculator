"""Audit of 21 Dec 2026, 06-1 / 06-2 / 06-3: a red flag forces a SELL only when the event happened to the company."""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from redflags import rules  # noqa: E402

NOW = dt.datetime(2026, 12, 21, 18, 0, tzinfo=rules.IST)


def _resolve(**_):
    return {"status": "resolved", "symbols": ["SYNTHEX"], "how": "test", "names": {"SYNTHEX": "Synthetic Example Limited"}}


def _level(groups):
    return groups[0]["level"] if groups else None


def _official(title):
    it = {"title": title, "raw_text": title, "source": "sebi_rss", "link": "https://www.sebi.gov.in/x",
          "published_ist": NOW.isoformat()}
    return _level(rules.evaluate([it], [], _resolve, now=NOW)["groups"])


def _filing(title, typ):
    it = {"title": title, "type": typ, "symbol": "SYNTHEX", "link": "https://nsearchives.nseindia.com/a.pdf",
          "published_ist": NOW.isoformat(), "source": "NSE-RSS Announcements"}
    return _level(rules.evaluate([], [], _resolve, now=NOW, filing_items=[it])["groups"])


@pytest.mark.parametrize("title", [
    "Final Order in the matter of insider trading in the shares of Synthetic Example Limited",
    "Order in the matter of front running trades of big client Synthetic Insurance Corporation by multiple entities",
    "Order in the matter of suspected insider trading activity of certain entities in the scrip of Synthetic Example Ltd.",
    "Final Order in the matter of dealings in the securities of Synthetic Example Limited",
])
def test_an_order_about_trading_by_others_is_no_flag_on_the_company(title):
    assert _official(title) is None


def test_an_order_against_the_company_still_confirms():
    assert _official("Final Order against Synthetic Example Limited") == rules.CONFIRMED
    assert _official("Interim Order in respect of Synthetic Example Limited in the matter of diversion of funds") == rules.CONFIRMED
    # last audit 1 (LA01-16): the name of the case does not say on whom the order is
    assert _official("Final Order in the matter of Synthetic Example Limited") == rules.SUSPECTED
    assert _official("Interim Order in the matter of diversion of funds by Synthetic Example Limited") == rules.SUSPECTED


@pytest.mark.parametrize("title,typ", [
    ("Synthetic launches fraud detection software for banks", "fraud_or_forensic"),
    ("Synthetic Example Limited launches pre-packed food range", "insolvency_or_nclt"),
    ("Synthetic Example Limited: NCLT order admitting petition for the Scheme of Amalgamation, liquidation not needed",
     "insolvency_or_nclt"),
    ("Synthetic Example Limited - resignation of internal auditor", "auditor_resignation"),
    ("Synthetic Example Limited - NIL statement of default on payment of interest", "debt_default_or_downgrade"),
    ("Synthetic Example Limited - ...rification on news item: statutory auditor has resigned", "auditor_resignation"),
    ("Clarification sought from Synthetic Example Limited: statutory auditor has resigned", "auditor_resignation"),
])
def test_a_harmless_or_unproven_filing_never_forces_a_sale(title, typ):
    assert _filing(title, typ) != rules.CONFIRMED


@pytest.mark.parametrize("title,typ", [
    ("Synthetic Example Limited - Resignation of Statutory Auditors", "auditor_resignation"),
    ("Synthetic Example Limited - NCLT has admitted the insolvency petition and commenced CIRP", "insolvency_or_nclt"),
    ("Synthetic Example Limited - Default on payment of interest on debentures", "debt_default_or_downgrade"),
])
def test_a_real_hard_filing_still_forces_the_exit(title, typ):
    assert _filing(title, typ) == rules.CONFIRMED
