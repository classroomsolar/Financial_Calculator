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
        urls[2]: rss(("SYNC Ltd dividend", "", "01-Dec-2026 10:00:00")),             # stale -> failed
        urls[3]: b"<html>Access Denied</html>",                                     # not RSS -> failed
        urls[4]: rss(),                                                             # nothing -> empty
        urls[5]: TimeoutError("timed out"),                                         # fetch failed
    }
    out = ff.run("2026-12-10", SINCE, c, opener=opener_for(bodies), sleep=lambda s: None)
    assert out["feeds"] == {"Announcements": "ok", "Financial Results": "ok", "Corporate Actions": "failed",
                            "Board Meetings": "failed", "Reason For Encumbrance": "empty",
                            "Insider Trading": "failed"}
    titles = [i["title"] for i in out["items"]]
    assert "OLDCO Ltd - Outcome" not in titles and len(titles) == 2               # window applied
    aud = next(i for i in out["items"] if "Auditor" in i["title"])
    assert "auditor" in aud["flag_words"] and "resignation" in aud["flag_words"]
    assert aud["published_ist"] == "2026-12-10T09:05:00+05:30"
    assert "stale" in out["feed_notes"]["Corporate Actions"]


def test_cli_exit_2_when_every_feed_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(ff, "run", lambda *a, **k: {"feeds": {"A": "failed"}, "feed_notes": {}, "items": []})
    out = tmp_path / "raw.json"
    assert ff.main(["--date", "2026-12-10", "--since", "2026-12-09T15:30+05:30", "--out", str(out)]) == 2
    assert json.loads(out.read_text())["feeds"] == {"A": "failed"}


def test_pubdate_formats():
    assert ff.parse_pubdate("20-Feb-2026 17:01:35").isoformat() == "2026-02-20T17:01:35+05:30"
    assert ff.parse_pubdate("Wed, 09 Dec 2026 10:00:00 GMT").isoformat() == "2026-12-09T15:30:00+05:30"
    assert ff.parse_pubdate("garbage") is None
