(function () {
  var movieState = null;
  var imageCache = {};
  var privatePreviewEpoch = 0;
  var kindDirty = false;
  var kindProject = "";
  var roleProject = null;
  var libraryProject = null;

  function resetCharacterRoleChoice() {
    var roleSelect = $("movie-character-role");
    if (!roleSelect) return;
    roleSelect.value = "main";
    roleSelect.dataset.touched = "";
    roleSelect.dataset.copied = "";
  }

  function resetCharacterImportForm() {
    if ($("movie-character-name")) $("movie-character-name").value = "";
    if ($("movie-character-clothing")) $("movie-character-clothing").value = "";
    if ($("movie-character-profile")) $("movie-character-profile").value = "";
    if ($("movie-character-file")) $("movie-character-file").value = "";
    if ($("movie-character-authorized")) $("movie-character-authorized").checked = false;
    resetCharacterRoleChoice();
  }

  function $(id) { return document.getElementById(id); }

  function token() {
    var shared = window.AmiCorSession || null;
    if (shared && typeof shared.getAccessToken === "function") {
      var current = shared.getAccessToken();
      if (current) return current;
    }
    try { return localStorage.getItem("amicor_nova_creative_token") || ""; } catch (err) { return ""; }
  }

  function activeProjectId() {
    try { return localStorage.getItem("amicor_nova_creative_active_project") || ""; } catch (err) { return ""; }
  }

  function setStatus(text) {
    var el = $("movie-studio-status");
    if (el) el.textContent = text;
  }

  function showBanner(message, ok) {
    var banner = $("banner");
    if (!banner) return;
    banner.textContent = message;
    banner.classList.remove("hidden");
    banner.classList.toggle("ok", !!ok);
  }

  async function api(path, options) {
    options = options || {};
    var headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    var shared = window.AmiCorSession || null;
    var res;
    if (shared && typeof shared.ensureReady === "function") await shared.ensureReady();
    if (shared && typeof shared.authFetch === "function") {
      res = await shared.authFetch(path, Object.assign({}, options, { headers: headers }));
    } else {
      if (token()) headers.Authorization = "Bearer " + token();
      res = await fetch(path, Object.assign({}, options, { headers: headers }));
    }
    var body = null;
    try { body = await res.json(); } catch (err) { body = null; }
    if (!res.ok) {
      var detail = body && (body.detail || body.message);
      if (detail && typeof detail === "object") detail = detail.message || JSON.stringify(detail);
      throw new Error(detail || ("Movie Studio request failed. (" + res.status + ")"));
    }
    return body;
  }

  async function formPost(path, form) {
    var shared = window.AmiCorSession || null;
    var res;
    if (shared && typeof shared.ensureReady === "function") await shared.ensureReady();
    if (shared && typeof shared.authFetch === "function") {
      res = await shared.authFetch(path, { method: "POST", body: form });
    } else {
      var headers = {};
      if (token()) headers.Authorization = "Bearer " + token();
      res = await fetch(path, { method: "POST", body: form, headers: headers });
    }
    var body = null;
    try { body = await res.json(); } catch (err) { body = null; }
    if (!res.ok) {
      var detail = body && (body.detail || body.message);
      if (detail && typeof detail === "object") detail = detail.message || JSON.stringify(detail);
      throw new Error(detail || ("Movie Studio import failed. (" + res.status + ")"));
    }
    return body;
  }

  function optionList(rows, selected) {
    var html = '<option value="">Unassigned</option>';
    (rows || []).forEach(function (row) {
      html += '<option value="' + escapeHtml(row.id || "") + '"' + (row.id === selected ? " selected" : "") + ">" + escapeHtml(row.name || row.id || "") + "</option>";
    });
    return html;
  }

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, function (char) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char];
    });
  }

  function normalizedName(value) {
    return String(value || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  }

  function libraryBelongsToActiveProject() {
    var current = activeProjectId();
    return !!current && !!movieState && libraryProject === current;
  }

  function libraryMatch(name) {
    if (!libraryBelongsToActiveProject()) return null;
    var wanted = normalizedName(name);
    var characters = (movieState.package && movieState.package.characters) || [];
    for (var index = 0; index < characters.length; index += 1) {
      if (normalizedName(characters[index].name) === wanted) return characters[index];
    }
    return null;
  }

  async function cachedImage(projectId, assetId) {
    if (!token() || activeProjectId() !== projectId) return "";
    var epoch = privatePreviewEpoch;
    var key = projectId + ":" + assetId;
    if (imageCache[key]) return imageCache[key];
    var path = "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/assets/" + encodeURIComponent(assetId) + "/file";
    var shared = window.AmiCorSession || null;
    var res;
    if (shared && typeof shared.ensureReady === "function") await shared.ensureReady();
    if (shared && typeof shared.authFetch === "function") {
      res = await shared.authFetch(path, { method: "GET" });
    } else {
      var headers = {};
      if (token()) headers.Authorization = "Bearer " + token();
      res = await fetch(path, { headers: headers });
    }
    if (!res.ok) return "";
    var blob = await res.blob();
    var dataUrl = await new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || "")); };
      reader.onerror = function () { reject(new Error("Character image could not be read.")); };
      reader.readAsDataURL(blob);
    });
    if (epoch !== privatePreviewEpoch || !token() || activeProjectId() !== projectId) return "";
    imageCache[key] = dataUrl;
    return dataUrl;
  }

  async function showImage(img, projectId, assetId) {
    if (!img || !projectId || !assetId) return false;
    var dataUrl = await cachedImage(projectId, assetId);
    if (!dataUrl || !img.isConnected || !token() || activeProjectId() !== projectId) return false;
    img.src = dataUrl;
    img.style.display = "block";
    return true;
  }

  function renderMovieStudio(state) {
    movieState = state;
    libraryProject = activeProjectId();
    var pack = (state && state.package) || {};
    var library = $("movie-character-library");
    var removedLibrary = $("movie-removed-characters");
    var dialogue = $("movie-dialogue-list");
    var board = $("movie-scene-board");
    var missing = $("movie-missing-assets");
    var gate = $("movie-production-gate");
    if (!library || !dialogue || !board || !missing) return;

    var kindSelect = $("movie-production-kind");
    var projectIdForKind = activeProjectId();
    if (projectIdForKind !== kindProject) {
      kindProject = projectIdForKind;
      kindDirty = false;
    }
    if (kindSelect && !kindDirty) kindSelect.value = pack.production_kind || "";
    var characters = pack.characters || [];
    library.innerHTML = characters.length ? characters.map(function (row) {
      var artwork = row.image_asset_id ? "Artwork imported" : "Artwork missing";
      var rig = row.rig_id ? "Rigging imported" : "Rigging missing";
      var voice = row.voice_id ? "Voice imported" : "Voice missing";
      var roleOptions = ["main", "supporting", "background", "dancer", "performer", "crowd"].map(function (role) {
        return '<option value="' + role + '"' + ((row.role || "main") === role ? " selected" : "") + ">" + role.charAt(0).toUpperCase() + role.slice(1) + "</option>";
      }).join("");
      return '<article class="movie-library-card" data-character-id="' + escapeHtml(row.id || "") + '"><h4>' + escapeHtml(row.name || "Character") + "</h4><p class=\"hint\">" + escapeHtml(row.role || "main") + " · " + artwork + " · " + rig + " · " + voice + (row.clothing ? " · " + escapeHtml(row.clothing) : "") + "</p>" + (row.profile ? "<p>" + escapeHtml(row.profile) + "</p>" : "") + (row.image_asset_id ? '<img alt="' + escapeHtml(row.name || "Character") + ' reference" data-asset-id="' + escapeHtml(row.image_asset_id) + '" />' : "<p class=\"hint\">No reference image is registered for this character.</p>") +
        '<div class="movie-library-actions"><button type="button" class="secondary movie-character-preview">Preview reference image</button><button type="button" class="secondary movie-character-download">Download reference image</button><button type="button" class="secondary movie-character-edit-toggle">Edit character</button><button type="button" class="secondary movie-character-remove">Remove character</button></div>' +
        '<div class="movie-library-edit" hidden><label>Name<input data-edit-name maxlength="40" value="' + escapeHtml(row.name || "") + '" /></label><label>Role<select data-edit-role>' + roleOptions + '</select></label><label>Clothing<input data-edit-clothing maxlength="80" value="' + escapeHtml(row.clothing || "") + '" /></label><label class="wide">Profile<textarea data-edit-profile maxlength="240">' + escapeHtml(row.profile || "") + '</textarea></label><button type="button" class="movie-character-save">Save character</button></div>' +
        '<div class="movie-library-replace"><label>Replace reference image<input data-replace-file type="file" accept="image/png,image/jpeg,image/webp,.png,.jpg,.jpeg,.webp" /></label><label class="consent-row"><input data-replace-authorized type="checkbox" /> I authorize this replacement image for this project</label><button type="button" class="secondary movie-character-replace">Replace reference image</button></div>' +
        '<div class="movie-library-remove" hidden><p class="movie-character-usage hint"></p><label class="consent-row"><input data-remove-confirm type="checkbox" /> I confirm removal of this character</label><label class="consent-row movie-character-usage-ack" hidden><input data-remove-usage type="checkbox" /> I understand this character is used in the listed scenes or dialogue</label><button type="button" class="movie-character-remove-confirm">Confirm removal</button></div></article>';
    }).join("") : '<p class="hint">Character Library is empty. Import a named reference image. No substitute character is created.</p>';
    if (removedLibrary) {
      var removed = pack.removed_characters || [];
      removedLibrary.innerHTML = removed.length ? "<h4>Recoverable removals</h4>" + removed.map(function (row) {
        return '<article class="movie-removed-card" data-character-id="' + escapeHtml(row.id || "") + '"><p><strong>' + escapeHtml(row.name || "Character") + "</strong> was removed from this project. The reference image stays private and can be restored.</p><button type=\"button\" class=\"secondary movie-character-restore\">Restore character</button></article>";
      }).join("") : "";
    }
    bindCharacterLibraryActions();

    var dialogueRows = pack.dialogue || [];
    dialogue.innerHTML = dialogueRows.length ? dialogueRows.map(function (row, index) {
      var sceneLabel = Number(row.scene || 0) > 0 ? ("Scene " + row.scene) : "Scene not numbered";
      var lineVoice = (pack.voices || []).find(function (voice) {
        var binding = voice.line_binding || {};
        return binding.number === index + 1 && binding.line === row.line &&
          binding.character === row.character && binding.scene === row.scene &&
          (binding.character_id || "") === (row.character_id || "");
      });
      var clipLabel = lineVoice ? "Recording imported · " + lineVoice.line_binding.duration_seconds + "s" +
        (lineVoice.line_binding.offscreen ? " · Off-screen (owner validation only)" : "") : "Line recording not imported";
      return '<div class="movie-dialogue-row"><p><strong>'  + escapeHtml(String(index + 1) + ". " + (row.character || "Unassigned")) + "</strong> · " + escapeHtml(sceneLabel) + "</p><p>" + escapeHtml(row.line || "") + '</p><p class="hint">' + escapeHtml(clipLabel) + '</p><label>Assign character<select data-dialogue-index="' + index + '">' + optionList(characters, row.character_id || "") + "</select></label></div>";
    }).join("") : '<p class="hint">Import a script to assign dialogue to Character Library entries.</p>';

    var scenes = pack.scenes || [];
    board.innerHTML = scenes.length ? scenes.map(function (scene) {
      var selected = scene.character_ids || (scene.character_id ? [scene.character_id] : []);
      var checks = (characters || []).map(function (row) {
        var checked = selected.indexOf(row.id) >= 0 ? " checked" : "";
        return '<label class="consent-row"><input type="checkbox" data-scene-character="' + escapeHtml(row.id || "") + '"' + checked + " /> " + escapeHtml(row.name || "") + "</label>";
      }).join("") || '<p class="hint">Import Character Library images before assigning this scene.</p>';
      var planned = (scene.characters || []).filter(Boolean).join(", ") || scene.character || "No characters named yet";
      return '<article class="movie-scene-card" data-scene-index="' + escapeHtml(String(scene.index || "")) + '"><h4>Scene ' + escapeHtml(String(scene.index || "")) + " · " + escapeHtml(scene.heading || "") + "</h4><p class=\"hint\">" + escapeHtml(scene.description || "") + "</p><p>Scene cast: " + escapeHtml(planned) + "</p><p>" + escapeHtml(scene.dialogue || "No dialogue assigned yet.") + '</p><div class="movie-scene-cast">' + checks + '</div><div class="grid"><label>Speaker<select data-scene-field="speaker_id">' + optionList(characters, scene.speaker_id || (scene.assignment_locked ? "" : scene.character_id) || "") + '</select></label><label class="wide">Interaction<input data-scene-field="interaction" maxlength="240" value="' + escapeHtml(scene.interaction || "") + '" /></label><label>Environment<select data-scene-field="environment_id">' + optionList(pack.environments || [], scene.environment_id || "") + '</select></label><label>Movement<select data-scene-field="movement_id">' + optionList(pack.movements || [], scene.movement_id || "") + '</select></label><label>Voice<select data-scene-field="voice_id">' + optionList((pack.voices || []).filter(function (voice) { return !voice.line_binding; }), scene.voice_id || "") + '</select></label><label>Soundtrack<select data-scene-field="soundtrack_id">' + optionList(pack.soundtracks || [], scene.soundtrack_id || "") + '</select></label><label>Sound effect<select data-scene-field="sfx_id">' + optionList(pack.sfx || [], scene.sfx_id || "") + "</select></label></div></article>";
    }).join("") : '<p class="hint">Import a storyboard to assign characters, environments, movements, voices, and soundtracks to each scene.</p>';

    var missingRows = (state && state.missing_assets) || pack.missing_assets || [];
    missing.innerHTML = missingRows.length ? missingRows.map(function (row) {
      return '<div class="movie-missing-item"><strong>' + escapeHtml(row.kind || "asset") + " · " + escapeHtml(row.name || "") + "</strong><p>" + escapeHtml(row.detail || "") + "</p></div>";
    }).join("") : '<p class="hint">No missing Movie Studio assets are listed for the current package. Production still stays closed while Release STOP is active.</p>';

    if (gate) {
      var blockers = ((state && state.production && state.production.blockers) || []).join(" ");
      gate.textContent = blockers || "Release STOP is active. Production stays closed.";
    }
    var planEl = $("movie-render-plan");
    if (planEl) {
      var plan = (state && state.render_plan) || {};
      var bound = [];
      (plan.scenes || []).forEach(function (scene) {
        (scene.character_names || []).forEach(function (name) {
          if (name && bound.indexOf(name) < 0) bound.push(name);
        });
      });
      if (plan.preset_substituted) {
        planEl.textContent = "Renderer binding refused a preset substitution.";
      } else if (bound.length) {
        var budget = plan.resource_budget || {};
        var detail = budget.detail ? (" Detail " + budget.detail + ".") : "";
        var safe = budget.safe_character_count ? (" Resource budget on this machine allows up to " + budget.safe_character_count + " characters at that detail.") : "";
        planEl.textContent = "Renderer plan bound imported identities: " + bound.join(", ") + ". No preset character was substituted." + detail + safe + " Render stays closed.";
      } else {
        planEl.textContent = "Renderer binding waits for imported Character Library images. Preset characters are not used as substitutes.";
      }
    }

    var projectId = activeProjectId();
    var pendingImages = Array.prototype.slice.call(library.querySelectorAll("img[data-asset-id]"));
    var imageCursor = 0;
    function loadNextImage() {
      if (imageCursor >= pendingImages.length) return;
      var img = pendingImages[imageCursor++];
      showImage(img, projectId, img.getAttribute("data-asset-id")).catch(function () {}).then(loadNextImage);
    }
    for (var worker = 0; worker < 4; worker += 1) loadNextImage();
    setStatus(projectId ? "Movie Studio package loaded for the active project." : "Select a project to open Movie Studio.");
    if (projectId && pack.validation_asset_id) {
      playValidation(projectId, pack.validation_asset_id).catch(function () {});
    } else {
      hideValidation();
    }
    var pendingName = $("movie-character-name");
    if (pendingName && pendingName.value && roleSelectReady() && $("movie-character-role").dataset.touched !== "true") {
      var loadedMatch = libraryMatch(pendingName.value);
      if (loadedMatch) {
        $("movie-character-role").dataset.copied = "true";
        $("movie-character-role").value = loadedMatch.role || "main";
      }
    }
  }

  function roleSelectReady() {
    return !!$("movie-character-role");
  }

  window.noteMovieStudioProject = function (projectId) {
    var nextProject = projectId || "";
    if (roleProject === null) {
      roleProject = nextProject;
      return;
    }
    if (nextProject === roleProject) return;
    roleProject = nextProject;
    movieState = null;
    libraryProject = null;
    privatePreviewEpoch += 1;
    imageCache = {};
    ["movie-character-library", "movie-removed-characters", "movie-dialogue-list", "movie-scene-board", "movie-missing-assets"].forEach(function (id) {
      var node = $(id);
      if (node) node.textContent = "";
    });
    var frame = $("movie-frame-preview");
    if (frame) { frame.removeAttribute("src"); frame.hidden = true; }
    hideValidation();
    stopValidationWatch();
    resetCharacterImportForm();
  };

  window.restoreMovieStudio = function (detail) {
    var nextProject = "";
    if (detail) nextProject = (detail.project && detail.project.id) || activeProjectId();
    if (nextProject && activeProjectId() && nextProject !== activeProjectId()) return;
    window.noteMovieStudioProject(nextProject);
    if (!detail) {
      movieState = null;
      libraryProject = null;
      renderMovieStudio({ package: {}, missing_assets: [] });
      setStatus("Select a project to open Movie Studio.");
      return;
    }
    if (detail.movie_studio) {
      renderMovieStudio(detail.movie_studio);
      resumeValidationJob(nextProject);
      return;
    }
    var projectId = (detail.project && detail.project.id) || activeProjectId();
    if (!projectId) return;
    api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio").then(function (state) {
      if (activeProjectId() !== projectId) return;
      renderMovieStudio(state);
      resumeValidationJob(projectId);
    }).catch(function (err) {
      setStatus(err.message || "Movie Studio could not be loaded.");
    });
  };

  function requireProject() {
    var projectId = activeProjectId();
    if (!projectId) {
      showBanner("Create or select a project first.", false);
      return "";
    }
    return projectId;
  }

  function fileOf(id) {
    var input = $(id);
    return input && input.files && input.files[0] ? input.files[0] : null;
  }

  async function importFile(path, file, extra) {
    var projectId = requireProject();
    if (!projectId || !file) {
      if (!file) showBanner("Choose a file to import.", false);
      return;
    }
    var form = new FormData();
    form.append("file", file);
    Object.keys(extra || {}).forEach(function (key) { form.append(key, extra[key]); });
    var state = await formPost("/api/nova/creative/projects/" + encodeURIComponent(projectId) + path, form);
    if (activeProjectId() !== projectId) return { stale: true };
    renderMovieStudio(state);
    return state;
  }

  function bind(id, handler) {
    var el = $(id);
    if (el) el.addEventListener("click", handler);
  }

  bind("movie-import-storyboard", async function () {
    try {
      await importFile("/movie-studio/storyboard", fileOf("movie-storyboard-file"));
      showBanner("Storyboard imported into Movie Studio. No scenes were generated.", true);
    } catch (err) { showBanner(err.message || "Storyboard import failed.", false); }
  });
  bind("movie-import-script", async function () {
    try {
      await importFile("/movie-studio/script", fileOf("movie-script-file"));
      showBanner("Script imported. Assign each dialogue line to a Character Library entry.", true);
    } catch (err) { showBanner(err.message || "Script import failed.", false); }
  });
  bind("movie-import-character", async function () {
    try {
      if (!$("movie-character-authorized") || !$("movie-character-authorized").checked) {
        showBanner("Authorize the character reference image before importing it.", false);
        return;
      }
      var roleSelect = $("movie-character-role");
      var known = libraryMatch(($("movie-character-name") && $("movie-character-name").value) || "");
      if (roleSelect && roleSelect.dataset.touched !== "true") {
        if (known) {
          roleSelect.dataset.copied = "true";
          roleSelect.value = known.role || "main";
        } else if (roleSelect.dataset.copied === "true") {
          roleSelect.dataset.copied = "";
          roleSelect.value = "main";
        }
      }
      var roleToSend = "";
      if (roleSelect && (roleSelect.dataset.touched === "true" || roleSelect.dataset.copied === "true")) {
        roleToSend = roleSelect.value || "";
      }
      var startedProject = activeProjectId();
      var imported = await importFile("/movie-studio/characters/image", fileOf("movie-character-file"), {
        name: ($("movie-character-name") && $("movie-character-name").value) || "",
        role: roleToSend,
        clothing: ($("movie-character-clothing") && $("movie-character-clothing").value) || "",
        profile: ($("movie-character-profile") && $("movie-character-profile").value) || "",
        authorized: "true"
      });
      if (!imported || imported.stale || activeProjectId() !== startedProject) return;
      resetCharacterImportForm();
      showBanner("Character reference image registered in the Character Library.", true);
    } catch (err) { showBanner(err.message || "Character image import failed.", false); }
  });
  bind("movie-import-environment", async function () {
    try {
      if (!$("movie-environment-authorized") || !$("movie-environment-authorized").checked) {
        showBanner("Authorize the environment image before importing it.", false);
        return;
      }
      await importFile("/movie-studio/environments", fileOf("movie-environment-file"), {
        name: ($("movie-environment-name") && $("movie-environment-name").value) || "",
        authorized: "true"
      });
      showBanner("Environment image imported.", true);
    } catch (err) { showBanner(err.message || "Environment import failed.", false); }
  });
  bind("movie-import-voice", async function () {
    try {
      if (!$("movie-voice-authorized") || !$("movie-voice-authorized").checked) {
        showBanner("Authorize the voice file before importing it.", false);
        return;
      }
      var importedLine = ($("movie-voice-line") && $("movie-voice-line").value) || "";
      var importedVoice = await importFile("/movie-studio/voices", fileOf("movie-voice-file"), {
        name: ($("movie-voice-name") && $("movie-voice-name").value) || "",
        dialogue_line: importedLine || "0",
        duration_seconds: ($("movie-voice-duration") && $("movie-voice-duration").value) || "0",
        offscreen: $("movie-voice-offscreen") && $("movie-voice-offscreen").checked ? "true" : "false",
        authorized: "true"
      });
      if (!importedVoice || importedVoice.stale) return;
      // Left filled in, these would send the next default voice to this line instead.
      ["movie-voice-line", "movie-voice-duration", "movie-voice-file"].forEach(function (id) { if ($(id)) $(id).value = ""; });
      if ($("movie-voice-offscreen")) $("movie-voice-offscreen").checked = false;
      showBanner(importedLine ? "Recording imported for dialogue line " + importedLine + "." : "Voice imported for the named Character Library entry.", true);
    } catch (err) { showBanner(err.message || "Voice import failed.", false); }
  });
  bind("movie-import-sfx", async function () {
    try {
      if (!$("movie-sfx-authorized") || !$("movie-sfx-authorized").checked) {
        showBanner("Authorize the sound effect before importing it.", false);
        return;
      }
      await importFile("/movie-studio/sfx", fileOf("movie-sfx-file"), {
        name: ($("movie-sfx-name") && $("movie-sfx-name").value) || "",
        authorized: "true"
      });
      showBanner("Sound effect imported.", true);
    } catch (err) { showBanner(err.message || "Sound effect import failed.", false); }
  });
  bind("movie-import-soundtrack", async function () {
    try {
      if (!$("movie-soundtrack-authorized") || !$("movie-soundtrack-authorized").checked) {
        showBanner("Authorize the soundtrack before importing it.", false);
        return;
      }
      await importFile("/movie-studio/soundtracks", fileOf("movie-soundtrack-file"), {
        name: ($("movie-soundtrack-name") && $("movie-soundtrack-name").value) || "",
        authorized: "true"
      });
      showBanner("Soundtrack imported.", true);
    } catch (err) { showBanner(err.message || "Soundtrack import failed.", false); }
  });
  bind("movie-import-rig", async function () {
    try {
      await importFile("/movie-studio/rigs", fileOf("movie-rig-file"), {
        name: ($("movie-rig-name") && $("movie-rig-name").value) || ""
      });
      showBanner("Rigging manifest imported for the named character.", true);
    } catch (err) { showBanner(err.message || "Rigging import failed.", false); }
  });
  bind("movie-import-movement", async function () {
    try {
      await importFile("/movie-studio/movements", fileOf("movie-movement-file"), {
        name: ($("movie-movement-name") && $("movie-movement-name").value) || ""
      });
      showBanner("Movement manifest imported.", true);
    } catch (err) { showBanner(err.message || "Movement import failed.", false); }
  });

  function collectAssignments() {
    var scenes = [];
    Array.prototype.forEach.call(document.querySelectorAll("#movie-scene-board .movie-scene-card"), function (card) {
      var row = { index: Number(card.getAttribute("data-scene-index") || 0) };
      Array.prototype.forEach.call(card.querySelectorAll("[data-scene-field]"), function (select) {
        row[select.getAttribute("data-scene-field")] = select.value || "";
      });
      row.character_ids = [];
      Array.prototype.forEach.call(card.querySelectorAll("[data-scene-character]"), function (box) {
        if (box.checked) row.character_ids.push(box.getAttribute("data-scene-character") || "");
      });
      row.character_id = row.character_ids[0] || "";
      if (row.speaker_id && row.character_ids.indexOf(row.speaker_id) < 0) {
        throw new Error("Scene " + row.index + " speaker must be one of the characters assigned to that scene.");
      }
      scenes.push(row);
    });
    var dialogue = ((movieState && movieState.package && movieState.package.dialogue) || []).map(function (row, index) {
      var select = document.querySelector('#movie-dialogue-list [data-dialogue-index="' + index + '"]');
      return {
        character: row.character || "",
        line: row.line || "",
        scene: row.scene || 0,
        character_id: select ? select.value : (row.character_id || "")
      };
    });
    return {
      scenes: scenes,
      dialogue: dialogue,
      production_kind: ($("movie-production-kind") && $("movie-production-kind").value) || ""
    };
  }

  function characterCard(button) {
    return button && button.closest ? button.closest("[data-character-id]") : null;
  }

  async function downloadCharacterImage(projectId, assetId, fileName) {
    var path = "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/assets/" + encodeURIComponent(assetId) + "/file";
    var shared = window.AmiCorSession || null;
    var res;
    if (shared && typeof shared.ensureReady === "function") await shared.ensureReady();
    if (shared && typeof shared.authFetch === "function") res = await shared.authFetch(path, { method: "GET" });
    else res = await fetch(path, { headers: token() ? { Authorization: "Bearer " + token() } : {} });
    if (!res.ok) throw new Error("Reference image could not be downloaded. (" + res.status + ")");
    var blob = await res.blob();
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = fileName || "character-reference.png";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  function poseNeedsReselection(state, characterId) {
    var pack = (state && state.package) || {};
    var character = (pack.characters || []).find(function (row) { return row.id === characterId; }) || {};
    var rig = (pack.rigs || []).find(function (row) { return row.id === character.rig_id; }) || {};
    var manifest = rig.manifest || {};
    return !!(manifest.source_crop || manifest.source_outline) && manifest.source_image_asset_id !== character.image_asset_id;
  }

  function bindCharacterLibraryActions() {
    var library = $("movie-character-library");
    var removedLibrary = $("movie-removed-characters");
    if (library && library.dataset.bound !== "true") {
      library.dataset.bound = "true";
      library.addEventListener("click", async function (event) {
        var button = event.target && event.target.closest ? event.target.closest("button") : null;
        if (!button || !library.contains(button)) return;
        var card = characterCard(button);
        var projectId = requireProject();
        if (!card || !projectId) return;
        var characterId = card.getAttribute("data-character-id") || "";
        var character = ((movieState && movieState.package && movieState.package.characters) || []).find(function (row) { return row.id === characterId; });
        try {
          if (button.classList.contains("movie-character-preview")) {
            var image = card.querySelector("img[data-asset-id]");
            if (!image || !character || !character.image_asset_id) throw new Error("No reference image is registered for this character.");
            imageCache[projectId + ":" + character.image_asset_id] = "";
            var opened = await showImage(image, projectId, character.image_asset_id);
            if (activeProjectId() !== projectId) return;
            if (!opened) throw new Error("Reference image preview requires the signed-in owner session.");
            showBanner("Reference image preview opened for " + (character.name || "this character") + ".", true);
            return;
          }
          if (button.classList.contains("movie-character-download")) {
            if (!character || !character.image_asset_id) throw new Error("No reference image is registered for this character.");
            await downloadCharacterImage(projectId, character.image_asset_id, (character.name || "character") + "-reference.png");
            showBanner("Reference image download started for " + (character.name || "this character") + ".", true);
            return;
          }
          if (button.classList.contains("movie-character-edit-toggle")) {
            var edit = card.querySelector(".movie-library-edit");
            if (edit) edit.hidden = !edit.hidden;
            return;
          }
          if (button.classList.contains("movie-character-save")) {
            var state = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/characters/" + encodeURIComponent(characterId), {
              method: "POST",
              body: JSON.stringify({
                name: (card.querySelector("[data-edit-name]") && card.querySelector("[data-edit-name]").value) || "",
                role: (card.querySelector("[data-edit-role]") && card.querySelector("[data-edit-role]").value) || "main",
                clothing: (card.querySelector("[data-edit-clothing]") && card.querySelector("[data-edit-clothing]").value) || "",
                profile: (card.querySelector("[data-edit-profile]") && card.querySelector("[data-edit-profile]").value) || ""
              })
            });
            if (activeProjectId() !== projectId) return;
            renderMovieStudio(state);
            showBanner("Character Library entry updated. Assignments, rigging, and voice stayed with this character.", true);
            return;
          }
          if (button.classList.contains("movie-character-replace")) {
            var fileInput = card.querySelector("[data-replace-file]");
            var authorized = card.querySelector("[data-replace-authorized]");
            var file = fileInput && fileInput.files && fileInput.files[0];
            if (!authorized || !authorized.checked) throw new Error("Authorize the replacement reference image before saving it.");
            if (!file) throw new Error("Choose a replacement reference image.");
            var form = new FormData();
            form.append("file", file);
            form.append("authorized", "true");
            var replaced = await formPost("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/characters/" + encodeURIComponent(characterId) + "/image", form);
            if (activeProjectId() !== projectId) return;
            imageCache = {};
            renderMovieStudio(replaced);
            showBanner(poseNeedsReselection(replaced, characterId)
              ? "Reference image replaced. Assignments and voice were kept, but the selected pose belongs to the old image. Import updated rigging for this character before previewing or encoding."
              : "Reference image replaced. Existing assignments, rigging, and voice settings were kept.", true);
            return;
          }
          if (button.classList.contains("movie-character-remove")) {
            var panel = card.querySelector(".movie-library-remove");
            var usage = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/characters/" + encodeURIComponent(characterId) + "/usage");
            if (activeProjectId() !== projectId || !panel) return;
            var usageText = usage.in_use
              ? ((character && character.name) || "This character") + " is used in " + (usage.scenes || []).map(function (row) { return "scene " + row.index; }).concat((usage.dialogue || []).length ? ["assigned dialogue"] : []).join(", ") + "."
              : ((character && character.name) || "This character") + " is not assigned to a scene or dialogue line.";
            var usageNode = panel.querySelector(".movie-character-usage");
            if (usageNode) usageNode.textContent = usageText + " Removal stays recoverable.";
            var ack = panel.querySelector(".movie-character-usage-ack");
            if (ack) ack.hidden = !usage.in_use;
            panel.hidden = false;
            return;
          }
          if (button.classList.contains("movie-character-remove-confirm")) {
            var removePanel = card.querySelector(".movie-library-remove");
            var confirmed = removePanel && removePanel.querySelector("[data-remove-confirm]");
            var usageAck = removePanel && removePanel.querySelector("[data-remove-usage]");
            if (!confirmed || !confirmed.checked) throw new Error("Confirm removal before changing the Character Library.");
            var removedState = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/characters/" + encodeURIComponent(characterId) + "/remove", {
              method: "POST",
              body: JSON.stringify({ confirm: true, acknowledge_scene_usage: !!(usageAck && usageAck.checked) })
            });
            if (activeProjectId() !== projectId) return;
            renderMovieStudio(removedState);
            showBanner("Character removed from this project. The entry can be restored.", true);
          }
        } catch (err) { showBanner(err.message || "Character Library update failed.", false); }
      });
    }
    if (removedLibrary && removedLibrary.dataset.bound !== "true") {
      removedLibrary.dataset.bound = "true";
      removedLibrary.addEventListener("click", async function (event) {
        var button = event.target && event.target.closest ? event.target.closest(".movie-character-restore") : null;
        if (!button) return;
        var card = characterCard(button);
        var projectId = requireProject();
        if (!card || !projectId) return;
        try {
          var state = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/characters/" + encodeURIComponent(card.getAttribute("data-character-id") || "") + "/restore", {
            method: "POST",
            body: "{}"
          });
          if (activeProjectId() !== projectId) return;
          renderMovieStudio(state);
          showBanner("Character restored with the saved assignments, rigging, and voice settings.", true);
        } catch (err) { showBanner(err.message || "Character could not be restored.", false); }
      });
    }
  }

  bind("movie-save-assignments", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    var epoch = privatePreviewEpoch;
    try {
      var state = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/assign", {
        method: "POST",
        body: JSON.stringify(collectAssignments())
      });
      if (epoch !== privatePreviewEpoch || !token() || activeProjectId() !== projectId) return;
      kindDirty = false;
      renderMovieStudio(state);
      showBanner("Scene and dialogue assignments saved.", true);
    } catch (err) { showBanner(err.message || "Assignments could not be saved.", false); }
  });
  bind("movie-save-project", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    var epoch = privatePreviewEpoch;
    try {
      await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/assign", {
        method: "POST",
        body: JSON.stringify(collectAssignments())
      });
      var state = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/save", { method: "POST", body: "{}" });
      if (epoch !== privatePreviewEpoch || !token() || activeProjectId() !== projectId) return;
      kindDirty = false;
      renderMovieStudio(state);
      showBanner("Movie Studio project saved. Imported assets stay on this project.", true);
    } catch (err) { showBanner(err.message || "Movie Studio project could not be saved.", false); }
  });
  bind("movie-reload-project", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    try {
      var state = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio");
      if (activeProjectId() !== projectId) return;
      kindDirty = false;
      resetCharacterRoleChoice();
      renderMovieStudio(state);
      showBanner("Movie Studio project reloaded. Imported assets were restored.", true);
      resumeValidationJob(projectId);
    } catch (err) { showBanner(err.message || "Movie Studio project could not be reloaded.", false); }
  });
  bind("movie-bind-renderer", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    try {
      var plan = await api("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/render-plan");
      if (movieState) movieState.render_plan = plan;
      renderMovieStudio(movieState || { package: {}, render_plan: plan, missing_assets: [] });
      showBanner(plan.ready ? "Imported Character Library assets are bound to the renderer. No movie was rendered." : "Renderer binding is incomplete. Missing imported assets stay listed.", !!plan.ready);
    } catch (err) { showBanner(err.message || "Renderer binding failed.", false); }
  });
  bind("movie-preview-frame", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    try {
      var shared = window.AmiCorSession || null;
      var res;
      if (shared && typeof shared.authFetch === "function") {
        res = await shared.authFetch("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/preview-frame", { method: "POST" });
      } else {
        var headers = {};
        if (token()) headers.Authorization = "Bearer " + token();
        res = await fetch("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/preview-frame", { method: "POST", headers: headers });
      }
      if (!res.ok) {
        var body = null;
        try { body = await res.json(); } catch (err) { body = null; }
        var detail = body && (body.detail || body.message);
        if (detail && typeof detail === "object") detail = detail.message || JSON.stringify(detail);
        throw new Error(detail || "Imported scene frame could not be previewed.");
      }
      var blob = await res.blob();
      var preview = $("movie-frame-preview");
      if (preview) {
        var dataUrl = await new Promise(function (resolve, reject) {
          var reader = new FileReader();
          reader.onload = function () { resolve(String(reader.result || "")); };
          reader.onerror = function () { reject(new Error("Imported scene frame could not be read.")); };
          reader.readAsDataURL(blob);
        });
        if (!token() || activeProjectId() !== projectId) return;
        preview.src = dataUrl;
        preview.hidden = false;
      }
      showBanner("Previewed one imported scene frame inside Creative Studio. No movie was encoded.", true);
    } catch (err) { showBanner(err.message || "Imported scene frame could not be previewed.", false); }
  });
  var validationPlayToken = 0;
  function hideValidation() {
    validationPlayToken += 1;
    var video = $("movie-validation-video");
    if (!video) return;
    if (video.src && String(video.src).indexOf("blob:") === 0) URL.revokeObjectURL(video.src);
    video.pause();
    video.removeAttribute("src");
    video.src = "";
    video.load();
    video.hidden = true;
  }

  async function playValidation(projectId, assetId) {
    var video = $("movie-validation-video");
    if (!video || !assetId) {
      hideValidation();
      return;
    }
    var playToken = ++validationPlayToken;
    var path = "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/assets/" + encodeURIComponent(assetId) + "/file";
    var shared = window.AmiCorSession || null;
    var res;
    if (shared && typeof shared.authFetch === "function") {
      res = await shared.authFetch(path, { method: "GET" });
    } else {
      var headers = {};
      if (token()) headers.Authorization = "Bearer " + token();
      res = await fetch(path, { headers: headers });
    }
    if (!res.ok) throw new Error("Validation MP4 could not be opened.");
    var blob = await res.blob();
    if (playToken !== validationPlayToken || !token() || activeProjectId() !== projectId) return;
    if (video.src && String(video.src).indexOf("blob:") === 0) URL.revokeObjectURL(video.src);
    video.src = URL.createObjectURL(blob);
    video.hidden = false;
  }

  // One watcher per active owner/project. Reloading or switching back reattaches
  // to the persisted job; a status GET never submits a new encode.
  var validationWatch = null;
  function validationJobPath(projectId) {
    return "/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/validation-encode/jobs";
  }

  function watchStillCurrent(watch) {
    return validationWatch === watch && activeProjectId() === watch.projectId && !!token();
  }

  function setValidationBusy(busy) {
    var button = $("movie-validation-encode");
    if (button) button.disabled = busy;
  }

  function stopValidationWatch() {
    if (validationWatch && validationWatch.timer) clearTimeout(validationWatch.timer);
    validationWatch = null;
    setValidationBusy(false);
  }

  async function pollValidation(watch, initial) {
    if (!watchStillCurrent(watch)) return;
    try {
      var status = initial || await api(validationJobPath(watch.projectId));
      if (!watchStillCurrent(watch)) return;
      var job = status && status.job;
      if (!job) return stopValidationWatch();
      if (job.status === "QUEUED" || job.status === "RUNNING") {
        watch.wasRunning = true;
        setValidationBusy(true);
        setStatus(job.message || "Encoding private owner validation MP4.");
        watch.timer = setTimeout(function () { pollValidation(watch); }, 3000);
        return;
      }
      if (job.status === "GENERATED") {
        var assetId = (job.result_asset_ids || [])[0];
        if (assetId && (!movieState || !(movieState.package || {}).validation_asset_id ||
            (movieState.package || {}).validation_asset_id !== assetId)) {
          var state = await api("/api/nova/creative/projects/" + encodeURIComponent(watch.projectId) + "/movie-studio");
          if (!watchStillCurrent(watch)) return;
          renderMovieStudio(state);
        }
        if ((watch.explicit || watch.wasRunning) && movieState && (movieState.package || {}).validation_asset_id === assetId) {
          showBanner("Owner validation MP4 ready. Release STOP stays active. Audio-clock mouth activity is not phoneme-aligned lip sync.", true);
        }
      } else {
        showBanner(job.message || "Owner validation did not finish. Saved assets are preserved.", false);
      }
      stopValidationWatch();
    } catch (err) {
      if (!watchStillCurrent(watch)) return;
      if (watch.explicit || watch.wasRunning) {
        // A failed status check does not mean the background encode failed.
        showBanner("Validation status temporarily unavailable. Reload Movie Studio to reconnect to the saved job; do not submit another render.", false);
      }
      stopValidationWatch();
    }
  }

  function resumeValidationJob(projectId) {
    if (!projectId || !token() || validationWatch) return;
    var watch = { projectId: projectId, explicit: false, wasRunning: false, timer: null };
    validationWatch = watch;
    pollValidation(watch);
  }

  window.playMovieValidation = playValidation;
  bind("movie-validation-encode", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    var button = $("movie-validation-encode");
    if (button && button.disabled) return;
    stopValidationWatch();
    var watch = { projectId: projectId, explicit: true, wasRunning: false, timer: null };
    validationWatch = watch;
    setValidationBusy(true);
    try {
      var started = await api(validationJobPath(projectId), { method: "POST", body: "{}" });
      if (!watchStillCurrent(watch)) return;
      showBanner("Private owner validation queued. You can reload and reconnect while it renders. Release STOP stays active.", true);
      await pollValidation(watch, started);
    } catch (err) {
      if (!watchStillCurrent(watch)) return;
      showBanner((err.message || "Unable to confirm validation submission.") + " Reload Movie Studio to check saved status before retrying.", false);
      stopValidationWatch();
      resumeValidationJob(projectId);
    }
  });
  bind("movie-produce", async function () {
    var projectId = requireProject();
    if (!projectId) return;
    try {
      var shared = window.AmiCorSession || null;
      var headers = { "Content-Type": "application/json" };
      var res;
      if (shared && typeof shared.authFetch === "function") {
        res = await shared.authFetch("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/produce", { method: "POST", body: "{}" });
      } else {
        if (token()) headers.Authorization = "Bearer " + token();
        res = await fetch("/api/nova/creative/projects/" + encodeURIComponent(projectId) + "/movie-studio/produce", { method: "POST", headers: headers, body: "{}" });
      }
      var body = await res.json();
      var detail = body && body.detail ? body.detail : body;
      var missing = (detail && detail.missing_assets) || [];
      var gate = $("movie-production-gate");
      if (gate) {
        gate.textContent = (detail && detail.message) || "Release STOP is active. Production stays closed.";
      }
      if (missing.length && movieState) {
        movieState.missing_assets = missing;
        renderMovieStudio(movieState);
      }
      showBanner((detail && detail.message) || "Release STOP is active. No movie was rendered.", false);
    } catch (err) { showBanner(err.message || "Production stayed closed.", false); }
  });
  var kindSelect = $("movie-production-kind");
  if (kindSelect) {
    kindSelect.addEventListener("change", function () { kindDirty = true; });
  }
  var roleSelect = $("movie-character-role");
  if (roleSelect) {
    roleSelect.addEventListener("change", function () {
      roleSelect.dataset.touched = "true";
      roleSelect.dataset.copied = "";
    });
  }
  var nameInput = $("movie-character-name");
  if (nameInput) {
    nameInput.addEventListener("change", function () {
      if (!roleSelect) return;
      var match = libraryMatch(nameInput.value);
      if (match) {
        if (roleSelect.dataset.touched === "true") return;
        roleSelect.dataset.copied = "true";
        roleSelect.value = match.role || "main";
        return;
      }
      if (roleSelect.dataset.touched !== "true" && roleSelect.dataset.copied === "true") {
        roleSelect.dataset.copied = "";
        roleSelect.value = "main";
      }
    });
  }
})();
