"""Step 2B: AI reader - request shape, reply parsing, retries, chunking, item checks (offline).

API replies are SYNTHETIC files shaped like the documented Messages API replies (docs read 7 Dec 2026).
"""
import base64
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import netio, reader  # noqa: E402
from news.synthetic import FakeOpener, make_pdf  # noqa: E402

FX = Path(__file__).resolve().parent / "fixtures" / "news"
AI = json.loads((Path(__file__).resolve().parents[1] / "config" / "news_reader.json").read_text())["ai"]


def fx(name) -> bytes:
    return (FX / name).read_bytes()


def tool_input(name="reply_tool_use_SYNTHETIC.json"):
    return json.loads(fx(name))["content"][0]["input"]


class Sleeps(list):
    def __call__(self, s):
        self.append(s)


# ---------------------------------------------------------------- request
def test_build_request_shape():
    pdf = make_pdf(["SYNTHETIC a", "SYNTHETIC b"])
    req = reader.build_request(pdf, paper="FE", paper_name="Financial Express", date="2026-12-07",
                               first=5, last=6, total=20, ai_cfg=AI)
    assert req["model"] == AI["model"] and req["max_tokens"] == AI["max_tokens"]
    assert req["tool_choice"] == {"type": "tool", "name": reader.TOOL_NAME}
    assert req["tools"][0]["name"] == reader.TOOL_NAME and req["tools"][0]["input_schema"]["type"] == "object"
    doc, text = req["messages"][0]["content"]
    assert doc["type"] == "document" and doc["source"]["type"] == "base64"
    assert doc["source"]["media_type"] == "application/pdf"
    assert base64.standard_b64decode(doc["source"]["data"]) == pdf
    assert text["type"] == "text" and "pages 5 to 6 of 20" in text["text"]
    assert "temperature" not in req          # removed parameter in the 2026-10-21 API version


def test_call_api_headers_and_body():
    op = FakeOpener([(200, fx("reply_tool_use_SYNTHETIC.json"))])
    got = reader.call_api({"x": 1}, "sk-SYNTHETIC", AI, opener=op, sleep=Sleeps())
    r = op.requests[0]
    assert r.full_url == "https://api.anthropic.com/v1/messages" and r.get_method() == "POST"
    assert r.get_header("X-api-key") == "sk-SYNTHETIC"
    assert r.get_header("Anthropic-version") == AI["anthropic_version"]
    assert r.get_header("Content-type") == "application/json"
    assert json.loads(r.data) == {"x": 1} and "page_notes" in got


# ---------------------------------------------------------------- reply parsing
def test_parse_reply_variants():
    assert reader.parse_reply(fx("reply_tool_use_SYNTHETIC.json"))["page_notes"][0]["page"] == 5
    with pytest.raises(reader.Truncated):
        reader.parse_reply(fx("reply_max_tokens_SYNTHETIC.json"))
    with pytest.raises(reader.ReplyError, match="no record_newspaper_facts"):
        reader.parse_reply(fx("reply_no_tool_SYNTHETIC.json"))
    with pytest.raises(reader.ReplyError, match="overloaded_error"):
        reader.parse_reply(fx("error_overloaded_SYNTHETIC.json"))
    with pytest.raises(reader.ReplyError, match="not JSON"):
        reader.parse_reply(b"<html>busy</html>")


# ---------------------------------------------------------------- retries
def test_retry_on_529_then_success():
    sl = Sleeps()
    op = FakeOpener([(529, fx("error_overloaded_SYNTHETIC.json")), (500, b"{}"),
                     (200, fx("reply_tool_use_SYNTHETIC.json"))])
    assert "stock_calls" in reader.call_api({}, "k", AI, opener=op, sleep=sl)
    assert len(op.requests) == 3 and len(sl) == 2


def test_retry_after_header_is_honoured_and_capped():
    sl = Sleeps()
    op = FakeOpener([(429, b'{"type":"error","error":{"type":"rate_limit_error","message":"slow down"}}',
                      {"retry-after": "37"}), (200, fx("reply_tool_use_SYNTHETIC.json"))])
    reader.call_api({}, "k", {**AI, "backoff_s": 1.0}, opener=op, sleep=sl)
    assert sl == [37.0]
    sl2 = Sleeps()
    op2 = FakeOpener([(429, b"{}", {"retry-after": "9999"}), (200, fx("reply_tool_use_SYNTHETIC.json"))])
    reader.call_api({}, "k", {**AI, "backoff_s": 1.0, "max_retry_after_s": 60}, opener=op2, sleep=sl2)
    assert sl2 == [60.0]


def test_no_retry_on_auth_error_spend_cap_or_should_retry_false():
    for status, body, headers in [(401, fx("error_auth_SYNTHETIC.json"), {}),
                                  (429, fx("error_spend_cap_SYNTHETIC.json"), {}),
                                  (500, b"{}", {"x-should-retry": "false"})]:
        op = FakeOpener([(status, body, headers)])
        with pytest.raises(netio.HttpError) as e:
            reader.call_api({}, "sk-SYNTHETIC", AI, opener=op, sleep=Sleeps())
        assert len(op.requests) == 1 and e.value.status == status
        assert "sk-SYNTHETIC" not in str(e.value)


def test_retries_exhausted_on_network_error():
    sl = Sleeps()
    op = FakeOpener([(TimeoutError("timed out"),)] * (AI["retries"] + 1))
    with pytest.raises(netio.HttpError, match="failed after"):
        reader.call_api({}, "k", AI, opener=op, sleep=sl)
    assert len(sl) == AI["retries"]


# ---------------------------------------------------------------- checking items
def test_check_chunk_drops_bad_items_and_out_of_range_pages():
    kept, drops, confirmed = reader.check_chunk(tool_input(), 5, 6)
    assert len(kept["stock_calls"]) == 1 and kept["stock_calls"][0]["company_text"] == "Alpha Steel"
    joined = " ".join(drops)
    assert "page 9 outside chunk" in joined and "stock_calls[2] dropped" in joined
    assert confirmed == {5, 6}


def test_check_chunk_missing_lists_and_extra_fields():
    kept, drops, confirmed = reader.check_chunk({"page_notes": [{"page": 1, "status": "READ"}], "bogus": 1}, 1, 1)
    assert confirmed == {1} and all(v == [] for v in kept.values())
    assert any("bogus" in d for d in drops) and any("stock_calls missing" in d for d in drops)


# ---------------------------------------------------------------- reading a whole paper
def answer_for(req):
    note = req["messages"][0]["content"][1]["text"]
    import re
    a, b = map(int, re.search(r"pages (\d+) to (\d+)", note).groups())
    return {"page_notes": [{"page": p, "status": "READ"} for p in range(a, b + 1)], "market_views": [], "views": [],
            "stock_calls": [], "company_news": [], "red_flags": [], "macro_figures": []}, (a, b)


def test_every_page_is_read_in_chunks():
    pdf = make_pdf([f"SYNTHETIC page {i}" for i in range(1, 11)])
    seen = []

    def call(req):
        ans, rng = answer_for(req)
        seen.append(rng)
        return ans
    res = reader.read_paper(pdf, paper="FE", paper_name="FE", date="2026-12-07", ai_cfg={**AI, "pages_per_chunk": 4},
                            budget=reader.Budget(AI), call=call)
    assert seen == [(1, 4), (5, 8), (9, 10)]
    assert res["pages_total"] == 10 and res["pages_read"] == 10 and res["pages_unconfirmed"] == []


def test_truncated_answer_is_split_into_halves():
    pdf = make_pdf([f"SYNTHETIC page {i}" for i in range(1, 5)])
    seen = []

    def call(req):
        ans, rng = answer_for(req)
        seen.append(rng)
        if rng[1] - rng[0] + 1 > 1 and rng[0] == 1:
            raise reader.Truncated("cut")
        return ans
    res = reader.read_paper(pdf, paper="FE", paper_name="FE", date="d", ai_cfg={**AI, "pages_per_chunk": 4},
                            budget=reader.Budget(AI), call=call)
    assert seen == [(1, 4), (1, 2), (1, 1), (2, 2), (3, 4)]
    assert res["pages_read"] == 4 and res["pages_unconfirmed"] == []


def test_unreported_pages_and_failed_chunks_are_unconfirmed():
    pdf = make_pdf([f"SYNTHETIC page {i}" for i in range(1, 7)])

    def call(req):
        ans, rng = answer_for(req)
        if rng[0] == 4:
            raise reader.ReplyError("no tool_use block")
        ans["page_notes"] = ans["page_notes"][:-1]          # forgets the last page of the chunk
        return ans
    res = reader.read_paper(pdf, paper="FE", paper_name="FE", date="d", ai_cfg={**AI, "pages_per_chunk": 3},
                            budget=reader.Budget(AI), call=call)
    assert res["pages_unconfirmed"] == [3, 4, 5, 6] and res["ok_chunks"] == 1 and res["errors"]


def test_fatal_api_error_stops_the_run():
    pdf = make_pdf(["SYNTHETIC"])

    def call(req):
        raise netio.HttpError("api: HTTP 401", 401)
    with pytest.raises(netio.HttpError):
        reader.read_paper(pdf, paper="FE", paper_name="FE", date="d", ai_cfg=AI, budget=reader.Budget(AI), call=call)


def test_run_caps_stop_reading():
    pdf = make_pdf([f"SYNTHETIC page {i}" for i in range(1, 9)])
    budget = reader.Budget({**AI, "max_requests_per_run": 1})
    res = reader.read_paper(pdf, paper="FE", paper_name="FE", date="d", ai_cfg={**AI, "pages_per_chunk": 4},
                            budget=budget, call=lambda r: answer_for(r)[0])
    assert res["pages_read"] == 4 and res["pages_unconfirmed"] == [5, 6, 7, 8]
    assert any("run cap" in e for e in res["errors"])


def test_page_texts_and_scanned_page():
    texts = reader.page_texts(make_pdf(["SYNTHETIC words here", None]))
    assert "SYNTHETIC words here" in texts[1] and texts[2].strip() == ""
    assert reader.page_count(reader.extract_pages(make_pdf(["a", "b", "c"]), 2, 3)) == 2


def test_fake_opener_raises_like_urllib():
    import urllib.error
    with pytest.raises(urllib.error.HTTPError):
        FakeOpener([(503, b"x")])(type("R", (), {"full_url": "u"})())
    assert io  # keep import used
