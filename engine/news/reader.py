"""AI reader: every page of a newspaper PDF -> schema-checked facts (AD6, AD14, D17).

Request format checked against the official AI API docs on 7 Dec 2026:
  * POST https://api.anthropic.com/v1/messages with headers x-api-key, anthropic-version,
    content-type: application/json;
  * the PDF goes in a user-message content block {"type": "document", "source": {"type": "base64",
    "media_type": "application/pdf", "data": ...}} placed before the text block;
  * structured output: one tool whose input_schema is the ai_chunk schema, forced with
    tool_choice {"type": "tool", "name": ...}; the reply holds a {"type": "tool_use", "name",
    "input"} block; stop_reason "max_tokens" means the answer was cut off;
  * errors come back as {"type": "error", "error": {"type", "message"}}; 429/5xx/529 are temporary.

How every page gets read: pypdf splits the paper into chunks of `pages_per_chunk` pages; each chunk
is sent as its own small PDF with its absolute page numbers stated. An answer cut off by the token
limit is retried as two half-size chunks (down to one page). Pages the AI does not report in
page_notes are listed as unconfirmed in the run report.

The AI only extracts. Code decides: every item is validated against schema.json one by one;
an item that fails is dropped and the reason logged; page numbers outside the chunk are dropped.
"""
from __future__ import annotations

import base64
import io
import json
import time

from news import netio as http, validate

TOOL_NAME = "record_newspaper_facts"
FATAL_STATUS = {401, 402, 403, 404}
LISTS = ["market_views", "views", "stock_calls", "company_news", "red_flags", "macro_figures"]
ITEM_DEF = {"market_views": "ai_market_view", "views": "ai_view", "stock_calls": "ai_stock_call",
            "company_news": "ai_company_news", "red_flags": "ai_red_flag", "macro_figures": "ai_macro_figure"}

SYSTEM_PROMPT = """You extract facts from pages of an Indian business newspaper for a private research log.
Rules:
1. Read every page you are given, including tables, charts, boxes and small print. Report every page in page_notes.
2. Record only what is printed. Never add, compute, round, convert or infer a number, a date, a name or a view.
   Copy prices and figures exactly as printed into the *_text fields (e.g. "Rs 1,250", "1,240-1,260", "6.5%").
3. Use the absolute page numbers stated in the instructions, not the position inside this excerpt.
4. Stock calls: one entry per company per recommendation (BUY/SELL/HOLD/ACCUMULATE/REDUCE/ADD/BOOK_PROFIT/AVOID,
   otherwise OTHER, with action_text as printed). Name the expert and the firm when printed, otherwise null.
5. Red flags: fraud or forensic findings, regulator orders (SEBI, RBI, ED and others), auditor resignation,
   qualified audit opinion, debt default or rating downgrade, promoter pledge increase, promoter exit or large sale,
   insolvency or NCLT action, plant shutdown or major accident, guidance cut; anything else adverse is "other"
   with other_text. Set below_investment_grade_or_default and alleged_by_regulator only when the page says so.
6. Views: record whatever the page discusses - the overall market, sectors, commodities, policy, macro, currency,
   rates, global markets or themes. A view is never a stock call.
7. summary: your own words, at most 40 words, never more than 8 words in a row copied from the paper.
8. Use null for anything not printed. Use empty lists when a page has nothing of that kind.
9. Do not judge, recommend or add opinions of your own."""


# ---------------------------------------------------------------- PDF helpers (pypdf)
def page_count(pdf_bytes: bytes) -> int:
    from pypdf import PdfReader
    return len(PdfReader(io.BytesIO(pdf_bytes)).pages)


def page_texts(pdf_bytes: bytes) -> dict[int, str]:
    """1-based page number -> extracted text ('' when the page is a scanned image or unreadable)."""
    from pypdf import PdfReader
    out = {}
    for i, page in enumerate(PdfReader(io.BytesIO(pdf_bytes)).pages, start=1):
        try:
            out[i] = page.extract_text() or ""
        except Exception:      # a broken page must not stop the run; it counts as no text
            out[i] = ""
    return out


def extract_pages(pdf_bytes: bytes, first: int, last: int) -> bytes:
    """Pages first..last (1-based, inclusive) as a new PDF."""
    from pypdf import PdfReader, PdfWriter
    reader, writer = PdfReader(io.BytesIO(pdf_bytes)), PdfWriter()
    for i in range(first - 1, last):
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- one API call
def build_request(chunk_pdf: bytes, *, paper: str, paper_name: str, date: str, first: int, last: int,
                  total: int, ai_cfg: dict) -> dict:
    tool = {"name": TOOL_NAME,
            "description": "Record every fact found on these newspaper pages, following the schema exactly.",
            "input_schema": validate.inline("ai_chunk")}
    note = (f"This excerpt is {paper_name} ({paper}) dated {date}, pages {first} to {last} of {total}. "
            f"Page 1 of the excerpt is page {first} of the paper; report absolute page numbers {first}-{last}. "
            f"Call {TOOL_NAME} once with everything on these pages.")
    return {"model": ai_cfg["model"], "max_tokens": int(ai_cfg["max_tokens"]), "system": SYSTEM_PROMPT,
            "tools": [tool], "tool_choice": {"type": "tool", "name": TOOL_NAME},
            "messages": [{"role": "user", "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.standard_b64encode(chunk_pdf).decode("ascii")}},
                {"type": "text", "text": note}]}]}


class ReplyError(Exception):
    """The API answered, but not with a usable tool call."""


class Truncated(ReplyError):
    """stop_reason max_tokens: the answer was cut off; retry with fewer pages."""


def parse_reply(body: bytes) -> dict:
    """Messages API reply -> the tool input dict. Raises ReplyError / Truncated."""
    try:
        msg = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReplyError(f"reply is not JSON ({type(e).__name__})") from None
    if not isinstance(msg, dict):
        raise ReplyError("reply is not a JSON object")
    if msg.get("type") == "error":
        err = msg.get("error") or {}
        raise ReplyError(f"API error {err.get('type', '?')}: {str(err.get('message', ''))[:160]}")
    if msg.get("stop_reason") == "max_tokens":
        raise Truncated("answer cut off at max_tokens")
    for block in msg.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == TOOL_NAME:
            if not isinstance(block.get("input"), dict):
                raise ReplyError("tool_use input is not an object")
            return block["input"]
    raise ReplyError(f"no {TOOL_NAME} tool_use block (stop_reason {msg.get('stop_reason')!r})")


def call_api(request_doc: dict, api_key: str, ai_cfg: dict, *, opener=None, sleep=time.sleep) -> dict:
    headers = {"x-api-key": api_key, "anthropic-version": ai_cfg["anthropic_version"],
               "content-type": "application/json"}
    _, _, body = http.request(ai_cfg["url"], data=json.dumps(request_doc).encode("utf-8"), headers=headers,
                              timeout=float(ai_cfg.get("timeout_s", 600)), retries=int(ai_cfg.get("retries", 4)),
                              backoff=float(ai_cfg.get("backoff_s", 5.0)),
                              max_retry_after=float(ai_cfg.get("max_retry_after_s", 120)),
                              sleep=sleep, opener=opener)
    return parse_reply(body)


# ---------------------------------------------------------------- checking one chunk's answer
def check_chunk(answer: dict, first: int, last: int) -> tuple[dict, list[str], set[int]]:
    """Validate the AI answer item by item. -> (kept items by list, drop reasons, pages confirmed)."""
    drops: list[str] = []
    kept = {k: [] for k in LISTS}
    top = {k: answer.get(k) for k in ["page_notes", *LISTS]}
    extra = [k for k in answer if k not in top]
    if extra:
        drops.append(f"pages {first}-{last}: ignored unexpected top-level field(s) {', '.join(map(str, extra))[:80]}")
    confirmed = set()
    for i, note in enumerate(top["page_notes"] or []):
        errs = validate.validate_def(note, "page_note")
        if errs or not first <= note["page"] <= last:
            drops.append(f"pages {first}-{last}: page_notes[{i}] dropped ({(errs or ['page outside chunk'])[0]})")
            continue
        confirmed.add(note["page"])
    for k in LISTS:
        items = top[k]
        if items is None:
            drops.append(f"pages {first}-{last}: {k} missing from the answer")
            continue
        if not isinstance(items, list):
            drops.append(f"pages {first}-{last}: {k} is not a list")
            continue
        for i, it in enumerate(items):
            errs = validate.validate_def(it, ITEM_DEF[k])
            if not errs and not first <= it["page"] <= last:
                errs = [f"page {it['page']} outside chunk"]
            if errs:
                drops.append(f"pages {first}-{last}: {k}[{i}] dropped ({errs[0]})")
                continue
            kept[k].append(it)
    return kept, drops, confirmed


# ---------------------------------------------------------------- one paper
class Budget:
    """Per-run caps on requests and pages (engine/config/news_reader.json -> ai)."""

    def __init__(self, ai_cfg: dict):
        self.max_requests = int(ai_cfg.get("max_requests_per_run", 120))
        self.max_pages = int(ai_cfg.get("max_pages_per_run", 400))
        self.requests = 0
        self.pages = 0


def read_paper(pdf_bytes: bytes, *, paper: str, paper_name: str, date: str, ai_cfg: dict, budget: Budget,
               call) -> dict:
    """Read every page of one PDF. `call(request_doc) -> tool input` (call_api bound to the key, or a fake).

    -> {"items", "drops", "pages_total", "pages_read", "pages_unconfirmed", "errors", "requests", "ok_chunks"}"""
    total = page_count(pdf_bytes)
    cap = min(total, int(ai_cfg.get("max_pages_per_paper", 120)))
    step = max(1, int(ai_cfg.get("pages_per_chunk", 4)))
    min_step = max(1, int(ai_cfg.get("min_pages_per_chunk", 1)))
    res = {"items": {k: [] for k in LISTS}, "drops": [], "pages_total": total, "pages_read": 0,
           "pages_unconfirmed": [], "errors": [], "requests": 0, "ok_chunks": 0}
    if cap < total:
        res["errors"].append(f"only the first {cap} of {total} pages read (max_pages_per_paper)")
        res["pages_unconfirmed"].extend(range(cap + 1, total + 1))
    queue = [(a, min(a + step - 1, cap)) for a in range(1, cap + 1, step)]
    while queue:
        first, last = queue.pop(0)
        n = last - first + 1
        if budget.requests >= budget.max_requests or budget.pages + n > budget.max_pages:
            res["errors"].append(f"run cap reached before pages {first}-{last}")
            res["pages_unconfirmed"].extend(range(first, last + 1))
            for a, b in queue:
                res["pages_unconfirmed"].extend(range(a, b + 1))
            break
        budget.requests += 1
        res["requests"] += 1
        try:
            req = build_request(extract_pages(pdf_bytes, first, last), paper=paper, paper_name=paper_name,
                                date=date, first=first, last=last, total=total, ai_cfg=ai_cfg)
            answer = call(req)
        except Truncated:
            if n > min_step:
                mid = first + n // 2 - 1
                queue[0:0] = [(first, mid), (mid + 1, last)]
                res["drops"].append(f"pages {first}-{last}: answer cut off, re-read as two halves")
                continue
            res["errors"].append(f"pages {first}-{last}: answer cut off even for {n} page(s)")
            res["pages_unconfirmed"].extend(range(first, last + 1))
            continue
        except ReplyError as e:
            res["errors"].append(f"pages {first}-{last}: {str(e)[:160]}")
            res["pages_unconfirmed"].extend(range(first, last + 1))
            continue
        except http.HttpError as e:
            if e.status in FATAL_STATUS or b"enforced_spend_limit_reached" in (e.body or b""):
                raise          # wrong key, no access, billing or spend cap: stop the run (fail closed)
            res["errors"].append(f"pages {first}-{last}: {str(e)[:160]}")
            res["pages_unconfirmed"].extend(range(first, last + 1))
            continue
        budget.pages += n
        res["ok_chunks"] += 1
        kept, drops, confirmed = check_chunk(answer, first, last)
        for k in LISTS:
            res["items"][k].extend(kept[k])
        res["drops"].extend(drops)
        res["pages_read"] += len(confirmed)
        res["pages_unconfirmed"].extend(p for p in range(first, last + 1) if p not in confirmed)
    res["pages_unconfirmed"] = sorted(set(res["pages_unconfirmed"]))
    return res
