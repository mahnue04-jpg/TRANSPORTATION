import assert from "node:assert/strict";
import test from "node:test";
import { sql } from "../lib/db.js";
import { applyWebhook, createCheckout, dashboard } from "../lib/pilot-store.js";
import {
  authClientKey,
  bindVerifiedOwnerIdentity,
  customerWorkspace,
  enforceAuthRateLimit,
  identityFromGrowthSession,
  loginGrowthAccount,
  logoutGrowthAccount,
  registerGrowthAccount,
  resetAuthRateLimitForTests,
  setupOwnerGrowthAccount,
  SESSION_COOKIE,
} from "../lib/customer-auth.js";
import { authResultIsCurrent } from "../lib/auth-epoch.js";
import { ensureAccount } from "../lib/pilot-store.js";

process.env.CURSOR_APP_ID = process.env.CURSOR_APP_ID || "growth-customer-auth-test";
process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "owner.growth@example.invalid";
delete process.env.NOVA_GROWTH_ALLOW_OPEN_ENROLLMENT;
delete process.env.STRIPE_SECRET_KEY;
delete process.env.NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED;

function cookieRequest(path, { method = "GET", body, cookie } = {}) {
  const headers = { "content-type": "application/json" };
  if (cookie) headers.cookie = `${SESSION_COOKIE}=${cookie}`;
  return new Request(`http://127.0.0.1:4310${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
}

function sessionCookieFrom(response) {
  const raw = response.headers.get("set-cookie") || "";
  const match = raw.match(new RegExp(`${SESSION_COOKIE}=([^;]+)`));
  return match ? match[1] : "";
}

test("unauthenticated dashboard, checkout, and version stay fail-closed", async () => {
  const { GET: dashboardGet } = await import("../app/api/dashboard/route.js");
  const { POST: checkoutPost } = await import("../app/api/checkout/route.js");
  const { GET: versionGet } = await import("../app/api/version/route.js");
  const dash = await dashboardGet(cookieRequest("/api/dashboard"));
  assert.equal(dash.status, 401);
  assert.equal((await dash.json()).error, "unauthorized");
  const checkout = await checkoutPost(
    cookieRequest("/api/checkout", {
      method: "POST",
      body: { offer_id: "growth_website_audit_49" },
    }),
  );
  assert.equal(checkout.status, 401);
  const version = await versionGet(cookieRequest("/api/version"));
  assert.equal(version.status, 401);
});

test("customer register/login creates isolated tenant and blocks owner CRM", async () => {
  const stamp = Date.now();
  const { POST: register } = await import("../app/api/auth/register/route.js");
  const { GET: dashboardGet } = await import("../app/api/dashboard/route.js");
  const { GET: workspaceGet } = await import("../app/api/customer/workspace/route.js");
  const created = await register(
    cookieRequest("/api/auth/register", {
      method: "POST",
      body: {
        email: `buyer.a.${stamp}@example.invalid`,
        password: "correct-horse-battery",
        business_name: "Buyer A",
      },
    }),
  );
  assert.equal(created.status, 200);
  const createdBody = await created.json();
  assert.equal(createdBody.role, "customer");
  assert.equal(createdBody.authenticated, true);
  const cookie = sessionCookieFrom(created);
  assert.ok(cookie);

  const crm = await dashboardGet(cookieRequest("/api/dashboard", { cookie }));
  assert.equal(crm.status, 403);
  assert.equal((await crm.json()).error, "owner_workspace_required");

  const workspace = await workspaceGet(cookieRequest("/api/customer/workspace", { cookie }));
  assert.equal(workspace.status, 200);
  const workspaceBody = await workspace.json();
  assert.equal(workspaceBody.role, "customer");
  assert.equal(workspaceBody.organization_id, createdBody.organization_id);
  assert.equal(workspaceBody.automatic_outreach_authorized, false);
});

test("customer checkout TEST is tenant-scoped, idempotent, and fulfillable", async () => {
  const stamp = Date.now();
  const a = await registerGrowthAccount({
    email: `buyer.iso.a.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Iso A",
  });
  const b = await registerGrowthAccount({
    email: `buyer.iso.b.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Iso B",
  });
  assert.notEqual(a.organization_id, b.organization_id);

  const identityA = {
    verified: true,
    sub: `growth-customer-${a.email}`,
    email: a.email,
    growth_role: "customer",
    organization_id: a.organization_id,
  };
  const loginA = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    a.email,
  ]);
  identityA.sub = loginA[0].owner_sub;

  const checkout = await createCheckout(identityA, {
    offerId: "growth_website_audit_49",
    successUrl: "http://127.0.0.1:4310/?checkout=success",
    cancelUrl: "http://127.0.0.1:4310/?checkout=cancel",
    livemode: false,
  });
  assert.equal(checkout.amount_total, 4900);
  assert.equal(checkout.stripe_mode, "TEST");
  assert.equal(checkout.customer_charged, false);
  assert.match(checkout.session_id, /^cs_test_/);

  const monthly = await createCheckout(identityA, {
    offerId: "growth_monthly_marketing_99",
    successUrl: "http://127.0.0.1:4310/?checkout=success",
    cancelUrl: "http://127.0.0.1:4310/?checkout=cancel",
    livemode: false,
  });
  assert.equal(monthly.amount_total, 9900);

  const paid = await applyWebhook(a.organization_id, {
    sessionId: checkout.session_id,
    eventId: `evt_${stamp}`,
    status: "complete",
    paymentStatus: "paid",
  });
  assert.equal(paid.status, "processed");
  const dup = await applyWebhook(a.organization_id, {
    sessionId: checkout.session_id,
    eventId: `evt_${stamp}`,
    status: "complete",
    paymentStatus: "paid",
  });
  assert.equal(dup.status, "duplicate");

  const workspaceA = await customerWorkspace({
    ...identityA,
    growth_role: "customer",
  });
  assert.equal(workspaceA.fulfillment.length, 1);
  assert.equal(workspaceA.fulfillment[0].session_id, checkout.session_id);

  const loginB = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    b.email,
  ]);
  const workspaceB = await customerWorkspace({
    verified: true,
    sub: loginB[0].owner_sub,
    email: b.email,
    growth_role: "customer",
    organization_id: b.organization_id,
  });
  assert.equal(workspaceB.checkouts.length, 0);
  assert.equal(workspaceB.fulfillment.length, 0);
});

test("owner allowlist maps onto existing owner tenant and session survives restart lookup", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.growth.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const ownerIdentity = {
    kind: "person",
    sub: `owner_map_${stamp}`,
    email: ownerEmail,
    verified: true,
  };
  const ownerDash = await dashboard(ownerIdentity);
  await assert.rejects(
    () =>
      registerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        businessName: "Should stay customer",
      }),
    /owner_email_reserved/,
  );
  const registered = await setupOwnerGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
    grokIdentity: { ...ownerIdentity, emailVerified: true },
  });
  assert.equal(registered.role, "owner");
  assert.equal(registered.organization_id, ownerDash.organization_id);

  const login = await loginGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
  });
  const request = cookieRequest("/api/auth/session", { cookie: login.session.token });
  const restored = await identityFromGrowthSession(request);
  assert.equal(restored.growth_role, "owner");
  assert.equal(restored.organization_id, ownerDash.organization_id);

  await logoutGrowthAccount(request);
  const afterLogout = await identityFromGrowthSession(request);
  assert.equal(afterLogout, null);

  const firstLogin = await loginGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
  });
  const relogin = await loginGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
  });
  const stale = await identityFromGrowthSession(
    cookieRequest("/api/auth/session", { cookie: firstLogin.session.token }),
  );
  assert.equal(stale, null);
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "someone.else@example.invalid";
  const revoked = await identityFromGrowthSession(
    cookieRequest("/api/auth/session", { cookie: relogin.session.token }),
  );
  assert.equal(revoked, null);
});

test("allowlisted public registration cannot claim the owner tenant", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.takeover.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  await dashboard({
    kind: "person",
    sub: `owner_takeover_${stamp}`,
    email: ownerEmail,
    verified: true,
  });
  await assert.rejects(
    () =>
      registerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        businessName: "Attacker",
      }),
    /owner_email_reserved/,
  );
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        grokIdentity: { verified: false },
      }),
    /owner_identity_required/,
  );
});

test("customer signup does not enable autonomous owner schedules", async () => {
  const stamp = Date.now();
  const account = await registerGrowthAccount({
    email: `sched.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Sched Buyer",
  });
  const schedules = await sql(`select window_kind from pilot_schedules where org_id=$1`, [
    account.organization_id,
  ]);
  assert.equal(schedules.length, 0);
});

test("growth session cookie overrides simulated local owner viewer", async () => {
  const prevApp = process.env.CURSOR_APP_ID;
  const prevVercel = process.env.VERCEL;
  delete process.env.CURSOR_APP_ID;
  delete process.env.VERCEL;
  try {
    const stamp = Date.now();
    const registered = await registerGrowthAccount({
      email: `cookie.priority.${stamp}@example.invalid`,
      password: "correct-horse-battery",
      businessName: "Cookie Priority",
    });
    const { GET: workspaceGet } = await import("../app/api/customer/workspace/route.js");
    const { GET: dashboardGet } = await import("../app/api/dashboard/route.js");
    const cookie = registered.session.token;
    const workspace = await workspaceGet(cookieRequest("/api/customer/workspace", { cookie }));
    assert.equal(workspace.status, 200);
    const body = await workspace.json();
    assert.equal(body.email, registered.email);
    const crm = await dashboardGet(cookieRequest("/api/dashboard", { cookie }));
    assert.equal(crm.status, 403);
  } finally {
    if (prevApp !== undefined) process.env.CURSOR_APP_ID = prevApp;
    else delete process.env.CURSOR_APP_ID;
    if (prevVercel !== undefined) process.env.VERCEL = prevVercel;
    else delete process.env.VERCEL;
  }
});

test("wrong password and non-allowlisted owner registration stay denied", async () => {
  const stamp = Date.now();
  await registerGrowthAccount({
    email: `deny.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Deny",
  });
  await assert.rejects(
    () =>
      loginGrowthAccount({
        email: `deny.${stamp}@example.invalid`,
        password: "wrong-password-value",
      }),
    /invalid_credentials/,
  );
  await assert.rejects(
    () =>
      registerGrowthAccount({
        email: `stranger.${stamp}@example.invalid`,
        password: "correct-horse-battery",
        roleHint: "owner",
      }),
    /owner_enrollment_not_authorized/,
  );
});

test("backup snapshot restore recovers customer checkout rows", async () => {
  const stamp = Date.now();
  const account = await registerGrowthAccount({
    email: `backup.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Backup Co",
  });
  const login = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    account.email,
  ]);
  const identity = {
    verified: true,
    sub: login[0].owner_sub,
    email: account.email,
    growth_role: "customer",
    organization_id: account.organization_id,
  };
  const checkout = await createCheckout(identity, {
    offerId: "growth_website_audit_49",
    livemode: false,
  });
  const snapshot = {
    accounts: await sql(`select * from growth_login_accounts where org_id=$1`, [
      account.organization_id,
    ]),
    checkouts: await sql(`select * from pilot_checkouts where org_id=$1`, [account.organization_id]),
  };
  await sql(`delete from pilot_checkouts where org_id=$1`, [account.organization_id]);
  const missing = await sql(`select id from pilot_checkouts where session_id=$1`, [
    checkout.session_id,
  ]);
  assert.equal(missing.length, 0);
  for (const row of snapshot.checkouts) {
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, stripe_mode, metadata_json)
       values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)`,
      [
        row.id,
        row.org_id,
        row.offer_id,
        row.session_id,
        row.status,
        row.payment_status,
        row.amount_total,
        row.simulation_only,
        row.stripe_mode || "TEST",
        JSON.stringify(row.metadata_json || {}),
      ],
    );
  }
  const restored = await sql(`select session_id, amount_total from pilot_checkouts where org_id=$1`, [
    account.organization_id,
  ]);
  assert.equal(restored[0].session_id, checkout.session_id);
  assert.equal(Number(restored[0].amount_total), 4900);
  assert.equal(snapshot.accounts[0].email, account.email);
});

test("verified owner setup recovers a preclaimed customer login and drops prior sessions", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.recover.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "other.owner@example.invalid";
  const attacker = await registerGrowthAccount({
    email: ownerEmail,
    password: "attacker-password-1",
    businessName: "Preclaim",
  });
  assert.equal(attacker.role, "customer");
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const ownerIdentity = {
    kind: "person",
    sub: `owner_recover_${stamp}`,
    email: ownerEmail,
    verified: true,
  };
  const ownerDash = await dashboard(ownerIdentity);
  const recovered = await setupOwnerGrowthAccount({
    email: ownerEmail,
    password: "owner-chosen-password",
    grokIdentity: { ...ownerIdentity, emailVerified: true },
  });
  assert.equal(recovered.role, "owner");
  assert.equal(recovered.organization_id, ownerDash.organization_id);
  const stale = await identityFromGrowthSession(
    cookieRequest("/api/auth/session", { cookie: attacker.session.token }),
  );
  assert.equal(stale, null);
  await assert.rejects(
    () => loginGrowthAccount({ email: ownerEmail, password: "attacker-password-1" }),
    /invalid_credentials/,
  );
  const ownerLogin = await loginGrowthAccount({
    email: ownerEmail,
    password: "owner-chosen-password",
  });
  assert.equal(ownerLogin.role, "owner");
  assert.equal(ownerLogin.organization_id, ownerDash.organization_id);
});

test("owner setup rejects simulated or unverified identity", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.auth.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        grokIdentity: {
          verified: true,
          simulated: true,
          email: ownerEmail,
          emailVerified: true,
        },
      }),
    /owner_identity_required/,
  );
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        grokIdentity: {
          verified: true,
          simulated: false,
          email: ownerEmail,
          emailVerified: false,
        },
      }),
    /owner_email_unverified/,
  );
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: ownerEmail,
        password: "correct-horse-battery",
        grokIdentity: {
          verified: true,
          simulated: false,
          email: "other@example.invalid",
          emailVerified: true,
        },
      }),
    /owner_enrollment_not_authorized/,
  );
});

test("LIVE checkout stays fail-closed when live billing is not authorized", async () => {
  const stamp = Date.now();
  const account = await registerGrowthAccount({
    email: `live.block.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Live Block",
  });
  const login = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    account.email,
  ]);
  await assert.rejects(
    () =>
      createCheckout(
        {
          verified: true,
          sub: login[0].owner_sub,
          email: account.email,
          growth_role: "customer",
          organization_id: account.organization_id,
        },
        { offerId: "growth_website_audit_49", livemode: true },
      ),
    /live_stripe_not_authorized/,
  );
});

test("customer return and simulated checkout stay recoverable", async () => {
  const src = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../app/page.js", import.meta.url), "utf8"),
  );
  assert.match(src, /checkout\.checkout_url && checkout\.stripe_api_called && !checkout\.simulation_only/);
  assert.match(src, /reconcileError/);
  assert.match(src, /checkoutReturnFailed/);
  assert.match(src, /Retry payment confirmation/);
  assert.match(src, /Duplicate LIVE payment was not fulfilled again/);
  assert.match(src, /\/api\/customer\/workspace/);
  assert.match(src, /checkout\.reconciled \|\| checkout\.payment_status === "paid"/);
  const store = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../lib/pilot-store.js", import.meta.url), "utf8"),
  );
  assert.match(store, /liveSession\.payment_status === "paid"/);
  assert.match(store, /checkout_payment_pending/);
  assert.match(store, /liveSession\.status === "expired"/);
  assert.match(store, /live_stripe_not_authorized/);
  assert.match(store, /uq_pilot_checkouts_live_open_offer/);
  assert.match(store, /existing\.payment_status === "unpaid"/);
  assert.match(store, /live_checkout_conflict_retry/);
  const migration = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../migrations/007_auth_checkout_hardening.sql", import.meta.url), "utf8"),
  );
  assert.match(migration, /row_number\(\)/);
  assert.match(migration, /status in \('open', 'complete', 'reconciled'\)/);
  assert.match(migration, /duplicate_paid/);
  assert.match(store, /findLiveCheckoutGuard/);
  assert.match(store, /payment_status='paid'/);
  assert.match(store, /expireSupersededLiveCheckouts/);
  assert.match(store, /parkOtherUnpaidLiveCheckouts/);
  assert.match(store, /duplicate_live_payment/);
  assert.match(store, /status not in \('expired', 'superseded', 'duplicate_paid'\)/);
  assert.match(store, /status='superseded' and payment_status <> 'paid'/);
  const repair = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../migrations/009_live_checkout_paid_guard.sql", import.meta.url), "utf8"),
  );
  assert.match(repair, /status in \('open', 'complete', 'reconciled'\)/);
  assert.match(repair, /superseded/);
  const expiryRepair = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../migrations/010_live_checkout_stripe_expiry.sql", import.meta.url), "utf8"),
  );
  assert.match(expiryRepair, /status = 'superseded'/);
  assert.match(expiryRepair, /status = 'expired'/);
  const auth = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../lib/customer-auth.js", import.meta.url), "utf8"),
  );
  assert.match(auth, /credential_version/);
  const page = await import("node:fs/promises").then((fs) =>
    fs.readFile(new URL("../app/page.js", import.meta.url), "utf8"),
  );
  assert.match(page, /authResultIsCurrent\(epoch, authEpoch\.current\)/);
  assert.match(page, /window\.location\.assign\(target\.href\)/);
  const checkoutFn = page.slice(page.indexOf("async function customerCheckout"));
  assert.ok(checkoutFn.indexOf("authResultIsCurrent") < checkoutFn.indexOf("window.location.assign"));
  assert.equal(authResultIsCurrent(1, 1), true);
  assert.equal(authResultIsCurrent(1, 2), false);
});

test("verified Grok owner binds to the password-mapped tenant and fails closed on mismatch", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.bind.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const mapped = await dashboard({
    kind: "person",
    sub: `owner_bind_mapped_${stamp}`,
    email: ownerEmail,
    verified: true,
  });
  const setup = await setupOwnerGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
    grokIdentity: {
      verified: true,
      simulated: false,
      kind: "person",
      sub: `owner_bind_mapped_${stamp}`,
      email: ownerEmail,
      emailVerified: true,
    },
  });
  assert.equal(setup.organization_id, mapped.organization_id);

  const bound = await bindVerifiedOwnerIdentity({
    verified: true,
    simulated: false,
    kind: "person",
    sub: `owner_bind_mapped_${stamp}`,
    email: ownerEmail,
    emailVerified: true,
  });
  assert.equal(bound.organization_id, mapped.organization_id);
  assert.equal(bound.growth_role, "owner");
  const account = await ensureAccount(bound);
  assert.equal(account.org_id, mapped.organization_id);

  await sql(
    `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
     values ($1,$2,'Other bind tenant',$3,'owner')`,
    [
      `owner_bind_other_${stamp}`,
      `pilot-org-bind-other-${stamp}`,
      `other.bind.${stamp}@example.invalid`,
    ],
  );
  await assert.rejects(
    () =>
      bindVerifiedOwnerIdentity({
        verified: true,
        simulated: false,
        kind: "person",
        sub: `owner_bind_other_${stamp}`,
        email: ownerEmail,
        emailVerified: true,
      }),
    /owner_tenant_mismatch/,
  );
  await assert.rejects(
    () =>
      bindVerifiedOwnerIdentity(
        {
          verified: true,
          simulated: false,
          kind: "person",
          sub: `owner_bind_mapped_${stamp}`,
          email: ownerEmail,
          emailVerified: true,
        },
        {
          growth_role: "customer",
          email: `buyer.bind.${stamp}@example.invalid`,
          organization_id: "pilot-org-customer",
        },
      ),
    /owner_tenant_mismatch/,
  );
  await assert.rejects(
    () =>
      ensureAccount({
        verified: true,
        growth_role: "owner",
        sub: `owner_bind_other_${stamp}`,
        email: ownerEmail,
        organization_id: mapped.organization_id,
      }),
    /owner_tenant_mismatch/,
  );
});

test("removed owner can be replaced only by a verified allowlisted identity", async () => {
  const stamp = Date.now();
  const firstEmail = `owner.first.${stamp}@example.invalid`;
  const nextEmail = `owner.next.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = firstEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const firstDash = await dashboard({
    kind: "person",
    sub: `owner_first_${stamp}`,
    email: firstEmail,
    verified: true,
  });
  const first = await setupOwnerGrowthAccount({
    email: firstEmail,
    password: "correct-horse-battery",
    grokIdentity: {
      verified: true,
      simulated: false,
      email: firstEmail,
      emailVerified: true,
      sub: `owner_first_${stamp}`,
    },
  });
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = `${firstEmail},${nextEmail}`;
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: nextEmail,
        password: "replacement-password",
        grokIdentity: {
          verified: true,
          simulated: false,
          email: nextEmail,
          emailVerified: true,
          sub: `owner_next_${stamp}`,
        },
      }),
    /owner_account_exists/,
  );
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = nextEmail;
  const stale = await identityFromGrowthSession(
    cookieRequest("/api/auth/session", { cookie: first.session.token }),
  );
  assert.equal(stale, null);
  await assert.rejects(
    () =>
      setupOwnerGrowthAccount({
        email: nextEmail,
        password: "replacement-password",
        grokIdentity: {
          verified: true,
          simulated: true,
          email: nextEmail,
          emailVerified: true,
          sub: `owner_next_${stamp}`,
        },
      }),
    /owner_identity_required/,
  );
  const replaced = await setupOwnerGrowthAccount({
    email: nextEmail,
    password: "replacement-password",
    grokIdentity: {
      verified: true,
      simulated: false,
      email: nextEmail,
      emailVerified: true,
      sub: `owner_next_${stamp}`,
    },
  });
  assert.equal(replaced.role, "owner");
  assert.equal(replaced.organization_id, firstDash.organization_id);
  await assert.rejects(
    () => loginGrowthAccount({ email: firstEmail, password: "correct-horse-battery" }),
    /invalid_credentials/,
  );
  const nextLogin = await loginGrowthAccount({
    email: nextEmail,
    password: "replacement-password",
  });
  assert.equal(nextLogin.organization_id, firstDash.organization_id);
});

test("auth rate limit uses the proxy hop and rejects spoofed forwarded headers", async () => {
  resetAuthRateLimitForTests();
  const spoofed = new Request("http://127.0.0.1:4310/api/auth/login", {
    headers: {
      "x-forwarded-for": "198.51.100.10, 203.0.113.80",
      "x-real-ip": "203.0.113.80",
    },
  });
  assert.equal(authClientKey(spoofed), "203.0.113.80");
  const rotatedLeft = new Request("http://127.0.0.1:4310/api/auth/login", {
    headers: { "x-forwarded-for": "198.51.100.99, 203.0.113.80" },
  });
  assert.equal(authClientKey(rotatedLeft), "203.0.113.80");
  assert.throws(
    () =>
      authClientKey(
        new Request("http://127.0.0.1:4310/api/auth/login", {
          headers: { "x-forwarded-for": "not-an-ip" },
        }),
      ),
    /untrusted_forwarded_header/,
  );
  assert.throws(
    () =>
      authClientKey(
        new Request("http://127.0.0.1:4310/api/auth/login", {
          headers: {
            "x-forwarded-for": "203.0.113.80",
            "x-real-ip": "198.51.100.10",
          },
        }),
      ),
    /untrusted_forwarded_header/,
  );

  const { POST: login } = await import("../app/api/auth/login/route.js");
  for (let i = 0; i < 20; i += 1) {
    enforceAuthRateLimit(
      new Request("http://127.0.0.1:4310/api/auth/login", {
        headers: { "x-forwarded-for": `198.51.100.${i}, 203.0.113.81` },
      }),
    );
  }
  const limited = await login(
    new Request("http://127.0.0.1:4310/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-forwarded-for": "198.51.100.200, 203.0.113.81",
      },
      body: JSON.stringify({
        email: "rate.limit@example.invalid",
        password: "correct-horse-battery",
      }),
    }),
  );
  assert.equal(limited.status, 429);
  assert.equal((await limited.json()).error, "rate_limited");
  const spoofRejected = await login(
    new Request("http://127.0.0.1:4310/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-forwarded-for": "attacker.example",
      },
      body: JSON.stringify({
        email: "rate.limit@example.invalid",
        password: "correct-horse-battery",
      }),
    }),
  );
  assert.equal(spoofRejected.status, 400);
  assert.equal((await spoofRejected.json()).error, "untrusted_forwarded_header");
  resetAuthRateLimitForTests();
});

test("replacement owner is not locked out by an earlier workspace tenant", async () => {
  const stamp = Date.now();
  const firstEmail = `owner.lock.first.${stamp}@example.invalid`;
  const nextEmail = `owner.lock.next.${stamp}@example.invalid`;
  const nextSub = `owner_lock_next_${stamp}`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = firstEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const firstDash = await dashboard({
    kind: "person",
    sub: `owner_lock_first_${stamp}`,
    email: firstEmail,
    verified: true,
  });
  await setupOwnerGrowthAccount({
    email: firstEmail,
    password: "correct-horse-battery",
    grokIdentity: {
      verified: true,
      simulated: false,
      email: firstEmail,
      emailVerified: true,
      sub: `owner_lock_first_${stamp}`,
    },
  });
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = nextEmail;
  await assert.rejects(
    () =>
      dashboard({
        kind: "person",
        sub: nextSub,
        email: nextEmail,
        verified: true,
        growth_role: "owner",
      }),
    /owner_setup_required/,
  );
  const stray = await sql(`select org_id from pilot_accounts where owner_sub=$1`, [nextSub]);
  assert.equal(stray.length, 0);
  const replaced = await setupOwnerGrowthAccount({
    email: nextEmail,
    password: "replacement-password",
    grokIdentity: {
      verified: true,
      simulated: false,
      email: nextEmail,
      emailVerified: true,
      sub: nextSub,
    },
  });
  assert.equal(replaced.organization_id, firstDash.organization_id);
  const bound = await bindVerifiedOwnerIdentity({
    verified: true,
    simulated: false,
    kind: "person",
    sub: nextSub,
    email: nextEmail,
    emailVerified: true,
  });
  assert.equal(bound.organization_id, firstDash.organization_id);
  const owners = await sql(`select email from growth_login_accounts where role='owner'`);
  assert.equal(owners.length, 1);
  assert.equal(owners[0].email, nextEmail);
});

test("a second owner login cannot be stored beside the current owner", async () => {
  const stamp = Date.now();
  const ownerEmail = `owner.unique.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = ownerEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const ownerDash = await dashboard({
    kind: "person",
    sub: `owner_unique_${stamp}`,
    email: ownerEmail,
    verified: true,
  });
  await setupOwnerGrowthAccount({
    email: ownerEmail,
    password: "correct-horse-battery",
    grokIdentity: {
      verified: true,
      simulated: false,
      email: ownerEmail,
      emailVerified: true,
      sub: `owner_unique_${stamp}`,
    },
  });
  await assert.rejects(
    () =>
      sql(
        `insert into growth_login_accounts (id, email, password_hash, role, org_id, owner_sub)
         values ($1,$2,'x','owner',$3,$4)`,
        [`gla_dup_${stamp}`, `owner.dup.${stamp}@example.invalid`, ownerDash.organization_id, `dup_${stamp}`],
      ),
    /uq_growth_login_accounts_one_owner|duplicate key|unique/i,
  );
  const owners = await sql(`select email from growth_login_accounts where role='owner'`);
  assert.equal(owners.length, 1);
  assert.equal(owners[0].email, ownerEmail);
});

test("a reserved customer session stays on its own tenant for checkout", async () => {
  const stamp = Date.now();
  const reservedEmail = `buyer.reserved.${stamp}@example.invalid`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "other.owner@example.invalid";
  const customer = await registerGrowthAccount({
    email: reservedEmail,
    password: "correct-horse-battery",
    businessName: "Reserved Buyer",
  });
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = reservedEmail;
  await sql(`delete from growth_login_accounts where role='owner'`);
  const ownerDash = await dashboard({
    kind: "person",
    sub: `owner_reserved_${stamp}`,
    email: reservedEmail,
    verified: true,
    growth_role: "owner",
  });
  assert.notEqual(ownerDash.organization_id, customer.organization_id);
  const login = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    reservedEmail,
  ]);
  const checkout = await createCheckout(
    {
      verified: true,
      sub: login[0].owner_sub,
      email: reservedEmail,
      growth_role: "customer",
      organization_id: customer.organization_id,
    },
    { offerId: "growth_website_audit_49", livemode: false },
  );
  const rows = await sql(`select org_id from pilot_checkouts where session_id=$1`, [checkout.session_id]);
  assert.equal(rows[0].org_id, customer.organization_id);
  assert.notEqual(rows[0].org_id, ownerDash.organization_id);
});

test("retired owner tenants are not rebound or scheduled", async () => {
  const stamp = Date.now();
  const email = `owner.retired.${stamp}@example.invalid`;
  const straySub = `owner_retired_${stamp}`;
  const strayOrg = `pilot-org-retired-${stamp}`;
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = email;
  await sql(
    `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
     values ($1,$2,'Retired stray',null,'retired')`,
    [straySub, strayOrg],
  );
  await sql(
    `insert into pilot_schedules (org_id, window_kind, enabled, next_due_at)
     values ($1,'prospecting',true,now())`,
    [strayOrg],
  );
  const bound = await bindVerifiedOwnerIdentity({
    verified: true,
    simulated: false,
    kind: "person",
    sub: straySub,
    email,
    emailVerified: true,
  });
  assert.equal(bound.organization_id, null);
  await assert.rejects(() => ensureAccount(bound), /owner_setup_required/);
  const retired = await sql(`select owner_email, account_role from pilot_accounts where org_id=$1`, [
    strayOrg,
  ]);
  assert.equal(retired[0].account_role, "retired");
  assert.equal(retired[0].owner_email, null);
  const mappedOrg = `pilot-org-retired-mapped-${stamp}`;
  await sql(
    `insert into pilot_accounts (owner_sub, org_id, business_name, owner_email, account_role)
     values ($1,$2,'Mapped owner',$3,'owner')`,
    [`owner_retired_mapped_${stamp}`, mappedOrg, email],
  );
  await assert.rejects(() => ensureAccount(bound), /owner_setup_required/);
  await sql(`delete from growth_login_accounts where role='owner'`);
  await sql(
    `insert into growth_login_accounts (id, email, password_hash, role, org_id, owner_sub)
     values ($1,$2,'x','owner',$3,$4)`,
    [`gla_retired_${stamp}`, email, mappedOrg, `owner_retired_mapped_${stamp}`],
  );
  const rebound = await ensureAccount(bound);
  assert.equal(rebound.org_id, mappedOrg);
  await assert.rejects(
    () =>
      ensureAccount({
        verified: true,
        simulated: false,
        growth_role: "owner",
        sub: straySub,
        email,
        emailVerified: false,
      }),
    /owner_tenant_mismatch/,
  );
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = "someone.else@example.invalid";
  await assert.rejects(() => ensureAccount(bound), /owner_tenant_mismatch/);
  process.env.NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST = email;
  const stillRetired = await sql(`select owner_email, account_role from pilot_accounts where org_id=$1`, [
    strayOrg,
  ]);
  assert.equal(stillRetired[0].account_role, "retired");
  assert.equal(stillRetired[0].owner_email, null);
  await assert.rejects(
    () =>
      ensureAccount({
        verified: true,
        growth_role: "owner",
        sub: straySub,
        email,
        organization_id: strayOrg,
      }),
    /owner_tenant_mismatch/,
  );
  const { tickDueSchedulesAllOrgs } = await import("../lib/pilot-store.js");
  const tick = await tickDueSchedulesAllOrgs({ force: true });
  const touched = [...(tick.results || []), ...(tick.failures || [])].some(
    (row) => row.organization_id === strayOrg,
  );
  assert.equal(touched, false);
});

test("expired checkout rows do not block a replacement checkout", async () => {
  const stamp = Date.now();
  const account = await registerGrowthAccount({
    email: `cap.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Cap Co",
  });
  const login = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    account.email,
  ]);
  const identity = {
    verified: true,
    sub: login[0].owner_sub,
    email: account.email,
    growth_role: "customer",
    organization_id: account.organization_id,
  };
  for (let i = 0; i < 100; i += 1) {
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, stripe_mode, metadata_json)
       values ($1,$2,'growth_website_audit_49',$3,'expired','unpaid',4900,true,'TEST','{}'::jsonb)`,
      [`co_cap_${stamp}_${i}`, account.organization_id, `cs_test_cap_${stamp}_${i}`],
    );
  }
  const checkout = await createCheckout(identity, {
    offerId: "growth_website_audit_49",
    livemode: false,
  });
  assert.match(checkout.session_id, /^cs_test_/);
});

test("parked checkout rows do not consume replacement capacity", async () => {
  const stamp = Date.now();
  const account = await registerGrowthAccount({
    email: `park.${stamp}@example.invalid`,
    password: "correct-horse-battery",
    businessName: "Park Co",
  });
  const login = await sql(`select owner_sub from growth_login_accounts where lower(email)=$1`, [
    account.email,
  ]);
  const identity = {
    verified: true,
    sub: login[0].owner_sub,
    email: account.email,
    growth_role: "customer",
    organization_id: account.organization_id,
  };
  for (let i = 0; i < 100; i += 1) {
    await sql(
      `insert into pilot_checkouts
        (id, org_id, offer_id, session_id, status, payment_status, amount_total, simulation_only, stripe_mode, metadata_json)
       values ($1,$2,'growth_website_audit_49',$3,$4,'unpaid',4900,true,'TEST','{}'::jsonb)`,
      [
        `co_park_${stamp}_${i}`,
        account.organization_id,
        `cs_test_park_${stamp}_${i}`,
        i % 2 === 0 ? "superseded" : "duplicate_paid",
      ],
    );
  }
  const checkout = await createCheckout(identity, {
    offerId: "growth_website_audit_49",
    livemode: false,
  });
  assert.match(checkout.session_id, /^cs_test_/);
});

test("LIVE paid guard migration keeps one paid row and parks unpaid duplicates", async () => {
  const { PGlite } = await import("@electric-sql/pglite");
  const { readFile } = await import("node:fs/promises");
  const db = new PGlite();
  await db.exec(`
    create table pilot_checkouts (
      id text primary key, org_id text not null, offer_id text not null, session_id text not null,
      status text not null, payment_status text not null, stripe_mode text, created_at timestamptz not null default now()
    );
    create table growth_login_accounts (id text primary key);
    create table growth_sessions (id text primary key);
  `);
  await db.query(`insert into pilot_checkouts (id, org_id, offer_id, session_id, status, payment_status, stripe_mode, created_at) values
    ('paid','org1','growth_website_audit_49','cs_live_paid','reconciled','paid','LIVE', now() - interval '2 minutes'),
    ('newer','org1','growth_website_audit_49','cs_live_newer','open','unpaid','LIVE', now()),
    ('paid2','org1','growth_website_audit_49','cs_live_paid2','complete','paid','LIVE', now() - interval '1 minutes')`);
  for (const file of [
    "migrations/007_auth_checkout_hardening.sql",
    "migrations/008_live_checkout_index_repair.sql",
    "migrations/009_live_checkout_paid_guard.sql",
  ]) {
    await db.exec(await readFile(new URL(`../${file}`, import.meta.url), "utf8"));
  }
  const rows = await db.query(
    `select id, status, payment_status from pilot_checkouts order by id`,
  );
  const byId = Object.fromEntries(rows.rows.map((row) => [row.id, row]));
  assert.equal(byId.paid2.status, "complete");
  assert.equal(byId.paid2.payment_status, "paid");
  assert.equal(byId.paid.status, "duplicate_paid");
  assert.equal(byId.newer.status, "superseded");
  assert.equal(byId.newer.payment_status, "unpaid");
  await db.query(
    `update pilot_checkouts set status='expired' where id='newer'`,
  );
  await db.exec(
    await readFile(new URL("../migrations/010_live_checkout_stripe_expiry.sql", import.meta.url), "utf8"),
  );
  const repaired = await db.query(`select status, payment_status from pilot_checkouts where id='newer'`);
  assert.equal(repaired.rows[0].status, "superseded");
  assert.equal(repaired.rows[0].payment_status, "unpaid");
  await db.close();
});
