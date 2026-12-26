"""G377: a newspaper line that only tells one day's price fall, with no reason, is not bad news about the company.
Rule N3 of engine/news/stock_layer.py: tags (OTHER, NEGATIVE) and a summary made only of price-report words -> NEUTRAL.
Everything else keeps the reader's NEGATIVE (in doubt it stays). Offline. The lines marked REAL are own-words summaries of
branch news-facts (9-24 Dec 2026, paper and page named); every other line is made up.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decision import case_against as ca  # noqa: E402
from decision import todays_list as tl  # noqa: E402
from news import stock_layer as sl  # noqa: E402

N3 = "N3 only one day's price move, no reason given (OTHER, NEGATIVE -> NEUTRAL)"
KEPT = ("NEGATIVE", "N1 keep reader sentiment (OTHER, NEGATIVE)")
BAJAJ = "Snapped a seven-day winning streak on BSE, closing at Rs 10,490.0, down 2.9 per cent."      # REAL: BS 17 Dec p34
MISS = "Q2 net profit fell 12 per cent to Rs 310 crore, below estimates."

REAL_KEPT = {
    "PATANJALI BS 16 Dec p33": "Day's top loser, down 6.9 per cent to 329.5, hitting a 52-week low of 318.6.",
    "MAHABANK BS 17 Dec p30": "Shares fell 9.03 per cent to 94.85 after Maharashtra announced a Rs 57,557 crore drought "
                              "relief package for farmers, raising asset-quality concerns.",
    "SBIN BS 17 Dec p30": "Shares dropped 4.06 per cent to Rs 1,074 amid PSU bank selloff over Maharashtra farm relief "
                          "and pension liability concerns.",
    "TCS ET 18 Dec p24": "TCS shares are down 20% in 2026 after falling over 21% in 2025; its share of Tata Group market "
                         "cap is 35%, the lowest since 2007.",
    "TATAELXSI ET 18 Dec p24": "Tata Elxsi has lost about 30% in 2026, heading for its worst annual performance in a "
                               "decade.",
    "INDIANB FE 24 Dec p6": "Indian Bank restored internet banking after bot-based malicious attacks forced a nearly "
                            "four-day precautionary outage; shares fell 0.84% on BSE.",
    "SWIGGY Mint 9 Dec p11": "Instamart plans to scale back in 10 smaller markets; adjusted Ebitda loss widened to Rs 895 "
                             "crore in Q2FY27; shares fell 1.3% to Rs 174.70 on NSE.",
    "WAAREEENER Mint 24 Dec p8": "Shares slid over 11% in three sessions to Rs 1,929.2 after PMSGMBY halted new "
                                 "applications; Q2 FY27 Ebitda margin fell 540 bps y-o-y amid module glut and low 45% "
                                 "utilisation.",
}

PRICE_ONLY = [
    BAJAJ,
    BAJAJ.upper(),
    "Shares fell 2.9% on NSE.",
    "Shares fell 2.9 % on NSE",
    "Shares fell 2.9 percent to ₹1,074 on NSE today.",
    "The stock closed at Rs. 1,074.50, down 2.9 per cent on the day.",
    "Scrip settled down 4 per cent at 329.5 on BSE",
    "Shares closed at ₹94.85 (−2.9%), down on the day",          # U+2212 minus
    "Shares closed at ₹94.85 (-2.9%), down on the day",
    "Stock ended its 5-day gaining streak, slipped 1.2 per cent",
    "A three-day rising streak ended; shares declined by 1.2 per cent",
    "Snapped a seven‑day winning streak, down 2.9 per cent",     # U+2011 hyphen
    "Shares lost 35 per cent today.",                            # no size cap: the size is not the question
]

NOT_PRICE_ONLY = {
    "losing streak": "Extended a five-day losing streak on BSE, closing at Rs 100, down 2.9 per cent.",
    "losing streak, allowed verb": "Snapped a five-day losing streak on BSE, closing at Rs 100, down 2.9 per cent.",
    "a winning streak that did not end": "A seven-day winning streak on BSE, down 2.9 per cent.",
    "two streaks": "Snapped a two-day winning streak, snapped a six-day winning streak, down 2.9 per cent.",
    "fall over several days": "Shares fell 2.9 per cent in three days.",
    "N-day fall": "Shares down 2.9 per cent on a 3-day fall.",
    "bare N-day": "Shares down 2.9 per cent, a 3-day.",
    "sessions": "Shares fell 2.9 per cent, down on three sessions.",
    "two percent figures": "Shares fell 2.9 per cent on BSE, down 3.1 per cent on NSE.",
    "no percent figure": "Shares closed down at Rs 1,074 on BSE.",
    "no fall word": "Snapped a seven-day winning streak on BSE, closing at Rs 10,490.0, 2.9 per cent.",
    "after": "Shares fell 2.9 per cent after.",
    "amid": "Shares fell 2.9 per cent amid selloff.",
    "as": "Shares fell 2.9 per cent as.",
    "unknown word": "Shares plunged, down 2.9 per cent.",
    "company name": "Bajaj Auto shares fell 2.9 per cent.",
    "business word": "Sales fell 2.9 per cent.",
    "market share, not shares": "Its share fell 2.9 per cent.",
    "week": "Shares fell 2.9 per cent on the week.",
    "month": "Shares down 2.9 per cent by month.",
    "year": "Stock down 2.9 per cent on the year.",
    "year number": "Shares fell 2.9 per cent, 2025.",
    "year number after to": "Shares fell 2.9 per cent to 2025.",
    "52-week low": "Shares fell 2.9 per cent to a 52-week low.",
    "low": "Shares fell 2.9 per cent to the day low.",
    "since": "Shares fell 2.9 per cent since.",
    "loser": "Day loser, down 2.9 per cent.",
    "crore": "Shares lost Rs 500 crore, down 2.9 per cent.",
    "a level, not a fall": "Slipped to 2.9 per cent.",
    "a range": "Shares fell 2-3 per cent.",
    "a plus sign": "Shares down on BSE, +2.9%.",
    "a cut-off line (three dots)": "Shares fell 2.9 per cent on BSE...",
    "a cut-off line (one sign)": "Shares fell 2.9 per cent on BSE…",
    "a letter stuck to a number": "Shares fell 2.9 per cent to Rs 5a.",
    "a number in words": "Shares fell three per cent.",
    "a question": "Shares fell 2.9 per cent?",
    "per without cent": "Shares fell 2.9% to Rs 100 per.",
    "percentage": "Shares fell 2.9 percentage.",
    "nothing says it is a price": "Fell 2.9 per cent.",
    "nothing says it is a price, with a day": "Declined 2.9 per cent on the day, ended the session down.",
}


@pytest.mark.parametrize("text", PRICE_ONLY)
def test_one_days_price_fall_and_nothing_else_is_neutral(text):
    assert sl.price_move_only(text) is True
    assert sl.classify_news("OTHER", "NEGATIVE", text) == ("NEUTRAL", N3)


@pytest.mark.parametrize("why", sorted(NOT_PRICE_ONLY))
def test_anything_more_stays_negative(why):
    assert sl.price_move_only(NOT_PRICE_ONLY[why]) is False
    assert sl.classify_news("OTHER", "NEGATIVE", NOT_PRICE_ONLY[why]) == KEPT


@pytest.mark.parametrize("line", sorted(REAL_KEPT))
def test_real_lines_with_a_reason_or_a_longer_time_stay_negative(line):
    assert sl.price_move_only(REAL_KEPT[line]) is False
    assert sl.classify_news("OTHER", "NEGATIVE", REAL_KEPT[line]) == KEPT


@pytest.mark.parametrize("x", [None, "", "   ", ".", 2.9, 0, True, [BAJAJ], {"summary": BAJAJ}, BAJAJ.encode()])
def test_no_text_is_never_a_price_line(x):
    assert sl.price_move_only(x) is False
    assert sl.classify_news("OTHER", "NEGATIVE", x) == KEPT


def test_only_the_other_negative_pair_can_change():
    assert sl.classify_news("OTHER", "NEGATIVE") == KEPT                        # two arguments: as before
    for (cat, sent), old in sl.POLARITY.items():
        new = sl.classify_news(cat, sent, BAJAJ)
        assert new == (("NEUTRAL", N3) if (cat, sent) == ("OTHER", "NEGATIVE") else old), (cat, sent)
    assert sl.classify_news("RESULTS", "NEGATIVE", BAJAJ)[0] == "NEGATIVE"
    assert sl.classify_news("REGULATORY", "NEGATIVE", BAJAJ)[0] == "NEGATIVE"
    assert sl.classify_news(None, "NEGATIVE", BAJAJ) == sl.UNKNOWN_TAGS
    assert len(sl.POLARITY) == len(sl.CATEGORIES) * 3 and sl.POLARITY[("OTHER", "NEGATIVE")] == KEPT


# ---------------------------------------------------------------- through build and the case against a Buy
DAY = "2026-12-17"
UNI = [{"symbol": s, "company_name": s} for s in ("BAJAJ-AUTO", "SYNMISS", "SYNBOTH")]


def _layer(rows):
    """stock_layer.build on one hand-made facts file; rows = [(symbol, category, sentiment, summary)]."""
    items = {k: [] for k in ("market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures")}
    items["company_news"] = [
        {"id": f"BS-p34-news-{i}", "source": {"paper": "BS", "date": DAY, "page": 34},
         "fact": {"page": 34, "company_text": sym, "ticker_text": None, "category": cat, "sentiment": sent, "summary": text},
         "derived": {"resolution": {"status": "EXACT_NAME", "nse_symbol": sym}}}
        for i, (sym, cat, sent, text) in enumerate(rows, 1)]
    doc = {"schema_version": "news-facts-1.1", "kind": "newspaper_facts", "date": DAY, "items": items,
           "papers": [{"paper": "BS", "status": "READ"}], "extra_sources": []}
    return sl.build([doc], UNI, asof=DAY, red_flag_rows=[])


ROWS = [("BAJAJ-AUTO", "OTHER", "NEGATIVE", BAJAJ), ("SYNMISS", "RESULTS", "NEGATIVE", MISS),
        ("SYNBOTH", "OTHER", "NEGATIVE", BAJAJ), ("SYNBOTH", "RESULTS", "NEGATIVE", MISS)]


def test_build_counts_the_line_as_neutral_and_keeps_it_visible():
    syms = _layer(ROWS)["symbols"]
    row = syms["BAJAJ-AUTO"]
    assert row["news_balance"] == {"POSITIVE": 0, "NEGATIVE": 0, "NEUTRAL": 1} and row["counts"]["company_news"] == 1
    n = row["company_news"][0]
    assert (n["polarity"], n["rule"], n["reader_sentiment"], n["category"]) == ("NEUTRAL", N3, "NEGATIVE", "OTHER")
    assert n["summary"] == BAJAJ
    m = syms["SYNMISS"]
    assert m["news_balance"] == {"POSITIVE": 0, "NEGATIVE": 1, "NEUTRAL": 0}
    assert (m["company_news"][0]["polarity"], m["company_news"][0]["reader_sentiment"]) == ("NEGATIVE", "NEGATIVE")
    assert syms["SYNBOTH"]["news_balance"] == {"POSITIVE": 0, "NEGATIVE": 1, "NEUTRAL": 1}


def test_the_price_line_takes_no_buy_away_and_a_results_miss_still_does():
    section = tl.stock_news_section(_layer(ROWS), status="OK", mode="morning", edition=DAY)     # as published
    ctx = {"stock_news": section["symbols"], "news_overall": "READ", "asof": DAY}

    def blocked(sym):
        d = ca.case_against_detail({"symbol": sym}, ctx)
        assert "NEGATIVE_NEWS" not in [s["code"] for s in d["skipped"]]          # the check was made
        return {x["code"]: x["number"] for x in ca.blockers(d["applied_lines"])}
    assert "NEGATIVE_NEWS" not in blocked("BAJAJ-AUTO")
    assert blocked("SYNMISS")["NEGATIVE_NEWS"] == 1
    assert blocked("SYNBOTH")["NEGATIVE_NEWS"] == 1                              # only the results line counts
    assert tl.news_signal(section["symbols"]["BAJAJ-AUTO"], "READ") == "NEUTRAL"
    assert tl.news_position_alerts("BAJAJ-AUTO", section) == []
    assert tl.news_signal(section["symbols"]["SYNMISS"], "READ") == "NEGATIVE"
