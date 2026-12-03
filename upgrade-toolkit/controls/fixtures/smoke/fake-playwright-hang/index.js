// Fake Playwright for the smokewalk role-timeout controls (AGO1 walk-and-journeys 1). No browser: every call answers at
// once, except that for the user "hang" a page.evaluate after the login never answers (page.evaluate has no timeout of
// its own; the field walk waited 20+ minutes on one role). Loaded through PLAYWRIGHT_DIR.
'use strict';
const never = () => new Promise(() => {});
function fakePage() {
  let user = null, signedIn = false;
  const loc = { first: () => loc, nth: () => loc, filter: () => loc, isVisible: async () => true, count: async () => 1, waitFor: async () => {}, click: async () => {} };
  return {
    on() {}, url: () => 'http://fake/index.html', locator: () => loc,
    goto: async () => {}, waitForTimeout: async () => {}, waitForLoadState: async () => {},
    fill: async (sel, v) => { if (sel === '#usernameInput') user = v; },
    click: async () => { signedIn = true; },
    waitForFunction: async () => ({ jsonValue: async () => 'content' }),
    screenshot: async ({ path }) => { require('fs').writeFileSync(path, 'fake png'); },
    evaluate: async (fn) => {
      if (signedIn && user === 'hang') return never();
      const n = fn && fn.name;
      if (n === 'pageSettled') return { busy: [], size: 1, topbar: [], text: 1 };
      if (n === 'contentPath') return 'P/Home.page.xml';
      if (n === 'landedOk') return null;
      const src = String(fn);
      if (/__swErrors \|\|/.test(src) || /querySelectorAll\('\.mx-dialog-error, \.mx-window \.alert-danger'\)/.test(src)) return [];
      if (/innerText/.test(src)) return 'Home';
      return null;
    },
  };
}
// the open browser keeps node alive, as a real browser connection does (otherwise a hung walk would just exit 0)
module.exports = { chromium: { launch: async () => {
  const alive = setInterval(() => {}, 1000);
  return {
    newContext: async () => ({ addInitScript: async () => {}, newPage: async () => fakePage(), close: async () => {} }),
    close: async () => { clearInterval(alive); },
  };
} } };
