"""Read the enabled official red-flag sources (+ optional newspaper facts) and write a red_flags.json.

  python engine/redflags/run.py                                   # live sources -> engine/data/red_flags_candidate.json
  python engine/redflags/run.py --newspaper-facts facts.json      # add the Step 2B reader's red flags
  python engine/redflags/run.py --out /tmp/red_flags.json --now 2026-12-08T07:30:00+05:30

Until Step 3 this never writes engine/inputs/red_flags.json (the daily job's input): Step 3 wires it in.
Exit codes: 0 written | 2 refused (output path inside engine/inputs/) | 4 bad input file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
REPO = ENGINE.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from redflags import company_map, output, rules, sources  # noqa: E402
from redflags.sources import IST  # noqa: E402

CONFIG = ENGINE / "config" / "redflag_sources.json"


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_universe(cfg: dict, override=None):
    path = Path(override) if override else REPO / cfg.get("universe_csv", "")
    uni = company_map.Universe.load(path)
    info = {"file": str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path),
            "status": "ok" if uni is not None else "missing", "symbols": len(uni) if uni is not None else 0}
    if uni is None:
        info["note"] = "universe file not found (Step 2A): every item stays unresolved, nothing can veto"
    return uni, info


def build(cfg: dict, *, now: dt.datetime, official_items: list[dict], source_status: dict,
          newspaper_facts: list[dict], universe, universe_info: dict, synthetic: bool = False) -> dict:
    def resolve(**kw):
        return company_map.resolve(universe, **kw)
    result = rules.evaluate(official_items, newspaper_facts, resolve, now=now,
                            lookback_days=float(cfg.get("lookback_days", 30)),
                            future_hours=float(cfg.get("future_tolerance_hours", 2)))
    return output.build_document(result, now=now, cfg=cfg, source_status=source_status,
                                 universe_info=universe_info, synthetic=synthetic)


def main(argv=None, http=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ENGINE / "data" / "red_flags_candidate.json"))
    ap.add_argument("--newspaper-facts", help="JSON list (or {'red_flags': [...]}) of Step 2B red-flag facts")
    ap.add_argument("--universe", help="override the universe CSV path")
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--now", help="ISO time with offset (default: now in IST)")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if (ENGINE / "inputs") in out.parents:
        print("REFUSED: engine/inputs/ is the daily job's input; Step 3 wires red flags in.", file=sys.stderr)
        return 2
    now = dt.datetime.fromisoformat(a.now).astimezone(IST) if a.now else dt.datetime.now(IST)
    cfg = load_config(a.config)
    facts = []
    if a.newspaper_facts:
        try:
            raw = json.loads(Path(a.newspaper_facts).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"bad newspaper facts file: {e}", file=sys.stderr)
            return 4
        facts = raw.get("red_flags", []) if isinstance(raw, dict) else raw
    universe, uinfo = load_universe(cfg, a.universe)
    items, status = sources.read_all(cfg, http=http)
    doc = build(cfg, now=now, official_items=items, source_status=status, newspaper_facts=facts,
                universe=universe, universe_info=uinfo)
    output.write(doc, out)
    c = doc["counts"]
    print(f"red flags: {c['items']} item(s) ({c['confirmed']} CONFIRMED, {c['suspected']} SUSPECTED), "
          f"{c['newspaper_only']} newspaper-only, {c['unresolved']} unresolved, {c['ignored']} ignored -> {out}")
    print("sources: " + ", ".join(f"{k}={v['status']}" for k, v in status.items()))
    print(f"universe: {uinfo['status']} ({uinfo['symbols']} symbols)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
