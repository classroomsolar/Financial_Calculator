"""Small stdlib HTTP client for the reader: bytes in, bytes out, retries, honest User-Agent.

Same rules as engine/sources/net.py, plus what the AI API and Google document:
  * retried: network errors, timeouts, HTTP 408, 409, 429, 5xx and 529 (overloaded);
  * a `retry-after` header (seconds) is honoured, capped at max_retry_after;
  * an `x-should-retry: false` header stops retrying at once;
  * a 429 whose body names the spend cap (error_code enforced_spend_limit_reached) is not retried;
  * any other 4xx is raised at once (wrong key, no access, bad request).
`opener` and `sleep` are injectable so tests never touch the network.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

USER_AGENT = "Financial_Calculator-research/1.0 (private personal research; newspaper reader)"
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


class HttpError(Exception):
    def __init__(self, msg: str, status: int | None = None, body: bytes = b""):
        super().__init__(msg)
        self.status, self.body = status, body


def _short_error(body: bytes) -> str:
    """'type: message' from an API error body, without echoing anything long."""
    try:
        err = json.loads(body.decode("utf-8", "replace")).get("error", {})
        if isinstance(err, dict):
            return f"{err.get('type', '?')}: {str(err.get('message', ''))[:160]}"
        return str(err)[:160]
    except (ValueError, AttributeError):
        return ""


def request(url: str, *, data: bytes | None = None, headers: dict | None = None, method: str | None = None,
            timeout: float = 60.0, retries: int = 3, backoff: float = 2.0, max_retry_after: float = 120.0,
            sleep=time.sleep, opener=None) -> tuple[int, dict, bytes]:
    """Return (status, headers lower-cased, body bytes) or raise HttpError."""
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    open_ = opener or urllib.request.urlopen
    last = "no attempt"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs,
                                     method=method or ("POST" if data is not None else "GET"))
        wait = backoff * (2 ** attempt)
        try:
            with open_(req, timeout=timeout) as r:
                return r.status, {k.lower(): v for k, v in dict(r.headers).items()}, r.read()
        except urllib.error.HTTPError as e:
            body = e.read() if hasattr(e, "read") else b""
            rh = {k.lower(): v for k, v in dict(e.headers or {}).items()}
            last = f"HTTP {e.code} {_short_error(body)}".strip()
            if e.code not in RETRY_STATUS or rh.get("x-should-retry", "").lower() == "false" \
                    or b"enforced_spend_limit_reached" in body:
                raise HttpError(f"{_host(url)}: {last}", e.code, body) from None
            try:
                wait = max(wait, min(float(rh.get("retry-after", 0)), max_retry_after))
            except ValueError:
                pass
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = f"{type(e).__name__}: {str(e)[:120]}"
        if attempt < retries:
            sleep(wait)
    raise HttpError(f"{_host(url)}: failed after {retries + 1} attempts ({last})")


def _host(url: str) -> str:
    """Host and path only - query strings may carry tokens or ids and are never logged."""
    return url.split("?", 1)[0]
