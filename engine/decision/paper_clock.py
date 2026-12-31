"""Batch B4, step L.1: the forward paper clock (D39 test 2; PROJECT_MASTER section 10.18 B4-3..B4-6).

From its start session the clock marks, for every NSE session up to the run's data date:
  * the MODEL paper ledger's value (rules.nav on the ledger replayed up to that session; pre-tax, after costs);
  * the official niftyindices TRI levels of NIFTY 50, NIFTY200 Momentum 30 and NIFTY200 Quality 30, read from
    the committed files in engine/config/benchmarks/ through manifest.json (sha256 checked; after the manifest's
    review_by the files are not used, rule O-8);
  * the 50/50 blend of the two factor TRIs (backtest.blend_curve, rule B2-4);
  * the index-fund tax shadow of each TRI (backtest.index_fund_shadow, rule 6A-8; NOT_COMPUTED while the
    costs_tax.json inputs are null);
  * the 12- and 24-month marks of D39 test 2 (due date, then the returns at the first session on or after it);
  * MB-3 (G041): the model value includes NSE dividends and idle-cash T-bill interest derived in the ledger replay;
  * MB-3 (G047): the model's after-tax value (default_after_tax_at) and, at the marks, D39 test 2 against the 50/50
    Momentum 30 + Quality 30 index-fund tax shadow, test 3 (critical-bug list), the 12-month early-warning line and
    the 24-month sunset rule (config switch_on);
  * MB-3 (G053): the five registered research variants; RN-2: each marked from its own replay (mark_variants) -
    a notional book with the variant's rule from its registration session, beside the model's rule replayed the same
    way; research only, never a ledger order; a fault marks it MISSING and never stops the run.

Rules: a level the files do not hold, or a model value that cannot be worked out, is MISSING - never interpolated,
never carried forward, never typed. The start is recorded once (paper_clock.json on branch paper-ledger, by the
first persisted run whose data date is on or after config start_not_before) and never moved. Every mark is
recomputed from the ledger and the files at each run, so a later refresh of the TRI files fills earlier MISSING
marks with the official levels. Research variants: config research_variants (D67, D82 #7).

latest.json gets only `performance.paper_clock`: returns since the start in percent, statuses and the mark dates;
no index level and no rupee value (the levels stay on the private data branch).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
CONFIG = ENGINE / "config" / "paper_clock.json"
FILE = "paper_clock.json"
SCHEMA = "paper-clock-1"
BLEND_KEY = "BLEND 50/50 MOMENTUM 30 + QUALITY 30 TRI"
MOM_KEY, QUAL_KEY, N50_KEY = "NIFTY200 MOMENTUM 30 TRI", "NIFTY200 QUALITY 30 TRI", "NIFTY 50 TRI"
MODEL_KEY = "MODEL PAPER LEDGER"
MODEL_AFTER_TAX_KEY = "MODEL PAPER LEDGER AFTER TAX"
SHADOW_PAIR_KEY = "SHADOW 50/50 MOMENTUM 30 + QUALITY 30 TRI"


def load_config(path=CONFIG) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def add_months(d: dt.date, months: int) -> dt.date:
    """Same day number `months` later; a day the month lacks becomes that month's last day (29 Feb -> 28 Feb)."""
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    first_next = dt.date(y + (m == 11), (m + 1) % 12 + 1, 1)
    return min(dt.date(y, m + 1, min(d.day, 28)) + dt.timedelta(days=max(d.day - 28, 0)),
               first_next - dt.timedelta(days=1))


def load_levels(bench_dir, lines: dict, asof: str | None = None) -> tuple[dict, dict]:
    """{line key: {date: level}} from the committed niftyindices TRI files, and {line key: status note}.
    A file that is missing, does not match its manifest sha256, or whose manifest review_by has passed (O-8) gives
    no levels for that line (its marks are MISSING with the reason)."""
    levels = {k: {} for k in lines}
    notes = {k: None for k in lines}
    if bench_dir is None:
        return levels, {k: "no benchmarks folder given" for k in lines}
    folder = Path(bench_dir)
    try:
        man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return levels, {k: "engine/config/benchmarks/manifest.json not readable" for k in lines}
    rb = man.get("review_by")
    files = man.get("files") if isinstance(man.get("files"), dict) else {}
    for key, spec in lines.items():
        want = str(spec.get("manifest_index_name", "")).upper()
        name, e = next(((n, f) for n, f in sorted(files.items()) if isinstance(f, dict)
                        and str(f.get("index_name", "")).upper() == want
                        and "total return" in str(f.get("kind", "")).lower()
                        and f.get("history") != "long"), (None, None))   # G179: never the frozen long file
        if name is None:
            notes[key] = f"the manifest lists no total-return file for {want}"
            continue
        if asof and rb and str(asof) > str(rb):
            notes[key] = f"benchmark files out of date since {rb} (manifest review_by): not used"
            continue
        path = folder / name
        try:
            data = path.read_bytes()
        except OSError:
            notes[key] = f"{name} named in the manifest but not found"
            continue
        if hashlib.sha256(data).hexdigest() != e.get("sha256"):
            notes[key] = f"{name} does not match the sha256 in its manifest: not used"
            continue
        for ln in data.decode("utf-8").splitlines()[1:]:
            parts = ln.strip().split(",")
            if len(parts) >= 2:
                try:
                    v = float(parts[1])
                except ValueError:
                    continue
                if v > 0:
                    levels[key][parts[0]] = v
        notes[key] = f"{name} ({e.get('source_url') or man.get('source') or 'niftyindices.com'}); last date " \
                     f"{max(levels[key]) if levels[key] else 'none'}"
    return levels, notes


def _fills_upto(events: list[dict], d: str) -> list[dict]:
    return [e for e in events if e.get("event") != "FILL" or str(e.get("date") or "") <= d]


def default_nav_at(events: list[dict], ps, start_value: float, *, calendar=None, costs: dict | None = None,
                   asof: str | None = None):
    """nav_at(date) -> MODEL value in rupees on that close (ledger replayed with the fills dated up to it), or None.
    AUD-B-06 (Audit B, 12 Dec 2026): None (MISSING) also when any position held has no close ON that date -
    rules.nav would carry its last close forward, and the clock would show a value nobody priced.
    G126 (B2-3): a holding across an unadjusted demerger is valued by rules.nav at its last pre-ex close
    (ESTIMATED_DEMERGER, inside the total), so the false fall of the unadjusted series never lowers the D39 marks.
    G041 (MB-3): with calendar + costs the value includes the income the replay derives (NSE dividends, idle-cash
    T-bill interest). The replay is path-consistent, so ONE replay to `asof` gives the income held on every earlier
    close (income.cum_by_day) - the same number as a replay cut at that close."""
    from decision import ledger as led, rules
    cum, days = {}, []
    if calendar is not None and costs is not None:
        upto = asof or max(calendar, default=None)
        if upto:
            full = led.replay(events, start_value, income=rules.store_income(ps, calendar, costs, upto))
            cum = full["income"]["cum_by_day"]
            days = sorted(cum)

    def nav_at(d: str):
        state = led.replay(_fills_upto(events, d), start_value)
        if days:
            import bisect
            k = bisect.bisect_right(days, d)
            if k:
                state["cash"] += cum[days[k - 1]]
        total, marks = rules.nav(state, ps, d)
        if total is not None and any(m is not None and not m.get("fresh") for m in marks.values()):
            return None
        return total
    return nav_at


def _pick(entries, day: str):
    """The dated entry in force on `day` (the earliest when the day is before all of them)."""
    rows = sorted((e for e in entries or [] if isinstance(e, dict) and e.get("effective_from")),
                  key=lambda e: e["effective_from"])
    chosen = next(iter(rows), None)
    for e in rows:
        if e["effective_from"] <= day:
            chosen = e
    return chosen


def after_tax_value(state: dict, marks: dict, total, day: str, costs: dict, cfg: dict | None = None) -> dict:
    """G047 (ST7-9, BA-1): the MODEL's value to an investor who redeems everything at the close of `day`.
    = pre-tax NAV (cash incl. derived income + open lots at the mark) - charges of selling the open lots (trade_cost,
    conservative slippage bucket) - capital-gains tax by financial year, chained with loss carry-forward
    (costs_tax.fy_tax carried_stcl / carried_ltcl) through the redemption at the mark - slab tax on dividends and
    idle-cash interest (costs_tax.json investor_income_tax_assumption: slab x (1 + surcharge) x (1 + cess)).
    Gains exclude STT (costs_tax.taxable_gain rule): deductible charges = recorded cost - STT worked out again from
    costs_tax.json for that trade. The ledger pays no tax from cash, so nothing is deducted twice (Step 12)."""
    import costs_tax
    sw = (cfg or load_config()).get("switch_on") or {}
    bucket = sw.get("redemption_slippage_bucket", "rank_101_200")
    if total is None:
        return {"status": "MISSING", "reason": "the pre-tax model value is not worked out on this close", "flags": []}
    flags = set((state.get("income") or {}).get("flags") or [])
    cg = costs["capital_gains_listed_equity_and_equity_mf"]
    inv = costs.get("investor_income_tax_assumption") or {}
    surch_e = _pick(inv.get("surcharge_rate"), day)
    surcharge = float(surch_e["value"]) if surch_e else 0.0

    def stt(side, value, on):
        return float(costs_tax.trade_cost(side, value, on, constants=costs).get("stt_inr") or 0.0)

    rows = []
    for r in state.get("realised") or []:
        g = (float(r["value_inr"]) - (float(r["cost_inr"]) - stt("sell", r["value_inr"], r["sell_date"]))
             - float(r["share"]) * (float(r["invested_inr"]) + float(r["buy_cost_inr"])
                                    - stt("buy", r["invested_inr"], r["buy_date"])))
        rows.append({"buy_date": r["buy_date"], "sell_date": r["sell_date"], "gain_inr": g})
        if r.get("value_status"):
            flags.add(r["value_status"].split()[0])
    redemption = 0.0
    for sym, p in sorted((state.get("positions") or {}).items()):
        m = marks.get(sym)
        if m is None:
            return {"status": "MISSING", "reason": f"{sym} cannot be valued on {day}", "flags": sorted(flags)}
        v = float(m["value"])
        sc = costs_tax.trade_cost("sell", v, day, liquidity_bucket=bucket, constants=costs)
        flags.update(f for f in sc.get("flags") or [] if f.startswith("EXPIRED_RATE:"))
        redemption += sc["total_inr"]
        g = v - (sc["total_inr"] - sc["stt_inr"]) - p["fraction"] * (
            float(p["invested_inr"]) + float(p.get("buy_cost_inr") or 0.0) - stt("buy", p["invested_inr"], p["entry_date"]))
        rows.append({"buy_date": p["entry_date"], "sell_date": day, "gain_inr": g})
        if m.get("estimated"):
            flags.add(str(m["estimated"]).split()[0])
    fys = sorted({costs_tax.financial_year(r["sell_date"]) for r in rows})
    cf_st = cf_lt = 0.0
    cg_tax, by_fy = 0.0, {}
    for fy in fys:
        part = [r for r in rows if costs_tax.financial_year(r["sell_date"]) == fy]
        res = costs_tax.fy_tax(part, carried_stcl=cf_st, carried_ltcl=cf_lt, surcharge_rate=surcharge,
                               constants=costs)
        flags.update(f for f in res.get("flags") or [] if f.startswith("EXPIRED_RATE:"))
        cf_st, cf_lt = res["carry_forward_stcl"], res["carry_forward_ltcl"]
        cg_tax += res["tax_inr"]
        by_fy[fy] = {"tax_inr": res["tax_inr"], "carry_forward_stcl": res["carry_forward_stcl"],
                     "carry_forward_ltcl": res["carry_forward_ltcl"]}
    inc = state.get("income") or {}
    credits = [(c["credited_on"], float(c["amount_inr"]), "dividend") for c in inc.get("credits") or []]
    credits += [(d, float(g), "interest") for d, g in inc.get("interest_by_day") or []]
    income_tax = 0.0
    for d, amt, kind in credits:
        slab_e, sur_e = _pick(inv.get("slab_rate"), d), _pick(inv.get("surcharge_rate"), d)
        if slab_e is None:
            return {"status": "MISSING", "reason": "costs_tax.json investor_income_tax_assumption.slab_rate missing",
                    "flags": sorted(flags)}
        sur = float(sur_e["value"]) if sur_e else 0.0
        if kind == "dividend" and sur > 0:
            flags.add("DIVIDEND_SURCHARGE_CAP_NOT_SOURCED")
        cess, info = costs_tax.rate_on(cg["health_education_cess"], d)
        flags.update(costs_tax._expired_flag("health_education_cess", info))
        income_tax += amt * float(slab_e["value"]) * (1 + sur) * (1 + float(cess))
    value = total - redemption - cg_tax - income_tax
    return {"status": "ok", "value_inr": round(value, 2), "pre_tax_nav_inr": round(total, 2),
            "redemption_charges_inr": round(redemption, 2), "capital_gains_tax_inr": round(cg_tax, 2),
            "income_tax_inr": round(income_tax, 2), "dividends_inr": round(float(inc.get("dividends_inr") or 0), 2),
            "interest_inr": round(float(inc.get("interest_inr") or 0), 2), "fy": by_fy,
            "flags": sorted(flags), "slippage_bucket": bucket}


def default_after_tax_at(events: list[dict], ps, start_value: float, *, calendar, costs: dict,
                         config: dict | None = None):
    """after_tax_at(date) -> after_tax_value(...) on that close (ledger + income replayed up to it), or None when
    the close cannot be valued (a position without a close ON that date, AUD-B-06)."""
    from decision import ledger as led, rules

    def at(d: str):
        state = led.replay(_fills_upto(events, d), start_value, income=rules.store_income(ps, calendar, costs, d))
        total, marks = rules.nav(state, ps, d)
        if total is None or any(m is not None and not m.get("fresh") for m in marks.values()):
            return None
        return after_tax_value(state, marks, total, d, costs, config)
    return at


def read_start(ledger_dir) -> dict | None:
    if ledger_dir is None:
        return None
    p = Path(ledger_dir) / FILE
    if not p.exists():
        return None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        dt.date.fromisoformat(doc["start_session"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        # audit 1 (P3-6): never a new start: the marks of 12 and 24 months would move without a word
        raise ValueError(f"{FILE} is damaged ({type(e).__name__}): put the last good one of branch paper-ledger back") from e
    return doc


def _ret(a, b):
    return round(100.0 * (b / a - 1.0), 4) if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a > 0 \
        else None


VARIANT_NOTE = ("Research only: a notional book replayed with the variant's rule from its registration session - never "
                "a ledger order, never a change to the live model (D44, D67).")


def _variant_row(v: dict, **kw) -> dict:
    row = {"id": v.get("id"), "family": v.get("family"), "name": v.get("name"),
           "registered_on": v.get("registered_on"), "status": v.get("status"),
           "mark_status": "MISSING", "return_since_start_pct": None, "start_session": None, "last_session": None,
           "sessions": 0, "model_replay_return_pct": None, "excess_pct_points": None, "reason": None,
           "research_only": True, "note": VARIANT_NOTE}
    row.update(kw)
    return row


def variant_marks(cfg: dict, reason: str | None = None) -> list[dict]:
    """G053: each registered research variant, MISSING with `reason` (no replay run in this build)."""
    why = reason or "RN-2 variant replay: no market-data store given to this run"
    return [_variant_row(v, reason=why) for v in cfg.get("research_variants") or []]


def mark_variants(clock: dict, variants: list[dict], store) -> list[dict]:
    """RN-2 (G053 engines): every registered variant replayed with its own rule from its registered_on date.

    clock: {"asof": data date}; variants: config research_variants; store: a backtest.Engine on the market-data
    store, or a callable returning one (built only when needed). Each variant = a fresh notional book at the engine's
    start value (the model's Rs 10 lakh), the variant's settings (backtest.FAMILIES[replay.backtest_family]) from the
    first store session on or after registered_on to `asof`, pre-tax after costs (the model line's basis), beside the
    model's own rule replayed the same way on the same dates. Nothing is written: no ledger order, no side file.
    Any fault -> that variant (or all) MISSING with the reason, never an exception (the daily run never stops)."""
    asof = str(clock.get("asof") or "")
    out = []
    try:
        import backtest as bt
        eng = None
        pending = [v for v in variants or [] if str(v.get("registered_on") or "9999") <= asof]
        if pending:
            eng = store() if callable(store) and not hasattr(store, "simulate") else store
            if eng is None:
                raise ValueError("no market-data store given")
        model_cache: dict = {}
        for v in variants or []:
            reg = str(v.get("registered_on") or "")
            if not reg or reg > asof:
                out.append(_variant_row(v, mark_status="NOT_STARTED",
                                        reason=f"registered on {reg or 'n/a'}; the replay starts on the first session on "
                                               f"or after it"))
                continue
            try:
                fam = ((v.get("replay") or {}).get("backtest_family"))
                f = bt.FAMILIES.get(fam)
                if f is None:
                    raise ValueError(f"no backtest family {fam!r} for this variant")
                days = [d for d in eng.cal if reg <= d <= asof]
                if not days:
                    out.append(_variant_row(v, mark_status="NOT_STARTED",
                                            reason=f"no store session from {reg} to {asof}"))
                    continue
                s0 = days[0]
                base = {**bt.default_settings(eng.model), **getattr(eng, "overrides", {})}

                def ret(settings):
                    eng.set_window(s0, asof)
                    c = eng.simulate(bt.Settings(settings), pay_tax=False, record_trades=True)
                    cv = c["curve"]
                    r = round(100 * (cv[-1][1] / cv[0][1] - 1), 4) if cv and cv[0][1] > 0 else None
                    return r, cv, c["trades"]

                r, cv, trades = ret({**base, **f["settings"]})
                if s0 not in model_cache:
                    model_cache[s0] = ret(base)[0]
                rm = model_cache[s0]
                out.append(_variant_row(
                    v, mark_status="RUNNING" if r is not None else "MISSING", return_since_start_pct=r,
                    start_session=s0, last_session=cv[-1][0] if cv else None, sessions=len(cv),
                    model_replay_return_pct=rm,
                    excess_pct_points=round(r - rm, 4) if r is not None and rm is not None else None,
                    buys=sum(1 for t in trades if t["side"] == "buy"),
                    sells=sum(1 for t in trades if t["side"] == "sell"),
                    rule_key=fam, basis="pre-tax after costs (costs_tax.json), notional book at the model's start value",
                    reason=None if r is not None else "the replay produced no value"))
            except Exception as e:                   # noqa: BLE001 - one variant's fault never stops the others
                out.append(_variant_row(v, reason=f"variant replay failed ({type(e).__name__}: {str(e)[:120]})"))
    except Exception as e:                           # noqa: BLE001 - the clock and the daily run never stop here
        return [_variant_row(v, reason=f"variant replay failed ({type(e).__name__}: {str(e)[:120]})")
                for v in variants or []]
    return out


def default_variant_engine(ps, bench_dir):
    """A backtest.Engine on the run's market-data store (built lazily by mark_variants)."""
    def make():
        import backtest as bt
        return bt.build_engine(Path(ps.root), Path(bench_dir) if bench_dir else None)
    return make


def build(*, ledger_dir, calendar: list, asof: str, persist: bool, costs: dict | None, bench_dir,
          nav_at=None, events=None, ps=None, start_value: float | None = None, config: dict | None = None,
          levels: dict | None = None, level_notes: dict | None = None, now: dt.datetime | None = None,
          after_tax_at=None, variant_engine=None) -> dict:
    """-> {"side": paper_clock.json content to write on paper-ledger (None = write nothing), "public": the
    latest.json performance.paper_clock block}. nav_at / after_tax_at / levels can be given (tests); otherwise they
    come from the ledger events + price store (with derived income, G041) and the committed TRI files.
    variant_engine (RN-2): a backtest.Engine or a callable returning one for the research-variant replays; default =
    one built on the price store's folder when `ps` is given; none -> every variant MISSING with the reason."""
    cfg = config or load_config()
    lines = cfg["lines"]
    rec = read_start(ledger_dir)
    start, recorded = (rec or {}).get("start_session"), (rec or {}).get("start_recorded_ist")
    not_before = cfg["start_not_before"]
    base = {"schema": SCHEMA, "status": "NOT_STARTED", "start_session": start, "asof": asof,
            "start_rule": cfg["start_rule"],
            "research_variants": variant_marks(cfg, None if ps is None and variant_engine is None else
                                               "RN-2 variant replay runs once the paper clock runs"),
            "research_variants_note": cfg.get("research_variants_note")}
    if events is not None:
        from decision import ledger as led
        base["ledger_fills"] = {"out_of_date_cost": led.out_of_date_fills(events),          # G063
                                "estimated_demerger": led.estimated_fills(events)}          # G156
    traded = min((d for e in events or [] if (d := str(e.get("signal_date") or e.get("date") or "")[:10]) >= not_before), default=asof)
    if not start and traded < asof:
        # audit 1 (P3-6): the paper portfolio has traded since the clock's first possible day, so there was a start and it is lost
        base.update(status="FAILED", reason=f"{FILE} is missing although the paper portfolio has events from {traded} on: put the last "
                                            "good one of branch paper-ledger back; no new start is written")
        return {"side": None, "public": base}
    if not start:
        if persist and asof >= not_before:
            start = asof
            recorded = (now or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))).isoformat(
                timespec="seconds")
        else:
            base["reason"] = (f"The paper clock starts with the first persisted run on a close on or after "
                              f"{not_before} (the first session after the batch B4 merge); not started yet.")
            return {"side": None, "public": base}
    if asof < start:
        base.update(status="NOT_STARTED", reason=f"data date {asof} is before the clock's start {start}")
        return {"side": None, "public": base}
    if levels is None:
        levels, level_notes = load_levels(bench_dir, lines, asof)
    level_notes = level_notes or {}
    upto = [d for d in calendar if d <= asof]
    if nav_at is None:
        nav_at = default_nav_at(events or [], ps, float(start_value or 0), calendar=upto, costs=costs, asof=asof) \
            if ps is not None and costs is not None else \
            default_nav_at(events or [], ps, float(start_value or 0)) if ps is not None else (lambda d: None)
    if after_tax_at is None:
        after_tax_at = default_after_tax_at(events or [], ps, float(start_value or 0), calendar=upto, costs=costs,
                                            config=cfg) if ps is not None and costs is not None else (lambda d: None)
    # RN-2 (G053 engines): each registered variant replayed from its own registration date (guarded inside)
    ve = variant_engine if variant_engine is not None else (default_variant_engine(ps, bench_dir)
                                                             if ps is not None and hasattr(ps, "root") else None)
    if ve is not None:
        base["research_variants"] = mark_variants({"asof": asof}, cfg.get("research_variants") or [], ve)
    days = [d for d in calendar if start <= d <= asof]
    if not days or days[0] != start:
        days = [start] + [d for d in days if d != start]
    sessions = []
    for d in days:
        row = {"date": d, "model_nav_inr": None, "levels": {}}
        try:
            v = nav_at(d)
            row["model_nav_inr"] = round(v, 2) if isinstance(v, (int, float)) else None
        except Exception:                        # a valuation failure is MISSING, never a crash
            row["model_nav_inr"] = None
        for k in lines:
            row["levels"][k] = levels.get(k, {}).get(d)
        sessions.append(row)

    from backtest import blend_curve, index_fund_shadow   # one rule for the blend (B2-4) and the shadow (6A-8)
    import costs_tax
    first, last = sessions[0], sessions[-1]
    sw = cfg.get("switch_on") or {}
    # MB-3: every shadow is worked out on the model's own start value (its NAV on the start session, else the
    # notional start value), so the yearly LTCG exemption has its real weight (on 100 it swallowed every LT gain)
    v0 = first["model_nav_inr"]
    v0_ok = isinstance(v0, (int, float)) and v0 > 0
    shadow_start = float(v0 if v0_ok else (start_value or 100.0))
    no_v0 = None if v0_ok else "model value missing on the start session"      # audit #2 B5: a reason, never a crash
    at_cache: dict = {}

    def at_value(day):
        if day not in at_cache:
            try:
                r = after_tax_at(day)
            except Exception as e:               # noqa: BLE001 - a valuation failure is MISSING, never a crash
                r = {"status": "MISSING", "reason": f"after-tax value failed ({type(e).__name__}: {str(e)[:80]})"}
            at_cache[day] = r if isinstance(r, dict) else {"status": "MISSING",
                                                           "reason": "a position could not be valued on this close"}
        return at_cache[day]

    def pair_value(day):
        """(after-tax value of the 50/50 shadow pair bought at shadow_start on the start session and redeemed at
        `day`, reason): one fy_tax on both funds' gains (one investor, one LTCG exemption)."""
        t2 = sw.get("test2") or {}
        keys, ws = t2.get("comparator") or [MOM_KEY, QUAL_KEY], t2.get("weights") or [0.5, 0.5]
        gross, gains, flags = 0.0, [], []
        for k, w in zip(keys, ws):
            curve = line_curve(k, day)
            if not curve or curve[0][0] != start or curve[-1][0] != day:
                return None, f"official {k} level missing on the start or {day}"
            if len(curve) == 1:
                curve = curve + curve
            sh = index_fund_shadow(curve, index_key=k, costs=costs, start_value=shadow_start * float(w))
            if sh.get("status") != "ok":
                return None, sh.get("reason") or f"{k} shadow not computed"
            gross += float(sh["end_value_before_tax"]) - float(sh["exit_load_inr"] or 0.0)
            gains.append({"buy_date": start, "sell_date": day, "gain_inr": float(sh["gain_inr"])})
        # audit #3 A13: the surcharge the model's own after-tax value pays (0 today)
        sur = _pick((costs.get("investor_income_tax_assumption") or {}).get("surcharge_rate"), day)
        tax = costs_tax.fy_tax(gains, surcharge_rate=float(sur["value"]) if sur else 0.0, constants=costs)
        return gross - tax["tax_inr"], None

    def line_curve(k, upto=None):
        return [[s["date"], s["levels"][k]] for s in sessions
                if s["levels"].get(k) is not None and (upto is None or s["date"] <= upto)]

    def returns_at(day: str) -> list[dict]:
        row = next((s for s in sessions if s["date"] == day), None)
        out = []
        m0, m1 = first["model_nav_inr"], row["model_nav_inr"] if row else None
        out.append({"key": MODEL_KEY, "label": "Model paper ledger (pre-tax, after costs)", "glossary": "paper_clock",
                    "return_since_start_pct": _ret(m0, m1),
                    "status": "ok" if _ret(m0, m1) is not None else "MISSING",
                    "reason": None if _ret(m0, m1) is not None else
                    "model value not worked out on the start or this session (a position could not be valued)"})
        for k, spec in lines.items():
            a, b = first["levels"].get(k), (row or {}).get("levels", {}).get(k)
            r = _ret(a, b)
            out.append({"key": k, "label": spec.get("label", k), "glossary": spec.get("glossary"),
                        "return_since_start_pct": r, "status": "ok" if r is not None else "MISSING",
                        "reason": None if r is not None else
                        f"official level missing on {'the start ' + start if a is None else day}: "
                        + (level_notes.get(k) or "not in the committed file")})
        mom, qual = line_curve(MOM_KEY, day), line_curve(QUAL_KEY, day)
        ok = bool(mom and qual and mom[0][0] == start and qual[0][0] == start and mom[-1][0] == day
                  and qual[-1][0] == day)
        r = None
        if ok and day == start:
            r = 0.0
        elif ok:
            bc = blend_curve(mom, qual, start_value=100.0)
            r = _ret(bc[0][1], bc[-1][1]) if len(bc) >= 2 and bc[-1][0] == day else None
        out.append({"key": BLEND_KEY, "label": "50/50 blend Momentum 30 + Quality 30 TRI", "glossary": "blend_50_50_tri",
                    "return_since_start_pct": r, "status": "ok" if r is not None else "MISSING",
                    "reason": None if r is not None else "needs both factor TRI levels on the start and this session"})
        for k, spec in lines.items():
            curve = line_curve(k, day)
            sh = index_fund_shadow(curve, index_key=k, costs=costs, start_value=shadow_start) \
                if curve and curve[0][0] == start and curve[-1][0] == day else \
                {"status": "MISSING", "reason": "official TRI level missing on the start or this session"}
            ok_sh = sh.get("status") == "ok"
            r = round(100.0 * (sh["end_value_after_tax"] / shadow_start - 1.0), 4) if ok_sh else None
            out.append({"key": "SHADOW " + k, "label": f"Index-fund tax shadow of {spec.get('label', k)} "
                                                       "(after fund costs and investor tax on redeeming)",
                        "glossary": "index_fund_shadow", "return_since_start_pct": r,
                        "status": "ok" if ok_sh else sh.get("status") or "MISSING",
                        "reason": None if ok_sh else sh.get("reason")})
        # MB-3 (G047): the model after investor tax on redeeming at this close, and the 50/50 shadow pair
        atv = at_value(day)
        r = _ret(m0, atv.get("value_inr")) if atv.get("status") == "ok" else None
        out.append({"key": MODEL_AFTER_TAX_KEY, "glossary": "paper_clock",
                    "label": "Model paper ledger after investor tax (if redeemed at this close)",
                    "return_since_start_pct": r, "status": "ok" if r is not None else "MISSING",
                    "reason": None if r is not None else (atv.get("reason") or "model after-tax value not worked out"),
                    "flags": list(atv.get("flags") or [])})
        pv, why = pair_value(day)
        r = _ret(shadow_start, pv) if pv is not None else None
        out.append({"key": SHADOW_PAIR_KEY, "glossary": "index_fund_shadow",
                    "label": "Index-fund tax shadow, 50/50 Momentum 30 + Quality 30 funds (D39 test 2 comparator)",
                    "return_since_start_pct": r, "status": "ok" if r is not None else "NOT_COMPUTED",
                    "reason": why})
        return out

    def first_session_on_or_after(due):
        return next((s["date"] for s in sessions if s["date"] >= due), None)

    def gap_at(day):
        """(model after-tax value, shadow pair value, reason) on `day`."""
        atv = at_value(day)
        if atv.get("status") != "ok":
            return None, None, atv.get("reason") or "model after-tax value not worked out"
        pv, why = pair_value(day)
        if pv is None:
            return None, None, why
        return float(atv["value_inr"]), pv, None

    def test2_block(hit, n_quarters):
        t2 = sw.get("test2") or {}
        if not isinstance(v0, (int, float)) or v0 <= 0:
            return {"status": "NOT_COMPUTED", "reason": "model value missing on the start session"}
        # audit 02-10: quarter 1 starts both from the same value - the model's NAV on the start session, which is also
        # what the shadow funds were bought with (before: the model's value after selling charges, a free 0.28 points)
        m_prev, s_prev, quarters = float(v0), shadow_start, []
        for q in range(1, n_quarters + 1):
            qd = first_session_on_or_after(add_months(dt.date.fromisoformat(start), 3 * q).isoformat())
            if qd is None or qd > hit:
                return {"status": "NOT_COMPUTED", "reason": f"no session for quarter {q}"}
            m, sv, why = gap_at(qd)
            if why:
                return {"status": "NOT_COMPUTED", "reason": f"quarter {q} ({qd}): {why}"}
            rm, rs = m / m_prev - 1.0, sv / s_prev - 1.0
            quarters.append({"quarter": q, "session": qd, "model_after_tax_pct": round(100 * rm, 4),
                             "shadow_after_tax_pct": round(100 * rs, 4), "ahead": rm > rs})
            m_prev, s_prev = m, sv
        m, sv, why = gap_at(hit)
        if why:
            return {"status": "NOT_COMPUTED", "reason": why}
        yrs = (dt.date.fromisoformat(hit) - dt.date.fromisoformat(start)).days / 365.0
        cm, cs = (m / v0) ** (1 / yrs) - 1.0, (sv / shadow_start) ** (1 / yrs) - 1.0
        excess = round(100 * (cm - cs), 4)
        ahead = sum(1 for x in quarters if x["ahead"])
        need_x, need_q = float(t2.get("excess_pct_per_year_min", 1.5)), int(t2.get("ahead_quarters_min", 5))
        ok = excess >= need_x and ahead >= need_q
        return {"status": "PASS" if ok else "FAIL", "excess_pct_per_year": excess, "quarters_ahead": ahead,
                "quarters": quarters, "model_after_tax_cagr_pct": round(100 * cm, 4),
                "shadow_after_tax_cagr_pct": round(100 * cs, 4),
                "rule": f"excess >= {need_x:g}% a year AND ahead in >= {need_q} of {n_quarters} quarters (D39 test 2)",
                "flags": list(at_value(hit).get("flags") or [])}

    def test3_block(hit):
        t3 = sw.get("test3") or {}
        rev = t3.get("reviewed_on")
        if not rev or str(rev) < hit:
            return {"status": "NOT_COMPUTED", "reason": "the critical-bug list in engine/config/paper_clock.json "
                                                         f"was not reviewed on or after {hit} (fail closed)"}
        lo = (dt.date.fromisoformat(hit) - dt.timedelta(days=int(t3.get("trailing_days", 90)))).isoformat()
        hits = [str(b.get("id")) for b in t3.get("critical_bugs") or []
                if str(b.get("opened") or "") <= hit and (not b.get("fixed") or str(b["fixed"]) >= lo)]
        return {"status": "FAIL" if hits else "PASS", "within_90_days": hits, "reviewed_on": rev,
                "rule": f"no critical bug open or fixed from {lo} to {hit} (D39 test 3)"}

    marks = []
    for months in cfg.get("marks_months", [12, 24]):
        due = add_months(dt.date.fromisoformat(start), int(months)).isoformat()
        hit = next((s["date"] for s in sessions if s["date"] >= due), None)
        mk = {"months": int(months), "due_on_or_after": due, "session": hit,
              "state": "REACHED" if hit else "NOT_REACHED"}
        if hit:
            mk["lines"] = returns_at(hit)
            t2cfg = sw.get("test2") or {}
            n_q = int(t2cfg.get("quarters", 8))
            if int(months) >= int(t2cfg.get("at_months", 24)):
                mk["test2"] = test2_block(hit, n_q)
            else:
                mk["test2"] = {"status": "TOO_EARLY",
                               "reason": f"D39 test 2 is judged at the {t2cfg.get('at_months', 24)}-month mark",
                               "interim": test2_block(hit, int(months) // 3)}
            mk["test3"] = test3_block(hit)
            if int(months) == int(sw.get("early_warning_months", 12)):
                m, sv, why = gap_at(hit)
                why = why or no_v0
                mk["early_warning"] = {"state": "MISSING", "reason": why} if why else {
                    "state": "AHEAD" if m / v0 >= sv / shadow_start else "BEHIND",
                    "gap_pct_points": round(100 * (m / v0 - sv / shadow_start), 4),
                    "rule": "model after-tax return since the start minus the 50/50 shadow's (D39 12-month line)"}
            if int(months) == int(sw.get("sunset_months", 24)):
                m, sv, why = gap_at(hit)
                why = why or no_v0
                mk["sunset"] = {"status": "NOT_COMPUTED", "reason": why} if why else {
                    "status": "RETIRE_RECOMMENDED" if m / v0 < sv / shadow_start else "NOT_TRIGGERED",
                    "rule": "after 24 months the model still trails the index-fund shadow after simulated tax -> "
                            "the page recommends retiring the DIY stock ranker (D39 sunset rule)"}
        marks.append(mk)

    # Audit 02-7: the TRI files are refreshed once a week (benchmarks-weekly), so on most days the index lines have no
    # level for the last session. The comparison is then shown on the last session every level and the model value exist
    # for, always with that date (lines_common); nothing is carried forward into `lines`.
    common = next((s["date"] for s in reversed(sessions) if s["model_nav_inr"] is not None
                   and all(s["levels"].get(k) is not None for k in lines)), None)
    now_lines, then = returns_at(last["date"]), returns_at(common) if common else []
    at_common = {x["key"]: x["return_since_start_pct"] for x in then if x["status"] == "ok"}
    if common and common != last["date"]:
        for x in now_lines:
            # like with like: a tax shadow beside the model after tax, an index line beside the model before tax
            m_key = MODEL_AFTER_TAX_KEY if x["key"].startswith("SHADOW") else MODEL_KEY
            if x["status"] != "ok" and x["key"] in at_common and m_key in at_common:
                x["reason"] = (f"last comparison, {common}: {at_common[x['key']]:+.2f}% (model "
                               f"{'after tax ' if m_key == MODEL_AFTER_TAX_KEY else ''}{at_common[m_key]:+.2f}% on that "
                               "day); " + str(x["reason"] or ""))
    public = dict(base, status="RUNNING", start_session=start, sessions=len(sessions), last_session=last["date"],
                  lines=now_lines, lines_common={"session": common, "lines": then} if common else None, marks=marks,
                  reason=None,
                  note="Returns since the start session. The model line is pre-tax after costs, with NSE dividends and "
                       "idle-cash T-bill interest; the after-tax line redeems everything at the close; index lines are "
                       "total-return levels from niftyindices.com files committed in the repo; a missing level is "
                       "MISSING, never filled in - its line then names the last session with every level (lines_common), "
                       "the model's return of that same day beside it. No index level or rupee value is published here.")
    side = None
    if persist:
        side = {"schema": SCHEMA, "start_session": start, "start_recorded_ist": recorded,
                "start_rule": cfg["start_rule"], "research_variants": base["research_variants"],
                "lines": {k: {"label": v.get("label"), "manifest_index_name": v.get("manifest_index_name"),
                              "source": level_notes.get(k)} for k, v in lines.items()},
                "sessions": sessions, "marks": marks, "after_tax_last_session": at_value(last["date"]),
                "note": "MODEL paper ledger only (never Jay's holdings). Recomputed from the ledger and the "
                        "committed TRI files at every persisted run; the start is never moved."}
    return {"side": side, "public": public}
