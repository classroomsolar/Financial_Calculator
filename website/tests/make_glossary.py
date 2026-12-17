"""Builds website/data/glossary.json (the text behind every "i" button on website v4).

Usage (from the repo root):  python website/tests/make_glossary.py
Rules: every example starts with "Illustration" and is never a real figure; tax and cost rates
are never typed here - use {tax:<key>} (filled from latest.json tax_constants) or {rule:<key>}
(from latest.json sell_rules). engine/tests/test_website_v4.py checks coverage and these rules.
"""
import json
G = {}
def t(key, title, cat, learn, plain, definition, example, why, formula=None, india=None):
    assert key not in G, key
    assert example.startswith("Illustration"), key
    G[key] = {"title": title, "category": cat, "plain": plain, "definition": definition, "formula": formula,
              "example": example, "why": why, "india": india, "learn": learn}

# ---------------- reader quality (audit batch 4, 9 Dec 2026) ----------------
t("pages_unreadable", "Unreadable pages", "today", "learn-experts",
  "Pages or text sections of the paper that could not be read at all. They are never counted as read.",
  "pages_unreadable from the reader: pages it reported UNREADABLE, and text sections whose text arrived as broken characters. Pages read counts only pages that were really read. A paper with more than half its pages unreadable is shown as FAILED; with some unreadable it is PARTIAL.",
  "Illustration: 3 of 22 text sections read, 19 unreadable - the paper is FAILED, not read.",
  "A paper that could not be read must not look as if it was read.")
t("verify_record", "Verify step", "today", "learn-experts",
  "A second, independent check of every item the reader took from the paper, done before publishing.",
  "For each paper a new agent (never the one that read it) checks every item again against the cited page text, corrects wrong items and removes items it cannot confirm. The record shows how many items were checked, fixed and deleted. 'verify: not recorded' means the reader did not leave this record for the paper, so treat its items with more care.",
  "Illustration: verified: 40 checked, 2 fixed, 1 deleted.",
  "Quality rule: verify before publishing. The record shows that the step ran.")
t("page_label", "Page or section", "today", "learn-experts",
  "Where in the paper the item was found: p. = a page, sec. = a text section.",
  "p.N is a page of the paper's PDF, or the paper's own printed page number when the text showed it. sec.N is text section N of a paper that was too large to download and was read from its plain text: a section is a slice of that text, not a printed page, so it cannot be looked up by page number in the paper.",
  "Illustration: 'ET sec.16' means the sixteenth text section of that day's Economic Times text.",
  "A citation must not look more exact than it is.")
t("red_flags_unresolved", "Red flags outside the engine's list", "today", "learn-experts",
  "Bad news the papers reported about a company the engine could not match to an NSE symbol in its list.",
  "The model ranks the Nifty 500. A red flag about a company outside that list (or a name the engine could not match) cannot change any model action, so it is listed here instead of being dropped. 'Level if matched' is the level the same red-flag rules would give. If you hold the company, read the news and decide yourself; the engine gives no SELL for it.",
  "Illustration: an airline outside the list whose auditor resigned, reported by two papers.",
  "A holder should still see the warning, even when the model does not follow the stock.")

# ---------------- site / data ----------------
t("sample_data", "SAMPLE DATA - not real", "data", "learn-data",
  "Made-up numbers that show how the page will look. They are not market data.",
  "The engine writes latest.json schema 2.1. In Auto mode every section comes from that real file; a section it does not have says 'not available today' with the reason and is never filled from SAMPLE data. SAMPLE data (website/data/sample_latest_2_1.json, fictional SMPL_ companies) is shown only in Sample only mode, when the real file did not load at all, or for the fictional holdings of the 'Load SAMPLE files' button. It always carries a SAMPLE badge.",
  "Illustration: in Sample only mode the Today page shows a BUY card for SMPL_GAMMA. SMPL_ means a fictional company, so nothing here should ever be acted on.",
  "You must never mistake a layout example for a real signal.")
t("real_data", "Real data", "data", "learn-data",
  "Numbers from the engine's daily run (latest.json), not samples.",
  "Sections marked REAL come from website/data/latest.json, written by the daily GitHub job from the NSE official MCP endpoint, AMFI and MFapi.",
  "Illustration: the Nifty 50 regime light is REAL when latest.json has a regime block with a source and date.",
  "Only REAL sections describe today's market.")
t("data_mode", "Data mode", "data", "learn-data",
  "Choose the real data, or sample data only.",
  "Auto shows the real latest.json everywhere; a section it lacks says 'not available today'. If the real file does not load at all, the SAMPLE file is shown with a banner that says so. Sample only shows the SAMPLE file everywhere, to see the full design.",
  "Illustration: in Auto mode the Rankings page shows the real ranked universe; in Sample only mode it shows 30 fictional companies.",
  "Lets you see the finished design without confusing it with today's real data.")
t("data_mode_auto", "Auto (real data)", "data", "learn-data",
  "The real file everywhere; what it lacks is shown as not available.",
  "The site shows the real latest.json. A missing section says 'not available today' with the reason; it is never replaced by SAMPLE text. Only when the real file fails to load does the site show the SAMPLE file, under a banner that says so.",
  "Illustration: no paper gave a market view today -> the Market outlook card says 'not available today' and gives that reason.",
  "The honest default: real data, and a plain 'not available' where there is none.")
t("data_mode_sample", "Sample only", "data", "learn-data",
  "Show only the made-up SAMPLE file on every page.",
  "Ignores the real latest.json and shows sample_latest_2_1.json everywhere, labelled SAMPLE.",
  "Illustration: useful to see what a full Rankings table with 30 rows looks like.",
  "A preview of the finished site, never a signal.")
t("data_freshness", "Data freshness", "data", "learn-today",
  "How new the data is, and whether it is still good for today.",
  "The site reads freshness.is_stale and the dates in the file. A file is fresh when it was generated today, or its actions are valid for today's or a later session (an evening file read the next morning; a Saturday file read on Monday), or its closes are those of the last completed session. Each source and each newspaper shows its own date and status.",
  "Illustration: generated yesterday at 20:05 IST with yesterday's closes and valid for today's session = fresh.",
  "Old data can make a sell late or a buy wrong, so stale data blocks new buys.")
t("stale_data", "Stale data - no new buys", "data", "learn-today",
  "The data is behind, so the site blocks every new BUY.",
  "Shown when the engine marks freshness.is_stale, when the closes are older than the engine's expected session, when the file is at least one session behind (its closes are older than the last completed session and it is not valid for today's session), or when no file loaded. A file that was simply generated yesterday evening, or on Saturday for Monday, is NOT stale. Holdings are kept; only new buys stop (D26).",
  "Illustration: Monday's evening run failed, so on Tuesday the page still shows Friday's closes: the banner appears and BUY cards are greyed out.",
  "A failed job must never look like a quiet day.")
t("generated_at", "Generated at (IST)", "data", "learn-data",
  "When the engine wrote this file, in Indian time.",
  "generated_at_ist in latest.json, with the +05:30 offset.",
  "Illustration: 2026-12-07T10:36:00+05:30 = 10:36 AM IST on 7 Dec 2026.",
  "Together with the data date it tells you how old the file is.")
t("data_asof", "Data as of", "data", "learn-data",
  "The trading day the prices belong to.",
  "data_asof is the NSE session whose closing prices were used. The list is published about 10:40 IST while the market is open, so it is normally the previous trading day.",
  "Illustration: on Monday morning, closes are as of Friday.",
  "Every number has a date; prices are never 'live' here (D2: end-of-day data only).",
  india="NSE trades 09:15-15:30 IST on weekdays except NSE holidays.")
t("source_status", "Source status", "data", "learn-data",
  "Whether each data source worked in the last run.",
  "pipeline_status.sources lists every source with ok, stale, failed or disabled and the error, if any.",
  "Illustration: fundamentals_file = disabled (header only) means quality scores cannot be computed yet.",
  "Shows exactly which input is missing instead of hiding it.")
t("nse_mcp", "NSE official MCP endpoint", "data", "learn-data",
  "NSE's own data service that the engine uses for prices, indices and corporate actions.",
  "https://mcp.nseindia.in/bhavcopy/cm/mcp, end-of-day data. NSE's terms: for information and learning, not for trading advice.",
  "Illustration: the daily job asks it for Friday's closes and the NIFTY 50 history.",
  "It is the only price source that works from GitHub's servers (tested 7 Dec 2026).")
t("amfi_nav", "AMFI NAV file", "data", "learn-data",
  "The official daily list of mutual-fund NAVs.",
  "AMFI publishes NAVAll.txt each evening; MFapi.in is the backup.",
  "Illustration: the UTI Nifty 50 index fund NAV for Friday comes from AMFI.",
  "Gives your fund holdings a dated, official price.")
t("nav", "NAV (net asset value)", "data", "learn-portfolio",
  "The price of one unit of a mutual fund for a given day.",
  "Total value of the fund's assets minus liabilities, divided by units outstanding, published once a day.",
  "Illustration: 400 units at a NAV of 150 = Rs 60,000.",
  "Fund holdings are valued at the latest NAV with its date.",
  formula="value = units x NAV")
t("scheme_code", "AMFI scheme code", "data", "learn-portfolio",
  "The number that identifies one mutual-fund plan.",
  "AMFI's code for a scheme and plan (Direct/Regular, Growth/IDCW). Your holdings.csv uses it in the id column for MF rows.",
  "Illustration: an MF row with id 120716 is matched to that scheme's NAV.",
  "The wrong code would value the wrong fund.")
t("synthetic_banner", "SYNTHETIC test data", "data", "learn-data",
  "The file came from a test run, not from the market.",
  "latest.json with synthetic: true was produced by run_daily.py --dry-run or a test.",
  "Illustration: a red SYNTHETIC banner across every page.",
  "Test output must never be read as market data.")

# ---------------- Today ----------------
t("today_page", "Today", "today", "learn-today",
  "The daily page: market mood, what the model would do, and why.",
  "Published about 10:30-10:40 IST on market days from the previous close. It shows the regime, the market outlook from the papers, SELL / BUY / TRIM / WATCH cards with reasons, sector views, red flags, which papers were read and data freshness.",
  "Illustration: two SELLs, one TRIM, two BUYs, two WATCH cards; BS was not uploaded.",
  "One screen with the day's list. Prices have moved since the close, so check the live price before ordering.")
t("regime", "Market regime (NIFTY 50 vs 200-day EMA)", "today", "learn-ranks",
  "A traffic light for the whole market: green when NIFTY 50 is above its 200-day average.",
  "RISK_ON when the NIFTY 50 close is above its 200-day exponential moving average; RISK_OFF below it; UNKNOWN when data is missing. RISK_OFF or UNKNOWN = no new buys; existing holdings are not force-sold (AD11).",
  "Illustration: NIFTY 50 at 10,000 with a 200-EMA of 9,500 is 5.3% above it: RISK_ON.",
  "Momentum buying in a falling market is where the worst losses come from.",
  formula="RISK_ON if close > EMA200 else RISK_OFF")
t("regime_risk_on", "RISK_ON", "today", "learn-ranks",
  "Market above its 200-day average: new buys allowed (if other checks pass).",
  "NIFTY 50 close above its 200-day EMA on the data date.",
  "Illustration: close 10,000, EMA 9,500.",
  "The regime gate is open.")
t("regime_risk_off", "RISK_OFF", "today", "learn-ranks",
  "Market below its 200-day average: no new buys.",
  "NIFTY 50 close at or below its 200-day EMA. Holdings stay; their own sell rules still apply.",
  "Illustration: close 9,400, EMA 9,500.",
  "Protects new money in a falling market.")
t("ema_200", "200-day EMA", "today", "learn-ranks",
  "A smooth average of the last ~200 trading days that reacts a bit faster to new prices.",
  "Exponential moving average with span 200: each day EMA = close x 2/201 + previous EMA x 199/201.",
  "Illustration: if the EMA is 9,500 and today closes at 10,000, the new EMA = 10,000 x 0.00995 + 9,500 x 0.99005 = 9,504.98.",
  "Used for the market regime and for each stock's own trend gate.",
  formula="EMA_t = close_t x 2/(n+1) + EMA_(t-1) x (1 - 2/(n+1)), n = 200")
t("nifty_50", "NIFTY 50", "today", "learn-performance",
  "India's main index of 50 large NSE companies.",
  "Free-float market-cap weighted index of 50 large, liquid NSE stocks, run by NSE Indices.",
  "Illustration: a NIFTY 50 index fund simply holds those 50 in index weights.",
  "It is the market light and the benchmark the stock model must beat (D25).")
t("market_outlook", "Market outlook", "today", "learn-experts",
  "What today's newspapers say about the market overall, in our own words.",
  "A stance (POSITIVE, NEUTRAL, CAUTIOUS, NEGATIVE) and a summary of 40 words or fewer, built by the reader from FE, ET, Mint and BS. Context only: it never creates a buy (D19).",
  "Illustration: NEUTRAL - papers expect a range-bound week as foreign selling eases.",
  "Gives the 'why' behind the mood without letting opinions move money directly.")
t("stance", "Stance", "today", "learn-experts",
  "The direction of the papers' view: positive, neutral, cautious or negative.",
  "A label set by the reader from the papers' market views; shown with the papers it came from.",
  "Illustration: CAUTIOUS when most papers warn about high valuations.",
  "A quick read of the mood; it has zero weight in ranks.")
t("action_card", "Action card", "today", "learn-today",
  "One model action with its one-line reason and the evidence behind it.",
  "Each card shows the symbol, SELL/BUY/TRIM/WATCH, the rule (e.g. D22b), the reason, and expandable evidence: rank, price, newspapers, official items, sector, rule. Signal at the close, execution at the next open.",
  "Illustration: SELL SMPL_TAU - rank fell to 52, worse than 40 at the weekly check.",
  "Every decision has a written reason you can check (AD17).")
t("action_sell", "SELL (research label)", "today", "learn-sells",
  "The model portfolio would sell this at the next open.",
  "Raised by D22: (a) rank worse than 40 at the weekly check, (b) stop-loss, (c) confirmed red flag. It is a research label; you place any real order yourself.",
  "Illustration: close 20% below the highest close since entry -> SELL at the next open.",
  "Clear exits are where most investors fail; the rules decide in advance.")
t("action_buy", "BUY (research label)", "today", "learn-ranks",
  "The model portfolio would buy this at the next open.",
  "A stock in the top 20 at the weekly check that passes every gate: enough price data, liquid enough, above its own 200-EMA, no red flag of either level (a reported promoter pledge increase is one kind), regime RISK_ON, data fresh, not paused, sector under 25%, a free slot of 20 (D21). The quality half of its rank comes from NSE Indices' quality lists.",
  "Illustration: SMPL_GAMMA moved from rank 24 to 3 and every gate passes.",
  "Buys need every check to pass; one failure blocks them.")
t("action_trim", "TRIM (research label)", "today", "learn-sells",
  "Cut a position that grew too big back to its normal size.",
  "When one holding grows above {rule:trim_above_weight_pct}% of the portfolio it is trimmed back to {rule:trim_to_weight_pct}% (D22d, D125). A trim worth less than one share is only a WATCH note.",
  "Illustration: a stock that doubled is 12.4% of the portfolio: trim back to the target weight.",
  "Stops one stock from dominating your results.")
t("action_watch", "WATCH", "today", "learn-sells",
  "Something needs attention, but there is no trade yet.",
  "Used for a suspected red flag (blocks new buys), a rank exit delayed for long-term tax (D22f), or a data gap.",
  "Illustration: one paper reports a rise in promoter pledge: WATCH until confirmed.",
  "Flags risk early without acting on a single unconfirmed report.")
t("research_label", "Research label", "today", "learn-privacy",
  "A suggestion from a model, not an order. Nothing is ever traded for you.",
  "Every row carries real_trading_authorized: false. The system has no broker connection and never places orders (AD8).",
  "Illustration: SELL on the website changes nothing in your demat account.",
  "You stay in control of every real order.")
t("rule_id", "Rule id", "today", "learn-sells",
  "Which written rule produced the action.",
  "D20 red-flag levels, D21 buy rules, D22a rank exit, D22b stop-loss, D22c red-flag sell, D22d trim, D22f long-term tax delay (PROJECT_MASTER section 10). DATA means a data problem, not a market signal: a held model stock had no close on the data date, so its stop-loss and trim were not checked.",
  "Illustration: D22b on a card means the stop-loss rule fired.",
  "You can look up exactly why the model acted.")
t("signal_close_exec_open", "Signal at close, act at next open", "today", "learn-sells",
  "Decisions use yesterday's closing prices and would be carried out at the next market open.",
  "Signals are computed on day T's close and executed (on paper) at T+1's open, so no future data leaks in (D24, FINSABER).",
  "Illustration: a stop-loss seen in Friday's close is acted on at Monday's 9:15 open.",
  "Prevents look-ahead bias and matches what you can really do.")
t("actions_valid_from", "When these actions are valid", "today", "learn-today",
  "Which market session the actions are for, and whether prices have already moved since the signal close.",
  "latest.json actions_valid_from (engine/decision/pipeline.py). Signals use the close of signal_close (data_asof); the planned session is the next NSE session after it (D24). Daily timing (Sir, 9 Dec 2026): the evening run works on today's close; the morning run (~10:30-10:40 IST) adds the newspapers and red flags during market hours. reason PRE_OPEN: the run finished before the planned 9:15 IST open; nothing special is shown. MARKET_HOURS: it finished between 9:15 and 15:30 IST of that session; this is the NORMAL morning mode, not a late run: valid today at live prices, and the page shows the note 'Signals use the close of <date>; published <time> while the market is open; prices have moved since - check the live price before ordering.' AFTER_CLOSE: it finished after the 15:30 close (or on a later day, e.g. a weekend or an NSE holiday from engine/config/nse_holidays.json), so the actions are valid from the next open; the page shows an amber banner. The paper ledger (model portfolio) records buys, sells and trims in the evening run and only red-flag exits in the morning run; each paper order fills at the next open after it was recorded, never earlier (S9); paper_orders_session names that open.",
  "Illustration: Friday's close is the signal; the Monday morning run publishes at 10:36 IST -> 'Signals use the close of Friday; published 10:36 IST while the market is open; prices have moved since - check the live price before ordering.'",
  "A list computed on yesterday's close is still useful today, but the price you will pay is today's live price, not the close it was worked out on.")
t("evidence", "Evidence", "today", "learn-today",
  "The facts behind a card: rank change, price, newspaper items, official filings, the rule.",
  "A list of {kind, text, source, date}. Newspaper items are own-words summaries, never copied text.",
  "Illustration: RANK 24 -> 3; PRICE above 200-EMA; NEWSPAPER Mint p.9 broker call.",
  "You can check every reason yourself.")
t("blocked_by", "Blocked by", "today", "learn-today",
  "Why a BUY cannot be acted on today.",
  "Listed when a gate fails: stale data, paused, regime not RISK_ON, suspected red flag, sector cap.",
  "Illustration: BUY blocked by STALE_DATA.",
  "A blocked BUY is shown, not hidden, so you see the reason.")
t("nothing_to_do", "Nothing to do today", "today", "learn-today",
  "No rule fired, so the model would make no trade.",
  "Shown when the actions list is empty.",
  "Illustration: a quiet day: every holding still ranks inside 40 and no stop is near.",
  "Doing nothing is often right; costs and tax punish needless trading.")
t("kill_switch", "Kill switch (paused)", "today", "learn-today",
  "A manual stop: hold everything, buy nothing new.",
  "When config sets paused: true, latest.json carries it and the site shows 'paused: hold, no new buys' (D26). Sell rules are still shown.",
  "Illustration: Sir pauses the model during a data problem.",
  "A safe brake if anything looks wrong.")
t("no_new_buys", "No new buys", "today", "learn-today",
  "Today the model buys nothing new; existing holdings are only checked against sell rules.",
  "Triggered by RISK_OFF regime, stale data, the kill switch, or (for one stock) a red flag.",
  "Illustration: NIFTY 50 below its 200-EMA -> no new buys, no forced sells.",
  "New money waits for better conditions.")
t("sector_view", "Sector view", "today", "learn-experts",
  "What the papers say about one sector, mapped to NSE industries.",
  "Positive, neutral or negative, with the papers and a short own-words summary. Shown as context and reasons; never a BUY on its own; expires after 60 trading days (D19).",
  "Illustration: IT - POSITIVE: deal wins and a weaker rupee help exporters (ET, Mint).",
  "Explains moves without letting themes override the model.")
t("red_flag", "Red flag", "today", "learn-sells",
  "A serious warning sign about a company.",
  "Auditor resignation, qualified audit opinion, SEBI/ED action, default or downgrade below investment grade, insolvency filing, regulator-alleged fraud, promoter pledge rising or above 20%.",
  "Illustration: the statutory auditor resigns mid-year.",
  "Such events often come before large falls; they override good ranks.")
t("red_flag_suspected", "SUSPECTED red flag", "today", "learn-sells",
  "A warning sign that is not confirmed yet: no new buys of that stock, and watch it. It never sells a holding on its own.",
  "Level SUSPECTED (D20 as amended 8 Dec 2026): one paper only, an unverified report, or a small official action (settlement order, monetary penalty, adjudication or penalty order, show-cause notice, compounding, an order against a person 'in the matter of' the company) without a strong cue. It blocks new buys until confirmed or cleared. A red flag in today's latest.json 2.0 (triage_inputs.red_flags) carries no level, so the site treats it as SUSPECTED (WATCH), never as a sell.",
  "Illustration: BS alone reports a pledge increase.",
  "Caution without overreacting to one report.")
t("red_flag_confirmed", "CONFIRMED red flag", "today", "learn-sells",
  "The warning is confirmed: the model sells at the next open.",
  "Level CONFIRMED: an official item, or two papers, or one paper reporting a hard event (auditor resignation, default/downgrade below investment grade, SEBI/ED action, insolvency filing, regulator-alleged fraud) (D20, D22c). Only a red_flags row whose level is CONFIRMED gives a SELL label; the 30-day LTCG delay never applies to it (D22f).",
  "Illustration: an exchange filing confirms the auditor resigned.",
  "Hard events are not worth waiting out.")
t("papers_read", "Newspapers read today", "today", "learn-experts",
  "Which papers (FE, ET, Mint, BS) the reader finished this morning; magazines you upload are read too.",
  "Each paper shows one of six statuses (Read, Partly read, Not uploaded, File name unclear, Reading failed, Reader did not run), pages read of total and items extracted. A paper counts as read only with the status Read; a partly read paper is shown as 'partly read', never as read. PDFs are deleted after the run (AD7).",
  "Illustration: BS MISSING - not uploaded before the 09:30 reader started.",
  "Tells you whether today's views are complete.")
t("paper_status", "Paper status", "today", "learn-experts",
  "Read = every page read. Partly read = some pages or files not read. Not uploaded = no file for today. File name unclear = a file name matched two papers, so it was not read (rename it). Reading failed = the reader hit an error. Reader did not run = the morning reader has not run.",
  "Status per paper from the Step 2B reader: READ, PARTIAL, MISSING, AMBIGUOUS, FAILED or NOT_RUN. A paper uploaded as several files is READ only when every file was read; otherwise PARTIAL with a note naming the file not read. The total page count can be unknown (shown as ?).",
  "Illustration: Mint PARTIAL 18/20 - two scanned pages could not be read.",
  "A missing paper is a status, never a silent gap.")
t("paper_fe", "FE - Financial Express", "today", "learn-experts",
  "One of the four papers Sir uploads each morning.",
  "Financial Express e-paper PDF, read in full by the automatic reader; facts only are kept.",
  "Illustration: FE p.7 reports a company event.",
  "One of four independent sources for views and red flags.")
t("paper_et", "ET - Economic Times", "today", "learn-experts",
  "One of the four papers Sir uploads each morning.",
  "Economic Times e-paper PDF, read in full; facts only are kept.",
  "Illustration: ET p.14 carries a broker's stock call.",
  "One of four independent sources.")
t("paper_mint", "Mint", "today", "learn-experts",
  "One of the four papers Sir uploads each morning.",
  "Mint e-paper PDF, read in full; facts only are kept.",
  "Illustration: Mint p.9 has an analyst's buy call.",
  "One of four independent sources.")
t("paper_bs", "BS - Business Standard", "today", "learn-experts",
  "One of the four papers Sir uploads each morning.",
  "Business Standard e-paper PDF, read in full; facts only are kept.",
  "Illustration: BS p.11 reports a pledge change.",
  "One of four independent sources.")
t("pages_read", "Pages read", "today", "learn-experts",
  "How many pages of the paper the reader got through.",
  "pages_read / pages_total from the reader, in pages or, for a paper read from its plain text, in text sections. Only pages that were really read count; unreadable pages are shown separately.",
  "Illustration: 18 of 20 pages.",
  "Shows how complete the extraction is.")

# ---------------- Rankings / model ----------------
t("rankings_page", "Rankings", "rankings", "learn-ranks",
  "Every stock in the universe, sorted by the model's rank.",
  "One list for the whole universe: 50% quality + 50% volatility-adjusted momentum. Quality is membership of NSE Indices' quality lists (Sir, 8 Dec 2026), scored the same way for every sector; both halves become percentile ranks before they are added (model.rank_method).",
  "Illustration: rank 1 is the best combined score today.",
  "Shows where any stock stands and why.")
t("rank", "Rank", "rankings", "learn-ranks",
  "The stock's place in the universe: 1 is best.",
  "Position after sorting the combined score. Blank when a gate failed or data is missing.",
  "Illustration: rank 3 of 452 ranked stocks.",
  "Buy in the top 20; sell when worse than 40 at the weekly check.")
t("prev_rank", "Previous rank", "rankings", "learn-ranks",
  "The rank at the last weekly check.",
  "Rank from the previous weekly (Saturday) list; the change shows momentum in the ranking itself.",
  "Illustration: 24 -> 3 means the stock rose 21 places.",
  "Big moves explain new BUY or SELL cards.")
t("rank_buffer", "Rank buffer (buy top 20, sell below 40)", "rankings", "learn-ranks",
  "Buy only the very best, but keep a holding until it falls well down the list.",
  "Enter at rank 20 or better; exit only when worse than 40 at the weekly check. The gap stops needless back-and-forth trading (Novy-Marx & Velikov 2016; NSE Momentum 30 uses a buffer).",
  "Illustration: a holding slipping from 18 to 32 is kept; at 41 it is a rank exit.",
  "Cuts costs and tax from churning.")
t("top_20", "Top 20 (buy zone)", "rankings", "learn-ranks",
  "Ranks 1-20: the only stocks the model would buy.",
  "BUY needs rank <= model.top_n (20) and every gate passing.",
  "Illustration: rank 20 qualifies; rank 21 does not.",
  "Fresh money goes only to the strongest names.")
t("hold_rank", "Hold rank (40)", "rankings", "learn-sells",
  "A holding is kept while its rank is 40 or better.",
  "model.hold_rank / sell_rules.hold_rank. Worse than 40 at the weekly check = rank exit (D22a).",
  "Illustration: rank 38 = keep; rank 52 = rank exit.",
  "Half of the buffer rule.")
t("score", "Score", "rankings", "learn-ranks",
  "The combined number the ranks come from.",
  "Percentile method (model.rank_method = percentile): 0.5 x quality percentile + 0.5 x momentum percentile, ordered by that, then by momentum percentile, then by symbol, and shown on the engine's 0-100 scale. The older z-score method adds the two z-scores instead. Only the order matters.",
  "Illustration: two stocks with scores 96.7 and 95.6 rank 1 and 2.",
  "Shows how close neighbours are.",
  formula="composite = 0.5 x quality_pct + 0.5 x momentum_pct (percentile); 0.5 x quality_z + 0.5 x momentum_z (z-score variant)")
t("decision", "Decision", "rankings", "learn-ranks",
  "The model's label for new money: BUY, HOLD, AVOID or INSUFFICIENT_DATA.",
  "Top 20 BUY, 21-40 HOLD, worse than 40 AVOID; missing inputs = INSUFFICIENT_DATA.",
  "Illustration: rank 25 = HOLD: keep it if you own it, do not add new money.",
  "One word that summarises the rank and the gates.")
t("decision_buy", "BUY (decision)", "rankings", "learn-ranks",
  "Rank 1-20 and every gate passes.",
  "decision BUY in latest.json; never with missing data or a non-RISK_ON regime (validator).",
  "Illustration: rank 7, data complete, above 200-EMA.",
  "Candidates for fresh money.")
t("decision_hold", "HOLD (decision)", "rankings", "learn-ranks",
  "Ranks 21-40: keep if owned, do not buy more.",
  "decision HOLD.",
  "Illustration: rank 34.",
  "Inside the buffer zone.")
t("decision_avoid", "AVOID (decision)", "rankings", "learn-ranks",
  "Worse than rank 40, or a gate failed (e.g. pledge, red flag).",
  "decision AVOID.",
  "Illustration: rank 52, or no rank because the promoter has pledged shares.",
  "Not for new money; if held, a rank exit applies.")
t("decision_insufficient", "INSUFFICIENT_DATA", "rankings", "learn-ranks",
  "The model does not have enough inputs to rank this stock.",
  "Fewer than 80% of quality inputs, under 253 sessions of prices, unknown pledge, or a peer group smaller than 5. Never treated as a sell signal.",
  "Illustration: fundamentals file not filled yet -> every stock shows INSUFFICIENT_DATA.",
  "Missing data shows as missing, never guessed (principle 3).")
t("quality_z", "Quality z-score", "rankings", "learn-ranks",
  "How strong the business is compared with its peers, in standard deviations.",
  "With quality lists (the default since 8 Dec 2026) it is the quality score standardised across the universe; it is kept for comparison, while the rank uses the quality percentile. In the older fundamentals path it was the average z-score of ROE, ROCE, OCF/PAT, debt/equity and PE, with banks/NBFCs scored only against other lenders (D16).",
  "Illustration: +1.2 means about 1.2 standard deviations better than the average peer.",
  "Half of the score; keeps weak businesses out even when prices rise.",
  formula="z = (x - peer mean) / peer standard deviation")
t("momentum_z", "Momentum z-score", "rankings", "learn-ranks",
  "How strongly the price has been rising, adjusted for how jumpy it is.",
  "6-month and 12-month returns, each divided by that window's own annualised volatility (6-month return / 6-month volatility, 12-month return / 12-month volatility), z-scored and averaged 50/50. NSE's Nifty200 Momentum 30 uses one 1-year volatility for both windows and month-end prices; the engine keeps its own-window form until research item R3 decides (G039).",
  "Illustration: two stocks both up 30% in a year; the calmer one gets the higher momentum score.",
  "The other half of the score; momentum has paid in India over long periods but crashes hard at times.",
  formula="momentum = 0.5 x z(r6m / vol6m) + 0.5 x z(r12m / vol12m)")
t("mom_6m", "6-month momentum", "rankings", "learn-ranks",
  "Price change over about 6 months, divided by how much the price swung in those same 6 months.",
  "components.price.mom_6m from the engine: the 6-month return divided by the annualised volatility of the same 6 months (G039).",
  "Illustration: a 15% rise with 25% volatility = 0.6.",
  "Recent trend strength.")
t("mom_12m", "12-month momentum", "rankings", "learn-ranks",
  "Price change over about 12 months, divided by how much the price swung in those same 12 months.",
  "components.price.mom_12m: the 12-month return divided by the annualised volatility of the same 12 months (G039).",
  "Illustration: a 30% rise with 25% volatility = 1.2.",
  "Longer trend strength.")
t("vol_12m", "12-month volatility", "rankings", "learn-ranks",
  "How much the price usually swings, as a yearly percentage.",
  "Annualised standard deviation of daily returns over 12 months.",
  "Illustration: 0.25 = about 25% a year.",
  "Used to scale momentum: a smooth rise counts for more than a wild one.",
  formula="vol = stdev(daily returns) x sqrt(252)")
t("close_price", "Close (previous session)", "rankings", "learn-data",
  "The stock's last closing price on NSE, with its date.",
  "watchlist[].components.price.close with watchlist[].asof, split/bonus adjusted.",
  "Illustration: close 955.00 as of 2026-12-04.",
  "The price used for value, P&L and stop distances.")
t("above_ema200", "Above own 200-EMA", "rankings", "learn-ranks",
  "Whether the stock is above its own 200-day average (its own uptrend).",
  "A BUY needs the stock's close above its own 200-day EMA.",
  "Illustration: close 955 vs EMA 900 = above.",
  "Avoids buying stocks in a downtrend.")
t("below_200dma", "Below 200-day average", "rankings", "learn-triage",
  "The stock is under its own long-term average: a sign the trend is broken.",
  "triage_inputs.below_200dma = close below the 200-day average. Used in triage step 2.",
  "Illustration: close 118 vs 200-day average 135.",
  "A broken trend plus a weak rank is an exit signal for a losing holding.")
t("return_12m", "12-month return", "rankings", "learn-triage",
  "How much the price changed over the last 12 months.",
  "triage_inputs.return_12m_pct, adjusted for splits and bonuses.",
  "Illustration: -15% means the price is 15% lower than a year ago.",
  "Negative 12-month return is part of the broken-trend test.")
t("peer_group", "Peer group", "rankings", "learn-ranks",
  "Who a company is compared with for quality.",
  "non_financial (everyone else) or financial (banks, NBFCs). Quality z-scores are computed only inside the group (D16).",
  "Illustration: a bank's NPA is compared only with other lenders' NPAs.",
  "Debt/equity means nothing for a lender, so lenders need their own yardstick.")
t("bank_model", "Bank / NBFC quality model", "rankings", "learn-ranks",
  "Lenders are scored on ROA, ROE, bad loans and capital, not on debt.",
  "ROA and ROE (higher better), gross and net NPA % (lower better), CRAR (higher better), P/B vs own 5-year median (optional) (D16).",
  "Illustration: a bank with low NPAs and high CRAR gets a high quality z among banks.",
  "Puts banks on a fair footing.")
t("completeness_gate", "Completeness gate", "rankings", "learn-ranks",
  "A stock is ranked only when every input it needs is there.",
  "Quality-lists mode: a current quality score and a full year of prices (fewer than 254 sessions -> INSUFFICIENT_DATA, reason COMPLETENESS_GATE). The older fundamentals path also needed 80% of its quality inputs.",
  "Illustration: a stock listed 8 months ago has too little price history -> not ranked.",
  "No rank from half a picture.")
t("quality_coverage", "Quality coverage", "rankings", "learn-ranks",
  "Share of the quality inputs that are known for this stock.",
  "components.quality_coverage from 0 to 1.",
  "Illustration: 0.6 = 60% of inputs present (below the 80% gate).",
  "Explains INSUFFICIENT_DATA.")
t("missing_inputs", "Missing inputs", "rankings", "learn-data",
  "Which data the model still needs for this stock.",
  "watchlist[].missing lists the field names, e.g. roce_pct or crar_pct.",
  "Illustration: missing roce_pct, ocf_to_pat.",
  "Tells you exactly what to fill in the fundamentals import.")
t("pledge_gate", "Promoter pledge (old gate code)", "rankings", "learn-ranks",
  "A reported promoter pledge increase is a red flag that blocks new buys; pledge is no longer a separate gate.",
  "D12 as amended on 8 Dec 2026: a known pledge figure is not a required input, because no free official pledge source reaches the engine. A reported pledge creation or increase is the red flag pledge_increase (SUSPECTED blocks new buys, D20). The code PLEDGE_GATE appears only when a pledge number is supplied and is above the limit in the model file: that stock is AVOID.",
  "Illustration: a paper reports that promoters pledged more shares -> red flag pledge_increase, SUSPECTED: no new buys until it is checked.",
  "Pledged shares can be sold by lenders in a fall, making it worse.")
t("flags", "Flags", "rankings", "learn-ranks",
  "Short codes for notable conditions on a stock.",
  "watchlist[].flags, e.g. ADVERSE_EVENT:auditor_resignation or SUSPECTED:pledge_increase.",
  "Illustration: ADVERSE_EVENT blocks any BUY (validator).",
  "Machine-readable warnings behind the decision.")
t("universe", "Universe (Nifty 500 after liquidity filter)", "rankings", "learn-ranks",
  "The list of stocks the model looks at.",
  "Nifty 500 (niftyindices.com list) minus the bottom 10% by 6-month average traded value (D12). Stocks dropped by that screen still appear in the list with no rank, AVOID and the reason LIQUIDITY_BOTTOM_10PCT.",
  "Illustration: about 450 stocks remain after the filter.",
  "Broad enough for momentum, liquid enough to trade.")
t("sector", "Sector", "rankings", "learn-ranks",
  "The broad business area of a company (NSE classification).",
  "NSE macro-sector / sector from the industry map (Step 2A).",
  "Illustration: Financial Services, Information Technology.",
  "Used for the 25% sector cap and to match newspaper sector views.")
t("industry", "Industry", "rankings", "learn-ranks",
  "A finer business group inside a sector.",
  "NSE industry / basic industry from the Step 2A map.",
  "Illustration: Private Sector Bank inside Financial Services.",
  "Newspaper sector views are mapped to industries.")
t("filter_decision", "Filter by decision", "rankings", "learn-ranks",
  "Show only BUY, HOLD, AVOID or INSUFFICIENT_DATA rows.",
  "A display filter; it does not change any data.",
  "Illustration: pick AVOID to list every stock outside the buffer.",
  "Find what matters quickly.")
t("filter_sector", "Filter by sector", "rankings", "learn-ranks",
  "Show only one sector's stocks.",
  "A display filter on watchlist[].sector.",
  "Illustration: pick Financial Services.",
  "Compare peers side by side.")
t("search_symbol", "Search", "rankings", "learn-ranks",
  "Type part of a symbol or name to find a stock.",
  "Filters the table in the browser; nothing is sent anywhere.",
  "Illustration: type 'gam' to find SMPL_GAMMA.",
  "Quick lookup.")

# ---------------- Stock detail ----------------
t("stock_detail", "Stock detail", "stock", "learn-ranks",
  "Everything the model knows about one stock on one page.",
  "Rank, decision, quality and momentum parts, missing inputs, triage inputs, price chart, actions, newspaper views and red flags for the symbol.",
  "Illustration: open SMPL_GAMMA from the Rankings table.",
  "Lets you check a decision end to end.")
t("price_chart", "Price chart", "stock", "learn-data",
  "Closing prices for about a year, oldest on the left. Each BUY row on Today links here ('chart').",
  "Drawn from latest.json price_history (split/bonus adjusted) when present. Switch Daily / Monthly above the chart.",
  "Illustration: a line rising from 700 to 955 over 12 months.",
  "Shows the trend behind the momentum score.")
t("triage_inputs", "Triage inputs", "stock", "learn-triage",
  "The four public facts the underwater-holding check needs.",
  "rank, below_200dma, return_12m_pct and red_flags, published per stock in latest.json (no holdings).",
  "Illustration: rank 52, below 200-day average, 12-month -15%, no red flags.",
  "Your private holding data meets these only in your browser.")

# ---------------- Portfolio ----------------
t("portfolio_page", "My Portfolio", "portfolio", "learn-portfolio",
  "Your own holdings, read only inside this browser tab.",
  "holdings.csv is read with FileReader; nothing is uploaded or saved. Prices come from latest.json.",
  "Illustration: load the SAMPLE files to see how it works with fictional holdings.",
  "Private data never leaves your device (AD3).")
t("holdings_file", "holdings.csv", "portfolio", "learn-privacy",
  "A small file on your device listing what you own.",
  "Columns type,id,name,quantity,avg_cost,buy_date. STOCK rows use the NSE symbol; MF rows the AMFI scheme code. One row per lot if buy dates differ. Write quantity and avg_cost as your broker shows them today. Optional columns: cost_basis (broker_adjusted, the default, or original for a lot written as you bought it) mf_kind (equity, the default, or debt or liquid) and cost_basis_checked (yes once you have checked the lot's cost basis after a demerger the price history adjusts; blank = not checked, so a lot bought before such a demerger keeps its stop-loss and trim off). A row with an unknown word or an impossible date is skipped and reported, never guessed.",
  "Illustration: STOCK,SMPL_ALPHA,Sample Alpha,120,1210,2025-05-12",
  "The site reads it in this tab only; closing the tab forgets it.")
t("profile_file", "user_profile.json", "planner", "learn-privacy",
  "Your private planner inputs: cash, expenses, rates with sources, slab.",
  "Three blocks: allocation, rates ({value, source, asof} each), tax (your slab, what remains of the LTCG exemption, PPF cap). Optional: broker {dp_charge_inr}; algo {capital_inr, risk_per_trade_pct, max_position_weight_pct}; caps {max_stock_pct, max_sector_pct} (your own limits, % - per stock and per NSE sector; null or absent = not set; 0 or text = invalid, said so); free_cash {inr, asof} (the cash you have for new buys, with its date - the BUY tickets together never pass it). Read in the browser only (D11).",
  "Illustration: rates.FD = {value 7.0, source: your bank's page, asof 2026-12-01}.",
  "Planner numbers are only as good as these inputs, so each rate needs a source and date.")
t("load_sample_files", "Load SAMPLE files", "portfolio", "learn-privacy",
  "Fill the page with made-up holdings to see how it works.",
  "Loads website/data/sample_holdings_SYNTHETIC.csv and sample_profile_SYNTHETIC.json (fictional, public). Your own files are never fetched; they only enter by the file picker.",
  "Illustration: 8 fictional holdings appear, each labelled SAMPLE.",
  "A safe demo without your data.")
t("forget_files", "Forget loaded files", "portfolio", "learn-privacy",
  "Clear your holdings and profile from this tab now.",
  "Empties the in-memory copy. Nothing was stored anyway (no localStorage, cookies or uploads).",
  "Illustration: press it before handing the device to someone.",
  "Extra peace of mind.")
t("quantity", "Quantity", "portfolio", "learn-portfolio",
  "How many shares or units you hold.",
  "From your holdings.csv (private, in-browser only).",
  "Illustration: 120 shares.",
  "Value = quantity x price.")
t("avg_cost", "Average cost (entry)", "portfolio", "learn-portfolio",
  "What you paid per share on average.",
  "avg_cost from holdings.csv, read as your broker shows it today (already adjusted for splits and bonuses) unless the row says cost_basis=original. It is the entry price for the stop-loss from entry ({rule:stop_loss_from_entry_pct}%) and the base for P&L. The Cost tile is the total paid for all holdings.",
  "Illustration: bought 100 at 1,000 and 100 at 1,200 -> 1,100 average.",
  "The base for P&L, tax and the entry stop.",
  formula="avg cost = total paid / total shares")
t("market_value", "Market value", "portfolio", "learn-portfolio",
  "What the holding is worth at the last close.",
  "quantity x close (stocks) or units x NAV (funds), with the price date.",
  "Illustration: 120 x 1,840 = Rs 2,20,800.",
  "The base for weights and the trim rule.",
  formula="value = quantity x close")
t("unrealised_pnl", "Unrealised P&L", "portfolio", "learn-portfolio",
  "Profit or loss on paper if you sold at the last close, before costs and tax.",
  "value - cost. It becomes realised only when you sell.",
  "Illustration: value 2,20,800 - cost 1,45,200 = +Rs 75,600.",
  "Shows winners and losers at a glance.",
  formula="P&L = value - quantity x avg cost")
t("pnl_pct", "P&L %", "portfolio", "learn-portfolio",
  "Profit or loss as a percentage of what you paid.",
  "(value / cost - 1) x 100.",
  "Illustration: +52.1% on SMPL_ALPHA.",
  "Used for the triage trigger (loss more than 15%).",
  formula="P&L % = (value / cost - 1) x 100")
t("weight", "Weight", "portfolio", "learn-sells",
  "Share of your stocks and equity funds that sits in this holding.",
  "holding value / weight base x 100. The weight base is stocks + equity funds; a holding without a price counts at cost and is flagged; debt and liquid funds and cash are not in it.",
  "Illustration: 2,20,800 / 9,70,000 = 22.8%.",
  "Above {rule:trim_above_weight_pct}% triggers the trim rule; above 25% a concentration warning.",
  formula="weight = value / (stocks + equity funds) x 100")
t("portfolio_total", "Portfolio value", "portfolio", "learn-portfolio",
  "Total value of your holdings.",
  "Sum of market values. A holding without a usable price or cost basis is counted at cost and flagged, because its P&L is not known. P&L and P&L % are worked out on the priced holdings only.",
  "Illustration: Rs 9,70,000 from 7 priced holdings plus Rs 5,000 at cost for one without a price.",
  "The headline number for your holdings; the weight base is shown under the table.")
t("tax_term", "Tax status (STCG / LTCG)", "portfolio", "learn-tax",
  "Whether a sale today would be short-term or long-term for tax.",
  "Listed shares and equity funds are long-term only if sold AFTER buy date + {tax:long_term_if_held_more_than_months} calendar months; otherwise short-term. Exactly 12 months is still short-term.",
  "Illustration: bought 2025-12-07: a sale on 2026-12-07 is short-term, on 2026-12-08 long-term.",
  "Short-term gains are taxed at a higher rate than long-term ones.",
  india="Income-tax Act 2025 (from 1 Apr 2026): STCG s.196 (old 111A), LTCG s.198 (old 112A).")
t("stcg", "STCG (short-term capital gain)", "portfolio", "learn-tax",
  "Profit on shares or equity funds held 12 months or less.",
  "Taxed at {tax:stcg_rate} plus cess of {tax:health_education_cess} on the tax (rates from engine constants, with their dates).",
  "Illustration: Rs 10,000 short-term gain -> tax = 10,000 x STCG rate x (1 + cess). The page shows the live figure from the constants.",
  "Waiting past 12 months can lower the tax a lot.",
  formula="tax = gain x STCG rate x (1 + cess)",
  india="Section 196 of the Income-tax Act 2025 (old 111A). The rebate (old 87A / new 156) does not apply to this tax.")
t("ltcg", "LTCG (long-term capital gain)", "portfolio", "learn-tax",
  "Profit on shares or equity funds held more than 12 months.",
  "Taxed at {tax:ltcg_rate} plus cess on gains above the yearly exemption of {tax:ltcg_annual_exemption_inr} (rupees).",
  "Illustration: Rs 2,00,000 long-term gains in a year -> tax on 2,00,000 minus the exemption, at the LTCG rate, plus cess.",
  "The yearly exemption is worth using every March (book and rebuy).",
  formula="tax = max(0, gains - exemption) x LTCG rate x (1 + cess)",
  india="Section 198 of the Income-tax Act 2025 (old 112A).")
t("ltcg_exemption", "LTCG exemption", "portfolio", "learn-tax",
  "The first slice of long-term gains each financial year that is tax-free.",
  "Value from engine constants: {tax:ltcg_annual_exemption_inr} rupees per FY for listed equity and equity funds. Your profile says how much is left this FY; the site uses that amount once for the whole portfolio, in the order of your file, never the full amount for every holding. With no figure in the profile none is assumed.",
  "Illustration: if Rs 40,000 of the exemption is already used this FY, only the rest remains, and the first long-term gain in your file uses it first.",
  "Counting the same exemption on every holding would understate the tax.")
t("cess", "Health and education cess", "portfolio", "learn-tax",
  "An extra charge on top of income tax.",
  "{tax:health_education_cess} of the tax (and surcharge), from engine constants.",
  "Illustration: tax of Rs 2,000 -> cess on top makes it 2,000 x (1 + cess).",
  "Every tax figure here includes it.",
  formula="total tax = tax x (1 + cess)")
t("surcharge", "Surcharge", "portfolio", "learn-tax",
  "An extra tax for high incomes; on these gains it is capped.",
  "Capped at {tax:surcharge_cap_on_these_gains} for STCG/LTCG on listed equity; income-dependent and NOT modelled on this site.",
  "Illustration: only relevant if total income is above Rs 50 lakh.",
  "If it applies to you, real tax is higher than shown.")
t("days_to_ltcg", "Days to long-term", "portfolio", "learn-tax",
  "How many days until a sale would become long-term.",
  "First long-term day = buy date + 12 calendar months + 1 day (same month arithmetic as the engine).",
  "Illustration: bought 2025-12-27 -> long-term from 2026-12-28.",
  "A short wait can save tax, but never for a stop-loss or red flag.")
t("stop_loss_entry", "Stop-loss from entry (18%)", "portfolio", "learn-sells",
  "Sell if the close falls 18% or more below what you paid.",
  "Stop price = entry x (1 - {rule:stop_loss_from_entry_pct}%). The close at or below it -> SELL at the next open (D22b). Entry = your average cost. Prices on this site are split/bonus adjusted, so when NSE published a split or bonus after your buy date the entry is multiplied by its adjustment factor (1:1 bonus = 0.5) and the alert says so. If the data cannot tell whether one happened, or the factor is unknown, this check is skipped and you see 'check cost basis'. The test uses the exact stop; the 2-decimal stop on screen is rounded for display only.",
  "Illustration: entry 415 -> stop 340.30; close 328 is below it.",
  "Limits how much one mistake can cost.",
  formula="stop = entry x (1 - 18/100)")
t("stop_loss_trailing", "Trailing stop (20% from high)", "portfolio", "learn-sells",
  "Sell if the close falls 20% or more below the highest close since you bought.",
  "Stop price = highest close since entry x (1 - {rule:stop_loss_from_high_pct}%) (D22b). It needs the price history since your buy date. latest.json carries about one year of closes, so for an older holding the high shown is 'at least' and the row says the trailing stop is only partly checked.",
  "Illustration: highest close 399.35 since entry -> stop 319.48; close 328 is 17.9% below the high.",
  "Protects profits as well as capital; cut momentum-crash losses sharply in US data.",
  formula="trail stop = highest close since entry x (1 - 20/100)")
t("cost_basis_check", "Check cost basis", "portfolio", "learn-sells",
  "This row is marked as an original lot, and the data cannot show which splits or bonuses came after you bought it.",
  "Only for a row with cost_basis=original. The site adjusts an original lot (quantity / factor, cost x factor) only when latest.json proves that every date since your purchase was checked for splits and bonuses and gives each factor. When it cannot (the buy date is before the checked window, there is no buy date, or a factor is not published) nothing is worked out for the row: no value, P&L, weight or stop-loss, and it counts at cost. Fix: enter the quantity and average cost your broker shows today and leave cost_basis blank.",
  "Illustration: an original lot bought in 2019, while the engine's corporate-action check starts in 2021 -> 'check cost basis'.",
  "Stops a false loss or a false 'sell' caused by a bonus or split, not by a real fall.",
  formula="original lot: quantity / product of factors, cost x product of factors (total cost unchanged)")
t("stop_room", "Room to stop", "portfolio", "learn-sells",
  "How far the price can still fall before the stop is hit.",
  "(close - stop) / close x 100. Negative or zero = stop hit.",
  "Illustration: close 104, stop 82 -> 21.2% room.",
  "Shows which holdings are close to an exit.",
  formula="room % = (close - stop) / close x 100")
t("highest_close", "Highest close since entry", "portfolio", "learn-sells",
  "The best closing price since your buy date.",
  "Found in latest.json price_history for every symbol at once (no per-stock request, so the server never learns what you hold).",
  "Illustration: 2,080.80 is the highest close since 2025-05-12.",
  "The base of the trailing stop.")
t("sell_alert", "Sell alert (your holding)", "portfolio", "learn-sells",
  "A sell rule has fired on a stock you hold.",
  "The browser applies D22 to your holdings: rank exit, stop-loss (entry or trailing), confirmed red flag, trim, with the tax-aware delay for ranks 41-50.",
  "Illustration: SMPL_DELTA - close is 21% below your entry: stop-loss.",
  "The same rules as the model portfolio, applied privately to your own holdings.")
t("rank_exit", "Rank exit (D22a)", "portfolio", "learn-sells",
  "The stock fell out of the top 40 at the weekly check.",
  "Rank worse than {rule:hold_rank} at the weekly check (the week's last close, Saturday list) -> SELL at Monday's open. A null rank with AVOID (a gate failed) counts as worse. The rule is weekly: on any other day a weak rank on your holding is only a WATCH (see Rank exit pending).",
  "Illustration: rank 52 at the weekly check.",
  "Keeps the portfolio in the strongest names without selling on one day's rank.")
t("ltcg_delay", "Tax-aware delay (D22f)", "portfolio", "learn-sells",
  "A rank exit can wait a few days to become long-term.",
  "Only for a rank exit, only for ranks 41-50, only within 30 days of the 12-month mark. Never for a stop-loss or red flag.",
  "Illustration: rank 45, long-term in 21 days -> wait, then exit.",
  "Saves tax when the signal is mild.")
t("trim_rule", "Trim rule (D22d)", "portfolio", "learn-sells",
  "A holding above {rule:trim_above_weight_pct}% of the portfolio is cut back to {rule:trim_to_weight_pct}%.",
  "sell_rules.trim_above_weight_pct and trim_to_weight_pct, measured on the weight base: stocks + equity funds, a holding without a price at cost, cash not counted. The rule is not checked on a holding that has no price.",
  "Illustration: weight 22.8% -> trim back to the target weight.",
  "Concentration risk control.")
t("profit_alert", "Profit alert (D22e)", "portfolio", "learn-goal",
  "A note that a holding is ahead of your goal after costs and tax; there is no forced sale.",
  "Shown when the after-cost return beats the compound 0.033%/day goal for the days held. D22e: profit alerts never force a sale (D23: no fixed take-profit).",
  "Illustration: held 300 days, goal (compound) about 10.4%, net after costs and tax 25%: profit alert.",
  "Information only; momentum winners are usually best left to run.")
t("concentration", "Concentration warning", "portfolio", "learn-sells",
  "One stock is a very large part of your money.",
  "Shown when a stock is above 25% of the portfolio (triage) and is the reason for the trim rule above 10%.",
  "Illustration: one stock at 30% of everything.",
  "A single bad event could hurt badly.")
t("needs_data", "NEEDS_DATA", "portfolio", "learn-triage",
  "The site cannot judge this holding: a price or model input is missing.",
  "Price missing, symbol not in latest.json, rank/trend missing, or INSUFFICIENT_DATA. A data gap is never an exit.",
  "Illustration: SMPL_GAPS is not in the engine universe.",
  "Missing data is shown, not guessed. Add the symbol to the engine universe to get data.")
t("triage", "Underwater triage (D14)", "portfolio", "learn-triage",
  "A step-by-step check for holdings that are well below cost.",
  "Trigger: loss above 15% or above Rs 3 lakh. Then: 1 CONFIRMED red flag -> exit/harvest (a SUSPECTED or unlevelled flag does not stop triage: it adds 'check before deciding; no new buys'); 2 broken trend and rank outside 40 -> exit/harvest; 3 fresh-money test: rank 40 or better -> turnaround hold, else exit/harvest.",
  "Illustration: down 22% with a confirmed red flag -> exit or tax-loss-harvest candidate (step 1).",
  "Stops hoping on losers that the model would never buy today.")
t("triage_trigger", "Triage trigger", "portfolio", "learn-triage",
  "When a holding is checked: more than 15% below cost OR a loss above Rs 3 lakh.",
  "Both thresholds are Sir's (D14).",
  "Illustration: 8% down but Rs 3,20,000 lost -> triggered.",
  "Big rupee losses matter even when the percentage is small.")
t("exit_harvest", "EXIT_HARVEST", "portfolio", "learn-triage",
  "Exit or tax-loss-harvest candidate: review with the reasons shown.",
  "Result of triage steps 1-3. Shows the harvest value with its arithmetic and the set-off note. Not an order.",
  "Illustration: step 2 - below 200-day average, 12-month return negative, rank 52.",
  "The model would not buy it today, so holding it is a fresh bet against the model.")
t("turnaround_hold", "TURNAROUND_HOLD", "portfolio", "learn-triage",
  "Keep for now: the model would still buy it today.",
  "Fresh-money test passed (rank 40 or better). Review at the next weekly check; do not average down while below the 200-day average.",
  "Illustration: down 18% but rank 25.",
  "Not every loss is a mistake.")
t("review_manually", "REVIEW_MANUALLY", "portfolio", "learn-triage",
  "Mutual funds are not ranked: compare the fund with its benchmark yourself.",
  "Triage result for MF rows that hit the trigger.",
  "Illustration: an index fund down 16% in a market fall.",
  "Funds need a different check (benchmark, costs).")
t("not_triggered", "NOT_TRIGGERED", "portfolio", "learn-triage",
  "The loss is too small for triage.",
  "Loss not above 15% and not above Rs 3 lakh.",
  "Illustration: down 10%, Rs 1,000 lost.",
  "No action needed from triage.")
t("triage_step", "Triage step", "portfolio", "learn-triage",
  "Which step of the triage table decided the result (1, 2 or 3).",
  "1 = CONFIRMED red flag; 2 = broken trend + rank outside 40; 3 = fresh-money test.",
  "Illustration: step 3 for a stock at rank 60 with an intact trend.",
  "Lets you trace the decision.")
t("harvest_value", "Harvest value", "portfolio", "learn-tax",
  "Tax you could save this year by booking the loss against gains.",
  "loss x rate x (1 + cess): against STCG uses {tax:stcg_rate}; against LTCG above the exemption uses {tax:ltcg_rate}. Rs 0 if there are no gains to offset; a long-term loss can never offset STCG. A loss not used this year carries forward for {tax:loss_carry_forward_years} when the return is filed on time.",
  "Illustration: Rs 1,00,000 short-term loss against STCG -> loss x STCG rate x (1 + cess); the page shows the rupee result from the constants.",
  "Turns a loss into a real tax saving when gains exist.",
  formula="harvest = loss x rate x (1 + cess)")
t("set_off", "Set-off rules", "portfolio", "learn-tax",
  "Which losses can reduce which gains.",
  "Short-term loss -> against short-term then long-term gains. Long-term loss -> only against long-term gains.",
  "Illustration: a long-term loss cannot reduce this year's STCG.",
  "Decides whether a harvest saves tax this year.")
t("carry_forward", "Carry forward", "portfolio", "learn-tax",
  "Unused capital losses can be used in later years.",
  "For {tax:loss_carry_forward_years} years, if the income-tax return is filed by the due date.",
  "Illustration: a loss booked this year with no gains saves nothing now but can offset next year's gains.",
  "File the ITR on time to keep losses.")
t("wash_sale", "Rebuying after a loss sale", "portfolio", "learn-tax",
  "India has no written wash-sale rule, but rebuying the same stock the same day is risky.",
  "Prefer a similar but different holding (e.g. the core index fund) or wait. Confirm with a CA.",
  "Illustration: sell a losing stock, put the money in the Nifty 50 index fund.",
  "Keeps the harvest defensible.")
t("goal_0033", "0.033% per day goal", "portfolio", "learn-goal",
  "Sir's target pace: about 1% a month, measured after costs and tax. A monitor, never a promise.",
  "0.033% per calendar day (requirement, PROJECT_MASTER section 11). Shown both simple and compound because Sir did not settle which.",
  "Illustration: over 30 days, simple 0.99% and compound 0.99475%.",
  "Tells you whether a holding is keeping pace after all costs.")
t("goal_simple", "Goal - simple", "portfolio", "learn-goal",
  "The goal added up day by day, without compounding.",
  "days x 0.033%.",
  "Illustration: 365 days x 0.033% = 12.045%.",
  "The lower of the two readings.",
  formula="simple % = n x 0.033")
t("goal_compound", "Goal - compound", "portfolio", "learn-goal",
  "The goal with each day's gain growing on the last.",
  "(1 + 0.00033)^days - 1.",
  "Illustration: 365 days -> about 12.80%.",
  "The stricter reading.",
  formula="compound % = ((1.00033)^n - 1) x 100")
t("annual_hurdle", "Annual hurdle", "portfolio", "learn-goal",
  "What the daily goal adds up to over a year.",
  "Simple 12.045%; compound about 12.80% (365 days).",
  "Illustration: a holding up 11% in a year after costs and tax misses both.",
  "Compare with a Nifty 50 index fund's long-run 10-12% nominal.")
t("after_cost_check", "After-cost check", "portfolio", "learn-goal",
  "Would the holding still meet the goal if sold today, after sell costs and tax?",
  "net = gain - sell-side costs (STT, exchange, SEBI fee, GST, DP charge, assumed slippage) - tax if sold today; compared with the simple and compound goal for the days held. Conservative: costs are not deducted from the taxable gain, and no LTCG exemption is assumed unless your profile says how much remains.",
  "Illustration: 100 shares bought at 1,000 on 2026-06-01, close 1,100 on 2026-12-04: gain 10,000 - sell costs - STCG tax = net; goal (simple) for 186 days = 6.138%.",
  "A small position may not cover costs at that size of move.",
  formula="net % = (gain - sell costs - tax) / cost x 100")
t("trade_costs", "Trading costs (NSE delivery)", "portfolio", "learn-tax",
  "Charges paid on every buy or sell besides the share price.",
  "Brokerage, STT, exchange transaction charge, SEBI fee, stamp duty (buy), GST, DP charge (sell) and assumed slippage, all from engine constants.",
  "Illustration: a Rs 1,00,000 buy costs about Rs 119 in statutory charges (engine worked example, 2 Mar 2026).",
  "Frequent trading must beat this hurdle.")
t("stt", "STT (securities transaction tax)", "portfolio", "learn-tax",
  "A tax on every share trade.",
  "Delivery: {tax:stt_buy_rate} on buys and {tax:stt_sell_rate} on sells (engine constants).",
  "Illustration: on a Rs 1,00,000 sale, STT = 1,00,000 x STT rate.",
  "The biggest statutory cost on delivery trades.")
t("exchange_charge", "Exchange transaction charge", "portfolio", "learn-tax",
  "NSE's fee per trade.",
  "{tax:exchange_txn_rate} of trade value (engine constants, NSE circular).",
  "Illustration: tiny per trade, but GST is charged on it.",
  "Part of every trade's cost.")
t("sebi_fee", "SEBI turnover fee", "portfolio", "learn-tax",
  "The regulator's small fee on trade value.",
  "{tax:sebi_fee_rate} of value (engine constants).",
  "Illustration: Rs 10 per crore traded.",
  "Small, but included for exactness.")
t("stamp_duty", "Stamp duty", "portfolio", "learn-tax",
  "A state duty on buying shares.",
  "{tax:stamp_duty_buy_rate} on the buy side only (engine constants).",
  "Illustration: on a Rs 1,00,000 buy, stamp duty = 1,00,000 x rate.",
  "Paid on buys only.")
t("gst", "GST on charges", "portfolio", "learn-tax",
  "Goods and services tax on brokerage and exchange/SEBI fees.",
  "{tax:gst_rate} of (brokerage + exchange charge + SEBI fee).",
  "Illustration: on Rs 3.17 of fees, GST is under one rupee.",
  "Small, included for exactness.")
t("dp_charge", "DP charge", "portfolio", "learn-tax",
  "A flat fee per stock per day you sell from your demat.",
  "{tax:dp_charge_per_scrip_sell_inr} per scrip per sell day in the site's cost checks (broker-specific; engine constants). The order tickets on Today (batch B3, L.3) use ONLY your own figure from your profile (user_profile.json broker.dp_charge_inr, from your broker's tariff page): empty -> 'DP charge not set', left out of the ticket's total, never guessed. No DP charge on a buy.",
  "Illustration: selling one stock on one day pays it once.",
  "Hurts small sales the most.")
t("slippage", "Slippage (assumption)", "portfolio", "learn-tax",
  "The difference between the price you expect and the price you get.",
  "A design assumption per side by liquidity bucket (engine constants, status ASSUMPTION).",
  "Illustration: you expect 1,000 but fill at 999.50.",
  "Real costs are higher than statutory charges alone.")
t("brokerage", "Brokerage", "portfolio", "learn-tax",
  "Your broker's fee.",
  "{tax:brokerage_rate} for delivery in the engine constants (broker-specific).",
  "Illustration: zero-brokerage delivery at many discount brokers.",
  "Override if your broker charges.")
t("sector_cap", "Sector cap (25%)", "portfolio", "learn-sells",
  "No more than a quarter of the model portfolio in one sector.",
  "D21: buys that would push a sector above 25% are blocked.",
  "Illustration: Financial Services at 25% -> a new bank BUY waits.",
  "Avoids one-sector bets.")
t("position_size_5", "Equal weight 5%", "portfolio", "learn-sells",
  "Each of the 20 model positions starts at 5% of the portfolio at cost.",
  "D21: 20 positions, equal weight.",
  "Illustration: Rs 10 lakh model -> Rs 50,000 per position.",
  "No single idea dominates.")

# ---------------- Planner ----------------
t("planner_page", "Planner", "planner", "learn-planner",
  "Where idle cash should go, step by step, after tax.",
  "A fixed waterfall from your private profile: emergency fund, known short-term need, PPF room, NPS, then equity by your own split (index, flexi-cap and the stock model).",
  "Illustration: Rs 10 lakh -> 2 lakh emergency, 2 lakh short-term, 1 lakh PPF, 50,000 NPS, rest equity.",
  "Puts safety first and shows the arithmetic for every rupee.")
t("waterfall", "Cash waterfall", "planner", "learn-planner",
  "Fill buckets in a fixed order; each gets money only after the one before is full.",
  "Spec section 7 layered plan: 1 emergency, 2 short-term need, 3 PPF, 4 NPS, 5 equity split.",
  "Illustration: no emergency fund yet -> that bucket is filled first.",
  "Safety before returns.")
t("idle_cash", "Investable cash", "planner", "learn-planner",
  "Money you can place now.",
  "allocation.investable_cash in your profile.",
  "Illustration: Rs 10,00,000 sitting in a savings account.",
  "The amount the waterfall divides.")
t("emergency_fund", "Emergency fund", "planner", "learn-planner",
  "Money for surprises, kept safe and quick to reach.",
  "monthly expenses x months (6 suggested) minus what you already have, in a sweep FD or liquid fund (whichever is better after tax).",
  "Illustration: 50,000 x 6 - 1,00,000 = Rs 2,00,000 to add.",
  "Stops you selling shares in a crash to pay bills.",
  formula="gap = monthly expenses x months - existing")
t("sweep_fd", "Sweep FD", "planner", "learn-planner",
  "A fixed deposit linked to your savings account that breaks automatically when needed.",
  "Interest taxed at your slab rate every year.",
  "Illustration: an auto-sweep above Rs 50,000.",
  "Liquid and safe for the emergency fund.")
t("liquid_fund", "Liquid fund", "planner", "learn-planner",
  "A debt mutual fund holding very short-term paper; money back in about a day.",
  "Gains taxed at your slab rate whatever the holding period (bought on or after 1 Apr 2023; VERIFY).",
  "Illustration: rate from the fund factsheet, with its date.",
  "An alternative to a sweep FD.")
t("arbitrage_fund", "Arbitrage fund", "planner", "learn-planner",
  "A fund that earns the small gap between cash and futures prices; taxed like equity.",
  "Return is expected, from the factsheet, never guaranteed. Taxed as equity: STCG {tax:stcg_rate} up to 12 months, LTCG {tax:ltcg_rate} above the exemption after (VERIFY per scheme).",
  "Illustration: for a 9-month need at a 30% slab, arbitrage can beat an FD after tax.",
  "Good for known needs in 3-12 months for high-slab investors.")
t("post_tax_yield", "Post-tax yield", "planner", "learn-planner",
  "What you actually keep after tax, as a yearly %.",
  "FD/liquid: rate x (1 - slab x (1 + cess)). Arbitrage: gain minus equity tax, annualised. PPF: tax-free.",
  "Illustration: a 7% FD at a 30% slab keeps 7 x (1 - 0.30 x (1 + cess)); the planner fills in the cess from the engine constants and shows the result.",
  "Compares products fairly.",
  formula="post-tax = rate x (1 - slab x (1 + cess))")
t("slab_rate", "Slab rate", "planner", "learn-planner",
  "Your highest income-tax rate, which applies to FD interest.",
  "tax.slabRatePct in your profile (you set it).",
  "Illustration: 30% for high incomes in the new regime.",
  "Decides whether FD or arbitrage wins.")
t("tax_regime", "Tax regime (new / old)", "planner", "learn-planner",
  "Which income-tax system you file under.",
  "New regime (s.202, old 115BAC) has lower slabs, fewer deductions; old regime allows 80C (new s.123) etc.",
  "Illustration: PPF and own NPS deductions help only in the old regime.",
  "Changes what PPF and NPS save.")
t("ppf", "PPF", "planner", "learn-planner",
  "Public Provident Fund: government savings scheme, 15 years, tax-free interest.",
  "EEE status; annual cap (your profile: ppfAnnualCap); rate notified each quarter.",
  "Illustration: Rs 50,000 already in this FY -> room = cap - 50,000.",
  "Safe, tax-free debt for the long term.")
t("ppf_rate_expiry", "PPF rate expiry", "planner", "learn-planner",
  "The PPF rate is fixed for one quarter at a time.",
  "A rate dated in an earlier quarter shows EXPIRED and is not used until you enter the newly notified rate with its date. Engine constant: {tax:ppf_rate} (with its effective date).",
  "Illustration: a rate for Oct-Dec 2026 expires after 31 Dec 2026.",
  "An old rate must never look current.")
t("nps", "NPS Tier I", "planner", "learn-planner",
  "National Pension System retirement account, locked until 60.",
  "Your planned amount this FY. Deductions depend on the regime (VERIFY under the new Act).",
  "Illustration: Rs 50,000 planned this year.",
  "Long-term retirement money, separate from trading.")
t("index_fund_core", "Core index fund", "planner", "learn-performance",
  "A low-cost fund that simply holds the index; the base of the plan.",
  "Core equity (at least 80% of equity) in Nifty 50 / broad index SIPs.",
  "Illustration: 70% of the equity remainder to the index SIP.",
  "Most active funds lag the index over 5-10 years (SPIVA India).")
t("flexi_cap", "Flexi-cap fund", "planner", "learn-planner",
  "An actively managed equity fund that can hold large, mid and small companies.",
  "Your flexi_pct share of the equity remainder.",
  "Illustration: 20% of the equity remainder.",
  "Adds diversification beyond the index.")
t("satellite", "Satellite (stock model)", "planner", "learn-planner",
  "The part of equity you choose to put in the stock model.",
  "Your own equity split sets the amount (D13 as reworded on 9 Dec 2026: you decide your real-money amounts). The planner's default cap is 20% of equity unless your profile sets another cap (allocation.satellite_cap_pct); anything above the cap goes to the index fund. The backtest verdict and the audit are a quality score on the Performance page, not a lock.",
  "Illustration: a 10% satellite on Rs 5,00,000 of equity is Rs 50,000.",
  "You decide; the evidence is shown so that you can judge it.")
t("backtest_pass", "Backtest verdict (a quality score)", "planner", "learn-performance",
  "Whether the stock model beat the benchmarks after costs and tax in a fair historical test, re-checked by an independent audit.",
  "Five pass criteria (spec section 4), the independent audit and the live rehearsal. D13 as reworded on 9 Dec 2026: the verdict is a quality score you read on the Performance page; it does not lock or unlock anything on this site.",
  "Illustration: a criterion such as 'CAGR at least Nifty 50 TRI + 2 points after tax' is shown as met or not met.",
  "It tells you how much to trust the model; the amount you invest stays your decision.")
t("short_term_need", "Known short-term need", "planner", "learn-planner",
  "Money you will need within a set number of months.",
  "allocation.short_term_need {amount, months}. Placed in FD or arbitrage, whichever is better after tax for that horizon.",
  "Illustration: Rs 2,00,000 needed in 9 months.",
  "Keeps planned spending out of the share market.")
t("rate_source", "Rate source and date", "planner", "learn-planner",
  "Where a rate came from and when.",
  "Each rate in your profile is {value, source, asof}. A rate without both is treated as missing; the bucket is not funded.",
  "Illustration: FD 7.0% - your bank's FD page - 2026-12-01.",
  "No number without a source and a date (principle 5).")
t("position_sizing", "Position sizing calculator", "planner", "learn-planner",
  "How many shares fit your cash, cap and risk limits.",
  "Shares = floor(min(free cash / entry, free cash x cap% / entry, free cash x risk% / (entry - exit))). Ported from v3.",
  "Illustration: Rs 1,00,000 free, entry 500, exit 410, cap 5%, risk 1% -> min(200, 10, 11) = 10 shares.",
  "Sizes a trade before you place it yourself.",
  formula="q = floor(min(F/E, F x c/E, F x r/(E - X)))")
t("xirr", "XIRR", "planner", "learn-planner",
  "Your yearly return when money went in and out on different dates.",
  "The rate that makes the present value of all dated cash flows zero (Excel XIRR). Ported from v3.",
  "Illustration: -1,00,000 on 1 Jan, +1,10,000 on 31 Dec -> about 10%.",
  "The right way to measure SIPs and irregular investing.",
  formula="sum(CF_i / (1 + r)^(days_i/365)) = 0")
t("indicator_analyser", "Indicator analyser", "planner", "learn-planner",
  "Upload a price CSV to see averages, RSI, MACD and ATR, in the browser.",
  "Needs Date, Open, High, Low, Close, Volume and 200+ rows. User-provided data is UNVERIFIED. Ported from v3.",
  "Illustration: 250 rows -> 50/200-day averages, RSI(14), ATR(14).",
  "A quick look at any series without sending it anywhere.")
t("sma", "Simple moving average", "planner", "learn-planner",
  "The plain average of the last n closes.",
  "SMA_n = sum of the last n closes / n.",
  "Illustration: closes 10, 11, 12 -> 3-day SMA 11.",
  "Smooths noise to show the trend.",
  formula="SMA = (c1 + ... + cn) / n")
t("rsi", "RSI (14)", "planner", "learn-planner",
  "A 0-100 gauge of recent up-moves versus down-moves.",
  "Wilder's relative strength index over 14 sessions.",
  "Illustration: RSI 75 = strong recent gains.",
  "Context only; not part of the rank model.",
  formula="RSI = 100 - 100 / (1 + avg gain / avg loss)")
t("macd", "MACD (12-26)", "planner", "learn-planner",
  "The gap between a fast and a slow moving average.",
  "EMA(12) - EMA(26) of closes.",
  "Illustration: positive MACD = short-term average above the long one.",
  "Context only.",
  formula="MACD = EMA12 - EMA26")
t("atr", "ATR (14)", "planner", "learn-planner",
  "Average daily price range, a measure of how much a stock moves.",
  "Wilder's average true range over 14 sessions.",
  "Illustration: ATR 12 on a 500 stock = about 2.4% a day.",
  "Helps judge a sensible stop distance.")

# ---------------- Experts & Market ----------------
t("experts_page", "Experts & Market", "experts", "learn-experts",
  "Today's newspaper views and how well each expert's past calls did.",
  "Market outlook, which papers were read, stock calls, sector views and the expert scorecard (D18-D19).",
  "Illustration: an analyst's BUY call in Mint, tracked from the next open.",
  "Experts are evidence, not orders; they earn weight only by results.")
t("stock_call", "Stock call", "experts", "learn-experts",
  "An expert's buy or sell suggestion printed in a paper.",
  "Action, entry, target, stop-loss, horizon, expert, firm, paper and page, with an own-words summary. Tracked in the scorecard from the next open; default expiry 30 trading days (D18).",
  "Illustration: BUY SMPL_GAMMA near 950, target 1,100, stop 880, 3 months (sample).",
  "Shown from day 1, but moves ranks only after it proves itself.")
t("call_action", "Call (BUY / SELL / HOLD)", "experts", "learn-experts",
  "What the expert suggested.",
  "BUY, SELL, HOLD, ACCUMULATE or REDUCE, as printed.",
  "Illustration: SELL on SMPL_TAU (sample).",
  "Recorded exactly, then judged by results.")
t("entry_price", "Entry price (call)", "experts", "learn-experts",
  "The price the expert suggests buying or selling at.",
  "As printed; the scorecard prices calls at the next open instead (D24).",
  "Illustration: entry 950.",
  "Next-open pricing keeps the scorecard honest.")
t("target_price", "Target price", "experts", "learn-experts",
  "Where the expert thinks the price will go.",
  "As printed in the paper.",
  "Illustration: target 1,100.",
  "Context only: the model has no fixed take-profit (D23).")
t("call_stop", "Stop-loss (call)", "experts", "learn-experts",
  "The exit price the expert suggests if wrong.",
  "As printed; not used by the model's own stop rules.",
  "Illustration: stop 880.",
  "Shows how much risk the expert is taking.")
t("horizon", "Horizon", "experts", "learn-experts",
  "How long the expert expects the call to take.",
  "As printed; the scorecard uses a default expiry of 30 trading days if none is given.",
  "Illustration: 3 months.",
  "Calls are judged over a fixed window.")
t("unresolved", "Unresolved company", "experts", "learn-experts",
  "The reader could not match the company name to an NSE symbol.",
  "resolved: false, symbol null; shown with the text as printed. Never guessed (AD14).",
  "Illustration: 'Fictional Widgets' - no NSE match.",
  "A wrong match would track the wrong stock.")
t("own_words", "Own-words summary", "experts", "learn-experts",
  "A short summary written by the reader, not copied from the paper.",
  "40 words or fewer, never more than 12 consecutive words of the source (AD7). PDFs are deleted after each run.",
  "Illustration: 'Analyst sees steady export growth; suggests buying near current levels.'",
  "Respects copyright: facts only, for personal use.")
t("scorecard", "Expert scorecard", "experts", "learn-experts",
  "A running record of how each expert's calls actually did.",
  "Per source: calls, resolved calls, hits, raw and shrunk hit rate, average excess return vs Nifty 500 after 0.22% costs, and whether the source earns rank weight (D18).",
  "Illustration: 34 resolved, shrunk hit rate 57%, excess +0.9% -> eligible.",
  "Rewards experts who are right, not loud.")
t("resolved_calls", "Resolved calls", "experts", "learn-experts",
  "Calls whose window has ended, so the result is known.",
  "Counted when the target, stop or expiry is reached.",
  "Illustration: 12 of 15 calls resolved.",
  "At least 30 are needed before any weight.")
t("hit_rate", "Hit rate (raw)", "experts", "learn-experts",
  "Share of resolved calls that made money.",
  "hits / resolved x 100.",
  "Illustration: 9 hits of 12 = 75%.",
  "Small samples flatter; see the shrunk rate.",
  formula="raw = hits / resolved")
t("shrunk_hit_rate", "Shrunk hit rate (Beta(10,10))", "experts", "learn-experts",
  "Hit rate pulled toward 50% until there are enough calls to trust it.",
  "(hits + 10) / (resolved + 20). Must be above 50% for weight (D18).",
  "Illustration: 9 of 12 -> (9+10)/(12+20) = 59.4%.",
  "Stops a lucky streak from earning weight.",
  formula="shrunk = (hits + 10) / (resolved + 20)")
t("excess_return", "Average excess return", "experts", "learn-experts",
  "How much better the calls did than the Nifty 500 on average, after costs.",
  "Mean of (call return - Nifty 500 return) after 0.22% round-trip costs, priced from the next open.",
  "Illustration: +0.9% means calls beat the index by 0.9% on average.",
  "Must be positive for weight.")
t("eligible_weight", "Eligible for rank weight", "experts", "learn-experts",
  "Whether this source may nudge ranks.",
  "Yes only with 30+ resolved calls, positive excess return and shrunk hit rate above 50%. Even then it moves a rank by at most 5 places, only for stocks already ranked 1-60 (D18).",
  "Illustration: an eligible source's BUY moves rank 12 to rank 7 at most.",
  "Expert views help only when proven, and only a little.")
t("call_expiry", "Call expiry", "experts", "learn-experts",
  "How long a call stays live in the scorecard.",
  "30 trading days by default for stock calls; 60 for themes (D18-D19).",
  "Illustration: an untouched call is closed at the price on day 30.",
  "Every call gets a fair, fixed test.")
t("tracked_from", "Tracked from", "experts", "learn-experts",
  "The moment the scorecard starts measuring the call.",
  "The next open after publication (D24).",
  "Illustration: printed Monday morning -> tracked from Monday's 9:15 open.",
  "You could not have traded at yesterday's price.")
t("macro_item", "Macro item", "experts", "learn-experts",
  "Economy-wide news: rates, inflation, policy, flows.",
  "kind MACRO from the reader; context only.",
  "Illustration: policy meeting next week; no change expected.",
  "Explains the market's mood.")

# ---------------- Performance ----------------
t("performance_page", "Performance", "performance", "learn-performance",
  "How the model portfolio did versus a Nifty 50 index fund, after costs and tax.",
  "Paper ledger results vs an index fund over the same period (D25). The page says so plainly when the index fund is better.",
  "Illustration: model +1.2% vs index fund +2.6% after tax: the index fund is better.",
  "If the model cannot beat a cheap index fund, the index fund wins.")
t("paper_ledger", "Paper ledger", "performance", "learn-performance",
  "A record of every model trade on paper, never real money.",
  "The model portfolio's trades on the paper-ledger branch (ledger.jsonl). The evening run (on that day's close) records the buys, sells and trims; the morning run (~10:30 IST) records only red-flag exits; the Saturday job records none (Sir, 9 Dec 2026). Append-only and hash-chained: each line carries a fingerprint of the line before it, so an edited or deleted line is detected (LEDGER_INVALID: no actions, no new buys). Each order is filled at the next open after it was recorded (D24; never back-dated, S9) with costs from engine/config/costs_tax.json; results are shown in % of a notional starting value, never Sir's money.",
  "Illustration: Friday's evening run records BUY SMPL_GAMMA; the line for Monday records the fill at Monday's open, 5% weight, costs included.",
  "An honest live track record before any real money (D13), and the source of the model's SELL, TRIM and WATCH cards.")
t("model_portfolio", "Model portfolio", "performance", "learn-performance",
  "The 20-stock portfolio the rules would hold.",
  "Built from the paper ledger; equal weight 5%, sector cap 25%.",
  "Illustration: 20 positions at 5% each at cost.",
  "What the rules would have done.")
t("index_fund_benchmark", "Nifty 50 index fund (benchmark)", "performance", "learn-performance",
  "The simple alternative: buy the whole Nifty 50 cheaply and hold.",
  "Compared after its own costs and tax (D25).",
  "Illustration: the fund grows from 100 to 102.6.",
  "The bar the model must clear.")
t("nifty50_tri", "Nifty 50 TRI", "performance", "learn-performance",
  "The Nifty 50 with dividends reinvested.",
  "Total Returns Index from NSE Indices; the main backtest benchmark (D25). The NSE MCP endpoint does not serve it, so the Performance page stays 'not available' until the engine reads the official Nifty 50 TRI file.",
  "Illustration: TRI beats the price index by roughly the dividend yield each year.",
  "A fair benchmark includes dividends.")
t("pre_tax_return", "Return before tax", "performance", "learn-performance",
  "Growth after trading costs but before capital-gains tax.",
  "From the paper ledger or the index fund series.",
  "Illustration: +1.8% before tax.",
  "Shows the effect of tax separately.")
t("post_tax_return", "Return after costs and tax", "performance", "learn-performance",
  "What you would really keep.",
  "Return after every trading cost and the capital-gains tax the trades would trigger.",
  "Illustration: +1.2% after tax.",
  "The number that decides model vs index fund.")
t("max_drawdown", "Maximum drawdown", "performance", "learn-performance",
  "The biggest fall from a peak to a later low.",
  "(trough / peak - 1) x 100 over the period.",
  "Illustration: from 110 down to 101 = -8.2%.",
  "Shows how painful the ride was.",
  formula="drawdown = (trough / prior peak - 1) x 100")
t("verdict", "Verdict", "performance", "learn-performance",
  "Which did better after costs and tax: the model or the index fund.",
  "MODEL_BETTER or INDEX_BETTER from the post-tax returns; 'too early' when the period is under 12 months.",
  "Illustration: INDEX_BETTER - the site says the index fund was better.",
  "Honest status: no hiding a losing model.")
t("too_early", "Too early to judge", "performance", "learn-performance",
  "The record is too short to mean much.",
  "Shown when the period is under 12 months; momentum has losing years, so even 12-24 months is limited evidence.",
  "Illustration: three months of results.",
  "Avoids drawing conclusions from noise.")
t("costs_paid", "Costs paid", "performance", "learn-performance",
  "Trading charges as a % of the portfolio over the period.",
  "Sum of all buy and sell costs / starting value.",
  "Illustration: 0.41% for 26 trades.",
  "Turnover has a real price.")
t("tax_paid", "Tax paid", "performance", "learn-performance",
  "Capital-gains tax the trades would trigger, as a % of the portfolio.",
  "From the FY tax ledger (STCG/LTCG with set-off).",
  "Illustration: 0.19%.",
  "Frequent selling makes short-term gains.")
t("trades_count", "Trades", "performance", "learn-performance",
  "Number of buys and sells in the period.",
  "Count from the paper ledger.",
  "Illustration: 26 trades in 3 months.",
  "More trades = more costs and tax.")
t("growth_of_100", "Growth of 100", "performance", "learn-performance",
  "Both portfolios start at 100 so you can compare them on one chart.",
  "Each series is rebased to 100 on the start date.",
  "Illustration: 100 -> 101.2 for the model, 100 -> 102.6 for the fund.",
  "An easy picture of who is ahead.")

# ---------------- Learn / privacy ----------------
t("learn_page", "Learn", "learn", "learn-today",
  "Short plain-English lessons on how this site works.",
  "Modules on the Today page, ranks, sell rules, tax, triage, the daily goal, the planner, experts, performance, data and privacy.",
  "Illustration: read 'Sell rules' before acting on a SELL card.",
  "Understanding the rules makes them easier to follow.")
t("glossary", "Glossary", "learn", "learn-today",
  "Every term on the site, defined in one place.",
  "website/data/glossary.json drives every 'i' button.",
  "Illustration: press i next to any number.",
  "No term without an explanation.")
t("privacy", "Privacy", "learn", "learn-privacy",
  "Your holdings and profile never leave this browser tab.",
  "Files are read with FileReader; no upload, no storage, no cookies. The only network request is this site's own data files. A strict Content-Security-Policy blocks everything else.",
  "Illustration: close the tab and the holdings are gone.",
  "Private data never reaches a server (AD3).")
t("csp", "Content-Security-Policy", "learn", "learn-privacy",
  "A browser rule that blocks the page from loading or sending anything to other websites.",
  "default-src 'none'; scripts, styles and data only from this site; no fonts, frames or forms.",
  "Illustration: even if a bug tried to send data elsewhere, the browser would refuse.",
  "Belt and braces for privacy.")
t("help_i", "The 'i' button", "learn", "learn-today",
  "Press it next to any number, header, badge or option to see what it means.",
  "Opens a small panel with a plain-English definition, formula, an illustration and why it matters. Esc closes it.",
  "Illustration: press i next to 'Rank'.",
  "Help exactly where you need it.")
t("command_palette", "Command palette (Ctrl/Cmd + K)", "learn", "learn-today",
  "A quick way to jump to any page or term by typing.",
  "Press Ctrl+K (Cmd+K on Mac), type, press Enter.",
  "Illustration: Ctrl+K, 'tax', Enter.",
  "Fast navigation without menus.")
t("not_advice", "Not investment advice", "learn", "learn-privacy",
  "Everything here is research to help you decide; it is not advice.",
  "Research output only. NSE data is for information and learning. Confirm tax decisions with a CA.",
  "Illustration: a SELL card is a label, not an instruction.",
  "You make and place every decision yourself.")


# ---------------- Step 3C: engine 2.1 codes, quality lists, call types ----------------
# Reason and flag codes in latest.json 2.1 watchlist rows (contract x-known-codes / x-known-patterns).
def code(key, code_text, plain, definition, example, why, learn="learn-ranks", cat="rankings"):
    t(key, code_text, cat, learn, plain, definition, example, why)

code("code_quality_lists_stale", "QUALITY_LISTS_STALE",
     "The saved copy of NSE Indices' quality lists is too old, so no stock gets a quality score today.",
     "The quality half needs a current snapshot of the quality-index member lists from niftyindices.com (engine/config/quality_lists.json). An old snapshot gives every stock INSUFFICIENT_DATA and blocks new buys; nothing is guessed.",
     "Illustration: the list files were last saved months ago -> every row shows QUALITY_LISTS_STALE and the Today page has no BUY.",
     "Index members change at each review; an old list could rank on stale facts.")
code("code_quality_lists_missing", "QUALITY_LISTS_MISSING",
     "The quality-list snapshot could not be read, so there is no quality score.",
     "No usable snapshot of the NSE Indices quality lists (missing file, or files that do not match their manifest). Every stock is INSUFFICIENT_DATA and new buys stop until it is fixed.",
     "Illustration: the download job failed and left no list files -> QUALITY_LISTS_MISSING on every row.",
     "Half of the model is missing; ranking on momentum alone would be a different model.")
code("code_sector_model_missing", "SECTOR_MODEL_MISSING",
     "Older fundamentals path only: no quality model for this kind of company.",
     "Used when the legacy fundamentals model is switched to leave lenders out (financials_model false). Not used with quality lists.",
     "Illustration: a bank under a non-bank quality formula -> not ranked.",
     "A bank's debt is its raw material, so non-bank ratios would mislead.")
code("code_peer_group_too_small", "PEER_GROUP_TOO_SMALL",
     "Older fundamentals path only: too few similar companies to compare quality fairly.",
     "Fewer than model.min_peer_group eligible members in the stock's peer group -> its quality z-score would be noise, so it is not ranked.",
     "Illustration: only 3 lenders have data -> none of them is ranked.",
     "A comparison with two neighbours says little.")
code("code_below_own_ema200", "BELOW_OWN_EMA200",
     "The stock is in the buy zone but trades below its own 200-day average, so no new buy.",
     "A BUY needs the close above the stock's own 200-day EMA; otherwise the label becomes HOLD with this reason.",
     "Illustration: rank 12 but the price fell under its 200-day line last week -> HOLD.",
     "Avoids buying a stock whose own trend has turned down.")
code("code_news_veto_review_required", "NEWS_VETO_REVIEW_REQUIRED",
     "A red-flag event was reported, so a would-be BUY is held back for review.",
     "A stock in the buy zone with an adverse event (flag ADVERSE_EVENT:<type>) becomes HOLD. A SUSPECTED flag blocks buys only; a CONFIRMED one is also a sell for holders (D20).",
     "Illustration: rank 9, but one paper reports a promoter pledge rise -> HOLD, no new buy.",
     "Bad news first gets checked; money waits.")
code("code_regime_no_new_buys", "REGIME_NO_NEW_BUYS",
     "NIFTY 50 is below its 200-day average, so the model makes no new buys.",
     "Regime RISK_OFF: every would-be BUY becomes HOLD. Holdings are not force-sold for this reason.",
     "Illustration: NIFTY 50 closes under its 200-day EMA -> every top-20 stock shows HOLD with this reason.",
     "Momentum buying in a falling market has hurt the most.")
code("code_regime_unknown_no_new_buys", "REGIME_UNKNOWN_NO_NEW_BUYS",
     "The market regime could not be worked out today, so no new buys.",
     "The NIFTY 50 history was missing or too short for the 200-day EMA. Treated like RISK_OFF for new money.",
     "Illustration: the index file did not update -> regime UNKNOWN -> no BUY.",
     "Unknown is never treated as safe.")
code("code_universe_too_small", "UNIVERSE_TOO_SMALL",
     "Too few stocks could be ranked today for the ranks to mean much, so no new buys.",
     "Below model.min_universe_for_buy ranked names, BUY is turned into HOLD.",
     "Illustration: a data fault leaves only 60 ranked stocks -> top 20 of 60 is not the model -> no BUY.",
     "A top-20 rank is only meaningful in a full universe.")
code("code_demerger_unadjusted_review", "DEMERGER_UNADJUSTED_REVIEW",
     "A demerger in the last year is not adjusted in the price history, so the stock is not ranked or bought until the price series is corrected.",
     "NSE gives no automatic adjustment factor for a demerger, so the price drop on the ex-date may look like a fall. While the ex-date is inside the 253-session lookback the stock is INSUFFICIENT_DATA with this reason (missing: demerger_price_factor) and leaves the percentile pool; a held stock gets WATCH DATA 'rank exit not checked' instead of a rank-exit SELL, and a tracked algo signal across the ex-date closes as DEMERGER_UNADJUSTED, not STOPPED. As a flag it carries the ex-date (DEMERGER_UNADJUSTED_REVIEW <date>) and stays on the row a few sessions longer, while the ex-date is inside the 260-session price history (G159), so the trailing stop on the website never reads the false fall. The cure (G044, B2-3) is a reviewed DEMERGER_PRICE_FACTOR row: the store then adjusts the series and the flag becomes DEMERGER_ADJUSTED.",
     "Illustration: a company spun off a unit on 8 Oct; its price fell 30% that day for that reason only -> momentum is distorted -> review first.",
     "A fake price fall would give wrong momentum and stop-loss signals.")
code("code_ca_residual_review", "CA_RESIDUAL_REVIEW",
     "A corporate action in the last year left a large unexplained price jump, so the stock is not ranked or bought until a person has checked it.",
     "G034 (B2-3): the price store flags a corporate-action ex-date whose close-to-close move is still more than 12% after the applied split/bonus factor (CA_RESIDUAL_ABOVE_12PCT, 6C-S6). While that date is inside the 253-session lookback the stock is INSUFFICIENT_DATA with this reason (missing: reviewed_corporate_action_row): it leaves the percentile pool and gets no BUY; the DATA pill is FAIL; a held stock gets WATCH DATA and its stop-loss and trim are not compared across the date. A reviewed row in engine/config/corporate_action_overrides.json clears it in the store. As a flag it carries the date (CA_RESIDUAL_REVIEW <date>).",
     "Illustration: a scheme of arrangement on 2 Nov moved the price 30% with no split factor -> not ranked until the event is reviewed.",
     "A price jump nobody has explained may be a data error; trusting it could give a false rank or stop-loss.")
code("code_unadjusted_cash_event", "UNADJUSTED_CASH_EVENT",
     "A dividend or rights issue whose amount NSE's text does not give lowered the price on its ex-date, so for a few weeks the stop-loss and trim are not checked across that date.",
     "G140 / G158 (AR-E17): only splits and bonuses are adjusted in the price series; a dividend or rights amount read from NSE's corporate-action text is adjusted automatically (CASH_EVENT_FACTOR). When the text gives no amount (for example a REIT 'Per Unit' distribution, or a rights issue priced only as a premium) the date is flagged UNADJUSTED_CASH_EVENT <date> DIVIDEND|RIGHTS for model.json cash_event_unread_watch_sessions sessions: the stock is still ranked (momentum is price-only, as in NSE's own indices), but a held stock gets WATCH DATA - the stop-loss, the peak since entry and the trim are not compared across the date. After that span the rules compare on the unadjusted series again.",
     "Illustration: 'Interim Dividend' with no rupee amount on 14 Aug -> WATCH for 20 sessions -> then the stop-loss is checked again.",
     "Without the amount the price drop cannot be split into payout and loss; a short pause avoids a false SELL without switching the stop-loss off for good.")
code("code_cash_event_factor", "CASH_EVENT_FACTOR",
     "A dividend or rights issue with a known amount: the stop-loss and the highest close since your buy are adjusted for it, so the payout is not counted as a fall.",
     "G158 (AR-E17, D83: adjust, don't gate): a DIVIDEND or RIGHTS ex-date whose amount NSE's corporate-action text gives is published as CASH_EVENT_FACTOR <date> DIVIDEND|RIGHTS <factor> for every such date the price store knows (no time limit, so a lot bought years ago is adjusted too). The factor is 1 - amount / previous close for a dividend, and theoretical ex-rights price / previous close for a rights issue with an exact issue price. The engine and the browser multiply the entry price (for a lot bought before the date) and every close before the date by it, so the stop-loss from entry and the 20%-from-high trailing stop stay on. Momentum stays price-only (NSE's index method).",
     "Illustration: a Rs 2.50 dividend on a Rs 100 share -> factor 0.975 -> the entry 100 counts as 97.50 for the stop-loss.",
     "A payout is money you received, not a loss; adjusting for it keeps the stop-loss working instead of switching it off.")
code("code_demerger_adjusted", "DEMERGER_ADJUSTED",
     "The demerger is now corrected in the price history, so the stock is ranked again; only your own cost basis for a lot bought before it still needs a check.",
     "G044 / G134 (B2-3): a reviewed DEMERGER_PRICE_FACTOR row (ex-date open / previous close, from NSE's bhavcopy, re-checked by the store within 0.5%) scales every price before the ex-date (never the volume), so the series has no false fall and the stock is ranked normally. The engine keeps this flag (DEMERGER_ADJUSTED <date>) on the row for every such date on or before the data date (G159: no time limit), so the check below never lapses. Your broker's average cost for a lot bought before the ex-date is not on the same basis as the adjusted price, so the site keeps the stop-loss and trim off for that lot (WATCH 'check cost basis') until your holdings.csv row says cost_basis_checked=yes. The rank exit and a CONFIRMED red flag still apply.",
     "Illustration: you bought at 660 before a demerger that took 40% off the price -> the adjusted history shows about 400 -> your broker may still show 660 -> check the split, then mark the lot checked.",
     "Comparing a pre-demerger cost with an adjusted price would give a false stop-loss.")
code("code_universe_removed_pending_review", "UNIVERSE_REMOVED_PENDING_REVIEW",
     "NSE's newest Nifty 500 list no longer has this stock; no new buy until the reviewed universe file is updated.",
     "G141 (B2-3): the market-data job compares tonight's niftyindices Nifty 500 list with the committed universe file (universe_status). While the status is 'changed', a stock in its removed list gets no new BUY (WATCH 'left the Nifty 500 - review') until the reviewed config change is merged. A held stock keeps its normal sell rules; an added stock waits for the same change.",
     "Illustration: NSE drops a stock from the Nifty 500 in its semi-annual review -> its BUY is held back until the universe file is updated.",
     "The model's universe is the Nifty 500; a stock that has left it should not be bought on yesterday's list.")
code("code_stale_data_no_new_buys", "STALE_DATA_NO_NEW_BUYS",
     "The prices are not from the expected session, so the engine turned this BUY into HOLD.",
     "freshness.is_stale was true (for example the store's last session is older than the expected one). Holdings keep their sell rules; only new buys stop (D26).",
     "Illustration: Monday's run still has Friday's closes -> no new buys.",
     "A buy on old prices could chase a move that already reversed.", learn="learn-today", cat="today")
code("code_paused_no_new_buys", "PAUSED_NO_NEW_BUYS",
     "The kill switch is on, so the engine turned this BUY into HOLD.",
     "model.json paused = true (D26): no new buys; sells and trims are shown as WATCH blocked by PAUSED.",
     "Illustration: Sir pauses the model during a review -> every BUY shows this reason.",
     "One switch stops the model safely.", learn="learn-today", cat="today")
code("code_red_flag_check_incomplete", "RED_FLAG_CHECK_INCOMPLETE",
     "The red-flag check could not run today, so no new buys.",
     "Every official red-flag source (SEBI, RBI, IBBI) failed AND no newspaper was read today, so the engine cannot rule out bad news. New buys stop; holdings keep their sell rules.",
     "Illustration: the SEBI, RBI and IBBI feeds are unreachable and no paper was uploaded -> no BUY today.",
     "Buying blind to fresh bad news is the risk the red-flag rules exist for.", learn="learn-today", cat="today")
code("code_ledger_invalid", "LEDGER_INVALID",
     "The paper ledger failed its integrity check, so the model shows no actions and no new buys.",
     "ledger.jsonl is hash-chained; an edited, deleted or broken line breaks the chain. Until it is repaired the model portfolio is unknown.",
     "Illustration: a line was changed by hand -> the chain check fails -> LEDGER_INVALID.",
     "Actions on a wrong portfolio would be wrong actions.", learn="learn-performance", cat="performance")
code("code_liquidity_bottom_10pct", "LIQUIDITY_BOTTOM_10PCT",
     "One of the least-traded 10% of Nifty 500 stocks, so the model does not rank or buy it.",
     "D12: Nifty 500 minus the bottom 10% by 6-month average traded value (raw prices x volume). The row stays in the list with no rank and AVOID, so a holder still sees it and gets the rank-exit alert (a missing rank counts as worse than 40).",
     "Illustration: liquidity rank 455 of 500 -> dropped from ranking, shown as AVOID.",
     "Thinly traded stocks cost more to buy and sell, and their prices jump more.")
code("code_liquidity_data_missing", "LIQUIDITY_DATA_MISSING",
     "Not enough trading data to run the liquidity screen, so the stock is not ranked.",
     "The 6-month traded value could not be computed (missing bars). INSUFFICIENT_DATA; nothing is guessed.",
     "Illustration: a stock listed 3 months ago has no 6-month average -> not ranked.",
     "The screen cannot pass a stock it cannot measure.")
code("code_price_source_failed", "PRICE_SOURCE_FAILED",
     "The price history for this stock could not be read.",
     "The market-data store had no usable series for the symbol. INSUFFICIENT_DATA until the next good update.",
     "Illustration: the symbol's file is missing in the store -> no rank today.",
     "No price, no momentum, no stop-loss check.")
code("code_corporate_actions_unverified", "CORPORATE_ACTIONS_UNVERIFIED",
     "Splits and bonuses for this stock could not be checked, so its prices may not be comparable.",
     "The corporate-action check for the lookback window did not complete, so the adjusted series is not trusted. INSUFFICIENT_DATA.",
     "Illustration: a 1:1 bonus not applied would look like a 50% fall -> not ranked until checked.",
     "A split or bonus that is not adjusted fakes a crash.")
code("code_stale_prices", "STALE_PRICES",
     "This stock's latest close is older than the data date.",
     "Its last bar is before the session everyone else has (suspended, or an update gap). INSUFFICIENT_DATA.",
     "Illustration: trading in the stock was suspended last week -> no current price -> not ranked.",
     "An old price would rank the stock on a past picture.")
code("code_price_gaps_in_lookback", "PRICE_GAPS_IN_LOOKBACK",
     "Too many trading days without a price in the last year, so the stock is not ranked.",
     "More sessions without a bar in the last 253 than model.json max_price_gap_sessions_12m allows -> INSUFFICIENT_DATA. The flag PRICE_GAPS_n_OF_m gives the count.",
     "Illustration: 12 missing days of 253 -> not ranked.",
     "Gaps distort returns and volatility.")
code("code_lender_type_unresolved", "LENDER_TYPE_UNRESOLVED",
     "A financial company whose lender type (bank, NBFC, ...) is not known yet, so it is not ranked.",
     "The industry map could not say what kind of lender it is from an official list. INSUFFICIENT_DATA until resolved; never guessed.",
     "Illustration: a newly listed finance company not yet in the regulator lists -> not ranked.",
     "Different lender types follow different rules.")
code("code_news_unavailable", "NEWS_UNAVAILABLE",
     "Flag: the red-flag feed was not available when this stock was scored.",
     "No official source and no newspaper was read, so the news veto could not be checked for this stock.",
     "Illustration: every feed failed today -> each scored row carries NEWS_UNAVAILABLE.",
     "Tells you the absence of a red flag is not evidence of no bad news.")
code("code_fundamentals_stale", "FUNDAMENTALS_STALE",
     "Flag: the fundamentals file for this stock is older than allowed.",
     "Information from the optional fundamentals file; the quality-lists model does not use it for the rank.",
     "Illustration: last quarter's numbers not yet updated -> flag only.",
     "Shows which side data is old.")
code("code_adverse_event", "ADVERSE_EVENT:<type>",
     "Flag: a red-flag event of this type is on record for the stock.",
     "From the red-flag list (D20): official sources and newspapers within the 30-day lookback. The type is one of the engine's adverse event types (for example auditor_resignation). See the Red flags list for the level (SUSPECTED or CONFIRMED) and the evidence.",
     "Illustration: ADVERSE_EVENT:pledge_increase -> one paper reported a rise in promoter pledge.",
     "Explains why a would-be BUY is held back or a holding shows a sell alert.")
code("code_price_gaps_n_of_m", "PRICE_GAPS_n_OF_m",
     "Flag: n of the last m trading days have no price for this stock.",
     "Counted over the 253-session lookback. Above the allowed number the reason PRICE_GAPS_IN_LOOKBACK also appears.",
     "Illustration: PRICE_GAPS_12_OF_253 -> 12 missing days in a year.",
     "Shows how patchy the history is.")
code("code_source_series_collision", "SOURCE_SERIES_COLLISION",
     "Flag: on some days NSE's data had no normal-series (EQ) price, only another series.",
     "The market-data store records sessions where the series could not be resolved; prices on those days are treated with care.",
     "Illustration: a stock moved to the trade-for-trade series for a week -> flagged.",
     "A different series can carry a different price and volume.")
code("code_liquidity_rank", "LIQUIDITY_RANK_n",
     "Flag: the stock's place by 6-month average traded value (1 = most traded).",
     "Shown on rows dropped by the liquidity screen, so you can see how far below the cut-off they are.",
     "Illustration: LIQUIDITY_RANK_455 -> 455th of about 500 by traded value.",
     "Tells you how illiquid a dropped stock is.")
code("code_scorecard_tilt", "SCORECARD_TILT_+n / -n",
     "Flag: a qualified expert's call moved this stock's rank by n places.",
     "D18: only a source with 30+ resolved calls, positive average excess return after 0.22% costs and a shrunk hit rate above 50% may move a stock ranked 1-60, by at most 5 places.",
     "Illustration: SCORECARD_TILT_+5 -> rank 16 becomes 11 because an eligible analyst recommends it.",
     "Shows when the rank is not the model's alone.", learn="learn-experts", cat="experts")

t("rule_data", "DATA (rule)", "today", "learn-sells",
  "A WATCH card that reports a data gap, not a market signal.",
  "The model portfolio holds the stock but there was no close for it on the data date, so its stop-loss (D22b) and trim (D22d) checks were skipped today. They run again with the next good close.",
  "Illustration: trading in a held stock was halted yesterday -> WATCH, rule DATA, 'stop-loss and trim not checked today'.",
  "A missing price must never look like 'all fine'.")
t("quality_score", "Quality score (NSE quality lists)", "rankings", "learn-ranks",
  "How many of NSE Indices' quality indices the stock belongs to, out of those it could belong to.",
  "Membership of NSE Indices' quality indices, built by NSE from ROE, debt-equity and earnings stability (for example Nifty 500 Quality 50). Score = lists it is in / lists its size band allows, 0 to 1. Shown as 'x of y lists'. Free and official (niftyindices.com), so no paid data (Sir, 8 Dec 2026).",
  "Illustration: in 1 of 2 lists it could be in -> quality score 0.5.",
  "Half of the rank. NSE's own quality screen keeps weak businesses out even when prices rise.",
  formula="quality_score = members / applicable lists")
t("quality_lists", "Quality lists", "rankings", "learn-ranks",
  "NSE's own lists of high-quality companies, used as the quality half of the model.",
  "Membership of NSE Indices' quality indices, built by NSE from ROE, debt-equity and earnings stability. The engine saves the member lists from niftyindices.com with their date; a stale or missing copy stops new buys (QUALITY_LISTS_STALE / QUALITY_LISTS_MISSING).",
  "Illustration: Nifty 500 Quality 50 and Nifty Midcap150 Quality 50 are two such lists.",
  "An official, free quality signal that treats every sector the same way.")
t("percentile_rank", "Percentile rank", "rankings", "learn-ranks",
  "Where a stock stands among all ranked stocks, from 0 (lowest) to 1 (highest).",
  "Sort the universe by one measure; the lowest gets 0, the highest 1, the rest in between; stocks with equal values share the average place.",
  "Illustration: 0.90 means better than about 90% of the ranked stocks on that measure.",
  "Puts quality and momentum on the same 0-1 scale, so neither swamps the other.",
  formula="pct = (place - 1) / (count - 1), ties averaged")
t("quality_pct", "Quality percentile", "rankings", "learn-ranks",
  "The stock's quality score as a percentile rank across the ranked universe (0 to 1).",
  "components.quality_pct. Many stocks share a quality score (for example all non-members have 0), so they share one percentile.",
  "Illustration: quality score 1.0 (in every list it could be in) -> quality percentile near 1.",
  "Half of the composite in the percentile method.")
t("momentum_pct", "Momentum percentile", "rankings", "learn-ranks",
  "The stock's volatility-adjusted momentum as a percentile rank across the ranked universe (0 to 1).",
  "components.momentum_pct, from the same momentum composite as the momentum z-score.",
  "Illustration: momentum percentile 0.95 -> stronger, steadier rise than 95% of the ranked stocks.",
  "The other half of the composite.")
t("rank_method", "Rank method", "rankings", "learn-ranks",
  "How the quality half and the momentum half are combined into one rank.",
  "model.rank_method. percentile (current, lead decision 8 Dec 2026): each half becomes a percentile rank and composite = 0.5 x quality_pct + 0.5 x momentum_pct. zscore: the older z-score blend, kept so the Step 4 backtest can compare both. Z-scoring the near yes/no quality score let list membership swamp momentum, so percentile ranks are used.",
  "Illustration: a list member with weak momentum can now rank below a non-member with very strong momentum.",
  "Decides whether momentum really counts for half.")
t("call_as_written", "Call as written", "experts", "learn-experts",
  "The paper's own word for the call when it is not one of the model's five call types.",
  "The site's calls are BUY, SELL, HOLD, ACCUMULATE and REDUCE. The reader maps ADD -> ACCUMULATE and BOOK_PROFIT -> REDUCE; AVOID and OTHER have no call (null) and are shown as written. The original word is kept in call_text.",
  "Illustration: the paper says 'Avoid' -> Call shows 'AVOID (as written)'; 'Add' shows 'ACCUMULATE (paper: ADD)'.",
  "You see exactly what the expert said, and how the scorecard counts it.")
t("avoid_new_buys_effect", "Avoid new buys; sell if you hold it", "today", "learn-sells",
  "What a CONFIRMED red flag means for a stock neither the model nor you hold.",
  "A CONFIRMED red flag is a sell at the next open for a holder (D22c). For a stock that the model portfolio does not hold (no SELL or TRIM card today) and that is not in your loaded holdings, the site shows 'Avoid new buys; if you hold it: sell at the next open (D22c)' instead of a bare SELL.",
  "Illustration: a regulator's interim order on a stock ranked 75 that nobody here holds -> avoid; if you do hold it elsewhere, it is a sell at the next open.",
  "A SELL label on a stock you do not own would be confusing.")
t("no_new_buys_reasons", "Why no new buys today", "today", "learn-today",
  "The engine's own list of reasons that block every new BUY today.",
  "freshness.no_new_buys_reasons: PAUSED (kill switch), STALE_DATA, STORE_INCOMPLETE (too few stocks have the day's price bar), REGIME_RISK_OFF / REGIME_UNKNOWN, RED_FLAG_CHECK_INCOMPLETE, QUALITY_LISTS_STALE / QUALITY_LISTS_MISSING, LEDGER_INVALID. Sell rules still apply.",
  "Illustration: RED_FLAG_CHECK_INCOMPLETE -> the red-flag sources and the papers were all unavailable this morning.",
  "One place to see why the BUY list is empty.")


# ---------------- W5 algo trading engine (manual execution) ----------------
t("algo_page", "Algo Lab - research only (not proven)", "algo", "learn-algo",
  "Signals from traditional algorithmic trading strategies, each with entry, stop-loss, target or trailing exit and a backtest record. Research only: none of them is a BUY candidate on Today's list.",
  "The algo engine (engine/algo/) runs each strategy of engine/config/algo.json on the daily NSE closes after the market_data job. Batch 6A (review C1 #4): algo signals left Today's list and are shown here only, renamed from 'Algo signals' (the address #/algo is unchanged). Strategies marked 'Passed screen (not proven)' passed the backtest screen; information-only ones are greyed. The one protective link stays: an exit signal of a strategy that passed its screen keeps a stock out of BUY on Today's list (decision 25), and a holding you marked with algo_strategy gets its algo exit (decision 26). The tool never places an order.",
  "Illustration: SMPL_ALPHA, 'Donchian 55-day breakout', BUY at next open, stop 912.40, risk per share 37.60 - research only.",
  "A screen that random entries also pass is not proof, so these signals stay out of the daily list.")
t("algo_strategy", "Algo strategy", "algo", "learn-algo",
  "A fixed set of trading rules: when to enter, where the stop-loss is, when to exit and how much to buy.",
  "Each strategy has an entry condition at the close, an entry price rule (next open), an initial stop (ATR-based or a swing low), an exit (target, trailing stop, time exit or signal reversal), position sizing (risk per trade as % of capital) and a maximum number of positions. Costs come from engine/config/costs_tax.json.",
  "Illustration: 'RSI(2) oversold in an uptrend': buy when RSI(2) < 10 above the 200-day average; sell when the close is above the 5-day average or after 10 sessions.",
  "Rules written down in advance remove guesswork and can be tested on the past.")
t("algo_status_active", "Passed screen (not proven)", "algo", "learn-algo",
  "The strategy passed the backtest screen after costs. That is not proof of an edge; its signals are research only.",
  "Decision 4 (batch 6A.3): the label of the internal status ACTIVE. Design choice 9 Dec 2026 (W5), on the next-open variant after costs: expectancy per trade above 0, profit factor at least 1.2, at least 60 trades, maximum drawdown no worse than 35%, and the last 12 months positive. An exit/avoid strategy passes when stocks did worse than the eligible universe in the 20 sessions after its signal, over at least 60 events and in the last 12 months. The audit found that random entries pass the same screen part of the time, so a pass is not proof.",
  "Illustration: 244 trades, profit factor 1.33, expectancy Rs 1,571 per trade, drawdown -19.9%, last 12 months +4.8% -> passed screen (not proven).",
  "A label must not claim more than its rule states.",
  formula="passed screen = expectancy > 0 AND profit factor >= 1.2 AND trades >= 60 AND max drawdown >= -35% AND last-12-months return > 0")
t("algo_status_info", "Information only", "algo", "learn-algo",
  "A strategy that did not pass the backtest screen: its signals are shown on a grey row, for context only.",
  "Any failed criterion makes a strategy information only (internal status INFORMATION_ONLY); the failed criteria are listed (for example PROFIT_FACTOR_BELOW_1.2 or LAST_12M_NOT_POSITIVE). The status is recomputed whenever engine/config/algo_stats.json is re-run.",
  "Illustration: profit factor 0.96 and a negative expectancy -> information only.",
  "A popular rule is not automatically a profitable one on NSE data.")
t("algo_actionable", "Actionable", "algo", "learn-algo",
  "This BUY signal comes from a strategy marked 'Passed screen (not proven)' and no hard rule blocks it today. Research only: it is not on Today's list.",
  "A BUY is actionable (for research) only when its strategy passed its screen (internal status ACTIVE), the NIFTY 50 regime is RISK_ON, there is no 'no new buys' reason, the model is not paused and the stock has no red flag (SUSPECTED or CONFIRMED). The validator refuses a file that breaks this.",
  "Illustration: a strategy that passed its screen, RISK_ON, no flag -> actionable (research); the same signal on a stock with a SUSPECTED red flag -> blocked.",
  "Algo evidence never pushes a stock past a hard rule.")
t("algo_blocked_by", "Blocked by", "algo", "learn-algo",
  "The hard rules that stop this signal from being actionable today.",
  "Codes: REGIME_RISK_OFF / REGIME_UNKNOWN (NIFTY 50 not above its 200-EMA), NO_NEW_BUYS (stale data, red-flag check incomplete and the other no-new-buy reasons), PAUSED (kill switch), RED_FLAG_SUSPECTED / RED_FLAG_CONFIRMED (D20), DEMERGER_UNADJUSTED_REVIEW (S12). The signal keeps its strategy status.",
  "Illustration: blocked_by RED_FLAG_SUSPECTED -> check the flag before deciding; no new buy.",
  "You see the signal and exactly why it is not a buy today.")
t("algo_no_new_buys", "NO_NEW_BUYS", "algo", "learn-algo",
  "Today's no-new-buy reasons also block every algo BUY.",
  "Set when freshness.no_new_buys is true in latest.json (stale data, regime not RISK_ON, red-flag check incomplete, quality lists stale or missing, ledger invalid, paused).",
  "Illustration: yesterday's close is missing -> STALE_DATA -> every algo BUY shows blocked_by NO_NEW_BUYS.",
  "The same safety brake as for the rank model.")
t("algo_entry_rule", "Entry rule", "algo", "learn-algo",
  "When and at what price the strategy enters: here always 'at next open' after the signal close.",
  "Signals use the close of the data date (D24). The backtest buys at the next session's open (default) and, as a second variant, at the next session's VWAP (traded value / volume). Because the list is published during market hours, check the live price before ordering; entry_price is empty when the rule is 'at next open'.",
  "Illustration: signal at the close of Monday -> the ticket says 'at next open' for Tuesday.",
  "No look-ahead: the signal only uses prices up to the close.")
t("algo_stop_loss", "Algo stop-loss", "algo", "learn-algo",
  "The price at which the strategy's trade is wrong and is closed: a stated level for a stop-loss order.",
  "Set at the signal close by the strategy: ATR-based (close - k x ATR(14), Wilder), a swing low (lowest low of the last few sessions), the signal day's low, or the close before a gap. In the backtest a close at or below the stop sells at the next open.",
  "Illustration: close 500, ATR(14) 12.5, rule 2 x ATR -> stop 475.",
  "Defines the risk before you buy, so the quantity can be sized.",
  formula="ATR stop = close - k x ATR(14)")
t("algo_target", "Target", "algo", "learn-algo",
  "A profit level where the strategy sells; only some strategies use one.",
  "A target is a multiple of the risk per share: target = close + r x (close - stop). Strategies without a target use a trailing stop, a signal reversal or a time exit.",
  "Illustration: close 200, stop 190, r = 2 -> target 220.",
  "Locks in a planned reward for pullback trades.",
  formula="target = close + r x (close - stop)")
t("algo_trailing_rule", "Trailing / exit rule", "algo", "learn-algo",
  "How the trade ends if neither stop nor target is hit: a trailing stop, a time limit or the opposite signal.",
  "Trailing stop = highest close since entry - k x ATR(14), never below the initial stop; time exit after N sessions; signal reversal (for example the 20-day average closing back below the 50-day). All are checked on the close and executed at the next open.",
  "Illustration: highest close 640, ATR 15, k = 3 -> trailing stop 595.",
  "Lets winners run while limiting give-back.",
  formula="trailing stop = max(initial stop, highest close - k x ATR(14))")
t("algo_risk_per_share", "Risk per share", "algo", "learn-algo",
  "How much you lose per share if the stop is hit: signal close minus stop.",
  "risk_per_share = reference close - stop_loss (rupees). It drives the quantity: a wide stop means fewer shares for the same rupee risk.",
  "Illustration: close 500, stop 475 -> risk 25 per share (5% of the close).",
  "Sizing by risk keeps every trade's possible loss about the same.",
  formula="risk per share = close - stop")
t("algo_quantity", "Suggested quantity (your browser)", "algo", "learn-algo",
  "Shares to buy so that hitting the stop loses about your chosen % of capital, capped by the maximum position weight.",
  "Worked out only in this browser tab from your private profile (algo.capital_inr): quantity = min(floor(capital x risk% / risk per share), floor(capital x max weight% / price)), whole shares rounded down. latest.json never contains a quantity. The price used for the cap is the signal close; the real fill is the live price.",
  "Illustration: capital 10,00,000, risk 1%, risk per share 20 -> 500 shares by risk; 10% cap at price 400 -> 250 shares; ticket 250.",
  "The same rule as the backtest, applied to your own capital without it ever leaving your device.",
  formula="quantity = min(floor(capital x risk% / 100 / risk per share), floor(capital x max weight% / 100 / price))")
t("algo_capital", "Algo capital (profile)", "algo", "learn-algo",
  "The rupee amount you assign to algo trades, from your user_profile.json (algo.capital_inr).",
  "Optional profile block: \"algo\": {\"capital_inr\": 500000, \"risk_per_trade_pct\": 1, \"max_position_weight_pct\": 10}. Without it the page says 'set your capital in Profile' and shows no quantity. Risk % and weight default to latest.json algo.sizing.",
  "Illustration: capital_inr 5,00,000 with the default 1% -> about Rs 5,000 at risk per trade.",
  "You decide your own amounts (D13); nothing is assumed.")
t("algo_win_rate", "Win rate", "algo", "learn-algo",
  "Share of closed backtest trades that made money after costs.",
  "Closed trades with net profit above 0 / all closed trades, after buy and sell costs from costs_tax.json.",
  "Illustration: 76 winners out of 244 trades -> 31.1%.",
  "Trend strategies often win less than half the time but win big; read it with the average win and loss.")
t("algo_profit_factor", "Profit factor", "algo", "learn-algo",
  "Rupees won on winning trades divided by rupees lost on losing trades, after costs.",
  "Sum of net profits of winners / sum of net losses of losers. Above 1 = the strategy made money overall; the screen needs 1.2 or more.",
  "Illustration: winners Rs 6,00,000, losers Rs 4,50,000 -> 1.33.",
  "One number for 'do the wins pay for the losses'.",
  formula="profit factor = gross net wins / gross net losses")
t("algo_expectancy", "Expectancy per trade", "algo", "learn-algo",
  "The average rupee result of one trade after costs on the Rs 10 lakh test account.",
  "Mean of every closed trade's net profit or loss (after costs, before tax), with positions sized at 1% risk on the notional account. Must be above 0 to pass the screen.",
  "Illustration: Rs 1,571 per trade on average.",
  "Positive expectancy is what makes a rule worth following.",
  formula="expectancy = total net profit / number of trades")
t("algo_avg_win_loss", "Average win / average loss", "algo", "learn-algo",
  "The average % gain of winning trades and the average % loss of losing trades, after costs.",
  "Per trade: net profit / money put in (incl. buy costs), averaged separately over winners and losers.",
  "Illustration: average win +17.9%, average loss -5.8%.",
  "Shows whether the strategy wins often or wins big.")
t("algo_cagr", "CAGR (strategy)", "algo", "learn-algo",
  "Yearly growth rate of the test account over the backtest window, before and after capital-gains tax.",
  "Compound annual growth of the account value (365.25-day years). Post-tax pays each financial year's STCG/LTCG from cash at the year end (costs_tax.fy_tax, rates from costs_tax.json). Idle cash earns nothing in these tests.",
  "Illustration: 10 lakh -> 15.1 lakh in 4 years -> about 10.9% a year.",
  "Comparable with an index fund's yearly return.")
t("algo_max_drawdown", "Max drawdown (strategy)", "algo", "learn-algo",
  "The worst fall of the test account from a peak to a later low.",
  "Lowest value / previous highest value - 1 on the post-tax account curve. The screen allows no worse than -35%.",
  "Illustration: peak 13.2 lakh, later low 10.7 lakh -> -18.9%.",
  "Tells you how painful the strategy can get.")
t("algo_last_12m", "Last 12 months", "algo", "learn-algo",
  "The account's return over the last 12 months of the backtest, after costs.",
  "Pre-tax account value at the end / value 12 months earlier - 1. Must be positive to pass the screen (a strategy that stopped working recently is shown only for information).",
  "Illustration: +4.8% over Dec 2025 - Dec 2026.",
  "An edge that faded recently should not drive new orders.")
t("algo_trades_per_year", "Trades per year", "algo", "learn-algo",
  "How many trades the strategy closed per year in the backtest.",
  "Closed trades / years in the window. More trades means more costs and more of your time.",
  "Illustration: 244 trades in 3.96 years -> about 62 a year.",
  "Helps you judge whether you can follow it by hand.")
t("algo_exposure", "Exposure", "algo", "learn-algo",
  "How much of the time, on average, the account money was invested.",
  "Average over the sessions of (value of open positions / account value), in %.",
  "Illustration: 60% -> on average 40% of the money sat in cash.",
  "Low exposure with good returns means money free for other uses.")
t("algo_vs_benchmark", "vs benchmark (NIFTY 50 TRI)", "algo", "learn-algo",
  "The strategy's return next to the NIFTY 50 Total Return Index over the same dates (excess = the difference).",
  "Main benchmark: NIFTY 50 TRI (dividends reinvested) from niftyindices.com, engine/config/benchmarks/ (W3.3), on store sessions only. The stats also keep the Nifty 500 price index from the market-data store (from 2024-10-07, dividends not included). Without the TRI file the Nifty 500 price index is used and labelled.",
  "Illustration: strategy +42.7%, NIFTY 50 TRI +49.6% over 2022-12-22 to 2026-12-08 -> excess -6.9 points.",
  "A strategy should beat simply holding an index fund.")
t("algo_fill_vwap", "Next-open vs VWAP fill", "algo", "learn-algo",
  "Two ways the backtest buys and sells: at the next day's open, or at the next day's average traded price.",
  "Next open = the default (D24). VWAP = traded value / volume of the next session from the raw store (Sir, 9 Dec 2026), modelling orders placed during the day from the ~10:40 list. The screen uses the next-open variant.",
  "Illustration: profit factor 1.33 at the open, 1.38 at VWAP.",
  "Shows how sensitive the edge is to when in the day you buy.",
  formula="VWAP = traded value / traded volume")
t("algo_open_signals", "Open signals", "algo", "learn-algo",
  "Earlier actionable BUY signals still being tracked until they exit.",
  "The evening run tracks each actionable BUY of a strategy that passed its screen in branch paper-ledger algo/open_signals.json from the next open after the signal: VALID until the close hits the stop (STOPPED), the target (TARGET_HIT), the strategy's exit signal (EXITED) or its time limit (EXPIRED). Never your holdings.",
  "Illustration: a signal from 2 Dec is VALID on 8 Dec with trailing stop 595; it becomes STOPPED when a close is at or below 595.",
  "If you followed a signal, you see when the strategy would get out.")
t("algo_state", "Signal state", "algo", "learn-algo",
  "VALID, STOPPED, TARGET_HIT, EXITED, EXPIRED or DEMERGER_UNADJUSTED.",
  "VALID: still open. STOPPED: a close at or below the stop or trailing stop. TARGET_HIT: a close at or above the target. EXITED: the strategy's reversal signal. EXPIRED: the time exit. DEMERGER_UNADJUSTED: tracking stopped on an unadjusted demerger ex-date, because the price fall there is not a loss - not a stop and never a sale (G125). Each state is checked on the close; the exit would be at the next open.",
  "Illustration: EXPIRED after 20 sessions for 'Volume surge on an up day'.",
  "Tells you what the strategy would do now with a trade you took.")
t("algo_side_exit", "EXIT signal", "algo", "learn-algo",
  "An exit / avoid signal: if you hold the stock, the strategy would sell at the next open; do not buy it.",
  "From the exit/avoid strategies (52-week-low breakdown, trend break, gap down that holds). They never create a sale of the model portfolio by themselves; on My Portfolio they are a reason to review a holding.",
  "Illustration: close below a falling 200-EMA -> EXIT signal on SMPL_DELTA.",
  "Classic warning signs from algo trading, shown with how well they worked here.")
t("algo_stats_labels", "Backtest labels", "algo", "learn-algo",
  "Warnings about what the strategy backtest could not include.",
  "SURVIVORSHIP_BIASED until market-data past_members/ exists (W3.2: stocks that left the Nifty 500 are missing, so results look better than reality); BENCHMARK (price index until the TRI files arrive, W3.3); REGIME_GATE_NOT_APPLIED (the NIFTY 50 history in the store starts 2024-10-07); CASH_EARNS_NOTHING.",
  "Illustration: 'SURVIVORSHIP_BIASED' -> treat the CAGR as an upper estimate.",
  "Every number comes with its limits.")
for _k, _title, _plain, _defn, _ex, _f in [
    ("ma_cross_20_50", "MA crossover 20/50", "Buy when the 20-day average crosses above the 50-day average.", "Entry: SMA20 crosses above SMA50 at the close. Stop: close - 2 x ATR(14). Exit: SMA20 closes below SMA50, or the stop. Trend following (Murphy 1999; Brock, Lakonishok & LeBaron 1992).", "Illustration: SMA20 232.40 vs SMA50 232.29 today, 231.9 vs 232.3 yesterday -> BUY.", "SMA20 > SMA50 today and SMA20 <= SMA50 yesterday"),
    ("ma_cross_50_200", "Golden cross 50/200", "Buy when the 50-day average crosses above the 200-day average.", "Entry: SMA50 crosses above SMA200. Stop: close - 3 x ATR(14). Exit: the death cross (SMA50 below SMA200), or the stop.", "Illustration: SMA50 1,020 crosses SMA200 1,018 -> BUY.", "SMA50 > SMA200 today and <= yesterday"),
    ("ema200_rising", "Price above a rising 200-EMA", "Buy when the price climbs back above a rising 200-day EMA.", "Entry: close crosses above the 200-EMA while the 200-EMA is higher than 20 sessions ago. Stop: close - 3 x ATR(14). Exit: close below the 200-EMA, or the stop.", "Illustration: close 410 vs EMA 405 (yesterday 399 vs 404); EMA 20 sessions ago 396 -> BUY.", None),
    ("rs_momentum", "Relative strength vs Nifty 500", "Buy stocks whose 3, 6 and 12-month returns all beat the Nifty 500.", "Checked on the first session of each month: 63-, 126- and 252-session returns all above the Nifty 500 price index (or, where the index history is too short, the median of the eligible universe, labelled). Strongest average excess first. Stop 3 x ATR; trailing stop highest close - 4 x ATR; exit when any of the three no longer beats the index at a monthly check (Jegadeesh & Titman 1993).", "Illustration: +12 / +20 / +35 points over the index -> BUY.", "excess_k = stock return_k - index return_k, k = 63, 126, 252 sessions"),
    ("breakout_52w", "52-week-high breakout", "Buy a close above the highest close of the past year on strong volume.", "Entry: close above the highest close of the previous 252 sessions and volume above its 50-day average. Stop 2 x ATR; trailing stop highest close - 3 x ATR (George & Hwang 2004).", "Illustration: close 1,250 vs 52-week high 1,238, volume 1.8 x average -> BUY.", None),
    ("donchian_55", "Donchian 55-day breakout (Turtle)", "Buy a close above the highest high of the last 55 days; sell below the 20-day low.", "Entry: close above the highest high of the previous 55 sessions with volume above its 50-day average. Stop 2N (2 x ATR(14)); exit: close below the lowest low of the previous 20 sessions (Turtle rules, Faith 2007).", "Illustration: 55-day high 880, close 892 -> BUY; later close 845 below the 20-day low 850 -> exit.", None),
    ("rsi2_pullback", "RSI(2) pullback (Connors)", "Buy a sharp 2-day dip in a stock that is above its 200-day average.", "Entry: close above SMA200 and RSI(2) below 10. Exit: close above SMA5, or 10 sessions; stop 3 x ATR (Connors & Alvarez 2008).", "Illustration: RSI(2) 6.3 with the close above SMA200 -> BUY.", "RSI = 100 - 100 / (1 + average gain / average loss), Wilder smoothing"),
    ("rsi14_oversold", "RSI(14) back above 30", "Buy when RSI(14) rises back through 30 in an uptrend.", "Entry: close above SMA200 and RSI(14) moves from below 30 to 30 or more. Exit: RSI(14) above 70, or 20 sessions; stop 2 x ATR (Wilder 1978).", "Illustration: RSI 27.8 -> 31.2 -> BUY.", None),
    ("bollinger_reentry", "Bollinger band re-entry", "Buy when the price closes back inside the lower Bollinger band in an uptrend.", "Entry: close above SMA200; yesterday's close below the lower band (SMA20 - 2 standard deviations), today's close above it. Exit: close at the middle band, or 15 sessions; stop: lowest low of the last 5 sessions (Bollinger 2001).", "Illustration: 96.8 below the band 97.2, then 98.1 above 97.4 -> BUY.", "bands = SMA20 +/- 2 x population standard deviation of 20 closes"),
    ("pullback_ema50", "Pullback to the 50-EMA", "Buy a dip to the 50-day EMA while the trend is up.", "Entry: EMA50 above EMA200 and close above EMA200; today's low touches the EMA50 and the close is above it; the close 5 sessions ago was above its EMA50. Stop: lowest low of 5 sessions; target 2 x risk; time exit 30 sessions.", "Illustration: low 498 touches EMA50 500, close 506 -> BUY, stop 495, target 528.", None),
    ("squeeze_breakout", "Bollinger squeeze breakout", "Buy when quiet trading (narrow bands) ends with a close above the upper band.", "Entry: yesterday's Bollinger BandWidth was the lowest of 126 sessions and today's close is above the upper band. Stop 2 x ATR; trailing stop highest close - 3 x ATR.", "Illustration: BandWidth 0.031 (6-month low), close 342 above the band 339 -> BUY.", "BandWidth = (upper - lower) / middle"),
    ("volume_surge", "Volume surge on an up day", "Buy when volume is 5 times its 20-day average on an up day.", "Entry: volume at least 5 x the average of the previous 20 sessions and the close above the previous close. Stop: that day's low; trailing stop highest close - 3 x ATR; time exit 20 sessions.", "Illustration: 6.2 x average volume, close up 3% -> BUY, stop at the day's low.", None),
    ("gap_up_hold", "Gap up that holds", "Buy after a 4%+ gap up that is not filled for 3 sessions.", "Entry: open at least 4% above the previous close, and every low of that day and the next 2 sessions above that previous close; signal at the third close. Stop: the pre-gap close (gap filled); trailing stop highest close - 3 x ATR; time exit 20 sessions (Bulkowski 2005).", "Illustration: close 100, next open 105, lows 104 / 103 / 101 -> BUY, stop 100.", None),
    ("sector_rotation", "Sector rotation", "Buy the leaders of sectors that are rising fast in the sector rankings.", "Weekly (first session of each week): sectors ranked by the median 63-session return of their eligible stocks; a sector now in the top 3 that improved at least 3 places vs 4 weeks ago -> its 2 strongest stocks above their 50-day SMA. Exit: the sector falls into the bottom half; stop 3 x ATR (Moskowitz & Grinblatt 1999).", "Illustration: Capital Goods from rank 7 to rank 2 -> buy its two strongest stocks.", None),
    ("low52_breakdown", "52-week-low breakdown (exit)", "Exit / avoid a stock that closes below its lowest close of the past year.", "EXIT signal: close below the lowest close of the previous 252 sessions.", "Illustration: close 212 vs 52-week low 215 -> EXIT.", None),
    ("trend_break", "Trend break (exit)", "Exit / avoid a stock whose long-term trend has turned down.", "EXIT signal: the close falls below a falling 200-EMA (lower than 20 sessions ago), or the 50-day SMA crosses below the 200-day SMA (death cross).", "Illustration: close 388 below a falling EMA 392 -> EXIT.", None),
    ("gap_down_hold", "Gap down that holds (exit)", "Exit / avoid after a 4%+ gap down that is not filled for 3 sessions.", "EXIT signal: open at least 4% below the previous close, and every high of that day and the next 2 sessions below that previous close.", "Illustration: close 200, next open 190, highs 194 / 196 / 197 -> EXIT.", None)]:
    t("algo_s_" + _k, _title, "algo", "learn-algo", _plain, _defn, _ex,
      "A standard algo-trading rule, shown with its own backtest on our data.", formula=_f)

# ---------------- batch 2 (audit of 9 Dec 2026): website correctness ----------------
t("not_available_today", "Not available today", "data", "learn-data",
  "The day's file does not have this section, so nothing is shown for it.",
  "In Auto mode every section comes from the real latest.json. When a section is missing or empty by design (for example no paper gave a market view), the card says 'not available today' with the engine's reason. It is never filled with SAMPLE text.",
  "Illustration: Market outlook: not available today. No market view in today's papers.",
  "Missing data must look missing, never like a quiet or a made-up day.")
t("regime_reason", "Why the market light is not green", "today", "learn-ranks",
  "The engine's own reason when the regime is UNKNOWN.",
  "regime.reason in latest.json. The engine fails closed: when the NIFTY 50 series has no bar, ends before the data date, has too many missing sessions or is too short for the 200-day average, the state is UNKNOWN with this reason and there are no new buys. The close and average shown are then the last ones read, not today's.",
  "Illustration: 'NIFTY 50 series ends 2026-12-04, before the data date 2026-12-08' -> UNKNOWN, no new buys.",
  "A stale index must never keep the light green.")
code("code_store_incomplete", "STORE_INCOMPLETE",
     "Too few stocks have the day's price bar, so the data is treated as stale and there are no new buys.",
     "The engine counts how many universe stocks have a price bar on the data date. Below the minimum share in the model file (min_store_coverage) the nightly download was not complete: the run is marked stale, every BUY is blocked and the freshness line says how many stocks have the bar. Sell rules still apply.",
     "Illustration: 250 of 450 symbols have the day's bar -> STORE_INCOMPLETE: hold what you have, no new buys.",
     "Ranking half a universe would give wrong ranks and wrong buys.", learn="learn-today", cat="today")
# ---------------- audit batch 3 (9 Dec 2026): engine notes, holiday list, benchmark file ----------------
t("engine_note", "Note from the engine", "data", "learn-data",
  "A reminder the engine writes with the day's file. It blocks nothing; someone should look at it.",
  "freshness.notes in latest.json: a short code and one sentence. Notes never change a BUY, SELL or TRIM; a rule that blocks buys is listed under 'No new buys today' instead.",
  "Illustration: 'HOLIDAY_LIST_MISSING_2031: the NSE holiday list for 2031 is not in the engine yet' shown as an amber line above the Today list.",
  "A missing input should be seen weeks before it can make a day look wrong.")
# ---------------- batch O (10 Dec 2026): failed morning run, out-of-date constants, session check ----------------
t("run_status_failed", "Today's morning run failed", "data", "learn-today",
  "The morning run that builds Today's list went red. The list on this page is the last one that was published.",
  "When a morning run fails or is killed, GitHub writes a small status file (data/run_status.json: the failed step, the time, the attempt and the retry time; nothing personal) and starts ONE automatic retry about 5 minutes later, inside 09:00-15:30 IST only. A retry that fails is not retried again; the 10:45 IST timer slot and the 11:07 IST GitHub fallback still run if no morning run succeeded. The banner goes away as soon as a newer list is published. GitHub also e-mails the failure to the account that owns the workflow.",
  "Illustration: 'Failed step: Build latest.json. Failed at 10:36 IST (attempt 1 of 2). Automatic retry at 10:41 IST.'",
  "You should know when the list you are reading is not today's, and when the next try comes.")
code("code_constant_out_of_date", "CONSTANT_OUT_OF_DATE",
     "A hand-kept number (a tax rate, a fee, the PPF rate, the holiday list, a benchmark file or the quality-list copy) has passed its valid-until or review-by date.",
     "Every hand-maintained constant carries a dated valid_until (its own end, e.g. a financial year's tax rates end on 31 March, a holiday list on 31 December) or review_by (a judgement date for values with no end, e.g. one year after a fee circular). After that date the value is shown as out of date, and every number it feeds is blocked and shown as missing, never the old value, until someone adds a new dated entry from the official source.",
     "Illustration: 'CONSTANT_OUT_OF_DATE ppf_rate: out of date since 2026-12-31' -> the PPF bucket shows the rate as missing.",
     "A stale rate quietly used would give a wrong rupee number that looks right.", learn="learn-data", cat="data")
code("code_session_check", "SESSION_MISMATCH / SESSION_CHECK_UNCHECKED",
     "The engine compares the trading days the NSE price source shows with the NSE holiday list. MISMATCH = they disagree, so no list is published for that day; UNCHECKED = the holiday list for that year is missing, so only the price source was used.",
     "The NSE official MCP endpoint is the authority on whether a day had a session: if it has bars for a date, the market was open. The holiday list copied from NSE's circular is the cross-check. A session on a listed holiday or a weekend that is not a listed special session (for example Muhurat trading), or a listed trading day the source says had no session, is a mismatch: the engine fails closed and does not publish that day.",
     "Illustration: the source shows bars on a Sunday that is not a listed special session -> SESSION_MISMATCH -> the previous list stays up.",
     "A list built for the wrong day could show a wrong stop-loss or a wrong 'valid from'.", learn="learn-data", cat="data")
code("code_holiday_list_missing", "HOLIDAY_LIST_MISSING_<year>",
     "The engine has no NSE holiday list for that year yet, so it would treat a market holiday as a normal trading day.",
     "NSE publishes the trading holidays of the next year by circular, usually in December. The engine uses only dates copied from that circular (engine/config/nse_holidays.json) and never guesses a holiday. Until the new list is added, every weekday of that year counts as a session: on a holiday the page would say the market is open, and the next day it would show stale data. The note appears from 45 days before the year starts.",
     "Illustration: on 20 December the note says the list for next year is missing -> the lead adds it from NSE's circular; the note disappears.",
     "A wrong calendar gives a false 'stale data' banner or a wrong 'valid from' day.", learn="learn-data", cat="data")
t("benchmark_file", "Benchmark file (NIFTY 50 TRI)", "performance", "learn-performance",
  "The official NIFTY 50 total-return index file the comparison will use, and how fresh it is.",
  "performance.benchmark in latest.json: the file engine/config/benchmarks/nifty50_tri.csv (niftyindices.com, checked against its manifest), its first and last date, and how many trading sessions it is behind the data date. More than 7 sessions behind is marked out of date: the file must be refreshed before a comparison is trusted. No index level is shown here.",
  "Illustration: 'NIFTY 50 TRI, 2021-12-01 to 2026-12-08 (1 session behind the data date)'.",
  "A comparison against an old benchmark would flatter or punish the model by the days that are missing.")
t("cost_basis_convention", "Cost convention (cost_basis)", "portfolio", "learn-portfolio",
  "How the site reads the quantity and average cost of a row: as your broker shows them today, unless you say the row is the original lot.",
  "Optional holdings.csv column cost_basis. broker_adjusted (the default, also when the column is blank or absent): quantity and avg_cost are what your broker shows today, already adjusted for every split and bonus; they are used as given and never multiplied. original: the lot as you bought it; the site divides the quantity and multiplies the cost by the split/bonus factors after your buy date (the total cost does not change). One pair of numbers is then used everywhere: value, P&L, weight, both stops, triage and the after-cost check. When a split or bonus came after the buy date of a default row, the page reminds you which reading is used. This is the default since 9 Dec 2026 (audit decision 1: the broker's current average, with the optional column for original lots); it is your choice and can be changed.",
  "Illustration: 100 shares bought at 520 before a 1-to-5 split are 500 shares at 104 today. Enter 500 and 104 (default), or 100, 520 and cost_basis=original; both give the same P&L and the same stop.",
  "Mixing the two readings once showed a gain as a 64% loss, and a stop five times too low.",
  formula="original lot: quantity / factor and cost x factor; broker_adjusted: as given")
t("weight_base", "Weight base", "portfolio", "learn-portfolio",
  "The total that every weight and the trim rule are measured against.",
  "Stocks + equity funds. A holding without a usable price counts at cost and is flagged; debt and liquid funds and cash are not counted. This is the default since 9 Dec 2026 (audit decision 2: stocks plus equity funds, unpriced at cost, cash excluded); it is your choice and can be changed.",
  "Illustration: Rs 10,00,000 of priced stocks and equity funds plus Rs 2,00,000 at cost for a stock without a price = a base of Rs 12,00,000.",
  "With priced holdings only, one missing price pushes every other weight up and can raise a false trim alert.",
  formula="weight base = value of stocks and equity funds (at cost where there is no price)")
t("trail_partial", "Trailing stop only partly checked", "portfolio", "learn-sells",
  "You bought before the first date in the published price history, so the true highest close may be higher than the one shown.",
  "latest.json price_history holds about 260 sessions. For a holding bought earlier, the highest close since entry is known only from the first history date; the trailing stop is checked against that 'at least' high, so a stop that depends on an older, higher close cannot be seen here.",
  "Illustration: bought in 2023, history from 2025-11-18 -> 'trailing stop only partly checked (history from 2025-11-18)'.",
  "Tells you where a check is weaker instead of hiding it.")
t("mf_kind", "Fund kind (mf_kind)", "portfolio", "learn-tax",
  "Whether a fund row is an equity fund (the default) or a debt or liquid fund.",
  "Optional holdings.csv column for MF rows: equity (default), debt or liquid. An equity fund gets the equity short-term / long-term treatment from the engine's constants. A debt or liquid fund is taxed at your slab rate, so the site shows no equity tax status, uses no LTCG exemption on it and does not work out an after-cost check for it; it is also outside the weight base. Confirm the tax with a CA.",
  "Illustration: MF,123456,Some liquid fund,100,1000,2026-01-10,,liquid",
  "Stops a debt fund from being taxed on screen as if it were an equity fund.")
t("rank_exit_pending", "Rank exit pending (weekly rule)", "portfolio", "learn-sells",
  "Today's rank is worse than the hold rank, but the rank exit is decided only at the weekly check.",
  "D22a is a weekly rule: rank worse than {rule:hold_rank} on the Saturday list (the week's last close) -> sell at Monday's open. On any other day the site shows WATCH, not SELL. The file says whether it is the weekly check (pipeline_status.sources.engine_mode.weekly_check); a file that does not say is treated as a daily file.",
  "Illustration: rank 52 on Wednesday -> WATCH; still 52 at Friday's close -> SELL on the Saturday list for Monday's open.",
  "A rank can dip for a day; the rule Sir decided acts only on the weekly list.")
t("company_news", "Company news", "experts", "learn-experts",
  "News items about one company from today's papers, in the reader's own words.",
  "newspaper_views rows of kind COMPANY_NEWS. Each shows the paper and page, the NSE symbol when the reader could match the company (a link to its Stock detail), otherwise the company name as printed, and a summary of 40 words or fewer. Items matched to an NSE symbol are listed first. News never creates a buy by itself.",
  "Illustration: FE p.20 Sample Alpha Ltd (not matched to an NSE symbol) - notice of its annual meeting.",
  "Shows what was written about a company and whether it is one the model ranks.")
t("newspaper_items", "Other items from today's papers", "experts", "learn-experts",
  "Everything the reader took from the papers apart from stock calls, grouped by kind.",
  "Four groups: company news, sector items (sector views of the day, including those not matched to an NSE sector), market views and macro figures. Each group opens when pressed and shows its count. All are context only (D19).",
  "Illustration: company news 111 (80 matched to an NSE symbol), sector items 97, market views 13, macro figures 109.",
  "Keeps a few hundred items readable instead of one long list under the wrong heading.")
t("headline_feeds", "Today's headlines", "experts", "learn-experts",
  "Headline titles and links from public news feeds, fetched by the engine.",
  "Titles and links only (D32), from the feeds in engine/config/news_feeds.json, since the previous close. By default the list shows only headlines that name exactly one NSE stock; 'All headlines' shows the rest. A headline can raise a SUSPECTED red flag only (check before deciding, no new buys); it is never a confirmed flag and never a buy.",
  "Illustration: 57 of 443 headlines name one NSE stock; the list shows those 57 until you choose all.",
  "The useful few are not buried under hundreds of general headlines.")
t("staged_plan", "Staged plan (a suggestion)", "planner", "learn-planner",
  "A suggested way to start the stock model in steps; you decide the amount.",
  "D13: start with 25% of the amount you assign to the stock model, keep the rest in a Nifty 50 index fund, and add 25% a quarter while live results stay inside the backtest range. The planner shows the rupee amounts; it never blocks or moves your money because of a backtest verdict.",
  "Illustration: Rs 50,000 assigned -> start with Rs 12,500; keep Rs 37,500 in the index fund for now.",
  "A careful start limits the damage if live results differ from the backtest.")
t("algo_ticket_exposure", "Exposure of the BUY tickets", "algo", "learn-algo",
  "How much of your capital the BUY tickets on screen would use together, and how many you can take.",
  "Each quantity is sized on your full capital (up to the maximum position weight), so many tickets add up to more than 100% of it. The line shows tickets x maximum weight, the rupee total of the quantities shown, and how many full-size positions the capital holds = floor(100 / maximum weight %). The optional box 'Most positions you would hold' lowers that number; it stays in this tab and is never stored.",
  "Illustration: 30 BUY tickets x up to 10% each = up to 300% of capital: choose at most 10.",
  "Buying every ticket would need three times the money; the page says so before you order.",
  formula="choose at most = min(tickets, floor(100 / max weight %), your own limit)")

# ---------------- Today's list (W7, audit batch 5, 10 Dec 2026) ----------------
TL = "learn-todays-list"
t("todays_list", "Today's list", "today", TL,
  "One list each market day: NSE stocks from the rank model to consider buying, the ones that were blocked and why, and what to do with your own holdings.",
  "latest.json todays_list, built by every engine run (FINAL from the morning run, PROVISIONAL from the evening or weekly run). BUY candidates come from the rank model only, and only on the lists of a weekly check (D40); algo signals are research only (Algo Lab). News never adds or removes a row. A candidate that fails any hard rule is listed under WATCH with its blocking codes and is never a BUY. Each row shows its 'Checks passed' pills. Your own holdings are not in the file: their verdicts are worked out in this browser tab. The list is research; the site places no order.",
  "Illustration: on a weekly-check list, 12 BUY candidates and 5 under WATCH; for your 8 holdings 1 TRIM, 1 WATCH and 6 HOLD.",
  "One place to read each day instead of four pages.")
t("todays_list_not_published", "Today's list not published yet", "today", TL,
  "The engine's file on the site has no Today's list in it.",
  "Either the file was written by an engine version from before the list existed, or the list could not be built in that run (the reason is shown). The site never fills the gap with SAMPLE rows. The rank table, the algo signals, the model's paper actions and the verdicts for your own holdings are still shown.",
  "Illustration: the file was generated before the list was added -> this message, with the file's time.",
  "A missing list must look missing, not empty and not made up.")
t("todays_buy", "BUY candidate", "today", TL,
  "A rank-model stock that passed every hard rule on a weekly-check list. A candidate to consider, not an instruction.",
  "A row is a BUY candidate when its quant label is BUY with a rank inside the buy band, the list belongs to a weekly check (D40: the Friday evening, Saturday and Monday morning lists of the week's last close), and no hard rule blocks it: market regime RISK_ON, kill switch off, no no-new-buys reason (stale data, incomplete price store, incomplete red-flag check ...), liquidity screen passed, latest bar not in a surveillance series (BE / BZ), no red flag of either level, no price-gap or data gate, no demerger under review, no algo exit signal of a strategy that passed its screen. Rows are ordered by quant rank. Algo BUY signals are research only and never make a BUY candidate (Algo Lab).",
  "Illustration: rank 4, quant BUY, Friday's close, news NEUTRAL, 7 of 8 checks passed -> a BUY candidate.",
  "It tells you which stocks passed every rule; you still decide and place the order yourself.")
t("todays_watch", "WATCH - blocked candidate", "today", TL,
  "A rank-model stock that would have been a candidate but failed a rule today. It is shown with the codes that blocked it.",
  "todays_list.watch[]: rows whose rank is inside the buy band but which fail a hard rule (red flag, liquidity, surveillance series, data gate, demerger, algo exit, or a day-wide block such as stale data), whose own quant label is not BUY (for example the stock is below its own 200-day average), or that are Monday candidates on a list that is not a weekly check (NEXT_WEEKLY_CHECK, shown first). Fail closed: when in doubt a row is WATCH. News never lifts a WATCH row into BUY.",
  "Illustration: rank 6 with a suspected red flag -> WATCH, blocked by RED_FLAG_SUSPECTED.",
  "You see what was left out and why, instead of a list with silent gaps.")
t("todays_your_stocks", "Your holdings on Today's list", "today", TL,
  "SELL, TRIM, WATCH or HOLD for each row of your holdings.csv, worked out in this tab only.",
  "The verdict is worked out in your browser from your file and the public data; nothing about your holdings is sent anywhere or stored. SELL only when one of the sell rules fires: a stop-loss (D22b), a CONFIRMED red flag (D22c), a rank worse than {rule:hold_rank} at the weekly check (D22a), or an algo exit on a row you marked as an algo position. Above the trim level is TRIM (D22d), never SELL. A suspected red flag, a rank exit that is still pending, the LTCG delay, negative news, an underwater-triage review, a demerger or cost basis to check, or missing data is WATCH. Otherwise HOLD. A mutual fund is not rated by the stock rules.",
  "Illustration: 8 rows -> 1 TRIM, 1 WATCH (suspected red flag), 6 HOLD.",
  "The same rules the model portfolio follows, applied to what you actually hold.")
t("todays_reason", "Why (the reason line)", "today", TL,
  "One plain line that says why the row is on the list, built by rule from the row's own data.",
  "The line names the quant rank, the news status, how many checks passed and, for a WATCH row, the blocking codes. It is assembled by code from the data; nobody writes it by hand. Open 'Rule, source and date' under it for each statement with its rule id, its source and its date.",
  "Illustration: 'BUY candidate: quant rank 4 in the buy band; news NEUTRAL; checks passed 7 of 8; every hard rule passed.'",
  "Every recommendation must be traceable: source, date, number, rule.")
t("todays_sources", "Rule, source and date", "today", TL,
  "For each statement of the row: which rule it comes from, where the number comes from and its date.",
  "todays_list rows carry reasons[]: layer (QUANT or NEWS), the rule id from the decision register, the statement with its numbers, the source (for example the NSE price store or the news-facts branch) and the date. News items carry their own paper, page and date.",
  "Illustration: QUANT, rule AD11/D21, 'rank 4 of 434', source the NSE price store, dated the last close.",
  "A number without a source and a date should not be trusted.")
t("layer_quant", "Layer: QUANT (the rank model)", "today", TL,
  "The stock's quant label is BUY and its rank is inside the buy band.",
  "The quant rank model (half NSE quality-list membership, half momentum, as percentile ranks) labels a stock BUY when its rank is in the top {rule:buy_top_n} and every rank gate passed (above its own 200-day average, liquidity, data). On a WATCH row 'candidate from QUANT' means the rank was inside the band but the row was blocked. The model portfolio itself buys only at the weekly check; the list shows candidates every day for your own decision.",
  "Illustration: rank 4, quant label BUY -> the QUANT layer agrees.",
  "The rank model is the core ranking of the whole system.")
t("news_status", "News status", "today", TL,
  "Whether the day's newspapers were read, and what they say about the stock.",
  "For the edition: READ (every paper and magazine read), PARTIAL (some read) or MISSING (none read - a paper that failed to read counts as not read). For one stock, over the last 5 editions: POSITIVE, NEGATIVE or NEUTRAL by a fixed score, or MISSING when no paper of the edition was read. The score = expert buy calls of sources that have earned rank weight in the scorecard, minus every expert sell call, plus positive minus negative company news. The filings, official and headline sources are shown next to the papers.",
  "Illustration: ET PARTIAL, Mint READ, BS READ, FE MISSING -> news PARTIAL.",
  "You know how complete the news check was before you read the news column.")
t("news_positive", "News POSITIVE", "today", TL,
  "The stock's news score over the last 5 editions is above zero.",
  "More counted positive items than negative ones: positive company news and expert buy calls of sources with rank weight, against negative company news and every expert sell call. It is shown as evidence; it never makes a BUY by itself and never upgrades a check.",
  "Illustration: one order-win item (positive), nothing negative -> POSITIVE.",
  "News can support a row; it cannot create one.")
t("news_negative", "News NEGATIVE", "today", TL,
  "The stock's news score over the last 5 editions is below zero.",
  "More negative items than counted positive ones. The row's newspapers pill shows a warning. Negative news is not a red flag: a red flag is a separate, harder list that blocks a BUY outright.",
  "Illustration: an expert sell call and no positive item -> NEGATIVE.",
  "Bad news on a stock should make you slower to buy it.")
t("news_neutral", "News NEUTRAL", "today", TL,
  "The papers that were read carry nothing on the stock, or the positive and negative items cancel out.",
  "The news score is zero. This includes 'no item on this stock in the editions read' (shown next to the label) and a buy call from a source that has no rank weight yet, which is shown but not counted (D18).",
  "Illustration: the papers were read and do not mention the company -> NEUTRAL, no item.",
  "Different from MISSING: here the papers were read.")
t("news_missing", "News MISSING", "today", TL,
  "No paper or magazine of the day's edition was read, so news could not be checked.",
  "Shown when the newspaper reader did not publish for the edition, published late, or could read none of the papers. The list is still built from the quant rank; every row says news MISSING and shows the pill 'Newspapers: not read today'. Items of earlier editions, if any, are still listed with their own dates. It never means 'no news'.",
  "Illustration: the reader task did not run this morning -> 'News MISSING today' above the list.",
  "The list must not look news-checked when it was not.")
t("claude_free_mode", "Claude-free mode", "today", TL,
  "The day's list was built without the newspaper reader: quant rank only.",
  "The engine, the ranks, the algo strategies, the sell rules and this site run on GitHub and Vercel without Claude. When neither the newspaper facts nor the NSE filing facts of the edition were published, the list says so: news MISSING, NSE filings MISSING, and the pills 'Newspapers: not read today' and 'NSE filings: not checked today'. Official red flags (SEBI, RBI, IBBI) are still read by the engine itself.",
  "Illustration: no reader run today -> the list still shows BUY candidates, each marked news MISSING.",
  "The core must keep working when the reader does not.")
t("news_citation", "Paper, page and date", "today", TL,
  "Where and when the news item was printed.",
  "Every news item on the list names its paper (FE, ET, Mint, BS, or a magazine code), the page label (p. = a page, sec. = a text section of a paper read from its plain text) and the edition date. An item without a full citation is not shown as a reason.",
  "Illustration: 'ET p.16 2026-12-09'.",
  "You can open the paper and check the item yourself.")
t("news_not_counted", "Shown, not counted", "today", TL,
  "The expert's buy call is listed for you to see but does not count towards the news score.",
  "D18: an expert earns weight only through the tracked scorecard (enough resolved calls, a positive return over the index after costs, a shrunk hit rate above half). Until then a buy call is shown with its source and not counted. A sell call is always counted, because the careful side is to count bad news.",
  "Illustration: a broker's buy call with no track record yet -> shown, not counted.",
  "An untested opinion should not count as evidence for a row.")
t("final_list", "FINAL list", "today", TL,
  "Built by the morning run, with that morning's newspapers and red flags.",
  "todays_list.status FINAL: the morning run (about 10:30-10:40 IST on market days) built the list on the previous close with the day's news facts and official red flags. It is the list of the day.",
  "Illustration: FINAL, built by the morning run, published 10:36 IST.",
  "You know the list includes the morning's news check.")
t("provisional_list", "PROVISIONAL list", "today", TL,
  "Built by the evening or weekly run, before the next newspapers are read.",
  "todays_list.status PROVISIONAL: the evening run (after the close) or the Saturday run built the list on the latest close. The news is the edition already read; the next morning run replaces the list after reading the new papers.",
  "Illustration: PROVISIONAL, built by the evening run at 20:10 IST.",
  "An early look at tomorrow's list, clearly marked as not final.")
t("live_price_note", "Check the live price", "today", TL,
  "The signals use the last close. The market has moved since, so look at the live price before any order.",
  "The list is published during market hours from the previous session's closing prices. Every level on it (rank, stop-loss, entry reference) was worked out on that close. The site has no live prices; your broker app does.",
  "Illustration: 'Signals use the close of 2026-12-08; prices have moved since - check the live price before ordering.'",
  "A level that was right at the close can be wrong by mid-morning.")
t("buy_blocked", "No new buys today", "today", TL,
  "A day-wide rule blocked every new buy, so the BUY list is empty and all candidates are under WATCH.",
  "todays_list.buy_status BLOCKED with the reasons: the market regime is not RISK_ON, the kill switch is on, the data is stale, the price store is not complete for the data date, the red-flag check is incomplete, the paper ledger failed its check, the quality lists are stale or missing, or too few stocks could be ranked. Sell rules on your holdings still apply.",
  "Illustration: the price store has the last bar for only 60% of the stocks -> no new buys, STORE_INCOMPLETE.",
  "When the inputs cannot be trusted the honest list is an empty one.")
t("entry_reference", "Entry reference", "today", TL,
  "The last close and its date: the price the signals were worked out on, not a price you will get.",
  "For a rank-model row the reference is the last adjusted close. The site never quotes a live price and never places an order: compare the live price in your broker app with this reference before you decide.",
  "Illustration: last close 1,204.15 on the data date; you check the live price in your broker app.",
  "Gives you the number to compare the live price with.")
t("stop_reference", "Stop-loss reference (D22b)", "today", TL,
  "What the stop-loss rule would be if you bought at the last close. Your own entry price decides.",
  "Rule D22b: sell when the close is {rule:stop_loss_from_entry_pct}% or more below your entry, or {rule:stop_loss_from_high_pct}% or more below the highest close since entry. The number shown applies the first part to the last close, as a reference. An algo signal shows its own stop-loss level instead.",
  "Illustration: last close 1,000 -> the reference is 1,000 less the stop percentage.",
  "You know your exit level before you enter.",
  formula="stop reference = last close x (1 - stop-loss from entry %)")
t("case_against", "Case against (why the pick could go wrong)", "today", TL,
  "One or two plain lines on what could go wrong with this BUY. They inform you; they never block or change the pick.",
  "The engine runs nine checks in a fixed order and shows the first two that apply: (1) a red flag or an expert SELL call on the stock; (2) results or a board meeting within 5 sessions; (3) the price stretched far above its 50-day average compared with its own history in the store; (4) high day-to-day swings (ATR) compared with the other stocks, with the rupee distance to the D22b stop; (5) the NIFTY 50 within 2% of its 200-day EMA, where the no-new-buys rule may switch on; (6) negative news on the stock; (7) sector against - the stock's NSE sector index (for a bank, Nifty PSU Bank, Nifty Private Bank or Nifty Bank by its NSE sub-class; or the median of its sector's stocks, PROXY) below a falling 50-day average; (8) three or more of the day's BUY rows in one sector; (9) a pick that is in no NSE quality list (momentum only). Facts about the stock and its sector come before the notes on concentration and on how the model ranked it, because only two lines show. When none applies the line says the main risk is a broad market fall, with the stop-loss. A check whose data is missing is listed under 'Not checked today' with the reason - it is never guessed.",
  "Illustration: 'Price stretched: the close is 14% above its 50-day average, in the top 5% of its own history' - you may wait for a pullback or take a smaller first position; the list itself is unchanged.",
  "A reason to buy is only half the picture. Seeing the main risk next to it helps you decide calmly and size the order with care.")
t("position_size_hint", "Size by risk (yours)", "today", TL,
  "How many shares to buy so that a stop-loss hit costs about your chosen share of capital. Worked out in this tab from your own profile. Not an order.",
  "DH-2 (Jay's S15, which replaced S8's method; D85): shares = floor(capital x risk % / 100 / (buy limit - stop trigger)). Capital = the stock-model amount the planner gives from your profile; risk % = algo.risk_per_trade_pct in your profile, else the default latest.json carries (engine/config/algo.json sizing); the stop is the SAME GTT stop trigger the row shows ({rule:stop_loss_from_entry_pct}% below the buy limit, D22b), so the rupee risk shown is the risk you really carry. Capped so shares x buy limit stays within capital x the smaller of your own caps.max_stock_pct and the D22d trim level ({rule:trim_above_weight_pct}%). The row says which limit bit. No profile: only the equal-weight rule (D21: {rule:positions} positions, {rule:position_weight_pct}% each) is shown. Missing input -> no quantity, never a guess; a caps.max_stock_pct that is set but 0 or invalid (negative, not a number) gives no quantity, with the reason (null or absent = not set: the D22d cap alone). Real money in single stocks stays at 0% until the switch-on rule is met (D39): while latest.json switch_on is not MET (NOT_MET, TOO_EARLY, missing or unreadable all count as not met) this cell and the BUY ticket show no quantity, only 'model only, 0% real money until switch-on (D39)'.",
  "Illustration: capital Rs 10,00,000, risk 1%, buy limit 101.50, stop trigger 83.23 -> floor(10,000 / 18.27) = 547 shares, risk about Rs 9,994, about 5.5% of capital.",
  "Keeps one stock from becoming too large a part of your money.",
  formula="shares = floor(capital x risk% / 100 / (buy limit - stop trigger)), capped by the smaller of your per-stock cap and the D22d {rule:trim_above_weight_pct}% cap; no quantity until switch-on (D39)")
t("list_hash", "List fingerprint", "today", TL,
  "A short code that changes whenever the list changes.",
  "sha256 of the list's close date, blocking reasons, weekly-check flag, BUY rows, WATCH rows and rules, written with letters only. The same inputs always give the same list and the same code, so two runs on the same data can be compared at a glance. The validator recomputes it before the file is published.",
  "Illustration: two runs on the same close show the same code.",
  "Proof that the list is a deterministic result of its inputs.")
t("backtest_verdict_line", "Backtest verdict of the rank model", "today", "learn-performance",
  "What the model's own backtest found. Read it before you rely on the list.",
  "The line is built from engine/config/backtest_verdict.json, a dated copy of the backtest report's result: the verdict, the criteria it failed, the window, the model's yearly return after tax next to the index, the independent audit's result and how to read it. It is a quality score, not a lock on your decisions (D13). If the file is missing the line says 'not available' and no number is shown.",
  "Illustration: 'Backtest verdict of the rank model: FAIL on criteria ... over ... years'.",
  "A list should say how well its own method has tested, next to its recommendations.")
t("algo_active_honest", "What 'Passed screen (not proven)' means", "today", "learn-algo",
  "The strategy passed the activation screen on the backtest window after costs. It is not proof of an edge, and its signals are not on Today's list.",
  "The screen: positive expectancy per trade after costs, a minimum profit factor, enough closed trades, a drawdown limit and a positive last 12 months. The audit found that strategies entering at random pass the same screen part of the time (the share is in the line, from engine/config/backtest_verdict.json), so the label is not called proof. Batch 6A: algo signals are research only (Algo Lab page).",
  "Illustration: a strategy with 200 trades and a profit factor above the threshold -> passed screen (not proven).",
  "A label must not claim more than its rule states.")
t("hard_rules_passed", "Hard rules checked", "today", TL,
  "The day-wide checks behind every BUY row, with their numbers and date.",
  "One line for the whole list: the market regime with the NIFTY 50 close and its 200-day average, the kill switch, the no-new-buys reasons, how many red-flag rows there are today, and that the per-stock gates (liquidity, price gaps, data, demerger, active algo exit) were checked, with the number of algo signals kept under WATCH because the rank model labels the stock AVOID. The validator re-checks all of it from the raw data before the file is published.",
  "Illustration: 'regime RISK_ON (close above the 200-day average); kill switch off; no-new-buys reasons none'.",
  "Shows the checks that every BUY row had to pass.")
t("verdict_sell", "Verdict: SELL", "today", "learn-sells",
  "One of the sell rules fired on your holding. A research label; you place the order.",
  "SELL only for: a stop-loss (D22b), a CONFIRMED red flag (D22c), a rank worse than {rule:hold_rank} at the weekly check (D22a, unless the LTCG delay applies), or - on a row you marked with algo_strategy - an algo exit signal or that strategy's tracked signal closed by its stop, target or exit rule. Nothing else gives SELL: not a pending rank exit, not a suspected flag, not negative news, not the trim rule, not the triage review.",
  "Illustration: the close is below the stop-loss from your entry -> SELL, rule D22b.",
  "A sale should only ever come from a rule you decided in advance.")
t("verdict_trim", "Verdict: TRIM", "today", "learn-sells",
  "The holding has grown above the trim level: cut it back to the target weight. Never a full sale.",
  "D22d: a weight above {rule:trim_above_weight_pct}% of the weight base is trimmed back to {rule:trim_to_weight_pct}%. TRIM is shown when no SELL rule fired. It is not applied across an unadjusted demerger, and not to a holding without a price.",
  "Illustration: a holding at a weight above the trim level -> TRIM back to the target weight.",
  "Keeps one winner from dominating the portfolio without selling it all.")
t("verdict_watch", "Verdict: WATCH", "today", "learn-sells",
  "Something needs your eye, but no sell or trim rule has fired.",
  "WATCH for: a SUSPECTED red flag (check before deciding; no new buys), a rank exit pending the weekly check, the LTCG delay, an algo exit on a row not marked as an algo position, an underwater-triage review, negative news, an unadjusted demerger or a cost basis to check, or missing data. Fail closed: anything unclear is WATCH, never SELL.",
  "Illustration: one paper reports a pledge increase -> WATCH, rule D20.",
  "You are told early, without being pushed into a sale.")
t("verdict_hold", "Verdict: HOLD", "today", "learn-sells",
  "No sell, trim or watch rule fired on the holding today.",
  "The stock is in the data and none of the rules fired. The row says so, with the rank and quant label. The 'Checks passed' pills next to it show what was checked (rank, regime, red flags, data, liquidity and series, live price, newspapers, NSE filings); a trailing stop that could only be partly checked is said on the row.",
  "Illustration: rank 12, no red flag, price above both stops -> HOLD.",
  "Most days the right action on most holdings is none.")
t("verdict_not_rated", "Verdict: NOT RATED", "today", "learn-sells",
  "A mutual fund row: the stock sell rules do not apply to it.",
  "Ranks, stop-losses, red flags and algo signals are stock rules. A fund row is listed so the table is complete, with no verdict. See My Portfolio for its value and tax status.",
  "Illustration: an index fund row -> NOT RATED.",
  "The site does not pretend to rate what its rules do not cover.")
t("algo_strategy_column", "Algo position (algo_strategy)", "portfolio", "learn-algo",
  "An optional column in your holdings.csv: the algo strategy id you bought the stock on.",
  "Blank (the default) = not an algo position: an algo exit signal on the stock is only a watch note. With a strategy id (for example donchian_55), an algo exit signal (of a strategy that passed its screen) on the stock, or that strategy's tracked signal closed by its stop, target or exit rule on or after your buy date, gives SELL on Today's list. The id must be one of the strategy ids on the Algo signals page. The column stays in this tab like the rest of your file.",
  "Illustration: STOCK,ABC,ABC Ltd,10,500,2026-11-23,,,donchian_55",
  "Only you know which holdings you bought on an algo signal; the exit rule of a signal applies only to those.")
t("cost_basis_checked_column", "Cost basis checked (cost_basis_checked)", "portfolio", "learn-sells",
  "An optional column in your holdings.csv: yes once you have checked a lot's cost basis after a demerger.",
  "G134 (B2-3): when the engine's price history is adjusted for a demerger (row flag DEMERGER_ADJUSTED <ex-date>, from a reviewed price-factor row), the prices before the ex-date are scaled down, but the average cost your broker shows for a lot bought before it may still be the old, full cost (or a cost split the company published). Comparing the two would give a false stop-loss or trim. So for such a lot the stop-loss and trim stay off (WATCH 'check cost basis') until you check the cost and write yes in this column. Blank (the default) = not checked. The weekly rank exit and a CONFIRMED red flag still apply. Any other word is an error and the row is skipped.",
  "Illustration: STOCK,ABC,ABC Ltd,10,400,2025-06-02,,,,yes - checked after the demerger, stop-loss and trim back on.",
  "A cost on a different basis from the price would turn the demerger itself into a false SELL.")
code("code_quant_not_buy", "QUANT_NOT_BUY",
     "The rank is inside the buy band, but the quant model's own label is not BUY.",
     "The stock's rank qualifies, yet one of the rank model's gates kept its label from BUY and the engine gave no more specific code. More often the specific code is shown instead (for example BELOW_OWN_EMA200).",
     "Illustration: rank 9 with a label HOLD -> listed under WATCH.",
     "A rank alone is not a buy; the label must agree.", learn=TL, cat="today")
code("code_not_in_universe", "NOT_IN_UNIVERSE",
     "The stock has a signal but is not in the engine's stock list, so no rule could be checked.",
     "Every hard rule is checked against the stock's row in the data. Without a row nothing can be checked, so the row is WATCH.",
     "Illustration: a signal on a symbol that left the Nifty 500 list.",
     "Unchecked is treated as failed.", learn=TL, cat="today")
code("code_algo_exit_active", "ALGO_EXIT_ACTIVE",
     "An exit (avoid) signal of an algo strategy that passed its screen fired on the stock at the last close, so it is not a BUY today.",
     "The exit strategies (52-week-low breakdown, trend break, gap down that holds) mark stocks to avoid. A BUY candidate with such a signal on the same day is conflicting evidence, so the row is WATCH (decision 25, kept in batch 6A although algo BUY signals left the list). This is a careful default: when in doubt, not a BUY.",
     "Illustration: rank 15, quant BUY, and a trend-break exit signal today -> WATCH.",
     "Two rules should not say buy and avoid on one row.", learn=TL, cat="today")
t("todays_group_rank", "Rank model candidates", "today", TL,
  "BUY candidates of the rank model: quant label BUY, rank inside the buy band, every hard rule passed, on a weekly-check list.",
  "The BUY table: rows ordered by quant rank (1 = best). The rank model's stop-loss and sell rules apply to them. Since batch 6A every BUY row comes from the rank model; algo signals are on the Algo Lab page.",
  "Illustration: rank 3, quant BUY, Friday's close -> in this group.",
  "The rank model is the core ranking; its candidates are the list.")
t("alert_algo_exit", "Algo exit signal (passed screen)", "today", "learn-algo",
  "An exit strategy marked 'Passed screen (not proven)' fired on a stock you hold.",
  "On a row you marked as an algo position (column algo_strategy) the exit applies: SELL at the next open, or during the session at the live price (decision 26). On any other row it is a watch note only - the stock's own sell rules decide.",
  "Illustration: a trend-break exit on a holding you bought on an algo signal -> SELL.",
  "An algo position is closed by algo rules; a long-term holding is not.")
t("alert_algo_exit_info", "Algo exit signal (information only)", "today", "learn-algo",
  "An exit signal from a strategy that did not pass the activation screen.",
  "Shown for information. It never gives SELL, on any row.",
  "Illustration: a gap-down signal of an information-only strategy -> a watch note.",
  "A strategy that failed its screen should not move your holdings.")
t("alert_algo_closed", "Tracked algo signal closed", "today", "learn-algo",
  "A BUY signal the engine was tracking on this stock has hit its stop, its target or its exit rule.",
  "The engine tracks each actionable signal until the close hits the stop (STOPPED), the target (TARGET_HIT), the opposite signal (EXITED) or the time limit (EXPIRED). If you marked the row with the same strategy and bought on or after the signal and before it closed, the exit applies to you: SELL. Otherwise it is a watch note.",
  "Illustration: you bought on the signal three days after it fired; it is STOPPED today -> SELL.",
  "The exit is part of the signal you acted on.")
t("alert_news_negative", "Negative news on a holding", "today", TL,
  "The papers of the last editions carry negative items on a stock you hold.",
  "Negative company news or an expert sell or reduce call. It is a watch note and never a sale by itself; a red flag is the harder, separate list.",
  "Illustration: one negative company-news item -> WATCH, rule W6.",
  "You should know, and then decide yourself.")
t("alert_demerger_check", "Demerger: check the cost basis", "today", "learn-sells",
  "The stock had a demerger in the last year that the price data could not adjust for.",
  "On the demerger date the price falls without any loss to the holder, because part of the business became a separate share. While that false fall is in the price history (253 sessions) the model cannot rank the stock, so the weekly rank exit and the algo exits are not applied: the verdict is WATCH with this note. If the demerger came after your buy date, a stop-loss or trim worked out across that date would be false too, so neither is applied; if you bought after it, the stop-loss and trim still apply. A CONFIRMED red flag still applies. Check the cost your broker shows for the remaining share. Once a reviewed price-factor row adjusts the history (DEMERGER_ADJUSTED), only a lot bought before the demerger keeps the stop-loss and trim off, until its holdings.csv row says cost_basis_checked=yes; the rank exit then applies again.",
  "Illustration: a 40% drop on the demerger date is not a stop-loss hit.",
  "Stops a false SELL on a holding that lost nothing.")
t("alert_cash_event_check", "Dividend or rights amount not read: stop-loss paused", "today", "learn-sells",
  "A dividend or a rights issue after your buy date whose amount NSE's text does not give lowered the price, so for a few weeks the stop-loss and trim are not checked across that date.",
  "G140 / G158 (AR-E17): a dividend or rights amount that NSE's corporate-action text gives is adjusted automatically (CASH_EVENT_FACTOR), and the stop-loss stays on. Only when the amount cannot be read (UNADJUSTED_CASH_EVENT, shown for model.json cash_event_unread_watch_sessions sessions) would a stop-loss or trim worked out across that date for a lot bought before it be unreliable, so neither is applied meanwhile: the verdict is WATCH with this note. The weekly rank exit still applies (momentum is price-only, as in NSE's own indices), and so does a CONFIRMED red flag. After that span the stop-loss is checked again.",
  "Illustration: a REIT distribution 'Per Unit' with no rupee figure is not read -> WATCH for 20 sessions, then the stop-loss applies again.",
  "Stops a false SELL on a holding that was paid, not hurt, without switching the stop-loss off for good.")
t("alert_cash_factor_no_buy_date", "No buy date: stop-loss adjusted for the last year only", "today", "learn-sells",
  "Your file has no buy date for this stock, so the stop-loss from entry counts only the dividends and rights payouts of the last year.",
  "G158 (review I1): with a buy date the site multiplies your entry price by the factor of every dividend or rights payout after it (CASH_EVENT_FACTOR), as the engine does. Without a buy date it cannot tell which payouts you received, and counting every payout the price store knows would quietly weaken the only price stop such a lot has. So it uses only the payouts of the 365 days before the data date and shows this note. Add buy_date to the holdings.csv row for an exact stop-loss.",
  "Illustration: two payouts in the last year (x0.96 and x0.97) and an older one (x0.95) -> the entry counts as cost x 0.9312, the older payout is left out.",
  "A stop-loss that is quietly much weaker than you think is worse than one that asks you for the missing date.")
t("alert_triage_review", "Triage review", "today", "learn-triage",
  "The underwater triage suggests looking at an exit for a large loss. A review, not a sell rule.",
  "D14: for a loss above the triage trigger the site checks trend, 12-month return and rank. When they say the stock would not be bought with fresh money, the triage result is 'exit and harvest'. On Today's list that is shown as WATCH; SELL comes only from the sell rules.",
  "Illustration: down 22%, below its 200-day average, rank 180 -> WATCH, rule D14.",
  "A large loss deserves a decision, but not an automatic one.")
t("stock_news", "News on this stock", "stock", "learn-experts",
  "What the papers of the last 5 editions printed about the stock, each item with paper, page and date.",
  "latest.json stock_news: expert calls with the expert's scorecard record, company news with its class (POSITIVE, NEGATIVE, NEUTRAL) by a fixed rule table, and NSE filing facts. Evidence only: it changes no rank and creates no buy. If no paper of the day's edition was read the section says MISSING; earlier items keep their own dates.",
  "Illustration: 'POSITIVE results: profit rose on better margins - ET p.6 2026-12-09'.",
  "The evidence behind the news column, in one place per stock.")
t("experts_vs_engine", "Expert calls next to the engine", "experts", "learn-experts",
  "Every expert stock call of the last editions beside the engine's own view of the same stock.",
  "latest.json experts_themes.experts: paper, page and date of the call, the expert and firm, and next to it the stock's quant rank and label, its quality and momentum percentiles, today's algo signals and the expert's scorecard record. Nothing is merged: you see where an expert and the model agree or differ.",
  "Illustration: an expert says BUY; the model ranks the stock 140 and labels it AVOID.",
  "An opinion is easier to weigh next to an independent measure.")
t("theme_mention", "Theme", "experts", "learn-experts",
  "A material, commodity or business theme a paper wrote about, with the NSE stocks related to it.",
  "A view whose subject names a theme in the reviewed theme map (copper, gold, crude oil, cement ...) is linked to stocks through NSE's industry classification and a few named companies. Themes are reasons and context only (D19): they never create a buy and never count towards confidence.",
  "Illustration: a bullish view on copper, with copper producers listed best ranked first.",
  "Shows which stocks a broad view touches, without turning it into a signal.")

# ---------------- batch 6A (plan v2, 10 Dec 2026): checks passed, weekly check, surveillance series, Algo Lab stats --
t("checks_passed", "Checks passed", "today", TL,
  "One pill per fact about the stock and the data: rank, regime, red flags, data, liquidity and series, live price, newspapers, NSE filings.",
  "Batch 6A.4 (review C1 #5) replaced the confidence label with these pills. Each pill is PASS, WARN, FAIL or NOT CHECKED, and no fact is counted twice. A pill only informs, warns or blocks: nothing upgrades a row (positive news or an expert call adds no pass), and every FAIL pill is also a hard rule, so a BUY row has none. 'Newspapers: not read today' is its own pill and changes no other pill. The engine and this page work out the same pills from the same public data (shared test vectors); the validator re-checks them.",
  "Illustration: Rank #4, regime above the 200-day EMA, red flags none found, data fresh, liquidity and series OK, live price not checked, newspapers read, NSE filings not checked -> 6 of 8 checks passed.",
  "Facts you can check one by one, instead of one label that mixes them.",
  formula="checks passed = number of PASS pills out of 8")
t("check_rank", "Check: rank", "today", TL,
  "The stock's quant rank: inside the buy band passes; up to the hold rank is a warning; worse fails.",
  "PASS = rank inside the top {rule:buy_top_n}; WARN = rank up to {rule:hold_rank} (the hold zone); FAIL = rank worse than {rule:hold_rank}, where the rank model sells a holding at the weekly check (D22a); NOT CHECKED = the stock is not ranked.",
  "Illustration: 'Rank #33 (hold zone, up to 40)' -> WARN.",
  "The core ranking, shown as a fact on its own.")
t("check_regime", "Check: regime (NIFTY 50 vs 200-day EMA)", "today", TL,
  "Whether the NIFTY 50 closed above its 200-day exponential average on the signal close.",
  "PASS = above (RISK_ON); FAIL = below (RISK_OFF: no new buys, AD11); NOT CHECKED = the index series is stale or has a hole (regime UNKNOWN, no new buys).",
  "Illustration: 'Regime: NIFTY 50 above its 200-day EMA' -> PASS.",
  "New buys only in a rising market, a rule kept as a risk control.")
t("check_red_flags", "Check: red flags", "today", TL,
  "Whether a red flag is on the stock: clear, SUSPECTED or CONFIRMED.",
  "PASS = no red flag found; it reads 'clear' only when today's NSE filings were checked in full, otherwise 'none found (NSE filings partly checked)' or 'none found (NSE filings not checked today)' (audit A, AUD-A-01: never 'clear' for a check that could not run); WARN = a SUSPECTED flag (blocks new buys; check before deciding); FAIL = a CONFIRMED flag (D22c: sell at the next open if held); NOT CHECKED = the red-flag check was incomplete today (no official source answered and no paper was read), so 'clear' cannot be said.",
  "Illustration: one paper reports an auditor resignation -> 'Red flags: SUSPECTED' (WARN).",
  "Bad news can only warn or block; it never helps a row.")
t("check_data", "Check: data", "today", TL,
  "Whether the stock's price data is fresh and complete on the signal close.",
  "PASS = fresh; FAIL = stale or incomplete (the day's data is stale, the price store is incomplete, or the stock has its own stale-price, price-gap, price-source or corporate-action gate); NOT CHECKED = the stock is not in the engine's data.",
  "Illustration: the stock's last bar is older than the data date -> 'Data: stale or incomplete' (FAIL).",
  "A number from old data must not look current.")
t("check_liquidity_series", "Check: liquidity and series", "today", TL,
  "Whether the stock passed the liquidity screen and its latest bar is in a normal-market series.",
  "PASS = in the traded part of the universe and a normal series; FAIL = the bottom 10% by six-month traded value (D12), or the latest bar in series BE (trade-to-trade) or BZ (surveillance, batch 6A.7); NOT CHECKED = the liquidity data is missing.",
  "Illustration: the latest bar is in series BE -> 'Liquidity & series: series BE (surveillance)' (FAIL).",
  "A stock you cannot easily trade, or one under exchange surveillance, is not a buy.")
t("check_live_price", "Check: live price guard (LIVE_PRICE)", "today", TL,
  "Whether the live price had already moved too far from the previous close when the morning list was published.",
  "Batch B3 step L.2: when the morning run publishes during market hours it asks NSE's own cm-market MCP for each BUY row's live quote. Move = live / previous close - 1. PASS = inside the limits; FAIL = +3.5% or more, -5% or less, or within 1% of an upper price band given in the quote: the row is WATCH with PRICE_MOVED_TOO_FAR. NOT CHECKED = no quote was asked for (evening list, before the open, dry run) or the quote failed or was late ('price not checked'); it blocks nothing. The limits are judgement (engine/config/live_guard.json, dated, with a review date).",
  "Illustration: 'Live price guard: +1.20% since the previous close (limits +3.5% / -5%)' -> PASS.",
  "A level that was right at the close can be wrong by mid-morning; check the live price in your broker app anyway.")
t("code_price_moved_too_far", "PRICE_MOVED_TOO_FAR", "today", TL,
  "The stock had already moved too far from the previous close when the list was published, so it is WATCH today, not BUY.",
  "The live-price guard (LIVE_PRICE pill) found a move of +3.5% or more, -5% or less since the previous close, or a live price within 1% of the upper price band (only when the quote gives the band). Chasing a stock that has already jumped, or catching one that is falling hard, is left out on that day. Judgement thresholds, dated; the row comes back at the next list if it still passes.",
  "Illustration: previous close 100, live 104.10 -> +4.10% -> WATCH PRICE_MOVED_TOO_FAR.",
  "It keeps a morning list from sending you after a price that has already run away.")
t("order_ticket", "Order ticket (yours)", "today", TL,
  "A ready-to-copy line for one order: quantity, a safe limit price, the stop-loss text, charges and the tax term. Worked out in this tab only.",
  "Batch B3 step L.3 (BUY sized by risk since DH-2). BUY: whole shares sized by risk on the ticket's own GTT stop (see 'Size by risk'); SELL: your whole position; TRIM: the shares that bring the weight back to the target (D22d). Charges = the engine's statutory charges (dated constants) plus the DP charge from your profile on a sell. The site never places an order and never asks for a broker login; 'Copy list' only copies text to your clipboard.",
  "Illustration: 'BUY SYN_A qty 547 | LIMIT max safe limit 101.50 = min(prev close 100.00 x 1.025, live 101.00 x 1.005) - judgement | ...'.",
  "Less typing, fewer mistakes, and you still decide every order.")
t("safe_limit", "Safe limit price", "today", TL,
  "The highest price to bid on a BUY, so a limit order does not chase the price; on a SELL, a limit just below the live price so the exit fills.",
  "BUY: max safe limit = min(previous close x 1.025, live x 1.005), rounded down to paise; without a live price the previous close only, and the ticket says so. SELL / TRIM (audit A, AUD-A-04): with a live price, limit = live x 0.995 (about 0.5% below it, rounded down); without a live price no limit is printed - 'limit not set - check the live price', because a limit worked out from the previous close sits above the market after a gap-down and a stop-loss or CONFIRMED red-flag exit would not fill. Urgent exit: set the limit about 0.5% below the live price or use a market order. The live price is the morning guard's quote when it was used (holdings have none). Use your stock's tick size in the broker app. The factors are judgement (engine/config/live_guard.json limit_price).",
  "Illustration: BUY previous close 100, live 101 -> max safe limit 101.50; SELL live 99 -> sell limit 98.50.",
  "A buy limit with a ceiling stops a fast market from filling you far above the signal; an exit limit below the live price makes sure the sale happens.")
t("holdings_asof", "Holdings as-of date", "portfolio", "learn-privacy",
  "The date your holdings.csv was downloaded from your broker.",
  "Batch B3 step L.4: the site asks for it when you load the file and shows it; older than 3 days -> an amber warning, because SELL / TRIM on old holdings can be wrong (a sale already made, a new buy missing). It is kept in this tab only.",
  "Illustration: holdings as of 2026-12-06 on 2026-12-11 -> '5 days old (more than 3)'.",
  "Rules applied to stale holdings give stale answers.")
t("backup_file", "Backup file (yours)", "portfolio", "learn-privacy",
  "One click saves your profile and the tags on your holdings (algo_strategy, cost_basis, mf_kind) as a JSON file on your own device.",
  "Batch B3 step L.4: the file is made in your browser and saved only where you choose (a download); nothing is uploaded. Quantities and costs are not in it - they stay in your broker's holdings file. Keep it private.",
  "Illustration: marketmind_backup_2026-12-11.json with your profile and 2 tagged rows.",
  "Your tags and settings survive a lost tab or a new device.")
t("check_newspapers", "Check: newspapers", "today", TL,
  "Whether today's papers were read, and whether they carry negative news on the stock.",
  "PASS = every paper of the edition read; WARN = only partly read, or negative news on the stock; NOT CHECKED = not read today (the reader did not run, or every paper failed). 'Not read today' is its own pill: it changes no other pill and lowers nothing else (D36).",
  "Illustration: the reader did not run this morning -> 'Newspapers: not read today' (NOT CHECKED).",
  "You know how complete the news check was, without it hiding the other facts.")
t("check_nse_filings", "Check: NSE filings", "today", TL,
  "Whether today's NSE exchange filings were checked for red flags.",
  "PASS = the reader task's filings step published today's filing facts and every NSE feed was read; WARN = partly checked: at least one feed failed, named in the pill (e.g. the pledge feed 'Reason For Encumbrance' or 'Financial Results'; status PARTIAL, audit A AUD-A-01); NOT CHECKED = it failed or did not run (status FAILED or MISSING), or only an earlier day's facts exist (STALE).",
  "Illustration: the results and pledge feeds failed this morning -> 'NSE filings partly checked: Financial Results, Reason For Encumbrance failed' (WARN).",
  "A red-flag check that did not run must not look clear.")
code("code_next_weekly_check", "NEXT_WEEKLY_CHECK",
     "A Monday candidate: the rank model would buy it, but this list is not a weekly check.",
     "D40 (Sir's decision 10 Dec 2026): rank-model BUY rows appear only on the lists of a weekly check - the lists whose signal close is the week's last session (the Friday evening list, the Saturday list and the Monday morning list for the Monday open). On any other day the candidate is WATCH with this code. If it still passes every rule at the next weekly check, it is listed as a BUY candidate then. The model's paper ledger buys only at the weekly check too (S5).",
     "Illustration: Wednesday's list, rank 5, every other check passed -> WATCH, NEXT_WEEKLY_CHECK.",
     "The list follows the same weekly rule the model was tested on.", learn=TL, cat="today")
code("code_surveillance_series", "SURVEILLANCE_SERIES",
     "The stock's latest bar is in series BE (trade-to-trade) or BZ, so it is not bought.",
     "Batch 6A.7: NSE moves some stocks into the BE series (every trade must be delivered) or the BZ series (surveillance). The stock is still ranked, but its BUY label becomes HOLD with this code and Today's list shows it under WATCH. As a flag it carries the series (SURVEILLANCE_SERIES BE).",
     "Illustration: a stock in the top 20 whose last bar is in series BE -> WATCH, SURVEILLANCE_SERIES.",
     "The exchange's own warning outranks the model's rank.", learn=TL, cat="today")
t("algo_too_few_events", "Too few events", "algo", "learn-algo",
  "The exit strategy fired fewer times than the minimum sample, so its average says little.",
  "An exit strategy is judged by an event study; below the activation minimum of events (engine/config/algo.json exit_min_events) its averages are shown but marked 'too few events', and it cannot pass its screen.",
  "Illustration: 41 events in the last 12 months, minimum 60 -> too few events.",
  "A small sample can look good or bad by chance.")
t("algo_exit_events", "Events (exit strategy)", "algo", "learn-algo",
  "How many times the exit strategy fired in the backtest window: its sample count.",
  "One event per stock per 20 sessions (no double counting of the same fall). The share of events after which the stock did worse than the universe is shown under it.",
  "Illustration: 1,546 events; below the universe after 54% of them.",
  "The size of the evidence behind the average.")
t("algo_exit_excess", "Mean 20-session relative return", "algo", "learn-algo",
  "On average, how the stock did in the 20 sessions after the exit signal, compared with the other eligible stocks.",
  "Forward return from the next open (or VWAP) to the close 20 sessions after the signal, minus the equal-weight mean of the same return over that day's eligible stocks. A negative number means the flagged stocks did worse. It is a price event study: no costs and no tax, because nothing is traded.",
  "Illustration: -0.32% over the last 12 months -> the flagged stocks lagged the others slightly.",
  "Shows whether an avoid signal really pointed at weaker stocks.",
  formula="mean excess = mean(stock forward return - universe forward return)")
t("algo_basis", "Basis of a number", "algo", "learn-algo",
  "Whether a number is before or after tax, and whether costs are in it.",
  "Batch 6A.5 (review C1 #2): every number on this page states its basis. Trade figures (win rate, profit factor, expectancy) and the last 12 months are after costs and before tax; CAGR, drawdown and the post-tax excess are after costs and after tax; exit strategies are price event studies without costs or tax. All strategies are compared with the same NIFTY 50 total-return index.",
  "Illustration: excess -6.89% pre-tax and a lower post-tax excess on the same window.",
  "A pre-tax and a post-tax number must never sit side by side unlabelled.")
t("algo_excess_post_tax", "Excess return after tax", "algo", "learn-algo",
  "The strategy's return after costs and tax, minus the NIFTY 50 total-return index, over the same window.",
  "excess_return_pct_post_tax: from the stats file when the run wrote it, otherwise worked out from the file's own end value after tax and its capital over exactly the benchmark window. When neither is possible it is shown as not available, never guessed. The index return has no tax deducted (an index is not taxed); the strategy's tax is the one its own trades would have paid.",
  "Illustration: a strategy ending at 1.36 times its capital after tax against an index up 49.6% -> about -13.5 points.",
  "What you would have kept, compared with simply holding the index.")

# ---------------- batch B4 (12 Dec 2026): terms B2 asked for + the paper clock (L.1) ----------------
P = "learn-performance"
t("bootstrap_range", "Realistic range (bootstrap)", "performance", P,
  "The band the model's yearly lead or lag over the Nifty 50 TRI could reasonably fall in, given how bumpy the months were.",
  "The backtest's monthly excess returns (model after tax minus the NIFTY 50 TRI) are re-drawn many times in blocks of neighbouring months (a moving-block bootstrap, so calm and stormy spells stay together); the middle 90% of the yearly results is the range shown (batch B2, B2-5). If the low end is below zero, the backtest cannot rule out that the model trails the index.",
  "Illustration: a range of -4% to +3% a year means the evidence fits a model that lags by 4 points just as well as one that leads by 3.",
  "One average hides luck; a range shows how sure (or unsure) the evidence is.",
  formula="range = 5th to 95th percentile of the re-drawn yearly excess")
t("switch_on_rule", "Switch-on rule", "performance", P,
  "The three tests the stock model must pass before the planner suggests any real money for it.",
  "D39 (Sir's decision, 10 Dec 2026). All three must hold: (1) the repaired backtest beats the NIFTY 50 TRI and the 50/50 Momentum 30 + Quality 30 blend after costs and tax, with a drawdown no worse than the blend's plus 5 points, and passes the PROVISIONAL < 10Y tier; (2) at least 24 months of untouched forward paper tracking (the paper clock) beats the index-fund tax shadow by 1.5% a year after simulated tax and is ahead in at least 5 of 8 quarters; (3) no critical bug open or fixed in the last 90 days. Until then the planner shows 0% for DIY stock picks. Sir still decides his own amounts (D13).",
  "Illustration: test 1 NOT MET (the backtest trails the index), so the page says NOT MET whatever tests 2 and 3 show.",
  "Real money only follows evidence, not hope.")
t("blend_50_50_tri", "50/50 Momentum 30 + Quality 30 TRI blend", "performance", P,
  "Half in the NIFTY200 Momentum 30 index and half in the NIFTY200 Quality 30 index, with dividends, reset to half and half every month.",
  "An index line, not a fund: 50% NIFTY200 Momentum 30 TRI + 50% NIFTY200 Quality 30 TRI from niftyindices.com, put back to 50/50 at the last common session of each calendar month; no costs and no tax (B2-4). It is the free, passive version of what the model tries to do (quality + momentum), so the model must beat it to be worth the effort.",
  "Illustration: momentum up 8% and quality up 2% in one month -> the blend is up about 5% that month.",
  "If a simple index mix does as well, the stock picker adds nothing.")
t("index_fund_shadow", "Index-fund tax shadow", "performance", P,
  "What a real index fund on the same index would have left you with after its yearly fee and your tax on selling.",
  "6A-8 (D38/D39): the matching TRI less the fund's expense ratio (charged day by day), an exit load if sold within its days, and capital-gains tax once at the end when you redeem (short or long term by holding period, rates from the tax constants). No tax while the fund holds, because the fund's own trading is not taxed in your hands. Its inputs (expense ratio and exit load of a real direct-plan index fund, from the fund company's own page) are blank until sourced; until then it shows NOT_COMPUTED, never zero.",
  "Illustration: an index up 10% with a fund fee of a fraction of a percent and tax on the gain at the end leaves you less than 10%.",
  "The fair after-cost, after-tax yardstick for a stock model.")
t("momentum30_tri", "NIFTY200 Momentum 30 TRI", "performance", P,
  "An NSE index of the 30 stocks from the Nifty 200 with the strongest recent price trend, with dividends reinvested.",
  "Total return index (TRI) published by NSE Indices (niftyindices.com); the levels are read from the file committed in engine/config/benchmarks/ (manifest with sha256). A date the file does not hold is MISSING, never filled in.",
  "Illustration: the index level rising from 100 to 112 over a year is a 12% total return.",
  "The free momentum benchmark the model's momentum half must beat.")
t("quality30_tri", "NIFTY200 Quality 30 TRI", "performance", P,
  "An NSE index of 30 high-quality Nifty 200 companies (high return on equity, low debt, steady profits), with dividends reinvested.",
  "Total return index (TRI) published by NSE Indices (niftyindices.com); the levels are read from the file committed in engine/config/benchmarks/ (manifest with sha256). A date the file does not hold is MISSING, never filled in.",
  "Illustration: the index level rising from 100 to 108 over a year is an 8% total return.",
  "The free quality benchmark the model's quality half must beat.")
t("placebo_percentile", "Placebo percentile", "performance", P,
  "Where the real model lands among 1,000 copies of itself that pick stocks at random.",
  "B2-7: the same engine is run 1,000 times with one change - the rank order is a fixed random order per stock - so regime, stops, trims, sector cap, costs and tax stay the model's own. The percentile is the share of those random runs that the real model beats. Near 50 means the ranking added nothing beyond the rules around it; a skilled model should sit near the top.",
  "Illustration: placebo percentile 20 means 80% of the random-pick copies did better than the real model.",
  "Separates skill in picking stocks from luck and from the rules around the picks.")
t("deflated_sharpe", "Deflated Sharpe ratio", "performance", P,
  "A Sharpe ratio marked down for how many versions were tried before this one.",
  "Trying many variants and keeping the best one makes a good result likely by chance. The deflated Sharpe ratio (Bailey and Lopez de Prado) gives the probability that the true Sharpe ratio is above zero after counting every trial run (B2-8, AUD-A-06: all on the same monthly-excess basis). Few months or many trials push it down.",
  "Illustration: 0.30 means about a 30% chance that the model's edge is real after counting all the versions tried.",
  "Guards against picking the luckiest of many tries.")
t("provisional_tier", "PROVISIONAL < 10Y tier", "performance", P,
  "A lower evidence grade for a backtest of 4 to 10 years, used because ten years of clean data do not exist yet.",
  "D45 / B2-6: passed when the window holds at least 4.0 years, includes a NIFTY 50 TRI rise and a fall of 15% or more, and the evidence tests (t-statistic, deflated Sharpe, placebo, bootstrap low end above 0, per-year) pass. Ten years or more is full certification. Passing the provisional tier is one part of switch-on test 1, not a green light on its own.",
  "Illustration: 4 years with one 16% fall and one rise, but a placebo percentile of 20 -> tier NOT PASSED.",
  "Short history can mislead; the tier says how much weight it can carry.")
t("step5_audit", "Independent backtest audit", "performance", P,
  "A second check of the backtest by a separate reviewer, who recomputes the numbers from the raw report.",
  "Decision 28 / the india-backtest-auditor: an independent agent recomputes yearly growth, drawdown, Sharpe, costs and financial-year tax from the report, looks for look-ahead, survivorship and cherry-picking, and returns AUDIT_CONFIRMED, AUDIT_NOT_CONFIRMED or AUDIT_BLOCKED. PENDING means it has not been done for this report yet. It is a quality score Sir reads, not a lock on his decisions.",
  "Illustration: AUDIT_CONFIRMED - the reviewer got the same numbers from the raw report.",
  "A result checked by someone else is worth more than one checked by its author.")
t("stats_stale", "STATS_STALE", "algo", "learn-algo",
  "The algo statistics are more than 10 days old, so every strategy is shown as Information only until they are run again.",
  "Batch B2 (BT-06): the weekly algo-stats job (Saturday 10:43 IST) re-runs the strategy backtests on the store. When the statistics end more than 10 calendar days before the signal date (one missed Saturday plus slack), engine/algo/live.py adds the reason STATS_STALE and no strategy shows 'Passed screen (not proven)'. Restart: GitHub -> Actions -> algo-stats -> Run workflow.",
  "Illustration: statistics ending 28 Nov on a 12 Dec list -> 14 days old -> STATS_STALE.",
  "Old statistics must not look current.")
t("paper_clock", "Paper clock", "performance", P,
  "The forward test: from a fixed start day, the model's paper ledger and the free index lines are marked every session and compared.",
  "Batch B4 (L.1, D39 test 2) with MB-3 (D112): from its start session (the first session closed after the B4 merge, recorded once and never moved) the clock marks the MODEL paper ledger's value two ways - pre-tax after costs (with NSE dividends and idle-cash T-bill interest), and after investor tax as if everything were sold at that close - next to the official NIFTY 50, Momentum 30 and Quality 30 TRI levels, the 50/50 blend, the index-fund tax shadows and the Momentum 30 + Quality 30 shadow pair that switch-on test 2 compares with. The Basis column says which line is before tax, after tax or a bare index level. A level the committed files do not hold is MISSING, never filled in. The 12-month mark is the early-warning line and the 24-month mark decides switch-on test 2 (after simulated tax) and the sunset rule.",
  "Illustration: after 3 months the model is up 2% before tax and 1.6% after tax, the shadow pair up 2.4% -> the model trails by about 1 point so far, far too early to judge.",
  "Only results on days after the rules were frozen can show real skill.")
# ---------------- MB-4: Performance page (G048, G049, G057, G047 page part, G051 page line) ----------------
t("your_execution", "Your execution (T+1 VWAP)", "performance", P,
  "The same backtest with every order filled at the next session's average price - closest to how you order during the day from the ~10:40 list.",
  "G048 (D76): the published verdict fills each order at the next session's open (B8, D24). You read the list at about 10:40 and order during market hours, so the backtest also fills the same orders at the next session's VWAP (traded value / volume of the raw bar), with the same costs, tax, stops and sell rules. It is shown beside the verdict for information; the verdict basis stays the next open. Copied from the report's execution_variants block; missing = MISSING.",
  "Illustration: next-open fills give 11.0% a year and average-price fills 10.4% - your real fills could cost about half a point a year.",
  "The fill you can actually get is the one that matters for your money.",
  formula="VWAP = traded value / traded volume of the session")
t("sortino", "Sharpe and Sortino ratios", "performance", P,
  "Return per unit of risk. Sharpe counts every up and down day as risk; Sortino counts only the down days.",
  "G057 (MB-2): both from the model's daily returns after tax, against the in-force 91-day T-bill rate, scaled to a year with the square root of 252 sessions (backtest.curve_metrics). Sortino = (average daily return x 252 - T-bill rate) / (square root of the average of the squared negative daily returns x square root of 252); it is left blank when no day was negative. A report written before MB-2 has no Sortino, so the page says so instead of working one out.",
  "Illustration: Sharpe 0.37 and Sortino 0.49 - the falls were a smaller share of the swings than the rises.",
  "A return that needs deep falls to earn is worth less than the same return earned smoothly.",
  formula="Sortino = (mean daily return x 252 - rf) / (sqrt(mean of min(r, 0)^2) x sqrt(252))")
t("per_year_returns", "Year-by-year table", "performance", P,
  "The backtest split into calendar years: the model after costs and tax, the NIFTY 50 TRI and the 50/50 blend, and the model's lead or lag in each year.",
  "G049 (B2-10): each year runs from the last close of the year before (the window's first close for the first year) to the year's last close, so the years of one line multiply back to the whole-window return (the page says if that check fails). The first and last year are PARTIAL when the data starts after 7 January or ends before 25 December (AUD-A-10); partial years are shown but are not counted as years won or lost. Excess = model minus NIFTY 50 TRI in percentage points of that year.",
  "Illustration: +22 points in one year and -24 points the next - one good year can hide a bad one in a 4-year average.",
  "An average over 4 years hides which years carried the result.")
t("last_12_months_in_sample", "Last 12 months (in-sample)", "performance", P,
  "The backtest's last 12 months shown apart - but they are NOT unseen data: the rules were chosen with them in view.",
  "BA-3 (G056): the backtest reports the window before its last 12 months and the last 12 months separately. Both parts were seen while the model and its rules were chosen, so neither is an out-of-sample test. Only the paper clock (forward tracking from a fixed start) is a real test. Older reports call the same split in_sample_vs_oos; the page reads either name and labels both halves in-sample.",
  "Illustration: 13% a year before and 4% in the last 12 months - a warning sign worth reading, not proof either way.",
  "A test on data the rules were built on can only flatter them.")
t("long_history_tri", "Long-history TRI lines", "performance", P,
  "How the NIFTY 50, Momentum 30 and Quality 30 total return indices and their 50/50 blend did over the longest history the official files give.",
  "G051: the backtest window is about 4 years; the index files from niftyindices.com can go back further. The backtest reads every TRI file of an index (overlaps must agree) and reports each index and the blend over the longest file history, for information only - the verdict still compares over the backtest window. The long files are fetched by the benchmarks-probe job and committed with their source, date and sha256 in engine/config/benchmarks/manifest.json; until they are, this line says MISSING or WAITING.",
  "Illustration: Momentum 30 at 16% a year over 15 years but 12% over the last 4 - the short window may not be typical.",
  "Four years can be a lucky or an unlucky stretch for a factor.")
t("latest_rerun", "Newer re-run", "performance", P,
  "A newer run of the same backtest, shown with its audit state: NOT AUDITED until the independent auditor has checked it, AUDIT CONFIRMED after.",
  "MB-4: the evidence table above comes from the report whose evidence file was written. When a newer run exists, its headline numbers are copied from the decision register row that recorded them and shown here with the report name, where it is kept and its audit state. Check 2 fix batch (17 Dec 2026, D122): the re-run after the look-ahead fix (AR-D30) is on the backtest-log branch and the independent india-backtest-auditor confirmed it (AUDIT CONFIRMED); it replaces the table above once backtest_evidence.py writes its evidence file.",
  "Illustration: the older table says FAIL on criteria 1, 2 and 3; the newer, audited re-run says FAIL on criterion 1 only.",
  "You should see the newest result at once, and also know it has not been checked yet.")
t("ledger_fills", "Paper-ledger fill checks", "performance", P,
  "Counts of model paper-ledger fills that needed a special rule: an out-of-date cost constant, or an exit valued across a corporate action the store has not adjusted.",
  "G063 (AUD-B-08): an exit booked when a cost or tax constant was past its valid-until date is counted (the health check shows it as an amber note). G156: an exit of a holding with an unadjusted demerger after its entry is valued at the last close before the ex-date and marked as an estimate. Both counts come from the engine (latest.json performance.paper_clock.ledger_fills). The paper ledger is the MODEL portfolio only, never your holdings.",
  "Illustration: 2 fills at an out-of-date cost constant, last on a Monday - the costs on those two days need the new dated constant.",
  "A number worked out with an old rate should be visible, not hidden.")
t("research_variants", "Research variants", "performance", P,
  "Up to five other versions of the model, written down in advance, that are tracked for research only and never change the live list.",
  "G053 (D67, approved by Jay in D82 #7): five variants V1 to V5 were registered on 16 Dec 2026 with their exact rules (NSE's exact momentum score; monthly rebalance with a 15/45 buffer; no fixed stop-loss; quality-list gate with a continuous score; alpha + low-volatility price-only). Each is marked from its own replay from its registration date (plan item RN-2): a running mark is shown as a number labelled 'research only'; NOT STARTED or MISSING shows the reason. Writing them down first stops picking the best one after the fact.",
  "Illustration: variant V3 (no fixed stop-loss) shows 1.23% research only - its own replay since registration; it changes nothing in the live list.",
  "A variant chosen after seeing the results proves nothing.")

# ---------------- DH-2 order helpers (G146, G149 info line, G150, G151 / S15), 16 Dec 2026 ----------------
t("gtt_numbers", "GTT numbers", "today", TL,
  "The exact buy limit and stop-loss trigger to type into a GTT order in your broker app for this BUY row. Display only.",
  "DH-2 (Jay's S7, D85). Buy limit = the max safe limit (see 'Safe limit price'); stop trigger = buy limit x (1 - {rule:stop_loss_from_entry_pct}%) (D22b). Both are rounded on the stock's own NSE tick for the order month (todays_list nse_tick, DH-2b): NSE sets it from the stock's close on the last trading day of the previous month with the bands of circular NSE/CMTR/67133 (a close exactly at 1,000 / 5,000 / 10,000 / 20,000 takes the lower band's tick), so it does not change when the price crosses a band during the month. The buy limit is rounded DOWN to that tick (never above the safe ceiling) and the trigger UP (never more than the rule below the buy limit); when the list has no tick for the stock they are in paise and the row says the stock's NSE tick is not known ('tick size not loaded') - your broker app may ask for the tick. Without a live price the numbers come from the previous close: 'check the live price first'. A GTT does not trail: after the trailing stop ({rule:stop_loss_from_high_pct}% below the highest close) passes the entry stop, move it up yourself. 'Copy' copies the two numbers to your clipboard only; the site never places an order or links to a broker.",
  "Illustration: previous close 100, no live price -> buy limit 102.50, stop trigger 84.05, 'check the live price first'.",
  "Typing the same two numbers the list worked out avoids a slip that would change your real risk.")
t("nse_quote_link", "NSE quote page", "today", TL,
  "A link to NSE's own quote page for the stock, so you can check the live price and chart at the source.",
  "DH-2 (Jay's S3, D85). The link is https://www.nseindia.com/get-quotes/equity?symbol=<symbol> (the symbol URL-encoded, so M&M works). It opens in a new tab when you press it; the site itself never fetches anything from NSE's website. The link format was checked on 16 Dec 2026 (D119 (9)): NSE redirects the .com address to its own .in host with the same path and symbol, and the quote page opened on a phone; the .com link stays. No link is shown for the invented SAMPLE symbols (SMPL_...).",
  "Illustration: M&M -> ...get-quotes/equity?symbol=M%26M.",
  "Checking a signal on the exchange's own page is the quickest way to see whether the price has moved since the close.")
t("chart_stop_info", "Chart stop (information only)", "today", TL,
  "A stop below the recent swing low by one ATR, shown for comparison only. The rule stop stays {rule:stop_loss_from_entry_pct}% / {rule:stop_loss_from_high_pct}% (D22b).",
  "DH-2 (Jay's S6, D85; the research setting swing_atr of RN-2 family 3). Chart stop = lowest low of the last 10 sessions minus 1 x ATR(14), and never closer than 1 x ATR below the entry. It is never used by the GTT numbers, the quantity or any rule; the ticket moves to it only if Jay adopts it after the family 3 research result. latest.json publishes daily closes only (no daily lows, no ATR), so today the line says 'not available' instead of a number.",
  "Illustration: 10-day low 100, ATR 5 -> chart stop 95; the rule stop at 18% below a 120 entry is 98.40.",
  "Shows where a chart-reader would put the stop, without letting an untested rule change your real risk.")
t("monthly_view", "Monthly view", "stock", "learn-data",
  "The chart as month-end closes instead of daily closes, with a 10-month average line when 10 complete months exist.",
  "DH-2 (Jay's S3, D85). Each point is the close of the last trading day of a month, taken from the published daily closes (about one year); a missing close is skipped; the running month is marked partial. The 10-month average uses the last 10 complete months. The 5-year high and 5 years of monthly closes need a new latest.json block for the BUY rows, so they show 'not available' until the engine publishes it.",
  "Illustration: 12 month-end closes and the running month (partial); 10-month average 245.30.",
  "A monthly chart shows the long trend without the daily noise.")

# ---------------- RN-5 MF review (G071 page, G132 overlap, G155 / Jay's S12 fund check) ----------------
MF = "learn-planner"
t("mf_review", "MF review", "planner", MF,
  "A check of each mutual fund in your holdings file: what it is, how closely it follows its index, how it did over 3 and 5 years and in market falls, and how much it overlaps your other funds.",
  "RN-5. Your MF rows (holdings.csv, type MF, id = the AMFI scheme code) are matched to the engine's NAV list (latest.json mf_navs). The weekly fund check (latest.json mf_review) is worked out by the benchmarks-weekly job every Saturday from the same MFapi.in NAV history it uses for the tracking difference and from the niftyindices.com TRI files committed in the repo. Until that job has run once with this check, the card says NOT_COMPUTED and shows no fund numbers. Your holdings and fund files stay in this browser tab.",
  "Illustration: a Momentum 30 index fund shows its tracking difference, its rolling returns, its falls next to Nifty 50's and 'CORE_HOLD'.",
  "One place to see whether each fund still does its job, with every number traceable to an official source and a date.")
t("mf_category", "Fund category", "planner", MF,
  "What kind of fund it is, from the allowed sources only.",
  "An index fund on the engine's list shows the index it tracks (engine/config/mf_watchlist.csv, checked against the AMFI scheme name every day). A fund not on the list shows 'category not known from the allowed sources': the site does not guess a category from the fund's name.",
  "Illustration: 'Index fund - NIFTY200 Quality 30'.",
  "The comparison only makes sense against the right index.")
t("tracking_difference", "1-year tracking difference", "planner", MF,
  "How far the fund's return was from its index's total return over the same year, in percentage points. Negative = the fund lagged its index.",
  "Fund NAV return minus the index TRI (total return index, dividends included) return between the same two dates about one year apart (G071). Worked out weekly from MFapi.in NAV history and the niftyindices.com TRI files. The lag is mostly the expense ratio plus cash and trading costs. A fund with less than a year of NAVs shows NEW_FUND_LT_1Y and no number. 'Rank n of m' compares the funds on the engine's list that track the same index (closest to zero is best).",
  "Illustration: fund +24.10%, index +24.75% -> tracking difference -0.65 points.",
  "Between funds on the same index, the one with the smaller lag keeps more of the index's return for you.",
  formula="fund NAV return % - index TRI return % (same two dates)")
t("rolling_return", "Rolling 3- / 5-year return", "planner", MF,
  "The yearly return over every 3-year (or 5-year) stretch of the fund's history, so one lucky or unlucky start date does not decide the picture.",
  "Jay's S12 (G155). For every NAV date that has a NAV N years earlier (the newest NAV on or before that day, at most 7 days before), the annualised return (NAV end / NAV start) ^ (365 / days) - 1. Shown: the median, the lowest and the highest, the number of windows and their dates (first window start to last window end). 'vs its index' compares each window with the index TRI on exactly the same two dates: the median gap in points and the share of windows the fund beat its index. The index line covers only the fund's own windows: the index's history before the fund's first window is not used. A fund younger than N years has no window, so it shows no number at all. A fund estimate from the index less its expense ratio waits for an allowed expense-ratio source.",
  "Illustration: median 18.2% a year, 11.0% to 27.5% over 420 windows; vs its index -0.7 points median; beat it in 0.0% of windows.",
  "Rolling windows show the range of results a holder actually got, not just one start date.",
  formula="(NAV end / NAV start) ^ (365 / days) - 1")
t("fall_capture", "Falls vs Nifty 50", "planner", MF,
  "In every Nifty 50 fall of 10% or more since the fund started: how far Nifty fell and how far the fund fell over the same days.",
  "Jay's S12 (G155). A fall = the Nifty 50 TRI closing at least 10% below its highest close (since the fund's first NAV, or since the last recovery); its peak is that high and its trough the lowest close before Nifty closes at the peak again. 'Still below the peak' = not recovered yet. The fund's change uses its NAV on the same dates (the newest NAV on or before each, at most 7 days earlier, else n/a). Capture = fund fall / Nifty fall x 100: 100% = fell as much as Nifty, above 100% = fell more.",
  "Illustration: Nifty -14.0%, fund -16.8% = 120.0% of the fall.",
  "Shows how hard a fund is hit when the market drops, which matters more than its average return when you need the money.",
  formula="capture % = fund fall % / Nifty fall % x 100")
t("fund_overlap", "Fund overlap", "planner", MF,
  "How many of the same stocks two of your funds hold.",
  "G132 / Jay's choice #19 (a) + (c). An index fund's holdings = its index's constituent list from niftyindices.com (names only: the list carries no weights). Any fund: the monthly portfolio file you load here (FileReader, never sent anywhere). An active fund with no file shows 'no allowed source' - never a guessed overlap. Stocks match on ISIN, else NSE symbol. With complete weights on both sides the weight overlap = the sum, over common stocks, of the smaller of the two weights; otherwise (no weights, or any unreadable weight) only the count of common names and their share of the smaller list.",
  "Illustration: 9 of 30 names in common = 30% of the smaller list; names only.",
  "Two funds that hold the same stocks give less spread than their names suggest.",
  formula="weight overlap = sum over common stocks of min(weight in A, weight in B)")
t("mf_guidance", "MF guidance", "planner", MF,
  "CORE_HOLD for an index fund on your D66 core (NIFTY200 Momentum 30 or Quality 30); REVIEW for everything else, with the reason.",
  "D66 (11 Dec 2026): the real-money core is a NIFTY200 Momentum 30 + NIFTY200 Quality 30 index-fund pair. Reasons: NOT_ON_ENGINE_LIST (a fund the engine does not follow), INDEX_FUND_OUTSIDE_D66_CORE (an index fund on another index, e.g. Nifty 50), NAV_NOT_IN_FILE (no NAV for the scheme code in today's file: the engine publishes NAVs only for the funds on its list, so any other fund shows this; a fund on the list is missing for a day only when its name check or fetch failed - check the code), MF_REVIEW_NOT_PUBLISHED (today's file has no MF review block, so the core check cannot be made). No reduce or stop rule has been decided, so REVIEW is never an instruction to sell; you decide.",
  "Illustration: a Nifty 50 index fund -> REVIEW, INDEX_FUND_OUTSIDE_D66_CORE.",
  "Keeps the plan you decided in front of you without inventing a sell rule you never agreed.")
t("same_index_rank", "Rank among same-index funds", "planner", MF,
  "Where this fund stands, by 1-year tracking difference, among the funds on the engine's list that track the same index.",
  "Only funds with a computed tracking difference count; rank 1 has the difference closest to zero (or above it). The gap to the best is in percentage points. The expense ratio itself is not shown: there is no allowed source for it yet.",
  "Illustration: rank 3 of 8 on NIFTY200 Momentum 30; the best is 0.25 points better.",
  "Picks out a cheaper or better-run fund on the same index without guessing its fees.")
t("mf_portfolio_file", "Fund portfolio file", "planner", MF,
  "A CSV you make from a fund's monthly portfolio sheet, so the site can work out overlap for that fund. It stays in this browser.",
  "Pick the fund first, then the file. Columns: an ISIN column (ISIN, ISIN Code) or an NSE symbol column (Symbol), optional name, optional weight (% to NAV, weight). Lines with no valid ISIN or symbol (cash, TREPS, net receivables) are skipped and counted; the same stock on two lines is added up. A weight is read only as a plain number from 0 to 100 (an optional % sign): a cell like '-', 'NIL', blank or '1,2' is unreadable - the holding is kept, the file shows 'weights incomplete' and its overlap uses names only, never a weight total from part of the list. Weights adding up to outside 50-101% (for example a sheet in fractions) are flagged. Files over 2 MB are not read. The file is read with FileReader in this tab only - never uploaded, never stored - and is forgotten when you press 'Forget my files' or close the tab.",
  "Illustration: Name of the Instrument,ISIN Code,% to NAV / Sample Ltd,INE000A01011,4.5",
  "Overlap for an active fund needs its holdings, and only you have that file; it never needs to leave your device.")

# ---------------- DH-5 portfolio check (G152, G180, G205; Jay's S9 / S15, D85; D119 (4)-(5)) ----------------
t("portfolio_check", "Portfolio check", "today", TL,
  "Warnings on today's BUY picks against your own portfolio: your caps, several names on one driver, picks already inside your funds, and whether the BUY tickets together fit your money.",
  "Jay's S9 (D85, gap G152) with G180 and G205. Worked out in this tab from latest.json and your own files (holdings.csv, user_profile.json); nothing is sent anywhere and the site never places an order (AD8). The caps, same-driver and fund lines are warnings only: they never block, size or reorder a BUY. Only the tickets' sum can lower a quantity, so the tickets fit inside your stock-model capital or your free cash. While switch-on is not met (D39) no BUY has a quantity, so the sum and the rupee caps on the picks are not worked out; the name checks still show.",
  "Illustration: 'Same driver: 3 names on one driver (sector Financial Services): BUY SMPL_ZETA, SMPL_COVE + your SMPL_X'.",
  "A good pick can still be a bad buy for you if it piles more money onto what you already own.")
t("tickets_sum", "BUY tickets together", "today", TL,
  "What all of today's BUY tickets add up to, as a % of the stock-model capital, cut to fit when they pass it.",
  "G205 (Check 2 issue AR-W20). Each BUY quantity is sized by risk on the FULL capital (S15: {rule:stop_loss_from_entry_pct}% stop, 1% risk = about 5.5% of capital a ticket), so 20 tickets can add up to about 111%. Budget = the stock-model capital, or your free cash when that is lower. In rank order (best first) a ticket is kept while it fits; the first that does not fit is cut to the whole shares the rest buys; every later ticket gets 0 - the higher-ranked picks use the money. The BUY row, its order ticket and this line always show the same quantity, with the reason.",
  "Illustration: 20 tickets x 5.55% = 111% of Rs 10,00,000 -> 18 kept, the 19th cut to 10 shares, the 20th none: 100%.",
  "Without the sum, following every ticket would need more money than you set aside.",
  formula="kept while running total + quantity x buy limit <= budget; budget = min(capital, free cash)")
t("free_cash", "Free cash", "today", TL,
  "The cash you have for new buys, from your profile, with its date. Optional.",
  "G180 (D119 (5)). user_profile.json \"free_cash\": {\"inr\": <rupees>, \"asof\": \"YYYY-MM-DD\"}. When it is below the stock-model capital it is the budget for the BUY tickets together (and caps each ticket: the row then names 'your free cash'). Not set -> the capital alone. Set but unreadable - no date, a date after today, negative, text, or a bare number without its date - is INVALID: not used, and the BUY tickets show no quantity until you fix it (fail closed, as for a cap set to 0). Older than 3 days is STALE: still used (it can only lower a quantity), with a warning to update it. It budgets Today's model BUY tickets only: Algo Lab tickets (algo.capital_inr) draw on the same broker cash and are not in this budget.",
  "Illustration: free_cash {inr 100000, asof 2026-12-16} -> the tickets together stay within Rs 1,00,000.",
  "Tickets you cannot pay for are not a plan.")
t("your_caps", "Your caps", "today", TL,
  "Your own limits per stock and per sector, as a % of the stock-model capital - the same base the BUY quantities are sized on. Warnings only.",
  "Profile caps.max_stock_pct (DH-2, D119 (4); it also caps each risk-sized ticket, with the D22d {rule:trim_above_weight_pct}% trim level) and caps.max_sector_pct (DH-5), each optional. One base everywhere (lead ruling I1, 17 Dec 2026): the stock-model capital the planner gives from your profile, so a ticket sized to your cap is never called a breach. A stock or an NSE sector (latest.json 'sector') whose held + bought rupees pass the cap is listed; one above it before any buy is marked 'already'. Your whole portfolio after the buys (the D22d weight base: stocks + equity funds, at market value, else at cost, + the tickets) is shown as information only - your largest stock and sector there - never as a cap breach. A cap set to 0 or text is INVALID and not checked. Equity funds' own sectors are not known, so a sector's rupees cover your stocks only.",
  "Illustration: sector cap 30%: Financial Services held Rs 1,00,000 + BUY Rs 50,000 = 37.5% of a Rs 4,00,000 stock-model capital - above your cap.",
  "Your own limits, checked before you place the order rather than after.")
t("same_driver", "Same driver", "today", TL,
  "Three or more of your stocks and today's BUY picks in one NSE sector - one sector event can move them all together.",
  "S9 (G152). Driver = the stock's NSE sector exactly as latest.json publishes it ('sector' on the BUY row and on the engine's row for your holding; the NSE Indices sector level). A warning shows when 3 or more different names - your holdings plus today's picks - share a sector and at least one is a pick; a stock you hold and that is also a pick counts once. 3 is the engine's own case-against setting (check 8, D111 (4)). A driver that crosses sectors (crude oil, interest rates, consumer spending) needs a reviewed driver map that is not built yet; until then the sector is the driver.",
  "Illustration: 2 Power stocks you hold + 1 Power BUY pick = 3 names on one driver.",
  "Spread across names is not spread across risks when the names share one cause.")
t("pick_fund_overlap", "Picks inside your funds", "today", TL,
  "Whether a BUY pick is already inside an equity fund you hold, so buying it adds to what you own through the fund.",
  "S9 (G152), using the fund lists of the MF review (G132): an index fund's holdings = its index's committed niftyindices constituent list (names only, so the weight is not known); any fund = the portfolio file you load on the Planner (with weights when the file has them). A fund without a list is named with the reason - for example 'NIFTY200 Momentum 30 list not loaded' (its constituent list is not in the repo yet) - and never guessed. Matching is on the NSE symbol (the BUY rows carry no ISIN, and there is no ISIN-to-symbol list for the universe): a portfolio file whose rows have only an ISIN is 'not checked' for those rows, and the card says 'none' only when every fund was fully checked.",
  "Illustration: 'SMPL_ALPHA is already in your fund Sample Quality Fund (NIFTY200 Quality 30 list of 2026-12-04; weight not known - names only)'.",
  "A fund already holds the stock for you; buying it again raises your stake in that one company.")

# ---------------- SW-3a (17 Dec 2026): terms for the SW-1 / SW-2 / NR-2 / DH-2b / DH-3 blocks and G221 ----------------
t("switch_on", "Switch-on status (D39)", "planner", "learn-planner",
  "Whether the stock model may get real money yet. Until it says MET, real money in single stocks stays at 0%.",
  "latest.json switch_on (SW-2, G070; D39, D66). The engine re-checks the three tests of the switch-on rule every run: (1) the repaired backtest beats the NIFTY 50 TRI and the Momentum 30 + Quality 30 blend after costs and tax; (2) 24 months of the forward paper clock beat the index-fund tax shadow; (3) no critical bug in the trailing 90 days at that mark. Each test is MET, NOT_MET or TOO_EARLY; the block is MET only when all three are MET (fail closed: missing or unreadable counts as not met). While it is not MET the Planner puts the stock-model money in the factor index funds instead, and the BUY tickets show no quantity.",
  "Illustration: test 1 NOT_MET, tests 2 and 3 TOO_EARLY -> NOT_MET: 0% real money in single stocks.",
  "Real money follows proof, not hope: the model must beat simple index funds first.")
t("live_prices", "Live prices (market hours)", "today", TL,
  "Prices the morning run took from NSE during market hours, so sell and trim tickets can show a limit near the real price.",
  "latest.json live_prices (SW-2, G074; D115 (6)-(7)). Only when the list is published in market hours, the engine takes one snapshot of the universe from the NSE cm-market MCP (cm_get_equity_stocks, else cm_get_stock_quote for single rows). Only fresh quotes are kept; each has its time. Status CHECKED (all read), PARTIAL (some missing) or NOT_APPLICABLE (published outside market hours: no prices). A stock without a fresh quote shows no live limit - never yesterday's close passed off as live.",
  "Illustration: published 10:38 IST, status PARTIAL - 480 of 500 quotes fresh; a holding without a quote shows 'no live price'.",
  "A sell limit far from the real price either does not fill or sells too cheap.")
t("peak_staircase", "Highest close since your buy (staircase)", "portfolio", "learn-sells",
  "A compact record of each stock's highest closes over the whole price store, used for the 20%-from-the-high stop.",
  "latest.json peak_staircase (SW-2, G073; D22b, D115 (1)-(4)). For every stock the engine keeps the closes that were higher than every later close (the 'steps' of a staircase), with dividend and rights factors applied. The highest close since your buy date is then read from the first step on or after that date, even when the peak is older than the published year of daily closes. A series with a flagged corporate action starts at that event; before it the site says 'check cost basis' instead of guessing.",
  "Illustration: bought 3 years ago; the peak 2 years ago is older than the published year -> the staircase still finds it, so the 20%-from-high stop is measured from it.",
  "A trailing stop measured from a too-short history misses older peaks and fires too late.",
  formula="highest close since buy = the first staircase step dated on or after the buy date")
t("price_history_file", "Price history file (price_history.json)", "portfolio", "learn-sells",
  "The year of daily closes the site uses for charts and the 20%-from-the-high stop; it comes in its own file next to today's list.",
  "data/price_history.json (SW-3d, G082 part 2; D129 (6)). The daily run writes it in the same run as latest.json, which no longer carries a copy (about 1 MB smaller). The site uses it only when both files have the same data date AND the same written time; a missing file, a file of another run or a broken one means 'price history not available' with the reason - never an older history beside a newer list. The 20%-from-high stop can still use the peak staircase in latest.json.",
  "Illustration: the page loaded while the new list was being deployed -> 'price history is from another run'; reload a minute later and it pairs again.",
  "An old year of closes beside a new list would put the trailing stop in the wrong place.")
code("code_new_quality_snapshot_pending_review", "NEW_QUALITY_SNAPSHOT_PENDING_REVIEW",
     "NSE Indices published changed quality lists; the engine keeps using the last reviewed copy until the new one is reviewed.",
     "SW-2 (G040, ST8-4; D115). The evening market-data job saves the newest quality-list files. When their bytes differ from the reviewed copy in engine/config/quality_lists/, the new snapshot is pending review: Claude opens a copy PR, and merging it is the review. Until then the ranks use the reviewed copy - nothing changes silently.",
     "Illustration: the March review changed two names in the Quality 30 list -> this note shows until the copy PR is merged.",
     "Half of the rank comes from these lists; a changed list is checked by a person before it moves ranks.")
code("code_quality_snapshot_unreviewed", "QUALITY_SNAPSHOT_UNREVIEWED",
     "The reviewed quality lists went stale, so the engine is using the newer, not-yet-reviewed copy that passed its checks.",
     "SW-2 fallback (ST7-10; D115). When the reviewed snapshot is stale or missing and the newest pending one passes its file checks and is fresh, the engine uses it with this note rather than giving every stock INSUFFICIENT_DATA. Staleness still counts from the latest verification. The health record asks for the review.",
     "Illustration: the reviewed copy is past its staleness limit; the new one is 2 days old and checked -> ranks use it, marked unreviewed.",
     "Better a checked, labelled newer list than no quality score at all - but you should know it was not reviewed yet.")
t("filing_match", "News vs NSE filings", "stock", "learn-experts",
  "Whether an NSE filing of the same company backs up a news item: MATCH, RELATED or NONE.",
  "NR-2 (G019; D118). Each newspaper red flag and company-news item is checked against the NSE exchange filings of the same stock from 3 days before to 1 day after the news date. MATCH = a filing of the same event type; RELATED = another filing of the stock in that window; NONE = nothing, with the reason (filings missing, not current yet, none in the window, or the item has no date or symbol). The filing's link is shown so you can read it. Evidence only: it never changes a red-flag level, a label or an action.",
  "Illustration: a paper reports an auditor resignation; an NSE filing of type 'auditor change' the day before -> MATCH, with its link.",
  "A filing is the company's own word to the exchange; a news story with a matching filing is easier to trust.")
t("case_against_events", "Board-meeting record (case-against check 2)", "today", TL,
  "The NSE board-meeting dates the case against reads to warn about results within 5 sessions.",
  "pipeline_status.sources.case_against_events (NR-2, G173; D118). Dated results and board-meeting events from the NSE Board Meetings feed, fetched by the runner onto branch filings-facts. Status ok, partial or failed, with the dates it covers. When it failed or does not cover the next 5 sessions, check 2 of the case against is listed under 'Not checked today' with that reason - never assumed clear.",
  "Illustration: covers to 24 Dec; a BUY with a board meeting on 21 Dec -> 'Results soon'.",
  "Results can move a price sharply; you should know before you buy.")
t("case_against_fault", "Case against: not checked today", "today", TL,
  "The case-against step itself failed today, so the BUY rows named have no case-against lines - not because there is no risk.",
  "G221 (Jay's yes, 17 Dec 2026; D111, D124). The case against is display only, so a fault in it never stops the list; the engine then writes todays_list.case_against_fault: CONTEXT_FAILED (no BUY row was checked) or ROW_FAILED (only the rows named), the error's class name and a fixed note. The list, its labels and its order are unchanged. Look at the stock yourself before ordering.",
  "Illustration: 'Case against: not checked today - the step faulted before any BUY row was checked'.",
  "A missing warning must never look like a clean bill of health.")
t("model_cash_income", "Model cash income", "performance", "learn-performance",
  "Dividends and the idle-cash yield the model's paper ledger counts, and any it could not count.",
  "pipeline_status.sources.paper_ledger.model_cash_income (G041, D112; shown since SW-3c, G213): NSE DIVIDEND rows per raw share held on the ex-date, and the in-force 91-day T-bill yield on idle cash. A held stock's dividend row with no readable amount is NOT counted and is named (DIVIDEND_AMOUNT_UNPARSED:<symbol>, unparsed_count); INCOME_ERROR means the income step failed in that run. Missing data shows as missing (rule 2).",
  "Illustration: '2 held-stock dividend row(s) had no readable amount, so they are not counted: SYN_R1, SYN_R2'.",
  "An uncounted dividend makes the model look worse than it was; the flag says so instead of hiding it.")
t("lows_10", "Last 10 daily lows", "today", TL,
  "The stock's lowest prices of the last 10 sessions, used for a research stop below recent lows.",
  "todays_list.buy[].lows_10 (DH-2b, G149; D119, D124). The last 10 split/bonus-adjusted daily lows up to the signal close, oldest first. With atr14 they give a research stop: min(lowest of the 10 lows - ATR, entry - ATR), shown beside the D22b stop and never replacing it. Absent with a reason when the store could not give them.",
  "Illustration: lows 96-101, ATR 3, entry 102 -> research stop = min(96 - 3, 102 - 3) = 93.",
  "A stop just under recent lows is less likely to be hit by normal day-to-day noise.",
  formula="research stop = min(min(lows_10) - atr14, entry - atr14)")
t("atr14", "ATR(14) of the BUY row", "today", TL,
  "How far the stock usually moves in a day, averaged over 14 sessions.",
  "todays_list.buy[].atr14 (DH-2b, G149; D124). Wilder's average true range over 14 split/bonus-adjusted sessions up to the signal close (the same code as backtest family 3). Used for the research stop with lows_10; display only.",
  "Illustration: ATR 3.2 on a 100 stock - a typical day moves about 3%.",
  "A stop closer than one ATR is often hit by ordinary noise.")
t("nse_tick", "NSE tick size", "today", TL,
  "The smallest price step NSE accepts for this stock this month. The ticket's limit is rounded to it.",
  "todays_list.buy[].nse_tick (DH-2b, G150; NSE circular NSE/CMTR/67133; D124). NSE sets each stock's tick for a month from its RAW close on the last trading day of the previous month, with the bands in tax_constants.values.nse_tick_size. The site rounds the ticket's limit on this tick only within its own month; in another month it shows the limit unrounded with a note, never a guessed tick.",
  "Illustration: tick 0.05 -> a limit of 101.53 becomes 101.55 for a buy.",
  "An order at a price off the tick is rejected by the exchange.")
t("month_end_closes", "5-year monthly closes", "today", TL,
  "The last close of each month for up to 5 years, for the BUY rows - the long view and the 5-year high.",
  "latest.json month_end_closes (DH-2b, G146; D124). For each BUY row the engine publishes the split/bonus-adjusted close of each month's last trading day, up to 60 months. A stock whose corporate actions are not verified, or whose price source failed, is listed under skipped with the reason; an unadjusted demerger starts the series at that date. Never filled in.",
  "Illustration: 60 monthly closes from Dec 2021; the 5-year high was in Sep 2024.",
  "A pick near a 5-year high and one far below it carry different risks.")
t("sector_trend", "Sector trend", "today", TL,
  "Whether the stock's NSE sector is rising, flat or falling - a falling sector marks the pick 'sector against'.",
  "todays_list.buy[].sector_trend (DH-3, G166, Jay's S16; D85, D120). The sector's NSE index (or for an industry without one, the median of its stocks, PROXY) is compared with its 50-session average: FALLING = below a falling average (lower than 20 sessions earlier); UP = above a rising one; FLAT = anything else; SHORT_HISTORY or NO_DATA when there is not enough data on the signal close. Display only: it never changes a label.",
  "Illustration: Nifty Auto below its 50-day average, and that average lower than 20 sessions ago -> FALLING, 'sector against'.",
  "Buying against a falling sector means swimming against the tide.")

# ---------------- DH-4 setup grade (G167, Jay's S17; D85) ----------------
t("setup_grade", "Setup grade", "today", TL,
  "A quick quality grade of each BUY setup - A+, B or WATCH - from five fixed checks. Information only: it never changes the list.",
  "todays_list.buy[].setup_grade (DH-4, G167, Jay's S17; D85). Five checks, each PASS, WEAK or MISSING: (1) trend clean - the monthly trend is not a long downtrend and the close is above its 200-day average; (2) sector aligned - the sector trend is UP or FLAT (FALLING is weak; short history or no data is missing); (3) not stretched far above the 50-day average (case-against check 3); (4) no results or board meeting within 5 sessions (check 2); (5) volatility not in the top fifth of the universe (check 4). A+ = all five pass; B = exactly one weak or missing; WATCH = two or more. A missing check never counts as a pass. The grade never removes, reorders or resizes a BUY row and never changes the model's paper orders. Halving a B quantity on your ticket (and no quantity for WATCH) waits for 60+ closed trades per grade and your yes; until then the ticket shows the grade beside the normal quantity.",
  "Illustration: a pick whose sector index is falling and whose other four checks pass -> grade B (weak: sector).",
  "Two setups can have the same rank and very different odds; the grade shows which checks are not lined up.")
t("grade_incomplete", "Grade INCOMPLETE", "today", TL,
  "The grade could not be worked out today because a data source was down for the whole list - not because the stock looks weak.",
  "DH-4 (G167; D85 choice 2): when a check is missing because its source is down for every pick (for example the sector index data, the board-meeting record or the price statistics did not arrive), every pick shows 'INCOMPLETE - <check> data missing' instead of a grade, so an outage never turns the whole list into WATCH by itself. A row whose grading step failed shows 'INCOMPLETE - not graded today' with the reason. The BUY row itself is unchanged.",
  "Illustration: the sector index data did not arrive tonight -> every pick shows 'INCOMPLETE - sector data missing'.",
  "A missing data feed is a gap to fix, not a reason to stop buying.")
t("setup_grade_split", "Setup grade split", "performance", P,
  "Results of past picks kept apart by their grade - A+, B and WATCH - after all costs, to see if the grade really separates better setups.",
  "DH-4 (G167, Jay's S17; D85 choice 1). For each grade: closed trades, win rate, average net return and profit factor, all after costs. Two sources: the history replay of the backtest's buys (checks 1, 2, 3 and 5 replayed with no look-ahead; check 4 has no history of results dates) and the model paper ledger's own closed trades (tagged since DH-4). Fewer than 30 closed trades in a grade says 'too few trades'. Halving B quantities on tickets is proposed only when A+ and B each have 60+ closed trades, and only with your yes.",
  "Illustration: A+ 64 trades, win rate 41%, profit factor 1.5; B 61 trades, win rate 32%, profit factor 1.1 -> the halving proposal line appears; nothing changes until you say yes.",
  "A grade is only worth acting on if the record shows it separates winners from losers.")
t("sector_against_variants", "Sector-against variants (family 8)", "performance", P,
  "A research comparison of three ways to treat a pick whose sector is falling: take it at full size, take half, or skip it.",
  "DH-4 (S16 part 5, G166; D85). The same backtest run three times, identical except for buys whose sector index (or PROXY) was below a falling 50-day average on the signal day, worked out only from index bars up to that day: 'ignore' = the model as it is (full size), 'half' = half the usual position value, 'skip' = not bought (the next candidate gets the slot). After all costs; every run counts as a trial in the deflated Sharpe. Research only: the live list never changes from it.",
  "Illustration: ignore 12.1%, half 12.4%, skip 11.8% a year after costs over the same window -> no clear gain from treating falling sectors differently.",
  "Testing a rule in advance on history shows whether it would have helped before it touches real money.")

json.dump({"_about": "Glossary for website v4. Every data-term attribute on the site must have an entry here (engine/tests/test_website_v4.py). Examples are illustrations, never real figures. Tax and cost rates are never typed here: {tax:<key>} placeholders are filled from latest.json tax_constants (engine/config/costs_tax.json) or show 'not available'; {rule:<key>} from latest.json sell_rules.",
           "terms": G}, open(__import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "glossary.json", "w"), indent=1, ensure_ascii=True)
print(len(G))
