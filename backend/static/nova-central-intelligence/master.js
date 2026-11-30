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

  function authHeaders() {
    const t = token();
    return t ? { Authorization: `Bearer ${t}`, "Content-Type": "application/json" } : { "Content-Type": "application/json" };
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
    return `<div class="metric"><div class="label">${label}</div><div class="value">${value}</div></div>`;
  }

  function renderWorkspace(data) {
    const o = data.executive_overview || {};
    $("overview-metrics").innerHTML = [
      metric("Agents", (o.agents_online || []).length),
      metric("Prospects", o.growth_prospects ?? 0),
      metric("Simulated", o.synthetic_prospects ?? 0),
      metric("Actual", o.actual_prospects ?? 0),
      metric("WR opportunities", o.work_revenue_opportunities ?? 0),
      metric("Pending approvals", o.pending_approvals ?? 0),
      metric("Emergency pause", o.emergency_paused ? "ON" : "OFF"),
      metric("Ops ready", o.ops_tables_ready ? "Yes" : "No"),
    ].join("");

    $("agents-json").textContent = JSON.stringify(data.agent_activity || {}, null, 2);
    $("products-json").textContent = JSON.stringify(data.product_management || {}, null, 2);
    $("security-json").textContent = JSON.stringify(data.security_and_emergency || {}, null, 2);

    const fin = data.financial_intelligence || {};
    $("finance-metrics").innerHTML = [
      metric("Expected charge", `$${fin.expected_charge_usd ?? 0}`),
      metric("Actual charge", `$${fin.actual_charge_usd ?? 0}`),
      metric("Reconciled", fin.reconciled ? "Yes" : "No"),
      metric("Customer charged", fin.customer_charged ? "Yes" : "No"),
      metric("Stripe live", fin.stripe_live ? "ON" : "OFF"),
    ].join("");

    const rows = (data.customers_and_opportunities || []).map((row) => `
      <tr>
        <td><span class="tag ${row.is_synthetic ? "sim" : "actual"}">${row.record_kind}</span></td>
        <td>${escapeHtml(row.company_name || "")}</td>
        <td>${escapeHtml(row.title || "")}</td>
        <td>${escapeHtml(row.status || "")}</td>
        <td class="mono">${escapeHtml((row.opportunity_id || "").slice(0, 16))}…</td>
      </tr>`).join("") || `<tr><td colspan="5">No opportunities in this tenant yet.</td></tr>`;
    $("opportunities-body").innerHTML = rows;

    const contracts = (data.contracts_and_deliveries || []).map((row) => `
      <tr>
        <td class="mono">${escapeHtml(row.proposal_id || "")}</td>
        <td>${escapeHtml(row.handoff_status || "")}</td>
        <td>${row.price_approved ? "Yes" : "No"}</td>
        <td>${row.charge ? "Yes" : "No"}</td>
      </tr>`).join("") || `<tr><td colspan="4">No contracts yet.</td></tr>`;
    $("contracts-body").innerHTML = contracts;

    const pending = ((data.approval_center || {}).pending || []);
    $("approvals-list").innerHTML = pending.length
      ? `<ul>${pending.map((p) => `<li class="mono">${escapeHtml(p.kind)} · ${escapeHtml(p.id)} · prospect ${escapeHtml(p.prospect_id)} · ${escapeHtml(p.handoff_status)}</li>`).join("")}</ul>`
      : `<p class="hint">No pending approvals.</p>`;

    const badges = $("status-badges");
    badges.innerHTML = [
      `<span class="badge on">Issue #542</span>`,
      `<span class="badge">#593 deferred</span>`,
      `<span class="badge ${o.emergency_paused ? "danger" : "on"}">Pause ${o.emergency_paused ? "ON" : "OFF"}</span>`,
      `<span class="badge on">Live email OFF</span>`,
      `<span class="badge on">Charges OFF</span>`,
    ].join("");
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  async function refresh() {
    if (!token()) {
      setBanner("Sign in as the Growth owner to load tenant-scoped workspace state.", "warn");
      return;
    }
    try {
      const data = await api("GET", "/api/nova/central-intelligence/workspace");
      renderWorkspace(data);
      setBanner(`Workspace loaded for ${data.organization_id}. Simulated and actual records are labeled.`, "ok");
    } catch (err) {
      setBanner(err.message || String(err), "err");
    }
  }

  document.querySelectorAll("#section-nav button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#section-nav button").forEach((b) => b.setAttribute("aria-current", "false"));
      btn.setAttribute("aria-current", "true");
      const id = btn.getAttribute("data-section");
      document.querySelectorAll("[data-section-panel]").forEach((panel) => {
        panel.classList.toggle("active", panel.getAttribute("data-section-panel") === id);
      });
    });
  });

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

  $("connect-fulfillment").addEventListener("click", async () => {
    const prospectId = $("fulfill-prospect").value.trim();
    if (!prospectId) {
      setBanner("Enter a synthetic prospect id first.", "warn");
      return;
    }
    try {
      const result = await api("POST", "/api/nova/central-intelligence/fulfillment/connect", {
        prospect_id: prospectId,
        owner_approved: true,
      });
      $("fulfillment-out").textContent = JSON.stringify(result, null, 2);
      setBanner(result.status === "connected" ? "Synthetic fulfillment connected." : `Status: ${result.status}`, result.status === "connected" ? "ok" : "warn");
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
      $("assistant-out").textContent = `${result.answer}\n\nTrust: ${result.trust_label} · paid_model=${result.paid_model}`;
    } catch (err) {
      $("assistant-out").textContent = err.message || String(err);
    }
  });

  if (token()) refresh();
})();
