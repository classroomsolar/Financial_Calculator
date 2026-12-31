"""engine/news/filings_fetch.py - the reader task's NSE filings fetch (SYNTHETIC feeds only; no network)."""
import datetime as dt
import io
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from news import filings_fetch as ff  # noqa: E402

IST = ff.IST
SINCE = dt.datetime(2026, 12, 9, 15, 30, tzinfo=IST)


def rss(*items):
    body = "".join(f"<item><title>{t}</title><link>https://nsearchives.nseindia.com/x/{i}.pdf</link>"
                   f"<description>{d}</description><pubDate>{p}</pubDate></item>"
                   for i, (t, d, p) in enumerate(items))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>{body}</channel></rss>'.encode()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_for(bodies):
    def op(req, timeout=None):
        b = bodies[req.full_url]
        if isinstance(b, Exception):
            raise b
        return Resp(b)
    return op


def cfg():
    c = ff.load_config()
    c["retries"] = 0
    return c


def test_config_lists_the_six_feeds_on_nsearchives():
    c = ff.load_config()
    assert [f["name"] for f in c["feeds"]] == ["Announcements", "Financial Results", "Corporate Actions",
                                               "Board Meetings", "Reason For Encumbrance", "Insider Trading"]
    assert all(f["url"].startswith("https://nsearchives.nseindia.com/content/RSS/") for f in c["feeds"])
    assert c["checked_on"] and c["source"]


def test_window_flags_stale_failed_and_empty():
    c = cfg()
    urls = [f["url"] for f in c["feeds"]]
    bodies = {
        urls[0]: rss(("SYNTHCO Ltd - Resignation of Statutory Auditor", "auditor resigned", "10-Dec-2026 09:05:00"),
                     ("OLDCO Ltd - Outcome", "old", "08-Dec-2026 10:00:00")),
        urls[1]: rss(("SYNB Ltd results", "Q2", "09-Dec-2026 16:00:00")),
        urls[2]: rss(("SYNC Ltd dividend", "", "01-Dec-2026 10:00:00")),             # 9 days old -> stale_source
        urls[3]: b"<html>Access Denied</html>",                                     # not RSS -> failed
        urls[4]: rss(),                                                             # nothing -> quiet (G006)
        urls[5]: TimeoutError("timed out"),                                         # fetch failed
    }
    # fixed clock (the test failed on the real clock from 17 Dec 2026: the 9 Dec item became 8 days old)
    out = ff.run("2026-12-10", SINCE, c, opener=opener_for(bodies), sleep=lambda s: None,
                 now=dt.datetime(2026, 12, 10, 9, 35, tzinfo=IST))
    assert out["feeds"] == {"Announcements": "ok", "Financial Results": "ok", "Corporate Actions": "stale_source",
                            "Board Meetings": "failed", "Reason For Encumbrance": "quiet",
                            "Insider Trading": "failed"}
    titles = [i["title"] for i in out["items"]]
    assert "OLDCO Ltd - Outcome" not in titles and len(titles) == 2               # window applied
    aud = next(i for i in out["items"] if "Auditor" in i["title"])
    assert "auditor" in aud["flag_words"] and "resignation" in aud["flag_words"]
    assert aud["published_ist"] == "2026-12-10T09:05:00+05:30"
    assert "more than 7 days old" in out["feed_notes"]["Corporate Actions"]


def test_cli_exit_2_when_every_feed_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(ff, "run", lambda *a, **k: {"feeds": {"A": "failed"}, "feed_notes": {}, "items": []})
    out = tmp_path / "raw.json"
    assert ff.main(["--date", "2026-12-10", "--since", "2026-12-09T15:30+05:30", "--out", str(out)]) == 2
    assert json.loads(out.read_text())["feeds"] == {"A": "failed"}


def test_pubdate_formats():
    assert ff.parse_pubdate("20-Feb-2026 17:01:35").isoformat() == "2026-02-20T17:01:35+05:30"
    assert ff.parse_pubdate("Wed, 09 Dec 2026 10:00:00 GMT").isoformat() == "2026-12-09T15:30:00+05:30"
    assert ff.parse_pubdate("garbage") is None


# ---------------------------------------------------------------- NF-1 (G006, G119, G120, G121, G138)
NOW = dt.datetime(2026, 12, 10, 9, 35, tzinfo=IST)


def one(name, body, *, date="2026-12-10", since=SINCE, prev=None, now=NOW, max_items=None):
    """Run the fetcher with feed `name` answering `body` and every other feed quiet."""
    c = cfg()
    if max_items:
        c["max_items_per_feed"] = max_items
    bodies = {f["url"]: (body if f["name"] == name else rss()) for f in c["feeds"]}
    return ff.run(date, since, c, opener=opener_for(bodies), sleep=lambda s: None, prev=prev, now=now)


def undated_rss(*titles):
    body = "".join(f"<item><title>{t}</title><link></link><description>{t} - pledge created</description>"
                   f"</item>" for t in titles)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>{body}</channel></rss>'.encode()


def test_valid_rss_all_old_is_quiet_not_failed():
    """G006: a valid feed whose items are all older than the window is QUIET (with the newest time), never failed."""
    out = one("Board Meetings", rss(("SYNB Ltd board meeting", "intimation", "09-Dec-2026 11:00:00")))
    assert out["feeds"]["Board Meetings"] == "quiet"
    assert "newest item 2026-12-09T11:00+05:30" in out["feed_notes"]["Board Meetings"]
    empty = one("Insider Trading", rss())
    assert empty["feeds"]["Insider Trading"] == "quiet" and "0 items" in empty["feed_notes"]["Insider Trading"]
    assert "failed" not in out["feeds"].values() and "failed" not in empty["feeds"].values()


def test_no_pubdate_feed_uses_seen_set():
    """G006 / G120: Reason For Encumbrance items carry no pubDate and no link (20 of 20 on 12 Dec). The feed is
    UNDATED (not failed); new items are found with the seen-set of the previous fetch and dated by the fetch time."""
    first = one("Reason For Encumbrance", undated_rss("Synthomaxe Limited", "Synthvedanta Limited"))
    assert first["feeds"]["Reason For Encumbrance"] == "undated"
    enc = [i for i in first["items"] if i["feed"] == "Reason For Encumbrance"]
    assert len(enc) == 2 and all(i["date_kind"] == "fetched" for i in enc)
    assert all(i["published_ist"] == "2026-12-10T09:35:00+05:30" for i in enc)
    assert all(i["new_by"] == "no_previous_fetch" for i in enc)          # no seen-set: said, not hidden
    assert all(i["link_kind"] == "feed" and i["link"].endswith("Sast_ReasonForEncumbrance.xml") for i in enc)
    assert "no previous fetch" in first["feed_notes"]["Reason For Encumbrance"]
    later = NOW + dt.timedelta(days=1)
    second = one("Reason For Encumbrance", undated_rss("Synthomaxe Limited", "Synthvedanta Limited",
                                                       "Synthnewco Limited"),
                 date="2026-12-11", since=SINCE + dt.timedelta(days=1), prev=first, now=later)
    new = [i for i in second["items"] if i["feed"] == "Reason For Encumbrance" and "merged_from" not in i]
    assert [i["title"] for i in new] == ["Synthnewco Limited"] and new[0]["new_by"] == "seen_set"
    assert second["feeds"]["Reason For Encumbrance"] == "undated"
    assert "1 new by the seen-set" in second["feed_notes"]["Reason For Encumbrance"]


def rss_fixed(*items):
    """Like rss(), but each item's link comes from its own title (the same filing keeps one link, as on NSE)."""
    body = "".join(f"<item><title>{t}</title><link>https://nsearchives.nseindia.com/corporate/{t.split()[0]}.pdf"
                   f"</link><description>{d}</description><pubDate>{p}</pubDate></item>" for t, d, p in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>{body}</channel></rss>'.encode()


def test_seen_set_merges_evening_and_morning():
    """G119: NSE's Announcements feed holds only the current day's items (12 Dec: all 179 from 00:03). A filing of the
    evening is gone from the feed next morning; merging the evening fetch keeps it, and nothing is listed twice."""
    eve_since = dt.datetime(2026, 12, 9, 15, 30, tzinfo=IST)
    evening = one("Announcements", rss_fixed(("SYNA Ltd - Resignation of Statutory Auditor", "auditor", "09-Dec-2026 20:15:00"),
                                       ("SYNB Ltd - Outcome", "board", "09-Dec-2026 19:05:00")),
                  date="2026-12-09", since=eve_since, now=dt.datetime(2026, 12, 9, 21, 0, tzinfo=IST))
    morning = one("Announcements", rss_fixed(("SYNB Ltd - Outcome", "board", "09-Dec-2026 19:05:00"),
                                       ("SYNC Ltd - Intimation", "x", "10-Dec-2026 08:40:00")),
                  prev=evening)
    ann = [i for i in morning["items"] if i["feed"] == "Announcements"]
    titles = sorted(i["title"] for i in ann)
    assert titles == ["SYNA Ltd - Resignation of Statutory Auditor", "SYNB Ltd - Outcome", "SYNC Ltd - Intimation"]
    merged = [i for i in ann if i.get("merged_from")]
    assert [i["title"] for i in merged] == ["SYNA Ltd - Resignation of Statutory Auditor"]
    assert merged[0]["merged_from"] == "2026-12-09T21:00:00+05:30"
    assert morning["merged_from_prev"] == 1
    assert set(evening["seen"]["Announcements"]) <= set(morning["seen"]["Announcements"])


def test_frozen_feed_is_stale_source():
    """G121: the Financial Results feed served the same 3 items of 3 Nov 2026 on 11, 12 and 15 Dec: on a session day
    a newest item more than 7 days old is STALE_SOURCE (a note, not a failure)."""
    out = one("Financial Results", rss(("Synthgammon India Limited", "results", "03-Nov-2026 10:29:23")))
    assert out["feeds"]["Financial Results"] == "stale_source"
    note = out["feed_notes"]["Financial Results"]
    assert "2026-11-03" in note and "more than 7 days old" in note and "Announcements" in note
    sat = one("Financial Results", rss(("Synthgammon India Limited", "results", "03-Nov-2026 10:29:23")),
              date="2026-12-12", since=dt.datetime(2026, 12, 11, 15, 30, tzinfo=IST))
    assert sat["feeds"]["Financial Results"] == "quiet"                  # not a session day: only quiet


def test_feed_over_cap_is_marked_truncated(capsys):
    """G138: a feed holding more items than max_items_per_feed is cut, but never silently."""
    items = [(f"SYN{i} Ltd - Outcome", "x", "10-Dec-2026 09:00:00") for i in range(2001)]
    out = one("Announcements", rss(*items), max_items=2000)
    assert "truncated 2001>2000" in out["feed_notes"]["Announcements"]
    assert out["truncated"] == ["Announcements"]
    assert sum(1 for i in out["items"] if i["feed"] == "Announcements") == 2000
    assert ff.load_config()["max_items_per_feed"] == 6000                 # D185 (4): 2,236 items on 28 Dec 2026


def test_cut_body_is_failed_but_readable_items_kept():
    """15 Dec 2026 probe: the Announcements body ended mid-file (XML 'no element found' at column 287,706). A cut body
    is a real fault: FAILED (so the file is PARTIAL), with the complete items still listed for the reader."""
    body = rss(("SYNA Ltd - Outcome", "x", "10-Dec-2026 09:00:00"),
               ("SYNB Ltd - Outcome", "x", "10-Dec-2026 08:00:00"))
    cut = body[: body.rindex(b"<item>") + 20]
    out = one("Announcements", cut)
    assert out["feeds"]["Announcements"] == "failed"
    assert "cut" in out["feed_notes"]["Announcements"]
    assert [i["title"] for i in out["items"] if i["feed"] == "Announcements"] == ["SYNA Ltd - Outcome"]
    loose = body.replace(b"<title>NSE</title>", b"<title>NSE & Co</title>")   # bad XML but complete: not a fault
    out2 = one("Announcements", loose)
    assert out2["feeds"]["Announcements"] == "ok" and "item scan" in out2["feed_notes"]["Announcements"]


def test_as36_the_item_scan_gives_the_text_the_strict_parser_gives():
    """AS-36: read by item scan (another item broke the XML), &amp; and &#39; stayed in the text, so the same filing got
    another title, link and id than in a well-formed body."""
    fields = [("A &amp; B Ltd&#39;s &quot;order&quot; &#x26; &apos;x&apos;", "p &amp;lt; q &#38;amp; r", "a.pdf?x=1&amp;copy=2"),
              ("<![CDATA[C & D &amp; E]]>", "one &amp; <![CDATA[two &amp; <b>]]> &lt;three&gt;", "<![CDATA[b.pdf?x=1&y=2]]>"),
              (" plain ", "", "c.pdf")]
    body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>' + "".join(
        f"<item><title>{t}</title><link>https://nsearchives.nseindia.com/x/{k}</link><description>{d}</description>"
        "<pubDate>10-Dec-2026 09:00:00</pubDate></item>" for t, d, k in fields) + "</channel></rss>").encode()
    strict, note, _ = ff._scan(body)
    assert note is None and strict[0]["title"] == "A & B Ltd's \"order\" & 'x'"
    assert strict[0]["description"] == "p &lt; q &amp; r" and strict[0]["link"].endswith("/a.pdf?x=1&copy=2")
    scanned, note, _ = ff._scan(body.replace(b"<title>NSE</title>", b"<title>NSE & Co</title>"))
    assert "item scan" in note and scanned == strict
    # what the strict parser does not know stays as written: a bare &, an HTML-only name, a forbidden character
    bad = body.replace(b" plain ", b"R&D &nbsp; &#0; &copy=1 &#1114112;")
    assert ff._scan(bad)[0][2]["title"] == "R&D &nbsp; &#0; &copy=1 &#1114112;"


def test_link_kind_filing_or_feed():
    """G120: a filing PDF on an NSE archive host is the filing's own link; an empty link or an NSE listing page
    (Financial Results / Corporate Actions items) is only a feed-level link."""
    body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>'
            '<item><title>Synthrail Limited</title><link>https://nsearchives.nseindia.in/corporate/SYN_1.pdf</link>'
            '<pubDate>10-Dec-2026 09:00:00</pubDate></item>'
            '<item><title>Synthbosch Limited - Ex-Date: 23-Dec-2026</title>'
            '<link>https://www.nseindia.com/companies-listing/corporate-filings-actions</link>'
            '<pubDate>10-Dec-2026 06:12:08</pubDate></item>'
            '<item><title>Synthnolink Limited</title><link></link><pubDate>10-Dec-2026 08:00:00</pubDate></item>'
            '</channel></rss>').encode()
    out = one("Announcements", body)
    kinds = {i["title"].split()[0]: (i["link_kind"], i["link"]) for i in out["items"] if i["feed"] == "Announcements"}
    assert kinds["Synthrail"] == ("filing", "https://nsearchives.nseindia.in/corporate/SYN_1.pdf")
    assert kinds["Synthbosch"][0] == "feed"
    assert kinds["Synthnolink"] == ("feed", "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml")
    assert all(i["date_kind"] == "published" for i in out["items"])


def test_cli_prev_file_feeds_the_seen_set(tmp_path, monkeypatch):
    seen = {}

    def fake_run(date, since, cfg, prev=None, **k):
        seen["prev"] = prev
        return {"feeds": {"A": "quiet"}, "feed_notes": {}, "items": [], "seen": {}, "truncated": []}
    monkeypatch.setattr(ff, "run", fake_run)
    prev = tmp_path / "prev.json"
    prev.write_text(json.dumps({"seen": {"A": ["x"]}, "items": [], "fetched_at_ist": "2026-12-09T21:00:00+05:30"}))
    out = tmp_path / "raw.json"
    assert ff.main(["--date", "2026-12-10", "--since", "2026-12-09T15:30+05:30", "--out", str(out),
                    "--prev", str(prev)]) == 0
    assert seen["prev"]["seen"] == {"A": ["x"]}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert ff.main(["--date", "2026-12-10", "--since", "2026-12-09T15:30+05:30", "--out", str(out),
                    "--prev", str(bad)]) == 0
    assert seen["prev"] is None and "unreadable" in json.loads(out.read_text())["prev_note"]


def test_feed_note_fits_the_published_limit():
    """A feed note can join several reasons (loose XML, truncated, undated, stale); it must still pass check."""
    from redflags import filings as rf_filings
    body = undated_rss(*[f"Synth{i} Limited" for i in range(30)]).replace(b"<title>NSE</title>",
                                                                          b"<title>NSE & Co</title>")
    out = one("Reason For Encumbrance", body, max_items=10)
    note = out["feed_notes"]["Reason For Encumbrance"]
    assert len(note) <= rf_filings.MAX_NOTE_CHARS == ff.NOTE_CAP
    assert rf_filings.check_feed_notes(out["feed_notes"]) is None


def test_identical_raw_items_are_dropped_inside_parse_feed_and_counted():
    """AR-N44 (Check 2, D108 (8), D98 (4)): NSE's Reason For Encumbrance feed served 20 items with only 6 distinct ids
    (runner/state.json vs runner/proof.log). parse_feed keeps the first of each id, says how many copies it dropped,
    and the window and seen-set hold distinct items only."""
    names = [f"Synthdup{i} Limited" for i in range(6)]
    titles = [names[i % 6] for i in range(20)]                          # 20 raw items, 6 distinct ids
    out = one("Reason For Encumbrance", undated_rss(*titles))
    enc = [i for i in out["items"] if i["feed"] == "Reason For Encumbrance"]
    assert len(enc) == 6 and len({i["id"] for i in enc}) == 6
    assert [i["title"] for i in enc] == names                           # the first of each, in feed order
    assert "duplicates dropped: 14" in out["feed_notes"]["Reason For Encumbrance"]
    assert out["duplicates"] == {"Reason For Encumbrance": 14}
    assert len(out["seen"]["Reason For Encumbrance"]) == 6
    assert "6 item(s) without pubDate" in out["feed_notes"]["Reason For Encumbrance"]   # counts distinct items
    # a dated feed with an exact copy: one item kept; a feed without copies has no note and no count
    dup = ("SYNTHCO Ltd - Outcome", "x", "10-Dec-2026 09:00:00")
    body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>' + 2 * (
        f"<item><title>{dup[0]}</title><link>https://nsearchives.nseindia.com/x/a.pdf</link>"
        f"<description>{dup[1]}</description><pubDate>{dup[2]}</pubDate></item>") + "</channel></rss>").encode()
    out2 = one("Announcements", body)
    assert sum(1 for i in out2["items"] if i["feed"] == "Announcements") == 1
    assert out2["duplicates"] == {"Announcements": 1}
    assert "duplicates dropped" not in (out2["feed_notes"].get("Board Meetings") or "")
