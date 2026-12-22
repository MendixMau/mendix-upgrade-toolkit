#!/usr/bin/env node
// cockpit_click.js URL COPY NAME [DIR]: a phone-width browser on the served cockpit and on a copy of the page opened from disk
// (build_owner_control.sh click). Says what a person sees there, and answers the first question. DIR = keep pictures.
const { chromium } = (() => { for (const m of [process.env.PLAYWRIGHT_DIR, "playwright"]) { try { if (m) return require(m); } catch (_) {} } return {}; })();
const [url, copy, name, dir] = process.argv.slice(2);
(async () => {
  let b; try { b = await chromium.launch({ args: ['--use-mock-keychain', '--password-store=basic'], executablePath: process.env.PW_EXECUTABLE || undefined }); } catch (_) { console.log("SKIP no browser"); return; }
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const p = await ctx.newPage(), shot = async n => { if (dir) await p.screenshot({ path: `${dir}/${n}.png` }); };
  const card = p.locator("dialog.qdlg[open] .qcard"), field = card.locator("input.byname"), msg = card.locator("[data-qmsg]");
  const wide = async w => console.log(`${w} sideways scroll: ${await p.evaluate(() => document.documentElement.scrollWidth > innerWidth) ? "yes" : "no"}`);
  await p.goto("file://" + copy); await wide("copy");
  await p.locator(".resolve.big").tap();
  console.log(`copy: ${await card.locator(".qopts button").count()} answer buttons; says: ${(await card.locator(".chatonly").allInnerTexts()).join(" ") || "nothing"}`);
  await shot("copy"); await p.locator("dialog[open] .qclose").tap();
  console.log(`copy closes: ${await p.locator("dialog[open]").count() === 0 ? "yes" : "no"}`);
  await p.goto(url); await p.waitForFunction(() => !document.querySelector(".qcard button[data-choice]:disabled")); await wide("served");
  const open = async () => { await p.locator(".resolve.big").tap(); await card.waitFor(); };
  await open(); console.log(`name field: ${await field.count() && await field.isVisible() ? "shown" : "hidden"}`); await shot("served");
  const go = async () => { await card.locator("button[data-choice]").first().tap(); };
  if (await field.count() && await field.isVisible()) {
    await go(); console.log(`empty name: ${await msg.innerText()}`);
    await field.fill(name); await p.reload(); await p.waitForFunction(() => !document.querySelector(".qcard button[data-choice]:disabled")); await open();
    console.log(`after a reload: ${await field.inputValue()}`); await shot("named");
  }
  await go(); await p.waitForFunction(() => /^(Saved|Not saved)/.test((document.querySelector("dialog[open] [data-qmsg]") || {}).textContent || ""), null, { timeout: 20000 });
  console.log(`answer: ${await msg.innerText()}`);
  await b.close();
})().catch(e => { console.log("FAILED " + String(e).split("\n")[0]); process.exit(1); });
