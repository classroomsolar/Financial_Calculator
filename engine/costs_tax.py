"""India trading costs and capital-gains tax for listed equity / equity mutual funds.

Standard library only. All rates come from config/costs_tax.json, where each value
has an effective date and a source. Nothing here is a forecast or advice.

Plain-language summary
----------------------
* trade_cost(): what a delivery buy or sell on NSE costs you in rupees
  (STT + exchange charge + SEBI fee + stamp duty + GST + DP charge + slippage).
* is_long_term(): a listed share is long-term only if you sell it AFTER
  buy date + 12 calendar months.
* fy_tax(): one financial year's (April-March) capital-gains tax, with the
  Indian set-off rules and loss carry-forward.
* taxable_gain(): the gain the tax is worked out on. STT is NOT part of it (batch 6A.1, review C1 #1): STT is
  not deductible in computing capital gains (Income-tax Act 1961, s.48, proviso; new-Act section: to verify) -
  it is neither added to the cost of acquisition nor deducted from the sale value. STT stays in the trading
  (cash) cost: trade_cost()["total_inr"] still includes it; trade_cost()["tax_deductible_inr"] is the total
  without it.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "config" / "costs_tax.json"


def load_constants(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))


def _d(x) -> dt.date:
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    return dt.date.fromisoformat(str(x))


def rate_on(entries: list[dict], on) -> tuple[object, dict]:
    """Pick the entry in force on a date. Returns (value, info).

    info["approximate"] is True when the date is before the earliest known entry (the earliest entry is used),
    or after the chosen entry's `verified_until` (MB-1, G059); the caller must flag the result.
    """
    day = _d(on)
    ordered = sorted(entries, key=lambda e: e["effective_from"])
    chosen, approximate = None, False
    for e in ordered:
        if _d(e["effective_from"]) <= day:
            chosen = e
    if chosen is None:
        chosen, approximate = ordered[0], True
    elif chosen.get("verified_until") and day > _d(chosen["verified_until"]):
        # MB-1 (G059, AUD-A-12): past verified_until the entry is still in force, but a later change is known whose
        # value was not read - every caller (live rules, algo, backtest) gets the APPROXIMATE flag from here
        approximate = True
    end = entry_end(chosen)
    # batch O (O.4): review_by (a judgement date) ends a value like valid_until; the earlier of the two decides.
    # Only the entry in force carries an end; a superseded entry ends at the next entry.
    expired = end is not None and day > end
    return chosen["value"], {"status": chosen.get("status"), "source": chosen.get("source"),
                             "approximate": approximate, "expired": expired,
                             "expired_since": end.isoformat() if expired else None}


def entry_end(e: dict) -> dt.date | None:
    """The date an entry stops being usable: the earlier of valid_until and review_by (None = no end recorded)."""
    ends = [_d(e[k]) for k in ("valid_until", "review_by") if e.get(k)]
    return min(ends) if ends else None


def load_cash_yield_history(name: str, key: str = "tbill_91d_cutoff_yield") -> list[dict]:
    """Entries of the dated history file named by costs_tax.json risk_free_and_cash_yield._history_file (batch 6C,
    step 6.6: weekly RBI 91-day T-bill cut-off yields, config/tbill_91d_history.json). Each entry gets the file's
    tenor (tenor_days) so a date long after the last auction in force is not covered. Only the 91-day key has a
    history file; any other key -> []. A missing or unreadable file raises (never silently empty)."""
    if key != "tbill_91d_cutoff_yield" or not name:
        return []
    path = CONFIG_PATH.parent / Path(name).name
    return [dict(e) for e in _history_cached(str(path))]


_HISTORY_CACHE: dict[str, list[dict]] = {}


def _history_cached(path: str) -> list[dict]:
    if path not in _HISTORY_CACHE:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        tenor = int(doc["tenor_days"])
        rows = []
        for e in doc.get("entries") or []:
            src = (doc.get("sources") or {}).get(e.get("source")) or {}
            rows.append({"value": e.get("value"), "effective_from": e["effective_from"], "status": "VERIFIED",
                         "source": src.get("url"), "_tenor_days": tenor, "_history": True})
        _HISTORY_CACHE[path] = rows
    return _HISTORY_CACHE[path]


def _yield_entries(constants: dict | None, key: str) -> list[dict]:
    c = (constants if constants is not None else load_constants()).get("risk_free_and_cash_yield") or {}
    own = [e for e in (c.get(key) or []) if isinstance(e.get("value"), (int, float))
           and not isinstance(e.get("value"), bool) and math.isfinite(e["value"])]
    hist = [e for e in load_cash_yield_history(c.get("_history_file"), key)
            if isinstance(e.get("value"), (int, float)) and math.isfinite(e["value"])]
    dates = {e["effective_from"] for e in own}
    # same date in both: the costs_tax.json entry wins (it prints the cut-off price to 4 decimals)
    return sorted(own + [e for e in hist if e["effective_from"] not in dates], key=lambda e: e["effective_from"])


def cash_yield_on(on, constants: dict | None = None,
                  key: str = "tbill_91d_cutoff_yield") -> tuple[float | None, dict]:
    """Annual idle-cash / risk-free yield (decimal) in force on a date, from the dated, sourced entries in
    costs_tax.json section risk_free_and_cash_yield (W3.5: RBI 91-day T-bill cut-off yield) merged with the weekly
    history file that section names (batch 6C, 6.6: tbill_91d_history.json).

    Unlike rate_on(), a date BEFORE the earliest entry gets None (no sourced value), never the earliest
    entry: a 2026 auction must not be applied to 2022. A missing section also gives None. A history entry is
    usable for its tenor (91 days) after its auction at most; the in-force constant ends at its valid_until.
    -> (value or None, {"status", "source", "effective_from"})."""
    day = _d(on)
    chosen = None
    for e in _yield_entries(constants, key):
        if _d(e["effective_from"]) <= day:
            chosen = e
    if chosen is None:
        return None, {"status": "NOT_SOURCED", "source": None, "effective_from": None}
    end = entry_end(chosen)
    if end is None and chosen.get("_tenor_days"):
        end = _d(chosen["effective_from"]) + dt.timedelta(days=int(chosen["_tenor_days"]))
    if end is not None and day > end:
        # batch O (O.4): after its valid_until (a 91-day bill's tenor) there is no sourced value - None, never stale
        return None, {"status": "EXPIRED", "source": chosen.get("source"), "effective_from": chosen["effective_from"],
                      "expired_since": end.isoformat()}
    return float(chosen["value"]), {"status": chosen.get("status"), "source": chosen.get("source"),
                                    "effective_from": chosen["effective_from"]}


def cash_yield_first_date(constants: dict | None = None, key: str = "tbill_91d_cutoff_yield") -> str | None:
    """Earliest effective_from with a sourced value (None when the section is empty)."""
    ds = [e["effective_from"] for e in _yield_entries(constants, key)]
    return ds[0] if ds else None


def _finite_positive(x, name):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return float(x)


def assumed_broker_rates(costs: dict, start: str, end: str) -> list[str]:
    """['ASSUMED_RATE:<key>:<from>..<to>'] for each stretch of a backtest window in which the broker's own charge is an
    assumption: today's charge used for past years, because its past was not checked (audit 1, P4-3, D249)."""
    out = []
    for key in ("brokerage_rate", "dp_charge_per_scrip_sell_inr"):
        ents = sorted(costs["trading_costs_equity_delivery_nse"].get(key) or [], key=lambda e: e["effective_from"])
        for i, e in enumerate(ents):
            last = (_d(ents[i + 1]["effective_from"]) - dt.timedelta(days=1)).isoformat() if i + 1 < len(ents) else str(end)
            lo, hi = max(str(start), e["effective_from"]), min(str(end), last)
            if e.get("status") == "ASSUMPTION" and lo <= hi:
                out.append(f"ASSUMED_RATE:{key}:{lo}..{hi}")
    return out


def brokerage_of(value: float, rate: float, least: float | None = None, most: float | None = None) -> float:
    """One order's brokerage before GST: rate x value, at most `most` and at least `least` rupees (Groww: 0.1%, Rs 5 to
    Rs 20; audit 1, P4-3). A rate of 0 is a broker without brokerage: no least amount either."""
    if rate <= 0:
        return 0.0
    fee = value * rate
    if most is not None:
        fee = min(fee, most)
    return max(fee, least) if least is not None else fee


def trade_cost(side: str, value_inr: float, on, *, liquidity_bucket: str = "top_100",
               include_slippage: bool = True, slippage_multiplier: float = 1.0,
               constants: dict | None = None) -> dict:
    """Rupee cost of one NSE equity-delivery trade (one scrip, one day).

    Worked example (Rs 1,00,000 buy on 2026-03-02, no slippage):
      brokerage 20.00 (0.1% = 100, at most Rs 20) + STT 100.00 + exchange 3.07 (IPFT inside it since 1 Mar 2026) + SEBI 0.10
      + stamp 15.00 + GST 18% of (20 + 3.07 + 0.10) = 4.17 -> total = 142.34, i.e. about 0.1423%.
    The broker's own charges (brokerage, DP charge) are those of Jay's broker (D249). ASSUMED_RATE:<key> = the entry in force
    on that day is an assumption (today's charge used for a past year).
    A rate in force past its entry's `verified_until` (a known later change whose value was not readable) gives
    APPROXIMATE_RATE:<key> like a date before the first entry (MB-1, G059: one rule for every caller)."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    value = _finite_positive(value_inr, "value_inr")
    c = (constants or load_constants())["trading_costs_equity_delivery_nse"]
    flags = []

    def r(key, optional=None):
        if optional is not None and key not in c:
            return optional               # a costs file from before the key was added (MB-1 G060: 0.0; G142: 1.0)
        v, info = rate_on(c[key], on)
        if info["approximate"]:
            flags.append(f"APPROXIMATE_RATE:{key}")
        if info["status"] == "ASSUMPTION" and key != "slippage_rate_assumption":
            flags.append(f"ASSUMED_RATE:{key}")
        if info["expired"]:
            # batch O (O.4): the caller must not use this total as a current number (rules.py cancels the paper
            # fill; the website never shows it). The value is never changed here.
            flags.append(f"EXPIRED_RATE:{key}:{info['expired_since']}")
        return v

    rate = r("brokerage_rate")
    # P4-3: a costs file without the two amounts (from before D249) has a plain rate
    least, most = (r(k) if rate > 0 and k in c else None for k in ("brokerage_min_inr", "brokerage_max_inr"))
    brokerage = brokerage_of(value, rate, least, most)
    stt = value * r("stt_buy_rate" if side == "buy" else "stt_sell_rate")
    exchange = value * r("exchange_txn_rate")
    # MB-1 (G060): NSE's IPFT contribution, its own dated key, charged with the transaction charges and inside the
    # GST base (NSE/FA/73061 shows it within the Rs 307 per crore)
    ipft = value * r("ipft_contribution_rate", optional=0.0)
    sebi = value * r("sebi_fee_rate")
    stamp = value * r("stamp_duty_buy_rate") if side == "buy" else 0.0
    # G142: SEBI's own services were free of GST until 17 Jul 2022 (SEBI circular of 18 Jul 2022)
    gst = r("gst_rate") * (brokerage + exchange + ipft + sebi * r("sebi_fee_share_in_gst_base", optional=1.0))
    dp = r("dp_charge_per_scrip_sell_inr") if side == "sell" else 0.0
    slip = 0.0
    if include_slippage:
        buckets = r("slippage_rate_assumption")
        if liquidity_bucket not in buckets:
            raise ValueError(f"liquidity_bucket must be one of {sorted(buckets)}")
        slip = value * buckets[liquidity_bucket] * slippage_multiplier
        flags.append("SLIPPAGE_IS_ASSUMPTION")
    parts = {"brokerage": brokerage, "stt": stt, "exchange_txn": exchange, "ipft": ipft, "sebi_fee": sebi,
             "stamp_duty": stamp, "gst": gst, "dp_charge": dp, "slippage": slip}
    total = sum(parts.values())
    # tax_deductible_inr: the part of the cost that may enter the capital-gains computation = everything except
    # STT (s.48 proviso of the Income-tax Act 1961; new-Act section: to verify). The cash cost is total_inr.
    return {"side": side, "value_inr": value, "on": str(_d(on)),
            "parts_inr": {k: round(v, 4) for k, v in parts.items()},
            "total_inr": round(total, 4), "total_pct": round(100 * total / value, 6),
            "stt_inr": round(stt, 4), "tax_deductible_inr": round(total - stt, 4),
            "flags": flags}


STT_TAX_RULE = ("STT is not deductible in computing capital gains (Income-tax Act 1961, s.48, proviso; new-Act "
                "section: to verify): it is kept out of the cost of acquisition and out of the sale deductions, and "
                "stays in the trading (cash) cost.")


def taxable_gain(sale_value: float, sell_cost: dict | None, purchase_value: float, buy_cost: dict | None,
                 share: float = 1.0) -> float:
    """Capital gain for the tax computation (fy_tax gain_inr) of selling `share` (0-1] of a lot.

    sale_value - (sell charges without STT) - share x (purchase value + buy charges without STT).
    sell_cost / buy_cost: trade_cost() results (None = no charge). STT never enters (STT_TAX_RULE).
    Worked example (no slippage): buy Rs 1,00,000 on 2026-03-02 (charges 142.34, of which STT 100) and sell
    Rs 1,10,000 on 2026-12-04 (charges 161.31, of which STT 110): 1,10,000 - 51.31 - (1,00,000 + 42.34) =
    9,906.35 (with STT inside it would be 9,696.35)."""
    sd = float((sell_cost or {}).get("tax_deductible_inr") or 0.0)
    bd = float((buy_cost or {}).get("tax_deductible_inr") or 0.0)
    return float(sale_value) - sd - float(share) * (float(purchase_value) + bd)


def add_months(day: dt.date, months: int) -> dt.date:
    """Calendar month addition; 31 Jan + 1 month -> 28/29 Feb."""
    m = day.month - 1 + months
    y, m = day.year + m // 12, m % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(day.day, last))


def _expired_flag(key: str, info: dict) -> list[str]:
    """AUD-B-09 (Audit B, 12 Dec 2026): the same EXPIRED_RATE flag trade_cost() raises, for the tax helpers."""
    return [f"EXPIRED_RATE:{key}:{info['expired_since']}"] if info.get("expired") else []


def is_long_term_info(buy_date, sell_date, constants: dict | None = None) -> tuple[bool, list[str]]:
    """-> (long-term?, flags). flags holds EXPIRED_RATE:long_term_if_held_more_than_months:<date> when the holding
    period in force on sell_date is past its valid_until / review_by (AUD-B-09): the answer then rests on an
    out-of-date constant and the caller must show that, never present it as current."""
    buy, sell = _d(buy_date), _d(sell_date)
    if sell < buy:
        raise ValueError("sell_date is before buy_date")
    cg = (constants or load_constants())["capital_gains_listed_equity_and_equity_mf"]
    months, info = rate_on(cg["long_term_if_held_more_than_months"], sell)
    return sell > add_months(buy, months), _expired_flag("long_term_if_held_more_than_months", info)


def is_long_term(buy_date, sell_date, constants: dict | None = None) -> bool:
    """Bool only; is_long_term_info() also says whether the holding-period constant is out of date (AUD-B-09)."""
    return is_long_term_info(buy_date, sell_date, constants)[0]


def financial_year(day) -> str:
    d = _d(day)
    start = d.year if d.month >= 4 else d.year - 1
    return f"FY{start}-{str(start + 1)[2:]}"


def fy_tax(realised: list[dict], *, carried_stcl: float = 0.0, carried_ltcl: float = 0.0,
           surcharge_rate: float = 0.0, constants: dict | None = None, on=None) -> dict:
    """Capital-gains tax for ONE financial year.

    realised: [{"buy_date": "YYYY-MM-DD", "sell_date": "YYYY-MM-DD", "gain_inr": float}, ...]
              gain_inr is after costs (sale value - cost - trade charges WITHOUT STT, taxable_gain()); negative =
              loss. STT is never part of gain_inr (STT_TAX_RULE).
    carried_stcl / carried_ltcl: losses brought forward from earlier years (positive numbers).

    Rules applied (in this order):
      1. Split each gain into short-term or long-term and by rate period
         (before / on-or-after 23 Jul 2024).
      2. Short-term losses reduce short-term gains first; what is left reduces long-term gains after step 3.
      3. Long-term losses reduce only long-term gains, before the rest of the short-term losses (09-14): the tax of
         the year is the same, and the short-term loss kept for later can still reduce either kind.
         This year's own losses are used first (Income-tax Act 2025 s.108), then the losses brought forward (s.111):
         long-term first, because a short-term loss kept for later can still reduce either kind (06-9).
      4. The yearly LTCG exemption comes off what is left of long-term gains.
      5. Tax = gains x rate; + surcharge (capped at 15%); + 4% cess.
    Unused losses are returned as carry-forward (usable for 8 years if the ITR is filed on time).
    Grandfathering of pre-31-Jan-2018 cost is NOT modelled.
    on: the date whose surcharge cap applies. Default: the year's last sale date, so a past financial year is
    always worked out with that year's cap and a re-run gives the same number on any day (audit 9 Dec 2026,
    CODE-18: it used today's date). With no sale at all (only carried losses) there is no tax and no cap to pick.
    """
    if not realised and not carried_stcl and not carried_ltcl:
        return {"fy": None, "tax_inr": 0.0, "stcg_taxable": 0.0, "ltcg_taxable": 0.0,
                "carry_forward_stcl": 0.0, "carry_forward_ltcl": 0.0, "detail": [], "flags": []}
    if not realised:            # audit #3 B5: no sale = no tax and no rate to pick; today's date never enters a past year
        return {"fy": None, "stcg_taxable": 0.0, "ltcg_taxable": 0.0, "ltcg_exemption_used": 0.0, "tax_before_cess": 0.0,
                "tax_inr": 0.0, "carry_forward_stcl": round(float(carried_stcl), 2),
                "carry_forward_ltcl": round(float(carried_ltcl), 2), "detail": [],
                "flags": ["GRANDFATHERING_NOT_MODELLED", "87A_REBATE_NOT_APPLIED_TO_SPECIAL_RATE_GAINS"], "out_of_date": False}
    k = constants or load_constants()
    cg = k["capital_gains_listed_equity_and_equity_mf"]
    fys = {financial_year(r["sell_date"]) for r in realised}
    if len(fys) > 1:
        raise ValueError(f"all sales must be in one financial year, got {sorted(fys)}")
    fy = fys.pop() if fys else None
    if surcharge_rate < 0:
        raise ValueError("surcharge_rate cannot be negative")
    expired: set[str] = set()                     # AUD-B-09: EXPIRED_RATE flags of every constant used

    def rate(key, day):
        v, info = rate_on(cg[key], day)
        expired.update(_expired_flag(key, info))
        return v

    cap_day = on or max(r["sell_date"] for r in realised)
    cap = rate("surcharge_cap_on_these_gains", cap_day)
    surcharge = min(surcharge_rate, cap)

    # buckets keyed by (term, rate)
    gains: dict[tuple[str, float], float] = {}
    st_loss = lt_loss = 0.0                       # this year's own losses; the carried ones are used after them
    last_sell = None
    detail = []
    for r in realised:
        g = float(r["gain_inr"])
        if not math.isfinite(g):
            raise ValueError("gain_inr must be finite")
        sell = _d(r["sell_date"])
        last_sell = max(last_sell, sell) if last_sell else sell
        lt, lt_flags = is_long_term_info(r["buy_date"], sell, k)
        expired.update(lt_flags)
        term = "LT" if lt else "ST"
        pct = rate("ltcg_rate" if term == "LT" else "stcg_rate", sell)
        detail.append({"sell_date": str(sell), "term": term, "rate": pct, "gain_inr": g})
        if g < 0:
            if term == "ST":
                st_loss += -g
            else:
                lt_loss += -g
        else:
            gains[(term, pct)] = gains.get((term, pct), 0.0) + g

    def absorb(term_order, loss):
        # Use the loss against the highest-rate bucket first (saves the most tax).
        for term in term_order:
            for key in sorted([x for x in gains if x[0] == term], key=lambda x: -x[1]):
                use = min(gains[key], loss)
                gains[key] -= use
                loss -= use
                if loss <= 0:
                    return 0.0
        return loss

    st_loss = absorb(["ST"], st_loss)
    lt_loss = absorb(["LT"], lt_loss)             # 09-14: before the rest of the short-term loss (as the browser does)
    st_loss = absorb(["LT"], st_loss)
    lt_loss += absorb(["LT"], float(carried_ltcl))
    st_loss += absorb(["ST", "LT"], float(carried_stcl))

    exemption = rate("ltcg_annual_exemption_inr", last_sell)
    remaining = float(exemption)
    for key in sorted([x for x in gains if x[0] == "LT"], key=lambda x: -x[1]):
        use = min(gains[key], remaining)
        gains[key] -= use
        remaining -= use

    base_tax = sum(v * key[1] for key, v in gains.items())
    cess = rate("health_education_cess", last_sell)
    tax = base_tax * (1 + surcharge) * (1 + cess)
    return {"fy": fy,
            "stcg_taxable": round(sum(v for key, v in gains.items() if key[0] == "ST"), 2),
            "ltcg_taxable": round(sum(v for key, v in gains.items() if key[0] == "LT"), 2),
            "ltcg_exemption_used": round(float(exemption) - remaining, 2),
            "tax_before_cess": round(base_tax * (1 + surcharge), 2),
            "tax_inr": round(tax, 2),
            "carry_forward_stcl": round(st_loss, 2), "carry_forward_ltcl": round(lt_loss, 2),
            "detail": detail,
            "flags": ["GRANDFATHERING_NOT_MODELLED", "87A_REBATE_NOT_APPLIED_TO_SPECIAL_RATE_GAINS"]
                     + sorted(expired),
            "out_of_date": bool(expired)}


def harvest_value(loss_inr: float, offsets: str, *, loss_term: str = "ST",
                  constants: dict | None = None, on=None) -> float:
    """Rupees of tax a realised loss can save THIS year.

    offsets: "STCG" (loss used against short-term gains) or "LTCG_ABOVE_EXEMPTION".
    Example: Rs 1,00,000 loss against STCG on 2026-12-06 -> 1,00,000 x 20% x 1.04 = Rs 20,800.
    Returns 0 when there are no gains to offset - pass offsets only if gains exist.
    loss_term "LT": a long-term loss can never offset STCG, so that combination returns 0.
    """
    if loss_term not in ("ST", "LT"):
        raise ValueError("loss_term must be 'ST' or 'LT'")
    if loss_inr <= 0 or (loss_term == "LT" and offsets == "STCG"):
        return 0.0
    k = constants or load_constants()
    cg = k["capital_gains_listed_equity_and_equity_mf"]
    day = on or dt.date.today()
    key = {"STCG": "stcg_rate", "LTCG_ABOVE_EXEMPTION": "ltcg_rate"}.get(offsets)
    if key is None:
        raise ValueError("offsets must be 'STCG' or 'LTCG_ABOVE_EXEMPTION'")
    rate, _ = rate_on(cg[key], day)
    cess, _ = rate_on(cg["health_education_cess"], day)
    return round(loss_inr * rate * (1 + cess), 2)


# ---------------------------------------------------------------- DH-2b (G150): the NSE tick size
# costs_tax.json trading_costs_equity_delivery_nse.nse_tick_size (NSE circular NSE/CMTR/67133, 13 Mar 2025): price bands
# with the tick of each. A band covers prices below up_to; upper_inclusive true also takes a price exactly at up_to
# (the circular puts 1,000 / 5,000 / 10,000 / 20,000 in the lower band but 250 in the upper one). The last band has
# up_to null. NSE sets a security's tick for a month from its close on the previous month's last trading day.
def _pos_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0


def tick_table_errors(value) -> list[str]:
    """Why a nse_tick_size value is not a usable band table ([] = usable)."""
    if not isinstance(value, dict):
        return ["nse_tick_size value is not an object"]
    errs = []
    if not isinstance(value.get("basis"), str) or not value["basis"].strip():
        errs.append("nse_tick_size value has no basis text")
    bands = value.get("bands")
    if not isinstance(bands, list) or not bands:
        return errs + ["nse_tick_size value has no bands"]
    prev = 0.0
    for i, b in enumerate(bands):
        last = i == len(bands) - 1
        if not isinstance(b, dict) or not _pos_num(b.get("tick")):
            errs.append(f"band {i}: tick must be a positive number")
            continue
        if last:
            if b.get("up_to") is not None:
                errs.append("the last band must have up_to null (everything above the previous band)")
            continue
        if not _pos_num(b.get("up_to")) or b["up_to"] <= prev:
            errs.append(f"band {i}: up_to must be a positive number above the previous band's")
        else:
            prev = b["up_to"]
        if not isinstance(b.get("upper_inclusive"), bool):
            errs.append(f"band {i}: upper_inclusive must be true or false")
    return errs


def nse_tick_for(price, value) -> float | None:
    """The NSE tick (Rs) for a basis price under a band table; None for a bad price or an unusable table."""
    if not _pos_num(price) or tick_table_errors(value):
        return None
    for b in value["bands"]:
        up = b.get("up_to")
        if up is None or price < up or (b.get("upper_inclusive") is True and price == up):
            return float(b["tick"])
    return None


def nse_tick_table_on(on, constants: dict | None = None) -> tuple[dict | None, dict]:
    """The nse_tick_size table in force on `on` -> (value or None, info {reason, effective_from, source, review_by}).
    None (with the reason) when the file has no entry, the date is before the first entry (never the earliest one
    used as an approximation), the entry in force is past its review_by / valid_until, or the table is malformed."""
    c = constants if constants is not None else load_constants()
    entries = (c.get("trading_costs_equity_delivery_nse") or {}).get("nse_tick_size")
    info = {"reason": None, "effective_from": None, "source": None, "review_by": None}
    if not isinstance(entries, list) or not entries:
        info["reason"] = "no nse_tick_size entry in engine/config/costs_tax.json"
        return None, info
    value, ri = rate_on(entries, on)
    chosen = [e for e in sorted(entries, key=lambda e: e["effective_from"]) if _d(e["effective_from"]) <= _d(on)]
    e = chosen[-1] if chosen else None
    if ri["approximate"] or e is None:
        info["reason"] = f"{_d(on).isoformat()} is before the first nse_tick_size entry"
        return None, info
    info.update(effective_from=e["effective_from"], source=e.get("source"),
                review_by=e.get("review_by") or e.get("valid_until"))
    if ri["expired"]:
        info["reason"] = f"the nse_tick_size entry is past its review date ({ri['expired_since']}): re-check NSE's circulars"
        return None, info
    errs = tick_table_errors(value)
    if errs:
        info["reason"] = "the nse_tick_size table is malformed: " + "; ".join(errs)
        return None, info
    return value, info
