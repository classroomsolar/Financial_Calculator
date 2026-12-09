"""SYNTHETIC newspaper data for `session_mode.py dry-run` and the tests. Never market evidence.

* make_pdf(): a tiny valid PDF written with the stdlib (Helvetica text, one block per page; a page
  given as None has no text layer, like a scanned image). Built in memory at run time - no PDF
  file is ever stored in the repo.
* write_day(): a fake Drive download for one day into a temp folder: FE (plus an exact duplicate
  upload), ET, BS in TWO parts (page 2 is a 'scanned' page in the second file), Mint only
  yesterday as a PDF (ignored: not today) and today on the TEXT ROUTE only (`Mint <date>.pdf.txt`, the
  plain text a session saves for a Drive file over 10 MB; about 3 text sections, so Mint is PARTIAL),
  one SYNTHETIC magazine (an extra source, code MAG1, W6), one unrelated file uploaded yesterday
  (ignored), and drive_files.json with upload times.
* session_facts(): what a reading session would write for that day (session_input), from a fixed
  table keyed by (paper, paper page). It plants one summary copied from the page (must be removed
  by the copy check) and one over-long summary (must be trimmed).
* SYNTHETIC_MASTER: a fictional symbol master (SYN* symbols) used only by the dry run.
All companies and experts here are fictional.
"""
from __future__ import annotations

import copy
import datetime as dt
import io
import json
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
FILLER = ("\nFiller line one: this synthetic page carries about as many printed characters as a real page does."
          "\nFiller line two: it is fictional text used only to exercise the offline reader tools.")
COPIED = ("the board of alpha steel approved a large expansion of its rolling mill capacity "
          "in the eastern region this week")
PAGES = {
    "FE": [
        f"{LABEL}{FILLER}\nMarkets: analysts at Example Securities expect the Nifty to stay in a range.\n"
        "Support is seen near 24,800 and resistance near 25,500 this week.\n"
        "Buy Alpha Steel, target Rs 1,250, stop loss Rs 1,080, says R. Example of Example Securities.",
        f"{LABEL}{FILLER}\nCorporate: {COPIED}.\nBeta Bank posted higher quarterly profit on lower provisions.",
        f"{LABEL}{FILLER}\nEconomy: CPI inflation was 4.1% in November, the statistics office said.\n"
        "Banks: lenders may see margin pressure as rates fall, says a sample economist.",
    ],
    "ET": [
        f"{LABEL}{FILLER}\nRed flag: the auditor of Gamma Pharma resigned citing lack of information.\n"
        "Accumulate Delta Power Co., target 1,240-1,260, says Sample Broking.",
        f"{LABEL}{FILLER}\nCommodities: crude oil traded near $82.4 a barrel.\nPSU banks: analysts are positive on credit growth.",
    ],
    "MAG1": [
        f"{LABEL}{FILLER}\nSample Money Weekly: copper prices are seen firm on supply worries, says a sample analyst.\n"
        "Buy Omega Cement, target Rs 2,400, says S. Sample of Sample Capital.",
    ],
    "BS": [
        f"{LABEL}{FILLER}\nOmega Cement and an unlisted firm Zeta Widgets signed a supply pact.\n"
        "Infrastructure: spending is seen rising, says a sample analyst.",
        None,   # a 'scanned' page: no text layer
    ],
}


# Mint on the TEXT ROUTE: plain text with line breaks but no page markers, long enough for about 3 text
# sections of session.text_section_chars (12,000) characters.
MINT_TEXT = (f"{LABEL}\nMint text route (SYNTHETIC): Omega Cement told the exchange that trial runs at its new "
             "grinding unit in the west begin next quarter." + FILLER * 130 + "\n")


def _p(page, **kw):
    return {"page": page, **kw}


def _answers() -> dict:
    """Canned extraction per (paper, paper page) in the shape the schema demands (plus planted copy-check faults)."""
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
        ("MAG1", 1): {
            "views": [_p(1, kind="COMMODITY", subject_text="Copper", stance="BULLISH", **nil,
                         summary="Analyst expects the metal's price to stay firm because supply is tight.")],
            "stock_calls": [_p(1, company_text="Omega Cement", ticker_text=None, action_text="Buy", action="BUY",
                               entry_text=None, target_text="Rs 2,400", stop_loss_text=None, horizon_text=None,
                               expert_name="S. Sample", firm="Sample Capital", call_type="fundamental",
                               summary="Magazine analyst recommends buying the cement maker with a stated target.")],
        },
        ("Mint", 1): {
            "company_news": [_p(1, company_text="Omega Cement", ticker_text=None, category="CAPEX_EXPANSION",
                                sentiment="POSITIVE", summary="Cement maker expects its western unit to begin trials soon.")],
        },
        ("BS", 2): {
            "company_news": [_p(2, company_text="Beta Bank", ticker_text=None, category="OTHER", sentiment="NEUTRAL",
                                summary=" ".join(["A page without a text layer; this summary cannot be checked word for word"] * 3))],
        },
    }


def write_day(pdf_dir: Path, today: dt.date) -> list[dict]:
    """Write the SYNTHETIC PDFs of one day plus drive_files.json into pdf_dir (a temp folder). -> listing."""
    pdf_dir = Path(pdf_dir)
    pdf_dir.mkdir(parents=True, exist_ok=True)
    y = today - dt.timedelta(days=1)
    t0 = f"{today.isoformat()}T00:45"        # 06:15 IST today
    fe = make_pdf(PAGES["FE"])
    files = [
        (f"FE_{today:%d%m%Y}.pdf", fe, t0 + ":00Z"),
        (f"FE_{today:%d%m%Y} (1).pdf", fe, t0 + ":30Z"),                     # exact duplicate upload
        (f"Economic Times {today:%d %b %Y}.pdf", make_pdf(PAGES["ET"]), t0 + ":05Z"),
        ("Business Standard part 1.pdf", make_pdf(PAGES["BS"][:1]), t0 + ":10Z"),
        ("Business Standard part 2.pdf", make_pdf(PAGES["BS"][1:]), t0 + ":20Z"),   # = BS paper page 2
        (f"Mint {y.isoformat()}.pdf", make_pdf([LABEL + "\nyesterday's paper"]), f"{y.isoformat()}T01:00:00Z"),
        ("Sample Money Weekly.pdf", make_pdf(PAGES["MAG1"]), t0 + ":40Z"),               # extra source MAG1
        ("notes.pdf", make_pdf([LABEL + "\nnot a newspaper"]), f"{y.isoformat()}T01:05:00Z"),  # yesterday: ignored
        (f"Mint {today:%d-%m-%Y}.pdf.txt", MINT_TEXT.encode("utf-8"), t0 + ":15Z"),   # TEXT ROUTE (no PDF)
    ]
    listing = []
    for name, blob, created in files:
        (pdf_dir / name).write_bytes(blob)
        if name.endswith(".pdf.txt"):        # the Drive listing names the PDF; the text was saved as <name>.txt
            listing.append({"name": name[:-4], "createdTime": created, "route": "text"})
        else:
            listing.append({"name": name, "createdTime": created})
    (pdf_dir / "drive_files.json").write_text(json.dumps(listing), encoding="utf-8")
    return listing


def session_facts(manifest: dict) -> dict:
    """The session_input a careful reader would write for the SYNTHETIC day in `manifest`."""
    answers = _answers()
    out = {"date": manifest["date"], "papers": {}}
    for e in manifest["papers"]:
        if e["status"] != "FOUND":
            continue
        chunk = {"page_notes": [], "market_views": [], "views": [], "stock_calls": [], "company_news": [],
                 "red_flags": [], "macro_figures": []}
        for page in range(1, e["pages_readable"] + 1):
            ans = copy.deepcopy(answers.get((e["paper"], page), {}))
            chunk["page_notes"].append({"page": page, "status": "READ" if ans else "NO_RELEVANT_CONTENT"})
            for k, v in ans.items():
                chunk[k].extend(v)
        out["papers"][e["paper"]] = chunk
    return out
