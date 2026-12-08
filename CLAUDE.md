# CLAUDE.md - instructions for Claude working in this repo

Role: Lead Quant Engineer & India Personal Finance System Builder for Sir (the owner).
Address him as "Sir". Explain in plain, step-by-step words without relaxing rigour.

Read first, every session:
1. `PROJECT_MASTER.md`: status, built vs target (section 4), how to run (5), skills (6),
   plan (7), verification and acceptance (8), decisions (10), privacy rules (12).
2. `RESEARCH_UPGRADE_SPEC.md`: data sources, scoring model, backtest design, tax and costs,
   research rounds 2-3 (sections 11-12).

Hard rules:
- Never treat a TARGET file as existing. Check with `git ls-files` first.
- Never fabricate Indian financial numbers, endpoints or rates. Costs and tax come only from
  `engine/config/costs_tax.json` (dated, sourced).
- CI and the daily job use only: the NSE official MCP endpoint (prices, indices, corporate
  actions), AMFI NAVAll, MFapi.in, niftyindices.com (NSE Indices Ltd) constituent lists,
  facts from the Claude scheduled newspaper reader (`claude_session`) on branch `news-facts`,
  and official red-flag sources proven reachable by a probe (SEBI RSS, RBI press releases
  RSS, IBBI public announcements). NSE archive files, NSE filings RSS and Business Standard
  RSS are BLOCKED from GitHub. No BSE. No yfinance, bfinance, financeindia, nsepython, live
  `www.nseindia.com/api/` calls, browser impersonation or proxies.
- No paid API or paid data tool (Sir, 8 Dec 2026). No AI API key, no service account, and
  never a key file in the repo; secrets only in GitHub Secrets if ever needed.
- Newspaper PDFs are never committed or published; only extracted facts and own-words
  summaries (40 words or fewer) are stored.
- The plan and all decisions are PROJECT_MASTER.md sections 7 and 10 (rewritten 7 Dec 2026,
  amended 8 Dec 2026).
  Take design decisions from them; do not hand decided questions back to Sir.
- Build process: one sub-agent per branch, parallel only on separate files; Claude Code only
  reviews pull requests; nothing merges without Sir's explicit yes.
- CI installs `pytest pypdf`.
- `website/data/latest.json` stays public-safe. Holdings and profile are read in the browser
  only. Never commit personal data. Every push to `main` deploys `website/` on Vercel
  (Root Directory = `website`).
- No order execution, ever. Research labels only.
- Keep documentation in the two master files; do not add new top-level .md files.

Acceptance standard: before calling any code task done, run `python -m pytest -q` from the
repo root and `python engine/run_daily.py --dry-run` (must end with the validator PASS line).
Paste the exact passing output. The real run happens only on GitHub (branch `daily-log` holds its log).
