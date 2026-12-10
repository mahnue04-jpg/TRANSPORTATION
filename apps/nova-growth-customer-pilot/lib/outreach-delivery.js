/**
 * Controlled owner-approved outreach delivery.
 * Unrestricted automatic outreach remains disabled.
 */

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

export function outreachDeliveryConfigured() {
  return Boolean(sendgridKey() || deliveryWebhookUrl());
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
  const url = deliveryWebhookUrl();
  const res = await fetch(url, {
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
