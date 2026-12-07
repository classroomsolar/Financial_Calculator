# Financial_Calculator

Private India wealth and equity research system for one owner: each morning it reads NSE data
and the four newspapers the owner uploads, and publishes buy/sell research with reasons. It
never places an order.

**Start here:**
* [PROJECT_MASTER.md](PROJECT_MASTER.md): status, architecture, how to run, plan, verification,
  decisions, privacy rules, history.
* [RESEARCH_UPGRADE_SPEC.md](RESEARCH_UPGRADE_SPEC.md): research findings and accepted decisions
  (data sources, scoring model, backtest, tax and costs).

| Folder | Contents |
|---|---|
| `engine/` | Python engine (standard library), 185 offline tests, synthetic fixtures, dated cost/tax constants |
| `website/` | MarketMind UI v3 (`index.html`), synthetic demo data only (v4 in build); deployed by Vercel from `main` |
| `requirements/` | The owner's 140 requirements, in his words (CSV) |

Run the tests from the repo root: `python -m pytest -q`

No personal data is ever committed. Private files stay on the owner's device and are git-ignored.
