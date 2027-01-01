// MarketMind outside timer (batch O, D41; real file since plan item OH-2, G108). Google Apps Script in Jay's own
// Google account, Apps Script project "MarketMind timer". GitHub NEVER runs this file: it lives in the repo only so it
// is reviewed and tested (engine/tests/test_batch_o_timer.py, test_audit_b_f2_ops.py). Jay pastes it into the project.
//
// What it does. GitHub's own cron is often hours late, so this timer starts each slot first. Its timer functions only
// ask GitHub to START a workflow (workflow_dispatch with input trigger=timer); the workflows' own gates decide whether
// there is work (NSE holiday, session already published, run already done, late slot). Only morningWatch reads the holiday list
// (engine/config/nse_holidays.json), because on a holiday no list is right. GitHub's crons stay as the fallback; they often come hours late. All times IST (Asia/Kolkata).
//
//   function        IST (Apps Script window)       workflow            inputs
//   marketDataMain  19:05 Mon-Fri (18:50-19:20)    market_data.yml     trigger=timer
//   marketDataRetry 22:05 Mon-Fri (21:50-22:20)    market_data.yml     trigger=timer
//   marketDataEarly 06:30 Mon-Fri (06:15-06:45)    market_data.yml     trigger=timer (P12-3: one more try before the list when
//                                                  every try of the evening failed; else its gate skips it in seconds)
//   morningPlan     about 07:00 Mon-Fri, and morningPlanAgain about 07:30 (the same once more, should Google miss the first):
//                   reads the clock times of website/data/day_times.json from the repo (D215) and sets four one-off triggers for
//                   exactly these times of the active set (early / old):
//     morningBackup   backup        08:50 / 10:45  daily_run.yml       mode=morning, trigger=timer
//     readerAlert     reader_alert  08:55 / 10:31  health_check.yml    trigger=timer, slot=reader_1030 (G008, D64: red when
//                                                  no newspaper facts have come today; the slot keeps its old name)
//     morningWatch    watch         09:06 / 11:21  reads GitHub's run list; e-mails Jay and starts daily_run.yml once more
//                                                  only when no morning run made a list today (08-8; P8-4: a run that its
//                                                  gate skipped is green too, and made none)
//     healthCheck     health_check  09:45 / 11:45  health_check.yml    trigger=timer, slot=daily (G085)
//   weeklySaturday  09:05 Saturday (08:50-09:20)   daily_run.yml       mode=weekly, trigger=timer
//   filingsNight    21:30 Mon-Fri (21:15-21:45)    filings_fetch.yml   trigger=timer (these two never wait for the
//   filingsLate     23:45 every day                filings_fetch.yml   trigger=timer  price job and run before midnight,
//                                                  when NSE's feed drops the day's filings; Saturday and Sunday filings
//                                                  too). With the morning run's own fetch that is three fetches a weekday
//                                                  (Jay, 22 Dec 2026, D159)
//                   Since 2 Jan 2027 (last audit 1, LA01-5): filingsLate comes between 23:00 and 23:30 and only sets the one-off trigger filingsLast
//                   for exactly 23:45, because what was filed after the last fetch was read by nobody (it was 23:09 to 23:18)
// nearMinute is plus or minus 15 minutes, so the four morning times use one-off triggers made each weekday morning (exact
// time), not a 5-minute trigger: Google's daily trigger-runtime quota (about 90 minutes) is per USER, and
// the Gemini reader may use up to about 70 of it (D99 (9)). Each one-off trigger deletes itself when it runs.
// That is 8 triggers in this project (Google's limit: 20 per user per script), plus the four one-off ones on a weekday morning and one at night.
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
// 6. Install. Choose install -> Run. The Triggers page (clock icon) shows 8 triggers (four more on a weekday
//    morning, set by morningPlan; each deletes itself when it runs).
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
//    d. Top bar: choose install -> Run. The log must say "installed 8 triggers (8 expected)". The old daily triggers of the
//       morning go by themselves. Not between 07:00 and 10:00 IST on a weekday: that morning's one-off triggers would go too
//       (then run morningPlan once by hand; it sets those that are still to come).
//    e. Left side: Triggers (clock) -> these 8: marketDataMain, marketDataRetry, marketDataEarly, morningPlan, morningPlanAgain,
//       weeklySaturday, filingsNight, filingsLate.
// To stop the timer: delete its triggers (or the project); GitHub's crons keep running on their own.
var API = 'https://api.github.com/repos/classroomsolar/financial_calculator/actions/workflows/';
var RUNS_API = API.replace('workflows/', 'runs/');
var TZ = 'Asia/Kolkata';
var HOLIDAYS_URL = 'https://raw.githubusercontent.com/classroomsolar/financial_calculator/main/engine/config/nse_holidays.json';
var TIMES_URL = 'https://raw.githubusercontent.com/classroomsolar/financial_calculator/main/website/data/day_times.json';
// The early set of that file, used only when it has never been read (a test keeps both equal).
var BUILT_IN = { morning_from: '08:00', cron_from: '08:45', backup: '08:50', reader_alert: '08:55', watch: '09:06', health_check: '09:45' };
// one-off handler -> its key in day_times.json
var MORNING = { morningBackup: 'backup', readerAlert: 'reader_alert', morningWatch: 'watch', healthCheck: 'health_check' };
// The handlers of THIS script; install() deletes only triggers that run one of them, or an old one of this script.
var HANDLERS = ['marketDataMain', 'marketDataRetry', 'marketDataEarly', 'morningPlan', 'morningPlanAgain', 'weeklySaturday', 'filingsNight', 'filingsLate'].concat(Object.keys(MORNING));
var ONE_OFF_NIGHT = 'filingsLast';
var OLD_HANDLERS = ['filingsEvening', 'readerAlertFire'];   // triggers of earlier versions: install() removes them too

// Today's date in IST (yyyy-MM-dd) and the minutes since IST midnight.
function today_() { return Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd'); }
// 'HH:mm' IST of today as a moment in time (a Date)
function at_(hhmm) { return new Date(today_() + 'T' + hhmm + ':00+05:30'); }

// D215: the clock times of the active set, read once a day and kept in Script Properties (TIMES), so that one day never mixes
// two sets; the last set read is used while the file cannot be read.
function times_() {
  var props = PropertiesService.getScriptProperties(), kept = null, set = null;
  try { kept = JSON.parse(props.getProperty('TIMES') || 'null'); } catch (e) { /* read again below */ }
  if (kept && kept.day === today_()) return kept.set;
  var got = fetchRetry_(TIMES_URL, { muteHttpExceptions: true });
  if (got.code === 200) {
    try { var doc = JSON.parse(got.res.getContentText()); set = doc.sets[doc.active]; } catch (e2) { set = null; }
    if (set && !Object.keys(BUILT_IN).every(function (k) { return /^([01]\d|2[0-3]):[0-5]\d$/.test(String(set[k])); })) set = null;
  }
  if (set) { props.setProperty('TIMES', JSON.stringify({ day: today_(), set: set })); return set; }
  Logger.log('day_times.json not read: ' + (kept ? 'the times of ' + kept.day : 'the built-in times') + ' are used');
  return kept ? kept.set : BUILT_IN;
}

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
// P12-3: when all four tries of an evening failed, nothing tried again before the next list; from 08:00 on the gate refuses it.
function marketDataEarly() { if (isWeekday_()) dispatch_('market_data.yml', { trigger: 'timer' }); }

// About 07:00 and 07:30 on a weekday: the four one-off triggers of the morning, each at its exact time. A time that is over is
// left out; running it again only replaces them.
function morningPlan() {
  if (!isWeekday_()) return;
  var t = times_(), now = new Date().getTime();
  Object.keys(MORNING).forEach(function (h) {
    deleteTriggers_(h);
    var when = at_(t[MORNING[h]]);
    if (when.getTime() <= now) { Logger.log(h + ': ' + t[MORNING[h]] + ' IST is over, not set'); return; }
    ScriptApp.newTrigger(h).timeBased().at(when).create();
    Logger.log(h + ' set for ' + t[MORNING[h]] + ' IST');
  });
}
function morningPlanAgain() { morningPlan(); }

function deleteTriggers_(handler) {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === handler) { ScriptApp.deleteTrigger(t); }
  });
}

function morningBackup() { deleteTriggers_('morningBackup'); if (isWeekday_()) dispatch_('daily_run.yml', { mode: 'morning', trigger: 'timer' }); }

// 08-8: GitHub mails a failed run only to the account that started it, and since GR-4 its own bot starts the morning run
// and the retry. So once a weekday, at `watch`, this asks GitHub for today's morning runs. One succeeded, or one is
// still building and none failed: nothing to do. Otherwise it e-mails Jay (once a day, its own flag) and starts the
// morning run once more; the workflow's gate skips that run when a list came out meanwhile.
// P8-4: a run that the workflow's gate skipped ends green without a list (for example when the switch of day_times.json was turned the
// same morning, so that this timer and GitHub go by different times). So "succeeded" is asked of the job `run`, not of the title.
function morningWatch() {
  deleteTriggers_('morningWatch');
  if (!isWeekday_() || holiday_()) return;
  var t = times_(), from = at_(t.morning_from).getTime(), cronFrom = at_(t.cron_from).getTime();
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
  var green = [], failed = 0, going = 0;
  (JSON.parse(got.res.getContentText()).workflow_runs || []).forEach(function (r) {
    if (String(r.display_title).indexOf('mode morning') < 0) return;
    // before morning_from: not today's list; a GitHub cron before cron_from: its gate skipped it, green but without a list
    if (Date.parse(r.created_at) < (r.event === 'schedule' || /trigger schedule/.test(r.display_title) ? cronFrom : from)) return;
    if (r.status !== 'completed') { going++; } else if (r.conclusion === 'success') { green.push(r.id); } else { failed++; }
  });
  var skipped = 0, unknown = 0, made = false;
  for (var i = 0; i < green.length && !made; i++) {
    var did = madeList_(green[i], token);
    if (did) { made = true; } else if (did === false) { skipped++; } else { unknown++; }
  }
  Logger.log('morning runs today: ' + (made ? 'a list was made' : 'no list proven') + ', ' + skipped + ' skipped by the gate, ' + unknown +
             ' not readable, ' + failed + ' failed, ' + going + ' running');
  // a run whose jobs GitHub does not show counts as before: it was green
  if (made || unknown > 0 || (going > 0 && failed === 0)) return;
  var again = dispatch_('daily_run.yml', { mode: 'morning', trigger: 'timer' });
  mailOnceA_('MORNING_MAIL_DAY', 'MarketMind: today\'s list is not out yet (' + (failed ? 'the morning run failed' : skipped ? 'GitHub skipped the morning run' : 'no morning run started') + ')',
    (failed ? failed + ' morning run(s) failed today.' : skipped ? skipped + ' morning run(s) started and were skipped by their own check, so no list was made. ' +
     'This happens when the switch of day_times.json was turned this morning.' : 'GitHub shows no morning run today.') + '\n' +
    (again ? 'The timer has just started it once more; the list comes in about 5 to 10 minutes if that works.'
           : 'The timer could not start it again either.') + '\nRuns: ' + page + '\n' +
    'The website keeps showing the last list that was published.');
}

// P8-4: did this green run make a list? true / false (its job `run` was skipped) / null (GitHub does not say).
function madeList_(id, token) {
  var got = fetchRetry_(RUNS_API + id + '/jobs?per_page=30', { muteHttpExceptions: true, headers: headers_(token) }), jobs = null;
  if (got.code === 200) { try { jobs = JSON.parse(got.res.getContentText()).jobs; } catch (e) { jobs = null; } }
  if (!Array.isArray(jobs)) return null;
  return jobs.some(function (j) { return j.name === 'run' && j.conclusion === 'success'; });
}

// Is today in the VERIFIED holiday list of the repo? Not readable = false: the day counts as a trading day.
function holiday_() {
  var got = fetchRetry_(HOLIDAYS_URL, { muteHttpExceptions: true }), day = today_();
  if (got.code !== 200) { Logger.log('NSE holiday list not read (code ' + got.code + ')'); return false; }
  try {
    var doc = JSON.parse(got.res.getContentText());
    return doc.status === 'VERIFIED' && (doc.years[day.slice(0, 4)] || []).some(function (r) { return r.date === day; });
  } catch (e) { return false; }
}

function weeklySaturday() { var day = istDay_(); if (day === 6) dispatch_('daily_run.yml', { mode: 'weekly', trigger: 'timer' }); }
// AUD-B-03 / G085: the daily health check (read-only, writes one record to branch daily-log; red = GitHub e-mails Jay).
function healthCheck() { deleteTriggers_('healthCheck'); if (isWeekday_()) dispatch_('health_check.yml', { trigger: 'timer', slot: 'daily' }); }

// G008 (D64): ONE health-check run in slot reader_1030 on a weekday, at `reader_alert`. It is red when news-facts runs.log has
// no line for today; a NO_PAPERS line is a note. A refused dispatch is e-mailed (mailOnce_); the daily check covers the day too.
function readerAlert() { deleteTriggers_('readerAlert'); if (isWeekday_()) dispatch_('health_check.yml', { trigger: 'timer', slot: 'reader_1030' }); }

// The evening's NSE filings, twice, on their own (audit findings 08-2, 10-1; Jay's 10b): a failed or late price job
// cannot stop them, and both run before midnight. The last one runs on Saturday and Sunday too.
function filingsNight() { if (isWeekday_()) dispatch_('filings_fetch.yml', { trigger: 'timer' }); }
// LA01-5: the last fetch as near to midnight as is safe: GitHub needs one to two minutes, and after 00:00 the day's filings are gone.
// Started by hand, or when the one-off trigger cannot be set, it fetches at once.
function filingsLate() {
  var now = new Date().getTime(), last = at_('23:45');
  if (now >= at_('22:45').getTime() && now < last.getTime() - 5 * 60000) {
    try {
      deleteTriggers_(ONE_OFF_NIGHT);
      ScriptApp.newTrigger(ONE_OFF_NIGHT).timeBased().at(last).create();
      Logger.log('filingsLast set for 23:45 IST');
      return;
    } catch (e) { Logger.log('filingsLast not set (' + e + '): the filings are fetched now'); }
  }
  dispatch_('filings_fetch.yml', { trigger: 'timer' });
}
function filingsLast() { deleteTriggers_(ONE_OFF_NIGHT); dispatch_('filings_fetch.yml', { trigger: 'timer' }); }

// Run once by hand: checks the token can see this repo's workflows (starts nothing).
function checkSetup() {
  var token = PropertiesService.getScriptProperties().getProperty('GH_TOKEN');
  if (!token) { Logger.log('GH_TOKEN is not set in Script Properties'); return; }
  var res = UrlFetchApp.fetch(API.replace(/\/$/, ''), { muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' } });
  Logger.log('workflow list -> HTTP ' + res.getResponseCode() + ' (200 = token works)');
  Logger.log('e-mail for failed dispatches goes to the owner of this script (G135)');
  var t = times_();
  Logger.log('times (IST): ' + Object.keys(MORNING).map(function (h) { return h + ' ' + t[MORNING[h]]; }).join(', '));
}

// Run once by hand: (re)creates the 8 time-driven triggers of THIS project (IST). getProjectTriggers() lists only this
// project's triggers, and only those running one of HANDLERS or OLD_HANDLERS are deleted, so the Gemini reader's own triggers (another
// Apps Script project, D93) are never touched.
function install() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (HANDLERS.concat(OLD_HANDLERS, [ONE_OFF_NIGHT]).indexOf(t.getHandlerFunction()) >= 0) { ScriptApp.deleteTrigger(t); }
  });
  ScriptApp.newTrigger('marketDataMain').timeBased().atHour(19).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('marketDataRetry').timeBased().atHour(22).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('marketDataEarly').timeBased().atHour(6).nearMinute(30).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('morningPlan').timeBased().atHour(7).nearMinute(0).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('morningPlanAgain').timeBased().atHour(7).nearMinute(30).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('weeklySaturday').timeBased().atHour(9).nearMinute(5).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('filingsNight').timeBased().atHour(21).nearMinute(30).everyDays(1).inTimezone(TZ).create();
  ScriptApp.newTrigger('filingsLate').timeBased().atHour(23).nearMinute(15).everyDays(1).inTimezone(TZ).create();
  Logger.log('installed ' + ScriptApp.getProjectTriggers().length + ' triggers (8 expected)');
}
