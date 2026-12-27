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


def refresh_resourced_tax_rows(doc: dict) -> dict:
    """G058: the committed latest.json was written before a constant got a better source in costs_tax.json; the first run
    after the merge writes the new row. Only a row whose VALUE is the same is refreshed: a changed or wrong number stays
    in the file and still fails the validator (published_rates)."""
    import costs_tax
    from decision import latest21
    vals = doc["tax_constants"]["values"]
    order_day = (vals.get("nse_tick_size") or {}).get("resolved_for")
    now = latest21.tax_constants_for(doc["tax_constants"]["resolved_for"], costs_tax.load_constants(), order_day=order_day)
    for k, row in now["values"].items():
        if k in vals and vals[k].get("value") == row.get("value") and k != "nse_tick_size":
            vals[k] = row
    return doc
