/* Nova AI Creative Director — sticky workspace dock + Automatic Studio runner. */
(function () {
  function $(id) { return document.getElementById(id); }
  function activeProjectId() {
    if (window.NovaCreativeCalendarBridge && typeof window.NovaCreativeCalendarBridge.selectedProject === "function") {
      return window.NovaCreativeCalendarBridge.selectedProject() || "";
    }
    try {
      return localStorage.getItem("amicor_nova_creative_active_project") || "";
    } catch (_) {
      return "";
    }
  }
  function authHeaders() {
    if (window.AmiCorSession && typeof window.AmiCorSession.getAuthHeaders === "function") {
      return window.AmiCorSession.getAuthHeaders() || {};
    }
    return {};
  }
  async function api(path, options) {
    var opts = options || {};
    var headers = Object.assign({ "Content-Type": "application/json" }, authHeaders(), opts.headers || {});
    var response = await fetch(path, {
      method: opts.method || "GET",
      headers: headers,
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      body: opts.body ? JSON.stringify(opts.body) : undefined
    });
    var data = null;
    try { data = await response.json(); } catch (_) { data = null; }
    if (!response.ok) {
      var detail = data && (data.detail || data.message);
      if (detail && typeof detail === "object") {
        detail = detail.message || JSON.stringify(detail.blockers || detail);
      }
      throw new Error(typeof detail === "string" ? detail : ("Director request failed (" + response.status + ")"));
    }
    return data;
  }

  var history = [];
  var lastPlan = null;
  var lastNextAction = null;
  var highlighted = null;
  var recognition = null;
  var listening = false;
  var autoRunning = false;
  var MODE_KEY = "amicor_nova_creative_director_mode";
  var DRAFT_KEY = "amicor_nova_creative_director_draft_v1";
  var autosaveTimer = null;

  function setFeedback(text) {
    var node = $("creative-director-feedback") || $("studio-assistant-feedback");
    if (node) node.textContent = text || "";
  }
  function setAutoStatus(text) {
    var node = $("creative-director-auto-status");
    if (node) node.textContent = text || "";
  }

  function appendConversation(role, text) {
    var node = $("creative-director-conversation");
    if (!node) return;
    node.textContent += (node.textContent ? "\n\n" : "") + role + ": " + text;
    node.scrollTop = node.scrollHeight;
  }

  function clearHighlight() {
    if (highlighted && highlighted.classList) highlighted.classList.remove("director-highlight");
    highlighted = null;
  }

  function highlightButton(buttonId) {
    clearHighlight();
    if (!buttonId) return;
    var target = $(buttonId);
    if (!target) return;
    highlighted = target;
    target.classList.add("director-highlight");
    try { target.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (_) {}
  }

  function renderNextAction(action) {
    lastNextAction = action || null;
    var node = $("creative-director-next-action");
    if (!node) return;
    if (!action) {
      node.textContent = "No next action yet.";
      return;
    }
    var label = (action.button && action.button.label) || action.highlight_button_id || action.stage;
    node.textContent = (action.mode_label || "Director") + " · Next: " + (action.summary || "") +
      (label ? ("\nHighlight: " + label) : "");
    highlightButton(action.highlight_button_id);
  }

  function modeValue() {
    var select = $("creative-director-mode");
    return select ? select.value : "guided_studio";
  }

  function persistMode() {
    try { localStorage.setItem(MODE_KEY, modeValue()); } catch (_) {}
  }

  function restoreMode() {
    var select = $("creative-director-mode");
    if (!select) return;
    try {
      var saved = localStorage.getItem(MODE_KEY);
      if (saved && [].some.call(select.options, function (opt) { return opt.value === saved; })) {
        select.value = saved;
      }
    } catch (_) {}
  }

  function setAutosaveStatus(text) {
    var node = $("creative-director-autosave-status");
    if (node) node.textContent = text || "";
  }

  function saveDraft(reason) {
    try {
      var payload = {
        savedAt: new Date().toISOString(),
        reason: reason || "interval",
        mode: modeValue(),
        history: history,
        lastPlan: lastPlan,
        lastNextAction: lastNextAction,
        conversation: (($("creative-director-conversation") || {}).textContent || "").slice(0, 12000),
        input: (($("creative-director-input") || {}).value || "").slice(0, 2000),
        growthJson: (($("creative-director-growth-json") || {}).value || "").slice(0, 20000),
        projectId: activeProjectId() || null
      };
      localStorage.setItem(DRAFT_KEY, JSON.stringify(payload));
      setAutosaveStatus("Autosaved " + new Date().toLocaleTimeString() + " · draft only · not published");
    } catch (_) {
      setAutosaveStatus("Autosave unavailable in this browser session.");
    }
  }

  function restoreDraft() {
    try {
      var raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      var draft = JSON.parse(raw);
      if (!draft || typeof draft !== "object") return;
      if (draft.mode && $("creative-director-mode")) {
        if ([].some.call($("creative-director-mode").options, function (opt) { return opt.value === draft.mode; })) {
          $("creative-director-mode").value = draft.mode;
          persistMode();
        }
      }
      if (Array.isArray(draft.history)) history = draft.history.slice(-8);
      if (draft.lastPlan) lastPlan = draft.lastPlan;
      if (draft.lastNextAction) renderNextAction(draft.lastNextAction);
      if (draft.conversation && $("creative-director-conversation") && !$("creative-director-conversation").textContent) {
        $("creative-director-conversation").textContent = draft.conversation;
      }
      if (draft.input && $("creative-director-input") && !$("creative-director-input").value) {
        $("creative-director-input").value = draft.input;
      }
      if (draft.growthJson && $("creative-director-growth-json") && !$("creative-director-growth-json").value) {
        $("creative-director-growth-json").value = draft.growthJson;
      }
      setAutosaveStatus("Restored draft from " + (draft.savedAt || "previous session") + ". Review before executing stages.");
    } catch (_) {
      setAutosaveStatus("Could not restore draft.");
    }
  }

  function scheduleAutosave(reason) {
    if (autosaveTimer) clearTimeout(autosaveTimer);
    autosaveTimer = setTimeout(function () { saveDraft(reason || "change"); }, 700);
  }

  function speak(text) {
    if (!window.speechSynthesis || !text) return;
    try {
      window.speechSynthesis.cancel();
      var utter = new SpeechSynthesisUtterance(String(text).slice(0, 500));
      utter.rate = 1;
      window.speechSynthesis.speak(utter);
    } catch (_) {}
  }

  function applyPlanToForms(plan) {
    if (!plan) return;
    if ($("calendar-topic") && plan.topic) $("calendar-topic").value = plan.topic;
    if ($("project-title") && plan.topic) $("project-title").value = plan.topic;
    if ($("brief-topic") && plan.topic) $("brief-topic").value = plan.topic;
    if ($("calendar-duration") && plan.duration_seconds) {
      $("calendar-duration").value = String(plan.duration_seconds);
    }
    if ($("project-duration") && plan.duration_seconds) {
      var duration = String(plan.duration_seconds);
      if ([].some.call($("project-duration").options || [], function (opt) { return opt.value === duration; })) {
        $("project-duration").value = duration;
      }
    }
    if ($("calendar-mode") && plan.content_mode) $("calendar-mode").value = plan.content_mode;
    if ($("presenter-script") && plan.script_outline) $("presenter-script").value = plan.script_outline;
    if ($("calendar-script") && plan.script_outline) $("calendar-script").value = plan.script_outline;
    if ($("studio-guide-response")) {
      $("studio-guide-response").textContent = [
        "Applied Creative Director plan (" + (plan.mode_label || "") + ")",
        "Topic: " + plan.topic,
        "Duration: " + plan.duration_seconds + "s · Format: " + plan.content_mode,
        "Scenes: " + (plan.scenes || []).length,
        "Script outline saved into the presenter script field for review.",
        "Nothing was rendered or charged."
      ].join("\n");
    }
    setFeedback("Plan applied to Studio fields. Review and save explicitly. No media generated.");
  }

  async function refreshContext() {
    var projectId = activeProjectId();
    if (!projectId) return null;
    try {
      var data = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) +
        "/director/context?mode=" + encodeURIComponent(modeValue())
      );
      renderNextAction(data.next_action);
      return data;
    } catch (err) {
      setFeedback(err.message || "Could not load director context.");
      return null;
    }
  }

  async function clickAuthorizedButton(buttonId, paidStage) {
    if (!buttonId || paidStage) return false;
    var button = $(buttonId);
    if (!button) return false;
    highlightButton(buttonId);
    button.click();
    return true;
  }

  async function executeStage(options) {
    var opts = options || {};
    var projectId = activeProjectId();
    if (!projectId) {
      highlightButton("project-create-btn");
      setFeedback("Create a project first, then execute a stage.");
      return null;
    }
    var stage = opts.stage || (lastNextAction && lastNextAction.stage) || "project_recovery";
    try {
      var result = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/execute-stage",
        {
          method: "POST",
          body: {
            stage: stage,
            owner_approval_phrase: opts.owner_approval_phrase || null
          }
        }
      );
      if (result.status === "BLOCKED") {
        setFeedback("Stage blocked: " + ((result.blockers || []).join(", ") || "owner action required"));
        if (result.button_id) highlightButton(result.button_id);
        return result;
      }
      if (result.button_id) {
        var clicked = await clickAuthorizedButton(result.button_id, result.paid_stage);
        if (clicked) {
          setFeedback("Executed prepare-only stage via " + result.button_id + ". Review the result.");
          return result;
        }
        highlightButton(result.button_id);
      }
      setFeedback("Stage mapped. Follow the highlighted control. Paid stages stay owner-gated.");
      return result;
    } catch (err) {
      setFeedback(err.message || "Could not execute stage.");
      return null;
    }
  }

  async function runAutomaticStudio(options) {
    var opts = options || {};
    if (autoRunning) return null;
    if (modeValue() !== "automatic_studio" && !opts.force) {
      setAutoStatus("Switch mode to Automatic Studio to auto-run prepare-only stages.");
      return null;
    }
    var projectId = activeProjectId();
    if (!projectId) {
      highlightButton("project-create-btn");
      setAutoStatus("Create a project before Automatic Studio can advance.");
      return null;
    }
    autoRunning = true;
    setAutoStatus("Automatic Studio: checking next prepare-only stage…");
    try {
      var result = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/automatic-run",
        { method: "POST", body: { mode: "automatic_studio" } }
      );
      if (result.next_action) renderNextAction(result.next_action);
      if (result.status === "BLOCKED") {
        setAutoStatus(
          "Automatic Studio paused: " +
          ((result.blockers || []).join(", ") || "owner decision required") +
          ". Paid generation and publish remain blocked."
        );
        return result;
      }
      var buttonId = result.auto_click_button_id ||
        (result.stage_execution && result.stage_execution.button_id);
      var clicked = await clickAuthorizedButton(buttonId, false);
      setAutoStatus(
        clicked
          ? ("Automatic Studio advanced via " + buttonId + " (one prepare-only stage).")
          : ("Automatic Studio ready — highlight " + (buttonId || "next control") + ".")
      );
      return result;
    } catch (err) {
      setAutoStatus(err.message || "Automatic Studio could not run.");
      return null;
    } finally {
      autoRunning = false;
    }
  }

  async function sendTurn(message) {
    var text = String(message || "").trim();
    if (!text) {
      setFeedback("Enter a message for the Director.");
      return;
    }
    var projectId = activeProjectId();
    var path = projectId
      ? "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/turn"
      : "/api/nova/creative/director/turn";
    setFeedback("Director is thinking…");
    if ($("creative-director-send")) $("creative-director-send").disabled = true;
    try {
      var data = await api(path, {
        method: "POST",
        body: {
          message: text,
          mode: modeValue(),
          history: history
        }
      });
      history.push({ role: "user", content: text });
      history.push({ role: "assistant", content: data.reply });
      history = history.slice(-8);
      appendConversation("You", text);
      appendConversation("Director", data.reply);
      if (data.production_plan) lastPlan = data.production_plan;
      renderNextAction(data.next_action);
      if ($("creative-director-input")) $("creative-director-input").value = "";
      setFeedback(data.model_called
        ? "AI director reply. No changes saved or published."
        : "Guided director reply (model disabled or unused). No provider charged.");
      speak(data.reply);
      if (modeValue() === "automatic_studio" && data.next_action && data.next_action.automatic_execution_allowed) {
        await runAutomaticStudio({ force: true });
      }
      scheduleAutosave("turn");
    } catch (err) {
      setFeedback(err.message || "Director could not answer.");
    } finally {
      if ($("creative-director-send")) $("creative-director-send").disabled = false;
    }
  }

  async function buildPlan() {
    var description = ($("creative-director-input") && $("creative-director-input").value.trim())
      || ($("studio-guide-request") && $("studio-guide-request").value.trim())
      || "";
    if (!description) {
      setFeedback("Describe the video you want before building a plan.");
      return;
    }
    try {
      var plan = await api("/api/nova/creative/director/plan", {
        method: "POST",
        body: {
          description: description,
          mode: modeValue(),
          duration_seconds: Number(($("project-duration") || {}).value || ($("calendar-duration") || {}).value || 30) || 30
        }
      });
      lastPlan = plan;
      renderNextAction(plan.next_action);
      appendConversation("Director", "Editable plan ready: " + plan.topic + " · " + plan.duration_seconds + "s · " + plan.scenes.length + " scenes.");
      if ($("studio-guide-response")) {
        $("studio-guide-response").textContent = [
          "Nova AI Creative Director — editable production plan",
          "Topic: " + plan.topic,
          "Mode: " + plan.mode_label,
          "Format: " + plan.content_mode + " · " + plan.duration_seconds + "s",
          "Script outline: " + plan.script_outline,
          "Scenes:",
          plan.scenes.map(function (scene) {
            return scene.index + ". " + scene.heading + " (" + scene.duration_seconds + "s)";
          }).join("\n"),
          plan.note
        ].join("\n");
      }
      setFeedback("Editable plan ready. Apply it to the form when you want.");
      if (modeValue() === "automatic_studio") {
        applyPlanToForms(plan);
        setFeedback("Automatic Studio applied the editable plan to Studio fields. Save explicitly when ready.");
      }
    } catch (err) {
      setFeedback(err.message || "Could not build plan.");
    }
  }

  async function importGrowth() {
    var raw = (($("creative-director-growth-json") || {}).value || "").trim();
    if (!raw) {
      setFeedback("Paste an owner-approved Growth package JSON first.");
      return;
    }
    var packageJson;
    try {
      packageJson = JSON.parse(raw);
    } catch (_) {
      setFeedback("Growth package must be valid JSON.");
      return;
    }
    try {
      var plan = await api("/api/nova/creative/director/growth-plan", {
        method: "POST",
        body: {
          description: "Create a professional advertisement from this approved Growth marketing strategy.",
          mode: modeValue(),
          duration_seconds: 30,
          format_hint: "presenter",
          growth_package: packageJson
        }
      });
      lastPlan = plan;
      renderNextAction(plan.next_action);
      applyPlanToForms(plan);
      appendConversation(
        "Director",
        "Growth strategy converted to Creative plan: " + plan.topic +
        " · bridge " + ((plan.growth_bridge && plan.growth_bridge.status) || "ready") +
        ". No paid generation."
      );
      setFeedback("Growth→Creative plan ready and applied to form fields. Review before any render.");
    } catch (err) {
      setFeedback(err.message || "Could not convert Growth strategy.");
    }
  }

  async function recover() {
    var projectId = activeProjectId();
    if (!projectId) {
      setFeedback("Select a project before recovery.");
      return;
    }
    try {
      var plan = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/project-recovery-plan");
      appendConversation("Director", "Recovery plan: " + (plan.status || "") + " · recoverable jobs: " +
        ((plan.recoverable_jobs || []).length) + ". Provider repost unauthorized.");
      setFeedback(plan.note || "Recovery plan ready.");
      highlightButton("creative-director-recover");
    } catch (err) {
      setFeedback(err.message || "Recovery plan failed.");
    }
  }

  async function prepareShortAcceptance() {
    var projectId = activeProjectId();
    if (!projectId) {
      setFeedback("Select a project before short real-video acceptance prepare.");
      highlightButton("project-create-btn");
      return;
    }
    try {
      var packageJson = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/short-real-video-acceptance"
      );
      appendConversation(
        "Director",
        "Short real-video acceptance prepared · status " + (packageJson.status || "READY") +
        " · max $" + (((packageJson.generation_cost_estimate || {}).max_cost_usd) ||
          ((packageJson.exact_pricing || {}).max_cost_usd) || "1.00") +
        ". Exact owner phrase required before any paid staging shot. No provider submit."
      );
      setFeedback(packageJson.note || "Short acceptance prepare-only package ready.");
      highlightButton("creative-director-short-acceptance");
      scheduleAutosave("short-acceptance");
    } catch (err) {
      setFeedback(err.message || "Short acceptance prepare failed.");
    }
  }

  async function prepareCommercial30s() {
    var projectId = activeProjectId();
    if (!projectId) {
      setFeedback("Select a project before the 30s commercial package.");
      highlightButton("project-create-btn");
      return;
    }
    try {
      var packageJson = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/amicor-commercial-30s-prepare"
      );
      appendConversation(
        "Director",
        "30s AMICOR commercial package prepared · status " + (packageJson.status || "") +
        " · paid generation " + (packageJson.paid_generation_authorized === true ? "AUTHORIZED" : "blocked") +
        ". Media AV gates still enforce commercial approval."
      );
      setFeedback(packageJson.note || "30s commercial prepare-only package ready.");
      highlightButton("creative-director-commercial-30s");
      scheduleAutosave("commercial-30s");
    } catch (err) {
      setFeedback(err.message || "30s commercial prepare failed.");
    }
  }

  async function prepareExports() {
    var projectId = activeProjectId();
    if (!projectId) {
      setFeedback("Select a project before export prepare.");
      highlightButton("project-create-btn");
      return;
    }
    try {
      var packageJson = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/platform-exports-prepare",
        { method: "POST", body: {} }
      );
      appendConversation(
        "Director",
        "Platform exports / secure download package prepared · status " + (packageJson.status || "READY") +
        ". Publishing remains OFF."
      );
      setFeedback(packageJson.note || "Exports prepare-only package ready.");
      highlightButton("creative-director-exports");
      scheduleAutosave("exports");
    } catch (err) {
      setFeedback(err.message || "Export prepare failed.");
    }
  }

  async function regenScene() {
    var projectId = activeProjectId();
    if (!projectId) {
      setFeedback("Select a project before scene regeneration.");
      return;
    }
    try {
      var result = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/selective-scene-regeneration",
        { method: "POST", body: { scene_index: 1 } }
      );
      if (result.status === "BLOCKED") {
        setFeedback("Scene regeneration blocked: " + ((result.blockers || []).join(", ") || "owner action"));
        return;
      }
      appendConversation(
        "Director",
        "Selective scene regeneration prepared for scene " + result.scene_index +
        ". Media-backed AV gate still required before commercial approval."
      );
      if (result.highlight_button_id) highlightButton(result.highlight_button_id);
      setFeedback(result.note || "Scene regeneration prepared. No provider charged.");
    } catch (err) {
      setFeedback(err.message || "Could not prepare scene regeneration.");
    }
  }

  function toggleVoice() {
    var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    var button = $("creative-director-voice");
    if (!SpeechRecognition) {
      setFeedback("Browser voice recognition is not available here. Type instead.");
      return;
    }
    if (listening && recognition) {
      recognition.stop();
      listening = false;
      if (button) button.setAttribute("aria-pressed", "false");
      setFeedback("Voice capture stopped.");
      return;
    }
    recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.lang = document.documentElement.lang || "en-US";
    recognition.onresult = function (event) {
      var transcript = "";
      for (var i = 0; i < event.results.length; i += 1) transcript += event.results[i][0].transcript;
      if ($("creative-director-input")) $("creative-director-input").value = transcript.trim();
      setFeedback("Voice captured. Review the text, then send.");
    };
    recognition.onerror = function () {
      listening = false;
      if (button) button.setAttribute("aria-pressed", "false");
      setFeedback("Voice capture failed. Type your request instead.");
    };
    recognition.onend = function () {
      listening = false;
      if (button) button.setAttribute("aria-pressed", "false");
    };
    recognition.start();
    listening = true;
    if (button) button.setAttribute("aria-pressed", "true");
    setFeedback("Listening… speak your production request.");
  }

  function wire() {
    if (!$("creative-director-panel")) return;
    restoreMode();
    restoreDraft();
    if ($("creative-director-mode")) {
      $("creative-director-mode").addEventListener("change", function () {
        persistMode();
        scheduleAutosave("mode");
        refreshContext().then(function (data) {
          if (modeValue() === "automatic_studio" && data && data.next_action && data.next_action.automatic_execution_allowed) {
            runAutomaticStudio({ force: true });
          }
        });
      });
    }
    if ($("creative-director-input")) {
      $("creative-director-input").addEventListener("input", function () { scheduleAutosave("input"); });
    }
    if ($("creative-director-growth-json")) {
      $("creative-director-growth-json").addEventListener("input", function () { scheduleAutosave("growth"); });
    }
    if ($("creative-director-send")) {
      $("creative-director-send").addEventListener("click", function () {
        sendTurn(($("creative-director-input") || {}).value || "");
      });
    }
    if ($("creative-director-plan")) $("creative-director-plan").addEventListener("click", buildPlan);
    if ($("creative-director-apply-plan")) {
      $("creative-director-apply-plan").addEventListener("click", function () {
        if (!lastPlan) {
          setFeedback("Build a plan first.");
          return;
        }
        applyPlanToForms(lastPlan);
        highlightButton("project-create-btn");
        scheduleAutosave("apply-plan");
      });
    }
    if ($("creative-director-execute-stage")) {
      $("creative-director-execute-stage").addEventListener("click", function () { executeStage({}); });
    }
    if ($("creative-director-auto-run")) {
      $("creative-director-auto-run").addEventListener("click", function () { runAutomaticStudio({}); });
    }
    if ($("creative-director-import-growth")) {
      $("creative-director-import-growth").addEventListener("click", importGrowth);
    }
    if ($("creative-director-regen-scene")) {
      $("creative-director-regen-scene").addEventListener("click", regenScene);
    }
    if ($("creative-director-short-acceptance")) {
      $("creative-director-short-acceptance").addEventListener("click", prepareShortAcceptance);
    }
    if ($("creative-director-commercial-30s")) {
      $("creative-director-commercial-30s").addEventListener("click", prepareCommercial30s);
    }
    if ($("creative-director-exports")) {
      $("creative-director-exports").addEventListener("click", prepareExports);
    }
    if ($("creative-director-recover")) $("creative-director-recover").addEventListener("click", recover);
    if ($("creative-director-voice")) $("creative-director-voice").addEventListener("click", toggleVoice);
    if ($("studio-guide-help")) {
      $("studio-guide-help").addEventListener("click", function (event) {
        var request = ($("studio-guide-request") || {}).value || "";
        if (request.trim()) {
          if ($("creative-director-input")) $("creative-director-input").value = request.trim();
          buildPlan();
          event.stopImmediatePropagation();
        }
      }, true);
    }
    if ($("studio-assistant-send")) {
      $("studio-assistant-send").addEventListener("click", function (event) {
        var question = (($("studio-assistant-question") || {}).value || "").trim();
        if (!question) return;
        if ($("creative-director-input")) $("creative-director-input").value = question;
        sendTurn(question);
        event.stopImmediatePropagation();
      }, true);
    }
    window.addEventListener("nova-studio-project-selected", function () {
      refreshContext();
      scheduleAutosave("project");
    });
    window.addEventListener("beforeunload", function () { saveDraft("unload"); });
    setInterval(function () { saveDraft("interval"); }, 20000);
    refreshContext();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }
})();
