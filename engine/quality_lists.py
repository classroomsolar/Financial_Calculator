"""Quality score from NSE Indices' own quality screens (Jay's decision 8 Dec 2026). Standard library only.

Plain words: NSE Indices already picks the highest-quality companies (high ROE, low debt, steady
earnings) for its quality indices and publishes the member lists for free on niftyindices.com.
For each stock we count in how many of the quality lists that apply to it the stock is a member:

  applicable lists = Nifty500 Quality 50                 (every stock: the universe is the Nifty 500)
                   + NIFTY200 Quality 30                  if the stock is in the Nifty 200
                   + Nifty Midcap150 Quality 50           if the stock is in the Nifty Midcap 150
                   + Nifty Smallcap250 Quality 50         if the stock is in the Nifty Smallcap 250
  quality_score    = member lists / applicable lists      (0 .. 1)
  (a quality list also applies when the stock is a member of it but its parent list, reconstituted
   at another time, no longer holds the stock: membership is never lost; lead decision 8 Dec 2026)

Banks, NBFCs and insurers are scored the same way (NSE's quality methodology covers the financial
sector with its own measures). The lists are reconstituted semi-annually, so a snapshot older
than max_age_months (7), a missing list, a list that fails its checks or a file whose sha256 does
not match its manifest gives NO score (QUALITY_LISTS_STALE / QUALITY_LISTS_MISSING): the scorer
then shows INSUFFICIENT_DATA. Nothing is guessed.

LOOK-AHEAD WARNING (Step 4): a snapshot tells who is a member from its effective_from date on.
It must never be applied to earlier dates; a backtest needs point-in-time membership from NSE
Indices' reconstitution announcements, or must apply each snapshot only from effective_from.

CLI:
  python engine/quality_lists.py fetch --out DIR                 (GitHub only: download all 7 lists)
  python engine/quality_lists.py snapshot --from DIR --date YYYY-MM-DD --how TEXT [--run-id ID]
  python engine/quality_lists.py score [--universe engine/config/universe/nifty500.csv] [--liquidity F]
  python engine/quality_lists.py refresh --store DIR [--run-id ID] [--force]
                                         (GitHub market_data job: weekly re-fetch into the market-data store)

WEEKLY REFRESH (Step 4A, 8 Dec 2026). The market_data job (19:00 IST weekdays) runs `refresh` on its checkout of
branch market-data. It fetches all 7 lists on the first run where the last successful verification is 6 or more
days old (robust to late or missed GitHub crons; not tied to a weekday); in the week from an index review (the last
session of March, June, September, December; G378) on every evening, so that new lists come on the day they are out:
  * all 7 lists pass check_list and their sha256 equal the newest valid snapshot (store or engine/config)
      -> no new directory; the verification is recorded in <store>/quality_lists/index.json
  * any list's bytes changed -> a new dated snapshot <store>/quality_lists/<IST date>/ (exact bytes +
      manifest.json, same format as make_snapshot, effective_from = the fetch date) + the verification
  * any list fails to download or fails its checks -> nothing is written but the attempt; the old snapshot
      stays in use (a warning, not a red run). Only a broken store (unreadable index.json, a stored snapshot
      that fails its own checks) exits 1.
Old snapshots are never deleted. The engine (select_snapshot) uses the newest REVIEWED snapshot that passes its
checks (engine/config/quality_lists/, or a store copy of the same bytes; SW-2, G040 / ST8-4): a newer store snapshot
with changed lists is NEW_QUALITY_SNAPSHOT_PENDING_REVIEW until its copy PR is merged (the market_data job opens
no PR) or, without one, until it is 7 days old and a later weekly download still matches it (config
unreviewed_after_days; D163, Jay 22 Dec 2026). Then, or as soon as the reviewed one would be stale while the pending one
is fresh, the pending one is used flagged UNREVIEWED (ST7-10). Staleness (S3, 7 months) counts from the latest verification of the chosen snapshot's exact
content, so an unchanged list confirmed last week is fresh. No store snapshot -> exactly the old behaviour (newest
committed snapshot, age from its snapshot_date).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402
from universe import constituents  # noqa: E402

CONFIG = ENGINE / "config" / "quality_lists.json"
ROOT = ENGINE.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ROW_TOLERANCE = 2          # an index may briefly hold a member more or less (e.g. after a merger)
STORE_SUBDIR = "quality_lists"        # inside a market-data checkout
INDEX_FILE = "index.json"
INDEX_SCHEMA = "quality-lists-index-1.0"
REFRESH_MIN_AGE_DAYS = 6             # refresh when the last successful verification is this old or older
REVIEW_MONTHS = (3, 6, 9, 12)        # G378: NSE's index reviews take effect on the last session of these months
REVIEW_WEEK_DAYS = 7                 # from that day and this many days on, the lists are looked at every evening
MAX_HISTORY = 60                     # verification history kept per snapshot content in index.json
MAX_ATTEMPTS = 30                    # refresh attempts kept in index.json (log)


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def file_name(spec: dict) -> str:
    return spec["url"].rsplit("/", 1)[-1]


def check_list(data: bytes, spec: dict) -> tuple[set[str], list[str]]:
    """-> (symbols, problems). Header, ISIN, symbol and duplicate checks from constituents.py, plus
    the expected member count of the index (+/- ROW_TOLERANCE)."""
    try:
        rows = constituents.parse(data)
    except constituents.ConstituentError as e:
        return set(), [str(e)]
    n = spec.get("expected_rows")
    v = constituents.validate(rows, (n - ROW_TOLERANCE) if n else 1, (n + ROW_TOLERANCE) if n else 100000)
    return {r["symbol"] for r in rows}, v["problems"]


# ---------------------------------------------------------------- fetch (GitHub) + snapshot
def fetch_all(out_dir: Path, config: dict | None = None, request=constituents.get_bytes, now=None) -> dict:
    """Download every list. Never raises for one bad list; fetch_log.json records each result."""
    config = config or load_config()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    log = {"retrieved_at_ist": now.isoformat(timespec="seconds"), "user_agent": net.USER_AGENT, "lists": {}}
    for key, spec in config["lists"].items():
        entry = {"url": spec["url"], "file": file_name(spec)}
        try:
            status, data = request(spec["url"])
            syms, problems = check_list(data, spec)
            entry.update(http=status, bytes=len(data), sha256=constituents.sha256(data), rows=len(syms),
                         problems=problems[:20], status="ok" if not problems else "failed")
            (out_dir / entry["file"]).write_bytes(data)
        except net.HttpError as e:
            entry.update(status="failed", error=str(e)[:300])
        log["lists"][key] = entry
    (out_dir / "fetch_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    return log


def make_snapshot(src_dir: Path, date: str, how: str, *, run_id: str | None = None, config: dict | None = None,
                  root: Path | None = None) -> Path:
    """Copy the exact downloaded bytes into <snapshot_root>/<date>/ and write manifest.json.
    Refuses (ValueError) if any list is missing or fails its checks: a snapshot is all 7 lists or nothing."""
    config = config or load_config()
    src_dir = Path(src_dir)
    flog = json.loads((src_dir / "fetch_log.json").read_text(encoding="utf-8"))
    dest = Path(root or ROOT / config["snapshot_root"]) / date
    entries, problems = {}, []
    for key, spec in config["lists"].items():
        p = src_dir / file_name(spec)
        if not p.exists():
            problems.append(f"{key}: {p.name} not downloaded")
            continue
        data = p.read_bytes()
        syms, probs = check_list(data, spec)
        problems += [f"{key}: {x}" for x in probs]
        entries[key] = {"index": spec["index"], "role": spec["role"], "file": p.name, "source_url": spec["url"],
                        "page_url": spec["page_url"], "sha256": constituents.sha256(data), "bytes": len(data),
                        "rows": len(syms)}
    if problems:
        raise ValueError("snapshot refused: " + "; ".join(problems)[:800])
    dest.mkdir(parents=True, exist_ok=True)
    for e in entries.values():
        shutil.copyfile(src_dir / e["file"], dest / e["file"])
    man = {"snapshot_date": date, "retrieved_at_ist": flog.get("retrieved_at_ist"), "retrieved_how": how,
           "github_run_id": run_id, "user_agent": flog.get("user_agent"),
           "effective_from": date,
           "effective_from_basis": "retrieval date: the membership is proven from this date on. The index's own "
                                   "reconstitution effective date (NSE Indices press release) may be earlier; a "
                                   "backtest must not apply this snapshot before effective_from (look-ahead).",
           "rebalance_note": "Quality indices are reconstituted semi-annually (index pages: June and December for "
                             "Nifty500 Quality 50 and Nifty Smallcap250 Quality 50; 'semi-annually' for the others). "
                             "Refresh the snapshot after each reconstitution.",
           "lists": entries}
    (dest / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return dest


# ---------------------------------------------------------------- load + score
def _months_between(a: dt.date, b: dt.date) -> float:
    return (b.year - a.year) * 12 + (b.month - a.month) + (b.day - a.day) / 31.0


def latest_snapshot_dir(config: dict | None = None, root: Path | None = None) -> Path | None:
    config = config or load_config()
    base = Path(root or ROOT / config["snapshot_root"])
    dirs = sorted(d for d in base.glob("????-??-??") if d.is_dir() and (d / "manifest.json").exists())
    return dirs[-1] if dirs else None


def load_snapshot(snap_dir: Path | None, config: dict | None = None, today: dt.date | None = None,
                  verified_on: dt.date | None = None) -> dict:
    """-> {"status": ok|QUALITY_LISTS_STALE|QUALITY_LISTS_MISSING, "error", "lists": {key: set}, "manifest", "dir"}.

    verified_on: latest date a fresh download proved this snapshot's exact bytes are still NSE Indices' current
    lists (index.json, weekly refresh). Staleness (S3) is measured from the later of snapshot_date and
    verified_on; None = from snapshot_date (the old behaviour)."""
    config = config or load_config()
    today = today or dt.date.today()
    res = {"status": "QUALITY_LISTS_MISSING", "error": None, "lists": {}, "isins": {}, "manifest": None,
           "dir": str(snap_dir) if snap_dir else None}
    if not snap_dir or not (Path(snap_dir) / "manifest.json").exists():
        res["error"] = "no quality-list snapshot"
        return res
    man = json.loads((Path(snap_dir) / "manifest.json").read_text(encoding="utf-8"))
    res["manifest"] = man
    problems = []
    for key, spec in config["lists"].items():
        ent = (man.get("lists") or {}).get(key)
        if not ent:
            problems.append(f"{key} not in the snapshot")
            continue
        p = Path(snap_dir) / ent["file"]
        if not p.exists():
            problems.append(f"{key}: {ent['file']} missing")
            continue
        data = p.read_bytes()
        if constituents.sha256(data) != ent["sha256"]:
            problems.append(f"{key}: sha256 differs from the manifest (file changed after the snapshot)")
            continue
        syms, probs = check_list(data, spec)
        if probs:
            problems.append(f"{key}: " + "; ".join(probs)[:200])
            continue
        res["lists"][key] = syms
        res["isins"][key] = {r["symbol"]: r["isin"] for r in constituents.parse(data)}
    if problems:
        res["error"] = "; ".join(problems)[:600]
        res["lists"] = {}
        return res
    try:
        snap_date = dt.date.fromisoformat(man["snapshot_date"])
    except (KeyError, ValueError):
        res.update(error="manifest snapshot_date missing or invalid", lists={})
        return res
    if snap_date > today:
        res.update(error=f"snapshot date {snap_date} is in the future", lists={})
        return res
    base = max(snap_date, verified_on) if verified_on and verified_on <= today else snap_date
    age = _months_between(base, today)
    if age > config.get("max_age_months", 7):
        what = f"snapshot {snap_date}" + (f" (last verified {base})" if base != snap_date else "")
        res.update(status="QUALITY_LISTS_STALE", lists={},
                   error=f"{what} is {age:.1f} months old (> {config.get('max_age_months', 7)}): "
                         "a semi-annual reconstitution was missed")
        return res
    res["status"] = "ok"
    return res


# ---------------------------------------------------------------- store (market-data branch) + selection
class StoreBroken(Exception):
    """The quality-list store on the market-data branch is unreadable or corrupt (refresh exits 1)."""


def fingerprint(manifest: dict) -> str:
    """One hash of a snapshot's content: the sha256 of every list (key:sha256 lines, sorted). Two snapshots with
    the same fingerprint hold exactly the same bytes, wherever they are stored."""
    lines = sorted(f"{k}:{e.get('sha256')}" for k, e in (manifest.get("lists") or {}).items())
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _empty_index() -> dict:
    return {"schema": INDEX_SCHEMA,
            "note": "Weekly verification of the NSE Indices quality lists by the market_data job "
                    "(engine/quality_lists.py refresh). verifications: per snapshot content (fingerprint = hash of "
                    "the 7 list sha256), when a fresh niftyindices.com download last matched it exactly. "
                    "Snapshots are never deleted.",
            "verifications": {}, "attempts": []}


def load_index(store_ql: Path | None) -> dict:
    """index.json of the store (an empty index when the file does not exist). StoreBroken if unreadable."""
    if store_ql is None:
        return _empty_index()
    p = Path(store_ql) / INDEX_FILE
    if not p.exists():
        return _empty_index()
    try:
        idx = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise StoreBroken(f"{p}: unreadable ({type(e).__name__}: {e})") from e
    if not isinstance(idx, dict) or idx.get("schema") != INDEX_SCHEMA or \
            not isinstance(idx.get("verifications"), dict) or not isinstance(idx.get("attempts"), list):
        raise StoreBroken(f"{p}: not a {INDEX_SCHEMA} file")
    return idx


def _ist_date(stamp: str | None) -> dt.date | None:
    try:
        return dt.datetime.fromisoformat(str(stamp)).astimezone(IST).date()
    except (TypeError, ValueError):
        return None


def verified_on(index: dict, fp: str) -> dt.date | None:
    v = (index.get("verifications") or {}).get(fp) or {}
    return _ist_date(v.get("last_verified_at_ist"))


def last_verification(index: dict) -> dt.datetime | None:
    """Latest successful verification of any snapshot (the refresh schedule runs from this)."""
    best = None
    for v in (index.get("verifications") or {}).values():
        try:
            t = dt.datetime.fromisoformat(str(v.get("last_verified_at_ist"))).astimezone(IST)
        except (TypeError, ValueError):
            continue
        best = t if best is None or t > best else best
    return best


def in_review_week(day: dt.date) -> bool:
    """G378: `day` is the day an index review takes effect or one of the REVIEW_WEEK_DAYS days after it."""
    from decision import calendar as cal, prices
    hol = cal.load_holidays()
    for ym in (day.strftime("%Y-%m"), (day.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")):
        if int(ym[5:7]) in REVIEW_MONTHS:
            review = dt.date.fromisoformat(prices._last_session(ym, hol))
            if review <= day <= review + dt.timedelta(days=REVIEW_WEEK_DAYS):
                return True
    return False


def _snapshot_dirs(base: Path | None) -> list[Path]:
    if base is None or not Path(base).is_dir():
        return []
    return sorted(d for d in Path(base).glob("????-??-??") if d.is_dir() and (d / "manifest.json").exists())


def _integrity(snap_dir: Path, config: dict) -> tuple[dict | None, list[str]]:
    """-> (manifest, problems): files present, sha256 = manifest, every list passes check_list. No age check."""
    try:
        man = json.loads((Path(snap_dir) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, [f"manifest.json unreadable ({type(e).__name__})"]
    probs = []
    for key, spec in config["lists"].items():
        ent = (man.get("lists") or {}).get(key)
        if not ent:
            probs.append(f"{key} not in the snapshot")
            continue
        f = Path(snap_dir) / str(ent.get("file"))
        if not f.exists():
            probs.append(f"{key}: {ent.get('file')} missing")
            continue
        data = f.read_bytes()
        if constituents.sha256(data) != ent.get("sha256"):
            probs.append(f"{key}: sha256 differs from the manifest")
            continue
        probs += [f"{key}: {x}" for x in check_list(data, spec)[1][:3]]
    try:
        dt.date.fromisoformat(str(man.get("effective_from") or man.get("snapshot_date")))
    except ValueError:
        probs.append("effective_from / snapshot_date missing or invalid")
    return man, probs


def _age_key(c: dict) -> tuple[str, str]:
    return c["effective_from"], str((c["manifest"] or {}).get("retrieved_at_ist") or "")


def snapshot_candidates(config: dict | None = None, store_root: Path | None = None,
                        config_root: Path | None = None) -> list[dict]:
    """Every snapshot in the store and in engine/config, newest first (effective_from, then retrieved_at_ist;
    on a full tie the reviewed engine/config copy first). Each: {dir, location, manifest, problems, fingerprint}."""
    config = config or load_config()
    roots = [("config", Path(config_root or ROOT / config["snapshot_root"])), ("store", store_root)]
    out = []
    for loc, base in roots:
        for d in _snapshot_dirs(base):
            man, probs = _integrity(d, config)
            out.append({"dir": d, "location": loc, "manifest": man, "problems": probs,
                        "fingerprint": fingerprint(man) if man else None,
                        "effective_from": str((man or {}).get("effective_from") or (man or {}).get("snapshot_date") or d.name)})
    out.sort(key=lambda c: (*_age_key(c), c["location"] == "config"), reverse=True)
    return out


PENDING_REVIEW_CODE = "NEW_QUALITY_SNAPSHOT_PENDING_REVIEW"
UNREVIEWED_CODE = "QUALITY_SNAPSHOT_UNREVIEWED"


def _pending_entry(c: dict, reviewed: dict | None) -> dict:
    rl = ((reviewed or {}).get("manifest") or {}).get("lists") or {}
    cl = (c.get("manifest") or {}).get("lists") or {}
    changed = sorted(k for k in cl if (rl.get(k) or {}).get("sha256") != (cl.get(k) or {}).get("sha256"))
    return {"snapshot": f"store/{c['dir'].name}", "effective_from": c["effective_from"],
            "fingerprint": c["fingerprint"],
            "retrieved_at_ist": (c.get("manifest") or {}).get("retrieved_at_ist"), "changed_lists": changed}


def select_snapshot(config: dict | None = None, today: dt.date | None = None, store_root: Path | None = None,
                    config_root: Path | None = None) -> dict:
    """load_snapshot of the snapshot the engine should use, plus {"location", "verified_on", "fingerprint",
    "skipped", "pending_review", "unreviewed", "note"}. store_root = <market-data checkout>/quality_lists.

    SW-2 (G040, ST8-4, ST7-10): only a REVIEWED snapshot is used - one in engine/config/quality_lists/ (it came in
    by a merged PR) or a store snapshot with exactly the same bytes (fingerprint). A newer store snapshot with other
    bytes is pending_review (note NEW_QUALITY_SNAPSHOT_PENDING_REVIEW; merging its copy PR is the review). It is used
    with unreviewed true (note QUALITY_SNAPSHOT_UNREVIEWED) when it passes its checks, is fresh, and
      * is config unreviewed_after_days (7) old and a download after the first one still matched it (D163), or
      * the reviewed snapshot is stale or missing (ST7-10) - rather than INSUFFICIENT_DATA for every stock. Staleness (S3) still counts from the
    latest verification of the chosen content. Without any store snapshot: exactly the old behaviour."""
    config = config or load_config()
    today = today or dt.date.today()
    store_root = Path(store_root) if store_root else None
    try:
        index = load_index(store_root) if store_root and store_root.is_dir() else _empty_index()
        index_error = None
    except StoreBroken as e:
        index, index_error = _empty_index(), str(e)
    skipped = []
    base = {"pending_review": None, "unreviewed": False, "note": None, "index_error": index_error}
    if not _snapshot_dirs(store_root):
        d = latest_snapshot_dir(config, config_root)
        man = None
        if d is not None:
            try:
                man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                man = None
        fp = fingerprint(man) if man else None
        von = verified_on(index, fp) if fp else None
        res = load_snapshot(d, config, today, verified_on=von)
        res.update(base, location="config" if d is not None else None, verified_on=von.isoformat() if von else None,
                   fingerprint=fp, skipped=skipped)
        return res
    valid = []
    for c in snapshot_candidates(config, store_root, config_root):
        if c["problems"]:
            skipped.append(f"{c['location']}/{c['dir'].name}: " + "; ".join(c["problems"])[:200])
            continue
        valid.append(c)
    reviewed_fps = {c["fingerprint"] for c in valid if c["location"] == "config"}
    # newest reviewed content (a config snapshot; a store copy of the same bytes counts as the same content)
    reviewed = next((c for c in valid if c["fingerprint"] in reviewed_fps), None)
    # audit #4 C3: "newer" as in snapshot_candidates; by the date alone, lists of the same day's evening were never seen
    pending = next((c for c in valid if c["fingerprint"] not in reviewed_fps and
                    (reviewed is None or _age_key(c) > _age_key(reviewed))), None)
    pend = _pending_entry(pending, reviewed) if pending else None

    def chosen_result(c, unrev):
        von = verified_on(index, c["fingerprint"])
        r = load_snapshot(c["dir"], config, today, verified_on=von)
        r.update(base, location=c["location"], verified_on=von.isoformat() if von else None,
                 fingerprint=c["fingerprint"], skipped=skipped, pending_review=pend, unreviewed=unrev)
        return r

    res = chosen_result(reviewed, False) if reviewed else None
    days, use_from = config.get("unreviewed_after_days"), None
    if pending is not None and days is not None:
        since = dt.date.fromisoformat(pending["effective_from"])
        use_from = since + dt.timedelta(days=int(days))
        seen_again = (verified_on(index, pending["fingerprint"]) or since) > since
    waited = use_from is not None and today >= use_from and seen_again          # D163
    if pending is not None and (waited or res is None or res["status"] != "ok"):
        alt = chosen_result(pending, True)
        if alt["status"] == "ok":
            if res is None or res["status"] != "ok":
                alt["reviewed_error"] = (res or {}).get("error") or "no reviewed quality-list snapshot"
                why = f"the reviewed snapshot is not usable ({alt['reviewed_error'][:150]}); the newer"
            else:
                why = (f"NSE changed them ({', '.join(pend['changed_lists']) or 'none'}); after {int(days)} days without a "
                       "review the new")
            alt["note"] = {"code": UNREVIEWED_CODE, "text": (
                f"Quality lists: {why} {pend['snapshot']} from branch market-data (effective {pend['effective_from']}) is "
                "used UNREVIEWED; it passed every check. Merging its copy PR removes this mark (ST7-10, D163).")[:400]}
            return alt
    if res is None or res["status"] != "ok":
        if res is None:
            res = load_snapshot(None, config, today)
            res.update(base, location=None, verified_on=None, fingerprint=None, skipped=skipped, pending_review=pend,
                       error="no quality-list snapshot passes its checks: " + " | ".join(skipped)[:500])
            return res
    if pend:
        res["note"] = {"code": PENDING_REVIEW_CODE, "text": (
            f"Quality lists: a newer snapshot {pend['snapshot']} (effective {pend['effective_from']}; changed: "
            f"{', '.join(pend['changed_lists']) or 'none'}) is on branch market-data and waits for review (a copy "
            f"PR). The reviewed snapshot {(res.get('manifest') or {}).get('snapshot_date')} stays in use until then"
            + (f", or until {use_from}: then the new one is used UNREVIEWED if a later download still matches it"
               if use_from else "") + " (G040, ST8-4, D163).")[:400]}
    return res


def _record(index: dict, fp: str, snapshot: str, now: dt.datetime, run_id, result: str) -> None:
    v = index["verifications"].setdefault(fp, {"snapshot": snapshot, "first_verified_at_ist": None,
                                               "last_verified_at_ist": None, "history": []})
    stamp = now.isoformat(timespec="seconds")
    v["first_verified_at_ist"] = v["first_verified_at_ist"] or stamp
    v["last_verified_at_ist"] = stamp
    v["last_run_id"] = str(run_id) if run_id is not None else None
    v["history"] = (v.get("history") or []) + [{"verified_at_ist": stamp, "github_run_id": v["last_run_id"],
                                                 "result": result}]
    v["history"] = v["history"][-MAX_HISTORY:]


def _write_index(store_ql: Path, index: dict) -> None:
    p = Path(store_ql) / INDEX_FILE
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    tmp.replace(p)


def refresh(store_ql: Path, *, now: dt.datetime | None = None, run_id=None, config: dict | None = None,
            request=None, force: bool = False, min_age_days: int = REFRESH_MIN_AGE_DAYS,
            config_root: Path | None = None, work_dir: Path | None = None) -> dict:
    """Weekly refresh into <market-data checkout>/quality_lists (see the module docstring).
    -> {"status": NOT_DUE|UNCHANGED|NEW_SNAPSHOT|FETCH_FAILED, "detail", "snapshot", "fingerprint", ...}.
    Raises StoreBroken (exit 1) only when the store itself is broken. Never deletes a snapshot."""
    config = config or load_config()
    now = (now or dt.datetime.now(IST)).astimezone(IST)
    store_ql = Path(store_ql)
    store_ql.mkdir(parents=True, exist_ok=True)
    index = load_index(store_ql)                                        # StoreBroken -> caller
    broken = [f"{d.name}: " + "; ".join(p)[:200] for d in _snapshot_dirs(store_ql)
              for _, p in [_integrity(d, config)] if p]
    if broken:
        raise StoreBroken("stored snapshot fails its checks: " + " | ".join(broken)[:600])
    last = last_verification(index)
    rep = {"status": None, "detail": None, "snapshot": None, "fingerprint": None, "now_ist": now.isoformat(timespec="seconds"),
           "last_verified_at_ist": last.isoformat(timespec="seconds") if last else None, "run_id": run_id}
    if not force and last is not None and (now.date() - last.date()).days < min_age_days \
            and not (last.date() < now.date() and in_review_week(now.date())):
        rep.update(status="NOT_DUE", detail=f"last verified {last.date()} ({(now.date() - last.date()).days} days ago, "
                                              f"refresh at {min_age_days}+ days)")
        return rep                                                      # nothing written

    def attempt(status, detail):
        index["attempts"] = (index.get("attempts") or []) + [{"at_ist": rep["now_ist"], "github_run_id": run_id,
                                                              "status": status, "detail": str(detail)[:400]}]
        index["attempts"] = index["attempts"][-MAX_ATTEMPTS:]
        _write_index(store_ql, index)
        rep.update(status=status, detail=str(detail)[:600])
        return rep

    tmp = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="ql_refresh_"))
    log = fetch_all(tmp, config, request=request or constituents.get_bytes, now=now)
    bad = [f"{k}: {e.get('error') or '; '.join(e.get('problems') or [])}" for k, e in log["lists"].items()
           if e["status"] != "ok"]
    if bad:
        return attempt("FETCH_FAILED", "old snapshot kept; " + " | ".join(bad))
    fetched = {k: {"sha256": e["sha256"]} for k, e in log["lists"].items()}
    fp_new = fingerprint({"lists": fetched})
    newest = next((c for c in snapshot_candidates(config, store_ql, config_root) if not c["problems"]), None)
    if newest is not None and newest["fingerprint"] == fp_new:
        name = f"{newest['location']}/{newest['dir'].name}"
        _record(index, fp_new, name, now, run_id, "UNCHANGED")
        rep.update(snapshot=name, fingerprint=fp_new)
        return attempt("UNCHANGED", f"all {len(fetched)} lists byte-identical to {name}; verification recorded")
    date = now.date().isoformat()
    dest = store_ql / date
    if dest.exists():
        return attempt("FETCH_FAILED", f"old snapshot kept; bytes changed but {dest.name} already exists in the store "
                                       "(a second change on one day is left for the next run)")
    how = (f"GitHub Actions market_data job run {run_id}: weekly refresh (engine/quality_lists.py refresh), plain GET, "
           "honest User-Agent; exact bytes; every list passed check_list")
    try:
        make_snapshot(tmp, date, how, run_id=str(run_id) if run_id is not None else None, config=config, root=store_ql)
    except ValueError as e:
        return attempt("FETCH_FAILED", f"old snapshot kept; {e}")
    man, probs = _integrity(dest, config)
    if probs or fingerprint(man) != fp_new:
        shutil.rmtree(dest)                                             # only the directory this run just made
        return attempt("FETCH_FAILED", "old snapshot kept; new snapshot failed its own checks: " + "; ".join(probs)[:300])
    name = f"store/{date}"
    _record(index, fp_new, name, now, run_id, "NEW_SNAPSHOT")
    changed = sorted(k for k in fetched if newest is None or
                     ((newest["manifest"] or {}).get("lists") or {}).get(k, {}).get("sha256") != fetched[k]["sha256"])
    rep.update(snapshot=name, fingerprint=fp_new, changed_lists=changed)
    return attempt("NEW_SNAPSHOT", f"new snapshot {name}; changed vs "
                                   f"{(newest['location'] + '/' + newest['dir'].name) if newest else 'nothing'}: "
                                   + ", ".join(changed))


def _display_dir(snap_dir) -> str | None:
    """G082 (1), OH-4 A: the snapshot folder as published in latest.json - relative to the repo root
    ('engine/config/quality_lists/2026-12-08'), never the runner's absolute path ('/home/runner/work/...').
    A folder outside the repo (a temporary work folder) shows only its own name (the snapshot date)."""
    if not snap_dir:
        return None
    p = Path(snap_dir)
    try:
        return p.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return p.name


def _is_member(snap: dict, isins: dict | None, renames: dict | None):
    """audit 1 (P7-1): -> member(symbol, list). A company is on a list under its symbol, under its old or new symbol of a
    reviewed rename, or by its ISIN; a new symbol must not cost it the list. A split changes the ISIN and not the symbol, so
    one of the two is enough. isins {symbol: ISIN} of the company file; renames {old: new} (ledger.rename_map())."""
    isins, ren, ids = isins or {}, renames or {}, snap.get("isins") or {}
    names = {k: {ren.get(s, s) for s in v} for k, v in snap["lists"].items()}
    numbers = {k: set((ids.get(k) or {}).values()) - {None, ""} for k in names}
    return lambda sym, key: ren.get(sym, sym) in names[key] or isins.get(sym) in numbers[key]


def members_without_row(symbols: list[str], snap: dict, config: dict | None = None, isins: dict | None = None,
                        renames: dict | None = None) -> list[str]:
    """The members of the quality lists that no row of the company file stands for: gone from the Nifty 500, or renamed
    without a rename row and with another ISIN. Named in the status, so that a lost member is never silent (P7-1)."""
    config, ren, ids = config or load_config(), renames or {}, snap.get("isins") or {}
    rows, numbers = {ren.get(s, s) for s in symbols}, {(isins or {}).get(s) for s in symbols} - {None, ""}
    return sorted({s for key, spec in config["lists"].items() if spec["role"] == "quality" for s in snap["lists"].get(key, ())
                   if ren.get(s, s) not in rows and (ids.get(key) or {}).get(s) not in numbers})


def score(symbols: list[str], snap: dict, config: dict | None = None, isins: dict | None = None,
          renames: dict | None = None) -> dict[str, dict]:
    """{SYM: {"score": float|None, "status", "members": [...], "applicable": [...], "source", "asof",
    "effective_from"}} for every symbol. A bad snapshot gives score None with its status for all.
    isins, renames: see _is_member."""
    config = config or load_config()
    man = snap.get("manifest") or {}
    src = f"NSE Indices quality lists snapshot {man.get('snapshot_date')} ({_display_dir(snap.get('dir'))})"
    extra = {k: snap[k] for k in ("location", "verified_on", "pending_review", "unreviewed", "note") if k in snap}
    out = {}
    member = _is_member(snap, isins, renames)
    for sym in symbols:
        if snap["status"] != "ok":
            out[sym] = {"score": None, "status": snap["status"], "error": snap["error"], "members": [],
                        "applicable": [], "source": src, "asof": man.get("snapshot_date"),
                        "effective_from": man.get("effective_from"), **extra}
            continue
        applicable = []
        for key, spec in config["lists"].items():
            if spec["role"] != "quality":
                continue
            rule = spec["applies"]
            # applicable if the parent list holds the symbol OR the symbol is a member of this quality
            # list: a member never loses credit because the parent was reconstituted at another time
            if rule == "all" or (rule.startswith("member_of:") and member(sym, rule.split(":", 1)[1])) or member(sym, key):
                applicable.append(key)
        members = [k for k in applicable if member(sym, k)]
        out[sym] = {"score": round(len(members) / len(applicable), 6), "status": "ok", "error": None,
                    "members": members, "applicable": applicable, "source": src,
                    "asof": man.get("snapshot_date"), "effective_from": man.get("effective_from"), **extra}
    return out


def score_universe(symbols: list[str], today: dt.date | None = None, config: dict | None = None,
                   snap_dir: Path | None = None, store_root: Path | None = None, isins: dict | None = None,
                   renames: dict | None = None) -> dict[str, dict]:
    """Scores for the engine. snap_dir given -> that snapshot (old behaviour). Otherwise select_snapshot: the
    newest valid snapshot of the market-data store (store_root = <checkout>/quality_lists) or engine/config,
    staleness from its latest verification; no store snapshot -> the newest committed snapshot, as before.
    isins, renames: see _is_member; every entry also carries `members_without_row` of the whole snapshot."""
    config = config or load_config()
    snap = load_snapshot(snap_dir, config, today) if snap_dir else select_snapshot(config, today, store_root)
    lost = members_without_row(symbols, snap, config, isins, renames)
    return {s: {**e, "members_without_row": lost} for s, e in score(symbols, snap, config, isins=isins, renames=renames).items()}


def coverage(scores: dict[str, dict], eligible: set[str] | None = None) -> dict:
    syms = [s for s in scores if eligible is None or s in eligible]
    vals = [scores[s]["score"] for s in syms]
    dist = {}
    for v in vals:
        k = "none" if v is None else f"{v:.3f}"
        dist[k] = dist.get(k, 0) + 1
    return {"symbols": len(syms), "scored": sum(v is not None for v in vals),
            "non_zero": sum(1 for v in vals if v), "distribution": dict(sorted(dist.items()))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NSE Indices quality lists -> quality score")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--from", dest="src", required=True)
    s.add_argument("--date", required=True)
    s.add_argument("--how", required=True)
    s.add_argument("--run-id")
    r = sub.add_parser("refresh", help="weekly refresh into a market-data checkout (GitHub market_data job)")
    r.add_argument("--store", required=True, help="market-data checkout; snapshots go to <store>/quality_lists")
    r.add_argument("--run-id")
    r.add_argument("--force", action="store_true", help="fetch even if verified less than 6 days ago")
    r.add_argument("--now", help="ISO time with offset (tests)")
    c = sub.add_parser("score")
    c.add_argument("--store", help="market-data checkout (uses its quality_lists/ snapshots too)")
    c.add_argument("--universe", default=str(ENGINE / "config" / "universe" / "nifty500.csv"))
    c.add_argument("--liquidity", help="liquidity CSV; only status KEEP symbols are counted")
    c.add_argument("--today")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        log = fetch_all(Path(a.out))
        for k, e in log["lists"].items():
            print(f"{k}: {e['status']} http={e.get('http')} rows={e.get('rows')} sha256={e.get('sha256', '')[:12]} "
                  f"{e.get('error') or '; '.join(e.get('problems') or [])}")
        return 0 if all(e["status"] == "ok" for e in log["lists"].values()) else 1
    if a.cmd == "snapshot":
        print(make_snapshot(Path(a.src), a.date, a.how, run_id=a.run_id))
        return 0
    if a.cmd == "refresh":
        now = dt.datetime.fromisoformat(a.now) if a.now else None
        try:
            rep = refresh(Path(a.store) / STORE_SUBDIR, now=now, run_id=a.run_id, force=a.force)
        except StoreBroken as e:
            print(f"STATUS STORE_BROKEN {e}")
            return 1
        print(f"STATUS {rep['status']} {rep['detail']}")
        print(json.dumps(rep, indent=1))
        return 0
    with open(a.universe, encoding="utf-8", newline="") as fh:
        isins = {r["symbol"].strip().upper(): (r.get("isin") or "").strip() for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()}
    syms = list(isins)
    elig = None
    if a.liquidity:
        with open(a.liquidity, encoding="utf-8", newline="") as fh:
            elig = {r["symbol"].strip().upper() for r in csv.DictReader(fh) if r.get("status") == "KEEP"}
    today = dt.date.fromisoformat(a.today) if a.today else None
    from decision.ledger import rename_map
    sc = score_universe(syms, today, store_root=Path(a.store) / STORE_SUBDIR if a.store else None, isins=isins, renames=rename_map())
    any_s = next(iter(sc.values()), {})
    print(json.dumps({"snapshot": any_s.get("asof"), "location": any_s.get("location"),
                      "verified_on": any_s.get("verified_on"), "status": any_s.get("status"),
                      "members_without_row": any_s.get("members_without_row"),
                      **coverage(sc, elig)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
