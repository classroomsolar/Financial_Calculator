# CLAUDE.md - rules for Claude working in this repo

**Sir's workflow of 12 Dec 2026 - strict order, no variations, one step at a time.** After each step
Claude reports to Sir and waits; the next step starts only after he says so. This workflow wins over
every other rule in this repo.
1. Remove unnecessary files and branches from GitHub (say what cannot be done).
2. Remove everything in Claude related to this engine that is not useful.
3. `plan/Development_Report.md` - everything built so far, every step in full detail.
4. `plan/Decision_Register.md` - ALL decisions ever made (incl. the ones left out). A changed decision
   replaces its row (old wording to the register's history section). Every chat and every audit reads
   it first; every change that decides something updates it at once.
5. `plan/Audit_report.md` - every unresolved audit issue with its proposed fix.
6. `plan/Gaps_list.md` - the gaps list: what was discussed/decided vs what was built (uses files 3-5).
7. Research and brainstorm how each gap, wrong build, unacted decision and audit issue is solved -
   `plan/Gaps_list.md` section 18 "How each gap is solved" (one row per gap ID; build batches; Sir's choices).
8. `plan/Development_SoFar.md` - the researched plan to CORRECT what is already built (written 13 Dec 2026: batches
   B0a-B8 with audit slots A1-A4; step 13 builds it in that order, one batch at a time).
9-10. `plan/Future_development.md` - the researched plan for the future steps (written 13 Dec 2026: batches F1-F3 with
   audit slots A5-A6; step 14 builds it in that order after step 13; dates only when needed).
11. Sir has both plans reviewed independently (AI Studio).
12. Agreed / rejected review points are decided and recorded in `plan/Decision_Register.md`.
13. Only then development starts, on `plan/Development_SoFar.md`; 14. then `plan/Future_development.md`.
**From 14 Dec 2026 (D91) the build order and names are in `plan/Plan.md` - the one plan of record; steps 13-14 are its
items 2-49 and the old batch names (B3-B8, A2-A4, F1-F4, A5-A6) appear only in its mapping. `plan/Development_SoFar.md`
and `plan/Future_development.md` stay the detailed specs (files and tests per gap ID).**
**No engine development before step 13. No scheduled task except the 09:30 newspaper reader**
(Claude creates no check-ins or other scheduled tasks).

Every chat and every audit reads `plan/Decision_Register.md` FIRST (step 4 done). `PROJECT_MASTER.md`
(section 10 = old decision record) and `RESEARCH_UPGRADE_SPEC.md` (research facts) are old records: SOURCES
for steps 5-10. A `plan/` file wins over them; their content moves into the `plan/` files and they are
then trimmed or removed so nothing is duplicated.

Role: Lead Quant Engineer & builder for Sir (the owner). Address him as "Sir". Plain,
step-by-step words; rigour never relaxed. A confidence label [High / Medium / Low - reason] on
key claims; a risk is said once, only when new and specific (D35).

Goal (section 2): one "Today's list" on Sir's private website every weekday by about 10:40 IST -
NSE stocks to consider buying, holdings to sell or trim, and why - merging the quant rank model,
the algo trading engine and the news engine. The core runs free on GitHub Actions + Vercel
without Claude.

Hard rules (each cites its decision; from step 4 on, in `plan/Decision_Register.md`):
1. No order execution by the tool, ever; order tickets only; never ask for broker logins or
   keys (AD8).
2. Never fabricate Indian financial numbers, endpoints or rates. Costs and tax only from
   `engine/config/costs_tax.json` (dated, sourced). Every recommendation traceable: source,
   date, number, rule. Missing data shows as missing.
3. Allowed data sources for CI and the daily job: only those listed in AD10/AD13 and D32 (NSE
   official MCP endpoint, AMFI NAVAll, MFapi.in, niftyindices.com lists and benchmarks, facts on
   branches `news-facts` and `filings-facts`, SEBI RSS, RBI press releases RSS, IBBI public
   announcements, the RBI scheduled-banks page, the headline feeds in
   `engine/config/news_feeds.json`). NSE only, no BSE (NSE's own hosts on `.com` and, since D80, `.in`). No yfinance, bfinance, financeindia,
   nsepython, live `www.nseindia.com/api/` calls, browser impersonation or proxies.
4. No paid API, paid data or new spending; no AI API key, no service account, never a key file
   in the repo. Firecrawl is never used (D34).
5. Privacy (section 12): holdings and profile are read in the browser only; never commit
   personal data; `website/data/latest.json` stays public-safe; newspaper PDFs and page text are
   never stored - only facts and own-words summaries (40 words or fewer). The paper ledger is
   the MODEL portfolio only.
6. Never treat a TARGET item as existing: check with `git ls-files` first (section 4).
7. One Claude scheduled task only: "India 09:30 newspaper reader + filings scan" (D17, D30;
   steps in PROJECT_MASTER.md section 6); Claude creates no other scheduled task. Quality rule D31: read everything completely; one item = one article;
   every fact with paper and page/section; verify before publishing.
8. Take design decisions from the decision register; do not hand decided questions back to Sir. Ask him
   only for real choices between options, any spending, anything irreversible, or changing a
   rule he decided (AD16).
9. Build process (from step 13 only; AD16): one coding session at a time; one sub-agent per branch,
   parallel only on separate files; Claude reviews every diff. Merge when a FRESH clone passes
   `python -m pytest -q` and `python engine/run_daily.py --dry-run` (validator PASS line, schema 2.1)
   and GitHub checks are green; paste the exact last lines; then report to Sir in a short table. CI
   installs `pytest pypdf pyyaml`. After every 2 batches an independent audit of everything built so far;
   fix what it finds (D46). Before deleting anything: check nothing depends on it and it can be
   restored.
10. Documentation: one set, no duplicates. Allowed `.md` files: `README.md`, `CLAUDE.md`, the
    `plan/` files of the workflow above, `plan/Plan.md` (D91), and - only until their content has moved into `plan/` -
    `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md`. No other `.md` files. Reports to Sir: bullets;
    routine reports under 250 words; facts, assumptions, recommendations and open questions kept apart.
11. Every push to `main` deploys `website/` on Vercel (Root Directory `website`; only `main`
    deploys). Data and log branches never deploy (section 12.3).

The real daily run happens only on GitHub (branch `daily-log` holds its log).
