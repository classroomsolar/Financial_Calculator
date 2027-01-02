"""Source-health probe for the official red-flag sources (run on GitHub Actions by redflag_probe.yml).

For every source in engine/config/redflag_sources.json (enabled or not) and every protocol it
lists (HTTP/1.1, HTTP/2), it downloads the URL once with curl (honest User-Agent, no
impersonation, no proxy), then tries the package's own parser on the reply. It records:
HTTP status, protocol actually used, bytes, item count, newest item date, parse OK, elapsed.
It also asks both NSE MCP endpoints for tools/list and notes any filings/pledge-like tool.

The run is appended to a cumulative history (probe_history.json) and a readable table
(probe_table.txt) is written; the workflow pushes both to the 'redflag-probe-log' branch.
Small samples of each reply (PAN-like codes removed) are kept for building test fixtures.

  python engine/redflags/probe.py --history prev.json --out-dir /tmp/probe_out
"""
from __future__ import annotations

import argparse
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

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from redflags import sources  # noqa: E402

UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions red-flag probe)"
CONFIG = ENGINE / "config" / "redflag_sources.json"
SAMPLE_MAX = 250_000
MCP_HINT = re.compile(r"announce|filing|pledge|encumb|insider|disclos|shareholding|sast|board|circular", re.I)


def curl_fetch(url: str, protocol: str, timeout: int = 30) -> dict:
    """One download with curl. -> {http, protocol, bytes, elapsed_s, curl_exit, error, body}."""
    flag = "--http1.1" if protocol == "http1.1" else "--http2"
    with tempfile.NamedTemporaryFile(delete=False) as fh:
        path = fh.name
    t0 = time.monotonic()
    cmd = ["curl", "-sS", "-L", flag, "-A", UA, "--max-time", str(timeout), "-o", path,
           "-w", "%{http_code} %{http_version} %{size_download}", url]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15)
        out, err, rc = p.stdout.strip(), p.stderr.strip(), p.returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        out, err, rc = "", f"{type(e).__name__}: {e}", -1
    elapsed = round(time.monotonic() - t0, 2)
    parts = out.split()
    try:
        body = Path(path).read_bytes().decode("utf-8", "replace") if os.path.exists(path) else ""
    finally:
        Path(path).unlink(missing_ok=True)
    return {"http": parts[0] if parts else "ERR", "protocol": parts[1] if len(parts) > 1 else "-",
            "bytes": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0, "elapsed_s": elapsed,
            "curl_exit": rc, "error": err[:200] or None, "body": body}


def try_parse(body: str, cfg: dict) -> dict:
    if not body:
        return {"parse_ok": False, "items": 0, "newest_ist": None, "parse_error": "empty body"}
    try:
        items, counts = sources.parse(body, cfg)
    except sources.ReaderError as e:
        return {"parse_ok": False, "items": 0, "newest_ist": None, "parse_error": str(e)[:160]}
    newest = max((i["published_ist"] for i in items), default=None, key=dt.datetime.fromisoformat)
    return {"parse_ok": bool(items), "items": len(items), "newest_ist": newest,
            "parse_error": None if items else f"0 usable items of {counts['items_total']}"}


def sample_text(body: str, cfg: dict) -> str:
    """A small sample of the reply for building test fixtures, without personal data:
    PAN-like codes, e-mail addresses and HTML comments are removed. For the two web pages (IBBI, RBI) only the parsed
    company rows are kept (applicant and insolvency-professional names and addresses are dropped)."""
    if cfg.get("format") in ("ibbi_html", "rbi_html"):
        try:
            items, _ = sources.parse(body, cfg)
        except sources.ReaderError:
            return ""
        return "\n".join(json.dumps({k: i[k] for k in ("title", "link", "published_ist", "subject")}) for i in items) + "\n"
    s = re.sub(r"<!--.*?-->", "", body[:SAMPLE_MAX], flags=re.S)
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[e-mail removed]", s)
    return sources.redact(s)


def mcp_post(url, payload, session=None, timeout=40):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": UA}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
        return r.status, r.headers.get("Mcp-Session-Id") or session, body


def _sse_json(body: str):
    text = body.strip()
    if text.startswith("event:") or text.startswith("data:") or "\ndata:" in text:
        data = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = data[-1] if data else text
    return json.loads(text)


def probe_mcp(ep: dict) -> dict:
    t0 = time.monotonic()
    try:
        st, sid, _ = mcp_post(ep["url"], {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "financial-calculator-redflag-probe", "version": "1.0"}}})
        try:
            mcp_post(ep["url"], {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        except Exception:  # noqa: BLE001 - some servers answer 202 with no body
            pass
        st, _, body = mcp_post(ep["url"], {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
        tools = [t.get("name") for t in (_sse_json(body).get("result") or {}).get("tools", [])]
        hits = [t for t in tools if t and MCP_HINT.search(t)]
        return {"id": ep["id"], "url": ep["url"], "http": str(st), "tools": tools, "filings_like_tools": hits,
                "ok": bool(tools), "error": None, "elapsed_s": round(time.monotonic() - t0, 2)}
    except Exception as e:  # noqa: BLE001 - the probe must always write its report
        return {"id": ep["id"], "url": ep["url"], "http": "ERR", "tools": [], "filings_like_tools": [],
                "ok": False, "error": f"{type(e).__name__}: {e}"[:200], "elapsed_s": round(time.monotonic() - t0, 2)}


def run_probe(config: dict, fetch=curl_fetch, mcp=probe_mcp) -> tuple[dict, dict]:
    """-> (run record, {sample file name: text})."""
    rows, samples = [], {}
    for cfg in config.get("sources", []):
        for proto in cfg.get("probe", ["http1.1"]):
            r = fetch(cfg["url"], proto)
            parsed = try_parse(r["body"], cfg) if str(r["http"]).startswith("2") else \
                {"parse_ok": False, "items": 0, "newest_ist": None, "parse_error": "no 2xx reply"}
            rows.append({"source": cfg["id"], "url": cfg["url"], "requested": proto,
                         **{k: v for k, v in r.items() if k != "body"}, **parsed})
            if parsed["parse_ok"] and cfg["id"] not in samples:
                samples[cfg["id"]] = sample_text(r["body"], cfg)
            time.sleep(1)
    mcps = [mcp(ep) for ep in config.get("mcp_endpoints", [])]
    run = {"utc": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
           "github_run_id": os.environ.get("GITHUB_RUN_ID"), "event": os.environ.get("GITHUB_EVENT_NAME"),
           "sha": os.environ.get("GITHUB_SHA"), "rows": rows, "mcp": mcps}
    return run, samples


def summarise(history: dict) -> str:
    runs = history.get("runs", [])
    lines = [f"Red-flag source probe - {len(runs)} run(s) on GitHub Actions. Newest first.", ""]
    for run in reversed(runs):
        lines.append(f"== run {run.get('github_run_id')} | {run.get('utc')} | {run.get('event')} | {str(run.get('sha'))[:7]}")
        lines.append(f"{'source':28} {'req':7} {'HTTP':5} {'proto':5} {'bytes':>8} {'items':>5} "
                     f"{'newest item (IST)':26} {'parse':5} {'secs':>6}  error")
        for r in run.get("rows", []):
            lines.append(f"{r['source']:28} {r['requested']:7} {str(r['http']):5} {str(r['protocol']):5} "
                         f"{r['bytes']:>8} {r['items']:>5} {str(r['newest_ist'] or '-'):26} "
                         f"{'OK' if r['parse_ok'] else 'NO':5} {r['elapsed_s']:>6}  "
                         f"{(r.get('error') or r.get('parse_error') or '')[:90]}")
        for m in run.get("mcp", []):
            lines.append(f"MCP {m['id']}: HTTP {m['http']} tools={len(m['tools'])} "
                         f"filings-like={m['filings_like_tools'] or 'none'} {m['error'] or ''}".rstrip())
            if m["tools"]:
                lines.append("    tools: " + ", ".join(m["tools"]))
        lines.append("")
    tally = {}
    for run in runs:
        for r in run.get("rows", []):
            k = (r["source"], r["requested"])
            ok, n = tally.get(k, (0, 0))
            tally[k] = (ok + (1 if r["parse_ok"] else 0), n + 1)
    lines.append("== over all runs (parse OK / runs)")
    for (src, proto), (ok, n) in sorted(tally.items()):
        lines.append(f"{src:28} {proto:7} {ok}/{n}")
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
    run, samples = run_probe(config)
    history.setdefault("runs", []).append(run)
    out = Path(a.out_dir)
    (out / "samples").mkdir(parents=True, exist_ok=True)
    (out / "probe_history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")
    table = summarise(history)
    (out / "probe_table.txt").write_text(table, encoding="utf-8")
    for sid, text in samples.items():
        (out / "samples" / f"{sid}.txt").write_text(text, encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
