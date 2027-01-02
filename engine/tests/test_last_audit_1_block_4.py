"""Last Audit 1, Block 4 (plan/Audit_report.md 19.7, register D271): what must run without Claude. RBI's new website, the switches, the stocks
NSE removed, the hand route of the index files, the health check and the renewals. Offline; SYNTHETIC unless a line says otherwise."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
sys.path.insert(0, str(ENGINE))
import benchmarks as bm  # noqa: E402
import loaders  # noqa: E402
import test_b3_health_report as hb  # noqa: E402
import test_health_summary_script as hs  # noqa: E402
from decision import prices, redfeed  # noqa: E402
from ops import expiry, health_report as hr  # noqa: E402
from redflags import archive, company_map, rules, sources  # noqa: E402
from sources import net  # noqa: E402
from universe import constituents  # noqa: E402

IST = sources.IST
FIX = ENGINE / "tests" / "fixtures" / "redflags"
CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))
RBI = next(s for s in CFG["sources"] if s["id"] == "rbi_press_releases")
NOW = dt.datetime(2027, 1, 4, 8, 40, tzinfo=IST)


# ================================================================ RBI's new website
def site(rows, per_page=50, broken=()):
    """RBI's list as a fake website: rows = [(day, title)], newest first. -> (http, the pages asked)."""
    asked = []

    def http(url):
        page = int((re.search(r"[?&]page=(\d+)", url) or [0, 1])[1])
        asked.append(page)
        if page in broken:
            raise net.HttpError("SYNTHETIC outage")
        part = list(enumerate(rows))[(page - 1) * per_page:page * per_page]
        return 200, {}, "<ul>" + "".join(f'<li class="results__row"><span class="card__date"> {d:%B %d, %Y} </span><a class="card__title" href="/press-releases/r-{1000 - n}"><span class="sr-only">{d:%B %d, %Y}, </span>'
                                         f"<span>{t}</span></a></li>" for n, (d, t) in part) + "</ul>"
    return http, asked


def days(first, n, a_day=10):
    """n days back from `first`, a_day releases on each."""
    return [(first - dt.timedelta(days=k), f"release {k}-{i}") for k in range(n) for i in range(a_day)]


def test_the_list_is_read_page_by_page_until_nothing_is_left_out():
    http, asked = site(days(dt.date(2027, 1, 4), 60))
    items, st = sources.read_source(RBI, http=http, now=NOW, since=dt.date(2026, 12, 23))
    assert st["status"] == "ok" and st["error"] is None and asked == [1, 2, 3]
    assert {i["published_ist"][:10] for i in items} == {(dt.date(2026, 12, 23) + dt.timedelta(days=k)).isoformat() for k in range(13)} and len(items) == 130
    http, asked = site(days(dt.date(2027, 1, 4), 60))
    assert sources.read_source(RBI, http=http, now=NOW, since=dt.date(2027, 1, 2))[1]["items"] == 30 and asked == [1]       # the usual day: one page


def test_half_a_list_never_looks_like_a_whole_one():
    http, _ = site(days(dt.date(2027, 1, 4), 60), broken=(2,))
    items, st = sources.read_source(RBI, http=http, now=NOW, since=dt.date(2026, 12, 23))
    assert items == [] and st["status"] == "failed" and "outage" in st["error"]
    first = site(days(dt.date(2027, 1, 4), 60))[0](RBI["url"])
    items, st = sources.read_source(RBI, http=lambda url: first, now=NOW, since=dt.date(2026, 12, 23))      # the page number means nothing any more
    assert items == [] and st["status"] == "failed" and "nothing new" in st["error"]
    http, asked = site(days(dt.date(2027, 1, 4), 90))
    items, st = sources.read_source(RBI, http=http, now=NOW, since=dt.date(2026, 10, 20))
    assert len(asked) == sources.MAX_PAGES and st["status"] == "ok" and "read back to" in st["error"] and "may be missing" in st["error"]


def test_the_home_page_in_place_of_the_list_is_a_failure():
    """1 Jan 2027: the old address of the RSS feed led to the home page."""
    items, st = sources.read_source(RBI, http=lambda u: (200, {}, "<!DOCTYPE html><html><body><a href='/press-releases'>Press Releases</a></body></html>"), now=NOW)
    assert items == [] and st["status"] == "failed" and "page changed" in st["error"]


def item(day, title, link="https://www.rbi.org.in/press-releases/x-1"):
    return {"source": RBI["id"], "source_name": "RBI", "source_kind": "official", "title": title, "link": link, "published_ist": f"{day}T00:00:00+05:30",
            "date_only": True, "raw_text": "", "category": None, "subject": None}


OLD = "https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64305"


def test_how_far_back_follows_from_what_is_stored():
    since = lambda items: archive.read_since(items, NOW, CFG)  # noqa: E731
    assert since([]) == {RBI["id"]: dt.date(2026, 12, 5)}                                       # nothing stored: the whole lookback
    assert since([item("2026-12-31", "a", OLD)]) == {RBI["id"]: dt.date(2026, 12, 5)}           # the old list held ten, some were never read
    assert since([item("2026-12-31", "a", OLD), item("2027-01-02", "b")]) == {RBI["id"]: dt.date(2027, 1, 1)}
    assert since([item("2026-12-20", "b")]) == {RBI["id"]: dt.date(2026, 12, 19)}               # two weeks without an answer: two weeks are read


def test_one_release_with_its_old_and_its_new_address_counts_once(tmp_path):
    title = "Reserve Bank of India imposes monetary penalty on Beed District Central Co-operative Bank Ltd., Maharashtra"
    old = item("2026-12-31", title, OLD) | {"published_ist": "2026-12-31T18:10:00+05:30", "date_only": False}
    both, added = archive.combine([item("2026-12-31", title)], [old], CFG)
    assert len(both) == 1 and added == 0
    archive.write_files(tmp_path, archive.merge_live(tmp_path, [old], NOW, CFG))
    assert archive.merge_live(tmp_path, [item("2026-12-31", title)], NOW, CFG) == {}
    assert len(archive.combine([item("2026-12-31", title)], [item("2026-12-30", title, OLD)], CFG)[0]) == 2        # another day = another release


def test_a_release_without_a_page_of_its_own_is_read_and_a_row_that_cannot_be_read_is_counted():
    """Three of the 50 rows of 2 Jan 2027 had no link, or a PDF only; they were left out without a word."""
    def row(day, title, link="", css="card__title"):
        return f'<li class="results__row"><span class="card__date"> {day} </span><span class="{css}">{link}{title}{"</a>" if link else ""}</span></li>'
    day = "January 02, 2027"
    penalty = "Reserve Bank of India imposes monetary penalty on The Karnataka Bank Limited"
    items, counts = sources.parse(row(day, penalty) + row("January 01, 2027", penalty) + row(day, "a PDF", '<a href="https://media.rbi.org.in/x/1.pdf">')
                                  + row(day, "another host", '<a href="https://example.invalid/1">') + row("soon", "no date") + row(day, "no title", css="other"), RBI)
    page = "https://www.rbi.org.in/press-releases"
    assert [(i["title"], i["link"]) for i in items] == [(penalty, page), (penalty, page), ("a PDF", "https://media.rbi.org.in/x/1.pdf"), ("another host", page)]
    assert counts == {"items_total": 6, "bad_date": 1, "bad_link": 0, "no_title": 1}
    # two releases that share the address of the list stay two pieces of evidence, each with its own day; the read of the next day starts from them
    uni = company_map.Universe.load(ENGINE / "config/universe/all_companies.csv")
    group, = rules.evaluate(items, [], lambda **kw: company_map.resolve(uni, **kw), now=NOW)["groups"]
    assert group["symbol"] == "KTKBANK" and [e["published_ist"][:10] for e in group["evidence"]] == ["2027-01-02", "2027-01-01"]
    assert archive.read_since(items, NOW, CFG) == {RBI["id"]: dt.date(2027, 1, 1)}


def test_the_penalty_of_1_january_is_found_and_shown_without_a_link(tmp_path):
    """REAL: the release that no run had read by 2 Jan 2027. RBI's policies ask for a permission before a link to an inner page is set."""
    page = (FIX / "rbi_press_releases_2027-01-02.html").read_text(encoding="utf-8")
    older = "<li class='results__row'><p class='card__date'>December 01, 2026</p><a class='card__title' href='/press-releases/older-1'>older</a></li>"

    def http(url):
        if "rbi.org.in" not in url:
            raise net.HttpError("SYNTHETIC outage")
        return 200, {}, page.replace("</ul>", older + "</ul>", 1)
    doc, summary = redfeed.build(CFG, now=NOW, universe_csv=ENGINE / "config/universe/all_companies.csv", facts_docs=[], http=http, archive_root=tmp_path)
    row, = doc["items"]
    assert (row["symbol"], row["type"], row["level"]) == ("KTKBANK", "sebi_or_regulator_order", "SUSPECTED") and summary["official_ok"] == [RBI["id"]]
    clean, counts = redfeed.clean_doc(doc)
    shown, = redfeed.rows_for_latest(clean)
    assert shown["symbol"] == "KTKBANK" and shown["level"] == "SUSPECTED" and "Karnataka Bank" in json.dumps(shown["evidence"])
    assert "rbi.org.in/press-releases" not in json.dumps(shown) and counts["links_removed"] >= 1
    assert list(summary["archive_files"]) == ["2027-01-01/official_2027-01-01.json"]
    (tmp_path / "rf.json").write_text(json.dumps(clean), encoding="utf-8")
    events, news, status = loaders.load_red_flags(tmp_path / "rf.json", NOW, 96)                 # the rank model still sees the event, and no fault is said
    assert events == {"KTKBANK": [{"type": "sebi_or_regulator_order"}]} and news == [] and status["error"] is None


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_the_job_between_the_runs_heals_a_pause(tmp_path, monkeypatch):
    """Nothing could be read for twelve days: the first start that gets an answer reads all of them, the next one a single page."""
    real = dt.datetime.now(IST).date()
    git(tmp_path, "init", "-q", "--bare", "-b", archive.BRANCH, "o.git")
    git(tmp_path, "clone", "-q", str(tmp_path / "o.git"), "s")
    s = tmp_path / "s"
    stored = (real - dt.timedelta(days=12)).isoformat()
    archive.write_files(s, archive.merge_live(s, [item(stored, "the last one read")], dt.datetime.now(IST), CFG))
    git(s, "checkout", "-q", "-B", archive.BRANCH), git(s, "add", "-A"), git(s, "commit", "-q", "-m", "seed"), git(s, "push", "-q", "origin", archive.BRANCH)
    monkeypatch.setenv("ARCHIVE_REMOTE", str(tmp_path / "o.git")), monkeypatch.setenv("ARCHIVE_SLEEP_S", "0")
    http, asked = site(days(real, 60))
    assert archive.main(["read", "--source", RBI["id"]], http=http) == 0 and asked == [1, 2, 3]
    got = {p[:10] for p in git(tmp_path / "o.git", "ls-tree", "-r", "--name-only", archive.BRANCH).split() if "official_" in p}
    assert got == {(real - dt.timedelta(days=k)).isoformat() for k in range(14)}
    http, asked = site(days(real, 60))
    assert archive.main(["read", "--source", RBI["id"]], http=http) == 0 and asked == [1]


# ================================================================ LA08-1, LA08-2, LA08-6: a switch never stops the daily run
def test_the_start_tests_pass_with_every_switch(tmp_path):
    """The first step of every daily run, in a copy in which the old times, the pause, the own score and all companies are switched on."""
    job = yaml.safe_load((REPO / ".github/workflows/daily_run.yml").read_text(encoding="utf-8"))["jobs"]["run"]
    step = next(s for s in job["steps"] if s.get("id") == "smoke")["run"]
    assert "$SMOKE_TESTS" in step and "--dry-run" in step
    copy_ = tmp_path / "repo"
    shutil.copytree(REPO, copy_, ignore=shutil.ignore_patterns(".git", ".data", "data_branches", "node_modules", "__pycache__", "reports", ".pytest_cache"))
    for rel, old, new in (("website/data/day_times.json", '"active": "early"', '"active": "old"'), ("engine/config/model.json", '"paused": false', '"paused": true'),
                          ("engine/config/model.json", '"quality_source": "nse_quality_lists"', '"quality_source": "own_score"'),
                          ("engine/config/model.json", '"active": "nifty500"', '"active": "all"')):
        p = copy_ / rel
        text = p.read_text(encoding="utf-8")
        assert text.count(old) + text.count(new) == 1, (rel, old)            # one place, as the runbook says; it may be switched already
        p.write_text(text.replace(old, new), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST")}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *job["env"]["SMOKE_TESTS"].split()], cwd=copy_, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:]
    r = subprocess.run([sys.executable, "engine/run_daily.py", "--dry-run", "--out", str(tmp_path / "l.json")], cwd=copy_, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.rstrip().splitlines()[-1].startswith("PASS "), (r.stdout + r.stderr)[-2000:]
    doc = json.loads((tmp_path / "l.json").read_text(encoding="utf-8"))
    assert doc["paused"] is True and not [a for a in doc["actions"] if a["action"] == "BUY"] and [a for a in doc["actions"] if a["blocked_by"] == ["PAUSED"]]


def test_the_runbook_names_both_switches():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "**Back to the old times (one switch, D215).**" in text and "**Pause: no new buys (one switch, D26).**" in text
    assert '"paused": false' in (ENGINE / "config/model.json").read_text(encoding="utf-8") or '"paused": true' in (ENGINE / "config/model.json").read_text(encoding="utf-8")


# ================================================================ LA07-1: an evening without a download takes nothing back
SYMS = [f"SYN{i:03d}" for i in range(1, 501)]


def raw_list(symbols):
    return "Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(f"Synthetic {s},Services,{s},EQ,INE{i:06d}01{i % 10}\n" for i, s in enumerate(symbols, 1))


def test_a_failed_download_keeps_the_removed_stocks_blocked(tmp_path):
    ours, fresh = tmp_path / "nifty500.csv", tmp_path / "fresh.csv"
    ours.write_text("symbol,company_name,isin\n" + "".join(f"{s},x,y\n" for s in SYMS))
    fresh.write_text(raw_list(SYMS[2:] + ["NEWONE", "NEWTWO"]))
    t = dt.datetime(2027, 3, 30, 19, 5, tzinfo=IST)
    status = constituents.universe_status(ours, fresh, None, t)
    assert prices.universe_removed(status) == {"SYN001": "2027-03-30", "SYN002": "2027-03-30"}
    for k in range(1, 4):                                        # three evenings without the file, then one with a wrong page
        status = constituents.universe_status(ours, tmp_path / "none.csv", status, t + dt.timedelta(days=k))
        assert status["status"] == "stale" and prices.universe_removed(status) == {"SYN001": "2027-03-30", "SYN002": "2027-03-30"}
        assert (status["added"], status["added_count"], status["removed_count"]) == (["NEWONE", "NEWTWO"], 2, 2)
    fresh.write_text("<html>blocked</html>")
    status = constituents.universe_status(ours, fresh, status, t + dt.timedelta(days=4))
    assert set(prices.universe_removed(status)) == {"SYN001", "SYN002"}
    assert "SYN001" in prices.universe_status_entry(status)["error"]
    # the reviewed file takes one of them out: only the other one stays blocked, still without a download
    ours.write_text("symbol,company_name,isin\n" + "".join(f"{s},x,y\n" for s in SYMS[1:] + ["NEWONE"]))
    status = constituents.universe_status(ours, tmp_path / "none.csv", status, t + dt.timedelta(days=5))
    assert prices.universe_removed(status) == {"SYN002": "2027-03-30"} and status["added"] == ["NEWTWO"]
    # a status that had not named all of them stays closed for every stock
    short = constituents.universe_status(ours, None, {**status, "removed_count": 30}, t + dt.timedelta(days=6))
    assert None in prices.universe_removed(short)
    never = constituents.universe_status(ours, None, None, t)
    assert never["status"] == "stale" and prices.universe_removed(never) == {}


# ================================================================ LA04-2: the hand route of the index files
BENCH = ENGINE / "config" / "benchmarks"


@pytest.fixture()
def hand(tmp_path):
    """The committed files, and a fetch without `start` (the four 5-year files and the optional one, as niftyindices gives them)."""
    stored, fetched = tmp_path / "stored", tmp_path / "fetched"
    shutil.copytree(BENCH, stored), fetched.mkdir()
    man = json.loads((BENCH / "manifest.json").read_text(encoding="utf-8"))
    five = {n: e for n, e in man["files"].items() if e.get("history") != "long"}
    for n in five:
        shutil.copy(BENCH / n, fetched / n)
    (fetched / "nifty_alpha_lowvol30_tri.csv").write_text("date,tri\n2026-12-31,1\n")
    extra = {"nifty_alpha_lowvol30_tri.csv": {"sha256": bm.sha256(b"date,tri\n2026-12-31,1\n"), "index_name": "X", "kind": "total return"}}
    top = {k: v for k, v in man.items() if k not in ("files", "long_history", "refresh", "last_checked_ist")}
    (fetched / "manifest.json").write_text(json.dumps({**top, "files": {**five, **extra}}), encoding="utf-8")
    return stored, fetched, man


def correct(fetched, name, row, by):
    """niftyindices corrects one old value."""
    p = fetched / name
    lines = p.read_text(encoding="utf-8").splitlines()
    head = lines[0].split(",")
    cells = lines[row].split(",")
    cells[head.index("tri")] = f"{float(cells[head.index('tri')]) * by:.2f}"
    lines[row] = ",".join(cells)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    m = json.loads((fetched / "manifest.json").read_text(encoding="utf-8"))
    m["files"][name]["sha256"] = bm.sha256(p.read_bytes())
    (fetched / "manifest.json").write_text(json.dumps(m), encoding="utf-8")


def test_hand_route_keeps_the_long_files(hand):
    stored, fetched, man = hand
    correct(fetched, "nifty50_tri.csv", 300, 1.00005)                        # within the 0.01% both files may differ by
    new, notes = bm.renew(stored, fetched)
    assert notes == [] and set(new["files"]) == set(man["files"]) and new["long_history"] == man["long_history"]
    assert {p.name for p in stored.glob("*.csv")} == set(new["files"])
    for n, e in new["files"].items():
        assert bm.sha256((stored / n).read_bytes()) == e["sha256"], n
        assert ((stored / n).read_bytes() == (BENCH / n).read_bytes()) == (n != "nifty50_tri.csv"), n
    from algo.data import load_benchmark_dir
    read = load_benchmark_dir(stored)
    assert read["problems"] == [] and min(read["TRI"]["NIFTY 50"]["points"]) == "2005-04-01"


def test_a_long_file_that_no_longer_agrees_is_named(hand, capsys):
    stored, fetched, _ = hand
    correct(fetched, "nifty50_tri.csv", 300, 1.01)
    assert bm.main(["renew", "--stored", str(stored), "--fetched", str(fetched)]) == 0
    out = capsys.readouterr().out
    assert "::warning::nifty50_tri_long.csv: 1 day(s) differ" in out and out.count("::warning::") == 1


def test_a_fetch_that_is_not_whole_changes_nothing(hand):
    stored, fetched, _ = hand
    before = {p.name: p.read_bytes() for p in stored.iterdir()}
    (fetched / "nifty200_quality30_tri.csv").write_text("cut off")
    assert bm.main(["renew", "--stored", str(stored), "--fetched", str(fetched)]) == bm.MERGE_REFUSED_RC
    (fetched / "manifest.json").unlink()
    with pytest.raises(bm.BenchmarkError, match="nothing renewed"):
        bm.renew(stored, fetched)
    assert {p.name: p.read_bytes() for p in stored.iterdir()} == before


# ================================================================ LA08-3: a dead official list is named
LISTS = ("sebi_rss", "rbi_press_releases", "ibbi_public_announcements")


def with_sources(down=(), part=(), heads="ok", **kw):
    d = hb.latest(**kw)
    src = d["pipeline_status"]["sources"]
    for k in LISTS:
        src[f"red_flags_{k}"] = {"status": "failed" if k in down else "ok", "error": "HTTP 503" if k in down else "read back to 2027-01-02 only" if k in part else None, "items": 0}
    src["red_flags_nse_rss_announcements"] = {"status": "disabled", "error": "BLOCKED from GitHub", "items": 0}
    src["news_feeds"] = {"status": heads, "error": None}
    return d


def health(doc, day=11):
    return hb.build(hb.at(day, 11, 30), latest=doc)


def test_a_dead_sebi_list_is_named():
    rec = health(with_sources(down=("sebi_rss",)))
    line, = [n for n in rec["notes"] if "SEBI" in n]
    assert "did not answer" in line and "HTTP 503" in line and rec["checks"]["official_lists"]["state"] == "AMBER" and rec["ok"]
    rec = health(with_sources(part=("rbi_press_releases",), heads="failed"))
    assert any("RBI was read only in part" in n for n in rec["notes"]) and any("no headline feed answered" in n for n in rec["notes"]) and rec["ok"]
    rec = health(with_sources())
    assert rec["checks"]["official_lists"] == {"state": "OK", "down": [], "in_part": [], "headlines": True}


def test_all_three_lists_down_is_a_problem():
    rec = health(with_sources(down=LISTS))
    assert ("OPERATIONAL", "official_lists") in hb.classes(rec) and not rec["ok"]
    rec = health(with_sources(down=LISTS, published="2026-12-10T10:38:00+05:30"))               # a list of another day says nothing about today
    assert rec["checks"]["official_lists"] == {"state": "NO_LIST_TODAY"} and ("OPERATIONAL", "official_lists") not in hb.classes(rec)


def test_the_daily_mail_says_what_to_do(tmp_path):
    """Before: "Nothing is broken today" with three dead lists, and a line without a step for the others."""
    bad = health(with_sources(down=LISTS))
    text = next(p["text"] for p in bad["problems"] if p["check"] == "official_lists")
    notes = health(with_sources(down=("rbi_press_releases",)))["notes"]
    line = next(n for n in notes if "RBI" in n)
    at = "2026-12-24T11:30:00"
    for records, want in (([hs.rec(at, problems=[hs.prob("official_lists", text)])], ("Not everything is fine today", "SEBI, RBI, IBBI")), ([hs.rec(at, notes=[line])], ("One thing", "official list of RBI"))):
        out = hs.go(tmp_path, records, gemini="busy")
        body = out["mails"][0]["body"] if isinstance(out, dict) else out[0]["mails"][0]["body"]
        assert all(w in body for w in want) and "nseindia.com" in body and "does not know yet" not in body, body


# ================================================================ LA08-4: every dated setting has an end
def test_every_row_of_today_has_an_end():
    rows = expiry.report(dt.date(2027, 1, 2))
    assert [r["key"] for r in rows if r["end"] is None and not r.get("history") and not r.get("missing")] == []
    assert expiry.main(["--today", "2027-01-02"]) == 0


@pytest.mark.parametrize("seen, last", [("2026-12-31", "2027-07-31"), ("2027-06-15", "2028-01-15"), (None, "2027-07-31")])
def test_the_quality_lists_end_seven_months_after_the_last_good_download(seen, last):
    import quality_lists
    row, = [r for r in expiry.report(dt.date(2027, 7, 1), quality={"snapshot": "2026-12-31", "verified_on": seen}) if r["family"] == "quality_lists"]
    assert row["end"] == last and not row["expired"]
    # the same day as the engine's own rule
    snap, end = ENGINE / "config/quality_lists/2026-12-31", dt.date.fromisoformat(last)
    on = dt.date.fromisoformat(seen) if seen else None
    assert quality_lists.load_snapshot(snap, today=end, verified_on=on)["status"] == "ok"
    assert quality_lists.load_snapshot(snap, today=end + dt.timedelta(days=1), verified_on=on)["status"] == "QUALITY_LISTS_STALE"
    probs, _ = hr.constants_ending([row], end - dt.timedelta(days=14))
    assert [p["end"] for p in probs] == [last]                                                  # Jay is mailed before the Buys stop


def test_a_download_that_fails_for_weeks_is_said():
    q = {"snapshot": "2026-10-20", "verified_on": "2026-11-05"}
    d = with_sources()
    d["pipeline_status"]["sources"]["quality_lists"] = q
    chk, notes = hr.quality_snapshot_check(d)
    assert chk["state"] == "AMBER" and "QUALITY_LISTS_NOT_RENEWED" in notes[0] and "36 days" in notes[0]
    q["verified_on"] = "2026-11-06"
    assert hr.quality_snapshot_check(d)[1] == []
    assert hr.quality_snapshot_check(None)[1] == []


# ================================================================ LA08-7: a change of the times makes no false slot
def test_a_change_of_times_makes_no_false_slot():
    """1 Jan 2027: the timer started at 08:46 and 08:50, as it should; in the evening the file said 08:50 and 08:55."""
    before = [hb.trun(1, "daily_run.yml", "daily-run mode morning trigger timer attempt 1", 10, 8, 46),
              hb.trun(2, "health_check.yml", "health-check trigger timer slot reader_1030", 10, 8, 50),
              hb.trun(3, "health_check.yml", "health-check trigger timer slot daily", 10, 11, 45)]
    chk, notes = hr.timer_slots_check(hb.at(11, 6, 32), before)
    s = {x["slot"]: x["state"] for x in chk["slots"]}
    assert [s[k] for k in ("morning_backup", "reader_alert", "health_check")] == ["OK"] * 3 and not [n for n in notes if "morning_backup" in n or "reader_alert" in n]
    chk, notes = hr.timer_slots_check(hb.at(11, 6, 32), before[1:])                             # no start at all that day is still named
    assert {x["slot"]: x["state"] for x in chk["slots"]}["morning_backup"] == "MISSING"
    chk, _ = hr.timer_slots_check(hb.at(10, 12, 0), before[2:])                                 # on the day itself the window counts
    assert {x["slot"]: x["state"] for x in chk["slots"]}["health_check"] == "MISSING"


# ================================================================ LA08-8: an optional number makes no red day
def test_an_optional_number_makes_no_red_day():
    d = with_sources()
    d["pipeline_status"]["sources"]["constants_expiry"] = {"expired": [{"family": "fund_charges", "key": "index_fund_charges", "since": "2026-12-05", "kind": "review_by"}]}
    rec = health(d)
    assert rec["ok"] and rec["checks"]["constants"]["expired"] == ["index_fund_charges"] and any(n.startswith("optional: index_fund_charges ended") for n in rec["notes"])
    late = copy.deepcopy(d)
    late["pipeline_status"]["sources"]["constants_expiry"]["expired"][0]["since"] = "2026-11-20"
    assert not [n for n in health(late)["notes"] if n.startswith("optional")]                   # two weeks of it are enough
    d["pipeline_status"]["sources"]["constants_expiry"]["expired"].append({"family": "other_rates", "key": "ppf_rate", "since": "2026-12-05", "kind": "valid_until"})
    assert ("OPERATIONAL", "constants") in hb.classes(health(d))
    probs, notes = hr.constants_ending(expiry.report(dt.date(2027, 1, 17)), dt.date(2027, 1, 17))
    assert probs == [] and [n for n in notes if n.startswith("optional: index_fund_charges ends on 2027-01-31")]


# ================================================================ LA08-10: a job that writes runs on main only
# company_figures.yml starts from Jay's upload branch and works on a copy of main; benchmarks_probe.yml writes only the branch named by hand;
# algo_stats.yml checks out main itself; market_data.yml is verify-only elsewhere; ci.yml writes only its log
NOT_ON_MAIN = {"company_figures.yml", "benchmarks_probe.yml", "algo_stats.yml", "market_data.yml", "ci.yml"}


def test_every_writing_job_runs_on_main_only():
    seen = set()
    for p in sorted((REPO / ".github/workflows").glob("*.yml")):
        wf = yaml.safe_load(p.read_text(encoding="utf-8"))
        for name, job in wf["jobs"].items():
            rights = job.get("permissions", wf.get("permissions")) or {}
            if not isinstance(rights, dict) or rights.get("contents") != "write":
                continue
            text = json.dumps({k: job.get(k) for k in ("if", "steps")})
            if p.name not in NOT_ON_MAIN:
                assert "refs/heads/main" in text or "ref\": \"main" in text, f"{p.name} {name}"
            seen.add(p.name)
    assert {"health_check.yml", "probe_sources.yml", "web_articles.yml", "redflag_probe.yml", "filings_fetch.yml", "gemini_import.yml"} <= seen


def test_the_health_check_started_on_another_branch_writes_nothing():
    steps = yaml.safe_load((REPO / ".github/workflows/health_check.yml").read_text(encoding="utf-8"))["jobs"]["health"]["steps"]
    r = lambda ref: subprocess.run(["bash", "-e", "-c", steps[0]["run"]], env={**os.environ, "GITHUB_REF": ref}, capture_output=True, text=True).returncode  # noqa: E731
    assert r("refs/heads/main") == 0 and r("refs/heads/fix/x") == 1
