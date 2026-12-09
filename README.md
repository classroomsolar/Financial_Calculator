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
| `engine/` | Python engine (standard library): Nifty 500 universe, newspaper-facts reader checks, red flags, decision engine writing `latest.json` 2.1, paper ledger, algo strategies, news engine, backtest; offline tests, synthetic fixtures, dated cost/tax constants |
| `website/` | MarketMind v4 (`index.html` + `assets/`); real `latest.json` sections where published, SAMPLE data elsewhere; deployed by Vercel from `main` only |
| `requirements/` | The owner's 140 requirements, in his words (CSV) |

Run the tests from the repo root: `python -m pytest -q`

No personal data is ever committed. Private files stay on the owner's device and are git-ignored.
