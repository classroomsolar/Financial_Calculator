"""G182 (DH-4; register D120 (2), D121): the one-time constituents check of engine/config/sector_index_map.json.

For each mapped industry (and each bank sub-class of bank_sub_map) it downloads the mapped NSE sectoral index's
constituent CSV from niftyindices.com and works out, over the industry's Nifty 500 stocks (the engine's universe file,
engine/config/universe/nifty500.csv - the same `sector` / `basic_industry` columns the live tag reads):
  share   = the industry's Nifty 500 stocks that ARE in the mapped index / all of the industry's Nifty 500 stocks
  purity  = the index's Nifty 500 constituents that are in the industry / the index's Nifty 500 constituents
A share under one half prints "-> PROXY candidate". It NEVER edits the map: the lead reads the record and makes a
reviewed map change (CLAUDE.md rule 8; D120 (2)).

Source rules (CLAUDE.md rule 3; AD10): niftyindices.com lists only, fetched with the repo's own fetcher
(universe/constituents.get_bytes: plain GET, honest User-Agent) and checked with its parser (the exact 5-column header).
niftyindices.com is blocked from the build sandbox and reachable from GitHub runners, so this runs only from
.github/workflows/probe_sources.yml (manual dispatch with sector_map_check = true; never on a schedule).
URLs: an index whose constituent CSV is already in engine/config/universe/sources.json (read from the index's own
niftyindices page on 7 Dec 2026) uses that URL; the 7 indices of G246 use the link read from their own niftyindices
page on 17 Dec 2026 (PAGE_READ; if it fails on the runner, the page is read once for its current link); every other
one uses the same file-name pattern
(https://www.niftyindices.com/IndexConstituent/ind_nifty<name>list.csv) and is marked "derived - to verify on the
runner": a 404 or an HTML page is recorded as URL_NOT_FOUND with the derived URL, never guessed further.

CLI: python engine/research/sector_map_check.py [--out sector_map_check.json] [--universe ...] [--map ...]
Stdlib only. Exit code 0 even when an index cannot be read (it is a probe; the record says which).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from decision import sector_trend  # noqa: E402

SOURCES_FILE = ENGINE / "config" / "universe" / "sources.json"
BASE = "https://www.niftyindices.com/IndexConstituent/"
PROXY_SHARE = 0.5          # G182 (D120 (2)): a share under one half -> PROXY candidate (registered before use)


def derived_url(index: str) -> str:
    """The repo's niftyindices file-name pattern (ind_nifty500list.csv, ind_niftybanklist.csv, ind_niftypharmalist.csv):
    'Nifty Oil & Gas' -> ind_niftyoilgaslist.csv; the word 'Index' is dropped. To verify on the runner."""
    name = re.sub(r"\bindex\b", "", index.lower())
    return BASE + "ind_" + re.sub(r"[^a-z0-9]", "", name) + "list.csv"


def known_urls(path=None) -> dict:
    """{lowercased index name: url} for the constituent files already listed in engine/config/universe/sources.json
    (their page_url names the index: .../nifty-psu-bank -> 'nifty psu bank')."""
    try:
        src = json.loads(Path(path or SOURCES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for v in (src.get("lists") or {}).values():
        page, url = str(v.get("page_url") or ""), v.get("url")
        if url and page:
            out[page.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").strip().lower()] = url
    return out


ALIASES: dict = {}       # map name -> sources.json page name, when they differ (none known on 17 Dec 2026)

# G246 (17 Dec 2026): the 7 indices whose derived file name was not found on the runner (run 50113036651). Their
# constituent links were read from each index's own niftyindices page (the "Index Constituent" link under Downloads)
# on 17 Dec 2026; the names do not follow the old pattern (mixed case, '_list'). The runner checks each with the
# 5-column parser; if one has moved again, the page is read once on the runner for its current link (page_link).
PAGE_SECTORAL = "https://www.niftyindices.com/indices/equity/sectoral-indices/"
PAGE_READ: dict = {
    "nifty capital goods": ("nifty-capital-goods", "ind_niftyCapitalGoods_list.csv"),
    "nifty chemicals": ("nifty-chemicals", "ind_niftyChemicals_list.csv"),
    "nifty construction": ("nifty-construction", "ind_niftyConstruction_list.csv"),
    "nifty consumer services": ("nifty-consumer-services", "ind_niftyConsumerServices_list.csv"),
    "nifty financial services": ("nifty-financial-services", "ind_niftyfinancelist.csv"),
    "nifty power": ("nifty-power", "ind_niftyPower_list.csv"),
    "nifty telecommunications": ("nifty-telecommunications", "ind_niftyTelecommunications_list.csv"),
}
PAGE_READ_ON = "2026-12-17"
LINK_RE = re.compile(r"""https?://(?:www\.)?niftyindices\.com/IndexConstituent/[A-Za-z0-9_\-]+\.csv""", re.I)


def page_url(index: str) -> str | None:
    hit = PAGE_READ.get(index.lower())
    return PAGE_SECTORAL + hit[0] if hit else None


def url_for(index: str, known: dict) -> tuple[str, str]:
    """-> (url, basis) for one mapped index name."""
    k = ALIASES.get(index.lower(), index.lower())
    if k in known:
        return known[k], "engine/config/universe/sources.json (read from the index's niftyindices page, 7 Dec 2026)"
    if k in PAGE_READ:
        return (BASE + PAGE_READ[k][1], f"read from the index's niftyindices page ({page_url(index)}, 'Index "
                f"Constituent' link) on {PAGE_READ_ON} - checked on the runner")
    return derived_url(index), "derived from the repo's niftyindices file-name pattern - to verify on the runner"


def page_link(page: bytes) -> str | None:
    """The first constituent-CSV link on an index page (G246: the runner reads the page when the listed link fails)."""
    m = LINK_RE.search(page.decode("utf-8", "replace"))
    return m.group(0).replace("http://", "https://") if m else None


def universe_rows(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [{"symbol": (r.get("symbol") or "").strip().upper(), "sector": (r.get("sector") or "").strip(),
                 "basic_industry": (r.get("basic_industry") or "").strip() or None,
                 "bank": (r.get("financial_type") or "").strip() == "bank" or (r.get("industry") or "").strip() == "Banks"}
                for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]


def groups(m: dict, rows: list[dict]) -> list[dict]:
    """The groups the live tag reads: every mapped industry (banks with a sub-class leave Financial Services for their
    bank index, as sector_trend.build does) and each bank sub-class of bank_sub_map."""
    out = []
    bm = m.get("bank_sub_map")
    bank_sec = bm.get("sector") if isinstance(bm, dict) else None
    sub_rows = (bm or {}).get("rows") or {}
    for sector, row in sorted((m.get("map") or {}).items()):
        if not (row or {}).get("index"):
            continue
        mem = [r["symbol"] for r in rows if r["sector"] == sector
               and not (bm and sector == bank_sec and r["bank"] and r["basic_industry"])]
        out.append({"group": sector, "index": row["index"], "members": sorted(mem)})
    if isinstance(bm, dict):
        banks = [r for r in rows if r["sector"] == bank_sec and r["bank"] and r["basic_industry"]]
        for sub in sorted(sub_rows):
            mem = [r["symbol"] for r in banks if r["basic_industry"] == sub]
            out.append({"group": f"{bank_sec} / {sub}", "index": sub_rows[sub]["index"], "members": sorted(mem)})
        # any other bank sub-class -> other_bank (Nifty Bank); listed even when no stock has one today (DH-3b, G181)
        mem = [r["symbol"] for r in banks if r["basic_industry"] not in sub_rows]
        out.append({"group": f"{bank_sec} / other bank sub-class", "index": bm["other_bank"]["index"],
                    "members": sorted(mem)})
    return out


def check(m: dict, rows: list[dict], fetch, known: dict | None = None, *, today: str | None = None) -> dict:
    """fetch(url) -> (http status, bytes). -> the record {checked_on, rule, indices {name: {...}}, groups [...]}."""
    from universe import constituents
    known = known if known is not None else known_urls()
    universe = {r["symbol"] for r in rows}
    gs = groups(m, rows)
    idx: dict = {}
    for name in sorted({g["index"] for g in gs}):
        url, basis = url_for(name, known)
        rec = {"url": url, "url_basis": basis}
        try:
            try:
                code, data = fetch(url)
                parsed = constituents.parse(data)
            except Exception as first:  # noqa: BLE001 - G246: one look at the index page for its current link
                page = page_url(name)
                if not page:
                    raise
                try:
                    link = page_link(fetch(page)[1])
                except Exception:  # noqa: BLE001 - the page did not answer: the record keeps the first error
                    link = None
                if not link or link == url:
                    raise first
                code, data = fetch(link)
                parsed = constituents.parse(data)
                rec.update(url=link, url_basis=f"read on the runner from {page} (the listed link failed: "
                                                f"{type(first).__name__}: {str(first)[:120]})")
            syms = sorted({p["symbol"] for p in parsed})
            rec.update(status="ok", http=code, constituents=len(syms),
                       in_nifty500=sorted(s for s in syms if s in universe), sha256=constituents.sha256(data))
        except Exception as e:  # noqa: BLE001 - a probe records the failure and goes on
            txt = f"{type(e).__name__}: {str(e)[:160]}"
            nf = "404" in txt or "HTML page" in txt
            rec.update(status="URL_NOT_FOUND" if nf else "FAILED", error=txt)
        idx[name] = rec
    out_groups = []
    for g in gs:
        r = idx[g["index"]]
        row = {"group": g["group"], "index": g["index"], "nifty500_members": len(g["members"])}
        if r["status"] != "ok":
            row.update(status=r["status"], note="index constituents not read - nothing concluded")
        else:
            inside = sorted(set(g["members"]) & set(r["in_nifty500"]))
            share = round(len(inside) / len(g["members"]), 4) if g["members"] else None
            purity = round(len(inside) / len(r["in_nifty500"]), 4) if r["in_nifty500"] else None
            row.update(status="ok", in_index=len(inside), share=share, purity=purity,
                       not_in_index=sorted(set(g["members"]) - set(r["in_nifty500"])),
                       index_members_from_other_groups=sorted(set(r["in_nifty500"]) - set(g["members"])),
                       verdict=("-> PROXY candidate" if share is not None and share < PROXY_SHARE else
                                "keep the index" if share is not None else "no Nifty 500 member in the group"))
        out_groups.append(row)
    return {"schema": "sector-map-check-1.0", "checked_on": today or dt.datetime.now(
                dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat(),      # audit #2 B13: the IST day
            "rule": f"share = the group's Nifty 500 stocks inside the mapped index / the group's Nifty 500 stocks; under "
                    f"{PROXY_SHARE:g} -> PROXY candidate. purity = the index's Nifty 500 constituents in the group / the "
                    "index's Nifty 500 constituents. The map is NOT edited here: the lead makes a reviewed change (G182).",
            "map_schema": m.get("schema"), "indices": idx, "groups": out_groups,
            "proxy_candidates": [g["group"] for g in out_groups if g.get("verdict") == "-> PROXY candidate"],
            "not_read": sorted(n for n, r in idx.items() if r["status"] != "ok")}


def lines(rec: dict) -> list[str]:
    out = [f"SECTOR_MAP_CHECK {rec['checked_on']} | {rec['rule']}"]
    for g in rec["groups"]:
        if g["status"] != "ok":
            u = rec["indices"][g["index"]]
            out.append(f"SECTOR_MAP_CHECK | {g['group']} -> {g['index']} | {g['status']} | {u.get('url')} | "
                       f"{u.get('error', '')}")
        else:
            out.append(f"SECTOR_MAP_CHECK | {g['group']} -> {g['index']} | share {g['in_index']}/{g['nifty500_members']}"
                       f" = {g['share']} | purity {g['purity']} | {g['verdict']}")
    out.append(f"SECTOR_MAP_CHECK | PROXY candidates: {', '.join(rec['proxy_candidates']) or 'none'} | not read: "
               f"{', '.join(rec['not_read']) or 'none'}")
    return out


def main(argv=None) -> int:
    from universe import constituents
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="sector_map_check.json")
    ap.add_argument("--universe", default=str(ENGINE / "config" / "universe" / "nifty500.csv"))
    ap.add_argument("--map", default=str(sector_trend.MAP_FILE))
    a = ap.parse_args(argv)
    rec = check(sector_trend.load_map(a.map), universe_rows(a.universe), lambda u: constituents.get_bytes(u, retries=1))
    Path(a.out).write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n".join(lines(rec)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
