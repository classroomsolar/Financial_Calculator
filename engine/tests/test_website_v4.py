"""Static checks for website v4 (Step 2C). Stdlib only, offline, runs in CI with pytest.

What they prove (PROJECT_MASTER section 7, Step 2C "done when"):
* every data-term used in the HTML/JS has a glossary entry; the glossary has 60+ complete terms
* every HTML page has a strict Content-Security-Policy; vercel.json sends the same policy
* no http(s) URL to any outside host in the site's HTML/JS/CSS; no inline script or style
* browser storage: exactly the two things of D194, in one block of app.js; private files are never fetched (FileReader only)
* the SAMPLE label is on every page and in the SAMPLE data file
* the 2.1 data contract is JSON-Schema shaped, keeps every 2.0 key, has no private keys, and the
  SAMPLE file conforms to it and passes the existing 2.0 + privacy validator
* tax constants in the SAMPLE file are an exact copy of engine/config/costs_tax.json
* shared vectors: TV1-TV10 present; tax term, trade cost, harvest value, goal and the after-cost
  check agree with engine/costs_tax.py (AD4: Python is the source of truth)
* review fixes (PR #8): red-flag levels (only CONFIRMED sells), split/bonus cost basis and the
  unrounded stop test are re-checked by an independent Python calculation; contract C1-C3,
  optional performance, the engine mapping and vercel.json's main-only deploy rule
The browser half (390/1440 px overflow, console errors, network, JS vectors, rendered numbers) is
website/tests/playwright_check.py; since the audit of 9 Dec 2026 (WEB-04) CI job "website" runs it and the node
tests whenever website/ or the 2.1 writer changes.

Batch 2 of that audit (WEB-01, 02, 05, 07 to 15, 17 to 21) adds vector groups to website/data/test_vectors.json;
the tests at the end of this file re-check each of them with an independent Python calculation.
"""
from __future__ import annotations

import importlib.util
import copy
import json
import math
import re
from fractions import Fraction
from pathlib import Path

import costs_tax
import scoring
import validate_latest_json as vlj

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "website"
DATA = SITE / "data"
HTML_FILES = sorted(p for p in SITE.rglob("*.html") if "tests" not in p.parts)
JS_FILES = sorted((SITE / "assets").glob("*.js"))
CSS_FILES = sorted((SITE / "assets").glob("*.css"))
SAMPLE_LABEL = "SAMPLE DATA - not real"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _sample_module():
    spec = importlib.util.spec_from_file_location("make_sample_data", SITE / "tests" / "make_sample_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GLOSSARY = _load("glossary.json")["terms"]


# ---------------- glossary and data-term coverage ----------------
CSS_WORDS = {"num", "wrap", "wide", "pos", "neg"}


def _used_terms() -> set[str]:
    keys = set()
    for p in HTML_FILES + JS_FILES:
        text = p.read_text(encoding="utf-8")
        keys |= set(re.findall(r'data-term="([a-z0-9_]+)"', text))
        keys |= set(re.findall(r"\btm\('([a-z0-9_]+)'\)", text))
        # literal term maps in app.js: var ACTION_TERM = { SELL: 'action_sell', ... };
        for block in re.findall(r"var [A-Z_]+_TERM = \{([^}]*)\}", text):
            keys |= set(re.findall(r":\s*'([a-z0-9_]+)'", block))
        # table headers: ['Label', 'term'] / ['Label', 'term', 'num'] and kpi('Label', 'term', ...)
        keys |= set(re.findall(r"\['[A-Z][^'\]]*', '([a-z0-9_]+)'(?:, '[a-z ]+')?\]", text))
        keys |= set(re.findall(r"\bkpi\('[^']*', '([a-z0-9_]+)'", text))
        keys |= {k for k in re.findall(r"\btd\([^;]*?, '([a-z0-9_]+)'(?:, '[^']*')?\)", text) if k not in CSS_WORDS}
    return keys


def test_glossary_has_60_plus_complete_terms():
    assert len(GLOSSARY) >= 60
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for k, t in GLOSSARY.items():
        assert re.fullmatch(r"[a-z0-9_]+", k), k
        for f in ("title", "category", "plain", "definition", "example", "why", "learn"):
            assert isinstance(t.get(f), str) and t[f].strip(), f"{k}.{f} missing"
        assert "formula" in t and (t["formula"] is None or t["formula"].strip()), k
        assert t["example"].startswith("Illustration"), f"{k}: example must be marked as an illustration"
        assert f'id="{t["learn"]}"' in html, f"{k}: learn link {t['learn']} has no Learn module"


def test_every_data_term_has_a_glossary_entry():
    used = _used_terms()
    assert len(used) >= 60, "term scan found too few keys - regex broken?"
    missing = sorted(k for k in used if k not in GLOSSARY)
    assert not missing, f"data-term without glossary entry: {missing}"


def test_glossary_never_types_a_tax_rate():
    # Tax/STT/cess values come from latest.json tax_constants through {tax:...} placeholders.
    bad = re.compile(r"(\b(cess|STCG|LTCG|STT)\b[^.]{0,20}\b\d+(\.\d+)?\s?%)|(\b\d+(\.\d+)?\s?%\s*(cess|STCG|LTCG|STT)\b)", re.I)
    for k, t in GLOSSARY.items():
        for f in ("plain", "definition", "formula", "example", "why", "india"):
            s = t.get(f) or ""
            assert not bad.search(s), f"{k}.{f} types a tax rate: {s}"
    placeholders = set()
    for t in GLOSSARY.values():
        for s in t.values():
            placeholders |= set(re.findall(r"\{tax:([a-z0-9_]+)\}", s or ""))
    contract_keys = set(_load("contract_latest_2_1.json")["properties"]["tax_constants"]["properties"]["values"]["properties"])
    assert placeholders and placeholders <= contract_keys, placeholders - contract_keys


# ---------------- CSP, outside hosts, inline code, storage ----------------
CSP_RX = re.compile(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"')


def test_every_html_page_has_a_strict_csp():
    assert HTML_FILES, "no HTML pages found"
    for p in HTML_FILES:
        m = CSP_RX.search(p.read_text(encoding="utf-8"))
        assert m, f"{p.name}: no CSP meta tag"
        d = dict((part.strip().split(" ", 1) + [""])[:2] for part in m.group(1).split(";") if part.strip())
        assert d.get("default-src") == "'none'"
        assert d.get("script-src") == "'self'" and d.get("connect-src") == "'self'" and d.get("style-src") == "'self'"
        assert "unsafe" not in m.group(1) and "http" not in m.group(1)
        assert '<meta name="referrer" content="no-referrer">' in p.read_text(encoding="utf-8")


def test_vercel_headers_send_the_same_csp():
    v = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))
    meta = CSP_RX.search((SITE / "index.html").read_text(encoding="utf-8")).group(1)
    allpaths = [h for h in v["headers"] if h["source"] == "/(.*)"]
    assert allpaths, "vercel.json needs a header rule for every path"
    hdr = {x["key"]: x["value"] for x in allpaths[0]["headers"]}
    assert hdr["Content-Security-Policy"].startswith(meta)
    assert "frame-ancestors 'none'" in hdr["Content-Security-Policy"]
    assert hdr.get("Referrer-Policy") == "no-referrer" and hdr.get("X-Content-Type-Options") == "nosniff"


# DH-2 (G146): the one outside address allowed in the scripts - NSE's own quote page, built only by
# WealthCore.nseQuoteUrl and used only as a link Jay opens himself (rel="noopener noreferrer"); never fetched.
NSE_QUOTE_LINK = "https://www.nseindia.com/get-quotes/equity?symbol="
# D261 (6): the one in the page - GDELT allows every use of its headlines to whoever names it with this link; never fetched either.
GDELT_LINK = '<a href="https://www.gdeltproject.org/" rel="noopener noreferrer" target="_blank">'


def test_no_urls_to_outside_hosts_and_no_inline_code():
    for p in HTML_FILES + JS_FILES + CSS_FILES:
        text = p.read_text(encoding="utf-8")
        if p.name == "wealth_core.js":
            assert text.count(NSE_QUOTE_LINK) == 1 and "function nseQuoteUrl(" in text
            text = text.replace("'" + NSE_QUOTE_LINK + "'", "''")
        if p.name == "index.html":
            assert text.count(GDELT_LINK) == 1
            text = text.replace(GDELT_LINK, "")
        urls = re.findall(r"(?:https?:)?//[a-z0-9.-]+\.[a-z]{2,}", text, re.I)
        assert not urls, f"{p.name}: outside URL(s) {urls[:3]}"
        assert "@import" not in text and "url(http" not in text
    for p in HTML_FILES:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text), f"{p.name}: inline <script>"
        assert "<style" not in text and not re.search(r"\sstyle=", text), f"{p.name}: inline style"
        assert not re.search(r"\son[a-z]+=", text), f"{p.name}: inline event handler"
    for p in JS_FILES:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r'style="', text), f"{p.name}: inline style attribute in generated HTML"
        assert "eval(" not in text and "new Function" not in text


def test_nse_quote_link_is_a_link_never_a_request():
    """DH-2 (G146): the NSE quote page is only ever an <a href> Jay opens (rel="noopener noreferrer", new tab); every
    fetch in the site stays a same-origin data/ path."""
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    links = re.findall(r"<a href=\"' \+ esc\(([^']*?)\) \+ '\" rel=\"noopener noreferrer\" target=\"_blank\"' \+ tm\('nse_quote_link'\)", app)
    assert links == ["url", "W.nseQuoteUrl(w.symbol)"], links           # Today BUY rows, Stock detail
    assert app.count("tm('nse_quote_link')") == 2
    for p in JS_FILES:
        text = p.read_text(encoding="utf-8")
        for arg in re.findall(r"\bfetch\(([^,)]*)", text):
            assert arg.strip() in ("u", "'data/glossary.json'"), f"{p.name}: fetch({arg})"
    assert re.findall(r"getJson\('([^']*)'|getText\('([^']*)'", app) and all(
        (a or b).startswith("data/") for a, b in re.findall(r"getJson\('([^']*)'|getText\('([^']*)'", app))


# D194 (UI-2) changed the rule "no browser storage" to: exactly two things, only localStorage, only in the one MEMORY block of
# app.js. The check is one function, so the three tests that hold the rule (here, test_batch_i_own_money.py and
# test_audit_b5_todays_list.py) cannot drift apart.
KEPT_ENTRIES = {"file": "marketmind.holdings", "money": "marketmind.money"}
STORAGE_WORDS = re.compile(r"\b(?:localStorage|sessionStorage|indexedDB|webkitIndexedDB|openDatabase|cookieStore|serviceWorker|caches|storage|getItem|setItem|removeItem|requestFileSystem|getDirectory)\b(?!')|document\s*\.\s*cookie|\[\s*['\"](?:local|session)")
MEMORY_START, MEMORY_END = "/* ========== MEMORY (D194, D198 (5))", "/* ========== END OF MEMORY ========== */"


def code_only(js: str) -> str:
    """The code without comments and without the plain sentences on screen (a text may say 'its storage is blocked')."""
    js = re.sub(r"/\*.*?\*/", " ", js, flags=re.S)
    js = re.sub(r"(?m)(^|[\s;{}),])//.*$", r"\1", js)
    return re.sub(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"", lambda m: "' '" if re.search(r"\s", m.group(0)) else m.group(0), js)


def storage_faults(files: dict[str, str]) -> list[str]:
    """Every breach of D194 in {file name: text}: another storage, another place, another entry."""
    bad = []
    for name, text in files.items():
        rest = text
        if name == "app.js":
            if text.count(MEMORY_START) != 1 or text.count(MEMORY_END) != 1:
                bad.append("app.js: not exactly one MEMORY block")
            else:
                a, b = text.index(MEMORY_START), text.index(MEMORY_END)
                block, rest = code_only(text[a:b]), text[:a] + text[b:]
                keys = dict(re.findall(r"(\w+): '([^']+)'", (re.search(r"var KEYS = \{([^}]*)\}", block) or [None, ""])[1]))
                if keys != KEPT_ENTRIES:
                    bad.append(f"app.js: the entries are {keys}")
                uses = re.findall(r"localStorage\b(.{0,60})", block)
                if len(uses) != 3 or not all(re.match(r"\.(?:getItem\(KEYS\[k\]\)|setItem\(KEYS\[k\], JSON\.stringify\(entry\)\)|removeItem\(KEYS\[k\]\))", u) for u in uses):
                    bad.append(f"app.js: localStorage is used in another way {uses}")
                if re.search(r"KEYS\s*(?:\[[^k]|\.(?!file\b|money\b)|=(?!\s*\{ file))|sessionStorage|indexedDB|cookie|caches", block):
                    bad.append("app.js: another entry or another storage in the MEMORY block")
        bad += [f"{name}: {m.group(0)!r} outside the MEMORY block" for m in STORAGE_WORDS.finditer(code_only(rest))]
    return bad


def site_scripts() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in JS_FILES}


def test_the_browser_keeps_exactly_two_things_in_one_place():
    """D194 / D198 (5): off by default; the holdings file and Money for stocks; one block of app.js; nothing else anywhere."""
    files = site_scripts()
    assert storage_faults(files) == []
    app = files["app.js"]
    # the block's four functions are used only by the memory code, with the two names; what is written is the two checked shapes
    calls = re.findall(r"KEEP\.(\w+)\(([^,)]*)(?:, ([^\n;]*))?", app)
    assert {(f, a) for f, a, _ in calls if f != "onCleared"} == {(f, k) for f in ("read", "write", "remove") for k in ("'file'", "'money'")}
    assert sorted(c for f, _, c in calls if f == "write" for c in [c.split("(")[0]]) == ["W.keepFile", "W.keepMoney"]
    assert "remember: false" in app.split("var S = {")[1].split("};")[0]                     # off until he switches it on
    save = app.split("  function saveFile() {")[1].split("\n  }\n")[0]
    assert "if (!S.remember || !S.own || S.filesOrigin !== 'USER'" in save                    # never a SAMPLE file
    assert "if (!S.remember) return true;" in app.split("  function saveMoney() {")[1].split("\n  }\n")[0]
    for private in ("S.profile", "S.journal", "S.mfPortfolios", "S.terGrowth", "S.algoMaxPositions"):
        assert private not in app.split(MEMORY_START)[1].split("  function clearKept() {")[0], private


def test_the_storage_check_finds_a_third_entry_and_any_other_place():
    """The check of the check: each of these must be a fault."""
    good = site_scripts()
    app = good["app.js"]

    def faults(**changed):
        return storage_faults({**good, **{k.replace("_js", ".js"): v for k, v in changed.items()}})
    third = app.replace("money: 'marketmind.money' }", "money: 'marketmind.money', journal: 'marketmind.journal' }")
    assert third != app and faults(app_js=third)
    for line in ("window.localStorage.setItem('x', '1');", "localStorage['x'] = 1;", "sessionStorage.setItem('x', 1);", "indexedDB.open('x');", "document.cookie = 'a=1';", "window['local' + 'Storage'].x = 1;",
                 "caches.open('x');", "navigator.serviceWorker.register('x');", "navigator.storage.persist();"):
        assert faults(app_js=app + "\n" + line), line
        for other in ("wealth_core.js", "help.js", "tools.js"):
            assert storage_faults({**good, other: good[other] + "\n" + line}), (other, line)
    inside = app.replace(MEMORY_END, "window.localStorage.setItem('x', '1');\n" + MEMORY_END)
    assert faults(app_js=inside)


def test_the_texts_about_saving_are_true():
    """D198 (5): no text says that nothing is ever stored; the privacy card names the two things, the risk and the button."""
    card = INDEX_HTML.split('id="learn-privacy"')[1].split("</article>")[0]
    for words in ("Remember on this device", "your holdings file and your Money for stocks", "off until you switch it on", "Anyone who uses this browser profile can see it", "Clear both from this device", "never remembered"):
        assert words in card, words
    blob = INDEX_HTML + APP + json.dumps(GLOSSARY)
    for old in ("no local storage", "No cookies, no local storage", "never uploaded, stored", "never uploaded or saved", "Nothing was stored", "nothing was stored", "nothing is uploaded or saved", "no storage, no upload"):
        assert old not in blob, old
    for k in ("money_for_stocks", "remember_device"):
        assert k in GLOSSARY and f'data-term="{k}"' in INDEX_HTML
    assert "Anyone who uses this browser profile can see them" in GLOSSARY["remember_device"]["definition"]


def test_private_files_never_fetched():
    for p in JS_FILES:
        text = p.read_text(encoding="utf-8")
        for api in ("XMLHttpRequest", "sendBeacon", "WebSocket"):
            assert api not in text, f"{p.name} uses {api}"
        for target in re.findall(r"\b(?:fetch|getText|getJson)\(\s*'([^']+)'", text):
            assert target.startswith("data/"), f"{p.name} fetches {target}"
            assert "holdings.csv" not in target and "user_profile" not in target
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "FileReader" in app and "readAsText" in app


def test_sample_label_everywhere():
    for p in HTML_FILES:
        assert SAMPLE_LABEL in p.read_text(encoding="utf-8"), f"{p.name}: no SAMPLE label"
    s = _load("sample_latest_2_1.json")
    assert s["sample"] is True and s["sample_label"] == SAMPLE_LABEL and s["synthetic"] is True
    assert SAMPLE_LABEL in s["disclaimer"]
    assert all(w["symbol"].startswith("SMPL_") for w in s["watchlist"]), "sample symbols must be fictional"
    csv = (DATA / "sample_holdings_SYNTHETIC.csv").read_text(encoding="utf-8").splitlines()
    for line in csv[1:]:
        typ, ident = line.split(",")[:2]
        assert (typ == "STOCK" and ident.startswith("SMPL_")) or (typ == "MF" and ident.isdigit()), line


# ---------------- data contract ----------------
def _check(schema, value, path, errors, root):
    if "$ref" in schema:
        schema = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            schema = schema[part]
    if "anyOf" in schema:
        branches = []
        for sub in schema["anyOf"]:
            errs: list[str] = []
            _check(sub, value, path, errs, root)
            branches.append(errs)
        if all(branches):
            errors.append(f"{path}: matches no anyOf branch ({'; '.join(b[0] for b in branches)})")
        return
    t = schema.get("type")
    types = t if isinstance(t, list) else [t] if t else []
    pymap = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}

    def is_type(v, ty):
        if ty == "integer":
            return isinstance(v, int) and not isinstance(v, bool)
        if ty == "number":
            return isinstance(v, (int, float)) and not isinstance(v, bool)
        return isinstance(v, pymap[ty])
    if types and not any(is_type(value, ty) for ty in types):
        errors.append(f"{path}: type {type(value).__name__} not in {types}")
        return
    for k in schema:                                    # audit 11-3: a limit nobody checks is an error, not a note
        if k not in ("$ref", "$schema", "$id", "title", "description", "type", "required", "properties", "items", "enum",
                     "additionalProperties", "const", "pattern", "maxLength", "minItems", "maxItems",
                     "minimum", "maximum", "anyOf") and not k.startswith("x-"):
            errors.append(f"{path}: unknown contract keyword {k}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} is below the minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value} is above the maximum {schema['maximum']}")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must be {schema['const']}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in enum")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match pattern")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
    if isinstance(value, dict):
        for k in schema.get("required", []):
            if k not in value:
                errors.append(f"{path}: missing required '{k}'")
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                _check(props[k], v, f"{path}.{k}", errors, root)
            elif isinstance(schema.get("additionalProperties"), dict):
                _check(schema["additionalProperties"], v, f"{path}.{k}", errors, root)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, v in enumerate(value):
                _check(schema["items"], v, f"{path}[{i}]", errors, root)


def _property_names(schema, out):
    if isinstance(schema, dict):
        for k, v in (schema.get("properties") or {}).items():
            out.add(k)
            _property_names(v, out)
        for key in ("items", "additionalProperties"):
            if isinstance(schema.get(key), dict):
                _property_names(schema[key], out)
        for sub in schema.get("anyOf") or []:
            _property_names(sub, out)
    return out


def test_contract_is_json_schema_shaped_and_keeps_2_0():
    c = _load("contract_latest_2_1.json")
    assert c["$schema"].endswith("2020-12/schema") and c["type"] == "object"
    assert c["properties"]["schema_version"]["enum"] == ["2.1"]
    for k in vlj.REQUIRED_TOP:
        assert k in c["required"] and k in c["properties"], f"2.0 key {k} dropped from the 2.1 contract"
    for k in ("actions", "newspapers", "newspaper_views", "scorecard", "tax_constants", "paused", "freshness", "sell_rules"):
        assert k in c["required"], k
    assert set(c["properties"]["watchlist"]["items"]["properties"]["decision"]["enum"]) == vlj.DECISIONS
    assert set(c["properties"]["regime"]["properties"]["state"]["enum"]) == vlj.REGIMES
    names = {n.lower() for n in _property_names(c, set())}
    assert not names & vlj.FORBIDDEN_KEYS, f"contract uses private keys {names & vlj.FORBIDDEN_KEYS}"
    assert set(c["x-privacy"]["forbidden_keys_any_depth"]) == vlj.FORBIDDEN_KEYS


def test_number_limits_of_the_contract_are_checked_in_both_checkers():
    """Audit 11-3: 28 minimum / maximum limits were in the contract and in no checker. A negative count is one error, and
    a keyword neither checker knows is an error too (never a limit skipped in silence)."""
    import jsonschema_lite
    c, s = _load("contract_latest_2_1.json"), _load("sample_latest_2_1.json")

    def both(contract, doc):
        mine = []
        _check(contract, doc, "$", mine, contract)
        return jsonschema_lite.check(doc, contract), mine
    assert both(c, s) == ([], [])                                   # every keyword of the contract is known
    s["newspapers"]["papers"][0]["pages_unreadable"] = -3
    for errs in both(c, s):
        assert len(errs) == 1 and "pages_unreadable: -3 is below the minimum 0" in errs[0]
    top = {"type": "object", "properties": {"n": {"type": "integer", "maximum": 9}}}
    for errs in both(top, {"n": 10}):
        assert errs == ["$.n: 10 is above the maximum 9"]
    for errs in both({"type": "integer", "multipleOf": 2}, 3):
        assert len(errs) == 1 and "multipleOf" in errs[0]
    ph = c["x-price-history-file"]                                  # the second file's schema uses known words too
    assert jsonschema_lite.check({"schema": "x"}, ph) and not any("keyword" in e for e in jsonschema_lite.check({"schema": "x"}, ph))


def test_help_texts_match_what_the_site_does():
    """Audit 11-4: the tick example rounds a BUY limit DOWN (as the code does), and two entries no longer say that the
    daily lows, the ATR and the 5-year closes are not published."""
    tick, limit = 0.05, 101.53
    down = f"{int(limit / tick + 1e-9) * tick:.2f}"
    assert down == "101.50" and f"a limit of 101.53 becomes {down} for a buy" in GLOSSARY["nse_tick"]["example"]
    assert "101.55" not in json.dumps(GLOSSARY["nse_tick"])
    cs, mv = GLOSSARY["chart_stop_info"]["definition"], GLOSSARY["monthly_view"]["definition"]
    assert "no daily lows" not in cs and "lows_10" in cs and "atr14" in cs
    assert "until the engine publishes" not in mv and "month_end_closes" in mv


def test_sample_file_conforms_to_contract_and_passes_the_validator():
    c, s = _load("contract_latest_2_1.json"), _load("sample_latest_2_1.json")
    errors = []
    _check(c, s, "$", errors, c)
    assert not errors, errors[:10]
    assert vlj.validate(s) == []
    # a real 2.0 file keeps passing too: a fixed FIXTURE copy of the 2.0 latest.json committed at a440352,
    # never the live website/data/latest.json (the daily job rewrites that one; 8 Dec 2026 it became 2.1)
    fx = json.loads((ROOT / "engine" / "tests" / "fixtures" / "latest_2_0" /
                     "FIXTURE_latest_2_0_from_a440352.json").read_text(encoding="utf-8"))
    assert fx["schema_version"] == "2.0" and vlj.validate(fx) == []
    for a in s["actions"]:
        assert a["real_trading_authorized"] is False and a["reason"] and a["evidence"]
    for v in s["newspaper_views"]:
        assert len(v["summary"].split()) <= 40, v["id"]


def test_sample_tax_constants_are_an_exact_copy_of_costs_tax_json():
    mod = _sample_module()
    s = _load("sample_latest_2_1.json")
    costs = mod.sample_costs()                          # the entries of its own day: a renewal adds later ones (P8-1)
    assert s["tax_constants"] == mod.tax_constants_for(s["data_asof"], costs)
    v = _load("test_vectors.json")
    for day, block in v["constants"].items():
        assert block == mod.tax_constants_for(day, costs), day


# ---------------- shared vectors (AD4) ----------------
V = _load("test_vectors.json")


def test_triage_vectors_tv1_to_tv10_present():
    ids = [t["id"] for t in V["triage"]]
    assert ids == ["TV1", "TV2", "TV2b", "TV2c"] + [f"TV{i}" for i in range(3, 11)]
    for t in V["triage"]:
        assert set(t["args"]) == {"holding", "price", "row", "today", "portfolio_value", "opts"}
        assert "decision" in t["expect"]
    tv7 = next(t for t in V["triage"] if t["id"] == "TV7")["expect"]["harvest_value"]
    assert tv7 == costs_tax.harvest_value(100000, "STCG", on=__import__("datetime").date(2026, 12, 6))


def test_vectors_match_python_engine():
    for t in V["tax_term"]:
        assert costs_tax.is_long_term(t["buy"], t["sell"]) is t["long_term"], t
    for t in V["trade_cost"]:
        r = costs_tax.trade_cost(t["side"], t["value"], t["on"], liquidity_bucket=t["bucket"], include_slippage=t["include_slippage"])
        assert abs(r["total_inr"] - t["expected_total_inr"]) < 0.01, (t, r["total_inr"])
    for t in V["harvest"]:
        got = costs_tax.harvest_value(t["loss"], t["offsets"], loss_term=t["loss_term"], on=__import__("datetime").date.fromisoformat(t["on"]))
        assert got == t["expected"], t
    for t in V["goal"]:
        assert abs(t["days"] * t["daily_pct"] - t["simple_pct"]) < 1e-6
        assert abs(((1 + t["daily_pct"] / 100) ** t["days"] - 1) * 100 - t["compound_pct"]) < 1e-6


def test_after_cost_vector_matches_python_pieces():
    k = costs_tax.load_constants()["capital_gains_listed_equity_and_equity_mf"]
    for t in V["after_cost"]:
        h, e = t["holding"], t["expect"]
        cost, value = h["quantity"] * h["avg_cost"], h["quantity"] * t["close"]
        gain = value - cost
        lt = costs_tax.is_long_term(h["buy_date"], t["today"])
        assert ("LONG_TERM" if lt else "SHORT_TERM") == e["term"]
        sell = costs_tax.trade_cost("sell", value, t["today"])["total_inr"]
        rate, _ = costs_tax.rate_on(k["ltcg_rate" if lt else "stcg_rate"], t["today"])
        cess, _ = costs_tax.rate_on(k["health_education_cess"], t["today"])
        tax = max(0.0, gain) * rate * (1 + cess)
        assert abs(sell - e["sell_cost"]) < 0.01 and abs(tax - e["tax_if_sold"]) < 0.01
        assert abs(gain - sell - tax - e["net_gain"]) < 0.01
        days = (__import__("datetime").date.fromisoformat(t["today"]) - __import__("datetime").date.fromisoformat(h["buy_date"])).days
        assert days == e["days"] and math.isclose(days * 0.033, e["goal_simple_pct"], abs_tol=1e-9)


# ---------------- review fixes (PR #8, 8 Dec 2026) ----------------
EXTRA_SOURCE_PATTERN = "^(FE|ET|Mint|BS|MAG[1-9])$"     # audit batch 5: C1 codes plus extra sources MAG1..MAG9 (W6-E1)


def _paper_enums(schema, out, patterns=None):
    if isinstance(schema, dict):
        for k, v in (schema.get("properties") or {}).items():
            if k == "paper" and "enum" not in v and "pattern" in v:
                if patterns is not None:
                    patterns.append(v["pattern"])       # a `paper` given by pattern: allowed only where the test says
                else:
                    out.append(v["pattern"])            # anywhere else it fails the C1 comparison below
            elif k == "paper" or (k == "papers" and v.get("type") == "array" and "enum" in (v.get("items") or {})):
                out.append(v.get("enum") or v["items"]["enum"])
            _paper_enums(v, out, patterns)
        for key in ("items", "additionalProperties"):
            _paper_enums(schema.get(key), out, patterns)
        for sub in schema.get("anyOf") or []:
            _paper_enums(sub, out, patterns)
    return out


def test_contract_c1_c2_c3_alignment():
    c = _load("contract_latest_2_1.json")
    P = c["properties"]
    new = ("todays_list", "stock_news", "experts_themes")          # audit batch 5: the only sections with extra sources
    old = dict(c, properties={k: v for k, v in P.items() if k not in new})
    enums = _paper_enums(old, [])
    assert len(enums) >= 3 and all(e == ["FE", "ET", "Mint", "BS"] for e in enums), enums          # C1
    for sec in new:
        pats = []
        assert _paper_enums(P[sec], [], pats) == [], sec
        assert pats and set(pats) == {EXTRA_SOURCE_PATTERN}, (sec, set(pats))
    st = P["newspapers"]["properties"]["papers"]["items"]["properties"]
    assert st["status"]["enum"] == ["READ", "PARTIAL", "MISSING", "AMBIGUOUS", "FAILED", "NOT_RUN"]  # C2
    assert "null" in st["pages_total"]["type"]
    row = P["red_flags"]["items"]                                                                   # C3
    assert row["required"] == ["symbol", "type", "level", "evidence"]
    assert "sources" not in row["properties"]
    assert set(row["properties"]["type"]["enum"]) == scoring.ADVERSE_EVENT_TYPES
    assert row["properties"]["level"]["enum"] == ["SUSPECTED", "CONFIRMED"]
    ev = row["properties"]["evidence"]["items"]
    assert ev["required"] == ["source_kind", "source"]
    assert set(ev["properties"]) == {"source_kind", "source", "title", "link", "published_ist", "paper", "page", "edition_date",
                                     "source_ref", "minor", "person_level", "hard", "resolved_by", "keyword",
                                     "page_label", "printed_page"}    # page_label: audit 9 Dec 2026, OPS-08; printed_page: G262
    assert {"hard_event", "reasons", "summary", "title", "link", "source", "published_ist", "source_ref", "effect"} <= set(row["properties"])
    text = json.dumps(c)
    assert '"MINT"' not in text and '"sources"' not in json.dumps(P["red_flags"])
    # mapping to engine outputs, so Step 3 does not guess
    for needle in ("facts_file", "red_flags.json", "newspaper_only", "news_adapter", "derived.resolution.nse_symbol",
                   "get_corporate_actions", "Nifty 50 TRI file"):
        assert needle in text, needle


def test_performance_is_optional_and_not_available_until_the_tri_file():
    c, s = _load("contract_latest_2_1.json"), _load("sample_latest_2_1.json")
    assert "performance" not in c["required"]
    perf = c["properties"]["performance"]
    for value, ok in (({"status": "NOT_AVAILABLE", "reason": "needs the official Nifty 50 TRI file"}, True),
                      ({"status": "NOT_AVAILABLE"}, False), ({"verdict": "MODEL_BETTER"}, False)):
        errs: list[str] = []
        _check(perf, value, "$.performance", errs, c)
        assert (not errs) is ok, (value, errs)
    assert s["performance"]["status"] == "NOT_AVAILABLE" and "TRI" in s["performance"]["reason"]
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "Not available yet: needs the official Nifty 50 TRI file" in app


def test_every_paper_status_has_plain_words_on_the_site():
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    block = re.search(r"var PAPER_STATUS_WORDS = \{([^}]*)\}", app).group(1)
    words = dict(re.findall(r"([A-Z_]+): '([^']+)'", block))
    enum = _load("contract_latest_2_1.json")["properties"]["newspapers"]["properties"]["papers"]["items"]["properties"]["status"]["enum"]
    assert list(words) == enum and all(w and w != k for k, w in words.items())


def test_vercel_builds_only_main():
    v = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))
    assert v["git"]["deploymentEnabled"] == {"*": False, "**": False, "main": True}
    # 18 Dec 2026: minimatch '*' does not match '/', so every feat/... and docs/... push built a preview and used the
    # free plan's ~100 deployments a day; '**' covers branch names with a slash; 'main' (true) still wins (Vercel docs:
    # a branch matching several rules deploys when at least one is true)


# Independent Python re-statement of the browser rules (AD4 second implementation).
# Audit 9 Dec 2026 (WEB-01): ONE cost convention per row. broker_adjusted (the default, also without the column):
# quantity and avg_cost as the broker shows them today, never multiplied. original: the lot as bought, BOTH
# adjusted (quantity / factor, cost x factor; total cost unchanged), only when the data proves the window.
def _py_cost_basis(h, row):
    """-> (status, factor, cost per share, quantity)"""
    cost, qty, buy = h.get("avg_cost"), h.get("quantity"), h.get("buy_date")
    if h.get("cost_basis") != "original":
        return "AS_GIVEN", 1, cost, qty
    ca, close_date = (row or {}).get("corporate_actions"), (row or {}).get("asof")
    if not buy or not ca or not close_date or ca["checked_from"] > buy or ca["checked_to"] < close_date:
        return "CANNOT_TELL", None, None, None
    evs = [e for e in ca["events"] if e["kind"] in ("SPLIT", "BONUS") and buy < e["ex_date"] <= close_date]
    if any(e["factor"] is None for e in evs):
        return "UNKNOWN_FACTOR", None, None, None
    f = math.prod((Fraction(str(e["factor"])).limit_denominator(100) for e in evs), start=Fraction(1))      # P10-8: 0.3333 is 1/3
    q = qty / f
    q = int(q) if q.denominator == 1 else float(q)
    return ("ADJUSTED" if evs and f != 1 else "NONE"), float(f), qty * cost / q, q


def test_cost_basis_vectors_match_python():
    assert [v["id"] for v in V["cost_basis"]] == [f"CB{i}" for i in range(1, 15)]
    assert all(v["holding"]["cost_basis"] == "original" for v in V["cost_basis"][:7])      # the corporate-action rules
    for v in V["cost_basis"]:
        status, f, entry, qty = _py_cost_basis(v["holding"], v["row"])
        e = v["expect"]
        assert status == e["status"], v["id"]
        if "factor" in e:
            assert math.isclose(f, e["factor"], abs_tol=1e-12), v["id"]
        assert (entry is None) if e["entry"] is None else math.isclose(entry, e["entry"], abs_tol=1e-9), v["id"]
        if "quantity" in e:
            assert qty == e["quantity"], v["id"]


def test_stop_boundary_vectors_use_the_unrounded_stop():
    seen = 0
    for v in V["stop_distance"]:
        r = v["rules"]
        for base, pct, key in ((v["entry"], r["stop_loss_from_entry_pct"], "entry"), (v["highest"], r["stop_loss_from_high_pct"], "trail")):
            if base is None or f"{key}_hit" not in v["expect"]:
                continue
            stop = base * (1 - pct / 100)
            assert (v["close"] <= stop + 1e-9) is v["expect"][f"{key}_hit"], v
            if f"{key}_stop" in v["expect"]:
                assert round(stop, 2) == v["expect"][f"{key}_stop"], v
            if abs(v["close"] - round(stop, 2)) < 0.01 and (v["close"] <= round(stop, 2)) != (v["close"] <= stop):
                seen += 1          # a boundary case where a rounded compare gives the wrong answer
    assert seen >= 3


def test_sell_alert_vectors_follow_d20_d22():
    ids = [v["id"] for v in V["sell_alerts"]]
    assert ids == [f"RF{i}" for i in range(1, 8)] + [f"CA{i}" for i in range(1, 11)] + [f"RX{i}" for i in range(1, 5)]
    rf1 = V["sell_alerts"][0]
    assert rf1["row"] == {"triage_inputs": {"red_flags": ["pledge_increase"]}}     # the reviewer's repro, unchanged
    for v in V["sell_alerts"]:
        e = v["expect"]
        conf = any(f["symbol"] == v["holding"]["id"] and f["level"] == "CONFIRMED" for f in v["ctx"]["redFlags"])
        # Only a 2.1 CONFIRMED row may produce RED_FLAG_CONFIRMED; a level-less 2.0 flag never does.
        if "RED_FLAG_CONFIRMED" in e.get("codes_include", []):
            assert conf, v["id"]
        if not conf and (v["row"].get("triage_inputs") or {}).get("red_flags"):
            assert "RED_FLAG_CONFIRMED" in e["codes_exclude"] or "RED_FLAG_SUSPECTED" in e["codes_include"], v["id"]
        # Stop-loss from entry only where the Python cost basis is usable, at the adjusted entry.
        status, _, entry, _qty = _py_cost_basis(v["holding"], v["row"])
        expect_entry_hit = entry is not None and v["close"] <= entry * (1 - v["ctx"]["rules"]["stop_loss_from_entry_pct"] / 100) + 1e-9
        assert ("STOP_LOSS_ENTRY" in e.get("codes_include", [])) is expect_entry_hit, v["id"]
        if status in ("CANNOT_TELL", "UNKNOWN_FACTOR"):
            assert "COST_BASIS_CHECK" in e.get("codes_include", []), v["id"]
        # WEB-07: the rank exit is a SELL only at the weekly check; a daily rank worse than hold_rank is WATCH
        rank, hold = (v["row"] or {}).get("rank"), v["ctx"]["rules"]["hold_rank"]
        worse = rank is not None and rank > hold
        if worse and v["ctx"].get("weeklyCheck") is not True:
            assert "RANK_EXIT" in e["codes_exclude"] and "RANK_EXIT_PENDING" in e["codes_include"] and e.get("no_sell"), v["id"]
        if "RANK_EXIT" in e.get("codes_include", []):
            assert worse and v["ctx"]["weeklyCheck"] is True, v["id"]


def test_triage_step1_follows_amended_d20():
    """Independent restatement (lead decision 8 Dec 2026): only a CONFIRMED 2.1 red_flags[] row for the
    symbol ends triage at step 1 with EXIT; a SUSPECTED row or a 2.0 unlevelled flag continues with a note."""
    note = "SUSPECTED red flag: check before deciding; no new buys (D20)"
    by = {t["id"]: t for t in V["triage"]}
    for t in V["triage"]:
        a, e = t["args"], t["expect"]
        rows = [f for f in a["opts"].get("redFlags", []) if f["symbol"] == a["holding"]["id"]]
        confirmed = any(f["level"] == "CONFIRMED" for f in rows)
        unconfirmed = any(f["level"] != "CONFIRMED" for f in rows) or bool(a["row"]["triage_inputs"]["red_flags"])
        assert (e.get("step") == 1) is confirmed, t["id"]
        if "flag_note" in e:
            assert e["flag_note"] == (note if unconfirmed and not confirmed else None), t["id"]
    # TV2b / TV2c: identical inputs to TV2 apart from the flag, and the same result as each other
    for k in ("TV2b", "TV2c"):
        assert by[k]["args"]["holding"] == by["TV2"]["args"]["holding"] and by[k]["args"]["price"] == by["TV2"]["args"]["price"]
        assert by[k]["expect"]["decision"] != "EXIT_HARVEST" and by[k]["expect"]["flag_note"] == note
    assert by["TV2b"]["expect"] == by["TV2c"]["expect"]
    assert "redFlags" not in by["TV2b"]["args"]["opts"] and by["TV2b"]["args"]["row"]["triage_inputs"]["red_flags"]
    assert by["TV2c"]["args"]["opts"]["redFlags"][0]["level"] == "SUSPECTED"
    assert note in (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")


def _py_cash_factors(row, buy):
    """G158 (AR-E17): Python re-statement of wealth_core cashEventFactors + the sellAlerts entry factor: the product of
    the CASH_EVENT_FACTOR factors (0 < f <= 1, ex <= row asof) after the buy date (no buy date: all of them)."""
    out = []
    for f in row.get("flags") or []:
        p = str(f).split()
        if len(p) == 4 and p[0] == "CASH_EVENT_FACTOR" and p[1] <= row["asof"]:
            x = float(p[3])
            if 0 < x <= 1:
                out.append((p[1], x))
    # review I1: no buy date -> only the factors with an ex-date within 365 days before the row date
    import datetime
    last_year = (datetime.date.fromisoformat(row["asof"]) - datetime.timedelta(days=365)).isoformat()
    return out, math.prod(x for d, x in out if (d > buy if buy else d >= last_year))


def test_cash_factor_stop_vectors_match_python():
    """G158: the stop-loss from entry uses entry x F; the trailing peak multiplies each close by the factors after it."""
    V2 = _load("test_vectors.json")
    assert {v["id"] for v in V2["cash_factor_stops"]} >= {"holding_verdict_ordinary_dividend_stop_on",
                                                         "holding_verdict_dividend_drop_is_not_a_stop"}
    for v in V2["cash_factor_stops"]:
        h, row, e, r = v["holding"], v["row"], v["expect"], v["ctx"]["rules"]
        facs, F = _py_cash_factors(row, h.get("buy_date"))
        entry = h["avg_cost"] * F
        assert math.isclose(entry, e["entry"], abs_tol=1e-9), v["id"]
        if v.get("history"):
            d, c = v["history"]["dates"], v["history"]["closes"][h["id"]]
            last = d[-1]
            high = max(ci * math.prod(x for ex, x in facs if day < ex <= last)
                       for day, ci in zip(d, c) if day >= h["buy_date"])
            assert math.isclose(high, e["highest"], abs_tol=1e-9), v["id"]
        else:
            high = v["ctx"]["highest"]["value"] if v["ctx"].get("highest") else None
        entry_hit = v["close"] <= entry * (1 - r["stop_loss_from_entry_pct"] / 100) + 1e-9
        trail_hit = high is not None and v["close"] <= high * (1 - r["stop_loss_from_high_pct"] / 100) + 1e-9
        assert ("STOP_LOSS_ENTRY" in e["codes_include"]) is entry_hit, v["id"]
        assert "STOP_LOSS_TRAIL" not in (e["codes_exclude"] if trail_hit else e["codes_include"]), v["id"]
        assert (e["verdict"] == "SELL") is (entry_hit or trail_hit), v["id"]


# ---------------- Step 3C: website reads engine 2.1 codes, quality fields, call types (PR #11 follow-up) ----------------
APP = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
CORE = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
CONTRACT = _load("contract_latest_2_1.json")
WL = CONTRACT["properties"]["watchlist"]["items"]["properties"]
KNOWN_CODES = WL["reasons"]["x-known-codes"]
FLAG_PATTERNS = [re.compile(p) for p in WL["flags"]["x-known-patterns"]]
# One example per flag pattern (each must match exactly one pattern).
FLAG_EXAMPLES = ["NEWS_UNAVAILABLE", "FUNDAMENTALS_STALE", "ADVERSE_EVENT:pledge_increase", "PRICE_GAPS_12_OF_253",
                 "DEMERGER_UNADJUSTED_REVIEW 2026-10-08", "SOURCE_SERIES_COLLISION", "LIQUIDITY_RANK_455",
                 "SCORECARD_TILT_+5", "SCORECARD_TILT_-3", "CA_RESIDUAL_REVIEW 2026-11-02",
                 "UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND", "UNADJUSTED_CASH_EVENT 2026-08-14 RIGHTS",
                 "CASH_EVENT_FACTOR 2026-08-14 DIVIDEND 0.975000", "UNIVERSE_REMOVED_PENDING_REVIEW",
                 "DEMERGER_ADJUSTED 2025-10-14"]
# PR #11 "Website follow-up needed" item 5, verbatim.
PR11_REASONS = ["LIQUIDITY_BOTTOM_10PCT", "LENDER_TYPE_UNRESOLVED", "PRICE_GAPS_IN_LOOKBACK", "DEMERGER_UNADJUSTED_REVIEW",
                "STALE_DATA_NO_NEW_BUYS", "PAUSED_NO_NEW_BUYS", "RED_FLAG_CHECK_INCOMPLETE", "LEDGER_INVALID",
                "QUALITY_LISTS_STALE", "QUALITY_LISTS_MISSING"]
PR11_FLAGS = ["PRICE_GAPS_12_OF_253", "SOURCE_SERIES_COLLISION", "LIQUIDITY_RANK_141", "SCORECARD_TILT_+5"]


def _js_map(name):
    block = re.search(r"var " + name + r" = \{([^}]*)\}", APP).group(1)
    return dict(re.findall(r"'?([A-Z0-9_:]+)'?:\s*'([a-z0-9_]+)'", block))


def _code_term(code):
    """Python restatement of app.js codeTerm(): exact code first, then the prefix map."""
    exact, prefix = _js_map("CODE_TERM"), _js_map("CODE_PREFIX_TERM")
    if code in exact:
        return exact[code]
    return next((t for p, t in prefix.items() if code.startswith(p)), None)


def _contract_errors(doc):
    errors: list[str] = []
    _check(CONTRACT, doc, "$", errors, CONTRACT)
    return errors


def _dry_run(tmp_path, now=None):
    import run_daily
    out = tmp_path / "latest_dry_run.json"
    args = ["--dry-run", "--out", str(out)] + (["--now", now] if now else [])
    assert run_daily.main(args) == 0
    return json.loads(out.read_text(encoding="utf-8")), out.stat().st_size


def test_contract_accepts_what_the_engine_2_1_publishes():
    s = _load("sample_latest_2_1.json")
    good = json.loads(json.dumps(s))
    good["model"].update(quality_source="nse_quality_lists", rank_method="percentile")
    good["newspaper_views"] += [
        {"id": "x1", "paper": "ET", "page": 3, "kind": "STOCK_CALL", "symbol": "SMPL_PHI", "resolved": True, "company_text": "Sample Phi",
         "call": None, "call_text": "AVOID", "summary": "Stay away (sample)."},
        {"id": "x2", "paper": "FE", "page": 4, "kind": "STOCK_CALL", "symbol": "SMPL_KAPPA", "resolved": True, "company_text": "Sample Kappa",
         "call": "REDUCE", "call_text": "BOOK_PROFIT", "summary": "Book some profit (sample)."}]
    good["sector_views"].append({"sector": "Power", "industry": None, "view": "NEUTRAL", "summary": "Mixed (sample).", "papers": ["BS"],
                                 "expires_after_sessions": 60, "edition_date": "2026-12-07", "source_ref": "BS 2026-12-07 p.2"})
    good["actions"].append({**good["actions"][0], "symbol": "SMPL_IOTA", "action": "WATCH", "rule": "DATA",
                            "evidence": [{"kind": "DATA", "text": "Last stored close 2026-12-03.", "source": "engine", "asof": "2026-12-04"}]})
    good["watchlist"].append({"symbol": "SMPL_ILQ", "name": None, "sector": None, "industry": None, "rank": None, "score": None,
                              "decision": "AVOID", "missing": [], "reasons": ["LIQUIDITY_BOTTOM_10PCT"], "flags": ["LIQUIDITY_RANK_480"],
                              "components": {}, "real_trading_authorized": False, "prev_rank": None, "source": "engine", "asof": "2026-12-04",
                              "triage_inputs": {"rank": None, "below_200dma": None, "return_12m_pct": 3.1, "red_flags": []}})
    assert _contract_errors(good) == []
    import jsonschema_lite
    assert jsonschema_lite.check(good, CONTRACT) == []
    for path, bad_value in ((("actions", -1, "rule"), "D99"), (("newspaper_views", -2, "call_text"), "MAYBE"),
                            (("model", "rank_method"), "average"), (("sector_views", -1, "edition_date"), "7 Dec")):
        doc = json.loads(json.dumps(good))
        target = doc
        for k in path[:-1]:
            target = target[k]
        target[path[-1]] = bad_value
        assert _contract_errors(doc), path
    comp = WL["components"]["properties"]
    for k in ("quality_score", "quality_members", "quality_applicable", "quality_source", "rank_method", "quality_pct", "momentum_pct"):
        assert k in comp, k
    assert {"quality_source", "rank_method"} <= set(CONTRACT["properties"]["model"]["properties"])
    assert CONTRACT["properties"]["actions"]["items"]["properties"]["rule"]["enum"] == ["D21", "D22a", "D22b", "D22c", "D22d", "D22e", "D22f", "D20", "DATA"]   # D22e: SW-1 (G035)
    assert "edition_date" in CONTRACT["properties"]["sector_views"]["items"]["properties"]
    assert "LIQUIDITY_BOTTOM_10PCT" in CONTRACT["properties"]["watchlist"]["description"]


def test_price_history_size_note_and_non_blocking_load():
    ph = CONTRACT["properties"]["price_history"]
    assert "No hard limit" in ph["x-size"] and "1.5 MB" in ph["x-size"]
    assert "maxItems" not in json.dumps(ph)
    # latest.json is fetched as text and parsed after the first paint; never parsed by getJson on the critical path
    assert "getJson('data/latest.json')" not in APP
    assert "getText('data/latest.json')" in APP and "afterPaint().then" in APP and "JSON.parse(t)" in APP
    assert "requestAnimationFrame" in APP


def test_dry_run_output_validates_against_the_contract_and_every_code_is_explained(tmp_path):
    """`python engine/run_daily.py --dry-run` (fixed morning time) -> the website contract, and the site can explain it."""
    doc, size = _dry_run(tmp_path, now="2026-12-07T07:30:00+05:30")
    assert doc["schema_version"] == "2.1" and doc["synthetic"] is True
    assert _contract_errors(doc) == []
    assert vlj.validate(doc, require_version="2.1") == []
    codes = {c for w in doc["watchlist"] for c in w["reasons"]} | set(doc["freshness"].get("no_new_buys_reasons") or [])
    flags = {f for w in doc["watchlist"] for f in w["flags"]}
    assert {c for w in doc["watchlist"] for c in w["reasons"]} <= set(KNOWN_CODES)
    for f in flags:
        assert sum(bool(p.search(f)) for p in FLAG_PATTERNS) == 1, f
    for c in codes | flags:
        k = _code_term(c)
        assert k and k in GLOSSARY, f"{c}: no glossary entry"
    # liquidity-dropped rows: listed, rank null, AVOID (PR #11 follow-up 4)
    liq = [w for w in doc["watchlist"] if "LIQUIDITY_BOTTOM_10PCT" in w["reasons"]]
    assert liq and all(w["rank"] is None and w["decision"] == "AVOID" for w in liq)
    # quality fields on every ranked row (follow-up 8)
    ranked = [w for w in doc["watchlist"] if w["rank"] is not None]
    assert ranked and all({"quality_score", "quality_members", "quality_applicable", "quality_pct", "momentum_pct"} <= set(w["components"]) for w in ranked)
    assert doc["model"]["quality_source"] == "nse_quality_lists" and doc["model"]["rank_method"] == "percentile"
    # every section the site would otherwise take from SAMPLE is in the engine's file -> no SAMPLE section
    sections = re.search(r"var SECTIONS_21 = \[([^\]]*)\]", APP).group(1)
    for k in re.findall(r"'([a-z_]+)'", sections):
        assert k in doc, f"{k} missing from the engine's 2.1 output"
    assert "price_history" not in doc                    # SW-3d (G082 part 2): the price history is its own file
    assert size < 3_000_000


def test_cli_dry_run_output_validates_too(tmp_path):
    """Same check on the CLI default (current time), as Jay's acceptance command runs it."""
    doc, _ = _dry_run(tmp_path)
    assert _contract_errors(doc) == []


def test_known_codes_are_real_engine_codes_and_cover_pr11():
    src = "\n".join(p.read_text(encoding="utf-8") for p in [ROOT / "engine" / "scoring.py", *sorted((ROOT / "engine" / "decision").glob("*.py"))])
    for c in KNOWN_CODES:
        assert f'"{c}"' in src, f"{c} is not written by the engine (do not invent codes)"
    assert set(PR11_REASONS) <= set(KNOWN_CODES)
    for f in FLAG_EXAMPLES + PR11_FLAGS:
        assert sum(bool(p.search(f)) for p in FLAG_PATTERNS) == 1, f
    for prefix in ("PRICE_GAPS_", "LIQUIDITY_RANK_", "SCORECARD_TILT_", "DEMERGER_UNADJUSTED_REVIEW", "SOURCE_SERIES_COLLISION", "ADVERSE_EVENT:"):
        assert prefix in src, prefix


def test_every_reason_and_flag_code_has_a_plain_english_glossary_entry():
    for c in KNOWN_CODES + FLAG_EXAMPLES + PR11_FLAGS:
        k = _code_term(c)
        assert k, f"{c}: app.js has no glossary key for it"
        t = GLOSSARY[k]
        assert t["plain"] and t["definition"] and t["example"].startswith("Illustration") and t["why"], k
    # the no-new-buy reasons the engine writes in freshness
    for c in ("PAUSED", "STALE_DATA", "REGIME_RISK_OFF", "REGIME_UNKNOWN", "RED_FLAG_CHECK_INCOMPLETE", "QUALITY_LISTS_STALE",
              "QUALITY_LISTS_MISSING", "LEDGER_INVALID"):
        assert _code_term(c) in GLOSSARY, c


def test_glossary_has_the_step3c_terms():
    phrase = "membership of nse indices' quality indices, built by nse from roe, debt-equity and earnings stability"
    for k in ("quality_score", "quality_lists"):
        assert phrase in GLOSSARY[k]["definition"].lower(), k
    for k in ("percentile_rank", "quality_pct", "momentum_pct", "rank_method", "paper_ledger", "call_as_written", "rule_data",
              "avoid_new_buys_effect", "no_new_buys_reasons"):
        assert k in GLOSSARY, k
    assert "percentile" in GLOSSARY["rank_method"]["definition"] and "zscore" in GLOSSARY["rank_method"]["definition"]
    assert "hash-chained" in GLOSSARY["paper_ledger"]["definition"]
    assert "Until the engine publishes" not in GLOSSARY["sample_data"]["definition"]


def test_pages_show_quality_fields_call_text_and_codes():
    # Rankings + Stock detail: quality score as "x of y lists", quality and momentum percentiles
    assert "' of ' + d + ' lists'" in APP
    for term in ("quality_score", "quality_pct", "momentum_pct", "quality_lists", "rank_method"):
        assert f"'{term}'" in APP, term
    # Experts & Market + Stock detail: call_text when call is null (and next to a mapped call)
    assert "if (v.call_text) return '<span' + tm('call_as_written') + '>' + esc(v.call_text) + ' (as written)</span>'" in APP
    assert "td(callHtml(v), 'call_action')" in APP
    assert "(v.kind === 'STOCK_CALL' ? callHtml(v)" in APP
    # reasons and flags as chips with an "i"; DATA rule has its own term
    assert "codeChips(w.reasons)" in APP and "codeChips(w.flags)" in APP and "RULE_TERM = { DATA: 'rule_data' }" in APP


def test_confirmed_flag_on_a_stock_nobody_holds_is_not_a_bare_sell():
    wording = "Avoid new buys; if you hold it: sell at the next open (D22c)"
    assert f"'{wording}'" in CORE and "redFlagEffect: redFlagEffect" in CORE
    assert "W.redFlagEffect(f, { actions: sec('actions').v || [], holdings: S.holdings })" in APP
    assert "(f.effect ? '<br><small><b>' + esc(f.effect)" not in APP, "the bare engine effect must not be printed"
    # Python restatement of the rule (AD4) on the SAMPLE file: SMPL_PHI is CONFIRMED, no SELL/TRIM action, not a SAMPLE holding
    s = _load("sample_latest_2_1.json")
    held = {line.split(",")[1] for line in (DATA / "sample_holdings_SYNTHETIC.csv").read_text().splitlines()[1:]}
    model_held = {a["symbol"] for a in s["actions"] if a["action"] in ("SELL", "TRIM")}
    lonely = [f for f in s["red_flags"] if f["level"] == "CONFIRMED" and f["symbol"] not in held | model_held]
    assert lonely and lonely[0]["effect"].startswith("SELL"), "SAMPLE needs a CONFIRMED flag nobody holds"
    assert any(f["level"] == "CONFIRMED" and f["symbol"] in model_held for f in s["red_flags"])


def test_sample_file_uses_only_engine_codes_and_shapes():
    s = _load("sample_latest_2_1.json")
    for w in s["watchlist"]:
        assert set(w["reasons"]) <= set(KNOWN_CODES), (w["symbol"], w["reasons"])
        for f in w["flags"]:
            assert any(p.search(f) for p in FLAG_PATTERNS), (w["symbol"], f)
    assert any(a["rule"] == "DATA" for a in s["actions"])
    assert any(v.get("call") is None and v.get("call_text") for v in s["newspaper_views"])
    assert any(v.get("call") and v.get("call_text") and v["call"] != v["call_text"] for v in s["newspaper_views"])
    assert all("edition_date" in v and "source_ref" in v for v in s["sector_views"])
    assert any(w["rank"] is None and w["reasons"] == ["LIQUIDITY_BOTTOM_10PCT"] for w in s["watchlist"])
    assert s["model"]["rank_method"] == "percentile" and s["model"]["quality_source"] == "nse_quality_lists"


def test_no_sample_fallback_once_the_real_file_is_loaded():
    """Audit 9 Dec 2026, WEB-05: in Auto mode with a real file a missing section is "not available today" with the
    reason, NEVER the SAMPLE section (a real day once showed the fictional SAMPLE outlook). SAMPLE only in Sample
    only mode or when no real file loads. The browser proof is playwright_check.py extra_scenarios (a)."""
    sec = APP.split("function sec(name) {")[1].split("function sampleRowsAllowed()")[0]
    real_branch = sec.split("if (S.sample")[0]
    assert "if (useReal()) {" in real_branch and "S.sample" not in real_branch          # the real branch never reads SAMPLE
    assert "return { v: undefined, o: 'NONE', why:" in real_branch and "S.real[name + '_reason']" in real_branch
    assert "if (v !== undefined && v !== null) return { v: v, o: 'REAL' };" in real_branch   # null = not available
    assert "function useReal() { return S.mode !== 'sample' && !!S.real; }" in APP
    assert "S.real[name] !== undefined;" not in APP, "the old per-section fallback is back"
    # the strip's SAMPLE badge only while SAMPLE data is on screen
    assert "var anySample = S.mode === 'sample' || !S.real;" in APP
    assert "if (sb) sb.hidden = !anySample;" in APP and ".badge[hidden]{display:none}" in (SITE / "assets" / "app.css").read_text()
    assert "function notAvailable(r, what)" in APP and "tm('not_available_today')" in APP and "not_available_today" in GLOSSARY
    for call in ("notAvailable(mo, 'Market outlook')", "notAvailable(acts, 'Action list')", "notAvailable(A, 'Algo Lab')",
                 "notAvailable(sc, 'Expert scorecard')", "notAvailable(nv, 'Newspaper views')"):
        assert call in APP, call
    # SAMPLE rows for a holding, a fund NAV, a chart or a stock link: only for the SAMPLE button's own holdings
    assert "function sampleRowsAllowed() { return !useReal() || S.filesOrigin === 'SAMPLE'; }" in APP
    assert "var b = sampleRowsAllowed() && S.sample &&" in APP and "if (S.sample && sampleRowsAllowed()) lists.push([S.sample.mf_navs || [], 'SAMPLE']);" in APP
    assert "if (useReal() && !(sampleRowsAllowed() && /^SMPL_/.test(sym)))\n      return { h: null, o: 'NONE', reason:" in APP
    assert "function allSymbols()" not in APP and 'id="stockPick"' not in (SITE / "index.html").read_text(encoding="utf-8")      # UI-3 (D225): the symbol drop-down and its SAMPLE list are gone
    # every section the strip checks is one the contract lets the website read
    reads = {k.split("[")[0].split(".")[0] for v in CONTRACT["x-website-reads"].values() for k in v}
    sections = re.findall(r"'([a-z_]+)'", re.search(r"var SECTIONS_21 = \[([^\]]*)\]", APP).group(1))
    assert set(sections) <= reads | {"scorecard_rules"}, set(sections) - reads


def test_today_shows_actions_valid_from_by_reason():
    """Step 4A, timing of 9 Dec 2026: MARKET_HOURS (normal morning run) -> calm info line with the 'prices have
    moved' note; AFTER_CLOSE -> amber banner; PRE_OPEN -> nothing special. The logic is WealthCore.validFromView
    (node tests in website/tests/test_wealth_core.mjs); app.js only renders it."""
    assert "S.real.actions_valid_from" in APP and "LATE_RUN" not in APP and "ON_TIME" not in APP
    assert "vv = W.validFromView(validFrom())" in APP
    assert "if (vv.kind === 'banner') b.push('<div class=\"banner amber\" role=\"alert\">" in APP     # banner only here
    banner_lines = [ln for ln in APP.splitlines() if "validFromView" in ln or "vv.kind" in ln]
    assert all("banner amber" not in ln or "vv.kind === 'banner'" in ln for ln in banner_lines)
    assert "vv.kind === 'info' ? '<p class=\"hint\" role=\"status\">" in APP                          # calm, not amber
    assert "el('actionsValid').innerHTML" in APP and 'id="actionsValid"' in (SITE / "index.html").read_text()
    assert "tm('actions_valid_from')" in APP and "actions_valid_from" in GLOSSARY
    core = (SITE / "assets" / "wealth_core.js").read_text()
    assert "function validFromView(v)" in core and "validFromView: validFromView" in core
    assert "if (v.reason === 'MARKET_HOURS')" in core and "if (v.reason === 'AFTER_CLOSE')" in core
    g = GLOSSARY["actions_valid_from"]
    for code in ("PRE_OPEN", "MARKET_HOURS", "AFTER_CLOSE"):
        assert code in g["definition"], code
    assert "prices have moved since - check the live price before ordering" in g["definition"]
    assert "NORMAL" in g["definition"] and g["example"].startswith("Illustration")
    # read from the real file only (never shown from SAMPLE data), and listed as a Today read in the contract
    assert "var v = S.mode !== 'sample' && S.real ? S.real.actions_valid_from : null;" in APP
    assert "actions_valid_from" in CONTRACT["x-website-reads"]["Today"]
    vf = CONTRACT["properties"]["actions_valid_from"]
    assert vf["properties"]["reason"]["enum"] == ["PRE_OPEN", "MARKET_HOURS", "AFTER_CLOSE"]
    assert {"signal_close", "note"} <= set(vf["required"])
    assert "actions_valid_from" not in CONTRACT["required"]                       # additive: 2.1 stays 2.1


# ---------------- batch 2 of the audit of 9 Dec 2026 (website correctness and its safety net) ----------------
import datetime as _dt

INDEX_HTML = (SITE / "index.html").read_text(encoding="utf-8")
CI_YML = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
PW_CHECK = (SITE / "tests" / "playwright_check.py").read_text(encoding="utf-8")


def test_cost_convention_vectors_match_an_independent_python_calculation():
    """WEB-01: P&L, value and the entry stop all come from ONE pair. Hand values from the findings file:
    100 @ 520 before a 1->5 split, close 186.94 = 500 x 186.94 vs Rs 52,000 = +79.75%, stop 104 x 0.82 = 85.28
    (the page showed -64.05% and, for the broker's 500 @ 104, a stop of 17.06)."""
    by = {v["id"]: v for v in V["cost_convention"]}
    assert list(by) == [f"CC{i}" for i in range(1, 8)]
    for v in V["cost_convention"]:
        h, e = v["holding"], v["expect"]
        status, _f, entry, qty = _py_cost_basis(h, v["row"])
        assert status == e["status"] and (entry is not None) is e["ok"], v["id"]
        assert h["quantity"] * h["avg_cost"] == e["cost"], v["id"]                # total paid never changes
        if not e["ok"]:
            assert e["quantity"] is None and e["value"] is None and e["triage"] == "NEEDS_DATA", v["id"]
            continue
        assert qty == e["quantity"] and math.isclose(entry, e["avg_cost"], abs_tol=1e-9), v["id"]
        assert math.isclose(qty * entry, e["cost"], abs_tol=1e-6), v["id"]         # the adjusted pair keeps the total
        value = qty * v["close"]
        assert math.isclose(value, e["value"], abs_tol=0.01) and math.isclose(value - e["cost"], e["pnl"], abs_tol=0.01), v["id"]
        assert math.isclose((value / e["cost"] - 1) * 100, e["pnl_pct"], abs_tol=0.005), v["id"]
        stop = entry * (1 - v["rules"]["stop_loss_from_entry_pct"] / 100)
        assert round(stop, 2) == e["entry_stop"] and (v["close"] <= stop + 1e-9) is e["entry_hit"], v["id"]
    # the two ways of writing the same position give the same numbers
    for k in ("quantity", "avg_cost", "cost", "value", "pnl", "pnl_pct", "entry_stop", "entry_hit", "triage"):
        assert by["CC1"]["expect"][k] == by["CC2"]["expect"][k], k
    assert (by["CC1"]["expect"]["pnl_pct"], by["CC1"]["expect"]["entry_stop"]) == (79.75, 85.28)
    assert (by["CC3"]["expect"]["quantity"], by["CC3"]["expect"]["value"], by["CC3"]["expect"]["pnl_pct"]) == (20, 32014, 6.71)
    assert by["CC4"]["expect"]["pnl_pct"] == -64.05 and "cost_basis" not in by["CC4"]["holding"]   # the wrong reading, flagged
    # one helper is the only place the pair is made, and every calculation goes through it
    assert CORE.count("function position(holding, row)") == 1
    assert "var pos = position(holding, row);" in CORE and "var pos = position(holding, opts.row);" in CORE
    assert "it.pos = W.position(h, it.row);" in APP and "it.pos.quantity * it.close" in APP
    assert "h.quantity * it.close" not in APP, "a value computed from the raw file quantity is back"


def test_holdings_csv_optional_columns_are_documented_on_the_page_and_in_the_glossary():
    assert "var OPTIONAL_HOLDINGS_COLUMNS = ['cost_basis', 'mf_kind', 'algo_strategy', 'cost_basis_checked', 'account', 'dividends'];" in CORE
    # RN-6 (G077): the demat account label (FIFO per demat)
    assert "<code>account</code>" in INDEX_HTML and "demat_account_column" in GLOSSARY
    # G134 (B2-3): the cost-basis-checked mark for a lot bought before an adjusted demerger
    assert "<code>cost_basis_checked</code>" in INDEX_HTML and "cost_basis_checked_column" in GLOSSARY
    # audit batch 5: the optional mark for an algo position (blank = not an algo position)
    assert "<code>algo_strategy</code>" in INDEX_HTML and "algo_strategy_column" in GLOSSARY
    assert "Blank (the default) = not an algo position" in GLOSSARY["algo_strategy_column"]["definition"]
    assert "var COST_BASIS_VALUES = { broker_adjusted: 1, original: 1 };" in CORE and "var MF_KINDS = { equity: 1, debt: 1, liquid: 1, commodity: 1 };" in CORE
    for term in ("cost_basis_convention", "weight_base", "mf_kind", "trail_partial", "rank_exit_pending"):
        assert term in GLOSSARY, term
    g = GLOSSARY["cost_basis_convention"]["definition"]
    assert "broker_adjusted (the default" in g and "never multiplied" in g and "original" in g
    assert "as your broker shows them today" in INDEX_HTML and "<code>cost_basis</code>" in INDEX_HTML and "<code>mf_kind</code>" in INDEX_HTML
    assert "tm('cost_basis_convention')" in APP and "tm('weight_base')" in APP and 'id="pfConventions"' in INDEX_HTML
    assert "stocks + equity funds" in GLOSSARY["weight_base"]["definition"].lower() and "at cost" in GLOSSARY["weight_base"]["definition"]


def _py_freshness(latest, today):
    """Independent restatement of wealth_core.js freshnessView (WEB-02). -> (stale, fresh_because, expected_close)"""
    if latest is None:
        return True, None, None
    d = _dt.date.fromisoformat(today)
    prev = d - _dt.timedelta(days=1)
    while prev.weekday() >= 5:
        prev -= _dt.timedelta(days=1)
    asof, stale = latest["data_asof"], False
    if latest["freshness"]["is_stale"] or asof < latest["pipeline_status"]["expected_session"]:
        stale = True
    vf = latest.get("actions_valid_from")
    if latest["generated_at_ist"][:10] == today:
        because = "GENERATED_TODAY"
    elif vf and vf["session_date"] >= today:
        because = "VALID_FOR_SESSION"
    elif asof >= prev.isoformat():
        because = "LAST_SESSION_CLOSE"
    else:
        because, stale = None, True
    return stale, because, prev.isoformat()


def test_freshness_vectors_match_python_and_the_page_uses_the_pure_function():
    ids = [v["id"] for v in V["freshness"]]
    assert {"FV1", "FV2", "FV3", "FV4"} <= set(ids)          # evening->morning, weekly->Monday, two sessions old, missing
    for v in V["freshness"]:
        stale, because, expected = _py_freshness(v["latest"], v["now"])
        e = v["expect"]
        assert stale is e["stale"], v["id"]
        if "fresh_because" in e:
            assert because == e["fresh_because"], v["id"]
        if "expected_close" in e:
            assert expected == e["expected_close"], v["id"]
    by = {v["id"]: v["expect"] for v in V["freshness"]}
    assert by["FV1"]["stale"] is False and by["FV2"]["stale"] is False and by["FV3"]["stale"] is True and by["FV4"]["stale"] is True
    fresh = APP.split("function freshness()")[1].split("function weeklyCheck()")[0]
    assert "W.freshnessView(S.real, nowIst(), { loadError: S.realErr, times: S.times })" in fresh          # 09-11: the IST day AND time
    assert "gen !== today" not in APP, "the old 'not generated today = stale' rule is back"
    assert "function freshnessView(latest, nowIst, opts)" in CORE and "freshnessView: freshnessView" in CORE


def test_today_test_hook_is_local_only():
    """WEB-15: ?today=YYYY-MM-DD is honoured only on localhost / 127.0.0.1 / file:, never on the deployed site."""
    assert "var TEST_HOOK = location.protocol === 'file:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1';" in APP
    assert "var q = TEST_HOOK ? /[?&]today=(\\d{4}-\\d{2}-\\d{2})/.exec(location.search) : null;" in APP
    assert APP.count("today=(") == 1 and "if (q && W.isDate(q[1])) return q[1];" in APP
    assert 'host="127.0.0.2"' in PW_CHECK and "?today= test hook honoured" in PW_CHECK


def test_dates_vectors_match_python():
    for d in V["dates"]:
        try:
            ok = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d["s"])) and _dt.date.fromisoformat(d["s"]) is not None
        except ValueError:
            ok = False
        assert ok is d["valid"], d["s"]
    assert {"s": "2026-02-30", "valid": False} in V["dates"]


def test_weight_base_exemption_and_exposure_vectors_match_python():
    for v in V["portfolio_totals"]:                         # WEB-08
        e = v["expect"]
        in_base = [r["type"] == "STOCK" or (r["type"] == "MF" and r.get("mf_kind") not in ("debt", "liquid")) for r in v["rows"]]
        counted = [r["value"] if r["value"] is not None else r["cost"] for r in v["rows"]]
        base = sum(c for c, b in zip(counted, in_base) if b)
        assert sum(counted) == e["total"] and base == e["weight_base"] and sum(counted) - base == e["outside_base"], v["id"]
        assert sum(r["cost"] for r in v["rows"]) == e["cost"], v["id"]
        priced = [r for r in v["rows"] if r["value"] is not None]
        pnl = sum(r["value"] - r["cost"] for r in priced)
        assert pnl == e["pnl"] and math.isclose(pnl / sum(r["cost"] for r in priced) * 100, e["pnl_pct"], abs_tol=1e-4), v["id"]
        assert (len(v["rows"]) - len(priced), sum(r["cost"] for r in v["rows"] if r["value"] is None)) == (e["unpriced_count"], e["unpriced_cost"])
        for c, b, w in zip(counted, in_base, e["weights"]):
            assert (w is None) if not b else math.isclose(c / base * 100, w, abs_tol=1e-4), v["id"]
    pt1 = V["portfolio_totals"][0]
    assert math.isclose(100200 / (100200 + 899800) * 100, 10.02) and pt1["expect"]["weights"][0] == 8.35   # the false TRIM
    for v in V["ltcg_exemption"]:                           # WEB-13
        left, shares = max(0, v["exemption_left"] or 0), []
        start = left
        for r in v["rows"]:
            take = min(left, r["gain"]) if r["term"] == "LONG_TERM" and r["gain"] > 0 else 0
            left -= take
            shares.append(take)
        assert v["expect"] == {"shares": shares, "available": start, "used": start - left, "unused": left}, v["id"]
        assert sum(v["expect"]["shares"]) <= start                                  # never the full amount to every holding
    for v in V["algo_exposure"]:                            # WEB-10
        if v["expect"] is None:
            assert not v["max_weight_pct"]
            continue
        n, w, m = v["signals"], v["max_weight_pct"], v["max_positions"]
        fits = math.floor(100 / w + 1e-9)
        k = min(n, min(m, fits) if m else fits)
        assert v["expect"] == {"total_pct": n * w, "fits": fits, "choose_at_most": k, "chosen_pct": k * w,
                               "over_capital": n * w > 100, "limited_by": "YOUR_LIMIT" if m and m < fits else "CAPITAL"}, v["id"]
    assert "W.portfolioTotals(items.map(" in APP and "W.allocateLtcgExemption(items.map(" in APP and "W.algoExposure(tickets.length" in APP
    assert "ltcgExemptionRemaining: exempt }" not in APP, "the full exemption is passed to every holding again"


def test_rank_exit_is_weekly_on_the_page():
    """WEB-07: D22a is a weekly rule (engine/decision/rules.py). The page reads the file's weekly_check."""
    assert "st.engine_mode ? st.engine_mode.weekly_check === true : null" in APP and "weeklyCheck: weekly" in APP
    assert "if (worse && ctx.weeklyCheck !== true && !kept) {" in CORE and "code: 'RANK_EXIT_PENDING', rule: 'D22a', severity: 'WATCH'" in CORE
    assert "RANK_EXIT_PENDING: 'rank_exit_pending'" in APP
    pipe = (ROOT / "engine" / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert '"weekly_check": weekly' in pipe and "weekly = cal.is_week_end_session(asof, holidays)" in pipe
    assert "weekly_check" in CONTRACT["properties"]["pipeline_status"]["properties"]["sources"]["description"]
    assert "pipeline_status.sources.engine_mode.weekly_check" in CONTRACT["x-website-reads"]["My Portfolio"]


def test_papers_and_sentence_vectors_and_the_today_tile():
    for v in V["papers_summary"]:                            # WEB-14
        st = [p["status"] for p in v["papers"]]
        read, partial = st.count("READ"), st.count("PARTIAL")
        assert v["expect"]["all_read"] is (bool(st) and read == len(st))
        if st and partial and not read:
            assert v["expect"]["headline"] == f"{partial} partly read"
        if st and read == len(st):
            assert v["expect"]["headline"] == f"{read} of {len(st)}"
    assert V["papers_summary"][0]["expect"]["headline"] == "4 partly read"          # never "4 of 4" for four PARTIAL papers
    assert "W.papersSummary(np.v.papers)" in APP and "read + ' of 4'" not in APP
    for v in V["sentence_end"]:
        t = v["text"].strip()
        if t and t[-1] in ".!?)":
            assert v["expect"] == t
        elif t:
            assert v["expect"].endswith((".", " ...")) and v["expect"].rstrip(" .").rstrip() in t
    assert "esc(W.sentenceEnd(v.summary))" in APP
    # red-flag rows render their own https link; a row without a level cannot crash the list (WEB-14, WEB-21)
    assert "var verify = /^https:\\/\\//.test(f.link || '')" in APP and "f.level.toLowerCase()" not in APP
    assert "try { S.stock = decodeURIComponent(h[1]); } catch (e) { S.stock = h[1]; }" in APP


def test_no_typed_carry_forward_years_and_planner_words():
    """WEB-19: the carry-forward period comes from tax_constants; planner warnings are shown in plain words."""
    assert "forward 8 years" not in CORE and "lossCarryForwardYears: num(tcv(tc, 'loss_carry_forward_years'))" in CORE
    assert "lossCarryForwardYears: T.tax.lossCarryForwardYears" in APP
    tv8 = next(t for t in V["triage"] if t["id"] == "TV8")
    years = V["constants"]["2026-12-04"]["values"]["loss_carry_forward_years"]["value"]
    assert tv8["args"]["opts"]["tax"]["lossCarryForwardYears"] == years
    assert tv8["expect"]["harvest_math_includes"] == f"carries forward {years} years"
    assert "{tax:loss_carry_forward_years}" in GLOSSARY["harvest_value"]["definition"]
    assert "function planWarning(code)" in APP and "esc(a.warnings.join(', '))" not in APP
    for code in re.findall(r"warnings\.push\('([A-Z_]+)'\)", CORE):
        assert f"{code}:" in APP.split("var PLAN_WARNING_WORDS = {")[1].split("function planWarning")[0], f"{code}: no plain words"


def test_d13_wording_the_backtest_is_a_quality_score_not_a_lock():
    """WEB-12 with D13 as reworded on 9 Dec 2026: Jay decides his own real-money amounts; nothing on the site
    says or enforces "real money only after a backtest PASS"."""
    assert "satellite_backtest_pass" not in CORE and "SATELLITE_BLOCKED_NO_BACKTEST_PASS" not in CORE + APP
    assert "satellite_backtest_pass" not in (DATA / "sample_profile_SYNTHETIC.json").read_text(encoding="utf-8")
    for text in (INDEX_HTML, json.dumps(GLOSSARY)):
        assert not re.search(r"only after a backtest PASS|Blocked unless the backtest|no real money goes to the stock model", text)
    assert "not a lock" in INDEX_HTML and "not a lock" in GLOSSARY["satellite"]["definition"] and "not a lock" in APP
    assert "staged_plan" in GLOSSARY and "tm('staged_plan')" in APP and "var SATELLITE_STAGE_PCT = 25;" in CORE
    assert "var SATELLITE_DEFAULT_CAP_PCT = 20;" in CORE and "satellite_cap_pct" in GLOSSARY["satellite"]["definition"]


def test_stale_wording_is_gone():
    """WEB-12, D215: lists are published by 09:00 IST, before the market opens; quality = NSE Indices quality lists; pledge is a
    red flag, not a gate; magazines are read too."""
    site_text = INDEX_HTML + APP + json.dumps(GLOSSARY)
    for old in ("before the 9:15 AM NSE open", "Before the 9:15 AM", "before 9:15 AM", "Before the 9:15 AM open", "by 07:30", "07:30 job",
                "cash conversion", "no promoter pledge", "Any promoter pledge blocks a buy", "all four papers every morning",
                "the four papers you upload", "generated today (IST).", "real 6-stock list", "preview what Step 3 will fill in"):
        assert old not in site_text, old
    assert INDEX_HTML.count("<span data-list-by>by 09:00 IST</span>") == 6 and "[data-list-by]" in APP      # the switch reaches every place
    assert not re.search(r"10:[34]0", INDEX_HTML) and "before the market opens" in GLOSSARY["data_asof"]["definition"]
    assert "NSE Indices' quality lists" in INDEX_HTML and "magazine" in INDEX_HTML
    assert "pledge_increase" in GLOSSARY["pledge_gate"]["definition"] and "not a required input" in GLOSSARY["pledge_gate"]["definition"]
    assert "generated today" not in GLOSSARY["stale_data"]["definition"].replace("NOT stale", "")
    assert "A file that was simply generated yesterday evening" in GLOSSARY["stale_data"]["definition"]


def test_store_incomplete_and_regime_reason_have_labels():
    """Batch 1 added the no-new-buys reason STORE_INCOMPLETE and regime.reason; the site explains both."""
    assert _code_term("STORE_INCOMPLETE") == "code_store_incomplete" and "code_store_incomplete" in GLOSSARY
    assert GLOSSARY["code_store_incomplete"]["title"] == "STORE_INCOMPLETE"
    assert '"STORE_INCOMPLETE"' in (ROOT / "engine" / "decision" / "pipeline.py").read_text(encoding="utf-8")
    assert "STORE_INCOMPLETE" in GLOSSARY["no_new_buys_reasons"]["definition"]
    assert "regime_reason" in GLOSSARY and APP.count("tm('regime_reason')") >= 2 and "esc(gv.reason)" in APP
    assert "reason" in CONTRACT["properties"]["regime"]["properties"]
    assert "STORE_INCOMPLETE" in CONTRACT["properties"]["freshness"]["properties"]["no_new_buys_reasons"]["description"]


def test_market_outlook_is_always_in_the_contract_and_the_dry_run(tmp_path):
    """WEB-05 engine side: the key is always written - the object, or null with a reason."""
    assert "market_outlook" in CONTRACT["required"] and CONTRACT["properties"]["market_outlook"]["type"] == ["object", "null"]
    assert CONTRACT["properties"]["market_outlook_reason"]["type"] == ["string", "null"]
    assert "market_outlook" in vlj.REQUIRED_2_1
    doc, _ = _dry_run(tmp_path, now="2026-12-07T07:30:00+05:30")
    assert "market_outlook" in doc and "market_outlook_reason" in doc
    assert (doc["market_outlook"] is None) != (doc["market_outlook_reason"] is None)
    # a file with a null outlook and its reason is valid; without the reason, or without the key, it is not
    none = dict(doc, market_outlook=None, market_outlook_reason="No market view in the papers of 2026-12-07 (test).")
    assert _contract_errors(none) == [] and vlj.validate(none, require_version="2.1") == []
    assert any("market_outlook_reason" in e for e in vlj.validate(dict(none, market_outlook_reason=None), require_version="2.1"))
    missing = {k: v for k, v in doc.items() if k != "market_outlook"}
    assert any("market_outlook" in e for e in vlj.validate(missing, require_version="2.1"))
    s = _load("sample_latest_2_1.json")
    assert s["market_outlook"] and s["market_outlook_reason"] is None


def test_phone_and_accessibility_fixes():
    """WEB-18: Help reachable on the phone, Algo Lab reachable from the bottom navigation, 24 px+ tap area for "i", no faded rows.
    D189 (UI-1): the bottom bar and the side menu hold the same four entries; Algo Lab and the other pages are links on More."""
    css = (SITE / "assets" / "app.css").read_text(encoding="utf-8")
    assert "#drawerOpen{display:none}" not in css.replace(" ", "") and ",#drawerOpen{display:none}" not in css
    assert "#drawerOpen .helpq{display:inline}" in css
    nav = INDEX_HTML.split('<nav class="mobile-nav"')[1].split("</nav>")[0]
    side = INDEX_HTML.split('<nav aria-label="Pages">')[1].split("</nav>")[0]
    for menu in (nav, side):
        assert re.findall(r'data-go="(\w+)"', menu) == ["today", "portfolio", "stock", "more"]
    more = APP.split("  function renderMore() {")[1].split("\n  }\n")[0]
    assert re.findall(r"\['(\w+)', (?:'|n )", more) == ["experts", "rankings", "performance", "algo", "learn"]
    assert "['algo', 'Algo Lab', 'Research only, nothing to act on.']" in more
    assert 'href="#/planner"' in INDEX_HTML.split('id="page-portfolio"')[1].split("</section>")[0]
    pages = set(re.findall(r'<section class="page" id="page-(\w+)"', INDEX_HTML))
    assert pages == {"today", "portfolio", "planner", "rankings", "algo", "stock", "experts", "performance", "learn", "more"}
    assert ".ibtn:after{content:'';position:absolute;left:-5px;top:-5px;width:26px;height:26px" in css       # 26 x 26 px tap area
    assert ".algo-info{opacity" not in css and ".algo-info td{background:" in css


def test_ci_runs_the_website_safety_net():
    """WEB-04: CI runs the node tests and the browser check, with a pinned Playwright, only when the website, its
    contract or the 2.1 writer changed; the browser check asserts rendered numbers."""
    job = CI_YML.split("\n  website:\n")[1].split("\n  live-check:\n")[0]
    assert "node --test website/tests/test_wealth_core.mjs" in job
    assert "python engine/run_daily.py --dry-run" in job
    assert "python website/tests/playwright_check.py --latest engine/reports/latest_dry_run.json" in job
    assert re.search(r"pip install -q playwright==\d+\.\d+\.\d+( axe-playwright-python==0\.1\.10)?\n", job), "Playwright must be pinned"
    assert "python -m playwright install --with-deps --only-shell chromium" in job
    assert (r"'^(website/|engine/decision/(latest21|todays_list)\.py$|engine/validate_latest_json\.py$|"
            r"\.github/workflows/ci\.yml$)'") in job
    assert job.count("if: steps.changed.outputs.run == 'true'") == 5
    # OH-1: pinned by SHA, tag as comment. Q1 audit I3 (17 Dec 2026): compare action NAMES only, so a Dependabot
    # version bump (#145) is not red by design; test_workflows_pinned checks every pin's SHA + tag shape.
    uses = {u.split("@")[0] for u in re.findall(r"uses: (\S+@[0-9a-f]{40}) # v\d\S*", CI_YML)}
    # G116 (B2-1): job record uploads two small artifacts with the upload action already used by benchmarks_weekly.yml
    assert uses == {"actions/checkout", "actions/setup-python", "actions/upload-artifact"} and len(re.findall(r"uses: ", CI_YML)) == len(re.findall(r"uses: \S+@[0-9a-f]{40} # v\d", CI_YML)), "no new third-party action"
    assert "contents: read" in job and "secrets." not in job
    # the browser check: rendered numbers, scenarios, and every vector group inside the page
    assert "def expected_sample_tiles()" in PW_CHECK and "rendered numbers: My Portfolio tiles" in PW_CHECK
    assert "def extra_scenarios(" in PW_CHECK and "BAD_TEXT" in PW_CHECK
    # AS-72: the page runs the node test file itself, so every group that file runs also runs in the browser
    assert "page.evaluate(*vector_run())" in PW_CHECK
    mjs = (SITE / "tests" / "test_wealth_core.mjs").read_text(encoding="utf-8")
    assert [g for g in V if g != "_about" and not re.search(rf"\bV\.{g}\b", mjs)] == []
    for group in ("algo_sizing", "cost_convention", "freshness", "portfolio_totals", "ltcg_exemption", "algo_exposure", "dates"):
        assert group in V, group


# ---------------- MB-4: the Performance page (G048, G049, G057, G047 page part, G051 page lines) ----------------
# app.js runs in a node vm with a stub DOM (document still "loading", so the page never starts) and its read-only
# test hook window.MM.perf renders the two Performance blocks from data, as the page does.
_PERF_HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const ctx = { window: { WealthCore: {}, MMHelp: {} }, document: { readyState: 'loading', addEventListener() {} },
  location: { protocol: 'https:', hostname: 'site.invalid', search: '' }, console };
vm.createContext(ctx);
if (process.argv[3]) vm.runInContext(fs.readFileSync(process.argv[3], 'utf8'), ctx);   // G250: the real WealthCore
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const arg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
process.stdout.write(ctx.window.MM.perf[arg.fn](arg.data));
"""


def _perf_html(fn, data, tmp_path, core=False):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node not available")
    arg = tmp_path / f"{fn}.json"
    arg.write_text(json.dumps({"fn": fn, "data": data}), encoding="utf-8")
    r = subprocess.run([node, "-e", _PERF_HARNESS, str(SITE / "assets" / "app.js"), str(arg)]
                       + ([str(SITE / "assets" / "wealth_core.js")] if core else []),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_performance_table_renders_years(tmp_path):
    """G049 + G048 + G057 + BA-3 on the committed performance_evidence.json: the per-year table (first and last
    year PARTIAL with their dates), the your-execution line beside the next-open verdict, Sharpe and Sortino, the
    in-sample label of the last 12 months, the verdict as it is and the setup-grade split (G250)."""
    d = _load("performance_evidence.json")
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    for r in d["per_year_returns"]["rows"]:
        assert f">{r['year']}<" in h
        assert r["from"] in h and r["to"] in h
    assert h.count(">PARTIAL<") == sum(1 for r in d["per_year_returns"]["rows"] if r["partial"])
    assert "Your execution" in h and "average price" in h and "next open" in h
    assert "Sortino" in h and "Sharpe" in h
    assert "not unseen data" in h and "in-sample" in h
    assert "Backtest verdict: FAIL [criterion 1]" in h and d["report"] in h and d["step5_audit"] in h   # 22 Dec re-run
    assert "after costs and tax" in h and "after costs, before tax" in h
    assert "Newer re-run" not in h                                    # the superseded hand block is gone (G250)
    # G250: the setup-grade split of the history replay (family 8, check (2) sector) - one row per grade
    assert 'id="perfGradeSplitReplay"' in h and "Setup grade split - history replay" in h
    for g in ("A+", "B", "WATCH"):
        assert f"<b>{g}</b>" in h and f">{d['setup_grade_split']['grades'][g]['trades']}<" in h
    assert "not yet" in h and "not in this file" not in h.split('id="perfGradeSplitReplay"')[1][:400]
    assert "long-history" in h.lower()
    # nothing missing turns into a number or into 'undefined'
    assert "undefined" not in h and "NaN" not in h and "[object Object]" not in h


def test_performance_says_what_costs_the_numbers_are_after_g144(tmp_path):
    """RN-4 (G144, S1): the Performance evidence block says the model lines are after all costs with the slippage
    status, and shows the yearly cost-drag line; a file built before RN-4 says MISSING, never a silent number."""
    d = copy.deepcopy(_load("performance_evidence.json"))
    d.pop("costs", None)
    d.pop("cost_drag", None)
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert 'id="perfCosts"' in h and "does not say which costs" in h and 'id="perfCostDrag"' in h
    d["costs"] = {"costs": "net", "slippage_status": "ASSUMPTION",
                  "label": "after all costs - brokerage, STT, exchange charge, SEBI fee, stamp duty, GST, DP charge "
                           "and slippage (engine/config/costs_tax.json); slippage = assumption"}
    d["cost_drag"] = {"status": "ok", "basis": "basis text", "rows": [{"year": 2024, "cost_drag_pct": 0.6},
                                                                      {"year": 2025, "cost_drag_pct": None}]}
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert "after all costs" in h and "slippage = assumption" in h
    assert "2024 0.60%" in h and "2025 n/a" in h and "basis text" in h
    assert "undefined" not in h and "NaN" not in h and "[object Object]" not in h


_CLOCK_SYNTHETIC = {   # SYNTHETIC block in the shape engine/decision/paper_clock.py publishes (MB-3); not real data
    "schema": "paper-clock-1", "status": "RUNNING", "start_session": "2026-12-14", "asof": "2026-12-16",
    "start_rule": "rule text", "sessions": 3, "last_session": "2026-12-16", "note": "note text",
    "research_variants": [{"id": f"V{i}_X", "family": i, "name": f"Variant {i}", "registered_on": "2026-12-16",
                           "status": "REGISTERED", "mark_status": "MISSING", "return_since_start_pct": None,
                           "reason": "the variant's own replay from its registration date is plan item RN-2 (not built yet)"}
                          for i in range(1, 6)],
    "research_variants_note": "Five pre-registered research variants.",
    "ledger_fills": {"out_of_date_cost": {"count": 2, "last_date": "2026-12-15"},
                     "estimated_demerger": {"count": 1, "last_date": "2026-12-16", "symbols": ["SYNTHA"]}},
    "lines": [
        {"key": "MODEL PAPER LEDGER", "label": "Model paper ledger (pre-tax, after costs)", "glossary": "paper_clock",
         "return_since_start_pct": 1.25, "status": "ok", "reason": None},
        {"key": "NIFTY 50 TRI", "label": "NIFTY 50 TRI", "glossary": "nifty50_tri", "return_since_start_pct": None,
         "status": "MISSING", "reason": "official level missing"},
        {"key": "MODEL PAPER LEDGER AFTER TAX", "glossary": "paper_clock",
         "label": "Model paper ledger after investor tax (if redeemed at this close)",
         "return_since_start_pct": 0.75, "status": "ok", "reason": None, "flags": ["DIVIDEND_SURCHARGE_CAP_NOT_SOURCED"]},
        {"key": "SHADOW 50/50 MOMENTUM 30 + QUALITY 30 TRI", "glossary": "index_fund_shadow",
         "label": "Index-fund tax shadow, 50/50 Momentum 30 + Quality 30 funds (D39 test 2 comparator)",
         "return_since_start_pct": None, "status": "NOT_COMPUTED", "reason": "fund costs not filled (G050)"}],
    "marks": [{"months": 12, "due_on_or_after": "2027-12-14", "session": None, "state": "NOT_REACHED"},
              {"months": 24, "due_on_or_after": "2028-12-14", "session": None, "state": "NOT_REACHED"}],
    "reason": None}


def test_performance_page_shows_the_after_tax_line_the_pair_fills_and_variants(tmp_path):
    """G047 page part + G063 page part + G053: the clock block shows each line with its tax basis, the model
    after-tax line and its flags, the Momentum 30 + Quality 30 pair shadow line (NOT COMPUTED with its reason),
    the ledger_fills counts and every registered variant with mark MISSING and RN-2. The fields read are the ones
    paper_clock.py writes."""
    src = (ROOT / "engine" / "decision" / "paper_clock.py").read_text(encoding="utf-8")
    for k in ("ledger_fills", "out_of_date_cost", "estimated_demerger", "mark_status", "registered_on",
              "MODEL PAPER LEDGER AFTER TAX", "SHADOW 50/50 MOMENTUM 30 + QUALITY 30 TRI"):
        assert k in src, k
    h = _perf_html("clockHtml", _CLOCK_SYNTHETIC, tmp_path)
    assert "after investor tax" in h and "DIVIDEND_SURCHARGE_CAP_NOT_SOURCED" in h
    assert "Momentum 30 + Quality 30 funds" in h and "NOT COMPUTED" in h and "fund costs not filled (G050)" in h
    assert "pre-tax, after costs" in h and "after costs and investor tax" in h and "index level" in h
    assert "out-of-date cost constant: 2" in h and "2026-12-15" in h and "SYNTHA" in h
    for i in range(1, 6):
        assert f"V{i}_X" in h and f"Variant {i}" in h
    assert h.count(">MISSING<") >= 6 and "RN-2" in h
    assert "[object Object]" not in h and "undefined" not in h
    # a clock that has not started still shows the variants and the fill counts; odd shapes never break the page
    ns = dict(_CLOCK_SYNTHETIC, status="NOT_STARTED", reason="not started yet", lines=None, marks=None)
    h = _perf_html("clockHtml", ns, tmp_path)
    assert "NOT STARTED" in h and "not started yet" in h and "V5_X" in h and "out-of-date cost constant: 2" in h
    old = dict(_CLOCK_SYNTHETIC, research_variants=["V1 old text"], ledger_fills=None)
    h = _perf_html("clockHtml", old, tmp_path)
    assert "V1 old text" in h and "not in this file" in h and "[object Object]" not in h
    assert _perf_html("clockHtml", None, tmp_path).count("not in this file") == 1
    # DH-2 (lead fix): RN-2 publishes a computed mark with mark_status RUNNING (never "ok"): the number is shown, labelled
    # research only; NOT_STARTED / MISSING keep the pill and the reason.
    run = dict(_CLOCK_SYNTHETIC, research_variants=[
        {"id": "V1_RUN", "name": "Running variant", "registered_on": "2026-12-16", "status": "REGISTERED",
         "mark_status": "RUNNING", "return_since_start_pct": 1.23, "reason": None},
        {"id": "V2_NS", "name": "Not started", "registered_on": "2026-12-16", "status": "REGISTERED",
         "mark_status": "NOT_STARTED", "return_since_start_pct": None, "reason": "clock not started"},
        {"id": "V3_OLD", "name": "Old ok", "registered_on": "2026-12-16", "status": "REGISTERED",
         "mark_status": "ok", "return_since_start_pct": -0.5, "reason": None},
        {"id": "V4_BAD", "name": "Running without a number", "registered_on": "2026-12-16", "status": "REGISTERED",
         "mark_status": "RUNNING", "return_since_start_pct": None, "reason": "no mark yet"}])
    h = _perf_html("clockHtml", run, tmp_path)
    assert "1.23%" in h and "-0.50%" in h and h.count("research only</small>") == 2
    assert ">NOT STARTED<" in h and "clock not started" in h
    assert ">RUNNING<" in h and "no mark yet" in h
    assert "not published" in _perf_html("evidenceHtml", {"missing": True}, tmp_path)


def test_a_broken_performance_file_never_breaks_the_page(tmp_path):
    """Lead review rule: a display-only block that meets a malformed file says so and the rest of the page still
    renders (the builders never throw)."""
    bad = {"schema": "performance-evidence-1.0", "rows": 5, "per_year_returns": {"rows": "x"}, "latest_rerun": 7}
    h = _perf_html("evidenceHtml", bad, tmp_path)
    assert "could not be shown" in h
    h = _perf_html("clockHtml", {"status": "RUNNING", "lines": 3, "marks": "x", "research_variants": 9}, tmp_path)
    assert "could not be shown" in h


# ---------------- DH-2: order helpers on the Today BUY rows (G146, G149 info line, G150, G151 / S15) ----------------
# The read-only hook window.MM.today.buyHelpers(row, ctx) returns the helper HTML the BUY row shows (display only).
_TODAY_HARNESS = _PERF_HARNESS.replace("ctx.window.MM.perf[arg.fn](arg.data)", "ctx.window.MM.today[arg.fn](arg.data.row, arg.data.ctx)")


def _today_html(fn, row, ctx, tmp_path):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node not available")
    arg = tmp_path / f"{fn}.json"
    arg.write_text(json.dumps({"fn": fn, "data": {"row": row, "ctx": ctx}}), encoding="utf-8")
    # RN-5: node reads wealth_core.js itself - the file inlined into the -e argument passed Linux's 128 KiB limit for
    # one argument (MAX_ARG_STRLEN) once wealth_core.js grew past about 128 kB ("Argument list too long")
    wc = json.dumps(str(SITE / "assets" / "wealth_core.js"))
    harness = _TODAY_HARNESS.replace("vm.createContext(ctx);", "vm.createContext(ctx); vm.runInContext(fs.readFileSync(" + wc + ", 'utf8'), ctx);")
    r = subprocess.run([node, "-e", harness, str(SITE / "assets" / "app.js"), str(arg)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


_RULES = {"stop_loss_from_entry_pct": 18, "stop_loss_from_high_pct": 20, "trim_above_weight_pct": 10}
# AR-W01 (Check 2, D39 / D115 (5)): a BUY quantity shows only while latest.json switch_on is MET (tests 1-3 MET)
_SW_MET = {"status": "MET", "tests": [{"id": 1, "status": "MET"}, {"id": 2, "status": "MET"}, {"id": 3, "status": "MET"}]}


def test_buy_row_has_chart_link_nse_link_and_gtt_numbers(tmp_path):
    """G146 + G150: every BUY row links to its Stock detail chart and to NSE's own quote page (symbol URL-encoded,
    opened by Jay, never fetched); it shows the buy limit and the stop trigger with a copy button, marked 'check the
    live price first' without a live price; the S6 chart stop is an information line that says 'not available' while
    latest.json has no daily lows or ATR; no broker link, no order."""
    row = {"symbol": "M&M", "close": 100.0, "close_asof": "2026-12-04"}
    h = _today_html("buyHelpers", row, {"rules": _RULES, "live": None, "prev_close": 100.0, "tc": None, "sizing": None}, tmp_path)
    assert 'href="#/stock/M%26M"' in h
    assert 'href="https://www.nseindia.com/get-quotes/equity?symbol=M%26M"' in h and 'rel="noopener noreferrer"' in h
    assert "102.50" in h and "84.05" in h and "check the live price first" in h
    assert 'data-copy="' in h and "tick size not loaded" in h
    assert "Chart stop" in h and "not available" in h and "the rule stop stays 18% / 20% (D22b)" in h
    for bad in ("kite.", "zerodha.com/", "upstox", "groww", "login", "undefined", "NaN", "[object Object]"):
        assert bad not in h.lower() if bad == "login" else bad not in h, bad


def test_buy_row_shows_the_risk_sized_quantity_with_its_cap(tmp_path):
    """G151 / S15: with a capital (the planner stock-model amount, browser only) the row shows the quantity, the rupee
    risk, the % of capital and which limit bit; without one it says what is missing."""
    row = {"symbol": "SYN_A", "close": 100.0, "close_asof": "2026-12-04"}
    ctx = {"rules": _RULES, "live": 101.0, "prev_close": 100.0, "tc": None, "switch_on": _SW_MET,
           "sizing": {"capital": 1000000, "risk_pct": 1, "max_stock_pct": None, "d22d_cap_pct": 10, "free_cash": None}}
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert ">547<" in h and "9,993.69" in h and "5.55%" in h and "risk" in h.lower()
    ctx["sizing"]["max_stock_pct"] = 4
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert ">394<" in h and "your per-stock cap" in h
    ctx["sizing"] = {"capital": None, "risk_pct": 1, "d22d_cap_pct": 10}
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert "no quantity" in h.lower() and "undefined" not in h


def test_stock_detail_monthly_view_from_the_published_year(tmp_path):
    """G146: the Stock detail chart gets a daily / monthly switch; the monthly view is built from the published
    ~1 year of daily closes (last trading day of each month, the running month marked partial); the 5-year high and
    5 years of monthly closes are 'not available' until latest.json publishes them (no engine field added here)."""
    import datetime as _dt
    d, dates = _dt.date(2025, 12, 1), []
    while d <= _dt.date(2026, 12, 4):
        if d.weekday() < 5:
            dates.append(d.isoformat())
        d += _dt.timedelta(days=1)
    hist = {"dates": dates, "closes": {"SYN_A": [100 + i * 0.5 for i in range(len(dates))]}}
    h = _today_html("monthlyChart", {"symbol": "SYN_A"}, {"history": hist}, tmp_path)
    assert "<svg" in h and "2026-11" in h and "partial" in h
    assert "10-month average" in h and "5-year high" in h and "not available" in h
    h = _today_html("monthlyChart", {"symbol": "NONE"}, {"history": hist}, tmp_path)
    assert "not in the data" in h and "<svg" not in h


def test_a_fault_in_the_order_helpers_never_breaks_the_list(tmp_path):
    """Lead review rule: the DH-2 helpers are display only - a malformed row or context gives a note in the cell,
    never an exception that would stop the Today list from rendering."""
    h = _today_html("buyHelpers", None, None, tmp_path)
    assert "could not be shown" in h
    h = _today_html("sizeHelper", None, {"rules": None, "sizing": {"capital": "x"}, "switch_on": _SW_MET}, tmp_path)
    assert "could not be shown" in h or "No quantity" in h
    h = _today_html("sizeHelper", None, {"rules": None, "sizing": {"capital": "x"}, "switch_on": [None]}, tmp_path)   # AR-W01
    assert "model only, 0% real money until switch-on (D39)" in h
    h = _today_html("buyHelpers", {"symbol": 7, "close": "n/a"}, {"rules": {}, "prev_close": None, "tc": {"values": 3}}, tmp_path)
    assert "GTT numbers not available" in h and "undefined" not in h
    assert "Not enough monthly closes to draw (INVALID_SERIES)" in _today_html("monthlyChart", {"symbol": "X"}, {"history": {"dates": 5, "closes": {"X": [1]}}}, tmp_path)
    h = _today_html("monthlyChart", {"symbol": "X"}, {"history": {"dates": ["2026-12-01"], "closes": {"X": [1, 2]}}}, tmp_path)
    assert "Not enough monthly closes" in h


# ---------------- Check 2 fixes (17 Dec 2026): AR-W01 ticket part, AR-W19, AR-W21, AR-W22 ----------------
_SW_TEXT = "model only, 0% real money until switch-on (D39)"


def test_buy_quantity_shows_only_while_switch_on_is_met(tmp_path):
    """AR-W01 (ticket part; D39, D115 (5)): while latest.json switch_on is not MET - NOT_MET, missing or malformed
    (fail closed) - the risk-sized quantity cell shows no quantity, only the model-only text; MET keeps the quantity."""
    row = {"symbol": "SYN_A", "close": 100.0, "close_asof": "2026-12-04"}
    sizing = {"capital": 1000000, "risk_pct": 1, "max_stock_pct": None, "d22d_cap_pct": 10, "free_cash": None}
    not_met = {"status": "NOT_MET", "tests": [{"id": 1, "status": "NOT_MET"}, {"id": 2, "status": "TOO_EARLY"}, {"id": 3, "status": "TOO_EARLY"}]}
    for sw in (not_met, None, "MET", {"status": "MET"}, {"status": "TOO_EARLY"}):
        ctx = {"rules": _RULES, "live": 101.0, "prev_close": 100.0, "tc": None, "sizing": sizing, "switch_on": sw}
        h = _today_html("sizeHelper", row, ctx, tmp_path)
        assert _SW_TEXT in h, (sw, h)
        assert ">547<" not in h and "share" not in h and "9,993.69" not in h, (sw, h)
    ctx = {"rules": _RULES, "live": 101.0, "prev_close": 100.0, "tc": None, "sizing": sizing, "switch_on": _SW_MET}
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert ">547<" in h and _SW_TEXT not in h
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "switch_on: sec('switch_on').v" in app, "the Today page passes the latest.json switch_on block to the helpers"


def test_a_present_but_invalid_max_stock_pct_gives_no_quantity_with_the_reason(tmp_path):
    """AR-W21 (D119 (4)): caps.max_stock_pct present but 0, negative or not a number -> no quantity and the reason;
    absent or null -> the D22d cap as before."""
    row = {"symbol": "SYN_A", "close": 100.0, "close_asof": "2026-12-04"}
    for bad in (0, -1, "abc"):
        ctx = {"rules": _RULES, "live": 101.0, "prev_close": 100.0, "tc": None, "switch_on": _SW_MET,
               "sizing": {"capital": 1000000, "risk_pct": 1, "max_stock_pct": bad, "d22d_cap_pct": 10, "free_cash": None}}
        h = _today_html("sizeHelper", row, ctx, tmp_path)
        assert "0 or invalid" in h and ">985<" not in h and ">547<" not in h, (bad, h)
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "max_stock_pct: W.profileMaxStockPct(p)" in app, "the raw profile value reaches riskQuantity (no silent null)"


def test_no_nse_quote_link_for_the_invented_sample_symbols(tmp_path):
    """AR-W22 (D119 (9)): in SAMPLE mode the BUY rows show no NSE quote link for the invented SMPL_ symbols; the
    chart link stays."""
    h = _today_html("buyHelpers", {"symbol": "SMPL_ALPHA", "close": 100.0}, {"rules": _RULES, "live": None, "prev_close": 100.0, "tc": None}, tmp_path)
    assert "nseindia" not in h and "NSE quote page" not in h
    assert 'href="#/stock/SMPL_ALPHA"' in h and "GTT numbers" in h
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "(W.nseQuoteUrl(w.symbol) ?" in app, "the Stock detail link is drawn only when nseQuoteUrl gives one"


def test_a_malformed_case_against_never_breaks_the_today_row(tmp_path):
    """AR-W19 (D111 (10), review rule): a malformed case_against / case_against_skipped (a string, an array with a
    null) shows a note in the Why cell and the rest of the row - the reason and the evidence - still renders."""
    ev = [{"layer": "QUANT", "rule": "D21", "text": "ranked 3", "source": "rank model", "asof": "2026-12-04"}]
    good = [{"code": "FALLBACK", "text": "Main risk: a broad market fall", "source": "D22b", "asof": "2026-12-04"}]
    for ca, sk in (("text", []), ([None], []), ([good[0], None], []), (good, "text"), (good, [None]), (5, {"x": 1})):
        h = _today_html("whyCell", {"reason": "Top-ranked SYN pick", "reasons": ev, "case_against": ca, "case_against_skipped": sk}, None, tmp_path)
        assert "Top-ranked SYN pick" in h and "ranked 3" in h, (ca, sk, h)
        assert "Case against could not be shown" in h, (ca, sk, h)
    h = _today_html("whyCell", {"reason": "R", "reasons": [], "case_against": good, "case_against_skipped": []}, None, tmp_path)
    assert "Main risk: a broad market fall" in h and "could not be shown" not in h


def test_glossary_size_by_risk_and_quote_link_match_dh2():
    """AR-G11 (D119 (9) (10)): the position_size_hint Formula line is the S15 risk sizing (not the old D21 weight
    rule) and says the ticket shows no quantity until switch-on (D39); the nse_quote_link text records the 16 Dec 2026
    check. glossary.json is regenerated by make_glossary.py (never hand-edited), and help.js shows the Formula line."""
    ps = GLOSSARY["position_size_hint"]
    assert ps["formula"].startswith("shares = floor(capital x risk% / 100 / (buy limit - stop trigger))")
    assert "capped by the smaller of your per-stock cap and the D22d {rule:trim_above_weight_pct}% cap" in ps["formula"]
    assert "position weight %" not in ps["formula"]
    assert "model only, 0% real money until switch-on (D39)" in ps["definition"]
    assert "0 or invalid" in ps["definition"]                                                    # AR-W21
    q = GLOSSARY["nse_quote_link"]["definition"]
    assert "not re-checked on the build day" not in q and "checked on 16 Dec 2026" in q
    gen = (SITE / "tests" / "make_glossary.py").read_text(encoding="utf-8")
    assert "shares = floor(capital x risk% / 100 / (buy limit - stop trigger))" in gen and "checked on 16 Dec 2026" in gen
    assert "fill(t.formula)" in (SITE / "assets" / "help.js").read_text(encoding="utf-8")


def test_tick_edge_vectors_match_the_engine_band_rule():
    """DH-2b fix round 2: the JS tickFor vectors (upper_inclusive edges) give the same tick as engine
    costs_tax.nse_tick_for on the same NSE/CMTR/67133 table; the website rounds BUY numbers on the row's nse_tick."""
    for v in V["tick_for_edges"]:
        table = {"bands": v["table"]["bands"], "basis": "previous month's last trading day close"}
        for price, tick in v["cases"]:
            assert costs_tax.nse_tick_for(price, table) == tick, price
    live = next(e for e in costs_tax.load_constants()["trading_costs_equity_delivery_nse"]["nse_tick_size"]
                if e["effective_from"] == "2025-04-15")["value"]["bands"]        # the circular the vectors copy (11-2)
    assert V["tick_for_edges"][0]["table"]["bands"] == live
    js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    # 5 call sites: the BUY row helpers, the size cell, the ticket, the DH-5 buy plan and the two price limits of D261 (same row tick)
    assert js.count("W.rowTickTable(r.nse_tick, ") == 5 and js.count("W.rowTickNote(r.nse_tick, ") == 5 and "W.tickTableOf(" not in js


# ---------------- RN-5: the MF review card on the Planner (G071 page, G132, G155 / S12) ----------------
_PLANNER_HARNESS = _PERF_HARNESS.replace("ctx.window.MM.perf[arg.fn](arg.data)", "ctx.window.MM.planner[arg.fn](arg.data)")


def _planner_html(data, tmp_path, fn="mfReviewHtml"):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node not available")
    arg = tmp_path / "mf.json"
    arg.write_text(json.dumps({"fn": fn, "data": data}), encoding="utf-8")
    wc = json.dumps(str(SITE / "assets" / "wealth_core.js"))
    harness = _PLANNER_HARNESS.replace("vm.createContext(ctx);", "vm.createContext(ctx); vm.runInContext(fs.readFileSync(" + wc + ", 'utf8'), ctx);")
    r = subprocess.run([node, "-e", harness, str(SITE / "assets" / "app.js"), str(arg)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_mf_review_card_renders_the_sample_and_escapes_file_text(tmp_path):
    import re
    s = _load("sample_latest_2_1.json")
    rows = [{"type": "MF", "id": c, "name": n} for c, n in (("999901", "Sample Momentum Fund (fictional)"),
                                                           ("999902", "Sample Quality Fund (fictional)"),
                                                           ("999903", "<b>Active</b> fund (fictional)"))]
    html = _planner_html({"holdings": rows, "review": {"v": s["mf_review"], "o": "SAMPLE"}, "navs": s["mf_navs"],
                          "portfolios": {"999903": {"label": "<script>x</script>", "weighted": False,
                                                    "rows": [{"isin": "INE9000SMP00", "symbol": "SMPL_ALPHA"}]}}}, tmp_path)
    assert 'class="tablewrap rt"' in html and "CORE_HOLD" in html and "median " in html
    # lead ruling I1: the index line names its windows and dates (the fund's own windows only); a young fund: no number
    assert re.search(r"Index, same \d+ windows \(\d{4}-\d{2}-\d{2} to \d{4}-\d{2}-\d{2}\)", html)
    assert "younger than 5 years: no number" in html and "back" not in html.split("NEW_FUND_LT_5Y")[1][:300]
    assert "<b>Active</b>" not in html and "&lt;b&gt;Active&lt;/b&gt;" in html and "<script>" not in html
    assert "Your portfolio file (stays in this browser)" in html and "in common" in html     # overlap (c) with list (a)
    for term in set(re.findall(r'data-term="([a-z0-9_]+)"', html)):
        assert term in json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))["terms"], term
    empty_html = _planner_html({"holdings": [], "review": None, "navs": []}, tmp_path)
    assert "No mutual-fund rows loaded" in empty_html
    none_html = _planner_html({"holdings": rows[:1], "review": {"v": None, "o": "NONE", "why": "no block"}, "navs": s["mf_navs"]}, tmp_path)
    assert "MF_REVIEW_NOT_PUBLISHED" in none_html and "no block" in none_html


def test_mf_review_card_on_a_real_file_without_the_block_shows_no_sample(tmp_path):
    """RN-5 fix round 2 (playwright 'SAMPLE badge(s) although the real 2.1 file has every section'): a REAL latest.json
    without mf_review never borrows the SAMPLE block or SAMPLE NAV rows - the card shows MF_REVIEW_NOT_PUBLISHED with
    its reason; only the SAMPLE view (real file not in use) reads the SAMPLE block."""
    s = _load("sample_latest_2_1.json")
    real = {"schema_version": "2.1", "mf_navs": [{"scheme_code": "120716", "scheme_name": "UTI Nifty 50 Index Fund - "
             "Direct Plan - Growth", "nav": 150.0, "nav_date": "2026-12-16", "source": "amfi_navall", "tracks": "NIFTY 50"}]}
    rows = [{"type": "MF", "id": "999901", "name": "Sample Momentum Fund (fictional)"},
            {"type": "MF", "id": "120716", "name": "UTI Nifty 50 (SYNTHETIC units)"}]
    out = json.loads(_planner_html({"real": real, "sample": s, "realMode": True, "holdings": rows}, tmp_path,
                                   fn="mfInputsHtml"))
    assert out["review_o"] == "NONE" and all(n["origin"] == "REAL" for n in out["navs"])
    assert "badge sample" not in out["html"] and "SAMPLE" not in out["html"].replace("SAMPLE holdings", "")
    assert "MF_REVIEW_NOT_PUBLISHED" in out["html"] and "has no &quot;mf_review&quot; section yet" in out["html"]
    smp = json.loads(_planner_html({"real": real, "sample": s, "realMode": False, "holdings": rows}, tmp_path,
                                   fn="mfInputsHtml"))
    assert smp["review_o"] == "SAMPLE" and "badge sample" in smp["html"]


def test_data_cache_header_is_private_no_cache():
    """OH-4 A / G082 (3), Jay's decision (register D-row 'G082 CHANGE AGREED'): /data/* keeps a browser copy but must
    revalidate on every visit, and no shared cache keeps a copy of the SSO-protected file. Was 'no-store, max-age=0'."""
    v = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))
    rules = [h for h in v["headers"] if h["source"] == "/data/(.*)"]
    assert len(rules) == 1
    hdr = {x["key"]: x["value"] for x in rules[0]["headers"]}
    assert hdr == {"Cache-Control": "private, no-cache"}
    assert "no-store" not in hdr["Cache-Control"] and "public" not in hdr["Cache-Control"]


# ---------------- DH-5 portfolio check (G152, G180, G205; Jay's S9 / S15, D85, D119 (4)-(5)) ----------------
def _dh5_ctx(n=3, sw=None, profile=None, holdings=None, weight_base=None, mf_rows=None):
    buy = [{"symbol": "SYN_%02d" % (i + 1), "sector": "Financial Services" if i < 3 else "Power", "close": 100.0, "close_asof": "2026-12-04"}
           for i in range(n)]
    return {"buy": buy, "rules": _RULES, "switch_on": _SW_MET if sw is None else sw, "today": "2026-12-17",
            "sizing": {"capital": 1000000, "risk_pct": 1, "max_stock_pct": None, "d22d_cap_pct": 10, "free_cash": None, "risk_src": "test"},
            "profile": profile if profile is not None else {}, "holdings": holdings, "weight_base": weight_base, "mf_rows": mf_rows or []}


def test_portfolio_check_sums_the_buy_tickets_and_cuts_them_to_the_capital(tmp_path):
    """G205 (AR-W20): the card adds up the BUY tickets as % of the stock-model capital; 20 tickets of 5.55% (1% risk on
    the 18% stop: buy limit 102.50 at prev close 100, 542 shares = 5.56%) = 111.11% -> cut in rank order to 100%, with the
    reason."""
    h = _today_html("portfolioCheck", None, _dh5_ctx(20), tmp_path)
    assert "111.11%" in h and "= 100% of the capital" in h and "cut" in h.lower() and "rank order" in h
    for bad in ("undefined", "NaN", "[object Object]"):
        assert bad not in h, bad
    h = _today_html("portfolioCheck", None, _dh5_ctx(3), tmp_path)
    assert "16.67%" in h and "fit inside" in h


def test_portfolio_check_free_cash_binds_and_an_invalid_one_fails_closed(tmp_path):
    """G180: profile free_cash {inr, asof} is the budget when it is below the capital (binding named FREE_CASH); a
    free_cash set without a date gives no quantity and says why."""
    ctx = _dh5_ctx(3, profile={"free_cash": {"inr": 100000, "asof": "2026-12-16"}})
    ctx["sizing"]["free_cash"] = 100000
    h = _today_html("portfolioCheck", None, ctx, tmp_path)
    assert "your free cash Rs 100000.00" in h and "Cut from 542 to 433 shares" in h
    ctx = _dh5_ctx(3, profile={"free_cash": {"inr": 100000}})
    h = _today_html("portfolioCheck", None, ctx, tmp_path)
    assert "without a valid date" in h and "no quantity" in h.lower()


def test_portfolio_check_caps_same_driver_and_fund_overlap(tmp_path):
    """S9: Jay's caps.max_sector_pct beside caps.max_stock_pct (warnings only), the same-driver warning (field 'sector',
    3 or more names with at least one pick) and the pick vs fund overlap (a fund without a list named, never guessed)."""
    q = {"code": "999902", "name": "Sample Quality Fund (fictional)", "tracks": "NIFTY200 Quality 30",
         "members": {"source": "INDEX_LIST", "label": "NIFTY200 Quality 30", "members": [{"symbol": "SYN_01", "isin": None}], "weighted": False, "asof": "2026-12-08"}}
    m = {"code": "999901", "name": "Sample Momentum Fund (fictional)", "tracks": "NIFTY200 Momentum 30",
         "members": {"source": "NONE", "members": [], "reason": "INDEX_LIST_MISSING", "text": "Overlap: no committed constituent list for NIFTY200 Momentum 30."}}
    ctx = _dh5_ctx(4, profile={"caps": {"max_stock_pct": 8, "max_sector_pct": 20}},
                   holdings=[{"symbol": "SYN_H", "sector": "Financial Services", "value": 50000}], weight_base=200000, mf_rows=[q, m])
    h = _today_html("portfolioCheck", None, ctx, tmp_path)
    assert "sector Financial Services" in h and "above your sector cap 20%" in h
    assert "names on one driver" in h and "SYN_H" in h
    assert "SYN_01 is already in your fund" in h and "weight not known" in h
    assert "NIFTY200 Momentum 30 list not loaded" in h
    for term in ("portfolio_check", "tickets_sum", "free_cash", "your_caps", "same_driver", "pick_fund_overlap"):
        assert 'data-term="' + term + '"' in h, term
    g = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))
    terms = g.get("terms", g)
    for term in ("portfolio_check", "tickets_sum", "free_cash", "your_caps", "same_driver", "pick_fund_overlap"):
        assert term in terms, term


def test_portfolio_check_without_switch_on_shows_no_sum_but_still_the_name_checks(tmp_path):
    """AR-W01 (D39): no quantity until switch-on, so no sum and no pick values; the same-driver and fund checks still
    show (they need no quantity)."""
    ctx = _dh5_ctx(3, sw={"status": "NOT_MET"})
    h = _today_html("portfolioCheck", None, ctx, tmp_path)
    assert "model only, 0% real money until switch-on (D39)" in h and "111.11%" not in h and "16.67%" not in h
    assert "names on one driver" in h


def test_a_fault_in_the_portfolio_check_never_breaks_the_list(tmp_path):
    """Review M7: a malformed context renders the card (no BUY row -> nothing added up), never an exception; a BUY
    ticket from a failed plan has no quantity (fail closed, review M3)."""
    h = _today_html("portfolioCheck", None, {"buy": "x", "rules": None, "sizing": 5, "profile": [], "holdings": 7, "mf_rows": "y"}, tmp_path)
    assert "BUY tickets together" in h and "No BUY row today: no tickets to add up." in h
    assert "undefined" not in h and "NaN" not in h
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "reason: 'PLAN_FAILED'" in app and "S.buyPlan = safePlan(t, rules, sm);" in app


def test_size_cell_and_ticket_show_the_same_cut_quantity(tmp_path):
    """G205: the BUY row's size cell shows the quantity after the tickets-sum cut (the ticket takes the same row of the
    same plan), with the reason."""
    row = {"symbol": "SYN_A", "close": 100.0, "close_asof": "2026-12-04"}
    ctx = {"rules": _RULES, "live": 101.0, "prev_close": 100.0, "tc": None, "switch_on": _SW_MET,
           "sizing": {"capital": 1000000, "risk_pct": 1, "max_stock_pct": None, "d22d_cap_pct": 10, "free_cash": None},
           "budget": {"symbol": "SYN_A", "quantity_before": 547, "quantity": 44, "cut": True, "reason": "SUM_OVER_FREE_CASH",
                      "text": "Cut from 547 to 44 shares: the BUY tickets above it in rank order use the rest of your free cash (G205)."}}
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert ">44<" in h and "Cut from 547 to 44" in h and ">547<" not in h
    ctx["budget"] = {"symbol": "SYN_A", "quantity": None, "cut": False, "reason": "FREE_CASH_INVALID", "text": "No quantity: Your free cash is without a valid date."}
    h = _today_html("sizeHelper", row, ctx, tmp_path)
    assert "free cash" in h and ">547<" not in h
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "budget: plan.by[r.symbol]" in app, "the ticket gets the same plan row as the size cell"


def test_same_driver_minimum_equals_the_engine_case_against_setting():
    """One number, two places (the site's SAME_DRIVER_MIN_COUNT and case_against.SETTINGS sector_min_picks)."""
    import re
    from engine.decision import case_against
    js = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    m = re.search(r"var SAME_DRIVER_MIN_COUNT = (\d+);", js)
    assert m and int(m.group(1)) == case_against.SETTINGS["sector_min_picks"]


def test_one_plan_gives_the_size_cell_and_the_ticket_the_same_cut_quantity(tmp_path):
    """Review M8: from ONE context the app builds the plan, the size cells and the order tickets: with free cash
    1,00,000 the first BUY keeps 542 shares, the second is cut to 433 on both the cell and the ticket, the third gets 0
    on both, and the zero ticket names the sum, not 'less than one share' (review M1)."""
    ctx = _dh5_ctx(3, profile={"free_cash": {"inr": 100000, "asof": "2026-12-16"}})
    ctx["sizing"]["free_cash"] = 100000
    out = json.loads(_today_html("planAndTickets", None, ctx, tmp_path))
    assert [o["ticket_quantity"] for o in out] == [542, 433, 0]
    assert ">542<" in out[0]["cell"] and ">433<" in out[1]["cell"] and "Cut from 542 to 433" in out[1]["cell"]
    assert ">0<" in out[2]["cell"] and "No shares left" in out[2]["cell"]
    assert any("No shares left" in n for n in out[2]["ticket_notes"]) and not any("less than one share" in n for n in out[2]["ticket_notes"])
    ctx = _dh5_ctx(2, profile={"free_cash": {"inr": 100000}})
    out = json.loads(_today_html("planAndTickets", None, ctx, tmp_path))
    assert [o["ticket_quantity"] for o in out] == [None, None] and all("without a valid date" in o["cell"] for o in out)


def test_portfolio_check_caps_use_the_stock_model_capital_like_the_row(tmp_path):
    """Lead ruling I1: caps.max_stock_pct 5, capital 10,00,000, holdings Rs 3 lakh - the row sizes each ticket TO 5% and
    the card does not call it a breach; the whole-portfolio share is information only."""
    ctx = _dh5_ctx(3, profile={"caps": {"max_stock_pct": 5}}, holdings=[], weight_base=300000)
    ctx["sizing"]["max_stock_pct"] = 5
    out = json.loads(_today_html("planAndTickets", None, ctx, tmp_path))
    assert "your per-stock cap 5%" in out[0]["cell"]
    h = _today_html("portfolioCheck", None, ctx, tmp_path)
    assert "Nothing above a cap" in h and "above your per-stock cap" not in h
    assert "of your whole portfolio" in h and "information" in h.lower()


def test_portfolio_check_an_isin_only_fund_file_is_not_checked_never_none(tmp_path):
    """Lead ruling I2: an AMC sheet with ISINs only cannot be matched to the BUY rows -> 'overlap not checked (N rows
    without an NSE symbol)'; the card never says 'none' unless every fund was checked."""
    f = {"code": "999905", "name": "Sample ISIN-only Fund (fictional)", "tracks": None,
         "members": {"source": "YOUR_FILE", "label": "x", "members": [{"symbol": None, "isin": "INE000SYNA01", "weight_pct": 5.0}], "weighted": True, "asof": None}}
    h = _today_html("portfolioCheck", None, _dh5_ctx(3, mf_rows=[f]), tmp_path)
    assert "overlap not checked (1 of 1 rows without an NSE symbol)" in h
    assert "None of today" not in h and "this is not a &#39;none&#39;" in h
    app = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    assert "h.type === 'MF' && W.inWeightBase(h)" in app, "review M6: only equity funds are checked"


# ---------------- SW-3a (17 Dec 2026) ----------------
def _sample():
    return json.loads((DATA / "sample_latest_2_1.json").read_text(encoding="utf-8"))


def test_sw3a_sample_has_a_running_paper_clock_labelled_sample():
    """G178: Sample-only mode can show the paper-clock table (built by the engine's own builder, labelled SAMPLE)."""
    pc = _sample()["performance"]["paper_clock"]
    assert pc["status"] == "RUNNING" and pc["sessions"] >= 20 and pc["note"].startswith("SAMPLE")
    assert pc["lines"] and any(isinstance(x.get("return_since_start_pct"), (int, float)) for x in pc["lines"])
    assert "ledger_fills" in pc and "marks" in pc


def test_sw3a_sample_scorecard_hides_hit_rates_below_20_calls():
    """SW-1 note (R9, G031): SAMPLE scorecard rows below min_calls_to_show have null hit rates and a note; the
    validator's R9 rule now runs on the SAMPLE file too."""
    d = _sample()
    show = d["scorecard_rules"]["min_calls_to_show"]
    assert show == 20
    low = [r for r in d["scorecard"] if r["calls_resolved"] < show]
    assert low and all(r["hit_rate_raw_pct"] is None and r["hit_rate_shrunk_pct"] is None
                       and r["hit_rate_note"] == f"too few calls ({r['calls_resolved']} of {show})" for r in low)
    assert not [e for e in vlj.validate(d, require_version="2.1") if "scorecard" in e]


def test_sw3a_glossary_has_the_new_terms():
    g = json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))["terms"]
    for k in ("switch_on", "live_prices", "peak_staircase", "code_new_quality_snapshot_pending_review",
              "code_quality_snapshot_unreviewed", "filing_match", "case_against_events", "case_against_fault",
              "lows_10", "atr14", "nse_tick", "month_end_closes", "sector_trend"):
        assert k in g, k
        assert not re.search(r"\d+(\.\d+)?\s*%\s*(STT|GST|stamp|tax)", g[k]["definition"]), k   # no typed rates


def test_g039_momentum_words_match_the_own_window_method():
    """G039 (SW-3, words only): the docstring, the glossary and the Learn text say each window's return is divided by
    that window's own volatility (engine/scoring.vol_adjusted_return), and that NSE's index uses one 1-year figure."""
    import scoring
    assert "own annualised volatility" in scoring.__doc__ and "1-year volatility" in scoring.__doc__
    g = json.loads((SITE / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    assert "own annualised volatility" in g["momentum_z"]["definition"] and "vol6m" in g["momentum_z"]["formula"]
    assert "same 6 months" in g["mom_6m"]["definition"] and "same 12 months" in g["mom_12m"]["definition"]
    assert "over that same window" in (SITE / "index.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------- SW-3c (17 Dec 2026): page display parts
def _sample():
    return json.loads((SITE / "data" / "sample_latest_2_1.json").read_text(encoding="utf-8"))


def test_sw3c_five_year_monthly_view_from_month_end_closes(tmp_path):
    """G146 / G216 / G217: a BUY stock with month_end_closes gets the 5-year monthly view, the 5-year-high line,
    missing months named (never an earlier close) and the month-end dates; others keep the one-year view."""
    s = _sample()
    blk = s["month_end_closes"]
    sym = next(iter(blk["symbols"]))
    h = _today_html("monthlyChart", {"symbol": sym}, {"history": None, "month_end": blk}, tmp_path)
    assert "<svg" in h and "5-year high" in h and 'id="monthEndNote"' in h and "split/bonus adjusted" in h
    b2 = json.loads(json.dumps(blk))
    s2 = b2["symbols"][sym]
    gap = s2["c"][3][0]
    s2["c"].pop(3)
    s2["gaps"] = [gap]
    h = _today_html("monthlyChart", {"symbol": sym}, {"history": None, "month_end": b2}, tmp_path)
    assert "Missing months (no trade at all): " + gap in h
    h = _today_html("monthlyChart", {"symbol": "NOT_A_BUY_ROW"}, {"history": None, "month_end": blk}, tmp_path)
    assert "not in the data" in h and "<svg" not in h


def test_sw3c_expert_called_rows_render_with_source(tmp_path):
    """G016 render (D65): the expert-called rows outside the buy band show rank, blocked-by, the call with expert,
    firm, paper and page, and say they are at most WATCH."""
    t = _sample()["todays_list"]
    assert t["expert_called"]
    h = _today_html("expertCalled", None, t, tmp_path)
    r0, c0 = t["expert_called"][0], t["expert_called"][0]["calls"][0]
    assert 'id="tlGroupExperts"' in h and r0["symbol"] in h and c0["expert"] in h and "at most WATCH" in h
    assert "OUTSIDE BUY BAND" in h.upper().replace("_", " ")
    assert _today_html("expertCalled", None, {"buy": []}, tmp_path) == ""


def test_sw3c_case_against_fault_line(tmp_path):
    """G221 (Jay's yes): an injected case_against_fault shows 'not checked today' with the symbols."""
    f = {"case_against_fault": {"reason": "ROW_FAILED", "error": "KeyError", "symbols": ["SMPL_ALPHA"],
                                "note": "Case against: not checked today for the BUY rows named - the step faulted on them (the list itself is unchanged; G221)."}}
    h = _today_html("caseFault", None, f, tmp_path)
    assert 'id="tlCaseFault"' in h and "not checked today" in h and "SMPL_ALPHA" in h and "KeyError" in h
    assert _today_html("caseFault", None, {"buy": []}, tmp_path) == ""


def test_sw3c_cash_income_flags_on_performance(tmp_path):
    """G213: DIVIDEND_AMOUNT_UNPARSED and INCOME_ERROR both shown; missing shows as missing."""
    pl = {"model_cash_income": {"rule": "x", "dividends_credited": 2, "from": "2026-11-01", "to": "2026-12-04",
                                "unparsed_count": 1, "flags": ["DIVIDEND_AMOUNT_UNPARSED:SYN_R", "INCOME_ERROR"], "error": "ValueError"}}
    h = _today_html("cashIncome", None, pl, tmp_path)
    assert "SYN_R" in h and "INCOME_ERROR" in h and "not counted" in h and 'data-term="model_cash_income"' in h
    assert "not in this file" in _today_html("cashIncome", None, {}, tmp_path)


def test_sw3c_filing_match_and_sector_chip(tmp_path):
    """G019 display: MATCH with an https link, a javascript: link dropped; DH-3 chip FALLING marked."""
    h = _today_html("filingMatch", {"filing_match": "MATCH", "filing_ref": {"feed": "announcements", "date": "2026-12-03",
                                    "link": "https://nsearchives.nseindia.com/x.pdf", "type": "PLEDGE"}}, None, tmp_path)
    assert "NSE filing matches" in h and 'href="https://nsearchives.nseindia.com/x.pdf"' in h
    h = _today_html("filingMatch", {"filing_match": "RELATED", "filing_ref": {"link": "javascript:alert(1)"}}, None, tmp_path)
    assert "javascript" not in h and "another event" in h
    h = _today_html("sectorChip", {"state": "FALLING", "kind": "INDEX", "index": "SYN <b>x</b>", "close": 9, "average": 10}, None, tmp_path)
    assert "sector falling" in h and "badpill" in h and "<b>x</b>" not in h


def test_sw3d_price_history_file_and_no_cache_fetches():
    """SW-3d (G082 part 2, G238, D129 (6)): the page fetches data/price_history.json and pairs it with latest.json
    (WealthCore.priceHistoryPair: same data_asof and generated_at_ist, else not available with the reason); every
    data fetch revalidates ('no-cache', the /data/ header is private, no-cache) instead of 'no-store'."""
    assert "getText('data/price_history.json')" in APP and "W.priceHistoryPair(S.real, S.phDoc, S.phErr)" in APP
    assert "S.real.price_history" not in APP                       # the page never reads latest.json's old copy itself
    fetches = re.findall(r"fetch\(u, \{ cache: '([a-z-]+)'", APP)
    assert fetches == ["no-cache"], fetches                         # one fetch: getJson reads through getText (P11-6)
    assert "no-store" not in APP
    core = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
    assert "phDoc.data_asof !== latest.data_asof || phDoc.generated_at_ist !== latest.generated_at_ist" in core
    assert "price_history_file" in GLOSSARY
    assert CONTRACT["x-size-budget"]["warn_bytes"] == 2_400_000      # G237


# ---------------- SW-3 tail (17 Dec 2026): G030, G035, G072, G075 ----------------
def test_profit_review_vectors_equal_the_engine():
    """G035: the browser's "Review this profit" (wealth_core.profitReview, node vectors) = engine rules.profit_review."""
    from decision import rules
    model = json.loads((ROOT / "engine" / "config" / "model.json").read_text(encoding="utf-8"))
    consts = costs_tax.load_constants()
    for v in V["profit_review"]:
        h, e = v["holding"], v["expect"]
        if e.get("ok") is False:
            continue
        assert v["goal_daily_pct"] == model["profit_review"]["goal_daily_pct"]
        r = rules.profit_review({"invested_inr": h["quantity"] * h["avg_cost"], "fraction": 1.0, "entry_date": h["buy_date"]},
                                {"value": h["quantity"] * v["close"]}, v["today"], v["today"], consts,
                                {"goal_daily_pct": v["goal_daily_pct"]}, "top_100")
        assert r["meets"] == e["meets"] and r["term"] == e["term"] and r["days"] == e["days"], v["id"]
        # MB-1 (G060): the engine prices the buy at the buy date's rates, which since 18 Dec 2026 include NSE's IPFT
        # contribution (Rs 10 per crore, 1 Apr 2023 - 28 Feb 2026) + its GST; the browser uses today's rates (the
        # vector note: 'paise apart'). The IPFT difference is added back to the browser's numbers, nothing else.
        def ipft_gst(day):
            p = costs_tax.trade_cost("buy", h["quantity"] * h["avg_cost"], day, constants=consts)["parts_inr"]
            return p["ipft"] * (1 + costs_tax.rate_on(consts["trading_costs_equity_delivery_nse"]["gst_rate"], day)[0])
        adj = ipft_gst(h["buy_date"]) - ipft_gst(v["today"])
        want = dict(e, buy_cost=e["buy_cost"] + adj, net=e["net"] - adj)
        for k in ("gain", "buy_cost", "sell_cost", "tax", "net"):
            assert abs(r[k] - want[k]) < 0.01, (v["id"], k, r[k], want[k])
        assert abs(r["goal_pct"] - e["goal_pct"]) < 1e-4, v["id"]
    assert {v["id"] for v in V["profit_review"]} >= {"PR1", "PR6", "PR7", "PR8"}
    assert "W.profitReview(it.h, it.close, today, T.tc, goalDaily" in APP and "profit_review_goal_daily_pct" in APP
    assert "Review this profit" in GLOSSARY["profit_review"]["title"]


def test_trim_two_lots_vector_is_per_instrument():
    """G072: two lots of one symbol at 6% + 6% -> one TRIM on the summed weight; FIFO split, one DP charge."""
    tl = {v["id"]: v for v in V["trim_two_lots"]}
    t1 = tl["TL1"]
    assert t1["expect"]["weights"] == [6, 6, 88] and t1["expect"]["group_weight"][0] == 12
    sr = json.loads((ROOT / "engine" / "config" / "model.json").read_text(encoding="utf-8"))["sell_rules"]
    assert t1["rules"]["trim_to_weight_pct"] == sr["trim_to_weight_pct"]          # D125: back to 10%
    for v in tl.values():                                                         # independent FIFO arithmetic
        e = v["expect"]
        if e.get("ok") is False:
            continue
        total = sum(l["quantity"] for l in v["lots"])
        w, to = e["group_weight"][0], v["rules"]["trim_to_weight_pct"]
        q = math.floor(total * (w - to) / (w * (1 - to / 100)) + 1e-9)     # 09-7: back to the target of what remains (no cash in the base)
        assert q == e["quantity"] and sum(l["quantity"] for l in e["lines"]) == q, v["id"]
        dates = [l["buy_date"] for l in e["lines"]]
        assert dates == sorted(dates), v["id"]
    assert "W.trimLots(" in APP and "groupWeight" in APP


def test_cash_in_weight_base_vectors_match_an_independent_calculation():
    """G376 (D22d, D194): "Sell some" counts the money left of the box, as the paper portfolio does. Exact fractions, worked out
    here from the holdings alone; the trim is checked by trying the shares one by one, not with the page's formula."""
    from fractions import Fraction as Fr
    seen = set()
    for v in V["cash_in_weight_base"]:
        e, hs, rules = v["expect"], v["holdings"], v["rules"]
        paid = sum(h["quantity"] * h["avg_cost"] for h in hs if h["type"] == "STOCK")          # funds are not in the box
        state = ("EMPTY" if not v["box"] else "NOT_KNOWN" if v.get("skipped") else "OVER" if paid > v["box"] else "OK")
        left = v["box"] - paid if state == "OK" else 0
        assert (state, state == "OK", left) == (e["state"], e["cash_counted"], e["cash_in_base"]), v["id"]
        worth = lambda h: h["quantity"] * (h["avg_cost"] if h["price"] is None else h["price"])     # noqa: E731
        counted = [h for h in hs if h["type"] == "STOCK" or h.get("mf_kind") == "equity"]
        base = sum(worth(h) for h in counted)
        assert (base, base + left) == (e["weight_base"], e["full_base"]), v["id"]
        trim = {}
        for sym in dict.fromkeys(h["id"] for h in hs):
            lots = [h for h in hs if h["id"] == sym]
            own = sum(worth(h) for h in lots)
            if sym in e["weights"]:
                w = e["weights"][sym]
                assert (w is None) if lots[0] not in counted else math.isclose(own / (base + left) * 100, w, abs_tol=1e-4), (v["id"], sym)
            if lots[0]["type"] != "STOCK" or any(h["price"] is None for h in lots):
                continue
            if Fr(own, base + left) * 100 <= rules["trim_above_weight_pct"]:
                continue
            to, price, q = Fr(rules["trim_to_weight_pct"], 100), lots[0]["price"], sum(h["quantity"] for h in lots)
            def share(n):                                   # after n shares are sold; the money of the sale stays only in a base with cash
                rest = base + left - (0 if state == "OK" else n * price)
                return Fr(own - n * price, rest) if rest else Fr(0)
            trim[sym] = max((n for n in range(q) if share(n) >= to), default=0)
            if state != "OK" and own == base:
                trim[sym] = 0                               # 09-7, D157: alone in a base without cash, no sale can bring it down
            else:
                assert share(trim[sym]) >= to > share(trim[sym] + 1), (v["id"], sym)
        assert trim == e["trim"], v["id"]
        seen.add(state)
    assert seen == {"OK", "EMPTY", "OVER", "NOT_KNOWN"}
    for v in V["trim_quantity"]:
        q, w, to = v["quantity"], Fr(str(v["weight_pct"])), Fr(v["trim_to_pct"])
        if w <= to:
            want = 0
        elif v.get("cash_in_base"):
            want = math.floor(q * (1 - to / w))             # engine/decision/rules.py: frac = 1 - trim_to / weight
        else:
            want = 0 if w >= 100 else math.floor(q * (w - to) / (w * (1 - to / 100)))
        assert want == v["expect"], v["id"]
    rules_py = (ROOT / "engine" / "decision" / "rules.py").read_text(encoding="utf-8")
    assert 'frac = 1 - sr["trim_to_weight_pct"] / w' in rules_py and 'total = {}, state["cash"]' in rules_py


def test_the_page_counts_the_money_left_only_when_it_is_known():
    """G376: one place decides (cashForBase), every trim on the page gets the same flag, and the texts say which base is used."""
    assert "W.cashForBase(boxMoney()));" in APP and "money.state === 'OK' ? num(money.left) : null" in CORE
    assert APP.count("cash_counted") >= 4 and "cashInBase: tot.cash_counted" in APP
    assert "rules.trim_to_weight_pct, sold, pf.tot.cash_counted)" in APP and "it.weight, rules.trim_to_weight_pct, pf.tot.cash_counted)" in APP
    assert "weight_base: pf.tot ? pf.tot.weight_base : null" in APP and "today, tot.weight_base, { holdRank" in APP      # the caps and the triage keep their base
    for term in ("weight", "weight_base", "trim_rule"):
        t = GLOSSARY[term]
        assert "money left" in t["definition"] and "Money for stocks" in t["definition"], term
        assert "cash not counted" not in t["definition"] and "cash are not" not in t["definition"], term
    assert "cash is not counted" not in INDEX_HTML and INDEX_HTML.count('"Money for stocks" when you filled that box') == 2


def test_every_term_has_definition_formula_example():
    """G075 (D29): every glossary term has a definition, a formula (or 'No formula - rule: <rule>') and an example."""
    bad = []
    for k, t in GLOSSARY.items():
        for f in ("definition", "formula", "example"):
            if not (isinstance(t.get(f), str) and t[f].strip()):
                bad.append(f"{k}.{f}")
        f = (t.get("formula") or "").strip()
        if f.startswith("No formula") and not (f.startswith("No formula - rule: ") and len(f) > len("No formula - rule: ") + 10):
            bad.append(f"{k}.formula form")
    assert not bad, bad[:40]
    src = (SITE / "tests" / "make_glossary.py").read_text(encoding="utf-8")
    assert "formula is required" in src


class _FieldScan(__import__("html.parser").parser.HTMLParser):
    """Every <input>/<select> inside an element with class 'field': the field (or one of its ancestors, or a
    sibling inside the same field) must carry data-term, so the control has an "i"."""
    VOID = {"input", "br", "img", "hr", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "param", "track"}

    def __init__(self):
        super().__init__()
        self.stack, self.fields, self.missing = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        node = {"tag": tag, "term": "data-term" in a, "field": "field" in (a.get("class") or "").split(), "id": a.get("id"),
                "has_term_inside": False}
        if node["term"]:
            for n in self.stack:
                n["has_term_inside"] = True
        if tag in ("input", "select"):
            if (a.get("type") or "").lower() != "hidden":
                self.fields.append((node, list(self.stack)))
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break


def test_every_input_has_term():
    """G075 (D29, all 9 pages - D43's narrowing NOT CUT): every <input>/<select> control has an "i"."""
    html = (SITE / "index.html").read_text(encoding="utf-8")
    p = _FieldScan()
    p.feed(html)
    assert len(p.fields) >= 20, "too few controls found - parser broken?"
    bad = []
    for node, anc in p.fields:
        if node["term"] or any(n["term"] for n in anc):
            continue
        fld = next((n for n in reversed(anc) if n["field"]), None)
        if fld is not None and fld["has_term_inside"]:
            continue                                   # a sibling inside the same .field has the term
        bad.append(node["id"] or node["tag"])
    assert not bad, f"controls without an 'i' (data-term): {bad}"
    tools = (SITE / "assets" / "tools.js").read_text(encoding="utf-8")
    for m in re.finditer(r"<(input|select)\b[^>]*>", tools):
        assert "data-term" in m.group(0), m.group(0)


# ---------------- PF-2 (G080) broker export import and G230 the one CSV tokenizer ----------------
# Independent re-statement (AD4 second implementation): the tokenizer through Python's own csv module, the import
# through a short Python copy of the rules written from the wealth_core.js comments. SYNTHETIC vectors only.
def _py_csv_rows(text):
    """Python's csv module (skipinitialspace) -> (rows [(line, cells)], errors), the rules csvRows documents."""
    import csv
    import io
    text = text[1:] if text.startswith("\ufeff") else text
    rows, errors, last = [], [], 0
    rd = csv.reader(io.StringIO(text, newline=""), skipinitialspace=True, strict=True)
    while True:
        try:
            row = next(rd)
        except StopIteration:
            break
        except csv.Error as e:
            if "unexpected end of data" in str(e):            # a quote never closed: refused with the row's line
                errors.append(f"UNCLOSED_QUOTE:LINE_{last + 1}")
                break
            # strict mode also stops at text after a closing quote; the browser keeps that text (non-strict rule)
            return _py_csv_rows_lenient(text)
        cells = [c.strip() for c in row]
        if any(cells):
            rows.append((last + 1, cells))
        last = rd.line_num
    return rows, errors


def _py_csv_rows_lenient(text):
    import csv
    import io
    rows, last = [], 0
    rd = csv.reader(io.StringIO(text, newline=""), skipinitialspace=True)
    for row in rd:
        cells = [c.strip() for c in row]
        if any(cells):
            rows.append((last + 1, cells))
        last = rd.line_num
    return rows, []


def test_g230_csv_tokenizer_vectors_match_python_csv_module():
    assert len(V["csv_tokenize"]) >= 5
    for v in V["csv_tokenize"]:
        rows, errors = _py_csv_rows(v["text"])
        assert [c for _, c in rows] == v["expect"]["rows"], v["id"]
        assert [ln for ln, _ in rows] == v["expect"]["lines"], v["id"]
        assert errors == v["expect"]["errors"], v["id"]


def test_g230_one_tokenizer_for_every_csv_the_browser_reads():
    assert "function splitCsvLine" not in CORE and ".split(/\\r?\\n/)" not in CORE
    for fn in ("function parseHoldingsCsv(text, today) {\n    var t = csvRows(text)", "function parseFundPortfolioCsv(text) {\n    var t = csvRows(text)",
               "function importBrokerHoldings(text, opts) {"):
        assert fn in CORE, fn
    tools = (SITE / "assets" / "tools.js").read_text(encoding="utf-8")
    assert "window.WealthCore.csvRows(text)" in tools and "split('\\n')" not in tools
    html = INDEX_HTML
    assert html.index("assets/wealth_core.js") < html.index("assets/tools.js")     # tools.js uses the core's tokenizer


_PY_BROKER_COLS = {
    "name": ["name", "stock name", "company name", "company", "security name", "security", "instrument", "scrip name", "scrip", "scheme name", "fund name"],
    "isin": ["isin", "isin code", "isin no", "isin number"],
    "symbol": ["symbol", "nse symbol", "trading symbol", "tradingsymbol", "ticker", "nse code"],
    "scheme_code": ["scheme code", "amfi code", "amfi scheme code"],
    "quantity": ["quantity", "qty", "shares", "units", "no of shares", "quantity available", "total quantity", "units held", "balance units"],
    "avg_cost": ["average buy price", "avg buy price", "average price", "avg price", "average cost", "avg cost", "average cost price", "buy average", "buy avg price"],
    "buy_date": ["buy date", "purchase date", "date of purchase"],
}


def _py_broker_number(v):
    t = re.sub(r"^(\u20b9|rs\.?|inr)\s*", "", (v or "").strip(), flags=re.I)
    if not re.fullmatch(r"(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3})(\.\d+)?", t):
        return None
    return float(t.replace(",", ""))


def _py_import(text, isin_map):
    """Python re-statement of importBrokerHoldings -> (errors, header_line, skipped, rows, unmapped)."""
    rows_in, errs = _py_csv_rows(text)
    if errs:
        return errs, None, 0, [], []
    if not rows_in:
        return ["EMPTY_FILE"], None, 0, [], []
    best = None
    for idx, (ln, cells) in enumerate(rows_in[:30]):
        col, dup = {}, []
        for j, h in enumerate(cells):
            k = re.sub(r" (rs|inr)$", "", re.sub(r"[^a-z0-9%]+", " ", h.lower()).strip())
            for role, names in _PY_BROKER_COLS.items():
                if k in names:
                    if role in col:
                        dup.append(role) if role not in dup else None
                    else:
                        col[role] = j
        missing = ([] if {"isin", "symbol", "scheme_code"} & set(col) else ["isin_or_symbol_or_scheme_code"]) + \
                  [r for r in ("quantity", "avg_cost") if r not in col]
        cand = (len(col), col, dup, missing, idx, ln)
        if not missing:
            best = cand
            break
        if best is None or cand[0] > best[0]:
            best = cand
    _, col, dup, missing, at, hline = best
    if missing:
        return ["MISSING_COLUMNS:" + ",".join(missing)], None, 0, [], []
    if dup:
        return ["AMBIGUOUS_COLUMN:" + ",".join(dup)], None, 0, [], []
    errors, skipped, rows, unmapped = [], 0, [], []
    for ln, c in rows_in[at + 1:]:
        cell = lambda r: (c[col[r]] if r in col and col[r] < len(c) else "")  # noqa: E731
        name, isin, sym, code = re.sub(r"\s+", " ", cell("name")), cell("isin").upper(), cell("symbol").upper(), cell("scheme_code")
        isin = isin if re.fullmatch(r"IN[A-Z0-9]{10}", isin) else ""
        qty, avg = _py_broker_number(cell("quantity")), _py_broker_number(cell("avg_cost"))
        if not (isin or sym or code) and qty is None:
            skipped += 1
            continue
        typ = ident = why = None
        if code:
            typ, ident, why = ("MF", code, None) if re.fullmatch(r"\d{3,7}", code) else (None, None, "NO_ID")
        elif sym:
            if not re.fullmatch(r"[A-Z0-9&\-_.]{1,20}", sym):
                why = "NO_ID"
            elif isin and isin_map and isin_map.get(isin) and isin_map[isin].upper() != sym:
                why = "SYMBOL_ISIN_DIFFER"
            else:
                typ, ident = "STOCK", sym
        elif isin:
            m = (isin_map or {}).get(isin, "").upper() if isin_map is not None else ""
            why = "MAP_NOT_LOADED" if isin_map is None else (None if m else "ISIN_NOT_IN_MAP")
            typ, ident = ("STOCK", m) if not why else (None, None)
        else:
            why = "NO_ID"
        bad = [k for k, x in (("quantity", qty), ("avg_cost", avg)) if x is None or x <= 0]
        if bad:
            errors.append(f"LINE_{ln}_INVALID:" + ",".join(bad))
            continue
        if why:
            unmapped.append({"line": ln, "name": name, "isin": isin or None, "reason": why})
            continue
        bd = cell("buy_date")
        rows.append({"type": typ, "id": ident, "name": name, "quantity": qty, "avg_cost": avg,
                     "buy_date": bd if re.fullmatch(r"\d{4}-\d{2}-\d{2}", bd) else None})
    if not rows:
        errors.append("NO_HOLDINGS_FOUND")
    return errors, hline, skipped, rows, unmapped


def test_pf2_broker_import_vectors_match_python_restatement():
    assert [v["id"] for v in V["broker_import"]] == ["BI1", "BI2", "BI3", "BI4", "BI5", "BI6"]
    for v in V["broker_import"]:
        e = v["expect"]
        errors, hline, skipped, rows, unmapped = _py_import(v["text"], v["isin_map"])
        assert errors == e["errors"] and hline == e["header_line"] and skipped == e["skipped"], (v["id"], errors, hline, skipped)
        assert rows == e["rows"] and unmapped == e["unmapped"], (v["id"], rows, unmapped)
        if "text2" in v:
            assert _py_import(v["text2"], v["isin_map"])[0] == v["expect2_errors"]
    # the SYNTHETIC broker-style sample gives the SYNTHETIC holdings (the node test checks the JS side)
    text = (DATA / "sample_holdings_GROWW_SYNTHETIC.csv").read_text(encoding="utf-8")
    errors, hline, skipped, rows, unmapped = _py_import(text, V["broker_import_sample"]["isin_map"])
    assert errors == [] and unmapped == [] and hline == 3 and skipped == 1
    with (DATA / "sample_holdings_SYNTHETIC.csv").open(newline="", encoding="utf-8") as f:
        want = [(r["type"], r["id"], float(r["quantity"]), float(r["avg_cost"]), r["buy_date"]) for r in __import__("csv").DictReader(f)]
    assert [(r["type"], r["id"], r["quantity"], r["avg_cost"], r["buy_date"]) for r in rows] == want


def test_pf2_isin_map_is_the_generator_output_and_public():
    spec = importlib.util.spec_from_file_location("make_isin_map", SITE / "tests" / "make_isin_map.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = (DATA / "isin_map.json").read_text(encoding="utf-8")
    assert text == mod.build(), "website/data/isin_map.json is stale: run python website/tests/make_isin_map.py"
    d = json.loads(text)
    assert d["schema"] == "isin-map-1" and d["count"] == len(d["map"]) >= 450 and d["asof"]
    assert all(re.fullmatch(r"IN[A-Z0-9]{10}", k) and re.fullmatch(r"[A-Z0-9&\-_.]{1,20}", s) for k, s in d["map"].items())
    # the fictional ISINs of the vectors and the sample never collide with a real one
    fict = set(V["broker_import_sample"]["isin_map"]) | {k for v in V["broker_import"] for k in (v["isin_map"] or {})}
    assert fict and all(k.startswith("INZSMPL") for k in fict) and not fict & set(d["map"])


def test_pf2_broker_import_is_browser_only_and_labelled():
    assert 'id="brokerFile"' in INDEX_HTML and 'data-term="broker_export_file"' in INDEX_HTML and 'id="brokerImport"' in INDEX_HTML
    assert "Whatever is not certain is named, never guessed" in GLOSSARY["broker_export_file"]["definition"]
    # D212: every file goes through one reader in this browser; the three public lists are fetched whole, with no detail of the file
    assert "readAsArrayBuffer(f)" in APP and "readAnyFile" in APP and "loadFiles(fs)" in APP
    for f in ("isin_map", "nse_closes", "fund_navs"):
        assert f"getJson('data/{f}.json')" in APP
    groww = (SITE / "assets" / "groww.js").read_text(encoding="utf-8")
    assert not re.search(r"\b(?:fetch|XMLHttpRequest|localStorage|sessionStorage|indexedDB|WebSocket|sendBeacon|document|eval)\b\s*[.(]", groww)
    assert INDEX_HTML.index("assets/wealth_core.js") < INDEX_HTML.index("assets/groww.js") < INDEX_HTML.index("assets/app.js")
    assert "[Low - layout not verified" in CORE
    # every file-level import note has plain words on the page (the WEB-19 planner-words test covers planner codes only)
    codes = re.findall(r"'([A-Z_]+)'", CORE.split("var BROKER_WARNING = {")[1].split("};")[0])
    words = APP.split("function showBrokerImport(r, name) {")[1].split("function downloadBrokerCsv")[0]
    assert codes == ["NO_BUY_DATE_COLUMN", "MF_KIND_NOT_IN_EXPORT"] and all(f"r.warnings.indexOf('{c}') >= 0" in words for c in codes)
    assert "_BUY_DATE_NOT_READ$" in words
    sample = (DATA / "sample_holdings_GROWW_SYNTHETIC.csv").read_text(encoding="utf-8")
    assert sample.startswith("SAMPLE - SYNTHETIC") and "NOT a real Groww file" in sample
    assert set(re.findall(r"\bIN[A-Z0-9]{10}\b", sample)) <= set(V["broker_import_sample"]["isin_map"])


# ---------------- Website PR 1 (18 Dec 2026): display parts of RN-3, MG-2, G057 (MB-1) and the MG-1 guide ----------------
# The same node vm as _PERF_HARNESS, but any read-only hook group of window.MM (algo, market, perf).
_HOOK_HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const ctx = { window: { WealthCore: {}, MMHelp: {} }, document: { readyState: 'loading', addEventListener() {} },
  location: { protocol: 'https:', hostname: 'site.invalid', search: '' }, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[3], 'utf8'), ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const arg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
process.stdout.write(ctx.window.MM[arg.group][arg.fn].apply(null, arg.args));
"""


def _hook_html(group, fn, args, tmp_path):
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node not available")
    arg = tmp_path / f"{group}_{fn}.json"
    arg.write_text(json.dumps({"group": group, "fn": fn, "args": args}), encoding="utf-8")
    r = subprocess.run([node, "-e", _HOOK_HARNESS, str(SITE / "assets" / "app.js"), str(arg),
                        str(SITE / "assets" / "wealth_core.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    h = r.stdout
    assert "undefined" not in h and "NaN" not in h and "[object Object]" not in h and ">null<" not in h, h[:400]
    return h


def _no_order_words(h):
    low = h.lower()
    for bad in ("<button", "<form", "<a href=\"http", "kite.", "zerodha", "upstox", "groww", "angel one", "login"):
        assert bad not in low, bad


def test_rn3_algo_lab_subledgers_streak_research_and_scale_out(tmp_path):
    """RN-3 display (G068, G153, G164, G165; D126): one paper sub-ledger row per strategy with value, return, open /
    closed trades, costs and 'losing streak X (normal <= p95, worst max)' coloured AMBER / RED; the streak alarm
    banner (watch only); a Research tag on research rows; the whole-exit vs half-at-1R table; the scale_out_note."""
    a = copy.deepcopy(_sample()["algo"])
    h = _hook_html("algo", "subledgersHtml", [a], tmp_path)
    assert 'id="algoSubledgerTable"' in h
    for x in a["subledgers"]:
        assert f'data-strategy="{x["strategy"]}"' in h
    assert "Rs 10,10,000" in h and "1.00%" in h                          # ma_cross_20_50: value and return
    assert "losing streak 8 (normal &lt;= 7, worst 9)" in h and 'class="pill amberpill"' in h and ">AMBER<" in h
    assert ">NOT STARTED<" in h and "no paper sub-ledger yet" in h       # research books not started, reason shown
    assert h.count(">Research<") == 3                                     # the three research rows
    assert a["subledgers_source"] in h and "pre-tax" in h
    _no_order_words(h)
    # RED above the backtest's worst; a BROKEN book shows its reason and no number
    b = copy.deepcopy(a)
    b["subledgers"][0].update(current_losing_streak=10, streak_level="RED")
    b["subledgers"][1].update(status="BROKEN", reason="hash chain failed at event 12", streak_level=None)
    h = _hook_html("algo", "subledgersHtml", [b], tmp_path)
    assert "losing streak 10 (normal &lt;= 7, worst 9)" in h and 'class="pill badpill"' in h and ">RED<" in h
    assert ">BROKEN<" in h and "hash chain failed at event 12" in h
    # G359: a frozen paper position is named with its code, its reason and the day of its price; no word of it elsewhere
    row = lambda h, sid: h.split(f'data-strategy="{sid}"')[1].split("</tr>")[0]  # noqa: E731
    d = copy.deepcopy(a)
    for x in d["subledgers"]:
        x["frozen_positions"] = []
    s0, s1 = d["subledgers"][0]["strategy"], d["subledgers"][1]["strategy"]
    d["subledgers"][0]["frozen_positions"] = [{"symbol": "SYN<b>A", "code": "DATA_CHECK", "valued_at_close_of": "2026-12-01",
                                               "reason": "demerger ex-date 2026-12-02: SYNTHETIC reason"}]
    h = _hook_html("algo", "subledgersHtml", [d], tmp_path)
    assert "1 frozen" in row(h, s0) and ">DATA_CHECK<" in row(h, s0) and "SYN&lt;b&gt;A" in row(h, s0)
    assert "demerger ex-date 2026-12-02: SYNTHETIC reason" in row(h, s0) and "2026-12-01" in row(h, s0)
    assert "frozen" not in row(h, s1)
    for x in d["subledgers"]:
        x.pop("frozen_positions")                                         # a file written by an older engine
    assert "frozen" not in _hook_html("algo", "subledgersHtml", [d], tmp_path)
    # a failed sub-ledger read says so, never a blank or SAMPLE number
    c = copy.deepcopy(a)
    c["subledgers"], c["subledgers_status"] = [], {"status": "failed", "error": "paper-ledger branch not readable"}
    h = _hook_html("algo", "subledgersHtml", [c], tmp_path)
    assert "could not be read" in h and "paper-ledger branch not readable" in h and "Rs " not in h
    c.pop("subledgers"); c.pop("subledgers_status")
    assert "not in this file" in _hook_html("algo", "subledgersHtml", [c], tmp_path)
    # streak alarm banner
    h = _hook_html("algo", "alarmsHtml", [a], tmp_path)
    assert 'class="banner amber"' in h and a["streak_alarms"][0]["text"].replace("'", "&#39;") in h and "watch only" in h
    a2 = copy.deepcopy(a)
    a2["streak_alarms"][0]["level"] = "RED"
    assert 'class="banner red"' in _hook_html("algo", "alarmsHtml", [a2], tmp_path)
    a2["streak_alarms"] = []
    assert _hook_html("algo", "alarmsHtml", [a2], tmp_path) == ""
    # Research tag on the strategy table rows, and the whole-exit vs half-at-1R table
    h = _hook_html("algo", "strategyRows", [a["strategies"]], tmp_path)
    assert h.count(">Research<") == sum(1 for r in a["strategies"] if r.get("research"))
    h = _hook_html("algo", "scaleOutHtml", [a], tmp_path)
    so = next(r for r in a["strategies"] if r.get("scale_out_compare"))["scale_out_compare"]
    assert 'id="algoScaleOutTable"' in h and "Whole exit" in h and "Half at 1R" in h
    assert f">{so['half_at_1r_trades_scaled']}<" in h and "1.30" in h and "1.22" in h and "research only" in h
    assert "never changes the strategy" in h
    a3 = copy.deepcopy(a)
    for r in a3["strategies"]:
        r.pop("scale_out_compare", None)
    assert "No strategy in this file" in _hook_html("algo", "scaleOutHtml", [a3], tmp_path)
    # scale_out_note on an open signal
    op = copy.deepcopy(a["open_signals"])
    op[0]["scale_out_note"] = "sell half at about the next open, then raise the GTT stop to 101.5 (SAMPLE)"
    h = _hook_html("algo", "openRows", [op], tmp_path)
    assert "sell half at about the next open" in h and 'data-term="algo_scale_out_note"' in h


def test_rn3_research_strategies_have_glossary_terms():
    assert "algo_s_turtle_50_20" in _used_terms() and "algo_s_donchian_55_half_1r" in _used_terms()
    for k in ("algo_s_turtle_50_20", "algo_s_turtle_50_20_stop", "algo_s_donchian_55_half_1r", "algo_subledger",
              "algo_losing_streak", "algo_streak_alarm", "algo_research", "algo_scale_out_compare", "algo_scale_out_note"):
        assert k in GLOSSARY, k
    assert "20" in GLOSSARY["algo_s_turtle_50_20"]["definition"] and "50" in GLOSSARY["algo_s_turtle_50_20"]["definition"]
    assert "ATR" in GLOSSARY["algo_s_turtle_50_20_stop"]["definition"]
    assert "1R" in GLOSSARY["algo_s_donchian_55_half_1r"]["definition"]
    assert "D126" in GLOSSARY["algo_research"]["definition"]


def test_mg2_market_context_card(tmp_path):
    """MG-2 display (G114, D82 #12): the card says display only, dates each part, shows the P/E with its percentile
    and window, min / max with dates, median, P/B, dividend yield, India VIX with its 1-week and 1-month direction and
    range percentile, stock and index breadth with the reading and the benchmarks' day change; another day than the
    list's close is said; a MISSING part says why."""
    mc = copy.deepcopy(_sample()["market_context"])
    h = _hook_html("market", "contextHtml", [mc], tmp_path)
    assert "display only - never a buy/sell rule" in h
    assert "20.90" in h and "lower on 37.3% of days, 2024-12-05 to 2026-12-04" in h
    assert "min 18.99 (2026-10-15)" in h and "max 23.04 (2025-06-14)" in h and "median 21.38" in h
    assert "3.15" in h and "1.33%" in h
    assert "14.16" in h and "-2.85%" in h and "1 week: falling" in h and "1 month: falling" in h and "50.8" in h
    assert "1,420 up" in h and "1,541 down" in h and "mixed" in h and "82 up" in h and "64 down" in h
    for name, b in mc["mood"]["benchmarks"].items():
        assert name in h
    assert "+0.92%" in h and "-0.03%" in h
    assert h.count("as of 2026-12-04") >= 2 and "not the list" not in h
    assert "get_index_valuation" in h and "get_market_mood" in h
    _no_order_words(h)
    mc2 = copy.deepcopy(mc)
    mc2["valuation"]["matches_signal_close"] = False
    mc2["mood"] = {"status": "MISSING", "tool": "get_market_mood", "asof": None, "reason": "tool call failed: timeout"}
    h = _hook_html("market", "contextHtml", [mc2], tmp_path)
    assert "of 2026-12-04, not the list&#39;s close" in h
    assert "not available: tool call failed: timeout" in h and "1,420" not in h
    # the dry-run shape: both parts MISSING with the reason
    mc3 = {"status": "MISSING", "reason": "x", "source": "s", "rule": "r", "checked_ist": "2026-12-18T09:00:00+05:30",
           "signal_close": "2026-12-17", "calls": 0, "max_calls": 2,
           "valuation": {"status": "MISSING", "tool": "get_index_valuation", "asof": None, "reason": "not asked in this run"},
           "mood": {"status": "MISSING", "tool": "get_market_mood", "asof": None, "reason": "not asked in this run"}}
    h = _hook_html("market", "contextHtml", [mc3], tmp_path)
    assert h.count("not available: not asked in this run") == 2
    assert "Market context" in INDEX_HTML and 'id="exMarketCtx"' in INDEX_HTML
    for k in ("market_context", "index_pe", "index_pb", "index_div_yield", "india_vix", "market_breadth", "benchmark_day_change"):
        assert k in GLOSSARY and k in _used_terms(), k


def test_g057_rolling_3y_line_on_performance(tmp_path):
    """G057 rest (MB-1): the worst and median rolling 3-year gap vs the NIFTY 50 TRI, with its window, labelled
    research, not a promise; MISSING with the reason; an older file without the field says so."""
    d = copy.deepcopy(_load("performance_evidence.json"))
    d["rolling_3y_gap"] = {"status": "ok", "years": 3, "basis": "rolling 3-year windows between month ends",
                           "worst_gap_pp_a_year": -3.1234, "worst_window": {"from": "2022-01-31", "to": "2025-01-31"},
                           "median_gap_pp_a_year": 1.5, "windows": 12}
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    seg = h.split('id="perfRolling3y"')[1][:900]
    assert "Rolling 3-year gap vs the NIFTY 50 TRI" in seg and "worst -3.12 points a year (2022-01-31 to 2025-01-31)" in seg
    assert "median 1.50 points a year" in seg and "12 windows" in seg and "research, not a promise" in seg
    d["rolling_3y_gap"] = {"status": "MISSING", "years": 3, "reason": "needs 3 years of model history (the curve has 30 months)"}
    seg = _perf_html("evidenceHtml", d, tmp_path, core=True).split('id="perfRolling3y"')[1][:600]
    assert "MISSING" in seg and "needs 3 years of model history" in seg
    d.pop("rolling_3y_gap")
    seg = _perf_html("evidenceHtml", d, tmp_path, core=True).split('id="perfRolling3y"')[1][:600]
    assert "not in this file" in seg
    assert "rolling_3y_gap" in GLOSSARY


def test_mg1_morning_guide_on_learn():
    """MG-1 part 1: the morning guide is a Learn card (HTML, no .md) with 5 plain steps; the banners it lists are the
    real banner titles of app.js."""
    seg = INDEX_HTML.split('id="learn-morning-guide"')[1].split("</article>")[0]
    assert seg.count("<li") >= 5 + 1
    steps = seg.split("<ol>")[1].split("</ol>")[0]
    assert len(re.findall(r"^\s*<li>", steps, re.M)) == 5
    assert "signals use the close of" in steps and "live price" in steps and "broker app" in steps
    banners = re.findall(r"<b>([^<]+)</b>", seg.split('id="guideBanners"')[1])
    assert len(banners) >= 8
    for b in banners:
        assert b.replace("&amp;", "&") in APP + CORE, b
    _no_order_words(seg)
    assert not list(ROOT.glob("website/**/*.md"))


def test_live_price_terms_say_the_band_test_is_off():
    """12-3 (audit 22 Dec 2026): the help text said the check fails 'within 1% of the upper band', but NSE's quote gives
    no band, so live_guard.json upper_band_fields is empty (B3-5) and that test has never run."""
    guard = json.loads((ROOT / "engine" / "config" / "live_guard.json").read_text(encoding="utf-8"))
    if not guard["upper_band_fields"]:
        for k in ("check_live_price", "code_price_moved_too_far"):
            for part in ("formula", "definition"):
                assert "band test is off" in GLOSSARY[k][part], (k, part)


def test_as65_the_page_and_the_engine_use_one_list_of_names_that_are_never_enough_alone():
    from redflags import subject
    js = re.search(r"var NOT_ALONE = ' ([^']+) ';", APP).group(1).split()
    assert len(js) == len(set(js)) and set(js) == subject._NOT_ALONE
