"""G272 (AR-O30, Check 3, D145): is the market-data store a VERIFIED one? Decided from the branch's commit subjects,
the same way the evening gate does (schedule_guard.STORE_VERIFIED_RE, AUD-A-02b) and past_members carries the tag.

Commit subjects on branch market-data (newest first):
  * market_data.yml final step:  "market data VERIFIED-OK run N"            -> VERIFIED
                                 "market data VERIFY-FAILED exit E run N"   -> NOT_VERIFIED
  * market_data.yml after a pass: "market data pass P run N"                -> NOT_VERIFIED (pushed before the final
                                                                               verify: a run stopped or still running)
  * past_members.yml (engine/universe/past_members.push_message), on top of the cloned head, live files unchanged:
      "past_members[ dividends] pass P run N; live store files unchanged from SHA (VERIFIED-OK)"
        -> the parent decides: the next subject when the log has it, else the carried tag (depth-1 clone)
      "... (parent-not-verified)"                                            -> NOT_VERIFIED
  * anything else (empty, unknown wording)                                   -> NOT_VERIFIED (fail closed)

Used by .github/workflows/daily_run.yml (morning and weekly: fall back to market-data-prev, the last verified store,
or tell the engine STORE_NOT_VERIFIED) and algo_stats.yml (skip on an unverified store). The evening run is gated
already: it starts only after a successful market-data run.

  python engine/ops/store_verify.py decide --head .data/market-data [--prev /tmp/md_prev] [--also .data/market-data-all] [--out FILE]
    prints verified=, use=head|prev, state=VERIFIED|FALLBACK_PREV|NOT_VERIFIED, head=, used=, reason=, message=
    and writes FILE (JSON, read by engine/run_daily.py --store-check). Exit 0 always (2 = bad arguments)."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARKER = "VERIFIED-OK"                                                   # = universe/past_members.MARKER
STORE_VERIFIED_RE = re.compile(r"^market data VERIFIED-OK run \S+")     # = ops/schedule_guard.STORE_VERIFIED_RE
STORE_FAILED_RE = re.compile(r"^market data VERIFY-FAILED exit (\S+) run \S+")
STORE_PASS_RE = re.compile(r"^market data pass (\d+) run \S+")
PAST_MEMBERS_RE = re.compile(r"^past_members(?: dividends)? pass \d+ run \S+; live store files unchanged from \S+ "
                             r"\((VERIFIED-OK|parent-not-verified)\)$")
STATES = ("VERIFIED", "FALLBACK_PREV", "NOT_VERIFIED")


LONG_DIGITS = re.compile(r"(?<!\d)(?<!\d\.)\d{9,}(?!\d|\.\d)")       # a decimal stays; a full stop after it does not hide it (08-5)


def public_subject(s) -> str:
    """A commit subject safe for the public latest.json: the validator's privacy scan reads any run of 9+ digits as
    a possible account number, so a GitHub run id becomes '...' + its last 4 digits ('run ...6955')."""
    return LONG_DIGITS.sub(lambda m: "..." + m.group()[-4:], str(s or ""))


def _short(s: str, n: int = 120) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 3] + "..."


def verify_subjects(subjects) -> dict:
    """market-data commit subjects, newest first -> {"status": VERIFIED | NOT_VERIFIED, "reason", "head_subject"}."""
    subs = [str(s or "").strip() for s in (subjects or [])]
    head = subs[0] if subs else ""
    carried = False
    for s in subs:
        if STORE_VERIFIED_RE.match(s):
            why = f"store commit '{_short(s)}' passed its own verification (VERIFIED-OK)"
            return {"status": "VERIFIED", "reason": why + (" (past-members commits on top)" if carried else ""),
                    "head_subject": head}
        m = STORE_FAILED_RE.match(s)
        if m:
            return {"status": "NOT_VERIFIED", "head_subject": head,
                    "reason": f"market-data store failed its own verification (VERIFY-FAILED exit {m.group(1)})"}
        m = STORE_PASS_RE.match(s)
        if m:
            return {"status": "NOT_VERIFIED", "head_subject": head,
                    "reason": f"market-data store was pushed after pass {m.group(1)} and never verified (the run "
                              "stopped or is still running)"}
        m = PAST_MEMBERS_RE.match(s)
        if m:
            if m.group(1) != MARKER:
                return {"status": "NOT_VERIFIED", "head_subject": head,
                        "reason": "past-members commit on top of a store that was not verified (parent-not-verified)"}
            carried = True
            continue
        return {"status": "NOT_VERIFIED", "head_subject": head,
                "reason": f"unknown market-data commit subject '{_short(s)}' (fail closed)" if s
                else "market-data commit subject is empty (fail closed)"}
    if carried:
        return {"status": "VERIFIED", "head_subject": head,
                "reason": "past-members commit carries its parent's VERIFIED-OK tag (live store files unchanged)"}
    return {"status": "NOT_VERIFIED", "head_subject": head, "reason": "market-data log not readable (no commit)"}


def read_log(repo, depth: int = 20) -> tuple[str, list[str]]:
    """(head sha short, subjects newest first) of a checkout; ("", []) when it is missing or not a git repo."""
    p = Path(repo) if repo else None
    if p is None or not p.is_dir():
        return "", []
    try:
        out = subprocess.run(["git", "-C", str(p), "log", f"-{depth}", "--format=%h%x09%s"], capture_output=True,
                             text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "", []
    if out.returncode != 0:
        return "", []
    rows = [ln.split("\t", 1) for ln in out.stdout.splitlines() if "\t" in ln]
    return (rows[0][0] if rows else ""), [r[1] for r in rows]


def decide(head_repo, prev_repo=None, also=None) -> dict:
    """decide_first() for market-data; also = a checkout of market-data-all (Batch 5, only with the list of all companies). When that
    one did not pass its own check, ranks over all companies cannot be trusted: NOT_VERIFIED, no new buys. It has no copy of the day
    before: a run that breaks off pushes nothing, and older prices would give no new buys anyway (STORE_INCOMPLETE)."""
    res = decide_first(head_repo, prev_repo)
    if also is None or res["state"] == "NOT_VERIFIED":
        return res
    sha, subs = read_log(also)
    v = verify_subjects(subs)
    if v["status"] == "VERIFIED":
        return res
    why = v["reason"].replace("market-data store", "store of the companies outside the Nifty 500")
    return {**res, "state": "NOT_VERIFIED", "head_subject": v["head_subject"], "reason": why,
            "message": f"market-data-all {sha or '(none)'} '{_short(v['head_subject']) or 'not readable'}' is NOT verified ({why}): "
                       "no new buys (STORE_NOT_VERIFIED)"}


def decide_first(head_repo, prev_repo=None) -> dict:
    """-> {"state", "use": head|prev, "verified" (bool: the head), "head_sha", "head_subject", "used_sha",
    "used_subject", "reason", "message"}. A verified head is used; else a verified market-data-prev; else the head
    is kept and the state is NOT_VERIFIED (the engine then sets no_new_buys STORE_NOT_VERIFIED)."""
    hsha, hsubs = read_log(head_repo)
    h = verify_subjects(hsubs)
    hsub = h["head_subject"]
    base = {"verified": h["status"] == "VERIFIED", "head_sha": hsha, "head_subject": hsub}
    if h["status"] == "VERIFIED":
        return {**base, "state": "VERIFIED", "use": "head", "used_sha": hsha, "used_subject": hsub,
                "reason": h["reason"], "message": f"market-data head {hsha} is verified: {h['reason']}"}
    head_txt = f"market-data head {hsha or '(none)'} '{_short(hsub) or 'not readable'}'"
    psha, psubs = read_log(prev_repo) if prev_repo else ("", [])
    p = verify_subjects(psubs) if psubs else None
    if p and p["status"] == "VERIFIED":
        return {**base, "state": "FALLBACK_PREV", "use": "prev", "used_sha": psha, "used_subject": p["head_subject"],
                "reason": h["reason"],
                "message": f"{head_txt} is NOT verified ({h['reason']}); using the last verified store market-data-prev "
                           f"{psha} '{_short(p['head_subject'])}' (G272)"}
    prev_txt = ("market-data-prev not available" if not psubs else
                f"market-data-prev {psha} '{_short(p['head_subject'])}' is not verified either ({p['reason']})")
    return {**base, "state": "NOT_VERIFIED", "use": "head", "used_sha": hsha, "used_subject": hsub,
            "reason": h["reason"],
            "message": f"{head_txt} is NOT verified ({h['reason']}) and {prev_txt}: the head is kept, no new buys "
                       "(STORE_NOT_VERIFIED, G272)"}


def load_check(path) -> dict:
    """The engine's reading of the decide --out file (run_daily.py --store-check). Missing / unreadable / unknown
    state -> NOT_VERIFIED (fail closed: the workflow asked for a check that cannot be read)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("state") not in STATES:
            raise ValueError(f"state {doc.get('state') if isinstance(doc, dict) else None!r} not one of {STATES}")
    except (OSError, ValueError) as e:
        return {"state": "NOT_VERIFIED", "use": "head", "head_sha": "", "head_subject": "", "used_sha": "",
                "used_subject": "", "reason": f"store check file not readable ({type(e).__name__}: {_short(e, 160)})"}
    return {k: (str(doc.get(k)) if doc.get(k) is not None else "") for k in
            ("state", "use", "head_sha", "head_subject", "used_sha", "used_subject", "reason")}


def engine_view(check: dict | None) -> dict | None:
    """-> None (no check asked: dry runs, tests) or {"state", "no_new_buys" (bool), "note" ({code,
    text} or None), "source" (pipeline_status.sources.market_data_verify)} for engine/decision/pipeline.py."""
    if not check:
        return None
    st = check.get("state") if check.get("state") in STATES else "NOT_VERIFIED"
    head = _short(public_subject(check.get("head_subject")) or "not readable", 100)
    used = _short(public_subject(check.get("used_subject")), 100)
    why = _short(public_subject(check.get("reason")) or "no reason given", 140)
    src = {"status": {"VERIFIED": "ok", "FALLBACK_PREV": "stale"}.get(st, "failed"), "state": st,
           "rejected_head": None if st == "VERIFIED" else public_subject(check.get("head_subject"))[:200],
           "used": public_subject(check.get("used_subject"))[:200], "error": None if st == "VERIFIED" else why}
    if st == "VERIFIED":
        return {"state": st, "no_new_buys": False, "note": None, "source": src}
    if st == "FALLBACK_PREV":
        text = (f"The newest market-data store '{head}' did not pass its own check ({why}). This list uses the last "
                f"verified store '{used}' instead, so its prices may be a session older.")
        return {"state": st, "no_new_buys": False, "note": {"code": "STORE_FALLBACK_PREV", "text": text[:400]},
                "source": src}
    text = (f"No verified market-data store: the newest store '{head}' did not pass its own check ({why}) and no "
            f"verified copy was available. No new buys today; sell rules still apply.")
    return {"state": st, "no_new_buys": True, "note": {"code": "STORE_NOT_VERIFIED", "text": text[:400]},
            "source": src}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decide")
    d.add_argument("--head", required=True, help="market-data checkout")
    d.add_argument("--prev", help="market-data-prev checkout (optional)")
    d.add_argument("--also", help="market-data-all checkout (only when the list of all companies is in use)")
    d.add_argument("--out", help="write the decision as JSON here (engine/run_daily.py --store-check)")
    a = ap.parse_args(argv)
    res = decide(a.head, a.prev, a.also)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({k: v for k, v in res.items() if k != "verified"}, indent=1) + "\n",
                               encoding="utf-8")
    for k in ("verified", "use", "state", "head_sha", "head_subject", "used_sha", "used_subject", "reason", "message"):
        v = res[k]
        print(f"{'head' if k == 'head_subject' else 'used' if k == 'used_subject' else k}="
              + (("true" if v else "false") if isinstance(v, bool) else " ".join(str(v).split())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
