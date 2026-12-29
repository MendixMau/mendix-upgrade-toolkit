#!/usr/bin/env node
// cockpit_progress.js URL GO [DIR]: a browser on the served cockpit of a run in step 4 of 14 (cockpit_progress_control.sh click). Says what is on the
// first screen at 390x844, whether anything scrolls sideways or is too small to tap, and writes GO so the caller finishes the step: the open
// page has to show it by itself. DIR = keep pictures.
// cockpit_progress.js URL GO stop: two tabs, 390 and 1280, stay open while the run stops for a person (livestop). Their first question for the stamp
// waits until the page is written again. Prints every different state they showed in ten seconds.
const fs = require("fs");
const { chromium } = (() => { for (const m of [process.env.PLAYWRIGHT_DIR, "playwright"]) { try { if (m) return require(m); } catch (_) {} } return {}; })();
const [url, go, dir] = process.argv.slice(2);
(async () => {
  let b; try { b = await chromium.launch({ args: ['--use-mock-keychain', '--password-store=basic'], executablePath: process.env.PW_EXECUTABLE || undefined }); } catch (_) { console.log("SKIP no browser"); return; }
  if (dir === "stop") {
    const went = async () => { for (let i = 0; i < 300 && !fs.existsSync(go + ".went"); i++) await new Promise(r => setTimeout(r, 100)); };
    const look = () => {
      const t = s => { const e = document.querySelector(s); return e ? e.textContent.trim().replace(/\s+/g, " ") : "none"; };
      const n = /(\d+) of 14 steps done/.exec(t(".status"));
      return `strip ${document.querySelectorAll("#prog .pt.done").length}, status ${n ? n[1] : "none"} | ${t("#prog .pnow .pr").slice(0, 60)} | ${t(".act .atext").slice(0, 60)}`;
    };
    const tabs = [];
    for (const [w, h] of [[390, 844], [1280, 800]]) {
      const p = await (await b.newContext({ viewport: { width: w, height: h } })).newPage(), seen = [], errs = []; p.on("pageerror", e => errs.push(e.message));
      await p.route("**/stamp", async r => { await went(); await r.continue().catch(() => {}); });
      await p.goto(url); seen.push(await p.evaluate(look)); tabs.push({ w, p, seen, errs });
    }
    fs.writeFileSync(go, "");
    const see = async () => { for (const { p, seen } of tabs) { const x = await p.evaluate(look).catch(() => null); if (x && !seen.includes(x)) seen.push(x); } };   // null: the tab is between two pages
    while (!fs.existsSync(go + ".went")) { await see(); await new Promise(r => setTimeout(r, 100)); }
    for (const t0 = Date.now(); Date.now() - t0 < 10000;) { await see(); await new Promise(r => setTimeout(r, 100)); }
    for (const { w, seen, errs } of tabs) { seen.forEach((x, i) => console.log(`${w} state ${i + 1}: ${x}`)); console.log(`${w} states: ${seen.length}, script errors: ${errs.length}${errs[0] ? " " + errs[0] : ""}`); }
    await b.close(); return;
  }
  for (const [w, h] of [[1280, 800], [390, 844]]) {
    const p = await (await b.newContext({ viewport: { width: w, height: h }, hasTouch: w < 500, isMobile: w < 500 })).newPage(), errs = [];
    p.on("pageerror", e => errs.push(e.message)); await p.goto(url); await p.waitForTimeout(500);
    console.log(`${w} sideways scroll: ${await p.evaluate(() => document.documentElement.scrollWidth > innerWidth) ? "yes" : "no"}`);
    const r = await p.evaluate(() => {
      const on = s => { const e = document.querySelector(s); if (!e) return "missing"; const q = e.getBoundingClientRect(); return q.height > 0 && q.top >= 0 && q.bottom <= innerHeight ? "visible" : "off screen"; };
      const small = [...document.querySelectorAll("#prog button, #prog summary")].filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.width < 44 || q.height < 44); }).length;
      return { strip: on("#prog .ps"), done: on("#prog .pdone li"), now: on("#prog .pnow .pm"), tiles: document.querySelectorAll("#prog .pt").length, small };
    });
    console.log(`${w} first screen: strip ${r.strip}, just done ${r.done}, now ${r.now}`);
    console.log(`${w} tiles: ${r.tiles}, too small to tap: ${r.small}`);
    if (dir) await p.screenshot({ path: `${dir}/progress-${w}.png` });
    if (w === 390 && r.tiles) {
      await p.locator('#prog .pt[data-step="triage"]').tap(); console.log(`tap: ${await p.locator("#pd-triage").innerText().then(t => t.split("\n").join(" "))}`);
      if (dir) await p.screenshot({ path: `${dir}/progress-${w}-tapped.png` });
      fs.writeFileSync(go, "");
      const ok = await p.waitForFunction(() => /Clicked through the old app/.test((document.querySelector("#prog .pdone li") || {}).textContent || ""), null, { timeout: 10000 }).then(() => true, () => false);   // the tab is left alone: the page reloads itself
      console.log(`finished step shown by itself within 10 s: ${ok ? "yes" : "no"}`);
      if (ok) console.log(`newest: ${await p.locator("#prog .pdone li span").first().innerText()} | tapped step still open: ${await p.locator("#pd-triage").isVisible() ? "yes" : "no"}`);
      if (dir) await p.screenshot({ path: `${dir}/progress-${w}-after.png` });
    } else if (w === 390) { fs.writeFileSync(go, ""); console.log("finished step shown by itself within 10 s: no"); }
    console.log(`${w} script errors: ${errs.length}${errs[0] ? " " + errs[0] : ""}`);
  }
  await b.close();
})().catch(e => { console.log("FAILED " + String(e).split("\n")[0]); process.exit(1); });
