"""Audit B, batch F1 (AUD-B-01, AUD-B-02): the LIVE hand-kept config files are checked by RULES, never by their
current entries, and a routine renewal (runbook 5.2 C: a new dated entry, the next year's holiday list, a weekly
benchmark refresh) keeps the whole suite green.

Behaviour tests (expiry, notes, blocking) read the frozen copy of 11 Dec 2026 (engine/tests/frozen_config.py).
The planted renewals below use obvious PLACEHOLDER values in a temp copy (status PLACEHOLDER, example.invalid
sources, status UNVERIFIED, notes "TEST PLACEHOLDER"): never a real rate, yield, index level or holiday date, and nothing is written to engine/config/."""
import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
import backtest as bt  # noqa: E402
from ops import benchmarks_refresh as br  # noqa: E402
from ops import expiry  # noqa: E402
import frozen_config as frozen  # noqa: E402

LIVE = ENGINE / "config"
_CONTRACT = json.loads((ENGINE.parent / "website" / "data" / "contract_latest_2_1.json").read_text(encoding="utf-8"))
STATUS_ENUM = set(_CONTRACT["properties"]["tax_constants"]["properties"]["values"]["properties"]["ppf_rate"]
                  ["properties"]["status"]["enum"])            # latest.json refuses any other status (the run fails)
CIRCULARS = "https://nsearchives.nseindia.com/content/circulars/"


def _d(s):
    return dt.date.fromisoformat(str(s)[:10])


# ------------------------------------------------------------------ the rules (shared by live and planted copies)
def costs_rule_errors(costs: dict) -> list[str]:
    """Every dated list of the four expiry families: ISO effective_from strictly ascending (one entry per date), a
    value and a source on every entry, the NEWEST entry carries an end (valid_until or review_by, O-7) not before
    its own effective_from. Superseded entries may keep their old end (they end at the next entry)."""
    errs = []
    for section in expiry.COSTS_FAMILIES:
        for key, entries in (costs.get(section) or {}).items():
            if not isinstance(entries, list):
                continue
            dated = [e for e in entries if isinstance(e, dict) and "effective_from" in e]
            if len(dated) != len(entries):
                errs.append(f"{key}: an entry without effective_from")
                continue
            froms = [e["effective_from"] for e in dated]
            try:
                days = [_d(f) for f in froms]
            except ValueError:
                errs.append(f"{key}: effective_from not an ISO date")
                continue
            if days != sorted(set(days)) or len(set(days)) != len(days):
                errs.append(f"{key}: effective_from not strictly ascending {froms}")
            for e in dated:
                if e.get("value") is None or not str(e.get("source") or "").strip():
                    errs.append(f"{key} {e['effective_from']}: value or source missing")
                if e.get("status") not in STATUS_ENUM:
                    errs.append(f"{key} {e['effective_from']}: status {e.get('status')!r} not one of {sorted(STATUS_ENUM)}")
            last = dated[-1]
            ends = [_d(last[k]) for k in ("valid_until", "review_by") if last.get(k)]
            if not ends:
                errs.append(f"{key}: the newest entry ({last['effective_from']}) has no valid_until / review_by")
            elif min(ends) < _d(last["effective_from"]):
                errs.append(f"{key}: the newest entry ends before it starts")
    return errs


def holiday_rule_errors(doc: dict) -> list[str]:
    """VERIFIED; every year's dates are weekdays of that year, unique; valid_until of a year = 31 Dec of it; every
    listed year is named in the title of an NSE circular cited in the file (source_title or an amendment) whose URL
    is on nsearchives.nseindia.com/content/circulars/ - a year is only ever copied from NSE's own circular."""
    errs = []
    if doc.get("status") != "VERIFIED":
        errs.append("status is not VERIFIED")
    cited = [(doc.get("source_url") or "", doc.get("source_title") or "")]
    cited += [(a.get("source_url") or "", a.get("source_title") or "") for a in doc.get("amendments") or []]
    for year, items in (doc.get("years") or {}).items():
        days = [_d(it["date"]) for it in items]
        if any(d.year != int(year) or d.weekday() >= 5 for d in days) or len(set(days)) != len(days):
            errs.append(f"{year}: a date outside the year, on a weekend, or listed twice")
        if (doc.get("valid_until") or {}).get(year) != f"{year}-12-31":
            errs.append(f"{year}: valid_until is not {year}-12-31")
        if not any(url.startswith(CIRCULARS) and year in title for url, title in cited):
            errs.append(f"{year}: no NSE circular naming {year} is cited (source_title / amendments)")
    for year, items in (doc.get("special_sessions") or {}).items():
        if any(_d(it["date"]).year != int(year) for it in items):
            errs.append(f"special session listed under the wrong year {year}")
    return errs


def benchmark_rule_errors(folder: Path) -> list[str]:
    """The manifest's review_by follows its own basis: a weekly refresh (B4-9) = the OLDEST last_date + 35 days; a
    hand-run probe = after the newest last_date. The files load with no problem and keep the history committed on
    9 Dec 2026 (1246 TRI rows to 2026-12-08, 2021-12-01 first; append-only).
    MB-4b: long-history files (history "long", <key>_long.csv, merged by `benchmarks.py merge-long`) are never
    refreshed weekly, so review_by counts the 5-year files only, and the 9 Dec 2026 history is checked on each 5-year
    file itself; each long file must match its own sha256, be listed in long_history.files and start before
    2021-12-01."""
    import csv
    import hashlib
    errs = []
    man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    five = {n: e for n, e in man["files"].items() if e.get("history") != "long"}
    longs = {n: e for n, e in man["files"].items() if e.get("history") == "long"}
    lasts = [e["last_date"] for e in five.values()]
    rb = man.get("review_by")
    if not rb:
        errs.append("manifest has no review_by")
    elif man.get("expiry_basis") == br.REVIEW_BASIS:
        want = (_d(min(lasts)) + dt.timedelta(days=br.REVIEW_AFTER_DAYS)).isoformat()
        if rb != want:
            errs.append(f"weekly-refresh review_by {rb} != oldest last_date + {br.REVIEW_AFTER_DAYS} days ({want})")
    elif _d(rb) <= _d(max(lasts)):
        errs.append(f"review_by {rb} is not after the newest last_date {max(lasts)}")
    res = bt.load_benchmarks(folder)
    if res["problems"]:
        errs.append(f"load problems: {res['problems'][:3]}")
    for idx in ("NIFTY 50", "NIFTY200 MOMENTUM 30", "NIFTY200 QUALITY 30"):
        own = [n for n, e in five.items() if str(e.get("index_name", "")).upper() == idx
               and "total return" in str(e.get("kind", "")).lower()]
        pts = {}
        if len(own) == 1:
            with open(folder / own[0], encoding="utf-8", newline="") as fh:
                pts = {r["date"]: r["tri"] for r in csv.DictReader(fh)}
        if min(pts, default="") != "2021-12-01" or len([d for d in pts if d <= "2026-12-08"]) != 1246:
            errs.append(f"{idx}: the history committed on 9 Dec 2026 is not intact")
    listed = set((man.get("long_history") or {}).get("files") or [])
    for n, e in longs.items():
        if not (folder / n).exists() or hashlib.sha256((folder / n).read_bytes()).hexdigest() != e.get("sha256"):
            errs.append(f"{n}: missing or does not match its own sha256")
        if n not in listed:
            errs.append(f"{n}: not listed in long_history.files")
        if not n.endswith("_long.csv") or str(e.get("first_date") or "9") >= "2021-12-01":
            errs.append(f"{n}: not a long-history file that starts before 2021-12-01")
    if listed - set(longs):
        errs.append(f"long_history lists files that the manifest does not: {sorted(listed - set(longs))}")
    return errs


# ------------------------------------------------------------------ the live files
def test_live_costs_follow_the_rules():
    assert costs_rule_errors(json.loads((LIVE / "costs_tax.json").read_text(encoding="utf-8"))) == []


def test_live_holiday_list_follows_the_rules():
    assert holiday_rule_errors(json.loads((LIVE / "nse_holidays.json").read_text(encoding="utf-8"))) == []


def test_live_benchmarks_follow_the_rules():
    assert benchmark_rule_errors(LIVE / "benchmarks") == []


def test_the_frozen_copy_is_the_files_of_main_298ca24_unedited():
    """The fixture is a copy, never a second source of truth: 2026 list only, PPF to 2026-12-31, benchmark files
    reviewed by 2027-06-08 (if this ever fails, the fixture was edited - restore it from git, do not 'update' it)."""
    c, h = frozen.costs(), frozen.doc("nse_holidays.json")
    assert c["other_instruments"]["ppf_rate"][-1]["valid_until"] == "2026-12-31"
    assert c["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"][-1]["valid_until"] == "2027-03-10"
    assert sorted(h["years"]) == ["2026"]
    assert frozen.doc("benchmarks/manifest.json")["review_by"] == "2027-06-08"
    assert costs_rule_errors(c) == [] and holiday_rule_errors(h) == []


# ------------------------------------------------------------------ planted renewals (PLACEHOLDER values)
def plant_renewals(cfg: Path) -> None:
    """Runbook 5.2 C done by the book, with placeholders: a new PPF quarter, the next 91-day T-bill entry (from the
    day the one in force ends) and a 2027 holiday list with its (placeholder) circular cited."""
    p = cfg / "costs_tax.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    ppf = c["other_instruments"]["ppf_rate"]
    nxt = (_d(ppf[-1]["valid_until"]) + dt.timedelta(days=1))
    ppf.append({"value": 0.0123, "effective_from": nxt.isoformat(),
                "valid_until": (dt.date(nxt.year + (nxt.month + 2) // 12, (nxt.month + 2) % 12 + 1, 1)
                                - dt.timedelta(days=1)).isoformat(),
                "status": "UNVERIFIED", "source": "https://example.invalid/placeholder-not-a-real-rate",
                "note": "TEST PLACEHOLDER (AUD-B-01) - not a real PPF rate"})
    tb = c["risk_free_and_cash_yield"]["tbill_91d_cutoff_yield"]
    start = _d(tb[-1]["valid_until"])
    tb.append({"value": 0.0123, "effective_from": start.isoformat(),
               "valid_until": (start + dt.timedelta(days=91)).isoformat(),
               "status": "UNVERIFIED", "source": "https://example.invalid/placeholder-not-a-real-yield",
               "note": "TEST PLACEHOLDER (AUD-B-01) - not a real T-bill yield"})
    p.write_text(json.dumps(c, indent=1), encoding="utf-8")
    h = cfg / "nse_holidays.json"
    d = json.loads(h.read_text(encoding="utf-8"))
    year = str(max(int(y) for y in d["years"]) + 1)
    d["years"][year] = [{"date": f"{year}-12-31" if dt.date(int(year), 12, 31).weekday() < 5 else f"{year}-12-30",
                         "description": "TEST PLACEHOLDER (AUD-B-01) - not an NSE date"}]
    d["valid_until"][year] = f"{year}-12-31"
    d.setdefault("amendments", []).append({"source_url": CIRCULARS + "PLACEHOLDER.pdf",
                                           "source_title": f"TEST PLACEHOLDER circular for the calendar year {year}"})
    h.write_text(json.dumps(d, indent=1), encoding="utf-8")


def test_a_renewal_by_the_runbook_passes_the_rules_and_clears_the_flags(tmp_path, monkeypatch):
    cfg = tmp_path / "c"
    shutil.copytree(frozen.FROZEN, cfg)                          # renew the frozen state: same dates every year
    plant_renewals(cfg)
    costs = json.loads((cfg / "costs_tax.json").read_text(encoding="utf-8"))
    assert costs_rule_errors(costs) == []
    assert holiday_rule_errors(json.loads((cfg / "nse_holidays.json").read_text(encoding="utf-8"))) == []
    day = dt.date(2027, 1, 5)
    rows = {r["key"]: r for r in expiry.report(day, config=cfg)}
    assert rows["ppf_rate"]["expired"] is False and rows["ppf_rate"]["end"] == "2027-03-31"
    assert not rows["nse_holidays_2027"].get("missing") and rows["nse_holidays_2027"]["expired"] is False
    assert expiry.report(dt.date(2027, 3, 11), config=cfg) and \
        {r["key"]: r for r in expiry.report(dt.date(2027, 3, 11), config=cfg)}["tbill_91d_cutoff_yield"]["expired"] is False
    # the engine end to end on that renewed copy: no PPF out-of-date note, no missing-holiday note
    import run_daily
    frozen.use(monkeypatch, cfg)
    out = tmp_path / "d.json"
    assert run_daily.main(["--dry-run", "--now", "2027-01-05T19:30:00+05:30", "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    codes = [n["code"] for n in doc["freshness"]["notes"]]
    assert "CONSTANT_OUT_OF_DATE_PPF_RATE" not in codes and "HOLIDAY_LIST_MISSING_2027" not in codes
    assert doc["tax_constants"]["values"]["ppf_rate"]["expired"] is False


def test_the_same_dry_run_on_the_frozen_copy_does_flag_both(tmp_path, monkeypatch):
    import run_daily
    frozen.use(monkeypatch)
    out = tmp_path / "d.json"
    assert run_daily.main(["--dry-run", "--now", "2027-01-05T19:30:00+05:30", "--out", str(out)]) == 0
    codes = [n["code"] for n in json.loads(out.read_text())["freshness"]["notes"]]
    assert "CONSTANT_OUT_OF_DATE_PPF_RATE" in codes and "HOLIDAY_LIST_MISSING_2027" in codes


def renew_every_dated_entry(costs: dict) -> list[str]:
    """Audit 11-2: what the yearly renewal does to the LIVE file, in memory: after every entry that ends (or is to be
    reviewed) one more entry from the next day on, PLACEHOLDER source, same value (no rate is invented). -> its keys."""
    done = []

    def walk(o):
        for k, v in o.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and "effective_from" in v[0]:
                e = max(v, key=lambda x: x["effective_from"])
                end = e.get("valid_until") or e.get("review_by")
                if end:
                    start = _d(end) + dt.timedelta(days=1)
                    v.append({**e, "effective_from": start.isoformat(), "read_on": start.isoformat(),
                              "source": "https://example.invalid/placeholder-not-a-real-source",
                              "source_title": "TEST PLACEHOLDER (audit 11-2)",
                              **{x: (start + dt.timedelta(days=364)).isoformat() for x in ("valid_until", "review_by") if x in e}})
                    done.append(k)
            elif isinstance(v, dict):
                walk(v)
    walk(costs)
    return done


def test_next_years_rates_do_not_turn_the_tests_of_this_years_entries_red(monkeypatch, tmp_path):
    """Audit 11-2: the tests that name one entry (its value, source, date) must find it by its date, so they still pass on
    the day the next entry is added behind it."""
    import unittest

    import costs_tax
    import test_b6c_money
    import test_rn6_tax_features as rn6
    import test_scoring_costs_tax as sct
    import test_website_v4 as web
    costs = json.loads(costs_tax.CONFIG_PATH.read_text(encoding="utf-8"))
    done = renew_every_dated_entry(costs)
    assert {"stcg_rate", "ltcg_annual_exemption_inr", "loss_carry_forward_years", "nse_tick_size", "stamp_duty_buy_rate",
            "stt_equity_fund_redemption_rate", "ltcg_grandfathering_acquired_before"} <= set(done)
    p = tmp_path / "costs_tax.json"
    p.write_text(json.dumps(costs), encoding="utf-8")
    monkeypatch.setattr(costs_tax, "CONFIG_PATH", p)
    monkeypatch.setattr(sct, "load_constants", lambda *a, **k: json.loads(p.read_text(encoding="utf-8")))
    monkeypatch.setattr(rn6, "COSTS", costs)
    monkeypatch.setattr(rn6, "CG", costs["capital_gains_listed_equity_and_equity_mf"])
    rn6.test_new_entries_are_verified_from_the_income_tax_department_pages()
    rn6.test_vector_extra_constants_are_the_costs_file_entries()
    web.test_tick_edge_vectors_match_the_engine_band_rule()
    res = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(sct.NseTickSizeTests))
    assert res.wasSuccessful(), res.failures + res.errors
    duty = costs["trading_costs_equity_delivery_nse"]["stamp_duty_buy_rate"]
    assert duty[-1]["source"].startswith("https://example.invalid")          # the renewed file really has a later entry
    monkeypatch.setattr(test_b6c_money, "COSTS", {**costs, "trading_costs_equity_delivery_nse": {
        **costs["trading_costs_equity_delivery_nse"], "sebi_fee_rate": test_b6c_money.COSTS[
            "trading_costs_equity_delivery_nse"]["sebi_fee_rate"],
        "stamp_duty_buy_rate": [{**e, "source": "https://egazette.gov.in/placeholder.pdf"} if "example.invalid" in e["source"]
                                else e for e in duty]}})       # a renewal by the book cites a PDF of another office
    test_b6c_money.test_sebi_fee_and_stamp_duty_cite_primary_sources()


def test_costs_rules_refuse_a_status_the_daily_run_would_reject():
    c = json.loads(json.dumps(frozen.costs()))
    c["other_instruments"]["ppf_rate"][-1]["status"] = "PLACEHOLDER"
    assert any("status 'PLACEHOLDER'" in e for e in costs_rule_errors(c))


@pytest.mark.parametrize("bad", ["no_circular", "weekend", "valid_until"])
def test_holiday_rules_refuse_a_guessed_or_malformed_year(bad, tmp_path):
    cfg = tmp_path / "c"
    shutil.copytree(frozen.FROZEN, cfg)
    plant_renewals(cfg)
    d = json.loads((cfg / "nse_holidays.json").read_text(encoding="utf-8"))
    if bad == "no_circular":
        d["amendments"] = [a for a in d["amendments"] if "PLACEHOLDER" not in a["source_title"]]
    elif bad == "weekend":
        d["years"]["2027"] = [{"date": "2027-01-02", "description": "TEST PLACEHOLDER Saturday"}]
    else:
        d["valid_until"]["2027"] = "2027-06-30"
    assert holiday_rule_errors(d)


def test_costs_rules_refuse_a_new_entry_without_an_end_or_out_of_order():
    c = json.loads(json.dumps(frozen.costs()))
    c["other_instruments"]["ppf_rate"].append({"value": 0.0123, "effective_from": "2027-01-01", "status": "PLACEHOLDER",
                                               "source": "https://example.invalid/p"})
    assert any("no valid_until" in e for e in costs_rule_errors(c))
    c = json.loads(json.dumps(frozen.costs()))
    c["other_instruments"]["ppf_rate"].insert(0, {"value": 0.0123, "effective_from": "2027-01-01",
                                                  "valid_until": "2027-03-31", "source": "https://example.invalid/p"})
    assert any("ascending" in e for e in costs_rule_errors(c))


def test_a_weekly_benchmark_refresh_keeps_the_suite_rules_green(tmp_path):
    """AUD-B-02 planted: one PLACEHOLDER row per file appended through the real append-only guard."""
    stored, fetched = tmp_path / "stored", tmp_path / "fetched"
    shutil.copytree(LIVE / "benchmarks", stored)
    shutil.copytree(LIVE / "benchmarks", fetched)
    man = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
    last = max(e["last_date"] for e in man["files"].values())
    new = _d(last) + dt.timedelta(days=1)
    while new.weekday() >= 5:
        new += dt.timedelta(days=1)
    for f in fetched.glob("*.csv"):
        lines = f.read_text(encoding="utf-8").splitlines()
        vals = [f"{float(x) * 1.001:.2f}" for x in lines[-1].split(",")[1:]]     # PLACEHOLDER, never committed
        f.write_text("\n".join(lines + [",".join([new.isoformat()] + vals)]) + "\n", encoding="utf-8")
    vp = tmp_path / "validate.json"
    vp.write_text(json.dumps({**man["validation"], "ok": True}))   # what engine/benchmarks.py validate writes
    rc = br.main(["--stored", str(stored), "--fetched", str(fetched), "--validation", str(vp),
                  "--today", (new + dt.timedelta(days=1)).isoformat(), "--holidays", str(LIVE / "nse_holidays.json")])
    assert rc == 0
    after = json.loads((stored / "manifest.json").read_text(encoding="utf-8"))
    assert after["expiry_basis"] == br.REVIEW_BASIS and after["review_by"] != man["review_by"] or \
        man.get("expiry_basis") == br.REVIEW_BASIS
    assert benchmark_rule_errors(stored) == []
    from algo.data import load_benchmark_dir
    assert load_benchmark_dir(stored)["problems"] == []


def test_benchmark_rules_still_catch_an_edited_long_file_and_a_cut_five_year_file(tmp_path):
    """MB-4b: counting long files apart does not weaken the rules - a long file that no longer matches its own sha256
    is caught, and the 9 Dec 2026 history is still required of the 5-year file itself (a long file cannot stand in)."""
    d = tmp_path / "bm"
    shutil.copytree(LIVE / "benchmarks", d)
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    longs = [n for n, e in man["files"].items() if e.get("history") == "long"]
    if not longs:
        pytest.skip("no long-history files committed")
    p = d / longs[0]
    p.write_text(p.read_text(encoding="utf-8") + "2099-01-01,1\n", encoding="utf-8")     # PLACEHOLDER edit
    assert any(longs[0] in e and "sha256" in e for e in benchmark_rule_errors(d))
    d2 = tmp_path / "bm2"
    shutil.copytree(LIVE / "benchmarks", d2)
    f = d2 / "nifty50_tri.csv"
    lines = f.read_text(encoding="utf-8").splitlines()
    f.write_text("\n".join([lines[0]] + lines[2:]) + "\n", encoding="utf-8")            # first row (2021-12-01) cut
    m2 = json.loads((d2 / "manifest.json").read_text(encoding="utf-8"))
    import hashlib
    m2["files"]["nifty50_tri.csv"]["sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()  # even with a matching sha
    (d2 / "manifest.json").write_text(json.dumps(m2), encoding="utf-8")
    assert "NIFTY 50: the history committed on 9 Dec 2026 is not intact" in benchmark_rule_errors(d2)


# ------------------------------------------------------------------ OH-4 A (G100, AUD-B-01 note)
PLAUSIBILITY = LIVE / "plausibility.json"
FROZEN_PINS = ENGINE / "tests" / "fixtures" / "frozen_config_2026-12-11.sha256.json"


def plausibility_errors(costs: dict, bounds_doc: dict) -> list[str]:
    """G100 (3): every numeric entry of every bounded key of the costs file must lie inside engine/config/plausibility.json
    [min, max] (a typo such as 0.2 for 0.02 or a x10 value fails); every numeric key of the four families must HAVE a
    bound (a new key needs one, with its basis). Bounds are wide on purpose: a routine renewal passes."""
    errs, bounds = [], bounds_doc["bounds"]
    seen = set()
    for section in expiry.COSTS_FAMILIES:
        for key, entries in (costs.get(section) or {}).items():
            if not isinstance(entries, list):
                continue
            for e in entries:
                v = e.get("value") if isinstance(e, dict) else None
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue                                      # dict / list / bool values are not single rates
                name = f"{section}.{key}"
                seen.add(name)
                b = bounds.get(name)
                if b is None:
                    errs.append(f"{name}: no bound in plausibility.json (add min, max and basis)")
                else:
                    # MB-1 (G060): a key whose values differ x1000 between periods carries per-period windows; an
                    # entry is checked against the window of its effective_from (the newest window starting on or
                    # before it)
                    win = [w for w in b.get("windows") or [] if str(w["from"]) <= str(e.get("effective_from"))]
                    lo, hi = (win[-1]["min"], win[-1]["max"]) if win else (b["min"], b["max"])
                    if not lo <= v <= hi:
                        errs.append(f"{name} {e.get('effective_from')}: {v} outside [{lo}, {hi}]")
    errs += [f"{n}: bound for a key the costs file no longer has" for n in bounds if n not in seen]
    return errs


def test_live_costs_inside_plausibility_bounds():
    doc = json.loads(PLAUSIBILITY.read_text(encoding="utf-8"))
    assert plausibility_errors(json.loads((LIVE / "costs_tax.json").read_text(encoding="utf-8")), doc) == []


def test_a_planted_x10_value_fails_the_plausibility_bounds():
    """0.001 STT typed as 0.01, a 15% STCG typed as 150%, exchange fee x10: each is caught; the real values pass."""
    doc = json.loads(PLAUSIBILITY.read_text(encoding="utf-8"))
    live = json.loads((LIVE / "costs_tax.json").read_text(encoding="utf-8"))
    assert plausibility_errors(live, doc) == []
    hit = 0
    for section in expiry.COSTS_FAMILIES:
        for key, entries in live[section].items():
            if not isinstance(entries, list) or isinstance(entries[-1].get("value"), (bool, dict, list, str)):   # RN-6: a date (str) is not a rate
                continue
            if not entries[-1]["value"]:
                continue                                          # a true zero (brokerage, surcharge) has no x10
            bad = json.loads(json.dumps(live))
            bad[section][key][-1]["value"] = entries[-1]["value"] * 10
            errs = plausibility_errors(bad, doc)
            assert errs and f"{section}.{key}" in errs[0], (section, key)
            hit += 1
    assert hit >= 15
    bad = json.loads(json.dumps(live))
    bad["trading_costs_equity_delivery_nse"]["brokerage_rate"][-1]["value"] = 0.05      # a zero typed as 5%
    assert plausibility_errors(bad, doc)


def test_plausibility_file_is_sourced_and_says_what_it_is():
    doc = json.loads(PLAUSIBILITY.read_text(encoding="utf-8"))
    assert "costs_tax.json" in doc["_about"] and "not invented" in doc["_about"] and "17 Dec 2026" in doc["_about"]
    for name, b in doc["bounds"].items():
        assert b["min"] <= b["max"] and str(b["basis"]).strip(), name


def _tree_sha256(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def test_frozen_fixture_sha256():
    """G100 (2): the frozen copy is byte for byte what was committed on 11 Dec 2026 - every file, a sha256 each
    (the old check read 4 fields). A fixture edited, added or removed fails here; restore it from git, never re-pin
    it to make a test pass."""
    pins = json.loads(FROZEN_PINS.read_text(encoding="utf-8"))
    assert pins["folder"] == "frozen_config_2026-12-11" and pins["files"]
    assert _tree_sha256(frozen.FROZEN) == pins["files"]


def test_frozen_fixture_sha256_catches_an_edit(tmp_path):
    copy = tmp_path / "f"
    shutil.copytree(frozen.FROZEN, copy)
    (copy / "nse_holidays.json").write_text((copy / "nse_holidays.json").read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert _tree_sha256(copy) != json.loads(FROZEN_PINS.read_text(encoding="utf-8"))["files"]


def test_frozen_helper_docstring_states_the_rule_that_is_enforced():
    """G100 (1): the helper claimed 'entries never overlap' (no such rule). The rule that IS checked: effective_from
    strictly ascending, one entry per date - so a date resolves to exactly one in-force entry."""
    text = (ENGINE / "tests" / "frozen_config.py").read_text(encoding="utf-8")
    assert "never overlap" not in text and "one in-force entry" in text
    dup = json.loads((LIVE / "costs_tax.json").read_text(encoding="utf-8"))
    rows = dup["capital_gains_listed_equity_and_equity_mf"]["stcg_rate"]
    rows.append(dict(rows[-1]))                                    # a second entry for the same date
    assert any("strictly ascending" in e for e in costs_rule_errors(dup))
