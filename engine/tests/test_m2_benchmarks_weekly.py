"""B4-9: weekly automatic benchmark refresh - the append-only guard (engine/ops/benchmarks_refresh.py) and the
workflow text (.github/workflows/benchmarks_weekly.yml). Offline: small fixture CSVs in tmp_path, no network."""
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import benchmarks as bm  # noqa: E402
from ops import benchmarks_refresh as br  # noqa: E402
from ops import expiry  # noqa: E402

REPO = ENGINE.parent
WF = (REPO / ".github" / "workflows" / "benchmarks_weekly.yml").read_text(encoding="utf-8")
TODAY = dt.date(2026, 12, 12)                                  # a Saturday
HOL = {"special_sessions": {"2026": [{"date": "2026-11-08", "description": "Muhurat"}]}}

TRI_OLD = [("2026-12-03", "100.00"), ("2026-12-04", "101.00"), ("2026-12-07", "102.00"), ("2026-12-08", "102.50")]
PRICE_OLD = [("2026-12-03", "70.00", "71.00", "69.00", "70.50"), ("2026-12-04", "70.50", "71.20", "70.10", "71.00"),
             ("2026-12-07", "71.00", "72.00", "70.80", "71.80"), ("2026-12-08", "71.80", "72.10", "71.50", "72.00")]
TRI_FILES = ("nifty50_tri.csv", "nifty200_momentum30_tri.csv", "nifty200_quality30_tri.csv")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tri_csv(rows):
    return ("date,tri\n" + "".join(f"{d},{v}\n" for d, v in rows)).encode()


def price_csv(rows):
    return ("date,open,high,low,close\n" + "".join(",".join(r) + "\n" for r in rows)).encode()


def entry(name, data, kind):
    rows = data.decode().splitlines()[1:]
    return {"index_name": name.upper(), "kind": kind, "source_url": "https://www.niftyindices.com/BackPage/x",
            "rows": len(rows), "first_date": rows[0][:10], "last_date": rows[-1][:10], "sha256": sha(data),
            "bytes": len(data), "chunks": [], "retrieved_at_ist": "2026-12-09T09:22:59+05:30"}


def make_dir(d: Path, tri_rows, price_rows, extra_manifest=None, failures=None):
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for n in TRI_FILES:
        data = tri_csv(tri_rows)
        (d / n).write_bytes(data)
        files[n] = entry(n, data, "total return index (TRI)")
    data = price_csv(price_rows)
    (d / "nifty50_price.csv").write_bytes(data)
    files["nifty50_price.csv"] = entry("nifty50_price.csv", data, "price index")
    man = {"schema": 1, "review_by": "2027-06-08", "source": "niftyindices.com", "files": files,
           "failures": failures or {}, "retrieved_at_ist": "2026-12-09T09:22:59+05:30"}
    man.update(extra_manifest or {})
    (d / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return man


VALID = {"ok": True, "weekend_sessions_consistent": {"ok": True, "sessions": ["2026-11-08"]}}


def run(tmp_path, tri_new, price_new, validation=VALID, today=TODAY, failures=None):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    make_dir(fe, tri_new, price_new, failures=failures)
    vp = tmp_path / "validate.json"
    vp.write_text(json.dumps(validation))
    before = {p.name: p.read_bytes() for p in st.iterdir()}
    rc = br.main(["--stored", str(st), "--fetched", str(fe), "--validation", str(vp), "--today", today.isoformat(),
                  "--holidays", str(_hol(tmp_path))])
    return rc, st, before


def _hol(tmp_path):
    p = tmp_path / "hol.json"
    p.write_text(json.dumps(HOL))
    return p


def unchanged(st, before):
    return {p.name: p.read_bytes() for p in st.iterdir()} == before


# ---------------------------------------------------------------- append OK + manifest
def test_append_ok_and_manifest_updated(tmp_path, capsys):
    new_tri = TRI_OLD + [("2026-12-09", "103.10"), ("2026-12-10", "103.40")]
    new_price = PRICE_OLD + [("2026-12-09", "72.00", "72.60", "71.90", "72.40"), ("2026-12-10", "72.40", "72.90", "72.20", "72.60")]
    rc, st, before = run(tmp_path, new_tri, new_price)
    assert rc == 0 and "UPDATED" in capsys.readouterr().out
    man = json.loads((st / "manifest.json").read_text())
    for n in TRI_FILES:
        data = (st / n).read_bytes()
        assert data.startswith(before[n])                                    # committed bytes kept verbatim
        assert data == tri_csv(new_tri)
        e = man["files"][n]
        assert e["sha256"] == sha(data) and e["rows"] == 6 and e["bytes"] == len(data)
        assert e["first_date"] == "2026-12-03" and e["last_date"] == "2026-12-10"
    assert man["review_by"] == "2027-01-14"                                   # oldest last_date 2026-12-10 + 35 days
    assert "35 days" in man["expiry_basis"] and man["validation"] == VALID
    r = man["refresh"]
    assert r["appended_rows"] == {**{n: 2 for n in TRI_FILES}, "nifty50_price.csv": 2}
    assert r["previous_last_date"]["nifty50_tri.csv"] == "2026-12-08"
    assert r["previous_manifest_sha256"] == sha(before["manifest.json"])
    assert man["failures"] == {}
    # the existing readers keep working: expiry reads review_by; the algo loader accepts every sha256
    rows = expiry.benchmark_rows(man, dt.date(2027, 1, 14))
    assert rows[0]["end"] == "2027-01-14" and not rows[0]["expired"]
    assert expiry.benchmark_rows(man, dt.date(2027, 1, 15))[0]["expired"]     # a stalled refresh expires
    from algo import data as algo_data
    loaded = algo_data.load_benchmark_dir(st)
    assert loaded["problems"] == [] and loaded["TRI"]["NIFTY50_TRI.CSV"]["points"]["2026-12-10"] == 103.4


def test_review_by_uses_the_oldest_last_date(tmp_path):
    """One series not updated (only the price file got a new row): review_by follows the oldest file."""
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    make_dir(fe, TRI_OLD, PRICE_OLD + [("2026-12-09", "72.00", "72.60", "71.90", "72.40")])
    p = br.plan(st, fe, VALID, TODAY, HOL)
    assert p["manifest"]["review_by"] == "2027-01-12"                          # 2026-12-08 + 35
    assert p["manifest"]["refresh"]["appended_rows"]["nifty50_tri.csv"] == 0



# ---------------------------------------------------------------- MB-4b: long-history files in the committed manifest
LONG_ROWS = [("2019-01-01", "40.00"), ("2019-01-02", "40.10"), ("2026-12-03", "100.00")]   # SYNTHETIC; overlap agrees
LONG_HISTORY = {"requested_from": "2019-01-01", "requested_to": "2026-12-09", "files": ["nifty50_tri_long.csv"],
                "github_run_id": "1"}


def add_long(st: Path) -> bytes:
    """A merged long-history file (as engine/benchmarks.py merge-long leaves it) next to the 5-year files."""
    data = tri_csv(LONG_ROWS)
    (st / "nifty50_tri_long.csv").write_bytes(data)
    man = json.loads((st / "manifest.json").read_text())
    man["files"]["nifty50_tri_long.csv"] = {**entry("nifty50_tri.csv", data, "total return index (TRI)"), "history": "long",
                                            "requested_from": "2019-01-01", "published_from": "2019-01-01"}
    man["long_history"] = LONG_HISTORY
    (st / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return data


def test_weekly_refresh_keeps_long_history_files_and_still_refreshes(tmp_path, capsys):
    """Before MB-4b's fix every Saturday refresh was REFUSED ("nifty50_tri_long.csv: not in the fetch": the weekly
    fetch is the 5-year one) and the rebuilt manifest would have dropped the long entries. Now the long entries are
    carried over byte-for-byte, the 5-year files still get their new rows, and review_by ignores the long files."""
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    long_bytes = add_long(st)
    long_entry = json.loads((st / "manifest.json").read_text())["files"]["nifty50_tri_long.csv"]
    new_tri = TRI_OLD + [("2026-12-09", "103.10"), ("2026-12-10", "103.40")]
    new_price = PRICE_OLD + [("2026-12-09", "72.00", "72.60", "71.90", "72.40"), ("2026-12-10", "72.40", "72.90", "72.20", "72.60")]
    make_dir(fe, new_tri, new_price)
    vp = tmp_path / "validate.json"
    vp.write_text(json.dumps(VALID))
    rc = br.main(["--stored", str(st), "--fetched", str(fe), "--validation", str(vp), "--today", TODAY.isoformat(),
                  "--holidays", str(_hol(tmp_path))])
    out = capsys.readouterr().out
    assert rc == 0 and "UPDATED" in out and "REFUSED" not in out
    man = json.loads((st / "manifest.json").read_text())
    assert (st / "nifty50_tri_long.csv").read_bytes() == long_bytes                    # byte-for-byte
    assert man["files"]["nifty50_tri_long.csv"] == long_entry and man["long_history"] == LONG_HISTORY
    for n in TRI_FILES:
        assert (st / n).read_bytes() == tri_csv(new_tri) and man["files"][n]["last_date"] == "2026-12-10"
    assert man["review_by"] == "2027-01-14"                                   # 5-year oldest last_date + 35, not 2026-12-03
    assert "nifty50_tri_long.csv" not in man["refresh"]["appended_rows"]
    assert man["refresh"]["long_history_kept"] == ["nifty50_tri_long.csv"]
    from algo import data as algo_data                                         # MB-2's reader joins the two files
    loaded = algo_data.load_benchmark_dir(st)
    assert loaded["problems"] == []
    book = loaded["TRI"]["NIFTY50_TRI.CSV"]                                     # same index_name as the 5-year file
    assert [f["file"] for f in book["files"]] == ["nifty50_tri.csv", "nifty50_tri_long.csv"]
    assert book["points"]["2019-01-01"] == 40.0 and book["points"]["2026-12-10"] == 103.4


def test_long_history_file_hand_edit_still_refused(tmp_path):
    """Carried over unchanged does not mean unchecked: a long file that no longer matches its sha256 is refused."""
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    add_long(st)
    (st / "nifty50_tri_long.csv").write_bytes(tri_csv(LONG_ROWS[:2]))
    make_dir(fe, TRI_OLD + [("2026-12-09", "103.10")], PRICE_OLD)
    with pytest.raises(br.Refused, match="nifty50_tri_long.csv"):
        br.plan(st, fe, VALID, TODAY, HOL)


# ---------------------------------------------------------------- nothing new
def test_nothing_new_writes_nothing(tmp_path, capsys):
    rc, st, before = run(tmp_path, TRI_OLD, PRICE_OLD)
    assert rc == 0 and "NO_CHANGE" in capsys.readouterr().out
    assert unchanged(st, before)


# ---------------------------------------------------------------- refusals (exit 5, nothing written)
@pytest.mark.parametrize("tri_new,why", [
    ([("2026-12-03", "100.00"), ("2026-12-04", "101.01"), ("2026-12-07", "102.00"), ("2026-12-08", "102.50"),
      ("2026-12-09", "103.00")], "history changed"),                                     # a stored value changed
    ([("2026-12-03", "100.00"), ("2026-12-07", "102.00"), ("2026-12-08", "102.50"), ("2026-12-09", "103.00"),
      ("2026-12-10", "103.10")], "history changed"),                                     # a stored row removed
    ([("2026-12-03", "100.00"), ("2026-12-04", "101.00"), ("2026-12-05", "101.50"), ("2026-12-07", "102.00"),
      ("2026-12-08", "102.50"), ("2026-12-09", "103.00")], "history changed"),            # a row inserted (Sat)
    (TRI_OLD[:3], "history changed"),                                                    # truncated reply
    (TRI_OLD + [("2026-12-09", "119.00")], "moved"),                                     # +16.1% > 15%
    (TRI_OLD + [("2026-12-09", "86.00")], "moved"),                                      # -16.1%
    (TRI_OLD + [("2026-12-12", "103.00")], "weekend"),                                   # Saturday, not special
    (TRI_OLD + [("2026-12-14", "103.00")], "after today"),                               # future date
    (TRI_OLD + [("2026-12-08", "103.00")], "not after"),                                 # duplicate date
    (TRI_OLD + [("2026-12-09", "0")], "positive"),                                       # non-positive
])
def test_refusals_write_nothing(tmp_path, capsys, tri_new, why):
    rc, st, before = run(tmp_path, tri_new, PRICE_OLD + [("2026-12-09", "72.00", "72.60", "71.90", "72.40")])
    out = capsys.readouterr().out
    assert rc == br.REFUSED_RC and "REFUSED" in out and why in out, out
    assert unchanged(st, before)


def test_jump_just_inside_the_bound_is_accepted(tmp_path):
    rc, st, _ = run(tmp_path, TRI_OLD + [("2026-12-09", "117.80")], PRICE_OLD)         # +14.9%
    assert rc == 0


def test_weekend_special_session_is_accepted(tmp_path):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    old = [("2026-11-05", "100.00"), ("2026-11-06", "100.50")]
    pold = [("2026-11-05", "1", "1", "1", "70.00"), ("2026-11-06", "1", "1", "1", "70.10")]
    make_dir(st, old, pold)
    make_dir(fe, old + [("2026-11-08", "100.70")], pold + [("2026-11-08", "1", "1", "1", "70.20")])
    p = br.plan(st, fe, VALID, TODAY, HOL)
    assert p["manifest"]["refresh"]["appended_rows"]["nifty50_tri.csv"] == 1
    with pytest.raises(br.Refused, match="weekend"):
        br.plan(st, fe, VALID, TODAY, {"special_sessions": {}})


def test_price_jump_is_checked_on_close(tmp_path, capsys):
    rc, st, before = run(tmp_path, TRI_OLD, PRICE_OLD + [("2026-12-09", "72.00", "90.00", "71.90", "84.00")])
    assert rc == br.REFUSED_RC and "close moved" in capsys.readouterr().out and unchanged(st, before)


def test_validate_not_ok_is_refused(tmp_path, capsys):
    rc, st, before = run(tmp_path, TRI_OLD + [("2026-12-09", "103.00")], PRICE_OLD, validation={"ok": False})
    assert rc == br.REFUSED_RC and "validate" in capsys.readouterr().out and unchanged(st, before)


def test_hand_edited_committed_file_is_refused(tmp_path, capsys):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    make_dir(fe, TRI_OLD + [("2026-12-09", "103.00")], PRICE_OLD)
    (st / "nifty50_tri.csv").write_bytes(tri_csv(TRI_OLD[:3] + [("2026-12-08", "102.60")]))
    with pytest.raises(br.Refused, match="sha256"):
        br.plan(st, fe, VALID, TODAY, HOL)


def test_missing_series_in_fetch_is_refused(tmp_path):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    make_dir(fe, TRI_OLD + [("2026-12-09", "103.00")], PRICE_OLD)
    (fe / "nifty200_quality30_tri.csv").unlink()
    with pytest.raises(br.Refused, match="not in the fetch"):
        br.plan(st, fe, VALID, TODAY, HOL)


def test_optional_series_is_not_adopted_and_failures_stay_clean(tmp_path):
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    make_dir(st, TRI_OLD, PRICE_OLD)
    fman = make_dir(fe, TRI_OLD + [("2026-12-09", "103.00")], PRICE_OLD,
                    failures={"nifty_alpha_lowvol30_tri": "no usable data (optional series: not required)"})
    extra = tri_csv(TRI_OLD)
    (fe / "nifty_alpha_lowvol30_tri.csv").write_bytes(extra)
    fman["files"]["nifty_alpha_lowvol30_tri.csv"] = entry("x", extra, "total return index (TRI)")
    (fe / "manifest.json").write_text(json.dumps(fman))
    p = br.plan(st, fe, VALID, TODAY, HOL)
    m = p["manifest"]
    assert set(m["files"]) == set(TRI_FILES) | {"nifty50_price.csv"} and m["failures"] == {}
    assert m["refresh"]["not_adopted"] == ["nifty_alpha_lowvol30_tri.csv"]
    assert "nifty_alpha_lowvol30_tri" in m["refresh"]["optional_not_fetched"]


def test_fetch_exit_code_ignores_optional_failures(monkeypatch, tmp_path):
    """benchmarks.py fetch: a failure of an OPTIONAL series alone no longer makes the exit non-zero."""
    def fake(out, disc, today, http):
        return {"files": {}, "failures": {"nifty_alpha_lowvol30_tri": "x (optional series: not required)"}}
    monkeypatch.setattr(bm, "cmd_fetch", fake)
    monkeypatch.setattr(bm, "Http", lambda: type("H", (), {"log": []})())
    (tmp_path / "d.json").write_text("{}")
    assert bm.main(["fetch", "--out", str(tmp_path), "--discovery", str(tmp_path / "d.json")]) == 0
    monkeypatch.setattr(bm, "cmd_fetch", lambda *a: {"files": {}, "failures": {"nifty50_tri": "x"}})
    assert bm.main(["fetch", "--out", str(tmp_path), "--discovery", str(tmp_path / "d.json")]) == 2


def _one_file_a_day_behind(tmp_path) -> Path:
    """A copy of the committed folder in which one 5-year file ends one session earlier - a state br.plan accepts and
    the Saturday job pushes (niftyindices publishes one index later)."""
    src, out = REPO / "engine" / "config" / "benchmarks", tmp_path / "lag"
    shutil.copytree(src, out)
    man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    name = next(n for n, e in sorted(man["files"].items()) if e.get("history") != "long")
    rows = (out / name).read_bytes().splitlines(keepends=True)[:-1]
    (out / name).write_bytes(b"".join(rows))
    man["files"][name].update(rows=len(rows) - 1, last_date=rows[-1].decode()[:10], bytes=len(b"".join(rows)),
                              sha256=sha(b"".join(rows)))
    (out / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return out


@pytest.mark.parametrize("lag", [False, True], ids=["committed", "one file a day behind"])
def test_guard_against_the_committed_files(tmp_path, lag):
    """The real committed files + one synthetic new weekday row each: accepted, history byte-identical. Audit 11-1: also
    when the files do not all end on the same day (review_by follows the oldest one, as br.plan says)."""
    src = _one_file_a_day_behind(tmp_path) if lag else REPO / "engine" / "config" / "benchmarks"
    st, fe = tmp_path / "stored", tmp_path / "fetched"
    st.mkdir(); fe.mkdir()
    man = json.loads((src / "manifest.json").read_text())
    long_names = sorted(n for n, e in man["files"].items() if e.get("history") == "long")
    new_days = []
    for n in man["files"]:
        data = (src / n).read_bytes()
        (st / n).write_bytes(data)
        if n in long_names:                  # MB-4b: the weekly fetch is the 5-year one; long files are not in it
            continue
        last = data.decode().splitlines()[-1].split(",")
        nxt = (dt.date.fromisoformat(last[0]) + dt.timedelta(days=1))
        while nxt.weekday() >= 5:
            nxt += dt.timedelta(days=1)
        new_days.append(nxt)
        (fe / n).write_bytes(data + (",".join([nxt.isoformat()] + last[1:]) + "\n").encode())
    (st / "manifest.json").write_bytes((src / "manifest.json").read_bytes())
    fman = json.loads(json.dumps(man))
    for n in long_names:
        del fman["files"][n]
    (fe / "manifest.json").write_text(json.dumps(fman))
    p = br.plan(st, fe, man.get("validation") or VALID, max(new_days) + dt.timedelta(days=3), HOL)
    for n, data in p["files"].items():
        assert data.startswith((src / n).read_bytes())
        assert p["manifest"]["files"][n]["sha256"] == sha(data)
    assert p["manifest"]["review_by"] == (min(new_days) + dt.timedelta(days=35)).isoformat()   # the 5-year files' rule
    for n in long_names:                     # carried over: never rewritten, manifest entry unchanged
        assert n not in p["files"] and p["manifest"]["files"][n] == man["files"][n]
    assert p["manifest"]["refresh"]["long_history_kept"] == long_names
    if long_names:
        assert p["manifest"]["long_history"] == man["long_history"]


# ---------------------------------------------------------------- the workflow text
def _job(name):
    jobs = WF.split("\njobs:\n", 1)[1]
    parts = re.split(r"\n(?=  [a-z_]+:\n)", "\n" + jobs)
    found = [p for p in parts if p.lstrip("\n").startswith(f"  {name}:\n")]
    assert len(found) == 1, name
    return found[0]


def _code(block):
    return "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("#"))


def test_workflow_schedule_and_triggers():
    head = WF.split("\njobs:\n")[0]
    assert re.findall(r'^\s*- cron: "([^"]+)"', WF, flags=re.M) == ["43 5 * * 6"]      # Saturday 11:13 IST
    assert "workflow_dispatch:" in head and "pull_request" not in _code(head) and "push:" not in _code(head)
    assert re.search(r"^permissions:\n  contents: read$", head, flags=re.M)


def test_workflow_main_only_guard_in_both_jobs():
    for job in ("fetch", "commit"):
        b = _job(job)
        assert '[ "$GITHUB_REF" = refs/heads/main ] || {' in b, job
        assert '[ "$GITHUB_EVENT_NAME" != pull_request ]' in b, job
        assert "ref: main" in b, job


def test_workflow_write_permission_only_in_the_commit_job():
    assert re.search(r"permissions:\n      contents: read\n", _job("fetch"))
    assert "contents: write" not in _job("fetch")
    assert re.search(r"permissions:\n      contents: write", _job("commit"))
    # G261 (Batch H): the index_lists job also writes - only its bot branch, through the REST API (see
    # test_g261_index_lists_refresh.py); gate and fetch never write
    assert _code(WF).count("contents: write") == 2
    assert "contents: write" in _code(_job("index_lists")) and "contents: write" not in _job("gate")


def test_workflow_reuses_the_probe_code_and_never_writes_the_repo_in_fetch():
    f = _code(_job("fetch"))
    assert "python engine/benchmarks.py discover --out /tmp/bm" in f
    assert "python engine/benchmarks.py fetch --out /tmp/bm/out --discovery /tmp/bm/discovery.json" in f
    assert "python engine/benchmarks.py validate --dir /tmp/bm/out --mcp-index-dir /tmp/md/index" in f
    assert "git push" not in f and "git add" not in f and "git commit" not in f
    assert "persist-credentials: false" in f


def test_workflow_commits_only_benchmarks_and_is_gated_on_all_exit_codes():
    c = _code(_job("commit"))
    adds = re.findall(r"git add (\S+)", c)
    assert adds == ["engine/config/benchmarks"]
    pushes = [ln.strip() for ln in c.splitlines() if re.search(r"\bgit\s+push\b", ln)]
    assert len(pushes) == 1 and "git push -q origin HEAD:main" in pushes[0]
    assert "git pull -q --rebase origin main" in pushes[0] and "for i in 1 2 3" in pushes[0]
    assert re.search(r"grep -v ' engine/config/benchmarks/'", c)                       # nothing else changed
    assert "grep -v '^engine/config/benchmarks/'" in c                                  # nothing else staged
    # job gate: all three fetch-job exit codes
    gate = re.search(r"^    if: (.+)$", c, flags=re.M).group(1)
    for k in ("discover_rc", "fetch_rc", "validate_rc"):
        assert f"needs.fetch.outputs.{k} == '0'" in gate
    assert "needs.fetch.result == 'success'" in gate
    # step gate: the commit step re-checks the three codes and the guard before anything is staged
    step = c.split("- name: Commit engine/config/benchmarks/ to main (those files only)")[1]
    assert "for v in DISCOVER_RC FETCH_RC VALIDATE_RC GUARD_RC; do" in step
    assert step.index("GUARD_RC") < step.index("git add")
    guard = c.split("- name: Append-only guard")[1].split("- name:")[0]
    assert "python engine/ops/benchmarks_refresh.py --stored engine/config/benchmarks --fetched /tmp/bm/out" in guard
    assert 'echo "GUARD_RC=$grc"' in guard and "exit 1" in guard
    # the fetched files reach the commit job only when all three exit codes were 0
    up = _code(_job("fetch")).split("- name: Keep the fetched files for the commit job")[1].split("- name:")[0]
    assert "if: env.DISCOVER_RC == '0' && env.FETCH_RC == '0' && env.VALIDATE_RC == '0'" in up


def test_workflow_never_touches_data_or_log_branches():
    c = _code(WF)
    for b in ("market-data-prev", "news-facts", "filings-facts", "paper-ledger", "daily-log", "backtest-log",
              "probe-results", "push_log.sh"):
        assert b not in c, b
    assert "--branch market-data " in c and "PUSH-DISABLED" in c                        # read-only clone only


def test_probe_workflow_left_as_it_is():
    probe = (REPO / ".github" / "workflows" / "benchmarks_probe.yml").read_text(encoding="utf-8")
    assert "commit_branch" in probe and "schedule:" not in _code(probe.split("\njobs:")[0])


# ---------------------------------------------------------------- G086 (OH-5): chained to the weekly run
ALGO_WF = (REPO / ".github" / "workflows" / "algo_stats.yml").read_text(encoding="utf-8")


def _head(text):
    return text.split("\njobs:\n")[0]


def _jobs_of(text):
    jobs = text.split("\njobs:\n", 1)[1]
    return {p.lstrip("\n").split(":", 1)[0].strip(): p for p in re.split(r"\n(?=  [a-z_]+:\n)", "\n" + jobs) if p.strip()}


@pytest.mark.parametrize("name,text,first,file_arg", [
    ("benchmarks-weekly", WF, "fetch", "--file engine/config/benchmarks/manifest.json"),
    ("algo-stats", ALGO_WF, "stats", "--file engine/config/algo_stats.json")], ids=["benchmarks", "algo_stats"])
def test_chained_after_weekly_run(name, text, first, file_arg):
    """G086: both Saturday jobs follow the weekly daily-run (workflow_run), cron + dispatch kept as the fallback, and a
    gate job skips the job when its file was already refreshed today (the gated-out fallback weekly run still ends
    'success', so a normal Saturday would otherwise run it twice)."""
    head = _code(_head(text))
    assert re.search(r"  workflow_run:\n    workflows: \[daily-run\]\n    types: \[completed\]", head), name
    assert "schedule:" in head and "workflow_dispatch:" in head, name
    jobs = _jobs_of(text)
    gate = _code(jobs["gate"])
    assert "runs-on: ubuntu-slim" in gate and "timeout-minutes: 5" in gate
    assert "contents: write" not in gate and "persist-credentials: false" in gate
    cond = re.search(r"^    if: (.+)$", gate, flags=re.M).group(1)
    for part in ("github.event_name != 'workflow_run'", "github.event.workflow_run.conclusion == 'success'",
                 "github.event.workflow_run.head_branch == 'main'",
                 "contains(github.event.workflow_run.display_title, 'mode weekly')"):
        assert part in cond, (name, part)
    assert f"python3 engine/ops/weekly_chain.py --kind {name} {file_arg}" in gate
    nxt = _code(jobs[first])
    assert "needs: gate" in nxt and "needs.gate.outputs.run == 'true'" in nxt, name


def test_no_refresh_job_texts_are_gone():
    lat = (ENGINE / "decision" / "latest21.py").read_text(encoding="utf-8")
    con = (REPO / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8")
    assert "no refresh job yet" not in lat and "no refresh job yet" not in con
    assert "benchmarks-weekly" in lat


def test_weekly_chain_gate_skips_only_a_file_refreshed_today(tmp_path, capsys):
    from ops import weekly_chain as wc
    a = tmp_path / "algo_stats.json"
    a.write_text(json.dumps({"run_date": "2026-12-19", "strategies": {}}), encoding="utf-8")
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"retrieved_at_ist": "2026-12-19T11:20:00+05:30",
                             "files": {"x.csv": {"retrieved_at_ist": "2026-12-26T09:00:00+05:30"}}}), encoding="utf-8")
    sat, nxt = dt.date(2026, 12, 19), dt.date(2026, 12, 26)
    assert wc.decide("algo-stats", a, "workflow_run", sat)["run"] is False
    assert wc.decide("algo-stats", a, "schedule", sat)["run"] is False
    assert wc.decide("algo-stats", a, "workflow_dispatch", sat)["run"] is True        # by hand: never skipped
    assert wc.decide("algo-stats", a, "workflow_run", nxt)["run"] is True
    assert wc.decide("benchmarks-weekly", m, "workflow_run", sat)["run"] is False
    # only the top-level retrieved_at_ist counts (a file entry's own date is not the refresh date)
    assert wc.decide("benchmarks-weekly", m, "schedule", nxt)["run"] is True
    # fail open: a missing or unreadable file never blocks a refresh
    assert wc.decide("algo-stats", tmp_path / "nope.json", "workflow_run", sat)["run"] is True
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert wc.decide("benchmarks-weekly", tmp_path / "bad.json", "schedule", sat)["run"] is True
    out = tmp_path / "gh_out"
    assert wc.main(["--kind", "algo-stats", "--file", str(a), "--event", "workflow_run", "--today", "2026-12-19",
                    "--github-output", str(out)]) == 0
    assert out.read_text(encoding="utf-8").strip() == "run=false"
    assert "already refreshed today" in capsys.readouterr().out


def test_algo_stats_job_runs_the_r1_placebos_on_two_workers():
    """G067 (OH-5): the weekly job computes the placebo percentile (100 runs per strategy, 2 workers; about 3.5 min
    measured, the job under 15 minutes) and still writes only algo_stats.json."""
    c = _code(ALGO_WF)
    assert "--benchmarks engine/config/benchmarks --placebos 100 --workers 2" in c
    assert "timeout-minutes: 60" in c and "git add engine/config/algo_stats.json" in c
