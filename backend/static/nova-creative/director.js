/* Nova AI Creative Director — workspace dock beside production controls. */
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

  function setFeedback(text) {
    var node = $("creative-director-feedback") || $("studio-assistant-feedback");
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
    var topic = $("calendar-topic") || $("project-title") || $("brief-topic");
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
      var data = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/context");
      renderNextAction(data.next_action);
      return data;
    } catch (err) {
      setFeedback(err.message || "Could not load director context.");
      return null;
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
    $("creative-director-send").disabled = true;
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
      if (data.next_action && data.next_action.automatic_execution_allowed) {
        // Automatic Studio only auto-runs prepare-only stages via highlight/execute.
        setFeedback((($("creative-director-feedback") || {}).textContent || "") +
          " Automatic Studio: prepare-only next stage is ready — press Execute recommended stage.");
      }
    } catch (err) {
      setFeedback(err.message || "Director could not answer.");
    } finally {
      $("creative-director-send").disabled = false;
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
    } catch (err) {
      setFeedback(err.message || "Could not build plan.");
    }
  }

  async function executeStage() {
    var projectId = activeProjectId();
    if (!projectId) {
      highlightButton("project-create-btn");
      setFeedback("Create a project first, then execute a stage.");
      return;
    }
    var stage = (lastNextAction && lastNextAction.stage) || "project_recovery";
    try {
      var result = await api(
        "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/director/execute-stage",
        { method: "POST", body: { stage: stage } }
      );
      if (result.status === "BLOCKED") {
        setFeedback("Stage blocked: " + ((result.blockers || []).join(", ") || "owner action required"));
        if (result.button_id) highlightButton(result.button_id);
        return;
      }
      if (result.button_id) {
        highlightButton(result.button_id);
        var button = $(result.button_id);
        if (button && !result.paid_stage) {
          // Click the authorized prepare-only control; never force paid submit.
          button.click();
          setFeedback("Executed prepare-only stage via " + result.button_id + ". Review the result.");
          return;
        }
      }
      setFeedback("Stage mapped. Follow the highlighted control. Paid stages stay owner-gated.");
    } catch (err) {
      setFeedback(err.message || "Could not execute stage.");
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
      });
    }
    if ($("creative-director-execute-stage")) {
      $("creative-director-execute-stage").addEventListener("click", executeStage);
    }
    if ($("creative-director-recover")) $("creative-director-recover").addEventListener("click", recover);
    if ($("creative-director-voice")) $("creative-director-voice").addEventListener("click", toggleVoice);
    if ($("studio-guide-help")) {
      $("studio-guide-help").addEventListener("click", function (event) {
        // Prefer Director plan path; keep legacy outline as fallback if API fails.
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
    });
    refreshContext();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }
})();
