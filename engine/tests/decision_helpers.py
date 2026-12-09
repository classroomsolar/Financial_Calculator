"""Shared helpers for the Step 3 decision-engine tests. SYNTHETIC data only (engine/decision/synthetic.py)."""
import datetime as dt
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import json  # noqa: E402

import build_latest as bl  # noqa: E402
import costs_tax  # noqa: E402
from decision import synthetic  # noqa: E402
from sources.nse_mcp import IST  # noqa: E402
from sources.synthetic_mcp import synthetic_nav_get  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 7, 30, tzinfo=IST)     # Monday 07:30 IST -> data Fri 4 Dec (week-end session)
ASOF = dt.date(2026, 12, 4)
MODEL = bl.load_model(ENGINE / "config" / "model.json")
HOLIDAYS = bl.load_holidays(ENGINE / "config" / "nse_holidays.json")
COSTS = costs_tax.load_constants()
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
                        costs=COSTS, mf_codes=["100001"], nav_get=synthetic_nav_get(ASOF), redflag_cfg=RF_CFG,
                        persist=persist, synthetic=True, **kw)


def by_symbol(actions):
    return {a["symbol"]: a for a in actions}
