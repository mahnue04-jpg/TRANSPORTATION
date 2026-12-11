"use strict";
(function () {
  var trigger = document.getElementById("growth-readonly-refresh");
  var result = document.getElementById("growth-readonly-result");
  if (!trigger || !result) return;

  // Intentionally read-only and manually triggered: no public widget, jobs, or outbound traffic.
  // Does not edit Bryce Central Intelligence synthetic handoff panel.
  function setMessage(message) { result.textContent = message; }
  function session() { return window.AmiCorSession || null; }
  async function fetchJson(path, headers) {
    var response = await fetch(path, {
      method: "GET", headers: headers, credentials: "same-origin",
      cache: "no-store"
    });
    if (response.status === 401) throw new Error("Session expired. Sign in again.");
    if (response.status === 403) throw new Error("Access denied for this account.");
    if (response.status === 404) throw new Error("Endpoint unavailable on this environment (" + path + ").");
    if (!response.ok) throw new Error("Request failed (" + response.status + ") for " + path + ".");
    return response.json();
  }

  trigger.addEventListener("click", async function () {
    var current = session();
    var token = current && current.getAccessToken && current.getAccessToken();
    if (!token) { setMessage("Sign in to Nova Workspace before checking Growth Agent."); return; }
    var auth = current.getAuthHeaders ? current.getAuthHeaders() : { Authorization: "Bearer " + token };
    trigger.disabled = true;
    setMessage("Checking Growth Agent verified progress...");
    try {
      var health = await fetchJson("/api/nova/growth-agent/health", auth);
      var countsBody = await fetchJson("/api/nova/growth-agent/counts", auth);
      var counts = countsBody && countsBody.counts;
      if (!counts || !["leads", "conversations", "appointments"].every(function (key) {
        return Number.isSafeInteger(counts[key]) && counts[key] >= 0;
      })) {
        throw new Error("Unexpected counts API format; no counts shown.");
      }

      var handoffs = [];
      var handoffNote = "Handoffs: unavailable on this environment.";
      try {
        var handoffBody = await fetchJson("/api/nova/growth-agent/handoffs?limit=20", auth);
        handoffs = Array.isArray(handoffBody.handoffs) ? handoffBody.handoffs : [];
        var byStatus = {};
        handoffs.forEach(function (h) {
          var s = String((h && h.status) || "unknown");
          byStatus[s] = (byStatus[s] || 0) + 1;
        });
        handoffNote = "Verified handoffs (durable): total=" + handoffs.length +
          " by_status=" + JSON.stringify(byStatus) +
          ". Recent (id/status/reason only, no customer PII): " +
          handoffs.slice(0, 5).map(function (h) {
            return String(h.id || "").slice(0, 8) + ":" + String(h.status || "") +
              (h.reason ? "(" + String(h.reason).slice(0, 24) + ")" : "");
          }).join(", ");
      } catch (handoffErr) {
        handoffNote = "Handoffs: " + (handoffErr && handoffErr.message ? handoffErr.message : "unavailable");
      }

      var readinessNote = "Commercial readiness: unavailable.";
      try {
        var readiness = await fetchJson("/api/nova/growth-agent/commercial-readiness?days=30", auth);
        readinessNote = "Commercial readiness (verified): sale=" +
          String(readiness.commercial_sale || "—") +
          "; live_payments=" + String(readiness.live_payments) +
          "; open_handoffs=" + String(readiness.open_handoffs) +
          "; live_telephony=" + String((readiness.voice && readiness.voice.live_telephony) || false) +
          "; NCI readiness_published=" + String((readiness.nci && readiness.nci.readiness_published) || 0) +
          "; revenue_signal_published=" + String((readiness.nci && readiness.nci.revenue_signal_published) || 0);
      } catch (readyErr) {
        readinessNote = "Commercial readiness: " + (readyErr && readyErr.message ? readyErr.message : "unavailable");
      }

      var ciNote = "Central Intelligence commercial-products: unavailable.";
      try {
        var products = await fetchJson("/api/nova/commercial-products", auth);
        var ga = (products.products && products.products.growth_agent) || {};
        var assignments = (ga.durable_customer_records && ga.durable_customer_records.assignments) || {};
        var vl = (products.products && products.products.voiceledger_pro) || {};
        ciNote = "CI commercial-products (verified, not billed): growth_activity=" +
          String((ga.counts && ga.counts.activity) || 0) +
          "; readiness_events=" + String((ga.counts && ga.counts.readiness) || 0) +
          "; revenue_signals=" + String((ga.counts && ga.counts.revenue_signals) || 0) +
          "; voice_events=" + String((ga.counts && ga.counts.voice) || 0) +
          "; open_handoffs=" + String(assignments.open_handoffs || 0) +
          "; awaiting_approval=" + String(assignments.workflow_runs_awaiting_approval || 0) +
          "; leads_with_owner_notes=" + String(assignments.leads_with_owner_notes || 0) +
          "; VL_events=" + String((vl.counts && vl.counts.events) || 0) +
          "; commercial_sale=" + String(products.commercial_sale || "BLOCKED");
      } catch (ciErr) {
        ciNote = "CI commercial-products: " + (ciErr && ciErr.message ? ciErr.message : "unavailable");
      }

      var eventsNote = "Authorized Growth NCI live events: unavailable.";
      try {
        var live = await fetchJson("/api/nova/events/live?limit=40", auth);
        var growthEvents = (live.events || []).filter(function (e) {
          return String((e && e.event_type) || "").indexOf("growth.") === 0;
        });
        eventsNote = "Authorized Growth NCI events (verified, not synthetic rehearsal): " +
          growthEvents.length + " of " + ((live.events || []).length) + " replayed. Recent: " +
          growthEvents.slice(0, 5).map(function (e) {
            return String(e.event_type || "") + "@" + String(e.timestamp || "").slice(0, 19);
          }).join(", ");
      } catch (evErr) {
        eventsNote = "Authorized Growth NCI live events: " +
          (evErr && evErr.message ? evErr.message : "unavailable");
      }

      setMessage(
        "Growth Agent API reachable (not proof of live delivery).\n" +
        "Health status: " + String(health.status || "—") +
        "; paused=" + String(health.agent_paused) +
        "; disabled=" + String(health.agent_disabled) + "\n" +
        "Total leads: " + counts.leads + "\n" +
        "Total conversations: " + counts.conversations + "\n" +
        "Total appointments: " + counts.appointments + "\n" +
        handoffNote + "\n" +
        readinessNote + "\n" +
        ciNote + "\n" +
        eventsNote + "\n" +
        "Source: authenticated tenant-scoped Growth + NCI APIs. No actions sent. Live payments/telephony remain off.\n" +
        "Synthetic Central Intelligence handoff rehearsal is a separate panel and is not counted here."
      );
    } catch (error) {
      setMessage("Growth Agent unavailable for this review. " +
        (error && error.message ? error.message : "Network error.") +
        "\nNo actions were taken.");
    } finally { trigger.disabled = false; }
  });
})();
