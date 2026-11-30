(() => {
  const TOKEN_KEYS = ["nova_ci_token", "amicor_growth_token"];
  const SESSION_KEY = "amicor_session";
  const $ = (id) => document.getElementById(id);
  const banner = $("banner");
  let workspaceCache = null;
  let sessionMeta = null;

  function setBanner(text, kind) {
    banner.textContent = text;
    banner.className = kind || "";
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function money(value, available = true) {
    if (available === false || value === null || value === undefined || value === "unavailable") {
      return `<span class="unavailable">Unavailable</span>`;
    }
    const num = Number(value);
    if (Number.isNaN(num)) return `<span class="unavailable">Unavailable</span>`;
    return `<span class="${num === 0 ? "zero" : ""}">$${num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span>`;
  }

  function displayValue(value, { emptyZero = true } = {}) {
    if (value === null || value === undefined || value === "" || value === "unavailable") {
      return `<span class="unavailable">Unavailable</span>`;
    }
    if (emptyZero && Number(value) === 0) return `<span class="zero">0</span>`;
    return escapeHtml(value);
  }

  function parseJwt(token) {
    try {
      const part = token.split(".")[1];
      if (!part) return null;
      const json = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
      return JSON.parse(json);
    } catch {
      return null;
    }
  }

  function readSharedSessionToken() {
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      if (!raw) return "";
      const parsed = JSON.parse(raw);
      return parsed.access_token || parsed.token || parsed.accessToken || "";
    } catch {
      return "";
    }
  }

  function token() {
    for (const key of TOKEN_KEYS) {
      const value = localStorage.getItem(key);
      if (value) return value;
    }
    return readSharedSessionToken();
  }

  function persistToken(access) {
    localStorage.setItem("nova_ci_token", access);
    localStorage.setItem("amicor_growth_token", access);
    try {
      const existing = JSON.parse(localStorage.getItem(SESSION_KEY) || "{}");
      localStorage.setItem(SESSION_KEY, JSON.stringify({
        ...existing,
        access_token: access,
        token: access,
        updated_at: new Date().toISOString(),
        source: "nova_central_intelligence",
      }));
    } catch {
      localStorage.setItem(SESSION_KEY, JSON.stringify({
        access_token: access,
        token: access,
        updated_at: new Date().toISOString(),
        source: "nova_central_intelligence",
      }));
    }
  }

  function clearSessionStorage() {
    TOKEN_KEYS.forEach((key) => localStorage.removeItem(key));
    try {
      const existing = JSON.parse(localStorage.getItem(SESSION_KEY) || "{}");
      delete existing.access_token;
      delete existing.token;
      delete existing.accessToken;
      localStorage.setItem(SESSION_KEY, JSON.stringify({
        ...existing,
        cleared_by: "nova_central_intelligence",
        cleared_at: new Date().toISOString(),
      }));
    } catch {
      localStorage.removeItem(SESSION_KEY);
    }
  }

  function authHeaders() {
    const t = token();
    const headers = { "Content-Type": "application/json" };
    if (t) headers.Authorization = `Bearer ${t}`;
    return headers;
  }

  async function api(method, path, body) {
    const res = await fetch(path, {
      method,
      headers: authHeaders(),
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
    if (res.status === 401 || res.status === 403) {
      handleUnauthorized(data.detail || res.statusText);
      throw new Error(typeof data.detail === "string" ? data.detail : "Unauthorized");
    }
    if (!res.ok) {
      const detail = data.detail || data.message || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function clearWorkspaceDom() {
    workspaceCache = null;
    sessionMeta = null;
    [
      "overview-metrics", "overview-charts", "master-content", "health-list",
      "agent-dashboards", "agent-scheduling-diagnostics",
      "customers-content", "opportunity-research", "mailbox-diagnostics",
      "pipeline-visual", "pipeline-metrics", "contracts-content",
      "operations-content", "finance-lanes", "finance-metrics", "products-content",
      "approvals-list", "security-content", "security-diagnostics", "reports-content",
      "reports-diagnostics", "assistant-out", "settings-content", "settings-diagnostics",
      "session-card",
    ].forEach((id) => {
      const node = $(id);
      if (node) node.innerHTML = "";
    });
    $("status-badges").innerHTML = `<span class="badge">Signed out</span>`;
    $("assistant-out").textContent = "Nova is ready after sign-in.";
    $("workspace-root").hidden = true;
  }

  function handleUnauthorized(detail) {
    clearSessionStorage();
    clearWorkspaceDom();
    showSignedOut();
    setBanner(
      typeof detail === "string" && detail
        ? `Session ended: ${detail}`
        : "Session expired or unauthorized. Sign in again.",
      "warn",
    );
  }

  function showSignedOut() {
    $("signed-out-session").hidden = false;
    $("signed-in-session").hidden = true;
    $("workspace-root").hidden = true;
  }

  function showSignedIn(meta) {
    sessionMeta = meta;
    $("signed-out-session").hidden = true;
    $("signed-in-session").hidden = false;
    $("workspace-root").hidden = false;
    const exp = meta.exp ? new Date(meta.exp * 1000) : null;
    $("session-card").innerHTML = `
      <div><strong>${escapeHtml(meta.email || "Executive account")}</strong></div>
      <div class="muted">Role: ${escapeHtml(meta.role || "executive")} · Status: authenticated</div>
      <div class="muted">Organization: ${escapeHtml(meta.organization_id || "assigned tenant")}</div>
      <div class="muted">${exp ? `Session refresh available until ${exp.toLocaleString()}` : "Secure session active"}</div>
    `;
  }

  function metric(label, valueHtml) {
    return `<div class="metric"><div class="label">${escapeHtml(label)}</div><div class="value">${valueHtml}</div></div>`;
  }

  function emptyState(message) {
    return `<div class="empty-state">${escapeHtml(message)}</div>`;
  }

  function barChart(title, rows) {
    const max = Math.max(1, ...rows.map((r) => Number(r.value) || 0));
    return `<div class="bar-chart"><h3>${escapeHtml(title)}</h3>${rows.map((row) => {
      const value = Number(row.value) || 0;
      const width = Math.round((value / max) * 100);
      return `<div class="bar"><span>${escapeHtml(row.label)}</span><div class="track"><div class="fill" style="width:${width}%"></div></div><span>${escapeHtml(value)}</span></div>`;
    }).join("")}</div>`;
  }

  const PIPELINE_LABELS = [
    ["discovery", "Discovery"],
    ["qualification", "Qualification"],
    ["customer_relationship", "Customer relationship"],
    ["proposal", "Proposal"],
    ["approval", "Approval"],
    ["payment", "Payment"],
    ["fulfillment", "Fulfillment"],
    ["delivery", "Delivery"],
  ];

  function renderWorkspace(data) {
    workspaceCache = data;
    const o = data.executive_overview || {};
    const health = ((data.agent_activity || {}).health) || {};
    const finance = data.financial_intelligence || {};
    const real = finance.real || {};
    const synth = finance.synthetic || {};
    const pending = finance.pending || {};
    const periodAvailable = ((finance.period_summaries || {}).available) === true;

    $("overview-metrics").innerHTML = [
      metric("Authorized revenue", money(real.authorized_total_usd ?? o.real_authorized_revenue_usd)),
      metric("Qualified opportunities", displayValue(o.growth_prospects ?? 0)),
      metric("Active proposals", displayValue((data.contracts_and_proposals || []).length)),
      metric("Pending approvals", displayValue(o.pending_approvals ?? 0)),
      metric("Customer deliveries", displayValue((((data.operations_and_deliveries || {}).summary) || {}).assigned_from_lifecycle ?? 0)),
      metric("Agents online", displayValue(o.agents_verified_online_count ?? 0)),
      metric("Simulation lane", money(synth.actual_charge_usd ?? o.synthetic_revenue_usd)),
      metric("Emergency pause", o.emergency_paused ? `<span class="unavailable">Active</span>` : "Off"),
    ].join("");

    $("overview-charts").innerHTML = [
      barChart("Opportunity mix", [
        { label: "Actual", value: o.actual_prospects || 0 },
        { label: "Simulated", value: o.synthetic_prospects || 0 },
      ]),
      barChart("Agent posture", [
        { label: "Online", value: (health.state_counts || {}).online || 0 },
        { label: "Disabled", value: (health.state_counts || {}).disabled || 0 },
        { label: "Offline", value: (health.state_counts || {}).offline || 0 },
      ]),
    ].join("");

    const master = data.master_intelligence || {};
    $("master-content").innerHTML = `
      <div class="card"><h3>Executive summary</h3><p>${escapeHtml(master.executive_summary || master.summary || "No summary available.")}</p></div>
      <div class="two-col" style="margin-top:0.75rem">
        <div class="card"><h3>Business insights</h3>${
          (master.insights || []).length
            ? `<ul class="plain-list list-stack">${(master.insights || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>`
            : emptyState("No additional insights yet.")
        }</div>
        <div class="card"><h3>Alerts</h3>${
          (master.alerts || []).length
            ? `<ul class="plain-list list-stack">${(master.alerts || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>`
            : emptyState("No active alerts.")
        }</div>
      </div>
      <div class="card" style="margin-top:0.75rem"><h3>Recommended next actions</h3>${
        (master.recommended_next_actions || []).length
          ? `<ul class="plain-list list-stack">${(master.recommended_next_actions || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("")}</ul>`
          : emptyState("No recommended actions right now.")
      }</div>
    `;

    const agents = health.agents || [];
    $("health-list").innerHTML = agents.map((agent) => {
      const state = agent.state || "unverified";
      const stateClass = state === "online" ? "state-ok" : "state-off";
      return `<div class="health-item">
        <div>
          <strong>${escapeHtml(agent.display_name || agent.id)}</strong>
          <div class="hint">${escapeHtml(agent.executive_summary || "")}</div>
          <div class="hint">Activity: ${escapeHtml(agent.activity_level || "ready")}</div>
        </div>
        <div class="${stateClass}">${escapeHtml(state)}</div>
      </div>`;
    }).join("") || emptyState("No agent health evidence is available.");

    const dashboards = (((data.agent_activity || {}).dashboards) || {}).by_id || {};
    const renderAgentDetail = (detail) => {
      if (!detail) return "";
      const next = detail.next_scheduled_execution || {};
      const windows = (detail.execution_windows || []).slice(0, 8);
      return `<details class="agent-detail" open>
        <summary>${escapeHtml(detail.display_name || detail.agent_id)} — ${escapeHtml(detail.operational_status || "unknown")}</summary>
        <div class="card">
          <p><strong>Current assignment:</strong> ${escapeHtml(detail.current_assignment || "Unavailable")}</p>
          <p><strong>Current task:</strong> ${escapeHtml(detail.current_task || "Unavailable")}</p>
          <p><strong>Last execution:</strong> ${detail.last_execution_at ? escapeHtml(new Date(detail.last_execution_at).toLocaleString()) : "No execution recorded yet"}</p>
          <p><strong>Next schedule:</strong> ${escapeHtml(next.discover_window || next.mode || next.note || "See diagnostics")}</p>
          <p><strong>Completed:</strong> ${displayValue(detail.completed_assignments)} · <strong>Failed/interrupted:</strong> ${displayValue(detail.failed_or_interrupted_assignments)} · <strong>Skipped:</strong> ${displayValue(detail.skipped_assignments)}</p>
          <p><strong>Sources researched:</strong> ${escapeHtml((detail.sources_researched || []).join(", ") || "None recorded")}</p>
          <p><strong>Required owner actions:</strong></p>
          ${(detail.required_owner_actions || []).length
            ? `<ul class="plain-list list-stack">${(detail.required_owner_actions || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("")}</ul>`
            : emptyState("No owner action required right now.")}
          ${windows.length ? `<p class="hint">Recent execution windows</p><ul class="plain-list list-stack">${windows.map((w) => `<li>${escapeHtml(w.window_key || "window")}: ${escapeHtml(w.classified || w.status || "unknown")}</li>`).join("")}</ul>` : ""}
          ${(detail.pending_tasks || []).length ? `<p class="hint">Pending tasks</p><ul class="plain-list list-stack">${(detail.pending_tasks || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>` : ""}
        </div>
      </details>`;
    };
    $("agent-dashboards").innerHTML = [
      renderAgentDetail(dashboards.growth_engine || (data.agent_activity || {}).growth?.detail),
      renderAgentDetail(dashboards.work_revenue || (data.agent_activity || {}).work_revenue?.detail),
      renderAgentDetail(dashboards.operations_agent || (data.agent_activity || {}).operations?.detail),
    ].join("") || emptyState("Agent activity dashboards are unavailable.");
    $("agent-scheduling-diagnostics").textContent = JSON.stringify((data.agent_activity || {}).scheduling_reliability || {}, null, 2);

    const customers = data.customers_and_opportunities || [];
    $("customers-content").innerHTML = customers.length
      ? `<div class="card-list">${customers.map((row) => `
          <article class="card">
            <h3>${escapeHtml(row.company_name || "Unnamed company")}</h3>
            <p>${escapeHtml(row.service_requirement || row.title || "Service requirement unavailable")}</p>
            <p>Qualification: ${escapeHtml(row.qualification_status || row.status || "unknown")}</p>
            <p>Deadline: ${row.deadline_available ? escapeHtml(row.deadline) : "Unavailable"}</p>
            <p>Compensation: ${row.compensation_available ? money(row.compensation) : "Unavailable"}</p>
            <p>Next step: ${escapeHtml(row.next_step || "Monitor progress")}</p>
            <div class="meta"><span class="tag ${row.is_synthetic ? "sim" : "actual"}">${escapeHtml(row.record_kind || (row.is_synthetic ? "simulated" : "actual"))}</span></div>
          </article>`).join("")}</div>`
      : emptyState("There are no genuine customer opportunities recorded for this account yet. This is an empty pipeline, not a system failure.");

    const research = data.opportunity_research_history || {};
    const filters = research.filters || {};
    $("opportunity-research").innerHTML = `
      <div class="card">
        <h3>Opportunity research history</h3>
        <p>${research.empty_explanation ? escapeHtml(research.empty_explanation) : `Evaluated ${displayValue(research.total_evaluated)} opportunities (duplicates across Growth and Work &amp; Revenue removed).`}</p>
        <div class="metrics">
          ${metric("Qualified", displayValue(filters.qualified))}
          ${metric("Rejected", displayValue(filters.rejected))}
          ${metric("Pending review", displayValue(filters.pending_review))}
          ${metric("Expired", displayValue(filters.expired))}
        </div>
        <div class="card-list" style="margin-top:0.75rem">
          ${((research.items || []).slice(0, 12)).map((row) => `
            <article class="card">
              <h3>${escapeHtml(row.company_or_organization || "Organization")}</h3>
              <p>${escapeHtml(row.opportunity_title || "Untitled")}</p>
              <p>Source: ${escapeHtml(row.source || "Unavailable")} · Status: ${escapeHtml(row.filter_status || "pending_review")}</p>
              <p>Match: ${escapeHtml(row.capability_match || "recorded")} · Score: ${displayValue(row.qualification_score)}</p>
              <p>Compensation: ${row.compensation_available ? money(row.compensation) : "Unavailable"}</p>
              <p>Deadline: ${row.deadline_available ? escapeHtml(row.deadline) : "Unavailable"}</p>
              <p>Reason: ${escapeHtml(row.qualification_or_rejection_reason || "Evaluated")}</p>
              <p>Next: ${escapeHtml(row.recommended_next_action || "Monitor")}</p>
            </article>`).join("") || emptyState("No evaluated opportunities yet.")}
        </div>
      </div>`;
    $("mailbox-diagnostics").textContent = JSON.stringify({
      executive_summary: (data.mailbox_operations || {}).executive_summary,
      configured: (data.mailbox_operations || {}).configured,
      authorized_send: (data.mailbox_operations || {}).authorized_send,
      authorized_inbox: (data.mailbox_operations || {}).authorized_inbox,
      healthcare_gmail_overlap_risk: (data.mailbox_operations || {}).healthcare_gmail_overlap_risk,
      authorization_required_for_activation: (data.mailbox_operations || {}).authorization_required_for_activation,
      live_email: false,
      external_send: false,
    }, null, 2);

    const counts = {};
    ((data.sales_pipeline || {}).funnel || []).forEach((row) => { counts[row.stage] = row.count; });
    const lifecycleCounts = ((data.opportunity_lifecycle || {}).pipeline_counts) || {};
    $("pipeline-visual").innerHTML = PIPELINE_LABELS.map(([key, label]) => {
      const count = counts[key] ?? lifecycleCounts[key] ?? 0;
      return `<div class="pipe-stage"><div class="count">${escapeHtml(count)}</div><div class="label">${escapeHtml(label)}</div></div>`;
    }).join("");
    $("pipeline-metrics").innerHTML = ((data.sales_pipeline || {}).available === false)
      ? emptyState("Pipeline storage is unavailable for this account.")
      : metric("Pipeline records", displayValue(customers.length));

    const contracts = data.contracts_and_proposals || data.contracts_and_deliveries || [];
    const actualContracts = contracts.filter((c) => c.record_kind !== "simulated");
    const simulatedContracts = contracts.filter((c) => c.record_kind === "simulated");
    const renderContract = (row) => `
      <article class="card">
        <h3>${escapeHtml(row.company_name || "Customer pending")}</h3>
        <p>${escapeHtml(row.summary || "Proposal draft")}</p>
        <p>Status: ${escapeHtml(row.status || "unknown")} · Signed: ${row.signed ? "Yes" : "No"}</p>
        <p>Amount: ${row.amount_available ? money(row.amount_usd) : "Unavailable"}</p>
        <p>Deadline: ${row.deadline_available ? escapeHtml(row.deadline) : "Unavailable"}</p>
        <p>Owner decision required: ${row.owner_decision_required ? "Yes" : "No"}</p>
        <div class="meta"><span class="tag ${row.record_kind === "simulated" ? "sim" : "actual"}">${escapeHtml(row.record_kind || "actual")}</span></div>
      </article>`;
    $("contracts-content").innerHTML = contracts.length
      ? `<div class="card-list">
          <h3 class="hint">Actual proposals and contracts (${actualContracts.length})</h3>
          ${actualContracts.map(renderContract).join("") || emptyState("No actual contracts yet.")}
          <h3 class="hint">Simulated records (${simulatedContracts.length})</h3>
          ${simulatedContracts.map(renderContract).join("") || emptyState("No simulated contracts.")}
        </div>`
      : emptyState("No contracts or proposals are recorded yet. Nothing here is signed.");

    const ops = data.operations_and_deliveries || {};
    const opsSummary = ops.summary || {};
    const opsItems = ops.items || [];
    $("operations-content").innerHTML = `
      <div class="metrics">
        ${metric("Assigned work", displayValue(opsSummary.assigned_from_lifecycle ?? opsItems.length))}
        ${metric("Commercial readiness", opsSummary.tables_ready ? "Ready" : `<span class="unavailable">Unavailable</span>`)}
        ${metric("Autonomous execution", opsSummary.execution_disabled === false ? "Enabled" : "Disabled")}
        ${metric("Completed deliverables", displayValue(opsItems.filter((i) => String(i.stage || "").includes("complete") || String(i.stage || "").includes("closed")).length))}
      </div>
      <div class="card-list" style="margin-top:0.75rem">
        ${opsItems.length ? opsItems.map((item) => `
          <article class="card">
            <h3>Delivery item</h3>
            <p>Progress: ${escapeHtml(item.stage || "in progress")}</p>
            <p>Deadline: Unavailable</p>
            <div class="meta"><span class="tag ${item.is_synthetic ? "sim" : "actual"}">${item.is_synthetic ? "simulated" : "actual"}</span></div>
          </article>`).join("") : emptyState("No assigned delivery work is visible for this account yet.")}
      </div>
      <details class="diagnostics"><summary>Technical diagnostics</summary>
        <p class="hint">Synthetic fulfillment flag: ${opsSummary.synthetic_fulfillment_enabled ? "on" : "off"}. Advisory only: ${opsSummary.advisory_only ? "yes" : "no"}.</p>
      </details>
    `;

    $("finance-lanes").innerHTML = `
      <div class="lane">
        <h3>Actual financial activity</h3>
        <div class="metrics">
          ${metric("Authorized revenue", money(real.authorized_total_usd))}
          ${metric("Growth paid (live)", money(((real.growth_subscriptions || {}).livemode_paid_usd)))}
          ${metric("Work & Revenue confirmed", money(((real.work_revenue_entries || {}).owner_confirmed_usd)))}
          ${metric("Refunds", money(((real.payment_events || {}).refunds_usd), (real.payment_events || {}).available !== false))}
        </div>
      </div>
      <div class="lane">
        <h3>Pending and simulation</h3>
        <div class="metrics">
          ${metric("Pending payments", money(pending.total_usd))}
          ${metric("Outstanding invoices", periodAvailable ? money(((finance.period_summaries || {}).outstanding_invoices_usd)) : money(null, false))}
          ${metric("Simulation lane", money(synth.actual_charge_usd))}
          ${metric("Customer charged in simulation", synth.customer_charged ? "Yes" : "No")}
        </div>
      </div>`;
    $("finance-metrics").innerHTML = [
      metric("Period summaries", periodAvailable ? "Available" : `<span class="unavailable">Unavailable</span>`),
      metric("Expenses", periodAvailable ? money(((finance.period_summaries || {}).expenses_usd)) : money(null, false)),
      metric("Product revenue detail", ((finance.product_revenue || {}).available) ? money((finance.product_revenue || {}).total_usd) : money(null, false)),
      metric("Stripe live charges", finance.stripe_live_enabled ? "On" : "Off"),
    ].join("");

    const products = ((((data.product_management || {}).registry) || {}).products) || [];
    const groups = {
      commercial: "Commercial products",
      internal: "Internal platform components",
      preview: "Previews and demonstrations",
      future: "Future products",
      frozen: "Frozen production surfaces",
    };
    const byAudience = {};
    products.forEach((p) => {
      const key = p.audience || "commercial";
      (byAudience[key] ||= []).push(p);
    });
    $("products-content").innerHTML = `<div class="product-groups">${Object.entries(groups).map(([key, title]) => {
      const rows = byAudience[key] || [];
      return `<div><h3>${escapeHtml(title)}</h3>${rows.length ? `<div class="card-list">${rows.map((p) => `
        <article class="card">
          <h3>${escapeHtml(p.name || p.id)}</h3>
          <p>${escapeHtml(p.description || p.note || "AMICOR product surface")}</p>
          <p>Connection: ${escapeHtml(p.connection_label || p.connection || "unknown")}</p>
          <p>${(p.integration_contract || {}).capabilities?.operational_claim ? "Operational claim: yes" : "Operational claim: no"}</p>
          <p>${p.path ? `<a href="${escapeHtml(p.path)}">${escapeHtml(p.path)}</a>` : "No public link"}</p>
        </article>`).join("")}</div>` : emptyState("No products in this category.")}</div>`;
    }).join("")}</div>`;

    const approvalCenter = data.approval_center || {};
    const pendingApprovals = approvalCenter.pending || [];
    const durable = approvalCenter.durable_owner_approvals || [];
    $("approvals-list").innerHTML = `
      ${pendingApprovals.length ? `<div class="card-list">${pendingApprovals.map((p) => `
        <article class="card">
          <h3>Proposal decision needed</h3>
          <p>A proposal is waiting for owner review before pricing or handoff can proceed.</p>
          <p>Status: ${escapeHtml(p.status || "owner approval required")}</p>
        </article>`).join("")}</div>` : emptyState("No proposal decisions are waiting right now.")}
      <div class="card" style="margin-top:0.75rem">
        <h3>Durable executive approvals</h3>
        <p>${durable.length ? `${durable.length} durable approval record(s) are on file.` : "No durable executive approvals are on file."}</p>
        <p class="hint">Production remains read-only. Synthetic fulfillment controls stay disabled and are not shown here.</p>
      </div>
    `;

    const security = data.security_and_emergency || {};
    $("security-content").innerHTML = `
      <div class="metrics">
        ${metric("Emergency pause", security.emergency_paused ? `<span class="unavailable">Active</span>` : "Off")}
        ${metric("Live email", security.live_email || security.real_email_send ? "Allowed" : "Blocked")}
        ${metric("Customer charges", security.real_stripe_charges ? "Allowed" : "Blocked")}
        ${metric("Tenant isolation", security.tenant_isolation ? "Enforced" : `<span class="unavailable">Unavailable</span>`)}
      </div>
      <div class="card" style="margin-top:0.75rem">
        <h3>Active protections</h3>
        <ul class="plain-list list-stack">
          <li>Executive owner identity is required for sensitive actions.</li>
          <li>Client approval flags are not accepted as identity proof.</li>
          <li>Unauthorized communications, payments, contracts, and purchases stay blocked.</li>
          <li>Dashboard remains read-only in this production release.</li>
        </ul>
      </div>
    `;
    $("security-diagnostics").textContent = JSON.stringify({
      identity_proof: security.identity_proof,
      executive_owner_emails_configured: security.executive_owner_emails_configured,
      approval_consumption: security.approval_consumption,
      security_storage: security.security_storage,
      fail_closed_when_security_storage_unavailable: security.fail_closed_when_security_storage_unavailable,
    }, null, 2);

    const report = data.reports_and_analytics || data.executive_report || {};
    const auto = data.automatic_reports || report.automatic_reports || {};
    const autoReports = auto.reports || {};
    const generated = report.generated_at_utc ? new Date(report.generated_at_utc) : null;
    const autoCard = (key, fallbackTitle) => {
      const item = autoReports[key] || {};
      if (!item.summary && auto.retrieved_only) {
        return `<article class="card">
          <h3>${escapeHtml(fallbackTitle)}</h3>
          <p>${escapeHtml(auto.empty_explanation || "No background report has been persisted yet for this period.")}</p>
        </article>`;
      }
      return `<article class="card">
        <h3>${escapeHtml(item.title || fallbackTitle)}</h3>
        <p>${escapeHtml(item.generated_at_local || auto.generated_at_local || "Local time unavailable")}</p>
        <p>${escapeHtml(item.summary || "No summary available.")}</p>
      </article>`;
    };
    $("reports-content").innerHTML = `
      <div class="card">
        <h3>Latest business report</h3>
        <p>Generated: ${generated ? `${generated.toLocaleString()} (${Intl.DateTimeFormat().resolvedOptions().timeZone})` : "Unavailable"}</p>
        <p>Completed work: ${displayValue(((report.completed_work || {}).count))}</p>
        <p>Customer / opportunity activity: ${displayValue((data.customers_and_opportunities || []).length)}</p>
        <p>Financial activity: authorized ${money(real.authorized_total_usd)} · pending ${money(pending.total_usd)}</p>
        <p>Problems recorded: ${displayValue(((report.failures || {}).count))}</p>
        <p>Recommended actions: ${escapeHtml(((report.recommended_actions || master.recommended_next_actions || [])[0]) || "Keep live messaging and charges disabled.")}</p>
      </div>
      <div class="card-list" style="margin-top:0.75rem">
        ${autoCard("daily", "Daily activity report")}
        ${autoCard("weekly", "Weekly performance summary")}
        ${autoCard("monthly", "Monthly performance summary")}
        ${autoCard("opportunity_discovery", "Opportunity discovery report")}
        ${autoCard("email_activity", "Email activity report")}
        ${autoCard("failures", "Failure and interruption report")}
      </div>
      <div class="metrics" style="margin-top:0.75rem">
        ${metric("Daily rollup", autoReports.daily ? "Available" : (periodAvailable ? "Available" : `<span class="unavailable">Unavailable</span>`))}
        ${metric("Weekly rollup", autoReports.weekly ? "Available" : (periodAvailable ? "Available" : `<span class="unavailable">Unavailable</span>`))}
        ${metric("Monthly rollup", autoReports.monthly ? "Available" : (periodAvailable ? "Available" : `<span class="unavailable">Unavailable</span>`))}
        ${metric("Agent-origin reports", auto.origin === "actual_agent_activity" ? "Yes" : "Unavailable")}
      </div>
    `;
    $("reports-diagnostics").textContent = JSON.stringify({
      executive_report: {
        completed_work: report.completed_work,
        failures: report.failures,
        pending_decisions: report.pending_decisions,
      },
      automatic_reports: {
        generated_at_local: auto.generated_at_local,
        persisted_report_ids: auto.persisted_report_ids,
        recent_persisted: auto.recent_persisted,
        individual_executions: (autoReports.individual_executions || []).slice(0, 5),
      },
    }, null, 2);

    const settings = data.system_settings || {};
    $("settings-content").innerHTML = `
      <div class="settings-grid">
        <div class="settings-group">
          <h3>Workspace mode</h3>
          <p>Dashboard: ${escapeHtml(settings.dashboard_mode || data.dashboard_mode || "read_only")}</p>
          <p>Central Intelligence: ${settings.central_intelligence_enabled ? "Enabled" : "Disabled"}</p>
        </div>
        <div class="settings-group">
          <h3>Safety controls</h3>
          <p>Synthetic fulfillment: ${settings.synthetic_fulfillment_enabled ? "Enabled" : "Disabled"}</p>
          <p>Live email: ${settings.live_email ? "Enabled" : "Disabled"}</p>
          <p>Customer charges: ${settings.charge ? "Enabled" : "Disabled"}</p>
        </div>
        <div class="settings-group">
          <h3>Growth operating limits</h3>
          <p>Daily cap: ${displayValue(settings.daily_cap)}</p>
          <p>Spending limit: ${money(settings.spending_limit_usd)}</p>
        </div>
        <div class="settings-group">
          <h3>Mailbox and schedules</h3>
          <p>Business mailbox configured: ${(settings.mailbox || {}).configured ? "Yes" : "No"}</p>
          <p>Inbox authorized: ${(settings.mailbox || {}).authorized_inbox ? "Yes" : "No"}</p>
          <p>Growth schedule enabled: ${(settings.schedules || {}).growth_schedule_enabled ? "Yes" : "No"}</p>
          <p>Browser-independent schedules: ${(settings.schedules || {}).browser_independent ? "Yes" : "Unavailable"}</p>
        </div>
      </div>
    `;
    $("settings-diagnostics").textContent = JSON.stringify({
      growth_controls: settings.growth_controls,
      client_approval_flag_trusted: settings.client_approval_flag_trusted,
      fixed_authorization_header_trusted: settings.fixed_authorization_header_trusted,
      mailbox_flags: settings.mailbox,
      schedules: settings.schedules,
    }, null, 2);

    $("status-badges").innerHTML = [
      `<span class="badge on">Private read-only</span>`,
      `<span class="badge ${o.emergency_paused ? "danger" : "on"}">Pause ${o.emergency_paused ? "active" : "off"}</span>`,
      `<span class="badge on">Agents online ${o.agents_verified_online_count ?? 0}</span>`,
      `<span class="badge on">Live email off</span>`,
      `<span class="badge on">Charges off</span>`,
    ].join("");
  }

  function wireNav(container) {
    container.querySelectorAll("button[data-section]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-section");
        document.querySelectorAll("button[data-section]").forEach((b) => {
          b.setAttribute("aria-current", b.getAttribute("data-section") === id ? "true" : "false");
        });
        document.querySelectorAll("[data-section-panel]").forEach((panel) => {
          panel.classList.toggle("active", panel.getAttribute("data-section-panel") === id);
        });
      });
    });
  }

  function buildMobileNav() {
    const mobile = $("mobile-section-nav");
    const source = document.querySelectorAll("#section-nav button");
    mobile.innerHTML = Array.from(source).map((btn) => (
      `<button type="button" data-section="${btn.getAttribute("data-section")}" ${btn.getAttribute("aria-current") === "true" ? 'aria-current="true"' : ""}>${btn.textContent}</button>`
    )).join("");
    wireNav($("section-nav"));
    wireNav(mobile);
  }

  async function refresh() {
    if (!token()) {
      showSignedOut();
      setBanner("Sign in with your AMICOR executive account to open the Master Workspace.", "warn");
      return;
    }
    try {
      const data = await api("GET", "/api/nova/central-intelligence/workspace");
      const claims = parseJwt(token()) || {};
      showSignedIn({
        email: claims.email || claims.sub || "Executive account",
        role: claims.role || "admin",
        organization_id: data.organization_id || claims.organization_id,
        exp: claims.exp,
      });
      renderWorkspace(data);
      setBanner("Master Workspace loaded. Sensitive records stay on this private executive session.", "ok");
      history.replaceState({}, "", "/nova/central-intelligence");
    } catch (err) {
      if (!String(err.message || "").toLowerCase().includes("unauthorized")) {
        setBanner(err.message || String(err), "err");
      }
    }
  }

  buildMobileNav();
  showSignedOut();

  $("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const passwordInput = $("login-password");
    try {
      const body = {
        email: $("login-email").value.trim(),
        password: passwordInput.value,
      };
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      passwordInput.value = "";
      if (!res.ok) throw new Error(data.detail || "Sign-in failed");
      const access = data.access_token || data.token;
      if (!access) throw new Error("No access token returned");
      persistToken(access);
      await refresh();
    } catch (err) {
      passwordInput.value = "";
      setBanner(err.message || String(err), "err");
    }
  });

  $("sign-out").addEventListener("click", () => {
    clearSessionStorage();
    clearWorkspaceDom();
    showSignedOut();
    setBanner("Signed out. Workspace data cleared from this browser view.", "warn");
  });
  $("refresh-btn").addEventListener("click", refresh);

  $("assistant-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!token()) {
      setBanner("Sign in to ask Nova.", "warn");
      return;
    }
    try {
      const message = $("assistant-input").value.trim();
      const result = await api("POST", "/api/nova/central-intelligence/assistant", { message });
      const missing = (result.missing_information || []).join(", ");
      const actions = (result.recommended_actions || []).join("; ");
      $("assistant-out").textContent = [
        result.answer,
        actions ? `Next actions: ${actions}` : "",
        missing ? `Unavailable: ${missing}` : "",
      ].filter(Boolean).join("\n\n");
    } catch (err) {
      $("assistant-out").textContent = err.message || String(err);
    }
  });

  if (token()) refresh();
})();
