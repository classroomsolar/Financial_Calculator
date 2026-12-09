"""Red-flag rules (D20): keyword rules per event type, negation, hard events, SUSPECTED/CONFIRMED.

Inputs come from two places and are turned into one kind of "evidence":
  * official items from engine/redflags/sources.py (SEBI, RBI, IBBI, NSE RSS if it ever works)
  * newspaper red-flag facts from the Step 2B reader. Their shape is defined HERE (2B code is not
    imported); NEWSPAPER_FACT_EXAMPLE is a SYNTHETIC example:
      {"type": one of scoring.ADVERSE_EVENT_TYPES or "other", "company": str, "symbol": str | None,
       "hard_event": bool, "paper": "FE" | "ET" | "Mint" | "BS", "page": int,
       "edition_date": "YYYY-MM-DD", "summary": own-words text (optional, <= 40 words)}
    Step 2B's daily facts_file (nested source/fact/derived, kind "newspaper_facts") is turned into this
    flat shape by redflags/news_adapter.py (shared Step 2 contract C4). Paper codes are FE, ET, Mint, BS
    (contract C1); only the adapter accepts the legacy "MINT".

Levels (D20):
  SUSPECTED  one newspaper, or an official item that is only a minor or indirect regulatory step
             -> blocks new buys
  CONFIRMED  an official item, OR two different papers, OR one paper reporting a hard event
             -> sell at the next open (Step 3 acts on it)
Hard events (D20): auditor resignation, default / downgrade below investment grade, SEBI/ED action,
insolvency filing, regulator-alleged fraud.

Decisions taken in Step 2D (see the pull request):
  * Negation is scoped. Text is split into clauses at . ; ! ? and at contrast words (but, while, however,
    although, whereas, yet). Inside a clause a general cue ("denies", "withdrawn", "set aside" ...) cancels
    an event only when it sits within NEGATION_WINDOW_WORDS words of that event's keyword, or when the cue
    itself names that event ("no default", "has not resigned"). A cue that names another event never
    cancels this one. Type-specific cues (NEGATION_BY_TYPE) apply to their own type in the whole clause.
    "Withdraws the rating" does not cancel a downgrade to default / below investment grade.
    ("Company denies report of fraud, but its auditor resigned" -> fraud negated, auditor resignation kept.)
  * A negated item never raises a flag and never cancels another item: it is listed in 'ignored'.
  * An unverified report (an exchange or the company "clarifies" / is asked for clarification) is kept,
    but only as SUSPECTED: it blocks buys, never forces a sale, and does not count towards CONFIRMED.
  * D20 (amended 8 Dec 2026, Sir's yes): small official actions (settlement orders, monetary penalties,
    adjudication/penalty orders, show-cause notices, compounding) and orders against a person "in the
    matter of" a company are SUSPECTED unless a strong cue is present: they block buys only.
  * "Manipulation in the scrip of X" by other people is not a red flag about X.
  * Two papers confirm only the SAME event type for the same symbol.
  * AI proposes, code decides (AD6): the newspaper reader's hard_event flag is used only where the
    event type can be hard and no text is available to check it.
  * Headlines (9 Dec 2026, engine/news/feeds.py; source_kind "headline"): an RSS headline from the daily feeds
    with an NSE symbol and a red-flag type is evidence that can only make a flag SUSPECTED (no new buys, check
    before deciding). It never counts towards CONFIRMED and is never a hard event, however many feeds carry it.
"""
from __future__ import annotations

import datetime as dt
import re

from scoring import ADVERSE_EVENT_TYPES

from redflags.sources import IST

PAPERS = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
# Extra sources (W6, 9 Dec 2026): magazines / other files Sir adds to the newspaper folder, codes MAG1..MAG9.
# Design choice W6-E1: an extra source counts as one more publication under D20 exactly like a paper (one
# source = SUSPECTED, two different publications = CONFIRMED, one hard event = CONFIRMED); its evidence is
# source_kind "newspaper" with paper = its code and source = its name.
EXTRA_CODE = re.compile(r"^MAG[1-9]$")


def publication_name(code, given=None) -> str | None:
    """Display name of a paper (C1) or an extra source (its own name, else 'Extra source MAG<n>')."""
    if code in PAPERS:
        return PAPERS[code]
    if isinstance(code, str) and EXTRA_CODE.match(code):
        return (str(given).strip()[:60] if given else None) or f"Extra source {code}"
    return None
SUSPECTED, CONFIRMED = "SUSPECTED", "CONFIRMED"

NEWSPAPER_FACT_EXAMPLE = {   # SYNTHETIC - shape of one red flag from the Step 2B newspaper reader
    "type": "auditor_resignation", "company": "Synthetic Example Industries Limited", "symbol": "SYNTHEX",
    "hard_event": True, "paper": "FE", "page": 5, "edition_date": "2026-12-08",
    "summary": "SYNTHETIC: statutory auditor said to have resigned citing missing information.",
}

LABELS = {
    "fraud_or_forensic": "fraud or forensic-audit finding",
    "sebi_or_regulator_order": "regulator order or action",
    "auditor_resignation": "auditor resignation",
    "qualified_audit_opinion": "qualified or adverse audit opinion",
    "debt_default_or_downgrade": "debt default or rating downgrade",
    "pledge_increase": "promoter pledge created or increased",
    "promoter_exit_or_large_sale": "promoter exit or large stake sale",
    "insolvency_or_nclt": "insolvency or NCLT proceeding",
    "plant_shutdown_or_major_accident": "plant shutdown or major accident",
    "guidance_cut": "guidance cut",
}
assert set(LABELS) == set(ADVERSE_EVENT_TYPES), "keep LABELS in step with scoring.ADVERSE_EVENT_TYPES"

_I = re.IGNORECASE
KEYWORDS = {
    "fraud_or_forensic": [
        r"\bfraud", r"forensic (?:audit|review|investigation)", r"\bsiphon", r"\bembezzl", r"misappropriat",
        r"divert\w* (?:of )?(?:the )?funds", r"diversion of funds", r"fund diversion",
        r"(?:accounting|financial) irregularit", r"fudg\w* (?:of )?(?:the )?(?:accounts|books)", r"round[- ]tripping",
        r"fake invoices", r"money laundering"],
    "sebi_or_regulator_order": [
        r"\b(?:interim|ad[- ]interim|confirmatory|final|adjudication) order", r"\border (?:in the matter of|against|in respect of)",
        r"show[- ]cause notice", r"\bdebar", r"\brestrain\w* from", r"barred from (?:the )?(?:securities|capital) market",
        r"\bimpound", r"\bpenalty\b", r"\bprosecution\b", r"\bconviction\b", r"search and seizure",
        r"enforcement directorate", r"directions? under section 35 ?a\b", r"business restrictions",
        r"cancel\w* (?:the |its )?(?:banking )?(?:licen[cs]e|certificate of registration)",
        r"supersed\w* (?:the )?board", r"attach\w* (?:of )?(?:the )?(?:assets|properties|bank accounts?)",
        r"\bsebi (?:bars|orders|slaps|fines|penalises|penalizes|probe)", r"\bsettlement order", r"monetary penalty"],
    "auditor_resignation": [
        r"auditors?\b[^.;]{0,40}\b(?:resign\w*|quit\w*|step(?:s|ped)? down)",
        r"resignation of (?:the )?(?:statutory |joint |internal )?auditors?"],
    "qualified_audit_opinion": [
        r"qualified (?:audit )?opinion", r"adverse (?:audit )?opinion", r"disclaimer of opinion",
        r"auditors?\b[^.;]{0,30}\bqualif\w*"],
    "debt_default_or_downgrade": [
        r"\bdefault(?:s|ed)?\b", r"\bdefaulter", r"missed (?:an? )?(?:interest|coupon|principal|loan|debt) (?:payment|repayment)",
        r"delay\w* in (?:debt |interest |loan )?(?:servicing|repayment)", r"\bdowngrad", r"rating (?:cut|lowered)",
        r"non[- ]investment grade", r"below investment grade", r"\bjunk\b", r"watch with negative"],
    "pledge_increase": [r"\bpledg", r"\bencumb", r"invocation of pledge"],
    "promoter_exit_or_large_sale": [
        r"promoters?\b[^.;]{0,40}\b(?:sell|sells|sold|offload\w*|exit\w*|stake sale|block deal|trim\w*|dilut\w*)",
        r"(?:stake sale|block deal|offer for sale|\bofs\b) by (?:the )?promoters?"],
    "insolvency_or_nclt": [
        r"insolven", r"\bnclt\b", r"\bcirp\b", r"corporate insolvency", r"\bibc\b", r"bankrupt", r"liquidation",
        r"pre[- ]pack"],
    "plant_shutdown_or_major_accident": [
        r"(?:plant|unit|factory|facility|refinery|mine|operations?)\b[^.;]{0,30}\b(?:shut\w*|clos\w*|halt\w*|suspend\w*)",
        r"\bshut ?down", r"(?:fire|explosion|blast|gas leak|accident)\b[^.;]{0,30}\b(?:plant|unit|factory|facility|refinery|mine)",
        r"(?:major|fatal) (?:accident|fire)"],
    "guidance_cut": [
        r"(?:cut|cuts|lower\w*|reduc\w*|slash\w*|trim\w*|revis\w* down\w*)\b[^.;]{0,30}\bguidance",
        r"guidance\b[^.;]{0,20}\b(?:cut|lowered|reduced|slashed|revised down)", r"profit warning"],
}

# General cues: they cancel an event only within NEGATION_WINDOW_WORDS words of its keyword, or when the cue
# itself names the event (see classify). "clarif*" is NOT a negation: see UNVERIFIED.
NEGATION_WINDOW_WORDS = 6
NEGATION_GENERAL = [
    r"\bno (?:such )?(?:default|downgrade|fraud|resignation|pledge|irregularit\w*|wrongdoing|shutdown)",
    r"\b(?:has|have|had|did|does|is|was) not (?:resigned|defaulted|been involved|committed)",
    r"\bnot (?:resigned|defaulted)", r"\bden(?:y|ies|ied)\b[^.;]{0,25}\b(?:report|allegation|charge|claim|wrongdoing|fraud|rumou?r)",
    r"\brefut\w*", r"\breject\w*\b[^.;]{0,15}\b(?:reports?|allegations?|claims?|rumou?rs?)", r"\bbaseless\b",
    r"\bwithdr[ae]wn?\b", r"\bwithdraws?\b", r"\bstay(?:ed|s)? by (?:the )?sat\b", r"\bsat stays\b", r"\bstayed\b",
    r"\bset aside\b", r"\bquash\w*", r"\brevok\w*", r"\brevocation\b", r"\bexemption order\b", r"\brelease order\b",
    r"completion of recovery", r"\bfalse (?:report|news|claim)",
    r"\bdismiss\w*\b[^.;]{0,30}\b(?:petition|plea|application)", r"\bexonerat\w*", r"\bdisposed of\b",
]
NEGATION_BY_TYPE = {
    "debt_default_or_downgrade": [r"\bupgrad\w*", r"\breaffirm\w*", r"outlook (?:revised|changed) to (?:positive|stable)",
                                  r"no (?:delay|default)"],
    "pledge_increase": [r"release of (?:the )?pledge", r"pledge (?:released|revoked|reduced)", r"\brevocation of",
                        r"reduc\w* (?:the )?pledge", r"zero pledge", r"pledge[- ]free", r"\bno pledge"],
    "promoter_exit_or_large_sale": [r"promoters?\b[^.;]{0,30}\b(?:buy\w*|bought|rais\w*|increas\w*|hik\w*|acquir\w*)",
                                    r"no plans? to sell", r"not selling"],
    "insolvency_or_nclt": [r"voluntary liquidation", r"nclt\b[^.;]{0,30}\b(?:approv\w*|sanction\w*)\b[^.;]{0,30}"
                           r"\b(?:merger|amalgamation|scheme|demerger|arrangement)", r"settle\w* with (?:the )?(?:operational |financial )?creditors?"],
    "plant_shutdown_or_major_accident": [r"\bresum\w*", r"\brestart\w*", r"\breopen\w*", r"(?:planned|maintenance|annual) shut ?down",
                                         r"no (?:major )?impact"],
    "guidance_cut": [r"(?:rais\w*|maintain\w*|reiterat\w*|retain\w*)\b[^.;]{0,20}\bguidance",
                     r"guidance\b[^.;]{0,15}\b(?:raised|maintained|unchanged|retained)"],
    "sebi_or_regulator_order": [r"\bexemption\b"],
}
# A general cue whose own text names one of these events applies to that event only.
CUE_NAMES = {
    "fraud_or_forensic": r"fraud|irregularit|wrongdoing|siphon|diversion|forensic",
    "sebi_or_regulator_order": r"wrongdoing",
    "debt_default_or_downgrade": r"default|downgrad",
    "auditor_resignation": r"resign",
    "pledge_increase": r"pledg",
    "plant_shutdown_or_major_accident": r"shut ?down",
    "insolvency_or_nclt": r"insolven|bankrupt",
}
WITHDRAW_CUE = r"withdr[ae]w"
# Unverified report: kept, but SUSPECTED only (blocks buys, never CONFIRMED by itself).
UNVERIFIED = [r"\bclarif(?:y|ies|ied|ying|ication|ications)\b", r"\b(?:seeks?|sought|seeking) (?:an? )?explanation"]
# Clause breaks inside a sentence (contrast words); the word starts the next clause. "yet to" is not a break.
CONTRAST_SPLIT = re.compile(r",?\s+(?=(?:but|while|however|although|whereas|yet(?!\s+to\b))\b)", re.IGNORECASE)

# D20 (amended 8 Dec 2026): small official actions = SUSPECTED (block buys only), unless a strong cue
# is also present. Minor steps cap an official item at SUSPECTED.
MINOR = [r"\bsettlement order", r"\bsettled\b", r"\bconsent order", r"monetary penalty", r"\bcompounding\b",
         r"\badjudication order", r"\bpenalty\b", r"show[- ]cause notice"]
STRONG = [r"\bdebar", r"\brestrain\w* from", r"barred from", r"\bimpound", r"\b(?:interim|ad[- ]interim|confirmatory) order",
          r"search and seizure", r"enforcement directorate", r"section 35 ?a\b", r"business restrictions",
          r"cancel\w* (?:the |its )?(?:banking )?(?:licen[cs]e|certificate of registration)", r"supersed\w* (?:the )?board",
          r"attach\w* (?:of )?(?:the )?(?:assets|properties)", r"\bfraud", r"\bconviction\b"]
PERSON_LEVEL = r"\border in respect of (?:mr|ms|mrs|shri|smt|dr)\.? "
SCRIP_OF = r"\bin the scrips? of\b"

_GRADE = r"(?:bb[+-]?|b[+-]?|c{1,3}[+-]?|d)(?![a-z0-9+-])"   # below investment grade (BB+ or lower) or D
HARD_TEXT = {
    "debt_default_or_downgrade": [r"\bdefault", r"below investment grade", r"non[- ]investment grade", r"sub[- ]investment grade",
                                  r"\bjunk\b",
                                  r"(?:\[icra\]|\b(?:crisil|icra|care|ind|acuite|brickwork)\b\]?)\s*" + _GRADE,
                                  r"downgrad\w*\b[^;!?]{0,60}?\bto\s+['\"\u2018\u201c]?"
                                  r"(?:\b(?:crisil|icra|care|ind|acuite|brickwork)\b\]?\s*)?" + _GRADE],
    "sebi_or_regulator_order": [r"\bsebi\b", r"enforcement directorate"],
    "fraud_or_forensic": [r"\bsebi\b", r"\brbi\b", r"\bsfio\b", r"serious fraud investigation", r"enforcement directorate",
                          r"\bregulator", r"ministry of corporate affairs", r"\bmca\b", r"\bcbi\b"],
}
HARD_TEXT_CASED = {"sebi_or_regulator_order": r"\bED\b", "fraud_or_forensic": r"\bED\b"}
HARD_ALWAYS = {"auditor_resignation", "insolvency_or_nclt"}
HARD_CONDITIONAL = set(HARD_TEXT)

# SEBI / RBI document kinds (from the link path) that are never company red flags
SKIP_CATEGORIES = {"enforcement/recovery-proceedings": "recovery proceedings against individuals",
                   "legal/circulars": "circular (rule-making, not one company)",
                   "legal/regulations": "regulation (rule-making, not one company)"}
SKIP_TITLES = [(r"^appeal no\.", "RTI appeal"),
               (r"money market operations|\b(?:repo|reverse repo)\b|auction of (?:state government|government|treasury)", "market operation")]

_ABBREV = re.compile(r"\b(ltd|pvt|vs|co|no|mr|ms|mrs|dr|rs|inc|spl|sr|st|nos|govt|dept|corp|m/s)\.", _I)


def clauses(text: str) -> list[str]:
    """Split text into clauses at . ; ! ? (not after common abbreviations like 'Ltd.' or 'vs.') and before the
    contrast words but / while / however / although / whereas / yet (not 'yet to')."""
    protected = _ABBREV.sub(lambda m: m.group(1) + "․", text or "")
    parts = re.split(r"(?<=[.;!?])\s+|;\s*|\n+", protected)
    out = []
    for p in parts:
        out += CONTRAST_SPLIT.split(p)
    return [p.replace("․", ".").strip(" ,") for p in out if p and p.strip(" ,")]


def _any(patterns, text, flags=_I):
    for p in patterns:
        m = re.search(p, text, flags)
        if m:
            return m.group(0)
    return None


def _spans(patterns, text, flags=_I):
    return [m.span() for p in patterns for m in re.finditer(p, text, flags)]


def _words_between(text: str, a: tuple, b: tuple) -> int:
    """Number of words strictly between two character spans (0 when they touch or overlap)."""
    if a[0] < b[1] and b[0] < a[1]:
        return 0
    lo, hi = (a[1], b[0]) if a[1] <= b[0] else (b[1], a[0])
    return len(re.findall(r"\w+", text[lo:hi]))


def _names(cue_text: str) -> set:
    """Event types that a cue's own words name ("no default" -> debt_default_or_downgrade)."""
    named = {t for t, pats in KEYWORDS.items() if _any(pats, cue_text)}
    named |= {t for t, pat in CUE_NAMES.items() if re.search(pat, cue_text, _I)}
    return named


def _negation_in_clause(typ: str, cl: str, kw_spans: list) -> str | None:
    """The cue that cancels every keyword of `typ` in this clause, or None. General cues are tried first,
    then the type-specific cues (NEGATION_BY_TYPE), which apply to the whole clause."""
    hard_grade = typ == "debt_default_or_downgrade" and _any(HARD_TEXT[typ], cl)
    for p in NEGATION_GENERAL:
        for m in re.finditer(p, cl, _I):
            text = m.group(0)
            if hard_grade and re.search(WITHDRAW_CUE, text, _I):
                continue                               # "downgrades to D and withdraws the rating"
            named = _names(text)
            if named:
                if typ in named:
                    return text                        # the cue names this very event
                continue                               # it names another event only
            if all(_words_between(cl, m.span(), k) <= NEGATION_WINDOW_WORDS for k in kw_spans):
                return text
    return _any(NEGATION_BY_TYPE.get(typ, []), cl)


def classify(text: str) -> dict:
    """-> {event type: {"negated": bool, "unverified": bool, "keyword": str, "cue": str | None}} for every
    type found. A type is negated only if it is negated in every clause where it appears; it is unverified
    only if every clause where it appears un-negated is an unverified report."""
    found = {}
    for cl in clauses(text):
        unverified_clause = bool(_any(UNVERIFIED, cl))
        for typ, pats in KEYWORDS.items():
            kw_spans = _spans(pats, cl)
            if not kw_spans:
                continue
            kw = cl[kw_spans[0][0]:kw_spans[0][1]]
            cue = _negation_in_clause(typ, cl, kw_spans)
            cur = {"negated": bool(cue), "unverified": unverified_clause and not cue, "keyword": kw, "cue": cue}
            prev = found.get(typ)
            if prev is None or (prev["negated"] and not cue):
                found[typ] = cur
            elif not cue and prev["unverified"] and not unverified_clause:
                found[typ] = cur                       # a plain (verified) mention wins over a clarification
    # one keyword can match two types (e.g. "liquidation ... pledge"); keep them all
    return found


def is_hard(typ: str, text: str | None, reader_flag: bool = False) -> bool:
    if typ in HARD_ALWAYS:
        return True
    if typ not in HARD_CONDITIONAL:
        return False
    if not text:
        return bool(reader_flag)
    if _any(HARD_TEXT[typ], text):
        return True
    cased = HARD_TEXT_CASED.get(typ)
    return bool(cased and re.search(cased, text))


# ---------- evidence from the two input kinds ----------
def official_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One official item -> (evidence, unresolved, ignored). resolve(text=..., subject=...) -> mapping dict."""
    title, raw = item.get("title", ""), item.get("raw_text", "")
    base = {"source": item["source"], "source_name": item.get("source_name"), "source_kind": "official",
            "title": title, "link": item["link"], "published_ist": item["published_ist"]}
    cat = item.get("category")
    if cat in SKIP_CATEGORIES:
        return [], [], [{**base, "reason": "not a company red flag: " + SKIP_CATEGORIES[cat]}]
    for pat, why in SKIP_TITLES:
        if re.search(pat, title, _I):
            return [], [], [{**base, "reason": "not a company red flag: " + why}]
    text = f"{title}. {raw}" if raw and raw != title else title
    found = classify(text)
    adverse = {t: f for t, f in found.items() if not f["negated"]}
    if not adverse:
        if found:
            t, f = next(iter(found.items()))
            return [], [], [{**base, "reason": f"negated: '{f['cue']}' ({LABELS[t]})"}]
        return [], [], []          # nothing adverse at all: not listed, only counted
    if re.search(SCRIP_OF, text, _I):
        return [], [], [{**base, "reason": "trading in the company's shares by other people, not a red flag about the company"}]
    m = resolve(text=text, subject=item.get("subject"))
    if m["status"] != "resolved":
        return [], [{**base, "types": sorted(adverse), "reason": m["how"]}], []
    minor = bool(_any(MINOR, text)) and not _any(STRONG, text)
    person = bool(re.search(PERSON_LEVEL, text, _I))
    ev = []
    for sym in m["symbols"]:
        for typ, f in adverse.items():
            ev.append({**base, "symbol": sym, "type": typ, "keyword": f["keyword"], "minor": minor,
                       "person_level": person, "unverified": f["unverified"],
                       "hard": is_hard(typ, text) and not f["unverified"], "resolved_by": m["how"]})
    return ev, [], []


def validate_newspaper_fact(f) -> list[str]:
    errs = []
    if not isinstance(f, dict):
        return ["not an object"]
    if not isinstance(f.get("type"), str):
        errs.append("type missing")
    if publication_name(f.get("paper")) is None:
        errs.append(f"paper must be one of {sorted(PAPERS)} or an extra source MAG1..MAG9")
    try:
        dt.date.fromisoformat(str(f.get("edition_date")))
    except ValueError:
        errs.append("edition_date must be YYYY-MM-DD")
    if not (f.get("company") or f.get("symbol")):
        errs.append("company or symbol needed")
    if not isinstance(f.get("page"), int) or isinstance(f.get("page"), bool) or f["page"] < 1:
        errs.append("page must be a whole number >= 1")
    if "hard_event" in f and not isinstance(f["hard_event"], bool):
        errs.append("hard_event must be true/false")
    if f.get("summary") and len(str(f["summary"]).split()) > 40:
        errs.append("summary longer than 40 words")
    return errs


def newspaper_evidence(fact: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One newspaper red-flag fact (Step 2B shape) -> (evidence, unresolved, ignored)."""
    ref = f"{fact.get('paper')} {fact.get('edition_date')} p.{fact.get('page')}" if isinstance(fact, dict) else "?"
    errs = validate_newspaper_fact(fact)
    if errs:
        return [], [], [{"source": "newspaper", "source_ref": ref, "reason": "invalid newspaper fact: " + "; ".join(errs)}]
    summary = (fact.get("summary") or "").strip()
    typ = fact["type"].strip()
    base = {"source": publication_name(fact["paper"], fact.get("source_name")), "source_kind": "newspaper",
            "paper": fact["paper"], "page": fact["page"],
            "edition_date": fact["edition_date"], "source_ref": ref,
            "published_ist": dt.datetime.fromisoformat(fact["edition_date"]).replace(tzinfo=IST).isoformat(),
            "company": fact.get("company"), "summary": summary or None, "id": fact.get("id")}
    found = classify(summary) if summary else {}
    if typ not in ADVERSE_EVENT_TYPES:
        adverse = [t for t, f in found.items() if not f["negated"]]
        if not adverse:
            return [], [], [{**base, "reason": f"type '{typ}' is not an adverse event and the summary names none"}]
        typ = adverse[0]
    elif typ in found and found[typ]["negated"]:
        return [], [], [{**base, "reason": f"negated in the summary: '{found[typ]['cue']}'"}]
    if fact.get("unresolved_reason"):      # the 2B resolver found no NSE symbol (contract C4): stays unresolved
        m = {"status": "unresolved", "how": str(fact["unresolved_reason"])}
    else:
        m = resolve(symbol=fact.get("symbol"), company=fact.get("company"))
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    unverified = found[typ]["unverified"] if typ in found else bool(summary and _any(UNVERIFIED, summary))
    hard = is_hard(typ, summary or None, bool(fact.get("hard_event"))) and not unverified
    return [{**base, "symbol": s, "type": typ, "minor": False, "person_level": False, "unverified": unverified,
             "hard": hard, "resolved_by": m["how"]} for s in m["symbols"]], [], []


def headline_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One headline red flag from engine/news/feeds.redflag_items -> (evidence, unresolved, ignored).
    The type is re-checked on the headline here (code decides, AD6); SUSPECTED only (see level_for)."""
    base = {"source": item.get("source") or "headline", "source_kind": "headline", "title": item.get("title"),
            "link": item.get("link"), "published_ist": item.get("published_ist"), "feed_id": item.get("feed_id")}
    typ = item.get("type")
    found = classify(item.get("title") or "")
    if typ not in ADVERSE_EVENT_TYPES or typ not in found or found[typ]["negated"]:
        return [], [], [{**base, "reason": f"headline does not carry an un-negated '{typ}' event"}]
    if not str(item.get("link") or "").startswith("https://") or not item.get("published_ist"):
        return [], [], [{**base, "reason": "headline without an https link or a time"}]
    m = resolve(symbol=item.get("symbol"))
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    return [{**base, "symbol": s, "type": typ, "keyword": found[typ]["keyword"], "minor": False,
             "person_level": False, "unverified": True, "hard": False, "resolved_by": "headline feed symbol"}
            for s in m["symbols"]], [], []


def filing_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One NSE exchange-filing fact (branch filings-facts, published by the 10:30 digest; shape in
    redflags/filings.py) -> (evidence, unresolved, ignored).

    The digest proposes the type; code decides (AD6). The type is checked against the keyword rules on
    title + summary: negated there -> ignored; not found there -> kept as an UNVERIFIED official item
    (SUSPECTED: blocks buys, no forced sale). D20 for exchange filings: a filing is CONFIRMED only when it is a
    hard event (is_hard: auditor resignation, insolvency, default/downgrade below investment grade, regulator
    or ED action, regulator-alleged fraud) or carries a strong-action cue (STRONG); every other filing
    (e.g. a pledge creation, a promoter sale, a guidance cut, a minor penalty) is SUSPECTED."""
    typ = str(item.get("type") or "").strip()
    title, summary = str(item.get("title") or ""), str(item.get("summary") or "")
    base = {"source": "nse_filings", "source_kind": "official", "filing": True,
            "source_name": f"NSE exchange filing ({item.get('source') or 'NSE-RSS'}, via the 10:30 digest)",
            "title": title, "link": item.get("link"), "published_ist": item.get("published_ist")}
    if typ not in ADVERSE_EVENT_TYPES:
        return [], [], [{**base, "reason": f"filing type '{typ}' is not an adverse event type"}]
    text = f"{title}. {summary}" if summary else title
    found = classify(text)
    if typ in found and found[typ]["negated"]:
        return [], [], [{**base, "reason": f"negated in the filing text: '{found[typ]['cue']}'"}]
    if re.search(SCRIP_OF, text, _I):
        return [], [], [{**base, "reason": "trading in the company's shares by other people, not a red flag about the company"}]
    m = resolve(symbol=item.get("symbol"), company=item.get("company"))
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    confirmed_by_keywords = typ in found
    unverified = (not confirmed_by_keywords) or found[typ]["unverified"]
    minor = bool(_any(MINOR, text)) and not _any(STRONG, text)
    person = bool(re.search(PERSON_LEVEL, text, _I))
    hard = is_hard(typ, text) and not unverified
    strong = bool(_any(STRONG, text)) and not unverified
    return [{**base, "symbol": s, "type": typ, "keyword": found[typ]["keyword"] if confirmed_by_keywords else None,
             "minor": minor, "person_level": person, "unverified": unverified, "hard": hard, "strong_cue": strong,
             "resolved_by": m["how"]} for s in m["symbols"]], [], []


# ---------- levels ----------
def _evidence_key(e):
    if e["source_kind"] == "official":
        return ("official", e["link"].lower(), e["symbol"], e["type"])
    if e["source_kind"] == "headline":
        return ("headline", e["link"].lower(), e["symbol"], e["type"])
    return ("newspaper", e["paper"], e["edition_date"], e["page"], e["symbol"], e["type"])


def within_window(evidence: list[dict], now: dt.datetime, lookback_days: float, future_hours: float):
    """-> (fresh, ignored). Stale (older than the lookback) and future-dated evidence is set aside."""
    fresh, ignored = [], []
    oldest = now - dt.timedelta(days=lookback_days)
    newest = now + dt.timedelta(hours=future_hours)
    for e in evidence:
        t = dt.datetime.fromisoformat(e["published_ist"])
        if t < oldest:
            ignored.append({**e, "reason": f"stale: published {t.date()} (lookback {lookback_days:g} days)"})
        elif t > newest:
            ignored.append({**e, "reason": f"future-dated: {e['published_ist']}"})
        else:
            fresh.append(e)
    return fresh, ignored


def level_for(evs: list[dict]) -> tuple[str, bool, list[str]]:
    """Evidence for one (symbol, type) -> (level, hard_event, reasons)."""
    official = [e for e in evs if e["source_kind"] == "official"]
    # an exchange filing (W6) counts as a strong official item only when it is a hard event or carries a strong cue
    strong = [e for e in official if not e["minor"] and not e["person_level"] and not e.get("unverified")
              and (not e.get("filing") or e.get("hard") or e.get("strong_cue"))]
    news = [e for e in evs if e["source_kind"] == "newspaper"]
    papers = sorted({e["paper"] for e in news if not e.get("unverified")})
    paper_hard = [e for e in news if e["hard"] and not e.get("unverified")]
    hard = any(e["hard"] for e in evs if e["source_kind"] != "headline")   # a headline is never hard
    reasons = []
    if strong:
        reasons.append("official item: " + ", ".join(sorted({e["source"] for e in strong})))
    if len(papers) >= 2:
        reasons.append("reported by two or more papers: " + ", ".join(papers))
    if paper_hard:
        reasons.append("hard event reported by " + ", ".join(sorted({e["paper"] for e in paper_hard})))
    if reasons:
        return CONFIRMED, hard, reasons
    heads = [e for e in evs if e["source_kind"] == "headline"]
    if any(e.get("unverified") for e in evs if e["source_kind"] != "headline"):
        reasons.append("unverified report (clarification sought or given): blocks buys, no forced sale")
    if [e for e in official if not e.get("unverified")]:
        if any(e["minor"] for e in official):
            why = "minor regulatory step, D20 (amended 8 Dec 2026)"
        elif any(e.get("filing") for e in official) and not any(e["person_level"] for e in official):
            why = "exchange filing that is not a hard or strong action, D20 (W6)"
        else:
            why = "order against a person in the company's matter, D20 (amended 8 Dec 2026)"
        reasons.append(f"official item, {why}: blocks buys, no forced sale")
    if papers:
        reasons.append("one paper only (" + papers[0] + "): blocks buys until confirmed")
    if heads:
        srcs = sorted({e["source"] for e in heads})
        reasons.append("headline only (" + ", ".join(srcs[:4]) + "): SUSPECTED - check before deciding, no new "
                       "buys; a headline never confirms (9 Dec 2026)")
    return SUSPECTED, hard, reasons


def evaluate(official_items: list[dict], newspaper_facts: list[dict], resolve, *, now: dt.datetime,
             lookback_days: float = 30, future_hours: float = 2, pre_ignored=(), filing_items=(),
             headline_items=()) -> dict:
    """All inputs -> {"groups": [...], "unresolved": [...], "ignored": [...], "counts": {...}}.
    pre_ignored: items already set aside upstream (e.g. by news_adapter, reason OTHER_TYPE).
    filing_items: NSE exchange-filing facts from branch filings-facts (W6; filing_evidence).
    headline_items: engine/news/feeds.redflag_items - SUSPECTED-only evidence (its shorter lookback is applied
    upstream, engine/config/news_feeds.json headline_redflag_lookback_days)."""
    evidence, unresolved, ignored = [], [], list(pre_ignored)
    not_adverse = 0
    for it in filing_items:
        ev, un, ig = filing_evidence(it, resolve)
        evidence += ev
        unresolved += un
        ignored += ig
    for it in official_items:
        ev, un, ig = official_evidence(it, resolve)
        if not (ev or un or ig):
            not_adverse += 1
        evidence += ev
        unresolved += un
        ignored += ig
    for f in newspaper_facts:
        ev, un, ig = newspaper_evidence(f, resolve)
        evidence += ev
        unresolved += un
        ignored += ig
    for h in headline_items:
        ev, un, ig = headline_evidence(h, resolve)
        evidence += ev
        unresolved += un
        ignored += ig
    fresh, stale = within_window(evidence, now, lookback_days, future_hours)
    ignored += stale
    seen, dedup, dups = set(), [], 0
    for e in fresh:
        k = _evidence_key(e)
        if k in seen:
            dups += 1
            continue
        seen.add(k)
        dedup.append(e)
    groups = {}
    for e in dedup:
        groups.setdefault((e["symbol"], e["type"]), []).append(e)
    out = []
    for (sym, typ), evs in sorted(groups.items()):
        level, hard, reasons = level_for(evs)
        evs = sorted(evs, key=lambda e: dt.datetime.fromisoformat(e["published_ist"]), reverse=True)
        out.append({"symbol": sym, "type": typ, "level": level, "hard_event": hard, "reasons": reasons, "evidence": evs})
    return {"groups": out, "unresolved": unresolved, "ignored": ignored,
            "counts": {"official_items": len(official_items), "newspaper_facts": len(newspaper_facts),
                       "filing_items": len(filing_items), "headlines": len(headline_items),
                       "not_adverse": not_adverse, "evidence": len(dedup), "duplicates_merged": dups,
                       "flags": len(out), "confirmed": sum(g["level"] == CONFIRMED for g in out),
                       "suspected": sum(g["level"] == SUSPECTED for g in out),
                       "unresolved": len(unresolved), "ignored": len(ignored)}}
