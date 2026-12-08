"""Source probe for fundamentals and lender types (Step 3A; run on GitHub by fundamentals_probe.yml).

Question it answers: which FREE OFFICIAL source can GitHub's servers actually read for
  * company financials (ROE, ROCE, D/E, OCF, PAT, PE, 5-year PE, promoter pledge),
  * bank / lender ratios (ROA, ROE, gross and net NPA %, CRAR, P/B),
  * lender type (bank / nbfc / insurer / other_financial) of the unresolved financial stocks?

For each candidate in engine/config/fundamentals_sources.json it downloads the URL once per
listed protocol with curl (honest User-Agent; no impersonation, no proxy, no login) and runs the
matching reader from fundamentals_readers.py. It records HTTP status, bytes, parse OK, the
fields the reply really gave, and for lender lists which of the unresolved company names it
contains. It also asks both NSE MCP endpoints for their tool list and runs one sample call each,
listing any field name that looks like a fundamental (PE, EPS, pledge...).

Each run is appended to probe_history.json; probe_table.txt is the readable table. The
workflow pushes both (and small samples of the matched rows) to the 'fundamentals-probe-log'
branch. Nothing here writes engine/inputs/.

  python engine/fundamentals_probe.py --history prev.json --out-dir /tmp/fprobe
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import fundamentals_readers as fr  # noqa: E402

UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions fundamentals probe)"
CONFIG = ENGINE / "config" / "fundamentals_sources.json"
COVERAGE = ENGINE / "config" / "universe" / "classification_coverage.json"
OVERRIDES = ENGINE / "config" / "universe" / "classification_overrides.csv"
UNIVERSE = ENGINE / "config" / "universe" / "nifty500.csv"
MAX_BYTES = 30_000_000


def curl_fetch(url: str, protocol: str, timeout: int = 40) -> dict:
    """One download. -> {http, protocol, bytes, content_type, elapsed_s, curl_exit, error, data(bytes)}."""
    flag = "--http1.1" if protocol == "http1.1" else "--http2"
    with tempfile.NamedTemporaryFile(delete=False) as fh:
        path = fh.name
    t0 = time.monotonic()
    cmd = ["curl", "-sS", "-L", flag, "-A", UA, "--max-time", str(timeout), "--max-filesize", str(MAX_BYTES),
           "-o", path, "-w", "%{http_code} %{http_version} %{size_download} %{url_effective} %{content_type}", url]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15)
        out, err, rc = p.stdout.strip(), p.stderr.strip(), p.returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        out, err, rc = "", f"{type(e).__name__}: {e}", -1
    elapsed = round(time.monotonic() - t0, 2)
    parts = out.split(" ", 4)
    data = Path(path).read_bytes() if os.path.exists(path) else b""
    os.unlink(path)
    final = parts[3] if len(parts) > 3 else url
    return {"http": parts[0] if parts and parts[0] else "ERR", "protocol": parts[1] if len(parts) > 1 else "-",
            "bytes": len(data), "content_type": (parts[4] if len(parts) > 4 else "")[:60],
            "redirected_to": final if final and final != url else None,
            "elapsed_s": elapsed, "curl_exit": rc, "error": err[:200] or None, "data": data}


def lender_names(coverage: Path = COVERAGE, overrides: Path = OVERRIDES, universe: Path = UNIVERSE) -> list[str]:
    """Company names to look for in the regulator lists: the financial stocks whose lender type is
    still unresolved (classification_coverage.json gaps) plus those resolved by a reviewed override
    row, so every probe run re-checks the override evidence from GitHub."""
    names: list[str] = []
    try:
        doc = json.loads(Path(coverage).read_text(encoding="utf-8"))
        names += [g["company_name"] for g in doc.get("gaps", {}).get("financial_type", []) if g.get("company_name")]
    except (OSError, json.JSONDecodeError):
        pass
    try:
        with open(overrides, encoding="utf-8", newline="") as fh:
            syms = {r["symbol"].strip().upper() for r in csv.DictReader(fh)
                    if (r.get("financial_type") or "").strip() not in ("", "none")}
        with open(universe, encoding="utf-8", newline="") as fh:
            names += [r["company_name"] for r in csv.DictReader(fh) if r["symbol"].strip().upper() in syms]
    except (OSError, KeyError):
        pass
    return sorted(set(names))


def try_parse(data: bytes, cand: dict, names: list[str]) -> dict:
    """Run the reader for the candidate's format. -> {parse_ok, fields, detail, matches, parse_error}."""
    fmt = cand["format"]
    res = {"parse_ok": False, "fields": [], "detail": "", "matches": {}, "parse_error": None}
    if not data:
        res["parse_error"] = "empty body"
        return res
    text = data.decode("utf-8", "replace")
    try:
        if fmt == "reachability":
            fr.check_not_human_check(text)
            title = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
            res.update(parse_ok=True, detail=f"page title: {(title.group(1).strip() if title else '-')[:80]}")
        elif fmt == "pdf_magic":
            if not fr.is_pdf(data):
                fr.check_not_human_check(text)
                raise fr.ReadError("reply is not a PDF")
            res.update(parse_ok=True, detail="PDF file received (reachability of the host)")
        elif fmt == "html_links":
            links = fr.html_links(text, cand["url"], cand.get("link_pattern"))
            if cand.get("link_text_pattern"):
                tp = re.compile(cand["link_text_pattern"])
                links = [lk for lk in links if tp.search(lk["text"])]
            res.update(parse_ok=bool(links), detail=f"{len(links)} file link(s): " +
                       "; ".join(f"{lk['text'][:50]} <{lk['url']}>" for lk in links[:12]))
            res["links"] = links[:200]
            if not links:
                res["parse_error"] = "no file links found"
        elif fmt == "html_names":
            body = fr.html_text(text)
            m = fr.find_names(body, names)
            res.update(parse_ok=len(body) > 500, matches=m, detail=f"{len(body)} chars of text; "
                       f"{len(m)}/{len(names)} unresolved lender names found")
            if m:
                res["fields"] = cand.get("gives_if_parsed", [])
        elif fmt == "xlsx_names":
            if data[:2] != b"PK":
                fr.check_not_human_check(text)
                raise fr.ReadError("reply is not an .xlsx file")
            sheets = fr.xlsx_sheets(data)
            all_rows = [r for rows in sheets.values() for r in rows]
            m = fr.find_names(all_rows, names)
            hdr = {}
            for sn, rows in sheets.items():
                i = fr.header_row(rows, ("name",))
                hdr[sn] = rows[i] if i is not None else (rows[0] if rows else [])
            res.update(parse_ok=len(all_rows) > 10, matches=m, headers=hdr,
                       detail=f"sheets {list(sheets)}; {len(all_rows)} rows; {len(m)}/{len(names)} unresolved "
                              f"lender names found")
            if m:
                res["fields"] = cand.get("gives_if_parsed", [])
        else:
            raise fr.ReadError(f"unknown format {fmt}")
    except fr.ReadError as e:
        res["parse_ok"] = False
        res["parse_error"] = str(e)[:160]
    except Exception as e:  # noqa: BLE001 - the probe must always write its report
        res["parse_ok"] = False
        res["parse_error"] = f"{type(e).__name__}: {e}"[:160]
    return res


# ---------------------------------------------------------------- NSE MCP
def mcp_post(url, payload, session=None, timeout=40):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": UA}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers.get("Mcp-Session-Id") or session, r.read().decode("utf-8", "replace")


def _sse_json(body: str):
    text = body.strip()
    if text.startswith("event:") or text.startswith("data:") or "\ndata:" in text:
        data = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = data[-1] if data else text
    return json.loads(text)


def _keys(obj, prefix="") -> set[str]:
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k))
            out |= _keys(v)
    elif isinstance(obj, list):
        for v in obj[:5]:
            out |= _keys(v)
    return out


def probe_mcp(ep: dict, hint: re.Pattern) -> dict:
    t0 = time.monotonic()
    rec = {"id": ep["id"], "url": ep["url"], "http": "ERR", "tools": [], "fundamental_like_tools": [],
           "calls": [], "ok": False, "error": None}
    try:
        st, sid, _ = mcp_post(ep["url"], {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "financial-calculator-fundamentals-probe", "version": "1.0"}}})
        try:
            mcp_post(ep["url"], {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        except Exception:  # noqa: BLE001 - some servers answer 202 with no body
            pass
        st, _, body = mcp_post(ep["url"], {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
        tools = (_sse_json(body).get("result") or {}).get("tools", [])
        rec["http"] = str(st)
        rec["tools"] = [t.get("name") for t in tools]
        rec["fundamental_like_tools"] = [
            {"name": t.get("name"), "description": (t.get("description") or "")[:200]}
            for t in tools if hint.search(t.get("name") or "")]
        for n, call in enumerate(ep.get("sample_calls", []), start=3):
            try:
                _, _, b = mcp_post(ep["url"], {"jsonrpc": "2.0", "id": n, "method": "tools/call",
                                               "params": {"name": call["tool"], "arguments": call["arguments"]}}, sid)
                content = (_sse_json(b).get("result") or {}).get("content") or [{}]
                payload = json.loads(content[0].get("text") or "{}")
                keys = sorted(_keys(payload))
                rec["calls"].append({"tool": call["tool"], "ok": True, "keys": keys,
                                     "fundamental_like_keys": [k for k in keys if hint.search(k)]})
            except Exception as e:  # noqa: BLE001
                rec["calls"].append({"tool": call["tool"], "ok": False, "error": f"{type(e).__name__}: {e}"[:160]})
        rec["ok"] = bool(rec["tools"])
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {e}"[:200]
    rec["elapsed_s"] = round(time.monotonic() - t0, 2)
    return rec


# ---------------------------------------------------------------- run + table
def run_probe(config: dict, names: list[str], fetch=curl_fetch, mcp=probe_mcp) -> tuple[dict, dict]:
    """-> (run record, {sample file name: text})."""
    hint = re.compile(config.get("field_hint_regex") or r"(?i)pe|pledge")
    rows, samples = [], {}
    for cand in config.get("candidates", []):
        for proto in cand.get("probe", ["http1.1"]):
            r = fetch(cand["url"], proto)
            data = r.pop("data", b"")
            parsed = try_parse(data, cand, names) if str(r["http"]).startswith("2") else \
                {"parse_ok": False, "fields": [], "detail": "", "matches": {}, "parse_error": "no 2xx reply"}
            rows.append({"source": cand["id"], "url": cand["url"], "field_group": cand["field_group"],
                         "requested": proto, **r, **parsed})
            if parsed.get("matches") and cand["id"] not in samples:
                lines = [f"# {cand['id']} {cand['url']} - rows/lines matching unresolved lender names "
                         f"(public regulator list; only the matched rows are kept)"]
                if parsed.get("headers"):
                    lines.append("# headers: " + json.dumps(parsed["headers"], ensure_ascii=False))
                for nm, hits in sorted(parsed["matches"].items()):
                    for h in hits[:3]:
                        lines.append(json.dumps({"name": nm, "match": h}, ensure_ascii=False))
                samples[cand["id"]] = "\n".join(lines) + "\n"
            elif parsed.get("links") and cand["id"] not in samples:
                samples[cand["id"]] = "".join(json.dumps(lk, ensure_ascii=False) + "\n" for lk in parsed["links"])
            time.sleep(1)
    mcps = [mcp(ep, hint) for ep in config.get("mcp_endpoints", [])]
    run = {"utc": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
           "github_run_id": os.environ.get("GITHUB_RUN_ID"), "event": os.environ.get("GITHUB_EVENT_NAME"),
           "sha": os.environ.get("GITHUB_SHA"), "names_searched": len(names), "rows": rows, "mcp": mcps}
    return run, samples


def summarise(history: dict) -> str:
    runs = history.get("runs", [])
    lines = [f"Fundamentals / lender-type source probe - {len(runs)} run(s) on GitHub Actions. Newest first.", ""]
    for run in reversed(runs):
        lines.append(f"== run {run.get('github_run_id')} | {run.get('utc')} | {run.get('event')} | "
                     f"{str(run.get('sha'))[:7]} | lender names searched: {run.get('names_searched')} (unresolved + reviewed overrides)")
        lines.append(f"{'source':22} {'group':18} {'req':7} {'HTTP':4} {'bytes':>9} {'parse':5} {'secs':>6}  "
                     f"fields given / detail / error")
        for r in run.get("rows", []):
            info = ", ".join(r.get("fields") or []) or "-"
            extra = (r.get("parse_error") or r.get("error") or r.get("detail") or "")[:150]
            if r.get("redirected_to"):
                extra = f"(redirected to {r['redirected_to'][:60]}) " + extra
            lines.append(f"{r['source']:22} {r['field_group']:18} {r['requested']:7} {str(r['http']):4} "
                         f"{r['bytes']:>9} {'OK' if r['parse_ok'] else 'NO':5} {r['elapsed_s']:>6}  "
                         f"[{info}] {extra}")
            if r.get("matches"):
                lines.append("      matched: " + "; ".join(sorted(r["matches"])))
        for m in run.get("mcp", []):
            lines.append(f"MCP {m['id']}: HTTP {m['http']} tools={len(m['tools'])} fundamental-like tools="
                         f"{[t['name'] for t in m['fundamental_like_tools']] or 'none'} {m['error'] or ''}".rstrip())
            for t in m["fundamental_like_tools"]:
                lines.append(f"    {t['name']}: {t['description'][:150]}")
            for c in m.get("calls", []):
                if c.get("ok"):
                    lines.append(f"    call {c['tool']}: keys={len(c['keys'])} fundamental-like keys="
                                 f"{c['fundamental_like_keys'] or 'none'}")
                else:
                    lines.append(f"    call {c['tool']}: FAILED {c.get('error')}")
        lines.append("")
    tally = {}
    for run in runs:
        for r in run.get("rows", []):
            k = (r["source"], r["requested"])
            ok, n = tally.get(k, (0, 0))
            tally[k] = (ok + (1 if r["parse_ok"] else 0), n + 1)
    lines.append("== over all runs (parse OK / runs)")
    for (src, proto), (ok, n) in sorted(tally.items()):
        lines.append(f"{src:22} {proto:7} {ok}/{n}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--history", help="previous probe_history.json (missing = first run)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--config", default=str(CONFIG))
    a = ap.parse_args(argv)
    config = json.loads(Path(a.config).read_text(encoding="utf-8"))
    history = {"runs": []}
    if a.history and Path(a.history).exists():
        try:
            history = json.loads(Path(a.history).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            history = {"runs": [], "note": "previous history unreadable; started again"}
    run, samples = run_probe(config, lender_names())
    history.setdefault("runs", []).append(run)
    out = Path(a.out_dir)
    (out / "samples").mkdir(parents=True, exist_ok=True)
    (out / "probe_history.json").write_text(json.dumps(history, indent=1, ensure_ascii=False), encoding="utf-8")
    table = summarise(history)
    (out / "probe_table.txt").write_text(table, encoding="utf-8")
    for sid, text in samples.items():
        (out / "samples" / f"{sid}.txt").write_text(text, encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
