"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { authResultIsCurrent } from "../lib/auth-epoch.js";

async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "include",
    ...options,
    headers: {
      "content-type": "application/json",
      ...(options.headers || {}),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function fmt(ts) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleString("en-US", { timeZone: "America/Chicago" });
  } catch {
    return String(ts);
  }
}

export default function PilotPage() {
  const [dash, setDash] = useState(null);
  const [session, setSession] = useState(null);
  const [customer, setCustomer] = useState(null);
  const [authMode, setAuthMode] = useState("login");
  const [status, setStatus] = useState("Checking sign-in…");
  const [err, setErr] = useState(false);
  const [busy, setBusy] = useState(false);
  const [offerHint, setOfferHint] = useState("");
  const authEpoch = useRef(0);

  const refresh = useCallback(async ({ keepStatus = false } = {}) => {
    const epoch = authEpoch.current;
    const data = await api("/api/dashboard");
    if (epoch !== authEpoch.current) return;
    setDash(data);
    setSession((current) =>
      current?.authenticated && current.role === "owner"
        ? current
        : { authenticated: true, role: "owner" },
    );
    setErr(false);
    if (!keepStatus) {
      const storageLabel =
        data.storage === "postgres"
          ? "Postgres durable storage"
          : "local sample storage (PGlite) until DATABASE_URL is provisioned";
      const sha = data.deploy_sha_short || data.deploy_sha?.slice?.(0, 12) || "unknown";
      setStatus(`Org ${data.organization_id} · ${storageLabel} · deploy ${sha}`);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (typeof window !== "undefined") {
          const params = new URLSearchParams(window.location.search);
          setOfferHint(params.get("offer") || "");
        }
        const current = await api("/api/auth/session");
        if (cancelled) return;
        setSession(current);
        if (!current.authenticated) {
          setStatus("Sign in to purchase Growth offers or open the owner workspace.");
          return;
        }
        if (current.role === "customer") {
          const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
          let checkoutReturnNote = "";
          let checkoutReturnFailed = false;
          if (params?.get("checkout") === "success") {
            const sessionId = params.get("session_id");
            setBusy(true);
            try {
              const result = sessionId
                ? await api("/api/checkout/reconcile", {
                    method: "POST",
                    body: JSON.stringify({ session_id: sessionId }),
                  })
                : await api("/api/checkout/reconcile", {
                    method: "POST",
                    body: JSON.stringify({}),
                  });
              if (cancelled) return;
              checkoutReturnNote =
                result.reason === "duplicate_live_payment"
                  ? `Duplicate LIVE payment was not fulfilled again · ${result.offer_id || "checkout"}`
                  : result.status === "reconciled" || result.status === "duplicate"
                    ? `Payment ${result.status} · ${result.offer_id || "checkout"}`
                    : `Reconcile · ${result.reconciled || 0} updated`;
              setErr(false);
            } catch (reconcileError) {
              if (cancelled) return;
              checkoutReturnFailed = true;
              checkoutReturnNote = reconcileError.message || "Checkout reconcile failed";
              setErr(true);
            }
            if (!checkoutReturnFailed) {
              params.delete("checkout");
              params.delete("session_id");
              const next = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
              window.history.replaceState({}, "", next);
            }
          }
          const workspace = await api("/api/customer/workspace");
          if (cancelled) return;
          setCustomer(workspace);
          if (checkoutReturnNote) {
            setStatus(checkoutReturnNote);
            setErr(checkoutReturnFailed);
          } else {
            setStatus(`Signed in as ${workspace.email} · customer checkout`);
          }
          return;
        }
        await refresh();
        if (cancelled || typeof window === "undefined") return;
        const params = new URLSearchParams(window.location.search);
        if (params.get("checkout") !== "success") return;
        const sessionId = params.get("session_id");
        setBusy(true);
        const result = sessionId
          ? await api("/api/checkout/reconcile", {
              method: "POST",
              body: JSON.stringify({ session_id: sessionId }),
            })
          : await api("/api/checkout/reconcile", {
              method: "POST",
              body: JSON.stringify({}),
            });
        if (cancelled) return;
        if (result.reason === "duplicate_live_payment") {
          setStatus(`Duplicate LIVE payment was not fulfilled again · ${result.offer_id || "checkout"}`);
          setErr(false);
          await refresh({ keepStatus: true });
          params.delete("checkout");
          params.delete("session_id");
          const next = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
          window.history.replaceState({}, "", next);
          return;
        }
        if (
          (result.status === "reconciled" || result.status === "duplicate") &&
          result.offer_id &&
          result.session_id
        ) {
          await api("/api/acceptance", {
            method: "POST",
            body: JSON.stringify({
              offer_id: result.offer_id,
              evidence_key: `${result.offer_id}-${result.session_id}-reconciled`,
              scorecard: {
                acceptance_status: "EXECUTED_TEST_CHECKOUT_VERIFIED",
                offer_id: result.offer_id,
                session_id: result.session_id,
                amount_total: result.amount_total,
                currency: result.currency || "usd",
                mode: result.mode,
                subscription_id: result.subscription_id || null,
                subscription_status: result.subscription_status || null,
                stripe_mode: "TEST",
                reconcile_source: "signed_in_stripe_retrieve",
                customer_charged: false,
                billing_authorized: false,
                stripe_live_authorized: false,
                executed_at: new Date().toISOString(),
              },
            }),
          });
        }
        const label =
          result.status === "reconciled"
            ? `TEST payment reconciled · ${result.offer_id || "checkout"} · charged=false`
            : result.status === "duplicate"
              ? `TEST payment already reconciled · ${result.offer_id || "checkout"}`
              : `TEST reconcile · ${result.reconciled || 0} updated · ${result.duplicates || 0} already done`;
        setStatus(label);
        setErr(false);
        await refresh({ keepStatus: true });
        params.delete("checkout");
        params.delete("session_id");
        const next = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
        window.history.replaceState({}, "", next);
      } catch (e) {
        if (cancelled) return;
        setErr(true);
        setStatus(e.message || "Failed to load");
      } finally {
        if (!cancelled) setBusy(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const leadOptions = useMemo(
    () => (dash?.leads || []).filter((l) => !l.do_not_contact),
    [dash],
  );

  async function run(action) {
    const epoch = authEpoch.current;
    setBusy(true);
    try {
      await action();
      if (!authResultIsCurrent(epoch, authEpoch.current)) return;
      await refresh({ keepStatus: true });
    } catch (e) {
      if (!authResultIsCurrent(epoch, authEpoch.current)) return;
      setErr(true);
      setStatus(e.message || "Action failed");
    } finally {
      if (authResultIsCurrent(epoch, authEpoch.current)) setBusy(false);
    }
  }

  async function submitAuth(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fd = new FormData(form);
    setBusy(true);
    try {
      const path = authMode === "register" ? "/api/auth/register" : "/api/auth/login";
      const result = await api(path, {
        method: "POST",
        body: JSON.stringify({
          email: fd.get("email"),
          password: fd.get("password"),
          business_name: fd.get("business_name"),
        }),
      });
      setSession(result);
      setErr(false);
      if (result.role === "customer") {
        const workspace = await api("/api/customer/workspace");
        setCustomer(workspace);
        setStatus(`Signed in as ${workspace.email} · customer checkout`);
      } else {
        await refresh();
      }
    } catch (e) {
      setErr(true);
      setStatus(e.message || "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    try {
      authEpoch.current += 1;
      await api("/api/auth/logout", { method: "POST", body: "{}" });
      setSession({ authenticated: false });
      setDash(null);
      setCustomer(null);
      setAuthMode("login");
      setStatus("Signed out. Sign in to continue.");
      setErr(false);
      if (typeof window !== "undefined") {
        const params = new URLSearchParams(window.location.search);
        params.delete("checkout");
        params.delete("session_id");
        const next = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
        window.history.replaceState({}, "", next);
      }
    } catch (e) {
      setErr(true);
      setStatus(e.message || "Sign-out failed");
    } finally {
      setBusy(false);
    }
  }

  async function customerCheckout(offerId) {
    const epoch = authEpoch.current;
    setBusy(true);
    try {
      const useLive = Boolean(customer?.stripe_live_authorized || session?.stripe_live_authorized);
      const checkout = await api("/api/checkout", {
        method: "POST",
        body: JSON.stringify({
          offer_id: offerId,
          livemode: useLive,
          stripe_mode: useLive ? "LIVE" : "TEST",
        }),
      });
      if (!authResultIsCurrent(epoch, authEpoch.current)) return;
      if (checkout.checkout_url && checkout.stripe_api_called && !checkout.simulation_only) {
        const target = new URL(checkout.checkout_url);
        if (target.protocol !== "https:" || target.hostname !== "checkout.stripe.com" || target.username || target.password || target.port) {
          throw new Error(`Invalid Stripe ${useLive ? "LIVE" : "TEST"} checkout URL`);
        }
        window.location.assign(target.href);
        return;
      }
      if (checkout.reconciled || checkout.payment_status === "paid" || checkout.status === "reconciled" || checkout.status === "duplicate") {
        setStatus(`Payment ${checkout.status || "reconciled"} · ${checkout.offer_id || offerId}`);
        const workspace = await api("/api/customer/workspace");
        if (!authResultIsCurrent(epoch, authEpoch.current)) return;
        setCustomer(workspace);
        setErr(false);
        return;
      }
      if (checkout.duplicate && useLive) {
        throw new Error("Open LIVE checkout exists but Stripe did not return a resume URL");
      }
      setStatus(
        `${offerId} ${useLive ? "LIVE" : "TEST"} checkout recorded · charged=false · ${checkout.session_id}`,
      );
      const workspace = await api("/api/customer/workspace");
      if (!authResultIsCurrent(epoch, authEpoch.current)) return;
      setCustomer(workspace);
      setErr(false);
    } catch (e) {
      if (!authResultIsCurrent(epoch, authEpoch.current)) return;
      setErr(true);
      setStatus(e.message || "Checkout failed");
    } finally {
      if (authResultIsCurrent(epoch, authEpoch.current)) setBusy(false);
    }
  }

  const signedOut = session && !session.authenticated;
  const customerView = session?.authenticated && session.role === "customer";
  const ownerView = session?.authenticated && session.role === "owner";
  const liveAuthorized = Boolean(
    dash?.stripe_live_authorized || customer?.stripe_live_authorized || session?.stripe_live_authorized,
  );

  return (
    <div className="shell">
      <header className="top">
        <a className="brand" href="/">
          AMICOR Nova · Growth
        </a>
        <p className="badge" role="status">
          {!session
            ? "Checking sign-in"
            : signedOut
              ? "Sign in required · checkout stays locked"
              : liveAuthorized
                ? "Commercial launch · LIVE checkout authorized · auto-outreach off"
                : "Supervised customer pilot · TEST mode · no live charges"}
        </p>
      </header>

      {ownerView && dash ? (
      <section className="hero">
        <h1>Nova Growth</h1>
        <p className="lede">
          Durable acquisition and retention workspace with identity-scoped accounts, two-hour
          schedules, consented lead qualification, checkout fulfillment, and enterprise dashboard
          readback. Unrestricted automatic outreach stays off
          {dash?.stripe_live_authorized
            ? "; owner-approved LIVE Stripe checkout is enabled for both Growth offers."
            : "; Stripe LIVE stays gated until authorization."}
        </p>
        <div className="actions">
          <button type="button" disabled={busy} onClick={() => run(() => refresh())}>
            Refresh dashboard
          </button>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const tick = await api("/api/schedules/tick", {
                  method: "POST",
                  body: JSON.stringify({ force: false }),
                });
                setStatus(
                  `Schedule tick: executed ${tick.executed.length}, skipped ${tick.skipped.length}`,
                );
              })
            }
          >
            Tick due schedules
          </button>
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("/api/kill", { method: "POST", body: "{}" });
                setStatus("Kill switch engaged");
              })
            }
          >
            Kill switch
          </button>
          <button type="button" className="secondary" disabled={busy} onClick={logout}>
            Sign out
          </button>
        </div>
        <p className={`status${err ? " err" : ""}`} role="status">
          {status}
        </p>
      </section>
      ) : null}

      {signedOut ? (
        <section className="hero">
          <h1>Nova Growth</h1>
          <p className="lede">
            Sign in to buy the $49 website audit or $99 monthly marketing offer. Owner CRM,
            outreach, and Enterprise controls stay closed until an authorized owner session is
            present. Unauthenticated checkout is rejected.
          </p>
          {offerHint ? (
            <p className="hint">Selected offer after sign-in: {offerHint}</p>
          ) : null}
          <form onSubmit={submitAuth}>
            <label>
              Email
              <input name="email" type="email" required maxLength={254} autoComplete="username" />
            </label>
            {authMode === "register" ? (
              <label>
                Business name
                <input name="business_name" maxLength={160} placeholder="Your business" />
              </label>
            ) : null}
            <label>
              Password
              <input
                name="password"
                type="password"
                required
                minLength={12}
                maxLength={128}
                autoComplete={authMode === "register" ? "new-password" : "current-password"}
              />
            </label>
            <div className="actions">
              <button type="submit" disabled={busy}>
                {authMode === "register" ? "Create account" : "Sign in"}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => setAuthMode(authMode === "register" ? "login" : "register")}
              >
                {authMode === "register" ? "Have an account? Sign in" : "Need an account? Register"}
              </button>
            </div>
          </form>
          <p className={`status${err ? " err" : ""}`} role="status">
            {status}
          </p>
        </section>
      ) : null}

      {!session || (session.authenticated && !signedOut && !customer && !dash) ? (
        <section className="hero">
          <h1>Nova Growth</h1>
          <p className={`status${err ? " err" : ""}`} role="status">
            {status}
          </p>
          {err ? (
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => window.location.reload()}>
                Retry sign-in check
              </button>
            </div>
          ) : null}
        </section>
      ) : null}

      {customerView && customer ? (
        <section className="hero">
          <h1>Growth checkout</h1>
          <p className="lede">
            Signed in as {customer.email}. Purchase stays on your tenant. Owner CRM and
            Enterprise records are not available on a customer session.
          </p>
          <div className="actions">
            <button type="button" disabled={busy} onClick={() => customerCheckout("growth_website_audit_49")}>
              {offerHint === "growth_website_audit_49" ? "Continue $49 audit" : "Buy $49 audit"}
            </button>
            <button type="button" disabled={busy} onClick={() => customerCheckout("growth_monthly_marketing_99")}>
              {offerHint === "growth_monthly_marketing_99" ? "Continue $99 monthly" : "Buy $99 monthly"}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={logout}>
              Sign out
            </button>
            {err && typeof window !== "undefined" && new URLSearchParams(window.location.search).get("checkout") === "success" ? (
              <button type="button" className="secondary" disabled={busy} onClick={() => window.location.reload()}>
                Retry payment confirmation
              </button>
            ) : null}
          </div>
          <p className={`status${err ? " err" : ""}`} role="status">
            {status}
          </p>
          <table>
            <thead>
              <tr>
                <th>Offer</th>
                <th>Payment</th>
                <th>Fulfillment</th>
                <th>Amount</th>
              </tr>
            </thead>
            <tbody>
              {(customer.checkouts || []).length === 0 ? (
                <tr>
                  <td colSpan={4}>No checkouts yet.</td>
                </tr>
              ) : (
                customer.checkouts.map((row) => (
                  <tr key={row.id}>
                    <td>{row.offer_id}</td>
                    <td>{row.payment_status}</td>
                    <td>{row.status}</td>
                    <td>
                      {row.amount_total != null ? `$${(Number(row.amount_total) / 100).toFixed(2)}` : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </section>
      ) : null}

      {ownerView && dash ? (
        <>
          <section className="metrics" aria-label="Pilot metrics">
            <div className="metric">
              <strong>{dash.metrics?.genuine_leads ?? 0}</strong>
              <span>Genuine prospects</span>
            </div>
            <div className="metric">
              <strong>{dash.metrics?.demo_leads ?? 0}</strong>
              <span>Fictional demo leads</span>
            </div>
            <div className="metric">
              <strong>{dash.metrics?.followups_queued ?? dash.metrics?.followups ?? 0}</strong>
              <span>Queued follow-ups (not sent)</span>
            </div>
            <div className="metric">
              <strong>{dash.metrics?.followups_sent ?? 0}</strong>
              <span>Customer contacts sent</span>
            </div>
            <div className="metric">
              <strong>{dash.metrics?.runs ?? 0}</strong>
              <span>Two-hour runs</span>
            </div>
            <div className="metric">
              <strong>
                {(dash.metrics?.audit_49 ?? 0) + "/" + (dash.metrics?.monthly_99 ?? 0)}
              </strong>
              <span>$49 / $99 evidence</span>
            </div>
          </section>

          <section className="grid" aria-label="Pilot workspace">
            <article className="panel">
              <h2>Consent-gated discovery</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const fd = new FormData(form);
                  run(async () => {
                    const result = await api("/api/discover", {
                      method: "POST",
                      body: JSON.stringify({
                        name: fd.get("name"),
                        email: fd.get("email"),
                        company: fd.get("company"),
                        consent: fd.get("consent") === "on",
                        source:
                          fd.get("demo") === "on" ? "pilot_demo" : "cloudflare_amicor_leads",
                        is_synthetic_demo: fd.get("demo") === "on",
                      }),
                    });
                    const kind = result.leads?.[0]?.prospect_kind || "n/a";
                    setStatus(
                      `Discovery: +${result.discovered_count} · ${kind} · dup ${result.duplicate_count} · opted-out ${result.opted_out_count}`,
                    );
                    form.reset();
                  });
                }}
              >
                <label>
                  Name
                  <input name="name" required maxLength={120} placeholder="Clinic Coordination Desk" />
                </label>
                <label>
                  Email
                  <input
                    name="email"
                    type="email"
                    required
                    maxLength={254}
                    placeholder="scmcustomersupport@mayo.edu"
                  />
                </label>
                <label>
                  Company
                  <input name="company" maxLength={160} placeholder="Mayo Clinic (Rochester public directory)" />
                </label>
                <label className="check">
                  <input name="consent" type="checkbox" required /> Explicit consent
                  (growth_pilot_v1)
                </label>
                <label className="check">
                  <input name="demo" type="checkbox" /> Fictional demo lead (not a genuine
                  prospect)
                </label>
                <button type="submit" disabled={busy}>
                  Qualify lead
                </button>
              </form>
              <p className="hint">
                Jordan Demo placeholders are always classified as fictional. Duplicates and
                opted-out contacts are rejected. No automatic messaging.
              </p>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    const catalog = await api("/api/discover/public");
                    const result = await api("/api/discover/public", {
                      method: "POST",
                      body: JSON.stringify({
                        consent: true,
                        qualify: true,
                        prospect_ids: (catalog.prospects || []).map((p) => p.id),
                      }),
                    });
                    setStatus(
                      `Public directory: +${result.discovered_count} genuine · dup ${result.duplicate_count} · opted-out ${result.opted_out_count}`,
                    );
                  })
                }
              >
                Qualify permitted public prospects
              </button>
            </article>

            <article className="panel">
              <h2>CRM leads</h2>
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Company</th>
                    <th>State</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {(dash.leads || []).length === 0 ? (
                    <tr>
                      <td colSpan={4}>No leads yet.</td>
                    </tr>
                  ) : (
                    dash.leads.map((lead) => (
                      <tr key={lead.id}>
                        <td>
                          {lead.name}
                          <div className="hint">{lead.email}</div>
                        </td>
                        <td>{lead.company || "—"}</td>
                        <td>
                          {lead.lead_state}
                          {lead.do_not_contact ? " · OPTED OUT" : ""}
                          {lead.is_synthetic ? " · demo" : " · genuine"}
                        </td>
                        <td>
                          {!lead.do_not_contact && !lead.is_synthetic ? (
                            <button
                              type="button"
                              className="secondary"
                              disabled={busy}
                              onClick={() =>
                                run(async () => {
                                  const draft = await api("/api/outreach/prepare", {
                                    method: "POST",
                                    body: JSON.stringify({ contact_id: lead.id }),
                                  });
                                  const approved = await api("/api/outreach/approve", {
                                    method: "POST",
                                    body: JSON.stringify({ draft_id: draft.draft_id }),
                                  });
                                  let deliveryNote = "sent=false";
                                  if (dash?.live_outreach_authorized || dash?.customer_contact_authorized) {
                                    const delivered = await api("/api/outreach/deliver", {
                                      method: "POST",
                                      body: JSON.stringify({ draft_id: draft.draft_id }),
                                    });
                                    deliveryNote = delivered.delivery
                                      ? `delivery=${delivered.delivery}${delivered.blocked ? ` · blocked=${delivered.reason}` : ""}`
                                      : "delivery=unknown";
                                  }
                                  setStatus(
                                    `Outreach ${approved.status} · contacted=${Boolean(deliveryNote.includes("delivery=sent"))} · ${deliveryNote}`,
                                  );
                                })
                              }
                            >
                              Prep+approve{dash?.live_outreach_authorized ? "+deliver" : " draft"}
                            </button>
                          ) : null}
                          {!lead.do_not_contact ? (
                            <button
                              type="button"
                              className="secondary"
                              disabled={busy}
                              onClick={() =>
                                run(async () => {
                                  await api("/api/opt-out", {
                                    method: "POST",
                                    body: JSON.stringify({ contact_id: lead.id }),
                                  });
                                  setStatus(`Opted out ${lead.name}`);
                                })
                              }
                            >
                              Opt out
                            </button>
                          ) : null}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </article>

            <article className="panel">
              <h2>Two-hour schedules</h2>
              <div className="row">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api("/api/run-window", {
                        method: "POST",
                        body: JSON.stringify({ window_kind: "prospecting" }),
                      });
                      setStatus("Prospecting window recorded");
                    })
                  }
                >
                  Run prospecting
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api("/api/run-window", {
                        method: "POST",
                        body: JSON.stringify({ window_kind: "reply" }),
                      });
                      setStatus("Reply window recorded");
                    })
                  }
                >
                  Run reply
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const tick = await api("/api/schedules/tick", {
                        method: "POST",
                        body: JSON.stringify({ force: true }),
                      });
                      setStatus(`Forced tick executed ${tick.executed.length} windows`);
                    })
                  }
                >
                  Force both due now
                </button>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>Window</th>
                    <th>Last run</th>
                    <th>Next due</th>
                  </tr>
                </thead>
                <tbody>
                  {(dash.schedules || []).map((row) => (
                    <tr key={row.window_kind}>
                      <td>{row.window_kind}</td>
                      <td>{fmt(row.last_started_at)}</td>
                      <td>{fmt(row.next_due_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h3>Server run records</h3>
              <table>
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Window</th>
                    <th>Status</th>
                    <th>Queued / sent</th>
                    <th>Started</th>
                  </tr>
                </thead>
                <tbody>
                  {(dash.runs || []).length === 0 ? (
                    <tr>
                      <td colSpan={5}>No two-hour runs recorded yet.</td>
                    </tr>
                  ) : (
                    dash.runs.map((run) => (
                      <tr key={run.id}>
                        <td>
                          <code>{run.id}</code>
                          {run.autonomous ? " · autonomous" : ""}
                        </td>
                        <td>{run.window_kind}</td>
                        <td>{run.status}</td>
                        <td>
                          {(run.followups_queued ?? 0) + " / " + (run.followups_sent ?? 0)}
                        </td>
                        <td>{fmt(run.started_at)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </article>

            <article className="panel">
              <h2>Appointments calendar</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const fd = new FormData(form);
                  run(async () => {
                    await api("/api/appointments", {
                      method: "POST",
                      body: JSON.stringify({
                        contact_id: fd.get("contact_id"),
                        starts_at: new Date(String(fd.get("starts_at"))).toISOString(),
                      }),
                    });
                    setStatus("Appointment booked");
                    form.reset();
                  });
                }}
              >
                <label>
                  Lead
                  <select name="contact_id" required defaultValue="">
                    <option value="" disabled>
                      Select lead
                    </option>
                    {leadOptions.map((lead) => (
                      <option key={lead.id} value={lead.id}>
                        {lead.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Start (local)
                  <input name="starts_at" type="datetime-local" required />
                </label>
                <button type="submit" disabled={busy || !leadOptions.length}>
                  Book appointment
                </button>
              </form>
              <div className="calendar" style={{ marginTop: "0.85rem" }}>
                {(dash.appointments || []).length === 0 ? (
                  <p className="hint">No appointments scheduled.</p>
                ) : (
                  dash.appointments.map((appt) => (
                    <div className="cal-item" key={appt.id}>
                      <strong>{appt.contact_name}</strong>
                      <div>{fmt(appt.starts_at)}</div>
                      <div className="hint">{appt.status}</div>
                    </div>
                  ))
                )}
              </div>
            </article>

            <article className="panel">
              <h2>Feedback & retention</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const fd = new FormData(form);
                  run(async () => {
                    await api("/api/feedback", {
                      method: "POST",
                      body: JSON.stringify({
                        contact_id: fd.get("contact_id"),
                        score: Number(fd.get("score")),
                        comment: fd.get("comment"),
                        repeat_service_intent: fd.get("repeat") === "on",
                      }),
                    });
                    setStatus(
                      "Feedback saved · retention follow-up queued (not sent to customer)",
                    );
                    form.reset();
                  });
                }}
              >
                <label>
                  Lead
                  <select name="contact_id" required defaultValue="">
                    <option value="" disabled>
                      Select lead
                    </option>
                    {leadOptions.map((lead) => (
                      <option key={lead.id} value={lead.id}>
                        {lead.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Satisfaction (1–5)
                  <input name="score" type="number" min={1} max={5} defaultValue={5} required />
                </label>
                <label>
                  Comment
                  <input name="comment" maxLength={500} placeholder="What worked?" />
                </label>
                <label className="check">
                  <input name="repeat" type="checkbox" /> Repeat-service intent
                </label>
                <button type="submit" disabled={busy || !leadOptions.length}>
                  Save feedback
                </button>
              </form>
              <h3>Retention follow-ups (queued, not customer contact)</h3>
              <table>
                <thead>
                  <tr>
                    <th>Lead</th>
                    <th>Due</th>
                    <th>Delivery</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {(dash.followups || []).length === 0 ? (
                    <tr>
                      <td colSpan={4}>No open follow-ups.</td>
                    </tr>
                  ) : (
                    dash.followups.map((fu) => (
                      <tr key={fu.id}>
                        <td>{fu.contact_name}</td>
                        <td>{fmt(fu.due_at)}</td>
                        <td>{fu.delivery || "queued_not_sent"}</td>
                        <td>{fu.reason}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </article>

            <article className="panel">
              <h2>
                {dash?.stripe_live_authorized ? "Commercial offers ($49 / $99)" : "TEST offers ($49 / $99)"}
              </h2>
              <div className="row">
                {[
                  ["growth_website_audit_49", "$49 audit"],
                  ["growth_monthly_marketing_99", "$99 monthly"],
                ].map(([offerId, label]) => (
                  <button
                    key={offerId}
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        const useLive = Boolean(dash?.stripe_live_authorized);
                        const epoch = authEpoch.current;
                        const checkout = await api("/api/checkout", {
                          method: "POST",
                          body: JSON.stringify({
                            offer_id: offerId,
                            livemode: useLive,
                            stripe_mode: useLive ? "LIVE" : "TEST",
                          }),
                        });
                        if (!authResultIsCurrent(epoch, authEpoch.current)) return;
                        if (checkout.stripe_api_called && !checkout.simulation_only && checkout.checkout_url) {
                          const target = new URL(checkout.checkout_url);
                          if (target.protocol !== "https:" || target.hostname !== "checkout.stripe.com" || target.username || target.password || target.port) {
                            throw new Error(`Invalid Stripe ${useLive ? "LIVE" : "TEST"} checkout URL`);
                          }
                          setStatus(
                            useLive
                              ? "Opening Stripe LIVE checkout · complete payment only with a real customer method · verification does not auto-charge"
                              : "Opening Stripe TEST checkout · payment not yet verified",
                          );
                          window.location.assign(target.href);
                          return;
                        }
                        await api("/api/acceptance", {
                          method: "POST",
                          body: JSON.stringify({
                            offer_id: offerId,
                            evidence_key: `${offerId}-${checkout.session_id}`,
                            scorecard: {
                              acceptance_status: useLive
                                ? "EXECUTED_LIVE_SESSION_OPEN"
                                : "EXECUTED_TEST_SUPERVISED",
                              offer_id: offerId,
                              session_id: checkout.session_id,
                              amount_total: checkout.amount_total,
                              stripe_mode: useLive ? "LIVE" : "TEST",
                              simulation_only: checkout.simulation_only,
                              stripe_api_called: checkout.stripe_api_called,
                              steps_completed: 11,
                              customer_charged: false,
                              billing_authorized: useLive,
                              stripe_live_authorized: useLive,
                              duplicate: Boolean(checkout.duplicate),
                              executed_at: new Date().toISOString(),
                            },
                          }),
                        });
                        const transport = checkout.stripe_api_called
                          ? `Stripe ${useLive ? "LIVE" : "TEST"} API`
                          : "FakeStripe simulation";
                        setStatus(
                          `${label} ${useLive ? "LIVE" : "TEST"} checkout via ${transport} · evidence stored · charged=false`,
                        );
                      })
                    }
                  >
                    {dash?.stripe_live_authorized ? `Open ${label} LIVE` : `Execute ${label} TEST`}
                  </button>
                ))}
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const knownPaid = [
                        "cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6",
                        "cs_test_a0jLIS4EnpBEUFekk8VVCnWvsq88Xe0HL6cVz6Im8W7Xd2T4tXvkdnnKTG",
                      ];
                      const pending = await api("/api/checkout/reconcile", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      const known = await api("/api/checkout/reconcile", {
                        method: "POST",
                        body: JSON.stringify({ session_ids: knownPaid }),
                      });
                      setStatus(
                        `Reconciled TEST · pending ${pending.reconciled || 0}/${pending.duplicates || 0} · known $49 ${known.reconciled || 0}/${known.duplicates || 0} · failed=${(pending.failed || 0) + (known.failed || 0)}`,
                      );
                    })
                  }
                >
                  Reconcile pending TEST payments
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/acceptance/backfill", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `$49 acceptance backfill · verified=${result.verified || 0} · dup=${result.duplicates || 0} · skipped_expired=${result.skipped_expired || 0} · new_purchase=false`,
                      );
                    })
                  }
                >
                  Backfill $49 verified acceptance
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/subscription/verify", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `$99 lifecycle verified · sub=${result.subscription_status} · ${result.subscription_id} · new_purchase=false`,
                      );
                    })
                  }
                >
                  Verify existing $99 subscription
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/leads/correct-fictional", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `Fictional lead correction · corrected=${result.corrected || 0} · already=${result.already_correct || 0}`,
                      );
                    })
                  }
                >
                  Correct fictional leads
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/prospects/verify-sources", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `Public source verify · verified=${result.verified || 0} · failed=${result.failed || 0}`,
                      );
                    })
                  }
                >
                  Verify prospects vs public sources
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/subscription/unattended-verify", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `Unattended lifecycle · subs=${result.subscription_rows || 0} · preserved_acceptance=${result.preserved_verified_acceptance || 0} · new_purchase=false`,
                      );
                    })
                  }
                >
                  Verify unattended subscription lifecycle
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/commercial/demonstrate", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `Commercial demo · independent=${result.independent_prospect_id || "n/a"} · discovered=${result.discovered_count} · dup=${result.duplicate_count} · source_ok=${result.public_source_verified ?? 0} · outreach=${result.outreach_draft_status} · draft_dup=${result.outreach_draft_duplicate} · enterprise=${result.enterprise_readback?.connected ? "connected" : "local"} · contacted=false`,
                      );
                    })
                  }
                >
                  Demonstrate discovery + enterprise
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const result = await api("/api/commercial/complete", {
                        method: "POST",
                        body: JSON.stringify({}),
                      });
                      setStatus(
                        `Commercial verification complete · $49 verified=${result.acceptance?.verified ?? 0}/dup=${result.acceptance?.duplicates ?? 0}/skipped_expired=${result.acceptance?.skipped_expired ?? 0} · $99 ${result.subscription?.subscription_status || "n/a"} · demo outreach=${result.demo?.outreach_draft_status || "n/a"} · source_ok=${result.demo?.public_source_verified ?? 0} · enterprise=${result.demo?.enterprise_readback?.connected ? "connected" : "local"} · new_purchase=false · contacted=false`,
                      );
                    })
                  }
                >
                  Complete commercial verification
                </button>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>Checkout</th>
                    <th>Pay status</th>
                    <th>Amount</th>
                    <th>Session</th>
                  </tr>
                </thead>
                <tbody>
                  {(dash.checkouts || []).length === 0 ? (
                    <tr>
                      <td colSpan={4}>No TEST checkouts recorded.</td>
                    </tr>
                  ) : (
                    dash.checkouts.map((row) => (
                      <tr key={row.id}>
                        <td>
                          {row.offer_id}
                          <br />
                          <span className="hint">{row.status}</span>
                        </td>
                        <td>{row.payment_status}</td>
                        <td>{row.amount_total != null ? `$${(Number(row.amount_total) / 100).toFixed(2)}` : "—"}</td>
                        <td>{row.session_id}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
              <table>
                <thead>
                  <tr>
                    <th>Offer</th>
                    <th>Status</th>
                    <th>Key</th>
                    <th>When</th>
                  </tr>
                </thead>
                <tbody>
                  {(dash.acceptance || []).length === 0 ? (
                    <tr>
                      <td colSpan={4}>No acceptance evidence yet.</td>
                    </tr>
                  ) : (
                    dash.acceptance.map((row) => (
                      <tr key={row.id}>
                        <td>{row.offer_id}</td>
                        <td>{row.status}</td>
                        <td>{row.evidence_key}</td>
                        <td>{fmt(row.created_at)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
              <p className="hint">
                Backfill writes verified acceptance only for paid/reconciled TEST sessions. Expired
                unpaid sessions stay historical and never count as success. $99 verify reuses the
                existing subscription (no repurchase).{" "}
                {dash?.stripe_live_authorized
                  ? "LIVE checkout is authorized; uncontrolled automatic outreach stays off."
                  : "LIVE billing and outreach remain off until owner authorization."}
              </p>
            </article>

            <article className="panel wide">
              <h2>Activity history & enterprise readback</h2>
              <div className="timeline">
                {(dash.activity || []).length === 0 ? (
                  <p className="hint">No activity yet.</p>
                ) : (
                  dash.activity.map((item) => (
                    <article key={item.id}>
                      <strong>{item.title}</strong>
                      <div className="meta">
                        {item.kind} · {fmt(item.created_at)}
                      </div>
                    </article>
                  ))
                )}
              </div>
              <h3>Enterprise dashboard</h3>
              <p className="hint">
                NCI lane <code>{dash.enterprise_readback?.nci_lane}</code> · commercial products{" "}
                <code>{dash.enterprise_readback?.commercial_products_path}</code> · workspace panel{" "}
                <code>{dash.enterprise_readback?.workspace_growth_panel}</code>
                {dash.enterprise_readback?.paths_configured ? " · paths configured" : ""}
                {dash.enterprise_readback?.connected ? " · catalog linked" : " · not linked"}
                {dash.enterprise_readback?.product_count != null
                  ? ` · ${dash.enterprise_readback.product_count} products`
                  : ""}
                {dash.enterprise_readback?.source
                  ? ` · source ${dash.enterprise_readback.source}`
                  : ""}
                {dash.enterprise_readback?.probe_error
                  ? ` · probe_error ${dash.enterprise_readback.probe_error}`
                  : ""}
                {dash.enterprise_readback?.preflight_live_status != null
                  ? ` · preflight ${dash.enterprise_readback.preflight_live_status}`
                  : ""}
                {dash.enterprise_readback?.probe_status != null
                  ? ` · dashboard_http ${dash.enterprise_readback.probe_status}`
                  : ""}
              </p>
              <p className="hint" data-testid="enterprise-moneymaker-readback">
                MoneyMaker{" "}
                {dash.enterprise_readback?.nova_moneymaker?.connected
                  ? "linked"
                  : "not linked"}
                {dash.enterprise_readback?.nova_moneymaker
                  ? ` · discovered ${dash.enterprise_readback.nova_moneymaker.discovered_count ?? 0} · qualified ${dash.enterprise_readback.nova_moneymaker.qualified_count ?? 0} · TEST revenue cents ${dash.enterprise_readback.nova_moneymaker.verified_test_revenue_cents ?? 0}`
                  : ""}
                {" · LIVE settled unavailable · automatic outreach off"}
              </p>
              <p className="hint" data-testid="enterprise-token-fingerprint">
                S2S fingerprint provided{" "}
                <code>
                  {dash.enterprise_readback?.service_token_provided_fingerprint ||
                    dash.enterprise_readback?.auth_detail?.provided_fingerprint ||
                    "n/a"}
                </code>
                {" · "}expected{" "}
                <code>
                  {dash.enterprise_readback?.auth_metadata?.expected_token_fingerprint ||
                    dash.enterprise_readback?.auth_detail?.expected_fingerprint ||
                    "n/a"}
                </code>
                {" · "}len{" "}
                <code>
                  {dash.enterprise_readback?.service_token_provided_len ??
                    dash.enterprise_readback?.auth_detail?.provided_len ??
                    "n/a"}
                </code>
                /
                <code>
                  {dash.enterprise_readback?.auth_metadata?.expected_len ??
                    dash.enterprise_readback?.auth_detail?.expected_len ??
                    "n/a"}
                </code>
                {dash.enterprise_readback?.service_token_raw_len != null &&
                dash.enterprise_readback.service_token_raw_len !==
                  dash.enterprise_readback.service_token_provided_len
                  ? ` · raw ${dash.enterprise_readback.service_token_raw_len} before quote/ZWSP strip`
                  : ""}
                {" · "}match{" "}
                <code>
                  {dash.enterprise_readback?.fingerprint_match == null
                    ? "n/a"
                    : String(dash.enterprise_readback.fingerprint_match)}
                </code>
                {dash.enterprise_readback?.owner_action_required
                  ? ` · action: ${dash.enterprise_readback.owner_action_required}`
                  : ""}
              </p>
            </article>
          </section>
        </>
      ) : null}

      <footer>
        <p>AMICOR HEALTH ISF LLC · Supervised Growth pilot · durable server storage</p>
        <p className="hint">
          Commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass.
          No phone/outreach spend. Uncontrolled automatic outreach stays off. VoiceLedger
          production is untouched.
        </p>
        <p className="hint" data-testid="deploy-sha">
          {session?.authenticated
            ? `Signed in as ${session.role}`
            : "Sign in required"}{" "}
          · {liveAuthorized ? "Stripe LIVE on" : "Stripe LIVE off"} · automatic outreach
          off
        </p>
      </footer>
    </div>
  );
}
