// MarketMind outside timer (batch O, D41; real file since plan item OH-2, G108). Google Apps Script in Jay's own
// Google account, Apps Script project "MarketMind timer". GitHub NEVER runs this file: it lives in the repo only so it
// is reviewed and tested (engine/tests/test_batch_o_timer.py, test_audit_b_f2_ops.py). Jay pastes it into the project.
//
// What it does. GitHub's own cron is often hours late, so this timer starts each slot first. Its timer functions only
// ask GitHub to START a workflow (workflow_dispatch with input trigger=timer); the workflows' own gates decide whether
// there is work (NSE holiday, session already published, run already done, late slot), so NSE holidays need no list
// here. GitHub's crons stay as the fallback; they often come hours late. All times IST (Asia/Kolkata).
//
//   function        IST (Apps Script window)       workflow            inputs
//   marketDataMain  19:05 Mon-Fri (18:50-19:20)    market_data.yml     trigger=timer
//   marketDataRetry 22:05 Mon-Fri (21:50-22:20)    market_data.yml     trigger=timer
//   morningBackup   10:45 Mon-Fri (10:30-11:00)    daily_run.yml       mode=morning, trigger=timer
//   morningWatch    11:20 Mon-Fri (11:05-11:35)    reads GitHub's run list; e-mails Jay and starts daily_run.yml once more
//                                                  only when no morning run succeeded today (08-8)
//   weeklySaturday  09:05 Saturday (08:50-09:20)   daily_run.yml       mode=weekly, trigger=timer
//   healthCheck     11:45 Mon-Fri (11:30-12:00)    health_check.yml    trigger=timer, slot=daily (G085)
//   readerAlert     10:15 Mon-Fri (10:00-10:30): sets ONE one-off trigger readerAlertFire for 10:31 IST (or
//                   dispatches at once if it already is 10:31 or later); readerAlertFire deletes itself, then:
//                                                  health_check.yml    trigger=timer, slot=reader_1030 (G008, D64: red
//                                                  when today's newspaper facts line is missing - from either reader)
//   filingsNight    21:30 Mon-Fri (21:15-21:45)    filings_fetch.yml   trigger=timer (these two never wait for the
//   filingsLate     23:15 every day (23:00-23:30)  filings_fetch.yml   trigger=timer  price job and run before midnight,
//                                                  when NSE's feed drops the day's filings; Saturday and Sunday filings
//                                                  too). With the morning run's own fetch that is three fetches a weekday
//                                                  (Jay, 22 Dec 2026, D159)
// nearMinute is plus or minus 15 minutes, so the 10:30 check uses a one-off trigger made each weekday morning (exact
// time), not a 5-minute trigger: Google's daily trigger-runtime quota (about 90 minutes) is per USER, and the
// Gemini reader may use up to about 70 of it (D99 (9)). A per-date flag: the alert is dispatched at most once a day.
// That is 9 triggers in this project (Google's limit: 20 per user per script), plus the one-off readerAlertFire that
// exists only on a weekday between about 10:00 and 10:31.
//
// A dispatch GitHub accepts answers HTTP 200 or 204 (GitHub's REST docs, read 12 Dec 2026, give 200 with the run id; 204 is the older
// answer; G118). Any
// other answer (401 = the token expired or is wrong; 403 / 404 = the token lacks Actions: write; 422 = a bad input)
// is logged (a short fault - no answer, 429, 5xx - is tried 3 times first) and e-mails Jay ONCE a day, to the Google account that owns this script (G135). The GitHub token is read
// from Script Properties (key GH_TOKEN), never written in this code.
//
// SETUP, first time (Jay does steps 1 and 4 himself; Claude never sees the token):
// 1. Token. GitHub -> your photo -> Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens ->
//    Generate new token. Name "MarketMind timer"; Resource owner classroomsolar; Expiration: the longest your account
//    allows (when it expires the timer gets HTTP 401 and e-mails you; GitHub's own crons still try, often late); Repository
//    access: Only select repositories -> financial_calculator; Permissions -> Repository permissions -> Actions:
//    Read and write (Metadata: Read-only is added by GitHub; nothing else). Generate and copy it.
// 2. Project. https://script.google.com -> New project -> name it "MarketMind timer". Project Settings (gear): Time
//    zone "(GMT+05:30) India Standard Time" (Asia/Kolkata).
// 3. Code. Editor -> replace everything in Code.gs with this whole file -> Save.
// 4. Token into Script Properties only. Project Settings -> Script Properties -> Add script property: Property
//    GH_TOKEN, Value = the token -> Save. Never paste the token anywhere else (not in the code, chat, a file or the
//    repo). If it is ever exposed: delete it on GitHub's token page and make a new one.
// 5. Approve once. Editor -> choose checkSetup -> Run -> Google asks to allow "connect to an external service", "send
//    email as you" and "allow this application to run when you are not present" -> approve with your own account.
//    The log must say HTTP 200.
// 6. Install. Choose install -> Run. The Triggers page (clock icon) shows 9 triggers (a 10th, readerAlertFire,
//    appears only on a weekday between about 10:00 and 10:31 and deletes itself).
// 7. Check. The next weekday: the Executions page shows "-> HTTP 200" (or 204) lines; GitHub Actions shows runs named
//    "... trigger timer ..." (market-data, daily-run, health-check, filings-fetch) and, about 20 minutes later, the
//    cron runs that skipped. The health record on branch daily-log lists every slot under checks.timer_slots.
//
// RE-PASTE (already installed; the token in Script Properties stays as it is), about 5 minutes:
//    a. Open https://script.google.com -> the project "MarketMind timer" (NOT the Gemini reader project - a different
//       Apps Script project with its own triggers, which this script never touches).
//    b. Left side: Editor (< >) -> Code.gs -> click in the code, Ctrl+A, Delete -> paste this whole file -> Save (Ctrl+S).
//    c. Top bar: choose checkSetup in the function list -> Run. If Google asks: Review permissions -> your account ->
//       Allow. The Execution log must say "HTTP 200".
//       (The old filingsEvening trigger goes by itself in step d.)
//    d. Top bar: choose install -> Run. The log must say "installed 9 triggers (9 expected)".
//    e. Left side: Triggers (clock) -> exactly these 9: marketDataMain, marketDataRetry, morningBackup, morningWatch,
//       weeklySaturday, healthCheck, readerAlert, filingsNight, filingsLate.
// To stop the timer: delete its triggers (or the project); GitHub's crons keep running on their own.
//
// Step R.1 probe (run once, by hand): choose probeNseFilingsRss -> Run, then probeNseSurveillanceLists -> Run, open
// the Execution log and paste the lines (name, HTTP code, bytes, lastBuildDate - no token is ever in them) to Claude.
// Both are read-only: no trigger, no GitHub call, nothing stored.
var API = 'https://api.github.com/repos/classroomsolar/financial_calculator/actions/workflows/';
var TZ = 'Asia/Kolkata';
// The handlers of THIS script; install() deletes only triggers that run one of them, or an old one of this script.
var HANDLERS = ['marketDataMain', 'marketDataRetry', 'morningBackup', 'morningWatch', 'weeklySaturday', 'healthCheck', 'readerAlert', 'filingsNight', 'filingsLate', 'readerAlertFire'];
var OLD_HANDLERS = ['filingsEvening'];   // the 19:40 fetch of an earlier version (gone since D159): install() removes it too

// Today's date in IST (yyyy-MM-dd) and the minutes since IST midnight.
function today_() { return Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd'); }
function secondsIst_() { return Number(Utilities.formatDate(new Date(), TZ, 's')); }
function minutesIst_() { return Number(Utilities.formatDate(new Date(), TZ, 'H')) * 60 + Number(Utilities.formatDate(new Date(), TZ, 'm')); }

// G135: one e-mail a day at most for each `flag`, to the owner of this script (no address is written here). The day is
// marked only AFTER the mail went out, so a mail that failed does not silence the rest of the day (08-10).
function mailOnceA_(flag, subject, body) {
  var props = PropertiesService.getScriptProperties();
  var day = today_();
  if (props.getProperty(flag) === day) { Logger.log('already e-mailed today: ' + subject); return; }
  MailApp.sendEmail(Session.getEffectiveUser().getEmail(), subject, body);
  props.setProperty(flag, day);
}

function mailOnce_(workflow, code, why) {
  mailOnceA_('TIMER_MAIL_DAY', 'MarketMind timer: ' + workflow + ' not started (code ' + code + ')',
    'The outside timer asked GitHub to start ' + workflow + ' and got code ' + code + ' (' + why + ').\n' +
    '401 = the GitHub token expired or is wrong: make a new token and replace GH_TOKEN in Script Properties.\n' +
    '403 / 404 = the token lacks Actions: Read and write on financial_calculator. 422 = a bad input.\n' +
    'GitHub\'s own crons still try, often hours late. Later failures today are only in the Executions log.');
}

// 3 tries, 5 seconds apart, for a short GitHub fault (no answer, HTTP 429 or 5xx); any other answer is final at once.
function fetchRetry_(url, options) {
  var last = null;
  for (var i = 1; i <= 3; i++) {
    if (i > 1) { Utilities.sleep(5000); }
    try {
      var res = UrlFetchApp.fetch(url, options);
      last = { code: res.getResponseCode(), res: res, why: 'not accepted' };
      if (last.code !== 429 && last.code < 500) { return last; }
    } catch (e) {
      last = { code: 'exception', res: null, why: String(e) };      // Q1b audit M6: DNS, timeout or quota
    }
    Logger.log('try ' + i + ' of 3: ' + last.code + ' ' + last.why);
  }
  return last;
}

function headers_(token) {
  return { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' };
}

// Returns true when GitHub accepted the dispatch (HTTP 200 or 204, G118), false otherwise.
function dispatch_(workflow, inputs) {
  var token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { Logger.log('GH_TOKEN is not set in Script Properties: nothing sent'); mailOnce_(workflow, 'no token', 'GH_TOKEN is not set in Script Properties'); return false; }
  var got = fetchRetry_(API + workflow + '/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true, headers: headers_(token),
    payload: JSON.stringify({ ref: 'main', inputs: inputs })
  });
  var code = got.code;
  // HTTP 200 or 204: GitHub accepted the request; 401: token expired or wrong; 403/404: token lacks Actions: write
  Logger.log(workflow + ' ' + JSON.stringify(inputs) + ' -> HTTP ' + code);
  if (code === 200 || code === 204) { return true; }
  mailOnce_(workflow, code, code === 401 ? 'token expired or wrong' : got.why);
  return false;
}

// Day of the week in IST: 1 = Monday ... 6 = Saturday, 0 = Sunday.
function istDay_() { return Number(Utilities.formatDate(new Date(), TZ, 'u')) % 7; }
function isWeekday_() { var day = istDay_(); return day >= 1 && day <= 5; }

function marketDataMain() { var day = istDay_(); if (day >= 1 && day <= 5) dispatch_('market_data.yml', { trigger: 'timer' }); }
function marketDataRetry() { var day = istDay_(); if (day >= 1 && day <= 5) dispatch_('market_data.yml', { trigger: 'timer' }); }
function morningBackup() { var day = istDay_(); if (day >= 1 && day <= 5) dispatch_('daily_run.yml', { mode: 'morning', trigger: 'timer' }); }

// 08-8: GitHub mails a failed run only to the account that started it, and since GR-4 its own bot starts the morning run
// and the retry. So once a weekday, about 11:20, this asks GitHub for today's morning runs. One succeeded, or one is
// still building and none failed: nothing to do. Otherwise it e-mails Jay (once a day, its own flag) and starts the
// morning run once more; the workflow's gate skips that run when a list came out meanwhile.
function morningWatch() {
  if (!isWeekday_()) return;
  var token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { mailOnce_('daily_run.yml', 'no token', 'GH_TOKEN is not set in Script Properties'); return; }
  var got = fetchRetry_(API + 'daily_run.yml/runs?per_page=100&created=' + encodeURIComponent('>=' + today_()),
                        { muteHttpExceptions: true, headers: headers_(token) });
  var page = 'https://github.com/classroomsolar/financial_calculator/actions/workflows/daily_run.yml';
  if (got.code !== 200) {
    mailOnceA_('MORNING_MAIL_DAY', 'MarketMind: could not check today\'s morning run (code ' + got.code + ')',
      'The timer could not read today\'s runs from GitHub (' + got.code + '), so it does not know whether today\'s list is ' +
      'out. Look at the website, or at ' + page);
    return;
  }
  var ok = 0, failed = 0, going = 0;
  (JSON.parse(got.res.getContentText()).workflow_runs || []).forEach(function (r) {
    if (String(r.display_title).indexOf('mode morning') < 0) return;
    // before 09:00 IST: not today's list; a GitHub cron before 10:40 IST: its gate skipped it, green but without a list
    if (String(r.created_at) < today_() + (r.event === 'schedule' || /trigger schedule/.test(r.display_title) ? 'T05:10:00Z' : 'T03:30:00Z')) return;
    if (r.status !== 'completed') { going++; } else if (r.conclusion === 'success') { ok++; } else { failed++; }
  });
  Logger.log('morning runs today: ' + ok + ' succeeded, ' + failed + ' failed, ' + going + ' running');
  if (ok > 0 || (going > 0 && failed === 0)) return;
  var again = dispatch_('daily_run.yml', { mode: 'morning', trigger: 'timer' });
  mailOnceA_('MORNING_MAIL_DAY', 'MarketMind: today\'s list is not out yet (' + (failed ? 'the morning run failed' : 'no morning run started') + ')',
    (failed ? failed + ' morning run(s) failed today.' : 'GitHub shows no morning run today.') + '\n' +
    (again ? 'The timer has just started it once more; the list comes in about 5 to 10 minutes if that works.'
           : 'The timer could not start it again either.') + '\nRuns: ' + page + '\n' +
    'The website keeps showing the last list that was published.');
}
function weeklySaturday() { var day = istDay_(); if (day === 6) dispatch_('daily_run.yml', { mode: 'weekly', trigger: 'timer' }); }
// AUD-B-03 / G085: the daily health check (read-only, writes one record to branch daily-log; red = GitHub e-mails Jay).
function healthCheck() { if (isWeekday_()) dispatch_('health_check.yml', { trigger: 'timer', slot: 'daily' }); }

// G008 (D64): ONE health-check run in slot reader_1030 at 10:31 IST on a weekday. It is red when news-facts runs.log
// has no line for today from either reader (the Claude 09:30 task, or the Gemini reader after GR-4); a NO_PAPERS line
// is a note. If papers were uploaded after 10:00 the reader may still be reading (wait ladder to 10:20).
// readerAlert runs once a day at about 10:00-10:30 (nearMinute is +/-15) and only sets the exact-time one-off trigger.
// 10-9 / G243: the time is Jay's choice. 10:31 is the default; a Script Property READER_ALERT_AT (for example 10:50, from
// 10:31 to 10:55) moves it without a new paste.
function alertMinute_() {
  var m = /^(\d\d):(\d\d)$/.exec(PropertiesService.getScriptProperties().getProperty('READER_ALERT_AT') || '');
  var at = m ? Number(m[1]) * 60 + Number(m[2]) : 0;
  return at >= 10 * 60 + 31 && at <= 10 * 60 + 55 ? at : 10 * 60 + 31;
}

function readerAlert() {
  if (!isWeekday_()) return;
  if (alertDone_()) return;
  var at = alertMinute_();
  if (minutesIst_() >= at) { fireReaderAlert_(); return; }
  deleteReaderAlertFire_();
  var ms = (at - minutesIst_()) * 60000 - secondsIst_() * 1000;
  ScriptApp.newTrigger('readerAlertFire').timeBased().after(ms).create();
  Logger.log('readerAlertFire set for minute ' + at + ' of the day, IST (in ' + Math.round(ms / 1000) + ' s)');
}

// The one-off trigger's handler: deletes its own trigger first, then dispatches (once a day).
function readerAlertFire() {
  deleteReaderAlertFire_();
  if (!isWeekday_()) return;
  fireReaderAlert_();
}

// The flag is set only after GitHub accepted the dispatch; a refused one is e-mailed (mailOnce_). The 10:45 reader
// check of the daily health record still covers the day.
function fireReaderAlert_() {
  if (alertDone_()) return;
  if (dispatch_('health_check.yml', { trigger: 'timer', slot: 'reader_1030' })) {
    PropertiesService.getScriptProperties().setProperty('READER_ALERT_DAY', today_());
  }
}

function alertDone_() { return PropertiesService.getScriptProperties().getProperty('READER_ALERT_DAY') === today_(); }

function deleteReaderAlertFire_() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'readerAlertFire') { ScriptApp.deleteTrigger(t); }
  });
}

// The evening's NSE filings, twice, on their own (audit findings 08-2, 10-1; Jay's 10b): a failed or late price job
// cannot stop them, and both run before midnight. The last one runs on Saturday and Sunday too.
function filingsNight() { if (isWeekday_()) dispatch_('filings_fetch.yml', { trigger: 'timer' }); }
function filingsLate() { dispatch_('filings_fetch.yml', { trigger: 'timer' }); }

// Run once by hand: checks the token can see this repo's workflows (starts nothing).
function checkSetup() {
  var token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { Logger.log('GH_TOKEN is not set in Script Properties'); return; }
  var res = UrlFetchApp.fetch(API.replace(/\/$/, ''), { muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' } });
  Logger.log('workflow list -> HTTP ' + res.getResponseCode() + ' (200 = token works)');
  Logger.log('e-mail for failed dispatches goes to the owner of this script (G135)');
}

// ---- Step R.1 probes (read-only; Jay runs each ONCE by hand from the editor; no trigger, no GitHub call, no token,
// nothing stored). They show whether NSE answers Google's servers. Jay pastes the log lines to Claude.
// The six NSE filings RSS feeds, copied from engine/config/nse_filings_feeds.json (checked_on 2026-12-10).
var NSE_FEEDS = [
  ['Announcements', 'https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml'],
  ['Financial Results', 'https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml'],
  ['Corporate Actions', 'https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml'],
  ['Board Meetings', 'https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml'],
  ['Reason For Encumbrance', 'https://nsearchives.nseindia.com/content/RSS/Sast_ReasonForEncumbrance.xml'],
  ['Insider Trading', 'https://nsearchives.nseindia.com/content/RSS/InsiderTrading.xml']
];
var NSE_UA = 'Mozilla/5.0 (Financial_Calculator private research; reader task)';   // same user_agent as the config

function probeNseFilingsRss() {
  NSE_FEEDS.forEach(function (f) {
    try {
      var res = UrlFetchApp.fetch(f[1], { muteHttpExceptions: true, followRedirects: true, headers: { 'User-Agent': NSE_UA } });
      var body = res.getContentText();
      var m = body.match(/<lastBuildDate>([^<]*)<\/lastBuildDate>/);
      Logger.log(f[0] + ' | HTTP ' + res.getResponseCode() + ' | ' + res.getContent().length + ' bytes | lastBuildDate ' + (m ? m[1] : 'none'));
    } catch (e) {
      Logger.log(f[0] + ' | ERROR ' + e);
    }
  });
}

// ASM / GSM surveillance lists: the repo names NO URL for them (checked 10 Dec 2026), so none is typed here.
// URL to be read from NSE's own page by Jay, then added below as ['ASM list', '<url>'] - never guessed.
var NSE_SURVEILLANCE_LISTS = [];

function probeNseSurveillanceLists() {
  if (!NSE_SURVEILLANCE_LISTS.length) { Logger.log('ASM/GSM probe: not configured (no URL from NSE\'s own page yet)'); return; }
  NSE_SURVEILLANCE_LISTS.forEach(function (f) {
    try {
      var res = UrlFetchApp.fetch(f[1], { muteHttpExceptions: true, followRedirects: true, headers: { 'User-Agent': NSE_UA } });
      Logger.log(f[0] + ' | HTTP ' + res.getResponseCode() + ' | ' + res.getContent().length + ' bytes');
    } catch (e) {
      Logger.log(f[0] + ' | ERROR ' + e);
    }
  });
}

// Run once by hand: (re)creates the 9 time-driven triggers of THIS project (IST). getProjectTriggers() lists only this
// project's triggers, and only those running one of HANDLERS or OLD_HANDLERS are deleted, so the Gemini reader's own triggers (another
// Apps Script project, D93) are never touched.
function install() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (HANDLERS.concat(OLD_HANDLERS).indexOf(t.getHandlerFunction()) >= 0) { ScriptApp.deleteTrigger(t); }
  });
  ScriptApp.newTrigger('marketDataMain').timeBased().atHour(19).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('marketDataRetry').timeBased().atHour(22).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('morningBackup').timeBased().atHour(10).nearMinute(45).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('morningWatch').timeBased().atHour(11).nearMinute(20).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('weeklySaturday').timeBased().atHour(9).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('healthCheck').timeBased().atHour(11).nearMinute(45).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('readerAlert').timeBased().atHour(10).nearMinute(15).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('filingsNight').timeBased().atHour(21).nearMinute(30).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('filingsLate').timeBased().atHour(23).nearMinute(15).everyDays(1).inTimezone(TZ).create();
  Logger.log('installed ' + ScriptApp.getProjectTriggers().length + ' triggers (9 expected)');
}
