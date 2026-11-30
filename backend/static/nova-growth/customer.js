(() => {
  const state = { token: localStorage.getItem("amicor_growth_token") || "" };
  const $ = (id) => document.getElementById(id);
  const banner = $("status-banner");

  function setBanner(text, kind = "warn") {
    banner.className = `banner ${kind}`;
    banner.textContent = text;
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const res = await fetch(path, { ...options, headers });
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { raw: text };
    }
    if (!res.ok) {
      const detail = data.detail || data.message || data.error || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function remember(token, email) {
    state.token = token;
    localStorage.setItem("amicor_growth_token", token);
    $("session-meta").textContent = `Signed in as ${email}`;
  }

  async function refreshWorkspace() {
    const box = $("customer-workspace");
    const data = await api("/api/nova/growth-agent/customer/workspace");
    const price = data.monthly_price_usd || 79;
    box.className = "";
    box.textContent = data.entitled
      ? `Supervised intake: $${price}/month. No trial. Subscription is active.`
      : `Supervised intake: $${price}/month. No trial. ${data.entitlement_reason}.`;
  }

  async function continueAfterLogin(email) {
    const me = await api("/api/auth/me");
    const role = me.role || me.primary_role || "";
    if (role === "admin" || role === "super_admin_support") {
      window.location.assign("/nova/growth/owner");
      return;
    }
    remember(state.token, email);
    setBanner("Customer account is open. Supervised intake is $79 per month with no trial.", "ok");
    await refreshWorkspace();
  }

  async function login(email, password) {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    if (!data.access_token) throw new Error("No access token returned");
    state.token = data.access_token;
    await continueAfterLogin(email);
  }

  $("register-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = $("register-email").value.trim();
    const password = $("register-password").value;
    const organization = $("register-org").value.trim();
    try {
      await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          organization_name: organization,
          display_name: organization,
        }),
      });
      await login(email, password);
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });

  $("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await login($("login-email").value.trim(), $("login-password").value);
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });

  $("sign-out").addEventListener("click", () => {
    state.token = "";
    localStorage.removeItem("amicor_growth_token");
    $("session-meta").textContent = "Signed out.";
    $("customer-workspace").textContent = "Sign in to view the supervised package.";
    $("customer-workspace").className = "empty";
    setBanner("Create an account or sign in to subscribe.", "warn");
  });

  $("prepare-checkout").addEventListener("click", async () => {
    try {
      if (!state.token) {
        setBanner("Create an account or sign in before subscribing.", "warn");
        $("register-email").focus();
        return;
      }
      const checkout = await api("/api/nova/growth-agent/customer/checkout", { method: "POST", body: "{}" });
      if (checkout.url) {
        window.location.assign(checkout.url);
        return;
      }
      setBanner("Checkout is unavailable in this environment.", "warn");
    } catch (err) {
      setBanner(err.message, "warn");
    }
  });

  if (window.location.hash === "#register") {
    $("register-email").focus();
  }

  if (state.token) {
    continueAfterLogin("your account").catch(() => {
      state.token = "";
      localStorage.removeItem("amicor_growth_token");
      setBanner("Create an account or sign in to subscribe.", "warn");
    });
  }
})();
