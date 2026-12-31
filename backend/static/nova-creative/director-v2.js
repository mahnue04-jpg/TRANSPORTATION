(function () {
  var SESSION_KEY = "amicor_nova_creative_director_v2_session";
  var POLL_MS = 4000;
  var AUTH_RECOVERED = "amicor:session-recovered";
  var AUTH_INVALID = "amicor:session-invalid";
  var sessionId = "";
  var lastState = null;
  var pollTimer = null;
  var listenersBound = false;
  var authBound = false;
  var requestGeneration = 0;
  var abortController = null;
  var lastSafeAction = "";
  var objectUrls = [];
  var inFlightCount = 0;
  var speechBound = false;
  var pendingFullLength = false;
  var META_ACTIONS = { retry: true, back: true, cancel: true, pause: true };

  function $(id) { return document.getElementById(id); }
  function token() {
    try {
      var identity = JSON.parse(localStorage.getItem("amicor_identity") || "null");
      if (identity && identity.accessToken) return identity.accessToken;
    } catch (err) {}
    return localStorage.getItem("amicor_nova_creative_token") || "";
  }
  function bumpGeneration() {
    requestGeneration += 1;
    inFlightCount = 0;
    if (abortController && typeof abortController.abort === "function") {
      try { abortController.abort(); } catch (err) {}
    }
    abortController = typeof AbortController !== "undefined" ? new AbortController() : null;
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
    return requestGeneration;
  }
  function isCurrent(generation) {
    return generation === requestGeneration;
  }
  function revokeObjectUrls() {
    objectUrls.forEach(function (url) {
      try { URL.revokeObjectURL(url); } catch (err) {}
    });
    objectUrls = [];
  }
  function setStatus(text) {
    var node = $("director-v2-status");
    if (node) node.textContent = text || "";
  }
  function setGuidancePlain(nextText, whyText, downloadText) {
    var nextNode = $("director-v2-next-action");
    var whyNode = $("director-v2-guidance");
    var helpNode = $("director-v2-download-help");
    if (nextNode) nextNode.textContent = nextText || "";
    if (whyNode) whyNode.textContent = whyText || "";
    if (helpNode) {
      if (downloadText) {
        helpNode.hidden = false;
        helpNode.textContent = downloadText;
      } else {
        helpNode.hidden = true;
        helpNode.textContent = "";
      }
    }
  }
  function syncStudioProjectLabel(state) {
    var label = $("active-project-label");
    if (!label) return;
    if (!token()) {
      label.textContent = "Sign in to use Creative Studio.";
      return;
    }
    var title = state && (state.title || (state.plan && state.plan.title) || "");
    var projectId = state && state.studio_project_id;
    if (projectId && title) {
      label.textContent = "Active Director project: " + title + ".";
      return;
    }
    if (projectId) {
      label.textContent = "Active Director project selected.";
      return;
    }
    if (state && state.id) {
      label.textContent = "Director session restored. Create a private project when the plan is ready.";
      return;
    }
    label.textContent = "No Director project yet. Start a project or choose a type.";
  }
  function clearPanelUi(signedOut) {
    revokeObjectUrls();
    var artifactsHost = $("director-v2-artifacts");
    if (artifactsHost) {
      var player = artifactsHost.querySelector("video");
      if (player) player.remove();
    }
    lastState = null;
    lastSafeAction = "";
    renderCategories([]);
    renderStages([]);
    renderShotPlan(null);
    renderArtifacts([]);
    var missing = $("director-v2-missing");
    if (missing) missing.textContent = "";
    pendingFullLength = false;
    var input = $("director-v2-input");
    if (input) input.value = "";
    var nextBtn = $("director-v2-next");
    if (nextBtn) {
      nextBtn.hidden = true;
      nextBtn.textContent = "Continue";
      nextBtn.disabled = false;
    }
    setControlEnabled("director-v2-back", false);
    setControlEnabled("director-v2-retry", false);
    setControlEnabled("director-v2-cancel", false);
    var retry = $("director-v2-retry");
    if (retry) retry.hidden = true;
    if (signedOut) {
      var panel = $("director-v2-panel");
      if (panel) panel.hidden = true;
      setGuidancePlain("Sign in, then start a project.", "", "");
      setStatus("");
      syncStudioProjectLabel(null);
    } else {
      setGuidancePlain("Start a project or choose what you want to make.", "", "");
      setStatus("");
      syncStudioProjectLabel(null);
    }
  }
  function teardown(options) {
    options = options || {};
    bumpGeneration();
    sessionId = "";
    if (!options.keepStoredSession) {
      try { localStorage.removeItem(SESSION_KEY); } catch (err) {}
    }
    clearPanelUi(!!options.signedOut);
  }
  function showPanel() {
    var panel = $("director-v2-panel");
    if (!panel) return;
    panel.hidden = false;
    panel.setAttribute("aria-busy", "false");
    var intel = $("director-v2-intelligence");
    if (intel) intel.textContent = "Built-in AMICOR templates. Live AI BLOCKED. Not live model intelligence. Paid generation stays off.";
  }
  function setBusy(busy) {
    var panel = $("director-v2-panel");
    if (panel) panel.setAttribute("aria-busy", busy ? "true" : "false");
  }
  function setControlEnabled(id, on) {
    var node = $(id);
    if (!node) return;
    node.disabled = !on;
    node.setAttribute("aria-disabled", on ? "false" : "true");
  }
  async function api(path, options) {
    options = options || {};
    var generation = options.generation != null ? options.generation : requestGeneration;
    var headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (token()) headers.Authorization = "Bearer " + token();
    var fetchOpts = { method: options.method || "GET", headers: headers };
    if (abortController && abortController.signal) fetchOpts.signal = abortController.signal;
    if (options.body) fetchOpts.body = JSON.stringify(options.body);
    var res;
    try {
      var shared = typeof window !== "undefined" ? window.AmiCorSession : null;
      if (shared && typeof shared.authFetch === "function") {
        res = await shared.authFetch(path, fetchOpts);
      } else {
        res = await fetch(path, fetchOpts);
      }
    } catch (err) {
      if (!isCurrent(generation)) return { __stale: true, generation: generation };
      if (err && err.name === "AbortError") return { __stale: true, generation: generation, aborted: true };
      throw err;
    }
    var body = null;
    try { body = await res.json(); } catch (err) { body = null; }
    if (!isCurrent(generation)) return { __stale: true, generation: generation };
    if (!res.ok) {
      var detail = (body && (body.detail || body.message || body.error)) || "";
      if (typeof detail === "object") {
        try { detail = JSON.stringify(detail); } catch (err) { detail = ""; }
      }
      var error = new Error(detail || ("Director request failed (" + res.status + ")."));
      error.status = res.status;
      error.code = (body && (body.code || body.error_code)) || "";
      error.body = body;
      if (res.status === 401) {
        teardown({ signedOut: true, keepStoredSession: true });
      }
      throw error;
    }
    return body;
  }
  function nextActionOf(state) {
    if (!state) return "";
    if (state.guidance && state.guidance.next_action) return String(state.guidance.next_action);
    return String(state.next_action || "");
  }
  function nextActionLabelOf(state) {
    if (state && state.guidance && state.guidance.next_action_label) {
      return String(state.guidance.next_action_label);
    }
    var action = nextActionOf(state);
    if (action === "download") return "Download your private file. It is not published.";
    if (action === "choose_category") return "Choose what you want to make.";
    return action ? action.replace(/_/g, " ") : "Start a project or choose a type.";
  }
  function continueButtonLabel(state) {
    var action = nextActionOf(state);
    if (action === "download" || action === "resume_or_export") return "Download private file";
    if (action === "export_deliverable") return "Prepare private download";
    if (action === "start_local_preview") return "Start local preview";
    if (action === "create_project") return "Create private project";
    if (action === "acknowledge_rights") return "Confirm rights";
    if (action === "assign_media") return "Import original media";
    if (action === "update_plan") return "Update plan";
    if (action === "generate_script") return "Create script";
    if (action === "generate_storyboard") return "Create storyboard";
    if (action === "revise_scene") return "Edit this scene";
    if (action === "validate_missing") return "Add missing items";
    if (action === "propose_soundtrack") return "Propose local soundtrack";
    if (action === "poll_status") return "Refresh status";
    if (action === "resume") return "Continue saved project";
    if (!state || !state.id) return "Start a project";
    return "Continue";
  }
  function downloadHelpText(state) {
    var action = nextActionOf(state);
    var delivered = state && (state.stage === "delivered" || state.stage === "export_ready" || action === "download" || action === "resume_or_export");
    var hasFile = !!(state && state.artifacts && state.artifacts.length);
    if (!delivered && !hasFile) return "";
    return "Your file stays on this private account. Use Download private file. Playback stays in this browser. Nothing is published.";
  }
  function renderGuidance(state) {
    if (!state) {
      setGuidancePlain("Start a project or choose what you want to make.", "", "");
      return;
    }
    var nextLabel = nextActionLabelOf(state);
    var why = (state.guidance && state.guidance.why_needed) || "";
    var missing = (state.missing || (state.guidance && state.guidance.missing) || []).filter(Boolean);
    if (missing.length) {
      why = (why ? why + " " : "") + "Still needed: " + missing.join(", ") + ".";
    }
    if (state.status === "failed") {
      why = (why ? why + " " : "") + "The last step failed. Use Retry for the safe step, or Back to edit the previous stage.";
    }
    if (state.status === "cancelled") {
      why = (why ? why + " " : "") + "In-progress work was cancelled. Accepted files were kept.";
    }
    setGuidancePlain(nextLabel, why, downloadHelpText(state));
    var missingNode = $("director-v2-missing");
    if (missingNode) missingNode.textContent = missing.length ? ("Missing: " + missing.join(", ")) : "";
  }
  function renderCategories(rows) {
    var host = $("director-v2-category-list");
    if (!host) return;
    host.innerHTML = "";
    (rows || []).forEach(function (row) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "director-v2-category";
      button.dataset.category = row.id;
      button.setAttribute("aria-pressed", lastState && lastState.category === row.id ? "true" : "false");
      button.textContent = row.label || row.id;
      button.addEventListener("click", function () {
        chooseCategory(row.id);
      });
      host.appendChild(button);
    });
  }
  function renderStages(rows) {
    var host = $("director-v2-stages");
    if (!host) return;
    host.innerHTML = "";
    (rows || []).forEach(function (row) {
      var item = document.createElement("li");
      item.className = "director-v2-stage";
      item.dataset.status = row.status || "not_started";
      item.textContent = row.label || row.id;
      host.appendChild(item);
    });
  }
  function renderShotPlan(state) {
    var host = $("director-v2-shot-plan");
    if (!host) return;
    host.innerHTML = "";
    var shots = (state && state.plan && state.plan.shots) || [];
    shots.forEach(function (row) {
      var item = document.createElement("li");
      item.className = "director-v2-stage";
      item.dataset.status = "planned";
      var kind = row.kind || "medium";
      var beat = row.story_beat || "";
      var env = row.environment || "";
      var cue = row.line || row.caption || "";
      item.textContent = "Shot " + (row.index || "") + " · " + kind + (beat ? " · " + beat : "") + (env ? " · " + env : "") + (cue ? " · " + String(cue).slice(0, 72) : "");
      host.appendChild(item);
    });
  }
  function isVideoArtifact(row) {
    var kind = String((row && (row.kind || row.type || row.media_type)) || "").toLowerCase();
    var name = String((row && (row.name || row.filename || "")) || "").toLowerCase();
    return kind.indexOf("video") >= 0 || kind === "mp4" || /\.mp4($|\?)/.test(name);
  }
  function fileArtifactName(row) {
    return row && (row.name || row.filename) ? String(row.name || row.filename) : "";
  }
  function artifactFileList(host) {
    var list = host.querySelector("[data-director-files]");
    if (!list) {
      list = document.createElement("div");
      list.setAttribute("data-director-files", "");
      host.insertBefore(list, host.firstChild);
    }
    return list;
  }
  function qualityLabel(state) {
    var klass = state && state.quality_class ? String(state.quality_class) : "draft_placeholder";
    if (klass === "user_imported") return "User-imported original media. Not cinematic photoreal.";
    if (klass === "locally_rendered") return "Locally rendered original score or stills. Not a licensed catalog.";
    return "Draft placeholder. Import original media to replace the labeled geometric preview.";
  }
  function renderLibrary(state) {
    var quality = $("director-v2-quality");
    if (quality) quality.textContent = qualityLabel(state);
    var host = $("director-v2-library-list");
    if (!host) return;
    host.innerHTML = "";
    ((state && state.library) || []).forEach(function (row) {
      var chip = document.createElement("span");
      chip.className = "director-v2-chip";
      chip.textContent = (row.role || "file") + ": " + (row.name || row.id || "imported");
      host.appendChild(chip);
    });
  }
  async function uploadLibrary() {
    var generation = requestGeneration;
    await ensureSession(generation);
    if (!isCurrent(generation) || !sessionId) return;
    var input = $("director-v2-library-file");
    var role = $("director-v2-library-role");
    var authorized = $("director-v2-library-authorized");
    if (!input || !input.files || !input.files[0]) {
      setStatus("Choose an original still, footage, or authorized audio first.");
      return;
    }
    var body = new FormData();
    body.append("file", input.files[0]);
    body.append("role", (role && role.value) || "product");
    body.append("authorized", authorized && authorized.checked ? "true" : "false");
    var headers = {};
    if (token()) headers.Authorization = "Bearer " + token();
    var fetchOpts = { method: "POST", headers: headers, body: body };
    if (abortController && abortController.signal) fetchOpts.signal = abortController.signal;
    var path = "/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/library";
    var shared = typeof window !== "undefined" ? window.AmiCorSession : null;
    var res = shared && typeof shared.authFetch === "function"
      ? await shared.authFetch(path, fetchOpts)
      : await fetch(path, fetchOpts);
    var presented = null;
    try { presented = await res.json(); } catch (err) { presented = null; }
    if (!isCurrent(generation)) return;
    if (!res.ok) {
      var detail = (presented && (presented.detail || presented.message)) || ("Import failed (" + res.status + ").");
      if (typeof detail === "object") {
        try { detail = JSON.stringify(detail); } catch (err) { detail = "Import failed."; }
      }
      var error = new Error(detail || "Import failed.");
      error.status = res.status;
      throw error;
    }
    applyState(presented);
    if (presented && presented.action_result && presented.action_result.message) {
      setStatus(presented.action_result.message);
    }
  }
  function renderArtifacts(rows) {
    var host = $("director-v2-artifacts");
    if (!host) return;
    var list = artifactFileList(host);
    list.innerHTML = "";
    (rows || []).forEach(function (row) {
      var name = fileArtifactName(row);
      if (!name) return;
      var link = document.createElement("button");
      link.type = "button";
      link.className = "director-v2-chip";
      link.textContent = "Download " + (row.title || name);
      link.addEventListener("click", function () {
        downloadArtifact(row).catch(function (err) {
          setStatus((err && err.message) || "Private download failed.");
        });
      });
      list.appendChild(link);
    });
  }
  function updateControls(state) {
    var nextBtn = $("director-v2-next");
    var retryBtn = $("director-v2-retry");
    var hasSession = !!(state && state.id);
    var cancelled = !!(state && state.status === "cancelled");
    var busy = !!(state && state.stage === "rendering" && state.status === "in_progress");
    if (nextBtn) {
      nextBtn.hidden = !hasSession;
      nextBtn.textContent = continueButtonLabel(state);
      nextBtn.disabled = !hasSession || busy;
    }
    var board = (state && state.stage_board) || [];
    var canGoBack = board.some(function (row) { return row.status === "completed"; });
    var retryable = !!(pendingFullLength || (state && (state.status === "failed" || (state.jobs || []).some(function (job) {
      return job.status === "ERROR" && !META_ACTIONS[job.kind];
    }))));
    setControlEnabled("director-v2-back", hasSession && canGoBack && !busy);
    if (retryBtn) {
      retryBtn.hidden = !retryable;
      retryBtn.disabled = !retryable;
      retryBtn.setAttribute("aria-disabled", retryable ? "false" : "true");
    }
    setControlEnabled("director-v2-cancel", hasSession && !cancelled && (busy || inFlightCount > 0));
  }
  function applyState(state) {
    lastState = state || null;
    if (state && state.id) {
      sessionId = state.id;
      try { localStorage.setItem(SESSION_KEY, sessionId); } catch (err) {}
    }
    if (state && state.action_result && state.action_result.full_length === true) {
      pendingFullLength = false;
    } else if (state && state.category === "movie" && state.pending_full_length) {
      pendingFullLength = true;
    }
    renderGuidance(state);
    renderStages((state && state.stage_board) || []);
    renderShotPlan(state);
    renderArtifacts((state && state.artifacts) || []);
    renderLibrary(state);
    updateControls(state);
    syncStudioProjectLabel(state);
    document.querySelectorAll(".director-v2-category").forEach(function (node) {
      node.setAttribute("aria-pressed", state && state.category === node.dataset.category ? "true" : "false");
    });
    if (state && state.mode && $("director-v2-mode")) $("director-v2-mode").value = state.mode;
    var chat = (state && state.chat) || [];
    var lastAssistant = chat.filter(function (row) { return row.role === "assistant"; }).pop();
    if (pendingFullLength) {
      setStatus("Full-length movie export requested. Continue or Retry retries it. Cancel drops it.");
    } else if (state && state.status === "failed") {
      setStatus(state.guidance && state.guidance.recovery ? state.guidance.recovery : "The last step failed.");
    } else if (lastAssistant && lastAssistant.text) {
      setStatus(String(lastAssistant.text).slice(0, 280));
    } else if (state && state.action_result && state.action_result.message) {
      setStatus(state.action_result.message);
    }
  }
  async function restoreOrStatus(generation) {
    var status = await api("/api/nova/creative/director/v2/status", { generation: generation });
    if (status && status.__stale) return status;
    renderCategories(status.categories || []);
    if (status && status.enabled === false) return status;
    var stored = "";
    try { stored = localStorage.getItem(SESSION_KEY) || ""; } catch (err) { stored = ""; }
    if (stored) {
      try {
        var restored = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(stored), { generation: generation });
        if (restored && restored.__stale) return restored;
        applyState(restored);
        return restored;
      } catch (err) {
        if (!isCurrent(generation)) return { __stale: true, generation: generation };
        if (err.status === 404 || err.status === 403) {
          try { localStorage.removeItem(SESSION_KEY); } catch (inner) {}
          sessionId = "";
          lastState = null;
        } else {
          throw err;
        }
      }
    }
    if (!lastState) {
      renderStages([]);
      renderGuidance(null);
      updateControls(null);
      syncStudioProjectLabel(null);
    }
    return status;
  }
  async function ensureSession(generation, category) {
    if (sessionId) return sessionId;
    var created = await api("/api/nova/creative/director/v2/sessions", {
      method: "POST",
      body: {
        prompt: ($("director-v2-input") && $("director-v2-input").value) || "",
        mode: ($("director-v2-mode") && $("director-v2-mode").value) || "guided",
        category: category || selectedCategory() || undefined
      },
      generation: generation,
    });
    if (created && created.__stale) return "";
    applyState(created);
    return sessionId;
  }
  function selectedCategory() {
    var pressed = document.querySelector(".director-v2-category[aria-pressed='true']");
    return pressed ? pressed.dataset.category : "";
  }
  function chooseCategory(category) {
    if (!category) return Promise.resolve();
    document.querySelectorAll(".director-v2-category").forEach(function (node) {
      node.setAttribute("aria-pressed", node.dataset.category === category ? "true" : "false");
    });
    if (!sessionId) {
      return withStatus(function () { return ensureSession(requestGeneration, category); });
    }
    if (lastState && lastState.category === category) {
      return Promise.resolve();
    }
    var stage = lastState && lastState.stage;
    var early = !stage || stage === "idea" || stage === "intake" || stage === "plan";
    if (!early) {
      setStatus("That would restart the plan. Use Back first if you want a different type.");
      document.querySelectorAll(".director-v2-category").forEach(function (node) {
        node.setAttribute("aria-pressed", lastState && lastState.category === node.dataset.category ? "true" : "false");
      });
      return Promise.resolve();
    }
    return withStatus(function () { return runAction("update_plan", { category: category }); });
  }
  async function sendMessage() {
    var generation = requestGeneration;
    var text = ($("director-v2-input") && $("director-v2-input").value || "").trim();
    await ensureSession(generation);
    if (!isCurrent(generation) || !sessionId) return;
    var presented = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/message", {
      method: "POST",
      body: { text: text, category: selectedCategory() },
      generation: generation,
    });
    if (presented && presented.__stale) return;
    applyState(presented);
    if ($("director-v2-input")) $("director-v2-input").value = "";
  }
  function movieFullLengthPayload() {
    if (!pendingFullLength || !lastState || lastState.category !== "movie") return {};
    setStatus("Full-length movie export requested. Continue or Retry retries it. Cancel drops it.");
    return { full_length: true };
  }
  async function runAction(action, payload) {
    var generation = requestGeneration;
    payload = payload || {};
    if (action === "cancel" || action === "pause" || action === "back" || action === "start_local_preview") {
      pendingFullLength = false;
    }
    await ensureSession(generation);
    if (!isCurrent(generation) || !sessionId) return;
    lastSafeAction = action;
    var approvalId = null;
    if (action === "start_local_preview" || action === "export_deliverable") {
      var approved = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/approve", {
        method: "POST",
        body: {
          action: action,
          plan_version: (lastState && lastState.plan_version) || 1,
          effect: action === "export_deliverable" ? "private_download" : "local_illustrated_preview",
        },
        generation: generation,
      });
      if (approved && approved.__stale) return;
      approvalId = approved && approved.approval && approved.approval.id;
    }
    var presented = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/actions/" + encodeURIComponent(action), {
      method: "POST",
      body: { payload: payload || {}, approval_id: approvalId },
      generation: generation,
    });
    if (presented && presented.__stale) return;
    if (action === "export_deliverable" && presented && presented.action_result && presented.action_result.full_length === true) {
      pendingFullLength = false;
    }
    applyState(presented);
    if (
      presented &&
      presented.stage === "rendering" &&
      presented.status === "in_progress"
    ) {
      schedulePoll();
    }
  }
  function schedulePoll() {
    if (pollTimer) clearTimeout(pollTimer);
    var generation = requestGeneration;
    pollTimer = setTimeout(async function () {
      if (!isCurrent(generation) || !sessionId || !token()) return;
      try {
        var presented = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId), { generation: generation });
        if (presented && presented.__stale) return;
        applyState(presented);
        if (presented && presented.stage === "rendering" && presented.status === "in_progress") schedulePoll();
      } catch (err) {
        if (isCurrent(generation)) setStatus(err.message || "Could not refresh Director status.");
      }
    }, POLL_MS);
  }
  async function downloadArtifact(row) {
    if (!row || !sessionId) return;
    var generation = requestGeneration;
    var name = fileArtifactName(row);
    if (!name) {
      setStatus("That item is not a downloadable file.");
      return;
    }
    try {
      var headers = {};
      if (token()) headers.Authorization = "Bearer " + token();
      var fetchOpts = { headers: headers };
      if (abortController && abortController.signal) fetchOpts.signal = abortController.signal;
      var shared = typeof window !== "undefined" ? window.AmiCorSession : null;
      var artifactPath = "/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/artifacts/" + encodeURIComponent(name);
      var res = shared && typeof shared.authFetch === "function"
        ? await shared.authFetch(artifactPath, fetchOpts)
        : await fetch(artifactPath, fetchOpts);
      if (!isCurrent(generation)) return;
      if (!res.ok) {
        if (res.status === 401) {
          teardown({ signedOut: true, keepStoredSession: true });
          return;
        }
        var body = null;
        try { body = await res.json(); } catch (err) { body = null; }
        var detail = (body && (body.detail || body.message)) || ("Private download failed (" + res.status + ").");
        throw new Error(typeof detail === "string" ? detail : "Private download failed.");
      }
      var blob = await res.blob();
      if (!isCurrent(generation)) return;
      var url = URL.createObjectURL(blob);
      objectUrls.push(url);
      var link = document.createElement("a");
      link.href = url;
      link.download = row.filename || row.name || (row.title || "private-file") + (isVideoArtifact(row) ? ".mp4" : "");
      document.body.appendChild(link);
      link.click();
      link.remove();
      if (isVideoArtifact(row)) {
        replaceVideoPlayer(url);
      }
    } catch (err) {
      if (!isCurrent(generation)) return;
      if (err && err.name === "AbortError") return;
      setStatus((err && err.message) || "Private download failed.");
    }
  }
  function replaceVideoPlayer(url) {
    var host = $("director-v2-artifacts");
    if (!host) return;
    var existing = host.querySelector("video");
    if (existing) existing.remove();
    var player = document.createElement("video");
    player.controls = true;
    player.src = url;
    player.setAttribute("aria-label", "Private Director playback");
    host.appendChild(player);
  }
  async function beginDemo() {
    var generation = requestGeneration;
    var body = await api("/api/nova/creative/director/v2/onboarding", { generation: generation });
    if (body && body.__stale) return;
    applyState(body.demo || body);
    if (body && body.message) setStatus(body.message);
  }
  function continueFromState() {
    var action = nextActionOf(lastState);
    if (action !== "export_deliverable") pendingFullLength = false;
    if (!action || action === "choose_category") {
      if (!selectedCategory()) {
        setStatus("Choose what you want to make, then continue.");
        return Promise.resolve();
      }
      return runAction("update_plan", { category: selectedCategory() });
    }
    if (action === "download") {
      var artifact = ((lastState && lastState.artifacts) || []).find(function (row) { return row && (row.name || row.id); });
      if (artifact) return downloadArtifact(artifact);
      setStatus("No private file is ready yet. Use Prepare private download first.");
      return Promise.resolve();
    }
    if (action === "resume_or_export") {
      var existing = ((lastState && lastState.artifacts) || []).find(function (row) { return row && row.name; });
      if (existing) return downloadArtifact(existing);
      if ((lastState && lastState.stage) === "approved_render") {
        return runAction("start_local_preview", {});
      }
      return runAction("export_deliverable", {});
    }
    if (action === "resume" || action === "poll_status") {
      schedulePoll();
      return restoreOrStatus(requestGeneration);
    }
    var payload = {};
    if (action === "update_plan" && selectedCategory()) payload.category = selectedCategory();
    if (action === "create_project") payload.title = (lastState && lastState.title) || "";
    if (action === "acknowledge_rights") {
      payload.original_or_cleared = true;
      payload.consent_acknowledged = true;
    }
    if (action === "assign_media") {
      var fileInput = $("director-v2-library-file");
      if (fileInput) fileInput.focus();
      setStatus("Import an original still, footage, or authorized audio below, then continue.");
      return Promise.resolve();
    }
    if (action === "export_deliverable" && lastState && lastState.category === "movie") {
      var movieInput = $("director-v2-input");
      var movieAsk = (movieInput && movieInput.value || "").trim().toLowerCase();
      if (movieAsk === "production" || movieAsk === "full_length") {
        pendingFullLength = movieAsk;
        if (movieInput) movieInput.value = "";
      }
      if (pendingFullLength) {
        payload.full_length = true;
        setStatus("Full-length movie export requested. Continue or Retry retries it. Cancel drops it.");
      }
    }
    if (action === "revise_scene") {
      var draft = ($("director-v2-input") && $("director-v2-input").value || "").trim();
      if (!draft) {
        setStatus("Type a scene heading, or scene 2: heading, then Edit this scene.");
        return Promise.resolve();
      }
      var lines = draft.split(/\n/);
      var first = (lines[0] || "").trim();
      var index = 1;
      var tagged = first.match(/^scene\s+(\d+)\s*[:.\-]\s*(.+)$/i);
      if (tagged) {
        index = parseInt(tagged[1], 10) || 1;
        first = tagged[2].trim();
      }
      payload.index = index;
      payload.heading = first.slice(0, 120);
      var rest = lines.slice(1).join(" ").trim();
      if (rest) payload.dialogue = rest.slice(0, 600);
    }
    return runAction(action, payload);
  }
  async function withStatus(work) {
    var generation = requestGeneration;
    inFlightCount += 1;
    setBusy(true);
    updateControls(lastState);
    try {
      await work();
    } catch (err) {
      if (!isCurrent(generation)) return;
      if (err && err.status === 401) {
        teardown({ signedOut: true, keepStoredSession: true });
        return;
      }
      var message = err.message || "Director request failed.";
      if (pendingFullLength) {
        message += " Full-length movie export is still requested. Continue or Retry retries it. Cancel drops it.";
      }
      setStatus(message);
      if ($("director-v2-retry") && (!err || err.status !== 401)) {
        $("director-v2-retry").hidden = false;
        setControlEnabled("director-v2-retry", true);
      }
    } finally {
      if (isCurrent(generation)) {
        inFlightCount = Math.max(0, inFlightCount - 1);
        setBusy(false);
        updateControls(lastState);
      }
    }
  }
  function setupSpeech() {
    if (speechBound) return;
    var Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    var button = $("director-v2-speak");
    if (!Speech || !button) return;
    speechBound = true;
    button.hidden = false;
    button.addEventListener("click", function () {
      var rec = new Speech();
      rec.lang = "en-US";
      rec.onresult = function (event) {
        var input = $("director-v2-input");
        if (input) input.value = event.results[0][0].transcript;
      };
      rec.start();
    });
  }
  function bindUi() {
    if (listenersBound) return;
    listenersBound = true;
    setupSpeech();
    if ($("director-v2-toggle")) $("director-v2-toggle").addEventListener("click", function () {
      var body = $("director-v2-body");
      var open = body && body.hasAttribute("hidden");
      if (body) body.toggleAttribute("hidden");
      this.setAttribute("aria-expanded", open ? "true" : "false");
    });
    if ($("director-v2-start")) $("director-v2-start").addEventListener("click", function () {
      withStatus(function () { return ensureSession(requestGeneration); });
    });
    if ($("director-v2-demo")) $("director-v2-demo").addEventListener("click", function () {
      withStatus(beginDemo);
    });
    if ($("director-v2-form")) $("director-v2-form").addEventListener("submit", function (event) {
      event.preventDefault();
      withStatus(sendMessage);
    });
    if ($("director-v2-library-form")) $("director-v2-library-form").addEventListener("submit", function (event) {
      event.preventDefault();
      withStatus(uploadLibrary);
    });
    if ($("director-v2-next")) $("director-v2-next").addEventListener("click", function () {
      withStatus(continueFromState);
    });
    if ($("director-v2-back")) $("director-v2-back").addEventListener("click", function () {
      bumpGeneration();
      inFlightCount = 0;
      withStatus(function () { return runAction("back", {}); });
    });
    if ($("director-v2-retry")) $("director-v2-retry").addEventListener("click", function () {
      withStatus(function () {
        if (pendingFullLength) return runAction("export_deliverable", movieFullLengthPayload());
        return runAction("retry", {});
      });
    });
    if ($("director-v2-cancel")) $("director-v2-cancel").addEventListener("click", function () {
      bumpGeneration();
      inFlightCount = 0;
      withStatus(function () { return runAction("cancel", {}); });
    });
    if ($("director-v2-mode")) $("director-v2-mode").addEventListener("change", function () {
      if (!sessionId) return;
      withStatus(async function () {
        var generation = requestGeneration;
        var presented = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/mode", {
          method: "POST",
          body: { mode: $("director-v2-mode").value },
          generation: generation,
        });
        if (presented && presented.__stale) return;
        applyState(presented);
      });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      var panel = $("director-v2-panel");
      if (!panel || panel.hidden) return;
      var body = $("director-v2-body");
      if (body && !body.hasAttribute("hidden")) {
        body.setAttribute("hidden", "");
        if ($("director-v2-toggle")) {
          $("director-v2-toggle").setAttribute("aria-expanded", "false");
          $("director-v2-toggle").focus();
        }
      }
    });
  }
  function onAuthRecovered(event) {
    var reason = event && event.detail ? String(event.detail.reason || "") : "";
    if (reason === "forced_refresh") return;
    if (reason === "session_replaced") {
      teardown({ signedOut: false, keepStoredSession: false });
      boot();
      return;
    }
    boot();
  }
  function onAuthInvalid() {
    teardown({ signedOut: true, keepStoredSession: false });
  }
  function bindAuthLifecycle() {
    if (authBound) return;
    authBound = true;
    window.addEventListener(AUTH_RECOVERED, onAuthRecovered);
    window.addEventListener(AUTH_INVALID, onAuthInvalid);
  }
  async function boot() {
    bindUi();
    bindAuthLifecycle();
    if (!token()) {
      teardown({ signedOut: true, keepStoredSession: true });
      return;
    }
    var generation = bumpGeneration();
    showPanel();
    setBusy(true);
    try {
      var status = await restoreOrStatus(generation);
      if (!isCurrent(generation) || (status && status.__stale)) return;
      if (status && status.enabled === false) {
        teardown({ signedOut: false, keepStoredSession: true });
        var panel = $("director-v2-panel");
        if (panel) panel.hidden = true;
        return;
      }
    } catch (err) {
      if (!isCurrent(generation)) return;
      showPanel();
      setStatus(err.message || "Director could not load.");
      if (err.status === 401) {
        teardown({ signedOut: true, keepStoredSession: true });
      }
    } finally {
      if (isCurrent(generation)) setBusy(false);
    }
  }

  window.AmiCorDirectorV2 = {
    boot: boot,
    teardown: function () { teardown({ signedOut: true, keepStoredSession: false }); },
    bindAuthLifecycle: bindAuthLifecycle,
    isCurrentGeneration: isCurrent,
    bumpGeneration: bumpGeneration,
  };

  bindAuthLifecycle();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
