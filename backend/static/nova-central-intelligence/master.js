(() => {
  const tokenKey = "nova_ci_token";
  const $ = (id) => document.getElementById(id);
  const banner = $("banner");

  function setBanner(text, kind) {
    banner.textContent = text;
    banner.className = kind || "";
  }

  function token() {
    return localStorage.getItem(tokenKey) || "";
  }

  function authHeaders(extra) {
    const t = token();
    const headers = { "Content-Type": "application/json", ...(extra || {}) };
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
    if (!res.ok) {
      const detail = data.detail || data.message || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function metric(label, value) {
    const display = value === null || value === undefined || value === "" ? "unavailable" : value;
    return `<div class="metric"><div class="label">${label}</div><div class="value">${display}</div></div>`;
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function wireNav(container) {
    container.querySelectorAll("button[data-section]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("button[data-section]").forEach((b) => b.setAttribute("aria-current", "false"));
        document.querySelectorAll(`button[data-section="${btn.getAttribute("data-section")}"]`)
          .forEach((b) => b.setAttribute("aria-current", "true"));
        const id = btn.getAttribute("data-section");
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

  function renderWorkspace(data) {
    const o = data.executive_overview || {};
    $("overview-metrics").innerHTML = [
      metric("Verified online", o.agents_verified_online_count ?? 0),
      metric("Prospects", o.growth_prospects ?? 0),
      metric("Simulated", o.synthetic_prospects ?? 0),
      metric("Actual", o.actual_prospects ?? 0),
      metric("WR opportunities", o.work_revenue_opportunities ?? "unavailable"),
      metric("Pending approvals", o.pending_approvals ?? 0),
      metric("Emergency pause", o.emergency_paused ? "ON" : "OFF"),
      metric("Real revenue $", o.real_authorized_revenue_usd ?? 0),
      metric("Synthetic $", o.synthetic_revenue_usd ?? 0),
      metric("Dashboard", data.dashboard_mode || "read_only"),
    ].join("");

    $("master-json").textContent = JSON.stringify(data.master_intelligence || {}, null, 2);

    const agents = (((data.agent_activity || {}).health || {}).agents) || [];
    $("health-list").innerHTML = agents.map((agent) => `
      <div class="health-item">
        <div>
          <strong>${escapeHtml(agent.id)}</strong>
          <div class="hint">${escapeHtml(agent.state || agent.status || "")}</div>
        </div>
        <div class="${agent.state === "online" ? "state-ok" : "state-off"}">${escapeHtml(agent.state || (agent.verified ? "verified" : "not verified"))}</div>
      </div>`).join("") || `<p class="hint">No health data.</p>`;
    $("agents-json").textContent = JSON.stringify(data.agent_activity || {}, null, 2);

    const finance = data.financial_intelligence || {};
    const real = finance.real || {};
    const synth = finance.synthetic || {};
    const pending = finance.pending || {};
    $("finance-lanes").innerHTML = `
      <div class="lane">
        <h3>Actual (authorized read-only)</h3>
        <div class="metrics">
          ${metric("Authorized total", `$${real.authorized_total_usd ?? 0}`)}
          ${metric("Growth paid live", `$${(real.growth_subscriptions || {}).livemode_paid_usd ?? 0}`)}
          ${metric("WR confirmed", `$${(real.work_revenue_entries || {}).owner_confirmed_usd ?? 0}`)}
        </div>
      </div>
      <div class="lane">
        <h3>Pending / Synthetic</h3>
        <div class="metrics">
          ${metric("Pending WR", `$${pending.total_usd ?? 0}`)}
          ${metric("Synthetic $", `$${synth.actual_charge_usd ?? 0}`)}
          ${metric("Customer charged", synth.customer_charged ? "Yes" : "No")}
        </div>
      </div>`;
    $("finance-metrics").innerHTML = [
      metric("Lanes separated", finance.lanes_separated ? "Yes" : "No"),
      metric("Stripe live", finance.stripe_live_enabled ? "ON" : "OFF"),
      metric("Open proposals", finance.open_proposals ?? 0),
      metric("Period rollups", ((finance.period_summaries || {}).available) ? "Yes" : "unavailable"),
    ].join("");
    $("finance-json").textContent = JSON.stringify(finance, null, 2);

    const products = (((data.product_management || {}).registry || {}).products) || [];
    $("products-body").innerHTML = products.map((p) => `
      <tr>
        <td>${escapeHtml(p.name || p.id)}</td>
        <td>${escapeHtml(p.family || "")}</td>
        <td>${escapeHtml(p.connection || p.status || "")}</td>
        <td class="mono">${escapeHtml(p.path || "")}</td>
      </tr>`).join("") || `<tr><td colspan="4">No products registered.</td></tr>`;
    $("products-json").textContent = JSON.stringify({
      registry: (data.product_management || {}).registry || {},
      connection_matrix: (data.product_management || {}).connection_matrix || [],
    }, null, 2);

    $("security-json").textContent = JSON.stringify(data.security_and_emergency || {}, null, 2);
    $("operations-json").textContent = JSON.stringify(data.operations_and_deliveries || {}, null, 2);
    $("reports-json").textContent = JSON.stringify(data.reports_and_analytics || {}, null, 2);
    $("settings-json").textContent = JSON.stringify(data.system_settings || {}, null, 2);

    const pipeline = data.sales_pipeline || {};
    $("pipeline-metrics").innerHTML = (pipeline.funnel || []).map((row) => metric(row.stage, row.count)).join("")
      || metric("Pipeline", pipeline.available ? "empty" : "unavailable");
    $("pipeline-json").textContent = JSON.stringify(data.opportunity_lifecycle || pipeline, null, 2);

    const rows = (data.customers_and_opportunities || []).map((row) => `
      <tr>
        <td><span class="tag ${row.is_synthetic ? "sim" : "actual"}">${row.record_kind}</span></td>
        <td>${escapeHtml(row.company_name || "")}</td>
        <td>${escapeHtml(row.title || "")}</td>
        <td>${escapeHtml(row.status || "")}</td>
        <td class="mono">${escapeHtml((row.opportunity_id || "").slice(0, 16))}…</td>
      </tr>`).join("") || `<tr><td colspan="5">No opportunities in this tenant yet.</td></tr>`;
    $("opportunities-body").innerHTML = rows;

    const contracts = (data.contracts_and_proposals || data.contracts_and_deliveries || []).map((row) => `
      <tr>
        <td class="mono">${escapeHtml(row.proposal_id || "")}</td>
        <td>${escapeHtml(row.handoff_status || "")}</td>
        <td>${row.price_approved ? "Yes" : "No"}</td>
        <td>${row.charge ? "Yes" : "No"}</td>
      </tr>`).join("") || `<tr><td colspan="4">No contracts yet.</td></tr>`;
    $("contracts-body").innerHTML = contracts;

    const approvalCenter = data.approval_center || {};
    const pendingApprovals = approvalCenter.pending || [];
    const durable = approvalCenter.durable_owner_approvals || [];
    $("approvals-list").innerHTML = `
      <p class="hint">Proposal approvals: ${pendingApprovals.length}. Durable owner approvals: ${durable.length}.</p>
      ${pendingApprovals.length ? `<ul>${pendingApprovals.map((p) => `<li class="mono">${escapeHtml(p.kind)} · ${escapeHtml(p.id)} · prospect ${escapeHtml(p.prospect_id)}</li>`).join("")}</ul>` : ""}
      ${durable.length ? `<ul>${durable.map((p) => `<li class="mono">${escapeHtml(p.approval_id)} · ${escapeHtml(p.status)} · prospect ${escapeHtml(p.prospect_id)}</li>`).join("")}</ul>` : `<p class="hint">No durable owner approvals yet.</p>`}
    `;

    $("status-badges").innerHTML = [
      `<span class="badge on">Issue #542</span>`,
      `<span class="badge">#593 deferred</span>`,
      `<span class="badge on">Read-only dashboard</span>`,
      `<span class="badge ${o.emergency_paused ? "danger" : "on"}">Pause ${o.emergency_paused ? "ON" : "OFF"}</span>`,
      `<span class="badge on">Online agents ${o.agents_verified_online_count ?? 0}</span>`,
      `<span class="badge on">JWT owner identity</span>`,
      `<span class="badge on">Live email OFF</span>`,
      `<span class="badge on">Charges OFF</span>`,
    ].join("");
  }

  async function refresh() {
    if (!token()) {
      setBanner("Sign in as the AMICOR owner to load tenant-scoped, read-only workspace state.", "warn");
      return;
    }
    try {
      const data = await api("GET", "/api/nova/central-intelligence/workspace");
      renderWorkspace(data);
      setBanner(`Read-only workspace loaded for ${data.organization_id}. Simulated and actual records are labeled.`, "ok");
    } catch (err) {
      setBanner(err.message || String(err), "err");
    }
  }

  buildMobileNav();

  $("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const body = {
        email: $("login-email").value.trim(),
        password: $("login-password").value,
      };
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Login failed");
      const access = data.access_token || data.token;
      if (!access) throw new Error("No access token returned");
      localStorage.setItem(tokenKey, access);
      $("login-password").value = "";
      await refresh();
    } catch (err) {
      setBanner(err.message || String(err), "err");
    }
  });

  $("sign-out").addEventListener("click", () => {
    localStorage.removeItem(tokenKey);
    setBanner("Signed out.", "warn");
  });
  $("refresh-btn").addEventListener("click", refresh);

  $("grant-approval").addEventListener("click", async () => {
    const prospectId = $("fulfill-prospect").value.trim();
    if (!prospectId) {
      setBanner("Enter a synthetic prospect id first.", "warn");
      return;
    }
    try {
      const result = await api("POST", "/api/nova/central-intelligence/approvals", {
        prospect_id: prospectId,
        purpose: "synthetic_fulfillment",
      });
      $("fulfillment-out").textContent = JSON.stringify(result, null, 2);
      setBanner(`Durable owner approval granted: ${result.approval_id}`, "ok");
      await refresh();
    } catch (err) {
      setBanner(err.message || String(err), "err");
    }
  });

  $("connect-fulfillment").addEventListener("click", async () => {
    const prospectId = $("fulfill-prospect").value.trim();
    if (!prospectId) {
      setBanner("Enter a synthetic prospect id first.", "warn");
      return;
    }
    try {
      const result = await api(
        "POST",
        "/api/nova/central-intelligence/fulfillment/connect",
        { prospect_id: prospectId, owner_approved: true },
      );
      $("fulfillment-out").textContent = JSON.stringify(result, null, 2);
      setBanner(
        result.status === "connected" || result.status === "restart_recovered"
          ? `Fulfillment ${result.status}.`
          : `Status: ${result.status}`,
        (result.status === "connected" || result.status === "restart_recovered") ? "ok" : "warn",
      );
      await refresh();
    } catch (err) {
      setBanner(err.message || String(err), "err");
    }
  });

  $("assistant-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const message = $("assistant-input").value.trim();
      const result = await api("POST", "/api/nova/central-intelligence/assistant", { message });
      const missing = (result.missing_information || []).join(", ") || "none";
      $("assistant-out").textContent = `${result.answer}\n\nSources: ${(result.sources || []).join(", ")}\nMissing: ${missing}\nTrust: ${result.trust_label}`;
    } catch (err) {
      $("assistant-out").textContent = err.message || String(err);
    }
  });

  if (token()) refresh();
})();
