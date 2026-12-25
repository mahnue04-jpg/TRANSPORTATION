(function () {
  "use strict";

  var strings = {};
  var locale = window.localStorage.getItem("stay360.locale") || "en";
  var viewGeneration = 0;
  var checkInAttempt = 0;
  var checkInBusy = false;
  var dashboardLoad = 0;

  function text(key) {
    return strings[key] || key;
  }

  function applyLocale() {
    document.documentElement.lang = locale === "en" ? "en" : locale;
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i += 1) {
      var key = nodes[i].getAttribute("data-i18n");
      if (strings[key]) {
        nodes[i].textContent = strings[key];
      }
    }
    var product = strings["product.name"];
    var descriptor = strings["product.descriptor"];
    if (product && descriptor) {
      document.title = product + " \u2014 " + descriptor;
    }
  }

  function token() {
    return window.sessionStorage.getItem("stay360.token") || "";
  }

  function rememberToken() {
    var value = document.getElementById("token").value.trim();
    if (value) {
      window.sessionStorage.setItem("stay360.token", value);
    } else {
      window.sessionStorage.removeItem("stay360.token");
    }
    return value;
  }

  function clearOperationalView(keepCheckIn) {
    document.getElementById("hotel-name").textContent = "\u2014";
    document.getElementById("fixture-date").textContent = "\u2014";
    clearNode(document.getElementById("counts"));
    clearNode(document.getElementById("arrivals"));
    clearNode(document.getElementById("rooms"));
    clearNode(document.getElementById("lookup-result"));
    if (!keepCheckIn) {
      clearNode(document.getElementById("checkin-result"));
    }
    clearNode(document.getElementById("parking"));
    clearNode(document.getElementById("priority"));
    document.getElementById("arrivals-empty").hidden = false;
    document.getElementById("parking-empty").hidden = false;
    document.getElementById("priority-panel").hidden = true;
    document.getElementById("priority-empty").hidden = false;
  }

  function setStatus(message) {
    document.getElementById("session-status").textContent = message || "";
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function cell(row, value) {
    var item = document.createElement("td");
    item.textContent = value == null ? "" : String(value);
    row.appendChild(item);
  }

  function fillDefinition(target, pairs) {
    clearNode(target);
    pairs.forEach(function (pair) {
      var block = document.createElement("div");
      var term = document.createElement("dt");
      var detail = document.createElement("dd");
      term.textContent = pair[0];
      detail.textContent = pair[1] == null ? "" : String(pair[1]);
      block.appendChild(term);
      block.appendChild(detail);
      target.appendChild(block);
    });
  }

  function errorMessage(payload) {
    var detail = payload && payload.detail;
    var code = detail && detail.code;
    if (code === "reservation_not_found" || code === "guest_reservation_not_found" || code === "room_not_found") {
      return text("errors.not_found");
    }
    if (code === "role_not_permitted" || code === "tenant_not_enrolled" || code === "admin_required") {
      return text("errors.forbidden");
    }
    if (code === "not_eligible") {
      return text("errors.not_eligible");
    }
    return text("errors.generic");
  }

  function request(path, options) {
    var headers = { Accept: "application/json" };
    var bearer = token();
    if (bearer) {
      headers.Authorization = "Bearer " + bearer;
    }
    if (options && options.body) {
      headers["Content-Type"] = "application/json";
    }
    return fetch(path, {
      method: options && options.method ? options.method : "GET",
      headers: headers,
      body: options && options.body ? JSON.stringify(options.body) : undefined,
    }).then(function (response) {
      return response.json().then(function (payload) {
        if (!response.ok) {
          var error = new Error(errorMessage(payload));
          error.payload = payload;
          throw error;
        }
        return payload;
      });
    });
  }

  function renderCounts(dashboard) {
    document.getElementById("hotel-name").textContent = dashboard.hotel_name || "";
    document.getElementById("fixture-date").textContent = dashboard.fixture_date || "";
    var counts = dashboard.counts || {};
    fillDefinition(document.getElementById("counts"), [
      [text("table.reference"), counts.reservations],
      [text("nav.arrivals"), counts.arrivals_today],
      [text("readiness.ready"), counts.rooms_ready],
      [text("dashboard.rooms_not_ready"), counts.rooms_not_ready],
      [text("table.eligibility"), counts.eligible_check_in],
      [text("nav.checkin"), counts.simulated_checked_in],
    ]);
  }

  function renderArrivals(rows) {
    var body = document.getElementById("arrivals");
    clearNode(body);
    var empty = document.getElementById("arrivals-empty");
    empty.hidden = rows.length > 0;
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      cell(tr, row.reservation_reference);
      cell(tr, row.guest_label);
      cell(tr, row.room_number);
      cell(tr, row.arrival_mode + " · " + row.arrival_status + " · " + row.eta_local);
      cell(tr, row.room_readiness);
      cell(tr, row.check_in_eligibility);
      body.appendChild(tr);
    });
  }

  function renderRooms(rows) {
    var body = document.getElementById("rooms");
    clearNode(body);
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      cell(tr, row.room_number);
      cell(tr, row.reservation_reference);
      cell(tr, row.guest_label);
      cell(tr, row.housekeeping_status + " · " + row.room_readiness);
      body.appendChild(tr);
    });
  }

  function renderPriority(dashboard) {
    var panel = document.getElementById("priority-panel");
    var body = document.getElementById("priority");
    var empty = document.getElementById("priority-empty");
    clearNode(body);
    if (!dashboard.arrival_priority_enabled) {
      panel.hidden = true;
      empty.hidden = false;
      return;
    }
    panel.hidden = false;
    var rows = dashboard.housekeeping_priority || [];
    empty.hidden = rows.length > 0;
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      cell(tr, row.rank);
      cell(tr, row.room_number);
      cell(tr, row.reservation_reference);
      cell(tr, row.guest_label);
      cell(tr, row.arrival_status + " · " + row.eta_local);
      cell(tr, row.room_readiness);
      cell(tr, text("priority.reason." + row.priority_reason));
      body.appendChild(tr);
    });
  }

  function previewPairs(preview) {
    if (!preview) {
      return [];
    }
    return [
      [text("table.room"), preview.room_assignment === "assigned" ? preview.room_number : text("preview.unavailable")],
      [text("table.readiness"), preview.room_readiness || text("preview.unavailable")],
      [text("table.stall"), preview.stall_code || text("preview.unavailable")],
      [text("parking.title"), preview.stall_assignment],
      [text("parking.no_gate"), preview.gate_access],
      [text("checkin.no_payment"), String(preview.payment_captured)],
    ];
  }

  function renderParking(rows) {
    var body = document.getElementById("parking");
    clearNode(body);
    var empty = document.getElementById("parking-empty");
    empty.hidden = rows.length > 0;
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      cell(tr, row.stall_code);
      cell(tr, row.reservation_reference);
      cell(tr, row.guest_label);
      cell(tr, row.vehicle_label);
      cell(tr, row.status);
      body.appendChild(tr);
    });
  }

  function loadParking() {
    var started = viewGeneration;
    return request("/api/nova/stay360/parking").then(function (payload) {
      if (started !== viewGeneration || !token()) {
        return;
      }
      renderParking(payload.stalls || []);
    });
  }

  function loadDashboard(options) {
    var started = viewGeneration;
    dashboardLoad += 1;
    var loadId = dashboardLoad;
    var keepCheckIn = options && options.keepCheckIn;
    return request("/api/nova/stay360/dashboard").then(function (dashboard) {
      if (loadId !== dashboardLoad) {
        return;
      }
      if (started !== viewGeneration || !token()) {
        return;
      }
      renderCounts(dashboard);
      renderArrivals(dashboard.arrivals || []);
      renderPriority(dashboard);
      renderRooms(dashboard.rooms || []);
      setStatus(text("nav.dashboard"));
      return loadParking().catch(function (error) {
        if (started !== viewGeneration) {
          return;
        }
        clearNode(document.getElementById("parking"));
        document.getElementById("parking-empty").hidden = false;
        setStatus(error.message);
      });
    }).catch(function (error) {
      if (started !== viewGeneration || loadId !== dashboardLoad) {
        return;
      }
      clearOperationalView(keepCheckIn);
      setStatus(error.message);
    });
  }

  function loadLocale(next) {
    locale = next;
    window.localStorage.setItem("stay360.locale", locale);
    return request("/api/nova/stay360/locales/" + encodeURIComponent(locale)).then(function (payload) {
      strings = payload.strings || {};
      applyLocale();
    }).catch(function () {
      applyLocale();
    });
  }

  document.getElementById("priority-panel").hidden = true;
  var savedToken = window.sessionStorage.getItem("stay360.token") || "";
  if (savedToken) {
    document.getElementById("token").value = savedToken;
  }
  document.getElementById("locale").value = locale;
  document.getElementById("locale").addEventListener("change", function (event) {
    loadLocale(event.target.value);
  });
  document.getElementById("load-dashboard").addEventListener("click", function () {
    rememberToken();
    loadDashboard();
  });
  document.getElementById("clear-token").addEventListener("click", function () {
    viewGeneration += 1;
    checkInAttempt += 1;
    checkInBusy = false;
    window.sessionStorage.removeItem("stay360.token");
    document.getElementById("token").value = "";
    clearOperationalView();
    setStatus("");
  });
  document.getElementById("refresh-arrivals").addEventListener("click", function () {
    rememberToken();
    request("/api/nova/stay360/arrivals/refresh", { method: "POST", body: {} })
      .then(function () { return loadDashboard(); })
      .catch(function (error) { setStatus(error.message); });
  });
  document.getElementById("lookup-form").addEventListener("submit", function (event) {
    event.preventDefault();
    rememberToken();
    var reference = document.getElementById("lookup-reference").value.trim();
    request("/api/nova/stay360/reservations/" + encodeURIComponent(reference))
      .then(function (row) {
        fillDefinition(document.getElementById("lookup-result"), [
          [text("table.reference"), row.reservation_reference],
          [text("table.guest"), row.guest_label],
          [text("table.room"), row.room_number],
          [text("table.arrival"), row.arrival_detail],
          [text("table.readiness"), row.room_readiness],
          [text("table.eligibility"), row.check_in_eligibility],
        ]);
      })
      .catch(function (error) {
        fillDefinition(document.getElementById("lookup-result"), [[text("errors.generic"), error.message]]);
      });
  });
  document.getElementById("housekeeping-form").addEventListener("submit", function (event) {
    event.preventDefault();
    rememberToken();
    var room = document.getElementById("room-number").value.trim();
    var status = document.getElementById("housekeeping-status").value;
    request("/api/nova/stay360/rooms/" + encodeURIComponent(room) + "/housekeeping", {
      method: "POST",
      body: { status: status },
    }).then(function () {
      return loadDashboard();
    }).catch(function (error) {
      setStatus(error.message);
    });
  });
  document.getElementById("parking-form").addEventListener("submit", function (event) {
    event.preventDefault();
    rememberToken();
    var code = document.getElementById("stall-code").value.trim();
    var status = document.getElementById("parking-status").value;
    request("/api/nova/stay360/parking/" + encodeURIComponent(code) + "/status", {
      method: "POST",
      body: { status: status },
    }).then(function () {
      return loadDashboard();
    }).catch(function (error) {
      setStatus(error.message);
    });
  });
  document.getElementById("checkin-form").addEventListener("submit", function (event) {
    event.preventDefault();
    if (checkInBusy) {
      return;
    }
    rememberToken();
    var started = viewGeneration;
    checkInAttempt += 1;
    var attempt = checkInAttempt;
    checkInBusy = true;
    var reference = document.getElementById("checkin-reference").value.trim();
    request("/api/nova/stay360/reservations/" + encodeURIComponent(reference) + "/mobile-check-in", {
      method: "POST",
      body: {},
    }).then(function (result) {
      function showResult() {
        if (started !== viewGeneration || attempt !== checkInAttempt) {
          return;
        }
        fillDefinition(document.getElementById("checkin-result"), [
          [text("table.reference"), result.reservation_reference],
          [text("checkin.confirmation"), result.confirmation_code],
          [text("nav.checkin"), result.check_in_status],
          [text("checkin.no_door_access"), result.door_access],
          [text("checkin.no_payment"), String(result.payment_captured)],
        ].concat(previewPairs(result.assignment_preview)));
      }
      if (started !== viewGeneration || attempt !== checkInAttempt) {
        return;
      }
      showResult();
      if (attempt === checkInAttempt) {
        checkInBusy = false;
      }
      return loadDashboard({ keepCheckIn: true }).then(showResult);
    }).catch(function (error) {
      if (started !== viewGeneration || attempt !== checkInAttempt) {
        return;
      }
      var denied = error.payload && error.payload.detail && error.payload.detail.result;
      fillDefinition(document.getElementById("checkin-result"), [
        [text("errors.not_eligible"), error.message],
        [text("checkin.no_door_access"), denied ? denied.door_access : "not_issued"],
        [text("checkin.no_payment"), denied ? String(denied.payment_captured) : "false"],
      ]);
    }).then(function () {
      if (attempt === checkInAttempt) {
        checkInBusy = false;
      }
    });
  });

  loadLocale(locale);
})();
