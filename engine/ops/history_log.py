"""MG-1 engine part (G081 part 2, D-08): the dated history of latest.json on the orphan branch `history-log`.

After each morning, evening and Saturday weekly daily run the workflow (.github/scripts/push_history.sh) adds a
TRIMMED copy of the list it built to the branch, so any past day's list can be read again later (audit, Check 3, "what
did the list say on 12 Jan?"):

    history/<IST run date>_<mode>.json.gz        e.g. history/2026-12-18_morning.json.gz,
                                                       history/2026-12-19_weekly.json.gz

G282 (AR-O35, D141 (2)): the weekly list is kept too. It is never published (D62 keeps Friday's list on weekends), so
before G282 the weekly BUY list could not be read again. The mode is in the file name, so a weekly copy never replaces
the same day's morning or evening copy. The copy is a record only: it never publishes and the branch never deploys.

Trimmed = the three big parts that are not the list are dropped: `price_history` (moved out by SW-3; dropped again if
an older file still carries it), `watchlist[].components` and `news`. Everything else stays as built and validated.
The copy must pass the validator's privacy walk (no private key, no PAN-like / account-like / phone-like value, no
absolute path); a copy that does not is refused (exit 3) and nothing is pushed.

The gzip bytes are deterministic (mtime 0, no file name), so the same list gives the same file and a re-run that
changes nothing adds no commit. A second run of the same mode on the same IST date replaces that day's file.

Window: the newest KEEP (260, about 5.5 months of two runs a weekday plus one weekly copy each Saturday) files are
kept; older ones are removed at every add. The monthly reset (Gaps_list 18.1 G081, review row "AGREED (part)"): in the
first run of a new IST month the push script makes ONE new orphan commit carrying the current tree - the newest 260
files - and force-pushes it with a lease; only the old git history is dropped, never a kept file. `reset_month.txt` on
the branch holds the IST month of the last reset. The branch never deploys: every commit carries website/vercel.json
(the marker Vercel reads with Root Directory `website`, engine/ops/nodeploy.py) and the same bytes as a root
vercel.json.

Standard library only. CLI (used by push_history.sh; exit 0 = written, 2 = bad arguments, 3 = refused):
    python engine/ops/history_log.py add --latest website/data/latest.json --branch-dir DIR --mode morning \
        --date 2026-12-18 [--keep 260]
"""
from __future__ import annotations

import argparse
import copy
import gzip
import io
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
from ops import nodeploy  # noqa: E402

KEEP = 260
HISTORY_DIR = "history"
RESET_FILE = "reset_month.txt"
ROOT_VERCEL = "vercel.json"
MODES = ("morning", "evening", "weekly")                     # G282: the Saturday weekly list is kept too
MODE_ORDER = {m: i for i, m in enumerate(MODES)}              # on one date: morning, evening, then weekly
NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})_(" + "|".join(MODES) + r")\.json\.gz")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
DROPPED = ("price_history", "news", "watchlist[].components")


def trim(latest: dict) -> dict:
    """A copy of latest.json without price_history, news and watchlist[].components (the input is not changed)."""
    if not isinstance(latest, dict):
        raise ValueError("latest.json must be a JSON object")
    out = copy.deepcopy(latest)
    out.pop("price_history", None)
    out.pop("news", None)
    for row in out.get("watchlist") or []:
        if isinstance(row, dict):
            row.pop("components", None)
    return out


def privacy_errors(doc: dict) -> list[str]:
    """The validator's own privacy walk (private keys, private-number patterns, absolute paths) on the copy."""
    import validate_latest_json as v
    errors: list[str] = []
    v._walk(doc, "", errors)
    return errors


def gz_bytes(doc: dict) -> bytes:
    """Deterministic gzip of the compact JSON: no file name, mtime 0 -> same list, same bytes."""
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=False).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=9) as g:
        g.write(raw)
    return buf.getvalue()


def file_name(date: str, mode: str) -> str:
    if not DATE_RE.fullmatch(str(date)):
        raise ValueError(f"bad date {date!r} (YYYY-MM-DD)")
    if mode not in MODES:
        raise ValueError(f"bad mode {mode!r} (only {', '.join(MODES)} runs are kept)")
    return f"{date}_{mode}.json.gz"


def _key(name: str):
    m = NAME_RE.fullmatch(name)
    return (m.group(1), MODE_ORDER[m.group(2)]) if m else ("", -1)


def prune(hist: Path, keep: int = KEEP) -> list[str]:
    """Keep the newest `keep` history files (by date, then morning, evening, weekly); remove the rest and any file
    that is not a history file. -> the removed names."""
    if keep < 1:
        raise ValueError("keep must be at least 1")
    names = sorted((p.name for p in hist.iterdir() if p.is_file()), key=_key)
    stray = [n for n in names if not NAME_RE.fullmatch(n)]
    good = [n for n in names if NAME_RE.fullmatch(n)]
    gone = stray + good[:max(0, len(good) - keep)]
    for n in gone:
        (hist / n).unlink()
    return gone


def add(latest_path, branch_dir, mode: str, date: str, keep: int = KEEP) -> dict:
    """Write the trimmed, gzipped copy into the branch checkout, prune the window and write the no-deploy markers.
    Raises ValueError when the copy fails the privacy walk (nothing is written then)."""
    name = file_name(date, mode)
    doc = json.loads(Path(latest_path).read_text(encoding="utf-8"))
    small = trim(doc)
    errs = privacy_errors(small)
    if errs:
        raise ValueError("privacy check failed: " + "; ".join(errs[:5]))
    root = Path(branch_dir)
    hist = root / HISTORY_DIR
    hist.mkdir(parents=True, exist_ok=True)
    data = gz_bytes(small)
    target = hist / name
    if not (target.is_file() and target.read_bytes() == data):
        target.write_bytes(data)
    removed = prune(hist, keep)
    nodeploy.write(root)
    rv = root / ROOT_VERCEL
    if not (rv.is_file() and rv.read_text(encoding="utf-8") == nodeploy.VERCEL_TEXT):
        rv.write_text(nodeploy.VERCEL_TEXT, encoding="utf-8")
    kept = sorted((p.name for p in hist.iterdir()), key=_key)
    return {"file": f"{HISTORY_DIR}/{name}", "bytes": len(data), "kept": len(kept), "removed": removed,
            "oldest": kept[0] if kept else None, "newest": kept[-1] if kept else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="write the trimmed copy into a history-log checkout")
    a.add_argument("--latest", required=True)
    a.add_argument("--branch-dir", required=True)
    a.add_argument("--mode", required=True)
    a.add_argument("--date", required=True)
    a.add_argument("--keep", type=int, default=KEEP)
    args = ap.parse_args(argv)
    try:
        info = add(args.latest, args.branch_dir, args.mode, args.date, args.keep)
    except (OSError, json.JSONDecodeError) as e:
        print(f"history_log: cannot read {args.latest}: {e}")
        return 2
    except ValueError as e:
        print(f"history_log: refused: {e}")
        return 3
    print(f"history_log: {info['file']} ({info['bytes']} bytes gz); {info['kept']} file(s) kept "
          f"({info['oldest']} .. {info['newest']}); removed {len(info['removed'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
