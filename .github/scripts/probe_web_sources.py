"""NR-1 probe (G130), run on the GitHub runner by probe_sources.yml; prints lines for probe_report.txt.

1. ROBOTS: every site in engine/config/web_sources.json - fetch its robots.txt once (plain request, our own
   user agent), print the HTTP code, the size, the Sitemap lines and the urllib.robotparser verdict for one
   article path per site (the first <link> of the site's direct RSS feed from news_feeds.json, else the
   sample_path in web_sources.json) for our user agent and for '*'. No article page is fetched.
Never fails the job: every error is printed as a FAILED line.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
UA = "Financial_Calculator-research/1.0 (private personal research; GitHub Actions)"


def get(url: str, limit: int = 2_000_000, ua: str = UA) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read(limit), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, b"", ""
    except Exception as e:  # noqa: BLE001 - a probe prints every failure
        return -1, f"{type(e).__name__}: {e}".encode()[:200], ""


def first_link(feed_url: str) -> str | None:
    code, body, _ = get(feed_url)
    if code != 200:
        return None
    for m in re.finditer(rb"<item>.*?<link>\s*(?:<!\[CDATA\[)?\s*(https?://[^<\]\s]+)", body, re.S):
        u = m.group(1).decode("utf-8", "replace")
        if urlsplit(u).path not in ("", "/"):
            return u
    return None


def robots() -> None:
    cfg = json.loads((ROOT / "engine/config/web_sources.json").read_text(encoding="utf-8"))
    sites = cfg["sites"] + cfg.get("feed_hosts", [])
    feeds = {f["id"]: f for f in json.loads((ROOT / "engine/config/news_feeds.json").read_text(encoding="utf-8"))["feeds"]}
    for s in sites:
        sid, rurl = s["id"], s["robots_url"]
        code, body, _ = get(rurl, 500_000)
        text = body.decode("utf-8", "replace") if code == 200 else ""
        sitemaps = [ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.lower().startswith("sitemap:")]
        path = None
        for fid in s.get("rss_feed_ids", []):
            f = feeds.get(fid)
            if f and f.get("route") == "direct":
                path = first_link(f["url"])
                if path:
                    break
        path = path or ("https://" + s["host"] + s.get("sample_path", "/"))
        verdict_ua = verdict_any = "NOT_CHECKED"
        if code == 200:
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(text.splitlines())
            verdict_ua = "ALLOW" if rp.can_fetch(UA, path) else "DISALLOW"
            verdict_any = "ALLOW" if rp.can_fetch("*", path) else "DISALLOW"
        elif code in (401, 403):
            verdict_ua = verdict_any = "ROBOTS_HTTP_%d" % code
        elif code == 404:
            verdict_ua = verdict_any = "NO_ROBOTS_FILE"
        n_dis = sum(1 for ln in text.splitlines() if ln.lower().startswith("disallow:"))
        print(f"ROBOTS_{sid.upper()} | HTTP {code} | {len(body)} bytes | disallow lines {n_dis} | "
              f"our UA {verdict_ua} | '*' {verdict_any} | path {urlsplit(path).path[:120]} | "
              f"sitemaps {len(sitemaps)}: {' '.join(sitemaps[:4])[:400]}")
        # the user-agent groups that name a specific bot (so a reader can see AI / scraper blocks)
        agents = sorted({ln.split(':', 1)[1].strip() for ln in text.splitlines() if ln.lower().startswith('user-agent:')})
        print(f"ROBOTS_{sid.upper()}_AGENTS | {', '.join(agents)[:600]}")
        time.sleep(1)


if __name__ == "__main__":
    for fn in (robots,):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"NR1_PROBE_{fn.__name__.upper()} | FAILED | {type(e).__name__}: {str(e)[:200]}")
    sys.exit(0)
