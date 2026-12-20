import test from "node:test";
import assert from "node:assert/strict";
import { dashboard, discoverLead } from "../lib/pilot-store.js";
import {
  emailOnOwnerAllowlist,
  loginOwner,
  ownerIdentityFromRequest,
  resolveOwnerAccount,
} from "../lib/owner-session.js";
import { paymentExecutionAuthorized } from "../lib/stripe.js";
import { createCheckout } from "../lib/pilot-store.js";

function identity(userId, email = `${userId}@example.invalid`) {
  return { kind: "person", sub: userId, email, verified: true };
}

test("owner allowlist fails closed in production when unset", () => {
  const prevEnv = process.env.NODE_ENV;
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  process.env.NODE_ENV = "production";
  delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  delete process.env.NOVA_GROWTH_ALLOWED_OWNER_EMAILS;
  try {
    assert.equal(emailOnOwnerAllowlist("owner@amicor.example"), false);
  } finally {
    if (prevEnv !== undefined) process.env.NODE_ENV = prevEnv;
    else delete process.env.NODE_ENV;
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
  }
});

test("owner login binds existing tenant and keeps records isolated", async () => {
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  const stamp = Date.now();
  const ownerEmail = `owner_${stamp}@amicor.example`;
  const owner = identity(`owner_bind_${stamp}`, ownerEmail);
  const other = identity(`other_bind_${stamp}`, `other_${stamp}@example.invalid`);
  try {
    const created = await discoverLead(owner, {
      name: "Bound Prospect",
      email: `bound_${Date.now()}@bizco.org`,
      company: "Biz Co",
      consent: true,
      source: "cloudflare_amicor_leads",
      isSynthetic: false,
    });
    await discoverLead(other, {
      name: "Other Prospect",
      email: `other_${Date.now()}@bizco.org`,
      company: "Other Co",
      consent: true,
      source: "cloudflare_amicor_leads",
      isSynthetic: false,
    });
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
    const bound = await resolveOwnerAccount({
      email: ownerEmail,
      userId: "isf-owner-1",
    });
    assert.equal(bound.owner_sub, owner.sub);
    const dash = await dashboard({
      kind: "person",
      sub: bound.owner_sub,
      email: ownerEmail,
      verified: true,
    });
    assert.equal(dash.metrics.genuine_leads, 1);
    assert.equal(dash.leads[0].id, created.leads[0].contact_id);
    const otherDash = await dashboard(other);
    assert.equal(otherDash.metrics.genuine_leads, 1);
    assert.notEqual(otherDash.organization_id, dash.organization_id);
  } finally {
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  }
});

test("Health ISF owner login creates a session without Cursor identity", async () => {
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "owner@amicor.example";
  try {
    const result = await loginOwner({
      email: "owner@amicor.example",
      password: "existing-password",
      clientKey: `test-${Date.now()}`,
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({
          email: "owner@amicor.example",
          user_id: "isf-user-99",
          organization_id: "amicor",
        }),
      }),
    });
    assert.equal(result.ok, true);
    assert.equal(result.cursor_identity_required, false);
    assert.ok(result.token);
    const request = {
      url: "https://nova-growth-pilot.apps.grok.bot/api/dashboard",
      headers: {
        get(name) {
          if (name === "cookie") return `nova_growth_owner_session=${result.token}`;
          return null;
        },
      },
    };
    const session = await ownerIdentityFromRequest(request);
    assert.equal(session.email, "owner@amicor.example");
    assert.equal(session.auth_source, "health_isf_owner_session");
  } finally {
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  }
});

test("payment execution stays disabled by default", async () => {
  const prev = process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  delete process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED;
  try {
    assert.equal(paymentExecutionAuthorized(), false);
    await assert.rejects(
      () =>
        createCheckout(identity(`pay_${Date.now()}`), {
          offerId: "growth_website_audit_49",
          successUrl: "https://example.invalid/ok",
          cancelUrl: "https://example.invalid/cancel",
        }),
      /payment_execution_disabled/,
    );
  } finally {
    if (prev !== undefined) process.env.NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED = prev;
  }
});
