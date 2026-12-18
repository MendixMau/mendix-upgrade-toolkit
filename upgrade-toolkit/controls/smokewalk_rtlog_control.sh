#!/usr/bin/env bash
# GH-252 (AGO1 walk-and-journeys 2) helper for run-controls.sh: an old and a new smoke walk against the fake Playwright in
# fixtures/smoke/fake-playwright-rtlog, each with its own runtime log (start.log plus the lines the fake app writes while
# the Orders step is open), then the new walk compared with the old one. Prints both walks' compare output and "rc N".
#   smokewalk_rtlog_control.sh BIN FIXTURES/smoke WORKDIR CASE
# CASE: shared      same ERROR on both sides; the new app's console error comes inside the wait (the field report)
#       newonly     an ERROR only on the new side, page PASS in the browser
#       unexplained same ERROR on both sides, plus a console error that is not that ERROR
#       oldnolog    the old walk had no runtime log; the new one has the shared ERROR and the console error
#       nolog       neither walk has a runtime log (the behaviour before GH-252)
#       logcmd      as shared, the new walk reads the log through UPG_RUNTIME_LOG_CMD (the pipeline's route)
#       deep        a 50-frame trace: the old app's ERROR is caused by an NPE, the new one's (same top line) by a refused
#                   database connection, and the new console error quotes the shared top line
#       otherstep   a background ERROR the old app logged during Inbox and the new app during Orders
#       allowed     as newonly, compared with --log-allow: a line matching the new ERROR, with a reason
#       allownoreason as allowed, the line has no "# reason"
#       allowother  as allowed, the line matches another ERROR
#       unit        no walk: the step window and the explanation rules on the fixture log, one "name: value" line each
set -u
B=$1; SF=$(cd "$2" && pwd); W=$3; CASE=$4; R=$SF/rtlog
rm -rf "$W"; mkdir -p "$W"
DEC="An error occurred while executing an action of Shop.Orders_Overview: Not parsable to Decimal: '7,20'"
walk() { # walk SIDE ADD CONSOLE LOG(yes|no|cmd) [compare args]
  local side=$1 add=$2 con=$3 lg=$4; shift 4
  cp "$R/start.log" "$W/$side.log"
  local la=(); [ "$lg" = yes ] && la=(--runtime-log "$W/$side.log")
  local ev=(env -u UPG_RUNTIME_LOG_CMD); [ "$lg" = cmd ] && ev=(env "UPG_RUNTIME_LOG_CMD=cat $W/$side.log")
  "${ev[@]}" PLAYWRIGHT_DIR="$SF/fake-playwright-rtlog" FAKE_RTLOG="$W/$side.log" FAKE_RTLOG_ADD="$add" FAKE_CONSOLE="$con" \
    node "$B/smokewalk.js" --plan "$R/plan.json" --url http://fake --user Clerk=clerk:x --repeat 1 ${la[@]+"${la[@]}"} --out "$W/$side.json" "$@"
}
case "$CASE" in
  shared)      walk old "$R/orders-decimal-old.log" "" yes > /dev/null; walk new "$R/orders-decimal-new.log" "$DEC" yes --compare "$W/old.json" ;;
  logcmd)      walk old "$R/orders-decimal-old.log" "" yes > /dev/null; walk new "$R/orders-decimal-new.log" "$DEC" cmd --compare "$W/old.json" ;;
  newonly)     walk old "$R/orders-decimal-old.log" "" yes > /dev/null; walk new "$R/orders-decimal-new.log:$R/orders-npe-new.log" "" yes --compare "$W/old.json" ;;
  unexplained) walk old "$R/orders-decimal-old.log" "" yes > /dev/null
               walk new "$R/orders-decimal-new.log" "TypeError: Cannot read properties of undefined (reading 'getGuid')" yes --compare "$W/old.json" ;;
  deep)        walk old "$R/orders-deep-npe-old.log" "" yes > /dev/null
               walk new "$R/orders-deep-psql-new.log" "Order totals could not be calculated for the overview" yes --compare "$W/old.json" ;;
  otherstep)   FAKE_RTLOG_PAGE=Shop/Inbox_Overview.page.xml walk old "$R/background-sched.log" "" yes > /dev/null
               walk new "$R/background-sched.log" "" yes --compare "$W/old.json" ;;
  allowed|allownoreason|allowother)
               case "$CASE" in
                 allowed)       echo '# the person'"'"'s log allow file'; echo 'ERROR MicroflowEngine: *Shop.DS_Orders_Totals* # D-7: totals job fails on the test data only' ;;
                 allownoreason) echo 'ERROR MicroflowEngine: *Shop.DS_Orders_Totals*' ;;
                 allowother)    echo 'ERROR Scheduler: * # D-8: another job' ;;
               esac > "$W/log-allow.txt"
               walk old "$R/orders-decimal-old.log" "" yes > /dev/null
               walk new "$R/orders-decimal-new.log:$R/orders-npe-new.log" "" yes --compare "$W/old.json" --log-allow "$W/log-allow.txt" 2>&1 ;;
  oldnolog)    walk old "$R/orders-decimal-old.log" "" no > /dev/null; walk new "$R/orders-decimal-new.log" "$DEC" yes --compare "$W/old.json" ;;
  nolog)       walk old "$R/orders-decimal-old.log" "" no > /dev/null; walk new "$R/orders-decimal-new.log" "$DEC" no --compare "$W/old.json" ;;
  unit) node - "$B/smokewalk.js" "$R" <<'JS'
const m = require(process.argv[2]), fs = require('fs'), R = process.argv[3];
const start = fs.readFileSync(R + '/start.log', 'utf8'), dec = fs.readFileSync(R + '/orders-decimal-old.log', 'utf8');
// docker logs 2>&1 can print stderr and stdout lines in another order on the next read: the window is still only the new lines
const re = start.split('\n').filter(Boolean).reverse().join('\n') + '\n' + dec;
const w = m.stepLogWindow(start, re);
console.log('window reordered: ' + w.read + ' ' + w.errors.length + ' ' + w.errors.map(g => g.n + ' ' + g.sig.slice(0, 30)).join(', '));
console.log('window shrank: ' + JSON.stringify(m.stepLogWindow(start + dec, dec).read));
console.log('window unreadable: ' + JSON.stringify(m.stepLogWindow(null, dec).read));
const g = m.logErrors(dec.split('\n'))[0], L = { read: true, errors: [g] }, O = [{ verdict: 'PASS', landed: 'content', log: L }];
const j = (n) => m.stepLogJudge(O, [n]).explained(n);
console.log('explained console: ' + j({ verdict: 'FAIL', landed: 'content', errors: ["console: Not parsable to Decimal: '1,5'"], log: L }));
console.log('explained not reached: ' + j({ verdict: 'FAIL', landed: 'still on Shop/Home_Overview.page.xml', errors: ["console: Not parsable to Decimal: '1,5'"], log: L }));
console.log('explained login form: ' + j({ verdict: 'FAIL', landed: 'content', errors: ['landed: login form is showing', "console: Not parsable to Decimal: '1,5'"], log: L }));
console.log('explained dialog: ' + j({ verdict: 'FAIL', landed: 'content', errors: ["dialog: Not parsable to Decimal: '1,5'"], log: L }));
console.log('explained no new log: ' + j({ verdict: 'FAIL', landed: 'content', errors: ["console: Not parsable to Decimal: '1,5'"], log: { read: true, errors: [] } }));
console.log('phrase generic: ' + m.sharesPhrase('console: An error has occurred while handling the request', g.text));
console.log('phrase specific: ' + m.sharesPhrase("console: Not parsable to Decimal: '9'", g.text));
// review of #290: an exception class, a package chain or the microflow prefix shared by two different failures is no match
const npe = m.logErrors(fs.readFileSync(R + '/orders-npe-new.log', 'utf8').split('\n'))[0];
const otherNpe = 'console: java.lang.NullPointerException: Cannot invoke "String.length()" because "name" is null';
console.log('phrase same class other cause: ' + m.sharesPhrase(otherNpe, npe.text));
console.log('phrase microflow prefix: ' + m.sharesPhrase('console: An error occurred while executing microflow Shop.ACT_Order_Save', npe.text));
console.log('phrase package chain: ' + m.sharesPhrase('pageerror: com.mendix.modules.microflowengine.MicroflowException at com.mendix.core.Core', npe.text));
const NL = { read: true, errors: [npe] }, NO = [{ verdict: 'PASS', landed: 'content', log: NL }], nr = { verdict: 'FAIL', landed: 'content', errors: [otherNpe], log: NL };
console.log('explained same class other cause: ' + m.stepLogJudge(NO, [nr]).explained(nr));
JS
  ;;
  *) echo "unknown case $CASE"; exit 2 ;;
esac
echo "rc $?"
