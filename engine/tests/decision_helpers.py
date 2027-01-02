"""Shared helpers for the Step 3 decision-engine tests. SYNTHETIC data only (engine/decision/synthetic.py)."""
import datetime as dt
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import json  # noqa: E402

import loaders as bl  # noqa: E402  (OH-3: load_model moved from build_latest)
import costs_tax  # noqa: E402
from decision import synthetic  # noqa: E402
from sources.nse_mcp import IST  # noqa: E402
from sources.synthetic_mcp import synthetic_nav_get  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)     # Monday 07:30 IST -> data Fri 4 Dec (week-end session)
ASOF = dt.date(2026, 12, 4)
MODEL = bl.load_model(ENGINE / "config" / "model.json")
# last audit 1 (LA08-2, LA08-6): these tests are about a day without the pause, over the 500, with NSE's quality lists. A switch turned in
# the live file must not make the start tests of the daily run red; a test about a switch sets it itself (run(model=...))
MODEL = {**MODEL, "paused": False, "paused_reason": None, "quality_source": "nse_quality_lists", "companies": {**MODEL["companies"], "active": "nifty500"}}
# AUD-B-01: the holiday list and the costs/tax file are the FROZEN copies of 11 Dec 2026 (engine/tests/frozen_config.py),
# so a routine new dated entry in the live files (runbook 5.2 C) never changes what these SYNTHETIC tests expect.
import frozen_config  # noqa: E402
HOLIDAYS = frozen_config.holidays()
COSTS = frozen_config.costs()
RF_CFG = json.loads((ENGINE / "config" / "redflag_sources.json").read_text(encoding="utf-8"))


def env(tmp: Path, now=NOW, asof=ASOF, **kw):
    return synthetic.build_all(Path(tmp), now, HOLIDAYS, start_value=MODEL["paper_ledger"]["start_value_inr"],
                               costs=COSTS, asof=asof, **kw)


def run(e, now=NOW, mode="morning", model=None, persist=False, fail=(), news=True, ledger=True,
        quality="ok", **kw):
    from decision import pipeline
    kw.setdefault("quality_scores", synthetic.quality_scores([r["symbol"] for r in synthetic.universe_rows()],
                                                             now.date(), quality))
    kw.setdefault("redflag_http", synthetic.official_http(now, fail=fail))     # a test may inject its own reader
    return pipeline.run(now=now, mode=mode, model={**MODEL, **(model or {})}, holidays=HOLIDAYS,
                        universe_csv=e["universe"], store_dir=e["store"], news_dir=e["news"] if news else None,
                        ledger_dir=e["ledger"] if ledger else None, fundamentals_files=e["fundamentals"],
                        costs=COSTS, mf_codes=["100001"], nav_get=synthetic_nav_get(min(ASOF, now.date() - dt.timedelta(days=1))), redflag_cfg=RF_CFG,
                        persist=persist, synthetic=True, **kw)


def by_symbol(actions):
    return {a["symbol"]: a for a in actions}


def _earlier_costs(costs: dict, key: str) -> list[dict]:
    """The costs file as it was before its newest entries of `key` were added (entries are only ever added at the end)."""
    out = []
    for name, sec in costs.items():
        if isinstance(sec, dict) and isinstance(sec.get(key), list):
            out += [{**costs, name: {**sec, key: sec[key][:n]}} for n in range(len(sec[key]) - 1, 0, -1)]
    return out


def to_todays_settings(doc: dict) -> dict:
    """The committed latest.json was written with the settings of its own day; the first run after a renewal writes the new
    ones. Here its rows are brought to today's file, so a renewal does not turn the tests of the public file red (P8-1).
    Fail closed: only a row that says what costs_tax.json said before its newest entries were added, or whose value is the
    same (G058: a better source), is replaced. Any other number stays in the file and the validator refuses it."""
    import costs_tax
    from decision import latest21, live_quotes
    from decision import todays_list as tl
    tc, costs = doc["tax_constants"], costs_tax.load_constants()
    vals, day = tc["values"], tc["resolved_for"]
    order_day = (vals.get("nse_tick_size") or {}).get("resolved_for")

    def of(c):
        return latest21.tax_constants_for(day, c, order_day=order_day)
    now = of(costs)
    for k, row in now["values"].items():
        if k not in vals:
            if k in latest21.OPTIONAL_TAX_KEYS and k != "nse_tick_size":          # a key the file of that day did not have yet
                vals[k] = row
        elif vals[k] != row and (vals[k].get("value") == row.get("value") and k != "nse_tick_size"
                                 or any(of(c)["values"].get(k) == vals[k] for c in _earlier_costs(costs, k))):
            vals[k] = row
    for k, periods in (now.get("dated_periods") or {}).items():
        old = (tc.get("dated_periods") or {}).get(k)
        if old != periods and any((of(c).get("dated_periods") or {}).get(k) == old for c in _earlier_costs(costs, k)):
            tc["dated_periods"][k] = periods
    lg = (doc.get("todays_list") or {}).get("live_guard")
    if isinstance(lg, dict) and isinstance(lg.get("config"), dict):
        want = tl.guard_config_view(live_quotes.load_cfg())                       # the limits must be the same, only the dates move
        if {**lg["config"], "as_of": want["as_of"], "review_by": want["review_by"]} == want and lg["config"]["as_of"] <= want["as_of"]:
            lg["config"] = want
    return doc
