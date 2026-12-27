(function () {
  var config = window.AMICOR_SITE || {};
  var button = document.querySelector("[data-menu-button]");
  var nav = document.querySelector("[data-nav]");
  if (button && nav) {
    button.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      button.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && nav.classList.contains("open")) {
        nav.classList.remove("open");
        button.setAttribute("aria-expanded", "false");
        button.focus();
      }
    });
    nav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        nav.classList.remove("open");
        button.setAttribute("aria-expanded", "false");
      });
    });
  }

  var year = document.querySelector("[data-year]");
  if (year) year.textContent = String(new Date().getFullYear());

  var printButton = document.querySelector("[data-print]");
  if (printButton) printButton.addEventListener("click", function () { window.print(); });

  var params = new URLSearchParams(window.location.search);
  // Persist only bounded campaign labels across navigation to the inquiry form.
  var allowedSources = ["facebook", "instagram", "tiktok", "youtube", "pinterest", "twitter", "x"];
  var campaignSource = (params.get("utm_source") || "").trim().toLowerCase();
  if (campaignSource === "x") campaignSource = "twitter";
  try {
    if (allowedSources.indexOf(campaignSource) !== -1) {
      sessionStorage.setItem("amicor-campaign-source", campaignSource);
    }
  } catch (err) { /* Storage can be unavailable. */ }
  function leadCampaignSource() {
    try {
      var saved = sessionStorage.getItem("amicor-campaign-source") || "";
      return allowedSources.indexOf(saved) !== -1 ? saved : "";
    } catch (err) { return allowedSources.indexOf(campaignSource) !== -1 ? campaignSource : ""; }
  }
  var productAliases = {
    "Autonomous Operations Agent": "Nova Operations Agent",
    "AMICOR Nova Create": "Nova Creative Studio",
    "Nova Create": "Nova Creative Studio",
    "Creative Studio": "Nova Creative Studio",
    "AMICOR Nova Today": "Nova Today",
    "AMICOR Nova Work & Revenue": "Work & Revenue",
    "Nova Work & Revenue": "Work & Revenue",
    "AMICOR Deliver": "AMICOR Delivery"
  };
  var product = document.getElementById("product");
  var requestedProduct = params.get("product");
  if (requestedProduct && productAliases[requestedProduct]) requestedProduct = productAliases[requestedProduct];
  if (product && requestedProduct) product.value = requestedProduct;
  var message = document.querySelector("[name=message]");
  var selectedPlan = params.get("plan");
  var operationsPlans = ["Starter Plan", "Starter Task", "Launch Operations", "Business Operations"];
  if (message && requestedProduct === "Nova Operations Agent" && operationsPlans.indexOf(selectedPlan) !== -1 && !message.value) {
    message.value = "Requested Operations plan: " + selectedPlan + "\nBusiness goal or task:\n";
  }

  if (message && params.get("intent") === "demo" && !message.value) {
    message.value = "I would like a product demo.";
  }

  if (message && params.get("intent") === "quote" && !message.value) {
    var commercialOffers = {
      "website-assessment": "Website assessment ($29 proposed)",
      "spreadsheet-services": "Spreadsheet services ($49 proposed)",
      "workflow-assessment": "Workflow assessment ($99 proposed)",
      "custom-quotation": "Custom quotation"
    };
    var requestedOffer = params.get("offer");
    var offerPrefix = "";
    if (requestedProduct === "Business Services" && requestedOffer && Object.prototype.hasOwnProperty.call(commercialOffers, requestedOffer)) {
      offerPrefix = "Requested commercial offer: " + commercialOffers[requestedOffer] + "\n";
    }
    message.value = offerPrefix + "Project goal:\nDeliverables needed:\nApproximate volume:\nDeadline:\n";
  }

  var form = document.querySelector("[data-early-access-form]");
  if (!form) return;

  var success = document.querySelector("[data-form-success]");
  var errorBox = document.querySelector("[data-form-error]");
  var submit = form.querySelector("[type=submit]");

  function show(el, on) {
    if (!el) return;
    el.classList.toggle("show", !!on);
  }

  function setFieldError(input, text) {
    var host = input.closest("label") || input.parentElement;
    var existing = host.querySelector(".field-error");
    if (!text) {
      if (existing) existing.remove();
      input.removeAttribute("aria-invalid");
      return;
    }
    if (!existing) {
      existing = document.createElement("span");
      existing.className = "field-error";
      host.appendChild(existing);
    }
    existing.textContent = text;
    input.setAttribute("aria-invalid", "true");
  }

  function validEmail(value) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    show(success, false);
    show(errorBox, false);
    var data = Object.fromEntries(new FormData(form).entries());
    var ok = true;

    if ((data.middle_name_confirm || "").trim()) {
      show(errorBox, true);
      if (errorBox) errorBox.textContent = "Request could not be sent.";
      return;
    }

    ["name", "email", "product", "message"].forEach(function (name) {
      var input = form.elements[name];
      if (!input) return;
      var value = String(data[name] || "").trim();
      if (!value) {
        setFieldError(input, "This field is required.");
        ok = false;
      } else if (name === "email" && !validEmail(value)) {
        setFieldError(input, "Enter a valid email address.");
        ok = false;
      } else {
        setFieldError(input, "");
      }
    });

    var consent = form.elements.consent;
    if (consent && !consent.checked) {
      setFieldError(consent, "Consent is required to submit this request.");
      ok = false;
    } else if (consent) {
      setFieldError(consent, "");
    }

    if (!ok) {
      show(errorBox, true);
      if (errorBox) errorBox.textContent = "Please correct the highlighted fields.";
      return;
    }

    var payload = {
      receivedAt: new Date().toISOString(),
      name: data.name.trim(),
      company: (data.company || "").trim(),
      email: data.email.trim(),
      phone: (data.phone || "").trim(),
      industry: (data.industry || "").trim(),
      companySize: data.companySize || "",
      product: data.product,
      message: data.message.trim(),
      consent: true,
      source: "amicor-public-website-w8",
      marketingSource: leadCampaignSource()
    };

    function saveLocal() {
      var submissions = [];
      try {
        submissions = JSON.parse(localStorage.getItem("amicor-early-access") || "[]");
      } catch (err) {
        submissions = [];
      }
      submissions.push(payload);
      try { localStorage.setItem("amicor-early-access", JSON.stringify(submissions)); } catch (err) { /* Storage may be disabled. */ }
    }

    function finishDelivered() {
      form.reset();
      if (product && requestedProduct) product.value = requestedProduct;
      show(success, true);
      if (success) {
        success.textContent = "Thank you. Your request was sent to AMICOR.";
        success.focus();
      }
    }

    var endpoint = (config.formEndpoint || "").trim();
    if (!endpoint) {
      saveLocal();
      form.reset();
      if (product && requestedProduct) product.value = requestedProduct;
      show(success, true);
      if (success) {
        success.textContent = "Request saved on this device only. It was not sent to AMICOR.";
        success.focus();
      }
      return;
    }

    if (submit) submit.disabled = true;
    fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (response) {
      if (!response.ok) throw new Error("endpoint");
      return response.json();
    }).then(function (result) {
      if (!result.ok || (!result.stored && !result.notified)) throw new Error("delivery");
      finishDelivered();
    }).catch(function () {
      saveLocal();
      show(errorBox, true);
      if (errorBox) {
        errorBox.textContent = "Delivery could not be confirmed. Please email info@getamicor.com or try again.";
      }
    }).finally(function () {
      if (submit) submit.disabled = false;
    });
  });
})();
