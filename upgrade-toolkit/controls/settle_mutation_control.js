// Control for GH-254 (AGO1): a ticking widget mutates the DOM ~145 times a second; the size-stable window then lands
// between ticks by chance. settle() must say "DOM mutates N/s, no stable window" (unsettled: true) instead of returning
// a chance load time, and a stable page must get exactly the old { ok, ms }. Fake Playwright page plus, when Playwright
// and Chromium are here, a real ticking page. Exit 0 = pass.
const { settle } = require('../bin/settle.js');
const sleep = ms => new Promise(r => setTimeout(r, ms));
// states(i) -> what pageSettled returns at poll i; each poll waits 30 ms of real time
const fake = states => {
  let i = 0;
  return { waitForLoadState: async () => {}, waitForTimeout: async () => sleep(30), evaluate: async () => states(i++) };
};
let fail = 0;
const check = (name, ok, detail) => { if (!ok) fail++; console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}: ${detail}`); };
const plain = r => r.ok === true && Object.keys(r).sort().join(',') === 'ms,ok';
const O = { timeout: 3000, stableMs: 100, mutWaitMs: 300 };
(async () => {
  let r = await settle(fake(i => ({ busy: [], size: 10, mut: i * 5 })), O);
  check('ticking DOM, size still -> unsettled, says the rate', r.ok === true && r.unsettled === true && r.mutPerSec > 0 &&
        /^DOM mutates \d+\/s, no stable window/.test(r.reason) && /not a load time/.test(r.reason), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: 7 })), O);
  check('quiet DOM -> plain { ok, ms }, no field added', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10 })), O);
  check('no mutation count (no observer) -> plain { ok, ms }', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: i < 3 ? 0 : 60 })), O);
  check('one burst, then quiet -> plain { ok, ms }', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: Math.min(i, 8) * 5 })), O);
  check('ticks, then stops within the wait -> plain { ok, ms }', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: Math.floor(i / 3) })), O);
  check('slow ticker (a quiet poll between ticks) -> plain { ok, ms } (documented limit)', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: i * 5 })), Object.assign({ mutOff: true }, O));
  check('SETTLE_MUT_OFF (opts.mutOff) -> plain { ok, ms }', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: 10, mut: i * 5 })), Object.assign({}, O, { mutRate: 1e12 }));
  check('rate under SETTLE_MUT_RATE -> plain { ok, ms }', plain(r), JSON.stringify(r));
  r = await settle(fake(i => ({ busy: [], size: i, mut: i * 5 })), { timeout: 300, stableMs: 100 });
  check('DOM still changing -> not settled, reason unchanged, rate added', r.ok === false && r.reason === 'DOM still changing' &&
        typeof r.mutPerSec === 'number' && !r.unsettled, JSON.stringify(r));
  r = await settle(fake(i => ({ busy: ['mx-progress'], size: 10, mut: i * 5 })), { timeout: 300, stableMs: 100, stuckMs: 100 });
  check('indicator shown while ticking -> stuck as before, not unsettled', r.ok === false && r.stuck === true && !r.unsettled &&
        !('mutPerSec' in r), JSON.stringify(r));
  // the same in a real Chromium: a ticking widget (constant text length, ~140 mutations/s) and a static page
  let pw = null;
  for (const d of [process.env.PLAYWRIGHT_DIR, '/opt/node-tools/node_modules/playwright', 'playwright'].filter(Boolean)) { try { pw = require(d); break; } catch (e) { /* next */ } }
  let browser = null;
  try { if (pw) browser = await pw.chromium.launch({ args: ['--use-mock-keychain', '--password-store=basic'] }); } catch (e) { browser = null; }
  if (browser) {
    const TICK = '<div class="mx-placeholder"><h1>Monitor</h1><span id="t">0</span></div>' +
      '<script>let i = 0; setInterval(() => { document.getElementById("t").textContent = String(i++ % 10); }, 7);</script>';
    const CASES = [
      ['ticking widget page -> unsettled', TICK, x => x.ok === true && x.unsettled === true && x.mutPerSec >= 20 && /^DOM mutates \d+\/s, no stable window/.test(x.reason)],
      ['static page -> plain { ok, ms }', '<div class="mx-placeholder"><h1>Contents</h1><div>Modules</div></div>', plain],
    ];
    for (const [n, html, want] of CASES) {
      const page = await browser.newPage();
      await page.setContent('<!doctype html><body>' + html + '</body>');
      const x = await settle(page, { timeout: 5000, mutWaitMs: 1000 });
      check(n + ' (chromium)', !!want(x), JSON.stringify(x));
      await page.close();
    }
    await browser.close();
  } else console.log('note  settle ticking: no Playwright/Chromium here, fake page only');
  process.exit(fail ? 1 : 0);
})();
