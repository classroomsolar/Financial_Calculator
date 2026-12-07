# Claude skills, connectors and scheduled tasks (baseline, 7 Dec 2026 IST)

This page lists everything outside the code that the project relies on. It records what
exists today; it is not a plan. Update it whenever a skill, connector or scheduled task changes.

## Skills (saved in Sir's Claude account; sources are not in this repo)

| Skill | Use it for | Status |
|---|---|---|
| india-quant-engine | `engine/` work: data ingest, scoring, costs/tax constants, backtest, run_daily, cron | Updated 6 Dec 2026 (rank model, archive-only data rule) |
| india-wealth-dashboard | `website/index.html`: FileReader import, cash planner, triage view, prompt exporter | Updated 6 Dec 2026 (triage rules TV1-TV10, tax table) |
| daily-8am-premarket-advisor | The 8:00 AM IST brief before the 9:15 open | Updated 7 Dec 2026 (accepts MORNING_DIGEST, NSE MCP calls) |
| india-745-morning-digest | The 7:45 AM IST weekday digest: NSE closes, filings, BS headlines | New 7 Dec 2026 |
| india-backtest-auditor | Independent re-check of every backtest before real money | New 7 Dec 2026 |
| india-tax-year-end | January-March tax checklist: loss/gain harvesting, PPF/NPS, deadlines | New 7 Dec 2026 |

Shared contracts that live in more than one skill must change together:
* `website/data/latest.json` schema 2.0: engine, dashboard, advisor.
* Triage rule table and vectors TV1-TV10: engine, dashboard.
* Backtest report contract 1.0: engine, auditor.
* `engine/config/costs_tax.json`: engine, with dated copies in auditor and tax-year-end.

## Connectors

| Connector | What | Terms |
|---|---|---|
| nse-bhavcopy (`https://mcp.nseindia.in/bhavcopy/cm/mcp`) | NSE end-of-day data, about 5 years | NSE: "for information and learning", not trading advice |
| NSE_cm-market (`https://mcp.nseindia.in/cmmkt/mcp`) | NSE live session data, 1-3 minutes delayed | same |
| GitHub | this repo (private) | - |
| Vercel | deploys `website/` from `main` on every push; SSO protection on | - |

Not connected, by design: Financial Express, Economic Times, Mint and e-papers. Sir pastes
their articles into the 8 AM brief.

## Scheduled tasks

| Name | When | What | Delivery |
|---|---|---|---|
| India 7:45 AM market digest | Mon-Fri 07:45 IST (`CRON_TZ=Asia/Kolkata 45 7 * * 1-5`) | runs india-745-morning-digest in the cloud: NSE MCP + NSE filings RSS + BS RSS for the public watchlist | push notification; output includes a MORNING_DIGEST block to paste into the 8 AM brief |

The digest uses only public tickers (watchlist), never holdings. To change the watchlist,
edit the scheduled task's prompt and the skill's `references/watchlist.md` together.

## Daily routine (IST)

1. 07:30 - engine cron writes `latest.json`. TARGET: not built yet.
2. 07:45 - scheduled digest arrives on Sir's phone.
3. 08:00 - Sir opens the dashboard, exports the 8 AM prompt (TARGET), pastes the
   MORNING_DIGEST and any FE/ET/Mint articles, and gets the brief.
4. 09:15 - market opens. Model ranks change only at the semi-annual rebalance.
   Red flags are verified on the exchange filing before anything else.
