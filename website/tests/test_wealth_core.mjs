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
const DAY_TIMES = JSON.parse(readFileSync(join(here, '..', 'data', 'day_times.json'), 'utf8'));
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

// ---------- batch B8 part 2: the maths behind the page fixes (SYNTHETIC numbers) ----------
test('AS-60: a ticket carries one DP charge per demat account, none where a SELL ticket already has it', () => {
  const o = { side: 'TRIM', symbol: 'SYNA', quantity: 20, prev_close: 100, live: null, rules: {}, tc: Object.values(V.constants)[0], today: '2026-12-22', long_term_months: 12, buy_date: '2025-01-01', dp_charge_inr: 10 };
  const one = W.orderTicket(o).cost, two = W.orderTicket({ ...o, dp_charges: 2 }).cost, none = W.orderTicket({ ...o, dp_charges: 0 }).cost;
  assert.deepEqual([one.dp_charge_inr, two.dp_charge_inr, none.dp_charge_inr], [10, 20, 0]);
  assert.ok(close(two.total_inr - one.total_inr, 10, 1e-6) && close(one.total_inr - none.total_inr, 10, 1e-6));
  assert.match(two.dp_text, /2 demat accounts x 10\.00/); assert.match(none.dp_text, /SELL ticket of the same demat/);
  const unset = W.orderTicket({ ...o, dp_charge_inr: null, dp_charges: 2 }).cost;
  assert.equal(unset.dp_charge_inr, null); assert.match(unset.dp_text, /not set/);      // never guessed
});
test('AS-70: one demat spelled with other capitals is one demat', () => {
  const r = W.parseHoldingsCsv('type,id,name,quantity,avg_cost,buy_date,account\nSTOCK,SYNA,A,10,100,2025-01-01,Demat-1\nSTOCK,SYNA,A,5,100,2025-02-01,demat-1\nSTOCK,SYNA,A,5,100,2025-02-01,Demat-2\nSTOCK,SYNA,A,5,100,2025-02-01,\n');
  assert.deepEqual(r.errors, []);
  assert.deepEqual(r.rows.map((x) => x.account), ['Demat-1', 'Demat-1', 'Demat-2', null]);
});
test('AS-70: the evidence bar "enough trades to propose" is only for A+ and B, the grades the proposal needs', () => {
  const g = { trades: 73, win_rate: 0.5, avg_net_return_pct: 1, profit_factor: 1.1 };
  const v = W.gradeSplitView({ status: 'ok', grades: { 'A+': g, B: g, WATCH: g, UNGRADED: g } });
  assert.deepEqual(v.rows.map((x) => x.bar), ['enough trades to propose', 'enough trades to propose', 'information only', 'information only']);
});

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
  // audit 21 Dec 2026 (06-11): since Dec 2025 a normal exit is also allowed after 15 years
  assert.match(r.buckets.find(b => b.bucket === 'NPS_TIER1').why, /exit at 60 or after 15 years/);
  assert.equal(by.EQUITY_INDEX_SIP, 315000); assert.equal(by.EQUITY_FLEXI_SIP, 135000); assert.equal(r.remaining, 0);
  const later = W.allocate(profile, RATES, TAX, { today: '2027-01-02' });
  assert.ok(later.warnings.some(w => w.startsWith('PPF_RATE_EXPIRED')), 'PPF rate must expire after its quarter');
});

test('Sell alerts: stop-loss, rank exit, LTCG delay, trim', () => {
  const rules = { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 10, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 };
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

// TR-1 (D125, Jay 17 Dec 2026): trim back to 10%. The target is read from sell_rules (latest.json), never typed in the
// code; a trim that sells 0 whole shares gives no TRIM verdict and no ticket (a WATCH note only).
test('TR-1 trim back to 10%: text from sell_rules, 12.4% sells down, 10.04% of 7 shares is a WATCH note (no ticket)', () => {
  const rules = { trim_above_weight_pct: 10, trim_to_weight_pct: 10 }, h = { type: 'STOCK', id: 'S', quantity: 100, avg_cost: 100, buy_date: '2026-01-01' };
  const al = (w, quantity) => W.sellAlerts(h, null, 100, { today: '2026-12-09', weightPct: w, quantity, rules });
  const big = al(12.4, 100).find(a => a.rule === 'D22d');
  assert.equal(big.code, 'TRIM');
  assert.ok(big.text.includes('trim back to 10%') && !/to 5%/.test(big.text), big.text);
  assert.equal(W.trimQuantity(100, 12.4, rules.trim_to_weight_pct), 21);
  // no quantity given (older callers): unchanged, TRIM
  assert.equal(al(10.04, undefined).find(a => a.rule === 'D22d').code, 'TRIM');
  // 7 shares at 10.04%: 0 whole shares to sell -> WATCH note, never a TRIM verdict or a ticket
  const tiny = al(10.04, 7).find(a => a.rule === 'D22d');
  assert.equal(tiny.code, 'TRIM_BELOW_ONE_SHARE'); assert.equal(tiny.severity, 'WATCH');
  assert.equal(W.holdingVerdict(al(10.04, 7), { holdingType: 'STOCK' }).verdict, 'WATCH');
  assert.equal(W.holdingVerdict(al(12.4, 100), { holdingType: 'STOCK' }).verdict, 'TRIM');
  // audit #4: rows of the file that did not come in make every weight too high: a note, never a sale; at or under the limit nothing
  const open_ = w => W.sellAlerts(h, null, 100, { today: '2026-12-09', weightPct: w, quantity: 100, notRead: 2, rules });
  assert.deepEqual(open_(12.4).filter(a => a.rule === 'D22d').map(a => [a.code, a.severity]), [['TRIM_NOT_CHECKED', 'WATCH']]);
  assert.equal(W.holdingVerdict(open_(12.4), { holdingType: 'STOCK' }).verdict, 'WATCH');
  assert.equal(open_(9.9).filter(a => a.rule === 'D22d').length, 0);
  // the ticket itself: 0 shares is not a usable ticket
  assert.equal(W.orderTicket({ side: 'TRIM', symbol: 'S', quantity: 0, prev_close: 100, live: 94, tc: V.constants['2026-12-04'] }).ok, false);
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
test('red-flag effect: CONFIRMED on a stock neither the model nor Jay holds -> avoid new buys', () => {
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
  // audit 1 (P2-8): the limit in rupees (D240) has its own reason, never 'data missing'
  const lim = Object.assign({}, row, { reasons: ['BELOW_TRADING_LIMIT'] });
  assert.ok(W.sellAlerts(h, lim, 100, { today: '2026-12-07', rules: { hold_rank: 40 }, weeklyCheck: true })
    .some(x => x.code === 'RANK_EXIT' && x.text.includes('dropped by the liquidity screen, BELOW_TRADING_LIMIT')));
  assert.equal(W.stockAnswer(lim).text, 'No place in the list: too little of it is traded.');
  const daily = W.sellAlerts(h, row, 100, { today: '2026-12-07', rules: { hold_rank: 40 }, weeklyCheck: false });
  // audit 1 (P3-4): a weekly check that did not take place is said on the holding too
  const missed = W.sellAlerts(h, row, 100, { today: '2026-12-21', rules: { hold_rank: 40 }, weeklyCheck: false, weeklyMissed: '2026-12-18' });
  assert.match(missed.find((x) => x.code === 'RANK_EXIT_PENDING').text, /weekly check of 2026-12-18 was missed, so this rule was not checked/);
  assert.doesNotMatch(daily.find((x) => x.code === 'RANK_EXIT_PENDING').text, /was missed/);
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
  assert.deepEqual(W.OPTIONAL_HOLDINGS_COLUMNS, ['cost_basis', 'mf_kind', 'algo_strategy', 'cost_basis_checked', 'account', 'dividends']);
  assert.deepEqual(old.rows.map(x => x.algo_strategy), [null, null]);        // blank = not an algo position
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
  const rules = { trim_above_weight_pct: 10, trim_to_weight_pct: 10 }, h = { type: 'STOCK', id: 'S', quantity: 1, avg_cost: 90000, buy_date: '2026-01-01' };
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
test('Planner: the satellite follows Jay\'s own split (D13: the backtest is a quality score, not a lock); default cap 20%', () => {
  const SRC = { source: 'TEST', asof: '2026-12-01' }, TAX = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ppfAnnualCap: 150000, ...SRC };
  const base = { investable_cash: 1000000, equity_split: { index_pct: 70, flexi_pct: 20, satellite_pct: 10 } };
  const SW_ON = { status: 'MET', tests: [{ id: 1, status: 'MET' }, { id: 2, status: 'MET' }, { id: 3, status: 'MET' }] };   // G070: these cases are about the split, with switch-on MET
  const by = r => Object.fromEntries(r.buckets.map(b => [b.bucket, b]));
  for (const flag of [undefined, false, true]) {
    const r = W.allocate({ ...base, satellite_backtest_pass: flag }, {}, TAX, { today: '2026-12-07', switch_on: SW_ON });
    assert.equal(by(r).EQUITY_SATELLITE_STOCK_MODEL.amount, 100000, `satellite_backtest_pass ${flag}`);
    assert.ok(!r.warnings.some(w => /BACKTEST/.test(w)), r.warnings.join());
    assert.deepEqual(by(r).EQUITY_SATELLITE_STOCK_MODEL.staged, { first_pct: 25, first_amount: 25000, rest_amount: 75000 });
  }
  const capped = W.allocate({ ...base, equity_split: { index_pct: 50, flexi_pct: 20, satellite_pct: 30 } }, {}, TAX, { today: '2026-12-07', switch_on: SW_ON });
  assert.ok(capped.warnings.includes('SATELLITE_CAPPED_AT_20PCT')); assert.equal(by(capped).EQUITY_SATELLITE_STOCK_MODEL.amount, 200000);
  assert.equal(by(capped).EQUITY_INDEX_SIP.amount, 600000);
  const own = W.allocate({ ...base, satellite_cap_pct: 30, equity_split: { index_pct: 50, flexi_pct: 20, satellite_pct: 30 } }, {}, TAX, { today: '2026-12-07', switch_on: SW_ON });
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

/* ================= Today's list (W7, audit batch 5) ================= */
// The same vectors run in Python (engine/tests/test_audit_b5_todays_list.py, test_b6a_review_fixes.py); the
// holding-verdict expected values were written by hand from the rules (section 10: D20, D22).
// Batch 6A.4: the confidence label is replaced by the 'Checks passed' pills (vectors checks_passed, check_inputs).
for (const v of V.checks_passed) {
  test(`6A.4 checks passed ${v.id}: ${v.note}`, () => { assert.deepEqual(W.checksPassed(v.inputs), v.expect); });
}
for (const v of V.check_inputs) {
  test(`6A.4 check inputs ${v.id}: ${v.note}`, () => { assert.deepEqual(W.checkInputs(v.latest, v.symbol), v.expect); });
}
test('6A.4 nothing upgrades: positive news or an expert BUY call never adds a PASS; not-read papers touch no other pill', () => {
  const base = V.checks_passed.find(v => v.id === 'CP1').inputs;
  const pos = W.checksPassed({ ...base, news: 'POSITIVE' }), neu = W.checksPassed({ ...base, news: 'NEUTRAL' });
  assert.deepEqual(pos, neu);
  const missing = W.checksPassed({ ...base, newspapers: 'MISSING', news: 'MISSING' });
  const others = r => r.pills.filter(p => p.id !== 'NEWSPAPERS');
  assert.deepEqual(others(missing), others(neu));
  for (const bad of [{ red_flag: 'CONFIRMED' }, { regime: 'RISK_OFF' }, { data: 'STALE' }, { series: 'BE' }, { liquidity: 'BOTTOM_10PCT' }]) {
    assert.ok(W.checksPassed({ ...base, ...bad }).passed < neu.passed, JSON.stringify(bad));
  }
  assert.equal(neu.pills.find(p => p.id === 'LIVE_PRICE').state, 'NOT_CHECKED');       // until step L.2
});
test('Today\'s list news status: POSITIVE / NEGATIVE / NEUTRAL / MISSING (NS1-NS12)', () => {
  for (const v of V.news_signal) assert.equal(W.newsSignal(v.row, v.overall), v.expect, v.id);
  // an expert BUY call counts only when its source has rank weight in the scorecard (D18); a SELL call always counts
  const s = W.newsScore({ expert_calls: [{ call: 'BUY', scorecard: null }, { call: 'SELL' }], news_balance: { POSITIVE: 1 } });
  assert.deepEqual([s.score, s.expert_buy_counted, s.expert_buy_shown, s.expert_sell, s.mentions], [0, 0, 1, 1, 3]);
});
for (const v of V.holding_verdict) {
  test(`Holding verdict ${v.id}${v.note ? ': ' + v.note : ''}`, () => {
    const r = W.holdingVerdict(v.alerts, { holdingType: v.holding_type });
    assert.deepEqual({ verdict: r.verdict, rules: r.rules, basis: r.basis }, v.expect);
    assert.equal(r.confidence, undefined);                       // 6A.4: no confidence label any more
  });
}
// G157 (AR-E16) / G159 (AR-W17): an engine watchlist row + a holding -> the row alerts (demerger / cash event) plus
// the other alerts of the case -> the verdict. The Python mirror runs the same group (test_audit_b5_todays_list.py).
for (const v of V.holding_rows || []) {
  test(`Holding row ${v.id}: ${v.note}`, () => {
    const alerts = [W.demergerAlert(v.holding, v.row), W.cashEventAlert(v.holding, v.row), W.priceJumpAlert(v.holding, v.row)].filter(Boolean).concat(v.extra_alerts || []);
    assert.deepEqual(alerts.map(a => a.code), v.expect.alert_codes);
    const r = W.holdingVerdict(alerts);
    assert.deepEqual({ verdict: r.verdict, basis: r.basis }, { verdict: v.expect.verdict, basis: v.expect.basis });
  });
}
// G158 (AR-E17): read dividend / rights amounts are adjusted (CASH_EVENT_FACTOR row flags), not gated - the entry for
// STOP_LOSS_ENTRY and the trailing peak are multiplied by the factors after the buy date.
for (const v of V.cash_factor_stops || []) {
  test(`Cash factor ${v.id}: ${v.note}`, () => {
    const factors = W.cashEventFactors(v.row);
    const highest = v.history ? W.highestCloseSince(v.history, v.holding.id, v.holding.buy_date, factors) : v.ctx.highest;
    if ('highest' in v.expect) assert.ok(close(highest.value, v.expect.highest, 1e-9), `highest ${highest.value}`);
    const sa = W.sellAlerts(v.holding, v.row, v.close, { ...v.ctx, highest });
    const alerts = [W.demergerAlert(v.holding, v.row), W.cashEventAlert(v.holding, v.row)].filter(Boolean).concat(sa);
    const codes = alerts.map(a => a.code), by = Object.fromEntries(alerts.map(a => [a.code, a]));
    for (const c of v.expect.codes_include) assert.ok(codes.includes(c), `missing ${c} in ${codes}`);
    for (const c of v.expect.codes_exclude) assert.ok(!codes.includes(c), `unexpected ${c} in ${codes}`);
    for (const [c, txt] of Object.entries(v.expect.text_includes || {})) assert.ok(by[c].text.includes(txt), `${c}: ${by[c].text}`);
    for (const [c, sev] of Object.entries(v.expect.severity || {})) assert.equal(by[c].severity, sev, c);
    for (const [c, rule] of Object.entries(v.expect.rule || {})) assert.equal(by[c].rule, rule, c);
    assert.ok(close(100 * W.cashEntryFactor(v.holding, v.row), v.expect.entry, 1e-9), 'entry factor');
    assert.equal(W.holdingVerdict(alerts).verdict, v.expect.verdict);
  });
}
test('cashEntryFactor: the one entry factor sellAlerts and My Portfolio\'s stop distance both use (G158)', () => {
  const row = { asof: '2026-12-04', flags: ['CASH_EVENT_FACTOR 2025-09-22 DIVIDEND 0.800000', 'CASH_EVENT_FACTOR 2026-08-14 DIVIDEND 0.975000',
    'CASH_EVENT_FACTOR 2026-12-05 DIVIDEND 0.5'] };
  const h = (buy) => ({ type: 'STOCK', id: 'X', quantity: 1, avg_cost: 100, buy_date: buy });
  assert.ok(close(W.cashEntryFactor(h('2024-06-03'), row), 0.8 * 0.975, 1e-12), 'both after the buy date; 12-05 is after the row date');
  assert.ok(close(W.cashEntryFactor(h('2026-01-02'), row), 0.975, 1e-12), 'only the one after the buy date');
  assert.equal(W.cashEntryFactor(h('2026-08-14'), row), 1, 'an ex-date on the buy date is not applied');
  // review I1 (changed on purpose): no buy date -> only the factors within 365 days before the row date (2025-09-22 is
  // 438 days back and left out)
  assert.ok(close(W.cashEntryFactor(h(undefined), row), 0.975, 1e-12), 'no buy date: the last year only');
  assert.equal(W.cashEntryFactor(h(undefined), { flags: row.flags }), 1, 'no row date: no window, no factor');
  const edge = { asof: '2026-12-04', flags: ['CASH_EVENT_FACTOR 2025-12-04 DIVIDEND 0.9', 'CASH_EVENT_FACTOR 2025-12-03 DIVIDEND 0.8'] };
  assert.ok(close(W.cashEntryFactor(h(undefined), edge), 0.9, 1e-12), '365 days back is inside, 366 is not');
  assert.equal(W.cashEntryFactor(h('2024-06-03'), null), 1);
  assert.equal(W.cashEntryFactor(h('2024-06-03'), { asof: '2026-12-04', flags: [] }), 1);
  // the STOP_LOSS_ENTRY alert and stopDistance on the same adjusted entry agree
  const rules = { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20 };
  const f = W.cashEntryFactor(h('2024-06-03'), row);
  const sd = W.stopDistance(100 * f, 63, null, rules);
  const al = W.sellAlerts(h('2024-06-03'), { ...row, rank: 5, decision: 'HOLD', triage_inputs: { red_flags: [] } }, 63, { today: '2026-12-07', rules });
  assert.equal(sd.entry_hit, al.some(a => a.code === 'STOP_LOSS_ENTRY'));
});
test('cashEventFactors reads only valid CASH_EVENT_FACTOR flags on or before the row date', () => {
  const row = { asof: '2026-12-04', flags: ['CASH_EVENT_FACTOR 2026-08-14 DIVIDEND 0.975000', 'CASH_EVENT_FACTOR 2026-12-05 DIVIDEND 0.9',
    'CASH_EVENT_FACTOR 2026-02-30 DIVIDEND 0.9', 'CASH_EVENT_FACTOR 2026-07-01 RIGHTS 1.2', 'CASH_EVENT_FACTOR 2026-07-02 RIGHTS 0',
    'CASH_EVENT_FACTOR 2026-07-03 RIGHTS abc', 'UNADJUSTED_CASH_EVENT 2026-07-04 DIVIDEND', 'CASH_EVENT_FACTOR 2026-07-05 RIGHTS 1'] };
  assert.deepEqual(W.cashEventFactors(row), [{ ex_date: '2026-07-05', kind: 'RIGHTS', factor: 1 }, { ex_date: '2026-08-14', kind: 'DIVIDEND', factor: 0.975 }]);
  assert.deepEqual(W.cashEventFactors(null), []);
  // without factors highestCloseSince is unchanged
  const h = { dates: ['2026-08-12', '2026-08-13', '2026-08-14'], closes: { X: [100, 120, 93.6] } };
  assert.equal(W.highestCloseSince(h, 'X', '2026-01-01').value, 120);
  assert.equal(W.highestCloseSince(h, 'X', '2026-01-01', []).value, 120);
});
test('Holding verdict: no alert that is not one of the sell rules can ever give SELL (fault 1 of the W7 branch)', () => {
  const codes = ['TRIM', 'RANK_EXIT_PENDING', 'RED_FLAG_SUSPECTED', 'RANK_EXIT_DELAYED_FOR_LTCG', 'NEWS_NEGATIVE', 'TRIAGE_REVIEW', 'ALGO_EXIT', 'ALGO_STOPPED',
    'ALGO_TARGET_HIT', 'PROFIT_ALERT', 'NEEDS_DATA', 'COST_BASIS_CHECK', 'DEMERGER_CHECK', 'ANYTHING_ELSE'];
  for (const code of codes) for (const severity of ['SELL', 'TRIM', 'WATCH', 'INFO']) {
    assert.notEqual(W.holdingVerdict([{ code, rule: 'x', severity }]).verdict, 'SELL', `${code} ${severity}`);
  }
  // TRIM is TRIM (D22d) and never becomes SELL, even next to watch notes
  assert.equal(W.holdingVerdict([{ code: 'TRIM', rule: 'D22d', severity: 'TRIM' }, { code: 'NEWS_NEGATIVE', rule: 'W6', severity: 'WATCH' }]).verdict, 'TRIM');
  // garbage in: nothing throws, nothing sells
  for (const bad of [null, undefined, [], [null, 7, 'x'], [{}]]) assert.notEqual(W.holdingVerdict(bad).verdict, 'SELL');
});
test('Holding verdict end to end from sellAlerts: the existing D22 alerts are used, not written twice', () => {
  const rules = { hold_rank: 40, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 10, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 };
  const h = { type: 'STOCK', id: 'SYNTH_A', quantity: 10, avg_cost: 100, buy_date: '2026-06-01', cost_basis: 'broker_adjusted' };
  const row = (rank, decision) => ({ symbol: 'SYNTH_A', rank, decision, reasons: [], flags: [], asof: '2026-12-04', triage_inputs: { red_flags: [] } });
  const run = (r, close, ctx) => W.holdingVerdict(W.sellAlerts(h, r, close, { today: '2026-12-07', rules, tax: { longTermMonths: 12 }, highest: { value: 110 }, redFlags: [], ...ctx }), { ranked: r && r.rank !== null });
  assert.equal(run(row(12, 'BUY'), 105, {}).verdict, 'HOLD');
  assert.deepEqual([run(row(12, 'BUY'), 81, {}).verdict, run(row(12, 'BUY'), 81, {}).rules], ['SELL', ['D22b']]);                 // 19% below entry
  // rank worse than 40 on a daily file is WATCH; SELL only at the weekly check (batch 2, RANK_EXIT vs RANK_EXIT_PENDING)
  assert.equal(run(row(60, 'AVOID'), 105, { weeklyCheck: false }).verdict, 'WATCH');
  assert.equal(run(row(60, 'AVOID'), 105, {}).verdict, 'WATCH');                                                                  // a file that does not say = daily
  assert.equal(run(row(60, 'AVOID'), 105, { weeklyCheck: true }).verdict, 'SELL');
  // above the trim level: TRIM, never SELL
  assert.deepEqual([run(row(12, 'BUY'), 105, { weightPct: 14 }).verdict, run(row(12, 'BUY'), 105, { weightPct: 14 }).rules], ['TRIM', ['D22d']]);
  // red flags: SUSPECTED is WATCH ("check before deciding"), CONFIRMED is SELL (D22c)
  const flag = level => [{ symbol: 'SYNTH_A', type: 'pledge_increase', level }];
  assert.equal(run(row(12, 'HOLD'), 105, { redFlags: flag('SUSPECTED') }).verdict, 'WATCH');
  assert.equal(run(row(12, 'HOLD'), 105, { redFlags: flag('CONFIRMED') }).verdict, 'SELL');
  assert.equal(run(row(12, 'HOLD'), 105, { redFlags: [{ symbol: 'SYNTH_A', type: 'pledge_increase' }] }).verdict, 'WATCH');      // no level = SUSPECTED
  // not in the data: WATCH, never HOLD "all clear"
  const none = W.holdingVerdict(W.sellAlerts(h, null, null, { today: '2026-12-07', rules }), { ranked: false });
  assert.equal(none.verdict, 'WATCH');
});
test('Algo position alerts (AP1-AP14) and news alerts (NP1-NP5)', () => {
  for (const v of V.algo_position_alerts) {
    assert.deepEqual(W.algoPositionAlerts(v.position, v.algo, v.asof).map(a => [a.code, a.severity, a.algo_position]), v.expect, v.id);
  }
  for (const v of V.news_position_alerts) assert.deepEqual(W.newsPositionAlerts(v.symbol, v.stock_news).map(a => [a.code, a.severity]), v.expect, v.id);
  for (const v of V.surveillance_position_alerts) assert.deepEqual(W.surveillancePositionAlerts(v.symbol, v.list).map(a => [a.code, a.severity]), v.expect, v.id);   // NR-3 (G022)
  // an algo exit on a row NOT marked as an algo position never sells; on a marked row it does
  const algo = { status: 'OK', signals: [{ symbol: 'SYNTH_A', strategy: 'trend_break', side: 'EXIT', status: 'ACTIVE', signal_at: '2026-12-04' }], open_signals: [] };
  const plain = W.algoPositionAlerts({ id: 'SYNTH_A', buy_date: '2026-06-01', algo_strategy: null }, algo, '2026-12-04');
  const marked = W.algoPositionAlerts({ id: 'SYNTH_A', buy_date: '2026-06-01', algo_strategy: 'donchian_55' }, algo, '2026-12-04');
  assert.equal(W.holdingVerdict(plain).verdict, 'WATCH');
  assert.equal(W.holdingVerdict(marked).verdict, 'SELL');
});
test('holdings.csv optional column algo_strategy (blank = not an algo position)', () => {
  const r = W.parseHoldingsCsv('type,id,name,quantity,avg_cost,buy_date,cost_basis,mf_kind,algo_strategy\n' +
    'STOCK,SYNTH_A,A,10,100,2026-11-23,,,donchian_55\nSTOCK,SYNTH_B,B,10,100,2026-11-23,,,\nSTOCK,SYNTH_C,C,10,100,2026-11-23,,,Donchian 55\n' +
    'MF,120503,F,1,100,2026-06-01,,,donchian_55\nSTOCK,SYNTH_D,D,1,1,2026-11-23,,,9bad!\n');
  assert.deepEqual(r.rows.map(x => [x.id, x.algo_strategy]), [['SYNTH_A', 'donchian_55'], ['SYNTH_B', null], ['SYNTH_C', 'donchian_55'], ['120503', null]]);
  assert.deepEqual(r.errors, ['LINE_6_INVALID:algo_strategy']);
});
test('Demerger after the buy date: no stop-loss and no trim across it (CODE-03), red flag still sells', () => {
  const h = { type: 'STOCK', id: 'SYNTH_A', quantity: 10, avg_cost: 100, buy_date: '2026-06-01' };
  const row = flags => ({ symbol: 'SYNTH_A', rank: 12, decision: 'HOLD', reasons: [], flags, asof: '2026-12-04' });
  assert.equal(W.demergerAlert(h, row([])), null);
  // before the buy date (G001, B1-1): the stop-loss and trim still apply, but the rank exit is not checked (the
  // engine's lookback still holds the false fall) -> a rank-only DEMERGER_CHECK
  const pre = W.demergerAlert(h, row(['DEMERGER_UNADJUSTED_REVIEW 2026-04-30']));
  assert.deepEqual([pre.code, pre.severity, pre.rule, pre.rank_only, pre.dates], ['DEMERGER_CHECK', 'WATCH', 'DATA', true, ['2026-04-30']]);
  assert.ok(/before your buy date/.test(pre.text) && /rank exit is not checked/.test(pre.text));
  const rankExit = { code: 'RANK_EXIT', rule: 'D22a', severity: 'SELL' };
  assert.equal(W.holdingVerdict([rankExit, pre]).verdict, 'WATCH');
  assert.equal(W.holdingVerdict([{ code: 'STOP_LOSS_ENTRY', rule: 'D22b', severity: 'SELL' }, pre]).verdict, 'SELL');
  assert.equal(W.demergerAlert({ ...h, type: 'MF' }, row(['DEMERGER_UNADJUSTED_REVIEW 2026-10-08'])), null);
  const d = W.demergerAlert(h, row(['DEMERGER_UNADJUSTED_REVIEW 2026-10-08']));
  assert.deepEqual([d.code, d.severity, d.rule, d.dates], ['DEMERGER_CHECK', 'WATCH', 'DATA', ['2026-10-08']]);
  assert.notEqual(d.rank_only, true);
  assert.equal(W.holdingVerdict([rankExit, d]).verdict, 'WATCH');                                        // G001: no false D22a
  assert.equal(W.demergerAlert({ ...h, buy_date: null }, row(['DEMERGER_UNADJUSTED_REVIEW 2026-04-30'])).code, 'DEMERGER_CHECK');   // no buy date: cannot rule it out
  assert.equal(W.demergerAlert(h, row(['DEMERGER_UNADJUSTED_REVIEW'])).code, 'DEMERGER_CHECK');           // no date in the flag
  const stop = { code: 'STOP_LOSS_ENTRY', rule: 'D22b', severity: 'SELL' }, trim = { code: 'TRIM', rule: 'D22d', severity: 'TRIM' };
  assert.equal(W.holdingVerdict([stop, trim]).verdict, 'SELL');
  assert.equal(W.holdingVerdict([stop, trim, d]).verdict, 'WATCH');
  assert.equal(W.holdingVerdict([d, { code: 'RED_FLAG_CONFIRMED', rule: 'D22c', severity: 'SELL' }]).verdict, 'SELL');
});
test('G134: an adjusted demerger keeps stop-loss and trim off for a lot bought before it until its cost basis is checked', () => {
  const h = { type: 'STOCK', id: 'SYNTH_A', quantity: 10, avg_cost: 660, buy_date: '2025-06-02', cost_basis_checked: false };
  const row = flags => ({ symbol: 'SYNTH_A', rank: 12, decision: 'HOLD', reasons: [], flags, asof: '2026-12-04' });
  const a = W.demergerAlert(h, row(['DEMERGER_ADJUSTED 2025-10-14']));
  assert.deepEqual([a.code, a.severity, a.rule, a.price_only, a.dates], ['DEMERGER_CHECK', 'WATCH', 'DATA', true, ['2025-10-14']]);
  assert.ok(/check cost basis/i.test(a.text) && /cost_basis_checked/.test(a.text));
  const stop = { code: 'STOP_LOSS_TRAIL', rule: 'D22b', severity: 'SELL' }, rankExit = { code: 'RANK_EXIT', rule: 'D22a', severity: 'SELL' };
  assert.equal(W.holdingVerdict([stop, a]).verdict, 'WATCH');                     // no false D22b on broker cost vs adjusted price
  assert.equal(W.holdingVerdict([rankExit, a]).verdict, 'SELL');                  // the rank is valid again: D22a applies
  assert.equal(W.demergerAlert({ ...h, buy_date: null }, row(['DEMERGER_ADJUSTED 2025-10-14'])).price_only, true);   // no buy date: fail closed
  assert.equal(W.demergerAlert({ ...h, cost_basis_checked: true }, row(['DEMERGER_ADJUSTED 2025-10-14'])), null);     // marked checked
  assert.equal(W.demergerAlert({ ...h, buy_date: '2025-10-14' }, row(['DEMERGER_ADJUSTED 2025-10-14'])), null);       // bought on/after it
  // an unadjusted demerger after the buy date still wins (it blocks the rank exit too)
  const both = W.demergerAlert({ ...h, buy_date: '2025-06-02' }, row(['DEMERGER_ADJUSTED 2025-10-14', 'DEMERGER_UNADJUSTED_REVIEW 2026-04-30']));
  assert.notEqual(both.price_only, true);
  assert.equal(W.holdingVerdict([rankExit, both]).verdict, 'WATCH');
  // holdings.csv column cost_basis_checked: yes = checked; blank = not; another word = error
  const r = W.parseHoldingsCsv('type,id,name,quantity,avg_cost,buy_date,cost_basis_checked\n' +
    'STOCK,SYNTH_A,A,10,660,2025-06-02,yes\nSTOCK,SYNTH_B,B,10,660,2025-06-02,\nSTOCK,SYNTH_C,C,10,660,2025-06-02,maybe\n');
  assert.deepEqual(r.rows.map(x => [x.id, x.cost_basis_checked]), [['SYNTH_A', true], ['SYNTH_B', false]]);
  assert.deepEqual(r.errors, ['LINE_4_INVALID:cost_basis_checked']);
});
test('G140: a large dividend / rights ex-date after the buy date keeps stop-loss and trim off; rank exit still applies', () => {
  const h = { type: 'STOCK', id: 'SYNTH_A', quantity: 10, avg_cost: 100, buy_date: '2026-06-01' };
  const row = flags => ({ symbol: 'SYNTH_A', rank: 12, decision: 'HOLD', reasons: [], flags, asof: '2026-12-04' });
  assert.equal(W.cashEventAlert(h, row([])), null);
  const a = W.cashEventAlert(h, row(['UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND']));
  assert.deepEqual([a.code, a.rule, a.severity, a.dates], ['CASH_EVENT_CHECK', 'DATA', 'WATCH', ['2026-08-14']]);
  assert.ok(/dividend/i.test(a.text));
  assert.equal(W.cashEventAlert(h, row(['UNADJUSTED_CASH_EVENT 2026-05-14 RIGHTS'])), null);         // before the buy date
  assert.equal(W.cashEventAlert({ ...h, buy_date: null }, row(['UNADJUSTED_CASH_EVENT 2026-05-14 RIGHTS'])).code, 'CASH_EVENT_CHECK');
  assert.equal(W.cashEventAlert({ ...h, type: 'MF' }, row(['UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND'])), null);
  const stop = { code: 'STOP_LOSS_TRAIL', rule: 'D22b', severity: 'SELL' }, rankExit = { code: 'RANK_EXIT', rule: 'D22a', severity: 'SELL' };
  assert.equal(W.holdingVerdict([stop, a]).verdict, 'WATCH');
  assert.equal(W.holdingVerdict([rankExit, a]).verdict, 'SELL');
});
test('Triage is a review on Today\'s list, never a sale by itself (D14)', () => {
  assert.equal(W.triageAlert(null), null);
  assert.equal(W.triageAlert({ decision: 'TURNAROUND_HOLD', step: 3 }), null);
  assert.equal(W.triageAlert({ decision: 'EXIT_HARVEST', step: 1 }), null);                                // step 1 = CONFIRMED flag = the D22c alert
  const a = W.triageAlert({ decision: 'EXIT_HARVEST', step: 2, pnl_pct: -22.5, reasons: ['BROKEN_TREND_AND_RANK_180'] });
  assert.deepEqual([a.code, a.severity, a.rule], ['TRIAGE_REVIEW', 'WATCH', 'D14']);
  assert.equal(W.holdingVerdict([a]).verdict, 'WATCH');
});
test('Position-size hint: D21 weight x your stock-model amount; only the rule without a profile', () => {
  const rules = { positions: 20, position_weight_pct: 5 };
  assert.deepEqual(W.positionSizeHint(rules, 100000), { ok: true, weight_pct: 5, positions: 20, amount: 5000 });
  assert.deepEqual(W.positionSizeHint(rules, null), { ok: true, weight_pct: 5, positions: 20, amount: null });
  assert.equal(W.positionSizeHint({}, 100000).ok, false);
});
test('Privacy: wealth_core.js makes no network call and stores nothing (holdings verdicts stay in the tab)', () => {
  const core = readFileSync(join(here, '..', 'assets', 'wealth_core.js'), 'utf8');
  for (const bad of ['fetch(', 'XMLHttpRequest', 'sendBeacon', 'localStorage', 'sessionStorage', 'indexedDB', 'document.cookie', 'WebSocket']) {
    assert.ok(!core.includes(bad), bad);
  }
});


// ---- batch 6A.1: STT out of the capital-gains basis and the sale deductions (vectors shared with Python)
test('6A.1 trade cost: STT split from the tax-deductible charges (same as costs_tax.trade_cost)', () => {
  for (const v of V.trade_cost) {
    const r = W.tradeCost(v.side, v.value, V.constants[v.on], { includeSlippage: v.include_slippage, bucket: v.bucket });
    assert.ok(close(r.stt_inr, v.expected_stt_inr, 1e-4), `stt ${r.stt_inr}`);
    assert.ok(close(r.tax_deductible_inr, v.expected_tax_deductible_inr, 1e-4), `deductible ${r.tax_deductible_inr}`);
    assert.ok(close(r.total_inr - r.stt_inr, r.tax_deductible_inr, 1e-3));
  }
});
for (const v of V.taxable_gain) {
  test(`6A.1 ${v.id}: ${v.note}`, () => {
    const s = v.sell, b = v.buy;
    const sc = W.tradeCost('sell', s.value, V.constants[s.on], { includeSlippage: s.include_slippage, bucket: s.bucket });
    const bc = W.tradeCost('buy', b.value, V.constants[b.on], { includeSlippage: b.include_slippage, bucket: b.bucket });
    const g = W.taxableGain(s.value, sc, v.purchase_value, bc, v.share);
    assert.ok(close(g, v.expect.taxable_gain, 1e-3), `${g} vs ${v.expect.taxable_gain}`);
    assert.ok(close(g - v.expect.gain_if_stt_were_deducted, sc.stt_inr + v.share * bc.stt_inr, 1e-3));
  });
}
test('6A.1 after-cost check: STT never lowers the taxable gain (tax on the gain before any charge)', () => {
  for (const v of V.after_cost) {
    const r = W.afterCostCheck(v.holding, v.close, v.today, V.constants[v.constants_date]);
    const gain = v.holding.quantity * (v.close - v.holding.avg_cost);
    const tax = W.taxFromConstants(V.constants[v.constants_date]);
    const rate = r.term === 'LONG_TERM' ? tax.ltcgRatePct : tax.stcgRatePct;
    assert.ok(close(r.tax_if_sold, Math.max(0, gain) * rate / 100 * (1 + tax.cessPct / 100)), `${r.tax_if_sold}`);
  }
});

// ---------- batch O (10 Dec 2026) ----------
test('O.2 killed/failed morning run: the banner names the failed step and the retry time', () => {
  const rs = { schema: 'run_status 1', status: 'FAILED', mode: 'morning', failed_step: 'Build latest.json (real sources, schema 2.1)',
    failed_at_ist: '2026-12-11T10:36+05:30', retry_at_ist: '2026-12-11T10:41+05:30', attempt: 1, max_attempts: 2, note: 'One automatic retry.' };
  const older = { generated_at_ist: '2026-12-10T19:40:02+05:30' };
  const v = W.runStatusView(rs, older, '2026-12-11');
  assert.equal(v.show, true);
  assert.match(v.text, /Failed step: Build latest\.json/);
  assert.match(v.text, /Failed at 10:36 IST \(attempt 1 of 2\)/);
  assert.match(v.text, /Automatic retry at 10:41 IST/);
  assert.equal(v.retry_at, '10:41');
  // attempt 2 failed: no retry left
  const v2 = W.runStatusView({ ...rs, attempt: 2, retry_at_ist: null, failed_step: 'run killed or cancelled (timeout or runner lost)' }, older, '2026-12-11');
  assert.equal(v2.show, true);
  assert.match(v2.text, /run killed or cancelled/);
  assert.match(v2.text, /No automatic retry left/);
});

test('O.2 banner hides once a newer list is out, on another day, and for the committed NONE file', () => {
  const rs = { status: 'FAILED', mode: 'morning', failed_step: 'Mode', failed_at_ist: '2026-12-11T10:36+05:30',
    retry_at_ist: '2026-12-11T10:41+05:30', attempt: 1, max_attempts: 2 };
  assert.equal(W.runStatusView(rs, { generated_at_ist: '2026-12-11T10:44:10+05:30' }, '2026-12-11').show, false);
  assert.equal(W.runStatusView(rs, null, '2026-12-12').show, false);
  assert.equal(W.runStatusView({ status: 'NONE', mode: 'morning', failed_at_ist: null }, null, '2026-12-11').show, false);
  assert.equal(W.runStatusView(null, null, '2026-12-11').show, false);
});

test('O.4 an expired tax constant is blocked (null), never the stale value', () => {
  const tc = { values: {
    ppf_rate: { value: 0.071, effective_from: '2026-10-01', valid_until: '2026-12-31', expired: true },
    stcg_rate: { value: 0.2, effective_from: '2024-07-23', valid_until: '2027-03-31', expired: false },
    sebi_fee_rate: { value: 0.000001, effective_from: '2020-01-01', review_by: '2026-01-01', expired: true } } };
  assert.equal(W.tcv(tc, 'ppf_rate'), null);
  assert.equal(W.tcv(tc, 'sebi_fee_rate'), null);
  assert.equal(W.tcv(tc, 'stcg_rate'), 0.2);
  assert.deepEqual(W.expiredConstants(tc), [{ key: 'ppf_rate', since: '2026-12-31' }, { key: 'sebi_fee_rate', since: '2026-01-01' }]);
  assert.equal(W.taxFromConstants({ values: { stcg_rate: { value: 0.2, expired: true } } }).stcgRatePct, null);
});

const SW_MET = { status: 'MET', tests: [{ id: 1, status: 'MET' }, { id: 2, status: 'MET' }, { id: 3, status: 'MET' }] };   // AR-W01: a BUY quantity needs switch_on MET
// Batch B3 L.3 / L.4: order tickets, limit price (judgement), holdings as-of date, backup file (browser only).
for (const v of V.safe_limit) test(`${v.id}: ${v.note}`, () => assert.deepEqual(W.safeLimit(v.side, v.prev_close, v.live), v.expect));
for (const v of V.trim_quantity) test(`${v.id}: trim quantity`, () => assert.equal(W.trimQuantity(v.quantity, v.weight_pct, v.trim_to_pct, v.cash_in_base), v.expect));
for (const v of V.order_ticket) {
  test(`${v.id}: ${v.note}`, () => {
    const t = W.orderTicket({ ...v.input, tc: V.constants[v.input.constants_date] });
    if (v.expect) assert.deepEqual(t, v.expect);
    for (const [k, x] of Object.entries(v.expect_keys || {})) assert.deepEqual(t[k], x, k);
  });
}
for (const v of V.holdings_asof) test(`${v.id}: holdings as-of ${v.asof}`, () => assert.deepEqual(W.holdingsAsOfView(v.asof, v.today), v.expect));
for (const v of V.backup_doc) test(`${v.id}: ${v.note}`, () => assert.deepEqual(W.backupDoc(v.profile, v.holdings, v.saved_ist), v.expect));

test('L.3 tickets: never above the max safe limit, DP charge only from the profile, nothing guessed', () => {
  const tc = V.constants['2026-12-04'];
  const buy = W.orderTicket({ side: 'BUY', symbol: 'X', prev_close: 100, live: 110, tc, rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 }, sizing: { capital: 1000000, risk_pct: 1 }, switch_on: SW_MET });
  assert.ok(buy.limit.price <= 100 * 1.025 + 1e-9 && buy.limit.price <= 110 * 1.005 + 1e-9);
  assert.equal(buy.cost.dp_charge_inr, 0);
  const sell = W.orderTicket({ side: 'SELL', symbol: 'X', quantity: 10, prev_close: 100, live: null, tc });
  assert.equal(sell.cost.dp_charge_inr, null);
  assert.match(sell.cost.text, /DP charge not set/);
  assert.equal(sell.limit.price, null);                                    // AUD-A-04: no limit above a gap-down
  assert.match(sell.limit.text, /limit not set - check the live price/);
  assert.match(sell.cost.text, /at the previous close \(estimate: no limit set\)/);
  // the engine's own DP constant is never used in a ticket: brokerage, taxes and fees are the same with or without it
  const withDp = W.orderTicket({ side: 'SELL', symbol: 'X', quantity: 10, prev_close: 100, tc, dp_charge_inr: 0 });
  assert.equal(withDp.cost.fees_inr, sell.cost.fees_inr);
  assert.equal(W.orderTicket({ side: 'HOLD', symbol: 'X' }).reason, 'SIDE_INVALID');
  const txt = W.ticketListText([buy, sell, { ok: false, text: 'x' }], { signal_close: '2026-12-10' });
  assert.match(txt, /research only/);
  assert.equal(txt.split('\n').length, 4);
});

test('L.3 the browser limit factors equal engine/config/live_guard.json limit_price', () => {
  const cfg = JSON.parse(readFileSync(join(here, '..', '..', 'engine', 'config', 'live_guard.json'), 'utf8')).limit_price;
  assert.equal(W.LIMIT_CFG.prev_close_factor, cfg.prev_close_factor);
  assert.equal(W.LIMIT_CFG.live_factor, cfg.live_factor);
  assert.equal(W.LIMIT_CFG.sell_live_factor, cfg.sell_live_factor);                  // AUD-A-04
  assert.equal(cfg.basis, 'judgement');
});

// AUD-A-04 (audit A, 12 Dec 2026): a SELL / TRIM limit never sits above a possible gap-down.
test('AUD-A-04 sell limit: live x 0.995 with a live price; not set without one; never from the previous close', () => {
  for (const prev of [100, 500, 1234.5]) {
    const none = W.safeLimit('SELL', prev, null);
    assert.equal(none.price, null);
    assert.equal(none.text, W.SELL_NO_LIVE_TEXT);
    assert.match(none.text, /urgent exit \(stop-loss \/ CONFIRMED red flag\): set the limit about 0\.5% below the live price or use a market order/i);
  }
  // a 6% gap-down: the limit follows the live price, below it, so the exit fills
  const gap = W.safeLimit('SELL', 100, 94);
  assert.ok(gap.price <= 94 && gap.price === 93.53, String(gap.price));
  const t = W.orderTicket({ side: 'TRIM', symbol: 'X', quantity: 7, prev_close: 100, live: 94, tc: V.constants['2026-12-04'] });
  assert.equal(t.limit.price, 93.53);
  assert.equal(t.value_inr, 654.71);
  assert.doesNotMatch(t.cost.text, /estimate/);
});

// ---------------- DH-2 order helpers (G146, G149 info line, G150, G151 / S15). Display only; never an order (AD8). ----------------
for (const v of V.monthly_closes) test(`${v.id}: ${v.note}`, () => assert.deepEqual(W.monthlyCloses(v.dates, v.closes), v.expect));
for (const v of V.gtt_numbers) {
  test(`${v.id}: ${v.note}`, () => {
    const g = W.gttNumbers(v.prev_close, v.live, W.LIMIT_CFG, v.stop_pct, v.tick_table);
    for (const [k, x] of Object.entries(v.expect)) assert.deepEqual(g[k], x, k);
    for (const s of v.note_includes || []) assert.ok(g.note.includes(s), `note lacks "${s}": ${g.note}`);
    if (g.ok) {
      assert.ok(g.buy_limit <= W.safeLimit('BUY', v.prev_close, v.live).price + 1e-9, 'never above the safe ceiling');
      assert.ok(g.stop_trigger >= g.buy_limit * (1 - v.stop_pct / 100) - 1e-9, 'never more than the rule below the buy limit');
      assert.match(g.text, /a GTT does not trail/);
    }
  });
}
for (const v of V.risk_sizing) {
  test(`${v.id}: ${v.note}`, () => {
    const q = W.riskQuantity(v.input);
    for (const [k, x] of Object.entries(v.expect)) assert.deepEqual(q[k], x, k);
  });
}
for (const v of V.chart_stop) {
  test(`${v.id}: ${v.note}`, () => {
    const c = W.chartStopInfo(v.lows, v.atr, v.entry, { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20 });
    for (const [k, x] of Object.entries(v.expect)) assert.deepEqual(c[k], x, k);
    assert.match(c.text, /the rule stop stays 18% \/ 20% \(D22b\)/);
    if (!c.ok) assert.match(c.text, /not available/);
  });
}
test('chart_stop_is_information_only: the ticket quantity and GTT numbers ignore the chart stop (risk_sizing_uses_ticket_stop_not_info_stop)', () => {
  const tc = V.constants['2026-12-04'];
  const o = { side: 'BUY', symbol: 'SYN_A', prev_close: 100, live: 101, tc, rules: { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10 },
    sizing: { capital: 1000000, risk_pct: 1, max_stock_pct: null, d22d_cap_pct: 10, free_cash: null }, switch_on: SW_MET };
  const plain = W.orderTicket(o), withInfo = W.orderTicket({ ...o, chart_stop: W.chartStopInfo([95, 96, 97, 98, 99, 100, 99, 98, 97, 96], 2, 101.5, o.rules) });
  assert.equal(plain.quantity, 547);                         // floor(10,000 / (101.50 - 83.23))
  assert.equal(plain.gtt.buy_limit, 101.5);
  assert.equal(plain.gtt.stop_trigger, 83.23);
  assert.equal(plain.sizing.binding, 'RISK');
  assert.equal(withInfo.quantity, plain.quantity);
  assert.deepEqual(withInfo.gtt, plain.gtt);
  assert.deepEqual(withInfo.sizing, plain.sizing);
  assert.match(plain.text, /risk Rs 9993\.69/);
});
test('DH-2 BUY ticket without capital: no quantity, says why; the GTT numbers still show', () => {
  const t = W.orderTicket({ side: 'BUY', symbol: 'SYN_B', prev_close: 250, live: null, tc: V.constants['2026-12-04'],
    rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 }, sizing: { capital: null, risk_pct: 1, d22d_cap_pct: 10 }, switch_on: SW_MET });
  assert.equal(t.ok, false);
  assert.equal(t.quantity, null);
  assert.match(t.notes.join(' '), /load your profile/);
  assert.equal(t.gtt.buy_limit, 256.25);
  assert.match(t.gtt.note, /check the live price first/);
});
test('DH-2 NSE quote link: the spec format, symbol URL-encoded; the site never fetches it', () => {
  assert.equal(W.nseQuoteUrl('INFY'), 'https://www.nseindia.com/get-quotes/equity?symbol=INFY');
  assert.equal(W.nseQuoteUrl('M&M'), 'https://www.nseindia.com/get-quotes/equity?symbol=M%26M');
  assert.equal(W.nseQuoteUrl('BAJAJ-AUTO'), 'https://www.nseindia.com/get-quotes/equity?symbol=BAJAJ-AUTO');
  assert.equal(W.nseQuoteUrl(''), null);
  assert.equal(W.nseQuoteUrl(null), null);
});
// ---------------- Check 2 fixes (17 Dec 2026): AR-W01 ticket part, AR-W21, AR-W22 ----------------
test('AR-W22 NSE quote link: none for the invented SAMPLE symbols (SMPL_), real symbols unchanged', () => {
  assert.equal(W.nseQuoteUrl('SMPL_ALPHA'), null);
  assert.equal(W.nseQuoteUrl('SMPL_'), null);
  assert.equal(W.nseQuoteUrl('INFY'), 'https://www.nseindia.com/get-quotes/equity?symbol=INFY');
  assert.equal(W.nseQuoteUrl('XSMPL_A'), 'https://www.nseindia.com/get-quotes/equity?symbol=XSMPL_A');
});
for (const v of V.switch_on_gate) {
  test(`${v.id}: ${v.note}`, () => {
    const g = W.switchOnGate(v.block);
    assert.equal(g.met, v.expect.met);
    assert.equal(g.text, v.expect.text);
    if (!g.met) assert.ok(typeof g.reason === 'string' && g.reason.length > 0, 'a reason is named');
  });
}
test('AR-W01 (D39): the exact model-only text; a NOT_MET or missing switch_on BUY ticket carries no quantity anywhere', () => {
  assert.equal(W.SWITCH_ON_OFF_TEXT, 'model only, 0% real money until switch-on (D39)');
  const base = { side: 'BUY', symbol: 'SYN_A', prev_close: 100, live: 101, tc: V.constants['2026-12-04'],
    rules: { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10 }, sizing: { capital: 1000000, risk_pct: 1, d22d_cap_pct: 10 } };
  for (const sw of [undefined, null, 'MET', { status: 'NOT_MET' }, { status: 'MET', tests: 'x' }]) {
    const t = W.orderTicket({ ...base, switch_on: sw });
    assert.equal(t.quantity, null);
    assert.equal(t.ok, false);
    assert.deepEqual(t.notes, [W.SWITCH_ON_OFF_TEXT]);
    assert.equal(t.sizing.quantity, null);
    assert.doesNotMatch(t.text, /547|shares/);
    assert.match(t.text, /qty \? .*model only, 0% real money until switch-on \(D39\)/);
    assert.equal(t.gtt.buy_limit, 101.5);                                  // the GTT numbers still show
    assert.equal(W.ticketListText([t], { signal_close: '2026-12-04' }).split('\n').length, 2);   // never in the copy list
  }
  assert.equal(W.orderTicket({ ...base, switch_on: SW_MET }).quantity, 547);
  // a SELL / TRIM ticket is never gated: it is about money already in
  assert.equal(W.orderTicket({ side: 'SELL', symbol: 'X', quantity: 10, prev_close: 100, live: 99, tc: V.constants['2026-12-04'] }).quantity, 10);
});

test('AR-W21 profileMaxStockPct: the raw caps.max_stock_pct reaches riskQuantity; null or absent = not set', () => {
  assert.equal(W.profileMaxStockPct(null), null);
  assert.equal(W.profileMaxStockPct({}), null);
  assert.equal(W.profileMaxStockPct({ caps: 'x' }), null);
  assert.equal(W.profileMaxStockPct({ caps: {} }), null);
  assert.equal(W.profileMaxStockPct({ caps: { max_stock_pct: null } }), null);
  assert.equal(W.profileMaxStockPct({ caps: { max_stock_pct: 4 } }), 4);
  for (const bad of [0, -1, 'abc', true, [], {}]) {
    assert.deepEqual(W.profileMaxStockPct({ caps: { max_stock_pct: bad } }), bad);
    const q = W.riskQuantity({ capital: 1000000, risk_pct: 1, buy_limit: 101.5, stop_price: 83.23, d22d_cap_pct: 10, max_stock_pct: bad });
    assert.equal(q.quantity, null, String(bad));
    assert.deepEqual(q.missing, ['MAX_STOCK_PCT_INVALID']);
  }
});

// ---------------- DH-2b fix round 2 (lead ruling): the BUY helpers use the stock's own NSE tick (todays_list.buy[].nse_tick) ----------------
for (const v of V.tick_for_edges) {
  test(`${v.id}: ${v.note}`, () => {
    for (const [price, tick] of v.cases) assert.equal(W.tickFor(price, v.table), tick, String(price));
  });
}
for (const v of V.row_tick_table) {
  test(`${v.id}: ${v.note}`, () => {
    if (v.nse_ticks) for (const x of v.nse_ticks) assert.equal(W.rowTickTable(x, v.today), v.expect, JSON.stringify(x));
    else if (v.cases) for (const c of v.cases) assert.equal(W.rowTickTable(c.nse_tick, c.today), v.expect, JSON.stringify(c));
    else assert.deepEqual(W.rowTickTable(v.nse_tick, v.today), v.expect);
  });
}
for (const v of V.gtt_row_tick) {
  test(`${v.id}: ${v.note}`, () => {
    const g = W.gttNumbers(v.prev_close, v.live, W.LIMIT_CFG, v.stop_pct, W.rowTickTable(v.nse_tick, v.today), W.rowTickNote(v.nse_tick, v.today));
    for (const [k, x] of Object.entries(v.expect)) assert.deepEqual(g[k], x, k);
    for (const s of v.note_includes || []) assert.ok(g.note.includes(s), `note lacks "${s}": ${g.note}`);
    for (const s of v.note_excludes || []) assert.ok(!g.note.includes(s), `note has "${s}": ${g.note}`);
    if (g.ok && g.tick) {
      const lim = W.safeLimit('BUY', v.prev_close, v.live).price;
      assert.ok(g.buy_limit <= lim + 1e-9 && lim - g.buy_limit < g.tick, 'buy limit = the safe ceiling rounded DOWN to the row tick');
      const raw = g.buy_limit * (1 - v.stop_pct / 100);
      assert.ok(g.stop_trigger >= raw - 1e-9 && g.stop_trigger - raw < g.tick, 'stop trigger = rounded UP to the row tick');
      assert.ok(Math.abs(g.buy_limit / g.tick - Math.round(g.buy_limit / g.tick)) < 1e-6 && Math.abs(g.stop_trigger / g.tick - Math.round(g.stop_trigger / g.tick)) < 1e-6, 'both on the tick grid');
    }
  });
}
test('DH-2b: tick source labels are short (never the long URL in a phone cell)', () => {
  assert.equal(W.tickSourceLabel('https://nsearchives.nseindia.com/content/circulars/CMTR67133.pdf'), 'NSE/CMTR/67133');
  assert.equal(W.tickSourceLabel('https://example.invalid/a/b/table.json?x=1'), 'table.json');
  assert.equal(W.tickSourceLabel('TEST INPUT - not NSE'), 'TEST INPUT - not NSE');
  assert.equal(W.tickSourceLabel(null), '');
});

// RN-5 (G071 page, G132 overlap (a) + (c), G155 / S12): the MF review card's pure functions
for (const v of V.mf_review) {
  test(`${v.id}: ${v.note}`, () => {
    const r = W.mfReview(v.holdings, v.ctx), e = v.expect;
    if ('status' in e) assert.equal(r.status, e.status);
    assert.equal(r.rows.length, e.rows.length);
    e.rows.forEach((x, i) => {
      const g = r.rows[i];
      assert.equal(g.code, x.code);
      if ('category' in x) assert.equal(g.category, x.category);
      if ('guidance_code' in x) assert.equal(g.guidance.code, x.guidance_code);
      if ('reasons' in x) assert.deepEqual(g.guidance.reasons, x.reasons);
      if ('members_source' in x) assert.equal(g.members.source, x.members_source);
      if ('members_reason' in x) assert.equal(g.members.reason, x.members_reason);
      if ('text_includes' in x) assert.ok(g.members.text.includes(x.text_includes), g.members.text);
      if ('check_rolling_3y_median' in x) assert.equal(g.check.rolling_3y.median_pct, x.check_rolling_3y_median);
      if ('same_index' in x) {
        if (x.same_index === null) assert.equal(g.same_index, null);
        else for (const [k, val] of Object.entries(x.same_index)) assert.ok(typeof val === 'number' ? close(g.same_index[k], val, 1e-9) : g.same_index[k] === val, k);
      }
      assert.ok(g.guidance.text.length > 0);
    });
    assert.equal(r.pairs.length, e.pairs.length);
    e.pairs.forEach((x, i) => { for (const [k, val] of Object.entries(x)) assert.deepEqual(r.pairs[i][k], val, k); });
    for (const p of r.pairs) assert.ok(typeof p.text === 'string' && p.text.length > 0);
    if ('no_members' in e) assert.deepEqual(r.no_members.map(x => ({ code: x.code, reason: x.reason })), e.no_members);
  });
}
for (const v of V.fund_portfolio_csv) {
  test(`${v.id}: ${v.note}`, () => {
    const r = W.parseFundPortfolioCsv(v.text), e = v.expect;
    assert.deepEqual(r.errors, e.errors);
    assert.equal(r.skipped, e.skipped); assert.equal(r.weighted, e.weighted); assert.equal(r.total_weight_pct, e.total_weight_pct);
    if ('status' in e) assert.equal(r.status, e.status);
    if ('weight_unreadable' in e) assert.equal(r.weight_unreadable, e.weight_unreadable);
    if ('warnings' in e) assert.deepEqual(r.warnings, e.warnings);
    assert.equal(r.rows.length, e.rows.length);
    e.rows.forEach((x, i) => { for (const [k, val] of Object.entries(x)) assert.equal(r.rows[i][k], val, k); });
    if (v.text2) {
      const r2 = W.parseFundPortfolioCsv(v.text2);
      assert.deepEqual(r2.errors, v.expect2_errors);
      for (const [k, val] of Object.entries(v.expect2 || {})) assert.equal(r2[k], val, k);
    }
    if (v.overlap_with) {
      const o = W.fundOverlap({ label: 'file', members: r.rows, weighted: r.weighted }, v.overlap_with);
      for (const [k, val] of Object.entries(v.overlap_expect)) assert.deepEqual(o[k], val, k);
    }
  });
}
test('RN-5 overlap: an empty side is refused with the reason, never 0% overlap', () => {
  const r = W.fundOverlap({ label: 'A', members: [] }, { label: 'B', members: [{ symbol: 'X' }] });
  assert.equal(r.ok, false); assert.equal(r.reason, 'NO_MEMBERS'); assert.equal(r.common_count, undefined);
  assert.deepEqual(W.parseFundPortfolioCsv('').errors, ['EMPTY_FILE']);
});
test('G228 (Jay, 22 Dec 2026): no new money in an index fund 0.50 points or more behind the best one; never a sell', () => {
  const nav = (code, pct, tracks = 'TEST INDEX', to = '2026-12-18') => ({ scheme_code: code, tracks, tracking_diff_1y: pct === null ? { status: 'MISSING', to } : { status: 'OK', pct, to } });
  const review = { status: 'OK', core_indices: ['TEST INDEX'], funds: {}, index_lists: {} };
  const g = (held, navs) => W.mfReview(held.map(id => ({ type: 'MF', id })), { navs, review }).rows.map(x => [x.guidance.code, x.guidance.reasons.join()]);
  const navs = [nav('1', -0.51), nav('2', -1.12), nav('3', -1.00), nav('4', -1.01), nav('5', null)];
  assert.deepEqual(g(['1'], navs), [['CORE_HOLD', '']]);
  assert.deepEqual(g(['2'], navs), [['NO_NEW_MONEY', 'BETTER_FUND_SAME_INDEX']]);
  assert.deepEqual(g(['3'], navs), [['CORE_HOLD', '']]);                                   // 0.49 behind
  assert.deepEqual(g(['4'], navs), [['NO_NEW_MONEY', 'BETTER_FUND_SAME_INDEX']]);          // exactly 0.50 behind
  assert.deepEqual(g(['5'], navs), [['CORE_HOLD', '']]);                                   // no number: no verdict
  assert.deepEqual(g(['3', '1'], navs), [['NO_NEW_MONEY', 'TWO_FUNDS_SAME_INDEX'], ['CORE_HOLD', '']]);
  assert.deepEqual(g(['2', '1'], navs)[0], ['NO_NEW_MONEY', 'BETTER_FUND_SAME_INDEX,TWO_FUNDS_SAME_INDEX']);
  assert.deepEqual(g(['1', '9'], [...navs, nav('9', -3, 'OTHER INDEX')]), [['CORE_HOLD', ''], ['REVIEW', 'INDEX_FUND_OUTSIDE_D66_CORE']]);
  const t = W.mfReview([{ type: 'MF', id: '2' }], { navs, review }).rows[0].guidance.text;
  assert.ok(t.includes('0.61 points better') && t.includes('scheme 1') && !/sell/i.test(t), t);
});
test('RN-5 the SAMPLE file: two fictional index funds, a fictional active fund, an engine-built mf_review', () => {
  const S = JSON.parse(readFileSync(join(here, '..', 'data', 'sample_latest_2_1.json'), 'utf8'));
  const H = W.parseHoldingsCsv(readFileSync(join(here, '..', 'data', 'sample_holdings_SYNTHETIC.csv'), 'utf8'));
  const r = W.mfReview(H.rows, { navs: S.mf_navs, review: S.mf_review });
  const by = Object.fromEntries(r.rows.map(x => [x.code, x]));
  assert.equal(by['999901'].guidance.code, 'CORE_HOLD'); assert.equal(by['999902'].members.source, 'INDEX_LIST');
  assert.equal(by['999903'].members.reason, 'NO_ALLOWED_SOURCE');
  assert.equal(by['999901'].check.rolling_3y.status, 'OK');
});

// ---------------- DH-5 portfolio check (G152, G180, G205; Jay's S9 / S15, D85, D119 (4)-(5)) ----------------
for (const v of V.profile_free_cash) {
  test(`DH-5 ${v.id}`, () => {
    const r = W.profileFreeCash(v.profile, v.today), e = v.expect;
    for (const k of Object.keys(e)) assert.deepEqual(r[k], e[k], `${v.id} ${k}`);
    assert.equal(typeof r.text, 'string');
    assert.ok(r.text.length > 0);
  });
}
const pick = (o, e, id) => { for (const k of Object.keys(e)) assert.deepEqual(o[k], e[k], `${id} ${k}`); };
for (const v of V.tickets_budget) {
  test(`DH-5 ${v.id}`, () => {
    const i = v.input, r = W.buyTicketsBudget(i.rows, i.capital, i.free_cash), e = v.expect;
    for (const k of Object.keys(e)) {
      if (k === 'rows') for (const j of Object.keys(e.rows)) pick(r.rows[Number(j)], e.rows[j], `${v.id} row ${j}`);
      else assert.deepEqual(r[k], e[k], `${v.id} ${k}`);
    }
    assert.equal(r.rows.length, i.rows.length);
    assert.equal(typeof r.text, 'string');
    for (const x of r.rows) assert.equal(typeof x.text, 'string');
    if (r.ok) assert.ok(r.total_inr <= r.budget + 1e-6, 'the tickets never add up to more than the budget');
  });
}
for (const v of V.cap_check) {
  test(`DH-5 ${v.id}`, () => {
    const r = W.capCheck(v.input), e = v.expect;
    for (const k of Object.keys(e)) {
      if (k === 'warnings') {
        assert.equal(r.warnings.length, e.warnings.length, `${v.id} warnings ${JSON.stringify(r.warnings)}`);
        e.warnings.forEach((w, j) => pick(r.warnings[j], w, `${v.id} warning ${j}`));
      } else if (k === 'stock_cap' || k === 'sector_cap') assert.equal(r[k].state, e[k], `${v.id} ${k}`);
      else assert.deepEqual(r[k], e[k], `${v.id} ${k}`);
    }
    for (const w of r.warnings) assert.match(w.text, /cap/);
    assert.equal(typeof r.text, 'string');
  });
}
for (const v of V.same_driver) {
  test(`DH-5 ${v.id}`, () => {
    const i = v.input, r = W.sameDriver(i.holdings, i.picks, i.min_count), e = v.expect;
    assert.equal(r.driver_field, 'sector');
    assert.equal(r.groups.length, e.groups.length, JSON.stringify(r.groups));
    e.groups.forEach((g, j) => pick(r.groups[j], g, `${v.id} group ${j}`));
    if (e.unknown) assert.deepEqual(r.unknown, e.unknown);
  });
}
for (const v of V.pick_fund_overlap) {
  test(`DH-5 ${v.id}`, () => {
    const r = W.pickFundOverlap(v.input.picks, v.input.mf_rows), e = v.expect;
    assert.equal(r.status, e.status);
    assert.equal(r.hits.length, e.hits.length, JSON.stringify(r.hits));
    e.hits.forEach((h, j) => {
      assert.equal(r.hits[j].symbol, h.symbol);
      h.funds.forEach((f, k) => pick(r.hits[j].funds[k], f, `${v.id} hit ${j} fund ${k}`));
      assert.equal(typeof r.hits[j].text, 'string');
    });
    (e.unchecked || []).forEach((u, j) => { assert.equal(r.unchecked[j].code, u.code); assert.ok(r.unchecked[j].text.includes(u.text_has), r.unchecked[j].text); });
    if (e.text_not) assert.ok(!r.text.includes(e.text_not), r.text);
    if (e.unchecked) assert.equal(r.unchecked.length, e.unchecked.length);
  });
}
test('DH-5 same-driver minimum = the engine case-against setting (3, case_against.SETTINGS sector_min_picks)', () => {
  assert.equal(W.SAME_DRIVER_MIN_COUNT, 3);
  assert.equal(W.sameDriver([], [{ symbol: 'A', sector: 'X' }, { symbol: 'B', sector: 'X' }]).min_count, 3);
});
test('DH-5 orderTicket: a BUY ticket takes the cut quantity of the tickets-sum check and says why', () => {
  const base = { side: 'BUY', symbol: 'SYN_A', prev_close: 100, live: 101, rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 },
    sizing: { capital: 1000000, risk_pct: 1, max_stock_pct: null, d22d_cap_pct: 10, free_cash: null }, switch_on: SW_MET };
  const full = W.orderTicket(base);
  assert.equal(full.quantity, 547);
  const cut = W.orderTicket(Object.assign({}, base, { budget: { quantity: 44, quantity_before: 547, cut: true, reason: 'SUM_OVER_FREE_CASH', text: 'cut from 547 to 44 shares: the tickets above it use the rest of your free cash' } }));
  assert.equal(cut.quantity, 44);
  assert.equal(cut.sizing.quantity, 44);
  assert.equal(cut.sizing.binding, 'SUM_OVER_FREE_CASH');
  assert.match(cut.sizing.text, /cut from 547 to 44/);
  const none = W.orderTicket(Object.assign({}, base, { budget: { quantity: null, cut: false, reason: 'FREE_CASH_INVALID', text: 'No quantity: your free cash is invalid' } }));
  assert.equal(none.quantity, null);
  assert.ok(none.notes.join(' ').includes('free cash'));
  const off = W.orderTicket(Object.assign({}, base, { switch_on: null, budget: { quantity: 44, cut: true, reason: 'SUM_OVER_CAPITAL', text: 'x' } }));
  assert.equal(off.quantity, null, 'switch-on still wins: no quantity until MET');
});
test('DH-5 lead ruling I1: a ticket sized TO caps.max_stock_pct is not a cap breach on the card (one base: the stock-model capital)', () => {
  const rq = W.riskQuantity({ capital: 1000000, risk_pct: 1, buy_limit: 100, stop_price: 82, max_stock_pct: 5, d22d_cap_pct: 10, free_cash: null });
  assert.equal(rq.quantity, 500);
  assert.equal(rq.binding, 'MAX_STOCK_PCT');
  const cc = W.capCheck({ holdings: [], weight_base_inr: 300000, picks: [{ symbol: 'P1', sector: 'X', value: rq.value_inr }], capital: 1000000, caps: { max_stock_pct: 5 } });
  assert.equal(cc.warnings.length, 0);
  assert.match(cc.text, /Nothing above a cap/);
  assert.match(cc.text, /same base the BUY quantities are sized on/);
  assert.ok(!/above your per-stock cap/.test(cc.text));
});
test('DH-5 review M1: a ticket cut to 0 by the sum names the sum, not "less than one share"', () => {
  const t = W.orderTicket({ side: 'BUY', symbol: 'SYN_C', prev_close: 100, live: 101, rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 },
    sizing: { capital: 1000000, risk_pct: 1, max_stock_pct: null, d22d_cap_pct: 10, free_cash: null }, switch_on: SW_MET,
    budget: { quantity: 0, quantity_before: 547, cut: true, reason: 'SUM_OVER_CAPITAL', text: 'No shares left (was 547): the BUY tickets above it in rank order use the rest of the stock-model capital Rs 1000000.00 (G205).' } });
  assert.equal(t.quantity, 0);
  assert.ok(t.notes.join(' ').includes('No shares left'), t.notes.join(' '));
  assert.ok(!t.notes.join(' ').includes('less than one share'));
});
test('DH-5 review M3: a failed plan gives no BUY quantity (fail closed)', () => {
  const t = W.orderTicket({ side: 'BUY', symbol: 'SYN_C', prev_close: 100, live: 101, rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 },
    sizing: { capital: 1000000, risk_pct: 1, max_stock_pct: null, d22d_cap_pct: 10, free_cash: null }, switch_on: SW_MET,
    budget: { quantity: null, cut: false, reason: 'PLAN_FAILED', text: 'No quantity: the BUY tickets could not be added up (x), so none is sized.' } });
  assert.equal(t.quantity, null);
  assert.ok(t.notes.join(' ').includes('could not be added up'));
});

// ---------- SW-3b (G070 planner part, G073 peak_staircase, G074 SELL / TRIM live limit, G241 budget minus holdings) ----------
for (const v of V.planner_switch_on) {
  test(`G070 ${v.id}: ${v.note}`, () => {
    const r = W.allocate(v.profile, {}, v.tax, { today: v.today, switch_on: v.switch_on });
    const by = Object.fromEntries(r.buckets.map(b => [b.bucket, b]));
    for (const [k, e] of Object.entries(v.expect.buckets)) {
      if (e === null) { assert.ok(!(k in by), `${v.id}: no ${k}`); continue; }
      for (const f of Object.keys(e)) assert.deepEqual(by[k][f], e[f], `${v.id} ${k}.${f}`);
    }
    assert.equal(r.warnings.includes('SWITCH_ON_NOT_MET'), v.expect.warning_switch_on_not_met, `${v.id} warning`);
    assert.equal(r.total_allocated, v.profile.investable_cash, 'the whole remainder is still placed');
  });
}
for (const v of V.peak_staircase_high) {
  test(`G073 ${v.id}: ${v.note}`, () => {
    const r = W.highestCloseSince(v.history, v.symbol, v.since, v.factors ? W.cashEventFactors(v.factors_row) : undefined, v.staircase);
    for (const k of Object.keys(v.expect)) {
      if (typeof v.expect[k] === 'number') assert.ok(Math.abs(r[k] - v.expect[k]) < 1e-9, `${v.id} ${k} ${r[k]}`);
      else assert.deepEqual(r[k], v.expect[k], `${v.id} ${k}`);
    }
  });
}
for (const v of V.sell_live_limit) {
  test(`G074 ${v.id}: ${v.note}`, () => {
    const q = W.liveSellQuote(v.live_prices, v.symbol, v.today);
    for (const k of Object.keys(v.expect.quote)) assert.deepEqual(q[k], v.expect.quote[k], `${v.id} quote.${k}`);
    const t = W.orderTicket({ side: v.side, symbol: v.symbol, quantity: v.quantity, prev_close: v.prev_close, live: null, live_quote: q, tc: V.constants['2026-12-04'] });
    assert.equal(t.limit.price, v.expect.limit_price, `${v.id} limit`);
    assert.ok(t.notes.includes(q.text), 'the ticket says where its live price came from, or why there is none');
    if (v.expect.limit_price === null) assert.match(t.limit.text, /not set/);
  });
}
for (const v of V.tickets_budget_held) {
  test(`G241 ${v.id}: ${v.note}`, () => {
    const h = W.heldStockCost(v.input.holdings);
    for (const k of Object.keys(v.expect.held)) assert.deepEqual(h[k], v.expect.held[k], `${v.id} held.${k}`);
    const r = W.buyTicketsBudget(v.input.rows, v.input.capital, v.input.free_cash, h), e = v.expect.budget;
    for (const k of Object.keys(e)) {
      if (k === 'rows') for (const j of Object.keys(e.rows)) for (const f of Object.keys(e.rows[j])) assert.deepEqual(r.rows[Number(j)][f], e.rows[j][f], `${v.id} row ${j} ${f}`);
      else assert.deepEqual(r[k], e[k], `${v.id} ${k}`);
    }
    if (r.ok) assert.ok(r.total_inr <= r.budget + 1e-6, 'never more than the budget');
  });
}
test('G241: a NOT_VALUED holding gives the BUY ticket no quantity (fail closed, as an invalid free cash)', () => {
  const h = W.heldStockCost([{ type: 'STOCK', id: 'SYN_X', quantity: 10, avg_cost: null }]);
  const b = W.buyTicketsBudget([{ symbol: 'SYN_B', quantity: 10, buy_limit: 100 }], 100000, null, h);
  const t = W.orderTicket({ side: 'BUY', symbol: 'SYN_B', prev_close: 100, live: 101, rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 },
    sizing: { capital: 100000, risk_pct: 1 }, switch_on: SW_MET, budget: b.rows[0], tc: V.constants['2026-12-04'] });
  assert.equal(t.quantity, null); assert.equal(t.ok, false); assert.deepEqual(t.sizing.missing, ['HELD_NOT_VALUED']);
});
test('G074: a BUY ticket ignores live_quote (the BUY guard has its own quote)', () => {
  const lp = { status: 'CHECKED', sell_limit: { basis: 'judgement', sell_live_factor: 0.995, rule: 'x' }, prices: { X: { ltp: 50, prev_close: 51, quote_ts: '2026-12-17 10:20:00', tool: 'cm_get_equity_stocks' } } };
  const t = W.orderTicket({ side: 'BUY', symbol: 'X', prev_close: 100, live: null, live_quote: W.liveSellQuote(lp, 'X', '2026-12-17'), rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 }, sizing: { capital: 1000000, risk_pct: 1 }, switch_on: SW_MET, tc: V.constants['2026-12-04'] });
  assert.equal(t.limit.uses_live, false);
});
// SW-3c (17 Dec 2026)
for (const v of V.sell_live_tick) {
  test(`G245 ${v.id}: ${v.note}`, () => {
    const q = W.liveSellQuote(v.live_prices, v.symbol, v.today);
    assert.equal(q.ok, true);
    const t = W.orderTicket({ side: v.side, symbol: v.symbol, quantity: v.quantity, prev_close: v.prev_close, live: null, live_quote: q, tc: V.constants['2026-12-04'] });
    assert.equal(t.limit.price, v.expect.limit_price, `${v.id} limit`);
    assert.ok(t.notes.some((n) => n.includes(v.expect.note_has)), `${v.id} note: ${t.notes.join(' / ')}`);
    assert.ok(t.limit.price <= Math.floor(q.live * 0.995 * 100) / 100 + 1e-9, 'never above live x factor');
  });
}
for (const v of V.month_end_view) {
  test(`G146/G216 ${v.id}: ${v.note}`, () => {
    const r = W.monthEndView(v.block, v.symbol), e = v.expect;
    assert.equal(r.ok, e.ok);
    if (!e.ok) { assert.equal(r.reason, e.reason); return; }
    assert.deepEqual(r.gaps, e.gaps); assert.equal(r.months.length, e.count); assert.deepEqual(r.high, e.high); assert.equal(r.dated, e.dated);
    assert.deepEqual(r.months.filter((m) => m.early).map((m) => m.month), e.early);
    assert.equal(r.months[r.months.length - 1].partial, e.last_partial);
    assert.ok(r.months.every((m) => r.gaps.indexOf(m.month) < 0), 'a gap month never has a close');
  });
}
for (const v of V.filing_match_view) {
  test(`G019 ${v.id}`, () => {
    const r = W.filingMatchView(v.item);
    if (v.expect === null) { assert.equal(r, null); return; }
    assert.equal(r.state, v.expect.state); assert.equal(r.link, v.expect.link); assert.ok(r.text.includes(v.expect.text_has), r.text);
  });
}
for (const v of V.case_against_fault_view) {
  test(`G221 ${v.id}`, () => {
    const r = W.caseAgainstFaultView(v.t);
    if (v.expect === null) { assert.equal(r, null); return; }
    assert.equal(r.reason, v.expect.reason); assert.deepEqual(r.symbols, v.expect.symbols); assert.ok(r.text.includes(v.expect.text_has), r.text);
  });
}
for (const v of V.cash_income_view) {
  test(`G213 ${v.id}`, () => {
    const r = W.cashIncomeView(v.paper_ledger);
    assert.equal(r.state, v.expect.state);
    for (const s of v.expect.lines_have) assert.ok(r.lines.join(' ').includes(s), `${v.id}: ${s} in ${r.lines.join(' / ')}`);
  });
}
test('DH-3: sector trend chip words', () => {
  assert.equal(W.sectorTrendView(null), null);
  const v = W.sectorTrendView({ state: 'FALLING', kind: 'INDEX', index: 'SYN index', close: 95, average: 100, date: '2026-12-04' });
  assert.equal(v.against, true); assert.match(v.text, /falling \(SYN index\): close 95 vs 50-day average 100, 2026-12-04/);
});
// SW-3d (G082 part 2, D129 (6)): latest.json + data/price_history.json are paired by data_asof AND generated_at_ist.
{
  const H = { dates: ['2026-12-03', '2026-12-04'], closes: { SYN_A: [100, 101] } };
  const L = { data_asof: '2026-12-04', generated_at_ist: '2026-12-04T19:20:00+05:30' };
  const P = { schema: 'price-history-1.0', data_asof: '2026-12-04', generated_at_ist: '2026-12-04T19:20:00+05:30', price_history: H };
  test('PH1: same run -> the side file is used', () => {
    const r = W.priceHistoryPair(L, P, null);
    assert.equal(r.ok, true); assert.equal(r.source, 'price_history.json'); assert.equal(r.h.closes.SYN_A[1], 101);
  });
  test('PH2: file not loaded (404) -> not available with the reason', () => {
    const r = W.priceHistoryPair(L, null, 'data/price_history.json HTTP 404');
    assert.equal(r.ok, false); assert.equal(r.reason, 'PRICE_HISTORY_FILE_NOT_LOADED'); assert.match(r.text, /HTTP 404/); assert.equal(r.h, null);
  });
  test('PH3: another run (same data date, other written time) -> not available, never the older history', () => {
    const r = W.priceHistoryPair(L, Object.assign({}, P, { generated_at_ist: '2026-12-04T10:40:00+05:30' }), null);
    assert.equal(r.ok, false); assert.equal(r.reason, 'PRICE_HISTORY_OTHER_RUN'); assert.equal(r.h, null);
  });
  test('PH4: another data date -> not available', () => {
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { data_asof: '2026-12-03' }), null).reason, 'PRICE_HISTORY_OTHER_RUN');
  });
  test('PH5: synthetic mark differs -> not available', () => {
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { synthetic: true }), null).reason, 'PRICE_HISTORY_OTHER_RUN');
  });
  test('PH6: wrong schema / malformed rows -> not available', () => {
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { schema: 'x' }), null).reason, 'PRICE_HISTORY_FILE_INVALID');
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { price_history: { dates: ['2026-12-03', '2026-12-04'], closes: { SYN_A: [1] } } }), null).reason, 'PRICE_HISTORY_INVALID');
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { price_history: { dates: ['2026-12-04', '2026-12-03'], closes: {} } }), null).reason, 'PRICE_HISTORY_INVALID');
    assert.equal(W.priceHistoryPair(L, Object.assign({}, P, { price_history: null }), null).reason, 'PRICE_HISTORY_NOT_BUILT');
  });
  test('PH7: an older latest.json with its own copy uses that copy (and ignores the side file)', () => {
    const r = W.priceHistoryPair(Object.assign({ price_history: H }, L), null, 'HTTP 404');
    assert.equal(r.ok, true); assert.equal(r.source, 'latest.json');
  });
}
// DH-4 (G167): the setup-grade chip words and the ticket's grade step behind the published switch.
test('DH-4: setup grade chip names the weak / missing checks; INCOMPLETE names the outage; junk gives null', () => {
  assert.equal(W.setupGradeView(null), null);
  assert.equal(W.setupGradeView({ grade: 'Z' }), null);
  const b = W.setupGradeView({ grade: 'B', weak: ['sector'], missing: [], text: 'B - one check not passing (weak: sector)' });
  assert.equal(b.label, 'B (weak: sector)'); assert.equal(b.term, 'setup_grade'); assert.match(b.text, /Information only/);
  const w = W.setupGradeView({ grade: 'WATCH', weak: ['trend'], missing: ['results'] });
  assert.equal(w.label, 'WATCH (weak: trend; missing: results date)');
  const i = W.setupGradeView({ grade: 'INCOMPLETE', incomplete: ['sector'], weak: [], missing: ['sector'] });
  assert.equal(i.label, 'INCOMPLETE - sector data missing'); assert.equal(i.term, 'grade_incomplete');
  assert.equal(W.setupGradeView({ grade: 'INCOMPLETE', fault: true, reason: 'RuntimeError' }).label, 'INCOMPLETE - not graded today');
  assert.equal(W.setupGradeView({ grade: 'A+' }).label, 'A+');
});
test('DH-4: orderTicket halves a B quantity only with the switch ON; OFF shows the grade and the full quantity', () => {
  const sw = SW_MET;
  const base = { side: 'BUY', symbol: 'SYN_A', prev_close: 100, live: null, rules: { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10 },
    sizing: { capital: 1000000, risk_pct: 1, max_stock_pct: null, d22d_cap_pct: 10 }, switch_on: sw, setup_grade: 'B' };
  const off = W.orderTicket(Object.assign({}, base, { halve_b_on_tickets: false }));
  const on = W.orderTicket(Object.assign({}, base, { halve_b_on_tickets: true }));
  assert.ok(off.quantity > 1); assert.equal(on.quantity, Math.floor(off.quantity / 2));
  assert.equal(off.sizing.grade_effect, 'INFO_ONLY'); assert.equal(on.sizing.grade_effect, 'HALVED');
  assert.deepEqual(off.setup_grade, { grade: 'B', switch_on: false });
  const watch = W.orderTicket(Object.assign({}, base, { setup_grade: 'WATCH', halve_b_on_tickets: true }));
  assert.equal(watch.quantity, null); assert.ok(watch.notes.some((n) => /WATCH, no quantity/.test(n)));
  const plain = W.orderTicket(Object.assign({}, base, { setup_grade: undefined }));
  assert.equal(plain.quantity, off.quantity); assert.equal(plain.sizing.grade_effect, undefined);
});

// SW-3 tail (17 Dec 2026). G035: the "Review this profit" prompt = the engine's WATCH D22e test (engine/decision/rules.py
// profit_review); expected values in the vectors were produced by the engine function and are re-checked in Python
// (engine/tests/test_website_v4.py). PR4: its expected buy_cost / net are the engine's numbers before MB-1's IPFT; the
// browser (since G263: exchange charge and IPFT at the buy date's periods) is 0.12 apart, so they get a 0.25 tolerance.
for (const v of V.profit_review) {
  test(`${v.id}: profit review - ${v.note}`, () => {
    const r = W.profitReview(v.holding, v.close, v.today, V.constants[v.constants_date], v.goal_daily_pct);
    const e = v.expect;
    if (e.ok === false) { assert.equal(r.ok, false); assert.equal(r.reason, e.reason); return; }
    assert.equal(r.ok, true, r.reason);
    const tol = v.id === 'PR4' ? 0.25 : 0.01;
    assert.equal(r.term, e.term); assert.equal(r.days, e.days); assert.equal(r.meets, e.meets);
    for (const k of ['gain', 'sell_cost', 'tax']) assert.ok(close(r[k], e[k]), `${k} ${r[k]} vs ${e[k]}`);
    for (const k of ['buy_cost', 'net']) assert.ok(close(r[k], e[k], tol), `${k} ${r[k]} vs ${e[k]}`);
    assert.ok(close(r.goal_pct, e.goal_pct, 1e-4), `goal ${r.goal_pct}`);
    assert.equal(r.order, null);                           // never an order (AD8, D23)
    if (e.meets) assert.match(r.text, /^Review this profit: .*no order, no forced sale/); else assert.equal(r.text, null);
  });
}
test('profit review: the goal is never typed in the page - GOAL_DAILY_PCT is only the old MF chip fallback and equals model.json', () => {
  const model = JSON.parse(readFileSync(join(here, '..', '..', 'engine', 'config', 'model.json'), 'utf8'));
  assert.equal(W.GOAL_DAILY_PCT, model.profit_review.goal_daily_pct);
  const sample = JSON.parse(readFileSync(join(here, '..', 'data', 'sample_latest_2_1.json'), 'utf8'));
  assert.equal(sample.sell_rules.profit_review_goal_daily_pct, model.profit_review.goal_daily_pct);
});

// G072: weight and TRIM per instrument (type, id), FIFO lot split, one DP charge per ISIN per demat per day.
for (const v of V.trim_two_lots) {
  test(`${v.id}: trim two lots - ${v.note}`, () => {
    const o = W.portfolioTotals(v.rows), e = v.expect;
    assert.deepEqual(o.weights.map((w) => w === null ? null : Math.round(w * 1e4) / 1e4), e.weights);
    assert.deepEqual(o.group_weight.map((w) => w === null ? null : Math.round(w * 1e4) / 1e4), e.group_weight);
    assert.deepEqual(o.group_first, e.group_first);
    assert.deepEqual(o.group_unpriced, e.group_unpriced);
    const h = { type: 'STOCK', id: 'SYN_A', quantity: 60, avg_cost: 1000, buy_date: '2026-01-10' };
    const qty = v.lots.reduce((a, l) => a + l.quantity, 0);
    const trimOf = (w, q) => W.sellAlerts(h, null, 1000, { today: '2026-12-04', weightPct: w, quantity: q, rules: v.rules, tax: {} }).some((a) => a.code === 'TRIM');
    assert.equal(trimOf(o.weights[0], 60), e.row_trim, 'per row');
    assert.equal(trimOf(o.group_weight[0], qty), e.group_trim, 'per instrument');
    const t = W.trimLots(v.lots, o.group_weight[0], v.rules.trim_to_weight_pct);
    if (e.ok === false) { assert.equal(t.ok, false); assert.equal(t.reason, e.reason); assert.equal(t.quantity, null); return; }
    assert.equal(t.quantity, e.quantity); assert.deepEqual(t.lines, e.lines); assert.equal(t.dp_charges, e.dp_charges);
    assert.match(t.text, /oldest lot first \(FIFO\)/);
  });
}

// ---------------- RN-6 (G077): tax features - per-demat FIFO lots, set-off order, Feb-Mar harvest preview, idle cash ----------------
const rn6Tc = (opts = {}) => {
  const base = V.constants[V.rn6_tc_extra.day];
  const values = Object.assign({}, base.values, opts.noExtra ? {} : V.rn6_tc_extra.values);
  // noExtra = a data file without the RN-6 keys (the dated constants block carries them since latest21 TAX_KEYS)
  if (opts.noExtra) for (const k of Object.keys(V.rn6_tc_extra.values)) delete values[k];
  for (const k of opts.drop || []) delete values[k];
  return Object.assign({}, base, { values });
};
const near = (a, b, what) => assert.ok(a !== null && a !== undefined && Math.abs(a - b) <= 0.011, `${what}: ${a} vs ${b}`);
test('RN-6: holdings account column is optional (OPTIONAL_HOLDINGS_COLUMNS)', () => {
  assert.ok(W.OPTIONAL_HOLDINGS_COLUMNS.includes('account'));
});
for (const v of V.holdings_account_column) {
  test(`${v.id}: account column - ${v.note}`, () => {
    const r = W.parseHoldingsCsv(v.csv);
    assert.deepEqual(r.rows.map((x) => x.account), v.expect.accounts);
    assert.deepEqual(r.errors, v.expect.errors);
  });
}
for (const v of V.capital_gains_setoff) {
  test(`${v.id}: capital-gains set-off - ${v.note}`, () => {
    const r = W.gainsSetOff(v.position, v.carried, rn6Tc({ drop: v.drop }), { surchargePct: v.surcharge_pct });
    const e = v.expect;
    assert.equal(r.ok, e.ok);
    if (!e.ok) { assert.equal(r.reason, e.reason); assert.deepEqual(r.missing, e.missing); return; }
    for (const k of ['net_stcg', 'net_ltcg', 'exemption_used', 'exemption_unused', 'taxable_ltcg', 'tax', 'surcharge_applied_pct']) near(r[k], e[k], k);
    near(r.carry_forward.stcl, e.carry_forward.stcl, 'cf stcl'); near(r.carry_forward.ltcl, e.carry_forward.ltcl, 'cf ltcl');
    assert.ok(Array.isArray(r.steps) && r.steps.length >= 3);
  });
}
for (const v of V.fifo_two_demats) {
  test(`${v.id}: FIFO per demat - ${v.note}`, () => {
    const L = W.taxLots(v.rows, v.prices, v.today, rn6Tc());
    const e = v.expect;
    if (e.groups) {
      assert.deepEqual(L.groups.map((g) => [g.account, g.id, g.quantity, g.cost, g.value, g.gain]), e.groups.map((g) => [g.account, g.id, g.quantity, g.cost, g.value, g.gain]));
      assert.deepEqual(L.groups.map((g) => g.lots.map((l) => [l.buy_date, l.quantity, l.term])), e.groups.map((g) => g.lots));
    }
    if (e.flags) for (const [id, fl] of Object.entries(e.flags)) assert.deepEqual(L.groups.find((g) => g.id === id).lots[0].flags, fl);
    if (e.fifo_ok) for (const [id, ok] of Object.entries(e.fifo_ok)) assert.equal(L.groups.find((g) => g.id === id).fifo_ok, ok, id);
    const g = L.groups.find((x) => x.account === v.sell.account && (!v.sell.id || x.id === v.sell.id));
    const s = W.fifoSale(g, v.sell.quantity);
    assert.equal(s.ok, e.sale.ok);
    if (!e.sale.ok) { assert.equal(s.reason, e.sale.reason); return; }
    assert.deepEqual(s.lines.map((l) => [l.buy_date, l.quantity, l.term, l.gain]), e.sale.lines);
    assert.equal(s.st_gain, e.sale.st_gain); assert.equal(s.lt_gain, e.sale.lt_gain); assert.equal(s.dp_charges, e.sale.dp_charges);
    assert.match(s.text, /FIFO/);
  });
}
for (const v of V.harvest_preview) {
  test(`${v.id}: harvest preview - ${v.note}`, () => {
    const tc = rn6Tc();
    const L = W.taxLots(v.rows, v.prices, v.today, tc);
    const r = W.harvestPreview(L, tc, v.today, v.opts), e = v.expect;
    assert.equal(r.ok, true, r.reason);
    if (e.window) assert.equal(r.window, e.window);
    if (e.fy_end) assert.equal(r.fy_end, e.fy_end);
    if ('days_to_fy_end' in e) assert.equal(r.days_to_fy_end, e.days_to_fy_end);
    if ('base_tax' in e) near(r.base.tax, e.base_tax, 'base tax');
    if ('exemption_unused' in e) near(r.base.exemption_unused, e.exemption_unused, 'unused exemption');
    assert.deepEqual(r.losses.map((c) => c.id), e.losses.map((x) => x[0]));
    e.losses.forEach((x, i) => { near(r.losses[i].realised, x[1], 'loss'); near(r.losses[i].tax_saved, x[2], 'saved'); near(r.losses[i].carry_forward_added, x[3], 'cf added'); });
    for (const f of e.loss_flags || []) assert.ok(r.losses.every((c) => c.flags.includes(f)), f);
    if ('all_losses_saved' in e) near(r.all_losses.tax_saved, e.all_losses_saved, 'all losses');
    if (e.fill) { assert.deepEqual(r.fill.map((f) => [f.id, f.quantity]), e.fill.map((x) => [x[0], x[1]])); e.fill.forEach((x, i) => { near(r.fill[i].gain, x[2], 'fill gain'); near(r.fill[i].future_tax_avoided, x[3], 'avoided'); }); }
    if (e.excluded) assert.deepEqual(r.excluded.map((x) => x.id), e.excluded);
    for (const f of e.flags_include || []) assert.ok(r.flags.includes(f), f);
    if (e.lot_flags) for (const [id, fl] of Object.entries(e.lot_flags)) assert.deepEqual(L.groups.find((g) => g.id === id).lots[0].flags, fl);
    if ('round_trip_cost' in e) near(r.losses[0].round_trip_cost, e.round_trip_cost, 'round trip');
    assert.match(r.notes.join(' '), /same day/i);
    assert.equal(r.real_trading_authorized, false);
  });
}
for (const v of V.idle_cash_one_month) {
  test(`${v.id}: idle cash - ${v.note}`, () => {
    const r = W.idleCashCompare(v.amount, v.days, v.rates, rn6Tc({ noExtra: v.no_extra }), Object.assign({ today: v.today }, v.opts)), e = v.expect;
    assert.equal(r.ok, true, r.reason);
    for (const [p, x] of Object.entries(e.rows)) {
      const row = r.rows.find((y) => y.product === p);
      assert.equal(row.ok, x.ok, p);
      if (!x.ok) { assert.equal(row.reason, x.reason); continue; }
      for (const k of ['gross_gain', 'exit_load', 'stt', 'tax', 'net_gain', 'post_tax_pct']) near(row[k], x[k], p + ' ' + k);
      if (x.term) assert.equal(row.term, x.term);
      assert.ok(row.math && row.math.length > 10);
    }
    assert.equal(r.best, e.best);
    for (const f of e.flags_include || []) assert.ok(r.flags.includes(f), f);
  });
}
test('RN-6: idle cash refuses a bad amount or horizon, and a missing slab blocks only the slab-taxed rows', () => {
  const v = V.idle_cash_one_month[0];
  assert.equal(W.idleCashCompare(0, 30, v.rates, rn6Tc(), { today: v.today, slabRatePct: 30 }).ok, false);
  assert.equal(W.idleCashCompare(100000, 0, v.rates, rn6Tc(), { today: v.today, slabRatePct: 30 }).ok, false);
  const r = W.idleCashCompare(100000, 30, v.rates, rn6Tc(), { today: v.today, slabRatePct: null });
  assert.deepEqual(r.rows.map((x) => [x.product, x.ok, x.reason || null]), [['FD', false, 'SLAB_MISSING'], ['LIQUID', false, 'SLAB_MISSING'], ['ARBITRAGE', true, null]]);
});
test('RN-6: trim across two demats = one DP charge per demat', () => {
  const t = W.trimLots([{ index: 0, quantity: 10, buy_date: '2025-01-01', account: 'A' }, { index: 1, quantity: 10, buy_date: '2025-02-01', account: 'B' }], 20, 5);
  assert.equal(t.ok, true); assert.equal(t.dp_charges, 2); assert.deepEqual(t.lines.map((l) => l.account), ['A', 'B']);
});

// ---------- PF-2 / G230: one CSV tokenizer for every CSV the browser reads; the broker (Groww) export import ----------
for (const v of V.csv_tokenize) {
  test(`${v.id}: csv tokenizer - ${v.note}`, () => {
    const r = W.csvRows(v.text);
    assert.deepEqual(r.rows.map((x) => x.cells), v.expect.rows);
    assert.deepEqual(r.rows.map((x) => x.line), v.expect.lines);
    assert.deepEqual(r.errors, v.expect.errors);
  });
}
for (const v of V.holdings_csv_quoted) {
  test(`${v.id}: ${v.note}`, () => {
    if (v.csv !== undefined) {
      const r = W.parseHoldingsCsv(v.csv);
      assert.deepEqual(r.rows.map((x) => x.id), v.expect.ids);
      assert.deepEqual(r.rows.map((x) => x.name), v.expect.names);
      assert.deepEqual(r.errors, v.expect.errors);
    }
    if (v.fund_text !== undefined) {
      const r = W.parseFundPortfolioCsv(v.fund_text);
      assert.deepEqual(r.errors, []); assert.equal(r.status, v.expect.fund_status);
      assert.equal(r.rows.length, v.expect.fund_rows.length);
      v.expect.fund_rows.forEach((x, i) => { for (const [k, val] of Object.entries(x)) assert.equal(r.rows[i][k], val, k); });
    }
  });
}
for (const v of V.broker_import) {
  test(`${v.id}: broker import - ${v.note}`, () => {
    const r = W.importBrokerHoldings(v.text, { isinMap: v.isin_map }), e = v.expect;
    assert.deepEqual(r.errors, e.errors);
    assert.equal(r.header_line, e.header_line); assert.equal(r.skipped, e.skipped);
    if (e.columns) assert.deepEqual(r.columns, e.columns);
    assert.deepEqual(r.rows.map((x) => ({ type: x.type, id: x.id, name: x.name, quantity: x.quantity, avg_cost: x.avg_cost, buy_date: x.buy_date })), e.rows);
    assert.deepEqual(r.unmapped, e.unmapped);
    if (e.warnings) assert.deepEqual(r.warnings, e.warnings);
    assert.equal(r.ok, e.rows.length > 0 && !r.errors.some((x) => !/^LINE_/.test(x)));
    // the generated holdings.csv text goes through the ONE holdings parser and gives back exactly these rows
    const back = W.parseHoldingsCsv(r.csv);
    assert.deepEqual(back.errors, []);
    assert.deepEqual(back.rows.map((x) => [x.type, x.id, x.name, x.quantity, x.avg_cost, x.buy_date]), r.rows.map((x) => [x.type, x.id, x.name, x.quantity, x.avg_cost, x.buy_date]));
    if (v.text2) assert.deepEqual(W.importBrokerHoldings(v.text2, { isinMap: v.isin_map }).errors, v.expect2_errors);
  });
}
test('PF-2 (G080): the SYNTHETIC broker-style sample imports to the same holdings as sample_holdings_SYNTHETIC.csv', () => {
  const g = W.importBrokerHoldings(readFileSync(join(here, '..', 'data', 'sample_holdings_GROWW_SYNTHETIC.csv'), 'utf8'), { isinMap: V.broker_import_sample.isin_map });
  const h = W.parseHoldingsCsv(readFileSync(join(here, '..', 'data', 'sample_holdings_SYNTHETIC.csv'), 'utf8'));
  assert.deepEqual(g.errors, []); assert.deepEqual(g.unmapped, []); assert.equal(g.skipped, 1); assert.equal(g.header_line, 3);
  const key = (x) => [x.type, x.id, x.quantity, x.avg_cost, x.buy_date];
  assert.deepEqual(g.rows.map(key), h.rows.map(key));
});
test('PF-2 (G080): an empty or header-less file is refused with a reason; the map never comes from a name', () => {
  assert.deepEqual(W.importBrokerHoldings('', { isinMap: {} }).errors, ['EMPTY_FILE']);
  assert.deepEqual(W.importBrokerHoldings('a,b\n1,2\n', { isinMap: {} }).errors, ['MISSING_COLUMNS:isin_or_symbol_or_scheme_code,quantity,avg_cost']);
  const r = W.importBrokerHoldings('Stock Name,Quantity,Average price,ISIN\nSMPL_ALPHA,1,1,\n', { isinMap: { X: 'SMPL_ALPHA' } });
  assert.deepEqual(r.rows, []); assert.equal(r.unmapped[0].reason, 'NO_ID');
  // the holdings.csv text quotes a name with a comma or a quote, so it reads back the same
  assert.equal(W.csvCell('A, "B"'), '"A, ""B"""'); assert.equal(W.csvCell('plain'), 'plain');
});
// G277 (AR-W23; PR #218 vectors, run here since G263): the BUY ticket fit counts the buy charges against free cash.
for (const v of V.tickets_budget_charges) {
  test(`G277 ${v.id}: ${v.note}`, () => {
    const i = v.input, tc = i.tc_on ? V.constants[i.tc_on] : undefined, e = v.expect;
    const r = W.buyTicketsBudget(i.rows, i.capital, i.free_cash, undefined, tc);
    for (const k of Object.keys(e)) {
      if (k === 'rows') for (const j of Object.keys(e.rows)) pick(r.rows[Number(j)], e.rows[j], `${v.id} row ${j}`);
      else if (k === 'text_includes') assert.ok(r.text.includes(e.text_includes), `${v.id} text: ${r.text}`);
      else assert.deepEqual(r[k], e[k], `${v.id} ${k}`);
    }
    assert.equal(r.rows.length, i.rows.length);
    if (r.ok && e.total_with_charges_inr) assert.ok(r.total_with_charges_inr <= i.free_cash.value + 1e-6, 'charges included, never above the free cash');
  });
}
// G263 (D139 MB-1 note): the dated exchange-charge and IPFT periods (tax_constants.dated_periods, a copy of
// costs_tax.json) reach the cost: both at the period covering the trade date (with their GST) - a pair, because since
// 1 Mar 2026 the exchange charge already holds the IPFT; every other charge stays at the tax_constants day's rates.
// Expected values from engine/costs_tax.trade_cost, re-checked in engine/tests/test_g263_ipft_dated.py.
for (const v of V.trade_cost_ipft_dated) {
  test(`G263 ${v.id}: ${v.note}`, () => {
    let tc = V.constants[v.tc_on];
    if (v.dated === false) { tc = JSON.parse(JSON.stringify(tc)); delete tc.dated_periods; }
    const r = W.tradeCost(v.side, v.value, tc, { includeSlippage: false, on: v.on }), e = v.expect;
    assert.equal(r.ok, true, JSON.stringify(r));
    assert.ok(close(r.parts_inr.ipft, e.ipft_inr, 1e-4), `ipft ${r.parts_inr.ipft} vs ${e.ipft_inr}`);
    assert.ok(close(r.parts_inr.exchange_txn, e.exchange_inr, 1e-4), `exchange ${r.parts_inr.exchange_txn} vs ${e.exchange_inr}`);
    assert.ok(close(r.total_inr, e.total_inr, 5e-4), `total ${r.total_inr} vs ${e.total_inr}`);
    assert.equal(r.dated_rates.state, e.state);
    assert.deepEqual(r.flags.filter((f) => /^(APPROXIMATE_RATE|DATED_)/.test(f)).sort(), (e.flags_include || []).slice().sort());
    if (v.dated === false) assert.match(r.dated_rates.text, /not used/);
    else {
      assert.equal(r.dated_rates.on, v.on);
      for (const k of ['exchange_txn_rate', 'ipft_contribution_rate']) { const p = r.dated_rates.periods[k]; assert.ok(p.source); assert.ok(p.effective_from <= v.on || p.approximate); }
    }
  });
}
test('G263: without a trade date every charge is at tax_constants.resolved_for - totals and flags as before', () => {
  const tc = V.constants['2026-12-04'];
  const a = W.tradeCost('buy', 100000, tc, { includeSlippage: false });
  assert.equal(a.parts_inr.ipft, 0); assert.equal(a.dated_rates.state, 'TODAY'); assert.deepEqual(a.flags, []);
  const old = JSON.parse(JSON.stringify(tc)); delete old.dated_periods;
  const b = W.tradeCost('buy', 100000, old, { includeSlippage: false });
  assert.equal(b.total_inr, a.total_inr); assert.deepEqual(b.flags, []);   // no trade date, no block: today's behaviour, silent
});
test('G263: a block with only one of the pair is not used (never IPFT on top of today\'s exchange rate)', () => {
  const tc = JSON.parse(JSON.stringify(V.constants['2026-12-04'])); delete tc.dated_periods.exchange_txn_rate;
  const r = W.tradeCost('buy', 100000, tc, { includeSlippage: false, on: '2025-06-02' });
  assert.equal(r.parts_inr.ipft, 0); assert.equal(r.dated_rates.state, 'PERIODS_NOT_LOADED'); assert.ok(r.flags.includes('DATED_PERIODS_NOT_LOADED'));
});
test('G263: an expired period on the trade date blocks the cost (fail closed, as an expired tax_constants value)', () => {
  const r = W.tradeCost('buy', 100000, V.constants['2026-12-04'], { includeSlippage: false, on: '2099-01-01' });
  assert.equal(r.ok, false); assert.equal(r.reason, 'CONSTANTS_NOT_AVAILABLE');
  assert.ok(r.missing.includes('exchange_txn_rate') && r.missing.includes('ipft_contribution_rate'));
});
test('G263: the profit review prices the buy at its buy date\'s periods, the sell at today\'s', () => {
  const tc = V.constants['2026-12-04'], h = { id: 'SYN_I', type: 'STOCK', quantity: 100, avg_cost: 1000, buy_date: '2023-04-10' };
  const r = W.profitReview(h, 1500, '2026-12-04', tc, 0.033);
  const buy = W.tradeCost('buy', 100000, tc, { on: '2023-04-10' }), sell = W.tradeCost('sell', 150000, tc, { on: '2026-12-04' });
  assert.equal(r.ok, true, r.reason); assert.ok(buy.parts_inr.ipft > 0);
  assert.equal(r.buy_cost, Math.round(buy.total_inr * 100) / 100); assert.equal(r.sell_cost, Math.round(sell.total_inr * 100) / 100);
  const old = JSON.parse(JSON.stringify(tc)); delete old.dated_periods;
  const r2 = W.profitReview(h, 1500, '2026-12-04', old, 0.033);
  assert.ok(r2.buy_cost < r.buy_cost); assert.ok(r2.notes.some((n) => /dated exchange-charge and IPFT periods/.test(n)), 'the fallback is said');
});

// ---------------- audit of 21 Dec 2026 (09-1 to 09-17) ----------------
test('09-2: a no-new-buys reason moves every BUY row to WATCH with the code and says why; no reason = the list unchanged', () => {
  const t = { buy_status: 'OPEN', buy_blocked_reasons: [], buy: [{ symbol: 'A', position: 1, blocked_by: [], reason: 'BUY: rank 1' }], watch: [{ symbol: 'B', blocked_by: ['BELOW_OWN_EMA200'] }] };
  const copy = JSON.stringify(t), r = W.blockBuyRows(t, ['STALE_DATA', 'LEDGER_INVALID'], 'closes 2026-12-04 are old');
  assert.deepEqual(r.buy, []);
  assert.deepEqual(r.watch.map(x => [x.symbol, x.blocked_by]), [['A', ['STALE_DATA', 'LEDGER_INVALID']], ['B', ['BELOW_OWN_EMA200', 'STALE_DATA', 'LEDGER_INVALID']]]);
  assert.equal(r.buy_status, 'BLOCKED');
  assert.match(r.buy_blocked_text, /this list is old \(closes 2026-12-04 are old\).*LEDGER_INVALID/);
  assert.match(r.watch[0].reason, /^No new buys: this list is old/);
  assert.equal(JSON.stringify(t), copy, 'the file is not changed');
  const ch = { passed: 2, total: 2, pills: [{ id: 'RANK', state: 'PASS', text: 'Rank #1' }, { id: 'DATA', state: 'PASS', text: 'Data: fresh' }] };
  const o = W.blockBuyRows({ buy: [{ symbol: 'A', checks: ch }], watch: [] }, ['STALE_DATA']).watch[0].checks;
  assert.equal(o.passed, 1); assert.deepEqual(o.pills[1], { id: 'DATA', state: 'FAIL', text: 'Data: old list' });
  assert.equal(W.blockBuyRows({ buy: [{ symbol: 'A', checks: ch }], watch: [] }, ['PAUSED']).watch[0].checks, ch);
  assert.equal(W.blockBuyRows(t, []), t); assert.equal(W.blockBuyRows(undefined, ['PAUSED']), undefined);
});

test('09-3: a split after the holdings file date (or no file date) turns the price rules off: WATCH check cost basis, never SELL', () => {
  const rules = { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 10, hold_rank: 40 };
  const row = { symbol: 'S', rank: 5, decision: 'BUY', asof: '2026-12-21', corporate_actions: { checked_from: '2021-01-01', checked_to: '2026-12-21', events: [{ ex_date: '2026-12-18', kind: 'SPLIT', factor: 0.2 }] } };
  const lot = { type: 'STOCK', id: 'S', quantity: 100, avg_cost: 1000, buy_date: '2026-06-01', cost_basis: 'broker_adjusted' };
  const run = h => { const al = W.sellAlerts(h, row, 200, { today: '2026-12-22', weightPct: 30, quantity: 100, highest: { value: 260 }, rules }); return { al, v: W.holdingVerdict(al).verdict, pos: W.position(h, row) }; };
  for (const file_asof of ['2026-12-16', null]) {
    const r = run({ ...lot, file_asof });
    assert.equal(r.v, 'WATCH', String(file_asof));
    assert.ok(!r.al.some(a => a.severity === 'SELL' || a.severity === 'TRIM'), JSON.stringify(r.al));
    const c = r.al.find(a => a.code === 'COST_BASIS_CHECK');
    assert.equal(c.severity, 'WATCH'); assert.match(c.text, /2026-12-18/);
    assert.equal(r.pos.ok, false, 'no value and no ticket from this row');
    assert.match(W.afterCostCheck({ ...lot, file_asof }, 200, '2026-12-22', null, { row }).reason, /^COST_BASIS_CHECK/);
    assert.match(W.profitReview({ ...lot, file_asof }, 200, '2026-12-22', null, 0.033, { row }).reason, /^COST_BASIS_CHECK/);
  }
  assert.match(run({ ...lot, file_asof: null }).al.find(a => a.code === 'COST_BASIS_CHECK').text, /Set the date/);
  // audit 1 (P10-1): brokers show the new shares only some days after the ex-date, so a file of the ex-date or the next 5 days may be the old one too
  for (const file_asof of ['2026-12-18', '2026-12-19', '2026-12-23']) {
    const r = run({ ...lot, file_asof });
    assert.deepEqual([r.v, r.pos.ok, r.pos.cb.reason, r.pos.cb.load_from], ['WATCH', false, 'HOLDINGS_FILE_TOO_SOON_AFTER_SPLIT', '2026-12-24'], file_asof);
    assert.match(r.al.find(a => a.code === 'COST_BASIS_CHECK').text, /only some days later.*dated 24 Dec 2026 or later/);
    assert.ok(!r.al.some(a => a.severity === 'SELL' || a.severity === 'TRIM'), file_asof);
  }
  assert.match(run({ ...lot, file_asof: '2026-12-16' }).al.find(a => a.code === 'COST_BASIS_CHECK').text, /dated 24 Dec 2026 or later/);
  // a file from the 6th day on, a lot bought after the split, or a lot written as bought: worked out as before
  assert.equal(run({ ...lot, file_asof: '2026-12-24' }).pos.ok, true);
  assert.equal(run({ ...lot, buy_date: '2026-12-18', file_asof: '2026-12-19' }).pos.ok, true, 'bought on the ex-date: already the new shares');
  assert.equal(run({ ...lot, buy_date: '2026-12-19', file_asof: null }).pos.ok, true);
  assert.equal(run({ ...lot, cost_basis: 'original', file_asof: '2026-12-16' }).pos.quantity, 500);
  assert.equal(run({ ...lot, buy_date: null, file_asof: null }).v, 'WATCH', 'no buy date and no file date: cannot tell');
  // a CONFIRMED red flag still says SELL
  assert.equal(W.holdingVerdict(W.sellAlerts({ ...lot, file_asof: null }, row, 200, { rules, redFlags: [{ symbol: 'S', type: 'x', level: 'CONFIRMED' }] })).verdict, 'SELL');
});

test('09-4: the BUY live quote is used only on its own IST day, and its time is in the note', () => {
  const t = { live_guard: { quotes: { A: { state: 'PASS', ltp: 101, prev_close: 100, quote_ts: '22-Dec-2026 10:35:12' }, B: { state: 'NOT_CHECKED', ltp: 5, quote_ts: '22-Dec-2026 10:35:12' }, C: { state: 'PASS', ltp: 101, prev_close: 100 } } } };
  const q = W.buyQuote(t, 'A', '2026-12-22');
  assert.equal(q.ltp, 101); assert.match(q.time_text, /Live price 101\.00 taken at 22-Dec-2026 10:35:12 IST/);
  assert.equal(W.buyQuote(t, 'A', '2026-12-23'), null, 'a later day: not live');
  assert.equal(W.buyQuote(t, 'B', '2026-12-22'), null); assert.equal(W.buyQuote(t, 'C', '2026-12-22'), null, 'no quote time'); assert.equal(W.buyQuote({}, 'A', '2026-12-22'), null);
  const tk = W.orderTicket({ side: 'BUY', symbol: 'A', prev_close: 100, live: 101, live_text: q.time_text, rules: { stop_loss_from_entry_pct: 18 } });
  assert.ok(tk.notes.includes(q.time_text));
  assert.match(W.orderTicket({ side: 'BUY', symbol: 'A', prev_close: 100, live: null, rules: { stop_loss_from_entry_pct: 18 } }).limit.text, /live price not known/);
});

test('09-7: after the trim the holding is at 10% of what remains, at most one share above (it does not repeat for days)', () => {
  for (const w of [10.5, 12, 20, 30, 50, 90]) for (const q of [37, 1000, 9999]) {
    const n = W.trimQuantity(q, w, 10), other = q * (100 - w) / w, after = (q - n) / (q - n + other) * 100, oneMore = (q - n - 1) / (q - n - 1 + other) * 100;
    assert.ok(after >= 10 - 1e-9 && oneMore < 10 + 1e-9, `${w}% of ${q}: ${n} -> ${after}`);
  }
  const al = W.sellAlerts({ type: 'STOCK', id: 'S', quantity: 100, avg_cost: 1 }, null, 1, { weightPct: 100, quantity: 100, rules: { trim_above_weight_pct: 10, trim_to_weight_pct: 10 } });
  assert.equal(W.holdingVerdict(al).verdict, 'WATCH', 'the only holding: never a ticket to sell all of it');
  assert.match(al.find(a => a.rule === 'D22d').text, /only stock or equity fund in your file/);
});

test('09-8: a loss still to be used absorbs a booked gain first, so no "use the exemption" row is shown', () => {
  const tc = rn6Tc(), t = '2027-02-15', lots = W.taxLots([{ type: 'STOCK', id: 'A', quantity: 1000, avg_cost: 100, buy_date: '2024-01-05', account: null }], { A: 200 }, t, tc);
  const run = o => W.harvestPreview(lots, tc, t, { surchargePct: 0, includeCosts: false, ...o });
  for (const o of [{ carried: { stcl: 100000, ltcl: 0 } }, { carried: { stcl: 0, ltcl: 5000 } }, { realised: { stcg: 0, ltcg: 0, stcl: 80000, ltcl: 0 } }]) {
    const h = run(o);
    assert.deepEqual(h.fill, []); assert.ok(h.flags.includes('LOSS_ABSORBS_FIRST')); assert.ok(h.notes.some(n => /used up first/.test(n)));
  }
  assert.equal(run({}).fill.length, 1); assert.ok(!run({}).flags.includes('LOSS_ABSORBS_FIRST'));
  // the carried loss is covered by what was booked: the exemption can be used again
  assert.equal(run({ carried: { stcl: 20000, ltcl: 0 }, realised: { stcg: 20000, ltcg: 0, stcl: 0, ltcl: 0 } }).fill.length, 1);
});

test('09-9: the tax line of a SELL / TRIM ticket names the lots the demat gives up first (FIFO), not the row that fired', () => {
  const base = { side: 'SELL', symbol: 'S', prev_close: 100, today: '2026-12-22', long_term_months: 12, rules: {}, buy_date: '2026-12-10' };
  const one = W.orderTicket({ ...base, quantity: 50, lots: [{ buy_date: '2025-12-08', quantity: 50 }] }).tax;
  assert.equal(one.term, 'LONG_TERM'); assert.match(one.text, /long term \(LTCG\).*2025-12-08/);
  const two = W.orderTicket({ ...base, quantity: 70, lots: [{ buy_date: '2025-12-08', quantity: 50 }, { buy_date: '2026-12-10', quantity: 20 }] }).tax;
  assert.equal(two.term, 'MIXED'); assert.match(two.text, /50 long term \(LTCG\), lot of 2025-12-08; 20 short term \(STCG\), lot of 2026-12-10, long term from 2027-12-11/);
  assert.equal(W.orderTicket({ ...base, quantity: 50, lots: null }).tax.term, null, 'the lots cannot be ordered: not known, never the row\'s own date');
  assert.equal(W.orderTicket({ ...base, quantity: 50 }).tax.term, 'SHORT_TERM', 'one lot, no FIFO question: as before');
});

test('09-10: the triage harvest value uses what you really booked; without booked figures it says "at most"', () => {
  const tc = rn6Tc(), tax = W.taxFromConstants(tc), row = { symbol: 'X', asof: '2026-12-21', decision: 'AVOID', triage_inputs: { rank: 200, below_200dma: true, return_12m_pct: -30, red_flags: [] } };
  const h = { type: 'STOCK', id: 'X', quantity: 1000, avg_cost: 1000, buy_date: '2026-06-01' }, px = { value: 600, source: 's', asof: '2026-12-21' };
  const run = (booked, hold = h) => W.triage(hold, px, row, '2026-12-22', 1e7, { gainsAvailable: 'STCG', tax, holdRank: 40, booked });
  const r = run({ realised: { stcg: 1000, ltcg: 0, stcl: 0, ltcl: 0 }, carried: null, tc, surchargePct: 0 });
  assert.equal(r.harvest_value, 208); assert.match(r.harvest_math, /399000 of the loss is carried forward/);
  const old = run({ realised: null, carried: null, tc, surchargePct: null });
  assert.equal(old.harvest_value, 83200); assert.match(old.harvest_math, /At most.*only if you booked at least that much/);
  assert.match(run(undefined).harvest_math, /At most/);
  // no buy date: short or long term is not known, so no number is guessed
  const nd = run({ realised: { stcg: 1000 }, carried: null, tc, surchargePct: 0 }, { ...h, buy_date: null });
  assert.equal(nd.harvest_value, null); assert.match(nd.harvest_math, /buy date/);
});
// AS-51 / AS-56 (SYNTHETIC lots): a 40% loss on a stock ranked 200, in every state of the row
const asRow = (flags = [], more = {}) => ({ symbol: 'X', asof: '2026-12-21', decision: 'AVOID', rank: 200, flags, reasons: [], triage_inputs: { rank: 200, below_200dma: true, return_12m_pct: -30, red_flags: [] }, ...more });
const asLot = { type: 'STOCK', id: 'X', quantity: 1000, avg_cost: 1000, buy_date: '2025-06-02' }, asPx = { value: 600, source: 'SYNTHETIC', asof: '2026-12-21' };
const asTriage = (hold, row, opts = {}) => W.triage(hold, asPx, row, '2026-12-22', 1e7, { gainsAvailable: 'STCG', tax: W.taxFromConstants(rn6Tc()), holdRank: 40, ...opts });
test('AS-51: a lot without a buy date is never called a short-term loss and gets no harvest value', () => {
  for (const gainsAvailable of ['STCG', 'LTCG_ABOVE_EXEMPTION', null]) for (const booked of [undefined, { realised: { stcg: 500000 }, carried: null, tc: rn6Tc(), surchargePct: 0 }]) {
    const r = asTriage({ ...asLot, buy_date: null }, asRow(), { gainsAvailable, booked }), at = `${gainsAvailable} ${!!booked}`;
    assert.equal(r.decision, 'EXIT_HARVEST', at);
    assert.equal(r.harvest_value, null, at); assert.match(r.harvest_math, /buy date/, at);
    assert.ok(!/^(Short|Long)-term capital loss/.test(r.tax_note), r.tax_note); assert.match(r.tax_note, /buy_date/, at);
    assert.ok(r.reasons.includes('BUY_DATE_MISSING_TAX_TERM_UNKNOWN') && !r.reasons.some(x => /STCL/.test(x)), at);
  }
  assert.match(asTriage(asLot, asRow(), { tax: {} }).tax_note, /^Not known whether/);                                          // no tax constants: no term either
  // with a buy date: as before
  const st = asTriage({ ...asLot, buy_date: '2026-06-01' }, asRow());
  assert.equal(st.harvest_value, 83200); assert.match(st.tax_note, /^Short-term capital loss/);
  assert.match(asTriage(asLot, asRow()).tax_note, /^Long-term capital loss/);
});
test('AS-56: triage never says EXIT / HARVEST from a loss when cost and price are not comparable', () => {
  const states = [['DEMERGER_ADJUSTED 2026-04-30'], ['DEMERGER_UNADJUSTED_REVIEW 2026-04-30'], ['DEMERGER_UNADJUSTED_REVIEW'], ['UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND'],
    ['UNADJUSTED_CASH_EVENT 2026-08-14 RIGHTS'], ['DEMERGER_UNADJUSTED_REVIEW 2025-02-03']];                                    // the last: before the buy date, the trend and rank are false
  for (const flags of states) {
    const r = asTriage(asLot, asRow(flags));
    assert.equal(r.decision, 'WATCH', flags[0]); assert.equal(r.step, null, flags[0]); assert.equal(r.harvest_value, null, flags[0]);
    assert.ok(r.reasons.some(x => x.startsWith('COST_BASIS_CHECK:')), r.reasons.join()); assert.equal(r.tax_note, undefined);
    assert.equal(W.triageAlert(r), null);
  }
  for (const f of ['CA_RESIDUAL_REVIEW 2026-03-09', 'UNEXPLAINED_MOVE 2026-03-09']) assert.equal(asTriage(asLot, asRow([f])).decision, 'NEEDS_DATA', f);   // as before: nothing is worked out
  // a CONFIRMED red flag stays EXIT at step 1, without a rupee figure from the false loss
  const redFlags = [{ symbol: 'X', type: 'fraud', level: 'CONFIRMED' }];
  for (const flags of states.slice(0, 5)) {
    const r = asTriage(asLot, asRow(flags), { redFlags });
    assert.deepEqual([r.decision, r.step, r.harvest_value], ['EXIT_HARVEST', 1, null], flags[0]);
    assert.ok(r.reasons.includes('RED_FLAG_CONFIRMED:fraud')); assert.match(r.harvest_math, /cost basis/);
  }
  // clean, bought after the event, or checked by Jay: the real EXIT stays
  for (const [hold, flags] of [[asLot, []], [{ ...asLot, buy_date: '2026-05-04' }, ['DEMERGER_ADJUSTED 2026-04-30']], [{ ...asLot, cost_basis_checked: true }, ['DEMERGER_ADJUSTED 2026-04-30']],
    [{ ...asLot, buy_date: '2026-09-01' }, ['UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND']]]) assert.equal(asTriage(hold, asRow(flags)).decision, 'EXIT_HARVEST', flags[0]);
});
test('AS-50: the alerts a card shows always give the verdict of Today\'s list, and a real SELL is never hidden', () => {
  const top = l => ['SELL', 'TRIM', 'WATCH'].find(s => l.some(a => a.severity === s)) || 'HOLD';
  for (const v of V.holding_verdict.filter(x => x.holding_type === 'STOCK')) assert.equal(top(W.shownAlerts(v.alerts)), v.expect.verdict, v.id);
  // every pair and triple of the alerts a lot can carry
  const A = [['STOP_LOSS_ENTRY', 'SELL'], ['STOP_LOSS_TRAIL', 'SELL'], ['RED_FLAG_CONFIRMED', 'SELL'], ['RED_FLAG_SUSPECTED', 'WATCH'], ['RANK_EXIT', 'SELL'], ['RANK_EXIT_PENDING', 'WATCH'], ['TRIM', 'TRIM'],
    ['ALGO_EXIT', 'SELL', { algo_position: true }], ['ALGO_EXIT', 'WATCH', { algo_position: false }], ['DEMERGER_CHECK', 'WATCH'], ['DEMERGER_CHECK', 'WATCH', { price_only: true }], ['DEMERGER_CHECK', 'WATCH', { rank_only: true }],
    ['CASH_EVENT_CHECK', 'WATCH'], ['PRICE_JUMP_CHECK', 'WATCH'], ['COST_BASIS_CHECK', 'INFO'], ['NOT_IN_MODEL_DATA', 'INFO'], ['PROFIT_REVIEW', 'INFO'], ['ANYTHING_ELSE', 'SELL']]
    .map(([code, severity, more]) => ({ code, severity, rule: 'x', text: 'the text', ...more }));
  for (const a of A) for (const b of A) for (const c of A) {
    const l = [a, b, c], s = W.shownAlerts(l), v = W.holdingVerdict(l).verdict;
    assert.equal(top(s), v, l.map(x => x.code).join());
    assert.equal(s.length, 3); assert.deepEqual(s.map(x => x.code), l.map(x => x.code));                                       // nothing is dropped
    if (l.some(x => x.code === 'RED_FLAG_CONFIRMED')) assert.equal(v, 'SELL');
  }
  // the switched-off stop-loss keeps its text and says that it is not applied; the input is not changed
  const l = [A[0], A[10]], s = W.shownAlerts(l);
  assert.equal(s[0].severity, 'WATCH'); assert.match(s[0].text, /^Not applied.*check by hand.*the text$/); assert.equal(A[0].severity, 'SELL'); assert.equal(A[0].text, 'the text');
  assert.equal(W.shownAlerts([A[0]])[0], A[0], 'a clean stop-loss is shown as it is');
  assert.deepEqual(W.shownAlerts(null), []);
});
test('09-13: a net loss written as a negative booked gain is read as a loss, and said', () => {
  const tc = rn6Tc(), a = W.gainsSetOff({ stcg: -50000, ltcg: 300000 }, null, tc, { surchargePct: 0 }), b = W.gainsSetOff({ stcl: 50000, ltcg: 300000 }, null, tc, { surchargePct: 0 });
  assert.equal(a.tax, b.tax); assert.deepEqual(a.carry_forward, b.carry_forward);
  assert.ok(a.flags.includes('NEGATIVE_GAIN_READ_AS_LOSS')); assert.ok(!b.flags.includes('NEGATIVE_GAIN_READ_AS_LOSS'));
  assert.equal(W.gainsSetOff({ ltcg: -10, ltcl: 5 }, null, tc, {}).carry_forward.ltcl, 15);
  const lots = W.taxLots([{ type: 'STOCK', id: 'L', quantity: 100, avg_cost: 500, buy_date: '2026-09-01' }], { L: 400 }, '2027-02-15', tc);
  const p = o => W.harvestPreview(lots, tc, '2027-02-15', { realised: o, surchargePct: 0, includeCosts: false });
  assert.deepEqual(p({ stcg: 30000, ltcg: -4000 }).losses, p({ stcg: 30000, ltcl: 4000 }).losses);
  assert.ok(p({ stcg: 30000, ltcg: -4000 }).notes.some(n => /minus sign/.test(n)));
});

test('09-11, D215: some time after the list was due a morning run that never came is said out loud, not "not published yet"', () => {
  const f = { generated_at_ist: '2026-12-21T19:22:44+05:30', data_asof: '2026-12-21', freshness: { is_stale: false }, pipeline_status: { expected_session: '2026-12-21' }, actions_valid_from: { session_date: '2026-12-22' } };
  const at = t => W.freshnessView(f, t);
  // the times come from data/day_times.json; without it the early set counts, and with the switch on "old" 11:30
  const old = t => W.freshnessView(f, t, { times: DAY_TIMES.sets.old });
  assert.equal(old('2026-12-22T11:29').awaiting_morning_run, true); assert.equal(old('2026-12-22T11:30').morning_run_missing, true);
  assert.match(old('2026-12-22T09:00').note, /at about 10:40 IST/); assert.match(at('2026-12-22T08:00').note, /by 09:00 IST/);
  for (const t of ['2026-12-22T09:14', '2026-12-22T09:15']) assert.equal(W.freshnessView(f, t, { times: DAY_TIMES.sets.early }).morning_run_missing, at(t).morning_run_missing);
  for (const t of ['2026-12-22', '2026-12-22T09:00', '2026-12-22T09:14']) { const v = at(t); assert.equal(v.awaiting_morning_run, true, t); assert.equal(v.morning_run_missing, false, t); }
  for (const t of ['2026-12-22T09:15', '2026-12-22T16:00']) {
    const v = at(t);
    assert.equal(v.awaiting_morning_run, false); assert.equal(v.morning_run_missing, true); assert.equal(v.stale, false);
    assert.match(v.note, /morning run did not publish/); assert.match(v.text, /without today's newspapers and red flags/);
  }
  assert.equal(at('2026-12-21T20:00').morning_run_missing, false, 'the evening before');
  assert.equal(W.freshnessView({ ...f, generated_at_ist: '2026-12-22T10:36:00+05:30' }, '2026-12-22T16:00').morning_run_missing, false);
});

test('09-12: a buy date after today is a row error, and never an STCG row with blank days', () => {
  const csv = d => `type,id,name,quantity,avg_cost,buy_date\nSTOCK,S,x,10,100,${d}\n`;
  assert.deepEqual(W.parseHoldingsCsv(csv('2027-05-01'), '2026-12-22'), { rows: [], errors: ['LINE_2_INVALID:buy_date_after_today'],
    not_read: [{ line: 2, type: 'STOCK', id: 'S', columns: ['buy_date_after_today'] }] });
  assert.equal(W.parseHoldingsCsv(csv('2026-12-22'), '2026-12-22').rows.length, 1);
  assert.equal(W.parseHoldingsCsv(csv('2027-05-01')).rows.length, 1, 'without a day the file is only read');
  const r = W.afterCostCheck({ type: 'STOCK', id: 'S', quantity: 1, avg_cost: 100, buy_date: '2027-05-01' }, 120, '2026-12-22', rn6Tc(), {});
  assert.equal(r.ok, false); assert.equal(r.reason, 'DATE_INVALID');
});

test('09-17 (c): an ISIN-only fund file is matched through the site\'s ISIN list; an ISIN outside the list stays "not checked"', () => {
  const rows = [{ code: '1', name: 'F', members: { source: 'YOUR_FILE', label: 'F', weighted: true, members: [{ symbol: null, isin: 'INE000SYNA01', weight_pct: 5 }, { symbol: null, isin: 'INE000SYNZ01', weight_pct: 1 }] } }];
  const r = W.pickFundOverlap(['SYN_A'], rows, { INE000SYNA01: 'SYN_A' });
  assert.deepEqual(r.hits.map(h => [h.symbol, h.funds[0].weight_pct]), [['SYN_A', 5]]);
  assert.match(r.unchecked[0].text, /1 of 2 rows without an NSE symbol/);
  const full = W.pickFundOverlap(['SYN_B'], rows, { INE000SYNA01: 'SYN_A', INE000SYNZ01: 'SYN_Z' });
  assert.deepEqual(full.unchecked, []); assert.match(full.text, /None of today/);
  assert.match(W.pickFundOverlap(['SYN_A'], rows, null).unchecked[0].text, /ISIN list is not loaded/);
});
test('09-17 (g): a short-term need without months stays safe in the FD and says what is missing', () => {
  const src = { source: 'T', asof: '2026-12-01' }, tax = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ...src };
  const p = { investable_cash: 100000, monthly_expenses: 0, emergency_months: 0, short_term_need: { amount: 50000 }, equity_split: { index_pct: 100, flexi_pct: 0 } };
  for (const need of [{ amount: 50000 }, { amount: 50000, months: 0 }]) {
    const a = W.allocate({ ...p, short_term_need: need }, { FD: { value: 7, ...src }, ARBITRAGE: { value: 7, ...src } }, tax, { today: '2026-12-22' });
    const b = a.buckets.find(x => x.bucket === 'SHORT_TERM_FD');
    assert.equal(b.amount, 50000); assert.ok(!/undefined|null/.test(b.why), b.why); assert.ok(a.warnings.includes('SHORT_TERM_MONTHS_MISSING'));
  }
});

test('SELL + TRIM of one stock on one day: the shares already in the SELL ticket count towards the trim', () => {
  const lots = [{ index: 0, quantity: 60, buy_date: '2025-01-10', account: 'A' }, { index: 1, quantity: 30, buy_date: '2026-11-01', account: 'A' }, { index: 2, quantity: 30, buy_date: '2025-06-01', account: 'B' }];
  // 120 shares at 30%: back to 10% of what remains = floor(120 x 20 / (30 x 0.9)) = 88
  assert.equal(W.trimLots(lots, 30, 10).quantity, 88);
  const r = W.trimLots(lots, 30, 10, [{ account: 'A', quantity: 30 }]);
  assert.equal(r.needed, 88); assert.equal(r.sold, 30); assert.equal(r.quantity, 58);
  // the SELL took the oldest 30 of demat A, so 30 of that lot are left, then demat B's lot
  assert.deepEqual(r.lines, [{ index: 0, buy_date: '2025-01-10', quantity: 30, account: 'A' }, { index: 2, buy_date: '2025-06-01', quantity: 28, account: 'B' }]);
  assert.match(r.text, /needs 88 of 120 shares; 30 are already in your SELL ticket, so 58 more/);
  const none = W.trimLots(lots, 11, 10, [{ account: 'A', quantity: 30 }]);
  assert.equal(none.quantity, 0); assert.equal(none.needed, 12); assert.deepEqual(none.lines, []); assert.match(none.text, /no extra TRIM/);
});

test('Algo exits not checked on a stock you hold: a note, WATCH only for a row you marked as an algo position', () => {
  const algo = { status: 'OK', exit_not_checked: [{ symbol: 'S', reasons: ['PRICE_GAPS_IN_LOOKBACK'] }] };
  const n = W.algoNotCheckedAlerts({ id: 'S' }, algo)[0], m = W.algoNotCheckedAlerts({ id: 'S', algo_strategy: 'donchian_55' }, algo)[0];
  assert.equal(n.severity, 'INFO'); assert.equal(m.severity, 'WATCH'); assert.match(n.text, /PRICE_GAPS_IN_LOOKBACK/);
  assert.equal(W.holdingVerdict([n]).verdict, 'HOLD'); assert.equal(W.holdingVerdict([m]).verdict, 'WATCH');
  assert.deepEqual(W.algoNotCheckedAlerts({ id: 'T' }, algo), []); assert.deepEqual(W.algoNotCheckedAlerts({ id: 'S' }, null), []); assert.deepEqual(W.algoNotCheckedAlerts({ id: 'S' }, { exit_not_checked: 'x' }), []);
});

test('last audit 1, Block 6: a marked row is judged by the signal it was bought on, and says so when nothing is watched', () => {
  const sig = (signal_at, state, since, more) => ({ symbol: 'S', strategy: 'donchian_55', state, signal_at, since: since || signal_at, blocked_by: [], ...more });
  const algo = (...open_signals) => ({ status: 'OK', signals: [], open_signals, open_signals_status: { status: 'ok' } });
  const row = { id: 'S', algo_strategy: 'donchian_55', buy_date: '2026-12-24' };
  const two = [sig('2026-12-15', 'VALID'), sig('2026-12-23', 'STOPPED', '2026-12-30')];
  assert.equal(W.algoOwnSignal(two, 'S', 'donchian_55', '2026-12-24'), two[1]);
  assert.equal(W.algoOwnSignal(two, 'S', 'donchian_55', '2026-12-31'), two[0]);                     // the newer one was over before he bought
  assert.equal(W.holdingVerdict(W.algoPositionAlerts(row, algo(...two), '2026-12-31')).verdict, 'SELL');
  // a day without a price: only the row that was bought on that signal hears of it
  const gap = algo(sig('2026-12-15', 'VALID', null, { blocked_by: ['DATA_CHECK'], state_reason: 'DATA: no price' }), sig('2026-12-23', 'VALID'));
  assert.deepEqual(W.algoNotCheckedAlerts(row, gap), []);
  assert.match(W.algoNotCheckedAlerts({ ...row, buy_date: '2026-12-16' }, gap)[0].text, /DATA: no price/);
  const none = W.algoNotCheckedAlerts(row, algo());
  assert.match(none[0].text, /No stop, target or time limit is watched/);
  assert.equal(W.holdingVerdict(none).verdict, 'WATCH');
  assert.deepEqual(W.algoNotCheckedAlerts({ id: 'S' }, algo()), []);                                // not marked: nothing
});

// ---------- batch B8 part 1 (audit 22 Dec 2026) ----------
test('AS-54: a dated constant is EXPIRED from the day after its end date, whatever the file said when it was built', () => {
  const ppf = { value: 0.071, effective_from: '2026-10-01', status: 'SECONDARY', valid_until: '2026-12-31', expired: false };
  assert.deepEqual(W.constantStatus(ppf, '2026-12-31'), { status: 'CURRENT', until: '2026-12-31', by: 'valid_until' });
  assert.deepEqual(W.constantStatus(ppf, '2027-01-01'), { status: 'EXPIRED', until: '2026-12-31', by: 'valid_until' });
  assert.equal(W.constantStatus({ ...ppf, expired: true }, '2026-12-01').status, 'EXPIRED');            // the engine's own mark always counts
  assert.equal(W.constantStatus({ value: 0, review_by: '2027-12-06' }, '2027-12-07').by, 'review_by');
  assert.equal(W.constantStatus({ value: 0 }, '2030-01-01').status, 'CURRENT');                         // no end date in the file
  assert.equal(W.constantStatus({ value: null, valid_until: '2027-03-31' }, '2026-12-22').status, 'MISSING');
  assert.equal(W.constantStatus(null, '2026-12-22').status, 'MISSING');
});

test('AS-58: only a real tag counts - a plain holdings.csv row (the parser\'s defaults) has none', () => {
  const HEAD = 'type,id,name,quantity,avg_cost,buy_date';
  const plain = W.parseHoldingsCsv(HEAD + '\nSTOCK,SYN_A,A,10,100,2026-01-02\nMF,120716,F,1,1,2025-06-01\n').rows;
  assert.equal(plain[0].cost_basis, 'broker_adjusted'); assert.equal(plain[1].mf_kind, 'equity');
  assert.deepEqual(plain.map(W.hasTags), [false, false]);
  assert.deepEqual(W.backupDoc(null, plain, null).lot_tags, []);
  const tagged = W.parseHoldingsCsv(HEAD + ',cost_basis,mf_kind,algo_strategy,cost_basis_checked,account\nSTOCK,SYN_A,A,10,100,2026-01-02,original,,,,\nMF,120716,F,1,1,2025-06-01,,debt,,,\n' +
    'STOCK,SYN_B,B,10,100,2026-01-02,,,donchian_55,,\nSTOCK,SYN_C,C,10,100,2026-01-02,,,,yes,\nSTOCK,SYN_D,D,10,100,2026-01-02,,,,,Demat-2\n').rows;
  assert.deepEqual(tagged.map(W.hasTags), [true, true, true, true, true]);
  assert.deepEqual(W.backupDoc(null, tagged, null).lot_tags.map((t) => t.id), ['SYN_A', '120716', 'SYN_B', 'SYN_C', 'SYN_D']);
});

test('AS-59: the planner\'s short-term step and the idle-cash table give one answer for FD and arbitrage (exit load, STT, surcharge, exemption)', () => {
  const tc = rn6Tc(), today = '2026-12-07', src = { source: 'SYNTHETIC', asof: '2026-12-01' };
  const both = (months, arb, tax, amount = 200000) => {
    const rates = { FD: { value: 7, ...src }, ARBITRAGE: { value: 7, ...src, ...arb } };
    const inp = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ...src, tc, ...tax };
    const a = W.allocate({ investable_cash: 1000000, monthly_expenses: 0, emergency_months: 0, short_term_need: { amount, months } }, rates, inp, { today });
    const i = W.idleCashCompare(amount, W.needDays(today, months), rates, tc, { today, slabRatePct: 30, surchargePct: inp.surchargePct, ltcgExemptionRemaining: inp.ltcgExemptionRemaining });
    const row = Object.fromEntries(i.rows.map((r) => [r.product, r])), b = a.buckets[0], arbWins = row.ARBITRAGE.net_gain > row.FD.net_gain;
    assert.equal(b.bucket, arbWins ? 'SHORT_TERM_ARBITRAGE' : 'SHORT_TERM_FD');
    assert.equal(b.postTaxPct, row[arbWins ? 'ARBITRAGE' : 'FD'].post_tax_pct);
    assert.ok(b.why.includes(`FD ${row.FD.post_tax_pct}% vs arbitrage ${row.ARBITRAGE.post_tax_pct}% post-tax`), b.why);
    return [b.bucket, row.ARBITRAGE.post_tax_pct];
  };
  // 13 months, 7% a year, Rs 2,00,000: gain 15,220. The sale is in the next financial year, whose own Rs 1,25,000 is untouched: no tax
  // -> 7.00, whatever is left of this year's (G356; before: none entered -> taxed in full -> 6.09)
  assert.deepEqual(both(13, {}, { ltcgExemptionRemaining: 125000 }), ['SHORT_TERM_ARBITRAGE', 7]);
  assert.deepEqual(both(13, {}, {}), ['SHORT_TERM_ARBITRAGE', 7]); assert.deepEqual(both(13, {}, { ltcgExemptionRemaining: 0 }), ['SHORT_TERM_ARBITRAGE', 7]);
  assert.equal(both(12, {}, { ltcgExemptionRemaining: 125000 })[1], 5.54);                    // exactly 12 months is still 20% x 1.04
  assert.equal(both(13, { exit_load_pct: 1 }, { ltcgExemptionRemaining: 125000 })[1], 6.01);   // before: the planner said 7, the table 6.01
  assert.equal(both(6, { exit_load_pct: 1, exit_load_within_days: 365 }, {})[0], 'SHORT_TERM_FD');   // before: the planner chose arbitrage
  both(13, {}, { surchargePct: 15 }); both(9, { exit_load_pct: 0.25, exit_load_within_days: 30 }, { surchargePct: 37 }); both(1.5, {}, {}); both(18, {}, { ltcgExemptionRemaining: 5000 }, 900000);
  // the two functions share the arithmetic, so the short form (no charges known) agrees too
  assert.equal(W.postTaxYield('ARBITRAGE', 7, { cessPct: 4, ltcgRatePct: 12.5, longTermMonths: 12 }, { holdingMonths: 13, amount: 200000 }).postTaxPct, 6.09);
});

test('AS-61: a loss typed with a minus sign is read as that loss, booked this year or carried forward, and said; never as 0', () => {
  const tc = rn6Tc(), sur = { surchargePct: 0 };
  const plus = W.gainsSetOff({ stcg: 50000, stcl: 10000, ltcg: 0, ltcl: 3000 }, { stcl: 5000, ltcl: 2000 }, tc, sur);
  const minus = W.gainsSetOff({ stcg: 50000, stcl: -10000, ltcg: 0, ltcl: '-3000' }, { stcl: '-5000', ltcl: -2000 }, tc, sur);
  assert.equal(plus.net_stcg, 35000);
  for (const k of ['net_stcg', 'net_ltcg', 'tax', 'carry_forward']) assert.deepEqual(minus[k], plus[k], k);
  assert.deepEqual(plus.flags, []); assert.deepEqual(minus.flags, ['NEGATIVE_LOSS_READ_AS_LOSS']);
  assert.deepEqual(W.gainsSetOff({ stcg: 50000 }, { ltcl: -2000 }, tc, sur).flags, ['NEGATIVE_LOSS_READ_AS_LOSS']);
  assert.deepEqual(W.gainsSetOff({ stcg: 50000, stcl: '-10,000' }, null, tc, sur).flags, ['TAX_FIGURE_NOT_READABLE']);
  const lots = W.taxLots([{ type: 'STOCK', id: 'SYN_A', quantity: 10, avg_cost: 200, buy_date: '2026-06-01' }], { SYN_A: 100 }, '2026-12-22', tc);
  const h = W.harvestPreview(lots, tc, '2026-12-22', { realised: { stcg: 50000, stcl: -10000 }, surchargePct: 0 });
  assert.equal(h.base.net_stcg, 40000); assert.ok(h.notes.some((n) => /loss.*minus sign.*read as a loss of that amount/.test(n)), h.notes.join(' | '));
});

test('AS-63: a BUY ticket that was cut shows the risk and value % of the shares left, never those of the uncut size', () => {
  const base = { side: 'BUY', symbol: 'SYN_A', prev_close: 100, live: null, tc: rn6Tc(), rules: { stop_loss_from_entry_pct: 18, trim_above_weight_pct: 10 }, sizing: { capital: 1000000, risk_pct: 1 }, switch_on: SW_MET };
  const full = W.orderTicket(base), q = full.sizing, lim = full.gtt.buy_limit;
  assert.ok(q.quantity > 100 && full.text.includes(`(${q.risk_pct_of_capital}% of capital), value ${q.pct_of_capital}% of capital`), full.text);
  for (const n of [100, 0]) {
    const t = W.orderTicket({ ...base, budget: { quantity: n, quantity_before: q.quantity, cut: true, reason: 'SUM_OVER_CAPITAL', text: `Cut to ${n} (SYNTHETIC reason).` } }), z = t.sizing;
    assert.equal(z.quantity, n);
    assert.ok(close(z.pct_of_capital, n * lim / 1000000 * 100, 0.006), `value % ${z.pct_of_capital}`);
    assert.ok(close(z.risk_pct_of_capital, n * q.risk_per_share / 1000000 * 100, 0.006), `risk % ${z.risk_pct_of_capital}`);
    assert.ok(!t.text.includes(`value ${q.pct_of_capital}% of capital`) && !t.text.includes(q.risk_inr.toFixed(2)), t.text);
    assert.ok(t.text.includes(`now risk Rs ${z.risk_inr.toFixed(2)} (${z.risk_pct_of_capital}% of capital), value ${z.pct_of_capital}% of capital`), t.text);
  }
});

test('AS-64: the pill of a held BE / BZ stock outside the store names the series', () => {
  const d = { surveillance_series: [{ symbol: 'SYN_BZ', series: 'BZ' }], watchlist: [] };
  const pillOf = (sym) => W.checksPassed(W.checkInputs(d, sym)).pills.find((p) => p.id === 'LIQUIDITY_SERIES');
  assert.deepEqual(pillOf('SYN_BZ'), { id: 'LIQUIDITY_SERIES', state: 'FAIL', text: 'Liquidity & series: series BZ (surveillance)' });
  assert.equal(pillOf('SYN_OTHER').state, 'NOT_CHECKED');
});

test('AS-68: small edge cases of the calculators are said, never read as a number or dropped in silence', () => {
  const src = { source: 'SYNTHETIC', asof: '2026-12-01' }, tc = rn6Tc();
  // a blank text or a list is not a number
  for (const x of ['   ', [], [5]]) assert.equal(W.idleCashCompare(x, 30, {}, tc, { today: '2026-12-22' }).reason, 'AMOUNT_INVALID', JSON.stringify(x));
  assert.equal(W.rateOf({ value: ' ', ...src }), null); assert.equal(W.rateOf({ value: ' 7 ', ...src }), 7);
  // planner: a satellite cap outside 0-100 is not used, and said
  const plan = (cap) => W.allocate({ investable_cash: 100000, monthly_expenses: 0, emergency_months: 0, equity_split: { index_pct: 60, flexi_pct: 10, satellite_pct: 30 }, satellite_cap_pct: cap }, {}, { ...src }, {}).warnings;
  for (const cap of [150, -5, 'x']) assert.ok(plan(cap).includes('SATELLITE_CAP_INVALID'), String(cap));
  for (const cap of [null, undefined, 0, 25]) assert.ok(!plan(cap).includes('SATELLITE_CAP_INVALID'), String(cap));
  // holdings.csv: a column given twice is refused, as in the broker import (before: the last one won)
  const H = 'type,id,name,quantity,avg_cost,buy_date';
  assert.deepEqual(W.parseHoldingsCsv(H + ',Quantity\nSTOCK,SYN_A,A,10,100,2026-01-02,99\n'), { rows: [], errors: ['DUPLICATE_COLUMN:quantity'] });
  assert.equal(W.parseHoldingsCsv(H + ',note,note\nSTOCK,SYN_A,A,10,100,2026-01-02,a,b\n').rows.length, 1);   // a column the site does not read
  // month 00 / 13 is malformed
  for (const m of ['2026-00', '2026-13']) assert.equal(W.monthEndView({ symbols: { S: { c: [[m, 100]] } } }, 'S').reason, 'MONTH_END_MALFORMED', m);
  assert.equal(W.monthEndView({ symbols: { S: { c: [['2026-12', 100]] } } }, 'S').ok, true);
  // harvest text with both kinds of loss
  const lots = W.taxLots([{ type: 'STOCK', id: 'SYN_A', quantity: 10, avg_cost: 200, buy_date: '2025-01-01' }, { type: 'STOCK', id: 'SYN_A', quantity: 10, avg_cost: 200, buy_date: '2026-06-01' }], { SYN_A: 100 }, '2026-12-22', tc);
  assert.match(W.harvestPreview(lots, tc, '2026-12-22', {}).losses[0].text, /\(short-term and long-term loss\)/);
  // a negative exit load is refused, not added to the gain
  const idle = (el) => W.idleCashCompare(100000, 30, { ARBITRAGE: { value: 7, ...src, exit_load_pct: el } }, tc, { today: '2026-12-22' }).rows[2];
  assert.equal(idle(-1).reason, 'EXIT_LOAD_INVALID'); assert.equal(idle(101).reason, 'EXIT_LOAD_INVALID'); assert.equal(idle(0).ok, true);
  // a PPF rate dated after today is not used yet
  const ppf = { value: 7.1, source: 'SYNTHETIC', asof: '2027-01-01' };
  assert.deepEqual(W.ppfRateStatus(ppf, '2026-12-31'), { status: 'DATED_AFTER_TODAY' }); assert.equal(W.ppfRateStatus(ppf, '2027-01-01').status, 'CURRENT');
  const a = W.allocate({ investable_cash: 100000, monthly_expenses: 0, emergency_months: 0, ppf_planned_this_fy: 50000 }, { PPF: ppf }, { ...src, ppfAnnualCap: 150000 }, { today: '2026-12-31' });
  assert.ok(a.warnings.includes('PPF_RATE_DATED_AFTER_TODAY') && !a.buckets.some((b) => b.bucket === 'PPF'));
});
test('AS-68: today\'s charges are blocked, not short, when the IPFT period of the list day has run out', () => {
  const base = W.tradeCost('buy', 100000, V.constants['2026-12-04'], { includeSlippage: false });
  assert.equal(base.ok, true);
  const dp = JSON.parse(JSON.stringify(V.constants['2026-12-04'].dated_periods)); dp.ipft_contribution_rate.forEach((p) => { p.review_by = '2026-03-02'; });
  assert.deepEqual(W.tradeCost('buy', 100000, { ...V.constants['2026-12-04'], dated_periods: dp }, { includeSlippage: false }), { ok: false, reason: 'CONSTANTS_NOT_AVAILABLE', missing: ['ipft_contribution_rate'] });
});
test('AS-68: one stock on two lines of a fund file is one holding, also when only one line has the ISIN', () => {
  const f = (rows) => W.parseFundPortfolioCsv('ISIN,Symbol,Weight\n' + rows).rows.map((r) => [r.isin, r.symbol, r.weight_pct]);
  assert.deepEqual(f('INE000SYNA01,SYN_A,5\n,SYN_A,3\n'), [['INE000SYNA01', 'SYN_A', 8]]);
  assert.deepEqual(f(',SYN_A,3\nINE000SYNA01,SYN_A,5\n'), [['INE000SYNA01', 'SYN_A', 8]]);
  assert.deepEqual(f('INE000SYNA01,SYN_A,5\nINE000SYNB01,SYN_A,3\n').length, 2);                      // two ISINs = two securities
});
test('AS-68: the total line of a broker export is skipped, not reported as a bad row', () => {
  const r = W.importBrokerHoldings('Stock Name,ISIN,Quantity,Average buy price\nA,INE000SYNA01,10,100\nTotal,,10,\n', { isinMap: { INE000SYNA01: 'SYN_A' } });
  assert.deepEqual([r.rows.length, r.skipped, r.errors, r.unmapped], [1, 1, [], []]);
  const s = W.importBrokerHoldings('Symbol,Quantity,Average price\nSYN_A,10,100\nGRAND TOTAL,10,100\n', {});
  assert.deepEqual([s.rows.map((x) => x.id), s.skipped], [['SYN_A'], 1]);
  assert.deepEqual(W.importBrokerHoldings('Symbol,Quantity,Average price\nTOTAL,10,100\n', {}).rows.map((x) => x.id), ['TOTAL']);   // a bare TOTAL can be a symbol: kept
});

test('AS-72: the harvest vectors (also run by engine/costs_tax.py) give the same value in triage', () => {
  for (const v of V.harvest) {
    const h = { type: 'STOCK', id: 'SYN_H', quantity: 1, avg_cost: 3 * v.loss, buy_date: v.loss_term === 'LT' ? '2025-01-10' : '2026-10-10' };
    const row = { symbol: 'SYN_H', decision: 'AVOID', asof: '2026-12-04', triage_inputs: { rank: 90, below_200dma: true, return_12m_pct: -30, red_flags: [] } };
    const r = W.triage(h, { value: 2 * v.loss, source: 'SYNTHETIC', asof: '2026-12-04' }, row, v.on, 10 * v.loss, { gainsAvailable: v.offsets, tax: W.taxFromConstants(V.constants['2026-12-04']) });
    assert.equal(r.decision, 'EXIT_HARVEST'); assert.ok(close(r.harvest_value, v.expected), `${v.offsets} ${v.loss_term}: ${r.harvest_value}`);
  }
});
test('AS-72: every group of test_vectors.json is run by a test of this file (a new one nobody handles fails)', () => {
  const src = readFileSync(join(here, 'test_wealth_core.mjs'), 'utf8');
  assert.deepEqual(Object.keys(V).filter((g) => g !== '_about' && !new RegExp('\\bV\\.' + g + '\\b').test(src)), []);
});

// Audit 07-2 on the page: a split / bonus the price data missed must never look like a loss of Jay's own holding.
for (const v of V.price_jump_stops) {
  test(`Price jump ${v.id}: ${v.note}`, () => {
    const alerts = W.sellAlerts(v.holding, v.row, v.close, v.ctx), codes = alerts.map(a => a.code), pos = W.position(v.holding, v.row);
    for (const c of v.expect.codes_include) assert.ok(codes.includes(c), `missing ${c} in ${codes}`);
    for (const c of v.expect.codes_exclude) assert.ok(!codes.includes(c), `unexpected ${c} in ${codes}`);
    assert.equal(W.holdingVerdict(alerts).verdict, v.expect.verdict);
    assert.equal(pos.ok, v.expect.position_usable);
    if (!pos.ok) {
      assert.match(alerts.find(a => a.code === 'PRICE_JUMP_CHECK').text, /check by hand: price may include a split or bonus/i);
      assert.match(pos.label, /price may include a split or bonus/);
      assert.equal(W.afterCostCheck(v.holding, v.close, '2026-12-07', null, { row: v.row }).ok, false);
      assert.equal(W.profitReview(v.holding, v.close, '2026-12-07', null, 0.033, { row: v.row }).ok, false);
      assert.notEqual(W.triage(v.holding, { value: v.close, source: 'SYNTHETIC', asof: '2026-12-04' }, v.row, '2026-12-07', 100000, { redFlags: [] }).decision, 'EXIT_HARVEST');
    }
  });
}

// ---------- job 2 of 24 Dec 2026: G352, G353, G355, G356 (all SYNTHETIC lots and amounts) ----------
const DEM = 'DEMERGER_ADJUSTED 2026-04-30', DEM_LATE = 'DEMERGER_UNADJUSTED_REVIEW 2026-04-30';
test('G352 / G353: one test says when cost and price of a lot are not comparable, the same checks as the cards', () => {
  const codes = (hold, flags) => W.basisAlerts(hold, asRow(flags)).map((a) => a.code);
  assert.deepEqual(codes(asLot, [DEM]), ['DEMERGER_CHECK']); assert.deepEqual(codes(asLot, [DEM_LATE]), ['DEMERGER_CHECK']);
  assert.deepEqual(codes(asLot, ['UNADJUSTED_CASH_EVENT 2026-08-14 DIVIDEND']), ['CASH_EVENT_CHECK']);
  assert.deepEqual(codes(asLot, ['CA_RESIDUAL_REVIEW 2026-03-09']), ['PRICE_JUMP_CHECK']);
  // clean, bought after the event, or checked by Jay: the numbers stand
  assert.deepEqual(codes(asLot, []), []); assert.deepEqual(codes({ ...asLot, buy_date: '2026-05-04' }, [DEM]), []);
  assert.deepEqual(codes({ ...asLot, buy_date: '2026-05-04' }, [DEM_LATE]), [], 'a demerger before the buy date touches the rank only');
  assert.deepEqual(codes({ ...asLot, cost_basis_checked: true }, [DEM]), []);
  assert.deepEqual(W.basisAlerts({ ...asLot, type: 'MF' }, asRow([DEM])), []); assert.deepEqual(W.basisAlerts(asLot, null), []);
});
test('G352: an old VEDL lot shows no false loss in the tax lots, in a sale or in the harvest preview', () => {
  const tc = rn6Tc(), today = '2026-12-22', rows = (basis) => [
    { type: 'STOCK', id: 'VEDL', quantity: 100, avg_cost: 450, buy_date: '2025-06-02', line: 2, account: 'A', basis_check: basis },
    { type: 'STOCK', id: 'VEDL', quantity: 50, avg_cost: 250, buy_date: '2026-06-01', line: 3, account: 'A' },
    { type: 'STOCK', id: 'VEDL', quantity: 10, avg_cost: 350, buy_date: '2026-06-01', line: 4, account: 'B' }];
  const run = (basis) => { const L = W.taxLots(rows(basis), { VEDL: 300 }, today, tc); return [L, W.harvestPreview(L, tc, today, { realised: { stcg: 50000, ltcg: 400000 }, surchargePct: 0 })]; };
  const [L, H] = run(['DEMERGER_CHECK_2026-04-30']), [a, b] = L.groups;
  assert.equal(a.lots[0].gain, null); assert.deepEqual(a.lots[0].flags, ['COST_BASIS_CHECK:DEMERGER_CHECK_2026-04-30']);
  assert.equal(a.lots[1].gain, 2500, 'the lot bought after the demerger keeps its number');
  assert.equal(a.gain, null); assert.equal(a.value, 45000, 'the value of the shares held now is right');
  const s = W.fifoSale(a, 120);
  assert.deepEqual([s.ok, s.lines[0].gain, s.st_gain, s.lt_gain], [true, null, null, null]);
  // a sale in demat A takes the old lot first, so nothing is offered there; demat B is offered as before
  assert.deepEqual(H.losses.map((x) => [x.id, x.account]), [['VEDL', 'B']]); assert.deepEqual(H.fill, []);
  assert.deepEqual(H.excluded.map((x) => [x.id, x.account, x.reason]), [['VEDL', 'A', 'COST_BASIS_CHECK']]);
  assert.match(H.excluded[0].text, /check by hand/);
  const all = H.all_losses.tax_saved;
  // before: a loss of Rs 15,000 was offered for demat A
  const [L0, H0] = run([]);
  assert.equal(L0.groups[0].lots[0].gain, -15000); assert.equal(H0.losses.length, 2); assert.ok(H0.all_losses.tax_saved > all);
  assert.deepEqual(L0, W.taxLots(rows(undefined).map(({ basis_check, ...r }) => r), { VEDL: 300 }, today, tc));
});
test('G353: the P&L total leaves out a lot whose cost and price are not comparable; its value and weight stay', () => {
  const lot = (id, cost, value, more) => ({ type: 'STOCK', id, cost, value, ...more });
  const t = W.portfolioTotals([lot('VEDL', 45000, 30000, { basis_check: true }), lot('SYN_A', 10000, 12000)]);
  assert.deepEqual([t.pnl, t.pnl_pct, t.basis_check_count, t.total, t.cost, t.weight_base], [2000, 20, 1, 42000, 55000, 42000]);
  assert.equal(t.unpriced_count, 0);
  const only = W.portfolioTotals([lot('VEDL', 45000, 30000, { basis_check: true })]);
  assert.deepEqual([only.pnl_pct, only.basis_check_count, only.priced_cost], [null, 1, 0]);
  assert.equal(W.portfolioTotals([lot('SYN_A', 10000, 12000)]).basis_check_count, 0);
});
test('G355: a holdings row that was skipped is named and holds the BUY budget back', () => {
  const HEAD = 'type,id,name,quantity,avg_cost,buy_date\n', ok = 'STOCK,SYN_A,A,100,200,2026-01-02\n';
  const read = (csv) => { const r = W.parseHoldingsCsv(HEAD + csv, '2026-12-22'); return W.heldStockCost(r.rows, W.skippedHoldings(r)); };
  const bad = read(ok + 'STOCK,SYN_B,B,1O0,500,2026-01-02\n');
  assert.equal(bad.state, 'NOT_VALUED'); assert.equal(bad.value, null); assert.match(bad.text, /line 3 \(SYN_B\): quantity/); assert.ok(!/SYN_A/.test(bad.text));
  const plan = W.buyTicketsBudget([{ symbol: 'SYN_P', quantity: 10, buy_limit: 100 }], 100000, null, bad);
  assert.deepEqual([plan.ok, plan.reason, plan.rows[0].quantity], [false, 'HELD_NOT_VALUED', null]); assert.match(plan.text, /SYN_B/);
  assert.match(read('STOCK,SYN_B,B,10,,2026-01-02\n').text, /line 2 \(SYN_B\): avg_cost/, 'the only row was skipped: not "no holdings file"');
  assert.match(read(ok + 'STOK,SYN_C,C,10,5,2026-01-02\n').text, /line 3 \(SYN_C\): type/, 'a row that may be a stock');
  // a fund row never counts in the stock-model capital, so a skipped one changes nothing; no skipped row: as before
  assert.deepEqual(read(ok + 'MF,120716,F,0,5,2026-01-02\n'), W.heldStockCost(W.parseHoldingsCsv(HEAD + ok).rows));
  assert.equal(read(ok).value, 20000);
  // a file that could not be read at all: the stocks held are not known either
  for (const csv of ['', 'type,id\nSTOCK,SYN_A\n', HEAD.trim() + ',quantity\n' + ok]) {
    const r = W.parseHoldingsCsv(csv), h = W.heldStockCost(r.rows, W.skippedHoldings(r));
    assert.equal(h.state, 'NOT_VALUED', csv); assert.ok(h.text.includes(r.errors[0]), h.text);
  }
  assert.equal(W.heldStockCost([]).state, 'NOT_LOADED');
});
test('G355: rows of a broker export that were not read or not placed hold the budget back as well', () => {
  const r = W.importBrokerHoldings('Stock Name,ISIN,Quantity,Average buy price\nA,INE000SYNA01,10,100\nB,INE000SYNB01,x,100\nC Ltd,INE000SYNC01,5,100\n', { isinMap: { INE000SYNA01: 'SYN_A', INE000SYNB01: 'SYN_B' } });
  const h = W.heldStockCost(W.parseHoldingsCsv(r.csv).rows, W.skippedHoldings(r));
  assert.equal(h.state, 'NOT_VALUED'); assert.match(h.text, /line 3 \(SYN_B\): quantity/); assert.match(h.text, /line 4 \(C Ltd\): ISIN_NOT_IN_MAP/);
});
test('G356: a fund sold in a later financial year uses the tax-free amount of that year, not what is left of this one', () => {
  const tc = rn6Tc(), src = { source: 'SYNTHETIC', asof: '2026-12-01' }, rates = { ARBITRAGE: { value: 7, ...src, exit_load_pct: 0 } };
  const year = tc.values.ltcg_annual_exemption_inr.value;                                            // from costs_tax.json through the data file
  const arb = (days, left, more = {}, c = tc) => { const r = W.idleCashCompare(200000, days, rates, c, { today: '2026-12-22', slabRatePct: 30, surchargePct: 0, ltcgExemptionRemaining: left, ...more }); return [r.rows[2], r.flags]; };
  const d13 = W.needDays('2026-12-22', 13);
  for (const left of [0, 5000, 125000, null, undefined]) {                                          // used up, part left, all left, not entered: this year's figure does not matter
    const [row, flags] = arb(d13, left);
    assert.equal(row.term, 'LONG_TERM'); assert.equal(row.tax, 0, String(left)); assert.match(row.math, /FY 2027-28/);
    assert.ok(flags.includes('LTCG_EXEMPTION_OF_SALE_YEAR:FY 2027-28:' + year) && !flags.includes('LTCG_EXEMPTION_NOT_SET'), flags.join());
  }
  // a gain above it is taxed on the rest
  const big = W.idleCashCompare(5000000, d13, rates, tc, { today: '2026-12-22', slabRatePct: 30, surchargePct: 0, ltcgExemptionRemaining: 0 }).rows[2];
  near(big.tax, (big.gross_gain - year) * 0.125 * 1.04, 'tax above the exemption');
  // the yearly amount is not in the data (or its date has run out): none is assumed, and it is said
  const none = arb(d13, 125000, {}, rn6Tc({ drop: ['ltcg_annual_exemption_inr'] }));
  assert.ok(none[0].tax > 0); assert.ok(none[1].includes('LTCG_EXEMPTION_NOT_IN_DATA:FY 2027-28'));
  // a short-term sale (12 months or less) never uses it, whatever the year
  const [st, stFlags] = arb(120, 125000);
  assert.equal(st.term, 'SHORT_TERM'); assert.ok(st.tax > 0 && !stFlags.some((f) => /EXEMPTION/.test(f)));
  // the short form (no dated constants) follows the same rule
  const short = (tax) => W.postTaxYield('ARBITRAGE', 7, { cessPct: 4, ltcgRatePct: 12.5, longTermMonths: 12, ...tax }, { holdingMonths: 13, amount: 200000 }).postTaxPct;
  assert.equal(short({ ltcgExemptionYearly: year, ltcgExemptionRemaining: 0 }), 7); assert.equal(short({ ltcgExemptionRemaining: 125000 }), 6.09);
});

// ---------- Batch I (24 Dec 2026): G268 own yearly return, G269 rupee cost of a fund's fees, G270 decision journal (SYNTHETIC) ----------
for (const v of V.xirr) {
  test(`${v.id}: XIRR - ${v.note}`, () => {
    const r = W.xirr(v.flows);
    if (v.expect.reason) assert.deepEqual(r, { ok: false, reason: v.expect.reason });
    else { assert.ok(r.ok, r.reason); assert.ok(close(r.rate * 100, v.expect.rate_pct, 2e-6 * Math.max(1, Math.abs(v.expect.rate_pct))), `${r.rate * 100} vs ${v.expect.rate_pct}`); }
  });
}
test('G268: Newton does the ordinary case, the bisection the one Newton cannot do', () => {
  const by = Object.fromEntries(V.xirr.map((v) => [v.id, W.xirr(v.flows).method]));
  assert.equal(by.XI1, 'newton'); assert.equal(by.XI2, 'newton'); assert.equal(by.XI4, 'bisection');
});
const biTc = () => V.constants['2026-12-04'];
for (const v of V.own_money) {
  test(`${v.id}: own yearly return - ${v.note}`, () => {
    const r = W.ownMoneyReturn(v.items, v.tri ? { status: 'OK', ...V.own_money_tri } : { status: 'MISSING', reason: 'SYNTHETIC: no file' }, biTc(), v.today), e = v.expect;
    if (e.left_out) assert.deepEqual(r.left_out.map((x) => x.id), e.left_out);
    if (e.reason) { assert.equal(r.ok, false); assert.equal(r.reason, e.reason); assert.equal(r.rate_pct, null); assert.ok(r.text.length > 20); return; }
    assert.equal(r.ok, true, r.reason);
    for (const k of ['paid_inr', 'buy_costs_inr', 'value_inr']) near(r[k], e[k], k);
    assert.ok(close(r.rate_pct, e.rate_pct, 0.0002), `${r.rate_pct} vs ${e.rate_pct}`); assert.equal(r.lots, e.lots);
    if (e.dividends) { assert.equal(r.dividends, e.dividends); if (e.dividends === 'NOT_COUNTED') assert.match(r.dividends_text, /Dividends not counted/); else { near(r.dividends_inr, e.dividends_inr, 'dividends'); assert.equal(r.dividend_lots, e.dividend_lots); assert.match(r.dividends_text, /1 of 2 lots/); } }
    const x = e.index;
    if (x.reason) { assert.equal(r.index.ok, false); assert.equal(r.index.rate_pct, null); assert.equal(r.index.reason, x.reason); for (const id of x.outside || []) assert.ok(r.index.text.includes(id), r.index.text); if (!v.tri) assert.match(r.index.text, /SYNTHETIC: no file/); }
    else { assert.ok(close(r.index.rate_pct, x.rate_pct, 0.0002), `${r.index.rate_pct} vs ${x.rate_pct}`); near(r.index.value_inr, x.value_inr, 'index value'); assert.equal(r.index.end_date, x.end_date); }
  });
}
test('G268: a buy charge that is not in the data gives no number (never a guessed or a left-out charge)', () => {
  const tc = JSON.parse(JSON.stringify(biTc())); delete tc.values.stt_buy_rate;
  for (const c of [tc, null]) {
    const r = W.ownMoneyReturn(V.own_money[0].items, { status: 'OK', ...V.own_money_tri }, c, V.own_money[0].today);
    assert.deepEqual([r.ok, r.reason, r.rate_pct, r.index.rate_pct], [false, 'BUY_COSTS_NOT_AVAILABLE', null, null]);
  }
});
test('G268: a fund lot carries no buy charge, and the text says so', () => {
  const r = W.ownMoneyReturn(V.own_money[0].items, { status: 'OK', ...V.own_money_tri }, biTc(), V.own_money[0].today);
  assert.match(r.costs_text, /1 fund lot/);
});
test('G268: under a year the rate is marked as one that stretches a short time', () => {
  const it = (buy) => [{ id: 'SYN_A', type: 'STOCK', buy_date: buy, cost: 100000, value: 104000, value_date: '2026-12-21' }];
  const run = (buy) => W.ownMoneyReturn(it(buy), { status: 'OK', ...V.own_money_tri }, biTc(), '2026-12-22');
  assert.equal(run('2026-06-01').under_a_year, true); assert.equal(run('2025-01-02').under_a_year, false);
});
test('G268: the optional dividends column of holdings.csv', () => {
  const HEAD = 'type,id,name,quantity,avg_cost,buy_date,dividends\n', read = (cell) => W.parseHoldingsCsv(`${HEAD}STOCK,SYN_A,A,10,100,2025-01-02,${cell}\n`, '2026-12-22');
  assert.deepEqual(read('2025-08-01:900; 2026-08-03:1100.50').rows[0].dividends, [{ date: '2025-08-01', amount: 900 }, { date: '2026-08-03', amount: 1100.5 }]);
  assert.ok(!('dividends' in read('').rows[0]), 'blank = none written');
  for (const bad of ['900', '2025-08-01', '2025-08-01:-5', '2025-08-01:0', '2024-08-01:5', '2027-08-01:5', '2025-02-30:5', '01/08/2025:5', '2025-08-01:1e3']) assert.deepEqual(read(bad).errors, ['LINE_2_INVALID:dividends'], bad);
  assert.ok(W.OPTIONAL_HOLDINGS_COLUMNS.includes('dividends'));
  assert.ok(W.hasTags(read('2025-08-01:900').rows[0]));
  assert.equal(W.backupDoc(null, read('2025-08-01:900').rows, null).lot_tags[0].dividends[0].amount, 900);
});
for (const v of V.ter_gap) {
  test(`${v.id}: rupee cost of fees - ${v.note}`, () => {
    const r = W.terGapCost({ code: v.code, value: v.value }, V.ter_gap_funds, v.today, v.growth_pct);
    for (const k of Object.keys(v.expect)) {
      if (typeof v.expect[k] === 'number') near(r[k], v.expect[k], k); else assert.equal(r[k], v.expect[k], k);
    }
    assert.ok(r.text.length > 20);
    if (v.expect.ten_inr) assert.match(r.long_text, /your own assumption/i);
  });
}
test('G269: the growth rate is a plain number that Jay types; a blank is no rate', () => {
  assert.deepEqual(W.growthInput(''), { state: 'BLANK', value: null }); assert.deepEqual(W.growthInput('  '), { state: 'BLANK', value: null });
  assert.deepEqual(W.growthInput('11.5'), { state: 'OK', value: 11.5 }); assert.deepEqual(W.growthInput('0'), { state: 'OK', value: 0 }); assert.deepEqual(W.growthInput('-3'), { state: 'OK', value: -3 });
  for (const x of ['abc', '1e2', '31', '-21', '12%']) assert.equal(W.growthInput(x).state, 'INVALID', x);
  assert.equal(W.terGapCost({ code: '900001', value: 1 }, null, '2026-12-22', null).reason, 'TER_NOT_LOADED');
});
for (const v of V.journal_outcome) {
  test(`${v.id}: journal against the published closes - ${v.note}`, () => {
    const r = W.journalOutcome(v.entries, v.history, (s) => ({ symbol: s, asof: v.asof, flags: v.flags[s] || [], reasons: [] }));
    assert.deepEqual(r.rows.map((x) => [x.status, x.start_date, x.move_pct]), v.expect.rows);
    assert.deepEqual(Object.fromEntries(r.groups.map((g) => [`${g.action}|${g.decision}`, [g.count, g.priced, g.avg_move_pct]])), v.expect.groups);
  });
}
const jr = (o = {}) => ({ list_date: '2026-12-24', symbol: 'SYN_A', action: 'BUY', decision: 'taken', reason: 'rank 3, no red flag', list_close: 101.5, close_date: '2026-12-23', saved_ist: '2026-12-24T10:50+05:30', ...o });
test('G270: the journal file comes back exactly as it was saved', () => {
  const list = [jr(), jr({ symbol: 'M&M', action: 'WATCH', decision: 'skipped', reason: 'too "dear", wait', list_close: null, close_date: null }), jr({ list_date: '2026-12-22', action: 'SELL', decision: 'changed', reason: '' }), jr({ symbol: 'SYN_B', reason: '=1+1' })];
  const csv = W.journalCsv(list), back = W.parseJournalCsv(csv, '2026-12-24');
  assert.deepEqual(back.errors, []); assert.equal(back.entries.length, 4);
  assert.deepEqual(back.entries.map((x) => x.list_date), ['2026-12-22', '2026-12-24', '2026-12-24', '2026-12-24']);      // oldest first
  for (const x of list) assert.deepEqual(back.entries.find((y) => W.journalKey(y) === W.journalKey(x)), x);
  assert.equal(W.journalCsv(back.entries), csv);
  assert.ok(!/(^|,)=/m.test(csv), 'a spreadsheet would run a cell that starts with =');
});
test('G270: a row that cannot be read is named with its line; nothing is guessed', () => {
  const HEAD = 'list_date,symbol,action,decision,reason,list_close,close_date,saved_ist\n', read = (rows) => W.parseJournalCsv(HEAD + rows, '2026-12-24');
  assert.deepEqual(read('24-12-2026,SYN_A,BUY,taken,,,,\n').errors, ['LINE_2_INVALID:list_date']);
  assert.deepEqual(read('2026-12-30,SYN_A,BUY,taken,,,,\n').errors, ['LINE_2_INVALID:list_date']);                // more than one list ahead of today
  assert.deepEqual(read('2026-12-24,SYN A,HOLD,maybe,,x,,\n').errors, ['LINE_2_INVALID:symbol,action,decision,list_close']);
  assert.deepEqual(W.parseJournalCsv('a,b\n1,2\n').errors, ['MISSING_COLUMNS:list_date,symbol,action,decision']);
  assert.deepEqual(W.parseJournalCsv('').errors, ['EMPTY_FILE']);
  const twice = read('2026-12-24,SYN_A,BUY,taken,first,,,\n2026-12-24,SYN_A,BUY,skipped,second,,,\n');
  assert.equal(twice.entries.length, 1); assert.equal(twice.entries[0].reason, 'second'); assert.deepEqual(twice.errors, ['LINE_3_REPLACES_AN_EARLIER_LINE']);
});
test('G270: loading a file adds its rows; what is already in the tab stays', () => {
  const m = W.mergeJournal([jr({ decision: 'skipped' })], [jr(), jr({ list_date: '2026-12-23' })]);
  assert.deepEqual([m.added, m.kept, m.entries.length], [1, 1, 2]);
  assert.equal(m.entries.find((x) => x.list_date === '2026-12-24').decision, 'skipped');
});
test('G270: the reason is cut to its limit and to one line', () => {
  assert.equal(W.journalReason('  two\nlines\t here '), 'two lines here'); assert.equal(W.journalReason('x'.repeat(500)).length, W.JOURNAL_REASON_MAX);
});

// ---------- UI-1 (D189-D193, G363-G367): the plain words of the four simple screens (SYNTHETIC numbers) ----------
const LIMITS = { hold_rank: 40, buy_top_n: 20, stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10 };
// a rule code (D22b, BELOW_OWN_EMA200) or an engine word never stands in a plain sentence
const RULE_CODE = /\b[A-Z]{1,2}\d{1,3}[a-z]?\b|\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b|\b(?:SELL|TRIM|WATCH|HOLD|AVOID|BUY)\b|undefined|NaN|null/;
const alert = (code, severity, more) => ({ code, rule: 'X', severity, text: 't', ...more });
const say = (alerts, facts, type = 'STOCK', rules = LIMITS) => W.plainReason(W.holdingVerdict(alerts, { holdingType: type }), facts, rules);
for (const [name, alerts, facts, want] of [
  ['stop from the buying price', [alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 20.96 }, '21% below your buying price. Your limit is 18%.'],
  ['stop, dividends counted', [alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 25, entry_adjusted: true }, '25% below your buying price, dividends counted. Your limit is 18%.'],
  ['stop just past the limit keeps a decimal', [alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 18.3 }, '18.3% below your buying price. Your limit is 18%.'],
  ['stop a hair past the limit', [alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 18.02 }, 'Just over 18% below your buying price. Your limit is 18%.'],
  ['fall from the highest price', [alert('STOP_LOSS_TRAIL', 'SELL')], { below_high_pct: 48.1 }, '48% below its highest price. Your limit is 20%.'],
  ['fall from the highest price, history too short', [alert('STOP_LOSS_TRAIL', 'SELL')], { below_high_pct: 48.1, high_partial: true }, 'At least 48% below its highest price. Your limit is 20%.'],
  ['weight', [alert('TRIM', 'TRIM')], { weight_pct: 37.4 }, '37% of your money is in this one stock. Your limit is 10%.'],
  ['weight just past the limit', [alert('TRIM', 'TRIM')], { weight_pct: 10.2 }, '10.2% of your money is in this one stock. Your limit is 10%.'],
  ['confirmed red flag', [alert('RED_FLAG_CONFIRMED', 'SELL'), alert('STOP_LOSS_ENTRY', 'SELL')], { flags_confirmed: ['fraud_or_forensic'], below_entry_pct: 30 }, 'Bad news, confirmed: fraud or a forensic audit. Your rule is to sell.'],
  ['suspected red flag', [alert('RED_FLAG_SUSPECTED', 'WATCH')], { flags_suspected: ['pledge_increase', 'pledge_increase'] }, 'Possible bad news, not proven: the owners pledged more of their shares. Read it before you decide.'],
  ['rank exit at the weekly check', [alert('RANK_EXIT', 'SELL')], { rank: 57 }, 'Number 57 in the list at the weekly check. Your limit is number 40.'],
  ['rank exit without a rank', [alert('RANK_EXIT', 'SELL')], { rank: null }, 'It no longer has a place in the list at the weekly check. Your limit is number 40.'],
  ['weak rank on another day', [alert('RANK_EXIT_PENDING', 'WATCH')], { rank: 57 }, 'Number 57 in the list today; your limit is number 40. It counts only at the weekly check.'],
  ['rank exit waits for the lower tax', [alert('RANK_EXIT_DELAYED_FOR_LTCG', 'WATCH')], { rank: 45, days_to_long_term: 1 }, 'Number 45 in the list; your limit is number 40. The sale waits 1 day for the lower tax.'],
  ['algo exit on a marked row', [alert('ALGO_EXIT', 'SELL', { algo_position: true })], {}, 'The algo rule you bought it on now says exit.'],
  ['algo exit on an unmarked row', [alert('ALGO_EXIT_INFO', 'WATCH')], {}, 'An algo signal says exit, but you did not buy it on that signal.'],
  ['missing price', [alert('PRICE_MISSING', 'WATCH')], {}, 'No price for it in today\'s data.'],
  ['not in the list', [alert('NOT_IN_MODEL_DATA', 'INFO')], {}, 'It is not in the list of stocks this site follows.'],
  ['missing figures', [alert('NEEDS_DATA', 'INFO')], {}, 'Some of its figures are missing, so it has no place in the list.'],
  ['demerger check', [alert('DEMERGER_CHECK', 'WATCH'), alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 60 }, 'The company was split up, so its old and new prices cannot be compared.'],
  ['price jump', [alert('PRICE_JUMP_CHECK', 'WATCH')], {}, 'Its price jumped without a known reason: a split or bonus may be missing.'],
  ['cost basis', [alert('COST_BASIS_CHECK', 'WATCH')], {}, 'A split or bonus may be missing in your file, so your buying price may be wrong.'],
  ['bad news in the papers', [alert('NEWS_NEGATIVE', 'WATCH')], {}, 'Bad news in the papers. A reason to look, not to sell.'],
  ['no rule fired', [], { rank: 12 }, 'No sell rule has fired. Number 12 in the list.'],
]) test(`UI-1 plain sentence: ${name}`, () => { const s = say(alerts, facts); assert.equal(s, want); assert.doesNotMatch(s, RULE_CODE); });
test('UI-1: a mutual fund says that the stock rules do not apply', () => assert.equal(say([], {}, 'MF'), 'A fund: the stock rules do not apply to it.'));
test('UI-1: the limit comes from sell_rules; a missing limit or number is left out, never typed', () => {
  assert.equal(say([alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 21 }, 'STOCK', { stop_loss_from_entry_pct: 15 }), '21% below your buying price. Your limit is 15%.');
  assert.equal(say([alert('STOP_LOSS_ENTRY', 'SELL')], { below_entry_pct: 21 }, 'STOCK', {}), '21% below your buying price.');
  assert.equal(say([alert('STOP_LOSS_TRAIL', 'SELL')], {}), 'It fell too far below its highest price. Your limit is 20%.');
});
test('UI-1: every alert code of the verdict has its own sentence, without a rule code', () => {
  for (const c of W.PLAIN_ORDER) { const s = W.plainPart(c, {}, {}); assert.ok(s.length > 10 && s !== 'One of the checks needs a look.', c); assert.doesNotMatch(s, RULE_CODE, c); }
  assert.equal(W.plainPart('SOMETHING_NEW', {}, LIMITS), 'One of the checks needs a look.');
});
test('UI-1: the words of a verdict, a zone and a signal; Buy has one meaning (D193)', () => {
  assert.deepEqual(['SELL', 'TRIM', 'WATCH', 'BUY', 'HOLD'].map(W.verdictWord), ['Sell', 'Sell some', 'Wait', 'Buy', 'Keep']);
  assert.deepEqual(['BUY', 'HOLD', 'AVOID', 'INSUFFICIENT_DATA', 'x'].map(W.zoneWord), ['Buy zone', 'Hold zone', 'Outside the zones', 'Not enough data', 'No label']);
  assert.deepEqual(['BUY', 'EXIT', 'SELL'].map(W.signalWord), ['Entry signal', 'Exit signal', 'Exit signal']);
});
test('UI-1: what could not be checked is named; a Sell is never called unchecked', () => {
  const v = (a) => W.holdingVerdict(a, { holdingType: 'STOCK' });
  assert.equal(W.uncheckedState(v([alert('PRICE_MISSING', 'WATCH')]), {}), 'ALL');
  assert.equal(W.uncheckedState(v([alert('NOT_IN_MODEL_DATA', 'INFO')]), {}), 'ALL');
  assert.equal(W.uncheckedState(v([alert('RED_FLAG_CONFIRMED', 'SELL'), alert('PRICE_MISSING', 'WATCH')]), {}), null);
  assert.equal(W.uncheckedState(v([]), { trail_checked: false }), 'PART'); assert.equal(W.uncheckedState(v([]), { trail_checked: true }), null);
  assert.equal(W.uncheckedState(W.holdingVerdict([], { holdingType: 'MF' }), {}), null);
});
test('UI-1: lots of one stock are one row with the most serious verdict; no verdict is changed', () => {
  const g = W.groupHoldings([{ id: 'A', type: 'STOCK', verdict: 'HOLD' }, { id: 'M', type: 'MF', verdict: 'NOT_RATED' }, { id: 'B', type: 'STOCK', verdict: 'TRIM' }, { id: 'A', type: 'STOCK', verdict: 'SELL' }]);
  assert.deepEqual(g.map((x) => [x.id, x.verdict, x.rows.length, x.same]), [['A', 'SELL', 2, 1], ['B', 'TRIM', 1, 1], ['M', 'NOT_RATED', 1, 1]]);
  assert.deepEqual(g[0].rows.map((x) => x.verdict), ['HOLD', 'SELL']);
});
const DAY = { real: true, list: true, status: 'FINAL', buys: 0, codes: [], news: 'READ', loaded: true, stocks: 5, need: 0, unchecked: 0, unread: 0, asof: '2026-12-23' };
for (const [name, o, want] of [
  ['nothing to buy, four need him', { need: 4 }, 'Nothing to buy today. 4 of your stocks need you.'],
  ['one to buy, one needs him', { buys: 1, need: 1 }, '1 stock to buy. 1 of your stocks needs you.'],
  ['all quiet', {}, 'Nothing to buy today. None of your stocks needs you.'],
  ['quiet, but one stock could not be checked', { unchecked: 1 }, 'Nothing to buy today. None of the stocks I could check needs you.'],
  ['quiet, but a row of the file was not read', { unread: 2 }, 'Nothing to buy today. None of the stocks I could check needs you.'],
  ['no file', { loaded: false, stocks: 0 }, 'Nothing to buy today. Load your holdings file to see which of your stocks need you.'],
  ['only funds', { stocks: 0 }, 'Nothing to buy today. Your file holds no stocks, only funds.'],
  ['stale file', { buys: 3, codes: ['STALE_DATA'], need: 2 }, 'This list is old, so nothing to buy. On the prices of 23 Dec 2026, 2 of your stocks need you.'],
  ['paused', { codes: ['PAUSED'] }, 'Buying is paused, so nothing to buy. None of your stocks needs you.'],
  ['market light red', { codes: ['REGIME_RISK_OFF'] }, 'The market light is red, so nothing to buy. None of your stocks needs you.'],
  ['market light not known', { codes: ['REGIME_UNKNOWN'] }, 'The market light is not known, so nothing to buy. None of your stocks needs you.'],
  ['another reason of the engine', { codes: ['LEDGER_INVALID'] }, 'A check failed, so nothing to buy today. None of your stocks needs you.'],
  ['blocked by the list itself', { blocked: true }, 'A check failed, so nothing to buy today. None of your stocks needs you.'],
  ['no list', { list: false }, 'There is no Buy list today. None of your stocks needs you.'],
  ['early list', { status: 'PROVISIONAL', buys: 2 }, '2 stocks to buy so far: this is the early list, before the morning check. None of your stocks needs you.'],
  ['papers not read', { news: 'MISSING', buys: 2 }, '2 stocks to buy today, but the papers were not read. None of your stocks needs you.'],
  ['the morning run did not come', { run_missing: true }, 'Nothing to buy today, but the papers were not read. None of your stocks needs you.'],
  ['no real file at all', { real: false, loaded: false }, 'The real data did not load: this is a made-up sample. Load your holdings file to see which of your stocks need you.'],
]) test(`UI-1 first sentence: ${name}`, () => { const s = W.todaySentence({ ...DAY, ...o }).text; assert.equal(s, want); assert.doesNotMatch(s, RULE_CODE); });
test('UI-1: with a reason for no new buys the first sentence never offers a stock to buy', () => {
  for (const c of ['STALE_DATA', 'PAUSED', 'REGIME_RISK_OFF', 'REGIME_UNKNOWN', 'RED_FLAG_CHECK_INCOMPLETE']) assert.match(W.todaySentence({ ...DAY, buys: 5, codes: [c] }).text, /nothing to buy/);
});
test('UI-1: the market light and the model test line in plain words (AB5-3)', () => {
  assert.deepEqual(['RISK_ON', 'RISK_OFF', 'UNKNOWN'].map((s) => W.marketLight({ state: s }).colour), ['green', 'red', 'unknown']); assert.equal(W.marketLight(undefined).colour, 'unknown');
  const met = { status: 'MET', tests: [1, 2, 3].map((id) => ({ id, status: 'MET' })) }, h = (verdict) => ({ available: true, verdict, line: 'x' });
  assert.equal(W.modelTestLine(h('FAIL'), { status: 'NOT_MET' }).state, 'NOT_PASSED'); assert.match(W.modelTestLine(h('FAIL'), {}).text, /has not passed its test.*pretend money only/);
  assert.equal(W.modelTestLine(h('PASS'), { status: 'NOT_MET' }).state, 'PASSED_NOT_STARTED'); assert.match(W.modelTestLine(h('PASS'), {}).text, /Pretend money only/);
  assert.equal(W.modelTestLine(h('PASS'), met).state, 'PASSED');
  for (const x of [undefined, { available: false, verdict: null, line: '' }, h('MAYBE')]) assert.match(W.modelTestLine(x, {}).text, /Treat it as not passed/);
  assert.equal(W.practiceText(W.modelTestLine(h('PASS'), met)), ''); assert.match(W.practiceText(W.modelTestLine(h('FAIL'), {})), /^Practice only: the model has not passed its test yet\.$/);
});
test('UI-1: why a stock is not on the Buy list', () => {
  assert.equal(W.waitGroup({ blocked_by: ['BELOW_OWN_EMA200'] }), 'NOT_YET');
  // a day without new buys: only a stock stopped by a reason of its own is "not good enough"
  assert.equal(W.waitGroup({ blocked_by: ['PAUSED'] }, ['PAUSED']), 'NO_BUYS');
  assert.equal(W.waitGroup({ blocked_by: ['RED_FLAG_SUSPECTED', 'PAUSED'] }, ['PAUSED']), 'NOT_YET'); assert.equal(W.waitGroup({ blocked_by: [] }, ['PAUSED']), 'NOT_YET');
  assert.equal(W.waitReason({ blocked_by: ['BELOW_OWN_EMA200'] }), 'Its price is below its own 200-day average.');
  for (const b of [['PRICE_GAPS_IN_LOOKBACK'], [], undefined]) assert.equal(W.waitReason({ blocked_by: b }), 'A check of its data failed.');
});
test('UI-1: place in the ranking in words, papers, dates', () => {
  assert.deepEqual([0.9669, 1, 0, 1.2, null].map(W.betterThan), ['96% of the stocks', 'all other stocks', '0% of the stocks', null, null]);
  assert.deepEqual(W.strengthText(0.5, null), ['Quality: better than 50% of the stocks.', 'Price rise: not in the data.']);
  assert.equal(W.papersPlain([{ status: 'READ' }, { status: 'PARTIAL' }, { status: 'FAILED' }]), '1 of 3 papers read in full, 1 in part, 1 not read.');
  assert.equal(W.papersPlain(null), 'No news about the papers in today\'s data.'); assert.equal(W.plainDate('2026-12-05'), '5 Dec 2026'); assert.equal(W.plainDate(null), 'an unknown date');
});
test('UI-1 My money: the yearly return beside the Nifty 50, and the goal', () => {
  const r = (mine, idx) => ({ ok: true, rate_pct: mine, left_out: [], index: idx === null ? { ok: false } : { ok: true, rate_pct: idx } });
  assert.equal(W.earnLine(r(14.24, 11)), 'You earn 14.2% a year. The same money in Nifty 50 would earn 11.0%.');
  assert.equal(W.earnLine(r(-3, -1.5)), 'You lose 3.0% a year. The same money in Nifty 50 would lose 1.5%.');
  assert.match(W.earnLine(r(5, null)), /^You earn 5\.0% a year\. The Nifty 50 figure .* missing today\.$/);
  assert.match(W.earnLine({ ok: false, reason: 'TOO_SHORT' }), /cannot be worked out yet/); assert.match(W.earnLine(null), /cannot be worked out/);
  assert.match(W.earnLine({ ...r(40, 11), under_a_year: true, left_out: [{ id: 'A' }] }), /less than a year.* 1 lot is not counted\.$/);
  assert.equal(W.goalLine([{ ok: true, meets_compound: true }, { ok: true, meets_compound: false }, { ok: false }]), '1 of 3 holdings meet your 0.033% a day goal. 1 could not be checked.');
  assert.equal(W.goalLine([{ ok: false }]), 'Your 0.033% a day goal cannot be checked on any holding.');
});
test('UI-1 Check a stock: one answer by zone, and it never says Buy (D193)', () => {
  const a = (decision, rank, reasons) => { const x = W.stockAnswer({ decision, rank, reasons }); return (x.word + ' ' + x.text).trim(); };
  assert.equal(a('BUY', 3), 'Strong. Number 3 in the list.'); assert.equal(a('HOLD', 28), 'Fair. Number 28 in the list.'); assert.equal(a('AVOID', 287), 'Weak. Number 287 in the list.');
  assert.equal(a('HOLD', 17, ['X']), 'Fair. Number 17 in the list. One of its checks failed.'); assert.match(a('AVOID', null, ['LIQUIDITY_BOTTOM_10PCT']), /too little of it is traded/);
  const young = (sessions) => W.stockAnswer({ decision: 'INSUFFICIENT_DATA', rank: null, missing: ['price_history_sessions'], components: { price: { sessions, required: 253 } } }).text;
  assert.equal(young(173), 'It has too few trading days on NSE: 173 of the 253 it needs.'); assert.equal(young(null), 'Some of its figures are missing.');      // Batch 5
  assert.match(a('INSUFFICIENT_DATA', null), /^Cannot say\./); assert.equal(W.stockAnswer(null).zone, 'NOT_LISTED');
  for (const d of ['BUY', 'HOLD', 'AVOID', 'INSUFFICIENT_DATA']) assert.doesNotMatch(a(d, 1), /buy/i);
});
test('UI-1 Check a stock: the bad-news line never says all clear for a check that did not run', () => {
  const ok = { newspapers: 'READ', filings: 'OK', red_flag_check_complete: true, red_flag: null, news: 'NEUTRAL' };
  assert.deepEqual(W.badNewsLine([], ok), { level: 'CLEAR', text: 'No bad news found.' });
  assert.equal(W.badNewsLine([{ level: 'CONFIRMED', type: 'insolvency_or_nclt' }], ok).text, 'Bad news, confirmed: insolvency case.');
  assert.equal(W.badNewsLine([{ level: 'SUSPECTED', type: 'guidance_cut' }], ok).level, 'CHECK'); assert.equal(W.badNewsLine([], { ...ok, red_flag: 'SUSPECTED' }).level, 'CHECK');
  assert.match(W.badNewsLine([], { ...ok, news: 'NEGATIVE' }).text, /^The papers had bad news on it/);
  assert.equal(W.badNewsLine([], { ...ok, newspapers: 'MISSING', filings: 'MISSING' }).text, 'No bad news found. But the papers were not read and the company notices at NSE were not read.');
  assert.equal(W.badNewsLine([], undefined).level, 'PART');
  assert.deepEqual(W.badNewsLine([], { ...ok, lookback_unread: ['newspapers of 16 Dec 2026'] }), { level: 'PART', text: 'No bad news found. But stored news of an earlier day cannot be read.' });     // LA03-1
});
test('UI-1 Check a stock: find by symbol or name, exact symbol first', () => {
  const l = [{ symbol: 'SYNBA', name: 'Alpha Bank' }, { symbol: 'SYNB', name: 'Beta' }, { symbol: 'ZED', name: 'New Synb Works' }];
  assert.deepEqual(W.findStocks(l, 'synb').map((x) => x.symbol), ['SYNB', 'SYNBA', 'ZED']); assert.deepEqual(W.findStocks(l, 'bank').map((x) => x.symbol), ['SYNBA']);
  assert.deepEqual(W.findStocks(l, '  '), []); assert.deepEqual(W.findStocks(l, 'nothing'), []); assert.equal(W.findStocks(l, 's', 1).length, 1);
});

// ---------- UI-2 (D194, G368): Money for stocks, what is left, the most for one stock, and the shape of what is kept (SYNTHETIC numbers) ----------
for (const [text, value] of [['3,00,000', 300000], ['300000', 300000], ['Rs 3,00,000', 300000], ['Rs. 3,00,000', 300000], ['rs3,00,000', 300000], ['\u20b93,00,000', 300000], ['INR 300,000', 300000], [' 3,00,000/- ', 300000], ['1,00,000.50', 100000.5], ['', null], ['   ', null], [null, null]])
  test(`UI-2 amount ${JSON.stringify(text)} is read`, () => assert.deepEqual(W.parseMoney(text), { ok: true, value, text: '' }));
for (const [text, why] of [['0', /zero/], ['-5', /below zero/], ['Rs -3,00,000', /below zero/], ['abc', /cannot read/], ['3 lakh', /cannot read/], ['3 00 000', /cannot read/], ['1e6', /cannot read/], ['0x10', /cannot read/], ['3.00.000', /cannot read/], ['30,00', /cannot read/], ['Rs .500', /cannot read/], ['Infinity', /cannot read/], ['999', /too small/], ['1000000001', /too large/]])
  test(`UI-2 amount ${JSON.stringify(text)} is refused with a plain sentence`, () => { const r = W.parseMoney(text); assert.equal(r.ok, false); assert.equal(r.value, null); assert.match(r.text, why); assert.doesNotMatch(r.text, RULE_CODE); });
const heldLots = [{ type: 'STOCK', id: 'A', quantity: 10, avg_cost: 1000 }, { type: 'STOCK', id: 'B', quantity: 5, avg_cost: 2000 }, { type: 'MF', id: '1', quantity: 100, avg_cost: 50 }];
test('UI-2 money left = the box - what was paid for the stocks held; funds are not counted', () => {
  const m = W.moneyLeft(300000, W.heldStockCost(heldLots));
  assert.deepEqual([m.state, m.left, m.paid], ['OK', 280000, 20000]); assert.equal(m.text, 'Money left: Rs 2,80,000. You paid Rs 20,000 for the stocks you hold.');
  const o = W.moneyLeft(15000, W.heldStockCost(heldLots)); assert.deepEqual([o.state, o.left], ['OVER', 0]); assert.match(o.text, /^Money left: Rs 0\. You already paid Rs 20,000 for your stocks, Rs 5,000 more than this box says/);
  assert.deepEqual([W.moneyLeft(20000, W.heldStockCost(heldLots)).state, W.moneyLeft(20000, W.heldStockCost(heldLots)).left], ['OK', 0]);
  assert.equal(W.moneyLeft(300000, W.heldStockCost([heldLots[2]])).left, 300000);                          // only funds: nothing paid for stocks
});
test('UI-2 the paise are never lost: what is left and what was paid add up to the box', () => assert.equal(W.moneyLeft(300000, { state: 'OK', value: 139417.3 }).text, 'Money left: Rs 1,60,582. You paid Rs 1,39,418 for the stocks you hold.'));
test('UI-2 money left is never a guess: empty box, no file, a lot or a row that cannot be read', () => {
  for (const box of [null, undefined, 0, -1]) assert.deepEqual([W.moneyLeft(box, W.heldStockCost(heldLots)).state, W.moneyLeft(box, W.heldStockCost(heldLots)).left], ['EMPTY', null]);
  assert.deepEqual([W.moneyLeft(300000, W.heldStockCost([])).state, W.moneyLeft(300000, W.heldStockCost([])).left], ['NO_FILE', null]);
  const lot = W.moneyLeft(300000, W.heldStockCost([...heldLots, { type: 'STOCK', id: 'BADLOT', quantity: 5, avg_cost: null }]));
  assert.deepEqual([lot.state, lot.left], ['NOT_KNOWN', null]); assert.match(lot.text, /not known, because I cannot read what you paid for BADLOT/);
  assert.match(W.moneyLeft(300000, W.heldStockCost(heldLots, ['line 7 (ZZBAD): quantity'])).text, /for line 7 \(ZZBAD\)\. Correct this/);
});
test('UI-2 the most for one stock: the published 5%, never above what is left', () => {
  const rules = { position_weight_pct: 5 }, left = (x) => ({ state: 'OK', left: x });
  assert.equal(W.shareForOne(300000, left(200000), rules).text, 'Up to Rs 15,000 for one stock (5% of your Money for stocks). Rs 2,00,000 left in total.');
  assert.deepEqual([W.shareForOne(300000, left(9000), rules).amount, W.shareForOne(300000, left(15000), rules).amount, W.shareForOne(300000, left(15000.4), rules).amount], [9000, 15000, 15000]);
  assert.match(W.shareForOne(300000, left(9000), rules).text, /^Up to Rs 9,000 for one stock \(all that is left; 5% .* would be Rs 15,000\)\. Rs 9,000 left in total\.$/);
  assert.deepEqual([W.shareForOne(300000, left(0), rules).state, W.shareForOne(300000, left(0), rules).amount], ['NONE_LEFT', 0]);
  assert.equal(W.shareForOne(300000, left(200000), { position_weight_pct: 4 }).amount, 12000);             // the published weight wins
  assert.equal(W.STOCK_SHARE_PCT, 5); assert.equal(W.shareForOne(300000, left(200000), {}).amount, 15000);   // S9 / D21 when it is missing
  assert.deepEqual([W.shareForOne(null, left(1), rules).text, W.shareForOne(null, left(1), rules).amount], ['Add your Money for stocks', null]);
  assert.match(W.shareForOne(300000, { state: 'NO_FILE', left: null }, rules).text, /How much is left in total is not known: no holdings file is loaded\.$/);
  for (const m of [left(200000), left(9000), left(0)]) assert.doesNotMatch(W.shareForOne(300000, m, rules).text, /\bshares?\b/);      // rupees, never a number of shares (D198 (2))
});
test('UI-2 the box wins over the profile and says so; it is the capital of the BUY budget (D129 (4))', () => {
  const p = { amount: 200000, why: null };
  const both = W.stockCapital(300000, p); assert.deepEqual([both.amount, both.source], [300000, 'BOX']); assert.match(both.note, /Rs 2,00,000 for stocks\. This box wins: Rs 3,00,000/);
  assert.deepEqual([W.stockCapital(300000, { amount: null, why: 'x' }).amount, W.stockCapital(300000, { amount: null, why: 'x' }).note], [300000, '']);
  assert.deepEqual([W.stockCapital(null, p).amount, W.stockCapital(null, p).source], [200000, 'PROFILE']); assert.deepEqual([W.stockCapital(null, { amount: null, why: 'x' }).amount, W.stockCapital(null, { amount: null, why: 'x' }).why], [null, 'x']);
  const b = W.buyTicketsBudget([{ symbol: 'N', quantity: 5000, buy_limit: 100 }], W.stockCapital(300000, p).amount, null, W.heldStockCost(heldLots));
  assert.equal(b.budget, 280000);
  assert.equal(W.buyTicketsBudget([{ symbol: 'N', quantity: 5000, buy_limit: 100 }], 300000, { state: 'OK', value: 50000, asof: '2026-12-24' }, W.heldStockCost(heldLots)).budget, 50000);
});
test('UI-2 the two entries come back only in exactly their shape', () => {
  assert.deepEqual(W.readMoney(JSON.stringify(W.keepMoney(300000, '2026-12-28'))), { amount: 300000, typed: '2026-12-28' });
  assert.deepEqual(W.readMoney(JSON.stringify(W.keepMoney(null, null))), { amount: null, typed: null });
  const f = { text: 'type,id\n', name: 'h.csv', asof: null, stored: '2026-12-28', skipped: [], not_read: ['line 2 (X): quantity'] };
  assert.deepEqual(W.readFileEntry(JSON.stringify(W.keepFile(f))), f);
  for (const raw of [null, '', '{', 'null', '[]', '5', '"x"', '{"v":2,"amount":300000,"typed":"2026-12-28"}', '{"v":1}', '{"v":1,"amount":"300000","typed":"2026-12-28"}', '{"v":1,"amount":-5,"typed":"2026-12-28"}', '{"v":1,"amount":300000,"typed":"yesterday"}'])
    assert.equal(W.readMoney(raw), null, String(raw));
  for (const o of [{ ...f, v: 2 }, { ...f, v: 1, text: 5 }, { ...f, v: 1, stored: 'x' }, { ...f, v: 1, asof: '31-12-2026' }, { ...f, v: 1, not_read: 'x' }, { ...f, v: 1, skipped: undefined }]) assert.equal(W.readFileEntry(JSON.stringify(o)), null);
});

// ---------- BL-2 (D195-D197, G369-G371): Buy on a stock he owns, "not good enough", New, and the old list format (SYNTHETIC numbers) ----------
for (const v of V.room_in_stock) test(`BL-2 room in a stock he owns ${v.id}: ${v.note}`, () => {
  const i = v.input, r = W.roomInStock({ on_list: i.on_list, box: i.box, held: W.heldStockCost(i.holdings, i.skipped), cost: W.paidForStock(i.holdings, i.symbol), price: i.price, rules: i.rules });
  assert.deepEqual(r, v.expect); assert.doesNotMatch(r.text, RULE_CODE); assert.doesNotMatch(r.text, /buy more/i);
});
for (const v of V.own_stock_buy) test(`BL-2 verdict of a stock he owns ${v.id}: ${v.note}`, () => {
  const room = v.room === null ? null : { state: v.room }, first = v.lots.map((a) => W.holdingVerdict(a, { holdingType: v.holding_type }).verdict), buy = W.buyForLots(first, room, v.checked);
  const got = v.lots.map((a) => W.holdingVerdict(a, { holdingType: v.holding_type, buy }).verdict);
  assert.deepEqual(got, v.expect.verdicts);
  assert.equal(W.groupHoldings(got.map((verdict) => ({ id: 'A', type: v.holding_type, verdict })))[0].verdict, v.expect.stock);
});
test('BL-2: Buy stands between Wait and Keep, and nothing but ROOM gives it', () => {
  const g = W.groupHoldings(['HOLD', 'BUY', 'NOT_RATED', 'WATCH', 'TRIM', 'SELL'].map((verdict, i) => ({ id: 'S' + i, type: 'STOCK', verdict })));
  assert.deepEqual(g.map((x) => x.verdict), ['SELL', 'TRIM', 'WATCH', 'BUY', 'HOLD', 'NOT_RATED']);
  for (const buy of [undefined, null, {}, true, 'ROOM', { state: 'FULL' }, { state: 'room' }]) assert.equal(W.holdingVerdict([], { buy }).verdict, 'HOLD');
  assert.deepEqual(W.holdingVerdict([], { buy: { state: 'ROOM' } }), { verdict: 'BUY', rules: [], basis: [], codes: [] });
});
test('BL-2: an own sell rule that could not be checked is a "but" too: Keep, with the reason (D198 (10))', () => {
  const holdings = [{ type: 'STOCK', id: 'A', quantity: 10, avg_cost: 1000 }];
  const at = (box) => W.roomInStock({ on_list: true, box, held: W.heldStockCost(holdings), cost: W.paidForStock(holdings, 'A'), price: 500, rules: { position_weight_pct: 5 } });
  const r = W.buyForLots(['HOLD'], at(300000), [false]);
  assert.deepEqual([r.state, r.text], ['RULE_NOT_CHECKED', 'On today\'s Buy list, but how far it fell from its highest price is not known, so your own sell rule could not be checked.']);
  assert.equal(W.holdingVerdict([], { buy: r }).verdict, 'HOLD');
  assert.equal(W.buyForLots(['HOLD'], at(null), [false]).state, 'NO_BOX');          // what is missing first keeps its own words
  assert.equal(W.buyForLots(['HOLD'], at(300000), [true]).state, 'ROOM'); assert.equal(W.buyForLots(['HOLD'], at(300000)).state, 'ROOM');
});
test('BL-2: the reason of a Buy and of a Keep on a listed stock is the sentence about the room', () => {
  const run = (over, alerts = []) => {
    const holdings = [{ type: 'STOCK', id: 'A', quantity: 10, avg_cost: 1000 }];
    const room = W.roomInStock({ on_list: true, box: 300000, held: W.heldStockCost(holdings), cost: W.paidForStock(holdings, 'A'), price: 500, rules: { position_weight_pct: 5 }, ...over });
    const v = W.holdingVerdict(alerts, { buy: room }); return [v.verdict, W.plainReason(v, { rank: 3, room }, LIMITS)];
  };
  assert.deepEqual(run({}), ['BUY', 'It passes today\'s checks. Rs 5,000 more fits under your 5% (Rs 10,000 already paid).']);
  assert.deepEqual(run({ box: null }), ['HOLD', 'On today\'s Buy list. Add your Money for stocks to see if there is room.']);
  assert.deepEqual(run({ cost: 15000 }), ['HOLD', 'On today\'s Buy list, but you already hold your full 5% of it.']);
  assert.deepEqual(run({ on_list: false }), ['HOLD', 'No sell rule has fired. Number 3 in the list.']);
  assert.deepEqual(run({}, [alert('NEWS_NEGATIVE', 'WATCH')]), ['WATCH', 'Bad news in the papers. A reason to look, not to sell.']);
  assert.equal(W.verdictWord('BUY'), 'Buy');
});
const point = (code, number, more) => ({ code, check: 1, text: 't', number, source: 's', asof: '2026-12-23', ...more });
test('BL-2: every point that takes a Buy away has its own sentence with its number', () => {
  const row = { blocked_by: [], not_good_enough: [point('RESULTS_SOON', 3), point('STRETCHED', 14.2), point('HIGH_VOLATILITY', 5.25), point('NEGATIVE_NEWS', 1), point('SECTOR_AGAINST', -1.2), point('MOMENTUM_ONLY', 0)] };
  assert.deepEqual(W.notGoodReasons(row), ['Results or a board meeting in 3 trading days.', 'Its price has run far ahead: 14.2% above its 50-day average.', 'Its price swings more than most: about 5.3% a day.',
    'Bad news in the papers.', 'Its sector is falling.', 'It is in none of NSE\'s quality lists: only its price rise put it here.']);
  for (const s of W.notGoodReasons(row)) assert.doesNotMatch(s, RULE_CODE);
  assert.deepEqual(W.notGoodReasons({ not_good_enough: [point('RESULTS_SOON', 1), point('STRETCHED', null), point('HIGH_VOLATILITY', undefined), point('RESULTS_SOON', null)] }),
    ['Results or a board meeting in 1 trading day.', 'Its price has run far ahead of its 50-day average.', 'Its price swings more than most.', 'Results or a board meeting come soon.']);
  assert.deepEqual(W.notGoodReasons({ not_good_enough: [point('NEGATIVE_NEWS', 1, { source: 'newspapers, not trusted today' }), point('SOMETHING_NEW', 1), null] }),
    ['Bad news in the papers, but today\'s papers could not be trusted.', 'One of the checks speaks against it.']);
  for (const r of [null, undefined, {}, { not_good_enough: 'x' }]) assert.deepEqual(W.notGoodReasons(r), []);
});
test('Batch 7: the own quality score in plain words', () => {
  const c = { quality_score: 0.845689, quality_asof: '2026-03-31', quality_parts: { profit: [29.68, 88], weak: [25.92, 94], debt: [0.07, 71], years: 5, outside: 'none' } };
  assert.deepEqual(W.qualityFacts(c), [['Quality score', '85 of 100', 'last full year to 31 Mar 2026'], ['Profit for each Rs 100 of the owners\' money', 'Rs 29.7', 'mark 88 of 100'],
    ['In its weakest year', 'Rs 25.9', 'mark 94 of 100'], ['Debt for each Rs 100 of the owners\' money', 'Rs 7', 'mark 71 of 100']]);
  const bank = { ...c, quality_parts: { profit: [-3.24, 10], weak: [null, 2], years: 3, outside: 'not known' } };
  assert.deepEqual(W.qualityFacts(bank).slice(1).map((x) => x[1]), ['a loss of Rs 3.2', 'no equity left', 'not asked']);
  assert.equal(W.qualityFacts({ ...c, quality_parts: { ...c.quality_parts, debt: [null, 1] } })[3][1], 'no equity left');
  for (const x of [null, undefined, {}, { quality_score: 1, quality_members: ['a'] }, { quality_score: null, quality_parts: null }]) assert.deepEqual(W.qualityFacts(x), []);
  assert.match(W.notGoodReasons({ not_good_enough: [point('MOMENTUM_ONLY', 0, { source: 'mcapital.in, 2026-12-29' })] })[0], /^Its company figures are weaker than those of half the stocks/);
});
test('D261: the two prices between which a Buy may be placed', () => {
  const g = W.gttNumbers(1034, null, null, 18, null, null);
  assert.deepEqual(W.buyRange(g, 1034), { low: 982.3, high: 1059.85, down_pct: 5 });
  // last audit 1 (LA02-7, LA11-1): the live price of 09:20 lowers the limit of the order, never the range that stands all day
  const live = W.gttNumbers(1034, 1000, null, 18, null, null);
  assert.equal(live.buy_limit, 1005);
  assert.deepEqual(W.buyRange(live, 1034), { low: 982.3, high: 1059.85, down_pct: 5 });
  const band = { source: 'x', asof: '2026-12-31', for_month: '2027-01', bands: [{ up_to: null, tick: 0.5 }] };
  for (const [prev, now] of [[11193, 11061], [1980.2, 1963.4], [1034, 1060], [250.1, 240]])
    for (const g of [W.gttNumbers(prev, now, null, 18, null, null), W.gttNumbers(prev, now, null, 18, band, null)])
      assert.ok(W.buyRange(g, prev).high >= prev, 'the highest price of the range never lies below the last close');
  for (const [a, b] of [[null, 1034], [{ ok: false }, 1034], [g, null], [g, 0], [{ ok: true, buy_limit: 900, day_limit: 900 }, 1034], [{ ok: true, buy_limit: 1050 }, 1034]]) assert.equal(W.buyRange(a, b), null);
  const guard = JSON.parse(readFileSync(join(here, '..', '..', 'engine', 'config', 'live_guard.json'), 'utf8'));
  assert.equal(W.LIMIT_CFG.down_move_pct, guard.down_move_pct);
});
test('BL-2: "not good enough", "stopped by a rule" and "buying is stopped today" are three groups', () => {
  const off = { blocked_by: ['STRETCHED'], not_good_enough: [point('STRETCHED', 14.2)] };
  assert.equal(W.waitGroup(off), 'NOT_GOOD'); assert.equal(W.waitGroup({ ...off, blocked_by: ['STRETCHED', 'PAUSED'] }, ['PAUSED']), 'NOT_GOOD');
  assert.equal(W.waitGroup({ blocked_by: ['RED_FLAG_SUSPECTED'] }), 'NOT_YET'); assert.equal(W.waitGroup({ blocked_by: ['PAUSED'] }, ['PAUSED']), 'NO_BUYS');
});
test('BL-2: a check that could not be made is named in plain words', () => {
  assert.equal(W.notCheckedText([{ code: 'RESULTS_SOON', reason: 'x' }, { code: 'SECTOR_AGAINST', reason: 'y' }]), 'Not checked today: if results or a board meeting come soon, and if its sector is falling.');
  assert.equal(W.notCheckedText([{ code: 'STRETCHED', reason: 'x' }]), 'Not checked today: if its price has run far ahead.');
  for (const c of ['EXPERT_SELL', 'RESULTS_SOON', 'STRETCHED', 'HIGH_VOLATILITY', 'REGIME_NEAR', 'NEGATIVE_NEWS', 'SECTOR_AGAINST', 'SECTOR_CROWDED', 'MOMENTUM_ONLY']) {
    const s = W.notCheckedText([{ code: c }]); assert.doesNotMatch(s, RULE_CODE); assert.doesNotMatch(s, /one more check/, c); }
  assert.equal(W.notCheckedText([{ code: 'ALGO_EXIT' }]), 'Not checked today: if a trading rule says sell.');
  assert.equal(W.notCheckedText([{ code: 'NEW_ONE' }]), 'Not checked today: one more check.');
  for (const x of [null, undefined, [], 'x']) assert.equal(W.notCheckedText(x), '');
  // last audit 1 (LA02-5): a check made without every paper names the papers, apart from a check that was not made
  const part = { partly_checked: true, reason: 'checked only in part: Financial Express not read, Mint read only in part (3 of 20 pages); negative news in them cannot be ruled out' };
  assert.equal(W.notCheckedText([{ code: 'EXPERT_SELL', ...part }, { code: 'RESULTS_SOON', reason: 'x' }, { code: 'NEGATIVE_NEWS', ...part }]),
    'Not checked today: if results or a board meeting come soon. Checked only in part today (Financial Express not read, Mint read only in part (3 of 20 pages)): if an expert says sell, and if the papers have bad news on it.');
});
test('BL-2: the New marks and their note', () => {
  const t = (state, buy) => ({ buy: buy || [], previous_list: { state, note: 'No New marks: the list of the trading day before is missing (the last one is of 2026-12-02, needed is 2026-12-04).' } });
  assert.deepEqual([W.isNewRow({ is_new: true }), W.isNewRow({ is_new: false }), W.isNewRow({}), W.isNewRow(null), W.isNewRow({ is_new: 'yes' })], [true, false, false, false, false]);
  assert.equal(W.newMarkNote(t('OK')), ''); assert.equal(W.newMarkNote({ buy: [] }), ''); assert.equal(W.newMarkNote(null), '');
  assert.equal(W.newMarkNote(t('MISSING')), 'No New marks: the list of the trading day before is missing (the last one is of 2 Dec 2026, needed is 4 Dec 2026).');
});
test('BL-2: "To buy" holds the stocks he does not own and the owned ones that say Buy; Sell, Sell some, Wait and Keep leave it', () => {
  const buy = ['A', 'B', 'C', 'D', 'E', 'F'].map((symbol) => ({ symbol })), own = { B: 'BUY', C: 'SELL', D: 'TRIM', E: 'WATCH', F: 'HOLD' };
  const t = { buy, watch: [{ symbol: 'W' }], buy_status: 'OPEN' }, r = W.toBuyList(t, own);
  assert.deepEqual(r.buy.map((x) => x.symbol), ['A', 'B']); assert.equal(r.watch, t.watch); assert.equal(t.buy.length, 6);
  assert.deepEqual(W.toBuyList(t, {}).buy, buy); assert.deepEqual(W.toBuyList(t, null).buy, buy); assert.equal(W.toBuyList(null, own), null);
});
test('BL-2: a ticket for a stock he owns never goes above its room; the others are not touched', () => {
  const rows = [{ symbol: 'OWN', quantity: 40, buy_limit: 100, room_inr: 1250 }, { symbol: 'NEW', quantity: 40, buy_limit: 100 }], b = W.buyTicketsBudget(rows, 1000000, null, null);
  assert.deepEqual(b.rows.map((x) => [x.symbol, x.quantity, x.cut, x.reason]), [['OWN', 12, true, 'ROOM_IN_STOCK'], ['NEW', 40, false, null]]);
  assert.match(b.rows[0].text, /Cut from 40 to 12 shares: you own this stock and Rs 1,250 more fits/); assert.equal(b.room_cut, 1); assert.equal(b.cut, false); assert.equal(b.total_inr, 5200);
  assert.equal(W.buyTicketsBudget([{ ...rows[0], room_inr: 99 }], 1000000, null, null).rows[0].quantity, 0);
  assert.equal(W.buyTicketsBudget([{ ...rows[0], room_inr: 5000 }], 1000000, null, null).rows[0].cut, false);
  assert.deepEqual(W.buyTicketsBudget([rows[0]], 1000, null, null).rows.map((x) => [x.quantity, x.reason]), [[10, 'SUM_OVER_CAPITAL']]);   // the budget may cut further
});

// ---------- G376 (D22d, D194): "Sell some" counts the money left of the box "Money for stocks", as the paper portfolio does (engine/decision/rules.py) ----------
// the steps of app.js computePortfolio and ticketRows on one file: the money left, the totals, the alert and the quantity per stock
function cashBase(v, box = v.box) {
  const m = W.moneyLeft(box, W.heldStockCost(v.holdings, v.skipped));
  const rows = v.holdings.map((h) => ({ type: h.type, id: h.id, mf_kind: h.mf_kind, cost: h.quantity * h.avg_cost, value: h.price === null ? null : h.quantity * h.price }));
  const t = W.portfolioTotals(rows, W.cashForBase(m)), trim = {}, weights = {}, alerts = {}, lots = {};
  v.holdings.forEach((h, i) => {
    if (!t.group_first[i]) return;
    const g = t.group_rows[i], w = t.group_weight[i], q = g.reduce((a, j) => a + v.holdings[j].quantity, 0);
    weights[h.id] = w === null ? null : Math.round(w * 1e4) / 1e4;
    if (h.type !== 'STOCK' || t.group_unpriced[i]) return;
    alerts[h.id] = W.sellAlerts(h, null, h.price, { today: '2026-12-04', weightPct: Math.round(w * 100) / 100, weightExact: w, cashInBase: t.cash_counted, quantity: q, rules: v.rules, tax: {} }).filter((a) => a.rule === 'D22d');
    if (!alerts[h.id].length) return;
    lots[h.id] = W.trimLots(g.map((j) => ({ index: j, quantity: v.holdings[j].quantity, buy_date: v.holdings[j].buy_date })), w, v.rules.trim_to_weight_pct, null, t.cash_counted);
    trim[h.id] = lots[h.id].quantity;
    assert.equal(W.trimQuantity(q, w, v.rules.trim_to_weight_pct, t.cash_counted), trim[h.id], 'one lot and several lots give one quantity');
    assert.equal(alerts[h.id][0].code, trim[h.id] > 0 ? 'TRIM' : 'TRIM_BELOW_ONE_SHARE', 'the alert and the ticket use one quantity');
  });
  return { m, t, trim, weights, alerts, lots };
}
for (const v of V.cash_in_weight_base) {
  test(`${v.id}: money left in the weight base - ${v.note}`, () => {
    const r = cashBase(v), e = v.expect;
    assert.equal(r.m.state, e.state);
    assert.deepEqual([r.t.cash_counted, r.t.cash_in_base, r.t.weight_base, r.t.full_base], [e.cash_counted, e.cash_in_base, e.weight_base, e.full_base]);
    for (const k of Object.keys(e.weights)) assert.equal(r.weights[k], e.weights[k], k);
    assert.deepEqual(r.trim, e.trim);
  });
}
const cwOf = (id) => V.cash_in_weight_base.find((v) => v.id === id);
test('G376: without a usable money left every number is exactly that of a page without the box', () => {
  for (const [id, box] of [['CW3', null], ['CW4', 50000], ['CW5', 300000], ['CW12', null]]) {
    const v = cwOf(id), r = cashBase(v, box), rows = v.holdings.map((h) => ({ type: h.type, id: h.id, mf_kind: h.mf_kind, cost: h.quantity * h.avg_cost, value: h.quantity * h.price }));
    assert.equal(W.cashForBase(r.m), null, id);
    assert.equal(JSON.stringify(r.t), JSON.stringify(W.portfolioTotals(rows)), id);
    assert.deepEqual(r.t.weights, rows.map((x) => x.value / r.t.weight_base * 100), id);
  }
  for (const m of [null, undefined, {}, { state: 'NO_FILE', left: null }, { state: 'OVER', left: 0 }, { state: 'NOT_KNOWN', left: null }, { state: 'OK', left: null }]) assert.equal(W.cashForBase(m), null);
  for (const bad of [null, undefined, -1, NaN, '', 'x']) assert.deepEqual([W.portfolioTotals([], bad).cash_counted, W.portfolioTotals([], bad).cash_in_base, W.portfolioTotals([], bad).full_base], [false, 0, 0]);
});
test('G376: the money left changes only the weights; value, profit and the old weight base stay', () => {
  const v = cwOf('CW7'), a = cashBase(v).t, b = cashBase(v, null).t;
  for (const k of ['total', 'cost', 'weight_base', 'outside_base', 'priced_value', 'priced_cost', 'unpriced_count', 'unpriced_cost', 'basis_check_count', 'pnl', 'pnl_pct']) assert.equal(a[k], b[k], k);
});
test('G376: after the trim the stock is at 10% of the full base or just above, at most one share', () => {
  for (const w of [10.5, 12, 20, 50, 90, 100]) for (const q of [37, 1000, 9999]) {
    const n = W.trimQuantity(q, w, 10, true), at = (k) => (q - k) / q * w;
    assert.ok(at(n) >= 10 - 1e-9 && at(n + 1) < 10 + 1e-9, `${w}% of ${q}: ${n} -> ${at(n)}`);
  }
  assert.equal(W.trimQuantity(100, 12.5, 10, 1), 22);          // only an explicit true counts
});
test('G376: the only stock of the file says Wait without the money left, nothing at 5% with it, and Sell some above the limit', () => {
  const say = (id) => { const al = cashBase(cwOf(id)).alerts.SYN_A; return [W.holdingVerdict(al, { holdingType: 'STOCK' }).verdict, al.map((a) => a.text).join(' ')]; };
  assert.equal(say('CW12')[0], 'WATCH'); assert.match(say('CW12')[1], /only stock or equity fund in your file/);
  assert.deepEqual(say('CW10'), ['HOLD', '']);
  assert.deepEqual(say('CW11'), ['TRIM', 'Weight 17.39% is above 10%: trim back to 10%.']);
  assert.equal(say('CW13')[0], 'TRIM');
});
test('G376: the alert and the ticket never disagree at the edge of one share (the alert uses the exact weight, not the rounded one)', () => {
  const rules = { trim_above_weight_pct: 10, trim_to_weight_pct: 10 }, h = { type: 'STOCK', id: 'S', quantity: 200, avg_cost: 1 };
  for (const w of [10.0496, 10.0504]) {                        // 200 shares: one share is worth about 0.05 points; both weights print as 10.05%
    const n = W.trimQuantity(200, w, 10, true), al = W.sellAlerts(h, null, 1, { weightPct: 10.05, weightExact: w, cashInBase: true, quantity: 200, rules }).find((a) => a.rule === 'D22d');
    assert.equal(al.code, n > 0 ? 'TRIM' : 'TRIM_BELOW_ONE_SHARE', `${w}: ${n}`);
  }
});
test('G376: a SELL of the same stock on the same day counts towards the trim, with the money left counted too', () => {
  const lots = [{ index: 0, quantity: 60, buy_date: '2026-01-10' }, { index: 1, quantity: 40, buy_date: '2026-03-05' }], cw = 40000 / 325000 * 100;
  assert.deepEqual(W.trimLots(lots, cw, 10, null, true).lines, [{ index: 0, buy_date: '2026-01-10', quantity: 18 }]);
  assert.equal(W.trimLots(lots, cw, 10, [{ account: null, quantity: 10 }], true).quantity, 8);
  assert.equal(W.trimLots(lots, cw, 10).quantity, 20);         // the flag left out: as before
});
test('G376: the page names the money that is counted, in one plain sentence', () => {
  assert.equal(W.weightWords(12.34, cashBase(cwOf('CW2')).t), '12.3% of your money in shares and share funds, counting the Rs 2,25,000 you have left.');
  assert.equal(W.weightWords(20, cashBase(cwOf('CW3')).t), '20.0% of your money in shares and share funds.');
  assert.equal(W.weightWords(20, cashBase(cwOf('CW6')).t), '20.0% of your money in shares and share funds, counting the Rs 0 you have left.');
  assert.equal(W.weightWords(null, cashBase(cwOf('CW2')).t), '');
});

/* ---------- UI-3 (D221-D226; G391-G396): points 9 to 14 of 28 Dec 2026 ---------- */
test('UI-3 G394: a wrong spelling brings similar names, by a small spelling distance on name and symbol', () => {
  const l = [{ symbol: 'LUPIN', name: 'Lupin Ltd' }, { symbol: 'SYNB', name: 'Synthetic Bank' }, { symbol: 'TITAN', name: 'Titan Company' }, { symbol: 'INFY', name: 'Infosys' }, { symbol: 'ZED', name: 'Lumax Industries' }];
  assert.deepEqual(W.findStocks(l, 'Lupen'), []);                                   // the exact search is unchanged
  assert.deepEqual(W.similarStocks(l, 'Lupen').map((x) => x.symbol), ['LUPIN']);
  assert.deepEqual(W.similarStocks(l, 'titen compny').map((x) => x.symbol), ['TITAN']);   // every typed word may be wrong
  assert.deepEqual(W.similarStocks(l, 'infosis').map((x) => x.symbol), ['INFY']);         // the name counts, not only the symbol
  assert.deepEqual(W.similarStocks(l, 'INYF').map((x) => x.symbol), ['INFY']);            // two letters swapped = one mistake
  assert.deepEqual(W.similarStocks(l, 'xq'), []); assert.deepEqual(W.similarStocks(l, 'abc'), []);   // three letters or fewer: no guess
  assert.deepEqual(W.similarStocks(l, 'zzzzzz'), []); assert.deepEqual(W.similarStocks(l, '  '), []); assert.deepEqual(W.similarStocks(null, 'lupen'), []);
  assert.equal(W.similarStocks(l, 'lupen', 1).length, 1);
  const many = Array.from({ length: 30 }, (_, i) => ({ symbol: 'LUPI' + String.fromCharCode(65 + (i % 26)) + (i > 25 ? 'X' : ''), name: '' }));
  assert.equal(W.similarStocks(many, 'lupin').length, 8);                           // never a long list
  assert.equal(W.similarStocks([{ symbol: 'LUPIN', name: 'Lupin' }, { symbol: 'LUPINA', name: '' }], 'lupen')[0].symbol, 'LUPIN');   // the nearest first
});
test('UI-3 G393, G395: one small line with the date of the prices; several dates are all named, none is said so', () => {
  assert.equal(W.priceDateLine(['2026-12-24']), 'Prices of 24 Dec 2026.');
  assert.equal(W.priceDateLine(['2026-12-24', '2026-12-24', null, undefined, 'x']), 'Prices of 24 Dec 2026.');
  assert.equal(W.priceDateLine(['2026-12-28', '2026-12-24', '2026-12-26']), 'Prices of 24 Dec 2026 to 28 Dec 2026.');
  assert.equal(W.priceDateLine([]), 'Date of the prices: not in the data.'); assert.equal(W.priceDateLine(null), 'Date of the prices: not in the data.');
});
test('UI-3 G395: the symbol stands as text beside the name; a stock outside the list says so in place of a symbol', () => {
  assert.equal(W.symbolText('LUPIN', true), 'LUPIN'); assert.equal(W.symbolText('ZZNONE', false), 'not present in our list'); assert.equal(W.symbolText('', true), 'not present in our list');
});
test('UI-3 G392: the stale line is shown on Today only', () => {
  assert.equal(W.staleLineOn('today', true), true); assert.equal(W.staleLineOn('today', false), false);
  for (const p of ['portfolio', 'stock', 'more', 'rankings', 'planner', 'experts', 'performance', 'learn', 'algo', undefined]) assert.equal(W.staleLineOn(p, true), false, String(p));
});
test('UI-3 G392: Today shows every holding - those that need Jay first, then Buy, then the rest by size; none is left out or shown twice', () => {
  const g = (id, verdict, value, unchecked) => ({ id, type: 'STOCK', verdict, unchecked: unchecked || null, money: { value } });
  const groups = [g('A', 'HOLD', 100), g('B', 'SELL', 50), g('C', 'BUY', 10), g('D', 'TRIM', 70), g('E', 'WATCH', 900), g('F', 'HOLD', 300), g('G', 'HOLD', 5, 'ALL'), { id: 'FUND1', type: 'FUND', verdict: 'HOLD', unchecked: null, money: { value: 200 } }];
  const o = W.todayHoldings(groups);
  assert.deepEqual(o.need.map((x) => x.id), ['B', 'D']); assert.deepEqual(o.buy.map((x) => x.id), ['C']);
  assert.deepEqual(o.rest.map((x) => x.id), ['E', 'F', 'FUND1', 'A']); assert.deepEqual(o.unchecked.map((x) => x.id), ['G']);
  assert.equal(o.need.length + o.buy.length + o.rest.length + o.unchecked.length, groups.length);
  assert.deepEqual(W.todayHoldings([]), { need: [], buy: [], rest: [], unchecked: [] }); assert.deepEqual(W.todayHoldings(null), { need: [], buy: [], rest: [], unchecked: [] });
});
test('UI-3 G392: "What did the papers say?" covers exactly the stocks on Today - the holdings and the new stocks to buy, each once', () => {
  const groups = [{ id: 'A', type: 'STOCK', name: 'Alpha' }, { id: 'F1', type: 'FUND', name: 'A fund' }, { id: 'B', type: 'STOCK', name: 'Beta' }];
  const buy = [{ symbol: 'B', name: 'Beta Ltd' }, { symbol: 'N', name: 'New One' }, { symbol: 'M' }];
  assert.deepEqual(W.todayStocks(groups, buy), [{ id: 'A', name: 'Alpha' }, { id: 'B', name: 'Beta' }, { id: 'N', name: 'New One' }, { id: 'M', name: 'M' }]);
  assert.deepEqual(W.todayStocks([], null), []);
});

/* ---------- audit 1, step 4 (Parts 10 and 11; 30 Dec 2026) ---------- */
const S4 = { rules: { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, trim_above_weight_pct: 10, trim_to_weight_pct: 10, hold_rank: 40, ltcg_delay_rank_band: [41, 50], ltcg_delay_days: 30 },
  row: o => ({ symbol: 'X', asof: '2026-12-29', rank: 10, decision: 'BUY', reasons: [], flags: [], missing: [], corporate_actions: { checked_from: '2021-12-01', checked_to: '2026-12-29', events: [] }, ...o }),
  lot: o => ({ type: 'STOCK', id: 'X', quantity: 100, avg_cost: 100, buy_date: '2026-01-05', cost_basis: 'broker_adjusted', file_asof: '2026-12-29', ...o }),
  run: (h, r, close, ctx) => { const al = W.sellAlerts(h, r, close, { today: '2026-12-30', rules: S4.rules, tax: { longTermMonths: 12 }, redFlags: [], ...ctx }); return { al, codes: al.map(a => a.code), v: W.holdingVerdict(al) }; } };

test('P10-1: the plain reason says from which day a new holdings file helps', () => {
  assert.equal(W.plainPart('COST_BASIS_CHECK', { load_from: '2027-01-04' }, {}), 'A split or bonus may be missing in your file, so your buying price may be wrong. Load a file dated 4 Jan 2027 or later.');
  assert.equal(W.plainPart('COST_BASIS_CHECK', {}, {}), 'A split or bonus may be missing in your file, so your buying price may be wrong.');
});

test('P10-3: an amount in the profile that is no number stops the plan at its step and is named', () => {
  const rates = { FD: { value: 7, source: 's', asof: '2026-12-01' }, LIQUID: { value: 6, source: 's', asof: '2026-12-01' }, PPF: { value: 7.1, source: 's', asof: '2026-12-01' } };
  const tax = { slabRatePct: 30, cessPct: 4, stcgRatePct: 20, ltcgRatePct: 12.5, longTermMonths: 12, ppfAnnualCap: 150000, source: 'x', asof: 'y' };
  const p = { investable_cash: 1000000, monthly_expenses: 50000, emergency_months: 6, emergency_fund_existing: 100000, short_term_need: { amount: 200000, months: 9 }, ppf_planned_this_fy: 100000, ppf_contributed_this_fy: 50000,
    nps_planned_this_fy: 50000, equity_split: { index_pct: 70, flexi_pct: 30, satellite_pct: 0 } };
  const run = o => W.allocate({ ...p, ...o }, rates, tax, {}), ok = run({}), n = a => a.buckets.length, code = k => 'AMOUNT_NOT_READABLE:' + k;
  assert.deepEqual([ok.warnings, n(ok), ok.remaining], [[], 6, 0]);
  // step -> how many buckets stand before it
  for (const [k, o, before] of [['investable_cash', { investable_cash: '10,00,000' }, 0], ['monthly_expenses', { monthly_expenses: '50,000' }, 0], ['emergency_months', { emergency_months: 'six' }, 0],
    ['emergency_fund_existing', { emergency_fund_existing: '1,00,000' }, 0], ['short_term_need.amount', { short_term_need: { amount: '2,00,000', months: 9 } }, 1], ['short_term_need', { short_term_need: '2,00,000' }, 1],
    ['ppf_planned_this_fy', { ppf_planned_this_fy: '1,00,000' }, 2], ['ppf_contributed_this_fy', { ppf_contributed_this_fy: '50,000' }, 2], ['nps_planned_this_fy', { nps_planned_this_fy: 'Rs 50000' }, 3]]) {
    const a = run(o);
    assert.deepEqual([a.warnings, n(a)], [[code(k)], before], k);
    assert.equal(a.buckets.some(b => /^EQUITY/.test(b.bucket)), false, 'no equity from money whose need is not known: ' + k);
    if (k !== 'investable_cash') assert.equal(a.remaining + a.total_allocated, 1000000, k);
  }
  assert.deepEqual(run({ emergency_fund_existing: -5 }).warnings, [code('emergency_fund_existing')]);
  assert.deepEqual(run({ emergency_fund_existing: '100000' }).buckets, ok.buckets, 'a plain number written as text is that number');
  // not given = taken as 0, and said; not said when the step needs no money
  assert.deepEqual(run({ emergency_fund_existing: undefined, ppf_contributed_this_fy: null }).warnings, ['EMERGENCY_EXISTING_NOT_GIVEN', 'PPF_CONTRIBUTED_NOT_GIVEN']);
  assert.deepEqual(run({ ppf_contributed_this_fy: null, ppf_planned_this_fy: 0 }).warnings, []);
  assert.deepEqual(run({ short_term_need: undefined, nps_planned_this_fy: undefined, ppf_planned_this_fy: undefined }).warnings, []);
});

test('P10-4: a price older than the list is no price: no stop-loss, no trim, no rank exit, as in the engine', () => {
  const stale = S4.row({ asof: '2026-11-02', rank: null, decision: 'INSUFFICIENT_DATA', reasons: ['STALE_PRICES'], missing: ['price_history_current'] }), ctx = { dataAsof: '2026-12-29', weightPct: 30, quantity: 100, highest: { value: 130 } };
  const r = S4.run(S4.lot(), stale, 80, ctx);
  assert.equal(r.v.verdict, 'WATCH');
  assert.deepEqual(r.codes.filter(c => /STOP|TRIM|RANK/.test(c)), []);
  assert.match(r.al.find(a => a.code === 'PRICE_MISSING').text, /No close of 29 Dec 2026.*2 Nov 2026/);
  assert.equal(S4.run(S4.lot(), S4.row({}), 80, ctx).v.verdict, 'SELL', 'a price of the list day counts');
  assert.equal(S4.run(S4.lot(), stale, 80, { ...ctx, redFlags: [{ symbol: 'X', type: 'x', level: 'CONFIRMED' }] }).v.verdict, 'SELL', 'a confirmed red flag needs no price');
  // a share outside the list has its own limit of 10 days (its file is written at night), and a caller without the date keeps the old answer
  assert.equal(S4.run(S4.lot(), S4.row({ asof: '2026-12-28', outside_since: '2025-01-01', rank: null, decision: 'OUTSIDE_LIST' }), 80, ctx).v.verdict, 'SELL');
  assert.equal(S4.run(S4.lot(), stale, 80, {}).v.verdict, 'SELL');
});

test('P10-5: the tax delay counts from the day of the sale, not from the day the page is opened', () => {
  const at = (today, buy, sessionDate = '2027-01-04') => S4.run(S4.lot({ buy_date: buy }), S4.row({ asof: '2027-01-01', rank: 45, decision: 'AVOID' }), 100, { today, weeklyCheck: true, sessionDate });
  for (const day of ['2027-01-01', '2027-01-02', '2027-01-03', '2027-01-04']) assert.equal(at(day, '2026-02-02').v.verdict, 'WATCH', day);      // long-term from 3 Feb 2027 = 30 days after the sale
  assert.match(at('2027-01-01', '2026-02-02').al.find(a => a.code === 'RANK_EXIT_DELAYED_FOR_LTCG').text, /30 days after the sale day 4 Jan 2027/);
  assert.equal(at('2027-01-01', '2026-02-03').v.verdict, 'SELL', '31 days');
  assert.equal(at('2027-01-01', '2026-01-02').v.verdict, 'SELL', 'long-term on the day of the sale: nothing to wait for');
  assert.equal(at('2027-01-01', '2026-01-02', null).v.verdict, 'WATCH', 'no sale day in the file: counted from today');
  assert.equal(at('2027-01-06', '2026-02-04').v.verdict, 'WATCH', 'an old list: today is later than its sale day');
});

test('P11-2: a share outside the list is never called free of bad news', () => {
  const inp = { newspapers: 'READ', filings: 'OK', red_flag_check_complete: true }, named = [{ company_text: 'Elitecon International', type: 'sebi_or_regulator_order', would_be_level: 'CONFIRMED' }];
  assert.deepEqual(W.badNewsLine([], inp, { listed: true }), { level: 'CLEAR', text: 'No bad news found.' });
  assert.deepEqual(W.badNewsLine([], inp, { listed: false }), { level: 'PART', text: 'Not checked for bad news: this site checks only the stocks of its own list.' });
  assert.deepEqual(W.badNewsLine([], inp, { listed: false, named }), { level: 'CHECK', text: 'Possible bad news, not proven: order from SEBI or another regulator. Read it before you decide.' });
  const row = S4.row({ outside_since: '2025-01-01', rank: null, decision: 'OUTSIDE_LIST' }), r = S4.run(S4.lot(), row, 120, { namedFlags: named });
  assert.deepEqual([r.v.verdict, r.v.basis], ['WATCH', ['RED_FLAG_SUSPECTED']], 'also for would_be_level CONFIRMED: no forced sale (D212 (3))');
  assert.match(r.al.find(a => a.code === 'RED_FLAG_SUSPECTED').text, /Elitecon International/);
  assert.equal(S4.run(S4.lot(), row, 120, {}).v.verdict, 'HOLD');
  assert.equal(S4.run(S4.lot(), null, null, { namedFlags: named }).v.verdict, 'WATCH');
});

test('P11-3: the rows of a file that were not read, as symbol and name', () => {
  assert.deepEqual(W.unreadHoldings(['line 3 (Marico Ltd., NSE symbol MARICO): buy date', 'line 4 (M&M): quantity', 'line 9: quantity', 'Quiet Roads Ltd: not in this site\'s list', 'the whole file: NO_HEADER']),
    [{ symbol: 'MARICO', name: 'Marico Ltd.' }, { symbol: null, name: 'M&M' }, { symbol: null, name: 'Quiet Roads Ltd' }]);
  assert.deepEqual(W.unreadHoldings(undefined), []);
});

/* ---------- audit 1, step 7 (P12-2, D250; Jay, 30 Dec 2026): a rank sell of the weekly check stays, with its date, until the next one ---------- */
const S7 = { wr: { date: '2026-12-24', sale_day: '2026-12-28', ranks: { X: 60, GOOD: 12 }, no_rank: ['GATED'] },
  run: (h, r, ctx) => S4.run(S4.lot({ buy_date: '2025-06-02', ...h }), r && S4.row(r), 100, { weeklyCheck: false, weeklyRanks: S7.wr, dataAsof: '2026-12-29', ...ctx }) };

test('P12-2: the sell of the weekly check stays SELL with the date of the check, also when the rank is good again', () => {
  for (const rank of [60, 45, 12]) {
    const r = S7.run({}, { rank, decision: rank > 40 ? 'AVOID' : 'BUY' }), a = r.al.filter(x => /^RANK/.test(x.code));
    assert.deepEqual([r.v.verdict, a.length, a[0].code, a[0].rule, a[0].check_date, a[0].check_rank], ['SELL', 1, 'RANK_EXIT', 'D22a', '2026-12-24', 60], String(rank));
    assert.match(a[0].text, new RegExp(`^Rank 60 is worse than 40 at the weekly check of 24 Dec 2026\\. It stays a sell until the next weekly check.*today: rank ${rank}`));
  }
  assert.match(S7.run({ id: 'GATED' }, { symbol: 'GATED', rank: 3 }).al.find(a => a.code === 'RANK_EXIT').text, /^Rank none \(out of the ranking on that day\) is worse than 40 at the weekly check of 24 Dec 2026/);
  assert.equal(S7.run({}, null).v.verdict, 'SELL', 'also when the stock has left the list since');
  assert.equal(S7.run({}, { asof: '2026-12-20', rank: null, decision: 'INSUFFICIENT_DATA' }).v.verdict, 'SELL', 'the check was made with a price of its own day');
});

test('P12-2: no sale from a daily rank, from a lot bought later, or from a file without the check', () => {
  const pend = (h, r, ctx) => { const x = S7.run(h, r, ctx); return [x.v.verdict, x.codes.filter(c => /^RANK/.test(c)).join()]; }, weak = { rank: 60, decision: 'AVOID' };
  assert.deepEqual(pend({ id: 'GOOD' }, { ...weak, symbol: 'GOOD' }), ['WATCH', 'RANK_EXIT_PENDING'], 'good at the check, weak today');
  assert.deepEqual(pend({ id: 'NEW' }, { ...weak, symbol: 'NEW' }), ['WATCH', 'RANK_EXIT_PENDING'], 'not checked on that day');
  assert.deepEqual(pend({ buy_date: '2026-12-28' }, weak), ['WATCH', 'RANK_EXIT_PENDING'], 'bought after that close');
  assert.deepEqual(pend({ buy_date: '2026-12-28' }, { rank: 5 }), ['HOLD', '']);
  assert.deepEqual(pend({ buy_date: '2026-12-24' }, { rank: 5 }), ['SELL', 'RANK_EXIT'], 'bought on that day: held at the close');
  assert.deepEqual(pend({ buy_date: null }, { rank: 5 }), ['WATCH', 'RANK_EXIT_ASK_DATE'], 'no buy date, good today: he is asked (LA12-1)');
  for (const wr of [undefined, null, [], 'x', { ranks: { X: 60 } }, { ...S7.wr, sale_day: null }, { ...S7.wr, ranks: null }, { ...S7.wr, ranks: { X: '60x' } }]) assert.deepEqual(pend({}, weak, { weeklyRanks: wr }), ['WATCH', 'RANK_EXIT_PENDING'], JSON.stringify(wr));
  assert.deepEqual(pend({}, { rank: 12 }, { weeklyCheck: true }), ['HOLD', ''], 'the next weekly check decides anew');
});

test('P12-2: the tax delay is the one of the check, all week', () => {
  const wr = { ...S7.wr, ranks: { X: 45 } }, at = (buy, today) => { const r = S7.run({ buy_date: buy }, { rank: 45, decision: 'AVOID' }, { weeklyRanks: wr, today }); return [r.v.verdict, r.al.find(a => /^RANK/.test(a.code))]; };
  for (const today of ['2026-12-28', '2026-12-31']) {
    assert.equal(at('2026-01-26', today)[0], 'WATCH', '30 days after the sale day');
    assert.match(at('2026-01-26', today)[1].text, /^Rank 45 at the weekly check of 24 Dec 2026 \(worse than 40\).*the next weekly check decides/);
    assert.equal(at('2026-01-27', today)[0], 'SELL', '31 days, also when only 28 are left');
    assert.equal(at('2025-12-29', today)[1].code, 'RANK_EXIT_DELAYED_FOR_LTCG', 'long-term in between: no new sale before the next check');
  }
  const stop = S4.run(S4.lot({ buy_date: '2026-01-26' }), S4.row({ rank: 45, decision: 'AVOID' }), 80, { weeklyRanks: wr });
  assert.ok(stop.codes.includes('RANK_EXIT') && stop.codes.includes('STOP_LOSS_ENTRY'), 'never beside a stop-loss');
});

test('P12-2: the one sentence on Today names the check', () => {
  const f = { check_date: '2026-12-24', check_rank: 60, check_kept: true, rank: 60 }, r = { hold_rank: 40 };
  assert.equal(W.plainPart('RANK_EXIT', f, r), 'Number 60 in the list at the weekly check of 24 Dec 2026. Your limit is number 40.');
  assert.equal(W.plainPart('RANK_EXIT', { ...f, rank: 12 }, r), 'Number 60 in the list at the weekly check of 24 Dec 2026. Your limit is number 40. Today it is number 12; the sell stays until the next weekly check.');
  assert.equal(W.plainPart('RANK_EXIT', { ...f, check_rank: null }, r), 'It no longer has a place in the list at the weekly check of 24 Dec 2026. Your limit is number 40.');
  assert.equal(W.plainPart('RANK_EXIT', { ...f, check_kept: false }, r), 'Number 60 in the list at the weekly check of 24 Dec 2026. Your limit is number 40.');
  const late = { check_date: '2026-12-24', check_rank: 45, check_kept: true, rank: 50 };
  assert.equal(W.plainPart('RANK_EXIT_DELAYED_FOR_LTCG', { ...late, days_to_long_term: 3 }, r), 'Number 45 in the list at the weekly check of 24 Dec 2026; your limit is number 40. The sale waits 3 days for the lower tax.');
  assert.equal(W.plainPart('RANK_EXIT_DELAYED_FOR_LTCG', { ...late, days_to_long_term: null }, r), 'Number 45 in the list at the weekly check of 24 Dec 2026; your limit is number 40. The lower tax counts now; the next weekly check decides.');
});

/* ---------- audit 1, step 10 (Parts 06 to 11; 31 Dec 2026) ---------- */
test('P10-6: a trim worth less than the smallest order is no order, as in the engine', () => {
  const rules = { ...S4.rules, min_order_value_inr: 1000 }, ctx = { weightPct: 10.05, weightExact: 10.05, cashInBase: true, quantity: 500, rules }, h = S4.lot({ quantity: 500, avg_cost: 150 });
  const r = S4.run(h, S4.row({}), 201, ctx), a = r.al.find(x => x.rule === 'D22d');
  assert.deepEqual([r.v.verdict, a.code], ['WATCH', 'TRIM_BELOW_MIN_ORDER']);
  assert.match(a.text, /2 shares worth Rs 402, less than the minimum order of Rs 1000: no order/);
  assert.equal(S4.run(h, S4.row({}), 500, ctx).v.verdict, 'TRIM', '2 x 500 = exactly 1,000');
  assert.equal(S4.run(h, S4.row({}), 499.99, ctx).v.verdict, 'WATCH');
  assert.equal(S4.run(h, S4.row({}), 201, { ...ctx, rules: S4.rules }).v.verdict, 'TRIM', 'a list without the number: as before');
  assert.equal(S4.run(h, S4.row({}), 201, { ...ctx, weightPct: 10.001, weightExact: 10.001 }).al.find(x => x.rule === 'D22d').code, 'TRIM_BELOW_ONE_SHARE');
  assert.equal(S4.run(h, S4.row({ flags: ['DEMERGER_UNADJUSTED_REVIEW 2026-03-10'] }), 201, ctx).v.verdict, 'WATCH');
  assert.equal(W.plainPart('TRIM_BELOW_MIN_ORDER', {}, rules), 'A little more than your limit is in this one stock. The part to sell is too small for an order.');
  assert.deepEqual([W.trimTooSmall(2, 402, rules), W.trimTooSmall(3, 402, rules), W.trimTooSmall(0, 402, rules), W.trimTooSmall(2, null, rules), W.trimTooSmall(2, 402, null)], [true, false, false, false, false]);
});

const S10 = { tc: rn6Tc({}), harvest: (lots, price, realised = {}, carried = null) => {
  const L = W.taxLots(lots.map(([quantity, avg_cost, buy_date, account]) => ({ type: 'STOCK', id: 'X', quantity, avg_cost, buy_date, account: account || null })), { X: price }, '2026-12-30', S10.tc);
  return W.harvestPreview(L, S10.tc, '2026-12-30', { realised: { stcg: 0, ltcg: 0, stcl: 0, ltcl: 0, ...realised }, carried, surchargePct: 0, includeCosts: false }); } };

test('P10-7: only the oldest lots are offered when a newer one with a gain would cost tax', () => {
  const r = S10.harvest([[100, 1000, '2024-01-10'], [100, 400, '2026-08-10']], 500), l = r.losses[0];
  assert.deepEqual([l.quantity, l.realised, l.tax_saved, l.carry_forward_added, l.st_part], [100, -50000, 0, 50000, 0]);
  assert.match(l.text, /^Sell the oldest 100 of 200 X: books -50000 \(long-term loss\); tax this year down by about 0; 50000 carried forward .*\. The newer shares stay: selling them too would save less\.$/);
  assert.equal(r.all_losses.tax_saved, 0);
  // with booked short-term gains: a short-term loss saves 20.8%, the newer lot with a gain would give part of it back
  const s = S10.harvest([[100, 600, '2026-02-10'], [100, 480, '2026-08-10']], 500, { stcg: 50000 }).losses[0];
  assert.deepEqual([s.quantity, s.tax_saved], [100, 2080]);
  // all lots at a loss: all of them, as before
  const a = S10.harvest([[100, 600, '2026-02-10'], [50, 520, '2026-08-10']], 500, { stcg: 50000 }).losses[0];
  assert.deepEqual([a.quantity, a.tax_saved], [150, 2288]);
  assert.match(a.text, /^Sell all 150 X: books -11000 \(short-term loss\); tax this year down by about 2288\.$/);
});

test('P10-7: in 3,000 random demats the offered sale never saves less than selling everything', () => {
  let seed = 7; const rnd = n => { seed = (seed * 1103515245 + 12345) % 2147483648; return (seed >> 12) % n; }; let less = 0, n = 0;
  for (let k = 0; k < 3000; k++) {
    const lots = Array.from({ length: 1 + rnd(4) }, (_, i) => [10 * (1 + rnd(20)), 200 + rnd(800), `202${3 + Math.min(3, i)}-0${1 + rnd(9)}-1${rnd(10)}`]);
    const booked = { stcg: rnd(3) * 20000, ltcg: rnd(3) * 90000, stcl: rnd(2) * 5000, ltcl: 0 }, r = S10.harvest(lots, 500, booked);
    const base = W.gainsSetOff(booked, null, S10.tc, { surchargePct: 0 }), all = { ...booked };
    for (const [q, c, d] of lots) { const g = q * (500 - c), lt = W.taxTerm(d, '2026-12-30', 12).term === 'LONG_TERM'; if (g >= 0) all[lt ? 'ltcg' : 'stcg'] += g; else all[lt ? 'ltcl' : 'stcl'] -= g; }
    if (!r.losses.length) continue;
    n++;
    const saved = base.tax_raw - W.gainsSetOff(all, null, S10.tc, { surchargePct: 0 }).tax_raw;
    assert.ok(r.losses[0].tax_saved >= saved - 0.02, JSON.stringify([lots, booked]));
    if (r.losses[0].tax_saved > saved + 0.02) less++;
    assert.ok(r.losses[0].tax_saved > -0.02, JSON.stringify([lots, booked]));
  }
  assert.ok(n > 800 && less > 50, `${n} losses, ${less} of them better than selling all`);
});

test('P10-8: the fraction behind a factor of 4 decimals', () => {
  const q = (n, ...f) => W.position(S4.lot({ quantity: n, cost_basis: 'original' }), S4.row({ corporate_actions: { checked_from: '2021-12-01', checked_to: '2026-12-29', events: f.map((factor, i) => ({ ex_date: `2026-06-1${i}`, kind: 'BONUS', factor })) } })).quantity;
  assert.deepEqual([q(1667, 0.3333), q(6668, 0.6667), q(417, 0.1667), q(700, 0.1429), q(1100, 0.7273), q(10, 0.2, 0.25), q(1667, 0.5), q(100000, 0.3333)], [5001, 10002, 2502, 4900, 1512.5, 200, 3334, 300000]);
  assert.equal(q(7, 0.6667), 10.5, 'a half share stays: it is made whole over all lots of the demat');
  // every bonus and split a company can give up to 1 share for 20: exact for lots of 1 to 5,000 shares
  for (let a = 1; a <= 20; a++) for (let b = 1; b <= 20; b++) for (const n of [1, 33, 499, 1667, 5000]) assert.ok(Math.abs(q(n, Math.round(b / (a + b) * 1e4) / 1e4) - n * (a + b) / b) < 1e-6, `${a}:${b} x ${n}`);
});

test('P7-5: a tracking difference marked old decides nothing', () => {
  const nav = (scheme_code, pct, stale) => ({ scheme_code, tracks: 'NIFTY 50', nav: 10, nav_date: '2026-12-29', tracking_diff_1y: { status: 'OK', pct, to: '2026-12-24', stale } });
  const run = navs => W.mfReview([{ type: 'MF', id: '1', name: 'one' }], { navs, review: { core_indices: ['NIFTY 50'], funds: {}, index_lists: {} } }).rows[0];
  assert.equal(run([nav('1', -0.9, false), nav('2', -0.1, false)]).guidance.code, 'NO_NEW_MONEY');
  const old = run([nav('1', -0.9, true), nav('2', -0.1, true)]);
  assert.deepEqual([old.guidance.code, old.same_index, old.tracking.pct], ['CORE_HOLD', null, -0.9], 'shown, but no fund is judged by it');
  assert.equal(run([nav('1', -0.9, false), nav('2', -0.1, true)]).same_index.funds, 1, 'an old number of another fund does not count either');
});

test('P11-10: Enter opens a stock only on an exact match or a single hit', () => {
  const list = [{ symbol: 'ELECON', name: 'Elecon Engineering Co. Ltd.' }, { symbol: 'TATASTEEL', name: 'Tata Steel Ltd.' }, { symbol: 'TATAPOWER', name: 'Tata Power Co. Ltd.' }, { symbol: 'TCS', name: 'Tata Consultancy Services Ltd.' }];
  const e = q => W.enterStock(list, q);
  assert.deepEqual(['elecon', 'TCS', 'Tata Power Co. Ltd.', 'consultancy'].map(e), ['ELECON', 'TCS', 'TATAPOWER', 'TCS']);
  assert.deepEqual(['ELITECON', 'tata', 'Tatta Steel', '', '  '].map(e), [null, null, null, null, null], 'similar names, several hits, nothing typed');
  assert.deepEqual(['zzquiet', 'M&M'].map(e), ['ZZQUIET', 'M&M'], 'nobody in the list is near: its own page');
  assert.equal(e('no such firm'), null);
});

// ---------- Batch 6 (G400, P3-3): the second part of the list, data/latest_part2.json ----------
{
  const P = { asof: '2026-12-31', cash_factors_applied: true, unit: 'paise', dates: ['2025-01-01', '2026-05-04', '2026-12-31'], symbols: { SYN_A: { from: '2025-01-01', last: '2026-12-31', p: [0, 50005, 1, 10005, 1, 9999] } }, skipped: {} };
  const L = { data_asof: '2026-12-31', generated_at_ist: '2027-01-01T08:39:00+05:30' };
  const D = { schema: 'latest-part2-1.0', data_asof: L.data_asof, generated_at_ist: L.generated_at_ist, peak_staircase: P };
  test('G400: the second part goes with its own list only, and every other case says why', () => {
    assert.equal(W.part2Pair(L, D, null).peaks, P);
    const why = (l, d, e) => { const r = W.part2Pair(l, d, e); assert.equal(r.ok, false); assert.equal(r.peaks, null); assert.match(r.text, /^Highest prices not available/); return r.reason; };
    assert.equal(why(null, D, null), 'LATEST_NOT_LOADED');
    assert.equal(why(L, null, 'HTTP 404'), 'PART2_FILE_NOT_LOADED');
    assert.equal(why(L, Object.assign({}, D, { schema: 'x' }), null), 'PART2_FILE_INVALID');
    assert.equal(why(L, [], null), 'PART2_FILE_INVALID');
    assert.equal(why(L, Object.assign({}, D, { generated_at_ist: 'x' }), null), 'PART2_OTHER_RUN');
    assert.equal(why(L, Object.assign({}, D, { data_asof: 'x' }), null), 'PART2_OTHER_RUN');
    assert.equal(why(L, Object.assign({}, D, { synthetic: true }), null), 'PART2_OTHER_RUN');
    assert.equal(why(L, Object.assign({}, D, { peak_staircase: null }), null), 'PART2_NOT_BUILT');
    assert.equal(why(Object.assign({ peak_staircase: null }, L), D, null), 'PART2_NOT_BUILT');
    assert.equal(W.part2Pair(Object.assign({ peak_staircase: P }, L), null, 'not asked').peaks, P);        // the SAMPLE file carries its own
  });
  test('G400: prices in steps of paise come back exact', () => {
    const at = d => W.highestCloseSince(null, 'SYN_A', d, undefined, P).value;
    assert.deepEqual([at('2025-01-01'), at('2025-01-02'), at('2026-05-05'), at('2026-12-31')], [500.05, 400, 300.01, 300.01]);
  });
  test('G400: a broken list of points gives no highest close', () => {
    for (const p of [[], [0], [0, 100, 1], [0.5, 100], [0, 100.5], [-1, 100], [0, 0], [0, 100, 0, 5], [0, 100, 1, 0], [0, 100, 1, 100], [9, 100], [[0, 500]], '01']) {
      const b = Object.assign({}, P, { symbols: { SYN_A: { from: '2025-01-01', last: '2026-12-31', p } } });
      const r = W.highestCloseSince(null, 'SYN_A', '2026-12-30', undefined, b);
      assert.equal(r.value, null, JSON.stringify(p));
    }
    assert.equal(W.highestCloseSince(null, 'SYN_A', '2025-06-01', undefined, Object.assign({}, P, { unit: 'rupees' })).staircase_reason, 'PEAK_STAIRCASE_MALFORMED');
  });
  test('G400: a list from before Batch 6 (pairs of index and rupees) still counts', () => {
    const old = (p, since) => { const b = Object.assign({}, P, { symbols: { SYN_A: { from: '2025-01-01', last: '2026-12-31', p } } }); delete b.unit; return W.highestCloseSince(null, 'SYN_A', since, undefined, b); };
    assert.equal(old([[0, 500.05], [1, 400], [2, 300.01]], '2025-06-01').value, 400);
    for (const p of [[[0, 500], [1, 500]], [[1, 500], [0, 400]], [[0, 0]], [0, 50005, 1, 10005], [[0, 'x']]]) assert.equal(old(p, '2026-12-30').value, null, JSON.stringify(p));
  });
}

/* ---------- Last Audit 1, Part 12 (D267) ---------- */
test('LA12-1: a weekly rank sell without a buying date asks for the date when the rank is good today', () => {
  const ask = (h, r, ctx) => { const x = S7.run({ buy_date: null, ...h }, r, ctx), a = x.al.find(y => /^RANK/.test(y.code)) || {}; return [x.v.verdict, a.code, a.check_date, a.check_rank]; };
  assert.deepEqual(ask({}, { rank: 1 }), ['WATCH', 'RANK_EXIT_ASK_DATE', '2026-12-24', 60]);
  assert.deepEqual(ask({}, { rank: 40 }).slice(0, 2), ['WATCH', 'RANK_EXIT_ASK_DATE']);
  assert.deepEqual(ask({ id: 'GATED' }, { symbol: 'GATED', rank: 3 }), ['WATCH', 'RANK_EXIT_ASK_DATE', '2026-12-24', null]);
  // still weak today, or no rank today: it stays Sell (D250 (1))
  for (const r of [{ rank: 41, decision: 'AVOID' }, { rank: null, decision: 'AVOID' }, { asof: '2026-12-20', rank: 5 }, null]) assert.deepEqual(ask({}, r).slice(0, 2), ['SELL', 'RANK_EXIT'], JSON.stringify(r));
  assert.deepEqual(ask({ buy_date: '2025-06-02' }, { rank: 1 }).slice(0, 2), ['SELL', 'RANK_EXIT'], 'with the date: held at the check');
  assert.deepEqual(ask({ buy_date: '2026-12-28' }, { rank: 1 }), ['HOLD', undefined, undefined, undefined], 'with the date: bought later');
  const f = { check_date: '2026-12-24', check_rank: 82, check_kept: true, rank: 1 };
  assert.equal(W.plainPart('RANK_EXIT_ASK_DATE', f, LIMITS), 'Number 82 in the list at the weekly check of 24 Dec 2026, number 1 today. When did you buy it? Your file has no buying date: bought by that day = sell, bought later = keep.');
  assert.equal(W.plainPart('RANK_EXIT_ASK_DATE', { ...f, check_rank: null }, LIMITS), 'No place in the list at the weekly check of 24 Dec 2026, number 1 today. When did you buy it? Your file has no buying date: bought by that day = sell, bought later = keep.');
});

test('LA12-1: a stop-loss or a confirmed flag is a Sell without a buying date too', () => {
  const r = S4.run(S4.lot({ buy_date: null }), S4.row({ rank: 1 }), 80, { weeklyCheck: false, weeklyRanks: S7.wr, dataAsof: '2026-12-29' });
  assert.equal(r.v.verdict, 'SELL'); assert.ok(r.codes.includes('STOP_LOSS_ENTRY') && !r.codes.includes('RANK_EXIT'));
});

test('LA12-4: algo stop on an unmarked row: you did not buy it on that signal, and a data reason comes first', () => {
  const not = 'An algo signal says exit, but you did not buy it on that signal.';
  const algo = state => ({ status: 'OK', signals: [], open_signals: [{ symbol: 'X', strategy: 's', state, signal_at: '2026-06-01', since: '2026-12-01' }] });
  for (const state of ['STOPPED', 'TARGET_HIT', 'EXITED', 'EXPIRED']) {
    const own = strategy => W.plainReason(W.holdingVerdict(W.algoPositionAlerts({ id: 'X', algo_strategy: strategy, buy_date: '2026-06-02' }, algo(state), '2026-12-29')), {}, LIMITS);
    assert.equal(own(null), not, state); assert.match(own('s'), /^The (?:time of the )?algo rule you bought it on/, state); assert.equal(own('other'), not, 'another rule');
  }
  assert.equal(say([alert('ALGO_EXIT', 'WATCH', { algo_position: false })], {}), not);
  assert.match(say([alert('ALGO_STOPPED', 'WATCH', { algo_position: false }), alert('COST_BASIS_CHECK', 'WATCH')], { load_from: '2027-01-04' }), /^A split or bonus may be missing .* Load a file dated 4 Jan 2027/);
  assert.match(say([alert('ALGO_STOPPED', 'WATCH', { algo_position: false }), alert('NEWS_NEGATIVE', 'WATCH')], {}), /^Bad news in the papers/);
});

test('LA12-6: Sell some with an unknown highest close is checked only in part', () => {
  const v = a => W.holdingVerdict(a, { holdingType: 'STOCK' }), trim = [alert('TRIM', 'TRIM')];
  assert.equal(W.uncheckedState(v(trim), { trail_checked: false }), 'PART'); assert.equal(W.uncheckedState(v(trim), { trail_checked: true }), null);
  assert.equal(W.uncheckedState(v([...trim, alert('NEEDS_DATA', 'INFO')]), { trail_checked: true }), null, 'a rule did speak: never "could not check"');
  assert.equal(W.uncheckedState(v([alert('STOP_LOSS_ENTRY', 'SELL')]), { trail_checked: false }), null);
});

/* ---- Last Audit 1, Block 3: wrong Sell and wrong words on his own shares ---- */
const B3_RULES = { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, hold_rank: 40, trim_above_weight_pct: 10, trim_to_weight_pct: 10, min_order_value_inr: 1000 };
// dates and closes are real (NSE), the number of shares and the weight are made up
for (const [s, ex, again, asof, close, q, cost, buy, file, first] of [['MITTAL', '2026-12-15', '2026-12-28', '2026-12-31', 8.95, 20000, 0.85, '2026-11-02', '2026-12-24', '2027-01-03'],
  ['CCAVENUE', '2026-10-13', '2026-10-19', '2026-10-19', 130.05, 8000, 14.9, '2026-08-03', '2026-10-19', '2026-10-25']]) {
  test(`LA10-2: a merger of shares (10 old = 1 new) of ${s}: an old file is held back until the broker had days of trading to change it`, () => {
    const row = { symbol: s, asof, rank: null, decision: 'HOLD', reasons: [], flags: [], corporate_actions: { checked_from: '2021-12-07', checked_to: asof, events: [{ ex_date: ex, kind: 'SPLIT', factor: 10, traded_from: again }] } };
    const h = { type: 'STOCK', id: s, quantity: q, avg_cost: cost, buy_date: buy, file_asof: file }, c = W.costBasis(h, row);
    assert.deepEqual([c.status, c.usable, c.load_from, W.position(h, row).ok], ['FILE_BEFORE_SPLIT', false, first, false]);
    const v = W.holdingVerdict(W.sellAlerts(h, row, close, { today: asof, weightPct: 30, quantity: q, highest: { value: null }, rules: B3_RULES, redFlags: [], dataAsof: asof }), { holdingType: 'STOCK' });
    assert.equal(v.verdict, 'WATCH'); assert.ok(!v.codes.includes('TRIM'));
    assert.equal(W.costBasis({ ...h, file_asof: first, quantity: q / 10, avg_cost: cost * 10 }, row).status, 'AS_GIVEN');
    assert.equal(W.costBasis({ ...h, buy_date: again }, row).status, 'AS_GIVEN');                                    // bought in the new shares
  });
}
test('LA10-4: the trim alert and the order ticket use the same weight, before rounding', () => {
  const row = { symbol: 'X', asof: '2026-12-31', rank: 5, flags: [], reasons: [] }, h = { type: 'STOCK', id: 'X', quantity: 12000, avg_cost: 90, buy_date: '2026-01-01', file_asof: '2026-12-31' };
  const codes = (w) => W.sellAlerts(h, row, 100, { today: '2026-12-31', weightPct: Math.round(w * 100) / 100, weightExact: w, quantity: 12000, highest: { value: 100 }, rules: B3_RULES, dataAsof: '2026-12-31' }).map((x) => x.code);
  for (const w of [10.0051, 10.006, 10.0075, 10.02, 11, 30]) assert.equal(codes(w).includes('TRIM'), !W.trimTooSmall(W.trimQuantity(12000, w, 10, false), 100, B3_RULES) && W.trimQuantity(12000, w, 10, false) > 0, String(w));
  assert.deepEqual(codes(10.0051), ['TRIM_BELOW_MIN_ORDER']);
});
for (const [name, o, want] of [
  ['LA10-3: a stock checked in part is not "none of your stocks needs you"', { part: 1 }, 'Nothing to buy today. None of your stocks needs you, but 1 was checked only in part.'],
  ['LA10-3: one not checked, two in part', { unchecked: 1, part: 2 }, 'Nothing to buy today. None of the stocks I could check needs you, but 2 were checked only in part.'],
  ['LA10-3: old list', { codes: ['STALE_DATA'], part: 2 }, 'This list is old, so nothing to buy. On the prices of 23 Dec 2026, none of your stocks needs you, but 2 were checked only in part.'],
  ['LA11-3: the list did not load, not one stock was checked', { real: false, stocks: 3, unchecked: 3, codes: ['STALE_DATA'], asof: '2026-12-04' }, 'The real data did not load: this is a made-up sample. None of your 3 stocks could be checked.'],
  ['LA11-3: not one stock checked, one row not loaded', { stocks: 2, unchecked: 2, unread: 1, unread_stocks: 1 }, 'Nothing to buy today. None of your 3 stocks could be checked.'],
  ['LA11-3: his only stock', { stocks: 1, unchecked: 1 }, 'Nothing to buy today. Your stock could not be checked.'],
  ['LA11-3: a file of which not one row is loaded', { loaded: false, stocks: 0, unread: 3, unread_stocks: 3 }, 'Nothing to buy today. Your file was read, but not one of its rows is loaded: see below.'],
  ['LA11-3: a fund is loaded, the stocks are not', { stocks: 0, unread: 3, unread_stocks: 3 }, 'Nothing to buy today. None of your 3 stocks could be checked.'],
  ['LA11-3: only funds, one of them not loaded', { stocks: 0, unread: 1, unread_stocks: 0 }, 'Nothing to buy today. Your file holds no stocks, only funds.'],
  ['LA11-3: a stock to sell counts as checked', { stocks: 3, need: 1, unchecked: 2 }, 'Nothing to buy today. 1 of your stocks needs you.'],
  ['LA11-11: after the close', { buys: 14, closed: true }, 'The market has closed, so do not buy from this list any more. A new one comes before the next market day. None of your stocks needs you.'],
  ['LA11-11: a stronger reason stands first', { buys: 14, closed: true, codes: ['PAUSED'] }, 'Buying is paused, so nothing to buy. None of your stocks needs you.'],
]) test(`first sentence, ${name}`, () => { const s = W.todaySentence({ ...DAY, ...o }).text; assert.equal(s, want); assert.doesNotMatch(s, RULE_CODE); });
test('LA11-11: the list of a session is over at 15:30 of its own day; the evening list is for the next session', () => {
  const l = { actions_valid_from: { session_date: '2027-01-01' } };
  assert.deepEqual(['2027-01-01T08:45', '2027-01-01T15:29', '2027-01-01T15:30', '2027-01-01T23:59:10+05:30', '2027-01-02T10:00', '2026-12-31T19:30', '2027-01-01', null].map((t) => W.marketClosed(l, t)), [false, false, true, true, false, false, false, false]);
  for (const x of [null, {}, { actions_valid_from: null }]) assert.equal(W.marketClosed(x, '2027-01-01T18:00'), false);
});
const ASKED = ['SpiceJet Ltd: not in this site\'s own list, so its NSE symbol is needed', 'Old Words Ltd: not in this site\'s list of 500, so its NSE symbol is needed'];
test('LA11-4: a share that needs its symbol is no unread row', () => {
  assert.deepEqual([...ASKED, 'TCS Ltd: the list of NSE symbols did not load', 'line 6 (ZZBAD): quantity', 'the whole file: TWO_COLUMNS', 'My Fund: no growth fund with exactly this name in AMFI\'s list'].map(W.unreadKind), ['SYMBOL', 'SYMBOL', 'LIST', 'ROW', 'ROW', 'FUND']);
  assert.match(W.unreadHelp(ASKED, true), /^Type the NSE symbol under your files on My money\.$/); assert.match(W.unreadHelp(ASKED, false), /^Choose the same file again on My money/);
  assert.match(W.unreadHelp(['line 6 (ZZBAD): quantity']), /Correct this in your file/); assert.equal(W.unreadHelp(['My Fund: no growth fund with exactly this name in AMFI\'s list']), '');
  const held = W.heldStockCost([{ type: 'STOCK', id: 'A', quantity: 1, avg_cost: 1 }], ASKED.slice(0, 1)), m = W.moneyLeft(500000, held, true);
  assert.equal(m.text, 'Money left: not known, because SpiceJet Ltd still needs its NSE symbol. Type the NSE symbol under your files on My money.');
  assert.equal(W.moneyLeft(500000, held).text, 'Money left: not known, because SpiceJet Ltd still needs its NSE symbol. Choose the same file again on My money: the box for the NSE symbol stands under it.');
  assert.doesNotMatch(held.text, /Correct this/); assert.equal(m.state, 'NOT_KNOWN'); assert.equal(W.cashForBase(m), null);
  assert.equal(W.moneyLeft(500000, W.heldStockCost([], ['TCS Ltd: the list of NSE symbols did not load'])).text, 'Money left: not known, because TCS Ltd is not loaded yet. Reload the page and choose your file again.');
  assert.match(W.moneyLeft(500000, W.heldStockCost([], [...ASKED, 'line 6 (ZZBAD): quantity'])).text, /SpiceJet Ltd, Old Words Ltd still need their NSE symbols, and I cannot read what you paid for line 6 \(ZZBAD\)\./);
});
