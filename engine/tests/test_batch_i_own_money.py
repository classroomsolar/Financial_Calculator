"""Batch I (24 Dec 2026; register D143, D178; G268, G269, G270): the yearly return of Jay's own money beside the NIFTY 50 TRI,
the rupee cost of a fund's fees and the decision journal.

1. data/own_money.json (engine/decision/own_money.py): the public inputs - TRI values and fund TERs - from the committed,
   checked files only; written by the daily run beside latest.json; a fault never stops the list.
2. The shared vectors: the browser's numbers against an independent Python calculation (a bisection, the engine's own charges).
3. Privacy: no storage, no request, no rule reads the journal. SYNTHETIC amounts only."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

import costs_tax
import run_daily
from decision import own_money

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "website"
BM = ROOT / "engine" / "config" / "benchmarks"
V = json.loads((SITE / "data" / "test_vectors.json").read_text(encoding="utf-8"))
APP = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
CORE = (SITE / "assets" / "wealth_core.js").read_text(encoding="utf-8")
TOOLS = (SITE / "assets" / "tools.js").read_text(encoding="utf-8")
DAILY = (ROOT / ".github" / "workflows" / "daily_run.yml").read_text(encoding="utf-8")
D = dt.date.fromisoformat


# ---------------------------------------------------------------- 1. the public file
def _csv(name):
    rows = (BM / name).read_text(encoding="utf-8").split()[1:]
    return dict(r.split(",") for r in rows)


def test_the_tri_joins_the_long_history_and_the_weekly_file():
    doc = own_money.build(today=D("2026-12-24"))
    tri, long, weekly = doc["tri"], _csv("nifty50_tri_long.csv"), _csv("nifty50_tri.csv")
    assert doc["schema"] == own_money.SCHEMA and tri["status"] == "OK" and tri["index"] == "NIFTY 50 TRI"
    assert tri["dates"] == sorted({**long, **weekly}) and len(tri["dates"]) == len(tri["values"])
    assert tri["first_date"] == min(long) and tri["last_date"] == max(max(weekly), max(long))
    got = dict(zip(tri["dates"], tri["values"]))
    for name, book in (("long", long), ("weekly", weekly)):
        for d in (min(book), max(book)):
            assert got[d] == float(book[d]), (name, d)
    assert "niftyindices.com" in tri["source"]


def test_the_ters_are_the_dated_values_of_costs_tax_json():
    ter = own_money.build(today=D("2026-12-24"))["ter"]["funds"]
    src = costs_tax.load_constants()["index_fund_tax_shadow"]["scheme_ter"]
    assert set(ter) == {k for k in src if not k.startswith("_")}
    for code, f in ter.items():
        e = src[code]
        assert f["tracks"] == e["tracks"] and f["name"]
        if e["status"] == "VERIFIED":
            assert (f["pct"], f["asof"], f["review_by"]) == (e["value"], e["effective_from"], e["review_by"])
        else:
            assert f["pct"] is None and f["reason"]                      # never a guessed fee
    assert any(f["pct"] for f in ter.values())                           # G050: since 27 Dec 2026 every fund has one


def test_a_benchmark_file_that_does_not_match_its_manifest_is_not_used(tmp_path):
    for p in BM.iterdir():
        if p.name in ("manifest.json", "nifty50_tri.csv", "nifty50_tri_long.csv"):
            (tmp_path / p.name).write_bytes(p.read_bytes())
    (tmp_path / "nifty50_tri.csv").write_text("date,tri\n2026-12-18,1\n", encoding="utf-8")
    tri = own_money.build(tmp_path, today=D("2026-12-24"))["tri"]
    assert tri["status"] == "MISSING" and "sha256" in tri["reason"] and not tri["dates"]
    tri = own_money.build(tmp_path / "none", today=D("2026-12-24"))["tri"]
    assert tri["status"] == "MISSING" and tri["reason"]


def test_benchmark_files_past_their_review_date_are_not_used():
    tri = own_money.build(today=D("2028-01-03"))["tri"]
    assert tri["status"] == "MISSING" and "out of date" in tri["reason"] and tri["values"] == []


def test_the_committed_file_is_what_the_engine_writes():
    """The TRI grows every week and a TER only by a pull request, so the committed copy may end earlier, never differ."""
    doc = json.loads((SITE / "data" / "own_money.json").read_text(encoding="utf-8"))
    assert own_money.validate(doc) == []
    new = own_money.build(today=D(doc["tri"]["last_date"]))
    n = len(doc["tri"]["dates"])
    assert doc["tri"]["dates"] == new["tri"]["dates"][:n] and doc["tri"]["values"] == new["tri"]["values"][:n]
    assert (SITE / "data" / "own_money.json").stat().st_size < 200_000


@pytest.mark.parametrize("change, word", [
    (lambda d: d["tri"]["values"].__setitem__(3, 0), "above 0"),
    (lambda d: d["tri"]["dates"].__setitem__(3, d["tri"]["dates"][2]), "ascending"),
    (lambda d: d["tri"]["values"].pop(), "one value per date"),
    (lambda d: d["ter"]["funds"]["120716"].__setitem__("pct", 22), "TER"),
    (lambda d: d.__setitem__("holdings", [{"id": "X"}]), "unknown"),
])
def test_the_file_is_checked_before_it_is_written(change, word):
    doc = own_money.build(today=D("2026-12-24"))
    change(doc)
    assert any(word in e for e in own_money.validate(doc)), own_money.validate(doc)


def test_the_daily_run_writes_it_beside_latest_json_only(tmp_path):
    line = run_daily.write_own_money(tmp_path / "latest.json", D("2026-12-24"))
    assert line.startswith("own_money.json written") and own_money.validate(json.loads((tmp_path / "own_money.json").read_text())) == []
    (tmp_path / "x").mkdir()
    assert run_daily.write_own_money(tmp_path / "x" / "latest_dry_run.json", D("2026-12-24")) is None and not list((tmp_path / "x").iterdir())


def test_a_fault_keeps_the_file_of_before_and_never_stops_the_run(tmp_path, monkeypatch):
    (tmp_path / "own_money.json").write_text("OLD")
    monkeypatch.setattr(own_money, "build", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    line = run_daily.write_own_money(tmp_path / "latest.json", D("2026-12-24"))
    assert line.startswith("WARNING") and "boom" in line and (tmp_path / "own_money.json").read_text() == "OLD"
    monkeypatch.setattr(own_money, "build", lambda *a, **k: {"schema": "x"})
    assert run_daily.write_own_money(tmp_path / "latest.json", D("2026-12-24")).startswith("WARNING")
    assert (tmp_path / "own_money.json").read_text() == "OLD"


def test_the_daily_workflow_commits_it_with_the_list():
    step = DAILY.split("- name: Commit latest.json only")[1].split("\n      - name:")[0]
    assert 'if [ -f website/data/own_money.json ]; then FILES="$FILES website/data/own_money.json"; fi' in step
    assert step.index('FILES="website/data/latest.json') < step.index("own_money.json") < step.index("bash .github/scripts/publish_main.sh")      # audit 1, P3-2
    src = (ROOT / "engine" / "run_daily.py").read_text(encoding="utf-8")
    assert src.count("write_own_money(out, ") == 1


# ---------------------------------------------------------------- 2. the shared vectors, worked out again in Python
def _rate(flows):
    d0 = min(D(d) for d, _ in flows)

    def f(r):
        return sum(a / (1 + r) ** ((D(d) - d0).days / 365) for d, a in flows)
    lo, hi = -0.999999, 1e6
    assert f(lo) * f(hi) < 0
    for _ in range(300):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


@pytest.mark.parametrize("v", [x for x in V["xirr"] if "rate_pct" in x["expect"]], ids=lambda v: v["id"])
def test_xirr_vectors(v):
    assert _rate([(f["date"], f["amount"]) for f in v["flows"]]) * 100 == pytest.approx(v["expect"]["rate_pct"], abs=1e-4)


def _tri_at(day):
    t = V["own_money_tri"]
    return [x for d, x in zip(t["dates"], t["values"]) if d <= day][-1] if t["dates"][0] <= day <= t["dates"][-1] else None


@pytest.mark.parametrize("v", [x for x in V["own_money"] if "rate_pct" in x["expect"]], ids=lambda v: v["id"])
def test_own_money_vectors(v):
    e, use = v["expect"], [i for i in v["items"] if not i.get("why_out") and i["buy_date"] and i["value"] is not None]
    cost = [costs_tax.trade_cost("buy", i["cost"], D(i["buy_date"]), include_slippage=False)["total_inr"] if i["type"] == "STOCK" else 0 for i in use]
    buys = [(i["buy_date"], -(i["cost"] + c)) for i, c in zip(use, cost)]
    back = [(d["date"], d["amount"]) for i in use for d in i.get("dividends", [])] + [(i["value_date"], i["value"]) for i in use]
    assert _rate(buys + back) * 100 == pytest.approx(e["rate_pct"], abs=1e-4)
    assert sum(cost) == pytest.approx(e["buy_costs_inr"], abs=0.01) and len(use) == e["lots"]
    outside = [i["id"] for i in use if _tri_at(i["buy_date"]) is None]
    if e["index"].get("reason") == "BUY_DATE_OUTSIDE_TRI_FILE":
        assert outside == e["index"]["outside"]
    elif "rate_pct" in e["index"]:
        end = V["own_money_tri"]["last_date"]
        worth = sum(-a / _tri_at(d) for d, a in buys) * _tri_at(end)
        assert worth == pytest.approx(e["index"]["value_inr"], abs=0.01) and not outside
        assert _rate(buys + [(end, worth)]) * 100 == pytest.approx(e["index"]["rate_pct"], abs=1e-4)


@pytest.mark.parametrize("v", [x for x in V["ter_gap"] if x["expect"]["status"] == "OK"], ids=lambda v: v["id"])
def test_ter_gap_vectors(v):
    funds, e, g = V["ter_gap_funds"]["funds"], v["expect"], v["growth_pct"]
    me = funds[v["code"]]
    peers = {c: f["pct"] for c, f in funds.items() if f["tracks"] == me["tracks"] and f["pct"] is not None and f["review_by"] >= v["today"]}
    gap = me["pct"] - min(peers.values())
    assert peers[e["best_code"]] == min(peers.values()) and v["value"] * gap / 100 == pytest.approx(e["yearly_inr"], abs=0.01)
    for years, key in ((10, "ten_inr"), (20, "twenty_inr")):
        if g is None:
            assert e[key] is None                                       # a 10 / 20-year figure only from a typed rate
            continue
        a = b = float(v["value"])
        for _ in range(years):
            a, b = a * (1 + g / 100), b * (1 + g / 100) * (1 - gap / 100)
        assert a - b == pytest.approx(e[key], abs=0.02)


# ---------------------------------------------------------------- 3. one calculation, display only, nothing leaves the tab
def test_one_xirr_calculation_on_the_site():
    assert "xirr: window.WealthCore.xirr" in TOOLS and "function xirr" not in TOOLS and CORE.count("function xirr(") == 1


def test_no_rate_or_fee_is_typed_in_the_site():
    part = CORE.split("Batch I (G268, D143)")[1].split("Batch I (G270, D143)")[0]
    assert not re.search(r"0\.00\d|stamp|\bstt\b", part.lower().replace("statutory", "")), "a charge rate typed in the page code"
    for f in own_money.build(today=D("2026-12-24"))["ter"]["funds"].values():
        if f["pct"] not in (None, 0.2, 0.3, 0.5):
            assert str(f["pct"]) not in part


def test_the_journal_is_read_by_no_rule_rank_or_request():
    uses = [ln.strip() for ln in APP.splitlines() if "S.journal" in ln]
    assert uses and not any(re.search(r"\b(fetch|getJson|getText|XMLHttpRequest|sendBeacon)\b|history\.|location", ln) for ln in uses), uses
    for name in ("computePortfolio", "holdingVerdicts", "ticketRows", "buyPlanFrom", "safePlan", "renderTickets", "portfolioCheckInputs", "buyPlan", "noNewBuys"):
        body = re.split(r"\n  function ", APP.split(f"\n  function {name}(")[1])[0]
        assert "journal" not in body.lower(), name
    for name in ("sellAlerts", "holdingVerdict", "orderTicket", "buyTicketsBudget", "riskQuantity", "checksPassed", "triage"):
        body = re.split(r"\n  function ", CORE.split(f"\n  function {name}(")[1])[0]
        assert "journal" not in body.lower() and "ownMoney" not in body, name
    engine = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "engine").rglob("*.py") if "tests" not in p.parts)
    assert "decision_journal" not in engine


def test_the_journal_uses_no_browser_storage_and_is_saved_only_as_a_file():
    # D194 allows two other things (the holdings file, Money for stocks) in one block of app.js; the journal is not one of them
    from test_website_v4 import MEMORY_END, MEMORY_START, code_only, site_scripts, storage_faults
    assert storage_faults(site_scripts()) == []
    for text in (CORE, TOOLS):
        assert not re.search(r"\b(localStorage|sessionStorage|indexedDB)\b", text)
    assert "journal" not in code_only(APP[APP.index(MEMORY_START):APP.index(MEMORY_END)]).lower()
    for name in ("saveFile", "saveMoney", "setRemember", "restoreKept"):
        assert "journal" not in re.split(r"\n  function ", APP.split(f"\n  function {name}(")[1])[0].lower(), name
    assert "a.download = 'decision_journal.csv'" in APP
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "decision_journal" in ignored
