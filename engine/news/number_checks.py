"""Checks on the numbers the Gemini reader read (audit 22 Dec 2026, 05-1 and 05-18). Used by engine/news/gemini_import.py.

Gemini has no stored page text, so a misread number cannot be found on the page. These checks find only what the NSE
price store, the call itself, a second reading or another paper of the same day contradicts; a wrong but plausible
number passes, so every Gemini call price stays UNVERIFIED as before (news_reader.json gemini_trust).

  stock calls   check_call: a printed CMP outside the last session's low-high by more than 2%; a BUY stop at or above
                the close (SELL: at or below); a BUY target not above, or stop not below, the entry; a target outside
                0.5-2.5 times the close -> entry, target and stop are all set to null, with the reasons and what was
                read in derived.price_check. second_reading: where the script asked the same page again, a price that
                the two readings give differently is null.
  macro figures check_macro: Nifty 50 close against the store (0.1 point), Sensex close between two papers (0.1
                point), USD/INR and gold per 10 g (2%) and Brent (5%) between two papers -> derived.value_status CONFLICT on
                every figure concerned and the number is not shown.
A check never corrects a number: a contradicted one becomes missing, with its reason."""
from __future__ import annotations

import csv
import gzip
import io
import re
import urllib.parse
from pathlib import Path

from news import facts
from news.resolver import norm

BUY_SIDE, SELL_SIDE = {"BUY", "ACCUMULATE", "ADD"}, {"SELL", "REDUCE", "BOOK_PROFIT"}
CMP_TOL, TARGET_LOW, TARGET_HIGH = 0.02, 0.5, 2.5
PRICE_FIELDS = (("entry", "entry_text"), ("target", "target_text"), ("stop_loss", "stop_loss_text"))
_CMP = re.compile(r"\bCMP\b|\bcurrent (?:market )?price\b|\blast close\b", re.I)
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?|(?<![\w.])\.\d+")          # audit #4 D14: ".50" is 0.5 as in facts.py, not 50
NOT_SHOWN = "not shown (readings conflict)"


# ---------------------------------------------------------------- the price store (branch market-data)
def last_bar(store, name: str, before: str, folder: str = "raw") -> dict | None:
    """The last bar dated before the edition day, or None (no store, no file, unreadable: the check is not made)."""
    if not store or not name:
        return None
    p = Path(store) / folder / (urllib.parse.quote(name, safe="") + ".csv.gz")
    try:
        with gzip.open(p, "rb") as fh:
            rows = [r for r in csv.DictReader(io.TextIOWrapper(fh, "utf-8")) if str(r.get("date"))[:10] < before]
        r = max(rows, key=lambda x: x["date"])
        return {"date": r["date"][:10], **{k: float(r[k]) for k in ("high", "low", "close")}}
    except (OSError, EOFError, ValueError, KeyError, TypeError, csv.Error):
        return None


# ---------------------------------------------------------------- stock calls
def _ends(parsed: dict | None) -> list[float]:
    """[value] or [low, high]; [] when nothing was read (audit #2 D7, D9: 0 is a value, and both ends of a range count)."""
    if not parsed:
        return []
    got = [parsed["value"]] if parsed["parse"] == "SINGLE" else \
        [parsed["low"], parsed["high"]] if parsed["parse"] == "RANGE" else []
    return [x for x in got if x is not None]


def check_call(fact: dict, derived: dict, bar: dict | None) -> list[str]:
    """-> the reasons why this call's prices cannot be right ([] = nothing contradicts them)."""
    es, ts, ss = (_ends(derived.get(k)) for k, _ in PRICE_FIELDS)
    a, out = fact.get("action"), []
    for word, vals in (("entry", es), ("target", ts), ("stop", ss)):
        if any(x <= 0 for x in vals):
            out.append(f"{word} {min(vals):g} is no price")
    if out:
        return out
    e = es[0] if es else None                  # the lower end of an entry range is where a BUY starts
    if bar:
        c, h, lo = bar["close"], bar["high"], bar["low"]
        # audit #4 D14: both ends of a printed range, as for the target and the stop
        off = [x for x in es if not lo * (1 - CMP_TOL) <= x <= h * (1 + CMP_TOL)] if _CMP.search(fact.get("entry_text") or "") else []
        if off:
            out.append(f"printed CMP {off[0]:g} against {lo:g}-{h:g} on {bar['date']}")
        if a in BUY_SIDE and ss and max(ss) >= c:
            out.append(f"BUY stop {max(ss):g} at or above the close {c:g}")
        if a in SELL_SIDE and ss and min(ss) <= c:
            out.append(f"SELL stop {min(ss):g} at or below the close {c:g}")
        out += [f"target {t:g} against the close {c:g}" for t in ts if not TARGET_LOW * c <= t <= TARGET_HIGH * c]
    if a in BUY_SIDE and es and ts and min(ts) <= e:
        out.append(f"BUY target {min(ts):g} not above the entry {e:g}")
    if a in BUY_SIDE and es and ss and max(ss) >= e:            # audit #3 D4: both ends of a stop range, as against the close
        out.append(f"BUY stop {max(ss):g} not below the entry {e:g}")
    # audit #2 D8: the same for a SELL call, the other way round
    if a in SELL_SIDE and es and ts and max(ts) >= max(es):
        out.append(f"SELL target {max(ts):g} not below the entry {max(es):g}")
    if a in SELL_SIDE and es and ss and min(ss) <= max(es):
        out.append(f"SELL stop {min(ss):g} not above the entry {max(es):g}")
    return out


def _numbers(text: str | None) -> list[float]:
    return [float(x.replace(",", "")) for x in _NUM.findall(str(text or "")) if x.strip(",.")]


def second_reading(fact: dict, readings: list[dict], resolve=None) -> tuple[str | None, list[str], list[str]]:
    """The same page asked again -> (AGREE | DIFFERS | NOT_SEEN | None = not asked, fields that differ, reasons)."""
    asked = [r for r in readings if r["first"] <= fact["page"] <= r["last"]]
    if not asked:
        return None, [], []

    def same(x):
        if norm(x.get("company_text") or "") == norm(fact.get("company_text") or ""):
            return True
        a, b = (resolve(z) if resolve else None for z in (x.get("company_text"), fact.get("company_text")))
        return bool(a) and a == b
    cands = [x for r in asked for x in r["calls"] if abs(x["page"] - fact["page"]) <= 1 and same(x)]
    if not cands:
        return "NOT_SEEN", [], []

    def differing(x):
        return [(k, f) for k, f in PRICE_FIELDS if _numbers(fact.get(f)) != _numbers(x.get(f))]
    best = min(cands, key=lambda x: len(differing(x)))
    diff = differing(best)
    return ("DIFFERS" if diff else "AGREE"), [k for k, _ in diff], \
        [f"two readings of the {k.replace('_', ' ')} differ: {fact.get(f) or 'none'} / {best.get(f) or 'none'}" for k, f in diff]


def apply_call_checks(item: dict, store, date: str, readings: list[dict], resolve=None) -> None:
    """Adds derived.price_check to one stock call and sets contradicted prices to null (IN PLACE)."""
    fact, d = item["fact"], item["derived"]
    if not any(fact.get(f) for _, f in PRICE_FIELDS):
        return
    sym = (d.get("resolution") or {}).get("nse_symbol")
    bar = last_bar(store, sym, date)
    reasons = check_call(fact, d, bar)
    again, diff, why = second_reading(fact, readings, resolve)
    drop = [k for k, _ in PRICE_FIELDS] if reasons else diff
    read = {k: fact.get(f) for k, f in PRICE_FIELDS}
    d["price_check"] = {"status": "REJECTED" if drop else "PASSED" if bar else "NO_PRICE_BAR",
                        "close_date": bar["date"] if bar else None, "second_reading": again,
                        "reasons": [r[:200] for r in reasons + why][:8], "read": {k: read[k] for k in drop} if drop else None}
    gone = [n for k, f in PRICE_FIELDS if k in drop for n in _numbers(fact.get(f))]
    for k, f in PRICE_FIELDS:
        if k in drop:
            fact[f], d[k] = None, None
    if gone and set(gone) & set(_numbers(fact.get("summary"))):
        fact["summary"] = f"{fact['action']} call; prices not shown: this reading is contradicted (see price_check)."


# ---------------------------------------------------------------- macro figures
_FIGURES = {
    "nifty_50_close": (re.compile(r"(?:nse )?nifty(?: ?50)?(?: index)?(?: clos(?:e|ing))?", re.I), "points"),
    "sensex_close": (re.compile(r"(?:bse )?sensex(?: index)?(?: clos(?:e|ing))?", re.I), "points"),
    "brent": (re.compile(r"brent(?: crude)?(?: oil)?(?: price)?", re.I), "pct5"),
    "usd_inr": (re.compile(r"usd ?/ ?inr(?: exchange rate)?|(?:indian )?rupee vs (?:us )?dollar", re.I), "pct"),
    "gold_10g": (re.compile(r"gold(?: price)? \(10 ?gms?\)|gold price \(10 ?gm?\)", re.I), "pct"),
}
# papers quote Brent at different hours: on 12 and 16 Dec 2026 two correctly read papers were 2.5% and 3.9% apart
PCT = {"pct": 0.02, "pct5": 0.05}
# a month, a quarter, a year or a forecast is another figure, not the day's quote
_NOT_A_DAY = re.compile(r"^(?:(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.? )?(?:20\d\d(?:-\d\d)?|fy ?\d+)$|"
                        # audit #3 D6: written together too, "Q3FY26", "1HFY27", "9MFY26"
                        r"(?<![a-z])q[1-4](?!\d)|(?<![a-z])h[12](?!\d)|\b[12]h ?(?:cy|20)|fy ?\d\d|quarter|\bytd\b|average|forecast|estimate|target|a (?:week|month|year) ago", re.I)


def figure_key(fact: dict) -> str | None:
    name = re.sub(r"\s+", " ", str(fact.get("name") or "").strip())
    if _NOT_A_DAY.search(str(fact.get("period_text") or "").strip()):
        return None
    return next((k for k, (rx, _) in _FIGURES.items() if rx.fullmatch(name)), None)


def _far(a: dict, b: dict, how: str) -> bool:
    x, y = a["value"], b["value"]
    if how in PCT:
        return abs(x - y) > PCT[how] * min(abs(x), abs(y))
    # audit #3 D11: only a point with a digit after it is a decimal point ("Rs. 24,800" is a whole number)
    whole = any(not re.search(r"\.\d", p["text"]) for p in (a, b))              # '83,654' is the rounded 83,654.40
    return abs(x - y) > (1.0 if whole else 0.1) + 1e-6


def check_macro(items: list[dict], store, date: str) -> list[str]:
    """derived.value_status CONFLICT on contradicted figures, whose number is then not shown. -> report lines."""
    groups: dict = {}
    for it in items:
        v = (it["derived"] or {}).get("value") or {}
        k = figure_key(it["fact"])
        if k and v.get("parse") == "SINGLE":
            groups.setdefault(k, []).append(it)
    bad: dict = {}
    for k, its in groups.items():
        how = _FIGURES[k][1]
        bar = last_bar(store, "Nifty 50", date, "index") if k == "nifty_50_close" else None
        for it in its:
            v = it["derived"]["value"]
            if bar:
                if _far(v, {"value": bar["close"], "text": f"{bar['close']:.2f}"}, how):
                    bad[id(it)] = (it, f"{k}: {it['id']} reads {v['text']}, NSE close {bar['close']:.2f} on {bar['date']}")
                continue
            for other in its:
                if other["source"]["paper"] != it["source"]["paper"] and _far(v, other["derived"]["value"], how):
                    bad[id(it)] = (it, f"{k}: {it['id']} reads {v['text']}, {other['id']} reads "
                                       f"{other['derived']['value']['text']}")
                    break
    out = []
    for it, why in bad.values():
        shown = _numbers(it["fact"]["value_text"])
        it["fact"]["value_text"] = NOT_SHOWN
        it["derived"]["value"] = facts.parse_number(NOT_SHOWN)
        it["derived"]["value_status"] = "CONFLICT"
        if set(shown) & set(_numbers(it["fact"].get("summary"))):
            it["fact"]["summary"] = None
        out.append("number not shown - " + why)
    return out
