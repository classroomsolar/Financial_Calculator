"""NR-1 web articles (engine/news/web_articles.py; G015, G130, ST9-1, ST9-3, AD7, D32) and the G131 feed terms
records (engine/config/news_feeds.json). Offline only: SYNTHETIC sites, feeds and pages, a fake getter that records
every URL it is asked for - never the network."""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from news import feeds, web_articles as wa
from news.copycheck import words

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
IST = wa.IST
NOW = dt.datetime(2026, 12, 21, 8, 43, tzinfo=IST)            # a Monday
FRI = dt.datetime(2026, 12, 18, 8, 43, tzinfo=IST)
UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"
ROBOTS_OK = "User-agent: *\nDisallow: /private/\n"
ROBOTS_NO_NEWS = "User-agent: *\nDisallow: /news/\n"

BODY = ("<html><head><script>var x = 'ignore me';</script></head><body><h1>SYNTHETIC page</h1>"
        "<p>Synthetic Alpha Ltd defaults on bond payment of Rs 200 crore. Its shares fell 7.5% on the news.</p>"
        "<p>Broker Synthetic Capital says buy Synthetic Alpha with a target price of Rs 1,450 over the next twelve "
        "months because the long running restructuring of its debt is finally showing visible progress now.</p>"
        "</body></html>")


class FakeMapper:
    def map(self, title):
        return ("SYNTHA", "") if "Synthetic Alpha" in (title or "") else (None, "")


def rss(*items):
    body = "".join(f"<item><title>{t}</title><link>{link}</link><pubDate>{d}</pubDate>"
                   f"<description>SYNTHETIC description</description></item>" for t, link, d in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>S</title>{body}</channel></rss>'.encode()


SAT = "Sat, 19 Dec 2026 10:00:00 +0530"
SUN = "Sun, 20 Dec 2026 10:00:00 +0530"
THU = "Thu, 17 Dec 2026 10:00:00 +0530"


def site(verdict="ALLOWS", markers=("premium-wall",)):
    return {"id": "syn", "publisher": "SYNTHETIC", "host": "syn.example", "rss_feed_ids": ["syn_feed"],
            "robots_url": "https://syn.example/robots.txt", "paywall_markers": list(markers),
            "terms": {"verdict": verdict, "url": "https://syn.example/terms", "read_on": "2026-12-18"}}


FEEDS_CFG = {"user_agent": UA, "feeds": [{"id": "syn_feed", "url": "https://syn.example/rss", "route": "direct"}]}


def cfg_of(*sites):
    return {"sites": [copy.deepcopy(s) for s in sites]}


class Getter:
    def __init__(self, pages: dict):
        self.pages, self.asked = pages, []

    def __call__(self, url):
        self.asked.append(url)
        v = self.pages.get(url)
        if isinstance(v, Exception):
            raise v
        if v is None:
            raise wa.FetchError("HTTP 404", 404)
        return v.encode() if isinstance(v, str) else v


def pages(robots=ROBOTS_OK, article=BODY, items=None):
    items = items or [("SYNTHETIC: Synthetic Alpha defaults", "https://syn.example/news/a1.html", SAT)]
    p = {"https://syn.example/robots.txt": robots, "https://syn.example/rss": rss(*items)}
    for _t, link, _d in items:
        p[link] = article
    return p


def go(sites, getter, headlines=None, since=FRI):
    return wa.run(cfg_of(*sites), since=since, now=NOW, get=getter, mapper=FakeMapper(), feeds_cfg=FEEDS_CFG,
                  headlines=headlines)


# ------------------------------------------------------------------ G130 / ST9-1 gate
def test_terms_forbid_site_never_fetches_body():
    g = Getter(pages())
    heads = [{"title": "SYNTHETIC: Synthetic Alpha defaults", "link": "https://syn.example/news/a1.html",
              "feed_id": "syn_feed"}]
    doc = go([site("FORBIDS")], g, headlines=heads)
    assert g.asked == []                                    # nothing of the site is fetched, not even robots.txt
    s = doc["sites"][0]
    assert s["status"] == "TERMS_BLOCKED" and doc["status"] == "TITLES_ONLY"
    assert s["items"] == [{"title": "SYNTHETIC: Synthetic Alpha defaults", "url": "https://syn.example/news/a1.html",
                           "status": "TERMS_BLOCKED"}]


def test_terms_not_verified_fails_closed():
    assert wa.site_gate(site("NOT_VERIFIED"), ROBOTS_OK, "/news/a1.html", UA) == "TERMS_BLOCKED"
    assert wa.site_gate({"id": "x"}, ROBOTS_OK, "/news/a1.html", UA) == "TERMS_BLOCKED"   # no terms record at all
    g = Getter(pages())
    assert go([site("NOT_VERIFIED")], g)["sites"][0]["status"] == "TERMS_BLOCKED" and g.asked == []


def test_robots_disallow_skips_article():
    assert wa.site_gate(site(), ROBOTS_NO_NEWS, "/news/a1.html", UA) == "ROBOTS_DISALLOWED"
    assert wa.site_gate(site(), None, "/news/a1.html", UA) == "NOT_CHECKED"
    assert wa.site_gate(site(), ROBOTS_OK, "/news/a1.html", UA) == "BODY_ALLOWED"
    g = Getter(pages(robots=ROBOTS_NO_NEWS))
    doc = go([site()], g)
    assert "https://syn.example/news/a1.html" not in g.asked
    assert doc["sites"][0]["items"][0]["status"] == "ROBOTS_DISALLOWED"
    assert doc["sites"][0]["status"] == "ROBOTS_DISALLOWED"


def test_allowed_body_gives_facts_only():
    doc = go([site()], Getter(pages()))
    it = doc["sites"][0]["items"][0]
    assert it["status"] == "OK" and it["symbols"] == ["SYNTHA"]
    assert it["redflag_types"] == ["debt_default_or_downgrade"]
    assert {"symbol": "SYNTHA", "number": "Rs 200 crore"} in it["numbers"]
    assert it["expert_calls"] == [{"symbol": "SYNTHA", "action": "BUY", "target": "Rs 1,450"}]
    assert "text" not in it and "body" not in it and doc["status"] == "OK"


def test_facts_have_no_text_over_200_chars():
    doc = go([site()], Getter(pages()))

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)
    item = doc["sites"][0]["items"][0]
    assert all(len(s) <= 200 for s in strings(item))


def test_no_field_copies_12_consecutive_body_words():
    item = go([site()], Getter(pages()))["sites"][0]["items"][0]
    body = wa.page_text(BODY)
    assert len(words(body)) > 40
    for k, v in item.items():
        for s in ([v] if isinstance(v, str) else [json.dumps(v)]):
            if k in ("url", "published"):
                continue
            assert not wa.copies_body(s, body), k
    # the copy check itself catches a copied run
    assert wa.copies_body("x " + " ".join(words(body)[5:18]) + " y", body)


def test_premium_marker_is_paywalled():
    g = Getter(pages(article=BODY.replace("<body>", '<body><div class="premium-wall">')))
    it = go([site()], g)["sites"][0]["items"][0]
    assert it["status"] == "PAYWALLED" and "symbols" not in it and it["title"]


def test_http_403_is_blocked():
    p = pages()
    p["https://syn.example/news/a1.html"] = wa.FetchError("HTTP 403", 403)
    assert go([site()], Getter(p))["sites"][0]["items"][0]["status"] == "BLOCKED"
    p = pages()
    p["https://syn.example/robots.txt"] = wa.FetchError("HTTP 403", 403)
    doc = go([site()], Getter(p))
    assert doc["sites"][0]["status"] == "BLOCKED" and doc["status"] == "MISSING"


def test_window_since_last_success_monday_covers_weekend():
    assert wa.window_start(NOW) == FRI                                  # Monday with no last success -> Friday
    assert wa.window_start(NOW, FRI + dt.timedelta(hours=2)) == FRI + dt.timedelta(hours=2)
    items = [("SYNTHETIC: Synthetic Alpha one", "https://syn.example/news/sat.html", SAT),
             ("SYNTHETIC: Synthetic Alpha two", "https://syn.example/news/sun.html", SUN),
             ("SYNTHETIC: Synthetic Alpha old", "https://syn.example/news/thu.html", THU)]
    g = Getter(pages(items=items))
    doc = go([site()], g, since=wa.window_start(NOW))
    urls = [i["url"] for i in doc["sites"][0]["items"]]
    assert urls == ["https://syn.example/news/sat.html", "https://syn.example/news/sun.html"]
    assert "https://syn.example/news/thu.html" not in g.asked


def test_all_sites_failed_is_missing_exit_0(tmp_path, monkeypatch):
    p = {"https://syn.example/robots.txt": wa.FetchError("timed out")}
    doc = go([site()], Getter(p))
    assert doc["status"] == "MISSING" and doc["sites"][0]["status"] == "FAILED"
    out = wa.write(doc, tmp_path)
    assert out == tmp_path / "2026-12-21" / "web_facts_2026-12-21.json" and json.loads(out.read_text())["status"]
    # the CLI never fails: with no body-allowed site it stops before any fetch and exits 0
    monkeypatch.setattr(wa, "load_sources", lambda *a, **k: {"sites": [], "scheduled": False})
    assert wa.main(["--out", str(tmp_path)]) == 0


def test_web_red_flag_is_suspected_only():
    doc = go([site()], Getter(pages()))
    flags = wa.red_flags(doc)
    assert flags and {f["level"] for f in flags} == {"SUSPECTED"}
    assert flags[0]["symbol"] == "SYNTHA" and flags[0]["source"] == "web:syn"


# ------------------------------------------------------------------ the real config (ST9-1, ST9-3)
def test_load_sources_fail_closed_rules(tmp_path):
    bad = {"sites": [site("ALLOWS", markers=()), {**site("MAYBE"), "id": "two"}, {**site("ALLOWS"), "id": "three"}]}
    p = tmp_path / "w.json"
    p.write_text(json.dumps(bad))
    c = wa.load_sources(p)
    v = {s["id"]: (s["terms"]["verdict"], s["body_allowed"]) for s in c["sites"]}
    assert v == {"syn": ("NOT_VERIFIED", False), "two": ("NOT_VERIFIED", False), "three": ("ALLOWS", True)}
    assert c["scheduled"] is True


def test_web_sources_config_has_a_dated_terms_record_per_site():
    raw = json.loads((ENGINE / "config" / "web_sources.json").read_text(encoding="utf-8"))
    fids = {f["id"] for f in feeds.load_config()["feeds"]}
    assert all("body_allowed" not in s for s in raw["sites"]) and "scheduled" not in raw   # derived, never written
    for s in raw["sites"]:
        t = s["terms"]
        assert t["verdict"] in wa.TERMS_VERDICTS and t["url"].startswith("https://"), s["id"]
        assert t.get("read_on") or t.get("tried_on"), s["id"]
        if t["verdict"] != "NOT_VERIFIED":
            assert t["read_on"] and t["clause"], s["id"]
        assert set(s["rss_feed_ids"]) <= fids, s["id"]
        assert s["robots_url"] == f"https://{s['host']}/robots.txt"
    by = {s["id"]: s["terms"]["verdict"] for s in raw["sites"]}
    assert by["bs"] == "FORBIDS" and by["mint"] == "FORBIDS"          # 18.5, G130


def test_workflow_cron_only_when_scheduled():
    wf = (REPO / ".github" / "workflows" / "web_articles.yml").read_text(encoding="utf-8")
    code = "\n".join(ln.split("#", 1)[0] for ln in wf.splitlines())
    has_cron = bool(re.search(r"^\s*schedule:", code, re.M))
    assert has_cron == wa.load_sources()["scheduled"]          # ST9-3: 0 minutes while no site allows bodies
    assert "--check-scheduled" in code and "steps.guard.outputs.scheduled == 'true'" in code


def test_web_articles_workflow_writes_only_web_facts():
    wf = (REPO / ".github" / "workflows" / "web_articles.yml").read_text(encoding="utf-8")
    code = "\n".join(ln.split("#", 1)[0] for ln in wf.splitlines())
    assert set(re.findall(r"refs/heads/([a-z][a-z0-9-]+)", code)) == {"web-facts", "main"}              # main: the guard, started only there
    assert "HEAD:refs/heads/main" not in code and "git push -f" not in code
    assert r"web_facts_[0-9]{4}-[0-9]{2}-[0-9]{2}\.json|website/vercel\.json" in code
    assert "13 3 * * 1-5" in wf and "08:43 IST" in wf                 # the cron to add, with its IST time


# ------------------------------------------------------------------ G131 feed terms
def test_every_feed_has_terms_record_g131():
    cfg = feeds.load_config()
    for f in cfg["feeds"]:
        t = f.get("terms")
        assert t, f["id"]
        assert t["verdict"] in ("ALLOWS", "FORBIDS", "NOT_VERIFIED"), f["id"]
        assert t["terms_url"].startswith("https://") and "clause" in t, f["id"]
        assert t["description_use"] is False, f["id"]      # no terms read allow reuse of <description> (D32)
        if t["verdict"] == "FORBIDS":                      # never a silent keep: the record says why it is still listed
            assert re.search(r"pending Jay|not explicitly forbidden", t["clause"]), f["id"]
    # G255 (a), D144 (19 Dec 2026): the three Google News feeds (FORBIDS) left the list; their verdict stays on record
    assert not [f["id"] for f in cfg["feeds"] if f["route"] != "direct"]
    gn = {d["id"]: d["terms"]["verdict"] for d in cfg["dropped_feeds"] if d["id"].startswith("gnews_")}
    assert gn == {"gnews_bs": "FORBIDS", "gnews_fe": "FORBIDS", "gnews_mc": "FORBIDS"}
    assert "terms_note" in cfg
