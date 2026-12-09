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
* review fixes (PR #8): red-flag levels (only CONFIRMED sells), split/bonus cost basis and the
  unrounded stop test are re-checked by an independent Python calculation; contract C1-C3,
  optional performance, the engine mapping and vercel.json's main-only deploy rule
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
    assert s["tax_constants"] == mod.tax_constants_for(s["data_asof"])
    v = _load("test_vectors.json")
    for day, block in v["constants"].items():
        assert block == mod.tax_constants_for(day), day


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
def _paper_enums(schema, out):
    if isinstance(schema, dict):
        for k, v in (schema.get("properties") or {}).items():
            if k == "paper" or (k == "papers" and v.get("type") == "array" and "enum" in (v.get("items") or {})):
                out.append(v.get("enum") or v["items"]["enum"])
            _paper_enums(v, out)
        for key in ("items", "additionalProperties"):
            _paper_enums(schema.get(key), out)
        for sub in schema.get("anyOf") or []:
            _paper_enums(sub, out)
    return out


def test_contract_c1_c2_c3_alignment():
    c = _load("contract_latest_2_1.json")
    P = c["properties"]
    enums = _paper_enums(c, [])
    assert len(enums) >= 3 and all(e == ["FE", "ET", "Mint", "BS"] for e in enums), enums          # C1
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
                                     "source_ref", "minor", "person_level", "hard", "resolved_by", "keyword"}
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
    assert v["git"]["deploymentEnabled"] == {"*": False, "main": True}


# Independent Python re-statement of the browser rules (AD4 second implementation).
def _py_cost_basis(h, row):
    cost, buy = h.get("avg_cost"), h.get("buy_date")
    ca, close_date = (row or {}).get("corporate_actions"), (row or {}).get("asof")
    if not buy or not ca or not close_date or ca["checked_from"] > buy or ca["checked_to"] < close_date:
        return "CANNOT_TELL", None, None
    evs = [e for e in ca["events"] if e["kind"] in ("SPLIT", "BONUS") and buy < e["ex_date"] <= close_date]
    if any(e["factor"] is None for e in evs):
        return "UNKNOWN_FACTOR", None, None
    f = math.prod(e["factor"] for e in evs)
    return ("ADJUSTED" if evs and f != 1 else "NONE"), f, cost * f


def test_cost_basis_vectors_match_python():
    assert [v["id"] for v in V["cost_basis"]] == [f"CB{i}" for i in range(1, 8)]
    for v in V["cost_basis"]:
        status, f, entry = _py_cost_basis(v["holding"], v["row"])
        e = v["expect"]
        assert status == e["status"], v["id"]
        if "factor" in e:
            assert math.isclose(f, e["factor"], abs_tol=1e-12), v["id"]
        assert (entry is None) if e["entry"] is None else math.isclose(entry, e["entry"], abs_tol=1e-9), v["id"]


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
    assert ids == [f"RF{i}" for i in range(1, 8)] + [f"CA{i}" for i in range(1, 8)]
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
        status, _, entry = _py_cost_basis(v["holding"], v["row"])
        expect_entry_hit = entry is not None and v["close"] <= entry * (1 - v["ctx"]["rules"]["stop_loss_from_entry_pct"] / 100) + 1e-9
        assert ("STOP_LOSS_ENTRY" in e.get("codes_include", [])) is expect_entry_hit, v["id"]
        if status in ("CANNOT_TELL", "UNKNOWN_FACTOR"):
            assert "COST_BASIS_CHECK" in e.get("codes_include", []), v["id"]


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
                 "SCORECARD_TILT_+5", "SCORECARD_TILT_-3"]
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
    assert CONTRACT["properties"]["actions"]["items"]["properties"]["rule"]["enum"] == ["D21", "D22a", "D22b", "D22c", "D22d", "D22f", "D20", "DATA"]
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
    assert size < 3_000_000


def test_cli_dry_run_output_validates_too(tmp_path):
    """Same check on the CLI default (current time), as Sir's acceptance command runs it."""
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


def test_sample_badge_only_where_the_real_section_is_missing():
    # sec() takes a section from the real file whenever it has it; the strip badge hides when nothing is SAMPLE.
    assert "var useReal = S.mode !== 'sample' && S.real && S.real[name] !== undefined;" in APP
    assert "if (sb) sb.hidden = !anySample;" in APP and ".badge[hidden]{display:none}" in (SITE / "assets" / "app.css").read_text()
    # a real symbol never borrows a SAMPLE chart, and the Stock picker lists SAMPLE symbols only without a real watchlist
    assert "if (S.mode !== 'sample' && S.real && S.real.price_history && !/^SMPL_/.test(sym)) return { h: null, o: 'NONE' };" in APP
    assert "add(realList ? S.sample.watchlist.filter(function (w) { return w.symbol === S.stock; }) : S.sample.watchlist, 'SAMPLE')" in APP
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
