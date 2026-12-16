# MarketMind - the one plan (from 14 Dec 2026, register D91; Gemini reader 16 Dec 2026, D93-D97; re-planned 16 Dec 2026, D104-D106)

This is the plan of record: everything still to build, in the order real dependencies allow. It combines what is left of
`plan/Development_SoFar.md` (the correction plan), `plan/Future_development.md` (the future plan, sections 1-12) and
Sir's additions S1-S17 (`plan/Future_development.md` section 13, register D85). The two old files stay the **detailed
specs** (files, functions and test-first lines per gap ID); gap IDs never change, so every item points to its spec
through its gap IDs. Old batch names (B0-B8, A1-A4, F1-F4, A5-A6, "step 13", "step 14") appear only in section 5.
Open gap rows: 129 after NF-3 on 16 Dec 2026 (`plan/Gaps_list.md` section 17). All times IST.

**How the order works (D104, 16 Dec 2026).** No straight line and no daily cap on items. An item that waits for nothing
is built at once, in that day's wave; items in one wave touch separate files and run in parallel (one sub-agent per
branch, Claude reviews every diff) and merge one after another. An item that waits for an outside event (a live run, a
5-weekday proof, a date, Sir's PC or paste) has a **gate** below: a fixed date and a rule decided in advance, so the
build never stops to ask "what now". **Re-plan check (D105):** whenever a decision is added or changed, every remaining
item is re-checked against it (reason, waits-for, order, scope) and this file is updated before any further build.

**Rules for every item (each a decided rule):** test written first; a fresh clone passes `python -m pytest -q` and
`python engine/run_daily.py --dry-run` (validator PASS, schema 2.1) and the GitHub checks are green before a merge
(AD16, D59); an independent audit after about every two stages (D46); no build work 09:15-11:15 IST on weekdays until the weekday after GR-4 (planned: the last window is Wed 23 Dec 2026; from Thu 24 Dec 2026 build runs at any hour, D74);
Rs 0 spending (D37, D81); no order execution, ever (AD8); paper first for every new rule (D85). Every item starts by
sorting its parts into dead work / waiting / buildable now (D105). The newspapers are read by the Gemini reader from
GR-4 on (D93). Before a wave starts Claude checks every item's files in its spec: two items that share a file run one
after the other the same day, never in parallel. After each wave (= one batch) Claude reports in a short table and waits
for Sir's "go" (Project rule); the next wave is ready to start at once.

## 1. Done so far

| Work | Old name | Result |
|---|---|---|
| Clean-up, records, plans, AI Studio review (workflow steps 1-12) | steps 1-12 | DONE (register D48-D84) |
| Keep-alive and routine dispatches | B0a, B0b | DONE except G052 (dated item D-1 below) |
| The two critical issues (false SELL on an unadjusted demerger; scanned pages stay SUSPECTED) | B1 | DONE (#91, #92) |
| Daily chain and sell-rule correctness, CI minutes cut | B2 | DONE (#90, #94-#96) |
| Independent audit of B1 + B2 and its fixes | A1 | DONE (#98, #100; G157-G162 closed) |
| Repo public, Actions minutes free | D87 | DONE (#99) |
| Sir's additions S1-S17 as plan items, reviewed | PR #89 | DONE (#89; Sir's choices in D85) |
| NF-1 Filings correct (plan item 2) | B3-1 | DONE (#103, 16 Dec 2026; register D98) |
| GR-1 Gemini reader script (plan item 3) | - | BUILT 16 Dec 2026 (register D99; G168, G172 stay open until the 3-weekday live test and the first file over 50 MB) |
| GR-2 Gemini facts into the engine (plan item 4) | - | BUILT 16 Dec 2026 (register D100; G169 open until the first live import on `news-facts` `gemini/<date>/`) |
| GR-3 Two readers side by side (plan item 5) | - | BUILT 16 Dec 2026 (register D101; G170 open until 5 weekdays with both readers are compared) |
| NF-2 Reader proof and name resolver (plan item 7) | B3-2 | DONE 16 Dec 2026 (register D102; G003 / G007 rest = RU-1, G010 prompt = RU-3, G018 symbol master = NF-3; dead by D93 and skipped: G007 section count, G018 MCP_LOOKUP) |
| NF-3 Universe, feeds, expert rows (plan item 8) | B3-3 | BUILT 16 Dec 2026 (PR #108, register D103): NSE equity symbol master (G018; live with the first market-data publish run), industry lists 143 -> 195 of 500 (G017; committed snapshot refresh after that run), Moneycontrol via Google News (G023), `expert_called[]` rows (G016; rendering SW-3). Nothing of NF-3 dead by D93 |
| latest.json size after the dividend factor flags (G158) | first item of this plan | DONE 14 Dec 2026 - see 4.1 |

## 2. Gates - the outside events, each with its date and its rule (decided now)

| Gate | When (IST) | What it proves | Rule if it passes | Rule if it fails |
|---|---|---|---|---|
| **P1** NF-3 live | Wed 16 Dec, market-data run 19:05 (fallback 19:27 / 22:27) | Symbol master on branch `market-data` (G018) | NF-3 follow-ups the same evening after 20:00: snapshot refresh (G017), D103 -> DONE | The next morning run refreshes it (fallback built in NF-3); follow-ups after it |
| **P2** Gemini live, day 1 of 3 | Thu 17 Dec 09:40-10:20, import right after | GR-1 reader and GR-2 import run for real (G168, G169) | Days 2 and 3 on 18 and 21 Dec; G168 / G169 closed on 21 Dec | Cause found and fixed the same afternoon (script fix = Sir re-pastes once); the 3 days restart |
| **P3** GR-3 comparison | 17, 18, 21, 22, 23 Dec; result Wed 23 Dec about 12:47 | How far Gemini can be trusted (G170) | Pass mark of D106 (3): red flags missed by Gemini 0; stock calls found >= 90%, numbers agree >= 95%; every paper fully read on >= 4 of 5 days -> Sir's one-word yes -> GR-4 the same afternoon | Fix goes into RU-1 (24 Dec), 3 more weekdays (24, 28, 29 Dec), switch then; the Claude reader keeps reading until then (5 Jan at the latest) |
| **P4** RU-2 filings proof | 5 weekdays from the first evening run after RU-2 merges (17 Dec): 17, 18, 21, 22, 23 Dec | GitHub fetches the NSE filings itself (G013, R.1b) | Runner route is the filings source; the Claude filings scan becomes a cross-check (RU-3) | Feed-level cause fixed; proof restarts; the Claude scan stays the source until it passes (5 Jan at the latest) |
| **P5** PF-3 proof | 5 NSE weekdays from Mon 28 Dec: 28, 29, 30, 31 Dec and 1 Jan (4 Jan if 1 Jan is a holiday - D-1 tells) | The full daily chain, every day, before 10:40 (G005 proof, G084, G090, G107-G111) | PF-3 records, Check 6 | Cause fixed, the 5 weekdays restart. During P5 only website / display changes merge, else it restarts; D-1 (data only) is the one exception |
| **D-1** dated | Branch by Thu 31 Dec; merge Fri 1 Jan before 09:15 | 2027 NSE holidays and Jan-Mar PPF rate from official sources (G052) | Merged | Not yet published: stays open, re-checked daily; nothing guessed |
| **6 Jan 2027** | Wed 6 Jan | Sir's paid Claude plan ends (D84) | Everything that needs Claude is done by 5 Jan; the core runs at Rs 0 on Gemini + GitHub + Vercel | Any item left open is listed with its spec in the handover prompt (5 Jan) |

## 3. The build order (dated waves)

| When (IST) | Item | What it does (plain words) | Gap IDs (spec) | Old name | Waits for (real) |
|---|---|---|---|---|---|
| Wed 16 Dec - now | **Re-plan PR** | Re-plan PR (this file, register D104-D106, CLAUDE.md rule 12) | - | - | - |
| Wed 16 Dec - after 20:00 | **NF-3 follow-ups** | NF-3 follow-ups (D103: market-data proof, G017 snapshot refresh) | G017, G018 | B3-3 | P1 |
| Thu 17 Dec - wave 1 (from 11:15) | **RU-2 Filings on the runner** | NSE filings RSS fetched by GitHub, evening + 23:40 | G013, G119 (evening run) | B7-2 | - (R.1b decided, D82; G133 feed terms read first) |
| Thu 17 Dec - wave 1 | **SW-1 Scorecard, profit review, MF list** | Scorecard and planner wrong builds; the D22e profit review row; MF NAV list | G030, G031, G037, G035, G071 (NAV list), G123 | B4-1 | - |
| Thu 17 Dec - wave 1 | **MB-1 Costs and config** | Cost constants, TER from AMFI | G061, G059, G060, G058, G050 | B5-1 | - |
| Thu 17 Dec - wave 1 | **OH-1 CI hygiene** | Pinned actions, install line | G102, G097, G076 (install) | B6-1 | - (Sir ticks the SHA-pin setting after merge) |
| Thu 17 Dec - wave 1 | **NR-4 Newspapers after 6 Jan** | Record only: after 6 Jan the papers come from the Gemini reader (D93 replaces D82 #2 'MISSING') | G014 | F1-4 | - (record only, D93) |
| Fri 18 Dec - wave 2 | **SW-2 Publish blocks** | Peak staircase, switch-on block and other published blocks | G073, G074, G070 (block), G040 | B4-2 | SW-1 |
| Fri 18 Dec - wave 2 | **MB-2 Backtest parity** | Backtest matches the live rules; quality modes; TRI reading | G045, G055, G062, G046, G056, G057, G065, G036 (modes), G051 (reading) | B5-2 | - |
| Fri 18 Dec - wave 2 | **MB-3 Ledger and paper clock** | Dividend income in the ledger replay; after-tax value; research variants registered; SELL fill price basis | G041, G047, G053 (registration), G063, G064, G156 | B5-3 | - |
| Fri 18 Dec - wave 2 | **OH-2 Timers and health** | Timer and health-report fixes | G108, G118, G085, G008, G089 | B6-2 | - |
| Fri 18 Dec - wave 2 | **OH-3 Legacy builder** | Old builder retired; watchlist.csv | G098 | B6-3 | - |
| Fri 18 Dec - wave 2 | **DH-1 Case against each BUY** | One or two lines on why a BUY could go wrong (S2) | G145 | F4-1 | - |
| Sat 19 Dec - wave 3 | **SW-3 Website fixes** | Browser parts of SW-1 / SW-2; expert rows on Today | G070, G072, G073, G074, G075, G031, G035, G030, G016 (render) | B4-3 | SW-2 |
| Sat 19 Dec - wave 3 | **MB-4 Performance page** | Honest performance page with TRI files | G048, G049, G057, G047 (page), G051 (TRI files) | B5-4 | MB-2, MB-3 |
| Sat 19 Dec - wave 3 | **OH-4 Contract size and accessibility** | latest.json size budget in the contract; accessibility pass | G082, G100, G076 (axe) | B6-4 | - |
| Sat 19 Dec - wave 3 | **OH-5 Algo evidence** | Algo evidence texts, stats chaining | G067, G086 (chaining), G127, G129 | B6-5 | - |
| Sat 19 Dec - wave 3 | **RN-1 Quality-score adoption** | "Member of any list" = 1, if MB-2's run shows no harm (D82 #3) | G036 (adoption) | F2-1 | MB-2 result |
| Sat 19 Dec - wave 3 | **RN-4 Honest numbers** | Every number net of costs and labelled (S1), cost-drag line | G079, G144 | F2-4 | - |
| Sat 19 Dec - wave 3 | **MG-1 Morning guide and history** | Learn-page guide; dated latest.json history | G081 | F3-1 | - |
| Sat 19 Dec - wave 3 | **MB-5 PC backfill script** | One-time history backfill from Sir's PC | G042 | B5-5 | Sir's PC session Sat 19 or Sun 20 Dec (task #10) |
| Sun 20 Dec | **Check 2** | Independent audit (D46) of everything merged since A1: NF-1..3, GR-1..3, RU-2, SW-1..3, MB-1..4, OH-1..3, RN-1, RN-4, MG-1, DH-1 | - | A2 | waves 1-3 merged; audits NF-1..3, GR-1..3, RU-2, SW, MB, OH, RN-1, RN-4, MG-1, DH-1; fixes the same day |
| Mon 21 Dec - wave 4 | **RN-2 Research variants** | D44 families and walk-forward on the paper clock; adds S4 trend filter (family 6), S6 swing-ATR stop (family 3), S11 winner handling and S14 half-at-1R (family 7), S17 grade replay (family 8) | G053 (engines), G054, G147, G149, G154, G165 (model), G167 (replay) | F2-2 | MB-3 |
| Mon 21 Dec - wave 4 | **RN-3 Algo sub-ledgers** | Per-strategy paper sub-ledgers; adds S10 losing-streak alarm, S13 Turtle 50/20 setting, S14 scale-out exit | G068, G153, G164, G165 (algo) | F2-3 | - |
| Mon 21 Dec - wave 4 | **RN-5 MF review page** | Fund review; adds S12 rolling returns and fall capture | G071 (page), G132, G155 | F2-5 | - |
| Mon 21 Dec - wave 4 | **RN-6 Tax features** | Tax features | G077 | F2-6 | - |
| Mon 21 Dec - wave 4 | **DH-2 Order helpers** | Chart link and monthly view (S3), exact GTT numbers (S7), risk-sized quantity on the ticket's own stop (S15), swing-ATR info line (S6) | G146, G150, G151, G149 (info line) | F4-2 | - |
| Mon 21 Dec - wave 4 | **NR-1 Web articles** | Optional last-resort backup (D93): article bodies only where robots.txt and terms allow; the papers come from the Gemini reader | G015, G130, G131 | F1-1 | - (G148 probe rides its dispatch) |
| Mon 21 Dec - wave 4 | **NR-3 Holdings outside the store + surveillance probe** | Surveillance-series note for holdings outside the store; ASM / GSM / ESM lists probed from GitHub and Apps Script (G022, moved from RU-3) | G022 (rest), G022 (probe) | F1-3 | - (G022 surveillance probe moved here, D106) |
| Tue 22 Dec - wave 5 | **NR-2 News vs filings** | Each news item checked against the NSE filing | G019 | F1-2 | RU-2 |
| Tue 22 Dec - wave 5 | **DH-3 Sector trend** | Sectoral indices in the store; "sector against" tag (S16) | G166 | F4-5 | DH-1 |
| Tue 22 Dec - wave 5 | **DH-5 Portfolio check** | Sir's caps, same-driver warning, Momentum 30 / Quality 30 overlap (S9) | G152 | F4-3 | RN-5, DH-2 |
| Tue 22 Dec - wave 5 | **DH-6 Sector measures** | Bank GNPA / NNPA etc. (S5) - only if the NR-1 probe passes | G148 | F4-4 | G148 probe (NR-1): built if it passes, else closed with the probe record |
| Tue 22 Dec - wave 5 | **MG-2 Market context** | Index P/E and market mood, display only (D82 #12) | G114 | F3-2 | one MCP tools probe (in the item) |
| Tue 22 Dec - wave 5 | **MG-4 Features considered** | V028 / V029 desk study (section 14 of the future spec); V022 cut | G104 (builds) | F3-4 | - |
| Tue 22 Dec - wave 5 | **PF-1 Rehearsal tools** | Z.1 rehearsal, read times, lender list | G091, G011, G103 | B8-1 | - (tools); rehearsal Thu 24 Dec: Sir presses Run at 09:20 (task #6), the Gemini facts spot-checked against the PDFs after 11:15 (G011) - before P5, so the planted failure never lands in the 5-weekday proof |
| Tue 22 Dec - wave 5 | **PF-2 Groww import** | Sir's Groww export read in his browser | G080 | B8-2 | - (code); Sir loads an export to check it (task #11) |
| Wed 23 Dec - wave 6 | **DH-4 Setup grade** | A+ / B / WATCH grade, INCOMPLETE on a data outage; scorecard split (S17; D85 choices: show from 30 trades a grade, halve B on real tickets only at 60+ and Sir's yes) | G167 | F4-6 | DH-3, DH-2 |
| Wed 23 Dec | **Check 3** | Independent audit (D46) of OH-4, OH-5, MB-5, waves 4-5 (PF-1 and PF-2 code included) and DH-4 | - | A3 | waves 4-5 + DH-4; fixes the same day |
| Wed 23 Dec - after 12:47 | **GR-4 Switch to the Gemini reader** | Gemini becomes the newspaper reader; the Claude task stops reading PDFs; health check and `news_reader.json` expect the Gemini run; gemini-import publishes the edition and starts the morning run with trigger reader (G025 code); Gemini red flags stay SUSPECTED until the NSE filing confirms them | G171, G025 (code) | new | P3 pass + Sir's one-word yes |
| Thu 24 Dec | **RU-1 Gemini script update (re-scoped, D106)** | Dead by D106 (1) whatever GR-3 shows: the Claude-route splitter, sidecar, PDF route and scanned pages phase 2. Built: one update of `tools/apps_script/gemini_reader.gs` - 09:15 missing-paper e-mail to Sir from his own account (G005 code), printed page numbers from the page headers (G113), any fix the GR-3 comparison shows | G005 (code), G113, GR-3 fixes; dead: G004, G003 (sidecar), G007 (PDF route), G002 (phase 2) | B7-1 | P3 result (D106); Sir pastes the script once |
| Thu 24 Dec | **RU-3 Reader prompt (one paste; reviewer only, D106)** | After GR-4 the 09:30 task stops reading papers; the one paste makes it a reviewer until 5 Jan: filings cross-check against the runner route, a sanity check of the day's Gemini files, connectors cut to what it uses; the 6 skill cards delivered | G026, G093, G009 / G010 / G021 (closed as dead with the Claude reading, D106) | B7-3 | GR-4; Sir pastes the prompt once (task #8) |
| Thu 24 Dec | **MG-3 Printed page numbers** | Done inside RU-1 (G113 in the Gemini script) | G113 | F3-3 | folded into RU-1 (D106) - closed there |
| Fri 25 Dec (NSE holiday) | **Check 4** | Independent audit (D46) of GR-4, RU-1, RU-3, PF-1 (with the 24 Dec rehearsal), PF-2 and the Check 3 fixes | - | A4 | GR-4, RU-1, RU-3, PF-1 rehearsal; fixes the same day |
| Mon 28 Dec - 1 Jan | **PF-3 Records** | Proof records, 5-weekday proof | G107, G109, G111, G115, G104 (CSV), G106, G090, G136, G137, G005 (proof), G110 | B8-3 | P5 (5 weekdays) |
| Tue 29 Dec | **Check 5** | Independent audit (D46) of RN-2..6, DH-1..6, NR-1..4, MG-1..4 against live runs, and of P5's first days; a fix that touches the daily chain waits for the end of P5 (or restarts it) | - | A5 | P5 running |
| Wed 30 Dec | **MG-5 PC fallback runner** | Plan only until D46 "operational" and Sir's go (D70) | G112 | F3-5 | plan only until D46 'operational' and Sir's go (D70) |
| Thu 31 Dec / Fri 1 Jan | **D-1 Dated item** | 2027 NSE holiday list and Jan-Mar 2027 PPF rate from official sources (G052, D82 #15) | G052 | - | dated (gate D-1) |
| After P5 (1 or 4 Jan) | **Check 6** | Final independent audit; coverage re-run (G110); 6 skill cards refreshed | G110 | A6 | PF-3; coverage re-run (G110); skill cards refreshed (G093) |
| 2-5 Jan | **Spare days: fixes from Check 6; Rs 0 runbook re-read; handover prompt for after 6 Jan** | Spare days: fixes from Check 6; Rs 0 runbook re-read; handover prompt for after 6 Jan | - | - | - |

Every remaining item of the 14 Dec plan is placed above (items 1-5, 7, 8 are done or built - section 1). If a wave
cannot finish in its day, its leftover moves to the next day ahead of that day's wave; a gate never moves for a build.
If P3 fails, GR-4, the RU-1 re-paste and P5 move back by the 3 extra weekdays (P5 then starts the weekday after the
switch); every other item keeps its day.

## 4. Sir's own tasks (only Sir can do them), with their dates

| When (IST) | Task | Time | Gap |
|---|---|---|---|
| Every weekday by 09:30 | Upload the papers to the Drive folder (from 24 Dec a 09:15 e-mail reminds you if none is there) | 2 min, phone | G005 |
| Thu 17 Dec, after OH-1 merges | GitHub: Settings -> Actions -> General -> tick "require actions to be pinned to a full-length commit SHA" (steps in the OH-1 report) | 2 min | G097 |
| Sat 19 or Sun 20 Dec | MB-5: allow the one-time PC backfill; sign in where a page asks (task #10) | about 30 min at the PC | G042 |
| Wed 23 Dec, about 13:00 | GR-4: one-word yes or no on the GR-3 result, read against the D106 pass mark | 1 min, phone | G171 |
| Thu 24 Dec | RU-1: paste the new `gemini_reader.gs` over the old one, run `checkSetup`; RU-3: paste the final reader prompt once and set its connectors (task #8) | about 10 min at the PC | G005, G113, G026 |
| Thu 24 Dec, about 09:20 | PF-1: press "Run workflow" once (daily-run, mode morning, `simulate_failure` on - steps in the PF-1 report); confirm the 19 lender rows (task #6) | 5 min | G091, G103 |
| Any day from 23 Dec | PF-2: load a Groww export in your browser (task #11) | 5 min | G080 |
| When asked | Delete merged branches in GitHub (the cloud session is refused; D59) | 2 min | - |

### 4.1 Item 1 result - latest.json growth from the dividend factor flags (14 Dec 2026)

Method: two real evening runs on the same inputs (market-data branch `07f151e`, data date 11 Dec 2026; same news
inputs, `--now 2026-12-11T19:30+05:30`, nothing persisted), code before #100 (`ada11fe`) vs `main` with #100. Both PASS.

| | Before #100 | After #100 | Growth |
|---|---|---|---|
| Size (raw bytes) | 1,822,913 | 1,959,807 | +136,894 (+7.5%) |
| Size (gzip, what the browser downloads) | 442,152 | 464,212 | +22,060 (+5.0%) |
| `CASH_EVENT_FACTOR` flags | 0 | 2,812 | on 420 of 500 watchlist rows; average 6.7, most 20 a row |
| `UNADJUSTED_CASH_EVENT` flags | 44 | 0 | all read amounts are now factors |

All the growth is in `watchlist` row flags. The flags cover every read dividend in the store (no time window, on
purpose: old lots too), so the file grows by about 560 flags (about 27 KB raw, about 4-5 KB gzip, estimate) a year.
Verdict: acceptable now [High - measured]; the size budget and a compact form of the factor list (if ever needed) go
into OH-4 (G082, contract size). No change made.

## 5. Mapping, old name -> new name

B3-1/2/3 -> NF-1/2/3; B4-1/2/3 -> SW-1/2/3; A2 -> Check 2; B5-1..5 -> MB-1..5; B6-1 -> OH-1, B6-2 -> OH-2, B6-3 -> OH-3,
B6-4 -> OH-4, B6-5 -> OH-5; A3 -> Check 3; B7-1/2/3 -> RU-1/2/3; B8-1/2/3 -> PF-1/2/3; A4 -> Check 4; F1-1..4 ->
NR-1..4; F2-1..6 -> RN-1..6; A5 -> Check 5; F3-1..5 -> MG-1..5; F4-1 -> DH-1, F4-2 -> DH-2, F4-5 -> DH-3, F4-6 -> DH-4,
F4-3 -> DH-5, F4-4 -> DH-6; A6 -> Check 6. "Step 13" = items 2-30 (GR-1..GR-4 added after NF-1 on 16 Dec 2026, D93; B7 moved before B4: RU before SW, Sir 14 Dec 2026, D92); "step 14" = items 31-53. Check 1 = the done A1. GR-1..GR-4 are new (no old name; specs in `plan/Gaps_list.md` section 20).
