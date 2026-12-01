(() => {
  const TOKEN_KEYS = ["nova_ci_token", "amicor_growth_token"];
  const SESSION_KEY = "amicor_session";
  const $ = (id) => document.getElementById(id);
  const banner = $("banner");
  let workspaceCache = null;
  let sessionMeta = null;
  let researchQuery = {
    status: "all",
    search: "",
    sort: "qualified_first",
    page: 1,
    page_size: 20,
  };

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

  class AuthError extends Error {
    constructor(message) {
      super(message || "Unauthorized");
      this.name = "AuthError";
      this.isAuthError = true;
    }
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
      const detail = typeof data.detail === "string" ? data.detail : "Unauthorized";
      throw new AuthError(detail);
    }
    if (!res.ok) {
      const detail = data.detail || data.message || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function asStringList(value) {
    if (value == null || value === "") return [];
    if (Array.isArray(value)) {
      return value
        .map((item) => (item == null ? "" : String(item).trim()))
        .filter(Boolean);
    }
    if (typeof value === "string") {
      const trimmed = value.trim();
      return trimmed ? [trimmed] : [];
    }
    const text = String(value).trim();
    return text ? [text] : [];
  }

  function formatScheduleHumanReadable(next) {
    const schedule = next && typeof next === "object" ? next : {};
    const fromList = asStringList(schedule.human_readable);
    if (fromList.length) return fromList.join(" · ");
    for (const key of ["discover_window", "mode", "schedule_note", "note"]) {
      const fallback = asStringList(schedule[key]);
      if (fallback.length) return fallback.join(" · ");
    }
    return "See diagnostics";
  }

  function runSection(name, fn) {
    try {
      fn();
      return null;
    } catch (err) {
      console.error(`Master Workspace section failed: ${name}`, err);
      return err;
    }
  }

  function sectionFailureHtml(name, err) {
    return `<div class="empty-state">Unable to render ${escapeHtml(name)}. ${escapeHtml(err && err.message ? err.message : "Unexpected rendering error.")}</div>`;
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
      "marketing-content",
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
    ["discovery", "Discovered / evaluated"],
    ["qualification", "Qualified candidates"],
    ["owner_review", "Owner review (eligible)"],
    ["pending_review", "Pending research review"],
    ["research_rejected", "Rejected listings"],
    ["expired", "Expired / closed"],
    ["customer_relationship", "Actual customers"],
    ["proposal", "Proposals"],
  ];

  function chicagoTime(value) {
    if (!value) return "Unavailable";
    try {
      return new Date(value).toLocaleString("en-US", { timeZone: "America/Chicago" }) + " CT";
    } catch (_err) {
      return String(value);
    }
  }

  function renderWorkspace(data) {
    workspaceCache = data;
    const o = data.executive_overview || {};
    const health = ((data.agent_activity || {}).health) || {};
    const finance = data.financial_intelligence || {};
    const real = finance.real || {};
    const synth = finance.synthetic || {};
    const pending = finance.pending || {};
    const periodAvailable = ((finance.period_summaries || {}).available) === true;
    const sectionErrors = [];

    const markFail = (name, err, targetIds) => {
      sectionErrors.push(name);
      (targetIds || []).forEach((id) => {
        const node = $(id);
        if (node) node.innerHTML = sectionFailureHtml(name, err);
      });
    };

    const researchTotals = ((data.opportunity_research_history || {}).authoritative_totals) || {};
    let overviewErr = runSection("overview", () => {
    $("overview-metrics").innerHTML = [
      metric("Authorized revenue", money(real.authorized_total_usd ?? o.real_authorized_revenue_usd)),
      metric("Last-cycle evaluations", displayValue(o.raw_evaluations_last_cycle ?? researchTotals.raw_evaluations_last_cycle)),
      metric("Unique opportunities", displayValue(o.unique_opportunities ?? researchTotals.unique_opportunities)),
      metric("Verified eligible contracts", displayValue(o.verified_eligible_contracts ?? researchTotals.verified_eligible_contracts)),
      metric("Actual customers", displayValue(o.actual_customers ?? researchTotals.actual_customers ?? 0)),
      metric("Pending approvals", displayValue(o.pending_approvals ?? 0)),
      metric("Agents online", displayValue(o.agents_verified_online_count ?? 0)),
      metric("Emergency pause", o.emergency_paused ? `<span class="unavailable">Active</span>` : "Off"),
    ].join("");

    $("overview-charts").innerHTML = [
      barChart("Research outcomes", [
        { label: "Qualified", value: o.qualified_opportunities || researchTotals.unique_qualified || 0 },
        { label: "Rejected", value: o.rejected_opportunities || researchTotals.unique_rejected || 0 },
        { label: "Eligible cap", value: o.verified_eligible_contracts || researchTotals.verified_eligible_contracts || 0 },
      ]),
      barChart("Agent posture", [
        { label: "Online", value: (health.state_counts || {}).online || 0 },
        { label: "Disabled", value: (health.state_counts || {}).disabled || 0 },
        { label: "Offline", value: (health.state_counts || {}).offline || 0 },
      ]),
    ].join("");
    });
    if (overviewErr) markFail("overview", overviewErr, ["overview-metrics", "overview-charts"]);

    const master = data.master_intelligence || {};
    let masterErr = runSection("master", () => {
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
    });
    if (masterErr) markFail("master", masterErr, ["master-content"]);

    const agents = health.agents || [];
    let agentsErr = runSection("agents", () => {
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
          <p><strong>Last execution:</strong> ${escapeHtml(detail.last_execution_at_chicago || chicagoTime(detail.last_execution_at) || "No execution recorded yet")}</p>
          <p><strong>Next schedule:</strong> ${escapeHtml(formatScheduleHumanReadable(next))}</p>
          <p><strong>Completed execution runs:</strong> ${displayValue(detail.completed_assignments)} · <strong>Failed/interrupted:</strong> ${displayValue(detail.failed_or_interrupted_assignments)} · <strong>Skipped runs:</strong> ${displayValue(detail.skipped_assignments)}</p>
          ${detail.qualified_opportunities != null ? `<p><strong>Qualified opportunities (separate):</strong> ${displayValue(detail.qualified_opportunities)} · <strong>Rejected listings (separate):</strong> ${displayValue(detail.rejected_listings)}</p>` : ""}
          <p><strong>Sources contacted:</strong> ${escapeHtml((detail.sources_actually_contacted || detail.sources_researched || []).join(", ") || detail.sources_note || "None recorded")}</p>
          <p><strong>Required owner actions:</strong></p>
          ${(detail.required_owner_actions || []).length
            ? `<ul class="plain-list list-stack">${(detail.required_owner_actions || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("")}</ul>`
            : emptyState("No owner action required right now.")}
          ${windows.length ? `<p class="hint">Recent execution windows</p><ul class="plain-list list-stack">${windows.map((w) => `<li>${escapeHtml(w.assignment_label || w.window_key || "window")}: ${escapeHtml(w.classified || w.status || "unknown")} · ${escapeHtml(w.created_at_chicago || chicagoTime(w.created_at) || "")}</li>`).join("")}</ul>` : ""}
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
    });
    if (agentsErr) markFail("agents", agentsErr, ["health-list", "agent-dashboards"]);

    let customersErr = runSection("customers", () => {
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
    });
    if (customersErr) markFail("customers", customersErr, ["customers-content"]);

    let researchErr = runSection("opportunity-research", () => {
    const research = data.opportunity_research_history || {};
    const filters = research.filters || {};
    const totals = research.authoritative_totals || {};
    const pagination = research.pagination || {};
    const lastCycle = research.last_cycle_raw || {};
    $("opportunity-research").innerHTML = `
      <div class="card">
        <h3>Opportunity research history</h3>
        <p>${research.empty_explanation ? escapeHtml(research.empty_explanation) : escapeHtml(
          `Raw last-cycle evaluations: ${displayValue(totals.raw_evaluations_last_cycle ?? lastCycle.evaluated)} `
          + `(${displayValue(totals.raw_qualified_last_cycle ?? lastCycle.qualified)} qualified / `
          + `${displayValue(totals.raw_rejected_last_cycle ?? lastCycle.rejected)} rejected). `
          + `Unique opportunities after dedupe: ${displayValue(totals.unique_opportunities ?? research.total_evaluated)}. `
          + `Verified eligible contracts (cap ${displayValue(totals.daily_qualified_cap || 20)}): ${displayValue(totals.verified_eligible_contracts)}. `
          + `Actual customers: ${displayValue(totals.actual_customers || 0)}.`
        )}</p>
        <div class="metrics">
          ${metric("Qualified", displayValue(filters.qualified))}
          ${metric("Rejected", displayValue(filters.rejected))}
          ${metric("Pending review", displayValue(filters.pending_review))}
          ${metric("Expired", displayValue(filters.expired))}
        </div>
        <div class="research-controls" id="research-controls">
          <label>Search <input type="search" id="research-search" placeholder="Company, title, source" value="${escapeHtml(research.search || "")}" /></label>
          <label>Filter
            <select id="research-filter">
              ${["all","qualified","rejected","pending_review","expired"].map((key) => `<option value="${key}" ${(research.active_filter || "all") === key ? "selected" : ""}>${key.replace("_", " ")}</option>`).join("")}
            </select>
          </label>
          <label>Sort
            <select id="research-sort">
              <option value="qualified_first" ${(research.sort || "qualified_first") === "qualified_first" ? "selected" : ""}>Qualified first</option>
              <option value="score" ${research.sort === "score" ? "selected" : ""}>Fit score</option>
              <option value="newest" ${research.sort === "newest" ? "selected" : ""}>Newest</option>
              <option value="compensation" ${research.sort === "compensation" ? "selected" : ""}>Compensation</option>
            </select>
          </label>
          <button type="button" class="secondary" id="research-apply">Apply</button>
        </div>
        <div class="card-list" style="margin-top:0.75rem" id="research-items">
          ${((research.items || [])).map((row) => `
            <article class="card">
              <h3>${escapeHtml(row.company_or_organization || "Organization")}</h3>
              <p>${escapeHtml(row.opportunity_title || "Untitled")}</p>
              <p>Source: ${escapeHtml(row.source || "Unavailable")} · Status: ${escapeHtml(row.filter_status || "pending_review")}${row.verified_eligible_contract ? " · Verified eligible" : ""}</p>
              <p>Buyer: ${escapeHtml(row.buyer_kind || "unspecified")} · Eligibility: ${escapeHtml(row.eligibility || "Evaluated")} · Score: ${displayValue(row.qualification_score)}</p>
              <p>Compensation: ${row.compensation_available ? money(row.compensation) : "Unavailable"}</p>
              <p>Deadline: ${row.deadline_available ? escapeHtml(row.deadline) : "Unavailable"}${row.publication_date ? ` · Published: ${escapeHtml(row.publication_date)}` : ""}</p>
              <p>Official link: ${row.source_url_available && row.source_url ? `<a href="${escapeHtml(row.source_url)}" target="_blank" rel="noopener noreferrer">Open source</a>` : "Unavailable"}</p>
              <p>Reason: ${escapeHtml(row.qualification_or_rejection_reason || "Evaluated")}</p>
              <p>Next: ${escapeHtml(row.recommended_next_action || "Monitor")}</p>
              <p class="hint">${escapeHtml(row.evaluated_at_chicago || chicagoTime(row.evaluated_at) || "")}</p>
            </article>`).join("") || emptyState("No evaluated opportunities yet.")}
        </div>
        <p class="hint">Page ${displayValue(pagination.page || 1)} of ${displayValue(pagination.total_pages || 1)} · Showing ${displayValue(research.returned)} of ${displayValue(pagination.total_matching ?? research.total_matching ?? research.total_evaluated)}</p>
        <div class="research-pager">
          <button type="button" class="secondary" id="research-prev" ${(pagination.page || 1) <= 1 ? "disabled" : ""}>Previous</button>
          <button type="button" class="secondary" id="research-next" ${(pagination.page || 1) >= (pagination.total_pages || 1) ? "disabled" : ""}>Next</button>
        </div>
      </div>`;
    bindResearchControls(data);
    $("mailbox-diagnostics").textContent = JSON.stringify({
      executive_summary: (data.mailbox_operations || {}).executive_summary,
      configured: (data.mailbox_operations || {}).configured,
      provider_ready: (data.mailbox_operations || {}).provider_ready,
      address_masked: (data.mailbox_operations || {}).address_masked,
      activation_preparation: (data.mailbox_operations || {}).activation_preparation,
      authorized_send: (data.mailbox_operations || {}).authorized_send,
      authorized_inbox: (data.mailbox_operations || {}).authorized_inbox,
      healthcare_gmail_overlap_risk: (data.mailbox_operations || {}).healthcare_gmail_overlap_risk,
      authorization_required_for_activation: (data.mailbox_operations || {}).authorization_required_for_activation,
      live_email: false,
      external_send: false,
    }, null, 2);
    });
    if (researchErr) markFail("opportunity-research", researchErr, ["opportunity-research", "mailbox-diagnostics"]);

    let pipelineErr = runSection("pipeline", () => {
    const funnel = ((data.sales_pipeline || {}).commercial_review || {}).funnel
      || (data.sales_pipeline || {}).funnel
      || [];
    const counts = {};
    funnel.forEach((row) => { counts[row.stage] = row.count; });
    $("pipeline-visual").innerHTML = PIPELINE_LABELS.map(([key, label]) => {
      const count = counts[key] ?? 0;
      return `<div class="pipe-stage"><div class="count">${escapeHtml(count)}</div><div class="label">${escapeHtml(label)}</div></div>`;
    }).join("");
    $("pipeline-metrics").innerHTML = [
      metric("Owner-review candidates", displayValue(((data.sales_pipeline || {}).active_opportunities) || counts.owner_review || 0)),
      metric("Implies customers", (data.sales_pipeline || {}).implies_customer_acquisition ? "Yes" : "No"),
      metric("Implies awards", (data.sales_pipeline || {}).implies_contract_award ? "Yes" : "No"),
    ].join("");
    });
    if (pipelineErr) markFail("pipeline", pipelineErr, ["pipeline-visual", "pipeline-metrics"]);

    let contractsErr = runSection("contracts", () => {
    const contracts = data.contracts_and_proposals || data.contracts_and_deliveries || [];
    const actualContracts = contracts.filter((c) => c.record_kind !== "simulated");
    const simulatedContracts = contracts.filter((c) => c.record_kind === "simulated");
    const cex = data.contract_execution_intelligence || {};
    const cexCandidates = cex.candidates || [];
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
    const renderCex = (row) => `
      <article class="card">
        <h3>${escapeHtml(row.title || "Contract preparation package")}</h3>
        <p>Demonstration only — not a client project or historical reference.</p>
        <p>Capability score (raw components): ${displayValue(row.capability_score_before)} → ${displayValue(row.capability_score_after)} / 10 (threshold 8.5). Effective score while mandatory gates remain unmet: ${displayValue(row.capability_score_after_effective ?? row.capability_score_before_effective)} · Qualified: ${row.qualified ? "Yes" : "No"}</p>
        <p>Tender status: ${escapeHtml(row.tender_preparation_status || "demonstration_only")}</p>
        <p>Delivery readiness: ${escapeHtml(row.delivery_readiness || "unavailable")}</p>
        <p>QA blocking: ${escapeHtml(((row.quality_control || {}).blocking_issues || []).join(", ") || "None listed")}</p>
        <p>Owner decisions: ${escapeHtml((row.required_owner_decisions || []).join("; ") || "None listed")}</p>
        <p>Artifacts: ${(row.artifacts || []).length ? (row.artifacts || []).slice(0, 8).map((a) => `<a href="${escapeHtml(a.download_path)}">${escapeHtml(a.name)}</a>`).join(" · ") : "None yet"}</p>
      </article>`;
    $("contracts-content").innerHTML = `
      <div class="card" style="margin-bottom:0.75rem">
        <h3>Contract Execution Intelligence</h3>
        <p>${escapeHtml(cex.executive_summary || "Contract preparation and demonstration packages.")}</p>
        <p class="hint">Live tender submission: off · Contract acceptance: off · Fabricated references: forbidden</p>
      </div>
      <div class="card-list">
        <h3 class="hint">Preparation candidates (${cexCandidates.length})</h3>
        ${cexCandidates.map(renderCex).join("") || emptyState("No contract preparation packages are available yet.")}
        <h3 class="hint">Actual proposals and contracts (${actualContracts.length})</h3>
        ${actualContracts.map(renderContract).join("") || emptyState("No actual contracts yet.")}
        <h3 class="hint">Simulated records (${simulatedContracts.length})</h3>
        ${simulatedContracts.map(renderContract).join("") || emptyState("No simulated contracts.")}
      </div>`;
    });
    if (contractsErr) markFail("contracts", contractsErr, ["contracts-content"]);

    let operationsErr = runSection("operations", () => {
    const ops = data.operations_and_deliveries || {};
    const opsSummary = ops.summary || {};
    const opsItems = ops.items || [];
    const cex = data.contract_execution_intelligence || {};
    const cexPlans = (cex.candidates || []).map((row) => `
      <article class="card">
        <h3>${escapeHtml(row.title || "Execution package")}</h3>
        <p>Workstreams and QA gates are packaged in the demonstration artifacts.</p>
        <p>Partner requirements: ${escapeHtml((row.professional_partner_requirements || []).join("; ") || "None listed")}</p>
        <p>Improvement assignments: ${escapeHtml((row.improvement_assignments || []).slice(0, 3).join("; ") || "None listed")}</p>
        <div class="meta"><span class="tag sim">demonstration</span></div>
      </article>`).join("");
    $("operations-content").innerHTML = `
      <div class="metrics">
        ${metric("Assigned work", displayValue(opsSummary.assigned_from_lifecycle ?? opsItems.length))}
        ${metric("Commercial readiness", opsSummary.tables_ready ? "Ready" : `<span class="unavailable">Unavailable</span>`)}
        ${metric("Autonomous execution", opsSummary.execution_disabled === false ? "Enabled" : "Disabled")}
        ${metric("Completed deliverables", displayValue(opsItems.filter((i) => String(i.stage || "").includes("complete") || String(i.stage || "").includes("closed")).length))}
        ${metric("Contract demos", displayValue((cex.candidates || []).length))}
      </div>
      <div class="card-list" style="margin-top:0.75rem">
        <h3 class="hint">Contract execution decomposition (demonstration)</h3>
        ${cexPlans || emptyState("No demonstration execution packages yet.")}
        ${opsItems.length ? opsItems.map((item) => `
          <article class="card">
            <h3>Delivery item</h3>
            <p>Progress: ${escapeHtml(item.stage || "in progress")}</p>
            <p>Deadline: Unavailable</p>
            <div class="meta"><span class="tag ${item.is_synthetic ? "sim" : "actual"}">${item.is_synthetic ? "simulated" : "actual"}</span></div>
          </article>`).join("") : emptyState("No assigned delivery work is visible for this account yet.")}
      </div>
      <details class="diagnostics"><summary>Technical diagnostics</summary>
        <p class="hint">Synthetic fulfillment flag: ${opsSummary.synthetic_fulfillment_enabled ? "on" : "off"}. Advisory only: ${opsSummary.advisory_only ? "yes" : "no"}. Live tender submission remains off.</p>
      </details>
    `;
    });
    if (operationsErr) markFail("operations", operationsErr, ["operations-content"]);

    let financeErr = runSection("finance", () => {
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
          ${metric("Pending unconfirmed WR", money(pending.total_usd))}
          ${metric("Genuine pending", money(pending.genuine_pending_usd))}
          ${metric("Synthetic pending", money(pending.synthetic_pending_usd))}
          ${metric("Simulation lane", money(synth.actual_charge_usd))}
        </div>
        <p class="hint">${escapeHtml(pending.note || "Pending is Work & Revenue unconfirmed ledger activity, not Stripe charged revenue.")}</p>
        <p class="hint">Source: ${escapeHtml(pending.source || "unavailable")} · Type: ${escapeHtml(pending.transaction_type || "unavailable")} · Status: ${escapeHtml(pending.status || "unavailable")}</p>
      </div>`;
    $("finance-metrics").innerHTML = [
      metric("Period summaries", periodAvailable ? "Available" : `<span class="unavailable">Unavailable</span>`),
      metric("Outstanding invoices", money(null, false)),
      metric("Open proposals", displayValue(finance.open_proposals || pending.open_proposals || 0)),
      metric("Stripe live charges", finance.stripe_live_enabled ? "On" : "Off"),
    ].join("");
    });
    if (financeErr) markFail("finance", financeErr, ["finance-lanes", "finance-metrics"]);

    let productsErr = runSection("products", () => {
    const registry = ((data.product_management || {}).registry) || {};
    const products = registry.products || [];
    const dash = ((registry.intelligence || {}).executive_commercial_dashboard) || ((data.executive_overview || {}).commercial_dashboard) || {};
    const mrr = dash.mrr_target_progress || ((data.executive_overview || {}).mrr_target_progress) || {};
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
    const dashCards = `
      <div class="card">
        <h3>Executive commercial dashboard</h3>
        <p>Registered products: ${escapeHtml(String(dash.total_registered_products ?? products.length))}</p>
        <p>Verified operational (incl. protected/partial): ${escapeHtml(String(dash.verified_operational_products ?? "unknown"))}</p>
        <p>Commercially listed surfaces: ${escapeHtml(String(dash.commercially_available_products ?? "unknown"))}</p>
        <p>Active commercial operation (evidence-based): ${escapeHtml(String(dash.active_commercial_operation_products ?? "unknown"))}</p>
        <p>Supervised: ${escapeHtml(String(dash.supervised_products ?? "unknown"))} · Autonomous-capable schedules: ${escapeHtml(String(dash.autonomous_products ?? "unknown"))}</p>
        <p>Requiring attention: ${escapeHtml(String(dash.products_requiring_attention ?? "unknown"))} · Preview/dev: ${escapeHtml(String(dash.preview_and_development_products ?? "unknown"))} · Protected: ${escapeHtml(String(dash.protected_production_products ?? "unknown"))}</p>
        <p>Genuine customers: ${escapeHtml(displayValue(((dash.genuine_customer_counts || {}).actual_customers)))}</p>
        <p>Verified authorized revenue: ${escapeHtml(money((dash.verified_recurring_revenue || {}).authorized_total_usd, (dash.verified_recurring_revenue || {}).authorized_total_usd != null))}</p>
        <p>$10,000 MRR target progress: ${mrr.progress_ratio == null ? "unavailable" : `${escapeHtml(String(Math.round((mrr.progress_ratio || 0) * 100)))}%`} · Remaining: ${escapeHtml(money(mrr.remaining_usd, mrr.remaining_usd != null))}</p>
        <p class="hint">${escapeHtml(mrr.note || "The $10,000 figure is a business objective, not earned revenue. Website accessibility is not functional readiness.")}</p>
      </div>`;
    $("products-content").innerHTML = `${dashCards}<div class="product-groups">${Object.entries(groups).map(([key, title]) => {
      const rows = byAudience[key] || [];
      return `<div><h3>${escapeHtml(title)}</h3>${rows.length ? `<div class="card-list">${rows.map((p) => `
        <article class="card">
          <h3>${escapeHtml(p.name || "AMICOR product")}</h3>
          <p>${escapeHtml(p.description || p.note || "AMICOR product surface")}</p>
          <p>Development status: ${escapeHtml(p.development_status || p.status || "unknown")}</p>
          <p>Functional health: ${escapeHtml(((p.functional_health || {}).status) || "unknown")}</p>
          <p>Availability: ${escapeHtml(p.connection_label || p.connection || "unknown")}</p>
          <p>CI integration: ${escapeHtml(((p.central_intelligence_integration || {}).status) || p.integration_completeness || "unknown")}</p>
          <p>Active commercial operation: ${p.active_commercial_operation ? "Yes" : "No"}</p>
          <p class="hint">${escapeHtml(p.commercial_operation_note || "")}</p>
          <p>Blockers: ${escapeHtml(((p.outstanding_blockers || []).join("; ")) || "none listed")}</p>
          <p>Next action: ${escapeHtml(p.recommended_next_action || "n/a")}</p>
          <p>Verified: ${escapeHtml(p.last_verification_timestamp || "n/a")}</p>
          <p>${(p.working_product_access_link || p.path) ? `<a href="${escapeHtml(p.working_product_access_link || p.path)}">Open ${escapeHtml(p.name || "product")}</a>` : "No public link"}</p>
        </article>`).join("")}</div>` : emptyState("No products in this category.")}</div>`;
    }).join("")}</div>`;
    });
    if (productsErr) markFail("products", productsErr, ["products-content"]);

    let marketingErr = runSection("marketing", () => {
    const mkt = data.marketing_and_customer_acquisition || {};
    const health = mkt.connector_health || {};
    const social = mkt.connected_social_accounts || [];
    const google = mkt.google_ecosystem || [];
    const leads = mkt.qualified_leads || {};
    const demand = mkt.market_demand_research || {};
    const calendar = mkt.content_calendars || {};
    const drive = mkt.google_drive_document_intelligence || {};
    const campaigns = mkt.campaign_tracking || {};
    const unavailable = (mkt.unavailable_metrics || []).map((item) => `<li>${escapeHtml(item)}: unavailable</li>`).join("");
    const setup = mkt.connection_setup || {};
    const setupCounts = setup.counts || {};
    const stateLabel = (row) => escapeHtml(row.connection_state_label || row.connection_state || row.status || "unknown");
    const socialCards = social.map((row) => `
      <article class="card">
        <h3>${escapeHtml(row.platform || "Platform")}</h3>
        <p>Connection state: <strong>${stateLabel(row)}</strong></p>
        <p>Detail status: ${escapeHtml(row.status || "unknown")}</p>
        <p>Credentials configured: ${row.credentials_configured ? "Yes" : "No"}</p>
        <p>Operational: ${row.operational && row.connection_state === "successfully_connected" ? "Yes" : "No"}</p>
        <p>Supported: ${escapeHtml((row.supported_actions || []).join(", ") || "none")}</p>
        <p class="hint">${escapeHtml(row.platform_restrictions || "")}</p>
      </article>`).join("");
    const googleCards = google.map((row) => `
      <article class="card">
        <h3>${escapeHtml(row.platform || "Google service")}</h3>
        <p>Connection state: <strong>${stateLabel(row)}</strong></p>
        <p>Detail status: ${escapeHtml(row.status || "unknown")}</p>
        <p>Potential charges: ${escapeHtml(row.potential_charges || "none_confirmed")}</p>
        <p class="hint">${escapeHtml(row.platform_restrictions || row.failure && row.failure.detail || "")}</p>
      </article>`).join("");
    const setupRules = (setup.secure_setup_rules || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
    const setupBoard = ["unconfigured", "authorized", "successfully_connected", "failed", "expired"].map((state) => {
      const rows = ((setup.by_state || {})[state] || []).map((row) =>
        `<li>${escapeHtml(row.platform || "Connector")} · ${escapeHtml(row.status || state)}</li>`
      ).join("");
      return `<article class="card"><h3>${escapeHtml(state.replaceAll("_", " "))}</h3><p>Count: ${escapeHtml(String(setupCounts[state] || 0))}</p><ul>${rows || "<li>None</li>"}</ul></article>`;
    }).join("");
    const leadRows = (leads.qualified_leads || []).slice(0, 8).map((row) => `
      <article class="card">
        <h3>${escapeHtml(row.company || "Organization")}</h3>
        <p>${escapeHtml(row.title || "Opportunity")}</p>
        <p>Buying signal: ${escapeHtml(row.buying_signal || "n/a")}</p>
        <p>Contact route: ${escapeHtml(row.contact_route || "official source only")}</p>
        <p>Auto-submit: off · Fabricated: no</p>
      </article>`).join("");
    const upcoming = (mkt.upcoming_campaigns || calendar.items || []).slice(0, 5).map((item) => `
      <li>${escapeHtml(item.date || "")} · ${escapeHtml(item.platform || "")} · ${escapeHtml(item.status || "prepared_draft_slot")} · publish unauthorized</li>`).join("");
    const ownerActions = (mkt.required_owner_actions || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
    const failures = (mkt.failures || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
    $("marketing-content").innerHTML = `
      <div class="card">
        <h3>Executive summary</h3>
        <p>${escapeHtml(mkt.executive_summary || "Marketing intelligence unavailable.")}</p>
        <p>Live tender / publish / email / charges: off · Contract threshold: ${escapeHtml(String(mkt.contract_qualification_threshold || 8.5))}/10</p>
        <p>Last sync: ${escapeHtml(((mkt.last_successful_synchronization || {}).window_key) || "none yet")}</p>
        <p>Next scheduled operation: ${escapeHtml(mkt.next_scheduled_operation || "unavailable")}</p>
        <p>Connector health: audited ${escapeHtml(String(health.audited_count || 0))}, hosted-ready ${escapeHtml(String(health.hosted_runtime_ready_count || 0))}, Metricool ${health.metricool_integrated ? "connected" : "not integrated"}</p>
        <p>Google Maps: disabled · Live send / publish / charges: off</p>
      </div>
      <h3 style="margin-top:1rem">Secure connection setup</h3>
      <div class="card">
        <p>States: unconfigured · authorized · successfully connected · failed · expired</p>
        <p class="hint">${escapeHtml(((mkt.owner_connection_controls || {}).connection_status_rule) || "successfully_connected requires authorized API retrieval.")}</p>
        <ul>${setupRules || "<li>Store secrets only in Render env or org-bound integrations.</li>"}</ul>
      </div>
      <div class="card-list">${setupBoard || emptyState("Connection setup board unavailable.")}</div>
      ${(() => {
        const controls = mkt.owner_connection_controls || {};
        const mc = controls.metricool || {};
        const gc = controls.google || {};
        const mcCreds = ((mc.exact_credentials || {}).required || []).map((c) => `<code>${escapeHtml(c)}</code>`).join(", ");
        const mcSteps = (mc.authorization_instructions || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
        const gcSteps = (gc.authorization_instructions || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
        return `
      <div class="card-list">
        <article class="card">
          <h3>Metricool owner controls</h3>
          <p>Required credentials: ${mcCreds || "METRICOOL_API_TOKEN, METRICOOL_USER_ID"}</p>
          <p>Auth header: <code>${escapeHtml((mc.exact_credentials || {}).auth_header || "X-Mc-Auth")}</code></p>
          <p>${escapeHtml(mc.subscription_limitation || "")}</p>
          <ol>${mcSteps || "<li>Configure Metricool Advanced/Custom API credentials in Render.</li>"}</ol>
          <p>Verify: <code>${escapeHtml(mc.verify_with || "POST /api/nova/central-intelligence/marketing-acquisition/sync")}</code></p>
        </article>
        <article class="card">
          <h3>Google owner controls</h3>
          <p>OAuth app: ${escapeHtml(((gc.oauth_app_credentials || []).join(", ")) || "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET")}</p>
          <p>Org binding: <code>${escapeHtml(gc.org_binding_env || "NOVA_CI_GOOGLE_BOUND_ORG_ID")}</code></p>
          <p>Business mailbox: <code>${escapeHtml(((gc.business_mailbox_env || []).join(" / ")) || "NOVA_GROWTH_AUTHORIZED_EMAIL")}</code></p>
          <p>Authorized redirect URI: <code>${escapeHtml(gc.authorized_redirect_uri || ((mkt.google_oauth || {}).authorized_redirect_uri) || "https://nova-growth-validation-490.onrender.com/api/ecosystem/oauth/callback")}</code></p>
          <p>Maps: disabled</p>
          <ol>${gcSteps || "<li>Authorize business Google account with minimum scopes.</li>"}</ol>
          <p>Verify: <code>${escapeHtml(gc.verify_with || "POST /api/nova/central-intelligence/marketing-acquisition/sync")}</code></p>
        </article>
      </div>`;
      })()}
      ${(() => {
        const go = mkt.google_oauth || {};
        const st = go.status || {};
        const pub = go.publishing || {};
        const creds = go.credential_presence || {};
        const connected = !!(st.connected);
        return `
      <div class="card" id="google-oauth-controls">
        <h3>Connect Google account</h3>
        <p>Minimum read-only scopes for Gmail, Drive, Calendar, Analytics, and Search Console. No send, publish, write, or Maps.</p>
        <p>Status: <strong>${connected ? "authorized / connected" : "not connected"}</strong>
          · Client ID present: ${creds.GOOGLE_CLIENT_ID ? "yes" : "no"}
          · Client secret present: ${creds.GOOGLE_CLIENT_SECRET ? "yes" : "no"}
          · Org bind present: ${creds.NOVA_CI_GOOGLE_BOUND_ORG_ID ? "yes" : "no"}</p>
        <p>Google publishing mode: <strong>${escapeHtml(pub.publishing_status || "testing")}</strong>
          · Permanent autonomous operation: ${pub.permanent_autonomous_operation ? "yes" : "no (Testing refresh tokens expire in ~7 days)"}</p>
        <p class="hint">${escapeHtml(pub.refresh_token_lifetime || "")}</p>
        <p>Redirect URI registered in Google Cloud must be exactly:<br/><code>${escapeHtml(go.authorized_redirect_uri || "https://nova-growth-validation-490.onrender.com/api/ecosystem/oauth/callback")}</code></p>
        <div style="display:flex;gap:0.75rem;flex-wrap:wrap;margin-top:0.75rem">
          <button type="button" class="btn" id="btn-google-connect">${connected ? "Re-authorize Google" : "Connect Google account"}</button>
          <button type="button" class="btn" id="btn-google-disconnect" ${connected ? "" : "disabled"}>Disconnect Google</button>
          <button type="button" class="btn" id="btn-google-sync">Verify with marketing sync</button>
        </div>
        <p class="hint" id="google-oauth-msg" style="margin-top:0.75rem"></p>
      </div>`;
      })()}
      <h3 style="margin-top:1rem">Connected social accounts</h3>
      <div class="card-list">${socialCards || emptyState("No social connectors are hosted-ready. Content preparation remains available in Creative Studio.")}</div>
      <h3 style="margin-top:1rem">Google business ecosystem</h3>
      <div class="card-list">${googleCards || emptyState("Google ecosystem audit unavailable.")}</div>
      <h3 style="margin-top:1rem">Market demand and qualified leads</h3>
      <div class="card">
        <p>Last-cycle evaluations: ${escapeHtml(displayValue(demand.raw_evaluations_last_cycle))}</p>
        <p>Unique opportunities: ${escapeHtml(displayValue(demand.unique_opportunities))}</p>
        <p>Verified eligible contracts: ${escapeHtml(displayValue(demand.verified_eligible_contracts))}</p>
        <p>Actual customers: ${escapeHtml(displayValue(demand.actual_customers || 0))}</p>
        <p>Qualified leads matched: ${escapeHtml(String(leads.qualified_lead_count || 0))} (deduplicated research evidence only)</p>
      </div>
      <div class="card-list">${leadRows || emptyState("No verified eligible leads to display.")}</div>
      <h3 style="margin-top:1rem">Content calendar and campaigns</h3>
      <div class="card">
        <p>Creative Studio: <a href="/nova/creative">Open asset generation</a> · Publishing: ${mkt.authorized_scheduled_publishing ? "authorized" : "blocked"}</p>
        <ul>${upcoming || "<li>No prepared calendar slots.</li>"}</ul>
        <p>Published content: ${(mkt.published_content || []).length} · Engagement analysis: ${campaigns.engagement_analysis && campaigns.engagement_analysis.available ? "available" : "unavailable"}</p>
      </div>
      <h3 style="margin-top:1rem">Website attribution and revenue by source</h3>
      <div class="card">
        <ul>${unavailable || "<li>No unavailable metrics listed.</li>"}</ul>
        <p class="hint">Unavailable figures are not shown as zero success. Synthetic metrics are never presented as genuine commercial results.</p>
      </div>
      <h3 style="margin-top:1rem">Google Drive document intelligence</h3>
      <div class="card">
        <p>API connected: ${drive.api_connected ? "Yes" : "No"} · Import enabled: ${drive.import_enabled ? "Yes" : "No"}</p>
        <p>Categories ready: ${escapeHtml(String(((drive.categories || []).length) || 0))} · Personal/healthcare imports forbidden</p>
      </div>
      <h3 style="margin-top:1rem">Failures and required owner actions</h3>
      <div class="card">
        <ul>${failures || "<li>No absent-platform failures listed.</li>"}</ul>
        <ul>${ownerActions || "<li>No owner actions queued.</li>"}</ul>
        <p class="hint">Operating costs introduced by this release: $0. Paid connectors stay off until approved.</p>
      </div>`;
      const oauthMsg = $("google-oauth-msg");
      const setOAuthMsg = (text) => { if (oauthMsg) oauthMsg.textContent = text || ""; };
      const connectBtn = $("btn-google-connect");
      if (connectBtn) {
        connectBtn.addEventListener("click", async () => {
          try {
            setOAuthMsg("Starting Google authorization…");
            const started = await api("POST", "/api/nova/central-intelligence/google-oauth/start", {
              connectors: ["gmail", "drive", "calendar", "ga4", "search_console"],
            });
            if (!started.ok) {
              setOAuthMsg(started.error || "Google OAuth could not start. Confirm client credentials on Render.");
              return;
            }
            if (started.authorization_url) {
              setOAuthMsg("Redirecting to Google…");
              window.location.assign(started.authorization_url);
              return;
            }
            setOAuthMsg("Authorization URL missing.");
          } catch (err) {
            setOAuthMsg(err && err.message ? err.message : "Connect Google failed.");
          }
        });
      }
      const disconnectBtn = $("btn-google-disconnect");
      if (disconnectBtn) {
        disconnectBtn.addEventListener("click", async () => {
          try {
            setOAuthMsg("Disconnecting Google…");
            const res = await api("POST", "/api/nova/central-intelligence/google-oauth/disconnect", {});
            setOAuthMsg(res.ok ? `Disconnected (${res.revoked_records || 0} record(s) cleared). Refresh workspace.` : (res.error || "Disconnect failed."));
          } catch (err) {
            setOAuthMsg(err && err.message ? err.message : "Disconnect failed.");
          }
        });
      }
      const syncBtn = $("btn-google-sync");
      if (syncBtn) {
        syncBtn.addEventListener("click", async () => {
          try {
            setOAuthMsg("Running marketing sync…");
            const res = await api("POST", "/api/nova/central-intelligence/marketing-acquisition/sync", {});
            setOAuthMsg(`Sync ${res.sync_status || res.status || "done"}. Live email/charge/publish remain off.`);
          } catch (err) {
            setOAuthMsg(err && err.message ? err.message : "Sync failed.");
          }
        });
      }
    });
    if (marketingErr) markFail("marketing", marketingErr, ["marketing-content"]);

    let approvalsErr = runSection("approvals", () => {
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
    });
    if (approvalsErr) markFail("approvals", approvalsErr, ["approvals-list"]);

    let securityErr = runSection("security", () => {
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
    });
    if (securityErr) markFail("security", securityErr, ["security-content"]);

    let reportsErr = runSection("reports", () => {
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
        <p>Period: ${escapeHtml(item.period_key || "Unavailable")} · ${escapeHtml(item.generated_at_local || auto.generated_at_local || "Local time unavailable")}</p>
        <p>Sources contacted: ${escapeHtml((item.sources_contacted || []).join(", ") || "None recorded")}</p>
        <p>${escapeHtml(item.summary || "No summary available.")}</p>
      </article>`;
    };
    $("reports-content").innerHTML = `
      <div class="card">
        <h3>Latest business report</h3>
        <p>Generated: ${generated ? chicagoTime(generated.toISOString()) : "Unavailable"}</p>
        <p>Completed Growth runs: ${displayValue(((report.completed_work || {}).count))}</p>
        <p>Unique opportunities: ${displayValue((((data.opportunity_research_history || {}).authoritative_totals) || {}).unique_opportunities)}</p>
        <p>Qualified / rejected: ${displayValue((((data.opportunity_research_history || {}).filters) || {}).qualified)} / ${displayValue((((data.opportunity_research_history || {}).filters) || {}).rejected)}</p>
        <p>Financial activity: authorized ${money(real.authorized_total_usd)} · pending unconfirmed ${money(pending.total_usd)}</p>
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
    });
    if (reportsErr) markFail("reports", reportsErr, ["reports-content"]);

    let settingsErr = runSection("settings", () => {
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
    });
    if (settingsErr) markFail("settings", settingsErr, ["settings-content"]);

    $("status-badges").innerHTML = [
      `<span class="badge on">Private read-only</span>`,
      `<span class="badge ${o.emergency_paused ? "danger" : "on"}">Pause ${o.emergency_paused ? "active" : "off"}</span>`,
      `<span class="badge on">Agents online ${o.agents_verified_online_count ?? 0}</span>`,
      `<span class="badge on">Live email off</span>`,
      `<span class="badge on">Charges off</span>`,
    ].join("");

    if ($("assistant-out") && token() && !$("assistant-out").textContent) {
      $("assistant-out").textContent = "Loading Conversational Nova welcome...";
    }
    return sectionErrors;
  }

  async function loadAssistantWelcome() {
    if (!token() || !$("assistant-out")) return;
    try {
      const result = await api("POST", "/api/nova/central-intelligence/assistant", { message: "" });
      const missing = (result.missing_information || []).join(", ");
      const actions = (result.recommended_actions || []).join("; ");
      $("assistant-out").textContent = [
        result.answer,
        actions ? `Next actions: ${actions}` : "",
        missing ? `Unavailable: ${missing}` : "",
      ].filter(Boolean).join("\n\n");
      if ($("assistant-input")) $("assistant-input").value = "";
    } catch (err) {
      if (err && err.isAuthError) throw err;
      $("assistant-out").textContent = (
        "Welcome. You are signed in to the Master Workspace. Ask about research totals, agents, revenue, reports, or mailbox readiness."
      );
      console.error("Conversational Nova welcome failed", err);
    }
  }

  function bindResearchControls(data) {
    const research = (data && data.opportunity_research_history) || {};
    const pagination = research.pagination || {};
    researchQuery = {
      status: research.active_filter || researchQuery.status || "all",
      search: research.search || "",
      sort: research.sort || "qualified_first",
      page: pagination.page || 1,
      page_size: pagination.page_size || 20,
    };
    const apply = async (page) => {
      researchQuery = {
        status: ($("research-filter") && $("research-filter").value) || "all",
        search: ($("research-search") && $("research-search").value.trim()) || "",
        sort: ($("research-sort") && $("research-sort").value) || "qualified_first",
        page: page || 1,
        page_size: researchQuery.page_size || 20,
      };
      await refresh();
    };
    if ($("research-apply")) $("research-apply").onclick = () => apply(1);
    if ($("research-prev")) $("research-prev").onclick = () => apply(Math.max(1, (pagination.page || 1) - 1));
    if ($("research-next")) $("research-next").onclick = () => apply((pagination.page || 1) + 1);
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
      const params = new URLSearchParams({
        research_status: researchQuery.status || "all",
        research_search: researchQuery.search || "",
        research_sort: researchQuery.sort || "qualified_first",
        research_page: String(researchQuery.page || 1),
        research_page_size: String(researchQuery.page_size || 20),
      });
      const data = await api("GET", `/api/nova/central-intelligence/workspace?${params.toString()}`);
      const claims = parseJwt(token()) || {};
      showSignedIn({
        email: claims.email || claims.sub || "Executive account",
        role: claims.role || "admin",
        organization_id: data.organization_id || claims.organization_id,
        exp: claims.exp,
      });
      try {
        const sectionErrors = renderWorkspace(data) || [];
        if (sectionErrors.length) {
          setBanner(`Workspace loaded with section issues: ${sectionErrors.join(", ")}. Other sections remain available.`, "warn");
        } else {
          setBanner("Master Workspace loaded. Sensitive records stay on this private executive session.", "ok");
        }
      } catch (renderErr) {
        // Keep the authenticated executive session visible; do not treat render faults as sign-in failures.
        setBanner(`Workspace rendering issue: ${renderErr.message || renderErr}`, "err");
        console.error("Master Workspace rendering issue", renderErr);
      }
      try {
        await loadAssistantWelcome();
      } catch (welcomeErr) {
        if (welcomeErr && welcomeErr.isAuthError) throw welcomeErr;
        console.error("Welcome load failed", welcomeErr);
      }
      history.replaceState({}, "", "/nova/central-intelligence");
    } catch (err) {
      if (err && err.isAuthError) {
        handleUnauthorized(err.message);
        return;
      }
      // Authenticated session remains; show a load/render error only.
      if (token()) {
        const claims = parseJwt(token()) || {};
        showSignedIn({
          email: claims.email || claims.sub || "Executive account",
          role: claims.role || "admin",
          organization_id: claims.organization_id,
          exp: claims.exp,
        });
        setBanner(err.message || String(err), "err");
        return;
      }
      setBanner(err.message || String(err), "err");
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
      $("assistant-input").value = "";
    } catch (err) {
      if (err && err.isAuthError) {
        handleUnauthorized(err.message);
        return;
      }
      $("assistant-out").textContent = err.message || String(err);
    }
  });

  if (token()) refresh();
})();
