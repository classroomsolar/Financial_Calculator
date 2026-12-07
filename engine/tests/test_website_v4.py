"""Static checks for website v4 (Step 2C). Stdlib only, offline, runs in CI with pytest.

What they prove (PROJECT_MASTER section 7, Step 2C "done when"):
* every data-term used in the HTML/JS has a glossary entry; the glossary has 60+ complete terms
* every HTML page has a strict Content-Security-Policy; vercel.json sends the same policy
* no http(s) URL to any outside host in the site's HTML/JS/CSS; no inline script or style
* no browser storage; private files are never fetched (FileReader only)
* the SAMPLE label is on every page and in the SAMPLE data file
* the 2.1 data contract is JSON-Schema shaped, keeps every 2.0 key, has no private keys, and the
  SAMPLE file conforms to it and passes the existing 2.0 + privacy validator
* tax constants in the SAMPLE file are an exact copy of engine/config/costs_tax.json
* shared vectors: TV1-TV10 present; tax term, trade cost, harvest value, goal and the after-cost
  check agree with engine/costs_tax.py (AD4: Python is the source of truth)
The browser half (390/1440 px overflow, console errors, network, JS vectors) is
website/tests/playwright_check.py, run outside CI.
"""
from __future__ import annotations

import importlib.util
import json
import math
import re
from pathlib import Path

import costs_tax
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


def test_no_urls_to_outside_hosts_and_no_inline_code():
    for p in HTML_FILES + JS_FILES + CSS_FILES:
        text = p.read_text(encoding="utf-8")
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


def test_no_browser_storage_and_private_files_never_fetched():
    for p in JS_FILES:
        text = p.read_text(encoding="utf-8")
        for api in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "XMLHttpRequest", "sendBeacon", "WebSocket"):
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
    return out


def test_contract_is_json_schema_shaped_and_keeps_2_0():
    c = _load("contract_latest_2_1.json")
    assert c["$schema"].endswith("2020-12/schema") and c["type"] == "object"
    assert c["properties"]["schema_version"]["enum"] == ["2.1"]
    for k in vlj.REQUIRED_TOP:
        assert k in c["required"] and k in c["properties"], f"2.0 key {k} dropped from the 2.1 contract"
    for k in ("actions", "newspapers", "newspaper_views", "scorecard", "performance", "tax_constants", "paused", "freshness", "sell_rules"):
        assert k in c["required"], k
    assert set(c["properties"]["watchlist"]["items"]["properties"]["decision"]["enum"]) == vlj.DECISIONS
    assert set(c["properties"]["regime"]["properties"]["state"]["enum"]) == vlj.REGIMES
    names = {n.lower() for n in _property_names(c, set())}
    assert not names & vlj.FORBIDDEN_KEYS, f"contract uses private keys {names & vlj.FORBIDDEN_KEYS}"
    assert set(c["x-privacy"]["forbidden_keys_any_depth"]) == vlj.FORBIDDEN_KEYS


def test_sample_file_conforms_to_contract_and_passes_the_validator():
    c, s = _load("contract_latest_2_1.json"), _load("sample_latest_2_1.json")
    errors = []
    _check(c, s, "$", errors, c)
    assert not errors, errors[:10]
    assert vlj.validate(s) == []
    # the real 2.0 file keeps passing too (never edited by this step)
    assert vlj.validate(_load("latest.json")) == []
    for a in s["actions"]:
        assert a["real_trading_authorized"] is False and a["reason"] and a["evidence"]
    for v in s["newspaper_views"]:
        assert len(v["summary"].split()) <= 40, v["id"]


def test_sample_tax_constants_are_an_exact_copy_of_costs_tax_json():
    mod = _sample_module()
    s = _load("sample_latest_2_1.json")
    assert s["tax_constants"] == mod.tax_constants_for(s["data_asof"])
    v = _load("test_vectors.json")
    for day, block in v["constants"].items():
        assert block == mod.tax_constants_for(day), day


# ---------------- shared vectors (AD4) ----------------
V = _load("test_vectors.json")


def test_triage_vectors_tv1_to_tv10_present():
    ids = [t["id"] for t in V["triage"]]
    assert ids == [f"TV{i}" for i in range(1, 11)]
    for t in V["triage"]:
        assert set(t["args"]) == {"holding", "price", "row", "today", "portfolio_value", "opts"}
        assert "decision" in t["expect"]
    tv7 = V["triage"][6]["expect"]["harvest_value"]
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
