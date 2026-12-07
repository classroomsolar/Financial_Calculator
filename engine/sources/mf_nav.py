"""Mutual-fund NAVs: AMFI NAVAll.txt (primary), MFapi.in (fallback). Standard library only.

Both hosts answered HTTP 200 from GitHub Actions on 7 Dec 2026 (RESEARCH_UPGRADE_SPEC.md 2.0).

Plain words:
* AMFI publishes one text file with every scheme's latest NAV, ';'-separated. Between the
  data rows it has heading lines (scheme category, fund house) and blank lines; we skip those.
  We read the column positions from the header line, so a new column (AMFI added Plan and
  Option in 2026) does not shift the numbers.
* If AMFI fails, or a scheme is not in it, we ask MFapi.in for that scheme's latest NAV and
  check that the answer is for the scheme code we asked about.
* A NAV older than `max_age_days` is kept but marked stale: an old NAV is never presented as
  today's.
Only public scheme codes, names, NAVs and dates come out. No units, no folio.
"""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.error
import urllib.request

AMFI_URLS = ("https://portal.amfiindia.com/spages/NAVAll.txt",
             "https://www.amfiindia.com/spages/NAVAll.txt")
MFAPI_LATEST = "https://api.mfapi.in/mf/{code}/latest"
UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"
MAX_AGE_DAYS = 5   # covers a weekend plus a holiday; older => stale


class NavSourceError(RuntimeError):
    pass


def http_get(url: str, *, timeout: float = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise NavSourceError(f"HTTP {r.status} for {url}")
        return r.read().decode("utf-8", "replace")


def get_with_retry(url: str, fetch=http_get, *, retries: int = 3, backoff: float = 2.0,
                   sleep=time.sleep) -> str:
    last = None
    for attempt in range(1, retries + 1):
        try:
            return fetch(url)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, NavSourceError) as e:
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code not in (429, 500, 502, 503, 504):
                break
            if attempt < retries:
                sleep(backoff * (2 ** (attempt - 1)))
    raise NavSourceError(f"{type(last).__name__}: {last}")


def _parse_date(text: str) -> str | None:
    text = (text or "").strip()
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _parse_nav(text) -> float | None:
    try:
        v = float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return v if v > 0 and v == v and v != float("inf") else None


def parse_navall(text: str) -> dict[str, dict]:
    """{scheme_code: {scheme_code, scheme_name, nav, nav_date}} from NAVAll.txt.
    Rows with N.A. / unparseable NAV or date are skipped (never turned into 0)."""
    cols = None
    out: dict[str, dict] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or ";" not in line:
            continue
        parts = [p.strip() for p in line.split(";")]
        if parts[0].lower() == "scheme code":
            cols = {name.lower(): i for i, name in enumerate(parts)}
            continue
        if cols is None or len(parts) != len(cols):
            continue
        try:
            code = parts[cols["scheme code"]]
            name = parts[cols["scheme name"]]
            nav = _parse_nav(parts[cols["net asset value"]])
            date = _parse_date(parts[cols["date"]])
        except KeyError as e:
            raise NavSourceError(f"NAVAll header lacks column {e}") from e
        if not code.isdigit() or nav is None or date is None:
            continue
        out[code] = {"scheme_code": code, "scheme_name": name, "nav": nav, "nav_date": date}
    if cols is None:
        raise NavSourceError("NAVAll.txt: header line 'Scheme Code;...' not found")
    return out


def parse_mfapi_latest(text: str, code: str) -> dict:
    data = json.loads(text)
    meta = data.get("meta") or {}
    if str(meta.get("scheme_code")) != str(code):
        raise NavSourceError(f"MFapi answered scheme {meta.get('scheme_code')} for {code}")
    if str(data.get("status", "")).upper() != "SUCCESS" or not data.get("data"):
        raise NavSourceError(f"MFapi status {data.get('status')} for {code}")
    row = data["data"][0]
    nav, date = _parse_nav(row.get("nav")), _parse_date(row.get("date"))
    if nav is None or date is None:
        raise NavSourceError(f"MFapi bad nav/date for {code}: {row}")
    return {"scheme_code": str(code), "scheme_name": meta.get("scheme_name") or "", "nav": nav,
            "nav_date": date}


def _status(state, error=None, **extra):
    return {"status": state, "error": error, **extra}


def fetch_navs(codes: list[str], *, today: dt.date, fetch=http_get, sleep=time.sleep,
               max_age_days: int = MAX_AGE_DAYS) -> tuple[list[dict], dict]:
    """Return (rows, status). status = {"amfi_nav": {...}, "mfapi": {...}} in pipeline_status form.
    Each row: scheme_code, scheme_name, nav, nav_date, source, stale (bool)."""
    codes = [str(c).strip() for c in codes if str(c).strip()]
    status = {"amfi_nav": _status("disabled", "no schemes configured"),
              "mfapi": _status("disabled", "not needed")}
    if not codes:
        return [], status
    found: dict[str, dict] = {}
    amfi = None
    for url in AMFI_URLS:
        try:
            amfi = parse_navall(get_with_retry(url, fetch, sleep=sleep))
            status["amfi_nav"] = _status("ok", None, url=url, schemes_in_file=len(amfi))
            break
        except (NavSourceError, ValueError) as e:
            status["amfi_nav"] = _status("failed", str(e)[:300], url=url)
    if amfi is not None:
        for c in codes:
            if c in amfi:
                found[c] = {**amfi[c], "source": "amfi_navall"}
    need = [c for c in codes if c not in found]
    if need:
        errors = []
        for c in need:
            try:
                found[c] = {**parse_mfapi_latest(
                    get_with_retry(MFAPI_LATEST.format(code=c), fetch, sleep=sleep), c),
                    "source": "mfapi.in"}
            except (NavSourceError, ValueError) as e:
                errors.append(f"{c}: {str(e)[:120]}")
        got = len(need) - len(errors)
        state = "ok" if not errors else ("failed" if got == 0 else "stale")
        status["mfapi"] = _status(state, "; ".join(errors) or None, fallback_for=need)
    rows, stale_codes = [], []
    for c in codes:
        if c not in found:
            continue
        r = found[c]
        age = (today - dt.date.fromisoformat(r["nav_date"])).days
        r["stale"] = age > max_age_days
        if r["stale"]:
            stale_codes.append(c)
        rows.append(r)
    missing = [c for c in codes if c not in found]
    if missing:
        status["mfapi"]["missing_schemes"] = missing
    if stale_codes:
        status["amfi_nav"]["stale_schemes"] = stale_codes
        if status["amfi_nav"]["status"] == "ok":
            status["amfi_nav"]["status"] = "stale"
            status["amfi_nav"]["error"] = f"NAV older than {max_age_days} days: {stale_codes}"
    return rows, status
