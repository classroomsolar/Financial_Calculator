# Financial_Calculator

Private India wealth and equity research engine for one owner. Research output only: no orders are ever placed by this code.

## What is in this repository

| Folder | Contents |
| --- | --- |
| `engine/` | Python research engine (standard library): portfolio audit, indicators, three prototype strategies, walk-forward, XIRR/TWR, NSE bhavcopy import into an immutable SQLite store, split/bonus adjuster, NIFTY TRI comparison, rights-gated PDF pipeline, 50% quality / 50% momentum rank model (`scoring.py`), dated India costs and capital-gains tax (`costs_tax.py`, `config/costs_tax.json`), 97 offline tests |
| `website/` | Browser dashboard (UI v3) with calculators and the requirements explorer. It now shows **synthetic demo data only** |
| `requirements/` | The owner's requirement register (140 items) and the original wording |
| `documentation/` | Current skills/connectors/schedules (`CLAUDE_SKILLS_AND_AUTOMATIONS.md`), security notes, UI v3 release notes, October 2026 architecture (historical) |
| `verification/` | October 2026 QA evidence |
| `Claude.md`, `RESEARCH_UPGRADE_SPEC.md` | Current instructions for Claude, and the accepted research decisions (data sources, model, backtest, tax) |

## Privacy rule

No personal data is ever committed: no broker statements, holdings, PAN, phone numbers, addresses, account, client or folio numbers. Private files stay on the owner's device and are git-ignored. Tests use `engine/samples/SYNTHETIC_ONLY_*` fixtures.

## Run the tests

```
python -m pytest -q                      # from the repo root (97 tests)
cd website && node --test test_auth.mjs
```

## Current direction (accepted 6 Dec 2026, see RESEARCH_UPGRADE_SPEC.md)

- Core money in index funds by SIP. The stock model is a capped satellite (at most 20% of
  equity), allowed only after a backtest PASS that the independent auditor confirms.
- Daily data comes only from NSE archive files, AMFI and MFapi.in. No yfinance, bfinance,
  financeindia or live NSE API calls in the cron. They are blocked or unreliable from cloud
  servers, or scrape other sites.
- The repo never used yfinance or a 50/25/25 scorer, and `code_review/FIX_PLAN_PRIORITY.md`
  was removed on 6 Dec 2026 with the Google AI Studio material.
- Built vs target: see `Claude.md`.
