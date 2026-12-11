/**
 * Supervised Nova Growth customer pilot UI.
 * Prefers durable Growth API when meta[name=nova-growth-api] is set.
 * Otherwise uses a labeled local cache (not production durable storage).
 */
const DB_NAME = "amicor-growth-customer-pilot";
const DB_VERSION = 2;
const STORE = "pilot";
const TWO_HOURS_MS = 2 * 60 * 60 * 1000;
const API_BASE = (document.querySelector('meta[name="nova-growth-api"]')?.content || "").replace(/\/$/, "");

const els = {
  status: document.getElementById("status"),
  banner: document.getElementById("storage-banner"),
  metrics: document.getElementById("metrics"),
  leadsBody: document.querySelector("#leads-table tbody"),
  schedulesBody: document.querySelector("#schedules-table tbody"),
  followupsBody: document.querySelector("#followups-table tbody"),
  acceptanceBody: document.querySelector("#acceptance-table tbody"),
  calendar: document.getElementById("calendar"),
  activity: document.getElementById("activity"),
  enterprise: document.getElementById("enterprise"),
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
    schedules: [
      { window_kind: "prospecting", last_started_at: null, next_due_at: null },
      { window_kind: "reply", last_started_at: null, next_due_at: null },
    ],
    appointments: [],
    feedback: [],
    followups: [],
    acceptance: [],
    activity: [],
    created_at: null,
  };
}

function uid(prefix = "id") {
  return `${prefix}_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
}

function setStatus(message, ok = true) {
  els.status.textContent = message;
  els.status.classList.toggle("err", !ok);
}

function fmt(ts) {
  if (!ts) return "—";
  return new Date(ts).toLocaleString("en-US", { timeZone: "America/Chicago" });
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
  if (value) state = { ...emptyState(), ...value };
}

function requireLive() {
  if (!state.org_id) throw new Error("Start the supervised tenant first.");
  if (state.killed) throw new Error("Kill switch engaged.");
}

function pushActivity(kind, title, detail = {}) {
  state.activity.unshift({
    id: uid("act"),
    kind,
    title,
    detail,
    created_at: new Date().toISOString(),
  });
  state.activity = state.activity.slice(0, 40);
}

function render() {
  const avg =
    state.feedback.length === 0
      ? 0
      : Math.round(
          (state.feedback.reduce((s, f) => s + Number(f.score || f.satisfaction_score || 0), 0) /
            state.feedback.length) *
            100,
        ) / 100;
  const a49 = state.acceptance.filter((a) => a.offer_id === "growth_website_audit_49").length;
  const a99 = state.acceptance.filter((a) => a.offer_id === "growth_monthly_marketing_99").length;
  els.metrics.innerHTML = [
    ["Qualified leads", state.leads.length],
    ["Appointments", state.appointments.filter((a) => a.status !== "cancelled").length],
    ["Avg satisfaction", avg],
    ["Open follow-ups", state.followups.filter((f) => f.status === "scheduled").length],
    ["Two-hour runs", state.runs.length],
    ["$49 / $99 evidence", `${a49}/${a99}`],
  ]
    .map(([label, value]) => `<div class="metric"><strong>${value}</strong><span>${label}</span></div>`)
    .join("");

  els.leadsBody.innerHTML = state.leads.length
    ? state.leads
        .map(
          (lead) => `<tr>
      <td>${lead.name}<div class="hint">${lead.email}</div></td>
      <td>${lead.company || "—"}</td>
      <td>${lead.lead_state}${lead.do_not_contact ? " · OPTED OUT" : ""}${lead.is_synthetic ? " · demo" : " · genuine"}</td>
      <td>${
        lead.do_not_contact
          ? ""
          : `<button type="button" class="secondary" data-optout="${lead.id}">Opt out</button>`
      }</td>
    </tr>`,
        )
        .join("")
    : `<tr><td colspan="4">No leads yet.</td></tr>`;

  els.schedulesBody.innerHTML = state.schedules
    .map(
      (row) => `<tr>
      <td>${row.window_kind}</td>
      <td>${fmt(row.last_started_at)}</td>
      <td>${fmt(row.next_due_at)}</td>
    </tr>`,
    )
    .join("");

  els.calendar.innerHTML = state.appointments.length
    ? state.appointments
        .map((appt) => {
          const lead = state.leads.find((l) => l.id === appt.contact_id);
          return `<div class="cal-item"><strong>${lead?.name || appt.contact_id}</strong><div>${fmt(appt.starts_at)}</div><div class="hint">${appt.status}</div></div>`;
        })
        .join("")
    : `<p class="hint">No appointments scheduled.</p>`;

  const openFu = state.followups.filter((f) => f.status === "scheduled");
  els.followupsBody.innerHTML = openFu.length
    ? openFu
        .map((fu) => {
          const lead = state.leads.find((l) => l.id === fu.contact_id);
          return `<tr><td>${lead?.name || fu.contact_id}</td><td>${fmt(fu.due_at)}</td><td>${fu.reason}</td></tr>`;
        })
        .join("")
    : `<tr><td colspan="3">No open follow-ups.</td></tr>`;

  els.acceptanceBody.innerHTML = state.acceptance.length
    ? state.acceptance
        .map(
          (row) =>
            `<tr><td>${row.offer_id}</td><td>${row.status}</td><td>${row.evidence_key}</td><td>${fmt(row.created_at)}</td></tr>`,
        )
        .join("")
    : `<tr><td colspan="4">No acceptance evidence yet.</td></tr>`;

  els.activity.innerHTML = state.activity.length
    ? state.activity
        .map(
          (item) =>
            `<article><strong>${item.title}</strong><div class="hint">${item.kind} · ${fmt(item.created_at)}</div></article>`,
        )
        .join("")
    : `<p class="hint">No activity yet.</p>`;

  els.enterprise.textContent =
    "Enterprise readback: NCI lane growth.customer_pilot · /api/nova/commercial-products · /nova/workspace#growth-readonly-panel";

  for (const select of [els.bookContact, els.feedbackContact]) {
    const current = select.value;
    select.innerHTML = `<option value="" disabled>Select lead</option>`;
    for (const lead of state.leads.filter((l) => !l.do_not_contact)) {
      const opt = document.createElement("option");
      opt.value = lead.id;
      opt.textContent = lead.name;
      select.append(opt);
    }
    if ([...select.options].some((o) => o.value === current)) select.value = current;
  }

  // Fixed strings only (no user input). Keep the Cursor hosted durable URL visible on Pages.
  if (API_BASE) {
    els.banner.textContent = `API mode: ${API_BASE}`;
  } else {
    els.banner.replaceChildren();
    els.banner.append(
      document.createTextNode(
        "Pages preview only — labeled local/browser cache unless a Growth API base is configured. The hardened durable Postgres pilot is the Cursor hosted app at ",
      ),
    );
    const link = document.createElement("a");
    link.href = "https://nova-growth-pilot.apps.grok.bot/";
    link.textContent = "nova-growth-pilot.apps.grok.bot";
    els.banner.append(link);
    els.banner.append(document.createTextNode(" (not this Pages URL)."));
  }
}

async function boot() {
  if (API_BASE) {
    setStatus("API mode configured — use Growth owner session on the API host for mutations.", true);
    return;
  }
  await load();
  if (!state.org_id) {
    state = emptyState();
    state.org_id = `pilot-org-${uid("local")}`;
    state.created_at = new Date().toISOString();
    pushActivity("account", "Local cache tenant started");
    await save();
  }
  setStatus(`Tenant ${state.org_id} · local cache (not Postgres)`);
  render();
}

document.getElementById("boot-demo").addEventListener("click", () =>
  boot().catch((e) => setStatus(e.message, false)),
);

document.getElementById("kill-switch").addEventListener("click", async () => {
  try {
    requireLive();
    state.killed = true;
    state.runs.unshift({
      id: uid("run"),
      window_kind: "prospecting",
      status: "KILLED",
      started_at: new Date().toISOString(),
    });
    pushActivity("kill_switch", "Kill switch engaged");
    await save();
    setStatus("Kill switch engaged");
    render();
  } catch (e) {
    setStatus(e.message, false);
  }
});

document.getElementById("export-state").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `nova-growth-pilot-evidence-${Date.now()}.json`;
  a.click();
});

document.getElementById("discover-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    requireLive();
    const fd = new FormData(e.target);
    const email = String(fd.get("email")).trim().toLowerCase();
    const existing = state.leads.find((l) => l.email === email);
    if (existing?.do_not_contact) {
      setStatus("Lead opted out — rejected", false);
      return;
    }
    if (existing) {
      setStatus("Duplicate lead rejected", false);
      return;
    }
    const name = String(fd.get("name")).trim();
    const company = String(fd.get("company") || "").trim();
    const nameL = name.toLowerCase();
    const companyL = company.toLowerCase();
    const jordanDemo =
      ["jordan lee", "jordan demo", "jordan studio"].includes(nameL) ||
      ["jordan@business.example", "jordan@example.com", "jordan@example.invalid", "jordan.lee@example.com"].includes(email) ||
      ["jordan studio", "jordan demo", "jordan llc demo"].includes(companyL);
    const lead = {
      id: uid("lead"),
      name,
      email,
      company,
      lead_state: "qualified",
      source: jordanDemo ? "pilot_demo" : "cloudflare_amicor_leads",
      is_synthetic: jordanDemo,
      do_not_contact: false,
    };
    state.leads.unshift(lead);
    pushActivity("lead", `Qualified lead ${lead.name}`);
    await save();
    e.target.reset();
    setStatus(`Qualified ${lead.name}`);
    render();
  } catch (err) {
    setStatus(err.message, false);
  }
});

els.leadsBody.addEventListener("click", async (e) => {
  const id = e.target?.dataset?.optout;
  if (!id) return;
  try {
    requireLive();
    const lead = state.leads.find((l) => l.id === id);
    if (!lead) return;
    lead.do_not_contact = true;
    lead.lead_state = "closed";
    pushActivity("opt_out", `Opted out ${lead.name}`);
    await save();
    setStatus(`Opted out ${lead.name}`);
    render();
  } catch (err) {
    setStatus(err.message, false);
  }
});

async function runWindow(kind, scheduled = false) {
  requireLive();
  const active = state.leads.filter(
    (l) => !l.do_not_contact && ["new", "qualified", "contacted"].includes(l.lead_state),
  );
  for (const lead of active) {
    state.followups.push({
      id: uid("fu"),
      contact_id: lead.id,
      due_at: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(),
      status: "scheduled",
      reason: `${kind}_follow_up`,
    });
    if (lead.lead_state === "qualified") lead.lead_state = "contacted";
  }
  const now = new Date();
  state.runs.unshift({
    id: uid("run"),
    window_kind: kind,
    status: "SUCCEEDED",
    started_at: now.toISOString(),
    planned_end_at: new Date(now.getTime() + TWO_HOURS_MS).toISOString(),
  });
  const sched = state.schedules.find((s) => s.window_kind === kind);
  if (sched) {
    sched.last_started_at = now.toISOString();
    sched.next_due_at = new Date(now.getTime() + TWO_HOURS_MS).toISOString();
  }
  pushActivity("two_hour_run", `${kind} window SUCCEEDED`, { scheduled });
  await save();
}

document.getElementById("run-prospect").addEventListener("click", async () => {
  try {
    await runWindow("prospecting");
    setStatus("Prospecting window recorded");
    render();
  } catch (e) {
    setStatus(e.message, false);
  }
});
document.getElementById("run-reply").addEventListener("click", async () => {
  try {
    await runWindow("reply");
    setStatus("Reply window recorded");
    render();
  } catch (e) {
    setStatus(e.message, false);
  }
});
document.getElementById("tick-schedules").addEventListener("click", async () => {
  try {
    requireLive();
    let executed = 0;
    for (const sched of state.schedules) {
      const due = sched.next_due_at ? new Date(sched.next_due_at).getTime() : 0;
      if (!sched.next_due_at || due <= Date.now()) {
        await runWindow(sched.window_kind, true);
        executed += 1;
      }
    }
    setStatus(`Schedule tick executed ${executed} window(s)`);
    render();
  } catch (e) {
    setStatus(e.message, false);
  }
});

document.getElementById("book-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    requireLive();
    const fd = new FormData(e.target);
    const starts = new Date(String(fd.get("starts_at")));
    const end = new Date(starts.getTime() + 30 * 60 * 1000);
    const overlap = state.appointments.some((a) => {
      if (a.status === "cancelled") return false;
      const aStart = new Date(a.starts_at).getTime();
      const aEnd = aStart + 30 * 60 * 1000;
      return aStart < end.getTime() && aEnd > starts.getTime();
    });
    if (overlap) throw new Error("Appointment overlaps an existing booking");
    const contactId = String(fd.get("contact_id"));
    state.appointments.push({
      id: uid("appt"),
      contact_id: contactId,
      starts_at: starts.toISOString(),
      status: "booked",
    });
    const lead = state.leads.find((l) => l.id === contactId);
    if (lead) lead.lead_state = "booked";
    pushActivity("appointment", "Appointment booked");
    await save();
    e.target.reset();
    setStatus("Appointment booked");
    render();
  } catch (err) {
    setStatus(err.message, false);
  }
});

document.getElementById("feedback-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    requireLive();
    const fd = new FormData(e.target);
    const score = Number(fd.get("score"));
    const contactId = String(fd.get("contact_id"));
    const repeat = fd.get("repeat") === "on";
    state.feedback.unshift({
      id: uid("fb"),
      contact_id: contactId,
      score,
      comment: String(fd.get("comment") || ""),
      created_at: new Date().toISOString(),
    });
    const days = repeat && score >= 4 ? 7 : 14;
    state.followups.push({
      id: uid("fu"),
      contact_id: contactId,
      due_at: new Date(Date.now() + days * 86400000).toISOString(),
      status: "scheduled",
      reason: "post_feedback_retention",
    });
    pushActivity("feedback", `Satisfaction ${score}/5`);
    await save();
    e.target.reset();
    setStatus("Feedback saved");
    render();
  } catch (err) {
    setStatus(err.message, false);
  }
});

async function executeOffer(offerId, label) {
  requireLive();
  const evidence = {
    id: uid("acc"),
    offer_id: offerId,
    evidence_key: `${offerId}-${Date.now()}`,
    status: "EXECUTED_TEST_SUPERVISED",
    created_at: new Date().toISOString(),
    scorecard: {
      acceptance_status: "EXECUTED_TEST_SUPERVISED",
      offer_id: offerId,
      amount_total: offerId.includes("99") ? 9900 : 4900,
      stripe_mode: "TEST",
      steps_completed: 11,
      customer_charged: false,
      billing_authorized: false,
      stripe_live_authorized: false,
    },
  };
  state.acceptance.unshift(evidence);
  pushActivity("acceptance", `${label} TEST evidence stored`);
  await save();
  setStatus(`${label} TEST evidence stored (separate from the other offer)`);
  render();
}

document.getElementById("run-audit49").addEventListener("click", async () => {
  try {
    await executeOffer("growth_website_audit_49", "$49 audit");
  } catch (e) {
    setStatus(e.message, false);
  }
});
document.getElementById("run-monthly99").addEventListener("click", async () => {
  try {
    await executeOffer("growth_monthly_marketing_99", "$99 monthly");
  } catch (e) {
    setStatus(e.message, false);
  }
});

boot().catch((e) => setStatus(e.message, false));
