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
  assert.equal(G.readGroww(rowsOf(STOCKS), opts({ known: { 'QUIET ROADS EXPRESS LIMITED': 'QREXP' } })).rows.length, 3);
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
  assert.equal(f('Synthetic Tax Saver Growth', 107), 'FUND_NOT_CERTAIN');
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
  const one = G.mergeHoldings('', [st, mf]), p = W.parseHoldingsCsv(one, '2026-12-28');
  assert.deepEqual([p.rows.length, p.errors], [6, []]);
  assert.deepEqual(p.rows.filter((r) => r.type === 'MF').map((r) => r.mf_kind), ['equity', 'commodity', 'liquid']);
  const noted = 'type,id,name,quantity,avg_cost,buy_date,account,algo_strategy,mf_kind\nSTOCK,SMPL_ALPHA,A,10,1040,2024-04-29,Demat-2,donchian_55,\nSTOCK,SOLD_ONE,B,1,1,2024-01-01,,,\nMF,900009,My fund,1,1,,,,debt\n';
  const two = W.parseHoldingsCsv(G.mergeHoldings(noted, [st]), '2026-12-28').rows;
  assert.deepEqual(two.map((r) => r.id), ['SMPL_ALPHA', 'SMPL_ALPHA', 'QREXP', '900009']);
  assert.deepEqual([two[0].account, two[0].algo_strategy, two[1].account, two[3].mf_kind], ['Demat-2', 'donchian_55', null, 'debt']);
  assert.deepEqual(G.knownNames(one)['QUIET ROADS EXPRESS LIMITED'], 'QREXP');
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
  assert.equal(look('SPLITCO', '2025-01-01', 95, '2026-12-24').v, 'HOLD');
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
