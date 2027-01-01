"""G278 (Check 3, AR-N46, register D144 (1), D145): the Google News guard in engine/news/feeds.py cannot be got round.

Before this fix `load_config` accepted `news.google.com.` (trailing dot), `www.news.google.com`, `news.google.co.in`
and a `dropped_feeds` id re-added with route direct, and `http_get` followed a 30x redirect to news.google.com with
no host re-check. One test per bypass; no network (a fake HTTPS handler answers inside urllib).
"""
from __future__ import annotations

import copy
import datetime as dt
import email.message
import io
import json
import sys
import urllib.request
import urllib.response
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from news import feeds  # noqa: E402

GOOD = {"id": "syn", "publisher": "SYNTHETIC", "url": "https://example.invalid/ok", "route": "direct",
        "proven_by": "fixture only"}
RSS = (b'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>SYNTHETIC</title>'
       b"</channel></rss>")


def _write(tmp_path, feeds_list, dropped=None):
    doc = {"feeds": feeds_list}
    if dropped is not None:
        doc["dropped_feeds"] = dropped
    p = tmp_path / "news_feeds.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


# ---------------------------------------------------------------- load_config: spellings of the host
@pytest.mark.parametrize("url", [
    "https://news.google.com./rss/search?q=site:example.invalid",          # trailing dot (AR-N46)
    "https://NEWS.GOOGLE.COM../rss/x",                                     # upper case + two dots
    "https://www.news.google.com/rss/search?q=site:example.invalid",      # www. subdomain (AR-N46)
    "https://a.b.news.google.com/rss/x",                                   # any deeper subdomain
    "https://news.google.co.in/rss/search?q=site:example.invalid",        # country domain (AR-N46)
    "https://news.google.com.au/rss/x",                                    # another country domain
    "https://example.invalid@news.google.com/rss/x",                       # user-info in front of the host
    "https://\uff4e\uff45\uff57\uff53.google.com/rss/x",                   # full-width letters (IDNA maps them)
    "https://news\u3002google\u3002com/rss/x",                             # ideographic full stops (IDNA dots)
    "https://news.google.com%2e/rss/x",                                    # percent-encoded trailing dot
])
def test_g278_loader_refuses_every_spelling_of_news_google(tmp_path, url):
    p = _write(tmp_path, [GOOD, {**GOOD, "id": "syn_bad", "url": url}])
    with pytest.raises(ValueError, match=r"syn_bad.*refused"):
        feeds.load_config(p)


@pytest.mark.parametrize("url, host", [
    ("https://news.google.com./x", "news.google.com"),
    ("https://WWW.News.Google.Co.In./x", "www.news.google.co.in"),
    ("https://\uff4e\uff45\uff57\uff53.google.com/x", "news.google.com"),
    ("https://www.livemint.com/rss/markets", "www.livemint.com"),
])
def test_g278_host_is_normalised(url, host):
    assert feeds._host(url) == host


@pytest.mark.parametrize("host, refused", [
    ("news.google.com", True), ("www.news.google.com", True), ("news.google.co.in", True),
    ("news.google.com.", True), ("google.com", False), ("www.google.com", False),
    ("mynews.google.com", False), ("news.googleusercontent.example.invalid", False),
    ("economictimes.indiatimes.com", False), ("www.livemint.com", False), ("", False),
])
def test_g278_forbidden_host_rule(host, refused):
    assert feeds.forbidden_host(host) is refused


# ---------------------------------------------------------------- load_config: a dropped id comes back
def test_g278_loader_refuses_a_dropped_id_re_added_with_route_direct(tmp_path):
    dropped = [{"id": "gnews_bs", "url": "https://news.google.com/rss/search?q=site:business-standard.com",
                "dropped": "2026-12-19", "decision": "G255 (a), register D144"}]
    p = _write(tmp_path, [GOOD, {**GOOD, "id": "gnews_bs", "url": "https://example.invalid/rss"}], dropped)
    with pytest.raises(ValueError, match=r"gnews_bs.*dropped_feeds"):
        feeds.load_config(p)


def test_g278_every_committed_dropped_id_is_refused_when_re_added(tmp_path):
    real = json.loads(feeds.CONFIG.read_text(encoding="utf-8"))
    assert real["dropped_feeds"]
    for d in real["dropped_feeds"]:
        cfg = copy.deepcopy(real)
        cfg["feeds"].append({**GOOD, "id": d["id"], "url": "https://example.invalid/rss"})
        p = tmp_path / f"cfg_{d['id']}.json"
        p.write_text(json.dumps(cfg), encoding="utf-8")
        with pytest.raises(ValueError, match="dropped_feeds"):
            feeds.load_config(p)


def test_g278_committed_news_feeds_json_still_loads_unchanged():
    raw = json.loads(feeds.CONFIG.read_text(encoding="utf-8"))
    cfg = feeds.load_config()
    assert cfg == raw                                               # the loader changes nothing
    assert [f["id"] for f in cfg["feeds"]] == [
        "et_markets", "et_stocks", "et_default", "mint_markets", "mint_companies", "cnbctv18_market",
        "cnbctv18_latest", "businessline_markets", "gdelt_india"]
    assert not [f["id"] for f in cfg["feeds"] if feeds.forbidden_host(f["url"])]
    # Mint stays: the guard is host-based, not verdict-based (D32, D144)
    assert {f["id"] for f in cfg["feeds"] if f["terms"]["verdict"] == "FORBIDS"} >= {"mint_markets", "mint_companies"}


# ---------------------------------------------------------------- http_get: redirects (no network)
class FakeHTTPS(urllib.request.BaseHandler):
    """Answers https requests inside urllib: a 30x with a Location for `redirects`, else 200 with RSS."""
    handler_order = 100                                             # before the real HTTPSHandler (500)

    def __init__(self, redirects: dict, code: int = 302):
        self.redirects, self.code, self.calls = redirects, code, []

    def https_open(self, req):
        url = req.full_url
        self.calls.append(url)
        hdrs = email.message.Message()
        if url in self.redirects:
            hdrs["Location"] = self.redirects[url]
            resp = urllib.response.addinfourl(io.BytesIO(b""), hdrs, url, code=self.code)
            resp.msg = "Found"
            return resp
        resp = urllib.response.addinfourl(io.BytesIO(RSS), hdrs, url, code=200)
        resp.msg = "OK"
        return resp

    http_open = https_open


def _patch_default_opener(monkeypatch, fake):
    real = feeds.guarded_opener
    monkeypatch.setattr(feeds, "guarded_opener", lambda: real(fake))


@pytest.mark.parametrize("target", [
    "https://news.google.com/rss/search?q=site:example.invalid",
    "https://www.news.google.com./rss/x",
    "https://news.google.co.in/rss/x",
    "CHAIN",                                                        # an allowed hop first, then Google
])
@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_g278_http_get_refuses_a_redirect_to_news_google_before_following(monkeypatch, target, code):
    start = "https://example.invalid/rss"
    if target == "CHAIN":                                           # relative Location, then Google
        fake = FakeHTTPS({start: "/rss/x",
                          "https://example.invalid/rss/x": "https://news.google.com/rss/x"}, code)
    else:
        fake = FakeHTTPS({start: target}, code)
    _patch_default_opener(monkeypatch, fake)
    with pytest.raises(feeds.FeedError, match=r"redirect.*refused.*news\.google"):
        feeds.http_get(start, user_agent="t", timeout=1, sleep=lambda s: None)
    assert not [u for u in fake.calls if feeds.forbidden_host(u)]   # the forbidden page was never requested
    assert fake.calls[0] == start


def test_g278_http_get_still_follows_a_redirect_to_an_allowed_host(monkeypatch):
    fake = FakeHTTPS({"https://example.invalid/rss": "https://other.example.invalid/feed.xml"})
    _patch_default_opener(monkeypatch, fake)
    assert feeds.http_get("https://example.invalid/rss", user_agent="t", timeout=1) == RSS
    assert fake.calls == ["https://example.invalid/rss", "https://other.example.invalid/feed.xml"]


def test_g278_http_get_refuses_a_forbidden_start_url_without_any_request():
    calls = []

    def opener(req, timeout=None):
        calls.append(req.full_url)
        raise AssertionError("must not be called")
    with pytest.raises(feeds.FeedError, match="refused"):
        feeds.http_get("https://news.google.com./rss/x", user_agent="t", timeout=1, opener=opener)
    assert calls == []


def test_g278_http_get_refuses_a_final_url_on_news_google_from_any_opener():
    """Backstop for an opener that follows redirects on its own: the final URL is checked before the body is used."""
    class Resp:
        def geturl(self):
            return "https://news.google.com/rss/x"

        def read(self):
            raise AssertionError("body must not be read")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    with pytest.raises(feeds.FeedError, match="refused"):
        feeds.http_get("https://example.invalid/rss", user_agent="t", timeout=1, opener=lambda req, timeout=None: Resp())


def test_g278_run_records_the_redirected_feed_as_failed_with_a_clear_reason(monkeypatch):
    fake = FakeHTTPS({"https://example.invalid/a": "https://news.google.com/rss/search?q=x"})
    _patch_default_opener(monkeypatch, fake)
    cfg = {"feeds": [{**GOOD, "id": "syn_a", "url": "https://example.invalid/a"},
                     {**GOOD, "id": "syn_b", "url": "https://example.invalid/b"}],
           "user_agent": "t", "timeout_s": 1, "retries": 0, "retry_sleep_s": 0, "pause_between_feeds_s": 0}
    doc = feeds.run(cfg, date=dt.date(2026, 12, 18), now=dt.datetime(2026, 12, 18, 10, 0, tzinfo=feeds.IST),
                    holidays=feeds.load_holidays(), mapper=feeds.HeadlineMapper(None, [], []),
                    get=feeds._live_get(cfg))
    by_id = {f["id"]: f for f in doc["feeds"]}
    assert by_id["syn_a"]["status"] == "failed"
    assert "FeedError" in by_id["syn_a"]["error"] and "news.google.com" in by_id["syn_a"]["error"]
    assert by_id["syn_b"]["status"] == "empty"                      # the other feed is untouched
    assert fake.calls == ["https://example.invalid/a", "https://example.invalid/b"]
