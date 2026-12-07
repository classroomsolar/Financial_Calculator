# IMPLEMENTATION STATUS

## Update 7 Dec 2026 (IST) - supersedes the October rows where they differ

| Capability | Verified facts | Limitations / next work |
|---|---|---|
| Financial engine | 97/97 offline tests PASS (`python -m pytest -q` from repo root). New: `scoring.py` (50% quality / 50% momentum rank model, news veto, regime no-new-buys), `costs_tax.py` + dated `config/costs_tax.json` | `run_daily.py`, `backtest.py`, archive history parsers, NSE filings RSS reader, `latest.json` and the GitHub Actions workflow are TARGET deliverables |
| Data sources | Decided: NSE archive bhavcopy / index closes / filings RSS, AMFI NAVAll, MFapi.in, Business Standard RSS. NSE official MCP connected to Claude (information use) | No yfinance / bfinance / financeindia / live NSE API in CI. FE, ET and Mint are pasted by Sir, not fetched |
| Hosting | Vercel builds `website/` from `main` on every push (Git connected 6 Dec 2026); SSO on; old deployments with personal data deleted by Sir | Confirm in the browser that the MarketMind demo page loads |
| Claude automation | Six Claude skills; a 7:45 AM IST weekday scheduled digest (see `documentation/CLAUDE_SKILLS_AND_AUTOMATIONS.md`) | Old ChatGPT automations are retired; the 8 AM review is now the Claude skill |
| Spec files named earlier | `code_review/FIX_PLAN_PRIORITY.md` deleted 6 Dec 2026 (AI Studio bundle); `verification/TEST_CASES.md` not created yet (template ready in the engine skill) | - |

## October 2026 status (historical)

Verified 25 October 2026.

| Capability | Verified facts | Important limitations / next work |
|---|---|---|
| Owner website UI | MarketMind v3 self-contained HTML, source matches deployed Vercel file SHA1; visual CSS, navigation, local calculators; private holdings removed from the source on 6 Dec 2026 (synthetic demo data in their place) | No owner-authenticated browser run confirmed in this turn; real-time connections not present |
| Hosting | Vercel project and latest production deployment READY, SSO protection enabled for all deployments | Owner must confirm browser sign-in; Vercel protected static deployment does not use bundled Node server |
| Node wrapper | Local 10 auth/JS checks PASS; Node >=20, zero external npm dependencies | Not deployed as Vercel backend; not full security penetration test/MFA |
| Financial engine | 64/64 offline unit tests PASS; v0.4 technical/data modules in engine | Real adjusted NSE/BSE history, full cost regime and validated profitable algo strategies missing |
| Requirements | 140 rows (O001–O055 and V001–V090; O042, V069, V070, V072, V074 withdrawn 6 Dec 2026) | Implementation status varies; not 140 completed features |
| 0.033% stock goal | Requirement and concept documented; browser sizing calculator exists | No verified production fresh-price/after-cost daily goal-trigger pipeline or automated notifications |
| Data feeds | Source registers and guarded offline importers exist | Live NSE/BSE/AMFI/Groww production licences/connections and scheduled hourly cron NOT connected |
| Expert news & newspapers | Research architecture / manual evidence logic documented | Licensed Telegram collector, retention/deletion confirmations, source PDFs NOT connected |
| Algo trading | Three offline research prototype strategies, backtest quality gates | No validated 8–12 weeks paper journal, no live trades, no broker order execution |
| ChatGPT automations | Previously active 8AM IST investment review existed in old account | Old account's scheduled task DOES NOT transfer to a different ChatGPT account automatically |
| Replit | Project/editor existed but no published project URL at earlier check | Source not available via connector and not included; not a dependency for the current Vercel UI |
| UI tests | Prior UI v3 release documented 1440px/390px Chromium tests | This fresh handover session's browser automation was blocked by administrator; prior results are not re-presented as fresh independent runs |

**Do not spend owner money or publish private data without permission.**
