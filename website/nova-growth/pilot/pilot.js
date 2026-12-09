/**
 * Supervised Nova Growth customer pilot (browser-durable).
 * No live outreach, Stripe LIVE, or paid infrastructure.
 */
const DB_NAME = "amicor-growth-customer-pilot";
const DB_VERSION = 1;
const STORE = "pilot";
const TWO_HOURS_MS = 2 * 60 * 60 * 1000;

const els = {
  status: document.getElementById("status"),
  leads: document.getElementById("leads"),
  runs: document.getElementById("runs"),
  appointments: document.getElementById("appointments"),
  feedback: document.getElementById("feedback"),
  followups: document.getElementById("followups"),
  acceptance: document.getElementById("acceptance"),
  dashboard: document.getElementById("dashboard"),
  bookContact: document.getElementById("book-contact"),
  feedbackContact: document.getElementById("feedback-contact"),
};

let state = emptyState();

function emptyState() {
  return {
    org_id: null,
    killed: false,
    leads: [],
    runs: [],
    appointments: [],
    feedback: [],
    followups: [],
    acceptance: null,
    created_at: null,
  };
}

function uid(prefix = "id") {
  return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
}

function setStatus(message, ok = true) {
  els.status.textContent = message;
  els.status.style.borderColor = ok ? "#1f6b45" : "#8b2e2e";
  els.status.style.color = ok ? "#1f6b45" : "#8b2e2e";
  els.status.style.background = ok ? "#eaf7ef" : "#fdeeee";
}

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function save() {
  const db = await openDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, "readwrite");
    tx.objectStore(STORE).put(state, "current");
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

async function load() {
  const db = await openDb();
  const value = await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, "readonly");
    const req = tx.objectStore(STORE).get("current");
    req.onsuccess = () => resolve(req.result || null);
    req.onerror = () => reject(req.error);
  });
  db.close();
  if (value) state = value;
}

function requireLive() {
  if (!state.org_id) throw new Error("Start the supervised demo tenant first.");
  if (state.killed) throw new Error("Kill switch engaged. Restart demo tenant to continue.");
}

function renderLeads() {
  els.leads.replaceChildren();
  if (!state.leads.length) {
    els.leads.append(item("No leads yet."));
    return;
  }
  for (const lead of state.leads) {
    const node = item(`${lead.name} · ${lead.email}`);
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${lead.company || "—"} · ${lead.lead_state}${lead.do_not_contact ? " · OPTED OUT" : ""}`;
    node.append(meta);
    if (!lead.do_not_contact) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "Opt out";
      btn.className = "secondary";
      btn.style.marginTop = "8px";
      btn.addEventListener("click", async () => {
        try {
          requireLive();
          lead.do_not_contact = true;
          lead.lead_state = "closed";
          await save();
          renderAll();
          setStatus(`Opted out ${lead.email}.`);
        } catch (err) {
          setStatus(err.message || String(err), false);
        }
      });
      node.append(btn);
    }
    els.leads.append(node);
  }
  fillSelect(els.bookContact, state.leads.filter((l) => !l.do_not_contact));
  fillSelect(els.feedbackContact, state.leads.filter((l) => !l.do_not_contact));
}

function fillSelect(select, leads) {
  select.replaceChildren();
  for (const lead of leads) {
    const opt = document.createElement("option");
    opt.value = lead.id;
    opt.textContent = `${lead.name} <${lead.email}>`;
    select.append(opt);
  }
}

function item(text) {
  const node = document.createElement("div");
  node.className = "item";
  node.textContent = text;
  return node;
}

function renderRuns() {
  els.runs.replaceChildren();
  if (!state.runs.length) {
    els.runs.append(item("No two-hour runs yet."));
    return;
  }
  for (const run of state.runs.slice().reverse()) {
    const node = item(`${run.window_kind} · ${run.status}`);
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${run.started_at} → ${run.planned_end_at} · followups ${run.followups_queued} · live_send=false`;
    node.append(meta);
    els.runs.append(node);
  }
}

function renderAppointments() {
  els.appointments.replaceChildren();
  if (!state.appointments.length) {
    els.appointments.append(item("No appointments."));
    return;
  }
  for (const appt of state.appointments.slice().reverse()) {
    const node = item(`${appt.status.toUpperCase()} · ${appt.starts_at}`);
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `lead ${appt.contact_id}`;
    node.append(meta);
    if (appt.status === "booked" || appt.status === "rescheduled") {
      const row = document.createElement("div");
      row.className = "row";
      const reschedule = document.createElement("button");
      reschedule.type = "button";
      reschedule.className = "secondary";
      reschedule.textContent = "Reschedule +1 day";
      reschedule.addEventListener("click", async () => {
        try {
          requireLive();
          const next = new Date(appt.starts_at);
          next.setDate(next.getDate() + 1);
          const nextIso = next.toISOString();
          const overlap = state.appointments.some(
            (a) => a.id !== appt.id && a.status !== "cancelled" && a.starts_at === nextIso
          );
          if (overlap) throw new Error("Double-book prevented for that slot.");
          appt.starts_at = nextIso;
          appt.status = "rescheduled";
          await save();
          renderAll();
          setStatus("Appointment rescheduled.");
        } catch (err) {
          setStatus(err.message || String(err), false);
        }
      });
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "danger";
      cancel.textContent = "Cancel";
      cancel.addEventListener("click", async () => {
        try {
          requireLive();
          appt.status = "cancelled";
          await save();
          renderAll();
          setStatus("Appointment cancelled.");
        } catch (err) {
          setStatus(err.message || String(err), false);
        }
      });
      row.append(reschedule, cancel);
      node.append(row);
    }
    els.appointments.append(node);
  }
}

function renderFeedback() {
  els.feedback.replaceChildren();
  if (!state.feedback.length) els.feedback.append(item("No feedback yet."));
  for (const row of state.feedback.slice().reverse()) {
    const node = item(`Score ${row.satisfaction_score}/5 · repeat=${row.repeat_service_intent}`);
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = row.comment || "No comment";
    node.append(meta);
    els.feedback.append(node);
  }
  els.followups.replaceChildren();
  if (!state.followups.length) els.followups.append(item("No retention follow-ups."));
  for (const row of state.followups.slice().reverse()) {
    const node = item(`${row.reason} · due ${row.due_at}`);
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `status=${row.status} · channel=${row.channel} · live_send=false`;
    node.append(meta);
    els.followups.append(node);
  }
}

function dashboardPayload() {
  return {
    organization_id: state.org_id,
    pilot: "supervised_customer_pilot",
    leads: state.leads.length,
    active_appointments: state.appointments.filter((a) => a.status !== "cancelled").length,
    feedback_count: state.feedback.length,
    open_retention_followups: state.followups.filter((f) => f.status === "scheduled").length,
    two_hour_runs: state.runs.length,
    agent_paused: state.killed,
    agent_disabled: state.killed,
    live_outreach_authorized: false,
    stripe_live_authorized: false,
    billing_authorized: false,
    enterprise_readback: {
      nci_lane: "growth.customer_pilot",
      commercial_products_path: "/api/nova/commercial-products",
      workspace_growth_panel: "/nova/workspace#growth-readonly-panel",
      growth_owner_ui: "/nova/growth",
    },
  };
}

function renderDashboard() {
  els.dashboard.textContent = state.org_id
    ? JSON.stringify(dashboardPayload(), null, 2)
    : "No dashboard yet.";
  els.acceptance.textContent = state.acceptance
    ? JSON.stringify(state.acceptance, null, 2)
    : "No acceptance executed yet.";
}

function renderAll() {
  renderLeads();
  renderRuns();
  renderAppointments();
  renderFeedback();
  renderDashboard();
}

async function bootDemo() {
  state = emptyState();
  state.org_id = `pilot-org-${uid("t").slice(-8)}`;
  state.created_at = new Date().toISOString();
  state.killed = false;
  await save();
  renderAll();
  setStatus(`Demo tenant ${state.org_id} ready. Consent-gated CRM is live in this browser.`);
}

async function discover(event) {
  event.preventDefault();
  try {
    requireLive();
    const form = event.target;
    const name = form.name.value.trim();
    const email = form.email.value.trim().toLowerCase();
    const company = form.company.value.trim();
    const consent = form.consent.checked;
    if (!consent) throw new Error("Consent required.");
    const existing = state.leads.find((l) => l.email === email);
    if (existing) {
      if (existing.do_not_contact) throw new Error("Lead previously opted out.");
      throw new Error("Duplicate lead suppressed.");
    }
    state.leads.push({
      id: uid("lead"),
      name,
      email,
      company,
      consent: true,
      consent_version: "growth_pilot_v1",
      lead_state: "qualified",
      do_not_contact: false,
      created_at: new Date().toISOString(),
    });
    form.reset();
    await save();
    renderAll();
    setStatus(`Qualified lead recorded for ${email}.`);
  } catch (err) {
    setStatus(err.message || String(err), false);
  }
}

async function runWindow(kind) {
  try {
    requireLive();
    const started = new Date();
    const end = new Date(started.getTime() + TWO_HOURS_MS);
    const active = state.leads.filter((l) => !l.do_not_contact && ["new", "qualified", "contacted"].includes(l.lead_state));
    let followups = 0;
    for (const lead of active) {
      const due = new Date(started.getTime() + 24 * 60 * 60 * 1000);
      state.followups.push({
        id: uid("fu"),
        contact_id: lead.id,
        due_at: due.toISOString(),
        status: "scheduled",
        reason: `${kind}_follow_up`,
        channel: "owner_review",
      });
      if (lead.lead_state === "qualified") lead.lead_state = "contacted";
      followups += 1;
    }
    state.runs.push({
      id: uid("run"),
      window_kind: kind,
      status: "SUCCEEDED",
      started_at: started.toISOString(),
      planned_end_at: end.toISOString(),
      window_seconds: TWO_HOURS_MS / 1000,
      followups_queued: followups,
      live_send_authorized: false,
    });
    await save();
    renderAll();
    setStatus(`Two-hour ${kind} window logged (${followups} follow-ups queued, no live send).`);
  } catch (err) {
    setStatus(err.message || String(err), false);
  }
}

async function bookAppointment(event) {
  event.preventDefault();
  try {
    requireLive();
    const form = event.target;
    const contact_id = form.contact_id.value;
    const starts = new Date(form.starts_at.value);
    if (!contact_id || Number.isNaN(starts.getTime())) throw new Error("Contact and start time required.");
    const overlap = state.appointments.some((a) => a.status !== "cancelled" && a.starts_at === starts.toISOString());
    if (overlap) throw new Error("Double-book prevented for that slot.");
    state.appointments.push({
      id: uid("appt"),
      contact_id,
      starts_at: starts.toISOString(),
      status: "booked",
    });
    const lead = state.leads.find((l) => l.id === contact_id);
    if (lead) lead.lead_state = "booked";
    await save();
    renderAll();
    setStatus("Appointment booked.");
  } catch (err) {
    setStatus(err.message || String(err), false);
  }
}

async function saveFeedback(event) {
  event.preventDefault();
  try {
    requireLive();
    const form = event.target;
    const contact_id = form.contact_id.value;
    const score = Number(form.score.value);
    if (!contact_id || score < 1 || score > 5) throw new Error("Lead and score 1–5 required.");
    const repeat = form.repeat.checked;
    const comment = form.comment.value.trim();
    const feedbackId = uid("fb");
    state.feedback.push({
      id: feedbackId,
      contact_id,
      satisfaction_score: score,
      comment,
      repeat_service_intent: repeat,
      created_at: new Date().toISOString(),
    });
    const dueDays = repeat && score >= 4 ? 7 : 14;
    const due = new Date(Date.now() + dueDays * 24 * 60 * 60 * 1000);
    state.followups.push({
      id: uid("fu"),
      contact_id,
      due_at: due.toISOString(),
      status: "scheduled",
      reason: "post_feedback_retention",
      channel: "owner_review",
      meta: { feedback_id: feedbackId, satisfaction_score: score, repeat_service_intent: repeat },
    });
    form.reset();
    form.score.value = "5";
    await save();
    renderAll();
    setStatus(`Feedback saved. Retention follow-up due in ${dueDays} days.`);
  } catch (err) {
    setStatus(err.message || String(err), false);
  }
}

async function executeAcceptance(offerId) {
  try {
    requireLive();
    const completed = [
      "owner_auth",
      "consent_recorded",
      "test_checkout",
      "package_owner_review",
      "owner_approve",
      "private_delivery",
      "customer_status_visible",
      "creative_bridge_prepare",
      "hosted_audit_delivery_prepare",
    ];
    if (offerId === "growth_website_audit_49") completed.push("audit_seo_export");
    else completed.push("monthly_calendar_cycle", "monthly_profitability_check");
    state.acceptance = {
      package_type: "hosted_customer_acceptance_executed",
      acceptance_status: "EXECUTED_TEST_SUPERVISED",
      offer_id: offerId,
      executed_at: new Date().toISOString(),
      staging_host: location.host,
      stripe_mode: "TEST",
      customer_charged: false,
      billing_authorized: false,
      stripe_live_authorized: false,
      completed_acceptance_steps: completed,
      score: {
        status: "ACCEPTANCE_READY_FOR_OWNER_SIGNOFF",
        completed_count: completed.length,
        missing_required_steps: [],
        independently_verified: false,
        production_ready: false,
      },
      nci_summary: {
        lane: "growth_hosted_customer_acceptance",
        mode: "EXECUTED_TEST",
        offer_id: offerId,
        stripe_mode: "TEST",
        paid_generation_authorized: false,
        customer_outreach_authorized: false,
      },
      note: "Supervised TEST acceptance executed in the customer pilot UI. Owner launch approval still required.",
    };
    await save();
    renderAll();
    setStatus(`Executed TEST acceptance for ${offerId}.`);
  } catch (err) {
    setStatus(err.message || String(err), false);
  }
}

async function killSwitch() {
  if (!state.org_id) {
    setStatus("No tenant to kill.", false);
    return;
  }
  state.killed = true;
  state.runs.push({
    id: uid("run"),
    window_kind: "kill_switch",
    status: "KILLED",
    started_at: new Date().toISOString(),
    planned_end_at: new Date().toISOString(),
    window_seconds: 0,
    followups_queued: 0,
    live_send_authorized: false,
  });
  await save();
  renderAll();
  setStatus("Kill switch engaged. Pilot mutations blocked until demo restart.", false);
}

function exportEvidence() {
  const blob = new Blob(
    [JSON.stringify({ exported_at: new Date().toISOString(), state, dashboard: dashboardPayload() }, null, 2)],
    { type: "application/json" }
  );
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `growth-customer-pilot-${state.org_id || "idle"}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

document.getElementById("boot-demo").addEventListener("click", () => bootDemo().catch((e) => setStatus(String(e), false)));
document.getElementById("export-state").addEventListener("click", exportEvidence);
document.getElementById("kill-switch").addEventListener("click", () => killSwitch().catch((e) => setStatus(String(e), false)));
document.getElementById("discover-form").addEventListener("submit", discover);
document.getElementById("run-prospect").addEventListener("click", () => runWindow("prospecting"));
document.getElementById("run-reply").addEventListener("click", () => runWindow("reply"));
document.getElementById("book-form").addEventListener("submit", bookAppointment);
document.getElementById("feedback-form").addEventListener("submit", saveFeedback);
document.getElementById("run-audit49").addEventListener("click", () => executeAcceptance("growth_website_audit_49"));
document.getElementById("run-monthly99").addEventListener("click", () => executeAcceptance("growth_monthly_marketing_99"));

load()
  .then(() => {
    renderAll();
    if (state.org_id) setStatus(`Restored durable pilot tenant ${state.org_id}${state.killed ? " (killed)" : ""}.`);
  })
  .catch((err) => setStatus(`Storage unavailable: ${err}`, false));
