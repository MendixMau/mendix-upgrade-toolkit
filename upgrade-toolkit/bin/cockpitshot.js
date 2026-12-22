#!/usr/bin/env node
// cockpitshot.js: put the cockpit page, and a picture of its top, in a folder the harness can send files from.
// Why: in a cloud session COCKPIT.html is served on 127.0.0.1 inside the container, so the person never sees it (11.18 field run).
//   node bin/cockpitshot.js --work W --to DIR [--shot] [--width 390]
// Copies the page (UPG_COCKPIT_OUT, else W/COCKPIT.html) to DIR/COCKPIT.html; --shot also writes DIR/COCKPIT.png (status line,
// open decision, the step it is at; it ends where the "Matrix and proof" part of the page begins). When to send which: SKILL.md "Show the page".
// Prints `cockpitshot: page FILE`, or `cockpitshot: unchanged ...` when DIR already holds this page (then send nothing),
// and `cockpitshot: picture FILE` or `cockpitshot: no picture (why)`.
// Exit is always 0: no page and no picture may ever stop a run. Browser: pwlaunch.js (PW_EXECUTABLE), as every walk.
const fs = require('fs'), os = require('os'), path = require('path'), { pathToFileURL } = require('url');
const say = s => console.log('cockpitshot: ' + s);
const first = e => String((e && e.message) || e).split('\n')[0].slice(0, 160);

function args(argv) {
  const o = { width: 390 };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--shot') o.shot = true;
    else if (/^--(work|to|width)$/.test(argv[i])) o[argv[i].slice(2)] = argv[++i];
    else throw new Error('unknown argument ' + argv[i]);
  }
  if (!o.work || !o.to) throw new Error('needs --work W and --to DIR');
  if (!(+o.width > 0)) throw new Error('--width needs a number above 0');
  return o;
}
function loadPlaywright() {
  const dirs = [process.env.PLAYWRIGHT_DIR, path.join(os.homedir(), 'mendix-playwright/node_modules/playwright'), 'playwright'].filter(Boolean);
  for (const d of dirs) { try { return require(d); } catch (e) { /* next */ } }
  throw new Error('playwright not found, set PLAYWRIGHT_DIR');
}
// the page as the person reads it: its write time and the clocks in its header ("23 h 38 waiting for you", cockpitpage.dur) are no change
const read = f => { try { return fs.readFileSync(f, 'utf8'); } catch (e) { return null; } };
const gist = t => t && t.replace(/\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?Z?/g, '').replace(/\d{1,2} [A-Z][a-z]{2} \d\d:\d\d UTC/g, '')
  .replace(/(< 1 min|\d+ min|\d+ h( \d\d)?)(?= (machine time|waiting for you|waited for you|since start|start to end))/g, '');

async function picture(page, png, o) {
  const { pwLaunchOpts } = require('./pwlaunch');
  const browser = await loadPlaywright().chromium.launch(pwLaunchOpts({ timeout: 30000 }));
  try {
    const p = await browser.newPage({ viewport: { width: +o.width, height: 1000 }, deviceScaleFactor: 2 });
    await p.goto(pathToFileURL(page).href, { waitUntil: 'load', timeout: 20000 });
    const end = await p.evaluate(() => { const f = document.querySelector('details.fold'); return f ? f.getBoundingClientRect().top + scrollY : 0; });
    await p.screenshot({ path: png, fullPage: true, timeout: 20000, clip: { x: 0, y: 0, width: +o.width, height: Math.min(Math.max(end, 600), 3000) } });
  } finally { await browser.close().catch(() => {}); }
}

(async () => {
  const o = args(process.argv.slice(2));
  const src = process.env.UPG_COCKPIT_OUT || path.join(o.work, 'COCKPIT.html');
  const out = path.resolve(o.to, 'COCKPIT.html'), png = path.resolve(o.to, 'COCKPIT.png');
  const now = read(src);
  if (now === null) return say(`no page (${src} is not there yet)`);
  if (path.resolve(src) === out) throw new Error('--to is the folder the page is written in; name another one');
  const same = gist(read(out)) === gist(now);
  if (!same) { fs.mkdirSync(o.to, { recursive: true }); fs.rmSync(png, { force: true }); fs.writeFileSync(out, now); }
  say(same ? `unchanged since the last copy (${out}), do not send the page again` : `page ${out}`);
  if (!o.shot) return;
  try { await picture(out, png, o); say(`picture ${png}`); } catch (e) { fs.rmSync(png, { force: true }); say(`no picture (${first(e)}); send the page only`); }
})().catch(e => say(`nothing written (${first(e)})`));
