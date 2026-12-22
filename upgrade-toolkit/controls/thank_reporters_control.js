// thank_reporters_control.js WORKFLOW.yml CASE: runs the script of .github/workflows/thank-reporters.yml as written, with a stand-in GitHub.
// Prints what it posts ("POST #10 PR#1 @rita") and what the script logs.
const fs = require('fs');
const [wf, name] = process.argv.slice(2);
const text = fs.readFileSync(wf, 'utf8').split('\n');
const from = text.findIndex(l => /^\s+script: \|\s*$/.test(l));
if (from < 0) { console.log('no script block in ' + wf); process.exit(2); }
const code = text.slice(from + 1).map(l => l.slice(12)).join('\n');

const now = new Date().toISOString();
const pr = (number, body) => ({ number, body, title: `change ${number}`, merged_at: now, updated_at: now, merge_commit_sha: 'abcdef1234' });
const by = (login, body) => ({ user: { login }, body });
const MARK = '<!-- thank-reporters:PR#7 -->\nThank you';
const issue = { state: 'closed', user: { login: 'rita', type: 'User' }, comments: [] };
const CASES = {
  closed: { prs: [pr(1, 'Fixes #10')], issues: { 10: issue } },
  'two-prs': { prs: [pr(2, 'Fixes #10'), pr(1, 'Fixes #10')], issues: { 10: issue } },
  // GitHub's comment list can lag behind the comment just posted
  'two-prs-lag': { prs: [pr(2, 'Fixes #10'), pr(1, 'Fixes #10')], issues: { 10: issue }, lag: true },
  'thanked-bot': { prs: [pr(1, 'Fixes #10')], issues: { 10: { ...issue, comments: [by('github-actions[bot]', MARK)] } } },
  'thanked-owner': { prs: [pr(1, 'Fixes #10')], issues: { 10: { ...issue, comments: [by('boss', MARK)] } } },
  'marker-by-other': { prs: [pr(1, 'Fixes #10')], issues: { 10: { ...issue, comments: [by('someone', MARK)] } } },
  open: { prs: [pr(1, 'This does not fix #10.\n> Fixes #11')], issues: { 10: { ...issue, state: 'open' }, 11: { ...issue, state: 'open' } } },
};
const c = CASES[name];
if (!c) { console.log('unknown case ' + name); process.exit(2); }
const posted = [];
const rest = {
  pulls: { list: async () => ({ data: c.prs }) },
  issues: {
    get: async ({ issue_number: n }) => { if (!c.issues[n]) throw Object.assign(new Error('Not Found'), { status: 404 }); return { data: c.issues[n] }; },
    listComments: async ({ issue_number: n }) => ({ data: [...c.issues[n].comments, ...(c.lag ? [] : posted.filter(p => p.n === n))] }),
    createComment: async ({ issue_number: n, body }) => {
      posted.push({ n, ...by('github-actions[bot]', body) });
      console.log(`POST #${n} ${(body.match(/PR#\d+/) || [''])[0]} ${(body.match(/@[\w-]+/) || [''])[0]}`);
    },
  },
};
const paginate = Object.assign(async (fn, p) => (await fn(p)).data, { iterator: async function* (fn, p) { yield await fn(p); } });
const core = { info: m => console.log(m), warning: m => console.log('warning: ' + m), setFailed: m => { console.log('failed: ' + m); process.exitCode = 1; } };
process.env.HOURS = '48';
const Fn = Object.getPrototypeOf(async () => {}).constructor;
new Fn('github', 'context', 'core', code)({ rest, paginate }, { repo: { owner: 'boss', repo: 'r' }, eventName: 'push' }, core)
  .then(() => console.log(`posted: ${posted.length}`), e => { console.log('crashed: ' + e.message); process.exitCode = 1; });
