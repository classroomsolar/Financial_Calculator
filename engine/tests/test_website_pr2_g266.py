"""Website PR 2 (plan item 17, G266; G079 and G253 page parts; D141): one card or table for each MB-1b block, and
MISSING with the engine's own reason when a block is absent, null or not ok. Display only.

app.js runs in the node vm of test_website_v4 (read-only hooks window.MM.perf / experts / planner). Data: the committed
website/data/performance_evidence.json (written by engine/research/backtest_evidence.py) and the SAMPLE latest 2.1 file
(website/tests/make_sample_data.py, fictional values)."""
import copy
import html
import json
import re

from test_website_v4 import DATA, _hook_html, _load, _perf_html

GLOSSARY = json.loads((DATA / "glossary.json").read_text(encoding="utf-8"))["terms"]


def _evidence():
    return copy.deepcopy(_load("performance_evidence.json"))


def _terms_ok(h):
    for k in set(re.findall(r'data-term="([a-z0-9_]+)"', h)):
        assert k in GLOSSARY, k


def _missing_cases(fn, key, tmp_path, block_id):
    """Absent, null and a not-ok block with a reason: MISSING (or the status) and the reason, never a number."""
    h = _hook_html("perf", fn, [None], tmp_path)
    assert f'id="{block_id}"' in h and ">MISSING<" in h and "not in this file" in h
    h = _hook_html("perf", fn, [{"status": "MISSING", "reason": "engine reason <x> text"}], tmp_path)
    assert f'id="{block_id}"' in h and ">MISSING<" in h and "engine reason &lt;x&gt; text" in h and "<x>" not in h
    h = _hook_html("perf", fn, [{"status": "NOT_RUN"}], tmp_path)
    assert ">NOT RUN<" in h and "no reason given" in h
    _terms_ok(h)


def test_g266_per_regime_table(tmp_path):
    d = _evidence()
    p = d["per_regime"]
    assert p["status"] == "ok"
    h = _hook_html("perf", "perRegimeHtml", [p], tmp_path)
    assert 'id="perfPerRegime"' in h and "By market regime" in h and 'class="tablewrap"' in h
    for k in ("RISK_ON", "RISK_OFF"):
        r = p[k]
        assert f">{k.replace('_', ' ')}<" in h and f">{r['months']}<" in h
        assert f"{r['model_mean_month_pct']:.2f}%" in h and f"{r['tri_mean_month_pct']:.2f}%" in h
        assert f"{r['gap_pp_a_month']:+.2f} points" in h
    assert html.escape(p["series_source"][:40]).replace("&#x27;", "&#39;") in h and "In-sample" in h     # the page escapes the apostrophe
    _terms_ok(h)
    _missing_cases("perRegimeHtml", "per_regime", tmp_path, "perfPerRegime")


def test_g266_worst_rolling_5y_gap(tmp_path):
    d = _evidence()
    g = d["worst_rolling_gap"]
    h = _hook_html("perf", "rolling5yHtml", [g], tmp_path)
    assert 'id="perfRolling5y"' in h
    if g["status"] == "ok":
        assert f"{g['worst_gap_pp_a_year']:+.2f} points a year" in h
    else:                                 # today: MISSING with the engine's own reason (48 months of history)
        assert f">{g['status']}<" in h and g["reason"] in h
    ok = dict(d["rolling_3y_gap"], years=5, windows=7, worst_gap_pp_a_year=-2.5, median_gap_pp_a_year=0.75,
              worst_window={"from": "2020-01-31", "to": "2025-01-31"})
    h = _hook_html("perf", "rolling5yHtml", [ok], tmp_path)
    assert "Worst rolling 5-year gap" in h and "-2.50 points a year (2020-01-31 to 2025-01-31)" in h
    assert "+0.75 points a year" in h and "over 7 windows" in h
    _terms_ok(h)
    _missing_cases("rolling5yHtml", "worst_rolling_gap", tmp_path, "perfRolling5y")


def test_g266_variant_table(tmp_path):
    v = _evidence()["variant_table"]
    h = _hook_html("perf", "variantTableHtml", [v], tmp_path)
    assert 'id="perfVariantTable"' in h and "Variant table (6.10)" in h
    for r in v["rows"]:
        assert r["label"].replace("'", "&#39;") in h
        assert f"{r['post_tax_cagr'] * 100:.2f}%" in h and (f">{r['buys']}<" if r["buys"] is not None else ">n/a<") in h
    m = next(r for r in v["rows"] if r["key"] == "f2_monthly_15_45")
    assert f"{m['post_tax_cagr_minus_model'] * 100:+.2f} points" in h and f"{m['annual_turnover']:.2f}x" in h
    assert f"Trials counted: {v['trials']}" in h and v["basis"] in h and "in-sample" in h
    for k, why in v["not_run"].items():
        assert k in h and why.replace("'", "&#39;") in h
    _terms_ok(h)
    _missing_cases("variantTableHtml", "variant_table", tmp_path, "perfVariantTable")


def test_g266_risk_controls(tmp_path):
    rc = _evidence()["risk_controls"]
    h = _hook_html("perf", "riskControlsHtml", [rc], tmp_path)
    assert 'id="perfRiskControls"' in h and all(x["label"].startswith("risk control") for x in rc["controls"].values())
    assert sum(h.count(f">{t}<") for t in {x["label"] for x in rc["controls"].values()}) == 2
    for k, x in rc["controls"].items():
        assert f"{x['cagr_points_from_the_control']:+.2f} points a year" in h
        assert f"{x['drawdown_points_saved_by_the_control']:+.2f} points" in h
        assert f"{x['with']['post_tax_cagr'] * 100:.2f}%" in h and f"{x['without_numbers']['post_tax_cagr'] * 100:.2f}%" in h
    # one control not ok: its row says so with the engine's reason; the other row still shows
    bad = copy.deepcopy(rc)
    bad["controls"]["regime_filter"] = {"control": "regime filter", "status": "MISSING", "reason": "no regime-off run"}
    h = _hook_html("perf", "riskControlsHtml", [bad], tmp_path)
    assert "no regime-off run" in h and h.count(f">{rc['controls']['stop_loss']['label']}<") == 1
    _terms_ok(h)
    _missing_cases("riskControlsHtml", "risk_controls", tmp_path, "perfRiskControls")


def test_g266_family8_g253(tmp_path):
    f = _evidence()["family8"]
    h = _hook_html("perf", "family8Html", [f], tmp_path)
    assert 'id="perfFamily8"' in h and "Family 8" in h and f["label"] in h
    for k in ("ignore", "half", "skip"):
        assert f"{k}: " in h and f"{f['variants'][k]['post_tax_cagr'] * 100:.2f}%" in h
    assert f"{f['variants']['half']['sector_against_buys_at_half_size']} buys at half size" in h
    assert f"{f['variants']['skip']['sector_against_candidates_skipped']} candidate entries skipped" in h
    assert "in-sample" in h and "Rule: " in h and "Counts: " in h
    _terms_ok(h)
    _missing_cases("family8Html", "family8", tmp_path, "perfFamily8")


def test_g266_factor_tris(tmp_path):
    f = _evidence()["factor_tris"]
    h = _hook_html("perf", "factorTrisHtml", [f], tmp_path)
    assert 'id="perfFactorTris"' in h
    for r in f["rows"]:
        assert r["index"] in h and f"{r['cagr'] * 100:.2f}%" in h and f"{r['max_drawdown'] * 100:.2f}%" in h
    assert f"Window {f['window']['from']} to {f['window']['to']}" in h and f["source"] in h
    assert "<a " not in h                                          # the source is plain text, no outside link
    one = copy.deepcopy(f)
    one["rows"][0] = {"index": "NIFTY X", "status": "MISSING", "reason": "file not in the manifest"}
    h = _hook_html("perf", "factorTrisHtml", [one], tmp_path)
    assert "file not in the manifest" in h and ">MISSING<" in h
    _terms_ok(h)
    _missing_cases("factorTrisHtml", "factor_tris", tmp_path, "perfFactorTris")


def test_g266_performance_page_carries_every_block_once(tmp_path):
    """The evidence block shows all six; one malformed block says so and never stops the others."""
    d = _evidence()
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    for i in ("perfRolling3y", "perfRolling5y", "perfPerRegime", "perfFamily8", "perfVariantTable", "perfRiskControls", "perfFactorTris"):
        assert h.count(f'id="{i}"') == 1, i
    assert h.index('id="perfRolling3y"') < h.index('id="perfRolling5y"') < h.index('id="perfPerRegime"')
    assert h.index('id="perfGradeSplitReplay"') < h.index('id="perfFamily8"')
    d["variant_table"]["rows"] = "not a list"
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert "The variant table could not be shown" in h and 'id="perfFactorTris"' in h and 'id="perfRiskControls"' in h
    for k in ("per_regime", "worst_rolling_gap", "variant_table", "risk_controls", "family8", "factor_tris"):
        d.pop(k, None)
    d["variant_table"] = None
    h = _perf_html("evidenceHtml", d, tmp_path, core=True)
    assert h.count(">MISSING<") >= 6 and "undefined" not in h and "NaN" not in h


def test_g266_scorecard_tri_relative(tmp_path):
    s = _load("sample_latest_2_1.json")
    sc, rules = s["scorecard"], s["scorecard_rules"]
    h = _hook_html("experts", "triRelativeHtml", [sc, rules], tmp_path)
    assert 'id="scoreTriRelative"' in h and "3 months" in h and "12 months" in h and "(252 sessions)" in h
    s2 = next(r for r in sc if r["source_id"] == "s2")["tri_relative"]
    assert f"+{s2['3m']['mean_excess_vs_tri_pct']:.2f}%" in h and f"{s2['3m']['calls']} calls" in h
    assert s2["12m"]["note"] in h and "from 20 calls" in h
    # the minimum-calls rule holds on the page even if a number came with too few calls
    bad = copy.deepcopy(sc)
    bad[0]["tri_relative"]["3m"] = {"calls": 5, "mean_excess_vs_tri_pct": 9.99}
    h = _hook_html("experts", "triRelativeHtml", [bad, rules], tmp_path)
    assert "9.99" not in h and "too few calls (5 of 20)" in h
    # the engine's TRI missing: MISSING with its reason; absent everywhere: MISSING
    r2 = copy.deepcopy(rules)
    r2["tri_relative"].update(status="MISSING", reason="no TRI points")
    h = _hook_html("experts", "triRelativeHtml", [sc, r2], tmp_path)
    assert ">MISSING<" in h and "no TRI points" in h and "calls</small>" not in h
    plain = [{k: v for k, v in r.items() if k != "tri_relative"} for r in sc]
    h = _hook_html("experts", "triRelativeHtml", [plain, {k: v for k, v in rules.items() if k != "tri_relative"}], tmp_path)
    assert ">MISSING<" in h and "not in this file" in h
    _terms_ok(h)
    app = (DATA.parent / "assets" / "app.js").read_text(encoding="utf-8")
    assert "el('scoreTriRelativeBox').innerHTML" in app
    assert 'id="scoreTriRelativeBox"' in (DATA.parent / "index.html").read_text(encoding="utf-8")


def test_g266_mf_review_lists_snapshot(tmp_path):
    s = _load("sample_latest_2_1.json")
    v = s["mf_review"]
    ls = v["lists_snapshot"]
    h = _hook_html("planner", "listsSnapshotHtml", [v], tmp_path)
    assert 'id="mfListsSnapshot"' in h and f"snapshot of {ls['asof']}" in h and f"last verified {ls['verified_on']}" in h
    old = copy.deepcopy(v)
    old["lists_snapshot"] = {"status": "OUT_OF_DATE", "asof": "2026-01-30", "verified_on": None, "location": "config",
                             "unreviewed": False, "reason": "list out of date: the quality-list snapshot is stale"}
    h = _hook_html("planner", "listsSnapshotHtml", [old], tmp_path)
    assert ">OUT OF DATE<" in h and "the quality-list snapshot is stale" in h and "snapshot of 2026-01-30" in h
    old.pop("lists_snapshot")
    h = _hook_html("planner", "listsSnapshotHtml", [old], tmp_path)
    assert ">MISSING<" in h and "not in this file" in h
    _terms_ok(h)


def test_g266_rolling_proxy_line(tmp_path):
    s = _load("sample_latest_2_1.json")
    r5 = s["mf_review"]["funds"]["999902"]["rolling_5y"]
    assert r5["status"] == "NEW_FUND_LT_5Y" and r5["proxy"]["status"] == "PROXY"
    p = r5["proxy"]
    h = _hook_html("planner", "rollingHtml", [r5], tmp_path)
    assert "no number" in h and ">PROXY<" in h and 'class="proxyline"' in h
    assert f"median {p['median_pct']:.2f}% a year" in h and f"over {p['windows']} windows" in h
    assert p["ter_source"] in h and "not the fund&#39;s NAV" in h
    miss = dict(r5, proxy={"status": "MISSING", "label": p["label"], "reason": "no dated, sourced expense ratio (TER)"})
    h = _hook_html("planner", "rollingHtml", [miss], tmp_path)
    assert ">PROXY<" in h and ">MISSING<" in h and "no dated, sourced expense ratio (TER)" in h and "median" not in h
    no = {k: v for k, v in r5.items() if k != "proxy"}
    assert 'class="proxyline"' not in _hook_html("planner", "rollingHtml", [no], tmp_path)
    ok = s["mf_review"]["funds"]["999901"]["rolling_5y"]
    assert 'class="proxyline"' not in _hook_html("planner", "rollingHtml", [ok], tmp_path)
    _terms_ok(h)
