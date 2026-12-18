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
from urllib.parse import urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import benchmarks  # noqa: E402
from sources import net  # noqa: E402

PAGE = "https://www.amfiindia.com/ter-of-mf-schemes"
KEYWORDS = ("/api/", "api.", "ajax", "fetch(", "axios", "XMLHttpRequest", ".aspx", "TER", "ter-", "Ter", "expense")
SCRIPT_RE = re.compile(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", re.I)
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


def discover(http, page: str = PAGE, max_scripts: int = 25) -> dict:
    rep = {"page": page, "page_http": None, "scripts": [], "urls": [], "hits": []}
    try:
        st, body = http.request(page, note="AMFI TER page")
    except net.HttpError as e:
        rep["error"] = str(e)[:300]
        return rep
    html = body.decode("utf-8", "replace")
    rep.update(page_http=st, page_bytes=len(body), page_head=html[:400])
    rep["urls"] += sorted(set(URLISH_RE.findall(html)))[:80]
    rep["hits"] += hits(html, page)
    for u in scripts(html, page)[:max_scripts]:
        try:
            st, b = http.request(u, note="page script")
        except net.HttpError as e:
            rep["scripts"].append({"url": u, "error": str(e)[:200]})
            continue
        t = b.decode("utf-8", "replace")
        rep["scripts"].append({"url": u, "http": st, "bytes": len(b)})
        rep["urls"] += sorted(set(URLISH_RE.findall(t)))[:60]
        rep["hits"] += hits(t, u, per_kw=4)
    rep["urls"] = list(dict.fromkeys(rep["urls"]))
    return rep


def try_url(http, url: str) -> dict:
    try:
        st, b = http.request(url, note="candidate TER data endpoint")
    except net.HttpError as e:
        return {"url": url, "error": str(e)[:300]}
    return {"url": url, "http": st, "bytes": len(b), "head": b[:3000].decode("utf-8", "replace")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AMFI TER page discovery (G050, G231); logs only")
    ap.add_argument("--log", default="amfi_ter_log.json")
    ap.add_argument("--try", dest="try_urls", action="append", default=[], help="also GET this URL and log its head")
    a = ap.parse_args(argv)
    http = benchmarks.Http(retries=1)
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
    for t in rep["tried"]:
        print("TRIED", json.dumps(t)[:3500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
