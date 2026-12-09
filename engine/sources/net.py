"""Minimal stdlib HTTP with retries. Honest User-Agent; no impersonation, no proxies.

Retries only failures that can be temporary: network errors, timeouts, a reply cut off part-way
(http.client.IncompleteRead and the other http.client.HTTPException errors; audit 9 Dec 2026, CODE-10:
these used to escape after ONE attempt and crash the caller), HTTP 429 and 5xx.
A 4xx (other than 429) means "you are not allowed / wrong URL" and is raised at once.
Every failure leaves this module as HttpError - never as a raw urllib / http.client / socket error.

Optional body check: with expect_json=True (or a `validate` callable) an HTTP 200 whose body
is not what the caller can use - e.g. an HTML error page or a cut-off JSON from a busy server -
is treated like a temporary failure: retried with the same back-off, then HttpError.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request

USER_AGENT = "Financial_Calculator-research/1.0 (private personal research)"
# Temporary transport failures: retried, then HttpError. http.client.HTTPException covers a body cut off part-way
# (IncompleteRead), a dropped connection (RemoteDisconnected is also a ConnectionError) and a garbled status line.
TRANSIENT = (urllib.error.URLError, TimeoutError, ConnectionError, OSError, http.client.HTTPException)


class HttpError(Exception):
    """A request failed after all retries (or failed permanently)."""


def _check_json(body: str) -> None:
    json.loads(body)


def request(url: str, *, data: bytes | None = None, headers: dict | None = None,
            timeout: float = 45.0, retries: int = 3, backoff: float = 2.0,
            sleep=time.sleep, opener=None, expect_json: bool = False,
            validate=None) -> tuple[int, dict, str]:
    """Return (status, headers, body_text). Raises HttpError.

    expect_json=True: the body must parse as JSON. validate(body) -> raises ValueError (or a
    subclass, e.g. json.JSONDecodeError) when the body is unusable. Either one makes an
    unusable body a retried, temporary failure."""
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    open_ = opener or urllib.request.urlopen
    check = validate or (_check_json if expect_json else None)
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
        try:
            with open_(req, timeout=timeout) as r:
                status, rh, body = r.status, dict(r.headers), r.read().decode("utf-8", "replace")
            if check is not None:
                try:
                    check(body)
                except ValueError as e:
                    last = f"unusable body ({type(e).__name__}: {str(e)[:80]}; starts {body[:40]!r})"
                    if attempt < retries:
                        sleep(backoff * (2 ** attempt))
                    continue
            return status, rh, body
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                raise HttpError(f"{url}: {last}") from e
        except TRANSIENT as e:
            last = f"{type(e).__name__}: {str(e)[:200]}"
        if attempt < retries:
            sleep(backoff * (2 ** attempt))
    raise HttpError(f"{url}: failed after {retries + 1} attempts ({last})")


def get_json(url: str, **kw):
    """GET a URL whose body must be JSON (retried like a temporary failure if not) -> parsed object."""
    return json.loads(request(url, expect_json=True, **kw)[2])
