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
              "power", "state", "south", "tata", "union", "united", "shipping", "steel", "housing", "one", "yes"}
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
        if len(first) >= 4 and first.isalpha() and first.lower() not in _NOT_ALONE:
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


def mark(text: str, names=()) -> str:
    """The text with every mention of the company ("the company" included) replaced by @C@."""
    t = (text or "").replace("’", "'")
    for p in _names_re(tuple(names)):
        t = p.sub(C, t)
    t = re.sub(_SELF, C, t, flags=_I)
    return re.sub(_SELF_BANK, C, t, flags=_I) if is_lender(names) else t


def is_lender(names) -> bool:
    return any(_LENDER.search(n) for n in names)


# ---------------------------------------------------------------- a negation cue that cancels nothing (06-6)
# "refuses to set aside the fraud classification", "plea to quash", "not stayed": the relief was not given.
_RELIEF = re.compile(r"\b(?:set\w* aside|quash\w*|stay\w*|withdr\w+|revo[ck]\w*|dismiss\w*|exonerat\w*|acquitt\w*|"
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
    if _GOOD_THING.match(clause[start:]):
        return True
    if _TURNED_DOWN.search(cue):
        marked = mark(clause, names)
        return bool(_OWN_PLEA.search(marked) or _UPHELD.search(marked))
    return False
