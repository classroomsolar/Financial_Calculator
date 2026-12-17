/* tools.js - calculators kept from MarketMind v3 (requirement V010: continue, do not restart):
 * position sizing, dated XIRR and the OHLCV indicator analyser. Logic is the v3 code, moved out
 * of inline <script> so the page can run under a strict CSP. Everything stays in this tab.
 */
(function () {
  'use strict';
  function el(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function inr(x, d) { d = d === undefined ? 2 : d; return 'Rs ' + Number(x).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function num(x, d) { return Number(x).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function val(id) { var e = el(id); return e.value.trim() === '' ? NaN : Number(e.value); }

  /* ---- position sizing (v3) ---- */
  function size() {
    var cash = val('szCash'), reserve = val('szReserve'), entry = val('szEntry'), exit = val('szExit'), cap = val('szCap'), risk = val('szRisk');
    var box = el('szResult');
    if (![cash, reserve, entry, exit, cap, risk].every(isFinite) || cash < 0 || reserve < 0 || entry <= 0 || exit < 0 || exit >= entry || cap <= 0 || cap > 100 || risk <= 0 || risk > 100) {
      box.textContent = 'WAIT - enter a capital amount, a reserve, an entry price above the exit price and sensible percentages.'; return;
    }
    var free = Math.max(0, cash - reserve);
    var q = Math.max(0, Math.floor(Math.min(free / entry, free * cap / 100 / entry, free * risk / 100 / (entry - exit))));
    box.innerHTML = '<b>' + num(q, 0) + ' shares (candidate)</b>' +
      '<div class="statline"><span>Cash after reserve</span><b>' + inr(free) + '</b></div>' +
      '<div class="statline"><span>Amount at entry</span><b>' + inr(q * entry) + '</b></div>' +
      '<div class="statline"><span>Loss if the exit price is hit</span><b>' + inr(q * (entry - exit)) + '</b></div>' +
      '<div class="statline"><span>Loss if it gaps 15% past the exit (illustration)</span><b>' + inr(q * (entry - 0.85 * exit)) + '</b></div>' +
      '<small>q = floor(min(' + num(free, 0) + '/' + entry + ', ' + num(free, 0) + ' x ' + cap + '%/' + entry + ', ' + num(free, 0) + ' x ' + risk + '%/(' + entry + ' - ' + exit + '))). An exit price is not a guaranteed fill. Not an order or a recommendation.</small>';
  }

  /* ---- XIRR (v3) ---- */
  var flowCount = 0;
  function addFlow() {
    if (flowCount >= 35) return;
    flowCount++;
    var div = document.createElement('div');
    div.className = 'flowrow';
    div.innerHTML = '<input type="date" class="input flowDate" data-term="xirr_flow_date" aria-label="Cash flow date"><input type="number" step="0.01" class="input flowValue" data-term="xirr_flow_amount" placeholder="Signed Rs amount" aria-label="Signed cash flow amount"><button type="button" class="iconbtn removeFlow" aria-label="Remove row">&#10005;</button>';
    div.querySelector('.removeFlow').addEventListener('click', function () { div.remove(); flowCount--; });
    el('flowRows').appendChild(div);
  }
  function xirr(flows) {
    var cash = flows.map(function (x) { return x.amount; }), start = Math.min.apply(null, flows.map(function (x) { return x.date; }));
    if (!cash.some(function (x) { return x < 0; }) || !cash.some(function (x) { return x > 0; })) return NaN;
    function f(rate) { return flows.reduce(function (s, x) { return s + x.amount / Math.pow(1 + rate, (x.date - start) / 86400000 / 365); }, 0); }
    var lo = -0.999999, hi = 0.3, count = 0;
    if (!isFinite(f(lo))) return NaN;
    while (f(lo) * f(hi) > 0 && count++ < 90) { hi = hi * 2 + 0.01; if (hi > 1e10) break; }
    if (f(lo) * f(hi) > 0) return NaN;
    for (var i = 0; i < 220; i++) { var mid = (lo + hi) / 2; if (f(lo) * f(mid) > 0) lo = mid; else hi = mid; }
    var r = (lo + hi) / 2;
    return isFinite(r) ? r : NaN;
  }
  function calcXirr() {
    var items = Array.prototype.map.call(document.querySelectorAll('.flowrow'), function (r) { return { date: r.querySelector('.flowDate').value, amount: r.querySelector('.flowValue').value }; });
    var out = el('xirrResult');
    if (items.some(function (x) { return !x.date || x.amount.trim() === '' || !isFinite(Number(x.amount)); })) { out.textContent = 'Add a date and a signed amount to every row, or remove empty rows.'; return; }
    var tx = items.map(function (x) { return { date: Date.parse(x.date + 'T00:00:00Z'), amount: Number(x.amount) }; });
    if (new Set(tx.map(function (x) { return x.date; })).size < 2) { out.textContent = 'Use flows on at least two different dates.'; return; }
    var r = xirr(tx);
    out.innerHTML = isFinite(r) ? '<b>' + (r * 100).toFixed(2) + '% a year (XIRR)</b><div class="mini">From ' + tx.length + ' dated flows you entered. Include today\'s value as the last positive flow.</div>' : 'No sensible XIRR from these flows. Check signs, dates and the final value.';
  }

  /* ---- indicator analyser (v3) ---- */
  function parseCSV(text) {
    var lines = text.replace(/^﻿/, '').replace(/\r/g, '').split('\n').filter(function (x) { return x.trim(); });
    if (lines.length < 2) return [];
    function parse(l) { var out = [], cur = '', q = false; for (var i = 0; i < l.length; i++) { var k = l[i]; if (k === '"') { if (q && l[i + 1] === '"') { cur += '"'; i++; } else q = !q; } else if (k === ',' && !q) { out.push(cur.trim()); cur = ''; } else cur += k; } out.push(cur.trim()); return out; }
    var cols = parse(lines[0]).map(function (x) { return x.toLowerCase().replace(/[ _-]/g, ''); });
    var keys = ['date', 'open', 'high', 'low', 'close', 'volume'], ids = keys.map(function (x) { return cols.indexOf(x); });
    if (ids.some(function (x) { return x < 0; })) throw Error('Required columns: Date, Open, High, Low, Close, Volume');
    return lines.slice(1).map(function (line) { var arr = parse(line), o = {}; keys.forEach(function (k, i) { o[k] = arr[ids[i]]; }); o.ts = Date.parse(o.date + 'T00:00:00Z'); keys.slice(1).forEach(function (k) { o[k] = Number(o[k]); }); return o; });
  }
  function sma(a, n) { if (a.length < n) return NaN; return a.slice(-n).reduce(function (x, y) { return x + y; }, 0) / n; }
  function ema(a, n) { if (a.length < n) return NaN; var s = a.slice(0, n).reduce(function (x, y) { return x + y; }, 0) / n; for (var i = n; i < a.length; i++) s = a[i] * (2 / (n + 1)) + s * (1 - 2 / (n + 1)); return s; }
  function rsi(a, n) { n = n || 14; if (a.length <= n) return NaN; var up = 0, dn = 0; for (var i = 1; i <= n; i++) { var ch = a[i] - a[i - 1]; up += Math.max(0, ch); dn += Math.max(0, -ch); } up /= n; dn /= n; for (i = n + 1; i < a.length; i++) { ch = a[i] - a[i - 1]; up = (up * (n - 1) + Math.max(0, ch)) / n; dn = (dn * (n - 1) + Math.max(0, -ch)) / n; } return dn === 0 ? 100 : 100 - 100 / (1 + up / dn); }
  function atr(rows, n) { n = n || 14; if (rows.length <= n) return NaN; var trs = []; for (var i = 1; i < rows.length; i++) { var c = rows[i], p = rows[i - 1]; trs.push(Math.max(c.high - c.low, Math.abs(c.high - p.close), Math.abs(c.low - p.close))); } var av = sma(trs.slice(0, n), n); for (i = n; i < trs.length; i++) av = (av * (n - 1) + trs[i]) / n; return av; }
  function analyse() {
    var inp = el('ohlcvFile'), out = el('indicatorResult');
    if (!inp.files.length) { out.textContent = 'Choose a CSV first.'; return; }
    var file = inp.files[0];
    if (file.size > 8e6) { out.textContent = 'DATA REJECTED - the CSV is larger than 8 MB.'; return; }
    var rd = new FileReader();
    rd.onload = function () {
      try {
        var dat = parseCSV(String(rd.result));
        if (dat.length < 200) throw Error('At least 200 rows are needed for the 200-day average.');
        for (var i = 0; i < dat.length; i++) {
          var x = dat[i];
          if (!isFinite(x.ts) || ![x.open, x.high, x.low, x.close, x.volume].every(isFinite) || x.low <= 0 || x.low > Math.min(x.open, x.close) || x.high < Math.max(x.open, x.close) || x.high < x.low || x.volume < 0) throw Error('Invalid OHLCV on row ' + (i + 2) + '.');
          if (i && x.ts <= dat[i - 1].ts) throw Error('Dates must be unique and increasing.');
        }
        var closes = dat.map(function (x) { return x.close; }), last = dat[dat.length - 1];
        var items = [['Rows', num(dat.length, 0)], ['As of', esc(last.date)], ['Last close', inr(last.close)], ['50-day average', inr(sma(closes, 50))],
          ['200-day average', inr(sma(closes, 200))], ['RSI (14)', num(rsi(closes), 2)], ['MACD 12-26', inr(ema(closes, 12) - ema(closes, 26))], ['ATR (14)', inr(atr(dat))]];
        out.innerHTML = '<b>Indicators calculated</b><div class="statusgrid">' + items.map(function (p) { return '<div class="statusitem"><span>' + p[0] + '</span><b>' + p[1] + '</b></div>'; }).join('') +
          '</div><div class="mini">USER-PROVIDED / UNVERIFIED data: exchange origin, corporate actions and dividends not checked. Not a backtest or a BUY signal.</div>';
      } catch (err) { out.textContent = 'DATA REJECTED - ' + err.message; }
    };
    rd.readAsText(file);
  }

  function init() {
    el('sizeButton').addEventListener('click', size);
    addFlow(); addFlow();
    el('addFlow').addEventListener('click', addFlow);
    el('calcXirr').addEventListener('click', calcXirr);
    el('analyzeFile').addEventListener('click', analyse);
  }
  window.MMTools = { init: init, xirr: xirr };
})();
