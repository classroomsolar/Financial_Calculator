# MarketMind - the one plan (from 14 Dec 2026, register D91; Gemini reader added 16 Dec 2026, D93-D97)

This is the plan of record: the build order and names for everything still to build. It combines what is left of
`plan/Development_SoFar.md` (the correction plan), `plan/Future_development.md` (the future plan, sections 1-12) and
Sir's additions S1-S17 (`plan/Future_development.md` section 13, register D85). Old batch names (B0-B8, A1-A4, F1-F4,
A5-A6, "step 13", "step 14") appear only in the mapping column below. The two old files stay the **detailed
specs**: the files, functions and test-first lines for each gap ID. Gap IDs never change, so every item below points
to its spec through its gap IDs. Open gap rows: 129 after NF-3 on 16 Dec 2026 (`plan/Gaps_list.md` section 17).

**Rules for every item (unchanged, each a decided rule):** one item at a time; test written first; a fresh clone passes
`python -m pytest -q` and `python engine/run_daily.py --dry-run` (validator PASS, schema 2.1) and the GitHub checks are
green before a merge (AD16, D59); after every two stages an independent audit (D46); no build work 09:15-11:15 IST
on weekdays (D74); Rs 0 spending (D37, D81); no order execution, ever (AD8); paper first for every new rule (D85);
Sir decides the order of the S-items (D85: he accepted the order below on 14 Dec 2026). **The newspapers are read by the Gemini reader** (Apps Script in Sir's Google account, free Gemini tier) from item GR-4 on; it replaces the Claude reading of the papers, which costs more usage and ends on 6 Jan 2027 (Sir, 15-16 Dec 2026, D93). The GR items come right after NF-1 for that reason. The reader upgrade (RU) comes right after NF, before SW, because the newspapers stop on 6 Jan 2027 and the reader work needs Claude (Sir, 14 Dec 2026, D92; D84). After each item Claude
reports in a short table and waits for Sir's "go".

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
| latest.json size after the dividend factor flags (G158) | first item of this plan | DONE 14 Dec 2026 - see 2.1 |

## 2. The plan, in build order

| # | Item (new name) | What it does (plain words) | Gap IDs (spec) | Old name | Waits for |
|---|---|---|---|---|---|
| 1 | **Size check** | Measure how much `latest.json` grew from the dividend factor flags | G158 follow-up | - | done (2.1) |
| 2 | **NF-1 Filings correct** | Quiet vs failed feeds; undated / link-less filings kept as SUSPECTED; frozen feed = stale; feed-cap note | G006, G119 (merge), G120, G121, G012, G027, G138 | B3-1 | done 16 Dec 2026 (#103; G119 evening fetch = RU-2, G138 pill WARN = SW-3) |
| 3 | **GR-1 Gemini reader script** | Apps Script in Sir's Google account reads each day's PDFs with Gemini: whole file uploaded once (up to 50 MB; a bigger file is split in two inside the script, else TOO_BIG), read in blocks of about 12 pages, start 09:40 IST, a 5-minute timer, at most 2 blocks a run, a daily request budget under the free limit; one facts JSON per paper in the Drive folder; the timer stops itself. Script kept in the repo without any key | G168, G172 | new | built 16 Dec 2026 (`tools/apps_script/gemini_reader.gs`, register D99); live after Sir's one-time setup at his PC (key and model name in Script Properties), then the 3-weekday live test |
| 4 | **GR-2 Gemini facts into the engine** | The script shares each facts JSON view-only and dispatches a new `gemini-import` workflow (existing `GH_TOKEN`, Actions: write); the runner downloads, converts to the news-facts schema (source `gemini`), resolves names to NSE symbols, runs the copy check, publishes to `news-facts`, then the morning run starts | G169 | new | built 16 Dec 2026 (`engine/news/gemini_import.py`, `.github/workflows/gemini_import.yml`, script `sendToEngine_`; register D100); until GR-4 the facts go to `news-facts` `gemini/<date>/` and the morning run stays with the Claude reader; live after Sir's paste + `GH_TOKEN` |
| 5 | **GR-3 Two readers side by side** | Until GR-4 the Claude reader and the Gemini reader read the same papers; a daily comparison (facts, stock calls, red flags found by one and not the other) shows how far Gemini can be trusted; 5 weekdays | G170 | new | built 16 Dec 2026 (`engine/research/reader_compare.py`, workflow `reader-compare`: after every `gemini-import` run and weekdays 12:47 IST; report on `probe-results` `reader_compare_latest.json`; register D101); then 5 weekdays of runs alongside the next items |
| 6 | **GR-4 Switch to the Gemini reader** | Gemini becomes the newspaper reader; the Claude task stops reading PDFs (keeps the filings scan and checks only until RU-2 and 6 Jan); health check and `news_reader.json` expect the Gemini run; Gemini red flags stay SUSPECTED until the NSE filing confirms them | G171 | new | GR-3 result; Sir's yes |
| 7 | **NF-2 Reader proof and name resolver** | Every newspaper page proven read or PAGES_MISSING; outside names checked against the NSE equity list | G003 (marker), G007 (interim), G010, G018 (resolver) | B3-2 | done 16 Dec 2026 (D102) |
| 8 | **NF-3 Universe, feeds, expert rows** | Industries / themes from official lists; stale feeds dropped; a row for every expert-called stock | G017, G018 (symbol master), G023, G016 | B3-3 | built 16 Dec 2026 (PR #108, register D103); live proof: the first market-data publish run (symbol master on branch market-data), then the committed Nifty 500 snapshot refresh |
| 9 | **RU-1 Splitter and OCR (reduced, D93)** | Gemini (GR-1) now reads images and scanned pages; left here: the Claude-route splitter / OCR only if GR-3 shows Gemini misses pages, and scanned pages phase 2 for the Claude route until 6 Jan | G004, G003 (sidecar), G007 (PDF route), G002 (phase 2), G005 | B7-1 | Sir approves the splitter once (task #7) |
| 10 | **RU-2 Filings on the runner** | NSE filings RSS fetched by GitHub, evening + 23:40 | G013, G119 (evening run) | B7-2 | - |
| 11 | **RU-3 Reader prompt (one paste)** | The single reader-prompt change; connectors; the Claude task also checks the Gemini JSON files (GR-3) and, after GR-4, only scans filings and runs checks | G021, G025, G026, G009 (prompt), G010 (prompt), G022 (probe entry), G113 if answered, G093 (the 6 skill cards; a light refresh was proposed on 14 Dec 2026, the full update here, re-checked at Check 4) | B7-3 | Sir pastes once (task #8); needs Claude (D84) |
| 12 | **Check 2** | Independent audit of NF, GR and RU (D46) | - | A2 | after RU-3 |
| 13 | **SW-1 Scorecard, profit review, MF list** | Scorecard and planner wrong builds; the D22e profit review row; MF NAV list | G030, G031, G037, G035, G071 (NAV list), G123 | B4-1 | - |
| 14 | **SW-2 Publish blocks** | Peak staircase, switch-on block and other published blocks | G073, G074, G070 (block), G040 | B4-2 | after SW-1 |
| 15 | **SW-3 Website fixes** | Browser parts of SW-1 / SW-2; expert rows on Today | G070, G072, G073, G074, G075, G031, G035, G030, G016 (render) | B4-3 | after SW-2 |
| 16 | **MB-1 Costs and config** | Cost constants, TER from AMFI | G061, G059, G060, G058, G050 | B5-1 | - |
| 17 | **MB-2 Backtest parity** | Backtest matches the live rules; quality modes; TRI reading | G045, G055, G062, G046, G056, G057, G065, G036 (modes), G051 (reading) | B5-2 | - |
| 18 | **MB-3 Ledger and paper clock** | Dividend income in the ledger replay; after-tax value; research variants registered; SELL fill price basis | G041, G047, G053 (registration), G063, G064, G156 | B5-3 | - |
| 19 | **MB-4 Performance page** | Honest performance page with TRI files | G048, G049, G057, G047 (page), G051 (TRI files) | B5-4 | after MB-2, MB-3 |
| 20 | **MB-5 PC backfill script** | One-time history backfill from Sir's PC | G042 | B5-5 | Sir's PC session (task #10) |
| 21 | **Check 3** | Independent audit (D46) | - | A3 | after MB-5 |
| 22 | **OH-1 CI hygiene** | Pinned actions, install line | G102, G097, G076 (install) | B6-1 | Sir ticks the SHA-pin setting after merge |
| 23 | **OH-2 Timers and health** | Timer and health-report fixes | G108, G118, G085, G008, G089 | B6-2 | - |
| 24 | **OH-3 Legacy builder** | Old builder retired; watchlist.csv | G098 | B6-3 | - |
| 25 | **OH-4 Contract size and accessibility** | latest.json size budget in the contract; accessibility pass | G082, G100, G076 (axe) | B6-4 | - |
| 26 | **OH-5 Algo evidence** | Algo evidence texts, stats chaining | G067, G086 (chaining), G127, G129 | B6-5 | - |
| 27 | **PF-1 Rehearsal tools** | Z.1 rehearsal, read times, lender list | G091, G011, G103 | B8-1 | Sir: Run workflow on a Z.1 day; 19 lender rows (task #6) |
| 28 | **PF-2 Groww import** | Sir's Groww export read in his browser | G080 | B8-2 | Sir loads an export (task #11) |
| 29 | **PF-3 Records** | Proof records, 5-weekday proof | G107, G109, G111, G115, G104 (CSV), G106, G090, G136, G137, G005 (proof), G110 | B8-3 | 5 weekdays of runs |
| 30 | **Check 4** | Independent audit of all correction work (D46) | - | A4 | after PF-3 |
| 31 | **NR-1 Web articles** | Optional last-resort backup (D93): article bodies only where robots.txt and terms allow; the papers come from the Gemini reader | G015, G130, G131 | F1-1 | (G148 probe rides its dispatch) |
| 32 | **NR-2 News vs filings** | Each news item checked against the NSE filing | G019 | F1-2 | after RU-2 |
| 33 | **NR-3 Holdings outside the store** | Surveillance-series note for holdings outside the store | G022 (rest) | F1-3 | - |
| 34 | **NR-4 Newspapers after 6 Jan** | Recorded: after 6 Jan the newspapers come from the Gemini reader (D93 replaces D82 #2 "MISSING") | G014 | F1-4 | - |
| 35 | **RN-1 Quality-score adoption** | "Member of any list" = 1, if MB-2's run shows no harm (D82 #3) | G036 (adoption) | F2-1 | MB-2 result |
| 36 | **RN-2 Research variants** | D44 families and walk-forward on the paper clock; adds S4 trend filter (family 6), S6 swing-ATR stop (family 3), S11 winner handling and S14 half-at-1R (family 7), S17 grade replay (family 8) | G053 (engines), G054, G147, G149, G154, G165 (model), G167 (replay) | F2-2 | MB-3 |
| 37 | **RN-3 Algo sub-ledgers** | Per-strategy paper sub-ledgers; adds S10 losing-streak alarm, S13 Turtle 50/20 setting, S14 scale-out exit | G068, G153, G164, G165 (algo) | F2-3 | - |
| 38 | **RN-4 Honest numbers** | Every number net of costs and labelled (S1), cost-drag line | G079, G144 | F2-4 | - |
| 39 | **RN-5 MF review page** | Fund review; adds S12 rolling returns and fall capture | G071 (page), G132, G155 | F2-5 | - |
| 40 | **RN-6 Tax features** | Tax features | G077 | F2-6 | - |
| 41 | **Check 5** | Independent audit (D46) | - | A5 | after RN-6 |
| 42 | **MG-1 Morning guide and history** | Learn-page guide; dated latest.json history | G081 | F3-1 | - |
| 43 | **MG-2 Market context** | Index P/E and market mood, display only (D82 #12) | G114 | F3-2 | one MCP tools probe |
| 44 | **MG-3 Printed page numbers** | Only if not done in RU-3 | G113 | F3-3 | - |
| 45 | **MG-4 Features considered** | V028 / V029 desk study (section 14 of the future spec); V022 cut | G104 (builds) | F3-4 | - |
| 46 | **MG-5 PC fallback runner** | Plan only until D46 "operational" and Sir's go (D70) | G112 | F3-5 | Sir's go |
| 47 | **DH-1 Case against each BUY** | One or two lines on why a BUY could go wrong (S2) | G145 | F4-1 | - |
| 48 | **DH-2 Order helpers** | Chart link and monthly view (S3), exact GTT numbers (S7), risk-sized quantity on the ticket's own stop (S15), swing-ATR info line (S6) | G146, G150, G151, G149 (info line) | F4-2 | - |
| 49 | **DH-3 Sector trend** | Sectoral indices in the store; "sector against" tag (S16) | G166 | F4-5 | after DH-1 |
| 50 | **DH-4 Setup grade** | A+ / B / WATCH grade, INCOMPLETE on a data outage; scorecard split (S17; D85 choices: show from 30 trades a grade, halve B on real tickets only at 60+ and Sir's yes) | G167 | F4-6 | after DH-3, DH-2 |
| 51 | **DH-5 Portfolio check** | Sir's caps, same-driver warning, Momentum 30 / Quality 30 overlap (S9) | G152 | F4-3 | after RN-5, DH-2 |
| 52 | **DH-6 Sector measures** | Bank GNPA / NNPA etc. (S5) - only if the NR-1 probe passes | G148 | F4-4 | G148 probe |
| 53 | **Check 6** | Final independent audit; coverage re-run (G110) | G110 | A6 | after DH-6 |

**Dated item (outside the order, done on its date):** **D-1** 2027 NSE holiday list and Jan-Mar 2027 PPF rate from
official sources (G052, D82 #15): branch ready by 31 Dec 2026, merged on 1 Jan 2027 before 09:15 IST, when NSE and the
government have published them.

### 2.1 Item 1 result - latest.json growth from the dividend factor flags (14 Dec 2026)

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

## 3. Sir's own tasks (only Sir can do them)

| When | Task | Gap |
|---|---|---|
| Now | Delete merged branches in GitHub (the cloud session is refused; D59) - list in the clean-up report | - |
| MB-5 | Allow the one-time PC backfill; sign in where a page asks (task #10) | G042 |
| OH-1 | Tick Settings -> Actions -> General -> "require actions to be pinned to a full-length commit SHA" after the pins merge | G097 |
| GR-1 | New Apps Script project `MarketMind Gemini reader` (time zone IST), paste `tools/apps_script/gemini_reader.gs`, Script Properties `GEMINI_API_KEY` and `GEMINI_MODEL`, run `checkSetup` (approve Google access), then `installDailyTrigger` once - steps at the top of the script (about 5 minutes at the PC) | G168 |
| GR-2 | In the `MarketMind Gemini reader` project: paste the new `tools/apps_script/gemini_reader.gs` over the old one, add Script Property `GH_TOKEN` (the same token as in the timer project), run `checkSetup` (approve the new Google access if asked) - steps at the top of the script (about 3 minutes at the PC) | G169 |
| GR-4 | Say yes to the switch after the GR-3 comparison | G171 |
| RU-1 | Approve the splitter script once, only if RU-1 still needs it (task #7) | G004 |
| RU-3 | Paste the final reader prompt once and set the five connectors (task #8) | G021, G025, G026 |
| PF-1 | Press "Run workflow" once at about 09:20 on a Z.1 day (D82 #17 b); confirm the 19 lender rows (task #6) | G091, G103 |
| PF-2 | Load a Groww export in his browser (task #11) | G080 |

## 4. Mapping, old name -> new name

B3-1/2/3 -> NF-1/2/3; B4-1/2/3 -> SW-1/2/3; A2 -> Check 2; B5-1..5 -> MB-1..5; B6-1 -> OH-1, B6-2 -> OH-2, B6-3 -> OH-3,
B6-4 -> OH-4, B6-5 -> OH-5; A3 -> Check 3; B7-1/2/3 -> RU-1/2/3; B8-1/2/3 -> PF-1/2/3; A4 -> Check 4; F1-1..4 ->
NR-1..4; F2-1..6 -> RN-1..6; A5 -> Check 5; F3-1..5 -> MG-1..5; F4-1 -> DH-1, F4-2 -> DH-2, F4-5 -> DH-3, F4-6 -> DH-4,
F4-3 -> DH-5, F4-4 -> DH-6; A6 -> Check 6. "Step 13" = items 2-30 (GR-1..GR-4 added after NF-1 on 16 Dec 2026, D93; B7 moved before B4: RU before SW, Sir 14 Dec 2026, D92); "step 14" = items 31-53. Check 1 = the done A1. GR-1..GR-4 are new (no old name; specs in `plan/Gaps_list.md` section 20).
