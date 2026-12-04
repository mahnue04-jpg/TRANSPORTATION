// Pure planning helpers for CFSS Budget Co-Pilot.
// These functions do not read the page, change budget math, or approve spending.
"use strict";

function parseIsoDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  var year = Number(value.slice(0, 4));
  var month = Number(value.slice(5, 7));
  var day = Number(value.slice(8, 10));
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  var date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return { year: year, month: month, day: day, iso: value };
}

// Inclusive whole calendar months from start through end, minimum 1 and maximum 12.
// Elapsed is whole calendar months from the start month to the as-of month, capped at the plan length.
export function authorizationSpan(start, end, asOf) {
  var startDate = parseIsoDate(start);
  var endDate = parseIsoDate(end);
  var asOfDate = parseIsoDate(asOf);
  if (!startDate || !endDate || !asOfDate) {
    return { ok: false, error: "Enter a valid authorization start, end, and as-of date." };
  }
  if (endDate.iso < startDate.iso) {
    return { ok: false, error: "Authorization end is before the start date." };
  }
  var months = (endDate.year - startDate.year) * 12 + (endDate.month - startDate.month) + 1;
  if (months > 12) {
    return { ok: false, error: "The authorization span is over 12 whole calendar months." };
  }
  if (months < 1) months = 1;
  var elapsed = (asOfDate.year - startDate.year) * 12 + (asOfDate.month - startDate.month);
  if (elapsed < 0) elapsed = 0;
  if (elapsed > months) elapsed = months;
  return {
    ok: true,
    start: startDate.iso,
    end: endDate.iso,
    asOf: asOfDate.iso,
    months: months,
    elapsed: elapsed,
    monthsLeft: months - elapsed
  };
}

// Monthly total of goods, mileage, provider expenses, and other recurring.
// A one-time amount may be passed for validation and is never included in the returned monthly total.
export function expenseSplitTotal(goods, mileage, provider, other, onetime) {
  function cents(value, label) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 1000000) {
      throw new Error("Invalid " + label + " amount.");
    }
    var scaled = Math.round((value + Number.EPSILON) * 100);
    if (!Number.isSafeInteger(scaled) || scaled < 0 || scaled > 100000000) {
      throw new Error("Invalid " + label + " amount.");
    }
    return scaled;
  }
  var monthlyCents = cents(goods, "goods and services") + cents(mileage, "mileage") + cents(provider, "provider expenses") + cents(other, "other recurring");
  if (arguments.length > 4 && typeof onetime !== "undefined") cents(onetime, "one-time purchases");
  if (monthlyCents > 100000000) throw new Error("Monthly planning buckets exceed 1000000.");
  return monthlyCents / 100;
}

globalThis.authorizationSpan = authorizationSpan;
globalThis.expenseSplitTotal = expenseSplitTotal;
