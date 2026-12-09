import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import { ensureAccount, reconcileCheckout } from "../lib/pilot-store.js";
import { assertReconcileSession, OFFER_PRICES } from "../lib/stripe.js";
import { withCheckoutSessionPlaceholder } from "../lib/checkout-urls.js";

function identity(userId) {
  return {
    verified: true,
    kind: "person",
    sub: `user:${userId}`,
    email: `${userId}@example.com`,
    name: "Reconcile Tester",
    emailVerified: true,
  };
}

function baseSession(overrides = {}) {
  return {
    id: "cs_test_reconcile_unit_001",
    object: "checkout.session",
    livemode: false,
    status: "complete",
    payment_status: "paid",
    currency: "usd",
    amount_total: 4900,
    mode: "payment",
    metadata: {
      nova_growth_offer_id: "growth_website_audit_49",
      nova_growth_scope: "pilot-org-unit",
    },
    subscription: null,
    ...overrides,
  };
}

test("success return URL includes Checkout Session placeholder", () => {
  const url = withCheckoutSessionPlaceholder(
    "https://nova-growth-pilot.apps.grok.bot/?checkout=success",
  );
  assert.match(url, /session_id=\{CHECKOUT_SESSION_ID\}/);
});

test("assertReconcileSession accepts valid $49 TEST payment", () => {
  const verified = assertReconcileSession(baseSession(), {
    offerId: "growth_website_audit_49",
    orgId: "pilot-org-unit",
    expectedAmount: OFFER_PRICES.growth_website_audit_49,
  });
  assert.equal(verified.paymentStatus, "paid");
  assert.equal(verified.amountTotal, 4900);
  assert.equal(verified.mode, "payment");
});

test("assertReconcileSession rejects live, amount, tenant, and offer mismatches", () => {
  assert.throws(
    () =>
      assertReconcileSession(baseSession({ livemode: true }), {
        offerId: "growth_website_audit_49",
        orgId: "pilot-org-unit",
      }),
    /live_stripe_blocked/,
  );
  assert.throws(
    () =>
      assertReconcileSession(baseSession({ amount_total: 9900 }), {
        offerId: "growth_website_audit_49",
        orgId: "pilot-org-unit",
      }),
    /amount_mismatch/,
  );
  assert.throws(
    () =>
      assertReconcileSession(baseSession(), {
        offerId: "growth_website_audit_49",
        orgId: "pilot-org-other",
      }),
    /tenant_mismatch/,
  );
  assert.throws(
    () =>
      assertReconcileSession(
        baseSession({
          metadata: {
            nova_growth_offer_id: "growth_monthly_marketing_99",
            nova_growth_scope: "pilot-org-unit",
          },
        }),
        { offerId: "growth_website_audit_49", orgId: "pilot-org-unit" },
      ),
    /offer_mismatch/,
  );
});

test("assertReconcileSession validates $99 subscription mode and status", () => {
  const verified = assertReconcileSession(
    baseSession({
      id: "cs_test_reconcile_sub_001",
      amount_total: 9900,
      mode: "subscription",
      metadata: {
        nova_growth_offer_id: "growth_monthly_marketing_99",
        nova_growth_scope: "pilot-org-unit",
      },
      subscription: { id: "sub_test_unit", status: "active" },
    }),
    {
      offerId: "growth_monthly_marketing_99",
      orgId: "pilot-org-unit",
      expectedAmount: OFFER_PRICES.growth_monthly_marketing_99,
    },
  );
  assert.equal(verified.subscriptionId, "sub_test_unit");
  assert.equal(verified.subscriptionStatus, "active");

  assert.throws(
    () =>
      assertReconcileSession(
        baseSession({
          amount_total: 9900,
          mode: "subscription",
          metadata: {
            nova_growth_offer_id: "growth_monthly_marketing_99",
            nova_growth_scope: "pilot-org-unit",
          },
          subscription: { id: "sub_test_canceled", status: "canceled" },
        }),
        {
          offerId: "growth_monthly_marketing_99",
          orgId: "pilot-org-unit",
        },
      ),
    /subscription_not_active/,
  );
});

test("reconcile route stays person-gated and rejects API-key identities", async () => {
  const src = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../app/api/checkout/reconcile/route.js", import.meta.url), "utf8"),
  );
  assert.match(src, /withIdentity/);
  assert.match(src, /reconcileCheckout/);
  assert.match(src, /session_ids/);
  assert.doesNotMatch(src, /isPublicMachinePath|public_paths/);
});

test("reconcileCheckout rejects non-TEST session ids before Stripe calls", async () => {
  const person = identity(`reconcile_bad_${Date.now()}`);
  await ensureAccount(person);
  await assert.rejects(
    () => reconcileCheckout(person, { sessionId: "cs_live_not_allowed" }),
    /invalid_test_checkout_session_id/,
  );
  await assert.rejects(
    () => reconcileCheckout(person, { sessionId: "pi_test_not_a_session" }),
    /invalid_test_checkout_session_id/,
  );
});

test("reconcileCheckout fails closed without Stripe TEST and dedupes paid rows", async () => {
  const prev = process.env.STRIPE_SECRET_KEY;
  delete process.env.STRIPE_SECRET_KEY;
  try {
    const person = identity(`reconcile_${Date.now()}`);
    const account = await ensureAccount(person);
    const sessionId = `cs_test_local_${Date.now()}`;
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, metadata_json)
       values ($1,$2,$3,$4,'open','unpaid',$5,false,$6::jsonb)`,
      [
        `co_${Date.now()}`,
        account.org_id,
        "growth_website_audit_49",
        sessionId,
        4900,
        JSON.stringify({
          nova_growth_offer_id: "growth_website_audit_49",
          nova_growth_scope: account.org_id,
        }),
      ],
    );

    await assert.rejects(
      () => reconcileCheckout(person, { sessionId }),
      (err) => {
        assert.equal(err.expose, true);
        assert.match(String(err.message), /stripe_test_not_configured|stripe_retrieve_failed/);
        return true;
      },
    );

    await sql(
      `update pilot_checkouts set status='reconciled', payment_status='paid', webhook_event_id=$2
       where org_id=$1 and session_id=$3`,
      [account.org_id, `reconcile_${sessionId}`, sessionId],
    );
    const dup = await reconcileCheckout(person, { sessionId });
    assert.equal(dup.status, "duplicate");
    assert.equal(dup.verified, true);
    assert.equal(dup.customer_charged, false);
  } finally {
    if (prev !== undefined) process.env.STRIPE_SECRET_KEY = prev;
    else delete process.env.STRIPE_SECRET_KEY;
  }
});
