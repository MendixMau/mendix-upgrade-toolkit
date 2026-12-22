#!/usr/bin/env node
// smokewalk.js: run a smokewalk_gen.py plan against a running Mendix app with Playwright.
// Per role: log in, then for each step go home, click the menu item (or home button), wait until the
// expected page is the content form (or a popup opened), and record client errors.
// PASS    = landed on the expected page, no page error, no console error, no Mendix error dialog, and the document does
//           not show the login form, an "An error occurred" dialog or a widget's own error box (landedOk, T3-6; also checked
//           after the home step).
// FAIL    = an error, or it landed somewhere else / nothing opened.
// INVALID = could not judge (no credentials for the role, login failed, menu link not rendered AND the direct open failed too,
//           the role ran past its time limit: --role-timeout, AGO1).
// GM-31: a menu link that is not rendered (pluggable navigation widget) opens the page (/p/<url> or mx.ui.openForm) or microflow
//           (mx.data.action) directly; the step then says "opened directly" and proves the target, not the menu.
//
// Usage:
//   node smokewalk.js --plan plan.json --url http://localhost:8380 --user Administrator=MxAdmin:pass \
//        [--user Role=name:pass ...] [--microflows] [--out results.json] [--compare old-results.json ...] [--shots DIR]
//        [--repeat N] [--role-timeout SECONDS] [--runtime-log FILE] [--login-path /login-without-sso.html] [--log-allow FILE]   (T5: where the walk signs in, default /login.html, as run_journeys.py)
//   node smokewalk.js --rejudge new.json [--rejudge new2.json ...] --compare old.json [--compare ...]   (no browser: judge
//        again; several --rejudge files are pooled as the walks of one new run)
// T6R-9: one walk is a coin flip for an intermittent client error (T6R DepartmentManager Settings, React #409 "attempt to
// uninitialize widget that is not loaded yet": 2 of 3 walks of one package, 0 of 2 of the next, the old app walked once).
// --repeat N walks every role N times (default 3 for a baseline walk, 1 with --compare or --rejudge; env UPG_SMOKE_REPEAT
// overrides the default); the results keep each step's runs ("runs": [{verdict, errors}], "flaky": "n of m"), a step is
// PASS only when every run PASSed. --compare is repeatable: the old runs of all files are pooled. Per step:
//   REGRESSION                      every old run PASSed, every new run not: as before
//   REGRESSION (intermittent: n of m) every old run PASSed, n of m new runs not: still a regression (exit 1), the error
//                                   was never seen on the old app
//   FLAKY on both                   the old app failed the step in some runs, and every new failure carries only errors
//                                   the old failures had (digits ignored): not a regression, not a pass (exit 2)
//   FLAKY-BASELINE                  the old app failed the step in some runs, every new run PASSed: listed
// A new error the old runs never showed is a REGRESSION whatever the old flake rate.
// --shots DIR saves one full-page screenshot per judged step as DIR/shots-<Role>/smoke-<caption>.png, so shotdiff.py
// can pair the old and new walk by name (run both walks with --shots, then shotdiff.py OLD-DIR NEW-DIR).
// Before each click the home page is settled too (T8R-8: the walk clicked 300 ms after the home page opened, and lazy
// Charts 6 widgets were torn down mid-load). A role whose home is the login page (API-only) is SKIPPED (T8R B2-3).
// Each shot waits until the page has settled (settle.js: no progress bar or loading state, network idle, DOM stable;
// SETTLE_MS, default 15000). A page still loading after that is saved as smoke-<caption>-LOADING.png (shotdiff: INVALID);
// one whose indicator stays on a DOM that stood still is saved as -STUCK.png (shotdiff: INVALID, closable by an accept).
// A thin bar at the top edge on a page with text is not loading (settle.js TOP BAR, B4N1-14): the step says "top bar ignored".
// Roles without --user are INVALID (never silently PASS). Microflow steps are SKIPPED unless --microflows,
// because a microflow can change data. Each role logs out at the end (trial runtimes allow 6 sessions).
// Exit: 0 all judged steps PASS, 1 any FAIL (with --compare: any PASS -> not PASS regression), 2 incomplete (login failed for a role with
// credentials, an INVALID step, PASS steps lost in --compare, nothing judged) or runner error.
// Each judged step stores t0/t1 (ISO): gate.sh's smoke rung, with EXCLUDE_SYSTEMS, asks apimock.py attribute-smoke
// whether every FAIL step only failed on a call into an excluded system (E2E-14).
// Runtime log per step (GH-252): with --runtime-log FILE, else the output of $UPG_RUNTIME_LOG_CMD (the pipeline sets it to
// `docker logs <app container>` of the app it started for the walk), each judged step keeps the runtime-log ERROR and
// CRITICAL lines written in its window ("log" in the results; the report lists them as "runtime-log:"). A step's own
// verdict does not change. The compare judges them per step on both sides:
//   BASELINE DEFECT (runtime log on both sides)  the old walks had the same ERROR at this step (signature: level, node,
//                                   message and cause line, ids, quoted values and digits masked), and every new client
//                                   error (console, pageerror, mx.ui) shares a 4-word phrase with it: listed, exit 0 (the
//                                   old app hit it too; its client error just came after the step's wait)
//   runtime-log ERROR on both sides at different steps  the old walks logged it at another step (a periodic job, a late
//                                   line): listed, not a regression
//   REGRESSION                      an ERROR the old walks never logged at any step, even when the page PASSed in the browser;
//                                   and, as before, any browser error those shared ERRORs do not explain. A login form, an
//                                   error dialog, a widget error box or a page not reached is never explained by the log.
//   ALLOWED                         with --log-allow FILE (the run's log-allow.txt, logdiff.py's format: "<signature pattern>
//                                   # reason", * and ? wildcards): a runtime-log ERROR only on the new app whose signature
//                                   matches a line with a reason is listed with that line and its reason, not a regression.
//                                   A line without a reason allows nothing. A browser error is never allowed this way.
//   not judged                      the old walk has no runtime log for the step (an old results file, or no log source):
//                                   listed, the verdict is the browser's alone, as before
// Limits: the window runs from just before the click to just before the next step's home page (the last step: to the end
// of the role; a home step's page has loaded before its window opens). It is cut by content, not by clock: the log is read at both ends and the new lines are the window, so
// clock skew between the app and the walk does not matter and log timestamps are not read. A line the app writes later
// than that (a slow request, a scheduled event, another session) counts for a later step or for none, on either side, so
// an ERROR caused by something else in the app lands on whatever step was open: read a REGRESSION's line before healing.
// Each step reads the whole log twice (docker logs: about a second on a large log). A log that loses lines during a
// step (the app restarted, the log rotated) makes that step "not read"; one vanished line is tolerated, because the log's
// last line can still be half written at the first read and whole at the second. Stack frames ("at ...") are not kept; a
// signature carries every "Caused by:" line, and package-qualified names do not count toward the shared phrase.
// Playwright: PLAYWRIGHT_DIR or ~/mendix-playwright/node_modules/playwright.
const fs = require('fs');
// BEGIN clearStaleShots
// a shots folder kept from an earlier walk may hold this step under another suffix (reached, -NOT-REACHED, -STUCK,
// -LOADING, -UNSETTLED): remove those so the rung compares this walk's shot only (run2: a stale reached shot made the pair INVALID)
function clearStaleShots(d, f) {
  try {
    const base = f.replace(/(-STUCK|-LOADING|-UNSETTLED|-NOT-REACHED)?\.png$/, '');
    for (const suf of ['', '-STUCK', '-LOADING', '-UNSETTLED', '-NOT-REACHED']) {
      if (base + suf + '.png' !== f) for (const ext of ['.png', '.txt']) fs.rmSync(path.join(d, base + suf + ext), { force: true });
    }
  } catch (e) { /* a leftover only costs a stale pair */ }
}
// END clearStaleShots
const path = require('path');
const os = require('os');
const { settle, pageSettled } = require('./settle.js');
const { topmost } = require('./journey-verbs.js');
const { revealLocalLogin } = require('./loginreveal.js');
const { pwLaunchOpts } = require('./pwlaunch.js');

function args() {
  const a = process.argv.slice(2), o = { users: {}, microflows: false, timeout: 15000, loginPath: '/login.html' };
  for (let i = 0; i < a.length; i++) {
    const k = a[i];
    if (k === '--help' || k === '-h') { console.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(1).filter(l => l.startsWith('//')).join('\n').split('\n// Playwright:')[0].replace(/^\/\/ ?/gm, '')); process.exit(0); }
    else if (k === '--plan') o.plan = a[++i];
    else if (k === '--url') o.url = a[++i].replace(/\/$/, '');
    else if (k === '--user') { const [r, cred] = a[++i].split(/=(.*)/s); const j = cred.indexOf(':'); o.users[r] = [cred.slice(0, j), cred.slice(j + 1)]; }
    else if (k === '--microflows') o.microflows = true;
    else if (k === '--runtime-log') o.runtimeLog = a[++i];
    else if (k === '--log-allow') o.logAllow = a[++i];
    else if (k === '--out') o.out = a[++i];
    else if (k === '--compare') (o.compare = o.compare || []).push(a[++i]);
    else if (k === '--repeat') o.repeat = +a[++i];
    else if (k === '--rejudge') (o.rejudge = o.rejudge || []).push(a[++i]);
    else if (k === '--role') (o.roles = o.roles || []).push(a[++i]);
    else if (k === '--timeout') o.timeout = +a[++i];
    else if (k === '--role-timeout') { o.roleTimeout = +a[++i]; if (!(o.roleTimeout > 0)) { console.error('--role-timeout needs seconds above 0'); process.exit(2); } }
    else if (k === '--shots') o.shots = a[++i];
    else if (k === '--login-path') { o.loginPath = a[++i]; if (!o.loginPath || o.loginPath[0] !== '/') { console.error('--login-path needs a path starting with /'); process.exit(2); } }
    else { console.error('unknown arg ' + k); process.exit(2); }
  }
  if (o.rejudge && !o.compare) { console.error('--rejudge needs --compare'); process.exit(2); }
  if (!o.rejudge && (!o.plan || !o.url)) { console.error('need --plan and --url'); process.exit(2); }
  const env = +process.env.UPG_SMOKE_REPEAT;
  if (o.repeat === undefined) o.repeat = env > 0 ? env : (o.compare || o.rejudge ? 1 : 3);
  if (!(o.repeat >= 1)) { console.error('--repeat must be 1 or more'); process.exit(2); }
  return o;
}

function loadPlaywright() {
  const dirs = [process.env.PLAYWRIGHT_DIR, path.join(os.homedir(), 'mendix-playwright/node_modules/playwright'), 'playwright'].filter(Boolean);
  for (const d of dirs) { try { return require(d); } catch (e) { /* next */ } }
  console.error('smokewalk: playwright not found (set PLAYWRIGHT_DIR)'); process.exit(2);
}

const IGNORE_CONSOLE = [/favicon/i, /Failed to load resource.*404/i];

// Page predicates for waitForFunction. Each one catches its own exceptions: right after the login redirect
// mx.session.getUserName() throws "Session is not available", and waitForFunction rejects on the FIRST throw, which
// made every role INVALID "login failed" although the login worked (E5 F9). Exported for controls/smokewalk_predicates.js.
// R1 (Purchase Request 10.24, real run): the React client has neither mx.session.getUserName nor mx.ui.getContentForm,
// so every role of a React-client app was INVALID "login failed" while each had landed on its own home page. React
// client: the user is mx.session.sessionData.user (an anonymous session has none) and the content page is
// history.state.pageName ("Module.Page", location "content"), mapped to the Dojo path "Module/Page.page.xml".
// waitForFunction serializes each predicate on its own, so the both-clients lookup is repeated inline, not shared.
function loggedIn() {
  try {
    if (!window.mx || !mx.session) return false;
    if (mx.session.getUserName) return !!(mx.session.getUserName() && mx.ui.getContentForm && mx.ui.getContentForm());
    const u = mx.session.sessionData && mx.session.sessionData.user, h = history.state;
    return !!(u && u.guid && h && h.pageName && h.params && h.params.location === 'content');
  } catch (e) { return false; }
}
function contentPath() {
  try {
    if (window.mx && mx.ui && mx.ui.getContentForm) { const f = mx.ui.getContentForm(); return (f && f.path) || null; }
    const h = history.state;
    if (!h || !h.pageName || !h.params || h.params.location !== 'content') return null;
    const i = h.pageName.indexOf('.');
    return i > 0 ? h.pageName.slice(0, i) + '/' + h.pageName.slice(i + 1) + '.page.xml' : null;
  } catch (e) { return null; }
}
function homeReady() {
  try {
    if (window.mx && mx.ui && mx.ui.getContentForm) return !!(mx.ui.getContentForm() && mx.ui.getContentForm().path);
    const h = history.state;
    return !!(window.mx && h && h.pageName && h.params && h.params.location === 'content');
  } catch (e) { return false; }
}
function landedWhere({ want }) {
  try {
    let p = null;
    if (mx.ui && mx.ui.getContentForm) { const f = mx.ui.getContentForm(); p = f && f.path; }
    else { const h = history.state, i = h && h.pageName ? h.pageName.indexOf('.') : -1;
      if (i > 0 && h.params && h.params.location === 'content') p = h.pageName.slice(0, i) + '/' + h.pageName.slice(i + 1) + '.page.xml'; }
    if (p === want) return 'content';
    // cold CMM: Atlas styles .mx-window position:fixed, whose offsetParent is always null: every popup menu item FAILed
    const win = [...document.querySelectorAll('.mx-window')].find(w => w.offsetParent !== null || (w.getClientRects && w.getClientRects().length > 0));
    if (win) return 'popup';
    return false;
  } catch (e) { return false; }
}

// T3-6: "landed" is judged by what the browser SHOWS, not by the Mendix client's idea of the content form. A user that is
// not the entity the home microflow retrieves lands on the login form or an "An error occurred" dialog while
// mx.ui.getContentForm() still answers, and the step used to PASS. Returns null when the document is clean, else the
// reason (a string) that makes the step FAIL. A page that throws while being inspected is a reason too: never a silent PASS.
// A page that legitimately shows a password field (change-password) FAILs here by design: judge that step by eye.
// Runs in the browser (page.evaluate), so it uses only `document`. Exported for controls/smokewalk_predicates.js.
function landedOk() {
  try {
    const shown = e => !!e && (e.offsetParent !== null || (e.getClientRects && e.getClientRects().length > 0));
    const all = sel => [...document.querySelectorAll(sel)];
    if (all('#loginButton, .mx-name-loginButton').some(shown) || all('input[type=password]').some(shown))
      return 'login form is showing (the user is not the entity the home microflow needs, or the session ended)';
    const dlg = all('.mx-dialog, .modal-dialog, .mx-dialog-error').filter(shown)
      .find(e => /An error occurred/i.test(e.textContent || ''));
    if (dlg) return 'error dialog is showing: ' + String(dlg.textContent).replace(/\s+/g, ' ').trim().slice(0, 160);
    // cold CMM: Data grid 2.30 with the DataWidgets 2.x filters rendered "The Text filter widget must be placed inside the
    // header of the Data grid 2.0 or Gallery widget" in red boxes in place of every filter, and the step PASSed (23/23).
    // A widget's own error box is not an app message; a validation message (.mx-validation-message) is left alone.
    // cold CMM 10.24: the Data Widgets 3.x filters' own errors do not say "widget" ("The attribute is not filterable. Please
    // choose a different attribute.", "No filter store available") and the dashboard PASSed.
    const werr = all('.alert-danger').filter(shown)
      .find(e => !/(^|\s)mx-validation-message(\s|$)/.test(e.className || '')
        && /widget|filter store|choose a different attribute/i.test(e.textContent || ''));
    if (werr) return 'widget error is showing: ' + String(werr.textContent).replace(/\s+/g, ' ').trim().slice(0, 160);
    return null;
  } catch (e) { return 'page could not be inspected: ' + String(e && e.message || e).slice(0, 100); }
}

// GM-30: a signed-in session whose home page never rendered is not a failed login. Runs in the browser: the signed-in user's
// name (Dojo mx.session.getUserName, React mx.session.sessionData.user), else null. Exported for controls/smokewalk_predicates.js.
function sessionUser(want) {
  try {
    if (!window.mx || !mx.session) return null;
    let n = null;   // only the expected smoke user counts: a guest/anonymous session is not a login
    if (mx.session.getUserName) n = mx.session.getUserName() || null;
    else { const u = mx.session.sessionData && mx.session.sessionData.user; n = (u && u.name) || null; }
    return n && want && String(n).toLowerCase() === String(want).toLowerCase() ? n : null;
  } catch (e) { return null; }
}
// The reason a login did not finish. A session that exists means the credentials worked and the home page errored: say so,
// with the server's or the dialog's own text when there is one (it was "login failed (HTTP 200, still on login3.html)").
// GF-17: the last error line of the runtime log that names a microflow or an exception, or null. The log is --runtime-log FILE,
// else the output of $UPG_RUNTIME_LOG_CMD (the pipeline: docker logs <app container>).
function homeErrorFromLog(text) {
  const l = String(text || '').split('\n').filter(x => /(ERROR|CRITICAL)\b.*(microflow|exception|null|caused by)/i.test(x));
  return l.length ? l[l.length - 1].trim().slice(0, 300) : null;
}
// The log only grows: runtimeLogMark() is its line count before a sign-in, runtimeLogText(file, mark) only the lines after it,
// so an earlier role's error line is never quoted for a later role.
function runtimeLogAll(file) {
  try {
    if (file) return require('fs').readFileSync(file, 'utf8');
    const c = process.env.UPG_RUNTIME_LOG_CMD;
    if (c) return require('child_process').execSync('(' + c + ') 2>&1', { encoding: 'utf8', timeout: 30000, stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 64 << 20 });   // docker logs writes the app's stderr to stderr
  } catch (e) { /* no log: the plain message */ }
  return '';
}
function runtimeLogMark(file) { return (runtimeLogAll(file).match(/\n/g) || []).length; }   // complete lines, as runtimeLogText slices them
function runtimeLogText(file, mark) { return runtimeLogAll(file).split('\n').slice(mark || 0).join('\n').slice(-300000); }

// ---- GH-252 (AGO1 walk-and-journeys 2): runtime-log ERROR lines per step, judged on both sides ----
// The same server error on the old and the new app was scored as a regression: on the old app the client error came
// after the step's wait (PASS), on the new one inside it (FAIL). Each judged step now keeps the runtime-log ERROR and
// CRITICAL lines written in its window ("log": {read, errors: [{sig, n, text}]}); the compare (judge) reads them.
// The window runs from just before the click to just before the next step's home page (or the role's logout), so a
// line that arrives after the step's own wait still counts for it. It is cut by CONTENT, not by clock: the log is read
// at both ends and the lines of the second read that the first did not have are the window (no timestamps, so no
// clock skew between the app container and the walk, and stdout/stderr interleaving of `docker logs` does not move a line).
// null = the log could not be read; '' never stands for "no log" here (runtimeLogAll's '' would open a window on the whole log).
function stepLogSource(o) { return !!(o.runtimeLog || process.env.UPG_RUNTIME_LOG_CMD); }
function stepLogRead(o) {
  try {
    if (o.runtimeLog) return fs.readFileSync(o.runtimeLog, 'utf8');
    const c = process.env.UPG_RUNTIME_LOG_CMD;
    if (c) return require('child_process').execSync('(' + c + ') 2>&1', { encoding: 'utf8', timeout: 30000, stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 256 << 20 });
  } catch (e) { /* unreadable: the step's log is "not read" */ }
  return null;
}
const LOG_ERR = /^(?:\S+\s+){0,3}?(ERROR|CRITICAL) - ([^:]+?): ?(.*)$/, LOG_ANY = /^(?:\S+\s+){0,3}?(TRACE|DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL) - /;
const logMask = s => String(s).replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi, '~').replace(/\b[0-9a-f]{12,}\b/gi, '~')
  .replace(/'[^']*'/g, "'~'").replace(/\d+/g, '#').replace(/\s+/g, ' ').trim();
// ERROR/CRITICAL entries of a list of log lines, each with its stack lines; one per signature (level, node, message and
// the cause line, ids, quoted values and digits masked), with its count
function logErrors(lines) {
  const ents = []; let cur = null;
  for (const l of lines) {
    const m = LOG_ERR.exec(l);
    if (m) { cur = { lvl: m[1], node: m[2].trim(), msg: m[3], cont: [] }; ents.push(cur); continue; }
    if (LOG_ANY.test(l)) { cur = null; continue; }
    // review of #290: stack frames ("at ...", "... N more") are neither kept nor counted, so a real trace of 50+ frames
    // keeps its "Caused by:" lines (they decide the signature); other own lines are capped at 40, "Caused by:" never
    const c = l.trim();
    if (!cur || !c || /^at\s/.test(c) || /^\.\.\. \d+ more/.test(c)) continue;
    if (cur.cont.length < 40 || /^Caused by:/.test(c)) cur.cont.push(c);
  }
  const by = new Map();
  for (const e of ents) {
    const own = e.cont;
    // every "Caused by:" line, the root cause first, each cut on its own so none is lost to the length cap; else the first own line
    const causes = own.filter(c => /^Caused by:/.test(c)).reverse();
    const parts = (causes.length ? causes : own.slice(0, 1)).map(c => logMask(c).slice(0, 200));
    const sig = [(e.lvl + ' ' + e.node + ': ' + logMask(e.msg)).slice(0, 200), ...parts].join(' | ');
    const g = by.get(sig);
    if (g) g.n++; else by.set(sig, { sig, n: 1, text: [e.node + ': ' + e.msg, ...own].join(' ').slice(0, 2000) });
  }
  return [...by.values()];
}
// the window: lines of `after` that `before` did not have (a multiset, so order does not matter)
function stepLogWindow(before, after) {
  if (before == null || after == null) return { read: false, why: 'the runtime log could not be read' };
  const seen = new Map();
  for (const l of before.split('\n')) if (l) seen.set(l, (seen.get(l) || 0) + 1);
  const fresh = [];
  for (const l of after.split('\n')) { const n = seen.get(l) || 0; if (n) seen.set(l, n - 1); else fresh.push(l); }
  let gone = 0; seen.forEach(n => { gone += n; });
  if (gone > 1) return { read: false, why: gone + ' line(s) of the log went away during the step (the app restarted or the log rotated)' };
  return { read: true, errors: logErrors(fresh) };
}
// A client error (console, pageerror, mx.ui.error) is the same failure as a runtime-log entry when they share a phrase of
// 4 words, digits masked, that is not all generic words ("not parsable to decimal" counts, "an error occurred while" does not)
// Package-qualified names (com.mendix.core.CoreRuntimeException, Shop.DS_Orders_Totals, java.math.BigDecimal.add) are
// removed before matching: a shared exception class or package chain says nothing about the cause (review of #290)
const LOG_GENERIC = new Set(('a an the of to in on at for and or is was be been has have had error errors occurred occured occurs while when request requests handling handle executing execute exception exceptions failed failure fail could not cannot with from this that action java lang com mendix # '
  + 'microflow nanoflow core runtime connector session user roles id microflowengine coreruntimeexception mendixruntimeexception systemwideinterfaces microflowexception nullpointerexception invoke because null').split(' '));
const logWords = t => String(t).replace(/\b[a-z]+(\.[a-z_$][\w$]*)+/gi, ' ').toLowerCase().replace(/\d+/g, '#').split(/[^a-z#]+/).filter(Boolean);
function sharesPhrase(a, b, n = 4) {
  const wa = logWords(a), hay = ' ' + logWords(b).join(' ') + ' ';
  for (let i = 0; i + n <= wa.length; i++) {
    const ph = wa.slice(i, i + n);
    if (ph.every(w => LOG_GENERIC.has(w))) continue;
    if (hay.includes(' ' + ph.join(' ') + ' ')) return true;
  }
  return false;
}
const CLIENT_ERR = /^(console|pageerror|mx\.ui\.)/;
function loginFailure({ status, url, user, error, logError }) {
  if (status === 402) return 'login refused: license session limit (a trial runtime allows 6 sessions; end other sessions or restart the app)';
  if (user) return 'home failed for this user: ' + (error || 'the home page did not render (no server error captured)') + ' (session exists, HTTP ' + status + ', on ' + url + ')';
  if (logError) return 'login failed (HTTP ' + status + ', back on ' + url + '): the sign-in itself worked and the home page then failed; the runtime log says: "' + logError +
    '" (check the entity the smoke user was made as: UPG_SMOKE_ENTITY or $WORK/smoke-entity.txt)';
  return 'login failed (HTTP ' + status + ', still on ' + url + ')';
}

function loginUrl(url, loginPath) { return url + (loginPath || '/login.html'); }

async function login(page, url, user, pass, timeout, loginPath, runtimeLog) {
  const logMark = runtimeLogMark(runtimeLog);   // GF-17: only log lines written after this sign-in started
  let status = 0, srvErr = null;
  page.on('response', r => {
    if (!r.url().endsWith('/xas/')) return;
    if (r.request().postData() && r.request().postData().includes('"login"')) status = r.status();
    if (r.status() >= 400 || r.status() === 200) r.text().then(t => { try { const j = JSON.parse(t); const m = j && (j.message || j.error || (j.errorMessage)); if (m && (r.status() >= 400 || j.error || j.errorMessage)) srvErr = String(m.message || m).slice(0, 200); } catch (e) { if (r.status() >= 400) srvErr = ('HTTP ' + r.status() + ' ' + t).slice(0, 200); } }).catch(() => {});
  });
  await page.goto(loginUrl(url, loginPath), { waitUntil: 'domcontentloaded' });
  await revealLocalLogin(page);   // a form folded under "Show alternative login" is in the DOM but not visible
  await page.fill('#usernameInput', user);
  await page.fill('#passwordInput', pass);
  await page.click('#loginButton');
  try {
    await page.waitForFunction(loggedIn, null, { timeout });
    return null;
  } catch (e) {
    const sessUser = await page.evaluate(sessionUser, user).catch(() => null);
    const dlg = sessUser ? await page.evaluate(() => { const d = [...document.querySelectorAll('.mx-dialog-error, .modal-dialog')].find(e => e.offsetParent !== null); return d ? d.textContent.replace(/\s+/g, ' ').trim().slice(0, 200) : null; }).catch(() => null) : null;
    return loginFailure({ status, url: page.url(), user: sessUser, error: srvErr || dlg, logError: status === 200 && !sessUser ? homeErrorFromLog(runtimeLogText(runtimeLog, logMark)) : null });
  }
}

async function logout(page) {
  // free the session: a trial runtime only allows a few, and a closed browser does not end it
  try { await page.evaluate(() => new Promise(res => { try { mx.logout(); } catch (e) {} setTimeout(res, 1500); })); } catch (e) { /* page gone */ }
}

async function hookErrors(page, sink) {
  // record Mendix error dialogs even when they look like a normal popup
  await page.evaluate(() => {
    if (window.__swHooked) return; window.__swHooked = true; window.__swErrors = [];
    for (const k of ['error', 'exception']) {
      const orig = mx.ui[k]; if (!orig) continue;
      mx.ui[k] = function (msg) { try { window.__swErrors.push(k + ': ' + String(msg && msg.message || msg).slice(0, 300)); } catch (e) {} return orig.apply(this, arguments); };
    }
  });
}

async function goHome(page, url, timeout) {
  await page.goto(url + '/index.html', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(homeReady, null, { timeout });
  await page.waitForTimeout(300);
  await settle(page, { timeout: Math.min(timeout, Number(process.env.SETTLE_MS || 15000)) });  // T8R-8; never throws
}

async function clickStep(page, step) {
  if (step.via === 'menu') {
    const suffix = '-' + step.menu_path.join('-');
    return await page.evaluate((suffix) => {
      const re = new RegExp('(^|\\s)mx-name-[A-Za-z0-9_]+' + suffix.replace(/-/g, '\\-') + '(\\s|$)');
      const links = [...document.querySelectorAll('a[class*="mx-name-"], li[class*="mx-name-"] > a, [class*="mx-name-"]')].filter(e => re.test(e.className));
      const vis = links.find(e => e.offsetParent !== null) || links[0];
      if (!vis) return 'menu link ' + suffix + ' not rendered';
      vis.click(); return null;
    }, suffix);
  }
  if (step.via === 'button') {
    if (!(await page.locator('.mx-name-' + step.widget).count())) return 'button .mx-name-' + step.widget + ' not rendered';
    const loc = await topmost(page, step.widget); // the page's widget, not a layout widget of the same name (R38)
    await loc.click(); return null;
  }
  return null; // home: already there
}

// GM-31: the menu link is not rendered (a pluggable navigation widget draws the menu, not a Mendix menu widget). The step's
// target is then opened directly: a page with a URL by its /p/<url> address (directUrl), any other page by mx.ui.openForm, a
// microflow by mx.data.action (openDirect, runs in the browser). Resolves null when it was opened, else the reason.
// What this proves: the page or microflow works. It does NOT prove the menu works (directNote says so in the result).
function directUrl(step, base) { return step.kind === 'page' && step.url ? base.replace(/\/+$/, '') + '/p/' + String(step.url).replace(/^\/+/, '') : null; }
function openDirect(step) {
  return new Promise(resolve => {
    const why = e => String((e && e.message) || e).slice(0, 200);
    try {
      if (!window.mx || !mx.ui) return resolve('mx client not available');
      if (step.kind === 'microflow') {
        if (!mx.data || !mx.data.action) return resolve('mx.data.action not available');
        mx.data.action({ params: { actionname: step.microflow }, callback: () => resolve(null), error: e => resolve('microflow failed: ' + why(e)) });
      } else {
        if (!mx.ui.openForm) return resolve('mx.ui.openForm not available');
        mx.ui.openForm(step.page_path, { location: 'content', callback: () => resolve(null), error: e => resolve('page did not open: ' + why(e)) });
      }
    } catch (e) { resolve('open threw: ' + why(e)); }
  });
}
const directNote = menuReason => 'opened directly: the page or microflow works, the menu is NOT proven (' + menuReason + ')';
const directFailure = (menuReason, directReason) => menuReason + '; direct open also failed: ' + directReason;

async function landed(page, step, before, timeout) {
  if (step.kind !== 'page') { await page.waitForTimeout(2500); return { ok: true, where: 'microflow ran' }; }
  try {
    const where = await page.waitForFunction(landedWhere, { want: step.page_path, before, via: step.via }, { timeout });
    const w = await where.jsonValue();
    await page.waitForTimeout(1500); // let widgets fetch data; late errors still count
    return { ok: true, where: w };
  } catch (e) {
    const p = await page.evaluate(contentPath).catch(() => '?');
    return { ok: false, where: 'still on ' + p };
  }
}

// ---- T6R-9: repeated walks and the compare over pooled runs (pure: controls/smokewalk_judge.js) ----
const stepKey = (role, s) => role + ' | ' + s.via + ' | ' + s.caption + ' | ' + s.target;
const stepRuns = s => s.runs || [{ direct: s.direct, verdict: s.verdict, errors: s.errors, reason: s.reason, landed: s.landed, t0: s.t0, t1: s.t1, log: s.log }];
const RANK = { FAIL: 3, INVALID: 2, SKIPPED: 1, PASS: 0 };
// GH-252: the step's runtime-log lines for the report (the worst run's, else the first run with errors)
function stepLogLines(s) {
  const rs = stepRuns(s).filter(x => x.log), x = rs.find(r => r.log.read && r.log.errors.length) || rs.find(r => !r.log.read);
  if (!x) return '';
  if (!x.log.read) return '\n            runtime-log: not read (' + x.log.why + ')';
  return x.log.errors.map(g => '\n            runtime-log: ' + g.sig + (g.n > 1 ? ' (x' + g.n + ')' : '')).join('');
}

// one error signature per error line; digits do not count (React #409, timeouts, ids); a run without error lines is
// known by its verdict and reason
function errSig(run) {
  const es = run.errors && run.errors.length ? run.errors : [run.verdict + ': ' + (run.reason || run.landed || 'no detail')];
  return es.map(e => String(e).replace(/\d+/g, '#').replace(/\s+/g, ' ').trim().slice(0, 200));
}

function roleVerdict(rr) {
  if (!rr.steps.length) return rr.verdict;
  const v = rr.steps.map(x => x.verdict);
  return v.includes('FAIL') ? 'FAIL' : v.includes('PASS') ? (v.includes('INVALID') ? 'PASS*' : 'PASS')
    : rr.apiOnly && v.every(x => x === 'SKIPPED') ? 'SKIPPED' : 'INVALID';   // an API-only role is listed, not a login failure
}

// N walks (each a results.roles list) -> one roles list; every step keeps its runs, PASS only when all runs PASSed.
// A role a walk did not ask for (absent, or "no credentials") adds no run; one whose login failed adds an INVALID run.
function mergeWalks(walks) {
  if (walks.length === 1) return walks[0];
  const asked = (w, role) => { const wr = w.find(x => x.role === role); return wr && !(wr.steps.length === 0 && /^no credentials/.test(wr.reason || '')) ? wr : null; };
  const base = JSON.parse(JSON.stringify(walks[0]));
  for (const w of walks.slice(1)) for (const wr of w) {   // a role only a later walk asked for
    const b = base.find(x => x.role === wr.role);
    if (asked(w, wr.role) && (!b || !asked([b], wr.role))) { if (b) base.splice(base.indexOf(b), 1, JSON.parse(JSON.stringify(wr))); else base.push(JSON.parse(JSON.stringify(wr))); }
  }
  const out = base;
  for (const rr of out) {
    for (const s of rr.steps) {
      const k = stepKey(rr.role, s);
      s.runs = walks.flatMap(w => {
        const wr = asked(w, rr.role);
        if (!wr) return [];
        const ws = wr.steps.find(x => stepKey(rr.role, x) === k);
        return ws ? stepRuns(ws) : [{ verdict: 'INVALID', reason: 'not walked in this run' + (wr.reason ? ': ' + wr.reason : '') }];
      });
      const bad = s.runs.filter(r => r.verdict !== 'PASS');
      const worst = bad.slice().sort((a, b) => RANK[b.verdict] - RANK[a.verdict])[0];
      s.verdict = worst ? worst.verdict : 'PASS';
      const dr = s.runs.find(r => r.direct); if (dr) s.direct = dr.direct;   // GM-31: said even when every run PASSed
      if (worst) { s.errors = worst.errors; if (worst.reason) s.reason = worst.reason; }
      if (bad.length && bad.length < s.runs.length) s.flaky = bad.length + ' of ' + s.runs.length;
    }
    rr.verdict = roleVerdict(rr);
  }
  return out;
}

// compare the new results with the pooled runs of one or more old results files: { lines, tot }
function judge(olds, results, allow) {
  const om = new Map();
  for (const old of olds) for (const r of old.roles || []) for (const s of r.steps || []) {
    const k = stepKey(r.role, s); om.set(k, (om.get(k) || []).concat(stepRuns(s)));
  }
  const lines = [], tot = { regressions: 0, intermittent: 0, flaky_both: 0, flaky_baseline: 0, coverage_lost: 0, menu_lost: 0, log_both: 0, log_moved: 0, log_unjudged: 0, log_allowed: 0 };
  let logSeen = false;
  // review of #290: every signature the old walks logged at any step; one the new walk logs at another step (a periodic
  // background job, a late line) is on both sides, not new
  const oldAll = new Set();
  for (const old of olds) for (const r of old.roles || []) for (const s of r.steps || []) for (const x of stepRuns(s)) for (const g of (x.log && x.log.read && x.log.errors) || []) oldAll.add(g.sig);
  const rate = (rs, v) => rs.filter(x => x.verdict === v).length;
  for (const r of results.roles) for (const s of r.steps) {
    const k = stepKey(r.role, s), N = stepRuns(s);
    let O = om.get(k);
    om.delete(k);
    if (O === undefined) {
      // the same menu entry now opens the app's own copy of the page (editroute's menu copy: same caption and document name,
      // another module; cold test WM1 Accounts): judged as the same step, not a new step plus a gone one
      const pre = r.role + ' | ' + s.via + ' | ' + s.caption + ' | ', doc = String(s.target).split('.').pop();
      const was = s.via === 'menu' && [...om.keys()].find(x => x.startsWith(pre) && x.slice(pre.length) !== s.target && x.slice(pre.length).split('.').pop() === doc);
      if (was) { O = om.get(was); om.delete(was); lines.push(`  moved ${was} -> ${s.target}: the same menu entry opens the app's copy of the page`); }
    }
    if (O === undefined) { lines.push('  new step ' + k + ': ' + s.verdict); continue; }
    const oldPass = rate(O, 'PASS');
    if ([...O, ...N].some(x => x.log && x.log.read)) logSeen = true;
    if (!oldPass) continue;   // never PASSed on the old app: a baseline defect, not a regression
    const lg = stepLogJudge(O, N, oldAll, allow);
    if (lg.allowed.size) { tot.log_allowed++; for (const [g, r] of lg.allowed) lines.push(`  ALLOWED (runtime log, log allow file line ${r.line}) ${k}: ${g} # ${r.why}`); }
    if (lg.moved.size) { tot.log_moved++; lines.push(`  runtime-log ERROR on both sides at different steps ${k}: logged at another step on the old app, not a regression: ${[...lg.moved][0]}`); }
    if (lg.unjudged) { tot.log_unjudged++; lines.push(`  runtime log not read on the old walk: ${k} has ${lg.unjudged} runtime-log ERROR signature(s) on the new app, not judged (walk the old app with the runtime log)`); }
    // GH-252: a new run is bad when the browser saw an error the shared runtime-log errors do not explain, or when the
    // runtime log has an ERROR in the step's window that the old walks never had there
    const newBad = N.filter(x => (x.verdict !== 'PASS' && !lg.explained(x)) || lg.newOnly(x).length);
    const oldBad = O.filter(x => x.verdict !== 'PASS');
    if (!newBad.length) {
      // GM-31: PASSed by a menu click on the old app, PASSes only by a direct open now: the menu was lost in the upgrade
      if (O.every(x => !x.direct) && N.some(x => x.direct)) { tot.menu_lost++; lines.push(`  MENU-LOST ${k}: was clicked, now opened directly (the page works, the menu link is gone)`); }
      if (lg.shared.size) {
        const nb = N.filter(x => x.verdict !== 'PASS').length;
        tot.log_both++;
        lines.push(`  BASELINE DEFECT (runtime log on both sides) ${k}: ` + (nb ? `new not PASS ${nb} of ${N.length}, only on errors the old app's runtime log had at this step: ` : 'the same runtime-log ERROR on the old and the new app: ') + [...lg.shared][0]);
      }
      else if (oldBad.length) { tot.flaky_baseline++; lines.push(`  FLAKY-BASELINE ${k}: old not PASS ${oldBad.length} of ${O.length}, new PASS ${N.length} of ${N.length}`); }
      continue;
    }
    const seen = new Set(oldBad.flatMap(errSig));
    const sigOf = x => [...(x.verdict !== 'PASS' ? errSig({ ...x, errors: lg.unexplained(x) }) : []), ...lg.newOnly(x).map(g => 'runtime-log: ' + g)];
    const first = sigOf(newBad[0])[0];
    if (oldBad.length && newBad.every(x => sigOf(x).every(e => seen.has(e)))) {
      tot.flaky_both++;
      lines.push(`  FLAKY on both ${k}: old not PASS ${oldBad.length} of ${O.length}, new ${newBad.length} of ${N.length}, same error: ${first}`);
      continue;
    }
    tot.regressions++;
    if (O.length === 1 && N.length === 1) { lines.push('  REGRESSION ' + k + ': PASS -> ' + (lg.newOnly(N[0]).length ? (s.verdict === 'PASS' ? '' : s.verdict + ', ') + 'runtime-log ERROR only on the new app: ' + lg.newOnly(N[0])[0] : s.verdict)); continue; }
    const inter = newBad.length < N.length;
    if (inter) tot.intermittent++;
    lines.push(`  REGRESSION${inter ? ` (intermittent: ${newBad.length} of ${N.length})` : ''} ${k}: old PASS ${oldPass} of ${O.length}, `
               + `new not PASS ${newBad.length} of ${N.length}; ` + (oldBad.length ? 'error not seen on the old app: ' : '') + first);
  }
  om.forEach((rs, k) => { const p = rate(rs, 'PASS'); if (p) tot.coverage_lost++; lines.push('  step gone ' + k + ' (was ' + (p === rs.length ? 'PASS' : rs.map(x => x.verdict).join('/')) + ')'); });
  lines.push(`  PASS steps no longer judged (coverage lost): ${tot.coverage_lost}`);
  lines.push(`  menu links lost (clicked on the old app, opened directly now; exit 2): ${tot.menu_lost}`);
  if (tot.flaky_baseline || tot.flaky_both) lines.push(`  flaky: ${tot.flaky_baseline} only on the old app (listed), ${tot.flaky_both} on both (not a regression and not a pass: exit 2; walk again or pin it)`);
  if (logSeen || tot.log_unjudged) lines.push(`  runtime log per step: ${tot.log_both} step(s) with the same ERROR on both sides (baseline defects, listed), ${tot.log_moved} with an ERROR the old app logged at another step (listed), ${tot.log_unjudged} not judged (old walk without the runtime log)` + (tot.log_allowed ? `, ${tot.log_allowed} with an ERROR accepted in the log allow file (listed)` : ''));
  lines.push(`  regressions: ${tot.regressions}` + (tot.intermittent ? ` (${tot.intermittent} intermittent: the error never showed on the old app)` : ''));
  return { lines, tot };
}

// GH-252: the runtime-log side of one step. O, N: the old and new runs. shared: signatures the old walks had at this step
// that a new run has too. explained(x): a not-PASS new run that reached the page and whose every browser error is a client
// error (console, pageerror, mx.ui) sharing a phrase with a shared runtime-log entry of that run; a login form, an error
// dialog, a widget error box or a page not reached are never explained. newOnly(x): the run's signatures the old walks
// never had at this step nor at any other (oldAll; moved: those the old walks had at another step), only when every old run
// that reached the page had its log read (else they are "unjudged").
// --log-allow FILE -> [{ re, why, line }]: "<pattern> # reason" lines on the runtime-log signature; * any text, ? one
// character, the rest literal. A line without a reason is skipped (said on stderr): accepting an error needs it in writing.
function readLogAllow(file) {
  return fs.readFileSync(file, 'utf8').split('\n').flatMap((l, i) => {
    if (!l.trim() || l.trim().startsWith('#')) return [];
    const at = l.indexOf(' #'), pat = (at < 0 ? l : l.slice(0, at)).trim(), why = at < 0 ? '' : l.slice(at + 2).trim();
    if (!why) { console.error(`log allow ${file}:${i + 1}: no "# reason", line ignored`); return []; }
    const re = new RegExp('^' + pat.split('').map(c => c === '*' ? '.*' : c === '?' ? '.' : c.replace(/[.+^${}()|[\]\\]/g, '\\$&')).join('') + '$');
    return [{ re, why, line: i + 1 }];
  });
}

function stepLogJudge(O, N, oldAll, allow) {
  const sigs = x => (x.log && x.log.read && x.log.errors || []);
  const oldSig = new Map(); for (const x of O) for (const g of sigs(x)) oldSig.set(g.sig, g);
  const oldRead = O.some(x => x.log && x.log.read) && O.every(x => !x.landed || (x.log && x.log.read));
  const shared = new Set();
  for (const x of N) for (const g of sigs(x)) if (oldSig.has(g.sig)) shared.add(g.sig);
  const sharedOf = x => sigs(x).filter(g => oldSig.has(g.sig));
  const unexplained = x => (x.errors || []).filter(e => !(CLIENT_ERR.test(e) && sharedOf(x).some(g => sharesPhrase(e, g.text) || sharesPhrase(e, oldSig.get(g.sig).text))));
  const reached = x => !!x.landed && !/^still on /.test(x.landed);
  const explained = x => x.verdict === 'FAIL' && reached(x) && sharedOf(x).length > 0 && (x.errors || []).length > 0 && !unexplained(x).length;
  const elsewhere = g => !oldSig.has(g.sig) && !!oldAll && oldAll.has(g.sig);
  const allowOf = g => (allow || []).find(r => r.re.test(g.sig));
  const fresh = x => oldRead ? sigs(x).filter(g => !oldSig.has(g.sig) && !elsewhere(g)) : [];
  const newOnly = x => fresh(x).filter(g => !allowOf(g)).map(g => g.sig);
  const allowed = new Map(N.flatMap(x => fresh(x).filter(allowOf).map(g => [g.sig, allowOf(g)])));
  const moved = new Set(oldRead ? N.flatMap(x => sigs(x).filter(elsewhere).map(g => g.sig)) : []);
  const unjudged = oldRead ? 0 : new Set(N.flatMap(x => sigs(x).map(g => g.sig))).size;
  return { shared, explained, unexplained, newOnly, moved, unjudged, allowed };
}

// T8R B2-3: a role whose home page is the plan's login page (an API-only role: FSM FSMAPIConsumer, home General.Login_Web)
// signs in and is shown the login page again; that step PASSed as "content". Returns the SKIPPED reason, else null.
function apiOnlyHome(plan, s) {
  return s.via === 'home' && s.page && plan.login_page && s.page === plan.login_page
    ? 'API-only role: its home page is the login page ' + s.page + ', no signed-in home to walk' : null;
}

// AGO1 (walk-and-journeys 1): one role waited 20+ minutes (an informational modal after login, node at 1 % CPU, no
// output) and the pipeline stood still. page.evaluate has no timeout of its own, so one call into a page that never
// answers hangs the walk. Each role now has a time limit: --role-timeout SECONDS, else UPG_SMOKE_ROLE_TIMEOUT, else
// 120 s + 60 s per step (a normal step takes seconds, the slowest legal one about 60). On the limit the role is INVALID
// "role timed out", the steps it finished keep their verdict, the step it was on is INVALID, a screenshot is saved
// (DIR/shots-<Role>/role-timeout.png with --shots, else beside --out) and the walk goes on with the next role.
const TIMED_OUT = Symbol('timed out');
function withTimeout(promise, ms) {
  let tm;
  return Promise.race([promise, new Promise(res => { tm = setTimeout(() => res(TIMED_OUT), ms); })]).finally(() => clearTimeout(tm));
}
function roleLimit(o, nSteps) {
  if (o.roleTimeout > 0) return o.roleTimeout;
  const env = +process.env.UPG_SMOKE_ROLE_TIMEOUT;
  return env > 0 ? env : 120 + 60 * nSteps;
}
// work: a copy of the walker's state at the moment the limit hit -> the role's fields for the results
// planSteps: the role's plan steps; those never reached are listed INVALID "not walked", so a compare does not read them as gone
function roleTimedOut(work, limit, shot, planSteps) {
  const steps = work.steps;
  const cur = steps.find(s => !s.verdict);
  if (cur) { cur.verdict = 'INVALID'; cur.reason = 'role timed out after ' + limit + ' s during this step'; }
  const where = cur ? 'during step "' + cur.caption + '"' : steps.length ? 'after ' + steps.length + ' step(s)' : 'before the first step (login or home)';
  for (const s of (planSteps || []).slice(steps.length))
    steps.push({ caption: s.caption, kind: s.kind, via: s.via, target: s.page || s.microflow, verdict: 'INVALID', reason: 'not walked: the role timed out' });
  return { steps, verdict: 'INVALID', timedOut: true,
           reason: 'role timed out after ' + limit + ' s ' + where + ' (--role-timeout / UPG_SMOKE_ROLE_TIMEOUT)' + (shot ? '; screenshot ' + shot : '; no screenshot') };
}
async function roleTimeoutShot(page, dir, role) {
  if (!dir) return null;
  try {
    const d = path.join(dir, 'shots-' + role); fs.mkdirSync(d, { recursive: true });
    const f = path.join(d, 'role-timeout.png');
    const r = await withTimeout(page.screenshot({ path: f, fullPage: true, timeout: 10000 }).then(() => f, () => null), 15000);
    return r === TIMED_OUT ? null : r;
  } catch (e) { return null; }
}

// One role of one walk: log in, walk its steps. Writes only into `work` ({ steps, verdict, reason, apiOnly });
// the caller copies it into the results, so a walker abandoned by the role timeout cannot change them afterwards.
async function walkRole(page, r, o, plan, shots, cred, work) {
  let errs = [];
  page.on('pageerror', e => errs.push('pageerror: ' + String(e.message).slice(0, 300)));
  page.on('console', m => { if (m.type() === 'error' && !IGNORE_CONSOLE.some(re => re.test(m.text()))) errs.push('console: ' + m.text().slice(0, 300)); });
  const le = await login(page, o.url, cred[0], cred[1], o.timeout, o.loginPath, o.runtimeLog);
  if (le) { work.verdict = 'INVALID'; work.reason = le; return; }
  // GH-252: the open runtime-log window of the step before ({ res, before }); closed before the next step's home page
  const logOn = stepLogSource(o);
  let win = null;
  const closeWin = () => { if (win) { win.res.log = stepLogWindow(win.before, stepLogRead(o)); win = null; } };
  for (const s of r.steps) {
    if (work.stopped) return;   // the role ran out of time: the caller already wrote its verdict
    closeWin();
    const res = { caption: s.caption, kind: s.kind, via: s.via, target: s.page || s.microflow };
    work.steps.push(res);
    if (s.kind === 'microflow' && !o.microflows) { res.verdict = 'SKIPPED'; res.reason = 'microflow (use --microflows)'; continue; }
    const api = apiOnlyHome(plan, s);
    if (api) { res.verdict = 'SKIPPED'; res.reason = api; work.apiOnly = true; continue; }
    try {
      await goHome(page, o.url, o.timeout);
      const homeBad = await page.evaluate(landedOk).catch(e => 'page could not be inspected: ' + String(e.message).split('\n')[0]);
      if (homeBad) { res.verdict = 'FAIL'; res.errors = ['home: ' + homeBad]; continue; }
      await hookErrors(page);
      errs = [];
      const before = await page.evaluate(contentPath);
      if (logOn) win = { res, before: stepLogRead(o) };
      const t0 = Date.now();
      let ce = await clickStep(page, s), l;
      if (ce && s.via === 'menu') {   // GM-31: no menu link, open the target directly
        const du = directUrl(s, o.url);
        let de = null;
        try {
          if (du) await page.goto(du, { waitUntil: 'domcontentloaded' });
          else {
            let tm; const lim = new Promise(r => { tm = setTimeout(() => r('direct open timed out after ' + o.timeout + ' ms'), o.timeout); });
            de = await Promise.race([page.evaluate(openDirect, s), lim]); clearTimeout(tm);
          }
        } catch (e) { de = String(e.message).split('\n')[0]; }
        if (!de) { l = await landed(page, s, before, o.timeout); if (!l.ok) de = 'did not land on the page (' + l.where + ')'; }
        if (de) { res.verdict = 'INVALID'; res.reason = directFailure(ce, de); continue; }
        res.direct = directNote(ce); ce = null;
        try { await hookErrors(page); } catch (e) { res.direct += '; error hook NOT installed after the direct open (' + String(e.message).split('\n')[0] + '): mx.ui.error/exception not captured'; }
      }
      if (ce) { res.verdict = 'INVALID'; res.reason = ce; continue; }
      if (!l) l = await landed(page, s, before, o.timeout);
      const mxErr = await page.evaluate(() => window.__swErrors || []).catch(() => []);
      const dlg = await page.evaluate(() => [...document.querySelectorAll('.mx-dialog-error, .mx-window .alert-danger')].filter(e => e.offsetParent !== null).map(e => e.textContent.trim().slice(0, 200)));
      const bad = await page.evaluate(landedOk).catch(e => 'page could not be inspected: ' + String(e.message).split('\n')[0]);
      res.ms = Date.now() - t0; res.landed = l.where;
      // E2E-14: the step's time window, matched against the API stand-in's request log (apimock.py attribute-smoke)
      res.t0 = new Date(t0).toISOString(); res.t1 = new Date().toISOString();
      res.errors = [...errs, ...mxErr.map(e => 'mx.ui.' + e), ...dlg.map(d => 'dialog: ' + d), ...(bad ? ['landed: ' + bad] : [])];
      res.verdict = l.ok && !res.errors.length ? 'PASS' : 'FAIL';
      if (shots) {
        const d = path.join(shots, 'shots-' + r.role); fs.mkdirSync(d, { recursive: true });
        // E6-17: wait until the page has settled (no progress bar or loading state, DOM stable) before the shot;
        // a page still loading is saved as -LOADING.png, which shotdiff marks INVALID instead of comparing it
        // T7-22: an indicator that stays on a DOM that stands still (empty grid, error page) is -STUCK, not -LOADING
        const st = l.ok ? await settle(page) : { ok: true };
        if (!st.ok) res.screen = (st.stuck ? 'STUCK (' : 'LOADING (') + st.reason + ', ' + st.ms + 'ms)';
        else if (st.topbar) res.screen = 'settled, ' + st.reason;   // B4N1-14: said, so a reader can check the shot
        else if (st.unsettled) res.screen = 'UNSETTLED (' + st.reason + ')';   // GH-254: a ticking DOM, no load time
        const f = 'smoke-' + (s.caption + '-' + (s.page || s.microflow || '')).replace(/[^A-Za-z0-9_.]+/g, '_').slice(0, 90) + (l.ok ? (st.ok ? (st.unsettled ? '-UNSETTLED' : '') : st.stuck ? '-STUCK' : '-LOADING') : '-NOT-REACHED') + '.png';
        clearStaleShots(d, f);
        await page.screenshot({ path: path.join(d, f), fullPage: true }).catch(() => {});
        // NR1-25: the visible text beside the shot, so shotdiff sees a lost caption the pixels hide
        try { fs.writeFileSync(path.join(d, f.replace(/\.png$/, '.txt')), await page.evaluate(() => document.body.innerText)); } catch (e) { /* no sidecar: pixels only */ }
      }
    } catch (e) { res.verdict = 'FAIL'; res.errors = [...errs, 'runner: ' + String(e.message).split('\n')[0]]; }
  }
  if (!work.stopped) closeWin();
}

module.exports = { readLogAllow, stepLogWindow, logErrors, sharesPhrase, stepLogJudge, roleLimit, roleTimedOut, withTimeout, TIMED_OUT, sessionUser, loginFailure, homeErrorFromLog, runtimeLogMark, runtimeLogText, loggedIn, contentPath, homeReady, landedWhere, landedOk, pageSettled, mergeWalks, judge, errSig, apiOnlyHome, args, loginUrl, directUrl, openDirect, directNote, directFailure };
if (require.main === module) (async () => {
  const o = args();
  let results;
  if (o.rejudge) {
    const news = o.rejudge.map(f => JSON.parse(fs.readFileSync(f, 'utf8')));
    results = Object.assign(news[0], { roles: mergeWalks(news.map(n => n.roles)) });
  } else {
    const plan = JSON.parse(fs.readFileSync(o.plan, 'utf8'));
    const { chromium } = loadPlaywright();
    const browser = await chromium.launch(pwLaunchOpts());   // mock keychain, UPG_BROWSER_SPKI, PW_EXECUTABLE (pwlaunch.js)
    results = { url: o.url, plan: o.plan, at: new Date().toISOString(), repeat: o.repeat, roles: [] };
    const walks = [];
    for (let walk = 0; walk < o.repeat; walk++) {
      const roles = []; walks.push(roles);
      const shots = walk === 0 ? o.shots : null;   // the screens rung pairs the first walk's shots
      for (const r of plan.roles) {
        if (o.roles && !o.roles.includes(r.role)) continue;
        const rr = { role: r.role, steps: [] }; roles.push(rr);
        const cred = o.users[r.role];
        if (!cred) { rr.verdict = 'INVALID'; rr.reason = 'no credentials (--user ' + r.role + '=name:pass)'; continue; }
        const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, screen: { width: 1440, height: 900 } }); const page = await ctx.newPage();   // desktop size like run_journeys (config.js): a field app's snippet sends screen.width <= 1280 to the Tablet profile
        try { const st = process.env.UPG_BROWSER_STORAGE ? JSON.parse(process.env.UPG_BROWSER_STORAGE) : null;   // UPG_BROWSER_STORAGE: localStorage a person's browser keeps (same for old and new)
          if (st) await ctx.addInitScript(it => { try { for (const k of Object.keys(it)) if (window.localStorage.getItem(k) === null) window.localStorage.setItem(k, it[k]); } catch (e) {} }, st); } catch (e) { /* bad JSON: no seed */ }
        const work = { steps: [], stopped: false };
        const limit = roleLimit(o, r.steps.length);
        const out = await withTimeout(walkRole(page, r, o, plan, shots, cred, work).then(() => 'done', e => 'runner: ' + String(e && e.message || e).split('\n')[0]), limit * 1000);
        if (out === TIMED_OUT) {
          work.stopped = true;
          const shot = await roleTimeoutShot(page, shots || (o.out ? path.dirname(o.out) : null), r.role);
          Object.assign(rr, roleTimedOut(JSON.parse(JSON.stringify(work)), limit, shot, r.steps));
          await withTimeout(ctx.close().catch(() => {}), 10000);
          continue;
        }
        rr.steps = work.steps; if (work.apiOnly) rr.apiOnly = true;
        if (out !== 'done') { rr.verdict = 'INVALID'; rr.reason = out; }
        else if (work.verdict) { rr.verdict = work.verdict; rr.reason = work.reason; }
        if (!work.verdict && out === 'done') rr.verdict = roleVerdict(rr);
        await withTimeout(logout(page), 10000);
        await withTimeout(ctx.close().catch(() => {}), 10000);
      }
    }
    await browser.close();
    results.roles = mergeWalks(walks);
  }

  // report
  const count = v => results.roles.reduce((n, r) => n + r.steps.filter(s => s.verdict === v).length, 0);
  const lines = [];
  for (const r of results.roles) {
    lines.push(`== ${r.role}: ${r.verdict}${r.reason ? ' (' + r.reason + ')' : ''}`);
    for (const s of r.steps) lines.push(`  ${s.verdict.padEnd(7)} ${s.via.padEnd(6)} ${s.caption} -> ${s.target}${s.flaky ? ' [not PASS in ' + s.flaky + ' walks]' : ''}${s.landed ? ' [' + s.landed + ', ' + s.ms + 'ms]' : ''}${s.direct ? ' [' + s.direct + ']' : ''}${s.reason ? ' (' + s.reason + ')' : ''}${s.screen ? ' [screen ' + s.screen + ']' : ''}${(s.errors || []).map(e => '\n            ' + e).join('')}${stepLogLines(s)}`);
  }
  const tot = { PASS: count('PASS'), FAIL: count('FAIL'), INVALID: count('INVALID'), SKIPPED: count('SKIPPED'),
                roles_invalid: results.roles.filter(r => r.verdict === 'INVALID').length };
  results.totals = tot;
  lines.push('', `steps: PASS ${tot.PASS}, FAIL ${tot.FAIL}, INVALID ${tot.INVALID}, SKIPPED ${tot.SKIPPED}, direct ${results.roles.reduce((n, r) => n + r.steps.filter(x => x.direct).length, 0)}; roles not run (INVALID): ${tot.roles_invalid}`);
  const logd = results.roles.flatMap(r => r.steps.flatMap(stepRuns)).filter(x => x.log);
  if (logd.length) lines.push(`runtime log per step (GH-252): ${logd.filter(x => x.log.read && x.log.errors.length).length} step run(s) with ERROR lines in their window, ${logd.filter(x => !x.log.read).length} not read; judged against the old walk with --compare`);
  if (o.compare) {
    const olds = o.compare.map(f => JSON.parse(fs.readFileSync(f, 'utf8')));
    const j = judge(olds, results, o.logAllow ? readLogAllow(o.logAllow) : []);
    lines.push('', 'compare with ' + o.compare.join(', ') + ':', ...j.lines);
    Object.assign(tot, j.tot);
  }
  console.log(lines.join('\n'));
  if (o.out && !o.rejudge) fs.writeFileSync(o.out, JSON.stringify(results, null, 1));
  // 1 = something broke; 2 = could not judge everything that was asked (login failed, step INVALID, coverage lost)
  const loginFailed = results.roles.some(r => r.verdict === 'INVALID' && o.users[r.role]);
  const broke = o.compare ? tot.regressions : tot.FAIL;  // with --compare a FAIL that was already FAIL before is not new
  process.exit(broke ? 1 : (!tot.PASS || tot.INVALID || loginFailed || tot.coverage_lost || tot.menu_lost || tot.flaky_both ? 2 : 0));
})().catch(e => { console.error('smokewalk: ' + e.stack); process.exit(2); });
