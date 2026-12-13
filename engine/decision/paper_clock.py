"""Batch B4, step L.1: the forward paper clock (D39 test 2; PROJECT_MASTER section 10.18 B4-3..B4-6).

From its start session the clock marks, for every NSE session up to the run's data date:
  * the MODEL paper ledger's value (rules.nav on the ledger replayed up to that session; pre-tax, after costs);
  * the official niftyindices TRI levels of NIFTY 50, NIFTY200 Momentum 30 and NIFTY200 Quality 30, read from
    the committed files in engine/config/benchmarks/ through manifest.json (sha256 checked; after the manifest's
    review_by the files are not used, rule O-8);
  * the 50/50 blend of the two factor TRIs (backtest.blend_curve, rule B2-4);
  * the index-fund tax shadow of each TRI (backtest.index_fund_shadow, rule 6A-8; NOT_COMPUTED while the
    costs_tax.json inputs are null);
  * the 12- and 24-month marks of D39 test 2 (due date, then the returns at the first session on or after it).

Rules: a level the files do not hold, or a model value that cannot be worked out, is MISSING - never interpolated,
never carried forward, never typed. The start is recorded once (paper_clock.json on branch paper-ledger, by the
first persisted run whose data date is on or after config start_not_before) and never moved. Every mark is
recomputed from the ledger and the files at each run, so a later refresh of the TRI files fills earlier MISSING
marks with the official levels. Research variants: none (config research_variants; 6E is after launch).

latest.json gets only `performance.paper_clock`: returns since the start in percent, statuses and the mark dates;
no index level and no rupee value (the levels stay on the private data branch).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
CONFIG = ENGINE / "config" / "paper_clock.json"
FILE = "paper_clock.json"
SCHEMA = "paper-clock-1"
BLEND_KEY = "BLEND 50/50 MOMENTUM 30 + QUALITY 30 TRI"
MOM_KEY, QUAL_KEY, N50_KEY = "NIFTY200 MOMENTUM 30 TRI", "NIFTY200 QUALITY 30 TRI", "NIFTY 50 TRI"
MODEL_KEY = "MODEL PAPER LEDGER"


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def add_months(d: dt.date, months: int) -> dt.date:
    """Same day number `months` later; a day the month lacks becomes that month's last day (29 Feb -> 28 Feb)."""
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    first_next = dt.date(y + (m == 11), (m + 1) % 12 + 1, 1)
    return min(dt.date(y, m + 1, min(d.day, 28)) + dt.timedelta(days=max(d.day - 28, 0)),
               first_next - dt.timedelta(days=1))


def load_levels(bench_dir, lines: dict, asof: str | None = None) -> tuple[dict, dict]:
    """{line key: {date: level}} from the committed niftyindices TRI files, and {line key: status note}.
    A file that is missing, does not match its manifest sha256, or whose manifest review_by has passed (O-8) gives
    no levels for that line (its marks are MISSING with the reason)."""
    levels = {k: {} for k in lines}
    notes = {k: None for k in lines}
    if bench_dir is None:
        return levels, {k: "no benchmarks folder given" for k in lines}
    folder = Path(bench_dir)
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return levels, {k: "engine/config/benchmarks/manifest.json not readable" for k in lines}
    rb = man.get("review_by")
    files = man.get("files") if isinstance(man.get("files"), dict) else {}
    for key, spec in lines.items():
        want = str(spec.get("manifest_index_name", "")).upper()
        name, e = next(((n, f) for n, f in sorted(files.items()) if isinstance(f, dict)
                        and str(f.get("index_name", "")).upper() == want
                        and "total return" in str(f.get("kind", "")).lower()), (None, None))
        if name is None:
            notes[key] = f"the manifest lists no total-return file for {want}"
            continue
        if asof and rb and str(asof) > str(rb):
            notes[key] = f"benchmark files out of date since {rb} (manifest review_by): not used"
            continue
        path = folder / name
        try:
            data = path.read_bytes()
        except OSError:
            notes[key] = f"{name} named in the manifest but not found"
            continue
        if hashlib.sha256(data).hexdigest() != e.get("sha256"):
            notes[key] = f"{name} does not match the sha256 in its manifest: not used"
            continue
        for ln in data.decode("utf-8").splitlines()[1:]:
            parts = ln.strip().split(",")
            if len(parts) >= 2:
                try:
                    v = float(parts[1])
                except ValueError:
                    continue
                if v > 0:
                    levels[key][parts[0]] = v
        notes[key] = f"{name} ({e.get('source_url') or man.get('source') or 'niftyindices.com'}); last date " \
                     f"{max(levels[key]) if levels[key] else 'none'}"
    return levels, notes


def default_nav_at(events: list[dict], ps, start_value: float):
    """nav_at(date) -> MODEL value in rupees on that close (ledger replayed with the fills dated up to it), or None.
    AUD-B-06 (Audit B, 12 Dec 2026): None (MISSING) also when any position held has no close ON that date -
    rules.nav would carry its last close forward, and the clock would show a value nobody priced.
    G126 (B2-3): a holding across an unadjusted demerger is valued by rules.nav at its last pre-ex close
    (ESTIMATED_DEMERGER, inside the total), so the false fall of the unadjusted series never lowers the D39 marks."""
    from decision import ledger as led, rules

    def nav_at(d: str):
        state = led.replay([e for e in events if e.get("event") != "FILL" or str(e.get("date") or "") <= d],
                           start_value)
        total, marks = rules.nav(state, ps, d)
        if total is not None and any(m is not None and not m.get("fresh") for m in marks.values()):
            return None
        return total
    return nav_at


def read_start(ledger_dir) -> dict | None:
    if ledger_dir is None:
        return None
    p = Path(ledger_dir) / FILE
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("start_session") else None


def _ret(a, b):
    return round(100.0 * (b / a - 1.0), 4) if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a > 0 \
        else None


def build(*, ledger_dir, calendar: list, asof: str, persist: bool, costs: dict | None, bench_dir,
          nav_at=None, events=None, ps=None, start_value: float | None = None, config: dict | None = None,
          levels: dict | None = None, level_notes: dict | None = None, now: dt.datetime | None = None) -> dict:
    """-> {"side": paper_clock.json content to write on paper-ledger (None = write nothing), "public": the
    latest.json performance.paper_clock block}. nav_at / levels can be given (tests); otherwise they come from the
    ledger events + price store and the committed TRI files."""
    cfg = config or load_config()
    lines = cfg["lines"]
    rec = read_start(ledger_dir)
    start, recorded = (rec or {}).get("start_session"), (rec or {}).get("start_recorded_ist")
    not_before = cfg["start_not_before"]
    base = {"schema": SCHEMA, "status": "NOT_STARTED", "start_session": start, "asof": asof,
            "start_rule": cfg["start_rule"], "research_variants": list(cfg.get("research_variants") or []),
            "research_variants_note": cfg.get("research_variants_note")}
    if not start:
        if persist and asof >= not_before:
            start = asof
            recorded = (now or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))).isoformat(
                timespec="seconds")
        else:
            base["reason"] = (f"The paper clock starts with the first persisted run on a close on or after "
                              f"{not_before} (the first session after the batch B4 merge); not started yet.")
            return {"side": None, "public": base}
    if asof < start:
        base.update(status="NOT_STARTED", reason=f"data date {asof} is before the clock's start {start}")
        return {"side": None, "public": base}
    if levels is None:
        levels, level_notes = load_levels(bench_dir, lines, asof)
    level_notes = level_notes or {}
    if nav_at is None:
        nav_at = default_nav_at(events or [], ps, float(start_value or 0)) if ps is not None else (lambda d: None)
    days = [d for d in calendar if start <= d <= asof]
    if not days or days[0] != start:
        days = [start] + [d for d in days if d != start]
    sessions = []
    for d in days:
        row = {"date": d, "model_nav_inr": None, "levels": {}}
        try:
            v = nav_at(d)
            row["model_nav_inr"] = round(v, 2) if isinstance(v, (int, float)) else None
        except Exception:                        # a valuation failure is MISSING, never a crash
            row["model_nav_inr"] = None
        for k in lines:
            row["levels"][k] = levels.get(k, {}).get(d)
        sessions.append(row)

    from backtest import blend_curve, index_fund_shadow   # one rule for the blend (B2-4) and the shadow (6A-8)
    first, last = sessions[0], sessions[-1]

    def line_curve(k, upto=None):
        return [[s["date"], s["levels"][k]] for s in sessions
                if s["levels"].get(k) is not None and (upto is None or s["date"] <= upto)]

    def returns_at(day: str) -> list[dict]:
        row = next((s for s in sessions if s["date"] == day), None)
        out = []
        m0, m1 = first["model_nav_inr"], row["model_nav_inr"] if row else None
        out.append({"key": MODEL_KEY, "label": "Model paper ledger (pre-tax, after costs)", "glossary": "paper_clock",
                    "return_since_start_pct": _ret(m0, m1),
                    "status": "ok" if _ret(m0, m1) is not None else "MISSING",
                    "reason": None if _ret(m0, m1) is not None else
                    "model value not worked out on the start or this session (a position could not be valued)"})
        for k, spec in lines.items():
            a, b = first["levels"].get(k), (row or {}).get("levels", {}).get(k)
            r = _ret(a, b)
            out.append({"key": k, "label": spec.get("label", k), "glossary": spec.get("glossary"),
                        "return_since_start_pct": r, "status": "ok" if r is not None else "MISSING",
                        "reason": None if r is not None else
                        f"official level missing on {'the start ' + start if a is None else day}: "
                        + (level_notes.get(k) or "not in the committed file")})
        mom, qual = line_curve(MOM_KEY, day), line_curve(QUAL_KEY, day)
        ok = bool(mom and qual and mom[0][0] == start and qual[0][0] == start and mom[-1][0] == day
                  and qual[-1][0] == day)
        r = None
        if ok and day == start:
            r = 0.0
        elif ok:
            bc = blend_curve(mom, qual, start_value=100.0)
            r = _ret(bc[0][1], bc[-1][1]) if len(bc) >= 2 and bc[-1][0] == day else None
        out.append({"key": BLEND_KEY, "label": "50/50 blend Momentum 30 + Quality 30 TRI", "glossary": "blend_50_50_tri",
                    "return_since_start_pct": r, "status": "ok" if r is not None else "MISSING",
                    "reason": None if r is not None else "needs both factor TRI levels on the start and this session"})
        for k, spec in lines.items():
            curve = line_curve(k, day)
            sh = index_fund_shadow(curve, index_key=k, costs=costs, start_value=100.0) \
                if curve and curve[0][0] == start and curve[-1][0] == day else \
                {"status": "MISSING", "reason": "official TRI level missing on the start or this session"}
            ok_sh = sh.get("status") == "ok"
            r = round(100.0 * (sh["end_value_after_tax"] / 100.0 - 1.0), 4) if ok_sh else None
            out.append({"key": "SHADOW " + k, "label": f"Index-fund tax shadow of {spec.get('label', k)} "
                                                       "(after fund costs and investor tax on redeeming)",
                        "glossary": "index_fund_shadow", "return_since_start_pct": r,
                        "status": "ok" if ok_sh else sh.get("status") or "MISSING",
                        "reason": None if ok_sh else sh.get("reason")})
        return out

    marks = []
    for months in cfg.get("marks_months", [12, 24]):
        due = add_months(dt.date.fromisoformat(start), int(months)).isoformat()
        hit = next((s["date"] for s in sessions if s["date"] >= due), None)
        mk = {"months": int(months), "due_on_or_after": due, "session": hit,
              "state": "REACHED" if hit else "NOT_REACHED"}
        if hit:
            mk["lines"] = returns_at(hit)
            mk["test2"] = {"status": "NOT_COMPUTED",
                           "reason": "D39 test 2 needs the model after simulated investor tax (+1.5%/yr over the "
                                     "index-fund shadow and ahead in 5 of 8 quarters); the model's after-tax value "
                                     "is not built yet (open item B4-6, due before the 12-month mark)"}
        marks.append(mk)

    public = dict(base, status="RUNNING", start_session=start, sessions=len(sessions), last_session=last["date"],
                  lines=returns_at(last["date"]), marks=marks,
                  reason=None,
                  note="Returns since the start session. The model line is pre-tax after costs; index lines are "
                       "total-return levels from niftyindices.com files committed in the repo; a missing level is "
                       "MISSING, never filled in. No index level or rupee value is published here.")
    side = None
    if persist:
        side = {"schema": SCHEMA, "start_session": start, "start_recorded_ist": recorded,
                "start_rule": cfg["start_rule"], "research_variants": base["research_variants"],
                "lines": {k: {"label": v.get("label"), "manifest_index_name": v.get("manifest_index_name"),
                              "source": level_notes.get(k)} for k, v in lines.items()},
                "sessions": sessions, "marks": marks,
                "note": "MODEL paper ledger only (never Sir's holdings). Recomputed from the ledger and the "
                        "committed TRI files at every persisted run; the start is never moved."}
    return {"side": side, "public": public}
