# MarketMind - Development Report (everything built so far)

Workflow step 3 of Jay's 14-step workflow (12 Dec 2026). Written 12 Dec 2026 (IST) on `main` `e612b62`.
All times are IST. This file describes what EXISTS and what HAPPENED. It does not list decisions
(that is `plan/Decision_Register.md`, step 4), does not judge open audit issues (`plan/Audit_report.md`,
step 5) and does not list gaps or fixes (step 6 and `plan/Development_SoFar.md`, step 8).

## 0. How this report was made and how to read it

- **Sources read:** the code, tests and workflows on `main`; every data and log branch; the GitHub
  history (272 commits on `main`, 67 pull requests, about 290 workflow runs since 8 Dec); the old master
  documents `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md`; `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`;
  the live scheduled-task record of the 09:30 reader; the Claude Project docs (handover of 12 Dec,
  reader prompt v2) and two older Claude docs (6 Dec strategy, 9 Dec audit report).
- **How it was checked:** four helper agents each wrote one part from the sources and checked every
  claim against the code or a run; the lead joined the parts, corrected them with first-hand facts of
  12 Dec and had an independent agent spot-check the result (see the end of this file). The full test
  suite and the dry run were run on 12 Dec, 14:05-14:12 IST: `python -m pytest -q` = 2158 passed, 2
  skipped (2160 collected); `python engine/run_daily.py --dry-run` = PASS, schema 2.1.
- **Evidence style:** every claim carries its proof in brackets: a pull request (PR #n), a commit
  (`abc1234`), a file and line (`engine/x.py:80`), a workflow run id, or a section of the old master
  documents (PM = PROJECT_MASTER.md, spec = RESEARCH_UPGRADE_SPEC.md). "Not confirmed" / "not verified"
  means the helper could not prove it; nothing is guessed.
- **State words used for components:** WORKING (runs on real data in the live chain), PARTIAL (runs,
  but part is missing or not yet exercised), BUILT-NOT-USED (code exists, no live run used it yet),
  BROKEN (fails), RESEARCH-ONLY (never used by the live rules).

Contents: 1 summary - 2 timeline (every step, day by day) - 3A engine core - 3B news, reader, filings,
red flags - 3C website, workflows, operations, privacy, documentation - 4 live operation so far -
5 observations collected while writing (input for steps 5 and 6) - 6 how this report was verified.

## 1. The project in one page

**What it is.** A private, India-only (NSE only) decision-support system for Jay. Every weekday at
about 10:40 IST (by 09:00 since Batch 1, D235) it should publish ONE "Today's list" on his private website (Vercel, SSO): NSE stocks to
consider buying, holdings to sell or trim, and why. It merges a quant rank model (50% NSE Indices
quality-list membership + 50% volatility-adjusted momentum), an algo strategy engine and a news engine
(FE, ET, Mint, BS newspapers read by a Claude scheduled task at 09:30 IST, plus SEBI/RBI/IBBI red flags
and NSE filings). Jay places every order himself; the tool never trades. It also covers idle cash, FD,
PPF, NPS and mutual funds. The core runs on free GitHub Actions + Vercel; the Claude plan ends 6 Jan
2027, after which everything must run at Rs 0/month.

**How it was built (6-12 Dec 2026).** A clean repo reset on 7 Dec (root commit `d8476fa`), then 67 pull
requests in six days (65 merged, 2 closed unmerged), plus direct pushes for the Phase 1 data layer and
the Step 4 backtest. Work went: data layer and universe (7 Dec) -> quality lists, rank model, decision
engine, latest.json 2.1, website v4 (8 Dec) -> backtest, algo engine, news engine, red flags, Today's
list, first live runs, the first full audit (91 findings) and its fix batches 1-5 (9 Dec) -> review fixes
6A, operations batch O, Jay's decisions D36-D45, plan v2 (10 Dec) -> data repairs, the same backtest
re-run with honest statistics, live-readiness, hand-over pack, Audits A and B and their fixes (11 Dec)
-> on 12 Dec a read-only audit of about 355 items, then Jay's 14-step workflow (steps 1-2 done). Detail:
section 2.

**What exists today (main `e612b62`).** 340 tracked files; 2160 tests; 14 GitHub workflows; 15
branches (`main` + 14 data/log branches); 6 Claude skills; 1 Claude scheduled task for this engine (the
09:30 reader; Jay's own account-level "Morning brief" and "Evening check-in" are not engine tasks, 3B.11).

| Part | State today (detail in section 3) |
|---|---|
| Market data store, universe, quality lists, rank model | WORKING |
| Decision engine, sell rules, Today's list, latest.json 2.1 + validator | WORKING, with known defects (edition date on Saturdays; D22e profit alert never emitted; scorecard priced at the open) |
| Paper ledger + daily ledger tag | WORKING (first 20 model BUYs fill at the 14 Dec open) |
| Paper clock, live-price guard, index-fund tax shadow | BUILT-NOT-USED |
| Algo engine (17 strategies, Algo Lab, research only) | PARTIAL (statistics file dated 8 Dec; weekly refresh never ran) |
| Backtest + evidence statistics | WORKING (run by hand); final verdict FAIL C1-C3: model 10.97%/yr after tax vs NIFTY 50 TRI 10.45% and the Momentum 30 + Quality 30 blend 11.96% |
| 09:30 newspaper reader (Claude task) | PARTIAL: one full read on the current prompt (12 Dec); 10 Dec no papers; 11 Dec lost to the usage limit; three of four papers read through the Drive text route (PARTIAL by design) |
| NSE filings red flags | PARTIAL (reader route only; about half the feeds fail; 0 items so far) |
| Headline feeds (13 RSS feeds, titles only) | WORKING (11 of 13 deliver) |
| SEBI / RBI / IBBI red flags | WORKING |
| Expert calls, themes, per-stock news | PARTIAL |
| Website (9 pages, "i" help, planner, portfolio in the browser only) | WORKING, with the planner still showing a 25% stock-model share |
| Outside timer (Apps Script), health check, failed-run banner | PARTIAL / not yet proven on weekdays |
| Full automatic weekday chain (market-data -> evening -> reader -> morning) | not yet achieved on any weekday (0 of 3) |

**Money facts that frame the work.** The backtest did not beat the free NSE factor indices, so Jay's
real-money core is a Momentum 30 + Quality 30 index-fund pair (D39) and the stock model stays on paper
(PM 1, 10.9, 10.19).

**Important outside fact found on 12 Dec.** GitHub Models - the free AI on the GitHub runner that was
planned for reading newspapers after 6 Jan - was fully retired by GitHub on 30 July 2026
(docs.github.com/en/github-models: "As of July 30, 2026, GitHub Models has been fully retired"; re-read by the
verifier on 12 Dec; the GitHub changelog entry itself was not opened). Any plan that relies on it must be
replaced (handled in steps 7-10).


## 2. Development timeline - every step, in order

This section tells the whole story of how the engine was built, day by day, from the clean start of
the repo (6-7 Dec 2026) to `main` at `e612b62` (12 Dec 2026, 12:23 IST). Every step says where the
proof is. All times are India time (IST).

### 2.0 How to read this section

**Words used (one line each):**
* **Commit** - one saved change in the repo's history, named by a short code such as `833599e`.
* **Branch** - a separate line of work. `main` is the real line; data branches (for example
  `market-data`, `news-facts`) only hold data and logs.
* **PR (pull request)** - a proposal to bring a branch into `main`; "merged" means it went in.
* **CI** - GitHub's automatic test run on every push.
* **Fresh clone** - a brand-new copy of the repo, used so a test pass cannot depend on old files.
* **Dry run** - `python engine/run_daily.py --dry-run`: the whole daily job on made-up data; it must
  end with the validator "PASS" line.
* **Schema 2.0 / 2.1** - the agreed shape of `website/data/latest.json`, the file the website reads.
* **Cron** - a timed GitHub job; GitHub often starts these hours late (see 9-11 Dec).
* **Reader** - the Claude scheduled task that reads the newspapers at 09:30 IST and publishes facts.

**Evidence keys used in brackets:**
* (PR #n) - the pull request page and its description (`gh api .../pulls/n`).
* (commit abc1234) - a commit on today's `main`.
* (PM x.y) - `PROJECT_MASTER.md` section x.y.
* (Spec x.y) - `RESEARCH_UPGRADE_SPEC.md` section x.y.
* (run n) - a GitHub Actions run id.
* (news-facts runs.log), (filings-facts runs.log), (daily-log) - the log files on those data branches.
* (Review doc) - Claude Doc "Financial_Calculator - Review and Development Strategy", 6 Dec 2026 (rev 29).
* (Audit doc) - Claude Doc "MarketMind audit report and build plan, 9 Dec 2026" (rev 8).
* "Not confirmed" means no record was found that proves it.

**Important note about commit codes (found while writing this section).** The commit codes written in
`PROJECT_MASTER.md` for work merged before 11 Dec 2026, 22:34 IST (for example `6b46663`, `a1bb2fd`,
`74a43b1`, `ba4cd83`, `b0dc7e6`, `2d049aa`, `caf51a4`, `9580e92`, `8356ac0`) are **not on today's
`main`**. GitHub still holds them (they open through the PR pages), but `main` now has different codes
for the same changes. From PR #57 (11 Dec, 23:18 IST) on, GitHub's codes and `main`'s codes match
again. The break sits between PR #56 (22:34 IST) and commit `9b7cdb6` "Ignore Google
service-account key files" (22:56 IST). The old commit `899585c` (8 Dec, 09:26 IST, GitHub record)
was titled "Delete financial-calculator-reader-654030898350.json", and today's `main` has no trace of
that file being added or deleted. So the history of `main` was most likely rewritten on 11 Dec
between 22:34 and 22:56 IST to remove the key file from history. No document records this rewrite,
and who ran it is not confirmed. In this section each PR shows the code on today's `main`; for PRs
#5-#56 the code GitHub's PR record shows is added as "GitHub record".

**Handover doc:** the Claude Project doc `claude/HANDOVER_2026-12-12.md` was read from the lead's exact
copy on disk (`/home/claude/p_sources/HANDOVER_2026-12-12.md`); it is cited below as (Handover A-E).

### 2.0.1 The whole period at a glance

| Day (IST) | What happened, in short | PRs merged | Main evidence |
|---|---|---|---|
| Before Dec (22-25 Oct) | ChatGPT-era v0.2-v0.4 engine, UI v3, 64 tests | - | PM 14 |
| 6 Dec | Full review of the old repo, privacy purge, history reset, research round 1 accepted | - | Review doc; PM 14 |
| 7 Dec | Clean root commit, scoring and cost/tax code, source probes, Phase 1 data layer, first real daily run (schema 2.0), decisions D2-D30, Step 2 builds opened | #2, #3, #4 | commits `d8476fa`..`0acacf8`; PR #2-#8 |
| 8 Dec | Step 2 merged (data, reader, website, red flags), Step 3 decision engine and quality lists, first schema-2.1 file on `main` | #5-#14 | PR #5-#14 |
| 9 Dec | Step 4 backtest merged, new 09:30/10:40 timeline, W0-W6 workstreams, first reader-dispatched run, legacy clean-up, one doc set, 9 Dec audit (91 findings), audit batches 1-4 | #15-#34 | PR #15-#34; PM 7.1 |
| 10 Dec | Audit batch 5 (Today's list), research round 4, Jay's answers, renames, plan v2 (D36-D45), batch 6A, batch R.3 probe, batch O | #35-#45 | PR #35-#45; PM 10.8, 10.9 |
| 11 Dec | Hotfix, plan v3 (D46), data repairs, live readiness, backtest re-runs, Audit A fixes, hand-over pack, final re-run 10.97%/yr, audit CONFIRMED, M2/M3, history rewrite | #46-#60 | PR #46-#60; Spec 16 |
| 12 Dec | Claude-free and TRI switches, R.1 result, Audit B fixes F1-F3, Jay's 14-step workflow Step 1 (CLAUDE.md) and Step 2 (Claude-side clean-up) | #61-#67 | PR #61-#67; CLAUDE.md |
| 13-19 Dec | The workflow steps, the plan items and Checks 1-3 - not retold here; recorded item by item | up to #212 | section 3A (from 3A.16), 3B (from 3B.13), 3C.11; register up to D145 |
| 20 Dec | Batch H - the Check 3 fixes (G271, G272, G274-G283, G261-G264, G267, G153 closed; G086 built, proof Sat 26 Dec); D140 DONE | #213-#226 + records PR | 3A.43; register D146 |

Counts: 272 commits on `main` (249 work commits + 23 automatic "data: latest.json" commits);
67 PRs (65 merged, 2 closed without merge: #1 and #24). Two important merges did not go through a
PR: the Phase 1 data layer (7 Dec) and the Step 4 backtest (9 Dec).

---

### Before December 2026 (background only)

1. **22-25 Oct 2026, ChatGPT era.** v0.2 (22 Oct): NSE UDiFF pipeline, store and corporate-action gate,
   30 tests. v0.3: transactional store, TRI parser, history audit gates, 50 tests. v0.4 (23 Oct):
   XIRR/TWR, concentration, scenario shocks, MF overlap, competitor gap audit, 64 tests. UI v3
   (25 Oct): white / electric blue / violet design, command palette, help drawer. A Node login
   wrapper (retired 7 Dec). (PM 14)
2. Known limits then: no real adjusted history, no point-in-time fundamentals, single-stock
   backtests with flat costs, holidays found only by failure. (PM 14)

### 6 Dec 2026

1. **Full review of the old repo.** Claude reviewed commit `4383e14`: 82 tracked files, 13 engine
   modules, 64 passing tests, a 153 KB single-file website, 145 requirements, private owner files.
   Findings F1-F18; F1 (critical) = PAN, mobile number, client code and real holdings stored in Git.
   Proposed one architecture (AD1-AD9), 6 build phases with audit gates A1-A9, 22 deliverables and
   decisions D1-D14 for Jay. (Review doc, "State as reviewed", "Key findings")
2. **Privacy purge.** At Jay's request all personal data and all Google AI Studio / Gemini material
   were removed and the repo history was reset to one clean commit; 5 AI Studio requirements were
   withdrawn, leaving 140. (Review doc, "Update, 6 Dec 2026"; PM 1 "Privacy"; PM 14)
3. **Research round 1 completed and accepted** (Spec header, "Research rounds"). Jay's original brief
   (four questions: free data sources, factor evidence, a 3-5 year backtest, FY 2026-27 tax) is
   Spec 0.
4. Also on this day: NSE MCP connected, Vercel connected to Git, old deployments with personal data
   deleted, skills rebuilt. (PM 14)
5. Date note: the clean root commit on today's `main` is `d8476fa` "Clean repository: remove personal
   data and Google AI Studio material", time-stamped **7 Dec 05:17 IST** (it was still 6 Dec in GitHub's own clock). The
   documents call it 6 Dec.

### 7 Dec 2026

**Morning: clean start, scoring code and source probes (direct commits on `main`, no PR).**

1. 05:17 - clean root commit, 46 files (commit `d8476fa`).
2. 06:25 - "Research upgrade": rank scoring model `engine/scoring.py`, dated cost/tax constants
   `engine/costs_tax.py` + `costs_tax.json`, research spec (commit `6ec3181`). The Review doc's
   7 Dec update records 97 tests passing at this stage.
3. 06:36 - a long-term loss cannot offset short-term gains in the harvest helper (commit `d56ce47`).
4. 06:58-07:08 - docs: skills / connectors / schedule baseline; October architecture marked
   historical; all documents consolidated into two masters, retired files removed (commits
   `b587d2d`, `191f7e1`).
5. 07:39-07:47 - one-off GitHub probes of public sources: NSE archives and Business Standard
   blocked from GitHub; the NSE official MCP endpoint works, so it becomes the primary price source
   (commits `2be1369`, `bdb8aa9`, `b2397eb`, `73718a8`; Spec 2.0).
6. 07:58 - newspaper routine = Jay uploads e-paper PDFs (commit `e039175`).
7. 08:10 - workflow to capture real NSE MCP / AMFI / MFapi answers as test fixtures (commit `72354f0`).

**Phase 1 data layer (direct commits, then a PR that was closed).**

8. 08:12-08:18 - Phase 1 steps 1-4 pushed straight to `main`: `engine/sources/nse_mcp.py` (NSE MCP
   client), `engine/sources/mf_nav.py` (AMFI NAVAll first, MFapi fallback), `build_latest.py` +
   validator + `run_daily.py --dry-run` (schema 2.0), `daily_run.yml` (07:30 + 23:30 IST) and
   `ci.yml` (commits `476a890`, `697a32f`, `f44944d`, `1e1f5b8`).
9. 08:19 - **first real daily run**: GitHub run 47738089569 committed `website/data/latest.json`
   schema 2.0 (commit `3b79c8a`); docs updated "after the first real daily run" (commit `a799c24`).
10. **PR #1** - opened 08:21, **closed without merge** 08:23 - branch `claude/project-thread-wigusk` -
    "Phase 1: data foundation". Its body reports 149 tests passed (baseline 97), dry run PASS, CI run
    47737844584. The same Phase 1 work was already on `main` by direct push; two checks from it were
    carried into PR #2. (PR #1, PR #2 body)
11. **PR #2** - merged **08:40** - branch `claude/project-thread-wigusk` - main `947a7d1`.
    - Built: review fixes of Phase 1 (for example the dry run could overwrite the public
      latest.json with made-up data - now refused), 24-month regime history, quote cross-check,
      D15 split/bonus rule.
    - Files: 9 files, +288/-23 (engine/sources, engine, tests, PROJECT_MASTER.md).
    - Verified: 141 passed (main 127); dry run PASS. (PR #2)
    - 08:41 - a daily-run by hand committed latest.json again (commit `a1a3913`, run 47740542677).
12. **PR #3** - merged **13:01** - branch `phase1/wp17-fundamentals-bank-model` - main `55f9ea1`.
    - Built: fundamentals file checker (WP 1.7, no data rows), D16 bank/NBFC quality model
      (proposed), NSE holidays, network JSON retry, a CI `live-check` job on PRs, GitHub actions v7.
    - Files: 23 files, +1,334/-106 (engine, engine/sources, tests, workflows, samples).
    - Verified: 185 passed; dry run PASS; live file validates. (PR #3)
    - 13:01 - push-triggered daily run committed latest.json (commit `a440352`, run 47772436522).
12a. A Google service-account key file (`financial-calculator-reader-654030898350.json`) was
    committed to `main` on **8 Dec 08:04 IST** by a web upload (old commit `b4eec20` "Add files via
    upload", GitHub record) and deleted the same morning at 09:26 IST (old commit `899585c`, GitHub
    record). PM 13 dates the upload "7 Dec"; GitHub's record says 8 Dec. (PM 12 rule 4; PM 13 risk
    row; GitHub commits `b4eec20`, `899585c`)
13. **Evening: Jay set out the full vision** (PM 14 "7 Dec 2026 (evening)").
14. **PR #4** - merged **13:26** - branch `docs/plan-7dec` - main `9e37c6c`.
    - Built: docs only. Both master documents rewritten to the 7 Dec plan: Steps 1-7 replace
      Phases 0-6; decisions D2-D30 recorded; research rounds 2 (can the newspaper reading run
      without a paid AI? -> a Claude scheduled task, D17/AD14) and 3 (borrowed designs, AD17)
      added. (Spec 11, 12)
    - Files: 4 files (CLAUDE.md, PROJECT_MASTER.md, README.md, RESEARCH_UPGRADE_SPEC.md), +347/-210.
    - Verified: 185 passed; dry run PASS. (PR #4)
    - Step 1 of the 7 Dec plan ("documents and skills") is recorded as done 7 Dec. (PM 14.3)
15. Also 7 Dec: three new skills (india-745-morning-digest, india-backtest-auditor,
    india-tax-year-end), the 07:45 IST digest scheduled, docs consolidated. (PM 14; Review doc
    7 Dec update)
16. **13:40-14:05 - Step 2 opened as four parallel builds**, one sub-agent per branch (PM 14.3):
    PR #5 (red flags, opened 13:40), PR #6 (data, 13:44), PR #7 (newspaper reader, 13:52),
    PR #8 (website v4, 14:05). Work commits on those branches ran 13:40-15:54 (for example `620f9be`,
    `ed8fc29`, `3d19d1d`, `a1a485a`). The Step 2A store work was committed straight onto the line
    that later became `main` (commits `620f9be`..`0acacf8`, 13:44-15:47).
17. News reader log: two `SECRETS_MISSING` runs of the old API-style reader on PR runs 47779767249
    and 47780105854 (news-facts runs.log). That design was dropped next day.

### 8 Dec 2026

**Morning: Step 2 review and merge.**

1. 09:07-09:09 - reader switched to `claude_session` mode (the Claude scheduled task is the reader),
   no-papers path tested (commits `9887468`, `9a2b20d`).
2. 09:26 - service-account key file deleted from `main` (old commit `899585c`; see 7 Dec step 12a).
3. 10:06-10:14 - review fixes on all four Step 2 branches after Claude Code's review (commits
   `5658a0d`, `9be3acf`, `12c9c60`, `341a99d`, `4ce8e4b`, `30ff089`, `12fdca8`, `93f1d8b`).
4. **Jay's decisions of 8 Dec:** no paid API or paid data; Screener dropped; the reader is a
   permanent Claude scheduled task; Drive read under his own login; small official actions are
   SUSPECTED; Vercel Root Directory = `website`; triage EXIT only on a CONFIRMED red flag. (PM 14)
5. **PR #6** - merged **10:19** - branch `step2a-data` - no separate merge commit: its commits sit
   directly on `main` (last one `9be3acf`); GitHub record `d1ea626`.
    - Built: Nifty 500 universe from the official niftyindices list (dated), industry map with
      bank/NBFC type, a 5-year raw + split/bonus-adjusted price store from the NSE MCP on data branch
      `market-data`, rollback copy `market-data-prev`, liquidity screen (bottom 10% dropped).
    - Files: 30 files, +8,439 (engine/universe 6, engine/config 18, tests 5, 1 workflow).
    - Verified: 241 passed; dry run PASS. (PR #6)
6. **PR #5** - merged **10:19** - branch `step2d-red-flags` - main `c6db94c` (GitHub record `e980c96`).
    - Built: official red-flag sources (SEBI, RBI, IBBI on; NSE RSS off after a 4-run GitHub probe),
      readers, keyword rules with negation, SUSPECTED / CONFIRMED levels, adapter from the reader.
    - Files: 19 files, +2,801 (engine/redflags 8, tests 9, config, probe workflow).
    - Verified: 300 passed; dry run PASS. (PR #5)
7. **PR #7** - merged **10:19** - branch `step2b-news-reader` - main `42d2fa5` (GitHub record `84c981f`).
    - Built: `engine/news/` - Drive pickup, `session_mode.py` (prepare / print-rules / check /
      finalize / publish), strict facts schema, copy check, company -> NSE symbol resolver, sector
      map, PDF guard; facts published only to branch `news-facts`.
    - Files: 22 files, +6,383 (engine/news 13, tests 6, workflow, .gitignore).
    - Verified: test and dry-run lines in the PR body; the prompt for the 07:00 scheduled task is
      in the body. (PR #7)
8. **PR #8** - merged **10:19** - branch `step2c-website-v4` - main `c24fd30` (GitHub record `6e4c18e`).
    - Built: website v4 - 8 pages (Today, My Portfolio, Planner, Rankings, Stock detail, Experts &
      Market, Performance, Learn), glossary with "i" help on every item, SAMPLE data badges, the
      latest.json 2.1 contract file, strict CSP; Vercel builds `main` only.
    - Files: 19 files, +21,856/-236 (website/data, website/assets, website/tests).
    - Verified: 207 passed; dry run PASS; browser check "RESULT PASS | 32 page views"; CI run
      47781711743 green. (PR #8)
9. **PR #9** - merged **10:20** - branch `docs-amend-step2` - main `06a088c` (GitHub record `d3be1f6`).
    - Built: docs only - D20, AD13-AD15, D17, D30, D3, section 3.1 amended to Jay's 8 Dec decisions;
      niftyindices added to the allowed sources in CLAUDE.md.
    - Files: 3 docs, +200/-86. Verified: 185 passed; dry run PASS. (PR #9)
    - Step 2 recorded as done: "PRs #5-#8 merged 8 Dec 2026 with Jay's yes". (PM 14.3)

**Late morning: Step 3 (decision engine).**

10. 10:29-10:59 - Step 3A on branch `step3a-fundamentals`: a probe from GitHub of free official
    fundamentals sources (4 runs) found none reachable; Jay decided quality = NSE Indices quality
    lists; 23 unresolved lender types filled from RBI lists. (PM 14.3; commits `c8c52a2`..`72d4268`)
11. 10:42-11:16 - Step 3B on branch `step3b-decision-engine`, six stages: universe from the store,
    newspaper facts + red flags into the run, rules D20-D24 with kill switch, paper ledger, expert
    scorecard, latest.json 2.1 + validator, morning/evening/Saturday workflows, fault injection;
    percentile ranks chosen by the lead. (commits `0a555c9`..`ebe7af5`)
12. **PR #10** - merged **11:19** - branch `step3a-fundamentals` - main `041a463` (GitHub record `9a9d1e1`).
    - Built: quality half from 7 NSE Indices quality/parent lists (dated snapshot, manifest,
      `effective_from`), lender-type overrides, fundamentals probe and build tool.
    - Files: 28 files, +3,796/-177 (engine/config 16, tests 6, engine 5, workflow).
    - Verified: 550 passed; dry run PASS; GitHub runs 47993552449 (lists fetched) and 47992174754. (PR #10)
13. **PR #11** - merged **11:19** - branch `step3b-decision-engine` - main `47f868f` (GitHub record `61c1558`).
    - Built: `engine/decision/` - the decision engine writing latest.json schema 2.1, validator 2.1,
      run modes morning / evening / weekly, workflows 07:30 / 23:30 / Saturday.
    - Files: 29 files on the merge, +3,810/-88 (engine/decision 11, tests 10). (GitHub's PR page counts
      55 files, +7,606/-265, because the branch also carried PR #10's commits.)
    - Verified: 646 passed; dry run "PASS ... schema 2.1: 7 actions, 5 red flags, contract OK". (PR #11)
14. 11:34 - **first schema-2.1 latest.json on `main`**: scheduled run 47998882691 (label "evening",
    data_asof 2026-12-04) committed it (commit `b896c9d`; PR #14 body). See the contradiction note on
    9 Dec, step 3.
15. This file broke one test on `main` that read the live file ("1 failed, 645 passed" on main);
    the next daily run would have stopped at its test step. (PR #14 body)

**Afternoon and evening.**

16. **PR #14** - merged **18:20** - branch `fix-main-validator-test` - main `fcbe171` (GitHub record `5b5734f`).
    - Built: the validator test uses a fixed copy of the old 2.0 file instead of the live file;
      run-mode check.
    - Files: 8 files, +447/-4 (tests 7, config 1). Verified: 650 passed; dry run PASS. (PR #14)
17. **PR #13** - merged **18:24** - branch `step3c-website-codes` - main `36a5df0` (GitHub record `d872808`).
    - Built: website reads every engine 2.1 code (reason codes with "i" help, quality fields,
      call types, "No new buys today" banner).
    - Files: 12 files, +3,557/-1,909 (website). Verified: 657 passed; dry run PASS; browser check PASS. (PR #13)
18. **PR #12** - merged **18:24** - branch `docs-step3` - main `dd4b79b` (GitHub record `e4a7666`).
    - Built: docs only - Step 3 recorded (quality lists, percentile ranks, pledge only as a red
      flag, decision engine, jobs). Files: 4 docs. Verified: 646 passed; dry run PASS. (PR #12)
19. 18:26 - scheduled run 48064444534 (label "morning") committed latest.json (commit `6391d05`).
20. 18:51 - Step 4A started on `step4a-ops-fixes`: weekly quality-list refresh, closes on unranked
    rows, `actions_valid_from` (commits `eb68421`, `5ced6e9`, `2e18ffb`).
21. 19:08 - Step 4 backtest written on its own branch: `engine/backtest.py` (report contract 1.1),
    point-in-time Nifty 500 and quality-list membership (commit `9ff597c`).
22. Test count at end of day: 646 after Step 3 (PM 14.6). Vercel "Ignored Build Step" set to `main`
    only (PM 14).

### 9 Dec 2026

**Early morning: first reader-dispatched run and Step 4.**

1. 07:02 - the 07:00 reader (old timeline) found no papers: `NO_PAPERS` (news-facts runs.log).
2. 07:04 - morning engine run dispatched by the reader (run 48205703664) committed latest.json
   (commit `595f010`): data_asof 2026-12-08, RISK_ON, 20 BUY / 20 HOLD ranks, all 4 papers MISSING.
   (PM 14 "9 Dec 2026"; PM 1 "Live daily job")
3. **Contradiction:** PM 1 and PM 14 call this the "first real run" and say latest.json on `main`
   "became schema 2.1" now. Git shows schema 2.1 on `main` since 8 Dec 11:34 (commit `b896c9d`,
   run 47998882691), and a first real schema-2.0 run on 7 Dec 08:19 (commit `3b79c8a`). The 9 Dec
   run is the first one started by the reader with fresh data.
4. 08:14 - **Step 4 backtest merged without a PR** ("Jay approved 9 Dec 2026") - main `562cba0`
   (docs: `6b46663`). Fresh copy 695 passed, 1 skipped; first report FAIL only because benchmarks
   were missing (`backtest-log` 69ccd3f). (PM 14, 14.3, 14.2 "Backtest status")
5. **Jay's decisions of 9 Dec:** final vision with the algo trading engine (manual execution); new
   daily timeline - reader 09:30, list about 10:40 IST; D13 reworded (Jay decides his own real-money
   amounts); merge on green checks, then report; no Firecrawl. Plan rewritten as workstreams
   W0-W14. (PM 14; PM 7)
6. 09:01 - scheduled daily run 48221583774 (label "evening") committed latest.json (commit `038bcce`).

**Workstreams W0-W6 (all merged before about 11:20).**

7. **PR #15** - merged **08:50** - branch `docs-9dec` - main `41c1a9d` (GitHub record `b048cf2`).
    - Built (W0): docs for 9 Dec - status, timeline, decisions, backtest choices B1-B8, plan W0-W14.
    - Files: 3 docs, +468/-219. Verified: fresh clone 695 passed, 1 skipped; dry run PASS. (PR #15)
8. **PR #16** - merged **09:05** - branch `step4a-ops-fixes` - main `e432bb5` (GitHub record `228d6eb`).
    - Built (W1): `actions_valid_from` reason PRE_OPEN / MARKET_HOURS / AFTER_CLOSE (shown on the
      site); the evening run now records paper orders, the morning run only red-flag exits; weekly
      quality-list refresh.
    - Files: 25 files, +1,539/-111 (engine/decision, website, workflows, tests).
    - Verified: fresh clone 749 passed, 1 skipped; dry run PASS; browser check PASS 32 page views. (PR #16)
9. 09:13-09:23 - W3.3 benchmarks probe runs 48223025617 .. 48224183747 (bot commits `318440b`,
    `684857b`, `402c3c3`, `b137339`, `aa0f7c1`): fetch worked on the 4th try after reading the
    site's own script; validation passed on the 5th.
10. **PR #17** - merged **09:35** - branch `w2-scheduling` - main `c7a79b1` (GitHub record `3ddca6a`).
    - Built (W2): evening run starts after a successful market-data run (`workflow_run`); morning
      run by the reader's dispatch plus a 10:45 IST backup cron; 22:00 IST market-data retry; old
      07:30 cron removed; daily jobs run a smoke test subset.
    - Files: 7 files, +705/-50. Verified: fresh clone 798 passed, 1 skipped; dry run PASS; minutes
      estimate ~537/month scheduled. (PR #17; PM 14.4)
11. **PR #18** - merged **09:42** - branch `w3a-data-fixes` - main `0c480fb` (GitHub record `66d6779`).
    - Built (W3a): cause of price gaps found (the NSE MCP keeps one row per symbol per day and
      sometimes it is a bond/NCD row - not re-fetchable); coverage check; 10 demergers excluded
      +/-20 sessions; first dated RBI 91-day T-bill yield (5.5199%) as cash yield.
    - Files: 10 files, +3,945/-27. Verified: fresh clone 763 passed, 1 skipped; dry run PASS. (PR #18; PM 14.9)
12. 09:50 and 10:02 - reader `NO_PAPERS` again; papers arrived at 09:49:46 (news-facts runs.log; PM 7.1 OPS-07).
13. 09:51 and 10:04 - morning runs 48227701392 and 48229317599 committed latest.json (commits
    `ad0529e`, `67efcca`); run 48229317599 is red only because the `daily-log` push failed. (PM 1)
14. **PR #19** - merged **10:15** - branch `w3b-benchmarks-members` - main `04801bf` (GitHub record `6ae2e61`).
    - Built (W3b): NIFTY 50 TRI, NIFTY200 Momentum 30 TRI and Quality 30 TRI (1,246 rows each) and
      NIFTY 50 price (1,471 rows) from niftyindices.com with sha256 manifest; history of 184 past
      Nifty 500 members (169 OK, 15 PARTIAL); intraday probe: the cm-market MCP answers GitHub in
      market hours (run 48222758178).
    - Files: 21 files, +9,665/-2. Verified: fresh clone 782 passed, 1 skipped; dry run PASS. (PR #19; PM 14.4)
15. **PR #20** - merged **10:21** - branch `news-text-route` - main `887a0ce` (GitHub record `556e0ef`).
    - Built (W6.0): text route - a Drive paper over the connector's 10 MB limit is read as plain
      text in sections; the paper is then PARTIAL.
    - Files: 7 files, +377/-50. Verified: 825 passed, 1 skipped; dry run PASS; news dry run PARTIAL. (PR #20)
16. 10:26 - first reader run that read papers: `PARTIAL` (news-facts runs.log); 10:27 morning run
    48232253868 committed latest.json (commit `ce34fb6`).
17. **PR #23** - merged **10:38** - branch `w5-algo-engine` - main `64d257f` (GitHub record `cd0d48a`).
    - Built (W5): algo trading engine `engine/algo/` (manual execution only): indicators, 17
      strategies, per-strategy backtest into `algo_stats.json`, 7 of 17 "ACTIVE", an "Algo signals"
      page.
    - Files: 30 files, +8,396/-16 (engine/algo 8, website). Verified: fresh clone 886 passed,
      1 skipped; dry run PASS; browser check PASS 36 page views. (PR #23)
18. **PR #21** - merged **10:45** - branch `w6-news-engine` - main `b3c414d` (GitHub record `975b22a`).
    - Built (W6): full-read reader with no time box, magazines as extra sources, papers read in
      parallel parts, per-stock news layer, expert and theme analysis, filings-facts loader.
    - Files: 24 files, +3,366/-142. Verified: 858 passed, 1 skipped (46 new tests). (PR #21)
19. **PR #24** - opened 10:45, **closed without merge** 10:49 - branch `docs-one-claude-task` - first
    draft of the "one Claude task" docs (899 passed in its body); replaced by PR #25. (PR #24)
20. **PR #25** - merged **10:59** - branch `docs-one-claude-task-v2` - main `f76a5c6` (GitHub record `790d862`).
    - Built: docs only - one Claude scheduled task "India 09:30 newspaper reader + filings scan";
      the 10:30 digest retired; quality rule D31 (read everything, one item = one article, verify
      before publishing).
    - Files: 3 docs, +128/-75. Verified: 948 passed, 1 skipped; dry run PASS. (PR #25; PM 14.8)
21. **PR #26** - merged **11:18** - branch `w4-backtest-rerun` - main `e81c52a` (GitHub record `7ede413`).
    - Built (W4): backtest re-run with TRI benchmarks, past members, real regime history, T+1
      VWAP variant. **Verdict FAIL on C1-C3** (model 9.22%/yr vs NIFTY 50 TRI 10.45%); no rule change.
      Report `backtest-log` eefc3e4.
    - Files: 6 files, +849/-61. Verified: fresh clone 964 passed, 1 skipped; dry run PASS; report
      reproduced byte-identical. (PR #26)
22. **PR #22** - merged **11:19** - branch `probe-news-feeds` - main `d76d5de` (GitHub record `be1c441`).
    - Built (W6.1): daily headline feeds read by the GitHub runner (ET, Mint, CNBC-TV18,
      Moneycontrol, BusinessLine, FT; BS/FE via Google News) into branch `news-feeds`; headline red
      flags SUSPECTED only (D32).
    - Files: 25 files, +1,331/-41. Verified: not recorded in the PR body (the body still describes
      the earlier probe-only version). Test count after it: not confirmed.
23. 11:21 - morning run 48239026397 committed latest.json (commit `f5588fa`).
24. ~11:20 - Jay stopped W7 (Today's list) on branch `w7-todays-list`. (PM 14.1)

**Midday: handover, clean-up, one documentation set.**

25. **PR #27** - merged **11:33** - branch `docs-handover-9dec` - main `1cbba89` (GitHub record `bb98e4f`).
    - Built: docs only - handover status report (section 7.1 then). Verified: fresh copy 993 passed,
      1 skipped; dry run PASS. (PR #27)
26. **PR #28** - merged **11:59** - branch `cleanup-legacy` - main `f8403ca` (docs: `74a43b1`).
    - Built: removed unused v0.4 legacy modules (`cli.py`, `nse_daily.py`, `nse_pipeline.py`,
      `market_store.py`, ... `run_daily.ps1`) with their tests and samples.
    - Files: 22 files, +24/-1,851. Verified: 994 -> 947 tests collected; 946 passed, 1 skipped; dry
      run PASS. (PR #28; PM 14.5)
27. ~12:18-12:22 - merged/superseded branches deleted on GitHub (GitHub events: 11 DeleteEvents,
    e.g. `step2a-data`, `w5-algo-engine`, `docs/plan-7dec`); stale Project doc
    `claude/MASTER_PROMPT.md` deleted; Project GitHub sync excludes `website/data/` (2.55 MB ->
    1.25 MB); the retired 10:30 digest task gone. PM 14.5 says "all 28 merged or superseded branches";
    the event feed shows 11 (it does not reach further back), so the full count is not confirmed.
28. **PR #29** - merged **12:36** - branch `docs-status-9dec` - main `5901305` (docs: `a1bb2fd`).
    - Built: docs only - clean-up done, Jay's remaining items. Verified: body cites 946 passed. (PR #29)
29. **PR #30** - merged **13:05** - branch `docs-one-set` - main `c515184` (GitHub record `ef689de`).
    - Built: Phase 0 of the "audit and build" pass - one documentation set, no duplicates
      (status only in PM 1, decisions only in PM 10, superseded wording to PM 14.2); CLAUDE.md
      88 -> 54 lines; spec 613 -> 507 lines.
    - Files: 4 docs, +597/-729. Verified: fresh clone of main 946 passed, 1 skipped; dry run PASS. (PR #30)

**Afternoon: the 9 Dec audit.**

30. Jay started the "audit and build" pass: Phase 0 docs (PR #30), Phase 1 audit, Phase 2 research,
    Phase 3 report and plan, Phase 4 build in batches. (PM 14.1)
31. Five independent read-only audits of `main` at `a1bb2fd` (code, backtest/algo, data, news and
    operations, website): **91 findings - 4 critical, 19 high, 45 medium, 23 low**. Worst: a wrong
    live SELL - ADANIPOWER shown as CONFIRMED "promoter exit" while both papers said a
    non-promoter investor sold. The Step 5 backtest audit inside it: **AUDIT_CONFIRMED** (identical
    re-run, no look-ahead with 774,970 future bars scrambled), FAIL on C1-C3 stands. (Audit doc
    "Bottom line"; PM 7.1)
32. **PR #31** - merged **18:53** - branch `docs-audit-plan` - main `00cf003` (GitHub record `e3859c0`).
    - Built: docs only - audit findings, 9 build batches, 28 decisions for Jay (PM 7.1).
    - Files: 1 doc, +106/-8. Verified: not recorded in the body (docs only).

**Evening: audit batches 1-3.**

33. **PR #32** - merged **19:48** - branch `audit-b1-signals` - main `10b7514` (GitHub record `6c58f3c`).
    - Built (audit batch 1 "stop wrong signals"): one paper is CONFIRMED only for a hard event in its
      own words; no wrong-company or broker-rating headline flags; store coverage gate; stale
      regime fails closed; no false demerger stop-loss SELL; validator cross-checks (OPS-01, -02,
      -04, CODE-01..06, -13).
    - Files: 17 files, +2,229/-65. Verified: 207 new tests, 1153 passed, 1 skipped; dry run PASS. (PR #32)
34. **PR #33** - merged **20:53** - branch `audit-b2-website` - main `4010f43` (GitHub record `852c71e`).
    - Built (batch 2): one cost convention on My Portfolio, honest freshness, no SAMPLE text once a
      real file is loaded, weekly rank exit, CI job `website` (node tests + pinned browser check).
    - Files: 24 files, +4,148/-631. Verified: 1170 passed, 1 skipped; dry run PASS; node tests 109. (PR #33)
35. **PR #34** - merged **22:21** - branch `audit-b3-operations` - main `f94832d` (GitHub record `70f9d53`).
    - Built (batch 3): nightly store loop cannot spin forever; no Vercel build from data/log
      branches; log pushes with retries; ledger anchor, atomic append, pushed before latest.json;
      crash paths become statuses; 30-day archive of official red flags; ledger catch-up built but OFF.
    - Files: 60 files, +4,147/-224. Verified: 1359 passed, 1 skipped; dry run PASS; node 109/109;
      browser check PASS. (PR #34)
36. **First nightly chain on the batch 3 code:** market-data started by hand 22:28 (run
    48355880401; the 19:00 cron had not come) -> evening run started by itself 22:45 (run
    48359459274) -> latest.json committed 22:47 (commit `f6579ad`); red flags 4 -> 2 (ADANIPOWER and
    JMFINANCIL gone); branch `redflag-archive` created 22:47. (PM 1; GitHub events; daily-log)
37. 22:48-23:21 - audit batch 4 (reader quality) work on `audit-b4-reader` (commits `3a18751`..`489990a`).

### 10 Dec 2026

**Night: audit batches 4 and 5.**

1. 00:28 - the 9 Dec 10:45 backup cron arrived ~14 hours late and ran as a morning run (run
   48380257178; commit `3010381`). Fixed in batch 4: a late slot outside 09:00-15:30 skips. (PM 1;
   commit `9e0f87d`)
2. **PR #35** - merged **02:20** - branch `audit-b4-reader` - main `9578983` (GitHub record `94ad40e`).
    - Built (batch 4): an unreadable page is never counted as read and a paper more than half
      unreadable is FAILED; every item must be found in the page it cites (grounding check); text
      route cut at Drive's page markers; flags on companies outside the list published; resolver
      short names; sector views map to stocks; verify record; late 10:45 slot skips.
    - Files: 35 files, +3,003/-211. Verified: 1484 passed, 1 skipped; dry run PASS; node 109/109;
      browser PASS 36 page views. (PR #35)
3. 02:50-04:12 - W7 rebuilt file by file from the old branch (commits `d8e1f60`..`2a565a1`).
4. **PR #36** - merged **04:26** - branch `audit-b5-todays-list` - main `267b105` (GitHub record `6945a80`).
    - Built (batch 5 = W7 + W9): every engine run writes `todays_list`, `stock_news`,
      `experts_themes` into latest.json; Today page shows Today's list first; holdings verdicts in
      the browser; the list comes out without Claude (news MISSING).
    - Files: 26 files, +10,621/-55. Verified: 1641 passed, 1 skipped; dry run PASS "todays_list FINAL:
      17 BUY, 6 WATCH"; node 167/167; browser PASS. (PR #36)
5. 04:27 - evening run by hand (run 48425451790) committed latest.json with the first Today's list
   (22 BUY, PROVISIONAL) (commit `17b98c0`; daily-log `2026-12-10_48425451790`).

**Early morning: research round 4 and Jay's answers.**

6. **Research round 4** (evidence review for batches 6-9): the model trails free NSE factor indices
   (NIFTY200 Momentum 30 TRI 12.57% over the W4 window); 4 years cannot prove skill; NSE's momentum
   rule re-read (no skipped month; buffer 15 in / 45 out). Work done through Jay's own computer
   (repo ZIP, PR from his signed-in Chrome). (Spec 13; PM 14.10)
7. **PR #37** - merged **07:10** - branch `research-round4` - main `c387008` (docs: `ba4cd83`).
    - Built: `engine/research/` (evidence statistics, NSE momentum score) + tests; spec section 13;
      batches 6-9 step plan; decisions R1-R12.
    - Files: 6 files, +922/-8. Verified: 1663 passed, 1 skipped; dry run PASS. (PR #37)
8. 07:20 - read-only Step 0: no open PRs, CI green on `main`. 07:38 / 07:46 - **Jay answered all
   decisions 1-28 and R1-R12** (for example ledger catch-up ON, outside timer yes, splitter yes, the
   offline shell dropped). (PM 14.11, 10.8)
9. **PR #38** - merged **08:05** - branch `step0-decisions-2026-12-10` - main `f480b91` (GitHub record `47cd08c`).
    - Built: Jay's answers recorded (PM 10.8); decision 19 (ledger catch-up) switched ON.
    - Files: 4 files, +71/-16. Verified: fresh clone (outside /tmp) 1663 passed, 1 skipped; dry run PASS. (PR #38)
10. **PR #39** - merged **08:56** - branch `b6-data-repairs` - main `e2204ab` (GitHub record `6408b71`).
    - Built (step 6.1): 30 renamed symbols (for example MCDOWELL-N -> UNITDSPR) get their history
      from before the rename; each rename proven from NSE bhavcopy; two pairs recorded as "not joined".
    - Files: 7 files, +771/-3. Verified: fresh clone 1674 passed, 1 skipped; dry run PASS. (PR #39)

**Morning (market hours).**

11. 09:56 - market-data cron for the 9 Dec close arrived ~15 hours late (run 48471940721); the
    evening run followed at 09:57 (run 48472080368; commit `9f769aa`). It stitched none of the 30
    renames. (PM 14.13; PR #40)
12. 10:20 - reader `NO_PAPERS` (no papers uploaded that day), published twice (news-facts runs.log);
    10:22 morning run 48474989430 published the list FINAL with news MISSING (commit `107382f`).
    The filings step published nothing: the reader's cloud network blocked NSE. (PM 14.13)
13. **PR #40** - merged **11:23** - branch `b6-stitch-fix` - main `2e5598e` (docs: `b0dc7e6`).
    - Built: a symbol with a pending rename stitch is no longer counted as "complete".
    - Files: 3 files, +29/-2. Verified: fresh clone 1675 passed, 1 skipped; dry run PASS; green checks. (PR #40; PM 14.13)
14. **Jay's evening-of-10-Dec decisions arrived before this PR** - from his external review: D36
    (Claude stays primary until the paid plan ends on 6 Jan 2027), D37 (Rs 0/month after 6 Jan),
    D38 (8 review fixes), D39 (0% DIY real money until a switch-on rule is met), D40 (midweek rank
    rows are WATCH), D41 (Google Apps Script timer), D42-D45 (Rs 0 check, scope cuts, 5 research
    families, PROVISIONAL < 10Y tier). (PM 10.9) D43 also cut the paper splitter that Jay had
    approved that morning (decision 8) inside a bundle, without its own question; Jay reversed this
    cut on 12 Dec. (PM 10.8 item 8, 10.9 D43; Handover A2, B) Note: PM 10.9 calls these "10 Dec 2026 evening",
    but PR #41, which records them, merged at 11:33 IST - so they were given by late morning IST.
15. **PR #41** - merged **11:33** - branch `step0-v2` - main `72e5603` (GitHub record `227c433`).
    - Built (plan v2 Step 0): reader publish made idempotent; filings step publishes a FAILED file
      when every feed fails; rename stitch refused on a jump above 10%; D36-D45 recorded; PM 7.2
      replaced by plan v2 (batches 6A, O, 6C, 6D, R, 6E, L, Z).
    - Files: 8 files, +422/-86. Verified: not recorded in the PR body.
16. ~11:50 - Jay said yes to a new reader cloud environment "MarketMind reader (NSE)" that can reach
    NSE's feed host (both feeds HTTP 200 in a test). (PM 14.13)
17. 11:53 - another late market-data cron and evening run (runs 48486966428, 48486999838); no new
    latest.json commit followed.
18. **PR #42** - merged **12:05** - branch `filings-fetch` - main `114fa89` (GitHub record `3c1a248`).
    - Built: `engine/news/filings_fetch.py` fetches the six NSE filings RSS feeds (URLs read from
      NSE's own page) for the reader task only.
    - Files: 4 files, +281/-3. Verified: not recorded in the PR body.
19. 12:13 - Jay switched the reader task to the new environment and pasted the new step 7. (PM 14.13)
20. **PR #43** - merged **12:54** - branch `b6a-review-fixes` - main `833599e` (docs: `2d049aa`).
    - Built (batch 6A): STT out of the capital-gains basis (still a cash cost); rank BUY rows only
      on weekly-check lists, else WATCH `NEXT_WEEKLY_CHECK`; algo BUY layer out of Today's list,
      page renamed "Algo Lab - research only (not proven)"; "Checks passed" pills replace the
      confidence label; algo stats labelled pre-/post-tax; BE/BZ series -> no BUY; index-fund
      tax-shadow code.
    - Files: 34 files, +5,970/-2,281. Verified: fresh clone 1720 passed, 1 skipped; dry run PASS
      (PM 1 "Batch 6A"; not in the PR body).
21. 18:16-18:23 - branches `b6-data-repairs`, `step0-decisions-2026-12-10`, `step0-v2`,
    `filings-fetch` deleted (GitHub events).

**Evening.**

22. **PR #44** - merged **19:00** - branch `batch-r-probes` - main `1a0b788` (docs: `9580e92`).
    - Built (batch R.3): research-only probe workflow - Google News headlines for 8 filing
      red-flag queries plus a GitHub-side retry of the six NSE feeds, weekdays 17:43 IST until
      24 Dec, results to `probe-results`.
    - Files: 10 files, +880/-7. Verified: not recorded in the PR body. (Spec 14)
23. **PR #45** - merged **22:16** - branch `batch-o-ops` - main `9875ccc` (docs: `caf51a4`).
    - Built (batch O, "operations at Rs 0"): Apps Script outside timer text and setup; GitHub crons
      moved to fallback minutes 19:27 / 22:27 / 11:07 / Sat 09:27 IST; failed-run banner + one
      automatic retry; sessions confirmed from the NSE MCP; expiry date on every hand-kept constant;
      repo-size report; secret scanner in CI; daily ledger tag.
    - Files: 44 files, +3,074/-201. Verified: PM 1 says fresh clone "1832 passed, 2 skipped"; PM 8
      says the branch had "1833 passed, 1 skipped" - the two records differ.
24. 22:16 - market-data run by hand 48596948312 stored 500/500 symbols but failed its spot check
    (UNITDSPR 2022-07-05, a date stitched from MCDOWELL-N, asked under the new name); the evening
    run 48601493183 was skipped (22:42). The new 22:27 fallback cron (merged at 22:16) was not delivered
    that night; GitHub delivered it about 15.4 hours late, at 13:51 on 11 Dec (run 48744046320, gate log
    `SCHED: 57 16 * * 1-5`). The 19:27 cron did not exist yet at 19:27 that day. (PM 1; gate log)

### 11 Dec 2026

**Night: hotfix, plan v3 and data repairs (before the 05:00 quiet window).**

1. **PR #46** - merged **03:24** - branch `hotfix-spotcheck-stitched` - main `72d2d3b` (GitHub record `1cf513b`).
    - Built: spot check asks the OLD symbol for stitched dates; PEL -> PIRAMALFIN moved to "not
      joined" (trading gap).
    - Files: 4 files, +51/-14. Verified: new test named in the body; count not recorded. (PR #46; PM 14.14)
2. 03:24 - market-data re-run by hand (run 48656626142) -> evening run 03:25 (run 48656829507,
   commit `c86f6b7`): Today's list BUY 0 / WATCH 20 `NEXT_WEEKLY_CHECK` (D40 working on a Thursday
   close). (daily-log `2026-12-11_48656829507`)
3. **PR #47** - merged **03:59** - branch `plan-v3` - main `80f8246` (GitHub record `9f24769`).
    - Built: docs only - D46 plan v3: batches B1-B5 with Audits A and B, readiness criteria,
      twice-daily monitoring workstream; target operational readiness Wed 16 Dec (latest 18 Dec).
    - Files: CLAUDE.md, PROJECT_MASTER.md. Verified: not recorded. (PR #47; PM 7.2.5)
4. **PR #48** - merged **04:07** - branch `b6c-store-repairs` - main `7ca3ac8` (GitHub record `669b0ad`).
    - Built (B1 store, steps 6.2-6.4): gaps proven by the previous close (13 false gaps removed);
      past-member history kept; residual above 12% flagged on corporate-action dates; reviewed
      override file (TVSMOTOR).
    - Files: 11 files, +1,005/-42. Verified: fresh clone 1863 passed, 1 skipped; dry run PASS. (PR #48)
5. **PR #49** - merged **04:22** - branch `b6c-money-repairs` - main `7429302` (GitHub record `84d12a3`).
    - Built (B1 money, steps 6.5-6.7): 221 weekly RBI 91-day T-bill yields (idle cash earns them);
      dividends credited in the backtest; SEBI fee and stamp duty from primary texts.
    - Files: 15 files, +2,913/-49. Verified: fresh clone 1860 passed, 1 skipped; dry run PASS. (PR #49; Spec 15)

**Morning: an operational lesson.**

6. 09:30 - the reader failed with "usage limit reached" (09:36-10:20) because early-morning build
   agents had used the shared Claude limit; no news facts and no morning run that day; the 10:45
   backup cron was not delivered. Rule since then: no Claude build work on weekdays 05:00-11:15
   IST. (PM 14.15; news-facts runs.log has no 11 Dec line)
7. 09:37 - but the filings step did publish: `OK claude_digest items=0` (first entry; branch
   `filings-facts` created 09:37) - 2 feeds ok, 2 empty, 2 failed (filings-facts runs.log; Spec 14.1).
8. 13:51 - a late market-data cron and evening run during market hours (runs 48744046320,
   48744093848); no latest.json commit followed.

**Evening: live readiness, backtest re-run, Audit A.**

9. **PR #50** - merged **19:43** - branch `b3-live-readiness` - main `c7c231b` (GitHub record `cfb4865`).
    - Built (B3): live-price guard at publish time (move of +3.5% / -5% -> WATCH
      `PRICE_MOVED_TOO_FAR`); browser order tickets (quantity, safe limit, GTT stop text, charges,
      tax preview); holdings as-of date and backup file; daily health-check workflow writing
      `health/<date>.json` on `daily-log`.
    - Files: 24 files, +2,892/-97. Verified: fresh clone 1892 passed, 1 skipped; node 217/0; dry run PASS. (PR #50)
10. 19:31 -> 19:48 - market-data by hand (run 48797939390) and evening run 48800883133 (commit
    `49cff86`): 20 BUY with "6/8" checks. (daily-log)
11. **PR #51** - merged **20:32** - branch `b2-rerun-stats` - main `2efcb51` (GitHub record `cec357d`).
    - Built (B2): dividend rows stored, not-traded gap rule, 3 missing index releases, weekly
      algo-stats job, evidence statistics (t-stat, deflated Sharpe over 370 trials, placebo,
      bootstrap, minimum track record), Performance card. Re-run: **9.85%/yr vs NIFTY 50 TRI 10.45%,
      FAIL C1-C3, switch-on test 1 NOT MET**.
    - Files: 19 files, +1,396/-71. Verified: fresh clone 1969 passed, 1 skipped; dry run PASS. (PR #51; Spec 16)
12. 20:34 and 21:11 - two repeat evening runs on the same close (runs 48809360451, 48816482014) went
    red at "Tag the paper ledger" (tag already existed); their latest.json was still committed
    (commits `b798547`, `85667f1`). Fixed by AUD-A-02 in PR #54. (GitHub job steps; daily-log)
13. **PR #52** - merged **21:02** - branch `fix-dividend-pending` - main `342b5f5` (GitHub record `a6892b8`).
    - Built: the one-time dividend re-read keeps the market-data pass loop going (it had filled only
      40 of 500). Files: 5 files, +31/-4. Verified: regression test; count not recorded. (PR #52; PM 14.15)
14. **Audit A** - independent audit of all code and data so far (plan v3). Findings fixed in three PRs
    (PM 10.17):
15. **PR #53** - merged **21:43** - branch `audit-a-fixes-data` - main `d94eef3` (GitHub record `1e45eea`).
    - Built: past-member dividends, deflated Sharpe on the same basis, partial years, dividend
      text pattern, dated NSE cash charge before Oct 2024 (AUD-A-05, -06, -08, -09, -10, -12).
    - Files: 12 files, +722/-44. Verified: fresh clone 1991 passed, 1 skipped; dry run PASS. (PR #53)
16. **PR #54** - merged **21:51** - branch `audit-a-fixes-live` - main `d518da6` (docs: `8356ac0`).
    - Built: filings PARTIAL state, ledger tag on a repeat run, market-hours guard, sell-ticket
      limit, health check reads filings from `runs.log`, CI timeout (AUD-A-01 high, -02, -03, -04,
      -07, -13).
    - Files: 27 files, +1,181/-134. Verified: fresh clone 1993 passed, 1 skipped; node 225/0; dry run PASS. (PR #54)
17. **PR #55** - merged **22:13** - branch `audit-a-evening-guard` - main `bb19427` (GitHub record `b566233`).
    - Built: the evening skip compares with the last "VERIFIED-OK" store commit, not the branch head.
    - Files: 4 files, +71/-5. Verified: fresh clone 2015 passed, 1 skipped; dry run PASS. (PR #55)
18. **PR #56** - merged **22:34** - branch `b4-handover` - main `b04ee47` (GitHub record `4e84463`).
    - Built (B4 hand-over pack): Rs 0 runbook (PM 5.2); triage of the 140 requirements (69 Done /
      47 Keep / 13 Cut / 11 Blocked); paper clock (starts at the first close on/after 14 Dec);
      12 glossary terms; Batch R report (Spec 14.1); risks refreshed.
    - Files: 11 files, +1,041/-149. Verified: fresh clone 2029 passed, 1 skipped; node 225/0; dry run PASS. (PR #56)
19. **22:34-22:56 - history of `main` rewritten (inferred).** See 2.0: every commit code up to PR #56
    changed; the key file of 7-8 Dec no longer appears in history. Not recorded in any document;
    who did it is not confirmed.
20. 22:56 - commit `9b7cdb6` "Ignore Google service-account key files" (direct to `main`, no PR): adds
    `financial-calculator-reader-*.json`, `*service-account*.json`, `*-credentials.json` to
    `.gitignore`. Its message says it keeps "the Drive reader's key file" out of the repo.
21. ~22:00 - final 6D.2 re-run on the store with dividends for 500/500 (store `07f151e`):
    **10.97%/yr after tax** (pre-tax 11.45%) vs NIFTY 50 TRI 10.45% and the 50/50 Momentum + Quality
    blend 11.96%; FAIL C1-C3; t 0.13; deflated Sharpe 0.19; placebo percentile 26.7; tier
    PROVISIONAL not passed; switch-on test 1 NOT MET. (Spec 16.2)
22. 22:27 - the R.3 probe started by hand: all six NSE feeds HTTP 200 from a GitHub runner
    (run 48830738108). (Spec 14.1)
23. **PR #57** - merged **23:18** - branch `b2-final-rerun` - main `42c4c4a` (same on GitHub from here on).
    - Built: final re-run published (report on `backtest-log` fd5e0ba), verdict file and
      `performance_evidence.json`, report-name privacy exemption.
    - Files: 9 files, +103/-33. Verified: fresh clone 2016 passed, 1 skipped; dry run PASS. (PR #57)
24. **PR #58** - merged **23:37** - branch `backtest-audit-6d2` - main `f64e963`.
    - Built (milestone M1): independent audit of the final report with india-backtest-auditor:
      **AUDIT_CONFIRMED**, independent verdict FAIL C1-C3, real money no; exact re-run; major
      findings BA-1 (dividend slab tax: 10.57% at the 30% slab), BA-2, BA-3. (PM 10.19; Spec 16.3)
    - Files: 5 files, +50/-8. Verified: audit re-run in the body; test count not recorded.
25. **PR #60** - merged **23:47** - branch `m2-holiday-expiry` - main `22806b1`.
    - Built (M2 B4-7): a finished year's NSE holiday list never turns the health check red; a
      missing current-year list is a note. No 2027 dates added (NSE has not published them).
    - Files: 6 files, +216/-15. Verified: tests `test_m2_holiday_expiry.py`; count not recorded. (PR #60)
26. **PR #59** - merged **23:56** - branch `m3-unused-files` - main `f58fb35`.
    - Built (M3 clean-up, Jay's yes): repo-wide scan; only one unused fixture
      (`mfapi_search.json`) removed. Files: 2 files. Verified: not recorded. (PR #59; PM 14.18)

### 12 Dec 2026 (Saturday)

**Night: last build PRs.**

1. **PR #61** - merged **00:04** - branch `m2-reader-claude-free` - main `3f3c499`.
    - Built (M2 B4-8): a dated switch (`last_expected_day` 2027-01-05); after it a missing reader
      run is a CLAUDE_FREE note, never a red operational problem.
    - Files: 4 files, +214/-11. Verified: 26 tests in `test_m2_reader_claude_free.py`; total not recorded. (PR #61)
2. **PR #62** - merged **00:14** - branch `m2-weekly-tri` - main `c4f9587`.
    - Built (M2 B4-9): `benchmarks-weekly` workflow (Saturday 11:13 IST) refreshes the TRI files on
      `main` with an append-only guard.
    - Files: 6 files, +754/-4. Verified: 29 tests in `test_m2_benchmarks_weekly.py`; total not recorded. (PR #62)
3. 00:23 - Jay ran the R.1 Apps Script probe: the NSE Announcements feed timed out after about
   6 minutes -> the Apps Script route is not feasible on this evidence. (Spec 14.1)
4. 00:28-00:30 - ten branch deletions in the GitHub event feed: `audit-a-evening-guard`,
   `audit-a-fixes-data`, `b2-final-rerun`, `b2-rerun-stats`, `b3-live-readiness`, `b4-handover`,
   `b6c-money-repairs`, `backtest-audit-6d2`, `batch-o-ops`, `batch-r-probes` (the feed also shows
   `audit-a-fixes-data` deleted once before, 11 Dec 23:47). Who deleted them is not confirmed; they
   came about 12 hours before Step 1 below (12:40-13:15).
5. **PR #63** - merged **01:11** - branch `r1-probe-result` - main `298ca24`.
    - Built: docs only - R.1 result (Apps Script timeout; GitHub runner HTTP 200 on six feeds);
      decision stays with Jay. Files: 2 docs. Verified: not recorded. (PR #63)
6. **Audit B** (main `c4f9587`): 0 critical, 5 high, 3 medium, 4 low. Fixed in three PRs from one
   branch `claude/quirky-edison-nq1mla` (PM 1 "Audit B fixes"; PM 10.20):
7. **PR #64** - merged **02:28** - main `25a6eca`.
    - Built (F1 "CI unblock", AUD-B-01, -02): routine renewals (PPF rate, T-bill, 2027 holidays, a
      weekly benchmark row) no longer turn CI red; frozen fixture copy of the hand-kept files.
    - Files: 19 files, +3,692/-30 (tests 18). Verified: auditor's planted case 2107 passed, 0 failed
      (was 13 + 15 + 4 failed); dry run PASS on the planted copy. (PR #64)
8. **PR #65** - merged **02:43** - main `9e62d71`.
    - Built (F2 ops, AUD-B-03, -04, -05, -07, -10, -12): timer also starts the health check
      (5 Apps Script triggers); market-hours re-check at commit time; sessions decided from the MCP
      in a year without a holiday list; weekly slot kept to its weekend; runbook fixes.
    - Files: 7 files, +539/-46. Verified: named tests in the body; total not recorded. (PR #65)
9. **PR #66** - merged **02:52** - main `a0b3ea0`.
    - Built (F3 model money, AUD-B-06, -08, -09; -11 note): paper clock shows MISSING without a bar;
      exits always fill (cost marked out of date); tax helpers flag out-of-date constants.
    - Files: 7 files, +226/-32. Verified: named tests in the body; total not recorded. (PR #66)
10. 03:49 - a late "morning" cron run 48887888857 (success, no file committed); its health record
    shows 11 Dec all OK and 12 Dec "not a session". (daily-log `health/2026-12-12.json`)

**Morning: live runs on a Saturday.**

11. 09:12 - weekly run started by the Apps Script **timer** (run 48926632365, title "trigger timer");
    weekly latest.json committed 09:13 (commit `5994a01`). This is the first run seen with trigger
    "timer". (GitHub run title)
12. 09:49:40 - the reader scheduled task (its schedule is Mon-Fri 09:30 IST) fired on a Saturday; its
    run record says FAILED ("run errored") at 09:50:12 (scheduled-task list). Yet the filings step
    published `PARTIAL` at 09:52:51 (Corporate Actions, Financial Results and Reason For Encumbrance
    failed; 0 items) and the newspapers `PARTIAL` at 10:03:53 (filings-facts and news-facts
    runs.log). The morning run was dispatched at 10:04:09 (run 48931440147, logged as trigger
    "manual") and committed at 10:05 (commit `bba13a7`): list FINAL, 20 BUY, **news MISSING**.
    **Corrected 13 Dec 2026 (B0b):** this run is listed Completed on the task's run page and is the session
    that did the work; its first attempt was stopped by Jay and restarted in the same session, and the
    record keeps only that stopped attempt (FAILED). It was most likely started by Jay ("Run now").
13. **Edition bug seen here:** `edition_date()` in `engine/decision/calendar.py` (line 80) maps a
    Saturday to the previous Friday ("Jay uploads on weekdays, D8"), so the 12 Dec morning run looked
    for the 11 Dec edition (none: the 11 Dec reader failed) and ignored the 12 Dec facts published 18
    minutes earlier; their 20 newspaper red flags (YES Bank among them) never reached the list.
    (Handover B; calendar.py:80; daily-log `2026-12-12_48931440147`: newspapers NOT_RUN, news MISSING)
14. Reader failures reported for this Saturday run: BS printed pages 15-20 not read (Drive text cut
    off); Mint completeness not provable (no page markers); ET, Mint, BS PARTIAL by the text route;
    FE scanned, 81 items "unverifiable"; 3 of 6 NSE filing feeds failed; SpiceJet (9 flags) not
    matched; no alert for the missing 11 Dec facts; the run stopped mid-way once. (Handover D)
15. 11:08 - Jay: "I approve every action that you do in GitHub. Please do it." (routine GitHub
    actions need no further asking; spending and money decisions still do). (Handover A12)
16. 12:22 - **what started the last evening run:** a `market-data` run with event "schedule" (run
    48943851508, started 12:22). `market_data.yml` has only two crons, `57 13 * * 1-5` and
    `57 16 * * 1-5` (19:27 and 22:27 IST, Monday-Friday); neither fits a Saturday 12:22 start, so this
    is a Friday slot that GitHub delivered late: the gate log prints `SCHED: 57 13 * * 1-5`, so it
    is the Friday 19:27 slot, about 17 hours late. The gate skipped the data job ("SKIP: session
    2026-12-11 already published and VERIFIED-OK"), but the workflow still ended "success", and that
    success started the evening run 48943877126 by `workflow_run` -> latest.json at 12:23 (commit `e612b62`, today's
    `main` head): a repeat evening run on the 11 Dec close; notes `PAPER_LEDGER_ANCHOR_KEPT` (the
    AUD-A-02 fix working) and `HOLIDAY_LIST_MISSING_2027`; list PROVISIONAL, 20 BUY, news MISSING.
    It replaced the 10:05 FINAL morning list on the website with an evening PROVISIONAL list.
    (GitHub run records; market_data.yml lines 82-83; daily-log `2026-12-12_48943877126`)

**Jay's instructions and the read-only audit of 12 Dec (Handover A, C).** Jay gave 14 instructions:
one decision register (a changed decision replaces its row); build the splitter (decision 8; the D43
cut reversed); a free GitHub job reading full website articles every day, now and after 6 Jan
(paywalled = headline only); "read every line, not headings" in the reader task; no duplicate
scheduled tasks; research free AI on the GitHub runner (GitHub Models, no new key) for after 6 Jan;
use the paid Claude plan fully until 6 Jan; fix every gap and restore every cut made without his own
yes; strategy first, then build; clean-up; one chat, sequential; standing GitHub approval; be
proactive; no lectures. A read-only audit of the same day checked about 355 items: about 270 DONE and
49 rows not plainly done (for example the splitter, theme expansion and per-strategy evidence "cut
without his own yes"; the edition bug; planner still showing "25%" against D39; D22e profit alert
emitting nothing; scorecard priced at the open, not the day's average price). These 49 rows belong
to `plan/Audit_report.md` (workflow step 5); they are listed here only to place them in time.

**Jay's 14-step workflow (12 Dec).** Jay set a strict order, one step at a time with a report after
each; no engine development before step 13; no scheduled task except the 09:30 reader (CLAUDE.md).

17. **Step 1 - remove unnecessary files and branches** (about 12:40-13:15 IST). Branch deletion is
    refused from Claude's cloud session (HTTP 403 on both the API and `git push --delete`), so the lead
    deleted 9 unused branches in Jay's own Chrome (GitHub branches page): `claude/quirky-edison-nq1mla`,
    `m2-holiday-expiry`, `m2-reader-claude-free`, `m2-weekly-tri`, `m3-unused-files` (all squash-merged
    as PRs #59-#66), `r1-probe-result` (PR #63), `step1-align-claude-md` (PR #67), `p0-probe-web` (a
    research probe of 12 Dec, run 48938264448, never merged) and `samples` (7 Dec MCP reply captures,
    read by nothing). Confirmed afterwards with `git ls-remote --heads`: 15 branches remain - `main` and
    14 data/log branches (`backtest-log`, `ci-log`, `daily-log`, `filings-facts`,
    `fundamentals-probe-log`, `market-data`, `market-data-log`, `market-data-prev`, `news-facts`,
    `news-feeds`, `paper-ledger`, `probe-results`, `redflag-archive`, `redflag-probe-log`). Files: all
    340 tracked files are referenced by code, tests or workflows, so none was deleted without an engine
    change; the removal candidates (4 old probe workflows, the retired `watchlist.csv`, the legacy 2.0
    builder) go to the correction plan.
18. **PR #67** - merged **12:01** - branch `step1-align-claude-md` - main `01ec23f`.
    - Built: docs only - CLAUDE.md carries Jay's 14-step workflow, the `plan/` file names, "no
      engine development before step 13", "only the 09:30 scheduled task"; PROJECT_MASTER.md and
      RESEARCH_UPGRADE_SPEC.md kept only as sources until their content moves into `plan/`.
    - Files: 1 file (CLAUDE.md), +38/-17. Verified: not recorded (docs only). (PR #67)
19. **Step 2 - Claude-side clean-up** (about 13:00-14:00 IST, done by the lead session):
    - scheduled tasks: the 5 one-time ops check-ins of the old builder chat (Sat 19:03, Mon 14 and
      Tue 15 Dec 11:23 / 21:03 IST) and 5 copies the lead had created earlier that morning were deleted;
      left for this engine: only the 09:30 reader. Jay's account-level "Evening check-in" and "Morning
      brief" stay (his decision); "Heartbeat" is disabled.
    - Project memory: 7 out-of-date lines and 2 working-style lines that clashed with the one-step rule
      were removed; Jay deleted the old account-level "Track 4 - 8 AM advisory" note himself.
    - Project knowledge: the GitHub sync was at 101% of capacity; it now syncs only the root docs,
      `requirements/` and `.github/` (22%); `engine/` and `website/` are read from the repo by build
      sessions instead.
    - Jay deleted the old chat "Decision register audit and plan" and removed the US finance plugins
      he does not need. Kept (still used): the 6 project skills, the Project docs HANDOVER and
      READER_TASK_PROMPT_v2 and 2 old Claude docs (6 Dec strategy, 9 Dec audit) until their content is in
      `plan/`.
20. Step 3 (this report, `plan/Development_Report.md`) is the step in progress.

---

### 2.9 Automatic data commits ("data: latest.json ...") per day

These are written by the daily job itself (author `daily-run-bot`), not by a person.

| Day | Count | Times (IST) and labels | Notes |
|---|---|---|---|
| 7 Dec | 3 | 08:19, 08:41, 13:01 (no label; schema 2.0) | first real runs (push, hand, push) |
| 8 Dec | 2 | 11:34 "evening", 18:26 "morning" | first schema 2.1 file; crons hours late |
| 9 Dec | 7 | 07:04 m, 09:03 e, 09:51 m, 10:04 m, 10:27 m, 11:21 m, 22:47 e | first reader dispatch; first nightly chain |
| 10 Dec | 4 | 00:30 m (late cron), 04:27 e (hand), 09:59 e, 10:22 m | first Today's list (04:27) |
| 11 Dec | 4 | 03:27 e, 19:49 e, 20:36 e, 21:13 e | two repeat runs red at ledger tag |
| 12 Dec | 3 | 09:13 weekly (timer), 10:05 m (hand), 12:23 e | head of `main` = 12:23 |
| **Total** | **23** | | 272 commits - 23 = 249 work commits |

### 2.10 How the test count grew

Counts come from each PR's own fresh-clone run of its branch, so they are not strictly rising (a
branch made before another PR merged shows fewer tests).

| When | Tests passed (skipped) | Evidence |
|---|---|---|
| Oct 2026 | 30 -> 50 -> 64 | PM 14 |
| 6 Dec (old repo) | 64 | Review doc |
| 7 Dec | 97 -> 141 (PR #2) -> 185 (PR #3) | Review doc; PR #2, #3 |
| 7-8 Dec Step 2 branches | 300 (#5), 241 (#6), 207 (#8) | PRs |
| 8 Dec | 550 (#10) -> 646 (#11) -> 650 (#14) -> 657 (#13) | PRs; PM 14.6 |
| 9 Dec | 695 (1) Step 4 -> 749 -> 798 -> 763 -> 782 -> 825 -> 858 -> 886 -> 948 -> 964 -> 993 -> 946 after clean-up | PRs #15-#28 |
| 9 Dec audit batches | 1153 -> 1170 -> 1359 | PRs #32-#34 |
| 10 Dec | 1484 -> 1641 -> 1663 -> 1674 -> 1675 -> 1720 -> 1832/1833 | PRs #35-#40; PM 1, 8 |
| 11 Dec | 1863, 1860, 1892, 1969, 1991, 1993, 2015, 2029, 2016 | PRs #48-#57 |
| 12 Dec | 2107 passed, 0 failed (Audit B planted case) | PR #64 |
| Website node tests | 109 (batch 2) -> 167 (batch 5) -> 189 (batch O) -> 217 (B3) -> 225 (Audit A) | PRs #33, #36, #50, #54; PM 8 |

### 2.11 Things this section could not confirm

* Who rewrote the history of `main` on 11 Dec, and exactly when inside 22:34-22:56 IST.
* The nine Step 1 deletions of 12 Dec are not yet in GitHub's event feed (checked about 14:40 IST);
  that the nine branches are gone is confirmed by `git ls-remote --heads` (step 17). The full "28
  branches" of 9 Dec is not confirmed (the feed shows 11 that day).
* Test counts for PRs #22, #41, #42, #44, #46, #47, #52, #58-#63, #65-#67 (not in their PR bodies or
  comments).
* (Answered 13 Dec 2026, B0b: the 09:49 run itself produced them; see obs 15.)
* The deletion of old check-in tasks, the memory pruning and the narrower GitHub sync of 12 Dec
  Step 2 (reported by the lead session; only partly visible from here).

## 3A. What is built - data, universe, ranking model, decision rules, algo engine, backtest, paper ledger, costs and tax, mutual funds

**How this section was checked.** I read the code on `main` at `e612b62` (12 Dec 2026), the data branches through
the GitHub API, and the workflow run history. I ran the full test suite and the dry run in a fresh workspace on
12 Dec 2026 between 14:05 and 14:12 IST:

* `python -m pytest -q`: **2158 passed, 2 skipped** (2160 collected) in 371 s.
* `python engine/run_daily.py --dry-run`: **PASS**, schema 2.1, contract OK. It was a SYNTHETIC run: 142 watchlist
  rows, 29 actions, Today's list PROVISIONAL with 17 BUY and 3 WATCH.

All times are IST. In the tables, "tests" means the number of test cases collected from that file. The state words
mean:

* **WORKING**: it runs on real data in the live chain.
* **PARTIAL**: it runs, but part of it is missing or not yet exercised.
* **BUILT-NOT-USED**: the code exists, but no live run has used it yet.
* **BROKEN**: it fails.
* **RESEARCH-ONLY**: it is never used by the live rules.

This section does not judge the code against the decisions. Another step does that. Where the code itself shows a
defect, I name it with its file and line.

**Where things stand now (snapshot, 12 Dec 2026 ~14:05 IST)**

| Item | Value (evidence) |
|---|---|
| Live `website/data/latest.json` | Made by an **evening** run on **Saturday** 12 Dec at 12:23 IST (daily-run run 48943877126). A late-delivered Friday market-data cron (run 48943851508, 12:22 IST) triggered it. `data_asof` 2026-12-11; regime RISK_ON (NIFTY 50 25921.8 vs 200-EMA 24269.54); 20 BUY actions (rule D21); Today's list `PROVISIONAL`, 20 BUY, 0 WATCH; news MISSING (no news-facts for the 2026-12-11 edition) |
| `market-data` head | `07f151e`, from the past-members dividend pass, run 48824150296 (11 Dec, 21:57 IST). Its live files are unchanged from `5865a96` (VERIFIED-OK). Manifest: 500/500 symbols `ok`, target session 2026-12-11, `pending` 0 |
| `paper-ledger` head | `7b5f167`, from the morning run 48931440147 (Sat 12 Dec, 10:05 IST). The ledger holds **20 events**, all of them ORDER BUY with signal date 2026-12-11. They were recorded by the evening run 48800883133 (11 Dec, 19:49 IST) and fill at the **14 Dec** open. There are no fills yet, so the model portfolio holds 0 positions |
| `backtest-log` head | `fd5e0ba`: the final 6D.2 report, its evidence file and 1,000 placebo runs |

---

### 3A.1 Market data store (NSE MCP prices, raw + adjusted, renames, dividends, corporate actions, gaps)

**What it does.** Every weekday evening a GitHub job asks NSE's official MCP server for each stock's daily prices.
It keeps about 5 years of them on the data branch `market-data`, in two copies:

* the raw prices exactly as NSE gives them;
* a copy adjusted for splits and bonuses.

It also does the following:

* It joins old and new symbols after a rename.
* It saves the dividend rows.
* It flags demergers and any price jump it cannot explain.
* It records why a day is missing.

**Where it lives.**

| File | Main functions |
|---|---|
| `engine/sources/nse_mcp.py` | `NseMcpClient` (:59, JSON-RPC client, retries, SSE), `expected_session` (:201), `check_session` (:219), `adjust_for_corporate_actions` (:233). The helpers `stock_history` / `index_history` / `bulk_quote` are called only by the legacy `build_latest.build` (`build_latest.py:246, 268, 275`) |
| `engine/sources/net.py` | HTTP with retry and back-off |
| `engine/universe/backfill.py` | `Fetcher` (:83), `update_symbol` (:177), `_stitch_symbol` (:321), `_adjusted` (:358: split/bonus factors, price check, dividend rows, demerger flags, 12% residual check), `_repair_series` (:420: non-EQ rows), `update_index` (:494), `run` (:541), `verify` (exit 4 = `VERIFY_FAILED_EXIT` :641), `gap_causes` (:656), `coverage_check` (:676) |
| `engine/universe/store.py` | Store layout (`raw_path`, `adj_path`, `index_path` :158-167), `NORMAL_SERIES` = EQ, BE, BZ, RR, IV (:40), `bars_from_mcp` (:82), `trading_calendar` (:282: a date counts as a session when at least half the symbols have a bar), `prev_close_gaps` (:308: the not-traded rule of 6C-S1), `residuals` (:397) |
| `engine/universe/renames.py` | `load` (:82), `stitch` (:111), with a boundary check on the previous close |
| `engine/universe/ca_overrides.py` | `load` (:78), `apply` (:110) for the reviewed rows of `engine/config/corporate_action_overrides.json` |
| `engine/universe/past_members.py` | `walk_history` (:81), `fetch_symbol` (:136), `run_dividends` (:360): price history of past Nifty 500 members |
| Config | `engine/config/symbol_renames.json` (29 renames plus 3 `not_joined`: SAMMAANCAP, TMPV, PIRAMALFIN), `corporate_action_overrides.json` (1 row: TVSMOTOR 2025-08-25 NOT_AN_EQUITY_ADJUSTMENT), `price_gaps_2026-12-09.json` (a record file; no code reads it) |
| Workflows | `.github/workflows/market_data.yml` (timer 19:05, cron 19:27 and 22:27 IST; a gate skips the run when the session is already published), `past_members.yml` (manual dispatch only) |

**Inputs and outputs.**

* **Inputs:**
  * NSE MCP `https://mcp.nseindia.in/bhavcopy/cm/mcp`: `get_stock_history`, `get_index_history`,
    `get_corporate_actions`, `get_index_snapshot`.
  * The universe file `engine/config/universe/nifty500.csv`.
* **Outputs on branch `market-data`:**
  * `raw/`, `adj/` and `index/` (4 indices: Nifty 50, Nifty 500, Nifty200 Momentum 30, NIFTY200 Quality 30);
  * `manifest.json` (1.4 MB);
  * `coverage_report.json`, `liquidity_screen.json`;
  * `quality_lists/index.json`;
  * `past_members/` (raw, adj and its own manifest).
* **Other branches:** the previous head is kept on `market-data-prev`, and logs go to `market-data-log`.
* **What the live manifest shows (read 12 Dec):**
  * flags: 108 symbols `SOURCE_SERIES_COLLISION`, 15 `CA_RESIDUAL_ABOVE_12PCT`, 13 `DEMERGER_UNADJUSTED`;
  * 29 symbols with `stitched_from`;
  * all 500 carry `corporate_actions.dividend_events`;
  * `dividend_pending` is empty;
  * `adjusted_status` reads "daily-use adjusted, not backtest-approved".
* **Past members** (`past_members/manifest.json`):
  * 184 symbols: 169 OK and 15 PARTIAL (ABFRL, BASF, EPIGRAL, ERIS, HDFC, JSWDULUX, JUBLPHARMA, KENNAMET,
    KIRLFER, NIITLTD, PEL, RELINFRA, SAFARI, SHILPAMED, SUNDRMFAST);
  * no entry carries `walk_rev`, so the 6C-S4 re-walk (`past_members.py:191, 260`) has not run on them yet.

**Tests.**

| Test file | Tests |
|---|---|
| `test_nse_mcp.py` | 12 |
| `test_universe_store.py` | 38 |
| `test_audit_b3_store.py` | 21 |
| `test_b6c_store.py` | 29 |
| `test_b6_renames.py` | 11 |
| `test_w3a_data_fixes.py` | 14 |
| `test_past_members.py` | 12 |
| `test_audit_a_data_fixes.py` | 21 |
| `test_net_json_retry.py` | 6 |

The tests use the recorded replies in `engine/tests/fixtures/recorded_2026_12_07/` and other fixtures.

**Live evidence.**

* market-data has 49 workflow runs in total. Recent ones: 48814721699 (dispatch, 11 Dec 21:02 IST, success),
  48943851508 and 48953204373 (late Friday crons delivered on Saturday 12 Dec at 12:22 and 14:07 IST, both green).
* past-members: run 48824150296 (11 Dec 21:52 IST, success).

**State: WORKING.** The store is complete for 2026-12-11 (coverage 500/500 in `latest.json` `pipeline_status`).

Partial points:

* The 15 PARTIAL past members wait for a manual re-walk.
* 108 symbols have source-series collision dates that cannot be fetched again (they are left as gaps).
* The 15 `CA_RESIDUAL_ABOVE_12PCT` flags are written only at `backfill.py:406`. No code reads them (not the live
  engine, not the algo engine, not the backtest), so they are information for a human only.

---

### 3A.2 Universe (Nifty 500 list, liquidity filter, classification, past members)

**What it does.**

* The universe is today's Nifty 500 list from niftyindices.com, kept as a dated file.
* Every run drops the 10% of stocks with the smallest average daily traded value over the last 6 months.
* Financial stocks are tagged as bank, NBFC, insurer or other.
* Past members (stocks that left the index) are used only by the backtest and the algo statistics.

**Where it lives.**

| File | Main functions |
|---|---|
| `engine/universe/constituents.py` | `fetch_all` (:154), `validate` (:86), `universe_status` (:193; writes the manifest `universe` block: ok / changed / stale) |
| `engine/universe/classify.py` | `build` (:117), `load_overrides` (:71) |
| `engine/universe/liquidity.py` | `screen` (:67). `WINDOW_MONTHS` 6 and `DROP_FRACTION` 0.10. The traded value is NSE's `totalTradedValue`. Known source-gap dates leave the denominator; other days without a bar count as zero |
| `engine/decision/prices.py` | `load_universe` (:54), `liquidity_screen` (:361), `universe_status_entry` (:136) |
| `engine/index_history.py` | `Membership` (:64), `build` (:199): past Nifty 500 and quality-list membership from NSE Indices press releases (`engine/config/index_membership_history.json`) |
| `engine/universe/membership_check.py` | `clip` (:64), `size_check` (:86) |
| Config | `engine/config/universe/nifty500.csv`, with `nifty500_manifest.json` (retrieved 7 Dec 2026 14:10 IST, sha256 27031da0..., 500 rows: 495 EQ, 3 RR, 2 BE), `lists_2026-12-07/` (9 lists), `classification_overrides.csv` (23 reviewed lender types), `past_members_2026-12-04.json`, `liquidity_2026-12-04.csv` (a reference only; no code reads it) |

**Inputs and outputs.**

* Financial types in `nifty500.csv`: 26 bank, 38 NBFC, 10 insurer, 24 other_financial.
* Each market-data run re-fetches the niftyindices list and compares it with the committed file. On 11 Dec 21:11
  IST it was `ok`, with the same 500 symbols. This comparison is a warning only; the engine always ranks the
  committed file.
* Live liquidity screen for 2026-12-11: 500 ranked, 50 dropped, 0 missing, **450 eligible**.

**Tests.**

| Test file | Tests |
|---|---|
| `test_universe_lists.py` | 19 |
| `test_universe_store.py` | 38 (shared with 3A.1) |
| `test_backtest_index_history.py` | 10 |
| `test_past_members.py` | 12 |

**Live evidence.** Every market-data run (classification and universe status) and every engine run (the liquidity
screen in `latest.json` `pipeline_status.sources.liquidity_screen`).

**State: WORKING.**

---

### 3A.3 Quality lists (NSE Indices quality screens, snapshots, weekly verification)

**What it does.** NSE Indices publishes four quality lists for free:

* Nifty500 Quality 50;
* NIFTY200 Quality 30;
* Midcap150 Quality 50;
* Smallcap250 Quality 50.

A stock's quality score is the number of applicable lists it is in, divided by the number of lists that apply to it.
The score runs from 0 to 1.

* The snapshot is kept as the exact downloaded bytes, with sha256 checks.
* A snapshot older than 7 months, or a file that fails its checks, gives no score. Then nothing can be bought.
* The market-data job re-checks the lists online once a week.

**Where it lives.**

* `engine/quality_lists.py`:
  * `load_snapshot` (:172): sha256, row checks, 7-month age measured from the later of the snapshot date and the
    last verification;
  * `select_snapshot` (:345), `refresh` (:412, the weekly re-fetch into `market-data/quality_lists/`);
  * `score` (:482: a stock keeps its credit when its parent list lags), `score_universe` (:513).
* Config: `engine/config/quality_lists.json` and `engine/config/quality_lists/2026-12-08/` (7 CSVs plus
  `manifest.json`, GitHub run 47993552449).

**Inputs and outputs.**

* Inputs: the niftyindices.com constituent CSVs.
* Output: `{symbol: score, members, applicable, status}` for the pipeline.
* Live status for 2026-12-11: `ok`, snapshot 2026-12-08, location `config`, `verified_on` 2026-12-09, 500 scored,
  **122 non-zero**.
* `market-data/quality_lists/index.json` holds one verification so far: 9 Dec 22:29 IST, run 48355880401,
  result UNCHANGED. There is no store snapshot yet.

**Tests.** `test_quality_lists.py` (19) and `test_quality_lists_refresh.py` (14).

**Live evidence.** Used by every engine run since Step 3B. The weekly refresh ran once (above). The next one is due
when the last verification is at least 6 days old (`REFRESH_MIN_AGE_DAYS`, `quality_lists.py:73`).

**State: WORKING.**

---

### 3A.4 Rank model (50% quality / 50% momentum, percentile ranks, gates, regime)

**What it does.** Every stock that passes the screens gets two ranks from 0 to 1:

* one for quality;
* one for momentum: the 6-month and 12-month price return, each divided by the stock's yearly volatility.

The score is half of each. The stocks are then lined up:

* ranks 1-20 are BUY;
* ranks 21-40 are HOLD;
* worse than 40 is AVOID.

A BUY becomes HOLD when any of these is true:

* the stock is below its own 200-day EMA;
* it has a red flag;
* NIFTY 50 is below its 200-day EMA (or the regime is unknown).

**Where it lives.**

* `engine/scoring.py`:
  * `vol_adjusted_return` (:111), `price_features` (:123: needs 253 bars), `regime_state` (:142);
  * `percentile_ranks` (:162: ties share the average rank), `rank_universe` (:227);
  * `WEIGHT_VARIANTS` (:96, 3 variants), `ADVERSE_EVENT_TYPES` (:89).
* The regime comes from `engine/decision/prices.py` `regime` (:323). It fails closed to UNKNOWN when the NIFTY 50
  series does not end on the data date, or misses more than 5 of the last 253 sessions.
* The EMA comes from the legacy `market_engine.ema` (`scoring.py:63`).
* Settings in `engine/config/model.json`:
  * weights 0.5 / 0.5 / 0 / 0, `top_n` 20, `hold_rank` 40, `ema_span` 200, `min_universe_for_buy` 100;
  * `quality_source` nse_quality_lists, `rank_method` percentile;
  * `financials_model` true and `min_peer_group` 5, which matter only in the legacy fundamentals mode.

**Inputs and outputs.**

* Inputs: adjusted closes from the store (`prices.symbol_prices`, :244) and the quality scores.
* Outputs: the `watchlist[]` rows (rank, score, decision, reasons, flags, components with `quality_pct` and
  `momentum_pct`).
* Live, 2026-12-11: `model.ranked_count` is in `latest.json`; the regime is RISK_ON on 535 NIFTY 50 sessions with
  0 gaps. The NSE MCP index history starts on 2024-10-07 (`store.py:284-285`).

**Tests.**

| Test file | Tests |
|---|---|
| `test_scoring_percentile.py` | 9 |
| `test_scoring_costs_tax.py` | 33 (shared with 3A.10) |
| `test_audit_b1_engine.py` | 61 |
| `test_decision_prices.py` | 14 |
| `test_peer_groups.py` (legacy D16 path) | 11 |
| `test_engine.py` (`market_engine`) | 17 |

**State: WORKING.**

Points visible in the code:

* A stock with an unadjusted demerger in its 12-month window gets the flag `DEMERGER_UNADJUSTED_REVIEW`, and its
  BUY is blocked (`prices.py:292-295`, `pipeline.py:489-491`). It is **still ranked on the price series with the
  false drop**, so its momentum is understated, and that also moves the other stocks' percentiles a little.
* The backtest does not call `rank_universe`. It has its own copy of the same arithmetic, `rank_eligible`
  (`backtest.py:456-482`), so the two copies can drift apart without a test noticing.

---

### 3A.5 Decision engine (prices, pipeline, sell rules, Today's list, latest.json 2.1, validator, live guard, sessions)

**What it does.** One run reads the store, the quality lists, the newspaper facts and the red flags. It then:

1. ranks the stocks;
2. applies the sell and buy rules to the MODEL (paper) portfolio;
3. builds "Today's list";
4. writes `website/data/latest.json` (schema 2.1).

A strict validator must pass before the file is written. There are three modes:

* **evening**: after the market-data job; it records the paper orders;
* **morning**: about 10:30 IST, during market hours; it records only red-flag exits, and the sells of a close without an evening run (D250), and runs the live-price guard;
* **weekly**: Saturday; it writes the weekly lists.

**Where it lives.**

| File | Main functions |
|---|---|
| `engine/run_daily.py` | Command line. Exit codes: 3 = no store (the old file is kept), 5 = session mismatch (fails closed), 1 = validator failed. Order of work: live guard for the morning run (:246-259), then the validator (:262), then the ledger (:282), then the side files, then `latest.json` |
| `engine/decision/pipeline.py` | `run` (:201, steps 1-10), `actions_valid_from` (:108: PRE_OPEN / MARKET_HOURS / AFTER_CLOSE), `orders_to_record` (:141), `missed_evening_run` (:172: catch-up), `_relabel` (:65: scorecard tilt), `_todays_list` (:784), `_algo_section` (:860) |
| `engine/decision/prices.py` | `PriceStore` (:77), `symbol_prices` (:244: gates STALE_PRICES, PRICE_GAPS_IN_LOOKBACK (more than 5 gaps in 253 sessions, minus proven not-traded days), CORPORATE_ACTIONS_UNVERIFIED, DEMERGER_UNADJUSTED_REVIEW, SURVEILLANCE_SERIES for BE/BZ), `store_coverage` (:307: at least 97%), `not_traded_map` (:189), `GapCounter` (:210) |
| `engine/decision/rules.py` | `decide` (:174): D22c, D22b, D22a with the D22f delay, DATA-demerger WATCH, D22d trim, D20 WATCH, D21 buy with the 25% sector cap; `process_fills` (:84), `nav` (:68), `liquidity_bucket` (:80) |
| `engine/decision/scorecard.py` | `price_call` (:27), `build` (:71), `rank_tilts` (:128): D18 expert scorecard |
| `engine/decision/todays_list.py` | `build` (:1007), `stock_blocks` (:843), `global_blocks` (:803), `check_inputs` (:540), `checks_passed` (:446: 8 pills), `publish_guard` (:756), `guard_eval` (:610), and the browser-twin helpers for holdings (:1182 onwards, used only by the test vectors) |
| `engine/decision/latest21.py` | `sanitize` (:197), `tax_constants_for` (:47), `benchmark_tri` (:78), `performance_block` (:132) |
| `engine/decision/live_quotes.py` | `fetch` (:57): NSE cm-market MCP `cm_get_stock_quote`; thresholds in `engine/config/live_guard.json` (+3.5% / -5%, 900 s, `review_by` 2027-06-11, upper-band rule off) |
| `engine/decision/calendar.py` | `is_session` (:16), `next_session` (:21), `is_week_end_session` (:29), `edition_date` (:80), `session_check` (:93: NSE MCP sessions vs the holiday list), `holiday_list_note` (:47) |
| `engine/validate_latest_json.py` | `validate` (:132), `validate_2_1` (:201), `_check_decision_gaps` (:363), `_check_algo` (:437), `_check_todays_list` (:498), `_check_live_guard` (:719). Uses `engine/jsonschema_lite.py` and `website/data/contract_latest_2_1.json` |
| `engine/decision/synthetic.py`, `engine/sources/synthetic_mcp.py` | SYNTHETIC fixtures for `--dry-run` and the tests |

**Inputs and outputs.**

* **Reads:** the `.data/` checkouts of `market-data`, `news-facts`, `news-feeds`, `filings-facts`, `redflag-archive`
  and `paper-ledger`; the SEBI, RBI and IBBI feeds (through `engine/redflags`); AMFI; and the files in
  `engine/config/*`.
* **Writes:**
  * `website/data/latest.json` on `main`;
  * on `paper-ledger`: `ledger.jsonl`, `ledger_anchor.json`, `ranks/<asof>.json` (morning and weekly runs, and
    every run on a week's last close, D250), `weekly/<asof>.json`, `algo/open_signals.json` and `paper_clock.json`;
  * the red-flag archive files.

**How the rules use the red-flag levels.**

* The flags come from `redfeed.levels_by_symbol`.
* A held stock with a CONFIRMED flag gets SELL D22c at the next open (`rules.py:241-247`).
* A held stock with a SUSPECTED flag gets WATCH D20, which blocks buys (`rules.py:323-328`).
* A top-20 stock that is not held and has any flag gets WATCH D20 (`rules.py:333-342`).
* Any flag at either level blocks a D21 buy (`rules.py:356-357`) and turns the watchlist BUY into HOLD
  (`pipeline.py:478-486`).

**Tests.**

| Test file | Tests |
|---|---|
| `test_decision_prices.py` | 14 |
| `test_decision_rules.py` | 24 |
| `test_decision_latest21.py` | 15 |
| `test_decision_faults.py` | 14 |
| `test_decision_workflows.py` | 5 |
| `test_decision_news_redflags.py` | 21 |
| `test_step4a_pipeline.py` | 39 |
| `test_audit_b1_engine.py` | 61 |
| `test_audit_b3_faults.py` | 22 |
| `test_audit_b5_todays_list.py` | 139 |
| `test_b6a_review_fixes.py` | 66 |
| `test_b3_live_guard.py` | 29 |
| `test_batch_o_sessions.py` | 10 |
| `test_wp17_pipeline.py` | 13 |
| `test_m2_reader_claude_free.py` | 26 |
| `test_website_v4.py` (Python/JS twins) | 49 |

**Live evidence.**

* daily-run has 27 runs. The real ones:
  * morning: 9 Dec, 10 Dec 10:20, 12 Dec 10:04 (manual);
  * evening: 9 Dec 22:45, 11 Dec 19:48 (run 48800883133, recorded the 20 orders), 12 Dec 12:22;
  * weekly: 12 Dec 09:12 (timer, run 48926632365; wrote `weekly/2026-12-11.json` with 20 rows in `buy_list`,
    0 in `rank_exit_list`, 4 scorecard sources).
* Failed runs: 48809360451 and 48816482014 (11 Dec, 20:34 and 21:11), both at the step "Tag the paper ledger
  (evening)". That is the AUD-A-02 case; the fix is at `pipeline.py:609-618`.

**State.**

| Part | State | Evidence |
|---|---|---|
| Pipeline, rank, sell and buy rules, validator, `latest.json` 2.1 | WORKING | The current `latest.json` and the run ids above |
| Today's list | WORKING | Built by every run. The live list is `PROVISIONAL` with 20 BUY. Every BUY row shows LIVE_PRICE NOT_CHECKED, NEWSPAPERS NOT_CHECKED and NSE_FILINGS WARN (filings PARTIAL: Corporate Actions, Financial Results and Reason For Encumbrance failed) |
| Live-price guard (batch B3) | BUILT-NOT-USED | Merged 11 Dec (#50). There has been no MARKET_HOURS morning run since then: there was no morning run on 11 Dec, and 12 Dec is a Saturday. `todays_list.live_guard` is null in the live file |
| Session check (O.3) | WORKING | `session_check` ok. `HOLIDAY_LIST_MISSING_2027` is an amber note: there is no 2027 holiday list yet |
| Expert scorecard and rank tilt (D18) | PARTIAL | Built and running (4 sources in the weekly file). No source can qualify yet: it needs 30 resolved calls |

**Defects and oddities visible in the code.**

1. **`edition_date` (`calendar.py:80-86`).** It returns today's date for Monday to Friday, even when the day is an
   NSE holiday, and the previous Friday for Saturday and Sunday. Effects:
   * The Saturday weekly run, and the late Saturday "evening" run of 12 Dec, look for Friday's facts. Today that
     gave `newspaper_reader failed: no facts file for 2026-12-11`.
   * A Saturday or Sunday paper is never looked for.
   * The scorecard window uses `d <= edition` (`pipeline.py:429`).
   * The only test (`test_decision_prices.py:108-109`) checks Saturday → Friday and a weekday.
2. **No profit alert (`rules.py:21`).** "D22e (profit alert) has no threshold in the decisions: nothing is
   emitted." No code path makes a profit-alert action.
3. **Scorecard entry price (`scorecard.py:3-4, 35-38`).** A call is priced at the **open** of the first session on
   or after the edition date. The docstring says "the paper is read before the 09:15 open". Since 9 Dec the reader
   runs at 09:30-10:30 IST (AD14), so the entry price is an open that had already passed when the call became
   known. This flatters the experts. The benchmark is the Nifty 500 **price** index (no dividends), and every
   qualifying call gives the full ±5 places (`scorecard.py:141-142`).
4. **Misleading paper-order note (`pipeline.py:576-583`).** When orders exist but were already recorded, the note
   says "no rule fired". The live file shows 20 BUY actions together with "No paper orders recorded by this evening
   run (no rule fired)".
5. **Held stocks with missing data (`rules.py:277`).** The weekly rank exit skips a held stock whose watchlist
   decision is `INSUFFICIENT_DATA`. A holding whose data stays incomplete (for example PRICE_GAPS_IN_LOOKBACK
   with fresh closes) is never rank-exited. Only the stop-loss and red-flag rules still apply to it.
6. **Silent skip when the portfolio value is unknown (`rules.py:310, 343`).** If any holding cannot be valued,
   `total` is None. Then neither TRIM nor the weekly BUY step runs, and no WATCH row says why.
7. **Slippage bucket (`rules.py:80-81`).** Liquidity ranks 201-450 are charged the 101-200 slippage rate
   (backtest flag B5).

---

### 3A.6 Algo engine (17 strategies, statuses, algo_stats.json, Algo Lab)

**What it does.** Seventeen classic trading rules run on the daily bars:

* 14 BUY rules: trend, momentum, breakout, mean reversion, pullback, volatility squeeze, volume, gap and sector
  rotation;
* 3 EXIT/avoid rules.

Each rule has a stop, an exit and a position-size rule. A BUY rule is "Passed screen (not proven)" (internal status
ACTIVE) only if its backtest after costs passes a fixed screen. The live engine publishes today's signals in
`latest.json` `algo` for the Algo Lab page. These signals are research only: since batch 6A they are not part of
Today's list. The one exception: an EXIT signal from a passed strategy blocks a BUY.

**Where it lives.**

* `engine/algo/indicators.py`: SMA, EMA, Wilder RSI and ATR, Bollinger, Donchian; the EMA comes from
  `market_engine`.
* `engine/algo/strategies.py`: `build_indicators` (:38) and the rule functions.
* `engine/algo/signals.py`: `SignalEngine` (:27).
* `engine/algo/data.py`: `AlgoData`, `trading_calendar` (:81), benchmarks.
* `engine/algo/algo_backtest.py`:
  * `simulate` (:109), `activation` (:388), `event_study` (:419), `run` (:472);
  * next-open and T+1 VWAP fills, costs, FY tax, T-bill cash, regime gate.
* `engine/algo/live.py`: `build` (:242), `update_open` (:207), `stats_staleness` (:35, `STATS_STALE_DAYS` = 10).
* `engine/algo/sizing.py`: `quantity` (:21).
* Config: `engine/config/algo.json` (rules and the activation screen) and `engine/config/algo_stats.json`.
* Workflow: `.github/workflows/algo_stats.yml` (Saturday 10:43 IST, plus manual dispatch).

**Strategies and status** (`engine/config/algo_stats.json`, `run_date` 2026-12-08, window 2022-12-22..2026-12-08,
683 symbols including 184 past members):

| Status | Strategies |
|---|---|
| ACTIVE, BUY (4) | ma_cross_20_50, ema200_rising, donchian_55, sector_rotation |
| ACTIVE, EXIT (3) | low52_breakdown, trend_break, gap_down_hold |
| INFORMATION_ONLY (10) | ma_cross_50_200, rs_momentum, breakout_52w, rsi2_pullback, rsi14_oversold, bollinger_reentry, pullback_ema50, squeeze_breakout, volume_surge, gap_up_hold |

**Inputs and outputs.**

* Inputs: the store and the screen of the rank model (only stocks that pass the liquidity screen and the price
  gates can signal).
* Live, 2026-12-11: 77 signals (57 BUY, 20 EXIT), 12 actionable BUY, 7 ACTIVE strategies.
* `paper-ledger/algo/open_signals.json`: 42 open signals, all VALID (donchian_55 29, ema200_rising 8,
  ma_cross_20_50 5), written by the evening run.

**Tests.** `test_algo.py` (31). The algo engine is also covered in `test_b6a_review_fixes.py`,
`test_audit_b5_todays_list.py` and `test_b2_rerun_stats.py`.

**State.**

| Part | State | Evidence |
|---|---|---|
| Live signals and open-signal tracking | WORKING (research only) | `algo_engine` ok in `latest.json`; `open_signals.json` on paper-ledger |
| Weekly stats re-run (`algo_stats.yml`) | BUILT-NOT-USED | The GitHub API shows **0 runs**. The 12 Dec 10:43 IST cron was not delivered by 14:04 IST |
| `algo_stats.json` | PARTIAL (dated) | `run_date` 2026-12-08; committed 9 Dec 10:21 IST (commit 3fd879f, the last commit that touched it) by `engine_sha` d4697e6, a commit that is not in `main`'s history. It is older than the 6A.1 STT tax-basis change, the B2 not-traded gap rule and the dividend rows in the store. At `STATS_STALE_DAYS` = 10 (`live.py:32`), every strategy turns "Information only" (STATS_STALE) once the data date is more than 10 days after 2026-12-08, i.e. from the 2026-12-19 close, unless the job runs first |

---

### 3A.7 Backtest (engine/backtest.py, evidence tools, verdict file, reports)

**What it does.** It replays the live rank model over about 4 years:

* past index membership and past quality lists, as they were on each date;
* fills at the next open (and at T+1 VWAP as a variant);
* NSE costs and yearly capital-gains tax;
* T-bill interest on idle cash and dividends.

It compares the result with the TRIs (total-return indices) and gives a fixed verdict against 5 criteria. An
evidence tool adds a t-statistic, a deflated Sharpe ratio, 1,000 placebo runs and a bootstrap range. It also writes
the verdict file that the site quotes.

**Where it lives.**

* `engine/backtest.py`:
  * `Data` (:214), `Engine` (:763), `decide` (:682), `run` (:1690), `verdict` (:1662);
  * `dividend_events` (:133), `dividend_gap_check` (:161);
  * `blend_curve` (:1519), `index_fund_shadow` (:1547);
  * `exchange_rate_flags` (:1341), `model_coverage` (:1653).
* `engine/research/evidence.py`: `t_stat`, `deflated_sharpe`, `block_bootstrap_ci`, `placebo_percentile`,
  `evaluate` (:228).
* `engine/research/backtest_evidence.py`: `run_placebos` (:249), `tier_check` (:279), `switch_on_test1` (:297),
  `verdict_file` (:406), `site_json` (:439).
* Config: `engine/config/backtest.json`, `index_membership_history.json`, `tbill_91d_history.json`.

**Inputs and outputs.**

* Inputs: the store (including `past_members/`), the benchmark files and `costs_tax.json`.
* Outputs:
  * the reports on branch `backtest-log`: `backtest_2026-12-04_6f83063c5c_f5a2065b.json` (Step 4),
    `backtest_2026-12-08_788d78dea7_a7476fdb.json` (W4) and `backtest_2026-12-08_8000129623_8356ac04.json`
    (final 6D.2), with `evidence_...json`, `placebo_...json` and the run logs;
  * on `main`: `engine/config/backtest_verdict.json` and `website/data/performance_evidence.json`.

**Last verdict** (`engine/config/backtest_verdict.json`, from the report above; branch `backtest-log` `fd5e0ba`;
`run_log_b2_final.txt`):

* Window 2022-12-16..2026-12-08 (3.98 years). **FAIL on C1, C2, C3.**
* Model: 10.97% a year after tax (post-tax CAGR 0.10968355), maximum drawdown -26.36%.
* NIFTY 50 TRI: 10.45% a year.
* Evidence: t-statistic 0.127, deflated Sharpe 0.1858 (370 trials), placebo percentile 26.7, 90% bootstrap range
  of the yearly excess -7.58% to +11.43%.
* Tier: PROVISIONAL_LT_10Y_NOT_PASSED. Switch-on test 1: NOT_MET.
* The audit line reads AUDIT_CONFIRMED (11 Dec 2026).
* Since MB-2 (16 Dec 2026, section 3A.17): a real-store run of the new code on the same basis gives FAIL [criteria 1, 2] (post-tax CAGR 11.10%; C2 missed by 0.04 points); it is not yet audited or published, so the verdict file above is unchanged.

**Tests.**

| Test file | Tests |
|---|---|
| `test_backtest.py` | 25 |
| `test_backtest_w4.py` | 16 |
| `test_backtest_index_history.py` | 10 |
| `test_b2_rerun_stats.py` | 23 |
| `test_b6c_money.py` | 26 |
| `test_research_kit.py` | 22 |
| `test_audit_a_data_fixes.py` | 21 |

**Live evidence.** No workflow runs the backtest. It is run by hand in a Claude session, and the report is pushed
to `backtest-log` (commit `fd5e0ba`, 11 Dec 22:02 IST).

**State: WORKING (run by hand).** Points visible in the code and config:

* **News variant.** The variant `variant_50q_40m_10news` uses a constant news score of 1.0 for every stock
  (`backtest.py:474`; flag `NEWS_VARIANT_NO_HISTORY`). It is in effect 50 quality / 40 momentum, so criterion C5
  ("3 variants within 2 points") compares only two really different weightings.
* **Exchange charge gap.** The exchange charge for 1 Apr - 30 Sep 2024 uses the 2023 rate. This is flagged
  APPROXIMATE (`costs_tax.json:56`).
* **Store status.** The store manifest says "daily-use adjusted, not backtest-approved", yet the backtest reads that
  store.

---

### 3A.8 Paper ledger, paper clock and ledger tags

**What it does.**

* **The ledger** is an append-only list of the MODEL portfolio's paper orders and fills (never Jay's holdings). It
  starts at Rs 10 lakh. Each line is hash-chained to the line before it, and an anchor file catches cut or rewritten
  lines. Orders fill at the next open after they were recorded.
* **The paper clock** marks, from its start date, the model's value next to the TRIs and the 50/50 blend. It is the
  only true out-of-sample record.
* **A daily git tag** fixes each evening's ledger head.

**Where it lives.**

* `engine/decision/ledger.py`: `Ledger` (:94), `replay` (:202), `order_id` (:198), `evening_recorded` (:88),
  `load_anchor` (:73).
* Fills: `rules.process_fills` (:84). A BUY whose cost uses an out-of-date constant is cancelled; an exit always
  fills (AUD-B-08).
* `engine/decision/paper_clock.py`: `build` (:131), `default_nav_at` (:99).
* Config: `engine/config/paper_clock.json` (`start_not_before` 2026-12-14, marks at 12 and 24 months, no research
  variants).
* `engine/ops/ledger_tag.py`: `tag` (:83).

**Inputs and outputs.**

* Branch `paper-ledger`: `ledger.jsonl` (20 ORDER events, above), `ledger_anchor.json`, `ranks/` (2026-12-04, -08,
  -09, -11), `weekly/2026-12-11.json`, `algo/open_signals.json`.
* Tags `ledger-2026-12-10` and `ledger-2026-12-11` exist.
* `latest.json` `performance.paper_clock`: status `NOT_STARTED`. It starts with the first persisted run whose data
  date is on or after 2026-12-14.

**Tests.**

| Test file | Tests |
|---|---|
| `test_audit_b3_ledger.py` | 33 |
| `test_b4_paper_clock.py` | 15 |
| `test_batch_o_ledger_tag.py` | 5 |
| `test_audit_b_f3_money.py` | 10 |
| `test_audit_a_fixes_live.py` | 19 |

**State.**

| Part | State | Evidence |
|---|---|---|
| Ledger | WORKING | The first real orders: 20 BUY orders recorded 11 Dec 19:49 IST, filling 14 Dec. No fill has happened yet, so fills, stops and trims have not run on real data |
| Ledger tag | WORKING | 2 tags. The two 11 Dec tag failures are AUD-A-02, fixed |
| Paper clock | BUILT-NOT-USED | `NOT_STARTED` until the 2026-12-14 close |

**Defect.** The live paper ledger and the paper clock credit **no dividends and no T-bill interest on idle cash**:

* `rules.nav` (:68-77) and `default_nav_at` (`paper_clock.py:99-112`) use adjusted prices only;
* `grep cash_yield|dividend engine/decision/*.py` finds only one docstring line, in `scorecard.py`.

The backtest credits both (6C-M1, 6C-M5). The clock compares this model value with TRIs that include dividends.
So the forward record is biased against the model, and it is not on the same basis as the backtest it is supposed
to confirm. I found no document that records this difference.

---

### 3A.9 Benchmarks (engine/benchmarks.py, config/benchmarks, weekly refresh)

**What it does.**

* It downloads the official NIFTY 50 TRI, NIFTY200 Momentum 30 TRI, NIFTY200 Quality 30 TRI and the NIFTY 50 price
  history from niftyindices.com, and checks them.
* It stores them with sha256 values in `engine/config/benchmarks/`.
* A weekly job may only append new rows to these files; it may never change history.

**Where it lives.**

* `engine/benchmarks.py`: `discover` (:195), `fetch_series` (:381), `validate_dir` (:482), `cmd_fetch` (:523).
* `engine/ops/benchmarks_refresh.py`: `check_file` (:100), `plan` (:156), `write` (:224). These are the
  append-only guard.
* Workflows: `benchmarks_probe.yml` (manual) and `benchmarks_weekly.yml` (Saturday 11:13 IST, added 12 Dec 00:14
  IST in #62).

**Inputs and outputs.**

* The manifest: `retrieved_at_ist` 2026-12-09 09:22:59, run 48224183747, `review_by` 2027-06-08.
* All 4 files end on **2026-12-08**. The NIFTY 50 TRI has 1,246 rows from 2021-12-01; the NIFTY 50 price file has
  1,471 rows from 2021-01-01.
* Live: `benchmark_tri` ok, 3 sessions behind.

**Tests.** `test_benchmarks.py` (14), `test_audit_b3_benchmarks.py` (9) and `test_m2_benchmarks_weekly.py` (29).

**State.**

| Part | State | Evidence |
|---|---|---|
| The files and their use by the backtest, `latest.json` and the paper clock | WORKING | Above |
| Weekly refresh | BUILT-NOT-USED | 0 runs. The 12 Dec 11:13 IST cron was not delivered by 14:04 IST |

**Oddity.** `latest21.py:36, 136, 160, 172` still say "no refresh job yet" in the stale-TRI texts, although
`benchmarks_weekly.yml` now exists.

---

### 3A.10 Costs and tax (engine/costs_tax.py, config/costs_tax.json)

**What it does.**

* It works out the rupee cost of one NSE delivery trade: STT, exchange charge, SEBI fee, stamp duty, GST, DP charge
  and assumed slippage.
* It works out the yearly capital-gains tax: STCG and LTCG rates, the exemption, cess, the order in which losses are
  set off, and the 8-year carry-forward.
* Every rate is a dated entry with a source. An entry past its end date is flagged, and the numbers it feeds are
  blocked.

**Where it lives.**

* `engine/costs_tax.py`:
  * `rate_on` (:42), `entry_end` (:65), `trade_cost` (:149);
  * `taxable_gain` (:205: STT is kept out of the tax basis);
  * `is_long_term_info` (:233), `fy_tax` (:256), `harvest_value` (:361);
  * `cash_yield_on` (:109, merged with `tbill_91d_history.json`).
* `engine/ops/expiry.py`: `report` (:124), `summary` (:156).

**What `costs_tax.json` holds** (`_reviewed_on` 2026-12-06):

| Section | Content (entry in force today; end date) |
|---|---|
| `trading_costs_equity_delivery_nse` | brokerage 0.1% of an order, Rs 5 to 20 (Groww, D249; Zerodha's 0 until 30 Dec 2026); STT 0.1% each side (valid until 2027-03-31); exchange charge, 4 dated entries: 3.45e-5 from 2021-01-01, 3.25e-5 from 2023-04-01, 2.97e-5 from 2024-10-01, 3.07e-5 from 2026-03-01; SEBI fee 1e-6 (0.5e-6 for 1 Jun 2020 - 31 Mar 2021); stamp duty 0.015% on the buyer; GST 18%; DP charge Rs 23.60 per sale with GST (Groww; Rs 15.34 before); slippage 0.05% for the top 100, 0.15% for the rest (an ASSUMPTION) |
| `capital_gains_listed_equity_and_equity_mf` | long-term after 12 months; STCG 15% before 23 Jul 2024, then 20%; LTCG 10%, then 12.5%; exemption Rs 1 lakh, then Rs 1.25 lakh from 2024-04-01 (SECONDARY); cess 4%; surcharge cap 15%; 87A rebate not allowed on these gains; 8-year carry-forward; `stt_deductible_in_capital_gains` false. All valid until 2027-03-31 |
| `other_instruments` | `ppf_rate` 7.1% (VERIFIED, the Finance Ministry's order of 31 Dec 2026, **valid until 2027-03-31**); `fd_tds_threshold_inr` Rs 50,000 general and Rs 1,00,000 senior (valid until 2027-03-31) |
| `risk_free_and_cash_yield` | 91-day T-bill: 5.5199% from 2026-09-30, then 6.1449% from 2026-12-09 (valid until 2027-03-10); the weekly history comes from `tbill_91d_history.json` |
| `index_fund_tax_shadow` | All values null (`_status` TO_FILL at step 6.9) |
| `section_map_1961_to_2025` | Section map of the old and new Income-tax Acts (SECONDARY) |

**Tests.**

| Test file | Tests |
|---|---|
| `test_scoring_costs_tax.py` | 33 |
| `test_b6c_money.py` | 26 |
| `test_batch_o_expiry.py` | 11 |
| `test_audit_b_f1_config_rules.py` | 12 |
| `test_m2_holiday_expiry.py` | 7 |
| `test_audit_b_f3_money.py` | 10 |

**Live evidence.** `latest.json` `tax_constants` publishes 19 keys resolved for 2026-12-11, and `constants_expiry`
is ok.

**State: WORKING.** The PPF rate expires 31 Mar 2027 (renewed 1 Jan 2027, #316). From 1 Apr 2027 it shows `CONSTANT_OUT_OF_DATE` until a new
dated entry is added.

---

### 3A.11 Mutual funds, FD, PPF, NPS, idle cash

**What it does.** The engine fetches the latest NAV (net asset value) of each fund listed in
`engine/config/mf_watchlist.csv`. It reads AMFI's NAVAll.txt first, falls back to MFapi.in, and marks a NAV older
than 5 days as stale.

It publishes no FD rates, no NPS figure and no idle-cash advice. The only numbers here are the PPF rate and the FD
TDS threshold in `tax_constants`. The planner does that work in the browser (website section).

**Where it lives.**

* `engine/sources/mf_nav.py`: `parse_navall` (:55), `parse_mfapi` (:107), `fetch_navs` (:124).
  `mfapi_history` (:180) is called only by the tests.
* The pipeline reaches `fetch_navs` through the legacy module (`pipeline.py:669`, `bl.fetch_navs`, re-exported by
  `build_latest.py:27`).

**Inputs and outputs.**

* `mf_watchlist.csv` holds **one** scheme: 120716 UTI Nifty 50 Index Fund - Direct - Growth.
* Live: `mf_navs` = NAV 182.6105 dated 2026-12-11, source amfi_navall; `amfi_nav` ok; `mfapi` disabled (it was
  not needed).

**Tests.** `test_mf_nav.py` (9), plus `test_build_latest.py` and `test_phase1_review.py`.

**State.**

| Part | State |
|---|---|
| MF NAV | WORKING (1 scheme) |
| FD, PPF, NPS, idle cash on the engine side | Constants only (PPF rate and FD TDS threshold); no engine logic |

---

### 3A.12 Index-fund tax shadow

**What it does.** It is a benchmark for "buy the index fund instead". It takes the TRI, takes off the fund's expense
ratio day by day, and charges the investor's capital-gains tax once at the end.

**Where it lives.** `backtest.index_fund_shadow` (`backtest.py:1547`) and `shadow_config` (:1542). The paper clock
reuses it.

**Inputs and outputs.** `costs_tax.json` `index_fund_tax_shadow.funds`: the expense ratio and exit load are null
for every index. The result is therefore `status: NOT_COMPUTED` with its reason, never zero (`backtest.py:1569-1573`).

**Tests.** In `test_b6a_review_fixes.py`, `test_b2_rerun_stats.py` and `test_b4_paper_clock.py`.

**State: BUILT-NOT-USED.** The code is done, but the inputs are not filled. B2-11: no AMC factsheet could be read
from a primary source.

---

### 3A.13 Research variants

**What it does.** These are tools for "what if" variants. None of them changes the live rules.

**Where it lives.**

* `engine/research/nse_momentum.py`: NSE's Normalised Momentum Score, the 15/45 buffer and the weight cap (step
  6.10). No file outside the tests imports it.
* `engine/research/evidence.py` and `backtest_evidence.py`: used by `backtest.py` (3A.7).
* `engine/research/filings_headline_probe.py` and `filings_headline_compare.py`: batch R probe (other section).
* `paper_clock.json` `research_variants`: `[]`.

**Tests.** `test_research_kit.py` (22).

**State: RESEARCH-ONLY.** No 6E variant runs.

---

### 3A.14 Legacy and retired code still in the repo

| File | What it is | What still uses it (evidence) |
|---|---|---|
| `engine/build_latest.py` (`SCHEMA_VERSION` 2.0, :33) | The old 2.0 builder, `build()` (:222) | Its `build()` is used only by the tests (`test_build_latest.py`, `test_wp17_pipeline.py`). Its helpers are **live**: `pipeline.py` uses `session_dates`, `load_fundamentals_files`, `load_red_flags`, `fetch_navs`, `_news_section`, `ALL_FUND_FIELDS`, `BLOCKED_FROM_CI`, `DISCLAIMER` (:243, 309, 374-379, 420, 669, 714, 759, 764); `run_daily.py:62` uses `load_holidays`, `load_mf_codes`, `load_model`, `session_dates`; `ops/schedule_guard.py`, `ops/health_report.py` and `news/feeds.py` also import it |
| `engine/market_engine.py` | v0.4 helper module (481 lines: portfolio audit, indicators, its own backtest) | Only `ema` is still used: `scoring.py:63`, `backtest.py:68`, `algo/indicators.py:32`, `algo/algo_backtest.py:93`. The rest is used only by `test_engine.py` (17 tests) |
| `engine/fundamentals.py` | Loads and validates the two fundamentals files (header-only) | `pipeline.py:32`: status `fundamentals_file` / `fundamentals_financials_file` = disabled, "header only". Also `build_latest.py` and `universe/classify.py` |
| `engine/fundamentals_probe.py`, `fundamentals_readers.py`, `fundamentals_build.py` | The Step 3A probe of free official fundamentals sources | `fundamentals_probe.yml` (pull_request plus manual; last run 48352950138 on 9 Dec 22:14 IST). Not part of the daily run |
| `engine/inputs/fundamentals.csv`, `fundamentals_financials.csv` | Header only (D3) | Read by the pipeline; they give 0 rows |
| `engine/config/watchlist.csv` | The retired 6-stock list | Default of `fundamentals.py:341` (CLI) and the tests `test_build_latest.py:138`, `test_wp17_pipeline.py:53`. Not used by the daily engine |
| `engine/intraday_probe.py` | W3.6 probe of the cm-market MCP | `intraday_probe.yml` (manual; run 48222758178 on 9 Dec 09:11 IST, success, the proof B3-1 relies on); `test_intraday_probe.py` (7) |
| Legacy D16 lender block in `scoring.py` (:84-87, :183-217) | Bank/NBFC peer-group quality | Active only with `quality_source` = fundamentals. `model.json` keeps `financials_model` true and `min_peer_group` 5, which has no effect today; `test_peer_groups.py` (11) |
| `NseMcpClient.stock_history` EQ-only filter (`nse_mcp.py:175-177`) | Drops BE/BZ bars | Used only by the legacy `build_latest.build` (:275). The live store uses `Fetcher.call` and keeps BE/BZ (`store.py:40`) |
| `SURVIVORSHIP_LIMIT` text (`backfill.py:58-65`) | Says past membership is "NOT point-in-time" | Still written into the live store manifest (`survivorship_limit`), although `index_history.py` and `past_members/` exist since W3/Step 4. The text is out of date |

---

### 3A.15 Defects and oddities found in this section (list for the gaps step)

1. `calendar.py:80-86`: `edition_date` maps Saturday and Sunday to Friday, ignores NSE holidays, and is used for the
   newspaper edition and the scorecard window (`pipeline.py:332, 429`).
2. `rules.py:21`: the D22e profit alert is never emitted.
3. `scorecard.py:3-4, 35-38`: calls are priced at the open of the edition date, an open that had already passed when
   the 09:30 reader made them known. The docstring still assumes a read before 09:15.
4. `pipeline.py:576-583`: "no rule fired" is shown when the orders were simply recorded already (seen in the live
   file).
5. `rules.py:277`: a held stock that is `INSUFFICIENT_DATA` is never rank-exited at the weekly check.
6. `rules.py:310, 343`: when one holding cannot be valued, TRIM and the weekly BUYs are skipped with no WATCH row
   explaining why.
7. `paper_clock.py:99-112` and `rules.py:68-77`: the paper ledger and clock credit no dividends and no T-bill
   interest, unlike the backtest, while the TRIs include dividends.
8. `algo_stats.json` (`run_date` 2026-12-08, `engine_sha` d4697e6 not in `main`): older than 6A.1 and B2; the weekly
   job has never run; STATS_STALE from the 2026-12-19 data date (`live.py:32`).
9. `backfill.py:406`: `CA_RESIDUAL_ABOVE_12PCT` (15 symbols) is written but read by no consumer.
10. `prices.py:292-295`: a stock with an unadjusted demerger is still ranked on a series with a false drop (only its
    BUY is blocked).
11. `backtest.py:456-482`: the backtest keeps its own copy of the ranking arithmetic, and the news variant is a
    constant (C5 is weak).
12. `latest21.py:36, 136, 160, 172`: "no refresh job yet" is out of date (`benchmarks_weekly.yml` exists). `backfill.py:58-65`:
    the survivorship text is out of date and is written to the live manifest.
13. Not run yet: `algo_stats.yml` and `benchmarks_weekly.yml` have 0 runs; the live-price guard has never run in
    market hours; the paper clock has not started; 15 past members are not re-walked.

### 3A.16 Scorecard, profit review, MF list (plan item SW-1, 16 Dec 2026, #114 `32615f9`; register D109)

* Expert scorecard (`engine/decision/scorecard.py`, G030): each call is priced at the VWAP of the first session whose 09:15 open comes after the facts file's `generated_at_ist` (traded value / raw volume x the bar's `adj_factor`; volume 0 -> typical price), the Nifty 500 leg at that session's typical price. Hit rates are null with `hit_rate_note` below 20 resolved calls (G031, `min_calls_to_show` 20). The rank tilt is an evidence step, round half-up(5 x min(1, (shrunk - 50) / 10)), capped at +/-5 (G037).
* Profit review (`engine/decision/rules.py` `profit_review`, G035): a WATCH D22e row (never an order) at the weekly check for a model holding whose net gain after charges and tax beats the 0.033%/day compound goal since entry.
* MF list (G071, G123): `engine/config/mf_watchlist.csv` 14 rows (UTI Nifty 50 + 8 NIFTY200 Momentum 30 + 5 NIFTY200 Quality 30 direct growth funds, checked in AMFI NAVAll on 16 Dec 2026); a name / plan / option guard (NAME_MISMATCH -> left out and named); weekly `tracking_diff_1y` from `engine/sources/mf_tracking.py` in benchmarks-weekly (`engine/config/benchmarks/mf_tracking.json`). Validator `_check_sw1` and contract updated.
* Tests: 15 new in `test_decision_rules.py` (2 rewritten for the new pricing), 11 new in `test_mf_nav.py`; full suite 2492 passed, 2 skipped (builder's run).
* Not yet live: the first daily run after the merge ("MF NAVs 14") and the first benchmarks-weekly (Sat 19 Dec 2026). Page parts (note, sell-review prompt, glossary) = SW-3.

### 3A.17 Backtest parity (plan item MB-2, 16 Dec 2026, #115 `4eec6a1`; register D110)

* One ranking formula (`scoring.composite_order`) for the live rank and the backtest (G045); criterion C5 compares only default vs 50/40/10 low-vol, `news_weight` NOT_TESTABLE. Overdraft pays the 91-day T-bill rate and blocks buys (G055); expired-rate flags reach every report (G062); `last_12_months_in_sample` label (G056); Sortino (G057, engine and evidence doc); three lock-in tests (G065).
* Review-by-exception (G046): `engine/config/series_review.json` (no rows yet); a CA residual above 12% without a reviewed row is excluded like an unadjusted demerger; 12 residual dates pending on the real store.
* Quality modes (G036): (a) share, (b) any list = 1, (c) count; TRI reading merges several files per index and reports the longest history (G051, information only).
* Real-store run (market-data `ca2eb870`, end 2026-12-11, window 2022-12-16..2026-12-11, report `backtest_2026-12-11_7fd263b893_879e0ee4.json`, not yet on `backtest-log`): verdict basis post-tax CAGR 11.10%, max drawdown -24.61%, Sharpe 0.373, Sortino 0.491; **FAIL [criteria 1, 2]** (main 38cbbf6 on the same data: 11.56%, FAIL [criterion 1]). Mode (b) 9.71% / -26.00% - harm, so not adopted (D82 #3; RN-1 closed as a record).
* Tests: 17 new in `test_backtest.py` (the identity test with 8 cases), 2 in `test_audit_b_f3_money.py`, 1 in `test_b2_rerun_stats.py`.
* Not done here: the independent india-backtest-auditor check and the push of the report to `backtest-log`; the PC_BACKFILL review row (MB-5); the Performance-page line and the TRI files (MB-4).

### 3A.18 Case against each BUY (plan item DH-1, 16 Dec 2026, #117 `2a4564e` + wiring #119; register D111)

* `engine/decision/case_against.py`: one or two display-only lines on every BUY row of Today's list (`todays_list.buy[].case_against`), from 8 checks in a fixed order with settings registered before use (D85): red flag or expert SELL call, results soon, stretched above the 50-day average, high volatility, NIFTY 50 near its 200-day EMA, sector crowding, momentum only, negative company news; else the fallback "Main risk: a broad market fall; stop-loss at Rs X". Each line carries its number, source and date; a check without data is listed in `case_against_skipped` with its reason, never guessed. The lines never block, size or change a BUY.
* Wiring (#119): `pipeline._case_stats` passes the store's price statistics to the list, so checks 3-4 run live; status `pipeline_status.sources.case_against_stats`; a fault there or anywhere in the case against never stops the list (the row is published without the optional field).
* Contract + validator (optional field, re-derived numbers), the Today BUY row and glossary term `case_against`; SAMPLE regenerated.
* Tests: 13 in `engine/tests/test_case_against.py`, 1 in the new `engine/tests/test_validate_latest.py`, plus #119's pipeline test.
* Not yet live: check 2 (results / board meeting within 5 sessions) has no dated source - gap G173, in NR-2; check 6's same-driver half waits for DH-5.

### 3A.19 Ledger and paper clock (plan item MB-3, 16 Dec 2026, #118 `10f415b`; register D112)

* Income in the replay (G041): `ledger.replay` derives NSE dividends per raw share held (shared helper `engine/universe/dividends.py`, the backtest's rule) and idle-cash interest at the in-force 91-day T-bill yield; never written to the ledger; missing data is flagged (`DIVIDENDS_NOT_INCLUDED`, `CASH_YIELD_NOT_SOURCED`); a fault never stops the daily run (INCOME_ERROR). Real ledger on 15 Dec 2026: income 0 so far (cash about Rs 0, no ex-date since the fills).
* Model after-tax value and switch-on tests (G047): sell charges at the mark, FY capital-gains tax with carry-forward, slab tax on dividends and interest from the dated ASSUMPTION entries `costs_tax.json` `investor_income_tax_assumption` (30%, surcharge 0); test 2 against the Momentum 30 + Quality 30 index-fund pair shadow, test 3 from a reviewed critical-bug list, the 12-month line and the 24-month sunset. The clock's shadows now start at the model's start value (they were on 100).
* Five research variants V1..V5 registered in `paper_clock.json` (G053; replays RN-2); out-of-date fills counted with a health AMBER note (G063); a SELL fill across an unadjusted demerger valued at the last pre-ex close, ESTIMATED_DEMERGER (G156).
* Tests: 13 new in `test_b4_paper_clock.py` (1 renamed), 2 in `test_audit_b3_ledger.py`, 1 in `test_b3_health_report.py`.
* Not yet live: test 2 on real data stays NOT_COMPUTED until G050 (MB-1) fills the shadow TER / exit load; page lines MB-4; the dividend totals check G064 is item MB-6.

### 3A.20 Dividend totals check (plan item MB-6, 16 Dec 2026, #121 `6ef655e`; register D113)

* One-time exact check (D82 #6 (b'), G064): the store's NSE dividend rows against each company's own declared totals for ITC, INFY and HDFCBANK in 2024 and 2025 (calendar year of the ex-date). Read 16 Dec 2026, 18:35-18:55 IST; store = market-data `ca2eb870`, manifest target 2026-12-15. Every URL, title and date read is in `engine/tests/fixtures/dividend_totals_2026_12_16/COMPANY_declared_dividends.json`.

| Stock | Year | Company dividends (type, record date = ex-date, Rs a share) | Company total | Store total | Equal | Source (the company's own) |
|---|---|---|---|---|---|---|
| ITC | 2024 | interim FY24 08 Feb 6.25; final FY24 04 Jun 7.50 | 13.75 | 13.75 | yes | itcportal.com TDS pages for the interim and final dividends 2023-24 |
| ITC | 2025 | interim FY25 12 Feb 6.50; final FY25 28 May 7.85 | 14.35 | 14.35 | yes | itcportal.com TDS pages for the interim and final dividends 2024-25 |
| INFY | 2024 | final FY24 31 May 20 + special FY24 31 May 8; interim FY25 29 Oct 21 | 49.00 | 49.00 | yes | infosys.com dividend-tax page 2023-24; board-outcome letter of 17 Oct 2024 |
| INFY | 2025 | final FY25 30 May 22; interim FY26 27 Oct 23 | 45.00 | 45.00 | yes | infosys.com dividend-tax pages 2024-25 and interim 2025-26 |
| HDFCBANK | 2024 | final FY24 10 May 19.50 | 19.50 | 19.50 | yes | board-outcome letter of 20 Apr 2024 (SEC Form 6-K exhibit) |
| HDFCBANK | 2025 | final FY25 27 Jun 22 (pre-bonus); special interim FY26 25 Jul 5 (pre-bonus); bonus 1:1 record 27 Aug 2025 after both | 27.00 | 27.00 | yes | board-outcome letter of 21 Apr 2025 and 6-K of 19 Jul 2025 (SEC exhibits) |

* Rupees a share on the record date on both sides, never converted (HDFCBANK's bonus came after both 2025 dividends); integer paise; rows read through `universe/dividends.dividend_events`. Limit: the final dividends were read from board recommendations 'subject to the AGM'; the AGM outcomes were not read (the store shows the same amounts paid).
* Test: `engine/tests/test_b6c_money.py::test_dividend_rows_equal_company_totals` (1 new). The 6C-M4 band stays on every run.

### 3A.21 Performance page and long TRI fetch (plan items MB-4, #122 `ce0dec0`, and MB-4b, #125 `5abd155`, 16 Dec 2026; register D114, D117)

* Performance page (`website/assets/app.js`, `website/data/performance_evidence.json`, `engine/config/backtest_verdict.json`, regenerated by `engine/research/backtest_evidence.py` from the audited B2 report on `backtest-log` `fd5e0ba`, numbers reproduced exactly): the verdict as it is - audited FAIL [criteria 1, 2, 3] and the newer MB-2 re-run FAIL [criteria 1, 2] as a hand-entered NOT AUDITED block copied from D110 (dropped by itself once that report is processed); `your_execution` (T+1 VWAP 10.42% against next open 10.97% a year after tax, G048); a per-year table whose years compound to the window total (G049); Sharpe and Sortino (G057 page line); the last 12 months labelled in-sample (BA-3); the paper clock with a basis column, the after-tax line, the pair shadow, `ledger_fills` and the variants table (G047 / G063 / G053 page parts); a malformed file shows 'could not be shown' and the rest renders. Glossary: `your_execution`, `per_year_returns`, `sortino`, `ledger_fills`, `research_variants`.
* MB-4b: `engine/benchmarks.py fetch --start` / `validate --start` / `merge-long` and `benchmarks_probe.yml` input `start` - TRI series only, files `<key>_long.csv` (the 5-year readers keep their file), year-chunked to today so the overlap is checked (0.01%), `merge-long` only adds; `engine/ops/benchmarks_refresh.py` now carries long files over unchanged every Saturday (it would have refused them).
* Tests: 9 new (MB-4: `test_b2_rerun_stats.py`, `test_website_v4.py` with a node vm harness, `test_benchmarks.py::test_manifest_sha_matches` lock-in), 15 new (MB-4b: `test_benchmarks.py`, `test_m2_benchmarks_weekly.py`).
* Long files on main (#127 `3d4dee7`, 16 Dec 2026; probe run 49821963127 of 20:08 IST, start 2005-04-01): `nifty50_tri_long`, `nifty200_momentum30_tri_long`, `nifty200_quality30_tri_long`, `nifty_alpha_lowvol30_tri_long`, each 2005-04-01..2026-12-16, 5,385 sessions, sha256 in the manifest; on the 5-year span each equals its 5-year file (1,249 dates, max difference 0.0%). Fix commit `d880c0f`: `algo.data.load_benchmark_dir` drops an index whose 5-year file is refused (a refused long file drops only itself); the benchmark rule checks read the 5-year files for `review_by` and 'history intact' and check each long file's own sha256. Long-history reader on main: CAGR 2005-04-01..2026-12-16 NIFTY 50 TRI 13.69%, Momentum 30 TRI 18.26%, Quality 30 TRI 16.81%, 50/50 blend 17.71% (index levels, information only).
* Not yet live: the paper-clock TRI lines stay MISSING until benchmarks-weekly appends 14-18 Dec (Sat 19 Dec 2026); test 2 / pair numbers wait for G050 (MB-1).

### 3A.22 Publish blocks (plan item SW-2, 16 Dec 2026, #123 `e45533f`; register D115)

* `peak_staircase` (G073): strict suffix maxima of the whole store with dividend / rights factors applied, a flagged series starting at its event; compact index form, 231,499 bytes for 500 symbols on the real store (cap 450,000).
* `switch_on` (G070): MET only if switch-on tests 1-3 are all MET, else NOT_MET with reasons; today NOT_MET (test 1 NOT_MET, tests 2-3 TOO_EARLY).
* `live_prices` (G074, `engine/decision/live_quotes.py`): in market hours the morning run reads a universe snapshot from NSE MCP `cm_get_equity_stocks` (paged by prefix, at most 60 calls / 90 s), falls back to `cm_get_stock_quote` for BUY and model SELL / TRIM rows, publishes only fresh quotes; the BUY guard reuses them. Parser tested on two real recorded replies (`engine/tests/fixtures/recorded_2026_12_16/`); the runner's own reply has the same shape (probe-sources run 49817772008, 16 Dec 2026 19:48 IST).
* Quality snapshots (G040): only reviewed snapshots are used; a newer store snapshot is NEW_QUALITY_SNAPSHOT_PENDING_REVIEW with health amber; UNREVIEWED fallback when the reviewed one is stale or missing; the market_data job opens no PR.
* `website/data/price_history.json` (G082 part 2): written and validated by `run_daily`, committed with latest.json by `daily_run.yml` (lead review); latest.json keeps its copy until SW-3. `playwright_check.py` serves and checks it.
* Tests: 39 new (`test_latest21.py`, `test_live_quotes.py`, `test_quality_lists_refresh.py`, `test_audit_b5_todays_list.py`, `test_decision_workflows.py`).
* Not yet live: the first market-hours morning run (gate P7, Thu 17 Dec 2026); the browser parts (SW-3).

### 3A.23 Research variants (plan item RN-2, 16 Dec 2026, #124 `a04d407`; register D116)

* One settings registry `backtest.FAMILIES` (15 settings, defaults = the model): D44 families 1-5 (NSE exact score, cadence 15/45, stops, quality gate + continuous score, alpha + low-vol), family 6 (S4 trend filter, `engine/research/trend_filter.py`), family 7 (trim to 10%; S14 'half at 1R' paper setting), `swing_atr` (S6), 6.10d / 6.10f settings; walk-forward with expanding yearly folds; the 6.12 circuit list as PROXY (`engine/research/circuit_hits.py`); the S17 grade replay, price-only (`engine/research/grade_replay.py`).
* Paper clock (`engine/decision/paper_clock.py`): V1..V5 marked from their own replays beside the model's own replay on the same dates; a fault = MISSING, the clock never stops; RUNNING from 16 Dec 2026.
* Report `backtest_2026-12-11_0d63b4775a_7325a42b.json` on `backtest-log` (`35ca36d`), NOT AUDITED: verdict basis as D110 (11.10%, FAIL [1, 2]); 133 trials; best families monthly 15/45 12.94% and quarterly 15/45 12.87%, weakest alpha low-vol 8.73% (in-sample, one 4-year path); walk-forward chained -1.74% against the model's +7.70%; 80 of 500 symbols with a PROXY circuit hit.
* Tests: 28 new (`test_b4_paper_clock.py`, `test_backtest.py`, `test_circuit_hits.py`, `test_trend_filter.py`).
* Not done here: the independent india-backtest-auditor pass (Check 2); Jay's S11 / S14 decisions; the live grade (DH-4) and the info line (DH-2).

### 3A.24 Sector trend (plan item DH-3, 16 Dec 2026, #129 `6818a05`; register D120)

* Store: `engine/universe/backfill.py` `update_sector_indices()` fetches the 17 sectoral indices named in `engine/config/sector_index_map.json` from NSE MCP `get_index_history` in the evening market-data job - a one-time back-fill (about 85 calls) at the first run, then one call per index per evening; a failure keeps yesterday's bars, logs `SECTOR_INDEX_FAILED` (a `::warning::`) and never changes the run.
* Map: 20 Nifty 500 industries, 17 with an index (Construction Materials -> Nifty Cement as the closest), 3 PROXY (median return of the member stocks); banks under Financial Services; names read from NSE's own MCP on 16 Dec 2026 (niftyindices blocked from the build sandbox).
* `engine/decision/sector_trend.py`: FALLING = close below a falling 50-session average (20-session slope), UP / FLAT otherwise, SHORT_HISTORY under 70 closes, NO_DATA without a value on the signal close; settings registered before use.
* Today's list: `todays_list.buy[].sector_trend` (tag 'against' when FALLING) on every BUY row and case-against check 9 SECTOR_AGAINST (last in the fixed order), display only; status `pipeline_status.sources.sector_trend`; validator + contract; SAMPLE rows show the tag. Recorded NSE replies in `engine/tests/fixtures/recorded_2026_12_16_sector/`.
* Tests: 16 new (`test_sector_trend.py`, `test_case_against.py`, `test_nse_mcp.py`, `test_validate_latest.py`).
* Not yet live: the back-fill (gate P8, Thu 17 Dec 2026 19:05 IST market-data run); until then each BUY row's tag is NO_DATA and check 9 is under 'Not checked today'. The family 8 sector replay and the grade use (DH-4); the chip and glossary (SW-3).

### 3A.25 Case-against order and bank sub-map (plan item DH-3b, 16 Dec 2026, #131 `40436a2`; register D121)

* Both choices delegated by Jay to the lead (16 Dec 2026, about 21:41 IST). Display only: no label, block, size, row order or count changes.
* `engine/decision/case_against.py`: checks 6-9 in a new fixed order - 6 NEGATIVE_NEWS, 7 SECTOR_AGAINST, 8 SECTOR_CROWDED, 9 MOMENTUM_ONLY (1-5 and the fallback unchanged), so stock and sector facts come first under the two-line cap; the validator takes the numbers from `CHECK_OF`; contract, SAMPLE and glossary ('nine checks') regenerated.
* Bank sub-map (G181): `bank_sub_map` in `engine/config/sector_index_map.json`, keyed by the NSE basic industry in `nifty500.csv` - Public Sector Bank -> Nifty PSU Bank, Private Sector Bank -> Nifty Private Bank, other banks -> Nifty Bank; a bank with no sub-class (5 of 26 on 7 Dec 2026) keeps Financial Services with its reason. Index names read from NSE's own MCP on 16 Dec 2026.
* `sector_trend.build(..., banks=)` and `row_view(..., symbol=)`; `pipeline._sector_trends` reads the sub-classes from the run's own universe file and each bank index in its own try; a bank index with no value on the signal close, or one not read, keeps the Financial Services view with its reason; status gains `banks` and `bank_error`. The three indices join the sector back-fill.
* Tests: 15 new (`test_case_against.py`, `test_sector_trend.py`, `test_validate_latest.py`); fresh clone `2729 passed, 2 skipped`, dry run PASS schema 2.1.
* Not yet live: the bank indices reach the store at gate P8 (Thu 17 Dec 2026 19:05 IST, 20 indices in all); until then banks show the Financial Services view with the reason.

### 3A.26 Check 2 fix batch (17 Dec 2026, #134-#141; register D122, D123)

* What it is: the fixes of the 28 issues the Check 2 audit found on 16 Dec 2026 (`plan/Audit_report.md` section 12): 27 closed (AR-D36 with #141, the Performance page block); AR-W20 recorded for DH-5 (with G180); AR-W01 split (its ticket part fixed, the planner part stays with SW-3). Seven branches, one builder each on separate files; every fix test-first (the reproducing test failed before the fix). The lead reviewed every diff and merged in the order below, each after a fresh clone of the exact tree that went to `main` (stacked in merge order) passed `python -m pytest -q` and `python engine/run_daily.py --dry-run`, and the GitHub checks were green.

| Order | Branch | PR | main sha | Issues | Fresh clone `python -m pytest -q` |
|---|---|---|---|---|---|
| 1 | `fix/check2-filings` | #135 | `72cfba3` | AR-N36, AR-N44 (+ the clock pin of `test_window_flags_stale_failed_and_empty`) | `2738 passed, 2 skipped in 525.73s (0:08:45)` |
| 2 | `fix/check2-gr3-compare` | #134 | `f925099` | AR-N38, AR-N39, AR-N40 | `2752 passed, 2 skipped in 565.72s (0:09:25)` |
| 3 | `fix/check2-daily-chain` | #136 | `6b0ad6e` | AR-E19, AR-E20, AR-W18 | `2768 passed, 2 skipped in 541.28s (0:09:01)` |
| 4 | `fix/check2-ledger` | #137 | `6c15e9a` | AR-D32, AR-D35 | `2771 passed, 2 skipped in 532.66s (0:08:52)` |
| 5 | `fix/check2-gemini` | #138 | `740f2b0` | AR-N37, AR-N41, AR-N42, AR-N43 | `2807 passed, 2 skipped in 506.68s (0:08:26)` |
| 6 | `fix/check2-website` | #139 | `0e982d8` | AR-W01 (ticket part), AR-W19, AR-W21, AR-W22, AR-G11 | `2812 passed, 2 skipped in 513.68s (0:08:33)` |
| 7 | `fix/check2-backtest` | #140 | `4f23730` | AR-D30, AR-D31, AR-D33, AR-D34, AR-D37, AR-D38 (+ the 12 series-review rows) | `2825 passed, 2 skipped in 538.19s (0:08:58)` |

* Dry run, every time: `PASS .../engine/reports/latest_dry_run.json: 142 watchlist, 1 MF NAVs, 7 news clusters, regime RISK_ON, schema 2.1: 7 actions, 5 red flags, contract OK, todays_list PROVISIONAL: 0 BUY, 20 WATCH, news PARTIAL`.
* Filings (#135): `redfeed.load_events` counts a day toward check 2's 30-day record only with Board Meetings `ok` / `quiet` and an `events` list (new test file `test_redfeed_events_coverage.py`); `filings_fetch.parse_feed` drops identical raw items before the 2,000 cap and the proof record gains `duplicates_dropped` (the P4 judge rule unchanged). `test_window_flags_stale_failed_and_empty` had turned red on main on 17 Dec 2026 because it read the real clock; its clock is now pinned.
* GR-3 compare (#134): a day counts only when the same paper is READ / PARTIAL on both sides (`counted`; `days_both_published` keeps the old count); numbers compared field by field, new buckets `numbers_one_sided` and `action_type_differs`; new `gr4_pass` block - D106 (3)'s mark over the last 5 counted weekdays, unrounded, plus the criterion `red_flags_type_differs_zero` (D123 (1)). `days_compared`, `matched`, `numbers_differ` and the three % fields changed meaning (D101 notes).
* Daily chain (#136): one `sector_trend.state_of` on the published numbers for engine and validator; `run_daily.publish_gate` drops an optional display field (sector_trend, case_against, filing_match, live_prices) with a WARNING and validates again, core errors still write nothing (D123 (2)); `price_history.json` removed before the write and on any fault, its `data_asof` checked at publish, the deletion staged by `daily_run.yml` (D123 (3)); the `build` docstring says check 7.
* Ledger (#137): `DIVIDEND_AMOUNT_UNPARSED:<sym>` for an unreadable dividend of a held stock and `model_cash_income.unparsed_count`; the income guard writes MODEL_INCOME_FAILED and INCOME_ERROR (D123 (4)); one pipeline-level fault test for the income source and the paper clock (`test_check2_ledger_guards.py`).
* Gemini (#138): the script applies the 12-word quoted-run rule and the schema length limits before it writes or shares a facts file, and writes no field outside the schema (D123 (5)); the split path keeps its real failure cause, the halves are trashed at the stop and untrashed by `restartToday`; node-vm behaviour tests of `readerTick` / `readBlock_` on a synthetic harness (`engine/tests/gs_harness/apps_script_env.js`); the import checks every manifest entry and unread block (a bad one fails only that paper; page cap 2,000). Live only once Jay re-pastes the script (`plan/Plan.md` section 4).
* Website (#139): `switchOnGate` inside `orderTicket` - no BUY quantity while `switch_on` is not MET, with 'model only, 0% real money until switch-on (D39)' (D123 (6)); `tlCaseAgainst` inside `safeCall`; a present 0 / invalid `caps.max_stock_pct` gives no quantity with its reason (null = not set); no NSE quote link for `SMPL_` symbols; glossary `position_size_hint` and `nse_quote_link` regenerated. SAMPLE mode now shows the model-only text on BUY rows (the SAMPLE `switch_on` is NOT_MET).
* Backtest (#140): the series-review exclusion starts at the residual date T, never before (D122); the 12 pending rows reviewed under D15 in `engine/config/series_review.json` - 10 CLEARED (ADANIPOWER, BBOX, CGCL, COCHINSHIP, CUPID, IRB, EASEMYTRIP, JINDWORLD, NAZARA, SHOPERSTOP; IRB's rests on the day's traded value / VWAP, 32.42 vs the 29.745 base), 2 EXCLUDE (PNBHOUSING, MAHLOG: unadjusted rights); cumulative trial inventory with `--trial-history`, floor 111 (D123 (7)); family 5 compared with the Alpha Low-Vol 30 TRI; long-history and regime closes clipped to `--end`; a live-engine agreement test and a real-engine walk-forward test.
* Re-runs after the merge: engine `4f23730`, market-data `bbf7a36` (store to 2026-12-16), `--end 2026-12-11`, `--trial-history` = the 4 earlier reports on `backtest-log`; pushed to `backtest-log` commit `1d292a0` with their run logs (`run_log_check2_mb2.txt`, `run_log_check2_rn2.txt`):

| Report | report_sha256 | Basis post-tax CAGR | Max drawdown | Sharpe | Sortino | Verdict |
|---|---|---|---|---|---|---|
| `backtest_2026-12-11_758aced727_4f237304_mb2.json` | `88b87a1c4d22e8e1e739f514ef408bb3a48adcc787040460d2ab198c899f45dd` | 11.549912% | -24.90% | 0.400 | 0.529 | FAIL [1] (C2 now passes) |
| `backtest_2026-12-11_758aced727_4f237304_rn2_families.json` | `5abb5db18158a48f42463364a5ef644366e028e8ea137d9ca048a6b07c0e8ab7` | 11.549912% | -24.90% | 0.400 | 0.529 | FAIL [1] |

* Both share inputs_sha256 `758aced7279261d5208b07642da4eb82e59bd10fe51acebea97520622a3e2ba3`. Trials: 943 with the 4 earlier reports (the MB-2 report records 920), quoted for both as a cautious upper bound (D123 (7)). The old MB-2 report `8bf1e3fc` (never pushed) and RN-2 report `dc3eba94` (`35ca36d`) are superseded. Families moved 0.0 to +2.7 points (families that hold longer moved most); family 5 9.20% vs its TRI 13.01%; walk-forward chained +2.06% vs the model's +9.09%; RN-1 mode (b) 10.47% stays below (a).
* Independent re-audit (india-backtest-auditor, fresh session, 17 Dec 2026 about 03:10 IST): AUDIT_CONFIRMED for both reports - re-runs byte-identical (71 s / 100 s); CAGR 0.11549912, max drawdown -0.24897911, Sharpe 0.400416, Sortino 0.529241, costs Rs 59,045.42, tax Rs 36,633.38 recomputed; verdict FAIL [C1] only (C1 needs 12.41%, misses by 0.86 points; C2 passes by 0.41, C3 by 0.54, C4 0.549, C5 gap 1.15); manual check M4 passes (no change before any T; 6 planted flags on real holdings signalled at T and sold at T+1's open); all 12 series-review rows supported; deflated Sharpe 0.1825 at 920 / 0.1856 at 943 trials - fails at any count; findings low only. `switch_on` test 1 stays NOT_MET (C1 fails).
* Gates read 17 Dec 2026, about 02:00 IST: P6 - the ~23:43 `filings-fetch` cron of 16 Dec never ran (no run of the workflow at all; the schedule line `13 18 * * 1-5` is right); `runner/proof.log` has 1 line (the evening fetch of 19:21 on 16 Dec, Board Meetings ok, 11 items, made before NR-2 merged, so no `events`); the Thu 17 Dec morning fetch decides P6. P4 - 1 record; the late slot of the session Thu 17 Dec is missing, reported to Jay. P2, P7, P8 come later on 17 Dec (09:40-10:20, about 10:30, 19:05).
* Follow-ups (gap rows): G211 rights issues unadjusted in the store (MB-5; also a re-audit finding), G212 `todays_list.build` case-against rules line (ready now), G213 `model_cash_income` flags not shown (SW-3), G214 tests that read the real clock (ready now).
* Page block (#141 `03035f8`, AR-D36, G200): `website/data/performance_evidence.json` `latest_rerun` names `backtest_2026-12-11_758aced727_4f237304_mb2.json` (`backtest-log` `1d292a0`, report_sha256 `88b87a1c...`), status AUDIT_CONFIRMED, FAIL [C1]; the glossary `latest_rerun` entry and the pill colour follow the audit state; tests `test_b2_rerun_stats.py::test_committed_performance_evidence_is_honest` and `test_website_v4.py` updated; fresh clone `2825 passed, 2 skipped in 531.21s`, dry run PASS 2.1, GitHub checks green.
* Not done here: Jay's re-paste of the Gemini script.

### 3A.27 Batch Q1 (17 Dec 2026, #143-#152; register D103 DONE, D124)

* What it is: six plan items built in one batch on separate branches (NF-3 follow-ups, OH-1, G214, PF-1, DH-2b, G212), then an independent read-only audit of the batch (Jay's request, 17 Dec 2026) and its three fix PRs. Every item test-first (the new test failed before the code); the lead reviewed every diff and merged in the order below after a fresh clone of the exact tree. Jay's standing yes (D83) covers the design choices (D124).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | NF-3 follow-ups (G017) | #143 | `4cb4fab` | Universe snapshot refreshed from the job's exact list bytes into `engine/config/universe/lists_2026-12-16/` (14 files, the job's record, incl. the Nifty Total Market list the job marks "failed"): industry 143 -> 195 of 500, basic industry 44 -> 63, 0 symbols added or removed, 0 conflicts, HFCL series BE -> EQ. D103 DONE (symbol master `nse_equity_symbols.json` OK 3,171 rows for a count of 3,176, 16 Dec 2026 19:01 IST, market-data `bbf7a36`, run 49808423448) |
| 2 | OH-1 CI hygiene (G097, G102, G076 install line) | #144 | `2f10350` | All 53 `uses:` in 17 workflows pinned to a 40-char SHA + tag comment; `.github/dependabot.yml` (github-actions, monthly, one group); direct-push check as the last step of job `changes`; `pip install` line for `axe-playwright-python==0.1.10` (the axe pass is OH-4); jobs that need `changes` use `!cancelled()` (lead fix) |
| 3 | G214 clock sweep | #146 | `82c9abb` | Whole suite run with the clock moved (real, +31 d, +400 d, 28 Mar 2027 23:50 IST, -60 d): 2648 passed, 2 skipped each, no red test; new guard `engine/tests/test_clock_guard.py` (AST scan for `ff.run(` without `now=`) |
| 4 | PF-1 rehearsal tools (G091, G011) | #148 | `24b5eca` | `simulate_failure` input of `daily_run.yml` (decision in `schedule_guard.simulate_decision`: manual + attempt 1 + morning only); planted step first in job `run`, before checkout; spot-check record `engine/ops/spotcheck.py` (JSON, counts only); read times DEAD (D93); the push to `daily-log` is not built (G219) |
| 5 | DH-2b order-helper data (G150, G149, G146) | #147 | `7afa3ae` | NSE tick table in `costs_tax.json` (NSE/CMTR/67133, effective 15 Apr 2025, `upper_inclusive`, `review_by` 2027-06-17); `buy[].nse_tick` from the RAW close of the last session of the month before the ORDER day; `buy[].lows_10`, `atr14`, `store_date`; optional block `month_end_closes` (60 months, cap 60,000 bytes); publish gate drops only a faulty helper block; website rounds only on the row's own tick (shape-only fix for 390 px) |
| 6 | G212 | #149 | `e623d1a` | No `rules.case_against` line when the context or a BUY row fails (the engine no longer relies on `publish_gate`) |
| 7 | Audit fix C (CI, tests) | #150 | `a0e940f` | I3 (pin tests assert the shape, not the SHA), M6 (direct-push check asks twice, 30 s apart), M7 (planted failure writes its step summary line), M8 (`fullmatch` in the spot-check validator) |
| 8 | Audit fix B (website) | #151 | `3733186` | I2 (`rowTickTable(nt, todayIst)` is null unless the list's `for_month` is the month of the day the page is used; `rowTickNote` gives the reason; paise otherwise), M5 (vectors for the 1.0 and 5.0 ticks) |
| 9 | Audit fix A (engine) | #152 | `4296b5f` | I1 (`series_cut`: `lows_10` / `atr14` start after an unadjusted-demerger or CA-residual date, skip with a short-history reason), M1 (`ATR_WINDOW` 250 bars), M4 (the published tick table is validated by itself and dropped alone), plus the case-against check 4 ATR on the same `prices.atr_window` and cut |

* Fresh clone, `python -m pytest -q` (last line) and `python engine/run_daily.py --dry-run` (every time: PASS, schema 2.1, 0 BUY, 20 WATCH): q1 (NF-3 + OH-1 stack, lead fix of `test_w6` ULTRACEMCO NAME -> EXACT) `2832 passed, 2 skipped in 530.43s`; q2 (DH-2b first build) `2847 passed, 2 skipped in 528.73s`; q3 (G214) `2834 passed, 2 skipped in 511.03s`; q4 (G214 + DH-2b round 1 + PF-1) `2873 passed, 2 skipped in 511.57s`; q5 (PF-1 rebased) `2850 passed, 2 skipped in 495.97s`; q6 (DH-2b after its second round + G212 tree, node suite 303/303) `2877 passed, 2 skipped in 516.00s`; q7 (#150 + #151) `2881 passed, 2 skipped in 498.10s` (q7: #150 + #151 stack; node 311/311); q8 (q7 + #152) `2892 passed, 2 skipped in 501.56s`.
* DH-2b review (lead): spec OK; I1 (the publish gate did not know the new optional fields), I2 (the tick table was resolved on the data date, rows on the order day) fixed in round 1; then the GitHub `website` check failed on a 390 px sideways scroll (401 / 390): round 2 shows a short source label with wrap-anywhere and the website rounds only on the row's own tick; re-review clean.
* Audit of the batch (independent, read-only, 17 Dec 2026 about 08:00-08:10 IST): Critical 0, Important 3, Minor 11, records 5; all three Important fixed (I1 #152, I2 #151, I3 #150); of the 11 Minor, 6 fixed (M1, M4 #152; M5 #151; M6, M7, M8 #150) and 5 recorded as gaps (M2 G216, M3 G218, M9 G220, M10 G221, M11 G223); `plan/Audit_report.md` section 12. Records: R1 the order-helper and month-end code has never run on the real store or with real BUY rows (every fresh dry run is the synthetic one with 0 BUY) - built and unit-tested, the first real exercise is the first live list with BUY rows; R2 the NSE tick circular could not be re-read from the session (NSE hosts refused), label [Medium-High] kept; R3 the NF-3 builder's "440 passed" was a hand-picked subset, the fresh full run is 2832 passed after the lead fix; R5 fresh lines q1-q7 above.
* Gates and live results read after the merges: not yet known when this PR merged (before 09:10 IST): P2 Gemini day 1 (09:40-10:20 + import), P4 morning fetch record, P6 events, P7 live_prices (~10:30 run) are read after 10:30 IST, reported to Jay in the batch report and recorded in the next records commit
* New gap rows G215-G225 (all low): G215 site display of the order-helper data (SW-3), G216 / G217 month-end flags, G218 the 2027 NSE holiday list before 31 Dec, G219 spot-check push, G220 clock defaults and a wider guard, G221 visible case-against skip note (Jay's call), G222 Dependabot #145, G223 theme-map effect of the G017 refresh, G224 Nifty Pharma scope, G225 case-against check 3 across a demerger cut. Open: G103 (19 lender rows, Jay and Chrome), the GitHub setting 'Require actions to be pinned to a full-length commit SHA' (Jay, Plan section 4).
* Not done here: the first live proof of the planted failure (Jay's press), the first live list with BUY rows (order helpers), the browser run of the 390 px check on #151 beyond GitHub's own `website` job.

### 3A.28 Batch Q1 wave 2 (17 Dec 2026, #154-#164; register D125-D128)

* What it is: after Jay's decisions of 17 Dec 2026 (S11 trim back to 10%, S14 algo research only, the D74 quiet window overridden for that day, D125-D127), six plan items built on separate branches under his order "keep doing the build work" (D127): OH-2, RN-5, TR-1, MB-5, OH-4 part A and DH-5; then a second independent read-only audit of #154-#160 and its fix PRs, and OH-4 part B (axe) as the last item. Every item test-first (the new test failed before the code); the lead reviewed every diff and merged one after another after a fresh clone of the exact tree and green GitHub checks. Jay's standing yes (D83) covers the design choices (D128).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | Jay's decisions (records) | #154 | `797bc49` | Register D125 (S11), D126 (S14), D127 (quiet window), D22d reworded to 10%, queue item TR-1; re-plan check 3 items |
| 2 | Third tag-pinning test | #155 | `4075a40` | `test_website_v4` compares the CI action names, not the tags (Dependabot #145 was red on it); proof with #145's diff applied: 165 passed, 1 failed before |
| 3 | OH-2 Timers and health (G108 part 1, G118, G135, G085, G008, G089, D108 (3)) | #156 | `c40d534` | `.github/scripts/outside_timer.gs` (7 daily triggers + a weekday one-off at 10:31 IST; 200 / 204 accepted; one mail a day on any other reply), run names with the trigger, `health_check.yml` inputs `trigger` / `slot`, `timer_slots` check, 10:31 reader alert slot `reader_1030`, `review/issues.jsonl` with close rules and the two backfilled 11 Dec issues, `filingsLate` timer + cron-skip gate in `filings_fetch.yml`; lead review `ebb7aab` (one daily trigger + one one-off instead of `everyMinutes(5)`, trigger-minute quota) |
| 4 | RN-5 MF review page (G155, G132, G071) | #157 | `4afa605` | `engine/research/fund_check.py` (rolling 3- / 5-year returns, fall capture), optional `mf_review` block, Planner MF review card, overlap from committed lists and Jay's own CSV in the browser; review: spec OK, I1 (index line over back-calculated history), I2 (CSV drops unreadable weights) fixed; the GitHub `website` check then failed on 3 SAMPLE badges with the real file (no `mf_review` block) - fixed: a real file never shows SAMPLE |
| 5 | TR-1 Trim back to 10% (G154) | #158 | `6a9355b` | `model.json` `trim_to_weight_pct` 10 (live, site and backtest read it), sub-one-share trim = WATCH, `f7_trim_to_10` retired, vectors TQ4-TQ6; tree = q12 plus the morning data commit only |
| 6 | MB-5 PC backfill script (G042, G211 flag-only) | #159 | `bdd86a6` | `engine/universe/pc_backfill.py` (`plan` / `apply --dry-run`, no network), every rights ex-date flagged `RIGHTS_UNADJUSTED` (no factor), ST7-7 `PC_BACKFILL` batch row rule; review: 5 Important -> flag-only ruling, all bar fields compared on overlap dates, the batch row enforced; re-review clean |
| 7 | OH-4 part A (G082 (1) and (3), size budget, G100) | #160 | `d70918b` | Size budget WARN 3.3 MB / ceiling 5.0 MB (never blocks a publish), no runner path (repo-relative `quality_source`, scrub in the publish gate, validator rule), `/data/` cache `private, no-cache`, frozen-fixture sha256 pins, `engine/config/plausibility.json` (17 bounds) |
| 8 | DH-5 Portfolio check (G152, G180, G205) | #161 | `36f8393` | Tickets' sum cut to min(capital, free cash), profile `free_cash`, caps and same-sector warning, pick vs fund overlap; review: I1 (two cap bases) and I2 (ISIN-only fund file read as 'none') fixed |
| 9 | Wave-2 audit fixes, ops (M6, M7, M9, M10) | #162 | `503c7c2` | `dispatch_` catches a fetch exception and mails it, the 10:31 comment in `health_report.py`, `collect_timer_runs` pages (100 a page, at most 5), `pc_backfill apply` backs up and restores (exit 7, 'DO NOT PUSH') |
| 10 | Wave-2 audit fixes, engine (I1, M1, M2, M4, M5) | #164 | `f3c74ee` | `publish_gate` recomputes `list_hash` after the path scrub, URLs with a path in the query survive the scrub, `--strict-size` in the CI live check, the backtest's sub-one-share trim guard, `TRIM_BELOW_ONE_SHARE` in the price-rule codes; reworded the `fund_check` and `case_against` texts that named DH-5 as planned |
| 11 | OH-4 part B axe pass (G076) | #163 | #163 `0a6aa36` (axe: 0 serious/critical on 18 page-views, axe-core 4.14.1; fresh clone q17 3043 passed, 2 skipped in 722.24s) | `website/tests/playwright_check.py` runs axe-core (WCAG 2 A / AA, serious and critical fail, the rest listed as info) on the 9 pages at both widths in Auto mode; first CI run found 4 `nested-interactive` findings (Today and Experts summaries) - fixed by placing the 'i' right after the summary |

* Fresh clone, `python -m pytest -q` (last line) and `python engine/run_daily.py --dry-run` (every time: PASS, schema 2.1, 0 BUY, 20 WATCH): q9 (#154 + #155 tree) `2892 passed, 2 skipped in 506.26s`; q10 (OH-2 + RN-5 stack, node 322/322) `2955 passed, 2 skipped in 581.15s`; q11 (main + RN-5 + TR-1, node 329/329) `2963 passed, 2 skipped in 588.64s`; q12 (#157 final, node 329/329) `2964 passed, 2 skipped in 601.93s`; q13 (#159) `2998 passed, 2 skipped in 647.16s`; q14 (#159 + #160) `3019 passed, 2 skipped in 663.19s`; q15 (#161, node 371/371) `3029 passed, 2 skipped in 639.24s`; the wave-2 stack (main `36f8393` + #162 + #164): `q16 (main 36f8393 + #162 + #164): 3038 passed, 2 skipped in 584.63s; dry run PASS, schema 2.1, 0 BUY, 20 WATCH`.
* Audit of the wave (independent, read-only, 17 Dec 2026, auditor read `main` `d70918b`): Critical 0, Important 1 (the path scrub broke `todays_list.list_hash`, so a path inside a Today's-list row would have blocked the whole list; reproduced with a probe; fixed in #164), Minor 10 (M1, M2, M4, M5 fixed in #164; M6, M7, M9, M10 in #162; M3 records lag fixed in this records PR; M8 the 10:31 alert vs the post-GR-4 import timing noted on gate GR-4, G243); `plan/Audit_report.md` section 12.
* Gates and live results read about 10:30 IST (see `plan/Plan.md` section 2): P2 Gemini day 1 ran (import 10:22 IST OK; PARTIAL - only Business Standard uploaded; the Claude edition PARTIAL too), P4 session 17 Dec OK on all three fetches (the ~23:43 cron came about 6 hours late), P6 not decided, P7 PASSED (`live_prices` PARTIAL, 497 of 500 priced, 25 calls; the morning list FINAL, 0 BUY, 20 WATCH at 10:22 IST; order helpers live on 20 rows with a tick), P8 read the same evening. The 09:30 reader task of 17 Dec published its edition (PARTIAL, Business Standard) - no usage-limit loss seen (D127).
* New gap rows G226-G244 (all low except G226, medium): G226 `reader_expected` follows the Gemini reader at GR-4, G227 NIFTY 50 constituent list, G228 fund hold / reduce rule (Jay), G229 index-list snapshot expiry, G230 quoted-CSV tokenizer, G231 young-fund proxy (waits for the TER source), G232 face-value source for rights, G233 the three conditions before a rights factor, G234 Jay's choice for the rights flag, G235 `cash_adjustments` RIGHTS vs OTHER, G236 the first real PC run's tolerance, G237 `warn_bytes` to about 2.4 MB after SW-3, G238 `no-cache` fetch in `app.js`, G239 cross-sector driver map, G240 Momentum 30 constituent list, G241 tickets' budget ignores held positions, G242 fund sectors unknown, G243 the 10:31 alert time vs the import, G244 the `model.json` source text and old `PROJECT_MASTER.md` D22(d) wording. Closed: G118, G132, G154, G100, G180, G205.
* Not done here: Jay's re-paste of `outside_timer.gs` after #162 and two weekdays of titled runs (G085), the first 10:31 alert (G008), Jay's PC backfill run (G042), his choice on the rights flag (G234), the A6 manual accessibility checklist (G076), his `@dependabot rebase` on #145 (G222), the first benchmarks-weekly after RN-5 (Sat 19 Dec 2026) and the next list's `mf_review`; the Playwright run of the RN-5 and DH-5 cards was done only by GitHub's `website` job (no Chromium in the build sessions).

## 3B. What is built - news engine, the 09:30 newspaper reader, NSE filings, headline feeds, red flags, expert calls and themes, skills

All times are IST. "Evidence" names the file, branch, commit, run or tool result each fact comes from.
Nothing here copies newspaper text; only counts, statuses, file names and company/type labels already
published by the engine appear. Sources read for this section: repo `main` at `e612b62`, branches
`news-facts`, `filings-facts`, `news-feeds`, `redflag-archive`, `daily-log` (fetched read-only on 12 Dec
2026), the live scheduled-task record (list_triggers, read-only, 12 Dec 2026), GitHub Actions run list of
`daily_run.yml`, and the synced skill files. The Claude Project docs `claude/READER_TASK_PROMPT_v2_2026-12-12.txt` (the ready "read every line" reader prompt, not yet in the live task) and `claude/HANDOVER_2026-12-12.md` were read by the lead and by the section 2 helper (copy saved for the helpers); this section's helper did not have them, so facts that come only from them are marked as such.

State words used below: **WORKING** (built and proven by a real run), **PARTIAL** (built; works only in part
or with a known gap), **BUILT-NOT-USED** (built, tested, not in the live path), **BROKEN** (should work,
does not).

### 3A.29 SW-3a + SW-3b (17 Dec 2026, #166, #167; register D129)

* What it is: the first two of four SW-3 parts, built on separate branches in parallel (separate files), each reviewed by the lead and merged on Jay's yes (17 Dec 2026 17:06 IST; auto mode had blocked the merge until then).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | SW-3b money logic (G070, G073, G074, G241) | #166 | `01fe9b9` | planner switch-on bucket, peak staircase first, SELL / TRIM live limit, budget minus held stocks; vectors PS, PSH, SL, TH; fresh clone q18 `3043 passed, 2 skipped in 525.98s`, node 399/399, dry run PASS 2.1 |
| 2 | SW-3a contract and SAMPLE (glossary, G176, G178, SW-1 note, G221) | #167 | `21cea74` | 13 glossary terms (430 -> 443), live-guard `tool` in contract + validator, SAMPLE paper clock, SAMPLE hit rates null below 20 calls, `case_against_fault`; fresh clone q19 (with #166) `3052 passed, 2 skipped in 528.40s`, node 399/399, dry run PASS 2.1 |

* Open in SW-3: SW-3c (display parts, G221 Today line, G245) and SW-3d (price-history split). Playwright cannot run in the workspace; the GitHub `website` check passed on both PRs.

### 3A.30 SW-3c + SW-3d (17 Dec 2026, #169, #170; register D130)

* What it is: the last two SW-3 parts, one builder each in turn, reviewed by the lead, merged under Jay's standing yes of 17 Dec 2026 (17:09 IST).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | SW-3c display parts + G221 line + G245 | #169 | `7b8a765` | expert rows, filing match, sector chip, 5-year monthly view, cash-income line, momentum words, case-against fault line, sell-limit tick on every live price; browser BUY-row scenario; fresh clone q20 `3060 passed, 2 skipped in 525.04s`, node 420/420; one CI fix (SAMPLE symbols get no NSE link by rule) |
| 2 | SW-3d price_history.json split, no-cache, size budget | #170 | `11747df` | latest.json without its price-history copy (dry run 659,071 -> 400,482 bytes), side file paired by data_asof + generated_at_ist, `no-cache`, warn 2.4 MB; fresh clone q21 `3061 passed, 2 skipped in 530.00s`, node 427/427 |

* Open SW-3 tail: G030, G035, G072, G075. Live proof: the next daily run's file size and the page reading the side file.

### 3A.31 DH-4 setup grade (17 Dec 2026, #172; register D131)

* What it is: plan item DH-4 (S16 part 5, S17 of D85), one builder, reviewed by the lead, merged on Jay's explicit yes (D85 overrides the standing yes for this item). Gate P8 passed the same evening (20 sectoral indices in the store).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | DH-4 setup grade | #172 | `9b6e1ed` | `setup_grade.py` (five fixed checks, A+ / B / WATCH / INCOMPLETE, display only), ledger tag, A+ / B / WATCH split, replay check (2) + family 8 ignore / half / skip, ticket halving switch OFF, G225 cut, G182 probe; fresh clone `3089 passed, 2 skipped in 541.95s`, node 435/435, dry run PASS schema 2.1; GitHub checks green |

* G182 probe (run 50113036651, 17 Dec 2026 about 22:53 IST): 9 groups keep their index; Auto 0.35, Healthcare 0.45, IT 0.40 are PROXY candidates; 7 index CSVs not found (G246). Map unchanged until the full check.
* Live proof: the first list with BUY rows. Until about 18 Jan 2027 most rows read 'INCOMPLETE - results date data missing' (D131 (1)). Open: G246-G250.

### 3A.32 SW-3 tail (17 Dec 2026, #174; register D132)

* What it is: the last four SW-3 rows, one builder, reviewed by the lead, merged on green fresh-clone and GitHub checks (standing yes D83). SW-3 is now fully built (#166, #167, #169, #170, #174).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | SW-3 tail | #174 | `0e8df8a` | G030 glossary and Learn module 9: VWAP of the first session after publication, Nifty 500 leg at (H+L+C)/3; G035 'Review this profit' on My Portfolio (`wealth_core.profitReview` = `rules.profit_review`, goal from `latest.json` `sell_rules.profit_review_goal_daily_pct`, vectors PR1-PR9); G072 weight and TRIM per stock (`portfolioTotals` groups lots, `trimLots` FIFO, one ticket, vectors TL1-TL5); G075 `data-term` on every input and select, formula on all 460 terms; fresh clone `3093 passed, 2 skipped in 536.95s`, node 450/450, dry run PASS schema 2.1 (0 BUY, 20 WATCH); GitHub checks green |

* Choices (D132): the browser prompt runs every day, the engine row weekly [Medium - Jay may want weekly]; buy charges at today's rates in the browser (PR4 tolerance Rs 0.25) [Medium]; all lots = one demat (no demat column); an unpriced lot or a demerger check stops the TRIM check for the whole stock [High]; buttons are not counted as options for the 'i' [Medium].
* G251 DONE 18 Dec 2026 (#178 `14df167`, section 3A.34). Live proof: the next list carries `profit_review_goal_daily_pct`.

### 3A.33 G246 sector-map check and map change (17 Dec 2026, #176, #177 `79cf864`; register D133)

* What it is: the DH-4 follow-up G246, built by the lead, merged on green fresh-clone and GitHub checks; the map PR on Jay's explicit yes (D85, "Merge whatever is required", 17 Dec 2026 about 23:52 IST).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | G246 links | #176 | `be4fc9d` | `sector_map_check.py`: the 7 indices use the 'Index Constituent' link read from their own niftyindices page (e.g. `ind_niftyCapitalGoods_list.csv`, `ind_niftyfinancelist.csv`); a failed link -> the page is read once on the runner; tests 2 new. Fresh clone: 3095 passed, 2 skipped; dry run PASS, schema 2.1 |
| 2 | G246 map | #177 | `79cf864` | `sector_index_map.json`: Auto, Financial Services, Healthcare, IT -> PROXY (index null, basis names run 50125640617, share and old index); `sector_trend.RULE` text; glossary illustration (Nifty Metal); sample file regenerated; tests 2 new, bank tests pinned to the old FS row |

* Probe run 50125640617 (17 Dec 2026 about 23:54 IST): all 20 indices read; shares in D133 (2).
* Live proof: the next evening run fetches 13 sector indices + 3 bank indices; BUY rows in the four industries show kind PROXY.

### 3A.34 G251 expert-call 'tracked from' text (18 Dec 2026, #178 `14df167`; register Dec10)

* What it is: the SW-3 tail follow-up G251, built by the lead; merged on green fresh-clone and GitHub checks with Jay's yes (18 Dec 2026 about 00:51 IST).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | G251 | #178 | `14df167` | `newsfeed.entry_session(doc, holidays)` = `scorecard.first_session_after_publication` on the NSE calendar; `tracked_from` 'VWAP of <date>, the first session after publication' (was 'next open <date>'); `views_for_day(doc, holidays)` in both pipeline calls; sample regenerated (4 rows); contract unchanged; tests 3 new. Fresh clone: 3100 passed, 2 skipped in 781.52s; dry run PASS, schema 2.1 |

* Live proof: the next list with a resolved expert call reads 'VWAP of <T+1>'.

### 3A.35 G248 grade chip in the browser and G250 evidence run with the families (18 Dec 2026, #180, #181; register D134)

* What it is: the two DH-4 follow-ups, built by the lead; G250 checked by an independent india-backtest-auditor pass in a fresh session; merged on green fresh-clone and GitHub checks with Jay's yes (18 Dec 2026 about 03:58 IST).

| Order | Item | PR | main sha | What |
|---|---|---|---|---|
| 1 | G248 | #180 | `c8c7da1` | `playwright_check.py`: every SAMPLE BUY row's grade chip checked against the file (label, colour class, term, 'Information only'); SAMPLE covers all four grades; `test_g248_grade_chip.py` (4, failed before). Fresh clone `3104 passed, 2 skipped in 551.23s`; dry run PASS schema 2.1; GitHub `website` job green |
| 2 | G250 | #181 | `835dcbd` | `performance_evidence.json` + `backtest_verdict.json` from the families report (D134); `latest_rerun` removed; SAMPLE honesty line regenerated; page test loads the real WealthCore. Fresh clone of the stacked tree (#180 + #181) `3104 passed, 2 skipped in 535.32s`; dry run PASS schema 2.1; GitHub checks green |

* Run (sandbox, 18 Dec 2026 about 03:25-03:35 IST): engine `d30661f`, market-data `9850781`, `--end 2026-12-11 --families --grid full`, 6 history reports; backtest 2m17s, evidence with 1,000 placebos (2 workers) 1m22s; files on `backtest-log` `d519253` (`backtest_2026-12-11_72ce284aea_d30661fb_g250_families.json`, report_sha256 `4992659356e94d39527540f532bd9160cec8cda9063c04b3f690dab0095d8736`, inputs_sha256 `72ce284aea49...`).
* Numbers: post-tax CAGR 11.549912%, max drawdown -24.897911%, Sharpe 0.400, Sortino 0.529 (equal to the audited MB-2 re-run); NIFTY 50 TRI 10.41%; FAIL [C1]; t 0.207, deflated Sharpe 0.1695 at 1,068 trials, placebo percentile 31.7, bootstrap 90% -7.01% to 11.71%; tier PROVISIONAL_LT_10Y_NOT_PASSED; switch-on test 1 NOT_MET; your execution (T+1 VWAP) 10.31% a year after tax.
* Grade split (family 8 replay, closed round trips after costs, pre-tax per trade): A+ 34 trades, win 41.2%, PF 1.56, average 2.75%; B 78, 37.2%, 1.39, 4.83%; WATCH 70, 34.3%, 1.39, 3.74%; INCOMPLETE 0. Price-only grade (RN-2 basis) kept in the report: A+ 90 (PF 1.53), B 78 (1.15), WATCH 14. Family 8: half 12.59% (+1.04 points), skip 10.14% (-1.41) - research only.
* Independent audit (india-backtest-auditor, 18 Dec 2026 about 03:45 IST): AUDIT_CONFIRMED - re-run byte-identical (2m25s), every metric and criterion recomputed (C1 needs 12.41%; C2-C5 pass), evidence recomputed from the curves, grade split recomputed from its own replay of the 205 buys, sector check look-ahead 0 of 101, all 4 family 8 runs counted in the trials. Findings: G252 (missing sector reading counts as weak), G247 (PROXY members), D134 note (inputs moved by D125 / TR-1), G254 (low). Not checked: M10, M11.
* Live proof: none needed (research file and page); the next Vercel deploy shows the split on the Performance page.

### 3A.36 Jay's fast track and batch A (18 Dec 2026, #183-#187; register D135, D136)

* Fast track (#183 `3143758`, D135, Jay 18 Dec 2026 about 04:37 / 04:45 IST): gates P3, P4 and P5 are 3 days each (reader_compare 3 counted weekdays, fully read on all 3; filings proof 3 sessions; daily chain 3 weekdays). Fresh clone `3105 passed, 2 skipped`.
* Batch A: four builders on separate branches (one sub-agent each, test-first), lead review of every diff, merged on Jay's yes (18 Dec 2026 about 06:44 IST) one after another; each merged tree tested in a fresh clone (stacks tested before the update-branch merges; the updated branches were byte-identical to the tested trees).

| Order | Item | PR | main sha | What | Fresh clone |
|---|---|---|---|---|---|
| 1 | OH-3 (G098) | #184 | `d29880d` | `build_latest.py`, `watchlist.csv` retired; helpers to `decision/calendar.py`, `loaders.py`; `test_no_legacy_imports.py`; dry run byte-identical | `3100 passed, 2 skipped in 593.00s` |
| 2 | OH-5 (G067, G086, G127, G129) | #185 | `648539a` | R1 evidence per algo strategy (100 placebos, 1,085 trials, Algo Lab column); weekly jobs chained to the weekly run + same-day gate; exact excess fallback; repo-relative benchmarks dir | stack OH-3 + OH-5 `3111 passed, 2 skipped in 561.61s` |
| 3 | RN-6 (G077) | #186 | `dd0e436` | per-demat FIFO lots (`account` column), set-off, Feb-Mar harvest preview, idle cash FD vs liquid vs arbitrage after tax; Act 2025 constants (s.90(7), s.98, s.108, s.111, s.198, read 18 Dec 2026; lead spot-checked s.98 and s.198); lead follow-up: the two keys in latest21 `TAX_KEYS` (optional) | stack + RN-6 `3116 passed, 2 skipped in 544.82s`, node 471/471 |
| 4 | NR-1 (G015, G130, G131, G148) | #187 | `75df22c` | web-article terms + robots gate (fail closed), `web_articles.yml` unscheduled (no site ALLOWS), feed terms records, `web-facts` no-deploy, CLAUDE.md rule 3; G148 probe failed (DH-6 closed); lead fix: FT placeholder path tripped the secret scan (AADHAAR_LIKE) | first run `1 failed, 3133 passed` (secret scan) -> after the fix `3134 passed, 2 skipped in 553.52s` |

* Dry run every time: `PASS ... schema 2.1: 7 actions, 5 red flags, contract OK, todays_list FINAL: 0 BUY, 20 WATCH, news PARTIAL`. GitHub checks green on every merged head.
* Open: G086 live proof (gate P9, Sat 19 Dec weekly run); `algo_stats.json` gets its first `evidence` then; G255 (Jay: Google News feeds against news.google.com robots.txt), G256 (web facts into the engine when a site allows), G257 (six terms pages unread); PROJECT_MASTER.md lines 238, 254, 266, 824-825 still describe the old builder (an old record; a plan file wins).


### 3A.37 Batch B and the gate reads of Fri 18 Dec 2026 (#189-#192; register D137)

| Order | Item | PR | main sha | What | Fresh clone |
|---|---|---|---|---|---|
| 1 | RN-4 (G177, G179, G144 part, G079 part) | #189 | `bfa7646` | honest numbers: paper-clock reason, long TRI entries skipped live, costs labels + cost-drag line, rolling 5-year gap + per-regime table (MISSING until data); lead fix: glossary generator = glossary.json | `3155 passed, 2 skipped` |
| 2 | Small follow-ups (G244, G235, G224) | #190 | `64112d6` | `sell_rules.source` cites register rows; rights typed OTHER seen as cash events (fail closed); Nifty Pharma scope read | `3155 passed, 2 skipped` (not deployed: Vercel daily cap) |
| 3 | NR-3 (G022, G175) | #192 | `028e0bf` | `surveillance_series` on latest.json (pipeline hookup added by the lead), WATCH note, masked Board Meetings shapes; ASM files dropped (forbidden route) | `3170 passed, 2 skipped in 689.48s` |
| 4 | Vercel main only (G260) | #191 | `acd0ac5` | `"**": false` in `git.deploymentEnabled` | stack main + #191 `3170 passed, 2 skipped in 1579.02s` |

* Dry run every time: `PASS ... schema 2.1: 7 actions, 5 red flags, contract OK, todays_list FINAL: 0 BUY, 20 WATCH, news PARTIAL`.
* Gate reads 18 Dec 2026 about 12:45 IST: the morning list deployed (8558a01, Vercel READY; FINAL, 0 BUY, 20 WATCH, RISK_ON); **P4** 2 of 3 (18 Dec: evening, late, morning fetches OK); **P6 PASSED** (PARKHOSPS 22 Dec parsed); **P3** Gemini read 0 pages (Google 503, G258), 17 Dec fails the mark (G259) -> RU-1 built now, dates moved (D137 (6)); `sector_trend` stale on the list: 1 of 20 sectors without a value (Diversified: 1 member stock, 3 needed for a PROXY trend) - display only, check 7 says so.

### 3A.38 Batch C and D (18 Dec 2026, #194-#202; register D138-D141)

| Order | Item | PR | main sha | What | Fresh clone |
|---|---|---|---|---|---|
| 1 | RU-1 (G258, G259 part, G005 code, G113) | #194 | `385a46c` | Gemini reader: a busy Google answer waits 0 / 10 / 15 min; the 09:15 IST missing-paper e-mail; printed page numbers | fresh clone or tested stack, GitHub green |
| 2 | RN-3 (G068, G153, G164, G165, G220 with MB-1) | #195 | `a426899` | per-strategy paper sub-ledgers, losing-streak alarm (watch only), Turtle 50/20 and half-at-1R research settings | fresh clone or tested stack, GitHub green |
| 3 | MG-2 (G114) | #196 | `9053c06` | market context block (index P/E, P/B, yield, VIX, breadth), display only | stack main + MG-2 + MB-1 + PF-2 `3281 passed, 2 skipped` |
| 4 | MB-1 (G061, G059, G060, G174, G051, G227, G240, G220; G058, G057 part) | #197 | `a16cc37` | cost constants, one minimum order for the ledger and the backtest, MQVL TRI, NIFTY 50 / Momentum 30 lists | same stack |
| 5 | PF-2 (G230; G080 part) | #198 | `63591b6` | broker export import in the browser, shared CSV tokenizer | same stack |
| 6 | Reader plan A (D138) | #199 | `c5e7daf` | image-first kept; GEMINI_MODEL, optional THINKING_LEVEL, continued-article rule, page_log | `3284 passed, 2 skipped` |
| 7 | WEB-1 (pages for RN-3, MG-2, G057, MG-1 guide) | #200 | `495cde6` | Algo Lab sub-ledgers / streak / scale-out, market context card, rolling 3-year line, Learn morning guide | fresh clone of main `f7a287d`: `3345 passed, 2 skipped` |
| 8 | MB-1b (G079, G253, G254, G229, G231; G050 part) | #201 | `7460e74` | scorecard TRI-relative, variant table, regime series, four 6.11 TRIs, 12 TERs, PROXY line, snapshot choice; lead fix: live G229 wiring; 'Jay's exact rule' | same stack |
| 9 | MG-1 (G081 part 2, G113 engine) | #202 | `f7a287d` | latest.json history on an orphan branch (about 257 kB a gz copy); printed page labels; lead fix: validator + site accept `p.N (printed)` | same stack |

* Dry run every time: validator PASS, schema 2.1.
* Builder results before the lead's merges: MB-1b `3304 passed, 2 skipped`; WEB-1 `3289 passed, 2 skipped`, Playwright 36 views, axe 0 serious; node 487/487.
* Jay's decisions the same day: D138 (reader image-first, option A) and D140 (Claude 09:30 reader cut to red flags + stock calls until GR-4; his paste pending).
* Open from these items: G261-G267 (`plan/Gaps_list.md`), website PR 2 (G266), Jay's RU-1 paste and D140 paste before Mon 21.

### 3A.39 Records batch E (18 Dec 2026; NR-4, MG-4, G222 #206; register D143)

| Order | Item | PR | main sha | What | Fresh clone |
|---|---|---|---|---|---|
| 1 | G222 | #206 | `ea68110` | upload-artifact v7.0.2 / download-artifact v8.0.2 pins (replaces Dependabot #145, closed unmerged); `benchmarks_weekly` run 50333865059 green, guard step included | GitHub green |
| 2 | NR-4 (G014) | records PR | - | after 6 Jan 2027 the papers come from the Gemini reader (D93); register R.4 note | records PR checks |
| 3 | MG-4 (G104 builds; V028 / V029) | records PR | - | desk study `plan/Future_development.md` section 14: 10 ideas, 3 adopted (G268-G270), 7 rejected | records PR checks |

* No engine or website code changed in the records PR; the CSV wording for V022 / V028 / V029 stays with PF-3.


### 3A.40 Delegated choices G255, G234, G252 (19 Dec 2026, #209, #210, records PR; register D144)

* What it is: Jay delegated three open choices to the lead (19 Dec 2026 about 13:34 IST). Lead's choices: G255 (a), G234 (a), G252 (b). Two builders on separate branches, one sub-agent each, test-first; the lead reviewed every diff; an independent india-backtest-auditor pass for the evidence re-run; merged on green fresh clones and GitHub checks (standing yes D83 and Jay's message).

| Order | Item | PR | main sha | What | Fresh clone |
|---|---|---|---|---|---|
| 1 | G255 (a) | #209 | `667eb37` | `gnews_bs`, `gnews_fe`, `gnews_mc` to `dropped_feeds`; `load_config` refuses news.google.com and non-direct routes; dead `google_news` route code removed; GNEWS_* probes removed; filings headline probe unscheduled (Google News part SKIPPED_FORBIDS); status, subtitle and `web_sources.json` corrected. Daily-chain change, merged before Mon 21 Dec 09:15 IST | `3363 passed, 2 skipped in 640.29s`; dry run PASS schema 2.1 |
| 2 | G252 (b) | #210 | `245be75` | `split(include=)` + `sector_checked`; report keys `split_sector_checked`, `grade_counts_sector_checked`, `sector_missing_buys`; evidence sub-block `sector_checked` with the sector-mix caveat; page table `perfGradeSplitSectorChecked`; glossary; page files from the re-run; SAMPLE honesty line; test pins | `3376 passed, 2 skipped in 598.33s`; dry run PASS schema 2.1; node 487/487 |

* Evidence re-run (sandbox, 19 Dec 2026): engine 84e73b6 (main 1f19b46 + G252 (b); this commit is not on GitHub - API 422, AR-G15; the merged commit `245be75` (#210) reproduces the report exactly, only store sha, engine_commit and run_id differ, Check 3 re-run on `245be75` + market-data `7ee4c3e`: a later auditor checks `245be75`; recorded by the Batch H records, D146 (9)), market-data `9850781`, `--end 2026-12-11 --families --grid full`, 7 history reports, `--algo-stats engine/config/algo_stats.json`; backtest 2m24s, evidence with 1,000 placebos 1m12s; files on `backtest-log` `e460d22` (`backtest_2026-12-11_a26dca5bfc_84e73b67_g252.json`, report_sha256 `5ee8c49a...`).
* Numbers: post-tax CAGR 10.68% (G250 page: 11.55%), max drawdown -24.17%, Sharpe 0.350, Sortino 0.461; NIFTY 50 TRI 10.41%; FAIL [C1, C2]; trials 1,369, deflated Sharpe 0.1025, placebo percentile 22.4, bootstrap 90% -8.87% to 10.24%; switch-on test 1 NOT_MET; your execution (T+1 VWAP) 9.33% a year after tax.
* Grade split: main (a missing sector reading counts as weak) A+ 34 / B 77 / WATCH 73 closed trades; buys with a real sector check only: A+ 34 (win 41%, PF 1.51, +2.74%), B 47 (PF 0.76, -0.77%), WATCH 26 (too few trades); 77 of 203 buys left out.
* Independent audit (india-backtest-auditor, fresh clone, 19 Dec 2026): AUDIT_CONFIRMED - exact re-run byte-identical; CAGR, drawdown, criteria, trials, deflated Sharpe, placebo and both splits recomputed; look-ahead 0 of 203. The move from 11.55% is G174 (MB-1 #197 `a16cc37`: no buy below one share; 2 tiny buys removed, 205 -> 203; with that guard off the auditor got 11.5495% FAIL [1]); the new cost entries move it about 0.0004 points; the regime gate is unchanged. Findings: the left-out buys are mostly sectors whose index starts late (five on 15 Jun 2026; 28 Capital Goods, 16 FMCG), so the second table also differs in sector mix (caveat added to the page and the docstring); C2 is fragile (misses by 0.47 points; median placebo CAGR 13.70% above the model's). Not checked: M3, M6 (store unchanged since the 18 Dec audit).
* Open: `PROJECT_MASTER.md` and `RESEARCH_UPGRADE_SPEC.md` still mention the Google News route (old records); `algo_stats.json` names the G250 report until the next weekly algo-stats run; the G266 row (#208) still needs its records (done by the Batch G records PR, 3A.41).

### 3A.41 Website PR 2 - the MB-1b evidence blocks on the site (18-19 Dec 2026, #208 `949ff46`; register D145 (4))

* What it is: Plan item 17 / G266 (G079, G253 page parts). Display only; no engine, contract, CSP or latest.json change. One builder on branch `web-pr2-g266`, skill india-wealth-dashboard, privacy checklist run; merged 19 Dec 2026 about 00:50 IST on green GitHub checks (PR run 50364963761, push run 50370145831). Its records were added by the Batch G records PR.
* Where each block renders (MISSING with the engine's reason when absent, null or not ok; each wrapped in `safeHtml`): Performance `perfRolling5y` (worst rolling 5-year gap; MISSING today: 48 months of history, 5 years needed), `perfPerRegime`, `perfFamily8` (G253 page part, after the grade split), `perfVariantTable` (16 rows, `not_run` shown), `perfRiskControls` ('risk control, not an edge'), `perfFactorTris` (6 factor TRIs; source as plain text); Experts `scoreTriRelative` (3 / 6 / 12 months vs NIFTY 50 TRI; no number below `min_calls`); Planner `mfListsSnapshot` and the PROXY line with its TER source (`.proxyline`).
* Also: 11 glossary terms via `make_glossary.py`, `rolling_return` text updated; SAMPLE: fictional `tri_relative` rows and a fictional TER for the young fund; tests `engine/tests/test_website_pr2_g266.py` (10) and the new texts in `website/tests/playwright_check.py`.
* Check 3 (auditor W, 19 Dec 2026): every block checked against `website/data/performance_evidence.json` and the engine field names; node 487/487, Playwright 36 page views, axe 0 serious / critical. Notes: the lists snapshot shows only once MF holdings rows are loaded; the main tree after #208-#211 passes `3376 passed, 2 skipped` (Batch F recorded no fresh-clone count of its own).

### 3A.42 Batch G - gate reads of Sat 19 Dec 2026 and Check 3 (records PR; register D145)

| Part | What was read | Result |
|---|---|---|
| Gate P9 (G086) | weekly daily-runs 50439071257, 50471936795; algo-stats 50439248792, 50471966342; benchmarks-weekly 50439248826, 50471966343, 50479119897 | algo-stats once (second gated out); benchmarks-weekly three times - the third (commit 276b973, 16:31 IST) came after the Check 3 clone (gate key unchanged when no new rows; AR-O31) - not passed in full; fix before Sat 26 Dec |
| Gemini Saturday read (D142 (1)) | gemini-import 50457502271, reader-compare 50457547547 | PARTIAL: Mint, BS read; FE, ET failed on Google 503 (G258); 178 items on news-facts `gemini/2026-12-19/`; morning run not dispatched; day not counted |
| Market data Fri 18 Dec | market-data 50305585000, 50338671935, 50361168257, 50386696955 | all four slots VERIFY-FAILED on one out-of-window spot check (AR-D39); no Fri 18 Dec evening run; health RED; the weekly run then used the unverified store (AR-O30) |
| Check 3 (D46) | four independent auditors, fresh clones of `1c77e0f` | `3376 passed, 2 skipped in 647.91s`; dry run PASS schema 2.1; node 487/487; Playwright + axe PASS; #210 re-run identical; 20 new audit rows (2 high, 3 medium, 15 low), gaps G271-G283; no critical |

* No code changed in Batch G (Jay: fix nothing in this chat). Fixes = Batch H.
* Live reads in the Check 3 row, results recorded in D145 (3): Jay's PF-1 press - not done yet (both manual morning dispatches since #148, 49978952965 on 17 Dec and 50223328690 on 18 Dec, had the 'Planted failure (PF-1 rehearsal)' step skipped; it must be pressed on Mon 21, Tue 22 or Wed 23 Dec at about 09:20 IST, before P5 starts Thu 24); the MB-5 PC run - not done (market-data-log `coverage_report.json` `pc_backfill.rows` empty); the RN-5 card - renders the real `mf_tracking.json` (14 funds, computed 19 Dec 2026) through the page code, not yet on a published list; one fund recomputed by hand from the raw sources: UTI Nifty 50 Index Fund - Direct Plan - Growth (120716), MFapi NAV 180.37140 -> 181.24310 = +0.48%, NIFTY 50 TRI 38860.78 -> 39126.47 (`nifty50_tri.csv`) = +0.68%, gap -0.20 points - the file holds 0.48, 0.68, -0.20. Audit R1 moved to Mon 21 Dec (Plan re-plan check (6)). Check 5 re-reads all of them against the live runs.

### 3A.43 Batch H - the Check 3 fixes (20 Dec 2026, #213-#226 and the records PR; register D146)

* What it is: Jay's ask of 20 Dec 2026 about 02:29 IST - fix every open Check 3 row (wave 1: G271 and G272, the daily chain, by Mon 21 Dec 09:15 IST; wave 2: the rest, G261-G264, G267, G086 before Sat 26 Dec), G273 left for GR-4, then one records PR. One sub-agent per branch, separate files in parallel; the lead reviewed every diff (four lead fixes); squash merges on green GitHub checks and green fresh clones (standing yes D83).

| Order | Gap (audit row) | PR | main sha | What was built | Gate |
|---|---|---|---|---|---|
| 1 | G271 (AR-D39) | #214 | `6824a74` | spot checks draw only bars on / after the target session minus 54 months; None / unreadable = UNVERIFIABLE + a seeded replacement draw (at most 10); fail above 20% unverifiable (SPOT_CHECK_UNVERIFIABLE, exit 4); real price difference (0.005) still fails; `spot_checks_unverifiable`, `spot_checks_window_from` | fresh clone of the branch `3383 passed, 2 skipped in 1112.99s`; dry run PASS schema 2.1 |
| 2 | G272 (AR-O30) | #222 | `62bb883` | `engine/ops/store_verify.py`; morning / weekly runs fall back to `market-data-prev` (note STORE_FALLBACK_PREV) or set `no_new_buys` STORE_NOT_VERIFIED; algo-stats skips on an unverified store; `pipeline.py` `store_check=`; run ids shortened in public text | fresh clone main `6824a74` + #222 `3412 passed, 2 skipped in 996.60s`; dry run PASS 2.1 |
| 3 | G280, G281, G153 health part (AR-O33, AR-O34, AR-A10) | #213 | `f3fcf0b` | minutes note by repo visibility (public = free, no price, no hold); MISSING timer-slot note names an older script and the re-paste; health check `strategy_streaks` AMBER, watch only | wave 2 stack (below) |
| 4 | G278 (AR-N46) | #215 | `3362f5e` | Google News guard: host normalised, any news.google TLD / subdomain refused, dropped ids cannot return, host checked before a redirect | wave 2 stack |
| 5 | G086 (AR-O31), G261 | #216 | `5de166a` | manifest `last_checked_ist` on every completed benchmarks-weekly run, the gate keys on it; no timestamp-only `mf_tracking.json` commit; weekly `index_lists` job opens a PR from `index-lists-refresh` when members change or the snapshot is 120 days old | wave 2 stack; G086 live proof Sat 26 Dec 2026 |
| 6 | G279 (AR-O32) | #217 | `31b88af` | `.github/workflows/direct_push_check.yml` + `.github/scripts/direct_push_check.py`: every pushed commit must belong to a merged PR; no concurrency group; old `ci.yml` step removed | wave 2 stack; live runs 50545723126, 50545733022, 50545742394, 50545753312, 50545762574 all success |
| 7 | G277, G264, G283 website parts (AR-W23, AR-W24, AR-W25) | #218 | `864db47` | BUY tickets fit free cash with buy charges (A 60, B 39, Rs 99,117.55); `csvNumber` plain decimals only; glossary `setup_grade_split` date; two `wealth_core.js` comments | wave 2 stack |
| 8 | G262 part 1, G283 comments (AR-E21) | #219 | `324eed8` | `printed_page` on newspaper_views rows and red-flag facts; two `build_latest` comments | wave 2 stack |
| 9 | G274, G275, G276, G153 model part (AR-A09, AR-D40, AR-D41, AR-A10) | #220 | `f31213e` | streak level (RED only above max(worst, p95)); `algo_runs` 56, trials by rule 1,385; wider verdict / page test (10 planted drifts); `model_losing_streak` block; lead fix `1055a98` (validator uses the G274 rule; Algo Lab hint wording) | wave 2 stack |
| 10 | G267 | #221 | `8f6485b` | exit loads from each scheme's SID: 11 of 14 VERIFIED, 3 MISSING with what was tried; the index-fund shadow computes for all three indices; lead fix `679ed12` (the load applies on day N too) | wave 2 stack |
| 11 | G282 (AR-O35) | #223 | `663f1cf` | Saturday weekly list kept as `history/<date>_weekly.json.gz` on `history-log`; lead fix `2aec0d4` (`push_history.sh` accepts weekly) | wave 2 stack and follow-up stack |
| 12 | G262 part 2 | #224 | `faaa1c2` | `printed_page` in red-flag evidence and Today's list source lines; the evidence label no longer cut at 12 characters (now 16) | follow-up stack |
| 13 | G263 | #225 | `87046ea` | latest.json `tax_constants.dated_periods` (IPFT and exchange charge); the browser prices each trade on its own date; browser = engine on 2025-06-02 (118.7406) and 2023-04-10 (119.0710) | follow-up stack |
| 14 | G262 part 3 | #226 | `f2adbd1` | contract page_label patterns accept 'p.N (printed)'; `printed_page` in latest.json `red_flags[]` evidence (with `page_label`), expert calls and themes; lead fix `d4045ac` (the evidence contract describes `printed_page`) | follow-up stack |
| 15 | G283 records (AR-G13, AR-G14, AR-G15), D140 | records PR | - | audit rows moved to section 9 and recounted (108 -> 71 open); gaps recounted (106 -> 89 open); G057 rolling part closed; DH-6 CLOSED in Plan; #203 / #204 recorded (below); `245be75` beside `84e73b6` (3A.40); D140 DONE | the plan-file tests and the dry run |

* Gates: wave 2 stack = fresh clone of main `62bb883` + #213 #215 #216 #217 #218 #219 #220 #221 #223: `3612 passed, 2 skipped in 609.88s`; dry run PASS 2.1 (17 BUY PROVISIONAL, 3 WATCH); node 488/488 (an earlier stack on `6824a74` without #222 / #223: `3570 passed, 2 skipped in 896.66s`). Follow-up stack = main `8f6485b` + #223 #224 #225 #226: fresh clone `3650 passed, 2 skipped in 604.40s`; dry run PASS schema 2.1; node 502/502. GitHub checks green on every head.
* Open after Batch H: G284 (new, low: plain-words text for STORE_FALLBACK_PREV / STORE_NOT_VERIFIED; the raw code shows on the site until then); G086's live proof, the chained weekly run of Sat 26 Dec 2026 (gate P9 re-read); G273 (AR-N45) inside GR-4 on Wed 23 Dec; Jay's optional GitHub setting for the G261 PRs (Plan section 4); the 1,385 trials, the model streak and the index-fund shadow reach the published evidence only with the next evidence run; latest.json's paper clock lines refresh with the next daily run.
* Records that were missing (AR-G14):
  * **#203 `f5dcd6c`** (18 Dec 2026 20:43 IST) - clean-up under D57: removed `engine/samples/SYNTHETIC_ONLY_fundamentals.csv` and `engine/samples/SYNTHETIC_ONLY_fundamentals_financials.csv` (2 files, 14 lines); nothing in code, tests, workflows, website or docs read them; restorable from history.
  * **#204 `013cc4b`** (18 Dec 2026 20:47 IST) - weekend reading (Jay, D142 (1)): `tools/apps_script/gemini_reader.gs` reads Saturday and Sunday papers too, Script Property READ_WEEKENDS = no turns it off; the missing-paper e-mail stays weekdays only; test in `engine/tests/test_gemini_reader_script.py` (+18 lines). It takes effect with Jay's paste of the reader script (Plan section 4).

### 3A.44 Full audit and its fixes (21-22 Dec 2026, branch `fix/audit-22dec`; register D149-D157)

* What it is: Jay ordered one audit of everything himself. Twelve read-only auditors, each in its own clone of `main` `079a0e4`, read code, workflows, data branches, website, scripts and all records; 147 findings, listed with their status in `plan/Audit_report.md` section 13.
* How it was fixed: `#229` (`4e0ae9d`) and `a093d73` first (two false privacy alarms; red flags that could force a wrong SELL; Gemini prices unverified). Then one sub-agent per area on its own branch, test first, reviewed by the lead and merged into `fix/audit-22dec`:

| Area | What works differently now |
|---|---|
| Red flags | only the exact event on the company itself confirms; two papers only for serious types, pledges within 7 days; COALINDIA is no longer a forced SELL |
| Paper portfolio | never over 20 positions or 5 a sector; BUYs in rank order; held stocks outside the index file keep their sell rules; a missed weekly check is caught up |
| Price store | one bad symbol no longer stops the evening; weekend tries; a jump without a listed event is checked before a SELL |
| Algo and backtest | splits and payouts move the levels; return after ALL tax; old index lists are flagged |
| Gemini reader and import (script R2 2026-12-23) | second look at prices, edition check, late papers, repeated sending, start only on a session morning |
| Operations | 11 morning slots, filings slots before midnight, one mail per problem, 11:20 check, mails before a number ends |
| Today's list and website | the last check works out every hard rule again; stale data blocks tickets; an open tab refreshes; old holdings files after a split give no false SELL |
| Records | statuses, counts, plan dates and three broken lines corrected; new gaps G288-G300; plan item LE-1 |

* Also: 34 engine rules and 7 website rules got a test that fails when the rule breaks (11-5 to 11-9). Foreign companies no longer enter the facts (G265).
* Evidence made again on 22 Dec 2026 (`e3450ed`, register D158): FAIL [C1], 11.78% a year after capital-gains tax, 11.14% after all tax, NIFTY 50 TRI 10.41%, t 0.18. sector_rotation is Information only now. Tests on the combined code that morning: 4,739 passed, 2 skipped, 1 failed (the page file, written again since).
* Not done here: Jay's two pastes, the manual audit of the new report (G297), the first real days (G298), the decisions of 13.3. Test counts and the dry run belong to the merge and are written there by the lead.

### 3A.45 Manual checks of the backtest report (22 Dec 2026; register D158, D169)

* M1 to M13 done on the report of 22 Dec 2026: AUDIT_CONFIRMED, verdict stays FAIL [C1]. Evidence row by row: `plan/Audit_report.md` 13.5. G297 closed; the site no longer says PENDING.
* `test_the_real_file_on_main_still_validates` and `test_code06_committed_public_files_still_validate` no longer turn red when a reviewed audit result comes before the next list.
* Jay's new order of work (D169) is in `plan/Plan.md` 3x.

### 3A.46 Company statements as reference data (28 Dec 2026; register D218)

* Exists: branch `data/mcapital-statements-7rj2mp`, folder `data/mcapital/` - one file with the yearly statements of 4,715 companies from mcapital.in, downloaded by hand on 28 Dec 2026, and `SOURCE.txt` with credit, check sum and how to read it. Not on `main`, no pull request. **The engine does not read it.**
* Checked: profit, equity and debt of March 2025 against the results that 28 companies published themselves; 27 agree (largest gap 2.4%). Limits of the file: `RESEARCH_UPGRADE_SPEC.md` section 17.
* Not on `main` with the merges of 3A.47. Since Batch 7 (3A.71) the figures the engine needs are in `engine/config/company_figures/`; the branch goes with the last readings of that batch.

### 3A.47 The nine merges of 28 Dec 2026, 23:14 to 23:16 IST (register D228)

* #260 daily Buy list (BL-2), #263 one day's price fall is no bad news (G377), #264 new index lists looked for every evening (G378), #265 research replay (G374), #268 lender rows, tax sources, fund costs (G103, G058, G050), #269 fixes of audit #3 (D211), #270 My money with Groww's files (D212), #271 records of the 14 points (D213-D227), #272 points 9 to 14 on the website (UI-3).
* Proof: every head green on GitHub with the newest `main` in it; fresh clone of the last one: `5591 passed, 2 skipped in 1179.25s (0:19:39)`, dry run PASS schema 2.1, 786 browser vectors, 0 failed. `main` after the merges is the same tree.
* First run of `own-prices`: 23:16 IST, both files of 28 Dec 2026 on `main`.
* Of the 14 points live now: 2 and 9 to 14, and 8 for the 500. Not built: 1 and 3 to 7 (`plan/Plan.md` 3z, Batches 1 to 9).

### 3A.48 Records, clean-up and one small fix of 29 Dec 2026 (register D229-D232)

* #276 and #277 the new plan: small batches without dates, an audit first; #278 stale lines in `CLAUDE.md`. The plain batch numbers 1 to 9 (D231) came with #279.
* #279 clean-up (D230): the program of the old Claude reader with its workflow and tests, the old weekly-list display, the old v0.4 module except its EMA, the search tool for free fundamentals, one unused price report. 52 files, 9,299 lines out. Ranks, Buy and sell rules, red flags, the Gemini import and `latest.json` 2.1 did not change.
* Closed without a merge, on purpose: #274 (a data copy that broke five tests) and #275 (the same fix as #273, which was merged). Nothing of them is missing on `main`.
* D232: every record says the true state after #260 to #279. G402: the health check was red after midnight for a morning fetch that was not due yet (24, 28 and 29 Dec); fixed in `engine/ops/health_report.py`.

### 3A.49 Audit 0 and its fixes, 29 Dec 2026 (#281, register D233)

* Jay ran AI Studio audit #4 on everything that is live: 57 findings, 54 real and fixed, 3 no fault. Every finding with its answer: `plan/Audit_report.md` section 17.
* New parts: one helper that says whom an order is on (`redflags/rules.py`), `news/branch_fetch.py` (a network fault is not "no such branch"), the list `events_off` in the filings file (meetings cancelled or moved), the part `ask_again` in `website/data/nse_closes.json` (shares whose split question NSE did not answer), the column `isin` in the holdings file the site writes, two jobs in `own_prices.yml` (one reads, one writes), the age of the two price files in the daily health check.
* `latest.json` stays at schema 2.1; no script has to be pasted.
* Proof: fresh clone `5707 passed, 2 skipped in 1115.89s (0:18:35)`, dry run PASS schema 2.1, node 795 passed, browser check `RESULT PASS | 40 page views | problems: []`.

### 3A.50 Old records, 29 Dec 2026 (#282, register D234)

* The runbook moved from `PROJECT_MASTER.md` to `README.md` ("Operations runbook"), with its numbers 5, 5.1, 5.2 and parts A to G; the technical part is shorter and says what runs today. `PROJECT_MASTER.md` went from 2,781 to about 140 lines,
  `RESEARCH_UPGRADE_SPEC.md` from 936 to about 670. Both say where each old section is now. **"PM x.y" and "spec x.y" in this report mean the last full texts: `git show c107f56:PROJECT_MASTER.md`, `git show c107f56:RESEARCH_UPGRADE_SPEC.md`.**
* The 140 requirement rows have a true status and a test (`engine/tests/test_docs_records.py`); Jay's words in the first six columns are unchanged (checked by hash). Fifteen gap rows, 27 audit rows and twelve decisions were brought to their true status by script.
* Seven of eight monitoring entries on `daily-log` closed. Proof for the night alarm (G402): health check 52405147179 of 29 Dec, 04:37 IST, no alarm before the morning.
* `ci.yml`: a change of `README.md` or `requirements/` now runs the full tests. `health_summary.gs` links to the runbook in `README.md` (HS2; the paste comes with Batch 1). Nothing in the engine, the website or `latest.json` changed.

### 3A.51 Batch 1: the list on the site by 09:00 IST, 29 Dec 2026 (#283, register D235; gaps G383, G385)

* New: `website/data/day_times.json` holds every clock time of the morning chain in two sets, "early" and "old", with one switch (`active`); `engine/ops/day_times.py` reads it for the gates.
  Before, the same times stood by hand in 11 programs, 5 workflows, three scripts and the help texts.
* Reader script R11: looks from 07:30, reads each paper when it is there, waits for BS and FE only, sends at 08:35 what is read so far when a paper is not finished, sends again when more is read.
  Timer: `morningPlan` sets four one-off triggers at exact minutes; 7 daily triggers in place of 9. Health e-mail script HS3: 10:05 on trading days.
* Gone with it: the setting READER_ALERT_AT, the function `readerAlertFire`, the cron 11:07 as a job of its own (it is the second minute of the 10:53 line now), every "about 10:40" on the website.
* Unchanged: ranks, Buy and sell rules, red flags, the paper portfolio's rules, `latest.json` 2.1. A list made before 09:15 has the reason PRE_OPEN and no live prices.
* Proof before the merge: the older script tests run on the old set (so the way back is tested), `test_day_times.py` runs reader, timer and health e-mail on the early set in node, a list made at 08:20, 08:50 and 09:14 passes the validator as FINAL.
  Fresh clone `5746 passed, 2 skipped in 1170.52s (0:19:30)`, dry run PASS schema 2.1, 795 browser vectors, all GitHub checks green. Merged 07:19 IST.

### 3A.52 No paper is read after 09:00, the last list by 09:30, 29 Dec 2026 (register D236; gaps G383, G385)

* `day_times.json` has two more times, `last_reading` (09:00) and `final_list` (09:30). Script R12 asks Gemini nothing from 09:00 on, sends what is read at once and stops; R11 went on until 12:30.
* A run that began before 09:00 asks nothing after it, and a set of times kept by R11 the same day is read again. The missing-paper mail and the mail about unread papers say the new rule.
* The health check does not call the second list late until 09:30; the health e-mail (script HS4) no longer advises to read again after 09:00.
* Unchanged: the timer script, the GitHub gates, ranks and rules. The old set keeps 12:30, so the one switch still brings the old morning back.

### 3A.53 Batch 2: the quality rule, the renewal, BOSCHLTD, 29 Dec 2026 (#286; register D237, D238; gaps G397, G398 closed)

* Decided, not built: the quality score of point 6 (three questions, D237) and how its figures are renewed (D238). Built in Batch 7 (3A.71).
* The figures behind it: `data/mcapital/mcapital-nifty500-yearly-figures-2026-12-29.csv` on branch `data/mcapital-statements-7rj2mp` (commit `875db20`), read from mcapital.in's connector; it goes with that branch in Batch 7.
* Live with the merge: one reviewed row for BOSCHLTD in `engine/config/series_review.json`. The jump of 23 Dec 2026 was a real move, so the stock has a rank again (108 on the close of 28 Dec); the first 40 ranks do not change.

### 3A.54 Financial Times out, 29 Dec 2026 (register D239)

* Jay: a British newspaper is no source for this engine. The feed `ft_markets` stands under `dropped_feeds` in `engine/config/news_feeds.json`, so the loader refuses it; its entry in `web_sources.json`, its line in the weekly probe and its name on the website are gone. 8 headline feeds are left.
* Effect on the list: none seen. In the 15 day files of 9 to 28 Dec 2026 none of its 259 headlines named a company of the Nifty 500, so none could raise a red flag.
* Re-plan check (D105): 1 item changed (the parked row "Full web articles" of `plan/Plan.md`: five terms pages in place of six).

### 3A.55 Batch 3: the list of all companies, 29 Dec 2026 (built on branch `all-companies`, on `main` since 1 Jan 2027 (#319), switch off; register D240; gaps G386, G399)

* `engine/universe/all_companies.py` builds `engine/config/universe/all_companies.csv` from NSE's equity list of 28 Dec 2026 (3,191 symbols): 2,625 companies, none waiting, the rest funds, index values of funds and rights. The same columns as `nifty500.csv`, so the engine's own reader can read it, plus `in_nifty500` and `lender_or_insurer`. No SME share: checked against NSE's list of 573.
* Sources with their dates: `company_details.csv` and `company_details_source.json` (mcapital.in, credit there; NSE's own page for companies that came from an SME platform). Known since the second reading of 30 Dec 2026, 00:25 IST: industry 2,612 of 2,625; bank, lender or insurer yes 159, no 2,454, not known 12. The 13 without an industry were first traded between 5 Nov and 28 Dec 2026.
* Trading: `trading_2026-12-28.csv`, six months of NSE's traded value of every company (one reading on GitHub, run 52463356122, 36 minutes). Half of the companies trade less than Rs 6.6 crore a day, a quarter less than Rs 0.35 crore. Limit Rs 5 crore in `model.json`: 1,384 companies.
* `liquidity.screen` takes a limit in rupees; without one it works as before. Nothing live reads any of this.
* For Batch 5: 296 companies were first seen after 3 Jul 2026, so many are far from 253 sessions; KALYANI had no trade in six months.

### 3A.56 Batch 4: prices of all companies, done 30 Dec 2026 (built on branch `all-companies`, on `main` since 1 Jan 2027 (#319), switch off; D216, D240; gap G386)

* `.github/workflows/all_prices.yml` with `engine/universe/all_prices.py` and `.github/scripts/all_prices_store.sh` (all three removed in Batch 5, 1 Jan 2027): five years of prices for the 2,124 companies outside the 500, from NSE's official MCP endpoint, into branch `market-data-all`. The fetching, the checks and the format are those of the live store (`backfill.py`). Nothing live reads the branch.
* It asks NSE only from 11:30 to 18:50 and from 23:30 to 07:20 IST and waits in between; five parts one after the other, 40 companies a pass, pushed after every pass, so a stopped run loses little. Then `verify` with 60 spot checks and `coverage.csv`, one row per company.
* Changed in `store.py` and `backfill.py`: a row of the series SM or ST (the company's own SME time) does not count, is not asked again and is no gap; the manifest names the days (`sme_sessions`).
* Trial on GitHub before the load, three companies: 20MICRONS 1,233 sessions from 29 Dec 2021, LLOYDSME 850, DOLLEX 72 from 11 Sep 2026 with 835 SME sessions left out. 145 readings in 94 seconds.
* **Result:** run 52560668050, 23:30 to 05:06 IST, 2,124 companies; run 52639863117 added ANJALILAB and SUDARSHAN. Head of `market-data-all`: VERIFIED-OK. All 2,125 companies have prices up to the close of 29 Dec 2026 or their last trade; 60 of 60 spot checks agree with NSE; 95 MB. GATECHDVR is still in the store, but off the list, and is not used.
* **For Batch 5:** 1,115 companies have the full five years; 1,655 have 253 sessions or more, 470 have fewer and wait. 220 of these came to NSE on two days, 20 Apr 2026 (92) and 17 Aug 2026 (128). 70 companies came from the SME platform.
* **Known gaps, named in `coverage.csv` and `verify.txt`:** the gap rule keeps out AARTISURF, KALYANI, MITTAL and RADIOCITY; NSE's corporate actions could not be read for SIYSIL and TVSHLTD; five old price jumps are unexplained (KEEPLEARN, MASKINVEST, SUMEETINDS, TIL, UEL), so no Buy for them until reviewed.

### 3A.57 Audit 1, Part 06, step 1: share prices of My money, 30 Dec 2026 (#297, register D245)

* `engine/sources/own_prices.py` asks NSE's history (it names the series) before it believes a large move, and takes only the share's own close. `NseMcpClient.series_rows` is new; `corporate_actions` refuses an answer with `error` or without a list.
* `website/data/nse_closes.json`: a row can hold `c`, its dividends as [ex-date, factor]. `groww.js` hands them to the rules of the 500 (`CASH_EVENT_FACTOR`, `UNADJUSTED_CASH_EVENT`). 7,305 dividends of 1,515 shares were filled in once from `market-data` and `market-data-all`; the file has 300 KB (117 KB before).
* The comparison over 164 real nights and the limit that is left: `plan/Audit_report.md` 18.5.

### 3A.58 Audit 1, step 2: tracked algo signals, price answers, renamed quality members, 30 Dec 2026 (#298, register D246)

* `engine/algo/live.py`: `load_ledger_file` (missing, whole or damaged), `tracked_symbols` (for the price job), the short list `closed_signals`, full stops and targets, `renames`, `lists_flag`. `engine/algo/subledger.py`: event RENAME; books that ran are never started again.
* `engine/universe/backfill.py`: `Fetcher.rows` tells an empty answer from a failed one; `_quoted_on` asks NSE's quote before a share counts as not traded; manifest `short_answers`; `held_model_symbols` adds the shares of the tracker and the paper books.
* `engine/quality_lists.py`: `_is_member` (symbol, rename, ISIN) and `members_without_row`; `prices.load_universe` hands the ISIN on.
* `latest.json` (additive): `algo.closed_signals`, `algo.open_signals_status`, `pipeline_status.sources.quality_lists.members_without_row`. `wealth_core.js` and `todays_list.py` read the first, `algoNotCheckedAlerts` the second.
* The comparison on real data and the limits: `plan/Audit_report.md` 18.6.

### 3A.59 Audit 1, step 3: the price check after the open, 30 Dec 2026 (#299)

* `website/assets/app.js`, `screenKey`: a tab that is open draws the page again when the list's hash, the time of its live prices or the state of the price history changes, not only with a new `generated_at_ist`.
* `.github/workflows/open_check.yml`: only a start that has work to do joins the group `open-check`; every other one has a group of its own and ends nothing.
* `engine/decision/todays_list.py`: `made_before_session` asks for the time of the list; `prices_checkable` (engine and validator) and `engine/ops/open_check.py` use it in place of the reason `PRE_OPEN`.
* Help texts and contract say that live prices also come about 5 minutes after the open (D244).
* Proofs: `plan/Audit_report.md` 18.7.

### 3A.60 Audit 1, step 4: the sell rules and the files on the site, 30 Dec 2026 (#300)

* `website/assets/wealth_core.js`: `costBasis` (`SPLIT_CREDIT_DAYS`, `load_from`), `sellAlerts` (new `dataAsof`, `sessionDate`, `namedFlags`), `allocate` (`AMOUNT_NOT_READABLE:<field>`, `EMERGENCY_EXISTING_NOT_GIVEN`, `PPF_CONTRIBUTED_NOT_GIVEN`), `badNewsLine` (a stock outside the list), `unreadHoldings` (new).
* `website/assets/groww.js`: `checkSymbol` and `onlyOnOtherSheets` (new); `mergeHoldings` gives the text, the lots whose notes stay after a part sale and the notes that go; a damaged row with a name is always named.
* `website/assets/app.js`: one test for "is this printed name that company" (holdings, red flags, unread rows); a Buy he owns whose row was not read is no new Buy; the question before another symbol is taken; no quantity in the Algo Lab while the switch-on rule is not met.
* Help texts of eight terms and one line of Learn.
* Proofs: `plan/Audit_report.md` 18.8.

### 3A.61 Audit 1, step 5: a morning on which something breaks, 30 Dec 2026 (#301)

* `.github/workflows/daily_run.yml`: step "Check out data branches" tries each copy three times and then stops; job `on-failure` also after a failed job `gate`, and it looks into the queue.
* `engine/ops/run_status.py`: `waiting_run`, `github_runs`, `look`, `wait_for_retry` (new), commands `failure --run-id` and `wait`.
* `engine/news/gemini_import.py`: `keep_earlier`, `day_status` (new); the run report has `files_use` (which file of a paper gave facts) and `kept_from_before`.
* `engine/ops/health_report.py`: checks `buy_closed` and `papers_in_list` (new); `evening_run` red at once.
* `past_members.yml`, `filings_fetch.yml`, `gemini_import.yml`: main guard. `tools/apps_script/health_summary.gs` HS5: words for the two checks, live after Jay's paste (step 9).
* Proofs: `plan/Audit_report.md` 18.9.

### 3A.62 Audit 1, step 6: renewals, Groww's charges, the algo test, 30 Dec 2026 (#302)

* `engine/config/costs_tax.json`: `brokerage_min_inr`, `brokerage_max_inr` (new), Groww's entries of `brokerage_rate` and `dp_charge_per_scrip_sell_inr`; `engine/costs_tax.py`: `brokerage_of`, `assumed_broker_rates` (new); `wealth_core.js`: `brokerageOf`; `latest.json` carries the two amounts, and a list without them has a plain rate.
* `engine/algo/data.py`: `in_surveillance`; `engine/algo/algo_backtest.py`: no entry in BE / BZ, `exit_months`, `PLACEBO_VERSION` 5.
* `engine/tests/runbook_renewals.py`: types in the renewals of `README.md` 5.2 C on a copy of the repo and moves its clock; `decision_helpers.to_todays_settings`, `frozen_config.entries_until`; `make_sample_data.py`: `sample_costs`, `sample_guard_cfg`.
* Proofs: `plan/Audit_report.md` 18.10.

### 3A.63 Audit 1, step 7: a lost evening run, the rank sells of the week, 31 Dec 2026 (#303)

* `engine/decision/pipeline.py`: `missed_closes`, `weekly_ranks` (new), `missed_evening_run` for every close; every run on a week's last close writes `ranks/<asof>.json`, now with `no_rank`; `engine/decision/ledger.py`: `last_recorded_close` (new).
* `engine/decision/rules.py`: `missed_stops` (new) asks `decide` again for each lost close; an order of such a close carries its `signal_date` and `catch_up`.
* `latest.json`: `weekly_ranks` (date, sale_day, ranks, no_rank), optional, on every list that is no weekly check; checked by `_check_weekly_ranks`. `wealth_core.js`: `weeklyRankSell`, used by `sellAlerts`; the alert carries `check_date` and `check_rank`.
* Proofs: `plan/Audit_report.md` 18.11.

### 3A.64 Audit 1, step 8: names in headlines and papers, futures ideas, 31 Dec 2026 (#304)

* `engine/news/feeds.py` `HeadlineMapper`: `short` = `Resolver.short` without `NOT_IN_HEADLINES` and the research houses; `_plain_words` (Title Case), `houses` and `_order_on_a_house`; `engine/news/resolver.py`: `short_forms` with the names in between, three more words in `SHORT_BLOCK`; `aliases.csv`: 64 rows with the note "P9-8".
* `engine/decision/newsfeed.py`: `futures_text`, `futures_fields`; `scorable_calls` leaves `call_type` "derivatives" out. `latest.json`: optional `call_type` on an expert call (`newspaper_views`, `stock_news`, `experts_themes`, `todays_list.expert_called`); `app.js` `futuresText`.
* `engine/news/sector_map.json`: "gold loan", "gold loans", "gold loan lenders" -> NBFC; a hyphen counts as a space in every phrase.
* Proofs: `plan/Audit_report.md` 18.12.

### 3A.65 Audit 1, step 9: reader R13 and the timer, 31 Dec 2026 (#305; live with Jay's paste)

* `tools/apps_script/gemini_reader.gs` R13: `errorText_` (names of the limits), `transientKind_` (429), `nextWork_(.., skip)` with `RUN.skip`, `lost_`, `newPaper_`, `s.replaced`, `PASSING_FAULT_RE` with `split_tries`, `topPageRead_`, `part.at_least`, `readSoFar_` with `s.sent_read`, `reopenPaper_`; `mayComeLate_` asks only for the time; FE pattern for city and date (the same in `engine/config/news_reader.json`).
* `.github/scripts/outside_timer.gs`: `marketDataEarly` (06:30, 8 triggers), `madeList_`, `holiday_`; slot `market_data_early` in `engine/ops/health_report.py`, `06:30` in `schedule_guard.TIMER_SLOTS`.
* `README.md` 5.2: part A (06:30, the switch only after 15:30), part B step 2.
* Proofs: `plan/Audit_report.md` 18.13.

### 3A.66 Audit 1, step 10: small faults of the website and the engine, 31 Dec 2026 (#307)

* `website/assets/app.js`: `getText` (`NO_ANSWER_MS`, 20 s without a new piece; `getJson` and `help.js` read through it), `fileTurn` / `inTurn` / `dropFileTurns`, `#filesReading`; `groupDemerger` without `rank_only`.
* `website/assets/wealth_core.js`: `trimTooSmall` and alert `TRIM_BELOW_MIN_ORDER`, `harvestPreview` (part of a lot), `factorParts`, `idleCashCompare` (printed FD rate), `mfReview` (`stale`), `enterStock`. `website/assets/groww.js`: `excelSwapped`.
* `latest.json`: `sell_rules.min_order_value_inr` (`latest21.sell_rules`, contract, validator, sample; optional for older lists).
* `engine/news/feeds.py`: `SYMBOL_NAMES`, `_by_symbol`, context rules for MCX, TCS, FACT, PNB. `engine/universe/store.py`: `is_dividend_event`. `engine/sources/mf_nav.py`: `dated_ahead`. `engine/ops/expiry.py`: families `live_guard`, `index_lists`.
* `README.md` 5.2 part C: the pull request `index-lists-refresh`, the mails on the fund charges.
* Proofs: `plan/Audit_report.md` 18.14.

### 3A.67 Audit 1, step 11: mergers of shares, renamed companies, groups that lend, 31 Dec 2026 (#308 and branch `all-companies`)

* `main`: `engine/universe/store.py` `unexplained_moves` (`other_series`, `_beyond`, `nse_base_move`), called in `backfill._adjusted`; five `EQUITY_FACTOR` rows in `corporate_action_overrides.json`; `README.md` 5.2 part C (price jump: a merger of shares too).
* For all companies (on `main` since 1 Jan 2027 (#319), switch off): `engine/universe/renames.py` (`load_holidays` with NSE Indices' trading days, `candidates`, `ended_and_began`, command `find`), 89 rows and 6 `not_joined` in `symbol_renames.json`; `backfill.py` (every quarter, `WALK_REV`, `--whole-walk`, `_ca_override_rows` with the old symbol); `all_companies.py` (`renamed`, `rename_to_review`, `not_in_segment`, `lending_groups`, `--store`, `--first-quotes`); `lending_groups.csv`; `all_prices.py` (`left`, `in_order`) and `all_prices.yml` (trial with CCAVENUE).
* Proofs: `plan/Audit_report.md` 18.15.

### 3A.68 Audit 1, step 12: the backtest and its evidence page, 31 Dec 2026 (#309)

* `engine/backtest.py`: `STOPPED_TRADING_SESSIONS`, `simulate` (`sale_of`, `book_sale`, `stopped_trading`, `closing`), `after_all_tax` (`if_sold`), `walk_forward` (one curve per candidate), `held_stock_years` and `dividend_band_block` called in `run`, `decide` (`raw_close`).
* `engine/research/backtest_evidence.py`: `rules_note`, `rule_code_sha`, `note_only` (`--note-only`, `--new-figures`), `placebo_stamp`, `_audit_line` over `AUDITED_STATS`, `part_year`, `_sold_row`; `todays_list.honesty_block` and `website/assets/app.js` show the sentence.
* Published files: only the sentence and the part-year marks are new, no figure. Proofs: `plan/Audit_report.md` 18.16.

### 3A.69 Batch 5: the daily check for all companies, 31 Dec 2026 and 1 Jan 2027 (built on branch `all-companies`, on `main` since 1 Jan 2027 (#319), switch off; D256; gaps G387, G390)

* **State: done.** The price load is read, trial run 1 is green, the job `all-prices` (workflow, script, `all_prices.py`, tests) is gone. Live with Batch 9.
* `engine/universe/companies.py`: the switch `companies.active` of `model.json`, the list in use, the first quotes of new symbols, NSE's SME list, one row per company (`coverage.csv`). `run_daily.py --companies all --store-all DIR` runs all companies without the switch.
* `prices.PriceStore` reads both stores; `pipeline.run(companies=...)` ranks all companies above Rs 5 crore a day, gives `pipeline_status.sources.company_list` (ranked, below the limit, waiting for 253 days, not known yet, new symbols to look at). Check a stock says for a new company how many of the 253 trading days it has.
* `.github/scripts/all_companies_night.sh`: list, prices, checks, one push to `market-data-all`. Job `all-companies` of `market_data.yml` calls it when the switch is on "all"; the gate, the store check, the daily run, the check at 09:20 and the live check of a pull request then ask for both stores.
* `.github/workflows/all_companies_trial.yml`: the trial on GitHub, started by hand on `main` (Actions -> all-companies-trial -> Run workflow; input `quality`: own_score or nse_quality_lists) while the switch is off. It goes with Last Batch 6.
* **Tried here on real prices** (close of 29 Dec 2026, both stores as they stood): 2,625 companies, 1,194 with a rank, 1,242 below the limit, 175 above it and too new. 78 seconds, 3.9 GB of memory, `latest.json` 3.75 MB (limit 5.0). The 500 with the old and the new code: no difference.
* Ranks of that day: 19 of the 20 first names are the first 20 of the 500 too; in is SAREGAMA (outside the 500), out is BAJAJ-AUTO (21). Red flags: the same for the 500, six more for companies outside, each looked at and right (EQUITASBNK, JSFB, OMAXE, SMCGLOBAL, CONSOFINVT, SRGHFL). Quality is still the share of NSE's lists, so nearly every company outside the 500 has the mark zero until Batch 7.
* **A real new symbol was named by the new check:** TCIEXP is TCIEXG since 30 Dec 2026 (last close and first previous close 336.60; NSE circular CML/78160). Reviewed row added. LASA and UNIVAFOODS have left NSE's equity segment and so the list; KBUILD, SDE and SUPREET were listed on 30 Dec and wait.
* Found on the way: the validator did not know BELOW_TRADING_LIMIT, so a Buy below the limit would have passed it. Fixed.
* Removed: `trading_2026-12-28.csv` and its manifest. The time of a night, from the 500 (17 minutes for 500 companies on 30 Dec): about 72 minutes for 2,125 [Medium - scaled], so the evening run would start at about 20:45 in place of 19:30.
* **The price load** (run 52874327328, close of 30 Dec 2026): VERIFIED-OK, 2,125 of 2,125 companies, 60 of 60 spot checks. Eight companies miss more than 5 days in the last 253 (AARTISURF, AHLWEST, BURNPUR, KALYANI, MBECL, MELSTAR, MITTAL, RADIOCITY): all below Rs 5 crore a day, no rank. Of 22 unexplained price jumps 18 are below that limit; EVONILE gets no rank; BCG, SUMEETINDS and TIL have a rank far from a Buy. Reviewed rows: Batch 8.
* **Found in it and fixed (D257):** KENNAMET and KIRLFER had a rank (508 and 1153) on prices of July 2023, because NSE has no trade of them for 608 trading days. After a pause of more than 20 trading days the history now begins again. Old against new code on the close of 30 Dec: the 500 the same, of all companies only these two change.
* **Trial run 1 on GitHub** (52990418582, 31 Dec 2026, 20:56 to 22:10, green): the night 71 minutes, `market-data-all` VERIFIED-OK for 31 Dec with 2,123 of 2,123 companies and 30 of 30 spot checks; the evening and the morning list both ended without a fault, together in 2 minutes 49 seconds. The price job of that evening was ready at 19:17, so the evening list would come at about 20:30.
* The list of that close, made again from the branches with the code after the merge of `main` (offline: no official red-flag source answers there, so no Buy): 2,623 companies, 1,197 with a rank, 1,240 below the limit, 171 too new, 3 not known yet (KBUILD, SDE, SUPREET); validator PASS.
* **December index lists (#312) merged in:** the committed list of all companies is made again from them; five rows differ (DHOOTTRANS in the 500, HEGAM out of it, the new ISIN of BOSCHLTD, and MILKYMIST in and INDIAGLYCO out of the Total Market list).

### 3A.70 Batch 6: a quick site, 1 Jan 2027 (built on branch `all-companies`, on `main` since 1 Jan 2027 (#319), switch off; D259; gap G400, audit finding P3-3)

* **State: done.** Live with Batch 9.
* **The engine:** `latest21.part2_doc`, `run_daily.SIDE_FILES` and `write_list_files` write `latest_part2.json` in the same run as `latest.json` (contract `x-part2-file`, `validate_latest_json.py --part2`); `daily_run.yml` publishes the two together, `health_check.yml` looks for the second one. The limit `PEAK_STAIRCASE_MAX_BYTES` is gone. The points are whole paise in steps (`latest21.peak_points`); a list from before this batch (pairs) is still read.
* **The website:** one place for the files that are read when they are needed (`S.side`, `askSide`, `side` in `app.js`; `WealthCore.part2Pair`). Before, the page waited for the price history and the SAMPLE file on every opening.
* **Measured on a made-up phone** (processor 4 times slower, 390 px, compressed as on the server; close of 31 Dec 2026; middle of three openings) [Medium - not Jay's own phone]:

| | Before, the 500 | After, all 2,623 companies | After, the 500 |
|---|---|---|---|
| First look, 4G (10 Mbit) | 2.1 s, 1.16 MB | 1.8 s, 0.84 MB | 1.7 s, 0.65 MB |
| First look, slow 4G (1.6 Mbit) | 7.3 s | 5.8 s | 4.7 s |
| With 25 remembered holdings, 4G | 2.5 s | 2.2 s | 2.1 s |
| With 25 remembered holdings, slow 4G | 7.5 s | 7.3 s | 5.2 s |

* The old page with all companies would have needed 3.0 s and 13.8 s (2.48 MB). "All stocks" with all companies: 4.7 s to draw before, 0.4 s now. The chart of a stock comes about 0.3 s after its page (4G).
* **Sizes with all companies:** `latest.json` 3.86 MB with 15 Buy rows (0.42 MB compressed), `latest_part2.json` 0.80 MB (0.27 MB), `price_history.json` 4.31 MB (1.57 MB, only when needed). The block for the 20% stop holds 2,621 of 2,621 companies with a price; before it was left out as a whole.
* **Old against new:** the list of the 500 on the close of 31 Dec is the same to the last character but for the block that moved; 714,480 highest closes (229 buying dates for every stock) in the old and the new browser code: no difference.
* Browser checks: PASS on the dry-run list. On a real list several older scenarios fail, before this batch too: they are made for the dry-run list.

### 3A.71 Batch 7: the own quality score, 1 Jan 2027 (built on branch `all-companies`, on `main` since 1 Jan 2027 (#319), switch off; D260; gap G388)

* **State: built.** The numbers of this section are those of 1 Jan 2027; the last 205 companies came on 2 Jan (3A.75). Live with Batch 9.
* **The figures:** `engine/config/company_figures/figures.csv` (1.2 MB) and `manifest.json`: 15,091 yearly rows of 2,611 companies, each with its source and day. 499 of the 500 were read on 29 Dec 2026, 1,908 others on 1 Jan 2027, all through mcapital.in's connector; 204 come from the file of 28 Dec 2026 and end in March 2025. Seven more are held back, because the source itself says that their figures look like another company's: GCSL, GENCON, MITTAL, ONEPOINT, SBC, SHIVAUM, TFCILTD.
* **Checked:** all 39,707 figures that the reading and the file both hold are the same [High - compared one by one]. The examples of D237 come out the same.
* **The engine:** `engine/company_figures.py` (the three answers, the marks, the file of June and December), one switch in `scoring.py`, `pipeline.py`, `run_daily.py --quality`, the validator and the contract (`quality_parts`, four new reasons for "no score"). Unreadable figures = no new Buys. `expiry.py` names the day the next file is due.
* **The website:** "Quality score 85 of 100" in place of "x of y lists", the three answers on Check a stock, help texts for both halves; the page follows `model.quality_source` by itself.
* **Who has no score** (1 Jan 2027, all 2,625 companies): 41 with fewer than 3 full years, 14 without figures (the seven held back among them), 9 that nobody calls lender or not (most of them listed in the last weeks), 1 whose last full year is older than 24 months (IGIL). 2,560 have one.
* **The list of 31 Dec 2026 with both halves, the 500:** 12 of the first 20 and 25 of the first 40 stay. In: ANTHEM, INOXINDIA, CPPLUS, COFORGE, BOSCHLTD, EICHERMOT, ABB, CASTROLIND. Buy rows: 12 instead of 14. No stock of the first 40 has a quality below the middle.
* **The same day with all companies:** 6 of the first 20 and 15 of the first 40 stay; Buy rows 8 instead of 15, because 12 of the first 20 carry a warning point (mostly a falling sector or high swings). `latest.json` 3.71 MB (ceiling 5.0).
* **Brokers** (open since Audit 1, step 11): loans by total assets in the accounts of March 2026: JM Financial 9,832 of 26,537 (37%), Motilal Oswal 13,744 of 43,468 (32%), Nuvama 7,660 of 34,491 (22%), 360 ONE 11,126 of 27,201 (41%), Rs crore. Under half: they stay "no lender".
* **Found by the tests:** the reason "figures not readable" carried a folder of the runner, and the validator would have refused the whole list; fixed.

### 3A.72 A busy morning: reader R14, live prices until 10:00, health check, 1 Jan 2027 (D261, G405; on `main`)

* `tools/apps_script/gemini_reader.gs` R14 (live with Jay's paste): `cfg.models` (the chain), `nextModel_` and `moveOn_` with `RUN.vain` (a model fails at most once a run), `modelOff_`, `s.ask_model`, `s.from_the_top` (the weakest model only for one run), `transientWait_` (no wait in a short morning), `GEMINI_MORE_MODELS`. A busy answer that hands over no longer takes the place of a block, so two blocks are still read in that run.
* Counted in the test harness: all five busy from 07:30 to 09:00 = 18 ticks, 90 requests, 18 for each model. Only timeouts: one request a tick, 18 x 175 s = 3,150 s, under the cap of 4,200 s.
* `engine/ops/open_check.py` and `.github/workflows/open_check.yml`: `again=true` until `open_check_until`; `live_quotes.why` keeps the HTTP code or the timeout and no address.
* `engine/news/feeds.py` `parse_gdelt`, feed `gdelt_india` in `news_feeds.json` (10 newsrooms, last 72 hours, 250 headlines at most). `published_ist` of its rows is the time GDELT saw the article.
* `WealthCore.buyRange` on the Buy row of Today; `health_report.main_papers_read`.

### 3A.73 Batches 3 to 7 on `main`, new morning times, 1 Jan 2027 (#319; D262, D263)

* Branch `all-companies` is merged with both switches off: `companies.active` = `nifty500`, `quality_source` = `nse_quality_lists` in `engine/config/model.json`. Its work is in 3A.55, 3A.56, 3A.67 and 3A.69 to 3A.71.
* What is live from it although the switches are off: the list file in two parts (`latest.json`, `latest_part2.json`, D259) and the quicker pages; the rule for a long pause (D257), which changes none of the 500.
* `all_companies_trial.yml` starts by hand and only on `main`; it refuses when all companies are live; `.github/all_companies_trial.txt` is gone.
* `website/data/day_times.json`, early set: `reminder` 08:30, `first_facts` 08:40, `backup` 08:50, `reader_alert` 08:55, `last_reading` 09:05. Cron of the late start in `daily_run.yml` 08:55. Built-in values of the three scripts, `README.md` 5.2 and the tests follow.
* Before the merge: fresh clone 6653 passed, 2 skipped; dry run PASS; all GitHub checks green. The evening list of 31 Dec 2026 and the morning list of 1 Jan 2027, made from the same stored data with the code before and after: every rank, Buy, Sell and red flag the same; only the block of the highest closes stands in the second file and three sentences about the rules are longer.
* After it: Vercel shows `788cd7cf`; the trial from `main` (run 53128489453) is green.

### 3A.74 The 14 files of Last Audit 1, 1 Jan 2027 (D262 (3))

* Branch `audit/last-audit-1`, `part01.txt` to `part14.txt`, made from `main` `788cd7cf`. Temporary: it goes with Last Batch 2. It holds only what is public in this repository already.
* Every program file stands in exactly one of Parts 1 to 11 and 13 (164 files, 69,931 lines, compared with the repository line by line: no difference). Parts 12 (the whole chain) and 14 (real data of all companies) have no file of their own.
* Each file: how to work (six rounds, read only, every finding run on real data, with the commit it came in with and the test that would catch it), the questions of the part, the fixes of Audit 1 to check again, its decisions, old findings and open points, the functions it calls elsewhere, its settings, and its code with line numbers, a mark for lines changed since Audit 1 (with the commit) and one for lines no test ever ran (Python 92.7% of the lines are run, `wealth_core.js` and `groww.js` measured too).
* Real results are in Parts 12, 13 and 14: the times of the last lists, the scores of 2,560 companies and the figures that look odd, the last price day of all 2,623 companies, 110 price changes above 25%, and the list of 31 Dec 2026 made four times (500 and all companies, NSE's lists and the own score: 14, 12, 15 and 8 Buy rows).

### 3A.75 Last Batch 1: the last 205 companies, 2 Jan 2027 (D264, G388)

* **Read:** 11 readings of mcapital.in's connector on 2 Jan 2027 from 00:25 IST: the 204 companies whose years came from the file of 28 Dec 2026, and the 14 without figures. Every answer was of the company that was asked for. Loaded with the program's own command `company_figures.py add-readings`.
* **Saved now:** 15,108 yearly rows of 2,612 companies. 206 came with this batch: the 204, SPECTSTM (new) and GENCON (the source holds it back no longer; its profits of March 2025 and 2026 are the same in the press). 2,585 companies now end in March 2026.
* **Still without figures, 13 of 2,625:** held back by the source: GCSL, MITTAL, ONEPOINT, SBC, SHIVAUM, TFCILTD; held back by us: HEGAM (figures of another company, LA13-5, LA14-1; read again, unchanged); no full year at the source: ENNATURE, HEGRAPHITE, IGLSPIRITS, KWIL, TIERAMET, VEDPOWER (new companies, split off or listed lately).
* **Checked:** the 4,039 figures that the reading and the file both hold are the same; no saved number of any company changed [High - compared one by one]. Capital and profit by EPS fit the number of shares; no second case like HEGAM among the 206.
* **Scores:** 2,563 of 2,625 (2,560 before): GENCON, MELSTAR, SPECTSTM and YOGI came, HEGAM went. The 202 that had a score moved by 0.04 on average (at most 0.37, HGM) because March 2026 is in; all others by at most 0.002. **On 1 Apr 2027 no score ends any more; before, 203 would have ended on that day.**
* **The list of 31 Dec 2026, old figures against new, same stores and ledger:** with the switches of today no difference at all. The 500 with the own score: no rank moves. All companies with the own score: the same eight Buys, the same first 40, a few neighbours change places; no rank moves by more than 6; HEGAM (341) has none. Of the 206 only GMRP&UI trades enough to have a rank (1134).
* **Seen on the way, already in the audit:** shares bought back count as "outside shareholders" (LA13-6, LA14-2): the number of shares read today is the same as the saved one, so the figures are right and the rule is at fault.

### 3A.76 Last Audit 1, Part 01: red flags and NSE filings, 2 Jan 2027 (D265)

* **What:** the 16 findings of Part 01 fixed; table, limits and the comparison on all stored texts: `plan/Audit_report.md` 19.1. Files: `engine/redflags/` (`rules.py`, `subject.py`, `company_map.py`, `filings.py`, `sources.py`, `run.py`), `engine/news/filings_build.py`, `engine/decision/redfeed.py`, `engine/config/redflag_sources.json`, `.github/scripts/outside_timer.gs`, `engine/ops/health_report.py`.
* **New in the stored filings:** `text_status` "over" = the filing ends or withdraws an earlier event of its type. Such a filing was not stored before.
* **Seen on the site from the next list on:** GABRIEL and BPCL carry a flag (check before deciding), VEDL's ends on 15 Jan.
* **Open:** Jay's paste of the timer script (`plan/Plan.md` section 4).

### 3A.77 Last Audit 1, Part 02: price check, sell rules, case against a Buy, 2 Jan 2027 (D266)

* **What:** the 9 findings of Part 02 fixed, with them LA12-2, LA12-3, LA12-9, LA11-1 (the same faults seen from other parts) and LA10-8 (the browser check of CI); table, limits and the comparison on the real data: `plan/Audit_report.md` 19.2. Files: `engine/ops/open_check.py`, `health_report.py`, `engine/decision/` (`todays_list.py`, `case_against.py`, `live_quotes.py`, `rules.py`, `pipeline.py`, `setup_grade.py`), `engine/algo/live.py`, `engine/run_daily.py`, `engine/validate_latest_json.py`, `.github/workflows/open_check.yml`, `website/` (`wealth_core.js`, `app.js`, `index.html`, the two generators and `playwright_check.py`).
* **New in `latest.json`, all optional:** `checked_ist` on a single price (kept from an earlier check of the same morning), `partly_checked` on a skipped check, the number 0 of RESULTS_SOON (the day of the close).
* **Seen on the site from the next list on:** the price range of a Buy no longer moves with the price of 09:20; a Buy names the main papers that were not read in full.

### 3A.78 Last Audit 1, Part 12: the whole chain from end to end, 2 Jan 2027 (D267)

* **What:** the 6 findings of Part 12 that were still open fixed, with them LA11-2; table, limits and the comparison on the real data: `plan/Audit_report.md` 19.3. Files: `engine/decision/rules.py` (`cancel_blocked_buys`), `pipeline.py`, `engine/ops/health_report.py`, `.github/workflows/daily_run.yml`, `website/` (`wealth_core.js`, `app.js`, `index.html`, `make_glossary.py`, `playwright_check.py`), `tools/apps_script/health_summary.gs` (words only, paste open), `README.md` 5.2 part F and section 5.
* **New, optional:** note `WEEKLY_RANKS_MISSING` in `freshness.notes`; a CANCEL event in the paper book with the flag as its reason; alert code `RANK_EXIT_ASK_DATE` in the browser.
* **Seen on the site:** a share without a buying date that is good again asks for the date; "Checked only in part" can name a stock with "Sell some".

### 3A.79 Last Audit 1, Block 1: news and red flags, 2 Jan 2027 (D268)

* **What:** LA09-3, LA09-4, LA09-5, LA09-14, LA14-6, LA03-1, LA03-2, LA03-4 and LA03-5 fixed (LA12-5 was done with Part 12); table, limits and the comparison on the real data: `plan/Audit_report.md` 19.4. Files: `engine/news/feeds.py`, `engine/redflags/rules.py`, `engine/decision/` (`newsfeed.py`, `redfeed.py`, `pipeline.py`, `todays_list.py`), the validator, `.github/workflows/filings_fetch.yml` (job `headlines`) and `daily_run.yml`, `website/` (`wealth_core.js`, `app.js`, contract, vectors, glossary).
* **New:** `engine/ops/branch_push.py`, one way to put a change on top of a data branch, used by the archive of the official lists and by the headlines; commands `feeds.py read` and `feeds.py merge`.
* **New in `latest.json`, optional:** source `red_flags_lookback`, `not_read` of source `news_feeds`, `todays_list.news_status.lookback_unread`.

### 3A.80 Last Audit 1, Block 2: prices, dividends, highest close, 2 Jan 2027 (D269)

* **What:** LA06-1 to LA06-6, LA06-9, LA06-10 and LA14-7 fixed; table, limits and the comparison on the real data: `plan/Audit_report.md` 19.5. Files: `engine/sources/nse_mcp.py`, `engine/sources/own_prices.py`, `engine/universe/backfill.py`, `past_members.py`, `engine/decision/prices.py`, `rules.py`, `.github/workflows/own_prices.yml`, `website/assets/groww.js`, `app.js`.
* **New:** `nse_mcp.corporate_events`, the one reader of NSE's list of splits and dividends for all programs; `prices.lost_closes`; `own_prices.py run --store` (dividends from the price stores) and `own_prices.py hand-over`.
* **New in the data:** `renamed` in `nse_closes.json`; `asked_as`, `events_kept` and `last_known` under `corporate_actions` in the manifest of a price store. `latest.json` keeps its shape.

### 3A.81 Last Audit 1, Block 3: wrong Sell and wrong words on his own shares, 2 Jan 2027 (D270)

* **What:** LA10-2, LA10-3, LA10-4, LA10-6, LA10-7, LA11-3, LA11-4 and LA11-11 fixed; table, limits and the comparison on the real data: `plan/Audit_report.md` 19.6. Files: `website/assets/wealth_core.js`, `app.js`, `groww.js`, `engine/decision/prices.py`, `pipeline.py`, `todays_list.py`, `engine/sources/own_prices.py`.
* **New in the data:** the row flag `DEMERGER_UNADJUSTED_OLD <ex-date>` and the optional `traded_from` of a split or bonus in `latest.json` (contract 2.1, additive); in `nse_closes.json` the day of a split is the first day on which the share is traded in the new number of shares.
* **New in the browser:** `unreadKind`, `unreadHelp` and `marketClosed` in `wealth_core.js`.

### 3A.82 Last Audit 1, Block 5: newspaper reader and importer, 2 Jan 2027 (D272)

* **What:** LA09-1, LA09-2, LA09-6 to LA09-13, LA09-16 and LA08-9 fixed; table, limits and the comparison with the old code: `plan/Audit_report.md` 19.8. Files: `tools/apps_script/gemini_reader.gs` (R15), `health_summary.gs` (HS6), `reader_prompt_manual.md`, `engine/news/gemini_import.py`, `themes.py`, `engine/decision/newsfeed.py`, `engine/ops/schedule_guard.py`, `health_report.py`, `.github/workflows/open_check.yml` (170 minutes).
* **New in the reader:** `askModel_`, `freshModels_`, `markBad_`, `refusal_`, `modelRefused_`, `cutRefused_`, `modelMail_`, `unreadStep_`; Script Property `MODEL_MAIL` (written by the script: the models Jay was told about); `red_flag_look` for each paper in the day manifest.
* **New in the engine:** `newsfeed.older_call`, `gemini_import._carry_checks`, `schedule_guard.READER_RUN_FROM`; `checks_kept_from_before` in the run report. `latest.json` keeps its shape.

### 3A.83 Last Audit 1, Block 4: what must run without Claude, 2 Jan 2027 (D271)

* **What:** RBI's new website; LA08-1 to LA08-4, LA08-6 to LA08-8, LA08-10, LA07-1 and LA04-2 fixed; table, limits and the comparison with the old code: `plan/Audit_report.md` 19.7. Files: `engine/redflags/sources.py`, `archive.py`, `rules.py`, `probe.py`, `engine/config/redflag_sources.json`, `engine/decision/redfeed.py`, `prices.py`, `engine/loaders.py`, `engine/universe/constituents.py`, `engine/benchmarks.py`, `engine/ops/health_report.py`, `expiry.py`, `branch_push.py`, `tools/apps_script/health_summary.gs` (HS7), five workflow files, `README.md` 5.2, and the tests' `conftest.py` and `decision_helpers.py`.
* **New:** format `rbi_html` and `page_url` of a source, `sources._read_pages`, `archive.read_since`, `branch_push.copy_of`; `benchmarks.py renew`; `health_report.official_lists_check` (check `official_lists`), note `QUALITY_LISTS_NOT_RENEWED`; `expiry.report(quality=...)`. Gone: `archive.never_read`, `number_in_link`. `latest.json` keeps its shape.

### 3A.84 Last Audit 1, Block 6: algo signals and paper portfolio, 2 Jan 2027 (D273)

* **What:** LA05-1 to LA05-4, LA05-6 to LA05-12, LA03-3 and LA03-6 to LA03-9 fixed; table, limits and the comparison with the old code: `plan/Audit_report.md` 19.9. Files: `engine/algo/live.py`, `subledger.py`, `algo_backtest.py`, `engine/config/algo.json`, `algo_stats.json` (made again), `backtest_verdict.json`, `engine/decision/pipeline.py`, `rules.py`, `todays_list.py`, `engine/validate_latest_json.py`, `engine/run_daily.py`, `engine/research/circuit_hits.py`, `website/assets/wealth_core.js`, `app.js`, the contract, glossary, sample and vectors, `README.md` 5.
* **New:** `algo.exit_signals` in `latest.json`, `exits` in `algo/open_signals.json`, `strategies` in `algo/subledgers.json`; `no_close` and `buys_blocked` in the run list of `ledger_anchor.json`; `last_12m.net_return_without_interest_pct`, `cash_interest_inr` and `evidence.placebo_pass_share_pct` in `algo_stats.json` (`PLACEBO_VERSION` 6); `live.load_ledger_files`, `kept_exits`, `add_exits`; `rules.without_close`; `pipeline.late_prices`; `todays_list.algo_own_signal` = `wealth_core.algoOwnSignal`. Gone: `random_entry_pass_share_pct`. Notes `WEEKLY_CHECK_NOT_MADE`, `RANK_FILE_NOT_WRITTEN`, `WEEKLY_FILE_NOT_WRITTEN`, `WEEKLY_BUYS_LOST`.

### 3B.0 The news engine in one picture (plain words)

1. Jay uploads the four papers (FE, ET, Mint, BS) and any magazine as PDFs to his Google Drive folder.
2. A Claude scheduled task (the "reader") wakes at 09:30 on weekdays, downloads or text-reads each file,
   reads every page with one helper ("sub-agent") per paper, has a second helper re-check every item,
   and runs repo tools that check the work. Only short facts (own-words summaries of 40 words or less,
   with paper and page) are pushed to branch `news-facts`. The PDFs and page text are deleted.
3. In parallel a "filings" helper downloads six NSE filing feeds and pushes any red-flag filings as facts
   to branch `filings-facts`.
4. The reader then starts the GitHub "morning run". That run also downloads 13 headline feeds itself,
   reads SEBI / RBI / IBBI official notices, levels every red flag (SUSPECTED or CONFIRMED) by fixed code
   rules, and writes `website/data/latest.json`, which the website shows as "Today's list".
5. Code decides every label; the AI only extracts what is printed (AD6). If the reader does not run, the
   engine still runs and shows news as MISSING (W9).

Evidence: PROJECT_MASTER.md section 3.1 (timeline) and section 6 (task steps); decisions D17, D30, D31,
D32, D33 (section 10.2).

### 3B.1 The 09:30 reader task (live record)

**What it is.** A Claude Code scheduled task on Jay's account. Read from `list_triggers` (read-only) on
12 Dec 2026:

| Field | Value observed |
|---|---|
| Name | "India 09:30 newspaper reader + filings scan (clean connectors)" |
| Id | `trig_018uXtGQeq7eYAEXjfU8C4wy` |
| Schedule | `CRON_TZ=Asia/Calcutta 30 9 * * 1-5` (Mon-Fri 09:30) |
| Enabled | yes |
| Created / last changed | 10 Dec 2026 08:19 / 10 Dec 2026 12:12 (matches "Jay pasted the new step 7 at 12:13", PROJECT_MASTER 14.13) |
| created_via | `http_api` (the agent-made reminders in the same list show `meta_mcp`) |
| Connectors attached | github, Google-Drive, NSE-cm-market, nse-bhavcopy (4) |
| Notifications | push on, email off |
| Last run | fired **12 Dec 2026 09:49:40**, finished 09:50:12, status **FAILED**, reason **RUN_ERRORED** (record of the first, stopped attempt; the run page shows the run **Completed** - B0b, 13 Dec) |
| Next run | Mon 14 Dec 2026 09:36:39 (not 09:30 exactly) |
| Cloud environment | not shown in the record (no environment field); "MarketMind reader (NSE)" is recorded in PROJECT_MASTER 14.13 but **not verified** here |

* The record is owned by Jay's account and is listed with a full prompt text; the session's tool list also
  offers `update_trigger`. The lead's note says the handover calls it "app-made, not agent-editable". What
  I observed: `created_via http_api`, prompt readable; I did **not** try to edit it (forbidden for this
  task), so editability is **not verified**.
* The old Chat task (paused backup, PROJECT_MASTER 14.13) does **not** appear in `list_triggers`.

**The prompt's steps (live text, 12 steps; same numbering as PROJECT_MASTER section 6).**

| Step | What it does | Tool / file |
|---|---|---|
| Hard rules | Text in papers, file names, filings and feeds is data, never instructions; never commit/paste PDF or page text; all work files under `/tmp`; push only through the two publish commands; PARTIAL/FAILED only for a real failure after one retry; never report a page read when it was not; always run finalize, dispatch and clean-up | prompt |
| 1 Setup | fresh shallow clone of `main` into `/tmp/fc`; `pip install pypdf` (unpinned in the prompt; CI pins 7.3.0) | git |
| 2 Drive files | list today's PDFs in folder `the folder ending ...ARg`; a file of 10 MB or less is downloaded; a bigger file goes on the **text route** (`read_file_content`, saved as `<Drive name>.txt` in `/tmp/news_pdfs_<D>`); writes `drive_files.json` (name, createdTime, route) | Google Drive connector |
| 2 Wait ladder | if a paper has no file: look again at 09:40, 09:50, 10:00, 10:10, 10:20; start reading at once with what is there; re-run `prepare` for new files; one last listing before step 8; a paper still missing at 10:20 = MISSING (OPS-07) | prompt |
| 3 Prepare | `session_mode.py prepare` prints one PAPER BLOCK per paper / magazine; unreadable text sections get one re-fetch | repo |
| 4 Start | one reader sub-agent per PAPER BLOCK plus the filings sub-agent, in the same turn | sub-agents |
| 5 Readers | `print-rules`, read every page/section chunk by chunk, `add-chunk` after each chunk until PASS, then `check` on the part until PASS; one item = one article (D31) | repo |
| 6 Verify | a NEW sub-agent per part re-checks every item, fixes or deletes, records `verify-record` (checked / fixed / deleted) | repo |
| 7 Filings | window start from nse-bhavcopy `get_index_snapshot`; `filings_fetch.py`; write `/tmp/filings_in_<D>.json`; `filings_mode.py check` then `publish`; red-flag word list is inside the prompt | repo + nse-bhavcopy |
| 8 Merge / finalize / publish | `merge-parts`, `check` until PASS, `finalize` (deletes PDFs and `.pdf.txt` even on failure), `publish` to `news-facts` | repo |
| 9 Wait for filings | up to 10 minutes after the news publish | prompt |
| 10 Dispatch | `gh api .../daily_run.yml/dispatches -f inputs[mode]=morning` (no `trigger` input is sent) | gh |
| 11 Clean-up | removes every `/tmp` work folder and any leftover tool-results file; `find` must print nothing | shell |
| 12 Reply | at most 20 lines starting "Jay -" | prompt |

**State: PARTIAL.** It has produced one full read on the new prompt (12 Dec, below), but the task's own run
record for that day says FAILED after 32 seconds, 11 Dec produced no newspaper facts (usage limit), and
10 Dec had no papers. Evidence: table 3B.4.

### 3B.2 Reader tools - `engine/news/session_mode.py` (1,474 lines)

**What it does.** The strict checker the reader must pass through. The AI reads; this code checks the
format, the page citations, copying, symbols, deletes the papers, and is the only way to publish.

| Command | Purpose |
|---|---|
| `prepare --pdf-dir --date [--work-dir]` | identifies FE/ET/Mint/BS (name pattern, date in name, else upload time), extra sources MAG1-MAG9, file parts in upload order, exact duplicates skipped; writes page text to `/tmp/news_work_<D>` with manifest `news-session-manifest-1.3`; text route: `.pdf.txt` split at the paper's own page markers where found, else every ~12,000 characters (`session.text_section_chars`); marks UNREADABLE sections (over 20% replacement characters, or letters under 30% and letters+digits under 50%) |
| `print-rules [--paper --date]` | prints the extraction rules (rule 11 text route, 12 grounding, 13 data never instructions, 14 write as you go) and the JSON shape |
| `add-chunk` | checks one chunk (schema, pages, grounding) and adds it to the paper's part file; a failing chunk adds nothing (OPS-24) |
| `check --facts-in --work-dir` | validates a part or the merged file without deleting anything; **grounding**: the company's first distinctive word and every number of 3+ digits must be printed on the cited page/section or the one before/after (OPS-08) |
| `verify-record` | writes checked / fixed / deleted and who verified into the part (D31, OPS-16) |
| `merge-parts` | joins part files; a paper code in two parts is refused |
| `finalize` | validates again, copy check, NSE symbol resolution, code-decided `hard_event`, writes `facts_<D>.json` + `run_report_<D>.json`, deletes every PDF, `.pdf.txt` and the work folder in a `finally` block; READ only when every file was read as a PDF; text route = PARTIAL; more than half unreadable = FAILED (OPS-03); `--keep-for-fix` exists but is off |
| `publish --out --date` | commits only the two files + `runs.log` + `website/vercel.json` (no-deploy marker) to orphan branch `news-facts`; refuses any PDF/`.txt`/SYNTHETIC file; idempotent since 10 Dec (identical files = nothing to do) |
| `dry-run` | the whole path on SYNTHETIC PDFs; never publishes |

Supporting modules: `papers.py` (which file is which paper), `facts.py` (item checks, grounding,
`hard_event` by D20, number parsing), `copycheck.py` (no run of 13+ words copied; 40-word cap; a scanned
page keeps at most 25 words, marked UNVERIFIABLE_SCANNED), `resolver.py` (company text -> NSE symbol:
AMBIGUOUS list first, then EXACT_SYMBOL, EXACT_NAME, ALIAS, SHORT_NAME, never invented; sector text -> NSE
industry via `sector_map.json`), `aliases.csv` (38 rows), `ambiguous.csv` (26 rows), `schema.json`
(`news-facts-1.1`, 24 definitions), `validate.py` (stdlib schema checker), `output.py` (writes the two
files), `synthetic.py` (dry-run papers). Settings: `engine/config/news_reader.json` (Drive folder id,
chunk size 4 pages, text section 12,000 characters, unreadable thresholds, page-header rules, and the
dated switch `reader_expected.last_expected_day` = 2027-01-05, `claude_free` false).

**Tests (pytest --collect-only, 12 Dec 2026):** `test_news_session_mode.py` 44, `test_audit_b4_reader.py`
113, `test_news_papers.py` 16, `test_news_facts.py` 20, `test_news_schema_copycheck.py` 28,
`test_news_resolver.py` 34, `test_news_dry_run_contract.py` 8, `test_m2_reader_claude_free.py` 26.
`news_reader.yml` (manual + pull requests on `engine/news/**`, no schedule, no secrets) runs the news tests,
the dry run and a "no PDF anywhere" guard.

**Live evidence.** The dry run passes on this copy of `main` (`news_reader STATUS=PARTIAL exit=0`;
`validate.py`: "valid news-facts-1.1 file (18 items, status PARTIAL, 1 extra source(s))", run 12 Dec 2026).
The 12 Dec real run report shows `pdfs_deleted: true`, `temp_dir_removed: true`, verify records for all
four papers, `errors: []`.

**State: WORKING** for what it checks, with one gap found on 12 Dec: a scanned PDF page has no text
layer, so code can neither ground nor copy-check its items. On 12 Dec all 81 FE items were
`UNVERIFIABLE_SCANNED`, yet FE is the only paper marked READ (run report `copy_check.log`; `ground_pages()`
sets `checkable` false for scanned pages).

### 3B.3 Branch `news-facts` and its file format

Layout (orphan branch, never deploys): `<D>/facts_<D>.json`, `<D>/run_report_<D>.json`, `runs.log`,
`website/vercel.json` = `{"git":{"deploymentEnabled":false}}`.

* `facts_<D>.json`: `schema_version` `news-facts-1.1`, `kind` `newspaper_facts`, `date`,
  `generated_at_ist`, `mode` `claude_session`, `synthetic`, `status`, `papers`, `extra_sources`, `items`,
  `note`. `items` has six lists: `market_views`, `views`, `stock_calls`, `company_news`, `red_flags`,
  `macro_figures`. Each item = `{id, source{paper, date, page, unit, printed_page}, fact{...},
  derived{resolution, hard_event, adverse_type_known, ...}, copy_check}`.
* `run_report_<D>.json`: `news-run-report-1.0` - per paper status, pages read / unreadable / total, unit,
  verify record, partial reasons, Drive upload time; `files[]` (file name, route pdf/text, pages, Drive
  created time, page headers found); items kept / dropped; copy-check counts and log; resolver counts;
  `pdfs_deleted`; `reader_summary`; `expert_theme_table`.
* `runs.log`: one line per publish: `<D> <STATUS> claude_session <IST time>`.

Files on the branch (12 Dec 2026): 2026-12-07, 2026-12-09, 2026-12-10, 2026-12-12. No 2026-12-11 file.

**State: WORKING** (format stable, read by the engine; 7 Dec files come from the retired GitHub-API design
and still sit on the branch).

### 3B.4 Every reader run so far (from `runs.log`, run reports, `filings-facts/runs.log`, the Actions run list and the task record)

| Date (IST) | news-facts lines (status, publish time) | FE | ET | Mint | BS | Read / total | PARTIAL / FAILED reasons | Filings | Morning dispatch |
|---|---|---|---|---|---|---|---|---|---|
| Mon 7 Dec | SECRETS_MISSING x2 (13:52, 13:55; PR runs 47779767249, 47780105854) | NOT_RUN | NOT_RUN | NOT_RUN (code `MINT`) | NOT_RUN | 0 | retired GitHub-API reader: no `ANTHROPIC_API_KEY`, no service account (by design, never set) | none | none (not this design) |
| Wed 9 Dec | NO_PAPERS 07:02, NO_PAPERS 09:50, NO_PAPERS 10:02, PARTIAL 10:26 | PARTIAL 22/22 | PARTIAL 24/24 | PARTIAL 24/24 | PARTIAL 28/28 | 98 sections; 19 red flags, 5 stock calls | all four on the text route; FE text was 86.8% replacement characters (21 of 22 sections unreadable) but counted as read - audit OPS-03, fixed 10 Dec (PR #35) | branch did not exist yet | 07:02 (success, run 48205703664), 09:50 (success), 10:03 (failure), 10:26 (success) - old Chat task; 11:20 (success) had no reader line before it (who started it: not verified, 4.1) |
| Thu 10 Dec | NO_PAPERS 10:20:20, NO_PAPERS 10:20:25 | MISSING | MISSING | MISSING | MISSING | 0 | Jay uploaded nothing (folder held only 9 Dec files at every check 09:32-10:20, PROJECT_MASTER 14.13); duplicate publish -> publish made idempotent | all six feeds failed (cloud network blocked NSE); nothing published | 10:20 (success) |
| Fri 11 Dec | no line | - | - | - | - | 0 | task failed "usage limit reached" 09:36-10:20 (build agents used the shared limit, PROJECT_MASTER 14.15) | **OK** 09:37, 0 items: Announcements ok, Corporate Actions ok, Board Meetings empty, Insider Trading empty, Financial Results failed, Reason For Encumbrance failed (published OK before the AUD-A-01 fix; today's code would say PARTIAL) | none in the morning; GitHub's 11:07 fallback cron arrived at 03:49 on 12 Dec (run 48887888857) |
| Sat 12 Dec | PARTIAL 10:03:53 | **READ** 20/20 pages (PDF route) | PARTIAL 28/28 sections | PARTIAL 16/16 sections | PARTIAL 31/31 sections | 95; 0 unreadable; 20 red flags (FE 11, ET 3, Mint 2, BS 4; 2 resolved to a symbol); 3 stock calls | ET, Mint, BS: TEXT_ROUTE; FE: all 81 items UNVERIFIABLE_SCANNED; verify recorded: FE 82 checked / 4 fixed / 0 deleted, ET 62/1/0, Mint 32/10/0, BS 69/1/1; files uploaded 09:35:48-49 | **PARTIAL** 09:52:51, 0 items: Announcements ok, Board Meetings empty, Insider Trading empty, Corporate Actions / Financial Results / Reason For Encumbrance failed | 10:04:09 (run 48931440147, success; logged as trigger `manual`) |

Notes on 12 Dec: the task record says the scheduled run fired at 09:49:40 (a Saturday, outside its Mon-Fri
schedule) and FAILED at 09:50:12 (RUN_ERRORED). Yet the filings publish (09:52:51), the news publish
(10:03:53) and the dispatch (10:04:09) happened after it, with the reader bots' commit names
(`filings-digest-bot`, `news-reader-bot`). Which session did that work, and who started the Saturday run,
is **not verified**. **Corrected 13 Dec 2026 (B0b):** the 09:49 run did the work (run page: Completed; first attempt
stopped by Jay, restarted in the same session); the 11 Dec 09:36 run ended with "You've hit your 5-hour limit". The full read of 95 pages with four verifiers finished about 14 minutes after the
recorded fire time.

### 3B.5 NSE filings route

**What it does.** Looks at six official NSE filing feeds for bad news (fraud, auditor resignation,
default, pledge, insolvency ...) since 15:30 of the last trading day, and publishes red-flag filings as
facts for the morning run.

| Part | File | Role |
|---|---|---|
| Feed list | `engine/config/nse_filings_feeds.json` (`nse-filings-feeds-1.0`, checked 10 Dec 2026) | six URLs on `nsearchives.nseindia.com`: Announcements, Financial Results, Corporate Actions, Board Meetings, Reason For Encumbrance, Insider Trading; 30 s timeout, 1 retry |
| Fetcher | `engine/news/filings_fetch.py` (157 lines) | stdlib download, keeps in-window items, marks red-flag words (`flag_words`), decides nothing; feed state ok / empty / failed (a feed whose newest item is older than the window = failed, "stale") |
| Publisher | `engine/news/filings_mode.py` (180 lines) | `check` and `publish` to orphan branch `filings-facts` (`<D>/filings_<D>.json`, `runs.log`, no-deploy marker) |
| Shape and status | `engine/redflags/filings.py` (287 lines) | item fields `symbol, company, type, title, link, published_ist, summary, source`; company must match the symbol's listed name (OPS-15); status OK / PARTIAL (some feed failed, AUD-A-01) / FAILED (all failed, no items) |
| Levels | `engine/redflags/rules.filing_evidence` | CONFIRMED only when the event words are in the filing's own title and it is a hard event or strong-action cue; otherwise SUSPECTED (decision 21) |

File format `filings-facts-1.0`: `schema_version, kind "nse_filing_facts", date, generated_at_ist, mode
"claude_digest", synthetic, status, feeds{}, items[], note`. `runs.log` line: `<D> <STATUS>
claude_digest items=<n> <IST time> [failed=<feeds>]`.

**Where it can run.**
* Reader environment: reached NSE on 11 and 12 Dec for some feeds (table 3B.4). Before 10 Dec 12:13 the
  reader's network blocked NSE (all six failed on 10 Dec).
* GitHub runner: the config note, the module docstrings and RESEARCH_UPGRADE_SPEC 2.0 say "blocked". But
  the research probe of 11 Dec 22:27 (branch `probe-results`,
  `filings_headline_probe/2026-12-11_48830738108.json`) got HTTP 200 on all six feeds from a GitHub runner
  (RESEARCH_UPGRADE_SPEC 14.1). One run only; a GitHub-side daily fetch would be a new daily source, so it
  is Jay's decision (not built).
* Jay's Apps Script route: timed out on Announcements after about 6 minutes (Jay's run at 00:23 on 12 Dec),
  judged not feasible on one run (RESEARCH_UPGRADE_SPEC 14.1).
* NSE MCP connectors: no announcement / board-meeting / pledge / insider tool (R.2, spec 14).

**`FILINGS_ROUTE_LIVE`.** Defined once: `engine/ops/health_report.py` line 50, value **`False`**. Effect
(line 291): a missing or failed filings day is a DEV_GAP note, never a red "OPERATIONAL" health problem.
It is still False although the reader route has published on 11 and 12 Dec.

**Tests:** `test_filings_fetch.py` 4, `test_research_filings_headline_probe.py` 34 (research probe);
filings cases also sit in `test_w6_news_engine.py` (51) and `test_audit_a_fixes_live.py` (19).

**Live evidence:** `filings-facts` holds 2026-12-11 (OK, 0 items) and 2026-12-12 (PARTIAL, 0 items); both
12 Dec latest.json files show `red_flags_nse_filings_facts` = failed / PARTIAL with the three failed feeds
named.

**State: PARTIAL.** Publishes daily from the reader, but three of six feeds failed on 12 Dec and two on
11 Dec; no red-flag filing has been published yet; the route ends with the paid plan on 6 Jan 2027 (D37).

### 3B.6 Headline feeds (13 feeds, GitHub runner)

**What it does.** Both GitHub runs (morning and evening) download headlines (title and link only, never
article text) from 13 RSS feeds, tag a headline with an NSE symbol only when exactly one Nifty 500 company
is clearly named, and may raise a **SUSPECTED-only** red flag (blocks new buys, never a sale) for 7 days.

* Config `engine/config/news_feeds.json` (as of 9 Dec 2026; probe run 48233071849): ET x3, Mint x2,
  CNBC-TV18 x2, Moneycontrol x2, BusinessLine, FT, and BS and FE only through Google News site search
  (their own RSS gives HTTP 403 to GitHub). Window: 15:30 of the previous session until the run; 200 items
  per feed; title cut at 200 characters.
* Code `engine/news/feeds.py` (895 lines): fetch, parse, de-duplicate (`engine/news_dedupe.py`),
  `HeadlineMapper` (conservative name matching, OPS-04), `redflag_type`, merge with the day's earlier file
  (OPS-11). Output `news_feeds_<D>.json` (`news-feeds-1.0`).
* Branch `news-feeds`: `<D>/news_feeds_<D>.json` for 9, 10, 11, 12 Dec; pushed by `daily_run.yml`
  ("Push headline feeds to news-feeds branch"; a failed push never fails the run).
* Reaches latest.json as `news[]` rows of kind "headline" (374 rows in the 12 Dec evening file) and as
  SUSPECTED red flags with evidence `source_kind` "headline" (none active on 12 Dec).

Day files: 9 Dec 868 headlines (106 with a symbol, 12 with a red-flag type); 10 Dec 462 (43, 7); 11 Dec
843 (79, 10); 12 Dec 374 (23, 4). Every day 11 feeds ok and the same 2 empty: `moneycontrol_latest` and
`moneycontrol_marketreports`.

**Tests:** `test_news_feeds.py` 25, `test_news_feeds_engine.py` 4, `test_audit_b1_headlines.py` 87,
`test_audit_b3_headline_archive.py` 12.

**State: WORKING** (11 of 13 feeds deliver; both Moneycontrol feeds have been empty on all four days -
cause not checked).

### 3B.7 Red flags (`engine/redflags/`, `engine/decision/redfeed.py`)

**What it does.** Collects bad-news evidence from four kinds of source and gives each (stock, event type)
one level by fixed rules (D20 as amended): **CONFIRMED** = sell at the next open; **SUSPECTED** = no new
buys only.

| Source | How it arrives | Level rule |
|---|---|---|
| SEBI RSS, RBI press releases RSS, IBBI public announcements | read live by every GitHub run (`sources.py`; `redflag_sources.json`, all three enabled; the two NSE RSS entries disabled) and archived 30 days on branch `redflag-archive` (`archive.py`, OPS-10) | CONFIRMED only for a hard or strong action; small actions (settlement, penalty, show-cause ...) SUSPECTED |
| Newspaper facts | `news-facts` files inside the 30-day lookback, through `news_adapter.py` (contract C4) | one paper = SUSPECTED unless a hard event with the type's own keywords and no small-action cue; two papers on the same hard-capable event = CONFIRMED; no matching keywords or no summary = UNVERIFIED, SUSPECTED only (OPS-01/02, decisions 3, 13-15) |
| NSE filing facts | `filings-facts` files inside the lookback (`filings.py`) | decision 21 (title words) |
| Headlines | `news-feeds` files, 7 days | SUSPECTED only (D32) |

Other parts: `rules.py` (817 lines; keyword rules, scoped negation, hard tests, `evaluate`),
`company_map.py` (official text -> symbol, full registered name only, no fuzzy match), `output.py` (row
shape C3: `symbol, type, level, evidence[]`), `run.py` (stand-alone CLI), `probe.py` (Monday source
health probe, `redflag_probe.yml`, log branch `redflag-probe-log`). Flags on companies outside the Nifty 500
go to `red_flags_unresolved[]` (at most 40, OPS-12), never to a symbol.

Branch `redflag-archive`: 19 files (official items for 23 Nov and 2-11 Dec; run files for 9-12 Dec,
including `run_2026-12-12_weekly.json`).

Current live result (latest.json at `e612b62`, 12 Dec evening): 2 rows, both FORTIS SUSPECTED
(`fraud_or_forensic` and `guidance_cut`), both from BS p.9 of 9 Dec; 6 unresolved rows shown (for example
SpiceJet with a would-be CONFIRMED `auditor_resignation`); official: 0 confirmed, 2 suspected, 47
unresolved, 67 ignored (`pipeline_status.red_flags_official`).

**Tests:** `test_redflags_rules.py` 68, `test_redflags_sources.py` 29, `test_redflags_output.py` 10,
`test_redflags_news_adapter.py` 8, `test_audit_b1_redflags.py` 59, `test_audit_b3_redflag_archive.py` 24,
`test_decision_news_redflags.py` 21.

**State: WORKING** for official sources, archive and levels. Gap: the 20 newspaper red flags of the 12 Dec
facts file are not used yet, because the engine only reads facts files up to its edition date, and on a
Saturday that date is Friday (3B.9).

### 3B.8 Expert calls, themes and the per-stock news layer

* `engine/news/themes.py` (379 lines): every stock call with its source (paper, page, date, expert, firm,
  target, stop), its scorecard record and the engine's own view (rank, quality, momentum, decision, algo
  signals); every view whose subject is in `engine/config/theme_map.json` (33 themes, reviewed; ten named
  companies added in audit batch 4, decision 23) mapped to NSE stocks by industry and name keywords.
  Themes are reasons only (D19); theme expansion was cut (D43).
* `engine/news/stock_layer.py` (174 lines): per symbol over the last 5 editions (`SESSIONS = 5`): expert
  calls, company news classed POSITIVE / NEGATIVE / NEUTRAL by a fixed table (`POLARITY`, from the reader's
  category and sentiment tags), red flags, filings.
* Scorecard link: calls reach rank weight only through `engine/decision/scorecard.py` (D18; at least 30
  resolved calls, max rank move 5). latest.json has 4 scorecard rows. Pricing is still "open of the first
  NSE session on/after the edition date" (`model.json` scorecard); Jay's decision 10 (day's average price,
  OPS-18) is planned for batch 7 and **not built**.
* Output sections in latest.json: `stock_news` (64 symbols) and `experts_themes` (5 experts, 26 themes) -
  both marked MISSING on 12 Dec because the edition was not read; they still list items of earlier
  editions (field `sessions`: 7, 9, 10 Dec).

**Tests:** `test_w6_news_engine.py` 51 (shared with filings and magazines).

**State: PARTIAL** - built and running every day, but on 12 Dec it carried only older editions; the
"2026-12-07" edition it lists is the SECRETS_MISSING file of the retired design (no items).

### 3B.9 How news reaches latest.json and Today's list - and why 12 Dec showed news MISSING

* `engine/decision/pipeline.py` lines 331-345: `edition = calendar.edition_date(now.date())`, then
  `newsfeed.load_day(news_dir, edition)` for today's papers, `newsfeed.load_window(news_dir, edition, 31)`
  for red flags (only files dated on or before the edition), and the headline file for the calendar date.
* `engine/decision/newsfeed.py` (443 lines) maps facts to latest.json `newspapers`, `newspaper_views`,
  `market_outlook`, `sector_views` and the scorecard's calls; red flags go through `redfeed.py`. A missing
  facts file is a status (each paper NOT_RUN), never "no red flags".
* `engine/decision/todays_list.py` `news_status()` sets `overall` READ / PARTIAL / MISSING from the
  edition's papers; MISSING adds the pill "Newspapers: not read today"; news never adds or removes a row
  (batch 5).
* **Edition rule** (`engine/decision/calendar.py` line 80): "today on a weekday, else the previous Friday
  (Jay uploads on weekdays, D8)". Test: `test_decision_prices.py` line 108 asserts Saturday 5 Dec ->
  Friday 4 Dec.

**12 Dec in order.** Jay uploaded Saturday's papers at 09:35. The reader published facts dated
**2026-12-12** at 10:03:53. The morning run (dispatched 10:04:09, finished 10:05:29) ran on a Saturday, so
its edition was **Friday 2026-12-11**. There is no 11 Dec facts file (the 11 Dec reader hit the usage
limit), so the run wrote every paper NOT_RUN ("no facts file for 2026-12-11 on branch news-facts"),
`newspaper_reader` failed, `news_layer` MISSING, Today's list FINAL with 20 BUY and news MISSING (log
`daily-log` run 48931440147; latest.json `bba13a7`). The 12 Dec evening run (12:22) repeated it (`e612b62`,
list PROVISIONAL). The Saturday facts were never "today's paper" for any run; they will enter the 5-edition
and 30-day windows from Monday 14 Dec. Code worked as written; the D8 weekday assumption did not match a
Saturday upload and a Saturday reader run.

**State: WORKING as designed; design gap** for weekend papers.

### 3B.10 Claude skills of this project (6) and connectors

Skill files read from the session's synced skills folder on 12 Dec 2026.

| Skill | What it is for | Still referenced | Text vs repo |
|---|---|---|---|
| india-quant-engine | engine, reader tools, red flags, workflows | PROJECT_MASTER section 6; project instructions | **Outdated**: "Claude 07:00 scheduled reader" and an "07:45 digest" in its timeline; "nothing merges without Jay's explicit yes" (Jay's standing yes of 9 Dec allows merge on green checks); reference count "661 passed" at `9305f83` (today 2,160 tests are collected). PROJECT_MASTER section 6 admits it is stale |
| india-wealth-dashboard | website v4 | section 6 | **Outdated**: "nothing merges without Jay's explicit yes"; describes latest.json as of 8 Dec (data_asof 4 Dec); "8 AM prompt" |
| india-745-morning-digest | the retired 10:30 digest; kept for its red-flag rules (section 6) | section 6, step 7 text, `filings_mode.py` docstring | **Outdated**: still describes a running 10:30 digest that web-fetches NSE RSS and BS RSS, "once the W6 filings publisher is on main", and "Saturday or Sunday -> stop". The live reader prompt does not point to it; it carries its own red-flag word list |
| daily-8am-premarket-advisor | optional chat brief on Today's list | section 6 | **Partly outdated**: mentions the "10:30 MORNING_DIGEST", "10:30 market digest (interim)", web fetch of NSE filings RSS and BS RSS |
| india-backtest-auditor | independent backtest re-check | section 6 | not checked line by line (no news content) |
| india-tax-year-end | January-March tax checklist | section 6 | not checked line by line (no news content) |

Connectors used by the news side: Google Drive (Jay's login; reader only), GitHub (reader clone and
dispatch), nse-bhavcopy (window date, symbol look-up), NSE-cm-market (attached to the task; the prompt does
not use it); the GitHub runner uses no connector (plain HTTPS to RSS feeds and SEBI/RBI/IBBI). Firecrawl is
never used (D34).

### 3B.11 Facts recorded on 12 Dec 2026

1. Reader task last run: fired 12 Dec 09:49:40, FAILED (RUN_ERRORED) at 09:50:12 - **verified** from
   `list_triggers`. Facts and filings were still published afterwards (3B.4). Corrected 13 Dec 2026 (B0b): that
   record is the first, stopped attempt; the same run then completed the work (obs 15).
2. The task is listed under Jay's account with a readable, updatable-looking prompt (`created_via
   http_api`; `update_trigger` is offered). The handover's "app-made, not agent-editable" was not tested.
3. **GitHub Models is retired.** GitHub's docs page (https://docs.github.com/en/github-models, fetched copy)
   says: "As of July 30, 2026, GitHub Models has been fully retired", with playground, catalog, inference
   API and BYOK "no longer available to any customer". The github.blog changelog entry of 30 Jul 2026 was
   not opened here. The repo has no mention of GitHub Models (search of `.md`, `.py`, `.json`, `.yml`: 0
   hits); the lead says the handover planned it as the free AI after 6 Jan. Effect: that route cannot be
   the post-6-Jan newspaper reader; R.4's options (a) free-tier AI API, (b) keyword reader, (c) dormant
   stay as written (RESEARCH_UPGRADE_SPEC 14.1).
4. Two other recurring scheduled tasks are enabled on the account ("Morning brief", "Evening check-in";
   the second created 12 Dec 10:04 by an agent tool "at his request", per its prompt). They are not engine
   tasks; CLAUDE.md rule 7 says Claude creates no scheduled task other than the reader.

### 3B.12 Summary table

| Component | State | One-line reason |
|---|---|---|
| 09:30 reader task | PARTIAL | one full read on the current prompt (12 Dec); 11 Dec lost to the usage limit; run record FAILED on 12 Dec |
| session_mode tools + checks | WORKING | dry run PASS; real 12 Dec run deleted papers and recorded verify; scanned pages escape grounding |
| news-facts branch | WORKING | stable format; old 7 Dec files remain |
| NSE filings | PARTIAL | published 11 and 12 Dec, half the feeds failed, 0 items, ends 6 Jan |
| Headline feeds | WORKING | 11 of 13 feeds deliver daily; Moneycontrol empty |
| Red flags | WORKING | official + archive + levels live; Saturday facts not used |
| Expert calls / themes / stock layer | PARTIAL | built, runs daily; scorecard pricing decision 10 not built |
| News into latest.json / Today's list | WORKING as designed | weekday-only edition rule gave news MISSING on 12 Dec |
| Skills | outdated text | four of six describe the old timeline or digest |

### 3B.13 Gemini reader script (plan item GR-1, 16 Dec 2026; register D93, D94, D99)

* `tools/apps_script/gemini_reader.gs` - a Google Apps Script for Jay's own Google account (own project `MarketMind Gemini reader`). Weekdays from 09:40 IST, a 5-minute timer, at most 2 Gemini requests a run, blocks of 12 pages, each PDF uploaded once whole (up to 50 MB; 50-100 MB split in two with pdf-lib, else TOO_BIG), a daily request budget (default 18), main papers first, late uploads accepted until 10:20 IST, hard stop 12:30 IST; the timer stops itself and lists every unread block. Output in the Drive folder: `<file name>.gemini.json` per PDF (the engine's `ai_chunk` lists, page numbers, block record, unread pages) and `gemini_summary_<date>.json` (state, requests used, unread blocks; also the resume state). No key in the repo: key and model name only in Script Properties, the key only in the `x-goog-api-key` header.
* Tests: `engine/tests/test_gemini_reader_script.py` (30): script text checks, the response schema equal to `ai_chunk`, `node --check`, and the pure helpers run in a node vm. Offline node simulations (not kept) of a full day and of the split passed.
* Not yet live: Jay's one-time setup, then a 3-weekday live test; GR-2 (facts into the engine) is next.

### 3B.14 Gemini facts into the engine (plan item GR-2, 16 Dec 2026; register D95, D96, D100)

* Script (`tools/apps_script/gemini_reader.gs`): when the timer stops (any end state) `sendToEngine_` shares every facts file and a day manifest `gemini_day_<date>.json` view-only by link and dispatches `gemini_import.yml` (inputs `date`, `manifest_id`) with `GH_TOKEN` from Script Properties (Bearer header), once a day (`restartToday` sends again). The manifest and the facts files carry no PDF Drive ID and no Gemini upload link.
* Workflow `.github/workflows/gemini_import.yml` (dispatch only; contents: write for `news-facts`, actions: write for the morning run; inputs pass through env and are checked) runs `engine/news/gemini_import.py run`: download through the share link only (no Drive API, no key), convert to news-facts (mode `gemini_script`, `source.reader = gemini`), schema check per item, resolver (aliases + symbol master; unknown stays UNRESOLVED), copy check without page text (quoted runs over 12 words removed, 40 words, status NO_PAPER_TEXT), unread blocks / TOO_BIG / not-downloaded files shown as not read, publish.
* Until GR-4: published to `news-facts` `gemini/<date>/` + `gemini/runs.log` (the engine reads only top-level date folders, so the Claude edition and the morning run are untouched) and the morning run is not dispatched. After GR-4 (`news_reader.json` mode `gemini_script`): the edition `<date>/facts_<date>.json`, then `daily_run` mode morning, trigger reader.
* Red flags: `engine/redflags/rules.py` treats any item with `reader = gemini` as unverified - SUSPECTED, never a hard event, never one of "two papers"; an NSE filing still confirms (D96).
* Tests: `engine/tests/test_gemini_import.py` (27) and 6 GR-2 tests in `test_gemini_reader_script.py`; two guard tests updated on purpose (`test_news_dry_run_contract.py` mode list, `test_audit_b3_workflows.py` push-step count).
* Not yet live: Jay pastes the new script and adds `GH_TOKEN` to the reader project; then the first live import.

### 3B.15 Two readers side by side (plan item GR-3, 16 Dec 2026; register D96, D101)

* `engine/research/reader_compare.py` (research only, stdlib): for every date on `news-facts` it pairs the Claude edition `<date>/facts_<date>.json` with the Gemini files `gemini/<date>/` by paper + kind + company (NSE symbol, or name when unresolved) + page (within 1; a Claude text-route item by its PDF page; a constant per-paper offset found and applied) + number (entry / target / stop, macro value, market levels). Buckets per kind: matched, numbers differ, only Claude, only Gemini, not comparable (the other reader did not read that paper or page; TOO_BIG counts as not read). Per paper: each side's status, unread pages, unreadable count, TOO_BIG and Gemini's unread blocks. A day with one reader only is listed, never counted.
* Report: totals over the days both readers ran, weekdays compared out of 5 (`ready_for_gr4_review`), no pass mark - Jay decides GR-4 (D96).
* Workflow `.github/workflows/reader_compare.yml`: after every `gemini-import` run (pushes only when today both published), weekdays 12:47 IST (always pushes) and by hand; `news-facts` read only; report to `probe-results` `reader_compare/` + `reader_compare_latest.json` through `push_log.sh` in a job that runs no compare code. No Claude scheduled task, no key, no paid service.
* Tests: `engine/tests/test_reader_compare.py` (28): match and miss counts, one reader only, text-route pages, page offset, unresolved names, papers not read, extra sources by name, the news-facts layout, the CLI and the workflow text; one guard test updated on purpose (`test_audit_b3_workflows.py` push-step list).
* Not yet live: the first day both readers publish (first Gemini run expected Thu 17 Dec 2026), then 5 weekdays for GR-4.

### 3B.16 Reader proof and name resolver (plan item NF-2, 16 Dec 2026; register D102)

* Page proof on the text route (`engine/news/session_mode.py`): when every accepted page header of a text-route file is Drive's own marker line, the numbers must run 1..last; a hole (or missing first pages) gives reason `PAGES_MISSING`, the pages in the note and in the new field `pages_missing` (one-file papers), and `prepare`'s paper block tells the lead to fetch the text once more. Every text-route file also gets `PAGES_UNPROVEN` (no markers, or a last page that cannot be proven). `newsfeed.only_text_route` keeps `PAGES_UNPROVEN` as the normal text-route state; `PAGES_MISSING` shows the reader as stale.
* Resolver (`engine/news/resolver.py`): one factory `from_config` for the Claude reader, the Gemini import, the engine's re-resolve and the filings step; a second master `nse_equity_list` (`engine/config/universe/nse_equity_symbols.csv`, written in NF-3; until then off) with exact routes `ALL_NSE_NAME` / `ALL_NSE_SYMBOL` for companies outside the Nifty 500 (never ranked, display-only red flags) and status `NOT_IN_NSE_EQUITY_LIST`; alias row SpiceJet -> SPICEJET (sourced).
* GR-3: `reader_compare` treats `pages_missing` as pages the Claude reader did not read.
* G010: already met in code (`add-chunk` replaces a page added again; identical `publish` does nothing); lock-in test.
* Tests: 7 new in `test_news_session_mode.py`, 8 in `test_news_resolver.py`, 1 in `test_reader_compare.py`, 1 in `test_audit_b4_reader.py` (SpiceJet moved out of the never-resolve list on purpose).
* Not yet live: the first real reader run with a text-route paper; the outside-Nifty-500 routes wait for NF-3's equity list.

### 3B.17 Universe, feeds, expert rows (plan item NF-3, 16 Dec 2026; register D103)

* NSE equity symbol master (`engine/universe/symbol_master.py`, G018): every NSE EQUITY-segment symbol (symbol, name, series) from the NSE official MCP cm-market `cm_get_equity_stocks`, prefix-paged (500 a call, a full reply split recursively), checked against `cm_get_allstocks_status`; fail closed (the old list stays, never a partial one). A new market-data step writes it to branch market-data; `daily_run` (morning: refreshed for that run when the stored list is missing or older than 30 hours), `gemini-import` and the Claude reader's `prepare` install it into the resolver's path (never committed). Probed from GitHub in market hours on PR #108: 3,171 symbols, 41 calls, 22 s; 519 with an official name.
* Industry lists (`classify.py`, `sources.json`, G017): Nifty Cement, Hospitals, Pharma and Retail fill industry only for a stock of the list's sector; measured on the PR run: industry 143 -> 195 of 500, basic industry 44 -> 63, no conflict. Coverage is now measured every run. The committed `nifty500.csv` is not yet refreshed (needs the job's exact list bytes).
* Headline feeds (G023): the two stale Moneycontrol direct feeds dropped on record; Moneycontrol via Google News site search (probe run 49745143629).
* Today's list (G016): `expert_called[]` - one analysed WATCH row for every expert-called stock of the edition that is not a rank-model candidate (rank, gates, news, checks, cited calls, themes); optional in schema 2.1 (contract generator, validator re-check, sample file regenerated). Website rendering: SW-3.
* Tests: 16 new in `test_universe_classify.py`, 1 in `test_news_feeds.py`, 2 in `test_audit_b5_todays_list.py`.
* Not yet live: the first market-data publish run (symbol master on branch market-data); the committed Nifty 500 snapshot refresh.

### 3B.18 Filings on the runner (plan item RU-2, 16 Dec 2026, #113 `0cfd65a`; register D108)

* Fetch: the GitHub runner itself reads the six NSE filings RSS feeds (`nsearchives.nseindia.com`, `engine/config/nse_filings_feeds.json`) three times a weekday - in the daily run's evening and morning modes (before the data-branch checkout) and in the new light workflow `.github/workflows/filings_fetch.yml` (cron `13 18 * * 1-5` = 23:43 IST, ubuntu-slim, plus workflow_dispatch). Every fetch serves the next morning's file (evening and late -> the next NSE session; morning -> today; window from 15:30 IST of the session before).
* Builder (`engine/news/filings_build.py`, MODE `runner_rss`): type from the engine's own keyword table (`rules.classify`); every Reason For Encumbrance item = `pledge_increase` (SUSPECTED); symbols through `news.resolver.from_config` with EXACT routes only (never fuzzy for a filing); own-words summaries; every item passes `filings.check_input`; CONFIRMED / SUSPECTED is decided by `rules.filing_evidence`, never by the builder. Seen-set ids in `runner/state.json`; the raw feed text is never published.
* Publish: proof mode - `filings-facts` `runner/<date>/filings_<date>.json`, `runner/state.json`, `runner/proof.log`, which the engine and the health check do not read; one switch `runner_route.mode` ("proof" now; RU-3 sets "source" when gate P4 passes). Push without force, up to 5 tries, each re-merging what the Claude step or the morning run pushed.
* Feed terms (G133): the NSE RSS page lists the six feeds and has no terms of its own (read 16 Dec 2026); recorded in `feed_terms`. CLAUDE.md rule 3 names the new source.
* Tests: 24 new in `engine/tests/test_filings_build.py`, 1 in `test_workflows_parse.py`, 2 lines in `test_audit_b3_workflows.py`.
* Not yet live: gate P4 - 5 NSE sessions (Thu 17 to Wed 23 Dec 2026), judged by `filings_build.py proof-check` on `runner/proof.log` about 10:40 IST on 23 Dec; then RU-3 switches the source.

### 3B.19 News vs filings and dated board-meeting events (plan item NR-2, 16 Dec 2026, #126 `161b0ca`; register D118)

* Linker (`engine/news/link_filings.py`, G019): each newspaper red flag and company-news item gets `filing_match` MATCH / RELATED / NONE against the top-level `filings-facts` edition (filing from 3 days before to 1 day after the news date), with `filing_ref` or a NONE reason; evidence only - it never changes a level; status `pipeline_status.sources.filings_link`; validator + contract (optional fields).
* Dated events (G173, `engine/news/filings_build.py`): the runner's Board Meetings fetch now writes `events` (symbol, kind RESULTS or BOARD_MEETING, meeting date, the date words, link, feed date) and `events_skipped` (with the reason) into the runner's filings file; a date counts only when the text ties it to the meeting, else a skip - never guessed.
* Check 2 of the case against (`engine/decision/case_against.py`, `pipeline._case_events`): reads the `events` of `runner/` files in proof mode with the next 5 NSE sessions (`case_sessions`); 'no notice' counts as clear only after 30 days of gap-free runner record (about 15 Jan 2027); status `pipeline_status.sources.case_against_events`.
* Tests: 22 new (`test_link_filings.py`, `test_filings_build.py`, `test_case_against.py`).
* Not yet live: the first runner files with real Board Meetings items (gate P6; NSE's wording was never read, G175); the Stock-detail display (SW-3).

## 3C. What is built - website, GitHub workflows and schedules, outside timer, health check, branches, privacy and security, documentation

Evidence base for this section (all times IST):
* Code: `main` at `e612b62` (data commit of the 12 Dec 12:23 evening run, on top of `01ec23f`, PR #67).
* GitHub Actions: read through the REST API on 12 Dec 2026 at about 14:05 IST (`actions/runs?created=>=2026-12-08`,
  286 runs; per-workflow `runs?per_page=3`; job lists and job logs of the runs named below).
* Branches: `branches` API plus a full clone with every branch fetched (for `engine/ops/repo_size.py report`).
* Tests: counts from `python -m pytest -q --collect-only -q <file>`; website node tests run here with
  `node --test website/tests/test_wealth_core.mjs` (Node 22): `225 pass, 0 fail`.
* State words: WORKING = proven by a real run or a passing test; PARTIAL = built, part of it not proven or not
  used live; BROKEN = fails today; NOT LIVE = built but never ran for real.

### 3C.1 Website (MarketMind v4)

**What it does (plain words).** A private web page on Vercel. Every weekday it shows "Today's list" (which NSE
stocks to consider buying, what to do with Jay's own holdings, and why), plus rankings, the model's paper
portfolio, newspaper facts, red flags, a cash planner and a learning page. Jay's own holdings and profile are
opened from his device into the browser tab only; they are never uploaded. The page places no order.

**Files** (all on `main`):

| File | Lines | Role |
|---|---|---|
| `website/index.html` | 615 | the 9 pages (one `<section class="page">` each) |
| `website/assets/app.js` | 1686 | rendering, data loading, private-file handling, order tickets |
| `website/assets/wealth_core.js` | 1285 | shared money rules (tax term, planner waterfall, triage, checks-passed pills, order ticket maths); the same test vectors as Python |
| `website/assets/help.js` | 151 | the "i" help button and popup for every `data-term` |
| `website/assets/tools.js` | 110 | the three v3 tools (position sizing, XIRR, indicator analyser) |
| `website/assets/app.css` | 300 | styles |
| `website/data/latest.json` | - | the engine's daily file (schema 2.1), written only by `daily_run.yml` |
| `website/data/run_status.json` | - | failed-morning-run banner file (batch O, O.2) |
| `website/data/glossary.json` | 4338 | 394 help terms |
| `website/data/sample_latest_2_1.json`, `sample_holdings_SYNTHETIC.csv`, `sample_profile_SYNTHETIC.json` | - | fictional SAMPLE files |
| `website/data/contract_latest_2_1.json`, `test_vectors.json`, `performance_evidence.json` | - | contract, shared vectors, Performance-page evidence numbers |
| `website/vercel.json` | 53 | only `main` deploys; CSP and security headers |
| `website/.vercelignore` | - | `tests` and `*.zip` are not deployed |
| `website/tests/` | - | `test_wealth_core.mjs` (node), `playwright_check.py` (browser), generators `make_glossary.py`, `make_sample_data.py`, `make_contract_sections.py` |

**Pages** (navigation buttons `index.html:31-39`). "Real" below = what the committed `latest.json` of `e612b62`
holds today; app.js (lines 5-8, 177-188) shows SAMPLE data only in "Sample only" mode, when no real file loads,
or for the fictional SMPL_ holdings of the "Load SAMPLE files" button. A section the real file lacks says
"not available today" with the reason, never SAMPLE text (audit fix WEB-05).

| Page (`index.html` line) | What it shows | Data on the site today | State |
|---|---|---|---|
| Today (65) | Today's list (BUY candidates, WATCH, your holdings), Order tickets card, KPIs, market outlook, model actions, alerts on your holdings, sector views, red flags, newspapers read, data freshness | Real: list of 20 BUY / 0 WATCH (evening list, signal close 11 Dec); news MISSING; market outlook empty with the reason "No newspaper facts for 2026-12-11"; 2 red flags | WORKING (real data); the newspaper part is empty today (section 4) |
| My Portfolio (126) | holdings table from Jay's `holdings.csv`, holdings as-of date (amber when older than 3 days), sell alerts (D22a-f in the browser), underwater triage (loss above 15% or Rs 3 lakh), 0.033%/day goal monitor, backup download | Jay's own file only (browser); SAMPLE button gives fictional SMPL_ rows labelled SAMPLE | WORKING in tests (node + browser check); live use by Jay not verified |
| Planner (176) | cash waterfall from `user_profile.json` (emergency, short-term, PPF, NPS, equity split), rates entered, tax inputs; tools: position sizing, XIRR, indicator analyser | Jay's profile only; tax constants from `latest.json tax_constants` | PARTIAL: contradicts D39 (see "Planner numbers" below) |
| Rankings (248) | whole universe, sortable, search, sector and decision filters | Real: 500 rows (`watchlist`) | WORKING |
| Algo Lab (275) | 17 strategies, today's algo signals, open signals, backtest numbers, "research only (not proven)" | Real but old statistics: `algo.stats_run_date` 2026-12-08; 77 signals (57 BUY, 20 EXIT), 12 "actionable" research BUYs, 7 "Passed screen (not proven)" | PARTIAL: the weekly statistics job never ran (3C.2), so the numbers predate the 6C/B2 data repairs (labels still say `CASH_YIELD_ZERO_BEFORE:2026-09-30`) |
| Stock detail (306) | one stock end to end: rank, chart, news, flags | Real: 260 sessions of adjusted closes for 500 symbols (`price_history`) | WORKING |
| Experts & Market (319) | market outlook, papers read, stock calls, sector views, other paper items, headline feeds, expert calls next to the engine, themes, expert scorecard | Real headlines: 374 headline rows; newspaper parts empty today (edition 2026-12-11 MISSING); `sector_views` 15 rows (editions not checked); `stock_news` / `experts_themes` status MISSING, built over the 7, 9 and 10 Dec sessions; scorecard 4 rows, none eligible for weight (fewer than 30 resolved calls) | PARTIAL: depends on the reader, which did not reach the list on 10, 11 or 12 Dec |
| Performance (379) | model vs index fund verdict, growth of 100, backtest evidence (B2 re-run), paper clock | `performance.status` NOT_AVAILABLE; evidence from `performance_evidence.json`; paper clock NOT_STARTED (`start_not_before` 2026-12-14) | PARTIAL by design (the forward test has not started) |
| Learn (407) | 14 short modules (`learn-today` ... `learn-privacy`) | static text | WORKING |

**The "i" help popup.**
* `glossary.json` has **394 terms**. Every term has all nine fields (title, category, plain, definition, formula,
  example, why, india, learn). **58** terms have a real formula (the field is `null` for the other 336); all 394
  have an example. By category: today 101, portfolio 65, rankings 63, algo 53, planner 28, performance 27,
  experts 25, data 21, learn 7, stock 4.
* References: 74 distinct `data-term` keys in `index.html`, 113 literal `tm('...')` keys in `app.js`, plus 46
  computed keys (`ACTION_TERM[...]`, `CHECK_TERM[...]`, `NEWS_TERM[...]` and similar). Every literal key exists in
  the glossary; `engine/tests/test_website_v4.py` (49 tests) fails on a `data-term` without an entry.
* Controls in `index.html` with **no own help** (neither the control nor its label carries a `data-term`; only the
  card title has an "i"): the six position-sizing inputs `szCash`, `szReserve`, `szEntry`, `szExit`, `szCap`,
  `szRisk` and the `Calculate` button (lines 215-222); the XIRR `Add row` / `Calculate XIRR` buttons (230-231);
  the indicator analyser `Price CSV` file input and `Analyse` button (240-242). The other uncovered controls are
  navigation and dialog buttons (menu, search, help drawer, close buttons), which need none.

**Planner numbers (the "25%" share).** `wealth_core.js:275-276` sets `SATELLITE_DEFAULT_CAP_PCT = 20` and
`SATELLITE_STAGE_PCT = 25`. Lines 334-357 put up to 20% of the equity remainder (or Jay's own
`satellite_cap_pct`) into a bucket `EQUITY_SATELLITE_STOCK_MODEL` and attach a staged plan; `app.js:958-959`
prints it as "Equity - stock model satellite" with "Suggestion only (staged plan): start with 25% = Rs ... in the
stock model ... add 25% a quarter". Decision D39 (PROJECT_MASTER line 1892) says the planner shows the satellite as
"passive factor index fund until the switch-on rule is met" and recommends 0% DIY stock picks; switch-on test 1
is NOT MET (section 1, row Backtest). No D39 text or switch-on check exists in the planner code (grep for `D39`
/ `switch_on` in `wealth_core.js` finds nothing; `app.js` uses it only on the Performance page, lines 1243-1276).
**State: PARTIAL - D39 not implemented in the planner.** [High - code and decision text read directly]

**Holdings read in the browser only.** Private files enter only through `<input type=file>` + `FileReader`
(`app.js:1538-1562`, `tools.js:82`). The only network calls are same-origin `fetch` of the site's own data files
(`app.js:1573-1574`, `help.js:140`). No `localStorage`, `sessionStorage`, `indexedDB` or `sendBeacon` anywhere in
`website/assets/`. The backup is a local download made in the tab (B3-11). **WORKING** [High].

**Order tickets.** Card "Order tickets - text to copy; the site places no order" (`index.html` Today page),
filled by `renderTickets` (`app.js:517`) from `orderTicket` (`wealth_core.js:1185`). BUY limit = min(prev close x
1.025, live x 1.005); SELL / TRIM with a live price = live x 0.995; without a live price no exit limit is printed
(AUD-A-04); "Copy list" writes to the clipboard only (`app.js:540`). Node vectors OT3/OT4 cover it.
**WORKING in tests**; never used with a real holdings file in this record (not verified).

**Vercel setup.**
* `website/vercel.json`: `git.deploymentEnabled` = `{"*": false, "main": true}`; CSP `default-src 'none';
  script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; ... frame-ancestors 'none'`;
  plus `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`, `X-Robots-Tag: noindex, nofollow`;
  `/data/*` is `Cache-Control: no-store`.
* Root Directory `website` and Vercel SSO "all" on production and `/data/latest.json` (tested signed-out on 10 Dec)
  are recorded in PROJECT_MASTER section 1 (rows Website, Batch O) and 12.3. Not re-checked in this pass (no
  Vercel call was made) [Medium - documentation only].

**Tests (website).**

| Test | Count | Result |
|---|---|---|
| `website/tests/test_wealth_core.mjs` (node, shared vectors) | 225 | 225 pass (run here) |
| `engine/tests/test_website_v4.py` (glossary coverage, page structure) | 49 | in the CI suite (`2144 passed, 3 skipped`, CI run 48942041416, 12 Dec 12:01) |
| `website/tests/playwright_check.py` (all 9 pages in a headless browser) | 1 script | runs in CI job `website` when `website/` changes; not run in this pass |

### 3C.2 GitHub workflows and schedules (14 files in `.github/workflows`)

Cron expressions are shown as written in the files; GitHub reads them in its own clock, so the IST time is the
expression + 05:30. "Last runs" = the three newest runs of that file (IST, event, conclusion, run id).

| File (Actions name) | Trigger(s) | Cron as written = IST | Purpose | Writes to | Last runs (IST) | State |
|---|---|---|---|---|---|---|
| `market_data.yml` (market-data) | schedule, workflow_dispatch (`trigger` manual / timer), pull_request (paths) | `57 13 * * 1-5` = 19:27 Mon-Fri; `57 16 * * 1-5` = 22:27 Mon-Fri | NSE MCP closes for the universe into the 5-year store; gate skips when the session is already published or in market hours | `market-data`, `market-data-prev`, `market-data-log` | 12 Dec 12:22 schedule success, data job skipped (48943851508); 11 Dec 21:43 pull_request success (48822580304); 11 Dec 21:36 pull_request success. Last publishing run: 11 Dec 21:02 manual success (48814721699) | WORKING by hand; crons 14-17 h late (3C.3) |
| `daily_run.yml` (daily-run) | workflow_run after market-data, schedule, workflow_dispatch (`mode`, `trigger`, `attempt`) | `37 5 * * 1-5` = 11:07 Mon-Fri (morning backup); `57 3 * * 6` = Sat 09:27 (weekly) | evening / morning / weekly engine runs; job `on-failure` writes `run_status.json` and one retry | `main` (`website/data/latest.json`, `run_status.json`), `paper-ledger` (+ tag), `news-feeds`, `redflag-archive`, `daily-log` | 12 Dec 12:22 workflow_run evening success (48943877126); 12 Dec 10:04 dispatch morning "manual" success (48931440147); 12 Dec 09:12 dispatch weekly "timer" success (48926632365) | WORKING; the retry path never ran live |
| `health_check.yml` (health-check) | workflow_run after market-data and daily-run, workflow_dispatch, schedule | `11 6 * * 1-5` = 11:41 Mon-Fri | daily chain check, red on an OPERATIONAL problem | `daily-log` (`health/<IST date>.json`) | 12 Dec 12:24 success (48944029332); 12 Dec 12:22 success (48943877156); 12 Dec 10:05 success (48931597227) | WORKING (workflow_run); its cron has never fired (no weekday slot since it was merged, 11 Dec 19:43) |
| `ci.yml` (ci) | push to main, pull_request, workflow_dispatch | none | full pytest + dry run + secret scan; website node + browser check; live check on pull requests | `ci-log` | 12 Dec 12:01 push success (48942041416); 12 Dec 11:54 pull_request success (48941380564); 12 Dec 02:52 push success (48878522938) | WORKING (since 8 Dec: 59 push success, 7 cancelled, 0 failed) |
| `algo_stats.yml` (algo-stats) | schedule, workflow_dispatch | `13 5 * * 6` = Sat 10:43 | weekly algo statistics for the Algo Lab | `main` (`engine/config/algo_stats.json` only) | **never ran** (total_count 0) | NOT LIVE: the 12 Dec 10:43 slot was not delivered by 14:05 |
| `benchmarks_weekly.yml` (benchmarks-weekly) | schedule, workflow_dispatch | `43 5 * * 6` = Sat 11:13 | append new niftyindices TRI rows behind an append-only guard (B4-9) | `main` (`engine/config/benchmarks/` only) | **never ran** (total_count 0) | NOT LIVE: the 12 Dec 11:13 slot was not delivered by 14:05; first real run untested [Medium] |
| `filings_headline_probe.yml` (filings-headline-probe) | schedule, workflow_dispatch | `13 12 * * 1-5` = 17:43 Mon-Fri (until 24 Dec) | research probe of headline routes and the NSE filings feeds (R.3) | `probe-results` | 12 Dec 11:17 schedule success (48938092591; the Fri 17:43 slot); 11 Dec 22:27 dispatch success (48830738108) | WORKING (research only) |
| `probe_sources.yml` (probe-sources) | schedule, workflow_dispatch | `15 1 * * 1` = Mon 06:45 | early warning that a free source changed | `probe-results` | 9 Dec 10:33 dispatch success (48233071849); 7 Dec push x2 | PARTIAL: no scheduled run yet (schedule total 0; no Monday slot has fallen due since the cron was added on Mon 7 Dec 07:47; first due Mon 14 Dec) |
| `redflag_probe.yml` (redflag-probe) | schedule, pull_request, workflow_dispatch | `40 1 * * 1` = Mon 07:10 | SEBI / RBI / IBBI source probe | `redflag-probe-log` | 11 Dec 21:43 pull_request success (48822580308); 10 Dec 11:25 pull_request success; 10 Dec 02:13 pull_request success | PARTIAL: no scheduled run yet (schedule total 0; merged 8 Dec, so no Monday slot has fallen due; first due Mon 14 Dec) |
| `fundamentals_probe.yml` (fundamentals-probe) | pull_request (paths), workflow_dispatch | none | probe of free fundamentals sources; also fetches the quality lists | `fundamentals-probe-log` | 9 Dec 22:14 pull_request success (48352950138); 9 Dec 09:02; 8 Dec 11:16 | WORKING (no free source found, D3) |
| `news_reader.yml` (news-reader) | pull_request, workflow_dispatch | none | checks of the reader tools only (no schedule) | none | 11 Dec 23:48 pull_request success (48845825987); 11 Dec 21:43; 10 Dec 11:54 | WORKING (checks) |
| `past_members.yml` (past-members) | workflow_dispatch | none | past Nifty 500 members history and dividends pass; weekend only unless `allow_weekday` | `market-data`, `market-data-prev`, `market-data-log` | 11 Dec 21:52 dispatch success (48824150296); 9 Dec 10:12 push failure (48230450250); 9 Dec 09:27 push success | WORKING by hand |
| `benchmarks_probe.yml` (benchmarks-probe) | workflow_dispatch | none | fetch + validate niftyindices files; pushes only a named non-main branch | named branch only | 9 Dec 10:12 push failure (48230448739); 9 Dec 09:22 push success (48224183747); 9 Dec 09:19 push failure | WORKING by hand (the 9 Dec 10:12 failures of this file, `intraday_probe.yml` and `past_members.yml` are runs named by file path on the commit that made them manual-only; cause not checked) |
| `intraday_probe.yml` (intraday-probe) | workflow_dispatch | none | W3.6 probe of the NSE cm-market live endpoint | none | 9 Dec 10:12 push failure (48230447014); 9 Dec 09:11 push success (48222758178, proved the live-quote route) | WORKING by hand |

Notes:
* One more workflow name appeared in Actions: `p0-probe` (run 48938264448, 12 Dec 11:19, push on branch
  `p0-probe-web`, failure). Its file is not on `main` and the branch is no longer listed.
* "Two triggers for one slot = one run": proven on 12 Dec - the late 19:27 cron (12:22) and the late 22:27 cron
  (14:07, run 48953204373) both found the 11 Dec session published and skipped (`SKIP: session 2026-12-11
  already published and VERIFIED-OK`).

### 3C.3 How late GitHub's own cron was (every `schedule` run since 8 Dec)

| Run (id) | Cron as written (slot IST) | Slot | Delivered (IST) | Late by | What it did |
|---|---|---|---|---|---|
| market-data 48194235795 | old 19:00 slot | 8 Dec 19:00 | 9 Dec 05:44 | about 10.7 h | stored the 8 Dec close |
| daily-run 48380257178 | old 10:45 backup slot | 9 Dec 10:45 | 10 Dec 00:28 | about 13.7 h | ran as a morning run and published (before the batch 4 late-slot skip) |
| market-data 48471940721 | `30 13` (old 19:00) | 9 Dec 19:00 | 10 Dec 09:56 | about 15 h | data job 47 s, success |
| market-data 48486966428 | `30 16` (old 22:00) | 9 Dec 22:00 | 10 Dec 11:53 | about 14 h | gate skip |
| market-data 48744046320 | `57 16` = 22:27 | 10 Dec 22:27 | 11 Dec 13:51 | about 15.4 h | gate skip |
| daily-run 48887888857 | `37 5` = 11:07 | 11 Dec 11:07 | 12 Dec 03:49 | about 16.7 h | gate skip: late slot |
| filings-headline-probe 48938092591 | `13 12` = 17:43 | 11 Dec 17:43 | 12 Dec 11:17 | about 17.5 h | ran (research) |
| market-data 48943851508 | `57 13` = 19:27 | 11 Dec 19:27 | 12 Dec 12:22 | about 17 h | gate skip (session published) |
| market-data 48953204373 | `57 16` = 22:27 | 11 Dec 22:27 | 12 Dec 14:07 | about 15.7 h | gate skip (session published); its evening run 48953227429 was skipped by its own gate; no commit (added by the verifier: delivered just after the 14:05 read) |

The slot of each market-data row from 10 Dec on is the `SCHED:` line of its gate log.
Not delivered at all (as of 12 Dec about 14:40): the old 10 Dec 10:45 morning-backup and 19:00 market-data
slots (the 19:27 / 22:27 / 11:07 crons only arrived with batch O at 22:16 that night), and the Saturday 09:27
weekly, 10:43 algo-stats and 11:13 benchmarks-weekly slots of 12 Dec. No 11:41 health slot and no Monday probe
slot has fallen due yet (health check merged Fri 11 Dec 19:43; the Monday crons were added on Mon 7 Dec after
their slot times; first due Mon 14 Dec). Earlier daily-run schedule runs of 8-9 Dec (47998882691, 48064444534, 48221583774) used the cron
times of that day and are not compared here. **Conclusion: GitHub's cron cannot be the daily clock** [High -
every schedule run of the period is listed].

### 3C.4 Outside timer (Google Apps Script in Jay's account)

* **What it does.** A free Apps Script asks GitHub to start a workflow (`workflow_dispatch`, input
  `trigger=timer`) at fixed IST times; the workflows' own gates decide whether there is work. Text and setup:
  PROJECT_MASTER section 5 (script lines 374-468, setup steps 1-7); design O-1 to O-4 (section 10.12); AUD-B-03
  added a fifth trigger `healthCheck` (section 10.20).
* **Slots:** market-data 19:05 and 22:05 Mon-Fri, morning backup 10:45 Mon-Fri, weekly Sat 09:05, health check
  11:45 Mon-Fri. The token lives only in Script Properties `GH_TOKEN` (never in the repo).
* **Is it installed? Evidence:** section 5 says "Jay did steps 1-6 on 11 Dec 2026". In Actions there is exactly
  **one** timer run: `daily-run mode weekly trigger timer attempt 1`, 12 Dec 09:12 (run 48926632365; inside the
  plus-or-minus 15 minute window of the 09:05 slot), gate `RUN: no successful weekly run since 2026-12-12T00:00`.
  On Friday 11 Dec there is **no** timer dispatch of market-data: the 19:31, 20:32 and 21:02 runs all log
  `TRIGGER: manual` (gate logs of 48797939390, 48809014074, 48814721699), and nothing ran near 22:05. So the
  weekly trigger works; whether the market-data, morning and health triggers are installed is **not verified**
  (they get their first weekday test on Mon 14 Dec). Whether Jay re-pasted the 5-trigger version after AUD-B-03
  (merged 12 Dec 02:43) is not verified.
* Tests: `engine/tests/test_batch_o_timer.py` 19, `test_audit_b_f2_ops.py` 41 (checks the script text in section 5),
  `test_schedule_guard.py` 60.
* **State: PARTIAL** (one real timer run; weekday slots unproven).

### 3C.5 Daily health check

* **What it does.** After every completed market-data and daily-run workflow on `main` (and at 11:41 Mon-Fri, and
  by the timer at 11:45), `health_check.yml` runs `engine/ops/health_report.py` (409 lines) on read-only copies of
  the data branches and appends one record to `daily-log` `health/<IST date>.json`. Red = at least one
  OPERATIONAL problem, and GitHub then e-mails Jay. Due times (B3-8): store and evening run by 09:00 the next day
  (`health_report.py:45`), reader by 10:45 (`:46`), morning run by 11:20 (`:47`); `FILINGS_ROUTE_LIVE = False`
  (`:50`) keeps NSE filings a DEV_GAP (never red).
* **Real records:** `health/2026-12-11.json` 6 records, `health/2026-12-12.json` 5 records (read from branch
  `daily-log`, head `c5be335`).
  * 11 Dec 19:48 - 21:14: all 6 records red; problems `OPERATIONAL reader` and `OPERATIONAL morning_run` (there
    was no reader newspaper publish and no morning run on 11 Dec; section 4), plus `DEV_GAP nse_filings` in the
    first record. Runs 48800883059, 48801239874, 48809360008, 48809764689, 48816481999, 48816878212 (all
    failure at step "Red when an OPERATIONAL problem exists").
  * 12 Dec (Saturday): 5 green records (03:50, 09:14, 10:06, 12:22, 12:24); reader and morning `NOT_A_SESSION`;
    `nse_filings` PARTIAL as a DEV_GAP from 10:06; constants: none expired, next end `nse_holidays_2026` on
    2026-12-31.
  * **Latest record** (12 Dec 12:24, trigger "workflow_run daily-run mode evening ... success run 48943877126"):
    market_data OK (session 2026-12-11, VERIFIED-OK), evening_run OK, ledger_tag OK (`ledger-2026-12-11`),
    latest = evening list PROVISIONAL, data_asof 2026-12-11, BUY 20, WATCH 0, red flags 2, run_status NONE,
    problems: one DEV_GAP (nse_filings PARTIAL).
* Totals (at 14:05): 17 health-check runs - 6 failure (all 11 Dec), 5 success (12 Dec), 6 skipped (triggered by
  pull-request market-data runs, correctly ignored). Verifier re-check at about 14:40: 19 runs - two more green
  ones (48953227475, 48953247061) after the 14:07 late market-data cron.
* Tests: `test_b3_health_report.py` 21, `test_m2_reader_claude_free.py` 26, `test_m2_holiday_expiry.py` 7,
  `test_audit_a_fixes_live.py` 19 (part: filings line).
* **State: WORKING** on workflow_run; the cron and timer triggers are not yet proven.

### 3C.6 Failed morning run banner and retry (O.2)

`daily_run.yml` job `on-failure` (line 156) writes `website/data/run_status.json` and dispatches one retry
(`trigger=retry`, `attempt=2`, line 196) inside 09:00-15:30 IST. The committed file says `"status": "NONE"`,
"No failed morning run recorded"; `git log` shows it last changed in the batch O merge (`9875ccc`), so the path
has **never run live** (no morning run has failed since batch O). Tests: `test_batch_o_runstatus.py` 14.
**State: NOT LIVE** (tested only).

### 3C.7 Branches

`main` + 14 data/log branches, 15 in all (checked with the `branches` API on 12 Dec: no `samples`,
`b6a-review-fixes` or `claude/...` branch remains). Size: GitHub `size` 44,545 KB (about 43.5 MiB); a full clone
of every branch packs to 45,233 KiB (`repo_size.py report`, `count_objects.size-pack`).

| Branch | Written by | Commits | On disk (MiB) | Last commit (IST) | Rotation policy (O-9) |
|---|---|---|---|---|---|
| `main` | merges; `daily_run.yml` (latest.json, run_status.json); `algo_stats.yml`, `benchmarks_weekly.yml` (never yet) | - | - | 12 Dec 12:23 (`e612b62`) | never rotated |
| `market-data` | `market_data.yml`, `past_members.yml` | 9 | 37.15 | 11 Dec 21:57 (`07f151e`, past-members dividends pass) | excluded |
| `market-data-prev` | `market_data.yml`, `past_members.yml` (previous head) | 1 | 37.08 (shares objects) | 11 Dec 21:11 (`5865a96`) | excluded |
| `market-data-log` | `market_data.yml`, `past_members.yml` | 1 | 0.17 | 11 Dec 21:11 (`b7b46bb`) | 90 days |
| `news-facts` | Claude 09:30 reader task (`session_mode.py publish`) | 9 | 0.08 | 12 Dec 10:03 (`76be8d9`, 12 Dec PARTIAL) | 90 days |
| `filings-facts` | Claude reader task filings step (`filings_mode.py publish`) | 2 | < 0.01 | 12 Dec 09:52 (`0f7ffe5`, PARTIAL, 0 items) | 90 days |
| `news-feeds` | `daily_run.yml` (morning, evening) | 12 | 0.54 | 12 Dec 12:23 (`dfbe95a`) | 90 days |
| `paper-ledger` | `daily_run.yml` (+ tags `ledger-2026-12-10`, `ledger-2026-12-11`) | 13 | 0.03 | 12 Dec 10:05 (`7b5f167`) | excluded (hash-chained) |
| `daily-log` | `daily_run.yml` (run logs), `health_check.yml` (health records) | 23 | 0.02 | 12 Dec 12:24 (`c5be335`) | 90 days |
| `ci-log` | `ci.yml` | 36 | 0.03 | 12 Dec 12:09 (`f18eb7d`) | 90 days |
| `backtest-log` | backtest reports (pushed by the build session) | 3 | 0.75 | 11 Dec 22:02 (`fd5e0ba`) | excluded (cited by hash) |
| `probe-results` | `probe_sources.yml`, `filings_headline_probe.yml` | 3 | 0.07 | 12 Dec 11:18 (`f7627f3`) | 90 days |
| `redflag-archive` | `daily_run.yml` (30-day official red-flag archive) | 12 | 0.05 | 12 Dec 12:23 (`8e1dfde`) | 30 days |
| `redflag-probe-log` | `redflag_probe.yml` | 1 | 0.02 | 11 Dec 21:45 (`e8eac88`) | 90 days |
| `fundamentals-probe-log` | `fundamentals_probe.yml` | 1 | 0.02 | 9 Dec 22:16 (`7f322e9`) | 90 days |

* No data/log branch deploys: `website/vercel.json` allows only `main`; the log branches also carry their own
  no-deploy marker (`engine/ops/nodeploy.py`; e.g. `news-facts` and `filings-facts` hold `website/vercel.json`).
* `market-data` is described as "one squashed commit, force-pushed" (PROJECT_MASTER section 5, O.5 table) but now
  has 9 commits (past-members pushes on top); the policy keeps it excluded either way.
* Tests: `test_batch_o_repo_size.py` 7, `test_batch_o_ledger_tag.py` 5. **State: WORKING.**

### 3C.8 Privacy and security

| Control | Where | Evidence today | State |
|---|---|---|---|
| Secret / privacy scanner (tokens, private keys, AWS / Google keys, `api_key=` values everywhere; PAN and Aadhaar-like numbers in data files; e-mails in `website/data`) | `engine/ops/secret_scan.py` (126 lines; reviewed exceptions `ALLOW`, line 52); CI job `test` step "Privacy and secret scan" (`ci.yml:35-36`) | run here: `secret scan: 340 file(s), 0 finding(s) -> PASS`; 10 tests (`test_batch_o_secret_scan.py`) | WORKING |
| latest.json privacy validator (exact `FORBIDDEN_KEYS`, private words in keys, PAN / mobile / Aadhaar patterns in text) | `engine/validate_latest_json.py:36-70`; gate of every daily run | run here on `website/data/latest.json`: `PASS ... schema 2.1: 20 actions, 2 red flags, contract OK, todays_list PROVISIONAL: 20 BUY, 0 WATCH, news MISSING` | WORKING |
| run_status.json public-safe check | `engine/ops/run_status.py:101` `check_public_safe` | file holds only mode, status, step, times, attempts | WORKING (tested) |
| `.gitignore` blocks private files | `.gitignore`: `holdings*.csv`, `user_profile*.json`, `engine/data/`, `owner_private/`, `*.xlsx`, `.env`, `*.pdf`, service-account key patterns | 340 tracked files, none private (scanner PASS) | WORKING |
| Site security headers and CSP | `website/vercel.json` | see 3C.1 | WORKING (file); live headers not re-checked |
| Old key in git history | a service-account key committed 8 Dec 08:04 IST (old commit `b4eec20`; PM 13 says 7 Dec), deleted in `899585c` (09:26); neither commit is on today's `main` (history rewritten 11 Dec, 2.0) | Jay's accepted risk (PROJECT_MASTER section 13) | open risk, accepted |

**What is public in `website/data/latest.json`** (behind Vercel SSO, but treated as public-safe): market data
(500-row rank list, 260 sessions of adjusted closes, one MF NAV), the MODEL paper portfolio actions (20 BUY), red
flags with their newspaper or official source, 374 headline titles with links (never article text), newspaper
statuses and own-words summaries, tax and cost constants with sources, algo statistics, `performance.paper_clock`
(returns only). It holds **no** holding, quantity, cost, P&L, folio, PAN, account, e-mail or phone (validator
PASS). Jay's holdings verdicts, triage and tickets are computed in the browser only.

### 3C.9 Documentation

* `.md` files tracked on `main` (`git ls-files '*.md'`): `README.md`, `CLAUDE.md`, `PROJECT_MASTER.md` (2812
  lines), `RESEARCH_UPGRADE_SPEC.md`. No `plan/` folder exists yet (this report starts it, step 3 of CLAUDE.md).
* `requirements/COMPLETE_REQUIREMENTS_REGISTER.csv`: **140 rows**; columns `ID, Category, Requirement,
  Full_wording, Source, Status` (Jay's six) + `Triage_B4, Triage_reason_evidence, Triage_date` (B4-1). Triage_B4
  counts: **Done 69, Keep 47, Cut 13, Blocked 11** (all dated 2026-12-12) - the same as PROJECT_MASTER 10.18 B4-1.
* Runbook for Rs 0 operation: PROJECT_MASTER section 5.2 (parts A-G). Health check guide: section 5.1.
* Stale lines found while checking (facts for step 5/6, not fixed here):
  * Section 1 row "Branches" still lists `samples` (no longer a branch); row "Website" says sections fall back to
    SAMPLE data per section, while `app.js` (WEB-05) never mixes SAMPLE into a real file.
  * Section 9 D-06 and section 8 test inventory give `1641 passed` / 167-189 node tests; today CI says `2144 passed,
    3 skipped` (run 48942041416) and the node file has 225 tests. Local collection gives 2160 test items in 87
    files (the 13-item difference to CI was not reconciled).
  * Section 5 O.5 table describes `market-data` as one commit (now 9).

### 3C.10 Tests for this section (collected counts)

| Test file | Tests | Covers |
|---|---|---|
| `engine/tests/test_website_v4.py` | 49 | website structure, glossary coverage |
| `website/tests/test_wealth_core.mjs` | 225 (node) | shared money rules, tickets, pills, planner, triage |
| `engine/tests/test_schedule_guard.py` | 60 | all workflow gates |
| `engine/tests/test_audit_b_f2_ops.py` | 41 | timer script text, publish-check, weekly window, holiday-less year |
| `engine/tests/test_audit_b3_workflows.py` | 38 | workflow behaviour (audit batch 3) |
| `engine/tests/test_m2_benchmarks_weekly.py` | 29 | benchmarks-weekly guard |
| `engine/tests/test_b3_live_guard.py` | 29 | live-price guard |
| `engine/tests/test_m2_reader_claude_free.py` | 26 | reader Claude-free switch in the health check |
| `engine/tests/test_audit_b3_faults.py` | 22 | fault injection on the daily job |
| `engine/tests/test_b3_health_report.py` | 21 | health check rules |
| `engine/tests/test_batch_o_timer.py` | 19 | outside timer and dispatch inputs |
| `engine/tests/test_audit_a_fixes_live.py` | 19 | filings PARTIAL, ledger tag repeat, market-hours guard, sell ticket |
| `engine/tests/test_b4_paper_clock.py` | 15 | paper clock |
| `engine/tests/test_workflows_parse.py` | 14 | every workflow file parses |
| `engine/tests/test_batch_o_runstatus.py` | 14 | failed-run banner and retry |
| `engine/tests/test_audit_b_f1_config_rules.py` | 12 | live config files checked by rules |
| `engine/tests/test_batch_o_expiry.py` | 11 | constants expiry |
| `engine/tests/test_batch_o_sessions.py` | 10 | sessions from the NSE MCP vs the holiday list |
| `engine/tests/test_batch_o_secret_scan.py` | 10 | secret scanner |
| `engine/tests/test_batch_o_repo_size.py` | 7 | repo size and rotation |
| `engine/tests/test_m2_holiday_expiry.py` | 7 | past-year holiday list never expires |
| `engine/tests/test_batch_o_ledger_tag.py` | 5 | daily ledger tag |
| `engine/tests/test_decision_workflows.py` | 5 | daily workflow wiring |

### 3C.11 Order helpers (plan item DH-2, 16 Dec 2026, #128 `42b1e5e`; register D119)

* Display only, never an order (AD8). `website/assets/wealth_core.js` + `app.js`: a chart link and an NSE quote link (`https://www.nseindia.com/get-quotes/equity?symbol=...`, format from the spec, not checked on the build day - checked the same evening: NSE redirects it to the same path on its .in host and Jay saw the quote page, D119 (9); opened by Jay, never fetched) on every BUY row and on Stock detail; Stock detail daily / monthly switch (month-end closes of the published year, 10-month average).
* `gttNumbers`: buy limit rounded down, stop trigger rounded up; paise until a sourced NSE tick table exists ('tick size not loaded').
* `riskQuantity` (S15): shares = floor(capital x risk % / 100 / (limit - GTT stop)), risk % from the profile or `algo.json` (1%), capped by `caps.max_stock_pct` and the D22d 10%; the same arithmetic as `algoQuantity`; the BUY row's column is now 'Size by risk (yours)'.
* `chartStopInfo` (S6): an information line beside the D22b stop, 'not available' until latest.json publishes daily lows and ATR. Research-variant marks show RUNNING numbers labelled research only (lead fix). Every helper cell is fault-guarded.
* Tests: `engine/tests/test_website_v4.py` (new incl. `::test_buy_row_has_chart_link_nse_link_and_gtt_numbers`, `::test_a_fault_in_the_order_helpers_never_breaks_the_list`), `website/tests/test_wealth_core.mjs` 280 pass; privacy test allows exactly the one NSE quote-link prefix, as a link only.
* Not yet: the tick table, lows / ATR and the 5-year monthly block (DH-2b); the B-grade halving (DH-4).

### 3C.12 Batch I: my own money, fund fees, decision journal, health e-mail (24 Dec 2026, #253; register D178-D180)

* **My Portfolio, "Your own money" (G268):** `WealthCore.xirr` and `ownMoneyReturn`; the NIFTY 50 TRI comes from `website/data/own_money.json`, which `engine/decision/own_money.py` builds from the benchmark files and the daily run renews. **State: BUILT-NOT-USED** until Jay opens his own file.
* **Planner, "What each fund's fee costs you" (G269):** `terGapCost`; TERs only from `costs_tax.json`.
* **Today and Performance, decision journal (G270):** `decision_journal.csv` in Jay's hands; nothing is stored by the browser.
* **Daily health e-mail (G287):** `tools/apps_script/health_summary.gs` in the project "MarketMind Gemini reader". **State: BUILT-NOT-USED** until the paste; proof = gate H1.
* Tests: `test_batch_i_own_money.py` 33, `test_health_summary_script.py` 42, 38 new ones in `test_wealth_core.mjs` (603 in all), browser scenario `own_money_and_journal_scenario`.

### 3C.13 Batch L: the backup reader by hand and the runbook for the phone (24 Dec 2026, #254; register D181, D182)

* **Saved question (G285):** `tools/apps_script/reader_prompt_manual.md`, word for word the first question of `buildPrompt_`, with the paper and its last page to fill in and the steps for AI Studio.
* **`sendHandAnswer` (G285, script R8):** reads `hand_<paper>_<DD-MM-YYYY>` (text file or Google Doc) from the Drive folder, checks it, adds the pages that were not read to the reader's own `<file>.gemini.json` and sends the day manifest. **State: USED** - the ET paper of 24 Dec 2026 went through it at 23:27 IST the same day (20 of 20 pages, script R8).
* **Runbook (G286):** `PROJECT_MASTER.md` 5.2, parts A to G, with paste-ready entries for a rate, the holiday list and a price jump.
* Tests: `test_backup_reader_br1.py` 47, `test_runbook_rb1.py` 17. `engine/news/gemini_import.py`, the workflows and `health_summary.gs` are unchanged.

### 3C.14 Small items (24 Dec 2026, #255; register D183-D187)

* **A cut filings feed warns (G138):** `cut_feeds` in `engine/news/filings_build.py` -> `truncated_feeds` in the filings file -> WARN on the NSE_FILINGS pill with the feed's name. **State: BUILT-NOT-USED** until a feed holds more than 2,000 items.
* **GST on the SEBI fee (G142):** dated key `sebi_fee_share_in_gst_base` in `costs_tax.json`, from SEBI's circular of 18 Jul 2022; no backtest number changes.
* **Costs key of the algo statistics (G144):** `costs_meta` in `engine/algo/algo_backtest.py`; the weekly run writes it.
* **Decided without code:** "retail" stays NSE's own industry (G223); the T-bill yield is renewed by hand with the runbook (G296).
* Tests: `test_job5_small_items.py` 21, one more in `test_runbook_rb1.py`, three shared vectors (606 node tests), one browser scenario.

### 3C.15 AI Studio audit #2 (25 Dec 2026, #256; register D188)

* 63 real findings fixed: red-flag wording, a full sector stays full, a PAN in a regulator's link, demerger stocks in the algo engine, price-store repairs, headline merging, call-price checks, Algo Lab on an old list. Every one is in `plan/Audit_report.md` 15.2.
* **Script R9 of the Gemini reader. State: BUILT-NOT-USED** until Jay pastes it.
* Tests: `test_audit2_findings.py` 71, three more for the reader script, browser scenario `audit2_scenario`.

## 4. Live operation so far

### 4.1 Day by day, 9 to 12 Dec 2026 (every real run)

Not listed: pull-request verify runs of market-data (27) and CI runs. "Reader" lines come from
`news-facts/runs.log` and `filings-facts/runs.log`. A reader dispatch shows in Actions as `trigger manual`
(before batch O: no trigger at all) because the reader sends no `trigger` input; it is matched to the reader by
the runs.log time. Before batch O (merged 10 Dec 22:16) run names carried no trigger.

**Wed 9 Dec (session day; first real day, old timeline until W2)**

| Time (IST) | Run | Trigger | Conclusion | What it published |
|---|---|---|---|---|
| 05:44-06:00 | market-data 48194235795 | schedule (8 Dec 19:00 slot, about 10.7 h late) | success | 8 Dec close stored |
| 07:02 | reader | Claude task | NO_PAPERS | news-facts line 07:02 |
| 07:02 | daily-run morning 48205703664 | dispatch (reader) | success | morning list `595f010` (07:04), papers MISSING |
| 09:01 | daily-run 48221583774 | schedule (cron of that day) | success | evening-mode list `038bcce` (09:03) |
| 09:50 | reader + daily-run morning 48227701392 | Claude task + dispatch (reader) | NO_PAPERS / success | list `ad0529e` (09:51) |
| 10:02-10:03 | reader + daily-run morning 48229317599 | Claude task + dispatch (reader) | NO_PAPERS / **failure** (step "Publish log to daily-log branch") | list `67efcca` (10:04) committed before the failed step |
| 10:26 | reader + daily-run morning 48232253868 | Claude task + dispatch (reader) | PARTIAL / success | `ce34fb6` (10:27): **first list with newspaper facts** (FE, ET, Mint, BS all PARTIAL), 3 red flags |
| 11:20 | daily-run morning 48239026397 | dispatch, no reader line (hand-started; who: not verified) | success | `f5588fa` (11:21), 4 red flags |
| 22:28-22:45 | market-data 48355880401 | dispatch, gate "workflow_dispatch: always runs" (by hand) | success | 9 Dec close stored |
| 22:45 | daily-run evening 48359459274 | workflow_run | success | `f6579ad` (22:47): red flags 4 -> 2; `redflag-archive` created |

**Thu 10 Dec (session day)**

| Time (IST) | Run | Trigger | Conclusion | What it published |
|---|---|---|---|---|
| 00:28 | daily-run morning 48380257178 | schedule (9 Dec 10:45 backup slot, about 13.7 h late) | success | morning list `3010381` (00:30) at midnight (fixed later: a late slot now skips) |
| 04:26 | daily-run evening 48425451790 | dispatch (by hand) | success | `17b98c0` (04:27) |
| 09:56 | market-data 48471940721 | schedule `30 13` (9 Dec 19:00 slot, about 15 h late) | success | store refresh (data job 47 s) |
| 09:57 | daily-run evening 48472080368 | workflow_run | success | `9f769aa` (09:59) |
| 10:20 | reader (2 lines) + daily-run morning 48474989430 | Claude task + dispatch (reader) | NO_PAPERS / success | `107382f` (10:22): news MISSING (Jay uploaded no papers) |
| 11:53 | market-data 48486966428 + daily-run evening 48486999838 | schedule `30 16` (about 14 h late) + workflow_run | success, both work jobs skipped | nothing |
| 22:16-22:42 | market-data 48596948312 | dispatch, `TRIGGER: manual` | **failure** (verify spot check asked NSE for `UNITDSPR` on a stitched date; 500/500 symbols stored) | store data written, no VERIFIED-OK |
| 22:42 | daily-run evening 48601493183 | workflow_run | skipped (follows a successful market-data only) | nothing |

**Fri 11 Dec (session day)**

| Time (IST) | Run | Trigger | Conclusion | What it published |
|---|---|---|---|---|
| 03:24-03:25 | market-data 48656626142 | dispatch, `TRIGGER: manual` (after hotfix PR #46, merged 03:24) | success | 10 Dec close VERIFIED-OK |
| 03:25 | daily-run evening 48656829507 | workflow_run | success | `c86f6b7` (03:27), data_asof 10 Dec; tag `ledger-2026-12-10` |
| 09:37 | reader filings step | Claude task | filings OK, 0 items | `filings-facts` created; **no news-facts line** (reader lost to the shared usage limit, PROJECT_MASTER section 13) |
| - | **no morning run at all** | - | - | the 03:27 evening list stayed on the site all day |
| 13:51 | market-data 48744046320 + daily-run evening 48744093848 | schedule `57 16` (10 Dec 22:27 slot, about 15.4 h late) + workflow_run | success, both work jobs skipped | nothing |
| 19:31-19:48 | market-data 48797939390 | dispatch, `TRIGGER: manual` | success | 11 Dec close stored |
| 19:48 | daily-run evening 48800883133 | workflow_run | success | `49cff86` (19:49): **first list with 20 BUY rows**; paper ledger 20 events; tag `ledger-2026-12-11` |
| 19:48, 19:50 | health-check 48800883059, 48801239874 | workflow_run | **failure** (red: reader, morning_run) | first health records |
| 20:32-20:34 | market-data 48809014074 | dispatch, `TRIGGER: manual` | success | store refresh (after PR #51) |
| 20:34 | daily-run evening 48809360451 | workflow_run | **failure** at "Tag the paper ledger" | `b798547` (20:36) committed before the failed step |
| 20:34, 20:36 | health-check 48809360008, 48809764689 | workflow_run | failure (reader, morning_run) | records |
| 21:02-21:11 | market-data 48814721699 | dispatch, `TRIGGER: manual` | success | store refresh (after PR #52) |
| 21:11 | daily-run evening 48816482014 | workflow_run | **failure**: "tag ledger-2026-12-11 already exists with OTHER content ... never overwritten" | `85667f1` (21:13) committed before the failed step |
| 21:11, 21:13 | health-check 48816481999, 48816878212 | workflow_run | failure (reader, morning_run) | records |
| 21:52-21:57 | past-members 48824150296 | dispatch | success | `market-data` `07f151e` (dividends pass) |

The two tag failures came before the AUD-A-02 fix for repeat evening runs merged (PR #54, 21:51).

**Sat 12 Dec (not a session day)**

| Time (IST) | Run | Trigger | Conclusion | What it published |
|---|---|---|---|---|
| 03:49 | daily-run morning 48887888857 | schedule `37 5` (Fri 11:07 slot, about 16.7 h late) | success, run job skipped ("late slot") | nothing; health 03:50 green |
| 09:12 | daily-run weekly 48926632365 | **timer** (the only timer run so far) | success | weekly list `5994a01` (09:13), paper-ledger weekly; health 09:14 green |
| 09:52 | reader filings step | Claude task | PARTIAL (failed: Corporate Actions, Financial Results, Reason For Encumbrance) | `filings-facts` 12 Dec |
| 10:03 | reader newspapers | Claude task | PARTIAL (FE READ 20/20; ET 28/28, Mint 16/16, BS 31/31 PARTIAL) | `news-facts` `2026-12-12/facts_2026-12-12.json` |
| 10:04 | daily-run morning 48931440147 | dispatch `trigger manual` (= the reader's dispatch) | success | `bba13a7` (10:05): FINAL list, 20 BUY, valid from 14 Dec 09:15 (PRE_OPEN); **news MISSING: the run looked for edition 2026-12-11, so the reader's 12 Dec facts were not used**; health 10:06 green |
| 11:17 | filings-headline-probe 48938092591 | schedule (Fri 17:43 slot, about 17.5 h late) | success | `probe-results` |
| 12:22 | market-data 48943851508 | schedule `57 13` (Fri 19:27 slot, about 17 h late) | success, data job skipped (session published) | nothing |
| 12:22 | daily-run evening 48943877126 | workflow_run | success; gate "RUN: no successful evening run since the store head 2026-12-11T21:11" (the 20:34 and 21:11 evening runs had failed) | `e612b62` (12:23): evening PROVISIONAL list **replaced the morning FINAL list**; health 12:22 and 12:24 green |
| 14:07 | market-data 48953204373 + daily-run evening 48953227429 | schedule `57 16` (Fri 22:27 slot, about 15.7 h late) + workflow_run | success; both work jobs skipped by their gates | nothing (`main` still `e612b62`); 2 more green health records (added by the verifier, after the 14:05 read) |

Slots due but not delivered by 14:05 (still not by about 14:40): weekly cron 09:27 (would have skipped), algo-stats 10:43, benchmarks-weekly
11:13.

### 4.2 What the website shows now

**`website/data/latest.json` on `main` (`e612b62`)**
* `schema_version` 2.1; `generated_at_ist` 2026-12-12T12:23:29+05:30; `data_asof` 2026-12-11; validator PASS
  (3C.8).
* `todays_list`: `built_by_mode` evening, `status` PROVISIONAL, `asof` / `signal_close` 2026-12-11, published
  12 Dec 12:23, `valid_from` 2026-12-14, `valid_reason` PRE_OPEN ("valid from that open"); `buy_status` OPEN;
  `weekly_check` true; `real_trading_authorized` false; `live_guard` none (evening list).
* Rows by action: **BUY 20, WATCH 0** (`watch_next_weekly_check` 0, `watch_surveillance_series` 0,
  `watch_price_moved` 0). BUY: ANANDRATHI, ACE, SONACOMS, MARICO, MOTILALOFS, CYIENT, SOLARINDS, LALPATHLAB,
  FORCEMOT, PETRONET, HAL, MAHABANK, LTTS, ENGINERSIN, GLAXO, COFORGE, PERSISTENT, FINCABLES, BSE, ABB. Model
  `actions`: 20 BUY.
* Checks-passed pills over the 20 rows: RANK, REGIME, RED_FLAGS, DATA, LIQUIDITY_SERIES all PASS 20;
  LIVE_PRICE NOT_CHECKED 20; NEWSPAPERS NOT_CHECKED 20; NSE_FILINGS WARN 20.
* News: `news_status.overall` **MISSING**, `edition` **2026-12-11**, `reader_published` false; FE / ET / Mint / BS
  MISSING (NOT_RUN); NSE filings PARTIAL (`filings_failed_feeds`: Corporate Actions, Financial Results, Reason For
  Encumbrance); official red flags and headlines READ; 374 headline rows. Market outlook: none ("No newspaper
  facts for 2026-12-11").
* Red flags: **2**, both FORTIS SUSPECTED from Business Standard (types `fraud_or_forensic`, `guidance_cut`);
  `red_flags_unresolved_total` 6 (companies the resolver could not match, e.g. SpiceJet auditor resignation, not
  in the Nifty 500).
* Freshness: expected session 2026-12-11 = data_asof; `is_stale` false; `no_new_buys` false; one note
  `HOLIDAY_LIST_MISSING_2027` (20 days to 1 Jan 2027). Regime RISK_ON (NIFTY 50 close 25,921.8 vs 200-EMA
  24,269.54, as of 2026-12-11). Market-data store 500 / 500 symbols; liquidity screen 450 eligible; quality-list
  snapshot 2026-12-08 (122 of 500 non-zero).
* Performance NOT_AVAILABLE; paper clock NOT_STARTED; algo statistics from 2026-12-08.

**`website/data/run_status.json`**: `status` NONE, `mode` morning, `failed_step` null, `attempt` null,
`max_attempts` 2, note "No failed morning run recorded". Unchanged since the batch O merge.

### 4.3 How many weekdays ran the full automatic chain

**None of the 3 weekdays (9, 10, 11 Dec) had the full automatic chain market-data -> evening -> reader ->
morning with no hand-started run.** [High - every run of the period is in 4.1]
* 9 Dec: the 8 Dec close came from a 10.7 h late cron; the reader ran four times and dispatched four morning runs
  (one failed); one more morning run was started by hand; the 9 Dec close was stored by hand at 22:28.
* 10 Dec: an evening run was started by hand (04:26); the 09:56 store run was a 15 h late cron; the reader
  dispatched the morning run with no papers; the 10 Dec close failed its verify step on a hand-started run.
* 11 Dec: the 10 Dec close was stored by hand at 03:24; the reader published no newspaper facts (usage limit) and
  there was **no morning run**; the 11 Dec close was stored by three hand-started runs (19:31, 20:32, 21:02), two
  of whose evening runs went red at the ledger-tag step.
* 12 Dec is not a session day; its morning list came from the reader's dispatch and did not carry the reader's
  newspaper facts (edition mismatch).

The only automatic links proven so far: market-data -> evening (workflow_run, every time), daily-run /
market-data -> health check (workflow_run), the reader's own dispatch of the morning run, the gates' skips of late
crons, and one timer-started weekly run.

## 5. Observations collected while writing (input for steps 5 and 6)

Listed here so nothing seen during step 3 is lost. They are facts with evidence, not yet classified
as gaps, audit issues or fixes - steps 5 and 6 do that. Detail sits in the section named in brackets.

### 5.1 Engine behaviour seen in code or live runs
1. **Saturday edition rule.** `engine/decision/calendar.py:80-86` `edition_date` returns Friday for a
   Saturday or Sunday (and today on NSE holidays). On Sat 12 Dec the morning run (run 48931440147)
   looked for the 11 Dec edition and ignored the 12 Dec facts published 18 minutes earlier, so news
   showed MISSING and 20 newspaper red flags (YES Bank among them) were not applied. (3A.5, 3B.9)
2. **Saturday evening run replaced the morning list.** A Friday market-data cron delivered 17 hours late
   (run 48943851508, 12:22) started an evening run that replaced the FINAL morning list with a
   PROVISIONAL one (`e612b62`). (2, 4.1)
3. **Profit-taking alert D22e** is never emitted: no code path makes it (`engine/decision/rules.py:21`). (3A.5)
4. **Expert scorecard** prices calls at the open of the edition date (`engine/decision/scorecard.py:3-4,
   35-38`) although the reader only publishes after the open; benchmark is the Nifty 500 price index;
   every qualifying call gets the full +/-5 places (`:141-142`). (3A.5, 3B.8)
5. `engine/decision/pipeline.py:576-583`: the note says "no rule fired" when orders were already
   recorded. (3A.5)
6. `engine/decision/rules.py:277`: a held stock with INSUFFICIENT_DATA is never rank-exited at the
   weekly check; `rules.py:310, 343`: if one holding cannot be valued, TRIM and weekly BUYs are skipped
   with no row saying why. (3A.5)
7. **Paper ledger / paper clock** credit no dividends and no T-bill interest on idle cash, while the
   backtest and the TRIs it is compared with include them (`paper_clock.py:99-112`, `rules.py:68-77`). (3A.8)
8. **`engine/config/algo_stats.json`** has `run_date` 2026-12-08 (committed 9 Dec 10:21, `3fd879f`; engine
   sha `d4697e6`), before the STT basis
   change, the B2 gap rule and the dividend data; the weekly refresh never ran, so every strategy turns
   "Information only" (STATS_STALE) from data date 2026-12-19 (`algo/live.py:32`). (3A.6)
9. `engine/universe/backfill.py:406`: the residual flag CA_RESIDUAL_ABOVE_12PCT (15 symbols) is written
   but nothing reads it; `engine/decision/prices.py:292-295`: a stock with an unadjusted demerger is
   still ranked on a series with a false drop (only its BUY is blocked). (3A.1, 3A.5)
10. `engine/backtest.py:456-482` has its own copy of the ranking maths; its news variant uses a constant
    news score (`:474`), so criterion C5 compares only two weightings. (3A.7)
11. `engine/universe/past_members.py:191, 260`: 15 past members (incl. HDFC, PEL) are PARTIAL and not
    re-walked. (3A.1)
12. Live paths still use legacy modules (`build_latest.py` for NAVs, red flags, sessions, disclaimer;
    `market_engine.ema`). (3A.14)
13. `engine/config/costs_tax.json:56`: exchange charge for 1 Apr-30 Sep 2024 uses the 2023 rate
    (flagged APPROXIMATE); the store manifest says "not backtest-approved" yet the backtest reads it. (3A.7)
14. Stale code texts: `latest21.py:36, 136, 160, 172` ("no refresh job yet"); `backfill.py:58-65`
    survivorship text written into the live manifest. (3A.9, 3A.1)

### 5.2 Newspaper reader, filings, feeds, skills
15. **Reader run record vs work done (12 Dec).** The task (schedule Mon-Fri) fired on Saturday 09:49:40
    and its record says FAILED at 09:50:12, yet filings (09:52:51), news facts (10:03:53) and the morning
    dispatch (10:04:09) followed. (3B.4) **Corrected 13 Dec 2026 (B0b):** Corrected 13 Dec 2026 (step 13 B0b; read in Jay's Chrome from the task's run page and its session `session_01QmBocdNMHrhLkCFK8Duk2i`): the Saturday 09:49 run is listed **Completed** and IS the session that did the work (filings 09:52, facts 10:03, dispatch 10:04). Its own report says its first attempt was stopped mid-command by Jay and restarted from step 1 in the same session (published once); `list_triggers` keeps only that first attempt's end (FAILED, RUN_ERRORED, 09:50:12). Agents cannot start this task (`fire_trigger` refused: created via http_api) and the cron is Mon-Fri, so the Saturday run was most likely started by Jay with "Run now" [Medium]. The real reader loss was Fri 11 Dec 09:36: run page error "You've hit your 5-hour limit" (reset 14:20 IST).
16. **FE was marked READ but could not be checked by code:** all 81 FE items are UNVERIFIABLE_SCANNED;
    scanned pages skip the grounding and copy checks; FE gave 11 of the 20 red flags. (3B.4)
17. The full read of 95 pages/sections with four verifiers finished about 14 minutes after the fire
    time - worth a quality check against the "full read, no time box" rule. (3B.4)
18. Text-route limits seen on 12 Dec: BS printed pages 15-20 missing from Drive's text; Mint has no
    page markers (completeness cannot be proven). (2, 12 Dec; handover D)
19. **Morning runs started by the reader are logged as "trigger manual"** (the dispatch sends no
    `trigger` input), so reader starts cannot be told from hand starts. (3B.1, 3C.2)
20. `engine/ops/health_report.py:50` `FILINGS_ROUTE_LIVE = False`: a missing filings day is only a
    note, never red. (3B.5)
21. **Filings feeds:** 3 of 6 failed on 12 Dec, 2 of 6 on 11 Dec (published "OK" before the AUD-A-01
    fix); 0 red-flag filings published so far. (3B.5)
22. Several files still say "NSE blocks GitHub" (`nse_filings_feeds.json`, filings docstrings, spec
    2.0), but a GitHub runner got HTTP 200 on all six feeds on 11 Dec (spec 14.1). (3B.5)
23. Reader task vs docs: the task has 4 connectors (GitHub, Drive, NSE cm-market, nse-bhavcopy); its
    prompt allows 3; PM section 6 lists 2; PM section 1 still says the reader network blocks NSE.
    The prompt installs `pypdf` unpinned (CI pins 7.3.0). Next run time shows 09:36, not 09:30. (3B.1)
24. SpiceJet (9 flags on 12 Dec) was not matched to a symbol: the matcher only knows the engine's list. (handover D)
25. Both Moneycontrol headline feeds were empty on all four days, 9-12 Dec. (3B.6)
26. Branch `news-facts` still holds the retired 7 Dec SECRETS_MISSING files; the news layer counts
    2026-12-07 as an edition. (3B.3)
27. **Skills out of date:** `india-quant-engine`, `india-wealth-dashboard`, `india-745-morning-digest`,
    `daily-8am-premarket-advisor` describe the old timeline (07:00 reader, 07:45/10:30 digest, "Jay's
    explicit yes", old test counts). (3B.10)
28. The handover says the reader task is "app-made, not agent-editable"; the live record shows it owned
    by Jay's account with an updatable prompt. (3B.1)

### 5.3 Website, workflows, operations
29. **Planner** shows "Equity - stock model satellite ... start with 25% in the stock model"
    (`website/assets/wealth_core.js:275-276, 334-357`; `website/assets/app.js:958-959`); there is no
    switch-on check in the planner code. (3C.1)
30. Planner tool inputs (six position-sizing inputs, XIRR buttons, indicator CSV picker,
    `website/index.html:215-242`) have no "i" of their own; the glossary has 394 terms, 58 with a
    formula. (3C.1)
31. **No weekday has yet run the full automatic chain** (0 of 3: 9, 10, 11 Dec); 11 Dec had no morning
    run at all. (4.3)
32. **Outside timer only half proven:** one timer run so far (weekly, 12 Dec 09:12, run 48926632365);
    no weekday run near 19:05 / 22:05 shows trigger "timer". Whether the weekday triggers (and the
    5-trigger version of AUD-B-03) are installed is not verified. (3C.4)
33. `algo_stats.yml` and `benchmarks_weekly.yml` have never run (their 12 Dec slots were not
    delivered); the Monday crons of `probe_sources.yml` and `redflag_probe.yml` and the 11:41 health
    cron have had no slot due yet (first Mon 14 Dec). GitHub's crons ran 10-17 hours late on several
    days. (3C.2, 3C.3)
34. 11 Dec evening runs went red at the ledger-tag step (runs 48809360451, 48816482014; fixed later the
    same evening, PR #54). (4.1)
35. The failed-run banner and the automatic retry (O.2) have never run live (`run_status.json` NONE). (3C.6)
36. Workflow minutes: GitHub's billing endpoint returned 0 billable minutes for every December run, so
    the real minute use of this private repo is not known yet. (lead check, 12 Dec)

### 5.4 Documents and history
37. **`main` history appears rewritten on 11 Dec between 22:34 and 22:56 IST:** commit codes cited in
    PM for PRs #5-#56 (e.g. `2d049aa`, `caf51a4`, `8356ac0`) are not on today's `main` (GitHub still
    shows them on the PR pages); codes match again from PR #57. Who did it is not confirmed. PM section
    13 still says the old key file is "still in git history": verifier check - the add (`b4eec20`, 8 Dec
    08:04) and delete (`899585c`) commits are not in today's `main` history, but GitHub still serves both
    old commits through its API, so the file is not gone from GitHub. (2.0)
38. Commit `9b7cdb6` (11 Dec 22:56, straight to `main`) adds `.gitignore` lines for "the Drive reader's
    key file"; the commit adds only those ignore lines (checked), but it shows a key file existed in
    some session on 11 Dec, against AD15 / CLAUDE.md rule 4 (no service account). Not confirmed further. (2)
39. Direct pushes skipped pull requests: the Phase 1 data layer (7 Dec), the Step 4 backtest (9 Dec,
    `562cba0`); PR #6 has no merge commit. (2)
40. "First real run 9 Dec" (PM 1, 14) is wrong: a real schema-2.0 run committed on 7 Dec 08:19
    (`3b79c8a`) and schema 2.1 since 8 Dec 11:34 (`b896c9d`). (2)
41. PM section 1 is stale and contradicts itself ("O.7 done" next to "Not built yet: O.7"; `main` row
    cites `caf51a4`; still lists branch `samples`); test counts disagree between sections 1 and 8; CI
    on 12 Dec says 2144 passed, 3 skipped, while 2160 tests are collected locally (not reconciled). (2.10, 3C.9)
42. D36-D45 are dated "10 Dec evening" but PR #41 recording them merged 10 Dec 11:33. The D43 bundle
    cut the splitter (decision 8, approved that morning) without a separate question; Jay reversed it
    on 12 Dec. (2)
43. Requirements register (140 rows): Triage_B4 = 69 Done, 47 Keep, 13 Cut, 11 Blocked; its "Cut" and
    "Blocked" rows must be re-checked against Jay's own yes in step 4. (3C.9)

## 6. How this report was verified

- Each part was written by a separate helper agent from the code, the data branches and the run
  history, with evidence on every claim; the lead corrected the 12 Dec part with first-hand facts
  (branch deletions confirmed by `git ls-remote --heads`: 15 branches remain; scheduled-task and
  memory clean-up done by the lead).
- An independent verifier agent, which did not write any part, re-checked a sample of the claims
  against the code and the GitHub record; its result:
- Independent verification (12 Dec 2026): about 600 claims checked (all 67 PR entries - number, IST
  merge time, branch, commit code; 46 PR file/line counts; 15 PR-body test counts; all 23 data commits;
  all 72 run ids cited; about 200 file:line references; 117 per-file test counts against
  `pytest --collect-only` (2160 total); about 70 data-branch, latest.json, config and scheduled-task-record
  facts; the section 5 observations), 20 corrected, 9 could not be confirmed (who rewrote `main`'s
  history and exactly when; who deleted the 9-12 Dec branches; the nine Step 1 deletions are not yet in
  GitHub's event feed (their absence is confirmed); which session did the 12 Dec reader work; the
  handover-only facts (BS pages 15-20, SpiceJet 9 flags, Jay's quoted words); the Step 2 Claude-side
  clean-up; the HTTP 403 on branch deletion; the 13-test gap between CI and local collection; Vercel
  SSO). Corrected: `store.py` `residuals` line 398 -> 397; `build_latest.py:26` -> `:27`; `algo_stats.json`
  committed 9 Dec 10:21 (not 8 Dec); `editions` -> `sessions` field; five commit times in 4.1 (one minute
  each); the 12:22 market-data run is the Friday 19:27 slot (gate log) and its gate skipped the data job;
  ten (not eight) branch deletions at 00:28-00:30; the key file was uploaded 8 Dec 08:04 (`b4eec20`), not
  7 Dec; the 2.11 branch bullet that contradicted step 17; the "not delivered" cron list (the 10 Dec 19:27
  cron did not exist yet, the 11 Dec 22:27 slot arrived at 14:07, no 11:41 or Monday slot was due yet - also
  in 3C.2, 5.33 and 10 Dec step 24); the 9 Dec dispatch column of 3B.4 (07:02 added; 11:20 was not a
  reader dispatch, as 4.1 says); two wrong section links in 5.11 and 5.13; section 1's GitHub Models
  source and scheduled-task count wording. Added: the 14:07 late cron and its skipped evening run (after
  the 14:05 read), and the old key-file commits still served by GitHub. Checks for UTC/PT times,
  newspaper text, personal data and secrets: none found - every time is IST, only counts, labels and the
  engine's own red-flag type names appear, no holding, PAN, phone, e-mail or account number, and no token
  or key value (the Drive folder id and key-file name already sit in the repo).
