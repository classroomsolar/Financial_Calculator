"""SYNTHETIC newspaper data for `run_reader.py --dry-run` and the tests. Never market evidence.

* make_pdf(): a tiny valid PDF written with the stdlib (Helvetica text, one block per page; a page
  given as None has no text layer, like a scanned image). Built in memory at run time - no PDF
  file is ever stored in the repo.
* SyntheticDrive: a fake Drive folder for one day (FE, ET and BS today; Mint only yesterday, so
  Mint shows MISSING; one unrelated file).
* SyntheticAI: answers like the AI API's tool call, from a fixed table keyed by (paper, page).
  It plants one item with a bad enum (must be dropped), one summary copied from the page (must be
  removed by the copy check) and one over-long summary (must be trimmed).
* SYNTHETIC_MASTER: a fictional symbol master (SYN* symbols) used only by the dry run.
All companies and experts here are fictional.
"""
from __future__ import annotations

import base64
import copy
import datetime as dt
import hashlib
import io
import re
from pathlib import Path

LABEL = "SYNTHETIC TEST PAGE - NOT A REAL NEWSPAPER"

SYNTHETIC_MASTER = [
    {"symbol": "SYNALPHA", "company_name": "Alpha Steel Limited", "isin": "SYNTHETIC"},
    {"symbol": "SYNBETA", "company_name": "Beta Bank Ltd.", "isin": "SYNTHETIC"},
    {"symbol": "SYNGAMMA", "company_name": "Gamma Pharma Ltd", "isin": "SYNTHETIC"},
    {"symbol": "SYNDELTA", "company_name": "Delta Power Co. Ltd.", "isin": "SYNTHETIC"},
    {"symbol": "SYNOMEGA", "company_name": "Omega Cement Limited", "isin": "SYNTHETIC"},
]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[str | None]) -> bytes:
    """A minimal PDF 1.4: one Helvetica text block per page; None = page without a text layer."""
    objs: list[bytes] = []
    n_pages = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n_pages))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        if text is None:
            stream = b"0.5 g 50 50 500 700 re f"          # a grey box: looks like a scan, no text
        else:
            lines = [ln for ln in text.splitlines() if ln.strip()] or [" "]
            body = " T* ".join(f"({_esc(ln)}) Tj" for ln in lines)
            stream = f"BT /F1 10 Tf 12 TL 40 800 Td {body} ET".encode("latin-1", "replace")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{num} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


# ---------------------------------------------------------------- page texts (fictional)
COPIED = ("the board of alpha steel approved a large expansion of its rolling mill capacity "
          "in the eastern region this week")
PAGES = {
    "FE": [
        f"{LABEL}\nMarkets: analysts at Example Securities expect the Nifty to stay in a range.\n"
        "Support is seen near 24,800 and resistance near 25,500 this week.\n"
        "Buy Alpha Steel, target Rs 1,250, stop loss Rs 1,080, says R. Example of Example Securities.",
        f"{LABEL}\nCorporate: {COPIED}.\nBeta Bank posted higher quarterly profit on lower provisions.",
        f"{LABEL}\nEconomy: CPI inflation was 4.1% in November, the statistics office said.\n"
        "Banks: lenders may see margin pressure as rates fall, says a sample economist.",
    ],
    "ET": [
        f"{LABEL}\nRed flag: the auditor of Gamma Pharma resigned citing lack of information.\n"
        "Accumulate Delta Power Co., target 1,240-1,260, says Sample Broking.",
        f"{LABEL}\nCommodities: crude oil traded near $82.4 a barrel.\nPSU banks: analysts are positive on credit growth.",
    ],
    "BS": [
        f"{LABEL}\nOmega Cement and an unlisted firm Zeta Widgets signed a supply pact.\n"
        "Infrastructure: spending is seen rising, says a sample analyst.",
        None,   # a 'scanned' page: no text layer
    ],
}


def _p(page, **kw):
    return {"page": page, **kw}


def _answers() -> dict:
    """Canned tool inputs per (paper, page) in the shape the schema demands (plus planted faults)."""
    nil = dict(expert_name=None, firm=None, horizon_text=None)
    return {
        ("FE", 1): {
            "market_views": [_p(1, market_text="Nifty 50", stance="NEUTRAL", levels_text="support 24,800; resistance 25,500",
                                **nil, summary="Example Securities sees the index range-bound this week between the stated levels.")],
            "stock_calls": [_p(1, company_text="Alpha Steel", ticker_text=None, action_text="Buy", action="BUY",
                               entry_text=None, target_text="Rs 1,250", stop_loss_text="Rs 1,080", horizon_text=None,
                               expert_name="R. Example", firm="Example Securities", call_type="other",
                               summary="Brokerage recommends buying the steelmaker with a stated target and stop loss.")],
        },
        ("FE", 2): {
            "company_news": [
                _p(2, company_text="Alpha Steel", ticker_text=None, category="CAPEX_EXPANSION", sentiment="POSITIVE",
                   summary=COPIED.capitalize() + "."),                                  # copied run -> removed
                _p(2, company_text="Beta Bank", ticker_text=None, category="RESULTS", sentiment="POSITIVE",
                   summary=" ".join(["Quarterly profit rose because provisions fell, the bank reported;"] * 6)),  # > 40 words -> trimmed
                _p(2, company_text="Beta Bank", ticker_text=None, category="NOT_A_CATEGORY", sentiment="POSITIVE",
                   summary="Planted invalid item."),                                    # bad enum -> dropped
            ],
        },
        ("FE", 3): {
            "macro_figures": [_p(3, name="CPI inflation", value_text="4.1%", unit_text="% year on year",
                                 period_text="November", summary="Retail inflation figure for November as printed.")],
            "views": [_p(3, kind="SECTOR", subject_text="Banks", stance="BEARISH", **nil,
                         summary="An economist expects lender margins to narrow as interest rates come down.")],
        },
        ("ET", 1): {
            "red_flags": [_p(1, company_text="Gamma Pharma", ticker_text=None, type="auditor_resignation", other_text=None,
                             below_investment_grade_or_default=None, alleged_by_regulator=None,
                             summary="The drugmaker's statutory auditor quit, citing information it did not receive.")],
            "stock_calls": [_p(1, company_text="Delta Power Company", ticker_text=None, action_text="Accumulate",
                               action="ACCUMULATE", entry_text=None, target_text="1,240-1,260", stop_loss_text=None,
                               horizon_text=None, expert_name=None, firm="Sample Broking", call_type="fundamental",
                               summary="Broker suggests adding the power utility gradually, with a target band.")],
        },
        ("ET", 2): {
            "views": [_p(2, kind="COMMODITY", subject_text="Crude oil", stance="NOT_STATED", **nil,
                         summary="Oil price level reported for the day."),
                      _p(2, kind="SECTOR", subject_text="PSU banks", stance="BULLISH", **nil,
                         summary="Analysts expect state-run lenders to gain from loan growth.")],
            "macro_figures": [_p(2, name="Crude oil price", value_text="$82.4", unit_text="per barrel", period_text=None,
                                 summary=None)],
        },
        ("BS", 1): {
            "company_news": [_p(1, company_text="Omega Cement", ticker_text=None, category="OTHER", sentiment="NEUTRAL",
                                summary="The cement maker agreed a supply arrangement with an unlisted firm."),
                             _p(1, company_text="Zeta Widgets", ticker_text=None, category="OTHER", sentiment="NEUTRAL",
                                summary="Unlisted partner in the supply arrangement; stays unresolved.")],
            "views": [_p(1, kind="SECTOR", subject_text="Infrastructure", stance="BULLISH", **nil,
                         summary="Analyst sees public spending on projects going up.")],
        },
        ("BS", 2): {
            "company_news": [_p(2, company_text="Beta Bank", ticker_text=None, category="OTHER", sentiment="NEUTRAL",
                                summary=" ".join(["A page without a text layer; this summary cannot be checked word for word"] * 3))],
        },
    }


class SyntheticAI:
    """Callable like reader.call_api bound to a key: request_doc -> tool input."""

    def __init__(self):
        self.answers = _answers()
        self.requests: list[dict] = []

    def __call__(self, request_doc: dict) -> dict:
        self.requests.append(request_doc)
        note = request_doc["messages"][0]["content"][1]["text"]
        m = re.search(r"\((FE|ET|MINT|BS)\) dated [0-9-]+, pages (\d+) to (\d+)", note)
        paper, first, last = m.group(1), int(m.group(2)), int(m.group(3))
        out = {"page_notes": [], "market_views": [], "views": [], "stock_calls": [], "company_news": [],
               "red_flags": [], "macro_figures": []}
        for page in range(first, last + 1):
            ans = copy.deepcopy(self.answers.get((paper, page), {}))
            out["page_notes"].append({"page": page, "status": "READ" if ans else "NO_RELEVANT_CONTENT"})
            for k, v in ans.items():
                out[k].extend(v)
        return out


class SyntheticDrive:
    """A fake Drive folder for `today`: the same interface run_reader uses for the real one."""

    def __init__(self, today: dt.date):
        y = today - dt.timedelta(days=1)
        created = f"{today.isoformat()}T00:45:00Z"      # 06:15 IST today
        self.blobs = {
            "synFEaaaaaaaaaaaa": make_pdf(PAGES["FE"]),
            "synETbbbbbbbbbbbb": make_pdf(PAGES["ET"]),
            "synBScccccccccccc": make_pdf(PAGES["BS"]),
            "synMINTdddddddddd": make_pdf([LABEL + "\nyesterday's paper"]),
        }
        self.files = [
            {"id": "synFEaaaaaaaaaaaa", "name": f"FE_{today:%d%m%Y}.pdf", "createdTime": created},
            {"id": "synETbbbbbbbbbbbb", "name": f"Economic Times {today:%d %b %Y}.pdf", "createdTime": created},
            {"id": "synBScccccccccccc", "name": "business standard.pdf", "createdTime": created},
            {"id": "synMINTdddddddddd", "name": f"Mint {y.isoformat()}.pdf", "createdTime": f"{y.isoformat()}T01:00:00Z"},
            {"id": "synNOTEeeeeeeeeee", "name": "notes.pdf", "createdTime": created},
        ]
        for f in self.files:
            blob = self.blobs.get(f["id"], b"")
            f.update(mimeType="application/pdf", size=str(len(blob)),
                     md5Checksum=hashlib.md5(blob).hexdigest() if blob else "0" * 32)
        self.downloaded: list[Path] = []

    def list_files(self) -> list[dict]:
        return [dict(f) for f in self.files]

    def download(self, file: dict, dest_dir: Path) -> Path:
        path = Path(dest_dir) / f"{file['id']}.pdf"
        path.write_bytes(self.blobs[file["id"]])
        self.downloaded.append(path)
        return path


def b64_service_account_stub() -> str:
    """A fake key file, base64-encoded like the real secret (no real key material)."""
    import json
    return base64.b64encode(json.dumps({"type": "service_account", "client_email": "reader@example.invalid",
                                        "private_key": "SYNTHETIC-NOT-A-KEY"}).encode()).decode()


class FakeOpener:
    """Stands in for urllib.request.urlopen in tests: replies are (status, body_bytes, headers) in order.

    A status >= 400 is raised as urllib.error.HTTPError, like the real thing."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout=None):
        import urllib.error
        self.requests.append(req)
        if not self.replies:
            raise AssertionError("FakeOpener: no reply left")
        r = tuple(self.replies.pop(0))
        status, body, headers = r[0], (r[1] if len(r) > 1 else b""), (r[2] if len(r) > 2 else {})
        if isinstance(status, Exception):
            raise status
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "error", headers, io.BytesIO(body))
        return _FakeResponse(status, body, headers)


class _FakeResponse:
    def __init__(self, status, body, headers):
        self.status, self._body, self.headers = status, body, headers

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False
