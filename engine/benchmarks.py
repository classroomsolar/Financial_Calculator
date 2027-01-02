"""W3.3 benchmarks (Route 1): TRI and price history from niftyindices.com (NSE Indices Ltd), GitHub only.

What it downloads (PROJECT_MASTER W3.3, Jay 9 Dec 2026):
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
  python engine/benchmarks.py fetch    --out DIR --discovery DIR/discovery.json [--today YYYY-MM-DD] [--start YYYY-MM-DD]
  python engine/benchmarks.py validate --dir DIR [--mcp-index-dir STORE/index] [--start YYYY-MM-DD]
  python engine/benchmarks.py merge-long --stored engine/config/benchmarks --fetched DIR --validation FILE [--run-id N]

Long history (MB-4b, gap G051 files; opt-in): `fetch --start` asks ONLY the TRI series (the three required + the
optional Alpha Low-Volatility 30) from that date to today, still one request per calendar year, and writes NEW files
<key>_long.csv (the committed 5-year files are never touched). `validate --start` checks those files: a first date
later than the requested start is the real start of the history niftyindices publishes (reported as published_from,
not a problem); the file must still begin before the 5-year files' start and have no hole of more than
LONG_MAX_GAP_DAYS. `merge-long` adds them to the committed manifest next to the 5-year files (never overwrites; the
common dates must agree within 0.01%, the rule MB-2's reader applies, D110 (9)). Without --start nothing changes; `renew` then puts the new 5-year files
in place of the committed ones and keeps the long files (LA04-2).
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
# MB-4b (G051 files): the opt-in long-history fetch. File names keep the 5-year name and add "_long" so they sort AFTER
# the 5-year file: latest21 / paper_clock / mf_tracking take the first sorted manifest match per index and must keep
# reading the 5-year file (the one the weekly refresh extends); only MB-2's reader (algo.data.load_benchmark_dir)
# joins the two files.
LONG_SUFFIX = "_long"
LONG_MAX_GAP_DAYS = 10           # judgement: no NSE closure in the record is this long; a longer hole = a lost chunk
LONG_TOLERANCE = 0.0001          # 0.01%, the same rule as algo.data.load_benchmark_dir (D110 (9))
MERGE_REFUSED_RC = 5


def long_name(key: str) -> str:
    return f"{key}{LONG_SUFFIX}.csv"


# MB-1 (G051 rest, PLAN-2): TRI series fetched ONLY when a long-history probe names them with `--only` (never by the
# 5-year route, the weekly refresh or a plain long fetch). The index name must match niftyindices' own IndexMapping.json
# (map_name lists the nearest names when it does not, so the run log says what to use).
PROBE_ONLY_SERIES = {
    "nifty500_multifactor_mqvlv50_tri": ("NIFTY500 MULTIFACTOR MQVLV 50", "tri", "2021-12-01"),
    # MB-1b (G079, PROJECT_MASTER 6.11 / plan v3 6D.5): the factor TRIs shown beside the model, research only
    "nifty100_lowvol30_tri": ("NIFTY100 LOW VOLATILITY 30", "tri", "2021-12-01"),
    "nifty_lowvol50_tri": ("NIFTY LOW VOLATILITY 50", "tri", "2021-12-01"),
    "nifty500_multicap_mq50_tri": ("NIFTY500 MULTICAP MOMENTUM QUALITY 50", "tri", "2021-12-01"),
    "nifty500_momentum50_tri": ("NIFTY500 MOMENTUM 50", "tri", "2021-12-01"),
}
# MB-1b: other spellings tried, in order, when the name above is not in IndexMapping.json (the site's own map; each is
# matched exactly as map_name does, never by a guess on parts of words); the manifest keeps the name above as
# index_name and the request names the site's map gave in request_names
NAME_ALIASES = {
    "nifty100_lowvol30_tri": ("NIFTY100 LOW VOL 30", "NIFTY 100 LOW VOLATILITY 30 INDEX"),
    "nifty_lowvol50_tri": ("NIFTY LOW VOL 50", "NIFTY LOW VOLATILITY 50 INDEX"),
    "nifty500_multicap_mq50_tri": ("NIFTY500 MULTICAP MQ 50", "NIFTY MULTICAP MOMENTUM QUALITY 50",
                                   "NIFTY500 MULTICAP MOMENTUM QUALITY 50 INDEX"),
    "nifty500_momentum50_tri": ("NIFTY500 MOM 50", "NIFTY500 MOMENTUM 50 INDEX"),
}


def all_series() -> dict:
    return {**SERIES, **OPTIONAL_SERIES, **PROBE_ONLY_SERIES}


def parse_only(text) -> list[str] | None:
    """--only KEY[,KEY]: the long-history series to fetch (None = every required + optional TRI as before)."""
    if text is None or not str(text).strip():
        return None
    keys = [k.strip() for k in str(text).split(",") if k.strip()]
    tri = {k for k, v in all_series().items() if v[1] == "tri"}
    bad = [k for k in keys if k not in tri]
    if bad:
        raise argparse.ArgumentTypeError(f"--only: unknown TRI series {bad} (known: {sorted(tri)})")
    return keys


def long_series(only=None) -> dict:
    """The series a long-history fetch asks for: the TRI ones only (required + optional); `only` (MB-1) = exactly
    these keys, which may include PROBE_ONLY_SERIES."""
    if only:
        return {k: v for k, v in all_series().items() if k in set(only) and v[1] == "tri"}
    return {k: v for k, v in {**SERIES, **OPTIONAL_SERIES}.items() if v[1] == "tri"}


def long_start(text: str) -> str:
    """argparse type for --start: a real YYYY-MM-DD date before the 5-year files' start (a later one adds nothing)."""
    try:
        d = dt.date.fromisoformat(str(text))
    except ValueError:
        raise argparse.ArgumentTypeError(f"--start {text!r} is not a YYYY-MM-DD date")
    floor = min(v[2] for v in long_series(list(all_series())).values())
    if d.isoformat() >= floor:
        raise argparse.ArgumentTypeError(f"--start {text} must be before {floor} (the 5-year files already start there)")
    return d.isoformat()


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
    # MB-1: name the nearest entries so a probe run says which name to use (never picked automatically)
    words = [w for w in re.split(r"\s+", display.upper()) if len(w) >= 4 and not w.isdigit()]
    near = [f"{r.get('Index_long_name')} | {r.get('Trading_Index_Name')}" for r in mapping
            if any(w in str(r.get("Index_long_name", "")).upper() or w in str(r.get("Trading_Index_Name", "")).upper()
                   for w in words[1:] or words)][:12]
    raise BenchmarkError(f"{display!r} not found in IndexMapping.json ({len(mapping)} entries); nearest: {near}")


def resolve_names(mapping: list[dict], key: str, display: str) -> dict:
    """MB-1b: map_name for the series' own name, then each NAME_ALIASES spelling in turn; the first exact match wins.
    None matches -> BenchmarkError listing every spelling tried and the nearest entries of the first try."""
    tried, first_err = [], None
    for name in (display, *NAME_ALIASES.get(key, ())):
        try:
            return map_name(mapping, name)
        except BenchmarkError as e:
            tried.append(name)
            first_err = first_err or e
    raise BenchmarkError(f"{key}: none of {tried} is in IndexMapping.json. {first_err}")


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


def normalise(rows: list[dict], kind: str, index_name: str, also=()) -> tuple[list[dict], dict]:
    """Reply rows -> sorted bars with the CSV columns; also returns the key mapping used (for the manifest).
    A row of another index (some replies carry 'Index Name') is refused, never mixed in. `also` (MB-1b): the other
    names the site's own IndexMapping.json gave for the SAME request (long name, trading name), accepted too."""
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
    ok_names = {re.sub(r"\s+", "", str(n).upper()) for n in (index_name, *also) if n}
    out = []
    for r in rows:
        for nk in nks:
            v = str(r.get(nk) or "").strip()
            if v and re.sub(r"\s+", "", v.upper()) not in ok_names:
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
                 names: dict | None = None, start: str | None = None) -> dict:
    """Try each discovered method URL in turn for every yearly chunk. -> {bars, chunks, url, mapping} or raises.
    `start` (MB-4b long history) replaces the series' fixed start; None = the fixed start."""
    # B0b, gap G143 (run 49025905432): an OPTIONAL_SERIES key must be found too, not crash the fetch with KeyError
    index_name, kind, fixed_start = all_series()[key]
    start = start or fixed_start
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
                got, mapping = normalise(rows, kind, index_name,
                                         also=[names.get(k) for k in ("name", "indexName", "Index_long_name",
                                                                      "Trading_Index_Name")])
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
def check_series(bars: list[dict], value_col: str, start: str, long_from: str | None = None) -> tuple[list[str], list[str]]:
    """-> (problems, weekend_sessions). Problems: not ascending, duplicate dates, a row without a positive value,
    first date more than a week after `start`, a day-on-day move above 20% (an index, not a stock), or a weekend
    row that is only a copy of the previous row. Weekend rows with their own values are NSE special sessions
    (Diwali Muhurat, Saturday DR-site sessions, Budget-day sessions): kept and listed, and validate_dir checks
    that every series carries the same ones.
    Long history (MB-4b, `long_from` = the requested start; `start` stays the 5-year files' start): a first date
    later than `long_from` is the start of the published history, not a problem; a first date on or after `start`
    is (the file adds no history), and so is a hole of more than LONG_MAX_GAP_DAYS between two rows."""
    p, weekend = [], []
    ds = [b["date"] for b in bars]
    if not ds:                                   # audit #3 B14: a file with only its header line passed every check
        return ["no rows"], []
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
    if long_from is not None:
        if ds and ds[0] >= start:
            p.append(f"first date {ds[0]} adds no history before the 5-year files' start {start}")
        for x, y in zip(ds, ds[1:]):
            gap = (dt.date.fromisoformat(y) - dt.date.fromisoformat(x)).days
            if gap > LONG_MAX_GAP_DAYS:
                p.append(f"gap of {gap} days {x}->{y} (more than {LONG_MAX_GAP_DAYS}: a lost chunk?)")
    elif ds and (dt.date.fromisoformat(ds[0]) - dt.date.fromisoformat(start)).days > 7:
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


def validate_long_dir(d: Path, long_from: str, mcp_index_dir: Path | None = None, only=None) -> dict:
    """MB-4b: checks of a long-history fetch folder (<key>_long.csv only). Required: the three TRI of SERIES; the
    optional one only when its file exists. Each result says published_from = the first date the file holds.
    `only` (MB-1): exactly these series are required (and checked)."""
    res, weekends = {}, {}
    req = set(only) if only else {k for k, v in SERIES.items() if v[1] == "tri"}
    for key, (_, _kind, start) in long_series(only).items():
        f = d / long_name(key)
        rk = f"{key}{LONG_SUFFIX}"
        if not f.exists():
            if key in req:
                res[rk] = {"ok": False, "problems": ["file missing"]}
            continue
        bars = read_csv(f)
        probs, wk = check_series(bars, "tri", start, long_from=long_from)
        weekends[rk] = (wk, bars[0]["date"] if bars else start)
        first = bars[0]["date"] if bars else None
        res[rk] = {"ok": not probs, "problems": probs, "rows": len(bars), "weekend_sessions": wk,
                   "requested_from": long_from, "published_from": first, "first_date": first,
                   "last_date": bars[-1]["date"] if bars else None,
                   "note": (f"published history starts {first} (requested {long_from}): the first date niftyindices "
                            "serves for this index" if first and first > long_from else None)}
    if weekends:
        common_from = max(f for _, f in weekends.values())
        sets = {k: {x for x in v if x >= common_from} for k, (v, _) in weekends.items()}
        res["weekend_sessions_consistent"] = {"ok": len({frozenset(v) for v in sets.values()}) == 1,
                                              "from": common_from, "sessions": sorted(set().union(*sets.values()))}
    if mcp_index_dir is not None:
        for key, mf in MCP_INDEX_FILES.items():
            if key not in long_series(only):
                continue
            pf, lf = Path(mcp_index_dir) / mf, d / long_name(key)
            if pf.exists() and lf.exists():
                res[f"{key}{LONG_SUFFIX}_vs_nse_mcp_price_index"] = check_tri_vs_price(read_csv(lf), read_gz_csv(pf))
            else:
                res[f"{key}{LONG_SUFFIX}_vs_nse_mcp_price_index"] = {"ok": False, "problems": [f"missing {pf} or {lf.name}"]}
    res["ok"] = all(v.get("ok") for v in res.values() if isinstance(v, dict))
    return res


def validate_dir(d: Path, mcp_index_dir: Path | None = None, long_from: str | None = None, only=None) -> dict:
    """All checks; `mcp_index_dir` = the index/ folder of branch market-data (NSE MCP price-index history,
    from 2024-10-07): NIFTY 50 price must match it within 0.01%, and each TRI must stay >= its price index.
    `long_from` (MB-4b): check a long-history fetch folder instead (validate_long_dir)."""
    if long_from is not None:
        return validate_long_dir(Path(d), long_from, mcp_index_dir, only=only)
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
def cmd_fetch(out: Path, discovery: dict, today: str, http: Http | None = None, sleep=time.sleep,
              start: str | None = None, only=None) -> dict:
    """`start` None = the 5-year files exactly as before. `start` given (MB-4b) = the long-history fetch: the TRI
    series only, from `start`, into <key>_long.csv, each entry marked history "long" with published_from."""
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
    long_from = start
    if long_from is not None:
        man["long_history"] = {"requested_from": long_from, "requested_to": today, "series": sorted(long_series(only)),
                               "rule": "opt-in long-history fetch (MB-4b, G051 files): new <key>_long.csv files, merged "
                                       "next to the 5-year files by `merge-long`; published_from = the first date "
                                       "niftyindices serves"}
    plan = long_series(only) if long_from is not None else {**SERIES, **OPTIONAL_SERIES}
    for key, (name, kind, fixed_start) in plan.items():
        start = long_from or fixed_start
        urls = discovery.get("picked", {}).get(kind, [])
        try:
            names = resolve_names(mapping, key, name) if mapping else None
            r = fetch_series(http, urls, key, today, sleep=sleep, names=names, start=start)
        except BenchmarkError as e:
            man["failures"][key] = str(e)[:1500] + (" (optional series: not required)" if key in OPTIONAL_SERIES else "")
            continue
        cols = TRI_COLUMNS if kind == "tri" else PRICE_COLUMNS
        data = to_csv(r["bars"], cols)
        fname = long_name(key) if long_from is not None else f"{key}.csv"
        (out / fname).write_bytes(data)
        man["files"][fname] = {
            "index_name": name, "request_names": names, "kind": "total return index (TRI)" if kind == "tri" else "price index",
            "source_url": r["url"], "request": {"method": "POST", "content_type": "application/json; charset=utf-8",
                                                "body_template": "{\"cinfo\": \"{'name':NAME,'startDate':DD-Mon-YYYY,'endDate':DD-Mon-YYYY,'indexName':NAME}\"}"},
            "requested_from": start, "requested_to": today, "chunks": r["chunks"], "reply_field_mapping": r["mapping"],
            "columns": cols, "rows": len(r["bars"]), "first_date": r["bars"][0]["date"], "last_date": r["bars"][-1]["date"],
            "sha256": sha256(data), "bytes": len(data), "retrieved_at_ist": now}
        if long_from is not None:
            man["files"][fname].update(history="long", published_from=r["bars"][0]["date"])
    # batch O (O.4): every hand-kept constant carries an end date; see engine/ops/expiry.py
    lasts = sorted(f["last_date"] for f in man["files"].values() if f.get("last_date"))
    if lasts:
        man["review_by"] = (dt.date.fromisoformat(lasts[-1]) + dt.timedelta(days=REVIEW_AFTER_DAYS)).isoformat()
        man["expiry_basis"] = REVIEW_BASIS
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return man


def merge_long(stored: Path, fetched: Path, validation: dict | None, run_id: str | None = None) -> dict:
    """MB-4b: add the <key>_long.csv files of a long-history fetch to the committed folder and its manifest.
    Every committed file and every top-level manifest field stays exactly as it is; only new "files" entries and a
    "long_history" record are added. Refused (BenchmarkError, nothing written) when: the validate result is not ok;
    the fetch is not a long-history fetch; a fetched file does not match its manifest sha256; a committed file does
    not match its manifest sha256; a name is already in the committed folder or manifest (never overwritten - a
    re-fetch first removes the old long file in a reviewed pull request); or a common date with the committed file
    of the same index differs by more than 0.01% (MB-2's reader would refuse the file, D110 (9))."""
    stored, fetched = Path(stored), Path(fetched)
    if not isinstance(validation, dict) or validation.get("ok") is not True:
        raise BenchmarkError("the validate result is not ok: nothing merged")
    try:
        sraw = (stored / "manifest.json").read_bytes()
        sman = json.loads(sraw)
        fman = json.loads((fetched / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BenchmarkError(f"manifest unreadable: {e}")
    if not isinstance(fman.get("long_history"), dict):
        raise BenchmarkError("the fetched folder is not a long-history fetch (no long_history record)")
    sfiles = sman.get("files")
    if not isinstance(sfiles, dict) or not sfiles:
        raise BenchmarkError("the committed manifest lists no files")
    for name, e in sfiles.items():
        if not (stored / name).exists() or sha256((stored / name).read_bytes()) != e.get("sha256"):
            raise BenchmarkError(f"{name}: the committed file is missing or does not match its manifest sha256")
    add = {}
    for name, e in (fman.get("files") or {}).items():
        if e.get("history") != "long" or not name.endswith(LONG_SUFFIX + ".csv") or Path(name).name != name:
            raise BenchmarkError(f"{name}: not a long-history file")
        data = (fetched / name).read_bytes()
        if sha256(data) != e.get("sha256"):
            raise BenchmarkError(f"{name}: does not match the fetched manifest sha256")
        if name in sfiles or (stored / name).exists():
            raise BenchmarkError(f"{name}: already committed - a committed file is never overwritten")
        pts = {b["date"]: b["tri"] for b in read_csv(fetched / name)}
        idx = str(e.get("index_name", "")).upper()
        for oname, oe in sfiles.items():
            if str(oe.get("index_name", "")).upper() != idx or "total return" not in str(oe.get("kind", "")).lower():
                continue
            for b in read_csv(stored / oname):
                v = pts.get(b["date"])
                if v is not None and b.get("tri") and abs(b["tri"] / v - 1) > LONG_TOLERANCE:
                    raise BenchmarkError(f"{name}: {b['date']} disagrees with {oname} ({v} vs {b['tri']}, above 0.01%)")
        add[name] = (data, e)
    if not add:
        raise BenchmarkError("the long-history fetch holds no files")
    man = json.loads(sraw)
    for name, (_, e) in add.items():
        man["files"][name] = e
    # MB-1: a second long fetch (e.g. `--only` one new index) must not drop the record of the first: `files` lists
    # EVERY long file (benchmark rules check each is listed), `fetched_files` this fetch's, `earlier` the old records
    old = man.get("long_history") if isinstance(man.get("long_history"), dict) else None
    old_files = list((old or {}).get("files") or [])
    man["long_history"] = {**fman["long_history"], "files": sorted(set(old_files) | set(add)),
                           "fetched_files": sorted(add), "retrieved_at_ist": fman.get("retrieved_at_ist"),
                           "validation": validation, "failures": fman.get("failures") or {},
                           "previous_manifest_sha256": sha256(sraw)}
    if old:
        man["long_history"]["earlier"] = list(old.pop("earlier", None) or []) + [old]
    if run_id:
        man["long_history"]["github_run_id"] = str(run_id)
    written = []
    try:
        for name, (data, _) in add.items():
            (stored / name).write_bytes(data)
            written.append(name)
        (stored / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    except OSError:
        for name in written:
            (stored / name).unlink(missing_ok=True)
        (stored / "manifest.json").write_bytes(sraw)
        raise
    return man


def renew(stored: Path, fetched: Path) -> tuple[dict, list[str]]:
    """Last audit 1, LA04-2: the hand route without `start` puts freshly read 5-year files in place of the committed ones, old values
    included (niftyindices corrected one, so the weekly append-only job refuses). Every long file and its record stay. Nothing is written
    when a fetched or a long file does not match its sha256, or when a committed 5-year file is not in the fetch.
    -> (new manifest, what to know): a long file that no longer agrees with its 5-year file is left out by every reader (D110 (9))."""
    stored, fetched = Path(stored), Path(fetched)
    try:
        sman = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
        fman = json.loads((fetched / "manifest.json").read_text(encoding="utf-8"))
        files, new, notes = {}, {}, []
        for name, e in sman["files"].items():
            long = e.get("history") == "long"
            if not long and name not in fman["files"]:
                raise BenchmarkError(f"{name}: not in the fetch")
            e = e if long else fman["files"][name]
            data = ((stored if long else fetched) / name).read_bytes()
            if sha256(data) != e.get("sha256"):
                raise BenchmarkError(f"{name}: does not match its manifest sha256")
            files[name] = e
            if not long:
                new[name] = data
        for name, e in files.items():
            if e.get("history") != "long":
                continue
            pts = {b["date"]: b["tri"] for b in read_csv(stored / name)}
            for five in new:
                if str(files[five].get("index_name", "")).upper() != str(e.get("index_name", "")).upper() \
                        or "total return" not in str(files[five].get("kind", "")).lower():
                    continue
                off = [b["date"] for b in read_csv(fetched / five)
                       if b.get("tri") and pts.get(b["date"]) and abs(b["tri"] / pts[b["date"]] - 1) > LONG_TOLERANCE]
                if off:
                    notes.append(f"{name}: {len(off)} day(s) differ from the new {five} (first {off[0]}), so this index has only its 5 years "
                                 "until the long file is fetched again")
    except (OSError, ValueError, KeyError, AttributeError) as e:
        raise BenchmarkError(f"nothing renewed: {type(e).__name__}: {e}") from e
    man = {**fman, "files": files, "failures": {k: v for k, v in (fman.get("failures") or {}).items() if f"{k}.csv" in new}}
    if "long_history" in sman:
        man["long_history"] = sman["long_history"]
    for name, data in new.items():
        (stored / name).write_bytes(data)
    (stored / "manifest.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return man, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="niftyindices.com benchmarks (TRI + NIFTY 50 price)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    d.add_argument("--out", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--out", required=True)
    f.add_argument("--discovery", required=True)
    f.add_argument("--today", default=None)
    f.add_argument("--start", type=long_start, default=None,
                   help="MB-4b long history: TRI series only, from this date, into new <key>_long.csv files")
    f.add_argument("--only", type=parse_only, default=None,
                   help="MB-1: with --start, fetch exactly these TRI series (comma keys; may name PROBE_ONLY_SERIES)")
    v = sub.add_parser("validate")
    v.add_argument("--dir", default=str(OUT_DIR))
    v.add_argument("--mcp-index-dir", default=None, help="index/ folder of a market-data checkout")
    v.add_argument("--start", type=long_start, default=None, help="check a long-history fetch folder")
    v.add_argument("--only", type=parse_only, default=None, help="MB-1: with --start, the series fetched with --only")
    m = sub.add_parser("merge-long")
    m.add_argument("--stored", default=str(OUT_DIR))
    m.add_argument("--fetched", required=True)
    m.add_argument("--validation", required=True, help="JSON written by `validate --start`")
    m.add_argument("--run-id", default=None)
    n = sub.add_parser("renew", help="put a new 5-year fetch in place of the committed files; the long files stay")
    n.add_argument("--stored", default=str(OUT_DIR))
    n.add_argument("--fetched", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "renew":
        try:
            man, notes = renew(Path(a.stored), Path(a.fetched))
        except BenchmarkError as e:
            print(f"REFUSED: {e}")
            return MERGE_REFUSED_RC
        print(f"renewed: {', '.join(sorted(k for k, e in man['files'].items() if e.get('history') != 'long'))}; the long files stay")
        for x in notes:
            print(f"::warning::{x}")
        return 0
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
        # the default call stays exactly as before (MB-4b: the long option is passed only when given)
        if a.only and not a.start:
            print("--only needs --start (a long-history fetch)")
            return 2
        man = (cmd_fetch(Path(a.out), disc, today, http, start=a.start, only=a.only) if a.start
               else cmd_fetch(Path(a.out), disc, today, http))
        (Path(a.out) / "fetch_requests.json").write_text(json.dumps(http.log, indent=1) + "\n", encoding="utf-8")
        for k, e in man["files"].items():
            print(f"{k}: rows {e['rows']} {e['first_date']}..{e['last_date']} sha256 {e['sha256']} url {e['source_url']}")
        for k, e in man["failures"].items():
            print(f"{k}: FAILED {e}")
        # B4-9: only a REQUIRED series failing makes the exit non-zero; an OPTIONAL series (never required, see
        # OPTIONAL_SERIES) is recorded in failures but must not stop the four required files from being committed
        # (long history: the required ones are the three TRI of SERIES)
        need = set(a.only) if a.only else (set(SERIES) & set(long_series() if a.start else SERIES))
        return 0 if not (set(man["failures"]) & need) else 2
    if a.cmd == "merge-long":
        try:
            validation = json.loads(Path(a.validation).read_text(encoding="utf-8"))
            man = merge_long(Path(a.stored), Path(a.fetched), validation, a.run_id)
        except (OSError, ValueError, BenchmarkError) as e:
            print(f"REFUSED: {e}")
            return MERGE_REFUSED_RC
        for n in man["long_history"]["files"]:
            e = man["files"][n]
            print(f"merged {n}: rows {e['rows']} published_from {e['published_from']} (requested "
                  f"{e['requested_from']}) .. {e['last_date']} sha256 {e['sha256']}")
        return 0
    res = validate_dir(Path(a.dir), Path(a.mcp_index_dir) if a.mcp_index_dir else None, long_from=a.start,
                       only=a.only if a.start else None)
    print(json.dumps(res, indent=1))
    return 0 if res["ok"] else 4


if __name__ == "__main__":
    sys.exit(main())
