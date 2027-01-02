"""Audit batch 3 (9 Dec 2026), OPS-10: official red flags must last the 30-day lookback of D20, not the 2-4 days
the publishers' feeds show an item. engine/redflags/archive.py keeps the normalised official items per publication
date on branch redflag-archive; the engine evaluates the live feed plus the archive.

SYNTHETIC feeds only (engine/decision/synthetic.official_http); never market evidence."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decision_helpers import IST, NOW, RF_CFG, env, run  # noqa: E402

import run_daily  # noqa: E402
import validate_latest_json as vlj  # noqa: E402
from decision import redfeed, synthetic  # noqa: E402
from redflags import archive  # noqa: E402
from sources import net  # noqa: E402

DAILY = (ENGINE.parent / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
QUIET_RSS = ("<?xml version='1.0'?><rss version='2.0'><channel><title>SYNTHETIC</title>"
             "<item><title>SYNTHETIC notice</title><link>https://www.sebi.gov.in/x</link><pubDate>01 Oct 2026 10:00:00 +0530</pubDate></item></channel></rss>")
QUIET_RBI = '<li class="results__row"><p class="card__date">October 01, 2026</p><a class="card__title" href="/press-releases/synthetic-notice-1">SYNTHETIC notice</a></li>'
QUIET_IBBI = ("<table><tr><th>Type of PA</th><th>Date of Announcement</th><th>Last date of Submission</th>"
              "<th>Name of Corporate Debtor</th><th>Name of Applicant</th><th>Name of Insolvency Professional</th>"
              "<th>Public Announcement</th><th>Remarks</th></tr>"
              "<tr><td>Public Announcement of Voluntary Liquidation Process</td><td>01-10-2026</td><td></td>"
              "<td>SYNTHETIC QUIET PRIVATE LIMITED</td><td></td><td></td><td></td><td></td></tr></table>")


def rolled_on(url):
    """The publishers' feeds some days later: they answer, but the old items are no longer listed."""
    return 200, {}, QUIET_IBBI if "ibbi.gov.in" in url else QUIET_RBI if "rbi.org.in" in url else QUIET_RSS


def all_down(url):
    raise net.HttpError("SYNTHETIC outage")


def build(e, now, http, arch):
    return redfeed.build(RF_CFG, now=now, universe_csv=e["universe"], facts_docs=[], http=http, archive_root=arch)


def flags(doc):
    return {(r["symbol"], r["type"]): r["level"] for r in doc["items"]}


def valid(res):
    errs = vlj.validate(res["doc"], require_version="2.1")
    assert not errs, errs[:10]
    return res["doc"]


@pytest.fixture()
def day1(tmp_path):
    """Day 1: the live feeds show two official items; the run archives them."""
    e = env(tmp_path)
    arch = tmp_path / "redflag-archive"
    arch.mkdir()
    doc, summary = build(e, NOW, synthetic.official_http(NOW), arch)
    written = archive.write_files(arch, summary["archive_files"])
    return e, arch, doc, summary, written


# ---------------------------------------------------------------- the finding
def test_official_flags_outlive_the_feed_for_the_30_day_lookback(day1):
    e, arch, doc1, s1, written = day1
    f1 = flags(doc1)
    assert "CONFIRMED" in f1.values() and "SUSPECTED" in f1.values() and len(f1) == 2
    day = (NOW.date() - dt.timedelta(days=1)).isoformat()
    assert written == [f"{day}/official_{day}.json"] and s1["archive"]["state"] == "OK" and s1["archive"]["items"] == 0
    later = NOW + dt.timedelta(days=10)
    gone, _ = build(e, later, rolled_on, None)                      # before the fix: the feed rolled on, flags gone
    assert flags(gone) == {}
    doc2, s2 = build(e, later, rolled_on, arch)
    assert flags(doc2) == f1                                        # same stocks, same types, same levels
    assert s2["archive"]["added_to_live"] == 3 and s2["archive"]["live_items"] == 3 and s2["archive"]["files"] == 1
    assert list(s2["archive_files"]) == ["2026-10-01/official_2026-10-01.json"]                                # nothing new to archive
    assert sorted(s2["official_ok"]) == sorted(s1["official_ok"])   # the sources answered today


def test_archived_items_leave_after_the_lookback(day1):
    e, arch, doc1, _, _ = day1
    inside, _ = build(e, NOW + dt.timedelta(days=28), rolled_on, arch)
    assert flags(inside) == flags(doc1)
    outside, s = build(e, NOW + dt.timedelta(days=32), rolled_on, arch)
    assert flags(outside) == {} and s["archive"]["added_to_live"] == 0


def test_a_live_item_and_its_archived_copy_count_once(day1):
    e, arch, doc1, _, _ = day1
    doc, s = build(e, NOW, synthetic.official_http(NOW), arch)      # the same day again: live + archive overlap
    assert flags(doc) == flags(doc1) and s["archive"]["added_to_live"] == 0 and s["archive_files"] == {}
    assert doc["counts"]["official_items"] == doc1["counts"]["official_items"]
    assert [len(r["evidence"]) for r in doc["items"]] == [len(r["evidence"]) for r in doc1["items"]]


def test_archive_never_makes_a_failed_official_check_look_complete(day1):
    """S7 unchanged: only sources that answered THIS run count. The archived flags still apply."""
    e, arch, doc1, _, _ = day1
    doc, s = build(e, NOW + dt.timedelta(days=3), all_down, arch)
    assert s["official_ok"] == [] and len(s["official_enabled"]) == 3
    assert flags(doc) == flags(doc1) and s["archive_files"] == {}
    res = run(e, now=NOW + dt.timedelta(days=0), redflag_http=all_down, news=False, redflag_archive_dir=arch)
    d = valid(res)
    assert "RED_FLAG_CHECK_INCOMPLETE" in d["freshness"]["no_new_buys_reasons"]
    assert d["pipeline_status"]["sources"]["red_flags_official"]["status"] == "failed"
    assert {(r["symbol"], r["level"]) for r in d["red_flags"]} >= {(k[0], v) for k, v in flags(doc1).items()}


def test_engine_run_reads_the_archive_and_reports_it(day1):
    e, arch, doc1, _, _ = day1
    res = run(e, redflag_http=rolled_on, redflag_archive_dir=arch)
    d = valid(res)
    st = d["pipeline_status"]["sources"]["red_flags_archive"]
    assert st["status"] == "ok" and st["items"] == 3 and st["added_to_live"] == 3 and st["files"] == 1
    assert st["asof"] == (NOW.date() - dt.timedelta(days=1)).isoformat()
    for (sym, typ), level in flags(doc1).items():
        assert any(r["symbol"] == sym and r["type"] == typ and r["level"] == level for r in d["red_flags"])
    assert "ignored" in d["pipeline_status"]["sources"]["red_flags_official"]
    assert res["archive_files"] == {}                               # a SYNTHETIC run never offers files to archive
    none = valid(run(e, redflag_http=rolled_on))                    # no archive given: disabled, run unchanged
    st0 = none["pipeline_status"]["sources"]["red_flags_archive"]
    assert st0["status"] == "disabled" and st0["state"] == "MISSING"


# ---------------------------------------------------------------- the archive files
def test_day_files_are_per_publication_date_merged_and_stable(day1):
    e, arch, _, s1, written = day1
    doc = json.loads((arch / written[0]).read_text(encoding="utf-8"))
    assert doc["kind"] == archive.KIND and doc["schema_version"] == 1 and doc["date"] == written[0][:10]
    assert doc["counts"] == {"items": 3, "by_source": {"ibbi_public_announcements": 1, "rbi_press_releases": 1, "sebi_rss": 1}}
    for it in doc["items"]:
        assert set(it) == set(archive.ITEM_KEYS) | {"first_seen_ist"}
        assert it["link"].startswith("https://") and it["published_ist"].endswith("+05:30")
        assert it["published_ist"][:10] == doc["date"] and it["first_seen_ist"] == NOW.isoformat(timespec="seconds")
        assert len(it["title"]) <= 240 and len(it["raw_text"]) <= 300
    before = (arch / written[0]).read_bytes()
    live = [dict(i) for i in doc["items"]]
    assert archive.merge_live(arch, live, NOW + dt.timedelta(hours=9), RF_CFG) == {}      # nothing new: no rewrite
    new = {**next(i for i in live if i["source"] == "sebi_rss"), "title": "SEBI order in the matter of Another Synthetic Limited",
           "link": "https://www.sebi.gov.in/enforcement/orders/another-synthetic.html"}
    files = archive.merge_live(arch, live + [new], NOW + dt.timedelta(hours=9), RF_CFG)
    assert list(files) == [written[0]] and files[written[0]]["counts"]["items"] == 4
    firsts = {i["title"]: i["first_seen_ist"] for i in files[written[0]]["items"]}
    assert firsts[new["title"]] != NOW.isoformat(timespec="seconds")
    assert sum(v == NOW.isoformat(timespec="seconds") for v in firsts.values()) == 3      # old items keep theirs
    assert (arch / written[0]).read_bytes() == before                                       # merge_live writes nothing


def item(**kw):
    base = {"source": "sebi_rss", "source_name": "SEBI", "source_kind": "official",
            "title": "SEBI interim order in the matter of Synthetic Co 099 Limited",
            "link": "https://www.sebi.gov.in/enforcement/orders/x.html", "published_ist": "2026-12-06T00:00:00+05:30",
            "date_only": True, "raw_text": "SYNTHETIC test item", "category": "orders", "subject": None}
    return {**base, **kw}


@pytest.mark.parametrize("bad", [
    {"source": "nse_rss_announcements"},                            # a source that is disabled in the config
    {"source": "somewhere_else"}, {"link": "http://www.sebi.gov.in/x"}, {"link": "https://evil.example/x"},
    {"link": "https://sebi.gov.in.evil.example/x"}, {"published_ist": "2026-12-06T00:00:00"}, {"published_ist": "soon"},
    {"title": ""}, {"title": "x" * 241}, {"raw_text": "y" * 301}, {"title": None},
])
def test_clean_item_refuses_what_the_reader_would_never_produce(bad):
    allowed = archive.allowed_sources(RF_CFG)
    assert archive.clean_item(item(), allowed) is not None
    assert archive.clean_item(item(**bad), allowed) is None
    assert archive.clean_item("not a dict", allowed) is None


def test_clean_item_redacts_private_looking_text():
    allowed = archive.allowed_sources(RF_CFG)
    c = archive.clean_item(item(title="Recovery certificate against ABCDE1234F, contact someone@example.com",
                                raw_text="Call 98765 43210 about 123456789012"), allowed)
    assert "ABCDE1234F" not in c["title"] and "@" not in c["title"]
    assert "98765" not in c["raw_text"] and "123456789012" not in c["raw_text"]
    assert set(c) == set(archive.ITEM_KEYS)


PAN_LINK = "https://www.sebi.gov.in/enforcement/recovery-proceedings/dec-2026/notice-synthetic-person-pan-abcpe1234f-_106.html"
NO_PAN_LINK = PAN_LINK.replace("abcpe1234f", archive.PAN_MARK)


def test_g354_a_link_is_archived_without_the_pan_and_stays_one_item(tmp_path):
    """G354 (Jay, 24 Dec 2026): the public branch never holds a PAN, not even inside SEBI's own link."""
    allowed = archive.allowed_sources(RF_CFG)
    assert archive.clean_item(item(link=PAN_LINK), allowed)["link"] == NO_PAN_LINK
    assert archive.clean_item(item(link=PAN_LINK.upper().replace("HTTPS://WWW.SEBI.GOV.IN", "https://www.sebi.gov.in")),
                              allowed)["link"].count("1234") == 0
    assert archive.clean_item(item(), allowed)["link"] == item()["link"]                  # any other link: unchanged
    now = dt.datetime(2026, 12, 6, 19, 30, tzinfo=IST)
    files = archive.merge_live(tmp_path, [item(link=PAN_LINK)], now, RF_CFG)
    archive.write_files(tmp_path, files)
    assert "1234" not in archive.day_file(tmp_path, "2026-12-06").read_text(encoding="utf-8")
    assert archive.merge_live(tmp_path, [item(link=PAN_LINK)], now, RF_CFG) == {}         # the live copy = the same item
    old, _ = archive.load_day(tmp_path, "2026-12-06", allowed)
    got, added = archive.combine([item(link=PAN_LINK)], old, RF_CFG)
    assert len(got) == 1 and added == 0
    assert archive.combine([], old, RF_CFG)[1] == 1                                       # off the feed: still evidence


def test_g354_an_old_day_file_with_a_pan_link_is_rewritten_without_it(tmp_path):
    now = dt.datetime(2026, 12, 6, 19, 30, tzinfo=IST)
    write_day(tmp_path, "2026-12-06", [item(link=PAN_LINK)])
    new = item(link="https://www.sebi.gov.in/enforcement/orders/y.html", title="Another synthetic order")
    files = archive.merge_live(tmp_path, [item(link=PAN_LINK), new], now, RF_CFG)
    assert files["2026-12-06/official_2026-12-06.json"]["counts"]["items"] == 2
    assert "1234" not in json.dumps(files)


def test_g354_the_run_report_is_written_without_a_pan(tmp_path):
    rows = [{"title": "Notice", "link": PAN_LINK, "evidence": [{"link": PAN_LINK}]}]
    rel, rep = archive.run_report({"ignored": rows, "unresolved": rows}, "evening",
                                  dt.datetime(2026, 12, 6, 19, 30, tzinfo=IST), {}, 0)
    assert "1234" not in json.dumps(rep) and rep["ignored"][0]["evidence"][0]["link"] == NO_PAN_LINK


def test_g354_the_list_shows_no_link_that_no_longer_opens():
    row = {"symbol": "X", "title": "Notice", "link": NO_PAN_LINK, "evidence": [{"title": "Notice", "link": NO_PAN_LINK}]}
    doc, counts = redfeed.clean_doc({"items": [row]})
    assert doc["items"][0]["link"] is None and doc["items"][0]["evidence"][0]["link"] is None
    assert doc["items"][0]["title"] == "Notice" and counts["links_removed"] == 2


def write_day(arch, day, items, **over):
    doc = {"schema_version": 1, "kind": archive.KIND, "date": day, "items": items, **over}
    p = archive.day_file(arch, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")


def test_bad_day_files_are_rejected_whole_and_reported(tmp_path):
    arch = tmp_path / "a"
    now = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)
    write_day(arch, "2026-12-06", [item()])
    write_day(arch, "2026-12-05", [item()])                                           # an item of another date
    write_day(arch, "2026-12-04", [item(published_ist="2026-12-04T10:00:00+05:30")], kind="something_else")
    (arch / "2026-12-03").mkdir()
    (arch / "2026-12-03" / "official_2026-12-03.json").write_text("{cut")
    write_day(arch, "2026-12-02", [item(published_ist="2026-12-02T10:00:00+05:30", source="nse_rss_announcements")])
    write_day(arch, "2026-10-01", [item(published_ist="2026-10-01T10:00:00+05:30")])  # outside the window: not read
    items, st = archive.load_window(arch, now, 30, RF_CFG)
    assert [i["published_ist"][:10] for i in items] == ["2026-12-06"]
    assert st["state"] == "PARTIAL" and st["files"] == 2 and st["items"] == 1 and st["latest"] == "2026-12-06"
    assert len(st["rejected"]) == 3 and "official_2026-12-05.json: holds an item published on 2026-12-06" in st["rejected"]
    assert archive.load_window(tmp_path / "missing", now, 30, RF_CFG)[1]["state"] == "MISSING"
    assert archive.load_window(None, now, 30, RF_CFG) == ([], archive.load_window(None, now, 30, RF_CFG)[1])
    # an unreadable day file is never overwritten with less
    assert archive.merge_live(arch, [item(published_ist="2026-12-03T09:00:00+05:30")], now, RF_CFG) == {}


def test_write_files_only_writes_archive_paths(tmp_path):
    with pytest.raises(ValueError):
        archive.write_files(tmp_path, {"../x.json": {}})
    with pytest.raises(ValueError):
        archive.write_files(tmp_path, {"2026-12-09/facts_2026-12-09.json": {}})
    done = archive.write_files(tmp_path, {"2026-12-09/official_2026-12-09.json": {"a": 1},
                                          "2026-12-09/run_2026-12-09_morning.json": {"b": 2}})
    assert done == ["2026-12-09/official_2026-12-09.json", "2026-12-09/run_2026-12-09_morning.json"]
    assert not list(tmp_path.rglob("*.tmp"))


def test_run_report_publishes_the_unresolved_and_ignored_lists(day1):
    e, arch, _, _, _ = day1
    doc, s = build(e, NOW + dt.timedelta(days=40), rolled_on, arch)      # the archived items are now outside the lookback
    doc, _ = redfeed.clean_doc(doc)
    rel, rep = archive.run_report(doc, "morning", NOW + dt.timedelta(days=40), s["archive"], s["archive"]["added_to_live"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}/run_\d{4}-\d{2}-\d{2}_morning\.json", rel) and rep["kind"] == archive.RUN_KIND
    assert rep["counts"] == doc["counts"] and rep["unresolved"] == doc["unresolved"] and rep["ignored"] == doc["ignored"]
    assert set(rep["sources"]) >= {"sebi_rss", "rbi_press_releases", "ibbi_public_announcements"}
    assert rep["archive"]["state"] == "OK"
    json.dumps(rep)


# ---------------------------------------------------------------- run_daily and the workflow
def test_run_daily_writes_the_archive_only_for_a_real_persisting_run(tmp_path, monkeypatch, capsys):
    e = env(tmp_path / "env")
    res = run(e)
    arch = tmp_path / "arch"
    files = {"2026-12-06/official_2026-12-06.json": {"x": 1}, "2026-12-07/run_2026-12-07_morning.json": {"y": 2}}
    fake = {**res, "ledger_events": [], "side_files": {}, "archive_files": files, "archive_root": arch}
    monkeypatch.setattr(run_daily.pipeline, "run", lambda **k: fake)
    base = ["--mode", "morning", "--now", NOW.isoformat(), "--out", str(tmp_path / "o.json"), "--store",
            str(e["store"]), "--universe", str(e["universe"]), "--ledger", str(tmp_path / "noledger"),
            "--redflag-archive", str(arch)]
    assert run_daily.main(base) == 0 and not arch.exists()                    # not persisted: nothing written
    assert run_daily.main(base + ["--persist"]) == 0
    assert sorted(str(p.relative_to(arch)) for p in arch.rglob("*.json")) == sorted(files)
    assert "red-flag archive: wrote 2 file(s)" in capsys.readouterr().out
    arch2 = tmp_path / "arch2"
    fake["archive_root"] = arch2
    assert run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(tmp_path / "d.json"),
                           "--redflag-archive", str(arch2)]) == 0
    assert not arch2.exists()                                                 # a dry run never writes the archive


def test_dry_run_refuses_a_real_archive_folder(tmp_path, monkeypatch, capsys):
    other = tmp_path / "the_temp_folder"
    other.mkdir()
    monkeypatch.setattr(run_daily.tempfile, "gettempdir", lambda: str(other))
    rc = run_daily.main(["--dry-run", "--now", NOW.isoformat(), "--out", str(other / "d.json"),
                         "--redflag-archive", str(tmp_path / "real_archive")])
    assert rc == 2 and "--redflag-archive" in capsys.readouterr().out


def test_workflow_checks_out_reads_and_pushes_the_archive():
    assert "for b in market-data news-facts filings-facts paper-ledger news-feeds redflag-archive $MORE; do" in DAILY
    assert '[ "$b" = paper-ledger ] || [ "$b" = news-feeds ] || [ "$b" = redflag-archive ]' in DAILY     # first run
    assert "--redflag-archive .data/redflag-archive" in DAILY.split("- name: Build latest.json")[1].split("- name:")[0]
    blk = DAILY.split("- name: Push official red-flag archive to redflag-archive branch (never deploys)")[1].split(
        "\n      - name:")[0]
    assert "if: always()" in blk and "continue-on-error: true" in blk
    allow = re.compile(re.search(r"grep -qvE '([^']+)'", blk).group(1))
    for ok in ("2026-12-09/official_2026-12-09.json", "2026-12-09/run_2026-12-09_morning.json",
               "2026-12-09/run_2026-12-09_evening.json", "2026-12-12/run_2026-12-12_weekly.json", "website/vercel.json"):
        assert allow.search(ok), ok
    for bad in ("2026-12-09/facts_2026-12-09.json", "2026-12-09/article.txt", "website/index.html", "ledger.jsonl",
                "2026-12-09/run_2026-12-09_other.json", "x/2026-12-09/official_2026-12-09.json"):
        assert not allow.search(bad), bad
    assert "git push -q origin HEAD:refs/heads/redflag-archive" in blk and "push -f" not in blk
    assert blk.index("website/vercel.json") < blk.index("git add -A")
    # order: the engine and its publish steps first; the archive push can never block them
    assert DAILY.index("- name: Commit latest.json only") < DAILY.index("- name: Push official red-flag archive")
