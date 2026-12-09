// node --test website/tests/test_wealth_core.mjs   (Node 18+; no dependencies)
// Runs the shared vectors (website/data/test_vectors.json) against website/assets/wealth_core.js.
// The same vectors run in the browser during the Playwright check and, for the Python side,
// in engine/tests/test_website_v4.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const W = require(join(here, '..', 'assets', 'wealth_core.js'));
const V = JSON.parse(readFileSync(join(here, '..', 'data', 'test_vectors.json'), 'utf8'));
const close = (a, b, tol = 0.01) => Math.abs(a - b) <= tol;

for (const v of V.triage) {
  test(`${v.id}: ${v.note}`, () => {
    const a = v.args;
    const r = W.triage(a.holding, a.price, a.row, a.today, a.portfolio_value, a.opts);
    const e = v.expect;
    assert.equal(r.decision, e.decision);
    if ('step' in e) assert.equal(r.step, e.step);
    if ('harvest_value' in e) assert.ok(close(r.harvest_value, e.harvest_value), `harvest ${r.harvest_value}`);
    for (const x of e.reasons_include || []) assert.ok(r.reasons.includes(x), `missing reason ${x}`);
    if ('flag_note' in e) assert.equal(r.flag_note === undefined ? null : r.flag_note, e.flag_note, 'flag_note');
    if (e.reasons_include_text) assert.match(r.reasons.join(' '), new RegExp(e.reasons_include_text));
    if (e.harvest_math_includes) assert.match(r.harvest_math, new RegExp(e.harvest_math_includes));
    assert.equal(r.real_trading_authorized, false);
  });
}

test('tax term (long-term only AFTER buy + 12 calendar months, Python month arithmetic)', () => {
  for (const v of V.tax_term) {
    const t = W.taxTerm(v.buy, v.sell, 12);
    assert.equal(t.term === 'LONG_TERM', v.long_term, `${v.buy} -> ${v.sell}`);
  }
});

test('trade costs match engine/costs_tax.trade_cost', () => {
  for (const v of V.trade_cost) {
    const r = W.tradeCost(v.side, v.value, V.constants[v.on], { includeSlippage: v.include_slippage, bucket: v.bucket });
    assert.ok(r.ok, JSON.stringify(r));
    assert.ok(close(r.total_inr, v.expected_total_inr), `${r.total_inr} vs ${v.expected_total_inr}`);
  }
});

test('trade cost refuses to guess when constants are missing', () => {
  const r = W.tradeCost('sell', 1000, null);
  assert.equal(r.ok, false); assert.equal(r.reason, 'CONSTANTS_NOT_AVAILABLE');
});

test('0.033%/day goal: simple and compound', () => {
  for (const v of V.goal) {
    const g = W.goalForDays(v.days, v.daily_pct);
    assert.ok(close(g.simple_pct, v.simple_pct, 1e-6)); assert.ok(close(g.compound_pct, v.compound_pct, 1e-6));
  }
});

test('stop-loss distances (D22b)', () => {
  for (const v of V.stop_distance) {
    const s = W.stopDistance(v.entry, v.close, v.highest, v.rules);
    for (const [k, x] of Object.entries(v.expect)) {
      if (typeof x === 'boolean') assert.equal(s[k], x, k); else assert.ok(close(s[k], x), `${k} ${s[k]} vs ${x}`);
    }
  }
});

test('after-cost goal check', () => {
  for (const v of V.after_cost) {
    const r = W.afterCostCheck(v.holding, v.close, v.today, V.constants[v.constants_date]);
    assert.ok(r.ok, JSON.stringify(r));
    for (const [k, x] of Object.entries(v.expect)) {
      if (typeof x === 'number') assert.ok(close(r[k], x), `${k} ${r[k]} vs ${x}`); else assert.equal(r[k], x, k);
    }
  }
});

test('CSV: valid rows parse, bad rows reported with line numbers', () => {
  const csv = 'type,id,name,quantity,avg_cost,buy_date\nSTOCK,synth_a,Synthetic A,10,1200,2025-01-15\n' +
    'MF,120503,"Index Fund, Direct",50.5,100,2026-06-01\nSTOCK,XYZ,Bad,-1,10,2026-01-01\n';
  const r = W.parseHoldingsCsv(csv);
  assert.equal(r.rows.length, 2); assert.equal(r.rows[0].id, 'SYNTH_A');
  assert.equal(r.rows[1].name, 'Index Fund, Direct');
  assert.deepEqual(r.errors, ['LINE_4_INVALID:quantity']);
});

test('Planner: FD post-tax 7 x (1 - 30% x 1.04) = 4.82; missing inputs never become zero', () => {
  const TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ltcgExemptionRemaining: 0, ppfAnnualCap: 150000, source: 'T', asof: '2026-12-06' };
  assert.equal(W.postTaxYield('FD', 7, TAX).postTaxPct, 4.82);
  assert.equal(W.postTaxYield('FD', null, TAX).reason, 'RATE_MISSING');
  assert.equal(W.postTaxYield('ARBITRAGE', 7, TAX, { holdingMonths: 6, amount: 100000 }).postTaxPct, 5.52);
  assert.equal(W.postTaxYield('ARBITRAGE', 7, TAX, { holdingMonths: 12, amount: 100000 }).longTerm, false);
});

test('Planner waterfall: emergency -> short-term -> PPF room -> NPS -> equity split', () => {
  const SRC = { source: 'TEST', asof: '2026-12-01' };
  const RATES = { FD: { value: 7, ...SRC }, LIQUID: { value: 6.5, ...SRC }, ARBITRAGE: { value: 7, ...SRC }, PPF: { value: 7.1, ...SRC } };
  const TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ppfAnnualCap: 150000, ...SRC };
  const profile = { investable_cash: 1000000, monthly_expenses: 50000, emergency_months: 6, emergency_fund_existing: 100000,
    short_term_need: { amount: 200000, months: 9 }, ppf_planned_this_fy: 150000, ppf_contributed_this_fy: 50000,
    nps_planned_this_fy: 50000, equity_split: { index_pct: 70, flexi_pct: 30 }, tax_regime: 'new' };
  const r = W.allocate(profile, RATES, TAX, { today: '2026-12-07' });
  const by = Object.fromEntries(r.buckets.map(b => [b.bucket, b.amount]));
  assert.equal(by.EMERGENCY_SWEEP_FD, 200000); assert.equal(by.PPF, 100000); assert.equal(by.NPS_TIER1, 50000);
  assert.equal(by.EQUITY_INDEX_SIP, 315000); assert.equal(by.EQUITY_FLEXI_SIP, 135000); assert.equal(r.remaining, 0);
  const later = W.allocate(profile, RATES, TAX, { today: '2027-01-02' });
  assert.ok(later.warnings.some(w => w.startsWith('PPF_RATE_EXPIRED')), 'PPF rate must expire after its quarter');
});

test('Sell alerts: stop-loss, rank exit, LTCG delay, trim', () => {
  const rules = { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 5, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 };
  const h = { id: 'S', type: 'STOCK', quantity: 1, avg_cost: 100, buy_date: '2025-12-27' };
  const ca = { checked_from: '2021-12-01', checked_to: '2026-12-04', events: [] };
  const row = r => ({ symbol: 'S', rank: r, decision: r > 40 ? 'AVOID' : 'HOLD', asof: '2026-12-04', corporate_actions: ca, triage_inputs: { red_flags: [] } });
  // weeklyCheck: true = the file's close is the week's last session (the D22a rank exit is a weekly rule, WEB-07)
  const codes = (rk, close, w, hi, weekly = true) => W.sellAlerts(h, row(rk), close, { today: '2026-12-07', weightPct: w, highest: { value: hi }, rules, tax: { longTermMonths: 12 }, weeklyCheck: weekly }).map(a => a.code);
  assert.deepEqual(codes(45, 95, 3, 100), ['RANK_EXIT_DELAYED_FOR_LTCG']);
  assert.deepEqual(codes(45, 95, 3, 100, false), ['RANK_EXIT_PENDING'], 'a daily rank is a warning, never a SELL');
  assert.deepEqual(codes(52, 95, 3, 100, false), ['RANK_EXIT_PENDING']);
  assert.deepEqual(codes(52, 95, 3, 100), ['RANK_EXIT']);
  assert.ok(codes(45, 80, 3, 100).includes('STOP_LOSS_ENTRY'));
  assert.ok(codes(45, 80, 3, 100).includes('RANK_EXIT'), 'no LTCG delay when a stop-loss fired');
  assert.deepEqual(codes(5, 120, 11, 120), ['TRIM']);
});

// Review fixes (PR #8): red-flag levels (D20 / D22c / D22f) and stop-loss vs split/bonus (D22b).
for (const v of V.sell_alerts) {
  test(`${v.id}: ${v.note}`, () => {
    const alerts = W.sellAlerts(v.holding, v.row, v.close, v.ctx);
    const codes = alerts.map(a => a.code), by = Object.fromEntries(alerts.map(a => [a.code, a]));
    const e = v.expect;
    for (const c of e.codes_include || []) assert.ok(codes.includes(c), `missing ${c} in ${codes}`);
    for (const c of e.codes_exclude || []) assert.ok(!codes.includes(c), `unexpected ${c} in ${codes}`);
    if (e.no_sell) assert.ok(!alerts.some(a => a.severity === 'SELL'), `a SELL fired: ${codes}`);
    for (const [c, sev] of Object.entries(e.severity || {})) assert.equal(by[c].severity, sev, c);
    for (const [c, rule] of Object.entries(e.rule || {})) assert.equal(by[c].rule, rule, c);
    for (const [c, txt] of Object.entries(e.text_includes || {})) assert.ok(by[c].text.includes(txt), `${c}: ${by[c].text}`);
  });
}

for (const v of V.cost_basis) {
  test(`${v.id}: cost basis - ${v.note}`, () => {
    const r = W.costBasis(v.holding, v.row);
    assert.equal(r.status, v.expect.status);
    assert.equal(r.usable, ['AS_GIVEN', 'NONE', 'ADJUSTED'].includes(v.expect.status), 'usable');
    assert.equal(r.convention, v.holding.cost_basis === 'original' ? 'original' : 'broker_adjusted');
    if ('factor' in v.expect) assert.ok(close(r.factor, v.expect.factor, 1e-12), `factor ${r.factor}`);
    if (v.expect.entry === null) assert.equal(r.entry, null); else assert.ok(close(r.entry, v.expect.entry, 1e-9), `entry ${r.entry}`);
    if ('quantity' in v.expect) assert.equal(r.quantity, v.expect.quantity, 'quantity');
    if ('later_events' in v.expect) assert.equal(r.later_events.length, v.expect.later_events, 'later_events');
  });
}

// Step 3C (PR #11 website follow-up 7): a CONFIRMED flag on a stock nobody holds is not a bare SELL.
test('red-flag effect: CONFIRMED on a stock neither the model nor Sir holds -> avoid new buys', () => {
  const f = { symbol: 'SMPL_PHI', type: 'sebi_or_regulator_order', level: 'CONFIRMED', effect: 'SELL at the next open (D20, D22c)' };
  assert.equal(W.redFlagEffect(f, { actions: [], holdings: [] }), 'Avoid new buys; if you hold it: sell at the next open (D22c)');
  assert.equal(W.redFlagEffect(f, { actions: [{ symbol: 'SMPL_PHI', action: 'WATCH', rule: 'D20' }], holdings: [] }), W.AVOID_NEW_BUYS_EFFECT, 'a WATCH is not a model holding');
  assert.equal(W.redFlagEffect(f, { actions: [{ symbol: 'SMPL_PHI', action: 'SELL', rule: 'D22c' }] }), 'SELL at the next open (D20, D22c) - the model portfolio holds it');
  assert.equal(W.redFlagEffect(f, { holdings: [{ type: 'STOCK', id: 'SMPL_PHI' }] }), 'SELL at the next open (D20, D22c) - you hold it');
  assert.equal(W.redFlagEffect(f, { holdings: [{ type: 'MF', id: 'SMPL_PHI' }] }), W.AVOID_NEW_BUYS_EFFECT, 'a fund code is not a stock holding');
  const s = { symbol: 'SMPL_THETA', type: 'pledge_increase', level: 'SUSPECTED', effect: 'No new buys until confirmed or cleared (D20)' };
  assert.equal(W.redFlagEffect(s, {}), 'No new buys until confirmed or cleared (D20)');
  assert.equal(W.redFlagEffect({ symbol: 'X', level: 'SUSPECTED' }, {}), 'No new buys until confirmed or cleared (D20)');
});

test('rank exit on a liquidity-dropped row (rank null, AVOID) says why it has no rank', () => {
  const row = { rank: null, decision: 'AVOID', reasons: ['LIQUIDITY_BOTTOM_10PCT'], flags: ['LIQUIDITY_RANK_455'], triage_inputs: { red_flags: [] } };
  const h = { type: 'STOCK', id: 'SMPL_CHI', quantity: 1, avg_cost: 100, buy_date: '2025-01-01' };
  const a = W.sellAlerts(h, row, 100, { today: '2026-12-07', rules: { hold_rank: 40 }, weeklyCheck: true });
  const ex = a.find(x => x.code === 'RANK_EXIT');
  assert.ok(ex && ex.severity === 'SELL' && ex.text.includes('dropped by the liquidity screen, LIQUIDITY_BOTTOM_10PCT'), JSON.stringify(a));
  const daily = W.sellAlerts(h, row, 100, { today: '2026-12-07', rules: { hold_rank: 40 }, weeklyCheck: false });
  const pend = daily.find(x => x.code === 'RANK_EXIT_PENDING');
  assert.ok(pend && pend.severity === 'WATCH' && pend.text.includes('LIQUIDITY_BOTTOM_10PCT') && !daily.some(x => x.severity === 'SELL'), JSON.stringify(daily));
});

test('liquidity-dropped row with a published close (Step 4A): P&L basis and stop-loss still work', () => {
  // latest.json 2.1 now gives an unranked AVOID row components.price.close, asof and corporate_actions
  const row = { rank: null, decision: 'AVOID', reasons: ['LIQUIDITY_BOTTOM_10PCT'], flags: ['LIQUIDITY_RANK_470'],
    asof: '2026-12-08', components: { price: { close: 70 } }, triage_inputs: { red_flags: [] },
    corporate_actions: { checked_from: '2021-12-08', checked_to: '2026-12-08', events: [] } };
  const h = { type: 'STOCK', id: 'SMPL_ILQ', quantity: 10, avg_cost: 100, buy_date: '2026-03-02' };
  const close = row.components.price.close;
  const cb = W.costBasis(h, row);
  assert.equal(cb.status, 'AS_GIVEN');                                  // default convention: as the broker shows it
  assert.equal(W.costBasis({ ...h, cost_basis: 'original' }, row).status, 'NONE');
  const hist = { dates: ['2026-03-02', '2026-06-01', '2026-12-08'], closes: { SMPL_ILQ: [100, 120, 70] } };
  const high = W.highestCloseSince(hist, 'SMPL_ILQ', h.buy_date);
  assert.equal(high.value, 120);
  const a = W.sellAlerts(h, row, close, { today: '2026-12-09', highest: high, rules: { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20 }, weeklyCheck: true });
  const codes = a.map(x => x.code);
  assert.ok(codes.includes('STOP_LOSS_ENTRY') && codes.includes('STOP_LOSS_TRAIL') && codes.includes('RANK_EXIT'), JSON.stringify(codes));
  assert.ok(!codes.includes('COST_BASIS_CHECK'), 'corporate actions were checked over the holding');
});

// actions_valid_from display (latest.json 2.1, Step 4A; timing decided 9 Dec 2026). SYNTHETIC values only.
const VF = {
  PRE_OPEN: { session_date: '2026-12-07', open_ist: '2026-12-07T09:15:00+05:30', reason: 'PRE_OPEN', planned_session: '2026-12-07',
    run_finished_ist: '2026-12-04T20:05:00+05:30', signal_close: '2026-12-04', paper_orders_session: '2026-12-07',
    note: 'Signals use the close of 2026-12-04; published 2026-12-04 20:05 IST, before the 2026-12-07 09:15 open; valid from that open.' },
  MARKET_HOURS: { session_date: '2026-12-07', open_ist: '2026-12-07T09:15:00+05:30', reason: 'MARKET_HOURS', planned_session: '2026-12-07',
    run_finished_ist: '2026-12-07T10:36:00+05:30', signal_close: '2026-12-04', paper_orders_session: null,
    note: 'Signals use the close of 2026-12-04; published 10:36 IST while the market is open; prices have moved since - check the live price before ordering.' },
  AFTER_CLOSE: { session_date: '2026-12-28', open_ist: '2026-12-28T09:15:00+05:30', reason: 'AFTER_CLOSE', planned_session: '2026-12-24',
    run_finished_ist: '2026-12-25T10:00:00+05:30', signal_close: '2026-12-23', paper_orders_session: '2026-12-28',
    note: 'Signals use the close of 2026-12-23; published 2026-12-25 10:00 IST, after the 2026-12-24 session had closed; valid from the next open, 2026-12-28 09:15 IST.' },
};

test('valid-from PRE_OPEN shows nothing special', () => {
  const v = W.validFromView(VF.PRE_OPEN);
  assert.equal(v.kind, 'none'); assert.equal(v.text, '');
});

test('valid-from MARKET_HOURS (normal morning run) is a calm info line with the decided note', () => {
  const v = W.validFromView(VF.MARKET_HOURS);
  assert.equal(v.kind, 'info');
  assert.equal(v.text, 'Signals use the close of 2026-12-04; published 10:36 IST while the market is open; prices have moved since - check the live price before ordering.');
  // without the engine's note the page builds the same sentence from the fields
  const { note, ...bare } = VF.MARKET_HOURS;
  assert.equal(W.validFromView(bare).text, v.text);
});

test('valid-from AFTER_CLOSE is the only amber banner and names the next open', () => {
  const v = W.validFromView(VF.AFTER_CLOSE);
  assert.equal(v.kind, 'banner'); assert.equal(v.session_date, '2026-12-28');
  assert.ok(v.title.includes('valid from the next open, 2026-12-28'), v.title);
  assert.ok(v.text.includes('after the 2026-12-24 session had closed'), v.text);
  for (const r of ['PRE_OPEN', 'MARKET_HOURS']) assert.notEqual(W.validFromView(VF[r]).kind, 'banner', r);
});

test('valid-from missing, old or unknown codes show nothing', () => {
  for (const x of [null, undefined, {}, { reason: 'LATE_RUN', session_date: '2026-12-08' }, { reason: 'ON_TIME', session_date: '2026-12-07' },
    { ...VF.MARKET_HOURS, session_date: 'soon' }]) {
    assert.equal(W.validFromView(x).kind, 'none', JSON.stringify(x));
  }
});

// W5 algo order-ticket quantity: the same vectors run in Python (engine/tests/test_algo.py, engine/algo/sizing.py).
for (const v of V.algo_sizing) {
  test(`${v.id}: algo sizing - ${v.note}`, () => {
    const q = W.algoQuantity(v.capital, v.risk_pct, v.risk_per_share, v.max_weight_pct, v.price);
    if (v.expect === null) { assert.equal(q, null); return; }
    for (const [k, x] of Object.entries(v.expect)) assert.equal(q[k], x, k);
  });
}

test('algo capital comes only from the private profile (algo.capital_inr), never latest.json', () => {
  const sizing = { risk_per_trade_pct: 1, max_position_weight_pct: 10 };
  assert.equal(W.algoCapital(null, sizing), null);
  assert.equal(W.algoCapital({ allocation: { investable_cash: 1000000 } }, sizing), null);
  assert.deepEqual(W.algoCapital({ algo: { capital_inr: 500000 } }, sizing), { capital: 500000, risk_pct: 1, max_weight_pct: 10 });
  assert.deepEqual(W.algoCapital({ algo: { capital_inr: 500000, risk_per_trade_pct: 0.5 } }, sizing), { capital: 500000, risk_pct: 0.5, max_weight_pct: 10 });
});

// ---------------- batch 2 (audit of 9 Dec 2026) ----------------
// WEB-01: one cost convention per row. P&L, value, weight, the stop and triage all use the pair from W.position().
for (const v of V.cost_convention) {
  test(`${v.id}: cost convention - ${v.note}`, () => {
    const e = v.expect, pos = W.position(v.holding, v.row);
    assert.equal(pos.ok, e.ok); assert.equal(pos.cb.status, e.status);
    assert.equal(pos.quantity, e.quantity); assert.equal(pos.cost, e.cost);
    if (e.avg_cost === null) assert.equal(pos.avg_cost, null); else assert.ok(close(pos.avg_cost, e.avg_cost, 1e-9), `avg_cost ${pos.avg_cost}`);
    if (e.label) assert.equal(pos.label, e.label);
    const price = { value: v.close, source: 'TEST', asof: v.row.asof };
    const tri = W.triage(v.holding, price, v.row, v.today, 1000000, v.triage_opts);
    assert.equal(tri.decision, e.triage);
    for (const x of e.triage_reasons_include || []) assert.ok(tri.reasons.includes(x), `missing ${x} in ${tri.reasons}`);
    const goal = W.afterCostCheck(v.holding, v.close, v.today, V.constants['2026-12-04'], { row: v.row });
    if (!e.ok) {
      assert.equal(pos.holding, null); assert.equal(tri.value, undefined);
      assert.equal(goal.ok, false); assert.match(goal.reason, /^COST_BASIS_CHECK:/);
      assert.equal(W.sellAlerts(v.holding, v.row, v.close, { today: v.today, rules: v.rules }).some(a => a.code === 'COST_BASIS_CHECK'), true);
      return;
    }
    const value = pos.quantity * v.close;
    assert.ok(close(value, e.value), `value ${value}`); assert.ok(close(value - pos.cost, e.pnl), 'pnl');
    assert.ok(close((value / pos.cost - 1) * 100, e.pnl_pct, 0.005), `pnl% ${(value / pos.cost - 1) * 100}`);
    // triage and the after-cost check see the SAME numbers
    assert.ok(close(tri.value, e.value) && close(tri.cost, e.cost) && close(tri.pnl_pct, e.pnl_pct, 0.005), JSON.stringify(tri));
    assert.ok(goal.ok && close(goal.gross_gain, e.pnl) && close(goal.gross_pct, e.pnl_pct, 0.005), JSON.stringify(goal));
    const stop = W.stopDistance(pos.cb.entry, v.close, null, v.rules);
    assert.ok(close(stop.entry_stop, e.entry_stop), `stop ${stop.entry_stop}`); assert.equal(stop.entry_hit, e.entry_hit);
    const codes = W.sellAlerts(v.holding, v.row, v.close, { today: v.today, rules: v.rules }).map(a => a.code);
    assert.equal(codes.includes('STOP_LOSS_ENTRY'), e.entry_hit, `alerts ${codes}`);
  });
}

test('holdings.csv optional columns: cost_basis and mf_kind (blank = default; an unknown word is an error)', () => {
  const csv = 'type,id,name,quantity,avg_cost,buy_date,cost_basis,mf_kind\n' +
    'STOCK,SYNTH_A,A,100,520,2025-03-10,original,\nSTOCK,SYNTH_B,B,500,104,2025-03-10,,\nSTOCK,SYNTH_C,C,5,10,2025-03-10,Broker-Adjusted,equity\n' +
    'MF,120503,Fund,50.5,100,2026-06-01,,debt\nMF,120504,Fund2,10,100,2026-06-01,original,\nSTOCK,SYNTH_D,D,1,1,2025-03-10,adjusted,\nMF,120505,F,1,1,2026-06-01,,gold\n' +
    'STOCK,SYNTH_E,E,10,3000,2026-02-30,,\n';
  const r = W.parseHoldingsCsv(csv);
  assert.deepEqual(r.rows.map(x => [x.id, x.cost_basis, x.mf_kind]), [['SYNTH_A', 'original', null], ['SYNTH_B', 'broker_adjusted', null],
    ['SYNTH_C', 'broker_adjusted', null], ['120503', 'broker_adjusted', 'debt'], ['120504', 'broker_adjusted', 'equity']]);
  assert.deepEqual(r.errors, ['LINE_7_INVALID:cost_basis', 'LINE_8_INVALID:mf_kind', 'LINE_9_INVALID:buy_date']);
  // the old six-column file still parses, with the defaults
  const old = W.parseHoldingsCsv('type,id,name,quantity,avg_cost,buy_date\nSTOCK,SYNTH_A,A,1,2,2025-03-10\nMF,1,F,1,2,2025-03-10\n');
  assert.deepEqual(old.rows.map(x => [x.cost_basis, x.mf_kind]), [['broker_adjusted', null], ['broker_adjusted', 'equity']]);
  assert.deepEqual(W.OPTIONAL_HOLDINGS_COLUMNS, ['cost_basis', 'mf_kind']);
});

// WEB-17: a date must be a real calendar date
test('isDate rejects impossible dates (2026-02-30)', () => {
  for (const d of V.dates) assert.equal(W.isDate(d.s), d.valid, d.s);
  assert.equal(W.taxTerm('2026-02-30', '2026-12-09', 12).reason, 'BUY_DATE_MISSING');
});

// WEB-02: the stale banner
for (const v of V.freshness) {
  test(`${v.id}: freshness - ${v.note}`, () => {
    const f = W.freshnessView(v.latest, v.now), e = v.expect;
    assert.equal(f.stale, e.stale, JSON.stringify(f));
    if ('fresh_because' in e) assert.equal(f.fresh_because, e.fresh_because);
    if (e.expected_close) assert.equal(f.expected_close, e.expected_close);
    if (e.reason_includes) assert.ok(f.reasons.join(' | ').includes(e.reason_includes), f.reasons.join(' | '));
    if ('awaiting_morning_run' in e) { assert.equal(f.awaiting_morning_run, e.awaiting_morning_run); assert.equal(f.note !== '', e.awaiting_morning_run); }
    if (f.stale) assert.equal(f.awaiting_morning_run, false);
    assert.equal(f.stale, f.reasons.length > 0); assert.ok(f.text.startsWith(f.stale ? 'Stale: ' : 'Fresh: '), f.text);
  });
}
test('freshness: an ISO time works as "now"; a bad date is stale, never fresh', () => {
  const l = V.freshness[0].latest;
  assert.equal(W.freshnessView(l, '2026-12-09T08:30:00+05:30').stale, false);
  assert.equal(W.freshnessView(l, 'tomorrow').stale, true);
  assert.equal(W.prevWeekday('2026-12-07'), '2026-12-04'); assert.equal(W.prevWeekday('2026-12-09'), '2026-12-08');
});

// WEB-08: weight base; WEB-13: one LTCG exemption; WEB-10: algo exposure
for (const v of V.portfolio_totals) {
  test(`${v.id}: portfolio totals - ${v.note}`, () => {
    const t = W.portfolioTotals(v.rows), e = v.expect;
    for (const k of ['total', 'cost', 'weight_base', 'outside_base', 'unpriced_count', 'unpriced_cost', 'pnl']) assert.ok(close(t[k], e[k]), `${k} ${t[k]}`);
    assert.ok(close(t.pnl_pct, e.pnl_pct, 0.0001), `pnl_pct ${t.pnl_pct}`);
    e.weights.forEach((w, i) => { if (w === null) assert.equal(t.weights[i], null); else assert.ok(close(t.weights[i], w, 0.0001), `weight ${i} ${t.weights[i]}`); });
  });
}
test('PT1 through the TRIM rule: 8.35% of the full base is not a trim; the old priced-only 10.02% was', () => {
  const rules = { trim_above_weight_pct: 10, trim_to_weight_pct: 5 }, h = { type: 'STOCK', id: 'S', quantity: 1, avg_cost: 90000, buy_date: '2026-01-01' };
  const t = W.portfolioTotals(V.portfolio_totals[0].rows);
  const codes = w => W.sellAlerts(h, null, 100200, { today: '2026-12-09', weightPct: w, rules }).map(a => a.code);
  assert.ok(!codes(Math.round(t.weights[0] * 100) / 100).includes('TRIM'));
  assert.ok(codes(10.02).includes('TRIM'));
});
for (const v of V.ltcg_exemption) {
  test(`${v.id}: LTCG exemption - ${v.note}`, () => { assert.deepEqual(W.allocateLtcgExemption(v.rows, v.exemption_left), v.expect); });
}
test('after-cost check: the exemption share is used once, and a debt fund is not taxed as equity', () => {
  const tc = V.constants['2026-12-04'], h = { id: 'S', type: 'STOCK', quantity: 100, avg_cost: 1000, buy_date: '2025-06-01' };
  const a = W.afterCostCheck(h, 1300, '2026-12-04', tc, { ltcgExemptionRemaining: 20000 });
  assert.equal(a.term, 'LONG_TERM'); assert.equal(a.exemption_used, 20000);
  assert.ok(close(a.tax_if_sold, (30000 - 20000) * 0.125 * 1.04), `tax ${a.tax_if_sold}`);
  assert.equal(W.afterCostCheck(h, 1300, '2026-12-04', tc, {}).exemption_used, 0);
  const debt = W.afterCostCheck({ id: '1', type: 'MF', mf_kind: 'debt', quantity: 10, avg_cost: 100, buy_date: '2025-06-01' }, 120, '2026-12-04', tc, {});
  assert.equal(debt.ok, false); assert.match(debt.reason, /^DEBT_OR_LIQUID_FUND/);
  assert.equal(W.isSlabFund({ type: 'MF', mf_kind: 'liquid' }), true); assert.equal(W.isSlabFund({ type: 'MF', mf_kind: 'equity' }), false);
});
for (const v of V.algo_exposure) {
  test(`${v.id}: algo exposure - ${v.note}`, () => {
    const x = W.algoExposure(v.signals, v.max_weight_pct, v.max_positions);
    if (v.expect === null) { assert.equal(x, null); return; }
    for (const [k, y] of Object.entries(v.expect)) assert.equal(x[k], y, k);
  });
}

// WEB-14: papers and the outlook summary
test('papers read: never "4 of 4" when the papers were only partly read; a clipped summary ends at a sentence', () => {
  for (const v of V.papers_summary) {
    const p = W.papersSummary(v.papers);
    assert.equal(p.headline, v.expect.headline); assert.equal(p.detail, v.expect.detail); assert.equal(p.all_read, v.expect.all_read);
  }
  for (const v of V.sentence_end) assert.equal(W.sentenceEnd(v.text), v.expect);
});

// WEB-12 / WEB-19 (D13 reworded 9 Dec 2026): the planner never blocks the stock-model share on a backtest verdict
test('Planner: the satellite follows Sir\'s own split (D13: the backtest is a quality score, not a lock); default cap 20%', () => {
  const SRC = { source: 'TEST', asof: '2026-12-01' }, TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ppfAnnualCap: 150000, ...SRC };
  const base = { investable_cash: 1000000, equity_split: { index_pct: 70, flexi_pct: 20, satellite_pct: 10 } };
  const by = r => Object.fromEntries(r.buckets.map(b => [b.bucket, b]));
  for (const flag of [undefined, false, true]) {
    const r = W.allocate({ ...base, satellite_backtest_pass: flag }, {}, TAX, { today: '2026-12-07' });
    assert.equal(by(r).EQUITY_SATELLITE_STOCK_MODEL.amount, 100000, `satellite_backtest_pass ${flag}`);
    assert.ok(!r.warnings.some(w => /BACKTEST/.test(w)), r.warnings.join());
    assert.deepEqual(by(r).EQUITY_SATELLITE_STOCK_MODEL.staged, { first_pct: 25, first_amount: 25000, rest_amount: 75000 });
  }
  const capped = W.allocate({ ...base, equity_split: { index_pct: 50, flexi_pct: 20, satellite_pct: 30 } }, {}, TAX, { today: '2026-12-07' });
  assert.ok(capped.warnings.includes('SATELLITE_CAPPED_AT_20PCT')); assert.equal(by(capped).EQUITY_SATELLITE_STOCK_MODEL.amount, 200000);
  assert.equal(by(capped).EQUITY_INDEX_SIP.amount, 600000);
  const own = W.allocate({ ...base, satellite_cap_pct: 30, equity_split: { index_pct: 50, flexi_pct: 20, satellite_pct: 30 } }, {}, TAX, { today: '2026-12-07' });
  assert.equal(by(own).EQUITY_SATELLITE_STOCK_MODEL.amount, 300000); assert.ok(!own.warnings.some(w => /SATELLITE/.test(w)));
});

test('triage text takes the carry-forward years from the constants, never a typed number', () => {
  const tv8 = V.triage.find(t => t.id === 'TV8'), a = tv8.args;
  const noYears = { ...a.opts, tax: { ...a.opts.tax, lossCarryForwardYears: undefined } };
  const r = W.triage(a.holding, a.price, a.row, a.today, a.portfolio_value, noYears);
  assert.ok(!/\b8 years\b/.test(r.harvest_math) && r.harvest_math.includes('the years the law allows'), r.harvest_math);
  assert.equal(W.taxFromConstants(V.constants['2026-12-04']).lossCarryForwardYears, 8);
  const core = readFileSync(join(here, '..', 'assets', 'wealth_core.js'), 'utf8');
  assert.ok(!/forward 8 years/.test(core), 'no typed carry-forward period in wealth_core.js');
});
