/**
 * Known Stripe TEST sessions for supervised commercial verification.
 * No new purchases — used only for reconcile / acceptance backfill / lifecycle verify.
 */

export const KNOWN_PAID_AUDIT_49_SESSIONS = Object.freeze([
  "cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6",
  "cs_test_a0jLIS4EnpBEUFekk8VVCnWvsq88Xe0HL6cVz6Im8W7Xd2T4tXvkdnnKTG",
]);

/** Expired unpaid $49 TEST sessions kept as historical records only. */
export const KNOWN_EXPIRED_AUDIT_49_SESSIONS = Object.freeze([
  "cs_test_a0Tq5bqeIYeyusR21SlfQbTe7ZLWOW21VvmG9vYQ88fPGLjllfZprvoem4",
  "cs_test_a0Q5yRJij3k4OC16eGYcplEfnWLY3G9aiW5fWwMntDnsjzlL73lraav2u4",
]);

/** Existing paid $99 monthly TEST subscription checkout (no repurchase). */
export const KNOWN_PAID_MONTHLY_99_SESSION =
  "cs_test_a0PfiDw2Ko9mMiOxaMt10gywsmERTvNfQGxSndB2MxcQgR71KxgjyUa9VZ";

export const KNOWN_ACTIVE_MONTHLY_99_SUBSCRIPTION = "sub_1UksEsBCDlIbm4gmMs8lfWqx";
