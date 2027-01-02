/* wealth_core.js - browser-local maths for MarketMind v4 (website/).
 * Vanilla JS, no dependencies, no network calls. Works as <script src> (window.WealthCore)
 * and in Node (module.exports) for tests.
 *
 * Ported from the india-wealth-dashboard skill (scripts/wealth_core.js) and extended for v4:
 * tax term with Python-identical month arithmetic, NSE delivery trade costs, stop-loss
 * distances (D22), sell alerts on held stocks, the 0.033%/day goal monitor (D7) and the
 * after-cost check (PROJECT_MASTER section 11).
 *
 * Rule: every tax or cost rate comes IN as data (latest.json tax_constants, which the engine
 * copies from engine/config/costs_tax.json). Nothing in this file knows a tax rate.
 * Python (engine/costs_tax.py) is the source of truth; website/data/test_vectors.json holds
 * the shared vectors that both implementations must pass (AD4).
 */
(function (root) {
  'use strict';

  var HOLDINGS_COLUMNS = ['type', 'id', 'name', 'quantity', 'avg_cost', 'buy_date'];
  // Optional columns (audit 9 Dec 2026, WEB-01 / WEB-13). A blank cell means the default.
  //   cost_basis: broker_adjusted (DEFAULT: quantity and avg_cost are what the broker shows today, already
  //               adjusted for every split and bonus; never multiplied) | original (the lot as bought: BOTH
  //               quantity and cost are adjusted by the split/bonus factor and that pair is used everywhere).
  //   mf_kind:    equity (DEFAULT: taxed as an equity fund) | debt | liquid | commodity (gold, silver): no equity tax terms.
  //   algo_strategy (audit batch 5): the id of the algo strategy you bought this stock on (e.g. donchian_55),
  //               written by you. Blank (DEFAULT) = not an algo position: an algo exit on it is only a watch note.
  //               With it, an algo exit (strategy marked 'Passed screen (not proven)') or that strategy's closed signal gives SELL on Today's list.
  //   cost_basis_checked (G134, B2-3): yes when you have checked this lot's cost basis after a demerger that the
  //               engine's price history adjusts (row flag DEMERGER_ADJUSTED <ex-date>) - e.g. the cost split from the
  //               company's letter. Blank (DEFAULT) = not checked: for a lot bought before such a demerger the
  //               stop-loss and trim stay off (WATCH "check cost basis"). It also clears an unexplained price jump more than
  //               400 days old (07-2). Any other word is an error.
  //   account (RN-6, G077): your own label for the demat account the lot is in (e.g. Demat-1, Family main) - never
  //               the demat number. Blank (DEFAULT) = the one default account. FIFO for capital gains is applied per demat
  //               account (CBDT Circular 768 of 24 Jun 1998, para 5(b)), and a sell of one stock in one demat on one day
  //               = one DP charge. Letters, digits, space, dot, - and _ only, at most 40 characters; anything else is an error.
  //   dividends (G268): the dividends this lot paid you, 'date:rupees' pairs with ; between them, e.g.
  //               2026-07-15:120.50;2026-11-20:80. Used only in the yearly return of your own money. Blank (DEFAULT) =
  //               none written (the page then says 'Dividends not counted'). A date before the buy date or after today, or
  //               an amount that is not above 0, is an error.
  var OPTIONAL_HOLDINGS_COLUMNS = ['cost_basis', 'mf_kind', 'algo_strategy', 'cost_basis_checked', 'account', 'dividends'];
  var ACCOUNT_RE = /^[A-Za-z0-9 ._-]{1,40}$/;
  var CHECKED_VALUES = { yes: true, y: true, true: true, '1': true };
  var ALGO_STRATEGY_RE = /^[a-z][a-z0-9_]{1,39}$/;
  var COST_BASIS_VALUES = { broker_adjusted: 1, original: 1 };
  var MF_KINDS = { equity: 1, debt: 1, liquid: 1, commodity: 1 };
  // Jay's goal (PROJECT_MASTER section 11): 0.033% per calendar day. A monitor, never a promise.
  var GOAL_DAILY_PCT = 0.033;

  function num(x) {
    if (typeof x !== 'number' && (typeof x !== 'string' || x.trim() === '')) return null;      // AS-68: Number('  ') and Number([]) are 0
    var n = Number(x);
    return isFinite(n) ? n : null;
  }
  function round2(x) { return Math.round(x * 100) / 100; }
  function round4(x) { return Math.round(x * 10000) / 10000; }
  // A real calendar date: 2026-02-30 parses in some browsers (as 2 March), so the value must round-trip (WEB-17).
  function isDate(s) {
    if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
    var t = Date.parse(s + 'T00:00:00Z');
    return !isNaN(t) && new Date(t).toISOString().slice(0, 10) === s;
  }
  function rateOf(r) { return r && num(r.value) !== null && r.source && isDate(r.asof) ? num(r.value) : null; }

  /* ---------- dates (calendar arithmetic identical to engine/costs_tax.py add_months) ---------- */
  function parseDate(s) { var p = s.split('-'); return { y: +p[0], m: +p[1], d: +p[2] }; }
  function fmtDate(y, m, d) { return y + '-' + (m < 10 ? '0' : '') + m + '-' + (d < 10 ? '0' : '') + d; }
  function daysInMonth(y, m) { return [31, (y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0)) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]; }
  function addMonths(dateStr, months) {
    var a = parseDate(dateStr), m0 = a.m - 1 + months;
    var y = a.y + Math.floor(m0 / 12), m = ((m0 % 12) + 12) % 12 + 1;
    return fmtDate(y, m, Math.min(a.d, daysInMonth(y, m)));
  }
  function addDays(dateStr, n) {
    var t = new Date(Date.parse(dateStr + 'T00:00:00Z') + n * 86400000);
    return t.toISOString().slice(0, 10);
  }
  function daysBetween(a, b) { return Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 86400000); }
  function monthsBetween(a, b) {
    var d1 = parseDate(a), d2 = parseDate(b);
    return (d2.y - d1.y) * 12 + (d2.m - d1.m) - (d2.d < d1.d ? 1 : 0);
  }

  /* ---------- tax constants from latest.json (flat, already resolved by the engine) ---------- */
  // tc = latest.tax_constants; returns the numeric value or null (never a default).
  // Batch O (O.4): a value the engine marks expired (valid_until or review_by passed) is BLOCKED: null, shown as
  // missing, never the stale value. The amber "out of date since" line comes from freshness.notes.
  function tcv(tc, key) {
    var e = tc && tc.values && tc.values[key];
    if (!e || e.value === null || e.value === undefined) return null;
    if (e.expired === true) return null;
    return e.value;
  }
  // The expired tax_constants keys with the date they ran out: [{key, since}] (since = valid_until or review_by).
  function expiredConstants(tc) {
    var out = [], v = (tc && tc.values) || {};
    Object.keys(v).sort().forEach(function (k) {
      var e = v[k];
      if (e && e.expired === true) out.push({ key: k, since: e.valid_until || e.review_by || null });
    });
    return out;
  }
  // AS-54: is a dated constant still in force on `today` (IST day)? The engine's own mark (expired, worked out for the data
  // date) counts, and so does the end date itself, so an older file read after it shows the value as EXPIRED too.
  function constantStatus(e, today) {
    if (!e || e.value === null || e.value === undefined) return { status: 'MISSING', until: null, by: null };
    var by = ['valid_until', 'review_by'].filter(function (k) { return isDate(e[k]); }).sort(function (a, b) { return e[a] < e[b] ? -1 : 1; })[0] || null;
    var over = e.expired === true || (by !== null && isDate(today) && today > e[by]);
    return { status: over ? 'EXPIRED' : 'CURRENT', until: by ? e[by] : null, by: by };
  }
  // Short tax object used by triage/planner: percentages, plus source/asof for display.
  function taxFromConstants(tc) {
    if (!tc || !tc.values) return null;
    var st = num(tcv(tc, 'stcg_rate')), lt = num(tcv(tc, 'ltcg_rate')), cess = num(tcv(tc, 'health_education_cess'));
    return {
      stcgRatePct: st === null ? null : round4(st * 100), ltcgRatePct: lt === null ? null : round4(lt * 100),
      cessPct: cess === null ? null : round4(cess * 100), ltcgExemption: num(tcv(tc, 'ltcg_annual_exemption_inr')),
      longTermMonths: num(tcv(tc, 'long_term_if_held_more_than_months')),
      lossCarryForwardYears: num(tcv(tc, 'loss_carry_forward_years')),
      source: tc.source_file || null, asof: tc.reviewed_on || null
    };
  }

  /* ---------- STCG / LTCG status by holding date ---------- */
  // Long-term only if the sale date is AFTER buy date + N calendar months (N from constants).
  function taxTerm(buyDate, today, longTermMonths) {
    var n = num(longTermMonths);
    if (!isDate(buyDate)) return { term: null, reason: 'BUY_DATE_MISSING' };
    if (n === null) return { term: null, reason: 'LONG_TERM_MONTHS_NOT_AVAILABLE' };
    if (!isDate(today) || today < buyDate) return { term: null, reason: 'DATE_INVALID' };
    var anniv = addMonths(buyDate, n), lt = today > anniv, firstLt = addDays(anniv, 1);
    return { term: lt ? 'LONG_TERM' : 'SHORT_TERM', long_term_from: firstLt,
      days_to_long_term: lt ? 0 : daysBetween(today, firstLt), days_held: daysBetween(buyDate, today) };
  }

  /* ---------- G263: the exchange charge and NSE's IPFT contribution by trade date (tax_constants.dated_periods) ----------
   * latest.json tax_constants.dated_periods.<key> = every dated period of costs_tax.json (value, effective_from,
   * effective_to, status, source; valid_until / review_by / verified_until when the entry has them), written by
   * engine/decision/latest21.py for DATED_KEYS. The period in force on `day` is picked as costs_tax.rate_on does: the
   * latest effective_from on or before it; a day before the first period takes the first, approximate; past the
   * period's verified_until, approximate; past its valid_until / review_by, EXPIRED (blocked, as tcv blocks an expired
   * value). The two keys are one pair - since 1 Mar 2026 the exchange charge already holds the IPFT, so an old IPFT is
   * right only beside the old exchange rate: both are used, or neither (the behaviour before G263, said so). */
  var DATED_KEYS = ['exchange_txn_rate', 'ipft_contribution_rate'];
  function datedPeriodOn(list, day) {
    var ps = (list || []).filter(function (p) { return p && isDate(p.effective_from); }).sort(function (a, b) {
      return a.effective_from < b.effective_from ? -1 : a.effective_from > b.effective_from ? 1 : 0; });
    if (!ps.length) return null;
    var chosen = null, approximate = false;
    ps.forEach(function (p) { if (p.effective_from <= day) chosen = p; });
    if (!chosen) { chosen = ps[0]; approximate = true; }
    else if (isDate(chosen.verified_until) && day > chosen.verified_until) approximate = true;
    var rate = num(chosen.value);
    if (rate === null || rate < 0) return null;
    var ends = [chosen.valid_until, chosen.review_by].filter(isDate).sort();
    return { rate: rate, effective_from: chosen.effective_from, effective_to: chosen.effective_to || null, status: chosen.status || null,
      source: chosen.source || null, approximate: approximate, expired_since: ends.length && day > ends[0] ? ends[0] : null };
  }
  function datedRatesOn(tc, day) {
    var dp = tc && tc.dated_periods, periods = {};
    if (!dp || DATED_KEYS.some(function (k) { return !Array.isArray(dp[k]) || !dp[k].length; })) return { state: 'PERIODS_NOT_LOADED', on: day || null };
    if (!isDate(day)) return { state: 'DATE_MISSING', on: null };
    for (var i = 0; i < DATED_KEYS.length; i++) {
      var p = datedPeriodOn(dp[DATED_KEYS[i]], day);
      if (!p) return { state: 'PERIOD_INVALID', on: day };
      periods[DATED_KEYS[i]] = p;
    }
    return { state: 'DATED', on: day, periods: periods };
  }

  // One order's brokerage before GST (mirror of costs_tax.brokerage_of, audit 1 P4-3): rate x value, at most `most`, at least `least`
  // rupees. A rate of 0 = no brokerage at all. A list from before the two amounts (null) has a plain rate.
  function brokerageOf(value, rate, least, most) {
    if (!(rate > 0)) return 0;
    var fee = value * rate;
    if (most !== null) fee = Math.min(fee, most);
    return least !== null ? Math.max(fee, least) : fee;
  }
  /* ---------- NSE equity-delivery trade cost (mirror of costs_tax.trade_cost) ----------
   * opts.on = the trade date (G263): the exchange charge and the IPFT contribution are taken from the dated periods
   * covering it (a lot's buy date for its buy charges, the sell date for a sell); every other charge stays at the
   * tax_constants day's rates (dated periods for them = a possible follow-up). Without opts.on: as before, every charge
   * at tax_constants.resolved_for (where the IPFT period adds 0 since 1 Mar 2026). */
  function tradeCost(side, value, tc, opts) {
    opts = opts || {};
    var v = num(value);
    if (side !== 'buy' && side !== 'sell') return { ok: false, reason: 'SIDE_INVALID' };
    if (v === null || v <= 0) return { ok: false, reason: 'VALUE_INVALID' };
    var keys = ['brokerage_rate', 'stt_buy_rate', 'stt_sell_rate', 'exchange_txn_rate', 'sebi_fee_rate',
      'stamp_duty_buy_rate', 'gst_rate', 'dp_charge_per_scrip_sell_inr'];
    var r = {}, missing = [];
    keys.forEach(function (k) { r[k] = num(tcv(tc, k)); if (r[k] === null) missing.push(k); });
    var limits = ['brokerage_min_inr', 'brokerage_max_inr'].map(function (k) {
      var there = tc && tc.values && tc.values[k] && r.brokerage_rate > 0, x = there ? num(tcv(tc, k)) : null;
      if (there && x === null) missing.push(k);
      return x;
    });
    var include = opts.includeSlippage !== false, bucket = opts.bucket || 'top_100';
    var slipTable = tcv(tc, 'slippage_rate_assumption');
    if (include && (!slipTable || num(slipTable[bucket]) === null)) missing.push('slippage_rate_assumption.' + bucket);
    // G263: with a trade date, the exchange charge and the IPFT of that date's periods (the IPFT with its GST, inside the
    // transaction charges as in costs_tax.trade_cost); no usable block -> today's rates, no IPFT, flagged and said
    var given = opts.on !== undefined && opts.on !== null, flags = [], ipftRate = 0, dr;
    if (given) {
      dr = datedRatesOn(tc, opts.on);
      if (dr.state === 'DATED') DATED_KEYS.forEach(function (k) { if (dr.periods[k].expired_since) missing.push(k); });
    } else {
      // no trade date: the list day's rates; its IPFT period (0 since 1 Mar 2026, inside the exchange charge) is
      // still added, so a future separate IPFT entry in costs_tax.json reaches today's tickets too
      dr = { state: 'TODAY', on: tc && isDate(tc.resolved_for) ? tc.resolved_for : null };
      var td = dr.on ? datedRatesOn(tc, dr.on) : null;
      if (td && td.state === 'DATED') {
        if (td.periods.ipft_contribution_rate.expired_since) missing.push('ipft_contribution_rate');      // AS-68: blocked and said, as with a trade date
        else ipftRate = td.periods.ipft_contribution_rate.rate;
      }
    }
    if (missing.length) return { ok: false, reason: 'CONSTANTS_NOT_AVAILABLE', missing: missing };
    if (dr.state === 'DATED') {
      r.exchange_txn_rate = dr.periods.exchange_txn_rate.rate; ipftRate = dr.periods.ipft_contribution_rate.rate;
      DATED_KEYS.forEach(function (k) { if (dr.periods[k].approximate) flags.push('APPROXIMATE_RATE:' + k); });
      dr.text = 'Exchange charge ' + r.exchange_txn_rate + ' and IPFT contribution ' + ipftRate + ' of the traded value in force on ' + opts.on +
        ' (periods from ' + dr.periods.exchange_txn_rate.effective_from + ' and ' + dr.periods.ipft_contribution_rate.effective_from + ', costs_tax.json)' +
        (flags.length ? '; approximate - ' + flags.join(', ') : '') + '.';
    } else if (given) {
      flags.push(dr.state === 'PERIODS_NOT_LOADED' ? 'DATED_PERIODS_NOT_LOADED' : 'DATED_' + dr.state);
      dr.text = 'Charges for a trade on ' + (dr.on || 'an unknown date') + ' at the list day\'s rates: the dated exchange-charge and IPFT periods are not used (' +
        (dr.state === 'PERIODS_NOT_LOADED' ? 'this list has no tax_constants.dated_periods' : dr.state === 'DATE_MISSING' ? 'the trade date is not known' : 'the dated periods in this list are not readable') +
        '), so an older trade\'s exchange charge and IPFT contribution may be a little off.';
    }
    var brokerage = brokerageOf(v, r.brokerage_rate, limits[0], limits[1]), stt = v * (side === 'buy' ? r.stt_buy_rate : r.stt_sell_rate);
    var exch = v * r.exchange_txn_rate, ipft = v * ipftRate, sebi = v * r.sebi_fee_rate;
    var stamp = side === 'buy' ? v * r.stamp_duty_buy_rate : 0;
    var gst = r.gst_rate * (brokerage + exch + ipft + sebi);
    var dp = side === 'sell' ? r.dp_charge_per_scrip_sell_inr : 0;
    var slip = include ? v * num(slipTable[bucket]) * (num(opts.slippageMultiplier) || 1) : 0;
    var parts = { brokerage: brokerage, stt: stt, exchange_txn: exch, ipft: ipft, sebi_fee: sebi, stamp_duty: stamp, gst: gst, dp_charge: dp, slippage: slip };
    var total = 0; Object.keys(parts).forEach(function (k) { total += parts[k]; parts[k] = round4(parts[k]); });
    // tax_deductible_inr = the cost without STT: STT is not deductible in computing capital gains (Income-tax Act
    // 1961, s.48 proviso; new-Act section: to verify). It stays in the cash cost total_inr (batch 6A.1).
    return { ok: true, side: side, value_inr: v, parts_inr: parts, total_inr: round4(total),
      total_pct: Math.round(100 * total / v * 1e6) / 1e6, stt_inr: round4(stt), tax_deductible_inr: round4(total - stt),
      dated_rates: dr, flags: include ? flags.concat(['SLIPPAGE_IS_ASSUMPTION']) : flags };
  }

  // Capital gain for the tax computation (mirror of costs_tax.taxable_gain; vectors taxable_gain): sale value
  // - sell charges WITHOUT STT - share x (purchase value + buy charges WITHOUT STT). STT never enters (6A.1).
  function taxableGain(saleValue, sellCost, purchaseValue, buyCost, share) {
    var sv = num(saleValue), pv = num(purchaseValue), sh = share === undefined || share === null ? 1 : num(share);
    if (sv === null || pv === null || sh === null) return null;
    var sd = sellCost && num(sellCost.tax_deductible_inr) !== null ? num(sellCost.tax_deductible_inr) : 0;
    var bd = buyCost && num(buyCost.tax_deductible_inr) !== null ? num(buyCost.tax_deductible_inr) : 0;
    return round4(sv - sd - sh * (pv + bd));
  }

  /* ---------- CSV: ONE tokenizer for every CSV the browser reads (G230) ---------- */
  // Whole-file reader (the rules of Python's csv module with skipinitialspace, which re-states it in
  // engine/tests/test_website_v4.py): a BOM at the start is dropped; CRLF, LF and a lone CR end a row; a double quote
  // opens a quoted cell only at the start of a cell (after spaces), inside it "" is one quote and commas and line breaks
  // are plain text; after the closing quote the rest of the cell is kept; every cell is trimmed. Rows whose cells are
  // all empty (a blank line, or ',,,' as Excel writes one) are dropped. Each row keeps the file line it starts on, so an
  // error names the line Jay sees in his editor. A quote never closed would swallow the rest of the file: refused
  // (UNCLOSED_QUOTE:LINE_n), never half-read.
  function csvRows(text) {
    var s = String(text === null || text === undefined ? '' : text).replace(/^\uFEFF/, '');
    var rows = [], errors = [], cells = [], cur = '', q = false, atStart = true, line = 1, rowLine = 1;
    function endCell() { cells.push(cur.trim()); cur = ''; atStart = true; }
    function endRow() {
      endCell();
      if (cells.some(function (c) { return c !== ''; })) rows.push({ cells: cells, line: rowLine });
      cells = [];
    }
    for (var i = 0; i < s.length; i++) {
      var ch = s[i];
      if (q) {
        if (ch === '"') { if (s[i + 1] === '"') { cur += '"'; i++; } else q = false; }
        else {
          if (ch === '\n' || (ch === '\r' && s[i + 1] !== '\n')) line++;
          cur += ch;
        }
        continue;
      }
      if (ch === '"' && atStart) { q = true; atStart = false; cur = ''; continue; }
      if (ch === ',') { endCell(); continue; }
      if (ch === '\r' || ch === '\n') {
        if (ch === '\r' && s[i + 1] === '\n') i++;
        endRow(); line++; rowLine = line; continue;
      }
      if (ch !== ' ') atStart = false;
      cur += ch;
    }
    if (q) { errors.push('UNCLOSED_QUOTE:LINE_' + rowLine); cells = []; }
    else if (cur !== '' || cells.length) endRow();
    return { rows: rows, errors: errors };
  }
  // One cell for a CSV file this site writes (the holdings.csv made from a broker export): quoted when it holds a
  // comma, a quote or a line break, or starts / ends with a space, so csvRows reads it back unchanged.
  function csvCell(v) {
    var t = v === null || v === undefined ? '' : String(v);
    return /[",\r\n]|^\s|\s$/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  }

  /* ---------- holdings.csv ---------- */
  // G264 (D139): a quantity / avg_cost cell is a plain decimal number only - digits, an optional leading minus (refused
  // later as not above 0), optional thousands commas in Indian (1,00,000) or international (1,234.50) grouping and an
  // optional decimal part. Number() alone took '0x10' (16) and '1e3' (1000): now those, 'Infinity' and '12abc' -> null
  // (a row error). Cells arrive trimmed from csvRows.
  var PLAIN_NUMBER_RE = /^-?(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3})(\.\d+)?$/;
  function csvNumber(v) {
    var t = String(v === null || v === undefined ? '' : v).trim();
    if (!PLAIN_NUMBER_RE.test(t)) return null;
    var n = Number(t.replace(/,/g, ''));
    return isFinite(n) ? n : null;
  }
  // G268: one 'dividends' cell -> [{date, amount}] ([] = blank), or null when any part of it cannot be read for sure.
  function dividendCell(cell, buyDate, today) {
    var t = String(cell || '').trim(), out = [];
    if (!t) return out;
    var ok = t.split(';').filter(function (p) { return p.trim() !== ''; }).every(function (p) {
      var m = /^\s*(\d{4}-\d{2}-\d{2})\s*:\s*(\S+)\s*$/.exec(p), n = m ? csvNumber(m[2]) : null;
      if (!m || !isDate(m[1]) || n === null || n <= 0 || (isDate(buyDate) && m[1] < buyDate) || (isDate(today) && m[1] > today)) return false;
      out.push({ date: m[1], amount: n });
      return true;
    });
    return ok ? out : null;
  }
  // today (optional, IST day): a buy date after it is a row error (09-12).
  function parseHoldingsCsv(text, today) {
    var t = csvRows(text), lines = t.rows;
    var errors = [], rows = [];
    if (t.errors.length) return { rows: rows, errors: t.errors };
    if (!lines.length) return { rows: rows, errors: ['EMPTY_FILE'] };
    var head = lines[0].cells.map(function (h) { return h.toLowerCase(); });
    var accts = Object.create(null), missingCols = HOLDINGS_COLUMNS.filter(function (c) { return head.indexOf(c) < 0; });
    if (missingCols.length) return { rows: rows, errors: ['MISSING_COLUMNS:' + missingCols.join(',')] };
    var twice = HOLDINGS_COLUMNS.concat(OPTIONAL_HOLDINGS_COLUMNS).filter(function (c) { return head.indexOf(c) !== head.lastIndexOf(c); });
    if (twice.length) return { rows: rows, errors: ['DUPLICATE_COLUMN:' + twice.join(',')] };      // never pick one of two (as the broker import)
    var notRead = [];                                                                               // G355: which rows are missing, for the BUY budget
    for (var i = 1; i < lines.length; i++) {
      var cells = lines[i].cells, r = {};
      head.forEach(function (h, j) { r[h] = cells[j]; });
      var row = {
        type: String(r.type || '').toUpperCase(), id: String(r.id || '').toUpperCase(), name: r.name || '',
        quantity: csvNumber(r.quantity), avg_cost: csvNumber(r.avg_cost), buy_date: r.buy_date || null, line: lines[i].line
      };
      var bad = [];
      // Optional columns: blank = default; an unknown word is an error (never guessed).
      var cbv = String(r.cost_basis || '').toLowerCase().replace(/[\s-]+/g, '_');
      var mk = String(r.mf_kind || '').toLowerCase();
      row.cost_basis = row.type === 'STOCK' && cbv === 'original' ? 'original' : 'broker_adjusted';   // a fund has no split to adjust
      row.mf_kind = row.type === 'MF' ? (mk || 'equity') : null;                                      // ignored for a stock
      var as = String(r.algo_strategy || '').toLowerCase().replace(/[\s-]+/g, '_');
      row.algo_strategy = row.type === 'STOCK' && as ? as : null;                                    // ignored for a fund
      if (row.type === 'STOCK' && as && !ALGO_STRATEGY_RE.test(as)) bad.push('algo_strategy');
      var cc = String(r.cost_basis_checked || '').trim().toLowerCase();
      row.cost_basis_checked = row.type === 'STOCK' && CHECKED_VALUES[cc] === true;                   // blank = not checked
      if (cc && CHECKED_VALUES[cc] !== true) bad.push('cost_basis_checked');
      var acct = String(r.account || '').trim().replace(/\s+/g, ' ');
      var ak = acct.toLowerCase(); acct = accts[ak] = accts[ak] || acct;                               // AS-70: 'demat-1' is the 'Demat-1' of an earlier row
      row.account = acct || null;                                                                    // blank = the one default account
      if (acct && !ACCOUNT_RE.test(acct)) bad.push('account');
      var dv = dividendCell(r.dividends, row.buy_date, today);                                       // G268
      if (dv === null) bad.push('dividends'); else if (dv.length) row.dividends = dv;
      if (cbv && !COST_BASIS_VALUES[cbv]) bad.push('cost_basis');
      if (row.type === 'MF' && mk && !MF_KINDS[mk]) bad.push('mf_kind');
      if (row.type !== 'STOCK' && row.type !== 'MF') bad.push('type');
      if (!row.id) bad.push('id');
      if (row.quantity === null || row.quantity <= 0) bad.push('quantity');
      if (row.avg_cost === null || row.avg_cost <= 0) bad.push('avg_cost');
      if (row.buy_date && !isDate(row.buy_date)) bad.push('buy_date');
      else if (row.buy_date && isDate(today) && row.buy_date > today) bad.push('buy_date_after_today');
      if (bad.length) { errors.push('LINE_' + row.line + '_INVALID:' + bad.join(',')); notRead.push({ line: row.line, type: row.type, id: row.id, columns: bad }); }
      else rows.push(row);
    }
    return { rows: rows, errors: errors, not_read: notRead };
  }
  // G355: the rows of a holdings file (parseHoldingsCsv) or a broker export (importBrokerHoldings) that are NOT in the
  // rows the site works with, as short texts for heldStockCost. A fund row is left out: it never counts in the
  // stock-model capital. A result without not_read = the whole file could not be read.
  // withFunds (G268): the fund rows too, for the yearly return, which counts them.
  function skippedHoldings(r, withFunds) {
    if (!r) return [];
    if (!Array.isArray(r.not_read)) return (r.errors || []).map(function (e) { return 'the whole file: ' + e; });
    return r.not_read.filter(function (x) { return withFunds || x.type !== 'MF'; }).map(function (x) { return 'line ' + x.line + (x.id ? ' (' + x.id + ')' : '') + ': ' + x.columns.join(', '); })
      .concat((r.unmapped || []).map(function (u) { return 'line ' + u.line + (u.name ? ' (' + u.name + ')' : '') + ': ' + u.reason; }));
  }

  // audit 1 (P11-3): the same texts back as what they stand for - [{symbol (when the text gives it), name}]. A text about no row
  // of its own (no name) is left out. The symbol of a Groww row stands in its text, so it is also there after a restore.
  function unreadHoldings(texts) {
    return (texts || []).map(function (x) {
      var m = /^line \d+(?: \((.*?)\))?: /.exec(x), n = m ? m[1] : /^the whole file: /.test(x) ? null : String(x).split(': ')[0], s = n && /^(.*), NSE symbol ([A-Z0-9&_.\-]+)$/.exec(n);
      return n ? { symbol: s ? s[2] : null, name: s ? s[1] : n } : null;
    }).filter(Boolean);
  }

  /* Last Audit 1, LA11-4: why a row is not loaded, from the same texts (they stand in the remembered file too). SYMBOL = a share outside the
   * list: the file is right, he names its symbol on My money; LIST = a list of this site did not load; FUND = no certain match in AMFI's list;
   * ROW = something in the file itself cannot be read, the only kind that he corrects in the file. */
  function unreadKind(text) {
    var t = String(text);
    return /its NSE symbol is needed$/.test(t) ? 'SYMBOL' : /\bdid not load$/.test(t) ? 'LIST' : /^(line \d|the whole file: )/.test(t) ? 'ROW' : 'FUND';
  }
  // What helps, in one sentence for each kind that is there. asked = the question for the symbol stands on My money now; else (after a reload) the file is chosen again.
  function unreadHelp(texts, asked) {
    var has = {}, out = [];
    (texts || []).forEach(function (t) { has[unreadKind(t)] = 1; });
    if (has.SYMBOL) out.push(asked ? 'Type the NSE symbol under your files on My money.' : 'Choose the same file again on My money: the box for the NSE symbol stands under it.');
    if (has.LIST) out.push('Reload the page and choose your file again.');
    if (has.ROW) out.push('Correct this in your file and load it again.');
    return out.join(' ');
  }

  /* ---------- PF-2 (G080): a broker holdings export -> holdings.csv, in the browser only ---------- */
  // Jay's broker's export layout is NOT recorded anywhere this repo can check (G080: its help pages give no column list), so
  // this is a tolerant header map, not a fixed layout [Low - layout not verified until Jay loads his own export]. Header
  // cells are compared in lower case with every run of other characters as one space and a trailing 'rs' / 'inr'
  // dropped ('Avg. Price (Rs.)' -> 'avg price'). Needed: a quantity column, an average-price column and an id column (an
  // NSE symbol, an ISIN or an AMFI scheme code). Value columns (invested / current value, P&L) are never turned into an
  // average price. Two columns with the same meaning = refused (never pick one). Jay saves the export as CSV (no XLSX
  // library under the CSP); the title rows above the header are skipped (the header is looked for in the first 30 rows).
  var BROKER_COLS = {
    name: ['name', 'stock name', 'company name', 'company', 'security name', 'security', 'instrument', 'scrip name', 'scrip', 'scheme name', 'fund name'],
    isin: ['isin', 'isin code', 'isin no', 'isin number'],
    symbol: ['symbol', 'nse symbol', 'trading symbol', 'tradingsymbol', 'ticker', 'nse code'],
    scheme_code: ['scheme code', 'amfi code', 'amfi scheme code'],
    quantity: ['quantity', 'qty', 'shares', 'units', 'no of shares', 'quantity available', 'total quantity', 'units held', 'balance units'],
    avg_cost: ['average buy price', 'avg buy price', 'average price', 'avg price', 'average cost', 'avg cost', 'average cost price', 'buy average', 'buy avg price'],
    buy_date: ['buy date', 'purchase date', 'date of purchase']
  };
  var BROKER_ID_ROLES = ['isin', 'symbol', 'scheme_code'], BROKER_HEADER_SCAN = 30, SCHEME_CODE_RE = /^\d{3,7}$/;
  // File-level notes of an import (app.js showBrokerImport words each one; row notes are LINE_n_BUY_DATE_NOT_READ).
  var BROKER_WARNING = { noBuyDate: 'NO_BUY_DATE_COLUMN', mfKind: 'MF_KIND_NOT_IN_EXPORT' };
  function brokerHeaderKey(h) {
    return String(h || '').toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim().replace(/ (rs|inr)$/, '');
  }
  function brokerHeader(cells) {
    var col = {}, dup = [], hits = 0;
    cells.forEach(function (h, j) {
      var k = brokerHeaderKey(h);
      Object.keys(BROKER_COLS).forEach(function (role) {
        if (BROKER_COLS[role].indexOf(k) < 0) return;
        if (col[role] !== undefined) { if (dup.indexOf(role) < 0) dup.push(role); } else { col[role] = j; hits++; }
      });
    });
    var missing = [];
    if (!BROKER_ID_ROLES.some(function (r) { return col[r] !== undefined; })) missing.push('isin_or_symbol_or_scheme_code');
    ['quantity', 'avg_cost'].forEach(function (r) { if (col[r] === undefined) missing.push(r); });
    return { col: col, dup: dup, missing: missing, hits: hits };
  }
  // A money or quantity cell: an optional rupee sign / Rs / INR, then a plain number or a number with correct Indian
  // (1,23,456.7) or international (123,456.7) digit grouping. Anything else ('1,2', '-5', 'abc', '1e3') = unreadable.
  function brokerNumber(v) {
    var t = String(v === null || v === undefined ? '' : v).trim().replace(/^(\u20b9|rs\.?|inr)\s*/i, '');
    if (!/^(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3})(\.\d+)?$/.test(t)) return null;
    var n = Number(t.replace(/,/g, ''));
    return isFinite(n) ? n : null;
  }
  // text = the export saved as CSV; opts.isinMap = {ISIN: NSE symbol} from data/isin_map.json (null = not loaded).
  // -> {ok, header_line, columns, rows, unmapped, skipped, errors, warnings, csv}. rows are holdings.csv rows (STOCK
  // with the NSE symbol, MF with the AMFI scheme code); a row with no id the site can trust goes to unmapped with the
  // reason (ISIN_NOT_IN_MAP, MAP_NOT_LOADED, SYMBOL_ISIN_DIFFER, NO_ID) for Jay to add by hand - never matched by
  // name. csv = the holdings.csv text of the rows (read back by parseHoldingsCsv, the one holdings parser).
  function importBrokerHoldings(text, opts) {
    opts = opts || {};
    var map = opts.isinMap && typeof opts.isinMap === 'object' ? opts.isinMap : null;
    var out = { ok: false, header_line: null, columns: {}, rows: [], unmapped: [], not_read: [], skipped: 0, errors: [], warnings: [], csv: HOLDINGS_COLUMNS.join(',') + '\n' };
    var t = csvRows(text);
    if (t.errors.length) { out.errors = t.errors; return out; }
    if (!t.rows.length) { out.errors.push('EMPTY_FILE'); return out; }
    var best = null, at = -1;
    for (var i = 0; i < Math.min(t.rows.length, BROKER_HEADER_SCAN); i++) {
      var h = brokerHeader(t.rows[i].cells);
      if (!h.missing.length) { best = h; at = i; break; }
      if (!best || h.hits > best.hits) best = h;
    }
    if (at < 0) { out.errors.push('MISSING_COLUMNS:' + best.missing.join(',')); return out; }
    if (best.dup.length) { out.errors.push('AMBIGUOUS_COLUMN:' + best.dup.join(',')); return out; }
    var col = best.col, head = t.rows[at].cells;
    out.header_line = t.rows[at].line;
    Object.keys(BROKER_COLS).forEach(function (r) { if (col[r] !== undefined) out.columns[r] = head[col[r]]; });
    if (col.buy_date === undefined) out.warnings.push(BROKER_WARNING.noBuyDate);
    var lines = [], anyMf = false;
    function cell(c, r) { return col[r] === undefined ? '' : String(c[col[r]] === undefined ? '' : c[col[r]]); }
    for (var k = at + 1; k < t.rows.length; k++) {
      var c = t.rows[k].cells, ln = t.rows[k].line;
      var name = cell(c, 'name').replace(/\s+/g, ' '), isinRaw = cell(c, 'isin').toUpperCase(), sym = cell(c, 'symbol').toUpperCase();
      var code = cell(c, 'scheme_code'), isin = ISIN_RE.test(isinRaw) ? isinRaw : '';
      var qRaw = cell(c, 'quantity'), aRaw = cell(c, 'avg_cost');
      // a title, total or note line. AS-68: also a 'Total' line that sums the quantities; a bare TOTAL in the symbol column stays (it can be a symbol)
      var total = /^(grand |sub ?-?)?total\s*:?$/i.test(c.filter(function (x) { return x; })[0]) && !SYMBOL_RE.test(sym);
      if (!isin && !code && (total || (!sym && brokerNumber(qRaw) === null))) { out.skipped++; continue; }
      var type = null, id = null, why = null;
      if (code) {
        if (SCHEME_CODE_RE.test(code)) { type = 'MF'; id = code; } else why = 'NO_ID';
      } else if (sym) {
        if (!SYMBOL_RE.test(sym)) why = 'NO_ID';
        else if (isin && map && map[isin] && String(map[isin]).toUpperCase() !== sym) why = 'SYMBOL_ISIN_DIFFER';
        else { type = 'STOCK'; id = sym; }
      } else if (isin) {
        var m = map ? String(map[isin] || '').toUpperCase() : '';
        if (!map) why = 'MAP_NOT_LOADED';
        else if (!m || !SYMBOL_RE.test(m)) why = 'ISIN_NOT_IN_MAP';
        else { type = 'STOCK'; id = m; }
      } else why = 'NO_ID';
      var qty = brokerNumber(qRaw), avg = brokerNumber(aRaw), bad = [];
      if (qty === null || qty <= 0) bad.push('quantity');
      if (avg === null || avg <= 0) bad.push('avg_cost');
      if (bad.length) { out.errors.push('LINE_' + ln + '_INVALID:' + bad.join(',')); out.not_read.push({ line: ln, type: type, id: type ? id : null, columns: bad }); continue; }
      if (why) { out.unmapped.push({ line: ln, name: name, isin: isin || null, reason: why }); continue; }
      var bd = cell(c, 'buy_date'), buy = null;
      if (bd) { if (isDate(bd)) buy = bd; else out.warnings.push('LINE_' + ln + '_BUY_DATE_NOT_READ'); }
      if (type === 'MF') anyMf = true;
      out.rows.push({ type: type, id: id, name: name, quantity: qty, avg_cost: avg, buy_date: buy, line: ln });
      lines.push([type, id, name, qty, avg, buy || ''].map(csvCell).join(','));
    }
    if (anyMf) out.warnings.push(BROKER_WARNING.mfKind);
    out.csv += lines.length ? lines.join('\n') + '\n' : '';
    if (!out.rows.length) out.errors.push('NO_HOLDINGS_FOUND');
    out.ok = out.rows.length > 0;
    return out;
  }

  /* ---------- post-tax yields (planner) ---------- */
  // AS-59: the one arithmetic for an arbitrage (equity-oriented) fund, used by postTaxYield and idleCashCompare. a = rupees,
  // pre = % a year, t = years, x = fractions { load (0 = none applies), stt, rate (STCG or LTCG), surcharge (already capped),
  // cess } and x.exempt = rupees of the yearly exemption that may be used (0 for a short-term sale).
  function arbitrageNet(a, pre, t, x) {
    var growth = a * (Math.pow(1 + pre / 100, t) - 1), load = (a + growth) * x.load, red = a + growth - load, stt = red * x.stt, gain = red - a;
    var ex = Math.min(Math.max(0, gain), Math.max(0, x.exempt)), tax = Math.max(0, gain - ex) * x.rate * (1 + x.surcharge) * (1 + x.cess), net = gain - stt - tax;
    return { growth: growth, load: load, stt: stt, gain: gain, exempt: ex, tax: tax, net: net, pct: round2((Math.pow(1 + net / a, 1 / t) - 1) * 100) };
  }
  // A need in `months` as days from today (whole months by the calendar, as the tax rule counts them).
  function needDays(today, months) { return Math.floor(months) === months ? daysBetween(today, addMonths(today, months)) : Math.round(months * 365 / 12); }
  // tax = { slabRatePct, cessPct, ltcgRatePct, stcgRatePct, ltcgExemptionYearly, source, asof }
  function postTaxYield(product, preTaxPct, tax, opts) {
    opts = opts || {}; tax = tax || {};
    var r = num(preTaxPct), slab = num(tax.slabRatePct), cess = num(tax.cessPct);
    if (r === null) return { ok: false, reason: 'RATE_MISSING' };
    if (product === 'PPF') return { ok: true, postTaxPct: round2(r), math: 'PPF interest is tax-exempt: ' + r + '%' };
    if (cess === null) return { ok: false, reason: 'CESS_MISSING' };
    var k = 1 + cess / 100;
    if (product === 'FD' || product === 'LIQUID') {
      if (slab === null) return { ok: false, reason: 'SLAB_MISSING' };
      var eff = slab * k;
      return { ok: true, postTaxPct: round2(r * (1 - eff / 100)),
        math: r + '% x (1 - ' + slab + '% x ' + k + ') = ' + round2(r * (1 - eff / 100)) + '%' };
    }
    if (product === 'ARBITRAGE') {
      var months = num(opts.holdingMonths), amount = num(opts.amount), ltm = num(opts.longTermMonths);
      if (months === null || months <= 0) return { ok: false, reason: 'HOLDING_MONTHS_MISSING' };
      if (amount === null || amount <= 0) return { ok: false, reason: 'AMOUNT_MISSING' };
      if (ltm === null) ltm = num(tax.longTermMonths);
      if (ltm === null) return { ok: false, reason: 'LONG_TERM_MONTHS_MISSING' };
      var longTerm = months > ltm;
      var rate = num(longTerm ? tax.ltcgRatePct : tax.stcgRatePct);
      if (rate === null) return { ok: false, reason: longTerm ? 'LTCG_RATE_MISSING' : 'STCG_RATE_MISSING' };
      // G356: more than 12 months away is always a later financial year: its own full yearly amount, never the rest of this one's
      var exempt = longTerm ? Math.max(0, num(tax.ltcgExemptionYearly) || 0) : 0;
      var n = arbitrageNet(amount, r, months / 12, { load: 0, stt: 0, rate: rate / 100, surcharge: 0, cess: cess / 100, exempt: exempt });
      return { ok: true, postTaxPct: n.pct, longTerm: longTerm,
        math: 'gain ' + round2(n.gain) + ' - tax ' + round2(n.tax) + ' (' + (longTerm ? 'LTCG ' : 'STCG ') +
          rate + '% x ' + k + ' on ' + round2(Math.max(0, n.gain - exempt)) + ' after exemption ' + round2(exempt) + ') = ' +
          round2(n.net) + ' -> ' + n.pct + '% a year', note: 'Exit load, STT and surcharge ignored; arbitrage returns are expected, from factsheet, never guaranteed.' };
    }
    return { ok: false, reason: 'UNKNOWN_PRODUCT' };
  }

  // PPF rates are notified each quarter: a rate whose asof is not in the current quarter is EXPIRED.
  function quarterEnd(dateStr) {
    var a = parseDate(dateStr), qm = Math.ceil(a.m / 3) * 3;
    return fmtDate(a.y, qm, daysInMonth(a.y, qm));
  }
  function ppfRateStatus(rate, today) {
    if (!rate || num(rate.value) === null || !rate.source || !isDate(rate.asof)) return { status: 'MISSING' };
    if (isDate(today) && rate.asof > today) return { status: 'DATED_AFTER_TODAY' };      // AS-68: next quarter's rate, or a typing slip: not in force
    var valid = quarterEnd(rate.asof);
    return { status: today > valid ? 'EXPIRED' : 'CURRENT', valid_until: valid };
  }

  /* ---------- failed morning run (batch O, O.2): website/data/run_status.json -> banner ---------- */
  // rs = run_status.json (written only by daily_run.yml job on-failure: mode, failed_step, failed_at_ist,
  // retry_at_ist, attempt, max_attempts, note). Shown only on the day of the failure and only until a newer list
  // was published (latest.generated_at_ist after the failure). Pure: no clock, no network.
  function runStatusView(rs, latest, todayIst) {
    var out = { show: false };
    if (!rs || rs.status !== 'FAILED' || rs.mode !== 'morning' || typeof rs.failed_at_ist !== 'string') return out;
    var day = rs.failed_at_ist.slice(0, 10);
    if (!isDate(day) || day !== todayIst) return out;
    var gen = latest && typeof latest.generated_at_ist === 'string' ? latest.generated_at_ist.slice(0, 16) : '';
    if (gen && gen > rs.failed_at_ist.slice(0, 16)) return out;
    var hm = function (x) { return typeof x === 'string' && x.length >= 16 ? x.slice(11, 16) : null; };
    var step = String(rs.failed_step || 'unknown step (see the run log)');
    var text = 'Failed step: ' + step + '. Failed at ' + hm(rs.failed_at_ist) + ' IST (attempt ' + rs.attempt + ' of ' + rs.max_attempts + ').';
    if (hm(rs.retry_at_ist)) text += ' Automatic retry at ' + hm(rs.retry_at_ist) + ' IST.';
    else text += ' No automatic retry left.';
    out = { show: true, title: "Today's morning run failed", text: text, step: step,
      retry_at: hm(rs.retry_at_ist), note: rs.note ? String(rs.note) : '' };
    return out;
  }

  /* ---------- allocator (cash waterfall, spec section 7) ---------- */
  var SATELLITE_DEFAULT_CAP_PCT = 20;   // PROJECT_MASTER section 2 principle 1 (planner default, not a tax or cost rate)
  var SATELLITE_STAGE_PCT = 25;         // D13 staged plan: a suggestion, never a lock
  var SATELLITE_UNTIL_MET = 'EQUITY_SATELLITE_FACTOR_INDEX';   // latest.json switch_on.satellite_until_met (engine/decision/latest21.py)
  function isGiven(x) { return x !== undefined && x !== null && x !== ''; }
  function allocate(profile, rates, tax, opts) {
    opts = opts || {};
    var p = profile || {}, out = { buckets: [], warnings: [], remaining: 0 };
    var cash = num(p.investable_cash);
    // audit 1 (P10-3): an amount that is there but is no number of 0 or more ("1,00,000") is never read as 0. The plan stops at its
    // step: what that step needs is not known, so no money goes past it (it stays under Left over).
    function noAmount(key, x) {
      if (!isGiven(x) || (num(x) !== null && num(x) >= 0)) return false;
      out.warnings.push('AMOUNT_NOT_READABLE:' + key); return true;
    }
    function stopHere() { out.remaining = round2(left); out.total_allocated = round2(cash - left); return out; }
    if (noAmount('investable_cash', p.investable_cash)) return out;
    if (cash === null || cash < 0) return { buckets: [], warnings: ['INVESTABLE_CASH_MISSING'], remaining: 0 };
    var left = cash;
    rates = Object.assign({}, rates || {});
    if (opts.today && rates.PPF) {
      var ps = ppfRateStatus(rates.PPF, opts.today);
      if (ps.status === 'EXPIRED') { out.warnings.push('PPF_RATE_EXPIRED_' + ps.valid_until); rates.PPF = null; }
      else if (ps.status === 'DATED_AFTER_TODAY') { out.warnings.push('PPF_RATE_DATED_AFTER_TODAY'); rates.PPF = null; }
    }
    function take(name, want, why, extra) {
      var amt = Math.max(0, Math.min(left, want));
      if (amt > 0) { out.buckets.push(Object.assign({ bucket: name, amount: round2(amt), why: why }, extra || {})); left -= amt; }
      return amt;
    }
    if (!tax || !tax.source || !tax.asof) out.warnings.push('TAX_INPUTS_UNSOURCED');

    // 1. Emergency fund (liquidity first, yield second)
    if ([['monthly_expenses', p.monthly_expenses], ['emergency_months', p.emergency_months], ['emergency_fund_existing', p.emergency_fund_existing]].filter(function (x) { return noAmount(x[0], x[1]); }).length) return stopHere();
    var me = num(p.monthly_expenses), months = num(p.emergency_months);
    if (me === null || months === null) out.warnings.push('EMERGENCY_INPUTS_MISSING');
    else {
      var gap = Math.max(0, me * months - (num(p.emergency_fund_existing) || 0));
      var fd = postTaxYield('FD', rateOf(rates.FD), tax), lq = postTaxYield('LIQUID', rateOf(rates.LIQUID), tax);
      var pick = fd.ok && (!lq.ok || fd.postTaxPct >= lq.postTaxPct) ? ['SWEEP_FD', fd] : lq.ok ? ['LIQUID_FUND', lq] : null;
      if (gap > 0 && !isGiven(p.emergency_fund_existing)) out.warnings.push('EMERGENCY_EXISTING_NOT_GIVEN');
      if (gap > 0 && !pick) out.warnings.push('EMERGENCY_GAP_UNFUNDED_RATES_MISSING');
      else if (gap > 0) take('EMERGENCY_' + pick[0], gap, me + ' x ' + months + ' months - existing ' + (num(p.emergency_fund_existing) || 0), { postTaxPct: pick[1].postTaxPct, math: pick[1].math });
    }

    // 2. Known short-term need: arbitrage vs FD on a post-tax basis for that horizon. AS-59: with the dated constants (tax.tc)
    // both come from idleCashCompare, the table on the same page: exit load, STT, surcharge, exemption - one answer.
    if (typeof p.short_term_need !== 'object' && isGiven(p.short_term_need)) { out.warnings.push('AMOUNT_NOT_READABLE:short_term_need'); return stopHere(); }
    var st = p.short_term_need || {};
    if (noAmount('short_term_need.amount', st.amount)) return stopHere();
    if (num(st.amount) > 0) {
      var hasMonths = num(st.months) !== null && num(st.months) > 0;      // 09-17 (g): no horizon -> FD only, and said
      if (!hasMonths) out.warnings.push('SHORT_TERM_MONTHS_MISSING');
      var sAmt = left > 0 ? Math.min(left, num(st.amount)) : num(st.amount), fd2 = null, ar = null;
      var ic = hasMonths && tax && tax.tc && isDate(opts.today) ? idleCashCompare(sAmt, needDays(opts.today, num(st.months)), rates, tax.tc,
        { today: opts.today, slabRatePct: tax.slabRatePct, surchargePct: tax.surchargePct, ltcgExemptionRemaining: tax.ltcgExemptionRemaining }) : null;
      if (ic && ic.ok) ic.rows.forEach(function (r) {
        var x = { ok: r.ok, postTaxPct: r.post_tax_pct, math: r.math, net: r.net_gain };
        if (r.product === 'FD') fd2 = x; else if (r.product === 'ARBITRAGE') ar = x;
      });
      else {
        fd2 = postTaxYield('FD', rateOf(rates.FD), tax);
        ar = postTaxYield('ARBITRAGE', rateOf(rates.ARBITRAGE), tax, { holdingMonths: st.months, amount: sAmt });
      }
      if (!fd2.ok && !ar.ok) out.warnings.push('SHORT_TERM_RATES_MISSING');
      else {
        var useAr = ar.ok && (!fd2.ok || (ic && ic.ok ? ar.net > fd2.net : ar.postTaxPct > fd2.postTaxPct));
        var chosen = useAr ? ar : fd2;
        take(useAr ? 'SHORT_TERM_ARBITRAGE' : 'SHORT_TERM_FD', num(st.amount),
          (hasMonths ? 'need in ' + st.months + ' months' : 'number of months not given, so FD only') + '; FD ' + (fd2.ok ? fd2.postTaxPct + '%' : 'n/a') + ' vs arbitrage ' + (ar.ok ? ar.postTaxPct + '%' : 'n/a') + ' post-tax',
          { postTaxPct: chosen.postTaxPct, math: chosen.math });
      }
    }

    // 3. PPF (annual cap is an input so a rule change does not need a code change)
    if (noAmount('ppf_planned_this_fy', p.ppf_planned_this_fy)) return stopHere();
    var cap = num(tax && tax.ppfAnnualCap), planned = num(p.ppf_planned_this_fy) || 0, paid = num(p.ppf_contributed_this_fy) || 0;
    if (planned > 0 && noAmount('ppf_contributed_this_fy', p.ppf_contributed_this_fy)) return stopHere();
    if (planned > 0) {
      if (cap === null) out.warnings.push('PPF_CAP_MISSING');
      else if (rateOf(rates.PPF) === null) out.warnings.push('PPF_RATE_MISSING');
      else {
        if (!isGiven(p.ppf_contributed_this_fy)) out.warnings.push('PPF_CONTRIBUTED_NOT_GIVEN');
        take('PPF', Math.min(planned, Math.max(0, cap - paid)), 'planned ' + planned + ', room ' + Math.max(0, cap - paid), { postTaxPct: rateOf(rates.PPF) });
      }
    }

    // 4. NPS (non-government subscriber: normal exit at 60, on retirement or after 15 years, reg. 4(1)(a) of the PFRDA exit
    // regulations as amended, Gazette no. 808 of 15 Dec 2025, F. No. PFRDA/16/14/06/0009/2018-REG-EXIT,
    // read 22 Dec 2026 in a Railway Board circular's copy, not on pfrda.org.in; deduction depends on regime - verify)
    if (noAmount('nps_planned_this_fy', p.nps_planned_this_fy)) return stopHere();
    var nps = num(p.nps_planned_this_fy) || 0;
    if (nps > 0) take('NPS_TIER1', nps, 'planned this FY; locked in: normal exit at 60 or after 15 years in NPS - verify', { taxNote: p.tax_regime === 'old' ? 'Old regime: check the 80CCD(1B) equivalent under the Income-tax Act 2025 - VERIFY' : 'New regime: own contribution usually gives no deduction - VERIFY' });

    // 5. Remainder -> equity per Jay's own split. D13 (reworded 9 Dec 2026): Jay decides his own real-money
    // amounts; the backtest verdict and the audit are a quality score he reads on the Performance page, NOT a
    // lock, so the stock-model share is never blocked here. PROJECT_MASTER section 2, principle 1: the planner's
    // default is "stock model at most 20% of equity unless Jay sets another amount in his private profile"
    // (optional allocation.satellite_cap_pct). The staged plan stays a suggestion on the satellite row: start
    // with 25% of the amount assigned, the rest in a Nifty 50 index fund, add 25% a quarter.
    var sp = p.equity_split || {}, ip = num(sp.index_pct), fp = num(sp.flexi_pct), sat = num(sp.satellite_pct) || 0;
    if (left > 0) {
      if (ip === null || fp === null || Math.abs(ip + fp + sat - 100) > 0.01) {
        out.warnings.push('EQUITY_SPLIT_NOT_SET');
        take('EQUITY_UNASSIGNED', left, 'set equity_split in user_profile.json (index + flexi + satellite = 100)');
      } else {
        var total = left, satUsed = sat, capPct = num(p.satellite_cap_pct);
        if (capPct === null || capPct < 0 || capPct > 100) {
          if (p.satellite_cap_pct !== undefined && p.satellite_cap_pct !== null) out.warnings.push('SATELLITE_CAP_INVALID');
          capPct = SATELLITE_DEFAULT_CAP_PCT;
        }
        if (sat > capPct) { out.warnings.push('SATELLITE_CAPPED_AT_' + capPct + 'PCT'); satUsed = capPct; }
        var toIndex = ip + (sat - satUsed);
        take('EQUITY_INDEX_SIP', total * toIndex / 100, toIndex + '% of remainder' + (sat !== satUsed ? ' (includes ' + (sat - satUsed) + '% moved from satellite)' : ''));
        take('EQUITY_FLEXI_SIP', total * fp / 100, fp + '% of remainder');
        if (satUsed > 0) {
          var satAmt = total * satUsed / 100;
          // SW-3 (G070 planner part; D39, D66, P1, D115 (5)): real money goes to the DIY stock model only while latest.json
          // switch_on is MET (status MET and tests 1-3 MET - switchOnGate, the same rule the BUY tickets use). NOT_MET,
          // missing or malformed = fail closed: the satellite share goes to the factor index funds named by the block's
          // satellite_until_met (EQUITY_SATELLITE_FACTOR_INDEX), the stock model stays model only (paper). model_capital
          // keeps the amount the model is sized on, so the tickets can say 'model only' (they give no quantity).
          var sw = switchOnGate(opts.switch_on);
          if (sw.met) take('EQUITY_SATELLITE_STOCK_MODEL', satAmt, satUsed + '% of remainder (your own split; cap ' + capPct + '%); max 5% per stock, 20 stocks; switch-on rule MET (D39)',
            { staged: { first_pct: SATELLITE_STAGE_PCT, first_amount: round2(satAmt * SATELLITE_STAGE_PCT / 100), rest_amount: round2(satAmt * (100 - SATELLITE_STAGE_PCT) / 100) } });
          else {
            out.warnings.push('SWITCH_ON_NOT_MET');
            take(SATELLITE_UNTIL_MET, satAmt, satUsed + '% of remainder (your own split; cap ' + capPct + '%): ' + SWITCH_ON_OFF_TEXT +
              ' - this share goes to factor index funds, 50/50 NIFTY200 Momentum 30 and NIFTY200 Quality 30 (D66), until the switch-on rule is MET (' + sw.reason + ')',
              { switch_on: 'NOT_MET', switch_on_reason: sw.reason, model_capital: round2(satAmt), split: { momentum_pct: 50, quality_pct: 50 } });
          }
        }
      }
    }
    return stopHere();
  }

  /* ---------- underwater triage (shared rule table, vectors TV1-TV10) ---------- */
  var TRIAGE_LOSS_PCT = 15, TRIAGE_LOSS_INR = 300000, FRESH_MONEY_RANK = 40;
  var SUSPECTED_FLAG_NOTE = 'SUSPECTED red flag: check before deciding; no new buys (D20)';
  // opts: { holdRank, gainsAvailable: 'STCG' | 'LTCG_ABOVE_EXEMPTION' | null,
  //         tax: { stcgRatePct, ltcgRatePct, cessPct, longTermMonths, source, asof },
  //         redFlags: latest.json 2.1 red_flags[] rows,
  //         booked: { realised, carried, tc, surchargePct } = your booked figures (profile tax.realised_this_fy ...): with
  //         them the harvest value = tax(booked) - tax(booked + this loss), as the harvest preview (09-10) }
  // Step 1 (amended D20, lead decision 8 Dec 2026): only a CONFIRMED red_flags[] row for the symbol
  // ends triage with EXIT. A SUSPECTED row or a 2.0 triage_inputs.red_flags entry (no level) never
  // forces a sale: triage continues with steps 2-3 and the result carries flag_note.
  function triage(holding, price, row, today, portfolioValue, opts) {
    opts = opts || {};
    var px = rateOf(price);
    var res = { id: holding.id, type: holding.type, decision: null, step: null, reasons: [], real_trading_authorized: false };
    if (px === null) { res.decision = 'NEEDS_DATA'; res.reasons.push('PRICE_MISSING'); return res; }
    // WEB-01: quantity and cost per share come from position() - the same pair the stop, value and weight use.
    var pos = position(holding, row);
    if (!pos.ok) { res.decision = 'NEEDS_DATA'; res.reasons.push('COST_BASIS_CHECK:' + pos.cb.reason); return res; }
    holding = pos.holding;
    if (pos.cb.later_events.length) res.reasons.push('SPLIT_OR_BONUS_AFTER_BUY_READ_AS_BROKER_SHOWS');
    var cost = holding.quantity * holding.avg_cost, value = holding.quantity * px;
    res.cost = round2(cost); res.value = round2(value); res.pnl = round2(value - cost);
    res.pnl_pct = round2((value / cost - 1) * 100);
    if (num(portfolioValue) > 0) {
      res.weight_pct = round2(value / portfolioValue * 100);
      if (holding.type === 'STOCK' && res.weight_pct > 25) res.reasons.push('CONCENTRATION_OVER_25PCT');
    }
    var t = opts.tax || {};
    if (isSlabFund(holding)) res.reasons.push(holding.mf_kind === 'commodity' ? 'COMMODITY_FUND_NOT_EQUITY_TERMS' : 'DEBT_OR_LIQUID_FUND_SLAB_RATE_NOT_EQUITY_TERMS');
    else if (holding.buy_date) {
      res.holding_months = monthsBetween(holding.buy_date, today);
      var tt = taxTerm(holding.buy_date, today, t.longTermMonths);
      res.loss_kind = tt.term;
      if (!tt.term) res.reasons.push('TAX_TERM_UNKNOWN:' + tt.reason);
    } else res.reasons.push('BUY_DATE_MISSING_TAX_TERM_UNKNOWN');
    var loss = cost - value;
    if (!(res.pnl_pct < -TRIAGE_LOSS_PCT || loss > TRIAGE_LOSS_INR)) {
      res.decision = 'NOT_TRIGGERED';
      res.reasons.push('TRIGGER: loss > ' + TRIAGE_LOSS_PCT + '% or > Rs ' + TRIAGE_LOSS_INR);
      return res;
    }
    if (holding.type === 'MF') { res.decision = 'REVIEW_MANUALLY'; res.reasons.push('MF_NOT_RANKED_COMPARE_TO_BENCHMARK'); return res; }
    var ti = row && row.triage_inputs;
    if (!ti) { res.decision = 'NEEDS_DATA'; res.reasons.push('NOT_IN_LATEST_JSON_WATCHLIST'); return res; }
    var rows21 = (opts.redFlags || []).filter(function (f) { return f && f.symbol === holding.id; });
    var confirmed = rows21.filter(function (f) { return f.level === 'CONFIRMED'; }).map(function (f) { return f.type; });
    var suspected = rows21.filter(function (f) { return f.level !== 'CONFIRMED'; }).map(function (f) { return f.type; })
      .concat(ti.red_flags || []).filter(function (x, i, a) { return x && a.indexOf(x) === i; });
    if (!confirmed.length && suspected.length) {
      res.flag_note = SUSPECTED_FLAG_NOTE;
      res.reasons.push('RED_FLAG_SUSPECTED:' + suspected.join(','));
    }
    if (confirmed.length) { res.decision = 'EXIT_HARVEST'; res.step = 1; res.reasons.push('RED_FLAG_CONFIRMED:' + confirmed.join(',')); }
    else if (row.decision === 'INSUFFICIENT_DATA') {
      res.decision = 'NEEDS_DATA'; res.reasons.push('MODEL_INPUTS_MISSING:' + (row.missing || row.reasons || []).join(','));
      return res;
    } else if (ti.below_200dma === null || ti.below_200dma === undefined || num(ti.return_12m_pct) === null) {
      res.decision = 'NEEDS_DATA';
      if (ti.below_200dma === null || ti.below_200dma === undefined) res.reasons.push('MISSING:below_200dma');
      if (num(ti.return_12m_pct) === null) res.reasons.push('MISSING:return_12m_pct');
      return res;
    } else {
      var rank = num(ti.rank); // null here = a failed gate (e.g. pledge) = "model would not buy"
      var holdRank = num(opts.holdRank) || FRESH_MONEY_RANK;
      var outside = rank === null || rank > holdRank;
      if (ti.below_200dma && num(ti.return_12m_pct) < 0 && outside) {
        res.decision = 'EXIT_HARVEST'; res.step = 2; res.reasons.push('BROKEN_TREND_AND_RANK_' + (rank === null ? 'NONE' : rank));
      } else if (!outside) {
        res.decision = 'TURNAROUND_HOLD'; res.step = 3; res.reasons.push('FRESH_MONEY_TEST_PASSED_RANK_' + rank);
        if (ti.below_200dma) res.reasons.push('TREND_STILL_BELOW_200DMA_NO_AVERAGING_DOWN');
      } else {
        res.decision = 'EXIT_HARVEST'; res.step = 3; res.reasons.push('FRESH_MONEY_TEST_FAILED_RANK_' + (rank === null ? 'NONE' : rank));
      }
    }
    // AS-56: the same checks that make Today's list say WATCH. Cost and price are not comparable (or, for a demerger before the
    // buy date, the trend and rank are not): no exit from this loss. Step 1 (a CONFIRMED red flag) stays EXIT, without a rupee figure.
    var basis = [demergerAlert(holding, row), cashEventAlert(holding, row), priceJumpAlert(holding, row)].filter(function (a) { return a && !(res.step === 1 && a.rank_only); });
    if (res.decision === 'EXIT_HARVEST' && basis.length) {
      basis.forEach(function (a) { res.reasons.push('COST_BASIS_CHECK:' + a.code + (a.dates.length ? '_' + a.dates.join('_') : '')); });
      res.harvest_value = null;
      res.harvest_math = 'Not worked out: check the cost basis first (see the note of this stock on Today\'s list).';
      if (res.step !== 1) { res.decision = 'WATCH'; res.step = null; }
      return res;
    }
    if (res.decision === 'EXIT_HARVEST') {
      if (res.loss_kind === 'SHORT_TERM') res.reasons.push('SELL_BEFORE_12_MONTHS_STCL_OFFSETS_STCG_AND_LTCG');
      var cess = num(t.cessPct);
      var ratePct = opts.gainsAvailable === 'STCG' ? num(t.stcgRatePct) : opts.gainsAvailable === 'LTCG_ABOVE_EXEMPTION' ? num(t.ltcgRatePct) : null;
      // WEB-19: the carry-forward period is data (tax_constants loss_carry_forward_years), never typed here.
      var cf = num(t.lossCarryForwardYears), cfTxt = cf !== null ? cf + ' years' : 'the years the law allows (not in the data)';
      var bk = opts.booked && opts.booked.realised ? opts.booked : null, noDate = !isDate(holding.buy_date);
      if (noDate || (bk && !res.loss_kind)) {                   // AS-51: never a figure or a term guessed for a lot without a buy date
        res.harvest_value = null;
        res.harvest_math = 'Not worked out: without a buy date it is not known whether the loss is short-term or long-term.';
      } else if (bk) {
        var b0 = gainsSetOff(bk.realised, bk.carried, bk.tc, { surchargePct: bk.surchargePct });
        var b1 = gainsSetOff(addPos(bk.realised, res.loss_kind === 'LONG_TERM' ? { ltcl: loss } : { stcl: loss }), bk.carried, bk.tc, { surchargePct: bk.surchargePct });
        if (!b0.ok || !b1.ok) { res.harvest_value = null; res.reasons.push('TAX_INPUTS_MISSING_FOR_HARVEST_VALUE'); }
        else {
          var kept = round2(b1.carry_forward.stcl + b1.carry_forward.ltcl - b0.carry_forward.stcl - b0.carry_forward.ltcl);
          res.harvest_value = round2(b0.tax_raw - b1.tax_raw);
          res.harvest_math = 'Tax on what you booked this FY Rs ' + b0.tax + ' -> Rs ' + b1.tax + ' with this loss of Rs ' + round2(loss) + (kept > 0.005 ? '; Rs ' + kept + ' of the loss is carried forward ' + cfTxt + ' (ITR on time)' : '') + '.';
        }
      } else if (opts.gainsAvailable === 'STCG' && res.loss_kind === 'LONG_TERM') {
        res.harvest_value = 0;
        res.harvest_math = 'A long-term loss cannot be set off against short-term gains: saves Rs 0 against STCG; it can offset LTCG or carry forward ' + cfTxt + ' (ITR on time).';
      } else if (!opts.gainsAvailable) {
        res.harvest_value = 0;
        res.harvest_math = 'No gains to offset this FY: saves Rs 0 now; the loss carries forward ' + cfTxt + ' if the ITR is filed on time.';
      } else if (ratePct === null || cess === null || !t.source || !t.asof) {
        res.harvest_value = null; res.reasons.push('TAX_INPUTS_MISSING_FOR_HARVEST_VALUE');
      } else {
        res.harvest_value = round2(loss * ratePct / 100 * (1 + cess / 100));
        res.harvest_math = 'At most Rs ' + round2(loss) + ' x ' + ratePct + '% x ' + (1 + cess / 100) + ' = Rs ' + res.harvest_value + ', only if you booked at least that much gain this FY (enter tax.realised_this_fy in your profile for the exact figure).';
      }
      res.tax_note = (noDate ? 'Buy date missing: not known whether the loss is short-term or long-term. Add buy_date to this holdings.csv row.'
        : !res.loss_kind ? 'Not known whether the loss is short-term or long-term (tax constants not available).'
        : res.loss_kind === 'LONG_TERM'
        ? 'Long-term capital loss: set off only against long-term gains.'
        : 'Short-term capital loss: set off against short- and long-term gains.') +
        ' No written wash-sale rule in India, but avoid same-day rebuy; consider moving to the core index fund. Confirm with a CA.';
    }
    return res;
  }

  /* ---------- stop-loss distance (D22 b) ---------- */
  // rules = latest.json sell_rules { stop_loss_from_entry_pct, stop_loss_from_high_pct }
  // The hit test compares the close with the UNROUNDED stop (review NIT, PR #8); the stop is
  // rounded to 2 decimals only for display, so a one-paisa rounding can never flip the result.
  function stopDistance(entry, close, highestClose, rules) {
    var e = num(entry), c = num(close), h = num(highestClose), r = rules || {};
    var pe = num(r.stop_loss_from_entry_pct), ph = num(r.stop_loss_from_high_pct);
    var out = { ok: true };
    if (c === null || c <= 0) return { ok: false, reason: 'CLOSE_MISSING' };
    if (e !== null && e > 0 && pe !== null) {
      var es = e * (1 - pe / 100);
      out.entry_stop = round2(es);
      out.below_entry_pct = round2((1 - c / e) * 100);
      out.entry_room_pct = round2((c - es) / c * 100);
      out.entry_hit = c <= es + 1e-9;
    } else out.entry_reason = pe === null ? 'RULE_NOT_AVAILABLE' : 'ENTRY_MISSING';
    if (h !== null && h > 0 && ph !== null) {
      var ts = h * (1 - ph / 100);
      out.trail_stop = round2(ts);
      out.below_high_pct = round2((1 - c / h) * 100);
      out.trail_room_pct = round2((c - ts) / c * 100);
      out.trail_hit = c <= ts + 1e-9;
    } else out.trail_reason = ph === null ? 'RULE_NOT_AVAILABLE' : 'HIGHEST_CLOSE_NOT_AVAILABLE';
    return out;
  }

  /* ---------- cost basis vs split/bonus: ONE convention per row (D22 b; audit 9 Dec 2026, WEB-01) ----------
   * latest.json closes are split/bonus ADJUSTED. A holdings row says how its own numbers are written
   * (optional holdings.csv column cost_basis):
   *   broker_adjusted (DEFAULT) - quantity and avg_cost are what the broker shows today, already adjusted for
   *       every split and bonus. They are used as given everywhere and NEVER multiplied by a factor.
   *   original - the lot as bought. BOTH numbers are adjusted with the product of the NSE adjustment factors
   *       (1:1 bonus 0.5, 1->5 split 0.2) of every SPLIT/BONUS with buy_date < ex_date <= the close date:
   *       quantity / factor and cost x factor (the total cost never changes), and only when the data proves the
   *       window [buy_date, close date] was checked (latest.json 2.1 watchlist[].corporate_actions =
   *       { checked_from, checked_to, events: [{ ex_date, kind, factor }] }).
   * The pair { quantity, entry } returned here is the only pair used for P&L, value, weight, triage, the stops,
   * the harvest value and the after-cost check (position() below).
   * status: AS_GIVEN (broker_adjusted) | NONE (original, checked, nothing to adjust) | ADJUSTED |
   *         UNKNOWN_FACTOR | CANNOT_TELL. usable = AS_GIVEN, NONE or ADJUSTED; otherwise entry and quantity are
   *         null and the row shows "check cost basis" instead of a number.
   * FILE_BEFORE_SPLIT (09-3, broker_adjusted): a split/bonus after the holdings file's own date (or no date set), or up to
   *         SPLIT_CREDIT_DAYS before it (audit 1, P10-1): not usable, WATCH "check cost basis", the price rules (both stops, trim)
   *         off - never a SELL from the entry stop. load_from = the first day of a file that surely holds the new shares. The days count
   *         from the first day on which the share is traded again (event.traded_from, LA10-2): after a merger of shares (10 old = 1 new)
   *         it stands still for days, and the broker shows the old shares that long.
   * trail_ok is false when a split/bonus after the buy has no published factor (the history may be unadjusted).
   * PRICE_JUMP_REVIEW (07-2, both conventions): a price jump after the buy date that no corporate action explains (row flag
   *         CA_RESIDUAL_REVIEW): not usable - the price may include a split or bonus nobody published.
   * later_events (broker_adjusted only) lists the splits/bonuses after the buy date the data knows of, so the
   * page can remind Jay that the row is read as the broker shows it. */
  var CA_KINDS = { SPLIT: 1, BONUS: 1 };
  // P10-1: a broker shows the new shares only when they are credited: a bonus one working day after the record date and free to trade
  // the day after (SEBI circular of 16 Sep 2024), a split up to two working days. 5 calendar days hold a weekend and one holiday.
  var SPLIT_CREDIT_DAYS = 5;
  // 07-2 / G034 on Jay's own lots: a jump in the price that no corporate action explains (engine row flag or reason
  // CA_RESIDUAL_REVIEW, store flag UNEXPLAINED_MOVE) after the buy date may be a split or bonus the price data missed. Every
  // comparison across it is unsafe: null = no such jump for this lot (also when the lot was bought on or after it, and when
  // its row says cost_basis_checked=yes and the jump is over OLD_JUMP_DAYS old: older than every price the rules look back on).
  // A share outside the list (LA10-6): its price file drops every close from before the jump, so "yes" counts at once, in a file of that
  // day or a later one: a newer jump asks again. Nothing else ends the check: a demerger never changes the number of shares.
  var OLD_JUMP_DAYS = 400;
  function priceJump(holding, row) {
    if (!holding || holding.type !== 'STOCK' || !row) return null;
    var buy = holding.buy_date, asof = isDate(row.asof) ? row.asof : null, all = [], bare = false;
    (row.flags || []).concat(row.reasons || []).forEach(function (f) {
      var p = String(f).split(/\s+/);
      if (p[0] !== 'CA_RESIDUAL_REVIEW' && p[0] !== 'UNEXPLAINED_MOVE') return;
      if (isDate(p[1])) { if (all.indexOf(p[1]) < 0) all.push(p[1]); } else bare = true;
    });
    if (!all.length) return bare ? { dates: [] } : null;
    var checked = holding.cost_basis_checked === true && asof ? addDays(asof, -OLD_JUMP_DAYS) : null;
    if (isDate(row.outside_since) && holding.cost_basis_checked === true) checked = holding.file_asof === undefined ? '9999' : isDate(holding.file_asof) ? addDays(holding.file_asof, 1) : null;
    var after = all.filter(function (d) { return (!isDate(buy) || d > buy) && (!asof || d <= asof) && (!checked || d >= checked); });
    return after.length ? { dates: after.sort() } : null;
  }
  // audit 1 (P10-8): NSE prints a split or bonus factor with 4 decimals (0.3333 = 1/3). -> [old, new], the fraction of whole numbers up
  // to 100 behind it (two of them are never both within half a step of a 4-decimal number), or null: then the number itself counts.
  function factorParts(x) {
    var near = Math.abs(x * 1e4 - Math.round(x * 1e4)) < 1e-6 ? 0.00005 + 1e-9 : 1e-7;
    for (var b = 1; b <= 100; b++) { var a = Math.round(x * b); if (a >= 1 && a <= 100 && Math.abs(a / b - x) <= near) return [a, b]; }
    return null;
  }
  function tradedFrom(ev) { return isDate(ev.traded_from) && ev.traded_from > ev.ex_date ? ev.traded_from : ev.ex_date; }
  function costBasis(holding, row) {
    var cost = num(holding && holding.avg_cost), qty = num(holding && holding.quantity), buy = holding && holding.buy_date;
    var conv = holding && holding.cost_basis === 'original' ? 'original' : 'broker_adjusted';
    var out = { convention: conv, status: 'CANNOT_TELL', usable: false, factor: null, entry: null, quantity: null, avg_cost: cost,
      raw_quantity: qty, events: [], later_events: [], trail_ok: true, reason: null };
    if (cost === null || cost <= 0) { out.reason = 'AVG_COST_MISSING'; return out; }
    var jump = priceJump(holding, row);
    if (jump) { out.status = 'PRICE_JUMP_REVIEW'; out.reason = 'PRICE_JUMP_NOT_EXPLAINED'; out.trail_ok = false; out.jump_dates = jump.dates; return out; }
    var ca = row && row.corporate_actions;
    var closeDate = row && isDate(row.asof) ? row.asof : null;
    var published = !!(ca && isDate(ca.checked_from) && isDate(ca.checked_to) && Array.isArray(ca.events));
    function after(ev) { return ev && CA_KINDS[ev.kind] && isDate(ev.ex_date) && ev.ex_date > buy && ev.ex_date <= closeDate; }
    if (conv === 'broker_adjusted') {
      out.status = 'AS_GIVEN'; out.usable = true; out.factor = 1; out.entry = cost; out.quantity = qty;
      if (published && isDate(buy) && closeDate) {
        out.later_events = ca.events.filter(after);
        out.trail_ok = !out.later_events.some(function (ev) { var x = num(ev.factor); return x === null || x <= 0; });
      }
      // 09-3: 'as the broker shows it today' cannot be true for a file older than the split. holding.file_asof = the
      // date of the holdings file (null = Jay has not set it; undefined = the caller does not know about it: as before).
      if (holding.file_asof !== undefined && published && closeDate) {
        var from = isDate(holding.file_asof) ? holding.file_asof : null;
        var missed = ca.events.filter(function (ev) {
          return ev && CA_KINDS[ev.kind] && isDate(ev.ex_date) && ev.ex_date <= closeDate && (!isDate(buy) || ev.ex_date > buy) && (from === null || tradedFrom(ev) >= addDays(from, -SPLIT_CREDIT_DAYS)); });
        if (missed.length) {
          out.status = 'FILE_BEFORE_SPLIT'; out.usable = false; out.factor = null; out.entry = null; out.quantity = null; out.trail_ok = false;
          var lastEx = missed.map(tradedFrom).sort().pop();
          out.load_from = addDays(lastEx, SPLIT_CREDIT_DAYS + 1);
          out.events = missed; out.file_asof = from; out.reason = !from ? 'HOLDINGS_FILE_DATE_NOT_SET' : lastEx > from ? 'HOLDINGS_FILE_OLDER_THAN_SPLIT' : 'HOLDINGS_FILE_TOO_SOON_AFTER_SPLIT';
        }
        // D212: a share outside the engine's list (row.outside_since = the first day its splits were watched). A split between the
        // day of the file and that day would not be known: a newer file is asked for, never a stop-loss on two prices that differ.
        else if (isDate(row.outside_since) && (from === null || from < row.outside_since) && !(isDate(buy) && buy >= row.outside_since)) {
          out.status = 'FILE_BEFORE_PRICES'; out.usable = false; out.factor = null; out.entry = null; out.quantity = null; out.trail_ok = false;
          out.file_asof = from; out.reason = from ? 'HOLDINGS_FILE_OLDER_THAN_PRICES' : 'HOLDINGS_FILE_DATE_NOT_SET';
        }
      }
      return out;
    }
    if (!isDate(buy)) { out.reason = 'BUY_DATE_MISSING'; return out; }
    if (!published) { out.reason = 'CORPORATE_ACTIONS_NOT_PUBLISHED'; return out; }
    if (ca.checked_from > buy) { out.reason = 'CHECKED_ONLY_FROM_' + ca.checked_from; return out; }
    if (!closeDate) { out.reason = 'CLOSE_DATE_MISSING'; return out; }
    if (ca.checked_to < closeDate) { out.reason = 'CHECKED_ONLY_TO_' + ca.checked_to; return out; }
    var f = 1, unknown = false, near = 1e-6, q = qty !== null && qty > 0 ? qty : null;
    ca.events.forEach(function (ev) {
      if (!after(ev)) return;
      out.events.push(ev);
      var x = num(ev.factor);
      if (x === null || x <= 0) { unknown = true; return; }
      var ab = factorParts(x);
      f *= ab ? ab[0] / ab[1] : x;
      if (!ab) near = 0.001;                         // no such fraction: the 4 decimals are all there is, so a count close to a whole one is taken as whole
      if (q !== null) q = ab ? q * ab[1] / ab[0] : q / x;
    });
    if (unknown) { out.status = 'UNKNOWN_FACTOR'; out.reason = 'FACTOR_UNKNOWN'; out.trail_ok = false; return out; }
    out.factor = f;
    out.status = out.events.length && f !== 1 ? 'ADJUSTED' : 'NONE';
    out.usable = true;
    // The share count comes from the fraction behind NSE's 4 decimals. A part of a share stays as it is: it is made whole over all lots of
    // the demat together, not in one lot. The total cost (quantity x avg_cost) never changes; the cost per share follows.
    if (q !== null && Math.abs(q - Math.round(q)) <= near * q) q = Math.round(q);
    out.quantity = q;
    out.entry = q !== null ? qty * cost / q : cost * f;
    return out;
  }
  // The position every calculation uses (WEB-01): { ok, quantity, avg_cost, cost, holding, cb, label }.
  // cost is the total paid (unchanged by a split or bonus). holding is a copy of the row with the adjusted pair,
  // or null when the cost basis cannot be used (then nothing is computed from this row: "check cost basis").
  function position(holding, row) {
    var qty = num(holding && holding.quantity), cost = num(holding && holding.avg_cost);
    var cb = holding && holding.type === 'STOCK' ? costBasis(holding, row)
      : { convention: 'broker_adjusted', status: 'AS_GIVEN', usable: cost !== null && cost > 0, factor: 1, entry: cost, quantity: qty,
        avg_cost: cost, raw_quantity: qty, events: [], later_events: [], trail_ok: true, reason: cost !== null && cost > 0 ? null : 'AVG_COST_MISSING' };
    var ok = cb.usable && cb.quantity !== null && cb.quantity > 0;
    var label = cb.status === 'PRICE_JUMP_REVIEW' ? 'check by hand: price may include a split or bonus' : cb.convention === 'original'
      ? (cb.status === 'ADJUSTED' ? 'original lot, adjusted x' + round4(cb.factor)
        : cb.status === 'NONE' ? 'original lot, no split or bonus since the buy date'
          : 'original lot: split/bonus cannot be checked (' + cb.reason + ')')
      : cb.status === 'FILE_BEFORE_PRICES' ? 'load a newer holdings file: this one is older than the prices of this stock'
      : cb.status === 'FILE_BEFORE_SPLIT' ? 'check cost basis: a split/bonus on ' + cb.events.map(function (e) { return e.ex_date; }).join(', ') + ' may be missing in your file'
      : 'cost as your broker shows it';
    return { ok: ok, cb: cb, quantity: ok ? cb.quantity : null, avg_cost: ok ? cb.entry : null,
      cost: qty !== null && cost !== null ? qty * cost : null, label: label,
      holding: ok ? Object.assign({}, holding, { quantity: cb.quantity, avg_cost: cb.entry, cost_basis: 'broker_adjusted' }) : null };
  }
  // A debt or liquid fund (optional holdings.csv column mf_kind): gains are taxed at the slab rate, not as
  // equity STCG/LTCG, so no equity tax term, LTCG exemption or equity harvest value is worked out for it (WEB-13).
  // A gold or silver fund (commodity, D212) is no equity fund either; its own tax rule is not worked out here, and the texts say so.
  function isSlabFund(holding) { return !!holding && holding.type === 'MF' && (holding.mf_kind === 'debt' || holding.mf_kind === 'liquid' || holding.mf_kind === 'commodity'); }

  // G158 (AR-E17): dividend / rights factors the engine read from NSE's text (row flag "CASH_EVENT_FACTOR <ex> <KIND>
  // <factor>"): only a valid date on or before the row date and 0 < factor <= 1. -> [{ex_date, kind, factor}] by date.
  function cashEventFactors(row) {
    var out = [], asof = row && isDate(row.asof) ? row.asof : null;
    ((row && row.flags) || []).forEach(function (f) {
      var p = String(f).split(/\s+/), x = p.length === 4 && /^\d+(\.\d+)?$/.test(p[3]) ? Number(p[3]) : NaN;
      if (p[0] !== 'CASH_EVENT_FACTOR' || !isDate(p[1]) || (asof && p[1] > asof) || !(x > 0 && x <= 1)) return;
      out.push({ ex_date: p[1], kind: p[2], factor: x });
    });
    return out.sort(function (a, b) { return a.ex_date < b.ex_date ? -1 : a.ex_date > b.ex_date ? 1 : 0; });
  }
  // product of the factors with sinceDate < ex_date <= untilDate (no valid sinceDate: every factor up to untilDate)
  function factorProduct(factors, sinceDate, untilDate) {
    var f = 1;
    (factors || []).forEach(function (e) {
      if ((!isDate(sinceDate) || e.ex_date > sinceDate) && (!untilDate || e.ex_date <= untilDate)) f *= e.factor;
    });
    return f;
  }
  // G158: the factor Jay's entry is multiplied by for the stop-loss from entry - the read payouts after the buy date up to
  // the row date. Review I1: with NO buy date only the payouts of the last 365 days before the row date (no row date:
  // none) - every payout in the store's span would weaken the only price stop such a lot has, silently; sellAlerts
  // adds the INFO note CASH_FACTOR_NO_BUY_DATE. sellAlerts and the stop distance on My money both use this factor.
  function cashEntryFactor(holding, row) {
    var asof = row && isDate(row.asof) ? row.asof : null, buy = holding && holding.buy_date;
    if (isDate(buy)) return factorProduct(cashEventFactors(row), buy, asof);
    if (!asof) return 1;
    return factorProduct(cashEventFactors(row), addDays(asof, -366), asof);
  }
  // Highest close since a date from latest.json price_history ({dates:[...], closes:{SYM:[...]}}). G158: with
  // factors (cashEventFactors) each close on date d is multiplied by the factors with ex_date after d (up to the
  // last history date), so a dividend drop is no fall from the peak; without factors: unchanged.
  // SW-3 (G073; D22b, AB2-7, D115 (1)-(4)): peak_staircase first (data/latest_part2.json since Batch 6, G400). Its points are the strict suffix maxima of
  // the whole 5-year store (each higher than every later close), so the highest close since ANY buy date is the value of
  // the first point dated on or after it. The values already carry the read dividend / rights factors
  // (cash_factors_applied true): never multiplied again here. A buy date before the symbol's 'from' (store start, or the
  // latest unadjusted-demerger / CA-residual date) or after its 'last', a skipped symbol or a malformed block is not
  // answered: price_history as before (partly checked when it is shorter than the holding). Closes in price_history
  // dated after the staircase's asof (none on a normal file) are still looked at, so a newer close is never missed.
  // p = whole numbers: index into dates, paise, then for every further point: places later in dates, paise lower (exact, half the size).
  function staircaseHigh(st, symbol, sinceDate) {
    if (!st || typeof st !== 'object' || Array.isArray(st)) return { value: null, reason: 'PEAK_STAIRCASE_NOT_PUBLISHED' };
    if (st.cash_factors_applied !== true || (st.unit !== undefined && st.unit !== 'paise') || !Array.isArray(st.dates) || !st.symbols || typeof st.symbols !== 'object' || !isDate(st.asof))
      return { value: null, reason: 'PEAK_STAIRCASE_MALFORMED' };
    if (st.skipped && typeof st.skipped === 'object' && st.skipped[symbol] !== undefined) return { value: null, reason: 'PEAK_STAIRCASE_SKIPPED: ' + String(st.skipped[symbol]) };
    var s = st.symbols[symbol];
    if (!s || typeof s !== 'object' || !Array.isArray(s.p) || !s.p.length || !isDate(s.from) || !isDate(s.last)) return { value: null, reason: 'PEAK_STAIRCASE_NO_SYMBOL' };
    if (sinceDate < s.from) return { value: null, reason: 'PEAK_STAIRCASE_STARTS_' + s.from };
    if (sinceDate > s.last) return { value: null, reason: 'PEAK_STAIRCASE_ENDS_' + s.last };
    var ix = 0, paise = 0, prevD = null, p = s.p;
    if (st.unit === undefined) p = p.reduce(function (o, q, k) {         // [index, rupees] pairs: a list written before Batch 6
      var a = Array.isArray(q) ? q : [], b = k ? s.p[k - 1] : [0, 0], y = Math.round(a[1] * 100);
      return o.concat(a[0] - b[0], k ? Math.round(b[1] * 100) - y : y);
    }, []);
    for (var i = 0; i < p.length; i += 2) {
      var step = p[i], x = p[i + 1];
      if (!Number.isInteger(step) || !Number.isInteger(x) || step < (i ? 1 : 0) || x < 1) return { value: null, reason: 'PEAK_STAIRCASE_MALFORMED' };
      ix += step; paise = i ? paise - x : x;
      var d = st.dates[ix];
      if (!isDate(d) || paise < 1 || (prevD !== null && d <= prevD)) return { value: null, reason: 'PEAK_STAIRCASE_MALFORMED' };
      prevD = d;
      if (d >= sinceDate) return { value: paise / 100, date: d, asof: st.asof };
    }
    return { value: null, reason: 'PEAK_STAIRCASE_ENDS_' + s.last };
  }
  function highestCloseSince(history, symbol, sinceDate, factors, staircase) {
    if (staircase !== undefined && staircase !== null && isDate(sinceDate)) {
      var sh = staircaseHigh(staircase, symbol, sinceDate);
      if (sh.value !== null) {
        var best2 = sh.value, bestDate = sh.date, h = history && history.dates && history.closes ? history : null, c2 = h && h.closes[symbol];
        if (c2) {
          var lastH = h.dates[h.dates.length - 1];
          for (var j = 0; j < h.dates.length && j < c2.length; j++) {
            if (h.dates[j] > sh.asof && h.dates[j] >= sinceDate && num(c2[j]) !== null) {
              var v2 = factors && factors.length ? c2[j] * factorProduct(factors, h.dates[j], lastH) : c2[j];
              if (v2 > best2) { best2 = v2; bestDate = h.dates[j]; }
            }
          }
        }
        var to = c2 && h.dates[h.dates.length - 1] > sh.asof ? h.dates[h.dates.length - 1] : sh.asof;
        return { value: best2, partial: false, from: sinceDate, to: to, source: 'peak_staircase', peak_date: bestDate };
      }
      var fb = highestCloseSince(history, symbol, sinceDate, factors);
      fb.staircase_reason = sh.reason;
      return fb;
    }
    if (!history || !history.dates || !history.closes || !history.closes[symbol] || !isDate(sinceDate)) return { value: null, reason: 'PRICE_HISTORY_NOT_AVAILABLE' };
    var d = history.dates, c = history.closes[symbol], best = null, last = d[d.length - 1];
    for (var i = 0; i < d.length && i < c.length; i++) {
      if (d[i] >= sinceDate && num(c[i]) !== null) {
        var v = factors && factors.length ? c[i] * factorProduct(factors, d[i], last) : c[i];
        if (best === null || v > best) best = v;
      }
    }
    if (best === null) return { value: null, reason: 'NO_CLOSES_SINCE_ENTRY' };
    // partial = the holding is older than the published history (about 260 sessions): the true highest close
    // since entry may be higher, so the trailing stop is only partly checked (audit WEB-09).
    var partial = d[0] > sinceDate;
    return { value: best, partial: partial, from: partial ? d[0] : sinceDate, to: d[d.length - 1], source: 'price_history' };
  }

  /* ---------- sell alerts on a held stock (D22) ---------- */
  // ctx: { today, weightPct, highest: {value, partial}, rules: sell_rules, tax: {longTermMonths},
  //        redFlags: latest.json 2.1 red_flags[] rows,
  //        weeklyCheck: latest.json pipeline_status.sources.engine_mode.weekly_check (true only when the file's
  //                     close is the week's last session),
  //        weeklyRanks: latest.json weekly_ranks (P12-2, D250: the ranks of the last weekly check, on every other list),
  //        weeklyMissed: todays_list.weekly_check_missed (the date of a weekly check that did not take place),
  //        dataAsof: the close date of the list this row stands in (P10-4), sessionDate: actions_valid_from.session_date, the day
  //        a sale of this list takes place (P10-5), namedFlags: red_flags_unresolved[] rows that name this company (P11-2) }
  // Rank exit (D22a, audit WEB-07): the rule is WEEKLY (the week's last close, sold at the next open). The daily rank is only a
  // warning: outside the weekly check a rank worse than hold_rank is WATCH "exit applies if still worse at the
  // weekly check"; SELL (or the D22f LTCG delay) only when weeklyCheck is true, or when the last weekly check itself said so:
  // Jay, 30 Dec 2026 (D250): a rank sell of the weekly check stays, with the date of that check, until the next one.
  // Red flags (D20 as amended 8 Dec 2026, contract C3): only a 2.1 red_flags[] row for this symbol
  // with level CONFIRMED is a SELL (D22c). A SUSPECTED row, or a 2.0 triage_inputs.red_flags entry
  // (which has no level), is WATCH: it blocks new buys and needs confirmation, never a sale.
  // P12-2: what the last weekly check said about this holding -> { date, rank (null = no rank), sale_day } when its rank was
  // worse than the hold rank on that day, else null (also: not checked then, or bought after that close).
  function weeklyRankSell(holding, wr, hold) {
    if (!wr || typeof wr !== 'object' || !isDate(wr.date) || !isDate(wr.sale_day) || hold === null) return null;
    if (isDate(holding.buy_date) && holding.buy_date > wr.date) return null;
    var has = wr.ranks && Object.prototype.hasOwnProperty.call(wr.ranks, holding.id), rank = has ? num(wr.ranks[holding.id]) : null;
    if (rank !== null ? rank > hold : Array.isArray(wr.no_rank) && wr.no_rank.indexOf(holding.id) >= 0) return { date: wr.date, rank: rank, sale_day: wr.sale_day };
    return null;
  }
  function sellAlerts(holding, row, close, ctx) {
    ctx = ctx || {};
    var r = ctx.rules || {}, alerts = [];
    if (holding.type !== 'STOCK') return alerts;
    var hold = num(r.hold_rank);
    var cb = costBasis(holding, row);
    var entryOk = cb.usable;
    // An unknown factor may also mean the published history is not adjusted: no trailing check either.
    var high = cb.trail_ok ? ctx.highest && ctx.highest.value : null;
    // G158 (AR-E17): a read dividend / rights amount after the buy date (no buy date: every published factor - the
    // safe side, never a false SELL) adjusts the entry the stop-loss compares with, as the engine does
    var cf = cashEntryFactor(holding, row);
    // audit 1 (P10-4): no close on the day of the list (suspended, or its price was not stored): the engine checks no stop-loss, trim
    // or rank exit then (rules.py, DATA). A share outside the list has its own limit (outsideRow: 10 days).
    var old = !!row && !isDate(row.outside_since) && isDate(row.asof) && isDate(ctx.dataAsof) && row.asof < ctx.dataAsof && num(close) !== null;
    var stop = old ? { ok: false } : stopDistance(entryOk ? cb.entry * cf : null, close, high, r);
    var flags = (ctx.redFlags || []).filter(function (f) { return f && f.symbol === holding.id; });
    var tiFlags = row && row.triage_inputs && row.triage_inputs.red_flags || [];
    var confirmed = flags.filter(function (f) { return f.level === 'CONFIRMED'; });
    var suspected = flags.filter(function (f) { return f.level !== 'CONFIRMED'; }).map(function (f) { return f.type; }).concat(tiFlags);
    if (confirmed.length) alerts.push({ code: 'RED_FLAG_CONFIRMED', rule: 'D22c', severity: 'SELL', text: 'Confirmed red flag (' + confirmed.map(function (f) { return f.type; }).join(', ') + '): research label SELL at the next open.' });
    else if (suspected.length) alerts.push({ code: 'RED_FLAG_SUSPECTED', rule: 'D20', severity: 'WATCH', text: 'Suspected red flag (' + suspected.filter(function (x, i, a) { return x && a.indexOf(x) === i; }).join(', ') + '), not confirmed: it blocks new buys and needs confirmation (an official item, a hard event or, for a serious event type, a second paper) before any sale. Watch it.' });
    // audit 1 (P11-2): a flag of the papers on a company outside the list, whose name is that of this holding. Never a forced sale (D212 (3)).
    else if ((ctx.namedFlags || []).length) alerts.push({ code: 'RED_FLAG_SUSPECTED', rule: 'D20', severity: 'WATCH', text: 'Possible bad news: the papers name ' + ctx.namedFlags[0].company_text + ' (' +
      ctx.namedFlags.map(function (f) { return String(f.type || '').replace(/_/g, ' '); }).filter(function (x, i, a) { return x && a.indexOf(x) === i; }).join(', ') + '). The engine does not follow this stock, so nothing confirms it and no sale is asked for. Read it before you decide.' });
    if (old) alerts.push({ code: 'PRICE_MISSING', rule: 'DATA', severity: 'WATCH', text: 'No close of ' + plainDate(ctx.dataAsof) + ' for this stock, the last one is of ' + plainDate(row.asof) + ': the stop-losses, the trim and the rank exit are not checked today.' });
    var adj = cb.status === 'ADJUSTED' ? '; original lot: entry Rs ' + round2(cb.avg_cost) + ' adjusted for split/bonus x ' + round4(cb.factor) + ' = Rs ' + round2(cb.entry) : '';
    var asBroker = cb.convention === 'broker_adjusted' && cb.later_events.length ? ' A split/bonus came after your buy date: if this row is the lot as you bought it, this alert is false - add cost_basis=original.' : '';
    var cfTxt = cf !== 1 ? '; dividend/rights adjusted x' + round4(cf) + ' = Rs ' + round2(cb.entry * cf) : '';
    if (stop.ok && stop.entry_hit) alerts.push({ code: 'STOP_LOSS_ENTRY', rule: 'D22b', severity: 'SELL', text: 'Close is ' + stop.below_entry_pct + '% below entry (stop ' + num(r.stop_loss_from_entry_pct) + '%' + adj + cfTxt + ').' + asBroker });
    // review M7: say so when the peak was dividend / rights adjusted (a published factor after the buy date)
    var peakAdj = isDate(holding.buy_date) && cashEventFactors(row).some(function (e) { return e.ex_date > holding.buy_date; });
    if (stop.ok && stop.trail_hit) alerts.push({ code: 'STOP_LOSS_TRAIL', rule: 'D22b', severity: 'SELL', text: 'Close is ' + stop.below_high_pct + '% below the highest close since entry' + (peakAdj ? ' (dividend/rights adjusted peak)' : '') + ' (stop ' + num(r.stop_loss_from_high_pct) + '%)' + (ctx.highest && ctx.highest.partial ? ' - at least; history is shorter than the holding' : '') + '.' });
    // review I1: no buy date - the entry stop is adjusted only for the last year's payouts; ask for the buy date
    if (!isDate(holding.buy_date) && cashEventFactors(row).length) alerts.push({ code: 'CASH_FACTOR_NO_BUY_DATE', rule: 'D22b', severity: 'INFO',
      text: 'No buy date in your file: the stop-loss from entry is adjusted only for dividend / rights payouts of the last year' + (cf !== 1 ? ' (x' + round4(cf) + ')' : '') + ', not for older ones. Add buy_date to this holdings.csv row for an exact stop-loss.' });
    var jump = priceJumpAlert(holding, row);          // 07-2: both stops (entry and high are null above) and the trim are off
    if (jump) alerts.push(jump);
    else if (row && cb.status === 'FILE_BEFORE_SPLIT') alerts.push({ code: 'COST_BASIS_CHECK', rule: 'D22b', severity: 'WATCH', text: 'Check cost basis: a split or bonus on ' +
      cb.events.map(function (e) { return e.ex_date; }).join(', ') + (cb.reason === 'HOLDINGS_FILE_TOO_SOON_AFTER_SPLIT' ? ' is only a few days older than your holdings file (' + cb.file_asof + '). Brokers show the new shares only some days later, so the quantity and cost in it may still be the old ones.' :
        cb.file_asof ? ' came after the date of your holdings file (' + cb.file_asof + '), so the quantity and cost in it are the old ones.' :
        ' may be missing in your holdings file, because the file has no date. Set the date of the file on My money; if it is too old,') + (cb.file_asof ? ' Load' : ' load') + ' a new file from your broker, dated ' + plainDate(cb.load_from) + ' or later.' +
      ' Until then the stop-losses and trim are off for this stock, and its value and P&L are not worked out.' });
    else if (row && cb.status === 'FILE_BEFORE_PRICES') alerts.push({ code: 'FILE_BEFORE_PRICES', rule: 'D212', severity: 'WATCH', text: (cb.file_asof ? 'Your holdings file is of ' + cb.file_asof : 'Your holdings file has no date') +
      ', and the splits and bonuses of this stock are watched only since ' + row.outside_since + '. Load a newer file from your broker: until then the stop-losses are off for this stock.' });
    else if (row && !entryOk) alerts.push({ code: 'COST_BASIS_CHECK', rule: 'D22b', severity: 'INFO', text: 'Check cost basis: this row is marked cost_basis=original and a split/bonus after purchase ' +
      (cb.status === 'UNKNOWN_FACTOR' ? 'on ' + cb.events.map(function (e) { return e.ex_date; }).join(', ') + ' has no published factor' : 'cannot be ruled out from the data (' + cb.reason + ')') +
      ', so its value, P&L, weight and the stop-loss from entry' + (cb.status === 'UNKNOWN_FACTOR' ? ' and the trailing stop are' : ' are') + ' not worked out. Enter the quantity and average cost your broker shows today (cost_basis=broker_adjusted, the default).' });
    // broker_adjusted (default) with a split/bonus after the buy date: remind that the row is read as the broker shows it.
    if (cb.convention === 'broker_adjusted' && cb.later_events.length) alerts.push({ code: 'COST_BASIS_AS_BROKER', rule: 'D22b', severity: 'INFO', text: 'Split/bonus after your buy date (ex-date ' +
      cb.later_events.map(function (e) { return e.ex_date + (num(e.factor) !== null ? ' x' + round4(e.factor) : ', factor not published'); }).join('; ') +
      '). Quantity and average cost are read as your broker shows them today (already adjusted) and are not multiplied. If this row is the lot as you bought it, add the column cost_basis=original.' +
      (cb.trail_ok ? '' : ' The trailing stop is not checked: the factor is not published, so the price history may be unadjusted.') });
    // The rank sell of a weekly check. at = { date, rank, sale_day }: the check and the first day on which its sale takes place.
    // D22f: the LTCG delay never applies to a stop-loss (D22b) or a CONFIRMED red flag (D22c).
    function rankSale(at, none, more) {
      var band = r.ltcg_delay_rank_band || [], days = num(r.ltcg_delay_days), tt = taxTerm(holding.buy_date, at.sale_day, ctx.tax && ctx.tax.longTermMonths);
      var hardSell = alerts.some(function (a) { return a.code === 'STOP_LOSS_ENTRY' || a.code === 'STOP_LOSS_TRAIL' || a.code === 'RED_FLAG_CONFIRMED'; });
      var when = isDate(at.date) ? { check_date: at.date, check_rank: at.rank } : {}, of = isDate(at.date) ? ' of ' + plainDate(at.date) : '';
      if (!hardSell && at.rank !== null && band.length === 2 && at.rank >= band[0] && at.rank <= band[1] && tt.term === 'SHORT_TERM' && days !== null && tt.days_to_long_term <= days) {
        alerts.push(Object.assign({ code: 'RANK_EXIT_DELAYED_FOR_LTCG', rule: 'D22f', severity: 'WATCH', text: 'Rank ' + at.rank + (more ? ' at the weekly check' + of : '') + ' (worse than ' + hold + ') but long-term from ' + tt.long_term_from + ' (' + tt.days_to_long_term + ' days' + (at.sale_day !== ctx.today ? ' after the sale day ' + plainDate(at.sale_day) : '') + '): the rank exit waits for LTCG' + (more ? '; the next weekly check decides.' : '.') }, when));
      } else alerts.push(Object.assign({ code: 'RANK_EXIT', rule: 'D22a', severity: 'SELL', text: 'Rank ' + (at.rank === null ? 'none' + none : at.rank) + ' is worse than ' + hold + ' at the weekly check' + of + '.' + (more || '') }, when));
    }
    var kept = ctx.weeklyCheck === true ? null : weeklyRankSell(holding, ctx.weeklyRanks, hold);
    var now = kept && row && !old ? num(row.rank) : null;
    // last audit 1 (LA12-1, D267): D250 (3) leaves out a lot bought after the check. Without a buying date that is not known; a stock that is
    // within the hold rank again may be a new purchase: he is asked, never told to sell. Still weak today, or no rank today = Sell, as before.
    if (kept && !isDate(holding.buy_date) && now !== null && now <= hold) {
      alerts.push({ code: 'RANK_EXIT_ASK_DATE', rule: 'D22a', severity: 'WATCH', check_date: kept.date, check_rank: kept.rank, text: 'Rank ' + (kept.rank === null ? 'none (out of the ranking on that day)' : kept.rank) + ' was worse than ' + hold +
        ' at the weekly check of ' + plainDate(kept.date) + ', today it is ' + now + '. Your file has no buying date for this row, so it is not known if you held it on that day. Bought on or before ' + plainDate(kept.date) +
        ': the rank exit applies. Bought later: it does not. Add buy_date to this row of your file.' });
    } else if (kept) {
      rankSale(kept, ' (out of the ranking on that day)', ' It stays a sell until the next weekly check, also when the rank gets better' + (now === null ? '.' : ' (today: rank ' + now + ').'));
    }
    if (row && hold !== null) {
      var rank = num(row.rank);
      var worse = !old && ((rank !== null && rank > hold) || (rank === null && row.decision === 'AVOID'));
      if (worse && ctx.weeklyCheck !== true && !kept) {
        alerts.push({ code: 'RANK_EXIT_PENDING', rule: 'D22a', severity: 'WATCH', text: 'Rank ' + (rank === null ? 'none (' + unrankedWhy(row) + ')' : rank + ' today') +
          ' is worse than ' + hold + '. The rank exit is a weekly rule: it applies only if the rank is still worse than ' + hold + ' at the weekly check (the week\'s last close; you see it on the next morning list, normally Monday). ' +
          (isDate(ctx.weeklyMissed) ? 'The weekly check of ' + ctx.weeklyMissed + ' was missed, so this rule was not checked for that week. ' : '') + 'Watch it; no sale from the daily rank.' });
      } else if (worse && ctx.weeklyCheck === true) {
        // audit 1 (P10-5): the sale is at the next session, so the days to long-term count from that day, as in the engine
        rankSale({ date: ctx.dataAsof, rank: rank, sale_day: isDate(ctx.sessionDate) && isDate(ctx.today) && ctx.sessionDate > ctx.today ? ctx.sessionDate : ctx.today }, ' (' + unrankedWhy(row) + ')');
      }
      if (row.decision === 'INSUFFICIENT_DATA') alerts.push({ code: 'NEEDS_DATA', rule: 'data', severity: 'INFO', text: 'Model inputs missing: ' + (row.missing || []).join(', ') });
      if (isDate(row.outside_since)) alerts.push({ code: 'OUTSIDE_LIST', rule: 'D212', severity: 'INFO', text: 'Not among the stocks the engine ranks: only the price rules are checked for it (the stop-loss from your buying price, the stop-loss from the highest close since ' +
        row.outside_since + ' and the weight). It has no rank. A dividend is not counted as a fall when NSE names its amount.' });
    } else if (!row) alerts.push({ code: 'NOT_IN_MODEL_DATA', rule: 'data', severity: 'INFO', text: 'Not in latest.json: add it to the engine universe to get a rank.' });
    var trimAbove = num(r.trim_above_weight_pct), trimTo = num(r.trim_to_weight_pct), w = num(ctx.weightPct);
    if (!old && w !== null && trimAbove !== null && w > trimAbove && cb.status !== 'FILE_BEFORE_SPLIT' && !jump) {
      // TR-1 (D125): back to trimTo (sell_rules.trim_to_weight_pct from latest.json). When the caller gives the share count
      // and the trim is 0 whole shares there is nothing to order: a WATCH note, never a TRIM verdict or ticket.
      // G376: ctx.cashInBase = the weight counts the money left; ctx.weightExact = the weight before rounding, so this quantity is
      // the one of the ticket.
      // LA10-4: always, not only with the money left: a weight of 10.0051% gave "Sell some" here and a ticket of 6 shares there.
      var cash = ctx.cashInBase === true, wq = num(ctx.weightExact) !== null ? num(ctx.weightExact) : w;
      var tq = num(ctx.quantity) !== null && trimTo !== null ? trimQuantity(ctx.quantity, wq, trimTo, cash) : null;
      // audit #4 (seen with D2): rows of his file that did not come in are missing in the weight base, so every weight is too high: no
      // sale from it (as with a holding without a price), a check by hand
      if (num(ctx.notRead) > 0) alerts.push({ code: 'TRIM_NOT_CHECKED', rule: 'D22d', severity: 'WATCH', text: 'Weight ' + w + '% is above ' + trimAbove + '%, but ' + plural(num(ctx.notRead), 'row', 'rows') +
        ' of your file ' + (num(ctx.notRead) === 1 ? 'is' : 'are') + ' not loaded, so the true weight is lower: the trim is not checked until every row is loaded.' });
      else if (tq === 0) alerts.push({ code: 'TRIM_BELOW_ONE_SHARE', rule: 'D22d', severity: 'WATCH', text: w >= 100 && !cash ? 'This is the only stock or equity fund in your file, so no trim can bring it to ' + trimTo + '%: no order. Add your other holdings to the file for a correct weight.' :
        'Weight ' + w + '% is above ' + trimAbove + '%, but the trim back to ' + trimTo + '% is less than one share: no order.' });
      else if (trimTooSmall(tq, close, r)) alerts.push({ code: 'TRIM_BELOW_MIN_ORDER', rule: 'D22d', severity: 'WATCH', text: 'Weight ' + w + '% is above ' + trimAbove + '%, but the trim back to ' + trimTo + '% is ' +
        plural(tq, 'share', 'shares') + ' worth Rs ' + round2(tq * num(close)) + ', less than the minimum order of Rs ' + num(r.min_order_value_inr) + ': no order.' });
      else alerts.push({ code: 'TRIM', rule: 'D22d', severity: 'TRIM', text: 'Weight ' + w + '% is above ' + trimAbove + '%: trim back to ' + trimTo + '%.' });
    }
    return alerts;
  }

  // Why an AVOID row has no rank (latest.json 2.1): the liquidity screen (D12) or another gate.
  function unrankedWhy(row) {
    var rs = (row && row.reasons) || [];
    if (rs.indexOf('LIQUIDITY_BOTTOM_10PCT') >= 0) return 'dropped by the liquidity screen, LIQUIDITY_BOTTOM_10PCT';
    if (rs.indexOf('BELOW_TRADING_LIMIT') >= 0) return 'dropped by the liquidity screen, BELOW_TRADING_LIMIT';
    return rs.length ? 'gate failed: ' + rs.join(', ') : 'gate failed';
  }

  /* ---------- red-flag effect for the reader (D20, D22c; PR #11 website follow-up 7) ----------
   * The engine's effect text ("SELL at the next open") is written for a holder. For a CONFIRMED flag on
   * a stock that neither the model portfolio (a SELL/TRIM action for it today) nor Jay's loaded
   * holdings contain, a bare SELL would be misleading: show what it means for new money and for a holder. */
  var AVOID_NEW_BUYS_EFFECT = 'Avoid new buys; if you hold it: sell at the next open (D22c)';
  function redFlagEffect(flag, ctx) {
    ctx = ctx || {};
    if (!flag) return null;
    if (flag.level !== 'CONFIRMED') return flag.effect || 'No new buys until confirmed or cleared (D20)';
    var sym = flag.symbol;
    var modelHeld = (ctx.actions || []).some(function (a) { return a && a.symbol === sym && (a.action === 'SELL' || a.action === 'TRIM'); });
    var userHeld = (ctx.holdings || []).some(function (h) { return h && h.type === 'STOCK' && h.id === sym; });
    if (modelHeld || userHeld) return (flag.effect || 'SELL at the next open (D20, D22c)') + (userHeld ? ' - you hold it' : ' - the model portfolio holds it');
    return AVOID_NEW_BUYS_EFFECT;
  }

  /* ---------- 0.033%/day goal monitor (D7, PROJECT_MASTER section 11) ---------- */
  function goalForDays(days, dailyPct) {
    var n = num(days), d = num(dailyPct);
    if (d === null) d = GOAL_DAILY_PCT;
    if (n === null || n < 0) return { ok: false, reason: 'DAYS_INVALID' };
    return { ok: true, days: n, simple_pct: Math.round(n * d * 1e6) / 1e6,
      compound_pct: Math.round((Math.pow(1 + d / 100, n) - 1) * 100 * 1e6) / 1e6 };
  }

  // After-cost check for one holding if sold at today's close.
  // Tax is conservative: costs are not deducted from the taxable gain (so STT, which the law never lets you deduct -
  // Income-tax Act 1961 s.48 proviso, batch 6A.1 - is never in it either); LTCG exemption only if
  // Jay's profile gives what remains this FY (otherwise none is assumed). opts.ltcgExemptionRemaining is THIS
  // holding's share of that exemption: the page shares the one yearly exemption out once across the holdings
  // (allocateLtcgExemption below), never the full amount to each (audit WEB-13).
  function afterCostCheck(holding, close, today, tc, opts) {
    opts = opts || {};
    var c = num(close);
    if (c === null) return { ok: false, reason: 'CLOSE_MISSING' };
    // WEB-01: an original lot is never computed from its raw numbers; opts.row carries the corporate actions.
    if (holding.cost_basis === 'original' || (holding.type === 'STOCK' && holding.file_asof !== undefined)) {
      var pos = position(holding, opts.row);
      if (!pos.ok) return { ok: false, reason: 'COST_BASIS_CHECK:' + pos.cb.reason };
      holding = pos.holding;
    }
    if (isSlabFund(holding) && holding.mf_kind === 'commodity') return { ok: false, reason: 'COMMODITY_FUND: a gold or silver fund has its own tax rule, not worked out here; confirm with a CA' };
    if (isSlabFund(holding)) return { ok: false, reason: 'DEBT_OR_LIQUID_FUND: gains are taxed at your slab rate, not as equity STCG/LTCG - not modelled here; confirm with a CA' };
    if (!isDate(holding.buy_date)) return { ok: false, reason: 'BUY_DATE_MISSING' };
    var cost = holding.quantity * holding.avg_cost, value = holding.quantity * c, gain = value - cost;
    var tax = taxFromConstants(tc);
    if (!tax || tax.stcgRatePct === null || tax.ltcgRatePct === null || tax.cessPct === null || tax.longTermMonths === null) return { ok: false, reason: 'TAX_CONSTANTS_NOT_AVAILABLE' };
    var tt = taxTerm(holding.buy_date, today, tax.longTermMonths);
    if (!tt.term) return { ok: false, reason: tt.reason };
    var sell = holding.type === 'STOCK' ? tradeCost('sell', value, tc, { bucket: opts.bucket || 'top_100', on: today }) : { ok: true, total_inr: 0, note: 'MF: exit load not modelled' };   // G263: periods of the sell date
    if (!sell.ok) return { ok: false, reason: 'COSTS_NOT_AVAILABLE' };
    var exempt = tt.term === 'LONG_TERM' ? Math.max(0, num(opts.ltcgExemptionRemaining) || 0) : 0;
    var rate = tt.term === 'LONG_TERM' ? tax.ltcgRatePct : tax.stcgRatePct;
    var taxAmt = Math.max(0, gain - exempt) * rate / 100 * (1 + tax.cessPct / 100);
    var net = gain - sell.total_inr - taxAmt;
    var g = goalForDays(tt.days_held);
    var netPct = net / cost * 100;
    return { ok: true, days: tt.days_held, term: tt.term, gross_gain: round2(gain), gross_pct: round2(gain / cost * 100),
      exemption_used: round2(Math.min(exempt, Math.max(0, gain))),
      sell_cost: round2(sell.total_inr), tax_if_sold: round2(taxAmt), net_gain: round2(net), net_pct: round2(netPct),
      goal_simple_pct: round4(g.simple_pct), goal_compound_pct: round4(g.compound_pct),
      meets_simple: netPct >= g.simple_pct, meets_compound: netPct >= g.compound_pct,
      math: 'net = gain ' + round2(gain) + ' - sell costs ' + round2(sell.total_inr) + ' - tax ' + round2(taxAmt) +
        ' (' + (tt.term === 'LONG_TERM' ? 'LTCG ' : 'STCG ') + rate + '% x ' + (1 + tax.cessPct / 100) + ' on ' + round2(Math.max(0, gain - exempt)) + ') = ' + round2(net) };
  }

  /* ---------- D22e profit sell-review (G035, SW-3 tail) = engine/decision/rules.py profit_review ----------
   * The browser half of the engine's WATCH D22e: on one of Jay's STOCK holdings, net = gain - buy charges - sell
   * charges - tax, tax = max(0, gain) x (STCG or LTCG rate) x (1 + cess) (costs not deducted from the taxable gain,
   * no LTCG exemption assumed - conservative, exactly as the engine); goal = (1 + goalDailyPct / 100) ^ calendar
   * days since the buy date - 1. meets = net > 0 AND net % of cost >= goal %. goalDailyPct comes from latest.json
   * sell_rules.profit_review_goal_daily_pct (engine/config/model.json profit_review.goal_daily_pct) and is never typed
   * here: absent -> GOAL_NOT_IN_FILE, no prompt. A prompt only ("Review this profit"), never an order or a forced
   * sale (D23). An out-of-date constant is null in tcv, so the costs fail closed (COSTS_NOT_AVAILABLE). */
  function profitReview(holding, close, today, tc, goalDailyPct, opts) {
    opts = opts || {};
    var goal = num(goalDailyPct);
    if (goal === null || goal <= 0) return { ok: false, reason: 'GOAL_NOT_IN_FILE' };
    if (!holding || holding.type !== 'STOCK') return { ok: false, reason: 'NOT_A_STOCK' };
    var c = num(close);
    if (c === null || c <= 0) return { ok: false, reason: 'CLOSE_MISSING' };
    if (holding.cost_basis === 'original' || (holding.type === 'STOCK' && holding.file_asof !== undefined)) {
      var pos = position(holding, opts.row);
      if (!pos.ok) return { ok: false, reason: 'COST_BASIS_CHECK:' + pos.cb.reason };
      holding = pos.holding;
    }
    if (!isDate(holding.buy_date) || !isDate(today) || today < holding.buy_date) return { ok: false, reason: 'BUY_DATE_MISSING' };
    var q = num(holding.quantity), ac = num(holding.avg_cost);
    if (q === null || q <= 0 || ac === null || ac <= 0) return { ok: false, reason: 'COST_MISSING' };
    var tax = taxFromConstants(tc);
    if (!tax || tax.stcgRatePct === null || tax.ltcgRatePct === null || tax.cessPct === null || tax.longTermMonths === null) return { ok: false, reason: 'TAX_CONSTANTS_NOT_AVAILABLE' };
    var cost = q * ac, value = q * c, gain = value - cost;
    var bk = { bucket: opts.bucket || 'top_100' };
    // G263: the buy charges carry the exchange / IPFT periods of the buy date, the sell charges those of today
    var buy = tradeCost('buy', cost, tc, { bucket: bk.bucket, on: holding.buy_date }), sell = tradeCost('sell', value, tc, { bucket: bk.bucket, on: today });
    if (!buy.ok || !sell.ok) return { ok: false, reason: 'COSTS_NOT_AVAILABLE' };
    var notes = [buy, sell].filter(function (x) { return x.dated_rates && x.dated_rates.state !== 'DATED' && x.dated_rates.text; }).map(function (x) { return x.dated_rates.text; })
      .filter(function (t, i, a) { return a.indexOf(t) === i; });
    var tt = taxTerm(holding.buy_date, today, tax.longTermMonths);
    var lt = tt.term === 'LONG_TERM', rate = lt ? tax.ltcgRatePct : tax.stcgRatePct;
    var taxAmt = Math.max(0, gain) * rate / 100 * (1 + tax.cessPct / 100);
    var net = gain - buy.total_inr - sell.total_inr - taxAmt, netPct = net / cost * 100;
    var days = daysBetween(holding.buy_date, today), goalPct = (Math.pow(1 + goal / 100, days) - 1) * 100;
    var meets = net > 0 && netPct >= goalPct;
    return { ok: true, days: days, term: lt ? 'LTCG' : 'STCG', cost: round2(cost), value: round2(value), gain: round2(gain),
      buy_cost: round2(buy.total_inr), sell_cost: round2(sell.total_inr), tax: round2(taxAmt), net: round2(net),
      net_pct: round2(netPct), goal_daily_pct: goal, goal_pct: round4(goalPct), meets: meets, order: null, notes: notes,
      text: meets ? 'Review this profit: net gain after buy and sell charges and ' + (lt ? 'LTCG' : 'STCG') + ' ' + round2(net) +
        ' (' + round2(netPct) + '%) is at or above your ' + goal + '%/day goal since ' + holding.buy_date + ' (' + round4(goalPct) +
        '% over ' + days + ' days). A review prompt only - no order, no forced sale (D22e, D23).' + (notes.length ? ' ' + notes.join(' ') : '') : null };
  }

  /* ---------- portfolio totals and the weight base (D22d; audit 9 Dec 2026, WEB-08) ----------
   * rows: [{ type: 'STOCK' | 'MF', mf_kind, cost (total paid, always known), value (null when there is no price) }]
   * Weight base (the denominator of every weight and of the TRIM rule) = stocks + equity funds. A holding
   * without a price counts AT COST (and is reported, so the page can warn); debt and liquid funds and cash are
   * not in the base. Before this fix the base was "priced holdings only", so one missing price pushed every other
   * weight up (a false TRIM at 10.02%). P&L is worked out on priced holdings only.
   * G376 (D22d, D194; Jay, 26 Dec 2026): moneyLeftInr = the money left of the box "Money for stocks" (cashForBase), or nothing.
   * With it every weight is measured on full_base = weight_base + the money left, as the paper portfolio does
   * (engine/decision/rules.py: the total starts with the cash). weight_base keeps its meaning (stocks + equity funds) for the
   * triage and the caps. cash_counted says whether the money left is in the base: it can be, and be Rs 0. */
  function inWeightBase(row) { return !!row && (row.type === 'STOCK' || (row.type === 'MF' && !isSlabFund(row))); }
  function portfolioTotals(rows, moneyLeftInr) {
    var left = num(moneyLeftInr), counts = left !== null && left >= 0;
    var o = { total: 0, cost: 0, weight_base: 0, cash_counted: counts, cash_in_base: counts ? left : 0, full_base: 0, outside_base: 0, priced_value: 0, priced_cost: 0, unpriced_count: 0, unpriced_cost: 0, basis_check_count: 0, weights: [] };
    (rows || []).forEach(function (r) {
      var cost = num(r.cost) || 0, priced = num(r.value) !== null, counted = priced ? num(r.value) : cost;
      o.total += counted; o.cost += cost;
      if (priced && r.basis_check === true) o.basis_check_count++;      // G353: cost and price not comparable: in the value, not in the P&L
      else if (priced) { o.priced_value += counted; o.priced_cost += cost; } else { o.unpriced_count++; o.unpriced_cost += cost; }
      if (inWeightBase(r)) o.weight_base += counted; else o.outside_base += counted;
    });
    o.full_base = o.weight_base + o.cash_in_base;
    o.weights = (rows || []).map(function (r) {
      if (!inWeightBase(r) || !(o.full_base > 0)) return null;
      var counted = num(r.value) !== null ? num(r.value) : (num(r.cost) || 0);
      return counted / o.full_base * 100;
    });
    o.pnl = o.priced_value - o.priced_cost;
    o.pnl_pct = o.priced_cost > 0 ? o.pnl / o.priced_cost * 100 : null;
    // G072 (Dec2, AB2-5; SW-3 tail): weight and TRIM per INSTRUMENT, not per holdings row. Rows with the same
    // (type, id) are one instrument: group_weight = the sum of its rows' weights (null if any row is outside the base),
    // group_unpriced = any of its rows counted at cost (the TRIM rule is then not checked), group_first = the first row
    // of the group in file order (the TRIM and the weight are shown there), group_rows = the row indexes in file order.
    // A row without an id is its own group. P&L and the cost-basis checks stay per row (lots differ).
    var keyOf = function (r, i) { return r && r.id !== undefined && r.id !== null && r.id !== '' ? String(r.type) + '|' + String(r.id) : '#' + i; };
    var gmap = {};
    (rows || []).forEach(function (r, i) { var k = keyOf(r, i); (gmap[k] = gmap[k] || []).push(i); });
    o.group_weight = []; o.group_unpriced = []; o.group_first = []; o.group_rows = [];
    (rows || []).forEach(function (r, i) {
      var idx = gmap[keyOf(r, i)], w = 0, unpriced = false;
      idx.forEach(function (j) {
        if (w === null || o.weights[j] === null) { w = null; return; }
        w += o.weights[j];
        if (num(rows[j].value) === null) unpriced = true;
      });
      o.group_weight.push(w); o.group_unpriced.push(unpriced); o.group_first.push(idx[0] === i); o.group_rows.push(idx.slice());
    });
    return o;
  }

  // G072: the TRIM of one instrument held in several lots (rows). The quantity comes from the SUMMED weight and the
  // summed share count (trimQuantity, D22d / D125: back to trim_to_weight_pct), and is taken from the lots oldest-first
  // (FIFO, so the tax view matches the broker's): one ticket with one line per lot. lots: [{ index, quantity, buy_date }].
  // A lot with no valid quantity or buy date -> fail closed (no ticket quantity). Lots without an account (the optional
  // holdings.csv column, RN-6) are taken as held in one demat: one sell of one ISIN in one demat on one day = ONE DP
  // charge; lots in two demats = two sells = two DP charges.
  // soldToday (optional): [{account, quantity}] = the shares of this stock already in today's SELL tickets, per demat. They
  // count towards the trim (needed): quantity is only the rest, taken from the lots that are left after that sale.
  // cashInBase (G376): the weight counts the money left, see trimQuantity.
  function trimLots(lots, weightPct, trimToPct, soldToday, cashInBase) {
    lots = Array.isArray(lots) ? lots : [];
    if (!lots.length) return { ok: false, reason: 'NO_LOTS', quantity: null, lines: [] };
    var bad = lots.filter(function (l) { return !l || num(l.quantity) === null || num(l.quantity) <= 0 || !isDate(l.buy_date); });
    if (bad.length) return { ok: false, reason: 'LOT_INVALID', quantity: null, lines: [] };
    var total = lots.reduce(function (a, l) { return a + num(l.quantity); }, 0);
    var needed = trimQuantity(total, weightPct, trimToPct, cashInBase), sold = 0;
    var order = lots.map(function (l, k) { return { l: l, k: k, q: num(l.quantity) }; }).sort(function (x, y) {
      return x.l.buy_date < y.l.buy_date ? -1 : x.l.buy_date > y.l.buy_date ? 1 : x.k - y.k; });
    (soldToday || []).forEach(function (s) {           // the SELL ticket takes the oldest shares of its own demat
      var g = num(s.quantity) || 0; sold += g;
      order.forEach(function (x) { if (g > 0 && (x.l.account || null) === (s.account || null)) { var u = Math.min(g, x.q); x.q -= u; g -= u; } });
    });
    var qty = Math.max(0, Math.floor(needed - sold + 1e-9)), left = qty, lines = [], accts = [];
    order.forEach(function (x) {
      if (left <= 0 || x.q <= 0) return;
      var take = Math.min(left, x.q); left -= take;
      var line = { index: x.l.index, buy_date: x.l.buy_date, quantity: take };
      // RN-6 (G077): with the optional holdings.csv account column a lot names its demat; one sell per demat = one DP charge
      if (x.l.account !== undefined) { line.account = x.l.account === '' ? null : x.l.account; if (accts.indexOf(line.account) < 0) accts.push(line.account); }
      lines.push(line);
    });
    var dps = qty > 0 ? Math.max(1, accts.length) : 0;
    return { ok: true, quantity: qty, needed: needed, sold: sold, total_quantity: total, lots: lots.length, lines: lines, dp_charges: dps,
      text: sold > 0 && qty <= 0 ? 'Your SELL ticket also covers the trim back to ' + num(trimToPct) + '% (' + needed + ' of ' + total + ' shares needed): no extra TRIM ticket.' :
        (sold > 0 ? 'The trim back to ' + num(trimToPct) + '% needs ' + needed + ' of ' + total + ' shares; ' + round4(sold) + ' are already in your SELL ticket, so ' + qty + ' more. ' : '') + (qty > 0 ? 'Trim ' + qty + ' of ' + total + ' shares, oldest lot first (FIFO): ' + lines.map(function (l) { return l.quantity + ' from the lot of ' + l.buy_date + (l.account ? ' (' + l.account + ')' : ''); }).join('; ') +
        (dps > 1 ? '. ' + dps + ' sell orders, one in each demat (FIFO is applied per demat): one DP charge each.' : '. One sell order of one stock in one demat on one day: one DP charge.') +
          (sold > 0 && accts.every(function (a) { return soldToday.some(function (s) { return (s.account || null) === a; }); }) ? ' Placed on the same day as the SELL it is the same demat, so the DP charge is paid only once.' : '') : 'The trim is less than one share: no order.') };
  }

  /* ---------- one yearly LTCG exemption, shared out once (audit WEB-13) ----------
   * rows: [{ term: 'LONG_TERM' | 'SHORT_TERM' | null, gain }] in holdings-file order. exemptionLeft = what
   * Jay's profile says is left this FY (missing = none assumed). Each long-term holding with a gain takes what
   * it needs from what is left, in file order, until the exemption is used up. */
  function allocateLtcgExemption(rows, exemptionLeft) {
    var left = Math.max(0, num(exemptionLeft) || 0), start = left;
    var shares = (rows || []).map(function (r) {
      var g = num(r && r.gain);
      if (!r || r.term !== 'LONG_TERM' || g === null || g <= 0 || left <= 0) return 0;
      var take = Math.min(left, g); left -= take; return round2(take);
    });
    return { shares: shares, available: round2(start), used: round2(start - left), unused: round2(left) };
  }

  /* ---------- RN-6 (G077): tax features - per-demat FIFO lots, capital-gains set-off, Feb-Mar harvest preview, idle cash ----------
   * Information only (AD8): estimates with their sources, never an order and not tax advice. Every rate comes in as data
   * (latest.json tax_constants from engine/config/costs_tax.json); a missing or expired constant blocks the number it
   * feeds (tcv -> null). The rules (each read on the Income Tax Department's own page of the Act, 18 Dec 2026):
   *   FIFO per demat account: CBDT Circular 768 (24 Jun 1998) para 5(b) - 'FIFO method will be applied accountwise'.
   *   Same-year set-off, Income-tax Act 2025 s.108(2): (a) a short-term capital loss against the gain on any other capital
   *     asset; (b) a long-term capital loss only against the gain on another long-term capital asset.
   *   Carried-forward losses, s.111: (1)(a) the same split in a later year; (2) at most eight tax years.
   *   s.198(2)(a): long-term gains on listed equity / equity-oriented fund units taxed only above the yearly exemption
   *     (ltcg_annual_exemption_inr), on what is left after the set-off.
   *   s.90(7): a long-term equity lot bought before ltcg_grandfathering_acquired_before may have a higher cost (the
   *     31 Jan 2018 value) - flagged, never computed here.
   *   s.76: units of a specified mutual fund (a debt / liquid fund) bought on or after 1 Apr 2023 give short-term gains
   *     taxed at the slab - such funds (holdings mf_kind debt / liquid) are left out of the equity set-off preview.
   *   STT on redeeming equity-oriented fund units (s.98 of the Finance (No. 2) Act 2004, row 5) is not deductible from
   *     the gain (s.48 proviso of the 1961 Act, see trading costs above).
   * Set-off order used (taxpayer-favourable where the Act leaves the order open, stated on the page): each short-term
   * loss first against short-term gains (taxed at the higher rate), each long-term loss against long-term gains, then
   * what is left of the short-term loss against long-term gains; this year's losses before carried-forward ones. */
  var HARVEST_NOTES = {
    SAME_DAY_REBUY_NETTED: 'A sell and a buy of the same stock on the same day in the same demat are netted by the broker as an intraday trade: no delivery, so no loss or gain is booked. To book it, buy back on a later trading day (the price can move in between).',
    FIFO_PER_DEMAT: 'Capital gains use FIFO per demat account (CBDT Circular 768, para 5(b)): a sale in one demat always takes that demat\'s oldest shares first; you cannot pick a lot.',
    ESTIMATE_NOT_ADVICE: 'Estimates from your own files and the dated constants (Income-tax Act 2025 s.108, s.111, s.198); not tax advice. Check your broker\'s tax P&L and a CA before acting. The site never places an order.',
    LOSS_ABSORBS_FIRST: 'You still have a booked or carried-forward loss. By law (s.108, s.111) it is used up first by any gain you book now, before the yearly exemption. So no "unused exemption" sale is shown: it would use up the loss, not the exemption.',
    NEGATIVE_GAIN_READ_AS_LOSS: 'A booked gain in your profile has a minus sign: it is read as a loss of that amount. Check it, and write a loss in stcl or ltcl.',
    NEGATIVE_LOSS_READ_AS_LOSS: 'A loss in your profile (stcl or ltcl) has a minus sign: it is read as a loss of that amount. Write losses without the minus sign.',
    TAX_FIGURE_NOT_READABLE: 'A gain or loss figure in your profile is not a plain number: it is left out (counted as 0). Write digits only, without commas or words.',
    REALISED_NOT_ENTERED: 'Your profile has no gains or losses booked this financial year (tax.realised_this_fy), so none are assumed: the savings below are what the sales alone would change.'
  };
  function amt(x) { var n = num(x); return n === null || n < 0 ? 0 : n; }
  // 09-13: a broker prints a net loss as a negative gain: it is moved to the loss field (and said), never read as 0.
  // AS-61: a loss written with a minus sign is that loss (and said); a figure that is not a number is said, never a silent 0.
  function lossAmt(x, o) { var n = num(x); if (n !== null && n < 0) { o.signed = true; return -n; } return amt(x); }
  function unreadable(p) { return ['stcg', 'stcl', 'ltcg', 'ltcl'].some(function (k) { var x = p && p[k]; return x !== null && x !== undefined && x !== '' && num(x) === null; }); }
  function gainPos(p) {
    var o = { stcg: amt(p && p.stcg), ltcg: amt(p && p.ltcg), moved: false, signed: false };
    o.stcl = lossAmt(p && p.stcl, o); o.ltcl = lossAmt(p && p.ltcl, o);
    [['stcg', 'stcl'], ['ltcg', 'ltcl']].forEach(function (k) { var n = num(p && p[k[0]]); if (n !== null && n < 0) { o[k[1]] -= n; o.moved = true; } });
    return o;
  }
  function fyOf(today) {
    var a = parseDate(today), y0 = a.m >= 4 ? a.y : a.y - 1;
    return { start: fmtDate(y0, 4, 1), end: fmtDate(y0 + 1, 3, 31), label: 'FY ' + y0 + '-' + String(y0 + 1).slice(2) };
  }
  // The yearly capital-gains tax on listed equity / equity-fund gains after the set-off and the exemption.
  // position {stcg, stcl, ltcg, ltcl} = this year's totals (amounts >= 0); carried {stcl, ltcl} = losses brought forward.
  function gainsSetOff(position, carried, tc, opts) {
    opts = opts || {};
    var need = ['stcg_rate', 'ltcg_rate', 'ltcg_annual_exemption_inr', 'health_education_cess', 'surcharge_cap_on_these_gains'];
    var c = {}, missing = [];
    need.forEach(function (k) { c[k] = num(tcv(tc, k)); if (c[k] === null) missing.push(k); });
    if (missing.length) return { ok: false, reason: 'CONSTANTS_NOT_AVAILABLE', missing: missing };
    var p = gainPos(position), cf = carried || {}, steps = [];
    var st = p.stcg, lt = p.ltcg, stcl = p.stcl, ltcl = p.ltcl, cst = lossAmt(cf.stcl, p), clt = lossAmt(cf.ltcl, p), u;
    u = Math.min(stcl, st); st -= u; stcl -= u; steps.push('short-term loss ' + round2(u) + ' against short-term gains (s.108(2)(a))');
    u = Math.min(ltcl, lt); lt -= u; ltcl -= u; steps.push('long-term loss ' + round2(u) + ' against long-term gains (s.108(2)(b))');
    u = Math.min(stcl, lt); lt -= u; stcl -= u; steps.push('rest of the short-term loss ' + round2(u) + ' against long-term gains (s.108(2)(a))');
    if (cst > 0 || clt > 0) {
      u = Math.min(cst, st); st -= u; cst -= u; steps.push('carried-forward short-term loss ' + round2(u) + ' against short-term gains (s.111(1)(a))');
      u = Math.min(clt, lt); lt -= u; clt -= u; steps.push('carried-forward long-term loss ' + round2(u) + ' against long-term gains (s.111(1)(a))');
      u = Math.min(cst, lt); lt -= u; cst -= u; steps.push('rest of the carried-forward short-term loss ' + round2(u) + ' against long-term gains');
    }
    var exempt = Math.min(c.ltcg_annual_exemption_inr, lt), taxableLt = lt - exempt;
    steps.push('exemption ' + round2(exempt) + ' on the long-term gains left (s.198(2)(a)); taxable ' + round2(taxableLt));
    var sp = num(opts.surchargePct), flags = p.moved ? ['NEGATIVE_GAIN_READ_AS_LOSS'] : [];
    if (p.signed) flags.push('NEGATIVE_LOSS_READ_AS_LOSS');
    if (unreadable(position) || unreadable(cf)) flags.push('TAX_FIGURE_NOT_READABLE');
    if (sp === null) { sp = 0; flags.push('SURCHARGE_NOT_SET'); }
    var s = Math.min(Math.max(0, sp) / 100, c.surcharge_cap_on_these_gains), k = (1 + s) * (1 + c.health_education_cess);
    var tax = (st * c.stcg_rate + taxableLt * c.ltcg_rate) * k;
    steps.push('tax (' + round2(st) + ' x ' + round4(c.stcg_rate * 100) + '% + ' + round2(taxableLt) + ' x ' + round4(c.ltcg_rate * 100) + '%) x ' + round4(1 + s) + ' x ' + round4(1 + c.health_education_cess) + ' = ' + round2(tax));
    return { ok: true, net_stcg: round2(st), net_ltcg: round2(lt), exemption_used: round2(exempt), exemption_unused: round2(c.ltcg_annual_exemption_inr - exempt),
      taxable_ltcg: round2(taxableLt), tax: round2(tax), tax_raw: tax, carry_forward: { stcl: round2(stcl + cst), ltcl: round2(ltcl + clt) },
      surcharge_applied_pct: round2(s * 100), factor: k, rates: c, steps: steps, flags: flags };
  }
  // Lots grouped per demat account and instrument, oldest first (FIFO), each with its tax term and gain at `prices`.
  // rows: parsed holdings rows (quantity / avg_cost as used on the page); prices: { id: close or NAV }.
  function taxLots(rows, prices, today, tc) {
    var ltm = num(tcv(tc, 'long_term_if_held_more_than_months')), cut = tcv(tc, 'ltcg_grandfathering_acquired_before');
    var cutOk = isDate(cut), groups = [], byKey = {}, notes = [];
    if (!cutOk) notes.push('GRANDFATHERING_DATE_NOT_LOADED');
    (rows || []).forEach(function (r, i) {
      if (!r || (r.type !== 'STOCK' && r.type !== 'MF') || !r.id) return;
      var acct = r.account === undefined || r.account === '' ? null : r.account;
      var key = String(acct) + '|' + r.type + '|' + r.id, g = byKey[key];
      if (!g) {
        g = byKey[key] = { key: key, account: acct, type: r.type, id: r.id, name: r.name || '', slab_fund: isSlabFund(r), lots: [], fifo_ok: true, priced: true };
        groups.push(g);
      }
      var q = num(r.quantity), c = num(r.avg_cost), lot = { line: r.line !== undefined ? r.line : i + 1, quantity: q, avg_cost: c, buy_date: isDate(r.buy_date) ? r.buy_date : null, flags: [] };
      if (q === null || q <= 0 || c === null || c <= 0 || !lot.buy_date) { g.fifo_ok = false; lot.flags.push('LOT_INVALID'); }
      // G352: r.basis_check = why cost and price of this lot are not comparable (basisAlerts: a demerger, ...): no gain or loss
      if (Array.isArray(r.basis_check) && r.basis_check.length) { g.basis_check = lot.basis_check = true; r.basis_check.forEach(function (b) { lot.flags.push('COST_BASIS_CHECK:' + b); }); }
      lot.cost = q !== null && c !== null ? round2(q * c) : null;
      var t = g.slab_fund ? { term: null, reason: 'SLAB_FUND' } : taxTerm(lot.buy_date, today, ltm);
      lot.term = t.term; if (t.reason) lot.term_reason = t.reason;
      if (t.long_term_from) { lot.long_term_from = t.long_term_from; lot.days_to_long_term = t.days_to_long_term; }
      if (cutOk && lot.buy_date && lot.buy_date < cut && !g.slab_fund) lot.flags.push('GRANDFATHERED_COST_NOT_APPLIED');
      g.lots.push(lot);
    });
    groups.forEach(function (g) {
      g.lots = g.lots.map(function (l, k) { return { l: l, k: k }; }).sort(function (a, b) {
        var x = a.l.buy_date || '9999', y = b.l.buy_date || '9999'; return x < y ? -1 : x > y ? 1 : a.k - b.k; }).map(function (x) { return x.l; });
      var p = num(prices && prices[g.id]);
      g.price = p !== null && p > 0 ? p : null; g.priced = g.price !== null;
      var qty = 0, cost = 0, value = 0, okNums = true;
      g.lots.forEach(function (l) {
        if (l.quantity === null || l.cost === null) { okNums = false; return; }
        qty += l.quantity; cost += l.cost;
        l.value = g.priced ? round2(l.quantity * g.price) : null; l.gain = g.priced && !l.basis_check ? round2(l.value - l.cost) : null;
        if (g.priced) value += l.quantity * g.price;
      });
      g.quantity = okNums ? round4(qty) : null; g.cost = okNums ? round2(cost) : null;
      g.value = okNums && g.priced ? round2(value) : null; g.gain = g.value !== null && !g.basis_check ? round2(g.value - g.cost) : null;
    });
    return { ok: true, groups: groups, notes: notes, long_term_months: ltm, today: today };
  }
  // Which lots a sale of `quantity` from ONE demat takes (FIFO inside that demat only), with the gain per lot.
  function fifoSale(group, quantity) {
    var q = num(quantity);
    if (!group || !group.lots) return { ok: false, reason: 'NO_HOLDING' };
    if (!group.fifo_ok) return { ok: false, reason: 'LOT_INVALID' };
    if (q === null || q <= 0) return { ok: false, reason: 'QUANTITY_INVALID' };
    if (q > num(group.quantity) + 1e-9) return { ok: false, reason: 'QUANTITY_ABOVE_DEMAT_HOLDING' };
    var left = q, lines = [], st = 0, lt = 0, unknown = false;
    group.lots.forEach(function (l) {
      if (left <= 1e-9) return;
      var take = Math.min(left, l.quantity); left -= take;
      var gain = group.priced && !l.basis_check ? round2(take * (group.price - l.avg_cost)) : null;
      lines.push({ line: l.line, buy_date: l.buy_date, quantity: round4(take), term: l.term, avg_cost: l.avg_cost, cost: round2(take * l.avg_cost),
        value: group.priced ? round2(take * group.price) : null, gain: gain, flags: l.flags.slice() });
      if (gain === null || !l.term) unknown = true;
      else if (l.term === 'LONG_TERM') lt += gain; else st += gain;
    });
    return { ok: true, account: group.account, id: group.id, quantity: round4(q), lines: lines, st_gain: unknown ? null : round2(st), lt_gain: unknown ? null : round2(lt), dp_charges: 1,
      text: 'Selling ' + round4(q) + ' ' + group.id + (group.account ? ' from the ' + group.account + ' demat' : '') + ' takes, oldest first (FIFO in this demat): ' +
        lines.map(function (l) { return l.quantity + ' of ' + l.buy_date + ' (' + (l.term === 'LONG_TERM' ? 'long-term' : l.term === 'SHORT_TERM' ? 'short-term' : 'term not known') + ')'; }).join('; ') +
        '. One sell of one stock in one demat on one day: one DP charge.' };
  }
  function addPos(a, b) { var o = {}; a = gainPos(a); b = gainPos(b); ['stcg', 'stcl', 'ltcg', 'ltcl'].forEach(function (k) { o[k] = a[k] + b[k]; }); return o; }
  // Feb-Mar harvest preview. lotsDoc = taxLots(...); opts { realised {stcg, ltcg, stcl, ltcl} | null, carried {stcl, ltcl} | null,
  // surchargePct, includeCosts (default true: NSE delivery charges on stocks, from tc) }.
  function harvestPreview(lotsDoc, tc, today, opts) {
    opts = opts || {};
    if (!lotsDoc || !lotsDoc.groups) return { ok: false, reason: 'NO_LOTS' };
    if (!isDate(today)) return { ok: false, reason: 'DATE_INVALID' };
    var realised = opts.realised || null, carried = opts.carried || null, flags = [], excluded = [];
    var base = gainsSetOff(realised || {}, carried, tc, { surchargePct: opts.surchargePct });
    if (!base.ok) return { ok: false, reason: base.reason, missing: base.missing };
    if (!realised) flags.push('REALISED_NOT_ENTERED');
    // 09-8: a loss that is left (this year's or carried forward) absorbs a new gain before the exemption does
    var lossLeft = base.carry_forward.stcl + base.carry_forward.ltcl > 0.005;
    if (lossLeft) flags.push('LOSS_ABSORBS_FIRST');
    flags = flags.concat(base.flags, ['FIFO_PER_DEMAT', 'SAME_DAY_REBUY_NETTED', 'ESTIMATE_NOT_ADVICE']);
    var fy = fyOf(today), mo = parseDate(today).m, win = mo === 2 || mo === 3 ? 'OPEN' : 'PREVIEW';
    var withCosts = opts.includeCosts !== false, losses = [], fill = [], allLoss = {};
    lotsDoc.groups.forEach(function (g) {
      if (g.slab_fund) { excluded.push({ id: g.id, account: g.account, reason: 'SLAB_FUND', text: 'debt, liquid, gold or silver fund: another tax rule (a debt fund: your slab, s.76), not in the equity set-off' }); return; }
      if (!g.priced) { excluded.push({ id: g.id, account: g.account, reason: 'NO_PRICE', text: 'no usable price in the data' }); return; }
      if (g.basis_check) { excluded.push({ id: g.id, account: g.account, reason: 'COST_BASIS_CHECK', text: 'check by hand: the cost and the price of a lot may not be comparable (see the note of this stock on Today\'s list), and a sale takes the oldest shares of this demat first' }); return; }   // G352
      if (!g.fifo_ok) { excluded.push({ id: g.id, account: g.account, reason: 'LOT_INVALID', text: 'a lot without a valid quantity, cost or buy date: the FIFO order in this demat is not known' }); return; }
      if (g.lots.some(function (l) { return !l.term; })) { excluded.push({ id: g.id, account: g.account, reason: 'TERM_NOT_KNOWN', text: 'tax term not known (long-term rule not in the data)' }); return; }
      // what a sale of the n oldest lots of this demat does. The deductible sell charges are shared over the lots by value; each lot is
      // short- or long-term on its own
      var tryLots = function (n) {
        var sale = fifoSale(g, n === g.lots.length ? g.quantity : g.lots.slice(0, n).reduce(function (a, l) { return a + l.quantity; }, 0)), o = { sale: sale, cflags: [], sellCost: null, rt: null, net: 0, pos: { stcg: 0, stcl: 0, ltcg: 0, ltcl: 0 } };
        var value = n === g.lots.length ? g.value : round2(sale.lines.reduce(function (a, l) { return a + l.value; }, 0)), ded = 0, gf = false;
        o.value = value;
        if (g.type === 'STOCK' && withCosts) {
          var sc = tradeCost('sell', value, tc, { includeSlippage: false }), bc = tradeCost('buy', value, tc, { includeSlippage: false });
          if (sc.ok && bc.ok) { o.sellCost = sc.total_inr; o.rt = round2(sc.total_inr + bc.total_inr); ded = sc.tax_deductible_inr; }
          else o.cflags.push('COSTS_NOT_AVAILABLE');
        } else if (g.type === 'MF') o.cflags.push('FUND_COSTS_NOT_INCLUDED');
        sale.lines.forEach(function (l) {
          var gn = l.gain - (value > 0 ? ded * l.value / value : 0), p = o.pos;
          o.net += gn;
          if (l.term === 'LONG_TERM') { if (gn >= 0) p.ltcg += gn; else p.ltcl -= gn; } else { if (gn >= 0) p.stcg += gn; else p.stcl -= gn; }
          if (l.flags.indexOf('GRANDFATHERED_COST_NOT_APPLIED') >= 0) gf = true;
        });
        if (gf) o.cflags.push('GRANDFATHERED_COST_NOT_APPLIED');
        return o;
      };
      var whole = tryLots(g.lots.length), realisedNet = whole.net, cflags = whole.cflags;
      if (realisedNet < 0) {
        // audit 1 (P10-7): newer lots with a gain can cost more tax than the loss saves. The number of oldest lots that saves the most
        // counts (never below 0: long-term lots are the older ones, so the loss lots can be sold without the short-term gains behind
        // them); the same saving: the larger loss carried forward; both the same: fewer shares
        var best = null;
        for (var n = 1; n <= g.lots.length; n++) {
          var x = n === g.lots.length ? whole : tryLots(n);
          if (!(x.net < 0)) continue;
          var after = gainsSetOff(addPos(realised, x.pos), carried, tc, { surchargePct: opts.surchargePct });
          x.saved = round2(base.tax_raw - after.tax_raw); x.cfAdd = round2((after.carry_forward.stcl + after.carry_forward.ltcl) - (base.carry_forward.stcl + base.carry_forward.ltcl));
          if (!best || x.saved > best.saved + 0.005 || (x.saved > best.saved - 0.005 && x.cfAdd > best.cfAdd + 0.005)) best = x;
        }
        var saved = best.saved, cfAdd = best.cfAdd, pos = best.pos, oldest = best !== whole;
        cflags = best.cflags;
        if (saved <= 0.005 && cfAdd <= 0.005) cflags.push('NO_SAVING_GAINS_ALREADY_EXEMPT');
        if (cfAdd > 0.005) cflags.push('LOSS_CARRIED_FORWARD');
        allLoss = addPos(allLoss, pos);
        losses.push({ id: g.id, account: g.account, type: g.type, quantity: best.sale.quantity, value: best.value, realised: round2(best.net), st_part: round2(pos.stcg - pos.stcl), lt_part: round2(pos.ltcg - pos.ltcl),
          tax_saved: saved, carry_forward_added: cfAdd, sell_cost: best.sellCost, round_trip_cost: best.rt, net_after_costs: best.rt === null ? null : round2(saved - best.rt), flags: cflags, sale: best.sale,
          text: 'Sell ' + (oldest ? 'the oldest ' + best.sale.quantity + ' of ' : 'all ') + g.quantity + ' ' + g.id + (g.account ? ' in ' + g.account : '') + ': books ' + round2(best.net) + ' (' + [pos.stcl > 0 ? 'short-term' : '', pos.ltcl > 0 ? 'long-term' : ''].filter(Boolean).join(' and ') + ' loss); tax this year down by about ' + saved +
            (cfAdd > 0.005 ? '; ' + cfAdd + ' carried forward (s.111, up to 8 tax years, return filed in time)' : '') + (oldest ? '. The newer shares stay: selling them too would save less' : '') + '.' });
      } else if (!lossLeft && base.exemption_unused > 0.005 && realisedNet > 0) {
        // fill the unused exemption: the oldest lots of this demat while they are long-term (FIFO), on this holding alone
        var left = base.exemption_unused, qty = 0, gain = 0;
        for (var i = 0; i < g.lots.length; i++) {
          var l = g.lots[i]; if (l.term !== 'LONG_TERM') break;
          var per = g.price - l.avg_cost;
          if (l.quantity * per <= left + 1e-9) { qty += l.quantity; gain += l.quantity * per; left -= l.quantity * per; continue; }
          var part = per > 0 ? Math.floor(left / per) : 0; qty += part; gain += part * per; left -= part * per; break;
        }
        if (qty > 0 && gain > 0.005) {
          var k = base.factor, ltr = base.rates.ltcg_rate;
          var rtf = null;
          if (g.type === 'STOCK' && withCosts) { var s2 = tradeCost('sell', qty * g.price, tc, { includeSlippage: false }), b2 = tradeCost('buy', qty * g.price, tc, { includeSlippage: false }); if (s2.ok && b2.ok) rtf = round2(s2.total_inr + b2.total_inr); }
          fill.push({ id: g.id, account: g.account, type: g.type, quantity: round4(qty), gain: round2(gain), future_tax_avoided: round2(gain * ltr * k), round_trip_cost: rtf, flags: cflags,
            text: 'Sell ' + round4(qty) + ' ' + g.id + (g.account ? ' in ' + g.account : '') + ' (oldest long-term lots) and buy back on a later day: books ' + round2(gain) + ' of long-term gain inside the unused exemption and raises your cost, so about ' +
              round2(gain * ltr * k) + ' less tax on a later sale (on this holding alone; the exemption is one per year).' });
        }
      }
    });
    losses.sort(function (a, b) { return b.tax_saved - a.tax_saved; });
    var all = null;
    if (losses.length) { var af = gainsSetOff(addPos(realised, allLoss), carried, tc, { surchargePct: opts.surchargePct }); all = { tax_saved: round2(base.tax_raw - af.tax_raw), carry_forward: af.carry_forward }; }
    var notes = flags.filter(function (f) { return HARVEST_NOTES[f]; }).map(function (f) { return HARVEST_NOTES[f]; });
    return { ok: true, real_trading_authorized: false, fy: fy.label, fy_start: fy.start, fy_end: fy.end, days_to_fy_end: daysBetween(today, fy.end), window: win,
      base: base, losses: losses, all_losses: all, fill: fill, excluded: excluded, flags: flags, notes: notes, lot_notes: lotsDoc.notes || [] };
  }
  // Idle cash: FD vs liquid fund vs arbitrage fund, post-tax for an amount and a horizon in days. rates = the profile's
  // rates {FD, LIQUID, ARBITRAGE}: value (% a year, with source and asof), optional exit_load_pct and
  // exit_load_within_days (from the fund's scheme document). opts { today, slabRatePct, surchargePct, ltcgExemptionRemaining }.
  function idleCashCompare(amount, days, rates, tc, opts) {
    opts = opts || {}; rates = rates || {};
    var a = num(amount), d = num(days);
    if (a === null || a <= 0) return { ok: false, reason: 'AMOUNT_INVALID' };
    if (d === null || d < 1 || Math.floor(d) !== d) return { ok: false, reason: 'DAYS_INVALID' };
    if (!isDate(opts.today)) return { ok: false, reason: 'DATE_INVALID' };
    var cess = num(tcv(tc, 'health_education_cess')), slab = num(opts.slabRatePct), sp = num(opts.surchargePct), flags = [];
    if (sp === null) { sp = 0; flags.push('SURCHARGE_NOT_SET'); }
    var t = d / 365, rows = [];
    ['FD', 'LIQUID', 'ARBITRAGE'].forEach(function (p) {
      var r = rates[p], pre = rateOf(r), row = { product: p };
      if (pre === null) { rows.push(Object.assign(row, { ok: false, reason: 'RATE_MISSING' })); return; }
      if (cess === null) { rows.push(Object.assign(row, { ok: false, reason: 'CESS_MISSING' })); return; }
      // audit 1 (P10-9): his FD rate is the one the bank prints. Up to 6 months an FD pays simple interest, a longer one adds the interest
      // every quarter (HDFC Bank, FD interest rate pages, read 31 Dec 2026); a fund's return is a yearly yield.
      var quarterly = addDays(opts.today, d) > addMonths(opts.today, 6);
      var growth = p !== 'FD' ? a * (Math.pow(1 + pre / 100, t) - 1) : quarterly ? a * (Math.pow(1 + pre / 400, 4 * t) - 1) : a * pre / 100 * t, load = 0, el = num(r.exit_load_pct), ew = num(r.exit_load_within_days);
      if (p !== 'FD') {
        if (el !== null && (el < 0 || el > 100)) { rows.push(Object.assign(row, { ok: false, reason: 'EXIT_LOAD_INVALID' })); return; }
        if (el === null) flags.push('EXIT_LOAD_NOT_SET:' + p);
        else if (ew === null || d <= ew) load = (a + growth) * el / 100;
      }
      var gain, stt = 0, tax, math, term = null;
      if (p === 'FD' || p === 'LIQUID') {
        if (slab === null) { rows.push(Object.assign(row, { ok: false, reason: 'SLAB_MISSING' })); return; }
        gain = growth - load;
        var k = slab / 100 * (1 + sp / 100) * (1 + cess);
        tax = Math.max(0, gain) * k;
        math = (p === 'FD' ? 'interest ' + (quarterly ? '(added every quarter) ' : '(simple, up to 6 months) ') : 'gain ') + round2(growth) + (load ? ' - exit load ' + round2(load) : '') + '; tax at your slab ' + slab + '% x ' + round4(1 + sp / 100) + ' x ' + round4(1 + cess) +
          (p === 'LIQUID' ? ' (specified mutual fund, s.76: short-term at the slab whatever the period)' : ' (interest at the slab)') + ' = ' + round2(tax);
      } else {
        var sttRate = num(tcv(tc, 'stt_equity_fund_redemption_rate')), cap = num(tcv(tc, 'surcharge_cap_on_these_gains')), ltm = num(tcv(tc, 'long_term_if_held_more_than_months'));
        if (sttRate === null) { rows.push(Object.assign(row, { ok: false, reason: 'STT_RATE_MISSING' })); return; }
        if (cap === null || ltm === null) { rows.push(Object.assign(row, { ok: false, reason: 'CONSTANTS_NOT_AVAILABLE' })); return; }
        var tt = taxTerm(opts.today, addDays(opts.today, d), ltm); term = tt.term;
        var rate = num(tcv(tc, term === 'LONG_TERM' ? 'ltcg_rate' : 'stcg_rate'));
        if (rate === null) { rows.push(Object.assign(row, { ok: false, reason: term === 'LONG_TERM' ? 'LTCG_RATE_MISSING' : 'STCG_RATE_MISSING' })); return; }
        // G356: the tax-free amount belongs to the year of the SALE. A sale in a later year gets that year's full amount (the
        // yearly figure in force now, from the data), never what is left of this year's.
        var sy = fyOf(addDays(opts.today, d)), later = sy.start !== fyOf(opts.today).start, exl = 0;
        if (term === 'LONG_TERM' && later) {
          exl = num(tcv(tc, 'ltcg_annual_exemption_inr'));
          flags.push(exl === null ? 'LTCG_EXEMPTION_NOT_IN_DATA:' + sy.label : 'LTCG_EXEMPTION_OF_SALE_YEAR:' + sy.label + ':' + exl);
        } else if (term === 'LONG_TERM') { exl = num(opts.ltcgExemptionRemaining); if (exl === null) flags.push('LTCG_EXEMPTION_NOT_SET'); }
        var s = Math.min(sp / 100, cap), n = arbitrageNet(a, pre, t, { load: load / (a + growth), stt: sttRate, rate: rate, surcharge: s, cess: cess, exempt: exl || 0 }), ex = n.exempt;
        stt = n.stt; gain = n.gain; tax = n.tax;
        math = 'gain ' + round2(growth) + (load ? ' - exit load ' + round2(load) : '') + '; STT on redemption ' + round2(stt) + ' (not deductible); ' + (term === 'LONG_TERM' ? 'long-term' : 'short-term') +
          ' (equity-oriented fund) ' + round4(rate * 100) + '% x ' + round4(1 + s) + ' x ' + round4(1 + cess) + ' on ' + round2(Math.max(0, gain - ex)) + (ex ? ' after exemption ' + round2(ex) + (later ? ' of ' + sy.label : '') : '') + ' = ' + round2(tax);
      }
      var net = gain - stt - tax;
      rows.push(Object.assign(row, { ok: true, pre_tax_pct: pre, source: r.source, asof: r.asof, gross_gain: round2(growth), exit_load: round2(load), stt: round2(stt), tax: round2(tax), net_gain: round2(net),
        post_tax_pct: round2((Math.pow(1 + net / a, 1 / t) - 1) * 100), term: term, math: math + '; net ' + round2(net) }));
    });
    var okRows = rows.filter(function (r) { return r.ok; }), best = null;
    okRows.forEach(function (r) { if (!best || r.net_gain > best.net_gain) best = r; });
    return { ok: true, amount: a, days: d, rows: rows, best: best ? best.product : null, flags: flags.filter(function (x, i, arr) { return arr.indexOf(x) === i; }),
      note: 'Estimates: the rates are yours (each with its source and date); fund returns are expected, never guaranteed. Not tax advice; information only.' };
  }

  /* ---------- is the file fresh? (D26; audit 9 Dec 2026, WEB-02) ----------
   * Pure function for the stale banner. latest = the parsed latest.json (or null); nowIst = today's date in
   * IST ('YYYY-MM-DD' or an ISO time). The old test "generated today, else stale" was wrong every morning until
   * the run landed, all weekend, and for a Saturday weekly file opened on Monday.
   * FRESH when no stale reason below applies and one of these holds:
   *   GENERATED_TODAY     generated_at_ist is today;
   *   VALID_FOR_SESSION   actions_valid_from.session_date >= today (an evening file read the next morning; a
   *                       Saturday weekly file read on Monday; a pre-holiday file read on the holiday);
   *   LAST_SESSION_CLOSE  data_asof is the last completed session expected by today = the last weekday before
   *                       today (the browser has no holiday list, so a weekday holiday is covered by the two
   *                       rules above, which use the engine's own calendar).
   * awaiting_morning_run (with a plain note) marks a fresh file that was written on an earlier day for today's
   * session: the day's morning run has not landed yet. It is information, not a warning.
   * STALE when the engine says so (freshness.is_stale), when data_asof is older than the engine's own
   * expected session, when none of the three holds (the file is at least one session behind), or when there
   * is no file. */
  // 09-11: nowIst with a time ('...T16:00'): from opts.times.watch on (data/day_times.json, D215) plus 9 minutes, a file still waiting for the session's morning run
  // sets morning_run_missing (amber on the page) instead of awaiting_morning_run. The timer has looked and started the
  // list once more by then (judgement); a late GitHub fallback run can still bring the list until 15:30 IST. It is a warning about the news and red flags; the closes themselves are still fresh.
  var DAY_TIMES = { list_by_text: 'by 09:00 IST', watch: '09:06' };      // the early set, when the file is not there
  function plusMinutes(hhmm, n) { var m = Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3)) + n; return ('0' + Math.floor(m / 60)).slice(-2) + ':' + ('0' + m % 60).slice(-2); }
  function isWeekend(d) { var k = new Date(Date.parse(d + 'T00:00:00Z')).getUTCDay(); return k === 0 || k === 6; }
  function prevWeekday(d) { var x = addDays(d, -1); while (isWeekend(x)) x = addDays(x, -1); return x; }
  function freshnessView(latest, nowIst, opts) {
    opts = opts || {};
    var times = opts.times && /^\d\d:\d\d$/.test(opts.times.watch) ? opts.times : DAY_TIMES;
    var today = String(nowIst || '').slice(0, 10);
    var out = { stale: false, reasons: [], fresh_because: null, today: today, expected_close: null, text: '', awaiting_morning_run: false, morning_run_missing: false, note: '' };
    if (!latest) { out.stale = true; out.reasons.push('latest.json not available (' + (opts.loadError || 'not loaded') + ')'); out.text = 'Stale: ' + out.reasons[0]; return out; }
    if (!isDate(today)) { out.stale = true; out.reasons.push('today\'s date is not known'); out.text = 'Stale: ' + out.reasons[0]; return out; }
    var gen = String(latest.generated_at_ist || ''), genDay = gen.slice(0, 10), asof = latest.data_asof;
    var f = latest.freshness, ps = latest.pipeline_status, vf = latest.actions_valid_from;
    if (f && f.is_stale) out.reasons = out.reasons.concat(f.stale_reasons && f.stale_reasons.length ? f.stale_reasons : ['the engine marked the data stale']);
    if (ps && isDate(ps.expected_session) && isDate(asof) && asof < ps.expected_session) out.reasons.push('closes ' + asof + ' are older than the expected session ' + ps.expected_session);
    var expected = prevWeekday(today);
    out.expected_close = expected;
    if (isDate(genDay) && genDay === today) out.fresh_because = 'GENERATED_TODAY';
    else if (vf && isDate(vf.session_date) && vf.session_date >= today) out.fresh_because = 'VALID_FOR_SESSION';
    else if (isDate(asof) && asof >= expected) out.fresh_because = 'LAST_SESSION_CLOSE';
    else out.reasons.push(isDate(asof) ? 'closes ' + asof + ' are older than the last completed session ' + expected + ' (file generated ' + (isDate(genDay) ? genDay : 'on an unknown date') + ', today is ' + today + ' IST)' : 'the file has no data date (data_asof)');
    out.stale = out.reasons.length > 0;
    var when = isDate(genDay) ? genDay + (/T\d{2}:\d{2}/.test(gen) ? ' ' + gen.slice(11, 16) : '') + ' IST' : 'unknown time';
    // Fresh, but written on an earlier day for TODAY's session: the morning run (which adds
    // today's newspapers and red flags) has not been published yet. A calm note, never a stale banner.
    out.awaiting_morning_run = !out.stale && out.fresh_because === 'VALID_FOR_SESSION' && vf.session_date === today;
    var clock = /T(\d{2}:\d{2})/.exec(String(nowIst || ''));
    if (out.awaiting_morning_run && clock && clock[1] >= plusMinutes(times.watch, 9)) { out.awaiting_morning_run = false; out.morning_run_missing = true; }
    out.note = out.awaiting_morning_run ? 'This file was written on ' + when + ' for today\'s session. Today\'s morning run (on the site ' + times.list_by_text + ' on market days) adds today\'s newspapers and red flags; it is not published yet.' :
      out.morning_run_missing ? 'Today\'s morning run did not publish a list. You see the list of ' + when + ', without today\'s newspapers and red flags: check the news on a stock yourself before you order.' : '';
    out.text = out.stale ? 'Stale: ' + out.reasons.join('; ')
      : 'Fresh: closes of ' + asof + ', generated ' + when +
        (out.fresh_because === 'GENERATED_TODAY' ? ' (today)' : out.fresh_because === 'VALID_FOR_SESSION' ? '; valid for the session of ' + vf.session_date : '; the last completed session') + (out.morning_run_missing ? ', but without today\'s newspapers and red flags (the morning run did not publish)' : '') + '.';
    return out;
  }

  /* ---------- newspapers read: never "4 of 4" when they were only partly read (audit WEB-14) ---------- */
  function papersSummary(papers) {
    var list = Array.isArray(papers) ? papers : [], o = { total: list.length, read: 0, partial: 0, not_read: 0 };
    list.forEach(function (p) { if (p && p.status === 'READ') o.read++; else if (p && p.status === 'PARTIAL') o.partial++; else o.not_read++; });
    o.all_read = o.total > 0 && o.read === o.total;
    o.headline = !o.total ? 'n/a' : o.all_read ? o.read + ' of ' + o.total
      : o.partial && !o.read ? o.partial + ' partly read' : o.read + ' of ' + o.total + ' read';
    var parts = [];
    if (!o.all_read && o.read && o.partial) parts.push(o.partial + ' partly read');
    if (o.not_read) parts.push(o.not_read + ' not read');
    o.detail = parts.join(' · ');
    return o;
  }
  // A summary clipped in the middle of a sentence is shown up to its last full sentence (audit WEB-14).
  function sentenceEnd(text) {
    var s = String(text == null ? '' : text).trim();
    if (!s || /[.!?)\]"']$/.test(s)) return s;
    var m = s.match(/^[\s\S]*[.!?](?=\s)/);
    return m ? m[0] : s + ' ...';
  }

  /* ---------- 8 AM prompt builder (kept from the skill; optional) ---------- */

  /* ---------- actions_valid_from (latest.json 2.1 additive; Step 4A, timing decided 9 Dec 2026) ----------
   * How the Today page shows when the actions are valid. Pure function (no DOM) so node tests can run it.
   *   PRE_OPEN     -> kind 'none'   (the run finished before the planned 09:15 open: nothing special)
   *   MARKET_HOURS -> kind 'info'   (a list made while the market is open, e.g. after a late paper: a calm info line, never a warning)
   *   AFTER_CLOSE  -> kind 'banner' (finished after the planned session's 15:30 close: amber banner,
   *                                  valid from the next open = session_date)
   * Anything else (missing field, old file, unknown code) -> 'none'. The text is the engine's note when present. */
  var VALID_FROM_MARKET_NOTE = 'prices have moved since - check the live price before ordering.';
  function validFromView(v) {
    var none = { kind: 'none', reason: v && v.reason ? String(v.reason) : null, text: '' };
    if (!v || typeof v !== 'object' || !isDate(v.session_date)) return none;
    var at = typeof v.run_finished_ist === 'string' && /T\d{2}:\d{2}/.test(v.run_finished_ist) ? v.run_finished_ist.slice(11, 16) + ' IST' : 'during market hours';
    var close = isDate(v.signal_close) ? v.signal_close : 'the previous session';
    if (v.reason === 'MARKET_HOURS') {
      return { kind: 'info', reason: 'MARKET_HOURS', session_date: v.session_date,
        text: typeof v.note === 'string' && v.note ? v.note : 'Signals use the close of ' + close + '; published ' + at + ' while the market is open; ' + VALID_FROM_MARKET_NOTE };
    }
    if (v.reason === 'AFTER_CLOSE') {
      return { kind: 'banner', reason: 'AFTER_CLOSE', session_date: v.session_date,
        title: 'Published after the close: these actions are valid from the next open, ' + v.session_date + ' (09:15 IST)',
        text: typeof v.note === 'string' && v.note ? v.note : 'Signals use the close of ' + close + '; the ' + (v.planned_session || 'planned') + ' session had closed when the run finished.' };
    }
    return none;
  }

  /* ---------- W5 algo order-ticket quantity (fixed-fractional sizing; engine/algo/sizing.py) ----------
   * by_risk = floor(capital x risk% / 100 / risk_per_share); by_weight = floor(capital x max_weight% / 100 / price);
   * quantity = min(both): whole shares, rounded DOWN. Capital comes only from Jay's private profile (browser);
   * latest.json never carries a quantity. Invalid input -> null (the page says what is missing). Shared vectors:
   * test_vectors.json algo_sizing (same results in Python). */
  function algoQuantity(capital, riskPct, riskPerShare, maxWeightPct, price) {
    var c = num(capital), r = num(riskPct), rps = num(riskPerShare), w = num(maxWeightPct), p = num(price);
    if ([c, r, rps, w, p].some(function (x) { return x === null || !(x > 0); })) return null;
    var byRisk = Math.floor(c * r / 100 / rps + 1e-9), byWeight = Math.floor(c * w / 100 / p + 1e-9);
    var q = Math.min(byRisk, byWeight);
    return { quantity: q, by_risk: byRisk, by_weight: byWeight, capped: byWeight < byRisk,
      risk_inr: Math.round(q * rps * 100) / 100, value_inr: Math.round(q * p * 100) / 100 };
  }
  // Exposure of a list of algo BUY tickets (audit WEB-10). Every ticket is sized on the FULL capital, so N
  // tickets of up to max_weight% each can add up to far more than 100% of it. fits = how many full-size
  // positions the capital holds (floor(100 / max_weight%)); maxPositions = Jay's own optional limit.
  function algoExposure(signals, maxWeightPct, maxPositions) {
    var n = num(signals), w = num(maxWeightPct), m = num(maxPositions);
    if (n === null || n < 0 || w === null || !(w > 0)) return null;
    n = Math.floor(n);
    var fits = Math.floor(100 / w + 1e-9), mine = m !== null && m >= 1 ? Math.floor(m) : null;
    var limit = mine !== null ? Math.min(mine, fits) : fits, k = Math.min(n, limit);
    return { signals: n, per_signal_pct: w, total_pct: round2(n * w), fits: fits, choose_at_most: k, chosen_pct: round2(k * w),
      over_capital: n * w > 100 + 1e-9, limited_by: mine !== null && mine < fits ? 'YOUR_LIMIT' : 'CAPITAL' };
  }
  // Capital for algo sizing: user_profile.json algo.capital_inr (optional algo.risk_per_trade_pct /
  // algo.max_position_weight_pct override latest.json algo.sizing). No profile or no capital -> null.
  function algoCapital(profile, sizing) {
    var a = profile && profile.algo, s = sizing || {};
    if (!a || num(a.capital_inr) === null || !(num(a.capital_inr) > 0)) return null;
    return { capital: num(a.capital_inr),
      risk_pct: num(a.risk_per_trade_pct) !== null && num(a.risk_per_trade_pct) > 0 ? num(a.risk_per_trade_pct) : num(s.risk_per_trade_pct),
      max_weight_pct: num(a.max_position_weight_pct) !== null && num(a.max_position_weight_pct) > 0 ? num(a.max_position_weight_pct) : num(s.max_position_weight_pct) };
  }

  /* ---------- Today's list (W7, audit batch 5; batch 6A) ----------
   * engine/decision/todays_list.py is the Python twin of the functions below; website/data/test_vectors.json
   * (checks_passed, check_inputs, news_signal, holding_verdict, algo_position_alerts, news_position_alerts) must
   * give the same answers in both (AD4). Your holdings are worked out HERE, in this tab, and never leave it.
   *
   * News score: expert BUY/ACCUMULATE calls of sources that have earned rank weight in the scorecard (D18) minus
   * every expert SELL/REDUCE call, plus POSITIVE minus NEGATIVE company news.
   * "Checks passed" (batch 6A.4, review C1 #5; it replaces the confidence label): one pill per non-overlapping fact
   * - RANK, REGIME, RED_FLAGS, DATA, LIQUIDITY_SERIES, LIVE_PRICE (the morning run's live-price guard, L.2), NEWSPAPERS,
   * NSE_FILINGS - each PASS, WARN, FAIL or NOT_CHECKED. A pill only informs, warns or blocks; nothing upgrades. */
  var BUY_CALLS = { BUY: 1, ACCUMULATE: 1 }, SELL_CALLS = { SELL: 1, REDUCE: 1 };
  // Same as todays_list.is_sell_call (audit 02-11): an AVOID has no call code, but it is a negative call
  function isSellCall(c) { return !!c && (SELL_CALLS[c.call] === 1 || c.action === 'AVOID'); }
  function newsScore(row) {
    var r = row || {}, calls = r.expert_calls || [], bal = r.news_balance || {};
    var buys = calls.filter(function (c) { return c && BUY_CALLS[c.call] && c.scorecard && c.scorecard.eligible_for_weight === true; }).length;
    var shown = calls.filter(function (c) { return c && BUY_CALLS[c.call]; }).length;
    var sells = calls.filter(isSellCall).length;
    var pos = Math.trunc(num(bal.POSITIVE) || 0), neg = Math.trunc(num(bal.NEGATIVE) || 0), neu = Math.trunc(num(bal.NEUTRAL) || 0);
    return { score: buys - sells + pos - neg, expert_buy_counted: buys, expert_buy_shown: shown, expert_sell: sells,
      positive: pos, negative: neg, neutral: neu, mentions: calls.length + pos + neg + neu };
  }
  // POSITIVE | NEGATIVE | NEUTRAL | MISSING. MISSING = no paper or magazine of the edition was read.
  function newsSignal(row, overall) {
    if (overall === 'MISSING') return 'MISSING';
    var s = newsScore(row).score;
    return s > 0 ? 'POSITIVE' : s < 0 ? 'NEGATIVE' : 'NEUTRAL';
  }
  var CHECK_IDS = ['RANK', 'REGIME', 'RED_FLAGS', 'DATA', 'LIQUIDITY_SERIES', 'LIVE_PRICE', 'NEWSPAPERS', 'NSE_FILINGS'];
  var SURVEILLANCE_SERIES = { BE: 1, BZ: 1 };
  // CA_RESIDUAL_REVIEW (G034, B2-3): a corporate-action residual above 12% in the lookback - the series is not trusted
  var STALE_DATA_GATES = { STALE_PRICES: 1, PRICE_SOURCE_FAILED: 1, PRICE_GAPS_IN_LOOKBACK: 1, CORPORATE_ACTIONS_UNVERIFIED: 1, CA_RESIDUAL_REVIEW: 1 };
  function intOrNull(x) { return typeof x === 'number' && isFinite(x) && Math.floor(x) === x ? x : null; }
  function pill(id, state, text) { return { id: id, state: state, text: text }; }
  // Same as todays_list.filings_failed_text: the failed NSE filing feeds of a PARTIAL day (AUD-A-01).
  function filingsFailedText(failed) {
    var names = (Array.isArray(failed) ? failed : []).map(String).filter(function (x) { return x.trim() !== ''; });
    return names.length ? names.join(', ') : 'some feeds';
  }
  var FILINGS_CUT = ' cut (more items than the tool reads)';       // G138; the same words in todays_list.py
  // Same as todays_list.checks_passed (flat inputs -> pills). See CHECKS_RULE there for the meaning of each state.
  function checksPassed(inp) {
    var i = inp || {}, out = [], cut = Array.isArray(i.filings_truncated) ? i.filings_truncated.map(String) : [];
    var rank = intOrNull(i.rank), topN = intOrNull(i.top_n), hold = intOrNull(i.hold_rank);
    if (rank === null) out.push(pill('RANK', 'NOT_CHECKED', 'Not ranked'));
    else if (topN !== null && rank <= topN) out.push(pill('RANK', 'PASS', 'Rank #' + rank + ' (buy band: top ' + topN + ')'));
    else if (hold !== null && rank <= hold) out.push(pill('RANK', 'WARN', 'Rank #' + rank + ' (hold zone, up to ' + hold + ')'));
    else out.push(pill('RANK', 'FAIL', 'Rank #' + rank + (hold ? ' (worse than the hold rank ' + hold + ')' : '')));
    out.push(i.regime === 'RISK_ON' ? pill('REGIME', 'PASS', 'Regime: NIFTY 50 above its 200-day EMA')
      : i.regime === 'RISK_OFF' ? pill('REGIME', 'FAIL', 'Regime: NIFTY 50 below its 200-day EMA') : pill('REGIME', 'NOT_CHECKED', 'Regime: unknown'));
    if (i.red_flag === 'CONFIRMED') out.push(pill('RED_FLAGS', 'FAIL', 'Red flags: CONFIRMED'));
    else if (i.red_flag === 'SUSPECTED') out.push(pill('RED_FLAGS', 'WARN', 'Red flags: SUSPECTED'));
    else if (i.red_flag_check_complete === false) out.push(pill('RED_FLAGS', 'NOT_CHECKED', 'Red flags: check incomplete'));
    // audit 02-5: never "clear" (nor PASS) with an official feed (SEBI, RBI, IBBI) not read
    else if (Array.isArray(i.official_failed) && i.official_failed.length) out.push(pill('RED_FLAGS', 'NOT_CHECKED', 'Red flags: none found, but not checked today at ' + i.official_failed.map(String).join(', ')));
    // last audit 1 (LA03-1): a stored day that cannot be read was not looked at
    else if (Array.isArray(i.lookback_unread) && i.lookback_unread.length) out.push(pill('RED_FLAGS', 'NOT_CHECKED', 'Red flags: none found, but stored news cannot be read: ' + i.lookback_unread.map(String).join('; ')));
    else if (i.filings === 'OK' && !cut.length) out.push(pill('RED_FLAGS', 'PASS', 'Red flags: clear'));
    // AUD-A-01: never "clear" for a check that could not run (the NSE_FILINGS pill carries the state)
    else out.push(pill('RED_FLAGS', 'PASS', 'Red flags: none found' + (i.filings === 'PARTIAL' || i.filings === 'OK' ? ' (NSE filings partly checked)' : ' (NSE filings not checked today)')));
    out.push(i.data === 'FRESH' ? pill('DATA', 'PASS', 'Data: fresh')
      : i.data === 'MISSING' ? pill('DATA', 'NOT_CHECKED', "Data: not in the engine's data") : pill('DATA', 'FAIL', 'Data: stale or incomplete'));
    if (SURVEILLANCE_SERIES[i.series]) out.push(pill('LIQUIDITY_SERIES', 'FAIL', 'Liquidity & series: series ' + i.series + ' (surveillance)'));
    else if (i.liquidity === 'BOTTOM_10PCT') out.push(pill('LIQUIDITY_SERIES', 'FAIL', 'Liquidity & series: bottom 10% by traded value'));
    else if (i.liquidity === 'BELOW_LIMIT') out.push(pill('LIQUIDITY_SERIES', 'FAIL', 'Liquidity & series: below the daily trading limit'));
    else if (i.liquidity === 'OK') out.push(pill('LIQUIDITY_SERIES', 'PASS', 'Liquidity & series: OK'));
    else out.push(pill('LIQUIDITY_SERIES', 'NOT_CHECKED', 'Liquidity & series: not checked'));
    var lp = i.live_price, lw = typeof i.live_why === 'string' && i.live_why ? i.live_why : null;
    if (lp === 'PASS' && lw) out.push(pill('LIVE_PRICE', 'PASS', 'Live price guard: ' + lw));
    else if (lp === 'FAIL' && lw) out.push(pill('LIVE_PRICE', 'FAIL', 'Live price guard: ' + lw + ' - moved too far, WATCH'));
    else if (lw) out.push(pill('LIVE_PRICE', 'NOT_CHECKED', 'Live price guard: price not checked (' + lw + ')'));
    else out.push(pill('LIVE_PRICE', 'NOT_CHECKED', 'Live price guard: not checked - check the live price yourself'));
    var papers = i.newspapers, news = i.news;
    if (papers !== 'READ' && papers !== 'PARTIAL') out.push(pill('NEWSPAPERS', 'NOT_CHECKED', 'Newspapers: not read today'));
    else if (news === 'NEGATIVE') out.push(pill('NEWSPAPERS', 'WARN', 'Newspapers: ' + (papers === 'READ' ? 'read' : 'partly read') + ' today - negative news on this stock'));
    else if (papers === 'READ') out.push(pill('NEWSPAPERS', 'PASS', 'Newspapers: read today'));
    else out.push(pill('NEWSPAPERS', 'WARN', 'Newspapers: partly read today'));
    var cutText = cut.length ? cut.join(', ') + FILINGS_CUT : '';                                 // G138: a feed over the item cap
    out.push(i.filings === 'OK' && !cut.length ? pill('NSE_FILINGS', 'PASS', 'NSE filings: checked today')
      : i.filings === 'OK' ? pill('NSE_FILINGS', 'WARN', 'NSE filings partly checked: ' + cutText)
      : i.filings === 'PARTIAL' ? pill('NSE_FILINGS', 'WARN', 'NSE filings partly checked: ' + filingsFailedText(i.filings_failed) + ' failed' + (cut.length ? '; ' + cutText : ''))
      : pill('NSE_FILINGS', 'NOT_CHECKED', 'NSE filings: not checked today' + (i.filings === 'STALE' ? ' (facts from an earlier day)' : '')));
    var by = { PASS: [], WARN: [], FAIL: [], NOT_CHECKED: [] };
    out.forEach(function (x) { by[x.state].push(x.id); });
    return { pills: out, passed: by.PASS.length, total: out.length, failed: by.FAIL, warned: by.WARN, not_checked: by.NOT_CHECKED };
  }
  // The surveillance series of the latest bar from the watchlist row ('SURVEILLANCE_SERIES BE' flag) or null.
  function seriesOf(row) {
    var fl = (row && row.flags) || [], k;
    for (k = 0; k < fl.length; k++) {
      var parts = String(fl[k]).split(/\s+/);
      if (parts[0] === 'SURVEILLANCE_SERIES' && parts.length > 1 && SURVEILLANCE_SERIES[parts[1]]) return parts[1];
    }
    return ((row && row.reasons) || []).map(String).indexOf('SURVEILLANCE_SERIES') >= 0 ? 'BE' : null;
  }
  // todays_list.news_effective: MISSING when no paper or magazine was read or the per-stock news layer failed.
  function newsEffective(ns) {
    return !ns || ns.layer === 'FAILED' || (ns.overall !== 'READ' && ns.overall !== 'PARTIAL') ? 'MISSING' : ns.overall;
  }
  function storeBlocked(latest) {
    var st = ((((latest || {}).pipeline_status || {}).sources || {}).market_data_store);
    if (!st || typeof st !== 'object') return false;
    if (st.status !== 'ok') return true;
    var need = num(st.min_coverage_share), share = num(st.coverage_share), n = num(st.coverage_symbols), total = num(st.coverage_universe);
    if (need !== null && n !== null && total) return n / total < need;
    return need !== null && share !== null && share < need;
  }
  // Same as todays_list.live_quote_of: the live-price guard's verdict on one symbol (batch B3, L.2), or null.
  var LIVE_GUARD_STATES = { PASS: 1, FAIL: 1, NOT_CHECKED: 1 };
  function liveQuoteOf(latest, symbol) {
    var t = latest && latest.todays_list, lg = t && typeof t === 'object' ? t.live_guard : null;
    var q = lg && typeof lg === 'object' && lg.quotes && typeof lg.quotes === 'object' ? lg.quotes[symbol] : null;
    if (!q || typeof q !== 'object' || !LIVE_GUARD_STATES[q.state] || typeof q.why !== 'string') return null;
    return { state: q.state, why: q.why };
  }
  // Same as todays_list.check_inputs: the flat inputs for one symbol from the PUBLIC sections of latest.json only.
  function checkInputs(latest, symbol) {
    var d = latest || {}, w = null;
    (d.watchlist || []).forEach(function (x) { if (x && x.symbol === symbol) w = x; });
    var model = d.model || {}, fr = d.freshness || {}, nnb = fr.no_new_buys_reasons || [];
    var reasons = ((w && w.reasons) || []).map(String), lvl = null;
    (d.red_flags || []).forEach(function (f) {
      if (!f || f.symbol !== symbol) return;
      lvl = (f.level === 'CONFIRMED' || lvl === 'CONFIRMED') ? 'CONFIRMED' : 'SUSPECTED';
    });
    if (lvl === null && w && (((w.flags || []).some(function (f) { return String(f).indexOf('ADVERSE_EVENT:') === 0; }))
        || ((w.triage_inputs || {}).red_flags || []).length || reasons.indexOf('NEWS_VETO_REVIEW_REQUIRED') >= 0)) lvl = 'SUSPECTED';
    var stale = fr.is_stale === true || storeBlocked(d) || nnb.indexOf('STORE_INCOMPLETE') >= 0 ||
      reasons.some(function (r) { return STALE_DATA_GATES[r]; });
    var liq = !w ? null : reasons.indexOf('LIQUIDITY_BOTTOM_10PCT') >= 0 ? 'BOTTOM_10PCT' : reasons.indexOf('BELOW_TRADING_LIMIT') >= 0 ? 'BELOW_LIMIT' : reasons.indexOf('LIQUIDITY_DATA_MISSING') >= 0 ? 'MISSING' : 'OK';
    var ns = (d.todays_list && typeof d.todays_list === 'object') ? d.todays_list.news_status : null;
    var papers = ns ? newsEffective(ns) : 'MISSING';
    var sn = ((d.stock_news || {}).symbols || {})[symbol], lq = liveQuoteOf(d, symbol);
    var out = { rank: intOrNull(w ? w.rank : null), top_n: intOrNull(model.top_n), hold_rank: intOrNull(model.hold_rank),
      regime: (d.regime || {}).state === undefined ? null : (d.regime || {}).state, red_flag: lvl,
      red_flag_check_complete: nnb.indexOf('RED_FLAG_CHECK_INCOMPLETE') < 0,
      data: !w ? 'MISSING' : stale ? 'STALE' : 'FRESH', liquidity: liq, series: w ? seriesOf(w) : outsideSeries(symbol, d.surveillance_series),
      live_price: lq ? lq.state : 'NOT_CHECKED', live_why: lq ? lq.why : null, newspapers: papers, news: newsSignal(sn, papers),
      filings: (ns && ns.filings_state) || 'MISSING',
      filings_failed: ns && ns.filings_state === 'PARTIAL' && Array.isArray(ns.filings_failed_feeds) && ns.filings_failed_feeds.length
        ? ns.filings_failed_feeds.map(String) : null };
    if (ns && Array.isArray(ns.filings_truncated_feeds) && ns.filings_truncated_feeds.length) out.filings_truncated = ns.filings_truncated_feeds.map(String);
    if (ns && Array.isArray(ns.official_failed_feeds) && ns.official_failed_feeds.length) out.official_failed = ns.official_failed_feeds.map(String);
    if (ns && Array.isArray(ns.lookback_unread) && ns.lookback_unread.length) out.lookback_unread = ns.lookback_unread.map(String);
    return out;
  }

  /* ---------- your holdings on Today's list: SELL / TRIM / WATCH / HOLD (fault 1 of the W7 branch) ----------
   * SELL only for one of Jay's sell rules (section 10): a stop-loss (D22b: STOP_LOSS_ENTRY, STOP_LOSS_TRAIL), a
   * CONFIRMED red flag (D22c), a rank exit that the weekly check has confirmed (D22a: RANK_EXIT - a pending one,
   * RANK_EXIT_PENDING, is WATCH) - or an algo exit on a position YOU marked as an algo position (optional
   * holdings.csv column algo_strategy). A weight above the trim level is TRIM (D22d), never SELL. A SUSPECTED red
   * flag is WATCH ("check before deciding", no new buys). Everything in doubt is WATCH (fail closed): an alert that
   * says SELL with any other code is not a sale. The alerts come from sellAlerts() above (the rules are not
   * written twice), plus the three small alert makers below. */
  var SELL_RULE_CODES = { STOP_LOSS_ENTRY: 1, STOP_LOSS_TRAIL: 1, RED_FLAG_CONFIRMED: 1, RANK_EXIT: 1 };
  var ALGO_SELL_CODES = { ALGO_EXIT: 1, ALGO_STOPPED: 1, ALGO_TARGET_HIT: 1, ALGO_EXITED: 1, ALGO_EXPIRED: 1 };
  var PRICE_RULE_CODES = { STOP_LOSS_ENTRY: 1, STOP_LOSS_TRAIL: 1, TRIM: 1, TRIM_BELOW_ONE_SHARE: 1, TRIM_BELOW_MIN_ORDER: 1 };       // not applied across a demerger (CODE-03)
  // not applied while an unadjusted demerger is in the engine's lookback, bought before or after it (G001 / G125)
  var LOOKBACK_RULE_CODES = { RANK_EXIT: 1, ALGO_EXIT: 1, ALGO_STOPPED: 1, ALGO_TARGET_HIT: 1, ALGO_EXITED: 1, ALGO_EXPIRED: 1 };
  var DATA_CODES = { NEEDS_DATA: 1, NOT_IN_MODEL_DATA: 1, COST_BASIS_CHECK: 1, DEMERGER_CHECK: 1, PRICE_MISSING: 1, CASH_EVENT_CHECK: 1, PRICE_JUMP_CHECK: 1, FILE_BEFORE_PRICES: 1 };
  var ALGO_CLOSED = { STOPPED: 1, TARGET_HIT: 1, EXITED: 1, EXPIRED: 1 };
  function cmpStr(a, b) { a = String(a); b = String(b); return a < b ? -1 : a > b ? 1 : 0; }
  // position = { id, buy_date, algo_strategy }. Each alert says algo_position: true only when the exit belongs to
  // a position marked as an algo position (and, for a tracked signal, only for the one it was bought on: algoOwnSignal).
  // LA05-1: of the signals of its strategy on the stock that were alive on the buying day (not closed before it): the newest from
  // before that day, else the one of its close. Each signal has its own stop, highest close and time limit.
  function algoOwnSignal(rows, symbol, marked, buy) {
    if (!marked || typeof buy !== 'string' || !buy) return null;
    var best = null, before = function (o) { return String(o.signal_at) < buy; };
    rows.forEach(function (o) {
      if (!o || o.symbol !== symbol || o.strategy !== marked || String(o.signal_at || '9999') > buy || !(o.state === 'VALID' || buy <= String(o.since || ''))) return;
      if (!best || (before(o) !== before(best) ? before(o) : String(o.signal_at) > String(best.signal_at))) best = o;
    });
    return best;
  }
  function algoPositionAlerts(position, algo, asof) {
    var out = [], p = position || {};
    if (!algo || algo.status !== 'OK') return out;
    var marked = p.algo_strategy || null, buy = p.buy_date;
    (algo.signals || []).filter(function (s) { return s && s.symbol === p.id && s.side === 'EXIT'; })
      .sort(function (a, b) { return cmpStr(a.strategy, b.strategy); }).forEach(function (s) {
        if (s.status === 'ACTIVE') out.push({ code: 'ALGO_EXIT', rule: 'W5', severity: marked ? 'SELL' : 'WATCH', algo_position: !!marked, strategy: s.strategy,
          text: 'Algo exit signal ' + s.strategy + ' (Passed screen (not proven)) at the close of ' + s.signal_at + (marked ? ': this row is marked as an algo position, so its exit applies (next open, or during the session at the live price).' : '. This row is not marked as an algo position: a watch note, not a sale.') });
        else out.push({ code: 'ALGO_EXIT_INFO', rule: 'W5', severity: 'WATCH', algo_position: false, strategy: s.strategy,
          text: 'Algo exit signal ' + s.strategy + ' of an information-only strategy (it did not pass the activation screen). A watch note, never a sale.' });
      });
    // audit 1 (P5-2): closed_signals = closed more than 10 sessions ago; only the holding bought on that signal still hears of it
    var old = algo.closed_signals || [], tracked = (algo.open_signals || []).concat(old), own = algoOwnSignal(tracked, p.id, marked, buy);
    // LA05-2: an exit signal of an earlier close stays for a marked row that was bought on or before that day, until it is sold
    var past = (algo.exit_signals || []).filter(function (x) { return x && x.symbol === p.id; })[0];
    if (past && marked && typeof buy === 'string' && buy && buy <= String(past.since || '') && !out.some(function (a) { return a.code === 'ALGO_EXIT'; }))
      out.push({ code: 'ALGO_EXIT', rule: 'W5', severity: 'SELL', algo_position: true, strategy: past.strategy,
        text: 'Algo exit signal ' + past.strategy + ' (Passed screen (not proven)) at the close of ' + past.since + ': this row is marked as an algo position and was bought on or before that day, so its exit applies until it is sold.' });
    tracked.filter(function (o) { return o && o.symbol === p.id && ALGO_CLOSED[o.state]; })
      .sort(function (a, b) { return cmpStr(a.strategy, b.strategy) || cmpStr(a.since, b.since); }).forEach(function (o) {
        var mine = o === own;
        if (!mine && old.indexOf(o) >= 0) return;
        out.push({ code: 'ALGO_' + o.state, rule: 'W5', severity: mine ? 'SELL' : 'WATCH', algo_position: mine, strategy: o.strategy,
          text: 'Algo ' + o.strategy + ' signal of ' + o.signal_at + ' is ' + o.state + ' since the close of ' + o.since + (mine ? ': you marked this row as bought on that strategy, so its exit rule applies.' : '. Not matched to a position you marked as bought on it: a watch note.') });
      });
    return out;
  }
  // 04-6: a held stock whose algo EXIT rules could not be checked at the last close (latest.json algo.exit_not_checked).
  // "No exit signal" would then be silence, not an all-clear: WATCH for a row marked as an algo position, else a note.
  function algoNotCheckedAlerts(position, algo) {
    var p = position || {}, l = algo && algo.exit_not_checked;
    var r = Array.isArray(l) ? l.filter(function (x) { return x && x.symbol === p.id; })[0] : null, out = [];
    // audit 1 (P5-1, P5-3): the signal this row was bought on could not be checked: no price of the day, or the file is damaged
    var st = (algo && algo.open_signals_status) || {}, mark = p.algo_strategy, say = function (t) { out.push({ code: 'ALGO_EXIT_NOT_CHECKED', rule: 'W5', severity: 'WATCH', text: t }); };
    var own = algo ? algoOwnSignal((algo.open_signals || []).concat(algo.closed_signals || []), p.id, mark, p.buy_date) : null;
    // LA05-3: a signal of this very list is tracked from the next evening on, so it is no reason for a word
    var fresh = !!algo && (algo.signals || []).some(function (s) { return s && s.symbol === p.id && s.strategy === mark && s.side === 'BUY' && s.actionable && String(s.signal_at) <= String(p.buy_date || ''); });
    if (mark && algo && algo.status !== 'OK') say('The algo part is missing on this list, so the stop, target and exit of ' + mark + ' were NOT checked for this row: check them yourself.');
    else if (mark && algo && st.status === 'failed') say('The stop, target and exit of the algo signal ' + mark + ' were NOT checked for this row: ' + st.error + '; check them yourself.');
    else if (own && own.state === 'VALID' && (own.blocked_by || []).indexOf('DATA_CHECK') >= 0) say('The stop, target and exit of the algo signal ' + mark + ' were NOT checked for this row: ' + own.state_reason + '.');
    else if (mark && algo && Array.isArray(algo.open_signals) && !own && !fresh) say('No stop, target or time limit is watched for this row: this site follows no signal of ' + mark + ' on this stock from before ' +
      (p.buy_date ? 'its buying day' : 'its buying day, because the row has no buying date') + '. Check them yourself. Only the exit rules for every stock are looked at.');
    if (!r) return out;
    return out.concat([{ code: 'ALGO_EXIT_NOT_CHECKED', rule: 'W5', severity: p.algo_strategy ? 'WATCH' : 'INFO',
      text: 'The algo exit signals were NOT checked for this stock at the last close (' + ((r.reasons || []).join(', ') || 'no reason given') + '): no exit signal here does not mean all clear.' +
        (p.algo_strategy ? ' This row is marked as an algo position: check its exit rule yourself.' : '') }]);
  }
  // NR-3 (G022 rest): a held symbol OUTSIDE the store whose NSE series is BE / BZ (trade-for-trade, surveillance)
  // in latest.json surveillance_series (from the NF-3 symbol master): a WATCH note, never a sale. A stock inside the
  // store has the row flag SURVEILLANCE_SERIES instead, so it is never on this list.
  function outsideSeries(symbol, list) {      // 'BE' / 'BZ' or null; AS-64: checkInputs reads it too, so the pill names the series
    if (!Array.isArray(list) || typeof symbol !== 'string' || !symbol) return null;
    var r = list.filter(function (x) { return x && x.symbol === symbol && SURVEILLANCE_SERIES[x.series]; })[0];
    return r ? r.series : null;
  }
  function surveillancePositionAlerts(symbol, list) {
    var sr = outsideSeries(symbol, list);
    if (!sr) return [];
    return [{ code: 'SURVEILLANCE_SERIES_OUTSIDE', rule: 'G022', severity: 'WATCH',
      text: 'NSE lists this stock in series ' + sr + ' (trade-for-trade, a surveillance measure; NSE equity list, symbol master). A watch note, never a sale by itself: check the NSE surveillance page before adding.' }];
  }
  // Negative news on a held symbol: a WATCH note, never a sale by itself.
  function newsPositionAlerts(symbol, stockNews) {
    var r = stockNews && stockNews.symbols && stockNews.symbols[symbol];
    if (!r) return [];
    var neg = Math.trunc(num((r.news_balance || {}).NEGATIVE) || 0);
    var sells = (r.expert_calls || []).filter(isSellCall).length;
    if (!neg && !sells) return [];
    var bits = [];
    if (neg) bits.push(neg + ' negative company news item(s)');
    if (sells) bits.push(sells + ' expert sell/reduce call(s)');
    return [{ code: 'NEWS_NEGATIVE', rule: 'W6', severity: 'WATCH', text: 'Negative news in the last editions: ' + bits.join(', ') + '. A watch note, never a sale by itself.' }];
  }
  // An UNADJUSTED demerger (the engine's row flag "DEMERGER_UNADJUSTED_REVIEW <ex-date>", W3a; the engine sets it
  // while the ex-date is inside its 253-session lookback). After the buy date: the adjusted price falls on that date
  // without any loss to the holder, so the stop-loss and the trim rule are not applied across it (audit CODE-03:
  // WATCH DATA "check the cost basis"). Before or after the buy date: the false fall is in the rank lookback, so the
  // weekly rank exit and the algo exits are not applied (G001 / G125); an alert whose ex-dates are all on or before
  // the buy date is rank_only (the stop-loss and trim still apply). A CONFIRMED red flag still applies. No buy date
  // = cannot tell = alert (price rules off too).
  // G134 (B2-3): a demerger ADJUSTED in the series by a reviewed price-factor row (engine row flag
  // "DEMERGER_ADJUSTED <ex-date>", G044): the rank is right again, but the broker's average cost of a lot bought
  // BEFORE the ex-date is not on the adjusted price basis, so the stop-loss and trim stay off for that lot
  // (price_only alert, WATCH "check cost basis") until holdings.csv says cost_basis_checked=yes. No buy date =
  // cannot tell = alert (fail closed).
  // Last Audit 1, LA10-7: the same for a demerger that nobody adjusted and that is older than the price history the site reads (row flag
  // "DEMERGER_UNADJUSTED_OLD <ex-date>"): the rank is right, the old buying price is not (ITC bought before 6 Jan 2025).
  function adjustedDemergerAlert(holding, row) {
    if (holding.cost_basis_checked === true) return null;
    var buy = holding.buy_date, asof = isDate(row.asof) ? row.asof : null, dates = [], old = false;
    (row.flags || []).forEach(function (f) {
      var p = String(f).split(/\s+/);
      if ((p[0] !== 'DEMERGER_ADJUSTED' && p[0] !== 'DEMERGER_UNADJUSTED_OLD') || !isDate(p[1]) || (asof && p[1] > asof)) return;
      if ((!isDate(buy) || buy < p[1]) && dates.indexOf(p[1]) < 0) { dates.push(p[1]); old = old || p[0] !== 'DEMERGER_ADJUSTED'; }
    });
    if (!dates.length) return null;
    dates.sort();
    return { code: 'DEMERGER_CHECK', rule: 'DATA', severity: 'WATCH', price_only: true, dates: dates,
      text: 'Check cost basis (demerger ' + dates.join(', ') + '): ' + (old ? 'a part of the company became a share of its own and the price fell without a loss to you, but ' : 'the price history is now adjusted for the demerger, but ') +
        (isDate(buy) ? 'your lot was bought before it' : 'your file has no buy date') + ', so the average cost your broker shows may be on a different basis. The stop-loss and trim are not applied to this lot until you check the cost split and add cost_basis_checked=yes to its holdings.csv row. The weekly rank exit and a CONFIRMED red flag still apply.' };
  }
  // G140 / G158 (AR-E17): a DIVIDEND or RIGHTS ex-date whose amount NSE's corporate-action text does not give (engine
  // row flag "UNADJUSTED_CASH_EVENT <date> <KIND>", published only for model.json cash_event_unread_watch_sessions
  // sessions; a read amount is a CASH_EVENT_FACTOR and is adjusted instead) after the buy date: the stop-loss and trim
  // are not applied across it meanwhile (price rules only; the rank exit and a CONFIRMED red flag still apply -
  // momentum is price-only, as in NSE's own indices). No buy date = alert.
  function cashEventAlert(holding, row) {
    if (!holding || holding.type !== 'STOCK' || !row) return null;
    var buy = holding.buy_date, asof = isDate(row.asof) ? row.asof : null, dates = [], kinds = [];
    (row.flags || []).forEach(function (f) {
      var p = String(f).split(/\s+/);
      if (p[0] !== 'UNADJUSTED_CASH_EVENT' || !isDate(p[1]) || (asof && p[1] > asof)) return;
      if ((!isDate(buy) || p[1] > buy) && dates.indexOf(p[1]) < 0) { dates.push(p[1]); kinds.push((p[2] || '').toLowerCase() === 'rights' ? 'rights issue' : 'dividend'); }
    });
    if (!dates.length) return null;
    var both = dates.map(function (d, i) { return kinds[i] + ' ' + d; });
    return { code: 'CASH_EVENT_CHECK', rule: 'DATA', severity: 'WATCH', dates: dates.slice().sort(),
      text: 'Amount not read: ' + both.join(', ') + (isDate(buy) ? ' after your buy date' : ' (no buy date in your file, so it cannot be ruled out)') +
        ': NSE\'s text gives no amount, so the price history cannot be adjusted for it and the drop on that date may not be a loss (you got the money). The stop-loss and trim are not applied across it for a few weeks (the engine then compares again). The weekly rank exit and a CONFIRMED red flag still apply.' };
  }
  function demergerAlert(holding, row) {
    if (!holding || holding.type !== 'STOCK' || !row) return null;
    var dates = [], bare = false;
    (row.flags || []).concat(row.reasons || []).forEach(function (f) {
      f = String(f);
      if (f.indexOf('DEMERGER_UNADJUSTED_REVIEW') !== 0) return;
      var d = f.split(/\s+/)[1];
      if (isDate(d)) { if (dates.indexOf(d) < 0) dates.push(d); } else bare = true;
    });
    var adjusted = adjustedDemergerAlert(holding, row);
    if (!dates.length && !bare) return adjusted;
    var buy = holding.buy_date, asof = isDate(row.asof) ? row.asof : null;
    var after = dates.filter(function (d) { return !isDate(buy) || (d > buy && (!asof || d <= asof)); });
    if (!after.length && !bare && adjusted) {
      // unadjusted before the buy date (rank off) AND an adjusted one before it (price off): both off
      return { code: 'DEMERGER_CHECK', rule: 'DATA', severity: 'WATCH', dates: dates.concat(adjusted.dates).sort(),
        text: 'Unadjusted demerger on ' + dates.join(', ') + ' (the weekly rank exit and algo exits are not checked) and ' + adjusted.text.charAt(0).toLowerCase() + adjusted.text.slice(1) };
    }
    if (!after.length && !bare) {
      return { code: 'DEMERGER_CHECK', rule: 'DATA', severity: 'WATCH', rank_only: true, dates: dates.sort(),
        text: 'Unadjusted demerger on ' + dates.join(', ') + ', before your buy date: the price history still holds the false fall, so the model cannot rank the stock and the weekly rank exit is not checked (algo exits neither). The stop-loss and trim rules still apply (they compare prices after the demerger), and so does a CONFIRMED red flag.' };
    }
    return { code: 'DEMERGER_CHECK', rule: 'DATA', severity: 'WATCH', dates: after.sort(),
      text: 'Unadjusted demerger' + (after.length ? ' on ' + after.join(', ') : '') + (isDate(buy) ? ' after your buy date' : ' (no buy date in your file, so it cannot be ruled out)') +
        ': the price drop on that date is not a loss. The stop-loss and trim rules are not applied across it - check the cost basis your broker shows. The weekly rank exit and algo exits are not checked while the false fall is in the price history (G001). A CONFIRMED red flag still applies.' };
  }
  // 07-2: the note beside a lot whose price history holds an unexplained jump after its buy date (priceJump above).
  function priceJumpAlert(holding, row) {
    var j = priceJump(holding, row);
    if (!j) return null;
    if (isDate(row.outside_since)) return { code: 'PRICE_JUMP_CHECK', rule: 'DATA', severity: 'WATCH', dates: j.dates, outside: true,
      text: 'Check by hand: the price of this share jumped on ' + j.dates.join(', ') + (isDate(holding.buy_date) ? ' after your buy date' : ' (no buy date in your file, so it cannot be ruled out)') +
        ', and there is no number for the reason: the company was split up, a split, a bonus or a rights issue. The fall may be no loss. Both stop-losses, the trim, gain and loss are off for this lot, also with a newer file. Compare the quantity and average cost in your broker app. Once they are right for the new price, write cost_basis_checked=yes in that row of your holdings file and set the date of the file: then the rules are on again. A CONFIRMED red flag still applies.' };
    return { code: 'PRICE_JUMP_CHECK', rule: 'DATA', severity: 'WATCH', dates: j.dates,
      text: 'Check by hand: price may include a split or bonus. The price jumped' + (j.dates.length ? ' on ' + j.dates.join(', ') : '') + (isDate(holding.buy_date) ? ' after your buy date' : ' (no buy date in your file, so it cannot be ruled out)') +
        ' and NSE\'s list gives no event that explains it. Until it is checked, both stop-losses, the trim, algo exits, gain and loss are off for this lot. Compare the quantity and average cost in your broker app. Once checked, write cost_basis_checked=yes in that row of your holdings file: a jump more than 400 days old then no longer switches the rules off. The weekly rank exit and a CONFIRMED red flag still apply.' };
  }
  // G352 / G353: the notes that say cost and price of this lot are not comparable - the checks triage and the cards use
  // (AS-56, G310). A demerger before the buy date (rank_only) touches the rank, not this lot's cost: not one of them.
  function basisAlerts(holding, row) {
    return [demergerAlert(holding, row), cashEventAlert(holding, row), priceJumpAlert(holding, row)].filter(function (a) { return a && a.rank_only !== true; });
  }
  // Underwater triage (D14) as a review note: EXIT_HARVEST from step 2 or 3 is a question to look at, never a sale
  // by itself (step 1 = a CONFIRMED red flag, which is already the D22c SELL alert).
  function triageAlert(tri) {
    if (!tri || tri.decision !== 'EXIT_HARVEST' || tri.step === 1) return null;
    return { code: 'TRIAGE_REVIEW', rule: 'D14', severity: 'WATCH',
      text: 'Underwater triage (loss ' + (num(tri.pnl_pct) !== null ? tri.pnl_pct + '%' : 'large') + ') suggests reviewing an exit to harvest the loss: ' + (tri.reasons || []).filter(function (x) { return /^(BROKEN_TREND|FRESH_MONEY)/.test(x); }).join(', ') + '. A review, not a sell rule; see My money.' };
  }
  // The alerts of one lot, sorted into what counts: live = still applied, and of those sell / trim / watch.
  function splitAlerts(alerts) {
    alerts = (alerts || []).filter(function (a) { return a && typeof a === 'object'; });
    var codes = alerts.map(function (a) { return a.code; });
    // G140: CASH_EVENT_CHECK is always price-only (stop-loss and trim off; rank exit and algo exits on)
    var dem = alerts.filter(function (a) { return a.code === 'DEMERGER_CHECK' || a.code === 'CASH_EVENT_CHECK' || a.code === 'PRICE_JUMP_CHECK'; })
      .map(function (a) { return a.code === 'DEMERGER_CHECK' ? a : { price_only: true }; });
    // 07-2: an unexplained jump also switches the algo exits off (their stops and targets are prices); the rank exit stays on
    var jump = codes.indexOf('PRICE_JUMP_CHECK') >= 0;
    // G001 / G125: rank exit and algo exits off with any DEMERGER_CHECK; price rules off unless it is rank_only.
    // G134: a price_only alert (demerger ADJUSTED in the series, lot bought before it, cost basis not checked) keeps
    // the price rules off but the rank exit and algo exits on (the adjusted series ranks correctly).
    var demerger = dem.some(function (a) { return a.price_only !== true; });
    var priceBlocked = dem.some(function (a) { return a.rank_only !== true; });
    var live = alerts.filter(function (a) { return !((priceBlocked && PRICE_RULE_CODES[a.code]) || (demerger && LOOKBACK_RULE_CODES[a.code]) || (jump && ALGO_SELL_CODES[a.code])); });
    var sell = live.filter(function (a) { return a.severity === 'SELL' && (SELL_RULE_CODES[a.code] || (ALGO_SELL_CODES[a.code] && a.algo_position === true)); });
    var trim = live.filter(function (a) { return a.code === 'TRIM' && a.severity === 'TRIM'; });
    var watch = live.filter(function (a) { return (a.severity === 'WATCH' || a.severity === 'SELL' || a.severity === 'TRIM') && sell.indexOf(a) < 0 && trim.indexOf(a) < 0; });
    return { alerts: alerts, codes: codes, live: live, sell: sell, trim: trim, watch: watch };
  }
  // ctx: { holdingType, buy }. Batch 6A.4: no confidence label - the page shows the "Checks passed" pills instead.
  // D197 (BL-2): one more answer, BUY - only where it would be HOLD and ctx.buy.state is ROOM (roomInStock below, given only when
  // no lot of the stock says anything else: buyForLots). SELL, TRIM, WATCH and NOT_RATED always win.
  function holdingVerdict(alerts, ctx) {
    ctx = ctx || {};
    var p = splitAlerts(alerts), codes = p.codes, sell = p.sell, trim = p.trim, watch = p.watch;
    alerts = p.alerts;
    var hasData = codes.some(function (c) { return DATA_CODES[c]; });
    var verdict, basis;
    if ((ctx.holdingType || 'STOCK') !== 'STOCK') { verdict = 'NOT_RATED'; basis = []; }
    else if (sell.length) { verdict = 'SELL'; basis = sell; }
    else if (trim.length) { verdict = 'TRIM'; basis = trim; }
    else if (watch.length || hasData) {
      verdict = 'WATCH';
      basis = watch.concat(alerts.filter(function (a) { return DATA_CODES[a.code] && watch.indexOf(a) < 0; }));
    } else { verdict = ctx.buy && typeof ctx.buy === 'object' && ctx.buy.state === 'ROOM' ? 'BUY' : 'HOLD'; basis = []; }
    var rules = [];
    basis.forEach(function (a) { if (a.rule && rules.indexOf(String(a.rule)) < 0) rules.push(String(a.rule)); });
    rules.sort();
    return { verdict: verdict, rules: rules, basis: basis.map(function (a) { return a.code; }), codes: codes };
  }
  // D197, D198 (10): Buy is said per stock, not per lot. verdicts = the verdict of every lot of ONE stock, worked out without
  // ctx.buy; the room is passed on only when all of them are HOLD - one lot to sell, to trim or to watch is a "but" for the stock.
  // checked = per lot: could its fall from the highest price be checked (holdingFacts.trail_checked)? A sell rule of his own that could
  // not be checked is missing data, so a "but" too (D198 (10)): the room is known, but the stock says Keep with that reason.
  function buyForLots(verdicts, room, checked) {
    if (!room || !Array.isArray(verdicts) || !verdicts.length || !verdicts.every(function (v) { return v === 'HOLD'; })) return null;
    return room.state === 'ROOM' && (checked || []).some(function (x) { return x === false; }) ?
      Object.assign({}, room, { state: 'RULE_NOT_CHECKED', text: 'On today\'s Buy list, but how far it fell from its highest price is not known, so your own sell rule could not be checked.' }) : room;
  }
  // AS-50: the same alerts as the page shows them (Today's list, both alert cards), from the split above - never a second rule.
  // An alert that is switched off for this lot (D153 (3), D157 (6), G001) is WATCH "Not applied"; every SELL that counts stays
  // SELL. So the highest severity shown is always the verdict of holdingVerdict. Nothing is dropped, the input is not changed.
  function shownAlerts(alerts, ctx) {
    var p = splitAlerts(alerts), v = holdingVerdict(alerts, ctx);
    return p.alerts.map(function (a) {
      var off = p.live.indexOf(a) < 0;
      var sev = p.sell.indexOf(a) >= 0 ? 'SELL' : p.trim.indexOf(a) >= 0 ? 'TRIM'
        : p.watch.indexOf(a) >= 0 || off || (v.verdict === 'WATCH' && v.basis.indexOf(a.code) >= 0) ? 'WATCH' : a.severity;
      return !off && sev === a.severity ? a : Object.assign({}, a, { severity: sev, text: (off ? 'Not applied, check by hand (see the data note of this stock): ' : '') + a.text });
    });
  }
  // Audit 21 Dec 2026, 09-2 (D26): the page's own no-new-buys reasons (an old file, PAUSED, the market light, the engine's
  // reasons) applied to Today's list, as the engine does on a BLOCKED day: every BUY row becomes WATCH with the codes, so
  // it gets no size, no GTT numbers and no ticket, and the card says why. codes = noNewBuys(); staleWhy = the freshness
  // reasons in words. No codes -> the list exactly as the file has it. The file's own rows are never changed (copies).
  var NO_BUY_WORDS = { STALE_DATA: 'this list is old', PAUSED: 'the engine is paused', REGIME_RISK_OFF: 'the NIFTY 50 is below its 200-day average',
    REGIME_UNKNOWN: 'the NIFTY 50 market light is not known', RED_FLAG_CHECK_INCOMPLETE: 'the red-flag check is not complete' };
  function blockBuyRows(t, codes, staleWhy) {
    var why = (Array.isArray(codes) ? codes : []).map(String);
    if (!t || typeof t !== 'object' || !why.length) return t;
    var add = function (list) { return (Array.isArray(list) ? list : []).concat(why.filter(function (c) { return !Array.isArray(list) || list.indexOf(c) < 0; })); };
    var words = why.map(function (c) { return (NO_BUY_WORDS[c] || 'the engine says so (' + c + ')') + (c === 'STALE_DATA' && staleWhy ? ' (' + staleWhy + ')' : ''); }).join('; ');
    // an old list: the row's own 'Data: fresh' pill was true only when the list was built
    var checks = function (ch) {
      if (why.indexOf('STALE_DATA') < 0 || !ch || !Array.isArray(ch.pills)) return ch;
      var was = ch.pills.filter(function (x) { return x && x.id === 'DATA'; })[0];
      if (!was) return ch;
      return Object.assign({}, ch, { pills: ch.pills.map(function (x) { return x === was ? pill('DATA', 'FAIL', 'Data: old list') : x; }), passed: ch.passed - (was.state === 'PASS' ? 1 : 0) });
    };
    var moved = (t.buy || []).map(function (r) {
      return Object.assign({}, r, { checks: checks(r.checks), label: 'WATCH', blocked_by: add(r.blocked_by), position: null, reason: 'No new buys: ' + words + '. When the list was built it said: ' + String(r.reason || '') });
    });
    return Object.assign({}, t, { buy: [], watch: moved.concat((t.watch || []).map(function (r) { return Object.assign({}, r, { checks: checks(r.checks), blocked_by: add(r.blocked_by) }); })),
      buy_status: 'BLOCKED', buy_blocked_reasons: add(t.buy_blocked_reasons), buy_blocked_text: 'Because ' + words + '.' +
        (moved.length ? ' The ' + moved.length + ' BUY candidate(s) of this list are under WATCH: no size, no GTT numbers, no ticket.' : '') });
  }
  // Position-size hint for a rank-model BUY row (D21: equal weight, sell_rules.position_weight_pct each at cost).
  // stockModelAmount = the planner's stock-model bucket from YOUR profile (already under the planner cap); null
  // when no profile is loaded - then only the rule is shown. Nothing here leaves the tab.
  function positionSizeHint(rules, stockModelAmount) {
    var r = rules || {}, w = num(r.position_weight_pct), n = num(r.positions), amt = num(stockModelAmount);
    if (w === null || w <= 0) return { ok: false, reason: 'RULE_NOT_AVAILABLE' };
    var out = { ok: true, weight_pct: w, positions: n, amount: null };
    if (amt !== null && amt > 0) out.amount = round2(amt * w / 100);
    return out;
  }

  /* ---------- batch B3 L.3: minimal order tickets (in this tab only; the site never places an order) ----------
   * Limit price (judgement, engine/config/live_guard.json limit_price; a test keeps the two equal):
   *   BUY  max safe limit = min(prev_close x 1.025, live x 1.005); without a live price prev_close x 1.025 only.
   *   SELL / TRIM (AUD-A-04, audit A 12 Dec 2026): with a live price, limit = live x 0.995 (about 0.5% below the
   *   live price, so the exit fills; judgement, rounded down to paise). Without a live price NO limit is printed
   *   (a limit worked out from the previous close sits above the market after a gap-down, so a stop-loss or
   *   CONFIRMED red-flag exit would not fill): "not set - check the live price" plus the urgent-exit line.
   * Prices are rounded DOWN: BUY and SELL limits both rounded DOWN to paise (floor2: a BUY never above the safe ceiling,
   * a SELL never above live x factor, so the exit fills); then on the NSE tick when the list has it - a BUY limit on
   * the row's own DH-2b nse_tick (gttNumbers, floorTo), a SELL / TRIM limit from a live price on the stock's tick in
   * live_prices (G245, orderTicket, floorTo). Without this month's tick the limit stays in paise, with a note.
   * live = the morning run's live-price guard quote (latest.json todays_list.live_guard), only when that quote was
   * used (state PASS or FAIL) and taken today (IST); otherwise the ticket says the live price is not known.
   * Charges: brokerage, taxes and fees from costs_tax.json (tradeCost without slippage, without the engine's DP constant) plus the
   * DP charge from YOUR profile only (broker.dp_charge_inr, sell side); empty -> "DP charge not set", left out. */
  var LIMIT_CFG = { basis: 'judgement', prev_close_factor: 1.025, live_factor: 1.005, sell_live_factor: 0.995, down_move_pct: 5 };
  var SELL_NO_LIVE_TEXT = 'limit not set - check the live price. Urgent exit (stop-loss / CONFIRMED red flag): set the ' +
    'limit about 0.5% below the live price or use a market order';
  function floor2(x) { return Math.floor(x * 100 + 1e-7) / 100; }
  function safeLimit(side, prevClose, live, cfg) {
    var c = cfg || LIMIT_CFG, p = num(prevClose), l = num(live), buy = side === 'BUY';
    if (p === null || p <= 0) return { ok: false, reason: 'PREV_CLOSE_MISSING' };
    if (!buy) {                                  // AUD-A-04: an exit must fill, also after a gap-down
      var sf = num(c.sell_live_factor) || LIMIT_CFG.sell_live_factor;
      if (l === null || l <= 0) return { ok: true, price: null, uses_live: false, basis: c.basis || 'judgement', text: SELL_NO_LIVE_TEXT };
      var sp = floor2(l * sf);
      return { ok: true, price: sp, uses_live: true, basis: c.basis || 'judgement',
        text: 'sell limit ' + sp.toFixed(2) + ' = live ' + l.toFixed(2) + ' x ' + round4(sf).toString() +
          ' (about 0.5% below the live price, so the exit fills) - judgement' };
    }
    var pf = c.prev_close_factor, lf = c.live_factor;          // BUY only from here
    var a = p * pf, useLive = l !== null && l > 0, b = useLive ? l * lf : null;
    var price = floor2(useLive ? Math.min(a, b) : a);
    var f = function (x) { return round4(x).toString(); };
    var text = 'max safe limit ' + price.toFixed(2) + ' = ' + (useLive ? 'min(' +
      'prev close ' + p.toFixed(2) + ' x ' + f(pf) + ', live ' + l.toFixed(2) + ' x ' + f(lf) + ')' :
      'prev close ' + p.toFixed(2) + ' x ' + f(pf) + ' (live price not known: previous close only)') + ' - judgement';
    return { ok: true, price: price, uses_live: useLive, basis: c.basis || 'judgement', text: text };
  }
  // D261: the two prices between which a Buy may be placed, so that he can check it in his broker app when NSE gave no live price:
  // high = the last close x prev_close_factor on the NSE tick (gttNumbers day_limit), low = the last close less down_move_pct, the fall at
  // which the live-price guard takes a Buy away (engine/config/live_guard.json; a test keeps the two equal). null = not known.
  // Last audit 1 (LA02-7, LA11-1): the range stands the whole day, so it hangs on the last close alone. Before, the price of 09:20 pulled
  // its upper end down, on 1 Jan 2027 below the last close for 6 of 14 Buys. The order's own limit keeps the live price.
  function buyRange(gtt, prevClose, cfg) {
    var c = cfg || LIMIT_CFG, p = num(prevClose), d = num(c.down_move_pct), high = gtt && gtt.ok ? num(gtt.day_limit) : null;
    if (p === null || p <= 0 || d === null || high === null) return null;
    var low = floor2(p * (1 - d / 100));
    return low < high ? { low: low, high: high, down_pct: d } : null;
  }
  // SW-3 (G074 browser part; PLAN-V057, AUD-A-04, D115 (6)): the live price for YOUR SELL / TRIM ticket comes from
  // latest.json live_prices (the morning run's universe snapshot in market hours; holdings never leave the browser).
  // Used only when: status CHECKED or PARTIAL, a price row for the symbol with ltp > 0, its quote time readable and on
  // the same IST day as the ticket (the engine already kept only quotes at most max_quote_age_s old when it published),
  // and sell_limit.basis 'judgement' with a factor 0 < f <= 1. Anything else -> no live price, the reason in words, and
  // the ticket prints no limit (SELL_NO_LIVE_TEXT) - never a limit guessed from the previous close. G245 (D129 (3)): the
  // quote carries the stock's DH-2b tick table from live_prices (prices[symbol].nse_tick, this month only), and
  // orderTicket then has the sell limit rounded DOWN on the stock's own NSE tick; without it the limit stays in paise,
  // rounded down (safeLimit), with a note.
  function quoteDay(ts) {
    if (typeof ts !== 'string') return null;
    var s = ts.trim(), m = /^(\d{4}-\d{2}-\d{2})[ T]\d{2}:\d{2}(:\d{2})?/.exec(s);
    if (m && isDate(m[1])) return m[1];
    var M = { JAN: '01', FEB: '02', MAR: '03', APR: '04', MAY: '05', JUN: '06', JUL: '07', AUG: '08', SEP: '09', OCT: '10', NOV: '11', DEC: '12' };
    m = /^(\d{2})-([A-Za-z]{3})-(\d{4}) \d{2}:\d{2}(:\d{2})?$/.exec(s);
    if (m && M[m[2].toUpperCase()]) { var d = m[3] + '-' + M[m[2].toUpperCase()] + '-' + m[1]; return isDate(d) ? d : null; }
    return null;
  }
  function liveSellQuote(block, symbol, todayIst) {
    var no = function (code, why) { return { ok: false, live: null, reason: code, text: 'Live price not checked: ' + why + '.' }; };
    if (!block || typeof block !== 'object' || Array.isArray(block)) return no('LIVE_PRICES_NOT_PUBLISHED', 'this list has no live-price snapshot (live_prices)');
    if (block.status !== 'CHECKED' && block.status !== 'PARTIAL')
      return no('LIVE_PRICES_' + String(block.status || 'MISSING'), 'the live-price snapshot is ' + String(block.status || 'missing') + (block.reason ? ' (' + String(block.reason) + ')' : ''));
    var sl = block.sell_limit, f = sl && typeof sl === 'object' ? num(sl.sell_live_factor) : null;
    if (!sl || sl.basis !== 'judgement' || f === null || !(f > 0) || f > 1) return no('SELL_LIMIT_RULE_MISSING', 'the sell-limit rule (live_prices.sell_limit) is missing or invalid');
    var p = block.prices && typeof block.prices === 'object' ? block.prices[symbol] : null;
    if (!p || typeof p !== 'object' || !(num(p.ltp) > 0)) return no('NO_LIVE_PRICE', 'no live price for ' + symbol + ' in this list');
    var day = quoteDay(p.quote_ts);
    if (!day) return no('QUOTE_TIME_UNREADABLE', 'the quote time of ' + symbol + ' is not readable');
    if (!isDate(todayIst) || day !== todayIst) return no('QUOTE_NOT_TODAY', 'the live price of ' + symbol + ' is from ' + day + ', not today');
    // G245 (D129 (3)): the stock's own DH-2b NSE tick for this month, when the morning run published it
    var tt = rowTickTable(p.nse_tick, todayIst), tnote = tt ? null : rowTickNote(p.nse_tick, todayIst);
    return { ok: true, live: num(p.ltp), quote_ts: p.quote_ts, tool: p.tool || null, cfg: { basis: 'judgement', sell_live_factor: f },
      tick: tt ? tt.bands[0].tick : null, tick_table: tt, tick_note: tnote,
      reason: null, text: 'Live price ' + num(p.ltp).toFixed(2) + ' at ' + String(p.quote_ts) + ' IST (' + String(block.source || 'NSE') + '); it moves - check it in your broker app.' };
  }
  // 09-4: the BUY side of the same rule. The live-price guard's quote of one BUY row (todays_list.live_guard) is 'live' only
  // on the IST day it was taken; an older one, or one without a readable time -> null, and the limit comes from the
  // previous close. time_text says when it was taken.
  function buyQuote(t, symbol, todayIst) {
    var q = t && t.live_guard && t.live_guard.quotes ? t.live_guard.quotes[symbol] : null;
    if (!q || (q.state !== 'PASS' && q.state !== 'FAIL') || !isNumW(q.ltp) || !isDate(todayIst) || quoteDay(q.quote_ts) !== todayIst) return null;
    return Object.assign({}, q, { time_text: 'Live price ' + q.ltp.toFixed(2) + ' taken at ' + q.quote_ts + ' IST; it moves - check it in your broker app.' });
  }
  // Shares to sell so the weight comes back to trimTo (D22d, D125), whole shares rounded down.
  // cashInBase === true (G376): the weight counts the money left (portfolioTotals cash_counted). The money of the sale stays in
  // that base, so the base does not change: the engine's own formula (rules.py: 1 - to / weight), also for the only stock of the file.
  // Otherwise the base leaves cash out and shrinks by what is sold, so the target is one of what REMAINS (09-7; before, the
  // stock stayed above the target and TRIM came back for days). Alone in that base (100%): 0.
  function trimQuantity(quantity, weightPct, trimToPct, cashInBase) {
    var q = num(quantity), w = num(weightPct), t = num(trimToPct);
    if (q === null || q <= 0 || w === null || t === null || w <= t) return 0;
    if (cashInBase === true) return Math.floor(q * (w - t) / w + 1e-9);
    if (w >= 100) return 0;
    return Math.floor(q * (w - t) / (w * (1 - t / 100)) + 1e-9);
  }
  // audit 1 (P10-6): D139 (4), as the engine (order_size.py): a trim worth less than sell_rules.min_order_value_inr is not placed, or a
  // stock that stands just above the limit is trimmed by a few shares again and again. A list without the number (before 31 Dec 2026): no check.
  function trimTooSmall(quantity, close, rules) {
    var q = num(quantity), c = num(close), m = num((rules || {}).min_order_value_inr);
    return q !== null && q > 0 && c !== null && m !== null && q * c < m;
  }
  // DH-5: budget rows that give no BUY quantity at all (fail closed): an invalid free_cash, or a plan that failed (review M3)
  var NO_QTY_BUDGET = { FREE_CASH_INVALID: 1, PLAN_FAILED: 1, HELD_NOT_VALUED: 1 };
  // 09-9: the tax line of a SELL / TRIM from the lots the demat really gives up (oldest first, FIFO). lots = [{buy_date,
  // quantity}] in that order; null = the lots cannot be put in order -> not known (never the date of the row that fired).
  function lotsTax(lots, today, months) {
    var ls = Array.isArray(lots) ? lots.map(function (l) { return { l: l, t: taxTerm(l && l.buy_date, today, months) }; }) : [];
    if (!ls.length || ls.some(function (x) { return !x.t.term; })) return { term: null, text: 'tax term not known (a lot of this stock has no usable buy date, so the oldest-first order is not known)' };
    var same = ls.every(function (x) { return x.t.term === ls[0].t.term; });
    return { term: same ? ls[0].t.term : 'MIXED', text: ls.map(function (x) {
      return (ls.length > 1 ? round4(num(x.l.quantity)) + ' ' : '') + (x.t.term === 'LONG_TERM' ? 'long term (LTCG), lot of ' + x.l.buy_date : 'short term (STCG), lot of ' + x.l.buy_date + ', long term from ' + x.t.long_term_from);
    }).join('; ') + ' - your demat gives up the oldest shares first (FIFO)' };
  }
  function orderTicket(o) {
    o = o || {};
    var side = o.side, out = { side: side, symbol: o.symbol, ok: false, notes: [] };
    if (side !== 'BUY' && side !== 'SELL' && side !== 'TRIM') { out.reason = 'SIDE_INVALID'; return out; }
    // G074: a SELL / TRIM ticket given o.live_quote (liveSellQuote) takes its live price and the file's sell factor from it;
    // a refused quote means no live price (no limit printed) and its reason goes on the ticket.
    var lq = side !== 'BUY' && o.live_quote && typeof o.live_quote === 'object' ? o.live_quote : null;
    if (lq) { o = Object.assign({}, o, { live: lq.ok ? lq.live : null, limit_cfg: lq.ok ? lq.cfg : o.limit_cfg }); out.live_quote = lq; out.notes.push(lq.text); }
    var lim = safeLimit(side === 'BUY' ? 'BUY' : 'SELL', o.prev_close, o.live, o.limit_cfg);
    if (!lim.ok) { out.reason = lim.reason; return out; }
    // G245 (D129 (3)): a SELL / TRIM limit from a live price is rounded DOWN on the stock's NSE tick (it never rises
    // above live x factor, so the exit still fills); without this month's tick it stays in paise, with the note.
    if (lq && lq.ok && lim.price !== null) {
      if (num(lq.tick) > 0) {
        var tp = floorTo(lim.price, num(lq.tick));
        if (tp > 0 && tp !== lim.price) lim = Object.assign({}, lim, { price: tp, text: lim.text + '; ' + tp.toFixed(2) + ' on the NSE tick ' + num(lq.tick) });
        out.notes.push('Rounded down to the NSE tick ' + num(lq.tick) + ' (' + tickSourceLabel(lq.tick_table.source) + ', set from the close of ' + lq.tick_table.asof + ').');
      } else out.notes.push(lq.tick_note || "The stock's NSE tick is not in this list: the sell limit is in paise; your broker app may ask for the NSE tick.");
    }
    out.limit = lim;
    var qty = null, r0 = o.rules || {};
    if (side === 'BUY') {
      if (typeof o.live_text === 'string' && o.live_text) out.notes.push(o.live_text);      // 09-4: when the live price was taken
      // DH-2 (G150 + G151 / S15): the GTT numbers and the risk-sized quantity use the SAME stop, so the rupee risk
      // shown is the risk Jay really carries. o.chart_stop (S6, G149) is information only and never read here.
      var g = gttNumbers(o.prev_close, o.live, o.limit_cfg, r0.stop_loss_from_entry_pct, o.tick_table, o.tick_note);
      out.gtt = g;
      if (g.ok && g.tick_loaded && g.buy_limit !== lim.price)
        out.limit = Object.assign({}, lim, { price: g.buy_limit, text: lim.text + '; ' + g.buy_limit.toFixed(2) + ' on the NSE tick' });
      var sz = o.sizing || {};
      var rq = riskQuantity({ capital: sz.capital, risk_pct: sz.risk_pct, buy_limit: g.ok ? g.buy_limit : null, stop_price: g.ok ? g.stop_trigger : null,
        max_stock_pct: sz.max_stock_pct, d22d_cap_pct: sz.d22d_cap_pct !== undefined ? sz.d22d_cap_pct : r0.trim_above_weight_pct, free_cash: sz.free_cash,
        setup_grade: o.setup_grade, halve_b_on_tickets: o.halve_b_on_tickets });   // DH-4 (G167): grade step behind the published switch
      if (o.setup_grade) out.setup_grade = { grade: o.setup_grade, switch_on: o.halve_b_on_tickets === true };
      out.sizing = rq;
      qty = rq.quantity;
      // DH-5 (G205 / G180): o.budget = this ticket's row of buyTicketsBudget - the tickets together stay inside the
      // stock-model capital or Jay's free cash; the cut quantity and its reason replace the single-ticket size.
      var bu = o.budget && typeof o.budget === 'object' ? o.budget : null;
      if (bu && bu.quantity === null && NO_QTY_BUDGET[bu.reason]) {           // review M3: an invalid input / a failed plan -> no quantity
        out.sizing = { ok: false, quantity: null, missing: [bu.reason], text: bu.text };
        rq = out.sizing; qty = null;
      } else if (bu && bu.cut && qty !== null && num(bu.quantity) !== null && num(bu.quantity) < qty) {
        // AS-63: the rupees, the % and the text are those of the shares left; the uncut figures come out of the text
        var cq = Math.floor(num(bu.quantity)), cap = num(sz.capital), cv = round2(cq * g.buy_limit), cr = round2(cq * rq.risk_per_share);
        out.sizing = Object.assign({}, rq, { quantity: cq, quantity_before: qty, binding: bu.reason, ok: cq > 0, value_inr: cv, risk_inr: cr,
          pct_of_capital: round2(cv / cap * 100), risk_pct_of_capital: round2(cr / cap * 100),
          text: rq.text.replace('; ' + riskValueText(rq.risk_inr, rq.value_inr, cap), '') + '; ' + bu.text + ' So now ' + riskValueText(cr, cv, cap) + '.' });
        rq = out.sizing; qty = cq;
      }
      var sw = switchOnGate(o.switch_on);              // AR-W01 (D39): no BUY quantity until switch-on, fail closed
      if (!sw.met) {
        out.sizing = { ok: false, quantity: null, missing: ['SWITCH_ON_NOT_MET'], text: sw.text, switch_on_reason: sw.reason };
        qty = null;
        out.notes.push(sw.text);
      } else if (qty === null) out.notes.push(rq.missing.indexOf('CAPITAL') >= 0 ? 'No capital: load your profile (planner stock-model amount) to see a quantity.' : rq.text);
    } else qty = num(o.quantity) !== null ? Math.floor(num(o.quantity)) : null;
    out.quantity = qty;
    if (qty !== null && qty <= 0) out.notes.push(side !== 'BUY' ? 'Nothing to sell.' : out.sizing && BUDGET_REASON_TEXT[out.sizing.binding] ? (bu && bu.text) || 'No shares left in the budget.' :   // review M1
      'The amount buys less than one share at the limit.');
    var value = qty && lim.price !== null ? round2(qty * lim.price) : null;
    out.value_inr = value;
    // AUD-A-04: a sell without a limit still shows its charges, estimated at the previous close (said so)
    var costBase = value !== null ? value : qty && num(o.prev_close) ? round2(qty * num(o.prev_close)) : null;
    var r = o.rules || {}, pe = num(r.stop_loss_from_entry_pct), ph = num(r.stop_loss_from_high_pct);
    if (side === 'BUY') {
      out.gtt_stop = pe === null || !out.gtt.ok ? { price: null, text: 'Stop-loss rule not in the data.' } :
        { price: out.gtt.stop_trigger, text: 'After the fill: GTT sell trigger ' + out.gtt.stop_trigger.toFixed(2) + ' (' + pe + '% below the buy limit ' + out.gtt.buy_limit.toFixed(2) +
          '; if you fill lower, set it ' + pe + '% below your fill price)' + (ph !== null ? '; later ' + ph + '% below the highest close since entry - a GTT does not trail, move it up yourself' : '') + ' (D22b).' };
    } else out.gtt_stop = { price: null, text: 'No GTT: this ticket is the sale.' };
    // AS-60: o.dp_charges = how many DP charges this ticket carries (one per demat account; 0 = the SELL ticket of that demat has it); not given = 1
    var dpN = num(o.dp_charges) !== null ? num(o.dp_charges) : 1;
    var dp = num(o.dp_charge_inr), sideCost = side === 'BUY' ? 'buy' : 'sell';
    if (costBase) {
      var tcost = tradeCost(sideCost, costBase, o.tc, { includeSlippage: false });
      if (!tcost.ok) out.cost = { ok: false, text: 'Charges not available (' + (tcost.missing || [tcost.reason]).join(', ') + ').' };
      else {
        var fees = round2(tcost.total_inr - (tcost.parts_inr.dp_charge || 0));
        var dpPart = sideCost === 'sell' ? (dp !== null && dp >= 0 ? round2(dp * dpN) : null) : 0;
        out.cost = { ok: true, fees_inr: fees, dp_charge_inr: dpPart, total_inr: round2(fees + (dpPart || 0)),
          dp_text: sideCost === 'buy' ? 'no DP charge on a buy' : dpPart === null ? 'DP charge not set (add broker.dp_charge_inr to your profile); left out' : dpN === 0 ? 'no DP charge here: the SELL ticket of the same demat already has it' :
            'DP charge ' + dpPart.toFixed(2) + ' from your profile' + (dpN > 1 ? ' (' + dpN + ' demat accounts x ' + dp.toFixed(2) + ')' : ''),
          text: 'Charges about Rs ' + round2(fees + (dpPart || 0)).toFixed(2) + ' (brokerage, taxes and fees ' + fees.toFixed(2) + (sideCost === 'buy' ? '' : dpPart === null ? '; DP charge not set' : '; DP ' + dpPart.toFixed(2)) + ')' +
            (value === null ? ' at the previous close (estimate: no limit set)' : '') };
      }
    } else out.cost = { ok: false, text: 'Charges need a quantity.' };
    if (side !== 'BUY' && o.lots !== undefined) out.tax = lotsTax(o.lots, o.today, o.long_term_months);
    else if (side !== 'BUY') {
      var tt = taxTerm(o.buy_date, o.today, o.long_term_months);
      out.tax = tt.term ? { term: tt.term, days_to_long_term: tt.days_to_long_term, long_term_from: tt.long_term_from,
        text: tt.term === 'LONG_TERM' ? 'long term (LTCG)' : 'short term (STCG); long term from ' + tt.long_term_from + ' (' + tt.days_to_long_term + ' days)' } :
        { term: null, text: 'tax term not known (' + tt.reason + ')' };
    }
    out.ok = qty !== null && qty > 0;
    out.text = ticketText(out);
    return out;
  }
  /* ---------- DH-2 order helpers (G146, G149 info line, G150, G151 / S15) - display only; never an order (AD8) ----------
   * Shared vectors: test_vectors.json monthly_closes, gtt_numbers, risk_sizing, chart_stop (JS) and algo_sizing
   * AS10-AS11 (the S15 arithmetic, also run by engine/algo/sizing.py). */
  // NSE's own quote page for a symbol (spec format, plan/Future_development.md 13.2 G146). Jay opens it himself;
  // the site never fetches it (rule 3 unchanged).
  // AR-W22 (Check 2; D119 (9)): no link for the invented SAMPLE symbols (SMPL_*) - NSE has no such page.
  // SW-3d (G082 part 2, D129 (6)): latest.json carries no price_history since SW-3d; the daily run writes it to
  // data/price_history.json in the same run. The two files are paired by data_asof AND generated_at_ist (and the
  // synthetic mark): a missing file, a file of another run or a malformed one gives NO history, with the reason -
  // never an older history beside a newer list. An older latest.json that still carries its own copy uses that copy.
  var PRICE_HISTORY_SCHEMA = 'price-history-1.0';
  function priceHistoryPair(latest, phDoc, loadErr) {
    var no = function (code, text) { return { ok: false, h: null, source: null, reason: code, text: text }; };
    var shapeOk = function (h) {
      if (!h || typeof h !== 'object' || !Array.isArray(h.dates) || !h.closes || typeof h.closes !== 'object' || Array.isArray(h.closes)) return false;
      for (var i = 1; i < h.dates.length; i++) if (!(h.dates[i] > h.dates[i - 1])) return false;
      for (var k in h.closes) if (Object.prototype.hasOwnProperty.call(h.closes, k) && (!Array.isArray(h.closes[k]) || h.closes[k].length !== h.dates.length)) return false;
      return true;
    };
    if (!latest || typeof latest !== 'object') return no('LATEST_NOT_LOADED', 'Price history not available: latest.json is not loaded.');
    if (latest.price_history !== undefined && latest.price_history !== null) {
      return shapeOk(latest.price_history) ? { ok: true, h: latest.price_history, source: 'latest.json', reason: null, text: 'Price history from latest.json (an older file that carries its own copy).' }
        : no('PRICE_HISTORY_INVALID', 'Price history not available: the copy in latest.json is malformed.');
    }
    if (loadErr) return no('PRICE_HISTORY_FILE_NOT_LOADED', 'Price history not available: data/price_history.json was not loaded (' + String(loadErr).slice(0, 80) + ').');
    if (!phDoc || typeof phDoc !== 'object' || Array.isArray(phDoc) || phDoc.schema !== PRICE_HISTORY_SCHEMA)
      return no('PRICE_HISTORY_FILE_INVALID', 'Price history not available: data/price_history.json is not a ' + PRICE_HISTORY_SCHEMA + ' file.');
    if (phDoc.data_asof !== latest.data_asof || phDoc.generated_at_ist !== latest.generated_at_ist || !!phDoc.synthetic !== !!latest.synthetic)
      return no('PRICE_HISTORY_OTHER_RUN', 'Price history not available: data/price_history.json is from another run (data date ' + String(phDoc.data_asof) +
        ', written ' + String(phDoc.generated_at_ist) + '; this list: ' + String(latest.data_asof) + ', written ' + String(latest.generated_at_ist) + '). Reload the page in a minute.');
    if (phDoc.price_history === null || phDoc.price_history === undefined) return no('PRICE_HISTORY_NOT_BUILT', 'Price history not available: this run built none.');
    if (!shapeOk(phDoc.price_history)) return no('PRICE_HISTORY_INVALID', 'Price history not available: data/price_history.json is malformed.');
    return { ok: true, h: phDoc.price_history, source: 'price_history.json', reason: null, text: 'Price history from data/price_history.json (same run as this list, ' + String(latest.data_asof) + ').' };
  }
  // Batch 6 (G400, P3-3): the second part of the list, data/latest_part2.json, holds the highest closes (peak_staircase) for the 20%
  // stop. Paired as the price history: a missing file or one of another run gives none, with the reason, never an older one. A list
  // that carries the block itself (the SAMPLE file) uses its own; null = that run built none.
  var PART2_SCHEMA = 'latest-part2-1.0';
  function part2Pair(latest, doc, loadErr) {
    var no = function (code, text) { return { ok: false, peaks: null, reason: code, text: 'Highest prices not available: ' + text }; };
    if (!latest || typeof latest !== 'object') return no('LATEST_NOT_LOADED', 'latest.json is not loaded.');
    if (latest.peak_staircase) return { ok: true, peaks: latest.peak_staircase, reason: null, text: 'Highest prices from the list itself.' };
    if (latest.peak_staircase === null) return no('PART2_NOT_BUILT', 'this run built none.');
    if (loadErr) return no('PART2_FILE_NOT_LOADED', 'data/latest_part2.json was not loaded (' + String(loadErr).slice(0, 80) + ').');
    if (!doc || typeof doc !== 'object' || Array.isArray(doc) || doc.schema !== PART2_SCHEMA) return no('PART2_FILE_INVALID', 'data/latest_part2.json is not a ' + PART2_SCHEMA + ' file.');
    if (doc.data_asof !== latest.data_asof || doc.generated_at_ist !== latest.generated_at_ist || !!doc.synthetic !== !!latest.synthetic)
      return no('PART2_OTHER_RUN', 'data/latest_part2.json is from another run (written ' + String(doc.generated_at_ist) + '; this list: ' + String(latest.generated_at_ist) + '). Reload the page in a minute.');
    if (!doc.peak_staircase) return no('PART2_NOT_BUILT', 'this run built none.');
    return { ok: true, peaks: doc.peak_staircase, reason: null, text: 'Highest prices from data/latest_part2.json (same run as this list, ' + String(latest.data_asof) + ').' };
  }
  function nseQuoteUrl(symbol) {
    if (typeof symbol !== 'string' || !symbol || symbol.indexOf('SMPL_') === 0) return null;
    return 'https://www.nseindia.com/get-quotes/equity?symbol=' + encodeURIComponent(symbol);
  }
  // Monthly view (G146): the close of the last trading day of each month in the published daily series. Missing closes
  // are skipped. The last month is marked partial when the series ends before that month's last weekday (a holiday
  // on that weekday errs on the safe side: marked partial). ma10 = mean of the last 10 complete month-end closes.
  function lastWeekday(month) {
    var y = +month.slice(0, 4), m = +month.slice(5, 7), d = daysInMonth(y, m), s = fmtDate(y, m, d);
    while (isWeekend(s)) s = addDays(s, -1);
    return s;
  }
  function monthlyCloses(dates, closes) {
    var bad = { ok: false, reason: 'INVALID_SERIES', months: [], complete: 0, ma10: null };
    if (!Array.isArray(dates) || !Array.isArray(closes) || dates.length !== closes.length) return bad;
    var by = {}, order = [];
    for (var i = 0; i < dates.length; i++) {
      if (!isDate(dates[i])) return bad;
      var c = num(closes[i]);
      if (c === null) continue;
      var k = dates[i].slice(0, 7);
      if (!by[k]) order.push(k);
      by[k] = { month: k, date: dates[i], close: closes[i], partial: false };
    }
    order.sort();
    var months = order.map(function (k) { return by[k]; });
    if (months.length) {
      var last = months[months.length - 1];
      last.partial = dates[dates.length - 1].slice(0, 7) === last.month && last.date < lastWeekday(last.month);
    }
    var full = months.filter(function (x) { return !x.partial; }), ma10 = null;
    if (full.length >= 10) {
      var w = full.slice(-10), sum = w.reduce(function (a, x) { return a + num(x.close); }, 0);
      ma10 = { value: round2(sum / 10), from: w[0].month, to: w[9].month };
    }
    return { ok: true, months: months, complete: full.length, ma10: ma10 };
  }
  // NSE tick table: only from latest.json tax_constants.values.nse_tick_size (a dated, sourced entry the engine copies
  // from engine/config/costs_tax.json) with a value {bands: [{up_to, tick}]}, a source and a date; never assumed.
  function validTickTable(t) {
    if (!t || typeof t.source !== 'string' || !t.source || !isDate(t.asof) || !Array.isArray(t.bands) || !t.bands.length) return false;
    for (var i = 0; i < t.bands.length; i++) {
      var b = t.bands[i], last = i === t.bands.length - 1;
      if (!b || !(num(b.tick) > 0)) return false;
      if (last ? b.up_to !== null : !(num(b.up_to) > 0) || (i && !(num(b.up_to) > num(t.bands[i - 1].up_to)))) return false;
    }
    return true;
  }
  // A band covers prices below up_to; upper_inclusive true also takes a price exactly at up_to (NSE/CMTR/67133 puts
  // 1,000 / 5,000 / 10,000 / 20,000 in the lower band, 250 in the upper one). DH-2b fix round 2.
  function tickFor(price, t) {
    for (var i = 0; i < t.bands.length; i++) {
      var b = t.bands[i];
      if (b.up_to === null || price < b.up_to || (b.upper_inclusive === true && price === b.up_to)) return num(b.tick);
    }
    return null;
  }
  // A short label for a tick source: 'NSE/CMTR/67133' from NSE's circular URL (.../CMTR67133.pdf), else the URL's
  // file name, else the text itself (at most 60 characters) - never the long URL in a phone cell.
  function tickSourceLabel(src) {
    if (typeof src !== 'string' || !src) return '';
    var m = /\/([A-Za-z]+)(\d+)\.pdf(?:[?#].*)?$/.exec(src);
    if (m) return 'NSE/' + m[1].toUpperCase() + '/' + m[2];
    if (/^https?:\/\//.test(src)) { var f = src.replace(/[?#].*$/, '').split('/').filter(Boolean).pop(); return f || src.slice(0, 60); }
    return src.length > 60 ? src.slice(0, 57) + '...' : src;
  }
  // DH-2b (lead ruling, fix round 2): the BUY helpers round on the STOCK'S OWN NSE tick for the order month - the
  // engine's todays_list.buy[].nse_tick (set from the previous month's last-session close, upper ends inclusive) - as
  // a one-band table, so the buy limit AND the stop trigger use that tick even after the price crossed a band since
  // the month end. Missing or invalid -> null (paise, 'tick size not loaded'). Never a tick from today's price.
  // I2 (Q1 audit): the row's tick is valid only for nt.for_month (the month of the order day). The page passes the IST
  // day it is used on; another month, a missing for_month or a missing/invalid day -> null (paise), never a tick NSE
  // no longer applies shown as "the NSE tick". rowTickNote gives the reason text for the other-month case.
  function rowTickMonthOk(nt, todayIst) {
    return typeof nt.for_month === 'string' && /^\d{4}-\d{2}$/.test(nt.for_month) && isDate(todayIst) && nt.for_month === todayIst.slice(0, 7);
  }
  function rowTickTable(nt, todayIst) {
    if (!nt || typeof nt !== 'object' || Array.isArray(nt) || !(num(nt.tick) > 0) || !isDate(nt.basis_date) ||
        typeof nt.source !== 'string' || !nt.source) return null;
    if (!rowTickMonthOk(nt, todayIst)) return null;
    var t = { bands: [{ up_to: null, tick: num(nt.tick) }], source: tickSourceLabel(nt.source), asof: nt.basis_date,
      for_month: nt.for_month };
    return validTickTable(t) ? t : null;
  }
  function rowTickNote(nt, todayIst) {
    if (!nt || typeof nt !== 'object' || Array.isArray(nt) || !(num(nt.tick) > 0) || !isDate(todayIst)) return null;
    if (typeof nt.for_month !== 'string' || !nt.for_month || rowTickMonthOk(nt, todayIst)) return null;
    return 'The NSE tick for ' + todayIst.slice(0, 7) + ' is not in this list - it carries ' + nt.for_month + ': rounded to paise; your broker app may ask for the NSE tick.';
  }
  function floorTo(x, t) { return round2(Math.floor(x / t + 1e-7) * t); }
  function ceilTo(x, t) { return round2(Math.ceil(x / t - 1e-7) * t); }
  // G150 (S7): exact GTT numbers for a BUY row. Buy limit = the B3-7 max safe limit, rounded DOWN to the tick (never
  // above the safe ceiling); stop trigger = buy limit x (1 - stop%) (D22b), rounded UP to the tick (never more than
  // stop% below the buy limit). Without a sourced tick table: paise, and the note says so.
  function gttNumbers(prevClose, live, limitCfg, stopPct, tickTable, tickNote) {
    var lim = safeLimit('BUY', prevClose, live, limitCfg);
    if (!lim.ok) return { ok: false, reason: lim.reason };
    var sp = num(stopPct);
    if (sp === null || !(sp > 0) || sp >= 100) return { ok: false, reason: 'STOP_RULE_MISSING', buy_limit: lim.price };
    var tt = validTickTable(tickTable) ? tickTable : null;
    var tick = tt ? tickFor(lim.price, tt) : null, buy = tt ? floorTo(lim.price, tick) : lim.price;
    var dayRaw = safeLimit('BUY', prevClose, null, limitCfg).price, day = tt ? floorTo(dayRaw, tickFor(dayRaw, tt)) : dayRaw;      // the same limit from the last close alone (buyRange)
    var raw = buy * (1 - sp / 100), stick = tt ? tickFor(raw, tt) : null, stop = ceilTo(raw, stick || 0.01);
    var notes = [];
    if (!lim.uses_live) notes.push('From the previous close (no live price in the list): check the live price first.');
    notes.push(tt ? 'Rounded to the NSE tick ' + tick + ' (' + tickSourceLabel(tt.source) + ', ' + (tt.bands.length === 1 ? 'set from the close of ' : '') + tt.asof + ').' :
      (typeof tickNote === 'string' && tickNote ? tickNote + ' (tick size not loaded)' :
        "The stock's NSE tick is not known (tick size not loaded): rounded to paise; your broker app may ask for the NSE tick."));
    return { ok: true, buy_limit: buy, day_limit: day, stop_trigger: stop, uses_live: lim.uses_live, basis: lim.basis, tick: tick, stop_tick: stick, tick_loaded: !!tt,
      stop_pct: sp, note: notes.join(' '),
      text: 'GTT numbers: buy limit ' + buy.toFixed(2) + ', stop trigger ' + stop.toFixed(2) + ' (' + sp + '% below the buy limit, D22b; a GTT does not trail, move it up yourself). ' + notes.join(' ') };
  }
  // G151 (S15 replaces S8's method): shares = floor(capital x risk% / 100 / (buy limit - stop price)), with the stop the
  // SAME ticket's GTT uses; capped by capital x min(Jay's max_stock_pct, the D22d trim level) / 100 / buy limit and by
  // free cash. Built on algoQuantity (engine/algo/sizing.py twin). Invalid or missing input -> no quantity (never a guess).
  var MAX_STOCK_PCT_INVALID_TEXT = 'No quantity: your max stock % (caps.max_stock_pct) is 0 or invalid - no quantity.';
  // The per-stock cap as the profile writes it (caps.max_stock_pct), passed through unchanged so riskQuantity can tell
  // 'not set' (null / absent -> null here) from 'set but invalid' (0, negative, text -> no quantity). AR-W21.
  function profileMaxStockPct(profile) {
    var c = profile && typeof profile === 'object' ? profile.caps : null;
    if (!c || typeof c !== 'object' || Array.isArray(c) || c.max_stock_pct === undefined) return null;
    return c.max_stock_pct;
  }
  // AR-W01 ticket part (Check 2; D39, D115 (5)): a BUY quantity only while latest.json switch_on is MET - status MET
  // AND tests 1, 2, 3 each MET (the validator's own rule). NOT_MET, TOO_EARLY, missing or malformed = not MET (fail
  // closed): no quantity, only this text. The Planner's 25% text is SW-3, not here.
  var SWITCH_ON_OFF_TEXT = 'model only, 0% real money until switch-on (D39)';
  function switchOnGate(block) {
    var off = function (why) { return { met: false, text: SWITCH_ON_OFF_TEXT, reason: why }; };
    if (!block || typeof block !== 'object' || Array.isArray(block)) return off('switch_on block missing or not an object');
    if (block.status !== 'MET') return off('switch_on status ' + String(block.status === undefined ? 'missing' : block.status));
    var ts = Array.isArray(block.tests) ? block.tests : null;
    if (!ts || ts.length !== 3) return off('switch_on tests 1-3 not all present');
    for (var i = 0; i < 3; i++) {
      var t = ts[i];
      if (!t || typeof t !== 'object' || t.id !== i + 1) return off('switch_on tests 1-3 not all present');
      if (t.status !== 'MET') return off('switch_on test ' + (i + 1) + ' ' + String(t.status));
    }
    return { met: true, text: null, reason: null };
  }
  function riskValueText(risk, value, capital) { return 'risk Rs ' + risk.toFixed(2) + ' (' + round2(risk / capital * 100) + '% of capital), value ' + round2(value / capital * 100) + '% of capital'; }
  function riskQuantity(o) {
    o = o || {};
    var c = num(o.capital), r = num(o.risk_pct), b = num(o.buy_limit), s = num(o.stop_price), d = num(o.d22d_cap_pct), m = num(o.max_stock_pct), fc = num(o.free_cash);
    var missing = [];
    if (c === null || !(c > 0)) missing.push('CAPITAL');
    if (r === null || !(r > 0)) missing.push('RISK_PCT');
    if (b === null || !(b > 0)) missing.push('BUY_LIMIT');
    if (s === null || !(s > 0)) missing.push('STOP_PRICE');
    else if (b !== null && s >= b) missing.push('STOP_NOT_BELOW_LIMIT');
    if (d === null || !(d > 0)) missing.push('D22D_CAP_RULE');
    if (missing.length) return { ok: false, quantity: null, missing: missing, text: 'No quantity: missing ' + missing.join(', ').toLowerCase().replace(/_/g, ' ') + '.' };
    // AR-W21 (Check 2; D119 (4)): a PRESENT per-stock cap that is 0, negative or not a number gives no quantity with
    // the reason (Jay may mean 'no single stocks'); null or absent = not set -> the D22d cap alone, as before.
    var capSet = o.max_stock_pct !== undefined && o.max_stock_pct !== null;
    if (capSet && (m === null || !(m > 0))) return { ok: false, quantity: null, missing: ['MAX_STOCK_PCT_INVALID'], text: MAX_STOCK_PCT_INVALID_TEXT };
    var mine = capSet ? m : null, capPct = mine !== null ? Math.min(mine, d) : d;
    var rps = Math.round((b - s) * 1e10) / 1e10, aq = algoQuantity(c, r, rps, capPct, b);
    var byCash = fc !== null && fc >= 0 ? Math.floor(fc / b + 1e-9) : null;
    var q = aq.quantity, binding = aq.capped ? (mine !== null && mine < d ? 'MAX_STOCK_PCT' : 'D22D_10PCT') : 'RISK';
    if (byCash !== null && byCash < q) { q = byCash; binding = 'FREE_CASH'; }
    // DH-4 (G167, D85 choice 1): the setup-grade step, ONCE, after every cap - only while latest.json
    // todays_list.setup_grade_config.halve_b_on_tickets is true (OFF: the grade is information, the quantity unchanged)
    var gs = gradeStep(q, o.setup_grade, o.halve_b_on_tickets);
    if (gs.effect === 'WATCH_NO_QUANTITY') return { ok: false, quantity: null, missing: ['SETUP_GRADE_WATCH'], grade: o.setup_grade, grade_effect: gs.effect,
      quantity_before_grade: q, text: 'WATCH, no quantity: setup grade WATCH (two or more checks weak or missing) and the halving switch is ON (D85).' };
    var q0 = q;
    q = gs.quantity;
    var riskInr = round2(q * rps), value = round2(q * b);
    var bindText = { RISK: 'the risk limit', MAX_STOCK_PCT: 'your per-stock cap ' + mine + '%', D22D_10PCT: 'the D22d ' + d + '% trim level', FREE_CASH: 'your free cash' }[binding];
    var out = { ok: q > 0, quantity: q, by_risk: aq.by_risk, by_cap: aq.by_weight, by_cash: byCash, cap_pct: capPct, binding: binding,
      risk_per_share: round2(rps), risk_inr: riskInr, value_inr: value, pct_of_capital: round2(value / c * 100), risk_pct_of_capital: round2(riskInr / c * 100),
      text: 'size by risk: ' + q0 + ' shares = floor(' + c + ' x ' + r + '% / (' + b.toFixed(2) + ' - ' + s.toFixed(2) + ')), capped by ' + bindText +
        (gs.effect === 'HALVED' ? '; halved once for setup grade B -> ' + q + ' shares (D85)' : '') +
        '; ' + riskValueText(riskInr, value, c) +
        (gs.effect === 'INFO_ONLY' ? '; setup grade ' + o.setup_grade + ' shown as information (halving switch OFF)' : '') };
    if (o.setup_grade !== undefined && o.setup_grade !== null) { out.grade = o.setup_grade; out.grade_effect = gs.effect; if (gs.effect === 'HALVED') out.quantity_before_grade = q0; }
    return out;
  }
  // DH-4 (G167): the one grade step (mirror: engine/decision/setup_grade.ticket_quantity). Switch OFF -> unchanged
  // (INFO_ONLY when a grade is given); ON: B -> floor(q / 2) once, WATCH -> no quantity, A+ / INCOMPLETE / unknown ->
  // unchanged (an outage never changes a quantity by itself, D85 choice 2).
  var GRADES = { 'A+': 1, B: 1, WATCH: 1, INCOMPLETE: 1 };
  function gradeStep(q, grade, halveOn) {
    if (halveOn !== true) return { quantity: q, effect: GRADES[grade] ? 'INFO_ONLY' : 'NONE' };
    if (grade === 'B') return { quantity: Math.floor(q / 2), effect: 'HALVED' };
    if (grade === 'WATCH') return { quantity: null, effect: 'WATCH_NO_QUANTITY' };
    return { quantity: q, effect: 'NONE' };
  }
  // DH-4 (G167, D85 choice 1): the scorecard split A+ / B / WATCH (closed trades, win rate, average net return, profit
  // factor - after all costs) from the history replay (performance_evidence.json setup_grade_split) or the model paper
  // ledger (pipeline_status.sources.paper_ledger.grade_split). 'too few trades' below 30 per grade; the halving line
  // only at 60+ closed trades in A+ and B - shown, never adopted here. -> {ok, rows, halving_line, basis} | {ok:false, text}
  function gradeSplitView(block) {
    if (!block || typeof block !== 'object' || Array.isArray(block)) return { ok: false, text: 'Setup-grade split: not in this file.' };
    if (block.status && block.status !== 'ok') return { ok: false, text: 'Setup-grade split: ' + String(block.status) + (block.reason || block.error ? ' (' + String(block.reason || block.error) + ')' : '') + '.' };
    var g = block.grades || block.split;
    if (!g || typeof g !== 'object') return { ok: false, text: 'Setup-grade split: no grades in this file.' };
    var lo = isNumW(block.min_trades_per_grade) ? block.min_trades_per_grade : 30, hi = isNumW(block.adopt_min_closed_trades_per_grade) ? block.adopt_min_closed_trades_per_grade : 60;
    var rows = ['A+', 'B', 'WATCH', 'INCOMPLETE', 'UNGRADED'].filter(function (k) { return g[k] && typeof g[k] === 'object'; }).map(function (k) {
      var x = g[k], n = isNumW(x.trades) ? x.trades : 0;
      return { grade: k, trades: n, win_rate: isNumW(x.win_rate) ? x.win_rate : null, avg_net_return_pct: isNumW(x.avg_net_return_pct) ? x.avg_net_return_pct : null,
        profit_factor: isNumW(x.profit_factor) ? x.profit_factor : null, bar: n < lo ? 'too few trades' : n < hi || (k !== 'A+' && k !== 'B') ? 'information only' : 'enough trades to propose' };
    });
    var n = function (k) { var x = g[k]; return x && isNumW(x.trades) ? x.trades : 0; };
    var ready = n('A+') >= hi && n('B') >= hi;
    return { ok: true, rows: rows, basis: String(block.basis || block.label || ''), proposal_ready: ready,
      halving_line: ready ? 'A+ and B each have ' + hi + '+ closed trades: halving B quantities on tickets can be proposed to Jay. Not adopted - the switch stays OFF until he says yes (D85).' :
        'Halving B quantities on tickets is proposed only at ' + hi + '+ closed trades per grade (A+ and B) and Jay\'s yes (D85); not yet.' };
  }
  // DH-4 (G167): the setup-grade chip of a BUY row from todays_list.buy[].setup_grade (display only). -> null or
  // {grade, cls, label, text, term}; the weak / missing checks are named.
  var GRADE_CHECK_WORD = { trend: 'trend', sector: 'sector', stretch: 'stretch', results: 'results date', volatility: 'volatility' };
  function setupGradeView(g) {
    if (!g || typeof g !== 'object' || !GRADES[g.grade]) return null;
    var nm = function (ks) { return (Array.isArray(ks) ? ks : []).map(function (k) { return GRADE_CHECK_WORD[k] || String(k); }).join(', '); };
    var label = g.grade === 'INCOMPLETE' ? 'INCOMPLETE - ' + (g.fault ? 'not graded today' : nm(g.incomplete) + ' data missing') :
      g.grade === 'A+' ? 'A+' : g.grade + ' (' + [(g.weak || []).length ? 'weak: ' + nm(g.weak) : '', (g.missing || []).length ? 'missing: ' + nm(g.missing) : ''].filter(Boolean).join('; ') + ')';
    return { grade: g.grade, cls: { 'A+': 'grade-aplus', B: 'grade-b', WATCH: 'grade-watch', INCOMPLETE: 'grade-incomplete' }[g.grade],
      label: label, term: g.grade === 'INCOMPLETE' ? 'grade_incomplete' : 'setup_grade',
      text: (typeof g.text === 'string' ? g.text : label) + (g.fault && g.reason ? ' (' + g.reason + ')' : '') + '. Information only: the grade never changes the list.' };
  }
  // G149 (S6) information line: chart stop = lowest low of the last 10 sessions - 1 x ATR(14), never closer than 1 x ATR
  // below the entry (engine/backtest.py swing_atr_stop). INFORMATION ONLY: the ticket, its GTT and its quantity never
  // use it; the rule stop stays D22b until Jay moves the GTT to it.
  function chartStopInfo(lows, atr, entry, rules) {
    var r = rules || {}, rule = 'the rule stop stays ' + (r.stop_loss_from_entry_pct === undefined ? '?' : r.stop_loss_from_entry_pct) + '% / ' +
      (r.stop_loss_from_high_pct === undefined ? '?' : r.stop_loss_from_high_pct) + '% (D22b)';
    var a = num(atr), e = num(entry), lw = Array.isArray(lows) ? lows.map(num) : null, missing = [];
    if (!lw || lw.length < 10 || lw.slice(-10).some(function (x) { return x === null; })) missing.push('DAILY_LOWS');
    if (a === null || !(a > 0)) missing.push('ATR14');
    if (e === null || !(e > 0)) missing.push('ENTRY');
    if (missing.length) return { ok: false, info_only: true, stop: null, missing: missing,
      text: 'Chart stop (10-day low - 1 x ATR(14), S6): not available - latest.json does not publish ' + missing.map(function (k) { return { DAILY_LOWS: 'daily lows', ATR14: 'ATR(14)', ENTRY: 'an entry price' }[k]; }).join(' or ') + ' for this row; ' + rule + '. Information only.' };
    var low10 = Math.min.apply(null, lw.slice(-10)), byLow = low10 - a, byEntry = e - a, stop = round2(Math.min(byLow, byEntry)), bound = byEntry < byLow;
    return { ok: true, info_only: true, stop: stop, low10: low10, atr: a, entry_bound: bound,
      text: 'Chart stop Rs ' + stop.toFixed(2) + ' = ' + (bound ? 'entry Rs ' + e.toFixed(2) + ' - ATR Rs ' + a.toFixed(2) + ' (the 10-day low Rs ' + low10.toFixed(2) + ' is closer than 1 ATR)' :
        '10-day low Rs ' + low10.toFixed(2) + ' - ATR Rs ' + a.toFixed(2)) + '; ' + rule + '. Information only.' };
  }
  // SW-3c (G146, G216, G217): the 5-year monthly view of one stock from latest.json month_end_closes (the BUY rows).
  // A row is [YYYY-MM, close, date] (or [YYYY-MM, close] before SW-3c: date unknown). gaps = months with no close at
  // all (missing - never an earlier close); early = complete months whose close is from before the month's last NSE
  // session; the last month is partial when last_partial. -> {ok, months:[{month, close, date, partial, early}],
  // gaps, high:{close, date}, from, asof, source} or {ok:false, reason}.
  function monthEndView(block, symbol) {
    if (!block || typeof block !== 'object' || Array.isArray(block)) return { ok: false, reason: 'MONTH_END_NOT_PUBLISHED' };
    var sk = block.skipped && typeof block.skipped === 'object' ? block.skipped[symbol] : undefined;
    if (sk !== undefined) return { ok: false, reason: 'MONTH_END_SKIPPED', text: String(sk) };
    var s = block.symbols && typeof block.symbols === 'object' ? block.symbols[symbol] : null;
    if (!s || typeof s !== 'object' || !Array.isArray(s.c) || !s.c.length) return { ok: false, reason: 'MONTH_END_NO_SYMBOL' };
    var gaps = Array.isArray(s.gaps) ? s.gaps.filter(function (m) { return typeof m === 'string'; }) : [];
    var early = Array.isArray(s.early) ? s.early : [], prev = null, months = [];
    for (var i = 0; i < s.c.length; i++) {
      var x = s.c[i], m = Array.isArray(x) ? x[0] : null, c = Array.isArray(x) ? num(x[1]) : null, d = Array.isArray(x) && x.length > 2 ? x[2] : null;
      if (typeof m !== 'string' || !/^\d{4}-(0[1-9]|1[0-2])$/.test(m) || c === null || !(c > 0) || (prev !== null && m <= prev) ||
          (d !== null && (!isDate(d) || d.slice(0, 7) !== m))) return { ok: false, reason: 'MONTH_END_MALFORMED' };
      prev = m;
      months.push({ month: m, close: c, date: d, partial: false, early: early.indexOf(m) >= 0 });
    }
    var last = months[months.length - 1];
    last.partial = s.last_partial === true;
    if (!last.date && isDate(s.last_date)) last.date = s.last_date;
    var hi = Array.isArray(s.high_5y) && num(s.high_5y[0]) > 0 && isDate(s.high_5y[1]) ? { close: num(s.high_5y[0]), date: s.high_5y[1] } : null;
    return { ok: true, months: months, gaps: gaps, high: hi, from: isDate(s.from) ? s.from : null, asof: block.asof || null,
      source: typeof block.source === 'string' ? block.source : null, dated: s.c.every(function (x) { return x.length > 2; }) };
  }
  // SW-3c (G019 display; NR-2, D118): one news item's filing_match / filing_ref / filing_match_reason in words.
  // Evidence only (D20): it never changes a level. null when the item carries no filing_match.
  var FILING_REASON_TEXT = { FILINGS_MISSING: 'no NSE filings were read in this run', FILINGS_NOT_CURRENT: 'the newest filings are older than the news (a filing may still come)',
    NO_FILING_IN_WINDOW: 'no filing of this stock from 3 days before to 1 day after the news', NO_NEWS_DATE: 'the news item has no date',
    NO_SYMBOL: 'the news item names no NSE symbol', LINKER_FAILED: 'the news-vs-filings check failed in this run' };
  function filingMatchView(item) {
    if (!item || typeof item !== 'object' || item.filing_match === undefined || item.filing_match === null) return null;
    var st = item.filing_match, ref = item.filing_ref && typeof item.filing_ref === 'object' ? item.filing_ref : null;
    var link = ref && typeof ref.link === 'string' && /^https:\/\//.test(ref.link) ? ref.link : null;
    var what = ref ? [ref.type ? String(ref.type).replace(/_/g, ' ').toLowerCase() : null, ref.date || null, ref.feed || null].filter(Boolean).join(', ') : '';
    if (st === 'MATCH') return { state: st, link: link, text: 'NSE filing matches (same event' + (what ? ': ' + what : '') + ').' };
    if (st === 'RELATED') return { state: st, link: link, text: 'NSE filing of this stock nearby, another event' + (what ? ' (' + what + ')' : '') + '.' };
    if (st === 'NONE') { var r = item.filing_match_reason; return { state: st, link: null, text: 'No matching NSE filing: ' + (FILING_REASON_TEXT[r] || (r ? String(r) : 'reason not given')) + '.' }; }
    return { state: 'UNKNOWN', link: null, text: 'Filing check: unknown state ' + String(st) + '.' };
  }
  // SW-3c (G221; D111, D124, Jay's yes 17 Dec 2026): todays_list.case_against_fault -> the 'not checked today' line.
  function caseAgainstFaultView(t) {
    var f = t && typeof t === 'object' ? t.case_against_fault : null;
    if (!f || typeof f !== 'object' || Array.isArray(f)) return null;
    var syms = Array.isArray(f.symbols) ? f.symbols.filter(function (s) { return typeof s === 'string' && s; }) : [];
    var note = typeof f.note === 'string' && f.note ? f.note : 'Case against: not checked today.';
    return { reason: f.reason === 'CONTEXT_FAILED' || f.reason === 'ROW_FAILED' ? f.reason : 'UNKNOWN', symbols: syms,
      text: note + (syms.length ? ' Not checked: ' + syms.join(', ') + '.' : '') + (typeof f.error === 'string' && f.error ? ' (fault: ' + f.error + ')' : '') };
  }
  function isNumW(x) { return typeof x === 'number' && isFinite(x); }
  // SW-3c (DH-3): the sector-trend chip of a BUY row from todays_list.buy[].sector_trend (display only, D120).
  var SECTOR_TREND_TEXT = { UP: 'sector index rising', FLAT: 'sector index flat', FALLING: 'sector index falling', SHORT_HISTORY: 'sector trend: short history', NO_DATA: 'sector trend: no data' };
  function sectorTrendView(st) {
    if (!st || typeof st !== 'object' || typeof st.state !== 'string') return null;
    var by = st.index ? String(st.index) : st.kind === 'PROXY' ? 'industry proxy' : '';
    return { state: st.state, against: st.state === 'FALLING', text: (SECTOR_TREND_TEXT[st.state] || 'sector trend ' + st.state) + (by ? ' (' + by + ')' : '') +
      (isNumW(st.close) && isNumW(st.average) ? ': close ' + round2(st.close) + ' vs 50-day average ' + round2(st.average) : '') + (st.date ? ', ' + st.date : '') + (st.reason ? ' - ' + st.reason : '') };
  }
  // SW-3c (G213; D112): pipeline_status.sources.paper_ledger.model_cash_income on the Performance page - missing shows
  // as missing. -> {state: NOT_PUBLISHED | OK | FLAGGED, lines: [text]}.
  function cashIncomeView(paperLedger) {
    var mc = paperLedger && typeof paperLedger === 'object' ? paperLedger.model_cash_income : null;
    if (!mc || typeof mc !== 'object') return { state: 'NOT_PUBLISHED', lines: ['Model cash income (dividends, idle-cash yield): not in this file.'] };
    var flags = Array.isArray(mc.flags) ? mc.flags.filter(function (f) { return typeof f === 'string'; }) : [];
    var un = isNumW(mc.unparsed_count) ? mc.unparsed_count : null, lines = [];
    lines.push('Model cash income: ' + (isNumW(mc.dividends_credited) ? mc.dividends_credited : '?') + ' dividend(s) credited' + (mc.from || mc.to ? ' (' + (mc.from || '?') + ' to ' + (mc.to || '?') + ')' : '') + '.');
    if (un === null) lines.push('Unreadable dividend amounts: not published.');
    else if (un > 0) lines.push(un + ' held-stock dividend row(s) had no readable amount, so they are not counted: ' + flags.filter(function (f) { return /^DIVIDEND_AMOUNT_UNPARSED:/.test(f); }).map(function (f) { return f.split(':')[1]; }).join(', ') + '.');
    if (flags.indexOf('INCOME_ERROR') >= 0) lines.push('INCOME_ERROR: the cash-income step failed in this run' + (mc.error ? ' (' + String(mc.error) + ')' : '') + '; income is not counted.');
    return { state: flags.length || (un !== null && un > 0) ? 'FLAGGED' : un === null ? 'NOT_PUBLISHED' : 'OK', lines: lines };
  }
  function ticketText(t) {
    var parts = [(t.side === 'TRIM' ? 'SELL (trim)' : t.side) + ' ' + t.symbol + ' qty ' + (t.quantity === null || t.quantity === undefined ? '?' : t.quantity),
      'LIMIT ' + (t.limit ? t.limit.text : 'n/a')];
    if (t.side === 'BUY' && t.gtt_stop) parts.push(t.gtt_stop.text);
    if (t.side === 'BUY' && t.sizing && t.sizing.text) parts.push(t.sizing.text);
    if (t.cost) parts.push(t.cost.text);
    if (t.tax) parts.push('tax: ' + t.tax.text);
    return parts.join(' | ');
  }
  function ticketListText(tickets, meta) {
    var m = meta || {};
    return ['MarketMind order tickets - research only; you place every order yourself in your broker app.',
      'Signals use the close of ' + (m.signal_close || '?') + '; check the live price before ordering.']
      .concat((tickets || []).filter(function (t) { return t && t.ok; }).map(function (t) { return t.text; })).join('\n');
  }

  /* ---------- batch B3 L.4: holdings as-of date and the 1-click backup (browser only) ---------- */
  var HOLDINGS_MAX_AGE_DAYS = 3;
  function holdingsAsOfView(asof, today, maxDays) {
    var mx = num(maxDays) === null ? HOLDINGS_MAX_AGE_DAYS : num(maxDays);
    if (!asof) return { state: 'MISSING', days: null, text: 'When is this holdings file from? Set its date (as-of) so old holdings are not taken for today\'s.' };
    if (!isDate(asof) || !isDate(today)) return { state: 'INVALID', days: null, text: 'The holdings date is not a valid date (YYYY-MM-DD).' };
    var d = daysBetween(asof, today);
    if (d < 0) return { state: 'FUTURE', days: d, text: 'The holdings date ' + asof + ' is after today: check it.' };
    if (d > mx) return { state: 'OLD', days: d, text: 'Holdings as of ' + asof + ' are ' + d + ' days old (more than ' + mx + '): download a fresh file from your broker before acting on SELL / TRIM.' };
    return { state: 'OK', days: d, text: 'Holdings as of ' + asof + (d === 0 ? ' (today).' : ' (' + d + ' day' + (d === 1 ? '' : 's') + ' old).') };
  }
  // AS-58: a tag = an optional column Jay filled in. parseHoldingsCsv writes the defaults (broker_adjusted, equity) on every row:
  // they are not tags, so a plain file gives no backup reminder and no lot_tags row.
  function hasTags(h) {
    return !!h && !!(h.algo_strategy || (h.cost_basis && h.cost_basis !== 'broker_adjusted') || (h.mf_kind && h.mf_kind !== 'equity') || h.cost_basis_checked || h.account || h.dividends);
  }
  function backupDoc(profile, holdings, savedIst) {
    var tags = (holdings || []).filter(hasTags).map(function (h) {
      var t = { type: h.type, id: h.id, buy_date: h.buy_date || null };
      ['algo_strategy', 'cost_basis', 'mf_kind', 'cost_basis_checked', 'account', 'dividends'].forEach(function (k) { if (h[k]) t[k] = h[k]; });   // G134: only when yes
      return t;
    });
    return { schema: 'marketmind_backup 1', saved_ist: savedIst || null,
      note: 'Your own backup, made in your browser and saved only where you chose. Keep it private.',
      profile: profile || null, lot_tags: tags };
  }

  /* ---------- RN-5: the MF review (G071 page, G132 overlap, G155 / S12 fund check) - browser only ---------- */
  // Jay's fund portfolio file (#19 option (c)): read with FileReader on his device, never sent anywhere. A simple CSV
  // he makes from the fund's monthly portfolio sheet: an ISIN or NSE symbol column, optional name and weight (% of
  // NAV). Lines without a valid ISIN or symbol (cash, TREPS, net receivables) are skipped and counted.
  var FUND_COLS = { isin: ['isin', 'isin code', 'isin_code'], symbol: ['symbol', 'nse symbol', 'nse_symbol'],
    name: ['name', 'company', 'company name', 'name of the instrument', 'instrument', 'issuer'],
    weight_pct: ['weight_pct', 'weight', 'weight %', '% to nav', '% of nav', '% to net assets', 'percentage to nav'] };
  var ISIN_RE = /^IN[A-Z0-9]{10}$/, SYMBOL_RE = /^[A-Z0-9&\-_.]{1,20}$/;
  // A weight is read only when it is a plain number (digits, one optional decimal point, an optional trailing %) from 0
  // to 100. '-', 'NIL', a blank cell, '1,2' (1.2 or 12? never guessed), '1e1' or '0x10' are UNREADABLE: the holding is
  // KEPT with no weight and the whole file becomes names-only (lead ruling I2) - a weighted total is never worked out
  // on a cut-down list. A sheet whose weights add up to outside 50-101% (e.g. written as fractions) is kept as written
  // with the status WEIGHT_TOTAL_OUT_OF_RANGE.
  var WEIGHT_RE = /^\d+(\.\d+)?$/, WEIGHT_TOTAL_RANGE = [50, 101];
  function parseFundPortfolioCsv(text) {
    var t = csvRows(text), lines = t.rows;
    var out = { rows: [], errors: [], warnings: [], skipped: 0, weighted: false, total_weight_pct: null, weight_unreadable: 0, status: 'REFUSED' };
    if (t.errors.length) { out.errors = t.errors; return out; }
    if (!lines.length) { out.errors.push('EMPTY_FILE'); return out; }
    var head = lines[0].cells.map(function (h) { return h.toLowerCase().replace(/\s+/g, ' ').trim(); }), col = {};
    Object.keys(FUND_COLS).forEach(function (k) {
      for (var i = 0; i < head.length; i++) if (FUND_COLS[k].indexOf(head[i]) >= 0) { col[k] = i; break; }
    });
    if (col.isin === undefined && col.symbol === undefined) { out.errors.push('MISSING_COLUMNS:isin_or_symbol'); return out; }
    var hasW = col.weight_pct !== undefined, byIsin = {}, bySym = {}, order = [];
    for (var i = 1; i < lines.length; i++) {
      var c = lines[i].cells, ln = lines[i].line;
      var isin = col.isin === undefined ? '' : String(c[col.isin] || '').toUpperCase().trim();
      var sym = col.symbol === undefined ? '' : String(c[col.symbol] || '').toUpperCase().trim();
      if (!ISIN_RE.test(isin)) isin = '';
      if (!SYMBOL_RE.test(sym)) sym = '';
      if (!isin && !sym) { out.skipped++; continue; }
      var w = null, bad = false;
      if (hasW) {
        var raw = String(c[col.weight_pct] || '').trim().replace(/\s*%$/, '');
        if (WEIGHT_RE.test(raw) && Number(raw) <= 100) w = Number(raw); else bad = true;
      }
      // AS-68: the same stock on two lines is found by its ISIN, else by its symbol when one of the two lines has no ISIN
      var ex = (isin && byIsin[isin]) || (sym && bySym[sym] && !(isin && bySym[sym].isin) ? bySym[sym] : null);
      if (!ex) { ex = { isin: isin || null, symbol: sym || null, name: col.name === undefined ? '' : String(c[col.name] || ''), weight_pct: w, bad: false }; order.push(ex); }
      else if (!ex.bad && !bad && hasW) {                       // the same stock on two lines: added up
        var sum = round4(ex.weight_pct + w);
        if (sum > 100) bad = true; else ex.weight_pct = sum;
      }
      ex.isin = ex.isin || isin || null; ex.symbol = ex.symbol || sym || null;
      if (ex.isin) byIsin[ex.isin] = ex;
      if (ex.symbol && !bySym[ex.symbol]) bySym[ex.symbol] = ex;
      if (bad && hasW) { if (!ex.bad) out.warnings.push('LINE_' + ln + '_UNREADABLE_WEIGHT'); ex.bad = true; ex.weight_pct = null; }
    }
    out.rows = order.map(function (r) { return { isin: r.isin, symbol: r.symbol, name: r.name, weight_pct: r.bad ? null : r.weight_pct }; });
    out.weight_unreadable = order.filter(function (r) { return r.bad; }).length;
    out.weighted = hasW && out.rows.length > 0 && out.weight_unreadable === 0;
    if (out.weighted) out.total_weight_pct = round2(out.rows.reduce(function (a, r) { return a + r.weight_pct; }, 0));
    if (!out.rows.length) { out.errors.push('NO_HOLDINGS_FOUND'); return out; }
    out.status = !hasW ? 'NO_WEIGHTS' : out.weight_unreadable ? 'WEIGHTS_INCOMPLETE' :
      (out.total_weight_pct < WEIGHT_TOTAL_RANGE[0] || out.total_weight_pct > WEIGHT_TOTAL_RANGE[1]) ? 'WEIGHT_TOTAL_OUT_OF_RANGE' : 'OK';
    return out;
  }
  // Overlap of two member lists ({label, members: [{isin, symbol, weight_pct}], weighted}). A member matches on the
  // ISIN when both sides have one, else on the NSE symbol. Weight overlap = sum over common names of the smaller of the
  // two weights - only when BOTH sides carry weights; otherwise names only (never a guessed weight).
  function fundOverlap(a, b) {
    var am = (a && a.members) || [], bm = (b && b.members) || [];
    if (!am.length || !bm.length) return { ok: false, reason: 'NO_MEMBERS', text: 'Overlap: no member list for ' + (!am.length ? (a && a.label) : (b && b.label)) + '.' };
    var bIsin = {}, bSym = {};
    bm.forEach(function (m, j) { if (m.isin) bIsin[m.isin] = j; if (m.symbol) bSym[m.symbol] = j; });
    var common = [], used = {};
    am.forEach(function (m) {
      var j = m.isin && bIsin[m.isin] !== undefined ? bIsin[m.isin] : (m.symbol && bSym[m.symbol] !== undefined ? bSym[m.symbol] : undefined);
      if (j !== undefined && !used[j]) { used[j] = true; common.push({ a: m, b: bm[j] }); }
    });
    var weights = !!(a.weighted && b.weighted), sm = Math.min(am.length, bm.length);
    var res = { ok: true, a_label: a.label, b_label: b.label, a_count: am.length, b_count: bm.length, common_count: common.length,
      share_of_smaller_pct: round2(100 * common.length / sm), basis: weights ? 'WEIGHTS' : 'NAMES_ONLY',
      common: common.map(function (x) { return x.a.symbol || x.b.symbol || x.a.isin; }),
      weight_overlap_pct: null, a_weight_in_common_pct: null, b_weight_in_common_pct: null };
    if (a.weighted) res.a_weight_in_common_pct = round2(common.reduce(function (s, x) { return s + x.a.weight_pct; }, 0));
    if (b.weighted) res.b_weight_in_common_pct = round2(common.reduce(function (s, x) { return s + x.b.weight_pct; }, 0));
    if (weights) res.weight_overlap_pct = round2(common.reduce(function (s, x) { return s + Math.min(x.a.weight_pct, x.b.weight_pct); }, 0));
    res.text = common.length + ' of ' + am.length + ' (' + a.label + ') and ' + bm.length + ' (' + b.label + ') in common = ' +
      res.share_of_smaller_pct + '% of the smaller list' + (weights ? '; weight overlap ' + res.weight_overlap_pct + '% (sum of the smaller weight of each common stock)' :
      '; names only - ' + (a.weighted || b.weighted ? 'one side has no weights' : 'no weights on either side') + ', so no weight overlap');
    return res;
  }
  var MF_GUIDANCE_TEXT = {
    CORE_HOLD: 'Core (D66): an index fund on NIFTY200 Momentum 30 or Quality 30, the core you decided. Compare its tracking difference with the other funds on the same index; this is not an instruction.',
    REVIEW: 'Review: not part of the D66 core - see the reasons. Not an instruction to sell.',
    REVIEW_NOT_PUBLISHED: 'Review: today\'s file has no MF review block, so the D66 core check cannot be made here.'
  };
  // G228 (Jay's rule, 22 Dec 2026, D168): an index fund MF_LAG_LIMIT_PP or more behind the best fund on the same index (1-year
  // tracking difference, same dates) gets no new money; of two held funds on one index the better one is kept. Never 'sell':
  // a switch costs tax. A missing tracking difference decides nothing.
  var MF_LAG_LIMIT_PP = 0.5;
  // rows: Jay's MF holdings (parseHoldingsCsv rows, type MF, id = AMFI scheme code). ctx = {navs: latest.json mf_navs,
  // review: latest.json mf_review, portfolios: {scheme_code: parseFundPortfolioCsv result + label}}.
  function mfReview(holdings, ctx) {
    ctx = ctx || {};
    var navs = ctx.navs || [], review = ctx.review && typeof ctx.review === 'object' ? ctx.review : null;
    var core = review && Array.isArray(review.core_indices) ? review.core_indices : [];
    var lists = (review && review.index_lists) || {}, checks = (review && review.funds) || {}, ports = ctx.portfolios || {};
    function navOf(code) { return navs.filter(function (n) { return n && String(n.scheme_code) === String(code); })[0] || null; }
    function td(n) { var t = n && n.tracking_diff_1y; return t && t.status === 'OK' && t.stale !== true && num(t.pct) !== null ? num(t.pct) : null; }      // audit 1 (P7-5): an old number decides nothing (D168)
    var rows = (holdings || []).filter(function (h) { return h && h.type === 'MF'; }).map(function (h) {
      var code = String(h.id), n = navOf(code), tracks = n && n.tracks ? n.tracks : null, reasons = [], r = { code: code, name: h.name, nav: n, tracks: tracks };
      r.category = tracks ? 'INDEX_FUND' : (n ? 'NOT_ON_LIST' : 'NO_NAV');
      r.category_text = tracks ? 'Index fund - ' + tracks : (n ? 'Not on the engine\'s fund list: category not known from the allowed sources' :
        'No NAV for scheme ' + code + ' in today\'s file: the engine publishes NAVs only for the funds on its list; category not known from the allowed sources');
      r.tracking = n && n.tracking_diff_1y ? n.tracking_diff_1y : null;
      r.same_index = null;
      if (tracks) {
        // review M10 + M8: peers = funds on the same index whose tracking difference ends on the SAME date, from the
        // same file (a SAMPLE row never ranks against a REAL one)
        var toOf = function (x) { return (x.tracking_diff_1y && x.tracking_diff_1y.to) || null; };
        var peers = navs.filter(function (x) { return x && x.tracks === tracks && td(x) !== null && toOf(x) === toOf(n) && (x.origin || null) === (n.origin || null); });
        if (peers.length && td(n) !== null) {
          var best = peers.reduce(function (m, x) { return td(x) > td(m) ? x : m; }, peers[0]);
          var rank = 1 + peers.filter(function (x) { return td(x) > td(n); }).length;
          r.same_index = { funds: peers.length, rank: rank, best_code: String(best.scheme_code), best_pct: td(best), lag_vs_best_pp: round2(td(best) - td(n)),
            text: 'Rank ' + rank + ' of ' + peers.length + ' funds on ' + tracks + ' by 1-year tracking difference (same dates)' + (rank === 1 ? ' (the best on the list)' : '; the best (scheme ' + best.scheme_code + ') is ' + round2(td(best) - td(n)) + ' points better') };
        }
      }
      r.check = checks[code] || null;
      if (ports[code] && ports[code].rows && ports[code].rows.length) r.members = { source: 'YOUR_FILE', label: ports[code].label || h.name, members: ports[code].rows, weighted: !!ports[code].weighted, asof: null, text: 'Your portfolio file (stays in this browser)' };
      else if (tracks && lists[tracks] && lists[tracks].status === 'OK') r.members = { source: 'INDEX_LIST', label: tracks, members: lists[tracks].members, weighted: false, asof: lists[tracks].asof,
        text: 'niftyindices constituent list of ' + tracks + ' (' + lists[tracks].asof + ', names only)' };
      else if (tracks) r.members = { source: 'NONE', members: [], reason: 'INDEX_LIST_MISSING', text: 'Overlap: ' + ((lists[tracks] && lists[tracks].reason) || ('no constituent list for ' + tracks + ' in today\'s file')) + ' - or load the fund\'s portfolio file.' };
      else r.members = { source: 'NONE', members: [], reason: 'NO_ALLOWED_SOURCE', text: 'Overlap: no allowed source for this fund\'s holdings - load its portfolio file (it stays in this browser).' };
      if (!n) reasons.push('NAV_NOT_IN_FILE');
      else if (!tracks) reasons.push('NOT_ON_ENGINE_LIST');
      else if (!review) reasons.push('MF_REVIEW_NOT_PUBLISHED');      // the core list comes with the block
      else if (core.indexOf(tracks) < 0) reasons.push('INDEX_FUND_OUTSIDE_D66_CORE');
      var code2 = n && tracks && core.indexOf(tracks) >= 0 ? 'CORE_HOLD' : 'REVIEW';
      r.guidance = { code: code2, reasons: reasons, text: MF_GUIDANCE_TEXT[reasons[0] === 'MF_REVIEW_NOT_PUBLISHED' ? 'REVIEW_NOT_PUBLISHED' : code2] };
      if (r.same_index && r.same_index.lag_vs_best_pp >= MF_LAG_LIMIT_PP) {
        reasons.push('BETTER_FUND_SAME_INDEX'); r.guidance.code = 'NO_NEW_MONEY';
        r.guidance.text = 'No new money here: over the last year the best fund on ' + tracks + ' (scheme ' + r.same_index.best_code + ') was ' + r.same_index.lag_vs_best_pp.toFixed(2) +
          ' points better (limit ' + MF_LAG_LIMIT_PP.toFixed(2) + '). Put new money there. What you hold can stay: a switch costs tax.';
      }
      return r;
    });
    rows.forEach(function (x) {
      if (!x.same_index) return;
      var better = rows.filter(function (y) { return y.code !== x.code && y.tracks === x.tracks && y.same_index && (y.same_index.lag_vs_best_pp < x.same_index.lag_vs_best_pp || (y.same_index.lag_vs_best_pp === x.same_index.lag_vs_best_pp && rows.indexOf(y) < rows.indexOf(x))); })
        .sort(function (a, b) { return a.same_index.lag_vs_best_pp - b.same_index.lag_vs_best_pp; })[0];
      if (!better) return;
      x.guidance.reasons.push('TWO_FUNDS_SAME_INDEX');
      if (x.guidance.code !== 'NO_NEW_MONEY') x.guidance.text = 'No new money here: you hold two funds on ' + x.tracks + ' (the same stocks) and scheme ' + better.code + ' followed the index at least as closely over the last year. Put new money there. What you hold can stay: a switch costs tax.';
      x.guidance.code = 'NO_NEW_MONEY';
    });
    // Overlap only between funds that both have a member list; each fund without one is named once, with its reason.
    var withM = rows.filter(function (x) { return x.members.members.length; }), pairs = [];
    for (var i = 0; i < withM.length; i++) for (var j = i + 1; j < withM.length; j++)
      pairs.push(fundOverlap({ label: withM[i].name || withM[i].code, members: withM[i].members.members, weighted: withM[i].members.weighted },
        { label: withM[j].name || withM[j].code, members: withM[j].members.members, weighted: withM[j].members.weighted }));
    var noMembers = rows.filter(function (x) { return !x.members.members.length; }).map(function (x) { return { code: x.code, label: x.name || x.code, reason: x.members.reason, text: x.members.text }; });
    return { rows: rows, pairs: pairs, no_members: noMembers, status: review ? review.status : 'NOT_PUBLISHED', computed_on: review ? review.computed_on : null, stale: review ? !!review.stale : null };
  }

  /* ---------- DH-5 portfolio check (G152, G180, G205; Jay's S9 / S15, D85; D119 (4)-(5)) ----------
   * Display only, worked out in this tab from Jay's own files; nothing leaves the browser and the site never places
   * an order (AD8). Five pure pieces: free cash from the profile (G180), the sum of the BUY tickets against the
   * stock-model capital or the free cash (G205: cut to 100% in rank order, with the reason), Jay's caps per stock and per
   * sector (caps.max_stock_pct / caps.max_sector_pct), the same-driver warning and the pick vs fund overlap. */
  // G180: optional profile "free_cash": {"inr": <rupees>, "asof": "YYYY-MM-DD"} - the cash in Jay's broker account for new
  // buys. Not set -> the capital alone caps the tickets. Set but unreadable (no date, a future date, negative, text, a bare
  // number) -> INVALID: not used, and the tickets show no quantity (fail closed, as AR-W21 for caps.max_stock_pct).
  // Older than HOLDINGS_MAX_AGE_DAYS -> STALE: still used (it can only lower a quantity), with a warning.
  function profileFreeCash(profile, today) {
    var f = profile && typeof profile === 'object' ? profile.free_cash : undefined;
    if (f === undefined || f === null) return { state: 'NOT_SET', value: null, asof: null, days: null,
      text: 'Free cash not set (optional "free_cash": {"inr": ..., "asof": "YYYY-MM-DD"} in your profile): the BUY tickets are capped by the stock-model capital only.' };
    var bad = function (why) { return { state: 'INVALID', value: null, asof: null, days: null, text: 'Your free cash is ' + why + ' - not used, so the BUY tickets show no quantity. Fix free_cash in your profile ({"inr": <rupees>, "asof": "YYYY-MM-DD"}).' }; };
    if (typeof f !== 'object' || Array.isArray(f)) return bad('not in the form {"inr": ..., "asof": ...} (a number needs its date)');
    if (typeof f.inr !== 'number' || !isFinite(f.inr) || f.inr < 0) return bad('not a number of rupees 0 or more');
    if (!isDate(f.asof)) return bad('without a valid date (asof, YYYY-MM-DD)');
    if (isDate(today) && f.asof > today) return bad('dated after today (' + f.asof + ')');
    var days = isDate(today) ? daysBetween(f.asof, today) : null, stale = days !== null && days > HOLDINGS_MAX_AGE_DAYS;
    return { state: stale ? 'STALE' : 'OK', value: f.inr, asof: f.asof, days: days,
      text: 'Your free cash Rs ' + f.inr.toFixed(2) + ' (as of ' + f.asof + (stale ? ', ' + days + ' days old - update it: an old figure may be more than you have' : '') + ').' };
  }
  // G205 (Check 2 AR-W20): every risk-sized ticket is sized on the FULL capital, so N tickets can add up to more than it.
  // rows = [{symbol, quantity, buy_limit}] in the list's own order (quant rank, best first). Budget = the stock-model
  // capital, or Jay's free cash when that is lower. Tickets are kept in rank order while they fit; the first that does
  // not fit is cut to the whole shares the rest buys; every later ticket gets 0 - the higher-ranked picks use the money.
  // A row without a quantity is passed through and not counted.
  var BUDGET_REASON_TEXT = { SUM_OVER_CAPITAL: 'the stock-model capital', SUM_OVER_FREE_CASH: 'your free cash', SUM_OVER_CAPITAL_LEFT: 'the stock-model capital left after the stocks you hold', ROOM_IN_STOCK: 'the room left in a stock you own' };
  // G241 (DH-5 gap C; S9, S15, D128 (9)): the stock positions Jay already holds use part of the stock-model capital, so
  // the BUY tickets' budget is the capital LEFT: capital - what was paid for the stocks held (quantity x avg_cost from
  // holdings.csv - the money that left the capital; a price move does not give it back or take more). Every STOCK row
  // counts (the site has no 'model / not model' tag on a holding). A stock row without a usable quantity or cost ->
  // NOT_VALUED: the budget cannot be known, so no BUY quantity (fail closed, as an invalid free_cash). No holdings file ->
  // NOT_LOADED: nothing subtracted, and the card says so. Free cash, when set, still caps the budget (the lower wins).
  // G355: skipped (optional) = skippedHoldings(...): rows of the file that were not read. Their cost is missing in the sum,
  // so the budget would be too high -> NOT_VALUED as well, with the rows named.
  function heldStockCost(holdings, skipped) {
    if (Array.isArray(skipped) && skipped.length) return { state: 'NOT_VALUED', value: null, count: 0, missing: skipped.slice(),
      text: 'No quantity: not every row of your holdings file is loaded, so what you paid for the stocks you hold is not known - ' + skipped.join('; ') + '. ' + unreadHelp(skipped) };
    if (!Array.isArray(holdings) || !holdings.length) return { state: 'NOT_LOADED', value: null, count: 0, missing: [],
      text: 'No holdings file loaded: stocks you already hold are not subtracted from the stock-model capital.' };
    var sum = 0, n = 0, missing = [];
    holdings.forEach(function (h) {
      if (!h || h.type !== 'STOCK') return;
      var q = num(h.quantity), c = num(h.avg_cost);
      if (q === null || !(q > 0) || c === null || !(c > 0)) { missing.push(h.id || '?'); return; }
      sum += q * c; n++;
    });
    if (missing.length) return { state: 'NOT_VALUED', value: null, count: n, missing: missing,
      text: 'No quantity: the cost of ' + missing.join(', ') + ' (quantity x avg_cost in your holdings file) is not readable, so the stock-model capital left is not known.' };
    return { state: 'OK', value: round2(sum), count: n, missing: [],
      text: n ? 'The ' + n + ' stock(s) you hold cost Rs ' + round2(sum).toFixed(2) + ' (quantity x avg_cost): subtracted from the stock-model capital.' : 'You hold no stocks: nothing subtracted.' };
  }
  // G277 (AR-W23, D128 (9)): free cash is money in the broker account, so the buy charges must fit in it too. When free
  // cash is set (OK or STALE), every ticket must also pass: quantity x limit + its buy charges <= the cash left. The
  // charges = tradeCost('buy', quantity x limit, tc, no slippage) - the same charges the order ticket shows,
  // rates only from latest.json tax_constants (engine/config/costs_tax.json). The stock-model capital is a model amount,
  // not cash, so it still caps quantity x limit only. tc missing or a rate blocked -> the charges are not counted and
  // the text says so (never a typed rate).
  function buyTicketsBudget(rows, capital, freeCash, held, tc) {
    var rs = Array.isArray(rows) ? rows : [], c = num(capital), fc = freeCash && typeof freeCash === 'object' ? freeCash : null;
    var hd = held && typeof held === 'object' ? held : null;
    var nothing = function (reason, text) {
      return { ok: false, reason: reason, text: text, rows: rs.map(function (r) { return { symbol: r && r.symbol, quantity_before: r ? num(r.quantity) : null, quantity: null, cut: false, reason: reason, text: text }; }) };
    };
    if (c === null || !(c > 0)) return nothing('CAPITAL', 'No capital (the planner stock-model amount): no tickets to add up.');
    if (fc && fc.state === 'INVALID') return nothing('FREE_CASH_INVALID', 'No quantity: ' + (fc.text || 'your free cash is invalid') );
    if (hd && hd.state === 'NOT_VALUED') return nothing('HELD_NOT_VALUED', hd.text);
    var heldInr = hd && hd.state === 'OK' && num(hd.value) !== null ? num(hd.value) : 0;
    var capLeft = round2(Math.max(0, c - heldInr)), useLeft = heldInr > 0;
    var useCash = fc && (fc.state === 'OK' || fc.state === 'STALE') && num(fc.value) !== null && num(fc.value) < capLeft;
    var budget = useCash ? num(fc.value) : capLeft, by = useCash ? 'FREE_CASH' : useLeft ? 'CAPITAL_LEFT' : 'CAPITAL';
    var reason = useCash ? 'SUM_OVER_FREE_CASH' : useLeft ? 'SUM_OVER_CAPITAL_LEFT' : 'SUM_OVER_CAPITAL';
    var left = budget, before = 0, after = 0, sized = 0, roomCut = 0, cutAny = false, full = false;
    var budgetText = useCash ? 'your free cash Rs ' + budget.toFixed(2) + ' (as of ' + fc.asof + ')' :
      useLeft ? 'the stock-model capital left Rs ' + capLeft.toFixed(2) + ' (capital Rs ' + c.toFixed(2) + ' - Rs ' + heldInr.toFixed(2) + ' paid for the stocks you hold)' : 'the stock-model capital Rs ' + c.toFixed(2);
    // G277: the cash check (quantity x limit + buy charges) whenever free cash is usable; charges from tc only
    var cashOn = !!(fc && (fc.state === 'OK' || fc.state === 'STALE') && num(fc.value) !== null);
    var probe = cashOn ? tradeCost('buy', 100000, tc, { includeSlippage: false }) : null, countCharges = !!(probe && probe.ok);
    var chargeOf = function (v) { if (!countCharges || !(v > 0)) return 0; var t = tradeCost('buy', v, tc, { includeSlippage: false }); return t.ok ? t.total_inr : 0; };
    var cashLeft = cashOn ? num(fc.value) : null, charges = 0, cutWhy = null;
    var cashText = cashOn ? 'your free cash Rs ' + num(fc.value).toFixed(2) + ' (as of ' + fc.asof + ')' + (countCharges ? ' with the buy charges' : '') : '';
    var fitsCash = function (q, b) { return !cashOn || q * b + chargeOf(q * b) <= cashLeft + 1e-6; };
    var out = rs.map(function (r) {
      var q = r ? num(r.quantity) : null, b = r ? num(r.buy_limit) : null;
      if (q === null || b === null || !(b > 0) || q < 0) return { symbol: r && r.symbol, quantity_before: q, quantity: q === null ? null : q, cut: false, reason: 'NOT_SIZED', text: 'No quantity on this ticket: not counted in the sum.' };
      q = Math.floor(q); sized++;
      // D197 (BL-2): a stock he owns never gets more shares than its room buys (room_inr = roomInStock().room), whatever its size by risk is
      var asked = q, room = num(r.room_inr), byRoom = room !== null && Math.max(0, Math.floor(room / b + 1e-9)) < q;
      if (byRoom) { q = Math.max(0, Math.floor(room / b + 1e-9)); roomCut++; }
      var v = q * b; before += v;
      var take = function (qq) { var vv = qq * b, ch = chargeOf(vv); left -= vv; after += vv; if (cashOn) cashLeft -= vv + ch; charges += ch; return ch; };
      if (!full && v <= left + 1e-6 && fitsCash(q, b)) {
        var ch1 = take(q), row1 = { symbol: r.symbol, quantity_before: asked, quantity: q, cut: byRoom, reason: byRoom ? 'ROOM_IN_STOCK' : null,
          text: byRoom ? 'Cut from ' + asked + ' to ' + q + ' shares: you own this stock and ' + rupees(room) + ' more fits in it (D197).' : '' };
        if (countCharges) row1.charges_inr = round2(ch1);
        return row1;
      }
      var qCap = full ? 0 : Math.min(q, Math.max(0, Math.floor(left / b + 1e-9))), q2 = qCap;
      // start at the shares the cash buys without charges and step down (P4-3: brokerage has a least and a most amount, so the
      // charges are no fixed share of the value)
      if (cashOn && q2 > 0) q2 = Math.min(q2, Math.max(0, Math.floor(cashLeft / b + 1e-9)));
      while (q2 > 0 && !fitsCash(q2, b)) q2--;
      var byCash = full ? cutWhy === 'SUM_OVER_FREE_CASH' : q2 < qCap;   // a later ticket keeps the first cut's reason
      full = true; cutAny = true;
      var ch2 = take(q2), why = byCash ? 'SUM_OVER_FREE_CASH' : reason;
      cutWhy = cutWhy || why;
      var row2 = { symbol: r.symbol, quantity_before: asked, quantity: q2, cut: true, reason: why,
        text: (q2 > 0 ? 'Cut from ' + asked + ' to ' + q2 + ' shares' : 'No shares left (was ' + asked + ')') + ': the BUY tickets above it in rank order use the rest of ' + (byCash ? cashText : budgetText) + ' (G205' + (byCash && countCharges ? ', G277' : '') + ').' };
      if (countCharges) row2.charges_inr = round2(ch2);
      return row2;
    });
    var res = { ok: true, capital: c, budget: round2(budget), budget_by: by, sized_count: sized, total_before_inr: round2(before), total_before_pct: round2(before / c * 100),
      total_inr: round2(after), total_pct: round2(after / c * 100), cut: cutAny, room_cut: roomCut, rows: out,
      charges_counted: countCharges, buy_charges_inr: countCharges ? round2(charges) : null, total_with_charges_inr: countCharges ? round2(after + charges) : null,
      held_state: hd ? hd.state : 'NOT_GIVEN', held_inr: hd && hd.state === 'OK' ? heldInr : null, capital_left: hd && hd.state === 'OK' ? capLeft : null };
    res.text = sized ? 'The ' + sized + ' BUY ticket(s) add up to Rs ' + res.total_before_inr.toFixed(2) + ' = ' + res.total_before_pct + '% of the stock-model capital Rs ' + c.toFixed(2) +
      (cutAny ? '; each is sized on the full capital, so in rank order they were cut to fit ' + budgetText + ': now Rs ' + res.total_inr.toFixed(2) + ' = ' + res.total_pct + '% of the capital.'
        : (useCash || useLeft ? '; inside ' + budgetText + '.' : '; they fit inside it.')) : 'No BUY ticket has a quantity: nothing to add up.';
    if (sized && cashOn) res.text += countCharges ? ' With the buy charges Rs ' + res.buy_charges_inr.toFixed(2) + ' (brokerage, taxes and fees, from tax_constants) the tickets need Rs ' + res.total_with_charges_inr.toFixed(2) + ' of ' + cashText.replace(' with the buy charges', '') + ' (G277).'
      : ' The buy charges are not counted (' + (probe && probe.missing ? 'rates not available: ' + probe.missing.join(', ') : 'tax constants not loaded') + '): keep some cash spare for them.';
    if (roomCut) res.text += ' ' + plural(roomCut, 'ticket is', 'tickets are') + ' for a stock you own and cut to the room left in it (D197).';
    if (hd && (hd.state === 'NOT_LOADED' || (hd.state === 'OK' && !useLeft))) res.text += ' ' + hd.text;
    return res;
  }
  // Jay's caps (S9): caps.max_stock_pct (DH-2, D119 (4)) and caps.max_sector_pct (DH-5) - each optional. A cap set to 0,
  // a negative number or text is INVALID: not checked, and said so (never read as 'no cap').
  function capState(raw) {
    if (raw === undefined || raw === null) return { state: 'NOT_SET', pct: null };
    var n = num(raw);
    return n !== null && n > 0 ? { state: 'OK', pct: n } : { state: 'INVALID', pct: null };
  }
  // Warnings only (S9): never a block, a size or an order. o = {holdings: [{symbol, sector, value}] or null (no holdings
  // file), weight_base_inr (the D22d weight base: stocks + equity funds, portfolioTotals), picks: [{symbol, sector, value}]
  // (the BUY tickets' values after the tickets-sum check), capital (stock-model capital), caps: profile.caps}.
  // Lead ruling I1 (17 Dec 2026, under D83; D119 (4)): ONE base for Jay's caps everywhere = the stock-model capital, the
  // base riskQuantity sizes on, so a ticket sized TO the cap is never called a breach. The share of the whole portfolio
  // after the buys (weight base + the picks) is information only and never phrased as a cap breach.
  function capCheck(o) {
    o = o || {};
    var caps = o.caps && typeof o.caps === 'object' && !Array.isArray(o.caps) ? o.caps : {};
    var sc = capState(caps.max_stock_pct), xc = capState(caps.max_sector_pct);
    var hs = Array.isArray(o.holdings) ? o.holdings : null, ps = Array.isArray(o.picks) ? o.picks : [];
    var notSized = [], unknown = [], stocks = {}, sectors = {}, pickSum = 0;
    function add(map, key, held, pickV, sym) {
      var e = map[key] || (map[key] = { held: 0, pick: 0, picks: [] });
      e.held += held; e.pick += pickV;
      if (sym && e.picks.indexOf(sym) < 0) e.picks.push(sym);
    }
    (hs || []).forEach(function (h) {
      var v = h ? num(h.value) : null;
      if (!h || v === null) return;
      add(stocks, String(h.symbol), v, 0, null);
      if (h.sector) add(sectors, String(h.sector), v, 0, null); else if (unknown.indexOf(h.symbol) < 0) unknown.push(h.symbol);
    });
    ps.forEach(function (p) {
      if (!p) return;
      var v = num(p.value);
      if (v === null) { notSized.push(p.symbol); return; }
      if (!(v > 0)) return;                          // a ticket cut to 0 shares buys nothing: not a BUY in the sums
      pickSum += v;
      add(stocks, String(p.symbol), 0, v, p.symbol);
      if (p.sector) add(sectors, String(p.sector), 0, v, p.symbol); else if (unknown.indexOf(p.symbol) < 0) unknown.push(p.symbol);
    });
    var base = num(o.capital), wb = num(o.weight_base_inr), pbase = hs ? (wb || 0) + pickSum : null;
    if (pbase !== null && !(pbase > 0)) pbase = null;
    var res = { ok: base !== null && base > 0, base_inr: base === null ? null : round2(base), base_kind: 'STOCK_MODEL_CAPITAL', portfolio_base_inr: pbase === null ? null : round2(pbase),
      stock_cap: sc, sector_cap: xc, warnings: [], largest_stock: null, largest_sector: null, not_sized: notSized, unknown_sector: unknown };
    if (!res.ok) { res.text = 'Caps not checked: no stock-model capital (load your profile: the planner\'s stock-model amount is the base of your caps).'; return res; }
    var ppct = function (v) { return pbase === null ? null : round2(v / pbase * 100); };
    var pText = function (v) { return pbase === null ? '' : '; ' + ppct(v) + '% of your whole portfolio after these buys (information, not a cap)'; };
    function check(map, cap, kind) {
      if (cap.state !== 'OK') return [];
      return Object.keys(map).map(function (k) {
        var e = map[k], v = e.held + e.pick, pct = round2(v / base * 100);
        if (!(pct > cap.pct + 1e-9)) return null;
        var what = kind === 'STOCK' ? k : 'sector ' + k;
        return { kind: kind, key: k, pct: pct, cap_pct: cap.pct, portfolio_pct: ppct(v), picks: e.picks, held_inr: round2(e.held), pick_inr: round2(e.pick),
          text: what + ' = ' + pct + '% of the stock-model capital (' + (e.held ? 'held Rs ' + e.held.toFixed(2) + (e.pick ? ' + ' : '') : '') + (e.pick ? 'BUY Rs ' + e.pick.toFixed(2) + ' (' + e.picks.join(', ') + ')' : '') +
            '): above your ' + (kind === 'STOCK' ? 'per-stock' : 'sector') + ' cap ' + cap.pct + '%' + (e.pick ? '' : ' already, before any buy') + pText(v) + '.' };
      }).filter(Boolean).sort(function (a, b) { return b.pct - a.pct || (a.key < b.key ? -1 : 1); });
    }
    function largest(map) {
      if (pbase === null) return null;
      var ks = Object.keys(map); if (!ks.length) return null;
      var k = ks.reduce(function (m, x) { var a = map[x].held + map[x].pick, b = map[m].held + map[m].pick; return a > b || (a === b && x < m) ? x : m; }, ks[0]);
      return { key: k, portfolio_pct: ppct(map[k].held + map[k].pick) };
    }
    res.warnings = check(stocks, sc, 'STOCK').concat(check(sectors, xc, 'SECTOR'));
    res.largest_stock = largest(stocks); res.largest_sector = largest(sectors);
    var st = function (c, name, field) { return c.state === 'OK' ? name + ' ' + c.pct + '%' : c.state === 'INVALID' ? name + ': ' + field + ' is 0 or invalid - not checked' : name + ': not set (' + field + ')'; };
    res.text = 'Your caps - ' + st(sc, 'per stock', 'caps.max_stock_pct') + '; ' + st(xc, 'per sector', 'caps.max_sector_pct') + '. Measured against the stock-model capital Rs ' + base.toFixed(2) +
      ' (the same base the BUY quantities are sized on). ' + (res.warnings.length ? res.warnings.length + ' above a cap.' : sc.state === 'OK' || xc.state === 'OK' ? 'Nothing above a cap.' : '') +
      (res.largest_stock ? ' Information: after these buys your largest stock ' + res.largest_stock.key + ' is ' + res.largest_stock.portfolio_pct + '%' +
        (res.largest_sector ? ' and your largest sector ' + res.largest_sector.key + ' ' + res.largest_sector.portfolio_pct + '%' : '') + ' of your whole portfolio (stocks + equity funds).' : '') +
      (notSized.length ? ' Not sized (no quantity, counted as 0): ' + notSized.join(', ') + '.' : '') + (unknown.length ? ' Sector not known: ' + unknown.join(', ') + '.' : '');
    return res;
  }
  // Same-driver warning (S9; G152). driver = the stock's NSE sector exactly as latest.json publishes it ('sector' on the BUY
  // row and on the watchlist row, the niftyindices 'Industry' column = the NSE Indices sector level). A group shows when
  // SAME_DRIVER_MIN_COUNT or more different names - your holdings plus today's BUY picks - share it AND at least one is a
  // pick. The minimum is the engine's case-against setting (engine/decision/case_against.py SETTINGS sector_min_picks,
  // D111 (4)); a pytest keeps the two equal. A cross-sector driver (crude, rates, consumer spending) needs a driver map
  // that is not built (gap).
  var SAME_DRIVER_MIN_COUNT = 3;
  function sameDriver(holdings, picks, minCount) {
    var m = num(minCount), min = m !== null && m >= 2 ? Math.floor(m) : SAME_DRIVER_MIN_COUNT, groups = {}, order = [], unknown = [];
    function add(r, isPick) {
      if (!r || !r.symbol) return;
      var k = typeof r.sector === 'string' ? r.sector.trim() : '';
      if (!k) { if (unknown.indexOf(r.symbol) < 0) unknown.push(r.symbol); return; }
      var g = groups[k] || (groups[k] = { picks: [], holdings: [] }); if (order.indexOf(k) < 0) order.push(k);
      if (isPick) { if (g.picks.indexOf(r.symbol) < 0) g.picks.push(r.symbol); }
      else if (g.holdings.indexOf(r.symbol) < 0) g.holdings.push(r.symbol);
    }
    (Array.isArray(holdings) ? holdings : []).forEach(function (h) { add(h, false); });
    (Array.isArray(picks) ? picks : []).forEach(function (p) { add(p, true); });
    var out = order.map(function (k) {
      var g = groups[k], held = g.holdings.filter(function (s) { return g.picks.indexOf(s) < 0; }), n = g.picks.length + held.length;
      return { driver: k, count: n, picks: g.picks, holdings: held };
    }).filter(function (g) { return g.picks.length && g.count >= min; })
      .sort(function (a, b) { return b.count - a.count || (a.driver < b.driver ? -1 : 1); });
    out.forEach(function (g) {
      g.text = g.count + ' names on one driver (sector ' + g.driver + '): BUY ' + g.picks.join(', ') + (g.holdings.length ? ' + your ' + g.holdings.join(', ') : '') +
        ' - one sector event moves them together. A warning only.';
    });
    return { driver_field: 'sector', min_count: min, groups: out, unknown: unknown,
      text: out.length ? out.length + ' same-driver group(s) of ' + min + ' or more names.' : 'No sector holds ' + min + ' or more of your stocks and today\'s BUY picks together.' };
  }
  // Pick vs fund overlap (S9): is a BUY pick already inside an equity fund Jay holds? mfRows = mfReview(...).rows (its
  // member lists: the committed niftyindices list of the fund's index, names only, or Jay's own portfolio file). A fund
  // without a list is named once with the reason (e.g. the Momentum 30 list is not loaded) - never guessed.
  // isinMap = data/isin_map.json's {ISIN: NSE symbol} for the Nifty 500 (null = not loaded): gives an ISIN-only row its symbol.
  function pickFundOverlap(picks, mfRows, isinMap) {
    var map = isinMap && typeof isinMap === 'object' ? isinMap : null;
    var symOf = function (x) { return x ? (typeof x.symbol === 'string' && x.symbol) || (map && x.isin && typeof map[x.isin] === 'string' ? map[x.isin] : null) : null; };
    var ps = (Array.isArray(picks) ? picks : []).map(function (p) { return p && typeof p === 'object' ? p.symbol : p; }).filter(function (s) { return typeof s === 'string' && s; });
    var rows = Array.isArray(mfRows) ? mfRows.filter(Boolean) : [];
    if (!rows.length) return { status: 'NO_FUNDS', hits: [], unchecked: [], text: 'No mutual fund in your holdings file: no fund overlap to check.' };
    if (!ps.length) return { status: 'NO_PICKS', hits: [], unchecked: [], text: 'No BUY pick today: no fund overlap to check.' };
    var unchecked = [], hits = [];
    rows.forEach(function (r) {
      var m = r.members || {}, ms = Array.isArray(m.members) ? m.members : [];
      if (!ms.length) { unchecked.push({ code: r.code, label: r.name || r.code, reason: m.reason || 'NO_MEMBERS',
        text: (m.reason === 'INDEX_LIST_MISSING' ? r.tracks + ' list not loaded - ' : '') + (r.name || r.code) + ': overlap not checked. ' + (m.text || '') }); return; }
      // Lead ruling I2 (17 Dec 2026, under D83): BUY rows carry only the NSE symbol, so a member row without a symbol whose
      // ISIN is not in the site's Nifty 500 list (09-17: isinMap) cannot be matched: the fund is 'not checked' for those rows - never reported as 'none'.
      var noSym = ms.filter(function (x) { return !symOf(x); }).length;
      if (noSym) unchecked.push({ code: r.code, label: r.name || r.code, reason: 'ROWS_WITHOUT_NSE_SYMBOL', rows_without_symbol: noSym,
        text: (r.name || r.code) + ': overlap not checked (' + noSym + ' of ' + ms.length + ' rows without an NSE symbol): ' + (map ? 'their ISIN is not in the site\'s Nifty 500 ISIN list' : 'the site\'s ISIN list is not loaded') + '. Add a Symbol column to the file to check them.' });
    });
    ps.forEach(function (sym) {
      var funds = [];
      rows.forEach(function (r) {
        var m = r.members || {}, hit = (m.members || []).filter(function (x) { return symOf(x) === sym; })[0];
        if (hit) funds.push({ code: r.code, label: r.name || r.code, source: m.source, list: m.label || null, asof: m.asof || null,
          weight_pct: m.weighted && num(hit.weight_pct) !== null ? num(hit.weight_pct) : null });
      });
      if (funds.length) hits.push({ symbol: sym, funds: funds, text: sym + ' is already in ' + funds.map(function (f) {
        return 'your fund ' + f.label + ' (' + (f.source === 'YOUR_FILE' ? 'your portfolio file' : (f.list || 'index') + ' list' + (f.asof ? ' of ' + f.asof : '')) + '; ' +
          (f.weight_pct !== null ? 'weight ' + f.weight_pct + '%' : 'weight not known - names only') + ')';
      }).join(' and ') + ': buying it adds to what you already own through the fund.' });
    });
    return { status: 'OK', hits: hits, unchecked: unchecked,
      text: (hits.length ? hits.length + ' BUY pick(s) already inside a fund you hold.' : unchecked.length ? 'No BUY pick found in the rows that could be checked' : 'None of today\'s BUY picks is in a fund you hold (every fund checked).') +
        (unchecked.length ? ' ' + unchecked.length + ' fund(s) not (fully) checked - see below' + (hits.length ? '' : '; this is not a \'none\'') + '.' : '') };
  }

  /* ---------- Batch I (G268, D143): the yearly return of Jay's own money, beside the same rupees in the NIFTY 50 TRI ----------
   * Display only: read by no rule, no rank and no ticket. xirr() is the ONE money-weighted calculation of the site: this card
   * and the XIRR tool on the Planner (tools.js) both call it. */
  // flows: [{date 'YYYY-MM-DD', amount}] (money in negative, money back positive), years = days / 365 from the first flow, as
  // Excel's XIRR. Newton from 10%; when it leaves the range or does not settle, a bisection. -> {ok, rate, method} | {ok, reason}
  function xirr(flows) {
    var no = function (why) { return { ok: false, reason: why }; };
    var fs = (flows || []).map(function (x) { return { date: x && x.date, amount: x ? num(x.amount) : null }; });
    if (!fs.length || fs.some(function (x) { return !isDate(x.date) || x.amount === null; })) return no('FLOW_INVALID');
    if (!fs.some(function (x) { return x.amount < 0; }) || !fs.some(function (x) { return x.amount > 0; })) return no('NO_SIGN_CHANGE');
    var first = fs.reduce(function (m, x) { return x.date < m ? x.date : m; }, fs[0].date), size = 0;
    fs.forEach(function (x) { x.t = daysBetween(first, x.date) / 365; size += Math.abs(x.amount); });
    if (fs.every(function (x) { return x.t === 0; })) return no('SAME_DATE');
    var f = function (r) { return fs.reduce(function (a, x) { return a + x.amount / Math.pow(1 + r, x.t); }, 0); };
    var slope = function (r) { return fs.reduce(function (a, x) { return a - x.t * x.amount / Math.pow(1 + r, x.t + 1); }, 0); };
    var r = 0.1, i, next;
    for (i = 0; i < 50; i++) {
      next = r - f(r) / slope(r);
      if (!isFinite(next) || next <= -0.999999 || next > 1e6) break;
      if (Math.abs(next - r) < 1e-12 * (1 + Math.abs(next)) && Math.abs(f(next)) <= 1e-9 * size) return { ok: true, rate: next, method: 'newton' };
      r = next;
    }
    var lo = -0.999999, hi = 0.3, n = 0;
    while (f(lo) * f(hi) > 0 && n++ < 90) { hi = hi * 2 + 0.01; if (hi > 1e10) break; }
    if (!isFinite(f(lo)) || !isFinite(f(hi)) || f(lo) * f(hi) > 0) return no('NO_RATE');
    for (i = 0; i < 220; i++) { var mid = (lo + hi) / 2; if (f(lo) * f(mid) > 0) lo = mid; else hi = mid; }
    return { ok: true, rate: (lo + hi) / 2, method: 'bisection' };
  }
  // The TRI value on `day`: that day's, or the last one before it (a weekend or a holiday). null = outside the file.
  function triOn(tri, day) {
    if (!isDate(day) || !tri || !Array.isArray(tri.dates) || !tri.dates.length || day < tri.dates[0] || day > tri.dates[tri.dates.length - 1]) return null;
    var lo = 0, hi = tri.dates.length - 1;
    while (lo < hi) { var m = Math.ceil((lo + hi) / 2); if (tri.dates[m] <= day) lo = m; else hi = m - 1; }
    var v = num(tri.values && tri.values[lo]);
    return v !== null && v > 0 ? { value: v, date: tri.dates[lo] } : null;
  }
  // items: one per lot [{id, type, buy_date, cost (total paid), value (at the latest close; null = no price), value_date,
  // dividends [{date, amount}], why_out (text: why this lot cannot be used)}]. tri = data/own_money.json tri. tc = tax_constants.
  // A lot that cannot be used is left out and named, never estimated. Buy charges of a stock lot: brokerage, taxes and fees at its
  // buy date's rates (tradeCost, costs_tax.json; no slippage - your average cost is the price you really paid). Fund lots: no
  // charge is in the data, so none is added and the text says so.
  // The index line puts the same rupees (cost + buy charges) into the TRI on the same dates and ends on the last TRI date.
  var OWN_MONEY_MIN_DAYS = 30;               // below this a yearly rate is only noise (judgement, D178)
  var OWN_MONEY_TEXT = {
    NO_LOT_TO_COUNT: 'No yearly return: no lot has a buy date, a cost and a price that can be compared.',
    BUY_COSTS_NOT_AVAILABLE: 'No yearly return: the buy charges are not in the data (costs_tax.json), and they are never guessed or left out.',
    TOO_SHORT: 'No yearly return yet: the first buy is less than ' + OWN_MONEY_MIN_DAYS + ' days before the latest price. A few days stretched to a year would only be noise.',
    NO_RATE: 'No yearly return: no rate fits these amounts and dates. Check them in your file.' };
  function ownMoneyReturn(items, tri, tc, today) {
    var left = [], use = [];
    (items || []).forEach(function (it) {
      var why = it.why_out || (!isDate(it.buy_date) ? 'no buy date in your file' : num(it.cost) === null || num(it.cost) <= 0 ? 'no cost' : num(it.value) === null || !isDate(it.value_date) ? 'no price in the data' :
        it.buy_date > it.value_date ? 'bought after the latest price (' + it.value_date + ')' : null);
      if (why) left.push({ id: it.id, line: it.line, buy_date: it.buy_date || null, why: why }); else use.push(it);
    });
    var out = { ok: false, reason: null, text: '', rate_pct: null, lots: use.length, left_out: left, index: { ok: false, reason: null, rate_pct: null, value_inr: null, text: '' } };
    var stop = function (why) { out.reason = why; out.text = OWN_MONEY_TEXT[why] || OWN_MONEY_TEXT.NO_RATE; out.index.reason = why; out.index.text = 'Not worked out: there is no return of your own to compare.'; return out; };
    if (!use.length) return stop('NO_LOT_TO_COUNT');
    var paid = 0, costs = 0, value = 0, divs = 0, divLots = 0, funds = 0, notes = [], buys = [], back = [], end = [];
    for (var i = 0; i < use.length; i++) {
      var it = use[i], c = num(it.cost), charge = 0;
      if (it.type === 'STOCK') {
        var t = tradeCost('buy', c, tc, { includeSlippage: false, on: it.buy_date });
        if (!t.ok) return stop('BUY_COSTS_NOT_AVAILABLE');
        charge = t.total_inr;
        if (t.dated_rates && t.dated_rates.state !== 'DATED' && t.dated_rates.text && notes.indexOf(t.dated_rates.text) < 0) notes.push(t.dated_rates.text);
        if (t.flags.some(function (f) { return /^APPROXIMATE_RATE/.test(f); })) { var ap = 'A lot is older than the dated charge periods in costs_tax.json: its exchange charge is approximate.'; if (notes.indexOf(ap) < 0) notes.push(ap); }
      } else funds++;
      paid += c; costs += charge; value += num(it.value);
      buys.push({ date: it.buy_date, amount: -(c + charge), id: it.id });
      end.push({ date: it.value_date, amount: num(it.value) });
      if (Array.isArray(it.dividends) && it.dividends.length) { divLots++; it.dividends.forEach(function (d) { divs += num(d.amount); back.push({ date: d.date, amount: num(d.amount) }); }); }
    }
    var first = buys.reduce(function (m, x) { return x.date < m ? x.date : m; }, buys[0].date), last = end.reduce(function (m, x) { return x.date > m ? x.date : m; }, end[0].date);
    out.first_buy = first; out.last_price = last; out.paid_inr = round2(paid); out.buy_costs_inr = round2(costs); out.value_inr = round2(value);
    out.dividends_inr = round2(divs); out.dividend_lots = divLots; out.dividends = divLots ? 'COUNTED' : 'NOT_COUNTED'; out.notes = notes;
    out.dividends_text = !divLots ? 'Dividends not counted: your file has none (optional column dividends). The TRI does count them, so your real return may be a little higher.' :
      'Dividends counted for ' + divLots + ' of ' + use.length + ' lots, as written in your file (Rs ' + round2(divs).toFixed(2) + ').' + (divLots < use.length ? ' The other lots have none written.' : '');
    out.costs_text = 'Buy charges of the stock lots: Rs ' + round2(costs).toFixed(2) + ', brokerage, taxes and fees from costs_tax.json (the exchange charge of each buy date, every other rate as it is now).' + (funds ? ' ' + funds + ' fund lot' + (funds > 1 ? 's' : '') + ': no buy charge is in the data, none is added.' : '');
    if (daysBetween(first, last) < OWN_MONEY_MIN_DAYS) return stop('TOO_SHORT');
    var mine = xirr(buys.concat(back, end));
    if (!mine.ok) return stop('NO_RATE');
    out.ok = true; out.rate_pct = mine.rate * 100; out.under_a_year = daysBetween(first, last) < 365;
    out.text = 'Your own money: ' + round2(out.rate_pct).toFixed(2) + '% a year (XIRR), from ' + first + ' to ' + last + ', ' + use.length + ' lot' + (use.length > 1 ? 's' : '') + '.' +
      (out.under_a_year ? ' Your first buy is less than a year old: this stretches a short time to a whole year.' : '');
    // the same rupees on the same dates in the index
    var ix = out.index, miss = function (why, text) { ix.reason = why; ix.text = 'MISSING: ' + text; return out; };
    if (!tri || tri.status !== 'OK' || !Array.isArray(tri.dates) || !tri.dates.length) return miss('TRI_NOT_AVAILABLE', 'the NIFTY 50 TRI file is not available' + (tri && tri.reason ? ' (' + tri.reason + ')' : '') + '.');
    var f0 = tri.dates[0], f1 = tri.dates[tri.dates.length - 1], outside = buys.filter(function (b) { return triOn(tri, b.date) === null; });
    if (outside.length) return miss('BUY_DATE_OUTSIDE_TRI_FILE', 'the TRI file runs from ' + f0 + ' to ' + f1 + ', and these lots were bought outside it: ' + outside.map(function (b) { return b.id + ' (' + b.date + ')'; }).join(', ') + '.' +
      (outside.some(function (b) { return b.date > f1; }) ? ' New TRI values come once a week.' : ''));
    var endDate = f1 < last ? f1 : triOn(tri, last).date, endValue = triOn(tri, endDate).value;
    if (daysBetween(first, endDate) < OWN_MONEY_MIN_DAYS) return miss('TOO_SHORT', 'fewer than ' + OWN_MONEY_MIN_DAYS + ' days between your first buy and the last TRI value (' + endDate + ').');
    var after = buys.filter(function (b) { return b.date > endDate; });
    if (after.length) return miss('BUY_DATE_OUTSIDE_TRI_FILE', 'bought after the last usable TRI value (' + endDate + '): ' + after.map(function (b) { return b.id + ' (' + b.date + ')'; }).join(', ') + '.');
    var units = buys.reduce(function (a, b) { return a - b.amount / triOn(tri, b.date).value; }, 0), idx = xirr(buys.concat([{ date: endDate, amount: units * endValue }]));
    if (!idx.ok) return miss('NO_RATE', 'no rate fits.');
    ix.ok = true; ix.rate_pct = idx.rate * 100; ix.value_inr = round2(units * endValue); ix.end_date = endDate; ix.diff_pct = out.rate_pct - ix.rate_pct;
    ix.text = 'The same rupees on the same dates in the NIFTY 50 TRI: ' + round2(ix.rate_pct).toFixed(2) + '% a year, up to ' + endDate + ' (the last value in the file).';
    return out;
  }

  /* ---------- Batch I (G269, D143): what a fund's higher fee costs in rupees ----------
   * ter = data/own_money.json ter: {funds: {scheme_code: {name, tracks, pct, asof, review_by, reason}}} (TERs from costs_tax.json,
   * every fund on the list is a direct plan). (TER held - lowest TER of the same index) x the value now = rupees a year. A 10- /
   * 20-year figure only from a growth rate Jay types: value x (1 + g)^n - value x ((1 + g) x (1 - gap))^n, no new money. */
  var GROWTH_RANGE = [-20, 30];
  function growthInput(text) {
    var t = String(text === null || text === undefined ? '' : text).trim();
    if (!t) return { state: 'BLANK', value: null };
    var n = csvNumber(t);
    return n === null || n < GROWTH_RANGE[0] || n > GROWTH_RANGE[1] ? { state: 'INVALID', value: null } : { state: 'OK', value: n };
  }
  function terGapCost(fund, ter, today, growthPct) {
    var out = { status: 'MISSING', reason: null, ter_pct: null, best_pct: null, best_code: null, gap_pct: null, yearly_inr: null, ten_inr: null, twenty_inr: null, not_known: 0, text: '', long_text: '' };
    var no = function (why, text) { out.reason = why; out.text = text; return out; };
    var funds = ter && ter.funds, me = funds && funds[String(fund.code)], v = num(fund.value);
    if (!funds) return no('TER_NOT_LOADED', 'No number: the fund fees (TER) are not loaded.');
    if (!me) return no('FUND_NOT_ON_LIST', 'No number: this scheme is not on the engine\'s fund list, so its TER is MISSING.');
    var old = function (f) { return !isDate(f.review_by) || (isDate(today) && today > f.review_by); };
    if (num(me.pct) === null) return no('TER_MISSING', 'No number: the TER of this fund is MISSING' + (me.reason ? ' (' + me.reason + ')' : '') + '.');
    if (old(me)) return no('TER_OUT_OF_DATE', 'No number: the TER of this fund was to be checked again by ' + (me.review_by || 'an unknown date') + '.');
    out.ter_pct = num(me.pct);
    if (v === null || v < 0) return no('VALUE_MISSING', 'No number: this fund has no NAV in the data, so its value now is not known.');
    var peers = Object.keys(funds).filter(function (c) { return funds[c].tracks === me.tracks; }), known = peers.filter(function (c) { return num(funds[c].pct) !== null && !old(funds[c]); });
    out.not_known = peers.length - known.length;
    var rest = out.not_known ? ' ' + out.not_known + ' other fund' + (out.not_known > 1 ? 's' : '') + ' on this index ' + (out.not_known > 1 ? 'have' : 'has') + ' no TER in the data and ' + (out.not_known > 1 ? 'are' : 'is') + ' not compared.' : '';
    if (known.length < 2) { out.status = 'NO_PEER'; out.text = 'Nothing to compare: no other direct plan on ' + me.tracks + ' has a TER in the data.' + rest; return out; }
    var best = known.reduce(function (m, c) { return num(funds[c].pct) < num(funds[m].pct) ? c : m; }, known[0]);
    out.best_code = best; out.best_pct = num(funds[best].pct); out.gap_pct = round4(out.ter_pct - out.best_pct);
    if (out.gap_pct <= 0) {
      out.status = 'LOWEST'; out.gap_pct = 0; out.yearly_inr = 0;
      out.text = 'TER ' + out.ter_pct + '%: the lowest of the ' + known.length + ' direct plans on ' + me.tracks + ' with a known TER. Nothing extra.' + rest; return out;
    }
    out.status = 'OK'; out.yearly_inr = round2(v * out.gap_pct / 100);
    out.text = '(' + out.ter_pct + '% - ' + out.best_pct + '%) x Rs ' + round2(v).toFixed(2) + ' = Rs ' + out.yearly_inr.toFixed(2) + ' a year. Lowest: ' + (funds[best].name || 'scheme ' + best) + '.' + rest;
    var g = num(growthPct);
    if (g !== null) {
      var over = function (n) { return round2(v * Math.pow(1 + g / 100, n) - v * Math.pow((1 + g / 100) * (1 - out.gap_pct / 100), n)); };
      out.ten_inr = over(10); out.twenty_inr = over(20);
      out.long_text = 'With ' + g + '% growth a year - your own assumption, not a forecast - and no new money.';
    }
    return out;
  }

  /* ---------- Batch I (G270, D143): the decision journal ----------
   * What Jay did with a row of Today's list (taken / skipped / changed + a reason). It lives in the tab and in the CSV file he
   * saves himself: never in the browser's memory (D194 allows two other things only), no request, and no rule, rank or ticket reads it. */
  var JOURNAL_COLUMNS = ['list_date', 'symbol', 'action', 'decision', 'reason', 'list_close', 'close_date', 'saved_ist'], JOURNAL_NEEDED = 4;
  var JOURNAL_ACTIONS = ['BUY', 'WATCH', 'EXPERT', 'SELL', 'TRIM', 'HELD_WATCH'], JOURNAL_DECISIONS = ['taken', 'skipped', 'changed'], JOURNAL_REASON_MAX = 200;
  function journalKey(e) { return e.list_date + '|' + e.symbol + '|' + e.action; }
  function journalReason(text) { return String(text === null || text === undefined ? '' : text).replace(/\s+/g, ' ').trim().slice(0, JOURNAL_REASON_MAX).trim(); }
  function journalSort(list) { return list.slice().sort(function (a, b) { return cmpStr(a.list_date, b.list_date) || JOURNAL_ACTIONS.indexOf(a.action) - JOURNAL_ACTIONS.indexOf(b.action) || cmpStr(a.symbol, b.symbol); }); }
  function journalCsv(entries) {
    return [JOURNAL_COLUMNS.join(',')].concat(journalSort(entries || []).map(function (e) {
      return JOURNAL_COLUMNS.map(function (k) {
        var t = e[k] === null || e[k] === undefined ? '' : String(e[k]);
        return csvCell(k === 'reason' && /^[=+\-@]/.test(t) ? ' ' + t : t);       // a spreadsheet reads a leading = + - @ as a formula
      }).join(',');
    })).join('\n') + '\n';
  }
  // -> {entries, errors}: a line that cannot be read is named, never guessed; a second line for the same row replaces the first.
  function parseJournalCsv(text, today) {
    var t = csvRows(text), out = { entries: [], errors: [] }, at = {};
    if (t.errors.length) { out.errors = t.errors; return out; }
    if (!t.rows.length) { out.errors.push('EMPTY_FILE'); return out; }
    var head = t.rows[0].cells.map(function (h) { return h.toLowerCase(); }), missing = JOURNAL_COLUMNS.slice(0, JOURNAL_NEEDED).filter(function (c) { return head.indexOf(c) < 0; });
    if (missing.length) { out.errors.push('MISSING_COLUMNS:' + missing.join(',')); return out; }
    t.rows.slice(1).forEach(function (line) {
      var r = {}, bad = [];
      head.forEach(function (h, j) { r[h] = line.cells[j] || ''; });
      var e = { list_date: r.list_date, symbol: r.symbol.toUpperCase(), action: r.action.toUpperCase(), decision: r.decision.toLowerCase(), reason: journalReason(r.reason),
        list_close: r.list_close ? csvNumber(r.list_close) : null, close_date: r.close_date || null, saved_ist: r.saved_ist || null };
      if (!isDate(e.list_date) || (isDate(today) && e.list_date > addDays(today, 5))) bad.push('list_date');      // an evening list is for the next session
      if (!SYMBOL_RE.test(e.symbol)) bad.push('symbol');
      if (JOURNAL_ACTIONS.indexOf(e.action) < 0) bad.push('action');
      if (JOURNAL_DECISIONS.indexOf(e.decision) < 0) bad.push('decision');
      if (r.list_close && (e.list_close === null || e.list_close <= 0)) bad.push('list_close');
      if (e.close_date && !isDate(e.close_date)) bad.push('close_date');
      if (bad.length) { out.errors.push('LINE_' + line.line + '_INVALID:' + bad.join(',')); return; }
      var k = journalKey(e);
      if (at[k] !== undefined) { out.entries[at[k]] = e; out.errors.push('LINE_' + line.line + '_REPLACES_AN_EARLIER_LINE'); } else { at[k] = out.entries.length; out.entries.push(e); }
    });
    return out;
  }
  function mergeJournal(inTab, fromFile) {
    var have = {}, added = 0, kept = 0, all = (inTab || []).slice();
    all.forEach(function (e) { have[journalKey(e)] = true; });
    (fromFile || []).forEach(function (e) { if (have[journalKey(e)]) kept++; else { have[journalKey(e)] = true; all.push(e); added++; } });
    return { entries: all, added: added, kept: kept };
  }
  // Each decision against the published closes (data/price_history.json, split-adjusted): from the close of the list's own day (the
  // first close after the decision; without a bar that day, the next one) to the latest close. The move before you could act is
  // not credited. Group averages are plain averages of the rows with a move. rowOf(symbol) = its latest.json row, for the
  // "check by hand" test of the cost cards (basisAlerts).
  function journalOutcome(entries, history, rowOf) {
    var dates = (history && history.dates) || [], groups = [];
    var rows = (entries || []).map(function (e) {
      var o = { entry: e, status: 'WAIT', start_date: null, start_close: null, end_date: null, end_close: null, move_pct: null };
      var c = history && history.closes && Object.prototype.hasOwnProperty.call(history.closes, e.symbol) ? history.closes[e.symbol] : null;
      if (!c) { o.status = 'NOT_IN_FILE'; return o; }
      if (!dates.length || e.list_date < dates[0]) { o.status = 'TOO_OLD'; return o; }
      var i = 0, j = dates.length - 1;
      while (i < dates.length && (dates[i] < e.list_date || num(c[i]) === null)) i++;
      while (j >= 0 && num(c[j]) === null) j--;
      if (i >= j) return o;                                                   // the list day's close, or a later one, is not there yet
      if (basisAlerts({ type: 'STOCK', id: e.symbol, buy_date: dates[i] }, rowOf ? rowOf(e.symbol) : null).length) { o.status = 'CHECK_BY_HAND'; return o; }
      o.status = 'OK'; o.start_date = dates[i]; o.start_close = num(c[i]); o.end_date = dates[j]; o.end_close = num(c[j]);
      o.move_pct = round2((o.end_close / o.start_close - 1) * 100);
      return o;
    });
    JOURNAL_ACTIONS.forEach(function (a) { JOURNAL_DECISIONS.forEach(function (d) {
      var mine = rows.filter(function (x) { return x.entry.action === a && x.entry.decision === d; }), ok = mine.filter(function (x) { return x.status === 'OK'; });
      if (!mine.length) return;
      var g = { action: a, decision: d, count: mine.length, priced: ok.length, up: ok.filter(function (x) { return x.move_pct > 0; }).length,
        avg_move_pct: ok.length ? round2(ok.reduce(function (s, x) { return s + (x.end_close / x.start_close - 1) * 100; }, 0) / ok.length) : null };
      groups.push(g);
    }); });
    return { rows: rows, groups: groups, last_close: dates.length ? dates[dates.length - 1] : null };
  }

  /* ---------- UI-1 (D189-D193, G363-G367): the plain words of the four simple screens ----------
   * Words only. No rule is worked out here: the verdict and the codes behind it come from holdingVerdict() above, the
   * numbers from stopDistance / portfolioTotals / latest.json, and every limit from latest.json sell_rules (never typed).
   * A number that is missing is left out or named as missing, never filled in. None of these texts holds a rule code. */
  var VERDICT_WORDS = { SELL: 'Sell', TRIM: 'Sell some', WATCH: 'Wait', BUY: 'Buy', HOLD: 'Keep', NOT_RATED: 'Fund' };
  function verdictWord(v) { return VERDICT_WORDS[v] || 'Wait'; }
  // D193: "Buy" has one meaning. The label of a ranked stock is a zone, the side of an algo rule is a signal.
  var ZONE_WORDS = { BUY: 'Buy zone', HOLD: 'Hold zone', AVOID: 'Outside the zones', INSUFFICIENT_DATA: 'Not enough data' };
  function zoneWord(decision) { return ZONE_WORDS[decision] || 'No label'; }
  var SIGNAL_WORDS = { BUY: 'Entry signal', EXIT: 'Exit signal', SELL: 'Exit signal' };
  function signalWord(side) { return SIGNAL_WORDS[side] || 'Signal'; }
  var FLAG_WORDS = { auditor_resignation: 'the auditor resigned', debt_default_or_downgrade: 'missed debt payment or rating cut', fraud_or_forensic: 'fraud or a forensic audit',
    guidance_cut: 'the company lowered its own forecast', insolvency_or_nclt: 'insolvency case', plant_shutdown_or_major_accident: 'plant shut down or major accident',
    pledge_increase: 'the owners pledged more of their shares', promoter_exit_or_large_sale: 'the owners sold a large part', qualified_audit_opinion: 'the auditor has doubts about the accounts',
    sebi_or_regulator_order: 'order from SEBI or another regulator' };
  function flagWords(types) {
    var out = [];
    (types || []).forEach(function (t) { var w = FLAG_WORDS[t] || String(t || '').replace(/_/g, ' ').toLowerCase(); if (w && out.indexOf(w) < 0) out.push(w); });
    return out.join(', ');
  }
  var MONTH_WORDS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function plainDate(d) { if (!isDate(d)) return 'an unknown date'; var p = parseDate(d); return p.d + ' ' + MONTH_WORDS[p.m - 1] + ' ' + p.y; }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
  // A percentage without decimals; one or two decimals only when the short form would look as if the limit is not passed.
  function plainPct(x, limit) {
    var n = num(x), l = num(limit);
    if (n === null) return null;
    n = Math.abs(n);
    var s = Math.round(n);
    if (l !== null && n > l && s <= l) { s = Math.round(n * 10) / 10; if (s <= l) return 'Just over ' + round2(l) + '%'; }
    return s + '%';
  }
  function limitText(limit) { return num(limit) === null ? '' : ' Your limit is ' + round2(num(limit)) + '%.'; }
  function rankText(rank) { return num(rank) === null ? null : 'Number ' + num(rank) + ' in the list'; }

  // One sentence per alert code. f = the numbers of this holding (see plainFacts in app.js), r = latest.json sell_rules.
  function plainPart(code, f, r) {
    f = f || {}; r = r || {};
    var p, hold = num(r.hold_rank), flags;
    switch (code) {
      case 'RED_FLAG_CONFIRMED': flags = flagWords(f.flags_confirmed); return 'Bad news, confirmed' + (flags ? ': ' + flags : '') + '. Your rule is to sell.';
      case 'STOP_LOSS_ENTRY': p = plainPct(f.below_entry_pct, r.stop_loss_from_entry_pct);
        return (p === null ? 'It fell too far below your buying price.' : p + ' below your buying price' + (f.entry_adjusted ? ', dividends counted' : '') + '.') + limitText(r.stop_loss_from_entry_pct);
      case 'STOP_LOSS_TRAIL': p = plainPct(f.below_high_pct, r.stop_loss_from_high_pct);
        return (p === null ? 'It fell too far below its highest price.' : (f.high_partial ? 'At least ' : '') + p + ' below its highest price.') + limitText(r.stop_loss_from_high_pct);
      case 'TRIM': p = plainPct(f.weight_pct, r.trim_above_weight_pct);
        return (p === null ? 'Too much of your money is in this one stock.' : p + ' of your money is in this one stock.') + limitText(r.trim_above_weight_pct);
      // P12-2 (D250): the rank and the date of the check; today's place when it is good again
      case 'RANK_EXIT': return (rankText(isDate(f.check_date) ? f.check_rank : f.rank) || 'It no longer has a place in the list') + ' at the weekly check' + (isDate(f.check_date) ? ' of ' + plainDate(f.check_date) : '') + '.' + (hold === null ? '' : ' Your limit is number ' + hold + '.') +
        (isDate(f.check_date) && f.check_kept && hold !== null && num(f.rank) !== null && num(f.rank) <= hold ? ' Today it is number ' + num(f.rank) + '; the sell stays until the next weekly check.' : '');
      case 'ALGO_EXIT': return 'The algo rule you bought it on now says exit.';
      case 'ALGO_STOPPED': return 'The algo rule you bought it on has hit its stop price.';
      case 'ALGO_TARGET_HIT': return 'The algo rule you bought it on has reached its target.';
      case 'ALGO_EXITED': return 'The algo rule you bought it on has ended.';
      case 'ALGO_EXPIRED': return 'The time of the algo rule you bought it on is over.';
      case 'RED_FLAG_SUSPECTED': flags = flagWords(f.flags_suspected); return 'Possible bad news, not proven' + (flags ? ': ' + flags : '') + '. Read it before you decide.';
      case 'PRICE_MISSING': return 'No price for it in today\'s data.';
      case 'NOT_IN_MODEL_DATA': return 'It is not in the list of stocks this site follows.';
      case 'NEEDS_DATA': return 'Some of its figures are missing, so it has no place in the list.';
      case 'COST_BASIS_CHECK': return 'A split or bonus may be missing in your file, so your buying price may be wrong.' + (isDate(f.load_from) ? ' Load a file dated ' + plainDate(f.load_from) + ' or later.' : '');
      case 'FILE_BEFORE_PRICES': return 'Your file is older than the prices of this stock. Load a newer one, then it can be checked.';
      case 'DEMERGER_CHECK': return 'The company was split up, so its old and new prices cannot be compared.';
      case 'PRICE_JUMP_CHECK': return f.outside ? 'Its price jumped, and nobody gives a number for the reason: a split-up of the company, a bonus or a rights issue. Compare your buying price in your broker app.' :
        'Its price jumped without a known reason: a split or bonus may be missing.';
      case 'CASH_EVENT_CHECK': return 'It paid a dividend or gave rights of an unknown amount, so its price fall cannot be judged.';
      case 'RANK_EXIT_PENDING': return (rankText(f.rank) || 'No place in the list') + ' today' + (hold === null ? '.' : '; your limit is number ' + hold + '.') + ' It counts only at the weekly check.';
      case 'RANK_EXIT_DELAYED_FOR_LTCG': return (rankText(isDate(f.check_date) ? f.check_rank : f.rank) || 'No place in the list') + (f.check_kept ? ' at the weekly check of ' + plainDate(f.check_date) : '') + (hold === null ? '' : '; your limit is number ' + hold) +
        (f.check_kept && num(f.days_to_long_term) === null ? '. The lower tax counts now; the next weekly check decides.' : '. The sale waits' + (num(f.days_to_long_term) === null ? '' : ' ' + plural(num(f.days_to_long_term), 'day', 'days')) + ' for the lower tax.');
      case 'RANK_EXIT_ASK_DATE': return (rankText(f.check_rank) || 'No place in the list') + ' at the weekly check' + (isDate(f.check_date) ? ' of ' + plainDate(f.check_date) : '') + (num(f.rank) === null ? '' : ', number ' + num(f.rank) + ' today') +
        '. When did you buy it? Your file has no buying date: bought by that day = sell, bought later = keep.';
      case 'TRIM_BELOW_ONE_SHARE': return 'More than your limit is in this one stock, but the part to sell is less than one share.';
      case 'TRIM_BELOW_MIN_ORDER': return 'A little more than your limit is in this one stock. The part to sell is too small for an order.';
      case 'TRIM_NOT_CHECKED': return 'A lot of your money may be in this one stock, but some rows of your file are not loaded yet: check by hand.';
      case 'SURVEILLANCE_SERIES_OUTSIDE': return 'NSE keeps this stock under special watch.';
      case 'NEWS_NEGATIVE': return 'Bad news in the papers. A reason to look, not to sell.';
      case 'TRIAGE_REVIEW': p = plainPct(f.pnl_pct); return (p === null ? 'A large loss.' : 'You are ' + p + ' down on it.') + ' Worth a second look; no sell rule has fired.';
      case 'ALGO_EXIT_NOT_CHECKED': return 'Its algo exit rule could not be checked.';
      default: return /^ALGO_/.test(String(code)) ? 'An algo signal says exit, but you did not buy it on that signal.' : 'One of the checks needs a look.';
    }
  }
  // The one reason on the row: the most serious alert that holdingVerdict() counted (its basis), in this order.
  var PLAIN_ORDER = ['RED_FLAG_CONFIRMED', 'STOP_LOSS_ENTRY', 'STOP_LOSS_TRAIL', 'RANK_EXIT', 'ALGO_EXIT', 'ALGO_STOPPED', 'ALGO_TARGET_HIT', 'ALGO_EXITED', 'ALGO_EXPIRED', 'TRIM',
    'RED_FLAG_SUSPECTED', 'PRICE_MISSING', 'NOT_IN_MODEL_DATA', 'PRICE_JUMP_CHECK', 'COST_BASIS_CHECK', 'FILE_BEFORE_PRICES', 'DEMERGER_CHECK', 'CASH_EVENT_CHECK', 'NEEDS_DATA', 'RANK_EXIT_ASK_DATE', 'RANK_EXIT_DELAYED_FOR_LTCG', 'RANK_EXIT_PENDING',
    'TRIM_NOT_CHECKED', 'TRIM_BELOW_ONE_SHARE', 'TRIM_BELOW_MIN_ORDER', 'NEWS_NEGATIVE', 'SURVEILLANCE_SERIES_OUTSIDE', 'TRIAGE_REVIEW', 'ALGO_EXIT_NOT_CHECKED'];
  // Last audit 1 (LA12-4): an algo code behind a Sell belongs to a row he marked; behind a Wait it is a signal he did not buy on (the same
  // codes, algo_position false). Then it comes last and has the words of that case (ALGO_NOT_YOURS).
  function plainLead(v) {
    var b = (v && v.basis) || [], his = !!v && v.verdict === 'SELL', note = function (c) { return !his && ALGO_SELL_CODES[c] === 1; };
    var lead = PLAIN_ORDER.filter(function (c) { return b.indexOf(c) >= 0 && !note(c); })[0] || b.filter(function (c) { return !note(c); })[0];
    return lead || (b.length ? 'ALGO_NOT_YOURS' : null);
  }
  function plainReason(v, f, r) {
    if (!v || v.verdict === 'NOT_RATED') return 'A fund: the stock rules do not apply to it.';
    var lead = plainLead(v);
    if (lead) return plainPart(lead, f, r);
    // D197: on today's Buy list the one reason is the sentence about the room (f.room = roomInStock, the same one for every lot)
    var room = f && f.room;
    if (room && room.state && room.state !== 'NOT_ON_LIST') return (room.state === 'NO_BOX' ? 'On today\'s Buy list. ' : '') + room.text;
    return 'No sell rule has fired.' + (f && f.outside ? ' Only its price was checked: it is not among the stocks I rank.' : f && rankText(f.rank) ? ' ' + rankText(f.rank) + '.' : '');
  }
  // D192: what a stock could not be checked for. 'ALL' = a data alert stands on it and no rule asks for a sale; 'PART' = only the
  // fall from the highest price is unknown; null = checked. A Sell is on the page already, so it is never listed here; a Sell some can be 'PART':
  // the stop from the highest price would ask for the whole holding (LA12-6, D259 (4)).
  function uncheckedState(v, f) {
    if (!v || v.verdict === 'SELL' || v.verdict === 'NOT_RATED') return null;
    if (v.verdict !== 'TRIM' && (v.codes || []).some(function (c) { return DATA_CODES[c]; })) return 'ALL';
    return f && f.trail_checked === false ? 'PART' : null;
  }
  // One entry per stock or fund: its lots together, the most serious verdict first (the verdict of each lot is not changed).
  // rows: [{ id, type, verdict, ... }] in any order -> [{ id, type, verdict, lead, rows, same }], same = the lots with that verdict.
  var PLAIN_VERDICT_ORDER = { SELL: 0, TRIM: 1, WATCH: 2, BUY: 3, HOLD: 4, NOT_RATED: 5 };
  function groupHoldings(rows) {
    var by = {}, out = [];
    (rows || []).forEach(function (x) {
      var k = x.type + '|' + x.id;
      if (!by[k]) { by[k] = { id: x.id, type: x.type, rows: [] }; out.push(by[k]); }
      by[k].rows.push(x);
    });
    out.forEach(function (g) {
      g.lead = g.rows.slice().sort(function (a, b) { return PLAIN_VERDICT_ORDER[a.verdict] - PLAIN_VERDICT_ORDER[b.verdict]; })[0];
      g.verdict = g.lead.verdict;
      g.same = g.rows.filter(function (x) { return x.verdict === g.verdict; }).length;
    });
    return out.map(function (g, i) { return { g: g, i: i }; }).sort(function (a, b) { return PLAIN_VERDICT_ORDER[a.g.verdict] - PLAIN_VERDICT_ORDER[b.g.verdict] || a.i - b.i; }).map(function (x) { return x.g; });
  }

  // The first sentence of Today. o: { real (false = no real file, the page shows SAMPLE), list, status, buys, codes (every no-new-buys
  // reason), blocked (the list itself is BLOCKED), closed (marketClosed below), news, run_missing, loaded (a holdings file is in the tab), stocks,
  // need, unchecked, part (stocks checked only in part), unread (rows of the file that are not loaded), unread_stocks (those of them that are no
  // fund), asof }. Returns { text, state }: the text is true in every state, also without a file. Last Audit 1: it never speaks well of a
  // stock nobody looked at (LA11-3) or whose fall from its highest price is not known (LA10-3).
  function todaySentence(o) {
    o = o || {};
    var codes = o.codes || [], has = function (c) { return codes.indexOf(c) >= 0; }, s, state = 'NONE', n = num(o.buys) || 0;
    if (!o.list) { s = 'There is no Buy list today.'; state = 'NO_LIST'; }
    else if (has('STALE_DATA')) { s = 'This list is old, so nothing to buy.'; state = 'STALE'; }
    else if (has('PAUSED')) { s = 'Buying is paused, so nothing to buy.'; state = 'PAUSED'; }
    else if (has('REGIME_RISK_OFF')) { s = 'The market light is red, so nothing to buy.'; state = 'RED'; }
    else if (has('REGIME_UNKNOWN')) { s = 'The market light is not known, so nothing to buy.'; state = 'BLOCKED'; }
    else if (codes.length || o.blocked) { s = 'A check failed, so nothing to buy today.'; state = 'BLOCKED'; }
    else if (o.closed) { s = 'The market has closed, so do not buy from this list any more. A new one comes before the next market day.'; state = 'CLOSED'; }
    else {
      state = n ? 'BUY' : 'NONE';
      s = n ? plural(n, 'stock', 'stocks') + ' to buy' : 'Nothing to buy';
      if (o.status !== 'FINAL') { s += ' so far: this is the early list, before the morning check.'; state += '_EARLY'; }
      else if (o.news === 'MISSING' || o.run_missing) { s += ' today, but the papers were not read.'; state += '_NO_NEWS'; }
      else s += n ? '.' : ' today.';
    }
    if (o.real === false) s = 'The real data did not load: this is a made-up sample.';
    var unread = num(o.unread) || 0, lost = num(o.unread_stocks), stocks = num(o.stocks) || 0, all = num(o.unchecked) || 0, part = num(o.part) || 0, own;
    if (lost === null) lost = unread;
    var old = o.real !== false && has('STALE_DATA') && isDate(o.asof) ? 'On the prices of ' + plainDate(o.asof) + ', ' : '', mine = stocks + lost;
    if (!o.loaded) own = unread ? 'Your file was read, but not one of its rows is loaded: see below.' : 'Load your holdings file to see which of your stocks need you.';
    else if (o.need > 0) own = old + o.need + ' of your stocks ' + (o.need === 1 ? 'needs' : 'need') + ' you.';
    else if (!mine) own = 'Your file holds no stocks, only funds.';
    else if (stocks - all <= 0) own = mine === 1 ? 'Your stock could not be checked.' : 'None of your ' + mine + ' stocks could be checked.';
    else own = (old ? old + 'none' : 'None') + (all + lost ? ' of the stocks I could check needs you' : ' of your stocks needs you') + (part ? ', but ' + plural(part, 'was', 'were') + ' checked only in part.' : '.');
    return { text: s + ' ' + own, state: state };
  }
  /* Last Audit 1, LA11-11: the session this list was made for is over (15:30 IST), and no newer list is there. From then on nothing is bought
   * from it: its prices are of the day before. nowIst = 'YYYY-MM-DDTHH:MM...'. */
  var MARKET_CLOSE = '15:30';
  function marketClosed(latest, nowIst) {
    var vf = latest && latest.actions_valid_from, c = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(nowIst || ''));
    return !!(c && vf && vf.session_date === c[1] && c[2] >= MARKET_CLOSE);
  }
  function marketLight(regime) {
    var s = regime && regime.state;
    if (s === 'RISK_ON') return { colour: 'green', text: 'Market light: green. The Nifty 50 is above its 200-day average.' };
    if (s === 'RISK_OFF') return { colour: 'red', text: 'Market light: red. The Nifty 50 is below its 200-day average: buy nothing new, keep what you have.' };
    return { colour: 'unknown', text: 'Market light: not known today: buy nothing new, keep what you have.' };
  }
  // AB5-3 in plain words, from the data: h = todays_list.honesty.rank_model, sw = latest.json switch_on.
  function modelTestLine(h, sw) {
    var met = switchOnGate(sw).met, v = h && h.available === true && typeof h.verdict === 'string' ? h.verdict.toUpperCase() : null;
    if (v === 'FAIL') return { state: 'NOT_PASSED', met: met, text: 'The model has not passed its test. Its picks are practice with pretend money only.' };
    if (v === 'PASS') return met ? { state: 'PASSED', met: true, text: 'The model has passed its test and all three start checks.' }
      : { state: 'PASSED_NOT_STARTED', met: false, text: 'The model has passed its test on old prices, but not all of its start checks. Pretend money only.' };
    return { state: 'UNKNOWN', met: met, text: 'No clear test result of the model in today\'s data. Treat it as not passed: pretend money only.' };
  }
  function practiceText(test) {
    return test && test.met ? '' : test && test.state === 'PASSED_NOT_STARTED' ? 'Practice only: the model has not passed all of its start checks yet.' : 'Practice only: the model has not passed its test yet.';
  }
  // ---------- BL-2 (D195, D196): the daily Buy list in plain words ----------
  function isNewRow(r) { return !!r && r.is_new === true; }
  function newMarkNote(t) {
    if (!t || !t.previous_list || t.previous_list.state === 'OK') return '';
    return String(t.previous_list.note || 'No New marks today.').replace(/\d{4}-\d{2}-\d{2}/g, function (d) { return isDate(d) ? plainDate(d) : d; });
  }
  function shortPct(x) { return num(x) === null ? null : (Math.round(Math.abs(num(x)) * 10) / 10) + '%'; }
  // D196: the reasons of a "not good enough" stock, one plain sentence for every point that took the Buy away (none is left out).
  function notGoodReasons(r) {
    var l = r && Array.isArray(r.not_good_enough) ? r.not_good_enough : [];
    return l.filter(function (x) { return x && typeof x === 'object'; }).map(function (x) {
      var n = num(x.number), p = shortPct(n);
      switch (x.code) {
        case 'RESULTS_SOON': return n === null ? 'Results or a board meeting come soon.' : n === 0 ? 'Results or a board meeting on the day of this price: the price may answer only on the next trading day.' : 'Results or a board meeting in ' + plural(n, 'trading day', 'trading days') + '.';
        case 'STRETCHED': return p === null ? 'Its price has run far ahead of its 50-day average.' : 'Its price has run far ahead: ' + p + ' above its 50-day average.';
        case 'HIGH_VOLATILITY': return 'Its price swings more than most' + (p === null ? '.' : ': about ' + p + ' a day.');
        case 'NEGATIVE_NEWS': return /not trusted/.test(String(x.source || '')) ? 'Bad news in the papers, but today\'s papers could not be trusted.' : 'Bad news in the papers.';
        case 'SECTOR_AGAINST': return 'Its sector is falling.';
        case 'MOMENTUM_ONLY': return /mcapital|company figures/.test(String(x.source)) ? 'Its company figures are weaker than those of half the stocks: only its price rise put it here.' : 'It is in none of NSE\'s quality lists: only its price rise put it here.';
        default: return 'One of the checks speaks against it.';
      }
    });
  }
  // D198 (3): a check that could not be made does not take a Buy away; it is named when the stock is opened. '' = every check was made.
  var CHECK_WORDS = { EXPERT_SELL: 'if an expert says sell', RESULTS_SOON: 'if results or a board meeting come soon', STRETCHED: 'if its price has run far ahead', HIGH_VOLATILITY: 'if its price swings more than most',
    REGIME_NEAR: 'if the market is near its line', NEGATIVE_NEWS: 'if the papers have bad news on it', SECTOR_AGAINST: 'if its sector is falling', SECTOR_CROWDED: 'if many Buy names are in its sector', MOMENTUM_ONLY: 'if its quality is good enough',
    ALGO_EXIT: 'if a trading rule says sell' };
  // Last audit 1 (LA02-5): a check made without every paper (partly_checked) has a sentence of its own that names the papers.
  function notCheckedText(skipped) {
    var all = (Array.isArray(skipped) ? skipped : []).filter(function (k) { return k && k.code; }), part = all.filter(function (k) { return k.partly_checked === true; });
    var words = function (l) { var w = l.map(function (k) { return CHECK_WORDS[k.code] || 'one more check'; }); return (w.length > 1 ? w.slice(0, -1).join(', ') + ', and ' + w[w.length - 1] : w[0]) + '.'; };
    var none = all.filter(function (k) { return k.partly_checked !== true; }), why = part.length ? /^checked only in part: ([^;]+);/.exec(String(part[0].reason || '')) : null;
    return [none.length ? 'Not checked today: ' + words(none) : '', part.length ? 'Checked only in part today' + (why ? ' (' + why[1] + ')' : '') + ': ' + words(part) : ''].filter(Boolean).join(' ');
  }
  // D197: "To buy" = the BUY rows of stocks he does not own, and of owned stocks whose own verdict is BUY. own = {symbol: verdict of
  // the stock}. A stock with Sell, Sell some, Wait or Keep stands in his own part with its own word and reason. A new list object.
  function toBuyList(t, own) {
    if (!t || typeof t !== 'object') return t;
    return Object.assign({}, t, { buy: (Array.isArray(t.buy) ? t.buy : []).filter(function (r) { return !r || !own || !own[r.symbol] || own[r.symbol] === 'BUY'; }) });
  }
  // Why a candidate waits: the first code with plain words.
  var WAIT_WORDS = [['RED_FLAG_CONFIRMED', 'Bad news, confirmed.'], ['RED_FLAG_SUSPECTED', 'Possible bad news, not proven.'], ['NEWS_VETO_REVIEW_REQUIRED', 'Possible bad news, not proven.'],
    ['ALGO_EXIT_ACTIVE', 'An exit signal is on it.'], ['SURVEILLANCE_SERIES', 'NSE keeps it under special watch.'], ['PRICE_MOVED_TOO_FAR', 'Its price has moved too far since the list was made.'],
    ['LIQUIDITY_BOTTOM_10PCT', 'Too little of it is traded.'], ['BELOW_TRADING_LIMIT', 'Too little of it is traded.'], ['LIQUIDITY_DATA_MISSING', 'How much of it is traded is not known.'], ['BELOW_OWN_EMA200', 'Its price is below its own 200-day average.'],
    ['DEMERGER_UNADJUSTED_REVIEW', 'The company was split up, so its old prices do not compare.'], ['CA_RESIDUAL_REVIEW', 'Its price history has a jump that is not explained.'], ['UNIVERSE_REMOVED_PENDING_REVIEW', 'It has left the Nifty 500.'],
    ['NOT_IN_UNIVERSE', 'It is not in the list of stocks this site follows.'], ['INSUFFICIENT_DATA', 'Some of its figures are missing.'], ['PLEDGE_GATE', 'The owners pledged more of their shares.'], ['QUANT_NOT_BUY', 'Not strong enough for the buy zone.'],
    ['STALE_DATA', 'This list is old.'], ['PAUSED', 'Buying is paused.'], ['REGIME_RISK_OFF', 'The market light is red.'], ['REGIME_UNKNOWN', 'The market light is not known.'], ['RED_FLAG_CHECK_INCOMPLETE', 'The bad-news check is not complete.']];
  function waitReason(r) {
    var b = ((r && r.blocked_by) || []).map(String), hit = WAIT_WORDS.filter(function (w) { return b.indexOf(w[0]) >= 0; })[0];
    return hit ? hit[1] : 'A check of its data failed.';
  }
  // NOT_GOOD = every rule passed, but a point against it (D196) | NOT_YET = stopped by a rule | NO_BUYS = only by a reason that stops
  // every buy today (dayCodes).
  function waitGroup(r, dayCodes) {
    if (r && Array.isArray(r.not_good_enough) && r.not_good_enough.length) return 'NOT_GOOD';
    var all = ((r && r.blocked_by) || []).map(String), day = (dayCodes || []).map(String), own = all.filter(function (c) { return day.indexOf(c) < 0; });
    return own.length || !all.length ? 'NOT_YET' : 'NO_BUYS';
  }
  // "better than 96% of the stocks" from a percentile rank (0 to 1); null when it is not in the data
  function betterThan(pct) { var p = num(pct); return p === null || p < 0 || p > 1 ? null : p >= 1 ? 'all other stocks' : Math.floor(p * 100 + 1e-9) + '% of the stocks'; }
  function strengthText(q, m) {
    var a = betterThan(q), b = betterThan(m);
    return [a ? 'Quality: better than ' + a + '.' : 'Quality: not in the data.', b ? 'Price rise: stronger than ' + b + '.' : 'Price rise: not in the data.'];
  }
  // Batch 7 (D237): the own quality score in plain words, [name, value, its place among all companies]. [] = the file has no such score.
  function qualityFacts(c) {
    var p = c && c.quality_parts;
    if (!p || num(c.quality_score) === null) return [];
    function place(a) { return Array.isArray(a) && num(a[1]) !== null ? 'mark ' + num(a[1]) + ' of 100' : ''; }
    function rupees(a) { var v = num(a && a[0]); return v === null ? 'no equity left' : v < 0 ? 'a loss of Rs ' + (-v).toFixed(1) : 'Rs ' + v.toFixed(1); }
    var out = [['Quality score', Math.round(num(c.quality_score) * 100) + ' of 100', isDate(c.quality_asof) ? 'last full year to ' + plainDate(c.quality_asof) : ''],
      ['Profit for each Rs 100 of the owners\' money', rupees(p.profit), place(p.profit)],
      ['In its weakest year', rupees(p.weak), place(p.weak)]];
    if (p.debt) out.push(['Debt for each Rs 100 of the owners\' money', num(p.debt[0]) === null ? 'no equity left' : 'Rs ' + Math.round(num(p.debt[0]) * 100), place(p.debt)]);
    else out.push(['Debt', 'not asked', 'a bank, lender or insurer lives on other people\'s money']);
    return out;
  }
  function papersPlain(papers) {
    var p = papersSummary(papers);
    if (!p.total) return 'No news about the papers in today\'s data.';
    return p.read + ' of ' + p.total + ' papers read in full' + (p.partial ? ', ' + p.partial + ' in part' : '') + (p.not_read ? ', ' + p.not_read + ' not read' : '') + '.';
  }
  // My money: r = ownMoneyReturn(...)
  function earnLine(r) {
    if (!r || !r.ok || num(r.rate_pct) === null) {
      return r && r.reason === 'TOO_SHORT' ? 'Your yearly return cannot be worked out yet: your first buy is less than ' + OWN_MONEY_MIN_DAYS + ' days old.' :
        r && r.reason === 'NO_LOT_TO_COUNT' ? 'Your yearly return cannot be worked out: no holding has both a buying date and a price.' : 'Your yearly return cannot be worked out today.';
    }
    var say = function (x) { return round2(Math.abs(x)).toFixed(1) + '%'; };
    var a = (r.rate_pct < 0 ? 'You lose ' : 'You earn ') + say(r.rate_pct) + ' a year.', x = r.index;
    var out = (r.left_out || []).length, note = (r.under_a_year ? ' Your first buy is less than a year old, so this stretches a short time to a whole year.' : '') + (out ? ' ' + plural(out, 'lot is', 'lots are') + ' not counted.' : '');
    if (!x || !x.ok) return a + ' The Nifty 50 figure to compare it with is missing today.' + note;
    return a + ' The same money in Nifty 50 would ' + (x.rate_pct < 0 ? 'lose ' : 'earn ') + say(x.rate_pct) + '.' + note;
  }
  // goals: [{ ok, meets_compound }] one per holding (afterCostCheck)
  function goalLine(goals) {
    var g = goals || [], ok = g.filter(function (x) { return x && x.ok; }), out = g.length - ok.length;
    if (!ok.length) return 'Your ' + GOAL_DAILY_PCT + '% a day goal cannot be checked on any holding.';
    return ok.filter(function (x) { return x.meets_compound; }).length + ' of ' + g.length + ' holdings meet your ' + GOAL_DAILY_PCT + '% a day goal.' + (out ? ' ' + out + ' could not be checked.' : '');
  }
  // Check a stock: one answer from the ranking zone. It never says Buy (D193): a zone is not a decision.
  function stockAnswer(row) {
    if (!row) return { zone: 'NOT_LISTED', word: 'Not in the list.', text: 'This site does not follow this stock, so it cannot say if it is strong or weak.' };
    var rank = num(row.rank), place = rank === null ? '' : 'Number ' + rank + ' in the list.', held = (row.reasons || []).length > 0;
    if (row.decision === 'BUY') return { zone: 'BUY', word: 'Strong.', text: place };
    if (row.decision === 'HOLD') return { zone: 'HOLD', word: 'Fair.', text: place + (held ? ' One of its checks failed.' : '') };
    if (row.decision === 'INSUFFICIENT_DATA') {
      var p = (row.components || {}).price || {}, days = num(p.sessions), need = num(p.required);          // D217: a new company waits for a year of prices
      return { zone: 'INSUFFICIENT_DATA', word: 'Cannot say.', text: (row.missing || []).indexOf('price_history_sessions') >= 0 && days !== null && need !== null && days < need ?
        'It has too few trading days on NSE: ' + days + ' of the ' + need + ' it needs.' : 'Some of its figures are missing.' };
    }
    if (rank === null) return { zone: 'AVOID', word: 'Weak.', text: (row.reasons || []).some(function (r) { return r === 'LIQUIDITY_BOTTOM_10PCT' || r === 'BELOW_TRADING_LIMIT'; }) ? 'No place in the list: too little of it is traded.' : 'No place in the list: one of its checks failed.' };
    return { zone: 'AVOID', word: 'Weak.', text: place };
  }
  // The bad-news line of Check a stock: flags = latest.json red_flags[] of this stock, inp = checkInputs(latest, symbol).
  // o = { listed: false for a stock outside the list, named: the red_flags_unresolved[] rows that name its company } (audit 1, P11-2):
  // the engine checks no news for such a stock, so "none found" would be false.
  function badNewsLine(flags, inp, o) {
    flags = flags || []; inp = inp || {}; o = o || {};
    if (o.listed === false && !flags.length) {
      if ((o.named || []).length) flags = o.named.map(function (f) { return { type: f.type, level: 'SUSPECTED' }; });
      else return { level: 'PART', text: 'Not checked for bad news: this site checks only the stocks of its own list.' };
    }
    var of = function (lvl) { return flags.filter(function (f) { return (f.level === 'CONFIRMED') === lvl; }).map(function (f) { return f.type; }); }, w;
    if (of(true).length) { w = flagWords(of(true)); return { level: 'BAD', text: 'Bad news, confirmed' + (w ? ': ' + w : '') + '.' }; }
    if (flags.length || inp.red_flag === 'SUSPECTED') { w = flagWords(of(false)); return { level: 'CHECK', text: 'Possible bad news, not proven' + (w ? ': ' + w : '') + '. Read it before you decide.' }; }
    var gaps = [];
    if (inp.newspapers === 'PARTIAL') gaps.push('the papers were read only in part'); else if (inp.newspapers !== 'READ') gaps.push('the papers were not read');
    if (inp.red_flag_check_complete === false || (inp.official_failed || []).length) gaps.push('an official source did not answer');
    if ((inp.lookback_unread || []).length) gaps.push('stored news of an earlier day cannot be read');
    if (inp.filings !== 'OK') gaps.push('the company notices at NSE were ' + (inp.filings === 'PARTIAL' ? 'read only in part' : 'not read'));
    var tail = gaps.length ? ' But ' + (gaps.length > 1 ? gaps.slice(0, -1).join(', ') + ' and ' + gaps[gaps.length - 1] : gaps[0]) + '.' : '';
    if (inp.news === 'NEGATIVE') return { level: 'CHECK', text: 'The papers had bad news on it. No warning sign beyond that.' + tail };
    return { level: gaps.length ? 'PART' : 'CLEAR', text: 'No bad news found.' + tail };
  }
  // Find a stock by symbol or name: exact symbol first, then a symbol or word that starts with the text, then any match.
  function findStocks(list, query, max) {
    var q = String(query || '').trim().toLowerCase();
    if (!q) return [];
    return (list || []).map(function (x, i) {
      var s = String(x.symbol || '').toLowerCase(), n = String(x.name || '').toLowerCase();
      var k = s === q || n === q ? 0 : s.indexOf(q) === 0 ? 1 : n.indexOf(q) === 0 ? 2 : (' ' + n).indexOf(' ' + q) >= 0 ? 3 : (s + ' ' + n).indexOf(q) >= 0 ? 4 : 9;
      return { x: x, k: k, i: i };
    }).filter(function (h) { return h.k < 9; }).sort(function (a, b) { return a.k - b.k || a.i - b.i; }).slice(0, num(max) || 8).map(function (h) { return h.x; });
  }

  /* ---------- UI-3 (D221-D226; G391-G396): points 9 to 14 of 28 Dec 2026 ---------- */
  // Spelling distance between two words: one letter added, left out or changed, or two neighbours swapped, counts as one mistake.
  function editDistance(a, b) {
    a = String(a); b = String(b);
    var i, j, d = [];
    for (i = 0; i <= a.length; i++) { d[i] = [i]; }
    for (j = 1; j <= b.length; j++) d[0][j] = j;
    for (i = 1; i <= a.length; i++) for (j = 1; j <= b.length; j++) {
      var c = a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c);
      if (i > 1 && j > 1 && a.charAt(i - 1) === b.charAt(j - 2) && a.charAt(i - 2) === b.charAt(j - 1)) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
    return d[a.length][b.length];
  }
  // D224 (G394): names for a wrong spelling, used only when findStocks finds nothing. Every typed word must be near a word of the name or
  // the symbol: 1 mistake in a word of 4 or 5 letters, 2 in 6 to 8, 3 in a longer one; a word of 3 letters or fewer must be right, and such
  // words alone bring no guess. The nearest first, then the order of the list. Runs in the browser; nothing is sent anywhere.
  function similarStocks(list, query, max) {
    var words = String(query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.some(function (w) { return w.length >= 4; })) return [];
    var allow = function (w) { return w.length <= 3 ? 0 : w.length <= 5 ? 1 : w.length <= 8 ? 2 : 3; };
    return (list || []).map(function (x, i) {
      var toks = [String(x.symbol || '').toLowerCase()].concat(String(x.name || '').toLowerCase().split(/[^a-z0-9&]+/)).filter(Boolean), total = 0;
      for (var k = 0; k < words.length; k++) {
        var w = words[k], best = Infinity;
        for (var t = 0; t < toks.length; t++) { if (Math.abs(toks[t].length - w.length) <= allow(w)) best = Math.min(best, editDistance(w, toks[t])); }
        if (best > allow(w)) return null;
        total += best;
      }
      return { x: x, k: total, i: i };
    }).filter(Boolean).sort(function (a, b) { return a.k - b.k || a.i - b.i; }).slice(0, num(max) || 8).map(function (h) { return h.x; });
  }
  // audit 1 (P11-10): what Enter in the search opens: the stock with exactly this symbol or name, or the only one found. Several, or only
  // similar names (ELITECON is not Elecon): null, he taps one (D224). A symbol nobody in the list is near to: its own page, which says so.
  function enterStock(list, query) {
    var q = String(query || '').trim(), hits = findStocks(list, q, 8), low = q.toLowerCase();
    if (!q) return null;
    if (hits.length) return hits.length === 1 || String(hits[0].symbol || '').toLowerCase() === low || String(hits[0].name || '').toLowerCase() === low ? hits[0].symbol : null;
    return !similarStocks(list, q, 1).length && /^[A-Za-z0-9&_-]{1,20}$/.test(q) ? q.toUpperCase() : null;
  }
  // D223, D225 (G393, G395): the one small line with the date of the prices. dates = the price date of every row on the page.
  function priceDateLine(dates) {
    var d = (dates || []).filter(isDate).sort();
    if (!d.length) return 'Date of the prices: not in the data.';
    return 'Prices of ' + plainDate(d[0]) + (d[d.length - 1] !== d[0] ? ' to ' + plainDate(d[d.length - 1]) : '') + '.';
  }
  // D225 (G395): the symbol as plain text beside the name; a stock that is not in the list says so in its place.
  function symbolText(symbol, listed) { return listed && symbol ? String(symbol) : 'not present in our list'; }
  // D222 (G392): the line "Stale data - no new buys" stands on Today only (it stood on every page since D192).
  function staleLineOn(page, stale) { return page === 'today' && stale === true; }
  // D222 (G392): every holding on Today, once: those that need Jay (Sell, Sell some), those that say Buy, the rest with the largest first,
  // and those no rule could check. groups = one entry per holding: { id, type, verdict, unchecked, money: { value } }.
  function todayHoldings(groups) {
    var g = groups || [], isNeed = function (x) { return x.verdict === 'SELL' || x.verdict === 'TRIM'; };
    var left = g.filter(function (x) { return !isNeed(x) && x.verdict !== 'BUY'; });
    return { need: g.filter(isNeed), buy: g.filter(function (x) { return x.verdict === 'BUY'; }),
      rest: left.filter(function (x) { return x.unchecked !== 'ALL'; }).sort(function (a, b) { return (num((b.money || {}).value) || 0) - (num((a.money || {}).value) || 0); }),
      unchecked: left.filter(function (x) { return x.unchecked === 'ALL'; }) };
  }
  // D222 (G392): the stocks "What did the papers say?" speaks of = the stocks on Today: the holdings, then the new stocks to buy, each once.
  function todayStocks(groups, buy) {
    var out = [], seen = {};
    (groups || []).forEach(function (g) { if (g.type === 'STOCK' && !seen[g.id]) { seen[g.id] = 1; out.push({ id: g.id, name: g.name || g.id }); } });
    (buy || []).forEach(function (r) { if (r && r.symbol && !seen[r.symbol]) { seen[r.symbol] = 1; out.push({ id: r.symbol, name: r.name || r.symbol }); } });
    return out;
  }

  /* ---------- UI-2 (D194, G368): "Money for stocks" and what the site may remember ----------
   * The box is one total that Jay types: all the money he set aside for stocks, including what is already in them. It wins over
   * the amount of his profile (the planner's advice does not change). Money left = the box - what he paid for the stocks he holds
   * (heldStockCost, D129 (4)); when that is not known, the money left is not known either - never a guess. Rupees for one stock
   * are information, not an order size: no share quantity here (D198 (2)). The saving itself is done in app.js; this file only
   * checks the shape of the two entries. */
  var STOCK_SHARE_PCT = 5;                   // S9 / D21: 20 positions of 5% each; used only when latest.json sell_rules.position_weight_pct is missing
  var MONEY_RANGE = [1000, 1000000000];      // outside Rs 1,000 to Rs 100 crore a typed total is taken for a typing mistake (judgement, D83)
  function rupees(x) { return 'Rs ' + Math.floor(num(x) + 1e-6).toLocaleString('en-IN'); }
  function rupeesUp(x) { return rupees(Math.ceil(num(x) - 1e-6)); }      // what was paid is rounded up, what is left down: together they give the box
  function parseMoney(text) {
    var bad = function (why) { return { ok: false, value: null, text: why }; }, t = String(text === null || text === undefined ? '' : text).trim();
    if (!t) return { ok: true, value: null, text: '' };                                                    // an empty box is allowed
    t = t.replace(/^(?:rs\.?(?=[\s\d-])|inr\b|\u20b9)\s*/i, '').replace(/\s*\/-$/, '').trim();
    if (/^-/.test(t)) return bad('The amount cannot be below zero.');
    var n = csvNumber(t);
    if (n === null) return bad('I cannot read this amount. Write the full number in rupees, for example 3,00,000.');
    if (n === 0) return bad('The amount cannot be zero. Leave the box empty if you do not want to use it.');
    if (n < MONEY_RANGE[0]) return bad('This looks too small for a total. Write the full number in rupees, for example 3,00,000.');
    if (n > MONEY_RANGE[1]) return bad('This looks too large. Check the number of zeros.');
    return { ok: true, value: round2(n), text: '' };
  }
  // Which amount is the capital of the BUY budget: the box when it is filled, else the profile's (planner) amount.
  function stockCapital(boxInr, fromProfile) {
    var b = num(boxInr), p = fromProfile || { amount: null, why: 'no amount given' }, pa = num(p.amount);
    if (b === null || !(b > 0)) return Object.assign({}, p, { source: pa === null ? null : 'PROFILE', note: '' });
    return { amount: b, why: null, source: 'BOX', note: pa === null ? '' : 'Your profile file gives ' + rupees(pa) + ' for stocks. This box wins: ' + rupees(b) + ' is used. The Planner keeps its own advice.' };
  }
  // LA11-4: a share that only needs its symbol was read well; what he paid for it is not counted yet
  function moneyGaps(missing) {
    var names = function (l) { return l.map(function (x) { return String(x).split(': ')[0]; }).join(', '); }, of = function (k) { return missing.filter(function (x) { return unreadKind(x) === k; }); };
    var sym = of('SYMBOL'), list = of('LIST'), rest = missing.filter(function (x) { return sym.indexOf(x) < 0 && list.indexOf(x) < 0; });
    return [sym.length ? names(sym) + (sym.length === 1 ? ' still needs its NSE symbol' : ' still need their NSE symbols') : '', list.length ? names(list) + (list.length === 1 ? ' is' : ' are') + ' not loaded yet' : '', rest.length ? 'I cannot read what you paid for ' + names(rest) : ''].filter(Boolean).join(', and ');
  }
  // held = heldStockCost(...), asked = as in unreadHelp. state: EMPTY (no box) | NO_FILE | NOT_KNOWN (a row or a cost could not be read) | OVER | OK
  function moneyLeft(boxInr, held, asked) {
    var b = num(boxInr), h = held || {};
    if (b === null || !(b > 0)) return { state: 'EMPTY', left: null, paid: null, missing: [], text: 'Add your Money for stocks to see how much one stock may get.' };
    if (h.state === 'NOT_VALUED') return { state: 'NOT_KNOWN', left: null, paid: null, missing: (h.missing || []).slice(),
      text: 'Money left: not known, because ' + moneyGaps(h.missing || []) + '. ' + (unreadHelp(h.missing, asked) || 'Correct this in your file and load it again.') };
    if (h.state !== 'OK' || num(h.value) === null) return { state: 'NO_FILE', left: null, paid: null, missing: [], text: 'Money left: not known, because no holdings file is loaded.' };
    var paid = num(h.value), left = round2(b - paid);
    if (left < 0) return { state: 'OVER', left: 0, paid: paid, missing: [], text: 'Money left: Rs 0. You already paid ' + rupeesUp(paid) + ' for your stocks, ' + rupeesUp(-left) + ' more than this box says. Is the amount still right?' };
    return { state: 'OK', left: left, paid: paid, missing: [], text: 'Money left: ' + rupees(left) + '. You paid ' + rupeesUp(paid) + ' for the stocks you hold.' };
  }
  // G376: the money left as the weight base may count it: only a figure that is known for sure (state OK, Rs 0 included). Box empty,
  // no file, a row that could not be read or more paid than the box says -> null: nothing is counted.
  function cashForBase(money) { return money && money.state === 'OK' ? num(money.left) : null; }
  // One weight in plain words for My money; the money left is named when it is counted. tot = portfolioTotals(...).
  function weightWords(weightPct, tot) {
    var w = num(weightPct);
    return w === null ? '' : w.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '% of your money in shares and share funds' + (tot && tot.cash_counted ? ', counting the ' + rupees(tot.cash_in_base) + ' you have left' : '') + '.';
  }
  // The share of one stock in % (D21, published in sell_rules), the only place that reads it for the box.
  function sharePct(rules) { var w = num((rules || {}).position_weight_pct); return w !== null && w > 0 && w <= 100 ? w : STOCK_SHARE_PCT; }
  // The most for ONE stock: position_weight_pct of the box, never above the money left.
  function shareForOne(boxInr, money, rules) {
    var b = num(boxInr), m = money || {}, pct = sharePct(rules);
    if (b === null || !(b > 0)) return { state: 'EMPTY', pct: pct, amount: null, text: 'Add your Money for stocks' };
    var full = b * pct / 100, known = num(m.left) !== null, amount = Math.floor((known ? Math.min(full, m.left) : full) + 1e-6);
    if (known && !(amount > 0)) return { state: 'NONE_LEFT', pct: pct, amount: 0, text: 'No money left for a new stock: Rs 0 of your Money for stocks is left.' };
    return { state: known ? 'OK' : 'LEFT_NOT_KNOWN', pct: pct, amount: amount, text: 'Up to ' + rupees(amount) + ' for one stock (' + (known && amount < Math.floor(full + 1e-6) ? 'all that is left; ' : '') + pct + '% of your Money for stocks' +
      (known && amount < Math.floor(full + 1e-6) ? ' would be ' + rupees(full) : '') + '). ' + (known ? rupees(m.left) + ' left in total.' : 'How much is left in total is not known' + (m.state === 'NO_FILE' ? ': no holdings file is loaded.' : ': a row of your holdings file could not be used.')) };
  }
  // D197 (BL-2): what he paid for ALL lots of one stock (quantity x avg_cost, every account); null = a lot cannot be read.
  function paidForStock(holdings, symbol) {
    var sum = 0, bad = false;
    (Array.isArray(holdings) ? holdings : []).forEach(function (h) {
      if (!h || h.type !== 'STOCK' || h.id !== symbol) return;
      var q = num(h.quantity), c = num(h.avg_cost);
      if (q === null || !(q > 0) || c === null || !(c > 0)) bad = true; else sum += q * c;
    });
    return bad ? null : round2(sum);
  }
  // D197 (BL-2): how many rupees still fit in a stock he owns. o = { on_list (it is a BUY row of the list as the page shows it), box
  // (Money for stocks), held (heldStockCost(...)), cost (paidForStock), price (of one share), rules (sell_rules) }. Room = the smaller
  // of 5% of the box minus what he paid for the stock, and the money left in total. At cost, as D21: a falling price never opens room.
  // ROOM only when one whole share fits. Rupees are information, never an order size (D198 (2)); anything not known is named, never
  // guessed. -> { state, room, full, cost, text }
  function roomInStock(o) {
    o = o || {};
    var b = num(o.box), cost = num(o.cost), price = num(o.price), pct = sharePct(o.rules), share = shareForOne(o.box, null, o.rules);
    var out = function (state, room, text) { return { state: state, room: room, full: o.on_list === true ? share.amount : null, cost: cost, text: text }; };
    if (o.on_list !== true) return out('NOT_ON_LIST', null, 'Not on today\'s Buy list.');
    if (b === null || !(b > 0)) return out('NO_BOX', null, 'Add your Money for stocks to see if there is room.');
    var but = 'On today\'s Buy list, but ', under = cost === null ? null : Math.floor(b * pct / 100 - cost + 1e-6);
    if (under !== null && under <= 0) return out('FULL', 0, but + 'you already hold your full ' + pct + '% of it.');
    var m = moneyLeft(o.box, o.held);
    if (cost === null || num(m.left) === null) return out('LEFT_NOT_KNOWN', null, but + 'how much money is left is not known: not every row of your holdings file could be used.');
    var left = Math.floor(m.left + 1e-6), room = Math.min(under, left);
    if (!(left > 0)) return out('NONE_LEFT', 0, but + 'nothing is left of your Money for stocks.');
    if (price === null || !(price > 0)) return out('NO_PRICE', room, but + 'there is no price today to see if one more share fits.');
    if (room < price) return out('LESS_THAN_ONE_SHARE', room, but + 'the ' + rupees(room) + ' that still fits is less than one share.');
    return out('ROOM', room, 'It passes today\'s checks. ' + rupees(room) + ' more fits' + (left < under ? ': that is all that is left of your Money for stocks (' + rupeesUp(cost) + ' already paid for this one).' :
      ' under your ' + pct + '% (' + rupeesUp(cost) + ' already paid).'));
  }
  // The two entries. Read back only in exactly this shape; anything else is null (= not used).
  function keepMoney(boxInr, typed) { return { v: 1, amount: num(boxInr), typed: isDate(typed) ? typed : null }; }
  function readMoney(raw) {
    var o = readEntry(raw);
    if (!o || !('amount' in o) || (o.amount !== null && (typeof o.amount !== 'number' || !(o.amount >= MONEY_RANGE[0]) || !(o.amount <= MONEY_RANGE[1])))) return null;
    if (o.amount !== null && !isDate(o.typed)) return null;
    return { amount: o.amount, typed: o.amount === null ? null : o.typed };
  }
  // f = {text (holdings.csv rows), name, asof, stored, skipped, not_read}: the last two are the rows of a broker export that did not come in
  function keepFile(f) { return { v: 1, text: String(f.text), name: String(f.name || 'holdings.csv').slice(0, 200), asof: isDate(f.asof) ? f.asof : null, stored: f.stored, skipped: (f.skipped || []).map(String), not_read: (f.not_read || []).map(String) }; }
  function readFileEntry(raw) {
    var o = readEntry(raw), texts = function (l) { return Array.isArray(l) && l.every(function (x) { return typeof x === 'string'; }); };
    if (!o || typeof o.text !== 'string' || typeof o.name !== 'string' || !isDate(o.stored) || !(o.asof === null || isDate(o.asof)) || !texts(o.skipped) || !texts(o.not_read)) return null;
    return { text: o.text, name: o.name, asof: o.asof, stored: o.stored, skipped: o.skipped, not_read: o.not_read };
  }
  function readEntry(raw) {
    try { var o = JSON.parse(raw); return o && typeof o === 'object' && !Array.isArray(o) && o.v === 1 ? o : null; } catch (e) { return null; }
  }

  var api = { csvRows: csvRows, csvCell: csvCell, importBrokerHoldings: importBrokerHoldings, BROKER_COLS: BROKER_COLS, BROKER_WARNING: BROKER_WARNING, parseHoldingsCsv: parseHoldingsCsv, parseFundPortfolioCsv: parseFundPortfolioCsv, fundOverlap: fundOverlap, mfReview: mfReview, MF_GUIDANCE_TEXT: MF_GUIDANCE_TEXT, MF_LAG_LIMIT_PP: MF_LAG_LIMIT_PP, postTaxYield: postTaxYield, needDays: needDays, allocate: allocate, triage: triage,
    monthsBetween: monthsBetween, addMonths: addMonths, addDays: addDays, daysBetween: daysBetween,
    taxTerm: taxTerm, tradeCost: tradeCost, taxFromConstants: taxFromConstants, stopDistance: stopDistance,
    highestCloseSince: highestCloseSince, cashEventFactors: cashEventFactors, cashEntryFactor: cashEntryFactor, costBasis: costBasis, sellAlerts: sellAlerts, redFlagEffect: redFlagEffect, AVOID_NEW_BUYS_EFFECT: AVOID_NEW_BUYS_EFFECT, goalForDays: goalForDays, afterCostCheck: afterCostCheck,
    ppfRateStatus: ppfRateStatus, constantStatus: constantStatus, quarterEnd: quarterEnd, validFromView: validFromView, algoQuantity: algoQuantity, algoCapital: algoCapital, VALID_FROM_MARKET_NOTE: VALID_FROM_MARKET_NOTE, isDate: isDate, rateOf: rateOf,
    position: position, isSlabFund: isSlabFund, portfolioTotals: portfolioTotals, inWeightBase: inWeightBase, allocateLtcgExemption: allocateLtcgExemption,
    freshnessView: freshnessView, prevWeekday: prevWeekday, papersSummary: papersSummary, sentenceEnd: sentenceEnd, algoExposure: algoExposure,
    taxableGain: taxableGain, checksPassed: checksPassed, checkInputs: checkInputs, seriesOf: seriesOf, newsEffective: newsEffective, CHECK_IDS: CHECK_IDS, newsScore: newsScore, newsSignal: newsSignal, holdingVerdict: holdingVerdict, shownAlerts: shownAlerts,
    algoPositionAlerts: algoPositionAlerts, algoOwnSignal: algoOwnSignal, algoNotCheckedAlerts: algoNotCheckedAlerts, newsPositionAlerts: newsPositionAlerts, surveillancePositionAlerts: surveillancePositionAlerts, demergerAlert: demergerAlert, priceJumpAlert: priceJumpAlert, cashEventAlert: cashEventAlert, triageAlert: triageAlert,
    positionSizeHint: positionSizeHint, blockBuyRows: blockBuyRows, runStatusView: runStatusView, buyRange: buyRange, safeLimit: safeLimit, trimQuantity: trimQuantity, trimTooSmall: trimTooSmall, orderTicket: orderTicket,
    nseQuoteUrl: nseQuoteUrl, priceHistoryPair: priceHistoryPair, PRICE_HISTORY_SCHEMA: PRICE_HISTORY_SCHEMA, part2Pair: part2Pair, PART2_SCHEMA: PART2_SCHEMA, switchOnGate: switchOnGate, SWITCH_ON_OFF_TEXT: SWITCH_ON_OFF_TEXT, profileMaxStockPct: profileMaxStockPct, monthlyCloses: monthlyCloses, rowTickTable: rowTickTable, rowTickNote: rowTickNote, tickSourceLabel: tickSourceLabel, tickFor: tickFor, gttNumbers: gttNumbers, riskQuantity: riskQuantity, chartStopInfo: chartStopInfo,
    monthEndView: monthEndView, filingMatchView: filingMatchView, caseAgainstFaultView: caseAgainstFaultView, sectorTrendView: sectorTrendView, cashIncomeView: cashIncomeView,
    setupGradeView: setupGradeView, gradeStep: gradeStep, gradeSplitView: gradeSplitView,
    profileFreeCash: profileFreeCash, buyTicketsBudget: buyTicketsBudget, heldStockCost: heldStockCost, skippedHoldings: skippedHoldings, unreadHoldings: unreadHoldings, basisAlerts: basisAlerts, liveSellQuote: liveSellQuote, buyQuote: buyQuote, quoteDay: quoteDay, staircaseHigh: staircaseHigh, SATELLITE_UNTIL_MET: SATELLITE_UNTIL_MET, capCheck: capCheck, sameDriver: sameDriver, SAME_DRIVER_MIN_COUNT: SAME_DRIVER_MIN_COUNT, pickFundOverlap: pickFundOverlap,
    ticketText: ticketText, ticketListText: ticketListText, holdingsAsOfView: holdingsAsOfView, backupDoc: backupDoc, hasTags: hasTags, LIMIT_CFG: LIMIT_CFG, SELL_NO_LIVE_TEXT: SELL_NO_LIVE_TEXT, HOLDINGS_MAX_AGE_DAYS: HOLDINGS_MAX_AGE_DAYS, liveQuoteOf: liveQuoteOf, expiredConstants: expiredConstants, tcv: tcv,
    OPTIONAL_HOLDINGS_COLUMNS: OPTIONAL_HOLDINGS_COLUMNS, SATELLITE_DEFAULT_CAP_PCT: SATELLITE_DEFAULT_CAP_PCT, SATELLITE_STAGE_PCT: SATELLITE_STAGE_PCT,
    xirr: xirr, ownMoneyReturn: ownMoneyReturn, terGapCost: terGapCost, growthInput: growthInput, GROWTH_RANGE: GROWTH_RANGE,
    journalKey: journalKey, journalReason: journalReason, journalCsv: journalCsv, parseJournalCsv: parseJournalCsv, mergeJournal: mergeJournal, journalOutcome: journalOutcome, JOURNAL_REASON_MAX: JOURNAL_REASON_MAX, JOURNAL_DECISIONS: JOURNAL_DECISIONS,
    verdictWord: verdictWord, zoneWord: zoneWord, signalWord: signalWord, flagWords: flagWords, plainDate: plainDate, plainPct: plainPct, plainPart: plainPart, plainLead: plainLead, plainReason: plainReason,
    uncheckedState: uncheckedState, unreadKind: unreadKind, unreadHelp: unreadHelp, marketClosed: marketClosed, groupHoldings: groupHoldings, todaySentence: todaySentence, marketLight: marketLight, modelTestLine: modelTestLine, practiceText: practiceText, waitReason: waitReason, waitGroup: waitGroup,
    betterThan: betterThan, strengthText: strengthText, qualityFacts: qualityFacts, papersPlain: papersPlain, earnLine: earnLine, goalLine: goalLine, stockAnswer: stockAnswer, similarStocks: similarStocks, enterStock: enterStock, priceDateLine: priceDateLine, symbolText: symbolText, staleLineOn: staleLineOn, todayHoldings: todayHoldings, todayStocks: todayStocks, badNewsLine: badNewsLine, findStocks: findStocks, PLAIN_ORDER: PLAIN_ORDER,
    parseMoney: parseMoney, stockCapital: stockCapital, moneyLeft: moneyLeft, cashForBase: cashForBase, weightWords: weightWords, shareForOne: shareForOne, paidForStock: paidForStock, roomInStock: roomInStock, buyForLots: buyForLots, toBuyList: toBuyList,
    isNewRow: isNewRow, newMarkNote: newMarkNote, notGoodReasons: notGoodReasons, notCheckedText: notCheckedText, keepMoney: keepMoney, readMoney: readMoney, keepFile: keepFile, readFileEntry: readFileEntry, STOCK_SHARE_PCT: STOCK_SHARE_PCT, MONEY_RANGE: MONEY_RANGE,
    HOLDINGS_COLUMNS: HOLDINGS_COLUMNS, GOAL_DAILY_PCT: GOAL_DAILY_PCT, profitReview: profitReview, trimLots: trimLots, gainsSetOff: gainsSetOff, taxLots: taxLots, fifoSale: fifoSale, harvestPreview: harvestPreview, idleCashCompare: idleCashCompare, HARVEST_NOTES: HARVEST_NOTES, SUSPECTED_FLAG_NOTE: SUSPECTED_FLAG_NOTE, TRIAGE_LOSS_PCT: TRIAGE_LOSS_PCT, TRIAGE_LOSS_INR: TRIAGE_LOSS_INR };
  root.WealthCore = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
