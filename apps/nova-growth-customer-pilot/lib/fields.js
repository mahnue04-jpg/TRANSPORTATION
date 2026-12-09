import { exposeError } from "./errors.js";

export const FIELD_LIMITS = Object.freeze({
  name: 120,
  email: 254,
  company: 160,
  comment: 500,
  subject: 200,
  body: 4000,
  source: 64,
  evidence_key: 200,
  session_id: 200,
  scorecard_json_bytes: 8192,
});

export function requireBoundedString(value, field, { required = true, lower = false } = {}) {
  const max = FIELD_LIMITS[field];
  if (!max) throw new Error(`unknown_field_limit:${field}`);
  let s = value == null ? "" : String(value).trim();
  if (lower) s = s.toLowerCase();
  if (required && !s) throw exposeError(`${field}_required`, 400);
  if (s.length > max) throw exposeError(`${field}_too_long`, 400);
  return s;
}

/** Seal a scorecard object under a hard JSON byte budget. */
export function sealScorecard(scorecard, extras = {}) {
  const base =
    scorecard && typeof scorecard === "object" && !Array.isArray(scorecard) ? scorecard : {};
  const sealed = { ...base, ...extras };
  const encoded = JSON.stringify(sealed);
  if (Buffer.byteLength(encoded, "utf8") > FIELD_LIMITS.scorecard_json_bytes) {
    throw exposeError("scorecard_too_large", 400);
  }
  return { sealed, encoded };
}
