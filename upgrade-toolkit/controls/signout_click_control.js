// Control for PT1: which element a sign-out step really clicks, in a real browser, on a page where another widget has the
// sign-out's name. argv: the generated Popup sign-out journey, and optionally another journey-verbs.js. The steps are run as the engine
// runs them ("menu" -> V.menu; "click" -> V.signOut when the step has signOut, else V.topmost). The pop-up menu's markup is the
// captured shape (fixtures/popupmenu-captured.html). Prints "<case>: clicked <what>"; nothing here decides pass or fail.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const V = require(path.resolve(process.argv[3] || path.join(__dirname, '../bin/journey-verbs.js')));
const gen = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).steps[0].actions;

const btn = (name, text, says) => `<button class="btn mx-button mx-name-${name}" onclick="log.push('${says || text}')">${text}</button>`;
const POPUP = (item) => `<div class="popupmenu"><div class="popupmenu-trigger" onclick="document.getElementById('m').innerHTML=
  document.getElementById('t').innerHTML"><div class="mx-name-container1 btn">Me</div></div><div class="widget-popupmenu-root" id="m"></div></div>
  <template id="t"><ul class="popupmenu-menu mx-name-pop_upMenu1"><li class="popupmenu-custom-item">${item}</li></ul></template>`;
const PAGE = (layout, page) => `<body><script>var log = []</script><div class="mx-placeholder"><header>${layout}</header>
  <main class="mx-placeholder"><div class="mx-placeholder"><div class="mx-page">${page}</div></div></main></div></body>`;
const DEL = btn('actionButton2', 'Delete all orders'), OUT = btn('actionButton2', 'Sign out');

(async () => {
  const browser = await chromium.launch(require('../bin/pwlaunch.js').pwLaunchOpts());
  const run = async (name, html, acts, between) => {
    const page = await browser.newPage();
    await page.setContent(html);
    let err = '';
    try {
      for (const a of acts) {
        if (a.do === 'menu') { await V.menu(page, a); continue; }
        const el = a.signOut && V.signOut ? await V.signOut(page, { waitMs: 600, ...a }) : await V.topmost(page, a.widget);
        if (between) await page.evaluate(between);
        await el.click({ force: true, timeout: 1500 });
      }
    } catch (e) { err = ' | stopped: ' + e.message.split('\n')[0]; }
    const log = await page.evaluate(() => log);
    console.log(`${name}: clicked ${log.join(', ') || 'nothing'}${err}`);
    await page.close();
  };
  const icon = [{ do: 'click', widget: 'actionButton2', signOut: { texts: [] } }];
  const text = [{ do: 'click', widget: 'actionButton2', signOut: { texts: ['Sign out', 'Afmelden'] } }];
  await run('generated, menu item and page button share the name', PAGE(POPUP(OUT), DEL), gen);
  await run('generated, the menu lost its sign-out', PAGE(POPUP(btn('actionButton7', 'Help')), DEL), gen);
  await run('hand-written, menu step then a plain click', PAGE(POPUP(OUT), DEL), [{ do: 'menu', widget: 'pop_upMenu1' }, { do: 'click', widget: 'actionButton2' }]);
  await run('only the namesake on screen', PAGE('', DEL), text);
  await run('two sign-outs on screen', PAGE(OUT, OUT), text);
  await run('other language, icon glyph and capitals', PAGE(btn('actionButton2', '<span>\uE012</span> AFMELDEN', 'Afmelden'), DEL), text);
  await run('icon sign-out alone', PAGE(btn('actionButton2', '<i>\uE012</i>', 'icon'), ''), icon);
  const TIP = (attr) => `<button class="btn mx-button mx-name-actionButton2" ${attr} onclick="log.push('icon')"><i>\uE012</i></button>`;
  await run('icon with a sign-out tooltip', PAGE(TIP('title="Uitloggen"'), ''), icon);
  await run('icon with another tooltip', PAGE(TIP('title="Delete all orders"'), ''), icon);
  await run('icon with another aria-label', PAGE(TIP('aria-label="Log out all users"'), ''), icon);
  await run('icon expected, a button with text on screen', PAGE('', DEL), icon);
  await run('icon expected, two on screen', PAGE(btn('actionButton2', '', 'icon'), DEL), icon);
  await run('page redrawn before the click', PAGE(OUT, DEL), text, () => { document.querySelector('header').innerHTML = ''; });
  await browser.close();
})().catch((e) => { console.log('FAIL ' + e.message); process.exit(1); });
