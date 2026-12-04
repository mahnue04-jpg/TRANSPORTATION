// Confirms the expense-split monthly total excludes one-time purchases.
import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";
import { authorizationSpan, expenseSplitTotal } from "../cfss-copilot/planning.js";

let passed = 0;
function check(fn) {
  fn();
  passed += 1;
}

const monthly = expenseSplitTotal(10, 20, 30, 40, 999);
check(() => assert.equal(monthly, 100));
check(() => assert.notEqual(monthly, 1099, "One-time purchases must not be included in the monthly other total"));
check(() => assert.equal(expenseSplitTotal(10, 20, 30, 40), 100));
check(() => assert.equal(expenseSplitTotal(10, 20, 30, 40, 0), 100));
check(() => assert.equal(expenseSplitTotal(0, 0, 0, 0, 450), 0));
check(() => assert.equal(expenseSplitTotal(1.25, 2.5, 3.75, 0.5, 1000), 8));
check(() => assert.equal(expenseSplitTotal(0.1, 0.2, 0.3, 0.4, 50), 1));
check(() => assert.equal(expenseSplitTotal(100, 50, 25, 25, 1000), 200));
check(() => assert.equal(typeof expenseSplitTotal(1, 1, 1, 1, 1), "number"));

check(() => assert.throws(() => expenseSplitTotal(-1, 0, 0, 0, 0), /Invalid goods and services/));
check(() => assert.throws(() => expenseSplitTotal(0, -5, 0, 0), /Invalid mileage/));
check(() => assert.throws(() => expenseSplitTotal(0, 0, Number.NaN, 0, 10), /Invalid provider/));
check(() => assert.throws(() => expenseSplitTotal("10", 0, 0, 0, 0), /Invalid goods and services/));
check(() => assert.throws(() => expenseSplitTotal(0, 0, 0, 1000000.01, 0), /Invalid other recurring/));
check(() => assert.throws(() => expenseSplitTotal(1, 1, 1, 1, null), /Invalid one-time/));
check(() => assert.throws(() => expenseSplitTotal(400000, 400000, 400000, 400000, 0), /exceed 1000000/));

const app = fs.readFileSync("website/cfss-copilot/app.js", "utf8");
const calcStart = app.indexOf("function calculate(values){");
const calcEnd = app.indexOf("function collect(){", calcStart);
const between = app.slice(calcStart, calcEnd);
check(() => assert.equal(between.includes("splitGoods"), false, "calculate() must not add expense-split buckets again"));
check(() => assert.equal(between.includes("expenseSplitTotal"), false));
check(() => assert.equal(between.includes("values.other"), true, "Existing other input remains a calculation input"));
check(() => assert.equal(between.includes("values.onetime"), true, "Existing one-time input remains a calculation input"));

// Button behavior: dates do not apply while typing, rejected spans do not change fields,
// and an applied expense split cannot hide a negative variance.
const html = fs.readFileSync("website/cfss-copilot/index.html", "utf8");
const script = fs.readFileSync("website/cfss-copilot/app.js", "utf8");
const nodes = new Map();
function makeNode(id) {
  const field = {
    id, hidden: false, className: "", textContent: "", min: "", max: "", step: "",
    listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    closest() { return { textContent: id }; },
    querySelector: id === "authDates" ? function () { return {}; } : undefined,
    focus() {}, scrollIntoView() {}, click() {}, remove() {}, setAttribute() {},
    appendChild(child) { return child; }, insertAdjacentElement() {}, replaceChildren() {},
    dispatchEvent(event) { if (this.listeners[event.type]) this.listeners[event.type](event); }
  };
  let currentValue = "";
  Object.defineProperty(field, "value", { get() { return currentValue; }, set(next) { currentValue = String(next); } });
  nodes.set(id, field);
  return field;
}
for (const match of html.matchAll(/<input\b[^>]*\bid="([^"]+)"[^>]*>/g)) {
  const src = match[0];
  const field = makeNode(match[1]);
  field.min = src.match(/\bmin="([^"]*)"/)?.[1] ?? "";
  field.max = src.match(/\bmax="([^"]*)"/)?.[1] ?? "";
  field.step = src.match(/\bstep="([^"]*)"/)?.[1] ?? "";
  field.value = src.match(/\bvalue="([^"]*)"/)?.[1] ?? "";
}
function node(id) { return nodes.get(id) || makeNode(id); }
const form = node("budgetForm");
form.insertBefore = function (child) { return child; };
form.requestSubmit = function () { if (this.listeners.submit) this.listeners.submit({ preventDefault() {} }); };
form.reset = function () {};
let confirmAnswer = false;
let otherWhenConfirmed = "";
const confirmedPrompts = [];
const context = {
  document: {
    getElementById: node,
    body: { appendChild() {} },
    createElement: () => makeNode("created-" + nodes.size)
  },
  window: {
    print() {},
    confirm(message) { confirmedPrompts.push(message); otherWhenConfirmed = node("other").value; return confirmAnswer; }
  },
  console, Intl, Number, Math, String, Array, Object, Date, Error, JSON, RegExp, setTimeout() {},
  Blob: class { constructor(parts, opts) { this.parts = parts; this.type = opts?.type; } },
  URL: { createObjectURL: () => "blob:offline", revokeObjectURL() {} }
};
context.globalThis = context;
context.authorizationSpan = authorizationSpan;
context.expenseSplitTotal = expenseSplitTotal;
vm.runInNewContext(script, context, { timeout: 2000 });
node("example").listeners.click();
check(() => assert.equal(node("rVariance").textContent, "$8,872.00"));
node("months").value = "6";
node("elapsed").value = "1";
node("authStart").value = "2026-06-01";
node("authEnd").value = "2026-01-01";
node("authAsOf").value = "2026-03-01";
if (node("authStart").listeners.input) node("authStart").listeners.input();
check(() => assert.equal(node("months").value, "6", "Typing a date must not apply plan months"));
check(() => assert.equal(node("elapsed").value, "1"));
node("applyAuthDates").listeners.click();
check(() => assert.equal(node("months").value, "6"));
check(() => assert.equal(node("elapsed").value, "1"));
check(() => assert.match(node("authDateError").textContent, /before the start/));
node("authStart").value = "2026-01-01";
node("authEnd").value = "2027-01-01";
node("authAsOf").value = "2026-02-01";
node("applyAuthDates").listeners.click();
check(() => assert.equal(node("months").value, "6"));
check(() => assert.match(node("authDateError").textContent, /over 12/));
node("authEnd").value = "2026-12-31";
node("authAsOf").value = "2026-04-10";
check(() => assert.equal(node("months").value, "6", "A valid span waits for the apply button"));
node("applyAuthDates").listeners.click();
check(() => assert.equal(node("months").value, "12"));
check(() => assert.equal(node("elapsed").value, "3"));
check(() => assert.equal(node("authDateError").textContent, ""));
check(() => assert.equal(node("results").hidden, true, "Date apply waits for Calculate"));
form.requestSubmit();
check(() => assert.equal(node("results").hidden, false));
check(() => assert.match(node("authForecast").textContent, /Authorization start 2026-01-01, end 2026-12-31, as-of 2026-04-10/));
check(() => assert.match(node("authForecast").textContent, /Months left: 9/));
check(() => assert.match(node("authForecast").textContent, /not an official authorization balance/));
node("spent").value = "51000";
form.requestSubmit();
check(() => assert.match(node("rVariance").textContent, /-/));
check(() => assert.match(node("interpretation").textContent, /exceeds the entered authorization/));
node("splitGoods").value = "25";
node("splitMileage").value = "10";
node("splitProvider").value = "5";
node("splitOther").value = "0";
node("splitOnetime").value = "999";
if (node("splitGoods").listeners.input) node("splitGoods").listeners.input();
check(() => assert.match(node("expenseSplitPreview").textContent, /\$40\.00/));
check(() => assert.match(node("expenseSplitPreview").textContent, /\$999\.00/));
check(() => assert.match(node("expenseSplitPreview").textContent, /not included in that monthly total/));
check(() => assert.match(node("expenseSplitPreview").textContent, /must not be double-counted or treated as approved purchases/));
confirmAnswer = false;
node("applyExpenseSplit").listeners.click();
check(() => assert.equal(otherWhenConfirmed, "200", "Confirm happens before the monthly field changes"));
check(() => assert.match(confirmedPrompts.at(-1), /\$40\.00/));
check(() => assert.equal(node("other").value, "200"));
check(() => assert.equal(node("onetime").value, "450"));
check(() => assert.match(node("rVariance").textContent, /-/));
check(() => assert.equal(node("results").hidden, false));
confirmAnswer = true;
node("applyExpenseSplit").listeners.click();
check(() => assert.equal(node("other").value, "40.00"));
check(() => assert.equal(node("onetime").value, "999.00"));
check(() => assert.equal(node("results").hidden, false, "Expense apply recalculates instead of hiding a negative variance"));
check(() => assert.match(node("rVariance").textContent, /-/));
check(() => assert.match(node("interpretation").textContent, /exceeds the entered authorization/));
check(() => assert.match(node("localBudgetInsights").textContent, /already exceeds the entered budget/));

console.log("CFSS_EXPENSE_SPLIT_CHECKS_PASSED=" + passed);
