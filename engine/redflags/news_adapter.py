"""Step 2B facts_file -> the flat newspaper red-flag facts that rules.newspaper_evidence reads (contract C4).

Input: the Step 2B reader's daily `facts_file` (schema_version "news-facts-1.0", kind "newspaper_facts").
For each item in items.red_flags[]:
    type         = fact.type            ("other" -> not a flag: goes to ignored, reason OTHER_TYPE)
    company      = fact.company_text
    symbol       = derived.resolution.nse_symbol   (null -> unresolved; 2D does not re-resolve it)
    hard_event   = derived.hard_event   (rules still decide from the summary text when there is one, AD6)
    paper        = source.paper         (normalised per contract C1: legacy "MINT" -> "Mint")
    page         = source.page          (the PDF page: the key for de-duplication and matching)
    printed_page = source.printed_page  (G262: the paper's own folio of a PDF page, key absent when not seen)
    edition_date = source.date
    summary      = fact.summary
    reader       = "gemini" when source.reader says the Gemini reader read it (GR-2, D96; key absent otherwise)
    copy_check_status = copy_check.status (B1-2, G002: PASS / TRIMMED / UNVERIFIABLE_SCANNED / ...; None when the
                   item has no copy check - rules.newspaper_evidence then treats it as unverified, fail closed)
    id           = id
    source_name  = the paper's display name, or for an extra source (news-facts-1.1, W6: a magazine or
                   other file, code MAG1..MAG9) its name from facts_file.extra_sources[] (key absent for papers)
Only this adapter accepts the legacy "MINT" code; everywhere else the codes are FE, ET, Mint, BS
(rules.PAPERS) plus the extra-source codes MAG1..MAG9 (rules.EXTRA_CODE). 2B code is not imported: the
field paths above are the contract. Both news-facts-1.0 and news-facts-1.1 files are read.
"""
from __future__ import annotations

SCHEMA_VERSION = "news-facts-1.0"
SCHEMA_VERSIONS = ("news-facts-1.0", "news-facts-1.1")
KIND = "newspaper_facts"
LEGACY_PAPERS = {"MINT": "Mint"}


def is_facts_file(doc) -> bool:
    return isinstance(doc, dict) and doc.get("kind") == KIND


def normalise_paper(code):
    """Contract C1: FE, ET, Mint, BS. Legacy "MINT" -> "Mint"; anything else is returned unchanged (and the
    rules then reject it as an invalid newspaper fact)."""
    if not isinstance(code, str):
        return code
    return LEGACY_PAPERS.get(code.strip(), code.strip())


def _ref(paper, date, page, label=None) -> str:
    return f"{paper} {date} {label or 'p.' + str(page)}"


def page_label(src: dict, text_route: set) -> str:
    """'p.14' for a PDF page or a text section cut at a known page, 'sec.16' for a text section whose page is not
    known, 'p.12 (printed)' for a PDF page that also carries the paper's own printed page number (G113, the Gemini
    reader). The same rule as engine/decision/newsfeed.page_label (audit 9 Dec 2026, OPS-08; a test pins both) - the
    field paths are the contract: source.unit, source.printed_page, and for older files the paper's text-route note."""
    page = src.get("page")
    unit = src.get("unit") or ("text_section" if src.get("paper") in text_route else "pdf_page")
    pp = src.get("printed_page")
    known = isinstance(pp, int) and not isinstance(pp, bool) and pp >= 1
    if unit == "text_section":
        return f"p.{pp}" if known else f"sec.{page}"
    return f"p.{pp} (printed)" if known else f"p.{page}"


def printed_page(src: dict, text_route: set):
    """G262: the paper's own printed page number of a PDF-page item (source.printed_page, G113), else None - the
    same rule as engine/decision/newsfeed.printed_page (a test pins both). The flat fact carries it as
    `printed_page` next to page_label; `page` stays the PDF page, the key rules use to de-duplicate and match
    (rules._evidence_key). A text-route section's printed_page is the page it was cut at (OPS-08), not a folio."""
    unit = src.get("unit") or ("text_section" if src.get("paper") in text_route else "pdf_page")
    pp = src.get("printed_page")
    known = isinstance(pp, int) and not isinstance(pp, bool) and pp >= 1
    return pp if known and unit != "text_section" else None


def from_news_facts(doc: dict) -> tuple[list[dict], list[dict]]:
    """2B facts_file -> (flat facts for rules.evaluate, ignored items with a reason).
    Raises ValueError when the document is not a news-facts-1.0 / 1.1 facts_file."""
    if not is_facts_file(doc):
        raise ValueError(f"not a Step 2B facts_file (kind must be {KIND!r})")
    if doc.get("schema_version") not in SCHEMA_VERSIONS:
        raise ValueError(f"unsupported facts_file schema_version {doc.get('schema_version')!r} "
                         f"(this adapter reads {' and '.join(repr(v) for v in SCHEMA_VERSIONS)})")
    extra_names = {x.get("paper"): x.get("name") for x in doc.get("extra_sources") or []
                   if isinstance(x, dict) and x.get("paper")}
    items = doc["items"].get("red_flags") if isinstance(doc.get("items"), dict) else None
    if not isinstance(items, list):
        raise ValueError("facts_file has no items.red_flags list")
    text_route = {x.get("paper") for x in list(doc.get("papers") or []) + list(doc.get("extra_sources") or [])
                  if isinstance(x, dict) and ("TEXT_ROUTE" in (x.get("partial_reasons") or [])
                                              or "text route" in str(x.get("note") or ""))}
    facts, ignored = [], []
    for it in items:
        src = it.get("source") if isinstance(it, dict) else None
        fact = it.get("fact") if isinstance(it, dict) else None
        der = it.get("derived") if isinstance(it, dict) else None
        ident = it.get("id") if isinstance(it, dict) else None
        if not (isinstance(src, dict) and isinstance(fact, dict) and isinstance(der, dict)):
            ignored.append({"source": "newspaper", "source_kind": "newspaper", "id": ident,
                            "reason": "MALFORMED: 2B red-flag item needs source, fact and derived objects"})
            continue
        paper = normalise_paper(src.get("paper"))
        label = page_label(src, text_route)
        ref = _ref(paper, src.get("date"), src.get("page"), label)
        typ = fact.get("type")
        if typ == "other":
            ignored.append({"source": "newspaper", "source_kind": "newspaper", "id": ident, "paper": paper,
                            "page": src.get("page"), "edition_date": src.get("date"), "source_ref": ref,
                            "reason": "OTHER_TYPE: the reader typed this item 'other' (not an adverse event type)"})
            continue
        res = der.get("resolution") if isinstance(der.get("resolution"), dict) else {}
        flat = {"id": ident, "type": typ, "company": fact.get("company_text"), "symbol": res.get("nse_symbol"),
                "hard_event": der.get("hard_event") is True, "paper": paper, "page": src.get("page"),
                "edition_date": src.get("date"), "summary": fact.get("summary"), "resolver": res.get("status"),
                "page_label": label}
        pp = printed_page(src, text_route)
        if pp is not None:                         # G262: the folio beside the label; absent -> the old fact exactly
            flat["printed_page"] = pp
        cc = it.get("copy_check")
        flat["copy_check_status"] = cc.get("status") if isinstance(cc, dict) and cc.get("status") else None
        if str(src.get("reader") or "").strip().lower() == "gemini":          # GR-2 (D96): Gemini items stay SUSPECTED (rules.copy_check_why)
            flat["reader"] = "gemini"
        if paper in extra_names:
            flat["source_name"] = extra_names[paper] or paper
        if not flat["symbol"]:
            detail = res.get("detail")
            flat["unresolved_reason"] = ("2B resolver: " + str(res.get("status") or "UNRESOLVED")
                                         + (f" ({detail})" if detail else ""))
        facts.append(flat)
    return facts, ignored
