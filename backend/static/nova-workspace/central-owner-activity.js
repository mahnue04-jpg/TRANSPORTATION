"use strict";
(function () {
  const button = document.getElementById("central-activity-refresh");
  const output = document.getElementById("central-activity-output");
  if (!button || !output) return;
  const handoffButton = document.getElementById("central-handoff-refresh");
  const handoffOutput = document.getElementById("central-handoff-output");
  if (handoffButton && handoffOutput) {
    handoffButton.addEventListener("click", async () => {
      handoffOutput.textContent = "Checking synthetic handoff...";
      const getHeaders = () => window.AmiCorSession?.getAuthHeaders?.();
      const headers = getHeaders();
      if (!headers?.Authorization) {
        handoffOutput.textContent = "Sign in with your authorized AMICOR owner account first.";
        return;
      }
      handoffButton.disabled = true;
      try {
        const response = await fetch("/api/nova/work/agent-handoff-rehearsal", {
          method: "GET", headers, credentials: "same-origin", cache: "no-store", redirect: "error"
        });
        if (response.status === 401 || response.status === 403) {
          handoffOutput.textContent = "Owner access required. No handoff status returned.";
          return;
        }
        if (!response.ok) throw new Error("Unavailable");
        const data = await response.json();
        const persisted = data?.mode === "read_only_persisted_rehearsal";
        const demo = data?.mode === "read_only_in_memory_demo";
        if (getHeaders()?.Authorization !== headers.Authorization ||
            data?.synthetic !== true || (!persisted && !demo) ||
            !Number.isInteger(data.accepted_count) || data.accepted_count < 0 ||
            data.accepted_count > 4 || data.completed !== (data.accepted_count === 4) ||
            (demo && data.accepted_count !== 4) ||
            data.live_dispatch !== false || data.persistent_storage_connected !== persisted ||
            data.real_approval_verified !== false) throw new Error("Invalid status");
        handoffOutput.textContent = "Synthetic rehearsal: " + data.accepted_count + " of 4 steps completed.\n" +
          "Growth → Work & Revenue → Owner → Operations → Owner.\n" +
          (persisted ? "Read-only persisted rehearsal." : "Read-only demonstration. Persistent storage not connected;") +
          " no real approvals or live dispatch.";
      } catch (_) {
        handoffOutput.textContent = "Rehearsal unavailable. No status shown; no actions taken.";
      } finally { handoffButton.disabled = false; }
    });
  }
  const growthButton = document.getElementById("central-growth-refresh");
  const growthOutput = document.getElementById("central-growth-output");
  const growthMetrics = document.getElementById("central-growth-metrics");
  const jobOutput = document.getElementById("central-growth-jobs");
  const executiveButton = document.getElementById("enterprise-activity-refresh");
  const executiveStatus = document.getElementById("enterprise-activity-status");
  const executiveFeed = document.getElementById("enterprise-activity-feed");
  function setActivityStatus(message) { growthOutput.textContent = message; if (executiveStatus) executiveStatus.textContent = message; }
  const jobLabels = {website_audit:"Website Intelligence", sam_discovery:"Federal Procurement",
                     buyer_review:"Buyer Review", procurement_review:"Procurement Review",
                     product_review:"Product Review", revenue_review:"Revenue Review",
                     search_review:"Search Engine Intelligence", funnel_review:"Customer Acquisition",
                     lead_summary_review:"Commercial Lead Intelligence"};
  function renderJobs(data, statuses) {
    if (!jobOutput && !executiveFeed) return;
    const rows = data.latest_job_records;
    if (!Array.isArray(rows) || rows.length > data.recent_record_count ||
        rows.length > Object.keys(jobLabels).length) throw new Error("Invalid job records");
    const seen = new Set();
    const validTime = value => typeof value === "string" &&
      /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)$/.test(value) &&
      Number.isFinite(Date.parse(value));
    const lines = rows.map(row => {
      if (!row || !Object.prototype.hasOwnProperty.call(jobLabels,row.job) || seen.has(row.job) ||
          !statuses.includes(row.status) || !validTime(row.started_at) ||
          (row.status === "RUNNING" ? row.finished_at !== null :
            !validTime(row.finished_at) || Date.parse(row.finished_at) < Date.parse(row.started_at)))
        throw new Error("Invalid job record");
      seen.add(row.job);
      return jobLabels[row.job] + " — " + row.status + "\nStarted: " +
        row.started_at + "\nFinished: " + (row.finished_at || "Not recorded");
    });
    const message = lines.length ? lines.join("\n\n") : "No recent assignment records.";
    if (jobOutput) jobOutput.textContent = message;
    if (executiveFeed) executiveFeed.textContent = message;
  }
  const metricIds = {SUCCEEDED:"central-growth-completed", FAILED:"central-growth-failed",
                     RUNNING:"central-growth-running"};
  const executiveIds = {SUCCEEDED:"enterprise-activity-completed",FAILED:"enterprise-activity-failed",RUNNING:"enterprise-activity-running"};
  const reviewOutput = document.getElementById("enterprise-commercial-reviews");
  const reviewLabels = {
    buyer_review:["Buyer review","Records reviewed","Provisionally qualified","Held or excluded"],
    funnel_review:["Acquisition review","Visitor sessions","Qualified (not measured)","Inquiry sessions"],
    lead_summary_review:["Lead review","Consented inquiry records","Qualified (not measured)","Records held"],
    revenue_review:["Revenue evidence review","Evidence records reviewed","Verified payments (not measured)","Records held for verification"],
    search_review:["Search review","Search observations","Qualified (not measured)","Improvement candidates"]
  };
  function renderCommercialReviews(data) {
    if (!reviewOutput) return;
    const snapshots = data.commercial_review_snapshots;
    if (snapshots === undefined) {
      reviewOutput.textContent = "Commercial review snapshots unavailable.";
      return;
    }
    if (data.commercial_results_independently_verified !== false || !snapshots ||
        typeof snapshots !== "object" || Array.isArray(snapshots) ||
        Object.keys(snapshots).some(key=>!Object.hasOwn(reviewLabels,key))) throw new Error("Invalid review snapshots");
    const lines = [];
    for (const [key,labels] of Object.entries(reviewLabels)) {
      const row = snapshots[key];
      if (!row) { lines.push(labels[0]+": Unavailable"); continue; }
      const latest = data.latest_job_records?.find(job=>job.job===key);
      if (!latest || latest.finished_at !== row.finished_at) throw new Error("Unmatched review");
      if (row.status==="UNAVAILABLE" && row.counts===null) {
        lines.push(labels[0]+": Unavailable"); continue;
      }
      const counts = row.counts;
      if (row.status!=="RECORDED_UNVERIFIED" || latest.status!=="SUCCEEDED" ||
          !counts || Object.keys(counts).length!==3 ||
          !["observed","qualified","held"].every(k=>Number.isSafeInteger(counts[k]) && counts[k]>=0) ||
          counts.qualified>counts.observed || counts.held>counts.observed ||
          (key!=="buyer_review" && counts.qualified!==0) ||
          (["lead_summary_review","revenue_review"].includes(key) && counts.held!==counts.observed))
        throw new Error("Invalid review counts");
      lines.push([labels[0]+" — recorded, unverified", labels[1]+": "+counts.observed,
        ...(key==="buyer_review"?[labels[2]+": "+counts.qualified]:[]),
        labels[3]+": "+counts.held,"Recorded UTC: "+row.finished_at].join("\n"));
    }
    reviewOutput.textContent = lines.join("\n\n");
  }
  function clearGrowthMetrics() {
    if (reviewOutput) reviewOutput.textContent = "Commercial review snapshots unavailable.";
    if (growthMetrics) growthMetrics.hidden = true;
    if (jobOutput) jobOutput.textContent = "No assignment records requested.";
    if (executiveFeed) executiveFeed.textContent = "No assignment records requested.";
    for (const id of [...Object.values(metricIds),...Object.values(executiveIds)]) {
      const node = document.getElementById(id);
      if (node) node.textContent = "—";
    }
  }
  if (growthButton && growthOutput) {
    const refreshActivity = async () => {
      if (growthButton.disabled) return;
      clearGrowthMetrics();
      setActivityStatus("Checking Commerce & Growth records...");
      const getHeaders = () => window.AmiCorSession?.getAuthHeaders?.();
      const headers = getHeaders();
      if (!headers?.Authorization) {
        setActivityStatus("Sign in with your authorized AMICOR owner account first.");
        return;
      }
      growthButton.disabled = true;
      if (executiveButton) executiveButton.disabled = true;
      try {
        const response = await fetch("/api/nova/work/commerce-growth-summary", {
          method: "GET", headers, credentials: "same-origin", cache: "no-store", redirect: "error"
        });
        if (!response.ok) throw new Error("Unavailable");
        const data = await response.json();
        const statuses = ["RUNNING", "SUCCEEDED", "FAILED"];
        const counts = data?.execution_counts;
        if (getHeaders()?.Authorization !== headers.Authorization ||
            data?.schema_version !== 1 || data.department !== "commerce_growth_revenue" ||
            data.mode !== "read_only_staging_ledger" || data.owner_authentication_performed !== true ||
            !statuses.every(k => Number.isSafeInteger(counts?.[k]) && counts[k] >= 0) ||
            !Number.isSafeInteger(data.recent_record_count) || data.recent_record_count < 0 ||
            data.recent_record_count > 20 ||
            statuses.reduce((sum,k)=>sum+counts[k],0) !== data.recent_record_count ||
            !["live_activity_verified","payment_verification_performed","scheduler_activation_verified",
              "external_actions_authorized","production_ready"].every(k=>data[k]===false))
          throw new Error("Invalid summary");
        renderJobs(data, statuses);
        renderCommercialReviews(data);
        for (const [key,id] of Object.entries(metricIds)) {
          const node = document.getElementById(id);
          if (node) node.textContent = String(counts[key]);
          const executiveNode = document.getElementById(executiveIds[key]);
          if (executiveNode) executiveNode.textContent = String(counts[key]);
        }
        if (growthMetrics) growthMetrics.hidden = false;
        setActivityStatus([
          "Commerce & Growth — authenticated staging records",
          "Recent records: " + data.recent_record_count,
          "Completed: " + counts.SUCCEEDED,
          "Failed: " + counts.FAILED,
          "Running records: " + counts.RUNNING,
          "Records may be simulated. Live activity, payments and scheduler activation are not verified."
        ].join("\n"));
      } catch (_) {
        clearGrowthMetrics();
        setActivityStatus("Commerce & Growth unavailable. No counts shown; no actions taken.");
      } finally { growthButton.disabled = false; if (executiveButton) executiveButton.disabled = false; }
    };
    growthButton.addEventListener("click", refreshActivity);
    if (executiveButton) executiveButton.addEventListener("click", refreshActivity);
  }
  const procurementButton = document.getElementById("central-procurement-refresh");
  const procurementOutput = document.getElementById("central-procurement-output");
  if (procurementButton && procurementOutput) {
    procurementButton.addEventListener("click", async () => {
      procurementOutput.textContent = "Checking federal procurement inbox...";
      const getHeaders = () => window.AmiCorSession?.getAuthHeaders?.();
      const headers = getHeaders();
      if (!headers?.Authorization) {
        procurementOutput.textContent = "Sign in with your authorized AMICOR owner account first.";
        return;
      }
      procurementButton.disabled = true;
      try {
        const response = await fetch("/api/nova/work/commerce-procurement-inbox", {
          method:"GET", headers, credentials:"same-origin", cache:"no-store", redirect:"error"
        });
        if (!response.ok) throw new Error("Unavailable");
        const data = await response.json();
        const rows = data?.records;
        const bounded = (v,max) => typeof v === "string" && v.length <= max;
        if (getHeaders()?.Authorization !== headers.Authorization ||
            data?.schema_version !== 1 || data.department !== "commerce_growth_revenue" ||
            data.mode !== "read_only_staging_procurement_inbox" ||
            data.owner_authentication_performed !== true ||
            data.independent_source_verification_performed !== false ||
            data.qualified_opportunity_count !== 0 || data.submission_authorized !== false ||
            data.production_ready !== false || !Array.isArray(rows) || rows.length > 20 ||
            data.recent_record_count !== rows.length) throw new Error("Invalid report");
        const ids = new Set();
        let fixture = 0, api = 0;
        const lines = rows.map(row => {
          if (!row || typeof row.identifier !== "string" || !/^[0-9a-f]{32}$/.test(row.identifier) ||
              ids.has(row.identifier) || row.source_url !== "https://sam.gov/opp/"+row.identifier+"/view" ||
              row.status !== "UNVERIFIED_DISCOVERY" || row.qualification_required !== true ||
              row.capability_score !== null ||
              !["fee_status","eligibility_status","availability_status"].every(k=>row[k]==="unknown") ||
              !bounded(row.title,500) || !row.title.trim() || !bounded(row.issuer,300) ||
              !row.issuer.trim() || !bounded(row.deadline_raw,100) || !bounded(row.last_seen,64))
            throw new Error("Invalid notice");
          ids.add(row.identifier);
          if (row.source_mode === "injected_fixture") fixture++;
          else if (row.source_mode === "sam_public_api") api++;
          else throw new Error("Unknown source mode");
          return [row.title,row.issuer,"Source: "+(row.source_mode==="injected_fixture"?"SIMULATED":"API record — unverified"),
                  "Reported deadline: "+(row.deadline_raw||"Unknown"),"Last seen: "+row.last_seen,
                  row.source_url,"Eligibility, availability and fees: unknown"].join("\n");
        });
        if (fixture !== data.fixture_record_count || api !== data.api_record_count)
          throw new Error("Invalid source counts");
        procurementOutput.textContent = ["Federal procurement — unverified staging inbox",
          "API records: "+api+" | Simulated records: "+fixture,
          "No notices qualified by this report.",
          ...(lines.length?lines:["No recent notices."])].join("\n\n");
      } catch (_) {
        procurementOutput.textContent = "Procurement inbox unavailable. No notices shown; no actions taken.";
      } finally { procurementButton.disabled = false; }
    });
  }
  const fields = [
    ["work_opportunities", "Tracked opportunities"],
    ["applications_needing_approval", "Applications awaiting approval"],
    ["follow_ups_due", "Follow-ups due"],
    ["active_engagements", "Active engagements"],
    ["active_tasks", "Active tasks"],
    ["deliverables_pending", "Pending deliverables"],
    ["owner_action_required", "Owner actions required"]
  ];
  button.addEventListener("click", async () => {
    output.textContent = "Checking owner activity...";
    const session = window.AmiCorSession;
    const headers = session && session.getAuthHeaders && session.getAuthHeaders();
    if (!headers || !headers.Authorization) {
      output.textContent = "Sign in with your authorized AMICOR owner account first.";
      return;
    }
    const authorization = headers.Authorization;
    button.disabled = true;
    try {
      const response = await fetch("/api/nova/work/today-summary", {
        method: "GET", headers, credentials: "same-origin", cache: "no-store", redirect: "error"
      });
      if (response.status === 401 || response.status === 403) {
        output.textContent = "Owner access required. No activity returned.";
        return;
      }
      if (!response.ok) throw new Error("Unavailable");
      const data = await response.json();
      if (window.AmiCorSession?.getAuthHeaders?.()?.Authorization !== authorization ||
          !data || !fields.every(([key]) => Number.isSafeInteger(data[key]) && data[key] >= 0)) {
        throw new Error("Invalid summary");
      }
      output.textContent = [
        "Work & Revenue — authenticated recorded activity",
        ...fields.map(([key,label]) => label + ": " + data[key]),
        "Records may include simulated entries. Not proof of live customer activity.",
        "Revenue and Stripe payments are not inferred from these counts.",
        "Growth activity is reported separately when available. No actions sent."
      ].join("\n");
    } catch (_) {
      output.textContent = "Activity unavailable. No counts shown; no actions taken.";
    } finally { button.disabled = false; }
  });

  function authHeadersOrNull() {
    const headers = window.AmiCorSession?.getAuthHeaders?.();
    return headers?.Authorization ? headers : null;
  }
  function sessionStill(authorization) {
    return window.AmiCorSession?.getAuthHeaders?.()?.Authorization === authorization;
  }
  function ownerAuthMessage(errorCode) {
    if (window.NovaOwnerAccount?.authMessage) return window.NovaOwnerAccount.authMessage(errorCode);
    if (errorCode === "auth") return "Sign in with your authorized AMICOR owner account first.";
    if (errorCode === "denied") return "Signed in, but this account is not the authorized Central Intelligence owner.";
    if (errorCode === "session") return "Session changed or expired. Sign in again.";
    return "Headquarters unavailable.";
  }
  function requireOwnerAuthorized(target) {
    if (window.NovaOwnerAccount && window.NovaOwnerAccount.isOwnerAuthorized && !window.NovaOwnerAccount.isOwnerAuthorized()) {
      if (target) target.textContent = ownerAuthMessage(authHeadersOrNull() ? "denied" : "auth");
      return false;
    }
    return true;
  }
  function storageDiagnosticLabel(detail) {
    if (!detail) return "";
    if (typeof detail === "string") return detail.slice(0, 160);
    if (typeof detail === "object" && typeof detail.code === "string") {
      return detail.code + (detail.message ? (": " + String(detail.message).slice(0, 120)) : "");
    }
    return "";
  }
  async function ownerFetch(url, options = {}) {
    const headers = authHeadersOrNull();
    if (!headers) return { error: "auth" };
    const authorization = headers.Authorization;
    const response = await fetch(url, {
      method: options.method || "GET",
      headers: options.body ? { ...headers, "Content-Type": "application/json" } : headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      credentials: "same-origin", cache: "no-store", redirect: "error"
    });
    if (!sessionStill(authorization)) return { error: "session" };
    if (response.status === 401) return { error: "expired", status: response.status };
    if (response.status === 403) return { error: "denied", status: response.status };
    if (!response.ok) {
      let detail = null;
      try {
        const payload = await response.json();
        detail = payload && Object.prototype.hasOwnProperty.call(payload, "detail") ? payload.detail : payload;
      } catch (_) {
        detail = null;
      }
      return { error: "http", status: response.status, detail };
    }
    const data = await response.json();
    if (!sessionStill(authorization)) return { error: "session" };
    return { data };
  }

  const catalogButton = document.getElementById("enterprise-catalog-refresh");
  const catalogStatus = document.getElementById("enterprise-catalog-status");
  const globalFeed = document.getElementById("enterprise-global-feed");
  if (catalogButton && catalogStatus) {
    catalogButton.addEventListener("click", async () => {
      catalogStatus.textContent = "Checking product directory...";
      catalogButton.disabled = true;
      try {
        const result = await ownerFetch("/api/nova/work/central-product-directory");
        if (result.error) { catalogStatus.textContent = ownerAuthMessage(result.error); return; }
        const data = result.data;
        const products = data?.products;
        if (data?.schema_version !== 1 || data.mode !== "read_only_product_directory" ||
            data.owner_authentication_performed !== true || data.mock_metrics_as_live !== false ||
            !Array.isArray(products) || products.length > 64) throw new Error("Invalid directory");
        const healthOk = new Set(["UNKNOWN","REACHABLE","UNREACHABLE","NOT_APPLICABLE","CHECK_DISABLED"]);
        const lines = [];
        const alerts = [];
        for (const row of products) {
          if (!row || typeof row.id !== "string" || typeof row.name !== "string" ||
              typeof row.commercial_availability !== "string" ||
              typeof row.commercial_sales_enabled !== "boolean" ||
              !healthOk.has(row.connection_health)) throw new Error("Invalid product");
          const card = document.querySelector('[data-product-id="'+row.id+'"]');
          if (card) {
            const commercial = card.querySelector(".enterprise-commercial");
            const health = card.querySelector(".enterprise-health");
            if (commercial) commercial.textContent = "Commercial: " + row.commercial_availability +
              (row.commercial_sales_enabled ? " · sales enabled" : " · sales disabled");
            if (health) {
              health.dataset.health = row.connection_health;
              health.textContent = "Connection: " + row.connection_health.toLowerCase().replaceAll("_"," ");
            }
          }
          lines.push(row.name + " | " + row.commercial_availability + " | health=" + row.connection_health +
            (row.health_checked_at ? (" @ " + row.health_checked_at) : " (no probe)"));
          if (row.connection_health === "UNREACHABLE") alerts.push(row.name + " unreachable");
        }
        rememberCatalogProducts(products);
        const grid = document.getElementById("enterprise-module-grid");
        if (grid) grid.dataset.catalogSource = "authenticated";
        catalogStatus.textContent = "Product directory refreshed. Commercial availability is separate from connection health. Mock reference metrics are not shown as live.";
        if (globalFeed) {
          globalFeed.textContent = ["Global discovery / product health",
            "Alerts: " + (alerts.length ? alerts.join("; ") : "none"),
            ...lines].join("\n");
        }
      } catch (_) {
        catalogStatus.textContent = "Product directory unavailable. Connection health unchanged; no mock metrics applied.";
        if (globalFeed) globalFeed.textContent = "Discovery refresh failed. No live metrics shown.";
      } finally { catalogButton.disabled = false; }
    });
  }

  const stripeButton = document.getElementById("enterprise-stripe-refresh");
  const stripeStatus = document.getElementById("enterprise-stripe-status");
  const stripeIds = {
    mode: "enterprise-stripe-mode", orders: "enterprise-stripe-orders",
    subscriptions: "enterprise-stripe-subscriptions", refunds: "enterprise-stripe-refunds",
    customers: "enterprise-stripe-customers", verified: "enterprise-stripe-verified"
  };
  function clearStripe() {
    for (const id of Object.values(stripeIds)) {
      const node = document.getElementById(id);
      if (node) node.textContent = "—";
    }
  }
  if (stripeButton && stripeStatus) {
    stripeButton.addEventListener("click", async () => {
      clearStripe();
      stripeStatus.textContent = "Checking Stripe snapshot...";
      stripeButton.disabled = true;
      try {
        const result = await ownerFetch("/api/nova/work/central-stripe-snapshot");
        if (result.error === "auth") { stripeStatus.textContent = "Sign in with your authorized AMICOR owner account first."; return; }
        if (result.error) throw new Error(result.error);
        const data = result.data;
        if (data?.schema_version !== 1 || data.department !== "central_intelligence" ||
            !["test","live","unconfigured"].includes(data.mode) ||
            data.payment_writes_authorized !== false || data.verified_revenue_cents !== null ||
            data.mock_metrics_as_live !== false) throw new Error("Invalid snapshot");
        const countOrUnknown = (value, unknownFlag) => {
          if (unknownFlag === true) return "unknown";
          if (value === null || value === undefined) return "unknown";
          if (!Number.isSafeInteger(value) || value < 0) throw new Error("Invalid count");
          return String(value);
        };
        document.getElementById(stripeIds.mode).textContent = data.mode;
        document.getElementById(stripeIds.orders).textContent = countOrUnknown(data.orders_count, data.orders_unknown);
        document.getElementById(stripeIds.subscriptions).textContent = countOrUnknown(data.subscriptions_count, data.subscriptions_unknown);
        document.getElementById(stripeIds.refunds).textContent = countOrUnknown(data.refunds_count, data.refunds_unknown);
        document.getElementById(stripeIds.customers).textContent = countOrUnknown(data.customers_count, data.customers_unknown);
        document.getElementById(stripeIds.verified).textContent = "not verified";
        stripeStatus.textContent = [
          "Stripe snapshot — " + data.mode,
          "Duplicates suppressed: " + (Number.isSafeInteger(data.duplicate_ids_suppressed) ? data.duplicate_ids_suppressed : 0),
          "Provider auth: " + (data.provider_authentication_performed === true ? "yes" : "no"),
          "Live and TEST never mixed. Verified revenue remains unset without settlement proof."
        ].join("\n");
      } catch (_) {
        clearStripe();
        stripeStatus.textContent = "Stripe snapshot unavailable. Unknown stays unknown; zeros not invented.";
      } finally { stripeButton.disabled = false; }
    });
  }

  function newIdempotencyKey() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return "idem-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }
  function fillIdempotencyInputs() {
    const commentIdem = document.getElementById("owner-ops-comment-idem");
    const assignIdem = document.getElementById("owner-ops-assign-idem");
    if (commentIdem) commentIdem.value = newIdempotencyKey();
    if (assignIdem) assignIdem.value = newIdempotencyKey();
  }

  let catalogProductsById = {};
  function rememberCatalogProducts(products) {
    catalogProductsById = {};
    if (!Array.isArray(products)) return;
    for (const row of products) {
      if (row && typeof row.id === "string") catalogProductsById[row.id] = row;
    }
  }
  function renderProductDetail(moduleEl) {
    const panel = document.getElementById("enterprise-product-detail");
    if (!panel || !moduleEl) return;
    const productId = moduleEl.dataset.productId || moduleEl.getAttribute("data-product-id");
    const catalog = productId ? catalogProductsById[productId] : null;
    const name = catalog?.name || moduleEl.querySelector("h3")?.textContent || productId || "Product";
    const commercial = catalog?.commercial_availability
      || moduleEl.querySelector(".enterprise-commercial")?.textContent?.replace(/^[^:]+:\s*/, "")
      || moduleEl.dataset.commercial
      || "unknown";
    const health = catalog?.connection_health
      || moduleEl.querySelector(".enterprise-health")?.dataset.health
      || "UNKNOWN";
    const notes = catalog?.notes || moduleEl.dataset.notes || "No catalog notes loaded.";
    panel.textContent = [
      name,
      "Commercial: " + commercial,
      "Connection: " + String(health).toLowerCase().replaceAll("_", " "),
      "Notes: " + notes
    ].join("\n");
  }

  function renderList(target, rows, emptyMessage) {
    if (!target) return;
    if (!Array.isArray(rows) || !rows.length) { target.textContent = emptyMessage; return; }
    target.textContent = rows.map(row => {
      if (row.body) return (row.parent_id ? "↳ " : "") + "[" + row.id + "] " + row.product_id + " · " + row.created_at + "\n" + row.body;
      if (row.title) return "[" + row.id + "] " + row.product_id + " · " + row.priority + " · " + row.status +
        " · agent=" + row.agent_status + " · due=" + (row.due_date || "none") + " · progress=" + row.progress_pct + "%\n" + row.title;
      return "[" + row.id + "] " + row.action + " · " + row.entity_type + "/" + row.entity_id + " · " + row.created_at +
        (row.detail ? ("\n" + row.detail) : "");
    }).join("\n\n");
  }

  function renderThreadedComments(target, rows) {
    if (!target) return;
    if (!Array.isArray(rows) || !rows.length) {
      target.textContent = "No comments yet.";
      target.replaceChildren();
      return;
    }
    const byParent = new Map();
    const roots = [];
    for (const row of rows) {
      const parent = row.parent_id || "";
      if (!byParent.has(parent)) byParent.set(parent, []);
      byParent.get(parent).push(row);
    }
    for (const group of byParent.values()) {
      group.sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
    }
    for (const row of rows) {
      if (!row.parent_id) roots.push(row);
    }
    roots.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
    target.replaceChildren();
    function appendComment(row, depth) {
      const block = document.createElement("div");
      block.className = "owner-ops-comment-thread";
      block.style.marginLeft = (depth * 14) + "px";
      block.dataset.commentId = row.id;
      const line = document.createElement("pre");
      line.className = "enterprise-activity-feed owner-ops-comment-item";
      line.dataset.commentId = row.id;
      line.tabIndex = 0;
      line.textContent = "[" + row.id + "] " + row.product_id + " · " + row.created_at + "\n" + row.body;
      block.appendChild(line);
      const replyBtn = document.createElement("button");
      replyBtn.type = "button";
      replyBtn.className = "secondary owner-ops-comment-reply";
      replyBtn.dataset.commentId = row.id;
      replyBtn.textContent = "Reply";
      block.appendChild(replyBtn);
      target.appendChild(block);
      for (const child of byParent.get(row.id) || []) appendComment(child, depth + 1);
    }
    for (const row of roots) appendComment(row, 0);
  }

  const commentsOut = document.getElementById("owner-ops-comments");
  const assignmentsOut = document.getElementById("owner-ops-assignments");
  const auditOut = document.getElementById("owner-ops-audit");
  const schedulerOut = document.getElementById("owner-ops-scheduler-status");

  let latestAssignments = [];
  async function refreshComments() {
    if (!commentsOut) return;
    commentsOut.textContent = "Loading comments...";
    const result = await ownerFetch("/api/nova/work/owner-ops/comments");
    if (result.error === "auth") { commentsOut.textContent = "Sign in with your authorized AMICOR owner account first."; return; }
    if (result.error) {
      const why = storageDiagnosticLabel(result.detail);
      commentsOut.textContent = why ? ("Comments unavailable (" + why + ").") : "Comments unavailable.";
      return;
    }
    if (result.data?.schema_version !== 1 || !Array.isArray(result.data.comments)) { commentsOut.textContent = "Comments unavailable."; return; }
    renderThreadedComments(commentsOut, result.data.comments);
  }
  async function refreshAssignments() {
    if (!assignmentsOut) return;
    assignmentsOut.textContent = "Loading assignments...";
    const result = await ownerFetch("/api/nova/work/owner-ops/assignments");
    if (result.error === "auth") { assignmentsOut.textContent = "Sign in with your authorized AMICOR owner account first."; return; }
    if (result.error) { assignmentsOut.textContent = "Assignments unavailable."; return; }
    if (result.data?.schema_version !== 1 || !Array.isArray(result.data.assignments)) { assignmentsOut.textContent = "Assignments unavailable."; return; }
    latestAssignments = result.data.assignments;
    renderList(assignmentsOut, latestAssignments, "No assignments yet.");
    const updateSelect = document.querySelector("#owner-ops-assign-update select[name='assignment_id']");
    if (updateSelect) {
      updateSelect.replaceChildren();
      for (const row of latestAssignments) {
        const option = document.createElement("option");
        option.value = row.id;
        option.textContent = row.id + " · " + row.title;
        updateSelect.appendChild(option);
      }
    }
  }
  async function refreshAudit() {
    if (!auditOut) return;
    auditOut.textContent = "Loading audit history...";
    const result = await ownerFetch("/api/nova/work/owner-ops/audit");
    if (result.error === "auth") { auditOut.textContent = "Sign in with your authorized AMICOR owner account first."; return; }
    if (result.error) { auditOut.textContent = "Audit history unavailable."; return; }
    if (result.data?.schema_version !== 1 || !Array.isArray(result.data.events)) { auditOut.textContent = "Audit history unavailable."; return; }
    renderList(auditOut, result.data.events, "No audit events yet.");
  }
  async function refreshScheduler() {
    if (!schedulerOut) return;
    schedulerOut.textContent = "Loading scheduler controls...";
    const result = await ownerFetch("/api/nova/work/owner-ops/summary");
    if (result.error === "auth") { schedulerOut.textContent = "Sign in with your authorized AMICOR owner account first."; return; }
    if (result.error) { schedulerOut.textContent = "Scheduler controls unavailable."; return; }
    const data = result.data;
    if (data?.schema_version !== 1 || typeof data.dispatch_authorized !== "boolean") { schedulerOut.textContent = "Scheduler controls unavailable."; return; }
    const control = data.scheduler || {};
    const evidence = data.scheduler_evidence || {};
    if (control.owner_refresh_is_not_worker_heartbeat !== true && evidence.owner_refresh_is_not_worker_heartbeat !== true) {
      schedulerOut.textContent = "Scheduler controls unavailable.";
      return;
    }
    const durability = data.storage_durability;
    const durabilityLines = durability === "ephemeral"
      ? ["Storage durability: ephemeral (comments and assignments may not survive restarts)."]
      : (durability === "postgresql"
        ? ["Storage durability: postgresql (verified)."]
        : (durability === "postgresql_unverified"
          ? ["Storage durability: postgresql_unverified (schema ready; restart acceptance pending)."]
          : (durability === "persistent" ? ["Storage durability: persistent."] : [])));
    const lastExec = control.last_execution;
    const lastExecLine = lastExec && typeof lastExec === "object"
      ? ("Last execution: " + (lastExec.job || "unknown") + " / " + (lastExec.status || "unknown") + " @ " + (lastExec.finished_at || lastExec.started_at || "unknown"))
      : "Last execution: none observed";
    const progress = control.progress;
    const progressLine = progress && typeof progress === "object"
      ? ("Progress: observed=" + (progress.observed ?? "n/a") + " qualified=" + (progress.qualified ?? "n/a") + " held=" + (progress.held ?? "n/a") + " errors=" + (progress.errors ?? "n/a"))
      : "Progress: none recorded";
    schedulerOut.textContent = [
      "Scheduler controls — recording only",
      ...durabilityLines,
      "Paused: " + (control.paused === true ? "yes" : "no"),
      "Last heartbeat: " + (control.last_heartbeat_at || "none"),
      "Heartbeat source: " + (control.heartbeat_source || evidence.heartbeat_source || "none"),
      lastExecLine,
      "Next run recorded: " + (control.next_run_at || "none"),
      "Next run source: " + (control.next_run_source || evidence.next_run_source || "none"),
      "Running now: " + (control.running === true ? "yes" : "no"),
      progressLine,
      "Failures observed: " + (typeof control.failure_count === "number" ? control.failure_count : 0),
      "Worker activity verified: " + (control.worker_activity_verified === true ? "yes" : "no"),
      "Owner refresh is not a worker heartbeat: true",
      "Dispatch authorized: false"
    ].join("\n");
  }

  document.getElementById("owner-ops-comments-refresh")?.addEventListener("click", () => { refreshComments().catch(() => {}); });
  document.getElementById("owner-ops-assignments-refresh")?.addEventListener("click", () => { refreshAssignments().catch(() => {}); });
  document.getElementById("owner-ops-audit-refresh")?.addEventListener("click", () => {
    refreshAudit().catch(() => {});
    refreshScheduler().catch(() => {});
  });

  fillIdempotencyInputs();

  document.getElementById("owner-ops-comment-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const commentIdem = document.getElementById("owner-ops-comment-idem");
    if (commentIdem && !commentIdem.value) commentIdem.value = newIdempotencyKey();
    const body = {
      product_id: document.getElementById("owner-ops-comment-product")?.value,
      body: document.getElementById("owner-ops-comment-body")?.value,
      parent_id: document.getElementById("owner-ops-comment-parent")?.value || null,
      idempotency_key: commentIdem?.value
    };
    const result = await ownerFetch("/api/nova/work/owner-ops/comments", { method: "POST", body });
    if (result.error === "auth") { if (commentsOut) commentsOut.textContent = "Sign in required."; return; }
    if (result.error) {
      const why = storageDiagnosticLabel(result.detail);
      if (commentsOut) commentsOut.textContent = why ? ("Comment not saved (" + why + ").") : "Comment not saved.";
      return;
    }
    const commentBody = document.getElementById("owner-ops-comment-body");
    if (commentBody) commentBody.value = "";
    const parentInput = document.getElementById("owner-ops-comment-parent");
    if (parentInput) parentInput.value = "";
    if (commentIdem) commentIdem.value = newIdempotencyKey();
    await refreshComments();
    await refreshAudit();
  });
  document.getElementById("owner-ops-assignment-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const assignIdem = document.getElementById("owner-ops-assign-idem");
    if (assignIdem && !assignIdem.value) assignIdem.value = newIdempotencyKey();
    const body = {
      product_id: document.getElementById("owner-ops-assign-product")?.value,
      title: document.getElementById("owner-ops-assign-title")?.value,
      priority: document.getElementById("owner-ops-assign-priority")?.value,
      due_date: document.getElementById("owner-ops-assign-due")?.value || null,
      idempotency_key: assignIdem?.value
    };
    const result = await ownerFetch("/api/nova/work/owner-ops/assignments", { method: "POST", body });
    if (result.error === "auth") { if (assignmentsOut) assignmentsOut.textContent = "Sign in required."; return; }
    if (result.error) {
      const why = storageDiagnosticLabel(result.detail);
      if (assignmentsOut) assignmentsOut.textContent = why ? ("Assignment not saved (" + why + ").") : "Assignment not saved.";
      return;
    }
    const assignTitle = document.getElementById("owner-ops-assign-title");
    if (assignTitle) assignTitle.value = "";
    if (assignIdem) assignIdem.value = newIdempotencyKey();
    await refreshAssignments();
    await refreshAudit();
  });

  function bindCommentThreadInteractions() {
    if (!commentsOut) return;
    const parentInput = document.getElementById("owner-ops-comment-parent");
    commentsOut.addEventListener("click", (event) => {
      const target = event.target;
      const commentId = target?.dataset?.commentId;
      if (!commentId || !parentInput) return;
      if (target.classList?.contains("owner-ops-comment-reply") || target.classList?.contains("owner-ops-comment-item")) {
        parentInput.value = commentId;
        document.getElementById("owner-ops-comment-body")?.focus();
      }
    });
  }
  bindCommentThreadInteractions();

  function ensureAssignmentUpdateControls() {
    if (document.getElementById("owner-ops-assign-update")) return;
    const host = document.getElementById("owner-ops-assignments")?.parentElement;
    if (!host) return;
    const wrapper = document.createElement("div");
    wrapper.id = "owner-ops-assign-update";
    wrapper.innerHTML =
      "<h4>Update assignment</h4>" +
      "<label>Assignment <select name=\"assignment_id\"></select></label>" +
      "<label>Status <select name=\"status\"><option>open</option><option>in_progress</option><option>blocked</option><option>done</option><option>cancelled</option></select></label>" +
      "<label>Agent status <select name=\"agent_status\"><option>unassigned</option><option>queued</option><option>running</option><option>waiting_owner</option><option>failed</option><option>paused</option></select></label>" +
      "<label>Progress % <input name=\"progress_pct\" type=\"number\" min=\"0\" max=\"100\" value=\"0\"/></label>" +
      "<button type=\"button\" class=\"secondary\" id=\"owner-ops-assign-update-btn\">Apply update</button>";
    host.appendChild(wrapper);
    document.getElementById("owner-ops-assign-update-btn")?.addEventListener("click", async () => {
      const root = document.getElementById("owner-ops-assign-update");
      const assignmentId = root?.querySelector("select[name='assignment_id']")?.value;
      if (!assignmentId) {
        if (assignmentsOut) assignmentsOut.textContent = "No assignment selected.";
        return;
      }
      const status = root.querySelector("select[name='status']")?.value;
      const agentStatus = root.querySelector("select[name='agent_status']")?.value;
      const progressRaw = root.querySelector("input[name='progress_pct']")?.value;
      const progressPct = Number.parseInt(progressRaw, 10);
      const result = await ownerFetch("/api/nova/work/owner-ops/assignments/" + assignmentId, {
        method: "PATCH",
        body: {
          status,
          agent_status: agentStatus,
          progress_pct: Number.isFinite(progressPct) ? progressPct : undefined
        }
      });
      if (result.error) {
        if (assignmentsOut) assignmentsOut.textContent = "Assignment update rejected.";
        return;
      }
      await refreshAssignments();
      await refreshAudit();
    });
  }
  ensureAssignmentUpdateControls();

  if (typeof document.querySelectorAll === "function") {
    document.querySelectorAll(".enterprise-module").forEach((moduleEl) => {
      moduleEl.addEventListener("click", (event) => {
        if (event.target.closest && event.target.closest("a")) return;
        renderProductDetail(moduleEl);
      });
    });
  }

  async function setSchedulerPaused(paused) {
    const result = await ownerFetch("/api/nova/work/owner-ops/scheduler-control", {
      method: "POST", body: { paused: !!paused }
    });
    if (result.error === "auth") { if (schedulerOut) schedulerOut.textContent = "Sign in required."; return; }
    if (result.error || typeof result.data?.dispatch_authorized !== "boolean") {
      if (schedulerOut) schedulerOut.textContent = "Scheduler control rejected. No dispatch performed.";
      return;
    }
    await refreshScheduler();
    await refreshAudit();
  }
  document.getElementById("owner-ops-scheduler-pause")?.addEventListener("click", () => { setSchedulerPaused(true).catch(() => {}); });
  document.getElementById("owner-ops-scheduler-resume")?.addEventListener("click", () => { setSchedulerPaused(false).catch(() => {}); });

  function renderDivision(target, division) {
    if (!target) return;
    if (!division) {
      target.textContent = "Division unavailable.";
      return;
    }
    const rows = Array.isArray(division.assignments) ? division.assignments : [];
    const lines = [
      division.name || "Division",
      "Assignments: " + (Number.isInteger(division.assignment_count) ? division.assignment_count : rows.length),
      rows.length ? rows.slice(0, 8).map((row) => {
        return "- " + (row.title || "Untitled") + " [" + (row.status || "unknown") + "/" + (row.agent_status || "unassigned") + "]";
      }).join("\n") : "No assignments yet."
    ];
    target.textContent = lines.join("\n");
  }

  async function refreshHeadquarters() {
    const out = document.getElementById("enterprise-hq-output");
    const acq = document.getElementById("enterprise-acquisition-output");
    const agents = document.getElementById("enterprise-agents-output");
    const rev = document.getElementById("enterprise-revenue-division-output");
    const dev = document.getElementById("enterprise-development-division-output");
    if (!requireOwnerAuthorized(out)) return;
    if (out) out.textContent = "Loading headquarters...";
    const result = await ownerFetch("/api/nova/work/enterprise/headquarters");
    if (result.error) {
      if (out) out.textContent = ownerAuthMessage(result.error);
      return;
    }
    if (result.data?.fabricated !== false || result.data?.owner_authentication_performed !== true) {
      if (out) out.textContent = "Headquarters unavailable.";
      return;
    }
    const data = result.data;
    const objective = data.objective;
    const progress = data.progress || {};
    const lines = [
      "Mode: " + (data.mode || "unknown"),
      "Primary objective: " + (objective?.title || "Not activated"),
      "Objective status: " + (objective?.status || "unknown"),
      "Deadline: " + (objective?.deadline || progress.deadline || "unknown"),
      "Days remaining: " + (Number.isInteger(progress.days_remaining) ? progress.days_remaining : "unknown"),
      "Verified paying customers: " + (progress.verified_paying_customers == null ? "unknown" : progress.verified_paying_customers),
      "Genuine customers acquired: " + (data.genuine_customers_acquired == null ? "unknown" : data.genuine_customers_acquired),
      "Verified payments: " + (data.verified_payments == null ? "unknown" : data.verified_payments),
      "Creating assignment is not execution: " + String(data.owner_ops?.creating_assignment_is_not_execution === true)
    ];
    if (out) out.textContent = lines.join("\n");
    if (acq) {
      const acquisition = data.acquisition || {};
      acq.textContent = [
        "Stage: " + (acquisition.current_stage == null ? "not started" : acquisition.current_stage + " — " + (acquisition.current_stage_label || "")),
        "Status: " + (acquisition.pipeline_status || "unknown"),
        "Daily qualified contact target: " + (acquisition.daily_qualified_contact_target || 20),
        "Mass outreach authorized: " + String(acquisition.mass_outreach_authorized === true),
        "Buyer responses: " + (acquisition.buyer_responses == null ? "none recorded" : acquisition.buyer_responses),
        "Fabricated: " + String(acquisition.fabricated === true)
      ].join("\n");
    }
    renderDivision(rev, data.owner_ops?.divisions?.revenue_acquisition);
    renderDivision(dev, data.owner_ops?.divisions?.product_development);
    if (agents && data.agents) {
      agents.textContent = [
        "Connected: " + (data.agents.connected_count ?? "unknown"),
        "Disconnected / display-only: " + (data.agents.disconnected_count ?? "unknown"),
        "Cursor control claimed: " + String(data.agents.cursor_control_claimed === true),
        "Dispatch enabled: " + String(data.agents.dispatch_authorized === true),
        (data.agents.connected_agents || []).slice(0, 10).map((row) => {
          return "- " + row.name + " (" + row.connection + ", " + (row.division || "n/a") + ")";
        }).join("\n")
      ].join("\n");
    }
  }

  document.getElementById("enterprise-hq-ensure")?.addEventListener("click", async () => {
    const out = document.getElementById("enterprise-hq-output");
    if (!requireOwnerAuthorized(out)) return;
    if (out) out.textContent = "Activating primary objective...";
    const result = await ownerFetch("/api/nova/work/enterprise/objectives/ensure-primary", { method: "POST", body: {} });
    if (result.error) {
      if (out) out.textContent = ownerAuthMessage(result.error);
      return;
    }
    if (result.data?.creating_assignment_is_not_execution !== true) {
      if (out) out.textContent = "Objective activation unavailable.";
      return;
    }
    await refreshHeadquarters();
    await refreshAssignments();
  });
  document.getElementById("enterprise-hq-refresh")?.addEventListener("click", () => { refreshHeadquarters().catch(() => {}); });
  document.getElementById("enterprise-ops-cycle")?.addEventListener("click", async () => {
    const out = document.getElementById("enterprise-hq-output");
    if (!requireOwnerAuthorized(out)) return;
    if (out) out.textContent = "Running operations cycle...";
    const result = await ownerFetch("/api/nova/work/enterprise/ops-cycle", { method: "POST", body: {} });
    if (result.error) {
      if (out) out.textContent = ownerAuthMessage(result.error);
      return;
    }
    if (out) {
      out.textContent = [
        "Ops cycle: " + (result.data?.status || "unknown"),
        "Depends on ChatGPT/Cursor open: " + String(result.data?.depends_on_chatgpt_or_cursor_open === true),
        "Assignments created: " + ((result.data?.assignments_created || []).length),
        "Dispatch authorized: " + String(result.data?.dispatch_authorized === true),
        "External submission authorized: " + String(result.data?.external_submission_authorized === true)
      ].join("\n");
    }
    await refreshHeadquarters();
  });
  document.getElementById("enterprise-marketing-refresh")?.addEventListener("click", async () => {
    const out = document.getElementById("enterprise-marketing-output");
    if (!requireOwnerAuthorized(out)) return;
    if (out) out.textContent = "Loading marketing command...";
    const result = await ownerFetch("/api/nova/work/enterprise/marketing");
    if (result.error) {
      if (out) out.textContent = ownerAuthMessage(result.error);
      return;
    }
    if (result.data?.fabricated !== false) {
      if (out) out.textContent = "Marketing command unavailable.";
      return;
    }
    const channels = Array.isArray(result.data.channels) ? result.data.channels : [];
    const campaigns = Array.isArray(result.data.campaigns) ? result.data.campaigns : [];
    out.textContent = [
      "Paid ads activation authorized: " + String(result.data.paid_ads_activation_authorized === true),
      "Mass outreach authorized: " + String(result.data.mass_outreach_authorized === true),
      "Channels: " + channels.length,
      channels.slice(0, 8).map((row) => "- " + row.channel + ": " + row.status).join("\n"),
      "Campaigns: " + campaigns.length,
      campaigns.slice(0, 5).map((row) => "- " + row.title + " [" + row.status + "] $" + ((row.budget_cents || 0) / 100).toFixed(2)).join("\n") || "No campaigns yet."
    ].join("\n");
  });

  if (typeof window !== "undefined") {
    window.AmiCorCentralOwnerOps = { newIdempotencyKey, refreshHeadquarters };
  }
})();
