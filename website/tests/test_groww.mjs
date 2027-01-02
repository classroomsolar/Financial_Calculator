// D212 (G080, G381, G382): Groww's own files read in the browser, and the prices of what latest.json does not hold. SYNTHETIC data only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { deflateRawSync } from 'node:zlib';
const require = createRequire(import.meta.url);
const W = require('../assets/wealth_core.js');
const G = require('../assets/groww.js');

const rowsOf = (csv) => W.csvRows(csv).rows;
const ISIN = { INZSMPL00011: 'SMPL_ALPHA' };
const HEAD = 'Stock name,ISIN,Quantity,Buy date,Buy price,Buy value,Closing date,Closing price,Closing value,Unrealised P&L,Remark';
const STOCKS = [HEAD, 'SAMPLE ALPHA LIMITED,INZSMPL00011,10,29-04-2024,1040,10400,26-12-2026,339.85,3398.5,-7001.5,', 'SAMPLE ALPHA LIMITED,INZSMPL00011,20,05-06-2025,100.5,2010,26-12-2026,339.85,6797,4787,',
  'QUIET ROADS EXPRESS LIMITED,INZSMPL00029,5,12-11-2025,200,1000,26-12-2026,150.25,751.25,-248.75,'].join('\n');
const FUNDS = ['HOLDING SUMMARY,,,,,,,,,', ',,,,,,,,,', 'Total Investments,Current Portfolio Value,Profit/Loss,Profit/Loss %,XIRR,,,,,', '3000,3100,100,3.3%,3%,,,,,', 'HOLDINGS AS ON 2026-12-27,,,,,,,,,',
  'Scheme Name,AMC,Category,Sub-category,Source,Units,Invested Value,Current Value,Returns,XIRR', ',,,,,,,,,', 'Synthetic Tax Saver Fund Direct Growth,Synthetic Mutual Fund,Equity,ELSS,Groww,10,1000,1100,100,5%',
  'Synthetic Gold ETF FoF Direct Growth,Synthetic Mutual Fund,Commodities,Gold,Groww,100,2000,2010,10,1%', 'Synthetic Cash Direct Plan Growth,Synthetic Mutual Fund,Debt,Liquid,Groww,1,1000,1010,10,1%'].join('\n');
const NAVS = { schema: 'fund-navs-1', funds: [['900001', 'SYNTHETIC TAX SAVER FUND', 'D', 'equity', 110, '2026-12-24'], ['900002', 'Synthetic Tax Saver Fund', 'R', 'equity', 105, '2026-12-24'], ['900003', 'Synthetic Gold ETF Fund of Fund', 'D', 'commodity', 20.1, '2026-12-24'],
  ['900004', 'Synthetic Gold ETF', 'D', 'commodity', 20.1, '2026-12-24'], ['900005', 'Synthetic Cash Fund', 'D', 'liquid', 1010, '2026-12-24']] };
const CLOSES = { schema: 'nse-closes-1', asof: '2026-12-24', since: '2026-12-21', dates: ['2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24'],
  stocks: { QREXP: { f: 0, p: [0, 180, 2, 170, 3, 150.25] }, QXX: { f: 0, p: [3, 150.25] }, NEWCO: { f: 2, p: [2, 60, 3, 50] }, SPLITCO: { f: 0, p: [1, 100, 3, 90], e: [['2026-12-23', 0.5]] }, JUMPCO: { f: 3, p: [3, 40], e: [['2026-12-24', null]] },
    OLDCO: { f: 0, p: [0, 10] } } };
const opts = (o) => ({ isinMap: ISIN, closes: CLOSES, funds: NAVS, today: '2026-12-28', ...o });

test('the stocks report: every purchase with its day, the date of the file, and one question for the unknown share', () => {
  const r = G.readGroww(rowsOf(STOCKS), opts());
  assert.equal(r.kind, 'STOCK');
  assert.deepEqual(r.rows.map((x) => [x.id, x.quantity, x.avg_cost, x.buy_date]), [['SMPL_ALPHA', 10, 1040, '2024-04-29'], ['SMPL_ALPHA', 20, 100.5, '2025-06-05']]);
  assert.equal(r.asof, '2026-12-26');
  assert.equal(r.ask.length, 1);
  assert.deepEqual([r.ask[0].reason, r.ask[0].suggest, r.ask[0].isin], ['OUTSIDE_LIST', ['QREXP'], 'INZSMPL00029']);      // QXX has the same price, but not the name
  const s = G.readGroww(rowsOf(STOCKS), opts({ symbols: { INZSMPL00029: 'QREXP' } }));
  assert.equal(s.ask.length, 0); assert.equal(s.rows[2].id, 'QREXP');
  // audit #4 D7: known again by its ISIN; the name alone is only a suggestion
  assert.equal(G.readGroww(rowsOf(STOCKS), opts({ known: { isins: { INZSMPL00029: 'QREXP' }, names: {} } })).rows.length, 3);
});

test('shares already sold are never holdings', () => {
  const sold = 'Stock name,ISIN,Quantity,Buy date,Buy price,Buy value,Sell date,Sell price,Sell value,Realised P&L,Remark\nSAMPLE ALPHA LIMITED,INZSMPL00011,99,01-01-2024,10,990,02-02-2024,11,1089,99,';
  const both = G.readGroww(rowsOf('Realised trades\n' + sold + '\nUnrealised trades\n' + STOCKS), opts());
  assert.deepEqual([both.rows.length, both.sold], [2, 1]);
  const only = G.readGroww(rowsOf(sold), opts());
  assert.deepEqual([only.kind, only.rows.length, only.sold], [null, 0, 1]);
});

test('the fund report: code by name, plan and price; the kind from the file; cost = invested / units', () => {
  const r = G.readGroww(rowsOf(FUNDS), opts());
  assert.equal(r.kind, 'MF'); assert.equal(r.asof, '2026-12-27'); assert.equal(r.ask.length, 0);
  assert.deepEqual(r.rows.map((x) => [x.id, x.quantity, x.avg_cost, x.mf_kind]), [['900001', 10, 100, 'equity'], ['900003', 100, 20, 'commodity'], ['900005', 1, 1000, 'liquid']]);
});

test('a fund that is not certain is asked, never guessed', () => {
  const f = (n, p, d) => { const x = G.findFund(n, d === undefined ? NAVS : d, p); return x.fund ? x.fund.code : x.reason; };
  assert.equal(f('Synthetic Tax Saver Fund Regular Growth', 105), '900002');
  assert.equal(f('Synthetic Tax Saver Fund Direct Growth', 90), 'FUND_PRICE_DIFFERS');
  assert.equal(f('Synthetic Tax Fund Direct Growth', 110), 'FUND_NOT_FOUND');
  assert.equal(f('Synthetic Tax Saver Fund Direct IDCW', 110), 'FUND_NOT_GROWTH');
  assert.equal(f('Synthetic Tax Saver Fund Direct Growth', 110, null), 'FUNDS_NOT_LOADED');
  assert.equal(f('Synthetic Tax Saver Direct Growth', 107, { ...NAVS, funds: NAVS.funds.concat([['900008', 'Synthetic Tax Saver Fund', 'D', 'equity', 108, '2026-12-24']]) }), 'FUND_NOT_CERTAIN');
  assert.equal(G.fundKey('XYZ Gold ETF FoF Direct Growth'), G.fundKey('XYZ Gold ETF Fund of Fund'));
  assert.notEqual(G.fundKey('XYZ Gold ETF FoF'), G.fundKey('XYZ Gold ETF'));
});

test('days: the file itself says if the day or the month stands first', () => {
  assert.equal(G.dayOrder(['05-06-2025', '29-04-2024']), 'DMY');
  assert.equal(G.dayOrder(['5/6/2025', '4/29/2024']), 'MDY');
  assert.equal(G.dayOrder(['29/04/2024', '4/29/2024']), null);
  assert.equal(G.dayOrder(['05-06-2025']), 'DMY');
  assert.equal(G.dayOrder(['5/6/2025']), null);
  const us = STOCKS.replace(/(\d\d)-(\d\d)-(\d{4})/g, (m, d, mo, y) => +mo + '/' + +d + '/' + y);      // Excel with American settings saved the file
  assert.deepEqual(G.readGroww(rowsOf(us), opts()).rows.map((x) => x.buy_date), ['2024-04-29', '2025-06-05']);
  const unsure = G.readGroww(rowsOf(HEAD + '\nSAMPLE ALPHA LIMITED,INZSMPL00011,10,5/6/2025,1040,10400,7/8/2026,339.85,3398.5,-7001.5,'), opts());
  assert.deepEqual([unsure.rows.length, unsure.bad[0].columns], [0, ['buy date']]);
});

test('a damaged row is named, not used', () => {
  const r = G.readGroww(rowsOf([HEAD, 'SAMPLE ALPHA LIMITED,INZSMPL00011,ten,29-04-2024,1040,,26-12-2026,1,,,', 'SAMPLE ALPHA LIMITED,INZSMPL00011,5,31-02-2025,1040,,26-12-2026,1,,,', 'Total,,,,,,,,,,'].join('\n')), opts());
  assert.deepEqual(r.bad.map((b) => [b.line, b.columns]), [[2, ['quantity']], [3, ['buy date']]]);
  assert.equal(r.skipped, 1);
  assert.equal(G.readGroww(rowsOf('a,b\n1,2'), opts()), null);
  assert.equal(G.readGroww(rowsOf('Stock Name,ISIN,Scheme Code,Quantity,Average buy price\nA,INZSMPL00011,,5,10'), opts()), null);      // another broker's table
  assert.equal(G.readGroww(rowsOf('Stock Name,ISIN,Quantity,Average buy price\nSAMPLE ALPHA LIMITED,INZSMPL00011,5,10'), opts()).rows.length, 1);      // the plain holdings statement
});

test('a new stocks report replaces the stocks, keeps the funds and his own notes', () => {
  const st = G.readGroww(rowsOf(STOCKS), opts({ symbols: { INZSMPL00029: 'QREXP' } })), mf = G.readGroww(rowsOf(FUNDS), opts());
  const one = G.mergeHoldings('', [st, mf]).text, p = W.parseHoldingsCsv(one, '2026-12-28');
  assert.deepEqual([p.rows.length, p.errors], [6, []]);
  assert.deepEqual(p.rows.filter((r) => r.type === 'MF').map((r) => r.mf_kind), ['equity', 'commodity', 'liquid']);
  const noted = 'type,id,name,quantity,avg_cost,buy_date,account,algo_strategy,mf_kind\nSTOCK,SMPL_ALPHA,A,10,1040,2024-04-29,Demat-2,donchian_55,\nSTOCK,SOLD_ONE,B,1,1,2024-01-01,,,\nMF,900009,My fund,1,1,,,,debt\n';
  const two = W.parseHoldingsCsv(G.mergeHoldings(noted, [st]).text, '2026-12-28').rows;
  assert.deepEqual(two.map((r) => r.id), ['SMPL_ALPHA', 'SMPL_ALPHA', 'QREXP', '900009']);
  assert.deepEqual([two[0].account, two[0].algo_strategy, two[1].account, two[3].mf_kind], ['Demat-2', 'donchian_55', null, 'debt']);
  assert.deepEqual([G.knownShares(one).names['QUIET ROADS EXPRESS LIMITED'], G.knownShares(one).isins], ['QREXP', { INZSMPL00011: 'SMPL_ALPHA', INZSMPL00029: 'QREXP' }]);
});

test('a share outside the list: the stop-loss from the buying price and from the highest close', () => {
  const rules = { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, hold_rank: 40, trim_above_weight_pct: 10, trim_to_weight_pct: 10 };
  const look = (sym, buy, cost, asof = '2026-12-26') => {
    const row = G.outsideRow(CLOSES, sym, '2026-12-28'), h = { type: 'STOCK', id: sym, quantity: 10, avg_cost: cost, buy_date: buy, file_asof: asof }, close = row.components.price.close;
    const high = G.outsideHigh(CLOSES, sym, buy), a = W.sellAlerts(h, row, close, { today: '2026-12-28', rules, highest: high, redFlags: [] });
    return { a: a.map((x) => x.code), v: W.holdingVerdict(a, { holdingType: 'STOCK' }).verdict, high, ok: W.position(h, row).ok };
  };
  assert.deepEqual(look('QREXP', '2025-11-12', 200).a, ['STOP_LOSS_ENTRY', 'OUTSIDE_LIST']);
  assert.equal(look('QREXP', '2025-11-12', 200).v, 'SELL');
  assert.deepEqual([look('QREXP', '2025-11-12', 160).v, look('QREXP', '2025-11-12', 160).high.partial, look('QREXP', '2025-11-12', 160).high.value], ['HOLD', true, 180]);
  assert.deepEqual([look('QREXP', '2026-12-22', 160).high.value, look('QREXP', '2026-12-22', 160).high.partial], [170, false]);
  assert.deepEqual(look('QREXP', '2025-11-12', 160, '2026-12-20').a, ['FILE_BEFORE_PRICES', 'OUTSIDE_LIST']);                       // a file older than the first watched day: no stop-loss
  assert.deepEqual([look('QREXP', '2025-11-12', 300, null).v, look('QREXP', '2025-11-12', 300, null).ok], ['WATCH', false]);
  assert.equal(look('SPLITCO', '2025-01-01', 200, '2026-12-22').v, 'WATCH');                                                      // a split after the file: never a false Sell
  assert.equal(look('SPLITCO', '2025-01-01', 95, '2026-12-24').v, 'WATCH');                                                       // audit 1 (P10-1): one day after it: the broker may still show the old shares
  assert.equal(look('SPLITCO', '2025-01-01', 95, '2026-12-29').v, 'HOLD');
  assert.equal(look('JUMPCO', '2025-01-01', 100, '2026-12-22').v, 'WATCH');
  assert.equal(look('NEWCO', '2026-12-23', 55, '2026-12-22').ok, true);                                                           // bought after the first watched day
});

test('prices that are old, damaged or not there are no prices', () => {
  assert.equal(G.outsideRow(CLOSES, 'OLDCO', '2026-12-28').asof, '2026-12-21');
  assert.equal(G.outsideRow(CLOSES, 'OLDCO', '2027-01-05'), null);
  for (const s of ['NOBODY', 'toString', '__proto__']) assert.equal(G.outsideRow(CLOSES, s, '2026-12-28'), null);
  assert.equal(G.outsideRow(null, 'QREXP', '2026-12-28'), null);
  assert.equal(G.outsideRow({ ...CLOSES, stocks: { A: { f: 0, p: [0, 10, 1, 12] } } }, 'A', '2026-12-28'), null);
  assert.equal(G.fundNav(NAVS, '900001', '2026-12-28').nav, 110);
  assert.equal(G.fundNav(NAVS, '900001', '2027-02-01'), null);
  assert.equal(G.fundNav(NAVS, '1', '2026-12-28'), null);
});

test('a gold fund is outside the weight base and gets no equity tax', () => {
  const h = { type: 'MF', id: '900003', quantity: 1, avg_cost: 1, buy_date: '2024-01-01', mf_kind: 'commodity' };
  assert.equal(W.isSlabFund(h), true); assert.equal(W.inWeightBase(h), false);
  assert.match(W.afterCostCheck(h, 2, '2026-12-28', {}).reason, /^COMMODITY_FUND/);
});

/* ---------- xlsx: files built here, byte by byte ---------- */
function crc32(b) { let c = ~0; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1)); } return ~c >>> 0; }
function zip(files, { store = false, flag = 0 } = {}) {
  const parts = [], dir = []; let at = 0;
  for (const [name, text] of Object.entries(files)) {
    const n = Buffer.from(name), raw = Buffer.from(text), d = store ? raw : deflateRawSync(raw), h = Buffer.alloc(30), c = Buffer.alloc(46);
    h.writeUInt32LE(0x04034b50, 0); h.writeUInt16LE(flag, 6); h.writeUInt16LE(store ? 0 : 8, 8); h.writeUInt32LE(crc32(raw), 14); h.writeUInt32LE(d.length, 18); h.writeUInt32LE(raw.length, 22); h.writeUInt16LE(n.length, 26);
    c.writeUInt32LE(0x02014b50, 0); c.writeUInt16LE(flag, 8); c.writeUInt16LE(store ? 0 : 8, 10); c.writeUInt32LE(crc32(raw), 16); c.writeUInt32LE(d.length, 20); c.writeUInt32LE(raw.length, 24); c.writeUInt16LE(n.length, 28); c.writeUInt32LE(at, 42);
    parts.push(h, n, d); dir.push(c, n); at += 30 + n.length + d.length;
  }
  const cd = Buffer.concat(dir), e = Buffer.alloc(22);
  e.writeUInt32LE(0x06054b50, 0); e.writeUInt16LE(Object.keys(files).length, 8); e.writeUInt16LE(Object.keys(files).length, 10); e.writeUInt32LE(cd.length, 12); e.writeUInt32LE(at, 16);
  const all = Buffer.concat([...parts, cd, e]);
  return all.buffer.slice(all.byteOffset, all.byteOffset + all.length);
}
const book = (sheet, extra = {}) => ({
  'xl/workbook.xml': '<?xml version="1.0"?><workbook xmlns:r="r"><sheets><sheet name="A &amp; B" sheetId="1" r:id="rId7"/></sheets></workbook>',
  'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId7" Target="worksheets/sheet1.xml"/></Relationships>',
  'xl/sharedStrings.xml': '<sst><si><t>Stock name</t></si><si><r><t>P&amp;</t></r><r><t xml:space="preserve">L </t></r></si></sst>',
  'xl/styles.xml': '<styleSheet><numFmts><numFmt numFmtId="164" formatCode="dd\\-mm\\-yyyy"/><numFmt numFmtId="165" formatCode="&quot;day&quot;0.00"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>',
  'xl/worksheets/sheet1.xml': '<worksheet><sheetData>' + sheet + '</sheetData></worksheet>', ...extra });

test('xlsx: texts, numbers, days, empty cells, packed or not', async () => {
  const sheet = '<row r="2"><c r="A2" t="s"><v>0</v></c><c r="C2" t="s"><v>1</v></c><c r="D2" t="inlineStr"><is><t>in &lt;cell&gt;</t></is></c></row><row r="3"/>'
    + '<row r="5"><c r="A5"><v>339.85000000000002</v></c><c r="B5" s="1"><v>45411</v></c><c r="C5" s="2"><v>45411</v></c><c r="D5" s="3"><v>45411</v></c><c r="E5" t="str"><f>A5</f><v>x</v></c><c r="F5" t="e"><v>#N/A</v></c><c r="AA5"><v>1E-3</v></c></row>';
  for (const store of [false, true]) {
    const [s] = await G.readXlsx(zip(book(sheet), { store }));
    assert.equal(s.name, 'A & B');
    assert.deepEqual(s.rows.map((r) => r.line), [2, 5]);
    assert.deepEqual(s.rows[0].cells, ['Stock name', '', 'P&L', 'in <cell>']);
    assert.deepEqual(s.rows[1].cells.slice(0, 6), ['339.85', '2024-04-29', '2024-04-29', '45411', 'x', '']);
    assert.equal(s.rows[1].cells[26], '0.001');
  }
});

test('xlsx: what cannot be read is refused with its reason', async () => {
  const why = (b) => G.readXlsx(b).then(() => 'read', (e) => e.message);
  assert.equal(await why(new TextEncoder().encode('Stock name,ISIN\n').buffer), 'NOT_XLSX');
  assert.equal(await why(zip({ 'a.txt': 'x' })), 'NOT_XLSX');
  assert.equal(await why(zip(book(''), { flag: 1 })), 'XLSX_PASSWORD');
  assert.equal(await why(new ArrayBuffer(6000000)), 'XLSX_TOO_LARGE');
  const good = zip(book('<row r="1"><c r="A1"><v>1</v></c></row>')), bad = good.slice(0); new Uint8Array(bad).fill(255, 60, 120);
  assert.equal(await why(bad), 'XLSX_DAMAGED');
  assert.match(await why(good.slice(0, good.byteLength - 30)), /NOT_XLSX|XLSX_DAMAGED/);
});

/* ---------- AI Studio audit #4 (Audit 0) of 28 Dec 2026 ---------- */
const OPEN = 'Stock name,ISIN,Quantity,Buy price';
const alpha = (rest) => 'SAMPLE ALPHA LIMITED,INZSMPL00011,' + rest;
const read = (csv, o) => { const r = G.readGroww(rowsOf(csv), opts(o)); return { rows: r.rows.length, bad: r.bad.map((b) => [b.type, b.name, b.columns.join()]), ask: r.ask.map((a) => a.name), sold: r.sold, skipped: r.skipped, kind: r.kind, r }; };

test('audit4 D3: a browser without deflate-raw gives a reason, not a crash', async () => {
  const real = globalThis.DecompressionStream;
  globalThis.DecompressionStream = class { constructor() { throw new TypeError('invalid format'); } };
  try {
    let p; assert.doesNotThrow(() => { p = G.readXlsx(zip(book('<row r="1"><c r="A1"><v>1</v></c></row>'))); });
    await assert.rejects(p, /XLSX_BROWSER_TOO_OLD/);
    assert.equal((await G.readXlsx(zip(book('<row r="1"><c r="A1"><v>1</v></c></row>'), { store: true })))[0].rows.length, 1);      // not packed: needs none
  } finally { globalThis.DecompressionStream = real; }
});

test('audit4 D4: a sum line is no holding, a fund that cannot be read is no stock', () => {
  for (const sum of ['Total,,10,1200', 'Grand Total,,10,1200', 'Total:,,10,1200', 'TOTAL VALUE,,10,1200']) assert.deepEqual([read([OPEN, alpha('10,1200'), sum].join('\n')).rows, read([OPEN, alpha('10,1200'), sum].join('\n')).bad], [1, []]);
  // a company whose name starts with Total, and a row that lost its ISIN, are never swallowed
  assert.deepEqual(read([OPEN, 'TOTAL TRANSPORT SYSTEMS LIMITED,,10,1200'].join('\n')).bad, [['STOCK', 'TOTAL TRANSPORT SYSTEMS LIMITED', 'isin']]);
  assert.deepEqual(read([OPEN, 'Total Transport Systems Limited,INZSMPL00099,10,1200'].join('\n')).ask, ['Total Transport Systems Limited']);
  assert.deepEqual(read([OPEN, ',,10,1200'].join('\n')).bad, [['STOCK', '', 'isin']]);
  const mf = read(FUNDS.replace('Growth,Synthetic Mutual Fund,Equity,ELSS,Groww,10,', 'Growth,Synthetic Mutual Fund,Equity,ELSS,Groww,0,') + '\nTotal,,,,,111,4000,4120,120,');
  assert.deepEqual([mf.rows, mf.bad, mf.ask], [2, [['MF', 'Synthetic Tax Saver Fund Direct Growth', 'units']], []]);
});

test('audit4 D5: a fund without its plan or its price is not matched', () => {
  const f = (n, p) => { const x = G.findFund(n, NAVS, p); return x.fund ? x.fund.code : x.reason; };
  assert.equal(f('Synthetic Gold ETF FoF Growth', 20.1), 'FUND_PLAN_MISSING');
  for (const p of [null, undefined, 0, NaN]) assert.equal(f('Synthetic Tax Saver Fund Direct Growth', p), 'FUND_PRICE_MISSING');
  assert.equal(f('Synthetic Tax Saver Fund Direct Growth', 110), '900001');
  assert.equal(G.readGroww(rowsOf('Scheme Name,Units,Invested Value\nSynthetic Tax Saver Fund Direct Growth,10,1000'), opts()).ask[0].reason, 'FUND_PRICE_MISSING');
});

test('audit4 D7: the ISIN decides, the name alone is asked', () => {
  const before = 'type,id,name,quantity,avg_cost,buy_date,isin\nSTOCK,OLDCO,Quiet Roads Express Limited,5,200,2025-11-12,INZSMPL00777\n';
  const r = G.readGroww(rowsOf(STOCKS), opts({ known: G.knownShares(before) }));
  assert.deepEqual([r.rows.length, r.ask[0].before, r.ask[0].suggest], [2, 'OLDCO', ['QREXP']]);
  // a file from before without ISINs: asked once more, with the old symbol as the answer to tap
  const plain = G.knownShares('type,id,name,quantity,avg_cost,buy_date\nSTOCK,QREXP,QUIET ROADS EXPRESS LIMITED,5,200,2025-11-12\n');
  assert.equal(G.readGroww(rowsOf(STOCKS), opts({ known: plain })).ask[0].before, 'QREXP');
  // confirmed once, then never asked again: his own file keeps the ISIN, and stays a holdings.csv the site reads
  const text = G.mergeHoldings('', [G.readGroww(rowsOf(STOCKS), opts({ symbols: { INZSMPL00029: 'QREXP' } }))]).text;
  const again = G.readGroww(rowsOf(STOCKS), opts({ known: G.knownShares(text) }));
  assert.deepEqual([again.ask.length, again.rows[2].id], [0, 'QREXP']);
  assert.deepEqual(W.parseHoldingsCsv(text, '2026-12-28').errors, []);
  assert.deepEqual(G.mergeHoldings(text, [again]), { text, kept: [], lost: [] });
  // two symbols for one ISIN: not known
  assert.equal(G.knownShares(text + 'STOCK,OTHER,X,1,1,,INZSMPL00029\n').isins.INZSMPL00029, null);
});

test('audit4 D8: the row says if it was sold, not the header', () => {
  const H = OPEN + ',Realised P&L';
  assert.deepEqual([read(H + '\n' + alpha('10,1200,')).rows, read(H + '\n' + alpha('10,1200,')).sold], [1, 0]);                       // still held
  assert.deepEqual([read(H + ',Closing price\n' + alpha('10,1200,0,1300')).rows], [1]);
  // a booked profit beside a quantity: sold, or a part sold? It is named, not dropped and not counted
  for (const row of [H + '\n' + alpha('10,1200,-250.5'), H + '\n' + alpha('10,1200,0'), H + ',Closing price\n' + alpha('10,1200,99,1300')]) {
    const x = read(row); assert.deepEqual([x.rows, x.sold, x.bad.length, x.bad[0][0]], [0, 0, 1, 'STOCK']); assert.match(x.bad[0][2], /sold or still yours/);
  }
  assert.deepEqual([read(H + '\n' + alpha('0,1200,99')).sold], [1]);
  assert.deepEqual([read('Stock name,ISIN,Quantity,Realised P&L\n' + alpha('10,99')).sold], [1]);                                       // no buying price column: the sold part
  const S = OPEN + ',Sell date,Sell price,Sell value,Realised P&L';
  assert.deepEqual([read(S + '\n' + alpha('10,1200,02-02-2026,11,110,5')).sold, read(S + '\n' + alpha('10,1200,02-02-2026,,,')).sold], [1, 1]);
  assert.deepEqual([read(S + '\n' + alpha('10,1200,,,,')).rows, read(S + '\n' + alpha('10,1200,-,0,0,')).rows], [1, 1]);
});

test('audit4 D9: a purchase after today is named', () => {
  const day = (d) => read('Stock name,ISIN,Quantity,Buy price,Buy date\n' + alpha('10,1200,' + d));
  assert.deepEqual([day('2027-01-01').rows, day('2027-01-01').bad[0][2]], [0, 'buy date']);
  assert.deepEqual([day('2026-12-28').rows, day('2026-12-28').bad], [1, []]);
});

test('audit4 D11: the date in the title, whatever stands behind it', () => {
  const t = (x) => G.readGroww(rowsOf('"' + x + '"\n' + OPEN + '\n' + alpha('10,1200')), opts()).asof;
  assert.equal(t('Holdings statement as on 24 Dec 2026 for Jay'), '2026-12-24');
  assert.equal(t('Statement as on 26 Dec 2026 - Equity Holdings'), '2026-12-26');
  assert.equal(t('Holdings as on 24-12-2026 10:30 AM'), '2026-12-24');
  assert.equal(t('Holdings as of: 2026-12-24 (closing)'), '2026-12-24');
  assert.equal(t('Holdings as on 24th December 2026'), '2026-12-24');
  assert.equal(t('Holdings as on 24/12/2026'), '2026-12-24');
  for (const x of ['Holdings as on 05/06/2026 for Jay', 'Holdings as on 31-02-2026', 'Holdings as on 24 Dec', 'Holdings as on 24-12-20266', 'Holdings as on 24 Dec 2027']) assert.equal(t(x), null, x);
});

test('audit4 D12: a fund whose last NAV is old is read, and that is said', () => {
  const old = { ...NAVS, funds: [['900001', 'Synthetic Tax Saver Fund', 'D', 'equity', 110, '2026-12-01']] }, csv = 'Scheme Name,Units,Invested Value,Current Value\nSynthetic Tax Saver Fund Direct Growth,10,1000,1100';
  const r = G.readGroww(rowsOf(csv), opts({ funds: old }));
  assert.deepEqual([r.rows.length, r.old_nav], [1, [{ name: 'Synthetic Tax Saver Fund Direct Growth', nav_date: '2026-12-01' }]]);
  assert.equal(G.fundNav(old, '900001', '2026-12-28'), null);
  assert.deepEqual(G.readGroww(rowsOf(csv), opts()).old_nav, []);
});

test('audit4 D16: every way to write the path of a sheet', async () => {
  for (const target of ['worksheets/sheet1.xml', '/xl/worksheets/sheet1.xml', 'xl/worksheets/sheet1.xml', './worksheets/sheet1.xml']) {
    const b = book('<row r="1"><c r="A1"><v>1</v></c></row>'); b['xl/_rels/workbook.xml.rels'] = b['xl/_rels/workbook.xml.rels'].replace('worksheets/sheet1.xml', target);
    assert.equal((await G.readXlsx(zip(b)))[0].rows.length, 1, target);
  }
});

/* ---------- audit 1, step 4 (Part 11; 30 Dec 2026) ---------- */
test('P11-4: a typed symbol is compared by ISIN and by price', () => {
  const closes = { schema: 'nse-closes-1', dates: ['2026-12-24', '2026-12-28', '2026-12-29'], stocks: { ELITECON: { f: 0, p: [1, 4.33, 2, 4.12] }, ITC: { f: 0, p: [0, 301, 2, 298.05] }, BOSCHLTD: { f: 0, p: [2, 7100] } } };
  const map = { INE154A01025: 'ITC', INE323A01026: 'BOSCHLTD' }, look = (sym, o) => G.checkSymbol(sym, { isin: 'INE669R01018', name: 'ELITECON INTERNATIONAL LTD', close: 4.12, ...o }, { isinMap: map, closes, day: '2026-12-29', ...(o && o.ctx) });
  assert.deepEqual(look('ELITECON'), { state: 'OK' });
  assert.deepEqual(look('ITC'), { state: 'OTHER_COMPANY', isin: 'INE154A01025' });
  // the price of the day of the file, when the public file has it; else its last price, and only a wide gap is a doubt
  assert.deepEqual(look('ELITECON', { close: 4.33, ctx: { day: '2026-12-28' } }), { state: 'OK' });
  assert.deepEqual(look('ELITECON', { close: 4.12, ctx: { day: '2026-12-28' } }), { state: 'ASK', price: 4.33, price_day: '2026-12-28', isin: null });
  assert.deepEqual(look('ELITECON', { close: 4.3, ctx: { day: '2026-12-24' } }), { state: 'OK' });
  assert.deepEqual(look('ELITECON', { close: 9, ctx: { day: '2026-12-24' } }), { state: 'ASK', price: 4.12, price_day: '2026-12-29', isin: null });
  assert.deepEqual(look('ELITECON', { close: null }), { state: 'OK' }, 'no price in the file: nothing to compare');
  // after a split the same company has a new ISIN: its first 9 characters stay, and the symbol is right
  const bosch = { isin: 'INE323A01034', name: 'BOSCH LIMITED', close: 7100 };
  assert.deepEqual(look('BOSCHLTD', bosch), { state: 'OK' });
  assert.deepEqual(look('BOSCHLTD', { ...bosch, close: 35500 }), { state: 'ASK', price: 7100, price_day: '2026-12-29', isin: null });
  // another company code, but the same price to the paisa and a name that fits: asked, not refused
  assert.deepEqual(look('BOSCHLTD', { ...bosch, isin: 'INE999Z01011' }), { state: 'ASK', price: 7100, price_day: '2026-12-29', isin: 'INE323A01026' });
  assert.equal(G.checkSymbol('ITC', { isin: 'INE669R01018', name: 'X', close: 4 }, { isinMap: null, closes: null, day: null }).state, 'OK', 'no list loaded: nothing to compare');
});

test('P11-5: his notes stay on what is left of a lot; every other note that goes is named', () => {
  const H = 'type,id,name,quantity,avg_cost,buy_date,algo_strategy,account,dividends\n', part = (...rows) => [{ kind: 'STOCK', bad: [], rows: rows.map(([id, quantity, avg_cost, buy_date]) => ({ type: 'STOCK', id, name: id, quantity, avg_cost, buy_date })) }];
  const lot = 'STOCK,ITC,ITC,100,300,2026-11-16,donchian_55,Demat-1,2026-12-01:100;2026-12-10:50\n', read = r => W.parseHoldingsCsv(r.text, '2026-12-30');
  const a = G.mergeHoldings(H + lot, part(['ITC', 60, 300, '2026-11-16'])), x = read(a).rows[0];
  assert.deepEqual([x.quantity, x.algo_strategy, x.account], [60, 'donchian_55', 'Demat-1']);
  assert.deepEqual(x.dividends.map(d => d.amount), [60, 30], 'the dividends of the 60 shares that are left');
  assert.deepEqual([a.lost, a.kept.length, a.kept[0].id, a.kept[0].before, a.kept[0].quantity], [[], 1, 'ITC', 100, 60]);
  // another price, another day or more shares: the note goes, and it is named
  for (const row of [['ITC', 60, 301, '2026-11-16'], ['ITC', 60, 300, '2026-11-17'], ['ITC', 150, 300, '2026-11-16']]) {
    const r = G.mergeHoldings(H + lot, part(row));
    assert.equal(read(r).rows[0].algo_strategy, null, String(row));
    assert.deepEqual([r.kept, r.lost.length, r.lost[0].id, r.lost[0].quantity, r.lost[0].buy_date, r.lost[0].notes.algo_strategy, r.lost[0].notes.account], [[], 1, 'ITC', '100', '2026-11-16', 'donchian_55', 'Demat-1']);
  }
  // two lots of one day and price: which one was sold is not known when their notes differ
  const two = H + lot + 'STOCK,ITC,ITC,50,300,2026-11-16,,Demat-2,\n';
  assert.deepEqual([G.mergeHoldings(two, part(['ITC', 40, 300, '2026-11-16'])).lost.length, G.mergeHoldings(two, part(['ITC', 60, 300, '2026-11-16'], ['ITC', 50, 300, '2026-11-16'])).lost.length], [2, 0]);
  // a share that is not in the new file at all was sold: nothing to say. A lot without notes: nothing to say
  assert.deepEqual(G.mergeHoldings(H + lot, part(['TCS', 1, 1, ''])).lost, []);
  assert.deepEqual(G.mergeHoldings('type,id,name,quantity,avg_cost,buy_date\nSTOCK,ITC,ITC,100,300,2026-11-16\n', part(['ITC', 60, 301, ''])).lost, []);
  // the share is in the new file, but its row could not be read
  assert.equal(G.mergeHoldings(H + lot, [{ kind: 'STOCK', bad: [{ type: 'STOCK', id: 'ITC' }], rows: part(['TCS', 1, 1, ''])[0].rows }]).lost.length, 1);
});

test('P11-7: a share that stands only on a sheet that is not used is named; one on both sheets is not', () => {
  const sheet = (rows) => G.readGroww(rowsOf(HEAD + '\n' + rows), opts()), A = 'SAMPLE ALPHA LIMITED,INZSMPL00011,10,29-04-2024,1040,10400,26-12-2026,339.85,3398.5,-7001.5,', Q = 'QUIET ROADS EXPRESS LIMITED,INZSMPL00029,5,12-11-2025,200,1000,26-12-2026,150.25,751.25,-248.75,';
  const used = sheet(A), other = sheet(A + '\n' + Q);
  assert.deepEqual(G.onlyOnOtherSheets([used], [{ name: 'Demat 2', read: other }]).map(b => [b.type, b.name, b.columns]), [['STOCK', 'QUIET ROADS EXPRESS LIMITED', ['it stands only on the sheet "Demat 2", which is not used']]]);
  assert.deepEqual(G.onlyOnOtherSheets([other], [{ name: 'Demat 2', read: used }]), []);
  assert.deepEqual(G.onlyOnOtherSheets([sheet(Q)], [{ name: 'B', read: used }]).map(b => b.id), ['SMPL_ALPHA'], 'its symbol is known: P11-3 needs it');
});

test('P11-7: a row with a name and a number that cannot be read is named, not only counted', () => {
  const one = (r) => { const x = G.readGroww(rowsOf(HEAD + '\nSAMPLE ALPHA LIMITED,INZSMPL00011,10,29-04-2024,1040,10400,26-12-2026,339.85,3398.5,-7001.5,\n' + r), opts()); return [x.bad.map(b => [b.name, b.columns]), x.skipped]; };
  assert.deepEqual(one('Marico Ltd.,,1O0,16-11-2026,700,,29-12-2026,700,,,'), [[['Marico Ltd.', ['isin', 'quantity']]], 0]);
  assert.deepEqual(one('Marico Ltd.,,,,,,,700,,,'), [[['Marico Ltd.', ['isin', 'quantity', 'buy price']]], 0]);
  for (const r of ['Total,,,,,111,,,120,,', 'Prices are of the last trading day,,,,,,,,,,', ',,,,,111,,,120,,']) assert.deepEqual(one(r), [[], 1], r);
  const f = (r) => { const x = G.readGroww(rowsOf(FUNDS + '\n' + r), opts()); return x.bad.map(b => [b.name, b.columns]); };
  assert.deepEqual(f('Synthetic Lost Fund Direct Growth,Synthetic Mutual Fund,Equity,ELSS,Groww,1O,x,,,'), [['Synthetic Lost Fund Direct Growth', ['units', 'invested value']]]);
  assert.deepEqual(f('A note under the table,,,,,,,,,'), []);
});

/* ---------- audit 1, step 10 (31 Dec 2026) ---------- */
test('P11-9: a CSV of Groww that an Excel with US settings has turned round is named, not used', async () => {
  const day = (d) => Math.round((Date.parse(d) - Date.UTC(1899, 11, 30)) / 86400000);
  // cells: a string = text, { d } = a real Excel date
  const read = async (rows, o) => {
    const c = (v, j) => (v && v.d ? `<c r="${'ABCDEFG'[j]}1" s="1"><v>${day(v.d)}</v></c>` : `<c r="${'ABCDEFG'[j]}1" t="inlineStr"><is><t>${v}</t></is></c>`);
    const sheet = [['Stock name', 'ISIN', 'Quantity', 'Buy price', 'Buy date', 'Closing date', 'Closing price'], ...rows].map((r, i) => `<row r="${i + 1}">${r.map(c).join('')}</row>`).join('');
    return G.readGroww((await G.readXlsx(zip({ ...book(sheet), 'xl/styles.xml': '<styleSheet><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>' })))[0].rows, opts(o));
  };
  const row = (buy, close = '26-12-2026') => ['SAMPLE ALPHA LIMITED', 'INZSMPL00011', '10', '100', buy, close, '110'];
  const got = (r) => [r.rows.map((x) => x.buy_date), r.bad.map((b) => [b.name, b.id, b.columns.length]), r.asof];
  // 05-01-2026 (5 January) became 1 May; 13-04-2024 stayed a text
  const r = await read([row({ d: '2026-05-01' }), row('13-04-2024')]);
  assert.deepEqual(got(r), [['2024-04-13'], [['SAMPLE ALPHA LIMITED', 'SMPL_ALPHA', 1]], '2026-12-26']);
  assert.match(r.bad[0].columns[0], /Excel seems to have swapped day and month, so load the file as Groww gives it/);
  // the closing date shows it too: it is then no day of the file, and the buying dates are not believed
  assert.deepEqual(got(await read([row({ d: '2026-05-01' }, { d: '2026-05-12' }), row({ d: '2026-03-02' }, '13-12-2026')])), [[], [['SAMPLE ALPHA LIMITED', 'SMPL_ALPHA', 1], ['SAMPLE ALPHA LIMITED', 'SMPL_ALPHA', 1]], '2026-12-13']);
  // right as before: only real dates, a real date with a day above 12, only texts, texts that decide nothing
  assert.deepEqual(got(await read([row({ d: '2026-05-01' }), row({ d: '2024-04-13' })])), [['2026-05-01', '2024-04-13'], [], '2026-12-26']);
  assert.deepEqual(got(await read([row({ d: '2026-05-21' }), row('13-04-2024')])), [['2026-05-21', '2024-04-13'], [], '2026-12-26']);
  assert.deepEqual(got(await read([row('05-01-2026'), row('13-04-2024')])), [['2026-01-05', '2024-04-13'], [], '2026-12-26']);
  assert.deepEqual(got(await read([row({ d: '2026-05-01' }), row('05-04-2024')])), [['2026-05-01', '2024-04-05'], [], '2026-12-26']);
});

/* ---- Last Audit 1, Block 3 ---- */
// INDIAGLYCO, demerger with ex-date 2 Sep 2026: NSE closes as the price job stores them (the old closes go, the event has no factor)
const GLYCO = { schema: 'nse-closes-1', asof: '2026-09-18', since: '2026-08-28', dates: ['2026-08-28', '2026-09-02', '2026-09-10', '2026-09-18'], stocks: { INDIAGLYCO: { f: 1, p: [2, 310.4, 3, 263.7], e: [['2026-09-02', null]] } } };
const glyco = (o = {}) => {
  const r = G.outsideRow(GLYCO, 'INDIAGLYCO', '2026-09-18'), h = { type: 'STOCK', id: 'INDIAGLYCO', quantity: 100, avg_cost: 1111.7, buy_date: '2026-08-28', file_asof: '2026-09-07', ...o };
  const a = W.sellAlerts(h, r, 263.7, { today: '2026-09-18', rules: { stop_loss_from_entry_pct: 18, stop_loss_from_high_pct: 20, hold_rank: 40 }, highest: G.outsideHigh(GLYCO, 'INDIAGLYCO', h.buy_date), redFlags: [] });
  return { v: W.holdingVerdict(a, { holdingType: 'STOCK' }), a, h, r };
};
test('LA10-6: a jump without a factor stays check by hand, also with a newer file', () => {
  for (const day of ['2026-09-01', '2026-09-07', '2026-09-08', '2026-09-18', '2027-06-01', null]) {
    const x = glyco({ file_asof: day });
    assert.deepEqual([x.v.verdict, x.v.basis], ['WATCH', ['PRICE_JUMP_CHECK']], String(day));
    assert.match(x.a[0].text, /also with a newer file/); assert.equal(W.position(x.h, x.r).ok, false);
  }
  assert.match(W.plainReason(glyco().v, { outside: true }, {}), /split-up of the company.*Compare your buying price/);
});
test('LA10-6: the check ends with cost_basis_checked=yes in a file of that day or later, or with a purchase after it', () => {
  assert.equal(glyco({ cost_basis_checked: true, avg_cost: 225, file_asof: '2026-09-18' }).v.verdict, 'HOLD');
  assert.deepEqual(glyco({ cost_basis_checked: true, file_asof: '2026-09-18' }).v.basis, ['STOP_LOSS_ENTRY']);            // he says the cost is right: the rule counts
  for (const day of ['2026-09-01', null]) assert.equal(glyco({ cost_basis_checked: true, file_asof: day }).v.verdict, 'WATCH', 'a yes from before the jump says nothing about it');
  assert.equal(glyco({ buy_date: '2026-09-02', avg_cost: 236.2 }).v.verdict, 'HOLD');
  assert.equal(glyco({ buy_date: '2026-09-02', avg_cost: 400 }).v.verdict, 'SELL');
  assert.equal(glyco({ buy_date: null }).v.verdict, 'WATCH');
});
test('LA10-6: a split with a factor still ends by the calendar', () => {
  const d = { ...GLYCO, stocks: { S: { f: 0, p: [3, 100], e: [['2026-09-02', 0.2]] } } }, r = G.outsideRow(d, 'S', '2026-09-18');
  assert.deepEqual([r.flags, r.corporate_actions.events], [[], [{ ex_date: '2026-09-02', kind: 'SPLIT', factor: 0.2 }]]);
  assert.deepEqual(['2026-09-07', '2026-09-08'].map((f) => W.costBasis({ type: 'STOCK', quantity: 5, avg_cost: 100, buy_date: '2026-08-28', file_asof: f }, r).status), ['FILE_BEFORE_SPLIT', 'AS_GIVEN']);
});
