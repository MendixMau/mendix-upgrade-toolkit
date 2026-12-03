// Fake Playwright for the smokewalk runtime-log controls (GH-252, AGO1 walk-and-journeys 2). No browser: every call answers
// at once and every step lands. When the walk lands on Shop/Orders_Overview.page.xml it appends the lines of each file in
// FAKE_RTLOG_ADD (colon-separated) to the runtime log FAKE_RTLOG, as the app would while serving that page, and, when
// FAKE_CONSOLE is set, sends that text as a console error inside the step's wait (the new app in the field report; on the
// old app the same client error came after the wait, so it is left unset there). FAKE_RTLOG_PAGE writes the lines on
// another page instead (a background ERROR the old app logged during another step). Loaded through PLAYWRIGHT_DIR.
'use strict';
const fs = require('fs');
function fakePage() {
  const on = { console: [], pageerror: [] };
  const loc = { first: () => loc, nth: () => loc, filter: () => loc, isVisible: async () => true, count: async () => 1, waitFor: async () => {}, click: async () => {} };
  return {
    on(ev, cb) { (on[ev] = on[ev] || []).push(cb); }, url: () => 'http://fake/index.html', locator: () => loc,
    goto: async () => {}, waitForTimeout: async () => {}, waitForLoadState: async () => {},
    fill: async () => {}, click: async () => {},
    waitForFunction: async (fn, arg) => {
      if (fn && fn.name === 'landedWhere' && arg && arg.want === (process.env.FAKE_RTLOG_PAGE || 'Shop/Orders_Overview.page.xml')) {
        for (const f of (process.env.FAKE_RTLOG_ADD || '').split(':').filter(Boolean)) fs.appendFileSync(process.env.FAKE_RTLOG, fs.readFileSync(f, 'utf8'));
        if (process.env.FAKE_CONSOLE) for (const cb of on.console) cb({ type: () => 'error', text: () => process.env.FAKE_CONSOLE });
      }
      return { jsonValue: async () => 'content' };
    },
    screenshot: async ({ path }) => { fs.writeFileSync(path, 'fake png'); },
    evaluate: async (fn) => {
      const n = fn && fn.name;
      if (n === 'pageSettled') return { busy: [], size: 1, topbar: [], text: 1 };
      if (n === 'contentPath') return 'Shop/Home_Overview.page.xml';
      if (n === 'landedOk') return null;
      const src = String(fn);
      if (/__swErrors \|\|/.test(src) || /querySelectorAll\('\.mx-dialog-error, \.mx-window \.alert-danger'\)/.test(src)) return [];
      if (/innerText/.test(src)) return 'Orders';
      return null;
    },
  };
}
module.exports = { chromium: { launch: async () => ({
  newContext: async () => ({ addInitScript: async () => {}, newPage: async () => fakePage(), close: async () => {} }),
  close: async () => {},
}) } };
