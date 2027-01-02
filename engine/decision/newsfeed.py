"""Newspaper facts (Step 2B, branch `news-facts`) -> latest.json 2.1 newspapers, newspaper_views,
market_outlook, sector_views, and the stock calls the scorecard tracks.

Branch layout (engine/news/gemini_import.py): <D>/facts_<D>.json and <D>/run_report_<D>.json.
A missing or late facts file is a STATUS (each paper NOT_RUN or the report's own status), never a crash
and never "no red flags" (PROJECT_MASTER section 13).

Mappings (contract website/data/contract_latest_2_1.json, newspaper_views description):
  stock_calls[]   -> STOCK_CALL (symbol = derived.resolution.nse_symbol, call = fact.action mapped to the
                     contract enum, entry/target/stop_loss = derived parsed SINGLE values)
  market_views[]  -> MARKET_VIEW, and together -> market_outlook (D19: context only)
  views[]         -> SECTOR_VIEW, and the ones mapped to an NSE sector/industry -> sector_views (D19)
  company_news[]  -> COMPANY_NEWS      macro_figures[] -> MACRO
  red_flags[]     -> NOT here: they go through engine/redflags (contract C4) into red_flags.
Extra sources (W6, news-facts-1.1: magazines and other files, codes MAG1..MAG9) are NOT shown in
newspaper_views, market_outlook or sector_views (the latest.json 2.1 contract allows only FE, ET, Mint, BS
there, C1); they reach the engine through the scorecard (calls_from keeps every source), the red-flag
adapter (C4) and the W6 outputs engine/news/stock_layer.py and engine/news/themes.py.
Summaries are the reader's own-words summaries (already copy-checked, 40 words or fewer); items whose
summary was removed by the copy check get a fixed template sentence instead (never paper text).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from decision import calendar as cal, scorecard

PAPERS = ("FE", "ET", "Mint", "BS")
PAPER_NAMES = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
KIND = "newspaper_facts"
SCHEMA = "news-facts-1.1"
SCHEMAS = ("news-facts-1.0", "news-facts-1.1")     # 1.1 (W6) adds extra sources; both are read

# fact.action (2B schema) -> contract call enum; the original is kept in call_text when it differs.
CALL_MAP = {"BUY": "BUY", "SELL": "SELL", "HOLD": "HOLD", "ACCUMULATE": "ACCUMULATE", "REDUCE": "REDUCE",
            "ADD": "ACCUMULATE", "BOOK_PROFIT": "REDUCE", "AVOID": None, "OTHER": None}
# direction for the scorecard (D18): +1 bullish, -1 bearish, 0 not scored
DIRECTION = {"BUY": 1, "ACCUMULATE": 1, "ADD": 1, "SELL": -1, "REDUCE": -1, "BOOK_PROFIT": -1, "AVOID": -1,
             "HOLD": 0, "OTHER": 0}
STANCE_VIEW = {"BULLISH": "POSITIVE", "BEARISH": "NEGATIVE", "NEUTRAL": "NEUTRAL", "MIXED": "NEUTRAL",
               "NOT_STATED": "NEUTRAL"}
MAX_WORDS = 40


def _words(s: str | None, n: int = MAX_WORDS) -> str | None:
    if not s:
        return None
    w = str(s).split()
    return " ".join(w[:n])


TEXT_ROUTE_PREFIX = "text route"           # the note of old Claude-read files starts with it (before 24 Dec 2026)


def text_route_papers(doc: dict | None) -> set:
    """Paper / extra-source codes read on the text route in this facts file (their `page` is a text section)."""
    out = set()
    for p in list((doc or {}).get("papers") or []) + list((doc or {}).get("extra_sources") or []):
        if not isinstance(p, dict):
            continue
        if "TEXT_ROUTE" in (p.get("partial_reasons") or []) or TEXT_ROUTE_PREFIX in str(p.get("note") or ""):
            out.add(p.get("paper"))
    return out


PRINTED_SUFFIX = " (printed)"
# Every page label the engine writes (OPS-08 + G113): 'p.14' (a PDF page, or the page a text-route section was cut
# at), 'sec.16' (a text section, page not known), 'p.12 (printed)' (the paper's own printed folio, read by the Gemini
# reader from the page header of a PDF page). engine/decision/todays_list.PAGE_LABEL_RE uses this pattern.
PAGE_LABEL_PATTERN = r"(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\)"


def _int_page(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def page_label(source: dict | None, text_route: set | frozenset = frozenset()) -> str:
    """How a citation is shown (audit 9 Dec 2026, OPS-08; G113 display, MG-1):
    - a PDF page: 'p.14'; when the item also carries the paper's own printed page number (source.printed_page, read
      by the Gemini reader from the page header, RU-1) it is shown instead, marked: 'p.12 (printed)' - the two
      numbers differ when an advertisement jacket sits in front, so a printed number is never shown as a bare 'p.N';
    - a text-route section: 'p.N' when the page it was cut at is known (source.printed_page - there the Drive
      page-marker line, the same number the PDF route cites, engine/config/news_reader.json OPS-08 note), otherwise
      'sec.16' - a text section is a slice of the Drive text, not a page.
    A file written before the audit has no source.unit: its paper's text-route note decides."""
    s = source or {}
    page = s.get("page")
    unit = s.get("unit") or ("text_section" if s.get("paper") in text_route else "pdf_page")
    pp = s.get("printed_page")
    if unit == "text_section":
        return f"p.{pp}" if _int_page(pp) else f"sec.{page}"
    if _int_page(pp):
        return f"p.{pp}{PRINTED_SUFFIX}"
    return f"p.{page}"


def printed_page(source: dict | None, text_route: set | frozenset = frozenset()) -> int | None:
    """G262: the paper's own printed page number of a PDF-page item (source.printed_page, the Gemini reader, G113),
    else None. It goes on the published item as `printed_page` next to page_label (which then reads
    'p.<printed_page> (printed)'); `page` stays the PDF page - the key for de-duplication and matching. A text-route
    section's printed_page is the page it was cut at (OPS-08), already shown as a plain 'p.N', not a printed folio:
    None. Same rule as engine/redflags/news_adapter.printed_page (a test pins both)."""
    s = source or {}
    unit = s.get("unit") or ("text_section" if s.get("paper") in text_route else "pdf_page")
    pp = s.get("printed_page")
    return pp if unit != "text_section" and _int_page(pp) else None


def _pages(src: dict, text_route) -> dict:
    """The page fields of one published item: page (PDF page, the key), page_label, and printed_page only when the
    paper's own folio is known (G262; absent otherwise, so an item without one is published exactly as before)."""
    out = {"page": src.get("page"), "page_label": page_label(src, text_route)}
    pp = printed_page(src, text_route)
    if pp is not None:
        out["printed_page"] = pp
    return out


_UPGRADE = {}


def _upgraders():
    """The engine's own resolver and sector map (today's code and lists), built once per process."""
    if not _UPGRADE:
        import sys
        eng = Path(__file__).resolve().parents[1]
        if str(eng) not in sys.path:
            sys.path.insert(0, str(eng))
        from news import output as news_output, themes
        from news.resolver import SectorMap, from_config
        cfg = news_output.load_config(eng / "config" / "news_reader.json")
        _UPGRADE["resolver"] = from_config(cfg)
        _UPGRADE["sectors"] = themes.attach_router(SectorMap.from_file(eng.parent / cfg["sector_map"]))
    return _UPGRADE["resolver"], _UPGRADE["sectors"]


def upgrade_doc(doc: dict, resolver=None, sectors=None) -> dict:
    """Re-derive, with TODAY's resolver and sector map, only what the reader's run left open (audit 9 Dec 2026,
    OPS-13 / OPS-14): a company mention with no NSE symbol is resolved again; a SECTOR view left UNMAPPED is mapped
    again. A symbol or a mapping the facts file already has is never changed, and nothing is guessed (the same
    strict rules as the reader's finalize). A facts file stays useful for its whole 30-day life when the alias
    list or the sector words improve. -> {"resolved": n, "still_unresolved": n, "sector_mapped": n,
    "sector_unmapped": n}; also stored in doc["_engine_upgrade"]. SYNTHETIC files are left alone."""
    counts = {"resolved": 0, "still_unresolved": 0, "sector_mapped": 0, "sector_unmapped": 0}
    if not isinstance(doc, dict) or doc.get("synthetic") or "_engine_upgrade" in doc:
        return doc.get("_engine_upgrade", counts) if isinstance(doc, dict) else counts
    try:
        if resolver is None or sectors is None:
            r0, s0 = _upgraders()
            resolver, sectors = resolver or r0, sectors or s0
    except Exception as e:  # noqa: BLE001 - the upgrade is a bonus; a broken list must never stop the run
        doc["_engine_upgrade"] = {**counts, "error": f"{type(e).__name__}: {e}"[:160]}
        return doc["_engine_upgrade"]
    items = doc.get("items") or {}
    for k in ("stock_calls", "company_news", "red_flags"):
        for it in items.get(k) or []:
            d, f = (it or {}).get("derived"), (it or {}).get("fact") or {}
            if not isinstance(d, dict) or not isinstance(d.get("resolution"), dict) or d["resolution"].get("nse_symbol"):
                continue
            new = resolver.resolve(f.get("company_text") or "", f.get("ticker_text"))
            if new.get("nse_symbol"):
                new["detail"] = ("re-resolved by the engine (the reader's run left it unresolved)"
                                 + (f": {new['detail']}" if new.get("detail") else ""))[:200]
                d["resolution"] = new
                counts["resolved"] += 1
            else:
                counts["still_unresolved"] += 1
    for it in items.get("views") or []:
        d, f = (it or {}).get("derived"), (it or {}).get("fact") or {}
        if f.get("kind") != "SECTOR" or not isinstance(d, dict):
            continue
        cur = d.get("nse_industry")
        if isinstance(cur, dict) and cur.get("path"):
            continue
        new = sectors.map(f.get("subject_text") or "")
        if new.get("path"):
            d["nse_industry"] = new
            counts["sector_mapped"] += 1
        else:
            counts["sector_unmapped"] += 1
    doc["_engine_upgrade"] = counts
    return counts


def facts_path(root, day: str) -> Path:
    return Path(root) / day / f"facts_{day}.json"


def report_path(root, day: str) -> Path:
    return Path(root) / day / f"run_report_{day}.json"


def load_day(root, day: str, *, upgrade: bool = True) -> tuple[dict | None, dict | None, str | None]:
    """-> (facts doc or None, run report or None, error). upgrade=True: upgrade_doc() is applied (unresolved
    names and unmapped sector views get today's resolver and sector map; nothing already resolved changes)."""
    if root is None:
        return None, None, "news-facts branch not available to this run"
    fp, rp = facts_path(root, day), report_path(root, day)
    rep = None
    if rp.exists():
        try:
            rep = json.loads(rp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            rep = None
    if not fp.exists():
        return None, rep, f"no facts file for {day} on branch news-facts (reader did not run, failed or was late)"
    try:
        doc = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return None, rep, f"unreadable facts file {fp.name}: {e}"[:200]
    if doc.get("kind") != KIND or doc.get("schema_version") not in SCHEMAS or doc.get("date") != day:
        return None, rep, f"{fp.name} is not a news-facts-1.0 facts file (nor news-facts-1.1) for {day}"
    if not isinstance(doc.get("items"), dict) or not isinstance(doc.get("papers"), list):
        return None, rep, f"{fp.name} has no items/papers"
    if upgrade:
        upgrade_doc(doc)
    return doc, rep, None


RETIRED_STATUSES = ("SECRETS_MISSING",)     # a run that could not read anything (the retired 7 Dec 2026 files): never an edition


def _retired_day(root, day: str) -> bool:
    """True when the day's run report or facts file carries a retired status (G024, D57)."""
    for path in (report_path(root, day), facts_path(root, day)):
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("status") in RETIRED_STATUSES:
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def available_days(root) -> list[str]:
    """Days with a facts file that count as an edition: a day whose run said SECRETS_MISSING is skipped."""
    if root is None or not Path(root).exists():
        return []
    out = []
    for p in Path(root).iterdir():
        if (p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name) and facts_path(root, p.name).exists()
                and not _retired_day(root, p.name)):
            out.append(p.name)
    return sorted(out)


def newspapers_section(day: str, doc: dict | None, rep: dict | None, err: str | None) -> dict:
    src = (doc or {}).get("papers") or (rep or {}).get("papers") or []
    by = {p.get("paper"): p for p in src if isinstance(p, dict)}
    counts = {p: 0 for p in PAPERS}
    for lst in ((doc or {}).get("items") or {}).values():
        for it in lst or []:
            pp = ((it or {}).get("source") or {}).get("paper")
            if pp in counts:
                counts[pp] += 1
    out = []
    for p in PAPERS:
        r = by.get(p)
        if r is None:
            status = "NOT_RUN"
            note = err or "reader did not report this paper"
            out.append({"paper": p, "name": PAPER_NAMES[p], "status": status, "pages_read": 0, "pages_total": None,
                        "items_extracted": 0, "note": _words(note, 60)})
            continue
        row = {"paper": p, "name": PAPER_NAMES[p], "status": r.get("status") or "NOT_RUN",
               "pages_read": int(r.get("pages_read") or 0), "pages_total": r.get("pages_total"),
               "items_extracted": counts[p] if doc else 0, "note": r.get("note")}
        if r.get("pages_unconfirmed"):
            row["pages_unconfirmed"] = list(r["pages_unconfirmed"])
        # additive (audit 9 Dec 2026): present only when the reader's file has them (files from 10 Dec 2026 on)
        if "pages_unreadable" in r:
            row["pages_unreadable"] = int(r.get("pages_unreadable") or 0)
            v = r.get("verify")
            row["verify"] = ({k: v.get(k) for k in ("verified_by", "checked", "fixed", "deleted")}
                             if isinstance(v, dict) else None)
            row["unit"] = r.get("unit") or "pages"
            row["uploaded_at_ist"] = r.get("uploaded_at_ist")
        elif TEXT_ROUTE_PREFIX in str(r.get("note") or ""):
            row["unit"] = "text sections"
        if doc is None and row["status"] in ("READ", "PARTIAL"):        # audit 1 (P2-5): no fact arrived, so nothing was read
            row["status"], row["note"] = "FAILED", (err or "facts file missing")
        out.append(row)
    return {"date": day, "papers": out}


def only_text_route(p: dict) -> bool:
    """A PARTIAL paper whose ONLY reason is the text route (every section read, nothing unreadable, no file
    missing): the normal state for a paper over 10 MB (D33), not a fault (audit 9 Dec 2026, OPS-23)."""
    if (p or {}).get("status") != "PARTIAL":
        return False
    if "partial_reasons" in p:
        # NF-2 (G007 / G003 step 12): PAGES_UNPROVEN is part of the normal text-route state (a text-route file never
        # proves its last page); PAGES_MISSING (a hole in Drive's page markers) is a fault and is not normal.
        rs = list(p.get("partial_reasons") or [])
        return rs[:1] == ["TEXT_ROUTE"] and set(rs) <= {"TEXT_ROUTE", "PAGES_UNPROVEN"}
    note = str(p.get("note") or "")
    return (note.startswith(TEXT_ROUTE_PREFIX) and "file(s) not read" not in note and "NOT READ" not in note
            and "not reported" not in note and "UNREADABLE" not in note and not p.get("pages_unconfirmed"))


def status_entry(day: str, doc, rep, err) -> dict:
    """ok = every paper READ, or PARTIAL only because of the text route (then `detail` says so); stale = some
    paper READ/PARTIAL for another reason; failed = no facts file or no paper read. The engine's own re-resolve
    counts (upgrade_doc) are added when it changed anything; when that second look-up could not run, an ok entry becomes
    stale and the error says so (05-10)."""
    up_err = ((doc or {}).get("_engine_upgrade") or {}).get("error")
    if up_err:
        out = status_entry(day, {**doc, "_engine_upgrade": {}}, rep, err)
        why = f"names and sectors the reader left open were not looked up again: {up_err}"
        return {**out, "status": "stale" if out["status"] == "ok" else out["status"],
                "error": "; ".join(x for x in (out["error"], why) if x)[:400]}
    if doc is not None:
        papers = [p or {} for p in doc.get("papers") or []]
        sts = [p.get("status") for p in papers]
        up = doc.get("_engine_upgrade") or {}
        extra = ({"re_resolved": up.get("resolved", 0), "sector_views_mapped": up.get("sector_mapped", 0)}
                 if (up.get("resolved") or up.get("sector_mapped")) else {})
        if sts and all(s == "READ" for s in sts):
            return {"status": "ok", "error": None, "asof": day, **extra}
        if sts and all(s == "READ" or only_text_route(p) for s, p in zip(sts, papers)):
            n = sum(1 for p in papers if only_text_route(p))
            return {"status": "ok", "error": None, "asof": day, **extra,
                    "detail": f"text route: {n} paper(s) over 10 MB read from the Drive text, every section read "
                              "(pictures and charts not read); reader status PARTIAL for that reason only"}
        if any(s in ("READ", "PARTIAL") for s in sts):
            return {"status": "stale", "error": f"reader status {doc.get('status')} (see newspapers)", "asof": day,
                    **extra}
        return {"status": "failed", "error": f"facts file for {day} has no paper read (reader status "
                                             f"{doc.get('status')})", "asof": day}
    return {"status": "failed", "error": err, "asof": None}


def any_paper_read(section: dict) -> bool:
    return any(p["status"] in ("READ", "PARTIAL") for p in section["papers"])


def _c1(it) -> bool:
    """True for an item from one of the four newspapers (contract C1); False for an extra source (MAG<n>)."""
    return ((it or {}).get("source") or {}).get("paper") in PAPERS


def _num(parsed) -> float | None:
    if isinstance(parsed, dict) and parsed.get("parse") == "SINGLE" and isinstance(parsed.get("value"), (int, float)):
        return float(parsed["value"])
    return None


GEMINI_TRUST_FILE = Path(__file__).resolve().parents[1] / "config" / "news_reader.json"


def gemini_verified_from(path=None) -> str | None:
    """news_reader.json gemini_trust.call_prices_verified_from (an ISO date) or None. Unreadable, missing or not a
    date = None: Gemini call prices stay UNVERIFIED (fail closed)."""
    try:
        v = json.loads(Path(path or GEMINI_TRUST_FILE).read_text(encoding="utf-8"))["gemini_trust"][
            "call_prices_verified_from"]
        return dt.date.fromisoformat(v).isoformat()
    except (OSError, ValueError, KeyError, TypeError):
        return None


def call_price_status(source: dict | None, edition_date: str | None, verified_from: str | None) -> str:
    """OK, or UNVERIFIED for a stock call read by the Gemini reader before its pass mark is met (D96, D106 (3))."""
    if (source or {}).get("reader") != "gemini":
        return "OK"
    return "OK" if verified_from and edition_date and edition_date >= verified_from else "UNVERIFIED"


def _slug(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def source_id(expert, firm, paper) -> str:
    if not expert and not firm:
        return f"unattributed-{paper}"
    return f"{_slug(expert) or 'none'}--{_slug(firm) or 'none'}"


def _summary(it: dict, fallback: str) -> str:
    return _words((it.get("fact") or {}).get("summary")) or fallback


FUTURES = "derivatives"                    # fact.call_type of a futures or options idea (engine/news/schema.json)


def futures_text(row: dict | None) -> str:
    """audit 1 (P9-12): the word behind the call of a futures or options idea, "" for a share call."""
    return " (futures or options)" if (row or {}).get("call_type") == FUTURES else ""


def futures_fields(call_type, summary: str | None) -> dict:
    """The fields of a published call row that is a futures or options idea: its mark, and a summary that says so; {} for a share call."""
    if call_type != FUTURES:
        return {}
    said = re.search(r"\bfutures?\b|\boptions?\b|\bF&O\b", summary or "", re.IGNORECASE)
    return {"call_type": FUTURES, "summary": summary if said else _words(f"Futures or options idea: {summary or ''}".strip())}


# LA09-7: the date a recommendation itself carries, in the reader's own words: "cut its price target to Rs 300 on 23 Oct". A date after
# "after", "since" or "results" is the date of something else.
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_CALL_DATE = re.compile(
    r"\b(?:rat(?:ed|ing)|target|call|cut|lowered|raised|upgraded|downgraded|retained|reiterated|maintained|initiated)\b"
    r"(?:(?!\b(?:after|following|since|until|till|results?|expiry)\b)(?:[^.;!?]|\.(?=\d))){0,140}?\bon\s+"
    r"(?:(?:\d{1,2}\s*[\u2013-]\s*)?(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+" + _MON.replace("(", "(?P<m1>", 1)
    + r"|" + _MON.replace("(", "(?P<m2>", 1) + r"\s+(?P<d2>\d{1,2})(?!\d))(?:,?\s+(?P<y>20\d\d))?", re.I)
OLD_CALL_DAYS = 5


def older_call(fact: dict | None, edition_date: str | None) -> str | None:
    """LA09-7: the date of a recommendation that is at least OLD_CALL_DAYS older than the paper (a table of past calls), else None. It is no
    call of this edition: shown with the paper's other views, never in the experts' record and no reason for a stock."""
    try:
        day = dt.date.fromisoformat(str(edition_date)[:10])
    except ValueError:
        return None
    m = _CALL_DATE.search(str((fact or {}).get("summary") or ""))
    if not m:
        return None
    month = _MONTHS.index((m["m1"] or m["m2"]).lower()[:3]) + 1
    for year in ([int(m["y"])] if m["y"] else [day.year, day.year - 1]):
        try:
            said = dt.date(year, month, int(m["d1"] or m["d2"]))
        except ValueError:
            continue
        if said <= day:                                         # without a year the last such day before the edition counts ...
            old = (day - said).days
            return said.isoformat() if old >= OLD_CALL_DAYS and (m["y"] or old <= 200) else None      # ... unless it is nearer ahead ("on 15 Jan")
    return None


def entry_session(doc: dict, holidays: dict | None) -> str | None:
    """G251 (Dec10, D109, D132): the session the scorecard prices a call at - scorecard.first_session_after_publication
    on the NSE calendar from the edition date (weekends and nse_holidays.json skipped; a year missing from that file
    counts weekdays only, as everywhere, cal module): the edition day if the facts file's generated_at_ist is before
    its 09:15 IST open, else the next session; no or unreadable time -> the session after the edition date."""
    day = str(doc.get("date") or "")[:10]
    try:
        start = dt.date.fromisoformat(day)
    except ValueError:
        return None
    end = start + dt.timedelta(days=40)
    pub = doc.get("generated_at_ist")
    try:
        end = max(end, dt.date.fromisoformat(str(pub)[:10]) + dt.timedelta(days=40))
    except (TypeError, ValueError):
        pass
    calendar, d = [], start
    while d <= end:
        if cal.is_session(d, holidays):
            calendar.append(d.isoformat())
        d += dt.timedelta(days=1)
    return scorecard.first_session_after_publication(calendar, day, pub)


def views_for_day(doc: dict | None, holidays: dict | None = None) -> list[dict]:
    """newspaper_views[] for one facts file (today's). holidays = decision.calendar.load_holidays() (tracked_from)."""
    if holidays is not None and not isinstance(holidays, dict):
        raise TypeError("views_for_day(doc, holidays): the second argument is the NSE holiday dict (G251)")
    if not doc:
        return []
    session = entry_session(doc, holidays)
    trust = gemini_verified_from()
    items = {k: [it for it in (v or []) if _c1(it)] for k, v in doc["items"].items()}
    tr = text_route_papers(doc)

    def lab(src):
        return page_label(src, tr)
    out = []
    for it in items.get("stock_calls") or []:
        f, d, s = it["fact"], it.get("derived") or {}, it["source"]
        sym = ((d.get("resolution") or {}).get("nse_symbol")) or None
        call = CALL_MAP.get(f.get("action"))
        row = {"id": it["id"], "paper": s["paper"], **_pages(s, tr),
               "kind": "STOCK_CALL", "symbol": sym,
               "resolved": sym is not None, "company_text": f.get("company_text"), "call": call,
               "entry": _num(d.get("entry")), "target": _num(d.get("target")), "stop_loss": _num(d.get("stop_loss")),
               "horizon": f.get("horizon_text"), "expert": f.get("expert_name"), "firm": f.get("firm"),
               "source_id": source_id(f.get("expert_name"), f.get("firm"), s["paper"]),
               "summary": _summary(it, f"{s['paper']} {lab(s)}: {f.get('action')} call on "
                                       f"{f.get('company_text')} (summary removed by the copy check)."),
               "tracked_from": (f"VWAP of {session}, the first session after publication"
                                if sym and DIRECTION.get(f.get("action")) and session else None)}
        if call != f.get("action"):
            row["call_text"] = f.get("action")
        if call_price_status(s, doc.get("date"), trust) != "OK":
            row["price_status"], row["tracked_from"] = "UNVERIFIED", None
        if older_call(f, doc.get("date")):
            row["tracked_from"] = None
        futures = futures_fields(f.get("call_type"), row["summary"])
        if futures:
            row.update(futures, tracked_from=None)
        out.append(row)
    for kind, key, subj in (("MARKET_VIEW", "market_views", "market_text"), ("SECTOR_VIEW", "views", "subject_text")):
        for it in items.get(key) or []:
            f, s = it["fact"], it["source"]
            out.append({"id": it["id"], "paper": s["paper"], **_pages(s, tr),
                        "kind": kind, "symbol": None,
                        "resolved": False, "company_text": None, "expert": f.get("expert_name"),
                        "firm": f.get("firm"), "horizon": f.get("horizon_text"),
                        "summary": _summary(it, f"{s['paper']} {lab(s)}: {f.get('stance')} view on "
                                                f"{f.get(subj)}.")})
    for it in items.get("company_news") or []:
        f, d, s = it["fact"], it.get("derived") or {}, it["source"]
        sym = ((d.get("resolution") or {}).get("nse_symbol")) or None
        out.append({"id": it["id"], "paper": s["paper"], **_pages(s, tr),
                    "kind": "COMPANY_NEWS", "symbol": sym,
                    "resolved": sym is not None, "company_text": f.get("company_text"),
                    "summary": _summary(it, f"{s['paper']} {lab(s)}: {f.get('category')} news "
                                            f"({str(f.get('sentiment')).lower()}) about {f.get('company_text')}.")})
    for it in items.get("macro_figures") or []:
        f, s = it["fact"], it["source"]
        out.append({"id": it["id"], "paper": s["paper"], **_pages(s, tr),
                    "kind": "MACRO", "symbol": None,
                    "resolved": False, "company_text": None,
                    "summary": _summary(it, f"{s['paper']} {lab(s)}: {f.get('name')} "
                                            f"{f.get('value_text')} {f.get('period_text') or ''}".strip() + ".")})
    return out


OUTLOOK_SUMMARY_CHARS = 320        # contract market_outlook.summary maxLength (latest21.TEXT_LIMITS["summary"])
OUTLOOK_TAIL = "Context only (D19)."


def _outlook_summary(n_views: int, parts: list[str]) -> str:
    """The outlook summary in whole sentences (audit 9 Dec 2026, WEB-14: the old text was cut at 40 words in the
    middle of its closing sentence, "... on Sensex. Context"). As many of the given view phrases as fit in
    MAX_WORDS words and OUTLOOK_SUMMARY_CHARS characters, the views left out counted as "and N more", then the
    closing sentence. Never ends mid-sentence, so the later character clip in latest21.sanitize never applies."""
    head = f"{n_views} market view(s) today"
    for k in range(len(parts), 0, -1):
        more = n_views - k
        s = f"{head}: " + "; ".join(parts[:k]) + (f"; and {more} more" if more else "") + f". {OUTLOOK_TAIL}"
        if len(s.split()) <= MAX_WORDS and len(s) <= OUTLOOK_SUMMARY_CHARS:
            return s
    return f"{head}. {OUTLOOK_TAIL}"


def market_outlook(doc: dict | None) -> dict | None:
    """D19: combine today's market views into one stance (deterministic, code decides):
    only bullish -> POSITIVE, only bearish -> NEGATIVE, both bullish and bearish (or MIXED) -> CAUTIOUS,
    otherwise NEUTRAL. None when no paper gave a market view."""
    views = [v for v in ((doc or {}).get("items") or {}).get("market_views") or [] if _c1(v)]
    if not views:
        return None
    st = [v["fact"].get("stance") for v in views]
    bull, bear, mixed = st.count("BULLISH"), st.count("BEARISH"), st.count("MIXED")
    stance = ("CAUTIOUS" if (bull and bear) or mixed else "POSITIVE" if bull else "NEGATIVE" if bear else "NEUTRAL")
    papers = [p for p in PAPERS if any(v["source"]["paper"] == p for v in views)]
    parts = [f"{v['source']['paper']} {str(v['fact'].get('stance')).lower().replace('_', ' ')} on "
             f"{v['fact'].get('market_text')}" for v in views[:4]]
    summary = _outlook_summary(len(views), parts)
    drivers = [d for d in (_words(v["fact"].get("summary")) for v in views) if d][:5]
    return {"stance": stance, "summary": summary, "drivers": drivers, "papers": papers}


def sector_views(days: list[tuple[str, dict]], expiry_sessions: int, sessions_since) -> list[dict]:
    """D19 sector views from facts files still inside the expiry window, newest first, one per
    (sector, industry, paper). sessions_since(day) -> NSE sessions elapsed since that edition."""
    out, seen = [], set()
    for day, doc in sorted(days, key=lambda x: x[0], reverse=True):
        left = expiry_sessions - sessions_since(day)
        if left <= 0:
            continue
        tr = text_route_papers(doc)
        for it in (doc.get("items") or {}).get("views") or []:
            if not _c1(it):
                continue
            m = (it.get("derived") or {}).get("nse_industry")
            if not isinstance(m, dict) or not m.get("path"):
                continue
            path = m["path"]
            sector = path[1] if len(path) > 1 else path[0]
            industry = path[2] if len(path) > 2 else None
            key = (sector, industry, it["source"]["paper"])
            if key in seen:
                continue
            seen.add(key)
            f = it["fact"]
            out.append({"sector": sector, "industry": industry, "view": STANCE_VIEW.get(f.get("stance"), "NEUTRAL"),
                        "summary": _summary(it, f"{it['source']['paper']} {day}: {str(f.get('stance')).lower()} view "
                                                f"on {f.get('subject_text')}."),
                        "papers": [it["source"]["paper"]], "expires_after_sessions": left,
                        "edition_date": day, "source_ref": f"{it['source']['paper']} {day} {page_label(it['source'], tr)}"})
    return out


def calls_from(days: list[tuple[str, dict]]) -> list[dict]:
    """Every resolved, directional stock call across facts files (scorecard input). price_status UNVERIFIED = read by
    Gemini before its pass mark: shown, never scored (scorable_calls). A call with an earlier date of its own is left out (older_call)."""
    out = []
    trust = gemini_verified_from()
    for day, doc in sorted(days, key=lambda x: x[0]):
        for it in (doc.get("items") or {}).get("stock_calls") or []:
            f, d, s = it["fact"], it.get("derived") or {}, it["source"]
            if older_call(f, day):
                continue
            out.append({"id": it["id"], "edition_date": day, "paper": s["paper"], "page": s.get("page"),
                        "symbol": ((d.get("resolution") or {}).get("nse_symbol")) or None,
                        "action": f.get("action"), "direction": DIRECTION.get(f.get("action"), 0), "call_type": f.get("call_type"),
                        "price_status": call_price_status(s, day, trust),
                        "expert": f.get("expert_name"), "firm": f.get("firm"),
                        "source_id": source_id(f.get("expert_name"), f.get("firm"), s["paper"]),
                        "target": _num(d.get("target")), "stop_loss": _num(d.get("stop_loss"))})
    return out


def scorable_calls(calls: list[dict]) -> tuple[list[dict], int]:
    """-> (calls the scorecard may price, number held back because their prices are UNVERIFIED). audit 1 (P9-12): a futures or options
    idea is no call on the share (a target for days, on another price) and is in neither."""
    calls = [c for c in calls if c.get("call_type") != FUTURES]
    ok = [c for c in calls if c.get("price_status", "OK") == "OK"]
    return ok, len(calls) - len(ok)


def load_window(root, upto: str, days_back: int, bad: list | None = None) -> list[tuple[str, dict]]:
    """(day, facts doc) for every readable facts file with upto - days_back < day <= upto. The others are added to `bad` as
    "<day>: why" (last audit 1, LA03-1)."""
    lo = (dt.date.fromisoformat(upto) - dt.timedelta(days=days_back)).isoformat()
    out = []
    for d in available_days(root):
        if lo < d <= upto:
            doc, _, err = load_day(root, d)
            if doc is not None:
                out.append((d, doc))
            elif bad is not None:
                bad.append(f"{d}: {err}")
    return out
