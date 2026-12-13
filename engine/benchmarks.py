"""W3.3 benchmarks (Route 1): TRI and price history from niftyindices.com (NSE Indices Ltd), GitHub only.

What it downloads (PROJECT_MASTER W3.3, Sir 9 Dec 2026):
  * NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI, NIFTY200 QUALITY 30 TRI   from 01-Dec-2021 to the latest date
  * NIFTY 50 price index (open/high/low/close)                         from 01-Jan-2021 to the latest date

How the endpoint is found (never guessed silently): `discover` downloads the site's own "Historical Data"
page, every same-site script it loads, and lists every `*.aspx/<method>` string in them with the code
around it. `fetch` uses only methods that discovery found; every URL tried and its HTTP result is
recorded in the probe log and the manifest. Plain GET/POST with the honest User-Agent from
sources/net.py and the cookies the site itself sets; no impersonation, no proxy, no key.

Files written (engine/config/benchmarks/ after review):
  nifty50_tri.csv, nifty200_momentum30_tri.csv, nifty200_quality30_tri.csv, nifty50_price.csv
  manifest.json  per file: sha256, rows, first/last date, source URL, request parameters per chunk
                 (with each reply's sha256), retrieved_at, validation results.

CLI (GitHub Actions only; this sandbox cannot reach niftyindices.com):
  python engine/benchmarks.py discover --out DIR
  python engine/benchmarks.py fetch    --out DIR --discovery DIR/discovery.json [--today YYYY-MM-DD]
  python engine/benchmarks.py validate --dir DIR [--mcp-index-dir STORE/index]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import http.cookiejar
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from sources import net  # noqa: E402

SITE = "https://www.niftyindices.com"
PAGE = SITE + "/reports/historical-data"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OUT_DIR = ENGINE / "config" / "benchmarks"
MCP_TOLERANCE = 0.0001        # 0.01% (NIFTY 50 price vs the NSE MCP index history, overlapping dates)

# key -> (index name as niftyindices names it, kind, start date)
REVIEW_AFTER_DAYS = 182          # batch O (O.4): review_by = newest last_date + about six months (judgement)
REVIEW_BASIS = "judgement (batch O, O.4): index history does not change, but the comparison window must be refreshed; review six months after the newest last_date of the files. The 7-session staleness rule (DATA-11) still flags the live comparison earlier."

SERIES = {
    "nifty50_tri": ("NIFTY 50", "tri", "2021-12-01"),
    "nifty200_momentum30_tri": ("NIFTY200 MOMENTUM 30", "tri", "2021-12-01"),
    "nifty200_quality30_tri": ("NIFTY200 QUALITY 30", "tri", "2021-12-01"),
    "nifty50_price": ("NIFTY 50", "price", "2021-01-01"),
}
# batch B2 (6D.5, D44 family 5): fetched when the site answers for it, never required - a failure is recorded in the
# manifest's failures and the other files are still committed; validated only when the file exists
OPTIONAL_SERIES = {
    "nifty_alpha_lowvol30_tri": ("NIFTY ALPHA LOW-VOLATILITY 30", "tri", "2021-12-01"),
}
PRICE_COLUMNS = ["date", "open", "high", "low", "close"]
TRI_COLUMNS = ["date", "tri"]

# page methods as the site's scripts write them: "/BackPage/getTotalReturnIndexString" (seen 9 Dec 2026 in
# IISLComponet.js) or the older "/BackPage.aspx/getReturnsNew" form
METHOD_RE = re.compile(r"""["'](/?[A-Za-z0-9_\-]+(?:\.aspx)?/[gG]et[A-Za-z0-9_]+)["']""")
MAPPING_RE = re.compile(r"""["'](https://[a-z.]*niftyindices\.com/[^"']*IndexMapping\.json)["']""")
KEYWORDS = ("aspx", "cinfo", "TotalReturn", "totalindex", "Historicaldata", "getHistor", "ajax", "url:", "url :",
            "fetch(", "XMLHttpRequest", "submit_totalindexhistorical", "historytotalindex", "Indexdailyname")
SCRIPT_RE = re.compile(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", re.I)


class BenchmarkError(Exception):
    """The site answered, but not with usable data (or the data failed a check)."""


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- transport
class Http:
    """Cookie-keeping urllib session with the honest User-Agent; records every request in `log`."""

    def __init__(self, timeout: float = 60.0, retries: int = 2, backoff: float = 3.0, sleep=time.sleep, opener=None):
        self.jar = http.cookiejar.CookieJar()
        self.opener = opener or urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.timeout, self.retries, self.backoff, self.sleep = timeout, retries, backoff, sleep
        self.log: list[dict] = []

    def request(self, url: str, data: bytes | None = None, headers: dict | None = None,
                note: str = "") -> tuple[int, bytes]:
        hdrs = {"User-Agent": net.USER_AGENT, **(headers or {})}
        last = None
        for attempt in range(self.retries + 1):
            t0 = time.monotonic()
            entry = {"url": url, "method": "POST" if data is not None else "GET", "note": note,
                     "at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "attempt": attempt + 1}
            if data is not None:
                entry["body"] = data.decode("utf-8", "replace")[:500]
            req = urllib.request.Request(url, data=data, headers=hdrs, method=entry["method"])
            try:
                with self.opener.open(req, timeout=self.timeout) as r:
                    body = r.read()
                    entry.update(http=r.status, bytes=len(body), sha256=sha256(body),
                                 content_type=r.headers.get("Content-Type"), seconds=round(time.monotonic() - t0, 2))
                    if data is not None:
                        entry["head"] = body[:300].decode("utf-8", "replace")
                    self.log.append(entry)
                    return r.status, body
            except urllib.error.HTTPError as e:
                body = e.read() if hasattr(e, "read") else b""
                entry.update(http=e.code, bytes=len(body), head=body[:200].decode("utf-8", "replace"))
                self.log.append(entry)
                last = f"HTTP {e.code}"
                if e.code != 429 and e.code < 500:
                    raise net.HttpError(f"{url}: {last}") from e
            except net.TRANSIENT as e:             # incl. a body cut off part-way (IncompleteRead), CODE-10
                entry.update(http=None, error=f"{type(e).__name__}: {str(e)[:200]}")
                self.log.append(entry)
                last = entry["error"]
            if attempt < self.retries:
                self.sleep(self.backoff * (2 ** attempt))
        raise net.HttpError(f"{url}: failed after {self.retries + 1} attempts ({last})")


# ---------------------------------------------------------------- discovery
def find_scripts(html: str, base: str = PAGE) -> list[str]:
    """Same-site script URLs (absolute) in page order, without duplicates."""
    out = []
    for src in SCRIPT_RE.findall(html):
        u = urllib.parse.urljoin(base, src.strip())
        if urllib.parse.urlparse(u).netloc.endswith("niftyindices.com") and u not in out and "jquery" not in u.lower():
            out.append(u)
    return out


def find_methods(text: str, source: str, context: int = 700) -> list[dict]:
    """Every `<page>.aspx/<method>` string with the code around it (for a human to read the request shape)."""
    out = []
    for m in METHOD_RE.finditer(text):
        s, e = max(0, m.start() - context), min(len(text), m.end() + context)
        out.append({"method_path": m.group(1), "found_in": source, "context": text[s:e]})
    return out


def keyword_hits(text: str, source: str, per_kw: int = 10, context: int = 600) -> list[dict]:
    """Where the page or a script mentions a request-related keyword (to read how the form posts)."""
    out = []
    low = text.lower()
    for kw in KEYWORDS:
        start, n = 0, 0
        while n < per_kw:
            i = low.find(kw.lower(), start)
            if i < 0:
                break
            out.append({"keyword": kw, "found_in": source, "pos": i,
                        "context": text[max(0, i - context): i + context]})
            start, n = i + len(kw), n + 1
    return out


def method_url(path: str) -> str:
    p = path.lstrip("./")
    return urllib.parse.urljoin(SITE + "/", p)


PICK = {"tri": re.compile(r"^gettotalreturnindex", re.I),          # getTotalReturnIndexString
        "price": re.compile(r"^gethistoricaldata(table)?tostring$", re.I)}   # getHistoricaldatatabletoString


def pick(methods: list[dict], kind: str) -> list[str]:
    """Discovered method URLs for a kind. Only methods the site's own scripts name are used; the name
    patterns (PICK) select the Total Returns Index tab's method and the Historical Index Data tab's method
    (the P/E-P/B, dividend-yield and type-list methods do not match)."""
    urls = []
    for m in methods:
        name = m["method_path"].rsplit("/", 1)[-1]
        if PICK[kind].search(name):
            urls.append(method_url(m["method_path"]))
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def discover(http: Http, max_scripts: int = 40) -> dict:
    status, body = http.request(PAGE, note="historical-data page")
    html = body.decode("utf-8", "replace")
    scripts = find_scripts(html)
    methods = find_methods(html, PAGE)
    hits = keyword_hits(html, PAGE)
    script_log = []
    for u in scripts[:max_scripts]:
        try:
            st, js = http.request(u, note="page script")
            text = js.decode("utf-8", "replace")
            found = find_methods(text, u)
            methods += found
            hits += keyword_hits(text, u)
            script_log.append({"url": u, "http": st, "bytes": len(js), "methods_found": len(found)})
        except net.HttpError as e:
            script_log.append({"url": u, "error": str(e)[:200]})
    names = sorted({m["method_path"] for m in methods})
    mapping_urls = sorted(set(MAPPING_RE.findall(html + " ".join(h["context"] for h in hits))))
    forms = sorted(set(re.findall(r"""(?:id|name)\s*=\s*["']([A-Za-z0-9_\-]*(?:ndex|ate|ype|TRI|Tri|tri)[A-Za-z0-9_\-]*)["']""", html)))
    return {"page": PAGE, "page_http": status, "page_bytes": len(body), "page_sha256": sha256(body),
            "scripts": script_log, "methods": methods, "keyword_hits": hits, "method_names": names, "form_ids": forms,
            "picked": {"tri": pick(methods, "tri"), "price": pick(methods, "price")}, "mapping_urls": mapping_urls,
            "cookies": sorted(c.name for c in http.jar)}


# ---------------------------------------------------------------- index-name mapping (as the site's JS does)
def map_name(mapping: list[dict], display: str) -> dict:
    """IISLComponet.js IndexMapping(): compare upper-cased, whitespace-free names with Index_long_name or
    Trading_Index_Name; the request's 'name' is Trading_Index_Name upper-cased, 'indexName' the shown name."""
    key = re.sub(r"\s+", "", display.upper())
    for r in mapping:
        lo = re.sub(r"\s+", "", str(r.get("Index_long_name", "")).upper())
        tr = re.sub(r"\s+", "", str(r.get("Trading_Index_Name", "")).upper())
        if key in (lo, tr):
            return {"name": str(r["Trading_Index_Name"]).upper().strip(), "indexName": display,
                    "Index_long_name": r.get("Index_long_name"), "Trading_Index_Name": r.get("Trading_Index_Name")}
    raise BenchmarkError(f"{display!r} not found in IndexMapping.json ({len(mapping)} entries)")


# ---------------------------------------------------------------- request / reply
def ni_date(d: dt.date) -> str:
    """niftyindices date style in its forms and replies: 01-Dec-2021."""
    return d.strftime("%d-%b-%Y")


def year_chunks(start: str, end: str) -> list[tuple[dt.date, dt.date]]:
    """Calendar-year windows (Route 3 also uses one calendar year per file)."""
    a, z = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    out = []
    while a <= z:
        b = min(dt.date(a.year, 12, 31), z)
        out.append((a, b))
        a = b + dt.timedelta(days=1)
    return out


def cinfo_body(name: str, a: dt.date, b: dt.date, index_name: str | None = None) -> bytes:
    """Body exactly as IISLComponet.js builds it (read 9 Dec 2026): JSON {"cinfo": "<JS-style dict>"} with
    'name' = Trading_Index_Name upper-cased, dates 'dd-M-yy' (jQuery UI) = 01-Dec-2021, 'indexName' = the name
    shown in the drop-down."""
    cinfo = "{'name':'%s','startDate':'%s','endDate':'%s','indexName':'%s'}" % (name, ni_date(a), ni_date(b), index_name or name)
    return json.dumps({"cinfo": cinfo}).encode("utf-8")


DATE_KEYS = ("HistoricalDate", "Date", "date", "INDEX_DATE", "TRADE_DATE", "Index Date", "IndexDate")
DATE_FORMATS = ("%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d %b %y",
                "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p")


def parse_date(s) -> str:
    t = str(s).strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            continue
    raise BenchmarkError(f"unparseable date {t!r}")


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    t = str(v).replace(",", "").strip()
    if t in ("", "-", "NA", "N/A"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def reply_rows(body: bytes) -> list[dict]:
    """ASP.NET page-method reply {"d": "<JSON string of a list>"} (or a list directly) -> list of dicts."""
    text = body.decode("utf-8-sig", "replace").strip()
    if text[:1] == "<":
        raise BenchmarkError(f"HTML instead of data: {text[:120]!r}")
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise BenchmarkError(f"reply is not JSON: {text[:120]!r}") from e
    if isinstance(obj, dict) and "d" in obj:
        obj = obj["d"]
        if isinstance(obj, str):
            if not obj.strip():
                return []
            try:
                obj = json.loads(obj)
            except json.JSONDecodeError as e:
                raise BenchmarkError(f"'d' is not JSON: {obj[:120]!r}") from e
    if isinstance(obj, dict):
        for k in ("data", "Data", "rows", "Table"):
            if isinstance(obj.get(k), list):
                obj = obj[k]
                break
    if not isinstance(obj, list) or not all(isinstance(r, dict) for r in obj):
        raise BenchmarkError(f"unexpected reply shape: {str(obj)[:160]}")
    return obj


def _key(row: dict, *cands) -> str | None:
    low = {k.lower().replace(" ", "").replace("_", ""): k for k in row}
    for c in cands:
        k = low.get(c.lower().replace(" ", "").replace("_", ""))
        if k is not None:
            return k
    return None


def normalise(rows: list[dict], kind: str, index_name: str) -> tuple[list[dict], dict]:
    """Reply rows -> sorted bars with the CSV columns; also returns the key mapping used (for the manifest).
    A row of another index (some replies carry 'Index Name') is refused, never mixed in."""
    if not rows:
        return [], {}
    r0 = rows[0]
    dk = _key(r0, *DATE_KEYS)
    if dk is None:
        raise BenchmarkError(f"no date column in {sorted(r0)}")
    # the TRI reply names the index in "Index Name"; the price reply leaves that empty and uses "INDEX_NAME"
    nks = [k for k in (_key(r0, "Index Name"), _key(r0, "INDEX_NAME") if "INDEX_NAME" in r0 else None) if k]
    if kind == "price":
        keys = {c: _key(r0, c, c.upper(), f"{c.upper()}_INDEX_VAL", f"INDEX_{c.upper()}") for c in ("open", "high", "low", "close")}
        if keys["close"] is None:
            raise BenchmarkError(f"no close column in {sorted(r0)}")
    else:
        keys = {"tri": _key(r0, "TotalReturnsIndex", "Total Returns Index", "TOTAL_RETURNS_INDEX", "TRI",
                            "TotalReturnIndex", "TOTAL_RETURN_INDEX", "Total Return Index", "TRI_INDEX_VAL")}
        if keys["tri"] is None:
            raise BenchmarkError(f"no total-return column in {sorted(r0)}")
    out = []
    for r in rows:
        for nk in nks:
            v = str(r.get(nk) or "").strip()
            if v and re.sub(r"\s+", "", v.upper()) != re.sub(r"\s+", "", index_name.upper()):
                raise BenchmarkError(f"row of another index: {v!r} (asked {index_name!r})")
        b = {"date": parse_date(r[dk])}
        for col, k in keys.items():
            b[col] = num(r.get(k)) if k else None
        out.append(b)
    out.sort(key=lambda b: b["date"])
    return out, {"date": dk, "index_name": nks, **keys}


def _fmt(v) -> str:
    if v is None:
        return ""
    return f"{v:.2f}" if abs(v - round(v, 2)) < 1e-9 else repr(v)


def to_csv(bars: list[dict], columns: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for b in bars:
        w.writerow([b["date"]] + [_fmt(b.get(c)) for c in columns[1:]])
    return buf.getvalue().encode("utf-8")


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [{k: (v if k == "date" else num(v)) for k, v in r.items()} for r in csv.DictReader(fh)]


# ---------------------------------------------------------------- fetch
def fetch_series(http: Http, urls: list[str], key: str, end: str, pause: float = 1.5, sleep=time.sleep,
                 names: dict | None = None) -> dict:
    """Try each discovered method URL in turn for every yearly chunk. -> {bars, chunks, url, mapping} or raises."""
    # B0b, gap G143 (run 49025905432): an OPTIONAL_SERIES key must be found too, not crash the fetch with KeyError
    index_name, kind, start = {**SERIES, **OPTIONAL_SERIES}[key]
    names = names or {"name": index_name.upper(), "indexName": index_name}
    if not urls:
        raise BenchmarkError(f"{key}: discovery found no {kind} method on {PAGE}")
    errors = []
    for url in urls:
        bars, chunks, mapping, ok = [], [], {}, True
        for a, b in year_chunks(start, end):
            body = cinfo_body(names["name"], a, b, names["indexName"])
            try:
                st, data = http.request(url, data=body, headers={
                    "Content-Type": "application/json; charset=utf-8", "Accept": "application/json, text/javascript, */*",
                    "Referer": PAGE}, note=f"{key} {a}..{b}")
                rows = reply_rows(data)
                got, mapping = normalise(rows, kind, index_name)
            except (net.HttpError, BenchmarkError) as e:
                errors.append(f"{url} {a}..{b}: {str(e)[:200]}")
                ok = False
                break
            got = [g for g in got if a.isoformat() <= g["date"] <= b.isoformat()]
            chunks.append({"from": a.isoformat(), "to": b.isoformat(), "request_body": body.decode(), "http": st,
                           "reply_sha256": sha256(data), "reply_bytes": len(data), "rows": len(got),
                           "first": got[0]["date"] if got else None, "last": got[-1]["date"] if got else None})
            bars += got
            sleep(pause)
        if ok and bars:
            return {"bars": sorted(bars, key=lambda x: x["date"]), "chunks": chunks, "url": url, "mapping": mapping}
        if ok:
            errors.append(f"{url}: every chunk empty")
    raise BenchmarkError(f"{key}: no usable data. " + " | ".join(errors[-6:]))


# ---------------------------------------------------------------- validation
def check_series(bars: list[dict], value_col: str, start: str) -> tuple[list[str], list[str]]:
    """-> (problems, weekend_sessions). Problems: not ascending, duplicate dates, a row without a positive value,
    first date more than a week after `start`, a day-on-day move above 20% (an index, not a stock), or a weekend
    row that is only a copy of the previous row. Weekend rows with their own values are NSE special sessions
    (Diwali Muhurat, Saturday DR-site sessions, Budget-day sessions): kept and listed, and validate_dir checks
    that every series carries the same ones."""
    p, weekend = [], []
    ds = [b["date"] for b in bars]
    if ds != sorted(ds):
        p.append("dates not ascending")
    if len(set(ds)) != len(ds):
        p.append(f"duplicate dates {sorted({d for d in ds if ds.count(d) > 1})[:5]}")
    bad = [b["date"] for b in bars if not (isinstance(b.get(value_col), float) and b[value_col] > 0)]
    if bad:
        p.append(f"{len(bad)} rows without a positive {value_col} (first {bad[:3]})")
    for i, b in enumerate(bars):
        if dt.date.fromisoformat(b["date"]).weekday() >= 5:
            weekend.append(b["date"])
            if i and all(b.get(k) == bars[i - 1].get(k) for k in b if k != "date"):
                p.append(f"weekend row {b['date']} repeats the previous row (carried forward, not a session)")
    if ds and (dt.date.fromisoformat(ds[0]) - dt.date.fromisoformat(start)).days > 7:
        p.append(f"first date {ds[0]} is more than a week after the requested {start}")
    for x, y in zip(bars, bars[1:]):
        if x.get(value_col) and y.get(value_col) and abs(y[value_col] / x[value_col] - 1) > 0.20:
            p.append(f"move above 20% {x['date']}->{y['date']}")
    return p, weekend


def check_tri_vs_price(tri: list[dict], price: list[dict]) -> dict:
    """TRI vs the same index's price level on common dates: TRI >= price (both start at the same base value
    and dividends only add) and the ratio TRI/price never falls by more than 0.05% from one common date to the
    next (a fall = a data error)."""
    pm = {b["date"]: b["close"] for b in price}
    common = [(b["date"], b["tri"] / pm[b["date"]]) for b in tri if b["date"] in pm and pm[b["date"]] and b.get("tri")]
    below = [d for d, r in common if r < 1.0]
    falls = [(x[0], y[0], round(y[1] / x[1] - 1, 6)) for x, y in zip(common, common[1:]) if y[1] / x[1] - 1 < -0.0005]
    return {"common_dates": len(common), "tri_below_price_dates": below[:10], "ratio_falls_above_0.05pct": falls[:10],
            "ratio_first": round(common[0][1], 6) if common else None, "ratio_last": round(common[-1][1], 6) if common else None,
            "ok": bool(common) and not below and not falls}


def check_vs_mcp(price: list[dict], mcp_bars: list[dict], tol: float = MCP_TOLERANCE) -> dict:
    """NIFTY 50 close from niftyindices vs the NSE MCP index history (market-data index/Nifty%2050.csv.gz)."""
    mm = {b["date"]: b["close"] for b in mcp_bars if b.get("close")}
    rows = [(b["date"], b["close"], mm[b["date"]]) for b in price if b["date"] in mm and b.get("close")]
    bad = [{"date": d, "niftyindices": a, "nse_mcp": m, "diff_pct": round((a / m - 1) * 100, 5)}
           for d, a, m in rows if abs(a / m - 1) > tol]
    only_ni = [b["date"] for b in price if b["date"] >= (min(mm) if mm else "9999") and b["date"] not in mm]
    only_mcp = sorted(set(mm) - {b["date"] for b in price} - {d for d in mm if d > (price[-1]["date"] if price else "")})
    return {"overlap_dates": len(rows), "tolerance_pct": tol * 100, "mismatches": bad[:20], "mismatch_count": len(bad),
            "dates_only_in_niftyindices": only_ni[:20], "dates_only_in_nse_mcp": only_mcp[:20],
            "max_abs_diff_pct": round(max((abs(a / m - 1) * 100 for _, a, m in rows), default=0.0), 6),
            "ok": bool(rows) and not bad}


MCP_INDEX_FILES = {"nifty50_tri": "Nifty%2050.csv.gz", "nifty200_momentum30_tri": "Nifty200%20Momentum%2030.csv.gz",
                   "nifty200_quality30_tri": "NIFTY200%20Quality%2030.csv.gz"}


def read_gz_csv(path: Path) -> list[dict]:
    import gzip
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return [{k: (v if k == "date" else num(v)) for k, v in r.items()} for r in csv.DictReader(fh)]


def validate_dir(d: Path, mcp_index_dir: Path | None = None) -> dict:
    """All checks; `mcp_index_dir` = the index/ folder of branch market-data (NSE MCP price-index history,
    from 2024-10-07): NIFTY 50 price must match it within 0.01%, and each TRI must stay >= its price index."""
    res, weekends = {}, {}
    opt = {k: v for k, v in OPTIONAL_SERIES.items() if (d / f"{k}.csv").exists()}
    for key, (_, kind, start) in list(SERIES.items()) + list(opt.items()):
        f = d / f"{key}.csv"
        if not f.exists():
            res[key] = {"ok": False, "problems": ["file missing"]}
            continue
        bars = read_csv(f)
        probs, wk = check_series(bars, "tri" if kind == "tri" else "close", start)
        weekends[key] = wk
        res[key] = {"ok": not probs, "problems": probs, "rows": len(bars), "weekend_sessions": wk,
                    "first_date": bars[0]["date"] if bars else None, "last_date": bars[-1]["date"] if bars else None}
    if weekends:
        common_from = max({**SERIES, **OPTIONAL_SERIES}[k][2] for k in weekends)
        sets = {k: {x for x in v if x >= common_from} for k, v in weekends.items()}
        same = len({frozenset(v) for v in sets.values()}) == 1
        res["weekend_sessions_consistent"] = {"ok": same, "from": common_from,
                                              "sessions": sorted(set().union(*sets.values()))}
    if (d / "nifty50_tri.csv").exists() and (d / "nifty50_price.csv").exists():
        res["tri_vs_price"] = check_tri_vs_price(read_csv(d / "nifty50_tri.csv"), read_csv(d / "nifty50_price.csv"))
    if mcp_index_dir is not None:
        mdir = Path(mcp_index_dir)
        n50 = mdir / MCP_INDEX_FILES["nifty50_tri"]
        if n50.exists() and (d / "nifty50_price.csv").exists():
            res["nifty50_price_vs_nse_mcp"] = check_vs_mcp(read_csv(d / "nifty50_price.csv"), read_gz_csv(n50))
        else:
            res["nifty50_price_vs_nse_mcp"] = {"ok": False, "problems": [f"missing {n50} or nifty50_price.csv"]}
        for key in ("nifty200_momentum30_tri", "nifty200_quality30_tri"):
            pf = mdir / MCP_INDEX_FILES[key]
            if pf.exists() and (d / f"{key}.csv").exists():
                res[f"{key}_vs_nse_mcp_price_index"] = check_tri_vs_price(read_csv(d / f"{key}.csv"), read_gz_csv(pf))
            else:
                res[f"{key}_vs_nse_mcp_price_index"] = {"ok": False, "problems": [f"missing {pf} or {key}.csv"]}
    res["ok"] = all(v.get("ok") for v in res.values() if isinstance(v, dict))
    return res


# ---------------------------------------------------------------- CLI
def cmd_fetch(out: Path, discovery: dict, today: str, http: Http | None = None, sleep=time.sleep) -> dict:
    http = http or Http()
    try:
        http.request(PAGE, note="historical-data page (cookies)")
    except net.HttpError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(IST).isoformat(timespec="seconds")
    man = {"schema": 1, "source": "niftyindices.com (NSE Indices Ltd), Historical Data page backend",
           "page": PAGE, "retrieved_at_ist": now, "user_agent": net.USER_AGENT,
           "retrieved_how": "GitHub Actions job benchmarks-probe (engine/benchmarks.py), plain HTTPS, no key",
           "discovered_methods": discovery.get("method_names"), "files": {}, "failures": {}}
    mapping = None
    for mu in discovery.get("mapping_urls") or []:
        try:
            st, body = http.request(mu, note="IndexMapping.json (the site's own name map)")
            mapping = json.loads(body.decode("utf-8-sig"))
            man["index_mapping"] = {"url": mu, "http": st, "sha256": sha256(body), "entries": len(mapping)}
            break
        except (net.HttpError, ValueError) as e:
            man.setdefault("index_mapping_errors", []).append(f"{mu}: {str(e)[:200]}")
    for key, (name, kind, start) in list(SERIES.items()) + list(OPTIONAL_SERIES.items()):
        urls = discovery.get("picked", {}).get(kind, [])
        try:
            names = map_name(mapping, name) if mapping else None
            r = fetch_series(http, urls, key, today, sleep=sleep, names=names)
        except BenchmarkError as e:
            man["failures"][key] = str(e)[:1500] + (" (optional series: not required)" if key in OPTIONAL_SERIES else "")
            continue
        cols = TRI_COLUMNS if kind == "tri" else PRICE_COLUMNS
        data = to_csv(r["bars"], cols)
        (out / f"{key}.csv").write_bytes(data)
        man["files"][f"{key}.csv"] = {
            "index_name": name, "request_names": names, "kind": "total return index (TRI)" if kind == "tri" else "price index",
            "source_url": r["url"], "request": {"method": "POST", "content_type": "application/json; charset=utf-8",
                                                "body_template": "{\"cinfo\": \"{'name':NAME,'startDate':DD-Mon-YYYY,'endDate':DD-Mon-YYYY,'indexName':NAME}\"}"},
            "requested_from": start, "requested_to": today, "chunks": r["chunks"], "reply_field_mapping": r["mapping"],
            "columns": cols, "rows": len(r["bars"]), "first_date": r["bars"][0]["date"], "last_date": r["bars"][-1]["date"],
            "sha256": sha256(data), "bytes": len(data), "retrieved_at_ist": now}
    # batch O (O.4): every hand-kept constant carries an end date; see engine/ops/expiry.py
    lasts = sorted(f["last_date"] for f in man["files"].values() if f.get("last_date"))
    if lasts:
        man["review_by"] = (dt.date.fromisoformat(lasts[-1]) + dt.timedelta(days=REVIEW_AFTER_DAYS)).isoformat()
        man["expiry_basis"] = REVIEW_BASIS
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return man


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="niftyindices.com benchmarks (TRI + NIFTY 50 price)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    d.add_argument("--out", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    f.add_argument("--discovery", required=True)
    f.add_argument("--today", default=None)
    v = sub.add_parser("validate")
    v.add_argument("--dir", default=str(OUT_DIR))
    v.add_argument("--mcp-index-dir", default=None, help="index/ folder of a market-data checkout")
    a = ap.parse_args(argv)
    if a.cmd == "discover":
        http = Http()
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            rep = discover(http)
            rc = 0 if (rep["picked"]["tri"] and rep["picked"]["price"]) else 2
        except net.HttpError as e:
            rep, rc = {"page": PAGE, "error": str(e)}, 3
        rep["requests"] = http.log
        (out / "discovery.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
        print(json.dumps({k: rep.get(k) for k in ("page_http", "page_bytes", "method_names", "picked", "form_ids",
                                                   "cookies", "error")}, indent=1))
        for s in rep.get("scripts", []):
            print("script", json.dumps(s))
        return rc
    if a.cmd == "fetch":
        disc = json.loads(Path(a.discovery).read_text(encoding="utf-8"))
        today = a.today or dt.datetime.now(IST).date().isoformat()
        http = Http()
        man = cmd_fetch(Path(a.out), disc, today, http)
        (Path(a.out) / "fetch_requests.json").write_text(json.dumps(http.log, indent=1) + "\n", encoding="utf-8")
        for k, e in man["files"].items():
            print(f"{k}: rows {e['rows']} {e['first_date']}..{e['last_date']} sha256 {e['sha256']} url {e['source_url']}")
        for k, e in man["failures"].items():
            print(f"{k}: FAILED {e}")
        # B4-9: only a REQUIRED series failing makes the exit non-zero; an OPTIONAL series (never required, see
        # OPTIONAL_SERIES) is recorded in failures but must not stop the four required files from being committed
        return 0 if not (set(man["failures"]) & set(SERIES)) else 2
    res = validate_dir(Path(a.dir), Path(a.mcp_index_dir) if a.mcp_index_dir else None)
    print(json.dumps(res, indent=1))
    return 0 if res["ok"] else 4


if __name__ == "__main__":
    sys.exit(main())
