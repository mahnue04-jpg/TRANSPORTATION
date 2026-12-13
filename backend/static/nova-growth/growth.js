(() => {
  const state = {
    token: localStorage.getItem("amicor_growth_token") || "",
    conversationId: null,
    workflowRunId: null,
  };

  const $ = (id) => document.getElementById(id);
  const banner = $("status-banner");
  const sessionMeta = $("session-meta");

  function setBanner(text, kind = "warn") {
    banner.className = `banner ${kind}`;
    banner.textContent = text;
  }

  function authHeaders() {
    const headers = { "Content-Type": "application/json" };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    return headers;
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      ...options,
      headers: { ...authHeaders(), ...(options.headers || {}) },
    });
    const text = await res.text();
    let data;
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { raw: text };
    }
    if (!res.ok) {
      const detail = data.detail || data.message || data.error || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  async function login(email, password) {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    state.token = data.access_token || data.token || "";
    if (!state.token) throw new Error("No access token returned");
    localStorage.setItem("amicor_growth_token", state.token);
    sessionMeta.textContent = `Signed in as ${email}`;
    setBanner("Signed in. Growth Agent APIs require NOVA_GROWTH_AGENT_ENABLED=true.", "ok");
    await refreshAll();
  }

  function signOut() {
    state.token = "";
    localStorage.removeItem("amicor_growth_token");
    sessionMeta.textContent = "Signed out.";
    setBanner("Sign in required. Metrics, diagnostics, CRM, and booking need an owner session.", "warn");
    $("metrics").innerHTML = `<div class="hint">Sign in to load metrics. Live delivery remains off.</div>`;
    $("inbox").textContent = "Sign in to load conversations.";
    $("inbox").className = "empty";
    $("leads").textContent = "Sign in to load leads.";
    $("leads").className = "empty";
    $("diagnostics-out").textContent = "";
    if ($("diagnostics-flags")) $("diagnostics-flags").textContent = "";
  }

  function requireSession() {
    if (!state.token) {
      throw new Error("Sign in required before using owner controls.");
    }
  }

  function parseJsonField(id, label) {
    const raw = $(id).value.trim() || (id.includes("faqs") || id.includes("services") ? "[]" : "{}");
    try {
      return JSON.parse(raw);
    } catch {
      throw new Error(`${label} must be valid JSON`);
    }
  }

  function setupPayload(extra = {}) {
    return {
      business_name: $("biz-name").value.trim(),
      website: $("biz-web").value.trim() || null,
      timezone: $("biz-tz").value,
      plan_code: $("biz-plan").value,
      contact_email: $("biz-email").value.trim() || null,
      handoff_phone: $("biz-phone").value.trim() || null,
      operating_hours: parseJsonField("biz-hours", "Operating hours"),
      services: parseJsonField("biz-services", "Services"),
      faqs: parseJsonField("biz-faqs", "FAQs"),
      escalation_settings: { handoff_on_unknown: true },
      quiet_hours: { enabled: true, start: "21:00", end: "08:00" },
      ...extra,
    };
  }

  async function refreshMetrics() {
    const box = $("metrics");
    if (!state.token) {
      box.innerHTML = `<div class="hint">Sign in to load metrics. Live delivery remains off.</div>`;
      return;
    }
    box.innerHTML = `<div class="loading">Loading metrics…</div>`;
    try {
      const [data, readiness] = await Promise.all([
        api("/api/nova/growth-agent/analytics?days=30"),
        api("/api/nova/growth-agent/commercial-readiness?days=30").catch(() => null),
      ]);
      box.innerHTML = [
        ["Inquiries", data.inquiries],
        ["Consented leads", data.consented_leads],
        ["Booked", data.booked_appointments],
        ["Delivery ok", data.delivery_success],
        ["Delivery fail/suppress", data.delivery_failure_or_suppressed],
        ["Opt-outs", data.opt_outs],
        ["Cost est. USD", data.usage_cost_estimate_usd],
      ]
        .map(
          ([label, value]) =>
            `<div class="metric"><strong>${value ?? "—"}</strong><span>${label}</span></div>`
        )
        .join("");
      const nci = readiness && readiness.nci ? readiness.nci : null;
      const readinessHint = readiness
        ? ` Commercial readiness: sale=${readiness.commercial_sale || "—"}; live_payments=${readiness.live_payments}; live_telephony=${(readiness.voice && readiness.voice.live_telephony) || false}; NCI readiness=${(nci && nci.readiness_published) || 0}, revenue_signal=${(nci && nci.revenue_signal_published) || 0}.`
        : "";
      box.insertAdjacentHTML(
        "beforeend",
        `<p class="hint" style="grid-column:1/-1">${data.denominator_note || ""} Billed: ${data.billed}.${readinessHint}</p>`
      );
    } catch (err) {
      box.innerHTML = `<div class="error">${err.message}</div>`;
    }
  }

  async function refreshInbox() {
    const box = $("inbox");
    try {
      const data = await api("/api/nova/growth-agent/conversations");
      const rows = data.conversations || [];
      if (!rows.length) {
        box.className = "empty";
        box.textContent = "No conversations yet.";
        return;
      }
      box.className = "";
      box.innerHTML = `<table class="table"><thead><tr><th>Subject</th><th>Handler</th><th>Status</th><th></th></tr></thead><tbody>${rows
        .map(
          (c) => `<tr>
            <td>${escapeHtml(c.subject || c.id)}${c.is_synthetic_demo ? ' <span class="tag demo">Synthetic</span>' : ""}</td>
            <td><span class="tag ${c.handler}">${c.handler}</span></td>
            <td>${escapeHtml(c.status)}</td>
            <td><button type="button" data-handoff="${c.id}" class="secondary">Mark handed to human</button></td>
          </tr>`
        )
        .join("")}</tbody></table>`;
      box.querySelectorAll("[data-handoff]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/nova/growth-agent/conversations/${btn.dataset.handoff}/handoff`, {
            method: "POST",
            body: "{}",
          });
          await refreshInbox();
        });
      });
    } catch (err) {
      box.className = "error";
      box.textContent = err.message;
    }
  }

  async function refreshLeads() {
    const box = $("leads");
    const q = $("lead-search").value.trim();
    try {
      const data = await api(`/api/nova/growth-agent/leads${q ? `?q=${encodeURIComponent(q)}` : ""}`);
      const rows = data.leads || [];
      if (!rows.length) {
        box.className = "empty";
        box.textContent = "No leads yet.";
        return;
      }
      const states = ["new", "contacted", "qualified", "booked", "closed"];
      box.className = "";
      box.innerHTML = `<table class="table"><thead><tr><th>Name</th><th>State</th><th>Notes</th><th>Demo</th><th></th></tr></thead><tbody>${rows
        .map((l) => {
          const stateOpts = states
            .map(
              (s) =>
                `<option value="${s}" ${s === l.lead_state ? "selected" : ""}>${s}</option>`
            )
            .join("");
          return `<tr data-lead-id="${escapeHtml(l.id)}">
            <td>${escapeHtml(l.display_name || l.id)}</td>
            <td><select aria-label="Lead state" data-lead-state>${stateOpts}</select></td>
            <td><input type="text" aria-label="Lead notes" data-lead-notes value="${escapeHtml(
              l.notes || ""
            )}" /></td>
            <td>${l.is_synthetic_demo ? '<span class="tag demo">Synthetic</span>' : ""}</td>
            <td><button type="button" class="secondary" data-save-lead>Save</button></td>
          </tr>`;
        })
        .join("")}</tbody></table>`;
      box.querySelectorAll("[data-save-lead]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const row = btn.closest("tr");
          const id = row?.dataset.leadId;
          if (!id) return;
          const leadState = row.querySelector("[data-lead-state]")?.value;
          const notes = row.querySelector("[data-lead-notes]")?.value || "";
          try {
            await api(`/api/nova/growth-agent/leads/${encodeURIComponent(id)}`, {
              method: "PATCH",
              body: JSON.stringify({ lead_state: leadState, notes }),
            });
            setBanner(`Lead ${leadState} saved.`, "ok");
            await refreshLeads();
          } catch (err) {
            setBanner(err.message, "warn");
          }
        });
      });
    } catch (err) {
      box.className = "error";
      box.textContent = err.message;
    }
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderChecklist(profile) {
    const el = $("setup-checklist");
    if (!el) return;
    if (!profile || profile.configured === false) {
      el.textContent = "No Growth profile yet. Fill the setup wizard, preview, then activate.";
      return;
    }
    const checklist = profile.setup_checklist || {};
    const entries = Object.entries(checklist).filter(([k]) => k !== "ready_to_activate");
    const ready =
      typeof checklist.ready_to_activate === "boolean"
        ? checklist.ready_to_activate
        : entries.length > 0 && entries.every(([, ok]) => !!ok);
    const paused = profile.agent_paused === true || profile.paused === true;
    const disabled = profile.agent_disabled === true || profile.disabled === true;
    el.innerHTML =
      `<p><strong>Onboarding checklist</strong> — ${
        ready ? "ready to activate" : "complete remaining steps"
      } · activated=${profile.activated === true} · paused=${paused} · disabled=${disabled}</p><ul>` +
      entries
        .map(([label, ok]) => `<li>${ok ? "✓" : "○"} ${escapeHtml(label)}</li>`)
        .join("") +
      "</ul><p class=\"hint\">Need help? Use the AI Receptionist simulator for conversation practice, CRM for leads, and Commercial readiness for Central Intelligence signals. Live payments/telephony stay off.</p>";
  }

  async function hydrateProfile() {
    if (!state.token) return;
    try {
      const data = await api("/api/nova/growth-agent/profile");
      const profile = data.profile || data;
      if (!profile || profile.configured === false) {
        renderChecklist(profile);
        return;
      }
      if (profile.business_name) $("biz-name").value = profile.business_name;
      if (profile.website) $("biz-web").value = profile.website;
      if (profile.timezone) $("biz-tz").value = profile.timezone;
      if (profile.plan_code) $("biz-plan").value = profile.plan_code;
      if (profile.contact_email) $("biz-email").value = profile.contact_email;
      if (profile.handoff_phone) $("biz-phone").value = profile.handoff_phone;
      if (profile.operating_hours) {
        $("biz-hours").value =
          typeof profile.operating_hours === "string"
            ? profile.operating_hours
            : JSON.stringify(profile.operating_hours);
      }
      if (profile.services) {
        $("biz-services").value =
          typeof profile.services === "string" ? profile.services : JSON.stringify(profile.services);
      }
      if (profile.faqs) {
        $("biz-faqs").value =
          typeof profile.faqs === "string" ? profile.faqs : JSON.stringify(profile.faqs);
      }
      renderChecklist(profile);
      $("setup-preview").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      if ($("setup-checklist")) $("setup-checklist").textContent = err.message;
    }
  }

  async function refreshReadiness() {
    const out = $("readiness-out");
    if (!out) return;
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/commercial-readiness?days=30");
      out.textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      out.textContent = err.message;
    }
  }

  async function refreshCiProducts() {
    const out = $("ci-products-out");
    if (!out) return;
    try {
      requireSession();
      const data = await api("/api/nova/commercial-products");
      out.textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      out.textContent = err.message;
    }
  }

  async function refreshHandoffs() {
    const box = $("handoffs");
    if (!box) return;
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/handoffs");
      const rows = data.handoffs || data.items || data || [];
      const list = Array.isArray(rows) ? rows : [];
      if (!list.length) {
        box.className = "empty";
        box.textContent = "No handoffs yet.";
        return;
      }
      box.className = "";
      box.innerHTML = `<table class="table"><thead><tr><th>Id</th><th>Status</th><th>Reason</th><th></th></tr></thead><tbody>${list
        .map((h) => {
          const id = escapeHtml(h.id || "");
          return `<tr>
            <td>${id}</td>
            <td>${escapeHtml(h.status || "")}</td>
            <td>${escapeHtml(h.reason || "")}${h.summary ? " — " + escapeHtml(h.summary) : ""}</td>
            <td>
              <button type="button" class="secondary" data-ack-handoff="${id}">Ack</button>
              <button type="button" class="secondary" data-resolve-handoff="${id}">Resolve</button>
            </td>
          </tr>`;
        })
        .join("")}</tbody></table>`;
      box.querySelectorAll("[data-ack-handoff]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/nova/growth-agent/handoffs/${btn.dataset.ackHandoff}/acknowledge`, {
            method: "POST",
            body: "{}",
          });
          await refreshHandoffs();
        });
      });
      box.querySelectorAll("[data-resolve-handoff]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/nova/growth-agent/handoffs/${btn.dataset.resolveHandoff}/resolve`, {
            method: "POST",
            body: "{}",
          });
          await refreshHandoffs();
        });
      });
    } catch (err) {
      box.className = "error";
      box.textContent = err.message;
    }
  }

  async function refreshAppointments() {
    const box = $("appointments");
    if (!box) return;
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/appointments");
      const rows = data.appointments || data.items || [];
      if (!rows.length) {
        box.className = "empty";
        box.textContent = "No appointments yet. Book below after loading weekday slots.";
        return;
      }
      box.className = "";
      box.innerHTML = `<table class="table"><thead><tr><th>When</th><th>Service</th><th>Status</th><th></th></tr></thead><tbody>${rows
        .map((a) => {
          const id = escapeHtml(a.id || "");
          return `<tr>
            <td>${escapeHtml(a.starts_at_utc || a.starts_at || a.start || "")}</td>
            <td>${escapeHtml(a.service_code || a.service || "")}</td>
            <td>${escapeHtml(a.status || "")}</td>
            <td><button type="button" class="secondary" data-use-appt="${id}">Use id</button></td>
          </tr>`;
        })
        .join("")}</tbody></table>`;
      box.querySelectorAll("[data-use-appt]").forEach((btn) => {
        btn.addEventListener("click", () => {
          $("book-appt-id").value = btn.dataset.useAppt;
          setBanner(`Appointment id ${btn.dataset.useAppt} loaded into booking tools.`, "ok");
        });
      });
    } catch (err) {
      box.className = "error";
      box.textContent = err.message;
    }
  }

  async function refreshAll() {
    await Promise.all([
      hydrateProfile(),
      refreshMetrics(),
      refreshInbox(),
      refreshLeads(),
      refreshHandoffs().catch(() => {}),
      refreshAppointments().catch(() => {}),
      refreshReadiness().catch(() => {}),
    ]);
  }

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await login($("login-email").value.trim(), $("login-password").value);
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });
  $("sign-out").addEventListener("click", signOut);

  $("preview-setup").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/profile", {
        method: "POST",
        body: JSON.stringify(setupPayload({ preview_only: true })),
      });
      $("setup-preview").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("setup-preview").textContent = err.message;
    }
  });
  $("save-setup").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/profile", {
        method: "POST",
        body: JSON.stringify(setupPayload({ activate: false })),
      });
      $("setup-preview").textContent = JSON.stringify(data, null, 2);
      setBanner("Profile saved (not necessarily activated).", "ok");
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });
  $("activate-setup").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/profile", {
        method: "POST",
        body: JSON.stringify(setupPayload({ activate: true })),
      });
      $("setup-preview").textContent = JSON.stringify(data, null, 2);
      setBanner("Profile activated for this org (mock transports only).", "ok");
      await refreshAll();
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });

  async function setAgent(paused, disabled) {
    await api("/api/nova/growth-agent/agent", {
      method: "POST",
      body: JSON.stringify({ paused, disabled }),
    });
    setBanner(`Agent state updated paused=${paused} disabled=${disabled}`, "ok");
  }
  $("pause-agent").addEventListener("click", () => setAgent(true, null).catch((e) => setBanner(e.message)));
  $("disable-agent").addEventListener("click", () => {
    if (!confirm("Disable / kill switch Growth Agent for this org? Conversations and booking pause until resumed.")) return;
    setAgent(null, true).catch((e) => setBanner(e.message));
  });
  $("resume-agent").addEventListener("click", () => setAgent(false, false).catch((e) => setBanner(e.message)));

  $("refresh-inbox").addEventListener("click", () => refreshInbox().catch((e) => setBanner(e.message)));
  $("refresh-leads").addEventListener("click", () => refreshLeads().catch((e) => setBanner(e.message)));
  $("lead-search").addEventListener("change", refreshLeads);
  $("lead-search").addEventListener("search", refreshLeads);
  if ($("refresh-handoffs")) $("refresh-handoffs").addEventListener("click", () => refreshHandoffs().catch((e) => setBanner(e.message)));
  if ($("refresh-appointments")) $("refresh-appointments").addEventListener("click", () => refreshAppointments().catch((e) => setBanner(e.message)));
  if ($("refresh-readiness")) $("refresh-readiness").addEventListener("click", () => refreshReadiness().catch((e) => setBanner(e.message)));
  if ($("refresh-ci-products")) $("refresh-ci-products").addEventListener("click", () => refreshCiProducts().catch((e) => setBanner(e.message)));
  async function runVoiceSimulator(payload) {
    const out = $("voice-sim-out");
    out.textContent = "Running labeled simulator…";
    requireSession();
    const data = await api("/api/nova/growth-agent/voice/simulator/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    out.textContent = JSON.stringify(data, null, 2);
    setBanner(data.label || "SIMULATED — not proof of live phone operation", "ok");
    await refreshAll();
    return data;
  }

  if ($("run-voice-sim")) {
    $("run-voice-sim").addEventListener("click", async () => {
      try {
        await runVoiceSimulator({
          called_number: $("voice-called").value.trim(),
          caller_number: $("voice-caller").value.trim(),
          intent: $("voice-intent").value,
          utterance: $("voice-utterance").value.trim() || null,
          service_code: $("voice-service").value.trim() || null,
          slot_start: $("voice-slot").value.trim() || null,
          simulated: true,
        });
      } catch (err) {
        $("voice-sim-out").textContent = err.message;
        setBanner(err.message, "warn");
      }
    });
  }
  if ($("run-voice-one-call")) {
    $("run-voice-one-call").addEventListener("click", async () => {
      try {
        const caller = $("voice-caller").value.trim() || "+15555550199";
        const called = $("voice-called").value.trim() || "+15555550100";
        const service = $("voice-service").value.trim() || "consult";
        const slot = $("voice-slot").value.trim() || null;
        // Controlled one-call acceptance sequence (simulator only — not a live call)
        await runVoiceSimulator({
          called_number: called,
          caller_number: caller,
          intent: "faq",
          utterance: "What are your hours?",
          simulated: true,
          script: [
            { event_type: "faq_answer", from_number: caller, question: "What are your hours?", SpeechResult: "What are your hours?" },
            { event_type: "interrupt", from_number: caller, SpeechResult: "hold on" },
            { event_type: "listening_complete", from_number: caller, SpeechResult: "done speaking" },
            {
              event_type: "capture_lead",
              from_number: caller,
              caller_name: "Simulator caller",
            },
            { event_type: "check_availability", from_number: caller, service_code: service },
            {
              event_type: "book",
              from_number: caller,
              service_code: service,
              ...(slot ? { slot_start: slot } : {}),
            },
            { event_type: "create_handoff", from_number: caller, reason: "owner_escalation" },
          ],
        });
      } catch (err) {
        $("voice-sim-out").textContent = err.message;
        setBanner(err.message, "warn");
      }
    });
  }
  if ($("download-export")) {
    $("download-export").addEventListener("click", async () => {
      try {
        requireSession();
        const data = await api("/api/nova/growth-agent/export");
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `growth-org-export-${new Date().toISOString().slice(0, 10)}.json`;
        a.click();
        URL.revokeObjectURL(url);
        setBanner("Org export downloaded (redacted). Not proof of live delivery.", "ok");
      } catch (err) {
        setBanner(err.message, "warn");
      }
    });
  }

  $("create-widget").addEventListener("click", async () => {
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/widget/installations", {
        method: "POST",
        body: JSON.stringify({ domain: $("widget-domain").value.trim() }),
      });
      $("widget-token").value = data.token || "";
      const snippet = data.embed_snippet || data.snippet || "";
      $("widget-out").textContent = snippet
        ? `Embed snippet (requires widget flag + matching domain):\n${snippet}\n\nFull response:\n${JSON.stringify(data, null, 2)}`
        : JSON.stringify(data, null, 2);
    } catch (err) {
      $("widget-out").textContent = err.message;
    }
  });

  $("widget-chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const log = $("widget-chat-log");
    const message = $("widget-message").value.trim();
    log.insertAdjacentHTML("beforeend", `<div class="bubble">${escapeHtml(message)}</div>`);
    try {
      const data = await api("/api/nova/growth-agent/widget/chat", {
        method: "POST",
        headers: {
          "X-Amicor-Growth-Origin": `https://${$("widget-domain").value.trim() || "demo.example.com"}`,
        },
        body: JSON.stringify({
          token: $("widget-token").value.trim(),
          message,
          conversation_id: state.conversationId,
          visitor_name: $("widget-name").value.trim() || null,
          visitor_email: $("widget-email").value.trim() || null,
          consent_transactional: $("consent-tx").checked,
          consent_marketing: $("consent-mkt").checked,
        }),
      });
      state.conversationId = data.conversation_id;
      if (data.contact_id) $("wf-contact").value = data.contact_id;
      log.insertAdjacentHTML(
        "beforeend",
        `<div class="bubble assistant">${escapeHtml(data.reply)} <span class="tag ${data.handler}">${data.handler}</span></div>`
      );
      $("widget-message").value = "";
      await refreshAll();
    } catch (err) {
      log.insertAdjacentHTML("beforeend", `<div class="error">${escapeHtml(err.message)}</div>`);
    }
  });

  $("load-slots").addEventListener("click", async () => {
    try {
      requireSession();
      const day = $("book-day").value || new Date().toISOString().slice(0, 10);
      const data = await api(
        `/api/nova/growth-agent/availability?service_code=${encodeURIComponent($("book-service").value)}&day=${encodeURIComponent(day)}`
      );
      const slots = data.slots || [];
      if (slots[0]) {
        $("book-start").value = slots[0].starts_at_utc || slots[0].starts_at || "";
        $("book-out").textContent = JSON.stringify(data, null, 2);
      } else {
        $("book-start").value = "";
        $("book-out").textContent =
          `No availability for ${day}. After activation, slots are Mon–Fri 09:00–17:00 local rules. Weekends and non-rule days return an empty list.\n\n` +
          JSON.stringify(data, null, 2);
      }
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("book-slot").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/appointments", {
        method: "POST",
        body: JSON.stringify({
          contact_id: $("wf-contact").value.trim(),
          service_code: $("book-service").value.trim(),
          starts_at_utc: $("book-start").value.trim(),
          idempotency_key: `ui-${Date.now()}`,
        }),
      });
      if (data.id) $("book-appt-id").value = data.id;
      $("book-out").textContent = JSON.stringify(data, null, 2);
      await refreshAll();
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("cancel-appt").addEventListener("click", async () => {
    try {
      const id = $("book-appt-id").value.trim();
      if (!id) throw new Error("Appointment id required");
      const data = await api(`/api/nova/growth-agent/appointments/${encodeURIComponent(id)}/cancel`, {
        method: "POST",
        body: "{}",
      });
      $("book-out").textContent = JSON.stringify(data, null, 2);
      await refreshAll();
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("reschedule-appt").addEventListener("click", async () => {
    try {
      const id = $("book-appt-id").value.trim();
      const starts = $("book-reschedule").value.trim() || $("book-start").value.trim();
      if (!id || !starts) throw new Error("Appointment id and reschedule time required");
      const data = await api(`/api/nova/growth-agent/appointments/${encodeURIComponent(id)}/reschedule`, {
        method: "POST",
        body: JSON.stringify({
          starts_at_utc: starts,
          idempotency_key: `ui-resched-${id}-${starts}`,
        }),
      });
      $("book-out").textContent = JSON.stringify(data, null, 2);
      await refreshAll();
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("recover-deliveries").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/workflows/recover", {
        method: "POST",
        body: "{}",
      });
      $("book-out").textContent = JSON.stringify(data, null, 2);
      await refreshMetrics();
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("opt-out-email").addEventListener("click", async () => {
    try {
      const contactId = $("wf-contact").value.trim();
      if (!contactId) throw new Error("Contact id required");
      const data = await api("/api/nova/growth-agent/consent", {
        method: "POST",
        body: JSON.stringify({
          contact_id: contactId,
          channel: "email",
          purpose: "marketing",
          status: "opted_out",
          collection_source: "owner_opt_out",
        }),
      });
      $("book-out").textContent = JSON.stringify(data, null, 2);
      setBanner("Marketing email opt-out recorded (channel-specific).", "ok");
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("preview-reminder").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/workflows/preview", {
        method: "POST",
        body: JSON.stringify({
          workflow_code: "appointment_reminder",
          contact_id: $("wf-contact").value.trim(),
        }),
      });
      state.workflowRunId = data.run_id;
      $("book-out").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("exec-reminder").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/workflows/execute", {
        method: "POST",
        body: JSON.stringify({
          run_id: state.workflowRunId,
          dry_run: true,
          idempotency_key: `ui-exec-${state.workflowRunId}`,
        }),
      });
      $("book-out").textContent = JSON.stringify(data, null, 2);
      await refreshMetrics();
    } catch (err) {
      $("book-out").textContent = err.message;
    }
  });

  $("run-demo").addEventListener("click", async () => {
    $("demo-out").textContent = "Running synthetic demo…";
    try {
      const data = await api("/api/nova/growth-agent/demo/synthetic", {
        method: "POST",
        body: "{}",
      });
      if (window.NovaGrowthDemoReport && typeof window.NovaGrowthDemoReport.report === "function") {
        const review = window.NovaGrowthDemoReport.report(data);
        $("demo-out").textContent = JSON.stringify(review, null, 2);
      } else {
        $("demo-out").textContent = JSON.stringify(data, null, 2);
      }
      if (data.chat && data.chat.first) {
        $("wf-contact").value = data.chat.first.contact_id || "";
      }
      if (data.reschedule && data.booking) {
        $("book-appt-id").value = data.booking.id || "";
      }
      if (data.cancel_rebook && data.cancel_rebook.rebooked_id) {
        $("book-appt-id").value = data.cancel_rebook.rebooked_id;
      }
      await refreshAll();
      setBanner("Synthetic demo complete. Records labeled Synthetic.", "ok");
    } catch (err) {
      $("demo-out").textContent = err.message;
      setBanner(err.message, "warn");
    }
  });

  $("refresh-audit").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/audit?limit=30");
      $("demo-out").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("demo-out").textContent = err.message;
    }
  });

  $("refresh-health").addEventListener("click", async () => {
    try {
      const data = await api("/api/nova/growth-agent/health");
      $("demo-out").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("demo-out").textContent = err.message;
    }
  });

  function renderDiagnosticsFlags(data) {
    const flagsEl = $("diagnostics-flags");
    if (!flagsEl) return;
    const sched = (data && data.retention_schedule) || {};
    const worker = (data && data.worker) || {};
    flagsEl.textContent = [
      `live_delivery=${data && data.live_delivery === true ? "true" : "false"}`,
      `mock_worker=${worker.mock_worker_flag ? "on" : "off"}`,
      `retention_schedule=${sched.schedule_enabled ? "on" : "off"}`,
      `retention_mode=${sched.mode || "dry_run"}`,
      `retention_delete=${sched.delete_enabled || (data && data.retention_delete_enabled) ? "on" : "off"}`,
    ].join(" · ");
  }

  $("refresh-diagnostics").addEventListener("click", async () => {
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/diagnostics");
      renderDiagnosticsFlags(data);
      $("diagnostics-out").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("diagnostics-out").textContent = err.message;
      if ($("diagnostics-flags")) $("diagnostics-flags").textContent = "Sign in required for diagnostics.";
    }
  });
  $("retention-preview").addEventListener("click", async () => {
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/retention/preview", {
        method: "POST",
        body: JSON.stringify({ batch_limit: 100 }),
      });
      $("diagnostics-out").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      $("diagnostics-out").textContent = err.message;
    }
  });
  $("retention-schedule-tick").addEventListener("click", async () => {
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/retention/schedule/tick", {
        method: "POST",
        body: JSON.stringify({ limit: 10, ensure: true }),
      });
      $("diagnostics-out").textContent = JSON.stringify(data, null, 2);
      const diag = await api("/api/nova/growth-agent/diagnostics");
      renderDiagnosticsFlags(diag);
    } catch (err) {
      $("diagnostics-out").textContent = err.message;
    }
  });
  $("worker-tick").addEventListener("click", async () => {
    try {
      requireSession();
      const data = await api("/api/nova/growth-agent/workflows/worker/tick", {
        method: "POST",
        body: JSON.stringify({ limit: 10 }),
      });
      $("diagnostics-out").textContent = JSON.stringify(data, null, 2);
      await refreshMetrics();
    } catch (err) {
      $("diagnostics-out").textContent = err.message;
    }
  });

  // Default booking day hint
  $("book-day").value = new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10);

  async function showPilot(path, options) {
    requireSession();
    const data = await api(path, options);
    $("pilot-out").textContent = JSON.stringify(data, null, 2);
    return data;
  }

  if ($("pilot-dashboard")) {
    $("pilot-dashboard").addEventListener("click", () => {
      showPilot("/api/nova/growth-agent/pilot/dashboard").catch((e) => {
        $("pilot-out").textContent = e.message;
      });
    });
  }
  if ($("pilot-two-hour")) {
    $("pilot-two-hour").addEventListener("click", () => {
      showPilot("/api/nova/growth-agent/pilot/two-hour-run", {
        method: "POST",
        body: JSON.stringify({ window_kind: "prospecting", kill_switch: false }),
      }).catch((e) => {
        $("pilot-out").textContent = e.message;
      });
    });
  }
  if ($("pilot-run-logs")) {
    $("pilot-run-logs").addEventListener("click", () => {
      showPilot("/api/nova/growth-agent/pilot/run-logs").catch((e) => {
        $("pilot-out").textContent = e.message;
      });
    });
  }
  if ($("pilot-followups")) {
    $("pilot-followups").addEventListener("click", () => {
      showPilot("/api/nova/growth-agent/pilot/retention-followups").catch((e) => {
        $("pilot-out").textContent = e.message;
      });
    });
  }

  if (state.token) {
    sessionMeta.textContent = "Restored session token from local storage.";
    refreshAll().catch((err) => {
      setBanner(`Session restore failed: ${err.message}. Sign in again.`, "warn");
      signOut();
    });
  } else {
    setBanner(
      "Sign in required. Set NOVA_GROWTH_AGENT_ENABLED=true in local/staging. Live providers remain off.",
      "warn"
    );
  }
})();
