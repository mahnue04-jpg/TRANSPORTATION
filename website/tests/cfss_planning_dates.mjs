// Inclusive calendar-month checks for the authorization worksheet. No browser and no participant data.
import fs from "node:fs";
import assert from "node:assert/strict";
import { authorizationSpan } from "../cfss-copilot/planning.js";

let passed = 0;
function check(fn) {
  fn();
  passed += 1;
}

const app = fs.readFileSync("website/cfss-copilot/app.js", "utf8");
const calcStart = app.indexOf("function calculate(values){");
const calcEnd = app.indexOf("function collect(){", calcStart);
check(() => assert.ok(calcStart > 0 && calcEnd > calcStart, "calculate() still precedes collect()"));
const between = app.slice(calcStart, calcEnd);
check(() => assert.equal(between.includes("authorizationSpan"), false, "authorizationSpan must not sit between calculate() and collect()"));
check(() => assert.equal(between.includes("function calculate(values){"), true));

const year = authorizationSpan("2026-01-01", "2026-12-31", "2026-04-10");
check(() => assert.equal(year.ok, true));
check(() => assert.equal(year.months, 12));
check(() => assert.equal(year.elapsed, 3));
check(() => assert.equal(year.monthsLeft, 9));
check(() => assert.equal(year.start, "2026-01-01"));
check(() => assert.equal(year.end, "2026-12-31"));
check(() => assert.equal(year.asOf, "2026-04-10"));

const sameMonth = authorizationSpan("2026-01-01", "2026-01-31", "2026-01-15");
check(() => assert.equal(sameMonth.ok, true));
check(() => assert.equal(sameMonth.months, 1));
check(() => assert.equal(sameMonth.elapsed, 0));
check(() => assert.equal(sameMonth.monthsLeft, 1));

const sameDay = authorizationSpan("2026-06-15", "2026-06-15", "2026-06-15");
check(() => assert.equal(sameDay.ok, true));
check(() => assert.equal(sameDay.months, 1));
check(() => assert.equal(sameDay.elapsed, 0));

const twoMonths = authorizationSpan("2026-01-31", "2026-02-01", "2026-02-01");
check(() => assert.equal(twoMonths.ok, true));
check(() => assert.equal(twoMonths.months, 2));
check(() => assert.equal(twoMonths.elapsed, 1));
check(() => assert.equal(twoMonths.monthsLeft, 1));

const beforeStart = authorizationSpan("2026-03-01", "2026-08-31", "2026-01-15");
check(() => assert.equal(beforeStart.ok, true));
check(() => assert.equal(beforeStart.months, 6));
check(() => assert.equal(beforeStart.elapsed, 0, "As-of before the start counts as zero elapsed months"));

const capped = authorizationSpan("2026-01-01", "2026-06-30", "2027-01-01");
check(() => assert.equal(capped.ok, true));
check(() => assert.equal(capped.months, 6));
check(() => assert.equal(capped.elapsed, 6, "Elapsed months cap at the plan length"));
check(() => assert.equal(capped.monthsLeft, 0));

const exactTwelve = authorizationSpan("2025-12-15", "2026-11-02", "2026-02-01");
check(() => assert.equal(exactTwelve.ok, true));
check(() => assert.equal(exactTwelve.months, 12));
check(() => assert.equal(exactTwelve.elapsed, 2));

const leap = authorizationSpan("2024-02-29", "2024-03-01", "2024-03-15");
check(() => assert.equal(leap.ok, true));
check(() => assert.equal(leap.months, 2));
check(() => assert.equal(leap.elapsed, 1));

const inverted = authorizationSpan("2026-05-01", "2026-04-01", "2026-04-15");
check(() => assert.equal(inverted.ok, false));
check(() => assert.match(inverted.error, /before the start/));
check(() => assert.equal(inverted.months, undefined, "A rejected span does not return a month count"));

const overTwelve = authorizationSpan("2026-01-01", "2027-01-01", "2026-02-01");
check(() => assert.equal(overTwelve.ok, false));
check(() => assert.match(overTwelve.error, /over 12/));
check(() => assert.equal(overTwelve.elapsed, undefined));

const thirteenFromDecember = authorizationSpan("2025-12-15", "2026-12-01", "2026-01-01");
check(() => assert.equal(thirteenFromDecember.ok, false));
check(() => assert.match(thirteenFromDecember.error, /over 12/));

for (const bad of ["2026-02-31", "2026-13-01", "2026-00-10", "2025-02-29", "01/01/2026", "2026-1-01", "2026-01-1", " 2026-01-01", "2026-01-01T00:00:00", "", null, undefined, 20260101]) {
  const rejected = authorizationSpan(bad, "2026-06-01", "2026-03-01");
  check(() => assert.equal(rejected.ok, false, "Invalid start should be rejected: " + String(bad)));
  check(() => assert.match(rejected.error, /valid authorization/));
  const rejectedEnd = authorizationSpan("2026-01-01", bad, "2026-01-15");
  check(() => assert.equal(rejectedEnd.ok, false, "Invalid end should be rejected: " + String(bad)));
  const rejectedAsOf = authorizationSpan("2026-01-01", "2026-06-01", bad);
  check(() => assert.equal(rejectedAsOf.ok, false, "Invalid as-of should be rejected: " + String(bad)));
}

const untouched = { start: "2026-01-01", end: "2026-04-01" };
const rejectedOrder = authorizationSpan(untouched.end, untouched.start, "2026-02-01");
check(() => assert.equal(rejectedOrder.ok, false));
check(() => assert.equal(untouched.start, "2026-01-01"));
check(() => assert.equal(untouched.end, "2026-04-01"));

console.log("CFSS_PLANNING_DATE_CHECKS_PASSED=" + passed);
