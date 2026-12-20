import test from "node:test";
import assert from "node:assert/strict";
import { sql } from "../lib/db.js";
import { dashboard, discoverLead, ensureAccount } from "../lib/pilot-store.js";
import { POST as loginPost } from "../app/api/owner/login/route.js";
import { POST as logoutPost } from "../app/api/owner/logout/route.js";
import {
  destroyOwnerSession,
  emailOnOwnerAllowlist,
  loginOwner,
  ownerIdentityFromRequest,
  resolveOwnerAccount,
  sessionCookieHeader,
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
    await ensureAccount({
      kind: "person",
      sub: `mapped_${Date.now()}`,
      email: "owner@amicor.example",
      verified: true,
    });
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

test("owner session cookie is HttpOnly and SameSite, logout and expiry revoke it", async () => {
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  const stamp = Date.now();
  const email = `cookie_${stamp}@amicor.example`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = email;
  try {
    await ensureAccount({
      kind: "person",
      sub: `cookie_owner_${stamp}`,
      email,
      verified: true,
    });
    const result = await loginOwner({
      email,
      password: "existing-password",
      clientKey: `cookie-${stamp}`,
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({ email, user_id: `isf-${stamp}`, organization_id: "amicor" }),
      }),
    });
    const request = {
      url: "https://nova-growth-pilot.apps.grok.bot/api/owner/logout",
      headers: {
        get(name) {
          if (name === "cookie") return `nova_growth_owner_session=${result.token}`;
          return null;
        },
      },
    };
    const cookie = sessionCookieHeader(result.token, request);
    assert.match(cookie, /HttpOnly/);
    assert.match(cookie, /SameSite=Lax/);
    assert.match(cookie, /Secure/);
    assert.equal((await ownerIdentityFromRequest(request))?.email, email);
    await sql(`update pilot_owner_sessions set expires_at = now() - interval '1 minute' where email=$1`, [
      email,
    ]);
    assert.equal(await ownerIdentityFromRequest(request), null);

    const again = await loginOwner({
      email,
      password: "existing-password",
      clientKey: `cookie-again-${stamp}`,
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({ email, user_id: `isf-${stamp}`, organization_id: "amicor" }),
      }),
    });
    const live = {
      url: request.url,
      headers: {
        get(name) {
          if (name === "cookie") return `nova_growth_owner_session=${again.token}`;
          return null;
        },
      },
    };
    assert.equal((await ownerIdentityFromRequest(live))?.email, email);
    await destroyOwnerSession(live);
    assert.equal(await ownerIdentityFromRequest(live), null);
  } finally {
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  }
});

test("owner login rate limit and CSRF reject unsafe browser posts", async () => {
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "owner@amicor.example";
  const key = `rate-${Date.now()}`;
  try {
    for (let i = 0; i < 8; i += 1) {
      await assert.rejects(
        () =>
          loginOwner({
            email: "owner@amicor.example",
            password: "wrong",
            clientKey: key,
            fetchImpl: async () => ({ ok: false, status: 401, json: async () => ({}) }),
          }),
        /invalid_owner_credentials/,
      );
    }
    await assert.rejects(
      () =>
        loginOwner({
          email: "owner@amicor.example",
          password: "wrong",
          clientKey: key,
          fetchImpl: async () => ({ ok: false, status: 401, json: async () => ({}) }),
        }),
      /owner_login_rate_limited/,
    );

    const csrfLogin = await loginPost(
      new Request("https://nova-growth-pilot.apps.grok.bot/api/owner/login", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          origin: "https://evil.example",
          "sec-fetch-site": "cross-site",
        },
        body: JSON.stringify({ email: "owner@amicor.example", password: "x" }),
      }),
    );
    assert.equal(csrfLogin.status, 403);
    assert.equal((await csrfLogin.json()).error, "csrf_rejected");

    const csrfLogout = await logoutPost(
      new Request("https://nova-growth-pilot.apps.grok.bot/api/owner/logout", {
        method: "POST",
        headers: {
          origin: "https://evil.example",
          "sec-fetch-site": "cross-site",
        },
      }),
    );
    assert.equal(csrfLogout.status, 403);
  } finally {
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  }
});

test("owner login fails closed when tenant mapping is missing or ambiguous", async () => {
  const prevAllow = process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  const stamp = Date.now();
  const first = identity(`ambig_a_${stamp}`, `ambig_a_${stamp}@example.invalid`);
  const second = identity(`ambig_b_${stamp}`, `ambig_b_${stamp}@example.invalid`);
  const unmappedEmail = `unmapped_${stamp}@amicor.example`;
  try {
    await discoverLead(first, {
      name: "First Tenant",
      email: `first_${stamp}@bizco.org`,
      company: "First Co",
      consent: true,
      source: "cloudflare_amicor_leads",
      isSynthetic: false,
    });
    await discoverLead(second, {
      name: "Second Tenant",
      email: `second_${stamp}@bizco.org`,
      company: "Second Co",
      consent: true,
      source: "cloudflare_amicor_leads",
      isSynthetic: false,
    });
    await sql(`update pilot_accounts set owner_email=null where owner_sub in ($1,$2)`, [
      first.sub,
      second.sub,
    ]);
    process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = unmappedEmail;
    const unresolved = await resolveOwnerAccount({
      email: unmappedEmail,
      userId: `isf-unmapped-${stamp}`,
    });
    assert.equal(unresolved, null);
    await assert.rejects(
      () =>
        loginOwner({
          email: unmappedEmail,
          password: "existing-password",
          clientKey: `ambig-${stamp}`,
          fetchImpl: async () => ({
            ok: true,
            status: 200,
            json: async () => ({
              email: unmappedEmail,
              user_id: `isf-unmapped-${stamp}`,
              organization_id: "amicor",
            }),
          }),
        }),
      /owner_tenant_mapping_required/,
    );
    const firstDash = await dashboard(first);
    const secondDash = await dashboard(second);
    assert.equal(firstDash.metrics.genuine_leads, 1);
    assert.equal(secondDash.metrics.genuine_leads, 1);
    assert.notEqual(firstDash.organization_id, secondDash.organization_id);
  } finally {
    if (prevAllow !== undefined) process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = prevAllow;
    else delete process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST;
  }
});

test("owner login rate limit is stored durably for multi-instance use", async () => {
  const key = `durable-rate-${Date.now()}`;
  for (let i = 0; i < 8; i += 1) {
    await assert.rejects(
      () =>
        loginOwner({
          email: "nobody@example.invalid",
          password: "wrong",
          clientKey: key,
          fetchImpl: async () => ({ ok: false, status: 401, json: async () => ({}) }),
        }),
      /owner_email_not_allowlisted|invalid_owner_credentials/,
    );
  }
  await assert.rejects(
    () =>
      loginOwner({
        email: "nobody@example.invalid",
        password: "wrong",
        clientKey: key,
        fetchImpl: async () => ({ ok: false, status: 401, json: async () => ({}) }),
      }),
    /owner_login_rate_limited/,
  );
  const rows = await sql(`select count(*)::int as n from pilot_owner_login_attempts`);
  assert.ok(rows[0].n >= 1);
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
