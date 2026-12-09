"""Step 2B: which uploaded PDF is which paper and day (engine/news/papers.py; offline, SYNTHETIC PDFs)."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import papers  # noqa: E402
from news.synthetic import make_pdf  # noqa: E402

CFG = json.loads((Path(__file__).resolve().parents[1] / "config" / "news_reader.json").read_text())
TODAY = dt.date(2026, 12, 7)


@pytest.mark.parametrize("name,expected", [
    ("FE_07122026.pdf", {TODAY}), ("ET 2026-12-07.pdf", {TODAY}), ("Mint 20261207.pdf", {TODAY}),
    ("BS 07.12.2026 Mumbai.pdf", {TODAY}), ("Economic Times 7 Dec 2026.pdf", {TODAY}),
    ("Mint December 7, 2026.pdf", {TODAY}), ("business standard 07-Dec-26.pdf", {TODAY}),
    ("FE.pdf", set()), ("FE 31-02-2026.pdf", set()),
])
def test_dates_in_name(name, expected):
    assert papers.dates_in_name(name) == expected


def f(name, created="2026-12-07T01:00:00Z"):
    return {"name": name, "createdTime": created}


def test_identify_today_missing_ambiguous():
    files = [
        f("FE_07122026.pdf"),                                       # FE by name date
        f("economic times.pdf", created="2026-12-06T20:00:00Z"),    # 01:30 IST on 7 Dec -> today by upload time
        f("Mint 06-12-2026.pdf"),                                   # yesterday by name -> ignored
        f("BS ET combined 07122026.pdf"),                           # matches BS and ET -> ambiguous
        f("holiday photos.pdf"),                                    # not a paper, today -> extra source (W6)
        f("old notes.pdf", created="2026-12-05T01:00:00Z"),         # not a paper, not today -> ignored
    ]
    out = papers.identify(files, TODAY, CFG["papers"])
    p = out["papers"]
    assert p["FE"]["status"] == "FOUND" and [x["name"] for x in p["FE"]["files"]] == ["FE_07122026.pdf"]
    assert p["ET"]["status"] == "FOUND" and p["ET"]["files"][0]["date_basis"] == "upload time"
    assert p["Mint"]["status"] == "MISSING"
    assert p["BS"]["status"] == "AMBIGUOUS"
    reasons = " | ".join(i["reason"] for i in out["ignored"])
    assert "not today" in reasons and "no paper name pattern matched and not today" in reasons
    assert [(x["code"], x["name"], [y["name"] for y in x["files"]]) for x in out["extras"]] == [
        ("MAG1", "Holiday Photos", ["holiday photos.pdf"])]
    legacy = papers.identify(files, TODAY, CFG["papers"], extras=False)
    assert legacy["extras"] == [] and "no paper name pattern matched" in " | ".join(i["reason"] for i in legacy["ignored"])


def test_every_file_of_a_paper_is_kept_in_upload_order():
    out = papers.identify([f("Mint supplement 07122026.pdf", "2026-12-07T01:30:00Z"),
                           f("Mint 07122026.pdf", "2026-12-07T01:00:00Z")], TODAY, CFG["papers"])
    assert [x["name"] for x in out["papers"]["Mint"]["files"]] == ["Mint 07122026.pdf", "Mint supplement 07122026.pdf"]
    assert out["ignored"] == []


def test_upload_time_late_previous_evening_ist_is_not_today():
    out = papers.identify([f("fe.pdf", created="2026-12-06T18:00:00Z")], TODAY, CFG["papers"])  # 23:30 IST 6 Dec
    assert out["papers"]["FE"]["status"] == "MISSING"


def test_paper_patterns_do_not_fire_inside_words():
    out = papers.identify([f("february report 07122026.pdf"), f("betting 07122026.pdf"),
                           f("jobs list 07122026.pdf")], TODAY, CFG["papers"])
    assert all(v["status"] == "MISSING" for v in out["papers"].values())


def test_live_mint_name_is_mint():
    out = papers.identify([f("LiveMint 07122026.pdf")], TODAY, CFG["papers"])
    assert out["papers"]["Mint"]["status"] == "FOUND"


def test_page_texts_scanned_page_and_broken_file():
    texts = papers.page_texts(make_pdf(["SYNTHETIC words here", None]))
    assert "SYNTHETIC words here" in texts[1] and texts[2].strip() == ""
    with pytest.raises(Exception):
        papers.page_texts(b"%PDF-1.4 SYNTHETIC broken")


def test_duplicate_key_is_size_pages_and_first_page_text():
    a = make_pdf(["SYNTHETIC first page", "x"])
    b = make_pdf(["SYNTHETIC first page", "y"])           # same size and first page, different page 2
    ka, kb = papers.duplicate_key(a, papers.page_texts(a)), papers.duplicate_key(b, papers.page_texts(b))
    assert ka == kb                                       # the documented rule: these count as duplicates
    c = make_pdf(["SYNTHETIC first page", "x", "z"])
    assert papers.duplicate_key(c, papers.page_texts(c)) != ka
    d = make_pdf(["SYNTHETIC other page", "x"])
    assert papers.duplicate_key(d, papers.page_texts(d)) != ka
