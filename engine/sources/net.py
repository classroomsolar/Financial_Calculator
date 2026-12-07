"""Minimal stdlib HTTP with retries. Honest User-Agent; no impersonation, no proxies.

Retries only failures that can be temporary: network errors, timeouts, HTTP 429 and 5xx.
A 4xx (other than 429) means "you are not allowed / wrong URL" and is raised at once.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request

USER_AGENT = "Financial_Calculator-research/1.0 (private personal research)"


class HttpError(Exception):
    """A request failed after all retries (or failed permanently)."""


def request(url: str, *, data: bytes | None = None, headers: dict | None = None,
            timeout: float = 45.0, retries: int = 3, backoff: float = 2.0,
            sleep=time.sleep, opener=None) -> tuple[int, dict, str]:
    """Return (status, headers, body_text). Raises HttpError."""
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    open_ = opener or urllib.request.urlopen
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
        try:
            with open_(req, timeout=timeout) as r:
                return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                raise HttpError(f"{url}: {last}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < retries:
            sleep(backoff * (2 ** attempt))
    raise HttpError(f"{url}: failed after {retries + 1} attempts ({last})")
