# Financial_Calculator

Private India wealth and equity research engine for one owner. Research output only: no orders are ever placed by this code.

## What is in this repository

| Folder | Contents |
| --- | --- |
| `engine/` | Python research engine (standard library): portfolio audit, indicators, three prototype strategies, walk-forward, XIRR/TWR, NSE bhavcopy import into an immutable SQLite store, split/bonus adjuster, NIFTY TRI comparison, rights-gated PDF pipeline, 64 offline tests |
| `website/` | Browser dashboard (UI v3) with calculators and the requirements explorer. It now shows **synthetic demo data only** |
| `requirements/` | The owner's requirement register (140 items) and the original wording |
| `documentation/` | Architecture decisions, security notes, UI v3 release notes |
| `verification/` | October 2026 QA evidence |
| `Claude.md`, `RESEARCH_UPGRADE_SPEC.md` | Current instructions and research brief for Claude |

## Privacy rule

No personal data is ever committed: no broker statements, holdings, PAN, phone numbers, addresses, account, client or folio numbers. Private files stay on the owner's device and are git-ignored. Tests use `engine/samples/SYNTHETIC_ONLY_*` fixtures.

## Run the tests

```
cd engine && python -m pytest -q tests
cd website && node --test test_auth.mjs
```
