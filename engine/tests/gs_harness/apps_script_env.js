// Node stand-ins for the Apps Script services used by tools/apps_script/gemini_reader.gs and health_summary.gs (HS-1) (Check 2: AR-N37, AR-N41,
// AR-N42). Used by engine/tests/test_gemini_reader_script.py to run readerTick / readBlock_ / splitPdf_ /
// stopTimer_ in a node vm: an in-memory Drive, a fake Gemini, GitHub and CDN behind UrlFetchApp, Script Properties,
// triggers and a fixed IST clock. SYNTHETIC only: no network, no key, no newspaper text.
'use strict';
const vm = require('vm');
const crypto = require('crypto');

const FOLDER_ID = 'FOLDER_TEST';
const GEMINI = 'https://generativelanguage.googleapis.com';

function response(code, body, headers, bytes) {
  const text = body === undefined || body === null ? '' : (typeof body === 'string' ? body : JSON.stringify(body));
  return {
    getResponseCode: () => code,
    getContentText: () => text,
    getAllHeaders: () => headers || {},
    getContent: () => bytes || Array.from(Buffer.from(text, 'utf8'))
  };
}

function iterator(list) {
  let i = 0;
  return { hasNext: () => i < list.length, next: () => list[i++] };
}

// opts: date, hhmm, props, totalPages (default answer: every file has this many pages), gemini(n, info) -> null
// (use the default answer) or {code, body}, pdfLib(url) -> response, drive(url, options) -> response,
// github(env, options) -> response (default 204), holidays(url) -> response (default 404: the built-in list is used).
function makeEnv(opts) {
  opts = opts || {};
  const env = {
    clock: { date: opts.date || '2026-12-16', hhmm: opts.hhmm || '09:45', dow: opts.dow || '3' },
    props: Object.assign({ GEMINI_API_KEY: 'SYNTHETIC-NOT-A-KEY', GEMINI_MODEL: 'synthetic-model',
                           GEMINI_BACKUP_MODEL: 'none',      // one model unless a test sets or deletes it (D171)
                           GEMINI_MORE_MODELS: 'none',       // the models after the second one (D261)
                           RED_FLAG_LOOK: 'no',              // no second look for red flags unless a test deletes it (G348)
                           DRIVE_FOLDER_ID: FOLDER_ID }, opts.props || {}),
    files: {}, folders: {}, triggers: [], fetches: [], generateCalls: [], logs: [], locks: 0, nextId: 1, mails: [],
    totalPages: opts.totalPages || 36, uploads: 0
  };
  const newId = (p) => p + '_' + (env.nextId++);

  // AS-76: a file added with its upload time {date, hhmm} keeps it; any other file counts as uploaded now
  const driveDate = (rec) => Object.assign(new Date(), { ist: rec.uploaded || null });
  function fileObj(rec) {
    return {
      getId: () => rec.id, getName: () => rec.name, getSize: () => rec.size,
      getDateCreated: () => driveDate(rec), getLastUpdated: () => driveDate(rec),
      getBlob: () => ({ getDataAsString: () => rec.content, getBytes: () => [] }),
      setContent: (c) => { rec.content = String(c); rec.size = rec.content.length; return fileObj(rec); },
      setTrashed: (t) => { rec.trashed = !!t; }, isTrashed: () => !!rec.trashed,
      setSharing: (a, p) => { rec.sharing = [a, p]; }
    };
  }
  function folderObj(f) {
    const mine = () => Object.values(env.files).filter((r) => r.parent === f.id && !r.trashed);
    return {
      getId: () => f.id, getName: () => f.name,
      getFilesByName: (n) => iterator(mine().filter((r) => r.name === n).map(fileObj)),
      getFilesByType: (m) => iterator(mine().filter((r) => r.mime === m).map(fileObj)),
      getFoldersByName: (n) => iterator(Object.values(env.folders).filter((x) => x.parent === f.id && x.name === n).map(folderObj)),
      createFolder: (n) => { const x = { id: newId('DIR'), name: n, parent: f.id }; env.folders[x.id] = x; return folderObj(x); },
      createFile: (a, content, mime) => {
        const r = (typeof a === 'string')
          ? { id: newId('F'), name: a, content: String(content), mime: mime, parent: f.id }
          : { id: newId('F'), name: a.name, content: '', mime: a.mime, parent: f.id, size: (a.bytes || []).length };
        if (r.size === undefined) r.size = r.content.length;
        env.files[r.id] = r;
        return fileObj(r);
      }
    };
  }
  env.folders[FOLDER_ID] = { id: FOLDER_ID, name: 'SYNTHETIC folder', parent: null };

  env.addPdf = function (name, size, uploaded) {
    const r = { id: newId('PDF'), name: name, content: '%PDF-synthetic', mime: 'application/pdf', parent: FOLDER_ID,
                size: size || 1000000, uploaded: uploaded };
    env.files[r.id] = r;
    return r.id;
  };
  // BR-1: a file that is no PDF (the hand answer: a text file or a Google Doc), put straight into the folder
  env.addFile = function (name, content, mime, uploaded) {
    const r = { id: newId('H'), name: name, content: String(content), mime: mime || 'text/plain', parent: FOLDER_ID, size: String(content).length, uploaded: uploaded };
    env.files[r.id] = r;
    return r.id;
  };
  env.fileByName = (n) => Object.values(env.files).find((r) => r.name === n);
  env.summary = () => { const r = env.fileByName('gemini_summary_' + env.clock.date + '.json'); return r ? JSON.parse(r.content) : null; };
  env.readerTriggers = () => env.triggers.filter((t) => t.handler === 'readerTick').length;

  function defaultAnswer(prompt) {
    const m = /from page (\d+) to page (\d+)/.exec(prompt);
    const first = Number(m[1]), last = Math.min(Number(m[2]), env.totalPages);
    const ans = { total_pages: env.totalPages, edition_date: env.clock.date, page_notes: [], market_views: [], views: [], stock_calls: [],
                  company_news: [], red_flags: [], macro_figures: [] };
    for (let p = first; p <= last; p++) ans.page_notes.push({ page: p, status: 'READ' });
    // a block that was read carries at least one fact (05-2)
    if (first <= last) ans.macro_figures.push({ page: first, name: 'SYNTHETIC', value_text: '1', unit_text: null, period_text: null, summary: null });
    return ans;
  }
  env.defaultAnswer = defaultAnswer;
  env.answer = (ans, finish) => ({ code: 200, body: { candidates: [{ content: { parts: [{ text: JSON.stringify(ans) }] },
                                                                      finishReason: finish || 'STOP' }] } });

  const UrlFetchApp = {
    fetch: function (url, o) {
      o = o || {};
      env.fetches.push(url);
      if (url.indexOf(GEMINI + '/upload/v1beta/files') === 0) {
        if (opts.upload) { const u = opts.upload(env); if (u) return u; }
        return response(200, '{}', { 'X-Goog-Upload-URL': 'https://upload.test/session' + env.fetches.length });
      }
      if (url.indexOf('https://upload.test/') === 0) {
        env.uploads += 1;
        return response(200, { file: { name: 'files/syn' + env.uploads, uri: 'https://gemini.test/files/syn' + env.uploads,
                                       state: 'ACTIVE' } });
      }
      if (url.indexOf(':generateContent') > 0) {
        const payload = JSON.parse(o.payload);
        const parts = payload.contents[0].parts, prompt = parts[parts.length - 1].text;     // HS-1 sends text only, the reader a PDF and text
        const saved = env.summary();
        const info = { model: decodeURIComponent(url.split('/models/')[1].split(':')[0]), prompt: prompt, parts: parts.length, savedRequestsUsed: saved ? saved.requests_used : null, recheck: /^You check the prices/.test(prompt),
                       flagLook: /^You look for red flags/.test(prompt), at: env.clock.hhmm };
        env.generateCalls.push(info);
        const r = (opts.gemini && opts.gemini(env.generateCalls.length, info, env)) || env.answer(info.recheck ? { calls: [] } : info.flagLook ? { red_flags: [] } : defaultAnswer(prompt));
        return response(r.code, r.body);
      }
      if (url.indexOf(GEMINI + '/v1beta/files/') === 0) return response(200, { state: 'ACTIVE' });
      if (url.indexOf('https://api.github.com/') === 0) return opts.github ? opts.github(env, o) : response(204, '');
      // D215: the switch of day_times.json. Without opts.dayTimes the scripts run on the OLD set, so every older test also
      // proves the way back; the tests of the early set say opts.dayTimes = 'early' (or a function: any answer)
      if (/\/day_times\.json$/.test(url)) {
        if (typeof opts.dayTimes === 'function') return opts.dayTimes(url);
        const doc = JSON.parse(require('fs').readFileSync(require('path').join(__dirname, '../../../website/data/day_times.json'), 'utf8'));
        doc.active = opts.dayTimes || 'old';
        return response(200, JSON.stringify(doc));
      }
      if (url.indexOf('https://raw.githubusercontent.com/') === 0) return opts.holidays ? opts.holidays(url) : response(404, 'Not Found');
      if (url.indexOf('https://cdn.jsdelivr.net/') === 0) return opts.pdfLib ? opts.pdfLib(url) : response(404, 'Not Found');
      if (url.indexOf('https://www.googleapis.com/drive/') === 0) return opts.drive ? opts.drive(url, o) : response(403, 'Forbidden');
      throw new Error('harness: unexpected fetch ' + url);
    }
  };

  function triggerBuilder(handler) {
    const t = { handler: handler };
    const b = {
      timeBased: () => b, everyMinutes: (n) => { t.every = n; return b; }, atHour: (h) => { t.hour = h; return b; },
      nearMinute: (m) => { t.minute = m; return b; }, after: (ms) => { t.after = ms; return b; }, at: (d) => { t.at = d.toISOString(); return b; },
      everyDays: () => b, inTimezone: () => b, create: () => { env.triggers.push(t); return t; }
    };
    return b;
  }

  env.globals = {
    console: console,
    Logger: { log: (x) => { env.logs.push(String(x)); } },
    MimeType: { PDF: 'application/pdf' },
    PropertiesService: { getScriptProperties: () => ({ getProperty: (k) => (k in env.props ? String(env.props[k]) : null),
                                                     setProperty: (k, v) => { env.props[k] = String(v); } }) },
    MailApp: { sendEmail: (to, subject, body) => { env.mails.push({ to: to, subject: subject, body: body }); } },
    Session: { getEffectiveUser: () => ({ getEmail: () => 'owner@example.invalid' }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => { env.locks += 1; } }) },
    ScriptApp: {
      getProjectTriggers: () => env.triggers.map((t) => ({ getHandlerFunction: () => t.handler, _t: t })),
      deleteTrigger: (x) => { env.triggers = env.triggers.filter((t) => t !== x._t); },
      newTrigger: triggerBuilder,
      getOAuthToken: () => 'SYNTHETIC-OAUTH'
    },
    DriveApp: {
      Access: { ANYONE_WITH_LINK: 'ANYONE_WITH_LINK' }, Permission: { VIEW: 'VIEW' },
      getFolderById: (id) => { if (!env.folders[id]) throw new Error('no folder ' + id); return folderObj(env.folders[id]); },
      getFileById: (id) => { if (!env.files[id]) throw new Error('no file ' + id); return fileObj(env.files[id]); }
    },
    UrlFetchApp: UrlFetchApp,
    Utilities: {
      DigestAlgorithm: { SHA_256: 'SHA_256' },
      formatDate: (d, tz, pat) => {
        const c = (d && d.ist) || env.clock;
        if (pat === 'HH:mm') return c.hhmm;
        if (pat === 'yyyy-MM-dd') return c.date;
        if (pat === 'u') return env.clock.dow;
        return env.clock.date + ' ' + env.clock.hhmm + ':00';
      },
      sleep: () => {},
      computeDigest: (alg, bytes) => Array.from(crypto.createHash('sha256').update(Buffer.from(bytes.map((b) => b & 255))).digest())
        .map((b) => (b > 127 ? b - 256 : b)),
      newBlob: (bytes, mime, name) => ({ bytes: bytes, mime: mime, name: name })
    }
  };
  return env;
}

// Loads the script into a fresh vm context with env's globals. -> the context (script functions are its properties).
function load(gsText, env) {
  const ctx = Object.assign({}, env.globals);
  vm.createContext(ctx);
  vm.runInContext(gsText, ctx);
  if (typeof ctx.setTimes_ === 'function') { ctx.setTimes_(); env.fetches.length = 0; }      // tests call inner functions too
  return ctx;
}

module.exports = { makeEnv: makeEnv, load: load, response: response, FOLDER_ID: FOLDER_ID };
