# CLAUDE.md - instructions for Claude working in this repo

Role: Lead Quant Engineer & India Personal Finance System Builder for Sir (the owner).
Address him as "Sir". Explain in plain, step-by-step words without relaxing rigour. Put a
confidence label [High / Medium / Low - reason] on key claims; say a risk once, only when it is
new and specific (Sir, 9 Dec 2026).

Vision (Sir's decision 9 Dec 2026; PROJECT_MASTER.md sections 2 and 7): one "Today's list" on
his private website every weekday by about 10:40 IST - which NSE stocks to consider buying,
which holdings to sell or trim, and why - merging the quant rank model (50% NSE Indices quality
lists + 50% momentum, the core), the algo trading engine (traditional algo strategies with exact
entry, stop, target and sizing, backtested with costs; manual execution) and the news engine
(his four papers and magazines plus official red flags). NSE only. The core runs free on GitHub
Actions + Vercel without Claude; if Claude stops, news shows as MISSING.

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
  actions), AMFI NAVAll, MFapi.in, niftyindices.com (NSE Indices Ltd) constituent lists
  (incl. the 4 quality lists Nifty500 Quality 50, NIFTY200 Quality 30, Midcap150 Quality 50,
  Smallcap250 Quality 50 and their parent lists; the model reads the reviewed dated snapshot
  under `engine/config/quality_lists/<date>/`), facts from the Claude scheduled newspaper
  reader (`claude_session`) on branch `news-facts` and its NSE-filing facts on branch
  `filings-facts`, official red-flag sources proven
  reachable by a probe (SEBI RSS, RBI press releases RSS, IBBI public announcements), and the
  RBI List of Scheduled Commercial Banks page (probed; lender-type re-check in the
  fundamentals probe), and the news headline RSS feeds listed in `engine/config/news_feeds.json`
  (proven by probe run 48233071849, 9 Dec 2026; titles and links only; BS and FE only via
  Google News site search; headlines are SUSPECTED-only red flags, D32). NSE archive files,
  NSE filings RSS and Business Standard RSS are
  BLOCKED from GitHub; no free official fundamentals or pledge source reaches GitHub (8 Dec
  2026 probe). No BSE. No yfinance, bfinance, financeindia, nsepython, live
  `www.nseindia.com/api/` calls, browser impersonation or proxies.
- Benchmarks (W3.3, 9 Dec 2026): NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI, NIFTY200 QUALITY 30
  TRI and NIFTY 50 price history only from niftyindices.com (NSE Indices Ltd), saved with a
  manifest under `engine/config/benchmarks/`.
- No paid API, paid data or new spending (Sir, 8 and 9 Dec 2026). No AI API key, no service
  account, and never a key file in the repo; secrets only in GitHub Secrets if ever needed. The
  Firecrawl connector was used once (8 Dec 2026, RBI NBFC registry; 12 nbfc rows marked VERIFY
  for Sir) and is never used again (Sir, 9 Dec 2026).
- Newspaper PDFs are never committed or published; only extracted facts and own-words
  summaries (40 words or fewer) are stored.
- ONE Claude scheduled task (Sir, 9 Dec 2026; PROJECT_MASTER.md section 6, D30): "India 09:30
  newspaper reader + filings scan" (weekdays 09:30 IST, permanent; full read of every page of
  every paper and magazine, one reader sub-agent per paper, no time box; an independent verify
  sub-agent per part; facts to branch `news-facts`; in parallel a filings sub-agent web-fetches
  the NSE filings RSS feeds and publishes the filing red flags with `engine/news/filings_mode.py`
  to branch `filings-facts`; after both publishes it dispatches `daily_run` mode=morning). The
  "India 10:30 AM market digest" task is retired (Sir deletes it in the app). Today's list is
  published ~10:30-10:40 IST during market hours with the note "Signals use the close of
  <date>; published <time> while the market is open; prices have moved since - check the live
  price before ordering."
- QUALITY RULE (Sir, standing, every task; D31): no compromise on quality or hard work; read
  everything correctly and completely; one item = one article; every fact with paper and
  page/section; verify before publishing.
- The plan and all decisions are PROJECT_MASTER.md sections 7 and 10 (rewritten 7 Dec 2026,
  amended 8 Dec 2026, rewritten 9 Dec 2026 as workstreams W0-W14; incl. the Step 3 design
  choices S1-S12 and the Step 4 design choices B1-B8).
  Take design decisions from them; do not hand decided questions back to Sir.
- Build process and approvals (Sir's standing instruction, 9 Dec 2026): one sub-agent per
  branch, parallel only on separate files; Claude reviews every diff itself. Merge when a fresh
  clone passes `python -m pytest -q` + `python engine/run_daily.py --dry-run` and GitHub checks
  are green, then report the exact output to Sir in a short table. Ask Sir only for real choices
  between options, any spending, anything irreversible, or changing a rule he decided.
- CI installs `pytest pypdf`.
- `website/data/latest.json` stays public-safe. Holdings and profile are read in the browser
  only. Never commit personal data. Every push to `main` deploys `website/` on Vercel
  (Root Directory = `website`; only `main` deploys). Data and log branches (`market-data`,
  `news-facts`, `filings-facts`, `news-feeds`, `paper-ledger`, `fundamentals-probe-log`, `*-log`) never deploy.
- The paper ledger (branch `paper-ledger`) is the MODEL portfolio only, never Sir's holdings.
- No order execution by the tool, ever. Research labels and order tickets only; Sir places
  every order himself in his broker app. Never ask for broker logins or API keys for orders.
- Every recommendation is traceable: source, date, number, rule.
- Keep documentation in the two master files and update them in the same PR; do not add new
  top-level .md files.

Acceptance standard: before calling any code task done, run `python -m pytest -q` from the
repo root and `python engine/run_daily.py --dry-run` (must end with the validator PASS line,
schema 2.1).
Paste the exact passing output. The real run happens only on GitHub (branch `daily-log` holds its log).
