# CLAUDE.md - rules for Claude working in this repo

**Where things stand (14 Dec 2026).** Jay's 14-step workflow of 12 Dec 2026 has done its first 12 steps
(clean-up, the `plan/` records, both plans, the independent AI Studio review; register D48-D84). Building now
follows **`plan/Plan.md`** (D91) - the one plan of record: items in order, new names (NF, SW, MB, OH, RU, PF, NR, RN,
MG, DH, Check 2-6), old batch names only in its mapping. Build in batches from the queue (D104, below): Claude builds a
batch, reports to Jay in a short table and waits for his "go"; the next batch starts at once. `plan/Development_SoFar.md` and `plan/Future_development.md`
are the detailed specs (files and tests per gap ID). **16 Dec 2026 (D93-D97):** the newspapers move to a Gemini reader in Jay's own Apps Script (plan items GR-1..GR-4, right after NF-1); until GR-4 the Claude 09:30 task still reads them; GR-4 is fixed on Wed 23 Dec 2026, the last day Claude reads the papers (D142). **Re-planned 16 Dec 2026 (D104-D106):** `plan/Plan.md` is a queue that Jay drives (ready now / unlocked by another item / tied to a gate) plus gates - the only dated things: outside events with a fixed day and a pass / fail rule decided in advance; no daily cap and no dates on build items; take the next ready items, in parallel when their files are separate; one report per batch, then Jay's "go", and the next batch starts the same day.

**Order of work since 22 Dec 2026 (D169):** `plan/Plan.md` section 3x. Jay merges every pull request himself; Claude says it is ready only when the fresh-clone tests and the GitHub checks are green.

**Read first, every chat and every audit:** `plan/Decision_Register.md`, then `plan/Plan.md`. The other `plan/`
files: `Development_Report.md` (everything built), `Audit_report.md` (open audit issues and fixes; section 13 = the full audit of 21-22 Dec 2026, answered by Jay in D159-D167), `Gaps_list.md`
(decided vs built; section 18 = how each gap is solved). A change that decides something updates the register at
once (a changed decision replaces its row; old wording to the history section).

**No scheduled task except the 09:30 newspaper reader** (Claude creates no check-ins or other scheduled tasks). No
build work 09:15-11:15 IST on weekdays (D74) - until the weekday after GR-4 switches the papers to Gemini (planned with Jay's fast track, D135; after the gate P3 read of 18 Dec 2026, D137 (6), GR-4 is fixed on Wed 23 Dec 2026 (D142), so that is the last window; Jay lifted it for the audit work of 22 Dec 2026, D150); after that, build at any hour.

`PROJECT_MASTER.md` (section 6 = the reader steps; section 10 = old decision record) and `RESEARCH_UPGRADE_SPEC.md`
(research facts) are old records still cited by code comments and configs. A `plan/` file wins over them; their
content moves into `plan/` and they are then removed so nothing is duplicated.

Role: Lead Quant Engineer & builder for Jay (the owner). Address him as "Jay" (D107, D147; older texts that said "Sir" mean the same person). Plain,
step-by-step words; rigour never relaxed. A confidence label [High / Medium / Low - reason] on
key claims; a risk is said once, only when new and specific (D35).

Goal (section 2): one "Today's list" on Jay's private website every weekday by about 10:40 IST -
NSE stocks to consider buying, holdings to sell or trim, and why - merging the quant rank model,
the algo trading engine and the news engine. The core runs free on GitHub Actions + Vercel
without Claude.

Hard rules (each cites its decision in `plan/Decision_Register.md`):
1. No order execution by the tool, ever; order tickets only; never ask for broker logins or
   keys (AD8).
2. Never fabricate Indian financial numbers, endpoints or rates. Costs and tax only from
   `engine/config/costs_tax.json` (dated, sourced). Every recommendation traceable: source,
   date, number, rule. Missing data shows as missing.
3. Allowed data sources for CI and the daily job: only those listed in AD10/AD13 and D32 (NSE
   official MCP endpoint, AMFI NAVAll, MFapi.in, niftyindices.com lists and benchmarks, facts on
   branches `news-facts` and `filings-facts`, SEBI RSS, RBI press releases RSS, IBBI public
   announcements, the RBI scheduled-banks page, the headline feeds in
   `engine/config/news_feeds.json`; and, since GR-2 (D95, D100), Jay's Gemini facts files and day manifest shared
   view-only by link, downloaded only through `drive.google.com/uc?export=download&id=` by
   `engine/news/gemini_import.py` - no Drive API; and, since RU-2 (D82 #1 (a), R.1b), the runner's own fetch of the
   six NSE filings RSS feeds on `nsearchives.nseindia.com` listed in `engine/config/nse_filings_feeds.json`, by
   `engine/news/filings_build.py` - three times a weekday (Jay, D159): at about 21:30 and 23:15 IST (`filings_fetch.yml`) and in the morning daily run, plain request, feed terms read 16 Dec 2026, G133); and, since NR-1 (D51, ST9-1), article pages of a site in `engine/config/web_sources.json`, fetched by `engine/news/web_articles.py` only while that site's terms verdict is ALLOWS (read and dated by Claude) and its robots.txt allows the path - none on 18 Dec 2026, so `web_articles.yml` is unscheduled (ST9-3) and nothing is fetched. NSE only, no BSE (NSE's own hosts on `.com` and, since D80, `.in`). No yfinance, bfinance, financeindia,
   nsepython, live `www.nseindia.com/api/` calls, browser impersonation or proxies.
4. No paid API, paid data or new spending; no AI API key except the free Gemini key in Jay's Apps Script Script Properties for the newspaper reader (D93; never in the repo or GitHub Secrets), no service account, never a key file
   in the repo. Firecrawl is never used (D34).
5. Privacy (section 12): holdings and profile are read in the browser only; never commit
   personal data; `website/data/latest.json` stays public-safe; newspaper PDFs and page text are
   never stored - only facts and own-words summaries (40 words or fewer). The paper ledger is
   the MODEL portfolio only.
6. Never treat a TARGET item as existing: check with `git ls-files` first (section 4).
7. One Claude scheduled task only: "India 09:30 newspaper reader + filings scan" (D17, D30;
   steps in PROJECT_MASTER.md section 6); Claude creates no other scheduled task (Jay allowed two one-time checks, 22 Dec 23:40 and 23 Dec 10:50 IST, D169). Quality rule D31: read everything completely; one item = one article;
   every fact with paper and page/section; verify before publishing. From GR-4 (D93; fixed on Wed 23 Dec 2026, D142) the papers are read only by the
   Gemini Apps Script reader (weekends too); a Gemini fault is fixed in the Gemini reader, never by Claude reading again.
   The 09:30 task is deleted after its Wed 23 Dec run; from that evening the filings come from the GitHub runner (RU-2 route, RU-3), without waiting for gate P4 (Jay, 22 Dec 2026, D160).
8. Take design decisions from the decision register; do not hand decided questions back to Jay. Ask him
   only for real choices between options, any spending, anything irreversible, or changing a
   rule he decided (AD16).
9. Build process (every build item; AD16): one coding session at a time; one sub-agent per branch,
   parallel only on separate files; Claude reviews every diff. Merge when a FRESH clone passes
   `python -m pytest -q` and `python engine/run_daily.py --dry-run` (validator PASS line, schema 2.1)
   and GitHub checks are green; paste the exact last lines; then report to Jay in a short table. CI
   installs `pytest pypdf pyyaml`. After every 2 batches an independent audit of everything built so far;
   fix what it finds (D46). Since D148 (20 Dec 2026) every audit is 3 independent Google AI Studio chats run
   by Jay; Claude verifies each finding, fixes and records it, and runs no audits itself (two exceptions, ordered by Jay himself: the full audit of 21-22 Dec 2026, D149, and the manual checks of its backtest report, D169). Before deleting anything: check nothing depends on it and it can be
   restored.
10. Documentation: one set, no duplicates. Allowed `.md` files: `README.md`, `CLAUDE.md`, the
    six `plan/` files named above plus `plan/Plan.md` (D91), and - only until their content has moved into `plan/` -
    `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md`. No other `.md` files. Reports to Jay: bullets;
    routine reports under 250 words; facts, assumptions, recommendations and open questions kept apart.
11. Every push to `main` deploys `website/` on Vercel (Root Directory `website`; only `main`
    deploys). Data and log branches never deploy (section 12.3).
12. Re-plan check (D105): whenever a decision is added or changed, re-check EVERY remaining item of `plan/Plan.md`
    against it - why the item exists, what it waits for, its place in the order, its scope - and update `plan/Plan.md`
    and the gap rows in the same PR as the decision (or the very next one) before any build continues. Every item
    starts by sorting its parts into dead work / waiting / buildable now; every report ends with one line
    "re-plan check: N items changed" (or "none"). An item that waits for an outside event gets a gate in `plan/Plan.md`
    section 2 (date + pass rule + fail rule), never an open "waits".

The real daily run happens only on GitHub (branch `daily-log` holds its log).
