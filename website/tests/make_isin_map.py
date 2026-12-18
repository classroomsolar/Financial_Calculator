"""Builds website/data/isin_map.json: ISIN -> NSE symbol for the Nifty 500 universe (PF-2, G080).

Usage (from the repo root):  python website/tests/make_isin_map.py
The browser's broker-export import (wealth_core.js importBrokerHoldings) reads this public file to turn the ISIN
column of Jay's Groww export into the NSE symbol holdings.csv needs. Source: engine/config/universe/nifty500.csv
(niftyindices.com ind_nifty500list.csv columns Symbol and ISIN Code, committed with its date). Public data only;
an ISIN outside this list is shown to Jay to fill in by hand - never matched by name.
engine/tests/test_website_v4.py checks that the committed file equals this script's output.
"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "engine" / "config" / "universe" / "nifty500.csv"
OUT = ROOT / "website" / "data" / "isin_map.json"
ISIN_RE = re.compile(r"^IN[A-Z0-9]{10}$")
SYMBOL_RE = re.compile(r"^[A-Z0-9&\-_.]{1,20}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def build() -> str:
    with SRC.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    m, dates = {}, set()
    for r in rows:
        isin, sym = (r.get("isin") or "").strip().upper(), (r.get("symbol") or "").strip().upper()
        if not ISIN_RE.match(isin) or not SYMBOL_RE.match(sym):
            raise SystemExit(f"bad row in {SRC.name}: {sym!r} {isin!r}")
        if m.get(isin, sym) != sym:
            raise SystemExit(f"ISIN {isin} has two symbols: {m[isin]} and {sym}")
        m[isin] = sym
        if DATE_RE.match((r.get("asof") or "").strip()):
            dates.add(r["asof"].strip())
    doc = {"schema": "isin-map-1",
           "source": "engine/config/universe/nifty500.csv (niftyindices.com ind_nifty500list.csv: Symbol, ISIN Code)",
           "asof": max(dates) if dates else None,
           "note": "Public list. Used only in the browser to read the ISIN column of a broker holdings export; an ISIN outside it is listed for you to fill in, never matched by name.",
           "count": len(m), "map": dict(sorted(m.items()))}
    return json.dumps(doc, indent=0, ensure_ascii=True) + "\n"


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
