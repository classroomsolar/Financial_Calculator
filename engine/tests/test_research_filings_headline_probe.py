"""Batch R step R.3 (10 Dec 2026): the filings headline probe, its offline compare and its workflow. Offline only:
every RSS body below is a FIXTURE written for these tests (invented example headlines, example.invalid links)."""
import base64
import datetime as dt
import gzip
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from research import filings_headline_compare as cmp  # noqa: E402
from research import filings_headline_probe as probe  # noqa: E402

REPO = ENGINE.parent
IST = probe.IST
WF_PATH = REPO / ".github" / "workflows" / "filings_headline_probe.yml"
WF = WF_PATH.read_text(encoding="utf-8")
PUSH_LOG = REPO / ".github" / "scripts" / "push_log.sh"

# ---- FIXTURE: a Google News search RSS in the saved shape (all headlines INVENTED for this test) ----
FIXTURE_GNEWS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>
<generator>NFE/5.0</generator><title>"auditor resignation NSE" - Google News</title>
<link>https://news.google.com/search?q=auditor</link><language>en-IN</language>
<item><title>FIXTURE Examplecorp Industries auditor resigns citing information gaps - Example Times</title>
<link>https://news.google.com/rss/articles/FIXTURE1?oc=5</link><guid isPermaLink="false">FIXTURE1</guid>
<pubDate>Thu, 10 Dec 2026 06:30:00 GMT</pubDate>
<description>&lt;a href="https://example.invalid/a1"&gt;FIXTURE article body text that must never be stored&lt;/a&gt;</description>
<source url="https://example.invalid">Example Times</source></item>
<item><title>FIXTURE SAMPLEX promoter pledges more shares - Sample Daily</title>
<link>https://news.google.com/rss/articles/FIXTURE2?oc=5</link><guid isPermaLink="false">FIXTURE2</guid>
<pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate>
<description>FIXTURE second body text</description>
<source url="https://example.invalid">Sample Daily</source></item>
<item><title>FIXTURE {long}</title>
<link>https://news.google.com/rss/articles/FIXTURE3?oc=5</link>
<pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate>
<source url="https://example.invalid">Long Wire</source></item>
</channel></rss>""".replace("{long}", "x" * 400).encode()

FIXTURE_NSE = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>NSE FIXTURE</title>
<item><title>FIXTURE EXAMPLECO - Resignation of Statutory Auditor</title>
<link>https://nsearchives.nseindia.com/corporate/FIXTURE.pdf</link>
<description>FIXTURE filing text that must never be stored</description><pubDate>10-Dec-2026 09:05:00</pubDate></item>
</channel></rss>"""


def cfg(**kw):
    c = probe.load_config()
    c = {**c, "retry_sleep_s": 0, "pause_between_requests_s": 0, **kw}
    return c


def nse_cfg():
    return {"user_agent": "UA-NSE-FIXTURE", "feeds": [{"name": "Announcements", "url": "https://nse.example.invalid/a.xml"},
                                                      {"name": "Insider Trading", "url": "https://nse.example.invalid/i.xml"}]}


def fake_fetch(table):
    """table: url substring -> (http_status, body) or an Exception."""
    calls = []

    def f(url, ua, timeout):
        calls.append((url, ua))
        for key, val in table.items():
            if key in url:
                if isinstance(val, Exception):
                    return None, b"", f"{type(val).__name__}: {val}"
                return val[0], val[1], None
        return None, b"", "URLError: no route (fixture)"
    f.calls = calls
    return f


# ---------------------------------------------------------------- config
def test_config_is_marked_research_only_and_has_the_fixed_queries_and_stop_date():
    c = probe.load_config()
    assert "RESEARCH PROBE ONLY" in c["_note"] and "NOT an allowed daily source" in c["_note"]
    assert c["stop_after"] == "2026-12-24" and c["max_title_chars"] == 200
    ids = [q["id"] for q in c["queries"]]
    assert len(ids) == len(set(ids)) >= 6
    qs = " | ".join(q["q"] for q in c["queries"])
    for want in ("site:nseindia.com", "auditor resignation NSE", "pledge creation promoter NSE", "SEBI order company",
                 "NCLT insolvency listed company", "credit rating downgrade NSE"):
        assert want in qs
    assert c["google_news_url"].startswith("https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en")


def test_the_probe_config_is_not_read_by_the_daily_engine():
    for p in list((ENGINE / "decision").glob("*.py")) + [ENGINE / "run_daily.py"] + list((ENGINE / "news").glob("*.py")):
        assert "filings_headline_probe" not in p.read_text(encoding="utf-8"), p.name


def test_query_url_is_encoded_and_carries_the_recency():
    u = probe.query_url(cfg(), "auditor resignation NSE")
    assert u == ("https://news.google.com/rss/search?q=auditor+resignation+NSE+when%3A2d&hl=en-IN&gl=IN&ceid=IN:en")


# ---------------------------------------------------------------- parser
def test_parser_reads_title_link_source_pubdate_only_and_truncates_titles():
    state, note, n, items = probe.parse_rss(FIXTURE_GNEWS, max_items=100, max_title=200)
    assert (state, note, n) == ("ok", None, 3)
    assert [set(i) for i in items] == [set(probe.ITEM_FIELDS)] * 3
    assert probe.ITEM_FIELDS == ("title", "link", "source", "pub_date")
    a = items[0]
    assert a["title"].startswith("FIXTURE Examplecorp") and a["source"] == "Example Times"
    assert a["link"] == "https://news.google.com/rss/articles/FIXTURE1?oc=5"
    assert a["pub_date"] == "2026-12-10T12:00:00+05:30"
    assert len(items[2]["title"]) == 200 and items[2]["title"].endswith("…")


def test_no_article_text_is_ever_kept():
    _s, _n, _c, items = probe.parse_rss(FIXTURE_GNEWS, max_items=100, max_title=200)
    _s, _n, _c, nse = probe.parse_rss(FIXTURE_NSE, max_items=100, max_title=200)
    blob = json.dumps(items + nse)
    assert "never be stored" not in blob and "body text" not in blob and "description" not in blob
    assert nse[0]["pub_date"] == "2026-12-10T09:05:00+05:30" and nse[0]["source"] == ""


def test_parser_caps_items_but_reports_the_full_count():
    state, _n, n, items = probe.parse_rss(FIXTURE_GNEWS, max_items=1, max_title=200)
    assert state == "ok" and n == 3 and len(items) == 1


@pytest.mark.parametrize("body,why", [(b"<html><body>Access Denied</body></html>", "not RSS"),
                                      (b"\x00\x01garbage", "not RSS"), (b"", "empty body")])
def test_parser_marks_non_rss_as_failed(body, why):
    state, note, n, items = probe.parse_rss(body, max_items=10, max_title=200)
    assert state == "failed" and why in note and n == 0 and items == []


def test_parser_empty_channel_is_empty_not_failed():
    state, note, n, items = probe.parse_rss(b'<rss version="2.0"><channel><title>t</title></channel></rss>', 10, 200)
    assert (state, n, items) == ("empty", 0, [])


# ---------------------------------------------------------------- run: failures recorded honestly
def test_run_records_every_query_and_feed_with_status_and_never_invents():
    f = fake_fetch({"news.google.com/rss/search?q=auditor": (200, FIXTURE_GNEWS),
                    "news.google.com/rss/search?q=site": (503, b"Service Unavailable"),
                    "nse.example.invalid/a.xml": (403, b"<html>Access Denied</html>"),
                    "nse.example.invalid/i.xml": urllib.error.URLError("timed out")})
    now = dt.datetime(2026, 12, 11, 17, 43, tzinfo=IST)
    out = probe.run(cfg(), nse_cfg(), fetch=f, sleep=lambda s: None, now=now)
    assert out["schema_version"] == "filings-headline-probe-1.0" and out["research_only"] is True
    assert out["run_time_ist"] == "2026-12-11T17:43:00+05:30" and out["date_ist"] == "2026-12-11"
    g = {r["id"]: r for r in out["google_news"]}
    assert set(g) == {q["id"] for q in cfg()["queries"]}
    assert g["auditor_resignation"]["state"] == "ok" and g["auditor_resignation"]["http_status"] == 200
    assert g["auditor_resignation"]["item_count"] == 3 and len(g["auditor_resignation"]["items"]) == 3
    assert g["site_nseindia"]["state"] == "failed" and g["site_nseindia"]["http_status"] == 503
    assert g["site_nseindia"]["items"] == [] and g["site_nseindia"]["bytes"] == len(b"Service Unavailable")
    assert g["sebi_order"]["state"] == "failed" and g["sebi_order"]["http_status"] is None
    assert "no route" in g["sebi_order"]["error"]
    n = {r["name"]: r for r in out["nse_feeds"]}
    assert n["Announcements"]["state"] == "failed" and n["Announcements"]["http_status"] == 403
    assert n["Insider Trading"]["state"] == "failed" and n["Insider Trading"]["http_status"] is None
    assert "timed out" in n["Insider Trading"]["error"]
    assert out["summary"] == {"google_news_ok": 1, "google_news_failed": 7, "google_news_empty": 0,
                              "google_news_items": 3, "nse_feeds_ok": 0, "nse_feeds_failed": 2, "nse_feeds_empty": 0}
    # the NSE feeds are sent the reader's exact user agent; Google News gets the probe's honest one
    assert {ua for u, ua in f.calls if "nse.example.invalid" in u} == {"UA-NSE-FIXTURE"}
    assert {ua for u, ua in f.calls if "news.google.com" in u} == {cfg()["user_agent"]}


def test_http_fetch_records_http_errors_and_network_errors():
    class Resp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener_ok(req, timeout):
        assert req.get_header("User-agent") == "UA"
        return Resp(b"<rss/>")

    def opener_403(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"denied"))

    def opener_down(req, timeout):
        raise urllib.error.URLError("Name or service not known")

    assert probe.http_fetch("https://x.example.invalid", "UA", 5, opener=opener_ok) == (200, b"<rss/>", None)
    code, body, err = probe.http_fetch("https://x.example.invalid", "UA", 5, opener=opener_403)
    assert code == 403 and body == b"denied" and "HTTPError" in err
    code, body, err = probe.http_fetch("https://x.example.invalid", "UA", 5, opener=opener_down)
    assert code is None and body == b"" and "Name or service not known" in err


def test_retry_only_on_network_error_429_or_5xx():
    seq = iter([(None, b"", "URLError: x"), (200, FIXTURE_GNEWS, None)])
    calls = []

    def f(url, ua, timeout):
        calls.append(url)
        return next(seq)
    rec = probe.probe_one("https://news.google.com/rss/search?q=a", "UA", cfg(), fetch=f, sleep=lambda s: None)
    assert rec["state"] == "ok" and rec["attempts"] == 2 and len(calls) == 2
    calls.clear()
    rec = probe.probe_one("https://nse.example.invalid/a.xml", "UA", cfg(), fetch=lambda u, a, t: (calls.append(u) or (403, b"x", None)),
                          sleep=lambda s: None)
    assert rec["state"] == "failed" and rec["attempts"] == 1 and len(calls) == 1


def test_error_text_is_short():
    rec = probe.probe_one("https://e.example.invalid", "UA", cfg(retries=0), fetch=lambda u, a, t: (None, b"", "E" * 900),
                          sleep=lambda s: None)
    assert len(rec["error"]) <= 200


# ---------------------------------------------------------------- stop date (auto-stop)
@pytest.mark.parametrize("day,open_", [("2026-12-10", True), ("2026-12-24", True), ("2026-12-25", False),
                                       ("2027-01-05", False)])
def test_window_open_until_the_stop_date_inclusive(day, open_):
    now = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(17, 43), IST)
    assert probe.window_open(cfg(), now) is open_


def test_cli_check_window_and_skip_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(probe, "_now", lambda: dt.datetime(2026, 12, 28, 17, 43, tzinfo=IST))
    assert probe.main(["--check-window"]) == 0
    assert capsys.readouterr().out.strip() == "run=false"
    out = tmp_path / "p.json"
    assert probe.main(["--out", str(out)]) == 0
    assert not out.exists() and "SKIP" in capsys.readouterr().out
    monkeypatch.setattr(probe, "_now", lambda: dt.datetime(2026, 12, 11, 17, 43, tzinfo=IST))
    assert probe.main(["--check-window"]) == 0
    assert capsys.readouterr().out.strip() == "run=true"


def test_cli_writes_one_json_per_run(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "_now", lambda: dt.datetime(2026, 12, 11, 17, 43, tzinfo=IST))
    monkeypatch.setattr(probe, "http_fetch", lambda url, ua, timeout: (200, FIXTURE_GNEWS, None))
    monkeypatch.setattr(probe.time, "sleep", lambda s: None)
    out = tmp_path / "p.json"
    assert probe.main(["--out", str(out)]) == 0
    d = json.loads(out.read_text())
    assert d["date_ist"] == "2026-12-11" and len(d["google_news"]) == 8 and len(d["nse_feeds"]) == 6
    assert all(len(i["title"]) <= 200 for r in d["google_news"] + d["nse_feeds"] for i in r["items"])


# ---------------------------------------------------------------- compare
def probe_file(path, run_time, items):
    doc = {"schema_version": "filings-headline-probe-1.0", "run_time_ist": run_time, "date_ist": run_time[:10],
           "google_news": [{"id": "q1", "query": "fixture", "state": "ok", "items": items}], "nse_feeds": []}
    path.write_text(json.dumps(doc))
    return path


def filings_file(path, date, items, status="OK"):
    doc = {"schema_version": "filings-facts-1.0", "date": date, "status": status, "items": items}
    path.write_text(json.dumps(doc))
    return path


def fitem(symbol, company, published, typ="auditor_resignation"):
    return {"symbol": symbol, "company": company, "type": typ, "title": "FIXTURE", "link": "https://nsearchives.nseindia.com/x.pdf",
            "published_ist": published, "summary": "FIXTURE", "source": "NSE-RSS Announcements"}


def hl(title, pub, link="https://news.google.com/rss/articles/F"):
    return {"title": title, "link": link, "source": "Example Times", "pub_date": pub}


def test_compare_counts_coverage_by_company_name_or_symbol_inside_the_window(tmp_path):
    p = probe_file(tmp_path / "p1.json", "2026-12-11T17:43:00+05:30", [
        hl("FIXTURE Examplecorp Industries auditor quits", "2026-12-11T12:00:00+05:30", "L1"),
        hl("FIXTURE SAMPLX promoter pledge rises", "2026-12-11T13:00:00+05:30", "L2"),
        hl("FIXTURE Oldco Limited default", "2026-12-01T13:00:00+05:30", "L3"),            # outside the window
    ])
    f = filings_file(tmp_path / "f1.json", "2026-12-11", [
        fitem("EXMPLCORP", "Examplecorp Industries Limited", "2026-12-11T09:05:00+05:30"),
        fitem("SAMPLX", "Sample Something Ltd", "2026-12-11T09:10:00+05:30", "pledge_increase"),
        fitem("OLDCO", "Oldco Limited", "2026-12-11T09:20:00+05:30", "default"),
        fitem("NOPRESS", "Quiet Company Ltd", "2026-12-11T09:30:00+05:30"),
    ])
    res = cmp.compare([p], [f])
    assert res["research_only"] is True and res["total"] == {"filing_items": 4, "checkable": 4, "matched": 2,
                                                              "coverage_pct": 50.0}
    by = {i["symbol"]: i for i in res["items"]}
    assert by["EXMPLCORP"]["matched"] and by["EXMPLCORP"]["match_reason"] == "company" and by["EXMPLCORP"]["headline_link"] == "L1"
    assert by["SAMPLX"]["matched"] and by["SAMPLX"]["match_reason"] == "symbol"
    assert not by["OLDCO"]["matched"] and not by["NOPRESS"]["matched"]
    table = cmp.table(res)
    assert "2026-12-11" in table and "50.0" in table and "TOTAL" in table


def test_compare_symbol_match_is_case_sensitive_whole_word_and_short_symbols_skipped(tmp_path):
    p = probe_file(tmp_path / "p.json", "2026-12-11T17:43:00+05:30", [
        hl("FIXTURE a good idea for investors", "2026-12-11T12:00:00+05:30"),
        hl("FIXTURE ABCDEFGH-type rally", "2026-12-11T12:00:00+05:30"),
        hl("FIXTURE AB shares fall", "2026-12-11T12:00:00+05:30")])
    f = filings_file(tmp_path / "f.json", "2026-12-11", [fitem("IDEA", "Zzz Cellular Ltd", "2026-12-11T09:00:00+05:30"),
                                                         fitem("ABCDEF", "Qqq Ltd", "2026-12-11T09:00:00+05:30"),
                                                         fitem("AB", "Www Ltd", "2026-12-11T09:00:00+05:30")])
    res = cmp.compare([p], [f])
    assert res["total"]["matched"] == 0


def test_compare_items_without_a_probe_run_in_the_window_are_not_checkable(tmp_path):
    p = probe_file(tmp_path / "p.json", "2026-12-11T17:43:00+05:30", [])
    f = filings_file(tmp_path / "f.json", "2026-12-20", [fitem("LATECO", "Late Co Ltd", "2026-12-20T09:00:00+05:30")])
    res = cmp.compare([p], [f])
    assert res["total"] == {"filing_items": 1, "checkable": 0, "matched": 0, "coverage_pct": None}
    assert res["items"][0]["checkable"] is False


def test_compare_skips_failed_filings_files_and_notes_them(tmp_path):
    p = probe_file(tmp_path / "p.json", "2026-12-11T17:43:00+05:30", [])
    f = filings_file(tmp_path / "f.json", "2026-12-11", [], status="FAILED")
    res = cmp.compare([p], [f])
    assert res["total"]["filing_items"] == 0 and any("FAILED" in n for n in res["notes"])


def test_compare_cli_writes_json_and_prints_table(tmp_path, capsys):
    p = probe_file(tmp_path / "p.json", "2026-12-11T17:43:00+05:30",
                   [hl("FIXTURE Examplecorp Industries news", "2026-12-11T12:00:00+05:30")])
    f = filings_file(tmp_path / "f.json", "2026-12-11", [fitem("EXMPLCORP", "Examplecorp Industries Ltd", "2026-12-11T09:00:00+05:30")])
    out = tmp_path / "c.json"
    assert cmp.main(["--probe", str(p), "--filings", str(f), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["total"]["coverage_pct"] == 100.0
    assert "TOTAL" in capsys.readouterr().out


# ---------------------------------------------------------------- workflow text
def test_workflow_cron_is_one_weekday_odd_minute_and_dispatch_exists():
    crons = re.findall(r'^\s*- cron: "([^"]+)"', WF, flags=re.M)
    assert crons == ["13 12 * * 1-5"]                     # 12:13 UTC = 17:43 IST, Mon-Fri
    minute = int(crons[0].split()[0])
    assert minute % 2 == 1
    assert "workflow_dispatch: {}" in WF and "pull_request" not in WF


def test_workflow_permissions_are_minimal():
    top = WF.split("\njobs:\n")[0]
    assert re.search(r"\npermissions:\n  contents: read\n", top)
    probe_job = WF.split("\n  probe:\n", 1)[1].split("\n  push:\n", 1)[0]
    push_job = WF.split("\n  push:\n", 1)[1]
    assert "    permissions:\n      contents: read" in probe_job and "contents: write" not in probe_job
    assert "    permissions:\n      contents: write" in push_job
    assert "git push" not in WF and "secrets." not in WF
    assert "filings_headline_probe.py" not in push_job               # the write-token job runs no probe code


def test_workflow_skips_itself_after_the_stop_date_and_pushes_through_push_log():
    assert "--check-window" in WF and "steps.window.outputs.run == 'true'" in WF
    assert "needs.probe.outputs.run == 'true'" in WF
    assert "LOG_DIR: filings_headline_probe" in WF and "LOG_EXT: json" in WF
    assert re.search(r"bash \.github/scripts/push_log\.sh probe-results \S+ filings_headline_probe_latest\.json\n", WF)
    blk = WF.split("- name: Save probe JSON to probe-results branch", 1)[1]
    assert "continue-on-error: true" in blk and "TOKEN: ${{ github.token }}" in blk


# ---------------------------------------------------------------- push_log.sh LOG_DIR / LOG_EXT (run for real)
def _git(*args, cwd):
    r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_push_log_writes_into_a_named_folder_with_json_extension(tmp_path):
    _git("init", "-q", "--bare", str(tmp_path / "remote.git"), cwd=tmp_path)
    src = tmp_path / "x.json"
    src.write_text('{"fixture": true}\n')
    env = {**os.environ, "LOG_REMOTE": str(tmp_path / "remote.git"), "LOG_SLEEP_S": "0", "GITHUB_RUN_ID": "77",
           "GITHUB_SHA": "abc", "GITHUB_RUN_ATTEMPT": "1", "LOG_DIR": "filings_headline_probe", "LOG_EXT": "json"}
    env.pop("TOKEN", None)
    r = subprocess.run(["bash", str(PUSH_LOG), "probe-results", str(src), "filings_headline_probe_latest.json"],
                       cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    fs = _git("ls-tree", "-r", "--name-only", "probe-results", cwd=tmp_path / "remote.git").split()
    day = [f for f in fs if f.startswith("filings_headline_probe/")]
    assert len(day) == 1 and re.fullmatch(r"filings_headline_probe/\d{4}-\d{2}-\d{2}_77\.json", day[0])
    assert "filings_headline_probe_latest.json" in fs and "website/vercel.json" in fs
    assert not any(f.startswith("logs/") for f in fs)


@pytest.mark.parametrize("bad", [("../x", "json"), ("a/b", "json"), ("ok", "j/s"), (".hidden", "json")])
def test_push_log_refuses_bad_dir_or_ext(tmp_path, bad):
    _git("init", "-q", "--bare", str(tmp_path / "remote.git"), cwd=tmp_path)
    src = tmp_path / "x.json"
    src.write_text("{}\n")
    env = {**os.environ, "LOG_REMOTE": str(tmp_path / "remote.git"), "LOG_SLEEP_S": "0", "LOG_DIR": bad[0], "LOG_EXT": bad[1]}
    r = subprocess.run(["bash", str(PUSH_LOG), "probe-results", str(src), "x.json"], cwd=str(tmp_path), env=env,
                       capture_output=True, text=True)
    assert r.returncode == 2 and "::error::" in r.stdout


def test_workflow_payload_round_trip_survives_gzip_base64():
    doc = {"google_news": [{"items": [{"title": "FIXTURE ₹ हिंदी"}]}]}
    raw = json.dumps(doc, ensure_ascii=False).encode()
    assert json.loads(gzip.decompress(base64.b64decode(base64.b64encode(gzip.compress(raw))))) == doc
    assert "gzip -9c /tmp/filings_headline_probe.json | base64 -w0" in WF and "base64 -d | gunzip" in WF
