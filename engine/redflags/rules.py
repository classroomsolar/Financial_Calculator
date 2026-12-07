"""Red-flag rules (D20): keyword rules per event type, negation, hard events, SUSPECTED/CONFIRMED.

Inputs come from two places and are turned into one kind of "evidence":
  * official items from engine/redflags/sources.py (SEBI, RBI, IBBI, NSE RSS if it ever works)
  * newspaper red-flag facts from the Step 2B reader. Their shape is defined HERE (2B code is not
    imported); NEWSPAPER_FACT_EXAMPLE is a SYNTHETIC example:
      {"type": one of scoring.ADVERSE_EVENT_TYPES or "other", "company": str, "symbol": str | None,
       "hard_event": bool, "paper": "FE" | "ET" | "Mint" | "BS", "page": int,
       "edition_date": "YYYY-MM-DD", "summary": own-words text (optional, <= 40 words)}

Levels (D20):
  SUSPECTED  one newspaper, or an official item that is only a minor or indirect regulatory step
             -> blocks new buys
  CONFIRMED  an official item, OR two different papers, OR one paper reporting a hard event
             -> sell at the next open (Step 3 acts on it)
Hard events (D20): auditor resignation, default / downgrade below investment grade, SEBI/ED action,
insolvency filing, regulator-alleged fraud.

Decisions taken in Step 2D (see the pull request):
  * Negation is checked inside the same clause as the keyword ("Company denies fraud report;
    auditor resigns" -> fraud negated, auditor resignation kept).
  * A negated item never raises a flag and never cancels another item: it is listed in 'ignored'.
  * Minor official steps (settlement orders, RBI monetary penalties, compounding) and orders against a
    person "in the matter of" a company are capped at SUSPECTED: they block buys but never force a sale.
  * "Manipulation in the scrip of X" by other people is not a red flag about X.
  * Two papers confirm only the SAME event type for the same symbol.
  * AI proposes, code decides (AD6): the newspaper reader's hard_event flag is used only where the
    event type can be hard and no text is available to check it.
"""
from __future__ import annotations

import datetime as dt
import re

from scoring import ADVERSE_EVENT_TYPES

from redflags.sources import IST

PAPERS = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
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

# Cues that cancel a keyword found in the same clause.
NEGATION_GENERAL = [
    r"\bno (?:such )?(?:default|downgrade|fraud|resignation|pledge|irregularit\w*|wrongdoing|shutdown)",
    r"\b(?:has|have|had|did|does|is|was) not (?:resigned|defaulted|been involved|committed)",
    r"\bnot (?:resigned|defaulted)", r"\bden(?:y|ies|ied)\b[^.;]{0,25}\b(?:report|allegation|charge|claim|wrongdoing|fraud|rumou?r)",
    r"\brefut\w*", r"\breject\w*\b[^.;]{0,15}\b(?:reports?|allegations?|claims?|rumou?rs?)", r"\bbaseless\b",
    r"\bwithdr[ae]wn?\b", r"\bwithdraws?\b", r"\bstay(?:ed|s)? by (?:the )?sat\b", r"\bsat stays\b", r"\bstayed\b",
    r"\bset aside\b", r"\bquash\w*", r"\brevok\w*", r"\brevocation\b", r"\bexemption order\b", r"\brelease order\b",
    r"completion of recovery", r"\bfalse (?:report|news|claim)", r"\bclarif(?:y|ies|ied|ication)\b",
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
# Minor steps cap an official item at SUSPECTED, unless a strong cue is also present.
MINOR = [r"\bsettlement order", r"\bsettled\b", r"\bconsent order", r"monetary penalty", r"\bcompounding\b",
         r"\badjudication order", r"\bpenalty\b", r"show[- ]cause notice"]
STRONG = [r"\bdebar", r"\brestrain\w* from", r"barred from", r"\bimpound", r"\b(?:interim|ad[- ]interim|confirmatory) order",
          r"search and seizure", r"enforcement directorate", r"section 35 ?a\b", r"business restrictions",
          r"cancel\w* (?:the |its )?(?:banking )?(?:licen[cs]e|certificate of registration)", r"supersed\w* (?:the )?board",
          r"attach\w* (?:of )?(?:the )?(?:assets|properties)", r"\bfraud", r"\bconviction\b"]
PERSON_LEVEL = r"\border in respect of (?:mr|ms|mrs|shri|smt|dr)\.? "
SCRIP_OF = r"\bin the scrips? of\b"

HARD_TEXT = {
    "debt_default_or_downgrade": [r"\bdefault", r"below investment grade", r"non[- ]investment grade", r"sub[- ]investment grade",
                                  r"\bjunk\b", r"(?:crisil|icra\]?|\[icra\]|care|ind|acuite|brickwork)\s*(?:bb[+-]?|b[+-]?|c{1,3}[+-]?|d)(?![a-z0-9+-])"],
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
    """Split text into clauses at . ; ! ? (not after common abbreviations like 'Ltd.' or 'vs.')."""
    protected = _ABBREV.sub(lambda m: m.group(1) + "․", text or "")
    parts = re.split(r"(?<=[.;!?])\s+|;\s*|\n+", protected)
    return [p.replace("․", ".").strip() for p in parts if p and p.strip()]


def _any(patterns, text, flags=_I):
    for p in patterns:
        m = re.search(p, text, flags)
        if m:
            return m.group(0)
    return None


def classify(text: str) -> dict:
    """-> {event type: {"negated": bool, "keyword": str, "cue": str | None}} for every type found."""
    found = {}
    for cl in clauses(text):
        for typ, pats in KEYWORDS.items():
            kw = _any(pats, cl)
            if not kw:
                continue
            cue = _any(NEGATION_GENERAL, cl) or _any(NEGATION_BY_TYPE.get(typ, []), cl)
            prev = found.get(typ)
            if prev is None or (prev["negated"] and not cue):
                found[typ] = {"negated": bool(cue), "keyword": kw, "cue": cue}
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
                       "person_level": person, "hard": is_hard(typ, text), "resolved_by": m["how"]})
    return ev, [], []


def validate_newspaper_fact(f) -> list[str]:
    errs = []
    if not isinstance(f, dict):
        return ["not an object"]
    if not isinstance(f.get("type"), str):
        errs.append("type missing")
    if f.get("paper") not in PAPERS:
        errs.append(f"paper must be one of {sorted(PAPERS)}")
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
    base = {"source": "newspaper", "source_kind": "newspaper", "paper": fact["paper"], "page": fact["page"],
            "edition_date": fact["edition_date"], "source_ref": ref,
            "published_ist": dt.datetime.fromisoformat(fact["edition_date"]).replace(tzinfo=IST).isoformat(),
            "company": fact.get("company"), "summary": summary or None}
    found = classify(summary) if summary else {}
    if typ not in ADVERSE_EVENT_TYPES:
        adverse = [t for t, f in found.items() if not f["negated"]]
        if not adverse:
            return [], [], [{**base, "reason": f"type '{typ}' is not an adverse event and the summary names none"}]
        typ = adverse[0]
    elif typ in found and found[typ]["negated"]:
        return [], [], [{**base, "reason": f"negated in the summary: '{found[typ]['cue']}'"}]
    m = resolve(symbol=fact.get("symbol"), company=fact.get("company"))
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    hard = is_hard(typ, summary or None, bool(fact.get("hard_event")))
    return [{**base, "symbol": s, "type": typ, "minor": False, "person_level": False, "hard": hard,
             "resolved_by": m["how"]} for s in m["symbols"]], [], []


# ---------- levels ----------
def _evidence_key(e):
    if e["source_kind"] == "official":
        return ("official", e["link"].lower(), e["symbol"], e["type"])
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
    strong = [e for e in official if not e["minor"] and not e["person_level"]]
    papers = sorted({e["paper"] for e in evs if e["source_kind"] == "newspaper"})
    paper_hard = [e for e in evs if e["source_kind"] == "newspaper" and e["hard"]]
    hard = any(e["hard"] for e in evs)
    reasons = []
    if strong:
        reasons.append("official item: " + ", ".join(sorted({e["source"] for e in strong})))
    if len(papers) >= 2:
        reasons.append("reported by two or more papers: " + ", ".join(papers))
    if paper_hard:
        reasons.append("hard event reported by " + ", ".join(sorted({e["paper"] for e in paper_hard})))
    if reasons:
        return CONFIRMED, hard, reasons
    if official:
        why = "minor regulatory step" if any(e["minor"] for e in official) else "order against a person in the company's matter"
        reasons.append(f"official item, {why}: blocks buys, no forced sale")
    if papers:
        reasons.append("one paper only (" + papers[0] + "): blocks buys until confirmed")
    return SUSPECTED, hard, reasons


def evaluate(official_items: list[dict], newspaper_facts: list[dict], resolve, *, now: dt.datetime,
             lookback_days: float = 30, future_hours: float = 2) -> dict:
    """All inputs -> {"groups": [...], "unresolved": [...], "ignored": [...], "counts": {...}}."""
    evidence, unresolved, ignored = [], [], []
    not_adverse = 0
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
                       "not_adverse": not_adverse, "evidence": len(dedup), "duplicates_merged": dups,
                       "flags": len(out), "confirmed": sum(g["level"] == CONFIRMED for g in out),
                       "suspected": sum(g["level"] == SUSPECTED for g in out),
                       "unresolved": len(unresolved), "ignored": len(ignored)}}
