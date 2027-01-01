"""Who is a red-flag text about? (audit of 21 Dec 2026, findings 06-1, 06-2, 06-6, 06-8 and F7.) Stdlib only, pure.

The keyword table (rules.KEYWORDS) finds the EVENT; this module says whether the event happened to the listed company
itself. mark() replaces the company's own names ("Paytm", "One 97 Communications Limited", "the Company") by one
token, so the cues below can tell "NCLT rejects Paytm's insolvency plea against WinZO" (Paytm is the claimant) from
"NCLT admits insolvency plea against Paytm" (Paytm is the target). Used only to say "not about this company" or "this
negation cue does not count"; a text without any name of the company keeps the keyword rules' answer.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

ALIASES = Path(__file__).resolve().parents[1] / "news" / "aliases.csv"
UNIVERSE = Path(__file__).resolve().parents[1] / "config" / "universe" / "nifty500.csv"
C = "@C@"                                   # the listed company, after mark()
_I = re.IGNORECASE
_SELF = r"\b(?:the|our) (?:company|corporation|issuer)\b"
_SELF_BANK = r"\b(?:the|our) (?:bank|lender)\b"       # only when the listed company is itself a bank or lender
_CORP = re.compile(r"[\s,]+(?:limited|ltd\.?|india|\(india\)|corporation|company|co\.?|industries|enterprises)$", _I)
# a first word that is a group, a place or a common word: never used alone as the company's name
_NOT_ALONE = {"adani", "aditya", "bajaj", "bank", "bharat", "birla", "central", "general", "godrej", "great", "hdfc",
              "hindustan", "icici", "india", "indian", "jindal", "life", "mahindra", "national", "new", "north", "oil",
              "power", "reliance", "state", "south", "tata", "union", "united", "shipping", "steel", "housing", "one", "yes"}
# audit 1 (R1): first words that two or more companies of NSE's main market share (all_companies.csv, 30 Dec 2026): "Torrent Power" is
# not Torrent Pharmaceuticals. The full listed name and the short names of aliases.csv still count
_SHARED_FIRST = frozenset("""aarti aegis allied anand apollo asahi asian atul azad balkrishna beml bharti black blue bosch brigade canara
    cholamandalam clean concord cyient dalmia deepak elgi emami embassy finolex global gujarat hero iifl indraprastha inox international jain
    jubilant jupiter jyoti kalpataru kirloskar krishna lloyds mahanagar muthoot nmdc ntpc phoenix piramal premier prime punjab shree shriram
    shyam siemens star sundaram supreme swan torrent triveni usha vardhman vedanta vishal waaree welspun zydus""".split())
_LENDER = re.compile(r"\b(?:bank|financ\w*|housing|capital|insurance|credit|lic|lici|sbi|nbfc|loans?)\b", _I)


@lru_cache(maxsize=4)
def _known(path: Path, col: str) -> dict:
    """{SYMBOL: [names]} of one CSV (aliases.csv, nifty500.csv); {} when unreadable (the text's own name is used)."""
    out: dict[str, list[str]] = {}
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                if r.get("symbol") and r.get(col):
                    out.setdefault(r["symbol"].strip().upper(), []).append(r[col].strip())
    except OSError:
        pass
    return out


def names_of(symbol: str | None, *names) -> tuple[str, ...]:
    """The ways a text may write this company: the given names and the listed name of the symbol, the same without
    Limited / India / Industries, the first word when it is distinctive, the short names of engine/news/aliases.csv,
    and the NSE symbol."""
    out = []
    sym = (symbol or "").strip().upper()
    for n in list(names) + _known(UNIVERSE, "company_name").get(sym, []):
        n = " ".join(str(n or "").split())
        while n:
            out.append(n)
            short = _CORP.sub("", n)
            if short == n or len(short) < 3:
                break
            n = short
        first = n.split()[0] if n else ""
        # audit 1 (P1-5): the list writes "Co." and "Corp.", the regulators the whole word
        out += [w for x in out for w in [re.sub(r"\bCorp\b\.?", "Corporation", re.sub(r"\bCo\b\.?", "Company", x))] if w != x]
        out += [w for x in out if (m := re.match(r"(?:[A-Z]\.\s*){2,}|(?:[A-Z]\s){2,}", x))      # "J.K. Cement" = "JK Cement" = "J K Cement"
                for w in (sep.join(re.findall("[A-Z]", m[0])) + " " + x[m.end():].strip() for sep in ("", " "))]
        if len(first) >= 4 and first.isalpha() and first.lower() not in _NOT_ALONE | _SHARED_FIRST:
            out.append(first)
    if sym:
        out += _known(ALIASES, "alias").get(sym, []) + [sym]
    return tuple(dict.fromkeys(x for x in out if x))


@lru_cache(maxsize=4096)
def _names_re(names: tuple[str, ...]):
    many = sorted({n for n in names if " " in n}, key=len, reverse=True)
    one = sorted({n for n in names if " " not in n}, key=len, reverse=True)
    tail = r"(?:\s+(?:limited|ltd\b\.?))?"
    pats = []
    if many:
        pats.append(re.compile(r"(?<![\w&])(?:M/s\.? )?(?:" + "|".join(re.escape(n) for n in many) + r")(?![\w&])" + tail, _I))
    if one:                                 # one word: only as written (a name), never "wipro" inside other words
        pats.append(re.compile(r"(?<![\w&])(?:" + "|".join(re.escape(n) for n in one) + r")(?![\w&])(?:\s+(?:Limited|Ltd\b\.?))?"))
    return pats


# last audit 1 (LA01-4): "L&T Halol Shamlaji Tollway Limited" is a group company, not L&T: the company's name, then more words in capitals, then a
# company ending. A word that no name holds (a verb, an event, a link word) ends the search: "Wipro Bags Order From Alpha Limited"
_FIRM_ENDING = re.compile(r"(?:limited|ltd|llp|pvt|private|inc|gmbh|llc|plc|pte)\b\.?", _I)
_NO_PART_OF_A_NAME = re.compile(r"""(?:from|by|in|on|at|to|with|or|as|vs|versus|against|is|are|has|have|had|was|were|will|may|says?|said|over|after|amid|into|than|that|its|the|
    under|informed|sebi|rbi|nclt|nclat|sat|cbi|ed|orders?|defaults?|defaulted|fraud|resign\w*|auditors?|penalty|notice|shares?|stake|gets?|got|wins?|won|bags?|bagged|acquires?|acquired|
    buys?|bought|sells?|sold|sues?|moves?|files?|filed|signs?|signed|inks?|launch\w*|sets?|plans?|raises?|cuts?|approves?|appoints?|invests?|completes?|enters?|receives?|received|
    secures?|secured|partners|ties|drags?|pledg\w*|announces?|reports?|seeks?|denies|clarif\w*)\W*$""", _I | re.X)


def _another_firm(text: str, m: re.Match) -> bool:
    """Does the name found at m go on as the name of another firm?"""
    if re.search(r"\b(?:limited|ltd)\b\.?$", m.group(0), _I):
        return False
    words = re.match(r"(?:\s+\S+){1,9}", text[m.end():])
    for i, w in enumerate(words.group(0).split() if words else []):
        if _FIRM_ENDING.match(w):
            return True
        if not (re.match(r"[A-Z0-9(]", w) or w == "&" or i and re.fullmatch(r"and|of|for|-", w)) or _NO_PART_OF_A_NAME.match(w) or re.search(r"[,;:.]$", w):
            return False
    return False


_SHUT = "\u2060"


def names_a_group_firm(text: str, names=()) -> bool:
    """LA01-4: does the text name another firm whose name begins with the company's ("Wipro Airport IT Services Limited")?"""
    return any(_another_firm(text, m) for p in _names_re(tuple(names)) for m in p.finditer(text))


def mark(text: str, names=()) -> str:
    """The text with every mention of the company ("the company" included) replaced by @C@."""
    t = (text or "").replace("’", "'")
    for p in _names_re(tuple(names)):        # a name that belongs to another firm is closed (_SHUT), so that no shorter name is found in it
        t = p.sub(lambda m, whole=t: re.sub(r"(?<=\w)(?=\w)", _SHUT, re.sub(r"(?<=\b[A-Z])\.\s?(?=[A-Z]\b|\s)", "", m.group(0))) if _another_firm(whole, m) else C, t)
    t = t.replace(_SHUT, "")
    t = re.sub(_SELF, C, t, flags=_I)
    return re.sub(_SELF_BANK, C, t, flags=_I) if is_lender(names) else t


def is_lender(names) -> bool:
    return any(_LENDER.search(n) for n in names)


# ---------------------------------------------------------------- a negation cue that cancels nothing (06-6)
# "refuses to set aside the fraud classification", "plea to quash", "not stayed": the relief was not given.
_RELIEF = re.compile(r"\b(?:set\w* aside|quash\w*|stay\w*|withdr\w+|revo[ck]\w*|dismiss\w*|exonerat\w*|acquitt\w*|remov\w*|relax\w*|"
                     r"disposed of|lift\w*|drop\w*)\b", _I)
_REFUSED_BEFORE = re.compile(r"\b(?:refus\w*|declin\w*|fail(?:s|ed|ure)?|unable)\b(?:\s+\S+){0,6}\s*$", _I)
_ASKED_BEFORE = re.compile(r"\b(?:pleas?|petitions?|appeals?|applications?|bid|request|seek\w*|sought|mov(?:es|ed)|asks?|asked)\b"
                           r"(?:\s+\S+){0,6}?\s+(?:to\s+(?:(?:get|have)\s+(?:\S+\s+){0,3})?|seeking\s+(?:to\s+)?|"
                           r"for\s+(?:an?\s+|the\s+)?)$", _I)
_NOT_BEFORE = re.compile(r"\b(?:not|never|no|without|yet to)\s+(?:(?:been|be|yet|get|a|any)\s+){0,2}$", _I)
# the thing turned down is the company's own plea, or a plea against the adverse action
_OWN = r"(?:@C@|\bcompany|\bfirm|\bairline|\bpromoters?)"
_PLEA = r"(?:pleas?|petitions?|applications?|appeals?|claims?|requests?|review|challenge)"
_ADVERSE_OBJECT = (r"(?:insolvency|cirp|liquidation|bankruptcy|default|fraud|classification|penalt\w*|orders?|ban|curbs|"
                   r"attachment|admission|sebi|rbi|nclt|nclat|proceedings|show[- ]cause|notice|downgrade|debarment|"
                   r"suspension|demand|tag)")
_OWN_PLEA = re.compile(rf"{_OWN}(?:'s|s')\s+(?:\S+\s+){{0,3}}?{_PLEA}\b|{_OWN}\s+{_PLEA}\b|"
                       rf"\b{_PLEA}\s+(?:\S+\s+){{0,2}}?(?:by|of)\s+(?:the )?{_OWN}|"
                       rf"\b{_PLEA}\s+against\s+(?:(?!@C@)\S+\s+){{0,3}}?{_ADVERSE_OBJECT}\b", _I)
_TURNED_DOWN = re.compile(r"\b(?:dismiss\w*|reject\w*)\b", _I)
_UPHELD = re.compile(r"\b(?:uphold\w*|upheld)\b", _I)
# "sets aside the resolution plan", "vacates the stay", "revokes the banking licence": bad news, not relief
_GOOD_THING = re.compile(r"^(?:\S+\s+){1,2}?(?:the |its |a |an )?(?:\S+\s+){0,2}?(?:resolution plan|stay|relief|settlement|"
                         r"clean chit|acquittal|licen[cs]e|registration|approval|authorisation|authorization|"
                         r"orders? (?:rejecting|dismissing|refusing|quashing|staying))\b", _I)
# audit 1 (R1): the same said the other way round: "the banking licence was revoked"
_GOOD_THING_BEFORE = re.compile(r"\b(?:licen[cs]e|certificate of registration|registration|approval|authori[sz]ation|permission)\s+(?:of\s+(?:\S+\s+){1,6}?)?"
                                r"(?:(?:is|are|was|were|has|have|had|been|being|stands?|gets?|got)\s+){0,3}$", _I)
# AS-17: "revokes the credit line after default" takes money away; it does not take the default back
_CREDIT_CUT = re.compile(r"^(?:revo[ck]\w*|withdr\w+)\s+(?:of\s+)?(?:the |its |a |an |all )?(?:\S+\s+){0,2}?"
                         r"(?:credit (?:lines?|facilit\w+|limits?)|lines? of credit|"
                         r"(?:loan|bank|capital|funding|overdraft) (?:facilit\w+|limits?|lines?))\b", _I)


def cue_is_void(clause: str, start: int, end: int, names=()) -> bool:
    """True when a relief cue found at [start:end] of the clause cancels nothing: the relief was refused or only
    asked for, what was turned down is the company's own plea (or a plea against the adverse action), or what was
    set aside / revoked was itself good for the company."""
    cue = clause[start:end]
    if not (_RELIEF.search(cue) or _TURNED_DOWN.search(cue)):
        return False
    before = clause[:start]
    if _REFUSED_BEFORE.search(before) or _ASKED_BEFORE.search(before) or _NOT_BEFORE.search(before):
        return True
    if re.match(r"revok|withdr", cue, _I) and _GOOD_THING_BEFORE.search(before):
        return True
    if not re.search(r"\bstay\b", cue, _I) and (_GOOD_THING.match(clause[start:]) or _CREDIT_CUT.match(clause[start:])):
        return True
    if _TURNED_DOWN.search(cue):
        marked = mark(clause, names)
        return bool(_OWN_PLEA.search(marked) or _UPHELD.search(marked))
    return False


# ---------------------------------------------------------------- the event is not the company's own (06-8, F7)
_AGAINST_US = (r"(?!(?:the |its |a |an )?(?:@C@|company|firm|airline|promoters?|directors?|it\b|insolvency|cirp|liquidation|"
               r"bankruptcy|fraud|classification|admission|proceedings|sebi|rbi|nclt|nclat|ed\b|bse|nse|cci|dgca|exchanges?|"
               r"government|regulator|tax|gst|customs|income[- ]tax)"
               r"|(?:\S+\s+){0,4}?(?:orders?|ruling|verdict|judg\w*|penalt\w*|ban|notice|demand|classification|tag|suspension|"
               r"delisting|action|direction|directions|decision|ruling|restrictions?|curbs|downgrade|attachment)\b)")
_CLAIM = r"(?:pleas?|petitions?|applications?|suits?|complaints?)"      # an appeal is a defence, never a claim
_SUES = (r"(?:mov(?:es|ed)|fil(?:es|ed|ing)|drag(?:s|ged)|approach(?:es|ed)|sues?|sued|takes|took|seeks|sought|initiat(?:es|ed)|"
         r"lodg(?:es|ed)|petition(?:s|ed)|has moved|has filed)")
_THIRD = (r"(?:an?|one|some|certain|two|three|several|its)\s+(?:[\w-]+\s+){0,3}?(?:borrowers?|debtors?|customers?|clients?|"
          r"vendors?|suppliers?|dealers?|distributors?|developers?|builders?|competitors?|brokers?|third part(?:y|ies)|"
          r"(?:former|ex-?) ?employees?|(?:steel|power|realty|infra\w*|textile|sugar|pharma|private|real estate) "
          r"(?:firm|company|companies|firms))")
_LEGAL = {"insolvency_or_nclt", "debt_default_or_downgrade", "fraud_or_forensic", "sebi_or_regulator_order"}
_INSOLVENCY_WORD = r"insolven|\bcirp\b|bankrupt|liquidat|\bibc\b"

# (event types, pattern on the marked clause, pattern that switches it off or None)
_CLAUSE_CUES = [
    # the company is the claimant: "SBI moves NCLT against ...", "Paytm's insolvency plea against WinZO"
    (_LEGAL, rf"@C@(?:'s)?\s+(?:has |have |had |also )?{_SUES}\b[^.;:]{{0,80}}?\bagainst\s+{_AGAINST_US}", None),
    (_LEGAL, rf"@C@'s\s+(?:[^\s;:]+\s+){{0,6}}?{_CLAIM}\s+(?:filed )?against\s+{_AGAINST_US}", None),
    (_LEGAL, rf"\b{_CLAIM}\s+(?:moved |filed |initiated |brought |lodged )?by\s+@C@\s+against\s+{_AGAINST_US}", None),
    (_LEGAL, rf"\b(?:filing|filed|moved|initiat\w+|lodged)\b[^.;:]{{0,60}}\bagainst\s+(?:the )?{_THIRD}\b", r"against @C@"),
    # audit #2 A-F14: "moves NCLT seeking liquidation of vendor ABC": the claim is named by what is asked for, without "against"
    ({"insolvency_or_nclt"}, rf"@C@(?:'s)?\s+(?:has |have |had |also )?{_SUES}\b[^.;:]{{0,60}}?\b(?:seeking|for|to (?:start|initiate|begin))\s+"
                             r"(?:the )?(?:corporate )?(?:insolvency|cirp|liquidation|bankruptcy|winding[- ]up)(?:\s+(?:proceedings|"
                             r"resolution process|process))?\s+(?:of|against)\s+(?!(?:the |its |a |an )?(?:@C@|(?:company|firm|promoters?|"
                             r"itself|own|subsidiar\w*|unit|arm)\b))", r"against @C@"),     # audit #3 A1: no \b after @C@
    (_LEGAL, r"@C@ is (?:the |a )?(?:complainant|petitioner|informant|not a party)\b", None),
    (_LEGAL, r"\bon a complaint (?:filed |lodged |made )?by @C@", None),
    # audit 1 (R1): the Enforcement Directorate acts on somebody else and the company is only named later: "ED attaches assets of X,
    # alleges Acme's funds were routed back"
    ({"sebi_or_regulator_order"}, r"(?=.*@C@)(?<!@C@ )(?-i:\bED\b) (?:raids?|raided|search(?:es|ed)|summons?|summoned|attach(?:es|ed)|arrests?|arrested|"
                                  r"questions|questioned|books|booked)\s+(?!(?:(?:[^\s,;]|,(?=\d))+\s+){0,8}?@C@)", r"\b(?:against|on|by) @C@"),
    # the company won, or the order is a purchase order
    ({"sebi_or_regulator_order"}, r"@C@\s+(?:\w+\s+){0,2}?(?:wins?|won|bags?|bagged|secures?|secured|receives?|received|gets)\b"
                                  r"[^.;]{0,60}\border\b(?=[^.;]{0,30}\b(?:from|against|worth|for|of rs)\b)",
     r"\b(?:sebi|rbi|show[- ]cause|penalty|demand|gst|tax|debar\w*|restrain\w*)\b"),
    ({"sebi_or_regulator_order"}, r"\border (?:of|worth) (?:rs\.?|inr|usd|\u20b9|\$)|\border from (?:ntpc|nhai|railways?|"
                                  r"(?:an?|the) (?:\w+ ){0,3}?(?:client|customer|utility|company))\b",
     r"\b(?:penalty|demand|gst|tax|sebi|rbi|show[- ]cause|settlement)\b"),
    ({"sebi_or_regulator_order"}, r"\bin favou?r of @C@|\b(?:a )?third part(?:y|ies)\b|\bgranted to (?:a |its )?(?:competitor|rival)", None),
    ({"sebi_or_regulator_order"}, r"\bprosecution (?:lodged |launched |filed )?against (?:a |the )?(?:former|ex-?) ?employee", None),
    # the company is the victim, or the lender in somebody else's case
    ({"fraud_or_forensic", "sebi_or_regulator_order"}, r"\b(?:defraud\w*|cheat(?:ed|ing)|dup(?:ed|ing)|swindl\w*)\s+(?:\w+\s+)?@C@", None),
    ({"fraud_or_forensic"}, r"@C@(?:'s)?\s+(?:\w+\s+)?(?:customers?|account holders?|depositors?|policyholders?|users?)\s+"
                            r"(?:loses?|lost|duped|cheated|defrauded|swindled|falls?)\b", None),
    ({"fraud_or_forensic", "debt_default_or_downgrade"},
     r"@C@\s+(?:declares?|declared|classif\w+|tags?|tagged|reports?|reported)\s+(?!(?:its|a|an|the|rs)\b)(?:[^\s.;]+\s+){1,5}?"
     r"(?:accounts?|loans?)\s+(?:as\s+)?(?:an?\s+)?(?:fraud|default\w*|wilful)", None),
    # audit 1 (R1): the lender names somebody else's account a fraud, with its amount or its name
    ({"fraud_or_forensic"}, r"@C@\s+(?:has |have )?(?:declares?|declared|classif\w+|tags?|tagged)\s+(?!(?:its|own)\b)(?:[^\s;]+\s+){1,8}?"
                            r"(?:accounts?|loans?|exposure)\s+(?:as\s+)?(?:an?\s+)?fraud", r"\bagainst @C@"),
    # the company buys somebody out of insolvency
    ({"insolvency_or_nclt"}, r"@C@\s+(?:\w+\s+){0,3}?(?:emerged|declared|selected|named|chosen|is|as)\b[^.;]{0,30}\bresolution applicant", None),
    ({"insolvency_or_nclt"}, r"\bresolution plan (?:submitted |filed |proposed |given )?by @C@|@C@'s (?:\w+ ){0,2}?resolution plan (?:for|to)\b", None),
    ({"insolvency_or_nclt"}, r"@C@\s+(?:\w+\s+){0,4}?(?:nod|approval|clearance)?\s*(?:to acquire|acquires?|acquired|to buy|takes over)\b",
     # audit 1 (R1): ... but a petition against the company itself stands
     r"\b(?:insolvency|cirp|bankruptcy|liquidation)\b[^.;]{0,40}\b(?:against|of|on) @C@|\bfac(?:es|ed|ing) (?:an? )?(?:insolvency|bankruptcy|liquidation)\b"),
    # an NCLT step of a merger: the tribunal, not an insolvency
    ({"insolvency_or_nclt"}, r"\b(?:merger|amalgamation|demerger|scheme of arrangement|composite scheme|de-?merg\w*)\b", _INSOLVENCY_WORD),
    # audit 1 (P1-16): the end of a small subsidiary ("Completion of liquidation of Medistream")
    ({"insolvency_or_nclt"}, r"\b(?:completion of (?:the )?(?:\w+ )?liquidation|dissolution of)\b", r"\b(?:liquidation|dissolution) of @C@"),
    ({"insolvency_or_nclt"}, r"\bliquidation of (?:an? |the |its )?(?:\w+ ){0,2}?(?:dormant|inactive|non-?operat\w+|defunct)\b", None),
    # somebody else's plant
    ({"plant_shutdown_or_major_accident"}, r"\b(?:suppliers?|vendors?|rivals?|competitors?)'?s?\s+(?:\w+\s+)?"
                                           r"(?:facility|plant|premises|unit|factory)\b",
     r"@C@(?:'s)?\s+(?:has |have )?(?:halt|shut|suspend|stop|clos)\w*"),
    ({"plant_shutdown_or_major_accident"}, r"\b(?:shut ?downs?|closures?|outages?)\b[^.;]{0,40}\bto (?:lift|boost|benefit|help|aid)\b", None),
    ({"plant_shutdown_or_major_accident"}, r"\b(?:clos\w+|completes?)\s+(?:\w+\s+){0,3}?(?:inspections?|audits?|observations?)\b",
     r"\b(?:shut\w*|halt\w*|suspend\w*|fire|blast|explosion|clos\w+ (?:its |the )?(?:\w+ ){0,2}?(?:plant|unit|facility|factory))\b"),
]
_CLAUSE_CUES = [(t, re.compile(p, _I), re.compile(off, _I) if off else None) for t, p, off in _CLAUSE_CUES]
# "the LIC Housing Finance loan fraud probe", "in LIC loan case": the company lent the money
_LENT = re.compile(r"@C@(?:'s)?\s+(?:home |housing )?loans?\s+(?:fraud|case|scam|default|probe)", _I)
_IS_TARGET = re.compile(r"\b(?:raid\w*|search(?:es|ed)|book(?:s|ed)|arrest\w*|summon\w*|charg\w*|prob(?:es|ed|ing)|fin(?:es|ed)|"
                        r"penali[sz]\w*|bar(?:s|red)|against|notice to|penalty on)\s+(?:\w+\s+){0,2}@C@(?!(?:'s)?\s+(?:\w+\s+)?loan)", _I)
# audit 1 (R1): "RBI uncovers X Bank's housing loan fraud": found at the lender by its own regulator
_FOUND_AT = re.compile(r"\b(?:rbi|reserve bank|sebi|nhb|regulator)\b[^.;]{0,30}\b(?:uncover|flag|detect|find|found)\w*\s+(?:\w+\s+){0,2}@C@", _I)
# "Infosys maintains guidance; Wipro cuts guidance": another company's cut
_OTHERS_CUT = re.compile(r"^(?!@C@)[A-Z][\w&.'-]+(?: [A-Z][\w&.'-]+){0,2} (?:cuts?|lowers?|slashes|trims?|reduces?)\b")


def not_about(typ: str, clause: str, full: str, names=()) -> str | None:
    """The words that show the event of this clause is not the company's own (it is the claimant, the victim, the
    lender, the buyer, or the thing is somebody else's), or None. The text without marks decides nothing here."""
    marked = mark(clause, names)
    for types, pat, off in _CLAUSE_CUES:
        if typ in types:
            m = pat.search(marked)
            if m and not (off and off.search(marked)):
                return "not the company's own event: " + m.group(0).replace(C, "the company")[:80]
    if names:
        whole = mark(full, names)
        if is_lender(names) and _LENT.search(whole) and not _IS_TARGET.search(whole) and not _FOUND_AT.search(whole):
            return "not the company's own event: it is the lender in this case"
        if typ == "guidance_cut" and C in whole and C not in marked and _OTHERS_CUT.search(clause):
            return "not the company's own event: another company's guidance"
    return None
