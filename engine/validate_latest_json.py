"""Schema + privacy validator for website/data/latest.json. Standard library only.

Usage: python validate_latest_json.py [--require 2.1] path/to/latest.json
       python validate_latest_json.py --price-history website/data/price_history.json [--latest latest.json]  (SW-2)
       python validate_latest_json.py --part2 website/data/latest_part2.json [--latest latest.json]  (G400)
Exit 0 and print 'PASS ...' when safe; exit 1 and print every 'FAIL ...' otherwise.
The workflow must stop (and not commit) on exit 1.

Schema 2.0 rules (privacy, BUY invariants) apply to every file. A 2.1 file (Step 3) is also checked
against the website contract website/data/contract_latest_2_1.json (engine/jsonschema_lite.py) and the
decision invariants: no BUY when paused / stale / no_new_buys / regime not RISK_ON / any red flag; a
D22c SELL needs a CONFIRMED flag; no SELL/TRIM while paused; FE, ET, Mint, BS once each; own-words
summaries of 40 words or fewer; market_outlook always present (the object, or null with a non-empty
market_outlook_reason; audit 9 Dec 2026, WEB-05). The daily job runs it with --require 2.1.

Audit batch 5 (W7 / W9), batch 6A: Today's list (todays_list, additive; a file without it is valid) is RE-CHECKED
from the raw sections, never trusted (_check_todays_list): every row is a rank-model candidate (a watchlist rank
inside the buy band; algo signals are research only since batch 6A); a BUY row needs a watchlist BUY, no red flag
of either level, no liquidity, surveillance-series (BE / BZ, 6A.7), price-gap, data or demerger gate, no global block
(regime not RISK_ON, paused, any no-new-buys reason, stale data, the price store not complete, too few ranked
stocks), no algo EXIT signal of a strategy that passed its screen, and none of the six points that take a Buy away
(BL-2, D196, _check_points_against); BUY rows stand on the list of every trading day (D195); the "Checks passed"
pills of every row are re-derived from the raw sections (todays_list.check_inputs + checks_passed) and a BUY row
has no FAIL pill; the order, the news status, the live-price line and the list hash are recomputed; every candidate
of the raw sections is on the list (BUY or WATCH), none dropped. The batch 1 cross-checks (_check_decision_gaps)
count the list's BUY rows like BUY actions and BUY labels.

Audit of 9 Dec 2026 (batch 1, CODE-01 / CODE-02 / CODE-06): a 2.1 file also fails when
  * the price store is not complete (pipeline_status.sources.market_data_store status not ok, or its coverage
    below engine/config/model.json min_store_coverage) and a BUY action or BUY label is present;
  * regime.state is RISK_ON while regime.asof differs from data_asof;
  * a BUY action has no watchlist row with decision BUY; BUY actions on a day that is not the weekly check; more
    BUY actions than the model's positions, or two for one stock (G160: any two actions rows with the same symbol,
    action and rule); two watchlist rows share a rank; data_asof is
    older than the expected session while is_stale is false; ranked_count is below min_universe_for_buy with a BUY.
Audit batch 3 (9 Dec 2026): the additive fields are cross-checked too (_check_batch3): tax_constants valid_until /
expired, freshness.notes vs the holiday calendar's reason, the paper ledger's head hash format, and
performance.benchmark stale vs sessions_behind.
Privacy (all versions): besides the exact FORBIDDEN_KEYS, a key is refused when one of its words is a private
word (FORBIDDEN_KEY_TOKENS: my_portfolio, Holdings, net_worth_inr, bank_balance, owner ...), and a text is refused
for a spaced Indian mobile number, a spaced 12-digit Aadhaar-style number or a PAN in any letter case.
SW-1 (16 Dec 2026, _check_sw1): a D22e profit sell-review row is a WATCH only and only on a weekly-check file
(ST7-8); once the engine writes scorecard_rules.min_calls_to_show, a source with fewer resolved calls has both hit
rates null and a hit_rate_note (R9, G031); an mf_navs row with `tracks` must carry a scheme name that names that
index fund (G123 re-check: NAME_MISMATCH).
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import unquote

REQUIRED_TOP = ("schema_version", "model", "generated_at_ist", "data_asof", "regime", "watchlist",
                "mf_navs", "news", "pipeline_status", "disclaimer")
DECISIONS = {"BUY", "HOLD", "AVOID", "INSUFFICIENT_DATA"}
REGIMES = {"RISK_ON", "RISK_OFF", "UNKNOWN"}
SOURCE_STATES = {"ok", "stale", "failed", "disabled"}

# Private-data keys: never allowed at any depth.
FORBIDDEN_KEYS = {
    "holdings", "holding", "quantity", "qty", "units", "avg_cost", "average_cost", "buy_price",
    "cost_basis", "invested", "invested_value", "current_value", "pnl", "p_and_l", "unrealised",
    "unrealized", "realised", "realized", "folio", "folio_number", "pan", "account",
    "account_number", "demat", "dp_id", "client_id", "email", "phone", "mobile", "dob",
    "user_profile", "monthly_expense", "salary", "income", "access_token", "broker_token",
    "password", "article_body", "body", "content", "full_text",
}
# Private words inside a key (audit 9 Dec 2026): "my_portfolio", "Holdings", "net_worth_inr", "bankBalance",
# "owner_name" ... A key is split into lower-case words at every non-letter/digit and at camelCase humps; it is
# refused when one of these words (or word pairs) is among them. FORBIDDEN_KEYS above stays the exact-name list
# shared with the website contract (x-privacy).
FORBIDDEN_KEY_TOKENS = re.compile(
    r"(?:^|_)(holdings?|portfolio|quantity|qty|shares|avg_cost|average_cost|buy_value|buy_price|net_worth|"
    r"bank_balance|accounts?|owner|pan|aadhaar|aadhar|phone|mobile|email|entry_price|cost_price|my|mine|upi)(?:_|$)")
# Public keys that contain such a word, by exact path (list indexes removed). The MODEL portfolio (paper ledger)
# is public research, never Jay's holdings (contract performance.model_portfolio, D25).
ALLOWED_KEY_PATHS = {".performance.model_portfolio",
                     ".algo.signals.entry_price"}      # the strategy's own reference price, never a holding
PATTERNS = {
    "PAN-like": re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
    # audit 08-5: a number is closed by "not a digit, and not a decimal part", so a full stop at the end of the sentence
    # does not hide it; 1234567890.55 and 0.123456789 are still decimals
    "long digit run (account/folio/demat?)": re.compile(r"(?<!\d)(?<!\d\.)\d{9,}(?!\d|\.\d)"),
    "NSDL demat-like": re.compile(r"\bIN\d{14}\b"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    # audit 9 Dec 2026: the same private numbers written another way (not checked inside links)
    "PAN-like (any letter case)": re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])"),
    # 5 + 5 digits with a space, or with a country / trunk prefix (+91, 91, 0) and a space or hyphen. A bare
    # hyphen pair is NOT matched: "Sensex seen at 82000-85000" is an index range, not a phone number.
    "Indian mobile number (spaced)": re.compile(r"(?<!\d)(?<!\d\.)(?:(?:\+91|91|0)[\s-]?[6-9]\d{4}[\s-]\d{5}|"
                                                r"[6-9]\d{4}\s\d{5})(?!\d|\.\d)"),
    # audit 02-8: the bare hyphen pair is refused next to a phone word, unless both halves are round (an index range)
    "Indian mobile number (hyphen, next to a phone word)": re.compile(
        r"(?i)\b(?:call|phone|mobile|mob|tel|whatsapp|contact|sms)\b[^\d]{0,20}(?!\d{3}[05]0-\d{3}[05]0)"
        r"[6-9]\d{4}-\d{5}(?!\d|\.\d)"),
    # 4 + 4 + 4 digits with spaces (how an Aadhaar number is printed); three years in a row are not one
    # (audit 02-8: or with hyphens, unless all three are round price levels; a published hash or article id is taken out first, _HASHES)
    "Aadhaar-like 12-digit number (spaced)": re.compile(r"(?<!\d)(?<!\d\.)(?!(?:(?:19|20)\d\d[\s-]?){3}(?!\d|\.\d))"
                                                        r"(?!(?:\d{3}[05]-){2}\d{3}[05](?!\d))"     # 1200-1300-1400: levels
                                                        r"\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d|\.\d)"),
    # audit 02-8: a UPI id = name@handle with a bank or app handle ("Modi@UNGA" in a headline is not one; with a dot
    # after the handle it is an e-mail address, above)
    "UPI id": re.compile(r"(?i)[a-z0-9][\w.-]{2,}@(?:ok[a-z]{3,8}|ybl|ibl|axl|apl|yapl|upi|paytm|pt[a-z]{2,6}|sbi|icici|"
                         r"kotak|fam|waaxis|wahdfcbank|waicici|wasbi|[a-z]*bank)\b(?!\.\w)"),
    # audit 02-8: a sentence about somebody's own holding
    "own-holding sentence": re.compile(r"(?i)\b(?:you|i|we|jay)\s+(?:hold|held|own|owned|bought|have)\s+[\d,]+\s+"
                                       r"(?:shares?|units?)\b|\bportfolio value\s*(?:is|of|:)?\s*(?:rs\b|inr\b|\u20b9)"),
}
# Complete published hashes (SHA-256 in groups of 4) and UUIDs (article ids) can hold three all-digit groups by
# chance: taken out before the Aadhaar pattern, exactly as engine/ops/secret_scan.py does (GROUPED_SHA, UUID).
_HASHES = re.compile(r"(?<![0-9A-Za-z-])(?:(?:[0-9a-f]{4}-){15}[0-9a-f]{4}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})"
                     r"(?![0-9A-Za-z-])")
FACT_SECTIONS = (".newspaper_views", ".sector_views", ".experts_themes", ".stock_news", ".red_flags_unresolved",
                 ".market_outlook", ".news[", ".todays_list.expert_called")
_KEY_PATTERNS = ("long digit run (account/folio/demat?)", "Aadhaar-like 12-digit number (spaced)",
                 "Indian mobile number (spaced)")
_NOT_IN_LINKS = ("long digit", "NSDL", "PAN-like (any", "Indian mobile", "Aadhaar-like")
# Batch B2 (final re-run): a backtest report's file name carries hex hash prefixes that can be all digits by chance
# (backtest_2026-12-08_8000129623_8356ac04.json); the exact name format is not a private number. Only that format is
# taken out before the value patterns run; any other digit run is still reported.
REPORT_NAME = re.compile(r"backtest_\d{4}-\d{2}-\d{2}_[0-9a-f]{10}_[0-9a-f]{8}\.json")
# audit #2 A-F7: a news link may hold a slug of the PAN shape by chance, a regulator's link holds a real one (SEBI's recovery
# notices, D174): there the small-letter PAN is refused as well. redfeed.clean_doc takes such a link out before the check (every
# SEBI / RBI / IBBI link of the list comes through it; NSE's file names hold no PAN and come by other ways too, so not here).
REGULATOR_LINK = re.compile(r"^https?://(?:[\w-]+\.)*(?:sebi\.gov\.in|rbi\.org\.in|ibbi\.gov\.in)\.?(?:[:/?#\\]|$)", re.I)
MAX_SUMMARY_WORDS = 60

# OH-4 A (G082 part 1, 9 Dec 2026 audit WEB-20): latest.json is public and must name no folder of the machine that
# wrote it (it published '/home/runner/work/Financial_Calculator/Financial_Calculator/engine/config/quality_lists/...'
# on every watchlist row). Any string holding an absolute path of a runner, a temp folder or a user's home fails; the
# look-behind keeps 'https://host/home/x', 'and/home/' and 'http://' out. Windows drive letters count too.
ABSOLUTE_PATH = re.compile(
    r"(?<![\w.~:=?&-])/(?:home|tmp|Users|root|github/workspace|var/folders)/|(?<!\w)[A-Za-z]:(?:\\|/(?!/))")
_RUNNER_CHECKOUT = re.compile(r"/home/runner/work/[^/\s]+/[^/\s]+/")
_ABS_TOKEN = re.compile(r"(?<![\w.~:=?&-])/(?:home|tmp|Users|root|github/workspace|var/folders)/[^\s)\]\"',;]*"
                        r"|(?<!\w)[A-Za-z]:(?:\\|/(?!/))[^\s)\]\"',;]*")

# OH-4 A (size budget, numbers in the contract's x-size-budget; see its description for how they were chosen).
# Measured on the close of 31 Dec 2026 with all companies: 3,787,883 bytes; with the live prices and 20 Buy rows about 4.2 MB.
LATEST_JSON_WARN_BYTES = 4_600_000      # G400: that + about 10 %
LATEST_JSON_FAIL_BYTES = 5_000_000      # above it `--strict-size` (CI, tests) FAILS; a real run only warns


def size_status(size_bytes: int) -> tuple[str, str]:
    """-> ("OK" | "WARN" | "FAIL", message). Pure function of the byte count; the CLI decides what FAIL does."""
    if size_bytes > LATEST_JSON_FAIL_BYTES:
        return "FAIL", (f"latest.json is {size_bytes:,} bytes, over the hard ceiling of {LATEST_JSON_FAIL_BYTES:,} "
                        f"(contract x-size-budget)")
    if size_bytes > LATEST_JSON_WARN_BYTES:
        return "WARN", (f"latest.json is {size_bytes:,} bytes, over the budget of {LATEST_JSON_WARN_BYTES:,} "
                        f"(hard ceiling {LATEST_JSON_FAIL_BYTES:,}; contract x-size-budget)")
    return "OK", f"latest.json is {size_bytes:,} bytes"


def scrub_absolute_paths(node, repo_root: Path | str | None = None) -> int:
    """OH-4 A: make every string of a doc path-free IN PLACE and return how many strings changed. A runner checkout
    prefix and the repo root are cut off (-> repo-relative), any other absolute path becomes '<path>'. Called by the
    publish gate before validation so a stray path (an exception text with a file name) never stops the list; the
    validator itself stays strict and is the backstop."""
    root = str(Path(repo_root if repo_root is not None else Path(__file__).resolve().parents[1]).resolve()).rstrip("/") + "/"
    changed = 0

    def fix(text: str) -> str:
        if not ABSOLUTE_PATH.search(text):
            return text
        text = _RUNNER_CHECKOUT.sub("", text).replace(root, "")
        return _ABS_TOKEN.sub("<path>", text)

    def walk(n):
        nonlocal changed
        if isinstance(n, dict):
            for k, v in list(n.items()):
                if isinstance(v, str):
                    new = fix(v)
                    if new != v:
                        n[k], changed = new, changed + 1
                else:
                    walk(v)
        elif isinstance(n, list):
            for i, v in enumerate(n):
                if isinstance(v, str):
                    new = fix(v)
                    if new != v:
                        n[i], changed = new, changed + 1
                else:
                    walk(v)

    walk(node)
    return changed


_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")


def percent_decoded(text: str) -> str:
    """G361: the text with its %XX codes read ('%40' = '@'), also when a link was encoded twice ('%2540')."""
    for _ in range(10):                 # audit 1 (R2): was 3; a link coded four times kept its PAN
        if not _PERCENT.search(text):
            break
        text = unquote(text)
    return text


def _key_words(key) -> str:
    """'netWorth-INR' -> 'net_worth_inr' (lower case, one underscore between words)."""
    k = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key))
    return re.sub(r"[^a-z0-9]+", "_", k.lower()).strip("_")


def _private_key(key, path: str) -> bool:
    if str(key).lower() in FORBIDDEN_KEYS:
        return True
    if not FORBIDDEN_KEY_TOKENS.search(_key_words(key)):
        return False
    return re.sub(r"\[\d+\]", "", f"{path}.{key}") not in ALLOWED_KEY_PATHS


def _walk(node, path, errors):
    if isinstance(node, dict):
        for k, v in node.items():
            if _private_key(k, path):
                errors.append(f"FAIL private key '{k}' at {path or '$'}")
            # audit 02-8: a number used as a key is a value too
            elif any(PATTERNS[n].search(str(k)) for n in _KEY_PATTERNS):
                errors.append(f"FAIL long digit run used as a key at {path or '$'}")
            _walk(v, f"{path}.{k}", errors)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, f"{path}[{i}]", errors)
    elif isinstance(node, str):
        is_url = node.startswith(("https://", "http://"))
        if ABSOLUTE_PATH.search(node):
            errors.append(f"FAIL absolute file path in a string at {path} (latest.json names no folder of the runner; OH-4 A)")
        node = REPORT_NAME.sub("backtest_report.json", node)
        plain = percent_decoded(node)
        for name, rx in PATTERNS.items():
            # audit #3 A11: only a value that IS a link; in a text that merely holds one or a %XX code every pattern counts
            in_link = is_url and name.startswith(_NOT_IN_LINKS) and not (
                name.startswith("PAN-like (any") and REGULATOR_LINK.match(plain))     # audit #4 A13: a coded host name too
            # G361: an e-mail address (or PAN, UPI id) written with %40 is one too, in a link and in a text that holds a link
            if plain != node and not in_link and rx.search(plain):
                errors.append(f"FAIL {name} value at {path}")
                continue
            if in_link:
                continue  # article IDs and slugs in news URLs are not account numbers
            if rx.search(_HASHES.sub("<hash>", node) if name.startswith("Aadhaar") else node):
                if name.startswith("PAN-like (any") and PATTERNS["PAN-like"].search(node):
                    continue  # already reported once as PAN-like
                errors.append(f"FAIL {name} value at {path}")
    elif isinstance(node, (int, float)) and not isinstance(node, bool) and math.isfinite(node) \
            and abs(node) >= 1e8 and node == int(node):
        # audit 02-8: a phone or account number stored as a JSON number; no public number of latest.json is this big.
        # In a section filled from newspapers it is most likely a misread price or flow figure (250000000): the publish
        # gate then empties that one value (one_value) and the list is still published
        what = "one_value: misread, or a" if path.startswith(FACT_SECTIONS) else "a"
        errors.append(f"FAIL {what} long digit run stored as a number at {path}")
    elif isinstance(node, float) and not math.isfinite(node):
        # audit 02-3: Python writes NaN / Infinity into JSON, but a browser refuses the whole file
        errors.append(f"FAIL number at {path} is {node} (not a finite number: the website could not read the file)")
    elif node is True and path.endswith("real_trading_authorized"):
        errors.append(f"FAIL real_trading_authorized=true at {path}")


_VALUE_AT = re.compile(r"^FAIL (?:one_value: .* at |contract \$)(\.[^\s:]+)(?:$|: -?[\d.e+]+ is (?:below|above) the )")


def drop_one_value(doc, err: str) -> bool:
    """The publish gate's answer to one number that can not be right in a displayed fact (audit 11-3, 02-8): a value too
    big for a price becomes null, a count outside the contract's limits is left out. True when a value was found at the
    path the message names. Whatever it was, the full validator runs again afterwards."""
    m = _VALUE_AT.match(err)
    if not m:
        return False
    node, keys = doc, [int(k[1:-1]) if k.startswith("[") else k[1:] for k in re.findall(r"\.[^.\[\]]+|\[\d+\]", m.group(1))]
    try:
        for k in keys[:-1]:
            node = node[k]
        if not isinstance(node, dict) or keys[-1] not in node:
            return False
    except (KeyError, IndexError, TypeError):
        return False
    if "one_value" in err:
        node[keys[-1]] = None
    else:
        node.pop(keys[-1])
    return True


def validate(doc, require_version: str | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["FAIL top level must be an object"]
    for k in REQUIRED_TOP:
        if k not in doc:
            errors.append(f"FAIL missing top-level key '{k}'")
    _walk(doc, "", errors)

    regime = doc.get("regime") or {}
    if regime.get("state") not in REGIMES:
        errors.append("FAIL regime.state must be one of " + ",".join(sorted(REGIMES)))
    for k in ("source", "asof"):
        if regime.get("state") != "UNKNOWN" and not regime.get(k):
            errors.append(f"FAIL regime.{k} missing")

    for i, w in enumerate(doc.get("watchlist") or []):
        p = f"watchlist[{i}]"
        if not w.get("symbol"):
            errors.append(f"FAIL {p}.symbol missing")
        if w.get("decision") not in DECISIONS:
            errors.append(f"FAIL {p}.decision invalid: {w.get('decision')}")
        if not isinstance(w.get("missing"), list):
            errors.append(f"FAIL {p}.missing must be a list")
        if w.get("decision") == "BUY":
            if w.get("missing"):
                errors.append(f"FAIL {p} is BUY with missing data {w.get('missing')}")
            if regime.get("state") != "RISK_ON":
                errors.append(f"FAIL {p} is BUY while regime is {regime.get('state')}")
            top_n = (doc.get("model") or {}).get("top_n")
            if not isinstance(w.get("rank"), int) or not isinstance(top_n, int) or w["rank"] > top_n:
                errors.append(f"FAIL {p} is BUY with rank {w.get('rank')} (model.top_n {top_n})")
            if any(str(f).startswith("ADVERSE_EVENT:") for f in w.get("flags") or []):
                errors.append(f"FAIL {p} is BUY despite an adverse-event veto")
        if w.get("decision") == "INSUFFICIENT_DATA" and not (w.get("missing") or w.get("reasons")):
            errors.append(f"FAIL {p} INSUFFICIENT_DATA without missing/reasons")

    for i, n in enumerate(doc.get("mf_navs") or []):
        p = f"mf_navs[{i}]"
        for k in ("scheme_code", "scheme_name", "nav", "nav_date", "source"):
            if n.get(k) in (None, ""):
                errors.append(f"FAIL {p}.{k} missing")

    for i, n in enumerate(doc.get("news") or []):
        p = f"news[{i}]"
        for k in ("title", "link", "source", "published_ist"):
            if not n.get(k):
                errors.append(f"FAIL {p}.{k} missing")
        if len(str(n.get("summary", "")).split()) > MAX_SUMMARY_WORDS:
            errors.append(f"FAIL {p}.summary longer than {MAX_SUMMARY_WORDS} words")

    for name, st in (doc.get("pipeline_status") or {}).get("sources", {}).items():
        if st.get("status") not in SOURCE_STATES:
            errors.append(f"FAIL pipeline_status.sources.{name}.status invalid")
    if require_version and doc.get("schema_version") != require_version:
        errors.append(f"FAIL schema_version {doc.get('schema_version')!r}, this run requires {require_version!r}")
    if doc.get("schema_version") == "2.1":
        errors += validate_2_1(doc)
    return errors


# ---------------- schema 2.1 (Step 3; website/data/contract_latest_2_1.json) ----------------
REQUIRED_2_1 = ("paused", "freshness", "actions", "newspapers", "newspaper_views", "scorecard", "tax_constants",
                "sell_rules", "market_outlook")
PAPERS = ("FE", "ET", "Mint", "BS")
CONTRACT = Path(__file__).resolve().parents[1] / "website" / "data" / "contract_latest_2_1.json"
MAX_OWN_WORDS = 40


def validate_2_1(doc) -> list[str]:
    """2.1 additions: the website contract (JSON schema) + the decision invariants (D18-D26)."""
    errors = [f"FAIL missing 2.1 key '{k}'" for k in REQUIRED_2_1 if k not in doc]
    try:
        import jsonschema_lite
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        errors += [f"FAIL contract {e}" for e in jsonschema_lite.check(doc, contract)]
        # audit 02-8: a section nobody described is not published (the publish gate leaves it out: unknown_section)
        errors += [f"FAIL unknown_section {k!r}: not a section of the website contract"
                   for k in doc if k not in contract["properties"]]
    except (OSError, ValueError, ImportError) as e:
        errors.append(f"FAIL website contract not readable ({type(e).__name__}: {e})")
    errors += _check_filing_match(doc)
    fr = doc.get("freshness") or {}
    paused, nnb = doc.get("paused") is True, fr.get("no_new_buys") is True
    state = (doc.get("regime") or {}).get("state")
    flagged = {r.get("symbol") for r in doc.get("red_flags") or []}
    confirmed = {r.get("symbol") for r in doc.get("red_flags") or [] if r.get("level") == "CONFIRMED"}
    if fr.get("is_stale") and not nnb:
        errors.append("FAIL freshness.is_stale without no_new_buys (D26: stale data - no new buys)")
    if paused and "PAUSED" not in (fr.get("no_new_buys_reasons") or []):
        errors.append("FAIL paused without no_new_buys reason PAUSED (D26)")
    for i, a in enumerate(doc.get("actions") or []):
        p = f"actions[{i}] {a.get('symbol')}"
        if not a.get("rule") or not a.get("reason") or not a.get("evidence"):
            errors.append(f"FAIL {p} needs rule, reason and evidence")
        if a.get("action") == "BUY":
            if paused or nnb:
                errors.append(f"FAIL {p} BUY while paused or no_new_buys ({fr.get('no_new_buys_reasons')})")
            if state != "RISK_ON":
                errors.append(f"FAIL {p} BUY while regime is {state}")
            if a.get("symbol") in flagged:
                errors.append(f"FAIL {p} BUY despite a red flag (D20: SUSPECTED and CONFIRMED block buys)")
        if paused and a.get("action") in ("SELL", "TRIM"):
            errors.append(f"FAIL {p} {a.get('action')} while paused (kill switch: hold)")
        if a.get("rule") == "D22c" and a.get("action") == "SELL" and a.get("symbol") not in confirmed:
            errors.append(f"FAIL {p} D22c SELL without a CONFIRMED red flag")
    for i, w in enumerate(doc.get("watchlist") or []):
        if w.get("decision") == "BUY" and (paused or nnb):
            errors.append(f"FAIL watchlist[{i}] {w.get('symbol')} BUY while paused or no_new_buys")
        if w.get("decision") == "BUY" and w.get("symbol") in flagged:
            errors.append(f"FAIL watchlist[{i}] {w.get('symbol')} BUY despite a red flag")
    errors += _check_market_outlook(doc)
    errors += _check_decision_gaps(doc)
    errors += _check_hard_rules(doc)
    errors += _check_ranks_and_labels(doc)
    errors += _check_row_numbers(doc)
    errors += _check_published_constants(doc)
    errors += _check_actions_and_flags(doc)
    errors += _check_display_facts(doc)
    errors += _check_valid_from(doc)
    errors += _check_algo(doc, flagged, paused, nnb, state)
    errors += _check_todays_list(doc, flagged, paused, nnb, state)
    errors += _check_batch3(doc)
    errors += _check_reader_quality(doc)
    errors += _check_sw1(doc)
    errors += _check_sw2(doc)
    errors += _check_weekly_ranks(doc)
    errors += _check_month_end(doc)
    errors += check_mf_review(doc)
    errors += _check_surveillance_series(doc)
    errors += _check_market_context(doc)
    errors += check_store_verify(doc)
    codes =[p.get("paper") for p in (doc.get("newspapers") or {}).get("papers") or []]
    if sorted(codes) != sorted(PAPERS):
        errors.append(f"FAIL newspapers.papers must list FE, ET, Mint, BS once each (contract C1), got {codes}")
    texts = [(f"newspaper_views[{i}]", v.get("summary")) for i, v in enumerate(doc.get("newspaper_views") or [])]
    texts += [(f"sector_views[{i}]", v.get("summary")) for i, v in enumerate(doc.get("sector_views") or [])]
    texts += [("market_outlook", (doc.get("market_outlook") or {}).get("summary"))]
    sn = doc.get("stock_news") if isinstance(doc.get("stock_news"), dict) else {}
    for sym, r in (sn.get("symbols") or {}).items():
        for kind in ("expert_calls", "company_news", "filings"):
            texts += [(f"stock_news.{sym}.{kind}[{i}]", x.get("summary"))
                      for i, x in enumerate((r or {}).get(kind) or []) if isinstance(x, dict)]
    et = doc.get("experts_themes") if isinstance(doc.get("experts_themes"), dict) else {}
    for kind in ("experts", "themes"):
        texts += [(f"experts_themes.{kind}[{i}]", x.get("summary"))
                  for i, x in enumerate(et.get(kind) or []) if isinstance(x, dict)]
    for where, s in texts:
        if s and len(str(s).split()) > MAX_OWN_WORDS:
            errors.append(f"FAIL {where}.summary longer than {MAX_OWN_WORDS} words (AD7)")
    return errors


UNRESOLVED_FLAGS_MAX = 40
MARKET_CONTEXT_TOOLS = {"valuation": "get_index_valuation", "mood": "get_market_mood"}   # MG-2 (G114)
MARKET_CONTEXT_HOST = "https://mcp.nseindia.in/"                                         # CLAUDE.md rule 3


def _check_market_context(doc) -> list[str]:
    """MG-2 (G114, D82 #12): the optional, display-only market_context block (the contract checks the shapes): only
    the allowed NSE MCP endpoint, at most 2 calls, each part with its own tool and as-of date (never after the run's
    day), a MISSING part with its reason, and a block status that agrees with its parts."""
    mc = doc.get("market_context")
    if mc is None:
        return []
    if not isinstance(mc, dict):
        return ["FAIL market_context must be an object"]
    errors = []
    if MARKET_CONTEXT_HOST not in str(mc.get("source") or ""):
        errors.append(f"FAIL market_context.source must be the NSE official MCP endpoint ({MARKET_CONTEXT_HOST})")
    calls = mc.get("calls")
    if not isinstance(calls, int) or isinstance(calls, bool) or not 0 <= calls <= 2:
        errors.append(f"FAIL market_context.calls {calls!r} outside the budget of 2 (G114)")
    run_day = str(doc.get("generated_at_ist") or "")[:10]
    oks = []
    for key, tool in MARKET_CONTEXT_TOOLS.items():
        part = mc.get(key)
        if not isinstance(part, dict):
            errors.append(f"FAIL market_context.{key} must be an object")
            continue
        if part.get("tool") != tool:
            errors.append(f"FAIL market_context.{key}.tool must be {tool}, got {part.get('tool')!r}")
        if part.get("status") == "ok":
            oks.append(key)
            asof = part.get("asof")
            if not isinstance(asof, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", asof):
                errors.append(f"FAIL market_context.{key}: an ok part needs its as-of date")
            elif run_day and asof > run_day:
                errors.append(f"FAIL market_context.{key}.asof {asof} is after the run's day {run_day}")
            if part.get("matches_signal_close") is not (asof == doc.get("data_asof")):
                errors.append(f"FAIL market_context.{key}.matches_signal_close disagrees with asof {asof} vs "
                              f"data_asof {doc.get('data_asof')}")
        elif part.get("status") == "MISSING":
            if not part.get("reason"):
                errors.append(f"FAIL market_context.{key} is MISSING without a reason")
        else:
            errors.append(f"FAIL market_context.{key}.status must be ok or MISSING")
    want = "ok" if len(oks) == 2 else ("partial" if oks else "MISSING")
    if mc.get("status") != want:
        errors.append(f"FAIL market_context.status {mc.get('status')!r} disagrees with its parts (want {want})")
    if want != "ok" and not mc.get("reason"):
        errors.append("FAIL market_context is not ok but has no reason")
    if len(oks) > calls if isinstance(calls, int) else False:
        errors.append(f"FAIL market_context has {len(oks)} ok parts from {calls} call(s)")
    return errors


def _check_surveillance_series(doc) -> list[str]:
    """NR-3 (G022 rest): the optional surveillance_series list (the contract checks each row's shape): sorted by
    symbol, one row per symbol, and never a symbol inside the store (a watchlist row carries SURVEILLANCE_SERIES)."""
    ss = doc.get("surveillance_series")
    if ss is None or not isinstance(ss, list):
        return []
    errors = []
    syms = [r.get("symbol") for r in ss if isinstance(r, dict)]
    if len(set(syms)) != len(syms):
        errors.append("FAIL surveillance_series: a symbol is listed more than once")
    if [str(x) for x in syms] != sorted(str(x) for x in syms):
        errors.append("FAIL surveillance_series must be sorted by symbol")
    store = {w.get("symbol") for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    inside = sorted(str(x) for x in set(syms) & store)
    if inside:
        errors.append(f"FAIL surveillance_series lists symbols inside the store (watchlist rows): {inside[:5]}")
    return errors


def _norm(s) -> str:
    """Lower case, letters and digits only ('NIFTY200 Momentum 30' == 'Nifty 200 Momentum 30')."""
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _check_sw1(doc) -> list[str]:
    """SW-1: D22e rows (ST7-8), the R9 hit-rate gate (G031), the mf_navs name re-check (G123)."""
    errors = []
    weekly = (((doc.get("pipeline_status") or {}).get("sources") or {}).get("engine_mode") or {}).get("weekly_check")
    for i, a in enumerate(doc.get("actions") or []):
        if a.get("rule") != "D22e":
            continue
        p = f"actions[{i}] {a.get('symbol')}"
        if a.get("action") != "WATCH":
            errors.append(f"FAIL {p}: rule D22e is a profit sell-review - only a WATCH row, never {a.get('action')} "
                          "(no forced sale, D23)")
        if weekly is not True:
            errors.append(f"FAIL {p}: rule D22e only at the weekly check (engine_mode.weekly_check is {weekly!r})")
    show = (doc.get("scorecard_rules") or {}).get("min_calls_to_show")
    if isinstance(show, int) and not isinstance(show, bool):
        for i, r in enumerate(doc.get("scorecard") or []):
            n = r.get("calls_resolved")
            if isinstance(n, int) and n < show:
                if r.get("hit_rate_raw_pct") is not None or r.get("hit_rate_shrunk_pct") is not None:
                    errors.append(f"FAIL scorecard[{i}] {r.get('source_id')}: hit rate shown with {n} resolved calls "
                                  f"(shown only from {show}, R9)")
                if not r.get("hit_rate_note"):
                    errors.append(f"FAIL scorecard[{i}] {r.get('source_id')}: hit_rate_note missing below {show} "
                                  "resolved calls (R9)")
    for i, n in enumerate(doc.get("mf_navs") or []):
        tr = n.get("tracks")
        if tr and _norm(tr) + "index" not in _norm(n.get("scheme_name")):
            errors.append(f"FAIL mf_navs[{i}] {n.get('scheme_code')}: NAME_MISMATCH - scheme name "
                          f"{str(n.get('scheme_name'))[:80]!r} does not name a {tr} index fund (G123)")
    return errors


def _check_weekly_ranks(doc) -> list[str]:
    """P12-2 (D250): weekly_ranks = the ranks of the last weekly check, on a list that is no weekly check itself. Its date is the
    last session of a week and not after the day of the list, its sale day the session after it; one place for each stock."""
    from decision import calendar as cal
    w, src = doc.get("weekly_ranks"), ((doc.get("pipeline_status") or {}).get("sources") or {}).get("weekly_ranks") or {}
    if not isinstance(w, dict):
        return ["FAIL weekly_ranks is not in the file though its source says ok (LA03-8)"] if src.get("status") == "ok" else []
    errors, day, hol = [], w.get("date"), cal.load_holidays()
    weekly = (((doc.get("pipeline_status") or {}).get("sources") or {}).get("engine_mode") or {}).get("weekly_check")
    if weekly is True:
        errors.append("FAIL weekly_ranks on a list that is the weekly check itself (its own ranks count)")
    if not _date_ok(day) or not cal.is_week_end_session(day, hol) or day > str(doc.get("generated_at_ist") or "")[:10]:
        return errors + [f"FAIL weekly_ranks.date {day!r} is not the last session of a week up to the day of the list (D40)"]
    t, v = doc.get("todays_list") or {}, doc.get("actions_valid_from") or {}
    if _date_ok(v.get("session_date")) and "weekly_check_missed" in t and not t["weekly_check_missed"]:
        last = cal.week_end_on_or_before(dt.date.fromisoformat(v["session_date"]) - dt.timedelta(days=1), hol).isoformat()
        if day < last:                                    # LA03-8: an older check is named as the reason, never silent
            errors.append(f"FAIL weekly_ranks.date {day} is older than the last weekly check {last}, and the list does not say so")
    if w.get("sale_day") != cal.next_session(day, hol).isoformat():
        errors.append(f"FAIL weekly_ranks.sale_day {w.get('sale_day')!r} is not the session after {day}")
    ranks, none = w.get("ranks") or {}, w.get("no_rank") or []
    places = [r for r in ranks.values()]
    if any(isinstance(r, bool) or not isinstance(r, int) or r < 1 for r in places) or len(set(places)) != len(places):
        errors.append("FAIL weekly_ranks.ranks: every rank is a whole number from 1 and stands once")
    if len(set(none)) != len(none) or set(none) & set(ranks):
        errors.append("FAIL weekly_ranks.no_rank: a stock stands twice")
    return errors


def _check_sw2(doc) -> list[str]:
    """SW-2 (B4-2) optional blocks, each re-checked when present: peak_staircase (G073: shape, strictly falling
    points, the last point = the stock's last value on or before data_asof is not checkable here, but the last point
    must be the newest date the block covers for that stock), switch_on (G070: MET only when all three
    tests are MET; test 2 MET needs a reached 24-month paper-clock mark with test2 PASS) and live_prices (G074:
    only from a morning list published in market hours, fresh positive quotes, the sell-limit rule labelled
    judgement)."""
    from decision import latest21
    errors = []
    asof = doc.get("data_asof")
    ps = doc.get("peak_staircase")
    if isinstance(ps, dict):
        if ps.get("asof") != asof:
            errors.append(f"FAIL peak_staircase.asof {ps.get('asof')} != data_asof {asof}")
        dates = ps.get("dates") if isinstance(ps.get("dates"), list) else []
        if dates != sorted(set(dates)) or any(not isinstance(d, str) or (asof and d > asof) for d in dates):
            errors.append("FAIL peak_staircase.dates must be unique, sorted and not after data_asof")
        if ps.get("cash_factors_applied") is not True:
            errors.append("FAIL peak_staircase.cash_factors_applied must be true (values carry the G158 factors)")
        for sym, s in (ps.get("symbols") or {}).items():
            p = f"peak_staircase {sym}"
            try:
                pts = latest21.peak_points(s, len(dates))
            except ValueError as e:
                errors.append(f"FAIL {p}: {e}")
                continue
            if dates[pts[0][0]] < str(s.get("from") or ""):
                errors.append(f"FAIL {p}: a point dated before its 'from' {s.get('from')}")
            if s.get("last") is not None and dates[pts[-1][0]] != s.get("last"):
                errors.append(f"FAIL {p}: last point {dates[pts[-1][0]]} is not the stock's last close {s.get('last')}")
    errors += _check_switch_on(doc)
    errors += _check_live_prices(doc)
    return errors


def _check_switch_on(doc) -> list[str]:
    from decision import latest21
    b = doc.get("switch_on")
    if not isinstance(b, dict):
        return []
    errors = []
    tests = b.get("tests") if isinstance(b.get("tests"), list) else []
    if [t.get("id") for t in tests if isinstance(t, dict)] != [1, 2, 3]:
        errors.append("FAIL switch_on.tests must be tests 1, 2, 3 (D39)")
    sts = {t.get("id"): t.get("status") for t in tests if isinstance(t, dict)}
    if any(s not in latest21.TEST_STATES for s in sts.values()):
        errors.append(f"FAIL switch_on test status not one of {latest21.TEST_STATES}")
    all_met = bool(sts) and all(s == "MET" for s in sts.values())
    if b.get("status") == "MET" and not all_met:
        errors.append("FAIL switch_on.status MET while a test is not MET (D39: all three)")
    if b.get("status") == "NOT_MET" and all_met and len(sts) == 3:
        errors.append("FAIL switch_on.status NOT_MET while every test is MET")
    if b.get("status") not in ("MET", "NOT_MET"):
        errors.append(f"FAIL switch_on.status {b.get('status')!r}")
    if sts.get(2) == "MET":
        pc = (doc.get("performance") or {}).get("paper_clock") if isinstance(doc.get("performance"), dict) else None
        m24 = next((m for m in (pc or {}).get("marks") or [] if isinstance(m, dict) and m.get("months") == 24), None)
        if not (m24 and m24.get("state") == "REACHED" and (m24.get("test2") or {}).get("status") == "PASS"):
            errors.append("FAIL switch_on test 2 MET without a reached 24-month paper-clock mark whose test2 is PASS")
    return errors


def _kept_time_errors(p, q, checked) -> list[str]:
    """Last audit 1 (LA02-1, LA02-2): a price kept from an earlier check of the same morning names that check: the same day, in market
    hours, and not after the check of the file."""
    if "checked_ist" not in q:
        return []
    from decision import todays_list as tl
    try:
        a, b = (dt.datetime.fromisoformat(str(x)) for x in (q["checked_ist"], checked))
        good = a.date() == b.date() and a <= b and tl.MARKET_OPEN <= f"{a:%H:%M}" <= tl.MARKET_CLOSE
    except (ValueError, TypeError):
        good = False
    return [] if good else [f"FAIL {p}: kept from a check at {q['checked_ist']!r}, which is no earlier check of the same morning"]


def _check_live_prices(doc) -> list[str]:
    """G074: live_prices re-checked from its own numbers (todays_list.quote_fresh, the guard's freshness rule)."""
    from decision import todays_list as tl
    lp = doc.get("live_prices")
    if not isinstance(lp, dict):
        return []
    errors = []
    prices_ = lp.get("prices") if isinstance(lp.get("prices"), dict) else {}
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    if prices_ and (t.get("built_by_mode") != "morning" or not tl.prices_checkable(t, lp.get("checked_ist"))):
        errors.append(f"FAIL live_prices: live prices on a {t.get('built_by_mode')} list published "
                      f"{t.get('valid_reason')} (a morning list, checked in market hours only)")
    cfg = lp.get("config") if isinstance(lp.get("config"), dict) else {}
    sl = lp.get("sell_limit") if isinstance(lp.get("sell_limit"), dict) else {}
    f = _num(sl.get("sell_live_factor"))
    if sl.get("basis") != "judgement" or f is None or not (0 < f <= 1):
        errors.append("FAIL live_prices.sell_limit needs basis 'judgement' and 0 < sell_live_factor <= 1")
    if lp.get("status") not in tl.LIVE_GUARD_STATUS:
        errors.append(f"FAIL live_prices.status {lp.get('status')!r}")
    for sym, q in prices_.items():
        p = f"live_prices.prices {sym}"
        if not isinstance(q, dict):
            errors.append(f"FAIL {p}: not an object")
            continue
        ltp = _num(q.get("ltp"))
        if ltp is None or ltp <= 0:
            errors.append(f"FAIL {p}: ltp must be a positive number")
            continue
        errors += _kept_time_errors(p, q, lp.get("checked_ist"))
        ok, why = tl.quote_fresh(q.get("quote_ts"), cfg, q.get("checked_ist") or lp.get("checked_ist"))
        if not ok:
            errors.append(f"FAIL {p}: {why} - a stale price is never published as live")
        if "nse_tick" in q:                         # G245 (D129 (3)): the DH-2b tick of the stock, optional
            tbl, table = _published_tick_table(doc)
            errors += _nse_tick_errors(p, q["nse_tick"], doc.get("data_asof"), tbl, table)
    n_nc, asked = lp.get("not_checked_count"), lp.get("asked")
    if isinstance(n_nc, int) and not isinstance(n_nc, bool) and isinstance(asked, int) and not isinstance(asked, bool):
        if asked == 0:
            if prices_ or lp.get("status") not in ("NOT_APPLICABLE", "NOT_CHECKED"):
                errors.append(f"FAIL live_prices.status {lp.get('status')} with nothing asked")
        else:
            want = "NOT_CHECKED" if not prices_ else ("CHECKED" if n_nc == 0 else "PARTIAL")
            if lp.get("status") != want:
                errors.append(f"FAIL live_prices.status {lp.get('status')} != {want} from its counts")
            if len(prices_) + n_nc != asked:
                errors.append(f"FAIL live_prices: {len(prices_)} prices + {n_nc} not checked != {asked} asked")
    return errors


def validate_price_history(ph, latest=None) -> list[str]:
    """G082 part (2): website/data/price_history.json against the contract's x-price-history-file, the privacy walk,
    one close per date per symbol, and (given latest) the same run: the same data_asof AND generated_at_ist (SW-3d,
    G082 part 2: the site pairs the two files by these two fields) and, for an older latest.json that still carries
    its own copy, the same price_history."""
    errors: list[str] = []
    if not isinstance(ph, dict):
        return ["FAIL price_history.json: top level must be an object"]
    _walk(ph, "", errors)
    try:
        import jsonschema_lite
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        errors += [f"FAIL price_history.json contract {e}"
                   for e in jsonschema_lite.check(ph, contract["x-price-history-file"])]
    except (OSError, ValueError, KeyError, ImportError) as e:
        errors.append(f"FAIL price_history.json contract not readable ({type(e).__name__}: {e})")
    h = ph.get("price_history") if isinstance(ph.get("price_history"), dict) else {}
    dates = h.get("dates") if isinstance(h.get("dates"), list) else []
    if dates != sorted(set(dates)):
        errors.append("FAIL price_history.json: dates must be unique and sorted")
    if dates and isinstance(ph.get("data_asof"), str) and dates[-1] > ph["data_asof"]:
        errors.append("FAIL price_history.json: a date after data_asof")
    for sym, row in (h.get("closes") or {}).items():
        if not isinstance(row, list) or len(row) != len(dates):
            errors.append(f"FAIL price_history.json {sym}: one close per date needed ({len(dates)} dates)")
    if isinstance(latest, dict):
        if ph.get("data_asof") != latest.get("data_asof"):
            errors.append(f"FAIL price_history.json data_asof {ph.get('data_asof')} != latest.json data_asof "
                          f"{latest.get('data_asof')}")
        if ph.get("generated_at_ist") != latest.get("generated_at_ist"):
            errors.append(f"FAIL price_history.json generated_at_ist {ph.get('generated_at_ist')} != latest.json "
                          f"generated_at_ist {latest.get('generated_at_ist')} (one run writes both, SW-3d)")
        if "price_history" in latest and latest["price_history"] != ph.get("price_history"):
            errors.append("FAIL price_history.json differs from latest.json price_history (one run writes both)")
    return errors


def validate_part2(p2, latest=None) -> list[str]:
    """G400: website/data/latest_part2.json, the second part of the list file: the contract's x-part2-file, the privacy walk, the
    block for the stop from the highest close (its points; given latest, each last point against the close of that row) and
    the same run as latest.json (data_asof AND generated_at_ist, the two fields the site pairs them by)."""
    if not isinstance(p2, dict):
        return ["FAIL latest_part2.json: top level must be an object"]
    errors: list[str] = []
    _walk(p2, "", errors)
    try:
        import jsonschema_lite
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        block = p2.get("peak_staircase")
        errors += [f"FAIL latest_part2.json contract {e}"
                   for e in jsonschema_lite.check(p2, contract["x-part2-file"])
                   + (jsonschema_lite.check(block, contract["properties"]["peak_staircase"]) if block is not None else [])]
    except (OSError, ValueError, KeyError, ImportError) as e:
        errors.append(f"FAIL latest_part2.json contract not readable ({type(e).__name__}: {e})")
    if isinstance(latest, dict):
        for k in ("data_asof", "generated_at_ist"):
            if p2.get(k) != latest.get(k):
                errors.append(f"FAIL latest_part2.json {k} {p2.get(k)} != latest.json {k} {latest.get(k)} (one run writes both)")
    seen = {"data_asof": p2.get("data_asof"), "peak_staircase": p2.get("peak_staircase"),
            "watchlist": (latest or {}).get("watchlist") if isinstance(latest, dict) else None}
    return errors + _check_sw2(seen) + [e for e in _check_display_facts(seen) if "peak_staircase" in e]


def _check_reader_quality(doc) -> list[str]:
    """Audit 9 Dec 2026, batch 4 (OPS-03, OPS-12). A paper is never shown as read beyond what was read: pages read
    plus pages unreadable cannot exceed the total; READ has no unreadable page; a paper with more than half its
    pages unreadable is FAILED. red_flags_unresolved rows carry no symbol (they can veto nothing), own-words
    summaries of 40 words or fewer, and the total is not smaller than the list."""
    errors = []
    for i, p in enumerate((doc.get("newspapers") or {}).get("papers") or []):
        if not isinstance(p, dict) or "pages_unreadable" not in p:
            continue
        where = f"newspapers.papers[{i}] {p.get('paper')}"
        bad, read, total = _num(p.get("pages_unreadable")) or 0, _num(p.get("pages_read")) or 0, _num(p.get("pages_total"))
        if total is not None and read + bad > total:
            errors.append(f"FAIL {where}: pages_read {read} + pages_unreadable {bad} exceed pages_total {total}")
        if bad and p.get("status") == "READ":
            errors.append(f"FAIL {where}: status READ with {bad} unreadable page(s)")
        if total and bad > total / 2 and p.get("status") in ("READ", "PARTIAL"):
            errors.append(f"FAIL {where}: more than half the pages are unreadable ({bad} of {total}) but the status "
                          f"is {p.get('status')} (must be FAILED)")
    rows = doc.get("red_flags_unresolved")
    if rows is not None:
        if not isinstance(rows, list):
            return errors + ["FAIL red_flags_unresolved must be a list"]
        if len(rows) > UNRESOLVED_FLAGS_MAX:
            errors.append(f"FAIL red_flags_unresolved has {len(rows)} rows (cap {UNRESOLVED_FLAGS_MAX})")
        total = doc.get("red_flags_unresolved_total")
        if total is not None and (_num(total) is None or 0 <= total < len(rows)):      # below 0: contract
            errors.append("FAIL red_flags_unresolved_total is smaller than the list")
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                continue
            if r.get("symbol"):
                errors.append(f"FAIL red_flags_unresolved[{i}] carries a symbol (a resolved flag belongs in red_flags)")
            if r.get("summary") and len(str(r["summary"]).split()) > MAX_OWN_WORDS:
                errors.append(f"FAIL red_flags_unresolved[{i}].summary longer than {MAX_OWN_WORDS} words (AD7)")
    return errors


def _check_market_outlook(doc) -> list[str]:
    """market_outlook is always present (audit 9 Dec 2026, WEB-05): an object with stance and summary, or null with
    a non-empty market_outlook_reason, so the website never has to guess why the section is empty."""
    if "market_outlook" not in doc:
        return []                                   # reported as a missing 2.1 key above
    mo, why = doc["market_outlook"], doc.get("market_outlook_reason")
    if mo is None:
        if not isinstance(why, str) or not why.strip():
            return ["FAIL market_outlook is null without market_outlook_reason (say why there is no outlook)"]
        return []
    if why not in (None, ""):
        return ["FAIL market_outlook_reason must be null when market_outlook is given"]
    return []


MODEL_FILE = Path(__file__).resolve().parent / "config" / "model.json"
DEFAULT_MIN_STORE_COVERAGE = 0.97


def _model_number(*keys, default):
    """A number from engine/config/model.json (e.g. min_store_coverage); `default` when the file or key is missing."""
    try:
        node = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
        for k in keys:
            node = node[k]
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            return node
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return default


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def store_problem(store) -> str | None:
    """Why the price store entry (pipeline_status.sources.market_data_store) does not allow a BUY, or None.
    Not ok = status other than 'ok', or coverage (symbols with the data-date bar / universe symbols) below
    engine/config/model.json min_store_coverage (audit 9 Dec 2026, CODE-01). A file without coverage numbers
    (written before the audit) is judged by its status alone."""
    if not isinstance(store, dict):
        return "no market_data_store entry in pipeline_status"      # audit 02-1: unknown is not "fine" (fail closed)
    if store.get("status") != "ok":
        return f"status {store.get('status')!r}"
    need = max(_model_number("min_store_coverage", default=DEFAULT_MIN_STORE_COVERAGE),
               _num(store.get("min_coverage_share")) or 0)
    n, total, share = _num(store.get("coverage_symbols")), _num(store.get("coverage_universe")), _num(store.get("coverage_share"))
    if n is not None and total:
        if n / total < need:
            return f"coverage {n} of {total} symbols, below {need:g}"
    if share is not None and share < need:
        return f"coverage share {share:g}, below {need:g}"
    return None


def _store_why(doc, sources) -> str | None:
    """store_problem of the file's own entry; the hand-made SAMPLE file (sample: true) may carry none."""
    st = sources.get("market_data_store")
    return None if st is None and doc.get("sample") is True else store_problem(st)


def _check_decision_gaps(doc) -> list[str]:
    """Cross-checks between sections (audit 9 Dec 2026: CODE-01, CODE-02, CODE-06). Every one is a state the engine
    never writes; a file that has it was built or edited wrongly, so it is not published."""
    errors = []
    fr = doc.get("freshness") or {}
    regime = doc.get("regime") or {}
    model = doc.get("model") or {}
    sources = (doc.get("pipeline_status") or {}).get("sources") or {}
    actions = [a for a in doc.get("actions") or [] if isinstance(a, dict)]
    watch = [w for w in doc.get("watchlist") or [] if isinstance(w, dict)]
    buys = [a for a in actions if a.get("action") == "BUY"]
    buy_rows = [w for w in watch if w.get("decision") == "BUY"]
    asof = doc.get("data_asof")
    # audit batch 5: the BUY rows of Today's list are BUYs like any other (a list of the wrong shape is reported
    # by the contract check; here it only must not hide a BUY row)
    tl = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    list_buys = [r for r in (tl.get("buy") if isinstance(tl.get("buy"), list) else []) if isinstance(r, dict)]

    # CODE-01: an incomplete price store never carries a BUY
    why = _store_why(doc, sources)
    if why and (buys or buy_rows or list_buys):
        errors.append(f"FAIL BUY published while the price store is not complete ({why}): {len(buys)} BUY action(s), "
                      f"{len(buy_rows)} BUY label(s), {len(list_buys)} Today's-list BUY row(s)")
    # CODE-02: RISK_ON only on an index series that ends on the data date
    if regime.get("state") == "RISK_ON" and regime.get("asof") != asof:
        errors.append(f"FAIL regime RISK_ON with regime.asof {regime.get('asof')} != data_asof {asof} "
                      "(a stale NIFTY 50 series must give UNKNOWN: no new buys)")
    if list_buys and regime.get("state") != "RISK_ON":
        errors.append(f"FAIL {len(list_buys)} Today's-list BUY row(s) while regime is {regime.get('state')}")
    # CODE-06: BUY actions against the watchlist, the weekly check, the model's positions and the universe size
    decision = {w.get("symbol"): w.get("decision") for w in watch}
    seen = set()
    for a in buys:
        sym = a.get("symbol")
        if decision.get(sym) != "BUY":
            errors.append(f"FAIL actions BUY {sym}: its watchlist row is "
                          f"{decision.get(sym) if sym in decision else 'absent'} (a BUY action needs a BUY label)")
        if sym in seen:
            errors.append(f"FAIL actions BUY {sym} appears more than once")
        seen.add(sym)
    # G160 (AR-E18): one row per holding per rule - two actions rows with the same symbol, action and rule (e.g.
    # WATCH / DATA twice) are never written by rules.decide
    rows_seen: dict[tuple, int] = {}
    for a in actions:
        k = (a.get("symbol"), a.get("action"), a.get("rule"))
        rows_seen[k] = rows_seen.get(k, 0) + 1
    for (sym, act, rule), n in sorted(rows_seen.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
        if n > 1 and act != "BUY":                  # a duplicated BUY has its own message above
            errors.append(f"FAIL actions {sym} {act} {rule}: more than one actions row ({n}) for the same symbol, "
                          "action and rule")
    weekly = (sources.get("engine_mode") or {}).get("weekly_check")
    if buys and weekly is False:
        errors.append(f"FAIL {len(buys)} BUY action(s) on a day that is not the weekly check (S5: buys only at the "
                      "weekly check)")
    positions = _num((doc.get("sell_rules") or {}).get("positions"))
    if positions is None:
        positions = _model_number("sell_rules", "positions", default=20)
    if len(buys) > positions:
        errors.append(f"FAIL {len(buys)} BUY actions, more than the model's {positions:g} positions (D21)")
    ranked, min_u = _num(model.get("ranked_count")), _num(model.get("min_universe_for_buy"))
    if ranked is not None and min_u is not None and ranked < min_u and (buys or buy_rows or list_buys):
        errors.append(f"FAIL BUY published with ranked_count {ranked:g} below min_universe_for_buy {min_u:g}")
    if list_buys and isinstance(asof, str) and isinstance(fr.get("expected_session"), str) \
            and asof < fr["expected_session"]:
        errors.append(f"FAIL {len(list_buys)} Today's-list BUY row(s) on data older than the expected session "
                      f"({asof} < {fr['expected_session']})")
    ranks = {}
    for w in watch:
        r = w.get("rank")
        if isinstance(r, int) and not isinstance(r, bool):
            ranks.setdefault(r, []).append(w.get("symbol"))
    for r, syms in sorted(ranks.items()):
        if len(syms) > 1:
            errors.append(f"FAIL rank {r} is shared by {len(syms)} watchlist rows ({', '.join(map(str, syms[:4]))})")
    # freshness: closes older than the expected session are stale
    expected = fr.get("expected_session")
    if isinstance(asof, str) and isinstance(expected, str) and asof < expected and fr.get("is_stale") is not True:
        errors.append(f"FAIL data_asof {asof} is older than the expected session {expected} but freshness.is_stale "
                      "is not true")
    if fr.get("data_asof") is not None and fr.get("data_asof") != asof:
        errors.append(f"FAIL freshness.data_asof {fr.get('data_asof')} != data_asof {asof}")
    return errors


# audit 02-1: the pipeline_status entries whose failure blocks every new buy, with the code the engine then writes
# (decision/pipeline.py step 6). A list with BUY rows needs every one of them (a missing entry is unknown, not fine).
# quality_lists or company_figures: the one that model.quality_source names
_BLOCKING_SOURCES = ("market_data_store", "red_flags_official", "quality_lists", "paper_ledger", "session_check")


def required_block_reasons(doc) -> dict:
    """{code: why} - the no-new-buys reasons the raw sections call for, re-derived (never read from the reasons)."""
    src = (doc.get("pipeline_status") or {}).get("sources") or {}

    def entry(name):
        return src[name] if isinstance(src.get(name), dict) else {}
    out = {}
    state = (doc.get("regime") or {}).get("state")
    if (doc.get("freshness") or {}).get("is_stale") is True:
        out["STALE_DATA"] = "freshness.is_stale is true"
    if state in ("RISK_OFF", "UNKNOWN"):
        out["REGIME_" + state] = f"the regime is {state}"
    if entry("session_check").get("blocking") is True:
        out["SESSION_MISMATCH"] = "session_check is blocking"
    ql = entry("quality_lists").get("status")
    if ql is not None and ql != "ok" and (doc.get("model") or {}).get("quality_source") == "nse_quality_lists":
        out["QUALITY_LISTS_STALE" if ql == "stale" else "QUALITY_LISTS_MISSING"] = f"quality_lists is {ql}"
    if (doc.get("model") or {}).get("quality_source") == "own_score" and entry("company_figures").get("status") != "ok":
        out["QUALITY_FIGURES_MISSING"] = f"company_figures is {entry('company_figures').get('status')}"
    if entry("paper_ledger").get("status") == "failed":
        out["LEDGER_INVALID"] = "paper_ledger failed"
    if entry("market_data_verify").get("status") == "failed":
        out["STORE_NOT_VERIFIED"] = "market_data_verify failed"
    papers = [p.get("status") for p in (doc.get("newspapers") or {}).get("papers") or [] if isinstance(p, dict)]
    off = entry("red_flags_official").get("status")
    if off is not None and off != "ok" and papers and not any(x in ("READ", "PARTIAL") for x in papers):
        out["RED_FLAG_CHECK_INCOMPLETE"] = "no official source answered and no paper was read (S7)"
    return out


def _check_hard_rules(doc) -> list[str]:
    """Audit 02-1: the hard rules worked out again from the raw numbers, so a wrong flag, state or gate can not carry a
    BUY: the regime from NIFTY 50's close, its 200-day EMA and its sessions; a weekly check only on the week's last
    NSE session (D40, S5); a BUY only above the stock's own 200-day EMA; every blocking source named in
    no_new_buys_reasons; morning BUY rows in market hours only with the live-price guard, on the committed limits."""
    from decision import calendar as cal
    from decision import live_quotes
    from decision import todays_list as tl
    errors = []
    asof = doc.get("data_asof")
    reg = doc.get("regime") or {}
    close, ema, n = _num(reg.get("close")), _num(reg.get("ema200")), _num(reg.get("sessions"))
    span = _num((doc.get("model") or {}).get("ema_span")) or 200
    if reg.get("state") == "RISK_ON" and not (close is not None and ema is not None and close >= ema - 1e-4):
        errors.append(f"FAIL regime RISK_ON but the NIFTY 50 close {close} is not above its 200-day EMA {ema} (AD11)")
    if reg.get("state") == "RISK_OFF" and close is not None and ema is not None and close > ema + 1e-4:
        errors.append(f"FAIL regime RISK_OFF but the NIFTY 50 close {close} is above its 200-day EMA {ema}")
    if reg.get("state") in ("RISK_ON", "RISK_OFF") and n is not None and n < span + 1:
        errors.append(f"FAIL regime {reg.get('state')} from {n:g} sessions: a {span:g}-day EMA needs {span + 1:g}")
    if tl.weekly_check(doc) and _date_ok(asof) and not cal.is_week_end_session(asof, cal.load_holidays()):
        errors.append(f"FAIL engine_mode.weekly_check true but {asof} is not the week's last NSE session (D40, S5)")
    sample = doc.get("sample") is True                      # the hand-made website sample: made-up numbers, says so
    for w in [] if sample else doc.get("watchlist") or []:
        price = ((w.get("components") or {}).get("price") or {}) if isinstance(w, dict) else {}
        if isinstance(w, dict) and w.get("decision") == "BUY":
            c, e = _num(price.get("close")), _num(price.get("ema200"))
            if price.get("above_ema200") is not True or (c is not None and e is not None and c < e - 1e-4):
                errors.append(f"FAIL watchlist {w.get('symbol')} is BUY below its own 200-day EMA (close {c}, EMA {e}; "
                              "BELOW_OWN_EMA200)")
    # the session this run had to be built on, from its own publish time (an old file under a new time is not fresh)
    fr, made = doc.get("freshness") or {}, None
    try:
        made = dt.datetime.fromisoformat(str(doc.get("generated_at_ist")))
    except ValueError:
        pass
    if made is not None and not sample and fr.get("expected_session"):
        want = cal.session_dates(made, {"data_ready_hour_ist": _model_number("data_ready_hour_ist", default=18)},
                                 cal.load_holidays())[0].isoformat()
        if fr["expected_session"] != want:
            errors.append(f"FAIL freshness.expected_session {fr['expected_session']} is not {want}, the last session "
                          f"before the run of {doc.get('generated_at_ist')}")
    given = (doc.get("freshness") or {}).get("no_new_buys_reasons") or []
    for code, why in required_block_reasons(doc).items():
        if code not in given:
            errors.append(f"FAIL freshness.no_new_buys_reasons has no {code} although {why}")
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    if t.get("buy") and not sample:
        src = (doc.get("pipeline_status") or {}).get("sources") or {}
        own = (doc.get("model") or {}).get("quality_source") == "own_score"
        gone = [k for k in (("company_figures" if own and x == "quality_lists" else x) for x in _BLOCKING_SOURCES) if not isinstance(src.get(k), dict)]
        if gone:
            errors.append(f"FAIL todays_list has BUY rows but pipeline_status has no {', '.join(gone)} (unknown = no "
                          "new buys)")
    lg = t.get("live_guard") if isinstance(t.get("live_guard"), dict) else None
    if doc.get("synthetic") is not True:                    # a SYNTHETIC file is never Jay's list and asks no quote
        if t.get("buy") and lg is None and t.get("built_by_mode") == "morning" and t.get("valid_reason") == "MARKET_HOURS":
            errors.append("FAIL todays_list: BUY rows of a morning list in market hours without the live-price guard "
                          "(live_guard block; step L.2)")
        if lg is not None and lg.get("config") != tl.guard_config_view(live_quotes.load_cfg()):
            errors.append("FAIL todays_list.live_guard.config differs from engine/config/live_guard.json")
    return errors


def _check_published_constants(doc) -> list[str]:
    """Audit 02-9: the numbers the website applies to Jay's own holdings are the ones in their source files:
    sell_rules = engine/config/model.json, tax_constants = engine/config/costs_tax.json on the published dates, the
    honesty lines = engine/config/backtest_verdict.json, and the hard rules are printed. A SYNTHETIC or SAMPLE file
    runs on test constants and is not compared. A wrong tax constant or honesty line names its field, so the publish
    gate writes the source file's value back; a wrong sell rule stops the list."""
    if doc.get("synthetic") is True or doc.get("sample") is True:
        return []
    import costs_tax
    from decision import latest21
    from decision import todays_list as tl
    errors = []
    try:
        want = latest21.sell_rules(json.loads(MODEL_FILE.read_text(encoding="utf-8")))
        got = doc.get("sell_rules") if isinstance(doc.get("sell_rules"), dict) else {}
        for k in sorted(set(want) | set(got)):
            if k == "min_order_value_inr" and k not in got:
                continue                      # P10-6: a list made before 31 Dec 2026; the page then checks no minimum, as before
            if got.get(k) != want.get(k):
                errors.append(f"FAIL sell_rules.{k} {got.get(k)!r} is not {want.get(k)!r}, the rule in "
                              "engine/config/model.json")
    except (OSError, ValueError, KeyError) as e:
        errors.append(f"FAIL sell_rules not checked: engine/config/model.json not readable ({type(e).__name__})")
    tc = doc.get("tax_constants") if isinstance(doc.get("tax_constants"), dict) else {}
    vals = tc.get("values") if isinstance(tc.get("values"), dict) else {}
    day = tc.get("resolved_for")
    if day != doc.get("data_asof"):
        errors.append(f"FAIL published_rates tax_constants.resolved_for {day} is not the data date {doc.get('data_asof')}")
    else:
        tick = vals.get("nse_tick_size") if isinstance(vals.get("nse_tick_size"), dict) else {}
        try:
            want = latest21.tax_constants_for(day, costs_tax.load_constants(), order_day=tick.get("resolved_for"))
        except (OSError, ValueError, KeyError, TypeError) as e:
            return errors + [f"FAIL published_rates tax_constants not checked: engine/config/costs_tax.json not readable "
                             f"({type(e).__name__})"]
        for k in sorted(set(want["values"]) | set(vals)):
            if k == "nse_tick_size" and k not in vals:
                continue                                    # optional; the publish gate may have dropped the table
            if vals.get(k) != want["values"].get(k):
                errors.append(f"FAIL published_rates tax_constants.values.{k} differs from its entry in engine/config/costs_tax.json")
        if tc.get("dated_periods") != want.get("dated_periods"):
            errors.append("FAIL published_rates tax_constants.dated_periods differ from engine/config/costs_tax.json")
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else None
    if t is not None:
        said = tl.honesty_block(tl.load_verdict(), doc.get("algo"))                 # as written, or after the text redaction of the run
        if t.get("honesty") not in (said, latest21.sanitize(said, latest21.TEXT_LIMITS)):
            errors.append("FAIL todays_list.honesty differs from engine/config/backtest_verdict.json and the algo part")
        if not (t.get("rules") or {}).get("hard_rules"):
            errors.append("FAIL todays_list.rules.hard_rules is empty (the list must print its hard rules)")
    return errors


_CLOSE_IS = re.compile(r"Close (\d+(?:\.\d+)?) is (\d+(?:\.\d+)?)% below the (entry|highest close since entry) (\d+(?:\.\d+)?)")
_LEVEL_IN_TEXT = re.compile(r", (CONFIRMED|SUSPECTED) - ")


def _check_actions_and_flags(doc) -> list[str]:
    """Audit 02-12: an actions row carries its watchlist row's rank, name and sector (no rank for a stock without a row:
    a held stock that left the universe file, 01-1); a stop-loss SELL names the stock's own close and a fall that reaches the stop; the
    actions are at least the orders this run recorded; a red flag's level is the one its own sentence and effect say,
    and a flag the rank model saw (ADVERSE_EVENT) is still in red_flags."""
    errors = []
    rows = {w.get("symbol"): w for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    sr = doc.get("sell_rules") or {}
    acts = [a for a in doc.get("actions") or [] if isinstance(a, dict)]
    weekly = (((doc.get("pipeline_status") or {}).get("sources") or {}).get("engine_mode") or {}).get("weekly_check")
    # audit 1 (P3-8): the buys of one run alone never pass the sector limit (what is held already is not in this file)
    cap, weight = _num(sr.get("sector_cap_pct")), _num(sr.get("position_weight_pct"))
    by_sector = collections.Counter(a.get("sector") for a in acts if a.get("action") == "BUY" and a.get("sector"))
    for sec, n in sorted(by_sector.items()) if cap and weight else []:
        if n * weight > cap + 1e-9:
            errors.append(f"FAIL actions: {n} BUY rows of {weight:g}% each in {sec} are above the sector limit of {cap:g}% (D21)")
    for i, a in enumerate(acts):
        p, w = f"actions[{i}] {a.get('symbol')}", rows.get(a.get("symbol")) or {}
        # 01-1: a held stock that left the universe file has no watchlist row; its name and sector come from NSE's lists
        for k in ("rank", "name", "sector") if w else ("rank",):
            if a.get(k) != w.get(k) and doc.get("sample") is not True:      # the hand-made sample has loose rows
                errors.append(f"FAIL {p}: {k} {a.get(k)!r} is not {w.get(k)!r}, the value of its watchlist row")
        # audit 1 (P3-8): the rank exit worked out a second time: only at the weekly check, only for a rank worse than the hold rank
        if a.get("rule") in ("D22a", "D22f") and doc.get("sample") is not True:
            hold, rank = _num(sr.get("hold_rank")), _num(a.get("rank"))
            if weekly is not True:
                errors.append(f"FAIL {p}: rule {a['rule']} only at the weekly check (engine_mode.weekly_check is {weekly!r})")
            if hold is not None and rank is not None and rank <= hold:
                errors.append(f"FAIL {p}: rule {a['rule']} with rank {rank:g}, not worse than the hold rank {hold:g}")
        m = _CLOSE_IS.search(str(a.get("reason") or "")) if a.get("rule") == "D22b" and a.get("action") == "SELL" else None
        if m:
            close, base = float(m.group(1)), float(m.group(4))
            own = _num(((w.get("components") or {}).get("price") or {}).get("close"))
            stop = _num(sr.get("stop_loss_from_entry_pct" if m.group(3) == "entry" else "stop_loss_from_high_pct"))
            # P12-1 (D250): a stop-loss made up for a lost evening run names the close of that day, which this file does not hold
            if own is not None and abs(own - close) > 0.0051 and a.get("signal_at") == f"close {doc.get('data_asof')}":
                errors.append(f"FAIL {p}: the stop-loss names a close of {close}, its watchlist row says {own}")
            day = str(a.get("signal_at") or "")[6:]
            if day != str(doc.get("data_asof")) and (day > str(doc.get("data_asof")) or not any(f"on {day}; {why}" in str(a.get("reason")) for why in ("no evening run", "the price of that day"))):      # LA03-3
                errors.append(f"FAIL {p}: a stop-loss of the close of {day or 'no day'} on a list of {doc.get('data_asof')}, without its reason")
            # both prices are printed with 2 decimals: half a paisa each way matters on a low-priced stock
            if stop is not None and base > 0 and 100 * (1 - close / base) < stop - 0.02 - 1.0 / base:
                errors.append(f"FAIL {p}: close {close} is not {stop:g}% below {base} (D22b)")
    n_orders = _num((((doc.get("pipeline_status") or {}).get("sources") or {}).get("engine_mode") or {}).get("orders_recorded"))
    n_acts = sum(1 for a in acts if a.get("action") in ("BUY", "SELL", "TRIM"))
    if n_orders is not None and n_acts < n_orders:
        errors.append(f"FAIL actions has {n_acts} BUY / SELL / TRIM row(s) but the run recorded {n_orders:g} order(s)")
    have = set()
    for i, r in enumerate(doc.get("red_flags") or []):
        if not isinstance(r, dict):
            continue
        have.add((r.get("symbol"), r.get("type")))
        m = _LEVEL_IN_TEXT.search(str(r.get("summary") or ""))
        eff = str(r.get("effect") or "")
        if (m and m.group(1) != r.get("level")) or (eff and eff.startswith("SELL") != (r.get("level") == "CONFIRMED")):
            errors.append(f"FAIL red_flags[{i}] {r.get('symbol')}: level {r.get('level')} but its own text says "
                          f"{m.group(1) if m else eff[:40]}")
    for w in rows.values():
        lost = [str(f)[14:] for f in w.get("flags") or [] if str(f).startswith("ADVERSE_EVENT:")
                and (w.get("symbol"), str(f)[14:]) not in have]
        if lost:
            errors.append(f"FAIL watchlist {w.get('symbol')} carries the red flag(s) {lost} but red_flags has no such row")
    return errors


def bad_call_levels(c) -> str | None:
    """Audit 02-12: why the printed target / stop-loss of an expert call can not be right, or None. Shared with the
    publish gate, which then shows the call without them."""
    t, s = c.get("target"), c.get("stop_loss")
    for name, v in (("target", t), ("stop-loss", s)):
        if v is not None and not _pos(v):
            return f"{name} {v} is not a positive price"
    if t is not None and s is not None:
        if c.get("call") in ("BUY", "ACCUMULATE") and s >= t:
            return f"stop-loss {s} is not below the target {t} on a {c['call']}"
        if c.get("call") in ("SELL", "REDUCE") and s <= t:
            return f"stop-loss {s} is not above the target {t} on a {c['call']}"
    return None


def call_rows(doc):
    """(where, row) of every published expert call: newspaper_views, experts_themes, stock_news, expert_called."""
    for i, v in enumerate(doc.get("newspaper_views") or []):
        if isinstance(v, dict) and v.get("kind") == "STOCK_CALL":
            yield f"newspaper_views[{i}]", v
    et = doc.get("experts_themes") if isinstance(doc.get("experts_themes"), dict) else {}
    for i, v in enumerate(et.get("experts") or []):
        if isinstance(v, dict):
            yield f"experts_themes.experts[{i}]", v
    sn = doc.get("stock_news") if isinstance(doc.get("stock_news"), dict) else {}
    for sym, r in (sn.get("symbols") or {}).items():
        for i, v in enumerate((r or {}).get("expert_calls") or []):
            if isinstance(v, dict):
                yield f"stock_news.{sym}.expert_calls[{i}]", v
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    for r in t.get("expert_called") if isinstance(t.get("expert_called"), list) else []:
        for i, v in enumerate((r.get("calls") or []) if isinstance(r, dict) else []):
            if isinstance(v, dict):
                yield f"todays_list.expert_called {r.get('symbol')} calls[{i}]", v


def bad_nav(n, run_day) -> str | None:
    """Audit 02-12: why one mf_navs row can not be right, or None (the publish gate leaves such a row out)."""
    if not _pos(n.get("nav")) or not math.isfinite(n["nav"]):
        return f"nav {n.get('nav')} is not a positive number"
    if not _date_ok(n.get("nav_date")) or (run_day and n["nav_date"] > run_day):
        return f"nav_date {n.get('nav_date')} is not a date up to the run's day {run_day}"
    return None


CLOCK_MAX_PCT = 300.0       # judgement (audit 02-12): more than this since the start is a fault, not a return


def _check_display_facts(doc) -> list[str]:
    """Audit 02-12: facts the page shows next to the list. None of them can make a wrong BUY or SELL, so every message
    starts with the display field it is about and the publish gate drops that part only (run_daily
    OPTIONAL_DISPLAY_FIELDS): scorecard rows, call_levels, mf_navs, paper_clock, headline_link, news_basis (which
    papers were read), filings_basis (how old the NSE filings are), peak_staircase."""
    from decision import calendar as cal
    from decision import latest21
    from decision import todays_list as tl
    errors = []
    run_day = str(doc.get("generated_at_ist") or "")[:10]
    rules = doc.get("scorecard_rules") if isinstance(doc.get("scorecard_rules"), dict) else {}
    need = _num(rules.get("min_resolved_calls")) or _model_number("scorecard", "min_resolved_calls", default=30)
    show = _num(rules.get("min_calls_to_show"))
    for i, r in enumerate(doc.get("scorecard") or []):
        if not isinstance(r, dict):
            continue
        p = f"FAIL scorecard[{i}] {r.get('source_id')}"
        n, hits, tot = _num(r.get("calls_resolved")), _num(r.get("hits")), _num(r.get("calls_total"))
        if n is None or n < 0 or (hits is not None and not 0 <= hits <= n) or (tot is not None and tot < n):
            errors.append(f"{p}: {hits} hit(s) of {n} resolved of {tot} calls can not be")
            continue
        if r.get("eligible_for_weight") is True and (n < need or not (_num(r.get("avg_excess_return_pct")) or 0) > 0):
            errors.append(f"{p}: eligible for rank weight with {n:g} resolved calls (needs {need:g} and a positive "
                          "excess, D18)")
        if show is None and r.get("hit_rate_raw_pct") is not None and n < 20:
            errors.append(f"{p}: a hit rate from {n:g} resolved calls and no scorecard_rules.min_calls_to_show (R9)")
    for where, c in call_rows(doc):
        why = bad_call_levels(c)
        if why:
            errors.append(f"FAIL call_levels {where}: {why}")
    for i, n in enumerate(doc.get("mf_navs") or []):
        why = bad_nav(n, run_day) if isinstance(n, dict) else "not an object"
        if why:
            errors.append(f"FAIL mf_navs[{i}] {n.get('scheme_code') if isinstance(n, dict) else ''}: {why}")
    for i, n in enumerate(doc.get("news") or []):
        if isinstance(n, dict) and n.get("link") and not str(n["link"]).startswith("https://"):
            errors.append(f"FAIL headline_link news[{i}]: the link is not an https address")
    pc = (doc.get("performance") or {}).get("paper_clock") if isinstance(doc.get("performance"), dict) else None
    for blk in ("lines", "lines_common"):
        v = (pc or {}).get(blk) if isinstance(pc, dict) else None
        for ln in (v.get("lines") if isinstance(v, dict) else v) or []:
            r = _num(ln.get("return_since_start_pct"))
            if (ln.get("status") == "ok") != (r is not None):
                errors.append(f"FAIL paper_clock {blk} {ln.get('key')}: status {ln.get('status')} with return {r}")
            elif r is not None and not -100 <= r <= CLOCK_MAX_PCT:
                errors.append(f"FAIL paper_clock {blk} {ln.get('key')}: a return of {r}% since the start can not be")
    rows = {w.get("symbol"): w for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    ps = doc.get("peak_staircase") if isinstance(doc.get("peak_staircase"), dict) else {}
    dates = ps.get("dates") if isinstance(ps.get("dates"), list) else []
    for sym, st in (ps.get("symbols") or {}).items():
        try:
            at, v = latest21.peak_points(st, len(dates))[-1]
            day = dates[at]
        except ValueError:
            continue                                        # the shape is reported by _check_sw2
        w = rows.get(sym) or {}
        close = _num(((w.get("components") or {}).get("price") or {}).get("close"))
        # audit #4 A8: a stock without a bar on the data date (halted) keeps its last close, while the point carries the
        # dividends that went ex since then: it may be lower, never higher
        halted = day != doc.get("data_asof")
        if close is not None and day == w.get("asof") and (v - close > 0.011 or (not halted and close - v > 0.011)):
            errors.append(f"FAIL peak_staircase {sym}: its last point {v} is not the close {close} of {day}")
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else None
    ns = t.get("news_status") if t is not None and isinstance(t.get("news_status"), dict) else {}
    states = [s.get("status") for s in ns.get("sources") or [] if isinstance(s, dict) and s.get("kind") in ("paper", "magazine")]
    want = "READ" if states and all(x == "READ" for x in states) else \
        "PARTIAL" if any(x in ("READ", "PARTIAL") for x in states) else "MISSING"
    if t is not None and ns and ns.get("overall") != want:
        errors.append(f"FAIL news_basis: news is called {ns.get('overall')} but its papers say {want}")
    for q in (doc.get("newspapers") or {}).get("papers") or []:
        if isinstance(q, dict) and q.get("status") in ("READ", "PARTIAL") and (_num(q.get("pages_total")) or 0) > 0 \
                and _num(q.get("pages_read")) == 0:
            errors.append(f"FAIL news_basis: {q.get('paper')} is {q['status']} with 0 of {q['pages_total']} pages read")
    ed = (doc.get("newspapers") or {}).get("date")
    if _date_ok(ed) and _date_ok(run_day):
        first = cal.edition_date(run_day, holidays=cal.load_holidays()).isoformat()
        if not first <= ed <= run_day:
            errors.append(f"FAIL news_basis: the edition {ed} is not the one a run on {run_day} reads (from {first})")
    fil = (((doc.get("pipeline_status") or {}).get("sources") or {}).get("red_flags_nse_filings_facts") or {})
    if fil.get("state") in ("OK", "PARTIAL") and run_day and fil.get("asof") != run_day:
        errors.append(f"FAIL filings_basis: NSE filings {fil.get('state')} but the newest file is of {fil.get('asof')}, "
                      f"not of {run_day}")
    return errors


def _check_ranks_and_labels(doc) -> list[str]:
    """Audit 02-3: ranks 1..ranked_count with no gap, in score order (the score is 100 x (n - rank) / (n - 1), one
    decimal, scoring.rank_universe; a D18 scorecard tilt may move a stock, never the others past each other), the
    label by the band rule (BUY to top_n, HOLD to hold_rank, AVOID below; a HOLD inside the buy band says why), and a
    positive close dated the data date on every ranked row."""
    if doc.get("sample") is True:                           # the hand-made website sample shows 27 rows of 452
        return []
    errors = []
    model = doc.get("model") or {}
    top_n, hold = _num(model.get("top_n")), _num(model.get("hold_rank"))
    ranked = [w for w in doc.get("watchlist") or [] if isinstance(w, dict) and _num(w.get("rank")) is not None]
    ranked.sort(key=lambda w: w["rank"])
    n = len(ranked)
    if [w["rank"] for w in ranked] != list(range(1, n + 1)) or model.get("ranked_count", n) != n:
        errors.append(f"FAIL watchlist ranks must be 1 to ranked_count without a gap (ranked_count "
                      f"{model.get('ranked_count')}, {n} ranked rows)")
        return errors
    still = [w for w in ranked if not any(str(f).startswith("SCORECARD_TILT_") for f in w.get("flags") or [])]
    tilted = len(still) < n
    for i, w in enumerate(ranked):
        sym, r, s = w.get("symbol"), w["rank"], _num(w.get("score"))
        want = round(100.0 * (n - r) / (n - 1), 1) if n > 1 else 100.0
        if s is None or not 0 <= s <= 100 or (not tilted and abs(s - want) > 0.051):
            errors.append(f"FAIL watchlist {sym}: score {w.get('score')} does not belong to rank {r} of {n} "
                          f"(expected {want})")
        dec = w.get("decision")
        if top_n is not None and hold is not None:
            ok = dec == "AVOID" if r > hold else dec == "HOLD" if r > top_n else \
                dec == "BUY" or (dec == "HOLD" and bool(w.get("reasons")))
            if not ok:
                errors.append(f"FAIL watchlist {sym}: label {dec} at rank {r} (BUY to {top_n:g}, HOLD to {hold:g}, "
                              "AVOID below; a HOLD in the buy band needs its reason)")
        comp = w.get("components") or {}
        if not _pos((comp.get("price") or {}).get("close")):
            errors.append(f"FAIL watchlist {sym}: ranked with close {(comp.get('price') or {}).get('close')!r}")
        if w.get("asof") != doc.get("data_asof"):
            errors.append(f"FAIL watchlist {sym}: ranked on a close of {w.get('asof')}, not of {doc.get('data_asof')}")
        for k in ("quality_pct", "momentum_pct"):
            if comp.get(k) is not None and not (_num(comp[k]) is not None and 0 <= comp[k] <= 1):
                errors.append(f"FAIL watchlist {sym}: {k} {comp[k]} is not a percentile from 0 to 1")
        errors += _two_copies(w, comp, model)
    for a, b in zip(still, still[1:]):
        ca, cb = (_num((x.get("components") or {}).get("composite")) for x in (a, b))
        if (_num(a.get("score")) or 0) < (_num(b.get("score")) or 0) or (None not in (ca, cb) and ca < cb):
            errors.append(f"FAIL watchlist: {a.get('symbol')} (rank {a['rank']}) scores below {b.get('symbol')} (rank "
                          f"{b['rank']})")
    return errors


def _two_copies(w, comp, model) -> list[str]:
    """Last audit 1 (LA03-8): what a ranked row says twice must agree: the composite and its two percentiles (S1), the rank and the
    200-day average in the triage inputs the browser reads, and the same in the row itself."""
    errors, sym = [], w.get("symbol")
    wt = model.get("weights") or {}
    c, q, m = (_num(comp.get(k)) for k in ("composite", "quality_pct", "momentum_pct"))
    if comp.get("rank_method") == "percentile" and None not in (c, q, m, _num(wt.get("quality")), _num(wt.get("momentum"))) \
            and not _num(wt.get("low_vol")) and not _num(wt.get("news")) and abs(c - (wt["quality"] * q + wt["momentum"] * m)) > 2e-4:
        errors.append(f"FAIL watchlist {sym}: composite {c} is not {wt['quality']:g} x quality_pct {q} + {wt['momentum']:g} x momentum_pct {m}")
    t, p = w.get("triage_inputs") or {}, comp.get("price") or {}
    if "rank" in t and t["rank"] != w["rank"]:
        errors.append(f"FAIL watchlist {sym}: triage_inputs.rank {t['rank']} is not its rank {w['rank']}")
    if isinstance(p.get("above_ema200"), bool) and "below_200dma" in t and t["below_200dma"] is not (not p["above_ema200"]):
        errors.append(f"FAIL watchlist {sym}: triage_inputs.below_200dma {t['below_200dma']} does not fit price.above_ema200 {p['above_ema200']}")
    return errors


def _check_row_numbers(doc) -> list[str]:
    """Audit 02-3: every row of Today's list shows its watchlist row's own numbers, and the stop reference is the D22b
    rule on that close; the order-helper numbers (display only: they name their field) are on the scale of the close."""
    errors = []
    t = doc.get("todays_list") if isinstance(doc.get("todays_list"), dict) else {}
    rows = {w.get("symbol"): w for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    pct = _num((doc.get("sell_rules") or {}).get("stop_loss_from_entry_pct"))
    for sec in ("buy", "watch", "expert_called"):
        for r in t.get(sec) if isinstance(t.get(sec), list) else []:
            w = rows.get(r.get("symbol")) if isinstance(r, dict) else None
            if w is None:
                continue
            p = f"todays_list.{sec} {r.get('symbol')}"
            comp = w.get("components") or {}
            want = {"name": w.get("name"), "sector": w.get("sector"), "decision": w.get("decision"),
                    "quality_pct": comp.get("quality_pct"), "momentum_pct": comp.get("momentum_pct"),
                    "close": _num((comp.get("price") or {}).get("close")), "close_asof": w.get("asof")}
            if sec != "expert_called":
                want["score"] = w.get("score")
                c = want["close"]
                want["stop_reference"] = round(c * (1 - pct / 100), 2) if c and pct is not None else None
            for k, v in want.items():
                if r.get(k) != v:
                    errors.append(f"FAIL {p}: {k} {r.get(k)!r} is not {v!r}, the value of its watchlist row"
                                  + (f" (close less {pct:g}%, D22b)" if k == "stop_reference" and pct is not None else ""))
            errors += _order_scale_errors(p, r, w)
    return errors


def _order_scale_errors(p, r, w) -> list[str]:
    """The last of the 10 lows is the signal session's own low, so it is never above the close; an ATR above 25% of the
    close or a low above 3 times it is another scale; the tick's month-end close stays within 3 times the close unless
    a split or bonus lies between them. NSE's widest daily band is 20%, so real rows are far inside."""
    c = r.get("close")
    if not _pos(c):
        return []
    errors = []
    lows = r.get("lows_10")
    if isinstance(lows, list) and lows and all(_pos(x) for x in lows) and (lows[-1] > c + 0.011 or max(lows) > 3 * c):
        errors.append(f"FAIL {p}: lows_10 do not fit the close {c} (last {lows[-1]}, highest {max(lows)})")
    if _pos(r.get("atr14")) and r["atr14"] > 0.25 * c:
        errors.append(f"FAIL {p}: atr14 {r['atr14']} is more than 25% of the close {c}")
    nt = r.get("nse_tick") if isinstance(r.get("nse_tick"), dict) else {}
    b, day = nt.get("basis_close"), str(nt.get("basis_date") or "")
    moved = any(str(e.get("ex_date") or "") > day for e in (w.get("corporate_actions") or {}).get("events") or []
                if isinstance(e, dict))
    if _pos(b) and not moved and not c / 3 <= b <= 3 * c:
        errors.append(f"FAIL {p}: nse_tick.basis_close {b} is not on the scale of the close {c}")
    return errors


def _check_algo(doc, flagged, paused, nnb, state) -> list[str]:
    """latest.json `algo` (additive 2.1, W5). Hard rules: a BUY is actionable only for an ACTIVE strategy with regime
    RISK_ON, no no_new_buys, not paused and no red flag (SUSPECTED or CONFIRMED) on the stock; a blocked BUY must say
    why (blocked_by). A signal's status equals its strategy's status. NOT_AVAILABLE (no stats file or an engine
    error): nothing ACTIVE or actionable. Never a quantity (FORBIDDEN_KEYS covers quantity/qty)."""
    a = doc.get("algo")
    if a is None:
        return []
    errors = []
    strat = {s.get("id"): s.get("status") for s in a.get("strategies") or []}
    na = a.get("status") == "NOT_AVAILABLE"
    if na and any(v == "ACTIVE" for v in strat.values()):
        errors.append("FAIL algo NOT_AVAILABLE but a strategy is ACTIVE")
    if a.get("asof") not in (None, doc.get("data_asof")):
        errors.append(f"FAIL algo.asof {a.get('asof')} != data_asof {doc.get('data_asof')}")
    for i, s in enumerate(a.get("signals") or []):
        p = f"algo.signals[{i}] {s.get('symbol')} {s.get('strategy')}"
        if s.get("strategy") not in strat:
            errors.append(f"FAIL {p}: strategy not in algo.strategies")
        elif s.get("status") != strat[s.get("strategy")]:
            errors.append(f"FAIL {p}: status {s.get('status')} differs from its strategy's {strat[s.get('strategy')]}")
        if na and (s.get("status") == "ACTIVE" or s.get("actionable")):
            errors.append(f"FAIL {p}: actionable/ACTIVE while algo is NOT_AVAILABLE")
        if s.get("signal_at") != doc.get("data_asof"):
            errors.append(f"FAIL {p}: signal_at {s.get('signal_at')} != data_asof")
        if s.get("side") == "BUY":
            must_block = []
            if state != "RISK_ON":
                must_block.append(f"regime {state}")
            if paused or nnb:
                must_block.append("paused or no_new_buys")
            if s.get("symbol") in flagged:
                must_block.append("red flag on the stock (D20)")
            if s.get("actionable"):
                if s.get("status") != "ACTIVE":
                    errors.append(f"FAIL {p}: actionable BUY of an INFORMATION_ONLY strategy")
                if must_block or s.get("blocked_by"):
                    errors.append(f"FAIL {p}: actionable BUY despite {must_block or s.get('blocked_by')}")
            elif must_block and not s.get("blocked_by"):
                errors.append(f"FAIL {p}: blocked BUY ({must_block}) without blocked_by")
            stop, ref = s.get("stop_loss"), s.get("reference_close")
            if not (isinstance(stop, (int, float)) and isinstance(ref, (int, float)) and 0 < stop < ref):
                errors.append(f"FAIL {p}: BUY needs 0 < stop_loss < reference_close")
            rps = s.get("risk_per_share")
            if isinstance(stop, (int, float)) and isinstance(ref, (int, float)) and \
                    not (isinstance(rps, (int, float)) and abs(rps - (ref - stop)) <= 0.011):
                errors.append(f"FAIL {p}: risk_per_share {rps} != reference_close - stop_loss")
    for i, o in enumerate(a.get("open_signals") or []):
        if o.get("state") == "VALID" and o.get("symbol") in flagged and not o.get("blocked_by"):
            errors.append(f"FAIL algo.open_signals[{i}] {o.get('symbol')}: red flag without blocked_by")
    once = [(o.get("symbol"), o.get("strategy"), o.get("signal_at")) for o in a.get("open_signals") or []]           # LA05-1
    if len(set(once)) != len(once):
        errors.append("FAIL algo.open_signals: one signal stands twice")
    gone = [x.get("symbol") for x in a.get("exit_signals") or []]                                                     # LA05-2
    if len(set(gone)) != len(gone) or any(str(x.get("since")) > str(doc.get("data_asof")) for x in a.get("exit_signals") or []):
        errors.append("FAIL algo.exit_signals: a stock stands twice, or a day is after the data date")
    errors += _check_algo_rn3(a, strat)
    return errors


def _check_algo_rn3(a, strat) -> list[str]:
    """RN-3 (additive 2.1): a research setting (strategies[].research true, Jay D126) is never ACTIVE; a paper
    sub-ledger row adds up (value = cash + open value) and its streak level follows its own numbers (G153: RED above
    the backtest maximum, AMBER above its p95); every AMBER / RED row has its STRATEGY_STREAK alarm and every alarm a
    sub-ledger row of a known strategy at the same level (an alarm is a watch note: it never changes a status)."""
    errors = []
    for r in a.get("strategies") or []:
        if r.get("research") is True and r.get("status") == "ACTIVE":
            errors.append(f"FAIL algo.strategies {r.get('id')}: a research setting is ACTIVE (D126: research only)")
    levels = {}
    for i, b in enumerate(a.get("subledgers") or []):
        p = f"algo.subledgers[{i}] {b.get('strategy')}"
        if b.get("strategy") not in strat:
            errors.append(f"FAIL {p}: strategy not in algo.strategies")
        if b.get("status") != "OK":
            continue
        v, c, o = b.get("value_inr"), b.get("cash_inr"), b.get("open_value_inr")
        if not all(isinstance(q, (int, float)) for q in (v, c, o)) or abs(v - (c + o)) > 0.05:
            errors.append(f"FAIL {p}: value_inr {v} != cash_inr {c} + open_value_inr {o}")
        frozen = [f.get("symbol") for f in b.get("frozen_positions") or []]          # G359
        if len(set(frozen)) != len(frozen) or len(frozen) > (b.get("open_positions") or 0):
            errors.append(f"FAIL {p}: frozen_positions {frozen} are not among its {b.get('open_positions')} open positions")
        cur, p95, mx = b.get("current_losing_streak"), b.get("backtest_p95_losing_streak"), b.get("backtest_max_losing_streak")
        want = None
        if isinstance(cur, int) and isinstance(p95, int):
            want = "RED" if isinstance(mx, int) and cur > max(mx, p95) else ("AMBER" if cur > p95 else "OK")  # G274
        if b.get("streak_level") != want:
            errors.append(f"FAIL {p}: streak_level {b.get('streak_level')} != {want} from its own numbers")
        levels[b.get("strategy")] = b.get("streak_level")
    alarmed = {}
    for i, al in enumerate(a.get("streak_alarms") or []):
        sid = al.get("strategy")
        alarmed[sid] = al.get("level")
        if al.get("code") != "STRATEGY_STREAK" or al.get("level") not in ("AMBER", "RED") or levels.get(sid) != al.get("level"):
            errors.append(f"FAIL algo.streak_alarms[{i}] {sid}: not a STRATEGY_STREAK AMBER/RED alarm matching its "
                          "sub-ledger row")
    for sid, lvl in levels.items():
        if lvl in ("AMBER", "RED") and alarmed.get(sid) != lvl:
            errors.append(f"FAIL algo.subledgers {sid}: streak {lvl} without its STRATEGY_STREAK alarm")
    return errors


TL_HARD_REASONS = ("LIQUIDITY_BOTTOM_10PCT", "BELOW_TRADING_LIMIT", "LIQUIDITY_DATA_MISSING", "PRICE_GAPS_IN_LOOKBACK", "STALE_PRICES",
                   "PRICE_SOURCE_FAILED", "CORPORATE_ACTIONS_UNVERIFIED", "LENDER_TYPE_UNRESOLVED",
                   "QUALITY_LISTS_STALE", "QUALITY_LISTS_MISSING", "QUALITY_FIGURES_MISSING", "QUALITY_FIGURES_OLD",
                   "QUALITY_TOO_FEW_YEARS", "QUALITY_LENDER_NOT_KNOWN", "UNIVERSE_TOO_SMALL", "COMPLETENESS_GATE",
                   "PLEDGE_GATE", "SECTOR_MODEL_MISSING", "PEER_GROUP_TOO_SMALL", "DEMERGER_UNADJUSTED_REVIEW",
                   "NEWS_VETO_REVIEW_REQUIRED", "SURVEILLANCE_SERIES")
# G113 (MG-1): same pattern as engine/decision/newsfeed.PAGE_LABEL_PATTERN (test_g113_page_labels checks they match)
_PAGE_LABEL = re.compile(r"(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\)")


def _check_todays_list(doc, flagged, paused, nnb, state) -> list[str]:
    """latest.json todays_list (additive 2.1; W7, audit batch 5, batch 6A). The list is re-checked from the raw
    sections - watchlist, red_flags, algo (EXIT signals), regime, freshness, pipeline_status, stock_news - and never
    trusted (module docstring). A file without the section is valid (the website says the list is not published); a
    section of the wrong type is left to the contract check."""
    t = doc.get("todays_list")
    if not isinstance(t, dict):
        return []
    from decision import todays_list as tl
    errors = []
    asof = doc.get("data_asof")
    fr = doc.get("freshness") or {}
    sources = (doc.get("pipeline_status") or {}).get("sources") or {}
    model = doc.get("model") or {}
    buy = [r for r in (t.get("buy") if isinstance(t.get("buy"), list) else []) if isinstance(r, dict)]
    watch = [r for r in (t.get("watch") if isinstance(t.get("watch"), list) else []) if isinstance(r, dict)]
    if t.get("signal_close") != asof or t.get("asof") != asof:
        errors.append(f"FAIL todays_list.signal_close/asof {t.get('signal_close')}/{t.get('asof')} != data_asof {asof}")
    if t.get("live_price_note") != tl.LIVE_PRICE_NOTE.format(close=asof):
        errors.append("FAIL todays_list.live_price_note must be: " + tl.LIVE_PRICE_NOTE.format(close=asof))
    v = doc.get("actions_valid_from") or {}
    if v and (t.get("valid_from") != v.get("session_date") or t.get("valid_reason") != v.get("reason")):
        errors.append("FAIL todays_list.valid_from / valid_reason differ from actions_valid_from")
    if (t.get("status") == "FINAL") != (t.get("built_by_mode") == "morning"):
        errors.append(f"FAIL todays_list.status {t.get('status')} from a {t.get('built_by_mode')} run "
                      "(FINAL only from the morning run)")
    mode = (sources.get("engine_mode") or {}).get("mode")
    if mode is not None and t.get("built_by_mode") != mode:
        errors.append(f"FAIL todays_list.built_by_mode {t.get('built_by_mode')} != engine_mode.mode {mode}")
    # ---- D195: BUY rows on every trading day; the flag says only whether the paper portfolio buys on this close
    weekly = tl.weekly_check(doc)
    if t.get("weekly_check") is not weekly:
        errors.append(f"FAIL todays_list.weekly_check {t.get('weekly_check')} != engine_mode.weekly_check {weekly}")
    # ---- global blocks: any of them means an empty BUY list with the reasons
    ranked, min_u = _num(model.get("ranked_count")), _num(model.get("min_universe_for_buy"))
    why_blocked = []
    if state != "RISK_ON":
        why_blocked.append(f"regime {state}")
    if paused:
        why_blocked.append("paused")
    if nnb:
        why_blocked.append(f"no_new_buys {fr.get('no_new_buys_reasons')}")
    if fr.get("is_stale") is True:
        why_blocked.append("stale data")
    if _store_why(doc, sources):
        why_blocked.append("price store not complete")
    if ranked is not None and min_u is not None and ranked < min_u:
        why_blocked.append("too few ranked stocks")
    reasons = t.get("buy_blocked_reasons") if isinstance(t.get("buy_blocked_reasons"), list) else []
    if why_blocked and (buy or t.get("buy_status") != "BLOCKED" or not reasons):
        errors.append(f"FAIL todays_list: {', '.join(why_blocked)} must give an empty buy list, buy_status BLOCKED "
                      f"and buy_blocked_reasons (found {len(buy)} BUY row(s), {t.get('buy_status')})")
    if (t.get("buy_status") == "BLOCKED") != bool(reasons):
        errors.append("FAIL todays_list.buy_status BLOCKED must come with buy_blocked_reasons, OPEN with none")
    if reasons and buy:
        errors.append("FAIL todays_list: buy_blocked_reasons given but the buy list is not empty")
    # ---- the raw sections
    rows = {w.get("symbol"): w for w in doc.get("watchlist") or [] if isinstance(w, dict)}
    top_n = model.get("top_n")
    exit_sig = set(tl.algo_exits(doc))
    ns = t.get("news_status") if isinstance(t.get("news_status"), dict) else {}
    overall = ns.get("overall")
    paper_state = {p.get("paper"): tl._paper_state(p.get("status"))
                   for p in (doc.get("newspapers") or {}).get("papers") or [] if isinstance(p, dict)}
    read_any = False
    for s in ns.get("sources") or []:
        if not isinstance(s, dict) or s.get("kind") not in ("paper", "magazine"):
            continue
        if s.get("kind") == "paper" and s.get("source") in paper_state and s.get("status") != paper_state[s.get("source")]:
            errors.append(f"FAIL todays_list.news_status {s.get('source')} is {s.get('status')} but newspapers says "
                          f"{paper_state[s.get('source')]} (a FAILED or unread paper is MISSING)")
        read_any = read_any or s.get("status") in ("READ", "PARTIAL")
    if overall not in ("READ", "PARTIAL", "MISSING") or (overall == "MISSING") == read_any:
        errors.append(f"FAIL todays_list.news_status.overall {overall} does not match its sources "
                      "(MISSING exactly when no paper or magazine was read)")
    if ns.get("layer") == "FAILED" and (sources.get("news_layer") or {}).get("status") != "failed":
        errors.append("FAIL todays_list.news_status.layer FAILED without pipeline_status news_layer failed")
    fsrc = sources.get("red_flags_nse_filings_facts") or {}
    fstate = fsrc.get("state")
    if fstate is not None and ns.get("filings_state") not in (None, fstate):
        errors.append(f"FAIL todays_list.news_status.filings_state {ns.get('filings_state')} != pipeline_status "
                      f"red_flags_nse_filings_facts {fstate}")
    # AUD-A-01: a PARTIAL filings day names its failed feeds, the same in both places, and never reads "ok"
    nfail = ns.get("filings_failed_feeds")
    if ns.get("filings_state") == "PARTIAL" and not (isinstance(nfail, list) and nfail):
        errors.append("FAIL todays_list.news_status: filings_state PARTIAL must name the failed feeds "
                      "(filings_failed_feeds)")
    if ns.get("filings_state") not in (None, "PARTIAL") and nfail:
        errors.append("FAIL todays_list.news_status.filings_failed_feeds given but filings_state is not PARTIAL")
    if fstate == "PARTIAL" and fsrc.get("status") == "ok":
        errors.append("FAIL pipeline_status red_flags_nse_filings_facts: PARTIAL can not be status ok")
    if fstate is not None and nfail is not None and list(fsrc.get("failed_feeds") or []) != list(nfail or []):
        errors.append(f"FAIL todays_list.news_status.filings_failed_feeds {nfail} != pipeline_status "
                      f"red_flags_nse_filings_facts failed_feeds {fsrc.get('failed_feeds')}")
    # G138: a feed cut at the item cap is named, the same in both places, and only on a day that was read
    ncut = ns.get("filings_truncated_feeds")
    if ncut and ns.get("filings_state") not in ("OK", "PARTIAL"):
        errors.append("FAIL todays_list.news_status.filings_truncated_feeds given but filings_state is not OK or PARTIAL")
    if fstate is not None and list(fsrc.get("truncated_feeds") or []) != list(ncut or []):
        errors.append(f"FAIL todays_list.news_status.filings_truncated_feeds {ncut} != pipeline_status "
                      f"red_flags_nse_filings_facts truncated_feeds {fsrc.get('truncated_feeds')}")
    # audit 02-5: every official feed whose own entry failed is named, and then the feeds are not "READ"
    off = sources.get("red_flags_official") if isinstance(sources.get("red_flags_official"), dict) else {}
    down = {n for k, n in (("sebi_rss", "SEBI"), ("rbi_press_releases", "RBI"), ("ibbi_public_announcements", "IBBI"))
            if (sources.get("red_flags_" + k) or {}).get("status") == "failed"}
    if "official_failed_feeds" in ns or "failed_feeds" in off:        # files before 22 Dec 2026 have neither
        want_off = tl.official_not_read(off)
        shown = [s.get("status") for s in ns.get("sources") or [] if isinstance(s, dict)
                 and s.get("source") == "OFFICIAL_RED_FLAGS"]
        if ns.get("official_failed_feeds") != want_off or not down <= set(want_off) or (want_off and "READ" in shown):
            errors.append(f"FAIL todays_list.news_status.official_failed_feeds {ns.get('official_failed_feeds')} (shown "
                          f"{shown}) but pipeline_status says not read: {sorted(down | set(want_off))}")
    # last audit 1 (LA03-1): stored days that cannot be read are named on the list too, so no row says "clear"
    gone = (sources.get("red_flags_lookback") or {}).get("unread")
    if gone is not None and list(ns.get("lookback_unread") or []) != list(gone):
        errors.append(f"FAIL todays_list.news_status.lookback_unread {ns.get('lookback_unread')} != pipeline_status red_flags_lookback {gone}")
    overall = tl.news_effective(ns)              # MISSING also when the per-stock news layer failed in the run
    sn = doc.get("stock_news") if isinstance(doc.get("stock_news"), dict) else None
    sn_syms = (sn or {}).get("symbols") or {}
    seen, last_key = set(), None

    def news_check(p, r):
        n = r.get("news") if isinstance(r.get("news"), dict) else {}
        st = n.get("status")
        if (st == "MISSING") != (overall == "MISSING"):
            errors.append(f"FAIL {p}: news status {st} while news overall is {overall}")
        elif sn is not None and overall != "MISSING" and st != tl.news_signal(sn_syms.get(r.get("symbol")), overall):
            errors.append(f"FAIL {p}: news status {st} != the rule on stock_news "
                          f"({tl.news_signal(sn_syms.get(r.get('symbol')), overall)})")
        for j, it in enumerate(n.get("items") or []):
            if not isinstance(it, dict) or not it.get("paper") or not it.get("date") or \
                    not _PAGE_LABEL.fullmatch(str(it.get("page_label") or "")):
                errors.append(f"FAIL {p}: news item {j} needs paper, page label (p.N / sec.N) and date")
        return st

    def checks_check(p, r, is_buy):
        """6A.4: the pills are re-derived from the raw sections; a BUY row has no FAIL pill; nothing upgrades."""
        want = tl.checks_passed(tl.check_inputs(doc, r.get("symbol"), ns))
        got = r.get("checks")
        if got != want:
            errors.append(f"FAIL {p}: checks {(got or {}).get('passed') if isinstance(got, dict) else got} of "
                          f"{(got or {}).get('total') if isinstance(got, dict) else '?'} differ from the rule on the raw "
                          f"sections ({want['passed']} of {want['total']}; failed {want['failed']})")
        if is_buy and want["failed"]:
            errors.append(f"FAIL {p}: BUY row with failed check(s) {want['failed']}")

    for i, r in enumerate(buy):
        sym = r.get("symbol")
        p = f"todays_list.buy[{i}] {sym}"
        w = rows.get(sym)
        if sym in seen:
            errors.append(f"FAIL {p}: listed more than once")
        seen.add(sym)
        if r.get("label") != "BUY":
            errors.append(f"FAIL {p}: label {r.get('label')} in the buy list")
        if sym in flagged:
            errors.append(f"FAIL {p}: BUY despite a red flag (D20: SUSPECTED and CONFIRMED block buys)")
        if w is None:
            errors.append(f"FAIL {p}: not in the watchlist (universe)")
        else:
            bad = [x for x in TL_HARD_REASONS if x in (w.get("reasons") or [])]
            bad += [str(f) for f in (w.get("flags") or []) if str(f).startswith(
                ("DEMERGER_UNADJUSTED_REVIEW", "ADVERSE_EVENT:", "SURVEILLANCE_SERIES"))]
            if (w.get("triage_inputs") or {}).get("red_flags"):
                bad.append("triage_inputs.red_flags")
            if w.get("decision") == "INSUFFICIENT_DATA" or w.get("missing"):
                bad.append("INSUFFICIENT_DATA / missing inputs")
            # audit 02-1: the list's own gate list (no second copy to forget a code, e.g. UNIVERSE_REMOVED_PENDING_REVIEW)
            bad += [x for x in tl.stock_blocks(sym, w, {}, None) if x not in bad and x != "INSUFFICIENT_DATA"]
            if bad:
                errors.append(f"FAIL {p}: BUY despite a hard-rule gate {bad}")
        if tl.BLOCK_ON_ACTIVE_ALGO_EXIT and sym in exit_sig:
            errors.append(f"FAIL {p}: BUY despite an algo EXIT signal (passed screen) on the stock today")
        if r.get("blocked_by"):
            errors.append(f"FAIL {p}: BUY row with blocked_by {r.get('blocked_by')}")
        src = r.get("sources") if isinstance(r.get("sources"), list) else []
        quant_ok = bool(w) and w.get("decision") == "BUY" and isinstance(w.get("rank"), int) \
            and not isinstance(w.get("rank"), bool) and isinstance(top_n, int) and w["rank"] <= top_n
        if src != ["QUANT"] or not quant_ok:
            errors.append(f"FAIL {p}: a BUY row must be a rank-model row (sources ['QUANT'], a watchlist BUY inside "
                          f"the buy band); got sources {src}, watchlist {'BUY in the band' if quant_ok else 'not'}")
        if w is not None and r.get("rank") != w.get("rank"):
            errors.append(f"FAIL {p}: rank {r.get('rank')} != watchlist rank {w.get('rank')}")
        if r.get("position") != i + 1:
            errors.append(f"FAIL {p}: position {r.get('position')} != {i + 1}")
        rk = r.get("rank")
        key = (rk is None, rk or 0, str(sym))
        if last_key is not None and key < last_key:
            errors.append(f"FAIL {p}: order (by quant rank, then symbol)")
        last_key = key
        news_check(p, r)
        checks_check(p, r, True)
        why = r.get("reasons") if isinstance(r.get("reasons"), list) else []
        if not why or any(not isinstance(x, dict) or not x.get("rule") or not x.get("text") or not x.get("source")
                          or not x.get("asof") for x in why):
            errors.append(f"FAIL {p}: every reason needs rule, text, source and date")
    for i, r in enumerate(watch):
        sym = r.get("symbol")
        p = f"todays_list.watch[{i}] {sym}"
        if sym in seen:
            errors.append(f"FAIL {p}: listed more than once")
        seen.add(sym)
        if r.get("label") != "WATCH" or not r.get("blocked_by"):
            errors.append(f"FAIL {p}: a WATCH row needs label WATCH and its blocking codes")
        codes = r.get("blocked_by") if isinstance(r.get("blocked_by"), list) else []
        if "NEXT_WEEKLY_CHECK" in codes:
            errors.append(f"FAIL {p}: NEXT_WEEKLY_CHECK is no reason any more (D195: the list is made every trading day)")
        w = rows.get(sym)
        if w is not None and tl.series_of(w) and "SURVEILLANCE_SERIES" not in codes:
            errors.append(f"FAIL {p}: the latest bar is in series {tl.series_of(w)}: SURVEILLANCE_SERIES is missing")
        news_check(p, r)
        checks_check(p, r, False)
    # ---- nothing dropped, nothing extra: the candidates are exactly the rank-model rows inside the buy band
    cands = {s for s, w in rows.items() if isinstance(w.get("rank"), int) and not isinstance(w.get("rank"), bool)
             and isinstance(top_n, int) and w["rank"] <= top_n}
    missing = sorted(str(s) for s in cands - seen)
    if missing:
        errors.append(f"FAIL todays_list: {len(missing)} candidate(s) are on neither list ({', '.join(missing[:5])})")
    extra = sorted(str(s) for s in seen - cands)
    if extra:
        errors.append(f"FAIL todays_list: {len(extra)} row(s) are not rank-model candidates (algo signals are research "
                      f"only, Algo Lab): {', '.join(extra[:5])}")
    c = t.get("counts") if isinstance(t.get("counts"), dict) else {}
    if c.get("buy") != len(buy) or c.get("watch") != len(watch):
        errors.append("FAIL todays_list.counts do not match the lists")
    n_off = sum(1 for r in watch if "not_good_enough" in r)
    if c.get("watch_not_good_enough") != n_off:
        errors.append(f"FAIL todays_list.counts.watch_not_good_enough {c.get('watch_not_good_enough')} != {n_off}")
    ur = t.get("unresolved_red_flags")
    if isinstance(ur, dict) and isinstance(doc.get("red_flags_unresolved"), list) \
            and ur.get("shown") != len(doc["red_flags_unresolved"]):
        errors.append("FAIL todays_list.unresolved_red_flags.shown != the red_flags_unresolved list")
    if "watch_price_moved" in c and c.get("watch_price_moved") != sum(
            1 for r in watch if tl.PRICE_MOVED_CODE in (r.get("blocked_by") or [])):
        errors.append("FAIL todays_list.counts.watch_price_moved does not match the WATCH rows")
    errors += _check_expert_called(doc, t, rows, top_n, seen, ns)
    errors += _check_live_guard(t, buy, watch)
    errors += _check_points_against(doc, t, buy, watch, rows)
    errors += _check_new_marks(t, buy, watch)
    errors += _check_case_against(doc, t, buy, watch, rows)
    errors += _check_case_against_fault(t, buy, watch)
    errors += _check_sector_trend(doc, t, buy, watch)
    errors += _check_setup_grade(t, buy, watch)
    errors += _check_order_helpers(doc, t, buy, watch)
    if t.get("list_hash") != tl.recompute_hash(t):
        errors.append("FAIL todays_list.list_hash does not match its content")
    return errors


def _check_expert_called(doc, t, rows, top_n, seen, ns) -> list[str]:
    """NF-3 (G016, D103): todays_list.expert_called (optional) is re-checked from watchlist[] and experts_themes: every
    expert-called stock of the edition outside the rank-model candidates has exactly one WATCH row, never a BUY, never
    a row of buy[] / watch[]; the same gates as the list; every call cited (paper, page label, date)."""
    from decision import todays_list as tl
    errors = []
    ec = t.get("expert_called")
    if ec is None:
        return errors
    if not isinstance(ec, list):
        return ["FAIL todays_list.expert_called must be a list"]
    edition = (ns or {}).get("edition")
    et = doc.get("experts_themes") if isinstance(doc.get("experts_themes"), dict) else {}
    called = {e.get("symbol") for e in et.get("experts") or [] if isinstance(e, dict) and e.get("symbol")
              and edition and e.get("date") == edition}
    want = {s for s in called if not (isinstance((rows.get(s) or {}).get("rank"), int)
                                      and not isinstance(rows[s]["rank"], bool) and isinstance(top_n, int)
                                      and rows[s]["rank"] <= top_n)}
    got = []
    for i, r in enumerate(ec):
        sym = r.get("symbol") if isinstance(r, dict) else None
        p = f"todays_list.expert_called[{i}] {sym}"
        if not isinstance(r, dict):
            errors.append(f"FAIL {p}: not an object")
            continue
        got.append(sym)
        if sym in seen:
            errors.append(f"FAIL {p}: also a row of buy[] / watch[]")
        if sym not in called:
            errors.append(f"FAIL {p}: no expert call of the {edition} edition names it in experts_themes")
        w = rows.get(sym)
        if r.get("label") != "WATCH" or not r.get("blocked_by"):
            errors.append(f"FAIL {p}: label must be WATCH with blocking codes (never BUY outside the buy band)")
        if r.get("in_universe") != (w is not None) or (w is not None and r.get("rank") != w.get("rank")):
            errors.append(f"FAIL {p}: in_universe / rank differ from watchlist[]")
        codes = r.get("blocked_by") if isinstance(r.get("blocked_by"), list) else []
        if w is None and "NOT_IN_UNIVERSE" not in codes:
            errors.append(f"FAIL {p}: NOT_IN_UNIVERSE missing")
        gates = tl.stock_blocks(sym, w, tl.red_flag_levels(doc.get("red_flags") or []), tl.algo_exits(doc))
        miss = [g for g in list(tl.global_blocks(doc)) + gates if g not in codes]
        if miss:
            errors.append(f"FAIL {p}: blocking code(s) {miss} missing")
        if r.get("real_trading_authorized") is not False:
            errors.append(f"FAIL {p}: real_trading_authorized must be false")
        for j, c in enumerate(r.get("calls") or []):
            if not isinstance(c, dict) or not c.get("paper") or c.get("date") != edition or \
                    not _PAGE_LABEL.fullmatch(str(c.get("page_label") or "")):
                errors.append(f"FAIL {p}: call {j} needs paper, page label (p.N / sec.N) and the edition date")
        if not r.get("calls"):
            errors.append(f"FAIL {p}: no call")
    if len(got) != len(set(got)):
        errors.append("FAIL todays_list.expert_called: a symbol is listed twice")
    total = t.get("expert_called_total")
    if total != len(want):
        errors.append(f"FAIL todays_list.expert_called_total {total} != {len(want)} expert-called stock(s) outside the "
                      "rank-model candidates")
    elif len(want) <= tl.LIMITS["experts"] and set(got) != want:
        errors.append(f"FAIL todays_list.expert_called: rows {sorted(set(got) ^ want)[:5]} missing or extra")
    return errors


def _check_filing_match(doc) -> list[str]:
    """NR-2 (G019): the optional news-vs-filings fields on red_flags[] rows with news evidence and on
    stock_news company_news items. filing_match MATCH / RELATED / NONE; MATCH and RELATED name the filing
    (filing_ref {feed, date, link on an NSE host, type}; MATCH = the row's own event type) and carry no reason; NONE
    has filing_ref null and a known reason. A row built from filings / official sources alone carries none (it is
    the official record itself). Evidence only: nothing here relates to the level (D20)."""
    from news import link_filings as lf
    from redflags import filings as rf_filings
    from urllib.parse import urlparse
    errors = []

    def one(x, p, typ):
        if not any(k in x for k in ("filing_match", "filing_ref", "filing_match_reason")):
            return
        m, ref, why = x.get("filing_match"), x.get("filing_ref"), x.get("filing_match_reason")
        if m not in lf.STATES:
            errors.append(f"FAIL {p}: filing_match {m!r} is not one of {list(lf.STATES)}")
            return
        if m == lf.NONE:
            if ref is not None:
                errors.append(f"FAIL {p}: filing_ref must be null when filing_match is NONE")
            if why not in lf.REASONS:
                errors.append(f"FAIL {p}: filing_match_reason {why!r} is not one of {list(lf.REASONS)}")
            return
        if why is not None:
            errors.append(f"FAIL {p}: filing_match_reason only with NONE")
        u = urlparse(str((ref or {}).get("link") or "")) if isinstance(ref, dict) else None
        if (u is None or u.scheme != "https" or (u.hostname or "").lower() not in rf_filings.ALLOWED_HOSTS
                or not _date_ok(ref.get("date")) or not ref.get("feed") or not ref.get("type")):
            errors.append(f"FAIL {p}: filing_ref must name the filing (feed, date, https NSE link, type) for {m}")
        elif m == lf.MATCH and typ is not None and ref.get("type") != typ:
            errors.append(f"FAIL {p}: MATCH with a filing of another type ({ref.get('type')} != {typ})")

    for i, r in enumerate(doc.get("red_flags") or []):
        if not isinstance(r, dict):
            continue
        news = any(isinstance(e, dict) and e.get("source_kind") in ("newspaper", "headline")
                   for e in r.get("evidence") or [])
        if not news and "filing_match" in r:
            errors.append(f"FAIL red_flags[{i}] {r.get('symbol')}: filing_match only on rows with news evidence")
        one(r, f"red_flags[{i}] {r.get('symbol')}", r.get("type"))
    for sym, s in (((doc.get("stock_news") or {}).get("symbols") or {}) if isinstance(doc.get("stock_news"), dict)
                   else {}).items():
        for j, n in enumerate((s or {}).get("company_news") or [] if isinstance(s, dict) else []):
            if isinstance(n, dict):
                if n.get("filing_match") == lf.MATCH:
                    errors.append(f"FAIL stock_news {sym} company_news[{j}]: company news has no red-flag type, "
                                  "so it is never a MATCH")
                one(n, f"stock_news {sym} company_news[{j}]", None)
    return errors


def _date_ok(x) -> bool:
    try:
        return bool(x) and dt.date.fromisoformat(str(x)) is not None and len(str(x)) == 10
    except ValueError:
        return False


_ORDER_KEYS = ("lows_10", "atr14", "store_date", "nse_tick", "order_helper_skipped")
_YM = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def _pos(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x > 0



def _nse_tick_errors(p, nt, asof, tbl, table) -> list[str]:
    """DH-2b (G150) and G245: one nse_tick object re-derived - tick = the tax_constants nse_tick_size band of
    basis_close, basis_date in the month just before for_month and not after the data date, for_month the data date's
    month or the next, the same table as tax_constants (effective_from, resolved_for)."""
    import costs_tax
    errors = []
    if not isinstance(nt, dict) or not _pos(nt.get("tick")) or not _pos(nt.get("basis_close")) \
            or not isinstance(nt.get("source"), str) or not nt["source"].strip() \
            or not isinstance(nt.get("basis_date"), str) or not _DATE.fullmatch(nt["basis_date"]) \
            or not isinstance(nt.get("for_month"), str) or not _YM.fullmatch(nt["for_month"]):
        return [f"FAIL {p}: nse_tick needs tick, basis_close, basis_date, for_month and source"]
    # M3 (lead review): basis = the month just before for_month; for_month = the data date's month or the next
    fm = nt["for_month"]
    prev_m = f"{int(fm[:4]) - (fm[5:7] == '01')}-{(int(fm[5:7]) - 2) % 12 + 1:02d}"
    next_m = (f"{int(asof[:4]) + (asof[5:7] == '12')}-{int(asof[5:7]) % 12 + 1:02d}") if asof else None
    if (asof and nt["basis_date"] > asof) or nt["basis_date"][:7] != prev_m \
            or (asof and fm not in (asof[:7], next_m)):
        errors.append(f"FAIL {p}: nse_tick.basis_date {nt['basis_date']} must be in the month just before "
                      f"for_month {fm} (the data date's month or the next) and not after the data date {asof}")
    if isinstance(tbl, dict) and table is not None:
        # I2 (lead review): the rows and tax_constants must use the SAME table - the one in force on the order day
        if nt.get("effective_from") is not None and nt["effective_from"] != tbl.get("effective_from"):
            errors.append(f"FAIL {p}: nse_tick.effective_from {nt['effective_from']} is not the published "
                          f"tax_constants.values.nse_tick_size entry ({tbl.get('effective_from')})")
        if isinstance(tbl.get("resolved_for"), str) and tbl["resolved_for"][:7] != fm:
            errors.append(f"FAIL {p}: nse_tick.for_month {fm} is not the month the published tick table is "
                          f"resolved for ({tbl['resolved_for']})")
    if table is not None and costs_tax.nse_tick_for(nt["basis_close"], table) != nt["tick"]:
        errors.append(f"FAIL {p}: nse_tick.tick {nt['tick']} is not the NSE band tick of basis_close "
                      f"{nt['basis_close']} (tax_constants.values.nse_tick_size)")
    return errors


def _published_tick_table(doc):
    import costs_tax
    tbl = ((doc.get("tax_constants") or {}).get("values") or {}).get("nse_tick_size")
    table = tbl.get("value") if isinstance(tbl, dict) and tbl.get("expired") is not True else None
    if table is not None and costs_tax.tick_table_errors(table):
        table = None
    return tbl, table

def _check_order_helpers(doc, t, buy, watch) -> list[str]:
    """DH-2b (G149, G150): todays_list.buy[] lows_10 / atr14 / store_date / nse_tick / order_helper_skipped are
    optional; when present they are checked. Only on BUY candidates (a WATCH row moved by the live-price guard keeps
    them). lows_10 = 10 positive numbers, atr14 positive, store_date = data_asof; nse_tick re-derived: tick = the
    tax_constants nse_tick_size band of basis_close (when that table is published), basis_date before the order
    month and not after data_asof; a field is either present or skipped with a reason, never both; rules.order_helpers
    set -> every BUY row carries lows_10 / atr14 / nse_tick or their reasons."""
    import costs_tax
    from decision import todays_list as tl
    errors = []
    asof = doc.get("data_asof")
    moved = [r for r in watch if (r.get("blocked_by") or []) == [tl.PRICE_MOVED_CODE]]
    for r in watch:
        if r not in moved and any(k in r for k in _ORDER_KEYS):
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: order_helper_skipped / lows_10 / atr14 / nse_tick "
                          "fields only on BUY candidates (DH-2b)")
    tbl = ((doc.get("tax_constants") or {}).get("values") or {}).get("nse_tick_size")
    table = tbl.get("value") if isinstance(tbl, dict) and tbl.get("expired") is not True else None
    if table is not None and costs_tax.tick_table_errors(table):
        table = None     # M4 (Q1 audit): a broken published table is its own error (_check_batch3), never the rows'
    rule_on = bool((t.get("rules") or {}).get("order_helpers"))
    for r in list(buy) + moved:
        p = f"todays_list row {r.get('symbol')}"
        sk = r.get("order_helper_skipped")
        if sk is not None and not (isinstance(sk, dict) and sk and all(
                k in tl.ORDER_FIELDS and isinstance(v, str) and v.strip() for k, v in sk.items())):
            errors.append(f"FAIL {p}: order_helper_skipped must map lows_10 / atr14 / nse_tick to a reason")
            sk = {}
        sk = sk or {}
        for f in tl.ORDER_FIELDS:
            if f in r and f in sk:
                errors.append(f"FAIL {p}: {f} is both present and in order_helper_skipped")
            elif rule_on and f not in r and f not in sk:
                errors.append(f"FAIL {p}: no {f} and no reason in order_helper_skipped while rules.order_helpers is set")
        if "lows_10" in r:
            lw = r["lows_10"]
            if not (isinstance(lw, list) and len(lw) == 10 and all(_pos(x) for x in lw)):
                errors.append(f"FAIL {p}: lows_10 must be 10 positive numbers (oldest first)")
        if "atr14" in r and not _pos(r["atr14"]):
            errors.append(f"FAIL {p}: atr14 must be a positive number")
        if ("lows_10" in r or "atr14" in r) and r.get("store_date") != asof:
            errors.append(f"FAIL {p}: store_date {r.get('store_date')} must be the data date {asof}")
        if "nse_tick" in r:
            errors += _nse_tick_errors(p, r["nse_tick"], asof, tbl, table)
    return errors


def check_month_end_block(doc, allowed) -> list[str]:
    """G146 (DH-2b): latest.json month_end_closes (optional) - asof = data_asof, symbols only the rank-model
    candidates (allowed), each c = [[YYYY-MM, close]] with unique, increasing months, at most months_max (60), positive closes,
    the last month not after the data date's, last_partial a boolean, high_5y = [close, date] at least every
    month-end close and dated in the window; size cap latest21.MONTH_END_MAX_BYTES."""
    from decision import latest21
    blk = doc.get("month_end_closes")
    if blk is None:
        return []
    if not isinstance(blk, dict):
        return ["FAIL month_end_closes must be an object"]
    errors = []
    asof = doc.get("data_asof")
    size = latest21.compact_size(blk)
    if size > latest21.MONTH_END_MAX_BYTES:
        errors.append(f"FAIL month_end_closes is {size} bytes, over its size cap {latest21.MONTH_END_MAX_BYTES}")
    if blk.get("asof") != asof:
        errors.append(f"FAIL month_end_closes.asof {blk.get('asof')} != data_asof {asof}")
    mx = blk.get("months_max")
    if mx != latest21.MONTH_END_MONTHS:
        errors.append(f"FAIL month_end_closes.months_max must be {latest21.MONTH_END_MONTHS}")
    syms = blk.get("symbols")
    if not isinstance(syms, dict) or not isinstance(blk.get("skipped"), dict):
        return errors + ["FAIL month_end_closes needs symbols and skipped objects"]
    for sym, s in syms.items():
        p = f"month_end_closes {sym}"
        if sym not in allowed:
            errors.append(f"FAIL {p}: not a rank-model candidate (buy band) - the block is for the BUY rows only")
        c = s.get("c") if isinstance(s, dict) else None
        try:
            months = [str(x[0]) for x in c]
            vals = [x[1] for x in c]
            assert all(len(x) in (2, 3) for x in c)
        except (TypeError, IndexError, AssertionError):
            errors.append(f"FAIL {p}: c must be a list of [YYYY-MM, close, date]")
            continue
        # G216: the date of each month's close (a 2-item row is the pre-SW-3c form, still read by the site)
        for x in c:
            if len(x) == 3 and not (isinstance(x[2], str) and _DATE.fullmatch(x[2]) and x[2][:7] == str(x[0])
                                    and (not asof or x[2] <= asof)):
                errors.append(f"FAIL {p}: {x[0]} close date {x[2]!r} must be a date in that month, not after the data date")
                break
        for key in ("gaps", "early"):
            v = s.get(key)
            if v is None:
                continue
            if not (isinstance(v, list) and all(isinstance(m, str) and _YM.fullmatch(m) for m in v)
                    and v == sorted(set(v)) and (not months or all(months[0] < m < months[-1] for m in v))):
                errors.append(f"FAIL {p}: {key} must be unique increasing YYYY-MM inside the window (not its ends)")
            elif key == "gaps" and set(v) & set(months):
                errors.append(f"FAIL {p}: a month in gaps also has a close")
            elif key == "early" and not set(v) <= set(months):
                errors.append(f"FAIL {p}: every month in early must have a close")
        if not months or len(months) > latest21.MONTH_END_MONTHS or not all(_YM.fullmatch(m) for m in months) \
                or months != sorted(set(months)) or (asof and months[-1] > asof[:7]):
            errors.append(f"FAIL {p}: months must be 1-{latest21.MONTH_END_MONTHS} unique, increasing YYYY-MM, "
                          "not after the data date's month")
        if not all(_pos(x) for x in vals):
            errors.append(f"FAIL {p}: closes must be positive numbers")
            continue
        if not isinstance(s.get("last_partial"), bool):
            errors.append(f"FAIL {p}: last_partial must be true or false")
        ld = s.get("last_date")
        if not isinstance(ld, str) or not _DATE.fullmatch(ld) or (asof and ld > asof) or ld[:7] != months[-1]:
            errors.append(f"FAIL {p}: last_date must be a date in the last month, not after the data date")
        hi = s.get("high_5y")
        if not (isinstance(hi, list) and len(hi) == 2 and _pos(hi[0]) and isinstance(hi[1], str)
                and _DATE.fullmatch(hi[1]) and hi[0] >= max(vals) and months[0] <= hi[1][:7]
                and (not asof or hi[1] <= asof)):
            errors.append(f"FAIL {p}: high_5y must be [close, date] in the window and at least every month-end close")
    return errors


MF_ROLL_STATUS = {"OK", "NO_DATA"}
MF_FALL_STATUS = {"OK", "NO_FALL", "NO_DATA"}
MF_LIST_STATUS = {"OK", "MISSING", "FAILED"}


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_mf_review(doc) -> list[str]:
    """RN-5 (G155 S12, G071 page, G132): latest.json mf_review (optional, display only). Funds only for published
    mf_navs rows with tracks (same tracks); rolling returns: a number only with status OK (min <= median <= max), a
    share in 0..100; falls: at least min_fall_pct deep, peak before trough, recovered null exactly when ongoing, no
    capture without the fund's fall; lists: OK with named members, else no members and a reason; size cap
    sources.mf_tracking.REVIEW_MAX_BYTES. Every message starts 'FAIL mf_review' (the publish gate drops the block)."""
    from decision import latest21
    from research import fund_check
    from sources import mf_tracking
    blk = doc.get("mf_review")
    if blk is None:
        return []
    if not isinstance(blk, dict):
        return ["FAIL mf_review must be an object"]
    errors = []
    size = latest21.compact_size(blk)
    if size > mf_tracking.REVIEW_MAX_BYTES:
        errors.append(f"FAIL mf_review is {size} bytes, over its size cap {mf_tracking.REVIEW_MAX_BYTES}")
    if blk.get("schema") != mf_tracking.REVIEW_SCHEMA:
        errors.append(f"FAIL mf_review schema must be {mf_tracking.REVIEW_SCHEMA}")
    funds = blk.get("funds") if isinstance(blk.get("funds"), dict) else None
    lists = blk.get("index_lists") if isinstance(blk.get("index_lists"), dict) else None
    if funds is None or lists is None or not isinstance(blk.get("core_indices"), list):
        return errors + ["FAIL mf_review needs funds and index_lists objects and a core_indices list"]
    if blk.get("status") not in ("OK", "NOT_COMPUTED"):
        errors.append(f"FAIL mf_review status {blk.get('status')} must be OK or NOT_COMPUTED")
    if blk.get("status") == "NOT_COMPUTED" and (funds or not blk.get("reason")):
        errors.append("FAIL mf_review NOT_COMPUTED must have no funds and a reason")
    if blk.get("status") == "OK" and not funds:
        errors.append("FAIL mf_review OK needs at least one fund")
    tracked = {str(n.get("scheme_code")): n.get("tracks") for n in doc.get("mf_navs") or []
               if isinstance(n, dict) and n.get("tracks")}
    for code, f in funds.items():
        p = f"mf_review funds {code}"
        if code not in tracked or not isinstance(f, dict) or f.get("tracks") != tracked[code]:
            errors.append(f"FAIL {p}: not a published mf_navs row with the same tracks")
            continue
        con = f.get("computed_on")
        if con is not None and not (isinstance(con, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", con)):
            errors.append(f"FAIL {p}: computed_on must be YYYY-MM-DD or null")
        for key, yrs in (("rolling_3y", 3), ("rolling_5y", 5)):
            r = f.get(key)
            if not isinstance(r, dict) or r.get("years") != yrs or r.get("status") not in MF_ROLL_STATUS | {f"NEW_FUND_LT_{yrs}Y"}:
                errors.append(f"FAIL {p} {key}: needs years {yrs} and a known status")
                continue
            vals = [r.get("min_pct"), r.get("median_pct"), r.get("max_pct")]
            if r["status"] != "OK":
                if any(v is not None for v in vals) or r.get("windows") != 0:
                    errors.append(f"FAIL {p} {key}: status {r['status']} must show no number and 0 windows")
            elif not (all(_is_num(v) for v in vals) and vals[0] <= vals[1] <= vals[2]
                      and isinstance(r.get("windows"), int) and r["windows"] > 0):
                errors.append(f"FAIL {p} {key}: OK needs windows > 0 and min <= median <= max")
            sh = r.get("beat_index_share_pct")
            if sh is not None and not (_is_num(sh) and 0 <= sh <= 100):
                errors.append(f"FAIL {p} {key}: beat_index_share_pct must be null or 0..100")
            # lead ruling I1 + review M7: the index line only over the fund's own windows (same dates), numbers ordered
            ix = r.get("index")
            cmp_n = r.get("compared")
            if not isinstance(cmp_n, int) or not isinstance(r.get("windows"), int) or not 0 <= cmp_n <= r["windows"]:
                errors.append(f"FAIL {p} {key}: compared must be an integer from 0 to windows")
            if ix is not None:
                iv = [ix.get("min_pct"), ix.get("median_pct"), ix.get("max_pct")] if isinstance(ix, dict) else []
                if (not isinstance(ix, dict) or r["status"] != "OK" or ix.get("same_windows") is not True
                        or ix.get("windows") != cmp_n or not (len(iv) == 3 and all(_is_num(v) for v in iv)
                                                               and iv[0] <= iv[1] <= iv[2])
                        or not (isinstance(ix.get("first_start"), str) and isinstance(ix.get("last_end"), str)
                                and isinstance(r.get("first_start"), str) and r["first_start"] <= ix["first_start"]
                                and ix["last_end"] <= str(r.get("last_end")))):
                    errors.append(f"FAIL {p} {key}: index line must be the fund's own windows (same_windows, windows "
                                  "= compared, dates inside the fund's, min <= median <= max)")
        fc = f.get("fall_capture")
        if not isinstance(fc, dict) or fc.get("status") not in MF_FALL_STATUS or not isinstance(fc.get("episodes"), list):
            errors.append(f"FAIL {p} fall_capture: needs a known status and an episodes list")
            continue
        if len(fc["episodes"]) > fund_check.MAX_EPISODES or (fc["status"] == "OK") != bool(fc["episodes"]):
            errors.append(f"FAIL {p} fall_capture: OK exactly when there are episodes, at most {fund_check.MAX_EPISODES}")
        depth = fc.get("min_fall_pct") if _is_num(fc.get("min_fall_pct")) else 10
        for j, e in enumerate(fc["episodes"]):
            q = f"{p} fall_capture episode {j}"
            if not isinstance(e, dict):
                errors.append(f"FAIL {q}: must be an object")
                continue
            if not _is_num(e.get("nifty_fall_pct")) or e["nifty_fall_pct"] > -depth + 1e-9:
                errors.append(f"FAIL {q}: Nifty fall must be at least {depth}%")
            if not (isinstance(e.get("peak"), str) and isinstance(e.get("trough"), str) and e["peak"] < e["trough"]):
                errors.append(f"FAIL {q}: peak must come before trough")
            if (e.get("recovered") is None) != (e.get("ongoing") is True):
                errors.append(f"FAIL {q}: recovered must be null exactly when ongoing")
            if e.get("fund_fall_pct") is None and e.get("capture_pct") is not None:
                errors.append(f"FAIL {q}: capture without the fund's fall")
    for name, li in lists.items():
        p = f"mf_review index_lists {name}"
        if not isinstance(li, dict) or li.get("status") not in MF_LIST_STATUS or not isinstance(li.get("members"), list):
            errors.append(f"FAIL {p}: needs a known status and a members list")
            continue
        if li["status"] == "OK":
            if not li["members"] or not all(isinstance(m, dict) and m.get("symbol") for m in li["members"]) \
                    or not li.get("asof") or not li.get("source_url"):
                errors.append(f"FAIL {p}: OK needs named members, asof and source_url")
        elif li["members"] or not li.get("reason"):
            errors.append(f"FAIL {p}: {li['status']} must have no members and a reason")
        if li.get("weights") is not None:
            errors.append(f"FAIL {p}: weights must be null (the constituent lists carry none)")
    return errors


def _check_month_end(doc) -> list[str]:
    """The block is built for the list's BUY rows; a later step (the live-price guard) can move a row to WATCH, so
    the check allows every rank-model candidate (watchlist rank inside the buy band) and nothing else."""
    top_n = (doc.get("model") or {}).get("top_n")
    allowed = {w.get("symbol") for w in doc.get("watchlist") or [] if isinstance(w, dict)
               and isinstance(w.get("rank"), int) and not isinstance(w.get("rank"), bool)
               and isinstance(top_n, int) and w["rank"] <= top_n}
    return check_month_end_block(doc, allowed)



LIVE_QUOTE_TOOLS = ("cm_get_equity_stocks", "cm_get_stock_quote")  # G176: the two NSE cm-market MCP tools


def _check_case_against_fault(t, buy, watch) -> list[str]:
    """G221 (Jay's yes, 17 Dec 2026): todays_list.case_against_fault is optional; when present it names a faulted
    case-against step. CONTEXT_FAILED -> no rules.case_against and no BUY row with case_against lines; ROW_FAILED ->
    at least one symbol, each a row of the list without case_against lines. error is a class name only."""
    f = t.get("case_against_fault")
    if f is None:
        return []
    from decision import todays_list as tl_mod
    p = "FAIL todays_list.case_against_fault"
    if not isinstance(f, dict):
        return [f"{p}: not an object"]
    errors = []
    reason, syms = f.get("reason"), f.get("symbols")
    if reason not in tl_mod.CASE_AGAINST_FAULT_NOTE:
        return [f"{p}: reason {reason!r} not CONTEXT_FAILED / ROW_FAILED"]
    if f.get("note") != tl_mod.CASE_AGAINST_FAULT_NOTE[reason]:
        errors.append(f"{p}: note is not the fixed text for {reason}")
    err = f.get("error")
    if not isinstance(err, str) or not err.isidentifier() or len(err) > 60:
        errors.append(f"{p}: error must be an exception class name only (no message, no path)")
    if not isinstance(syms, list) or not all(isinstance(x, str) for x in syms):
        return errors + [f"{p}: symbols must be a list of symbols"]
    rows = {r.get("symbol"): r for r in buy + watch}
    for sym in syms:
        if sym not in rows:
            errors.append(f"{p}: {sym} is not a row of the list")
        elif "case_against" in rows[sym]:
            errors.append(f"{p}: {sym} has case_against lines but is named as not checked")
    if reason == "CONTEXT_FAILED":
        if (t.get("rules") or {}).get("case_against"):
            errors.append(f"{p}: CONTEXT_FAILED with rules.case_against present")
        if any("case_against" in r for r in buy):
            errors.append(f"{p}: CONTEXT_FAILED but a BUY row has case_against lines")
    elif not syms:
        errors.append(f"{p}: ROW_FAILED names no symbol")
    return errors

def _check_new_marks(t, buy, watch) -> list[str]:
    """BL-2 (D195): previous_list is always there; is_new on every BUY row exactly when its state is OK, worked out again
    from its symbols, on no WATCH row; counts.buy_new = the number of New rows, null when nothing was compared. Every message
    names one of the three keys: a wrong mark is dropped by the publish gate (OPTIONAL_DISPLAY_FIELDS new_mark), the list is
    published."""
    from decision import todays_list as tl
    p = t.get("previous_list")
    if "previous_list" not in t:
        return ["FAIL todays_list.previous_list is missing (D195: every list says what its New marks compare with)"]
    why = tl.previous_list_problem(p, t.get("signal_close"))
    if why:
        return [f"FAIL todays_list.previous_list {why}"]
    errors = []
    known = set(p["symbols"]) if p["state"] == "OK" else None
    for r in buy:
        want = None if known is None else r.get("symbol") not in known
        if r.get("is_new") is not want or ("is_new" in r) != (want is not None):
            errors.append(f"FAIL todays_list.buy {r.get('symbol')}: is_new {r.get('is_new')!r} but previous_list gives {want}")
    for r in watch:
        if "is_new" in r:
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: is_new is for BUY rows only (D195)")
    n = None if known is None else sum(1 for r in buy if r.get("symbol") not in known)
    got = (t.get("counts") or {}).get("buy_new", "missing")
    if got != n or isinstance(got, bool):
        errors.append(f"FAIL todays_list.counts.buy_new {got} but previous_list gives {n}")
    return errors


def _points_against(r, w, sn) -> dict:
    """D196: {code: the number of the point, or None when the file does not carry it} for every one of the six points that
    the raw sections of the file show on one stock: the quality score of its watchlist row, the cited negative items of
    stock_news, its falling-sector tag, and the numbers its grade publishes. A check that was not made shows nothing."""
    from decision import case_against as ca
    from decision import sector_trend as st_
    out = {}
    g = r.get("setup_grade") if isinstance(r.get("setup_grade"), dict) else {}
    ck = {k: v for k, v in (g.get("checks") or {}).items() if isinstance(v, dict)} if isinstance(g.get("checks"), dict) else {}
    if (ck.get("results") or {}).get("state") == "WEAK":
        out["RESULTS_SOON"] = None
    s, v = ck.get("stretch") or {}, ck.get("volatility") or {}
    pct, p95 = _num(s.get("pct")), _num(s.get("p95"))
    if s.get("state") == "WEAK" or (pct is not None and p95 is not None and pct > 0 and pct >= p95):
        out["STRETCHED"] = pct
    atr, cut = _num(v.get("pct")), _num(v.get("cut"))
    if v.get("state") == "WEAK" or (atr is not None and cut is not None and atr >= cut):
        out["HIGH_VOLATILITY"] = atr
    neg = [x for x in ((sn or {}).get(r.get("symbol")) or {}).get("company_news") or []
           if isinstance(x, dict) and x.get("polarity") == "NEGATIVE" and ca._cited(x)]
    if neg:
        out["NEGATIVE_NEWS"] = len(neg)
    tr = r.get("sector_trend") if isinstance(r.get("sector_trend"), dict) else {}
    c, a, pa = (_num(tr.get(k)) for k in ("close", "average", "average_prev"))
    if tr.get("tag") == st_.TAG or tr.get("state") == "FALLING" or (None not in (c, a, pa) and st_.state_of(c, a, pa) == "FALLING"):
        out["SECTOR_AGAINST"] = st_.gap_pct(c, a)
    from scoring import momentum_only
    weak = momentum_only((w or {}).get("components"))
    if weak is not None:
        out["MOMENTUM_ONLY"] = weak
    return out


def _check_points_against(doc, t, buy, watch, rows) -> list[str]:
    """BL-2 (D196, D198): Buy means no "but". The six points are worked out again from the raw sections (_points_against)
    and from the lines on the row: a BUY row with any of them is refused, except a row whose check faulted (named by the
    fault note; all rows when the step itself faulted) - that check could not be made. A "not good enough" row (WATCH,
    not_good_enough) passed every hard rule, carries known codes in the fixed order, exactly its blocked_by, each with
    text, number, source and date, and the numbers of the raw sections. CORE errors on purpose: the wording names no
    optional display field, so the publish gate can never drop something and publish a wrong Buy."""
    from decision import case_against as ca
    from decision import todays_list as tl
    errors = []
    f = t.get("case_against_fault") if isinstance(t.get("case_against_fault"), dict) else {}
    faulted = {r.get("symbol") for r in buy + watch} if f.get("reason") == "CONTEXT_FAILED" else \
        {s for s in f.get("symbols") or [] if isinstance(s, str)}
    sn = doc.get("stock_news") if isinstance(doc.get("stock_news"), dict) else None
    syms = (sn or {}).get("symbols") if isinstance((sn or {}).get("symbols"), dict) else {}
    flags, exits = tl.red_flag_levels(doc.get("red_flags") or []), tl.algo_exits(doc)
    top_n = (doc.get("model") or {}).get("top_n")
    for r in buy:
        sym = r.get("symbol")
        if sym in faulted:
            continue
        found = set(_points_against(r, rows.get(sym), syms))
        found |= {x.get("code") for x in r.get("case_against") or [] if isinstance(x, dict)}
        bad = [c for c in ca.BUY_BLOCKERS if c in found]
        if bad or "not_good_enough" in r:
            errors.append(f"FAIL todays_list.buy {sym}: a Buy with a point against it ({', '.join(bad) or 'not_good_enough'}): "
                          "it is not good enough and belongs under WATCH (D196)")
    for r in watch:
        sym, codes = r.get("symbol"), r.get("blocked_by") if isinstance(r.get("blocked_by"), list) else []
        p = f"todays_list.watch {sym}"
        if "not_good_enough" not in r:
            if set(codes) & set(ca.BUY_BLOCKERS):
                errors.append(f"FAIL {p}: blocked by {codes} without its reasons (not_good_enough, D196)")
            continue
        lines = r["not_good_enough"]
        if not isinstance(lines, list) or not lines or not all(isinstance(x, dict) for x in lines):
            errors.append(f"FAIL {p}: not_good_enough must list the points against the stock (D196)")
            continue
        got = [x.get("code") for x in lines]
        if got != [c for c in ca.BUY_BLOCKERS if c in got] or got != codes:
            errors.append(f"FAIL {p}: not_good_enough {got} must be known points in their fixed order and exactly blocked_by "
                          f"{codes} (D196)")
            continue
        if sym in faulted:
            errors.append(f"FAIL {p}: not good enough, but the fault note says its points could not be checked")
        if not tl._quant_ok(rows.get(sym), top_n) or tl.stock_blocks(sym, rows.get(sym), flags, exits) or t.get("buy_blocked_reasons"):
            errors.append(f"FAIL {p}: not good enough is only for a stock that passes every hard rule (its own codes come first)")
        for x in lines:
            if x.get("check") != ca.CHECK_OF[x["code"]] or not x.get("text") or not x.get("source") or not x.get("asof") \
                    or _num(x.get("number")) is None:
                errors.append(f"FAIL {p}: the point {x['code']} needs its check number, text, number, source and date")
        want = _points_against(r, rows.get(sym), syms)
        more = [c for c in ca.BUY_BLOCKERS if c in want and c not in got]
        if more:
            errors.append(f"FAIL {p}: the raw sections show {more} too, but the row does not list it")
        for x in lines:
            code, num = x["code"], _num(x.get("number"))
            if code == "RESULTS_SOON" and not (isinstance(num, int) and 0 <= num <= ca.SETTINGS["results_sessions"]):
                errors.append(f"FAIL {p}: RESULTS_SOON {num} is not a session count 0-{ca.SETTINGS['results_sessions']}")
            elif code == "MOMENTUM_ONLY" and (code not in want or num != want[code]):
                errors.append(f"FAIL {p}: MOMENTUM_ONLY {num} on a stock whose quality score does not say so")
            elif code == "NEGATIVE_NEWS" and (sn is not None or (t.get("news_status") or {}).get("layer") != "FAILED") \
                    and num != want.get(code):
                errors.append(f"FAIL {p}: NEGATIVE_NEWS {num} but stock_news has {want.get(code) or 0} cited negative item(s)")
            elif want.get(code) is not None and num != want[code]:
                errors.append(f"FAIL {p}: {code} {num} but the file's own number is {want[code]}")
    return errors


def _check_case_against(doc, t, buy, watch, rows) -> list[str]:
    """DH-1 (G145): todays_list.buy[].case_against is optional; when present it is checked. 1 or 2 lines, known codes
    in the fixed check order of case_against.CHECK_OF (DH-3b, 16 Dec 2026: 1 RED_FLAG / EXPERT_SELL, 2 RESULTS_SOON,
    3 STRETCHED, 4 HIGH_VOLATILITY, 5 REGIME_NEAR, 6 NEGATIVE_NEWS, 7 SECTOR_AGAINST, 8 SECTOR_CROWDED, 9 MOMENTUM_ONLY;
    every line's check number must be its code's number), text / number / source / date on each; MARKET_FALL only alone, its number = the row's
    stop_reference (null only when that is null); the numbers that can be re-derived from the raw sections must
    match (REGIME_NEAR = NIFTY 50's % distance to its 200-day EMA within 2%, MOMENTUM_ONLY = scoring.momentum_only,
    SECTOR_CROWDED = BUY rows in the sector); a skipped check is never also a line. Only BUY candidates carry
    it (a WATCH row moved by the live-price guard keeps its lines). rules.case_against present -> every BUY row has
    it. What takes a Buy away is checked apart, as a core rule (_check_points_against, D196)."""
    from decision import case_against as ca
    from decision import todays_list as tl
    errors = []
    moved = [r for r in watch if (r.get("blocked_by") or []) == [tl.PRICE_MOVED_CODE]]
    cands = list(buy) + moved
    if (t.get("rules") or {}).get("case_against"):
        for r in buy:
            if "case_against" not in r:
                errors.append(f"FAIL todays_list.buy {r.get('symbol')}: no case_against while rules.case_against "
                              "is set (G145: every BUY row carries it)")
    for r in watch:                        # a "not good enough" row keeps the names of its missing checks (D198 (3))
        if r not in moved and ("case_against" in r or ("case_against_skipped" in r and "not_good_enough" not in r)):
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: case_against only on BUY candidates (G145)")
    sectors: dict = {}
    for r in buy:                          # the Buys that are left after the live-price guard (last audit 1, LA02-6)
        if r.get("sector"):
            sectors[r["sector"]] = sectors.get(r["sector"], 0) + 1
    reg = doc.get("regime") or {}
    rc, re_ = _num(reg.get("close")), _num(reg.get("ema200"))
    for r in cands:
        if "case_against" not in r:
            continue
        sym, lines = r.get("symbol"), r.get("case_against")
        p = f"todays_list row {sym}: case_against"
        if not isinstance(lines, list) or not 1 <= len(lines) <= 2:
            errors.append(f"FAIL {p} must hold 1 or 2 lines")
            continue
        checks = []
        for x in lines:
            if not isinstance(x, dict) or x.get("code") not in ca.CODES or x.get("check") != ca.CHECK_OF.get(x.get("code")):
                errors.append(f"FAIL {p}: unknown code or check number {x.get('code') if isinstance(x, dict) else x!r}")
                break
            code, num = x["code"], x.get("number")
            if not x.get("text") or not x.get("source") or not x.get("asof"):
                errors.append(f"FAIL {p} {code}: every line needs text, source and date")
            if code == "MARKET_FALL":
                if len(lines) != 1:
                    errors.append(f"FAIL {p}: MARKET_FALL is the fallback line and comes alone")
                if num != _num(r.get("stop_reference")):
                    errors.append(f"FAIL {p}: MARKET_FALL number {num} != stop_reference {r.get('stop_reference')}")
                continue
            if _num(num) is None:
                errors.append(f"FAIL {p} {code}: number missing")
                continue
            checks.append(x["check"])
            if code == "REGIME_NEAR":
                want = round((rc / re_ - 1.0) * 100.0, 2) if rc is not None and re_ else None
                if want is None or num != want or abs(want) > ca.SETTINGS["regime_near_pct"]:
                    errors.append(f"FAIL {p} REGIME_NEAR {num} != the regime's distance {want} (within 2%)")
            elif code == "RESULTS_SOON":
                if not (isinstance(num, int) and 0 <= num <= ca.SETTINGS["results_sessions"]):       # 0 = the day of the close (LA02-4)
                    errors.append(f"FAIL {p} RESULTS_SOON {num} is not a session count 0-"
                                  f"{ca.SETTINGS['results_sessions']} (G173)")
            elif code == "MOMENTUM_ONLY":
                from scoring import momentum_only
                comp = (rows.get(sym) or {}).get("components") or {}
                if num is None or num != momentum_only(comp):
                    errors.append(f"FAIL {p} MOMENTUM_ONLY on a stock with quality score {_num(comp.get('quality_score'))}")
            elif code == "SECTOR_CROWDED":
                n = sectors.get(r.get("sector"), 0)
                if num != n or n < ca.SETTINGS["sector_min_picks"]:
                    errors.append(f"FAIL {p} SECTOR_CROWDED {num} != {n} BUY row(s) in {r.get('sector')}")
            elif code == "SECTOR_AGAINST":
                from decision import sector_trend as st_
                v = r.get("sector_trend") if isinstance(r.get("sector_trend"), dict) else {}
                want = st_.gap_pct(v.get("close"), v.get("average")) if v.get("tag") == st_.TAG else None
                if want is None or num != want:
                    errors.append(f"FAIL {p} SECTOR_AGAINST {num} without a sector_trend tag 'against' whose close "
                                  f"is {want}% from its average (G166)")
        if checks != sorted(checks) or len(set(checks)) != len(checks):
            errors.append(f"FAIL {p}: lines out of the fixed check order {checks}")
        sk = r.get("case_against_skipped") or []
        if not isinstance(sk, list) or any(not isinstance(k, dict) or k.get("code") not in ca.SKIP_CODES or not k.get("reason")
                                           for k in sk):
            errors.append(f"FAIL {p}_skipped: each entry needs a known code and its reason")
        elif {k["code"] for k in sk} & {x.get("code") for x in lines if isinstance(x, dict)}:
            errors.append(f"FAIL {p}: a check is both skipped and shown")
        elif ca.algo_missing(doc) and ca.ALGO_CODE not in {k["code"] for k in sk}:          # audit 1 (P2-3)
            errors.append(f"FAIL {p}_skipped does not name {ca.ALGO_CODE} although the algo engine gave no signals")
    for r in watch:
        sk = r.get("case_against_skipped") if "not_good_enough" in r else None
        if sk is not None and (not isinstance(sk, list) or any(
                not isinstance(k, dict) or k.get("code") not in ca.SKIP_CODES or not k.get("reason")
                or k.get("code") in (r.get("blocked_by") or []) for k in sk)):
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: case_against_skipped needs a known code and its reason, "
                          "and never a point that applied")
    return errors


def _check_sector_trend(doc, t, buy, watch) -> list[str]:
    """DH-3 (G166): todays_list.buy[].sector_trend is optional; when present it is checked: a known state; tag
    'against' exactly when FALLING; INDEX names its index, PROXY names none; a source; SHORT_HISTORY / NO_DATA carry a
    reason and no numbers; UP / FLAT / FALLING carry close, average and the average 20 sessions earlier, dated the
    signal close, and the state is re-derived from those three numbers. Only a stock that passed the hard rules carries it
    (a BUY row, a row moved by the live-price guard, a "not good enough" row of D196)."""
    from decision import sector_trend as st_
    from decision import todays_list as tl
    errors = []
    moved = [r for r in watch if (r.get("blocked_by") or []) == [tl.PRICE_MOVED_CODE]]
    moved += [r for r in watch if "not_good_enough" in r and r not in moved]        # D196: it passed the hard rules too
    for r in watch:
        if r not in moved and "sector_trend" in r:
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: sector_trend only on BUY candidates (G166)")
    asof = t.get("signal_close") or doc.get("data_asof")
    for r in list(buy) + moved:
        if "sector_trend" not in r:
            continue
        v, p = r["sector_trend"], f"todays_list row {r.get('symbol')}: sector_trend"
        if not isinstance(v, dict) or v.get("state") not in st_.STATES:
            errors.append(f"FAIL {p}: unknown state {v.get('state') if isinstance(v, dict) else v!r}")
            continue
        state = v["state"]
        if v.get("tag") != (st_.TAG if state == "FALLING" else None):
            errors.append(f"FAIL {p}: tag {v.get('tag')!r} with state {state} (tag 'against' exactly when FALLING)")
        if v.get("kind") not in ("INDEX", "PROXY") or (v.get("kind") == "INDEX") != bool(v.get("index")):
            errors.append(f"FAIL {p}: kind {v.get('kind')!r} with index {v.get('index')!r} (INDEX names its index, "
                          "PROXY none)")
        if not v.get("source"):
            errors.append(f"FAIL {p}: no source")
        c, a, pa = _num(v.get("close")), _num(v.get("average")), _num(v.get("average_prev"))
        if state in ("SHORT_HISTORY", "NO_DATA"):
            if not v.get("reason"):
                errors.append(f"FAIL {p}: {state} without its reason")
            if any(x is not None for x in (v.get("close"), v.get("average"), v.get("average_prev"))):
                errors.append(f"FAIL {p}: {state} must carry no trend numbers")
            continue
        if None in (c, a, pa):
            errors.append(f"FAIL {p}: {state} needs close, average and average_prev")
            continue
        if v.get("date") != asof:
            errors.append(f"FAIL {p}: dated {v.get('date')}, not the signal close {asof}")
        want = st_.state_of(c, a, pa)        # AR-E19 (Check 2): the engine's own helper, never a second copy
        if want != state:
            errors.append(f"FAIL {p}: state {state} but close {c} / average {a} / 20 sessions earlier {pa} give {want}")
    return errors


def _check_setup_grade(t, buy, watch) -> list[str]:
    """DH-4 (G167): todays_list.buy[].setup_grade is optional; when present it is re-derived from the row itself:
    five checks in the fixed order, each PASS / WEAK / MISSING; (2) sector = the row's own sector_trend state (UP /
    FLAT PASS, FALLING WEAK, SHORT_HISTORY / NO_DATA / no field MISSING); (3) stretch / (4) results / (5) volatility
    WEAK when the row's case_against shows the line, MISSING when case_against_skipped names it (or the row has no
    case against), and - where the published numbers allow - WEAK exactly when stretch pct > 0 and pct >= p95 /
    volatility pct >= cut; (4) not shown and not skipped = PASS (only check 1 comes before it, so it is never hidden
    by the two-line cap); (1) trend WEAK exactly when LONG_DOWNTREND or close <= sma200 (published numbers); the
    weak / missing / incomplete lists match the states; the grade = setup_grade.grade_of (A+ / B / WATCH, INCOMPLETE
    when a check is MISSING for a list-wide outage); a faulted row is INCOMPLETE with fault true and its reason.
    rules.setup_grade present -> every BUY row has it; only BUY candidates carry it (a WATCH row moved by the
    live-price guard keeps it, and since BL-2 a "not good enough" row has it - D198 (7): the paper order of the stock
    carries it; there WEAK is read from its not_good_enough lines, which are never capped). The grade changes nothing else: the label / counts / hash checks above are unchanged
    and a graded row carries no quantity."""
    from decision import setup_grade as sg
    from decision import todays_list as tl
    errors = []
    moved = [r for r in watch if (r.get("blocked_by") or []) == [tl.PRICE_MOVED_CODE]]
    moved += [r for r in watch if "not_good_enough" in r and r not in moved]
    for r in watch:
        if r not in moved and "setup_grade" in r:
            errors.append(f"FAIL todays_list.watch {r.get('symbol')}: setup_grade only on BUY candidates (G167)")
    if (t.get("rules") or {}).get("setup_grade"):
        for r in buy:
            if "setup_grade" not in r:
                errors.append(f"FAIL todays_list.buy {r.get('symbol')}: no setup_grade while rules.setup_grade is set")
    cfg = t.get("setup_grade_config")
    if cfg is not None and (not isinstance(cfg, dict) or not isinstance(cfg.get("halve_b_on_tickets"), bool)
                            or cfg.get("adopt_min_closed_trades_per_grade") != sg.SETTINGS["adopt_min_closed_trades_per_grade"]):
        errors.append("FAIL todays_list.setup_grade_config: halve_b_on_tickets (true / false) and the 60-trade bar "
                      "expected (D85 choice 1)")
    for r in list(buy) + moved:
        if "setup_grade" not in r:
            continue
        g, p = r["setup_grade"], f"todays_list row {r.get('symbol')}: setup_grade"
        if not isinstance(g, dict) or g.get("grade") not in sg.GRADES:
            errors.append(f"FAIL {p}: unknown grade {g.get('grade') if isinstance(g, dict) else g!r}")
            continue
        if any(k in g for k in ("quantity", "qty", "shares")):
            errors.append(f"FAIL {p}: a grade carries no quantity (information only, D85)")
        if g.get("fault"):
            if g["grade"] != "INCOMPLETE" or not g.get("reason"):
                errors.append(f"FAIL {p}: a faulted grade is INCOMPLETE with its reason")
            continue
        ck = g.get("checks")
        if not isinstance(ck, dict) or list(ck) != list(sg.CHECKS):
            errors.append(f"FAIL {p}: the five checks {list(sg.CHECKS)} in their fixed order expected")
            continue
        states = {}
        for k in sg.CHECKS:
            c = ck[k]
            if not isinstance(c, dict) or c.get("state") not in sg.STATES or c.get("check") != sg.CHECK_NO[k]:
                errors.append(f"FAIL {p} {k}: state PASS / WEAK / MISSING and check number {sg.CHECK_NO[k]} expected")
                states = None
                break
            if c["state"] == "MISSING" and not c.get("reason"):
                errors.append(f"FAIL {p} {k}: MISSING without its reason")
            states[k] = c["state"]
        if states is None:
            continue
        # (2) sector: the row's own tag
        want = sg.sector_check(r.get("sector_trend"))["state"]
        if states["sector"] != want:
            errors.append(f"FAIL {p} sector: {states['sector']} but the row's sector_trend gives {want}")
        # (3) (4) (5): the row's own case against
        own = "not_good_enough" if "not_good_enough" in r else "case_against"
        lines = [x.get("code") for x in r.get(own) or [] if isinstance(x, dict)]
        skipped = {x.get("code") for x in r.get("case_against_skipped") or [] if isinstance(x, dict)}
        capped = own == "case_against" and len(lines) >= 2
        for k in ("stretch", "results", "volatility"):
            code, st = sg.CA_CODE[k], states[k]
            if own not in r:
                ok = st == "MISSING"
            elif code in lines:
                ok = st == "WEAK"
            elif code in skipped:
                ok = st == "MISSING"
            elif k == "results" or not capped:
                ok = st == "PASS"
            else:
                ok = st in ("PASS", "WEAK")
            if not ok:
                errors.append(f"FAIL {p} {k}: {st} does not match the row's case against ({code})")
        for k, key_a, key_b in (("stretch", "pct", "p95"), ("volatility", "pct", "cut")):
            c = ck[k]
            a, b = _num(c.get(key_a)), _num(c.get(key_b))
            if states[k] != "MISSING" and a is not None and b is not None:
                weak = (a > 0 and a >= b) if k == "stretch" else a >= b
                if weak != (states[k] == "WEAK"):
                    errors.append(f"FAIL {p} {k}: {states[k]} but {key_a} {a} / {key_b} {b} give "
                                  f"{'WEAK' if weak else 'PASS'}")
        tr = ck["trend"]
        if states["trend"] != "MISSING":
            want = sg.trend_check({"state": tr.get("trend_state"), "close": tr.get("close"), "sma200": tr.get("sma200")})
            if want["state"] != states["trend"]:
                errors.append(f"FAIL {p} trend: {states['trend']} but {tr.get('trend_state')} / close {tr.get('close')} "
                              f"/ 200-day average {tr.get('sma200')} give {want['state']}")
        weak = [k for k in sg.CHECKS if states[k] == "WEAK"]
        missing = [k for k in sg.CHECKS if states[k] == "MISSING"]
        inc = [k for k in missing if ck[k].get("outage")]
        if g.get("weak") != weak or g.get("missing") != missing or g.get("incomplete") != inc:
            errors.append(f"FAIL {p}: weak / missing / incomplete lists do not match the checks")
        if g["grade"] != sg.grade_of(states, inc):
            errors.append(f"FAIL {p}: grade {g['grade']} but the checks give {sg.grade_of(states, inc)}")
    return errors


def _check_live_guard(t, buy, watch) -> list[str]:
    """Batch B3 (L.2): the live-price guard is re-derived from the quote numbers it stored (todays_list.guard_eval):
    a FAIL quote = the row is WATCH with PRICE_MOVED_TOO_FAR, the code never appears without one; quotes only from a
    morning run published in market hours; thresholds labelled judgement."""
    from decision import todays_list as tl
    errors = []
    lg = t.get("live_guard")
    moved_rows = {r.get("symbol") for r in watch if tl.PRICE_MOVED_CODE in (r.get("blocked_by") or [])}
    if any(tl.PRICE_MOVED_CODE in (r.get("blocked_by") or []) for r in buy):
        errors.append("FAIL todays_list: a BUY row carries PRICE_MOVED_TOO_FAR")
    if not isinstance(lg, dict):
        if moved_rows:
            errors.append(f"FAIL todays_list: PRICE_MOVED_TOO_FAR on {sorted(moved_rows)} without a live_guard block")
        return errors
    if t.get("built_by_mode") != "morning":
        errors.append(f"FAIL todays_list.live_guard from a {t.get('built_by_mode')} run (morning run only)")
    cfg = lg.get("config") if isinstance(lg.get("config"), dict) else {}
    if cfg.get("basis") != "judgement" or any(_num(cfg.get(k)) is None for k in (
            "up_move_pct", "down_move_pct", "near_upper_band_pct", "max_quote_age_s")):
        errors.append("FAIL todays_list.live_guard.config needs basis 'judgement' and its four numbers")
    if lg.get("status") not in tl.LIVE_GUARD_STATUS:
        errors.append(f"FAIL todays_list.live_guard.status {lg.get('status')!r}")
    quotes = lg.get("quotes") if isinstance(lg.get("quotes"), dict) else {}
    if quotes and not tl.prices_checkable(t, lg.get("checked_ist")):
        errors.append(f"FAIL todays_list.live_guard: live quotes on a list published {t.get('valid_reason')} "
                      f"and checked {lg.get('checked_ist')} (the guard runs only in market hours)")
    rows = {r.get("symbol"): r for r in buy + watch}
    states = []
    for sym, q in quotes.items():
        p = f"todays_list.live_guard.quotes {sym}"
        if not isinstance(q, dict):
            errors.append(f"FAIL {p}: not an object")
            continue
        r = rows.get(sym)
        if r is None:
            errors.append(f"FAIL {p}: not a row of the list")
            continue
        if "tool" in q and q.get("tool") not in LIVE_QUOTE_TOOLS:
            errors.append(f"FAIL {p}: tool {q.get('tool')!r} is not one of {list(LIVE_QUOTE_TOOLS)} (G176)")
        if "signal_close" in q and _num(q.get("signal_close")) != _num(r.get("close")):
            errors.append(f"FAIL {p}: signal_close {q.get('signal_close')} is not the row's close {r.get('close')}")
        # audit 02-4: the row's own close, whatever the record says (a record without it is from before 22 Dec 2026)
        errors += _kept_time_errors(p, q, lg.get("checked_ist"))
        ev = tl.guard_eval({**q, "signal_close": _num(r.get("close"))}, cfg, q.get("checked_ist") or lg.get("checked_ist"))
        if (q.get("state"), q.get("why"), q.get("move_pct")) != (ev["state"], ev["why"], ev["move_pct"]):
            errors.append(f"FAIL {p}: state {q.get('state')} / move {q.get('move_pct')} differ from the rule on its "
                          f"numbers ({ev['state']} / {ev['move_pct']})")
        if str(q.get("prev_close_source") or "").startswith("signal close") and _num(q.get("prev_close")) != _num(r.get("close")):
            errors.append(f"FAIL {p}: prev_close {q.get('prev_close')} is not the row's signal close {r.get('close')}")
        states.append(ev["state"])
        if ev["state"] == "FAIL" and sym not in moved_rows:
            errors.append(f"FAIL {p}: moved too far ({ev['why']}) but the row is not WATCH PRICE_MOVED_TOO_FAR")
        if ev["state"] != "FAIL" and sym in moved_rows:
            errors.append(f"FAIL {p}: PRICE_MOVED_TOO_FAR without a FAIL quote")
    for sym in moved_rows - set(quotes):
        errors.append(f"FAIL todays_list.watch {sym}: PRICE_MOVED_TOO_FAR without a quote")
    unchecked_buy = [r.get("symbol") for r in buy if r.get("symbol") not in quotes]
    if quotes and unchecked_buy:
        errors.append(f"FAIL todays_list.live_guard: BUY row(s) {unchecked_buy[:5]} without a quote record")
    if quotes and lg.get("status") != tl.guard_status(states):
        errors.append(f"FAIL todays_list.live_guard.status {lg.get('status')} != {tl.guard_status(states)} from its quotes")
    if sorted(lg.get("moved") or []) != sorted(moved_rows):
        errors.append("FAIL todays_list.live_guard.moved does not match the PRICE_MOVED_TOO_FAR rows")
    return errors


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_GROUPED_SHA = re.compile(r"(?:[0-9a-f]{4}-){15}[0-9a-f]{4}")


def check_store_verify(doc) -> list[str]:
    """G272 (AR-O30): a STORE_NOT_VERIFIED amber note and the no-new-buys reason STORE_NOT_VERIFIED come together (the
    site shows the note's plain reason beside the blocked buys); STORE_FALLBACK_PREV never blocks buys by itself."""
    fr = doc.get("freshness") or {}
    codes = {n.get("code") for n in fr.get("notes") or [] if isinstance(n, dict)}
    reasons = fr.get("no_new_buys_reasons") or []
    errors = []
    if "STORE_NOT_VERIFIED" in codes and not (fr.get("no_new_buys") is True and "STORE_NOT_VERIFIED" in reasons):
        errors.append("FAIL freshness.notes STORE_NOT_VERIFIED without no_new_buys reason STORE_NOT_VERIFIED (G272: "
                      "no verified market-data store - no new buys)")
    if "STORE_NOT_VERIFIED" in reasons and "STORE_NOT_VERIFIED" not in codes:
        errors.append("FAIL no_new_buys reason STORE_NOT_VERIFIED without its freshness.notes line (G272: the site "
                      "would not show why)")
    return errors


def _check_batch3(doc) -> list[str]:
    """Audit batch 3 (9 Dec 2026) cross-checks of the additive fields:
      * tax_constants.values.<key>: valid_until (or review_by, batch O) and expired come together, and expired says
        exactly whether resolved_for is after the earlier of them (CODE-15: an out-of-date rate must never look
        current);
      * freshness.notes: a code may appear once; a HOLIDAY_LIST_MISSING_<year> note must match the holiday
        calendar's own reason (CODE-11);
      * pipeline_status.sources.paper_ledger.head_sha: the hash in groups of 4, and events a whole number, when
        the ledger is ok and not empty (CODE-08);
      * performance.benchmark.stale must agree with sessions_behind (more than 7 = stale; DATA-11)."""
    errors = []
    tc = doc.get("tax_constants") or {}
    day = tc.get("resolved_for")
    for key, v in (tc.get("values") or {}).items():
        if not isinstance(v, dict):
            continue
        # batch O (O.4): review_by (a judgement date) counts like valid_until; the earlier of the two decides
        ends = [v[k] for k in ("valid_until", "review_by") if k in v]
        has_until, has_exp = bool(ends), "expired" in v
        if has_until != has_exp:
            errors.append(f"FAIL tax_constants.values.{key}: valid_until / review_by and expired must come together")
        elif has_until and isinstance(v.get("resolved_for", day), str) and all(isinstance(x, str) for x in ends) \
                and v["expired"] is not (v.get("resolved_for", day) > min(ends)):
            kday = v.get("resolved_for", day)        # DH-2b (I2): nse_tick_size is resolved on the order day
            errors.append(f"FAIL tax_constants.values.{key}: expired is {v['expired']} but valid_until/review_by "
                          f"{min(ends)} vs resolved_for {kday} says {kday > min(ends)}")
    # M4 (Q1 audit, 17 Dec 2026): the published NSE tick band table is checked by itself (also with no BUY row
    # carrying an nse_tick); the message names tax_constants.values.nse_tick_size first, so the publish gate
    # (run_daily.publish_gate, AR-E19) drops only the table.
    nts = (tc.get("values") or {}).get("nse_tick_size") if isinstance(tc.get("values"), dict) else None
    if isinstance(nts, dict):
        import costs_tax
        terr = costs_tax.tick_table_errors(nts.get("value"))
        if terr:
            errors.append("FAIL tax_constants.values.nse_tick_size: the published band table is not usable: "
                          + "; ".join(terr))
    fr = doc.get("freshness") or {}
    src = (doc.get("pipeline_status") or {}).get("sources") or {}
    codes = [n.get("code") for n in fr.get("notes") or [] if isinstance(n, dict)]
    for c in sorted({c for c in codes if codes.count(c) > 1}, key=str):
        errors.append(f"FAIL freshness.notes: code {c} appears more than once")
    hol_reason = (src.get("nse_holiday_calendar") or {}).get("reason")
    for c in codes:
        if isinstance(c, str) and c.startswith("HOLIDAY_LIST_MISSING_") and c != hol_reason:
            errors.append(f"FAIL freshness.notes {c} without the same reason in pipeline_status.sources."
                          "nse_holiday_calendar")
    if isinstance(hol_reason, str) and hol_reason.startswith("HOLIDAY_LIST_MISSING_") and hol_reason not in codes:
        errors.append(f"FAIL nse_holiday_calendar reason {hol_reason} is not in freshness.notes (the site would not show it)")
    led = src.get("paper_ledger") or {}
    if led.get("status") == "ok" and "head_sha" in led:
        ev = led.get("events")
        if isinstance(ev, bool) or not isinstance(ev, int) or ev < 0:
            errors.append("FAIL pipeline_status.sources.paper_ledger.events must be a whole number")
        elif ev > 0 and not (isinstance(led["head_sha"], str) and _GROUPED_SHA.fullmatch(led["head_sha"])):
            errors.append("FAIL pipeline_status.sources.paper_ledger.head_sha must be the head hash in groups of 4")
        elif ev == 0 and led["head_sha"] is not None:
            errors.append("FAIL pipeline_status.sources.paper_ledger.head_sha must be null for an empty ledger")
    b = (doc.get("performance") or {}).get("benchmark") if isinstance(doc.get("performance"), dict) else None
    if isinstance(b, dict) and isinstance(b.get("sessions_behind"), int) and not isinstance(b.get("sessions_behind"), bool) \
            and b.get("stale") is not (b["sessions_behind"] > 7):
        errors.append(f"FAIL performance.benchmark: stale is {b.get('stale')} with sessions_behind {b['sessions_behind']} (limit 7)")
    return errors


def _check_valid_from(doc) -> list[str]:
    """actions_valid_from (additive 2.1; Step 4A with the timing of 9 Dec 2026). The reason must match the finish time:
    PRE_OPEN before the planned session's 09:15 open, MARKET_HOURS 09:15-15:30 of it (valid today at live prices,
    with the 'prices have moved' note), AFTER_CLOSE after its 15:30 close (valid from the next open after the run).
    The actions never point at a session whose trading day had ended, and paper orders never fill at an open that
    had passed when they were recorded (S9)."""
    v = doc.get("actions_valid_from")
    if v is None:
        return []
    import datetime as dt
    errors = []
    try:
        session = dt.date.fromisoformat(v["session_date"])
        planned = dt.date.fromisoformat(v["planned_session"])
        finished = dt.datetime.fromisoformat(v["run_finished_ist"])
        open_at = dt.datetime.fromisoformat(v["open_ist"])
        if finished.tzinfo is None or open_at.tzinfo is None:
            raise ValueError("times need an offset")
    except (KeyError, TypeError, ValueError) as e:
        return [f"FAIL actions_valid_from unreadable ({type(e).__name__}: {e})"]
    ist = open_at.tzinfo
    p_open = dt.datetime.combine(planned, dt.time(9, 15), ist)
    p_close = dt.datetime.combine(planned, dt.time(15, 30), ist)
    s_close = dt.datetime.combine(session, dt.time(15, 30), ist)
    reason = v.get("reason")
    if open_at.date() != session:
        errors.append("FAIL actions_valid_from.open_ist is not on session_date")
    if session.weekday() >= 5:
        errors.append(f"FAIL actions_valid_from.session_date {session} is a weekend")
    if finished > s_close:
        errors.append(f"FAIL actions_valid_from: run finished {finished}, after the close of session_date {session}")
    if reason == "PRE_OPEN" and not (session == planned and finished < p_open):
        errors.append("FAIL actions_valid_from PRE_OPEN needs session_date = planned_session and a finish before its 09:15 open")
    if reason == "MARKET_HOURS":
        if not (session == planned and p_open <= finished <= p_close):
            errors.append("FAIL actions_valid_from MARKET_HOURS needs session_date = planned_session and a finish "
                          "between its 09:15 open and 15:30 close")
        note = str(v.get("note") or "")
        if "prices have moved since - check the live price before ordering" not in note or \
                f"close of {v.get('signal_close')}" not in note:
            errors.append("FAIL actions_valid_from MARKET_HOURS note must name the signal close and say prices have moved")
    if reason == "AFTER_CLOSE" and not (finished > p_close and session > planned and finished < open_at):
        errors.append("FAIL actions_valid_from AFTER_CLOSE needs a finish after the planned 15:30 close and "
                      "session_date = the next open after the run")
    sig = v.get("signal_close")
    from decision import calendar as cal
    if _date_ok(sig) and planned != cal.next_session(sig, cal.load_holidays()):                        # LA03-8
        errors.append(f"FAIL actions_valid_from.planned_session {planned} is not the session after the signal close {sig}")
    if sig is not None and sig != doc.get("data_asof"):
        errors.append(f"FAIL actions_valid_from.signal_close {sig} != data_asof {doc.get('data_asof')}")
    pos = v.get("paper_orders_session")
    if pos is not None:
        try:
            pos_d = dt.date.fromisoformat(pos)
        except (TypeError, ValueError):
            pos_d = None
        if pos_d is None or pos_d.weekday() >= 5 or pos_d < planned or \
                dt.datetime.combine(pos_d, dt.time(9, 15), ist) <= finished:
            errors.append(f"FAIL actions_valid_from.paper_orders_session {pos!r} must be a weekday open after the run "
                          "finished and not before planned_session (S9: a paper order is never back-dated)")
    for i, a in enumerate(doc.get("actions") or []):
        m = _DATE.search(str(a.get("execute_at") or ""))
        if m and m.group(0) < v["session_date"]:
            errors.append(f"FAIL actions[{i}] {a.get('symbol')} execute_at {a.get('execute_at')!r} names an open before "
                          f"actions_valid_from.session_date {v['session_date']}")
    return errors


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    require = None
    if argv and argv[0] in ("--price-history", "--part2"):
        # G082 part (2), G400: validate_latest_json.py --price-history | --part2 FILE [--latest LATEST]
        if len(argv) not in (2, 4) or (len(argv) == 4 and argv[2] != "--latest"):
            print("usage: validate_latest_json.py --price-history price_history.json | --part2 latest_part2.json [--latest latest.json]")
            return 2
        with open(argv[1], encoding="utf-8") as fh:
            ph = json.load(fh)
        latest = None
        if len(argv) == 4:
            with open(argv[3], encoding="utf-8") as fh:
                latest = json.load(fh)
        errors = (validate_price_history if argv[0] == "--price-history" else validate_part2)(ph, latest)
        if errors:
            print("\n".join(errors))
            print(f"RESULT FAIL {len(errors)} problem(s) in {argv[1]}")
            return 1
        if argv[0] == "--part2":
            b = ph.get("peak_staircase") or {}
            print(f"PASS {argv[1]}: highest closes of {len(b.get('symbols') or {})} symbols, data_asof {ph.get('data_asof')}")
            return 0
        h = ph.get("price_history") or {}
        print(f"PASS {argv[1]}: {len(h.get('closes') or {})} symbols x {len(h.get('dates') or [])} sessions, "
              f"data_asof {ph.get('data_asof')}")
        return 0
    strict_size = False
    if "--strict-size" in argv:
        strict_size = True
        argv = [a for a in argv if a != "--strict-size"]
    if len(argv) == 3 and argv[0] == "--require":
        require, argv = argv[1], argv[2:]
    if len(argv) != 1:
        print("usage: validate_latest_json.py [--require 2.1] [--strict-size] latest.json")
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        doc = json.load(fh)
    errors = validate(doc, require_version=require)
    # OH-4 A size budget. The daily run ends with this CLI and its "Validate again before commit" step, so a FAIL here
    # would stop Jay's list over a size problem: without --strict-size even an over-ceiling file is only a loud
    # WARNING (exit 0). CI and tests that want the hard rule pass --strict-size.
    level, msg = size_status(Path(argv[0]).stat().st_size)
    if level == "FAIL" and strict_size:
        errors.append("FAIL " + msg)
    elif level == "FAIL":
        print(f"WARNING {msg}: OVER THE HARD CEILING - the list is still published (a size problem never stops it); "
              f"cut the biggest section (OH-4, plan/Plan.md) before the site gets slow")
    elif level == "WARN":
        print(f"WARNING {msg}")
    if errors:
        print("\n".join(errors))
        print(f"RESULT FAIL {len(errors)} problem(s) in {argv[0]}")
        return 1
    extra = (f", schema 2.1: {len(doc['actions'])} actions, {len(doc['red_flags'])} red flags, contract OK"
             if doc.get("schema_version") == "2.1" else "")
    t = doc.get("todays_list")
    if doc.get("schema_version") == "2.1":
        extra += (f", todays_list {t['status']}: {len(t['buy'])} BUY, {len(t['watch'])} WATCH, news "
                  f"{t['news_status']['overall']}" if isinstance(t, dict) else ", todays_list not in this file")
    print(f"PASS {argv[0]}: {len(doc['watchlist'])} watchlist, {len(doc['mf_navs'])} MF NAVs, "
          f"{len(doc['news'])} news clusters, regime {doc['regime']['state']}{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
