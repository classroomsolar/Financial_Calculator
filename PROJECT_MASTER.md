# Financial_Calculator - Project Master

Owner: Sir (Jay). Last consolidated: 7 Dec 2026 (IST), plan rewritten the same evening;
decisions amended 8 Dec 2026 after the Step 2 reviews (D3, D8, D14, D17, D20, D30, AD7,
AD10, AD13-AD15; each marked "amended 8 Dec 2026, Sir's yes"). Step 3 recorded 8 Dec 2026
(evening): D3, AD11, D12, D16 and D20 amended again ("amended 8 Dec 2026, Sir's yes"); the
Step 3 build choices are marked "design choice 8 Dec 2026, backtest tests it" (section 10).
**9 Dec 2026:** Step 4 backtest merged; Sir's decisions of 9 Dec 2026 (final vision with the
algo trading engine, approval rule, new daily timeline, D13 reworded) marked "Sir's decision
9 Dec 2026"; Step 4 build choices B1-B8 marked "design choice 9 Dec 2026, Step 4"; plan
rewritten as workstreams W0-W14 (section 7).
Project importance: 10/10.

This is one of the two master documents for the repo:

* **PROJECT_MASTER.md** (this file): what the project is, how it is built, what exists, what
  is next, how it is verified, the decisions, the privacy rules and the history.
* **RESEARCH_UPGRADE_SPEC.md**: the research findings and accepted decisions on data
  sources, the scoring model, the backtest design, tax and costs.

Two other files are short pointers only: `README.md` (the GitHub landing page) and `CLAUDE.md`
(read automatically by Claude Code). The 140 requirements, in Sir's own words, live in
`requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`. Section 15 maps every older document to
the section of this file that now holds its content.

---

## 1. Status at a glance (updated 9 Dec 2026)

| Area | State |
|---|---|
| Engine (Python, stdlib) | Steps 2, 3 and 4 merged on `main`. **`main` = `6b46663`** (Step 4 backtest merged 9 Dec 2026 with Sir's yes) plus bot data commits. The decision engine `engine/decision/` ranks the Nifty 500 from the `market-data` price store, reads newspaper facts and official red flags, runs the buy/sell rules on a **paper (model) portfolio** and writes `latest.json` schema 2.1. Quality half = NSE Indices quality-list membership (D3, AD11). **Fresh-copy checks on the merge (9 Dec 2026): `695 passed, 1 skipped`; dry run `PASS ... schema 2.1: 7 actions, 5 red flags, contract OK`.** |
| Live daily job | **First real run 9 Dec 2026:** the morning engine ran 07:04 IST (dispatched by the old 07:00 reader task), `data_asof` 2026-12-08, regime RISK_ON, 20 BUY / 20 HOLD ranks, all 4 papers MISSING (no PDFs uploaded by 07:00). `website/data/latest.json` on `main` is **schema 2.1** since that run. W2 (merged 9 Dec 2026) moved `daily_run.yml` to the 9 Dec timeline: evening run on `workflow_run` after market-data, morning run by the reader's dispatch with a 10:45 IST backup cron, Saturday weekly; market-data 19:00 + 22:00 IST (section 6). GitHub's own cron runs hours late (the 19:00 market-data job ran at 06:00). |
| Backtest (Step 4) | Merged 9 Dec 2026: `engine/backtest.py`, `engine/index_history.py`, `engine/config/backtest.json`, `engine/config/index_membership_history.json`. First real report on the no-deploy branch `backtest-log` (commit `69ccd3f`, report for engine `f5a2065b`): **verdict FAIL only because the benchmarks are missing** (fail-closed, flag `BENCHMARKS_MISSING`). Data fixes in W3 (benchmarks, past members, price gaps), re-run in W4. **W4 re-run 9 Dec 2026** (report `backtest_2026-12-08_788d78dea7_a7476fdb.json`, `backtest-log` eefc3e4): **verdict FAIL on C1, C2, C3** - model 9.22%/yr after tax vs NIFTY 50 TRI 10.45% (C1 needs 12.45%), best of Momentum 30 TRI 12.57% / Quality 30 TRI 11.04% minus 1 pt = 11.57% (C2), drawdown -26.07% vs limit -25.43% (C3); C4 52.5% of 1-year windows beat NIFTY 50 (pass); C5 variants 9.22/8.02/7.82 (pass). T+1 VWAP 8.67%. Grid regime on: 0 of 54 pass C1-C4. Next: Step 5 audit (fresh chat, india-backtest-auditor) shown as a quality score on the Performance page (D13 as reworded 9 Dec 2026). |
| Step 4A (W1) | **Merged 9 Dec 2026** (W1, merge on green): branch `step4a-ops-fixes` @ `fc78279` + docs. `actions_valid_from.reason` = PRE_OPEN / MARKET_HOURS / AFTER_CLOSE; evening run records the paper-ledger orders, morning run only red-flag exits; weekly quality-list refresh. Fresh copy: `749 passed, 1 skipped`; dry run PASS schema 2.1. |
| Website | MarketMind v4 (Step 2C, merged 8 Dec 2026): 8 pages, "i" help on every item, glossary, CSP. Each section shows the real `latest.json` when it has that section, otherwise SAMPLE data with a SAMPLE badge. Vercel builds `website/` from `main` only (Root Directory = `website`; Ignored Build Step = only `main`, set 8 Dec 2026); SSO protection is on. |
| Daily headline feeds | **Built 9 Dec 2026 on branch `probe-news-feeds` (draft PR #22, not merged).** `engine/news/feeds.py` + `engine/config/news_feeds.json`: 13 RSS feeds proven by probe run 48233071849 (ET x3, Mint x2, CNBC-TV18 x2, Moneycontrol x2, BusinessLine, FT; BS and FE only via Google News site search). Morning and evening runs fetch them before the engine, archive them on the no-deploy branch `news-feeds`; titles + links only; a headline is a SUSPECTED red flag only (D32). A failed fetch = `news_feeds` MISSING, never a failed run. |
| Privacy | All personal data purged from the repo and its history (6 Dec 2026). The repo is private. |
| Research | Round 1 accepted 6 Dec 2026; rounds 2 and 3 done 7 Dec 2026 (RESEARCH_UPGRADE_SPEC.md sections 11-12). |
| Plan | **Rewritten 9 Dec 2026** (section 7): workstreams W0-W14 towards one "Today's list" by about 10:40 IST that merges the quant rank, the algo trading engine and the news engine. W0 (housekeeping) done except Sir's own steps; W1 (Step 4A) merged 9 Dec 2026; W2-W3 next. Steps 1-4 done (history in section 7). |
| Step 2 (8 Dec) | **Merged 8 Dec 2026** with Sir's yes: #5 red flags (2D), #6 data (2A), #7 newspaper reader (2B), #8 website v4 (2C), #9 docs. |
| Step 3 (8 Dec) | **Merged 8 Dec 2026** with Sir's yes: #10 (3A: fundamentals probe, lender types, NSE Indices quality lists), #11 (3B: decision engine, latest.json 2.1, workflows), #13 website reads 2.1 codes, #12 docs, #14 hotfix (tests never read the live latest.json). |
| Claude tooling | 6 skills, NSE official MCP connectors, and **one** Claude scheduled task (Sir's decision 9 Dec 2026, D30 amended again): **"India 09:30 newspaper reader + filings scan"** (permanent; reads the papers and publishes the NSE-filing red flags to `filings-facts` before it dispatches the morning run). The "India 10:30 AM market digest" task is **retired** (Sir deletes it in the app) (section 6; W0 checks that the live task list matches). The GitHub MCP connector returns 404 for this private repo until Sir re-installs the Claude GitHub app with access to it; until then Claude merges with `git merge` + `git push` and gives Sir the compare link. |
| Cloud tests (7-8 Dec) | From GitHub Actions: NSE MCP, AMFI and MFapi work; NSE archive files, NSE filings RSS and Business Standard RSS are BLOCKED (spec section 2.0). Probes: SEBI RSS, RBI press releases RSS, IBBI public announcements and niftyindices.com constituent lists (incl. the 4 quality lists) answer from GitHub; NSE RSS does not. Fundamentals probe (4 runs, 8 Dec): **no free official source of company ratios or pledge is reachable from GitHub** (spec section 2.0). |

## 2. Goal and principles

**Goal:** a private, India-only (NSE only), daily and auditable decision-support system for
Sir's money. It covers:
* idle cash, FD, PPF, NPS, mutual funds/SIPs and NSE stocks
* **one final list ("Today's list")** on his private website every weekday by about 10:40 IST
  (Sir's decision 9 Dec 2026; was: before the 9:15 AM open): which NSE stocks to consider
  buying, which of his holdings to sell or trim, and why. It merges two engines:
  * **A. Algo trading engine** (W5): real, traditional algorithmic trading - trend following,
    momentum, breakout, mean reversion, moving-average and indicator systems, volatility and
    volume systems, relative strength / sector rotation, gap strategies and other established
    strategies that work on our data - each with exact entry, stop-loss, target or trailing
    exit, position size and holding rules, backtested with costs. **The only difference from
    normal algo trading: the tool never places the order.** It produces the signal and a ready
    order ticket; Sir decides and places every order himself in his broker app.
  * **B. News engine** (W6): what the four newspapers he uploads (FE, ET, Mint, BS) and any
    magazine he adds to the same Drive folder say - expert calls, sector and theme views,
    company news, red flags - plus official red-flag sources.
  * The quant rank model (50% NSE quality lists + 50% momentum, percentile ranks) stays the
    core ranking and is one input to the merged list.

Principles (from Sir's decisions, October and December 2026; amended 9 Dec 2026):
1. **Index funds by SIP stay the default core of Sir's wealth plan; Sir decides his own
   real-money amounts** (Sir's decision 9 Dec 2026, D13 reworded). The planner keeps the
   core/satellite split as its default (stock model at most 20% of equity unless Sir sets
   another amount in his private profile). The backtest verdict, the independent Step 5 audit
   (W4) and the live rehearsal (W10) are quality scores Sir reads on the Performance page, not
   a lock on his own decisions.
2. **No order execution by the tool, ever.** Every output is a research label or an order
   ticket for Sir to place himself; the tool never asks for broker logins or API keys for
   orders. No leverage, F&O or automatic order placement. Algo strategies run on end-of-day
   bars (intraday data only if W3.6 proves a free, allowed source).
3. **Missing data shows as missing.** It is never a guessed number: no BUY with missing
   inputs, and no fabricated prices or holdings.
4. **Private data never reaches a server.** Holdings and personal profile are read in the
   browser only.
5. **Every number has a source and a date; every recommendation is traceable** (source, date,
   number, rule; Sir's decision 9 Dec 2026). Costs and tax rates are dated data, not code.
6. **The core runs free without Claude** (Sir's decision 9 Dec 2026): data, ranks, algo
   strategies, sell rules and the website run on GitHub Actions + Vercel. Claude is used for
   building and for reading the newspapers; if Claude stops, the tool still gives the quant +
   algo list and marks news as MISSING (W9). No paid API, no paid data, no new spending; no
   Firecrawl again. Running the job on Sir's own PC comes later, only after the cloud system
   is complete (W13).
7. **Honest status.** Every feature is labelled planned, built, verified or blocked, and is
   never claimed early.
8. **Sir does not run code.** Claude builds and runs it. The website works in a browser.
9. **Plain language.** Every answer is simple and step by step, with the technical rigour
   kept intact.

## 3. Architecture and decisions

### 3.1 How the pieces fit (decided 7 Dec 2026, amended 8 Dec 2026; timeline Sir's decision 9 Dec 2026)

Engine, reader and website are merged on `main` and ran for real on 9 Dec 2026 (section 1).
The timeline below is the 9 Dec 2026 target; W1 (ledger and `actions_valid_from`) and W2
(workflow triggers) put it into code; both merged 9 Dec 2026. First real proof of the new
triggers: the first weekday after the merge (evening run after the 19:00 market-data run; 22:00
slot and 10:45 backup show gate SKIP when their work is already done).

```
GitHub Actions (private repo), weekday evening
   after 15:30  market_data job (cron 19:00 IST, often late; W2 adds a 22:00 IST second cron that
                exits early if today's data is published): NSE MCP prices -> 5-year raw + adjusted
                store on branch market-data (previous head in market-data-prev)
   when market_data finishes  EVENING run (workflow_run trigger on market_data, not cron):
                ranks (50% quality-list percentile + 50% momentum percentile), algo strategies (W5),
                sell rules on today's close; paper-ledger orders for the next open
        |
Sir (phone, up to ~09:10 IST): uploads FE, ET, Mint, BS PDFs (and any magazine) -> his Drive folder
        |
        v  09:30-10:30 IST - Claude scheduled task "India 09:30 newspaper reader + filings scan"
           (the only Claude scheduled task; mode claude_session, on Sir's existing plan; Google
           Drive connector under Sir's own login; GitHub connector). Full read of every page, papers
           read in parallel (one sub-agent per paper or magazine), no time box (W6.0); an independent
           VERIFY sub-agent re-checks every part before merge-parts (D31). A Drive file over the
           connector's 10 MB limit is read on the TEXT ROUTE (its plain text, saved as <name>.txt
           under /tmp; paper PARTIAL; page = text section; decision 9 Dec 2026, section 10).
           session_mode.py checks schema, copy check and NSE symbol resolver, deletes the PDFs and
           text files, publishes ONLY the facts files to branch news-facts. In parallel a FILINGS
           sub-agent web-fetches the NSE filings RSS feeds and publishes the red-flag filings with
           filings_mode.py to branch filings-facts. When both are published it dispatches
           daily_run mode=morning. (The 10:30 market digest task is retired, 9 Dec 2026.)
        |
        v  ~10:30-10:40 IST  MORNING run (dispatched by the reader; 10:45 IST GitHub backup cron that
           exits early if a morning run already succeeded today): facts from news-facts + official red
           flags (SEBI RSS, RBI press releases RSS, IBBI public announcements) + NSE MCP | AMFI NAVAll |
           MFapi.in + NSE-filing facts from filings-facts -> red-flag levels (D20) -> news overlay -> final merged list -> red-flag exits only
           into the paper ledger -> validator 2.1 -> commit website/data/latest.json (schema 2.1)
   Sat 09:00  weekly: rank-exit and buy lists for Monday's open (signal = the week's last close),
              expert scorecard, model summary -> paper-ledger weekly/<date>.json
        |
        v  Vercel (private, SSO; Root Directory = website; only main deploys)
website v4: Today | My Portfolio (holdings read in the browser only) | Planner | Rankings |
            Stock | Experts & Market | Performance | Learn, with an "i" help popup on every item
        |
        v
from ~10:40 IST Sir reads "Today's list" and places his own orders during market hours
(no order execution by the tool, ever)
```

Consequences (Sir's decision 9 Dec 2026; every workstream respects them):
* Recommendations are published **during market hours**; that is the normal mode, not a late
  run. The website says: "Signals use the close of <date>; published <time> while the market
  is open; prices have moved since - check the live price before ordering."
* `actions_valid_from.reason` (W1): `PRE_OPEN` (run finished before 09:15 of the planned
  session), `MARKET_HOURS` (finished 09:15-15:30 of that session: valid today at live prices,
  with the note above; the normal case, shown as a calm info line), `AFTER_CLOSE` (finished
  after 15:30 or on a non-session day: valid from the next open; the only case with an amber
  banner). The validator follows these three reasons.
* Paper ledger (MODEL portfolio): buys, sells and trims are recorded by the **evening** run;
  the morning run records only red-flag exits; both fill at the next open after recording,
  never back-dated (S9, D24).
* The backtest adds an execution variant "buy/sell at T+1 VWAP" (VWAP = traded_value / volume
  from the raw store) next to the T+1 open default, to model Sir buying during the day.

No AI API key, no paid API and no Google service account anywhere in this flow (Sir,
8 Dec 2026).

### 3.2 Architecture decisions

| # | Decision | Why |
|---|---|---|
| AD1 | Core scope first. Other register items are phased, not dropped. | Decision value soonest |
| AD2 | Daily end-of-day pipeline on GitHub Actions in the private repo. No server to run. | Free, auditable; Sir never runs Python |
| AD3 | Zero private data on any server. Holdings stay in the browser; Vercel SSO is the access layer. | Privacy by design |
| AD4 | Python is the source of truth for maths. Browser JS does only private-data maths and must match shared test vectors. | Stops Python/JS drift |
| AD5 (amended 9 Dec 2026, Sir's decision) | Daily, not hourly: the engine and the algo strategies (W5) run on end-of-day bars. Intraday or live prices only if W3.6 proves a free, allowed source reachable from GitHub; no paid feed. Was: intraday only with a licensed feed Sir approves. | Free intraday data is not licensed for this use; no new spending |
| AD6 | AI proposes, code decides. Deterministic code computes every number and every label. The AI reader only extracts what the newspapers say. A separate fresh agent does the independent audits. | Reproducible numbers |
| AD7 (rewritten 7 Dec; amended 8 Dec 2026, Sir's yes) | News = all four newspapers Sir uploads daily (FE, ET, Mint, BS), read in full by the Claude scheduled newspaper reader (AD14; was: an AI reader on GitHub Actions), plus official red-flag sources reachable from GitHub. Only extracted facts and own-words summaries (40 words or fewer, never more than 12 consecutive words of the source) are stored; PDFs are deleted after each run and never committed. Sir is responsible for the source of the PDFs (his own subscriptions). | Sir's plan; copyright: personal use, facts only |
| AD8 (reworded 9 Dec 2026) | No order execution by the tool, ever. The algo engine (W5) and order tickets (W8) give signals and ready tickets; Sir places every order himself in his broker app. No broker API, no broker login or API key for orders. | SEBI retail algo framework; Sir's rule |
| AD9 | Evolve the design; v4 reuses v3's tested parts. | Requirement V010 |
| AD10 (amended 8 Dec 2026, Sir's yes) | Data for CI only from the NSE official MCP endpoint, AMFI, MFapi, niftyindices.com (NSE Indices Ltd) constituent lists, newspaper facts on branch `news-facts` (written by the Claude scheduled reader) and official sources proven reachable by a probe (was: also Sir's Drive folder and the AI reader API). The niftyindices lists include the 4 NSE Indices quality lists and their 3 parent lists (D3; dated snapshot under `engine/config/quality_lists/`); the RBI List of Scheduled Commercial Banks page is read by the fundamentals probe only (lender-type re-check; added 8 Dec 2026). No paid API or paid data tool. No yfinance, bfinance, financeindia, nsepython or live `www.nseindia.com/api/`. No BSE. | 403/429 from cloud IPs; robots.txt; Sir: NSE only, no spending |
| AD11 (amended 7 Dec; amended 8 Dec 2026, Sir's yes) | Model = 50% quality + 50% volatility-adjusted momentum, rank-based, on Nifty 500 with a liquidity filter. Ranks are checked weekly with a buffer (buy top 20, sell below 40); stop-losses and confirmed red flags act daily. NIFTY 50 below its 200-EMA = no new buys. **Quality half (amended 8 Dec 2026, Sir's yes) = the NSE Indices quality-list score** (`engine/quality_lists.py`): the share of the applicable quality lists (Nifty500 Quality 50 for every stock; NIFTY200 Quality 30, Midcap150 Quality 50 or Smallcap250 Quality 50 by parent list) that hold the stock, 0 to 1. A known pledge is not a required input (D12, D20). Lenders and insurers are scored the same way (D16 lender block superseded). **Rank method (design choice 8 Dec 2026, backtest tests it):** `model.json` `rank_method` = `percentile`: both halves become percentile ranks across the eligible universe (ties share the average rank); composite = 0.5 x quality_pct + 0.5 x momentum_pct; ties broken by momentum_pct, then symbol. `zscore` is kept for comparison (z-scoring the near-0/1 quality score gave members about +2.85 and non-members about -0.52, so momentum barely counted). Was: quality = z-scores of ROE, ROCE, OCF/PAT, D/E, PE from fundamentals files. | NSE factor-index evidence + Sir: no fixed holding period; 8 Dec: no free official ratio source reachable from GitHub (D3) |
| AD12 | Claude replaces Google AI Studio and the ChatGPT automations. | Sir's decision, 6 Dec 2026 |
| AD13 (amended 7 Dec; amended 8 Dec 2026, Sir's yes) | Cron data = NSE official MCP endpoint + AMFI + MFapi + niftyindices.com (NSE Indices Ltd) constituent lists. Newspaper facts come from the Claude scheduled reader through branch `news-facts` (AD14). Red flags come from the official sources enabled after the Step 2D probe: SEBI RSS, RBI press releases RSS, IBBI public announcements (NSE RSS disabled: blocked from GitHub). Was: newspapers read by an automatic reader on GitHub. | Probe 7 Dec: archives, NSE RSS and BS RSS blocked from GitHub; SEBI, RBI, IBBI and niftyindices answer |
| AD14 (7 Dec; amended 8 Dec 2026, Sir's yes; time amended 9 Dec 2026, Sir's decision) | Newspaper reader = a Claude scheduled task on Sir's existing plan, weekdays **09:30 IST** ("India 09:30 newspaper reader", renamed "India 09:30 newspaper reader + filings scan" 9 Dec 2026, D30; was 07:00), mode `claude_session`, **permanent**; full read of every page, papers in parallel, no time box (W6.0); it dispatches the morning run. `engine/news/session_mode.py` enforces the schema, the copy check, the NSE symbol resolver and PDF deletion, and publishes only the facts files to the orphan branch `news-facts`. No AI API key and no paid API. Every extracted item must pass the fixed JSON schema before use; anything unresolved is shown as unresolved, never guessed. Was: an AI API called from GitHub Actions with a key in GitHub Secrets. | Sir: no paid API and no more spending (8 Dec 2026); the reading is done on the plan he already has |
| AD15 (7 Dec; amended 8 Dec 2026, Sir's yes) | Google Drive is read through the Claude Google Drive connector under Sir's own login, inside the scheduled reader task. No service account. Folder general access stays Restricted. Was: a read-only service account with its key in GitHub Secrets. | No key to leak or rotate; the folder was "anyone with the link" |
| AD16 (7 Dec; approval rule amended 9 Dec 2026, Sir's decision) | Build process: AI sub-agents, one branch (and pull request when the connector works) each, parallel only on separate files; Claude reviews every diff itself. **Merge on green:** merge when a fresh clone passes `python -m pytest -q` + `python engine/run_daily.py --dry-run` and GitHub checks are green, then report the exact output to Sir in a short table (branch, head sha, what changed, tests). Ask Sir only for real choices between options, any spending, anything irreversible, or changing a rule he decided. Was: Sir approves every merge. | One writer per file; independent review; speed (Sir's standing yes, 9 Dec 2026) |
| AD17 (7 Dec) | Borrowed designs: NSE Nifty200 Momentum 30 (formula, buffer, liquidity and pledge screens), ai-hedge-fund (kill switch, approval step, append-only paper ledger), FinRobot (schema-validated agent output), FINSABER (signal at close, execution and expert-call pricing at the next open), TipRanks (per-expert scorecard), TradingAgents (separate reader, judge and risk roles; written reason for every decision). | Research round 3 (spec section 12) |

## 4. Repository map - built vs target (updated 9 Dec 2026, after Steps 2-4 merged)

```
/                          README.md, CLAUDE.md, PROJECT_MASTER.md, RESEARCH_UPGRADE_SPEC.md, COPYRIGHT.txt, .gitignore
engine/                    Python engine (stdlib only; pypdf only for the parked PDF pipeline)
  run_daily.py             --dry-run (SYNTHETIC) | real run; --mode morning|evening|weekly, --persist, --store,
                           --news-facts, --news-feeds, --ledger, --universe, --red-flags(-out), --now, --out. Runs engine/decision;
                           the validator (--require 2.1) gates the write; exit 1 FAIL, exit 3 no price store (old file kept)
  decision/                Step 3 decision engine: prices.py (Nifty 500 universe + market-data store: adjusted series
                           for momentum/EMA/price_history, raw series for liquidity; gates STALE_PRICES,
                           CORPORATE_ACTIONS_UNVERIFIED, PRICE_GAPS_IN_LOOKBACK, LENDER_TYPE_UNRESOLVED; regime),
                           newsfeed.py (facts from branch news-facts -> newspapers, views, outlook, sector views),
                           redfeed.py (SEBI/RBI/IBBI + newspaper facts through engine/redflags), rules.py (D20-D26),
                           scorecard.py (D18, D24), ledger.py (append-only, hash-chained paper ledger of the MODEL
                           portfolio), latest21.py (latest.json 2.1), calendar.py (NSE sessions), pipeline.py
                           (one run per mode), synthetic.py (SYNTHETIC fixtures for --dry-run and tests)
  quality_lists.py         NSE Indices quality lists: fetch | snapshot | score; quality_score = member lists /
                           applicable lists; stale (> 7 months), missing or sha256 mismatch -> no score
  scoring.py               50Q/50M rank model with gates; quality_source nse_quality_lists (default in model.json) or
                           legacy fundamentals (D16 peer groups, inactive); rank_method percentile | zscore
  jsonschema_lite.py       stdlib JSON-schema subset used by the 2.1 validator
  validate_latest_json.py  schema 2.0/2.1 + privacy + decision-invariant validator (--require 2.1 in the daily job)
  universe/                Step 2A: constituents.py (niftyindices lists), classify.py (is_financial, lender type),
                           liquidity.py (bottom 10% by 6-month traded value), store.py + backfill.py (5-year store)
  news/                    Step 2B: session_mode.py (prepare, print-rules [--paper CODE], check, merge-parts,
                           finalize, publish to news-facts; text route for Drive files over 10 MB: `<name>.pdf.txt`
                           -> text sections of `session.text_section_chars` 12000, manifest news-session-manifest-1.2,
                           paper PARTIAL; works for magazines and per-paper parts too), schema.json (news-facts-1.1:
                           extra sources MAG1-MAG9), copycheck.py, resolver.py (+ aliases.csv, ambiguous.csv),
                           sector_map.json; W6 (9 Dec 2026): themes.py (expert + theme analysis vs
                           rank/quality/momentum/algo), stock_layer.py (per-stock news over 5 sessions, polarity by
                           rule table POLARITY), filings_mode.py (check, publish to branch filings-facts, used by the
                           09:30 reader task's filings step since 9 Dec 2026; its docstring/NOTE
                           text still says "10:30 market digest" - updated in the next code PR);
                           config/theme_map.json (33 themes);
                           feeds.py (9 Dec 2026, D32): daily headline RSS feeds from engine/config/news_feeds.json ->
                           news_feeds_<date>.json (source, feed id, title <= 200 chars, link, IST time, NSE symbol or
                           null, red-flag type or null; never article text) -> latest.json news[] rows kind "headline"
                           and SUSPECTED-only red flags (evidence source_kind "headline")
  redflags/                Step 2D: sources.py (SEBI, RBI, IBBI), rules.py (SUSPECTED/CONFIRMED, D20), filings.py (W6: NSE-filing facts from branch filings-facts), news_adapter.py
                           (C4), probe.py, output.py, run.py, company_map.py
  fundamentals_probe.py, fundamentals_readers.py, fundamentals_build.py   Step 3A probe of free official fundamentals
                           sources (none works from GitHub) and the only writer of the two fundamentals files
  fundamentals.py          loads + validates both fundamentals files (legacy path; files header-only)
  sources/                 nse_mcp.py (NSE official MCP client), mf_nav.py (AMFI NAVAll + MFapi), net.py,
                           synthetic_mcp.py (SYNTHETIC server for --dry-run/tests)
  build_latest.py          legacy schema 2.0 builder, kept for its tests and helpers used by decision/pipeline.py
  costs_tax.py             NSE delivery costs, holding period, FY tax ledger, harvest value
  algo/                    W5 (merged 9 Dec 2026): algo trading engine, manual execution only. indicators.py
                           (SMA/EMA, Wilder RSI/ATR, Bollinger 20/2, Donchian), strategies.py (17 strategies, sources
                           cited), data.py (store + point-in-time screen incl. past members), signals.py, algo_backtest.py
                           (per-strategy backtest: next open and T+1 VWAP, costs, tax, regime gate, cash yield, NIFTY 50
                           TRI benchmark), live.py (latest.json `algo` section, open-signal tracking on paper-ledger
                           `algo/open_signals.json`), sizing.py; config/algo.json (rules, activation rule),
                           config/algo_stats.json (dated run, stats_hash)
  backtest.py              Step 4 (merged 9 Dec 2026): replay of the live model, report contract 1.1, robustness grid,
                           point-in-time Nifty 500 + quality-list membership, fail-closed verdict (B1-B8, section 10)
  index_history.py         Step 4: rebuilds past Nifty 500 and quality-list membership from NSE Indices press releases
  cli.py, market_engine.py, nse_pipeline.py, nse_daily.py, market_store.py, corporate_actions.py,
  benchmark_pipeline.py, backtest_quality_gate.py, portfolio_analytics_v04.py, pdf_pipeline.py (parked),
  news_dedupe.py           v0.4 modules (prototype backtests, store, audits; see section 5)
  config/model.json        run settings: weights, quality_source, rank_method, paused (kill switch), sell_rules,
                           scorecard, paper_ledger (Rs 10 lakh notional), lookback and price-gap settings
  config/quality_lists.json, config/quality_lists/2026-12-08/   7 niftyindices lists (exact bytes) + manifest.json
                           (sha256, rows, retrieved_at_ist, github_run_id, effective_from 2026-12-08)
  config/universe/         nifty500.csv (+ manifest), industry structure, classification_overrides.csv (23 reviewed
                           lender types), classification_coverage.json, liquidity_<date>.csv (+ manifest)
  config/fundamentals_sources.json, fundamentals_coverage.json   probe candidates/results, coverage (0 filled)
  config/costs_tax.json, nse_holidays.json, news_reader.json, redflag_sources.json, mf_watchlist.csv
  config/backtest.json, config/index_membership_history.json   Step 4 backtest settings and membership history
  config/watchlist.csv     RETIRED 6-stock list (Step 3 uses config/universe/nifty500.csv)
  inputs/fundamentals.csv, fundamentals_financials.csv   header only (no free official source; D3)
  tests/                   695 passed, 1 skipped on main (9 Dec 2026); fixtures/ (recorded real replies, trimmed public pages, SYNTHETIC cases)
website/                   MarketMind v4: index.html, assets/ (app.js, wealth_core.js, help.js, tools.js, app.css),
                           data/ (latest.json written by daily_run.yml, contract_latest_2_1.json, glossary.json,
                           SAMPLE/SYNTHETIC files, test_vectors.json), tests/, vercel.json (only main deploys; CSP)
.github/workflows/         daily_run.yml (W2, 9 Dec 2026: `gate` job + `run` job; evening on workflow_run
                           after market-data on main (success only, dedup per market-data head), morning by the
                           reader's workflow_dispatch + 10:45 IST backup cron `15 5 * * 1-5` (skips if a
                           `daily-run mode morning` run succeeded today after 09:00 IST), Saturday 09:00 weekly
                           `30 3 * * 6`; run-name carries the mode; daily jobs run a 189-test smoke subset, the full
                           suite runs in ci.yml; log daily-log; guard code engine/ops/schedule_guard.py),
                           market_data.yml (19:00 IST `30 13 * * 1-5` + 22:00 IST `30 16 * * 1-5`, whose gate skips
                           when market-data head is VERIFIED-OK for the expected session; branches market-data, market-data-prev,
                           market-data-log), ci.yml (every push: pytest + dry run, log ci-log; pull requests also
                           run a REAL read-only live check), news_reader.yml (checks only, no schedule),
                           redflag_probe.yml (Mondays 07:10 IST, log redflag-probe-log), fundamentals_probe.yml
                           (pull_request + manual; log fundamentals-probe-log; also fetches the quality lists),
                           probe_sources.yml (Mondays 06:45 IST, log probe-results). actions/checkout@v7, setup-python@v7.
.github/scripts/           probe_nse_mcp.py
requirements/              COMPLETE_REQUIREMENTS_REGISTER.csv (140 rows, Sir's wording, verbatim)
```

Data and log branches (no Vercel deploy; section 12.3): `market-data`, `market-data-prev`,
`market-data-log`, `news-facts`, `paper-ledger` (ledger.jsonl, ranks/<date>.json,
weekly/<date>.json), `daily-log`, `ci-log`, `probe-results`, `redflag-probe-log`,
`fundamentals-probe-log`, `backtest-log` (Step 4 reports; added 9 Dec 2026), `news-feeds`
(daily headline feeds `<date>/news_feeds_<date>.json`, written by daily_run morning/evening; added
9 Dec 2026, D32), planned
`filings-facts` (W6; created by the first publish of the 09:30 reader task's filings step). The daily job checks the data branches out into `.data/`
(git-ignored).

**Built in W1 (Step 4A, merged 9 Dec 2026):** weekly quality-list refresh by the market_data job
into `market-data` `quality_lists/<date>/`; closes on liquidity-dropped rows; `actions_valid_from`
`{session_date, reason, signal_close, finished_ist, paper_orders_session, note}` with reason
PRE_OPEN / MARKET_HOURS / AFTER_CLOSE (`engine/decision/pipeline.py`), checked by
`validate_latest_json.py` (finish time fits the reason; MARKET_HOURS carries the note; the named
session had not closed at finish; `signal_close` = data_asof; no action names an open before the
session); `pipeline.orders_to_record` (evening: every BUY/SELL/TRIM; morning: D22c red-flag exits
only; weekly: none); website `WealthCore.validFromView` (MARKET_HOURS calm grey line, AFTER_CLOSE
amber banner, PRE_OPEN nothing). `daily_run.yml` persists the ledger in every mode (cron times
unchanged until W2).

**TARGET (not built yet; workstreams in section 7, status 9 Dec 2026):**
1. `engine/config/benchmarks/` (niftyindices TRI and NIFTY 50 price CSVs + manifest, W3.3),
   `past_members/` on `market-data` (W3.2), a coverage check in market_data (W3.1)
2. `engine/algo/` and `engine/config/algo_stats.json` (algo trading engine, W5); latest.json
   additive sections `algo` (W5) and `todays_list` (W7); browser order tickets (W8)
3. `engine/triage.py` (local only), the Python side of the shared triage vectors (the JS side and
   `website/data/test_vectors.json` exist since Step 2C)
4. Manual-file parsers for `sec_bhavdata_full` / legacy `cm..bhav` (only if the backtest needs
   history the MCP lacks)
5. CI privacy scanner (audit A1), runbook (W9, section 5)
6. Test case list: kept in section 8 (no separate .md file)

Never describe a TARGET item as existing.

## 5. How to run things (Claude runs these; Sir does not need to)

```
python -m pytest -q                                   # all engine tests, from the repo root
python engine/run_daily.py --dry-run                  # offline SYNTHETIC end-to-end run, ends with the validator PASS line
python engine/run_daily.py --mode morning --persist  # real run (GitHub Actions only: this sandbox cannot reach SEBI/RBI/IBBI/AMFI/MFapi)
python engine/run_daily.py --mode evening --store <market-data checkout> --news-facts <news-facts checkout> \
       --ledger <paper-ledger checkout> --out /tmp/latest.json   # read-only research run on real data (never committed)
python engine/validate_latest_json.py --require 2.1 website/data/latest.json   # the daily job's gate
python engine/news/feeds.py fetch --out .data/news-feeds/<D> --date <D>   # daily headline feeds (GitHub runner only;
       # this sandbox's proxy blocks the hosts); offline: add --fixtures engine/tests/fixtures/news_feeds --now <ISO>
python engine/run_daily.py --mode morning --news-feeds .data/news-feeds ...   # engine reads <D>/news_feeds_<D>.json
python engine/backtest.py --store .data/market-data --out engine/reports/ [--grid full|default] \
       [--benchmarks engine/config/benchmarks]   # Step 4 backtest (report to branch backtest-log)
python engine/quality_lists.py score [--today YYYY-MM-DD]   # quality-list scores for the universe (snapshot checks)
python engine/quality_lists.py fetch --out DIR        # fetch the 7 niftyindices lists (GitHub only; used by the probe)
python engine/quality_lists.py snapshot --from DIR --date YYYY-MM-DD --how "..." --run-id N   # reviewed dated snapshot
python engine/fundamentals_build.py coverage          # fundamentals coverage table (0 filled today)
python engine/fundamentals.py check                   # validate both fundamentals files (legacy path)
cd engine
python cli.py portfolio-audit --portfolio samples/SYNTHETIC_ONLY_portfolio_snapshot.json --output reports/pa.json
python cli.py daily-report    --portfolio samples/SYNTHETIC_ONLY_portfolio_snapshot.json --output reports/dr.json
python cli.py market-store-audit --output reports/market_store_quality.json
python cli.py indicators --csv samples/SYNTHETIC_ONLY_TESTONLY_adjusted.csv --output reports/x.json --synthetic-test
python cli.py backtest --csv samples/SYNTHETIC_ONLY_TESTONLY_adjusted.csv --strategy trend_200d_atr --output reports/x.json --synthetic-test
python cli.py portfolio-risk-v04 --output reports/portfolio_risk_v04.json
```

* `engine/data/` and `engine/reports/` are git-ignored. A real portfolio snapshot, if ever used
  locally, goes in `engine/data/` and is never committed.
* Non-synthetic backtests need `--history-review` (`backtest_quality_gate.py`).
  Synthetic fixtures need `--synthetic-test`.
* Synthetic results must never be quoted as performance.

**NSE bhavcopy (manual or fetched):**
* Source page: https://www.nseindia.com/all-reports, file "CM-UDiFF Common Bhavcopy Final".
* File URL: `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`.
* The old CM bhavcopy CSV format was discontinued in July 2024.

```
python nse_pipeline.py attest   --file FILE.zip --date YYYY-MM-DD --reviewed-by "operator" --source-url "<nsearchives URL>"
python nse_pipeline.py download --date YYYY-MM-DD --out data/nse_archives/<file>.zip
python nse_pipeline.py import   --file FILE.zip --date YYYY-MM-DD --store data/nse_raw_unadjusted
python nse_daily.py [--fetch]
```

* `import` rejects a wrong ISIN, duplicate EQ rows, bad OHLC, a wrong date, ZIP-bomb risk,
  altered receipts and contradictory same-date bars.
* A file without a receipt is tagged `USER_SUPPLIED_UNVERIFIED_ORIGIN`.
* An attestation is the operator's statement that the file came from NSE. The SHA-256 only
  detects later changes; it does not prove where the file came from.

**Corporate actions (rule D15, Sir, 7 Dec 2026):**
* **Daily `latest.json`: automatic.** `nse_mcp.adjust_for_corporate_actions` applies NSE's own
  `adjustmentFactor` from `get_corporate_actions` for SPLIT/BONUS events inside the price window
  (1:1 bonus = 0.5, 10->2 split = 0.2, 1-for-10 consolidation = 10). Every applied event is listed in
  the row's `corporate_actions_applied`. A SPLIT/BONUS without a usable factor, or a failed lookup,
  excludes the stock (CORPORATE_ACTIONS_UNVERIFIED). The bulk-quote cross-check
  (QUOTE_HISTORY_MISMATCH) catches a raw series that disagrees with NSE's own close.
* **Backtest history (Step 4, before any real money): human-reviewed only.** The rest of this
  block applies to every series `backtest.py` uses.
* Prices stay unadjusted until a human-reviewed JSON covers the whole date range:
  `{symbol, isin, status: "HUMAN_REVIEWED_APPROVED", covered_from_date, reviewed_through_date, official_source_url, events: [{type: SPLIT|BONUS, ex_date, shares_after_per_share_before, official_source_url}]}`.
* An empty `events` list means someone checked the period, not that software proved there
  were no events.
* For a 2-for-1 split, prices before the ex-date are divided by 2 and volumes multiplied by 2.
  Dividends, rights, mergers and demergers need separate handling for total-return series.

**NIFTY TRI benchmark** (W3.3, 9 Dec 2026: NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI, NIFTY200 QUALITY 30
TRI from 01-Dec-2021 and NIFTY 50 price from 01-Jan-2021, all from niftyindices.com; route 1 a GitHub
job, route 2 Claude in Chrome on Sir's PC, route 3 Sir downloads them; saved with a manifest to
`engine/config/benchmarks/`):
* Source page: https://www.niftyindices.com/reports/historical-data.
* Save a manifest with it: `{sha256, attested_source_url, reviewed_by, expected_index: "NIFTY 50"}`.
* Then run: `python cli.py nifty-tri-compare --tri-csv ... --manifest ... --strategy-report ... --output ...`

**Price CSV input for indicators and prototype backtests** (one symbol per file):
`date,symbol,open,high,low,close,volume,adjusted,corporate_actions_checked,source_url,synthetic`.
* `date` is YYYY-MM-DD. OHLC must be positive and consistent. Volume is a whole number of 0
  or more.
* Set `adjusted=true` and `corporate_actions_checked=true` only after the splits, bonuses and
  volumes have really been reconciled. Changing the flags without adjusting the values
  corrupts the backtest.
* `source_url` must point to the permitted original source. Synthetic rows set
  `synthetic=true` and are accepted only with `--synthetic-test`.
* Keep raw and adjusted histories separately.

**Parked PDF pipeline** (`engine/pdf_pipeline.py`, needs `pip install pypdf`; only with publisher rights):
```
python cli.py pdf-register --file C:\Temp\licensed.pdf --publisher "Publisher" --source "Issue YYYY-MM-DD" --rights-approved
python cli.py pdf-validate-and-purge --hash <SHA256> --extraction checked_facts.json --output reports/issue_facts_<date>.json
python cli.py pdf-overdue
```
* The extraction JSON has exactly one `page_index` per page (1..N).
* Each page has `status` `EXTRACTED` or `NO_RELEVANT_ARTICLES`.
* Each fact has `claim`, `source_page`, `source_url` and `verified_status: "VERIFIED"`.
* It deletes the local PDF ONLY when every page is covered. Its receipt records
  `local_path_absent=true` and says remote deletion is not applicable.
* Anything missing keeps the file and logs the failure.

**Other behaviours to keep:**
* XIRR, TWR and fund overlap print `NOT CALCULABLE` when dated inputs are missing.
* Mutual-fund folios are shown as pseudonyms (`MF-01`), and repeated folios of one scheme
  are kept, not merged away.
* The NSE daily job writes `reports/nse_eod_pipeline_status.json`.
* The old prototype `quality_valuation_momentum` strategy expects ready-made `quality_score`
  and `valuation_score` inputs with untested 70/55/45 thresholds. It is a hypothesis only;
  `scoring.py` replaces it for new work.

## 6. Claude skills, connectors and scheduled tasks

| Skill | Use it for |
|---|---|
| india-quant-engine | engine work: data, universe, newspaper reader integration, red flags, scoring, sell rules, backtest, run_daily, cron, latest.json |
| india-wealth-dashboard | website v4: pages, "i" help and Learn, browser-only holdings, planner, triage, goal monitor, privacy, Vercel |
| india-745-morning-digest | The 10:30 IST market digest task is **retired** (Sir's decision 9 Dec 2026, D30). The skill stays for its rules: its red-flag list and source-tagging rules are the rules the 09:30 reader task follows, and its NSE-filing red-flag rules are used by the reader task's **filings step** (filings sub-agent -> `filings_mode.py` -> branch `filings-facts`) |
| daily-8am-premarket-advisor | optional chat brief: Sir asks questions about the day's actions on the website (W0.4 updates it to schema 2.1 and the 10:30-10:40 flow) |
| india-backtest-auditor | independent re-check of every backtest before real money (fresh chat) |
| india-tax-year-end | January-March checklist: loss and gain harvesting, PPF/NPS, deadlines |

Shared contracts that must change together:
* `latest.json` schema: engine, website, advisor. **Schema 2.1 is written by the engine since
  Step 3** (`engine/decision/latest21.py`, checked against `website/data/contract_latest_2_1.json`
  by `validate_latest_json.py --require 2.1`). The file on `main` is 2.1 since the first real
  run (9 Dec 2026). New sections are additive and keep schema 2.1: `actions_valid_from` reasons
  (W1), `algo` (W5), `todays_list` (W7). Website follow-ups from PR #11 (enum mappings such as
  ADD -> ACCUMULATE with the original in `call_text`, new reason/flag codes needing glossary
  entries, the `DATA` rule, liquidity-dropped stocks listed as AVOID, the new quality fields
  `quality_score`, `quality_pct`, `momentum_pct`, `rank_method`) are open for a website PR.
* Triage rule table and vectors TV1-TV10: engine, website. Amended 8 Dec 2026 (D14 with
  D20): TV2 = CONFIRMED red flag -> EXIT; new TV2b and TV2c = SUSPECTED or unlevelled flag ->
  triage continues with the note "SUSPECTED red flag: check before deciding; no new buys"
  (PR #8, merged).
* Backtest report contract (1.1 from Step 4): engine, auditor.
* `engine/config/costs_tax.json`: engine, plus dated copies in the auditor and tax skills.
* Newspaper facts schema (`engine/news/schema.json`, Step 2B): reader, engine, website.
* latest.json 2.1 `watchlist[].corporate_actions` = `{checked_from, checked_to,
  events[{ex_date, kind, factor}]}` (PR #8; decided 8 Dec 2026): the browser adjusts
  the entry stop-loss for a split or bonus after Sir's buy date, and otherwise shows "check
  cost basis" instead of a stop-loss signal. Step 3 publishes this field (PR #11).
* Step 2 contract C1-C4 (decided 8 Dec 2026; binding for PRs #5-#8 and Step 3):
  **C1** paper codes are exactly `FE`, `ET`, `Mint`, `BS` everywhere (`MINT` is retired; only
  the 2D adapter accepts it on input and turns it into `Mint`). **C2** paper status is one of
  `READ`, `PARTIAL`, `MISSING`, `AMBIGUOUS`, `FAILED`, `NOT_RUN`; `pages_total` may be null; a
  paper uploaded as several files is `READ` only when every file was read, otherwise `PARTIAL`
  with a note naming the unread file(s). **C3** a red-flag row has `symbol`, `type` (from
  `scoring.ADVERSE_EVENT_TYPES`), `level` (`SUSPECTED` or `CONFIRMED`) and an `evidence[]` list
  (never `sources`), each evidence item with `source_kind` (`official` or `newspaper`) and
  `source`; the same row shape is used in `red_flags.json` and latest.json 2.1 `red_flags[]`.
  A held stock with a red flag but no level (latest.json 2.0 `triage_inputs.red_flags`) is
  SUSPECTED (WATCH), never SELL. **C4** the 2B -> 2D adapter `engine/redflags/news_adapter.py`
  reads the 2B facts file (`kind` = `newspaper_facts`) and maps each `items.red_flags[]` entry
  to the 2D input (type, company, symbol, hard_event, paper, page, edition_date, summary, id);
  `type` = `other` is not a flag. 2B keeps those field paths stable and tests them.

Connectors:
* **nse-bhavcopy** (`https://mcp.nseindia.in/bhavcopy/cm/mcp`): about 5 years of end-of-day data.
* **NSE_cm-market** (`https://mcp.nseindia.in/cmmkt/mcp`): 1-3 minutes delayed.
* NSE terms for both: "for information and learning", not trading or investment advice.
* GitHub (this repo), Vercel, Google Drive (the newspaper folder; read by the 09:30 reader
  task under Sir's own login, AD15). The GitHub MCP connector returns 404 for this private repo
  until Sir re-installs the Claude GitHub app with access to it (9 Dec 2026); `git push` works.

Scheduled tasks (Claude, on Sir's existing plan; not GitHub). **One task only** (Sir's decision
9 Dec 2026, D30 amended again); W0 checks the live list matches (on the evening of 8 Dec it still
showed the 07:00 reader and the 7:45 digest; Sir deletes the retired 10:30 digest in the app):
* **India 09:30 newspaper reader + filings scan** (renamed 9 Dec 2026 from "India 09:30
  newspaper reader"; D17, D30, D31): Mon-Fri 09:30 IST, mode `claude_session`, **permanent**.
  Connectors: Google Drive and GitHub (plus Claude's own web fetch for the NSE filings RSS). It
  reads today's papers (and any magazine) from the Drive folder, runs
  `engine/news/session_mode.py` from `main` (prepare, print-rules, check, merge-parts, finalize,
  publish), publishes only facts files to branch `news-facts`; its filings sub-agent publishes
  the NSE-filing red flags to branch `filings-facts` with `engine/news/filings_mode.py`; then it
  dispatches GitHub `daily_run` mode=morning, so the morning run sees the newspaper facts and
  the filing facts of the same morning. **Full read, no time box** (W6.0): every page of every
  paper, one sub-agent per paper (FE, ET, Mint, BS, plus one per extra file); if a paper is not
  finished by 10:30 it keeps reading until complete, then dispatches. PARTIAL/FAILED only for a
  real failure (unreadable file, session limit), with the reason and one retry of that paper. A
  missing facts file shows each paper as NOT_RUN, never as "no red flags". **Quality rule
  (D31):** no compromise on quality or hard work; read everything correctly and completely; one
  item = one article (never mix two news items or two articles); every fact documented with
  paper and page/section; verified before publishing.
  Steps (in this order):
  1. **Setup:** the repo at `main`; D = today's date (IST).
  2. **Drive files:** list today's files in the Drive folder and save the listing as
     `drive_files.json` (`name`, `createdTime`; optional `"route": "text"`); download each file
     of 10 MB or less with the Drive connector's `download_file_content` into
     `/tmp/news_pdfs_<D>/`; **a file over the connector's 10 MB limit (every paper is 15-52 MB)
     is fetched with `read_file_content` instead and its plain text saved as `<exact Drive file
     name>.txt` (e.g. `BS Delhi 09-12-2026.pdf.txt`) in the same `/tmp` folder only, never in the
     repo** (text route, Sir's direction 9 Dec 2026; Sir does not split files).
  3. **Prepare:** `prepare` prints one PAPER BLOCK per paper and per extra source MAG1-MAG9 (a
     magazine over 10 MB takes the same text route).
  4. **In parallel:** (a) one **reader sub-agent per PAPER BLOCK**: `print-rules --paper CODE
     --date D`, read every chunk (on the text route: every text section, page = text section,
     rule 11), write `/tmp/news_parts_<D>/CODE.json`, `check` on the part until PASS; and (b) the
     **filings sub-agent**: web-fetch the NSE filings RSS feeds (Announcements, Financial
     Results, Corporate Actions, Board Meetings, Reason For Encumbrance, Insider Trading), window
     from 15:30 IST of the last completed session, write `/tmp/filings_in_<D>.json` (shape in
     `engine/redflags/filings.py`; an empty `items` list is valid), run `engine/news/filings_mode.py
     check --in /tmp/filings_in_<D>.json --date D` until PASS, then `publish` to branch
     `filings-facts` (rules: india-745-morning-digest skill's red-flag rules).
  5. **Verify per part (D31):** for each part a NEW sub-agent (never the one that wrote it)
     re-checks every item against the cited page/section text, fixes or deletes wrong items,
     and re-runs `check` on the part until PASS.
  6. `merge-parts`, then `check` on the merged file.
  7. `finalize` (deletes the PDFs and every `.pdf.txt`; prints the READER SUMMARY block the reply
     quotes).
  8. `publish` (facts files only, to `news-facts`).
  9. **Wait for the filings publish** (step 4b) to finish (PASS + pushed, or its failure recorded).
  10. **Dispatch** GitHub `daily_run` mode=morning.
  11. **Clean-up** (`/tmp` working files).
  12. **Reply** (READER SUMMARY + filings result).
  The Business Standard RSS part of the old digest is dropped (the reader reads the BS paper).
  The engine and branch `filings-facts` are unchanged; only the publisher changed. The code
  wording in `filings_mode.py`, `redflags/filings.py` and `decision/redfeed.py` (docstrings,
  NOTE, status text) still says "10:30 market digest"; it is updated in the next code PR.
* **India 10:30 AM market digest: RETIRED** (Sir's decision 9 Dec 2026; Sir deletes it in the
  app). Its NSE-filings job moved to the reader task's filings step (above); its Business
  Standard RSS part is dropped. Was (D30, 9 Dec 2026 earlier): interim, Mon-Fri 10:30 IST, NSE
  filings RSS + Business Standard RSS red flags, nse-bhavcopy, NSE_cm-market and GitHub only.

**Daily routine (IST, weekdays; Sir's decision 9 Dec 2026, in code after W1 and W2):**
1. After 15:30 + market_data (cron 19:00, often late; 22:00 second cron from W2): NSE MCP prices
   into branch `market-data` (previous head kept in `market-data-prev`).
2. When market_data finishes: GitHub **evening run** (`workflow_run` on market_data, not cron) -
   ranks, algo strategies, sell rules on today's close; paper-ledger orders for the next open.
   It first fetches the daily headline feeds (D32; window from the previous session's 15:30).
3. Up to ~09:10: Sir uploads FE, ET, Mint and BS PDFs (and any magazine) to the Drive folder.
4. 09:30-10:30: Claude task "India 09:30 newspaper reader + filings scan" (the only Claude
   scheduled task; the 10:30 digest is retired, 9 Dec 2026) - full read with a verify step,
   facts to `news-facts`, NSE-filing red flags to `filings-facts`, deletes the PDFs it
   downloaded, then dispatches the morning run.
5. ~10:30-10:40: GitHub **morning run** - news overlay + red flags (official + filing facts) +
   final merged list ->
   `latest.json` (schema 2.1) -> website (it first re-fetches the daily headline feeds, D32:
   headlines on Experts & Market, SUSPECTED-only headline red flags); red-flag exits only into
   the paper ledger (fill at
   the next open, never back-dated). 10:45: backup cron that exits early if a morning run
   already succeeded today.
6. From ~10:40: Sir reads "Today's list" (published during market hours: check the live price
   before ordering) and places his own orders in his broker app.
7. Saturday 09:00: weekly job - rank-exit and buy lists for Monday, expert scorecard, model
   summary. Performance vs index fund stays NOT_AVAILABLE until the official TRI files are in
   (W3.3).

## 7. Development plan (rewritten 9 Dec 2026, Sir's decision - workstreams W0-W14; Steps 1-4 kept as history)

Sir's plan (9 Dec 2026): one "Today's list" every weekday by about 10:40 IST that merges the
quant rank, the algo trading engine (manual execution) and the news engine (section 2); the
core runs free on GitHub Actions + Vercel without Claude. Do the workstreams in this order:
W0 and W1 in parallel (separate files), then W2 and W3, then W4, then W5-W8, then W9-W12.

**Process (approval rule, Sir's decision 9 Dec 2026; replaces "Sir says yes -> merge"):** one
sub-agent per branch, parallel only on separate files; Claude reviews every diff itself. Before
calling any code task done: in a FRESH clone of the branch run `python -m pytest -q` and
`python engine/run_daily.py --dry-run` (must end with the validator PASS line, schema 2.1) and
paste the exact last lines. **Merge when both pass and GitHub checks are green**, then report to
Sir in a short table (branch, head sha, what changed, tests). Ask Sir only for real choices
between options, any spending, anything irreversible, or changing a rule he decided. Every PR
updates the two master docs in the same PR (W14).

| WS | What | Done when | Status (9 Dec 2026) |
|---|---|---|---|
| W0 | Housekeeping: GitHub connector check; verify the Claude scheduled tasks (section 6; one task since 9 Dec 2026, D30); this docs update; update the daily-8am-premarket-advisor and india-745-morning-digest skills (schema 2.1, 10:30-10:40 flow) as .skill packages; answer the reference-repositories question; report the 9 and 10 Dec real runs; replacement Project Instructions text for Sir | Docs merged on green; tasks match section 6; skills delivered; both reports given | Done 9 Dec 2026 (docs PR #15, skills, reports, instructions); reader task prompt update done 9 Dec 2026 (one task "India 09:30 newspaper reader + filings scan" with the filings step and the verify step, D30/D31); open: Sir deletes the retired "India 10:30 AM market digest" task in the app |
| W1 | Amend and merge Step 4A (`step4a-ops-fixes`): keep the weekly quality-list refresh, closes on liquidity-dropped rows and model.json notes; `actions_valid_from.reason` = PRE_OPEN / MARKET_HOURS / AFTER_CLOSE (section 3.1) with validator and website; paper ledger: evening run records orders, morning run only red-flag exits, both fill at the next open | Tests for each reason and for the ledger; fresh-copy pytest + dry run pass; merged | **Done 9 Dec 2026** (749 passed) |
| W2 | Reliable scheduling: `daily_run.yml` evening run on `workflow_run` (market_data completed, success) + manual dispatch; morning run by the reader's dispatch + 10:45 IST backup cron that exits early if a morning run already succeeded today; old 07:30 morning cron removed; `market_data.yml` keeps 19:00 and adds a 22:00 IST cron that exits early if today's data is published; Actions minutes checked (full suite on PRs only, smoke subset in daily jobs if minutes are tight); failure alerts (GitHub failure e-mail + "stale data - no new buys" banner) | Workflow tests updated; one real evening and one real morning run on the new triggers; monthly minutes estimate reported | **Merged 9 Dec 2026** (798 passed); minutes estimate ~537/month scheduled (27% of the 2,000-minute GitHub Free figure, plan not verifiable from here) + ~100 per build day of CI; real-trigger proof on the first weekday after merge |
| W3 | Data fixes: (1) price gaps - 99 symbols miss 3,963 bars, re-fetch and a coverage check (gap above 5 sessions red in the log), S4 exclusions before/after; (2) survivorship - history of the 184 past Nifty 500 members into `market-data` `past_members/`, list those NSE MCP lacks; (3) benchmarks - NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI, NIFTY200 QUALITY 30 TRI from 01-Dec-2021 and NIFTY 50 price from 01-Jan-2021 from niftyindices.com into `engine/config/benchmarks/` with manifest (route 1 GitHub job, route 2 Claude in Chrome on Sir's PC, route 3 Sir downloads); (4) SIEMENS and VEDL demergers adjusted or excluded with a flag; (5) dated, sourced cash yield / risk-free rate (e.g. RBI 91-day T-bill) into `costs_tax.json`; (6) probe for a free, allowed intraday source (yes/no with evidence) | Each item merged or reported with evidence; nothing invented | W3a **merged 9 Dec 2026**: (1) gaps - cause found, not re-fetchable (see section 10 W3 notes); coverage check RED > 5 consecutive missing sessions in the last 260; buys on a no-bar fill day cancelled; (4) 10 demergers excluded ±20 sessions (no official ratio from the MCP); (5) sourced T-bill yield. W3b **merged 9 Dec 2026**: (3) benchmarks from niftyindices.com in `engine/config/benchmarks/` (NIFTY 50 TRI, NIFTY200 MOMENTUM 30 TRI, NIFTY200 QUALITY 30 TRI 2021-12-01..2026-12-08, 1,246 rows each; NIFTY 50 price 2021-01-01..2026-12-08, 1,471 rows; manifest with sha256; NIFTY 50 price matches the NSE MCP on 532 dates, 0 mismatches); (2) past members on `market-data` `past_members/` (184: OK 169, PARTIAL 15, NOT_IN_MCP 0; HDFC effectively missing - the MCP returns series W3); (6) intraday: YES - the NSE cm-market MCP answers GitHub Actions in market hours, 10-139 s behind (run 48222758178) |
| W4 | Backtest re-run on merged main with benchmarks, past members and the T+1 VWAP variant -> `backtest-log` (verdict basis run, all 54 grid runs, percentile vs zscore, member-ceiling study, regime from the real NIFTY 50 history); then the **Step 5 audit** in a fresh chat (india-backtest-auditor), shown on the Performance page as a quality score; a better default is proposed with numbers and changes the live model only after the PIT, regime-on, benchmark-complete run confirms it and Sir says yes | Report published; audit result on the Performance page | **Re-run done 9 Dec 2026** (code merged; report on `backtest-log` eefc3e4; FAIL C1-C3; no rule change proposed); Step 5 audit next (Sir, fresh chat) |
| W5 | Algo trading engine `engine/algo/` (stdlib, evening run, daily bars): strategy library (trend following, momentum/relative strength, breakout, mean reversion, pullback, volatility squeeze, volume surge, gaps, sector rotation, 52-week-low / trend-break exits) with full rules (entry, entry price, stop, exit, sizing, max positions, costs); each strategy backtested as a strategy -> `engine/config/algo_stats.json`; only a measured edge gives ACTIVE signals, others "information only"; latest.json additive section `algo`; website Today's list, Stock detail, "Algo signals" | Look-ahead, worked-example, determinism, sizing and stop tests pass; stats stored with run date | **Merged 9 Dec 2026** (7 of 17 strategies ACTIVE; Algo signals page; ledger sub-portfolios follow in W11) |
| W6 | News engine: (0) reader full read, parallel per paper, no time box, magazines as extra sources (session_mode, tests, task prompt); per-stock news layer over 5 sessions; expert and theme analysis (every expert stock and every theme mapped to NSE stocks, checked against rank, quality, momentum, algo); the 09:30 reader task's filings step publishes filing red flags to `filings-facts` (was: the 10:30 digest, retired 9 Dec 2026) | Reader tests pass; one real day read fully; facts on Today's list and Experts & Market with paper and page | W6.0 text route (Drive files over 10 MB read as plain text, paper PARTIAL, page = text section) **merged 9 Dec 2026** (PR #20; task prompt step 2 uses `read_file_content` for such files). **Merged 9 Dec 2026** (code: reader parts + magazines, stock layer, themes, filings facts; text route works for extra sources and per-paper parts; latest.json wiring in W7; reader task prompt updated 9 Dec 2026 to the single task with the filings and verify steps, section 6) W6.1 daily headline feeds (D32: ET, Mint, CNBC-TV18, Moneycontrol, BusinessLine, FT; BS/FE via Google News) built 9 Dec 2026 on branch `probe-news-feeds` (draft PR #22): `engine/news/feeds.py`, news[] headline rows, SUSPECTED-only headline red flags, branch `news-feeds`, Experts & Market "Today's headlines"; real-run proof = the first GitHub morning run after merge |
| W7 | "Today's list" (latest.json additive `todays_list`, schema stays 2.1): BUY candidates (rank in buy band + ACTIVE algo BUYs passing regime, liquidity, red-flag and gap rules), SELL/TRIM for Sir's holdings in the browser, HOLD/WATCH; confidence label per row | A hard-rule failure or a CONFIRMED red flag is never BUY; same inputs -> same list | **In progress, STOPPED by Sir 9 Dec 2026 ~11:20 IST:** unfinished work on branch `w7-todays-list` (head 5dca272, unreviewed, not merged); restart from it |
| W8 | Order tickets in the browser only (quantity, order type, limit/trigger, validity, estimated cost; GTT stop and target levels for holdings; "copy list"); nothing sent anywhere, no broker API | Ticket arithmetic tests; privacy checklist passes | Planned |
| W9 | Claude-free mode: no reader task -> Today's list from quant + algo with news and NSE-filing facts MISSING; runbook in section 5 | Fault test passes; runbook written | Planned |
| W10 | **Step 6** dress rehearsal: one real weekday (evening run -> reader -> morning run -> Today's list); reader checked against the PDFs; audits A2, A3/A4 (incl. algo sizing and stops), A5 | All audits pass or are fixed | Planned (= old Step 6) |
| W11 | **Step 7** live: register marked row by row (A9); paper ledger daily incl. algo signals; Performance page shows the paper portfolio and each ACTIVE strategy vs NIFTY 50 / Momentum 30 / Quality 30 TRI; Sir decides his own real-money amounts | A9 done | Planned (= old Step 7) |
| W12 | Skills: india-quant-engine and india-wealth-dashboard updated again after W5-W8 (and the auditor's report contract if it grows), as .skill packages | Packages delivered | Planned |
| W13 | Later, only after the cloud system is complete and Sir asks: the daily job on Sir's Windows PC; a one-page setup guide then | Sir asks | Later |
| W14 | Every PR updates the two master docs; no new top-level .md files | Every PR | Standing rule |

**History - Steps 1-4 (done).**

Done before this plan: Phase 0 (privacy purge, docs consolidation), Phase 1 data layer
(NSE MCP client, AMFI/MFapi, `build_latest.py`, `run_daily.py`, CI, daily job), PR #2 (24-month
regime, quote cross-check, D15), PR #3 (fundamentals files, D16 bank model, holidays, JSON
retry, live PR check, actions v7).

**Step 1 - Documents and skills** - **DONE 7 Dec 2026.** All 7 Dec decisions recorded here and
in RESEARCH_UPGRADE_SPEC.md; skills updated.

**Step 2 - Four parallel builds (sub-agents, separate branches and files)** - **DONE: PRs
#5-#8 merged 8 Dec 2026 with Sir's yes** (docs PR #9).

| Track | Builds | Done when |
|---|---|---|
| 2A Data | Nifty 500 list (official niftyindices CSV, dated manifest); industry map per stock (macro sector -> sector -> industry -> basic industry, is_financial with bank/NBFC/insurer type); 5 years of raw and split/bonus-adjusted prices from the NSE MCP for all members plus NIFTY 50, NIFTY 500, NIFTY200 MOMENTUM 30 and NIFTY200 QUALITY 30 (TRI where NSE publishes it), stored on branch `market-data`; incremental daily update; liquidity filter (drop the bottom 10% by 6-month average traded value). Amended 8 Dec 2026 (Sir's yes, D3): no Screener import (was: fundamentals import from Sir's Screener export); fundamentals move to Step 3 | 20 random symbol-dates match NSE closes; no false +/-50% jumps on split/bonus days; coverage report lists every gap; survivorship limit written down if past membership cannot be sourced |
| 2B Newspaper reader | Amended 8 Dec 2026 (Sir's yes, D17): the reader is the Claude 07:00 scheduled task in mode `claude_session` (was: an AI API from GitHub Actions); `engine/news/session_mode.py` gives it prepare / print-rules / check / finalize / publish. Drive pickup through the Google Drive connector (today's four PDFs, missing paper = status, not a crash; several files per paper all read, else PARTIAL, C2); every page read; strict JSON schema: market view, sector/commodity/policy/macro views (whatever the papers discuss), stock calls (action, entry, target, stop-loss, horizon, expert, firm, type), company news, red flags (ADVERSE_EVENT_TYPES + other), macro figures; own-words summaries; copy check; company -> NSE symbol resolver (exact, alias, conservative fuzzy, else unresolved); sector text -> NSE industries; PDFs deleted after the run; only facts files published to branch `news-facts` | Schema-valid output on Sir's real papers; Claude checks one full day of output against the PDFs: 9 of 10 extracted calls real, red flags not missed |
| 2C Website v4 | Today, My Portfolio (browser-only holdings, P&L, STCG/LTCG status, stop distance, sell alerts, triage D14, 0.033%/day goal monitor D7), Planner (idle cash waterfall), Rankings, Stock detail, Experts & Market (today's views + scorecard), Performance (vs Nifty 50 index fund after tax), Learn; `glossary.json` (60+ terms) and an accessible "i" popover on every number, header, badge and option; kill-switch banner; sample data clearly labelled until Step 3; data contract file for the engine | 390 px and 1440 px with no overflow; zero external requests; every `data-term` has a glossary entry; CSP on every page |
| 2D Red flags | Probe from GitHub of official sources (SEBI feeds, NSE MCP tool list, NSE RSS re-test); readers for those that work (enabled after the probe: SEBI RSS, RBI press releases RSS, IBBI public announcements; NSE RSS disabled); keyword rules with negation; SUSPECTED / CONFIRMED levels per D20 as amended 8 Dec 2026; 2B -> 2D adapter (C4); output loads through `build_latest.load_red_flags` | Probe table over 2+ runs; synthetic cases give the expected level |

**Step 3 - Integration and decision engine (one sub-agent; needs Step 2)** - **DONE: PR #10
(3A) and PR #11 (3B) merged 8 Dec 2026 with Sir's yes; first real run 9 Dec 2026 (section 1).**
What was built (details in sections 4, 10):
* 3A: fundamentals probe (4 GitHub runs): no free official source of company ratios, bank
  ratios or pledge is reachable from GitHub, so both fundamentals files stay header-only. All
  23 unresolved lender types resolved from RBI lists (4 banks from the RBI scheduled-banks page,
  confirmed by the probe; 12 NBFC and 7 other_financial rows from one read of the RBI NBFC
  registry, VERIFY by Sir). Quality half = NSE Indices quality lists (D3, AD11 amended 8 Dec
  2026): dated snapshot of 7 lists with manifest and `effective_from`.
* 3B: `engine/decision/` (universe from the store, gates, newsfeed, red flags, rules D20-D26,
  scorecard, paper ledger, latest.json 2.1), validator 2.1, run modes morning / evening /
  weekly, workflows, fault injection; `rank_method` = percentile (design choice 8 Dec 2026).
* Acceptance on `main` (8 Dec 2026): 646 tests passed then; the dry run ended with the
  validator PASS line for schema 2.1. The first real run (9 Dec 2026) wrote a 2.1 file.

Original Step 3 plan (kept as written; superseded parts noted):
* Universe from 2A replaces the 6-stock watchlist.
* Fundamentals and quality data (amended 8 Dec 2026, D3): from free official sources, chosen
  and probed in this step (result 8 Dec 2026: none reachable; quality = NSE Indices quality
  lists instead, D3 amended again). Missing fields stay
  INSUFFICIENT_DATA, never guessed. The 23 financial-sector stocks whose lender type (bank,
  NBFC, ...) 2A left unresolved get it from official regulator lists, with the source
  recorded; until then they stay INSUFFICIENT_DATA (resolved 8 Dec 2026 from RBI lists: 4 bank,
  12 nbfc, 7 other_financial; section 10 verification notes).
* Reader facts (2B, from branch `news-facts`) and red flags (2D) feed the 07:30 run;
  newspaper-only red flags get the agreed link handling (2D proposal), so that a one-paper
  SUSPECTED flag really blocks new buys.
* Rules D18-D24 (section 10): buy rules, rank-buffer exit, stop-loss, red-flag exit, trim,
  profit alert, tax-aware delay, sector cap, regime; expert scorecard priced from the next open;
  append-only paper ledger; Saturday weekly job.
* `latest.json` schema 2.1 (actions, newspaper views, scorecard, performance, tax constants)
  with the validator and the website contract; kill switch (`paused` flag in config).
* Workflows: 07:30 run reads the facts on branch `news-facts` (no secrets; was: the run called
  the reader with secrets), 23:30 run includes stop/rank checks, Saturday job.
  Done when the dry run and a real run both pass the validator.

**Step 4 - Backtest (`engine/backtest.py`, one sub-agent)** - **DONE: merged 9 Dec 2026 with
Sir's yes (`main` 6b46663); build choices B1-B8 in section 10; first report FAIL only for
missing benchmarks (section 1); re-run in W4.**
* Spec section 4 as amended: 5 years, Nifty 500 + liquidity filter, signal at T close and
  trade at T+1 open, costs and FY tax, the 3 weight variants, robustness grid (buffer 30/40/50,
  stop 15/18/20%, positions 15/20/25, weekly vs semi-annual rank check), all runs reported.
* Five pass criteria (spec section 4). Report to contract 1.1.
* **Added 8 Dec 2026 (Step 3 results):**
  * **No look-ahead in quality:** use point-in-time quality-list membership (from NSE Indices'
    semi-annual reconstitution press releases), or apply each snapshot only from its
    `effective_from` (the first snapshot is effective 2026-12-08). Today's membership must
    never be used for past dates. If no point-in-time membership can be sourced, the report
    says the quality half covers only dates from `effective_from` on.
  * **Rank method:** report `rank_method` = `percentile` and `zscore` side by side.
  * **Non-member ceiling:** with percentile ranks, 378 non-members share one tied quality
    percentile (0.38 on 8 Dec), so a non-member's best composite is about 0.69 and every top-20
    stock was a list member. The backtest must examine whether all top-20 ranks being list
    members is wanted, and report it.
  * Test the Step 3 design choices (section 10): price-gap gate, red-flag lookback, scorecard
    resolution, buys only at the weekly check.

**Steps 5, 6 and 7** (independent audit, dress rehearsal, live) are now W4, W10 and W11
(table above; 9 Dec 2026).

Not in scope: broker order execution by the tool (never), BSE, paid data. Intraday prices only
if W3.6 proves a free, allowed source (D2).

### 7.1 Handover status report (9 Dec 2026, ~11:20 IST; read this first in a new chat)

Work runs in BATCHES (Sir, 9 Dec 2026): one batch = a few workstreams, then STOP and report to Sir; start the
next batch only when Sir says so. One coding session at a time on this repo.

**Done and merged on `main` (each: fresh-clone pytest + dry run PASS schema 2.1, GitHub checks green):**

| Work | PR | Result |
|---|---|---|
| W0 housekeeping | #15 | Docs to the 9 Dec timeline and decisions; advisor + digest skills updated (.skill files given to Sir); Project Instructions text given (Sir pasted it); reference-repo answer (TradingAgents, ai-hedge-fund, FinRobot: ideas only; FINSABER: next-open rule; no code copied); 9 Dec run report given |
| W1 Step 4A | #16 | `actions_valid_from` PRE_OPEN / MARKET_HOURS / AFTER_CLOSE; evening run records paper orders, morning run only red-flag exits; weekly quality-list refresh |
| W2 scheduling | #17 | Evening run on `workflow_run` after market-data; morning by the reader's dispatch + 10:45 backup; 22:00 market-data retry; ~537 Actions min/month |
| W3a data | #18 | Price-gap cause (NSE MCP returns bond/T0 rows; not re-fetchable); coverage check; 10 demergers excluded; RBI 91-day T-bill 5.5199% (30 Sep 2026) point-in-time |
| W3b data | #19 | TRI + NIFTY 50 price files from niftyindices; 184 past members on `market-data` (169 OK, 15 PARTIAL); intraday cm-market MCP reachable from GitHub |
| W5 algo engine | #23 | 17 strategies backtested (past members, regime, costs, tax, vs NIFTY 50 TRI); 7 ACTIVE (BUY: sector_rotation, ema200_rising, donchian_55, ma_cross_20_50; EXIT: trend_break, low52_breakdown, gap_down_hold); Algo signals page |
| W6 news engine | #21 (+#20 text route, other session) | Magazines as extra sources, parallel per-paper parts, text route for Drive files > 10 MB, per-stock news layer, expert/theme analysis, filings facts |
| W4 backtest re-run | #26 | Verdict **FAIL C1-C3**: model 9.22%/yr after tax vs NIFTY 50 TRI 10.45%; 0 of 54 regime-on grid cells pass; no rule change proposed |
| Other session (Sir's) | #20, #25 | Text route; ONE Claude task "09:30 reader + filings scan" (10:30 digest retired), quality rule D31 |

**Partly done / remaining (in plan order):**
1. **W7 Today's list** - partly built on branch `w7-todays-list` (stopped; review, finish, test, merge). Includes wiring
   W6 `stock_news` / `experts_themes` into latest.json and the W9 Claude-free tests.
2. **W8 order tickets** (browser only) - not started.
3. **W9 Claude-free mode** - fault tests partly in W7 branch; runbook text for section 5 still to write.
4. **Step 5 audit** - Sir runs it in a fresh chat ("Step5 audit prompt.md", india-backtest-auditor) on the W4 report
   (`backtest-log` eefc3e4, `backtest_2026-12-08_788d78dea7_a7476fdb.json`); result shown on the Performance page.
5. **W10 dress rehearsal + audits A2, A3/A4, A5**, **W11 live** (incl. per-strategy paper sub-portfolios),
   **W12 skills** (india-quant-engine, india-wealth-dashboard, auditor contract; dashboard profile `algo` block),
   **W13** later (Sir's PC), **W14** standing rule.
6. Follow-ups: renamed-symbol history (ICICILIFE, TMPV, ETERNAL, LTM, HEGAM), HDFC (MCP series W3), INFIBEAM
   2022-03-14, TVSMOTOR adjusted series; first real proof of the W2 triggers (19:00 market-data -> evening run;
   22:00 and 10:45 gates SKIP); the 9 Dec 10:04 morning run failed only on the daily-log push (latest.json fine).

**Sir's own open items:** choose ONE session as lead; set the one-task reader prompt (from PR #25's session; the
separate v2 reader/digest prompt files from the W0 chat are superseded - do not use them) and delete the 10:30
digest task; remove unused connectors from the task; decide PR #22 (news-feed probe); run the Step 5 audit; confirm
the 12 NBFC VERIFY rows; optional: upload papers in parts under 10 MB if charts matter (else text route, PARTIAL).
Merged branches to delete in GitHub (Branches page; the session proxy cannot delete): docs-9dec, docs-amend-step2,
docs-step3, fix-main-validator-test, step2a-data, step2b-news-reader, step2c-website-v4, step2d-red-flags,
step3a-fundamentals, step3b-decision-engine, step3c-website-codes, step4a-ops-fixes, step4b-backtest, w2-scheduling,
w3a-data-fixes, w3b-benchmarks-members, w4-backtest-rerun, w5-algo-engine, w6-news-engine. Old unmerged branches
superseded by later work (delete after a glance): claude/project-thread-wigusk, docs/plan-7dec,
phase1/wp17-fundamentals-bank-model, docs-one-claude-task (PR #24 closed). Keep: data/log branches (market-data,
market-data-prev, market-data-log, news-facts, filings-facts, paper-ledger, backtest-log, daily-log, ci-log,
probe-results, redflag-probe-log, fundamentals-probe-log, samples, news-feeds) and `w7-todays-list`.

## 8. Verification and audits

Every number passes three checks: a hand-worked example, an independent recalculation, and a
reconciliation against a real figure where one exists.

| Layer | Method | Pass when |
|---|---|---|
| Worked examples | Hand or published references (Excel XIRR, Wilder RSI/ATR, tax examples) | Exact (money to Rs 0.01, rates to 1e-6) |
| Shared vectors | One JSON of inputs/outputs run by Python and JS | Same answers |
| Independent recalculation | Second implementation (e.g. the auditor skill) | Within tolerance; differences investigated, never averaged |
| Property tests | Sizing never exceeds cash; no BUY with missing data or a non-RISK_ON regime; NPV at the XIRR = 0 | 0 counter-examples |
| Reconciliation | Bhavcopy close vs NSE; MFapi vs AMFI; adjusted series vs known split dates; TRI vs NSE Indices | Differences logged, none silent |
| Look-ahead tests | Change future data; past signals must not move | 0 changed signals |
| Backtest sanity | No-trade = cash yield; buy-and-hold = TRI less costs; identical re-run hash | All pass before any number is reported |
| Cost and tax | Worked trades vs a real (redacted) contract note and rule texts | Match to the rupee |
| Pipeline | Fault injection: source down, bad file, holiday, duplicate day; `--dry-run` | Fails closed; still writes a valid latest.json |
| Website | Playwright, network log, CSP, axe | 0 JS errors, 0 foreign requests, 0 serious accessibility issues |

**Audits:**

| Audit | Gate | Pass when |
|---|---|---|
| A1 Privacy and repo baseline | done | 0 personal-data hits in the repo or its history. Done 6 Dec 2026; CI scanner still to add. |
| A2 Data and sources | W10 (Step 6) | Every source ok or disabled with a reason; 10 corporate-action spot checks |
| A3 Calculations (incl. algo sizing and stops) | W10 (Step 6) | All verification layers pass (independent agent) |
| A4 Tax, costs, regulation | W10 (Step 6) | Every rule sourced and dated; worked examples match (independent agent; Sir's CA optional) |
| A5 Web security and privacy | W10 (Step 6) | 0 foreign requests; no private data on a server |
| A6 UX and accessibility | W10 (Step 6) | WCAG 2.1 AA; Sir's routine under 5 minutes |
| A7 Model and backtest validity | W4 (Step 5) | india-backtest-auditor result + manual checks M1-M12; shown on the Performance page as a quality score Sir reads (D13 reworded 9 Dec 2026) |
| A8 Operations | first 10 live days | 10/10 scheduled runs ok or alerted; restore works |
| A9 Final acceptance | W11 (Step 7) | Every register row Verified, Live, Superseded or Blocked-with-reason |

Acceptance rule for any code task: paste the exact `pytest` summary and a dry run of
`engine/run_daily.py` (it must end with the validator PASS line; since Step 3 the line also
says `schema 2.1: ... contract OK`).

**Test inventory (9 Dec 2026): `964 passed, 1 skipped` on `main` after W4 (fresh copy; W4 added `test_backtest_w4.py`, 16 tests; W5 added `test_algo.py` (31 tests) and 10 node tests; W6 added `test_w6_news_engine.py`, 49 tests, 3 of them text route x extra sources x per-paper parts; PR #20 added text-route tests in `test_news_session_mode.py`; `test_workflows_parse.py` checks every workflow file; W3b added 31 tests in `test_benchmarks.py`, `test_past_members.py`, `test_intraday_probe.py`; W2 added `test_schedule_guard.py`, 49 tests; W3a added `test_w3a_data_fixes.py`, 14 tests); website
node tests 50/50.** Step 4 added `test_backtest.py` (sanity, look-ahead and contract tests on
SYNTHETIC fixtures) and `test_backtest_index_history.py` (membership rebuild), giving 695. W1 (Step
4A) added `test_step4a_pipeline.py` and `test_quality_lists_refresh.py` and extended the workflow,
fault and website tests (each reason incl. weekend and holiday; ledger recording and fills). History:
646 on 8 Dec 2026 after Step 3, which added 134:
* Step 3A (38): `test_fundamentals_step3a.py` (19: probe readers, human-check detection,
  build CLI, lender-type overrides against the real universe) and `test_quality_lists.py` (19:
  manifest and sha256 checks, row/ISIN/duplicate checks, staleness > 7 months, applicable
  lists, membership kept when the parent list lags).
* Step 3B (96): `test_decision_prices.py` (14: universe, adjusted vs raw series, liquidity,
  gates, 0 unresolved lender types), `test_decision_news_redflags.py` (19: facts file
  missing/late, newspaper-only flags reach the red-flag loader), `test_decision_rules.py` (24:
  D20-D26, sector cap, kill switch, fills at the next open, scorecard), `test_decision_latest21.py`
  (14: dry-run output against `contract_latest_2_1.json`; quality lists give ranks and BUYs on
  SYNTHETIC data; stale or missing lists give no BUY), `test_decision_workflows.py` (4: crons,
  no secrets, ledger written only by morning/weekly), `test_decision_faults.py` (13: one or all
  sources down, missing or corrupt facts, holiday, duplicate day, stale store, paused, broken
  ledger, late run, no store) and `test_scoring_percentile.py` (8: a member with bottom-quintile
  momentum ranks below a top-decile non-member; equal momentum -> member higher; deterministic
  ties; gates unchanged; legacy path refuses percentile).
* First real run 9 Dec 2026 (section 1); audit A8 counts from then.

## 9. Deliverables (22)

| # | Deliverable | Status |
|---|---|---|
| D-01 | Engine v1: data layer, securities master, corporate actions, scorer, regime, cost and tax, ledger, planner, triage, fund lab | Mostly built (data layer, universe, scorer, regime, cost/tax, paper ledger: Steps 2-3); planner and triage in the website; Python triage target |
| D-02 | `run_daily.py` + latest.json builder/validator | Built; schema 2.1 since Step 3 (8 Dec 2026); first real 2.1 run 9 Dec 2026 (on `main`) |
| D-03 | Portfolio backtester + walk-forward + benchmark reports | Built: `engine/backtest.py` (Step 4, merged 9 Dec 2026); benchmarks missing until W3.3, re-run W4; algo strategy backtests W5 |
| D-04 | Website v4 | Built (Step 2C, merged 8 Dec 2026); SAMPLE sections until the engine publishes them |
| D-05 | GitHub Actions: CI + daily job + alerts | CI, market data, daily (morning/evening) and Saturday weekly jobs built; new triggers and alerts in W2 |
| D-06 | Test suites (unit, vectors, property, reconciliation, look-ahead, e2e) | `695 passed, 1 skipped` incl. fault injection, contract and backtest checks (9 Dec 2026) |
| D-07 | Canonical store with raw and adjusted series | Built: 5-year raw + adjusted store on branch `market-data` (Step 2A); the v0.4 SQLite store is not used by the daily job |
| D-08 | Public-safe latest.json + history | Target |
| D-09 | Private-file templates (holdings.csv, user_profile.json), synthetic | In the dashboard skill |
| D-10 | README + status | Done (README + this file) |
| D-11 | Architecture decision records | Section 3 |
| D-12 | Requirements register with status/evidence | CSV exists; status columns target |
| D-13 | Model card | Spec section 3; finalised after backtest |
| D-14 | Data source register | Spec section 2 |
| D-15 | Tax and cost table, dated | `engine/config/costs_tax.json` |
| D-16 | Runbook | Target (W9, section 5) |
| D-17 | Sir's 5-minute morning guide | Section 6 routine (9 Dec 2026 timeline); full guide target |
| D-18 | Test case list | Kept in section 8 (no new .md file) |
| D-19 | Audit reports A1-A9 | A1 done |
| D-20 | Paper ledger + expert scorecard | Built (Step 3, 8 Dec 2026); first real run 9 Dec 2026; evening-run recording in W1 |
| D-21 | Claude skills in step with the code | 6 skills, current |
| D-22 | Project Instructions updated | Claude gives replacement text in W0 (9 Dec 2026); Sir pastes it |

## 10. Decisions

**Closed:**
* D1: core first.
* D4: Vercel with SSO, no private data on it.
* D5: personal data removed.
* D9: AI Studio dropped.
* D14: triage triggers on a loss above 15% OR above Rs 3 lakh (kept for Sir's holdings,
  alongside the sell rules D22). Amended 8 Dec 2026 (Sir's yes), aligned with amended D20: in
  underwater triage only a CONFIRMED red flag gives EXIT. A SUSPECTED or unlevelled flag does
  not end triage; it adds the note "SUSPECTED red flag: check before deciding; no new buys".
  Was: any red flag gave EXIT (spec section 6, step 1).
* R16: old 50/25/25 formula superseded.
* Model, data and schedule: AD10-AD17.
* D15 (7 Dec 2026): split/bonus adjustment is automatic (NSE's adjustmentFactor) for the daily
  `latest.json`, and human-reviewed for backtest history (section 5). Accepted risk: a wrong NSE
  factor distorts one stock's score for a day; the bulk-quote cross-check catches most such cases.
* D16 (7 Dec 2026, accepted with PR #3): bank/NBFC model (details below). **Superseded 8 Dec
  2026 (Sir's yes):** inactive under the quality-lists model; lenders and insurers are scored
  like every other stock. The lender block stays in code behind `financials_model` (legacy
  `quality_source` = `fundamentals` only) for a future free source.

**Decisions of 7 Dec 2026 (Sir explained his plan; Claude took the design decisions from it,
the documents and research rounds 1-3):**

| ID | Decision |
|---|---|
| D2 (amended 9 Dec 2026, Sir's decision) | End-of-day data for the engine and the algo strategies. Intraday or live prices only if W3.6 proves a free, allowed source (no paid feed). Sir places orders during market hours from the ~10:40 list (live prices are his check). Was: no intraday feed. |
| D3 (amended 8 Dec 2026, Sir's yes; amended again 8 Dec 2026, Sir's yes) | Fundamentals: **Screener is dropped** (its export is paid; Sir will not pay). **Step 3A probe result (4 GitHub runs, 8 Dec 2026): no free official source of company ratios (ROE, ROCE, D/E, OCF/PAT, PE), bank ratios (ROA, NPA, CRAR, P/B) or promoter pledge is reachable from GitHub** (RBI SCB PDF and NBFC XLSX give a human-check page; nsearchives times out; MCA 403; the NSE MCP gives prices and index-level PE only). So both fundamentals files stay header-only (legacy path) and nothing is guessed. **Quality = the NSE Indices quality lists** (amended 8 Dec 2026, Sir's yes): Nifty500 Quality 50, NIFTY200 Quality 30, Nifty Midcap150 Quality 50 and Nifty Smallcap250 Quality 50, with their parent lists Nifty 200, Midcap 150 and Smallcap 250, read from niftyindices.com. They are stored as a dated snapshot of exact bytes (`engine/config/quality_lists/2026-12-08/`) with `manifest.json` (sha256, rows, retrieval time, GitHub run id 47993552449, `effective_from` 2026-12-08). Was (first amendment): free official sources chosen and probed in Step 3; before that: a quarterly Screener export by Sir. |
| D6 | Broker transaction exports are optional; holdings CSV in the browser is enough to start. |
| D7 | 0.033%/day goal: the Portfolio page shows a per-holding after-cost check and the annual hurdle, both simple and compound (section 11). A monitor, never a promise. |
| D8 (amended 8 Dec 2026, Sir's yes; amended 9 Dec 2026, Sir's decision) | Newspapers: Sir uploads FE, ET, Mint and BS PDFs (and any magazine, an extra source read the same way, W6) to the Drive folder "Telegram Financial Newspapers" by about 09:10 IST on weekdays; the 09:30 Claude newspaper reader task (D17) reads every page; facts only are kept, on branch `news-facts` (AD7). Was: upload before 07:00 for the 07:00 reader (8 Dec); before 07:30 for a reader on GitHub (7 Dec). |
| D10 | ChatGPT-era requirements (V012-V019, V079-V080, V081-V083) marked superseded, wording kept. |
| D11 | Sir fills his private profile once, in the browser only (planner inputs). |
| D12 (pledge part amended 8 Dec 2026, Sir's yes) | Universe: Nifty 500 minus the bottom 10% by 6-month average traded value (NSE Momentum 30 screen). The 6-stock watchlist (RELIANCE, TCS, INFY, HDFCBANK, ITC, SBIN) is retired; it came from old statements. **Pledge (amended 8 Dec 2026, Sir's yes):** a known promoter pledge is no longer a required input or gate (no free official pledge source reaches GitHub, D3). A reported pledge creation or increase is the red flag `pledge_increase` (D20: SUSPECTED blocks buys). A pledge number that is supplied and above `max_pledge_pct` (0%, Sir's rule) still gives AVOID. |
| D13 (reworded 9 Dec 2026, Sir's decision) | **Sir decides his own real-money amounts.** The backtest verdict (W4), the independent Step 5 audit (india-backtest-auditor, W4) and the dress rehearsal (W10) are a **quality score Sir reads**, shown on the Performance page, **not a lock on his own decisions**. The staged plan (start with 25% of the amount he assigns, the rest in a Nifty 50 index fund, add 25% a quarter while live results stay inside the backtest range) stays the planner's suggestion. "No order execution by the tool, ever" stays (AD8). Was (7 Dec 2026): real money only after backtest PASS + auditor CONFIRMED + one clean live rehearsal, staged as above; before that "8-12 weeks paper, then 5%". |
| D17 (amended 8 Dec 2026, Sir's yes; amended 9 Dec 2026, Sir's decision) | Newspaper reader = a Claude scheduled task on Sir's existing plan, "India 09:30 newspaper reader" (renamed "India 09:30 newspaper reader + filings scan" 9 Dec 2026, D30: it also publishes the NSE-filing facts; verify step D31), weekdays 09:30 IST (was 07:00), mode `claude_session`, **permanent** (AD14); full read of every page, papers in parallel, no time box, PARTIAL/FAILED only for a real failure (W6.0); it dispatches the morning run. `engine/news/session_mode.py` enforces the schema, copy check, resolver and PDF deletion and publishes only facts files to branch `news-facts`. No AI API key, no paid API; no model names or cost figures in the documents. Was: an AI API from GitHub Actions. |
| D18 | Expert stock calls: shown from day 1 with source, date and own-words summary; each is tracked in the scorecard from the next open (default expiry 30 trading days). A source may move a stock's rank by at most +/-5 places, only for stocks already ranked 1-60, and only after it has 30 or more resolved calls, positive average excess return vs Nifty 500 after 0.22% costs, and a shrunk hit rate (Beta(10,10) prior) above 50%. |
| D19 | Market, sector, commodity, policy and macro views from the newspapers: mapped to NSE industries and shown as reasons and context; they never create a BUY on their own (themes tracked in the scorecard, expiry 60 trading days). |
| D20 (amended 8 Dec 2026, Sir's yes) | Red flags: official sources + newspapers. Official sources enabled after the Step 2D probe: SEBI RSS, RBI press releases RSS, IBBI public announcements; NSE RSS disabled (blocked from GitHub). **CONFIRMED -> sell at the next open** = (a) an official item that is a hard or strong action (e.g. debarment, interim order, fraud finding, insolvency admission or filing, auditor resignation, default or downgrade below investment grade), or (b) two different papers reporting the same event type for the same symbol, or (c) one paper reporting a hard event. **SUSPECTED -> blocks new buys only, never forces a sale** = one paper; a small official action (settlement order, monetary penalty, adjudication/penalty order, show-cause notice, compounding, an order against a person "in the matter of" a company) unless a strong cue is present; an unverified report (e.g. the exchange seeks clarification). Lookback 30 days (design choice, tested in Steps 4 and 6). Note: RBI penalties on large banks may block buys of those banks; measure how often in Step 6. Was: every official item = CONFIRMED. **Pledge (amended 8 Dec 2026, Sir's yes):** a pledge creation or increase reported by an official source or a paper is the `pledge_increase` red flag and follows these levels (SUSPECTED blocks buys; CONFIRMED sells at the next open); "known pledge" is no longer a gate (D12). **Amended 9 Dec 2026 (W6):** NSE exchange filings reach the engine as facts from branch `filings-facts` (published by the 09:30 reader task's filings step; `red_flags_nse_filings_facts` in pipeline_status, MISSING when absent); a filing is CONFIRMED only for a hard event or a strong-action cue, else SUSPECTED (blocks new buys only); a negated filing is ignored. Design choice W6-E1 (9 Dec 2026): a magazine Sir uploads counts as one more publication, exactly like a paper. |
| D21 | Portfolio: 20 positions, equal weight 5% at cost, at most 25% in one NSE sector. |
| D22 | Sells: (a) rank worse than 40 at the weekly check (Saturday list, Monday open); (b) stop-loss: close 18% or more below entry, or 20% or more below the highest close since entry -> next open; (c) confirmed red flag -> next open; (d) trim back to 5% when a holding grows above 10% of the portfolio; (e) profit alert shown on the holding (no forced sale); (f) tax-aware delay: a rank exit for a stock ranked 41-50 within 30 days of its 12-month mark waits for LTCG; never for (b) or (c). |
| D23 | No fixed take-profit target (no evidence for momentum portfolios; research rounds 1-3). |
| D24 | Signals at the close; execution and all expert-call pricing at the next open (FINSABER). |
| D25 | Benchmarks: Nifty 50 TRI (main), NIFTY200 Momentum 30 and Quality 30 TRI (pass criterion 2); the Performance page compares with a Nifty 50 index fund after costs and tax, and says so when the index fund is better. |
| D26 | Alerts: GitHub's failure e-mail plus a "stale data - no new buys" banner; kill switch = `paused` flag in config (site shows "paused: hold, no new buys"). |
| D27 (amended 9 Dec 2026) | Builder: AD16 (merge on green, then report; Sir asked only for real choices, spending, irreversible actions or changes to his rules). |
| D28 | BSE not used, for trading or data: NSE only (confirmed 9 Dec 2026). |
| D29 | Website v4 pages and "i" help as in Step 2C; holdings read with FileReader only (an opt-in save button only if Sir asks). |
| D30 (amended 8 Dec 2026, Sir's yes; amended 9 Dec 2026, Sir's decision) | The Claude digest is now "India 10:30 AM market digest" (weekdays 10:30 IST; was 07:45): interim, no personal watchlist, connectors nse-bhavcopy, NSE_cm-market and GitHub only. Once W6 makes it publish its NSE-filing red flags as facts (branch `filings-facts`), it stays on after Step 7 (W11) as an optional Claude layer; the engine runs without it. The 09:30 newspaper reader task (D17) is separate and permanent. Was: the 07:45 digest switched off at Step 7. **Amended 9 Dec 2026 again, Sir's decision: ONE Claude scheduled task only.** "India 09:30 newspaper reader" is renamed **"India 09:30 newspaper reader + filings scan"** and now also does the NSE-filings red-flag job that W6 gave the 10:30 digest: a filings sub-agent, started in parallel with the paper readers, web-fetches the NSE filings RSS feeds (Announcements, Financial Results, Corporate Actions, Board Meetings, Reason For Encumbrance, Insider Trading; window from 15:30 IST of the last completed session), writes `/tmp/filings_in_<D>.json`, runs `engine/news/filings_mode.py check` then `publish` to branch `filings-facts` **before** the task dispatches the morning run (so the engine sees the filing facts the same morning). The "India 10:30 AM market digest" task is **RETIRED** (Sir deletes it in the app). The Business Standard RSS part of the old digest is dropped (the reader reads the BS paper). The engine and branch `filings-facts` are unchanged; only the publisher is now the reader task (the code wording in `filings_mode.py` and its NOTE text, "published by the Claude 10:30 market digest", is updated in the next code PR). |
| D31 (9 Dec 2026, Sir's decision; standing, every task) | **Quality rule:** no compromise on quality or hard work; read everything correctly and completely; **one item = one article** - never mix up two news items or two articles; document every fact with its paper and page/section; verify before publishing. In the reader task: an independent **VERIFY** step - for each part a NEW sub-agent (not the writer) re-checks every item against the cited page/section text, fixes or deletes it, and re-runs the part `check` before `merge-parts` (section 6). |
| D32 (9 Dec 2026, Sir's instruction) | Daily headline feeds via the GitHub runner; sources proven by probe (run 48233071849, 9 Dec 2026; `engine/config/news_feeds.json`: ET, Mint, CNBC-TV18, Moneycontrol, BusinessLine, FT direct); BS and FE via Google News site search only (their own RSS returns HTTP 403 to GitHub); headlines are SUSPECTED-only red flags (no new buys, check before deciding; never CONFIRMED, never a hard event; same event words and negation as `engine/redflags/rules.py`; lookback 7 days, `headline_redflag_lookback_days`); titles + links only, no article text. Window: 15:30 IST of the previous NSE session until the run. Symbol only when exactly one Nifty 500 company is named and it is not ambiguous; else null. Fetched by daily_run morning and evening before the engine; archived on the no-deploy branch `news-feeds`; a failed fetch shows `news_feeds` MISSING and never fails the run. The newspaper reader (D17) stays the source of facts and stock calls. |

**Sir's decisions of 8 Dec 2026 (after the Claude Code reviews of draft PRs #5-#8):**
D3, D8, D14, D17, D20 and D30 above and AD7, AD10, AD13, AD14 and AD15 (section 3.2) are
amended as marked. Also decided that day:
* No paid API, no paid data tool and no more spending; no AI API key; no service account.
* Vercel Root Directory = `website` (Sir confirmed 8 Dec 2026).
* The service-account key file committed to `main` on 7 Dec 2026 was deleted (commit
  `899585c`); it stays in git history and the key itself is Sir's accepted risk (section 13).
* The shared Step 2 contract C1-C4 (section 6).

**Sir's decisions of 8 Dec 2026, Step 3 (after the fundamentals probe; amended 8 Dec 2026,
Sir's yes):** D3 (quality = NSE Indices quality lists), AD11 (quality half = quality-list
score; pledge not a required input), D12 and D20 (pledge rule), D16 (lender block
superseded, kept behind `financials_model` for a future free source), as marked above.

**Step 3 design choices (design choice 8 Dec 2026, backtest tests it).** Taken by the lead and
the Step 3 sub-agents from the decisions above; each is a `model.json` key or code rule that
Steps 4 and 6 test:

| # | Design choice |
|---|---|
| S1 | **Rank method** `rank_method` = `percentile` (AD11): composite = 0.5 x quality_pct + 0.5 x momentum_pct, ties by momentum_pct then symbol; `zscore` kept for comparison. The legacy fundamentals path stays z-score only. |
| S2 | **Quality score** = lists the stock belongs to / applicable lists (0 to 1). Applicable: Nifty500 Quality 50 for every stock, plus the quality list of each parent list (Nifty 200, Midcap 150, Smallcap 250) that holds it. **Membership counts even when the parent list lags:** a stock in a quality list keeps its credit when its current parent list (reconstituted at another time) no longer holds it (6 stocks on 8 Dec: KPITTECH, TATAELXSI, BSE, HONAUT, POLYCAB, POWERINDIA). Quality-list members outside the Nifty 500 are ignored. |
| S3 | **Quality lists stale after 7 months** (`max_age_months` 7), or a list missing, failing its checks (header, ISIN, duplicates, rows +/-2) or not matching its manifest sha256 -> every stock INSUFFICIENT_DATA (`QUALITY_LISTS_STALE` / `QUALITY_LISTS_MISSING`), `pipeline_status.quality_lists` set, **no new buys**. The lists are reconstituted in June and December: refresh the snapshot after each reconstitution (next: December 2026). |
| S4 | **Price-gap gate:** more than 5 sessions without a bar in the last 253 store sessions (`max_price_gap_sessions_12m` 5) -> INSUFFICIENT_DATA `PRICE_GAPS_IN_LOOKBACK`. |
| S5 | **Buys only at the weekly check** (D21, AD11): a slot freed by a daily stop-loss or red-flag sell is refilled at the next weekly check. The weekly check is the week's last session close; orders execute at the next open. |
| S6 | **Kill switch "hold"** (D26): `paused` = true -> no BUY, no new ledger order; SELL and TRIM are shown as WATCH with `blocked_by` PAUSED. Fills of earlier orders are still recorded. |
| S7 | **Red-flag check incomplete -> no new buys:** when every official source (SEBI, RBI, IBBI) failed AND no paper was read that day (`RED_FLAG_CHECK_INCOMPLETE`). |
| S8 | **Scorecard resolution** (D18): priced from the open of the first NSE session on or after the edition date; resolved at the first close at or beyond the stated target or stop, else at the close of the 30th session (entry day = 1). Benchmark = Nifty 500 **price** index (no TRI; dividends ignored, VERIFY in Step 6). BUY/ACCUMULATE/ADD = +1; SELL/REDUCE/BOOK_PROFIT/AVOID = -1; HOLD/OTHER shown, not scored. A repeat call while one is open counts once. |
| S9 | **Paper ledger:** the MODEL portfolio only (never Sir's holdings), append-only and hash-chained `ledger.jsonl` on branch `paper-ledger`; an edited or deleted line gives `LEDGER_INVALID`, no actions, no new buys. Notional start Rs 10 lakh (a model parameter; results in %), fractional paper positions, costs from `costs_tax.trade_cost`, sells before buys at the next open, never after the data date, never back-dated (an order recorded after the 09:15 open of its execution day is dropped). Written by the morning and weekly runs only. **Amended 9 Dec 2026 (Sir's decision, built in W1):** buys, sells and trims are recorded by the evening run; the morning run records only red-flag exits; both fill at the next open after recording (D24), never back-dated. Built in W1: fill open = max(planned next open, next open after `recorded_ist`); each order stores `recorded_ist` and `recorded_by`; order id = signal date : side : symbol, so a morning red-flag SELL already recorded by the evening run is not recorded twice and re-runs append nothing. Known, accepted: a BUY recorded in the evening is not cancelled by a CONFIRMED red flag that appears the next morning (the 09:15 fill has already happened; the next evening run records the SELL), matching what Sir could do in real life. |
| S10 | **Jobs and crons** (GitHub cron is UTC): 07:30 IST Mon-Fri morning (`0 2 * * 1-5`), 23:30 IST Mon-Fri evening (`0 18 * * 1-5`, persists nothing), **Saturday 09:00 IST weekly** (`30 3 * * 6`), 19:00 IST weekdays market data (`30 13 * * 1-5`), 07:00 IST weekdays Claude newspaper reader (Claude scheduled task, not GitHub). **Amended 9 Dec 2026 (Sir's decision, built in W2):** evening run on `workflow_run` after market_data (not cron); morning run dispatched by the 09:30 reader, with a 10:45 IST backup cron that exits early if a morning run already succeeded; the 07:30 morning cron is removed; market_data keeps 19:00 and adds a 22:00 IST cron that exits early if today's data is published; Saturday weekly unchanged (section 6). |
| S11 | **Branches:** new data/log branches `paper-ledger` and `fundamentals-probe-log` are no-deploy (section 12.3). |
| S12 | Smaller rules from PR #11: market outlook = POSITIVE only if all views are bullish, NEGATIVE only if all bearish, CAUTIOUS when both or MIXED, else NEUTRAL; sector cap at cost = 5 positions x 5%; D22e profit alert has no threshold in the decisions, so nothing is emitted; no price store -> exit 3 and the old file is kept (a valid "empty" file would have to invent a `data_asof`); a `DEMERGER_UNADJUSTED_REVIEW` flag blocks a BUY. |

**Sir's decisions of 9 Dec 2026** (master prompt of 9 Dec 2026, rev. b; marked "Sir's decision
9 Dec 2026" where they change an entry above):
* **Vision (final):** one "Today's list" every weekday by about 10:40 IST that merges (A) the
  **algo trading engine** - real, traditional algorithmic trading strategies with exact entry,
  stop-loss, target or trailing exit, position size and holding rules, backtested with costs;
  the only difference from normal algo trading is that the tool never places the order, Sir
  does - and (B) the **news engine** (his four papers, magazines in the same Drive folder,
  official red flags). The quant rank model (50% NSE quality lists + 50% momentum, percentile
  ranks) stays the core ranking and is one input (section 2, W5-W8).
* **No order execution by the tool, ever** (kept, AD8); never ask for broker logins or API keys
  for orders.
* **Every recommendation is traceable:** source, date, number, rule.
* **The core runs free without Claude** on GitHub Actions + Vercel; if Claude stops, the quant +
  algo list still appears and news is marked MISSING (W9). Running the job on Sir's own PC
  comes later, only after the cloud system is complete (W13).
* **No paid API, no paid data, no new spending; no Firecrawl again** (it was used once, 8 Dec
  2026).
* **Magazines** Sir adds to the same Drive folder are extra sources, read like the papers (W6).
* **New daily timeline** (section 3.1, section 6): evening run after market data; reader 09:30
  with full read; Today's list ~10:30-10:40 during market hours; `actions_valid_from` reasons
  PRE_OPEN / MARKET_HOURS / AFTER_CLOSE; ledger orders in the evening run; T+1 VWAP backtest
  variant.
* **D13 reworded** (audit = quality score Sir reads, not a lock); **approval rule** (AD16: merge
  on green, then report; ask only for real choices, spending, irreversible actions or changes
  to his decided rules).
* Stop repeating risk warnings: a risk is said once, only when it is new and specific.
* **Text route for newspapers over 10 MB** (9 Dec 2026, Sir's direction): the Google Drive
  connector refuses downloads over 10 MB and every paper is 15-52 MB; Sir does not split files.
  The reader fetches such a file's plain text with `read_file_content` (no page markers, no
  images; about 280k characters for a 16-page paper) and saves it as `<exact Drive file
  name>.txt` under `/tmp` only. `session_mode.py prepare` identifies it like its PDF (name, date,
  upload time of the PDF name), splits it at line boundaries into text sections of about
  `session.text_section_chars` (12000) characters numbered like pages (unit `text_section`;
  PDF pages `pdf_page`); if the PDF is also there the PDF is read and the text ignored; an empty
  or unreadable text file is a FAILED part. **Text route when a Drive PDF is over the
  connector's 10 MB limit; paper = PARTIAL; page = text section** (never READ: note "text route
  (Drive file over 10 MB): page = text section, not printed page; pictures/charts not read").
  `finalize` deletes every `.pdf.txt`, and `publish` refuses any `.txt`. Manifest
  `news-session-manifest-1.2`.
* **One Claude scheduled task** (D30 amended again): "India 09:30 newspaper reader + filings
  scan" also publishes the NSE-filing red flags to `filings-facts` before it dispatches the
  morning run; the 10:30 market digest is retired; its Business Standard RSS part is dropped.
* **Quality rule** (D31, standing): one item = one article, every fact with paper and
  page/section, an independent verify sub-agent per part before `merge-parts`.

**Step 4 design choices (design choice 9 Dec 2026, Step 4).** Taken by the Step 4 build from
the decisions above; in `engine/backtest.py` and `engine/config/backtest.json`, each reported in
the backtest flags where it matters:

| # | Design choice |
|---|---|
| B1 | A quality list counts only from its launch date: before launch it is not applicable to any stock (point-in-time membership rebuilt by `engine/index_history.py`; a "today's lists applied to the past" run is labelled LOOK_AHEAD_BIASED and is never the verdict basis). |
| B2 | Grid sizing: positions N -> buy the top N at weight 1/N; sector cap floor(0.25 x N) positions; trim above 10% back to 1/N; hold_rank H -> tax-aware delay band [H+1, H+10]. |
| B3 | Semi-annual rank check (test variant) = the last weekly check of March and September. |
| B4 | Cash yield and risk-free rate are 0 until a dated, sourced value exists (flags `CASH_YIELD_ZERO`, `RISK_FREE_RATE_ASSUMPTION`). **Amended 9 Dec 2026 (W3.5):** point-in-time from `costs_tax.json` `risk_free_and_cash_yield` (first entry: RBI 91-day T-bill cut-off YTM 5.5199%, press release 2026-2027/1218 of 30 Sep 2026, https://www.rbi.org.in/SCRIPTs/BS_PressReleaseDisplay.aspx?prid=63696); idle cash earns it per calendar day from its effective date; Sharpe uses its window average; 0 before the first entry (flags `CASH_YIELD_ZERO_BEFORE:<date>`, `RISK_FREE_RATE_ZERO_BEFORE:<date>`). Earlier auctions are added as new dated entries, never back-filled from a later rate. |
| B5 | Ranks 201-500 are charged the rank 101-200 slippage rate, as in the live engine (flag `SLIPPAGE_BUCKET_201_500_USES_101_200`). |
| B6 | The last, partial financial year's tax is accrued at the end date. |
| B7 | FY tax is paid from portfolio cash even if cash goes negative; each case is reported (`TAX_EXCEEDED_CASH`). |
| B8 | Fixed verdict basis: post-tax `default_50q_50m`, point-in-time quality, percentile ranks, weekly check, regime gate on, `model.json` sell rules. Every other grid run is reported, never chosen after the fact; without benchmarks the verdict fails closed (`BENCHMARKS_MISSING`). |

**W4 results and choices (9 Dec 2026, report `backtest_2026-12-08_788d78dea7_a7476fdb.json`):** window
2022-12-16..2026-12-08 (3.98 years), PIT quality, percentile, weekly, regime on from the real NIFTY 50 price history
(niftyindices, from 2021-01-01), past members included, T-bill cash yield point-in-time, T+1 open (VWAP variant
reported beside it). Verdict FAIL [C1, C2, C3] as above; in-sample 11.61%, last 12 months 2.37%. Changes vs the Step 4
report (69ccd3f, -0.29%): real regime history +10.77 pts (before, the regime was unknown until ~July 2025), past members
-1.78 pts (survivorship bias worth 1.78 pts; member-days without prices 17.18% -> 2.32%), cash yield +0.06 pt.
Percentile beats zscore in all three weight variants (9.22 vs 6.86, 8.02 vs 6.59, 7.82 vs 7.51); the member ceiling
(99.2% of holdings are quality-list members) is kept - the variants that admit non-members did worse (non-member
neutral 8.69%, zscore 6.86%, momentum only 6.74%); using today's lists for past dates would add 6.78 pts of pure
look-ahead. Semi-annual beats weekly in every cell only with the regime off (diagnostic); with the regime on it wins 11
of 27 cells at the open, so the rule for changing the live model is not met: **no change proposed, live model
unchanged.** Design choice 9 Dec 2026 (W4): 176 of 184 past members have no official industry in the committed lists,
so they share one `UNCLASSIFIED_PAST_MEMBER` bucket under the normal sector cap (flagged in the report). Follow-ups:
old-symbol history for renamed stocks (ICICILIFE, TMPV, ETERNAL, LTM, HEGAM; 10,735 member-days unpriced), HDFC
(MCP series W3), INFIBEAM -52% open on 2022-03-14 (likely unadjusted bonus, before the window), TVSMOTOR (no adjusted
series).

**W5 design choices (9 Dec 2026, "design choice 9 Dec 2026, W5", `engine/config/algo.json`):** (1) a BUY strategy is
ACTIVE only if, on next-open fills after costs over the whole window: expectancy per trade > 0, profit factor >= 1.2,
>= 60 closed trades, max drawdown no worse than -35% (post-tax curve) and last-12-months net return > 0; an EXIT
strategy is ACTIVE only if over >= 60 events the 20-session return after the signal is below the eligible universe's
on the same dates, over the window and in the last 12 months; else INFORMATION_ONLY; thresholds are never tuned to a
result. (2) Stops, targets and trailing exits are checked on the close and filled at the next open (or VWAP): daily
bars cannot show intraday touches. (3) A buy is cancelled when the fill day has no EQ bar or the fill is at/below the
stop; demerger windows block buys and force exits (W3a). (4) Weekly/monthly checks run on the first session of a new
week/month. (5) Same liquidity and price-gap screen as the rank model; a demerger-review flag blocks an algo BUY. (6)
Hard rules as the rank model: no actionable BUY when the regime is not RISK_ON, `paused`, `freshness.no_new_buys` or
any red flag (SUSPECTED or CONFIRMED) - `blocked_by` says why. (7) latest.json carries no quantity: the browser computes
floor(capital x risk% / risk per share) from the private profile block `algo.capital_inr`. First real stats (window
2022-12-22..2026-12-08, stats_hash d46f0100, with past members, regime gate, cash yield, NIFTY 50 TRI 10.71%/yr): 7 of
17 ACTIVE - BUY: ma_cross_20_50, ema200_rising, donchian_55, sector_rotation; EXIT: low52_breakdown, trend_break,
gap_down_hold. Follow-ups: per-strategy paper-ledger sub-portfolios (W11); relative strength uses the eligible-stock
median until the store's Nifty 500 index has 252 sessions.

**W3b data notes (9 Dec 2026):** benchmark endpoints are the site's own `POST /BackPage/getTotalReturnIndexString`
and `/BackPage/getHistoricaldatatabletoString` (request shape from its `IISLComponet.js`; every URL tried in
`engine/config/benchmarks/probe_log.json`); jobs `benchmarks_probe.yml`, `past_members.yml`, `intraday_probe.yml`
run on manual dispatch only; benchmarks_probe commits only when run on branch `w3b-benchmarks-members` (a refresh before W11 = dispatch it on that branch -> reviewed PR).
niftyindices lists 7 special weekend sessions (2023-11-12, 2024-01-20, 2024-03-02, 2024-05-18, 2025-02-01,
2026-02-01, 2026-11-08) that the NSE MCP has no bars for; the MCP index history also lacks NIFTY 50 bars for
2024-12-03..06. past_members shares the market-data concurrency group (never runs at the same time as the store
job). PARTIAL past members: series collisions (ABFRL, BASF, ERIS, JUBLPHARMA, SAFARI, SHILPAMED, SUNDRMFAST), large
gaps (HDFC, PEL, RELINFRA), history starting after the member span (EPIGRAL, JSWDULUX, KENNAMET, KIRLFER: renamed
or relisted symbols, VERIFY), NIITLTD.

**W3a data notes (9 Dec 2026, `engine/config/price_gaps_2026-12-09.json`):** the NSE MCP keeps ONE row per
symbol per date; on some dates that row is a bond/NCD series (ND, N7, NB, N3 ...) or a T0 (same-day
settlement) row instead of EQ, so the store (EQ only) misses that date. Store target 2026-12-08: 106
symbols miss 5,313 sessions = 5,236 series collisions + 77 with no row at all (FORCEMOT 74, SHRIPISTON 3);
16 symbols also have 2,677 non-EQ rows before their first EQ date (their "late start" may be cut history;
listing dates VERIFY). Every MCP tool tried (get_stock_history, get_ltp_by_date, symbol variants,
nse_lookup_symbol, get_52_week_high_low, compare_stocks, get_price_performance) reads the same cache, so
nothing can be re-fetched from GitHub; route: NSE archive bhavcopies from Sir's PC later (W13 or Chrome).
The S4 gap gate excludes 2 live-ranked stocks (IDEA, M&MFIN), unchanged. The backtest values a held stock
at its last close across a gap (flag `POSITIONS_VALUED_AT_LAST_CLOSE_ACROSS_GAP:n`) and cancels a buy whose
fill day has no EQ bar. Demergers (AARTIIND, BEML, HINDUNILVR, ITC, NMDC, RELIANCE, SCI, SIEMENS, STLTECH,
VEDL): `get_corporate_actions` gives factor 1.0 and no ratio, so each is excluded from 20 sessions before to
20 after its ex-date (`backtest.json demerger_window`; not ranked or bought; a holding exits at the window's
first open, exit reason `demerger_window_exit`; flag `DEMERGER_WINDOW_EXCLUDED:n`).

Also recorded 8 Dec 2026:
* `latest.json` schema 2.1 is written by the engine (`engine/decision/latest21.py`) and gated by
  `validate_latest_json.py --require 2.1`. The 2.0 builder `build_latest.build` is legacy;
  `engine/config/watchlist.csv` is retired.
* Vercel: Ignored Build Step = only `main` (set in the Vercel project settings, 8 Dec 2026),
  and `website/vercel.json` enables deployments for `main` only.
* The Firecrawl connector was used **once** (8 Dec 2026) to read the RBI NBFC registry XLSX,
  which GitHub cannot reach (human-check page). The 12 nbfc rows (and the 7 other_financial
  rows that rest on the same read) are marked `reviewed_by` "VERIFY: Sir to confirm in the RBI
  NBFC XLSX in a browser". Firecrawl is not used again (it may consume credits; no recurring
  use is built).

**Still open:** none that blocks the build. Items marked VERIFY in the notes below stay
assumptions until checked.

**D16 details (accepted 7 Dec 2026; superseded 8 Dec 2026, Sir's yes: inactive under the
quality-lists model, kept for a future free source; text kept as history):**
  * Why: ROCE and Debt/Equity mean nothing for a lender (borrowing is its raw material), so
    HDFCBANK and SBIN used to be parked as SECTOR_MODEL_MISSING.
  * What: lenders (`is_financial=yes`) get their own quality block from
    `engine/inputs/fundamentals_financials.csv`: ROA and ROE (higher better), gross NPA % and
    net NPA % (lower better), CRAR (higher better), P/B vs its own 5-year median (lower better,
    optional, like PE). Same gates as everyone else: at least 80% of these inputs, 253 sessions
    of prices, a known pledge (any pledge -> AVOID), own 200-EMA, news veto, regime,
    UNIVERSE_TOO_SMALL.
  * How it is scored: quality z-scores are worked out only among peers (non-financials with
    non-financials, lenders with lenders), so a bank is never compared on D/E or ROCE.
    Momentum and the final ranking stay one list for the whole universe.
  * Small groups: with fewer than 5 eligible members (`min_peer_group` in model.json) a peer
    group's quality z is noise, so those stocks show INSUFFICIENT_DATA / PEER_GROUP_TOO_SMALL
    and are not ranked. The Nifty 500 universe (D12) gives the lender group well over 5 members.
  * Sanity ranges on the inputs (typing-error guards, not quality judgements): ROA -20..20,
    ROE -100..200, NPA and CRAR 0..100, net NPA % never above gross NPA %, P/B > 0 or blank.
  * Switch: `financials_model` in `engine/config/model.json` (true). Setting it to false sends
    lenders back to SECTOR_MODEL_MISSING; nothing else changes.
  * Not yet evidence-based for India: the backtest (Step 4) must test it like everything else.

**Verification notes (7 Dec 2026):**
* Data-ready time (`data_ready_hour_ist`, default 18 IST in `engine/config/model.json`):
  **VERIFY - not confirmed.** NSE's MCP page (https://www.nseindia.in/nse-mcp) says only that
  end-of-day data is "Updated after market hours on every trading day with that day's final
  numbers"; NSE's EOD data page gives no publication time; the bhavcopy connector's
  `get_cache_status` shows dates, not times (at 11:48 IST on Mon 7 Dec it held data to Fri 4
  Dec). 18:00 stays an assumption until a timed check of the connector is logged.
* NSE trading holidays (`engine/config/nse_holidays.json`): **VERIFIED** for 2026 from NSE's
  own circulars: NSE/CMTR/71775 (12 Dec 2025, 15 weekday holidays)
  https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf and NSE/CMTR/72260 (12 Jan
  2026, adds 15 Jan 2026, Maharashtra municipal elections)
  https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf. NSE's holiday web page
  (https://www.nseindia.com/resources/exchange-communication-holidays) loads its table by
  script and showed no list to Claude's fetcher. Later NSE amendments, if any, must be added by
  hand; the 2027 list must be added when NSE publishes it (the pipeline reports
  `nse_holiday_calendar` stale for a year that is not listed).

**Verification notes (8 Dec 2026, Step 3):**
* Quality lists: **VERIFIED from GitHub** - run 47993552449, attempts 1 and 2, returned all 7
  lists with HTTP 200 and identical sha256 both times; the URLs were read from each index's own
  niftyindices.com page (`engine/config/quality_lists.json`). Coverage on 8 Dec: of 450 eligible
  symbols all get a score, 108 non-zero (31 at 1.0); each stock has 2 to 4 applicable lists.
* Lender types: 4 banks (CUB, IDBI, J&KBANK, KARURVYSYA) **VERIFIED** by the GitHub probe on the
  RBI scheduled-banks page (https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=3657). 12 nbfc
  and 7 other_financial rows: **VERIFY** (Sir confirms in the RBI NBFC XLSX in a browser).
  `LENDER_TYPE_UNRESOLVED` is 0 on the real `nifty500.csv`.
* MCA claims (document view paid; master data behind a captcha) come from general knowledge,
  not a fetched page: VERIFY if MCA is ever reconsidered.
* Quality-list refresh: the fundamentals probe fetches the lists on every run; a new dated
  snapshot is a reviewed commit (`quality_lists.py snapshot`). Which job does it automatically
  is open (VERIFY, before the December 2026 reconstitution takes effect; S3 stops new buys 7
  months after the snapshot date at the latest).
  **Update 9 Dec 2026:** Step 4A (merged in W1, 9 Dec 2026) adds a weekly
  refresh by the market_data job into `market-data` `quality_lists/<date>/`.

## 11. Requirements notes that must stay visible

All 140 requirements, in Sir's words, are in the CSV. O042, V069, V070, V072 and V074 were
withdrawn on 6 Dec 2026, and the remaining IDs are unchanged. Add future instructions as new
dated rows; never overwrite the baseline. These conflicts and clarifications from the
original register must not be lost:

* **0.033% per calendar day** is the final stock goal; it replaced 0.021%.
  * It is about 0.99% over 30 days. Compounded: (1 + 0.00033)^n - 1, so 30 days = 0.99475%
    and a year = about 12.8%. Simple: n x 0.00033, so 30 days = 0.99% and a year = 12.04%.
  * Sir did not settle simple vs compound; show both.
  * It is a monitoring threshold, never a promised return.
  * Judge it after brokerage, levies, slippage and tax. A small position may not cover costs
    at that size of move.
* **Market timing:** 09:30 or 10:00 were requested refresh times, not market hours. NSE trades
  09:15-15:30 IST. Since 9 Dec 2026 (Sir's decision) the reader starts 09:30 and Today's list is
  published ~10:30-10:40, during market hours, with the live-price note (section 3.1).
* **Expert opinions:** Sir said not to question experts, and also asked for verification
  against filings and no blind agreement. Treat expertise as evidence, not as infallible.
  Resolved 7 Dec 2026 by D18-D19: every expert view is shown with its source, and each
  expert earns weight only through the tracked scorecard.
* **Selling at a loss:** Sir showed reluctance but set no absolute ban. Do not turn an
  unfinished sentence into a rule. The triage rules (spec section 6) apply.
* **Bots:** parallel workers were asked for, not a fixed number.
* **Storage:** the "20 GB" mentioned was never confirmed as a real quota.
* **Privacy vs reachability:** a publicly reachable address with owner-only data. Holdings
  must never be publicly readable.
* **Advice vs execution:** serious, specific guidance, but no order is ever executed by the
  system (O038, V058).
* **Account moves:** nothing may depend on an old AI account. That is now moot: Claude is the
  tool.

## 12. Security and privacy rules

1. No personal data in the repo: broker statements, holdings, PAN, phone numbers, addresses,
   account, client or folio numbers. Private files stay on Sir's device, encrypted.
   `.gitignore` blocks `holdings*.csv`, `user_profile*.json`, `engine/data/`, `owner_private/`,
   `*.xlsx` and `.env`.
2. `website/data/latest.json` is public-safe. The validator blocks holdings, quantities, cost,
   P&L, folio, PAN, account IDs, emails and phone numbers.
3. Vercel deploys every push to `main` with SSO on; Root Directory = `website` (Sir confirmed
   8 Dec 2026). Only `main` deploys: the data and log branches (`market-data`,
   `market-data-prev`, `news-facts`, `news-feeds`, `paper-ledger`, `probe-results`, `fundamentals-probe-log`,
   `backtest-log`, the planned `filings-facts` and the other `*-log` branches) must not start
   Vercel builds. Done 8 Dec 2026: Vercel
   Ignored Build Step = only `main` (project settings) and `website/vercel.json`
   `git.deploymentEnabled` = `main` only. Run the privacy checklist (dashboard skill) before
   pushing anything under `website/`.
4. No broker, Sheets, Telegram or AI API secrets anywhere in the repo. **Never add any key
   file to the repo** (amended 8 Dec 2026, Sir's yes; a service-account key file was committed
   on 7 Dec 2026, see section 13). Secrets go only in GitHub Secrets, if one is ever needed.
   No AI API key and no Drive service account are used (AD14, AD15 amended 8 Dec 2026; was:
   both keys in GitHub Secrets). There is no real-order capability. Never assume consent to
   connect a whole Google account.
5. Raw newspaper PDFs are never stored in the repo or on the website. The 09:30 reader task
   downloads them to a temporary folder (`/tmp`, outside the repo) and `session_mode.py
   finalize` deletes them at the end of the run, even when a step fails (amended 8 Dec 2026;
   was: a temporary folder on the GitHub runner). The same holds for the text-route files
   (`<Drive file name>.txt`, plain text of a file over 10 MB; 9 Dec 2026). Only extracted facts and own-words summaries
   (40 words or fewer; never more than 12 consecutive words of the source) are stored, on
   branch `news-facts`. The Drive folder's general access stays Restricted.
6. Scheduled cloud tasks and GitHub jobs see public data and the newspapers only, never holdings.
7. Never store private amounts in Claude memory or in this repo.

## 13. Risks and assumptions

| Risk | Mitigation |
|---|---|
| GitHub Actions minutes run out (private repo; daily jobs then stop too) - added 9 Dec 2026 | W2: ~537 scheduled min/month (27% of 2,000) with a smoke subset in daily jobs; heavy CI days ~100 min; market-data (~374/month) is the biggest cost. Sir's plan could not be read from here (billing API 403); check Settings -> Billing monthly |
| GitHub notifications for `workflow_run`-triggered evening runs not documented (who gets the failure e-mail) - added 9 Dec 2026 | The website's stale-data banner (no new buys) still shows when the morning data is old; verify the first failure e-mail in W10 |
| No free point-in-time fundamentals (half the score) | Probed in Step 3A: none reachable from GitHub (D3). The quality half now uses the NSE Indices quality lists; gaps stay INSUFFICIENT_DATA; re-weight only after the backtest |
| **Quality signal is coarse and semi-annual** (8 Dec 2026): the score is list membership (0 to 1 in steps of 1/2, 1/3 or 1/4), changes only at the June/December reconstitutions, and 378 non-members share one tied percentile (non-member ceiling composite about 0.69, so the top 20 are all members). It is NSE Indices' screen, not our own ratios | Step 4 compares percentile vs zscore and examines the all-members top 20; point-in-time membership or `effective_from` only (no look-ahead); snapshot refresh after each reconstitution; stale > 7 months = no new buys (S3) |
| **Pledge can go unreported** (8 Dec 2026): pledge is no longer a gate (D12), and NSE's pledge data is not reachable from GitHub | A pledge rise is caught only when SEBI/RBI/IBBI or a paper reports it (`pledge_increase` red flag, D20); the quality lists' own screens are the other filter. Measure misses in Step 6 |
| **List published during market hours** (9 Dec 2026 timeline): Today's list arrives ~10:30-10:40 IST, after the open, so prices have moved since the signal close | Normal mode, not a late run: `actions_valid_from` MARKET_HOURS with the live-price note (W1); ledger orders recorded in the evening run and filled at the next open (S9 amended); backtest T+1 VWAP variant measures the cost of buying during the day (W4). The reader has no time box (W6.0); a missing or late facts file = each paper NOT_RUN (C2), never "no red flags"; if the official red-flag sources also failed, no new buys (S7) |
| **Red-flag sources only reachable from GitHub** (8 Dec 2026): SEBI, RBI and IBBI cannot be reached from the Claude sandbox, so the official red-flag path has only been checked in GitHub probe runs, not end-to-end in a real daily run | First real run 9 Dec 2026; the PR live check and `redflag_probe.yml` (weekly) are the early warnings; all sources failing + no paper read = no new buys (S7) |
| NSE blocks cloud downloads (archives ARE blocked, tested 7 Dec 2026) | Use the official MCP endpoint (works); cache everything; stale data = no new buys; manual browser download + attest as last resort; weekly probe-sources run as an early warning |
| Scheduled runs start late (9 Dec 2026: the 19:00 market_data job ran at 06:00) | W2: evening run on `workflow_run`, morning run dispatched by the reader with a 10:45 IST backup cron, a 22:00 IST second market_data cron; stale data = no new buys and a banner |
| **Data gaps in the backtest** (Step 4 report, 9 Dec 2026): 99 symbols miss 3,963 bars; 184 past Nifty 500 members have no prices in the store (survivorship); no TRI benchmarks; index history only from 2024-10-07 | W3.1-W3.3 fix them before the W4 re-run; until then the verdict fails closed (`BENCHMARKS_MISSING`) and `SURVIVORSHIP_PARTIAL` is flagged |
| Algo strategies overfit or show no edge after costs | Each strategy backtested as a strategy with costs, tax, next-open and T+1 VWAP fills and past members; only a measured edge (positive expectancy after costs, enough trades, acceptable drawdown, still positive in the last 12 months) gives ACTIVE signals (W5) |
| GitHub MCP connector returns 404 for this private repo (9 Dec 2026) | Merge with `git merge` + `git push`; Sir re-installs the Claude GitHub app with access to the repo |
| Overfitting | 3 frozen variants, out-of-sample year, independent auditor, paper tracking |
| Tax or cost rules change | Dated entries in `costs_tax.json`; check every April, after each Budget, and each quarter for PPF |
| Privacy slip | `.gitignore`, latest.json validator, CI scanner (target), audits A1/A5 |
| Scope creep from 140 items | Phase gates; register shows what is deferred |
| Momentum crashes (e.g. Sep 2024 - Apr 2025) | Satellite cap; regime "no new buys"; stop-loss D22; core in index funds |
| Newspaper reader misreads a call or a company name | Fixed schema, copy check, resolver with an unresolved bucket, Claude spot-check in Step 6, expert weight only via the scorecard (D18) |
| Newspaper tips have weak, fast-fading value (research rounds 1-3) | Next-open pricing, scorecard gate before any weight, views never create a BUY alone |
| Source of the newspaper PDFs | Sir's responsibility (own subscriptions); facts only, PDFs deleted, folder Restricted |
| No official red-flag feed reachable from GitHub | Step 2D probe (4 runs, 7 Dec 2026, PR #5, merged 8 Dec 2026): SEBI RSS, RBI press releases RSS and IBBI public announcements answer; NSE RSS does not. Newspapers stay the second channel; SUSPECTED still blocks buys |
| Small official actions (e.g. RBI monetary penalties on large banks) block buys of those stocks for 30 days each time (D20 amended 8 Dec 2026) | Measure how often in Step 6; lookback and cue lists are design choices tested in Steps 4 and 6 |
| The 09:30 reader task fails, runs late or finds no paper (it runs on Sir's Claude plan, not on GitHub) | Every paper gets a status (C2: READ, PARTIAL, MISSING, AMBIGUOUS, FAILED, NOT_RUN) shown on the site; a missing facts file must never be read as "no red flags" |
| A Google service-account key file was committed to `main` on 7 Dec 2026; deleted in commit `899585c` but still in git history | Sir's accepted risk (8 Dec 2026). The plan no longer uses any service account (AD15 amended); rule 12.4: never add any key file. Deleting the key in Google Cloud removes the risk at any time |

Assumptions: the repo stays private; Sir does not run code; free official sources remain
available; no order is ever placed by the tool.

## 14. History (what happened before Dec 2026)

* **22-25 Oct 2026, ChatGPT era.**
  * v0.2 (22 Oct): NSE UDiFF pipeline, immutable store and corporate-action gate (30 tests).
  * v0.3: transactional raw store, TRI parser and history audit gates (50 tests).
  * v0.4 (23 Oct): XIRR/TWR, HHI, scenario shocks, MF overlap and a competitor gap audit (64 tests).
  * UI v3 (25 Oct): original Jimo/Awwwards-inspired clean-white, electric blue and violet
    design; command palette (Ctrl/Cmd+K); help drawer; mobile bottom navigation; no external
    fonts or libraries.
  * Local Chromium QA passed at 1440x900 and 390x844 that day. A Dec 2026 run found
    horizontal overflow at 390 px: to be fixed by website v4 (Step 2C).
  * The Node login wrapper passed 10 local checks (401 for anonymous users, session cookies,
    logout). It was retired 7 Dec 2026, since Vercel SSO does that job.
  * A Replit project (`DeepGiftedFormat`) was never published. Google Sheets tracker tabs
    existed but were never synced. Neither is part of this project now.
* **Known limits recorded then, still true until Steps 2-4:**
  * no real adjusted history loaded
  * no point-in-time fundamentals
  * single-stock prototype backtests with flat costs (now replaced by `costs_tax.py` for new work)
  * prototype score thresholds unvalidated
  * holidays detected only by failure
  * earnings-event timestamps not reconciled to sessions
* **Competitor audit (23 Oct 2026)**, features worth building independently, never copying
  proprietary formulas or data:
  * long financial timelines and screens (Screener.in)
  * a transparent quality/valuation/momentum score and corporate-action calendar (Trendlyne)
  * strategy diagnostics (TradingView)
  * sector rotation and breadth (StockEdge)
  * MF rolling returns and overlap (PrimeInvestor)
  * full event-ledger accounting with XIRR/TWR (Portfolio Performance, Ghostfolio)
  * tax P&L and fee breakdown (Zerodha Console)
  * start-date sensitivity and drawdowns (Portfolio Charts)
  * realistic fills and costs (Backtrader, QuantConnect LEAN)
  * parameter robustness (VectorBT)

  Its P0 list (dated ledger, point-in-time prices, total-return series, MF NAV/TER/holdings,
  XIRR/TWR, the India charges and tax engine, WAIT on unverified inputs) is the backbone of
  Phases 1-2.
* **Sources noted then:**
  * Groww trade API: paid, Rs 499 + taxes a month; not used, and no order API will be connected.
  * SEBI retail-algo rules (NSE summary page).
  * BSE and RBI official sites.
  * Moneycontrol, Screener, Trendlyne and TradingView: none is a licensed bulk feed.
* **6 Dec 2026:**
  * Personal data and AI Studio material purged; history reset to one clean commit.
  * Research completed and accepted.
  * NSE MCP connected; Vercel Git-connected.
  * Old deployments with personal data deleted.
  * Skills rebuilt.
* **7 Dec 2026 (evening):** Sir set out the full vision; plan rewritten (section 7), decisions
  D2-D30 recorded (section 10), research rounds 2-3 added to the spec.
* **7 Dec 2026:** three new skills, the 07:45 digest scheduled, and docs consolidated into
  the two masters.
* **8 Dec 2026:** Claude Code reviewed draft PRs #5-#8 (Step 2). Sir decided: no paid API or
  paid data tool, Screener dropped, the newspaper reader is a permanent Claude scheduled task,
  Drive read under his own login, small official actions are SUSPECTED, Vercel Root Directory
  = `website`, triage EXIT only on a CONFIRMED red flag. D3, D8, D14, D17, D20, D30, AD7,
  AD10, AD13-AD15 amended; contract C1-C4 and `watchlist[].corporate_actions` recorded.
  The service-account key file committed on 7 Dec was deleted from `main` (commit `899585c`).
  With Sir's yes, PRs #5-#8 and docs PR #9 were merged the same day.
* **8 Dec 2026 (Step 3):** Step 3A probed free official fundamentals sources from GitHub (4
  runs): none reachable. Sir decided: quality = NSE Indices quality lists, pledge not a
  required input (a pledge rise is the `pledge_increase` red flag), D16 lender block
  superseded. Step 3B built the decision engine, latest.json 2.1, the paper ledger, the
  scorecard and the morning / evening / Saturday jobs; the lead chose percentile ranks. PRs
  #10 and #11 merged with Sir's yes; 646 tests pass. Vercel Ignored Build Step set to `main`
  only. First real 07:00 reader + 07:30 morning run: 9 Dec 2026.
* **9 Dec 2026:** first real run (morning engine 07:04 IST, dispatched by the 07:00 reader;
  `data_asof` 2026-12-08, RISK_ON, 20 BUY / 20 HOLD ranks, all 4 papers MISSING); latest.json on
  `main` became schema 2.1. Step 4 backtest merged with Sir's yes (`main` 6b46663; fresh copy
  `695 passed, 1 skipped`); first report FAIL only for missing benchmarks (`backtest-log`
  69ccd3f). Step 4A built on `step4a-ops-fixes` (not merged). Sir's decisions of 9 Dec 2026
  (section 10): final vision with the algo trading engine, new daily timeline (reader 09:30,
  digest 10:30, list ~10:40), D13 reworded, merge-on-green approval rule, no Firecrawl again;
  plan rewritten as W0-W14. Later the same day: W5 (#23 algo engine) and W6 (#21 news engine)
  merged; Sir decided one Claude scheduled task only ("India 09:30 newspaper reader + filings
  scan", the 10:30 digest retired; D30 amended again) and the standing quality rule with a
  verify step (D31).

## 15. Where the old documents went (coverage map, 7 Dec 2026)

| Retired file | Content now in |
|---|---|
| `01_FINAL_USER_DECISIONS.md` | Sections 2, 3, 10, 11 (all October decisions plus the Dec update) |
| `02_IMPLEMENTATION_REALITY_CHECK.md` | Sections 1, 4, 14 |
| `documentation/TECHNICAL_ARCHITECTURE_AND_DECISIONS.md` | Section 3 (current), 11 (0.033% maths), 14 (October design, superseded) |
| `documentation/SECURITY_AND_DATA_HANDLING.md` | Section 12 |
| `documentation/2026-10-25_UI_V3_RELEASE.md` | Section 14 (UI v3) and 7 (Step 2C) |
| `documentation/CLAUDE_SKILLS_AND_AUTOMATIONS.md` | Section 6 |
| `verification/QA_EVIDENCE.md` | Section 14 (October QA) |
| `engine/README.md` | Sections 4, 5, 12 |
| `engine/docs/NSE_PIPELINE_GUIDE.md`, `engine/docs/EXCHANGE_DATA_INPUTS.md` | Section 5 |
| `engine/docs/RELEASE_NOTES_v04.md`, `engine/docs/VERIFICATION_NOTES.md` | Section 14 |
| `engine/docs/COMPETITOR_GAP_AUDIT_v04.md` | Section 14 (competitor features + P0 list) and 7 |
| `engine/docs/SOURCE_REGISTER.csv` | RESEARCH_UPGRADE_SPEC.md section 2 + section 14 here |
| `requirements/COMPLETE_REQUIREMENTS_USER_MESSAGES.md` | The CSV holds all 140 rows word for word (checked: 140/140 identical); its conflicts list is section 11 |
| Claude Doc "Review and Development Strategy" | Sections 3, 7, 8, 9, 10, 13 (updated to the Dec decisions) |
| `website/server.mjs`, `test_auth.mjs`, `package.json`, `.env.example` | Retired (AD3): Vercel SSO replaces the Node login wrapper; history in section 14 |

All of these remain in git history if ever needed: `git log --all -- <path>`.

## 16. Reference links (kept from the retired documents)

| Topic | Link |
|---|---|
| NSE all reports (bhavcopy) | https://www.nseindia.com/all-reports |
| NSE historical archives | https://www.nseindia.com/static/resources/historical-reports-capital-market-daily-monthly-archives |
| NSE corporate filings / actions | https://www.nseindia.com/companies-listing/corporate-filings-actions |
| NSE MCP (terms) | https://www.nseindia.com/nse-mcp |
| SEBI retail algo framework (NSE summary) | https://www.nseindia.com/static/trade/platform-services-non-neat-decision-support-tools-algorithm-trading |
| Nifty TRI history | https://www.niftyindices.com/reports/historical-data |
| AMFI NAV download | https://www.amfiindia.com/net-asset-value/nav-download |
| RBI (BSE kept as a link only; not used, D28) | https://www.rbi.org.in/ ; https://www.bseindia.com/ |
| Groww trade API (paid; not used) | https://groww.in/trade-api |
| Competitors (feature ideas only) | https://www.screener.in/features/ ; https://trendlyne.com/features/matrix/ ; https://in.tradingview.com/features/ ; https://web.stockedge.com/plans ; https://primeinvestor.in/reports/whats-changing-at-primeinvestor-faq/ ; https://www.portfolio-performance.info/en/ ; https://zerodha.com/products/console ; https://github.com/ghostfolio/ghostfolio ; https://legacy.portfoliovisualizer.com/ ; https://portfoliocharts.com/charts/ ; https://www.backtrader.com/docu/slippage/slippage/ ; https://www.quantconnect.com/docs/v2/lean-engine/getting-started ; https://vectorbt.dev/ |
| News sites (no licensed bulk feed) | https://www.moneycontrol.com/ |
| UI v3 visual inspiration (no code copied) | https://jimo.ai/product/ai ; https://www.awwwards.com/websites/ui-design/ |

