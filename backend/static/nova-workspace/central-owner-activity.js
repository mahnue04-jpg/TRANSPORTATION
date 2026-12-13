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
                     lead_summary_review:"Commercial Lead Intelligence",
                     growth_audit_review:"Supervised Growth Audit",
                     growth_audit_intake:"Growth Audit Intake",
                     growth_audit_delivery:"Growth Audit Delivery",
                     growth_creative_bridge:"Growth→Creative Bridge",
                     growth_hosted_audit_delivery:"Hosted Audit Delivery"};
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
    search_review:["Search review","Search observations","Qualified (not measured)","Improvement candidates"],
    growth_audit_review:["Growth audit review","Pages observed","Qualified (not measured)","Packages held for owner review"],
    growth_audit_intake:["Growth audit intake","Intake records observed","Qualified (not measured)","Records held for owner review"],
    growth_audit_delivery:["Growth audit delivery","Delivery packages observed","Qualified (not measured)","Packages held for owner review"],
    growth_creative_bridge:["Growth→Creative bridge","Bridge packages observed","Qualified (not measured)","Packages held for Creative owner review"],
    growth_hosted_audit_delivery:["Hosted audit delivery","Delivery packages observed","Qualified (not measured)","Packages held for owner delivery review"]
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
          (["lead_summary_review","revenue_review","growth_audit_review","growth_audit_intake","growth_audit_delivery","growth_creative_bridge","growth_hosted_audit_delivery"].includes(key) && counts.held!==counts.observed))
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
        const acceptance = data.customer_acceptance_dashboard;
        let acceptanceLine = "Customer acceptance dashboard: Unavailable";
        if (acceptance && typeof acceptance === "object" && !Array.isArray(acceptance) &&
            acceptance.independently_verified === false && acceptance.production_ready === false &&
            acceptance.billing_authorized === false && acceptance.email_blast_authorized === false &&
            (acceptance.status === "RECORDED_UNVERIFIED" || acceptance.status === "UNAVAILABLE")) {
          acceptanceLine = "Customer acceptance dashboard: " + acceptance.status + " (staging, unverified)";
        }
        const readiness = data.commercial_readiness;
        let readinessLine = "Commercial readiness: Unavailable";
        if (readiness && typeof readiness === "object" && !Array.isArray(readiness) &&
            readiness.independently_verified === false && readiness.production_ready === false &&
            readiness.stripe_live_authorized === false && readiness.billing_authorized === false &&
            readiness.stripe_mode === "TEST" && readiness.status === "STAGING_PREPARE_ONLY") {
          readinessLine = "Commercial readiness: STAGING_PREPARE_ONLY (TEST $49/$99)";
        }
        const bridgeStatus = data.growth_creative_bridge_status || data.bridge_status;
        let bridgeLine = "Growth→Creative bridge: Unavailable";
        if (bridgeStatus === "RECORDED_UNVERIFIED" || bridgeStatus === "UNAVAILABLE") {
          bridgeLine = "Growth→Creative bridge: " + bridgeStatus + " (prepare-only)";
        }
        const hostedStatus = data.growth_hosted_audit_delivery_status;
        let hostedLine = "Hosted audit delivery: Unavailable";
        if (hostedStatus === "RECORDED_UNVERIFIED" || hostedStatus === "UNAVAILABLE") {
          hostedLine = "Hosted audit delivery: " + hostedStatus + " (prepare-only)";
        }
        const director = (data.commercial_readiness && data.commercial_readiness.creative_director_integration)
          || (data.customer_acceptance_dashboard && data.customer_acceptance_dashboard.creative_director_integration)
          || null;
        let directorLine = "Creative Director import: Unavailable";
        if (director && typeof director === "object" && !Array.isArray(director) &&
            director.paid_generation_authorized === false &&
            director.publication_authorized === false &&
            typeof director.import_endpoint === "string" &&
            director.compatible_with === "nova_ai_creative_director") {
          directorLine = "Creative Director import: " +
            (director.status || "prepare-only") +
            " → " + director.import_endpoint + " (prepare-only)";
        }
        setActivityStatus([
          "Commerce & Growth — authenticated staging records",
          "Recent records: " + data.recent_record_count,
          "Completed: " + counts.SUCCEEDED,
          "Failed: " + counts.FAILED,
          "Running records: " + counts.RUNNING,
          acceptanceLine,
          readinessLine,
          bridgeLine,
          hostedLine,
          directorLine,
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
      if (!data || !fields.every(([key]) => Number.isSafeInteger(data[key]) && data[key] >= 0)) {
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
})();
