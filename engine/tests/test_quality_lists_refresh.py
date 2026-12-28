"""Step 4A: weekly refresh of the NSE Indices quality lists into the market-data store, and the engine's choice
of snapshot (newest valid one from the store or engine/config; S3 age from the latest verification).

Offline: SYNTHETIC lists served by a fake request function; no network.
"""
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import quality_lists as ql  # noqa: E402

IST = ql.IST
HEAD = "Company Name,Industry,Symbol,Series,ISIN Code\n"
SYN = {  # SYNTHETIC memberships
    "nifty500_quality50": ["AAA", "BBB", "DDD"],
    "nifty200_quality30": ["AAA"],
    "midcap150_quality50": ["BBB"],
    "smallcap250_quality50": ["FFF"],
    "nifty200": ["AAA", "CCC", "BBB"],
    "midcap150": ["BBB", "DDD"],
    "smallcap250": ["EEE", "FFF"],
}


def _cfg():
    cfg = json.loads(json.dumps(ql.load_config()))
    for spec in cfg["lists"].values():
        spec["expected_rows"] = None
    return cfg


def _csv(symbols):
    lines = [f"SYNTHETIC {s} Ltd.,Capital Goods,{s},EQ,INE{i:09d}" for i, s in enumerate(symbols, start=1)]
    return (HEAD + "\n".join(lines) + "\n").encode()


def _request(cfg, memberships, fail=None, garbage=None):
    by_url = {spec["url"]: (k, _csv(memberships[k])) for k, spec in cfg["lists"].items()}

    def request(url):
        k, data = by_url[url]
        if k == fail:
            raise ql.net.HttpError(f"SYNTHETIC HTTP 503 for {url}")
        if k == garbage:
            return 200, b"<html>not a csv</html>"
        return 200, data
    return request


def _t(day, hour=19, minute=5):
    return dt.datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:00").replace(tzinfo=IST)


@pytest.fixture
def env(tmp_path):
    """A SYNTHETIC engine/config snapshot (2026-12-08) and an empty market-data checkout."""
    cfg = _cfg()
    src = tmp_path / "dl"
    ql.fetch_all(src, cfg, request=_request(cfg, SYN), now=_t("2026-12-08", 10))
    config_root = tmp_path / "config_snaps"
    ql.make_snapshot(src, "2026-12-08", "SYNTHETIC reviewed commit", run_id="1", config=cfg, root=config_root)
    store = tmp_path / "market-data" / ql.STORE_SUBDIR
    return {"cfg": cfg, "config_root": config_root, "store": store, "tmp": tmp_path}


def _refresh(env, day, memberships=SYN, run_id="9", **kw):
    return ql.refresh(env["store"], now=_t(day), run_id=run_id, config=env["cfg"],
                      request=kw.pop("request", None) or _request(env["cfg"], memberships),
                      config_root=env["config_root"], work_dir=env["tmp"] / f"work_{day}_{run_id}", **kw)


def _select(env, today, store=True):
    return ql.select_snapshot(env["cfg"], dt.date.fromisoformat(today), env["store"] if store else None,
                              config_root=env["config_root"])


# ---------------------------------------------------------------- refresh
def test_unchanged_bytes_no_new_dir_and_verification_recorded(env):
    rep = _refresh(env, "2026-12-09")
    assert rep["status"] == "UNCHANGED" and rep["snapshot"] == "config/2026-12-08"
    assert ql._snapshot_dirs(env["store"]) == []                       # no new directory
    idx = ql.load_index(env["store"])
    v = idx["verifications"][rep["fingerprint"]]
    assert v["last_verified_at_ist"].startswith("2026-12-09") and v["last_run_id"] == "9"
    # a week later: verified again, date moves forward, still no directory
    rep2 = _refresh(env, "2026-12-16", run_id="10")
    assert rep2["status"] == "UNCHANGED" and ql._snapshot_dirs(env["store"]) == []
    v = ql.load_index(env["store"])["verifications"][rep["fingerprint"]]
    assert v["last_verified_at_ist"].startswith("2026-12-16") and v["first_verified_at_ist"].startswith("2026-12-09")
    assert [h["result"] for h in v["history"]] == ["UNCHANGED", "UNCHANGED"]


def test_not_due_until_six_days_after_the_last_verification(env):
    assert _refresh(env, "2026-12-09")["status"] == "UNCHANGED"
    before = (env["store"] / ql.INDEX_FILE).read_bytes()
    calls = []

    def spy(url):
        calls.append(url)
        return 200, b""
    rep = _refresh(env, "2026-12-14", request=spy)                    # 5 days: not due, nothing fetched
    assert rep["status"] == "NOT_DUE" and calls == []
    assert (env["store"] / ql.INDEX_FILE).read_bytes() == before         # nothing written
    # a late cron: the run 6+ days later (any weekday) refreshes
    assert _refresh(env, "2026-12-15")["status"] == "UNCHANGED"
    # --force fetches even when not due
    assert _refresh(env, "2026-12-16", run_id="11", force=True)["status"] == "UNCHANGED"


def test_every_evening_in_the_week_from_an_index_review(env):
    """G378: NSE's lists change on the last session of March, June, September and December. Verified on Mon 28 Dec 2026, the
    next check was due on Sun 3 Jan 2027, so the lists of 31 Dec would have come on Mon 4 Jan evening."""
    changed = {**SYN, "nifty200_quality30": ["CCC"]}                 # SYNTHETIC review of 31 Dec 2026
    assert _refresh(env, "2026-12-28", run_id="1")["status"] == "UNCHANGED"
    assert _refresh(env, "2026-12-29", changed, run_id="2")["status"] == "NOT_DUE"        # before the review: as before
    assert _refresh(env, "2026-12-30", changed, run_id="3")["status"] == "NOT_DUE"
    assert _refresh(env, "2026-12-31", run_id="4")["status"] == "UNCHANGED"              # the site still shows the old lists
    assert _refresh(env, "2026-12-31", changed, run_id="5")["status"] == "NOT_DUE"       # one look a day is enough
    rep = _refresh(env, "2027-01-01", changed, run_id="6")
    assert rep["status"] == "NEW_SNAPSHOT" and rep["snapshot"] == "store/2027-01-01"
    assert _refresh(env, "2027-01-04", changed, run_id="7")["status"] == "UNCHANGED"     # a list that came later is seen too
    assert _refresh(env, "2027-01-07", changed, run_id="8")["status"] == "UNCHANGED"
    assert _refresh(env, "2027-01-08", changed, run_id="9")["status"] == "NOT_DUE"       # the week is over: 6 days again
    assert _refresh(env, "2027-01-13", changed, run_id="10")["status"] == "UNCHANGED"
    _select(env, "2027-01-04")                                       # the engine's choice still works on this store


def test_the_review_week_is_the_one_of_the_membership_history():
    import index_history as ih
    assert ql.REVIEW_MONTHS == ih.REVIEW_MONTHS
    for day in ("2026-12-08", "2026-12-31", "2027-03-31"):
        r = ih.next_review(day)
        assert ql.in_review_week(dt.date.fromisoformat(r)) and not ql.in_review_week(
            dt.date.fromisoformat(r) - dt.timedelta(days=1))
        assert ql.in_review_week(dt.date.fromisoformat(r) + dt.timedelta(days=ql.REVIEW_WEEK_DAYS))
        assert not ql.in_review_week(dt.date.fromisoformat(r) + dt.timedelta(days=ql.REVIEW_WEEK_DAYS + 1))
    assert not any(ql.in_review_week(dt.date(2027, m, 1)) for m in (2, 3, 5, 6, 8, 9, 11, 12))


def test_changed_bytes_new_dir_old_kept(env):
    _refresh(env, "2026-12-09")
    changed = {**SYN, "nifty500_quality50": ["AAA", "BBB", "CCC"]}      # SYNTHETIC reconstitution
    rep = _refresh(env, "2026-12-21", changed, run_id="12")
    assert rep["status"] == "NEW_SNAPSHOT" and rep["snapshot"] == "store/2026-12-21"
    assert rep["changed_lists"] == ["nifty500_quality50"]
    new = env["store"] / "2026-12-21"
    man = json.loads((new / "manifest.json").read_text())
    assert man["effective_from"] == "2026-12-21" and man["snapshot_date"] == "2026-12-21"
    assert man["github_run_id"] == "12" and man["retrieved_at_ist"].startswith("2026-12-21T19:05")
    assert set(man["lists"]) == set(env["cfg"]["lists"])
    for e in man["lists"].values():                                     # exact bytes, sha256 in the manifest
        assert ql.constituents.sha256((new / e["file"]).read_bytes()) == e["sha256"]
    assert (env["config_root"] / "2026-12-08" / "manifest.json").exists()   # old kept
    # a second change later: another dir; the first store snapshot is kept
    changed2 = {**changed, "nifty200_quality30": ["AAA", "CCC"]}
    assert _refresh(env, "2026-12-28", changed2, run_id="13")["status"] == "NEW_SNAPSHOT"
    assert [d.name for d in ql._snapshot_dirs(env["store"])] == ["2026-12-21", "2026-12-28"]
    # the store snapshot is the newest one now: unchanged bytes verify it, no new dir
    rep = _refresh(env, "2027-01-04", changed2, run_id="14")
    assert rep["status"] == "UNCHANGED" and rep["snapshot"] == "store/2026-12-28"


@pytest.mark.parametrize("kind", ["fail", "garbage"])
def test_bad_list_keeps_old_snapshot(env, kind):
    _refresh(env, "2026-12-09")
    idx_before = ql.load_index(env["store"])["verifications"]
    changed = {**SYN, "nifty500_quality50": ["AAA", "BBB", "CCC"]}
    req = _request(env["cfg"], changed, **{kind: "midcap150"})
    rep = _refresh(env, "2026-12-21", request=req)
    assert rep["status"] == "FETCH_FAILED" and "old snapshot kept" in rep["detail"] and "midcap150" in rep["detail"]
    assert ql._snapshot_dirs(env["store"]) == []                       # no partial snapshot
    idx = ql.load_index(env["store"])
    assert idx["verifications"] == idx_before                          # not counted as a verification
    assert idx["attempts"][-1]["status"] == "FETCH_FAILED"
    # the engine still uses the old snapshot
    s = _select(env, "2026-12-21")
    assert s["status"] == "ok" and s["location"] == "config" and s["manifest"]["snapshot_date"] == "2026-12-08"


def test_rows_outside_tolerance_are_refused(env):
    cfg = env["cfg"]
    cfg["lists"]["nifty200"]["expected_rows"] = 3                       # SYNTHETIC: 3 +/- 2 allowed
    _refresh(env, "2026-12-09")
    big = {**SYN, "nifty200": [f"S{i:02d}" for i in range(9)]}         # 9 rows: outside 1..5
    rep = _refresh(env, "2026-12-21", big)
    assert rep["status"] == "FETCH_FAILED" and "nifty200" in rep["detail"]
    assert ql._snapshot_dirs(env["store"]) == []


def test_broken_store_raises_and_writes_nothing(env):
    env["store"].mkdir(parents=True)
    (env["store"] / ql.INDEX_FILE).write_text("{not json")
    with pytest.raises(ql.StoreBroken):
        _refresh(env, "2026-12-09")
    (env["store"] / ql.INDEX_FILE).unlink()
    _refresh(env, "2026-12-09")
    _refresh(env, "2026-12-21", {**SYN, "nifty200_quality30": ["AAA", "CCC"]})
    f = env["store"] / "2026-12-21" / "ind_nifty200list.csv"
    f.write_bytes(f.read_bytes() + b"SYNTHETIC X Ltd.,Capital Goods,XXX,EQ,INE999999999\n")   # tampered store
    with pytest.raises(ql.StoreBroken):
        _refresh(env, "2026-12-28")


def test_cli_exit_codes(env, monkeypatch, capsys):
    monkeypatch.setattr(ql, "load_config", lambda path=ql.CONFIG: env["cfg"])
    monkeypatch.setattr(ql.constituents, "get_bytes", _request(env["cfg"], SYN, fail="nifty200"))
    store = env["store"].parent
    assert ql.main(["refresh", "--store", str(store), "--run-id", "5", "--now", "2026-12-09T19:05:00+05:30"]) == 0
    assert "STATUS FETCH_FAILED" in capsys.readouterr().out             # a warning, not a red run
    (env["store"] / ql.INDEX_FILE).write_text("[]")
    assert ql.main(["refresh", "--store", str(store), "--now", "2026-12-16T19:05:00+05:30"]) == 1
    assert "STATUS STORE_BROKEN" in capsys.readouterr().out


# ---------------------------------------------------------------- engine selection
def test_store_absent_is_todays_behaviour(env):
    for store in (False, True):                                        # no argument, or a store dir that does not exist
        s = _select(env, "2026-12-20", store=store)
        old = ql.load_snapshot(ql.latest_snapshot_dir(env["cfg"], env["config_root"]), env["cfg"], dt.date(2026, 12, 20))
        assert s["status"] == old["status"] == "ok" and s["dir"] == old["dir"] and s["lists"] == old["lists"]
        assert s["location"] == "config" and s["verified_on"] is None
    # staleness exactly as today: 7 months from the snapshot date
    assert _select(env, "2027-07-20", store=False)["status"] == "QUALITY_LISTS_STALE"


def test_engine_picks_newest_reviewed_snapshot(env):
    """SW-2 (G040, ST8-4): only a REVIEWED snapshot (engine/config, i.e. merged by a PR) is used; a newer store
    snapshot waits as pending_review. Before SW-2 the newer store snapshot was adopted at once."""
    _refresh(env, "2026-12-09")
    _refresh(env, "2026-12-21", {**SYN, "nifty500_quality50": ["AAA", "BBB", "CCC"]})
    s = _select(env, "2026-12-22")
    assert s["status"] == "ok" and s["location"] == "config" and s["manifest"]["effective_from"] == "2026-12-08"
    assert "CCC" not in s["lists"]["nifty500_quality50"] and s["unreviewed"] is False
    assert s["pending_review"]["snapshot"] == "store/2026-12-21"
    # a tampered newest snapshot is skipped -> nothing is pending and the skip is reported
    f = env["store"] / "2026-12-21" / "ind_nifty500Quality50_list.csv"
    f.write_bytes(f.read_bytes().replace(b"CCC", b"ZZZ"))
    s = _select(env, "2026-12-22")
    assert s["status"] == "ok" and s["location"] == "config" and s["skipped"] and "2026-12-21" in s["skipped"][0]
    assert s["pending_review"] is None


def test_staleness_from_verification_date(env):
    # the config snapshot (2026-12-08) is 8 months old on 2027-08-10 ...
    assert _select(env, "2027-08-10")["status"] == "QUALITY_LISTS_STALE"
    # ... but a refresh on 2027-08-03 found byte-identical lists: fresh, verified that day
    assert _refresh(env, "2027-08-03")["status"] == "UNCHANGED"
    s = _select(env, "2027-08-10")
    assert s["status"] == "ok" and s["verified_on"] == "2027-08-03" and s["location"] == "config"
    # 7+ months after that verification it is stale again, and the error names the verification date
    s = _select(env, "2028-03-20")
    assert s["status"] == "QUALITY_LISTS_STALE" and "last verified 2027-08-03" in s["error"]


def test_unreadable_index_does_not_stop_the_engine(env):
    _refresh(env, "2026-12-09")
    (env["store"] / ql.INDEX_FILE).write_text("{bad")
    s = _select(env, "2026-12-10")
    assert s["status"] == "ok" and s["verified_on"] is None and "unreadable" in s["index_error"]


def test_score_universe_without_store_is_unchanged():
    """The real committed snapshot, no store: same scores as the old score_universe(snap_dir=newest)."""
    syms = ["TCS", "INFY", "HDFCBANK", "NOTASYMBOL"]
    today = dt.date(2026, 12, 9)
    new = ql.score_universe(syms, today)
    old = ql.score(syms, ql.load_snapshot(ql.latest_snapshot_dir(), None, today))
    for s in syms:
        assert {k: new[s][k] for k in old[s]} == old[s]
    assert new["TCS"]["location"] == "config"


# ---------------------------------------------------------------- workflow wiring
def test_market_data_workflow_runs_the_weekly_refresh_safely():
    wf = (ENGINE.parent / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    step = wf.split("- name: Quality lists weekly refresh")[1].split("- name:")[0]
    assert "python engine/quality_lists.py refresh --store \"$QL_STORE\"" in step
    # verify-only runs work on a throw-away copy, never the checkout
    assert 'if [ "$PUBLISH" = true ]; then' in step and "QL_STORE=/tmp/ql_verify" in step
    assert "|| true" not in step.split("quality_lists.py refresh")[1].split("\n")[0]
    # the refresh runs before the backfill passes, so its files go out with the VERIFIED-OK commit
    assert wf.index("- name: Quality lists weekly refresh") < wf.index("- name: Backfill / incremental update")
    # old snapshots never deleted: push.sh refuses, and the run goes red, if an entry disappeared
    assert "quality_lists/$n disappeared" in wf and "QL_CARRY_RC" in wf.split("- name: Fail the job")[1]
    assert "QL_RC" in wf.split("- name: Fail the job")[1]
    assert "FETCH_FAILED) echo \"::warning::" in step                    # a failed fetch is a warning
    assert "refs/heads/main" not in step and "git push" not in step     # never writes to main; pushes via push.sh


# ---------------------------------------------------------------- SW-2 (G040, ST8-4, ST7-10): the review gate
CHANGED = {**SYN, "nifty500_quality50": ["AAA", "BBB", "CCC"]}          # SYNTHETIC reconstitution


def test_store_snapshot_needs_review(env):
    """A newer snapshot on market-data is NOT used: the reviewed engine/config snapshot stays selected (location
    "config") and the result names the pending one (note NEW_QUALITY_SNAPSHOT_PENDING_REVIEW)."""
    _refresh(env, "2026-12-09")
    assert _refresh(env, "2026-12-21", CHANGED)["status"] == "NEW_SNAPSHOT"
    s = _select(env, "2026-12-22")
    assert s["location"] == "config" and s["status"] == "ok"
    p = s["pending_review"]
    assert p["snapshot"] == "store/2026-12-21" and p["effective_from"] == "2026-12-21" and p["fingerprint"]
    assert p["changed_lists"] == ["nifty500_quality50"]
    assert s["note"]["code"] == ql.PENDING_REVIEW_CODE == "NEW_QUALITY_SNAPSHOT_PENDING_REVIEW"
    assert "store/2026-12-21" in s["note"]["text"] and "copy PR" in s["note"]["text"]
    sc = ql.score(["CCC", "AAA"], s, env["cfg"])
    assert sc["CCC"]["members"] == [] and sc["AAA"]["location"] == "config"
    assert sc["AAA"]["pending_review"]["snapshot"] == "store/2026-12-21" and sc["AAA"]["unreviewed"] is False


def test_merging_the_copy_pr_is_the_review(env):
    """Claude's session copies the store snapshot into engine/config/quality_lists/<date>/ (same bytes); once that
    PR is merged the snapshot is reviewed and used, and nothing is pending."""
    _refresh(env, "2026-12-09")
    _refresh(env, "2026-12-21", CHANGED)
    shutil.copytree(env["store"] / "2026-12-21", env["config_root"] / "2026-12-21")
    s = _select(env, "2026-12-22")
    assert s["location"] == "config" and s["manifest"]["effective_from"] == "2026-12-21"
    assert "CCC" in s["lists"]["nifty500_quality50"] and s["pending_review"] is None and s["note"] is None
    assert s["verified_on"] == "2026-12-21"                     # the store's verification counts for the same bytes


def test_unreviewed_fallback_when_the_reviewed_one_goes_stale(env):
    """ST7-10: the reviewed snapshot would be stale (S3, 7 months) while a newer store snapshot passes its checks ->
    the store one is used flagged UNREVIEWED, not INSUFFICIENT_DATA for every stock."""
    _refresh(env, "2027-06-21", CHANGED)                         # reconstitution seen; nobody reviewed it
    s = _select(env, "2027-07-20")                               # config 2026-12-08 is 7.4 months old
    assert s["status"] == "ok" and s["location"] == "store" and s["unreviewed"] is True
    assert "CCC" in s["lists"]["nifty500_quality50"]
    assert s["note"]["code"] == ql.UNREVIEWED_CODE == "QUALITY_SNAPSHOT_UNREVIEWED"
    assert "stale" in s["reviewed_error"] or "months old" in s["reviewed_error"]
    # no store snapshot at all -> stale, exactly as before (every stock INSUFFICIENT_DATA)
    assert _select(env, "2027-07-20", store=False)["status"] == "QUALITY_LISTS_STALE"


def test_a_changed_list_is_used_by_itself_after_seven_days(env):
    """D163 (Jay's 4a, 22 Dec 2026; findings 03-3, 10-5): after 6 Jan no Claude session accepts a changed NSE list. One
    that passes every check and was seen again by a later weekly download is used after 7 days, marked UNREVIEWED, although
    the reviewed one is not stale. Before that it only waits."""
    assert env["cfg"]["unreviewed_after_days"] == 7
    _refresh(env, "2026-12-09")
    _refresh(env, "2027-01-04", CHANGED)
    assert _select(env, "2027-01-11")["location"] == "config"               # 7 days old, but seen only once
    assert _refresh(env, "2027-01-10", CHANGED)["status"] == "UNCHANGED"
    s = _select(env, "2027-01-10")                                          # seen twice, 6 days old
    assert s["location"] == "config" and s["unreviewed"] is False and "2027-01-11" in s["note"]["text"]
    s = _select(env, "2027-01-11")
    assert (s["status"], s["location"], s["unreviewed"]) == ("ok", "store", True)
    assert "CCC" in s["lists"]["nifty500_quality50"] and s["note"]["code"] == ql.UNREVIEWED_CODE
    assert "7 days" in s["note"]["text"] and len(s["note"]["text"]) <= 400
    assert s["pending_review"]["snapshot"] == "store/2027-01-04"
    # merging the copy PR later is still the review: same lists, no mark
    shutil.copytree(env["store"] / "2027-01-04", env["config_root"] / "2027-01-04")
    s = _select(env, "2027-01-12")
    assert s["location"] == "config" and s["unreviewed"] is False and s["note"] is None


def test_the_seven_days_start_again_when_nse_changes_the_list_again(env):
    """A wrong file that NSE corrects within the week must never be used: only the newest changed list counts."""
    _refresh(env, "2026-12-09")
    _refresh(env, "2027-01-04", {**SYN, "nifty500_quality50": ["AAA", "BBB", "EEE"]})
    _refresh(env, "2027-01-10", CHANGED)
    assert _select(env, "2027-01-12")["location"] == "config"
    _refresh(env, "2027-01-17", CHANGED)
    s = _select(env, "2027-01-17")
    assert s["location"] == "store" and "CCC" in s["lists"]["nifty500_quality50"]
    env["cfg"]["unreviewed_after_days"] = None                              # the switch: off = only the reviewed one
    assert _select(env, "2027-01-17")["location"] == "config"


def test_a_list_hash_with_a_long_digit_run_never_stops_the_run(tmp_path):
    """G401, 28 Dec 2026: NSE changed one list; the hash of the new snapshot held nine digits in a row, the privacy check took
    it for an account number and both evening runs wrote no list. About 28 in 100 hashes do. The published hash is in letters
    (as todays_list.canonical_hash); the check itself stays as strict as before."""
    import copy

    import decision_helpers as DH
    import validate_latest_json as V
    from decision import synthetic
    e = DH.env(tmp_path)
    qs = synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()], DH.NOW.date())
    fp = "b1d24d00b84204edf5142c267c288428804878c7ea75bac1e48c2bbf45de729f"          # the real one of store/2026-12-28
    pend = {"snapshot": "store/2026-12-28", "effective_from": "2026-12-28", "fingerprint": fp, "changed_lists": ["nifty200"]}
    for v in qs.values():
        v.update(location="config", pending_review=pend, unreviewed=False,
                 note={"code": ql.PENDING_REVIEW_CODE, "text": "SYNTHETIC pending note"})
    doc = DH.run(e, quality_scores=qs)["doc"]
    assert V.validate(doc, "2.1") == []
    got = doc["pipeline_status"]["sources"]["quality_lists"]["pending_review"]
    assert got["fingerprint"].startswith("sha256:") and not any(c.isdigit() for c in got["fingerprint"][7:])
    assert "".join("0123456789abcdef"[ord(c) - 97] for c in got["fingerprint"][7:]) == fp      # nothing is lost
    assert pend["fingerprint"] == fp                                                         # the store keeps the plain hash
    raw = copy.deepcopy(doc)
    raw["pipeline_status"]["sources"]["quality_lists"]["pending_review"]["fingerprint"] = fp
    assert any("long digit run" in x for x in V.validate(raw, "2.1"))                        # the check is not loosened


def test_pending_snapshot_shows_in_the_run_and_never_stops_it(tmp_path):
    import decision_helpers as DH
    import validate_latest_json as V
    from decision import synthetic
    e = DH.env(tmp_path)
    qs = synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()], DH.NOW.date())
    pend = {"snapshot": "store/2026-12-21", "effective_from": "2026-12-21", "fingerprint": "f" * 64,
            "changed_lists": ["nifty500_quality50"]}
    for v in qs.values():
        v.update(location="config", pending_review=pend, unreviewed=False,
                 note={"code": ql.PENDING_REVIEW_CODE, "text": "SYNTHETIC pending note"})
    doc = DH.run(e, quality_scores=qs)["doc"]
    st = doc["pipeline_status"]["sources"]["quality_lists"]
    assert st["status"] == "ok" and st["unreviewed"] is False
    assert st["pending_review"] == {**pend, "fingerprint": "sha256:" + "p" * 64}      # G401: the hash is published in letters
    assert [n for n in doc["freshness"]["notes"] if n["code"] == ql.PENDING_REVIEW_CODE]
    assert not doc["freshness"]["no_new_buys_reasons"] or "QUALITY" not in " ".join(doc["freshness"]["no_new_buys_reasons"])
    assert V.validate(doc, "2.1") == []


def test_health_check_is_amber_for_a_pending_snapshot():
    from ops import health_report as HR
    latest = {"pipeline_status": {"sources": {"quality_lists": {
        "status": "ok", "location": "config",
        "pending_review": {"snapshot": "store/2026-12-21", "effective_from": "2026-12-21"}}}}}
    chk, notes = HR.quality_snapshot_check(latest)
    assert chk["state"] == "AMBER" and chk["pending_review"] == "store/2026-12-21"
    assert notes and "NEW_QUALITY_SNAPSHOT_PENDING_REVIEW" in notes[0] and "copy PR" in notes[0]
    un = {"pipeline_status": {"sources": {"quality_lists": {"status": "ok", "location": "store", "unreviewed": True}}}}
    chk, notes = HR.quality_snapshot_check(un)
    assert chk["state"] == "AMBER" and "QUALITY_SNAPSHOT_UNREVIEWED" in notes[0]
    assert HR.quality_snapshot_check({"pipeline_status": {"sources": {"quality_lists": {"status": "ok"}}}})[0]["state"] == "OK"
    assert HR.quality_snapshot_check(None)[0]["state"] == "OK"
    src = (ENGINE / "ops" / "health_report.py").read_text(encoding="utf-8")
    assert 'checks["quality_snapshot"]' in src                    # wired into build(), amber note only


def test_market_data_job_opens_no_pr_and_says_pending_review():
    wf = (ENGINE.parent / ".github" / "workflows" / "market_data.yml").read_text(encoding="utf-8")
    step = wf.split("- name: Quality lists weekly refresh")[1].split("- name:")[0]
    assert "NEW_QUALITY_SNAPSHOT_PENDING_REVIEW" in step and "copy PR" in step
    for bad in ("gh pr create", "pulls", "pull-requests: write", "create-pull-request"):
        assert bad not in wf, bad
