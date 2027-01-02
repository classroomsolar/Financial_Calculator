/* app.js - MarketMind v4: four simple screens (Today, My money, Check a stock, More; UI-1, D189-D193) and, behind a tap,
 * every full page (Planner, Rankings, Algo Lab, Experts & Market, Performance, Learn). Vanilla JS, no libraries, no outside requests.
 *
 * Data: website/data/latest.json (real; the engine writes schema 2.1 since Step 3) +
 * website/data/sample_latest_2_1.json (SAMPLE). Auto mode: once the real file has loaded, EVERY section
 * comes from it; a section it lacks shows "not available today" with the reason, never SAMPLE text
 * (audit 9 Dec 2026, WEB-05). SAMPLE data is shown only in Sample-only mode, when no real file loads at
 * all, or for the fictional SMPL_ holdings of the "Load SAMPLE files" button (labelled).
 * latest.json (about 4 MB with all companies, 0.4 MB on the line) is fetched asynchronously and parsed after the first paint. Its second
 * part, data/latest_part2.json, the price history, data/price_history.json, and the SAMPLE file are read only when they are needed (G400).
 * Private files (holdings.csv, user_profile.json) enter only via <input type=file> + FileReader
 * and live in the closure below; no upload. Two things only, the holdings file and "Money for stocks", may also be kept in this
 * browser when Jay switches it on (D194): every read and write of that is in the one MEMORY block. Maths lives in wealth_core.js.
 */
(function () {
  'use strict';
  var W = window.WealthCore, G = window.GrowwFiles, HELP = window.MMHelp;
  var S = { real: null, realErr: null, side: {}, sample: null, runStatus: null, mode: 'auto', holdings: [], holdErrors: [], holdSkipped: [], holdNotRead: [], openRows: null, mfPortfolios: {}, journal: [], journalRows: {}, journalUnsaved: 0, journalNote: '', ownMoney: null, ownMoneyErr: null, terGrowth: '', profile: null, holdingsAsOf: null, backedUp: false, chartView: 'daily', box: null, boxDate: null, boxErr: '', boxTyping: false, askMoney: false, remember: false, memNote: null, kept: { file: null, money: null }, own: null, hadFile: false,
    refreshErr: null, filesOrigin: null, profileOrigin: null, rankSort: { key: 'rank', dir: 1 }, page: 'today', stock: null, load: {}, algoMaxPositions: null };
  var PAGES = [['today', 'Today'], ['portfolio', 'My money'], ['planner', 'Planner'], ['rankings', 'Rankings'],
    ['algo', 'Algo Lab'], ['stock', 'Check a stock'], ['experts', 'Experts & Market'], ['performance', 'Performance'], ['learn', 'Learn'], ['more', 'More']];
  // D189: the menu entry a page belongs to (a page that is not named here is its own entry)
  var MENU_OF = { planner: 'portfolio', rankings: 'more', algo: 'more', experts: 'more', performance: 'more', learn: 'more' };
  // Literal term keys for values that come from data (kept literal so tests can check the glossary).
  var ACTION_TERM = { SELL: 'action_sell', BUY: 'action_buy', TRIM: 'action_trim', WATCH: 'action_watch' };
  var DECISION_TERM = { BUY: 'decision_buy', HOLD: 'decision_hold', AVOID: 'decision_avoid', INSUFFICIENT_DATA: 'decision_insufficient' };
  var TRIAGE_TERM = { EXIT_HARVEST: 'exit_harvest', TURNAROUND_HOLD: 'turnaround_hold', NEEDS_DATA: 'needs_data', REVIEW_MANUALLY: 'review_manually', NOT_TRIGGERED: 'not_triggered', WATCH: 'cost_basis_check' };
  var ALERT_TERM = { RED_FLAG_CONFIRMED: 'red_flag_confirmed', RED_FLAG_SUSPECTED: 'red_flag_suspected', STOP_LOSS_ENTRY: 'stop_loss_entry', STOP_LOSS_TRAIL: 'stop_loss_trailing', RANK_EXIT: 'rank_exit', RANK_EXIT_PENDING: 'rank_exit_pending', RANK_EXIT_ASK_DATE: 'rank_exit', RANK_EXIT_DELAYED_FOR_LTCG: 'ltcg_delay', TRIM: 'trim_rule', TRIM_BELOW_ONE_SHARE: 'trim_rule', TRIM_BELOW_MIN_ORDER: 'trim_rule', TRIM_NOT_CHECKED: 'trim_rule', NEEDS_DATA: 'needs_data', NOT_IN_MODEL_DATA: 'needs_data', PROFIT_ALERT: 'profit_alert', PROFIT_REVIEW: 'profit_review', TRIM_PER_STOCK: 'trim_per_stock', COST_BASIS_CHECK: 'cost_basis_check', COST_BASIS_AS_BROKER: 'cost_basis_convention',
    ALGO_EXIT: 'alert_algo_exit', ALGO_EXIT_INFO: 'alert_algo_exit_info', ALGO_EXIT_NOT_CHECKED: 'algo_exit_not_checked', ALGO_STOPPED: 'alert_algo_closed', ALGO_TARGET_HIT: 'alert_algo_closed', ALGO_EXITED: 'alert_algo_closed', ALGO_EXPIRED: 'alert_algo_closed',
    NEWS_NEGATIVE: 'alert_news_negative', DEMERGER_CHECK: 'alert_demerger_check', CASH_EVENT_CHECK: 'alert_cash_event_check', PRICE_JUMP_CHECK: 'alert_price_jump', CASH_FACTOR_NO_BUY_DATE: 'alert_cash_factor_no_buy_date', TRIAGE_REVIEW: 'alert_triage_review', PRICE_MISSING: 'needs_data', TRAIL_PARTLY_CHECKED: 'trail_partial', OUTSIDE_LIST: 'outside_list', FILE_BEFORE_PRICES: 'outside_list', SURVEILLANCE_SERIES_OUTSIDE: 'code_surveillance_series' };
  // Today's list (W7, audit batch 5): literal term keys (the glossary test reads these maps).
  // Batch 6A.4: the "Checks passed" pills (todays_list rows[].checks; holdings: W.checksPassed in this tab).
  var CHECK_TERM = { RANK: 'check_rank', REGIME: 'check_regime', RED_FLAGS: 'check_red_flags', DATA: 'check_data', LIQUIDITY_SERIES: 'check_liquidity_series',
    LIVE_PRICE: 'check_live_price', NEWSPAPERS: 'check_newspapers', NSE_FILINGS: 'check_nse_filings' };
  var VERDICT_TERM = { SELL: 'verdict_sell', TRIM: 'verdict_trim', WATCH: 'verdict_watch', BUY: 'verdict_buy', HOLD: 'verdict_hold', NOT_RATED: 'verdict_not_rated' };
  var TLSTATUS_TERM = { FINAL: 'final_list', PROVISIONAL: 'provisional_list' };
  var NEWS_TERM = { POSITIVE: 'news_positive', NEGATIVE: 'news_negative', NEUTRAL: 'news_neutral', MISSING: 'news_missing', READ: 'news_status', PARTIAL: 'news_status' };
  var LAYER_TERM = { QUANT: 'layer_quant' };
  var FLAG_TERM = { SUSPECTED: 'red_flag_suspected', CONFIRMED: 'red_flag_confirmed' };
  var REGIME_TERM = { RISK_ON: 'regime_risk_on', RISK_OFF: 'regime_risk_off', UNKNOWN: 'regime' };
  var PAPER_TERM = { FE: 'paper_fe', ET: 'paper_et', Mint: 'paper_mint', BS: 'paper_bs' };
  var RULE_TERM = { DATA: 'rule_data' };
  // Engine 2.1 reason codes (contract watchlist.reasons x-known-codes) and engine no-new-buy reasons.
  var CODE_TERM = { COMPLETENESS_GATE: 'completeness_gate',
    // RN-5 MF review guidance reasons (one help entry explains them all)
    NAV_NOT_IN_FILE: 'mf_guidance', NOT_ON_ENGINE_LIST: 'mf_guidance', INDEX_FUND_OUTSIDE_D66_CORE: 'mf_guidance', MF_REVIEW_NOT_PUBLISHED: 'mf_guidance', BETTER_FUND_SAME_INDEX: 'mf_guidance', TWO_FUNDS_SAME_INDEX: 'mf_guidance', PLEDGE_GATE: 'pledge_gate', QUALITY_LISTS_STALE: 'code_quality_lists_stale',
    QUALITY_LISTS_MISSING: 'code_quality_lists_missing', QUALITY_FIGURES_MISSING: 'code_quality_figures_missing', QUALITY_FIGURES_OLD: 'code_quality_figures_old', QUALITY_TOO_FEW_YEARS: 'code_quality_too_few_years', QUALITY_LENDER_NOT_KNOWN: 'code_quality_lender_not_known', SECTOR_MODEL_MISSING: 'code_sector_model_missing', PEER_GROUP_TOO_SMALL: 'code_peer_group_too_small',
    BELOW_OWN_EMA200: 'code_below_own_ema200', NEWS_VETO_REVIEW_REQUIRED: 'code_news_veto_review_required', REGIME_NO_NEW_BUYS: 'code_regime_no_new_buys',
    REGIME_UNKNOWN_NO_NEW_BUYS: 'code_regime_unknown_no_new_buys', UNIVERSE_TOO_SMALL: 'code_universe_too_small', DEMERGER_UNADJUSTED_REVIEW: 'code_demerger_unadjusted_review',
    STALE_DATA_NO_NEW_BUYS: 'code_stale_data_no_new_buys', PAUSED_NO_NEW_BUYS: 'code_paused_no_new_buys', RED_FLAG_CHECK_INCOMPLETE: 'code_red_flag_check_incomplete',
    LEDGER_INVALID: 'code_ledger_invalid', LIQUIDITY_BOTTOM_10PCT: 'code_liquidity_bottom_10pct', BELOW_TRADING_LIMIT: 'code_below_trading_limit', LIQUIDITY_DATA_MISSING: 'code_liquidity_data_missing',
    PRICE_SOURCE_FAILED: 'code_price_source_failed', CORPORATE_ACTIONS_UNVERIFIED: 'code_corporate_actions_unverified', STALE_PRICES: 'code_stale_prices',
    PRICE_GAPS_IN_LOOKBACK: 'code_price_gaps_in_lookback', LENDER_TYPE_UNRESOLVED: 'code_lender_type_unresolved',
    NEWS_UNAVAILABLE: 'code_news_unavailable', FUNDAMENTALS_STALE: 'code_fundamentals_stale', SOURCE_SERIES_COLLISION: 'code_source_series_collision',
    PAUSED: 'kill_switch', STALE_DATA: 'stale_data', REGIME_RISK_OFF: 'regime_risk_off', REGIME_UNKNOWN: 'regime', STORE_INCOMPLETE: 'code_store_incomplete', STORE_NOT_VERIFIED: 'code_store_not_verified',
    // blocking codes of Today's list (engine/decision/todays_list.py)
    RED_FLAG_SUSPECTED: 'red_flag_suspected', RED_FLAG_CONFIRMED: 'red_flag_confirmed', QUANT_NOT_BUY: 'code_quant_not_buy',
    NOT_IN_UNIVERSE: 'code_not_in_universe', INSUFFICIENT_DATA: 'decision_insufficient', NO_NEW_BUYS: 'no_new_buys', ALGO_EXIT_ACTIVE: 'code_algo_exit_active',
    // D196 (BL-2): the six points that take a Buy away
    RESULTS_SOON: 'code_results_soon', STRETCHED: 'code_stretched', HIGH_VOLATILITY: 'code_high_volatility', NEGATIVE_NEWS: 'code_negative_news', SECTOR_AGAINST: 'code_sector_against', MOMENTUM_ONLY: 'code_momentum_only',
    SURVEILLANCE_SERIES: 'code_surveillance_series', PRICE_MOVED_TOO_FAR: 'code_price_moved_too_far',
    // B2-3: G034 residual gate, G141 universe change
    CA_RESIDUAL_REVIEW: 'code_ca_residual_review', UNIVERSE_REMOVED_PENDING_REVIEW: 'code_universe_removed_pending_review' };
  // Flag codes that carry a number, date or type (contract watchlist.flags x-known-patterns): matched by prefix.
  var CODE_PREFIX_TERM = { 'ADVERSE_EVENT:': 'code_adverse_event', 'PRICE_GAPS_': 'code_price_gaps_n_of_m', 'LIQUIDITY_RANK_': 'code_liquidity_rank',
    'SCORECARD_TILT_': 'code_scorecard_tilt', 'DEMERGER_UNADJUSTED_REVIEW': 'code_demerger_unadjusted_review', 'SURVEILLANCE_SERIES': 'code_surveillance_series',
    'HOLIDAY_LIST_MISSING_': 'code_holiday_list_missing', 'CONSTANT_OUT_OF_DATE': 'code_constant_out_of_date', 'SESSION_': 'code_session_check',
    'CA_RESIDUAL_REVIEW': 'code_ca_residual_review', 'UNADJUSTED_CASH_EVENT': 'code_unadjusted_cash_event', 'DEMERGER_ADJUSTED': 'code_demerger_adjusted', 'DEMERGER_UNADJUSTED_OLD': 'code_demerger_unadjusted_old',
    'CASH_EVENT_FACTOR': 'code_cash_event_factor',
    'UNIVERSE_REMOVED_PENDING_REVIEW': 'code_universe_removed_pending_review' };
  // W5 algo engine (latest.json algo): literal term keys so the glossary test can check them.
  var ALGO_STATUS_TERM = { ACTIVE: 'algo_status_active', INFORMATION_ONLY: 'algo_status_info' };
  var ALGO_STATE_TERM = { VALID: 'algo_state', STOPPED: 'algo_stop_loss', TARGET_HIT: 'algo_target', EXITED: 'algo_trailing_rule', EXPIRED: 'algo_trailing_rule', DEMERGER_UNADJUSTED: 'algo_state' };
  var ALGO_BLOCK_TERM = { REGIME_RISK_OFF: 'regime_risk_off', REGIME_UNKNOWN: 'regime', PAUSED: 'kill_switch', NO_NEW_BUYS: 'algo_no_new_buys',
    RED_FLAG_SUSPECTED: 'red_flag_suspected', RED_FLAG_CONFIRMED: 'red_flag_confirmed', DEMERGER_UNADJUSTED_REVIEW: 'code_demerger_unadjusted_review',
    ALGO_EXIT_ACTIVE: 'code_algo_exit_active', DATA_CHECK: 'code_data_check', LATE_SIGNAL: 'code_late_signal', UNIVERSE_REMOVED_PENDING_REVIEW: 'code_universe_removed_pending_review' };
  var ALGO_STRAT_TERM = { ma_cross_20_50: 'algo_s_ma_cross_20_50', ma_cross_50_200: 'algo_s_ma_cross_50_200', ema200_rising: 'algo_s_ema200_rising',
    rs_momentum: 'algo_s_rs_momentum', breakout_52w: 'algo_s_breakout_52w', donchian_55: 'algo_s_donchian_55', rsi2_pullback: 'algo_s_rsi2_pullback',
    rsi14_oversold: 'algo_s_rsi14_oversold', bollinger_reentry: 'algo_s_bollinger_reentry', pullback_ema50: 'algo_s_pullback_ema50',
    squeeze_breakout: 'algo_s_squeeze_breakout', volume_surge: 'algo_s_volume_surge', gap_up_hold: 'algo_s_gap_up_hold',
    sector_rotation: 'algo_s_sector_rotation', low52_breakdown: 'algo_s_low52_breakdown', trend_break: 'algo_s_trend_break', gap_down_hold: 'algo_s_gap_down_hold',
    turtle_50_20: 'algo_s_turtle_50_20', turtle_50_20_stop: 'algo_s_turtle_50_20_stop', donchian_55_half_1r: 'algo_s_donchian_55_half_1r' };
  var ALGO_SIDE_TERM = { BUY: 'algo_side_entry', EXIT: 'algo_side_exit', SELL: 'algo_side_exit' };
  // Contract C2: the six newspaper statuses of the Step 2B reader, in plain words.
  var PAPER_STATUS_WORDS = { READ: 'Read', PARTIAL: 'Partly read', MISSING: 'Not uploaded', AMBIGUOUS: 'File name unclear - not read', FAILED: 'Reading failed', NOT_RUN: 'Reader did not run' };
  // Plain names for the engine's source ids in the Data freshness table (WEB-14). An id not listed here is shown as it is.
  var SOURCE_WORDS = { market_data_store: 'NSE prices (5-year store)', liquidity_screen: 'Liquidity screen (traded value)', quality_lists: 'NSE Indices quality lists', company_figures: 'Yearly company figures (mcapital.in)',
    fundamentals_file: 'Fundamentals file (not used by the ranks)', fundamentals_financials_file: 'Bank and NBFC fundamentals file (not used by the ranks)',
    newspaper_reader: 'Newspaper reader', news_feeds: 'Headline feeds', red_flags_sebi_rss: 'Red flags: SEBI', red_flags_rbi_press_releases: 'Red flags: RBI press releases',
    red_flags_ibbi_public_announcements: 'Red flags: IBBI public announcements', red_flags_nse_rss_announcements: 'Red flags: NSE announcements RSS (direct)',
    red_flags_nse_rss_encumbrance: 'Red flags: NSE pledge RSS (direct)', red_flags_official: 'Red flags: official sources together', red_flags_nse_filings_facts: 'Red flags: NSE filings facts', red_flags_lookback: 'Red flags: stored days of the last 30 days',
    red_flags_loader: 'Red-flag check for today', nse_mcp_index: 'NIFTY 50 index history (market light)', paper_ledger: 'Paper ledger (model portfolio)', algo_engine: 'Algo engine',
    amfi_nav: 'Fund NAVs (AMFI)', mfapi: 'Fund NAVs (MFapi.in backup)', nse_holiday_calendar: 'NSE holiday calendar', rss_business_standard: 'Business Standard RSS (direct)',
    nse_filings_rss: 'NSE filings RSS (direct)', engine_mode: 'Engine run',
    // audit batch 3 (9 Dec 2026)
    universe_list: 'Nifty 500 list (universe check)', red_flags_archive: 'Red flags: official items of the last 30 days (archive)',
    benchmark_tri: 'NIFTY 50 TRI file (benchmark)',
    // audit batch 5
    news_layer: 'Per-stock news (papers of the last 5 editions)', todays_list: 'Today\'s list', weekly_ranks: 'Ranks of the last weekly check' };
  // Plain words for the planner's warning codes (WEB-19). An unknown code is shown as it is, never hidden.
  var PLAN_WARNING_WORDS = { INVESTABLE_CASH_MISSING: 'Your profile has no investable cash amount (allocation.investable_cash).',
    TAX_INPUTS_UNSOURCED: 'Tax inputs have no source or date (profile tax.source / tax.asof), so post-tax figures are not trusted.',
    EMERGENCY_INPUTS_MISSING: 'Monthly expenses or emergency months are missing: the emergency fund step was skipped.',
    EMERGENCY_GAP_UNFUNDED_RATES_MISSING: 'The emergency gap was not funded: neither the FD nor the liquid-fund rate has a source and date.',
    EMERGENCY_EXISTING_NOT_GIVEN: 'Your profile does not say how much emergency money you already have (allocation.emergency_fund_existing): taken as 0.',
    PPF_CONTRIBUTED_NOT_GIVEN: 'Your profile does not say how much you already paid into PPF this financial year (allocation.ppf_contributed_this_fy): taken as 0. Check it, or the yearly limit may be passed.',
    SHORT_TERM_RATES_MISSING: 'The short-term need was not funded: neither the FD nor the arbitrage rate has a source and date.',
    SHORT_TERM_MONTHS_MISSING: 'Your short-term need has no number of months (allocation.short_term_need.months): it stays in an FD, and the arbitrage fund is not compared.',
    PPF_CAP_MISSING: 'PPF was skipped: your profile has no yearly PPF cap (tax.ppfAnnualCap).', PPF_RATE_MISSING: 'PPF was skipped: the PPF rate has no source and date.',
    PPF_RATE_DATED_AFTER_TODAY: 'PPF was skipped: the PPF rate you entered has a date after today, so it is not in force yet. Check the date (asof).',
    SATELLITE_CAP_INVALID: 'Your stock-model cap (allocation.satellite_cap_pct) is not a number from 0 to 100: it is not used, the planner\'s own cap is.',
    EQUITY_SPLIT_NOT_SET: 'The equity split is not set (index + flexi + satellite must add up to 100).',
    SWITCH_ON_NOT_MET: 'The switch-on rule (D39) is not MET in this list: your satellite share goes to the Momentum 30 + Quality 30 factor index funds, and the stock model stays model only (0% real money) until it is MET.' };
  function planWarning(code) {
    var c = String(code), m;
    if (PLAN_WARNING_WORDS[c]) return PLAN_WARNING_WORDS[c];
    if ((m = /^AMOUNT_NOT_READABLE:(.+)$/.exec(c))) return 'allocation.' + m[1] + ' in your profile is not a number this site can read. Write it without commas and without Rs, for example 100000. The plan stops at this step: the money that is left is not placed.';
    if ((m = /^PPF_RATE_EXPIRED_(\d{4}-\d{2}-\d{2})$/.exec(c))) return 'PPF was skipped: the PPF rate you entered was valid only until ' + m[1] + ' (rates are notified each quarter). Enter the current rate with its source and date.';
    if ((m = /^SATELLITE_CAPPED_AT_(\d+(?:\.\d+)?)PCT$/.exec(c))) return 'The stock-model share was cut to ' + m[1] + '% of equity (the planner\'s cap; set allocation.satellite_cap_pct in your profile to change it). The rest went to the index fund.';
    return c;
  }

  /* ---------- small helpers ---------- */
  function el(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function tm(k) { return ' data-term="' + esc(k) + '"'; }
  // A newspaper citation (audit 9 Dec 2026, OPS-08): the engine's page_label ("p.14" = a PDF page or the paper's
  // own printed page; "sec.16" = a text section of a paper read from its Drive text, printed page not known).
  // A file written before 10 Dec 2026 has no page_label: the page number is shown as before.
  function pageLabel(v) { return v && typeof v.page_label === 'string' && /^(?:(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\))$/.test(v.page_label) ? v.page_label : (v && isNum(v.page) ? 'p.' + v.page : ''); }
  function pageLabelHtml(v) { var l = pageLabel(v); return l ? ' <span' + tm('page_label') + '>' + esc(l) + '</span>' : ''; }
  function isNum(x) { return typeof x === 'number' && isFinite(x); }
  function inr(x, d) { if (!isNum(x)) return 'n/a'; d = d === undefined ? 0 : d; return (x < 0 ? '-' : '') + 'Rs ' + Math.abs(x).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function nf(x, d) { if (!isNum(x)) return 'n/a'; d = d === undefined ? 2 : d; return x.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function pc(x, d) { return isNum(x) ? nf(x, d === undefined ? 2 : d) + '%' : 'n/a'; }
  function sgn(x) { return isNum(x) ? (x > 0 ? 'pos' : x < 0 ? 'neg' : '') : ''; }
  // Test hook for fixed dates (?today=YYYY-MM-DD): honoured only on a local test server or a file: page, never
  // on the deployed site, where a link could otherwise fake the date and hide a stale banner (audit WEB-15).
  var TEST_HOOK = location.protocol === 'file:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1';
  function todayIst() {
    var q = TEST_HOOK ? /[?&]today=(\d{4}-\d{2}-\d{2})/.exec(location.search) : null;
    if (q && W.isDate(q[1])) return q[1];
    return new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  }
  // 'YYYY-MM-DDTHH:MM' in IST. With the ?today= test hook the clock time comes from ?time=HH:MM (none = the day only).
  function nowIst() {
    var day = todayIst(), q = TEST_HOOK && /[?&]today=/.test(location.search) ? /[?&]time=(\d{2}:\d{2})/.exec(location.search) || ['', ''] : null;
    var hm = q ? q[1] : istClock(Date.now());
    return hm ? day + 'T' + hm : day;
  }
  function istClock(ms) { return new Date(ms + 330 * 60000).toISOString().slice(11, 16); }
  function badge(o) {
    if (o === 'REAL') return '<span class="badge real"' + tm('real_data') + '>REAL</span>';
    if (o === 'SAMPLE') return '<span class="badge sample"' + tm('sample_data') + '>SAMPLE</span>';
    return '<span class="badge none">not available</span>';
  }
  function setBadge(id, o) { var e = el(id); if (e) e.innerHTML = badge(o); }
  function empty(msg) { return '<p class="empty">' + esc(msg) + '</p>'; }
  // A section the real file does not have: say so, with the reason, never fill it from SAMPLE (WEB-05).
  function notAvailable(r, what) {
    return '<p class="empty"><b' + tm('not_available_today') + '>' + esc(what) + ': not available today.</b> ' + esc(r && r.why ? r.why : 'It is not in the data.') + '</p>';
  }
  function table(head, rows, cls, id) {
    return '<div class="tablewrap"><table class="' + (cls || '') + '"' + (id ? ' id="' + esc(id) + '"' : '') + '><thead><tr>' + head.map(function (h) {
      return '<th scope="col"' + (h[1] ? tm(h[1]) : '') + (h[2] ? ' class="' + h[2] + '"' : '') + '>' + h[0] + '</th>';
    }).join('') + '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }
  function td(v, term, cls) { return '<td' + (term ? tm(term) : '') + (cls ? ' class="' + cls + '"' : '') + '>' + v + '</td>'; }
  function f2(x) { return isNum(x) ? nf(x, 2) : '-'; }

  /* ---------- engine codes (reasons, flags) ---------- */
  function codeTerm(c) {
    c = String(c);
    if (CODE_TERM[c]) return CODE_TERM[c];
    var keys = Object.keys(CODE_PREFIX_TERM);
    for (var i = 0; i < keys.length; i++) if (c.indexOf(keys[i]) === 0) return CODE_PREFIX_TERM[keys[i]];
    return null;
  }
  // One chip per code, each with its own "i" (an unknown code is shown as plain text, never hidden).
  function codeChips(list) {
    if (!list || !list.length) return 'none';
    return list.map(function (c) { var k = codeTerm(c); return '<span class="pill code"' + (k ? tm(k) : '') + '>' + esc(c) + '</span>'; }).join(' ');
  }
  // A legend that explains each distinct code once (used under long tables instead of an "i" per cell).
  function codeLegend(rows) {
    var seen = {}, out = [];
    rows.forEach(function (w) { (w.reasons || []).concat(w.flags || []).forEach(function (c) { var k = codeTerm(c) || c; if (!seen[k]) { seen[k] = 1; out.push(c); } }); });
    return out.length ? '<p class="hint codelegend">Codes in this list: ' + codeChips(out) + '</p>' : '';
  }
  /* ---------- quality-lists fields (Step 3A/3B) ---------- */
  function qualityLists(c) {
    if (!c || !Array.isArray(c.quality_applicable) || !c.quality_applicable.length) return null;
    var n = (c.quality_members || []).length, d = c.quality_applicable.length;
    return { n: n, d: d, text: n + ' of ' + d + ' lists' };
  }
  // Batch 7 (D237): our own score in place of the lists; the file says which of the two it used
  function ownQuality() { return (sec('model').v || {}).quality_source === 'own_score'; }
  function qualityCell(c) {
    var q = qualityLists(c);
    if (c && c.quality_parts) return isNum(c.quality_score) ? nf(c.quality_score * 100, 0) : 'n/a';
    if (!q) return '-';
    return (isNum(c.quality_score) ? nf(c.quality_score, 2) : 'n/a') + '<br><small>' + esc(q.text) + '</small>';
  }
  function hasPct(rows) { return rows.some(function (r) { var c = r.w.components || {}; return isNum(c.quality_pct) || isNum(c.momentum_pct); }); }

  /* ---------- data sections ----------
   * Auto mode with a real file: the real file only. A section it lacks (missing or null) is NONE with the
   * reason; it is NEVER filled from the SAMPLE file (audit 9 Dec 2026, WEB-05: a real day once showed the
   * fictional SAMPLE outlook). SAMPLE is used only in Sample-only mode or when no real file loaded at all. */
  function useReal() { return S.mode !== 'sample' && !!S.real; }
  function sec(name) {
    if (useReal()) {
      var v = S.real[name];
      if (v !== undefined && v !== null) return { v: v, o: 'REAL' };
      var why = S.real[name + '_reason'];
      return { v: undefined, o: 'NONE', why: typeof why === 'string' && why ? why : 'The engine\'s file (schema ' + S.real.schema_version + ', generated ' + String(S.real.generated_at_ist || 'unknown').slice(0, 16).replace('T', ' ') + ') has no "' + name + '" section.' };
    }
    if (S.sample && S.sample[name] !== undefined) return { v: S.sample[name], o: 'SAMPLE' };
    return { v: undefined, o: 'NONE', why: 'Neither the real file nor the SAMPLE file loaded.' };
  }
  // SAMPLE rows for a holding or a stock link: only in Sample-only mode, without a real file, or for the
  // fictional SMPL_ holdings loaded by the "Load SAMPLE files" button (always labelled SAMPLE).
  function sampleRowsAllowed() { return !useReal() || S.filesOrigin === 'SAMPLE'; }
  function watchRows() {
    var r = sec('watchlist');
    return { rows: (r.v || []).map(function (w) { return { w: w, o: r.o }; }), o: r.o };
  }
  function findRow(sym) {
    if (useReal()) {
      if (S.rowsOf !== S.real) { S.rowsOf = S.real; S.rows = new Map((S.real.watchlist || []).slice().reverse().map(function (w) { return [w.symbol, w]; })); }
      var a = S.rows.get(sym);
      if (a) return { w: a, o: 'REAL' };
    }
    var b = sampleRowsAllowed() && S.sample && (S.sample.watchlist || []).filter(function (w) { return w.symbol === sym; })[0];
    return b ? { w: b, o: 'SAMPLE' } : null;
  }
  /* ---------- the files that are read when they are needed (Batch 6, G400) ----------
   * high = the second part of the list: the highest closes for the stop 20% below the highest close. It is read before stocks of his own
   * are shown (start(), loadFiles()). hist = one year of closes: charts, the decision journal, and a stock whose highest close the
   * second part cannot give. Always the whole file: no request ever names a stock he owns or looks at.
   * S.side[k] = { p: Promise, pair: null while it is read, then {ok, reason, text, ...} }, and belongs to the list in S.real. */
  var SIDE = { high: ['data/latest_part2.json', W.part2Pair], hist: ['data/price_history.json', W.priceHistoryPair] };
  // -> Promise of a function: list -> its pair with this file; never rejects
  function readSide(k) {
    return getText(SIDE[k][0]).then(function (t) {
      return afterPaint().then(function () { var d = JSON.parse(t); return function (list) { return SIDE[k][1](list, d, null); }; });
    }).catch(function (e) { return function (list) { return SIDE[k][1](list, null, e.message); }; });
  }
  // the pair that needs no file: the list carries the part itself, or says that its run built none; else null
  function ownSide(k, list) { var own = SIDE[k][1](list, null, 'not asked'); return own.ok || own.reason === 'PART2_NOT_BUILT' ? own : null; }
  function otherRun(pair) { return !!pair && /_OTHER_RUN$/.test(pair.reason || ''); }
  // once for each list: its file is already of a newer run, so the list on the screen is old: read the list again, and its files with it
  function onceMore() {
    if (S.again === S.real.generated_at_ist) return null;
    S.again = S.real.generated_at_ist;
    return loadLive();
  }
  function askSide(k) {
    if (!S.real) return Promise.resolve();
    if (S.side[k]) return S.side[k].p;
    var s = S.side[k] = { pair: ownSide(k, S.real), p: Promise.resolve() };
    if (!s.pair) s.p = readSide(k).then(function (f) {
      if (S.side[k] !== s) return null;                 // a newer list came in and brought its own files
      s.pair = f(S.real);
      return otherRun(s.pair) ? onceMore() : null;
    }).then(function () { if (s.draw) drawAgain(); });
    return s.p;
  }
  // what a page may use now; a file that is still being read says so, and the page is drawn once more when it is in
  function side(k) {
    askSide(k);
    var s = S.side[k];
    if (s && s.pair) return s.pair;
    if (s) s.draw = true;
    return { ok: false, reason: 'READING', text: 'Reading the prices ...' };
  }
  function drawAgain() {
    if (!S.shown) return;                               // the first load is not drawn yet
    S.shown = screenKey();
    var y = window.scrollY;
    renderPage(S.page);
    window.scrollTo(0, y);
  }
  function needSample() {
    if (!S.sampleP) S.sampleP = getJson('data/sample_latest_2_1.json').then(function (j) { S.sample = j; }, function (e) { S.sampleP = null; S.sampleErr = e.message; });
    return S.sampleP;
  }
  function findHistory(sym) {
    var rh = useReal() && !(sampleRowsAllowed() && /^SMPL_/.test(sym)) ? side('hist') : null;
    if (rh && rh.ok && rh.h.closes[sym]) return { h: rh.h, o: 'REAL' };
    // A real symbol never borrows a SAMPLE chart; SAMPLE history only for the SAMPLE (SMPL_) holdings of the SAMPLE button.
    if (useReal() && !(sampleRowsAllowed() && /^SMPL_/.test(sym)))
      return { h: null, o: 'NONE', reason: rh && !rh.ok ? rh.text : 'Price history not in the data for ' + sym + ' (data/price_history.json).' };
    if (S.sample && S.sample.price_history && S.sample.price_history.closes[sym]) return { h: S.sample.price_history, o: 'SAMPLE' };
    return { h: null, o: 'NONE' };
  }
  function histMissingText(sym) {
    return findHistory(sym).reason || 'Price history not in the data for ' + sym + '.';
  }
  function findNav(code) {
    var lists = [];
    if (useReal()) lists.push([S.real.mf_navs || [], 'REAL']);
    if (S.sample && sampleRowsAllowed()) lists.push([S.sample.mf_navs || [], 'SAMPLE']);
    for (var i = 0; i < lists.length; i++) {
      var n = lists[i][0].filter(function (x) { return String(x.scheme_code) === String(code); })[0];
      if (n) return { n: n, o: lists[i][1] };
    }
    var own = useReal() && S.filesOrigin === 'USER' ? G.fundNav(S.funds, code, todayIst()) : null;       // D212: every growth fund (data/fund_navs.json)
    return own ? { n: own, o: 'REAL' } : null;
  }
  function holdRank() { var m = sec('model').v; return m && isNum(m.hold_rank) ? m.hold_rank : null; }

  // Stale or fresh: the rule is W.freshnessView (pure, node-tested; audit WEB-02). "Not generated today" alone is
  // NOT stale: an evening file read the next morning and a Saturday weekly file read on Monday are fresh.
  function freshness() {
    var out = { stale: false, reasons: [], synthetic: false, sampleOnly: S.mode === 'sample', text: 'Sample only mode.' };
    if (out.sampleOnly) return out;
    var v = W.freshnessView(S.real, nowIst(), { loadError: S.realErr, times: S.times });
    out.stale = v.stale; out.reasons = v.reasons; out.text = v.text; out.because = v.fresh_because; out.note = v.note; out.runMissing = v.morning_run_missing;
    out.synthetic = !!S.real && S.real.synthetic === true;
    return out;
  }
  // true only when the real file says its close is the week's last session (D22a is a weekly rule, WEB-07)
  function weeklyCheck() {
    var st = (sec('pipeline_status').v || {}).sources || {};
    return st.engine_mode ? st.engine_mode.weekly_check === true : null;
  }
  function noNewBuys() {
    var r = [], f = freshness(), p = sec('paused'), g = sec('regime').v, fr = sec('freshness');
    if (f.stale) r.push('STALE_DATA');
    if (p.v === true) r.push('PAUSED');
    if (!g || g.state !== 'RISK_ON') r.push('REGIME_' + (g ? g.state : 'UNKNOWN'));
    // The engine's own list (2.1 freshness.no_new_buys_reasons), e.g. RED_FLAG_CHECK_INCOMPLETE, LEDGER_INVALID.
    if (fr.o === 'REAL' && fr.v && fr.v.no_new_buys) (fr.v.no_new_buys_reasons || []).forEach(function (x) { if (r.indexOf(x) < 0) r.push(x); });
    return r;
  }
  // audit #2 D4: with any no-new-buys reason (an old list too) no algo BUY is actionable, sized or counted, as on Today's list
  function algoActionable(sg) { return !!sg.actionable && !noNewBuys().length; }
  function taxCtx() {
    var t = sec('tax_constants');
    return { tc: t.v || null, o: t.o, tax: W.taxFromConstants(t.v) };
  }

  /* ---------- banners ---------- */
  // Sections of schema 2.1 the pages read. The engine writes all of them (market_outlook is null with a reason
  // when no paper gave a market view); one the real file lacks is listed in the top strip as "not available today".
  var SECTIONS_21 = ['todays_list', 'stock_news', 'experts_themes', 'freshness', 'market_outlook', 'actions', 'sector_views', 'red_flags', 'newspapers', 'newspaper_views', 'scorecard', 'scorecard_rules', 'sell_rules', 'tax_constants'];
  // The price history and the second part of the list are files of their own (S.side); one that was read and does not fit the list
  // is named in the strip below with its reason.
  // latest.json 2.1 actions_valid_from (additive, Step 4A; timing of 9 Dec 2026): read from the REAL file only, never
  // from SAMPLE. W.validFromView: PRE_OPEN -> nothing; MARKET_HOURS (normal) -> calm info line; AFTER_CLOSE -> amber banner.
  function validFrom() {
    var v = S.mode !== 'sample' && S.real ? S.real.actions_valid_from : null;
    return v && v.session_date && v.reason ? v : null;
  }
  // UI-1 (D191, D192): the warning itself is always in view; its "i", its codes and its badge open with a tap.
  function banMore(term, html) { return ' <details class="fold banmore"><summary>More</summary><p><span' + term + '>What this means</span>' + (html ? ' ' + html : '') + '</p></details></div>'; }
  function renderBanners() {
    var f = freshness(), b = [], p = sec('paused'), g = sec('regime'), vv = W.validFromView(validFrom()), asof = sec('data_asof').v;
    if (vv.kind === 'banner') b.push('<div class="banner amber" role="alert"><b>' + esc(vv.title) + '</b> ' + esc(vv.text) + banMore(tm('actions_valid_from'), esc(validFrom().paper_orders_note || '')));
    if (S.refreshErr && !f.sampleOnly) b.push('<div class="banner amber" role="alert" id="refreshFailed"><b>Could not check for a newer list</b> The last try at ' + esc(istClock(S.triedAt)) + ' IST failed (' + esc(S.refreshErr) + '). You see the list loaded earlier. Reload the page before you act on it.</div>');
    if (HELP.error && HELP.error()) b.push('<div class="banner amber" role="alert" id="helpFailed"><b>Help texts not loaded</b> The "i" buttons and the glossary are missing (' + esc(HELP.error()) + '). The numbers and rules are not affected. Reload the page.</div>');   // AS-70
    var rsv = S.mode !== 'sample' ? W.runStatusView(S.runStatus, S.real, todayIst()) : { show: false };
    if (rsv.show) b.push('<div class="banner red" role="alert" id="runStatusBanner"><b>' + esc(rsv.title) + '</b> ' + esc(rsv.text) + ' ' + esc(rsv.note) + banMore(tm('run_status_failed')));
    else if (f.runMissing) b.push('<div class="banner amber" role="alert" id="morningRunMissing"><b>No morning list today</b> ' + esc(f.note) + banMore(tm('data_freshness')));
    if (f.synthetic) b.push('<div class="banner red" role="alert"><b>SYNTHETIC test data</b> latest.json comes from a test run, not the market.' + banMore(tm('synthetic_banner')));
    if (f.sampleOnly) b.push('<div class="banner violet"><b>Sample only mode</b> Every section shows fictional SAMPLE data. To see the real data, set "Data on the site" to Auto on <a href="#/more">More</a>, under "How the site is doing".' + banMore(tm('data_mode_sample')));
    if (!f.sampleOnly && !S.real) b.push('<div class="banner violet" role="alert"><b>No real data loaded</b> latest.json did not load (' + esc(S.realErr || 'not loaded') + '), so every section below shows fictional SAMPLE data. Nothing here describes today\'s market.' + banMore(tm('sample_data')));
    if (W.staleLineOn(S.page, f.stale)) b.push('<div class="banner amber" role="alert" id="staleBanner"><b>Stale data - no new buys</b> ' + (S.real && W.isDate(asof) ? 'The prices here are of ' + esc(W.plainDate(asof)) + ', not of the last market day' : 'There are no real prices to look at') + '. Hold what you have; act only on sell rules.' + banMore(tm('stale_data'), esc(f.reasons.join('; ')) + '.'));
    if (p.v === true) b.push('<div class="banner amber" role="alert" id="pausedBanner"><b>Paused: hold, no new buys</b> ' + esc(sec('paused_reason').v || '') + banMore(tm('kill_switch'), badge(p.o)));
    if (g.v && g.v.state !== 'RISK_ON') b.push('<div class="banner amber" id="regimeBanner"><b>Market light ' + (g.v.state === 'RISK_OFF' ? 'red' : 'not known') + ': no new buys</b> Existing holdings are not force-sold.' + banMore(tm('regime'), 'NIFTY 50 regime ' + esc(g.v.state) + '. ' + (g.v.reason ? '<span' + tm('regime_reason') + '>Why: ' + esc(g.v.reason) + '.</span> ' : '') + badge(g.o)));
    var fr = sec('freshness'), shown = { PAUSED: 1, STALE_DATA: 1, REGIME_RISK_OFF: 1, REGIME_UNKNOWN: 1 };
    var extra = fr.o === 'REAL' && fr.v && fr.v.no_new_buys ? (fr.v.no_new_buys_reasons || []).filter(function (x) { return !shown[x]; }) : [];
    if (extra.length) b.push('<div class="banner amber" role="alert" id="noBuysBanner"><b>No new buys today</b> One of the engine\'s own checks failed. Hold what you have; sell rules still apply.' + banMore(tm('no_new_buys_reasons'), codeChips(extra) + ' ' + badge(fr.o)));
    // freshness.notes (2.1, additive; audit batch 3): amber notes from the engine that block nothing, e.g. HOLIDAY_LIST_MISSING_2027. A note
    // that names one of the engine's files is work for the builder: one closed line, on More only. Any other note stays in view, its code behind the tap.
    var engNotes = (fr.o === 'REAL' && fr.v && Array.isArray(fr.v.notes) ? fr.v.notes : []).filter(function (n) { return n && n.text; });
    var tech = [];
    engNotes.forEach(function (n) {
      if (/\b(?:engine|website|plan)\/[\w./-]+/.test(n.text)) tech.push('<p><b' + tm(codeTerm(n.code) || 'engine_note') + '>Note from the engine</b> ' + esc(n.text) + ' ' + codeChips([n.code]) + '</p>');
      else b.push('<div class="banner amber" role="status"><b>Note from the engine</b> ' + esc(n.text) + banMore(tm(codeTerm(n.code) || 'engine_note'), codeChips([n.code])));
    });
    S.techHtml = !tech.length ? '' : '<div class="techline"><details class="fold"><summary>' + (tech.length === 1 ? 'A technical note' : tech.length + ' technical notes') + ' for the builder (blocks nothing)</summary>' + tech.join('') + '</details></div>';
    el('banners').innerHTML = b.join('');
    var strip = el('sampleStripText');
    var missing = S.real ? SECTIONS_21.filter(function (k) { return S.real[k] === undefined || S.real[k] === null; }) : SECTIONS_21;
    if (S.real) [['high', 'highest prices'], ['hist', 'price_history']].forEach(function (x) { var s = S.side[x[0]]; if (s && s.pair && !s.pair.ok) missing = missing.concat([x[1] + ' (' + s.pair.reason + ')']); });
    // SAMPLE is on screen only in Sample-only mode or when no real file loaded (WEB-05); never per section.
    var anySample = S.mode === 'sample' || !S.real;
    S.stripText = S.mode === 'sample' ? 'Sample only mode: every section uses fictional companies (SMPL_...). Research labels only; no orders are ever placed.'
      : !S.real ? 'The real latest.json did not load, so every section uses fictional companies (SMPL_...). Research labels only; no orders are ever placed.'
      : 'Every section comes from the real latest.json (schema ' + S.real.schema_version + ').' + (missing.length ? ' Not available today: ' + missing.join(', ') + '.' : '') + ' Research labels only; no orders are ever placed.';
    strip.textContent = S.stripText;
    // The strip and its badge are on top only while SAMPLE data is on screen; for the real file the same text is on More.
    el('sampleStrip').hidden = !anySample;
    var sb = document.querySelector('#sampleStrip .badge.sample');
    if (sb) sb.hidden = !anySample;
  }

  /* ---------- TODAY ---------- */
  function kpi(label, term, value, fine, cls) {
    return '<div class="card metric"><div class="lab"' + tm(term) + '>' + esc(label) + '</div><strong class="' + (cls || '') + '">' + value + '</strong><div class="fine">' + fine + '</div></div>';
  }
  function renderToday() {
    var today = todayIst();
    var d = new Date(today + 'T00:00:00Z');
    var asofTxt = sec('data_asof').v;
    // The list is published by 09:00 IST on market days, from the previous close (D215; the times: data/day_times.json).
    el('todayDate').textContent = d.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }) + (asofTxt ? ' · prices of ' + W.plainDate(asofTxt) : '');
    var g = sec('regime'), np = sec('newspapers'), acts = sec('actions'), f = freshness();
    var gv = g.v || {}, gap = isNum(gv.close) && isNum(gv.ema200) ? (gv.close / gv.ema200 - 1) * 100 : null;
    var pv = np.v ? W.papersSummary(np.v.papers) : null;
    var counts = {}; (acts.v || []).forEach(function (a) { counts[a.action] = (counts[a.action] || 0) + 1; });
    el('todayKpis').innerHTML =
      kpi('Market regime', 'regime', '<span class="light ' + (gv.state === 'RISK_ON' ? 'green' : 'red') + '" aria-hidden="true"></span><span' + tm(REGIME_TERM[gv.state] || 'regime') + '>' + esc(gv.state || 'UNKNOWN') + '</span>',
        'NIFTY 50 ' + nf(gv.close) + ' vs 200-EMA ' + nf(gv.ema200) + (gap !== null ? ' (' + (gap >= 0 ? '+' : '') + nf(gap) + '%)' : '') +
        (gv.reason ? '<br><span' + tm('regime_reason') + '>Why ' + esc(gv.state || 'UNKNOWN') + ': ' + esc(gv.reason) + '</span>' : '') + ' ' + badge(g.o)) +
      kpi('Closes as of', 'data_asof', esc(asofTxt || 'n/a'), 'Generated ' + esc(String(sec('generated_at_ist').v || 'n/a').replace('T', ' ').slice(0, 16)) + ' IST ' + badge(sec('generated_at_ist').o), f.stale ? 'neg' : '') +
      kpi('Papers read', 'papers_read', pv ? esc(pv.headline) : 'n/a', (pv && pv.detail ? esc(pv.detail) + ' · ' : '') + (np.v ? esc(np.v.papers.map(function (p) { return p.paper; }).join(' · ')) : 'no newspaper status') + ' ' + badge(np.o), pv && !pv.all_read ? 'warntxt' : '') +
      kpi('Actions', 'action_card', acts.v ? String(acts.v.length) : 'n/a', ['SELL', 'TRIM', 'BUY', 'WATCH'].map(function (k) { return (counts[k] || 0) + ' ' + k; }).join(' · ') + ' ' + badge(acts.o));

    // outlook
    var mo = sec('market_outlook');
    setBadge('outlookBadge', mo.o);
    el('outlook').innerHTML = mo.v ? outlookHtml(mo.v) : notAvailable(mo, 'Market outlook');

    // actions
    setBadge('actionsBadge', acts.o);
    var blocked = noNewBuys(), vv = W.validFromView(validFrom());
    el('actionsValid').innerHTML = (f.note ? '<p class="' + (f.runMissing ? 'warntxt' : 'hint') + '" role="status"><span' + tm('data_freshness') + '>' + esc(f.note) + '</span></p>' : '') + (vv.kind === 'info' ? '<p class="hint" role="status"><span' + tm('actions_valid_from') + '>' + esc(vv.text) + '</span></p>' :
      vv.kind === 'banner' ? '<p class="warntxt"><span' + tm('actions_valid_from') + '>Valid from the open of <b>' + esc(vv.session_date) + '</b> (09:15 IST): published after the planned session had closed.</span></p>' : '');
    if (!acts.v) el('actions').innerHTML = notAvailable(acts, 'Action list');
    else if (!acts.v.length) el('actions').innerHTML = '<p class="good"' + tm('nothing_to_do') + '>Nothing to do today: no rule fired.</p>';
    else {
      el('actions').innerHTML = ['SELL', 'TRIM', 'BUY', 'WATCH'].map(function (k) {
        var list = acts.v.filter(function (a) { return a.action === k; });
        if (!list.length) return '';
        return '<h3 class="grouphead"><span' + tm(ACTION_TERM[k]) + '>' + k + '</span> <small>' + list.length + '</small></h3><div class="cards">' + list.map(function (a) { return actionCard(a, blocked, acts.o); }).join('') + '</div>';
      }).join('');
    }

    // holdings alerts
    var pf = computePortfolio();
    renderTodaysList(pf);
    renderTodayPlain(pf);
    if (!S.holdings.length) el('todayHoldingAlerts').innerHTML = '<p class="hint">Load your holdings.csv on <a href="#/portfolio">My money</a> to see stop-loss, rank-exit, red-flag and trim alerts here. It stays in this tab.</p>';
    else el('todayHoldingAlerts').innerHTML = alertsHtml(pf, true);

    // sector views, red flags, papers, freshness
    var sv = sec('sector_views'); setBadge('sectorBadge', sv.o);
    el('sectorViews').innerHTML = sectorHtml(sv.v, sv, sectorItemCount());
    var rf = sec('red_flags'); setBadge('flagsBadge', rf.o);
    el('redFlags').innerHTML = flagsHtml(rf.v, rf) + unresolvedFlagsHtml();
    setBadge('papersBadge', np.o);
    el('papers').innerHTML = papersHtml(np.v, np);
    setBadge('freshBadge', useReal() ? 'REAL' : 'SAMPLE');
    el('freshness').innerHTML = freshnessHtml();
  }
  /* ---------- TODAY'S LIST (W7, audit batch 5; batch 6A): latest.json todays_list + your holdings worked out in this tab ----------
   * BL-2 (D195-D197): BUY rows on every trading day, "New" marks, the stocks that are not good enough with every reason, and
   * Buy on a stock you own. Your own stocks stand under "Your holdings" with their own verdict; only one that says BUY is also
   * in the BUY table.
   * The engine's list is shown as it is: rank-model BUY rows, WATCH rows with their blocking codes, news status and
   * the "Checks passed" pills. Algo signals are research only (Algo Lab page) and are not part of the list.
   * Nothing here changes a row. A real file without the section says "Today's list not published yet" with the
   * reason - never SAMPLE text (WEB-05). Your holdings never leave the tab: their verdicts come from
   * W.holdingVerdict on the alerts of W.sellAlerts (D22), W.algoPositionAlerts, W.newsPositionAlerts,
   * W.demergerAlert and W.triageAlert, and their pills from W.checksPassed(W.checkInputs(file, symbol)).
   * No order button, no broker link (AD8). */
  function cite(x) {
    var l = x && typeof x.page_label === 'string' && /^(?:(?:p|sec)\.\d{1,4}|p\.\d{1,4} \(printed\))$/.test(x.page_label) ? x.page_label : '';
    return '<small class="cite">' + esc([x && x.paper, l, x && x.date].filter(Boolean).join(' ')) + '</small>';
  }
  // A table whose rows stack into labelled blocks on a phone (CSS table.rt): every cell carries its column label.
  function rtable(head, rows, cls) {
    return '<div class="tablewrap rt"><table class="rt ' + (cls || '') + '"><thead><tr>' + head.map(function (h) {
      return '<th scope="col"' + (h[1] ? tm(h[1]) : '') + '>' + h[0] + '</th>';
    }).join('') + '</tr></thead><tbody>' + rows.map(function (cells) {
      return '<tr' + (cells.cls ? ' class="' + cells.cls + '"' : '') + '>' + cells.map(function (c, k) {
        return '<td data-label="' + esc(head[k][0]) + '"' + (head[k][1] ? tm(head[k][1]) : '') + '>' + c + '</td>';
      }).join('') + '</tr>';
    }).join('') + '</tbody></table></div>';
  }
  // "Checks passed" pills (6A.4): one pill per fact, each with its own "i". A row of an older file has none.
  function checksHtml(ch) {
    if (!ch || !ch.pills) return '<small>checks not in this file</small>';
    return '<small class="checkcount"' + tm('checks_passed') + '><b>' + esc(ch.passed) + ' of ' + esc(ch.total) + '</b> checks passed</small><br>' +
      ch.pills.map(function (p) {
        return '<span class="pill check st-' + esc(String(p.state).toLowerCase().replace('_', '-')) + '"' + tm(CHECK_TERM[p.id] || 'checks_passed') + ' title="' + esc(p.state) + '">' + esc(p.text) + '</span>';
      }).join(' ');
  }
  function currentDoc() { return useReal() ? S.real : (S.sample || {}); }
  // The capital of the BUY budget and the size hint: the box "Money for stocks" when it is filled (D194), else the planner's amount.
  function stockModelAmount() { return W.stockCapital(S.box, plannerStockAmount()); }
  // The planner's stock-model amount from YOUR profile (already under the planner cap).
  function plannerStockAmount() {
    if (!S.profile) return { amount: null, why: 'no profile loaded' };
    var T = taxCtx(), a = W.allocate(S.profile.allocation || {}, S.profile.rates || {}, plannerTax(T, S.profile), { today: todayIst(), switch_on: sec('switch_on').v });
    var b = (a.buckets || []).filter(function (x) { return x.bucket === 'EQUITY_SATELLITE_STOCK_MODEL'; })[0];
    if (b) return { amount: b.amount, why: null };
    // G070: switch-on not MET -> the satellite share is in the factor index funds; the model stays model only (the
    // tickets give no quantity, switchOnGate) but keeps its capital for the paper sizing text.
    var f = (a.buckets || []).filter(function (x) { return x.bucket === W.SATELLITE_UNTIL_MET; })[0];
    return f ? { amount: f.model_capital, why: null, model_only: true } : { amount: null, why: (a.warnings || []).some(function (w) { return /^AMOUNT_NOT_READABLE:/.test(w); }) ? 'an amount in your profile cannot be read (see the Planner)' : 'your profile assigns nothing to the stock model' };
  }
  function tlStockCell(sym, name, sector, pos) {
    return (pos ? '<span class="tlpos">' + esc(pos) + '</span> ' : '') + '<a class="sym" href="#/stock/' + encodeURIComponent(sym) + '">' + esc(sym) + '</a>' +
      (name ? '<br><small>' + esc(name) + '</small>' : '') + (sector ? '<br><small>' + esc(sector) + '</small>' : '');
  }
  // SW-3c (DH-3, D120): the sector-trend chip on a BUY row - display only, never a rule here (DH-4 grades it later).
  function sectorTrendChip(st) {
    return safeCall(function () {
      var v = W.sectorTrendView(st);
      if (!v) return '';
      return '<br><span class="pill sectortrend st-' + esc(String(v.state).toLowerCase()) + (v.against ? ' badpill' : '') + '"' + tm('sector_trend') + ' title="' + esc(v.text) + '">' +
        esc(v.state === 'UP' ? 'sector up' : v.state === 'FLAT' ? 'sector flat' : v.state === 'FALLING' ? 'sector falling' : 'sector trend n/a') + '</span>';
    }, 'Sector trend');
  }
  // DH-4 (G167, D85): the setup-grade chip on a BUY row (A+ / B / WATCH / INCOMPLETE with the weak or missing check
  // named) - information only, never a rule here; the ticket halving waits for the published switch.
  function setupGradeChip(g) {
    return safeCall(function () {
      var v = W.setupGradeView(g);
      if (!v) return '';
      return '<br><span class="pill setupgrade ' + esc(v.cls) + (v.grade === 'WATCH' ? ' badpill' : '') + '"' + tm(v.term) + ' title="' + esc(v.text) + '">Grade ' + esc(v.label) + '</span>';
    }, 'Setup grade');
  }
  // DH-4: the row's grade letter and the published halving switch (latest.json todays_list.setup_grade_config; never
  // typed in the site or the profile - OFF unless the file says exactly true).
  function gradeOf(r) { return r && r.setup_grade && typeof r.setup_grade.grade === 'string' ? r.setup_grade.grade : null; }
  function halveOn(t) { return !!(t && t.setup_grade_config && t.setup_grade_config.halve_b_on_tickets === true); }
  function tlRankText(r) {
    return (r.rank === null || r.rank === undefined ? 'not ranked' : 'rank <b>' + esc(r.rank) + '</b>') +
      (isNum(r.quality_pct) || isNum(r.momentum_pct) ? ' <small>Q ' + f2(r.quality_pct) + ' · M ' + f2(r.momentum_pct) + '</small>' : '');
  }
  function tlRankCell(r) {
    return tlRankText(r) + (r.decision ? '<br><small><span' + tm('layer_quant') + '>quant label</span> ' + esc(r.decision) + '</small>' : '') +
      (r.paper_ledger_action ? '<br><small>' + esc(r.paper_ledger_action) + '</small>' : '');
  }
  // Entry reference and stop-loss: the last close and the D22b rule of the rank model.
  function tlEntryCell(r, rules) {
    var out = ['last close <b>' + (isNum(r.close) ? nf(r.close) : 'n/a') + '</b> <small>' + esc(r.close_asof || '') + '</small>'];
    if (isNum(r.stop_reference)) out.push('<small>stop-loss rule D22b: ' + esc(isNum(rules.stop_loss_from_entry_pct) ? rules.stop_loss_from_entry_pct : '?') +
      '% below your entry (at the last close: ' + nf(r.stop_reference) + ')</small>');
    return out.join('<br>');
  }
  /* ---------- DH-2 order helpers on each BUY row (G146, G149 info line, G150, G151 / S15) ----------
   * Display only, worked out in this tab; the site never places an order and never links to a broker (AD8). */
  // Sizing inputs for a model BUY ticket: capital = stockModelAmount() (the box "Money for stocks", else your profile); risk % = your
  // profile's algo.risk_per_trade_pct, else the default latest.json algo.sizing carries (engine/config/algo.json);
  // your per-stock cap = profile caps.max_stock_pct (optional); the D22d trim level from sell_rules.
  function modelSizing(sm, rules) {
    var p = S.profile || {}, a = p.algo || {}, def = (sec('algo').v || {}).sizing || {};
    var own = isNum(a.risk_per_trade_pct) && a.risk_per_trade_pct > 0;
    return { capital: sm && isNum(sm.amount) ? sm.amount : null, risk_pct: own ? a.risk_per_trade_pct : isNum(def.risk_per_trade_pct) ? def.risk_per_trade_pct : null,
      risk_src: own ? 'your profile' : 'the default in latest.json algo.sizing', max_stock_pct: W.profileMaxStockPct(p),   // AR-W21: raw, so 0 / text is caught
      d22d_cap_pct: isNum((rules || {}).trim_above_weight_pct) ? rules.trim_above_weight_pct : null, free_cash: freeCashValue(W.profileFreeCash(p, todayIst())), why: sm ? sm.why : null };
  }
  // G180 (DH-5): profile free_cash {inr, asof}; only an OK or STALE figure is passed on (INVALID -> no quantity, by the plan)
  function freeCashValue(fc) { return fc && (fc.state === 'OK' || fc.state === 'STALE') ? fc.value : null; }
  /* ---------- DH-5 portfolio check (G152, G180, G205): one plan per render, read by the size cells, the tickets and the
   * Portfolio check card, so all three show the same quantity. Display only (AD8); worked out in this tab. ---------- */
  // rooms (D197): {symbol: rupees that still fit} for the stocks you own - such a ticket never goes above its room
  function buyPlanFrom(buy, rules, sizing, fc, swBlock, quoteOf, today, held, halve, tc, rooms) {
    var rs = Array.isArray(buy) ? buy : [], rl = rules || {}, sz = sizing && typeof sizing === 'object' ? sizing : {}, sw = W.switchOnGate(swBlock);
    var rows = rs.map(function (r) {
      try {
        var q = quoteOf(r.symbol), pcl = q && isNum(q.prev_close) ? q.prev_close : r.close, live = q ? q.ltp : null;
        var g = W.gttNumbers(pcl, live, null, rl.stop_loss_from_entry_pct, W.rowTickTable(r.nse_tick, today), W.rowTickNote(r.nse_tick, today));
        var rq = W.riskQuantity({ capital: sz.capital, risk_pct: sz.risk_pct, buy_limit: g.ok ? g.buy_limit : null, stop_price: g.ok ? g.stop_trigger : null,
          max_stock_pct: sz.max_stock_pct, d22d_cap_pct: sz.d22d_cap_pct, free_cash: sz.free_cash, setup_grade: gradeOf(r), halve_b_on_tickets: halve === true });   // DH-4
        return { symbol: r.symbol, sector: r.sector || null, quantity: rq.quantity, buy_limit: g.ok ? g.buy_limit : null, room_inr: rooms && isNum(rooms[r.symbol]) ? rooms[r.symbol] : null };
      } catch (e) { return { symbol: r && r.symbol, sector: r && r.sector || null, quantity: null, buy_limit: null }; }
    });
    var b = sw.met ? W.buyTicketsBudget(rows, sz.capital, fc, held || W.heldStockCost(null), tc) : null, by = {};   // G241: capital left after the stocks you hold; G277: free cash fit with the buy charges (tax_constants)
    if (b) b.rows.forEach(function (x) { if (x.symbol) by[x.symbol] = x; });
    return { rows: rows, budget: b, by: by, fc: fc, sw: sw, capital: isNum(sz.capital) ? sz.capital : null };
  }
  // Never throws: a fault gives an empty plan (no budget row, so no ticket is cut) and the card says the check failed.
  // Review M3 (fail closed): every BUY row then gets a PLAN_FAILED row - no quantity on the size cell or the ticket.
  function safePlan(t, rules, sm) {
    try { return buyPlan(t, rules, sm); } catch (e) {
      var why = e && e.message || 'error', by = {}, txt = 'No quantity: the BUY tickets could not be added up (' + why + '), so none is sized.';
      try { ((t && t.buy) || []).forEach(function (r) { if (r && r.symbol) by[r.symbol] = { symbol: r.symbol, quantity: null, cut: false, reason: 'PLAN_FAILED', text: txt }; }); } catch (e2) { /* no rows */ }
      return { rows: [], budget: null, by: by, fc: { state: 'NOT_SET', text: 'Free cash not read (' + why + ').' }, sw: { met: false }, capital: null, error: why };
    }
  }
  function buyPlan(t, rules, sm) {
    var today = todayIst();
    return buyPlanFrom((t && t.buy) || [], rules, modelSizing(sm, rules), W.profileFreeCash(S.profile, today), sec('switch_on').v, function (sym) { return guardQuote(t, sym); }, today, W.heldStockCost(S.holdings, notLoadedStocks()), halveOn(t), taxCtx().tc, S.ownRooms);
  }
  // d = {plan (buyPlanFrom), holdings: [{symbol, sector, value}] or null, weight_base, caps (profile.caps), mf_rows (mfReview rows)}
  function portfolioCheckHtml(d) {
    return safeCall(function () {
      d = d || {};
      var plan = d.plan, b = plan.budget, fc = plan.fc || {}, out = [];
      var sumLine = plan.error ? 'The tickets could not be added up (' + plan.error + ').' : !plan.rows.length ? 'No BUY row today: no tickets to add up.' : !plan.sw.met ? W.SWITCH_ON_OFF_TEXT + ': no quantity, so the tickets are not added up.' : b.text;
      var cut = b && (b.cut || b.room_cut > 0);
      out.push('<li class="' + (cut ? 'warntxt' : '') + '"><b' + tm('tickets_sum') + '>BUY tickets together</b>: ' + esc(sumLine) +
        (cut ? '<ul class="evidence">' + b.rows.filter(function (x) { return x.cut && (x.quantity > 0 || x.reason === 'ROOM_IN_STOCK'); }).map(function (x) { return '<li>' + esc(x.symbol) + ': ' + esc(x.text) + '</li>'; }).join('') +
          (function (z) { return z.length ? '<li>No shares left for ' + esc(z.join(', ')) + ': the tickets above them in rank order use the rest of the budget.</li>' : ''; })(b.rows.filter(function (x) { return x.cut && x.quantity === 0 && x.reason !== 'ROOM_IN_STOCK'; }).map(function (x) { return x.symbol; })) + '</ul>' : '') + '</li>');
      out.push('<li class="' + (fc.state === 'INVALID' || fc.state === 'STALE' ? 'warntxt' : '') + '"><b' + tm('free_cash') + '>Free cash</b>: ' + esc(fc.text || 'not known') + '</li>');
      var sized = plan.sw.met && b && b.ok;
      var picks = plan.rows.map(function (r, i) {
        var x = sized ? b.rows[i] : null;
        return { symbol: r.symbol, sector: r.sector, value: x && isNum(x.quantity) && isNum(r.buy_limit) ? x.quantity * r.buy_limit : null };
      });
      var hs = Array.isArray(d.holdings) ? d.holdings : null;
      var cc = W.capCheck({ holdings: hs, weight_base_inr: d.weight_base, picks: picks, capital: plan.capital, caps: d.caps });
      out.push('<li class="' + (cc.warnings.length || cc.stock_cap.state === 'INVALID' || cc.sector_cap.state === 'INVALID' ? 'warntxt' : '') + '"><b' + tm('your_caps') + '>Your caps</b>: ' + esc(cc.text) +
        (cc.warnings.length ? '<ul class="evidence">' + cc.warnings.map(function (w) { return '<li>' + esc(w.text) + '</li>'; }).join('') + '</ul>' : '') + '</li>');
      var sd = W.sameDriver(hs || [], plan.rows);
      out.push('<li class="' + (sd.groups.length ? 'warntxt' : '') + '"><b' + tm('same_driver') + '>Same driver</b> <small>(field: sector, ' + sd.min_count + ' or more names)</small>: ' + esc(sd.text) +
        (sd.groups.length ? '<ul class="evidence">' + sd.groups.map(function (g) { return '<li>' + esc(g.text) + '</li>'; }).join('') + '</ul>' : '') +
        (sd.unknown.length ? ' <small>Sector not known: ' + esc(sd.unknown.join(', ')) + '.</small>' : '') + '</li>');
      var fo = W.pickFundOverlap(plan.rows, d.mf_rows || [], S.isinMap || null);
      out.push('<li class="' + (fo.hits.length ? 'warntxt' : '') + '"><b' + tm('pick_fund_overlap') + '>Picks inside your funds</b>: ' + esc(fo.text) +
        (fo.hits.length || fo.unchecked.length ? '<ul class="evidence">' + fo.hits.map(function (h) { return '<li>' + esc(h.text) + '</li>'; }).join('') +
          fo.unchecked.map(function (u) { return '<li><small>' + esc(u.text) + '</small></li>'; }).join('') + '</ul>' : '') + '</li>');
      return '<p class="hint"><span' + tm('portfolio_check') + '>Portfolio check: warnings only, worked out in this tab from the list and your own files</span>; it never blocks a BUY or places an order. Only the BUY tickets\' sum can cut a quantity, so the tickets fit the stock-model amount left after the stocks you already hold (what you paid for them, from your holdings file) and your free cash when you set it.</p><ul class="pcheck">' + out.join('') + '</ul>';
    }, 'Portfolio check');
  }
  // Holdings for the check: your stock rows with their sector from the engine's row; value = market value, else cost.
  function portfolioCheckInputs(pf) {
    if (!S.holdings.length || !pf) return { holdings: null, weight_base: null };
    return { holdings: pf.items.filter(function (it) { return it.h.type === 'STOCK'; }).map(function (it) {
      return { symbol: it.h.id, sector: it.row && it.row.sector || null, value: isNum(it.value) ? it.value : it.cost };
    }), weight_base: pf.tot ? pf.tot.weight_base : null };
  }
  function mfRowsForCheck() {
    var mf = (S.holdings || []).filter(function (h) { return h.type === 'MF' && W.inWeightBase(h); });   // review M6: equity funds only
    if (!mf.length) return [];
    var inp = mfInputs(S.real, S.sample, useReal());
    return W.mfReview(mf, { navs: withOwnNavs(inp.navs, mf), review: inp.review.v, portfolios: S.mfPortfolios || {} }).rows;
  }
  function renderPortfolioCheck(t, pf, rules, sm) {
    var box = el('tlPortfolioCheck');
    if (!box) return;
    var plan = S.buyPlan || safePlan(t, rules, sm), inp = safeRows(function () { return portfolioCheckInputs(pf); });
    if (!inp || Array.isArray(inp)) inp = { holdings: null, weight_base: null };
    box.innerHTML = portfolioCheckHtml({ plan: plan, holdings: inp.holdings, weight_base: inp.weight_base, caps: S.profile ? S.profile.caps : null, mf_rows: safeRows(mfRowsForCheck) });
  }
  function safeRows(f) { try { return f(); } catch (e) { return []; } }
  function helperCtx(t, r, rules, sm) {
    var q = guardQuote(t, r.symbol);
    return { rules: rules, live: q ? q.ltp : null, live_text: q ? q.time_text : '', prev_close: q && isNum(q.prev_close) ? q.prev_close : r.close, tc: taxCtx().tc, sizing: modelSizing(sm, rules),
      switch_on: sec('switch_on').v, budget: S.buyPlan && S.buyPlan.by ? S.buyPlan.by[r.symbol] || null : null,
      setup_grade: gradeOf(r), halve_b_on_tickets: halveOn(t) };   // DH-4 (G167): the grade step behind the published switch; DH-5: the tickets-sum row; AR-W01 (D39): no quantity until switch_on is MET (fail closed)
  }
  function safeCall(f, what) {
    try { return f(); } catch (e) { return '<small class="warntxt">' + esc(what) + ' could not be shown (' + esc(e && e.message || 'error') + ').</small>'; }
  }
  // Chart link, NSE quote-page link, GTT numbers with a copy button, and the S6 chart-stop information line.
  function buyHelpersHtml(r, ctx) {
    return safeCall(function () {
      var c = ctx || {}, rules = c.rules || {}, sym = String(r.symbol || ''), url = W.nseQuoteUrl(sym);
      var g = W.gttNumbers(c.prev_close, c.live, null, rules.stop_loss_from_entry_pct, W.rowTickTable(r.nse_tick, todayIst()), W.rowTickNote(r.nse_tick, todayIst()));   // DH-2b: the stock's own NSE tick
      var links = '<small><a href="#/stock/' + encodeURIComponent(sym) + '"' + tm('price_chart') + '>chart</a>' +
        (url ? ' · <a href="' + esc(url) + '" rel="noopener noreferrer" target="_blank"' + tm('nse_quote_link') + '>NSE quote page</a>' : '') + '</small>';
      var copy = g.ok ? sym + ' BUY limit ' + g.buy_limit.toFixed(2) + ' | GTT stop trigger ' + g.stop_trigger.toFixed(2) : '';
      var gtt = g.ok ? '<div class="gtt"><b' + tm('gtt_numbers') + '>GTT numbers</b>: buy limit <b>' + nf(g.buy_limit) + '</b> · stop trigger <b>' + nf(g.stop_trigger) + '</b> ' +
          '<button type="button" class="btn ghost copyone" data-copy="' + esc(copy) + '"' + tm('gtt_numbers') + '>Copy</button> <span class="copyone-status" role="status"></span>' +
          '<br><small>' + esc(g.stop_pct) + '% below the buy limit (D22b); a GTT does not trail, move it up yourself. ' + esc((c.live_text ? c.live_text + ' ' : '') + g.note) + '</small></div>'
        : '<small' + tm('gtt_numbers') + '>GTT numbers not available (' + esc(String(g.reason || '').replace(/_/g, ' ').toLowerCase()) + ').</small>';
      var cs = W.chartStopInfo(r.lows_10 || null, isNum(r.atr14) ? r.atr14 : null, g.ok ? g.buy_limit : null, rules);
      return links + gtt + '<small class="chartstop"' + tm('chart_stop_info') + '>' + esc(cs.text) + '</small>';
    }, 'Order helpers');
  }
  // Risk-sized quantity (S15) on the same stop the GTT numbers use.
  function sizeHelperHtml(r, ctx) {
    return safeCall(function () {
      var c = ctx || {}, rules = c.rules || {}, sz = c.sizing || {};
      var sw = W.switchOnGate(c.switch_on);   // AR-W01 (D39, D115 (5)): NOT_MET / missing / malformed -> no quantity
      if (!sw.met) return '<small' + tm('position_size_hint') + '>' + esc(sw.text) + '</small>';
      var g = W.gttNumbers(c.prev_close, c.live, null, rules.stop_loss_from_entry_pct, W.rowTickTable(r.nse_tick, todayIst()), W.rowTickNote(r.nse_tick, todayIst()));   // DH-2b: the stock's own NSE tick
      var q = W.riskQuantity({ capital: sz.capital, risk_pct: sz.risk_pct, buy_limit: g.ok ? g.buy_limit : null, stop_price: g.ok ? g.stop_trigger : null,
        max_stock_pct: sz.max_stock_pct, d22d_cap_pct: sz.d22d_cap_pct, free_cash: sz.free_cash, setup_grade: c.setup_grade, halve_b_on_tickets: c.halve_b_on_tickets });
      if (q.grade_effect === 'WATCH_NO_QUANTITY') return '<small class="warntxt"' + tm('setup_grade') + '>' + esc(q.text) + '</small>';
      var bu = c.budget && typeof c.budget === 'object' ? c.budget : null;     // DH-5 (G205 / G180): the same plan row the ticket uses
      if (bu && bu.quantity === null && (bu.reason === 'FREE_CASH_INVALID' || bu.reason === 'PLAN_FAILED' || bu.reason === 'HELD_NOT_VALUED')) return '<small class="warntxt"' + tm(bu.reason === 'FREE_CASH_INVALID' ? 'free_cash' : 'tickets_sum') + '>' + esc(bu.text) + '</small>';
      if (bu && bu.cut && q.quantity !== null && isNum(bu.quantity) && bu.quantity < q.quantity) {
        var cq = bu.quantity, cv = cq * g.buy_limit;
        return '<b>' + esc(cq) + '</b> share' + (cq === 1 ? '' : 's') + '<br><small class="warntxt"' + tm('tickets_sum') + '>' + esc(bu.text) + '</small><br><small>value ' + pc(Math.round(cv / sz.capital * 10000) / 100) + ' of capital; risk ' +
          inr(Math.round(cq * q.risk_per_share * 100) / 100, 2) + '. Alone it would be ' + esc(q.quantity) + ' shares (' + esc(q.text) + ').</small>';
      }
      if (q.quantity === null) return '<small' + tm('position_size_hint') + '>No quantity: ' + (q.missing.indexOf('CAPITAL') >= 0 ?
        (S.profile ? esc(sz.why || 'no stock-model amount in your profile') + '.' : 'add your Money for stocks on My money (it is the capital).') :
        q.missing.indexOf('MAX_STOCK_PCT_INVALID') >= 0 ? esc(q.text.replace(/^No quantity: /, '')) :      // AR-W21: the reason
        esc(q.missing.join(', ').toLowerCase().replace(/_/g, ' ')) + ' missing.') + '</small>';
      var bind = { RISK: 'the risk limit', MAX_STOCK_PCT: 'your per-stock cap ' + sz.max_stock_pct + '%', D22D_10PCT: 'the D22d ' + q.cap_pct + '% trim level', FREE_CASH: 'your free cash' }[q.binding];
      return '<b>' + esc(q.quantity) + '</b> share' + (q.quantity === 1 ? '' : 's') + '<br><small>risk ' + inr(q.risk_inr, 2) + ' (' + pc(q.risk_pct_of_capital) + ' of ' + inr(sz.capital) + ') · value ' + pc(q.pct_of_capital) +
        ' of capital · limited by ' + esc(bind) + '. Risk ' + esc(sz.risk_pct) + '% from ' + esc(sz.risk_src || 'your profile') + '; stop = the GTT stop trigger ' + nf(g.stop_trigger) + '.</small>' +
        (q.grade_effect === 'HALVED' ? '<br><small' + tm('setup_grade') + '>Halved once for setup grade B (from ' + esc(q.quantity_before_grade) + ' shares; switch ON).</small>' : '') +
        (q.quantity <= 0 ? '<br><small class="warntxt">Less than one share at the buy limit.</small>' : '');
    }, 'Quantity');
  }
  // Stock detail monthly view (G146): month-end closes from the published ~1 year of daily closes; the 10-month
  // average when 10 complete months exist; the 5-year high and 5 years of monthly closes are not published yet.
  // SW-3c (G146, G216, G217): the 5-year monthly view from latest.json month_end_closes (the BUY rows) with the
  // 5-year-high line; a gap month breaks the line (missing, never an earlier close); an early month (no trade at the
  // month end) and the partial last month are hollow dots with their date. Other stocks: the one-year view below.
  function monthEndChartHtml(sym, v) {
    var ms = v.months, vals = ms.map(function (x) { return x.close; }), lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), Wd = 600, Ht = 220, P = 30;
    if (v.high) hi = Math.max(hi, v.high.close);
    var all = [], k = ms[0].month;                      // every calendar month from the first to the last, gaps included
    while (k <= ms[ms.length - 1].month) { all.push(k); var y0 = Number(k.slice(0, 4)), m0 = Number(k.slice(5, 7)); k = (m0 === 12 ? y0 + 1 : y0) + '-' + String(m0 === 12 ? 1 : m0 + 1).padStart(2, '0'); }
    function x(m) { return P + all.indexOf(m) * (Wd - 2 * P) / Math.max(1, all.length - 1); }
    function y(val) { return Ht - P - (val - lo) / Math.max(1e-9, hi - lo) * (Ht - 2 * P); }
    var path = '', prev = null;
    ms.forEach(function (m) { var adj = prev !== null && all.indexOf(m.month) === all.indexOf(prev) + 1; path += (adj ? 'L' : 'M') + x(m.month).toFixed(1) + ' ' + y(m.close).toFixed(1) + ' '; prev = m.month; });
    var dots = ms.map(function (m) {
      var odd = m.partial || m.early;
      return '<circle cx="' + x(m.month).toFixed(1) + '" cy="' + y(m.close).toFixed(1) + '" r="3" class="' + (odd ? 'dot partial' : 'dot') + '"><title>' + esc(m.month) + ': ' + nf(m.close) +
        (m.date ? ' on ' + esc(m.date) : '') + (m.partial ? ' (partial month)' : '') + (m.early ? ' (no trade at the month end)' : '') + '</title></circle>';
    }).join('');
    var last = ms[ms.length - 1];
    return '<svg class="chart" viewBox="0 0 ' + Wd + ' ' + Ht + '" role="img" aria-label="Month-end closes of ' + esc(sym) + ' from ' + esc(ms[0].month) + ' to ' + esc(last.month) + (v.high ? ', 5-year high ' + nf(v.high.close) : '') + '">' +
      '<line x1="' + P + '" y1="' + (Ht - P) + '" x2="' + (Wd - P) + '" y2="' + (Ht - P) + '" class="axis"/>' +
      (v.high ? '<line x1="' + P + '" y1="' + y(v.high.close).toFixed(1) + '" x2="' + (Wd - P) + '" y2="' + y(v.high.close).toFixed(1) + '" class="emaline"/><text x="' + (Wd - P) + '" y="' + (y(v.high.close) - 4).toFixed(1) + '" class="lbl" text-anchor="end">5-year high ' + nf(v.high.close) + ' (' + esc(v.high.date) + ')</text>' : '') +
      '<path d="' + path + '" class="line"/>' + dots +
      '<text x="' + P + '" y="' + (Ht - 8) + '" class="lbl">' + esc(ms[0].month) + '</text><text x="' + (Wd - P) + '" y="' + (Ht - 8) + '" class="lbl" text-anchor="end">' + esc(last.month) + (last.partial ? ' (partial)' : '') + '</text></svg>' +
      '<p class="tiny" id="monthEndNote"><span' + tm('month_end_closes') + '>' + ms.length + ' month-end closes' + (v.from ? ' from ' + esc(v.from) : '') + ' (split/bonus adjusted, not dividend adjusted; ' + esc(v.source || 'NSE') + ', data date ' + esc(v.asof || 'n/a') + ').</span> ' +
      (v.gaps.length ? '<span class="warntxt">Missing months (no trade at all): ' + esc(v.gaps.join(', ')) + '.</span> ' : '') +
      (ms.some(function (m) { return m.early; }) ? 'No trade at the month end (close of an earlier day, date shown): ' + esc(ms.filter(function (m) { return m.early; }).map(function (m) { return m.month + ' (' + (m.date || '?') + ')'; }).join(', ')) + '. ' : '') +
      (last.partial ? esc(last.month) + ' is a partial month (to ' + esc(last.date || '?') + '). ' : '') +
      (!v.dated ? 'This file gives no date for each month-end close. ' : '') +
      (v.high ? '<span' + tm('month_end_closes') + '>5-year high ' + nf(v.high.close) + ' on ' + esc(v.high.date) + ' (highest daily close in the window).</span>' : '') + '</p>';
  }
  function monthlyChartHtml(sym, h, meBlock) {
    return safeCall(function () {
      var me = W.monthEndView(meBlock !== undefined ? meBlock : sec('month_end_closes').v, sym);
      if (me.ok && me.months.length >= 2) return monthEndChartHtml(sym, me);
      if (!h || !h.closes || !h.closes[sym]) return empty(histMissingText(sym));
      var m = W.monthlyCloses(h.dates, h.closes[sym]);
      if (!m.ok || m.months.length < 2) return empty('Not enough monthly closes to draw (' + (m.reason || m.months.length + ' month') + ').');
      var ms = m.months, vals = ms.map(function (x) { return x.close; }), lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), Wd = 600, Ht = 220, P = 30;
      if (m.ma10) { lo = Math.min(lo, m.ma10.value); hi = Math.max(hi, m.ma10.value); }
      function x(i) { return P + i * (Wd - 2 * P) / Math.max(1, ms.length - 1); }
      function y(v) { return Ht - P - (v - lo) / Math.max(1e-9, hi - lo) * (Ht - 2 * P); }
      var path = ms.map(function (v, i) { return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v.close).toFixed(1); }).join(' ');
      var dots = ms.map(function (v, i) { return '<circle cx="' + x(i).toFixed(1) + '" cy="' + y(v.close).toFixed(1) + '" r="3" class="' + (v.partial ? 'dot partial' : 'dot') + '"><title>' + esc(v.month) + ': ' + nf(v.close) + ' on ' + esc(v.date) + (v.partial ? ' (partial month)' : '') + '</title></circle>'; }).join('');
      var last = ms[ms.length - 1];
      return '<svg class="chart" viewBox="0 0 ' + Wd + ' ' + Ht + '" role="img" aria-label="Month-end closes of ' + esc(sym) + ' from ' + esc(ms[0].month) + ' to ' + esc(last.month) + ', low ' + nf(lo) + ', high ' + nf(hi) + '">' +
        '<line x1="' + P + '" y1="' + (Ht - P) + '" x2="' + (Wd - P) + '" y2="' + (Ht - P) + '" class="axis"/>' +
        (m.ma10 ? '<line x1="' + P + '" y1="' + y(m.ma10.value).toFixed(1) + '" x2="' + (Wd - P) + '" y2="' + y(m.ma10.value).toFixed(1) + '" class="emaline"/><text x="' + (Wd - P) + '" y="' + (y(m.ma10.value) - 4).toFixed(1) + '" class="lbl" text-anchor="end">10-month average ' + nf(m.ma10.value) + '</text>' : '') +
        '<path d="' + path + '" class="line"/>' + dots +
        '<text x="' + P + '" y="' + (Ht - 8) + '" class="lbl">' + esc(ms[0].month) + '</text><text x="' + (Wd - P) + '" y="' + (Ht - 8) + '" class="lbl" text-anchor="end">' + esc(last.month) + (last.partial ? ' (partial)' : '') + '</text></svg>' +
        '<p class="tiny"><span' + tm('monthly_view') + '>' + ms.length + ' month-end closes from the published daily closes (about one year)' + (last.partial ? '; ' + esc(last.month) + ' is a partial month (to ' + esc(last.date) + ')' : '') + '.</span> ' +
        (m.ma10 ? '10-month average ' + nf(m.ma10.value) + ' (' + esc(m.ma10.from) + ' to ' + esc(m.ma10.to) + '). ' : '10-month average: not available (' + m.complete + ' complete months). ') +
        '5-year high and 5 years of monthly closes: not available here - ' + (me.reason === 'MONTH_END_SKIPPED' ? 'not published for this stock (' + esc(me.text) + ').' : 'published only for the BUY rows of Today\'s list (month_end_closes).') + '</p>';
    }, 'Monthly view');
  }
  // Position-size hint, in this tab only: D21 weight x your stock-model amount.
  function tlSizeCell(r, sm, rules) {
    var sw = W.switchOnGate(sec('switch_on').v);
    if (!sw.met) return '<small' + tm('position_size_hint') + '>' + esc(sw.text) + '</small>';      // AS-70: D39 first, as in sizeHelperHtml
    var h = W.positionSizeHint(rules, sm.amount);
    if (!h.ok) return '<small>size rule not in the data</small>';
    if (h.amount !== null) return '<b>' + inr(h.amount) + '</b><br><small>' + nf(h.weight_pct, 0) + '% of your stock-model amount ' + inr(sm.amount) + (isNum(r.close) && r.close > 0 ? '; about ' + Math.floor(h.amount / r.close) + ' share(s) at the last close' : '') + '</small>';
    return '<small>' + nf(h.weight_pct, 0) + '% of the amount you assign to the stock model' + (isNum(h.positions) ? ' (' + h.positions + ' positions, equal weight)' : '') + '. ' + (S.profile ? esc(sm.why) + '.' : 'Add your Money for stocks on My money to see rupees.') + '</small>';
  }
  function tlNewsCell(n) {
    if (!n) return '-';
    var out = ['<span class="pill news-' + esc(String(n.status).toLowerCase()) + '"' + tm(NEWS_TERM[n.status] || 'news_status') + '>' + esc(n.status) + '</span>' + (n.status !== 'MISSING' && !n.mentions ? ' <small>no item on this stock</small>' : '')];
    if (n.note) out.push('<small>' + esc(n.note) + '</small>');
    (n.items || []).forEach(function (i) { out.push('<small><b>' + esc(i.polarity || '') + '</b> ' + esc(i.text) + (i.counted === false ? ' <i>(shown, not counted)</i>' : '') + '</small> ' + cite(i)); });
    if (isNum(n.items_total) && n.items_total > (n.items || []).length) out.push('<small>+' + (n.items_total - n.items.length) + ' more on the stock page</small>');
    (n.themes || []).forEach(function (t) { out.push('<small>theme ' + esc(t.label || '') + ': ' + esc(String(t.direction || '').toLowerCase()) + ' (a reason only)</small> ' + cite(t)); });
    return out.join('<br>');
  }
  // DH-1 (G145): the case against the pick - one or two lines on why it could go wrong (display only, never a rule).
  // AR-W19 (Check 2; D111 (10)): wrapped in safeCall like the DH-2 helpers - a malformed case_against /
  // case_against_skipped (a string, an array with a null) gives a note in the Why cell, never a stopped Today page.
  function tlCaseAgainst(r) {
    return safeCall(function () {
      var ls = r.case_against || [], sk = r.case_against_skipped || [];
      if (!Array.isArray(ls) || !Array.isArray(sk)) throw new Error('not a list');
      var off = Array.isArray(r.not_good_enough) && r.not_good_enough.length ? r.not_good_enough : null;      // D196: every point that took the Buy away
      if (off) ls = off;
      if (!ls.length) return '';
      return '<div class="caseagainst"><b' + (off ? tm('not_good_enough') : tm('case_against')) + '>' + (off ? 'Why it is not good enough' : 'Case against') + '</b><ul class="evidence">' + ls.map(function (x) {
        return '<li>' + esc(x.text) + ' <small>' + esc(x.source || 'source not given') + (x.asof ? ', ' + esc(x.asof) : '') + '</small></li>';
      }).join('') + '</ul>' + (sk.length ? '<small>Not checked today: ' + sk.map(function (k) { return esc(String(k.code).replace(/_/g, ' ').toLowerCase()) + ' (' + esc(k.reason) + ')'; }).join('; ') + '.</small>' : '') + '</div>';
    }, 'Case against');
  }
  function tlWhyCell(r) {
    var rs = r.reasons || [];
    return esc(r.reason || '') + tlCaseAgainst(r) + (rs.length ? '<details><summary>Rule, source and date (' + rs.length + ')</summary><ul class="evidence">' + rs.map(function (x) {
      return '<li><b>' + esc(x.layer) + '</b> <span class="rule">' + esc(x.rule) + '</span> ' + esc(x.text) + ' <small>' + esc(x.source || 'source not given') + (x.asof ? ', ' + esc(x.asof) : '') + '</small></li>';
    }).join('') + '</ul></details>' : '');
  }
  var TL_BUY_HEAD = [['Stock', 'todays_buy'], ['Rank', 'layer_quant'], ['Entry, stop-loss and GTT numbers', 'entry_reference'], ['Size by risk (yours)', 'position_size_hint'],
    ['News', 'news_status'], ['Checks passed', 'checks_passed'], ['Why', 'todays_reason'], ['My decision', 'decision_journal']];
  var TL_WATCH_HEAD = [['Stock', 'todays_watch'], ['Rank', 'layer_quant'], ['Blocked by', 'blocked_by'], ['News', 'news_status'], ['Checks passed', 'checks_passed'], ['Why', 'todays_reason'], ['My decision', 'decision_journal']];
  var TL_OWN_HEAD = [['Stock', 'todays_your_stocks'], ['Verdict', 'verdict_hold'], ['Why', 'todays_reason'], ['Rank', 'rank'], ['Checks passed', 'checks_passed'], ['My decision', 'decision_journal']];
  var VERDICT_ORDER = { SELL: 0, TRIM: 1, WATCH: 2, BUY: 3, HOLD: 4, NOT_RATED: 5 };
  // One "i" per kind of item under the table, instead of one in every cell.
  function tlLegend() {
    return '<p class="hint codelegend">In these tables: <span' + tm('rank') + '>rank</span> · <span' + tm('quality_pct') + '>Q = quality percentile</span> · <span' + tm('momentum_pct') + '>M = momentum percentile</span> · ' +
      '<span' + tm('decision') + '>quant label</span> · <span' + tm('stop_reference') + '>stop-loss rule D22b</span> · <span' + tm('checks_passed') + '>checks passed</span> · ' +
      '<span' + tm('news_citation') + '>paper, page and date</span> · <span' + tm('news_not_counted') + '>shown, not counted</span> · <span' + tm('theme_mention') + '>theme</span> · ' +
      '<span' + tm('todays_sources') + '>Rule, source and date</span> · <span' + tm('paper_ledger') + '>model paper ledger</span></p>';
  }
  // A small heading inside the WATCH box, with its own "i".
  // SW-3c (G221; Jay's yes, 17 Dec 2026): the case-against step faulted today - say so above the BUY rows.
  function caseFaultHtml(t) {
    return safeCall(function () {
      var caf = W.caseAgainstFaultView(t);
      return caf ? '<p class="warntxt" role="status" id="tlCaseFault"><b' + tm('case_against_fault') + '>Case against: not checked today.</b> ' + esc(caf.text) + '</p>' : '';
    }, 'Case-against fault');
  }
  // SW-3c (G016 render; D65): every stock an expert called that is outside the rank band gets its own analysed row
  // (todays_list.expert_called[]): rank, why it is WATCH, the call with its source, news and checks. At most WATCH.
  var TL_EXPERT_HEAD = [['Stock', 'stock_call'], ['Rank', 'layer_quant'], ['Blocked by', 'blocked_by'], ['Call and source', 'stock_call'], ['News', 'news_status'], ['Checks passed', 'checks_passed'], ['My decision', 'decision_journal']];
  function expertCalledHtml(t) {
    return safeCall(function () {
      var rows = Array.isArray(t.expert_called) ? t.expert_called : [];
      if (!rows.length) return '';
      var total = isNum(t.expert_called_total) ? t.expert_called_total : rows.length;
      return '<div id="tlExperts">' + tlGroupHead('tlGroupExperts', 'stock_call', 'Stocks experts called, outside the buy band', rows.length,
        'Analysed like any candidate; at most WATCH unless the normal BUY rules pass (D65, D18: a call never makes a buy by itself).' + (total > rows.length ? ' Showing ' + rows.length + ' of ' + total + '.' : '')) +
        rtable(TL_EXPERT_HEAD, rows.map(function (r) {
          var calls = (Array.isArray(r.calls) ? r.calls : []).map(function (c) {
            return '<small><b>' + esc(c.call || c.action || 'call') + '</b>' + futuresText(c) + ' ' + esc(c.expert || 'not named') + (c.firm ? ' (' + esc(c.firm) + ')' : '') +
              (isNum(c.target) ? ', target ' + nf(c.target) + unverifiedHtml(c) : '') + (isNum(c.stop_loss) ? ', stop ' + nf(c.stop_loss) + unverifiedHtml(c) : '') + ' ' + cite(c) + '</small>';
          });
          if (isNum(r.calls_total) && r.calls_total > calls.length) calls.push('<small>+' + (r.calls_total - calls.length) + ' more</small>');
          return [tlStockCell(r.symbol, r.name, r.sector) + (r.in_universe === false ? '<br><small class="warntxt">not in the engine universe</small>' : ''),
            tlRankCell(r), codeChips(r.blocked_by), calls.join('<br>') || '-', tlNewsCell(r.news), checksHtml(r.checks), journalListCell(r, 'EXPERT')];
        }), 'todaystable') + '</div>';
    }, 'Expert-called stocks');
  }
  function tlGroupHead(id, term, text, n, note) {
    return '<h4 class="tlgroup" id="' + id + '"><span' + tm(term) + '>' + esc(text) + '</span> <small>(' + n + ')</small></h4>' + (note ? '<p class="hint tlgroupnote">' + note + '</p>' : '');
  }
  // "New" on a BUY row (D195), and one quiet line when there is no mark today.
  function newChip(r) { return W.isNewRow(r) ? '<br><span class="pill newmark"' + tm('new_mark') + '>New</span>' : ''; }
  function newNoteHtml(t, id) { var n = W.newMarkNote(t); return n ? '<p class="hint" id="' + id + '">' + esc(n) + '</p>' : ''; }
  // The list as the page shows it: with a reason for no new buys (old, paused, red light ...) no row is a BUY (09-2).
  function shownList() { return W.blockBuyRows(sec('todays_list').v, noNewBuys(), ''); }
  // D197: the room in one stock you own, on the list as the page shows it. Price = today's live quote of the list, else the row's
  // close.
  function ownRoom(t, sym) {
    var row = ((t && t.buy) || []).filter(function (r) { return r && r.symbol === sym; })[0] || null, q = row ? guardQuote(t, sym) : null;
    return W.roomInStock({ on_list: !!row, box: S.box, held: W.heldStockCost(S.holdings, notLoadedStocks()), cost: W.paidForStock(S.holdings, sym),
      price: q && isNum(q.ltp) ? q.ltp : row ? row.close : null, rules: sec('sell_rules').v || {} });
  }
  function ownVerdicts(hv) {
    var out = {};
    W.groupHoldings(hv.filter(function (x) { return x.it.h.type === 'STOCK'; }).map(function (x) { return { id: x.it.h.id, type: 'STOCK', verdict: x.v.verdict }; })).forEach(function (g) { out[g.id] = g.verdict; });
    return out;
  }
  function newsMissing(t) { var ns = t && t.news_status; return !ns || ns.layer === 'FAILED' || (ns.overall !== 'READ' && ns.overall !== 'PARTIAL'); }
  // One verdict per holdings row, in this tab only. Returns [{ it, v, alerts, shown, checks }], SELL first. AS-50: shown = the
  // alerts as every place prints them (Today's list, the card on Today, the card on My money), so they cannot differ.
  function holdingVerdicts(pf) {
    var algo = sec('algo').v, sn = sec('stock_news').v, asof = sec('data_asof').v, D = currentDoc();
    var rows = pf.items.map(function (it) {
      var h = it.h, alerts = it.alerts.slice();
      if (h.type === 'STOCK') {
        var d = W.demergerAlert(h, it.row), ce = W.cashEventAlert(h, it.row), ta = W.triageAlert(it.tri);
        if (d) alerts.push(d);
        if (ce) alerts.push(ce);                    // G140 / G158: unread dividend / rights amount after the buy date
        if (ta) alerts.push(ta);
        if (it.row && !isNum(it.close)) alerts.push({ code: 'PRICE_MISSING', rule: 'DATA', severity: 'WATCH', text: 'No close for this stock in the data: the stop-loss and trim rules are not checked today.' });
        if (it.high && it.high.partial) alerts.push({ code: 'TRAIL_PARTLY_CHECKED', rule: 'D22b', severity: 'INFO', text: 'The trailing stop is only partly checked: the price history in the file does not reach back to your buy date.' });
        alerts = alerts.concat(W.algoPositionAlerts(h, algo, asof), W.algoNotCheckedAlerts(h, algo), W.newsPositionAlerts(h.id, sn),
          W.surveillancePositionAlerts(h.id, sec('surveillance_series').v));   // NR-3 (G022)
      }
      var v = W.holdingVerdict(alerts, { holdingType: h.type });
      return { it: it, v: v, alerts: alerts, room: null, shown: W.shownAlerts(alerts, { holdingType: h.type }), checks: h.type === 'STOCK' ? W.checksPassed(W.checkInputs(D, h.id)) : null };
    });
    // D197: Buy on a stock you own, per stock - only when every lot of it says HOLD (buyForLots) and there is room for a share
    var t = shownList(), lots = {};
    rows.forEach(function (x) { if (x.it.h.type === 'STOCK') (lots[x.it.h.id] = lots[x.it.h.id] || []).push(x); });
    Object.keys(lots).forEach(function (sym) {
      var room = W.buyForLots(lots[sym].map(function (x) { return x.v.verdict; }), ownRoom(t, sym), lots[sym].map(function (x) { return holdingFacts(x).trail_checked; }));
      if (room) lots[sym].forEach(function (x) { x.room = room; x.v = W.holdingVerdict(x.alerts, { holdingType: 'STOCK', buy: room }); });
    });
    rows.sort(function (a, b) { return VERDICT_ORDER[a.v.verdict] - VERDICT_ORDER[b.v.verdict] || (a.it.h.id < b.it.h.id ? -1 : a.it.h.id > b.it.h.id ? 1 : 0); });
    return rows;
  }
  // the reasons of one holdings row: those that decided first, then the rest (Today's list and the opened row of UI-1)
  function holdingWhy(x) {
    var it = x.it, h = it.h, row = it.row, v = x.v;
    var basis = x.shown.filter(function (a) { return v.basis.indexOf(a.code) >= 0; });
    var rest = x.shown.filter(function (a) { return v.basis.indexOf(a.code) < 0 && (a.severity !== 'INFO' || (a.code !== 'PROFIT_ALERT' && a.code !== 'PROFIT_REVIEW') || v.verdict === 'HOLD' || v.verdict === 'BUY'); });
    var line = function (a, strong) { return (strong ? '<b>' : '<small>') + '<span class="rule"' + tm(ALERT_TERM[a.code] || 'sell_alert') + '>' + esc(a.rule) + '</span> ' + esc(a.text) + (strong ? '</b>' : '</small>'); };
    var room = x.room && x.room.state !== 'NOT_ON_LIST' ? ['<b><span class="rule"' + tm('verdict_buy') + '>D197</span> ' + esc(x.room.text) + '</b>'] : [];
    return room.concat(basis.map(function (a) { return line(a, true); })).concat(rest.map(function (a) { return line(a, false); })).join('<br>') ||
      (h.type !== 'STOCK' ? 'Mutual fund: the stock sell rules do not apply to it; see My money.' : 'No sell, trim or watch rule fired' + (row && isNum(row.rank) ? ' (rank ' + esc(row.rank) + ', ' + esc(W.zoneWord(row.decision)) + ')' : '') + '.');
  }
  function holdingRows(rows) {
    return rows.map(function (x) {
      var it = x.it, h = it.h, row = it.row, v = x.v, why = holdingWhy(x);
      var cells = [tlStockCell(h.id, h.name, row && row.sector) + (h.algo_strategy ? '<br><small>marked as an algo position: ' + esc(h.algo_strategy) + '</small>' : ''),
        '<span class="pill verdict-' + esc(v.verdict.toLowerCase()) + '"' + tm(VERDICT_TERM[v.verdict] || 'verdict_hold') + '>' + esc(v.verdict.replace('_', ' ')) + '</span>' + (v.rules.length ? '<br><small>' + esc(v.rules.join(', ')) + '</small>' : ''),
        why, row ? tlRankText({ rank: row.rank, quality_pct: (row.components || {}).quality_pct, momentum_pct: (row.components || {}).momentum_pct }) : '<small>not in the data</small>',
        x.checks ? checksHtml(x.checks) : '<small>not a stock</small>',
        h.type === 'STOCK' && HELD_JOURNAL[v.verdict] && S.filesOrigin !== 'SAMPLE' ? journalCell(h.id, HELD_JOURNAL[v.verdict], it.close, it.asof) : '<small>-</small>'];
      cells.cls = 'holding v-' + v.verdict.toLowerCase();
      return cells;
    });
  }
  /* ---------- Batch I (G270, D178): the decision journal - this tab and Jay's own CSV file only ----------
   * Never in a request, never in browser storage, and no rule, rank, size or ticket reads it. */
  var HELD_JOURNAL = { SELL: 'SELL', TRIM: 'TRIM', WATCH: 'HELD_WATCH', BUY: 'BUY' };      // a Buy on a stock you own is the same line as its BUY row
  var JOURNAL_WORDS = { BUY: 'BUY row', WATCH: 'WATCH row', EXPERT: 'Expert call', SELL: 'SELL (your stock)', TRIM: 'TRIM (your stock)', HELD_WATCH: 'WATCH (your stock)', taken: 'Taken', skipped: 'Skipped', changed: 'Changed' };
  // the day the list is for (an evening list: the next session); without a list, today
  function journalDay() { var t = sec('todays_list').v || {}; return W.isDate(t.valid_from) ? t.valid_from : W.isDate(String(t.published_ist || '').slice(0, 10)) ? t.published_ist.slice(0, 10) : todayIst(); }
  function journalEntry(key) { return S.journal.filter(function (e) { return W.journalKey(e) === key; })[0] || null; }
  function journalCellInner(key) {
    var r = S.journalRows[key], e = journalEntry(key), who = r.symbol + ', ' + JOURNAL_WORDS[r.action];
    return W.JOURNAL_DECISIONS.map(function (d) {
      return '<button type="button" class="jrb" data-jd="' + d + '" aria-pressed="' + (e && e.decision === d ? 'true' : 'false') + '" aria-label="' + esc(JOURNAL_WORDS[d] + ': ' + who) + '">' + JOURNAL_WORDS[d] + '</button>';
    }).join('') + (e ? '<input type="text" class="input jrw" maxlength="' + W.JOURNAL_REASON_MAX + '" placeholder="Why? (a few words)" aria-label="' + esc('Reason: ' + who) + '" value="' + esc(e.reason) + '">' : '');
  }
  function journalCell(symbol, action, close, closeDate) {
    var row = { list_date: journalDay(), symbol: symbol, action: action, list_close: isNum(close) ? close : null, close_date: closeDate || null }, key = W.journalKey(row);
    S.journalRows[key] = row;
    return '<div class="jr" data-jkey="' + esc(key) + '">' + journalCellInner(key) + '</div>';
  }
  // a row of the published list; never on a SAMPLE row
  function journalListCell(r, action) { return sec('todays_list').o === 'REAL' ? journalCell(r.symbol, action, r.close, r.close_asof) : '<small>real list only</small>'; }
  function journalChanged() { S.journalUnsaved++; S.journalNote = ''; renderJournalStatus(); }
  function journalPress(btn) {
    var box = btn.closest('.jr'), key = box.getAttribute('data-jkey'), d = btn.getAttribute('data-jd'), e = journalEntry(key), stamp = nowIst().slice(0, 16) + '+05:30';
    if (!S.journalRows[key]) return;
    if (e && e.decision === d) S.journal = S.journal.filter(function (x) { return x !== e; });            // the same button again takes it back
    else if (e) { e.decision = d; e.saved_ist = stamp; }
    else S.journal.push(Object.assign({}, S.journalRows[key], { decision: d, reason: '', saved_ist: stamp }));
    Array.prototype.forEach.call(document.querySelectorAll('.jr'), function (x) { if (x.getAttribute('data-jkey') === key) x.innerHTML = journalCellInner(key); });
    var again = box.querySelector('[data-jd="' + d + '"]'); if (again) again.focus();
    journalChanged();
  }
  function journalType(input) {
    var key = input.closest('.jr').getAttribute('data-jkey'), e = journalEntry(key);
    if (!e) return;
    e.reason = W.journalReason(input.value);
    Array.prototype.forEach.call(document.querySelectorAll('.jr'), function (x) { var i = x.getAttribute('data-jkey') === key && x.querySelector('.jrw'); if (i && i !== input) i.value = input.value; });
    journalChanged();
  }
  function renderJournalStatus() {
    var n = S.journal.length;
    el('journalStatus').innerHTML = (n ? '<p class="' + (S.journalUnsaved ? 'warntxt' : 'good') + '">' + n + ' decision' + (n === 1 ? '' : 's') + ' in this tab' + (S.journalUnsaved ? ', <b>not saved yet</b>: press "Save my journal (CSV)" before you close it.' : '.') + '</p>' :
      S.journalUnsaved ? '<p class="warntxt">No decision left in this tab; the change is <b>not saved yet</b>.</p>' : '<p class="hint">No decision in this tab yet.</p>') + S.journalNote;
  }
  function saveJournal() {
    if (!S.journal.length && !S.journalUnsaved) { S.journalNote = '<p class="hint">Nothing to save yet.</p>'; renderJournalStatus(); return; }
    var blob = new Blob([W.journalCsv(S.journal)], { type: 'text/csv' }), a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'decision_journal.csv';
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
    S.journalUnsaved = 0;
    S.journalNote = '<p class="good">Saved as decision_journal.csv on your device; nothing was sent anywhere. It holds every decision, so next time load only the newest file.</p>';
    renderJournalStatus();
  }
  function loadJournal(text, name) {
    var r = W.parseJournalCsv(text, todayIst()), m = W.mergeJournal(S.journal, r.entries);
    S.journal = m.entries;
    S.journalNote = '<p class="' + (r.entries.length ? 'good' : 'bad') + '">' + esc(name) + ': ' + m.added + ' decision(s) added' + (m.kept ? ', ' + m.kept + ' already in this tab and kept as they are here' : '') + '.</p>' +
      (r.errors.length ? '<p class="bad">Lines to look at (never guessed): ' + esc(r.errors.join('; ')) + '</p>' : '');
    renderPage(S.page);
  }
  // Performance: every decision against the published closes, from the close of the list's own day to the latest one
  var JOURNAL_STATUS_WORDS = { WAIT: 'waiting for a later close', TOO_OLD: 'older than the published year of closes', NOT_IN_FILE: 'no closes for this stock in the data', CHECK_BY_HAND: 'check by hand: a demerger, dividend, rights issue or price jump since' };
  function renderJournalPerf() {
    var box = el('journalPerf');
    if (!S.journal.length) { box.innerHTML = empty('No decisions in this tab. Mark rows on Today, or load your decision_journal.csv there.'); return; }
    var rh = useReal() ? side('hist') : null;
    if (!rh || !rh.ok) { box.innerHTML = empty(rh ? rh.text : 'Your decisions are compared with real closes only: switch the data mode to Auto.'); return; }
    var o = W.journalOutcome(S.journal, rh.h, function (s) { var f = findRow(s); return f && f.w; });
    var move = function (x) { return isNum(x) ? '<b class="' + sgn(x) + '">' + (x > 0 ? '+' : '') + pc(x) + '</b>' : '<small>-</small>'; };
    var left = {}; o.rows.forEach(function (x) { if (x.status !== 'OK') left[x.status] = (left[x.status] || 0) + 1; });
    var short = { WAIT: 'waiting', TOO_OLD: 'too old', NOT_IN_FILE: 'not in the data', CHECK_BY_HAND: 'to check by hand' };
    var note = Object.keys(short).filter(function (k) { return left[k]; }).map(function (k) { return left[k] + ' ' + short[k]; }).join(', ');
    box.innerHTML = '<p class="hint pad">Price move from the close of the list\'s own day to the close of ' + esc(o.last_close) + '. Plain averages, before charges, tax and dividends, over different lengths of time. For a SELL or TRIM row a fall after it is good for you.' + (note ? ' Without a move: ' + esc(note) + '.' : '') + '</p>' +
      rtable([['Row', 'journal_outcome'], ['What you did', 'decision_journal'], ['Decisions', 'journal_outcome', 'num'], ['With a move', 'journal_outcome', 'num'], ['Average move', 'journal_outcome', 'num'], ['Went up', 'journal_outcome', 'num']],
        o.groups.map(function (g) { return [esc(JOURNAL_WORDS[g.action]), esc(JOURNAL_WORDS[g.decision]), String(g.count), String(g.priced), move(g.avg_move_pct), g.priced ? g.up + ' of ' + g.priced : '<small>-</small>']; })) +
      '<details class="pad"><summary>Every decision (' + o.rows.length + ')</summary>' +
      rtable([['List of', 'decision_journal'], ['Stock', 'decision_journal'], ['Row', 'journal_outcome'], ['What you did', 'decision_journal'], ['Why', 'decision_journal'], ['Move since', 'journal_outcome', 'num']],
        o.rows.slice().sort(function (a, b) { return a.entry.list_date < b.entry.list_date ? 1 : a.entry.list_date > b.entry.list_date ? -1 : 0; }).map(function (x) {
          var e = x.entry;
          return [esc(e.list_date), '<a class="sym" href="#/stock/' + encodeURIComponent(e.symbol) + '">' + esc(e.symbol) + '</a>', esc(JOURNAL_WORDS[e.action]), esc(JOURNAL_WORDS[e.decision]), esc(e.reason) || '<small>-</small>',
            x.status === 'OK' ? move(x.move_pct) + '<br><small>' + nf(x.start_close) + ' on ' + esc(x.start_date) + ' to ' + nf(x.end_close) + ' on ' + esc(x.end_date) + '</small>' : '<small>' + esc(JOURNAL_STATUS_WORDS[x.status]) + '</small>'];
        })) + '</details>';
  }
  /* ---------- batch B3 L.3: order tickets, worked out in this tab only (the site never places an order) ---------- */
  function guardQuote(t, sym) { return W.buyQuote(t, sym, todayIst()); }   // 09-4: only a quote taken today (IST)
  function ticketRows(t, pf, rules, sm) {
    var T = taxCtx(), today = todayIst(), out = [], plan = S.buyPlan || safePlan(t, rules, sm);
    var dp = S.profile && S.profile.broker ? S.profile.broker.dp_charge_inr : null;
    var common = { rules: rules, tc: T.tc, today: today, long_term_months: T.tax && T.tax.longTermMonths, dp_charge_inr: isNum(dp) ? dp : null };
    ((t && t.buy) || []).forEach(function (r) {
      var q = guardQuote(t, r.symbol), ms = modelSizing(sm, rules);
      out.push(W.orderTicket(Object.assign({}, common, { side: 'BUY', symbol: r.symbol, sizing: ms, budget: plan.by[r.symbol] || null, tick_table: W.rowTickTable(r.nse_tick, today), tick_note: W.rowTickNote(r.nse_tick, today), switch_on: sec('switch_on').v,
        setup_grade: gradeOf(r), halve_b_on_tickets: halveOn(t),   // DH-4 (G167)
        prev_close: q && isNum(q.prev_close) ? q.prev_close : r.close, live: q ? q.ltp : null, live_text: q ? q.time_text : null })));
    });
    if (!S.holdings.length) return out;
    // 09-9: your lots per demat, oldest first (the same table as My money): a sale takes the oldest shares, whichever row fired
    var inp = taxLotsInputs(pf), fifo = W.taxLots(inp.rows, inp.prices, today, T.tc), sells = {}, hv = holdingVerdicts(pf);
    var baseOf = function (it, side) {
      return Object.assign({}, common, { side: side, symbol: it.h.id, prev_close: it.close, live: null, buy_date: it.h.buy_date,
        live_quote: W.liveSellQuote(sec('live_prices').v, it.h.id, today) });   // G074: the live price of latest.json live_prices (same IST day only); none -> no limit printed, with the reason
    };
    var usable = function (x) { return x.it.h.type === 'STOCK' && x.it.pos && x.it.pos.ok; };
    hv.forEach(function (x) {
      var it = x.it, acct = it.h.account || null, key = it.h.id;
      if (x.v.verdict !== 'SELL' || !usable(x)) return;
      sells[key] = sells[key] || [];
      if (sells[key].some(function (s) { return s.account === acct; })) return;      // one ticket for all SELL lots of one stock in one demat (one DP charge)
      var same = hv.filter(function (y) { return y.it.h.type === 'STOCK' && y.it.h.id === key && (y.it.h.account || null) === acct; });
      var qty = same.filter(function (y) { return y.v.verdict === 'SELL' && usable(y); }).reduce(function (a, y) { return a + y.it.pos.quantity; }, 0);
      var base = baseOf(it, 'SELL'), extra = null;
      base.quantity = qty;
      if (same.length > 1) {
        var g = fifo.groups.filter(function (q) { return q.type === 'STOCK' && q.id === key && q.account === acct; })[0], sale = W.fifoSale(g, qty);
        base.lots = sale.ok ? sale.lines : null;
        extra = sale.ok ? sale.text : null;
      }
      var tkt = W.orderTicket(base);
      if (extra && tkt.notes) tkt.notes.unshift(extra);
      sells[key].push({ account: acct, quantity: qty, ticket: tkt });
      out.push(tkt);
    });
    // 07-2: a red-flag or rank SELL of a lot whose price holds an unexplained jump keeps its ticket, without a worked-out quantity
    hv.forEach(function (x) {
      if (x.v.verdict !== 'SELL' || x.it.h.type !== 'STOCK' || x.it.cb.status !== 'PRICE_JUMP_REVIEW') return;
      var note = 'No quantity worked out: the price may include a split or bonus. Take the quantity your broker app shows for this lot.';
      out.push({ side: 'SELL', symbol: x.it.h.id, ok: true, quantity: null, limit: null, reason: 'check the price by hand', notes: [note], text: 'SELL ' + x.it.h.id + ': ' + note });
    });
    // The TRIM of each stock (G072: once per stock, on the summed weight, oldest lot first). Shares already in today's SELL
    // tickets count towards it; only the rest is a TRIM ticket. The row that carries the TRIM may itself say SELL.
    hv.forEach(function (x) {
      var it = x.it, sold = sells[it.h.id] || [];
      var due = usable(x) && W.holdingVerdict(x.alerts.filter(function (a) { return a && a.severity !== 'SELL'; }), { holdingType: it.h.type }).verdict === 'TRIM';
      if (!due) return;
      var multi = it.groupRows && it.groupRows.length > 1;
      if (sold.length && !multi) return;                // its only lot is already sold in full
      var base = baseOf(it, 'TRIM'), extra = null, shared = 0;
      if (multi) {
        var lots = W.trimLots(it.groupRows.map(function (j) {
          var o = pf.items[j]; return { index: j, quantity: o.pos && o.pos.ok ? o.pos.quantity : null, buy_date: o.h.buy_date, account: o.h.account || null }; }), it.groupWeight, rules.trim_to_weight_pct, sold, pf.tot.cash_counted);
        if (lots.ok && lots.sold > 0 && lots.quantity <= 0) {
          if (lots.sold < lots.total_quantity) sold[0].ticket.notes.unshift(lots.text);
          return;
        }
        if (lots.ok && lots.sold > 0 && W.trimTooSmall(lots.quantity, it.close, rules)) {      // audit 1 (P10-6)
          sold[0].ticket.notes.unshift('The trim back to ' + rules.trim_to_weight_pct + '% needs ' + lots.quantity + ' more, too small for an order of its own: no extra TRIM ticket.');
          return;
        }
        base.quantity = lots.ok ? lots.quantity : null;
        base.lots = lots.ok ? lots.lines : null;
        // AS-60: one DP charge per demat account, stock and day; a demat with a SELL ticket of this stock already has it
        if (lots.ok && lots.lines.length) {
          var accts = {};
          lots.lines.forEach(function (l) { accts[l.account || ''] = 1; });
          base.dp_charges = Object.keys(accts).filter(function (a) { return !sold.some(function (s) { return (s.account || '') === a; }); }).length;
          shared = Object.keys(accts).length - base.dp_charges;
        }
        extra = lots.ok ? lots.text + (shared && base.dp_charges ? ' ' + shared + ' of these demats already has its DP charge on your SELL ticket.' : '') : 'Lots of this stock could not be split (a lot has no valid quantity or buy date): no quantity.';
      } else base.quantity = W.trimQuantity(it.pos.quantity, it.weight, rules.trim_to_weight_pct, pf.tot.cash_counted);
      var tkt = W.orderTicket(base);
      if (extra && tkt.notes) tkt.notes.unshift(extra);
      out.push(tkt);
    });
    return out;
  }
  function ticketTable(tk) {
    return rtable([['Order', 'order_ticket'], ['Quantity', 'order_ticket'], ['Limit price', 'safe_limit'], ['Stop-loss (GTT)', 'stop_reference'], ['Charges', 'dp_charge'], ['Tax', 'tax_term']], tk.map(function (x) {
      return [esc(x.side === 'TRIM' ? 'SELL (trim)' : x.side) + ' <a class="sym" href="#/stock/' + encodeURIComponent(x.symbol) + '">' + esc(x.symbol) + '</a>',
        x.quantity === null || x.quantity === undefined ? '<small>' + esc(x.notes.join(' ') || x.reason || 'not known') + '</small>' : '<b>' + esc(x.quantity) + '</b>' + (x.notes.length ? '<br><small>' + esc(x.notes.join(' ')) + '</small>' : '') +
        (x.side === 'BUY' && x.sizing && x.sizing.quantity !== null ? '<br><small' + tm('position_size_hint') + '>' + esc(x.sizing.text) + '</small>' : ''),
        x.limit ? (x.limit.price === null ? '<b class="warntxt">not set</b>' : '<b>' + nf(x.limit.price) + '</b>') + '<br><small>' + esc(x.limit.text) + '</small>' : '<small>' + esc(x.reason || 'n/a') + '</small>',
        '<small>' + esc(x.gtt_stop ? x.gtt_stop.text : '-') + '</small>',
        '<small>' + esc(x.cost ? x.cost.text : '-') + (x.cost && x.cost.dp_text ? '<br>' + esc(x.cost.dp_text) : '') + '</small>',
        '<small>' + esc(x.tax ? x.tax.text : x.side === 'BUY' ? 'a buy: no tax now' : '-') + '</small>'];
    }), 'todaystable');
  }
  function renderTickets(t, pf, rules, sm) {
    var box = el('tlTickets');
    if (!box) return;
    var tk = ticketRows(t, pf, rules, sm);
    S.tickets = tk;
    if (!tk.length) { box.innerHTML = '<p class="hint">No ticket today: tickets appear for BUY rows and for your holdings marked SELL or TRIM. The site never places an order.</p>'; return; }
    var dpSet = S.profile && S.profile.broker && isNum(S.profile.broker.dp_charge_inr);
    box.innerHTML = '<p class="hint"><span' + tm('order_ticket') + '>Worked out in this tab from the list and your own files</span>; nothing leaves the browser. <span' + tm('safe_limit') + '>Limit = a safe ceiling (BUY); a SELL limit only from a live price (about 0.5% below it), judgement</span>. ' +
      (dpSet ? '' : '<span class="warntxt"' + tm('dp_charge') + '>DP charge not set</span> (add broker.dp_charge_inr to your profile): it is left out of the sell charges. ') +
      'You place every order yourself in your broker app; the site never asks for a broker login.</p>' +
      ticketTable(tk) +
      '<div class="btnrow"><button type="button" class="btn ghost" id="copyTickets" data-term="order_ticket">Copy list</button> <span id="copyStatus" role="status"></span></div>';
  }
  function copyTickets() {
    var t = sec('todays_list').v || {}, text = W.ticketListText(S.tickets || [], { signal_close: t.signal_close });
    var done = function (ok) { var e = el('copyStatus'); if (e) e.textContent = ok ? 'Copied to your clipboard (nothing was sent anywhere).' : 'Copy failed: select the table and copy it yourself.'; };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
    else done(false);
  }
  /* ---------- batch B3 L.4: holdings as-of date and the backup file (this tab only) ---------- */
  function renderAsOf() {
    var n = el('holdingsAsOfNote');
    if (!n) return;
    var parts = [];
    if (S.holdings.length) {
      var v = W.holdingsAsOfView(S.holdingsAsOf, todayIst());
      parts.push('<p class="' + (v.state === 'OK' ? 'good' : 'warntxt') + '" id="holdingsAsOfText"><span' + tm('holdings_asof') + '>' + esc(v.text) + '</span></p>');
    }
    var what = [S.profile ? 'profile' : '', S.holdings.some(W.hasTags) ? 'tags' : ''].filter(Boolean).join(' and ');   // AS-58: only what there is to back up
    if (what && !S.backedUp && S.filesOrigin !== 'SAMPLE' && S.profileOrigin !== 'SAMPLE')
      parts.push('<p class="hint" id="backupReminder"><span' + tm('backup_file') + '>Back up your ' + what + '</span>: press "Download backup" (a file on your device; nothing is uploaded).</p>');
    n.innerHTML = parts.join('');
  }
  function downloadBackup() {
    if (!S.profile && !S.holdings.length) { status('Nothing loaded to back up.', true); return; }
    var now = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 19) + '+05:30';
    var doc = W.backupDoc(S.profile, S.holdings, now);
    var blob = new Blob([JSON.stringify(doc, null, 1) + '\n'], { type: 'application/json' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'marketmind_backup_' + now.slice(0, 10) + '.json';
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
    S.backedUp = true; renderAsOf();
  }
  // the cells of one BUY row, without "My decision" (the list adds it; the opened row of UI-1 does not repeat it)
  function buyCells(t, r, rules, sm, hc) {
    return [tlStockCell(r.symbol, r.name, r.sector, r.position) + newChip(r) + sectorTrendChip(r.sector_trend) + setupGradeChip(r.setup_grade), tlRankCell(r), tlEntryCell(r, rules) + '<br>' + buyHelpersHtml(r, hc),
      isNum(hc.sizing.capital) ? sizeHelperHtml(r, hc) : tlSizeCell(r, sm, rules), tlNewsCell(r.news), checksHtml(r.checks), tlWhyCell(r)];
  }
  function renderTodaysList(pf) {
    S.journalRows = {}; renderJournalStatus();
    var T = sec('todays_list'), t = T.v;
    t = W.blockBuyRows(t, noNewBuys(), freshness().reasons.join('; '));   // 09-2 (D26): any no-new-buys reason -> no BUY row, size or ticket
    setBadge('tlBadge', T.o);
    var rules = sec('sell_rules').v || {};
    // ---- your holdings: worked out here whether or not the engine published the list
    var own = el('tlOwn'), hv = S.holdings.length ? holdingVerdicts(pf) : [], ownV = withUnread(ownVerdicts(hv), t);
    S.ownRooms = {};
    hv.forEach(function (x) { if (x.v.verdict === 'BUY' && x.room) S.ownRooms[x.it.h.id] = x.room.room; });
    if (!S.holdings.length) own.innerHTML = '<p class="hint"><span' + tm('holdings_file') + '>Load your holdings.csv on <a href="#/portfolio">My money</a></span> to see SELL / TRIM / HOLD / WATCH for each of your stocks here. It never leaves your device.</p>';
    else {
      var n = {};
      hv.forEach(function (x) { n[x.v.verdict] = (n[x.v.verdict] || 0) + 1; });
      own.innerHTML = '<p class="hint" id="tlOwnCounts"><b>' + ['SELL', 'TRIM', 'WATCH', 'BUY', 'HOLD', 'NOT_RATED'].filter(function (k) { return n[k]; }).map(function (k) { return n[k] + ' ' + k.replace('_', ' '); }).join(' · ') +
        '.</b> <span' + tm('verdict_sell') + '>SELL only for a stop-loss, a CONFIRMED red flag, a rank exit at the weekly check (it stays until the next one), or an algo exit on a row you marked as an algo position</span>; above the trim level is TRIM; everything in doubt is WATCH. <span' + tm('verdict_buy') + '>BUY only when the stock is on today\'s Buy list, no other rule speaks and there is room under your share for one stock</span>.' +
        (newsMissing(t) ? ' <span' + tm('check_newspapers') + '>Newspapers were not read today</span>: that is its own pill, not a penalty on the others.' : '') + ' <span' + tm('algo_strategy_column') + '>Mark an algo position</span> with the optional column algo_strategy.</p>' +
        rtable(TL_OWN_HEAD, holdingRows(hv), 'todaystable') + '<p class="tiny"' + tm('research_label') + '>Research labels. You decide and place any order yourself.</p>';
    }
    if (!t) {
      // A real file without the section (written before batch 5, or the list could not be built in that run).
      el('tlMeta').innerHTML = '<p class="empty" id="tlNotPublished"><b' + tm('todays_list_not_published') + '>Today\'s list not published yet.</b> ' + esc(T.why || 'It is not in the data.') +
        ' The rank table and the model actions below are still shown.</p>';
      ['tlNews', 'tlBuy', 'tlWatch', 'tlHonesty', 'tlFoot'].forEach(function (id) { el(id).innerHTML = ''; });
      el('tlWatchN').textContent = '0'; el('tlWatchBox').hidden = true; el('tlBuyHead').hidden = true;
      S.buyPlan = null;
      renderTickets(null, pf, rules, stockModelAmount());
      renderPortfolioCheck(null, pf, rules, stockModelAmount());
      return;
    }
    el('tlWatchBox').hidden = false; el('tlBuyHead').hidden = false;
    // D197: the stocks you own leave the BUY table unless their own verdict is BUY; they stand under Your holdings
    var listed = t.buy || [];
    t = W.toBuyList(t, ownV);
    var ownOff = listed.filter(function (r) { return t.buy.indexOf(r) < 0; });
    var ns = t.news_status || {}, vv = T.o === 'REAL' ? W.validFromView(validFrom()) : { kind: 'none' };
    el('tlMeta').innerHTML = '<p><span class="pill"' + tm(TLSTATUS_TERM[t.status] || 'todays_list') + '>' + esc(t.status) + '</span> <small>built by the ' + esc(t.built_by_mode) + ' run · published ' + esc(String(t.published_ist || '').replace('T', ' ').slice(0, 16)) + ' IST · ' +
      (t.buy || []).length + ' BUY · ' + (t.watch || []).length + ' WATCH</small></p>' +
      // a long list on a phone: jump straight to a part (buttons, no links - the address bar holds the page)
      '<p class="tljump">Go to: <button type="button" class="btn ghost" data-scroll="tlBuyHead">BUY (' + (t.buy || []).length + ')</button> <button type="button" class="btn ghost" data-scroll="tlWatchBox">WATCH (' + (t.watch || []).length + ')</button> ' +
      '<button type="button" class="btn ghost" data-scroll="tlOwnHead">Your holdings' + (S.holdings.length ? ' (' + S.holdings.length + ')' : '') + '</button> <button type="button" class="btn ghost" data-scroll="tlHonesty">What the labels mean</button></p>' +
      '<p class="livenote" role="status"><b' + tm('live_price_note') + '>' + esc(t.live_price_note || '') + '</b>' +
      (vv.kind === 'banner' ? ' <span class="warntxt">Valid from the open of ' + esc(vv.session_date) + ' (09:15 IST).</span>' : '') +
      (t.status !== 'FINAL' ? ' PROVISIONAL: the morning run replaces it after reading the newspapers.' : '') + '</p>';
    var missing = newsMissing(t);
    el('tlNews').innerHTML = (missing ? '<div class="banner amber" role="status" id="tlNewsBanner"><b' + tm('news_missing') + '>News MISSING today</b> ' + esc(ns.note || '') + (ns.claude_free ? ' <b' + tm('claude_free_mode') + '>Claude-free mode: quant rank only.</b>' : '') + '</div>'
      : '<p class="hint" id="tlNewsLine"><span' + tm('news_status') + '>News ' + esc(ns.overall || 'n/a') + '</span>: ' + esc(ns.note || '') + '</p>') +
      '<p class="srcpills">' + (ns.sources || []).map(function (x) { return '<span class="pill st-' + esc(String(x.status).toLowerCase()) + '">' + esc(String(x.source).replace(/_/g, ' ')) + ' ' + esc(x.status) + '</span>'; }).join(' ') + '</p>';
    var sm = stockModelAmount();
    S.buyPlan = safePlan(t, rules, sm);   // DH-5: one plan for the size cells, the tickets and the Portfolio check
    var buy = t.buy || [], wl = t.watch || [], hon = t.honesty || {};
    var buyRow = function (r) { return buyCells(t, r, rules, sm, helperCtx(t, r, rules, sm)).concat([journalListCell(r, 'BUY')]); };   // DH-2: display-only helpers; a fault shows a note, never breaks the list
    var watchRow = function (r) { return [tlStockCell(r.symbol, r.name, r.sector), tlRankCell(r), codeChips(r.blocked_by), tlNewsCell(r.news), checksHtml(r.checks), tlWhyCell(r), journalListCell(r, 'WATCH')]; };
    var wn = wl.filter(function (r) { return Array.isArray(r.not_good_enough) && r.not_good_enough.length; }), wo = wl.filter(function (r) { return wn.indexOf(r) < 0; });
    var paper = t.weekly_check === false && t.weekly_check_text ? '<p class="hint" role="status" id="tlNotWeekly"><b' + tm('paper_ledger') + '>Paper portfolio.</b> ' + esc(t.weekly_check_text) + '</p>' : '';
    el('tlBuy').innerHTML = caseFaultHtml(t) + (t.buy_status === 'BLOCKED' ? '<p class="warntxt" role="status" id="tlBlocked"><b' + tm('buy_blocked') + '>No new buys today.</b> ' + esc(t.buy_blocked_text || '') + (t.weekly_check === false && t.weekly_check_text ? ' ' + esc(t.weekly_check_text) : '') + ' ' + codeChips(t.buy_blocked_reasons) + '</p>'
      : paper + (!listed.length ? '<p class="empty" id="tlNoBuy">Nothing to buy today: no stock passed every rule without a point against it. The candidates are under WATCH with their reasons.</p>' : '')) +
      (ownOff.length ? '<p class="hint" id="tlOwnListed"><span' + tm('verdict_buy') + '>On today\'s Buy list, but you own them</span> and your own part below says something else than Buy: ' + ownOff.map(function (r) { return stockLink(r.symbol, r.symbol) + ' (' + (ownV[r.symbol] === 'UNREAD' ? 'its row in your file could not be read' : esc(W.verdictWord(ownV[r.symbol]))) + ')'; }).join(', ') + '.</p>' : '') +
      newNoteHtml(t, 'tlNewNote') +
      (buy.length ? tlGroupHead('tlGroupRank', 'todays_group_rank', 'Rank model candidates', buy.length, 'Every rule passed and no point against them. Ordered by quant rank. Algo signals are research only: see the <a href="#/algo">Algo Lab</a>.') +
        rtable(TL_BUY_HEAD, buy.map(buyRow), 'todaystable') + tlLegend() : '');
    el('tlWatchN').textContent = String(wl.length);
    var other = function (some) { return wo.length ? (some ? tlGroupHead('tlGroupWatchOther', 'todays_watch', 'Other candidates, stopped by a rule', wo.length, '') : '') + rtable(TL_WATCH_HEAD, wo.map(watchRow), 'todaystable') : ''; };
    el('tlWatch').innerHTML = !wl.length ? empty('No blocked candidate today.') : (!wn.length ? '' : tlGroupHead('tlGroupNotGood', 'not_good_enough', 'Not good enough: a point against them', wn.length,
        'These pass every hard rule, but Buy has no "but": one point of six is enough to take the Buy away. Every point that applied is named.') + rtable(TL_WATCH_HEAD, wn.map(watchRow), 'todaystable')) +
      other(wn.length > 0);
    el('tlWatch').innerHTML += expertCalledHtml(t);       // SW-3c (G016 render; D65)
    var h = hon, ev = t.hard_rules_evidence || {}, ur = t.unresolved_red_flags || {};
    el('tlHonesty').innerHTML = '<ul class="evidence honesty">' +
      (h.rank_model ? '<li><b' + tm('backtest_verdict_line') + '>' + esc(h.rank_model.line) + '</b> <small>' + esc(h.rank_model.source || '') + '</small></li>' : '') +
      (h.checks ? '<li><span' + tm('checks_passed') + '>' + esc(h.checks) + '</span></li>' : '') +
      (h.algo ? '<li><span' + tm('algo_active_honest') + '>' + esc(h.algo.line) + '</span> <small>' + esc(h.algo.source || '') + '</small> <a href="#/algo">Algo Lab</a></li>' : '') +
      (ev.text ? '<li><span' + tm('hard_rules_passed') + '>' + esc(ev.text) + '</span> <small>' + esc(ev.source || '') + (ev.asof ? ', ' + esc(ev.asof) : '') + '</small></li>' : '') +
      (isNum(ur.total) && ur.total > 0 ? '<li><span' + tm('red_flags_unresolved') + '>' + esc(ur.total) + ' newspaper red flag(s) on companies outside the engine\'s list</span> are shown under Red flags below. They are not attached to any stock here; check them yourself if you hold the company.</li>' : '') +
      '</ul>';
    renderTickets(t, pf, rules, sm);
    renderPortfolioCheck(t, pf, rules, sm);
    el('tlFoot').innerHTML = '<span' + tm('research_label') + '>Research list only: you decide and place every order yourself in your broker app. The site places no order.</span> <span' + tm('list_hash') + '>List ' + esc(String(t.list_hash || '').slice(0, 19)) + '</span> · <a href="#/learn/learn-todays-list">How Today\'s list works</a>';
  }
  // Stock detail: the stock's newspaper items of the last editions (latest.json stock_news; evidence only).
  function stockNewsHtml(sym) {
    var N = sec('stock_news'), n = N.v;
    var head = '<div class="card" id="stockNews"><div class="section-title"><h2><span' + tm('stock_news') + '>News on this stock, last editions</span></h2>' + badge(N.o) + '</div>';
    if (!n) return head + notAvailable(N, 'News on this stock') + '</div>';
    var r = (n.symbols || {})[sym];
    head += '<p class="hint"><span' + tm('news_status') + '>' + esc(n.status) + '</span> · edition ' + esc(n.edition || 'n/a') + ' · editions read: ' + esc((n.sessions || []).join(', ') || 'none') +
      (n.status === 'MISSING' ? ' · <span' + tm('news_missing') + '>no paper of the ' + esc(n.edition || '') + ' edition was read; earlier items keep their own dates</span>' : '') + '</p>';
    if (!r) return head + '<p class="hint">No newspaper item or filing on ' + esc(sym) + ' in these editions.</p></div>';
    var li = [];
    (r.expert_calls || []).forEach(function (c) { li.push('<li><b' + tm('stock_call') + '>' + esc(c.call || c.action || 'call') + '</b>' + futuresText(c) + ' ' + esc(c.expert || 'not named') + (c.firm ? ' (' + esc(c.firm) + ')' : '') + ': ' + esc(c.summary || '') + (c.price_status === 'UNVERIFIED' ? ' (prices' + unverifiedHtml(c) + ')' : '') + ' ' + cite(c) + '</li>'); });
    (r.company_news || []).forEach(function (x) { li.push('<li><span class="pill news-' + esc(String(x.polarity).toLowerCase()) + '"' + tm(NEWS_TERM[x.polarity] || 'news_status') + '>' + esc(x.polarity) + '</span> ' + esc(String(x.category || '').replace(/_/g, ' ').toLowerCase()) + ': ' + esc(x.summary || '') + ' ' + cite(x) + filingMatchHtml(x) + '</li>'); });
    (r.filings || []).forEach(function (x) { li.push('<li><span' + tm('red_flag') + '>NSE filing</span> ' + esc(x.type || '') + ': ' + (/^https:\/\//.test(x.link || '') ? '<a href="' + esc(x.link) + '" rel="noopener noreferrer" target="_blank">' + esc(x.title || 'open the filing') + '</a>' : esc(x.title || '')) + ' <small>' + esc(String(x.published_ist || '').slice(0, 10)) + '</small></li>'); });
    return head + (li.length ? '<ul class="evidence">' + li.join('') + '</ul>' : '<p class="hint">Only red flags (shown above).</p>') + '<p class="tiny">Evidence only: news never changes a rank or creates a buy.</p></div>';
  }
  function outlookHtml(v) {
    // A summary the engine clipped in the middle of a sentence is shown up to its last full sentence (WEB-14).
    return '<p><span class="pill stance-' + esc(String(v.stance).toLowerCase()) + '"' + tm('stance') + '>' + esc(v.stance) + '</span></p><p class="lead"' + tm('own_words') + '>' + esc(W.sentenceEnd(v.summary)) + '</p>' +
      (v.drivers ? '<p class="hint">Drivers: ' + esc(v.drivers.join(', ')) + '</p>' : '') + (v.papers ? '<p class="hint">From: ' + v.papers.map(function (p) { return '<span' + tm(PAPER_TERM[p] || 'papers_read') + '>' + esc(p) + '</span>'; }).join(' · ') + '</p>' : '');
  }
  function actionCard(a, blocked, o) {
    var bl = (a.blocked_by || []).slice();
    if (a.action === 'BUY') blocked.forEach(function (x) { if (bl.indexOf(x) < 0) bl.push(x); });
    var mv = isNum(a.rank) && isNum(a.prev_rank) ? (a.prev_rank - a.rank) : null;
    return '<article class="actcard act-' + esc(a.action.toLowerCase()) + (bl.length && a.action === 'BUY' ? ' blocked' : '') + '">' +
      '<div class="acthead"><span class="pill act"' + tm(ACTION_TERM[a.action]) + '>' + esc(a.action) + '</span> <a class="sym" href="#/stock/' + encodeURIComponent(a.symbol) + '">' + esc(a.symbol) + '</a> <span class="rule"' + tm(RULE_TERM[a.rule] || 'rule_id') + '>' + esc(a.rule) + '</span></div>' +
      '<div class="actname">' + esc(a.name || '') + (a.sector ? ' · <span' + tm('sector') + '>' + esc(a.sector) + '</span>' : '') + '</div>' +
      '<p class="reason">' + esc(a.reason) + '</p>' +
      '<div class="actmeta"><span' + tm('rank') + '>Rank ' + esc(a.rank === null ? '-' : a.rank) + '</span> <span' + tm('prev_rank') + '>was ' + esc(a.prev_rank === null || a.prev_rank === undefined ? '-' : a.prev_rank) + (mv ? ' (' + (mv > 0 ? '+' : '') + mv + ')' : '') + '</span></div>' +
      '<div class="actmeta"><span' + tm('signal_close_exec_open') + '>' + esc(a.signal_at) + ' -> ' + esc(a.execute_at) + '</span></div>' +
      (bl.length ? '<p class="blockedby"><span' + tm('blocked_by') + '>Blocked today:</span> ' + esc(bl.join(', ')) + '</p>' : '') +
      '<details><summary><span' + tm('evidence') + '>Evidence (' + (a.evidence || []).length + ')</span></summary><ul class="evidence">' +
      (a.evidence || []).map(function (e) { return '<li><b>' + esc(e.kind) + '</b> ' + esc(e.text) + ' <small>' + esc(e.source) + (e.asof ? ', ' + esc(e.asof) : '') + '</small></li>'; }).join('') + '</ul></details>' +
      '<div class="actfoot"><span class="tiny"' + tm('research_label') + '>Research label - no order is placed</span> ' + badge(o) + '</div></article>';
  }
  function sectorHtml(v, r, items) {
    if (!v) return notAvailable(r, 'Sector views');
    // sector_views[] holds only views the engine could map to an NSE sector. Unmapped sector items of today's
    // papers are in newspaper_views (kind SECTOR_VIEW): say how many, so "none" is never shown above a long list (WEB-11).
    if (!v.length) return empty(items ? 'No view could be matched to an NSE sector today. The papers carry ' + items + ' sector item(s) that are not matched to a sector; they are listed on Experts & Market under "Sector items".' : 'No sector views today.');
    return table([['Sector', 'sector'], ['View', 'sector_view'], ['Summary', 'own_words'], ['Papers', 'papers_read']], v.map(function (s) {
      return '<tr>' + td(esc(s.sector) + (s.industry ? '<br><small>' + esc(s.industry) + '</small>' : ''), 'sector') + td('<span class="pill view-' + esc(String(s.view).toLowerCase()) + '">' + esc(s.view) + '</span>', 'sector_view') + td(esc(s.summary), 'own_words', 'wrap') + td(esc((s.papers || []).join(', ')) + (s.source_ref || s.edition_date ? '<br><small>' + esc(s.source_ref || s.edition_date) + '</small>' : ''), 'papers_read') + '</tr>';
    }));
  }
  function flagsHtml(v, r) {
    if (!v) return notAvailable(r, 'Red-flag list');
    if (!v.length) {
      // audit #2 D5: an empty list is good news only when the check really ran
      var ld = ((sec('pipeline_status').v || {}).sources || {}).red_flags_loader;
      if (noNewBuys().indexOf('RED_FLAG_CHECK_INCOMPLETE') >= 0 || (ld && ld.status !== 'ok'))
        return '<p class="warntxt">The red-flag check is not complete today: no flag in the list does not mean all clear.' + (ld && ld.error ? ' (' + esc(ld.error) + ')' : '') + '</p>';
      return '<p class="good">No red flags today.</p>';
    }
    return '<ul class="flaglist">' + v.map(function (f) {
      // A row without a level is treated as SUSPECTED (contract C3), and never crashes the list (WEB-21).
      var known = f.level === 'CONFIRMED' || f.level === 'SUSPECTED', lv = known ? f.level : 'SUSPECTED';
      // The row's own link (the page its summary asks Jay to verify on) is shown, https only (WEB-14).
      var verify = /^https:\/\//.test(f.link || '') ? ' <a href="' + esc(f.link) + '" rel="noopener noreferrer" target="_blank">Open the page to verify</a>' : '';
      return '<li><span class="pill flag-' + esc(lv.toLowerCase()) + '"' + tm(FLAG_TERM[lv] || 'red_flag') + '>' + esc(lv) + (known ? '' : ' (no level in the data)') + '</span> ' +
        (f.symbol ? '<a class="sym" href="#/stock/' + encodeURIComponent(f.symbol) + '">' + esc(f.symbol) + '</a>' : '<b>company not matched</b>') + ' - ' + esc(f.summary || f.type || 'red flag') + verify +
        '<br><small' + tm('evidence') + '>' + (f.evidence || []).map(evidenceHtml).join('; ') + '</small>' + filingMatchHtml(f) + flagEffectHtml(f) + '</li>';
    }).join('') + '</ul>';
  }
  // SW-3c (G019 display; NR-2, D118): the news-vs-filings result next to a news item - evidence only, never a level.
  function filingMatchHtml(x) {
    var f = W.filingMatchView(x);
    if (!f) return '';
    return '<br><small class="filingmatch fm-' + esc(f.state.toLowerCase()) + '"' + tm('filing_match') + '>' + esc(f.text) +
      (f.link ? ' <a href="' + esc(f.link) + '" rel="noopener noreferrer" target="_blank">open the filing</a>' : '') + '</small>';
  }
  // D20/D22c: a CONFIRMED flag reads "SELL at the next open" only for a holder (the model portfolio or Jay).
  function flagEffectHtml(f) {
    var e = W.redFlagEffect(f, { actions: sec('actions').v || [], holdings: S.holdings });
    if (!e) return '';
    return '<br><small><b' + (e === W.AVOID_NEW_BUYS_EFFECT ? tm('avoid_new_buys_effect') : '') + '>' + esc(e) + '</b></small>';
  }
  // One red-flag evidence item (contract C3): source_kind + source, plus paper/page/ref/link when given.
  function evidenceHtml(e) {
    var where = e.source_ref || (e.paper ? e.paper + (isNum(e.page) ? ' p.' + e.page : '') + (e.edition_date ? ' ' + e.edition_date : '') : '');
    var txt = esc(e.source_kind) + ': ' + esc(e.source) + (where ? ' (' + esc(where) + ')' : '') + (e.title ? ' - ' + esc(e.title) : '') + (e.published_ist ? ', ' + esc(String(e.published_ist).slice(0, 10)) : '');
    return /^https:\/\//.test(e.link || '') ? '<a href="' + esc(e.link) + '" rel="noopener noreferrer" target="_blank">' + txt + '</a>' : txt;
  }
  var PAPER_UNITS = { 'pages': 'pages', 'text sections': 'text sections', 'pages + text sections': 'pages + text sections' };
  // The verify step's record (D31; OPS-16). Shown only for a file that carries the field (10 Dec 2026 on):
  // an object = counts; null = the reader did not record the verify step.
  function verifyHtml(p) {
    if (!p || !('verify' in p) || ['READ', 'PARTIAL', 'FAILED'].indexOf(p.status) < 0) return '';
    var v = p.verify;
    if (v && isNum(v.checked)) return '<small' + tm('verify_record') + '>verified: ' + esc(v.checked) + ' checked, ' + esc(isNum(v.fixed) ? v.fixed : '?') + ' fixed, ' + esc(isNum(v.deleted) ? v.deleted : '?') + ' deleted</small>';
    return '<small class="warntxt"' + tm('verify_record') + '>verify: not recorded</small>';
  }
  // Newspaper red flags about a company with no NSE symbol in the engine's list (OPS-12). Shown only; the engine
  // acts on none of them. A loaded holding whose name or id matches the printed company name is pointed out.
  function normName(x) { return String(x || '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, ' ').replace(/\s+(ltd|limited)$/, '').trim(); }
  // AS-65: only the named company matches - the same name, or the same name without its company-form words; a group, place
  // or common word is never enough alone (the list of engine/redflags/subject.py _NOT_ALONE; a test keeps the two equal).
  var NOT_ALONE = ' adani aditya bajaj bank bharat birla central general godrej great hdfc hindustan icici india indian jindal life mahindra national new north oil power reliance state south tata union united shipping steel housing one yes ';
  function bareName(n) {
    for (var was = ''; n !== was;) { was = n; n = n.replace(/ (?:limited|ltd|india|corporation|company|co|industries|enterprises|of)$/, ''); }
    return n;
  }
  // audit #2 D17: a printed name that IS the symbol is the company ("Reliance" = RELIANCE); "Reliance Enterprises" is another firm
  function isSymbolOf(company, id) { var c = normName(company); return c.length >= 4 && normName(id) === c.replace(/ /g, ''); }
  function isNameOf(company, name) {
    var c = normName(company), n = normName(name), b = bareName(c), alone = function (x) { return NOT_ALONE.indexOf(' ' + x + ' ') >= 0; };
    return c.length >= 4 && !alone(c) && !!n && (n === c || (bareName(n) === b && !alone(b)));
  }
  function heldByName(company) {
    return S.holdings.filter(function (h) { return isSymbolOf(company, h.id); })[0] || S.holdings.filter(function (h) { return isNameOf(company, h.name); })[0] || null;
  }
  // audit 1 (P11-2): the red flags of the papers that name this company. Asked only for a stock outside the list: for a stock of the
  // list the engine has matched the names itself.
  function namedFlags(sym, name) { return (sec('red_flags_unresolved').v || []).filter(function (f) { return f && (isSymbolOf(f.company_text, sym) || isNameOf(f.company_text, name)); }); }
  // audit 1 (P11-3): he owns this stock, but its row of his file was not read. Such a stock is no new Buy and never "not owned".
  function unreadRow(sym, name) {
    return W.unreadHoldings(notLoaded()).some(function (u) { return u.symbol ? u.symbol === sym : u.name.toUpperCase() === sym || isSymbolOf(u.name, sym) || isNameOf(u.name, name); });
  }
  function unreadBuys(t) { return ((t && t.buy) || []).filter(function (r) { return r && !S.holdings.some(function (h) { return h.type === 'STOCK' && h.id === r.symbol; }) && unreadRow(r.symbol, r.name); }); }
  function withUnread(ownV, t) { unreadBuys(t).forEach(function (r) { ownV[r.symbol] = 'UNREAD'; }); return ownV; }      // W.toBuyList leaves them out
  function unresolvedFlagsHtml() {
    var r = sec('red_flags_unresolved'), v = r.v;
    if (!v || !v.length) return '';
    var total = useReal() && isNum(S.real.red_flags_unresolved_total) ? S.real.red_flags_unresolved_total : v.length;
    return '<h3 class="grouphead"><span' + tm('red_flags_unresolved') + '>Red flags on companies outside the engine\'s list</span></h3>' +
      '<p class="hint">Reported by the papers about a company the engine could not match to an NSE symbol in its Nifty 500 list. The model does nothing with these. Check them if you hold the company.' + (total > v.length ? ' Showing ' + esc(v.length) + ' of ' + esc(total) + '.' : '') + '</p>' +
      '<div class="tablewrap"><table class="data"><thead><tr><th>Company (as printed)</th><th>Event</th><th>Level if matched</th><th>Where</th><th>What the papers say</th></tr></thead><tbody>' +
      v.map(function (f) {
        var lv = f.would_be_level === 'CONFIRMED' ? 'CONFIRMED' : 'SUSPECTED', h = heldByName(f.company_text);
        return '<tr><td><b>' + esc(f.company_text) + '</b>' + (h ? '<br><span class="pill flag-confirmed">matches your holding ' + esc(h.id || h.name) + '</span>' : '') + '</td>' +
          '<td>' + esc(String(f.type || '').replace(/_/g, ' ')) + '</td>' +
          '<td><span class="pill flag-' + lv.toLowerCase() + '"' + tm(FLAG_TERM[lv] || 'red_flag') + '>' + esc(lv) + '</span></td>' +
          '<td><small>' + esc((f.refs || []).join('; ')) + '</small></td><td>' + esc(f.summary || 'No own-words summary stored.') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  function papersHtml(v, r) {
    if (!v) return notAvailable(r, 'Newspaper status');
    return '<p class="hint">Edition ' + esc(v.date) + '</p><div class="papergrid">' + v.papers.map(function (p) {
      var words = PAPER_STATUS_WORDS[p.status] || ('Unknown status ' + p.status);
      return '<div class="paper st-' + esc(String(p.status).toLowerCase()) + '"><b' + tm(PAPER_TERM[p.paper] || 'papers_read') + '>' + esc(p.paper) + '</b><span class="pill"' + tm('paper_status') + '>' + esc(words) + '</span>' +
        '<small' + tm('pages_read') + '>' + esc(isNum(p.pages_read) ? p.pages_read : '?') + ' / ' + esc(isNum(p.pages_total) ? p.pages_total : '?') + ' ' + esc(PAPER_UNITS[p.unit] || 'pages') + ' read</small>' +
        (isNum(p.pages_unreadable) && p.pages_unreadable > 0 ? '<small class="bad"' + tm('pages_unreadable') + '>' + esc(p.pages_unreadable) + ' unreadable</small>' : '') +
        verifyHtml(p) + (p.note ? '<small>' + esc(p.note) + '</small>' : '') + '</div>';
    }).join('') + '</div>';
  }
  function freshnessHtml() {
    var f = freshness(), rows = [];
    if (useReal()) {
      var srcs = (S.real.pipeline_status && S.real.pipeline_status.sources) || {};
      rows = Object.keys(srcs).map(function (k) {
        var s = srcs[k] || {};
        var asof = esc(String(s.asof || '').replace('T', ' ').slice(0, 16)) + (s.verified_on ? '<br><small>verified ' + esc(s.verified_on) + (s.location ? ' (' + esc(s.location) + ')' : '') + '</small>' : '');
        // plain name first, the engine's own id small underneath (WEB-14)
        var name = SOURCE_WORDS[k] ? esc(SOURCE_WORDS[k]) + '<br><small>' + esc(k) + '</small>' : esc(k);
        if (k === 'red_flags_nse_filings_facts' && s.source) name += '<br><small>' + esc(s.source) + '</small>';     // who read them
        return '<tr>' + td(name, 'source_status') + td('<span class="pill st-' + esc(s.status) + '">' + esc(s.status) + '</span>', 'source_status') + td(asof, 'data_asof') + td(esc(s.error || ''), 'source_status', 'wrap') + '</tr>';
      });
    }
    return '<p>' + (f.sampleOnly ? 'Sample only mode.' : f.stale ? '<b class="warntxt"' + tm('stale_data') + '>' + esc(f.text) + '</b>' : '<b class="goodtxt">' + esc(f.text) + '</b>') + '</p>' +
      (rows.length ? table([['Source', 'source_status'], ['Status', 'source_status'], ['As of', 'data_asof'], ['Note', 'source_status']], rows) : '');
  }

  /* ---------- PORTFOLIO ---------- */
  function computePortfolio() {
    needOwnPrices();
    var today = todayIst(), T = taxCtx(), rules = sec('sell_rules'), rf = sec('red_flags').v || [];
    var gains = S.profile && S.profile.allocation ? S.profile.allocation.gains_available_this_fy || null : null;
    var exempt = S.profile && S.profile.tax ? S.profile.tax.ltcgExemptionRemaining : null;
    var weekly = weeklyCheck(), booked = Object.assign(rn6Profile(), { tc: T.tc });      // 09-10: the harvest value from what you booked
    // 09-3: every row knows the date of its file (null = not set, or a date after today), so a split after it is seen
    var fileDay = W.isDate(S.holdingsAsOf) && S.holdingsAsOf <= today ? S.holdingsAsOf : null;
    var items = S.holdings.map(function (h0) {
      var h = Object.assign({}, h0, { file_asof: fileDay });
      var it = { h: h, row: null, o: 'NONE', price: null, close: null, asof: null };
      if (h.type === 'STOCK') {
        var r = findRow(h.id);
        // D212: a share outside the engine's list gets a row with its price only (data/nse_closes.json, the whole market)
        if (!r && S.filesOrigin === 'USER' && useReal()) { var o = G.outsideRow(S.closes, h.id, today); if (o) { r = { w: o, o: 'REAL' }; it.outside = true; } }
        if (r) { it.row = r.w; it.o = r.o; var c = r.w.components && r.w.components.price && r.w.components.price.close; if (isNum(c)) { it.close = c; it.asof = r.w.asof; it.price = { value: c, source: r.w.source, asof: r.w.asof }; } }
      } else {
        var n = findNav(h.id);
        if (n) { it.o = n.o; it.close = n.n.nav; it.asof = n.n.nav_date; it.price = { value: n.n.nav, source: n.n.source, asof: n.n.nav_date }; }
      }
      it.named = h.type === 'STOCK' && (!it.row || it.outside) ? namedFlags(h.id, h.name) : [];      // audit 1 (P11-2)
      // WEB-01: ONE pair (quantity, cost per share) per row, from the row's cost convention; used for everything below.
      it.pos = W.position(h, it.row);
      it.cb = it.pos.cb;
      it.cost = h.quantity * h.avg_cost;                       // total paid: a split or bonus never changes it
      it.value = isNum(it.close) && it.pos.ok ? it.pos.quantity * it.close : null;
      it.basis = W.basisAlerts(h, it.row);                     // G352 / G353: why cost and price of this lot are not comparable ([] = they are)
      return it;
    });
    // WEB-08: weight base = stocks + equity funds; a holding without a price counts at cost (and is flagged). G376: the weights and
    // the trim also count the money left of the box, when it is known for sure (W.cashForBase); worked out again on every draw.
    var tot = W.portfolioTotals(items.map(function (it) { return { type: it.h.type, id: it.h.id, mf_kind: it.h.mf_kind, cost: it.cost, value: it.value, basis_check: it.basis.length > 0 }; }), W.cashForBase(boxMoney()));
    // G072: weight and TRIM per instrument (type, id), not per row. The group's first row (file order) carries the summed
    // weight and the TRIM check on the summed share count; any lot with a demerger check keeps the TRIM off for the
    // whole stock (fail closed, per instrument); any lot counted at cost keeps it off too.
    items.forEach(function (it, i) {
      var g = tot.group_rows[i] || [i];
      it.groupRows = g; it.groupFirst = tot.group_first[i]; it.groupWeight = tot.group_weight[i]; it.groupUnpriced = tot.group_unpriced[i];
      it.groupAllPos = g.every(function (j) { return items[j].pos && items[j].pos.ok; });
      it.groupQty = it.groupAllPos ? g.reduce(function (a, j) { return a + items[j].pos.quantity; }, 0) : null;
      it.groupDemerger = it.h.type === 'STOCK' && g.length > 1 && g.some(function (j) { var d = W.demergerAlert(items[j].h, items[j].row); return !!d && d.rank_only !== true; });      // audit 1 (P10-10): before the buy date it touches only the rank
    });
    var goalDaily = (rules.v || {}).profit_review_goal_daily_pct;
    var triTax = T.tax ? { stcgRatePct: T.tax.stcgRatePct, ltcgRatePct: T.tax.ltcgRatePct, cessPct: T.tax.cessPct, longTermMonths: T.tax.longTermMonths, lossCarryForwardYears: T.tax.lossCarryForwardYears, source: T.tax.source, asof: T.tax.asof } : {};
    items.forEach(function (it, i) {
      var h = it.h;
      it.weight = tot.weights[i];
      it.unpriced = it.value === null;
      it.slabFund = W.isSlabFund(h);
      it.term = it.slabFund ? { term: null, reason: h.mf_kind === 'commodity' ? 'gold or silver fund: its own tax rule, not worked out here' : 'slab rate (debt / liquid fund)' } : W.taxTerm(h.buy_date, today, T.tax && T.tax.longTermMonths);
      if (h.type === 'STOCK') {
        // G073: the highest closes first (whole 5-year store, factors already applied; the second part of the list, G400), then the
        // price history (G158 factors), which is read only when the first has no answer for this stock and its buying date
        if (it.outside) it.high = G.outsideHigh(S.closes, h.id, h.buy_date);
        else {
          var up = useReal() ? side('high') : { peaks: sec('peak_staircase').v }, fac = W.cashEventFactors(it.row);
          it.high = W.highestCloseSince(null, h.id, h.buy_date, fac, up.peaks || null);
          if (!isNum(it.high.value) && W.isDate(h.buy_date)) {
            var hist = findHistory(h.id);
            it.high = W.highestCloseSince(hist.h, h.id, h.buy_date, fac, up.peaks || null);
            it.histReason = hist.reason || null;
          }
        }
        it.stop = W.stopDistance(it.cb.usable ? it.cb.entry * W.cashEntryFactor(h, it.row) : null, it.close,   // G158: same entry as STOP_LOSS_ENTRY
           it.cb.trail_ok ? it.high.value : null, rules.v || {});
        // an unpriced holding has only an at-cost weight: the TRIM rule is not checked on it
        // G072: in a group of lots only the first row checks the TRIM, on the summed weight and share count
        var multi = it.groupRows.length > 1;
        var wTrim = multi ? (it.groupFirst && !it.groupUnpriced && !it.groupDemerger && it.groupWeight !== null ? Math.round(it.groupWeight * 100) / 100 : null)
          : (it.weight === null || it.unpriced ? null : Math.round(it.weight * 100) / 100);
        it.alerts = W.sellAlerts(h, it.row, it.close, { today: today, weightPct: wTrim, weightExact: multi ? it.groupWeight : it.weight, cashInBase: tot.cash_counted, notRead: S.holdNotRead.length, quantity: multi ? it.groupQty : (it.pos.ok ? it.pos.quantity : null), highest: it.high, rules: rules.v || {}, tax: T.tax || {}, redFlags: rf, namedFlags: it.named, weeklyCheck: weekly, weeklyRanks: it.o === 'SAMPLE' ? null : sec('weekly_ranks').v, weeklyMissed: (sec('todays_list').v || {}).weekly_check_missed,
          dataAsof: it.o === 'SAMPLE' ? (S.sample || {}).data_asof : sec('data_asof').v, sessionDate: it.o === 'SAMPLE' ? null : (validFrom() || {}).session_date });      // audit 1 (P10-4, P10-5)
        if (multi) it.alerts.push({ code: 'TRIM_PER_STOCK', rule: 'D22d', severity: 'INFO', text: it.groupFirst ?
          (it.groupDemerger ? 'TRIM not checked: one of the ' + it.groupRows.length + ' lots of this stock has a demerger check (the weight is per stock).' :
            'Weight and TRIM are per stock: ' + it.groupRows.length + ' lots together' + (it.groupWeight === null ? '' : ' = ' + (Math.round(it.groupWeight * 100) / 100) + '%') + (it.groupUnpriced ? ' (a lot has no price: TRIM not checked)' : '') + '.') :
          'Weight and TRIM are per stock: this lot is counted with the first ' + h.id + ' row.' });
      } else it.alerts = [];
      it.tri = W.triage(h, it.price, it.row, today, tot.weight_base, { holdRank: holdRank(), gainsAvailable: gains, tax: triTax, redFlags: rf, booked: booked });
      it.goal0 = W.afterCostCheck(h, it.close, today, T.tc, { row: it.row });            // before any exemption
      if (it.goal0.ok && it.basis.length) it.goal0 = { ok: false, reason: 'check by hand: cost and price may not be comparable (see the note of this stock on Today\'s list)' };   // G353
    });
    // WEB-13: the one yearly LTCG exemption is shared out ONCE, in file order, never the full amount to every holding.
    var ex = W.allocateLtcgExemption(items.map(function (it) { return it.goal0.ok ? { term: it.goal0.term, gain: it.goal0.gross_gain } : null; }), exempt);
    items.forEach(function (it, i) {
      it.exemption = ex.shares[i];
      it.goal = it.goal0.ok && ex.shares[i] > 0 ? W.afterCostCheck(it.h, it.close, today, T.tc, { row: it.row, ltcgExemptionRemaining: ex.shares[i] }) : it.goal0;
      if (it.h.type === 'STOCK') {
        // G035: "Review this profit" = the engine's WATCH D22e test (rules.py profit_review), goal from latest.json
        it.review = W.profitReview(it.h, it.close, today, T.tc, goalDaily, { row: it.row });
        if (it.review.ok && it.review.meets) it.alerts.push({ code: 'PROFIT_REVIEW', rule: 'D22e', severity: 'INFO', text: it.review.text });
      } else if (it.goal.ok && it.goal.net_gain > 0 && it.goal.meets_compound) it.alerts.push({ code: 'PROFIT_ALERT', rule: 'D22e', severity: 'INFO', text: 'Ahead of the compound 0.033%/day goal after costs and tax (' + it.goal.net_pct + '% vs ' + it.goal.goal_compound_pct + '%). Information only; no forced sale.' });
    });
    var goalMissing = items.some(function (it) { return it.review && it.review.reason === 'GOAL_NOT_IN_FILE'; });
    return { items: items, total: tot.total, cost: tot.cost, tot: tot, exemption: ex, profitGoalMissing: goalMissing, exemptionKnown: isNum(exempt), weekly: weekly, T: T, rulesO: rules.o, today: today };
  }
  function alertsHtml(pf, compact) {
    var list = [];
    holdingVerdicts(pf).forEach(function (x) { x.shown.forEach(function (a) { list.push({ it: x.it, a: a }); }); });
    var order = { SELL: 0, TRIM: 1, WATCH: 2, INFO: 3 };
    list.sort(function (x, y) { return order[x.a.severity] - order[y.a.severity]; });
    if (!list.length) return '<p class="good">No sell rule has fired on your holdings.</p>';
    return '<ul class="alertlist">' + list.map(function (x) {
      return '<li class="sev-' + esc(x.a.severity.toLowerCase()) + '"><span class="pill"' + tm(ALERT_TERM[x.a.code] || 'sell_alert') + '>' + esc(x.a.severity === 'INFO' ? x.a.code.replace(/_/g, ' ') : x.a.severity) + '</span> <a class="sym" href="#/stock/' + encodeURIComponent(x.it.h.id) + '">' + esc(x.it.h.id) + '</a> <span class="rule"' + tm('rule_id') + '>' + esc(x.a.rule) + '</span> ' + esc(x.a.text) +
        (compact ? '' : ' ' + badge(x.it.o)) + '</li>';
    }).join('') + '</ul>' + '<p class="tiny"' + tm('research_label') + '>Research labels. You decide and place any order yourself.</p>';
  }
  // G353: the cell of a number that compares cost and price, for a lot where they are not comparable ('' = they are)
  function checkByHand(it) { return it.basis.length ? '<small class="warntxt"' + tm(ALERT_TERM[it.basis[0].code]) + '>check by hand</small>' : ''; }
  /* ---------- Batch I (G268, D178): the yearly return of Jay's own money beside the same rupees in the NIFTY 50 TRI ---------- */
  // data/own_money.json (public: TRI values and fund TERs; engine/decision/own_money.py) is read once, on the first page that needs it
  function needOwnMoney(redraw) {
    if (S.ownMoney || S.ownMoneyErr || S.ownMoneyBusy) return;
    S.ownMoneyBusy = true;
    getJson('data/own_money.json').then(function (d) { if (!d || d.schema !== 'own-money 1') throw new Error('not an own-money 1 file'); S.ownMoney = d; }).catch(function (e) { S.ownMoneyErr = String(e.message).slice(0, 80); })
      .then(function () { S.ownMoneyBusy = false; redraw(); });
  }
  function renderOwnMoney(pf) {
    var out = el('ownMoneyOut');
    if (!S.holdings.length) { el('ownMoneyKpis').innerHTML = ''; out.innerHTML = empty('Your yearly return appears after you load holdings.' + (S.holdNotRead.length ? ' Not read: ' + S.holdNotRead.join('; ') + '.' : '')); return; }
    if (!S.ownMoney && !S.ownMoneyErr) { el('ownMoneyKpis').innerHTML = ''; out.innerHTML = empty('Loading the NIFTY 50 TRI values...'); needOwnMoney(function () { if (S.page === 'portfolio') renderOwnMoney(computePortfolio()); }); return; }
    var html = safeCall(function () {
      var items = pf.items.map(function (it) {
        return { id: it.h.id, type: it.h.type, line: it.h.line, buy_date: it.h.buy_date, cost: it.cost, value: it.value, value_date: it.asof, dividends: it.h.dividends,
          why_out: it.basis.length ? 'check by hand: ' + it.basis.map(function (a) { return (RN6_BASIS_TEXT[a.code] || a.code) + (a.dates && a.dates.length ? ' ' + a.dates.join(', ') : ''); }).join('; ') : it.pos.ok ? null : it.pos.label };
      });
      var r = W.ownMoneyReturn(items, S.ownMoney ? S.ownMoney.tri : { status: 'MISSING', reason: 'data/own_money.json: ' + S.ownMoneyErr }, pf.T.tc, pf.today), x = r.index;
      if (el('mmEarn')) el('mmEarn').textContent = W.earnLine(r);      // UI-1: the same result in one plain line
      var pts = x.ok ? Math.round((Math.round(r.rate_pct * 100) - Math.round(x.rate_pct * 100))) / 100 : null;
      el('ownMoneyKpis').innerHTML = kpi('My own money, a year', 'own_money_return', r.ok ? pc(r.rate_pct) : 'n/a', r.ok ? esc(r.lots + ' lot(s), ' + r.first_buy + ' to ' + r.last_price) : 'see the reason below', sgn(r.rate_pct)) +
        kpi('Same rupees in NIFTY 50 TRI', 'own_money_index', x.ok ? pc(x.rate_pct) : 'MISSING', x.ok ? 'up to ' + esc(x.end_date) : 'see the reason below', sgn(x.rate_pct)) +
        kpi('Difference', 'own_money_index', x.ok ? (pts > 0 ? '+' : '') + nf(pts) + ' points' : 'n/a', x.ok ? (pts >= 0 ? 'you are ahead of the index' : 'the index is ahead of you') : 'needs both rates', sgn(pts));
      var li = [r.text, x.ok || r.ok ? x.text : ''];
      if (r.ok) li.push('Paid ' + inr(r.paid_inr) + '; worth ' + inr(r.value_inr) + ' now' + (x.ok ? '; in the index it would be worth ' + inr(x.value_inr) + ' on ' + x.end_date : '') + '.', r.costs_text, r.dividends_text);
      if (x.ok && x.end_date < r.last_price) li.push('The two rates end on different days: the TRI file is renewed once a week.');
      (r.notes || []).forEach(function (n) { li.push(n); });
      return '<ul class="evidence">' + li.filter(Boolean).map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ul>' +
        (r.left_out.length ? '<p class="warntxt">Left out: ' + esc(r.left_out.map(function (q) { return q.id + (q.buy_date ? ' of ' + q.buy_date : '') + ' (' + q.why + ')'; }).join('; ')) + '.</p>' : '') +
        (S.holdNotRead.length ? '<p class="bad">Rows of your file that were not read, so not counted: ' + esc(S.holdNotRead.join('; ')) + '.</p>' : '') +
        '<p class="tiny"' + tm('own_money_return') + '>Before tax. Shown for you to look at only: no rule and no rank reads it.</p>';
    }, 'the yearly return');
    out.innerHTML = html;
  }
  function renderPortfolio() {
    var pf = computePortfolio(), T = pf.T;
    renderMoneyPlain(pf);
    renderMoneyBox();
    renderOwnMoney(pf);
    var errs = S.holdErrors.length ? '<p class="bad pad">Rows skipped (never guessed): ' + esc(S.holdErrors.join('; ')) + '</p>' : '';
    if (!S.holdings.length) {
      el('pfKpis').innerHTML = '';
      el('holdingsTable').innerHTML = empty('No holdings loaded. Pick your holdings.csv above, or press "Load SAMPLE files" to try it with fictional data.') + errs;
      el('sellAlerts').innerHTML = empty('Sell alerts appear after you load holdings.');
      el('triageTable').innerHTML = empty('Triage appears after you load holdings.');
      el('goalKpis').innerHTML = goalHurdleKpis();
      el('goalTable').innerHTML = '';
      el('pfPriceBadge').innerHTML = '';
      el('pfConventions').innerHTML = '';
      el('pfTaxNote').innerHTML = taxNote(T);
      renderTaxLots(pf);
      return;
    }
    var tot = pf.tot, pnl = tot.pnl, nPriced = S.holdings.length - tot.unpriced_count - tot.basis_check_count;
    var byHand = tot.basis_check_count ? '; ' + tot.basis_check_count + ' lot(s) to check by hand left out' : '', noPnl = tot.basis_check_count ? 'only lots to check by hand' : 'no holding has a usable price';   // G353
    var origin = S.filesOrigin === 'SAMPLE' ? ' <span class="badge sample"' + tm('sample_data') + '>SAMPLE holdings</span>' : ' <span class="badge private">your file</span>';
    var unpricedNote = tot.unpriced_count ? tot.unpriced_count + ' holding(s) without a usable price counted at cost (' + inr(tot.unpriced_cost) + ')' : 'every holding has a price';
    el('pfKpis').innerHTML =
      kpi('Portfolio value', 'portfolio_total', inr(tot.total), esc(unpricedNote) + origin, tot.unpriced_count ? 'warntxt' : '') +
      kpi('Cost', 'avg_cost', inr(tot.cost), 'total paid, all ' + S.holdings.length + ' holdings') +
      kpi('Unrealised P&L', 'unrealised_pnl', nPriced ? inr(pnl) : 'n/a', nPriced ? 'before costs and tax; on the ' + nPriced + ' priced holding(s)' + byHand : noPnl, sgn(pnl)) +
      kpi('P&L %', 'pnl_pct', pc(tot.pnl_pct), nPriced ? 'on the cost of the priced holdings, ' + inr(tot.priced_cost) + byHand : noPnl, sgn(pnl));
    el('pfPriceBadge').innerHTML = 'Prices: ' + badge(useReal() ? 'REAL' : 'SAMPLE') + ' where available';
    // The conventions used, stated on the page so Jay can see and change them (WEB-01, WEB-08).
    var nOrig = pf.items.filter(function (it) { return it.cb.convention === 'original'; }).length;
    el('pfConventions').innerHTML = '<p class="hint"><b' + tm('cost_basis_convention') + '>Cost convention:</b> quantity and average cost are read <b>as your broker shows them today</b> (already adjusted for splits and bonuses) and are never multiplied' +
      (nOrig ? '; ' + nOrig + ' row(s) are marked <code>cost_basis=original</code> (the lot as bought) and have BOTH quantity and cost adjusted by the split/bonus factor' : '. For a lot written as you bought it, add the optional column <code>cost_basis</code> with the word <code>original</code>') +
      '. The same pair is used for value, P&L, weight, both stops, triage and the after-cost check.</p>' +
      '<p class="hint"><b' + tm('weight_base') + '>Weight base:</b> ' + inr(tot.full_base) + ' = stocks + equity funds' + (tot.cash_counted ? ' (' + inr(tot.weight_base) + ') + the ' + inr(tot.cash_in_base) + ' left of your Money for stocks' : '') + (tot.unpriced_count ? ', with ' + tot.unpriced_count + ' holding(s) without a price counted at cost' : '') +
      (tot.cash_counted ? '' : '. Cash is not counted') + (tot.outside_base > 0 ? '; debt, liquid, gold and silver funds (' + inr(tot.outside_base) + ') are outside the base' : '') + '. Every weight and the trim rule use this base.</p>' +
      (tot.unpriced_count ? '<p class="warntxt">' + tot.unpriced_count + ' holding(s) have no usable price or cost basis and are counted at cost: ' + esc(pf.items.filter(function (it) { return it.unpriced; }).map(function (it) { return it.h.id; }).join(', ')) + '. Their P&L is not known.</p>' : '');
    var hv = holdingVerdicts(pf);
    var rows = pf.items.map(function (it) {
      var h = it.h, st = it.stop || {}, cb = it.cb, hand = checkByHand(it), pnlv = it.value !== null && !hand ? it.value - it.cost : null;
      var orig = cb.convention === 'original', jumped = cb.status === 'PRICE_JUMP_REVIEW', checkTerm = jumped ? 'alert_price_jump' : 'cost_basis_check', checkWord = jumped ? 'check by hand' : 'check cost basis';
      // the row says which convention produced its numbers (WEB-01)
      var convTxt = h.type !== 'STOCK' ? '' : '<br><small' + (cb.usable ? '' : tm(checkTerm)) + '>' + esc(it.pos.label) + '</small>';
      var qtyTxt = it.pos.ok ? nf(it.pos.quantity, h.type === 'MF' ? 3 : (it.pos.quantity % 1 ? 3 : 0)) + (orig && cb.status === 'ADJUSTED' ? '<br><small>file: ' + nf(h.quantity, 0) + '</small>' : '') : nf(h.quantity, h.type === 'MF' ? 3 : 0) + '<br><small>as in your file</small>';
      var costTxt = it.pos.ok ? nf(it.pos.avg_cost) + (orig && cb.status === 'ADJUSTED' ? '<br><small>file: ' + nf(h.avg_cost) + '</small>' : '') : nf(h.avg_cost) + '<br><small>as in your file</small>';
      var entryTxt = h.type !== 'STOCK' ? 'n/a' : hand ? hand : st.entry_stop !== undefined ? pc(st.entry_room_pct) + '<br><small>stop ' + nf(st.entry_stop) + '</small>'
        : !cb.usable ? '<small' + tm(checkTerm) + '>' + checkWord + '</small>' : '<small>not available</small>';
      // WEB-09: the published history is about 260 sessions; an older holding's trailing stop is only partly checked
      var partial = it.high && it.high.partial ? '<br><span class="pill amberpill"' + tm('trail_partial') + '>trailing stop only partly checked (history from ' + esc(it.high.from) + ')</span>' : '';
      var hiTxt = h.type !== 'STOCK' ? 'n/a' : hand ? hand : !cb.trail_ok ? '<small' + tm(checkTerm) + '>' + checkWord + '</small>' : st.trail_stop !== undefined ? pc(st.trail_room_pct) + '<br><small>high ' + (it.high.partial ? 'at least ' : '') + nf(it.high.value) + '</small>' + partial : '<small' + tm('price_history_file') + '>not available' + (it.histReason ? ': ' + esc(it.histReason) : '') + '</small>';
      var termTxt = it.slabFund ? '<small' + tm('mf_kind') + '>' + (h.mf_kind === 'commodity' ? 'gold or silver fund: tax not worked out here' : 'slab rate (' + esc(h.mf_kind) + ' fund), not equity STCG/LTCG') + '</small>' : it.term.term ? (it.term.term === 'LONG_TERM' ? 'LTCG' : 'STCG') : '<small>' + esc(it.term.reason) + '</small>';
      var closeTxt = isNum(it.close) ? nf(it.close) + '<br><small>' + esc(it.asof) + ' ' + badge(it.o) + '</small>' : '<span' + tm('needs_data') + '>NEEDS_DATA</span>';
      return '<tr>' +
        td('<a class="sym" href="#/stock/' + encodeURIComponent(h.id) + '">' + esc(h.id) + '</a><br><small>' + esc(h.name) + '</small>' + convTxt, null, 'wrap') +
        td(esc(h.type), null) +
        td(qtyTxt, 'quantity', 'num') +
        td(costTxt, 'avg_cost', 'num') +
        td(closeTxt, 'close_price', 'num') +
        td(it.value !== null ? inr(it.value) : '<small>at cost ' + inr(it.cost) + '</small>', 'market_value', 'num') +
        td(hand || inr(pnlv), 'unrealised_pnl', 'num ' + sgn(pnlv)) +
        td(hand || pc(pnlv !== null ? (it.value / it.cost - 1) * 100 : null), 'pnl_pct', 'num ' + sgn(pnlv)) +
        td(it.groupRows && it.groupRows.length > 1 ? (it.groupFirst ? (it.groupWeight === null ? '<small>not in the base</small>' : pc(it.groupWeight) + '<br><small' + tm('trim_per_stock') + '>' + it.groupRows.length + ' lots together</small>' + (it.groupUnpriced ? '<br><small>a lot at cost</small>' : '')) : '<small' + tm('trim_per_stock') + '>in the first ' + esc(h.id) + ' row</small>') :
          it.weight === null ? '<small>not in the base</small>' : pc(it.weight) + (it.unpriced ? '<br><small>at cost</small>' : ''), 'weight', 'num') +
        td(termTxt, 'tax_term') +
        td(it.term.term ? (it.term.term === 'LONG_TERM' ? '0' : esc(it.term.days_to_long_term) + '<br><small>from ' + esc(it.term.long_term_from) + '</small>') : 'n/a', 'days_to_ltcg', 'num') +
        td(entryTxt, 'stop_loss_entry', 'num') +
        td(hiTxt, 'stop_loss_trailing', 'num') +
        td(it.row ? esc(it.row.rank === null ? '-' : it.row.rank) + '<br><small>' + esc(W.zoneWord(it.row.decision)) + '</small>' : 'n/a', 'rank', 'num') +
        td(String(hv.filter(function (x) { return x.it === it; })[0].shown.filter(function (a) { return a.severity !== 'INFO'; }).length), 'sell_alert', 'num') + '</tr>';
    });
    el('holdingsTable').innerHTML = errs + table([['Holding', 'portfolio_total'], ['Type', 'holdings_file'], ['Qty', 'quantity', 'num'], ['Avg cost', 'avg_cost', 'num'], ['Close', 'close_price', 'num'],
      ['Value', 'market_value', 'num'], ['P&L', 'unrealised_pnl', 'num'], ['P&L %', 'pnl_pct', 'num'], ['Weight', 'weight', 'num'], ['Tax status', 'tax_term'], ['Days to LTCG', 'days_to_ltcg', 'num'],
      ['Room to entry stop', 'stop_loss_entry', 'num'], ['Room to trailing stop', 'stop_loss_trailing', 'num'], ['Rank', 'rank', 'num'], ['Alerts', 'sell_alert', 'num']], rows, 'wide');
    el('sellAlerts').innerHTML = (pf.weekly === true ? '<p class="hint">This file is the weekly check (the week\'s last close): the rank exit (D22a) applies today.</p>'
      : '<p class="hint"><span' + tm('rank_exit_pending') + '>Rank exit is a weekly rule</span>: this file is ' + (pf.weekly === false ? 'not the weekly check' : 'not marked as the weekly check') + ', so a rank worse than the hold rank is a WATCH today, not a SELL.' +
        (W.isDate((sec('weekly_ranks').v || {}).date) ? ' The rank sells of the last weekly check, ' + esc(W.plainDate(sec('weekly_ranks').v.date)) + ', stay until the next one.' : '') + '</p>') + alertsHtml(pf, false) +
      (pf.profitGoalMissing ? '<p class="hint"><span' + tm('profit_review') + '>Review this profit: not checked</span> - this data file has no profit-review goal (sell_rules.profit_review_goal_daily_pct); the goal is never typed in the page.</p>' : '');
    el('triageTable').innerHTML = table([['Holding', 'triage'], ['P&L %', 'pnl_pct', 'num'], ['Term', 'tax_term'], ['Result', 'triage'], ['Step', 'triage_step', 'num'], ['Harvest value', 'harvest_value', 'num'], ['Reasons and notes', 'triage']],
      pf.items.map(function (it) {
        var t = it.tri;
        return '<tr>' + td('<a class="sym" href="#/stock/' + encodeURIComponent(it.h.id) + '">' + esc(it.h.id) + '</a>', 'triage') + td(checkByHand(it) || pc(t.pnl_pct), 'pnl_pct', 'num ' + (it.basis.length ? '' : sgn(t.pnl_pct))) + td(esc(t.loss_kind || 'n/a'), 'tax_term') +
          td('<span class="pill tri-' + esc(String(t.decision).toLowerCase()) + '"' + tm(TRIAGE_TERM[t.decision] || 'triage') + '>' + esc(t.decision === 'EXIT_HARVEST' ? 'EXIT / HARVEST candidate' : t.decision === 'WATCH' ? 'WATCH - check cost basis' : t.decision) + '</span>', 'triage') +
          td(esc(t.step || '-'), 'triage_step', 'num') +
          td(t.harvest_value === undefined ? '-' : t.harvest_value === null ? esc(t.harvest_math || 'tax constants not available') : inr(t.harvest_value) + (t.harvest_math ? '<br><small>' + esc(t.harvest_math) + '</small>' : ''), 'harvest_value', 'num wrap') +
          td((t.flag_note ? '<b' + tm('red_flag_suspected') + '>' + esc(t.flag_note) + '</b><br>' : '') + esc((t.reasons || []).join(', ')) + (t.tax_note ? '<br><small>' + esc(t.tax_note) + '</small>' : ''), 'triage', 'wrap') + '</tr>';
      }), 'wide');
    el('goalKpis').innerHTML = goalHurdleKpis();
    el('goalTable').innerHTML = table([['Holding', 'after_cost_check'], ['Days held', 'goal_0033', 'num'], ['Goal simple', 'goal_simple', 'num'], ['Goal compound', 'goal_compound', 'num'], ['Gross %', 'pnl_pct', 'num'],
      ['Sell costs', 'trade_costs', 'num'], ['Tax if sold', 'tax_term', 'num'], ['Net % after costs and tax', 'after_cost_check', 'num'], ['Meets simple', 'goal_simple'], ['Meets compound', 'goal_compound']],
      pf.items.map(function (it) {
        var g = it.goal;
        if (!g.ok) return '<tr>' + td(esc(it.h.id), 'after_cost_check') + '<td colspan="9" class="wrap"' + tm('needs_data') + '>' + esc(g.reason) + '</td></tr>';
        return '<tr>' + td(esc(it.h.id), 'after_cost_check') + td(esc(g.days), 'goal_0033', 'num') + td(pc(g.goal_simple_pct, 3), 'goal_simple', 'num') + td(pc(g.goal_compound_pct, 3), 'goal_compound', 'num') +
          td(pc(g.gross_pct), 'pnl_pct', 'num ' + sgn(g.gross_pct)) + td(inr(g.sell_cost, 2), 'trade_costs', 'num') + td(inr(g.tax_if_sold, 2) + '<br><small>' + esc(g.term === 'LONG_TERM' ? 'LTCG' : 'STCG') + '</small>', 'tax_term', 'num') +
          td(pc(g.net_pct) + '<br><small>' + esc(g.math) + (g.exemption_used > 0 ? '; LTCG exemption used here ' + inr(g.exemption_used) : '') + '</small>', 'after_cost_check', 'num wrap ' + sgn(g.net_pct)) +
          td(g.meets_simple ? '<span class="pill good">yes</span>' : '<span class="pill">no</span>', 'goal_simple') + td(g.meets_compound ? '<span class="pill good">yes</span>' : '<span class="pill">no</span>', 'goal_compound') + '</tr>';
      }), 'wide') + exemptionLine(pf);
    renderTaxLots(pf);
    el('pfTaxNote').innerHTML = taxNote(T);
  }
  // One portfolio-level line: how the single yearly LTCG exemption was shared out (WEB-13).
  function exemptionLine(pf) {
    var ex = pf.exemption;
    if (!pf.exemptionKnown) return '<p class="hint pad"><span' + tm('ltcg_exemption') + '>LTCG exemption</span>: your profile does not say how much is left this FY, so none is assumed (tax if sold is shown before any exemption).</p>';
    var used = pf.items.filter(function (it) { return it.exemption > 0; }).map(function (it) { return esc(it.h.id) + ' ' + inr(it.exemption); });
    return '<p class="hint pad"><span' + tm('ltcg_exemption') + '>LTCG exemption</span> left this FY (your profile): ' + inr(ex.available) + '. It is used once for the whole portfolio, in the order of your file' +
      (used.length ? ': ' + used.join(', ') : ': no long-term gain to use it on') + '. Unused: ' + inr(ex.unused) +
      '. The tax-lots card works out its own unused exemption: the full yearly amount less what you booked this FY (tax.realised_this_fy), before any of these sales. So the two figures can differ.</p>';
  }
  function goalHurdleKpis() {
    var g30 = W.goalForDays(30), g365 = W.goalForDays(365);
    return kpi('30 days - simple', 'goal_simple', pc(g30.simple_pct, 3), '30 x 0.033%') +
      kpi('30 days - compound', 'goal_compound', pc(g30.compound_pct, 5), '(1.00033)^30 - 1') +
      kpi('Annual hurdle - simple', 'annual_hurdle', pc(g365.simple_pct, 3), '365 x 0.033%') +
      kpi('Annual hurdle - compound', 'annual_hurdle', pc(g365.compound_pct, 3), '(1.00033)^365 - 1');
  }
  function taxNote(T) {
    if (!T.tc) return '<span' + tm('tax_term') + '>Tax and cost constants: not available</span> in the data, so tax status, harvest values and the after-cost check show "not available".';
    return '<span' + tm('trade_costs') + '>Tax and cost constants</span> from ' + esc(T.tc.source_file) + ' (reviewed ' + esc(T.tc.reviewed_on) + ', resolved for ' + esc(T.tc.resolved_for) + ') ' + badge(T.o) +
      (T.o === 'SAMPLE' ? ' - the copy in the SAMPLE file; a test keeps it identical to engine/config/costs_tax.json.' : '') +
      ' Surcharge (tax.surchargePct in your profile) is used in the harvest figures here and for the short-term need and the idle-cash comparison on the Planner; the after-cost check and the emergency-fund bucket leave it out. Confirm tax decisions with a CA.';
  }

  /* ---------- RN-6 (G077): tax lots per demat + Feb-Mar harvest preview (My money) ---------- */
  // Information only: estimates from your own files and the dated constants; never an order, not tax advice.
  var RN6_FLAG_TEXT = {
    SURCHARGE_NOT_SET: 'Surcharge not set in your profile (tax.surchargePct): taken as 0.',
    LTCG_EXEMPTION_NOT_SET: 'LTCG exemption left this FY not set in your profile: none assumed.',
    COSTS_NOT_AVAILABLE: 'trade-cost constants not available: costs not included',
    FUND_COSTS_NOT_INCLUDED: 'fund exit load and STT on redemption not included',
    GRANDFATHERED_COST_NOT_APPLIED: 'bought before the 2018 grandfathering date: the cost may be the 31 Jan 2018 value (s.90(7)); shown on your own cost',
    NO_SAVING_GAINS_ALREADY_EXEMPT: 'no saving this year: the loss must be set off against gains that are already inside the exemption',
    LOSS_CARRIED_FORWARD: 'part or all carried forward (s.111)'
  };
  var RN6_BASIS_TEXT = { DEMERGER_CHECK: 'demerger', CASH_EVENT_CHECK: 'dividend or rights issue whose amount was not read', PRICE_JUMP_CHECK: 'price jump that may be a split or bonus' };
  function rn6Flag(f) {
    var m = /^EXIT_LOAD_NOT_SET:(\w+)$/.exec(f);
    var b = /^COST_BASIS_CHECK:([A-Z_]+?)((?:_\d{4}-\d{2}-\d{2})*)$/.exec(f);        // G352
    if (b) return 'cost and price may not be comparable: ' + (RN6_BASIS_TEXT[b[1]] || b[1]) + b[2].replace(/_/g, ' ') + ' (see the note of this stock on Today\'s list)';
    var y = /^LTCG_EXEMPTION_OF_SALE_YEAR:(.+):([\d.]+)$/.exec(f);        // G356
    if (y) return 'The sale falls in ' + y[1] + ': the tax-free amount of that year is used, ' + inr(Number(y[2])) + ' (the yearly figure in force now), if you book no other long-term gain in that year. What is left of this year does not count.';
    var z = /^LTCG_EXEMPTION_NOT_IN_DATA:(.+)$/.exec(f);
    if (z) return 'The sale falls in ' + z[1] + ', but the yearly tax-free amount is not in the data: none assumed.';
    if (m) return 'No exit load entered for ' + m[1] + ' (rates.' + m[1] + '.exit_load_pct and exit_load_within_days, from the scheme document): not included.';
    return RN6_FLAG_TEXT[f] || f;
  }
  function rn6Profile() { var t = (S.profile && S.profile.tax) || {}; return { realised: t.realised_this_fy || null, carried: t.carried_forward || null, surchargePct: isNum(t.surchargePct) ? t.surchargePct : null }; }
  function taxLotsInputs(pf) {
    var prices = {}, rows = pf.items.map(function (it, i) {
      if (isNum(it.close) && it.pos && it.pos.ok) prices[it.h.id] = it.close;
      return { account: it.h.account || null, type: it.h.type, id: it.h.id, name: it.h.name, mf_kind: it.h.mf_kind, buy_date: it.h.buy_date, line: it.h.line || i + 2,
        quantity: it.pos && it.pos.ok ? it.pos.quantity : null, avg_cost: it.pos && it.pos.ok ? it.pos.avg_cost : null,
        basis_check: it.basis.map(function (a) { return a.code + (a.dates.length ? '_' + a.dates.join('_') : ''); }) };   // G352
    });
    return { rows: rows, prices: prices };
  }
  function taxLotsHtml(L, H, tcOrigin) {
    var acc = function (a) { return a ? esc(a) : '<small>one account</small>'; };
    var lotRows = [];
    L.groups.forEach(function (g) {
      g.lots.forEach(function (l, k) {
        lotRows.push([acc(g.account), k === 0 ? '<a class="sym" href="#/stock/' + encodeURIComponent(g.id) + '">' + esc(g.id) + '</a>' : '<small>' + esc(g.id) + '</small>',      // AS-70: named on every lot (a phone shows each lot as its own block)
          esc(l.buy_date || 'no date') + (k === 0 && g.lots.length > 1 ? '<br><small>sold first (FIFO)</small>' : ''), nf(l.quantity, g.type === 'MF' ? 3 : 0), f2(l.avg_cost),
          g.slab_fund ? '<small' + tm('mf_kind') + '>other tax rule (debt, liquid, gold or silver fund)</small>' : l.term ? (l.term === 'LONG_TERM' ? 'LTCG' : 'STCG' + (l.long_term_from ? '<br><small>long-term from ' + esc(l.long_term_from) + '</small>' : '')) : '<small>' + esc(l.term_reason || 'n/a') + '</small>',
          l.basis_check ? '<small class="warntxt"' + tm('cost_basis_check') + '>check by hand</small>' : l.gain === null || l.gain === undefined ? '<small>no price</small>' : '<span class="' + sgn(l.gain) + '">' + inr(l.gain) + '</span>',
          l.flags.map(function (f) { return '<small' + (f === 'GRANDFATHERED_COST_NOT_APPLIED' ? tm('grandfathered_cost') : '') + '>' + esc(rn6Flag(f)) + '</small>'; }).join('<br>')]);
      });
    });
    var out = '<p class="hint pad"><span' + tm('tax_lots_fifo') + '>Your lots, grouped per demat account</span> (holdings.csv <code>account</code> column; blank = one account), oldest first: a sale in a demat takes its oldest shares first (FIFO per demat, CBDT Circular 768). Gains at the latest close, before costs and tax. ' + badge(tcOrigin) + '</p>' +
      rtable([['Demat', 'demat_account_column'], ['Holding', 'tax_lots_fifo'], ['Lot bought', 'tax_lots_fifo'], ['Qty', 'quantity', 'num'], ['Avg cost', 'avg_cost', 'num'], ['Term', 'tax_term'], ['Gain at close', 'unrealised_pnl', 'num'], ['Notes', 'tax_lots_fifo']], lotRows);
    if (L.notes.indexOf('GRANDFATHERING_DATE_NOT_LOADED') >= 0) out += '<p class="hint pad"><small' + tm('grandfathered_cost') + '>The 2018 grandfathering date is not in this data file yet, so lots bought before it are not marked.</small></p>';
    if (!H.ok) return out + '<p class="bad pad">Harvest preview not computed: ' + esc(H.reason) + (H.missing ? ' (' + esc(H.missing.join(', ')) + ')' : '') + '.</p>';
    var b = H.base;
    out += '<h3 class="pad"><span' + tm('harvest_preview') + '>Feb-Mar harvest preview</span> <small>' + esc(H.fy) + ', ends ' + esc(H.fy_end) + ' (' + H.days_to_fy_end + ' days)' + (H.window === 'OPEN' ? ' - <b>window open</b>' : ' - preview; the window is 1 Feb to 31 Mar') + '</small></h3>' +
      '<p class="pad"><span' + tm('realised_this_fy') + '>Booked so far this FY</span> (your profile): ' + (H.flags.indexOf('REALISED_NOT_ENTERED') >= 0 ? '<b class="warntxt">not entered - none assumed</b>' :
        'net short-term ' + inr(b.net_stcg) + ', net long-term ' + inr(b.net_ltcg)) + '; <span' + tm('loss_setoff_order') + '>after the set-off</span> the estimated tax on these gains is <b>' + inr(b.tax, 2) + '</b>; <span' + tm('ltcg_exemption') + '>exemption unused</span> ' + inr(b.exemption_unused) + '.<br><small>' + esc(b.steps.join('; ')) + '</small></p>';
    out += '<h4 class="pad"><span' + tm('harvest_preview') + '>Losses you could book</span></h4>' + (H.losses.length ? rtable([['Holding', 'harvest_preview'], ['Demat', 'demat_account_column'], ['Loss booked', 'harvest_preview', 'num'], ['Tax this year down by', 'loss_setoff_order', 'num'], ['Carried forward', 'loss_setoff_order', 'num'], ['Sell + rebuy costs', 'trade_costs', 'num'], ['How', 'harvest_preview']],
      H.losses.map(function (c) { return [esc(c.id), acc(c.account), inr(c.realised, 2), '<b>' + inr(c.tax_saved, 2) + '</b>', inr(c.carry_forward_added, 2), c.round_trip_cost === null ? '<small>not included</small>' : inr(c.round_trip_cost, 2),
        esc(c.text) + (c.flags.length ? '<br><small>' + esc(c.flags.map(rn6Flag).join('; ')) + '</small>' : '')]; })) +
      (H.all_losses ? '<p class="pad">All of them together: tax this year down by about <b>' + inr(H.all_losses.tax_saved, 2) + '</b>.</p>' : '') : empty('No holding would book a loss if sold today.'));
    out += '<h4 class="pad"><span' + tm('unused_exemption_fill') + '>Unused exemption: long-term gains you could book</span></h4>' + (H.fill.length ? rtable([['Holding', 'unused_exemption_fill'], ['Demat', 'demat_account_column'], ['Shares / units', 'quantity', 'num'], ['Gain booked', 'unused_exemption_fill', 'num'], ['Later tax avoided', 'unused_exemption_fill', 'num'], ['Sell + rebuy costs', 'trade_costs', 'num'], ['How', 'unused_exemption_fill']],
      H.fill.map(function (f) { return [esc(f.id), acc(f.account), nf(f.quantity, f.type === 'MF' ? 3 : 0), inr(f.gain, 2), inr(f.future_tax_avoided, 2), f.round_trip_cost === null ? '<small>not included</small>' : inr(f.round_trip_cost, 2),
        esc(f.text) + (f.flags.length ? '<br><small>' + esc(f.flags.map(rn6Flag).join('; ')) + '</small>' : '')]; })) : empty(H.flags.indexOf('LOSS_ABSORBS_FIRST') >= 0 ? 'Not now: your unused losses (' + inr(b.carry_forward.stcl + b.carry_forward.ltcl) + ') would be used up first, not the exemption.' : b.exemption_unused > 0 ? 'No long-term gain to book.' : 'The exemption is used up by what you booked this FY.'));
    if (H.excluded.length) out += '<p class="hint pad">Left out: ' + esc(H.excluded.map(function (x) { return x.id + ' (' + x.text + ')'; }).join('; ')) + '.</p>';
    out += '<ul class="evidence pad"><li' + tm('same_day_rebuy') + '>' + esc(W.HARVEST_NOTES.SAME_DAY_REBUY_NETTED) + '</li>' + H.notes.filter(function (n) { return n !== W.HARVEST_NOTES.SAME_DAY_REBUY_NETTED; }).map(function (n) { return '<li>' + esc(n) + '</li>'; }).join('') +
      H.flags.filter(function (f) { return f === 'SURCHARGE_NOT_SET'; }).map(function (f) { return '<li>' + esc(rn6Flag(f)) + '</li>'; }).join('') + '</ul>';
    return out;
  }
  function renderTaxLots(pf) {
    var box = el('taxLotsOut');
    if (!box) return;
    if (!S.holdings.length) { box.innerHTML = empty('Tax lots and the harvest preview appear after you load holdings.'); return; }
    box.innerHTML = safeCall(function () {
      var T = pf.T, inp = taxLotsInputs(pf), today = todayIst(), pr = rn6Profile();
      var L = W.taxLots(inp.rows, inp.prices, today, T.tc), H = W.harvestPreview(L, T.tc, today, { realised: pr.realised, carried: pr.carried, surchargePct: pr.surchargePct });
      return taxLotsHtml(L, H, T.o);
    }, 'tax lots');
  }

  /* ---------- RN-6 (G077): idle cash - FD vs liquid fund vs arbitrage fund, post-tax (Planner) ---------- */
  function idleCashHtml(r) {
    if (!r.ok) return '<p class="bad pad">Not computed: ' + esc(r.reason) + '.</p>';
    var names = { FD: ['FD', 'sweep_fd'], LIQUID: ['Liquid fund', 'liquid_fund'], ARBITRAGE: ['Arbitrage fund', 'arbitrage_fund'] };
    var rows = r.rows.map(function (x) {
      var n = names[x.product];
      if (!x.ok) return ['<span' + tm(n[1]) + '>' + n[0] + '</span>', '<span class="bad"' + tm('needs_data') + '>' + esc(x.reason === 'STT_RATE_MISSING' ? 'STT rate on fund redemptions not in this data file yet' : x.reason) + '</span>', '', '', '', '', '', '', ''];
      return ['<span' + tm(n[1]) + '>' + n[0] + '</span>' + (r.best === x.product ? ' <span class="pill good">highest after tax</span>' : ''), pc(x.pre_tax_pct) + (x.product === 'FD' ? '<br><small>as the bank prints it</small>' : '') + '<br><small>' + esc(x.source) + ', ' + esc(x.asof) + '</small>', inr(x.gross_gain, 2), inr(x.exit_load, 2), inr(x.stt, 2), inr(x.tax, 2), '<b>' + inr(x.net_gain, 2) + '</b>', '<b>' + pc(x.post_tax_pct) + '</b>', '<small>' + esc(x.math) + '</small>'];
    });
    return rtable([['Product', 'idle_cash_compare'], ['Pre-tax % a year (your rate)', 'rate_source', 'num'], ['Gain', 'idle_cash_compare', 'num'], ['Exit load', 'exit_load', 'num'], ['STT', 'stt_fund_redemption', 'num'], ['Tax', 'post_tax_yield', 'num'], ['Net gain', 'idle_cash_compare', 'num'], ['Post-tax % a year', 'post_tax_yield', 'num'], ['Arithmetic', 'idle_cash_compare']], rows) +
      (r.flags.length ? '<ul class="planwarn pad">' + r.flags.map(function (f) { return '<li class="warntxt">' + esc(rn6Flag(f)) + '</li>'; }).join('') + '</ul>' : '') + '<p class="tiny pad">' + esc(r.note) + '</p>';
  }
  function renderIdleCash(T, p, today) {
    var box = el('idleCashOut');
    if (!box) return;
    if (!p) { box.innerHTML = empty('The comparison appears after you load a profile (it uses your FD, liquid and arbitrage rates and your slab).'); return; }
    box.innerHTML = safeCall(function () {
      var st = (p.allocation && p.allocation.short_term_need) || {}, ia = el('idleAmount'), dy = el('idleDays'), typed = function (e) { return e.value.trim() !== '' || !!(e.validity && e.validity.badInput); };
      var a = typed(ia) ? Number(ia.value) : isNum(st.amount) ? st.amount : null;
      var d = typed(dy) ? Number(dy.value) : isNum(st.months) ? W.needDays(today, st.months) : null;
      // AS-70: a typed 0 or a negative number is said, never replaced by the profile's amount; nothing typed and nothing in the profile is not Rs 0
      if (!(a > 0)) return '<p class="bad pad">' + (typed(ia) ? 'The amount must be a number above 0.' : 'No amount: type one above, or set allocation.short_term_need in your profile.') + '</p>';
      if (!(d > 0)) return '<p class="bad pad">' + (typed(dy) ? 'The days must be a number above 0.' : 'No number of days: type it above, or set allocation.short_term_need in your profile.') + '</p>';
      var pt = p.tax || {};
      return '<p class="hint pad">For ' + inr(a) + ' over ' + esc(d) + ' days' + (el('idleAmount').value.trim() || el('idleDays').value.trim() ? '' : ' (your profile\'s short-term need; type other numbers above)') + '.</p>' +
        idleCashHtml(W.idleCashCompare(a, d, p.rates || {}, T.tc, { today: today, slabRatePct: pt.slabRatePct, surchargePct: isNum(pt.surchargePct) ? pt.surchargePct : null, ltcgExemptionRemaining: pt.ltcgExemptionRemaining }));
    }, 'idle cash');
  }

  /* ---------- PLANNER ---------- */
  /* ---------- RN-5: MF review card (Planner) - Jay's MF rows stay in this tab ---------- */
  // The card's data, from ONE file only (fix round 2, lead ruling): with the real file in use, only the real
  // mf_review and mf_navs - a real file without mf_review shows MF_REVIEW_NOT_PUBLISHED, never the SAMPLE block or
  // SAMPLE NAV rows; the SAMPLE block only when the real file is not in use (Sample only mode, or it did not load).
  // Each NAV row is a copy tagged with its origin (the same-index rank never mixes files, review M8).
  function mfInputs(real, sample, realMode) {
    var tag = function (o) { return function (n) { return Object.assign({}, n, { origin: o }); }; };
    if (realMode) return { review: real && real.mf_review ? { v: real.mf_review, o: 'REAL' } : { v: null, o: 'NONE',
        why: 'The engine\'s file has no "mf_review" section yet (it comes with the first weekly fund check, benchmarks-weekly on Saturdays).' },
      navs: ((real && real.mf_navs) || []).map(tag('REAL')) };
    return { review: sample && sample.mf_review ? { v: sample.mf_review, o: 'SAMPLE' } : { v: null, o: 'NONE', why: 'No file loaded.' },
      navs: ((sample && sample.mf_navs) || []).map(tag('SAMPLE')) };
  }
  // LA12-7 (D212): a fund of his that latest.json does not hold has its NAV in data/fund_navs.json, as on My money (findNav)
  function withOwnNavs(navs, funds) {
    var has = {}, more = [];
    navs.forEach(function (n) { has[String(n.scheme_code)] = 1; });
    funds.forEach(function (h) {
      var x = has[String(h.id)] ? null : findNav(h.id);
      if (x && x.o === 'REAL') { has[String(h.id)] = 1; more.push(Object.assign({}, x.n, { origin: 'REAL' })); }
    });
    return navs.concat(more);
  }
  // read-only test hook (window.MM.planner.mfInputsHtml): the inputs the card picks and the HTML it then shows
  function mfInputsHtml(d) {
    var inp = mfInputs(d.real, d.sample, !!d.realMode);
    return JSON.stringify({ review_o: inp.review.o, navs: inp.navs.map(function (n) { return { scheme_code: n.scheme_code, origin: n.origin }; }),
      html: mfReviewHtml({ holdings: d.holdings || [], review: inp.review, navs: inp.navs, portfolios: {} }) });
  }
  function rollingHtml(r) {
    if (!r) return '<small>not in the weekly file</small>';
    if (r.status !== 'OK') {
      var t = r.status === 'NO_DATA' ? 'no NAV history' : 'fund younger than ' + r.years + ' years: no number';
      return '<span' + tm('rolling_return') + '>' + esc(r.status) + '</span><br><small>' + t + (r.index_note ? '; ' + esc(r.index_note) : '') + '</small>' + proxyLineHtml(r.proxy);
    }
    var ix = r.index;
    return '<b>median ' + pc(r.median_pct) + '</b> a year<br><small>' + pc(r.min_pct) + ' to ' + pc(r.max_pct) + ' over ' + r.windows + ' windows, ' + esc(r.first_start) + ' to ' + esc(r.last_end) + '</small>' +
      (ix ? '<br><small>Index, same ' + ix.windows + ' windows (' + esc(ix.first_start) + ' to ' + esc(ix.last_end) + '): median ' + pc(ix.median_pct) + '; fund vs index ' +
        (isNum(r.median_diff_pct) ? (r.median_diff_pct > 0 ? '+' : '') + nf(r.median_diff_pct) + ' points median' : 'n/a') + '; fund beat it in ' + pc(r.beat_index_share_pct, 1) + ' of them</small>' :
        '<br><small>index comparison not available' + (r.index_note ? ': ' + esc(r.index_note) : '') + '</small>');
  }
  // G266 (G231, D141): a fund younger than the window may carry `proxy` (fund_check.proxy_rolling): its own index TRI
  // less its TER - labelled PROXY with its source, never the fund's own number. No proxy key = nothing added.
  function proxyLineHtml(p) {
    if (!p || typeof p !== 'object') return '';
    var lab = '<span class="pill amberpill"' + tm('proxy_rolling') + '>PROXY</span> ';
    if (p.status !== 'PROXY') return '<br><small class="proxyline">' + lab + pill(p.status || 'MISSING', true) + ' ' + esc(p.reason || 'no reason given') + '</small>';
    return '<br><small class="proxyline">' + lab + 'median ' + pc(p.median_pct) + ' a year, ' + pc(p.min_pct) + ' to ' + pc(p.max_pct) + ' over ' + esc(isNum(p.windows) ? p.windows : '?') + ' windows, ' +
      esc(p.first_start || '?') + ' to ' + esc(p.last_end || '?') + '; TER ' + (isNum(p.ter_pct) ? pc(p.ter_pct) : 'n/a') + ' a year (' + esc(p.ter_source || 'source not stated') + '). ' + esc(p.label || 'PROXY: not the fund\'s NAV') + '</small>';
  }
  // G266 (G229, D141 (1)): the constituent-list snapshot the overlap lists come from (mf_tracking.lists_snapshot) -
  // the ranker's own snapshot; an expired or missing one says so with the engine's reason.
  function listsSnapshotHtml(v) {
    if (!v) return '';
    var ls = v.lists_snapshot, head = '<p class="pad" id="mfListsSnapshot"><b' + tm('lists_snapshot') + '>Constituent-list snapshot</b>: ';
    if (!ls || typeof ls !== 'object') return head + pill('MISSING', true) + ' not in this file (the engine adds it from MB-1b on).</p>';
    if (ls.status !== 'OK') return head + pill(ls.status || 'MISSING', true) + ' ' + esc(ls.reason || 'no reason given') + (ls.asof ? ' (snapshot of ' + esc(ls.asof) + ')' : '') + '. No member list is used for overlap from it.</p>';
    return head + 'OK, snapshot of ' + esc(ls.asof || '?') + ', last verified ' + esc(ls.verified_on || 'not stated') + ' (' + esc(ls.location || 'location not stated') + ')' +
      (ls.unreviewed ? ' <span class="pill amberpill">UNREVIEWED</span>' : '') + '. The same snapshot the ranker uses.</p>';
  }
  function fallsHtml(f) {
    if (!f) return '<small>not in the weekly file</small>';
    if (f.status !== 'OK') return '<span' + tm('fall_capture') + '>' + esc(f.status) + '</span><br><small>' + (f.status === 'NO_FALL' ? 'no Nifty 50 fall of ' + f.min_fall_pct + '% or more since ' + esc(f.since) : 'no data') + '</small>';
    return (f.episodes_total > f.episodes.length ? '<small>last ' + f.episodes.length + ' of ' + f.episodes_total + ' falls</small><br>' : '') + f.episodes.map(function (e) {
      return '<small>' + esc(e.peak) + ' to ' + esc(e.trough) + (e.ongoing ? ' (still below the peak)' : '') + ': Nifty ' + pc(e.nifty_fall_pct) + ', fund ' + (isNum(e.fund_fall_pct) ? pc(e.fund_fall_pct) : 'n/a') +
        (isNum(e.fund_fall_pct) && e.fund_fall_pct >= 0 ? ' (the fund did not fall)' : isNum(e.capture_pct) ? ' = <b>' + nf(e.capture_pct, 1) + '%</b> of the fall' : '') + (e.note ? ' (' + esc(e.note) + ')' : '') + '</small>';
    }).join('<br>');
  }
  function renderMfReview() {
    var out = el('mfReviewOut');
    if (!out) return;
    var inp = mfInputs(S.real, S.sample, useReal()), rs = inp.review, mf = (S.holdings || []).filter(function (h) { return h.type === 'MF'; });
    setBadge('mfReviewBadge', rs.o);
    var sel = el('mfPortfolioFund'), cur = sel.value;
    sel.innerHTML = '<option value="">Pick one of your funds</option>' + mf.map(function (h) { return '<option value="' + esc(h.id) + '"' + (h.id === cur ? ' selected' : '') + '>' + esc(h.name || h.id) + ' (' + esc(h.id) + ')</option>'; }).join('');
    out.innerHTML = mfReviewHtml({ holdings: mf, review: rs, navs: withOwnNavs(inp.navs, mf), portfolios: S.mfPortfolios || {} });
  }
  // The card's HTML from its inputs (read-only test hook window.MM.planner.mfReviewHtml; display only).
  function mfReviewHtml(d) {
    var mf = d.holdings || [], rs = d.review || { v: null, o: 'NONE', why: 'No file loaded.' };
    if (!mf.length) return empty('No mutual-fund rows loaded. Add MF rows (type MF, id = AMFI scheme code) to holdings.csv on My money, or press "Load SAMPLE files".');
    var r = W.mfReview(mf, { navs: d.navs || [], review: rs.v, portfolios: d.portfolios || {} });
    var head = '<p class="pad"><span' + tm('mf_review') + '>Weekly fund check:</span> ' + (rs.v ? esc(rs.v.status) + (rs.v.computed_on ? ' (' + esc(rs.v.computed_on) + ')' : '') + (rs.v.stale ? ' <b class="warntxt">stale</b>' : '') + (rs.v.reason ? ' - ' + esc(rs.v.reason) : '') : esc(rs.why)) + '</p>';
    var rows = r.rows.map(function (x) {
      var t = x.tracking;
      var tdh = t ? (t.status === 'OK' && isNum(t.pct) ? '<b>' + (t.pct > 0 ? '+' : '') + nf(t.pct) + ' points</b><br><small>fund ' + pc(t.fund_return_pct) + ' vs index ' + pc(t.tri_return_pct) + ', ' + esc(t.from) + ' to ' + esc(t.to) + (t.stale ? '; stale' : '') + '</small>' : '<span' + tm('tracking_difference') + '>' + esc(t.status) + '</span>' + (t.reason ? '<br><small>' + esc(t.reason) + '</small>' : '')) : '<small>not computed for this fund</small>';
      var older = x.check && x.check.computed_on && rs.v && x.check.computed_on !== rs.v.computed_on;   // review M5
      return [esc(x.name || x.code) + '<br><small>scheme ' + esc(x.code) + '</small> ' + (x.nav && x.nav.origin ? badge(x.nav.origin) : '') + (older ? '<br><small class="warntxt">fund check of ' + esc(x.check.computed_on) + ' (older)</small>' : ''),
        '<span' + tm('mf_category') + '>' + esc(x.category_text) + '</span>',
        tdh + (x.same_index ? '<br><small' + tm('same_index_rank') + '>' + esc(x.same_index.text) + '</small>' : ''),
        rollingHtml(x.check && x.check.rolling_3y), rollingHtml(x.check && x.check.rolling_5y), fallsHtml(x.check && x.check.fall_capture),
        '<span' + tm('fund_overlap') + '>' + esc(x.members.text) + '</span>',
        '<span class="pill ' + (x.guidance.code === 'CORE_HOLD' ? 'good' : 'amberpill') + '"' + tm('mf_guidance') + '>' + esc(x.guidance.code) + '</span><br><small>' + esc(x.guidance.text) + '</small>' + (x.guidance.reasons.length ? '<br>' + codeChips(x.guidance.reasons) : '')];
    });
    head += safeCall(function () { return listsSnapshotHtml(rs.v); }, 'The list snapshot');   // G266
    var tbl = rtable([['Fund', 'mf_review'], ['Category', 'mf_category'], ['1-year tracking difference', 'tracking_difference'], ['Rolling 3 years', 'rolling_return'], ['Rolling 5 years', 'rolling_return'],
      ['Falls vs Nifty 50', 'fall_capture'], ['Overlap source', 'fund_overlap'], ['Guidance', 'mf_guidance']], rows);
    var pairs = '<h3 class="pad"><span' + tm('fund_overlap') + '>Overlap between your funds</span></h3><ul class="pad">' +
      (r.pairs.length ? r.pairs.map(function (p) { return '<li>' + esc(p.text) + '</li>'; }).join('') : '<li>No pair of your funds has a member list on both sides.</li>') +
      r.no_members.map(function (x) { return '<li><small>' + esc(x.label) + ': ' + esc(x.text) + '</small></li>'; }).join('') + '</ul>';
    return head + tbl + pairs + '<p class="tiny pad">Display only: no fund is picked by expense ratio (no allowed source for it yet) and no reduce / stop rule is decided. Your fund files never leave this browser.</p>';
  }
  /* ---------- Batch I (G269, D178): what a fund's higher fee costs, in rupees ---------- */
  function renderTerCost() {
    var out = el('terCostOut'), mf = (S.holdings || []).filter(function (h) { return h.type === 'MF'; });
    if (!mf.length) { out.innerHTML = '<div class="pad">' + empty('No mutual-fund rows loaded.') + '</div>'; return; }
    if (!S.ownMoney && !S.ownMoneyErr) { out.innerHTML = '<div class="pad">' + empty('Loading the fund fees...') + '</div>'; needOwnMoney(function () { if (S.page === 'planner') renderTerCost(); }); return; }
    out.innerHTML = safeCall(function () {
      var g = W.growthInput(S.terGrowth), funds = [], by = {}, long = g.state === 'OK', assumed = '';
      mf.forEach(function (h) { if (!by[h.id]) { by[h.id] = { code: h.id, name: h.name, quantity: 0 }; funds.push(by[h.id]); } by[h.id].quantity += h.quantity; });      // the lots of one scheme are one fund
      var total = 0, ten = 0, twenty = 0, n = 0, rows = funds.map(function (f) {
        var nav = findNav(f.code), value = nav && isNum(nav.n.nav) ? f.quantity * nav.n.nav : null;
        var r = W.terGapCost({ code: f.code, value: value }, S.ownMoney && S.ownMoney.ter, todayIst(), long ? g.value : null);
        if (r.yearly_inr !== null) { total += r.yearly_inr; n++; ten += r.ten_inr || 0; twenty += r.twenty_inr || 0; }
        if (r.long_text) assumed = r.long_text;
        var cells = [esc(f.name || f.code) + '<br><small>scheme ' + esc(f.code) + '</small>', value === null ? '<small>no NAV</small>' : inr(value) + '<br><small>NAV of ' + esc(nav.n.nav_date) + '</small>',
          r.ter_pct === null ? '<b class="warntxt">MISSING</b>' : pc(r.ter_pct) + (r.best_pct === null ? '' : '<br><small>lowest ' + pc(r.best_pct) + '</small>'),
          r.yearly_inr === null ? '<small>no number</small>' : '<b>' + inr(r.yearly_inr, 2) + '</b>', '<small>' + esc(r.text) + '</small>'];
        if (long) cells.splice(4, 0, r.ten_inr === null ? '<small>-</small>' : inr(r.ten_inr, 2), r.twenty_inr === null ? '<small>-</small>' : inr(r.twenty_inr, 2));
        return cells;
      });
      var head = [['Fund', 'ter_gap_cost'], ['Value now', 'ter_gap_cost', 'num'], ['TER', 'ter_gap_cost', 'num'], ['Extra a year', 'ter_gap_cost', 'num'], ['How', 'ter_gap_cost']];
      if (long) head.splice(4, 0, ['In 10 years', 'ter_growth_input', 'num'], ['In 20 years', 'ter_growth_input', 'num']);
      return (S.ownMoneyErr ? '<p class="bad pad">The fund fees did not load (' + esc(S.ownMoneyErr) + ').</p>' : '') + rtable(head, rows) +
        '<p class="hint pad">' + (n ? 'Together: <b>' + inr(total, 2) + '</b> a year more than the cheapest known direct plans.' + (assumed ? ' With your rate: ' + inr(ten, 2) + ' in 10 years, ' + inr(twenty, 2) + ' in 20.' : '') + ' ' : '') +
        esc(assumed || (g.state === 'INVALID' ? 'The growth rate must be a plain number from ' + W.GROWTH_RANGE[0] + ' to ' + W.GROWTH_RANGE[1] + ': no long figure.' : 'For a 10- and 20-year figure type a growth rate; the site never assumes one.')) +
        ' TERs: AMFI, by hand in costs_tax.json, each with its date. A switch can cost tax and an exit load: this is not advice to switch.</p>';
    }, 'the fee cost');
  }
  var MF_FILE_MAX_BYTES = 2000000;                    // review M3: a monthly portfolio CSV is a few kB
  var MF_FILE_STATUS = { OK: ['good', ''], NO_WEIGHTS: ['good', ' (no weight column: names-only overlap)'],
    WEIGHTS_INCOMPLETE: ['warntxt', ''], WEIGHT_TOTAL_OUT_OF_RANGE: ['warntxt', ''] };
  function setMfPortfolio(text, name) {
    var code = el('mfPortfolioFund').value;
    if (!code) { el('mfReviewStatus').innerHTML = '<p class="bad">Pick the fund this file belongs to first, then choose the file again.</p>'; return; }
    var r = W.parseFundPortfolioCsv(text), had = !!(S.mfPortfolios && S.mfPortfolios[code]);
    S.mfPortfolios = S.mfPortfolios || {};
    if (!r.rows.length) {                              // review M4: a failed load never leaves the old file in use
      delete S.mfPortfolios[code];
      el('mfReviewStatus').innerHTML = '<p class="bad">' + esc(name) + ': no holdings read for scheme ' + esc(code) + ' (' + esc(r.errors.join(', ')) + ')' +
        (r.errors.indexOf('MISSING_COLUMNS:isin_or_symbol') >= 0 ? '. The first line must be the header row with an ISIN or Symbol column - delete any title rows above it' : '') +
        (had ? '. The earlier file for this fund is no longer used' : '') + '.</p>';
      return;
    }
    S.mfPortfolios[code] = { rows: r.rows, weighted: r.weighted, label: name };
    // 09-17 (c): rows with only an ISIN are matched to the BUY rows through the public ISIN list (read once, when needed)
    if (!S.isinMap && r.rows.some(function (x) { return !x.symbol; })) loadIsinMap().then(function (m) { S.isinMap = m; if (S.page === 'today') renderPage('today'); });
    var st = MF_FILE_STATUS[r.status] || ['warntxt', ''];
    var msg = r.status === 'WEIGHTS_INCOMPLETE' ? 'weights incomplete (' + r.weight_unreadable + ' row' + (r.weight_unreadable === 1 ? '' : 's') + ' unreadable: kept, names-only overlap for this file)' :
      r.status === 'WEIGHT_TOTAL_OUT_OF_RANGE' ? 'weights add up to ' + r.total_weight_pct + '% - outside 50-101%: check the sheet (fractions instead of %?)' :
      r.weighted ? 'weights add up to ' + r.total_weight_pct + '%' : '';
    el('mfReviewStatus').innerHTML = '<p class="' + st[0] + '">' + esc(name) + ': ' + r.rows.length + ' holdings read for scheme ' + esc(code) +
      (msg ? '; ' + esc(msg) : '') + st[1] + (r.skipped ? '; ' + r.skipped + ' line(s) without an ISIN or symbol skipped (cash, TREPS)' : '') + '. Kept in this tab only.</p>';
  }
  function renderPlanner() {
    var T = taxCtx(), p = S.profile, today = todayIst();
    setBadge('planBadge', T.o);
    renderTerCost();                                   // G269
    renderMfReview();                                  // RN-5: needs only the MF rows, not the profile
    if (!p) {
      el('planOut').innerHTML = empty('No profile loaded. Pick your user_profile.json above, or press "Load SAMPLE files".');
      el('ratesOut').innerHTML = empty('Rates appear after you load a profile.');
      el('taxOut').innerHTML = taxInputsHtml(T, null);
      renderIdleCash(T, null, today);
      return;
    }
    var tax = plannerTax(T, p);
    var a = W.allocate(p.allocation || {}, p.rates || {}, tax, { today: today, switch_on: sec('switch_on').v });   // G070: fail closed without a MET switch_on
    // WEB-19: plain words first, the code small after it; never a bare code
    var warn = a.warnings.length ? '<ul class="planwarn pad">' + a.warnings.map(function (w) { var t = planWarning(w); return '<li class="bad">' + esc(t) + (t !== w ? ' <small>(' + esc(w) + ')</small>' : '') + '</li>'; }).join('') + '</ul>' : '';
    var labels = { EMERGENCY_SWEEP_FD: ['Emergency fund - sweep FD', 'sweep_fd'], EMERGENCY_LIQUID_FUND: ['Emergency fund - liquid fund', 'liquid_fund'], SHORT_TERM_ARBITRAGE: ['Short-term need - arbitrage fund', 'arbitrage_fund'],
      SHORT_TERM_FD: ['Short-term need - FD', 'short_term_need'], PPF: ['PPF', 'ppf'], NPS_TIER1: ['NPS Tier I', 'nps'], EQUITY_INDEX_SIP: ['Equity - index fund core', 'index_fund_core'], EQUITY_FLEXI_SIP: ['Equity - flexi-cap', 'flexi_cap'],
      EQUITY_SATELLITE_STOCK_MODEL: ['Equity - stock model satellite', 'satellite'], EQUITY_SATELLITE_FACTOR_INDEX: ['Equity - factor index funds (stock model is model only)', 'switch_on_rule'],
      EQUITY_UNASSIGNED: ['Equity - split not set', 'waterfall'] };
    el('planOut').innerHTML = warn + table([['Step', 'waterfall', 'num'], ['Bucket', 'waterfall'], ['Amount', 'idle_cash', 'num'], ['Post-tax %', 'post_tax_yield', 'num'], ['Why / arithmetic', 'waterfall']],
      a.buckets.map(function (b, i) {
        var lb = labels[b.bucket] || [b.bucket, 'waterfall'];
        return '<tr>' + td(String(i + 1), 'waterfall', 'num') + td('<span' + tm(lb[1]) + '>' + esc(lb[0]) + '</span>', 'waterfall') + td(inr(b.amount), 'idle_cash', 'num') + td(isNum(b.postTaxPct) ? pc(b.postTaxPct) : '-', 'post_tax_yield', 'num') +
          td(esc(b.why) + (b.math ? '<br><small>' + esc(b.math) + '</small>' : '') + (b.taxNote ? '<br><small>' + esc(b.taxNote) + '</small>' : '') + (/ARBITRAGE/.test(b.bucket) ? '<br><small>Expected, from factsheet; never guaranteed.</small>' : '') +
            // D13 (reworded 9 Dec 2026): Jay decides the amount; the staged plan is a suggestion, the backtest a quality score - never a lock.
            (b.staged ? '<br><small' + tm('staged_plan') + '>Suggestion only (staged plan): start with ' + esc(b.staged.first_pct) + '% = ' + inr(b.staged.first_amount) + ' in the stock model and keep ' + inr(b.staged.rest_amount) +
              ' in a Nifty 50 index fund; add ' + esc(b.staged.first_pct) + '% a quarter while live results stay inside the backtest range. The backtest verdict and audit on the Performance page are a quality score you read, not a lock: you decide the amount.</small>' : ''), 'waterfall', 'wrap') + '</tr>';
      }).concat(['<tr class="total">' + td('', null) + td('<b>Total placed</b>', 'idle_cash') + td('<b>' + inr(a.total_allocated) + '</b>', 'idle_cash', 'num') + td('', null) + td('Left over: ' + inr(a.remaining), 'idle_cash') + '</tr>']));
    var rates = p.rates || {};
    el('ratesOut').innerHTML = table([['Product', 'rate_source'], ['Rate', 'rate_source', 'num'], ['Source', 'rate_source'], ['As of', 'rate_source'], ['Status', 'ppf_rate_expiry']], ['FD', 'LIQUID', 'ARBITRAGE', 'PPF'].map(function (k) {
      var r = rates[k], ok = W.rateOf(r) !== null, st = k === 'PPF' ? W.ppfRateStatus(r, today) : { status: ok ? 'SOURCED' : 'MISSING' };
      return '<tr>' + td(esc(k), 'rate_source') + td(r && isNum(r.value) ? pc(r.value) : 'missing', 'rate_source', 'num') + td(esc(r && r.source || 'missing'), 'rate_source', 'wrap') + td(esc(r && r.asof || 'missing'), 'rate_source') +
        td('<span class="pill ' + (st.status === 'CURRENT' || st.status === 'SOURCED' ? 'good' : 'badpill') + '">' + esc(st.status) + (st.valid_until ? ' to ' + esc(st.valid_until) : '') + '</span>', 'ppf_rate_expiry') + '</tr>';
    }));
    el('taxOut').innerHTML = taxInputsHtml(T, p);
    renderIdleCash(T, p, today);
  }
  function plannerTax(T, p) {
    var pt = p.tax || {}, t = T.tax || {};
    return { slabRatePct: pt.slabRatePct, cessPct: t.cessPct, stcgRatePct: t.stcgRatePct, ltcgRatePct: t.ltcgRatePct, longTermMonths: t.longTermMonths,
      ltcgExemptionRemaining: pt.ltcgExemptionRemaining, ltcgExemptionYearly: t.ltcgExemption, ppfAnnualCap: pt.ppfAnnualCap, tc: T.tc || null, surchargePct: isNum(pt.surchargePct) ? pt.surchargePct : null,   // AS-59
      source: T.tc && pt.source ? T.tc.source_file + ' + your profile' : null, asof: T.tc && pt.asof ? T.tc.reviewed_on : null };
  }
  function bookedText(o, keys) {
    var got = o && typeof o === 'object' ? keys.filter(function (k) { return isNum(o[k]); }) : [];
    return got.length ? got.map(function (k) { return k.toUpperCase() + ' ' + inr(o[k]); }).join('<br>') : 'not entered (none assumed)';
  }
  function taxInputsHtml(T, p) {
    var t = T.tax || {}, pt = (p && p.tax) || {}, warn = [];
    ['stcgRatePct', 'ltcgRatePct', 'cessPct'].forEach(function (k) { if (isNum(pt[k]) && isNum(t[k]) && pt[k] !== t[k]) warn.push('Your profile says ' + k + ' = ' + pt[k] + ' but the engine constants say ' + t[k] + ': the engine file wins.'); });
    return table([['Input', 'post_tax_yield'], ['Value', 'post_tax_yield', 'num'], ['From', 'rate_source']], [
      '<tr>' + td('<span' + tm('slab_rate') + '>Your slab rate</span>', 'slab_rate') + td(isNum(pt.slabRatePct) ? pc(pt.slabRatePct) : 'not set', 'slab_rate', 'num') + td('your profile', 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('cess') + '>Cess</span>', 'cess') + td(isNum(t.cessPct) ? pc(t.cessPct) : 'not available', 'cess', 'num') + td('engine constants ' + badge(T.o), 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('stcg') + '>STCG rate</span>', 'stcg') + td(isNum(t.stcgRatePct) ? pc(t.stcgRatePct) : 'not available', 'stcg', 'num') + td('engine constants ' + badge(T.o), 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('ltcg') + '>LTCG rate</span>', 'ltcg') + td(isNum(t.ltcgRatePct) ? pc(t.ltcgRatePct) : 'not available', 'ltcg', 'num') + td('engine constants ' + badge(T.o), 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('ltcg_exemption') + '>LTCG exemption left this FY</span>', 'ltcg_exemption') + td(isNum(pt.ltcgExemptionRemaining) ? inr(pt.ltcgExemptionRemaining) : 'not set (none assumed)', 'ltcg_exemption', 'num') + td('your profile', 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('ppf') + '>PPF yearly cap</span>', 'ppf') + td(isNum(pt.ppfAnnualCap) ? inr(pt.ppfAnnualCap) : 'not set', 'ppf', 'num') + td('your profile', 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('surcharge') + '>Surcharge</span>', 'surcharge') + td(isNum(pt.surchargePct) ? pc(pt.surchargePct) : 'not set (taken as 0)', 'surcharge', 'num') + td('your profile', 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('realised_this_fy') + '>Booked this FY</span>', 'realised_this_fy') + td(bookedText(pt.realised_this_fy, ['stcg', 'stcl', 'ltcg', 'ltcl']), 'realised_this_fy', 'num wrap') + td('your profile', 'rate_source') + '</tr>',
      '<tr>' + td('<span' + tm('loss_setoff_order') + '>Losses carried forward</span>', 'loss_setoff_order') + td(bookedText(pt.carried_forward, ['stcl', 'ltcl']), 'loss_setoff_order', 'num wrap') + td('your profile', 'rate_source') + '</tr>'
    ]) + (warn.length ? '<p class="bad">' + esc(warn.join(' ')) + '</p>' : '') + '<p class="tiny">The emergency-fund bucket leaves out surcharge; the short-term need, the idle-cash comparison and the harvest figures on My Portfolio use it. Not tax advice; confirm with a CA.</p>';
  }

  /* ---------- RANKINGS ---------- */
  function renderRankings() {
    var wr = watchRows(), m = sec('model').v || {};
    var sectors = {}; wr.rows.forEach(function (r) { if (r.w.sector) sectors[r.w.sector] = 1; });
    var sel = el('rankSector'), cur = sel.value;
    sel.innerHTML = '<option value="">All sectors</option>' + Object.keys(sectors).sort().map(function (s) { return '<option' + (s === cur ? ' selected' : '') + '>' + esc(s) + '</option>'; }).join('');
    var counts = {}; wr.rows.forEach(function (r) { counts[r.w.decision] = (counts[r.w.decision] || 0) + 1; });
    var liqDropped = wr.rows.filter(function (r) { return (r.w.reasons || []).some(function (x) { return x === 'LIQUIDITY_BOTTOM_10PCT' || x === 'BELOW_TRADING_LIMIT'; }); }).length;
    var pctMode = hasPct(wr.rows);
    el('rankKpis').innerHTML = kpi('Stocks listed', 'universe', String(wr.rows.length), 'ranked by the engine: ' + esc(m.ranked_count === undefined ? 'n/a' : m.ranked_count) + (liqDropped ? ' · ' + liqDropped + ' dropped by the liquidity screen' : '') + ' ' + badge(wr.o)) +
      kpi('Buy zone', 'top_20', String(counts.BUY || 0), 'rank 1-' + esc(m.top_n || 20)) +
      kpi('Hold zone', 'hold_rank', String(counts.HOLD || 0), 'rank up to ' + esc(m.hold_rank || 40)) +
      kpi('No rank yet', 'decision_insufficient', String(counts.INSUFFICIENT_DATA || 0), 'missing inputs, never guessed') +
      kpi('Rank method', 'rank_method', esc(m.rank_method || 'zscore'), m.quality_source === 'nse_quality_lists' ? '<span' + tm('quality_lists') + '>quality = NSE quality lists</span>' : m.quality_source === 'own_score' ? '<span' + tm('quality_own') + '>quality = our own score</span>' : 'quality = fundamentals (legacy)');
    var q = el('rankSearch').value.trim().toLowerCase(), fs = el('rankSector').value, fd = el('rankDecision').value;
    var rows = wr.rows.filter(function (r) {
      return (!q || (r.w.symbol + ' ' + (r.w.name || '')).toLowerCase().indexOf(q) >= 0) && (!fs || r.w.sector === fs) && (!fd || r.w.decision === fd);
    });
    var k = S.rankSort.key, dir = S.rankSort.dir;
    function val(r) {
      var c = r.w.components || {}, p = c.price || {};
      return { rank: r.w.rank, prev_rank: r.w.prev_rank, symbol: r.w.symbol, sector: r.w.sector || '', decision: r.w.decision, score: r.w.score, quality: c.quality_z, momentum: c.momentum_z,
        qscore: c.quality_score, qpct: c.quality_pct, mpct: c.momentum_pct, close: p.close, vol: p.vol_12m }[k];
    }
    rows.sort(function (a, b) {
      var x = val(a), y = val(b);
      if ((x === null || x === undefined) && (y === null || y === undefined)) return 0;
      if (x === null || x === undefined) return 1; if (y === null || y === undefined) return -1;
      return (typeof x === 'number' ? x - y : String(x).localeCompare(String(y))) * dir;
    });
    // G400: a phone needs seconds to draw 2,600 rows; the search and the choices above look through all of them
    var all = rows.length;
    if (!S.rankAll) rows = rows.slice(0, 200);
    function th(label, key, term, cls) {
      var s = S.rankSort.key === key ? (S.rankSort.dir === 1 ? 'ascending' : 'descending') : 'none';
      return '<th scope="col"' + tm(term) + ' aria-sort="' + s + '"' + (cls ? ' class="' + cls + '"' : '') + '><button type="button" class="sortbtn" data-sort="' + key + '">' + label + '</button></th>';
    }
    el('rankTable').innerHTML = rows.length ? '<div class="tablewrap"><table class="wide"><thead><tr>' + th('Rank', 'rank', 'rank', 'num') + th('Prev', 'prev_rank', 'prev_rank', 'num') + th('Stock', 'symbol', 'search_symbol') +
      th('Sector', 'sector', 'sector') + th('Zone', 'decision', 'decision') + th('Score', 'score', 'score', 'num') +
      (pctMode ? th(ownQuality() ? 'Quality score' : 'Quality lists', 'qscore', ownQuality() ? 'quality_own' : 'quality_score', 'num') + th('Quality pct', 'qpct', 'quality_pct', 'num') + th('Momentum pct', 'mpct', 'momentum_pct', 'num')
        : th('Quality z', 'quality', 'quality_z', 'num') + th('Momentum z', 'momentum', 'momentum_z', 'num')) +
      th('Close', 'close', 'close_price', 'num') + th('Vol 12m', 'vol', 'vol_12m', 'num') + '<th scope="col"' + tm('missing_inputs') + '>Missing / reasons / flags</th></tr></thead><tbody>' +
      rows.map(function (r) {
        var w = r.w, c = w.components || {}, p = c.price || {};
        return '<tr>' + td(esc(w.rank === null ? '-' : w.rank), 'rank', 'num') + td(esc(w.prev_rank === null || w.prev_rank === undefined ? '-' : w.prev_rank), 'prev_rank', 'num') +
          td('<a class="sym" href="#/stock/' + encodeURIComponent(w.symbol) + '">' + esc(w.symbol) + '</a><br><small>' + esc(w.name || '') + '</small>', 'search_symbol') +
          td(esc(w.sector || 'n/a') + (w.industry ? '<br><small>' + esc(w.industry) + '</small>' : ''), 'sector') +
          td('<span class="pill dec-' + esc(String(w.decision).toLowerCase()) + '"' + tm(DECISION_TERM[w.decision] || 'decision') + '>' + esc(W.zoneWord(w.decision)) + '</span>', 'decision') +
          td(isNum(w.score) ? nf(w.score) : '-', 'score', 'num') +
          (pctMode ? td(qualityCell(c), ownQuality() ? 'quality_own' : 'quality_score', 'num') + td(f2(c.quality_pct), 'quality_pct', 'num') + td(f2(c.momentum_pct), 'momentum_pct', 'num')
            : td(isNum(c.quality_z) ? nf(c.quality_z, 3) : '-', 'quality_z', 'num') + td(isNum(c.momentum_z) ? nf(c.momentum_z, 3) : '-', 'momentum_z', 'num')) +
          td(isNum(p.close) ? nf(p.close) : '-', 'close_price', 'num') + td(isNum(p.vol_12m) ? pc(p.vol_12m * 100, 1) : '-', 'vol_12m', 'num') +
          td(esc((w.missing || []).concat(w.reasons || [], w.flags || []).join(', ')), 'missing_inputs', 'wrap') + '</tr>';
      }).join('') + '</tbody></table></div>' + (all > rows.length ? '<p class="btnrow pad"><button type="button" class="btn ghost" id="rankAll">Show all ' + nf(all, 0) + ' stocks</button> <small>The first ' + rows.length + ' are shown.</small></p>' : '') +
      codeLegend(rows.map(function (r) { return r.w; })) : empty('No stocks match.');
  }

  /* ---------- STOCK DETAIL ---------- */
  function renderStock() {
    renderStockPlain();
    if (!S.stock) { el('stockSub').textContent = ''; el('stockBody').innerHTML = ''; }
    if (!S.stock) return;
    var r = findRow(S.stock);
    if (!r) { el('stockSub').textContent = S.stock + ' is not in the data.'; el('stockBody').innerHTML = empty('No data for this symbol. Add it to the engine universe to get a rank and prices.') + outsideStockHtml(S.stock); return; }
    var w = r.w, c = w.components || {}, p = c.price || {}, ti = w.triage_inputs || {};
    el('stockSub').innerHTML = esc(w.name || w.symbol) + (w.sector ? ' · ' + esc(w.sector) + (w.industry ? ' / ' + esc(w.industry) : '') : '') + ' ' + badge(r.o);
    var hist = findHistory(w.symbol);
    var acts = (sec('actions').v || []).filter(function (a) { return a.symbol === w.symbol; });
    var views = (sec('newspaper_views').v || []).filter(function (v) { return v.symbol === w.symbol; });
    var flags = (sec('red_flags').v || []).filter(function (f) { return f.symbol === w.symbol; });
    el('stockBody').innerHTML =
      '<div class="kpis">' + kpi('Rank', 'rank', esc(w.rank === null ? '-' : w.rank), 'previous ' + esc(w.prev_rank === undefined || w.prev_rank === null ? 'n/a' : w.prev_rank)) +
      kpi('Zone', 'decision', '<span' + tm(DECISION_TERM[w.decision] || 'decision') + '>' + esc(W.zoneWord(w.decision)) + '</span>', (w.reasons || []).length ? codeChips(w.reasons) : '-') +
      kpi('Score', 'score', isNum(w.score) ? nf(w.score) : '-', isNum(c.quality_pct) || isNum(c.momentum_pct)
        ? '<span' + tm('quality_pct') + '>quality pct ' + f2(c.quality_pct) + '</span> · <span' + tm('momentum_pct') + '>momentum pct ' + f2(c.momentum_pct) + '</span>'
        : 'quality z ' + (isNum(c.quality_z) ? nf(c.quality_z, 3) : '-') + ' · momentum z ' + (isNum(c.momentum_z) ? nf(c.momentum_z, 3) : '-')) +
      kpi('Close', 'close_price', isNum(p.close) ? nf(p.close) : 'n/a', 'as of ' + esc(w.asof || 'n/a') + ' · ' + esc(w.source || '')) + '</div>' +
      '<div class="twocol"><div class="card"><div class="section-title"><h2><span' + tm('price_chart') + '>Price, about one year</span></h2>' + badge(hist.o) + '</div>' +
        // DH-2 (G146): daily / monthly switch and NSE's own quote page (Jay opens it; the site never fetches it)
        '<p class="btnrow chartswitch"><span' + tm('monthly_view') + '>View:</span> <button type="button" class="btn ghost" data-chartview="daily" aria-pressed="' + (S.chartView !== 'monthly') + '">Daily</button> ' +
        '<button type="button" class="btn ghost" data-chartview="monthly" aria-pressed="' + (S.chartView === 'monthly') + '">Monthly</button>' +
        (W.nseQuoteUrl(w.symbol) ? ' <small><a href="' + esc(W.nseQuoteUrl(w.symbol)) + '" rel="noopener noreferrer" target="_blank"' + tm('nse_quote_link') + '>NSE quote page</a></small>' : '') + '</p>' +
        (S.chartView === 'monthly' ? monthlyChartHtml(w.symbol, hist.h) : chartHtml(hist.h, w.symbol, p.ema200)) + '</div>' +
      '<div class="card"><div class="section-title"><h2><span' + tm('momentum_z') + '>Model parts</span></h2></div>' + table([['Item', 'score'], ['Value', 'score', 'num']], qualityParts(w, c).concat([
        ['Peer group', 'peer_group', esc(c.peer_group || 'n/a')]], isNum(c.quality_coverage) ? [['Quality coverage', 'quality_coverage', pc(c.quality_coverage * 100, 0)]] : [], [
        ['6-month momentum', 'mom_6m', isNum(p.mom_6m) ? nf(p.mom_6m, 4) : 'n/a'], ['12-month momentum', 'mom_12m', isNum(p.mom_12m) ? nf(p.mom_12m, 4) : 'n/a'],
        ['12-month volatility', 'vol_12m', isNum(p.vol_12m) ? pc(p.vol_12m * 100, 1) : 'n/a'], ['200-day EMA', 'ema_200', isNum(p.ema200) ? nf(p.ema200) : 'n/a'],
        ['Above own 200-EMA', 'above_ema200', p.above_ema200 === undefined || p.above_ema200 === null ? 'n/a' : p.above_ema200 ? 'yes' : 'no'],
        ['Missing inputs', 'missing_inputs', esc((w.missing || []).join(', ') || 'none')], ['Reasons', 'decision', codeChips(w.reasons)], ['Flags', 'flags', codeChips(w.flags)]
      ]).map(function (x) { return '<tr>' + td('<span' + tm(x[1]) + '>' + x[0] + '</span>', x[1]) + td(x[2], x[1], 'num wrap') + '</tr>'; })) + '</div></div>' +
      '<div class="twocol"><div class="card"><div class="section-title"><h2><span' + tm('triage_inputs') + '>Triage inputs</span></h2></div>' + table([['Input', 'triage_inputs'], ['Value', 'triage_inputs', 'num']], [
        '<tr>' + td('<span' + tm('rank') + '>Rank</span>', 'rank') + td(esc(ti.rank === null || ti.rank === undefined ? 'none' : ti.rank), 'rank', 'num') + '</tr>',
        '<tr>' + td('<span' + tm('below_200dma') + '>Below 200-day average</span>', 'below_200dma') + td(ti.below_200dma === null || ti.below_200dma === undefined ? 'n/a' : ti.below_200dma ? 'yes' : 'no', 'below_200dma', 'num') + '</tr>',
        '<tr>' + td('<span' + tm('return_12m') + '>12-month return</span>', 'return_12m') + td(pc(ti.return_12m_pct), 'return_12m', 'num') + '</tr>',
        '<tr>' + td('<span' + tm('red_flag') + '>Red flags</span>', 'red_flag') + td(esc((ti.red_flags || []).join(', ') || 'none'), 'red_flag', 'num') + '</tr>']) + '</div>' +
      '<div class="card"><div class="section-title"><h2><span' + tm('action_card') + '>Actions, views and red flags</span></h2></div>' +
        (acts.length ? '<div class="cards">' + acts.map(function (a) { return actionCard(a, noNewBuys(), sec('actions').o); }).join('') + '</div>' : '<p class="hint">No action on this stock today.</p>') +
        (views.length ? '<h3 class="grouphead"><span' + tm('stock_call') + '>Newspaper views</span></h3><ul class="evidence">' + views.map(function (v) { return '<li><b' + tm(PAPER_TERM[v.paper] || 'papers_read') + '>' + esc(v.paper) + pageLabelHtml(v) + '</b> ' + (v.kind === 'STOCK_CALL' ? callHtml(v) : esc(v.kind)) + ' - ' + esc(v.summary) + (v.price_status === 'UNVERIFIED' ? ' (prices' + unverifiedHtml(v) + ')' : '') + ' <small>' + esc(v.expert || '') + '</small></li>'; }).join('') + '</ul>' : '') +
        (flags.length ? flagsHtml(flags, null) : '') + '</div></div>' + algoStockHtml(w.symbol) + stockNewsHtml(w.symbol);
  }
  // AS-70: a stock outside the list has no rank, but its red flags, series, algo signals and news are in the file: shown, never hidden.
  function outsideStockHtml(sym) {
    if (!sym || /^\d+$/.test(sym)) return '';                  // nothing picked, or a fund code
    var fl = (sec('red_flags').v || []).filter(function (f) { return f.symbol === sym; }), a = sec('algo').v || {};
    var sig = (a.signals || []).concat(a.open_signals || []).some(function (s) { return s.symbol === sym; });
    return (fl.length ? '<div class="card">' + flagsHtml(fl, null) + '</div>' : '') +
      W.surveillancePositionAlerts(sym, sec('surveillance_series').v).map(function (x) { return '<p class="warntxt"><span' + tm('code_surveillance_series') + '>' + esc(x.rule) + '</span> ' + esc(x.text) + '</p>'; }).join('') +
      (sig ? algoStockHtml(sym) : '<p class="hint">No algo signal on ' + esc(sym) + ' in the data. For a stock outside the list this does not mean all clear.</p>') + stockNewsHtml(sym);
  }
  // Quality-lists rows for the Stock detail "Model parts" table (empty for a legacy or unscored row).
  function qualityParts(w, c) {
    var q = qualityLists(c), out = [];
    if (q) {
      out.push(['Quality score', 'quality_score', (isNum(c.quality_score) ? nf(c.quality_score, 2) : 'n/a') + ' (' + esc(q.text) + ')']);
      out.push(['Quality lists', 'quality_lists', esc((c.quality_members || []).join(', ') || 'none') + '<br><small>could be in: ' + esc(c.quality_applicable.join(', ')) + (c.quality_asof ? '; lists as of ' + esc(c.quality_asof) : '') + '</small>']);
    }
    if (c.quality_parts) W.qualityFacts(c).forEach(function (x) { out.push([x[0], 'quality_own', esc(x[1]) + (x[2] ? '<br><small>' + esc(x[2]) + '</small>' : '')]); });
    if (isNum(c.quality_pct) || isNum(c.momentum_pct)) {
      out.push(['Quality percentile', 'quality_pct', f2(c.quality_pct)]);
      out.push(['Momentum percentile', 'momentum_pct', f2(c.momentum_pct)]);
    }
    if (c.rank_method) out.push(['Rank method', 'rank_method', esc(c.rank_method)]);
    return out;
  }
  function chartHtml(h, sym, ema) {
    if (!h || !h.closes || !h.closes[sym]) return empty(histMissingText(sym));
    var c = h.closes[sym], d = h.dates, Wd = 600, Ht = 220, P = 30;
    var vals = c.filter(isNum);
    if (!vals.length) return empty('No close for ' + sym + ' in the price history.');
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    if (isNum(ema)) { lo = Math.min(lo, ema); hi = Math.max(hi, ema); }
    function x(i) { return P + i * (Wd - 2 * P) / Math.max(1, c.length - 1); }
    function y(v) { return Ht - P - (v - lo) / Math.max(1e-9, hi - lo) * (Ht - 2 * P); }
    // 09-6: a day without a close breaks the line (never drawn as a fall to zero)
    var first = c.findIndex(isNum), gaps = c.slice(first).filter(function (v) { return !isNum(v); }).length;
    var path = c.map(function (v, i) { return isNum(v) ? (i && isNum(c[i - 1]) ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1) : ''; }).filter(Boolean).join(' ');
    return '<svg class="chart" viewBox="0 0 ' + Wd + ' ' + Ht + '" role="img" aria-label="Closing prices of ' + esc(sym) + ' from ' + esc(d[0]) + ' to ' + esc(d[d.length - 1]) + ', low ' + nf(lo) + ', high ' + nf(hi) + '">' +
      '<line x1="' + P + '" y1="' + (Ht - P) + '" x2="' + (Wd - P) + '" y2="' + (Ht - P) + '" class="axis"/>' +
      (isNum(ema) ? '<line x1="' + P + '" y1="' + y(ema).toFixed(1) + '" x2="' + (Wd - P) + '" y2="' + y(ema).toFixed(1) + '" class="emaline"/><text x="' + (Wd - P) + '" y="' + (y(ema) - 4).toFixed(1) + '" class="lbl" text-anchor="end">200-EMA ' + nf(ema) + '</text>' : '') +
      '<path d="' + path + '" class="line"/>' +
      '<text x="' + P + '" y="' + (Ht - 8) + '" class="lbl">' + esc(d[0]) + '</text><text x="' + (Wd - P) + '" y="' + (Ht - 8) + '" class="lbl" text-anchor="end">' + esc(d[d.length - 1]) + '</text>' +
      '<text x="' + P + '" y="16" class="lbl">high ' + nf(hi) + ' · low ' + nf(lo) + '</text></svg>' +
      (gaps ? '<p class="tiny">' + gaps + ' day(s) without a close: the line is broken there.</p>' : '');
  }

  /* ---------- EXPERTS & MARKET ---------- */
  // newspaper_views[].call is the contract enum; call_text keeps the paper's own word when it differs
  // (ADD -> ACCUMULATE, BOOK_PROFIT -> REDUCE, AVOID / OTHER -> no call). Show both, never hide either.
  // A price (entry / target / stop) of a call read by Gemini before its prices are proven (price_status UNVERIFIED).
  function unverifiedHtml(c) { return c && c.price_status === 'UNVERIFIED' ? ' <small class="warntxt"' + tm('price_unverified') + '>unverified</small>' : ''; }
  // audit 1 (P9-12): a futures or options idea is no call on the share; the word stands behind its call
  function futuresText(c) { return c && c.call_type === 'derivatives' ? ' (futures or options)' : ''; }
  function callHtml(v) {
    if (v.call && v.call_text && v.call_text !== v.call) return esc(v.call) + futuresText(v) + '<br><small' + tm('call_as_written') + '>paper: ' + esc(v.call_text) + '</small>';
    if (v.call) return esc(v.call) + futuresText(v);
    if (v.call_text) return '<span' + tm('call_as_written') + '>' + esc(v.call_text) + ' (as written)</span>';
    return '-';
  }
  function sectorItemCount() { return (sec('newspaper_views').v || []).filter(function (v) { return v.kind === 'SECTOR_VIEW'; }).length; }
  // Who the item is about: the NSE symbol (a link) when the reader matched one, else the company name as printed (WEB-11).
  function whoHtml(v) {
    if (v.symbol) return '<a class="sym" href="#/stock/' + encodeURIComponent(v.symbol) + '">' + esc(v.symbol) + '</a>' + (v.company_text ? ' <small>' + esc(v.company_text) + '</small>' : '');
    return v.company_text ? '<b>' + esc(v.company_text) + '</b> <small' + tm('unresolved') + '>not matched to an NSE symbol</small>' : '';
  }
  function viewItemHtml(v) {
    var who = whoHtml(v), by = [v.expert, v.firm].filter(Boolean).join(', ');
    return '<li><b' + tm(PAPER_TERM[v.paper] || 'papers_read') + '>' + esc(v.paper) + pageLabelHtml(v) + '</b> ' + (who ? who + ' - ' : '') + esc(v.summary) + (by ? ' <small>' + esc(by) + (v.horizon ? ' · ' + esc(v.horizon) : '') + '</small>' : '') + '</li>';
  }
  // One collapsible group per kind of item, so 300+ items are not one flat list under the wrong heading (WEB-11).
  var VIEW_GROUPS = [['COMPANY_NEWS', 'Company news', 'company_news'], ['SECTOR_VIEW', 'Sector items', 'sector_view'], ['MARKET_VIEW', 'Market views', 'market_outlook'], ['MACRO', 'Macro figures', 'macro_item']];
  function viewGroupsHtml(items) {
    var known = {}, out = VIEW_GROUPS.map(function (g) {
      known[g[0]] = 1;
      var list = items.filter(function (v) { return v.kind === g[0]; });
      if (!list.length) return '';
      // company news about an NSE-listed stock first
      if (g[0] === 'COMPANY_NEWS') list = list.filter(function (v) { return v.symbol; }).concat(list.filter(function (v) { return !v.symbol; }));
      var withSym = list.filter(function (v) { return v.symbol; }).length;
      return '<details class="viewgroup"><summary><span' + tm(g[2]) + '>' + esc(g[1]) + '</span> <small>' + list.length + (g[0] === 'COMPANY_NEWS' ? ' · ' + withSym + ' matched to an NSE symbol' : '') + '</small></summary><ul class="evidence">' + list.map(viewItemHtml).join('') + '</ul></details>';
    });
    var rest = items.filter(function (v) { return !known[v.kind]; });
    if (rest.length) out.push('<details class="viewgroup"><summary>Other items <small>' + rest.length + '</small></summary><ul class="evidence">' + rest.map(function (v) { return viewItemHtml(v).replace('</b> ', '</b> <span class="pill">' + esc(v.kind) + '</span> '); }).join('') + '</ul></details>');
    return out.join('');
  }
  function renderExperts() {
    var mo = sec('market_outlook'), np = sec('newspapers'), nv = sec('newspaper_views'), sv = sec('sector_views'), sc = sec('scorecard'), sr = sec('scorecard_rules');
    setBadge('exOutlookBadge', mo.o); el('exOutlook').innerHTML = mo.v ? outlookHtml(mo.v) : notAvailable(mo, 'Market outlook');
    renderMarketContext();
    setBadge('exPapersBadge', np.o); el('exPapers').innerHTML = papersHtml(np.v, np);
    setBadge('callsBadge', nv.o);
    var calls = (nv.v || []).filter(function (v) { return v.kind === 'STOCK_CALL'; });
    el('calls').innerHTML = !nv.v ? notAvailable(nv, 'Newspaper views') : !calls.length ? empty('No stock calls in today\'s papers.') :
      table([['Paper', 'papers_read'], ['Company', 'stock_call'], ['Call', 'call_action'], ['Entry', 'entry_price', 'num'], ['Target', 'target_price', 'num'], ['Stop', 'call_stop', 'num'], ['Horizon', 'horizon'], ['Expert / firm', 'scorecard'], ['Summary (own words)', 'own_words'], ['Tracked from', 'tracked_from']],
        calls.map(function (v) {
          return '<tr>' + td('<span' + tm(PAPER_TERM[v.paper] || 'papers_read') + '>' + esc(v.paper) + '</span>' + pageLabelHtml(v), 'papers_read') +
            td(v.resolved && v.symbol ? '<a class="sym" href="#/stock/' + encodeURIComponent(v.symbol) + '">' + esc(v.symbol) + '</a>' : '<span class="pill badpill"' + tm('unresolved') + '>UNRESOLVED</span><br><small>' + esc(v.company_text) + '</small>', 'stock_call') +
            td(callHtml(v), 'call_action') + td(isNum(v.entry) ? nf(v.entry) + unverifiedHtml(v) : '-', 'entry_price', 'num') + td(isNum(v.target) ? nf(v.target) + unverifiedHtml(v) : '-', 'target_price', 'num') + td(isNum(v.stop_loss) ? nf(v.stop_loss) + unverifiedHtml(v) : '-', 'call_stop', 'num') +
            td(esc(v.horizon || '-'), 'horizon') + td(esc(v.expert || '-') + (v.firm ? '<br><small>' + esc(v.firm) + '</small>' : ''), 'scorecard') + td(esc(v.summary), 'own_words', 'wrap') + td(esc(v.tracked_from || 'not tracked'), 'tracked_from') + '</tr>';
        }), 'wide');
    setBadge('exSectorBadge', sv.o); el('exSectors').innerHTML = sectorHtml(sv.v, sv, sectorItemCount());
    setBadge('macroBadge', nv.o);
    var other = (nv.v || []).filter(function (v) { return v.kind !== 'STOCK_CALL'; });
    el('macro').innerHTML = !nv.v ? notAvailable(nv, 'Newspaper items') : !other.length ? empty('No other items in today\'s papers.') :
      '<p class="hint">' + other.length + ' items other than stock calls, grouped by kind. Press a heading to open it.</p>' + viewGroupsHtml(other);
    // Daily headline feeds (engine/news/feeds.py, 9 Dec 2026): news[] rows of kind 'headline'; title as published,
    // source, IST time, link. A headline red flag is SUSPECTED only (check before deciding, no new buys).
    var nw = sec('news'), feedSt = ((sec('pipeline_status').v || {}).sources || {}).news_feeds;
    var heads = (nw.v || []).filter(function (n) { return n.kind === 'headline'; });
    // Default: only headlines the engine matched to one NSE symbol (57 of 443 on 9 Dec 2026); the rest on request (WEB-11).
    var withSym = heads.filter(function (n) { return n.symbol; }), all = el('headlineFilter').value === 'all';
    var shownHeads = all ? heads : withSym;
    setBadge('headlinesBadge', nw.o);
    el('headlineCount').textContent = heads.length ? 'Showing ' + shownHeads.length + ' of ' + heads.length + ' headlines (' + withSym.length + ' name one NSE stock).' : '';
    el('headlines').innerHTML = (feedSt && (feedSt.status !== 'ok' || feedSt.error) ? '<p class="' + (feedSt.status !== 'ok' ? 'empty' : 'hint warntxt') + '">Headline feeds: ' + esc(feedSt.error || feedSt.status) + '</p>' : '') +
      (!nw.v ? notAvailable(nw, 'Headlines') : !heads.length ? empty('No headlines in the data.') : !shownHeads.length ? empty('No headline names a single NSE stock today. Choose "All headlines" to see the other ' + heads.length + '.') :
        '<ul class="evidence">' + shownHeads.map(function (h) {
          var t = /^https:\/\//.test(h.link || '') ? '<a href="' + esc(h.link) + '" rel="noopener noreferrer" target="_blank">' + esc(h.title) + '</a>' : esc(h.title);
          return '<li><b>' + esc((h.also_reported_by || [h.source]).join(', ')) + '</b> ' + esc(String(h.published_ist || '').slice(11, 16)) + ' IST ' + t +
            (h.symbol ? ' <a class="sym" href="#/stock/' + encodeURIComponent(h.symbol) + '">' + esc(h.symbol) + '</a>' : '') +
            (h.redflag_level ? ' <span class="pill badpill">SUSPECTED red flag - check before deciding</span>' : '') + '</li>';
        }).join('') + '</ul>');
    // Expert calls and themes of the last editions next to the engine's own view (latest.json experts_themes; evidence only).
    var ET = sec('experts_themes'), et = ET.v;
    setBadge('exEngineBadge', ET.o); setBadge('exThemesBadge', ET.o);
    el('exEngine').innerHTML = !et ? notAvailable(ET, 'Expert calls next to the engine') : !(et.experts || []).length ? empty('No expert stock call in the last editions' + (et.status === 'MISSING' ? ' (news MISSING for the ' + (et.edition || '') + ' edition).' : '.')) :
      table([['Paper', 'papers_read'], ['Stock', 'stock_call'], ['Call', 'call_action'], ['Expert / firm', 'scorecard'], ['Quant rank', 'rank', 'num'], ['Quant label', 'decision'], ['Quality / momentum pct', 'quality_pct', 'num'], ['Algo signals', 'algo_page'], ['Record', 'scorecard']],
        et.experts.map(function (e) {
          var g = e.engine || {}, rec = e.scorecard;
          return '<tr>' + td('<span' + tm(PAPER_TERM[e.paper] || 'papers_read') + '>' + esc(e.paper) + '</span>' + pageLabelHtml(e) + '<br><small>' + esc(e.date) + '</small>', 'papers_read') +
            td(e.symbol ? '<a class="sym" href="#/stock/' + encodeURIComponent(e.symbol) + '">' + esc(e.symbol) + '</a>' : '<span class="pill badpill"' + tm('unresolved') + '>UNRESOLVED</span><br><small>' + esc(e.company_text || '') + '</small>', 'stock_call') +
            td(esc(e.call || e.action || '-') + (isNum(e.target) ? '<br><small>target ' + f2(e.target) + '</small>' + unverifiedHtml(e) : ''), 'call_action') + td(esc(e.expert || '-') + (e.firm ? '<br><small>' + esc(e.firm) + '</small>' : ''), 'scorecard') +
            td(esc(g.rank === null || g.rank === undefined ? '-' : g.rank), 'rank', 'num') + td(esc(g.decision || 'not in the data'), 'decision') + td(f2(g.quality_pct) + ' / ' + f2(g.momentum_pct), 'quality_pct', 'num') +
            td(esc((g.algo || []).join('; ') || '-'), 'algo_page', 'wrap') + td(rec ? esc(rec.calls_resolved) + ' resolved, ' + (isNum(rec.hit_rate_shrunk_pct) ? 'shrunk hit rate ' + pc(rec.hit_rate_shrunk_pct, 0) : 'hit rate not shown yet' + (rec.hit_rate_note ? ' (' + esc(rec.hit_rate_note) + ')' : ' (too few resolved calls, SW-1)')) + (rec.eligible_for_weight ? ', has rank weight' : ', no rank weight yet') : 'no record yet', 'scorecard') + '</tr>';
        }), 'wide') + '<p class="hint">Evidence only (D18): a call moves a rank only through the scorecard, and never makes a buy by itself.' + (et.experts_total > et.experts.length ? ' Showing ' + et.experts.length + ' of ' + et.experts_total + '.' : '') + '</p>';
    el('exThemes').innerHTML = !et ? notAvailable(ET, 'Themes') : !(et.themes || []).length ? empty('No theme in the last editions maps to NSE stocks.') :
      table([['Paper', 'papers_read'], ['Theme', 'theme_mention'], ['View', 'stance'], ['Summary (own words)', 'own_words'], ['Related NSE stocks (best ranked first)', 'theme_mention']],
        et.themes.map(function (th) {
          return '<tr>' + td('<span' + tm(PAPER_TERM[th.paper] || 'papers_read') + '>' + esc(th.paper) + '</span>' + pageLabelHtml(th) + '<br><small>' + esc(th.date) + '</small>', 'papers_read') +
            td(esc(th.label || th.theme), 'theme_mention') + td(esc(th.direction || '-'), 'stance') + td(esc(th.summary || ''), 'own_words', 'wrap') +
            td((th.stocks || []).map(function (x) { return '<a class="sym" href="#/stock/' + encodeURIComponent(x[0]) + '">' + esc(x[0]) + '</a>' + (isNum(x[1]) ? ' <small>#' + esc(x[1]) + '</small>' : ''); }).join(', ') +
              (th.stocks_total > (th.stocks || []).length ? ' <small>(' + esc(th.stocks_total) + ' in all)</small>' : ''), 'theme_mention', 'wrap') + '</tr>';
        }), 'wide') + '<p class="hint">Themes are reasons only (D19): they never create a buy.</p>';
    setBadge('scoreBadge', sc.o);
    el('scorecard').innerHTML = !sc.v ? notAvailable(sc, 'Expert scorecard') : !sc.v.length ? empty('No calls tracked yet.') :
      table([['Expert / firm', 'scorecard'], ['Calls', 'stock_call', 'num'], ['Resolved', 'resolved_calls', 'num'], ['Hit rate raw', 'hit_rate', 'num'], ['Hit rate shrunk', 'shrunk_hit_rate', 'num'], ['Avg excess return', 'excess_return', 'num'], ['Rank weight', 'eligible_weight'], ['Why', 'eligible_weight']],
        sc.v.map(function (s) {
          // a call with no named expert is listed under its firm, never under the internal id (WEB-11)
          var who = s.expert || s.firm || s.source_id || 'not named';
          return '<tr>' + td(esc(who) + (s.expert && s.firm ? '<br><small>' + esc(s.firm) + '</small>' : '') + (s.window ? '<br><small>' + esc(s.window) + '</small>' : ''), 'scorecard') + td(esc(s.calls_total), 'stock_call', 'num') + td(esc(s.calls_resolved), 'resolved_calls', 'num') +
            td(s.hit_rate_raw_pct === null && s.hit_rate_note ? '<small>' + esc(s.hit_rate_note) + '</small>' : pc(s.hit_rate_raw_pct), 'hit_rate', 'num') + td(s.hit_rate_shrunk_pct === null && s.hit_rate_note ? '<small>' + esc(s.hit_rate_note) + '</small>' : pc(s.hit_rate_shrunk_pct), 'shrunk_hit_rate', 'num') + td(pc(s.avg_excess_return_pct), 'excess_return', 'num ' + sgn(s.avg_excess_return_pct)) +
            td(s.eligible_for_weight ? '<span class="pill good">eligible</span>' : '<span class="pill">not yet</span>', 'eligible_weight') + td(esc(s.reason), 'eligible_weight', 'wrap') + '</tr>';
        }), 'wide');
    el('scoreTriRelativeBox').innerHTML = safeCall(function () { return triRelativeHtml(sc.v, sr.v); }, 'TRI-relative returns');   // G266 (G079 7.7)
    var r = sr.v;
    el('scoreRules').innerHTML = r ? '<span' + tm('eligible_weight') + '>Rule (D18):</span> weight only with ' + esc(r.min_resolved_calls) + '+ resolved calls, positive excess return after ' + esc(r.cost_pct) + '% costs, shrunk hit rate (' + esc(r.prior) + ') above 50%; at most +/-' + esc(r.max_rank_move) + ' places, only for ranks ' + esc((r.eligible_rank_band || []).join('-')) + '; calls expire after ' + esc(r.expiry_trading_days) + ' trading days. ' + badge(sr.o) : '';
  }

  // G266 (G079 7.7, D141 (1)): the scorecard's fixed-horizon returns vs the NIFTY 50 TRI (scorecard.py tri_relative:
  // 3 / 6 / 12 months = 63 / 126 / 252 sessions after the entry session, after the cost) - display only, no rank weight.
  // Below the minimum number of calls no number is shown (the engine's note, or 'too few calls'); absent = MISSING.
  function triRelativeHtml(rows, rules) {
    var tr = (rules && rules.tri_relative) || null, list = (rows || []).filter(function (s) { return s && s.tri_relative && typeof s.tri_relative === 'object'; });
    var head = '<h3 class="grouphead"><span' + tm('tri_relative') + '>Returns vs the NIFTY 50 TRI at 3, 6 and 12 months</span></h3>';
    if (!tr && !list.length) return '<div id="scoreTriRelative" class="pad">' + head + '<p>' + pill('MISSING', true) + ' not in this file (the engine writes it from MB-1b on).</p></div>';
    if (tr && String(tr.status || '').toLowerCase() !== 'ok') return '<div id="scoreTriRelative" class="pad">' + head + '<p>' + pill(tr.status || 'MISSING', true) + ' ' + esc(tr.reason || 'no reason given') + '</p></div>';
    var hs = tr && tr.horizons_sessions && typeof tr.horizons_sessions === 'object' ? tr.horizons_sessions : { '3m': 63, '6m': 126, '12m': 252 };
    var keys = Object.keys(hs), min = tr && isNum(tr.min_calls) ? tr.min_calls : null;
    var label = function (k) { var m = /^(\d+)m$/.exec(k); return (m ? m[1] + ' months' : esc(k)) + (isNum(hs[k]) ? ' <small>(' + esc(hs[k]) + ' sessions)</small>' : ''); };
    var cell = function (h) {
      if (!h || typeof h !== 'object') return pill('MISSING', true);
      var n = isNum(h.calls) ? h.calls : null;
      if (min !== null && n === null) return '<small>number of calls missing: no result shown</small>';      // audit #2 D20
      if (min !== null && n < min) return '<small>' + esc(h.note || 'too few calls (' + n + ' of ' + min + ')') + '</small>';
      if (!isNum(h.mean_excess_vs_tri_pct)) return '<small>' + esc(h.note || 'no number in this file') + '</small>';
      return '<b>' + spc(h.mean_excess_vs_tri_pct) + '</b><br><small>' + esc(n === null ? '?' : n) + ' calls</small>';
    };
    var body = list.length ? table([['Expert / firm', 'scorecard']].concat(keys.map(function (k) { return [label(k), 'tri_relative', 'num']; })), list.map(function (s) {
      return '<tr>' + td(esc(s.expert || s.firm || s.source_id || 'not named') + (s.expert && s.firm ? '<br><small>' + esc(s.firm) + '</small>' : ''), 'scorecard') +
        keys.map(function (k) { return td(cell(s.tri_relative[k]), 'tri_relative', 'num'); }).join('') + '</tr>';
    })) : '<p>' + pill('MISSING', true) + ' no source in this file has TRI-relative returns yet.</p>';
    return '<div id="scoreTriRelative" class="pad">' + head + body + '<p class="tiny">Mean excess return per call vs the ' + esc((tr && tr.benchmark) || 'NIFTY 50 TRI') +
      (tr && tr.tri_last_date ? ' (TRI to ' + esc(tr.tri_last_date) + ')' : '') + '; shown only from ' + esc(min === null ? '?' : min) + ' calls at that horizon. ' + esc((tr && tr.basis) || '') + '</p></div>';
  }

  // MG-2 (G114, D82 #12 (b)): latest.json market_context - DISPLAY ONLY: never a buy / sell rule and never a rank input.
  // Each part shows its tool and its own as-of date; a part of another day than the list's signal close says so; a
  // MISSING part says 'not available' with the engine's reason. Nothing is derived here beyond formatting.
  var MC_TERM = { pe: 'index_pe', pb: 'index_pb', div_yield_pct: 'index_div_yield', stock_breadth: 'market_breadth', index_breadth: 'market_breadth' };
  function spc(x) { return isNum(x) ? (x > 0 ? '+' : '') + pc(x) : 'n/a'; }
  function mcAsOf(p) {
    if (!p.asof) return '';
    return p.matches_signal_close === false ? ' <span class="pill amberpill"' + tm('market_context') + '>' + esc('of ' + p.asof + ", not the list's close") + '</span>'
      : ' <small>as of ' + esc(p.asof) + '</small>';
  }
  function mcStat(label, term, x, unit, win) {
    if (!x || !isNum(x.current)) return '<li><b' + tm(term) + '>' + label + '</b>: not in this reply</li>';
    function v(n) { return isNum(n) ? nf(n, 2) + unit : 'n/a'; }
    return '<li><b' + tm(term) + '>' + label + '</b> ' + v(x.current) +
      (isNum(x.percentile) ? ' - lower on ' + nf(x.percentile, 1) + '% of days, ' + win : '') +
      '; min ' + v(x.min) + (x.min_date ? ' (' + esc(x.min_date) + ')' : '') + ', max ' + v(x.max) + (x.max_date ? ' (' + esc(x.max_date) + ')' : '') + ', median ' + v(x.median) + '</li>';
  }
  function mcBreadth(label, term, b, of) {
    if (!b || !isNum(b.up) || !isNum(b.down)) return '<li><b' + tm(term) + '>' + label + '</b>: not in this reply</li>';
    var tot = isNum(b[of]) ? b[of] : null;
    return '<li><b' + tm(term) + '>' + label + '</b> ' + nf(b.up, 0) + ' up, ' + nf(b.down, 0) + ' down' + (isNum(b.unchanged) ? ', ' + nf(b.unchanged, 0) + ' unchanged' : '') +
      (tot !== null ? ' of ' + nf(tot, 0) : '') + (isNum(b.up_pct) ? ' (' + nf(b.up_pct, 1) + '% up)' : '') + (b.reading ? ' - <b>' + esc(b.reading) + '</b>' : '') + '</li>';
  }
  function mcVixMove(label, m) {
    if (!m || !m.direction) return label + ': n/a';
    return label + ': ' + esc(m.direction) + ' (' + spc(m.change_pct) + (isNum(m.base_level) ? ' from ' + nf(m.base_level, 2) : '') + (m.base_date ? ' on ' + esc(m.base_date) : '') + ')';
  }
  function marketContextHtml(mc) {
    if (!mc || typeof mc !== 'object') return empty('Market context is not in this file.');
    var out = '<p class="hint"><b' + tm('market_context') + '>Context for reading the market: display only - never a buy/sell rule</b> and never a rank input. ' + esc(mc.rule || '') + '</p>';
    var va = mc.valuation || {}, mo = mc.mood || {};
    out += '<h3 class="grouphead"><span' + tm('index_pe') + '>' + esc(va.index || 'Nifty 50') + ' valuation</span>' + mcAsOf(va) + ' <small>(tool ' + esc(va.tool || 'get_index_valuation') + ')</small></h3>';
    if (va.status !== 'ok') out += '<p>' + pill('MISSING') + ' not available: ' + esc(va.reason || 'no reason given') + '</p>';
    else {
      var win = esc(va.window_from || '?') + ' to ' + esc(va.window_to || '?') + (isNum(va.trading_days) ? ' (' + esc(va.trading_days) + ' trading days)' : '');
      out += '<ul class="evidence">' + mcStat('P/E', MC_TERM.pe, va.pe, '', win) + mcStat('P/B', MC_TERM.pb, va.pb, '', win) + mcStat('Dividend yield', MC_TERM.div_yield_pct, va.div_yield_pct, '%', win) + '</ul>' +
        (va.warning ? '<p class="warntxt">' + esc(va.warning) + '</p>' : '');
    }
    out += '<h3 class="grouphead"><span' + tm('india_vix') + '>Market mood</span>' + mcAsOf(mo) + ' <small>(tool ' + esc(mo.tool || 'get_market_mood') + ')</small></h3>';
    if (mo.status !== 'ok') out += '<p>' + pill('MISSING') + ' not available: ' + esc(mo.reason || 'no reason given') + '</p>';
    else {
      var vx = mo.india_vix || {}, rg = vx.range || {}, bm = mo.benchmarks || {};
      out += '<ul class="evidence"><li><b' + tm('india_vix') + '>India VIX</b> ' + (isNum(vx.level) ? nf(vx.level, 2) : 'n/a') + ' (' + spc(vx.change_1d_pct) + ' on the day); ' + mcVixMove('1 week', vx.vs_1w_ago) + '; ' + mcVixMove('1 month', vx.vs_1m_ago) +
        (isNum(rg.percentile) ? '; lower on ' + nf(rg.percentile, 1) + '% of days in its range ' + nf(rg.min, 2) + ' to ' + nf(rg.max, 2) + ', ' + esc(rg.window_from || '?') + ' to ' + esc(rg.window_to || '?') : '') + '</li>' +
        mcBreadth('Stocks', MC_TERM.stock_breadth, mo.stock_breadth, 'stocks') + mcBreadth('Indices', MC_TERM.index_breadth, mo.index_breadth, 'equity_indices') +
        '<li><b' + tm('benchmark_day_change') + '>Benchmarks on the day</b> ' + (Object.keys(bm).map(function (k) {
          var b = bm[k] || {};
          return esc(k) + ' ' + (isNum(b.close) ? nf(b.close, 2) : 'n/a') + ' (' + spc(b.change_pct) + ')';
        }).join('; ') || 'not in this reply') + '</li></ul>' + (mo.warning ? '<p class="warntxt">' + esc(mo.warning) + '</p>' : '');
    }
    return out + '<p class="tiny">Source: ' + esc(mc.source || '') + '; checked ' + esc(String(mc.checked_ist || '').slice(0, 16).replace('T', ' ')) + ' IST; ' + esc(isNum(mc.calls) ? mc.calls : '?') + ' of ' + esc(isNum(mc.max_calls) ? mc.max_calls : 2) +
      ' calls; the list\'s signal close ' + esc(mc.signal_close || 'n/a') + '.</p>';
  }
  function renderMarketContext() {
    var M = sec('market_context');
    setBadge('exMarketCtxBadge', M.o);
    el('exMarketCtx').innerHTML = M.v ? safeHtml(marketContextHtml, 'Market context')(M.v) : notAvailable(M, 'Market context');
  }

  /* ---------- PERFORMANCE ---------- */
  // Batch B2 (6D.4) + MB-4 (G048, G049, G057, BA-3, G051 page line): the backtest evidence from
  // data/performance_evidence.json (written by engine/research/backtest_evidence.py from the published, audited
  // backtest report): the verdict as it is, model vs the TRIs, the 50/50 blend and the index-fund shadow (pre-tax and
  // after-tax lines labelled apart), the your-execution line (T+1 VWAP), Sharpe and Sortino, the per-year table, the
  // in-sample last 12 months, the 90% bootstrap range, the audit result, switch-on test 1, the long-history TRI line
  // and a newer re-run that is not audited yet (entered from the register, labelled so). No chart. Missing = said so.
  function pct1(x) { return isNum(x) ? pc(x * 100) : 'n/a'; }
  function pill(t, bad) { return '<span class="pill' + (bad ? ' badpill' : '') + '">' + esc(String(t == null ? 'MISSING' : t).replace(/_/g, ' ')) + '</span>'; }
  function critText(v) {
    var c = ((v && v.failed_criteria) || []).map(function (x) { return String(x).replace(/^C/, ''); });
    return esc(String((v && v.result) || 'n/a')) + (c.length ? ' [criteri' + (c.length > 1 ? 'a ' : 'on ') + esc(c.join(', ')) + ']' : '');
  }
  function perfEvidenceHtml0(d) {
    if (!d) return empty('Loading the backtest evidence...');
    if (d.missing || d.schema !== 'performance-evidence-1.0') return empty('The backtest evidence file is not published yet. No number is shown until it is.');
    var rows = (d.rows || []).map(function (r) {
      var val = r.status === 'ok' ? pct1(r.cagr) : pill(r.status) + (r.reason ? '<br><small>' + esc(r.reason) + '</small>' : '');
      return '<tr>' + td(esc(r.name), 'post_tax_return', 'wrap') + td(val, 'post_tax_return', 'num') + td(isNum(r.max_drawdown) ? pct1(r.max_drawdown) : '-', 'max_drawdown', 'num') + '</tr>';
    });
    var b = d.bootstrap_range_yearly_excess || {}, sw = d.switch_on_test1 || {}, w = d.window || {};
    var parts = Object.keys(sw.parts || {}).map(function (k) { return esc(k.replace(/_/g, ' ')) + ': ' + (sw.parts[k] === true ? 'met' : sw.parts[k] === false ? 'not met' : 'not evaluated'); }).join('; ');
    var out = '<p class="hint">' + esc(d.report || '') + ' (' + esc(d.report_location || '') + '), ' + esc(w.from || '?') + ' to ' + esc(w.to || '?') + ', ' + esc(w.years || '?') + ' years. Yearly growth; the model lines are after costs (one before tax, one after tax), the indices are total return with no costs or tax. A backtest is history the rules were chosen on, not a promise.</p>';
    out += d.verdict ? '<p><b' + tm('backtest_verdict_line') + '>Backtest verdict: ' + critText(d.verdict) + '</b> <small>- ' + esc(d.verdict.basis_note || 'basis: next open') + '</small></p>' : '<p>' + pill('MISSING') + ' The verdict is not in this file.</p>';
    if (d.rules_note) out += '<div class="verdict index" role="note" id="perfRulesNote"><b>Older rules.</b> ' + esc(d.rules_note) + '</div>';   // P4-1
    out += table([['Line', 'post_tax_return'], ['Per year', 'post_tax_return', 'num'], ['Max drawdown', 'max_drawdown', 'num']], rows);
    out += costsLineHtml(d);                                                                       // RN-4 (G144, S1)
    var ye = d.your_execution;
    out += '<p><b' + tm('your_execution') + '>Your execution</b>: ' + (ye && ye.status === 'ok' ?
      esc(ye.label || '') + ': ' + pct1(ye.cagr) + ' a year after costs and tax, max drawdown ' + pct1(ye.max_drawdown) + ', Sharpe ' + f2(ye.sharpe) +
        '. The verdict above uses the next open: ' + pct1((ye.next_open || {}).cagr) + ' a year. Information only (its own verdict: ' + esc(ye.verdict_information_only || 'n/a') + '). <small>' + esc(ye.source || '') + '</small>' :
      pill('MISSING') + ' ' + esc((ye && ye.reason) || 'not in this file')) + '</p>';
    var ra = d.model_risk_adjusted || {};
    out += '<p><b' + tm('sortino') + '>Risk-adjusted (model, after tax)</b>: Sharpe ' + f2(ra.sharpe) + ', Sortino ' + (isNum(ra.sortino) ? f2(ra.sortino) : 'not in this report (the backtest computes it from the MB-2 run on)') + '. <small>' + esc(ra.basis || '') + '</small></p>';
    var py = d.per_year_returns || {};
    if ((py.rows || []).length) {
      var yrows = py.rows.map(function (r) {
        return '<tr>' + td('<b>' + esc(r.year) + '</b>' + (r.partial ? ' <span class="pill">PARTIAL</span>' : ''), 'per_year_returns', 'wrap') + td(esc(r.from) + ' to ' + esc(r.to), 'per_year_returns', 'wrap') +
          td(pct1(r.model_post_tax), 'post_tax_return', 'num') + td(pct1(r.nifty50_tri), 'nifty50_tri', 'num') + td(pct1(r.blend), 'blend_50_50_tri', 'num') +
          td(isNum(r.excess_vs_nifty50_points) ? nf(r.excess_vs_nifty50_points * 100) + ' points' : 'n/a', 'per_year_returns', 'num') + '</tr>';
      });
      var t = py.total || {};
      yrows.push('<tr>' + td('<b>Whole window</b>', 'per_year_returns', 'wrap') + td(esc(w.from || '?') + ' to ' + esc(w.to || '?'), 'per_year_returns', 'wrap') + td(pct1(t.model_post_tax), 'post_tax_return', 'num') + td(pct1(t.nifty50_tri), 'nifty50_tri', 'num') + td(pct1(t.blend), 'blend_50_50_tri', 'num') + td('-', 'per_year_returns', 'num') + '</tr>');
      out += '<h3 class="grouphead"><span' + tm('per_year_returns') + '>Year by year</span></h3>' +
        table([['Year', 'per_year_returns'], ['Dates', 'per_year_returns'], ['Model after costs and tax', 'post_tax_return', 'num'], ['NIFTY 50 TRI', 'nifty50_tri', 'num'], ['50/50 blend', 'blend_50_50_tri', 'num'], ['Excess vs NIFTY 50 TRI', 'per_year_returns', 'num']], yrows) +
        '<p class="tiny">' + esc(py.basis || '') + '. ' + esc(py.partial_rule || '') + '. ' + (py.compounds_to_total ? 'The years of each line multiply back to its whole-window return.' : 'Check failed: the years do not multiply back to the whole window.') + '</p>';
    } else out += '<p>' + pill('MISSING') + ' No per-year rows in this file.</p>';
    out += rolling3yHtml(d.rolling_3y_gap);                                                          // G057 rest (MB-1)
    out += rolling5yBlock(d.worst_rolling_gap) + perRegimeBlock(d.per_regime);                      // G266 (G079 7.1, 7.5)
    var l12 = d.last_12_months_in_sample;
    if (l12) {
      var ps = l12.post_tax || {}, pr = l12.pre_tax || {};
      out += '<p><b' + tm('last_12_months_in_sample') + '>Last 12 months (from ' + esc(l12.last_12_months_from || '?') + ') - in-sample</b>: after tax ' + pct1(ps.last_12_months) + ' a year vs ' + pct1(ps.before_last_12_months) + ' before; before tax ' + pct1(pr.last_12_months) + ' vs ' + pct1(pr.before_last_12_months) + '. <small>' + esc(l12.caveat || '') + '</small></p>';
    }
    out += '<p><b' + tm('bootstrap_range') + '>Realistic range of the yearly excess over the Nifty 50 TRI (' + esc(Math.round((b.level || 0.9) * 100)) + '% block bootstrap)</b>: ' + pct1(b.lo) + ' to ' + pct1(b.hi) +
      '. t-statistic ' + f2(d.t_stat) + ', <span' + tm('placebo_percentile') + '>placebo percentile</span> ' + (isNum(d.placebo_percentile) ? nf(d.placebo_percentile, 1) : 'n/a') + ', <span' + tm('deflated_sharpe') + '>deflated Sharpe</span> ' + f2(d.deflated_sharpe) + ' (' + esc(d.n_trials) + ' trials counted). Evidence label: ' + esc(d.evidence_label || 'n/a') + '; <span' + tm('provisional_tier') + '>tier</span> ' + esc(d.tier || 'n/a') + '.</p>' +
      '<p><b' + tm('step5_audit') + '>Independent audit</b>: ' + esc(d.step5_audit || 'n/a') + '</p>' +
      '<p><b' + tm('switch_on_rule') + '>Switch-on test 1: ' + esc(String(sw.status || 'n/a').replace(/_/g, ' ')) + '</b> (' + parts + ').' +
      ((d.flags_dividends || []).length ? ' <span class="pill">' + esc(d.flags_dividends.join(', ')) + '</span>' : '') + '</p>';
    out += gradeSplitHtml(d.setup_grade_split, 'Setup grade split - history replay', 'perfGradeSplitReplay');   // DH-4 (G167)
    out += sectorCheckedSplitHtml(d.setup_grade_split);                                                          // G252 (b)
    out += family8Block(d.family8 || (d.variant_table && d.variant_table.family8)) + variantTableBlock(d.variant_table) +   // G266 (G253, G079 7.6)
      riskControlsBlock(d.risk_controls) + factorTrisBlock(d.factor_tris);                                        // G266 (G079 7.10, 6.11)
    var lh = d.long_history || {};
    out += '<p><b' + tm('long_history_tri') + '>Long-history TRI lines</b>: ' + (lh.status === 'ok' ? Object.keys(lh.lines || {}).map(function (k) {
      var x = lh.lines[k] || {};
      return esc(k) + ' ' + (x.status === 'ok' ? pct1(x.cagr) + ' a year, ' + esc(x.first_date) + ' to ' + esc(x.last_date) : pill(x.status));
    }).join('; ') + '. <small>' + esc(lh.note || '') + '</small>' : pill(lh.status || 'MISSING') + ' ' + esc(lh.reason || 'not in this file')) + '</p>';
    var lr = d.latest_rerun;
    if (lr) {
      var mp = lr.model_post_tax || {}, bc = lr.benchmarks_cagr || {}, lw = lr.window || {};
      out += '<div class="verdict na" role="note"><b' + tm('latest_rerun') + '>Newer re-run, ' + pill(lr.status, lr.status !== 'AUDIT_CONFIRMED') + ': ' + critText(lr.verdict) + '</b>' +
        '<p>' + esc(lw.from || '?') + ' to ' + esc(lw.to || '?') + ' (' + esc(lw.years || '?') + ' years), ' + esc(lr.basis || '') + '. Model after costs and tax ' + pct1(mp.cagr) + ' a year, max drawdown ' + pct1(mp.max_drawdown) + ', Sharpe ' + f2(mp.sharpe) + ', Sortino ' + f2(mp.sortino) + '; ' +
        Object.keys(bc).map(function (k) { return esc(k) + ' ' + pct1(bc[k]); }).join(', ') + '.</p>' +
        '<p class="tiny">' + esc(lr.note || '') + ' Report ' + esc(lr.report || '?') + ' (' + esc(lr.report_location || '') + '). Source: ' + esc(lr.source || '') + '.</p></div>';
    }
    return out;
  }
  // G057 rest (MB-1): the worst and median rolling 3-year gap of the model vs the NIFTY 50 TRI (backtest_evidence.py
  // worst_rolling_gap, years 3; percentage points a year) with its window. MISSING with the engine's reason.
  function rolling3yHtml(g) {
    var head = '<p id="perfRolling3y"><b' + tm('rolling_3y_gap') + '>Rolling 3-year gap vs the NIFTY 50 TRI</b>: ';
    if (!g || typeof g !== 'object') return head + pill('MISSING') + ' not in this file (the evidence file carries it from MB-1 on).</p>';
    if (g.status !== 'ok') return head + pill(g.status || 'MISSING') + ' ' + esc(g.reason || 'no reason given') + '</p>';
    var w = g.worst_window || {};
    return head + 'worst ' + (isNum(g.worst_gap_pp_a_year) ? nf(g.worst_gap_pp_a_year, 2) : 'n/a') + ' points a year (' + esc(w.from || '?') + ' to ' + esc(w.to || '?') + '), median ' +
      (isNum(g.median_gap_pp_a_year) ? nf(g.median_gap_pp_a_year, 2) : 'n/a') + ' points a year, over ' + esc(isNum(g.windows) ? g.windows : '?') + ' windows - research, not a promise. <small>' + esc(g.basis || '') + '</small></p>';
  }
  // ---- Website PR 2 (G266; G079, G253 page parts; D141): the MB-1b blocks of performance_evidence.json, display only.
  // One block each; a block that is absent, null or not ok shows MISSING with the engine's own reason. Numbers are the
  // file's own (fractions shown as percent, 'points' already in points); nothing is worked out here.
  function sgnPts(x, unit) { return isNum(x) ? (x > 0 ? '+' : '') + nf(x, 2) + ' points' + (unit ? ' ' + unit : '') : 'n/a'; }
  function fracPts(x) { return isNum(x) ? sgnPts(x * 100) : 'n/a'; }
  function blockMissing(id, term, title, b, absentWhy) {
    var why = b && typeof b === 'object' ? (b.reason || 'no reason given') : (absentWhy || 'not in this file');
    return '<p id="' + id + '"><b' + tm(term) + '>' + esc(title) + '</b>: ' + pill(b && typeof b === 'object' && b.status ? b.status : 'MISSING', true) + ' ' + esc(why) + '</p>';
  }
  function blockOk(b) { return !!b && typeof b === 'object' && String(b.status || '').toLowerCase() === 'ok'; }
  // worst_rolling_gap (5 years): the same shape as rolling_3y_gap (backtest_evidence.py worst_rolling_gap).
  function rolling5yHtml(g) {
    if (!blockOk(g)) return blockMissing('perfRolling5y', 'rolling_5y_gap', 'Worst rolling 5-year gap vs the NIFTY 50 TRI', g);
    var w = g.worst_window || {};
    return '<p id="perfRolling5y"><b' + tm('rolling_5y_gap') + '>Worst rolling ' + esc(isNum(g.years) ? g.years : 5) + '-year gap vs the NIFTY 50 TRI</b>: worst ' + sgnPts(g.worst_gap_pp_a_year, 'a year') + ' (' + esc(w.from || '?') + ' to ' + esc(w.to || '?') + '), median ' +
      sgnPts(g.median_gap_pp_a_year, 'a year') + ', over ' + esc(isNum(g.windows) ? g.windows : '?') + ' windows - research, not a promise. <small>' + esc(g.basis || '') + '</small></p>';
  }
  // per_regime: RISK_ON / RISK_OFF months, model vs TRI mean monthly % and the gap (points a month).
  function perRegimeHtml(p) {
    if (!blockOk(p)) return blockMissing('perfPerRegime', 'per_regime', 'Model vs the NIFTY 50 TRI by market regime', p);
    var rows = ['RISK_ON', 'RISK_OFF'].map(function (k) {
      var r = p[k];
      if (!r || typeof r !== 'object') return '<tr>' + td('<b>' + esc(k.replace(/_/g, ' ')) + '</b>', k === 'RISK_ON' ? 'regime_risk_on' : 'regime_risk_off', 'wrap') + td(pill('MISSING', true) + ' not in this file', 'per_regime', 'wrap') + td('-', 'per_regime', 'num') + td('-', 'per_regime', 'num') + td('-', 'per_regime', 'num') + '</tr>';
      return '<tr>' + td('<b>' + esc(k.replace(/_/g, ' ')) + '</b>', k === 'RISK_ON' ? 'regime_risk_on' : 'regime_risk_off', 'wrap') + td(esc(isNum(r.months) ? r.months : 'n/a'), 'per_regime', 'num') +
        td(pc(r.model_mean_month_pct), 'post_tax_return', 'num') + td(pc(r.tri_mean_month_pct), 'nifty50_tri', 'num') + td(sgnPts(r.gap_pp_a_month), 'per_regime', 'num') + '</tr>';
    });
    return '<div id="perfPerRegime"><h3 class="grouphead"><span' + tm('per_regime') + '>By market regime (mean return a month)</span></h3>' +
      table([['Regime', 'regime'], ['Months', 'per_regime', 'num'], ['Model after costs and tax', 'post_tax_return', 'num'], ['NIFTY 50 TRI', 'nifty50_tri', 'num'], ['Gap a month', 'per_regime', 'num']], rows) +
      '<p class="tiny">' + esc(p.basis || '') + '. Regime series: ' + esc(p.series_source || 'not stated') + '. In-sample research, not a promise.</p></div>';
  }
  function variantRow(r, term) {
    r = r || {};
    return '<tr>' + td(esc(r.label || r.key || '?'), term, 'wrap') + td(r.family == null ? '-' : esc(r.family), 'variant_table', 'num') + td(pct1(r.post_tax_cagr), 'post_tax_return', 'num') +
      td(fracPts(r.post_tax_cagr_minus_model), 'variant_vs_model', 'num') + td(pct1(r.post_tax_max_drawdown), 'max_drawdown', 'num') + td(f2(r.post_tax_sharpe), 'sharpe_ratio', 'num') +
      td(isNum(r.annual_turnover) ? nf(r.annual_turnover, 2) + 'x' : 'n/a', 'annual_turnover', 'num') + td(isNum(r.buys) ? esc(r.buys) : 'n/a', 'variant_table', 'num') + '</tr>';
  }
  var VARIANT_HEAD = [['Variant', 'variant_table'], ['Family', 'variant_table', 'num'], ['Per year after tax', 'post_tax_return', 'num'], ['vs the model', 'variant_vs_model', 'num'],
    ['Max drawdown', 'max_drawdown', 'num'], ['Sharpe', 'sharpe_ratio', 'num'], ['Turnover a year', 'annual_turnover', 'num'], ['Buys', 'variant_table', 'num']];
  // variant_table (6.10): rows, label, rule, trials, basis and the not_run entries.
  function variantTableHtml(v) {
    if (!blockOk(v)) return blockMissing('perfVariantTable', 'variant_table', 'Variant table (6.10)', v);
    var nr = v.not_run && typeof v.not_run === 'object' ? Object.keys(v.not_run) : [];
    return '<div id="perfVariantTable"><h3 class="grouphead"><span' + tm('variant_table') + '>Variant table (6.10) - research only, in-sample</span></h3>' +
      '<p class="tiny">' + esc(v.label || '') + '</p>' +
      ((v.rows || []).length ? table(VARIANT_HEAD, v.rows.map(function (r) { return variantRow(r, 'variant_table'); })) : '<p>' + pill('MISSING', true) + ' no rows in this file.</p>') +
      '<p class="tiny">Rule: ' + esc(v.rule || 'not stated') + '. Trials counted: ' + esc(isNum(v.trials) ? v.trials : 'n/a') + '. Basis: ' + esc(v.basis || 'not stated') + '.</p>' +
      (nr.length ? '<p class="tiny"><b' + tm('variant_table') + '>Not run</b>: ' + nr.map(function (k) { return esc(k) + ' - ' + esc(v.not_run[k]); }).join('; ') + '.</p>' : '') + '</div>';
  }
  // risk_controls: stop_loss and regime_filter with vs without, the points they cost and the drawdown they saved.
  var RISK_CONTROL_NAMES = { stop_loss: 'Fixed stop-loss', regime_filter: 'Regime filter (no new buys below the 200-session EMA)' };
  function riskControlsHtml(rc) {
    if (!blockOk(rc)) return blockMissing('perfRiskControls', 'risk_control', 'Risk controls', rc);
    var c = rc.controls || {}, keys = Object.keys(c);
    var rows = keys.map(function (k) {
      var x = c[k] || {}, name = '<b>' + esc(RISK_CONTROL_NAMES[k] || k.replace(/_/g, ' ')) + '</b>' + (x.control ? '<br><small>' + esc(x.control) + '</small>' : '');
      if (!blockOk(x)) return '<tr>' + td(name, 'risk_control', 'wrap') + td(pill(x.status || 'MISSING', true) + ' ' + esc(x.reason || 'no reason given'), 'risk_control', 'wrap') + td('-', 'risk_control', 'wrap') + td('-', 'risk_control', 'num') + td('-', 'risk_control', 'num') + td('-', 'risk_control', 'wrap') + '</tr>';
      var w = x['with'] || {}, wo = x.without_numbers || {};
      var nums = function (n) { return pct1(n.post_tax_cagr) + ' a year, max drawdown ' + pct1(n.post_tax_max_drawdown) + ', Sharpe ' + f2(n.post_tax_sharpe); };
      return '<tr>' + td(name, 'risk_control', 'wrap') + td(nums(w), 'risk_control', 'wrap') + td(esc(x.without || '') + '<br><small>' + nums(wo) + '</small>', 'risk_control', 'wrap') +
        td(sgnPts(x.cagr_points_from_the_control, 'a year'), 'risk_control', 'num') + td(sgnPts(x.drawdown_points_saved_by_the_control), 'risk_control', 'num') +
        td('<span class="pill amberpill">' + esc(x.label || 'risk control, not an edge') + '</span>', 'risk_control', 'wrap') + '</tr>';
    });
    return '<div id="perfRiskControls"><h3 class="grouphead"><span' + tm('risk_control') + '>Risk controls: what they cost and what they saved</span></h3>' +
      (rows.length ? table([['Control', 'risk_control'], ['With it (the model)', 'risk_control'], ['Without it', 'risk_control'], ['Return from the control', 'risk_control', 'num'], ['Drawdown saved', 'risk_control', 'num'], ['Label', 'risk_control']], rows) : '<p>' + pill('MISSING', true) + ' no controls in this file.</p>') +
      '<p class="tiny">' + esc(rc.basis || '') + '. A risk control trades some return for a smaller fall; it is not an edge.</p></div>';
  }
  // family 8 (G253): ignore / half / skip of sector-against buys, in-sample, nothing adopted (D85).
  function family8Html(f) {
    if (!blockOk(f)) return blockMissing('perfFamily8', 'sector_against_variants', 'Family 8: sector-against buys (ignore / half / skip)', f);
    var vs = f.variants || {};
    var rows = ['ignore', 'half', 'skip'].filter(function (k) { return vs[k]; }).map(function (k) {
      var r = Object.assign({ key: k }, vs[k]);
      r.label = k + ': ' + (vs[k].label || '');
      var extra = isNum(vs[k].sector_against_buys_at_half_size) ? vs[k].sector_against_buys_at_half_size + ' buys at half size' : isNum(vs[k].sector_against_candidates_skipped) ? vs[k].sector_against_candidates_skipped + ' candidate entries skipped' : '';
      return variantRow(r, 'sector_against_variants').replace('</td>', (extra ? '<br><small>' + esc(extra) + '</small>' : '') + '</td>');
    });
    var cn = f.counts && typeof f.counts === 'object' ? Object.keys(f.counts) : [];
    return '<div id="perfFamily8"><h3 class="grouphead"><span' + tm('sector_against_variants') + '>Family 8: sector-against buys (ignore / half / skip)</span></h3>' +
      '<p class="tiny">' + esc(f.label || '') + '</p>' +
      (rows.length ? table(VARIANT_HEAD.map(function (h, i) { return i === 0 ? ['Variant', 'sector_against_variants'] : h; }), rows) : '<p>' + pill('MISSING', true) + ' no variants in this file.</p>') +
      '<p class="tiny">Rule: ' + esc(f.rule || 'not stated') + '.' + (f.note ? ' Note: ' + esc(f.note) + '.' : '') + (cn.length ? ' Counts: ' + cn.map(function (k) { return esc(k) + ' = ' + esc(f.counts[k]); }).join('; ') + '.' : '') + '</p></div>';
  }
  // factor_tris (6.11): the factor index TRIs beside the model; the source as plain text (no outside link).
  function factorTrisHtml(f) {
    if (!blockOk(f)) return blockMissing('perfFactorTris', 'factor_tris', 'Factor index TRIs', f);
    var w = f.window || {};
    var rows = (f.rows || []).map(function (r) {
      r = r || {};
      if (!blockOk(r)) return '<tr>' + td(esc(r.index || '?'), 'factor_tris', 'wrap') + td(pill(r.status || 'MISSING', true) + (r.reason ? ' <small>' + esc(r.reason) + '</small>' : ''), 'factor_tris', 'wrap') + td('-', 'max_drawdown', 'num') + td(esc(r.first || '-'), 'factor_tris') + td(esc(r.last || '-'), 'factor_tris') + '</tr>';
      return '<tr>' + td(esc(r.index || '?'), 'factor_tris', 'wrap') + td(pct1(r.cagr), 'factor_tris', 'num') + td(pct1(r.max_drawdown), 'max_drawdown', 'num') + td(esc(r.first || '?'), 'factor_tris') + td(esc(r.last || '?'), 'factor_tris') + '</tr>';
    });
    return '<div id="perfFactorTris"><h3 class="grouphead"><span' + tm('factor_tris') + '>Factor index TRIs beside the model</span></h3>' +
      '<p class="tiny">' + esc(f.label || '') + '</p>' +
      (rows.length ? table([['Index (TRI)', 'factor_tris'], ['Per year', 'factor_tris', 'num'], ['Max drawdown', 'max_drawdown', 'num'], ['First', 'factor_tris'], ['Last', 'factor_tris']], rows) : '<p>' + pill('MISSING', true) + ' no rows in this file.</p>') +
      '<p class="tiny">Window ' + esc(w.from || '?') + ' to ' + esc(w.to || '?') + '. Source: ' + esc(f.source || 'not stated') + (f.manifest_sha256 ? ' (manifest sha256 ' + esc(String(f.manifest_sha256).slice(0, 12)) + ')' : '') + '. Index lines have no costs or tax.</p></div>';
  }
  var rolling5yBlock = safeHtml(rolling5yHtml, 'The rolling 5-year gap'), perRegimeBlock = safeHtml(perRegimeHtml, 'The per-regime table'),
    variantTableBlock = safeHtml(variantTableHtml, 'The variant table'), riskControlsBlock = safeHtml(riskControlsHtml, 'The risk controls'),
    family8Block = safeHtml(family8Html, 'Family 8'), factorTrisBlock = safeHtml(factorTrisHtml, 'The factor TRIs');
  // RN-4 (G144, Jay's S1, D85): what every number is after (costs block, slippage status from costs_tax.json) and
  // the yearly cost-drag line (percent only). An older file without the block says so - never a silent gross figure.
  function costsLineHtml(d) {
    var c = d.costs, cd = d.cost_drag || {};
    var out = '<p id="perfCosts"><b' + tm('slippage') + '>Costs</b>: ' + (c && c.costs === 'net' ?
      'model lines ' + esc(c.label || 'after all costs') + '.' :
      pill('MISSING') + ' this file does not say which costs its numbers are after (built before RN-4); the model lines are after costs by the engine rule.') + '</p>';
    out += '<p id="perfCostDrag"><b' + tm('cost_drag') + '>Cost drag per year</b>: ' + (cd.status === 'ok' && (cd.rows || []).length ?
      cd.rows.map(function (x) { return esc(x.year) + ' ' + (isNum(x.cost_drag_pct) ? pc(x.cost_drag_pct) : 'n/a') + (x.partial ? ' (part of the year)' : ''); }).join('; ') + '. <small>' + esc(cd.basis || '') + '</small>' :
      pill(cd.status || 'MISSING') + ' ' + esc(cd.reason || 'not in this file')) + '</p>';
    return out;
  }
  // A malformed file says so; it never stops the rest of the Performance page (lead review rule, MB-4).
  function safeHtml(fn, what) {
    return function (x) {
      try { return fn(x); } catch (e) { return '<p class="empty"><b>' + esc(what) + ' could not be shown</b>: the file has an unexpected shape (' + esc(e && e.message ? e.message : e) + '). No number is shown from it.</p>'; }
    };
  }
  var perfEvidenceHtml = safeHtml(perfEvidenceHtml0, 'The backtest evidence');
  function renderPerfEvidence() {
    var box = el('perfEvidence');
    if (!box) return;
    if (S.perfEvidence === undefined) {
      S.perfEvidence = null;
      getJson('data/performance_evidence.json').then(function (d) { S.perfEvidence = d; renderPerfEvidence(); })
        .catch(function () { S.perfEvidence = { missing: true }; renderPerfEvidence(); });
    }
    // AS-70: the evidence is the real published report in every data mode, so it says REAL
    box.innerHTML = (S.perfEvidence && !S.perfEvidence.missing ? '<p>' + badge('REAL') + '</p>' : '') + perfEvidenceHtml(S.perfEvidence);
  }
  // Batch B4 (L.1, 10.18) + MB-3 / MB-4 (G047, G053, G063): latest.json performance.paper_clock - returns since the
  // clock's start session for the MODEL paper ledger (pre-tax, and after investor tax if redeemed at the close), the
  // three TRIs, the 50/50 blend, the index-fund tax shadows and the Momentum 30 + Quality 30 shadow pair (D39 test 2
  // comparator), the 12/24-month marks, the paper-ledger fill counts and the registered research variants.
  // Missing = said so; no index level or rupee value is ever shown here.
  function clockBasis(k) {
    k = String(k || '');
    if (k === 'MODEL PAPER LEDGER') return 'pre-tax, after costs';
    if (k === 'MODEL PAPER LEDGER AFTER TAX') return 'after costs and investor tax';
    if (k.indexOf('SHADOW') === 0) return 'after fund costs and investor tax';
    return 'index level, no costs or tax';
  }
  function clockFillsHtml(f) {
    if (!f || typeof f !== 'object') return '<p><b' + tm('ledger_fills') + '>Paper-ledger fills</b>: not in this file (the engine adds the counts from MB-3 on).</p>';
    var o = f.out_of_date_cost || {}, e = f.estimated_demerger || {};
    return '<p><b' + tm('ledger_fills') + '>Paper-ledger fills</b>: booked at an out-of-date cost constant: ' + esc(isNum(o.count) ? o.count : 'n/a') + (o.last_date ? ' (last ' + esc(o.last_date) + ')' : '') +
      '; exits valued at the last close before an unadjusted demerger: ' + esc(isNum(e.count) ? e.count : 'n/a') + (e.last_date ? ' (last ' + esc(e.last_date) + ')' : '') +
      ((e.symbols || []).length ? ' - ' + esc(e.symbols.join(', ')) : '') + '. Model portfolio only.</p>';
  }
  function clockVariantsHtml(c) {
    var vs = c.research_variants || [];
    var note = c.research_variants_note ? '<p class="tiny">' + esc(c.research_variants_note) + '</p>' : '';
    if (!vs.length) return '<p><b' + tm('research_variants') + '>Research variants</b>: none registered.</p>' + note;
    var rows = vs.map(function (v) {
      if (!v || typeof v !== 'object') return '<tr>' + td(esc(v), 'research_variants', 'wrap') + td('-', 'research_variants') + td('-', 'research_variants') + td('-', 'research_variants', 'wrap') + '</tr>';
      // RN-2 publishes a computed mark with mark_status RUNNING (older files: ok); NOT_STARTED / MISSING keep the pill and reason.
      var mark = (v.mark_status === 'RUNNING' || v.mark_status === 'ok') && isNum(v.return_since_start_pct) ? pc(v.return_since_start_pct) + '<br><small>research only</small>'
        : pill(v.mark_status || 'MISSING') + (v.reason ? '<br><small>' + esc(v.reason) + '</small>' : '');
      return '<tr>' + td('<b>' + esc(v.id || '?') + '</b> ' + esc(v.name || ''), 'research_variants', 'wrap') + td(esc(v.registered_on || '?'), 'research_variants') + td(esc(String(v.status || '').replace(/_/g, ' ')), 'research_variants') + td(mark, 'research_variants', 'wrap') + '</tr>';
    });
    return '<h3 class="grouphead"><span' + tm('research_variants') + '>Research variants (research only, never a live rule)</span></h3>' +
      table([['Variant', 'research_variants'], ['Registered', 'research_variants'], ['Status', 'research_variants'], ['Mark since registration', 'research_variants']], rows) + note;
  }
  function clockMarkHtml(m) {
    var t2 = m.test2, t3 = m.test3, ew = m.early_warning, sn = m.sunset;
    return esc(m.months) + '-month mark (on or after ' + esc(m.due_on_or_after) + '): ' + esc(String(m.state || '').replace(/_/g, ' ')) +
      (t2 ? ' - switch-on test 2 ' + esc(String(t2.status || '').replace(/_/g, ' ')) + (t2.reason ? ' (' + esc(t2.reason) + ')' : '') : '') +
      (t3 ? ' - test 3 ' + esc(String(t3.status || '').replace(/_/g, ' ')) : '') +
      (ew ? ' - 12-month line ' + esc(ew.state || '') + (isNum(ew.gap_pct_points) ? ' (' + nf(ew.gap_pct_points) + ' points after tax)' : '') : '') +
      (sn ? ' - sunset ' + esc(String(sn.status || '').replace(/_/g, ' ')) : '');
  }
  function paperClockHtml0(c) {
    if (!c || typeof c !== 'object') return empty('The paper clock is not in this file yet.');
    var tail = clockFillsHtml(c.ledger_fills) + clockVariantsHtml(c);
    if (c.status !== 'RUNNING') {
      return '<p>' + pill(c.status || 'n/a') + ' ' + esc(c.reason || '') + '</p>' +
        '<p class="hint"' + tm('paper_clock') + '>' + esc(c.start_rule || '') + '</p>' + tail;
    }
    var rows = (c.lines || []).map(function (l) {
      var val = l.status === 'ok' ? pc(l.return_since_start_pct) : pill(l.status) + (l.reason ? '<br><small>' + esc(l.reason) + '</small>' : '');
      var fl = (l.flags || []).length ? '<br><small>' + esc(l.flags.join(', ')) + '</small>' : '';
      return '<tr>' + td('<span' + tm(l.glossary || 'paper_clock') + '>' + esc(l.label || l.key) + '</span>' + fl, l.glossary || 'paper_clock', 'wrap') + td(esc(clockBasis(l.key)), 'paper_clock', 'wrap') + td(val, 'paper_clock', 'num') + '</tr>';
    });
    var marks = (c.marks || []).map(clockMarkHtml).join('; ');
    return '<p class="hint">Start ' + esc(c.start_session) + ', last session ' + esc(c.last_session) + ' (' + esc(c.sessions) + ' sessions). ' + esc(c.note || '') + '</p>' +
      table([['Line', 'paper_clock'], ['Basis', 'paper_clock'], ['Since start', 'paper_clock', 'num']], rows) +
      '<p><b' + tm('switch_on_rule') + '>Marks</b>: ' + (marks || 'none') + '.</p>' + tail;
  }
  var paperClockHtml = safeHtml(paperClockHtml0, 'The paper clock');
  function renderPaperClock() {
    var box = el('perfClock');
    if (!box) return;
    var pf = sec('performance');
    var plg = ((sec('pipeline_status').v || {}).sources || {}).paper_ledger;
    box.innerHTML = paperClockHtml(pf.v && pf.v.paper_clock) + cashIncomeHtml(plg) +
      gradeSplitHtml(plg && plg.grade_split, 'Setup grade split - model paper ledger', 'perfGradeSplitLedger');   // DH-4 (G167)
  }
  // SW-3c (G213; D112): the model's cash income and its flags - an unreadable dividend amount is shown, never hidden.
  // DH-4 (G167): the setup-grade scorecard split (history replay or the model paper ledger) - information only.
  // G252 (b): the same split for only the buys whose sector check (2) had a real reading (PASS or WEAK); a file made
  // before G252 (b) has no sub-block -> its MISSING reason, never a blank and never the SAMPLE.
  var SECTOR_CHECKED_PREDATES = 'this report predates G252 (b); re-run backtest.py --families';
  function sectorCheckedSplitHtml(gs) {
    var title = 'Setup grade split - buys with a real sector check only', id = 'perfGradeSplitSectorChecked';
    var sc = gs && typeof gs === 'object' ? gs.sector_checked : null;
    if (!sc || typeof sc !== 'object') sc = { status: 'MISSING', reason: gs && gs.status === 'ok' ? SECTOR_CHECKED_PREDATES : 'not in this file' };
    var left = isNum(sc.sector_missing_buys) ? sc.sector_missing_buys + ' buys left out because they had no sector reading (check (2) MISSING); in the table above they count as weak.' : '';
    if (sc.caveat) left = (left ? left + ' ' : '') + 'Caveat: ' + String(sc.caveat) + '.';
    return gradeSplitHtml(sc, title, id, { note: left, noHalving: true });
  }
  function gradeSplitHtml(block, title, id, opt) {
    opt = opt || {};
    return safeCall(function () {
      var v = W.gradeSplitView(block);
      if (!v.ok) return '<p class="hint" id="' + esc(id) + '"><b' + tm('setup_grade_split') + '>' + esc(title) + '</b>: ' + esc(v.text) + '</p>';
      var rows = v.rows.map(function (x) {
        return '<tr>' + td('<b>' + esc(x.grade) + '</b>', 'setup_grade', 'wrap') + td(esc(x.trades), 'setup_grade_split', 'num') + td(x.win_rate === null ? 'n/a' : pc(Math.round(x.win_rate * 10000) / 100), 'setup_grade_split', 'num') +
          td(x.avg_net_return_pct === null ? 'n/a' : pc(Math.round(x.avg_net_return_pct * 100) / 100), 'setup_grade_split', 'num') + td(x.profit_factor === null ? 'n/a' : f2(x.profit_factor), 'setup_grade_split', 'num') +
          td(x.bar === 'too few trades' ? pill('too few trades', true) : esc(x.bar), 'evidence', 'wrap') + '</tr>';
      });
      return '<div id="' + esc(id) + '"><h3 class="grouphead"><span' + tm('setup_grade_split') + '>' + esc(title) + '</span></h3>' +
        table([['Grade', 'setup_grade'], ['Closed trades', 'setup_grade_split', 'num'], ['Win rate', 'setup_grade_split', 'num'], ['Average net return', 'setup_grade_split', 'num'], ['Profit factor', 'setup_grade_split', 'num'], ['Evidence', 'evidence']], rows) +
        '<p class="tiny">' + esc(v.basis) + ' After all costs. ' + (opt.noHalving ? '' : esc(v.halving_line)) + '</p>' +
        (opt.note ? '<p class="tiny">' + esc(opt.note) + '</p>' : '') + '</div>';
    }, title);
  }
  function cashIncomeHtml(paperLedger) {
    return safeCall(function () {
      var v = W.cashIncomeView(paperLedger);
      return '<div id="perfCashIncome" class="' + (v.state === 'FLAGGED' ? 'warntxt' : 'hint') + '"><p><b' + tm('model_cash_income') + '>Model cash income</b></p><ul class="evidence">' +
        v.lines.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></div>';
    }, 'Model cash income');
  }
  function renderPerformance() {
    renderJournalPerf();
    renderPerfEvidence();
    renderPaperClock();
    var pf = sec('performance');
    setBadge('perfBadge', pf.o);
    // performance is optional in 2.1: the NSE MCP endpoint has no TRI, so until the engine reads the
    // official Nifty 50 TRI file it publishes {status: NOT_AVAILABLE, reason} or nothing. Never show a sample as a result.
    if (!pf.v || pf.v.status === 'NOT_AVAILABLE') {
      setBadge('perfBadge', 'NONE');
      // performance.benchmark (2.1, additive; DATA-11): the engine found the official TRI file; say so instead of "needs the file".
      var bm = pf.v && pf.v.benchmark;
      el('perfVerdict').innerHTML = '<div class="verdict na" role="status"><b' + tm('nifty50_tri') + '>' + (bm ? 'Not available yet: the after-tax comparison is not built yet' : 'Not available yet: needs the official Nifty 50 TRI file') + '</b>' +
        '<p>' + esc(pf.v && pf.v.reason ? pf.v.reason : 'The engine has not published a model vs Nifty 50 index fund comparison.') + ' No comparison is shown until real numbers exist.</p>' +
        (bm ? '<p class="hint"><span' + tm('benchmark_file') + '>Benchmark file</span>: ' + esc(bm.index || 'NIFTY 50 TRI') + ', ' + esc(bm.first_date || '?') + ' to ' + esc(bm.last_date || '?') +
          (isNum(bm.sessions_behind) ? ' (' + esc(bm.sessions_behind) + ' session(s) behind the data date)' : '') + (bm.stale ? ' <span class="pill badpill">out of date</span>' : '') + '</p>' : '') +
        (pf.v && pf.v.paper_clock ? '<p class="hint">The forward test - the model before and after investor tax next to the index lines and the Momentum 30 + Quality 30 shadow pair - is in the paper clock below; the backtest evidence is above it.</p>' : '') + '</div>';
      el('perfTable').innerHTML = empty('The comparison table appears when the engine publishes real numbers.'); el('perfChart').innerHTML = empty('The chart appears when the engine publishes real numbers.'); return;
    }
    var v = pf.v, m = v.model_portfolio, f = v.index_fund;
    var idx = v.verdict === 'INDEX_BETTER';
    el('perfVerdict').innerHTML = '<div class="verdict ' + (idx ? 'index' : 'model') + '" role="status"><b' + tm('verdict') + '>' + (idx ? 'The Nifty 50 index fund did better than the model after costs and tax' : v.verdict === 'MODEL_BETTER' ? 'The model did better than the Nifty 50 index fund after costs and tax' : 'No verdict yet') + '</b>' +
      '<p>' + esc(m.label) + ': ' + pc(m.return_pct_post_tax) + ' vs ' + esc(f.label) + ': ' + pc(f.return_pct_post_tax) + ', from ' + esc(v.start_date) + ' to ' + esc(v.asof) + '.' + (idx ? ' On this evidence the index fund is the better choice for this money.' : '') + '</p>' +
      (v.too_early ? '<p><span class="pill"' + tm('too_early') + '>Too early to judge</span> ' + esc(v.note || '') + '</p>' : '') + ' ' + badge(pf.o) + '</div>';
    el('perfTable').innerHTML = table([['Measure', 'post_tax_return'], ['Model (paper)', 'model_portfolio', 'num'], ['Nifty 50 index fund', 'index_fund_benchmark', 'num']], [
      ['Return before tax', 'pre_tax_return', pc(m.return_pct_pre_tax), pc(f.return_pct_pre_tax)],
      ['Return after costs and tax', 'post_tax_return', pc(m.return_pct_post_tax), pc(f.return_pct_post_tax)],
      ['Maximum drawdown', 'max_drawdown', pc(m.max_drawdown_pct), pc(f.max_drawdown_pct)],
      ['Costs paid', 'costs_paid', pc(m.costs_paid_pct), pc(f.costs_paid_pct)],
      ['Tax paid', 'tax_paid', pc(m.tax_paid_pct), pc(f.tax_paid_pct)],
      ['Trades', 'trades_count', esc(m.trades === undefined ? 'n/a' : m.trades), '-']
    ].map(function (r) { return '<tr>' + td('<span' + tm(r[1]) + '>' + r[0] + '</span>', r[1]) + td(r[2], r[1], 'num') + td(r[3], r[1], 'num') + '</tr>'; }));
    var s = v.series || [];
    if (s.length < 2) { el('perfChart').innerHTML = empty('Not enough points to draw.'); return; }
    var Wd = 600, Ht = 240, P = 34, all = [];
    s.forEach(function (p) { all.push(p.model, p.index_fund); });
    all.push(100);                                     // AS-66: the 100 line is always inside the chart
    var lo = Math.min.apply(null, all), hi = Math.max.apply(null, all);
    function x(i) { return P + i * (Wd - 2 * P) / (s.length - 1); }
    function y(val) { return Ht - P - (val - lo) / Math.max(1e-9, hi - lo) * (Ht - 2 * P); }
    function path(k) { return s.map(function (p, i) { return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[k]).toFixed(1); }).join(' '); }
    var last = s[s.length - 1];
    el('perfChart').innerHTML = '<svg class="chart" viewBox="0 0 ' + Wd + ' ' + Ht + '" role="img" aria-label="Growth of 100: model ' + nf(last.model) + ', index fund ' + nf(last.index_fund) + ' on ' + esc(last.date) + '">' +
      '<line x1="' + P + '" y1="' + y(100).toFixed(1) + '" x2="' + (Wd - P) + '" y2="' + y(100).toFixed(1) + '" class="axis"/>' +
      '<path d="' + path('index_fund') + '" class="line fund"/><path d="' + path('model') + '" class="line"/>' +
      '<text x="' + (Wd - P) + '" y="' + (y(last.model) - 6).toFixed(1) + '" class="lbl model" text-anchor="end">Model ' + nf(last.model) + '</text>' +
      '<text x="' + (Wd - P) + '" y="' + (y(last.index_fund) + 14).toFixed(1) + '" class="lbl fund" text-anchor="end">Index fund ' + nf(last.index_fund) + '</text>' +
      '<text x="' + P + '" y="' + (Ht - 8) + '" class="lbl">' + esc(s[0].date) + '</text><text x="' + (Wd - P) + '" y="' + (Ht - 8) + '" class="lbl" text-anchor="end">' + esc(last.date) + '</text></svg>' +
      '<p class="legend"><span class="key model"></span> Model (paper) <span class="key fund"></span> Nifty 50 index fund</p>';
  }


  /* ---------- ALGO SIGNALS (W5; latest.json algo, additive 2.1) ---------- */
  function algoTerm(map, k, dflt) { return map[k] || dflt; }
  // Decision 4 (batch 6A.3): the internal status ACTIVE is shown as "Passed screen (not proven)" everywhere.
  var ALGO_STATUS_LABEL = { ACTIVE: 'Passed screen (not proven)', INFORMATION_ONLY: 'Information only' };
  var ALGO_BLOCK_LABEL = { UNIVERSE_REMOVED_PENDING_REVIEW: 'left the Nifty 500 list: no new buy (UNIVERSE_REMOVED_PENDING_REVIEW)' };   // AS-70, AS-41
  function algoChip(map, k, dflt) { return '<span class="pill code"' + tm(algoTerm(map, k, dflt)) + '>' + esc((map === ALGO_STATUS_TERM ? ALGO_STATUS_LABEL[k] : map === ALGO_BLOCK_TERM ? ALGO_BLOCK_LABEL[k] : null) || k) + '</span>'; }
  function algoSizing(a) {
    var cap = W.algoCapital(S.profile, a && a.sizing), sw = W.switchOnGate(sec('switch_on').v);
    if (!sw.met) return { cap: null, note: 'No quantity: ' + sw.text + '. Algo signals are research only.' };      // audit 1 (P10-2; Jay, 30 Dec 2026): as on the Buy tickets
    if (!S.profile) return { cap: null, note: 'Set your capital in Profile: load your user_profile.json (Planner page) with "algo": {"capital_inr": ...} to see a quantity. It is worked out only in this tab.' };
    if (!cap) return { cap: null, note: 'Your profile has no algo.capital_inr, so no quantity is shown. Add "algo": {"capital_inr": ...} to user_profile.json.' };
    return { cap: cap, note: 'Quantity = min(floor(' + inr(cap.capital) + ' x ' + nf(cap.risk_pct, 2) + '% / risk per share), floor(' + inr(cap.capital) + ' x ' + nf(cap.max_weight_pct, 1) +
      '% / signal close)), whole shares rounded down; from your profile' + (S.profileOrigin === 'SAMPLE' ? ' (SAMPLE, fictional)' : '') + ', in this tab only. Check the live price: the entry is at the next open or during the session.' };
  }
  function algoQtyCell(sg, cap) {
    if (sg.side !== 'BUY') return '-';
    if (noNewBuys().length) return '<span class="hint">no new buys</span>';
    if (!W.switchOnGate(sec('switch_on').v).met) return '<span class="hint">model only</span>';
    if (!cap) return '<span class="hint">set capital</span>';
    var q = W.algoQuantity(cap.capital, cap.risk_pct, sg.risk_per_share, cap.max_weight_pct, sg.reference_close);
    if (!q) return 'n/a';
    return '<b>' + q.quantity + '</b><br><small>risk ' + inr(q.risk_inr) + (q.capped ? ' · capped at ' + nf(cap.max_weight_pct, 1) + '%' : '') + '</small>';
  }
  function algoStatsShort(st) {
    if (!st) return 'no stats';
    if (isNum(st.events)) return st.events + ' events · excess ' + pc(st.mean_excess_pct);
    return (isNum(st.trades) ? st.trades : '-') + ' trades · PF ' + f2(st.profit_factor) + ' · exp ' + inr(st.expectancy_inr) + ' · 12m ' + pc(st.last_12m_return_pct);
  }
  function algoSignalRows(list, strat, cap, o) {
    return list.map(function (sg) {
      var st = strat[sg.strategy] || {};
      var cls = sg.status === 'ACTIVE' ? '' : ' class="algo-info"';
      var exitTxt = [isNum(sg.target) ? 'target ' + nf(sg.target) : '', sg.trailing_rule || ''].filter(Boolean).join('; ');
      var why = (sg.blocked_by || []).map(function (b) { return algoChip(ALGO_BLOCK_TERM, b, 'algo_blocked_by'); }).join(' ');
      return '<tr' + cls + '>' +
        td('<a href="#/stock/' + encodeURIComponent(sg.symbol) + '">' + esc(sg.symbol) + '</a>' + (sg.outside_screen === true ? '<br><small' + tm('algo_outside_screen') + '>outside the liquidity screen</small>' : ''), 'algo_page') +
        td('<span' + tm(algoTerm(ALGO_STRAT_TERM, sg.strategy, 'algo_strategy')) + '>' + esc(sg.strategy_name || sg.strategy) + '</span>' + algoResearchTag(st), 'algo_strategy', 'wrap') +
        td('<span' + tm(algoTerm(ALGO_SIDE_TERM, sg.side, 'algo_side_exit')) + '>' + esc(W.signalWord(sg.side)) + '</span>', 'algo_side_exit') +
        td(algoChip(ALGO_STATUS_TERM, sg.status, 'algo_status_info') + (algoActionable(sg) ? ' <b' + tm('algo_actionable') + '>actionable</b>' : ''), 'algo_actionable') +
        td(esc(sg.entry_rule) + (isNum(sg.reference_close) ? '<br><small>close ' + nf(sg.reference_close) + '</small>' : ''), 'algo_entry_rule') +
        td(isNum(sg.stop_loss) ? nf(sg.stop_loss) : '-', 'algo_stop_loss', 'num') +
        td(esc(exitTxt || '-'), 'algo_trailing_rule', 'wrap') +
        td(isNum(sg.risk_per_share) ? nf(sg.risk_per_share) + '<br><small>' + pc(sg.risk_pct_of_close) + '</small>' : '-', 'algo_risk_per_share', 'num') +
        td(algoQtyCell(sg, cap), 'algo_quantity', 'num') +
        td(esc(algoStatsShort(st.stats)), 'algo_expectancy', 'wrap') +
        td((why || '-') + '<br><small>' + esc((sg.reasons || []).join('; ')) + '</small>', 'algo_blocked_by', 'wrap') + '</tr>';
    }).join('');
  }
  var ALGO_SIGNAL_HEAD = [['Stock', 'algo_page'], ['Strategy', 'algo_strategy'], ['Signal', 'algo_side_exit'], ['Status', 'algo_actionable'], ['Entry', 'algo_entry_rule'],
    ['Stop-loss', 'algo_stop_loss', 'num'], ['Target / exit', 'algo_trailing_rule'], ['Risk / share', 'algo_risk_per_share', 'num'], ['Qty (yours)', 'algo_quantity', 'num'],
    ['Backtest', 'algo_expectancy'], ['Blocked by / reasons', 'algo_blocked_by']];
  function algoOpenRows(list) {
    return list.map(function (o) {
      return '<tr>' + td('<a href="#/stock/' + encodeURIComponent(o.symbol) + '">' + esc(o.symbol) + '</a>', 'algo_open_signals') +
        td('<span' + tm(algoTerm(ALGO_STRAT_TERM, o.strategy, 'algo_strategy')) + '>' + esc(o.strategy) + '</span>', 'algo_strategy') +
        td('<span' + tm(algoTerm(ALGO_STATE_TERM, o.state, 'algo_state')) + '>' + esc(o.state) + '</span><br><small>' + esc(o.state_reason || '') + '</small>' +
          (o.scale_out_note ? '<br><small class="warntxt"' + tm('algo_scale_out_note') + '>' + esc(o.scale_out_note) + '</small>' : ''), 'algo_state', 'wrap') +
        td(esc(o.signal_at) + ' / ' + esc(o.since), 'algo_state') +
        td(isNum(o.entry_ref) ? nf(o.entry_ref) : 'next open', 'algo_entry_rule', 'num') +
        td(isNum(o.effective_stop) ? nf(o.effective_stop) : f2(o.stop_loss), 'algo_stop_loss', 'num') +
        td(isNum(o.target) ? nf(o.target) : '-', 'algo_target', 'num') +
        td(isNum(o.last_close) ? nf(o.last_close) + '<br><small>' + esc(o.last_date || '') + '</small>' : '-', 'close_price', 'num') +
        td((o.blocked_by || []).map(function (b) { return algoChip(ALGO_BLOCK_TERM, b, 'algo_blocked_by'); }).join(' ') || '-', 'algo_blocked_by') + '</tr>';
    }).join('');
  }
  // Batch 6A.5: every number states its basis (pre-tax or post-tax); EXIT strategies show their own event study
  // (events = sample count, mean 20-session return against the universe, last 12 months) and "too few events"
  // below the minimum sample (algo.json exit_min_events), instead of blanks.
  function algoEvents(n, enough, min) {
    if (!isNum(n)) return '-';
    return esc(n) + ' events' + (enough === false ? '<br><small class="warntxt"' + tm('algo_too_few_events') + '>too few events (under ' + esc(min) + ')</small>' : '');
  }
  // G067 (OH-5): the R1 evidence bar of each strategy (algo.strategies[].evidence) - every number shown, the label
  // information only (the status stays the activation rule's). bootstrap lo / hi are yearly excess as decimals.
  function algoEvidence(e) {
    if (!e) return '<small>not in this stats file</small>';
    if (e.status !== 'OK') return '<span' + tm('algo_evidence') + '>' + esc(e.label || 'Insufficient history') + '</span><br><small>' + esc(e.reason || '') + '</small>';
    var bs = e.bootstrap_range_yearly_excess || {};
    var rng = isNum(bs.lo) && isNum(bs.hi) ? pc(100 * bs.lo, 1) + ' to ' + pc(100 * bs.hi, 1) : 'n/a';
    return '<span' + tm('algo_evidence') + '>' + esc(e.label) + '</span>' +
      '<br><small>t ' + f2(e.t_stat) + ' (needs ' + f2(e.t_needed) + ') · ' + esc(isNum(e.years) ? nf(e.years, 1) : 'n/a') + ' yrs</small>' +
      '<br><small' + tm('deflated_sharpe') + '>DSR ' + f2(e.dsr) + ' · ' + esc(isNum(e.n_trials) ? e.n_trials : 'n/a') + ' trials</small>' +
      '<br><small' + tm('placebo_percentile') + '>placebo ' + (isNum(e.placebo_percentile) ? nf(e.placebo_percentile, 0) + ' pct (' + esc(e.placebo_runs) + ' runs)' : 'not run') + '</small>' +
      '<br><small' + tm('bootstrap_range') + '>90% range ' + rng + ' a year</small>';
  }
  function algoStrategyRows(list) {
    return list.map(function (r) {
      var s = r.stats || {}, v = r.stats_vwap || {}, b = s.vs_benchmark || {};
      var cls = r.status === 'ACTIVE' ? '' : ' class="algo-info"';
      var exitSide = r.side !== 'BUY';
      if (exitSide) {
        return '<tr' + cls + '>' + td('<span' + tm(algoTerm(ALGO_STRAT_TERM, r.id, 'algo_strategy')) + '>' + esc(r.name) + '</span>' + algoResearchTag(r) + '<br><small>' + esc(r.family) + '</small>', 'algo_strategy', 'wrap') +
          td(algoChip(ALGO_STATUS_TERM, r.status, 'algo_status_info') + '<br><small>' + esc((r.status_reasons || []).join(', ')) + '</small>', 'algo_status_active', 'wrap') +
          td(algoEvents(s.events, s.enough_events, s.min_events), 'algo_exit_events', 'num') +
          td('<small>below universe ' + pc(s.share_below_universe_pct, 0) + '</small>', 'algo_exit_events', 'num') +
          td('-', 'algo_profit_factor', 'num') +
          td(pc(s.mean_excess_pct) + '<br><small>' + esc(isNum(s.horizon_sessions) ? s.horizon_sessions : 20) + '-session, vs universe; VWAP ' + pc(v.mean_excess_pct) + '</small>', 'algo_exit_excess', 'num') +
          td('-', 'algo_cagr', 'num') + td('-', 'algo_max_drawdown', 'num') +
          td(pc(s.last_12m_mean_excess_pct) + '<br><small>' + algoEvents(s.last_12m_events, s.last_12m_enough_events, s.min_events) + '</small>', 'algo_last_12m', 'num') +
          td('-', 'algo_exposure', 'num') +
          td('<small' + tm('algo_basis') + '>' + esc(s.basis || 'event study on prices: no costs, no tax') + '</small>', 'algo_vs_benchmark', 'wrap') +
          td(algoEvidence(r.evidence), 'algo_evidence', 'wrap') + '</tr>';
      }
      return '<tr' + cls + '>' + td('<span' + tm(algoTerm(ALGO_STRAT_TERM, r.id, 'algo_strategy')) + '>' + esc(r.name) + '</span>' + algoResearchTag(r) + '<br><small>' + esc(r.family) + '</small>', 'algo_strategy', 'wrap') +
        td(algoChip(ALGO_STATUS_TERM, r.status, 'algo_status_info') + '<br><small>' + esc((r.status_reasons || []).join(', ')) + '</small>', 'algo_status_active', 'wrap') +
        td(isNum(s.trades) ? String(s.trades) : '-', 'algo_trades_per_year', 'num') +
        td(pc(s.win_rate_pct, 1) + '<br><small>pre-tax</small>', 'algo_win_rate', 'num') +
        td(f2(s.profit_factor) + ' <small>VWAP ' + f2(v.profit_factor) + '<br>pre-tax</small>', 'algo_profit_factor', 'num') +
        td(inr(s.expectancy_inr) + '<br><small>' + pc(s.expectancy_pct) + ' · after costs, pre-tax</small>', 'algo_expectancy', 'num') +
        td(pc(s.cagr_pct_post_tax) + '<br><small>post-tax</small>', 'algo_cagr', 'num') +
        td(pc(s.max_drawdown_pct_post_tax) + '<br><small>post-tax</small>', 'algo_max_drawdown', 'num') +
        td(pc(s.last_12m_return_pct) + '<br><small>pre-tax' + (isNum(s.last_12m_without_interest_pct) ? '<br>' + pc(s.last_12m_without_interest_pct) + ' without bank interest' : '') + '</small>', 'algo_last_12m', 'num') +
        td(f2(s.trades_per_year) + '<br><small>exp. ' + pc(s.exposure_pct, 0) + '</small>', 'algo_exposure', 'num') +
        td((isNum(b.excess_return_pct) ? pc(b.excess_return_pct) + ' <small>pre-tax</small>' : '-') +
          '<br>' + (isNum(s.excess_return_pct_post_tax) ? pc(s.excess_return_pct_post_tax) + ' <small' + tm('algo_excess_post_tax') + '>post-tax</small>' : '<small>post-tax: not in this stats file</small>') +
          '<br><small>' + esc(b.index || '') + ' ' + esc(b.from || '') + '..' + esc(b.to || '') + '</small>', 'algo_vs_benchmark', 'num') +
        td(algoEvidence(r.evidence), 'algo_evidence', 'wrap') + '</tr>';
    }).join('');
  }
  // RN-3 (G068, G153, G164, G165; Jay D126 - algo research only, never a core rule): the paper sub-ledger of each BUY
  // strategy (model only, never Jay's holdings; pre-tax), the losing-streak alarm (watch only: it never changes a
  // status), the Research tag of a research setting, the whole-exit vs half-at-1R table and the scale-out note.
  // A sub-ledger that failed or is not in the file says so; no number is filled in.
  function algoResearchTag(r) { return r && r.research === true ? ' <span class="pill"' + tm('algo_research') + '>Research</span>' : ''; }
  var STREAK_PILL = { AMBER: 'pill amberpill', RED: 'pill badpill' };
  function algoStreakCell(x) {
    if (!isNum(x.current_losing_streak)) return '-';
    var lvl = STREAK_PILL[x.streak_level] ? '<span class="' + STREAK_PILL[x.streak_level] + '"' + tm('algo_streak_alarm') + '>' + esc(x.streak_level) + '</span> ' : '';
    var yard = isNum(x.backtest_p95_losing_streak) && isNum(x.backtest_max_losing_streak)
      ? ' (normal &lt;= ' + esc(x.backtest_p95_losing_streak) + ', worst ' + esc(x.backtest_max_losing_streak) + ')' : ' <small>(no backtest streak figure)</small>';
    return lvl + 'losing streak ' + esc(x.current_losing_streak) + yard;
  }
  // G359: the paper positions that are frozen, each with its code, the reason and the day of the price it is valued at
  function algoFrozenHtml(list) {
    if (!Array.isArray(list) || !list.length) return '';
    return '<br><small class="warntxt">' + list.length + ' frozen: ' + list.map(function (f) {
      return '<b>' + esc(f.symbol) + '</b> <span class="pill"' + tm('code_data_check') + '>' + esc(f.code) + '</span> ' + esc(f.reason) + '; valued at the close of ' + esc(f.valued_at_close_of);
    }).join('; ') + '. No exit and no fill until this is cleared.</small>';
  }
  function algoSubledgersHtml(a) {
    var st = (a && a.subledgers_status) || {}, rows = a && a.subledgers;
    if (st.status === 'failed') return '<p class="empty"><b' + tm('algo_subledger') + '>The paper sub-ledgers could not be read</b>: ' + esc(st.error || 'no reason given') + '. No sub-ledger number is shown; the signals above are not affected.</p>';
    if (!Array.isArray(rows)) return '<p class="empty"><b' + tm('algo_subledger') + '>Paper sub-ledgers</b>: not in this file (the evening run writes them from RN-3 on).</p>';
    if (!rows.length) return empty('No paper sub-ledger yet: the first evening run after RN-3 starts them.');
    var strat = {}; (a.strategies || []).forEach(function (r) { strat[r.id] = r; });
    var body = rows.map(function (x) {
      var s = strat[x.strategy] || {}, ok = x.status === 'OK';
      var name = td('<span' + tm(algoTerm(ALGO_STRAT_TERM, x.strategy, 'algo_strategy')) + '>' + esc(s.name || x.strategy) + '</span>' + algoResearchTag(x.research === true ? x : s), 'algo_strategy', 'wrap');
      var book = '<span class="pill' + (x.status === 'BROKEN' ? ' badpill' : ok ? ' good' : '') + '">' + esc(String(x.status || 'MISSING').replace(/_/g, ' ')) + '</span>' +
        (x.started ? '<br><small>since ' + esc(x.started) + (x.last_asof ? ', last close ' + esc(x.last_asof) : '') + '</small>' : '') + (x.reason ? '<br><small>' + esc(x.reason) + '</small>' : '');
      if (!ok) return '<tr data-strategy="' + esc(x.strategy) + '">' + name + td(book, 'algo_subledger', 'wrap') + td('-', 'algo_subledger_value', 'num') + td('-', 'algo_subledger_trades', 'num') + td('-', 'trade_costs', 'num') + td('-', 'algo_losing_streak', 'wrap') + '</tr>';
      return '<tr data-strategy="' + esc(x.strategy) + '">' + name + td(book, 'algo_subledger', 'wrap') +
        td(inr(x.value_inr) + '<br><small class="' + sgn(x.return_pct) + '">' + pc(x.return_pct) + '</small><small> on ' + inr(x.notional_inr) + '; cash ' + inr(x.cash_inr) + '</small>', 'algo_subledger_value', 'num') +
        td(esc(isNum(x.open_positions) ? x.open_positions : 'n/a') + ' open, ' + esc(isNum(x.pending_orders) ? x.pending_orders : 'n/a') + ' pending<br><small>' + esc(isNum(x.closed_trades) ? x.closed_trades : 'n/a') + ' closed (' +
          esc(isNum(x.wins) ? x.wins : 'n/a') + ' won, ' + esc(isNum(x.losses) ? x.losses : 'n/a') + ' lost)' + (x.skipped_no_cash ? '; ' + esc(x.skipped_no_cash) + ' skipped, no cash' : '') + '</small>' + algoFrozenHtml(x.frozen_positions), 'algo_subledger_trades', 'num wrap') +
        td(inr(x.closed_net_inr) + '<br><small>costs ' + inr(x.costs_inr) + '; cash interest ' + inr(x.cash_interest_inr) + '</small>', 'trade_costs', 'num') +
        td(algoStreakCell(x), 'algo_losing_streak', 'wrap') + '</tr>';
    });
    var basis = (rows.filter(function (x) { return x.basis; })[0] || {}).basis;
    return table([['Strategy', 'algo_strategy'], ['Book', 'algo_subledger'], ['Value, return (pre-tax)', 'algo_subledger_value', 'num'], ['Trades', 'algo_subledger_trades', 'num'],
      ['Closed net, costs', 'trade_costs', 'num'], ['Losing streak', 'algo_losing_streak']], body, '', 'algoSubledgerTable') +
      '<p class="hint">' + esc(a.subledgers_source || '') + '. ' + esc(basis || 'paper, model only; after costs, pre-tax') + '. Paper money on a notional, never your holdings; the tool never places an order. A losing streak above the backtest\'s normal (p95) is AMBER, above both its worst and its p95 RED: watch only, the strategy\'s status does not change (you decide).</p>';
  }
  function algoAlarmsHtml(a) {
    var strat = {}; ((a && a.strategies) || []).forEach(function (r) { strat[r.id] = r; });
    return ((a && a.streak_alarms) || []).map(function (x) {
      var nm = (strat[x.strategy] || {}).name || x.strategy;
      return '<div class="banner ' + (x.level === 'RED' ? 'red' : 'amber') + '" role="status"><b' + tm('algo_streak_alarm') + '>Losing streak ' + esc(x.level) + ': ' + esc(nm) + '</b> ' + esc(x.text || '') +
        ' <small>' + esc(x.effect || 'watch only: never changes the strategy\'s status') + '</small></div>';
    }).join('');
  }
  function algoScaleOutHtml(a) {
    var rows = ((a && a.strategies) || []).filter(function (r) { return r && r.scale_out_compare && typeof r.scale_out_compare === 'object'; });
    if (!rows.length) return '<p class="hint"><span' + tm('algo_scale_out_compare') + '>Whole exit vs half at 1R</span>: No strategy in this file carries the comparison (the stats run adds it from RN-3 on).</p>';
    function cnt(v) { return isNum(v) ? esc(v) : 'n/a'; }
    var M = [['Trades', 'trades', cnt], ['Win rate (pre-tax)', 'win_rate_pct', function (v) { return pc(v, 1); }], ['Profit factor (pre-tax)', 'profit_factor', f2],
      ['Average R multiple', 'avg_r_multiple', f2], ['Expectancy per trade (after costs, pre-tax)', 'expectancy_inr', function (v) { return inr(v); }],
      ['CAGR (post-tax)', 'cagr_pct_post_tax', function (v) { return pc(v); }], ['Max drawdown (post-tax)', 'max_drawdown_pct_post_tax', function (v) { return pc(v); }], ['Tax paid', 'tax_paid_inr', function (v) { return inr(v); }]];
    return rows.map(function (r, i) {
      var c = r.scale_out_compare, w = c.whole_exit || {}, hh = c.half_at_1r || {}, set = c.setting || {}, tr = set.trail || {};
      var body = M.map(function (m) { return '<tr>' + td(m[0], 'algo_scale_out_compare') + td(m[2](w[m[1]]), 'algo_scale_out_compare', 'num') + td(m[2](hh[m[1]]), 'algo_scale_out_compare', 'num') + '</tr>'; });
      var t = table([['Measure', 'algo_scale_out_compare'], ['Whole exit', 'algo_scale_out_compare', 'num'], ['Half at 1R', 'algo_scale_out_compare', 'num']], body, '', i ? null : 'algoScaleOutTable');
      return '<h3 class="grouphead"><span' + tm(algoTerm(ALGO_STRAT_TERM, r.id, 'algo_strategy')) + '>' + esc(r.name || r.id) + '</span>' + algoResearchTag(r) + '</h3>' + t +
        '<p class="hint"><span' + tm('algo_scale_out_compare') + '>Half at 1R</span> = sell ' + (isNum(set.fraction) ? pc(set.fraction * 100, 0) : 'n/a') + ' at the next open after the first close at or above entry + ' + (isNum(set.at_r) ? nf(set.at_r, 1) : 'n/a') +
        ' x (entry - stop); the rest on a stop that only moves up (highest close - ' + (isNum(tr.mult) ? nf(tr.mult, 1) : 'n/a') + ' x ATR(14)). <b>' + cnt(c.half_at_1r_trades_scaled) + '</b> trades sold the half. Fill: ' + esc(String(c.fill || 'n/a').replace(/_/g, ' ')) + '. ' +
        esc(c.basis || '') + '. ' + esc(c.effect || 'research only; never changes the strategy\'s status') + '.</p>';
    }).join('');
  }
  function renderAlgo() {
    var A = sec('algo'), a = A.v;
    el('algoBadge').innerHTML = badge(A.o);
    if (!a) {
      // No algo section in the real file: say so. The KPI tiles are never filled from SAMPLE numbers (WEB-05).
      ['algoKpis', 'algoOpen', 'algoStrategies', 'algoLabels', 'algoExposure', 'algoAlarms', 'algoSubledgers', 'algoScaleOut'].forEach(function (id) { el(id).innerHTML = ''; });
      el('algoCapitalNote').textContent = '';
      el('algoSignals').innerHTML = notAvailable(A, 'Algo Lab');
      return;
    }
    var strat = {}; (a.strategies || []).forEach(function (r) { strat[r.id] = r; });
    var sz = algoSizing(a), f = el('algoFilter').value, sigs = a.signals || [];
    // audit #2 D12: a count that is not in the file is n/a, never 0
    var c = a.counts || {}, cnt = function (x) { return isNum(x) ? String(x) : 'n/a'; }, stop = noNewBuys();
    el('algoKpis').innerHTML = kpi('Algo engine', 'algo_page', esc(a.status), a.reason ? esc(a.reason) : 'signals at the close of ' + esc(a.asof || 'n/a')) +
      kpi('Passed screen (not proven)', 'algo_status_active', cnt(c.active_strategies), 'of ' + (a.strategies || []).length + ' · stats run ' + esc(a.stats_run_date || 'n/a')) +
      kpi('Actionable entry signals', 'algo_actionable', stop.length && isNum(c.actionable_buy) ? '0' : cnt(c.actionable_buy), cnt(c.buy) + ' entry · ' + cnt(c.exit) + ' exit signals' + (stop.length ? ' · no new buys (' + esc(stop.join(', ')) + ')' : '')) +
      kpi('Open signals', 'algo_open_signals', cnt(c.open_valid), 'VALID, tracked from the evening run');
    el('algoCapitalNote').textContent = sz.note + ' ' + (a.note || '');
    var shown = sigs.filter(function (s) {
      return f === 'all' || (f === 'actionable' && s.side === 'BUY' && algoActionable(s)) || (f === 'active' && s.status === 'ACTIVE') ||
        (f === 'buy' && s.side === 'BUY') || (f === 'exit' && s.side !== 'BUY');
    });
    el('algoExposure').innerHTML = algoExposureHtml(shown, sz.cap);
    el('algoSignals').innerHTML = shown.length ? table(ALGO_SIGNAL_HEAD, [algoSignalRows(shown, strat, sz.cap, A.o)]) +
      '<p class="hint">Source: ' + esc((shown[0] || {}).source || '') + '. Stats: ' + esc(a.stats_source || '') + (a.stats_window ? ', window ' + esc(a.stats_window.from) + ' to ' + esc(a.stats_window.to) : '') + '. The tool never places an order.</p>'
      : empty(f === 'actionable' ? 'No actionable entry signal today (see "Everything" for blocked and information-only signals).' : 'No signal matches.');
    el('algoSignals').innerHTML += safeHtml(function (x) { return algoNotCheckedHtml(x, S.holdings.map(function (h) { return h.id; })); }, 'The exits-not-checked list')(a);
    var op = a.open_signals || [];
    el('algoOpen').innerHTML = op.length ? table([['Stock', 'algo_open_signals'], ['Strategy', 'algo_strategy'], ['State', 'algo_state'], ['Signal / since', 'algo_state'],
      ['Entry ref', 'algo_entry_rule', 'num'], ['Stop now', 'algo_stop_loss', 'num'], ['Target', 'algo_target', 'num'], ['Last close', 'close_price', 'num'], ['Blocked by', 'algo_blocked_by']], [algoOpenRows(op)]) +
      '<p class="hint">' + esc(a.open_signals_source || '') + '</p>' : empty((a.open_signals_status || {}).status === 'failed' ? 'The tracked signals could not be read: ' + a.open_signals_status.error + '. No stop, target or exit of them was checked.' : 'No tracked algo signal.');
    el('algoAlarms').innerHTML = safeHtml(algoAlarmsHtml, 'The losing-streak alarms')(a);
    el('algoSubledgers').innerHTML = safeHtml(algoSubledgersHtml, 'The paper sub-ledgers')(a);
    el('algoScaleOut').innerHTML = safeHtml(algoScaleOutHtml, 'The whole-exit vs half-at-1R table')(a);
    el('algoLabels').innerHTML = (a.stats_labels || []).length ? '<ul class="evidence">' + a.stats_labels.map(function (l) { return '<li' + tm('algo_stats_labels') + '>' + esc(l) + '</li>'; }).join('') + '</ul>' : '';
    el('algoStrategies').innerHTML = table([['Strategy', 'algo_strategy'], ['Status', 'algo_status_active'], ['Trades / events', 'algo_trades_per_year', 'num'], ['Win rate', 'algo_win_rate', 'num'],
      ['Profit factor', 'algo_profit_factor', 'num'], ['Expectancy / mean excess', 'algo_expectancy', 'num'], ['CAGR', 'algo_cagr', 'num'], ['Max drawdown', 'algo_max_drawdown', 'num'],
      ['Last 12 months', 'algo_last_12m', 'num'], ['Trades / year', 'algo_exposure', 'num'], ['vs benchmark (excess) / basis', 'algo_vs_benchmark', 'num'],
      ['Evidence (R1)', 'algo_evidence']], [algoStrategyRows(a.strategies || [])]) +
      '<p class="hint"><span' + tm('algo_fill_vwap') + '>Next-open fill; VWAP variant in brackets.</span> ' + esc(a.activation_rule || '') +
      ' <span' + tm('algo_evidence') + '>Evidence (R1): information only - it never changes a status.</span></p>';
  }
  // 04-6: the stocks whose EXIT rules could not be checked at this close, grouped by reason; the ones held are named first.
  var ALGO_UNCHECKED_TEXT = { NO_BAR_OR_DEMERGER_WINDOW: 'no close on this day, or inside a demerger window', OUTSIDE_SCREEN_CHECK_FAILED: 'the check itself failed in this run' };
  function algoNotCheckedHtml(a, held) {
    if (a.status && a.status !== 'OK') return '';
    var l = a.exit_not_checked, head = '<span' + tm('algo_exit_not_checked') + '>Exit signals not checked</span>: ';
    if (!Array.isArray(l)) return '<p class="hint">' + head + 'not in this file (written by an older engine).</p>';
    if (!l.length) return '';
    var by = {}, mine = l.filter(function (x) { return (held || []).indexOf(x.symbol) >= 0; }).map(function (x) { return x.symbol; });
    l.forEach(function (x) { var k = (x.reasons || []).join(' + ') || 'no reason given'; (by[k] = by[k] || []).push(x.symbol); });
    return '<details class="algounchecked"><summary>' + head + l.length + ' stock(s)' + (mine.length ? ' - <b class="warntxt">you hold ' + esc(mine.join(', ')) + '</b>' : '') + '</summary><ul class="evidence">' +
      Object.keys(by).sort().map(function (k) { return '<li>' + (ALGO_UNCHECKED_TEXT[k] ? esc(ALGO_UNCHECKED_TEXT[k]) + ' <small>(' + esc(k) + ')</small>' : codeChips(k.split(' + '))) + ': ' + esc(by[k].join(', ')) + '</li>'; }).join('') +
      '</ul><p class="hint">No exit signal on these stocks does not mean all clear.</p></details>';
  }
  // WEB-10: every BUY ticket is sized on the FULL capital, so the tickets shown can add up to several times the
  // capital. Say so, with the arithmetic, and how many can be taken (optionally Jay's own limit; in this tab only).
  function algoExposureHtml(shown, cap) {
    if (!cap) return '';
    // AS-70: only an actionable BUY is a ticket; the quantity on a blocked or information-only row is not added
    var buys = shown.filter(function (sg) { return sg.side === 'BUY'; }), act = buys.filter(algoActionable), rest = buys.length - act.length;
    var restTxt = rest ? rest + ' other entry signal(s) on screen are blocked or information only: no tickets, not counted.' : '';
    var tickets = act.map(function (sg) { return W.algoQuantity(cap.capital, cap.risk_pct, sg.risk_per_share, cap.max_weight_pct, sg.reference_close); })
      .filter(function (q) { return q && q.quantity > 0; });
    var x = W.algoExposure(tickets.length, cap.max_weight_pct, S.algoMaxPositions);
    if (!x || !tickets.length) return restTxt ? '<p class="hint" role="status">No actionable entry signal on screen. ' + restTxt + '</p>' : '';
    var sum = tickets.reduce(function (t, q) { return t + q.value_inr; }, 0), sumPct = sum / cap.capital * 100;
    var over = x.over_capital || sumPct > 100 || x.choose_at_most < x.signals;
    var head = '<b' + tm('algo_ticket_exposure') + '>' + x.signals + ' entry signal(s) x up to ' + nf(x.per_signal_pct, 1) + '% each = up to ' + nf(x.total_pct, 0) + '% of your capital</b> ' +
      '(the quantities shown add up to ' + inr(sum) + ' = ' + nf(sumPct, 0) + '% of ' + inr(cap.capital) + '). ';
    return '<p class="' + (over ? 'warntxt' : 'hint') + '" role="status">' + head + (over
      ? 'Each quantity is sized on the full capital, so they cannot all be taken: choose at most ' + x.choose_at_most + ' (' + x.choose_at_most + ' x ' + nf(x.per_signal_pct, 1) + '% = ' + nf(x.chosen_pct, 0) + '% of capital' +
        (x.limited_by === 'YOUR_LIMIT' ? ', your own limit' : ', what the capital holds at full size') + ').'
      : 'Together they fit inside your capital.') + (restTxt ? ' ' + restTxt : '') + '</p>';
  }
  function algoStockHtml(sym) {
    var A = sec('algo'), a = A.v;
    if (!a) return '';
    var strat = {}; (a.strategies || []).forEach(function (r) { strat[r.id] = r; });
    var sigs = (a.signals || []).filter(function (s) { return s.symbol === sym; });
    var op = (a.open_signals || []).filter(function (o) { return o.symbol === sym; });
    var sz = algoSizing(a);
    return '<div class="card"><div class="section-title"><h2><span' + tm('algo_page') + '>Algo Lab signals for this stock (research only)</span></h2>' + badge(A.o) + '</div>' +
      (sigs.length ? table(ALGO_SIGNAL_HEAD, [algoSignalRows(sigs, strat, sz.cap, A.o)]) : '<p class="hint">No algo signal on ' + esc(sym) + ' at the close of ' + esc(a.asof || 'n/a') + '.</p>') +
      (op.length ? '<h3 class="grouphead"><span' + tm('algo_open_signals') + '>Tracked signals</span></h3>' + table([['Stock', 'algo_open_signals'], ['Strategy', 'algo_strategy'], ['State', 'algo_state'], ['Signal / since', 'algo_state'],
        ['Entry ref', 'algo_entry_rule', 'num'], ['Stop now', 'algo_stop_loss', 'num'], ['Target', 'algo_target', 'num'], ['Last close', 'close_price', 'num'], ['Blocked by', 'algo_blocked_by']], [algoOpenRows(op)]) : '') +
      '<p class="hint">' + esc(sz.note) + '</p></div>';
  }
  /* ---------- UI-1 (D189-D193): the plain part of Today, My money, Check a stock and More ----------
   * Words come from wealth_core.js (pure, node-tested), verdicts from holdingVerdicts() and prices from the same rows as the
   * full pages below them. In these first views there is no check pill, no "i" button and no rule code: they sit inside a line
   * that you open. A line (class prow / pline) that is open stays open when the page is drawn again. */
  function drawKeep(id, html) {
    var box = el(id), open = {};
    Array.prototype.forEach.call(box.querySelectorAll('details[data-k]'), function (d) { if (d.open) open[d.getAttribute('data-k')] = 1; });
    box.innerHTML = html;
    Array.prototype.forEach.call(box.querySelectorAll('details[data-k]'), function (d) { if (open[d.getAttribute('data-k')]) d.open = true; });
  }
  function plainChip(verdict) { return '<span class="chip v-' + esc(String(verdict).toLowerCase()) + '">' + esc(W.verdictWord(verdict)) + '</span>'; }
  function plainRow(key, name, chip, line, body) {
    return '<details class="prow" data-k="' + esc(key) + '"><summary><span class="pname">' + esc(name) + '</span>' + chip + '<span class="preason">' + line + '</span></summary><div class="pbody">' + body + '</div></details>';
  }
  function plainLine(key, title, body) { return '<details class="pline" data-k="' + esc(key) + '" id="' + esc(key) + '"><summary>' + title + '</summary><div class="pbody">' + body + '</div></details>'; }
  function plainFacts(list) { return '<ul class="pfacts">' + list.filter(Boolean).map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ul>'; }
  function stockLink(sym, text) { return '<a href="#/stock/' + encodeURIComponent(sym) + '">' + esc(text) + '</a>'; }
  function plainName(h, row) { return h.name || (row && row.name) || h.id; }
  function rowName(sym) { var f = findRow(sym); return (f && f.w.name) || sym; }
  // The numbers behind a holding's verdict, all worked out in computePortfolio(); nothing new is calculated here.
  function holdingFacts(x) {
    var it = x.it, h = it.h, st = it.stop || {}, rules = sec('sell_rules').v || {}, row = it.row;
    var fl = (sec('red_flags').v || []).filter(function (f) { return f && f.symbol === h.id; });
    var chk = (it.alerts || []).filter(function (a) { return a.check_date; })[0] || {};      // P12-2: the weekly check a rank sell comes from
    return { check_date: chk.check_date, check_rank: chk.check_rank, check_kept: !!chk.check_date && weeklyCheck() !== true, below_entry_pct: st.below_entry_pct, entry_adjusted: h.type === 'STOCK' && !!row && W.cashEntryFactor(h, row) !== 1, below_high_pct: st.below_high_pct, high_partial: !!(it.high && it.high.partial),
      weight_pct: it.groupRows && it.groupRows.length > 1 ? it.groupWeight : it.weight, rank: row && isNum(row.rank) ? row.rank : null, pnl_pct: it.tri ? it.tri.pnl_pct : null,
      flags_confirmed: fl.filter(function (f) { return f.level === 'CONFIRMED'; }).map(function (f) { return f.type; }),
      flags_suspected: fl.filter(function (f) { return f.level !== 'CONFIRMED'; }).concat(it.named || []).map(function (f) { return f.type; }).concat(((row && row.triage_inputs) || {}).red_flags || []),
      load_from: it.cb && it.cb.load_from, outside: !!it.outside, room: x.room, days_to_long_term: it.term ? it.term.days_to_long_term : null,
      // audit #3 D5: a highest price from only a part of the holding time (high.partial) is no full check of the 20% rule (D200 (4))
      trail_checked: h.type !== 'STOCK' || !row || !isNum(rules.stop_loss_from_high_pct) || (st.trail_stop !== undefined && !(it.high && it.high.partial)) };
  }
  // One entry per stock or fund (all its lots), the most serious verdict first; money = what its lots cost and are worth.
  function ownGroups(pf) {
    return W.groupHoldings(holdingVerdicts(pf).map(function (x) { return { id: x.it.h.id, type: x.it.h.type, verdict: x.v.verdict, x: x }; })).map(function (g) {
      var x = g.lead.x, m = { value: 0, pcost: 0, pvalue: 0, unpriced: 0, byhand: 0 };
      g.rows.forEach(function (r) {
        var it = r.x.it;
        if (it.value === null) { m.unpriced++; m.value += it.cost; return; }
        m.value += it.value;
        if (it.basis.length) m.byhand++; else { m.pcost += it.cost; m.pvalue += it.value; }
      });
      m.pnl = m.pcost > 0 ? m.pvalue - m.pcost : null;
      m.pct = m.pcost > 0 ? (m.pvalue / m.pcost - 1) * 100 : null;
      g.money = m; g.facts = holdingFacts(x); g.name = plainName(x.it.h, x.it.row);
      g.reason = W.plainReason(x.v, g.facts, sec('sell_rules').v || {});
      g.unchecked = g.rows.map(function (r) { return W.uncheckedState(r.x.v, holdingFacts(r.x)); }).sort(function (a, b) { return (a === 'ALL' ? 0 : a ? 1 : 2) - (b === 'ALL' ? 0 : b ? 1 : 2); })[0] || null;
      if (g.verdict === 'SELL') g.unchecked = null;
      // LA12-6: a rule did speak for a Sell some, so it is never "could not check"; only its fall from the highest price can be open
      if (g.verdict === 'TRIM') g.unchecked = g.rows.some(function (r) { return W.uncheckedState(r.x.v, holdingFacts(r.x)) === 'PART'; }) ? 'PART' : null;
      return g;
    });
  }
  function needsMe(g) { return g.verdict === 'SELL' || g.verdict === 'TRIM'; }
  function profitWords(m) {
    if (m.pnl === null) return 'Profit or loss: not known' + (m.byhand ? ', because the buying price needs a check by hand' : m.unpriced ? ', because there is no price' : '');
    return (m.pnl < 0 ? 'Loss' : 'Profit') + ' so far: <b class="' + sgn(m.pnl) + '">' + inr(Math.abs(m.pnl)) + '</b> (' + (m.pct < 0 ? '-' : '+') + nf(Math.abs(m.pct), 1) + '%)' + (m.byhand || m.unpriced ? ', without ' + (m.byhand + m.unpriced) + ' lot(s) that could not be worked out' : '');
  }
  // About how many rupees come back: the quantity of the ticket(s) of this stock x the last close, before charges and tax.
  function moneyBack(g) {
    var tk = (S.tickets || []).filter(function (t) { return t.symbol === g.id && (t.side === 'SELL' || t.side === 'TRIM'); }), close = g.lead.x.it.close;
    if (!tk.length || !isNum(close) || tk.some(function (t) { return !isNum(t.quantity); })) return 'Money back: not worked out, because ' + (isNum(close) ? 'the number of shares needs a check by hand' : 'there is no price') + '.';
    var q = tk.reduce(function (a, t) { return a + t.quantity; }, 0);
    if (!(q > 0)) return 'Money back: not worked out, because it is less than one share.';
    return 'Money back: about <b>' + inr(q * close) + '</b> before charges and tax (' + nf(q, q % 1 ? 3 : 0) + ' share' + (q === 1 ? '' : 's') + ' at the price of ' + esc(W.plainDate(g.lead.x.it.asof)) + ').';
  }
  function holdingDeep(g) {
    var tk = (S.tickets || []).filter(function (t) { return t.symbol === g.id && t.side !== 'BUY'; });
    return (tk.length ? '<h3><span' + tm('order_ticket') + '>Order details and tax</span></h3>' + ticketTable(tk) + '<p class="tiny">Text to copy yourself; the site places no order.</p>' : '') +
      g.rows.map(function (r) {
        return '<h3><span' + tm('todays_reason') + '>All reasons</span>' + (g.rows.length > 1 ? ' <small>' + esc(lotWords(r.x.it.h)) + '</small>' : '') + '</h3><p>' + holdingWhy(r.x) + '</p>';
      }).join('') + (g.lead.x.checks ? '<h3><span' + tm('checks_passed') + '>The 8 checks</span></h3><p class="srcpills">' + checksHtml(g.lead.x.checks) + '</p>' : '');
  }
  function lotWords(h) { return nf(h.quantity, h.quantity % 1 ? 3 : 0) + ' bought ' + (W.isDate(h.buy_date) ? 'on ' + W.plainDate(h.buy_date) : 'on an unknown date'); }
  function needRow(g) {
    var lots = g.rows.length > 1 ? (g.same === g.rows.length ? 'All ' + g.rows.length + ' of your lots.' : 'This is for ' + g.same + ' of your ' + g.rows.length + ' lots.') : '';
    return plainRow('need-' + g.id, g.name, plainChip(g.verdict), esc(g.reason) + (lots && g.same !== g.rows.length ? ' ' + esc(lots) : ''),
      plainFacts(['When: at the next opening of the market, or now if it is open. Look at the live price first.', moneyBack(g), profitWords(g.money) + '.', esc(lots)]) +
      '<details class="pline" data-k="deep-' + esc(g.id) + '"><summary>Order details, tax, other reasons and all checks</summary><div class="pbody">' + holdingDeep(g) + '</div></details>' +
      '<p>' + stockLink(g.id, 'Check this stock') + '</p>');
  }
  // Holdings that could not be checked (D192): the names stand in the line itself. '' = every stock was checked.
  function uncheckedHtml(groups) {
    var all = groups.filter(function (g) { return g.unchecked === 'ALL'; }), part = groups.filter(function (g) { return g.unchecked === 'PART'; });
    var unread = notLoaded().map(function (x) { return String(x); }), buys = unreadBuys(shownList()), names = function (l) { return l.map(function (g) { return esc(g.name); }).join(', '); };
    var li = function (g) { return '<li><b>' + esc(g.name) + '</b>: ' + esc(g.reason) + '</li>'; };
    return (all.length ? plainLine('tdUnchecked', '<b>' + all.length + ' stock' + (all.length === 1 ? '' : 's') + ' I could not check:</b> ' + names(all), '<ul class="pfacts">' + all.map(li).join('') + '</ul><p class="hint">No rule could say Sell for them today. That does not mean all is well: look at them yourself.</p>' +
        all.map(function (g) { return g.rows.map(function (r) { return '<details class="pline" data-k="deep-' + esc(g.id + '-' + r.x.it.h.line) + '"><summary>All about ' + esc(g.name) + '</summary><div class="pbody"><p>' + holdingWhy(r.x) + '</p><p class="srcpills">' + (r.x.checks ? checksHtml(r.x.checks) : '') + '</p></div></details>'; }).join(''); }).join('')) : '') +
      (part.length ? plainLine('tdPart', '<b>Checked only in part:</b> ' + names(part), '<p>How far they fell from their highest price is not known' + (part.every(function (g) { return g.rows.every(function (r) { return !W.isDate(r.x.it.h.buy_date); }); }) ? ', because your file has no buying date for them' : '') + '. The other rules were checked.</p>') : '') +
      (unread.length ? (buys.length ? '<p class="hint" id="tdUnreadBuy">On today\'s Buy list, but not a new stock for you: you own ' + buys.map(function (r) { return esc(r.name || r.symbol); }).join(', ') + ', and its row in your file is not loaded.</p>' : '') + unreadLine('tdSymbol', unread.filter(isSym), function (n) { return n + ' share' + (n === 1 ? ' still needs its' : 's still need their') + ' NSE symbol:'; }) +
        unreadLine('tdUnread', unread.filter(function (x) { return W.unreadKind(x) === 'ROW'; }), function (n) { return n + ' row' + (n === 1 ? '' : 's') + ' of your file could not be read:'; }) +
        unreadLine('tdNotLoaded', unread.filter(function (x) { return !isSym(x) && W.unreadKind(x) !== 'ROW'; }), function (n) { return n + ' holding' + (n === 1 ? '' : 's') + ' of your file ' + (n === 1 ? 'is' : 'are') + ' not loaded:'; }) : '');
  }
  // LA11-4: a share outside the list was read well; only its symbol is missing. The help names what he can do about it.
  function isSym(x) { return W.unreadKind(x) === 'SYMBOL'; }
  function symbolAsked() { var p = S.pending; return !!p && (p.ask || []).some(function (a) { return a.reason === 'OUTSIDE_LIST'; }); }
  // The rows of his files that are not loaded, and those of them that are no fund. Files of which not one row came in leave no list of
  // holdings, only these rows (S.openRows): they are named all the same (LA11-3).
  function notLoaded() { return S.holdNotRead.length || !S.openRows ? S.holdNotRead : S.openRows.not_read; }
  function notLoadedStocks() { return S.holdSkipped.length || !S.openRows ? S.holdSkipped : S.openRows.skipped; }
  function unreadLine(id, list, head) {
    return !list.length ? '' : plainLine(id, '<b>' + head(list.length) + '</b> ' + list.map(function (x) { return esc(x.split(': ')[0]); }).join(', '), '<ul class="pfacts">' + list.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') +
      '</ul><p>Until then ' + (list.length === 1 ? 'it is' : 'they are') + ' not counted anywhere on this site. ' + esc(W.unreadHelp(list, symbolAsked())) + '</p>');
  }
  function modelTest(t) { return W.modelTestLine(((t && t.honesty) || {}).rank_model, sec('switch_on').v); }

  /* ---- Today ---- */
  function marketClosed() { return S.mode !== 'sample' && W.marketClosed(S.real, nowIst()); }      // LA11-11; an open tab sees it too (screenKey)
  function renderTodayPlain(pf) {
    var T = sec('todays_list'), codes = noNewBuys(), t = shownList(), f = freshness(), g = sec('regime').v, rules = sec('sell_rules').v || {}, test = modelTest(t);
    var groups = S.holdings.length ? ownGroups(pf) : [], need = groups.filter(needsMe), all = groups.filter(function (x) { return x.unchecked === 'ALL'; }), part = groups.filter(function (x) { return x.unchecked === 'PART'; }), closed = marketClosed();
    var own = {}, ownV = {};
    groups.forEach(function (x) { if (x.type === 'STOCK') { own[x.id] = x; ownV[x.id] = x.verdict; } });
    withUnread(ownV, t);
    // D197: "To buy" = stocks he does not own and owned ones that say Buy; an owned stock never stands on the page twice
    var buy = (W.toBuyList(t, ownV) || {}).buy || [], asof = sec('data_asof').v;
    var first = W.todaySentence({ real: S.mode === 'sample' || !!S.real, list: !!t, status: t && t.status, buys: buy.length, codes: codes, blocked: !!t && t.buy_status === 'BLOCKED', news: newsMissing(t) ? 'MISSING' : 'READ', run_missing: !!f.runMissing,
      loaded: S.holdings.length > 0, stocks: groups.filter(function (x) { return x.type === 'STOCK'; }).length, need: need.length, unchecked: all.length, part: part.length, closed: closed,
      unread: notLoaded().length, unread_stocks: notLoadedStocks().length, asof: asof });
    el('h-today').textContent = first.text;
    var light = W.marketLight(g), asOfView = W.holdingsAsOfView(S.holdingsAsOf, todayIst());
    el('tdLight').innerHTML = '<p class="plight"><span class="light ' + light.colour + '" aria-hidden="true"></span>' + esc(light.text) + '</p>' + (S.filesOrigin === 'SAMPLE' ? '<p class="hint">Your stocks below are made-up samples. <a href="#/portfolio">Choose your own file</a></p>' :
      S.kept.file && S.filesOrigin === 'USER' && asOfView.state !== 'OK' ? '<p class="hint" id="tdOldFile">Your holdings file was brought from this device: ' + (S.holdingsAsOf ? 'it is of ' + esc(W.plainDate(S.holdingsAsOf)) : 'its date is not set; it was stored on ' + esc(W.plainDate(S.kept.file.stored))) + '. If you bought or sold since, <a href="#/portfolio">load a newer one</a>.</p>' : '');
    var share = W.shareForOne(S.box, boxMoney(), rules), order = W.todayHoldings(groups);
    // D222 (G392): every holding with its answer first - Sell and Sell some, then Buy, then the rest - and after them the new stocks to buy.
    // An owned stock that says Buy stands with the holdings, never twice (D197); the word stays "Buy".
    var mineBuy = buy.filter(function (r) { return own[r.symbol]; }), newBuy = buy.filter(function (r) { return !own[r.symbol]; });
    var inBuy = {};
    mineBuy.forEach(function (r) { inBuy[r.symbol] = 1; });
    var keep = order.buy.filter(function (x) { return !(x.type === 'STOCK' && inBuy[x.id]); }).concat(order.rest);      // a holding is never left out
    var buyRow = function (r) { return safeCall(function () { return buyPlainRow(t, r, rules, own[r.symbol], share); }, r.symbol); };
    var keepRow = function (x) {
      return plainRow('mine-' + x.type + '-' + x.id, x.name, plainChip(x.verdict), esc(x.reason),
        plainFacts([profitWords(x.money) + '.', x.rows.length > 1 ? x.rows.length + ' lots.' : '']) + (x.type === 'STOCK' ? '<p>' + stockLink(x.id, 'Check this stock') + '</p>' : ''));
    };
    var notes = function (on) { return !on ? '' : (test.met ? '' : '<p class="practice" id="tdPractice">' + esc(W.practiceText(test)) + '</p>') + (S.box === null ? '<p class="pmoney" id="tdMoney"><a href="#/portfolio">Add your Money for stocks</a> to see how much one stock may get.</p>' : newBuy.length ? '<p class="pmoney" id="tdMoney">' + esc(share.text) + '</p>' : '') + newNoteHtml(t, 'tdNewNote'); };
    var flagged = keep.filter(function (x) { return x.lead.x.v.codes.indexOf('RED_FLAG_SUSPECTED') >= 0; }), unchecked = uncheckedHtml(groups);
    drawKeep('tdAct', (groups.length ? '<h2 class="phead">Your stocks</h2>' +
        (order.need.length ? '<div class="pcard" id="tdNeed">' + order.need.map(needRow).join('') + '</div>' : '') +
        (mineBuy.length ? notes(!newBuy.length) + '<div class="pcard" id="tdMineBuy">' + mineBuy.map(buyRow).join('') + '</div>' : '') +
        (keep.length ? (flagged.length ? '<p class="hint" id="tdFlagged">Possible bad news on ' + flagged.map(function (x) { return esc(x.name); }).join(', ') + '.</p>' : '') + '<div class="pcard" id="tdKeep">' + keep.map(keepRow).join('') + '</div>' : '') +
        (unchecked ? '<div class="pcard" id="tdCheckCard">' + unchecked + '</div>' : '') : '') +
      (!S.holdings.length ? '<div class="pcard pload"><p>' + (unchecked ? 'I cannot see your stocks: not one row of your file is loaded.' : 'I cannot see your stocks: no holdings file is loaded in this tab.') + '</p><p><a class="btn" href="#/portfolio">Choose your holdings file</a></p></div>' + (unchecked ? '<div class="pcard" id="tdCheckCard">' + unchecked + '</div>' : '') : ''));
    el('tdAct').hidden = !el('tdAct').innerHTML;
    drawKeep('tdRest', (newBuy.length ? '<h2 class="phead">' + (closed ? 'On the Buy list until the market closed' : 'New stocks to buy') + '</h2>' + notes(true) + '<div class="pcard" id="tdBuy">' + newBuy.map(buyRow).join('') + '</div>' : '') + '<div class="pcard">' +
      '<p class="ptest" id="tdTest">' + esc(test.text) + ' <a href="#/performance">See the test</a></p>' +
      waitingHtml(t, T) + papersPlainHtml(W.todayStocks(groups, newBuy)) + '</div>');
  }
  function buyPlainRow(t, r, rules, mine, share) {
    var sm = stockModelAmount(), hc = helperCtx(t, r, rules, sm), top = rules.buy_top_n, ranked = (sec('model').v || {}).ranked_count, ca = Array.isArray(r.case_against) ? r.case_against : [], sk = Array.isArray(r.case_against_skipped) ? r.case_against_skipped : [];
    var room = mine && mine.facts.room, note = room ? 'You own it. ' + room.text.replace(/^It passes today's checks\. /, '') : '';      // D197: the rupees left for this one stock, not the general share
    var range = W.buyRange(W.gttNumbers(hc.prev_close, hc.live, null, rules.stop_loss_from_entry_pct, W.rowTickTable(r.nse_tick, todayIst()), W.rowTickNote(r.nse_tick, todayIst())), hc.prev_close);
    return plainRow('buy-' + r.symbol, r.name || r.symbol, '<span class="chips">' + plainChip('BUY') + (W.isNewRow(r) ? ' <span class="chip v-new">New</span>' : '') + '</span>', (isNum(r.rank) ? 'Number ' + esc(r.rank) + ' in the list' + (isNum(ranked) ? ' of ' + esc(ranked) + ' stocks' : '') + '.' : 'Its place in the list is not in the data.') + (note ? ' <b>' + esc(note) + '</b>' : ''),
      plainFacts([isNum(r.rank) && isNum(top) ? 'Place in the list: ' + esc(r.rank) + '. The first ' + esc(top) + ' are in the buy zone.' : ''].concat(W.strengthText(r.quality_pct, r.momentum_pct).map(esc)).concat([
        isNum(r.close) ? 'Price on ' + esc(W.plainDate(r.close_asof)) + ': <b>Rs ' + nf(r.close) + '</b>. It has moved since: look at the live price first.' : 'Price: not in the data.',
        range ? 'Buy only when your broker app shows a price between <b>Rs ' + nf(range.low) + '</b> and <b>Rs ' + nf(range.high) + '</b>. Lower: it fell more than ' + esc(range.down_pct) + '%, find out why first. Higher: too much has gone already.' +
          (isNum(hc.live) && hc.live > range.high ? ' <b>' + esc(hc.live_text) + ' That is above this range: wait until it is back in it.</b>' : '') : '',
        isNum(r.stop_reference) ? 'Sell again if it falls to <b>Rs ' + nf(r.stop_reference) + '</b>' + (isNum(rules.stop_loss_from_entry_pct) ? ' (' + esc(rules.stop_loss_from_entry_pct) + '% below the last close; what counts later is ' + esc(rules.stop_loss_from_entry_pct) + '% below the price you pay)' : '') + '.' : 'The price to sell again: not in the data.', room ? esc(note) : share.state === 'EMPTY' ? '' : esc(share.text)])) +
      (ca.length ? '<p><b>What speaks against it</b></p>' + plainFacts(ca.map(function (x) { return esc(x && x.text); })) :
        !Array.isArray(r.case_against) || W.caseAgainstFaultView(t) ? '<p><b>What speaks against it was not checked today.</b></p>' : '<p>None of the warnings that were checked speaks against it.</p>') +
      (sk.length ? '<p>' + esc(W.notCheckedText(sk)) + '</p>' : '') +
      '<details class="pline" data-k="buydeep-' + esc(r.symbol) + '"><summary>All details, sources and checks</summary><div class="pbody">' +
      rtable(TL_BUY_HEAD.slice(0, 7), [buyCells(t, r, rules, sm, hc)], 'todaystable') + '</div></details><p>' + stockLink(r.symbol, 'Check this stock') + '</p>');
  }
  function waitingHtml(t, T) {
    if (!t) return '<p class="ptest">' + esc(T.why || 'Today\'s list is not in the data.') + '</p>';
    var w = t.watch || [], day = noNewBuys().concat(t.buy_blocked_reasons || []), of = function (k) { return w.filter(function (r) { return W.waitGroup(r, day) === k; }); }, good = of('NOT_GOOD'), not = of('NOT_YET'), off = of('NO_BUYS');
    if (!w.length) return '';
    var list = function (rs) { return '<ul class="plist">' + rs.map(function (r) { return '<li><span class="pname">' + stockLink(r.symbol, r.name || r.symbol) + '</span><span class="preason">' + (isNum(r.rank) ? 'Number ' + esc(r.rank) + '. ' : '') + esc(W.waitReason(r)) + '</span></li>'; }).join('') + '</ul>'; };
    return plainLine('tdWait', '<b>Not on the Buy list:</b> ' + [off.length ? off.length + (off.length === 1 ? ' waits' : ' wait') + ' until buying is allowed again' : '', good.length ? good.length + ' not good enough' : '', not.length ? not.length + ' stopped by a rule' : ''].filter(Boolean).join(', '),
      // D196: every reason of every stock, in plain words. A check that could not be made is named on a Buy row and in the full list
      (good.length ? '<p><b>Not good enough</b></p><p>These pass every rule, but something speaks against them. A Buy has no "but".</p><ul class="plist" id="tdNotGood">' + good.map(function (r) {
        return '<li><span class="pname">' + stockLink(r.symbol, r.name || r.symbol) + '</span><span class="preason">' + (isNum(r.rank) ? 'Number ' + esc(r.rank) + '. ' : '') + esc(W.notGoodReasons(r).join(' ')) + '</span></li>';
      }).join('') + '</ul>' : '') +
      (off.length ? '<p>No reason of their own stops these, but buying is stopped for every stock today.</p>' + list(off) : '') + (not.length ? '<p><b>Stopped by a rule</b></p>' + list(not) : ''));
  }
  // D222 (G392): the papers' views on exactly the stocks of Today - stocks = W.todayStocks(holdings, new stocks to buy)
  function papersPlainHtml(stocks) {
    var np = sec('newspapers').v, sn = sec('stock_news').v, syms = (sn && sn.symbols) || {}, li = [];
    stocks.forEach(function (g) {
      var r = syms[g.id];
      if (!r) return;
      (r.company_news || []).forEach(function (x) { li.push('<li><b>' + esc(g.name) + '</b>: ' + esc(x.summary || '') + ' ' + cite(x) + '</li>'); });
      (r.expert_calls || []).forEach(function (c) { li.push('<li><b>' + esc(g.name) + '</b>: an expert says ' + esc(String(c.call || c.action || 'something').toLowerCase()) + '. ' + esc(c.summary || '') + ' ' + cite(c) + '</li>'); });
    });
    return plainLine('tdPapers', '<b>What did the papers say?</b>', '<p>' + esc(W.papersPlain(np && np.papers)) + '</p>' + (li.length ? '<ul class="pfacts">' + li.join('') + '</ul>' :
      '<p>' + (!sn ? 'The news on single stocks is not in today\'s data.' : !stocks.length ? 'Load your holdings file to see the news on your own stocks.' : 'Nothing about ' + (S.holdings.length ? 'your stocks or the new stocks to buy' : 'the new stocks to buy') + ' in the papers of the last days.') + '</p>' +
      (!S.holdings.length && stocks.length ? '<p>Load your holdings file to see the news on your own stocks too.</p>' : '')) + '<p><a href="#/experts">All news and experts</a></p>');
  }

  /* ---- My money ---- */
  function filesLine() {
    if (!S.holdings.length) return 'Choose your holdings file';
    var v = W.holdingsAsOfView(S.holdingsAsOf, todayIst());
    return (S.filesOrigin === 'SAMPLE' ? 'Sample file: ' : 'Your file: ') + S.holdings.length + ' holdings' + (S.filesOrigin === 'SAMPLE' ? ' (not yours)' : v.state === 'OK' ? ' of ' + W.plainDate(S.holdingsAsOf) : S.holdingsAsOf ? ' of ' + W.plainDate(S.holdingsAsOf) + ', check the date' : ', date not set') + (S.kept.file && S.own ? ', remembered' : '') + '. Change';
  }
  // The file part stands first and open while nothing is loaded; once a file is in, it is one line under the plain part.
  function placeFiles() {
    var box = el('filesBox'), loaded = S.holdings.length > 0, at = el(loaded ? 'filesLow' : 'filesTop');
    el('filesLine').textContent = filesLine();
    if (box.parentNode === at) return;
    at.appendChild(box); box.open = !loaded;
  }
  function renderMoneyPlain(pf) {
    placeFiles();
    if (!S.holdings.length) { el('mmPlain').innerHTML = uncheckedHtml([]); el('mmPlain').hidden = !notLoaded().length; return; }
    el('mmPlain').hidden = false;
    var tot = pf.tot, groups = ownGroups(pf), need = groups.filter(needsMe), says = groups.filter(function (g) { return g.verdict === 'BUY'; }), rest = says.concat(groups.filter(function (g) { return !needsMe(g) && g.verdict !== 'BUY'; }).sort(function (a, b) { return b.money.value - a.money.value; }));
    var row = function (g) {
      return plainRow('own-' + g.type + '-' + g.id, g.name, plainChip(g.verdict), '<b>' + inr(g.money.value) + '</b>' + (g.money.unpriced ? ' <small>(what you paid; no price)</small>' : '') + (g.money.pct === null ? '' : ' <span class="' + sgn(g.money.pct) + '">' + (g.money.pct < 0 ? '-' : '+') + nf(Math.abs(g.money.pct), 1) + '%</span>'),
        '<p>' + esc(g.reason) + '</p>' + plainFacts([profitWords(g.money) + '.', esc(W.weightWords(g.facts.weight_pct, tot)), g.rows.length > 1 ? g.rows.length + ' lots.' : '']) + (g.type === 'STOCK' ? '<p>' + stockLink(g.id, 'Check this stock') + '</p>' : ''));
    };
    var show = Math.max(0, 5 - need.length), shown = need.concat(rest.slice(0, show)), more = rest.slice(show);
    var left = tot.unpriced_count + tot.basis_check_count;
    drawKeep('mmPlain', '<p class="bigmoney" id="mmTotal">' + inr(tot.total) + '</p>' +
      '<p class="pprofit" id="mmProfit">' + (tot.pnl_pct === null ? 'Profit: not known, because no holding has a usable price.' : (tot.pnl < 0 ? 'Loss ' : 'Profit ') + '<b class="' + sgn(tot.pnl) + '">' + inr(Math.abs(tot.pnl)) + '</b> (' + (tot.pnl < 0 ? '-' : '+') + nf(Math.abs(tot.pnl_pct), 1) + '%)' + (left ? ', without ' + left + ' holding' + (left === 1 ? '' : 's') + ' that could not be worked out' : '')) + '</p>' +
      '<p class="pdateline" id="mmDate">' + esc(W.priceDateLine(pf.items.map(function (it) { return it.asof; }))) + '</p>' +
      '<p class="pearn" id="mmEarn"></p>' + (S.filesOrigin === 'SAMPLE' ? '<p class="hint">These are made-up sample holdings, not yours.</p>' : '') +
      '<div class="pcols"><div><div class="pcard" id="mmRows">' + shown.map(row).join('') + (more.length ? '<details class="pline" data-k="mmMore" id="mmMore"><summary><b>' + more.length + ' more holding' + (more.length === 1 ? '' : 's') + '</b></summary>' + more.map(row).join('') + '</details>' : '') + '</div></div>' +
      '<div><div class="pcard">' + uncheckedHtml(groups) + '<p class="ptest" id="mmGoal">' + esc(W.goalLine(pf.items.map(function (it) { return it.goal; }))) + '</p></div></div></div>');
  }

  /* ---- Check a stock ---- */
  function renderStockFind() {
    var q = el('stockFind').value.trim(), list = watchRows().rows.map(function (r) { return { symbol: r.w.symbol, name: r.w.name || '' }; });
    S.holdings.forEach(function (h) { if (h.type === 'STOCK' && !list.some(function (x) { return x.symbol === h.id; })) list.push({ symbol: h.id, name: h.name || '' }); });
    var hits = W.findStocks(list, q, 8), near = !hits.length && q ? W.similarStocks(list, q, 8) : [];      // D224: a wrong spelling brings similar names
    el('stockFound').innerHTML = hits.concat(near).map(function (x) { return '<button type="button" class="fitem" data-sym="' + esc(x.symbol) + '"><b>' + esc(x.name || x.symbol) + '</b> <small>' + esc(x.symbol) + '</small></button>'; }).join('');
    el('stockFoundNote').textContent = !q ? '' : hits.length ? (hits.length === 1 ? '1 stock found.' : hits.length + ' stocks found. Choose one.') :
      near.length ? 'No stock is spelled "' + q + '". ' + (near.length === 1 ? 'A similar name:' : 'Similar names:') : '"' + q + '" is not among the stocks this site follows, so it cannot say if it is strong or weak.';
    return W.enterStock(list, q);
  }
  function chooseStock(sym) {
    el('stockFind').value = '';
    if (location.hash === '#/stock/' + encodeURIComponent(sym)) { S.stock = sym; renderPage('stock'); } else go('stock/' + encodeURIComponent(sym));
  }
  // audit 1 (P11-3): "You do not own it" only when every row of his own file is loaded
  function notOwnedHtml(sym, name) {
    var n = notLoaded().length, say = function (t) { return '<p class="ptest" id="stNotOwned">' + esc(t) + '</p>'; };
    if (unreadRow(sym, name)) return say('You own it, but its row in your file is not loaded, so no rule was checked for it.');
    if (!S.holdings.length && !n) return '';
    if (S.filesOrigin === 'SAMPLE') return say('The holdings in this tab are made-up samples, so the site does not know if you own it.');
    return say(n ? 'It is not among your holdings that are loaded, but ' + n + ' row' + (n === 1 ? '' : 's') + ' of your file ' + (n === 1 ? 'is' : 'are') + ' not loaded.' : 'You do not own it.');
  }
  function renderStockPlain() {
    var sym = S.stock;
    renderStockFind();
    el('stockDetails').hidden = !sym;
    if (!sym) { el('stockPlain').innerHTML = ''; return; }
    var f = findRow(sym), row = f && f.w, a = W.stockAnswer(row), c = (row && row.components) || {}, asof = sec('data_asof').v;
    var mine = S.holdings.length ? ownGroups(computePortfolio()).filter(function (g) { return g.id === sym && g.type === 'STOCK'; })[0] : null;
    var name = (row && row.name) || (mine && mine.name) || sym, hist = findHistory(sym);
    var bad = W.badNewsLine((sec('red_flags').v || []).filter(function (x) { return x && x.symbol === sym; }), W.checkInputs(f && f.o === 'SAMPLE' ? S.sample : currentDoc(), sym), { listed: !!row, named: row ? [] : namedFlags(sym, name) });
    drawKeep('stockPlain', '<h2 class="pstock"><span id="stName">' + esc(name) + '</span> <span class="psym" id="stSym">' + esc(W.symbolText(sym, !!row)) + '</span></h2><p class="panswer" id="stAnswer"><b>' + esc(a.word) + '</b> ' + esc(a.text) + '</p>' +
      (row ? '<p class="pdateline" id="stDate">' + esc(W.priceDateLine([row.asof || asof])) + (freshness().stale ? ' This list is old.' : '') + (f.o === 'SAMPLE' ? ' Made-up sample.' : '') + '</p>' : '') +
      '<div class="pcard">' + (mine ? '<div class="pown" id="stOwn"><span class="pname">You own it</span>' + plainChip(mine.verdict) + '<span class="preason">' + profitWords(mine.money) + '. ' + esc(mine.reason) + '</span></div>' : notOwnedHtml(sym, name)) +
      '<p class="ptest bn-' + esc(bad.level.toLowerCase()) + '" id="stNews">' + esc(bad.text) + '</p>' +
      (row ? plainLine('stWhy', isNum(row.rank) ? 'Why number ' + esc(row.rank) + '?' : 'Why no number?', plainFacts(W.strengthText(c.quality_pct, c.momentum_pct).map(esc).concat([
        ownQuality() ? 'The list is half quality (our own score from profit, a weak year and debt) and half price rise.' : 'The list is half quality (how many of NSE\'s own quality lists the stock is in) and half price rise.'],
        W.qualityFacts(c).slice(1).map(function (x) { return esc(x[0] + ': ' + x[1] + (x[2] ? ' (' + x[2] + ')' : '') + '.'); }))) +
        ((row.reasons || []).length ? '<p><b' + tm('decision') + '>Checks that failed</b>: ' + codeChips(row.reasons) + '</p>' : '')) : '') +
      (row ? plainLine('stChart', 'Price chart', chartHtml(hist.h, sym, (c.price || {}).ema200)) : '') + '</div>');
  }

  /* ---- More ---- */
  function renderMore() {
    var t = sec('todays_list').v, test = modelTest(t), f = freshness(), asof = sec('data_asof').v;
    var result = { NOT_PASSED: 'Not yet: the model has not passed its test.', PASSED: 'Yes: it has passed its test and its start checks.', PASSED_NOT_STARTED: 'Not yet: its test on old prices is passed, its start checks are not.', UNKNOWN: 'Not known: no clear test result in today\'s data.' }[test.state];
    el('moreLinks').innerHTML = [['experts', 'News and experts', 'What the papers and the experts said.'], ['rankings', 'All stocks', 'The whole ranking, strongest first.'],
      ['performance', 'Is the model good enough?', result], ['algo', 'Algo Lab', 'Research only, nothing to act on.'], ['learn', 'Learn', 'How the site works, in short lessons.']].map(function (x) {
      return '<a class="linerow" href="#/' + x[0] + '"><b>' + esc(x[1]) + '</b><small>' + esc(x[2]) + '</small></a>';
    }).join('');
    el('moreNotes').innerHTML = S.techHtml || '';
    el('moreDataLine').textContent = f.sampleOnly ? 'Showing made-up sample data.' : !S.real ? 'The real data did not load.' : (f.stale ? 'Old data: prices of ' : 'Up to date: prices of ') + W.plainDate(asof) + '.';
    el('moreStatus').innerHTML = '<p>' + esc(S.stripText || '') + '</p>';
    el('moreFresh').innerHTML = freshnessHtml();
  }

  /* ---------- LEARN (glossary list) ---------- */
  function renderGlossary() {
    var terms = HELP.terms(), keys = Object.keys(terms).sort(function (a, b) { return terms[a].title.localeCompare(terms[b].title); });
    var q = el('glossSearch').value.trim().toLowerCase();
    var shown = keys.filter(function (k) { var t = terms[k]; return !q || (t.title + ' ' + t.plain + ' ' + k).toLowerCase().indexOf(q) >= 0; });
    el('glossCount').textContent = keys.length + ' terms';
    el('glossList').innerHTML = shown.map(function (k) { return '<div class="gitem"><dt><span' + tm(k) + '>' + esc(terms[k].title) + '</span></dt><dd>' + esc(terms[k].plain) + '</dd></div>'; }).join('') || '<p class="empty">No term matches.</p>';
  }

  /* ---------- routing ---------- */
  function route() {
    if (S.boxTyping) applyMoney();                     // an amount typed but not confirmed is not lost when you go to another page
    var h = location.hash.replace(/^#\/?/, '').split('/');
    var page = PAGES.some(function (p) { return p[0] === h[0]; }) ? h[0] : 'today';
    if (page === 'stock' && h[1]) {
      // a hand-typed or broken link such as #/stock/% must not throw (WEB-21)
      try { S.stock = decodeURIComponent(h[1]); } catch (e) { S.stock = h[1]; }
    } else if (page === 'stock') S.stock = null;        // D224 (G394): the page opens empty, never with the stock of the last visit
    S.page = page;
    Array.prototype.forEach.call(document.querySelectorAll('.page'), function (p) { p.classList.toggle('active', p.id === 'page-' + page); });
    Array.prototype.forEach.call(document.querySelectorAll('[data-go]'), function (b) {
      var go1 = b.getAttribute('data-go'), on = go1 === (MENU_OF[page] || page); b.classList.toggle('active', on);
      if (on) b.setAttribute('aria-current', go1 === page ? 'page' : 'true'); else b.removeAttribute('aria-current');
    });
    var title = function (k) { return PAGES.filter(function (p) { return p[0] === k; })[0][1]; };
    el('crumb').innerHTML = (MENU_OF[page] ? '<a href="#/' + MENU_OF[page] + '">' + esc(title(MENU_OF[page])) + '</a> &rsaquo; ' : '') + esc(title(page));
    document.title = title(page) + ' - MarketMind v4';
    renderPage(page);
    if (page === 'learn' && h[1]) {
      var a = document.getElementById(h[1]);
      if (a) { a.setAttribute('tabindex', '-1'); a.scrollIntoView(); a.focus({ preventScroll: true }); a.classList.add('flash'); }
    } else window.scrollTo(0, 0);
  }
  function renderPage(page) {
    try {
      renderBanners();
      document.querySelectorAll('[data-quality]').forEach(function (x) { x.hidden = (x.getAttribute('data-quality') === 'own_score') !== ownQuality(); });      // Batch 7: the help speaks of the quality half in use
      ({ today: renderToday, portfolio: renderPortfolio, planner: renderPlanner, rankings: renderRankings, algo: renderAlgo, stock: renderStock,
        experts: renderExperts, performance: renderPerformance, learn: renderGlossary, more: renderMore })[page]();
      renderAsOf();
    } catch (err) {
      el('banners').insertAdjacentHTML('beforeend', '<div class="banner red" role="alert">Page error: ' + esc(err.message) + '</div>');
      throw err;
    }
  }
  function go(page) { location.hash = '#/' + page; }

  /* ========== MEMORY (D194, D198 (5)): the only lines of this site that touch the browser's storage ==========
   * Exactly two entries, only in this browser, only after Jay switched it on: his own holdings file and "Money for stocks".
   * Never the profile, the journal, a fund file or a SAMPLE file. Nothing here is sent anywhere. A blocked or full storage gives
   * false, never an error. The entries are checked by wealth_core.js (readFileEntry, readMoney) before they are used. */
  var KEEP = (function () {
    var KEYS = { file: 'marketmind.holdings', money: 'marketmind.money' };
    return {
      read: function (k) { try { return { ok: true, raw: window.localStorage.getItem(KEYS[k]) }; } catch (e) { return { ok: false, raw: null }; } },
      write: function (k, entry) { try { window.localStorage.setItem(KEYS[k], JSON.stringify(entry)); return true; } catch (e) { return false; } },
      remove: function (k) { try { window.localStorage.removeItem(KEYS[k]); return true; } catch (e) { return false; } },
      onCleared: function (cb) { window.addEventListener('storage', function (e) { if (e.key === null || (e.key === KEYS.money && e.newValue === null)) cb(); }); }     // another tab pressed "Clear both"
    };
  })();
  /* ========== END OF MEMORY ========== */
  function say(text, bad) { S.memNote = { text: text, bad: !!bad }; }
  var BLOCKED_TEXT = 'This browser does not let the site remember anything (its storage is blocked or full). Everything works as before, in this tab only.';
  function saveMoney() {
    if (!S.remember) return true;
    var ok = KEEP.write('money', W.keepMoney(S.box, S.boxDate));
    if (ok) { S.kept.money = { amount: S.box, typed: S.boxDate }; return true; }
    KEEP.remove('money'); S.kept.money = null;                       // an old amount must not come back as if it were the new one
    say('Your Money for stocks could not be stored on this device (its storage is blocked or full), so it is not remembered.', true);
    return false;
  }
  function saveFile() {
    if (!S.remember || !S.own || S.filesOrigin !== 'USER' || !S.holdings.length) return true;
    var f = Object.assign({}, S.own, { asof: S.holdingsAsOf, stored: todayIst() });
    if (KEEP.write('file', W.keepFile(f))) { S.kept.file = { name: f.name, asof: f.asof, stored: f.stored }; return true; }
    KEEP.remove('file'); S.kept.file = null;
    say('Your holdings file could not be stored on this device (its storage is blocked or full), so it is not remembered.', true);
    return false;
  }
  function setRemember(on) {
    S.memNote = null;
    if (!on) { removeKept('Switched off: both copies are removed from this device. What you see stays in this tab until you close it.'); return; }
    S.remember = true;
    if (!saveMoney()) { S.remember = false; KEEP.remove('file'); say(BLOCKED_TEXT, true); return; }
    saveFile();
  }
  function removeKept(text) {
    var a = KEEP.remove('file'), b = KEEP.remove('money');
    S.remember = !(a && b);
    if (a && b) { S.kept = { file: null, money: null }; say(text, false); } else say('The copies could not be removed: this browser blocks the storage. Clear the data of this site in the settings of your browser.', true);
  }
  function clearKept() {
    dropFileTurns(); el('brokerImport').innerHTML = ''; S.brokerCsv = null;        // audit 1 (P11-11): also a file that is nothing but open questions
    if (S.filesOrigin !== 'SAMPLE') { S.holdings = []; S.holdErrors = []; S.holdSkipped = []; S.holdNotRead = []; S.filesOrigin = null; S.holdingsAsOf = null; el('holdingsAsOf').value = ''; status('', false, 'h'); }
    S.own = null; S.openRows = null; S.hadFile = false; S.box = null; S.boxDate = null; S.boxErr = ''; S.boxTyping = false; S.askMoney = false; el('moneyInput').value = '';
    removeKept('Cleared: your holdings file and your Money for stocks are gone from this device and from this page.');
  }
  // At the start of the page: bring both back. An entry that cannot be read, or has another shape, is named and not used.
  function restoreKept() {
    var f = KEEP.read('file'), m = KEEP.read('money'), bad = [];
    if (!f.ok || !m.ok) { say(BLOCKED_TEXT, true); return; }
    if (f.raw === null && m.raw === null) return;
    S.remember = true;
    var em = m.raw === null ? null : W.readMoney(m.raw), ef = f.raw === null ? null : W.readFileEntry(f.raw);
    if (em) { S.box = em.amount; S.boxDate = em.typed; S.kept.money = em; el('moneyInput').value = em.amount === null ? '' : em.amount.toLocaleString('en-IN'); }
    else if (m.raw !== null) bad.push('Your Money for stocks could not be read, so it is not used: type it again.');
    if (ef) {
      setHoldings(ef.text, 'USER');
      if (S.holdings.length) {
        S.holdSkipped = S.holdSkipped.concat(ef.skipped); S.holdNotRead = S.holdNotRead.concat(ef.not_read);
        S.holdingsAsOf = ef.asof; el('holdingsAsOf').value = ef.asof || '';
        S.own = { text: ef.text, name: ef.name, skipped: ef.skipped, not_read: ef.not_read }; S.hadFile = true; S.kept.file = ef;
        status(S.holdings.length + ' holdings brought back from this device.', false, 'h');
      } else { S.filesOrigin = null; S.holdNotRead = []; S.holdSkipped = []; S.holdErrors = []; status('', false, 'h'); ef = null; }
    }
    if (!ef && f.raw !== null) bad.push('Your holdings file could not be read, so it is not used: load it again.');
    if (bad.length) say('Something remembered on this device is broken. ' + bad.join(' '), true);
    else say('Brought back from this device.', false);
  }
  // The box: an amount that cannot be read is refused with the reason; the amount before it stays in use.
  function applyMoney() {
    var r = W.parseMoney(el('moneyInput').value);
    S.boxTyping = false; S.memNote = null;
    if (!r.ok) { S.boxErr = r.text + (S.box === null ? '' : ' Until then ' + inr(S.box) + ' stays in use.'); return; }
    S.boxErr = ''; S.box = r.value; S.boxDate = r.value === null ? null : todayIst(); S.askMoney = false;
    el('moneyInput').value = r.value === null ? '' : r.value.toLocaleString('en-IN');
    saveMoney();
  }
  function boxMoney() { return W.moneyLeft(S.box, W.heldStockCost(S.holdings, notLoadedStocks()), symbolAsked()); }
  function renderMoneyBox() {
    var rules = sec('sell_rules').v || {}, m = boxMoney(), cap = stockModelAmount(), k = S.kept, note = S.memNote;
    el('moneyInput').setAttribute('aria-invalid', S.boxErr ? 'true' : 'false');
    el('moneyNote').innerHTML = (S.boxErr ? '<p class="bad">' + esc(S.boxErr) + '</p>' : '') + (S.box === null ? '<p>' + esc(m.text) + '</p>' :
      '<p id="moneyLeft"' + (m.state === 'OK' ? '' : ' class="warntxt"') + '><b>' + esc(m.text) + '</b></p><p id="moneyShare">' + esc(W.shareForOne(S.box, m, rules).text) + '</p>' + (S.filesOrigin === 'SAMPLE' ? '<p class="hint">Worked out with the made-up sample holdings, not yours.</p>' : '') +
        (cap.note ? '<p class="hint" id="moneyWins">' + esc(S.profileOrigin === 'SAMPLE' ? cap.note.replace('Your profile file', 'The SAMPLE profile') : cap.note) + '</p>' : ''));
    el('moneyAsk').innerHTML = S.askMoney && S.box !== null ? '<div class="askbox" role="alert"><p><b>Is your Money for stocks still right?</b> You loaded another holdings file. The box says ' + inr(S.box) + ', typed on ' + esc(W.plainDate(S.boxDate)) + '.</p><p class="btnrow"><button type="button" class="btn" data-ask="yes">Yes</button> <button type="button" class="btn ghost" data-ask="change">Change</button></p></div>' : '';
    el('rememberSwitch').checked = S.remember;
    var lines = [];
    if (k.money && k.money.amount !== null) lines.push('Money for stocks: ' + inr(k.money.amount) + ', typed on ' + W.plainDate(k.money.typed) + '.');
    if (k.file) lines.push('Holdings file: ' + k.file.name + (k.file.asof ? ', holdings of ' + W.plainDate(k.file.asof) : ', date of the holdings not set') + ', stored on ' + W.plainDate(k.file.stored) + '.');
    el('rememberNote').innerHTML = (note ? '<p class="' + (note.bad ? 'bad' : 'good') + '" id="rememberSaid">' + esc(note.text) + '</p>' : '') +
      (S.remember ? (lines.length ? '<p><b>Remembered on this device:</b></p><ul class="pfacts" id="rememberKept">' + lines.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '<p>Switched on. ' + (note && note.bad ? 'Nothing usable is stored yet.' : 'Nothing to remember yet: type an amount or load your file.') + '</p>') : '<p>Off: nothing is stored. Closing the tab forgets your file and this amount.</p>');
    el('rememberClear').hidden = !S.remember;
  }
  /* ---------- private files (FileReader only) ---------- */
  function readFile(input, cb) {
    var f = input.files && input.files[0];
    if (!f) return;
    var r = new FileReader();
    r.onload = function () { cb(String(r.result), f.name); input.value = ''; };
    r.onerror = function () { status('Could not read ' + f.name, true); };
    r.readAsText(f);
  }
  var MSG = { h: '', p: '', bad: false };
  function status(msg, bad, which) {
    if (which === 'h') MSG.h = msg; else if (which === 'p') MSG.p = msg; else { MSG.h = msg; MSG.p = ''; }
    MSG.bad = !!bad;
    var html = [MSG.h, MSG.p].filter(Boolean).map(function (m) { return '<p class="' + (MSG.bad ? 'bad' : 'good') + '">' + esc(m) + '</p>'; }).join('');
    ['loadStatus', 'loadStatus2'].forEach(function (id) { el(id).innerHTML = html; });
  }
  // 09-5: filesOrigin = where the holdings came from, profileOrigin = where the profile came from (USER | SAMPLE). A file of
  // your own never works with a fictional one: loading it removes the other file when that one is SAMPLE.
  function setHoldings(text, origin, fromBroker) {
    var r = W.parseHoldingsCsv(text, todayIst());
    if (origin === 'USER' && S.profileOrigin === 'SAMPLE') { S.profile = null; S.profileOrigin = null; status('The SAMPLE profile was removed. Load your own user_profile.json to see tax, planner and BUY sizes.', false, 'p'); }
    if (!fromBroker) S.openRows = null;
    if (!fromBroker && el('brokerImport')) { S.brokerCsv = null; el('brokerImport').innerHTML = ''; }   // PF-2: a new holdings file replaces the import
    S.holdings = r.rows; S.holdErrors = r.errors; S.holdSkipped = W.skippedHoldings(r); S.holdNotRead = W.skippedHoldings(r, true); S.filesOrigin = origin; followSymbols();
    status(r.rows.length + ' holdings loaded' + (origin === 'SAMPLE' ? ' (SAMPLE, fictional)' + (S.kept.file ? '. Your own file stays remembered on this device: reload the page to see it again' : '') : ' from your file' + (S.remember ? '' : ', in this tab only')) + (r.errors.length ? '; ' + r.errors.length + ' row(s) skipped' : '') + '.' +
      (origin === 'SAMPLE' ? '' : ' Now set the date of this file (holdings as-of) below the file picker.'), r.errors.length > 0 && !r.rows.length, 'h');
    S.holdingsAsOf = null; if (el('holdingsAsOf')) el('holdingsAsOf').value = '';
    if (origin !== 'USER') S.own = null;
  }
  // UI-2: a holdings file of your own is in. A different file than the one before asks once if the box is still right (D194 (4)).
  // extra = {skipped, not_read}: the rows of a broker export that did not come in: they belong to the file, or a restored file would
  // look complete. again = the same choice of files read once more, with a symbol he named: no other file (audit #4 D17).
  function ownFileLoaded(text, name, extra, again) {
    S.memNote = null;
    if (!S.holdings.length) { S.own = null; if (S.kept.file) say('This file has no holding that can be read, so the copy on this device was not changed.', true); return; }
    var was = again || { own: S.own, had: S.hadFile, loaded: false }, other = was.had && S.box !== null && !(was.own && was.own.text === text);      // the same file again is no newer file
    S.askMoney = was.loaded ? S.askMoney && other : S.askMoney || other;
    S.hadFile = true;
    S.own = { text: text, name: name || 'holdings.csv', skipped: extra ? extra.skipped : [], not_read: extra ? extra.not_read : [] };
    saveFile();
  }
  // PF-2 (G080), D212: Jay's Groww files as Groww gives them - the stocks report and the mutual-fund report, xlsx or csv, one or both
  // at once - are read here in his browser (assets/groww.js) and become holdings.csv rows. The public lists (ISIN -> NSE symbol,
  // data/nse_closes.json, data/fund_navs.json) are the whole market: fetched with no detail of his. What is not certain is asked,
  // never guessed. Any other broker's table saved as CSV still goes the older way (W.importBrokerHoldings).
  var BROKER_FILE_MAX_BYTES = 5000000;
  var BROKER_REASON_WORDS = { ISIN_NOT_IN_MAP: 'ISIN not in the Nifty 500 list - add the NSE symbol yourself',
    MAP_NOT_LOADED: 'the ISIN list did not load - add the NSE symbol yourself, or try again',
    SYMBOL_ISIN_DIFFER: 'the symbol and the ISIN point to different stocks - check which is right',
    NO_ID: 'no NSE symbol, ISIN or AMFI scheme code the site can read' };
  function loadIsinMap() { return getJson('data/isin_map.json').then(function (d) { return d && d.schema === 'isin-map-1' && d.map ? d.map : null; }, function () { return null; }); }
  // D212: the two public price files, fetched once, only when they are needed. A file that is not there yet = null (as before D212).
  // A file that does not load leaves the one before in use: outsideRow and fundNav give no price that is older than 10 days.
  function ownPrices() {
    if (S.ownPricesP) return S.ownPricesP;
    S.ownPricesBusy = true; S.ownPricesDay = todayIst();
    S.ownPricesP = Promise.all([getJson('data/nse_closes.json').catch(function () { return null; }), getJson('data/fund_navs.json').catch(function () { return null; })])
      .then(function (x) { S.closes = G.closesOk(x[0]) ? x[0] : S.closes || null; S.funds = G.fundsOk(x[1]) ? x[1] : S.funds || null; S.ownPricesOk = G.closesOk(x[0]) && G.fundsOk(x[1]); S.ownPricesBusy = false; followSymbols(); });
    return S.ownPricesP;
  }
  // LA06-5: a share of his own file that got a new symbol is shown, priced and checked under the new one; the file itself is not changed.
  // A symbol without a row in the list makes the page read nse_closes.json (needOwnPrices), which names the changes.
  function followSymbols() { if (S.filesOrigin === 'USER') S.holdings.forEach(function (h) { if (h.type === 'STOCK') h.id = G.symbolNow(S.closes, h.id); }); }
  // audit #4 D10: a new day, or a file that did not load, is asked for again: with every read of the live list, and when he loads a file
  function askOwnPricesAgain() { if (S.ownPricesP && !S.ownPricesBusy && (!S.ownPricesOk || S.ownPricesDay !== todayIst())) S.ownPricesP = null; }
  // his own file holds a share or fund that latest.json has no price for: fetch the two files, then draw again
  function needOwnPrices() {
    if (S.ownPricesP || S.filesOrigin !== 'USER' || !useReal()) return;
    var c = S.closes, f = S.funds;
    if (S.holdings.some(function (h) { return h.type === 'STOCK' ? !findRow(h.id) : !findNav(h.id); })) ownPrices().then(function () { if (S.closes !== c || S.funds !== f) { var y = window.scrollY; renderPage(S.page); window.scrollTo(0, y); } });
  }
  var FILE_ERROR_WORDS = { NOT_XLSX: 'this is no xlsx or csv file', XLSX_PASSWORD: 'the file has a password: save it without one', XLSX_TOO_LARGE: 'the file is too large (a Groww report is a few kB)', XLSX_DAMAGED: 'the file is damaged: download it again',
    XLSX_BROWSER_TOO_OLD: 'this browser cannot open xlsx files: save the file as CSV, or update the browser' };
  // -> Promise of {name, text (csv only), sheets: [{name, rows}], error}
  function readAnyFile(f) {
    return new Promise(function (done) {
      if (f.size > BROKER_FILE_MAX_BYTES) { done({ name: f.name, sheets: [], error: 'larger than 5 MB: not read (a Groww report is a few kB)' }); return; }
      var r = new FileReader();
      r.onerror = function () { done({ name: f.name, sheets: [], error: 'could not be read' }); };
      r.onload = function () {
        try { read(); } catch (e) { done({ name: f.name, sheets: [], error: FILE_ERROR_WORDS[e && e.message] || FILE_ERROR_WORDS.XLSX_DAMAGED }); }      // audit #4 D3: an answer, always
      };
      var read = function () {
        var b = new Uint8Array(r.result), zip = b[0] === 0x50 && b[1] === 0x4b;
        if (zip) { G.readXlsx(r.result).then(function (s) { done({ name: f.name, sheets: s, error: null }); }, function (e) { done({ name: f.name, sheets: [], error: FILE_ERROR_WORDS[e.message] || FILE_ERROR_WORDS.XLSX_DAMAGED }); }); return; }
        if (b[0] === 0xd0 && b[1] === 0xcf) { done({ name: f.name, sheets: [], error: 'an old xls file or one with a password: save it as xlsx or csv' }); return; }
        var t = new TextDecoder().decode(b), rows = W.csvRows(t);
        done({ name: f.name, text: t, sheets: rows.errors.length ? [] : [{ name: '', rows: rows.rows }], error: rows.errors.length ? rows.errors.join('; ') : null });
      };
      r.readAsArrayBuffer(f);
    });
  }
  function isHoldingsCsv(x) { var c = x.sheets.length === 1 && x.sheets[0].rows[0] ? x.sheets[0].rows[0].cells.map(function (h) { return h.toLowerCase(); }) : []; return x.text !== undefined && c.indexOf('type') >= 0 && c.indexOf('id') >= 0; }
  // Audit 1, P11-8: files chosen one after the other come in in that order, also when the first one waits for the network: the second one
  // waits for it (his stocks report, then his funds report: both count). What replaces everything (a holdings.csv, the SAMPLE files,
  // "Forget", "Clear both") lets every choice before it go: S.filesFrom is the first turn that still counts.
  var READING = '<p class="hint" id="filesReading">Reading your file ...</p>';
  function fileTurn() { S.filesTurn = (S.filesTurn || 0) + 1; return S.filesTurn; }
  function inTurn(turn) { return turn >= (S.filesFrom || 0); }
  function dropFileTurns() { S.filesFrom = fileTurn() + 1; S.filesP = null; S.pending = null; }
  // every way to load files comes here: his own holdings.csv, Groww's two reports (one or both), or another broker's table
  function loadFiles(list) {
    var box = el('brokerImport'), files = Array.prototype.slice.call(list || []);
    if (!files.length) return Promise.resolve();
    var turn = S.filesAsked = fileTurn(), before = S.filesP, high = askSide('high');       // G400: no answer on his stocks without their highest prices
    box.innerHTML = READING;                         // P11-6
    S.filesP = Promise.all(files.map(readAnyFile)).then(function (xs) { return high.then(function () { return xs; }); }).then(function (xs) {
      if (!inTurn(turn)) return null;
      if (xs.length === 1 && !xs[0].error && isHoldingsCsv(xs[0])) { S.filesFrom = turn; setHoldings(xs[0].text, 'USER'); ownFileLoaded(xs[0].text, xs[0].name); renderPage(S.page); return null; }
      askOwnPricesAgain();
      return Promise.all([loadIsinMap(), ownPrices(), before]).then(function (m) {
        if (!inTurn(turn)) return;
        // was = what was in use before this choice of files: every reading of them starts from it (audit #4 D2, D17)
        var user = S.filesOrigin === 'USER';
        S.pending = { files: xs, map: m[0], symbols: {}, was: { own: user ? S.own : null, asof: user ? S.holdingsAsOf : null, had: S.hadFile, open: S.openRows, loaded: false, dated: false } };
        var g = readPending();
        if (!g.length && xs.length === 1 && !xs[0].error && xs[0].text !== undefined) { S.pending = null; showBrokerImport(W.importBrokerHoldings(xs[0].text, { isinMap: m[0] }), xs[0].name); return; }
        showGroww(g);
      });
    }).catch(function (e) { if (inTurn(turn)) box.innerHTML = '<p class="bad">The file could not be read: ' + esc(e && e.message) + '</p>'; }).then(function () {
      S.filesDone = Math.max(S.filesDone || 0, turn);
      if (S.filesDone < S.filesAsked && inTurn(S.filesAsked) && !box.querySelector('#filesReading')) box.insertAdjacentHTML('beforeend', READING);      // a newer choice is still on its way
    });
    return S.filesP;
  }
  // the Groww tables in the chosen files. Of several sheets of one file with shares, the one with the most dated purchases counts; what
  // stands only on another one is named as not read.
  function readPending() {
    var p = S.pending, known = G.knownShares(p.was.own ? p.was.own.text : ''), out = [];
    p.files.forEach(function (x) {
      var best = {}, read = [];
      x.sheets.forEach(function (sh) {
        var r = G.readGroww(sh.rows, { isinMap: p.map, closes: S.closes, funds: S.funds, symbols: p.symbols, known: known, today: todayIst() });
        if (!r) return;
        r.file = x.name; read.push({ name: sh.name, read: r });
        var k = r.kind || 'NONE', n = function (q) { return q.rows.concat(q.ask).filter(function (o) { return o.buy_date; }).length * 1000 + q.rows.length + q.ask.length; };
        if (!best[k] || n(r) > n(best[k])) best[k] = r;
      });
      if (best.STOCK || best.MF || best.BOTH) delete best.NONE;
      var used = Object.keys(best).map(function (k) { return best[k]; });
      if (used.length) used[0].bad = used[0].bad.concat(G.onlyOnOtherSheets(used, read.filter(function (o) { return used.indexOf(o.read) < 0; })));      // audit 1 (P11-7)
      out = out.concat(used);
    });
    return out;
  }
  var ASK_WORDS = { OUTSIDE_LIST: 'not in this site\'s own list, so its NSE symbol is needed', MAP_NOT_LOADED: 'the list of NSE symbols did not load', FUNDS_NOT_LOADED: 'the list of funds is not on the site yet, or did not load',
    FUND_NOT_FOUND: 'no growth fund with exactly this name in AMFI\'s list', FUND_PRICE_DIFFERS: 'a fund with this name has another price in AMFI\'s list', FUND_NOT_CERTAIN: 'more than one fund in AMFI\'s list fits', FUND_NOT_GROWTH: 'a fund that pays out (IDCW) is not read',
    FUND_PLAN_MISSING: 'its name does not say Direct or Regular', FUND_PRICE_MISSING: 'the file has no current value for it, so its price cannot be compared with AMFI\'s list' };
  function askGroups(list) {
    var by = {}, out = [];
    list.forEach(function (a) { var k = a.type + '|' + (a.isin || a.name); if (!by[k]) { by[k] = { a: a, n: 0, cost: 0 }; out.push(by[k]); } by[k].n++; by[k].cost += a.quantity * a.avg_cost; });
    return out;
  }
  function askHtml(g) {
    var a = g.a, sug = (a.suggest || []).slice(0, 4), before = a.before && sug.indexOf(a.before) < 0 ? a.before : null, head = '<b>' + esc(a.name) + '</b> (' + g.n + ' row' + (g.n === 1 ? '' : 's') + ', ' + inr(g.cost) + '): ' + esc(ASK_WORDS[a.reason] || a.reason) + '.';
    if (a.type !== 'STOCK') return '<li>' + head + '</li>';
    return '<li>' + head + (sug.length ? ' Its closing price in your file, Rs ' + nf(a.close) + ', is the NSE price of ' + esc(sug.join(', ')) + '.' : '') +
      (a.before ? ' Your file from before had this name as ' + esc(a.before) + '. The ISIN in this file is ' + esc(a.isin) + '.' : '') +
      '<p class="btnrow">' + sug.concat(before || []).map(function (s) { return '<button type="button" class="btn" data-isin="' + esc(a.isin) + '" data-pick="' + esc(s) + '">Yes, it is ' + esc(s) + '</button>'; }).join(' ') +
      ' <input class="input" type="text" size="14" autocapitalize="characters" autocomplete="off" aria-label="NSE symbol of ' + esc(a.name) + '" placeholder="NSE symbol" data-symfor="' + esc(a.isin) + '"> <button type="button" class="btn ghost" data-isin="' + esc(a.isin) + '" data-pick="">Use this symbol</button></p></li>';
  }
  function showGroww(gs) {
    var p = S.pending, box = el('brokerImport'), parts = [], errs = p.files.filter(function (x) { return x.error; }), used = {}, twice = null;
    var unread = p.files.filter(function (x) { return !x.error && !gs.some(function (g) { return g.file === x.name; }); });
    gs.forEach(function (g) { (g.kind === 'BOTH' ? ['STOCK', 'MF'] : g.kind ? [g.kind] : []).forEach(function (k) { if (used[k]) twice = k; used[k] = 1; }); });
    errs.forEach(function (x) { parts.push('<p class="bad">' + esc(x.name) + ': ' + esc(x.error) + '.</p>'); });
    unread.forEach(function (x) { parts.push('<p class="bad">' + esc(x.name) + ': not one of Groww\'s two reports (stocks with "Stock name, ISIN, Quantity, Buy price", funds with "Scheme Name, Units, Invested Value").</p>'); });
    gs.filter(function (g) { return !g.kind; }).forEach(function (g) { parts.push('<p class="bad">' + esc(g.file) + ': ' + (g.sold ? 'it lists only shares you have already sold (' + g.sold + ' rows), no holding' : 'no holding found in it') + '.</p>'); });
    var ask = [], rows = 0, bad = [], ok = !errs.length && !unread.length && !twice && !gs.some(function (g) { return g.twice; }), was = p.was;
    if (twice) parts.push('<p class="bad">Two of these files both hold ' + (twice === 'STOCK' ? 'stocks' : 'funds') + '. Choose one of each kind, or everything would count twice.</p>');
    if (gs.some(function (g) { return g.twice; })) parts.push('<p class="bad">Two columns of a file have the same meaning: nothing was loaded.</p>');
    gs.forEach(function (g) { p.ask = ask = ask.concat(g.ask); rows += g.rows.length; bad = bad.concat(g.bad); });
    // audit #4 D2, D4: what did not come in, stocks and funds apart: only a stock hides what he paid for stocks, and the open rows of
    // the kind that is not replaced still belong to his file
    var outOf = function (type) {
      return askGroups(ask.filter(function (a) { return a.type === type; })).map(function (g) { return g.a.name + ': ' + (ASK_WORDS[g.a.reason] || g.a.reason); })
        .concat(bad.filter(function (b) { return b.type === type; }).map(function (b) { return 'line ' + b.line + ' (' + b.name + (b.id ? ', NSE symbol ' + b.id : '') + '): ' + b.columns.join(', '); }));      // read back by W.unreadHoldings
    };
    var once = function (l) { return l.filter(function (x, i) { return l.indexOf(x) === i; }); };
    var old = [was.own, was.open].filter(Boolean), oldStocks = [].concat.apply([], old.map(function (o) { return o.skipped; })), oldFunds = [].concat.apply([], old.map(function (o) { return o.not_read; })).filter(function (x) { return oldStocks.indexOf(x) < 0; });
    // Nothing of these files came in. A list of his that has stocks stays as it is. Without one, the open stocks still count as open,
    // now and beside the next file (his funds, for example): or the money left would look complete.
    if (ok && !rows && !was.loaded) {
      var openStocks = once((used.STOCK ? [] : oldStocks).concat(outOf('STOCK'))), openAll = once(openStocks.concat(used.MF ? [] : oldFunds, outOf('MF')));
      if (!was.own) S.openRows = { skipped: openStocks, not_read: openAll };
      else if (outOf('STOCK').length && !S.holdings.some(function (h) { return h.type === 'STOCK'; })) {
        S.own = Object.assign({}, was.own, { skipped: openStocks, not_read: once(openStocks.concat(oldFunds)) }); S.holdSkipped = S.own.skipped; S.holdNotRead = S.own.not_read;
        saveFile(); renderPage(S.page);
      }
    }
    if (ok && rows) {
      // audit #4 D1: a kind is replaced only when a row of it came in (as in mergeHoldings). A stocks file with nothing but
      // questions leaves the old stocks, so their day stays too: a newer day would switch the split check off.
      var has = function (type) { return function (g) { return g.rows.some(function (r) { return r.type === type; }); }; }, newStocks = gs.filter(has('STOCK'))[0], newFunds = gs.filter(has('MF'))[0];
      var merged = G.mergeHoldings(was.own ? was.own.text : '', gs.filter(function (g) { return g.kind; }), S.closes), text = merged.text, typed = was.loaded ? S.holdingsAsOf : null;
      setHoldings(text, 'USER', true); S.brokerCsv = text;
      // the day of the file is the day of its shares: Groww writes it in the file
      var kept = !newStocks && S.holdings.some(function (h) { return h.type === 'STOCK'; });
      S.holdingsAsOf = newStocks ? newStocks.asof || (was.dated ? typed : null) : kept ? (was.loaded ? typed : was.asof) : newFunds.asof || typed; el('holdingsAsOf').value = S.holdingsAsOf || '';
      var outStocks = once((newStocks ? [] : oldStocks).concat(outOf('STOCK'))), outAll = once(outStocks.concat(newFunds ? [] : oldFunds, outOf('MF')));
      S.holdSkipped = S.holdSkipped.concat(outStocks); S.holdNotRead = S.holdNotRead.concat(outAll);
      ownFileLoaded(text, once(gs.map(function (g) { return g.file; })).join(' + '), { skipped: outStocks, not_read: outAll }, was);
      S.openRows = null; was.loaded = true; was.dated = was.dated || !!newStocks;
      status(S.holdings.length + ' holdings loaded' + (S.remember ? '' : ', in this tab only') + (S.holdingsAsOf ? '. Date of the file: ' + W.plainDate(S.holdingsAsOf) : '. The file has no date: set it below the file picker') + '.', false, 'h');
      parts.push('<p class="good" id="growwOk">' + gs.filter(function (g) { return g.kind; }).map(function (g) { return esc(g.file) + ': ' + g.rows.length + ' row' + (g.rows.length === 1 ? '' : 's') + ' read' + (g.sold ? ', ' + g.sold + ' rows of sold shares left out' : ''); }).join('. ') + '.</p>');
      if (!newFunds && S.holdings.some(function (h) { return h.type === 'MF'; })) parts.push('<p class="hint">Your funds from before stay as they were.</p>');
      if (kept) parts.push('<p class="hint">Your stocks from before stay as they were' + (used.STOCK ? ', until a stock of this file is loaded' : '') + '.</p>');
      // audit 1 (P11-5): his own notes on the lots
      var lotNotes = function (o, n) { return esc(o.id + (o.buy_date ? ' of ' + W.plainDate(o.buy_date) : '') + ', ' + n + ' shares (' + Object.keys(o.notes).map(function (k) { return k + ' = ' + o.notes[k]; }).join(', ') + ')'); };
      if (merged.kept.length) parts.push('<p class="hint" id="growwKept">Fewer shares than before; your own notes stay on what is left: ' + merged.kept.map(function (o) { return lotNotes(o, o.quantity + ' of ' + o.before); }).join('; ') + '.</p>');
      if (merged.lost.length) parts.push('<p class="warntxt" id="growwLost">Your own notes on these lots are not taken over, because the new file has another number of shares, price or day for them: ' + merged.lost.map(function (o) { return lotNotes(o, o.quantity); }).join('; ') + '. Where they still hold, write them into the downloaded holdings.csv and load it.</p>');
      var oldNav = [].concat.apply([], gs.map(function (g) { return g.old_nav; }));
      if (oldNav.length) parts.push('<p class="warntxt">No price younger than ' + G.MAX_PRICE_AGE_DAYS + ' days in AMFI\'s list, so counted at what you paid: ' + oldNav.map(function (o) { return esc(o.name) + ' (last price of ' + esc(W.plainDate(o.nav_date)) + ')'; }).join(', ') + '.</p>');
    } else if (ok && !rows && !ask.length && gs.some(function (g) { return g.kind; })) parts.push('<p class="bad">No row could be read.</p>');
    if (ok && ask.length) parts.push('<div class="askbox" id="growwAsk" role="alert"><p><b>' + askGroups(ask).length + ' holding' + (askGroups(ask).length === 1 ? ' is' : 's are') + ' not loaded yet:</b></p><ul class="mini">' + askGroups(ask).map(askHtml).join('') + '</ul><div id="growwAskNote" aria-live="polite"></div></div>');
    if (bad.length) parts.push('<p class="bad">Rows that could not be read: ' + esc(bad.map(function (b) { return 'line ' + b.line + ' (' + b.name + '): ' + b.columns.join(', '); }).join('; ')) + '.</p>');
    if (ok && rows) parts.push('<div class="btnrow"><button type="button" class="btn ghost" id="brokerCsvDownload"' + tm('broker_export_file') + '>Download as holdings.csv</button></div>');
    box.innerHTML = parts.join('');
    if (ok && !rows && S.openRows) renderPage(S.page);
    if (ok && rows) { renderPage(S.page); if (ask.length) { el('filesBox').open = true; el('growwAsk').scrollIntoView({ block: 'center' }); } }
  }
  // he names the symbol of a share: it must be one NSE lists today, and fit the ISIN and the price of the row (audit 1, P11-4); then the
  // same files are read once more with it. sure = he said yes to the question about it
  function pickSymbol(isin, sym, sure) {
    var s = String(sym || '').trim().toUpperCase(), note = el('growwAskNote'), p = S.pending;
    if (!p || !isin) return;
    if (!/^[A-Z0-9][A-Z0-9&_.\-]{0,19}$/.test(s) || (S.closes && !Object.prototype.hasOwnProperty.call(S.closes.stocks, s) && !findRow(s))) { note.innerHTML = '<p class="bad">' + (s ? esc(s) + ' is no NSE symbol in today\'s price list.' : 'Type the NSE symbol first.') + '</p>'; return; }
    var a = (p.ask || []).filter(function (x) { return x.isin === isin; })[0], c = a ? G.checkSymbol(s, a, { isinMap: p.map, closes: S.closes, day: a.close_day }) : { state: 'OK' };
    if (c.state === 'OTHER_COMPANY') { note.innerHTML = '<p class="bad">' + esc(s) + ' is another company: its ISIN is ' + esc(c.isin) + ', the ISIN in your file is ' + esc(isin) + '. Type the symbol of ' + esc(a.name) + '.</p>'; return; }
    if (c.state === 'ASK' && !sure) {
      note.innerHTML = '<p class="warntxt">Is ' + esc(a.name) + ' really ' + esc(s) + '? ' + (c.isin ? 'In this site\'s list ' + esc(s) + ' has the ISIN ' + esc(c.isin) + ', your file says ' + esc(isin) + '. ' : '') +
        'Price in your file: Rs ' + nf(a.close) + (a.close_day ? ' of ' + esc(W.plainDate(a.close_day)) : '') + '. NSE\'s price of ' + esc(s) + ': Rs ' + nf(c.price) + ' of ' + esc(W.plainDate(c.price_day)) + '.</p>' +
        '<p class="btnrow"><button type="button" class="btn" data-isin="' + esc(isin) + '" data-pick="' + esc(s) + '" data-sure="1">Yes, use ' + esc(s) + '</button></p>';
      return;
    }
    p.symbols[isin] = s;
    showGroww(readPending());
  }
  function showBrokerImport(r, name) {
    S.brokerCsv = r.ok ? r.csv : null;
    var box = el('brokerImport'), parts = [];
    if (r.ok) { setHoldings(r.csv, 'USER', true); S.openRows = null; S.holdSkipped = W.skippedHoldings(r); S.holdNotRead = W.skippedHoldings(r, true); ownFileLoaded(r.csv, name, { skipped: S.holdSkipped, not_read: S.holdNotRead }); }      // G355: rows of the export that did not come in
    var fileErr = r.errors.filter(function (e) { return !/^LINE_/.test(e); }), rowErr = r.errors.filter(function (e) { return /^LINE_/.test(e); });
    parts.push('<p class="' + (r.ok ? 'good' : 'bad') + '"><span' + (r.ok ? '' : ' data-noi') + tm('broker_export_file') + '>' + esc(name) + ': ' +
      (r.ok ? r.rows.length + ' holding(s) read from the broker export (header on line ' + r.header_line + ')' + (S.remember ? '' : ', in this tab only') : 'not imported - ' + esc(fileErr.join('; ') || 'no holding found')) + '.</span></p>');
    if (r.ok) parts.push('<p class="hint">Columns used: ' + Object.keys(r.columns).map(function (k) { return esc(k) + ' = "' + esc(r.columns[k]) + '"'; }).join(', ') +
      '. Check them once against your file: the broker column layout is not verified yet.</p>');
    if (r.warnings.indexOf('NO_BUY_DATE_COLUMN') >= 0) parts.push('<p class="warntxt">The export has no buy date: the tax term and the stop-loss from entry cannot be worked out until you add buy dates (Download as holdings.csv, fill <code>buy_date</code>, load it above).</p>');
    if (r.warnings.indexOf('MF_KIND_NOT_IN_EXPORT') >= 0) parts.push('<p class="warntxt">Fund rows are read as equity funds: add <code>mf_kind</code> (debt or liquid) in the downloaded file for any other fund.</p>');
    var badDates = r.warnings.filter(function (w) { return /_BUY_DATE_NOT_READ$/.test(w); });
    if (badDates.length) parts.push('<p class="warntxt">' + badDates.length + ' buy date(s) not in YYYY-MM-DD form were left blank (a date like 05/06/2025 is never guessed).</p>');
    if (rowErr.length) parts.push('<p class="bad">Rows not read (a number the site cannot read for sure): ' + esc(rowErr.join(', ')) + '.</p>');
    if (r.skipped) parts.push('<p class="hint">' + r.skipped + ' line(s) without a holding (totals, notes) skipped.</p>');
    if (r.unmapped.length) parts.push('<p class="warntxt">' + r.unmapped.length + ' holding(s) not imported - add them to the downloaded holdings.csv yourself:</p><ul class="mini">' +
      r.unmapped.map(function (u) { return '<li>line ' + u.line + ': ' + esc(u.name || '(no name)') + (u.isin ? ' (' + esc(u.isin) + ')' : '') + ' - ' + esc(BROKER_REASON_WORDS[u.reason] || u.reason) + '</li>'; }).join('') + '</ul>');
    if (r.ok) parts.push('<div class="btnrow"><button type="button" class="btn ghost" id="brokerCsvDownload"' + tm('broker_export_file') + '>Download as holdings.csv</button></div>');
    box.innerHTML = parts.join('');
    if (r.ok) renderPage(S.page);
  }
  function downloadBrokerCsv() {
    if (!S.brokerCsv) return;
    var blob = new Blob([S.brokerCsv], { type: 'text/csv' }), a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'holdings_from_broker_' + todayIst() + '.csv';
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  }
  function setProfile(text, origin) {
    var kept = S.profile ? ' The profile loaded before is kept.' : ' Nothing was loaded.';
    try {
      var p = JSON.parse(text);
      if (!p || typeof p !== 'object' || Array.isArray(p)) { status('user_profile.json is not a profile: it must be one JSON object { ... }.' + kept, true, 'p'); return; }   // AS-67
      S.profile = p; S.profileOrigin = origin;
      if (origin === 'USER' && S.filesOrigin === 'SAMPLE') { S.holdings = []; S.holdErrors = []; S.holdSkipped = []; S.holdNotRead = []; S.filesOrigin = null; S.holdingsAsOf = null; el('holdingsAsOf').value = ''; status('The SAMPLE holdings were removed. Load your own holdings.csv.', false, 'h'); }
      status('Profile loaded' + (origin === 'SAMPLE' ? ' (SAMPLE, fictional)' : ' from your file, in this tab only') + '.', false, 'p');
    }
    catch (e) { status('user_profile.json is not valid JSON.' + kept, true, 'p'); }
  }
  function loadSampleFiles() {
    // Public, fictional files only. Your own files are never fetched: they enter only by the file picker.
    var turn = fileTurn();
    S.filesP = Promise.all([getText('data/sample_holdings_SYNTHETIC.csv'), getText('data/sample_profile_SYNTHETIC.json'), needSample()]).then(function (x) {
      if (!inTurn(turn)) return;
      S.filesFrom = turn; setHoldings(x[0], 'SAMPLE'); setProfile(x[1], 'SAMPLE'); renderPage(S.page);
    }).catch(function (e) { status('Could not load the SAMPLE files: ' + e.message, true); });
  }
  function now() { return window.performance && performance.now ? performance.now() : Date.now(); }
  function afterPaint() { return new Promise(function (res) { (window.requestAnimationFrame || setTimeout)(function () { setTimeout(res, 0); }); }); }
  // G238 (SW-3d): 'no-cache' = the browser revalidates every time (the /data/ header is private, no-cache, #160)
  // Audit 1, P11-6: a file that does not answer counts as failed after 20 seconds without a new byte, so one small file never holds up the
  // page. A slow file that keeps coming is waited for (a total limit would cut off latest.json on a slow phone).
  var NO_ANSWER_MS = 20000;
  function getText(u) {
    return new Promise(function (done, fail) {
      var stop = window.AbortController ? new AbortController() : null, timer = null, since = 0;
      var end = function (cb, v) { clearTimeout(timer); timer = null; cb(v); };
      var beat = function () { clearTimeout(timer); since = Date.now(); timer = setTimeout(late, NO_ANSWER_MS); };
      var late = function () {
        if (Date.now() - since > NO_ANSWER_MS + 5000) { beat(); return; }                 // the phone slept: the answer may still be on its way
        end(fail, new Error('no answer for ' + NO_ANSWER_MS / 1000 + ' seconds')); if (stop) stop.abort();
      };
      beat();
      fetch(u, { cache: 'no-cache', credentials: 'same-origin', signal: stop ? stop.signal : undefined }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        if (!r.body || !r.body.getReader) return r.text();
        var from = r.body.getReader(), words = new TextDecoder(), t = '';
        var next = function () { return from.read().then(function (x) { if (x.done) return t + words.decode(); beat(); t += words.decode(x.value, { stream: true }); return next(); }); };
        return next();
      }).then(function (t) { end(done, t); }, function (e) { end(fail, e); });
    });
  }
  function getJson(u) { return getText(u).then(function (t) { return JSON.parse(t); }, function (e) { throw new Error(u + ' ' + e.message); }); }

  /* ---------- palette, drawer, menu ---------- */
  var lastFocus = null;
  function trap(container, e) {
    if (e.key !== 'Tab') return;
    var f = Array.prototype.filter.call(container.querySelectorAll('a[href], button, input, select, [tabindex]:not([tabindex="-1"])'), function (x) { return !x.disabled && x.offsetParent !== null; });
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  }
  function openOverlay(id) { lastFocus = document.activeElement; el(id).hidden = false; var i = el(id).querySelector('input, button'); if (i) i.focus(); }
  function closeOverlay(id) { if (el(id).hidden) return; el(id).hidden = true; if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  function paletteItems() {
    var q = el('paletteInput').value.trim().toLowerCase(), terms = HELP.terms();
    var items = PAGES.map(function (p) { return { kind: 'page', key: p[0], title: p[1], sub: 'Page' }; })
      .concat(Object.keys(terms).map(function (k) { return { kind: 'term', key: k, title: terms[k].title, sub: terms[k].plain }; }));
    items = items.filter(function (it) { return !q || (it.title + ' ' + it.sub + ' ' + it.key).toLowerCase().indexOf(q) >= 0; }).slice(0, 30);
    el('paletteItems').innerHTML = items.map(function (it, i) {
      return '<button type="button" role="option" class="pitem" data-kind="' + it.kind + '" data-key="' + esc(it.key) + '"' + (i === 0 ? ' aria-selected="true"' : '') + '><b>' + esc(it.title) + '</b><small>' + esc(it.kind === 'page' ? 'Go to page' : 'Explain term') + ' · ' + esc(it.sub) + '</small></button>';
    }).join('') || '<p class="empty">Nothing matches.</p>';
  }
  function choose(btn) {
    var kind = btn.getAttribute('data-kind'), key = btn.getAttribute('data-key');
    closeOverlay('palette');
    if (kind === 'page') go(key); else HELP.open(key, el('paletteOpen'));
  }

  function bind() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-go]'), function (b) { b.addEventListener('click', function () { go(b.getAttribute('data-go')); }); });
    el('dataMode').addEventListener('change', function () { (el('dataMode').value === 'sample' ? needSample() : Promise.resolve()).then(function () { S.mode = el('dataMode').value; S.stock = null; renderPage(S.page); }); });
    ['holdingsFile', 'brokerFile'].forEach(function (id) { el(id).addEventListener('change', function (e) { var fs = Array.prototype.slice.call(e.target.files || []); e.target.value = ''; loadFiles(fs); }); });   // PF-2 (G080), D212
    el('brokerImport').addEventListener('click', function (e) {
      var t = e.target; if (!t) return;
      if (t.id === 'brokerCsvDownload') { downloadBrokerCsv(); return; }
      if (t.getAttribute('data-pick') === null) return;
      var isin = t.getAttribute('data-isin'), inp = el('brokerImport').querySelector('[data-symfor="' + isin + '"]');
      pickSymbol(isin, t.getAttribute('data-pick') || (inp && inp.value), t.getAttribute('data-sure') === '1');
    });
    el('profileFile').addEventListener('change', function (e) { readFile(e.target, function (t) { setProfile(t, 'USER'); renderPage(S.page); }); });
    el('profileFile2').addEventListener('change', function (e) { readFile(e.target, function (t) { setProfile(t, 'USER'); renderPage(S.page); }); });
    el('mfPortfolioFile').addEventListener('change', function (e) {
      var f = e.target.files && e.target.files[0];
      if (f && f.size > MF_FILE_MAX_BYTES) { el('mfReviewStatus').innerHTML = '<p class="bad">' + esc(f.name) + ' is larger than 2 MB: not read (a fund\'s monthly portfolio CSV is a few kB).</p>'; e.target.value = ''; return; }
      readFile(e.target, function (t, name) { setMfPortfolio(t, name); renderMfReview(); });
    });
    el('holdingsAsOf').addEventListener('change', function () { S.holdingsAsOf = el('holdingsAsOf').value || null; saveFile(); renderPage(S.page); });
    el('backupFiles').addEventListener('click', downloadBackup);
    // UI-2 (D194): Money for stocks and the memory switch
    el('moneyInput').addEventListener('input', function () { S.boxTyping = true; });
    el('moneyInput').addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); applyMoney(); renderPage(S.page); } });
    el('moneyUse').addEventListener('click', function () { applyMoney(); renderPage(S.page); });
    el('moneyAsk').addEventListener('click', function (e) {
      var a = e.target && e.target.getAttribute && e.target.getAttribute('data-ask');
      if (!a) return;
      S.askMoney = false; renderPage(S.page);
      el('moneyInput').focus(); if (a === 'change') el('moneyInput').select();
    });
    el('rememberSwitch').addEventListener('change', function () { if (S.boxTyping) applyMoney(); setRemember(el('rememberSwitch').checked); renderPage(S.page); });
    el('rememberClear').addEventListener('click', function () { clearKept(); renderPage(S.page); el('rememberSwitch').focus(); });
    KEEP.onCleared(function () { S.remember = false; S.kept = { file: null, money: null }; say('Cleared in another tab: nothing is stored on this device now.', false); if (S.page === 'portfolio') renderMoneyBox(); });
    el('ticketsCard').addEventListener('click', function (e) { if (e.target && e.target.id === 'copyTickets') copyTickets(); });
    el('loadSample').addEventListener('click', loadSampleFiles);
    el('loadSample2').addEventListener('click', loadSampleFiles);
    el('forgetFiles').addEventListener('click', function () { dropFileTurns(); S.holdings = []; S.holdErrors = []; S.holdSkipped = []; S.profile = null; S.filesOrigin = null; S.profileOrigin = null; S.holdingsAsOf = null; S.backedUp = false; el('holdingsAsOf').value = ''; S.algoMaxPositions = null; el('algoMaxPos').value = ''; S.mfPortfolios = {}; el('mfReviewStatus').innerHTML = ''; S.brokerCsv = null; el('brokerImport').innerHTML = ''; S.holdNotRead = []; S.terGrowth = ''; el('terGrowth').value = '';
      var keep = S.journalUnsaved > 0;                 // G270: a decision that is only in this tab is never thrown away by this button
      if (!keep) { S.journal = []; S.journalNote = ''; }
      S.own = null; S.openRows = null; S.askMoney = false;
      status((S.kept.file ? 'Forgotten in this tab. The copy on this device stays: to remove it, press "Clear both from this device".' : 'Forgotten. Your files are not stored on this device.') + (keep ? ' Your decision journal stays, because it is not saved yet: save it on Today, then press this again.' : '')); renderPage(S.page); });
    el('terGrowth').addEventListener('input', function () { S.terGrowth = el('terGrowth').value; renderTerCost(); });
    // G270: the journal buttons sit in the rows of Today's list
    el('todaysList').addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('[data-jd]'); if (b) journalPress(b); });
    el('todaysList').addEventListener('input', function (e) { if (e.target && e.target.classList.contains('jrw')) journalType(e.target); });
    el('journalSave').addEventListener('click', saveJournal);
    el('journalFile').addEventListener('change', function (e) { readFile(e.target, loadJournal); });
    window.addEventListener('beforeunload', function (e) { if (S.journalUnsaved) { e.preventDefault(); e.returnValue = ''; } });
    ['idleAmount', 'idleDays'].forEach(function (id) { el(id).addEventListener('input', function () { renderIdleCash(taxCtx(), S.profile, todayIst()); }); });   // RN-6
    el('algoFilter').addEventListener('change', renderAlgo);
    // Optional limit on the number of algo positions: kept in this tab only, never stored (WEB-10).
    el('algoMaxPos').addEventListener('input', function () { var n = Number(el('algoMaxPos').value); S.algoMaxPositions = el('algoMaxPos').value.trim() !== '' && isFinite(n) && n >= 1 ? Math.floor(n) : null; renderAlgo(); });
    el('headlineFilter').addEventListener('change', renderExperts);
    // Today's list: "Go to" buttons scroll inside the page (the WATCH box opens when it is the target)
    el('todaysList').addEventListener('click', function (e) {
      // DH-2 (G150): copy one row's GTT numbers to the clipboard (nothing is sent anywhere)
      var cb = e.target.closest && e.target.closest('[data-copy]');
      if (cb) {
        var st = cb.nextElementSibling, done = function (ok) { if (st) st.textContent = ok ? 'Copied.' : 'Copy failed: select the numbers and copy them yourself.'; };
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(cb.getAttribute('data-copy')).then(function () { done(true); }, function () { done(false); });
        else done(false);
        return;
      }
      var b = e.target.closest && e.target.closest('[data-scroll]'), t = b && el(b.getAttribute('data-scroll'));
      if (!t) return;
      if (t.tagName === 'DETAILS') t.open = true;
      t.scrollIntoView({ block: 'start' });
    });
    ['rankSearch', 'rankSector', 'rankDecision'].forEach(function (id) { el(id).addEventListener(id === 'rankSearch' ? 'input' : 'change', renderRankings); });
    el('rankTable').addEventListener('click', function (e) {
      if (e.target.id === 'rankAll') { S.rankAll = true; renderRankings(); return; }
      var b = e.target.closest && e.target.closest('.sortbtn'); if (!b) return;
      var k = b.getAttribute('data-sort');
      S.rankSort = { key: k, dir: S.rankSort.key === k ? -S.rankSort.dir : 1 };
      renderRankings();
      var nb = el('rankTable').querySelector('.sortbtn[data-sort="' + k + '"]'); if (nb) nb.focus();
    });
    el('stockFind').addEventListener('input', renderStockFind);
    el('stockFind').addEventListener('keydown', function (e) {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      var sym = renderStockFind();
      if (sym) chooseStock(sym);                       // else the names stay for a tap
    });
    el('stockFound').addEventListener('click', function (e) { var b = e.target.closest && e.target.closest('[data-sym]'); if (b) chooseStock(b.getAttribute('data-sym')); });
    el('stockBody').addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-chartview]');
      if (b) { S.chartView = b.getAttribute('data-chartview') === 'monthly' ? 'monthly' : 'daily'; renderStock(); }
    });
    el('glossSearch').addEventListener('input', renderGlossary);
    el('paletteOpen').addEventListener('click', function () { el('paletteInput').value = ''; paletteItems(); openOverlay('palette'); });
    el('paletteClose').addEventListener('click', function () { closeOverlay('palette'); });
    el('paletteInput').addEventListener('input', paletteItems);
    el('paletteInput').addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); var f = el('paletteItems').querySelector('.pitem'); if (f) choose(f); } });
    el('paletteItems').addEventListener('click', function (e) { var b = e.target.closest('.pitem'); if (b) choose(b); });
    el('drawerOpen').addEventListener('click', function () { openOverlay('drawer'); });
    el('drawerClose').addEventListener('click', function () { closeOverlay('drawer'); });
    ['palette', 'drawer'].forEach(function (id) {
      el(id).addEventListener('click', function (e) { if (e.target === el(id)) closeOverlay(id); });
      el(id).addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); closeOverlay(id); } trap(el(id), e); });
    });
    window.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); el('paletteInput').value = ''; paletteItems(); openOverlay('palette'); }
    });
    window.addEventListener('hashchange', route);
  }

  function start() {
    bind();
    window.MMTools.init();
    el('banners').innerHTML = '<div class="banner violet" role="status" id="loadingBanner">Loading today\'s data (latest.json)...</div>';
    var help = HELP.init(getJson), t0 = now();
    // G400: with a remembered holdings file its answers need the second part of the list, so both are fetched at once
    var live = loadLive(t0, KEEP.read('file').raw ? { high: readSide('high') } : {}).then(function () { return S.real ? null : needSample(); });
    Promise.all([help, live]).then(function () {
      S.load.ready_ms = Math.round(now() - t0);
      afterLoad();
      restoreKept();
      route();
      document.body.setAttribute('data-ready', '1');
    });
    document.addEventListener('visibilitychange', refreshData);
    window.addEventListener('pageshow', refreshData);
    setInterval(refreshData, REFRESH_CHECK_MS);
  }
  // The live files, read together: the list, the failed-run status, and of S.side what is in use (early = already being fetched).
  // Nothing on screen changes until all are in, and a failed latest.json keeps the list already loaded (its age is worked out again
  // by freshness()) - never a blank page.
  function loadLive(t0, early) {
    S.busy = true; S.triedAt = Date.now(); S.triedDay = todayIst();
    var id = S.loadId = (S.loadId || 0) + 1, rs = null, rsOk = false, err = null;
    // latest.json is about 4 MB with all companies (contract x-size-budget): fetch it as text without blocking, let
    // the page shell paint, then parse in a later task so the first paint never waits for the parse.
    var real = getText('data/latest.json').then(function (t) {
      if (t0 !== undefined) { S.load.fetch_ms = Math.round(now() - t0); S.load.bytes = t.length; }
      return afterPaint().then(function () {
        var t1 = now(), j = JSON.parse(t);
        // a file that parses but is not an object (a bare string, list or null) is a failed load, never "real data"
        if (!j || typeof j !== 'object' || Array.isArray(j)) throw new Error('latest.json is not a JSON object');
        S.load.parse_ms = Math.round(now() - t1);
        return j;
      });
    }).catch(function (e) { err = e.message; return null; });
    // Batch O (O.2): the failed-morning-run status (public-safe; written by daily_run.yml job on-failure). Missing = no banner.
    var rstat = getJson('data/run_status.json').then(function (j) { rs = j; rsOk = true; }).catch(function () { /* kept as it was */ });
    // D215: the clock times in force (one switch for the whole morning chain). Missing = the built-in ones of wealth_core.js.
    var times = getJson('data/day_times.json').then(function (d) { S.times = d.sets[d.active]; }).catch(function () { /* kept as it was */ });
    return Promise.all([real, rstat, times]).then(function (x) {
      var list = x[0], same = !!list && !!S.real && list.generated_at_ist === S.real.generated_at_ist, next = {};
      var use = Object.keys(SIDE).filter(function (k) { return list && ((early || {})[k] || S.side[k]); });
      return Promise.all(use.map(function (k) {
        if (same && S.side[k] && S.side[k].pair && S.side[k].pair.ok) { next[k] = S.side[k]; return null; }       // the same run's file already loaded stays in use
        var own = ownSide(k, list);
        if (own) { next[k] = { pair: own, p: Promise.resolve() }; return null; }
        return ((early || {})[k] || readSide(k)).then(function (f) { next[k] = { pair: f(list), p: Promise.resolve() }; });
      })).then(function () {
        if (id !== S.loadId) return null;               // a newer try is under way: this late answer is not used
        S.busy = false; S.ownMoney = null; S.ownMoneyErr = null;      // G268: read again with the new list, when a page needs it
        if (rsOk) S.runStatus = rs;
        if (list === null && S.real) { S.refreshErr = err; return null; }
        if (same) Object.keys(S.side).forEach(function (k) { if (!next[k]) next[k] = S.side[k]; });       // asked for in the meantime
        S.real = list; S.realErr = err; S.refreshErr = null; S.side = next;
        return Object.keys(next).some(function (k) { return otherRun(next[k].pair); }) ? onceMore() : null;
      });
    });
  }
  function afterLoad() {
    var by = S.times && S.times.list_by_text;
    if (by) document.querySelectorAll('[data-list-by]').forEach(function (x) { x.textContent = by; });
    var T = sec('tax_constants'), R = sec('sell_rules');
    HELP.setContext(T.v || null, R.v || null, T.o, todayIst);
    S.shown = screenKey();
  }
  // Audit 21 Dec 2026, 09-1: a tab left open must not keep an old list as "today". When the tab is shown again, and once
  // a minute while it is on screen, the live files are read again if the IST day changed or 10 minutes passed since
  // the last try (never more often). Your loaded holdings and profile stay in the tab; the page is drawn again only when
  // the file, the day or the freshness changed, or when the check failed.
  // A read that hangs for 2 minutes no longer blocks the next one.
  var REFRESH_MS = 10 * 60000, REFRESH_CHECK_MS = 60000, REFRESH_HANG_MS = 2 * 60000;
  // Audit 1, P11-1: the price check of 09:20 changes the list but not generated_at_ist (the price history is paired by it), so the
  // list's own hash, the time of its live prices and the state of its other files count too.
  function screenKey() {
    var f = freshness(), r = S.real || {};
    return JSON.stringify([todayIst(), r.generated_at_ist, (r.todays_list || {}).list_hash, (r.live_prices || {}).checked_ist, Object.keys(SIDE).map(function (k) { var s = S.side[k]; return s && s.pair ? s.pair.reason || 'OK' : ''; }), S.realErr, S.refreshErr ? S.triedAt : null, S.runStatus, f.stale, f.text, f.note || '', marketClosed()]);
  }
  function redrawIfChanged() {
    var before = S.shown;
    afterLoad();
    if (S.shown !== before) drawAgain();
  }
  function refreshData() {
    var age = Math.abs(Date.now() - S.triedAt);
    if (document.visibilityState === 'hidden' || !S.shown || (S.busy && age < REFRESH_HANG_MS)) return;      // !S.shown: the first load is not drawn yet
    if (todayIst() === S.triedDay && age < REFRESH_MS) { redrawIfChanged(); return; }
    loadLive().then(function () { askOwnPricesAgain(); redrawIfChanged(); needOwnPrices(); });
  }

  // Test hooks (read-only; used by the Playwright check in website/tests/).
  window.MM = { state: function () { return { mode: S.mode, holdings: S.holdings.length, journal: S.journal.length, holdings_origin: S.filesOrigin, profile_origin: S.profileOrigin, real: !!S.real, sample: !!S.sample, page: S.page, schema: S.real ? S.real.schema_version : null, load: S.load, 
    side: Object.keys(S.side).reduce(function (o, k) { var q = S.side[k].pair; o[k] = q ? { ok: q.ok, reason: q.reason, text: q.text, source: q.source } : { ok: null }; return o; }, {}) }; }, computePortfolio: computePortfolio,
    perf: { evidenceHtml: perfEvidenceHtml, clockHtml: paperClockHtml, rolling5yHtml: rolling5yBlock, perRegimeHtml: perRegimeBlock, variantTableHtml: variantTableBlock,
      riskControlsHtml: riskControlsBlock, family8Html: family8Block, factorTrisHtml: factorTrisBlock },
    experts: { triRelativeHtml: function (sc, rules) { return triRelativeHtml(sc, rules); } },
    algo: { subledgersHtml: algoSubledgersHtml, alarmsHtml: algoAlarmsHtml, scaleOutHtml: algoScaleOutHtml, strategyRows: algoStrategyRows, openRows: algoOpenRows, notCheckedHtml: algoNotCheckedHtml },
    market: { contextHtml: marketContextHtml },
    planner: { mfReviewHtml: mfReviewHtml, mfInputsHtml: mfInputsHtml, idleCashHtml: idleCashHtml, rollingHtml: rollingHtml, listsSnapshotHtml: listsSnapshotHtml }, tax: { taxLotsHtml: taxLotsHtml },
    today: { buyHelpers: buyHelpersHtml, sizeHelper: sizeHelperHtml, whyCell: tlWhyCell,
      planAndTickets: function (r, c) {      // review M8: one plan -> the size cells and the tickets (JSON)
        c = c || {};
        var plan = buyPlanFrom(c.buy, c.rules, c.sizing, W.profileFreeCash(c.profile, c.today), c.switch_on, function () { return null; }, c.today, W.heldStockCost(c.held_rows || null), c.halve === true, c.tc || null, c.rooms || null);
        return JSON.stringify((c.buy || []).map(function (b) {
          var hc = { rules: c.rules, live: null, prev_close: b.close, tc: null, sizing: c.sizing, switch_on: c.switch_on, budget: plan.by[b.symbol] || null, setup_grade: gradeOf(b), halve_b_on_tickets: c.halve === true };
          var tk = W.orderTicket({ side: 'BUY', symbol: b.symbol, rules: c.rules, sizing: c.sizing, budget: plan.by[b.symbol] || null, prev_close: b.close, live: null, switch_on: c.switch_on, today: c.today, setup_grade: gradeOf(b), halve_b_on_tickets: c.halve === true });
          return { symbol: b.symbol, cell: sizeHelperHtml(b, hc), ticket_quantity: tk.quantity, ticket_notes: tk.notes };
        }));
      },
      portfolioCheck: function (r, c) {
        return safeCall(function () {
          c = c || {};
          var plan = buyPlanFrom(c.buy, c.rules, c.sizing, W.profileFreeCash(c.profile, c.today), c.switch_on, function () { return null; }, c.today, W.heldStockCost(c.held_rows || null));
          return portfolioCheckHtml({ plan: plan, holdings: c.holdings || null, weight_base: c.weight_base, caps: c.profile && c.profile.caps, mf_rows: c.mf_rows });
        }, 'Portfolio check');
      }, dailyChart: function (r, c) { return chartHtml(c && c.history, r && r.symbol, c && c.ema); }, monthlyChart: function (r, c) { return monthlyChartHtml(r && r.symbol, c && c.history, c ? c.month_end : undefined); },
      expertCalled: function (r, c) { return expertCalledHtml(c || {}); }, caseFault: function (r, c) { return caseFaultHtml(c || {}); },
      cashIncome: function (r, c) { return cashIncomeHtml(c); }, filingMatch: function (r) { return filingMatchHtml(r); },
      sectorChip: function (r) { return sectorTrendChip(r); }, gradeChip: function (r) { return setupGradeChip(r); } } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
