// pwlaunch.js: the Chromium launch options of every walk (smokewalk.js, layoutwalk.js, widgetrender.js, filecheck.js) and of
// doctor.sh's Chromium probe, in one place.
//   const { pwLaunchOpts } = require('./pwlaunch'); const browser = await chromium.launch(pwLaunchOpts());
// Always: no keychain prompt on macOS (a mock keychain and a plain password store). UPG_BROWSER_SPKI (a test broker's key hash,
// bin/natsfixture.py spki): Chromium trusts exactly that key. PW_EXECUTABLE: launch that Chromium instead of the build this
// Playwright pins, as vendor/e2e/helpers.js already did.
// Why (AGO1-SETUP-3, field run AGO1 on macOS): the pinned Chromium download hung behind a proxy while newer builds sat in the
// Playwright cache; PW_EXECUTABLE reached the journeys only, so the smoke walk, layout walk, widget render, file check and the
// doctor still wanted the pinned build. Playwright 1.56.1 with executablePath on a newer build launched there (one Mac).
function pwLaunchOpts(extra) {
  extra = extra || {};
  const args = ['--use-mock-keychain', '--password-store=basic'];
  if (process.env.UPG_BROWSER_SPKI) args.push('--ignore-certificate-errors-spki-list=' + process.env.UPG_BROWSER_SPKI);
  const opts = Object.assign({}, extra, { args: args.concat(extra.args || []) });
  if (process.env.PW_EXECUTABLE) opts.executablePath = process.env.PW_EXECUTABLE;
  return opts;
}
module.exports = { pwLaunchOpts };
if (require.main === module) console.log(JSON.stringify(pwLaunchOpts()));   // controls: print what a launcher gets
