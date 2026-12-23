/* help.js - the "i" help buttons and popover for MarketMind v4.
 * Every element with a data-term attribute gets an accessible "i" button that opens a dialog with
 * the glossary entry (website/data/glossary.json). Rules:
 *  - <option>: no button of its own (browsers cannot render one); its <select> carries one and
 *    the popover also explains the selected option.
 *  - table cells (<td>) carry the same data-term as their column header, whose "i" explains the
 *    whole column, so a 30-row table does not get 300 buttons.
 *  - form controls and buttons get the "i" right after them; everything else gets it inside.
 * Popover: role=dialog, focus moves in, Tab is trapped, Esc or the close button returns focus.
 * Tax/cost placeholders {tax:key} and {rule:key} are filled from latest.json data (never typed).
 */
(function () {
  'use strict';
  var H = { terms: {}, ready: false, ctx: { tax: null, rules: null, taxOrigin: null, today: null }, lastTrigger: null };
  var AFTER = { INPUT: 1, SELECT: 1, TEXTAREA: 1, BUTTON: 1, IMG: 1 };
  var pop, popBody, popTitle, popClose;

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }

  function fmtTax(key) {
    var tc = H.ctx.tax, e = tc && tc.values && tc.values[key];
    if (!e || e.value === null || e.value === undefined) return 'not available';
    var v = e.value, txt;
    if (typeof v === 'number') {
      if (/_inr$|_months$|_years$/.test(key)) txt = (key.slice(-4) === '_inr' ? 'Rs ' : '') + v.toLocaleString('en-IN') + (key.slice(-7) === '_months' ? ' months' : key.slice(-6) === '_years' ? ' years' : '');
      else txt = (Math.round(v * 100 * 1e6) / 1e6) + '%';
    } else if (typeof v === 'object') {
      txt = Object.keys(v).map(function (k) { var x = v[k]; return k + ' ' + (x < 1 ? (Math.round(x * 100 * 1e6) / 1e6) + '%' : 'Rs ' + x.toLocaleString('en-IN')); }).join(', ');
    } else txt = String(v);
    // AS-54: a rate past its end date says so (IST day, read when the popup opens), never the old value as if still valid
    var st = window.WealthCore.constantStatus(e, H.ctx.today ? H.ctx.today() : null);
    if (st.status === 'EXPIRED') txt = 'EXPIRED: ' + txt + (st.by === 'review_by' ? ' was due for a new check by ' : ' was valid until ') + (st.until || 'an earlier date') + ', the new value is not in the data yet';
    return txt + ' [' + (e.status || 'status ?') + ', from ' + (e.effective_from || '?') + (H.ctx.taxOrigin === 'SAMPLE' ? ', via the SAMPLE file' : '') + ']';
  }
  function fill(s) {
    return esc(s).replace(/\{tax:([a-z0-9_]+)\}/g, function (_, k) { var x = fmtTax(k); return '<b class="taxval' + (x.indexOf('EXPIRED') === 0 ? ' bad' : '') + '">' + esc(x) + '</b>'; })
      .replace(/\{rule:([a-z0-9_]+)\}/g, function (_, k) {
        var r = H.ctx.rules; return '<b>' + esc(r && r[k] !== undefined && r[k] !== null ? r[k] : 'not available') + '</b>';
      });
  }

  function entryHtml(key, compact) {
    var t = H.terms[key];
    if (!t) return '<p class="bad">No glossary entry for "' + esc(key) + '".</p>';
    var h = '<p class="plain">' + fill(t.plain) + '</p>';
    if (!compact) h += '<p>' + fill(t.definition) + '</p>';
    if (t.formula) h += '<p class="formula"><span class="lbl">Formula</span> <code>' + fill(t.formula) + '</code></p>';
    if (!compact) h += '<p class="example"><span class="lbl">Illustration only</span> ' + fill(t.example.replace(/^Illustration:\s*/, '')) + '</p>';
    if (!compact) h += '<p><span class="lbl">Why it matters</span> ' + fill(t.why) + '</p>';
    if (!compact && t.india) h += '<p><span class="lbl">India</span> ' + fill(t.india) + '</p>';
    return h;
  }

  function open(key, trigger) {
    var t = H.terms[key];
    H.lastTrigger = trigger || document.activeElement;
    popTitle.textContent = t ? t.title : key;
    var body = entryHtml(key, false);
    var sel = trigger && trigger.previousElementSibling && trigger.previousElementSibling.tagName === 'SELECT' ? trigger.previousElementSibling : null;
    if (!sel && trigger && trigger.closest && trigger.closest('label')) sel = trigger.closest('label').querySelector('select');
    if (sel) {
      var o = sel.options[sel.selectedIndex];
      if (o && o.dataset.term && H.terms[o.dataset.term]) body += '<hr><h4>Selected: ' + esc(H.terms[o.dataset.term].title) + '</h4>' + entryHtml(o.dataset.term, true);
      var others = Array.prototype.filter.call(sel.options, function (x) { return x.dataset.term && x !== o; });
      if (others.length) body += '<p class="hint">Other options: ' + others.map(function (x) { return esc(H.terms[x.dataset.term] ? H.terms[x.dataset.term].title : x.textContent); }).join(' · ') + '</p>';
    }
    if (t && t.learn) body += '<p><a class="learnlink" href="#/learn/' + esc(t.learn) + '">Learn more</a></p>';
    popBody.innerHTML = body;
    pop.hidden = false;
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    place(trigger);
    popClose.focus();
  }
  function close() {
    if (pop.hidden) return;
    pop.hidden = true;
    var t = H.lastTrigger;
    if (t && t.setAttribute) t.setAttribute('aria-expanded', 'false');
    if (t && t.focus && document.body.contains(t)) t.focus();
  }
  function place(trigger) {
    pop.classList.remove('anchored');
    pop.style.left = ''; pop.style.top = '';
    if (!trigger || window.innerWidth < 700) return;            // small screens: bottom sheet (CSS)
    var r = trigger.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.min(Math.max(8, r.left - 20), window.innerWidth - w - 8);
    var top = r.bottom + 8 + h > window.innerHeight ? Math.max(8, r.top - h - 8) : r.bottom + 8;
    pop.classList.add('anchored');
    pop.style.left = left + 'px'; pop.style.top = top + 'px';  // CSSOM, allowed by the CSP
  }
  function focusables() {
    return Array.prototype.filter.call(pop.querySelectorAll('a[href], button, input, select, [tabindex]:not([tabindex="-1"])'), function (e) { return !e.disabled && e.offsetParent !== null; });
  }

  // A form control inside a label.field whose text span carries the same data-term
  function labelSpan(ctrl) {
    var lab = ctrl.closest && ctrl.closest('label');
    var sp = lab && lab.querySelector('span[data-term]');
    return sp && sp.getAttribute('data-term') === ctrl.getAttribute('data-term') ? sp : null;
  }
  function makeButton(key) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'ibtn'; b.textContent = 'i';
    b.setAttribute('data-help-for', key);
    b.setAttribute('aria-haspopup', 'dialog');
    b.setAttribute('aria-expanded', 'false');
    b.setAttribute('aria-controls', 'helpPop');
    var t = H.terms[key];
    b.setAttribute('aria-label', 'What is ' + (t ? t.title : key) + '?');
    return b;
  }
  function decorate(rootEl) {
    var els = (rootEl || document).querySelectorAll('[data-term]:not([data-i-done])');
    Array.prototype.forEach.call(els, function (el) {
      el.setAttribute('data-i-done', '1');
      var key = el.getAttribute('data-term');
      if (el.tagName === 'OPTION' || el.tagName === 'TD' || el.hasAttribute('data-noi')) return;
      if (AFTER[el.tagName] && labelSpan(el)) return;   // the label's own text already carries this i
      var b = makeButton(key);
      var sum = el.closest && el.closest('summary');
      if (sum) {   // OH-4 B (axe nested-interactive): a <summary> is itself a control, so its "i" sits first inside the opened panel, not in it
        if (sum.nextElementSibling && sum.nextElementSibling.classList.contains('ibtn')) return;
        b.classList.add('ibtn-sum');
        sum.insertAdjacentElement('afterend', b);
        return;
      }
      if (AFTER[el.tagName]) el.insertAdjacentElement('afterend', b); else el.appendChild(b);
    });
  }

  function init() {
    pop = document.getElementById('helpPop'); popBody = document.getElementById('helpPopBody');
    popTitle = document.getElementById('helpPopTitle'); popClose = document.getElementById('helpPopClose');
    popClose.addEventListener('click', close);
    document.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('.ibtn');
      if (b) { e.preventDefault(); e.stopPropagation(); open(b.getAttribute('data-help-for'), b); return; }
      if (!pop.hidden && !pop.contains(e.target)) close();
      if (e.target.closest && e.target.closest('.learnlink')) close();
    });
    pop.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (e.key !== 'Tab') return;
      var f = focusables(); if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    new MutationObserver(function () { if (H.ready) decorate(document); }).observe(document.body, { childList: true, subtree: true });
    return fetch('data/glossary.json', { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (g) { if (!g || !g.terms) throw new Error('glossary.json has no terms'); H.terms = g.terms; H.ready = true; decorate(document); })
      .catch(function (err) { H.error = String(err); });
  }

  window.MMHelp = {
    init: init, open: open, close: close, decorate: decorate, entryHtml: entryHtml,
    setContext: function (tax, rules, taxOrigin, today) { H.ctx.tax = tax; H.ctx.rules = rules; H.ctx.taxOrigin = taxOrigin; H.ctx.today = today; },
    terms: function () { return H.terms; }, error: function () { return H.error || null; }, isOpen: function () { return !pop.hidden; }
  };
})();
