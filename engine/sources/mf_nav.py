"""Mutual-fund NAVs: AMFI NAVAll.txt (primary), MFapi.in (fallback). Both tested from GitHub Actions.

AMFI NAVAll format (recorded 7 Dec 2026): semicolon-separated rows
  Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date
with category lines ("Open Ended Schemes(...)") and AMC-name lines between blocks. The older
6-column layout (without Plan;Option) is also accepted, because the header decides the columns.
NAV can be "N.A." -> stored as None (missing), never 0.

MFapi (recorded): /mf/{code}/latest -> {"meta": {..., "scheme_code": 120716, ...},
  "data": [{"date": "04-12-2026", "nav": "181.04740"}], "status": "SUCCESS"}.

Watch list (G071, G123; engine/config/mf_watchlist.csv): scheme_code,label,tracks,expect,plan,option. `expect` is the
phrase the source's scheme name must contain ("NIFTY200 Momentum 30 Index Fund"), `plan` / `option` the plan and
option ("Direct Plan", "Growth"); compared on lower-case letters and digits only, so "BANDHAN NIFTY200 MOMENTUM 30
INDEX FUND" and "UTI Nifty 200 Momentum 30 Index Fund" both match, "Mirae Asset Nifty200 Momentum 30 Plus 8-13yr G-Sec
75:25 Index Fund" does not. A code whose AMFI (or MFapi) name, plan or option does not match is NOT published - never
another fund's NAV - and is named in status["nav_mismatch"] with reason NAME_MISMATCH. MFapi is not asked then: the
code is wrong, not the source. A row without `expect` (the old two-column file, the dry run) is not checked.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path

from sources import net

AMFI_URLS = ("https://portal.amfiindia.com/spages/NAVAll.txt", "https://www.amfiindia.com/spages/NAVAll.txt")
MFAPI_BASE = "https://api.mfapi.in/mf/"


class NavError(Exception):
    pass


def _default_get(url: str) -> str:
    """AMFI NAVAll is plain text; MFapi replies must be JSON (a non-JSON 200 is retried, then HttpError)."""
    return net.request(url, expect_json=url.startswith(MFAPI_BASE))[2]


def _num(s):
    try:
        v = float(str(s).strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def _date_amfi(s):
    try:
        return dt.datetime.strptime(s.strip(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return None


def _date_mfapi(s):
    try:
        return dt.datetime.strptime(s.strip(), "%d-%m-%Y").date().isoformat()
    except ValueError:
        return None


def parse_navall(text: str) -> dict[str, dict]:
    """-> {scheme_code: {scheme_code, scheme_name, plan, option, isin_growth, isin_reinvestment,
    nav, nav_date, amc, category}}."""
    lines = [ln.rstrip("\r") for ln in text.replace("﻿", "").splitlines()]
    header = next((ln for ln in lines if ln.lower().startswith("scheme code;")), None)
    if header is None:
        raise NavError("AMFI file has no 'Scheme Code;' header")
    cols = [c.strip().lower() for c in header.split(";")]

    def idx(*names):
        for n in names:
            for i, c in enumerate(cols):
                if c.startswith(n):
                    return i
        return None

    i_code, i_isin1, i_isin2 = idx("scheme code"), idx("isin div payout"), idx("isin div reinvestment")
    i_name, i_plan, i_opt = idx("scheme name"), idx("plan"), idx("option")
    i_nav, i_date = idx("net asset value"), idx("date")
    if None in (i_code, i_name, i_nav, i_date):
        raise NavError(f"AMFI header missing required columns: {header}")
    out, category, amc = {}, None, None
    for ln in lines:
        s = ln.strip()
        if not s or s == header.strip():
            continue
        parts = s.split(";")
        if len(parts) < len(cols):
            if "Schemes(" in s or s.endswith(")") and "Scheme" in s:
                category = s
            else:
                amc = s
            continue
        code = parts[i_code].strip()
        if not code.isdigit():
            continue
        out[code] = {
            "scheme_code": code,
            "scheme_name": parts[i_name].strip(),
            "plan": parts[i_plan].strip() if i_plan is not None else None,
            "option": parts[i_opt].strip() if i_opt is not None else None,
            "isin_growth": (parts[i_isin1].strip() if i_isin1 is not None else "") or None,
            "isin_reinvestment": (parts[i_isin2].strip() if i_isin2 is not None else "") or None,
            "nav": _num(parts[i_nav]),
            "nav_date": _date_amfi(parts[i_date]),
            "amc": amc, "category": category,
        }
    if not out:
        raise NavError("AMFI file parsed but contains no scheme rows")
    return out


def parse_mfapi(text: str, code: str) -> tuple[list[dict], dict]:
    """-> ([{date, nav}] newest first, meta), validated against the requested code."""
    d = json.loads(text)
    if d.get("status") != "SUCCESS":
        raise NavError(f"MFapi {code}: status {d.get('status')}")
    meta = d.get("meta") or {}
    if str(meta.get("scheme_code")) != str(code):
        raise NavError(f"MFapi {code}: reply is for scheme {meta.get('scheme_code')}")
    rows = [{"date": _date_mfapi(r.get("date", "")), "nav": _num(r.get("nav"))} for r in d.get("data", [])]
    rows = [r for r in rows if r["date"]]
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows, meta


WATCH_COLUMNS = ("scheme_code", "label", "tracks", "expect", "plan", "option")


def norm(s) -> str:
    """Lower case, letters and digits only: the form every name check compares."""
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def load_watchlist(path) -> list[dict]:
    """engine/config/mf_watchlist.csv -> [{scheme_code, label, tracks, expect, plan, option}] (missing columns =
    None). A duplicate code or a row without scheme_code raises ValueError."""
    with open(Path(path), encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        if "scheme_code" not in (rd.fieldnames or []):
            raise ValueError(f"{path}: no scheme_code column")
        out, seen = [], set()
        for r in rd:
            code = (r.get("scheme_code") or "").strip()
            if not code:
                continue
            if not code.isdigit():
                raise ValueError(f"{path}: scheme code {code!r} is not a number")
            if code in seen:
                raise ValueError(f"{path}: scheme code {code} listed twice")
            seen.add(code)
            out.append({k: ((r.get(k) or "").strip() or None) for k in WATCH_COLUMNS} | {"scheme_code": code})
    return out


def name_check(src: dict, want: dict) -> tuple[bool, str | None]:
    """G123: does a source row {scheme_name, plan, option} match the watch-list row's expect / plan / option?
    -> (ok, why). MFapi gives one combined name ("... - Direct Plan - Growth"): plan and option are looked for in it."""
    if not want.get("expect"):
        return True, None
    name = src.get("scheme_name") or ""
    full = norm(" ".join(x for x in (name, src.get("plan"), src.get("option")) if x))
    exp = norm(want["expect"])
    if exp not in norm(name):
        return False, f"name {name!r} lacks {want['expect']!r}"
    for k in ("plan", "option"):
        w = want.get(k)
        if not w:
            continue
        key = norm(w.split()[0])                          # 'Direct Plan' -> 'direct', 'Growth' -> 'growth'
        got = norm(src.get(k)) if src.get(k) else full
        if key not in got:
            return False, f"{k} {src.get(k) or name!r} is not {w!r}"
        if k == "option" and "idcw" in got:
            return False, f"option {src.get(k) or name!r} is not {w!r}"
    return True, None


NAV_MAX_AGE_DAYS = 5   # a weekend plus a holiday; older -> stale (e.g. a merged or wound-up scheme)


def fetch_navs(codes: list, *, get=None, today: dt.date | None = None) -> tuple[list[dict], dict]:
    """Latest NAV for each public scheme code. -> (rows, pipeline_status entries).

    codes: scheme codes (str) or watch-list rows (load_watchlist; G071 / G123: name, plan and option checked, `tracks`
    copied onto the published row). get(url) -> text; defaults to sources.net. AMFI first; any code AMFI lacks (or
    all, if AMFI fails) is tried on MFapi. A code found nowhere is reported, never invented; a code whose name does
    not match is left out with NAME_MISMATCH. With `today`, every row carries stale=True/False and old NAVs are
    listed under status["nav_stale"].
    """
    get = get or _default_get
    want = {}
    for c in codes:
        w = dict(c) if isinstance(c, dict) else {"scheme_code": c}
        code = str(w.get("scheme_code") or "").strip()
        if code:
            want[code] = w | {"scheme_code": code}
    codes = list(want)
    status = {"amfi_nav": {"status": "disabled", "error": None}, "mfapi": {"status": "disabled", "error": None}}
    found, mismatch = {}, {}
    if codes:
        amfi = None
        ahead = {}

        def dated_ahead(day, c, source):             # audit 1 (P7-6): a NAV of a day that has not come is a mistake in the file: no NAV
            if today is None or not day or dt.date.fromisoformat(day) <= today:
                return False
            ahead.setdefault(c, f"{source} NAV dated {day}")
            return True
        for url in AMFI_URLS:
            try:
                amfi = parse_navall(get(url))
                status["amfi_nav"] = {"status": "ok", "error": None}
                break
            except Exception as e:
                status["amfi_nav"] = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
        for c in codes:
            row = (amfi or {}).get(c)
            if row:
                ok, why = name_check(row, want[c])
                if not ok:
                    mismatch[c] = f"AMFI {why}"
                    continue
            if row and row["nav"] is not None and row["nav_date"] and not dated_ahead(row["nav_date"], c, "AMFI"):
                found[c] = {"scheme_code": c, "scheme_name": " - ".join(x for x in (row["scheme_name"], row["plan"], row["option"]) if x),
                            "nav": row["nav"], "nav_date": row["nav_date"], "source": "amfi_navall"}
        missing = [c for c in codes if c not in found and c not in mismatch]
        if missing:
            errs = []
            for c in missing:
                try:
                    rows, meta = parse_mfapi(get(f"{MFAPI_BASE}{c}/latest"), c)
                    ok, why = name_check({"scheme_name": meta.get("scheme_name")}, want[c])
                    if not ok:
                        mismatch[c] = f"MFapi {why}"
                    elif rows and rows[0]["nav"] is not None and not dated_ahead(rows[0]["date"], c, "MFapi"):
                        found[c] = {"scheme_code": c, "scheme_name": meta.get("scheme_name"),
                                    "nav": rows[0]["nav"], "nav_date": rows[0]["date"], "source": "mfapi"}
                    else:
                        errs.append(f"{c}: no NAV" + (f" ({ahead[c]}, after today)" if c in ahead else ""))
                except Exception as e:
                    errs.append(f"{c}: {type(e).__name__}: {e}"[:160])
            status["mfapi"] = {"status": "failed" if errs and len(errs) == len(missing) else ("stale" if errs else "ok"),
                               "error": "; ".join(errs) or None}
    rows = [found[c] for c in codes if c in found]
    for r in rows:
        if want[r["scheme_code"]].get("tracks"):
            r["tracks"] = want[r["scheme_code"]]["tracks"]
    if today is not None:
        old = []
        for r in rows:
            r["stale"] = (today - dt.date.fromisoformat(r["nav_date"])).days > NAV_MAX_AGE_DAYS
            if r["stale"]:
                old.append(f"{r['scheme_code']} ({r['nav_date']})")
        if old:
            status["nav_stale"] = {"status": "stale",
                                   "error": f"NAV older than {NAV_MAX_AGE_DAYS} days: " + ", ".join(old)}
    if mismatch:
        status["nav_mismatch"] = {"status": "failed", "error": ("NAME_MISMATCH - not published: " + "; ".join(
            f"{c}: {why}" for c, why in mismatch.items()))[:600]}
    not_found = [c for c in codes if c not in found and c not in mismatch]
    if not_found:
        status["nav_missing"] = {"status": "failed", "error": "no NAV from any source for " + ", ".join(not_found)}
    return rows, status


def mfapi_history(code: str, *, get=None) -> list[dict]:
    get = get or _default_get
    rows, _ = parse_mfapi(get(f"{MFAPI_BASE}{code}"), code)
    return rows
