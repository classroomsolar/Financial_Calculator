# Financial_Calculator

Private India wealth and equity research system for one owner: each weekday it reads NSE data and
the newspapers the owner uploads (read by a Gemini reader in the owner's Apps Script from plan item GR-4), and publishes buy/sell research with reasons on a private
website. It never places an order.

**Documents (rules in [CLAUDE.md](CLAUDE.md)):**
* [`plan/`](plan/): the live documents - `Plan.md` (the one build plan, in order), `Decision_Register.md`
  (all decisions), `Development_Report.md` (everything built so far), `Audit_report.md`, `Gaps_list.md`,
  and the detailed specs `Development_SoFar.md` and `Future_development.md`.
* [CLAUDE.md](CLAUDE.md): the rule list Claude reads first.
* [PROJECT_MASTER.md](PROJECT_MASTER.md) and [RESEARCH_UPGRADE_SPEC.md](RESEARCH_UPGRADE_SPEC.md):
  old records, kept as sources until their content has moved into `plan/`.

| Folder | Contents |
|---|---|
| `engine/` | Python engine (standard library): Nifty 500 universe, newspaper-facts reader checks, red flags, decision engine writing `latest.json` 2.1, paper ledger, algo strategies, news engine, backtest; offline tests, synthetic fixtures, dated cost/tax constants |
| `website/` | MarketMind v4 (`index.html` + `assets/`); real `latest.json` sections where published, SAMPLE data elsewhere; deployed by Vercel from `main` only |
| `requirements/` | The owner's 140 requirements, in his words (CSV) |

Run the tests from the repo root: `python -m pytest -q`

No personal data is ever committed. Private files stay on the owner's device and are git-ignored.
