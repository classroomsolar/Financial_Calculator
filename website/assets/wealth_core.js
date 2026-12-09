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
  // Sir's goal (PROJECT_MASTER section 11): 0.033% per calendar day. A monitor, never a promise.
  var GOAL_DAILY_PCT = 0.033;

  function num(x) {
    if (x === null || x === undefined || x === '' || typeof x === 'boolean') return null;
    var n = Number(x);
    return isFinite(n) ? n : null;
  }
  function round2(x) { return Math.round(x * 100) / 100; }
  function round4(x) { return Math.round(x * 10000) / 10000; }
  function isDate(s) { return typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(Date.parse(s + 'T00:00:00Z')); }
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
  function tcv(tc, key) {
    var e = tc && tc.values && tc.values[key];
    if (!e || e.value === null || e.value === undefined) return null;
    return e.value;
  }
  // Short tax object used by triage/planner: percentages, plus source/asof for display.
  function taxFromConstants(tc) {
    if (!tc || !tc.values) return null;
    var st = num(tcv(tc, 'stcg_rate')), lt = num(tcv(tc, 'ltcg_rate')), cess = num(tcv(tc, 'health_education_cess'));
    return {
      stcgRatePct: st === null ? null : round4(st * 100), ltcgRatePct: lt === null ? null : round4(lt * 100),
      cessPct: cess === null ? null : round4(cess * 100), ltcgExemption: num(tcv(tc, 'ltcg_annual_exemption_inr')),
      longTermMonths: num(tcv(tc, 'long_term_if_held_more_than_months')),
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

  /* ---------- NSE equity-delivery trade cost (mirror of costs_tax.trade_cost) ---------- */
  function tradeCost(side, value, tc, opts) {
    opts = opts || {};
    var v = num(value);
    if (side !== 'buy' && side !== 'sell') return { ok: false, reason: 'SIDE_INVALID' };
    if (v === null || v <= 0) return { ok: false, reason: 'VALUE_INVALID' };
    var keys = ['brokerage_rate', 'stt_buy_rate', 'stt_sell_rate', 'exchange_txn_rate', 'sebi_fee_rate',
      'stamp_duty_buy_rate', 'gst_rate', 'dp_charge_per_scrip_sell_inr'];
    var r = {}, missing = [];
    keys.forEach(function (k) { r[k] = num(tcv(tc, k)); if (r[k] === null) missing.push(k); });
    var include = opts.includeSlippage !== false, bucket = opts.bucket || 'top_100';
    var slipTable = tcv(tc, 'slippage_rate_assumption');
    if (include && (!slipTable || num(slipTable[bucket]) === null)) missing.push('slippage_rate_assumption.' + bucket);
    if (missing.length) return { ok: false, reason: 'CONSTANTS_NOT_AVAILABLE', missing: missing };
    var brokerage = v * r.brokerage_rate, stt = v * (side === 'buy' ? r.stt_buy_rate : r.stt_sell_rate);
    var exch = v * r.exchange_txn_rate, sebi = v * r.sebi_fee_rate;
    var stamp = side === 'buy' ? v * r.stamp_duty_buy_rate : 0;
    var gst = r.gst_rate * (brokerage + exch + sebi);
    var dp = side === 'sell' ? r.dp_charge_per_scrip_sell_inr : 0;
    var slip = include ? v * num(slipTable[bucket]) * (num(opts.slippageMultiplier) || 1) : 0;
    var parts = { brokerage: brokerage, stt: stt, exchange_txn: exch, sebi_fee: sebi, stamp_duty: stamp, gst: gst, dp_charge: dp, slippage: slip };
    var total = 0; Object.keys(parts).forEach(function (k) { total += parts[k]; parts[k] = round4(parts[k]); });
    return { ok: true, side: side, value_inr: v, parts_inr: parts, total_inr: round4(total),
      total_pct: Math.round(100 * total / v * 1e6) / 1e6, flags: include ? ['SLIPPAGE_IS_ASSUMPTION'] : [] };
  }

  /* ---------- holdings.csv ---------- */
  function splitCsvLine(line) {
    var out = [], cur = '', q = false;
    for (var i = 0; i < line.length; i++) {
      var ch = line[i];
      if (q) {
        if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
        else if (ch === '"') q = false;
        else cur += ch;
      } else if (ch === '"') q = true;
      else if (ch === ',') { out.push(cur); cur = ''; }
      else cur += ch;
    }
    out.push(cur);
    return out.map(function (s) { return s.trim(); });
  }

  function parseHoldingsCsv(text) {
    var lines = String(text || '').replace(/^﻿/, '').split(/\r?\n/).filter(function (l) { return l.trim(); });
    var errors = [], rows = [];
    if (!lines.length) return { rows: rows, errors: ['EMPTY_FILE'] };
    var head = splitCsvLine(lines[0]).map(function (h) { return h.toLowerCase(); });
    var missingCols = HOLDINGS_COLUMNS.filter(function (c) { return head.indexOf(c) < 0; });
    if (missingCols.length) return { rows: rows, errors: ['MISSING_COLUMNS:' + missingCols.join(',')] };
    for (var i = 1; i < lines.length; i++) {
      var cells = splitCsvLine(lines[i]), r = {};
      head.forEach(function (h, j) { r[h] = cells[j]; });
      var row = {
        type: String(r.type || '').toUpperCase(), id: String(r.id || '').toUpperCase(), name: r.name || '',
        quantity: num(r.quantity), avg_cost: num(r.avg_cost), buy_date: r.buy_date || null, line: i + 1
      };
      var bad = [];
      if (row.type !== 'STOCK' && row.type !== 'MF') bad.push('type');
      if (!row.id) bad.push('id');
      if (row.quantity === null || row.quantity <= 0) bad.push('quantity');
      if (row.avg_cost === null || row.avg_cost <= 0) bad.push('avg_cost');
      if (row.buy_date && !isDate(row.buy_date)) bad.push('buy_date');
      if (bad.length) errors.push('LINE_' + row.line + '_INVALID:' + bad.join(','));
      else rows.push(row);
    }
    return { rows: rows, errors: errors };
  }

  /* ---------- post-tax yields (planner) ---------- */
  // tax = { slabRatePct, cessPct, ltcgRatePct, stcgRatePct, ltcgExemptionRemaining, source, asof }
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
      var gain = amount * (Math.pow(1 + r / 100, months / 12) - 1);
      var longTerm = months > ltm;
      var rate = num(longTerm ? tax.ltcgRatePct : tax.stcgRatePct);
      if (rate === null) return { ok: false, reason: longTerm ? 'LTCG_RATE_MISSING' : 'STCG_RATE_MISSING' };
      var exempt = longTerm ? Math.max(0, num(tax.ltcgExemptionRemaining) || 0) : 0;
      var taxable = Math.max(0, gain - exempt);
      var taxAmt = taxable * rate / 100 * k;
      var net = gain - taxAmt;
      var annual = (Math.pow(1 + net / amount, 12 / months) - 1) * 100;
      return { ok: true, postTaxPct: round2(annual), longTerm: longTerm,
        math: 'gain ' + round2(gain) + ' - tax ' + round2(taxAmt) + ' (' + (longTerm ? 'LTCG ' : 'STCG ') +
          rate + '% x ' + k + ' on ' + round2(taxable) + ' after exemption ' + round2(exempt) + ') = ' +
          round2(net) + ' -> ' + round2(annual) + '% a year', note: 'Surcharge ignored; arbitrage returns are expected, from factsheet, never guaranteed.' };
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
    var valid = quarterEnd(rate.asof);
    return { status: today > valid ? 'EXPIRED' : 'CURRENT', valid_until: valid };
  }

  /* ---------- allocator (cash waterfall, spec section 7) ---------- */
  function allocate(profile, rates, tax, opts) {
    opts = opts || {};
    var p = profile || {}, out = { buckets: [], warnings: [], remaining: 0 };
    var cash = num(p.investable_cash);
    if (cash === null || cash < 0) return { buckets: [], warnings: ['INVESTABLE_CASH_MISSING'], remaining: 0 };
    var left = cash;
    rates = Object.assign({}, rates || {});
    if (opts.today && rates.PPF) {
      var ps = ppfRateStatus(rates.PPF, opts.today);
      if (ps.status === 'EXPIRED') { out.warnings.push('PPF_RATE_EXPIRED_' + ps.valid_until); rates.PPF = null; }
    }
    function take(name, want, why, extra) {
      var amt = Math.max(0, Math.min(left, want));
      if (amt > 0) { out.buckets.push(Object.assign({ bucket: name, amount: round2(amt), why: why }, extra || {})); left -= amt; }
      return amt;
    }
    if (!tax || !tax.source || !tax.asof) out.warnings.push('TAX_INPUTS_UNSOURCED');

    // 1. Emergency fund (liquidity first, yield second)
    var me = num(p.monthly_expenses), months = num(p.emergency_months);
    if (me === null || months === null) out.warnings.push('EMERGENCY_INPUTS_MISSING');
    else {
      var gap = Math.max(0, me * months - (num(p.emergency_fund_existing) || 0));
      var fd = postTaxYield('FD', rateOf(rates.FD), tax), lq = postTaxYield('LIQUID', rateOf(rates.LIQUID), tax);
      var pick = fd.ok && (!lq.ok || fd.postTaxPct >= lq.postTaxPct) ? ['SWEEP_FD', fd] : lq.ok ? ['LIQUID_FUND', lq] : null;
      if (gap > 0 && !pick) out.warnings.push('EMERGENCY_GAP_UNFUNDED_RATES_MISSING');
      else if (gap > 0) take('EMERGENCY_' + pick[0], gap, me + ' x ' + months + ' months - existing ' + (num(p.emergency_fund_existing) || 0), { postTaxPct: pick[1].postTaxPct, math: pick[1].math });
    }

    // 2. Known short-term need: arbitrage vs FD on a post-tax basis for that horizon
    var st = p.short_term_need || {};
    if (num(st.amount) > 0) {
      var fd2 = postTaxYield('FD', rateOf(rates.FD), tax);
      var ar = postTaxYield('ARBITRAGE', rateOf(rates.ARBITRAGE), tax, { holdingMonths: st.months, amount: Math.min(left, st.amount) });
      if (!fd2.ok && !ar.ok) out.warnings.push('SHORT_TERM_RATES_MISSING');
      else {
        var useAr = ar.ok && (!fd2.ok || ar.postTaxPct > fd2.postTaxPct);
        var chosen = useAr ? ar : fd2;
        take(useAr ? 'SHORT_TERM_ARBITRAGE' : 'SHORT_TERM_FD', num(st.amount),
          'need in ' + st.months + ' months; FD ' + (fd2.ok ? fd2.postTaxPct + '%' : 'n/a') + ' vs arbitrage ' + (ar.ok ? ar.postTaxPct + '%' : 'n/a') + ' post-tax',
          { postTaxPct: chosen.postTaxPct, math: chosen.math });
      }
    }

    // 3. PPF (annual cap is an input so a rule change does not need a code change)
    var cap = num(tax && tax.ppfAnnualCap), planned = num(p.ppf_planned_this_fy) || 0;
    if (planned > 0) {
      if (cap === null) out.warnings.push('PPF_CAP_MISSING');
      else if (rateOf(rates.PPF) === null) out.warnings.push('PPF_RATE_MISSING');
      else take('PPF', Math.min(planned, Math.max(0, cap - (num(p.ppf_contributed_this_fy) || 0))),
        'planned ' + planned + ', room ' + Math.max(0, cap - (num(p.ppf_contributed_this_fy) || 0)), { postTaxPct: rateOf(rates.PPF) });
    }

    // 4. NPS (lock-in to 60; deduction depends on regime - verify)
    var nps = num(p.nps_planned_this_fy) || 0;
    if (nps > 0) take('NPS_TIER1', nps, 'planned this FY; locked until 60', { taxNote: p.tax_regime === 'old' ? 'Old regime: check the 80CCD(1B) equivalent under the Income-tax Act 2025 - VERIFY' : 'New regime: own contribution usually gives no deduction - VERIFY' });

    // 5. Remainder -> equity per Sir's own split. Satellite capped at 20%, needs a backtest PASS.
    var sp = p.equity_split || {}, ip = num(sp.index_pct), fp = num(sp.flexi_pct), sat = num(sp.satellite_pct) || 0;
    if (left > 0) {
      if (ip === null || fp === null || Math.abs(ip + fp + sat - 100) > 0.01) {
        out.warnings.push('EQUITY_SPLIT_NOT_SET');
        take('EQUITY_UNASSIGNED', left, 'set equity_split in user_profile.json (index + flexi + satellite = 100)');
      } else {
        var total = left, satUsed = sat;
        if (sat > 0 && p.satellite_backtest_pass !== true) { out.warnings.push('SATELLITE_BLOCKED_NO_BACKTEST_PASS'); satUsed = 0; }
        else if (sat > 20) { out.warnings.push('SATELLITE_CAPPED_AT_20PCT'); satUsed = 20; }
        var toIndex = ip + (sat - satUsed);
        take('EQUITY_INDEX_SIP', total * toIndex / 100, toIndex + '% of remainder' + (sat !== satUsed ? ' (includes ' + (sat - satUsed) + '% moved from satellite)' : ''));
        take('EQUITY_FLEXI_SIP', total * fp / 100, fp + '% of remainder');
        if (satUsed > 0) take('EQUITY_SATELLITE_STOCK_MODEL', total * satUsed / 100, satUsed + '% of remainder; max 5% per stock, 20 stocks');
      }
    }
    out.remaining = round2(left);
    out.total_allocated = round2(cash - left);
    return out;
  }

  /* ---------- underwater triage (shared rule table, vectors TV1-TV10) ---------- */
  var TRIAGE_LOSS_PCT = 15, TRIAGE_LOSS_INR = 300000, FRESH_MONEY_RANK = 40;
  var SUSPECTED_FLAG_NOTE = 'SUSPECTED red flag: check before deciding; no new buys (D20)';
  // opts: { holdRank, gainsAvailable: 'STCG' | 'LTCG_ABOVE_EXEMPTION' | null,
  //         tax: { stcgRatePct, ltcgRatePct, cessPct, longTermMonths, source, asof },
  //         redFlags: latest.json 2.1 red_flags[] rows }
  // Step 1 (amended D20, lead decision 8 Dec 2026): only a CONFIRMED red_flags[] row for the symbol
  // ends triage with EXIT. A SUSPECTED row or a 2.0 triage_inputs.red_flags entry (no level) never
  // forces a sale: triage continues with steps 2-3 and the result carries flag_note.
  function triage(holding, price, row, today, portfolioValue, opts) {
    opts = opts || {};
    var px = rateOf(price);
    var res = { id: holding.id, type: holding.type, decision: null, step: null, reasons: [], real_trading_authorized: false };
    if (px === null) { res.decision = 'NEEDS_DATA'; res.reasons.push('PRICE_MISSING'); return res; }
    var cost = holding.quantity * holding.avg_cost, value = holding.quantity * px;
    res.cost = round2(cost); res.value = round2(value); res.pnl = round2(value - cost);
    res.pnl_pct = round2((value / cost - 1) * 100);
    if (num(portfolioValue) > 0) {
      res.weight_pct = round2(value / portfolioValue * 100);
      if (holding.type === 'STOCK' && res.weight_pct > 25) res.reasons.push('CONCENTRATION_OVER_25PCT');
    }
    var t = opts.tax || {};
    if (holding.buy_date) {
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
    if (res.decision === 'EXIT_HARVEST') {
      if (res.loss_kind === 'SHORT_TERM') res.reasons.push('SELL_BEFORE_12_MONTHS_STCL_OFFSETS_STCG_AND_LTCG');
      var cess = num(t.cessPct);
      var ratePct = opts.gainsAvailable === 'STCG' ? num(t.stcgRatePct) : opts.gainsAvailable === 'LTCG_ABOVE_EXEMPTION' ? num(t.ltcgRatePct) : null;
      if (opts.gainsAvailable === 'STCG' && res.loss_kind === 'LONG_TERM') {
        res.harvest_value = 0;
        res.harvest_math = 'A long-term loss cannot be set off against short-term gains: saves Rs 0 against STCG; it can offset LTCG or carry forward 8 years (ITR on time).';
      } else if (!opts.gainsAvailable) {
        res.harvest_value = 0;
        res.harvest_math = 'No gains to offset this FY: saves Rs 0 now; the loss carries forward 8 years if the ITR is filed on time.';
      } else if (ratePct === null || cess === null || !t.source || !t.asof) {
        res.harvest_value = null; res.reasons.push('TAX_INPUTS_MISSING_FOR_HARVEST_VALUE');
      } else {
        res.harvest_value = round2(loss * ratePct / 100 * (1 + cess / 100));
        res.harvest_math = 'Rs ' + round2(loss) + ' x ' + ratePct + '% x ' + (1 + cess / 100) + ' = Rs ' + res.harvest_value;
      }
      res.tax_note = (res.loss_kind === 'LONG_TERM'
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

  /* ---------- cost basis vs split/bonus (D22 b, review SHOULD-FIX PR #8) ---------- */
  // Sir's avg_cost is the broker's basis; latest.json closes are split/bonus ADJUSTED. A 1:1
  // bonus after the buy would make an unadjusted cost look like a 50% fall. So the entry stop
  // uses avg_cost x the product of NSE adjustment factors (1:1 bonus 0.5, 1->5 split 0.2) of every
  // SPLIT/BONUS with buy_date < ex_date <= the close date, and only when the data proves the
  // window [buy_date, close date] was checked (latest.json 2.1 watchlist[].corporate_actions =
  // { checked_from, checked_to, events: [{ ex_date, kind, factor }] }).
  // status: NONE (checked, nothing to adjust) | ADJUSTED | UNKNOWN_FACTOR | CANNOT_TELL.
  // entry is null unless the status is NONE or ADJUSTED: the entry stop is then not checked.
  var CA_KINDS = { SPLIT: 1, BONUS: 1 };
  function costBasis(holding, row) {
    var cost = num(holding && holding.avg_cost), buy = holding && holding.buy_date;
    var out = { status: 'CANNOT_TELL', factor: null, entry: null, avg_cost: cost, events: [], reason: null };
    if (cost === null || cost <= 0) { out.reason = 'AVG_COST_MISSING'; return out; }
    if (!isDate(buy)) { out.reason = 'BUY_DATE_MISSING'; return out; }
    var ca = row && row.corporate_actions;
    var closeDate = row && isDate(row.asof) ? row.asof : null;
    if (!ca || !isDate(ca.checked_from) || !isDate(ca.checked_to) || !Array.isArray(ca.events)) {
      out.reason = 'CORPORATE_ACTIONS_NOT_PUBLISHED'; return out;
    }
    if (ca.checked_from > buy) { out.reason = 'CHECKED_ONLY_FROM_' + ca.checked_from; return out; }
    if (!closeDate) { out.reason = 'CLOSE_DATE_MISSING'; return out; }
    if (ca.checked_to < closeDate) { out.reason = 'CHECKED_ONLY_TO_' + ca.checked_to; return out; }
    var f = 1, unknown = false;
    ca.events.forEach(function (ev) {
      if (!ev || !CA_KINDS[ev.kind] || !isDate(ev.ex_date) || !(ev.ex_date > buy && ev.ex_date <= closeDate)) return;
      out.events.push(ev);
      var x = num(ev.factor);
      if (x === null || x <= 0) unknown = true; else f *= x;
    });
    if (unknown) { out.status = 'UNKNOWN_FACTOR'; out.reason = 'FACTOR_UNKNOWN'; return out; }
    out.factor = f; out.entry = cost * f;
    out.status = out.events.length && f !== 1 ? 'ADJUSTED' : 'NONE';
    return out;
  }

  // Highest close since a date from latest.json price_history ({dates:[...], closes:{SYM:[...]}}).
  function highestCloseSince(history, symbol, sinceDate) {
    if (!history || !history.dates || !history.closes || !history.closes[symbol] || !isDate(sinceDate)) return { value: null, reason: 'PRICE_HISTORY_NOT_AVAILABLE' };
    var d = history.dates, c = history.closes[symbol], best = null;
    for (var i = 0; i < d.length && i < c.length; i++) {
      if (d[i] >= sinceDate && num(c[i]) !== null && (best === null || c[i] > best)) best = c[i];
    }
    if (best === null) return { value: null, reason: 'NO_CLOSES_SINCE_ENTRY' };
    var partial = d[0] > sinceDate;
    return { value: best, partial: partial, from: partial ? d[0] : sinceDate, to: d[d.length - 1] };
  }

  /* ---------- sell alerts on a held stock (D22) ---------- */
  // ctx: { today, weightPct, highest: {value, partial}, rules: sell_rules, tax: {longTermMonths},
  //        redFlags: latest.json 2.1 red_flags[] rows }
  // Red flags (D20 as amended 8 Dec 2026, contract C3): only a 2.1 red_flags[] row for this symbol
  // with level CONFIRMED is a SELL (D22c). A SUSPECTED row, or a 2.0 triage_inputs.red_flags entry
  // (which has no level), is WATCH: it blocks new buys and needs confirmation, never a sale.
  function sellAlerts(holding, row, close, ctx) {
    ctx = ctx || {};
    var r = ctx.rules || {}, alerts = [];
    if (holding.type !== 'STOCK') return alerts;
    var hold = num(r.hold_rank);
    var cb = costBasis(holding, row);
    var entryOk = cb.status === 'NONE' || cb.status === 'ADJUSTED';
    // An unknown factor may also mean the published history is not adjusted: no trailing check either.
    var high = cb.status === 'UNKNOWN_FACTOR' ? null : ctx.highest && ctx.highest.value;
    var stop = stopDistance(entryOk ? cb.entry : null, close, high, r);
    var flags = (ctx.redFlags || []).filter(function (f) { return f && f.symbol === holding.id; });
    var tiFlags = row && row.triage_inputs && row.triage_inputs.red_flags || [];
    var confirmed = flags.filter(function (f) { return f.level === 'CONFIRMED'; });
    var suspected = flags.filter(function (f) { return f.level !== 'CONFIRMED'; }).map(function (f) { return f.type; }).concat(tiFlags);
    if (confirmed.length) alerts.push({ code: 'RED_FLAG_CONFIRMED', rule: 'D22c', severity: 'SELL', text: 'Confirmed red flag (' + confirmed.map(function (f) { return f.type; }).join(', ') + '): research label SELL at the next open.' });
    else if (suspected.length) alerts.push({ code: 'RED_FLAG_SUSPECTED', rule: 'D20', severity: 'WATCH', text: 'Suspected red flag (' + suspected.filter(function (x, i, a) { return x && a.indexOf(x) === i; }).join(', ') + '), not confirmed: it blocks new buys and needs confirmation (an official item, a second paper or a hard event) before any sale. Watch it.' });
    var adj = cb.status === 'ADJUSTED' ? '; entry Rs ' + round2(cb.avg_cost) + ' adjusted for split/bonus x ' + round4(cb.factor) + ' = Rs ' + round2(cb.entry) : '';
    if (stop.ok && stop.entry_hit) alerts.push({ code: 'STOP_LOSS_ENTRY', rule: 'D22b', severity: 'SELL', text: 'Close is ' + stop.below_entry_pct + '% below entry (stop ' + num(r.stop_loss_from_entry_pct) + '%' + adj + ').' });
    if (stop.ok && stop.trail_hit) alerts.push({ code: 'STOP_LOSS_TRAIL', rule: 'D22b', severity: 'SELL', text: 'Close is ' + stop.below_high_pct + '% below the highest close since entry (stop ' + num(r.stop_loss_from_high_pct) + '%)' + (ctx.highest && ctx.highest.partial ? ' - at least; history is shorter than the holding' : '') + '.' });
    if (row && !entryOk) alerts.push({ code: 'COST_BASIS_CHECK', rule: 'D22b', severity: 'INFO', text: 'Check cost basis: split/bonus after purchase ' +
      (cb.status === 'UNKNOWN_FACTOR' ? 'on ' + cb.events.map(function (e) { return e.ex_date; }).join(', ') + ' with no published factor' : 'cannot be ruled out from the data (' + cb.reason + ')') +
      ', so the stop-loss from entry' + (cb.status === 'UNKNOWN_FACTOR' ? ' and the trailing stop are' : ' is') + ' not checked. Compare your broker\'s average cost with today\'s price basis.' });
    if (row && hold !== null) {
      var rank = num(row.rank);
      var worse = (rank !== null && rank > hold) || (rank === null && row.decision === 'AVOID');
      if (worse) {
        var band = r.ltcg_delay_rank_band || [], days = num(r.ltcg_delay_days);
        var tt = taxTerm(holding.buy_date, ctx.today, ctx.tax && ctx.tax.longTermMonths);
        // D22f: the LTCG delay never applies to a stop-loss (D22b) or a CONFIRMED red flag (D22c).
        var hardSell = alerts.some(function (a) { return a.code === 'STOP_LOSS_ENTRY' || a.code === 'STOP_LOSS_TRAIL' || a.code === 'RED_FLAG_CONFIRMED'; });
        if (!hardSell && rank !== null && band.length === 2 && rank >= band[0] && rank <= band[1] && tt.term === 'SHORT_TERM' && days !== null && tt.days_to_long_term <= days) {
          alerts.push({ code: 'RANK_EXIT_DELAYED_FOR_LTCG', rule: 'D22f', severity: 'WATCH', text: 'Rank ' + rank + ' (worse than ' + hold + ') but long-term from ' + tt.long_term_from + ' (' + tt.days_to_long_term + ' days): the rank exit waits for LTCG.' });
        } else alerts.push({ code: 'RANK_EXIT', rule: 'D22a', severity: 'SELL', text: 'Rank ' + (rank === null ? 'none (' + unrankedWhy(row) + ')' : rank) + ' is worse than ' + hold + ' at the weekly check.' });
      }
      if (row.decision === 'INSUFFICIENT_DATA') alerts.push({ code: 'NEEDS_DATA', rule: 'data', severity: 'INFO', text: 'Model inputs missing: ' + (row.missing || []).join(', ') });
    } else if (!row) alerts.push({ code: 'NOT_IN_MODEL_DATA', rule: 'data', severity: 'INFO', text: 'Not in latest.json: add it to the engine universe to get a rank.' });
    var trimAbove = num(r.trim_above_weight_pct), trimTo = num(r.trim_to_weight_pct), w = num(ctx.weightPct);
    if (w !== null && trimAbove !== null && w > trimAbove) alerts.push({ code: 'TRIM', rule: 'D22d', severity: 'TRIM', text: 'Weight ' + w + '% is above ' + trimAbove + '%: trim back to ' + trimTo + '%.' });
    return alerts;
  }

  // Why an AVOID row has no rank (latest.json 2.1): the liquidity screen (D12) or another gate.
  function unrankedWhy(row) {
    var rs = (row && row.reasons) || [];
    if (rs.indexOf('LIQUIDITY_BOTTOM_10PCT') >= 0) return 'dropped by the liquidity screen, LIQUIDITY_BOTTOM_10PCT';
    return rs.length ? 'gate failed: ' + rs.join(', ') : 'gate failed';
  }

  /* ---------- red-flag effect for the reader (D20, D22c; PR #11 website follow-up 7) ----------
   * The engine's effect text ("SELL at the next open") is written for a holder. For a CONFIRMED flag on
   * a stock that neither the model portfolio (a SELL/TRIM action for it today) nor Sir's loaded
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
  // Tax is conservative: costs are not deducted from the taxable gain; LTCG exemption only if
  // Sir's profile gives what remains this FY (otherwise none is assumed).
  function afterCostCheck(holding, close, today, tc, opts) {
    opts = opts || {};
    var c = num(close);
    if (c === null) return { ok: false, reason: 'CLOSE_MISSING' };
    if (!isDate(holding.buy_date)) return { ok: false, reason: 'BUY_DATE_MISSING' };
    var cost = holding.quantity * holding.avg_cost, value = holding.quantity * c, gain = value - cost;
    var tax = taxFromConstants(tc);
    if (!tax || tax.stcgRatePct === null || tax.ltcgRatePct === null || tax.cessPct === null || tax.longTermMonths === null) return { ok: false, reason: 'TAX_CONSTANTS_NOT_AVAILABLE' };
    var tt = taxTerm(holding.buy_date, today, tax.longTermMonths);
    var sell = holding.type === 'STOCK' ? tradeCost('sell', value, tc, { bucket: opts.bucket || 'top_100' }) : { ok: true, total_inr: 0, note: 'MF: exit load not modelled' };
    if (!sell.ok) return { ok: false, reason: 'COSTS_NOT_AVAILABLE' };
    var exempt = tt.term === 'LONG_TERM' ? Math.max(0, num(opts.ltcgExemptionRemaining) || 0) : 0;
    var rate = tt.term === 'LONG_TERM' ? tax.ltcgRatePct : tax.stcgRatePct;
    var taxAmt = Math.max(0, gain - exempt) * rate / 100 * (1 + tax.cessPct / 100);
    var net = gain - sell.total_inr - taxAmt;
    var g = goalForDays(tt.days_held);
    var netPct = net / cost * 100;
    return { ok: true, days: tt.days_held, term: tt.term, gross_gain: round2(gain), gross_pct: round2(gain / cost * 100),
      sell_cost: round2(sell.total_inr), tax_if_sold: round2(taxAmt), net_gain: round2(net), net_pct: round2(netPct),
      goal_simple_pct: round4(g.simple_pct), goal_compound_pct: round4(g.compound_pct),
      meets_simple: netPct >= g.simple_pct, meets_compound: netPct >= g.compound_pct,
      math: 'net = gain ' + round2(gain) + ' - sell costs ' + round2(sell.total_inr) + ' - tax ' + round2(taxAmt) +
        ' (' + (tt.term === 'LONG_TERM' ? 'LTCG ' : 'STCG ') + rate + '% x ' + (1 + tax.cessPct / 100) + ' on ' + round2(Math.max(0, gain - exempt)) + ') = ' + round2(net) };
  }

  /* ---------- 8 AM prompt builder (kept from the skill; optional) ---------- */
  function buildPrompt(latest, triageRows, opts) {
    opts = opts || {};
    var showAmounts = !!opts.showAmounts, lines = [];
    lines.push('Use the daily-8am-premarket-advisor skill. Today is ' + (opts.todayIst || '[DATE]') + ' IST.');
    lines.push('', '## LATEST_JSON (public engine output)', '```json', JSON.stringify(latest || { error: 'latest.json not loaded' }), '```', '');
    lines.push('## MY_POSITIONS (private, built locally in the browser' + (showAmounts ? '' : '; rupee amounts hidden') + ')');
    lines.push('| id | type | weight % | P&L % | term | triage | step | reasons |', '|---|---|---|---|---|---|---|---|');
    (triageRows || []).forEach(function (t) {
      lines.push('| ' + [t.id, t.type, t.weight_pct === undefined ? 'n/a' : t.weight_pct, t.pnl_pct === undefined ? 'n/a' : t.pnl_pct,
        t.loss_kind || 'n/a', t.decision, t.step || '-', (t.reasons || []).join(' ')].join(' | ') + (showAmounts ? ' | value ' + t.value : '') + ' |');
    });
    lines.push('', '## PASTED_ARTICLES (today only, IST)', '[paste text here]', '', '## TASK',
      "Give my pre-open brief before 9:15 AM IST in the skill's fixed format. Use only the data above; mark every gap.");
    return lines.join('\n');
  }

  /* ---------- actions_valid_from (latest.json 2.1 additive; Step 4A, timing decided 9 Dec 2026) ----------
   * How the Today page shows when the actions are valid. Pure function (no DOM) so node tests can run it.
   *   PRE_OPEN     -> kind 'none'   (the run finished before the planned 09:15 open: nothing special)
   *   MARKET_HOURS -> kind 'info'   (the NORMAL ~10:30 morning run: a calm info line, never a warning)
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
   * quantity = min(both): whole shares, rounded DOWN. Capital comes only from Sir's private profile (browser);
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
  // Capital for algo sizing: user_profile.json algo.capital_inr (optional algo.risk_per_trade_pct /
  // algo.max_position_weight_pct override latest.json algo.sizing). No profile or no capital -> null.
  function algoCapital(profile, sizing) {
    var a = profile && profile.algo, s = sizing || {};
    if (!a || num(a.capital_inr) === null || !(num(a.capital_inr) > 0)) return null;
    return { capital: num(a.capital_inr),
      risk_pct: num(a.risk_per_trade_pct) !== null && num(a.risk_per_trade_pct) > 0 ? num(a.risk_per_trade_pct) : num(s.risk_per_trade_pct),
      max_weight_pct: num(a.max_position_weight_pct) !== null && num(a.max_position_weight_pct) > 0 ? num(a.max_position_weight_pct) : num(s.max_position_weight_pct) };
  }

  var api = { parseHoldingsCsv: parseHoldingsCsv, postTaxYield: postTaxYield, allocate: allocate, triage: triage,
    buildPrompt: buildPrompt, monthsBetween: monthsBetween, addMonths: addMonths, addDays: addDays, daysBetween: daysBetween,
    taxTerm: taxTerm, tradeCost: tradeCost, taxFromConstants: taxFromConstants, stopDistance: stopDistance,
    highestCloseSince: highestCloseSince, costBasis: costBasis, sellAlerts: sellAlerts, redFlagEffect: redFlagEffect, AVOID_NEW_BUYS_EFFECT: AVOID_NEW_BUYS_EFFECT, goalForDays: goalForDays, afterCostCheck: afterCostCheck,
    ppfRateStatus: ppfRateStatus, quarterEnd: quarterEnd, validFromView: validFromView, algoQuantity: algoQuantity, algoCapital: algoCapital, VALID_FROM_MARKET_NOTE: VALID_FROM_MARKET_NOTE, isDate: isDate, rateOf: rateOf,
    HOLDINGS_COLUMNS: HOLDINGS_COLUMNS, GOAL_DAILY_PCT: GOAL_DAILY_PCT, SUSPECTED_FLAG_NOTE: SUSPECTED_FLAG_NOTE, TRIAGE_LOSS_PCT: TRIAGE_LOSS_PCT, TRIAGE_LOSS_INR: TRIAGE_LOSS_INR };
  root.WealthCore = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
