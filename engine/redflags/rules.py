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
  CONFIRMED  an official item, OR two different papers on a serious (hard-capable) event type that is not a small
             action (Dec3, Dec13; a pledge: two papers at most 7 days apart, Dec15), OR one paper reporting a hard event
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
  * A negated item never raises a flag and never cancels another item: it is listed in 'ignored'. One exception since 2 Jan 2027
    (last audit 1, LA01-6, D265): a later NSE filing of the company that ends or withdraws the event ("the default is cured", "SAT has
    stayed the SEBI order"; takes_back) lowers what came before it to SUSPECTED, and both are shown.
  * An unverified report (an exchange or the company "clarifies" / is asked for clarification) is kept,
    but only as SUSPECTED: it blocks buys, never forces a sale, and does not count towards CONFIRMED.
  * D20 (amended 8 Dec 2026, Jay's yes): small official actions (settlement orders, monetary penalties,
    adjudication/penalty orders, show-cause notices, compounding) and orders against a person "in the
    matter of" a company are SUSPECTED unless a strong cue is present: they block buys only.
  * "Manipulation in the scrip of X" by other people is not a red flag about X.
  * Two papers confirm only the SAME event type for the same symbol, and only a serious one (two_papers).
  * AI proposes, code decides (AD6): the newspaper reader's hard_event flag is used only where the
    event type can be hard and no text is available to check it.
  * Headlines (9 Dec 2026, engine/news/feeds.py; source_kind "headline"): an RSS headline from the daily feeds
    with an NSE symbol and a red-flag type is evidence that can only make a flag SUSPECTED (no new buys, check
    before deciding). It never counts towards CONFIRMED and is never a hard event, however many feeds carry it.

Audit of 9 Dec 2026 (OPS-01, OPS-02, OPS-04) - the code now does what D20 says for newspapers too:
  * A newspaper fact is checked like an official item (AI proposes, code decides, AD6). The reader's type must
    be found by the keyword rules in the summary; when it is not, or when there is no summary (not given, or
    removed by the copy check), the evidence is UNVERIFIED: SUSPECTED only, and it does not count towards
    "two papers". The reader's hard_event flag alone never makes a hard event.
  * One paper = a hard event (CONFIRMED) only when the type's own keywords are in the summary, the text meets
    the hard test (is_hard) and no small-action cue (MINOR: settlement, monetary penalty, adjudication order,
    show-cause notice, compounding) is present without a strong cue - the same `minor` test as official items.
  * A seller who is not the promoter ("non-promoter investor ... sold", "funds, not promoters, sold") is not a
    promoter exit; a planned maintenance closure is not a plant shutdown (unless the clause reports an accident);
    "sets aside", "quashes", "has not resigned", "clears the merger", "rejects the insolvency petition" are
    negations in every tense.
  * Cues in NEGATION_IF_NO_KEYWORD apply only when the type's keywords are absent from the text, so they can
    never hide an event the text does report ("auditor resigned ... the joint auditor continues").
  * Headlines only (classify(..., headline=True)): the looser cues in HEADLINE_NEGATION ("no impact",
    "unlikely to", "clears the air") and the credit-rating test for debt_default_or_downgrade
    (headline_credit_event): a broker's stock rating ("downgrade from <broker>") is not a credit event.
"""
from __future__ import annotations

import datetime as dt
import re
from functools import lru_cache

from scoring import ADVERSE_EVENT_TYPES

from redflags import subject
from redflags.sources import IST

PAPERS = {"FE": "Financial Express", "ET": "Economic Times", "Mint": "Mint", "BS": "Business Standard"}
# Extra sources (W6, 9 Dec 2026): magazines / other files Jay adds to the newspaper folder, codes MAG1..MAG9.
# Design choice W6-E1: an extra source counts as one more publication under D20 exactly like a paper (one
# source = SUSPECTED, two different publications = CONFIRMED for a serious event type (two_papers), one hard event =
# CONFIRMED); its evidence is
# source_kind "newspaper" with paper = its code and source = its name.
EXTRA_CODE = re.compile(r"MAG[1-9]\Z")


def publication_name(code, given=None) -> str | None:
    """Display name of a paper (C1) or an extra source (its own name, else 'Extra source MAG<n>')."""
    if isinstance(code, str) and code in PAPERS:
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
_CHIEF = r"(?:managing director|md|promoters?|founder|chairman|chairperson|chief executive(?: officer)?|ceo|cfo)"
_RESTRAINT = (r"\b(?:sebi|rbi|reserve bank|regulator)\b[^.;]{0,80}\brestrain\w*\b[^.;]{0,80}\bfrom\b|"
              r"\brestrain\w*\b[^.;]{0,80}\bfrom\b[^.;]{0,40}\b(?:securities|capital) market")
_AGENCY = r"(?:\[icra\]|\b(?:crisil|icra|care(?: ?edge)?|ind(?:-ra)?|acuite|brickwork|bwr|ivr|infomerics)\b\]?)"      # with their own short marks (audit 1, R1)
_GRADE = r"(?:bb[+-]?|b[+-]?|c{1,3}[+-]?|d)(?![a-z0-9+-])"   # below investment grade (BB+ or lower) or D
# audit 1 (R1): a regulator that takes the registration away, in both of the words it uses
_CANCELS = (r"(?:cancel\w*|revok\w*|revocation) (?:of )?(?:the |its )?(?:(?:banking )?licen[cs]e|certificate of registration)")
# audit 1 (P1-8): how RBI takes a bank over ("Supersession of the Board of Directors - Appointment of Administrator")
_TAKEN_OVER = [r"\bsupers(?:ed|ess)\w* (?:of )?(?:the )?board", r"\b(?:placed|put|kept) under (?:a |an )?moratorium\b", r"\bappoint\w* (?:of )?(?:an? )?administrator\b"]
# audit 1 (P1-4): NSE's usual line puts the audit firm in between: "Resignation of M/s. A B C & CO LLP as Statutory Auditors"
_FIRM_RESIGNS = [r"\bresignation (?:of|by|from) [^.;]{3,100}? as (?:the |its |one of the )?(?:joint |statutory |central ){1,3}auditors?\b",
                 r"\bresignation (?:of|by|from) [^.;]{0,90}?\b(?:llp|co|associates|company|chartered accountants)\b\)?,\s*(?:the |its )?(?:joint |statutory |central ){1,3}auditors?\b"]
# last audit 1 (LA01-3): RBI stops a part of one company's business ("Supervisory Action against X", "directed X to cease and desist"); a rule
# for all banks is no action on one
_REGULATOR = r"\b(?:sebi|rbi|reserve bank(?: of india)?|irdai|nhb|regulator)\b"
_FOR_ALL = (r"(?:(?:all|the|these|some|certain|other|more|its|indian|private|public|psu|foreign|small|large|sector|urban|co-?operative) ){0,3}"
            r"(?:banks|lenders|nbfcs|insurers|brokers|brokerages|companies|firms|investors|traders|entities|individuals|persons|people|customers|users|members|operators|advisers)\b")
_STOPS = [r"\bsupervisory action against\b", r"\baction against [^.;]{2,120}? under section (?:35 ?a|45 ?-?[a-z]{1,2})\b",
          rf"{_REGULATOR}[^.;]{{0,200}}?\b(?:direct(?:s|ed|ing)?|ask(?:s|ed)?|order(?:s|ed)?|tells?|told|advis(?:es|ed)) (?!{_FOR_ALL})[^.;]{{0,120}}?"
          r"\b(?:to (?:immediately )?(?:cease|stop|halt|desist|suspend)|cease and desist)\b",
          rf"{_REGULATOR} (?:has |have )?(?:bars?|barred|bans?|banned|prohibits?|prohibited) (?!{_FOR_ALL})"]
# last audit 1 (LA03-5): "SEBI has barred the Company from accessing the securities market": as debarred. Only from the market itself: the
# usual notice on the trading window says that its people are "prohibited from dealing in the securities of the Company"
_KEPT_OUT = r"\b(?:barr(?:ed|ing)|prohibit(?:ed|s|ing))\b(?: (?!from\b)[\w&.,'()-]+){0,8} from\b[^.;]{0,60}\b(?:securities|capital) markets?\b"
# last audit 1 (LA01-10): a payment that did not come, without the word default
_MISSED = (r"\bmiss(?:ed|es|ing) (?:an? |its |the )?(?:(?:interest|coupon|principal|loan|debt|bond|ncd|debenture) )+(?:payments?|repayments?|redemptions?)\b")
_NOT_PAID = (r"\b(?:unable|inability|not (?:been )?able|fail(?:s|ed|ure|ing)?) to (?:re)?pay (?:\w+ ){0,4}?"
             r"(?:interest|principal|coupon|instal\w*|ncds?|debentures?|bonds?)\b")
KEYWORDS = {
    "fraud_or_forensic": [
        # a product that finds fraud is not a fraud (06-8)
        r"(?<!anti-)(?<!anti )(?<!non-)(?<!non )\bfraud\w*(?![- ](?:detection|prevention|management|monitoring|analytics|protection|risks?)\b)",
        r"forensic (?:audit|review|investigation)", r"\bsiphon", r"\bembezzl", r"misappropriat",
        r"divert\w* (?:of )?(?:the )?funds", r"diversion of funds", r"fund diversion",
        r"(?:accounting|financial) irregularit", r"fudg\w* (?:of )?(?:the )?(?:accounts|books)", r"round[- ]tripping",
        r"fake invoices", r"money laundering"],
    "sebi_or_regulator_order": [
        r"\b(?:interim|ad[- ]interim|confirmatory|final|adjudication)(?: ex[- ]?parte)? order", r"\border (?:in the matter of|against|in respect of)",
        r"show[- ]cause notice", r"\bdebar", r"\brestrain\w* from", _KEPT_OUT,
        # audit #2 A-F8: "SEBI order restraining X from ..." names the company between the two words. Only a regulator's
        # restraint: a court order that restrains a rival from using the company's brand is good news
        _RESTRAINT,
        r"\bimpound", r"\bpenalty\b", r"\bprosecution\b",
        r"(?<!high[- ])(?<!highest[- ])(?<!strong[- ])\bconviction\b(?! (?:ideas?|picks?|buys?|bets?|calls?|list))", r"search and seizure",
        r"enforcement directorate", r"directions? under section 35 ?a\b", r"\bsection 35 ?a directions?\b", r"business restrictions",
        _CANCELS,
        *_TAKEN_OVER, r"attach\w* (?:of )?(?:the )?(?:assets|properties|bank accounts?)",
        r"\bsebi (?:bars|orders|slaps|fines|penalises|penalizes|probe|raid(?:s|ed)|search(?:es|ed)(?! for))", r"\bsettlement order", r"monetary penalty",
        # audit 21 Dec 2026 (06-6): true events the table had no word for
        r"directorate of enforcement", # G346: not NSE's fixed subject line "Granting/withdrawal/surrender/cancellation/suspension of key licenses"
        r"(?:(?<!cancellation/)|(?!suspension of key licen))\b(?:revok|cancel|suspen[ds])\w* (?:of )?(?:the |its )?(?:\w+ ){0,2}?licen[cs]e",
        r"\blicen[cs]e (?:\w+ ){0,6}?(?:revoked|cancelled|suspended)\b",
        r"\b(?:us ?fda|fda)\b[^.;]{0,120}\b(?:warning letter|import alert|official action indicated|oai)\b",
        r"\b(?:official action indicated|oai)\b[^.;]{0,60}\b(?:us ?fda|fda)\b",
        r"\b(?:warning letter|import alert)\b[^.;]{0,40}\b(?:us ?fda|fda)\b",
        rf"\barrest(?:s|ed)?\b[^.;]{{0,40}}\b{_CHIEF}", rf"\b{_CHIEF}\b[^.;]{{0,40}}\barrest(?:s|ed)?\b",
        r"\b(?:raids?|raided|search(?:es|ed)?|survey)\b[^.;]{0,40}\b(?:income[- ]tax|cbi|central bureau of investigation|sfio)\b",
        # audit 1 (R1): "it surveys customers" is no tax raid: I-T / IT only in capitals or with "department"
        r"\b(?:income[- ]tax|(?-i:I-?T)|i-?t (?=dep|off|sleuth)|cbi|sfio) ?(?:department |dept |officials? |sleuths )?(?:raids?|raided|search(?:es|ed)|surveys)\b",
        # audit 1 (R1): the Enforcement Directorate as the papers write it, in capitals only
        r"(?-i:\bED\b) (?:officials? |sleuths |also |now )?(?:raids?|raided|search(?:es|ed)|summons?|summoned|attach(?:es|ed)|arrests?|arrested|questions|questioned|probes?|books|booked)\b",
        r"\b(?:raids?|raided|search(?:es|ed)?|summon(?:s|ed)?|attached|arrested|questioned|booked|probe)\b[^.;]{0,30}\b(?:by|from) (?:the )?(?-i:ED\b)",
        # last audit 1 (LA01-3, LA01-11)
        *_STOPS,
        r"\b(?:income[- ]tax|(?-i:I-?T)|i-?t (?=dep|off|sleuth)|cbi|sfio|(?-i:ED)) ?(?:department |dept |officials? |sleuths )?(?:has |have )?"
        r"(?:(?:conduct(?:s|ed)?|carr(?:y|ies|ied) out) (?:an? )?(?:search(?:es)?|surveys?|raids?)\b|(?:search|survey)(?: operations?)? (?:at|on)\b)",
        r"\bcbi (?:has )?book(?:s|ed)\b",
        r"\b(?:sebi|rbi|reserve bank|irdai) (?:has )?(?:issue[sd]?|sends?|sent|serve[sd]?) (?:an? )?(?:\w+ ){0,2}?notices? to\b",
        r"\b(?:sebi|rbi|reserve bank|irdai) (?:has )?(?:imposes?|imposed|levie[sd]) [^.;]{0,40}?\bfine\b"],
    "auditor_resignation": [
        r"auditors?\b[^.;]{0,40}\b(?:resign\w*|quit\w*|step(?:s|ped)? down)",
        r"resignation of (?:the )?(?:statutory |joint |internal )?auditors?",
        r"\bresign\w* as (?:the |its |one of the )?(?:joint |statutory ){0,2}auditors?\b",
        r"\b(?:resign(?:s|ed)?|quits?|step(?:s|ped) down) as (?:[\w&.'-]+ ){0,4}?auditors?\b", *_FIRM_RESIGNS],      # "Deloitte resigns as X auditor"
    "qualified_audit_opinion": [
        r"(?<!un)(?<!un-)(?<!un )qualified (?:audit )?opinion", r"adverse (?:audit )?opinion", r"disclaimer of opinion",
        r"auditors?\b[^.;]{0,30}(?<!un-)(?<!un )\bqualif\w*"],
    "debt_default_or_downgrade": [
        r"\bdefault(?:s|ed)?\b", r"\bdefaulter", _MISSED, _NOT_PAID,
        r"delay\w* in (?:the )?(?:re)?payments? of (?:the )?(?:\w+ ){0,2}?(?:interest|principal|coupon|instal\w*)\b",
        r"delay\w* in (?:debt |interest |loan )?(?:servicing|repayment)", r"\bdowngrad", r"rating (?:cut|lowered)",
        r"non[- ]investment grade", r"below investment grade", r"\bjunk\b", r"watch with negative",
        r"non[- ]?payment of (?:the )?(?:interest|principal|dues|coupon|instal\w*|loans?)",
        # audit 1 (P1-9): the agencies write "revised to CARE D", without the word downgrade
        rf"\bto\s+['\"\u2018\u201c]?{_AGENCY}\s*{_GRADE}"],
    "pledge_increase": [r"\bpledg", r"\bencumb", r"invocation of pledge"],
    "promoter_exit_or_large_sale": [
        # "non-promoter" / "non promoter" / "not (the) promoters" is the opposite of a promoter: never the keyword
        # (OPS-01, 9 Dec 2026)
        r"(?<!non-)(?<!non )(?<!non)(?<!not )(?<!not the )(?<!not a )\bpromoters?\b[^.;]{0,40}"
        r"\b(?:sell|sells|sold|offload\w*|exit\w*|stake sale|block deal|trim\w*|dilut\w*)",
        r"(?:stake sale|block deal|offer for sale|\bofs\b) by (?:the )?(?<!non-)(?<!non )promoters?",
        r"\b(?:sale|sells?|sold) of (?:\S+ ){0,6}?(?:stake|shares|holding|equity)(?: \S+){0,4}? by (?:the |its |a )?promoters?"],
    "insolvency_or_nclt": [
        r"insolven", r"\bnclt\b(?![- ]convened meeting)", r"\bcirp\b",      # G346: a merger vote
        r"corporate insolvency", r"\bibc\b", r"bankrupt", r"liquidation",
        r"pre[- ]pack(?:aged)? (?:insolvency|resolution|process)"],      # "pre-packed snacks" is food (06-8)
    "plant_shutdown_or_major_accident": [
        r"(?:plant|unit|factory|facility|refinery|mine|operations?)\b[^.;]{0,30}\b(?:shut\w*|clos\w*|halt\w*|suspend\w*)",
        r"\bshut ?down", r"(?:fire|explosion|blast|gas leak|accident)\b[^.;]{0,30}\b(?:plant|unit|factory|facility|refinery|mine)",
        r"(?:major|fatal) (?:accident|fire)",
        r"\b(?:suspend\w*|halt\w*|stop(?:s|ped)?) (?:\w+ ){0,2}?(?:operations|production|manufacturing)\b",
        r"\bshut(?:s|ting)? (?:down )?(?:\w+ ){0,3}?(?:plant|unit|factory|facility|refinery|mine|smelter)\b"],
    "guidance_cut": [
        r"(?:cut|cuts|lower\w*|reduc\w*|slash\w*|trim\w*|revis\w* down\w*)\b[^.;]{0,30}\bguidance",
        r"guidance\b[^.;]{0,20}\b(?:cut|lowered|reduced|slashed|revised down)", r"profit warning"],
}

# General cues: they cancel an event only within NEGATION_WINDOW_WORDS words of its keyword, or when the cue
# itself names the event (see classify). "clarif*" is NOT a negation: see UNVERIFIED.
NEGATION_WINDOW_WORDS = 6
# audit 1 (P1-6): ... removed, relaxed, ended; last audit 1 (LA01-2): the same as a noun ("Removal of Supervisory Restrictions")
_ENDED = [r"\b(?:lift|remov|relax|eas|discontinu|ceas|end)(?:s|es|ed|d|ing|e)? (?:\w+ ){0,4}?(?:restrictions?|ban|curbs|suspension|embargo|order|import alert|moratorium)\b",
          r"\b(?:removal|lifting|withdrawal|relaxation|cessation|easing|discontinuance|discontinuation|revocation) (?:(?!(?:appeal|plea|petition|application|request|relief|stay)\b)\w+ ){0,6}?"
          r"(?:restrictions?|ban|curbs|suspension|embargo|import alert|moratorium|directions?)\b"]
# ... and what the same text says of the time before ("RBI had imposed ...") is then history
_HISTORY = re.compile(r"\bhad (?:also |earlier |inter alia,? )?(?:been )?(?:imposed|directed|placed|put|restrained|barred|debarred|prohibited|ordered|asked|advised|issued|restricted)\b", _I)
NEGATION_GENERAL = [
    r"\bno (?:such |instances? of |events? of )?(?:default|downgrade|fraud|resignation|pledge|irregularit\w*|wrongdoing|shutdown)",
    r"\bwithout (?:any )?(?:fraud|default|irregularit\w*|wrongdoing)",               # audit 1 (R1)
    r"\b(?:has|have|had|did|does|is|was|will) not (?:resign\w*|quit\w*|stepped down|step down|default\w*|been involved|committed)",
    r"\bnot (?:resign\w*|default\w*)", r"\bnot (?:been )?(?:declared )?(?:as )?(?:an? )?(?:wilful )?defaulter\b", r"\bnot have any default",
    # AS-17 (AI Studio audit #1): a downgrade or default that did not happen
    r"\b(?:not|never) (?:been )?downgraded?\b", r"\bnot in (?:any )?default\b", r"\bnever (?:been in default|defaulted)\b",
    # AS-16: "no evidence of fraud" is the same statement as "no fraud"
    r"\bno (?:evidence|findings?|proof|signs?|case) of (?:any )?(?:\w+ )?(?:fraud|irregularit\w*|wrongdoing)",
    r"\bden(?:y|ies|ied|ying)\b[^.;]{0,25}\b(?:report|allegation|charge|claim|wrongdoing|fraud|rumou?r)",
    r"\brefut\w*", r"\breject\w*\b[^.;]{0,15}\b(?:reports?|allegations?|claims?|rumou?rs?)", r"\bbaseless\b",
    r"\bwithdr[ae]wn?\b", r"\bwithdraws?\b", r"\bstay(?:ed|s)? by (?:the )?sat\b", r"\bsat stays\b", r"\bstayed\b",
    r"\b(?:set|sets|setting) aside\b", r"\bquash\w*", r"\brevok\w*", r"\brevocation\b", r"\bexemption order\b", r"\brelease order\b",
    r"completion of recovery", r"\bfalse (?:report|news|claim)",
    r"\bdismiss\w*\b[^.;]{0,30}\b(?:petition|plea|application)", r"\bexonerat\w*", r"\bdisposed of\b",
    r"\bnot (?:been )?(?:found )?guilty\b", r"\bacquitt\w*",
    # audit 21 Dec 2026 (06-8): cleared, dropped, lifted, stayed
    r"\bclean chit\b", r"\b(?:allegations?|charges?|case|proceedings|petition|plea) (?:\w+ ){0,2}?(?:dismissed|dropped|quashed)\b",
    r"\bdrop(?:s|ped)? (?:\w+ ){0,3}?(?:charges?|case|proceedings|probe|allegations?)\b",
    *_ENDED,
    r"\bdismiss\w*\b[^.;]{0,30}\bappeal", r"\bstays\b (?=(?:\w+ ){0,3}?(?:insolvency|proceedings|order|demand|penalty|notice))",
    r"\bstaying\b", r"\b(?:wins?|won|gets?|got|secures?|secured|obtains?|obtained|grants?|granted) (?:an? |the )?(?:interim )?stay\b",
]
# Headlines only (D32; classify(..., headline=True)): looser cues. A headline is SUSPECTED-only evidence, and a
# wrong headline flag blocks buys of a stock for a week, so "no impact", "unlikely to" and "clears the air" cancel
# an event within NEGATION_WINDOW_WORDS words of its keyword. They are NOT used for official items, exchange
# filings or newspaper facts ("penalty ... no material impact" is how a company reports a real penalty).
HEADLINE_NEGATION = [
    r"\bno (?:material |major |significant |financial )?impact\b", r"\bunlikely to\b", r"\bclears? the air\b",
    r"\bcleared the air\b", r"\brules? out\b", r"\bruled out\b",
]
NEGATION_BY_TYPE = {
    "debt_default_or_downgrade": [r"\besg\b",                  # an ESG rating is no credit rating (P1-9)
                                  # SEBI's quarterly statement with nothing in it (P1-13); an amount in it is a real default
                                  r"\bdefaults? (?:on|in) (?:the )?payments? of interest\b(?![^;]*\b(?:rs|inr|crores?|lakhs?)\b)[^;]{0,500}?\b(?:nil|not applicable|n\.?a)\b",
                                  r"\bnil\b[^.;]{0,40}\bdefault", r"\bdefaults?\b[^.;]{0,60}[(:\-] ?nil\b", r"\bby default\b", r"\bupgrad\w*", r"\breaffirm\w*", r"outlook (?:revised|changed) to (?:positive|stable)",
                                  r"no (?:delay|default)"],
    "pledge_increase": [r"release of (?:the )?pledge", r"pledge (?:released|revoked|reduced)", r"\brevocation of",
                        r"reduc\w* (?:the )?pledge", r"zero pledge", r"pledge[- ]free", r"\bno pledge",
                        # audit 21 Dec 2026 (06-8): the yearly no-encumbrance declaration, a release, and a promise
                        r"\bnot (?:made|created) any (?:\w+ )?(?:encumbrance|pledge)", r"\b(?:no|nil) encumbrance",
                        r"\brelease of (?:the )?(?:encumbrance|pledged)",
                        (r"\bpledg(?:es|ed|e) to (?!(?:the )?(?:\w+ )?(?:lenders?|banks?|nbfcs?|creditors?|trustees?|financ\w*)\b)", "SHARES"),
                        (r"\bpledg(?:es|ed|e) (?:up to )?(?:rs\.?|inr|usd|\u20b9|\$) ?[\d,.]+", "SHARES"),
                        (r"\bpledg(?:es|ed|e) (?:\w+ ){0,2}?(?:support|investment|donation|commitment)\b", "SHARES")],
    "promoter_exit_or_large_sale": [r"(?<!non-)(?<!non )(?<!non)\bpromoters?\b[^.;]{0,30}\b(?:buy\w*|bought|rais\w*|increas\w*|hik\w*|acquir\w*)",
                                    r"no plans? to sell", r"not selling"],
    "insolvency_or_nclt": [r"voluntary liquidation", r"nclt\b[^.;]{0,30}\b(?:approv\w*|sanction\w*|clear\w*)\b[^.;]{0,30}"
                           r"\b(?:merger|amalgamation|scheme|demerger|arrangement)", r"settle\w* with (?:the )?(?:operational |financial )?creditors?",
                           r"\bclear(?:s|ed) (?:the |a |its )?(?:merger|scheme|demerger|amalgamation)",
                           # the insolvency petition itself was turned down (not: a plea against it was rejected)
                           r"\breject\w*\b[^.;]{0,20}\b(?:insolvency|bankruptcy|cirp) (?:petition|plea|application)"],
    "plant_shutdown_or_major_accident": [r"\bresum\w*", r"\brestart\w*", r"\breopen\w*", r"(?:planned|maintenance|annual) shut ?down",
                                         r"no (?:major )?impact",
                                         # "no plant shutdown", and planned upkeep, are not a shutdown event - unless
                                         # the clause also reports an accident (UNLESS["ACCIDENT"])
                                         (r"\bno (?:\w+ ){0,2}?(?:shut ?downs?|closures?)\b", "ACCIDENT"),
                                         (r"\b(?:planned|scheduled|annual|yearly|routine|periodic|regular)\s+(?:\w+ )?"
                                          r"(?:maintenance|upkeep|servicing|overhaul|turnaround|shut ?down|closure)\b",
                                          "ACCIDENT"),
                                         (r"\bfor (?:\w+ ){0,2}?(?:maintenance|upkeep|servicing)\b", "ACCIDENT"),
                                         (r"\bmaintenance (?:shut ?down|closure|break)\b", "ACCIDENT")],
    "guidance_cut": [r"(?:rais\w*|maintain\w*|reiterat\w*|retain\w*)\b[^.;]{0,20}\bguidance",
                     r"guidance\b[^.;]{0,15}\b(?:raised|maintained|unchanged|retained)"],
    "sebi_or_regulator_order": [r"\bvoluntar(?:y|ily) surrender", r"\bsurrender(?:ed|s|ing)? (?:of )?(?:the |its )?(?:certificate|registration|licen[cs]e)",
                                r"\bexemption\b", r"\bno penalty\b", r"\bissued under RC[- ]?(?:no\.? ?)?\d", r"\bdrawn against\b"],
    "fraud_or_forensic": [r"(?<!failed )(?<!fails )(?<!failure )\bto (?:detect|prevent|combat|fight|curb|tackle|stop|counter) (?:\w+ ){0,3}?fraud"],
    "auditor_resignation": [(r"\b(?:cost|secretarial|tax) auditors?\b", "FINANCIAL_AUDITOR")],
}
# A type-specific cue written as (pattern, UNLESS name) does not cancel when the clause also matches UNLESS[name].
UNLESS = {"SHARES": r"\b(?:shares?|stakes?|promoters?|equity|holdings?|encumb\w*)\b",
          # audit 1 (R1): only when it is the statutory auditor who goes ("cost auditor resigns and statutory auditor appointed")
          "FINANCIAL_AUDITOR": r"\b(?:statutory|joint) auditors?\b(?:(?!\b(?:cost|secretarial|tax|appoint\w*|re-?appoint\w*)\b)[^.;,]){0,40}"
                               r"\b(?:resign\w*|quit\w*|step(?:s|ped)? down)|\bresign\w* (?:of|by|as) (?:the |its |one of the )?(?:statutory|joint) |"
                               r"\bresignation of [^.;,]{0,40}? and (?:the )?(?:statutory|joint) auditors?\b(?! (?:re-?)?(?:appoint|continu))",
          "ACCIDENT": r"\b(?:fire|explosion|blast|leak\w*|accident\w*|fatal\w*|deaths?|died|dead|killed|injur\w*|mishap)\b"}
# Cues used ONLY when none of the type's keywords is in the text (a newspaper or filing item whose stated type the
# words do not show). The text then says who or what it really is about; because the keywords are absent these
# cues can never hide an event the text does report.
NEGATION_IF_NO_KEYWORD = {
    "promoter_exit_or_large_sale": [
        # the seller is not the promoter (OPS-01, 9 Dec 2026). Only here: in "Promoters sold 3% to non-promoter
        # investors" the keyword is present, so these cues are not even looked at.
        r"\bnon[- ]?promoters?\b", r"\bnot (?:a |an |the |by (?:the )?)?promoters?\b",
        # ... but an investor / a fund
        r"\b(?:investors?|funds?|private[- ]equity|pe (?:firm|fund|investor)s?|fpis?|fiis?|institutions?|"
        r"venture capital\w*|partners)\b[^.;]{0,40}\b(?:sold|sells?|selling|offload\w*|exit\w*|pared?|trimm?\w*)"],
    "auditor_resignation": [
        r"\bcontinu\w* as (?:the |its )?(?:statutory |joint |internal )?auditors?\b",
        r"\bauditors?\b[^.;]{0,25}\b(?:continu\w*|remains?|stays? on)\b"],
    # G346: NSE's fixed subject line, which also covers a licence that was granted
    "sebi_or_regulator_order": [r"\bcancellation/suspension of key licen[cs]e"],
    "insolvency_or_nclt": [
        r"\bnclt[- ]convened meeting",
        r"\b(?:clear\w*|approv\w*|sanction\w*)\b[^.;]{0,40}\b(?:merger|amalgamation|demerger|spin[- ]off|"
        r"scheme of (?:arrangement|amalgamation|merger))"],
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
# AS-18 (AI Studio audit #1): one sentence can hold the bad news and good news on something else ("downgraded Loan A to
# D and reaffirmed Loan B", "pledged 5% after release of pledge on 2%"). When a part of the clause states the event by
# itself - in one of these words, not as a past or somebody else's event, and with no cue in that part - a cue in
# another part does not cancel it. Only for cues that name the event or belong to its type.
EVENT_PART_SPLIT = re.compile(r",\s*|\s*[()]\s*|\s+(?=(?:and|after|as|with)\b)|\s*&\s+", re.IGNORECASE)
EVENT_STATED = {
    "debt_default_or_downgrade": [r"\bdowngrad(?:ed|es|ing)\b", r"\bdefaulted\b", r"\bdefaults (?:on|in)\b",
                                  r"\b(?:is|are|remains?|continues?|still)(?: to be)? in default\b",
                                  r"\bdefault in (?:the )?(?:re)?payments? of\b",
                                  r"\bmissed (?:an? )?(?:interest|coupon|principal|loan|debt) (?:payment|repayment)"],
    "pledge_increase": [r"\bpledg(?:ed|es|ing)\b(?! (?:shares?|stakes?|equity|holdings?|securities))",
                        r"\bcreat\w* (?:of )?(?:an? |the )?(?:fresh |new |additional |further )?(?:pledge|encumbrance)",
                        r"\binvo(?:ked|kes|cation of) (?:the )?pledge"],
}
EVENT_NOT_NOW = r"\b(?:that|who|whose|had|been cured|earlier|previously|last (?:year|month)|in (?:19|20)\d\d)\b"
# Unverified report: kept, but SUSPECTED only (blocks buys, never CONFIRMED by itself).
UNVERIFIED = [r"\bclarif(?:y|ies|ied|ying|ication|ications)\b", r"\b(?:seeks?|sought|seeking) (?:an? )?explanation"]
# Clause breaks inside a sentence (contrast words); the word starts the next clause. "yet to" is not a break.
CONTRAST_SPLIT = re.compile(r",?\s+(?=(?:but|while|however|although|whereas|yet(?!\s+to\b))\b)", re.IGNORECASE)

# D20 (amended 8 Dec 2026): small official actions = SUSPECTED (block buys only), unless a strong cue
# is also present. Minor steps cap an official item at SUSPECTED.
MINOR = [r"\bsettlement order", r"\bsettled\b", r"\bconsent order", r"monetary penalty", r"\bcompounding\b",
         r"\badjudication order", r"\bpenalty\b", r"show[- ]cause notice",
         r"\bfined\b", r"\bfines\b", r"\bfine (?:of|on)\b", r"\b(?:issue[sd]?|sends?|sent|serve[sd]?) (?:an? )?(?:\w+ ){0,2}?notices? to\b"]            # a fine is a monetary penalty (audit 9 Dec 2026)
STRONG = [r"\bdebar", r"\brestrain\w* from", _RESTRAINT, r"barred from", _KEPT_OUT, r"\bimpound", r"\b(?:interim|ad[- ]interim|confirmatory)(?: ex[- ]?parte)? order",
          r"search and seizure", r"enforcement directorate", r"section 35 ?a\b", r"business restrictions",
          _CANCELS, *_TAKEN_OVER, r"\bcease and desist\b",
          r"attach\w* (?:of )?(?:the )?(?:assets|properties)", r"\bconviction\b"]
# audit 1 (R1): "fraud" is a strong cue only when the text reports one (KEYWORDS, not negated) that is not the usual fraud on
# a bank's customers: "penalty for non-compliance with fraud risk management norms" is a small step
# a break-in from outside or a fraud on accounts: the company is the victim, never a forced sale (P1-2; the case of MAHABANK, 22 Dec 2026)
_BREAK_IN = re.compile(r"\b(?:cyber|online|digital|phishing|upi)[- ]?(?:\w+[- ]){0,2}?(?:frauds?|attacks?|breach\w*|heists?|crimes?)\b|\bhack(?:ers?|ed|ing)\b|"
                       r"\bfraudsters?\b|\bsiphon\w*\b[^.;]{0,40}\baccounts?\b", re.IGNORECASE)
_FRAUD_ON_CUSTOMERS = r"\b(?:cyber|online|digital|electronic|upi|internet|phishing|card|atm)[- ](?:\w+[- ]){0,2}?frauds?\b"
# last audit 1 (LA01-1): RBI's rules on fraud REPORTING: "Frauds - classification and reporting", "delay in reporting of a fraud"
_RULE_ON_FRAUD = (r"\b(?:directions?|guidelines|norms|rules|circular|provisions|instructions) (?:on|for|regarding|relating to) ['\"\u2018\u201c]?frauds?\b|"
                  r"\breport(?:ing|ed)? (?:(?:of|a|an|any|the|such|certain) )+(?:\w+ ){0,2}?frauds?\b|\breport(?:ing)? frauds\b|"
                  r"\bfrauds?['\"\u2019\u201d]?\s*[-\u2013\u2014:,(]*\s*(?:classification|reporting|monitoring|returns?|data|risk)\b|"
                  r"\b(?:classification|monitoring|detection|disclosure) (?:and \w+ )?(?:of|on) (?:\w+ ){0,2}?frauds?\b")
# "is not debarred" is no debarment; what is left of the order is then a small step
_NOT_BARRED = r"\bnot (?:been |being )?(?:debarred|restrained|barred|prohibited)\b"
# a small step makes only the regulator's events small; the others only when a dispute was settled or somebody is asked to explain
_REGULATOR_TYPES = ("sebi_or_regulator_order", "fraud_or_forensic")
_SETTLED = [r"\bsettlement order", r"\bsettled\b", r"\bconsent order", r"\bcompounding\b", r"show[- ]cause notice"]


def is_minor(text: str, found: dict, typ: str = "sebi_or_regulator_order") -> bool:
    """A small regulatory step (MINOR) without a strong cue, for one event type. AS-16: the word "fraud" is no strong cue when
    the text only says that there was none ("found no fraud and imposed a penalty"); found = classify(text)."""
    if typ == "auditor_resignation":
        return False                                    # "auditor resigns after a penalty": the penalty is small, the exit is not
    fraud = found.get("fraud_or_forensic")
    text, not_barred = re.subn(_NOT_BARRED, " ", _undot(text), flags=_I)
    if not (not_barred or _any(MINOR if typ in _REGULATOR_TYPES else _SETTLED, text)) or _any(STRONG, text):
        return False
    return not (fraud and not fraud["negated"] and _any(KEYWORDS["fraud_or_forensic"][:1], re.sub(f"{_RULE_ON_FRAUD}|{_FRAUD_ON_CUSTOMERS}", " ", text, flags=_I)))


PERSON_LEVEL = r"\border in respect of (?:mr|ms|mrs|shri|smt|dr)\.? "
# 06-2: an official order counts as one against the company only when the company is the party named in it
NOTICEE = (r"\b(?:in respect of|against|by|upon|on|to|vs\.?|versus|debar\w*|restrain\w*|bar(?:s|red|ring)|"
           r"prohibit\w*|penali[sz]\w*|supersed\w*|direct(?:s|ed|ing)|licen[cs]e of|registration of|board of(?: directors of)?)\s+(?:the |M/s\.? )?@C@|^@C@")
_ORDER_ELSEWHERE = r"\border\b[^.;]{0,30}?\b(?:against|in respect of)\s+(?!@C@)\S[^;]{0,80}\bin the matter of\b"
_AGAINST_ELSE = r"@C@\s+against\s+(?!@C@)"


# ---- whom is an order on? (audit #2 A-F2, audit #3 A2 / A3, audit #4 A3 / A4) ----
# One rule in place of a growing list of look-aheads: find the words that name a target ("restraining ...", "order against
# ..."), cut the target list into its parties and say for each one who it is:
#   us     the company itself (a joint order that names it is an order on it)
#   own    its unnamed promoters, directors or officers ("Acme's promoters"): a flag on the company (AS-30, D211 (1))
#   role   the same without the company's name ("the directors")
#   named  a titled or named person, whatever the job: not the company (D211 (1))
#   other  another firm, the company's auditor or subsidiary, a former officer
#   None   the words do not say (the noticee, 12 entities)
_SANCTION = r"(?:debar\w*|restrain\w*|bar(?:s|red|ring)|ban(?:s|ned)|prohibit\w*|penali[sz]\w*|supersed\w*)"
_TITLE = r"(?:mr|ms|mrs|shri|smt|dr|prof)\b\.?"
_ROLE = (r"(?:(?:(?:whole[- ]time|independent|executive|non[- ]executive|managing|key|top|senior|then)\s+)*"
         r"(?:promoter[- ]group|promoters?|directors?|md|ceo|cfo|coo|chairman|chairperson|chairwoman|chief \w+ officer|founders?|"
         r"executives?|officials?|officers?|insiders?|management|managerial person\w*|board)\b)")
_ELSE_ROLE = (r"(?:(?:the|its|then|statutory|internal|joint|group|sister|stock|material|wholly[- ]owned|step[- ]down)\s+)*"
              r"(?:former|ex|erstwhile|auditors?|subsidiar\w*|associates?|company|firm|venture|unit|arm|employees?|dealers?|distributors?|"
              r"brokers?|customers?|clients?|vendors?|suppliers?|investors?|shareholders?|lenders?|rivals?)\b")
_NOT_US = r"(?:'s)?\s+(?:website|letterhead|portal|platform|behalf|complaints?|shares?|scrips?|stocks?|securities)\b"
# a word in capitals that is no name ("SEBI Bars Trading ...", "Promoter Group Entities")
_NO_NAME = (r"(?:from|for|by|in|on|at|to|until|till|with|and|or|under|as|of|orders?|them|it|its|the|such|any|all|up|access\w*|deal\w*|"
            r"trad\w*|buy\w*|sell\w*|notices?|noticees?|entry|entit\w*|persons?|individuals?|group|family|members?|company|firm|accused|"
            r"over|after|amid|key|top|senior|\d\S*)\b")
_TARGET_END = re.compile(r"[.;:]|(?:^|\s)(?:from|for|by|at|till|until|under|over|after|amid|in|on|upon|to|who|which|that|whose|through|via|"
                         r"while|pending)\b", _I)
_PARTY_SPLIT = re.compile(r"\s*(,)\s*(?:and\s+|&\s*)?|\s+(?:and|or|as well as|along with|together with)\s+|\s*&\s*", _I)
_ROLE_PAIR = re.compile(rf"({_ROLE})\s*(?:,|/|&|\band\b|\bcum\b)\s*(?=(?:the |its )?{_ROLE})", _I)
_LEAD = re.compile(r"(?:(?:an?|the|its|their|of|on|both|all|certain|some|other|one|two|three|four|five|six|noticees?(?: no)?|m/s\.?|"
                   r"\(?\w{1,3}\)|\d+)\s+)+", _I)
# ... and these words may follow the company's name when it stands later in the list: "Mr. X and Acme said" is no target
_LIST_GOES_ON = r"\s*(?:$|(?:both|each|jointly|itself|too|respectively|with|is|are|has been|have been|were|was|accessing|dealing|buying|selling)\b)"


def _party(p: str, first: bool) -> str | None:
    """Who one party of a target list is (see above); p comes from a text marked by subject.mark. A party that is not the
    first one counts as somebody else only with a title, a job and a name, or a company word: the list may have ended."""
    p = _LEAD.sub("", p.strip() + " ", count=1).strip() if _LEAD.match(p.strip() + " ") else p.strip()
    if p.startswith(subject.C):
        rest = p[len(subject.C):]
        if re.match(_NOT_US, rest, _I):
            return None
        job = re.sub(r"^(?:'s)?\s+", "", rest) if re.match(r"(?:'s)?\s+\S", rest) else ""
        if job and re.match(_ELSE_ROLE, job, _I):
            return "other"
        if job and re.match(_ROLE, job, _I):
            return "named" if _names_a_person(job) else "own"
        if first and re.search(rf"\b{_TITLE}\s*\S", rest, _I):
            return "named"
        if re.match(r"'s\s+\S", rest):
            return None                                 # audit 1 (R1): "Acme's disclosure", "Acme's plant": a thing, no party
        return "us" if first or re.match(_LIST_GOES_ON, rest, _I) else None
    if re.match(_TITLE, p, _I):
        return "named"
    if re.match(_ELSE_ROLE, p, _I) and not re.match(r"(?:the )?(?:company|firm)\b", p, _I):
        return "other" if first or _names_a_person(p) else None
    if re.match(_ROLE, p, _I):
        return "named" if _names_a_person(p) else "role"
    if first:
        return "other" if re.match(r"[A-Z]", p) and not re.match(_NO_NAME, p, _I) else None
    return "other" if re.match(r"[A-Z][^@]*\b(?i:limited|ltd|llp|pvt|private)\b", p) else None


def _names_a_person(job: str) -> bool:
    """"promoter Mr. X", "CFO John Doe": a job with a title, or with two to four words that are only a name."""
    if re.search(rf"\b{_TITLE}\s*\S", job, _I):
        return True
    name = re.sub(rf"^(?:former\s+|ex[- ]\s*)?(?:{_ROLE}\s*)+", "", job, flags=_I).split()
    return 2 <= len(name) <= 4 and all(re.match(r"[A-Z]", w) and not re.match(_NO_NAME, w, _I) for w in name)


_ONE_JOB = re.compile(rf"(?:.*?\b)?{_ROLE}\s*$", _I)
_MANY = re.compile(r"\b(?:promoters|directors|founders|executives|officials|officers|insiders|management|board|group)\b", _I)


def _same_person(a: str, ka: str | None, b: str, kb: str | None) -> bool:
    """audit 1 (R1): "Acme's MD and CEO, John Doe" and "Rajesh Kumar, Acme's CFO": the name beside the job, without a title."""
    if ka in ("own", "role"):
        return bool(_ONE_JOB.match(a)) and _only_a_name(b)
    return kb in ("own", "role") and not _MANY.search(b) and _only_a_name(a)


def _only_a_name(p: str) -> bool:
    w = p.split()
    return 2 <= len(w) <= 5 and all(re.match(r"[A-Z][\w.'-]*$", x) and not re.match(_NO_NAME, x, _I) for x in w)


def _parties(text: str, start: int, sure: bool = True) -> list[str | None]:
    """The parties of the target list that starts here. sure=False: the words before it name a target only sometimes."""
    obj = text[start:start + 300]
    end = _TARGET_END.search(obj)
    obj = _ROLE_PAIR.sub(r"\1 ", re.sub(r"\([^)]*\)", " ", obj[:end.start()] if end else obj))
    bits = _PARTY_SPLIT.split(obj)                      # party, "," or None, party, ...
    kinds = [_party(p, sure and i == 0) for i, p in enumerate(bits[::2])]
    for i, comma in enumerate(bits[1::2]):              # "Acme's directors, Mr. X and Mr. Y" / "Mr. X, Acme's promoter": the same people
        if comma and {"own", "role"} & {kinds[i], kinds[i + 1]} and (
                "named" in (kinds[i], kinds[i + 1]) or _same_person(bits[2 * i], kinds[i], bits[2 * i + 2], kinds[i + 1])):
            kinds[i] = kinds[i + 1] = "named"
    return kinds


_ORDER_AT = re.compile(r"\b(?:orders?|directions?)\b([^.;]{0,30}?)\b(?:against|in respect of)\s+", _I)
_SANCTION_AT = re.compile(rf"\b{_SANCTION}\s+", _I)
_OURS_AT = re.compile(r"\b(?:(?:licen[cs]e|board(?: of directors)?|properties|assets|accounts?|registration) of|(fraud\w*)(?: [\w-]+){0,3}? (?:by|at))\s+", _I)
_BY_ELSE = re.compile(rf"(?:an? )?(?!(?:the )?(?:company|firm)\b){_ELSE_ROLE}", _I)           # "fraud by a former director"
_LOOSE_AT = re.compile(r"\b(against|upon|on)\s+", _I)
# "Mr. X and Acme are debarred", "Acme debarred from ...". Not "SEBI has debarred Mr. X": there the party stands behind (P1-1)
_DONE_TO = re.compile(r"\s(?:(?:is|are|was|were|be|been|being|stands?|gets?|got)\s+(?:also |hereby |now |further )?(?:debarred|restrained|barred|prohibited)\b|"
                      r"(?<!has )(?<!have )(?<!had )(?:debarred|restrained|barred|prohibited)\s+(?:from|by|for|till|until)\b)", _I)
_DONE_FROM = re.compile(rf"@C@|\b{_TITLE}", _I)
# audit 1 (R1): "Acme reports that Mr. X is debarred": who tells it is not whom it is about
_TOLD = re.compile(r"@C@\s+(?:has |have |had )?(?:reports?|reported|informs?|informed|says?|said|states?|stated|announces?|announced|"
                   r"discloses?|disclosed|intimates?|intimated|clarifies|clarified)\b(?:[^.;]{0,80}?\bthat\b)?\s*", _I)
# "restraining Mr. X from the market and Acme for one year": the list goes on behind the first sentence of the order
_ALSO_US = re.compile(rf"\b{_SANCTION}\s[^.;]{{1,200}}?\b(?:markets?|years?|months?)(?:,|,? and)\s+(?:M/s\.? )?@C@\s+(?:from|for)\b", _I)
# "fraud by Mr. X against Acme", "fraud against Acme": the company is the victim. "Charges of fraud against Acme" accuse it, and
# a fraud by its own promoters or directors, not named, stays a flag on it (AS-30)
_ACCUSED = r"(?:allegations?|charges?|cases?|complaints?|proceedings|probe\w*|investigat\w*|findings?|notices?|action)"
_VICTIM = re.compile(rf"(\b{_ACCUSED}\s+(?:\w+\s+){{0,2}}?)?\b(?:fraud\w*|cheating|embezzlement|misappropriation|forgery)\s+"
                     r"(?:(?:committed|perpetrated|played)\s+)?(?:(?:of|worth)\s+(?:about |over |nearly |around )?(?:rs|inr|usd|\u20b9|\$)\s*[\d.,]+\s*(?:(?:lakh|crore|million|billion|cr|mn|bn)\s+)*)?(?:by\s+(?!(?:the )?(?:sebi|rbi|regulator|ed|cbi|sfio)\b)([^.;]{1,80}?)\s+)?"
                     r"against\s+(?:the )?(?:M/s\.? )?(?=@C@)", _I)


def _targets(marked: str) -> set[str]:
    """What the order words of a marked text say: "us" (the company is a target), "loose" (only "on / against the company"),
    "role" (its people, not named) and "else" (somebody else is a target)."""
    said, victim = set(), {
        m.end() for m in _VICTIM.finditer(marked) if (m.group(2) or not m.group(1)) and _party(m.group(2) or "", False) not in ("own", "role")}      # "... by Mr. X against": the victim
    if victim:
        said.add("else")
    for m in _SANCTION_AT.finditer(marked):
        kinds = _parties(marked, m.end())
        said |= {"us" for k in kinds if k in ("us", "own")} | {"else" for k in kinds if k in ("named", "other")}
        said |= {"role"} if kinds[0] == "role" else set()
    for m in _ORDER_AT.finditer(marked):
        if m.end() in victim or re.search(rf"\b{_SANCTION}\b", m.group(1), _I):
            continue                                    # "order restraining Mr. X in respect of Acme": the target came before
        kinds = _parties(marked, m.end())
        said |= {"us"} if {"us", "own"} & set(kinds) else {"role"} if set(kinds) == {"role"} else {"else"}       # "against the promoters"
    for m in _LOOSE_AT.finditer(marked):
        ours = {"us", "own"} if m.group(1).lower() == "against" else {"us"}      # "director on Acme's board" is no order on it
        if m.end() not in victim and ours & set(_parties(marked, m.end())):
            said.add("loose")
    for m in _DONE_TO.finditer(marked):
        before = re.split(r"[.;:]|\bin the matter of\s+@C@", marked[max(0, m.start() - 200):m.start()], flags=_I)[-1]
        told = _TOLD.search(before)
        if told:
            before = before[told.end():]
            said |= {"else" for k in _parties(before, 0) if k in ("named", "other")}
        who = _DONE_FROM.search(before)
        kinds = _parties(before, who.start()) if who else []
        said |= {"us" for k in kinds if k in ("us", "own")} | {"else" for k in kinds if k in ("named", "other")}
    return said | ({"us"} if _ALSO_US.search(marked) else set())


_FULL_FIRM = re.compile(r"(?:the )?(?:M/s\.? )?(?:[A-Z][\w&'-]*\s+){1,7}?(?i:limited|ltd|llp)\b")


def _names_another(marked: str) -> bool:
    """For a text without the company's name: is every order in it on a titled person or on a firm with its full name? A short
    name nobody knows ("XYZ") can be the company itself, so it decides nothing."""
    sure = []
    for rx in (_SANCTION_AT, _ORDER_AT):
        for m in rx.finditer(marked):
            kinds = _parties(marked, m.end())
            sure.append(not {"own", "role"} & set(kinds) and ("named" in kinds or bool(_FULL_FIRM.match(marked, m.end()))))
    return bool(sure) and all(sure)


def _marked(text: str, names=()) -> str:
    """subject.mark on a text whose dots all end a sentence (_undot)."""
    return subject.mark(_undot(text), _undot_names(names))


def order_is_on_others(typ: str, text: str, names=()) -> bool:
    """True when the words say that a regulator's order is against somebody else (a person, another firm) and nothing in
    the text says that it is against the company too."""
    if typ not in ("sebi_or_regulator_order", "fraud_or_forensic"):
        return False
    marked = _marked(text, names)
    said = _targets(marked)
    if subject.C not in marked:
        return _names_another(marked)                   # audit 1 (R1): "SEBI bars Mr. X", and no word about the company
    ours = typ == "fraud_or_forensic" and any(_parties(marked, m.end())[0] in ("us", "own") for m in _OURS_AT.finditer(marked) if m.group(1))
    if typ == "fraud_or_forensic" and any(m.group(1) and (_parties(marked, m.end(), False)[0] in ("named", "other")
                                                          or _BY_ELSE.match(marked, m.end())) for m in _OURS_AT.finditer(marked)):
        said.add("else")                                # "fraud by Acme's former CFO", "fraud by Mr. X"
    if re.search(_AGAINST_ELSE, marked, _I) and not ours and "us" not in said:      # "fraud by Acme against investors" is Acme's
        return True
    if re.search(PERSON_LEVEL, text, _I) or re.search(_ORDER_ELSEWHERE, marked, _I):
        return "us" not in said                         # audit #4 A4: "in respect of Mr. X and Acme" is on Acme too
    return "else" in said and not said & {"us", "loose", "role"}


def names_only_a_person(text: str, names=()) -> bool:
    """"Order in respect of Mr. X", and the company is not named beside him."""
    if not re.search(PERSON_LEVEL, text, _I):
        return False
    marked = _marked(text, names)
    return subject.C not in marked or "us" not in _targets(marked)


# audit 1 (R1): "No default by Acme Ltd. Its subsidiary XYZ defaulted": an event of a relative never forces a sale of the company
_RELATIVE = re.compile(r"\b(?:subsidiar(?:y|ies)|step[- ]down|associate (?:company|firm)|joint venture|sister (?:company|concern)|parent)\b", _I)


# last audit 1 (LA01-8): the bank that was robbed: "fraud on the Bank by employees of a branch", "former employees ... in the fraud at the Bank",
# "the PNB fraud of Nirav Modi". Not when its own management is named
_ROBBED = re.compile(r"\bfrauds?\s+(?:\w+\s+){0,3}?(?:on|upon)\s+@C@|"
                     r"(?=[^.;]*\b(?:employees?|staff|clerks?|cashiers?|borrowers?|customers?|outsiders?|third part(?:y|ies))\b)[^.;]*\bfrauds?\b[^.;]{0,40}\b(?:at|in)\s+@C@", _I)
_OLD_CASE = re.compile(r"@C@\s+(?:loan |bank )?(?:fraud|scam)\s+(?:case|of)\b", _I)


def done_to_the_company(typ: str, text: str, names=()) -> bool:
    """A cyber fraud, hackers, money siphoned from accounts, a bank robbed by its staff: the company or its customers are the victims."""
    if typ != "fraud_or_forensic":
        return False
    marked = _marked(text, names)
    return bool(_BREAK_IN.search(_undot(text))) or (bool(_ROBBED.search(marked) or subject.is_lender(names) and _OLD_CASE.search(marked))
                                                    and not re.search(rf"\b(?:{_CHIEF}|directors?|management)\b", marked, _I))


# last audit 1 (LA01-16, D242 (4)): SEBI's title names the case, not whom the order is on ("Final Order in the matter of X": on two persons)
_MATTER = re.compile(r"\bin the matter of\b[^.;:]*", _I)


def only_names_the_matter(typ: str, text: str, names=()) -> bool:
    """The company stands only behind "in the matter of", and nothing says that the order is on it."""
    marked = _marked(text, names)
    rest = _MATTER.sub(" ", marked)
    return typ in _REGULATOR_TYPES and rest != marked and subject.C in marked and subject.C not in rest and "us" not in _targets(marked)


def event_of_a_relative(typ: str, text: str, names=()) -> bool:
    """True when every clause that reports the event (not negated) names a subsidiary, an associate or a parent beside it."""
    if typ not in ("debt_default_or_downgrade", "insolvency_or_nclt", "auditor_resignation", "qualified_audit_opinion"):
        return False
    told = [cl for cl in map(_undot, clauses(text, firm_ends=True)) if (f := classify(cl, names=names).get(typ)) and not f["negated"]]
    return bool(told) and all(_RELATIVE.search(cl) for cl in told)


def about_a_person_or_matter(typ: str, text: str, names=()) -> bool:
    """True when an official regulator item names the company but not as the party the order is against."""
    if names_only_a_person(text, names):
        return True
    marked = _marked(text, names)
    if typ not in _REGULATOR_TYPES:
        return False
    if subject.C not in marked:
        return order_is_on_others(typ, text, names)
    return order_is_on_others(typ, text, names) or not (re.search(NOTICEE, _MATTER.sub(" ", marked), _I) or "us" in _targets(marked))


SCRIP_OF = r"\bin (?:the )?scrips? of\b"
# Audit 21 Dec 2026 (06-2): "insider trading in the shares of X", "front running trades of big client X" name the
# stock traded or the victim, not the wrongdoer; read as an order against X they gave a CONFIRMED flag = a SELL.
TRADED_BY_OTHERS = (r"\bfront[- ]?running\b|\btrades? of (?:the |a )?big client\b|"
                    r"\b(?:insider trading|trading activit\w*|dealings?|trades?|trading|manipulation|"
                    r"unpublished price sensitive information)\b[^.;]{0,60}\b(?:in|of) (?:the )?"
                    r"(?:scrips?|shares?|securities|stocks?|options?)\b[^.;]{0,20}\bof\b")


def about_trading_by_others(text: str) -> bool:
    return bool(re.search(SCRIP_OF, text, _I) or re.search(TRADED_BY_OTHERS, text, _I))


TRADED_WHY = "trading in the company's shares by other people, not a red flag about the company"
# the company as the scrip that was traded, or as the big client whose trades were front-run
_AS_SCRIP = re.compile(r"\b(?:in|of) (?:the )?(?:scrips?|shares?|securities|stocks?|options?) of (?:the )?(?:M/s\.? )?@C@|"
                       r"\b(?:trades? of (?:the |a )?(?:big client )?|front[- ]?running (?:of )?(?:the )?)(?:M/s\.? )?@C@", _I)


def only_the_scrip_is_named(typ: str, text: str, names=()) -> bool:
    """AS-30: "order on Mr. X for manipulation in the scrip of ABC" is no order on ABC. True only when the
    company appears as the scrip that was traded (or the client whose trades were used) and nowhere else, and none of its
    people is named: an order on the company, its promoters or its directors stays a flag."""
    if typ not in ("sebi_or_regulator_order", "fraud_or_forensic") or not about_trading_by_others(text):
        return False
    marked = re.sub(rf"^\s*{subject.C}\s*(?:[-\u2013\u2014:]|\|)\s+", "", subject.mark(text, names))     # "Acme Limited - ...": who filed it
    rest, n = _AS_SCRIP.subn(" ", marked)
    return n > 0 and subject.C not in rest and not re.search(
        rf"\b(?:{_CHIEF}|directors?|insiders|executives?|officials?|its)\b", rest, _I)


def traded_by_others(typ: str, text: str, names=()) -> bool:
    """For official items, filings and headlines: only_the_scrip_is_named, and also a text about other people's trades that
    does not show the company's name at all (nothing in it can say that the order is on the company)."""
    return only_the_scrip_is_named(typ, text, names) or (
        typ in ("sebi_or_regulator_order", "fraud_or_forensic") and about_trading_by_others(text)
        and subject.C not in subject.mark(text, names))


# ---- headlines: a credit event or a broker's stock rating? (audit 9 Dec 2026, OPS-04) ----
# "Dixon Tech shares get a 'double downgrade' from JM Financial" is a broker's rating of Dixon's SHARES: not a
# debt downgrade, and JM Financial is the actor, not the subject. A headline is accepted as
# debt_default_or_downgrade only with a rating-agency name, or a default-type word, or the word "rating(s)"
# with no broker / stock-rating cue (headline_credit_event).
RATING_AGENCY = (r"\b(?:crisil|icra|care ?edge|care ratings|india ratings|ind[- ]ra|acuit[e\u00e9]|brickwork|infomerics|"
                 r"moody'?s|s&p|standard (?:&|and) poor'?s|fitch)\b")
RATING_AGENCY_CASED = r"\bCARE\b"
CREDIT_DEFAULT_WORDS = (r"\bdefault\w*|" + _MISSED + "|" + _NOT_PAID + "|"
                        r"delay\w* in (?:debt |interest |loan )?(?:servicing|repayment)|investment grade|\bjunk\b|"
                        r"non[- ]?payment of |"
                        r"watch with negative")
# Brokers and research houses that rate SHARES (listed ones included: they are then the actor of the headline).
BROKER_ACTORS = (r"\b(?:jm financial|motilal oswal|mofsl|kotak institutional equities|kotak securities|kie|"
                 r"icici securities|icici direct|hdfc securities|axis securities|axis capital|sbi securities|sbicap|"
                 r"nuvama|emkay|anand rathi|prabhudas lilladher|sharekhan|geojit|iifl (?:securities|capital)|angel one|"
                 r"nirmal bang|centrum|elara|antique|ambit|equirus|incred|investec|systematix|choice (?:broking|equity)|"
                 r"yes securities|dam capital|phillip ?capital|bob capital|mirae|jefferies|nomura|clsa|ubs|citi|"
                 r"citigroup|morgan stanley|goldman sachs|jp ?morgan|macquarie|hsbc|bernstein|bofa|bank of america|"
                 r"barclays|deutsche bank|daiwa|bnp paribas|avendus|haitong|dolat|ventura|lkp securities|"
                 r"arihant capital|kr choksey|stoxbox|religare broking|edelweiss)\b")
STOCK_RATING_CUE = (r"\b(?:brokerages?|brokers?|analysts?|target price|price target|double downgrade|double upgrade|"
                    r"overweight|underweight|outperform|underperform|equal[- ]weight|stock rating|"
                    r"(?:to|from) ['\"\u2018\u201c]?(?:buy|sell|hold|neutral|reduce|add|accumulate)\b)")
# words right after a broker's name that make it the actor ("JM Financial downgrades X", "Jefferies sees ...")
ANALYST_VERBS = (r"\b(?:downgrad\w*|upgrad\w*|cuts?|raises?|initiat\w*|maintains?|reiterat\w*|retains?|sees?|expects?|"
                 r"says?|recommends?|picks?|bets?|bullish|bearish|remains?|stays?|turns?|flags?|warns?|pegs?|values?|"
                 r"analysts?|report|note)\b")


def headline_credit_event(title: str) -> bool:
    """True when a headline's default/downgrade words are about DEBT (a credit rating or a default), not about a
    broker's or analyst's rating of the shares."""
    t = title or ""
    if re.search(RATING_AGENCY, t, _I) or re.search(RATING_AGENCY_CASED, t) or re.search(CREDIT_DEFAULT_WORDS, t, _I):
        return True
    if re.search(BROKER_ACTORS, t, _I) or re.search(STOCK_RATING_CUE, t, _I):
        return False
    return bool(re.search(r"\bratings?\b", t, _I))


# audit 1 (P3-5): "Banks may tighten security as cyber fraud rises: IndusInd Bank": the company speaks about all banks. Only when the
# sentence begins with such a group and nothing in it points back at the company; in every other case the flag stays (SUSPECTED)
_ALL_OF_THEM = (r"(?:(?:the|all|most|many|some|several|more|other|indian|india's|global|foreign|private|public|psu|state-run|state-owned|large|small|"
                r"mid-sized|sector) ){0,3}(?:banks|lenders|nbfcs|insurers|brokers|brokerages|companies|firms|corporates|exporters|manufacturers)\b")
_SPEAKER = r"@C@(?:'s)?(?: (?-i:[A-Z][\w.'-]*|&|and|of)){0,6}"
_SPEAKS = [re.compile(rf"^\W*(?P<said>{_ALL_OF_THEM}.*?)\s*(?::|[,;-] ?says?|[,;-] ?said|[,;-] ?according to)\s*{_SPEAKER}\s*$", _I),
           re.compile(rf"^\W*{_SPEAKER}\s*(?::|(?:says?|said|sees|expects|warns)(?: that)?)\s+(?P<said>{_ALL_OF_THEM}.*)$", _I)]
_OF_ITSELF = re.compile(r"@C@|\b(?:our|we|us|its|own|ourselves|itself)\b", _I)


# last audit 1 (LA03-4): "Cyber frauds to rise in 2027, warns Yes Bank MD": it warns of fraud in general. Nobody was caught, no amount, no
# place where it happened; a word of the company's own books or people, and the flag stays
_WARNS = r"(?:warns?|warned|cautions?|cautioned|alerts?|alerted|flags?|flagged|says?|said|urges?|urged|advises?|advised|sees|expects)"
_WARNED_BY = [re.compile(rf"^(?P<said>.*?\bfraud\w*\b.*?)(?:,? {_WARNS}:?|:) {_SPEAKER}\s*$", _I),
              re.compile(rf"^\W*{_SPEAKER} {_WARNS}\b(?P<said>.*?\bfraud\w*\b.*)$", _I)]
_IN_GENERAL = re.compile(r"\b(?:ris(?:e|es|ing)|surg(?:e|es|ing)|grow(?:s|ing)|increas(?:e|es|ing)|spate|wave|watch out|beware|be (?:careful|alert|vigilant|cautious)|"
                         r"stay (?:alert|safe|vigilant)|threats?|awareness|scamsters?|fraudsters)\b", _I)
_IT_HAPPENED = re.compile(r"[\u20b9$]|\b(?:rs|inr|usd)\b|\b(?:crores?|lakhs?|million|billion)\b|\b(?:fir|police|cbi|sfio|sebi|rbi|court|forensic|audit\w*|probe\w*|"
                          r"investigat\w*|arrest\w*|detect\w*|unearth\w*|found|caught|booked|accus\w*|alleg\w*|hit|lost|loss(?:es)?|provision\w*|employees?|staff|"
                          r"officials?|branch(?:es)?|unit|arm|subsidiary|portfolio|books?|accounts?|microfinance|borrowers?|case)\b", _I)


def only_speaks(title: str, names=()) -> bool:
    """Headlines only: the company is the speaker of a sentence about all banks, lenders or companies, or of a warning about fraud."""
    marked = subject.mark(title or "", names)
    if any(m and _IN_GENERAL.search(m["said"]) and not _IT_HAPPENED.search(m["said"]) and not _OF_ITSELF.search(m["said"])
           for m in (p.match(marked) for p in _WARNED_BY)):
        return True
    return any(m and not _OF_ITSELF.search(m["said"]) for m in (p.match(marked) for p in _SPEAKS))


def headline_types(title: str, names=()) -> dict:
    """classify() for a daily RSS headline (D32): the headline-only negation cues apply, and a
    debt_default_or_downgrade that is not a credit event (headline_credit_event) is dropped. None when the company only speaks."""
    if names and only_speaks(title, names):
        return {}
    found = classify(title or "", headline=True, names=names)
    if "debt_default_or_downgrade" in found and not found["debt_default_or_downgrade"]["negated"] \
            and not headline_credit_event(title or ""):
        found = {t: f for t, f in found.items() if t != "debt_default_or_downgrade"}
    return found

# audit #2 A-F1: "from CARE BB+" is the OLD grade ("revised from CARE BB+ to CARE A-"): it proves nothing about today
# audit #3 A14: a list of old grades too ("from CARE BB+ / CARE D to CARE A-"); it ends before the word "to"
# audit #4 A5: an old grade may be any grade ("from CARE A- / CARE D to CARE BBB+"), with its outlook. A list ends before a
# grade that is given now ("from CARE BBB+ and CARE D assigned to the new loan")
_NOT_COOPERATING = r"(?:\s*[;/]?\s*\(?issuers?\s+(?:is\s+|are\s+)?(?:not|non)[- ]+co[- ]?operat\w+\*?\)?)?"
_ONE_GRADE = rf"['\"\u2018\u201c]?(?:{_AGENCY}\s*)?"
_ANY_GRADE = (r"(?:a{1,3}|b{1,3}|c{1,3}|d|a[1-4])[+-]?(?![a-z0-9+-])['\"\u2019\u201d]?"
              r"(?:\s*[;/]?\s*\(?(?:stable|negative|positive|developing)\b\)?)?" + _NOT_COOPERATING)
_OLD_GRADE = re.compile(rf"\bfrom\s+{_ONE_GRADE}{_ANY_GRADE}(?:\s*(?:/|,|&|\band\b|;(?=[^;]*\bto\b))\s*{_ONE_GRADE}{_ANY_GRADE}"
                        r"(?!\s+(?:is|are|was|were|has|have|assigned|given)\b))*", _I)


def _without_old_grade(typ: str, text: str) -> str:
    return _OLD_GRADE.sub("from an earlier grade", _without_better_grade(text)) if typ == "debt_default_or_downgrade" else text


# last audit 1 (LA03-2): "revised from CARE D to CARE BB-" is a better grade: a company that climbs out of default was sold. A move counts only
# when the new grade is lower than every old one beside it, or when no old one is named
_LETTERS = r"(?:a{1,3}|b{1,3}|c{1,3}|d|a[1-4])[+-]?(?![a-z0-9+-])"
_LIST = rf"{_ONE_GRADE}{_ANY_GRADE}(?:\s*(?:/|,|&|\band\b)\s*{_ONE_GRADE}{_ANY_GRADE})*"
_MOVES = [re.compile(rf"\bfrom\s+(?P<old>{_LIST})[^.;]{{0,60}}?\bto\s+(?P<new>{_LIST})", _I),
          re.compile(rf"\bto\s+(?P<new>{_LIST})[^.;]{{0,60}}?\bfrom\s+(?P<old>{_LIST})", _I)]


def _grades(text: str) -> list[tuple[bool, float]]:
    """The grades of a list as (short-term scale, place on the scale: 0 = best); D ends both scales."""
    out = []
    for g in re.findall(rf"(?<![\w\[]){_LETTERS}|(?<=\]){_LETTERS}", re.sub(_AGENCY, " ", text, flags=_I), _I):
        g, sign = g.rstrip("+-").lower(), {"+": -0.3, "-": 0.3}.get(g[-1], 0)
        if g == "d":
            out += [(False, 99), (True, 99)]
        elif g[-1].isdigit():
            out.append((True, int(g[1]) + sign))
        else:
            out.append((False, "abc".index(g[0]) * 3 + 3 - len(g) + sign))
    return out


def _without_better_grade(text: str) -> str:
    def same_or_better(m):
        old, new = _grades(m["old"]), _grades(m["new"])
        pairs = [(n, o) for s, n in new for t, o in old if s == t]
        return "to a better grade" if pairs and all(n <= o and n != 99 for n, o in pairs) else m.group(0)        # D to D: still in default
    for p in _MOVES:
        text = p.sub(same_or_better, text)
    return text


HARD_TEXT = {
    "debt_default_or_downgrade": [r"\bdefault", r"below investment grade", r"non[- ]investment grade", r"sub[- ]investment grade",
                                  r"\bjunk\b",
                                  _AGENCY + r"\s*" + _GRADE,
                                  r"downgrad\w*\b[^;!?]{0,60}?\bto\s+['\"\u2018\u201c]?"
                                  rf"(?:{_AGENCY}\s*)?" + _GRADE,
                                  r"\bmoody'?s\b[^.;]{0,80}?\bto\s+(?-i:Ba[1-3]|B[1-3]|Caa[1-3]|Ca|C)\b"],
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

# audit 1 (R1): "penalty on X for breach of repo norms" is no market operation
_ACTS_ON_ONE = r"\bpenalt\w*|\bimpos\w*|section 35 ?a\b|\bdebar|\brestrict\w* on\b|\bcancel\w*"

_ABBREV = re.compile(r"\b(ltd|pvt|vs|co|no|mr|ms|mrs|shri|smt|dr|rs|inc|spl|sr|st|nos|govt|dept|corp|m/s)\.", _I)
_INITIALS = re.compile(r"\b((?:mr|ms|mrs|shri|smt|dr)\.?\s*)((?:(?-i:[A-Z])\.\s*){1,4})(?=(?-i:[A-Z]))", _I)      # "Mr. J. K. Doe"
# audit #4 A2: the patterns stop at a dot ([^.;]) so that they never run into the next sentence; the dot of an abbreviation
# is no such stop. After "Ltd." a word with a capital letter begins a new sentence, except these
_UNDOT = [(_INITIALS, lambda m: m.group(1) + re.sub(r"\.\s*", " ", m.group(2))),
          (re.compile(r"\b(mr|ms|mrs|shri|smt|dr|m/s|vs|spl|sr|nos|govt|dept)\.\s*", _I), r"\1 "),
          (re.compile(r"\b(rs|no)\.\s*(?=\d)", _I), r"\1 "),
          (re.compile(r"\b(ltd|pvt|co|inc|corp)\.(?!\s+(?!(?:ltd|limited|pvt|private|llp|from|and)\b)(?-i:[A-Z]))", _I), r"\1"),
          (re.compile(r"\b(ltd|pvt|co|inc|corp)\.(?=\s)", _I), r"\1 .")]     # a real end: kept when "Acme Ltd" is replaced


# audit 1 (R1): "Non\u2013promoter" with a printer's dash is "Non-promoter"
_DASH = re.compile(r"(?<=\w)[\u2010\u2011\u2012\u2013\u2212](?=\w)")


def _undot(text: str) -> str:
    """The text without the dots that end no sentence, and with plain hyphens inside words."""
    text = _DASH.sub("-", text or "")
    for pat, by in _UNDOT:
        text = pat.sub(by, text or "")
    return text


@lru_cache(maxsize=4096)
def _undot_names(names: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys([*names, *(_undot(n).strip() for n in names)]))


_FIRM_END = re.compile(r"\b((?:ltd|pvt|co|inc|corp))\.(?=\s+(?!(?:ltd|limited|pvt|private|llp|from|and)\b)(?-i:[A-Z]))", _I)


def clauses(text: str, firm_ends: bool = False) -> list[str]:
    """Split text into clauses at . ; ! ? (not after common abbreviations like 'Ltd.' or 'vs.') and before the
    contrast words but / while / however / although / whereas / yet (not 'yet to')."""
    protected = _INITIALS.sub(lambda m: m.group(1) + m.group(2).replace(".", "․"), text or "")
    if firm_ends:                       # audit 1 (R1): "No default by Acme Ltd. Subsidiary XYZ Ltd. defaulted": two sentences
        protected = _FIRM_END.sub(lambda m: m.group(1) + "․.", protected)
    protected = _ABBREV.sub(lambda m: m.group(1) + "․", protected)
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


def _type_cue(entries, cl: str) -> str | None:
    """First type-specific cue found in the clause. An entry is a pattern, or (pattern, UNLESS name): that cue
    does not count when the clause also matches UNLESS[name]."""
    for entry in entries:
        pat, unless = entry if isinstance(entry, tuple) else (entry, None)
        m = re.search(pat, cl, _I)
        if m and not (unless and re.search(UNLESS[unless], cl, _I)):
            return m.group(0)
    return None


def _stated_apart(typ: str, cl: str, headline: bool, names) -> bool:
    """AS-18: a part of the clause states the event on its own and holds no cue (EVENT_STATED)."""
    if re.search(r"\bnil\b|\bnot applicable\b|\bn\.?a\.?\)", cl, _I):       # the fixed line "default in payment of interest (Nil)"
        return False
    parts = EVENT_PART_SPLIT.split(cl)
    return len(parts) > 1 and any(
        _any(EVENT_STATED.get(typ, []), p) and not re.search(EVENT_NOT_NOW, p, _I)
        and not _cue_in(typ, p, _spans(KEYWORDS[typ], p), headline, names)[0] for p in parts)


def _negation_in_clause(typ: str, cl: str, kw_spans: list, headline: bool = False, names=()) -> str | None:
    """The cue that cancels every keyword of `typ` in this clause (_cue_in), or None. A cue about the event itself does
    not cancel it when another part of the clause states the event on its own (AS-18)."""
    cue, own = _cue_in(typ, cl, kw_spans, headline, names)
    return None if cue and own and _stated_apart(typ, cl, headline, names) else cue


def _cue_in(typ: str, cl: str, kw_spans: list, headline: bool = False, names=()) -> tuple[str | None, bool]:
    """(cue or None, True when the cue names this event or belongs to its type). General cues are tried first
    (plus HEADLINE_NEGATION for a headline), then the type-specific cues (NEGATION_BY_TYPE), which apply to the
    whole clause."""
    hard_grade = typ == "debt_default_or_downgrade" and _any(HARD_TEXT[typ], cl)
    for p in NEGATION_GENERAL + (HEADLINE_NEGATION if headline else []):
        for m in re.finditer(p, cl, _I):
            text = m.group(0)
            if subject.cue_is_void(cl, m.start(), m.end(), names):
                continue                               # 06-6: "refuses to set aside", "dismisses the company's plea"
            if hard_grade and re.search(WITHDRAW_CUE, text, _I):
                continue                               # "downgrades to D and withdraws the rating"
            named = _names(text)
            if named:
                if typ in named:
                    return text, True                  # the cue names this very event
                continue                               # it names another event only
            if all(_words_between(cl, m.span(), k) <= NEGATION_WINDOW_WORDS for k in kw_spans):
                return text, False
    return _type_cue(NEGATION_BY_TYPE.get(typ, []), cl), True


def negation_without_keyword(typ: str, text: str, names=()) -> str | None:
    """For a text in which NONE of `typ`'s keywords was found (a newspaper or filing item whose stated type the
    words do not show): the cue that says the text is not that event, or None.
    Used: the type's own cues (NEGATION_BY_TYPE, NEGATION_IF_NO_KEYWORD) and a general cue whose words name this
    very event ("has not resigned", "no default"). A general cue that names no event ("denies", "baseless") is
    NOT used here: with no keyword there is nothing to tie it to, so the item stays (unverified, SUSPECTED)."""
    for cl in clauses(text or ""):
        cue = (_type_cue(NEGATION_BY_TYPE.get(typ, []), cl) or _type_cue(NEGATION_IF_NO_KEYWORD.get(typ, []), cl)
               or subject.not_about(typ, cl, text, names))
        if cue:
            return cue
        for p in NEGATION_GENERAL:
            for m in re.finditer(p, cl, _I):
                if typ in _names(m.group(0)):
                    return m.group(0)
    return None


def classify(text: str, *, headline: bool = False, names=()) -> dict:
    """-> {event type: {"negated": bool, "unverified": bool, "keyword": str, "cue": str | None}} for every
    type found. A type is negated only if it is negated in every clause where it appears; it is unverified
    only if every clause where it appears un-negated is an unverified report.
    headline=True (daily RSS headlines only, D32): the looser HEADLINE_NEGATION cues apply as well.
    names: the ways the text may write the listed company (subject.names_of), so a cue can tell the company from the
    other parties."""
    found, live = {}, False
    names, text = _undot_names(tuple(names)), _without_better_grade(text or "")
    parts = [_undot(c) for c in clauses(text, firm_ends=True)]
    for cl in parts:
        unverified_clause = bool(_any(UNVERIFIED, cl))
        for typ, pats in KEYWORDS.items():
            kw_spans = _spans(pats, cl)
            if not kw_spans:
                continue
            kw = cl[kw_spans[0][0]:kw_spans[0][1]]
            cue = _negation_in_clause(typ, cl, kw_spans, headline, names) or subject.not_about(typ, cl, text, names)
            cur = {"negated": bool(cue), "unverified": unverified_clause and not cue, "keyword": kw, "cue": cue}
            live |= typ == "sebi_or_regulator_order" and not cue and not _HISTORY.search(cl)
            prev = found.get(typ)
            if prev is None or (prev["negated"] and not cue):
                found[typ] = cur
            elif not cue and prev["unverified"] and not unverified_clause:
                found[typ] = cur                       # a plain (verified) mention wins over a clarification
    reg = found.get("sebi_or_regulator_order")
    if reg and not reg["negated"] and not live:             # LA01-2: "Removal of restrictions: X. In April RBI had imposed ..."
        over = next((m.group(0) for cl in parts for p in _ENDED for m in re.finditer(p, cl, _I) if not subject.cue_is_void(cl, m.start(), m.end(), names)), None)
        if over:
            reg.update(negated=True, unverified=False, cue=over)
    # one keyword can match two types (e.g. "liquidation ... pledge"); keep them all
    return found


def is_hard(typ: str, text: str | None, reader_flag: bool = False) -> bool:
    """Hard-event test on a text. Callers decide whether the text may be trusted: newspaper_evidence calls it
    only when the type's keywords are in the summary and no small-action cue is present, and never passes the
    reader's flag (audit 9 Dec 2026); reader_flag is kept for callers that have no text at all."""
    if typ in HARD_ALWAYS:
        return True
    if typ not in HARD_CONDITIONAL:
        return False
    if not text:
        return bool(reader_flag)
    if _any(HARD_TEXT[typ], _without_old_grade(typ, text)):
        return True
    cased = HARD_TEXT_CASED.get(typ)
    return bool(cased and re.search(cased, text))


# Audit 21 Dec 2026 (06-1, 06-3): a filing can force a SELL only when its text says, in one of these exact ways, that
# the event happened to the company. Bare words are not enough ("fraud detection software", "pre-packed food", an NCLT
# merger step were CONFIRMED). Everything else stays SUSPECTED: it blocks buys, never a forced sale (D20).
FILING_CONFIRMS = {
    "auditor_resignation": [
        r"\bresignation (?:of|by) (?:the |its |m/s )?(?:statutory|joint(?: statutory)?) auditors?\b",
        r"\b(?:statutory|joint(?: statutory)?) auditors?\b[^.;]{0,60}\b(?:has|have|had)? ?(?:resign(?:ed|s)|tendered)",
        r"\bresign(?:ed|s|ation) as (?:the |one of the )?(?:joint |statutory ){1,2}auditors?\b", *_FIRM_RESIGNS],
    "insolvency_or_nclt": [
        r"\b(?:admi(?:ts|tted|tting|ssion)|commence(?:s|d|ment)|initiat(?:es|ed|ion))\b[^.;]{0,60}\b(?:cirp|insolvency|liquidation)\b",
        r"\b(?:cirp|insolvency resolution process|liquidation)\b[^.;]{0,40}\b(?:admitted|commenced|initiated|ordered)\b",
        r"\border(?:s|ed|ing)? (?:for |the )?(?:the )?liquidation\b"],
    "debt_default_or_downgrade": [
        r"\bdefault(?:s|ed)? (?:in|on|of) (?:the )?(?:re)?payments?\b",
        r"\bdefault(?:s|ed)? (?:in|on) (?:its |the )?(?:loans?|interest|principal|debentures?|ncds?|bonds?|debt)\b",
        _MISSED, _NOT_PAID,
        r"\bnon[- ]?payment of (?:interest|principal)\b[^.;]{0,60}\bdue\b",
        r"\b(?:declar|classif)\w*\b[^.;]{0,60}@C@[^.;]{0,30}\bwilful defaulter\b",
        *HARD_TEXT["debt_default_or_downgrade"][1:4], *HARD_TEXT["debt_default_or_downgrade"][5:]],
    "sebi_or_regulator_order": [
        r"\b(?:sebi|rbi|reserve bank|enforcement directorate)\b[^.;]{0,80}\b(?:debar\w*|restrain\w*|bar(?:s|red)|impound\w*|"
        r"attach\w*|supersed\w*|(?:cancel|revok)\w*[^.;]{0,30}(?:licen[cs]e|registration)|business restrictions)",
        r"\b(?:sebi|rbi|reserve bank)\b[^.;]{0,160}\b(?:cease and desist|to (?:cease|stop|desist))\b",       # LA01-3
        # audit 1 (P1-8): RBI takes the bank over
        r"\bsupers(?:ed|ess)\w* (?:of )?(?:the )?board\b[^.;]{0,120}\b(?:rbi|reserve bank)\b", r"\b(?:rbi|reserve bank)\b[^.;]{0,120}\bunder (?:a )?moratorium\b",
        r"\bunder (?:a )?moratorium\b[^.;]{0,60}\b(?:by|of) (?:the )?(?:rbi|reserve bank)\b",
        r"\b(?:sebi|regulator)\b[^.;]{0,80}" + _KEPT_OUT,                                                    # LA03-5
        r"\b(?:debarred|restrained|barred|prohibited)\b[^.;]{0,60}\b(?:by|from)\b[^.;]{0,40}\b(?:sebi|rbi|securities market|capital market)"],
    "fraud_or_forensic": [
        r"\b(?:sebi|rbi|sfio|cbi|enforcement directorate|serious fraud investigation office)\b[^.;]{0,80}\bfraud",
        r"\bfraud\b[^.;]{0,40}\b(?:alleged|found|established) by (?:the )?(?:sebi|rbi|sfio|cbi|enforcement directorate|serious fraud)"],
}
# words that turn the matched clause round, or show it is about somebody else or is not certain
FILING_NOT_ITS_OWN = (r"\b(?:scheme|merger|amalgamation|demerger|arrangement|subsidiar\w*|associate|joint venture|step[- ]down|"
                      r"resolution applicant|resolution plan|"
                      r"borrowers?|customers?|vendors?|suppliers?|dealers?|distributors?|contractors?|nil|no|not|without|stay(?:s|ed)?|"
                      r"set\w* aside|quash\w*|withdraw\w*|withdrawn|dismiss\w*|reject\w*|favou?r|lifted|vacat\w*|"
                      r"cured|regulari[sz]ed|12a|detect\w*|prevent\w*|software|disclosures?(?: \w+){0,4}? (?:of|on|regarding)|report(?:ing|ed) (?:of|to)|upgrad\w*|"
                      r"may|might|could|if|possible|potential|likely|proposed|seeking|application for|"
                      r"completion of (?:term|tenure)|rotation|from (?:below|non|sub)[- ]investment)\b")
# words that make the whole filing an unproven report (the exchange asks, the company answers or denies)
FILING_DOUBT = r"\b(?:clarif\w*|rumou?rs?|den(?:y|ies|ied|ying)|news ?(?:item|report|article)s?|media reports?|explanation sought)\b"
_SOMEONE_ELSE = r"\b(?:against|of|by|in respect of|on) (?!@C@)(?:M/s\.? )?[A-Z][^.;]{0,60}?\b(?:Limited|Ltd|LIMITED|LTD)\b"
# audit #2 A-F4: a firm written without "Limited" ("downgrade of ABC Finance"): one to four capitalised words that end in a
# company word. A loan or a rated instrument is no firm ("of Long Term Bank Facilities", "on Working Capital Loan")
_NOT_A_FIRM = (r"(?:long|short|medium|term|working|fund|non|bank|banks|banking|credit|ratings?|various|certain|existing|proposed|"
               r"debt|debentures?|loans?|issuer|instruments?|convertible|commercial|corporate|entire|total|its|our|the|all)")
_FIRM_WITHOUT_LTD = (r"\b(?:against|of|by|in respect of|on) (?!@C@)(?:M/s\.? )?"
                     rf"(?:(?!(?i:{_NOT_A_FIRM})\b)[A-Z][\w&'-]*\s+){{1,4}}"
                     r"(?i:finance|finserv|fincorp|financial services|capital|holdings?|industries|enterprises|corporation|corp|"
                     r"infra|infrastructure|power|steel|bank|pvt|private|llp|developers?|builders?|ventures?|realty|realtors?|estates?|"
                     r"projects?|constructions?|engineers?|engineering|technolog(?:y|ies)|pharma\w*|textiles?|foods?|motors?|airlines?|"
                     r"energy|solutions?|services|traders?|trading|exports?|international|group|partners?|associates?|agenc(?:y|ies)|"
                     r"mills?|chemicals?|products?|logistics|hospitals?|hotels?|media|entertainment|securities|investments?)\b"
                     r"(?!\s+(?i:facilit\w*|loans?|limits?|lines?|guarantees?|borrowings?|debt|instruments?|demand))")
# audit #2 A-F3: the agencies' fixed label "Issuer Not Cooperating" is no "not" about the event
# audit 1 (R1): these say that the event stands, not that it did not happen
_STILL_STANDS = re.compile(r"\b(?:has|have|had|could) not (?:been )?(?:paid|repaid|serviced)\b|\bno (?:funds?|money)\b|"
                           r"\b(?:no|refus\w* (?:to grant )?(?:an? )?|declin\w* (?:to grant )?(?:an? )?)\s*(?:interim )?(?:stay|relief)(?: (?:was |has been |is )?(?:granted|given|allowed))?\b|\bno pending (?:fees|dues)\b|\band (?:has |have )?(?:simultaneously )?withdr\w+ the ratings?\b", _I)
_ISSUER_LABEL = re.compile(r"\(?\bissuers?\s+(?:is\s+|are\s+)?(?:not|non)[- ]+co[- ]?operat\w+\*?\)?", _I)


# a regulator's action confirms only when the company is its object: "restraining the Company", "restrictions on the Bank"
# audit #3 A3: "director at X", "disclosure by X", "notice filed by X" name where a person works or who sent the filing,
# not whom the regulator acts on; "by" and "at" count only for the fraud itself ("fraud by the Company")


# audit 1 (P1-3): the name of SEBI's quarterly statement on defaults is no default
_STATEMENT = re.compile(r"\b(?:disclosures?|statements?|status|format|details|information|certificate|declaration)\b[^.;]{0,80}\bdefaults?\b|"
                        r"\bpayments? of interest ?/ ?(?:re)?payment of principal\b", _I)
_OF_A_PERIOD = re.compile(r"\bdefaults?\b[^;]{0,300}\b(?:quarter|half[- ]year|year|month|period) (?:ended|ending)\b", _I)
# last audit 1 (LA01-10): ... but "default on payment of interest for the quarter ended December 31, 2026 of Rs 45 crore" is one
_WITH_AMOUNT = re.compile(r"\bdefaults? (?:on|in) (?:the )?(?:re)?payments? of (?:interest|principal|dues|instal\w*)\b(?![^;]*\b(?:nil|not applicable|outstanding)\b)"
                          r"[^;]{0,200}?\b(?:of|for|worth|aggregating(?: to)?|amounting to)\s+(?:rs\.?|inr|\u20b9)\s*(?!0+(?:\.0+)?\b)\d", _I)
# audit 1 (P1-7): said in another sentence of the same text: the event is stayed, over, paid or settled
_OVER = re.compile(r"\b(?:stay(?:ed|s)?|set\w* aside|withdr[ae]w\w*|12a|cured|settled|quash\w*|revers(?:ed|es|al)|vacat\w*|repaid|regulari[sz]ed|terminat\w*)\b|"
                   r"\bsuspended by (?:the )?(?:nclat|nclt|sat|high court|supreme court|(?:appellate )?tribunal|court)\b|"       # LA01-6
                   r"\b(?:case|matter|proceedings?|petition|default)\b[^.;]{0,30}\bclosed\b", _I)


_PAID = re.compile(r"\b(?:was|were|has|have|is|been|stands) (?:(?:since|now|fully|duly|been) )*paid\b", _I)
# last audit 1 (LA01-6): a filing of a later day that takes an event back. Each clause that speaks of the event must do so itself
_THING = {"sebi_or_regulator_order": r"(?:orders?|directions?|restrictions?|debarment|ban|suspension|proceedings|attachment|moratorium|penalty)",
          "insolvency_or_nclt": r"(?:orders?|cirp|insolvency|petition|application|admission|proceedings|liquidation)",
          "fraud_or_forensic": r"(?:orders?|classification|proceedings|charges?|case|allegations?|fir)"}
_UNDONE = r"(?:stay(?:ed|s)|set aside|quash(?:ed|es)|suspended|vacated|reversed|revoked|recalled|lifted|removed|withdrawn|dropped|terminated|closed)"
_BACK = {t: [rf"\b{_UNDONE}\b[^.;]{{0,80}}\b{x}\b", rf"\b{x}\b[^.;]{{0,80}}\b{_UNDONE}\b"] for t, x in _THING.items()}
_BACK["insolvency_or_nclt"] += [r"\bwithdrawal\b[^.;]{0,60}\b(?:cirp|insolvency|petition|12a)\b"]
_BACK["debt_default_or_downgrade"] = [r"\bdefaults?\b[^.;]{0,80}\b(?:cured|regulari[sz]ed|rectified|made good|settled)\b",
                                      r"\b(?:interest|principal|dues|amounts?|instal\w*|default\w*)\b[^.;]{0,80}\bsince (?:been )?(?:fully )?(?:re)?paid\b"]
_BACK["auditor_resignation"] = [r"\bwithdr(?:awn|ew|aws?|awal)\b[^.;]{0,40}\bresignations?\b", r"\bresignations?\b[^.;]{0,60}\bwithdrawn\b"]
_BY_MISTAKE = (r"\b(?:earlier|previous|prior|said|above) (?:\w+ ){0,2}?(?:intimation|disclosure|announcement|filing|letter|submission)\b[^.;]{0,80}"
               r"\b(?:withdrawn|mistake|error|erroneous\w*|inadvertent\w*|incorrect)\b")
_UNDOES = re.compile(rf"\b(?:{_UNDONE}|withdr\w+|cured|regulari[sz]ed|rectified|made good|settled|(?:re)?paid|mistake|error|erroneous\w*|inadvertent\w*|incorrect)\b", _I)
_NOT_DONE = re.compile(r"\b(?:not|never|yet to|neither|to be)\s+(?:\w+\s+){0,2}?(?:cured|paid|repaid|settled|regulari[sz]ed|rectified|stayed|lifted|withdrawn|closed)\b", _I)


def takes_back(typ: str, text: str, names=()) -> bool:
    """LA01-6: does this text end or withdraw an earlier event of this type ("the default is cured", "SAT has stayed the order")?"""
    if typ not in _BACK or "..." in text or "\u2026" in text:
        return False
    hit = False
    for cl in map(_undot, clauses(text)):
        cl = _STILL_STANDS.sub("", cl)
        done = _NOT_DONE.sub(" ", cl)
        # "SAT has refused to stay the order": the word that undoes it must itself stand (subject.cue_is_void)
        words = [(m.start() + w.start(), m.start() + w.end()) for p in _BACK[typ] + [_BY_MISTAKE] for m in re.finditer(p, done, _I)
                 for w in [_UNDOES.search(m.group(0))] if w]
        if any(not subject.cue_is_void(done, a, b, names) for a, b in words):
            hit = True
        elif _any(KEYWORDS[typ], cl) and not classify(cl, names=names).get(typ, {}).get("negated"):
            return False
    return hit


def _is_over(typ: str, text: str, names=()) -> bool:
    """Does any sentence of the text take the event back? A plea that was refused, and a rating that is withdrawn after a D, do not."""
    for cl in map(_undot, clauses(text)):
        cl = _STILL_STANDS.sub("", cl)
        if typ == "debt_default_or_downgrade" and _PAID.search(cl):
            return True
        for m in _OVER.finditer(cl):
            if typ == "debt_default_or_downgrade" and re.match(WITHDRAW_CUE, m.group(0), _I):
                continue
            if not subject.cue_is_void(cl, m.start(), m.end(), names):
                return True
    return False


def _regulator_on_us(cl: str) -> bool:
    return bool(re.search(r"\b(?:directed|ordered|asked|advised|told) @C@ to (?:immediately )?(?:cease|stop|desist|halt|suspend)|@C@ (?:is |has been |was |to be )?(?:placed|put) under|\bsupers(?:ed|ess)\w* (?:of )?(?:the )?board(?! of directors of (?!@C@)| of (?!directors|@C@))", cl, _I)) or bool({"us", "loose"} & _targets(cl)) or any(
        _parties(cl, m.end())[0] in ("us", "own") for m in _OURS_AT.finditer(cl))


def filing_text_status(text: str) -> str:
    """'denied' | 'clarification' | 'plain' for a filing's FULL description (06-3): the runner's builder stores it with
    the fact, because the 200-character title can lose the words 'clarification sought' or 'denies'."""
    if re.search(r"\bden(?:y|ies|ied|ying)\b|\brefut\w*|\bbaseless\b", text, _I):
        return "denied"
    return "clarification" if _any(UNVERIFIED + [FILING_DOUBT], text) else "plain"


def filing_confirms(typ: str, text: str, names=()) -> bool:
    """True when a filing's text says, in one of FILING_CONFIRMS, that the event happened to the company itself: the
    clause that says so has nothing that turns it round and names no other company as the one it happened to, and
    nothing in the text makes it an unproven report. A text cut with '...' may have lost those words: never."""
    if "..." in text or "\u2026" in text or filing_text_status(text) != "plain":
        return False
    if _is_over(typ, text, names) or (typ == "debt_default_or_downgrade" and (
            _STATEMENT.search(text) or _OF_A_PERIOD.search(text) and not _WITH_AMOUNT.search(text))):
        return False
    for cl in map(_undot, clauses(subject.mark(_without_old_grade(typ, text), names))):
        cl = re.sub(r"\bset\w* aside (?:the )?resolution plan\b", "", cl, flags=_I)
        # LA01-9: "admitted the application for initiation of CIRP" is an admission; LA01-10: "not able to pay" is no "not" about the event
        cl = re.sub(r"\b(admit(?:s|ted|ting)|admission of) (?:(?:the|an?|said) )*(?:petition|application)s?(?: filed[^.;]{0,60}?)?(?= for\b)", r"\1", cl, flags=_I)
        cl = re.sub(r"\bnot (?:been )?able to\b", "unable to", cl, flags=_I)
        cl = _STILL_STANDS.sub("", _ISSUER_LABEL.sub("", cl))
        if _any(FILING_CONFIRMS.get(typ, []), cl) is None or re.search(FILING_NOT_ITS_OWN, cl, _I):
            continue
        if typ in ("sebi_or_regulator_order", "fraud_or_forensic"):
            if _regulator_on_us(cl) and not order_is_on_others(typ, cl):
                return True
        elif re.search(r"\b(?:against|of|in respect of|on) @C@", cl) or not (
                re.search(_SOMEONE_ELSE, cl) or re.search(_FIRM_WITHOUT_LTD, cl) or subject.names_a_group_firm(cl, names)):
            return True
    return False


# ---------- evidence from the two input kinds ----------
def _names_in(m: dict, *given) -> tuple[str, ...]:
    """Every way the text may write the resolved company or companies (redflags/subject.py)."""
    listed = m.get("names") or {}
    out = [n for s in m.get("symbols") or [] for n in subject.names_of(s, *given, listed.get(s))]
    return tuple(dict.fromkeys(out)) or subject.names_of(None, *given)


def official_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One official item -> (evidence, unresolved, ignored). resolve(text=..., subject=...) -> mapping dict."""
    title, raw = item.get("title", ""), item.get("raw_text", "")
    base = {"source": item["source"], "source_name": item.get("source_name"), "source_kind": "official",
            "title": title, "link": item["link"], "published_ist": item["published_ist"]}
    cat = item.get("category")
    if cat in SKIP_CATEGORIES:
        return [], [], [{**base, "reason": "not a company red flag: " + SKIP_CATEGORIES[cat]}]
    for pat, why in SKIP_TITLES:
        if re.search(pat, title, _I) and not re.search(_ACTS_ON_ONE, title, _I):
            return [], [], [{**base, "reason": "not a company red flag: " + why}]
    text = f"{title}. {raw}" if raw and raw != title else title
    m = resolve(text=text, subject=item.get("subject"))
    names = _names_in(m, item.get("subject"))
    found = classify(text, names=names)
    adverse = {t: f for t, f in found.items() if not f["negated"]}
    if not adverse:
        if found:
            t, f = next(iter(found.items()))
            return [], [], [{**base, "reason": f"negated: '{f['cue']}' ({LABELS[t]})"}]
        return [], [], []          # nothing adverse at all: not listed, only counted
    # audit #4 A1: judged for each event, as for a paper: an order on the company itself, or another event, stays
    adverse = {t: f for t, f in adverse.items() if not traded_by_others(t, text, names)}
    if not adverse:
        return [], [], [{**base, "reason": TRADED_WHY}]
    if m["status"] != "resolved":
        return [], [{**base, "types": sorted(adverse), "reason": m["how"]}], []
    ev = []
    for sym in m["symbols"]:
        # audit 1 (R1): judged for each company by its own names: "order on ABC; XYZ is the complainant" is no order on XYZ
        own = _names_in({**m, "symbols": [sym]}, item.get("subject")) if len(m["symbols"]) > 1 else names
        for typ, f in adverse.items():
            ev.append({**base, "symbol": sym, "type": typ, "keyword": f["keyword"], "minor": is_minor(text, found, typ),
                       "person_level": about_a_person_or_matter(typ, text, own) or event_of_a_relative(typ, text, own)
                       or done_to_the_company(typ, text, own) or bool(m.get("joint")),
                       "unverified": f["unverified"],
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
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(f.get("edition_date"))):       # "2026-W53-2" is a date to Python
            raise ValueError
        dt.date.fromisoformat(str(f.get("edition_date")))
    except ValueError:
        errs.append("edition_date must be YYYY-MM-DD")
    if not (f.get("company") or f.get("symbol")):
        errs.append("company or symbol needed")
    errs += [f"{k} must be a text" for k in ("company", "symbol", "summary") if f.get(k) and not isinstance(f[k], str)]
    if not isinstance(f.get("page"), int) or isinstance(f.get("page"), bool) or f["page"] < 1:
        errs.append("page must be a whole number >= 1")
    if "hard_event" in f and not isinstance(f["hard_event"], bool):
        errs.append("hard_event must be true/false")
    if f.get("summary") and len(str(f["summary"]).split()) > 40:
        errs.append("summary longer than 40 words")
    return errs


# B1-2 (G002 phase 1, D79): a newspaper item counts as grounded only when the reader's copy check could test its
# summary against the page's own text layer. B7 (G002 phase 2, OCR in the reader session) adds "OCR_PASS" here.
GROUNDED_COPY_STATUSES = frozenset({"PASS", "TRIMMED"})
SCANNED_WHY = "read from a scanned page image; grounding not possible"
NO_COPY_CHECK_WHY = "no copy check recorded for this item; grounding not possible"
# GR-2 (D96): an item read by the Gemini reader (flat key reader = "gemini", set by news_adapter from source.reader)
# is never grounded in stored page text, whatever its copy-check status: SUSPECTED until an NSE filing confirms it.
GEMINI_WHY = "read by the Gemini reader, not grounded in stored page text (D96): SUSPECTED until an NSE filing confirms it"


def copy_check_why(fact: dict) -> str | None:
    """None when the item's copy_check status (flat key copy_check_status, set by news_adapter) is a grounded
    status; otherwise the plain reason it is UNVERIFIED. Fail closed: a missing status is unverified too.
    A Gemini reader item (GR-2, D96) is always unverified."""
    if fact.get("reader") == "gemini":
        return GEMINI_WHY
    st = fact.get("copy_check_status")
    if st in GROUNDED_COPY_STATUSES:
        return None
    if st == "UNVERIFIABLE_SCANNED":
        return SCANNED_WHY
    if not st:
        return NO_COPY_CHECK_WHY
    return f"copy check {str(st)[:40]}: grounding on the page text not shown"


# G262: the longest page label is 'p.1234 (printed)' (16 characters, news_adapter.page_label); the old cap of 12 cut
# the Gemini reader's printed label to 'p.7 (printed' (13 characters).
PAGE_LABEL_MAX = 16


def newspaper_evidence(fact: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One newspaper red-flag fact (Step 2B shape) -> (evidence, unresolved, ignored).
    B1-2 (G002): an item whose copy check is not PASS / TRIMMED (a scanned page, or no copy check at all) is
    UNVERIFIED: SUSPECTED only, never a hard event, never counted toward "two papers" (level_for)."""
    ref = (f"{fact.get('paper')} {fact.get('edition_date')} {fact.get('page_label') or 'p.' + str(fact.get('page'))}"
           if isinstance(fact, dict) else "?")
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
    if fact.get("page_label"):
        base["page_label"] = str(fact["page_label"])[:PAGE_LABEL_MAX]
    pp = fact.get("printed_page")
    if isinstance(pp, int) and not isinstance(pp, bool) and pp >= 1:
        base["printed_page"] = pp          # G262: the paper's own folio, next to page_label; `page` stays the key
    if fact.get("unresolved_reason"):      # the 2B resolver found no NSE symbol (contract C4): stays unresolved
        m = {"status": "unresolved", "how": str(fact["unresolved_reason"])}
    else:
        m = resolve(symbol=fact.get("symbol"), company=fact.get("company"))
    names = _names_in(m, fact.get("company"))
    found = classify(summary, names=names) if summary else {}
    if typ not in ADVERSE_EVENT_TYPES:
        adverse = [t for t, f in found.items() if not f["negated"]]
        if not adverse:
            return [], [], [{**base, "reason": f"type '{typ}' is not an adverse event and the summary names none"}]
        typ = adverse[0]
    elif typ in found and found[typ]["negated"]:
        return [], [], [{**base, "reason": f"negated in the summary: '{found[typ]['cue']}'"}]
    elif summary and typ not in found:
        cue = negation_without_keyword(typ, summary, names)
        if cue:
            return [], [], [{**base, "reason": f"negated in the summary: '{cue}' (the summary does not report "
                                               f"a {LABELS[typ]})"}]
    if only_the_scrip_is_named(typ, summary, names):
        return [], [], [{**base, "reason": TRADED_WHY}]
    if m["status"] != "resolved":
        # OPS-12: the same evidence the rules would have built, kept with the unresolved item so the flag can be
        # SHOWN with its would-be level (it never vetoes anything: there is no symbol to veto).
        w_why = (copy_check_why(fact) if (summary and typ in found and not found[typ]["unverified"]) else
                 "no summary to check (not given, or removed by the copy check)" if not summary else
                 "the summary's words do not show the stated event type" if typ not in found else
                 "clarification sought or given")
        w_minor = is_minor(summary, found, typ)
        would = {"type": typ, "unverified": w_why is not None, "unverified_why": w_why, "minor": w_minor,
                 "hard": (w_why is None) and (not w_minor) and (not order_is_on_others(typ, summary, names)) and not done_to_the_company(typ, summary, names)
                 and is_hard(typ, summary), "person_level": order_is_on_others(typ, summary, names) or done_to_the_company(typ, summary, names)}
        return [], [{**base, "types": [typ], "reason": m["how"], "would_be": would}], []
    # AI proposes, code decides (AD6; audit 9 Dec 2026, OPS-02): the reader's type and hard_event flag count only
    # when the summary's own words show the event. No summary, or a summary without the type's keywords ->
    # UNVERIFIED (SUSPECTED only; does not count towards "two papers"); never a hard event.
    why = None
    if not summary:
        why = "no summary to check (not given, or removed by the copy check)"
    elif typ not in found:
        why = "the summary's words do not show the stated event type"
    elif found[typ]["unverified"]:
        why = "clarification sought or given"
    else:
        why = copy_check_why(fact)          # B1-2: scanned page or no copy check -> not grounded
    unverified = why is not None
    minor = is_minor(summary, found, typ)          # as for official items
    # audit #2 A-F6: the same test as for an official item (D20); audit 1 (R1): also when only a person is named
    person = (order_is_on_others(typ, summary, names) or names_only_a_person(summary, names) and typ in _REGULATOR_TYPES
              or event_of_a_relative(typ, summary, names) or only_names_the_matter(typ, summary, names) or done_to_the_company(typ, summary, names))
    hard = (not unverified) and (not minor) and (not person) and is_hard(typ, summary)
    return [{**base, "symbol": s, "type": typ, "keyword": found[typ]["keyword"] if typ in found else None,
             "minor": minor, "person_level": person, "unverified": unverified, "unverified_why": why,
             "hard": hard, "resolved_by": m["how"]} for s in m["symbols"]], [], []


def headline_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One headline red flag from engine/news/feeds.redflag_items -> (evidence, unresolved, ignored).
    The type is re-checked on the headline here (code decides, AD6); SUSPECTED only (see level_for)."""
    base = {"source": item.get("source") or "headline", "source_kind": "headline", "title": item.get("title"),
            "link": item.get("link"), "published_ist": item.get("published_ist"), "feed_id": item.get("feed_id")}
    typ = item.get("type")
    title = item.get("title") or ""
    m = resolve(symbol=item.get("symbol"))
    names = _names_in(m)
    if traded_by_others(typ, title, names):             # audit #4 A1
        return [], [], [{**base, "reason": TRADED_WHY}]
    found = headline_types(title, names)
    if typ not in ADVERSE_EVENT_TYPES or typ not in found or found[typ]["negated"]:
        why = ""
        if typ == "debt_default_or_downgrade" and not headline_credit_event(title):
            why = " (a rating of the shares by a broker or analyst, or no credit-rating word: not a credit event)"
        return [], [], [{**base, "reason": f"headline does not carry an un-negated '{typ}' event{why}"}]
    if not str(item.get("link") or "").startswith("https://") or not item.get("published_ist"):
        return [], [], [{**base, "reason": "headline without an https link or a time"}]
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    return [{**base, "symbol": s, "type": typ, "keyword": found[typ]["keyword"], "minor": False,
             "person_level": False, "unverified": True, "hard": False, "resolved_by": "headline on the group" if item.get("at_group") else "headline feed symbol"}
            for s in m["symbols"]], [], []


def filing_evidence(item: dict, resolve) -> tuple[list[dict], list[dict], list[dict]]:
    """One NSE exchange-filing fact (branch filings-facts, published by the GitHub runner; until 23 Dec 2026 by the 09:30
    reader task's filings step; shape in
    redflags/filings.py) -> (evidence, unresolved, ignored).

    The digest proposes the type; code decides (AD6). The type is checked against the keyword rules on
    title + summary: negated there -> ignored; not found there -> kept as an UNVERIFIED official item
    (SUSPECTED: blocks buys, no forced sale). D20 for exchange filings: a filing is CONFIRMED only when its
    text is one of the exact events of FILING_CONFIRMS that happened to the company itself (06-1); every other filing
    (e.g. a pledge creation, a promoter sale, a guidance cut, a minor penalty) is SUSPECTED."""
    typ = str(item.get("type") or "").strip()
    title, summary = str(item.get("title") or ""), str(item.get("summary") or "")
    # 06-7: text_status is set by the GitHub runner's builder only (filings.items_from drops it from any other file)
    by = "GitHub runner" if item.get("text_status") else "reader task"
    base = {"source": "nse_filings", "source_kind": "official", "filing": True,
            "source_name": f"NSE exchange filing ({item.get('source') or 'NSE-RSS'}), read by the {by}",
            "read_by": f"{by} (the engine did not fetch this filing itself; verify it on the NSE link)",
            "title": title, "link": item.get("link"), "published_ist": item.get("published_ist")}
    if typ not in ADVERSE_EVENT_TYPES:
        return [], [], [{**base, "reason": f"filing type '{typ}' is not an adverse event type"}]
    # G346: the runner's summary is built by code and only repeats the type and its keyword, so it proves nothing
    text = f"{title}. {summary}" if summary and not item.get("text_status") else title
    m = resolve(symbol=item.get("symbol"), company=item.get("company"))
    names = _names_in(m, item.get("company"))
    found = classify(text, names=names)
    # last audit 1 (LA01-6): the company ends or withdraws an earlier event. evaluate() lowers what came before it; when the words themselves
    # say that there is no event, the filing alone makes no flag
    if item.get("text_status") == "over" and m["status"] == "resolved":
        return [{**base, "symbol": s, "type": typ, "keyword": None, "minor": False, "person_level": False, "unverified": True, "unverified_why": OVER_WHY,
                 "hard": False, "strong_cue": False, "resolved_by": m["how"], "takes_back": True,
                 "no_event": bool(typ not in found or found[typ]["negated"])} for s in m["symbols"]], [], []
    if typ in found and found[typ]["negated"]:
        return [], [], [{**base, "reason": f"negated in the filing text: '{found[typ]['cue']}'"}]
    if typ not in found:
        cue = negation_without_keyword(typ, text, names)
        if cue:
            return [], [], [{**base, "reason": f"negated in the filing text: '{cue}' (the text does not report "
                                               f"a {LABELS[typ]})"}]
    if traded_by_others(typ, text, names):              # audit #4 A1
        return [], [], [{**base, "reason": TRADED_WHY}]
    if m["status"] != "resolved":
        return [], [{**base, "types": [typ], "reason": m["how"]}], []
    # OPS-15 (audit 9 Dec 2026): the reader's own summary cannot confirm the reader's own type. The type's keywords
    # must be in the filing TITLE (the exchange's words); the hard test and the strong cue are read from the title
    # too. A type shown only by the summary is UNVERIFIED (SUSPECTED: blocks buys, no forced sale). Small-action and
    # person-level cues may come from either text: they can only lower a level.
    in_title = classify(title, names=names)
    confirmed_by_keywords = typ in in_title and not in_title[typ]["negated"]
    unverified = (not confirmed_by_keywords) or in_title[typ]["unverified"]
    why = (None if not unverified else
           "clarification sought or given" if confirmed_by_keywords else
           "the filing title does not show the stated event type (only the reader's summary does)" if typ in found
           else "neither the filing title nor the summary shows the stated event type")
    minor = is_minor(text, found, typ)
    person = order_is_on_others(typ, text, names) or done_to_the_company(typ, text, names) or (
        typ in _REGULATOR_TYPES and names_only_a_person(text, names))     # audit #3 A3
    # NF-1 G120: an item with no filing link of its own (the feed URL or a listing page is cited) or with no date in
    # the feed (the fetch time is used) cannot be checked on the filing itself: SUSPECTED only, never a forced sale.
    if item.get("link_kind") == "feed" or item.get("date_kind") == "fetched":
        unverified = True
        why = "; ".join(x for x in (why, "no filing link of its own (only the NSE feed or a listing page is cited)"
                                    if item.get("link_kind") == "feed" else None,
                                    "the NSE feed gives no date (the fetch time is used)"
                                    if item.get("date_kind") == "fetched" else None) if x)
    # 06-3: the runner's builder read the FULL description and stored what it says; a title that is not cut is read again
    cut = "..." in title or "\u2026" in title          # audit #4 A9: the same two signs as in filing_confirms
    own = filing_confirms(typ, title, names) or (cut and item.get("confirms") == "full_text")
    if item.get("text_status") in ("clarification", "denied"):
        unverified = True
        why = "; ".join(x for x in (why, "the company denies it" if item["text_status"] == "denied"
                                    else "clarification sought or given") if x)
    hard = strong = own and not unverified
    return [{**base, "symbol": s, "type": typ,
             "keyword": in_title[typ]["keyword"] if confirmed_by_keywords else None,
             "minor": minor, "person_level": person, "unverified": unverified, "unverified_why": why, "hard": hard,
             "strong_cue": strong, "resolved_by": m["how"]} for s in m["symbols"]], [], []


# ---------- levels ----------
OVER_WHY = "a later filing says that it is over or was a mistake"
# whose order it is: a tax order that falls takes nothing away from SEBI's ban
_AUTHORITY = {"sebi": r"\bsebi\b|\bsat\b|securities appellate", "rbi": r"\brbi\b|reserve bank", "ed": r"(?-i:\bED\b)|enforcement directorate|directorate of enforcement|pmla",
              "tax": r"income[- ]tax|(?-i:\bI-?T\b)|\bgst\b|customs|excise|\btax\b", "cbi": r"\bcbi\b|central bureau", "sfio": r"\bsfio\b|serious fraud",
              "irdai": r"\birdai?\b", "cci": r"\bcci\b|competition commission", "fda": r"\b(?:us ?)?fda\b"}


def _authorities(e: dict) -> set:
    text = f"{e.get('title') or ''} {e.get('summary') or ''} {str(e.get('source') or '').replace('_', ' ')}"
    return {a for a, p in _AUTHORITY.items() if re.search(p, text, _I)}


def _lowers(back: dict, e: dict) -> bool:
    """Does this filing end the event of this older evidence? For a regulator's action only when it speaks of the same authority, or says
    that an earlier filing was a mistake."""
    if e.get("takes_back") or e["source_kind"] == "headline" or dt.datetime.fromisoformat(e["published_ist"]) >= dt.datetime.fromisoformat(back["published_ist"]):
        return False
    return e["type"] not in _REGULATOR_TYPES or bool(_authorities(back) & _authorities(e)) or (
        not _authorities(back) and bool(re.search(_BY_MISTAKE, back.get("title") or "", _I)))


def _taken_back(evs: list[dict]) -> list[dict]:
    """LA01-6: the evidence of one (symbol, type), with everything older than the last filing that takes it back lowered to "not proven".
    An event after that filing stands. A group that holds nothing but "there is no such event" is empty."""
    backs = [e for e in evs if e.get("takes_back")]
    evs = [{**e, "unverified": True, "unverified_why": OVER_WHY, "hard": False} if any(_lowers(b, e) for b in backs) else e for e in evs]
    return [] if all(e.get("no_event") for e in evs) else evs


def _evidence_key(e):
    if e["source_kind"] == "official":
        # LA01-14 (b): a link that many items share (the feed, a listing page) is no name for one filing: the title goes with it
        own = re.search(r"\.(?:pdf|xml|zip|html?)$", e["link"], _I) and "/rss" not in e["link"].lower()
        # Block 4: a release of RBI or IBBI without an address of its own has the address of the list, which is one word behind the host
        shared = e.get("filing") or re.fullmatch(r"https://[^/]+/[^/?#]+", e["link"])
        return ("official", e["link"].lower(), e["symbol"], e["type"], "" if own or not shared else e.get("title"),
                "" if own or not shared or e.get("filing") else str(e.get("published_ist"))[:10])
    if e["source_kind"] == "headline":
        return ("headline", e["link"].lower(), e["symbol"], e["type"])
    return ("newspaper", e["paper"], e["edition_date"], e["page"], e["symbol"], e["type"])


def within_window(evidence: list[dict], now: dt.datetime, lookback_days: float, future_hours: float):
    """-> (fresh, ignored). Stale (older than the lookback) and future-dated evidence is set aside."""
    fresh, ignored = [], []
    oldest = now - dt.timedelta(days=lookback_days)
    newest = now + dt.timedelta(hours=future_hours)
    for e in evidence:
        try:                                    # audit 1 (R1): one item with a bad time never stops the red flags of the day
            t = dt.datetime.fromisoformat(e["published_ist"])
        except (TypeError, ValueError):
            ignored.append({**e, "reason": f"no readable time: {str(e.get('published_ist'))[:40]!r}"})
            continue
        if t.tzinfo is None:                    # the field is IST by its name
            t = t.replace(tzinfo=IST)
            e = {**e, "published_ist": t.isoformat()}
        if t < oldest:
            ignored.append({**e, "reason": f"stale: published {t.date()} (lookback {lookback_days:g} days)"})
        elif t > newest:
            ignored.append({**e, "reason": f"future-dated: {e['published_ist']}"})
        else:
            fresh.append(e)
    return fresh, ignored


PLEDGE_PAIR_DAYS = 7          # Dec15: two pledge reports are the same event only when dated at most 7 days apart


def _publications(news: list[dict]) -> dict[str, str]:
    """{publication: how it is shown} of the items. A paper is its code; a magazine its name (12-2): MAG1..MAG9 are only
    the day's upload order, so the same weekly can be MAG1 one day and MAG2 the next."""
    out = {}
    for e in news:
        mag = EXTRA_CODE.match(e["paper"])
        out.setdefault(_publication(e), f"{e['paper']} ({e['source']})" if mag and e.get("source") else e["paper"])
    return out


# audit 1 (R1): a file read as an extra source that is really one of the four papers is that paper, not a second one
_PAPER_BY_NAME = {n: c for c, full in PAPERS.items() for n in (c.lower(), full.lower(), "the " + full.lower())} | {"livemint": "Mint"}


def _publication(e: dict) -> str:
    if not EXTRA_CODE.match(e["paper"]):
        return e["paper"]
    name = " ".join(str(e.get("source") or e["paper"]).lower().split())
    return _PAPER_BY_NAME.get(name, name)


def two_papers(typ: str, news: list[dict]) -> tuple[list[str], str | None]:
    """The newspaper items of one (symbol, type) -> (the papers that confirm it, or []; why two papers do not, or None).
    Jay's answers of 10 Dec 2026: two different papers confirm only a serious (hard-capable) event type (Dec3), never a
    small action (Dec13); a pledge is the exception - two reports at most PLEDGE_PAIR_DAYS apart (Dec15). An unverified
    item never counts (OPS-02, B1-2, D96)."""
    ok = [e for e in news if not e.get("unverified")]
    full = [e for e in ok if not e.get("minor") and not e.get("person_level")]
    shown = _publications(ok)
    names = sorted(shown[x] for x in {_publication(e) for e in full})
    said = sorted(shown.values())
    if len(said) < 2:
        return [], None
    if typ == "pledge_increase":
        day = lambda e: dt.date.fromisoformat(e["edition_date"])  # noqa: E731
        pair = {shown[_publication(x)] for a in full for b in full if _publication(a) != _publication(b)
                and abs((day(a) - day(b)).days) <= PLEDGE_PAIR_DAYS for x in (a, b)}
        if pair:
            return sorted(pair), None
        why = f"pledge reports more than {PLEDGE_PAIR_DAYS} days apart are not taken as the same event (Dec15)"
    elif typ not in HARD_ALWAYS | HARD_CONDITIONAL:
        why = "not a serious event type (Dec3)"
    elif len(names) < 2:
        why = ("the company is not the one accused, or the order is on somebody else (D20)" if any(e.get("person_level") for e in ok)
               else "a small regulatory step (Dec13)")
    else:
        return names, None
    return [], f"two papers ({', '.join(said)}), but {why}: blocks buys, no forced sale"


def level_for(evs: list[dict]) -> tuple[str, bool, list[str]]:
    """Evidence for one (symbol, type) -> (level, hard_event, reasons)."""
    official = [e for e in evs if e["source_kind"] == "official"]
    # an exchange filing (W6) counts as a strong official item only when it is a hard event or carries a strong cue
    strong = [e for e in official if not e["minor"] and not e["person_level"] and not e.get("unverified")
              and (not e.get("filing") or e.get("hard") or e.get("strong_cue"))]
    news = [e for e in evs if e["source_kind"] == "newspaper"]
    papers = sorted(_publications([e for e in news if not e.get("unverified")]).values())
    paper_hard = [e for e in news if e["hard"] and not e.get("unverified") and not e.get("minor")]
    hard = any(e["hard"] for e in evs if e["source_kind"] != "headline")   # a headline is never hard
    reasons = []
    if strong:
        reasons.append("official item: " + ", ".join(sorted({e["source"] for e in strong})))
    pair, pair_why = two_papers(evs[0].get("type"), news)
    if pair:
        reasons.append("reported by two or more papers: " + ", ".join(pair))
    if paper_hard:
        reasons.append("hard event reported by " + ", ".join(sorted({e["paper"] for e in paper_hard})))
    if reasons:
        return CONFIRMED, hard, reasons
    heads = [e for e in evs if e["source_kind"] == "headline"]
    unv = [e for e in evs if e["source_kind"] != "headline" and e.get("unverified")]
    if unv:
        whys = sorted({e.get("unverified_why") or "clarification sought or given" for e in unv})
        reasons.append("unverified report (" + "; ".join(whys) + "): blocks buys, no forced sale")
    if [e for e in official if not e.get("unverified")]:
        if any(e["minor"] for e in official if not e.get("unverified")):
            why = "minor regulatory step, D20 (amended 8 Dec 2026)"
        elif any(e.get("filing") for e in official) and not any(e["person_level"] for e in official):
            why = "exchange filing that is not a hard or strong action, D20 (W6)"
        else:
            why = ("order against a person or in a matter of the company, not shown to be against the company itself, "
                   "D20 (amended 8 Dec 2026)")
        reasons.append(f"official item, {why}: blocks buys, no forced sale")
    if pair_why:
        reasons.append(pair_why)
    elif papers:
        small = any(e.get("minor") for e in news if not e.get("unverified"))
        reasons.append("one paper only (" + papers[0] + ")" + (", a small regulatory step" if small else "")
                       + ": blocks buys until confirmed")
    if heads:
        srcs = sorted({e["source"] for e in heads})
        reasons.append("headline only (" + ", ".join(srcs[:4]) + "): SUSPECTED - check before deciding, no new "
                       "buys; a headline never confirms (9 Dec 2026)"
                       + ("; at the group, the headline does not name this company" if all(e.get("resolved_by") == "headline on the group" for e in heads) else ""))
    return SUSPECTED, hard, reasons


def company_key(text) -> str:
    """'SpiceJet Ltd.' and 'Spicejet' -> 'spicejet' (case, punctuation and a trailing Ltd/Limited ignored)."""
    t = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()
    return re.sub(r"\s+(?:ltd|limited)$", "", t)


def unresolved_newspaper_groups(unresolved: list[dict], now: dt.datetime, lookback_days: float = 30,
                                future_hours: float = 2) -> list[dict]:
    """Newspaper red flags about a company the resolver could not tie to an NSE symbol of the universe (audit
    9 Dec 2026, OPS-12: 13 of 19 red-flag facts on 9 Dec, ten about one airline, were silently dropped).
    Grouped by (company as printed, type) and levelled by the SAME rules as resolved flags (level_for) - the
    'would-be' level. For display only: with no symbol nothing is vetoed or sold. Newest first inside a level."""
    evs = []
    for u in unresolved:
        w = u.get("would_be")
        if u.get("source_kind") != "newspaper" or not isinstance(w, dict) or not company_key(u.get("company")):
            continue
        evs.append({**{k: u.get(k) for k in ("source", "source_kind", "paper", "page", "page_label", "edition_date",
                                              "source_ref", "published_ist", "company", "summary", "id", "reason")},
                    **({"printed_page": u["printed_page"]} if u.get("printed_page") is not None else {}),
                    **w, "symbol": company_key(u["company"])})   # G262: the folio rides along; the keys stay on page
    fresh, _ = within_window(evs, now, lookback_days, future_hours)
    seen, groups = set(), {}
    for e in fresh:
        k = (e["paper"], e["edition_date"], e["page"], e["symbol"], e["type"])
        if k in seen:
            continue
        seen.add(k)
        groups.setdefault((e["symbol"], e["type"]), []).append(e)
    out = []
    for (_key, typ), g in groups.items():
        level, hard, reasons = level_for(g)
        g = sorted(g, key=lambda e: (e["edition_date"], e["paper"], e["page"]), reverse=True)
        out.append({"company_text": str(g[0]["company"])[:100], "type": typ, "would_be_level": level,
                    "hard_event": hard, "reasons": reasons, "papers": sorted({e["paper"] for e in g}),
                    "refs": [e["source_ref"] for e in g][:8], "edition_date": g[0]["edition_date"],
                    "summary": next((e["summary"] for e in g if e.get("summary")), None),
                    "why_unresolved": str(g[0].get("reason") or "no NSE symbol found")[:200], "mentions": len(g)})
    return sorted(out, key=lambda r: (r["would_be_level"] != CONFIRMED, _neg_date(r["edition_date"]),
                                      r["company_text"].lower(), r["type"]))


def _neg_date(d) -> str:
    return "".join(chr(0x10FFFF - ord(c)) for c in str(d or ""))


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
        evs = _taken_back(evs)
        if not evs:
            continue
        level, hard, reasons = level_for(evs)
        evs = sorted(evs, key=lambda e: dt.datetime.fromisoformat(e["published_ist"]), reverse=True)
        out.append({"symbol": sym, "type": typ, "level": level, "hard_event": hard, "reasons": reasons, "evidence": evs})
    return {"groups": out, "unresolved": unresolved, "ignored": ignored,
            "newspaper_unresolved": unresolved_newspaper_groups(unresolved, now, lookback_days, future_hours),
            "counts": {"official_items": len(official_items), "newspaper_facts": len(newspaper_facts),
                       "filing_items": len(filing_items), "headlines": len(headline_items),
                       "not_adverse": not_adverse, "evidence": len(dedup), "duplicates_merged": dups,
                       "flags": len(out), "confirmed": sum(g["level"] == CONFIRMED for g in out),
                       "suspected": sum(g["level"] == SUSPECTED for g in out),
                       "unresolved": len(unresolved), "ignored": len(ignored)}}
