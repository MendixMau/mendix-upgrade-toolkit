'use strict';
// layout_widget_click_control.js: T29, which element the click of a LAYOUT widget's journey lands on when the page has a widget
// of the same name, and what the journey says when that cannot be told. Runs the real patched engine in a real browser.
//
//   node layout_widget_click_control.js <engine dir made by run_journeys.py --patch-engine>   (NODE_PATH must reach playwright)
//
// fixtures/layoutwidget/topbar-10.24.html and topbar-11.18.html are CAPTURED from the running field app (Purchase Request, before
// and after 10.24 -> 11.18, both on the React client), cut down to the chain of elements around image2 and container6: tags and
// classes only, no text, no data. Both names are there twice, in the top bar and in the page's hero. The other cases are those
// captures changed in one place, said per case; the Dojo one follows the client's source and was not captured.
// The rows of a list in the bar are made up in the shape of the client's list view and Data grid 2; the field app has none there.
// The page writes what was clicked. One line per case: "ok <case>: <what happened>" or "FAIL ..."; exit 1 on any FAIL.
const { spawn } = require('child_process');
const fs = require('fs'), http = require('http'), os = require('os'), path = require('path');
const FX = path.join(__dirname, 'fixtures', 'layoutwidget');
const OLD = fs.readFileSync(path.join(FX, 'topbar-10.24.html'), 'utf8'), NEW = fs.readFileSync(path.join(FX, 'topbar-11.18.html'), 'utf8');
const swap = (h, a, b) => { if (h.split(a).length !== 2) throw new Error(`fixture: ${a} is there ${h.split(a).length - 1} times`); return h.replace(a, b); };

const LOGO = '<img class="mx-image mx-name-image2 navbar-brand-image-wrapper">';
const PH = '<div class="mx-placeholder">';
const hidden = (h) => swap(h, LOGO, LOGO.replace('<img', '<img style="display:none"'));
const DIALOG = `<div class="modal-dialog mx-window" style="position:fixed;top:0;right:0;background:#fff;z-index:9"><div class="mx-placeholder"><div class="mx-name-image2 indialog"></div></div></div>`;
// a list in the top bar with the same button in each row, beside the page's namesake (the hero photo)
const item = (more = '') => `<li class="mx-listview-item"><button class="mx-name-image2">x</button>${more}</li>`;
const list = (rows, name = 'listView1') => `<div class="mx-listview mx-name-${name}"><ul class="mx-listview-list">${rows}</ul></div>`;
const bar = (h) => swap(NEW, LOGO, h);
const LATE = `<script>setTimeout(() => { document.querySelector('.mx-listview-list').innerHTML = ${JSON.stringify(item() + item())}; }, 4000)</script>`;
const COVER = '<div class="veil" style="position:absolute;inset:0;z-index:5"></div>';
const gridRow = '<div class="tr" role="row"><div class="td" role="gridcell"><button class="mx-name-image2">x</button></div></div>';
const OLDPAGE = '<div style="display:none"><div class="mx-placeholder"><div class="mx-placeholder"></div></div></div>'; // a page not on screen
// [case, html, widget, expected verdict, expected click or part of the reason, the list the journey names]
const CASES = [
  ['10.24 capture, image2', OLD, 'image2', 'PASS', 'clicked in the top bar'],
  ['10.24 capture, container6', OLD, 'container6', 'PASS', 'clicked in the top bar'],
  ['11.18 capture, image2', NEW, 'image2', 'PASS', 'clicked in the top bar'],
  ['11.18 capture, container6', NEW, 'container6', 'PASS', 'clicked in the top bar'],
  ['whole layout in one more placeholder (Dojo client, from its source)', `<div class="mx-placeholder" data-mx-placeholder="main">${swap(OLD, PH, '<div data-mx-placeholder="Layout.Main">')}</div>`, 'image2', 'PASS', 'clicked in the top bar'],
  ['page content one placeholder deeper (a layout based on a layout)', swap(NEW, PH, PH + PH) + '</div>', 'image2', 'PASS', 'clicked in the top bar'],
  ['a dialog with the same name is open', NEW + DIALOG, 'image2', 'PASS', 'clicked in the top bar'],
  ['the logo is hidden', hidden(NEW), 'image2', 'FAIL', "the layout shows none (1 with that name in the page's own content, not clicked): not visible; nothing clicked"],
  ['two logos in the layout', swap(NEW, LOGO, LOGO + LOGO), 'image2', 'INVALID', '2 shown widgets of the layout have that name: cannot tell which one is meant; nothing clicked'],
  ['no layout placeholder on the page', swap(NEW, PH, '<div>'), 'image2', 'INVALID', "the page has no layout placeholder: cannot tell the layout's widget from the page's own (2 shown); nothing clicked"],
  ['a list in the layout, 3 rows', bar(list(item() + item() + item())), 'image2', 'PASS', 'clicked in the top bar', 'listView1'],
  ['a list in the layout, the journey names no list', bar(list(item() + item())), 'image2', 'PASS', 'clicked in the top bar'],
  ['a data grid 2 in the layout, 2 rows', bar(`<div class="widget-datagrid mx-name-grid1"><div role="grid">${gridRow}${gridRow}</div></div>`), 'image2', 'PASS', 'clicked in the top bar', 'grid1'],
  ['a list in each row of a list', bar(list(`<li class="mx-listview-item">${list(item() + item())}</li>`.repeat(2), 'outer')), 'image2', 'PASS', 'clicked in the top bar', 'listView1'],
  ['a list in the layout and a logo with that name', bar(list(item() + item()) + LOGO), 'image2', 'PASS', 'clicked in the top bar', 'listView1'],
  ['a list in the layout, its button is covered', bar(list(item(COVER) + item(COVER))), 'image2', 'FAIL', 'actions completed', 'listView1'],
  ['the list in the layout is empty, a logo has that name', bar(list('') + LOGO), 'image2', 'INVALID', 'the list listView1 shows none, only a namesake outside it; nothing clicked', 'listView1'],
  ['the list in the layout gets its rows later, a logo has that name', bar(list('') + LOGO) + LATE, 'image2', 'PASS', 'clicked in the top bar', 'listView1'],
  ['two of that name in one row', bar(list(item('<button class="mx-name-image2">y</button>'))), 'image2', 'INVALID', '2 shown widgets of the layout', 'listView1'],
  ['two lists in the layout', bar(list(item()) + list(item(), 'listView2')), 'image2', 'INVALID', '2 shown widgets of the layout'],
  ['a page not on screen has deeper placeholders', swap(NEW, PH, OLDPAGE + PH), 'image2', 'PASS', 'clicked in the top bar'],
  ['the same, and the logo is hidden', swap(hidden(NEW), PH, OLDPAGE + PH), 'image2', 'FAIL', 'the layout shows none (1 with that name'],
];
const PAGE = (h) => `<!doctype html><html><head><title>x</title><style>div,img{min-width:24px;min-height:24px;position:relative}</style></head><body>${h}
<input type="password"><p id="said"></p><script>
document.addEventListener('click', (e) => { const w = e.target.closest('[class*="mx-name-"]'); if (!w) return;
  document.getElementById('said').textContent += 'clicked in ' + (e.target.closest('.modal-dialog') ? 'the dialog' : e.target.closest('li + li, .tr + .tr') ? 'a later row' : e.target.matches('.mx-listview ~ img') ? 'the logo beside the list' : e.target.closest('.region-topbar') ? 'the top bar' : 'the page') + '. '; }, true);
</script></body></html>`;

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'layoutwidget-'));
const eng = path.join(tmp, 'engine'); // a copy: this control's config file must not land in the caller's
fs.cpSync(path.resolve(process.argv[2]), eng, { recursive: true });
fs.writeFileSync(path.join(eng, 'project.config.js'), `module.exports = { root: ${JSON.stringify(tmp)}, mpr: null, mxcli: 'mxcli', dsCss: null, defaultPort: '1',
  readySelectors: ['.mx-page'], NAV: {}, TARGETS: { 'full-app': [] }, credentials: () => ({ user: 'x', pass: 'x', fallbackUser: '', fallbackPass: '' }) };`);
async function walk([name, html, widget, want, says, within], i) {
  const srv = http.createServer((q, r) => { r.setHeader('content-type', 'text/html'); r.end(PAGE(html)); });
  await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
  const f = path.join(tmp, `lw${i}.journey.json`);
  fs.writeFileSync(f, JSON.stringify({ id: `lw${i}`, title: name, persona: 'x', steps: [{ name: 'click', actions: [{ do: 'click', widget, layout: true, within }], ui: { ready: '.mx-page', textPresent: ['clicked in the top bar.'] } }] }));
  const p = spawn(process.execPath, [path.join(eng, 'journey-runner.js'), f], { cwd: eng, env: { ...process.env, APP_PORT: String(srv.address().port), APP_URL: `http://127.0.0.1:${srv.address().port}`, LOGIN_PATH: '/', UPG_ANONYMOUS: '1', TEST_USER: 'x', TEST_PASS: 'x', FALLBACK_USER: '' } });
  let out = '';
  for (const s of [p.stdout, p.stderr]) s.on('data', (d) => { out += d; });
  await new Promise((ok) => p.on('close', ok));
  srv.close();
  out = out.replace(/\x1b\[\d*m/g, '').replace(/^(\s*)INVL\b/gm, "$1INVALID");
  const line = out.split('\n').find((l) => /click: page says "clicked/.test(l)) || out.split('\n').find((l) => /click: actions completed/.test(l)) || '';
  const got = (line.match(/^\s*(PASS|FAIL|INVALID)\b/) || [])[1];
  const ok = got === want && line.includes(says);
  return { ok, text: `${ok ? 'ok' : 'FAIL'} ${name}: ${line.trim().replace(/\s+/g, ' ') || 'no verdict: ' + out.trim().split('\n').slice(-3).join(' / ')}` };
}

(async () => {
  let bad = 0;
  for (let i = 0; i < CASES.length; i += 4) {
    for (const r of await Promise.all(CASES.slice(i, i + 4).map((c, k) => walk(c, i + k)))) { console.log(r.text); if (!r.ok) bad++; }
  }
  fs.rmSync(tmp, { recursive: true, force: true });
  process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
