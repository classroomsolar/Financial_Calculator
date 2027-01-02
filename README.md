# Financial_Calculator

Private India wealth and equity research system for one owner: each weekday it reads NSE data and
the newspapers the owner uploads (read by a Gemini reader in the owner's Apps Script since 23 Dec 2026), and publishes buy/sell research with reasons on a private
website. It never places an order.

**Documents (rules in [CLAUDE.md](CLAUDE.md)):**
* [`plan/`](plan/): the live documents - `Plan.md` (the one build plan, in order), `Decision_Register.md`
  (all decisions), `Development_Report.md` (everything built so far), `Audit_report.md`, `Gaps_list.md`,
  and the detailed specs `Development_SoFar.md` and `Future_development.md`.
* [CLAUDE.md](CLAUDE.md): the rule list Claude reads first.
* [Operations runbook](#operations-runbook) below: what runs by itself, what to do on a bad morning, which numbers end and when,
  and how to run and check the engine.
* [PROJECT_MASTER.md](PROJECT_MASTER.md) and [RESEARCH_UPGRADE_SPEC.md](RESEARCH_UPGRADE_SPEC.md): short since 29 Dec 2026. They hold only
  what no other file holds (requirement notes, checks, risks, links; research facts), and a table that says where each old section went.

| Folder | Contents |
|---|---|
| `engine/` | Python engine (standard library): Nifty 500 universe, newspaper-facts reader checks, red flags, decision engine writing `latest.json` 2.1, paper ledger, algo strategies, news engine, backtest; offline tests, synthetic fixtures, dated cost/tax constants |
| `website/` | MarketMind v4 (`index.html` + `assets/`); real `latest.json` sections where published, SAMPLE data elsewhere; deployed by Vercel from `main` only |
| `requirements/` | The owner's 140 requirements, in his words (CSV) |

Live: fresh data on the site by 09:00 IST on every NSE working day, the simpler pages. Built and on `main`, but switched off: all of NSE's main market (about 2,600
companies) in place of the Nifty 500, and an own quality score (`companies.active` and `quality_source` in `engine/config/model.json`; `plan/Plan.md` 3y and 3z, register D213-D263).

No personal data is ever committed. Private files stay on the owner's device and are git-ignored.

## Operations runbook

Moved here from `PROJECT_MASTER.md` on 29 Dec 2026 (D49, G108). **The numbers 5, 5.1 and 5.2 stay**, because the code, the tests and the
daily e-mail use them. The owner (Jay) needs only **5.2**; 5 and 5.1 are for whoever changes the code. All times are IST.

### 5.2 Running at Rs 0 after 6 Jan 2027 - the runbook for Jay (RB-1, D147, D181; rewritten 24 Dec 2026)

For the phone, in plain words. All times are IST. Everything here is free and runs without Claude.

| You want to | Go to |
|---|---|
| know what runs by itself | part A |
| get the newspapers read on a bad morning | part B |
| renew a number that ends, the holiday list, a price jump | part C |
| start a job again | part D |
| understand the daily e-mail | part E |
| know what to do for one line of that e-mail | part F |
| change code or check the engine | part G |

Links: website = your Vercel link; jobs = https://github.com/classroomsolar/financial_calculator/actions ; scripts =
https://script.google.com (on the phone: Chrome -> menu -> Desktop site).

**Decided on 28 Dec 2026, not live yet (D216-D219; Batches 2 to 9 of `plan/Plan.md` 3z):** every main-market company instead of 500, and an own
quality score. The numbers below stay true until these points are live; they are changed here in the same step.

**A. What runs by itself.** You only upload the papers to the Drive folder: **BS and FE before 08:00** on every trading day;
ET, Mint and any magazine when you have them. "Timer" = the Apps Script project "MarketMind timer"; GitHub has its own later starts behind it, so one missed start is no
problem.

| When | What | Where |
|---|---|---|
| 06:30 Mon-Fri | `market-data` once more, only when every try of the evening before failed (else it ends in seconds): it takes about 20 minutes, so the list of the morning stands on the right closing prices | timer |
| 07:00 and 07:30 Mon-Fri | the timer reads the times of the day and sets its four starts of the morning (08:50, 08:55, 09:06, 09:45) | timer |
| from 07:30 every day | the **Gemini reader** reads each paper as soon as it is there, every page (five free models: when one is busy, gone or gives a useless answer, the next one goes on). BS and FE read = it sends the facts; at 08:40 it sends what it has. **At 09:05 reading stops** (D236, D263): what was read since then is sent at once and makes the last list, on the site by 09:30. A paper that comes later is not read that day | "MarketMind Gemini reader" |
| 08:30 Mon-Fri | an e-mail, only when BS or FE is not in the Drive folder yet | "MarketMind Gemini reader" |
| when the facts arrive, from 07:30 on | `gemini-import` stores the facts and starts the morning list. A list made before 08:00 is made once more by the timer at 08:50, with the newest filings and headlines | GitHub |
| **by 09:00 Mon-Fri** | `daily-run` mode morning: **Today's list** with newspaper facts, NSE filings and SEBI / RBI / IBBI red flags. Its prices are those of the last close, because NSE opens at 09:15; the live prices follow at 09:20. The timer starts it at 08:50 when no list is out yet | GitHub |
| 08:55 Mon-Fri | `health-check` looks whether newspaper facts came | timer |
| 09:06 Mon-Fri | the timer looks whether the list is out; if not, it mails you and starts it once more | timer |
| **09:20 Mon-Fri** | `open-check` takes the live prices for the list from before the open: a Buy that has already moved too far (+3.5% or -5%) goes under Watch; ranks and news stay as they are (D244). The morning run starts it, nothing to paste. As long as a Buy, a SELL or a TRIM has no price it asks again every 5 minutes until 10:00; what came is on the site at once, and the rows without a price say "price not checked" (D261, D266) | GitHub |
| 09:45 Mon-Fri | `health-check` looks at the whole chain | timer |
| **10:05 Mon-Fri, 11:50 Sat** | **the daily health e-mail (HS-1)**, not on an NSE holiday (part E) | "MarketMind Gemini reader" |
| 19:05 Mon-Fri, again 22:05 | `market-data` stores the closing prices; then `daily-run` mode evening makes ranks, sell rules, algo signals and the paper portfolio | GitHub |
| 23:43 Mon-Fri and 06:43 Tue-Sat (GitHub can be hours late; that does no harm) | `own-prices` makes the prices of the My money page: the last close of every NSE share and the NAV of every growth fund (D212). The list does not need it; when it is red, My money shows the older day. Dividends come from NSE's answer of the night and from the two price stores (`market-data`, `market-data-all`); a share with a new symbol is followed as soon as its reviewed row stands in `engine/config/symbol_renames.json` | GitHub |
| 21:30 Mon-Fri and 23:45 every day (23:15 until the timer script of 2 Jan 2027 is pasted) | `filings-fetch` reads the NSE company filings (once more in every morning run). At every start, also those that come at another hour, it reads RBI's list of press releases and the headline feeds, on weekends and holidays too (D268) | GitHub |
| 09:05 Sat | `daily-run` mode weekly: the weekly check for Monday | GitHub |
| 10:43 and 11:13 Sat | `algo-stats` (strategy statistics) and `benchmarks-weekly` (index files) | GitHub |
| 06:45 and 07:10 Mon | `probe-sources` and `redflag-probe`: does every free source still answer? | GitHub |

Vercel shows whatever is on `main`; nothing to do there. On a day without a paper the list still comes; it then has no newspaper
facts and says so.

**Back to the old times (one switch, D215).** **Turn it after 15:30, never in the morning of a trading day:** GitHub goes by it at once, the
scripts only from the next morning, so on that morning the two do not fit together and the list comes late (the timer sees it at 09:06, mails you
and starts the list). If the early list makes trouble: on GitHub open `website/data/day_times.json` -> pencil (Edit) ->
change `"active": "early"` to `"active": "old"` -> Commit changes -> new branch and pull request -> green `ci` check -> Merge. The list then comes
at about 10:40 as before 29 Dec 2026. GitHub and the website follow at once, the scripts from the next morning; nothing has to be pasted.

**Pause: no new buys (one switch, D26).** When something looks wrong and you want no Buy from the site until it is clear: open
`engine/config/model.json` -> pencil (Edit) -> change `"paused": false` to `"paused": true` -> Commit changes -> new branch and pull request ->
green `ci` check -> Merge (not Mon-Fri 07:30 to 10:15). From the next run on the list says "Paused: hold, no new buys", the paper portfolio buys
nothing, and every Sell and Trim stands under Watch with its reason: you decide. Back: the same with `false`.

**B. The newspapers were not read (BR-1).** You see it in the e-mail (check `reader`), in the reader's own mail, or on Today's list.
Do the steps in this order and stop as soon as one helps.

1. **Are the papers in the Drive folder?** If not, upload them. Before 09:05 the reader takes a late main paper by itself; from 09:05 on no paper is read (D236).
2. **Run `restartToday`**: https://script.google.com -> "MarketMind Gemini reader" -> Code.gs -> choose `restartToday` at the top ->
   Run. Wait 15 minutes. It reads only what is still open, also a paper that FAILED. (Uploading that paper once more does the same.) From 09:05 on it reads nothing more: it only sends once more what was read.
   The e-mail names another step when this one cannot help: a wrong key, no free request left today, or models that Google took away.
3. **Only when BOTH models fail**, and the three asked after them (`GEMINI_MORE_MODELS`; the log or the mail says "Gemini server busy" and step 2 did not help): ask by hand.
   a. Open the file `tools/apps_script/reader_prompt_manual.md` in the repo (GitHub app or browser). It holds the exact question.
   b. Open https://aistudio.google.com -> Playground. Choose the reader's model `gemini-helium`, or `gemini-4-hydrogen` when that one
      is busy (then `gemini-3.8-flash`, `gemini-3.6-flash`), and the reader's thinking level (`checkSetup` prints it; "default" = change nothing).
   c. Add the paper's PDF, paste the question, fill the paper and its last page, Run.
   d. Save the whole answer in the Drive folder with exactly this kind of name: `hand_ET_24-12-2026.txt` (FE, ET, Mint or BS and
      the date of the paper). On the phone: Google Docs -> new document -> paste -> give it that name -> move it to the folder.
   e. Code.gs -> choose `sendHandAnswer` -> Run. The log says TAKEN and SENT. REFUSED gives the reason and changes nothing;
      a page that was read already is never replaced.
4. Before 13:30 on a trading day the new list comes by itself about 10 minutes later. After that the facts are kept for the next list.

Red flags from a newspaper stay SUSPECTED (no new buy) until an NSE filing confirms them, whoever read the paper.
**If Google ends a model** you get one e-mail for it ("Google refused the reader model ..."), and the others read on. Any day after 09:30: AI Studio
names the new free one -> "MarketMind Gemini reader" -> Project Settings -> Script Properties -> change the setting that the e-mail names
(GEMINI_MODEL, GEMINI_BACKUP_MODEL or GEMINI_MORE_MODELS) -> run `checkSetup`. Reading stops only when the key is refused or all five are gone.
Two files of the same paper (two cities, or loaded twice) are no fault: one edition is read. Two halves of one paper need "part 1" and "part 2" in their names.

**C. Numbers and lists with an end date.** You get a mail 14 days and 3 days before a number ends. After that day the part that needs
it stays blank; nothing is guessed. How to change a file from the phone: https://github.com/classroomsolar/financial_calculator ->
the file -> pencil (Edit) -> add the new text -> Commit changes -> "Create a new branch and start a pull request" -> wait for the green
`ci` check -> Merge pull request. Red check = do not merge, something is wrong in the text. Never change an old entry, always add a new one.

| Item (name in the file) | When | What to do |
|---|---|---|
| PPF rate (`ppf_rate`) | every quarter; the last entry ends 31 Mar 2027 | new entry in `engine/config/costs_tax.json` from the Finance Ministry's notice on small savings rates |
| 91-day T-bill yield (`tbill_91d_cutoff_yield`) | every 91 days; ends 17 Mar 2027 | rbi.org.in -> Press Releases -> "Treasury Bills: Full Auction Result" (it comes every week, normally on Wednesday; take the newest one) -> 91-day column -> the YTM beside the cut-off price. New entry with START_DATE = the date of that release and END_DATE = 91 days later (6.1342% is written 0.061342) |
| Tax on shares and funds (`stcg_rate`, `ltcg_rate`, `ltcg_annual_exemption_inr`, `long_term_if_held_more_than_months`, `health_education_cess`, `surcharge_cap_on_these_gains`, `rebate_87a_applies_to_special_rate_gains`, `loss_carry_forward_years`, `ltcg_grandfathering_acquired_before`, `stt_deductible_in_capital_gains`), STT (`stt_buy_rate`, `stt_sell_rate`, `stt_equity_fund_redemption_rate`), TDS limit on FD interest (`fd_tds_threshold_inr`) | after the Budget in February; ends 31 Mar 2027 | one new entry for each, from the Finance Act, also when the number did not change; it ends on the next 31 March |
| Trading charges (your broker's own, Groww: `brokerage_rate`, `brokerage_min_inr`, `brokerage_max_inr`, `dp_charge_per_scrip_sell_inr` (with GST); the others: `exchange_txn_rate`, `ipft_contribution_rate`, `sebi_fee_rate`, `stamp_duty_buy_rate`, `gst_rate`, `sebi_fee_share_in_gst_base` (1 = the SEBI fee carries GST), `slippage_rate_assumption`) | look by 6 Dec 2027, or when NSE or your broker changes a charge | new entry from NSE's circular or from https://groww.in/pricing. Another broker: his four numbers, all from the same day |
| Price steps of NSE (`nse_tick_size`) | look by 17 Jun 2027 | new entry from NSE's circular |
| Fund charges (TER and exit loads, `index_fund_tax_shadow`) | check date 31 Jan 2027 | **optional.** Only the fund-fee line goes blank. The daily e-mail has an amber line from 17 Jan to 14 Feb, no red one. New TER and check date from the fund house's page, if you want that line |
| Live-price check (`engine/config/live_guard.json`) | look by 11 Jun 2027 | after a look, a new `as_of` and `review_by`; until then the page says that live prices were not checked |
| NSE holiday list | NSE's circular in December; the list of 2027 is in, the list of 2028 comes in December 2027 | see "Holiday list" below |
| Quality lists of NSE | after the June and December review | nothing to press: a changed list that passes every check is used by itself after 7 days, marked UNREVIEWED (D163). The weekly download keeps the lists in date. A line `QUALITY_LISTS_NOT_RENEWED` in the daily e-mail = it has not worked for five weeks; seven months after the last good one there is no rank and no Buy. Then: Actions -> market-data -> the last evening run -> the lines under "quality lists refresh" say why. NSE Indices has moved a list: open the index's page on niftyindices.com ("Index Constituent") and put the new address into `engine/config/quality_lists.json` by a pull request (part G) |
| Company figures for the quality score (`company_figures`; counts from the day the score is switched on, Batch 9) | every June and December; a mail when the day has passed | see "Company figures" below (D238). Later does no harm: a year counts until it is 24 months old |
| Index lists of the fund comparison (`index_lists`: NIFTY 50 and NIFTY200 Momentum 30; pull request `index-lists-refresh`) | the Saturday job `benchmarks-weekly` opens the pull request by itself when a list has changed or is 120 days old; the lists of 18 Dec 2026 count until 18 Jul 2027 | GitHub -> Pull requests -> the one from branch `index-lists-refresh`. Its `ci` does not start by itself: Close pull request, then Reopen pull request; wait for the green `ci` check -> Merge. After the last day only the lines about equal stocks in two funds go blank |
| Index lists for the algo strategies | after every March, June, September and December review | see "New index lists" below (G300) |
| Index files (benchmarks) | every Saturday | nothing while `benchmarks-weekly` is green. Red: start it once more (part D). Red again because old numbers changed at niftyindices: Actions -> `benchmarks-probe` -> Run workflow with `commit_branch` = a new name -> Pull requests -> New -> that branch -> wait for the green `ci` check -> Merge. The long files (from 2005) stay as they are. When the run says that one of them differs from the new numbers, that index is compared over 5 years only |
| Stock marked "check for a split or bonus" or "check by hand" | when a price jumps without a known reason | see "Price jump" below (G293) |
| GitHub token of the scripts | its last day stands on the page Fine-grained tokens; after it: a mail with "401", no timer and no papers | GitHub -> Settings -> Developer settings -> Fine-grained tokens -> new token for this repo only, Actions: Read and write -> put it as GH_TOKEN in the Script Properties of BOTH projects ("MarketMind timer" and "MarketMind Gemini reader") -> run `checkSetup` in the timer: HTTP 200 |

*A new rate entry.* In `costs_tax.json` find the name, go to the last `}` before the closing `]` of that name, type a comma after it
and paste this with your values. The start date must be later than the one of the entry above it; a percentage is written as a decimal
(7.1% = 0.071).

```json
{"value": NEW_RATE, "effective_from": "START_DATE", "valid_until": "END_DATE", "status": "VERIFIED", "source": "LINK"}
```

*Holiday list* (`engine/config/nse_holidays.json`), from NSE's own circular only, never from a news page. Three places: (1) under
`amendments` add the circular (its link must begin with https://nsearchives.nseindia.com/content/circulars/ and its title must name
the year); (2) under `valid_until` add `"YEAR": "YEAR-12-31"`; (3) under `years` add `"YEAR": [ ... ]` with one line for each holiday
from Monday to Friday. Until it is in, the engine asks NSE's price data whether a day was a trading day.

```json
{"source_url": "LINK", "source_title": "NSE circular: Trading holidays for the calendar year YEAR"}
```

```json
{"date": "HOLIDAY_DATE", "description": "NAME"}
```

*Price jump.* The price fell or rose like a split or a merger of shares, but NSE's list has none on that day. The stock gets no BUY and no stop-loss
signal until you say what it was. Look at nseindia.com -> the company -> Corporate actions, and at the quantity in your broker app.

* It WAS a split, a bonus or a merger of shares: add this row under `rows` in `engine/config/corporate_action_overrides.json`. OLD_BY_NEW = the
  old number of shares divided by the new number (1:1 bonus = 0.5; face value 10 to 5 = 0.5; face value 10 to 1 = 0.1; merger of shares, face value 1 to 10 = 10). The link is the company's or NSE's own notice.

```json
{"symbol": "SYMBOL", "event": "EQUITY_FACTOR", "ex_date": "JUMP_DATE", "factor": OLD_BY_NEW, "source_url": "LINK", "checked_on": "TODAY", "reviewer_note": "WHAT_YOU_SAW"}
```

* It was a REAL fall or rise: add this row under `rows` in `engine/config/series_review.json`. From the next evening the stop-loss works again.

```json
{"symbol": "SYMBOL", "date": "JUMP_DATE", "flag": "UNEXPLAINED_MOVE", "decision": "CLEARED", "reviewed_by": "Jay", "reviewed_on": "TODAY", "evidence": "WHAT_YOU_SAW"}
```

*Company figures.* At a computer, about 10 minutes, every June and December:

1. https://www.mcapital.in -> its data downloader -> the yearly statements of all companies as one CSV file with one row per company, the
   same file as on 28 Dec 2026 (about 15 MB). Give it a name that begins with `mcapital` and ends with `.csv`.
2. GitHub -> the repo -> **Add file** -> **Upload files** -> drag the file in -> "Create a **new branch**" -> **Propose changes**. Do not open a pull
   request on the next page; the job `company-figures` does that (Actions, about 2 minutes).
3. Pull requests -> "data: company figures, file of ..." -> **Close pull request**, then **Reopen pull request** -> wait for the green `ci`
   check -> **Merge pull request**. The uploaded file and its branch are deleted by the job.

The job takes only full years that are newer than the saved ones; a saved number never changes. A red run = the file was refused, nothing was
changed, the reason stands in the run. "nothing new" = the file has no equity and debt of a newer year yet: try again in the next June or
December. A company listed after 1 Jan 2027 gets a score when its industry is known and it has three full years.

*New index lists.* From the last trading day of March, June, September and December the algo BUY strategies show "Information only"
until the new lists are in. The rank list, the sell rules and the red flags go on as before, so this is not urgent. It is a job for
part G; give the helper this text: "Read CLAUDE.md. Add the NSE Indices press release of this review to
engine/config/index_membership_history.json, add new dated folders with the Nifty 500 and quality lists under engine/config/universe/
and engine/config/quality_lists/, run python -m pytest -q and open a pull request."

**D. Start a job again from the phone.** GitHub app -> `classroomsolar/financial_calculator` -> Actions -> Workflows -> the job ->
**Run workflow**, branch `main`. For `daily-run` choose the mode (morning, evening or weekly) and leave trigger on manual. A failed run:
open the red run -> menu -> **Re-run failed jobs**. No such button in the app: the same in the phone's browser with Desktop site.
[Medium - the buttons were not tried on Jay's phone]

* Between 08:00 and 15:30 on a trading day start only mode morning. Everything else after 15:30.
* After a missed night: `market-data` first; the evening list starts by itself when it is green.
* **Nothing ran for days:** GitHub switches jobs with a clock off when a public repo had no change for 60 days. Actions -> the job ->
  **Enable workflow**, for every job of part A. With a list every day this does not happen.

**E. The daily health e-mail (HS-1).** One e-mail about 10:05 on every trading day and about 11:50 on Saturday, from your own account. Line 1 says
whether everything is fine. RED = something did not work; AMBER = good to know. Every line has "What to do". "Already mailed today" = the
same problem as in GitHub's own red mail, not a second one. "Written without AI" = the free summary model was busy; the facts are the same.
No e-mail on a trading day by 13:00: open "MarketMind Gemini reader" -> Executions, look at `healthSummary`, run `testHealthSummary`.
Every record: branch `daily-log`, file `health/<date>.json` (section 5.1).

**F. What to do for each check named in the e-mail.**

| Check | What it means | What to do |
|---|---|---|
| `market_data` | the closing prices are not stored or not verified; old prices block new buys by themselves | after 15:30: Actions -> market-data -> Run workflow. Twice red: wait for the next evening |
| `evening_run` | ranks and paper portfolio were not renewed; said as soon as a run has failed | after 15:30: Actions -> daily-run -> Run workflow, mode evening |
| `ledger_tag` | a safety copy of the paper portfolio is missing; the list is not affected | after 15:30: the last evening daily-run -> Re-run failed jobs. Fails again: leave it |
| `reader` | no newspaper facts came today | nothing more today: from 09:05 on no paper is read. Papers were in Drive before 08:00: "MarketMind Gemini reader" -> Executions, look for a red line |
| `reader_1030` | the same, seen at 08:55 (the old name stayed) | before 09:05: part B, papers in Drive? then restartToday |
| `morning_run` | today's list did not come out | before 15:30: Actions -> daily-run -> Run workflow, mode morning. After 15:30: wait for the evening list |
| `buy_closed` | Buy is closed on today's list because a check did not work, not because no share is good enough; the line names the check | buy nothing new from this list. Before 15:30: Actions -> daily-run -> Run workflow, mode morning: when the check works again, the new list has its Buys. Still closed: wait for the next list |
| `papers_in_list` | the newspapers were read, but the list on the website was made without them: a red flag from a paper may be missing | before 15:30: Actions -> daily-run -> Run workflow, mode morning. After 15:30: nothing, the evening list has them |
| `previous_session` | the list of the last trading day never came | nothing for that day. If today's list is missing too: daily-run, mode morning |
| `nse_filings` | the NSE filings were not read in full; a red flag may be missing | nothing to press: they are read again in the evening. Before a buy look at the announcements on nseindia.com |
| `official_lists` | none of SEBI, RBI and IBBI answered for today's list: a regulator's order since the last good read is not on it. One of them alone is an amber line with its name | nothing to press: they are read again at the next run. Before a buy look at the announcements on nseindia.com |
| `latest` | the website's data file cannot be read | Actions -> the last daily-run -> Re-run all jobs. Buy nothing from the site until the list is back |
| `weekly_ranks` | the ranks of the last weekly check are not in the list: a share of yours that should be sold by rank shows as Wait | GitHub app -> the repository -> Branches: is `paper-ledger` there? If not, make it again from its newest tag: section 5, Paper portfolio |
| `constants` | a number passed its end date; what needs it is blank | part C: add the new dated entry |
| `constants_ending` | a number ends in 14 or 3 days | part C: add the new dated entry before that day |
| `run_status` | a morning run failed and no newer list came: the red banner | before 15:30: daily-run, mode morning. After 15:30: wait for the evening list |
| `weekly_run` | the Saturday run did not work | the same day: Actions -> daily-run -> Run workflow, mode weekly |
| `health_record` | the health check itself is missing | Actions -> health-check -> Run workflow, slot daily. Then look whether today's list is on the website |

**G. When code has to change.** Nothing above needs it. For a real fault or a new wish:

* **Fix:** open the repo in Google Antigravity on the PC, signed in with its own Gemini key (not the reader's: the reader needs its
  whole daily limit). First words to the helper: "Read CLAUDE.md, plan/Decision_Register.md and plan/Plan.md. Write the test first. Run
  python -m pytest -q and python engine/run_daily.py --dry-run and show me the last lines. Then open a pull request." Merge only when
  the GitHub checks are green. A change of a script in `tools/apps_script/` or `.github/scripts/` works only after you paste the file again.
* **Audit:** 3 separate Google AI Studio chats with the same question and the same files. What two of the three find is worth a fix;
  what only one says, look at first.
* A key or a password never goes into the repo, a chat or a file; only into the Script Properties.

### 5. How to run things (for whoever changes the code)

```
python -m pytest -q                                   # all engine tests, from the repo root (needs: pip install pytest pyyaml)
python engine/run_daily.py --dry-run                  # offline run on made-up data; ends with the validator PASS line
python engine/run_daily.py --mode evening --store <market-data checkout> --news-facts <news-facts checkout> \
       --ledger <COPY of the paper-ledger checkout> [--filings-facts <filings-facts checkout>] --out /tmp/latest.json
       # a read-only run on real data; without --persist nothing is recorded. The real run happens only on GitHub
python engine/validate_latest_json.py --require 2.1 website/data/latest.json   # the check every list must pass
python engine/backtest.py --store .data/market-data --out engine/reports/ [--grid full|default] [--benchmarks engine/config/benchmarks]
python engine/research/backtest_evidence.py --report engine/reports/backtest_<run>.json --store .data/market-data --placebos 1000 \
       --workers 2 --out engine/reports/ [--site-json website/data/performance_evidence.json] [--verdict-out engine/config/backtest_verdict.json]
python engine/research/backtest_evidence.py --note-only   # after a change of the test's rules: the page and the list say that the figures are older
python engine/algo/algo_backtest.py --store .data/market-data --out engine/config/algo_stats.json --benchmarks engine/config/benchmarks
python engine/quality_lists.py score [--today YYYY-MM-DD]   # quality scores from the stored NSE lists
python engine/ops/expiry.py [--today YYYY-MM-DD]      # every hand-kept number with its end date; exit 1 if one has none
python engine/ops/secret_scan.py [paths]              # keys, tokens, PAN- and Aadhaar-like numbers, e-mail addresses; also in `ci`
```

`engine/data/`, `engine/reports/` and `.data/` are git-ignored. Results on made-up data are never quoted as performance.

**The timer and GitHub's own clock.** GitHub's clock is often hours late, so the Apps Script project "MarketMind timer" starts each job first;
the crons in `.github/workflows/` are only the fallback. The script, its times, its setup and its re-paste steps are in
`.github/scripts/outside_timer.gs` (one copy only; tests read it). It only asks GitHub to start a workflow (`trigger=timer`). Whether there is work
is decided by the gates in `engine/ops/schedule_guard.py`: holiday, session already stored, run already done, slot too late. Two starts for one slot
give one run. A start by hand (`trigger=manual`) never skips.

**The clock times of the morning** stand in one file, `website/data/day_times.json`: two sets, "early" and "old", and `active`, the one switch (D215). GitHub's gates read it
through `engine/ops/day_times.py`, the website and the three Apps Script files read it themselves. The workflows' crons cannot read it; the gates decide whether a cron may work.

**A failed morning run.** Job `on-failure` of `daily_run.yml` writes `website/data/run_status.json` (`engine/ops/run_status.py`; no personal data) and starts one
retry 5 minutes later, only between 08:00 and 15:30. When another morning run waits in the queue already, that one is the second try and starts at once. The Today page shows a red banner until a newer list is out. A failed retry is not repeated;
the timer's 08:50 and 09:06 starts still try. An earlier good run of the same morning does not stop them: the failed one had something new. A run that waited
behind another one starts from the newest `main` and puts its list on top (`.github/scripts/publish_main.sh`).
A data branch that cannot be copied in three tries stops the run (red); it never goes on without the newspapers', the filings' or the newest prices' branch.

**A second import of the same morning** (`gemini-import`, 08:40 and 09:05) never takes facts away: when Drive refuses a file or fewer pages were read, the better reading of that paper
stays, with the note "kept from the import of HH:MM IST" (`engine/news/gemini_import.py` `keep_earlier`). An import that can read nothing is red and leaves the edition as it is.

**Trading days.** Every run confirms them from NSE's own price data; `engine/config/nse_holidays.json` is the cross-check
(`engine/decision/calendar.py` `session_check`). A mismatch on the day that is being published stops the run (exit 5) and the old list stays. A special
session that NSE names by circular goes into `special_sessions`. A year without a list shows `HOLIDAY_LIST_MISSING_<year>`.

**Numbers with an end date.** Never edit an old entry, add a new dated one (5.2 part C). An expired number shows as missing with the note
`CONSTANT_OUT_OF_DATE_<KEY>`; what it feeds is blocked: a paper buy is cancelled, a paper sale still fills and its cost is marked OUT_OF_DATE.

**A day without newspapers.** The list still comes, from the rank, the algo engine and the official red flags; every row says that news is missing. When SEBI, RBI and IBBI do
not answer either, there are no new buys that day (`RED_FLAG_CHECK_INCOMPLETE`).

**Live-price check.** The morning run prints `live-price guard <CHECKED|PARTIAL|NOT_CHECKED|NOT_APPLICABLE>: <reason>`; `todays_list.live_guard` holds the quote and
the verdict of each Buy row. Limits: `engine/config/live_guard.json`.

**Splits and bonuses.** The daily prices use NSE's own factor from `get_corporate_actions`; a split or bonus without a usable factor takes the stock out
(`CORPORATE_ACTIONS_UNVERIFIED`). Rows checked by a person are in `engine/config/corporate_action_overrides.json` and `series_review.json` (D15).

**Paper portfolio.** After the evening run the tag `ledger-<date>` is set on branch `paper-ledger` (`engine/ops/ledger_tag.py`); it holds the head hash and is never moved. Check:
`git ls-remote --tags origin 'ledger-*'`. Every recorded run also renews `paper_clock.json` there (`engine/decision/paper_clock.py`, settings `engine/config/paper_clock.json`).
`ALGO_FILE_DAMAGED` in the run (Algo engine: failed on the site) = `algo/open_signals.json` or `algo/subledgers.json` on that branch cannot be read, or one of them (or one paper book in it) is gone. The engine never writes over it. To put
it back: open the newest tag `ledger-<date>` whose file is whole, copy the file, and on branch `paper-ledger` paste it over the damaged one (Edit -> Commit). The next evening run
catches up the days between. Never delete the folder `algo`: without both files the 17 paper books start again at Rs 10 lakh.
Red run "branch paper-ledger is gone" (or the health line "the ranks of the last weekly check are not in the list"): the branch was deleted or renamed.
Make it again from the tag the message names: GitHub -> Code -> the branch button -> Tags -> `ledger-<date>` -> the button again -> type `paper-ledger` -> "Create branch paper-ledger
from ledger-<date>"; then start `daily-run` once more. Never start an empty one: the rank sells of the week would be missing and the 24-month record would begin at zero.

**Size of the repo.** `python engine/ops/repo_size.py report --repo <clone with the data branches>`; `rotate --repo <clone> --branch <b>` squashes old history of a log
branch by the policy in that file. It is a dry run unless `--apply` and `ROTATE_CONFIRM="rotate <b>"` are given, never touches `paper-ledger` or `backtest-log`, and no workflow starts it.

### 5.1 Daily health check

* Workflow `health-check`: after every `market-data` and `daily-run`, from the timer at 09:45 Mon-Fri, and by hand (Actions -> health-check -> Run workflow, slot daily).
* Record: branch `daily-log`, `health/<date>.json`, one entry per check: expected session, prices, evening run, ledger tag, reader, NSE filings, morning run and list, timer
  slots, expired numbers, why Buy is closed, whether the papers that were read are in the list; `problems[]` are OPERATIONAL or DEV_GAP. Rules and due times: `engine/ops/health_report.py`.
* Red = a new OPERATIONAL problem; GitHub mails it once a day. Each new one opens an entry in `review/issues.jsonl` on `daily-log`. It is closed with
  `python engine/ops/health_report.py close-issue --root <daily-log clone> --id <id> --investigate "<cause>" --fix "#<PR>" --verify "<run id>"`, then commit and push that branch.
