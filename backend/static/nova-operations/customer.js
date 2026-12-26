"use strict";
(function () {
  var PACKAGES = {
    starter: {label: "Starter Plan", amount: "$9.99"},
    starter_49: {label: "Starter Task", amount: "$49"},
    launch_99: {label: "Launch Operations", amount: "$99"},
    business_299: {label: "Business Operations", amount: "$299"}
  };

  var checkoutReady = false;
  var checkoutPending = false;
  var termsVersion = "";

  function syncPaymentButton() {
    el("continue-payment").disabled = !checkoutReady || checkoutPending ||
      !termsVersion || !el("terms-acceptance").checked;
  }

  function resetTerms() {
    checkoutReady = false;
    termsVersion = "";
    el("terms-acceptance").checked = false;
    el("terms-acceptance").disabled = true;
    el("starter-task-terms").hidden = true;
    el("terms-content").replaceChildren();
    el("terms-version").textContent = "";
    syncPaymentButton();
  }

  function showTerms(intent) {
    var terms = intent.terms;
    if (intent.terms_required !== true || !terms || typeof terms.version !== "string" ||
        !terms.version || !Array.isArray(terms.sections) || !terms.sections.length) return false;
    var content = el("terms-content");
    for (var i = 0; i < terms.sections.length; i++) {
      var section = terms.sections[i];
      if (!section || typeof section.title !== "string" || !Array.isArray(section.paragraphs) ||
          !section.paragraphs.length || !section.paragraphs.every(function (p) { return typeof p === "string" && p.length; })) {
        content.replaceChildren();
        return false;
      }
      var heading = document.createElement("h4");
      heading.textContent = section.title;
      content.appendChild(heading);
      section.paragraphs.forEach(function (paragraph) {
        var p = document.createElement("p");
        p.textContent = paragraph;
        content.appendChild(p);
      });
    }
    termsVersion = terms.version;
    el("terms-version").textContent = "Terms version: " + termsVersion;
    el("starter-task-terms").hidden = false;
    return true;
  }

  function el(id) { return document.getElementById(id); }
  function session() { return window.AmiCorSession || null; }
  function token() { return session() && session().getAccessToken ? session().getAccessToken() : ""; }
  function gate(value) { return value === "test" || value === "live" ? value : "closed"; }
  function status(message) { el("status").textContent = message; }
  function stripeHostedCheckout(url) {
    return typeof url === "string" && url.indexOf("https://checkout.stripe.com/") === 0 && url.indexOf(" ") < 0;
  }
  function signedInEmail() {
    var current = session();
    var profile = current && current.getSessionProfile ? current.getSessionProfile() : null;
    var email = profile && profile.email ? String(profile.email).trim() : "";
    return email.indexOf("@") > 0 && email.indexOf(" ") < 0 ? email : "";
  }

  function clearDeliveryFiles() {
    var files = el("delivery-files");
    if (files) files.replaceChildren();
  }

  async function downloadSpreadsheet(path, button) {
    button.disabled = true;
    try {
      var request = {method: "GET", cache: "no-store", credentials: "same-origin", headers: {"Accept": "text/csv"}};
      var current = session();
      var response = current && current.authFetch
        ? await current.authFetch(path, request)
        : await fetch(path, request);
      if (!response.ok) {
        status("The completed spreadsheet is not available on this account.");
        return;
      }
      var blob = await response.blob();
      var url = URL.createObjectURL(blob);
      var anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "nova-completed-task.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      var email = signedInEmail();
      status(email ? "Completed spreadsheet saved for " + email + "." : "Completed spreadsheet saved.");
    } catch (err) {
      status("The completed spreadsheet is not available on this account.");
    } finally {
      button.disabled = false;
    }
  }

  function showDeliveries(rows) {
    clearDeliveryFiles();
    var email = signedInEmail();
    var files = el("delivery-files");
    var offered = 0;
    (rows || []).forEach(function (row) {
      var path = row && typeof row.download_path === "string" ? row.download_path : "";
      if (path.indexOf("/api/nova/work/operations/customer/deliveries/") !== 0 || !files) return;
      var button = document.createElement("button");
      button.type = "button";
      button.textContent = "Download completed spreadsheet";
      button.addEventListener("click", function () { downloadSpreadsheet(path, button); });
      files.appendChild(button);
      offered += 1;
    });
    if (offered) {
      el("deliveries").textContent = offered + " completed spreadsheet" + (offered === 1 ? " is" : "s are") + " ready" + (email ? " for " + email : " on this account") + ".";
      return;
    }
    el("deliveries").textContent = email ? "No delivery is available for " + email + "." : "No delivery is available on this account.";
  }

  function selectedPackage() {
    var key = new URLSearchParams(window.location.search).get("operations_package") || "";
    return Object.prototype.hasOwnProperty.call(PACKAGES, key) ? key : "";
  }

  async function api(path, options) {
    var request = Object.assign({cache: "no-store", credentials: "same-origin"}, options || {});
    var headers = {"Accept": "application/json"};
    if (request.headers) Object.assign(headers, request.headers);
    request.headers = headers;
    var current = session();
    var response = current && current.authFetch
      ? await current.authFetch(path, request)
      : await fetch(path, request);
    var body = null;
    try { body = await response.json(); } catch (err) { body = null; }
    if (!response.ok) {
      var error = new Error("Request was not accepted");
      error.status = response.status;
      error.body = body;
      throw error;
    }
    return body;
  }

  function showEntry(which) {
    el("login-form").hidden = which !== "login";
    el("register-form").hidden = which !== "register";
  }

  function showAccount(on) {
    el("account").hidden = !on;
    if (!on) resetTerms();
    if (on) {
      el("login-form").hidden = true;
      el("register-form").hidden = true;
      return;
    }
    showEntry("login");
  }

  function describeSelection() {
    var key = selectedPackage();
    var known = PACKAGES[key];
    el("package-choice").textContent = known
      ? "Selected package: " + known.label + " (" + known.amount + ")."
      : "No package selected. Return to pricing and choose Starter Plan, Starter Task, Launch Operations, or Business Operations.";
  }

  function checkoutDenied(err) {
    var detail = err && err.body && typeof err.body.detail === "string" ? err.body.detail : "";
    if (err && err.status === 401) return "Sign in again to continue.";
    if (detail === "Owner accounts cannot open customer checkout") {
      return "This owner account cannot purchase. Sign in with the customer account.";
    }
    return "This account cannot open Operations checkout.";
  }

  function describeGates(fulfillment) {
    if (!fulfillment) return "Access gate: closed";
    var names = ["gate", "binding_gate", "delivery_gate", "adapter_gate", "execution_gate"];
    return names.filter(function (name) { return name in fulfillment; }).map(function (name) {
      return name.replace(/_/g, " ") + ": " + gate(fulfillment[name]);
    }).join(". ");
  }

  async function loadAccount() {
    var key = selectedPackage();
    showAccount(true);
    resetTerms();
    el("starter-workspace").hidden = key !== "starter";
    if (!key) {
      el("package-label").textContent = "No package selected";
      el("package-summary").textContent = "Return to pricing and choose Starter Plan, Starter Task, Launch Operations, or Business Operations.";
      el("gate-summary").textContent = "Access gate: closed";
      clearDeliveryFiles();
      el("deliveries").textContent = "No package is selected.";
      return;
    }
    var known = PACKAGES[key];
    var intent = await api("/api/nova/operations/checkout?package=" + encodeURIComponent(key));
    el("package-label").textContent = intent.label || known.label;
    el("package-summary").textContent = known.amount + " · authenticated checkout · payment session " + (intent.stripe_session_created ? "open" : "not opened");
    var acceptance = intent.acceptance_checkout === true;
    el("gate-summary").textContent = describeGates(intent.fulfillment) + ". Public sales: " + (intent.sales_enabled === true ? "open" : "closed") + (acceptance ? ". Acceptance checkout: open." : ".");
    var termsShown = key === "starter_49" && showTerms(intent);
    checkoutReady = termsShown && (intent.sales_enabled === true || acceptance) &&
      intent.fulfillment_available === true && intent.executes_work !== true;
    el("terms-acceptance").disabled = !checkoutReady;
    syncPaymentButton();
    el("continue-payment").dataset.package = key;
    try {
      var deliveries = await api("/api/nova/work/operations/customer/deliveries");
      var rows = deliveries && Array.isArray(deliveries.deliveries) ? deliveries.deliveries : [];
      showDeliveries(rows);
    } catch (err) {
      clearDeliveryFiles();
      var failedEmail = signedInEmail();
      el("deliveries").textContent = err.status === 401
        ? "Sign in to see deliveries."
        : (failedEmail ? "Delivery gate: closed for " + failedEmail + "." : "Delivery gate: closed");
    }
  }

  function responseDetail(payload) {
    return payload && typeof payload.detail === "string" ? payload.detail : "";
  }

  async function signIn(email, password) {
    var response = await fetch("/api/auth/login", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify({email: email, password: password})
    });
    var payload = null;
    try { payload = await response.json(); } catch (err) { payload = null; }
    if (!response.ok || !payload || !payload.access_token) {
      status(responseDetail(payload) || "Sign-in was not accepted.");
      return false;
    }
    if (session() && session().start) {
      session().start({
        userId: payload.user_id,
        email: payload.email,
        name: payload.display_name,
        role: payload.role,
        accessToken: payload.access_token,
        refreshToken: payload.refresh_token,
        organizationId: payload.organization_id,
        organization_name: payload.organization_name,
        authorizedRoles: payload.authorized_roles
      });
    }
    try {
      await loadAccount();
      status("Signed in. No payment was opened.");
    } catch (err) {
      status(checkoutDenied(err));
    }
    return true;
  }

  async function boot() {
    describeSelection();
    if (session() && session().ensureReady) await session().ensureReady();
    else if (session() && session().restore) session().restore();
    if (new URLSearchParams(window.location.search).get("signin") === "1") el("login-email").focus();
    if (!token()) {
      showAccount(false);
      status("Sign in with your Operations account.");
      return;
    }
    try {
      await loadAccount();
      status("Signed in. No payment was opened.");
    } catch (err) {
      showAccount(false);
      status(checkoutDenied(err));
    }
  }

  el("show-register").addEventListener("click", function () {
    showEntry("register");
    describeSelection();
    status("Create an Operations account. Your selected package stays on this page.");
    el("register-email").focus();
  });

  el("show-sign-in").addEventListener("click", function () {
    showEntry("login");
    describeSelection();
    status("Sign in with your Operations account.");
    el("login-email").focus();
  });

  el("login-form").addEventListener("submit", async function (event) {
    event.preventDefault();
    status("Checking your account…");
    var accepted = await signIn(el("login-email").value, el("login-password").value);
    if (accepted) el("login-password").value = "";
  });

  el("register-form").addEventListener("submit", async function (event) {
    event.preventDefault();
    status("Creating your Operations account…");
    var email = el("register-email").value;
    var password = el("register-password").value;
    var response = await fetch("/api/nova/operations/register", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify({
        email: email,
        password: password,
        display_name: el("register-name").value,
        organization_name: el("register-organization").value
      })
    });
    var payload = null;
    try { payload = await response.json(); } catch (err) { payload = null; }
    if (!response.ok) {
      status(responseDetail(payload) || "Registration was not accepted.");
      return;
    }
    el("register-password").value = "";
    var accepted = await signIn(email, password);
    if (!accepted) status("Account was created. Sign in was not accepted.");
  });

  el("terms-acceptance").addEventListener("change", syncPaymentButton);

  el("continue-payment").addEventListener("click", async function () {
    var key = el("continue-payment").dataset.package || "";
    if (key !== "starter_49" || !checkoutReady || checkoutPending || !termsVersion ||
        !el("terms-acceptance").checked || el("continue-payment").disabled) return;
    checkoutPending = true;
    syncPaymentButton();
    var opened = false;
    try {
      var created = await api("/api/nova/operations/checkout", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({package: key, terms_accepted: true, terms_version: termsVersion})
      });
      if (created && created.fulfillment_available === true && created.executes_work !== true && stripeHostedCheckout(created.checkout_url)) {
        opened = true;
        window.location.assign(created.checkout_url);
        return;
      }
      status("Payment stayed closed.");
    } catch (err) {
      var detail = err && err.body && typeof err.body.detail === "string" ? err.body.detail : "";
      if (err && (err.status === 409 || err.status === 401 || err.status === 403 || err.status === 503)) {
        resetTerms();
        status((detail || "Payment stayed closed.") + " Refresh the page to review the current terms and availability.");
      } else {
        status(detail || "Payment stayed closed.");
      }
    } finally {
      if (!opened) {
        checkoutPending = false;
        syncPaymentButton();
      }
    }
  });

  el("starter-workspace").addEventListener("click", async function (event) {
    event.preventDefault();
    var current = session();
    if (!current || !current.persistBrowserSessionCookie || !await current.persistBrowserSessionCookie()) {
      status("Sign in again to open the Starter workspace.");
      return;
    }
    var response = await current.authFetch("/api/nova/starter/interface", {
      method: "GET",
      cache: "no-store",
      credentials: "same-origin",
      headers: {"Accept": "text/html"}
    });
    if (response.status === 401) {
      status("Sign in again to open the Starter workspace.");
      return;
    }
    if (response.status === 403) {
      status("The Starter workspace opens after the $9.99 subscription is active.");
      return;
    }
    if (!response.ok) {
      status("The Starter workspace is not available on this account.");
      return;
    }
    window.location.assign("/api/nova/starter/interface");
  });

  boot();
})();
