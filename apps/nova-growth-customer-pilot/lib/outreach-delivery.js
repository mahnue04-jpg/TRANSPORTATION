/**
 * Controlled owner-approved outreach delivery.
 * Unrestricted automatic outreach remains disabled.
 */
import dns from "node:dns/promises";
import net from "node:net";

function envFlag(name) {
  const v = String(process.env[name] || "")
    .trim()
    .toLowerCase();
  return ["1", "true", "yes", "authorized", "on"].includes(v);
}

export function outreachDeliveryAuthorized() {
  return envFlag("NOVA_GROWTH_OUTREACH_DELIVERY_AUTHORIZED");
}

export function automaticOutreachAuthorized() {
  return envFlag("NOVA_GROWTH_AUTOMATIC_OUTREACH_AUTHORIZED");
}

export function killSwitchEngaged() {
  return envFlag("NOVA_GROWTH_OUTREACH_KILL_SWITCH");
}

function sendgridKey() {
  return (
    process.env.NOVA_GROWTH_SENDGRID_API_KEY ||
    process.env.SENDGRID_API_KEY ||
    ""
  ).trim();
}

function deliveryWebhookUrl() {
  return (process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_URL || "").trim();
}

function fromAddress() {
  return (
    process.env.NOVA_GROWTH_OUTREACH_FROM_EMAIL ||
    process.env.SENDGRID_FROM_EMAIL ||
    "growth@getamicor.com"
  ).trim();
}

/** Explicit HTTPS hosts allowed for delivery webhooks (comma-separated env override). */
export function approvedDeliveryWebhookHosts() {
  const raw = (process.env.NOVA_GROWTH_OUTREACH_DELIVERY_WEBHOOK_HOSTS || "").trim();
  if (raw) {
    return raw
      .split(",")
      .map((h) => h.trim().toLowerCase())
      .filter(Boolean);
  }
  // No public request-bin hosts (e.g. webhook.site). Opt-in only via env allowlist.
  return Object.freeze([
    "api.sendgrid.com",
    "hooks.zapier.com",
    "hook.us1.make.com",
    "hook.eu1.make.com",
  ]);
}

function isPrivateOrLocalIp(ip) {
  const version = net.isIP(ip);
  if (!version) return true;
  if (version === 4) {
    const parts = ip.split(".").map((n) => Number(n));
    if (parts.length !== 4 || parts.some((n) => !Number.isFinite(n))) return true;
    const [a, b] = parts;
    if (a === 10) return true;
    if (a === 127) return true;
    if (a === 0) return true;
    if (a === 169 && b === 254) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
    if (a === 100 && b >= 64 && b <= 127) return true; // CGNAT
    if (a >= 224) return true; // multicast / reserved
    return false;
  }
  const normalized = ip.toLowerCase();
  if (normalized === "::1") return true;
  if (normalized.startsWith("fc") || normalized.startsWith("fd")) return true; // ULA
  if (normalized.startsWith("fe80:")) return true; // link-local
  if (normalized.startsWith("::ffff:")) {
    return isPrivateOrLocalIp(normalized.slice("::ffff:".length));
  }
  return false;
}

/**
 * Validate delivery webhook URL: https only, approved host, no credentials/userinfo,
 * no redirects to unapproved destinations (caller must disable redirects).
 */
export function assertApprovedDeliveryWebhookUrl(rawUrl) {
  const raw = String(rawUrl || "").trim();
  if (!raw) {
    throw Object.assign(new Error("delivery_webhook_url_missing"), { status: 503, expose: true });
  }
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    throw Object.assign(new Error("delivery_webhook_url_invalid"), { status: 400, expose: true });
  }
  if (parsed.protocol !== "https:") {
    throw Object.assign(new Error("delivery_webhook_https_required"), { status: 400, expose: true });
  }
  if (parsed.username || parsed.password) {
    throw Object.assign(new Error("delivery_webhook_credentials_forbidden"), { status: 400, expose: true });
  }
  if (parsed.port && parsed.port !== "443") {
    throw Object.assign(new Error("delivery_webhook_port_forbidden"), { status: 400, expose: true });
  }
  const host = (parsed.hostname || "").toLowerCase();
  if (!host || host === "localhost" || host.endsWith(".localhost") || host === "metadata" || host.endsWith(".internal")) {
    throw Object.assign(new Error("delivery_webhook_host_forbidden"), { status: 400, expose: true });
  }
  if (net.isIP(host) && isPrivateOrLocalIp(host)) {
    throw Object.assign(new Error("delivery_webhook_host_forbidden"), { status: 400, expose: true });
  }
  const allowed = approvedDeliveryWebhookHosts();
  const hostOk = allowed.some((entry) => host === entry || host.endsWith(`.${entry}`));
  if (!hostOk) {
    throw Object.assign(new Error("delivery_webhook_host_not_allowlisted"), { status: 400, expose: true });
  }
  return parsed.toString();
}

async function assertWebhookResolvesPublic(hostname) {
  if (net.isIP(hostname)) {
    if (isPrivateOrLocalIp(hostname)) {
      throw Object.assign(new Error("delivery_webhook_resolves_private"), { status: 400, expose: true });
    }
    return;
  }
  let records;
  try {
    records = await dns.lookup(hostname, { all: true, verbatim: true });
  } catch {
    throw Object.assign(new Error("delivery_webhook_dns_failed"), { status: 502, expose: true });
  }
  if (!records?.length) {
    throw Object.assign(new Error("delivery_webhook_dns_failed"), { status: 502, expose: true });
  }
  for (const row of records) {
    if (isPrivateOrLocalIp(row.address)) {
      throw Object.assign(new Error("delivery_webhook_resolves_private"), { status: 400, expose: true });
    }
  }
}

export function outreachDeliveryConfigured() {
  if (sendgridKey()) return true;
  const raw = deliveryWebhookUrl();
  if (!raw) return false;
  try {
    assertApprovedDeliveryWebhookUrl(raw);
    return true;
  } catch {
    return false;
  }
}

async function deliverViaSendgrid({ to, subject, body, draftId, orgId }) {
  const key = sendgridKey();
  const payload = {
    personalizations: [{ to: [{ email: to }] }],
    from: { email: fromAddress(), name: "AMICOR Nova Growth" },
    subject,
    content: [{ type: "text/plain", value: body }],
    custom_args: {
      nova_growth_draft_id: draftId,
      nova_growth_org_id: orgId,
      nova_growth_lane: "controlled_owner_approved",
    },
  };
  const res = await fetch("https://api.sendgrid.com/v3/mail/send", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${key}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
    redirect: "error",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw Object.assign(new Error(`sendgrid_delivery_failed:${res.status}`), {
      status: 502,
      expose: true,
      detail: text.slice(0, 240),
    });
  }
  return {
    provider: "sendgrid",
    reference: res.headers.get("x-message-id") || `sg_${Date.now()}`,
    status: "sent",
  };
}

async function deliverViaWebhook({ to, subject, body, draftId, orgId }) {
  const safeUrl = assertApprovedDeliveryWebhookUrl(deliveryWebhookUrl());
  const parsed = new URL(safeUrl);
  await assertWebhookResolvesPublic(parsed.hostname);

  const res = await fetch(safeUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({
      kind: "nova_growth_owner_approved_outreach",
      draft_id: draftId,
      org_id: orgId,
      to,
      subject,
      body,
      automatic: false,
      sent_at: new Date().toISOString(),
    }),
    redirect: "error",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw Object.assign(new Error(`webhook_delivery_failed:${res.status}`), {
      status: 502,
      expose: true,
      detail: text.slice(0, 240),
    });
  }
  let reference = `wh_${Date.now()}`;
  try {
    const json = await res.json();
    if (json?.reference || json?.id || json?.message_id) {
      reference = String(json.reference || json.id || json.message_id);
    }
  } catch {
    /* optional JSON body */
  }
  return { provider: "delivery_webhook", reference, status: "sent" };
}

/**
 * Deliver one owner-approved message. Never used by automatic schedulers.
 */
export async function deliverOwnerApprovedMessage({
  to,
  subject,
  body,
  draftId,
  orgId,
}) {
  if (killSwitchEngaged()) {
    return {
      ok: false,
      blocked: true,
      reason: "kill_switch",
      delivery: "blocked_kill_switch",
      customer_contacted: false,
    };
  }
  if (!outreachDeliveryAuthorized()) {
    return {
      ok: false,
      blocked: true,
      reason: "delivery_not_authorized",
      delivery: "owner_approved_not_sent",
      customer_contacted: false,
    };
  }
  if (!outreachDeliveryConfigured()) {
    return {
      ok: false,
      blocked: true,
      reason: "delivery_provider_missing",
      delivery: "provider_not_configured",
      customer_contacted: false,
    };
  }
  if (automaticOutreachAuthorized()) {
    // Explicitly refuse if someone enabled unrestricted auto — Growth keeps auto off.
    return {
      ok: false,
      blocked: true,
      reason: "automatic_outreach_must_remain_disabled",
      delivery: "blocked_auto_flag",
      customer_contacted: false,
    };
  }

  let result;
  if (sendgridKey()) {
    result = await deliverViaSendgrid({ to, subject, body, draftId, orgId });
  } else {
    result = await deliverViaWebhook({ to, subject, body, draftId, orgId });
  }
  return {
    ok: true,
    blocked: false,
    delivery: "sent",
    customer_contacted: true,
    provider: result.provider,
    reference: result.reference,
    automatic_outreach_authorized: false,
  };
}
