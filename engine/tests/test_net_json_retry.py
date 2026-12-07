"""net.request JSON-validating retry (3b) with a fake opener; no network."""
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from sources import mf_nav, net, nse_mcp  # noqa: E402


class Resp:
    def __init__(self, body, status=200):
        self.status, self.headers, self._b = status, {}, body.encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_from(bodies, seen=None):
    it = iter(bodies)

    def op(req, timeout):
        if seen is not None:
            seen.append(req.full_url)
        return Resp(next(it))
    return op


def test_non_json_body_is_retried_then_succeeds():
    sleeps = []
    body = net.request("https://x.invalid", expect_json=True, sleep=sleeps.append,
                       opener=opener_from(["<html>busy</html>", '{"ok": true', '{"ok": true}']))[2]
    assert json.loads(body) == {"ok": True} and sleeps == [2.0, 4.0]


def test_non_json_body_every_time_raises_http_error():
    with pytest.raises(net.HttpError) as e:
        net.request("https://x.invalid", expect_json=True, retries=2, sleep=lambda s: None,
                    opener=opener_from(["<html>a</html>"] * 3))
    assert "unusable body" in str(e.value) and "3 attempts" in str(e.value)


def test_without_flag_body_is_not_checked():
    assert net.request("https://x.invalid", opener=opener_from(["plain text"]))[2] == "plain text"


def test_get_json_helper_and_custom_validator():
    assert net.get_json("https://x.invalid", sleep=lambda s: None,
                        opener=opener_from(["nope", "[1, 2]"])) == [1, 2]

    def needs_ok(body):
        if "ok" not in body:
            raise ValueError("no ok")
    assert net.request("https://x.invalid", validate=needs_ok, sleep=lambda s: None,
                       opener=opener_from(["bad", "ok"]))[2] == "ok"


def test_nse_mcp_retries_garbled_reply(monkeypatch):
    reply = {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {"name": "SYNTHETIC"}}}
    sse_ok = "event: message\ndata: " + json.dumps(reply) + "\n\n"
    bodies = iter(["<html>gateway</html>", sse_ok, ""])           # bad, good SSE, notification reply
    seen = []

    def op(req, timeout):
        seen.append(req.data)
        return Resp(next(bodies))
    real = net.request
    monkeypatch.setattr(net, "request", lambda *a, **k: real(*a, **{**k, "opener": op}))
    c = nse_mcp.NseMcpClient(sleep=lambda s: None)
    assert c.initialize() == {"name": "SYNTHETIC"}
    assert len(seen) == 3                                         # 2 tries for initialize + 1 notification


def test_mfapi_default_get_expects_json_amfi_does_not(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "request", lambda url, **k: calls.append((url, k.get("expect_json"))) or (200, {}, "{}"))
    mf_nav._default_get(mf_nav.MFAPI_BASE + "100001/latest")
    mf_nav._default_get(mf_nav.AMFI_URLS[0])
    assert calls == [(mf_nav.MFAPI_BASE + "100001/latest", True), (mf_nav.AMFI_URLS[0], False)]
