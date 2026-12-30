"""RN-6 (G077, register PLAN-T): the browser tax features - per-demat FIFO lots, the capital-gains set-off order, the
Feb-Mar harvest preview and the idle-cash comparison (website/assets/wealth_core.js; vectors in
website/data/test_vectors.json, run in node by website/tests/test_wealth_core.mjs).

The Python side (AD4):
* the constants the RN-6 vectors add (rn6_tc_extra) are exactly the engine/config/costs_tax.json entries in force on
  the vector date, and every new RN-6 entry is VERIFIED from the Income Tax Department's own page with its date;
* the set-off and idle-cash expectations are recomputed here independently from costs_tax.json (costs_tax.rate_on /
  is_long_term), so a number typed into a vector by hand fails.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import costs_tax

ROOT = Path(__file__).resolve().parents[2]
COSTS = json.loads((ROOT / "engine" / "config" / "costs_tax.json").read_text(encoding="utf-8"))
V = json.loads((ROOT / "website" / "data" / "test_vectors.json").read_text(encoding="utf-8"))
CG = COSTS["capital_gains_listed_equity_and_equity_mf"]
NEW = {("capital_gains_listed_equity_and_equity_mf", "ltcg_annual_exemption_inr"): "section-198-78",
       ("capital_gains_listed_equity_and_equity_mf", "loss_carry_forward_years"): "section-111-102",
       ("capital_gains_listed_equity_and_equity_mf", "ltcg_grandfathering_acquired_before"): "section-90-114",
       ("other_instruments", "stt_equity_fund_redemption_rate"): "section-98-55"}


def _on(day):
    return dt.date.fromisoformat(day)


def _rate(key, day, section="capital_gains_listed_equity_and_equity_mf"):
    return costs_tax.rate_on(COSTS[section][key], _on(day))[0]


def _fy27(section, key):
    """The entry of FY 2026-27, picked by its date: next year's entry comes after it (audit 11-2, AUD-B-01)."""
    return next(x for x in COSTS[section][key] if x["effective_from"] == "2026-04-01")


def _until_fy27(section, key):
    return [x for x in COSTS[section][key] if x["effective_from"] <= "2026-04-01"]


def test_new_entries_are_verified_from_the_income_tax_department_pages():
    for (section, key), page in NEW.items():
        e = _fy27(section, key)
        assert e["status"] == "VERIFIED" and e["source"] == f"https://www.incometaxindia.gov.in/w/{page}", key
        assert e["effective_from"] == "2026-04-01" and e["valid_until"] == "2027-03-31" and e["read_on"] == "2026-12-18", key
        assert e.get("law"), key
    # values the older SECONDARY entries already had: only the source got better, the number is the same
    cg = "capital_gains_listed_equity_and_equity_mf"
    assert [x["value"] for x in _until_fy27(cg, "ltcg_annual_exemption_inr")][-2:] == [125000, 125000]
    assert [x["value"] for x in _until_fy27(cg, "loss_carry_forward_years")] == [8, 8]
    assert _fy27("other_instruments", "stt_equity_fund_redemption_rate")["value"] == 1e-05
    assert _fy27(cg, "ltcg_grandfathering_acquired_before")["value"] == "2018-02-01"


def test_vector_extra_constants_are_the_costs_file_entries():
    x = V["rn6_tc_extra"]
    day = x["day"]
    assert day in V["constants"]
    sections = {"stt_equity_fund_redemption_rate": "other_instruments",
                "ltcg_grandfathering_acquired_before": "capital_gains_listed_equity_and_equity_mf"}
    assert set(x["values"]) == set(sections)
    for key, block in x["values"].items():
        e = [y for y in sorted(COSTS[sections[key]][key], key=lambda y: y["effective_from"]) if y["effective_from"] <= day]
        e = e[-1] if e else sorted(COSTS[sections[key]][key], key=lambda y: y["effective_from"])[0]
        assert block["value"] == e["value"] and block["source"] == e["source"] and block["status"] == e["status"], key


def _setoff(p, cf, surcharge, day):
    st, lt, stcl, ltcl = p.get("stcg", 0), p.get("ltcg", 0), p.get("stcl", 0), p.get("ltcl", 0)
    cf = cf or {}
    cst, clt = cf.get("stcl", 0), cf.get("ltcl", 0)
    for a, b in (("stcl", "st"), ("ltcl", "lt"), ("stcl", "lt"), ("cst", "st"), ("clt", "lt"), ("cst", "lt")):
        loss = {"stcl": stcl, "ltcl": ltcl, "cst": cst, "clt": clt}[a]
        gain = st if b == "st" else lt
        u = min(loss, gain)
        if b == "st":
            st -= u
        else:
            lt -= u
        if a == "stcl":
            stcl -= u
        elif a == "ltcl":
            ltcl -= u
        elif a == "cst":
            cst -= u
        else:
            clt -= u
    ex = _rate("ltcg_annual_exemption_inr", day)
    exempt = min(ex, lt)
    s = min(surcharge / 100, _rate("surcharge_cap_on_these_gains", day))
    tax = (st * _rate("stcg_rate", day) + (lt - exempt) * _rate("ltcg_rate", day)) * (1 + s) * (1 + _rate("health_education_cess", day))
    return {"net_stcg": st, "net_ltcg": lt, "exemption_unused": ex - exempt, "tax": tax, "cf": (stcl + cst, ltcl + clt)}


def test_setoff_vectors_recomputed_from_the_costs_file():
    day = V["rn6_tc_extra"]["day"]
    n = 0
    for v in V["capital_gains_setoff"]:
        if not v["expect"]["ok"]:
            continue
        got, e = _setoff(v["position"], v["carried"], v["surcharge_pct"], day), v["expect"]
        assert abs(got["tax"] - e["tax"]) < 0.011, v["id"]
        assert abs(got["exemption_unused"] - e["exemption_unused"]) < 0.011, v["id"]
        assert (round(got["cf"][0], 2), round(got["cf"][1], 2)) == (e["carry_forward"]["stcl"], e["carry_forward"]["ltcl"]), v["id"]
        n += 1
    assert n == 4


def test_idle_cash_vectors_recomputed_from_the_costs_file():
    day = V["rn6_tc_extra"]["day"]
    cess = _rate("health_education_cess", day)
    stt = costs_tax.rate_on(COSTS["other_instruments"]["stt_equity_fund_redemption_rate"], _on(day))[0]
    for v in V["idle_cash_one_month"]:
        a, d, o = v["amount"], v["days"], v["opts"]
        sp = o["surchargePct"] or 0
        lt = costs_tax.is_long_term(v["today"], (_on(v["today"]) + dt.timedelta(days=d)).isoformat())
        for p, e in v["expect"]["rows"].items():
            if not e["ok"]:
                assert p == "ARBITRAGE" and v.get("no_extra") and e["reason"] == "STT_RATE_MISSING"
                continue
            r = v["rates"][p]
            growth = a * ((1 + r["value"] / 100) ** (d / 365) - 1)
            if p == "FD":                            # P10-9: the printed rate; simple interest up to 6 months, then added every quarter
                y, m = divmod(_on(v["today"]).month + 5, 12)
                half_year = _on(v["today"]).replace(year=_on(v["today"]).year + y, month=m + 1)
                growth = a * ((1 + r["value"] / 400) ** (4 * d / 365) - 1) if _on(v["today"]) + dt.timedelta(days=d) > half_year else a * r["value"] / 100 * d / 365
            load = (a + growth) * r["exit_load_pct"] / 100 if p != "FD" and r.get("exit_load_pct") is not None and d <= (r.get("exit_load_within_days") or d) else 0.0
            if p in ("FD", "LIQUID"):
                tax = max(0.0, growth - load) * o["slabRatePct"] / 100 * (1 + sp / 100) * (1 + cess)
                net = growth - load - tax
            else:
                red = a + growth - load
                gain = red - a
                ex = min(max(0.0, gain), o["ltcgExemptionRemaining"] or 0) if lt else 0.0
                rate = _rate("ltcg_rate" if lt else "stcg_rate", day)
                tax = max(0.0, gain - ex) * rate * (1 + min(sp / 100, _rate("surcharge_cap_on_these_gains", day))) * (1 + cess)
                net = gain - red * stt - tax
            assert abs(tax - e["tax"]) < 0.011 and abs(net - e["net_gain"]) < 0.011, (v["id"], p)


def test_harvest_and_fifo_vectors_cite_the_act():
    for g in ("fifo_two_demats", "harvest_preview", "capital_gains_setoff", "idle_cash_one_month", "holdings_account_column"):
        assert V[g], g
    assert "Circular 768" in V["fifo_two_demats"][0]["note"]
    assert all("s.1" in v["note"] or "s.9" in v["note"] or "s.4" in v["note"] or "window" in v["note"] for v in V["harvest_preview"])
    assert "s.76" in V["idle_cash_one_month"][0]["note"] and "s.98" in V["idle_cash_one_month"][0]["note"]
