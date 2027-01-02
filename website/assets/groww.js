/* Groww's own files, read in this browser (gaps G080, G381, G382; register D212). Three jobs:
 *   1. xlsx: read the file as Groww gives it (an xlsx is a zip of XML texts; the browser itself unpacks it), no library.
 *   2. rows: Groww's stocks report (one row per purchase, with its date) and its mutual-fund report -> holdings.csv rows. A share
 *      gets its NSE symbol by ISIN, a fund its AMFI code by its full name AND its price; what is not certain is never guessed.
 *   3. prices of what latest.json does not hold: shares outside the Nifty 500 (data/nse_closes.json) and funds
 *      (data/fund_navs.json). Both files are the whole market; this browser picks its own rows out of them.
 * Pure: no network, no storage, no page. app.js fetches the public files; nothing of the owner's is ever sent. */
(function (root) {
  'use strict';
  var W = root.WealthCore || (typeof require !== 'undefined' ? require('./wealth_core.js') : null);
  function isNum(x) { return typeof x === 'number' && isFinite(x); }

  /* ---------- 1. xlsx ---------- */
  var MAX_ZIP_BYTES = 5000000, MAX_XML_BYTES = 30000000, MAX_ROWS = 20000, MAX_COLS = 200;
  function u16(d, o) { return d.getUint16(o, true); }
  function u32(d, o) { return d.getUint32(o, true); }
  // the zip's own table of contents -> {name: {method, size, raw, start}}
  function zipEntries(buf) {
    var d = new DataView(buf), n = buf.byteLength, at = -1, i, out = {};
    if (n < 22 || u32(d, 0) !== 0x04034b50) throw new Error('NOT_XLSX');
    for (i = n - 22; i >= 0 && i > n - 66000; i--) if (u32(d, i) === 0x06054b50) { at = i; break; }
    if (at < 0) throw new Error('NOT_XLSX');
    var count = u16(d, at + 10), p = u32(d, at + 16), dec = new TextDecoder();
    if (count === 0xffff || p === 0xffffffff) throw new Error('XLSX_TOO_LARGE');
    for (i = 0; i < count; i++) {
      if (p + 46 > n || u32(d, p) !== 0x02014b50) throw new Error('XLSX_DAMAGED');
      var nl = u16(d, p + 28), name = dec.decode(new Uint8Array(buf, p + 46, nl)), lo = u32(d, p + 42);
      if (u16(d, p + 8) & 1) throw new Error('XLSX_PASSWORD');
      if (lo + 30 > n) throw new Error('XLSX_DAMAGED');
      out[name] = { method: u16(d, p + 10), size: u32(d, p + 20), raw: u32(d, p + 24), start: lo + 30 + u16(d, lo + 26) + u16(d, lo + 28) };
      p += 46 + nl + u16(d, p + 30) + u16(d, p + 32);
    }
    return out;
  }
  function unzip(buf, e) {
    if (e.raw > MAX_XML_BYTES || e.start + e.size > buf.byteLength) return Promise.reject(new Error(e.raw > MAX_XML_BYTES ? 'XLSX_TOO_LARGE' : 'XLSX_DAMAGED'));
    var part = new Uint8Array(buf, e.start, e.size);
    if (e.method === 0) return Promise.resolve(new TextDecoder().decode(part));
    if (e.method !== 8) return Promise.reject(new Error('XLSX_DAMAGED'));
    if (typeof DecompressionStream === 'undefined') return Promise.reject(new Error('XLSX_BROWSER_TOO_OLD'));
    var ds;
    // audit #4 D3: a browser that knows DecompressionStream but not 'deflate-raw' throws at once: the same answer as an older one
    try { ds = new DecompressionStream('deflate-raw'); } catch (e) { return Promise.reject(new Error('XLSX_BROWSER_TOO_OLD')); }
    var w = ds.writable.getWriter(), r = ds.readable.getReader(), got = [], sum = 0;
    w.write(part).catch(function () {}); w.close().catch(function () {});
    function next() {
      return r.read().then(function (x) {
        if (x.done) { var all = new Uint8Array(sum), o = 0; got.forEach(function (c) { all.set(c, o); o += c.length; }); return new TextDecoder().decode(all); }
        sum += x.value.length;
        if (sum > MAX_XML_BYTES) { r.cancel(); throw new Error('XLSX_TOO_LARGE'); }
        got.push(x.value); return next();
      });
    }
    return next().catch(function (err) { throw /^XLSX_/.test(err && err.message) ? err : new Error('XLSX_DAMAGED'); });
  }
  function xmlText(s) {
    return s.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(lt|gt|quot|apos|amp));/gi, function (m, h, d, n) {
      var c = h ? parseInt(h, 16) : d ? parseInt(d, 10) : null;
      return n ? { lt: '<', gt: '>', quot: '"', apos: "'", amp: '&' }[n.toLowerCase()] : c <= 0x10ffff ? String.fromCodePoint(c) : '';
    });
  }
  function attr(tag, name) { var m = new RegExp('(?:^|\\s)' + name + '\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\')').exec(tag); return m ? xmlText(m[1] !== undefined ? m[1] : m[2]) : null; }
  // the words of a cell: every <t> in it (a cell may be cut in parts with their own letter type); the reading aid <rPh> is left out
  function tTexts(x) {
    var s = '', re = /<(?:\w+:)?t(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?t>/g, m;
    x = x.replace(/<(?:\w+:)?rPh[\s\S]*?<\/(?:\w+:)?rPh>/g, '');
    while ((m = re.exec(x))) s += xmlText(m[1]);
    return s;
  }
  function blocks(x, tag) { return x.match(new RegExp('<(?:\\w+:)?' + tag + '(?:\\s[^>]*)?(?:/>|>[\\s\\S]*?</(?:\\w+:)?' + tag + '>)', 'g')) || []; }
  function colOf(ref) { var c = 0; for (var i = 0; i < ref.length; i++) { var k = ref.charCodeAt(i) - 64; if (k < 1 || k > 26) break; c = c * 26 + k; } return c - 1; }
  // Excel's day number -> YYYY-MM-DD (1900 system: day 60 is the 29 Feb 1900 that never was; 1904 system: 1462 days later)
  function serialDate(v, d1904) {
    var n = Math.floor(v) + (d1904 ? 1462 : 0);
    if (!(n > 60 && n < 110000)) return null;
    return new Date(Date.UTC(1899, 11, 30) + n * 86400000).toISOString().slice(0, 10);
  }
  // which cell styles show a day: Excel's own numbers 14-17 and 22, and every own format with a year or a day in it
  function dateStyles(xml) {
    if (!xml) return [];
    var own = {};
    blocks(xml, 'numFmt').forEach(function (t) {
      var code = (attr(t, 'formatCode') || '').replace(/"[^"]*"|\\.|\[[^\]]*\]/g, '');
      own[attr(t, 'numFmtId')] = /[yd]/i.test(code);
    });
    var xfs = blocks(xml, 'cellXfs')[0] || '';
    return (xfs.match(/<(?:\w+:)?xf\b[^>]*>/g) || []).map(function (t) { var id = attr(t, 'numFmtId'); return own[id] !== undefined ? own[id] : (id >= 14 && id <= 17) || id === '22'; });
  }
  function sheetRows(xml, strings, isDay, d1904) {
    var out = [], re = /<(?:\w+:)?row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?row>)/g, m, line = 0;
    while ((m = re.exec(xml))) {
      line = parseInt(attr(m[1], 'r'), 10) || line + 1;
      if (out.length >= MAX_ROWS) throw new Error('XLSX_TOO_LARGE');
      var cells = [], days = [], cre = /<(?:\w+:)?c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?c>)/g, c, j = -1;
      while ((c = cre.exec(m[2] || ''))) {
        var ref = attr(c[1], 'r'), t = attr(c[1], 't') || 'n', body = c[2] || '', v = /<(?:\w+:)?v(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?v>/.exec(body), s = '';
        j = ref ? colOf(ref) : j + 1;
        if (j < 0 || j >= MAX_COLS) continue;
        if (t === 'inlineStr') s = tTexts(body);
        else if (v) {
          s = xmlText(v[1]);
          if (t === 's') s = strings[parseInt(s, 10)] || '';
          else if (t === 'd') s = s.slice(0, 10);
          else if (t === 'e') s = '';
          else if (t === 'n') {
            var n = Number(s), day = isDay[parseInt(attr(c[1], 's') || '0', 10)] ? serialDate(n, d1904) : null;
            // 0.1 + 0.2: Excel shows 15 digits; an exponent (1E-3) is written out
            if (day) days.push(j);
            s = day || (isFinite(n) && s.trim() !== '' ? plainNumber(n) : '');
          }
        }
        cells[j] = s.trim();
      }
      for (var k = 0; k < cells.length; k++) if (cells[k] === undefined) cells[k] = '';
      if (cells.some(function (x) { return x !== ''; })) out.push(days.length ? { cells: cells, line: line, days: days } : { cells: cells, line: line });
    }
    return out;
  }
  function plainNumber(n) {
    var s = String(Number(n.toPrecision(15)));
    return /e/i.test(s) ? n.toFixed(10).replace(/\.?0+$/, '') : s;
  }
  // buf = the bytes of the file -> Promise of [{name, rows: [{cells, line}]}], one entry a sheet (hidden ones too), in order
  function readXlsx(buf) {
    var z;
    try {
      if (buf.byteLength > MAX_ZIP_BYTES) throw new Error('XLSX_TOO_LARGE');
      z = zipEntries(buf);
      if (!z['xl/workbook.xml']) throw new Error('NOT_XLSX');
    } catch (e) { return Promise.reject(/^(NOT_XLSX|XLSX_)/.test(e.message) ? e : new Error('XLSX_DAMAGED')); }
    var get = function (n) { return z[n] ? unzip(buf, z[n]) : Promise.resolve(''); };
    return Promise.all([get('xl/workbook.xml'), get('xl/_rels/workbook.xml.rels'), get('xl/sharedStrings.xml'), get('xl/styles.xml')]).then(function (x) {
      var rel = {}, strings = blocks(x[2], 'si').map(tTexts), days = dateStyles(x[3]), d1904 = /<(?:\w+:)?workbookPr\b[^>]*date1904\s*=\s*["'](1|true)["']/.test(x[0]);
      (x[1].match(/<(?:\w+:)?Relationship\b[^>]*>/g) || []).forEach(function (t) { rel[attr(t, 'Id')] = attr(t, 'Target'); });
      var sheets = (x[0].match(/<(?:\w+:)?sheet\b[^>]*>/g) || []).map(function (t) {
        // audit #4 D16: "worksheets/x.xml" (seen from xl/), "/xl/worksheets/x.xml", and "xl/worksheets/x.xml" as some programs write it
        var target = (rel[attr(t, '(?:\\w+:)?id')] || '').replace(/^(\/|\.\.?\/)+/, '');
        return { name: attr(t, 'name') || '', path: z['xl/' + target] ? 'xl/' + target : target };
      }).filter(function (s) { return z[s.path] && /worksheets\//.test(s.path); });
      if (!sheets.length) throw new Error('XLSX_DAMAGED');
      return sheets.reduce(function (p, s) {
        return p.then(function (out) { return get(s.path).then(function (xml) { out.push({ name: s.name, rows: sheetRows(xml, strings, days, d1904) }); return out; }); });
      }, Promise.resolve([]));
    });
  }

  /* ---------- 2. Groww's rows ---------- */
  // A header cell: lower case, every run of other characters is one space ("Unrealised P&L" -> "unrealised p l").
  function key(h) { return String(h || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim().replace(/ (rs|inr)$/, ''); }
  var STOCK_COLS = { name: ['stock name'], isin: ['isin'], quantity: ['quantity'], price: ['buy price', 'average buy price', 'avg buy price'], buy_date: ['buy date'],
    close_date: ['closing date'], close: ['closing price'], sell_date: ['sell date'], sell_price: ['sell price'], sell_value: ['sell value'], realised: ['realised p l', 'realized p l'], unrealised: ['unrealised p l', 'unrealized p l'] };
  var SOLD_COLS = ['sell_date', 'sell_price', 'sell_value', 'realised'], PLAIN_COLS = SOLD_COLS.concat('unrealised');      // "P&L" and "P&L %" have the same key: no fault
  var FUND_COLS = { name: ['scheme name'], units: ['units'], invested: ['invested value'], current: ['current value'], category: ['category'], sub: ['sub category'] };
  var FUND_KIND = { equity: 'equity', debt: 'debt', commodities: 'commodity', commodity: 'commodity' };
  function columns(cells, map) {
    var col = {}, twice = false;
    cells.forEach(function (h, j) {
      var k = key(h);
      Object.keys(map).forEach(function (r) { if (map[r].indexOf(k) >= 0) { if (col[r] !== undefined && PLAIN_COLS.indexOf(r) < 0) twice = true; else if (col[r] === undefined) col[r] = j; } });
    });
    col.twice = twice;
    return col;
  }
  function headerOf(cells) {
    var s = columns(cells, STOCK_COLS), f = columns(cells, FUND_COLS);
    // a table with a code or symbol column is not Groww's: W.importBrokerHoldings reads it, as before D212
    if (cells.some(function (x) { return /^(scheme code|amfi code|amfi scheme code|symbol|nse symbol|trading symbol|tradingsymbol|ticker|nse code)$/.test(key(x)); })) return null;
    if (s.name !== undefined && s.isin !== undefined && s.quantity !== undefined && s.price !== undefined) return { kind: 'STOCK', col: s };
    // the sold part of the profit and loss report may have no buying price column of its own: it is still a sold part
    if (s.name !== undefined && s.isin !== undefined && SOLD_COLS.some(function (k) { return s[k] !== undefined; })) return { kind: 'STOCK', col: s };
    if (f.name !== undefined && f.units !== undefined && f.invested !== undefined) return { kind: 'MF', col: f };
    return null;
  }
  function number(v) {
    var t = String(v === undefined || v === null ? '' : v).trim().replace(/^(\u20b9|rs\.?|inr)\s*/i, '');
    if (!/^(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3})(\.\d+)?$/.test(t)) return null;
    return Number(t.replace(/,/g, ''));
  }
  function blank(v) { return /^(?:|-+|\u2013|\u2014|n\.?\/?a\.?|nil)$/i.test(v) || number(v) === 0; }
  /* Is this row of a share a sale? audit #4 D8: the row says it, not the header. at = the cell of a column ('' = no such column).
   *   SOLD    a day, a price or a value of a sale stands in it; or a booked profit in a table without a buying price, or with no share left
   *   OPEN    nothing of a sale stands in it
   *   UNSURE  a booked profit and nothing else: part of the shares sold, or all of them? It is named, never counted and never hidden. */
  function saleOf(at, col) {
    if (!blank(at('sell_date')) || !blank(at('sell_price')) || !blank(at('sell_value'))) return 'SOLD';
    if (col.realised === undefined) return 'OPEN';
    var gain = at('realised'), noShare = (col.quantity !== undefined && number(at('quantity')) === 0) || col.price === undefined;
    if (noShare && !/^$/.test(gain)) return 'SOLD';
    if (!blank(gain)) return 'UNSURE';
    // a booked profit of exactly 0: an open holding when the table has a column that only open holdings have
    return number(gain) !== 0 || col.close !== undefined || col.close_date !== undefined || col.unrealised !== undefined ? 'OPEN' : 'UNSURE';
  }
  // audit #4 D4: the sum line under a table is no holding. A company whose name starts with Total has more words, and an ISIN.
  function isSumRow(name) { return /^(?:grand|sub|net|overall)?[ -]*totals?(?: (?:value|amount|invested|investments?|holdings?|stocks?|funds?|portfolio))?\s*:?$/i.test(name); }
  var MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  function ymd(y, m, d) { var s = y + '-' + ('0' + m).slice(-2) + '-' + ('0' + d).slice(-2); return W.isDate(s) ? s : null; }
  // How the days of one file are written. Groww writes 29-04-2024 (day first). Excel can turn that into 4/29/2024 when it saves the
  // file, so the file itself decides: a first number above 12 = day first, a second one above 12 = month first, both = neither.
  // When nothing decides: with dashes as Groww writes it = day first; with slashes it is not known, and no day is guessed.
  function dayOrder(values) {
    var a = false, b = false, slash = false;
    values.forEach(function (v) {
      var m = /^(\d{1,2})([-\/.])(\d{1,2})\2(\d{4})$/.exec(String(v || '').trim());
      if (!m) return;
      if (+m[1] > 12) a = true;
      if (+m[3] > 12) b = true;
      if (m[2] === '/') slash = true;
    });
    return a && b ? null : a ? 'DMY' : b ? 'MDY' : slash ? null : 'DMY';
  }
  /* audit 1 (P11-9): Groww's CSV opened in an Excel with US settings and saved as xlsx. Excel takes 05-01-2026 (5 January) for 1 May and
   * makes it a real date; 13-04-2024 it cannot read that way, so it stays a text. cells = [{v, real}] of one column -> true when the file
   * shows this: every real date has a day of 1 to 12, every text a first number above 12, and there are both. */
  function excelSwapped(cells) {
    var real = cells.filter(function (c) { return c.real; }), text = cells.map(function (c) { return c.real ? null : /^(\d{1,2})[-\/.]\d{1,2}[-\/.]\d{4}$/.exec(c.v); }).filter(Boolean);
    return real.length > 0 && text.length > 0 && real.every(function (c) { return +c.v.slice(8, 10) <= 12; }) && text.every(function (m) { return +m[1] > 12; });
  }
  function day(v, order) {
    var t = String(v || '').trim(), m;
    if ((m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$/.exec(t))) return ymd(m[1], +m[2], +m[3]);
    if ((m = /^(\d{1,2})[- ]([A-Za-z]{3})[a-z]*[- ,]+(\d{4})$/.exec(t))) return MONTHS[m[2].toLowerCase()] ? ymd(m[3], MONTHS[m[2].toLowerCase()], +m[1]) : null;
    if ((m = /^(\d{1,2})([-\/.])(\d{1,2})\2(\d{4})$/.exec(t)) && order) return order === 'DMY' ? ymd(m[4], +m[3], +m[1]) : ymd(m[4], +m[1], +m[3]);
    return null;
  }
  // audit #4 D11: the day in "Holdings statement as on 24 Dec 2026 for ...": only a whole date counts, whatever stands behind it
  function dayOfTitle(x) {
    var m = /\bas (?:on|of)\b[\s:]*(\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?[- ][A-Za-z]{3,9}[- ,]+\d{4}|\d{1,2}([-\/.])\d{1,2}\2\d{4})(?!\d)/i.exec(x);
    if (!m) return null;
    var t = m[1].replace(/^(\d{1,2})(?:st|nd|rd|th)/i, '$1');
    return day(t, dayOrder([t]));
  }
  /* One sheet or CSV file. rows = [{cells, line}] (W.csvRows().rows or a sheet of readXlsx).
   * opts = { isinMap: {ISIN: symbol}, closes: nse_closes.json, funds: fund_navs.json, symbols: {ISIN: symbol he confirmed now},
   *          known: knownShares(his file before), today }
   * -> null when it is not one of Groww's two reports, else { kind, rows, ask, skipped, bad, sold, asof }
   *   rows  = [{type, id, name, quantity, avg_cost, buy_date, mf_kind}]
   *   ask   = what is not certain: [{line, name, isin, reason, quantity, avg_cost, buy_date, close, close_day, suggest, before}] - never guessed
   *   bad   = rows with a number or a day that cannot be read: [{type, line, name, columns, id}], id = its NSE symbol when the ISIN says it
   *   old_nav = funds that are read, but whose last NAV in the list is too old to be shown: [{name, nav_date}]
   *   sold  = rows of shares he has already sold (never a holding) */
  function readGroww(rows, opts) {
    opts = opts || {};
    var h = null, out = null, dates = [], raw = [], byCol = { buy_date: [], close_date: [] };
    rows.forEach(function (r) {
      var nh = headerOf(r.cells);
      if (nh) {
        h = nh;
        if (!out) out = { kind: null, kinds: {}, rows: [], ask: [], bad: [], old_nav: [], sold: 0, skipped: 0, asof: null, asof_title: null, twice: false };
        out.twice = out.twice || nh.col.twice;
        return;
      }
      if (!h) { raw.push(r); return; }
      raw.push(Object.assign({ h: h }, r));
      if (h.kind === 'STOCK') ['buy_date', 'close_date'].forEach(function (k) { if (h.col[k] === undefined) return; dates.push(r.cells[h.col[k]]); byCol[k].push({ v: String(r.cells[h.col[k]] || '').trim(), real: isReal(r, h.col[k]) }); });
    });
    function isReal(r, j) { return (r.days || []).indexOf(j) >= 0; }
    if (!out) return null;
    var order = dayOrder(dates), titleDay = null, swapped = excelSwapped(byCol.buy_date) || excelSwapped(byCol.close_date);
    raw.forEach(function (r) {
      var c = r.cells, col = r.h && r.h.col, at = function (k) { return col[k] === undefined ? '' : String(c[col[k]] || '').trim(); };
      if (!r.h) { c.forEach(function (x) { titleDay = titleDay || dayOfTitle(x); }); return; }
      if (r.h.kind === 'STOCK') stockRow(r.line, at, col, function (k) { return swapped && col[k] !== undefined && isReal(r, col[k]); }); else fundRow(r.line, at);
    });
    function badRow(type, line, name, columns, id) { out.bad.push({ type: type, line: line, name: name, columns: columns, id: id || null }); }
    // audit 1 (P11-7): a line with a name and nothing else is a note under the table; with a number, a day or an ISIN beside it, it is a row
    function isNote(name, others) { return !name || isSumRow(name) || others.every(function (x) { return x === ''; }); }
    // audit #4 D7: the ISIN decides, never the name: a company that was split or merged keeps its name and gets another ISIN
    function symbolOf(isin) { var x = (opts.isinMap || {})[isin] || (opts.symbols || {})[isin] || ((opts.known || {}).isins || {})[isin]; return x ? symbolNow(opts.closes, x) : null; }
    function stockRow(line, at, col, unsure) {
      var name = at('name').replace(/\s+/g, ' '), isin = at('isin').toUpperCase(), q = number(at('quantity')), p = number(at('price')), rawDay = at('buy_date');
      if (!/^IN[A-Z0-9]{10}$/.test(isin)) {
        var readable = q !== null && p !== null && !(!isin && isSumRow(name));
        if (saleOf(at, col) === 'SOLD' || (!readable && isNote(name, [isin, at('quantity'), at('price'), rawDay, at('close')]))) out.skipped++;
        else badRow('STOCK', line, name, ['isin'].concat(q === null ? 'quantity' : [], p === null ? 'buy price' : []));
        return;
      }
      var sale = saleOf(at, col);
      if (sale === 'SOLD') { out.sold++; return; }
      out.kinds.STOCK = 1;
      var cd = unsure('close_date') ? null : day(at('close_date'), order);
      if (cd && (!out.asof || cd > out.asof)) out.asof = cd;
      var buy = rawDay ? day(rawDay, order) : null, bad = [];
      if (q === null || !(q > 0)) bad.push('quantity');
      if (p === null || !(p > 0)) bad.push('buy price');
      if (rawDay && (!buy || (opts.today && buy > opts.today))) bad.push('buy date');      // audit #4 D9: no share is bought tomorrow
      else if (rawDay && unsure('buy_date')) bad.push('buy date: Excel seems to have swapped day and month, so load the file as Groww gives it');
      if (sale === 'UNSURE') bad.push('sold or still yours is not clear (realised P&L)');
      if (bad.length) { badRow('STOCK', line, name, bad, symbolOf(isin)); return; }
      var row = { type: 'STOCK', id: null, name: name, quantity: q, avg_cost: p, buy_date: buy, mf_kind: null, isin: isin, line: line };
      var known = opts.known || {}, sym = symbolOf(isin);
      if (sym) { row.id = sym; out.rows.push(row); return; }
      var close = number(at('close'));
      out.ask.push(Object.assign(row, { close: close, close_day: cd, reason: opts.isinMap ? 'OUTSIDE_LIST' : 'MAP_NOT_LOADED', suggest: suggestSymbols(name, close, opts.closes), before: (known.names || {})[name.toUpperCase()] || null }));
    }
    function fundRow(line, at) {
      var name = at('name').replace(/\s+/g, ' '), u = number(at('units')), inv = number(at('invested')), cur = number(at('current'));
      if (isNote(name, [at('units'), at('invested'), at('current')])) { out.skipped++; return; }
      out.kinds.MF = 1;
      var bad = [];
      if (u === null || !(u > 0)) bad.push('units');
      if (inv === null || !(inv > 0)) bad.push('invested value');
      if (bad.length) { badRow('MF', line, name, bad); return; }
      var f = findFund(name, opts.funds, cur !== null ? cur / u : null), k = FUND_KIND[key(at('category'))] || (f.fund && f.fund.kind) || 'equity';
      if (k === 'debt' && /liquid|overnight/.test(key(at('sub')))) k = 'liquid';
      var row = { type: 'MF', id: f.fund ? f.fund.code : null, name: name, quantity: u, avg_cost: Math.round(inv / u * 1e6) / 1e6, buy_date: null, mf_kind: k, line: line };
      // audit #4 D12: the name and the plan still say which fund it is; only its price is old, and that is said
      if (f.fund && opts.today && !navFresh(f.fund.nav_date, opts.today)) out.old_nav.push({ name: name, nav_date: f.fund.nav_date });
      if (f.fund) out.rows.push(row); else out.ask.push(Object.assign(row, { isin: null, reason: f.reason, suggest: [] }));
    }
    out.asof = out.asof || titleDay;
    if (out.asof && opts.today && out.asof > opts.today) out.asof = null;
    out.kind = out.kinds.STOCK && out.kinds.MF ? 'BOTH' : out.kinds.STOCK ? 'STOCK' : out.kinds.MF ? 'MF' : null;
    return out;
  }
  /* audit 1 (P11-7): of several sheets of one file only one counts. used = what is read from the file, others = [{name, read}] the sheets
   * that are not used -> a bad row for every holding that stands only there: never lost without a word. */
  function onlyOnOtherSheets(used, others) {
    var seen = {}, out = [], all = function (g) { return g.rows.concat(g.ask, g.bad); }, keys = function (x) { return [x.isin, x.id, String(x.name || '').toUpperCase()].filter(Boolean).map(function (k) { return x.type + '|' + k; }); };
    used.forEach(function (g) { all(g).forEach(function (x) { keys(x).forEach(function (k) { seen[k] = 1; }); }); });
    others.forEach(function (o) {
      all(o.read).forEach(function (x) {
        if (keys(x).some(function (k) { return seen[k]; })) return;
        keys(x).forEach(function (k) { seen[k] = 1; });
        out.push({ type: x.type, line: x.line, name: x.name, columns: ['it stands only on the sheet "' + o.name + '", which is not used'], id: x.id || null });
      });
    });
    return out;
  }
  /* The NSE symbol of a share that no ISIN list of this site holds: only a suggestion he confirms with one tap. Two things must
   * both fit: the closing price in Groww's file is this symbol's own last close to the paisa, and the letters of the symbol stand in
   * the company's name in that order (SMPLEXP: SaMPLe EXPress). */
  function lettersFit(sym, name) {
    var s = sym.replace(/[^A-Z0-9]/g, ''), n = String(name).toUpperCase().replace(/[^A-Z0-9]/g, ''), i = 0;
    if (!s || s[0] !== n[0]) return false;
    for (var j = 0; j < n.length && i < s.length; j++) if (n[j] === s[i]) i++;
    return i === s.length;
  }
  function suggestSymbols(name, close, doc) {
    var st = closesOk(doc) ? doc.stocks : null;
    if (!st || !isNum(close)) return [];
    return Object.keys(st).filter(function (s) { var p = st[s].p; return Math.abs(p[p.length - 1] - close) < 0.005 && lettersFit(s, name); }).sort();
  }
  /* audit 1 (P11-4): does the symbol he names fit the row of his file? row = {isin, name, close}, o = {isinMap, closes, day: the day of the
   * file}. OTHER_COMPANY = the list has this symbol with the ISIN of another company: refused. ASK = something does not fit: asked once
   * more, with both prices. The first 9 characters of an ISIN are the company and the kind of paper; after a split only the rest
   * changes, so a new ISIN of the same company is no fault. */
  var FAR_PRICE = 0.10;      // against a price of another day: a wider gap than this is a doubt
  function checkSymbol(sym, row, o) {
    var map = o.isinMap || {}, own = Object.keys(map).filter(function (i) { return map[i] === sym; }), r = stockOf(o.closes, sym), price = null, day = null, exact = false;
    var other = own.length && !own.some(function (i) { return i.slice(0, 9) === String(row.isin).slice(0, 9); }) ? own[0] : null;
    if (r) {
      for (var i = 0; i < r.p.length; i += 2) if (o.closes.dates[r.p[i]] === o.day) { price = r.p[i + 1]; day = o.day; exact = true; }
      if (!exact) { price = r.p[r.p.length - 1]; day = o.closes.dates[r.p[r.p.length - 2]]; }
    }
    var known = isNum(row.close) && price !== null, same = known && Math.abs(price - row.close) < 0.005;
    if (other && !(same && lettersFit(sym, row.name))) return { state: 'OTHER_COMPANY', isin: other };
    if (other || (known && !same && (exact || Math.abs(row.close / price - 1) > FAR_PRICE))) return { state: 'ASK', price: price, price_day: day, isin: other };
    return { state: 'OK' };
  }
  /* A fund by its name. Both names lose the words that say nothing ("Fund", "Plan", "Growth"), "Fund of Fund" is "FoF", and then
   * they must be the same letter for letter; the plan (Direct or Regular) must be the same too; and the price in Groww's file
   * (current value / units) must be within 10% of AMFI's NAV. Two funds left = no answer. */
  function fundKey(name) {
    return String(name).toLowerCase().replace(/\([^)]*(formerly|erstwhile)[^)]*\)/g, ' ').replace(/&/g, ' and ').replace(/funds? of funds?|f\.?\s?o\.?\s?f\b\.?/g, ' fof ')
      .replace(/[^a-z0-9]+/g, ' ').split(' ').filter(function (w) { return w && !/^(fund|plan|option|scheme|the|growth|direct|regular)$/.test(w); }).join('');
  }
  var NAV_TOLERANCE = 0.10;
  function findFund(name, doc, price) {
    if (!fundsOk(doc)) return { fund: null, reason: 'FUNDS_NOT_LOADED' };
    var k = fundKey(name), plan = /\bdirect\b/i.test(name) ? 'D' : /\bregular\b/i.test(name) ? 'R' : null;
    if (/\b(idcw|dividend)\b/i.test(name)) return { fund: null, reason: 'FUND_NOT_GROWTH' };
    // audit #4 D5: every fund in the list is Direct or Regular, and the price must be there to be compared (D212 (2))
    if (!plan) return { fund: null, reason: 'FUND_PLAN_MISSING' };
    if (!isNum(price) || !(price > 0)) return { fund: null, reason: 'FUND_PRICE_MISSING' };
    if (!doc._keys) { var by = {}; doc.funds.forEach(function (f) { var x = fundKey(f[1]); (by[x] = by[x] || []).push(f); }); Object.defineProperty(doc, '_keys', { value: by, enumerable: false }); }
    var all = (doc._keys[k] || []).filter(function (f) { return f[2] === plan; });
    if (!all.length) return { fund: null, reason: 'FUND_NOT_FOUND' };
    var near = all.filter(function (f) { return Math.abs(price / f[4] - 1) <= NAV_TOLERANCE; });
    if (!near.length) return { fund: null, reason: 'FUND_PRICE_DIFFERS' };
    if (near.length > 1) return { fund: null, reason: 'FUND_NOT_CERTAIN' };
    return { fund: { code: String(near[0][0]), name: near[0][1], kind: near[0][3], nav: near[0][4], nav_date: near[0][5] }, reason: null };
  }

  /* ---------- holdings.csv from the parts ----------
   * parts = [{kind, rows, bad}] of one choice of files; old = the holdings.csv text in use (or ''). A stocks report replaces every share
   * of the old file, a fund report every fund; the other kind stays as it was. A lot that is in both keeps the notes he wrote
   * himself (cost_basis, algo_strategy, account, cost_basis_checked, dividends).
   * audit 1 (P11-5): so does what is left of a lot after a part of it was sold: same share, day and price, fewer shares; of the dividends
   * the part of those shares. closes = nse_closes.json: a lot under the old symbol of a share is the same lot (LA06-5). -> { text, kept: [{id, buy_date, before, quantity, notes}] such lots,
   *   lost: [{id, buy_date, quantity, notes}] lots whose notes found no lot in the new file } - a share that is gone from it was sold. */
  var NOTES = ['cost_basis', 'algo_strategy', 'cost_basis_checked', 'account', 'dividends'];
  function notesOf(o) { var n = {}; NOTES.forEach(function (k) { if (o[k]) n[k] = o[k]; }); return n; }
  function partOfDividends(cell, share) {
    return cell.split(';').map(function (x) { var m = /^(.*:)\s*(\d+(?:\.\d+)?)\s*$/.exec(x), a = m && Math.round(m[2] * share * 100) / 100; return m ? (a > 0 ? m[1] + a : '') : x; }).filter(Boolean).join(';');
  }
  function mergeHoldings(old, parts, closes) {
    var t = old ? W.csvRows(old).rows : [], head = t.length ? t[0].cells.map(function (x) { return x.toLowerCase(); }) : [], isNew = {}, still = {}, lots = [], keep = [], kept = [];
    parts.forEach(function (p) {
      p.rows.forEach(function (r) { isNew[r.type] = 1; });
      p.rows.concat(p.bad || []).forEach(function (r) { if (r.id) still[r.type + '|' + r.id] = 1; });
    });
    t.slice(1).forEach(function (r) {
      var o = {}; head.forEach(function (h, j) { o[h] = r.cells[j] === undefined ? '' : r.cells[j]; });
      if (String(o.type).toUpperCase() === 'STOCK') o.id = symbolNow(closes, o.id);
      if (isNew[String(o.type).toUpperCase()]) lots.push(o); else keep.push(o);
    });
    var fresh = [].concat.apply([], parts.map(function (p) {
      return p.rows.map(function (r) { return { type: r.type, id: r.id, name: r.name, isin: r.isin || '', quantity: String(r.quantity), avg_cost: String(r.avg_cost), buy_date: r.buy_date || '', mf_kind: r.type === 'MF' && r.mf_kind !== 'equity' ? r.mf_kind : '' }; });
    }));
    var left = fresh.filter(function (o) {
      var k = lotKey(o) + '|' + Number(o.quantity), was = lots.filter(function (x) { return lotKey(x) + '|' + Number(x.quantity) === k; })[0];
      if (was) { lots.splice(lots.indexOf(was), 1); Object.assign(o, notesOf(was)); }
      return !was;
    });
    left.forEach(function (o) {
      var from = lots.filter(function (x) { return lotKey(x) === lotKey(o) && Number(x.quantity) > Number(o.quantity); }), n = from.map(notesOf);
      if (!from.length || n.some(function (x) { return JSON.stringify(x) !== JSON.stringify(n[0]); })) return;      // two lots with other notes: which one was sold is not known
      lots.splice(lots.indexOf(from[0]), 1);
      if (n[0].dividends) n[0].dividends = partOfDividends(n[0].dividends, Number(o.quantity) / Number(from[0].quantity));
      Object.assign(o, n[0]);
      if (Object.keys(n[0]).length) kept.push({ id: o.id, buy_date: o.buy_date, before: Number(from[0].quantity), quantity: Number(o.quantity), notes: n[0] });
    });
    var lost = lots.filter(function (o) { return Object.keys(notesOf(o)).length && still[String(o.type).toUpperCase() + '|' + String(o.id).toUpperCase()]; })
      .map(function (o) { return { id: String(o.id).toUpperCase(), buy_date: o.buy_date || '', quantity: o.quantity, notes: notesOf(o) }; });
    var stocks = function (o) { return String(o.type).toUpperCase() === 'STOCK'; }, all = fresh.concat(keep);
    all = all.filter(stocks).concat(all.filter(function (o) { return !stocks(o); }));
    // audit #4 D7: the ISIN of a share stands in his file too, so a share he confirmed once is known again by it
    var cols = W.HOLDINGS_COLUMNS.concat(W.OPTIONAL_HOLDINGS_COLUMNS.concat('isin').filter(function (c) { return all.some(function (o) { return o[c]; }); }));
    return { text: [cols.join(',')].concat(all.map(function (o) { return cols.map(function (c) { return W.csvCell(o[c] === undefined ? '' : o[c]); }).join(','); })).join('\n') + '\n', kept: kept, lost: lost };
  }
  function lotKey(o) { return [String(o.type).toUpperCase(), String(o.id).toUpperCase(), Number(o.avg_cost), o.buy_date || ''].join('|'); }      // a lot but for its number of shares
  /* What his file before says of his shares -> { isins: {ISIN: symbol}, names: {NAME AS GROWW WRITES IT: symbol} }. The same ISIN is
   * the same share: not asked again. The same name with another ISIN (or in a file without ISINs) is only a suggestion he confirms. */
  function knownShares(text) {
    var out = { isins: {}, names: {} }, t = text ? W.csvRows(text).rows : [], head = t.length ? t[0].cells.map(function (x) { return x.toLowerCase(); }) : [];
    var j = function (c) { return head.indexOf(c); }, put = function (m, k, id) { if (k) m[k] = m[k] === undefined || m[k] === id ? id : null; };
    t.slice(1).forEach(function (r) {
      var c = function (n) { return j(n) < 0 ? '' : String(r.cells[j(n)] || '').trim(); }, id = c('id').toUpperCase(), isin = c('isin').toUpperCase();
      if (c('type').toUpperCase() !== 'STOCK' || !id) return;
      if (/^IN[A-Z0-9]{10}$/.test(isin)) put(out.isins, isin, id);
      put(out.names, c('name').toUpperCase(), id);
    });
    return out;
  }

  /* ---------- 3. prices of what latest.json does not hold ---------- */
  var MAX_PRICE_AGE_DAYS = 10;       // an older last close = not traded, suspended or a job that stands still: no price
  function closesOk(d) { return !!d && d.schema === 'nse-closes-1' && Array.isArray(d.dates) && d.dates.length > 0 && !!d.stocks && typeof d.stocks === 'object'; }
  function fundsOk(d) { return !!d && d.schema === 'fund-navs-1' && Array.isArray(d.funds) && d.funds.length > 0; }
  /* Last Audit 1, LA06-5: the symbol a share has now. nse_closes.json names the reviewed changes of symbol, {old: new}: his file, and the ISIN
   * he confirmed once, still say the old one, and NSE gives no price for it any more. */
  function symbolNow(d, sym) {
    var s = String(sym || '').toUpperCase(), m = closesOk(d) && d.renamed && typeof d.renamed === 'object' ? d.renamed : {};
    return Object.prototype.hasOwnProperty.call(m, s) && /^[A-Z0-9][A-Z0-9&_.\-]{0,19}$/.test(m[s]) ? m[s] : s;
  }
  function stockOf(d, sym) {
    var r = closesOk(d) && Object.prototype.hasOwnProperty.call(d.stocks, sym) ? d.stocks[sym] : null, p = r && r.p;
    if (!Array.isArray(p) || p.length < 2 || p.length % 2) return null;
    for (var i = 0; i < p.length; i += 2) if (!W.isDate(d.dates[p[i]]) || !isNum(p[i + 1]) || !(p[i + 1] > 0) || (i && (p[i] <= p[i - 2] || p[i + 1] >= p[i - 1]))) return null;
    return W.isDate(d.dates[r.f]) ? r : null;
  }
  // A row in the form of latest.json's watchlist, for the rules in wealth_core.js: price, splits, dividends - no rank, no gate, no
  // decision. A dividend goes in as the engine writes it for the 500 (G158; audit 1, P6-5): the read factor as CASH_EVENT_FACTOR, an
  // amount NSE's text does not give as UNADJUSTED_CASH_EVENT for UNREAD_DAYS (= the 20 sessions of model.json).
  // Last Audit 1, LA10-6: an event without a factor is no split whose new shares come into his file some days later. It is a jump nobody
  // can work out (a demerger, a rights issue, no answer of NSE): UNEXPLAINED_MOVE, which ends only when he has checked his cost.
  var UNREAD_DAYS = 28;
  function dividendFlags(r, asof) {
    return (Array.isArray(r.c) ? r.c : []).map(function (c) {
      if (!Array.isArray(c) || !W.isDate(c[0]) || c[0] > asof) return null;
      if (isNum(c[1]) && c[1] > 0 && c[1] <= 1) return 'CASH_EVENT_FACTOR ' + c[0] + ' DIVIDEND ' + c[1].toFixed(6);
      return W.daysBetween(c[0], asof) < UNREAD_DAYS ? 'UNADJUSTED_CASH_EVENT ' + c[0] + ' DIVIDEND' : null;
    }).filter(Boolean);
  }
  function outsideRow(d, sym, today) {
    var r = stockOf(d, sym);
    if (!r) return null;
    var n = r.p.length, asof = d.dates[r.p[n - 2]], events = r.e || [], known = function (e) { return isNum(e[1]) && e[1] > 0; };
    if (W.isDate(today) && (asof > today || W.daysBetween(asof, today) > MAX_PRICE_AGE_DAYS)) return null;
    return { symbol: sym, name: null, asof: asof, source: 'NSE closing prices (data/nse_closes.json)', rank: null, decision: 'OUTSIDE_LIST', reasons: [],
      flags: dividendFlags(r, asof).concat(events.filter(function (e) { return !known(e); }).map(function (e) { return 'UNEXPLAINED_MOVE ' + e[0]; })),
      components: { price: { close: r.p[n - 1] } }, outside_since: d.dates[r.f],
      corporate_actions: { checked_from: d.dates[r.f], checked_to: asof, events: events.filter(known).map(function (e) { return { ex_date: e[0], kind: 'SPLIT', factor: e[1] }; }) } };
  }
  // The highest close since the buying day, in the form of W.highestCloseSince. partial = bought before the first close in the file.
  function outsideHigh(d, sym, buy) {
    var r = stockOf(d, sym);
    if (!r || !W.isDate(buy)) return { value: null, reason: 'PRICE_HISTORY_NOT_AVAILABLE' };
    var last = d.dates[r.p[r.p.length - 2]], from = d.dates[r.f];
    for (var i = 0; i < r.p.length; i += 2) if (d.dates[r.p[i]] >= buy) return { value: r.p[i + 1], partial: buy < from, from: buy < from ? from : buy, to: last, source: 'nse_closes', peak_date: d.dates[r.p[i]] };
    return { value: null, reason: 'NO_CLOSES_SINCE_ENTRY' };
  }
  function navFresh(day, today) { return W.isDate(day) && day <= today && W.daysBetween(day, today) <= MAX_PRICE_AGE_DAYS; }
  function fundNav(d, code, today) {
    if (!fundsOk(d)) return null;
    if (!d._codes) { var by = {}; d.funds.forEach(function (f) { by[String(f[0])] = f; }); Object.defineProperty(d, '_codes', { value: by, enumerable: false }); }
    var f = d._codes[String(code)];
    if (!f || !isNum(f[4]) || !(f[4] > 0) || !W.isDate(f[5]) || (W.isDate(today) && !navFresh(f[5], today))) return null;
    return { scheme_code: String(f[0]), scheme_name: f[1], nav: f[4], nav_date: f[5], source: 'AMFI (data/fund_navs.json)' };
  }

  var api = { readXlsx: readXlsx, readGroww: readGroww, mergeHoldings: mergeHoldings, knownShares: knownShares, suggestSymbols: suggestSymbols, checkSymbol: checkSymbol, onlyOnOtherSheets: onlyOnOtherSheets, fundKey: fundKey, findFund: findFund,
    symbolNow: symbolNow, outsideRow: outsideRow, outsideHigh: outsideHigh, fundNav: fundNav, closesOk: closesOk, fundsOk: fundsOk, dayOrder: dayOrder, MAX_PRICE_AGE_DAYS: MAX_PRICE_AGE_DAYS };
  root.GrowwFiles = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
