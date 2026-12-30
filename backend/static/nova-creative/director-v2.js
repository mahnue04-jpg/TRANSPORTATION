(function () {
  var SESSION_KEY = "amicor_nova_creative_director_v2_session";
  var tokenKey = "amicor_nova_creative_token";
  var sessionId = localStorage.getItem(SESSION_KEY) || "";
  var state = null;
  var enabled = false;

  function $(id) {
    return document.getElementById(id);
  }

  function token() {
    var shared = window.AmiCorSession;
    if (shared && typeof shared.getAccessToken === "function") {
      var current = shared.getAccessToken();
      if (current) return current;
    }
    return localStorage.getItem(tokenKey) || "";
  }

  function detailText(body, fallback) {
    if (!body) return fallback;
    if (typeof body.detail === "string") return body.detail;
    if (body.detail && body.detail.message) return body.detail.message;
    if (body.message) return body.message;
    return fallback;
  }

  async function api(path, options) {
    options = options || {};
    var headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (token()) headers.Authorization = "Bearer " + token();
    var res = await fetch(path, Object.assign({}, options, { headers: headers }));
    var body = null;
    try { body = await res.json(); } catch (err) { body = null; }
    if (!res.ok) {
      throw new Error(detailText(body, "Director request failed. (" + res.status + ")"));
    }
    return body;
  }

  function setStatus(message, ok) {
    var el = $("director-v2-status");
    if (!el) return;
    el.textContent = message || "";
    el.classList.toggle("error", ok === false);
  }

  function renderCategories(categories) {
    var list = $("director-v2-category-list");
    if (!list) return;
    list.innerHTML = (categories || []).map(function (row) {
      var pressed = state && state.category === row.id ? "true" : "false";
      return '<button type="button" class="director-v2-category" data-category="' + row.id +
        '" aria-pressed="' + pressed + '">' + row.label + "</button>";
    }).join("");
    Array.prototype.forEach.call(list.querySelectorAll("[data-category]"), function (button) {
      button.addEventListener("click", function () {
        chooseCategory(button.getAttribute("data-category"));
      });
    });
  }

  function renderStages(board) {
    var list = $("director-v2-stages");
    if (!list) return;
    list.innerHTML = (board || []).map(function (row) {
      return '<li data-status="' + (row.status || "") + '">' + (row.label || row.id) + "</li>";
    }).join("");
  }

  function renderSession(session) {
    state = session;
    if (session && session.id) {
      sessionId = session.id;
      localStorage.setItem(SESSION_KEY, sessionId);
    }
    var guidance = (session && session.guidance) || {};
    var chat = (session && session.chat) || [];
    var lastAssistant = null;
    for (var i = chat.length - 1; i >= 0; i--) {
      if (chat[i] && chat[i].role === "assistant" && chat[i].text) {
        lastAssistant = chat[i].text;
        break;
      }
    }
    $("director-v2-guidance").textContent = [
      lastAssistant || "",
      guidance.stage_label || "",
      guidance.next_action_label || "",
      guidance.why_needed || "",
      guidance.expected_output || "",
      (guidance.unsupported || []).join(" ")
    ].filter(Boolean).join(" ");
    var missing = (guidance.missing || session.missing || []);
    $("director-v2-missing").textContent = missing.length ? ("Missing: " + missing.join(", ") + ". " + (guidance.recovery || "")) : (guidance.recovery || "");
    if ($("director-v2-mode") && session.mode) $("director-v2-mode").value = session.mode;
    renderStages(session.stage_board || []);
    if (session.category) {
      Array.prototype.forEach.call(document.querySelectorAll("#director-v2-category-list [data-category]"), function (button) {
        button.setAttribute("aria-pressed", button.getAttribute("data-category") === session.category ? "true" : "false");
      });
    }
    var next = $("director-v2-next");
    if (next) next.textContent = session.next_action === "download" ? "Download private file" : "Do the next step";
    renderArtifacts(session);
  }

  function renderArtifacts(session) {
    var list = $("director-v2-artifacts");
    if (!list) return;
    list.textContent = "";
    var rows = (session && session.artifacts) || [];
    rows.forEach(function (row) {
      var name = row && row.name;
      if (!name) return;
      var button = document.createElement("button");
      button.type = "button";
      button.className = "director-v2-artifact";
      button.textContent = "Download " + name;
      button.setAttribute("data-artifact", name);
      button.addEventListener("click", function () {
        downloadArtifact(name).catch(function (err) {
          setStatus(err.message, false);
        });
      });
      list.appendChild(button);
    });
  }

  async function downloadArtifact(name) {
    var headers = {};
    if (token()) headers.Authorization = "Bearer " + token();
    var res = await fetch(
      "/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/artifacts/" + encodeURIComponent(name),
      { headers: headers }
    );
    if (!res.ok) {
      throw new Error("Private download failed. (" + res.status + ")");
    }
    var blob = await res.blob();
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 60000);
  }

  async function chooseCategory(category) {
    try {
      if (!sessionId) {
        renderSession(await api("/api/nova/creative/director/v2/sessions", {
          method: "POST",
          body: JSON.stringify({ category: category, mode: $("director-v2-mode").value, prompt: $("director-v2-input").value })
        }));
      } else {
        renderSession(await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/actions/update_plan", {
          method: "POST",
          body: JSON.stringify({ payload: { category: category } })
        }));
      }
      setStatus("Production type saved. Review the plan, then use the next-step button.", true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  async function startProject() {
    try {
      renderSession(await api("/api/nova/creative/director/v2/sessions", {
        method: "POST",
        body: JSON.stringify({
          prompt: $("director-v2-input").value,
          mode: $("director-v2-mode").value
        })
      }));
      setStatus("Project started in Guided Production. Pick a type or describe what you want.", true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  async function loadDemo() {
    try {
      var body = await api("/api/nova/creative/director/v2/onboarding");
      renderSession(body.demo);
      setStatus(body.message, true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  async function sendMessage(event) {
    if (event) event.preventDefault();
    if (!sessionId) return startProject();
    try {
      renderSession(await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/message", {
        method: "POST",
        body: JSON.stringify({ text: $("director-v2-input").value })
      }));
      setStatus("Plan updated from your description.", true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  function nextActionName() {
    if (!state) return "create_project";
    return state.next_action || "validate_missing";
  }

  async function doNext() {
    if (!sessionId) return startProject();
    var action = nextActionName();
    if (action === "choose_category") {
      setStatus("Pick one of the eight production types first.", false);
      return;
    }
    if (action === "download") {
      var first = ((state && state.artifacts) || []).find(function (row) { return row && row.name; });
      if (!first) {
        setStatus("No private file is ready to download yet.", false);
        return;
      }
      try {
        await downloadArtifact(first.name);
        setStatus("Private download started. Nothing was published.", true);
      } catch (err) {
        setStatus(err.message, false);
      }
      return;
    }
    if (action === "resume_or_export") action = "export_deliverable";
    if (action === "resume") action = "poll_status";
    try {
      var approvalId = null;
      if (action === "start_local_preview" || action === "export_deliverable") {
        var approved = await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/approve", {
          method: "POST",
          body: JSON.stringify({
            action: action,
            plan_version: state.plan_version || 1,
            effect: action === "export_deliverable" ? "private_download" : "local_illustrated_preview"
          })
        });
        approvalId = approved.approval && approved.approval.id;
      }
      var payload = {};
      if (action === "acknowledge_rights") payload = { original_or_cleared: true, consent_acknowledged: true };
      if (action === "create_project") payload = { title: (state && state.title) || $("director-v2-input").value || "Director project" };
      renderSession(await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/actions/" + encodeURIComponent(action), {
        method: "POST",
        body: JSON.stringify({ payload: payload, approval_id: approvalId })
      }));
      setStatus("Completed: " + action.replace(/_/g, " ") + ".", true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  async function changeMode() {
    if (!sessionId) return;
    try {
      renderSession(await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId) + "/mode", {
        method: "POST",
        body: JSON.stringify({ mode: $("director-v2-mode").value })
      }));
      setStatus("Mode updated. The project stayed the same.", true);
    } catch (err) {
      setStatus(err.message, false);
    }
  }

  function setupSpeech() {
    var Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    var button = $("director-v2-speak");
    if (!Speech || !button) return;
    button.hidden = false;
    button.addEventListener("click", function () {
      var rec = new Speech();
      rec.lang = "en-US";
      rec.onresult = function (event) {
        $("director-v2-input").value = event.results[0][0].transcript;
      };
      rec.start();
    });
  }

  function setupToggle() {
    var toggle = $("director-v2-toggle");
    var body = $("director-v2-body");
    if (!toggle || !body) return;
    toggle.addEventListener("click", function () {
      var open = toggle.getAttribute("aria-expanded") !== "true";
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      body.hidden = !open;
    });
  }

  async function boot() {
    var panel = $("director-v2-panel");
    if (!panel) return;
    if (!token()) return;
    try {
      var status = await api("/api/nova/creative/director/v2/status");
      enabled = !!status.enabled;
      if (!enabled) return;
      panel.hidden = false;
      if ($("director-v2-intelligence")) {
        $("director-v2-intelligence").textContent = [
          "Live AI " + (status.live_ai || "BLOCKED") + ".",
          status.live_ai_prerequisite || "Deterministic templates only.",
          "Paid generation stays off."
        ].join(" ");
      }
      renderCategories(status.categories || []);
      renderStages((status.stages || []).map(function (id) {
        return { id: id, label: (status.stage_labels || {})[id] || id, status: id === "idea" ? "in_progress" : "needs_customer_input" };
      }));
      if (sessionId) {
        try {
          renderSession(await api("/api/nova/creative/director/v2/sessions/" + encodeURIComponent(sessionId)));
        } catch (err) {
          localStorage.removeItem(SESSION_KEY);
          sessionId = "";
        }
      }
      $("director-v2-start").addEventListener("click", startProject);
      $("director-v2-demo").addEventListener("click", loadDemo);
      $("director-v2-form").addEventListener("submit", sendMessage);
      $("director-v2-next").addEventListener("click", doNext);
      $("director-v2-mode").addEventListener("change", changeMode);
      setupSpeech();
      setupToggle();
    } catch (err) {
      panel.hidden = true;
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
