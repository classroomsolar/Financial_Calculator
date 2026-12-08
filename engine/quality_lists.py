"""Quality score from NSE Indices' own quality screens (Sir's decision 8 Dec 2026). Standard library only.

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
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import shutil
import sys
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


def load_snapshot(snap_dir: Path | None, config: dict | None = None, today: dt.date | None = None) -> dict:
    """-> {"status": ok|QUALITY_LISTS_STALE|QUALITY_LISTS_MISSING, "error", "lists": {key: set}, "manifest", "dir"}."""
    config = config or load_config()
    today = today or dt.date.today()
    res = {"status": "QUALITY_LISTS_MISSING", "error": None, "lists": {}, "manifest": None,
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
    if problems:
        res["error"] = "; ".join(problems)[:600]
        res["lists"] = {}
        return res
    try:
        snap_date = dt.date.fromisoformat(man["snapshot_date"])
    except (KeyError, ValueError):
        res.update(error="manifest snapshot_date missing or invalid", lists={})
        return res
    age = _months_between(snap_date, today)
    if snap_date > today:
        res.update(error=f"snapshot date {snap_date} is in the future", lists={})
        return res
    if age > config.get("max_age_months", 7):
        res.update(status="QUALITY_LISTS_STALE", lists={},
                   error=f"snapshot {snap_date} is {age:.1f} months old (> {config.get('max_age_months', 7)}): "
                         "a semi-annual reconstitution was missed")
        return res
    res["status"] = "ok"
    return res


def score(symbols: list[str], snap: dict, config: dict | None = None) -> dict[str, dict]:
    """{SYM: {"score": float|None, "status", "members": [...], "applicable": [...], "source", "asof",
    "effective_from"}} for every symbol. A bad snapshot gives score None with its status for all."""
    config = config or load_config()
    man = snap.get("manifest") or {}
    src = f"NSE Indices quality lists snapshot {man.get('snapshot_date')} ({snap.get('dir')})"
    out = {}
    for sym in symbols:
        if snap["status"] != "ok":
            out[sym] = {"score": None, "status": snap["status"], "error": snap["error"], "members": [],
                        "applicable": [], "source": src, "asof": man.get("snapshot_date"),
                        "effective_from": man.get("effective_from")}
            continue
        applicable = []
        for key, spec in config["lists"].items():
            if spec["role"] != "quality":
                continue
            rule = spec["applies"]
            # applicable if the parent list holds the symbol OR the symbol is a member of this quality
            # list: a member never loses credit because the parent was reconstituted at another time
            if rule == "all" or (rule.startswith("member_of:") and sym in snap["lists"][rule.split(":", 1)[1]]) \
                    or sym in snap["lists"][key]:
                applicable.append(key)
        members = [k for k in applicable if sym in snap["lists"][k]]
        out[sym] = {"score": round(len(members) / len(applicable), 6), "status": "ok", "error": None,
                    "members": members, "applicable": applicable, "source": src,
                    "asof": man.get("snapshot_date"), "effective_from": man.get("effective_from")}
    return out


def score_universe(symbols: list[str], today: dt.date | None = None, config: dict | None = None,
                   snap_dir: Path | None = None) -> dict[str, dict]:
    """Convenience for build_latest / the weekly job: newest committed snapshot -> scores."""
    config = config or load_config()
    snap_dir = snap_dir or latest_snapshot_dir(config)
    return score(symbols, load_snapshot(snap_dir, config, today), config)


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
    c = sub.add_parser("score")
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
    with open(a.universe, encoding="utf-8", newline="") as fh:
        syms = [r["symbol"].strip().upper() for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]
    elig = None
    if a.liquidity:
        with open(a.liquidity, encoding="utf-8", newline="") as fh:
            elig = {r["symbol"].strip().upper() for r in csv.DictReader(fh) if r.get("status") == "KEEP"}
    today = dt.date.fromisoformat(a.today) if a.today else None
    sc = score_universe(syms, today)
    print(json.dumps(coverage(sc, elig), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
