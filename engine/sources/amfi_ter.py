"""MB-1 (G050, G231): find how AMFI's own 'TER of MF schemes' page loads its data - discovery only.

GitHub only (this sandbox cannot reach amfiindia.com); run by `.github/workflows/benchmarks_probe.yml` (input
`amfi_ter`). It reads the page and its same-site scripts and logs every URL tried, its HTTP result and the code
around words that load data (api, ajax, fetch(, TER, .aspx). With `--try URL` it also GETs that one URL (a data
endpoint the discovery found) and logs its first bytes. Nothing is parsed into a number and nothing is stored in the
repo: a TER enters engine/config/costs_tax.json only as a dated, sourced entry read from a run log by a person and
merged in a reviewed pull request (CLAUDE.md rule 2). Until then the index-fund shadow stays NOT_COMPUTED.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmarks  # noqa: E402
from sources import net  # noqa: E402

PAGE = "https://www.amfiindia.com/ter-of-mf-schemes"
KEYWORDS = ("/api/", "api.", "ajax", "fetch(", "axios", "XMLHttpRequest", ".aspx", "TER", "ter-", "Ter", "expense")
SCRIPT_RE = re.compile(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", re.I)
API_RE = re.compile(r"""["'`]([^"'`\s]{0,80}/api/[A-Za-z0-9_\-./?=&{}$]{1,160})["'`]""")
URLISH_RE = re.compile(r"""["'`](https?://[^"'`\s]{6,200}|/[A-Za-z0-9_\-./]{3,120}(?:api|ter|Ter|TER)[A-Za-z0-9_\-./?=&]{0,120})["'`]""")


def scripts(html: str, base: str) -> list[str]:
    host = urlparse(base).netloc
    out = []
    for s in SCRIPT_RE.findall(html):
        u = urljoin(base, s)
        if urlparse(u).netloc == host and u not in out:
            out.append(u)
    return out


def hits(text: str, source: str, per_kw: int = 6, context: int = 300) -> list[dict]:
    out = []
    for kw in KEYWORDS:
        start, n = 0, 0
        while n < per_kw:
            i = text.find(kw, start)
            if i < 0:
                break
            out.append({"keyword": kw, "in": source, "pos": i,
                        "context": text[max(0, i - context // 2): i + context // 2].replace("\n", " ")})
            start, n = i + len(kw), n + 1
    return out


def api_paths(text: str, source: str, context: int = 500) -> list[dict]:
    """Every quoted string with /api/ in it, with the code around it (how the page builds the request)."""
    out = []
    for m in API_RE.finditer(text):
        i = m.start(1)
        out.append({"path": m.group(1), "in": source,
                    "context": text[max(0, i - context // 2): i + context // 2].replace("\n", " ")})
    return out


def discover(http, page: str = PAGE, max_scripts: int = 70, auto_try: bool = True) -> dict:
    rep = {"page": page, "page_http": None, "scripts": [], "urls": [], "hits": [], "api": [], "auto_tried": []}
    try:
        st, body = http.request(page, note="AMFI TER page")
    except net.HttpError as e:
        rep["error"] = str(e)[:300]
        return rep
    html = body.decode("utf-8", "replace")
    rep.update(page_http=st, page_bytes=len(body), page_head=html[:400])
    rep["urls"] += sorted(set(URLISH_RE.findall(html)))[:80]
    rep["hits"] += hits(html, page)
    rep["api"] += api_paths(html, page)
    slug = urlparse(page).path.strip("/")
    order = sorted(scripts(html, page), key=lambda u: (slug not in u, ))      # the page's own chunk first
    for u in order[:max_scripts]:
        try:
            st, b = http.request(u, note="page script")
        except net.HttpError as e:
            rep["scripts"].append({"url": u, "error": str(e)[:200]})
            continue
        t = b.decode("utf-8", "replace")
        rep["scripts"].append({"url": u, "http": st, "bytes": len(b)})
        rep["urls"] += sorted(set(URLISH_RE.findall(t)))[:60]
        rep["hits"] += hits(t, u, per_kw=4)
        rep["api"] += api_paths(t, u)
    rep["urls"] = list(dict.fromkeys(rep["urls"]))
    if auto_try:   # GET each same-site /api/ path that names TER (no parameters guessed; the log shows the reply)
        base = f"{urlparse(page).scheme}://{urlparse(page).netloc}"
        paths = [a["path"] for a in rep["api"] if re.search(r"ter|expense", a["path"], re.I)
                 and a["path"].startswith("/api/") and "{" not in a["path"] and "$" not in a["path"]]
        for pth in list(dict.fromkeys(paths))[:6]:
            rep["auto_tried"].append(try_url(http, base + pth))
    return rep


def try_url(http, url: str) -> dict:
    try:
        st, b = http.request(url, note="candidate TER data endpoint")
    except net.HttpError as e:
        return {"url": url, "error": str(e)[:300]}
    return {"url": url, "http": st, "bytes": len(b), "head": b[:3000].decode("utf-8", "replace")}


WANT = ("nifty 50 index", "momentum 30", "quality 30")
SITE = "https://www.amfiindia.com"


def _json(b: bytes):
    try:
        return json.loads(b.decode("utf-8", "replace"))
    except ValueError:
        return None


def _rows(doc) -> list[dict]:
    """The data rows of a populate-* reply: the page code reads e[0].data (a list), sometimes nested one level."""
    if isinstance(doc, list) and doc and all(isinstance(r, dict) for r in doc) and "data" not in doc[0]:
        return list(doc)                           # run 50248xxxxxx: populate-ter-month answers a bare list
    first = doc[0] if isinstance(doc, list) and doc else doc
    data = first.get("data") if isinstance(first, dict) else None
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                return [r for r in v if isinstance(r, dict)]
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


CONTEXT_WORDS = ("let eg=", "em=()=>", "populate-ter-month", "getFullYear", "MonthYear", "strCat", "strType")
# run of 18 Dec 2026 (MB-1, 4th probe): the site answers months only for "2026-2027" / "2025-2026" (a TER year);
# "2026", "2025", "2026-27", "2025-26" and "FY2026-27" gave []. The first form that answers is used.
YEAR_FORMS = ("2026-2027", "2025-2026", "2026", "2026-27")


def page_code(http, page: str = PAGE, width: int = 1600) -> list[dict]:
    """The code around CONTEXT_WORDS in the page's own chunk (how it builds the year, month, category and type)."""
    out = []
    try:
        _, body = http.request(page, note="AMFI TER page")
    except net.HttpError as e:
        return [{"error": str(e)[:200]}]
    html = body.decode("utf-8", "replace")
    slug = urlparse(page).path.strip("/")
    texts = [("page", html)]
    for u in [u for u in scripts(html, page) if slug in u][:2]:
        try:
            texts.append((u, http.request(u, note="page chunk")[1].decode("utf-8", "replace")))
        except net.HttpError as e:
            out.append({"in": u, "error": str(e)[:200]})
    for src, t in texts:
        for w in CONTEXT_WORDS:
            i = t.find(w)
            if i >= 0:
                out.append({"in": src.rsplit("/", 1)[-1], "word": w,
                            "context": t[max(0, i - width // 4): i + width].replace("\n", " ")})
    return out


def _meta(doc) -> dict:
    """The paging record of a populate-te-rdata-revised reply (the page code reads n[0].data.meta), or {}."""
    first = doc[0] if isinstance(doc, list) and doc else doc
    data = first.get("data") if isinstance(first, dict) else None
    m = data.get("meta") if isinstance(data, dict) else None
    return m if isinstance(m, dict) else {}


def _meta_int(meta: dict, *keys) -> int | None:
    for k in keys:
        try:
            v = int(meta.get(k))
        except (TypeError, ValueError):
            continue
        if v >= 0:
            return v
    return None


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def index_fund_categories(http, max_categories: int = 8) -> dict:
    """MB-1b (G050): the strCat id of 'Index Funds', read from the page's own category calls (populate-sub-category
    ?type=1 = open-ended, then ?category=<desc> for a category that may hold it); every reply is logged. -> {"ids":
    [SchemeCat_Id ...], "tries": [...]}; no id -> the caller pages through every category (strCat -1)."""
    out = {"ids": [], "tries": []}
    cats = []

    def get(u):
        try:
            st, b = http.request(u, note="TER categories")
        except net.HttpError as e:
            out["tries"].append({"url": u, "error": str(e)[:200]})
            return None
        out["tries"].append({"url": u, "http": st, "head": b[:800].decode("utf-8", "replace")})
        return _json(b)

    def pick(doc):
        for d in _walk(doc):
            desc = " ".join(str(d.get(k) or "") for k in ("SubCat_Desc", "SchemeCat_Desc")).lower()
            if d.get("SchemeCat_Id") not in (None, "") and "index fund" in desc and str(d["SchemeCat_Id"]) not in out["ids"]:
                out["ids"].append(str(d["SchemeCat_Id"]))
            if d.get("SchemeCat_Desc") and d["SchemeCat_Desc"] not in cats:
                cats.append(d["SchemeCat_Desc"])
    pick(get(f"{SITE}/api/populate-sub-category?type=1"))
    if not out["ids"]:
        for c in [c for c in cats if re.search(r"other|index", str(c), re.I)][:max_categories]:
            pick(get(f"{SITE}/api/populate-sub-category?category={quote(str(c))}"))
            if out["ids"]:
                break
    return out


def latest_per_scheme(rows: list[dict]) -> list[dict]:
    """One row per scheme (NSDLSchemeCode, else the name): the one with the newest TER_Date - the TER in force on
    the last date AMFI lists. Every field as served."""
    best = {}
    for r in rows:
        k = r.get("NSDLSchemeCode") or r.get("Scheme_Name")
        if k is None:
            continue
        if k not in best or str(r.get("TER_Date") or "") > str(best[k].get("TER_Date") or ""):
            best[k] = r
    return [best[k] for k in sorted(best, key=lambda k: str(best[k].get("Scheme_Name")))]


def ter_rows(http, years=YEAR_FORMS, combos=(("-1", "-1"), ("All", "All")), page_size: int = 500,
             max_pages: int = 120, pause: float = 0.3, sleep=None) -> dict:
    """MB-1 (G050): the page's own data calls, as its code builds them (run 50247811564): the month list
    /api/populate-ter-month?year=Y, then /api/populate-te-rdata-revised?MF_ID=All&Month=<MonthNumber>&strCat=..
    &strType=..&page=N&pageSize=M for the newest month. strCat / strType: the page's 'All' choices are tried in turn
    (logged). Only rows naming an index fund we track (WANT) are kept, every field as served. Logs only.
    MB-1b (run 50265735051): the server serves at most 100 rows a page whatever pageSize asks and lists one row per
    scheme per TER date, so (1) the 'Index Funds' category id is read first (index_fund_categories) and tried before
    the 'All' choices, (2) pages are read until an empty page, the meta total / page count, or a page shorter than
    the first one (never 'shorter than pageSize'), at most max_pages, and (3) `latest` keeps the newest TER date per
    tracked scheme."""
    import time
    sleep = sleep if sleep is not None else time.sleep
    out = {"months": {}, "month_used": None, "tries": [], "rows": [], "row_fields": None, "latest": []}
    months = []
    for y in years:
        u = f"{SITE}/api/populate-ter-month?year={y}"
        try:
            st, b = http.request(u, note="TER months")
        except net.HttpError as e:
            out["months"][y] = {"error": str(e)[:200]}
            continue
        out["months"][y] = {"http": st, "head": b[:1500].decode("utf-8", "replace")}
        got = _rows(_json(b))
        if got and not months:
            months, out["year_form"] = got, y      # the first year form the site answers with months
    nums = [m for m in months if m.get("MonthNumber")]
    if not nums:
        out["error"] = "no MonthNumber in the month list"
        return out
    def _key(m):
        parts = [int(x) for x in re.findall(r"\d+", str(m.get("MonthNumber")))]
        return sorted(parts, key=lambda x: -x) if parts else [0]       # year first (the 4-digit part), then month
    newest = max(nums, key=_key)
    out["month_used"] = newest
    cats = index_fund_categories(http)
    out["categories"] = cats
    for cat, typ in [(c, "-1") for c in cats["ids"]] + list(combos):
        got, first_n, complete = [], None, False
        for page in range(1, max_pages + 1):
            u = (f"{SITE}/api/populate-te-rdata-revised?MF_ID=All&Month={newest['MonthNumber']}&strCat={cat}"
                 f"&strType={typ}&page={page}&pageSize={page_size}")
            try:
                st, b = http.request(u, note="TER data")
            except net.HttpError as e:
                out["tries"].append({"url": u, "error": str(e)[:200]})
                break
            doc = _json(b)
            rows, meta = _rows(doc), _meta(doc)
            out["tries"].append({"url": u, "http": st, "bytes": len(b), "rows": len(rows),
                                 "meta": meta or None,
                                 "head": b[:600].decode("utf-8", "replace") if page == 1 else None})
            got += rows
            first_n = len(rows) if first_n is None else first_n
            total = _meta_int(meta, "total", "totalRecords", "totalCount", "total_records", "count")
            pages = _meta_int(meta, "totalPages", "total_pages", "lastPage", "last_page", "pageCount")
            if (not rows or (total is not None and len(got) >= total) or (pages is not None and page >= pages)
                    or len(rows) < first_n):
                complete = True
                break
            sleep(pause)
        if got:
            out["row_fields"] = sorted(got[0])
            out["rows_total"] = len(got)
            out["complete"] = complete
            out["rows"] = [r for r in got if any(w in json.dumps(r).lower() for w in WANT)]
            out["latest"] = latest_per_scheme(out["rows"])
            out["combo_used"] = [cat, typ]
            break
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AMFI TER page discovery (G050, G231); logs only")
    ap.add_argument("--log", default="amfi_ter_log.json")
    ap.add_argument("--try", dest="try_urls", action="append", default=[], help="also GET this URL and log its head")
    ap.add_argument("--rows", action="store_true", help="MB-1: read the TER rows of the tracked index funds (logs only)")
    a = ap.parse_args(argv)
    http = benchmarks.Http(retries=1)
    if a.rows:
        code = page_code(http)
        for c in code:
            print("CODE", json.dumps(c)[:2200])
        rep = ter_rows(http)
        rep["requests"] = http.log
        Path(a.log).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
        print("MONTHS", json.dumps(rep["months"])[:3000])
        print("MONTH_USED", json.dumps(rep["month_used"]))
        for t in rep["tries"]:
            print("TRY", json.dumps(t)[:1200])
        print("CATEGORIES", json.dumps(rep.get("categories"))[:3000])
        print("FIELDS", rep.get("row_fields"), "TOTAL", rep.get("rows_total"), "COMPLETE", rep.get("complete"),
              "COMBO", rep.get("combo_used"), "TRACKED_ROWS", len(rep["rows"]))
        for r in rep["latest"]:          # MB-1b: one line per tracked scheme, its newest TER date (every field)
            print("LATEST", json.dumps(r, ensure_ascii=False))
        return 0
    rep = discover(http)
    rep["tried"] = [try_url(http, u) for u in a.try_urls if u.startswith("https://www.amfiindia.com/")
                    or u.startswith("https://portal.amfiindia.com/")]
    rep["requests"] = http.log
    Path(a.log).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: rep.get(k) for k in ("page", "page_http", "page_bytes", "error")}))
    for s in rep["scripts"]:
        print("SCRIPT", json.dumps(s))
    for u in rep["urls"]:
        print("URL", u)
    for h in rep["hits"][:120]:
        print("HIT", h["keyword"], "|", h["in"].rsplit("/", 1)[-1], "|", h["context"])
    for a in rep["api"][:60]:
        print("API", a["path"], "|", a["in"].rsplit("/", 1)[-1], "|", a["context"])
    for t in rep["auto_tried"] + rep["tried"]:
        print("TRIED", json.dumps(t)[:3500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
