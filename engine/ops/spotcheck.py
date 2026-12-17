"""PF-1 (G011): the record format of the Z.1 spot-check - counts only, never any text.

Z.1 (PLAN-Z1, D31): on the rehearsal day an independent session re-reads the same day's newspaper PDFs and checks
10 random facts per paper (company, number, page) against the PDF. The newspaper PDFs are never stored (CLAUDE.md
rule 5), so the check must happen in a live session; this module only fixes what the RESULT looks like, so that it
can be written to the `daily-log` branch as `spotcheck/<D>.json` and read by the Z.1 record (G084).

  {"schema": "spotcheck 1", "date": "2026-12-24", "checked_by": "claude-session",
   "checked_at_ist": "2026-12-24T14:30+05:30", "z1": true,
   "papers": [{"paper": "FE", "reader": "gemini", "facts_checked": 10,
               "facts_wrong": {"company": 0, "number": 1, "page": 0}, "error_rate": 0.1}, ...],
   "facts_checked": 40, "facts_wrong": {"company": 0, "number": 3, "page": 0}, "error_rate": 0.075}

Rules (all enforced by validate()):
  * Only the keys above. No text field of any kind (no note, quote, headline, company name): unknown keys are refused,
    `checked_by` is a short token (letters, digits, . _ -; at most 40), every count is a plain non-negative integer.
  * `checked_at_ist` carries the explicit +05:30 offset, falls on the paper's own date and lies between 11:15 and
    23:59 IST (D74: never inside the 09:15-11:15 quiet window, never after midnight).
  * `reader` is claude or gemini (who produced the facts that were checked); `paper` is one of papers.PAPERS.
  * error_rate = facts wrong (company + number + page) / facts checked, rounded to 4 places; a fact wrong in two ways
    is counted by the checker once per kind, so wrong can never exceed checked per paper.
  * A Z.1 record (`z1: true`) needs at least 40 facts checked in total (4 papers x 10).

CLI (prints the JSON; pushing to branch daily-log is NOT done here, see the PF-1 note):
  python engine/ops/spotcheck.py write --date 2026-12-24 --checked-by claude-session --checked-at 2026-12-24T14:30+05:30
         --z1 --paper FE:gemini:10:0:1:0 --paper ET:gemini:10:0:0:0 ...   [--out FILE]
         (--paper CODE:READER:CHECKED:WRONG_COMPANY:WRONG_NUMBER:WRONG_PAGE)
  python engine/ops/spotcheck.py check FILE
Exit 0 = valid / printed, 2 = refused.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
from news import papers as paperlib  # noqa: E402

SCHEMA = "spotcheck 1"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
WINDOW_FROM = dt.time(11, 15)       # D74: the quiet window ends at 11:15 IST
Z1_MIN_FACTS = 40
KINDS = ("company", "number", "page")
READERS = ("claude", "gemini")
TOP_KEYS = ("schema", "date", "checked_by", "checked_at_ist", "z1", "papers", "facts_checked", "facts_wrong", "error_rate")
PAPER_KEYS = ("paper", "reader", "facts_checked", "facts_wrong", "error_rate")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class SpotcheckError(ValueError):
    pass


def _count(v, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise SpotcheckError(f"{what} must be a non-negative whole number (got {v!r})")
    return v


def _keys(d, allowed, what: str) -> None:
    if not isinstance(d, dict):
        raise SpotcheckError(f"{what} must be an object")
    extra = sorted(set(d) - set(allowed))
    if extra:
        raise SpotcheckError(f"{what}: unknown key {extra} (counts only, no text)")


def _wrong(d, what: str) -> dict:
    _keys(d, KINDS, what + " facts_wrong")
    if set(d) != set(KINDS):
        raise SpotcheckError(f"{what} facts_wrong needs exactly {list(KINDS)}")
    return {k: _count(d[k], f"{what} facts_wrong.{k}") for k in KINDS}


def _rate(wrong: int, checked: int) -> float:
    return round(wrong / checked, 4)


def _check_time(date: str, at) -> None:
    try:
        t = dt.datetime.fromisoformat(str(at))
    except ValueError:
        raise SpotcheckError(f"checked_at_ist {at!r} is not an ISO time") from None
    if t.utcoffset() != dt.timedelta(hours=5, minutes=30):
        raise SpotcheckError(f"checked_at_ist {at!r} must carry the IST offset +05:30")
    if t.date().isoformat() != date:
        raise SpotcheckError(f"checked_at_ist {at!r} is not on the paper's date {date}")
    if not WINDOW_FROM <= t.time().replace(tzinfo=None) <= dt.time(23, 59, 59):
        raise SpotcheckError(f"checked_at_ist {at!r} is outside 11:15-23:59 IST (D74: the quiet window ends 11:15)")


def validate(rec) -> None:
    """Raises SpotcheckError for anything that is not a well-formed, counts-only record."""
    _keys(rec, TOP_KEYS, "record")
    if set(rec) != set(TOP_KEYS):
        raise SpotcheckError(f"record needs exactly the keys {list(TOP_KEYS)}")
    if rec["schema"] != SCHEMA:
        raise SpotcheckError(f"schema must be {SCHEMA!r}")
    date = rec["date"]
    if not isinstance(date, str) or not DATE_RE.fullmatch(date):
        raise SpotcheckError(f"date {date!r} must be YYYY-MM-DD")
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        raise SpotcheckError(f"date {date!r} is not a calendar date") from None
    if not isinstance(rec["checked_by"], str) or not TOKEN_RE.fullmatch(rec["checked_by"]):
        raise SpotcheckError("checked_by must be a short token (letters, digits, . _ -; at most 40), not text")
    _check_time(date, rec["checked_at_ist"])
    if not isinstance(rec["z1"], bool):
        raise SpotcheckError("z1 must be true or false")
    papers = rec["papers"]
    if not isinstance(papers, list) or not papers:
        raise SpotcheckError("papers must be a non-empty list")
    seen, tot, tw = set(), 0, dict.fromkeys(KINDS, 0)
    for p in papers:
        _keys(p, PAPER_KEYS, "paper entry")
        if set(p) != set(PAPER_KEYS):
            raise SpotcheckError(f"paper entry needs exactly the keys {list(PAPER_KEYS)}")
        if p["paper"] not in paperlib.PAPERS:
            raise SpotcheckError(f"paper {p['paper']!r} is not one of {paperlib.PAPERS}")
        if p["paper"] in seen:
            raise SpotcheckError(f"paper {p['paper']} appears twice")
        seen.add(p["paper"])
        if p["reader"] not in READERS:
            raise SpotcheckError(f"reader {p['reader']!r} must be one of {READERS}")
        n = _count(p["facts_checked"], f"{p['paper']} facts_checked")
        if n < 1:
            raise SpotcheckError(f"{p['paper']}: facts_checked must be at least 1")
        w = _wrong(p["facts_wrong"], p["paper"])
        if sum(w.values()) > n:
            raise SpotcheckError(f"{p['paper']}: more wrong ({sum(w.values())}) than checked ({n})")
        if p["error_rate"] != _rate(sum(w.values()), n):
            raise SpotcheckError(f"{p['paper']}: error_rate {p['error_rate']!r} does not match the counts")
        tot += n
        for k in KINDS:
            tw[k] += w[k]
    if rec["facts_checked"] != tot:
        raise SpotcheckError(f"facts_checked {rec['facts_checked']!r} is not the sum of the papers ({tot})")
    if _wrong(rec["facts_wrong"], "record") != tw:
        raise SpotcheckError(f"facts_wrong {rec['facts_wrong']!r} is not the sum of the papers ({tw})")
    if rec["error_rate"] != _rate(sum(tw.values()), tot):
        raise SpotcheckError(f"error_rate {rec['error_rate']!r} does not match the counts")
    if rec["z1"] and tot < Z1_MIN_FACTS:
        raise SpotcheckError(f"a Z.1 record needs at least {Z1_MIN_FACTS} facts checked (got {tot})")


def build_record(date: str, papers: list[dict], checked_by: str, checked_at_ist: str, z1: bool = False) -> dict:
    """Totals and error rates are computed here; the result is validated before it is returned."""
    out_papers = []
    for p in papers:
        w = _wrong(p.get("facts_wrong"), str(p.get("paper")))
        n = _count(p.get("facts_checked"), f"{p.get('paper')} facts_checked")
        if n < 1:
            raise SpotcheckError(f"{p.get('paper')}: facts_checked must be at least 1")
        out_papers.append({"paper": p.get("paper"), "reader": p.get("reader"), "facts_checked": n, "facts_wrong": w,
                           "error_rate": _rate(sum(w.values()), n)})
    tot = sum(p["facts_checked"] for p in out_papers)
    tw = {k: sum(p["facts_wrong"][k] for p in out_papers) for k in KINDS}
    rec = {"schema": SCHEMA, "date": date, "checked_by": checked_by, "checked_at_ist": checked_at_ist, "z1": bool(z1),
           "papers": out_papers, "facts_checked": tot, "facts_wrong": tw,
           "error_rate": _rate(sum(tw.values()), tot) if tot else 0.0}
    validate(rec)
    return rec


def _parse_paper(spec: str) -> dict:
    parts = spec.split(":")
    if len(parts) != 6:
        raise SpotcheckError(f"--paper {spec!r}: expected CODE:READER:CHECKED:WRONG_COMPANY:WRONG_NUMBER:WRONG_PAGE")
    nums = []
    for x in parts[2:]:
        if not x.isdigit():
            raise SpotcheckError(f"--paper {spec!r}: counts must be whole numbers")
        nums.append(int(x))
    return {"paper": parts[0], "reader": parts[1], "facts_checked": nums[0],
            "facts_wrong": dict(zip(KINDS, nums[1:]))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--date", required=True)
    w.add_argument("--checked-by", required=True)
    w.add_argument("--checked-at", required=True, help="ISO time with +05:30, between 11:15 and 23:59 IST")
    w.add_argument("--z1", action="store_true")
    w.add_argument("--paper", action="append", required=True)
    w.add_argument("--out")
    c = sub.add_parser("check")
    c.add_argument("file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "write":
            rec = build_record(a.date, [_parse_paper(s) for s in a.paper], a.checked_by, a.checked_at, a.z1)
            text = json.dumps(rec, indent=2) + "\n"
            if a.out:
                Path(a.out).write_text(text, encoding="utf-8")
            print(text, end="")
        else:
            try:
                doc = json.loads(Path(a.file).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise SpotcheckError(f"{a.file}: not readable JSON ({type(e).__name__})") from None
            validate(doc)
            print("spotcheck record OK")
    except SpotcheckError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
