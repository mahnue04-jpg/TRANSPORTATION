"use strict";

/**
 * Dedicated Central Intelligence staging owner sign-in.
 * Surfaces progress/errors locally and aborts hung login requests so the
 * submit control cannot stay disabled with empty status (the prior
 * "unresponsive Sign in" failure mode).
 */
(function () {
  var form = document.querySelector("#signin");
  var status = document.querySelector("#status");
  if (!form || !status) return;

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    var submit = form.querySelector('button[type="submit"]') || form.querySelector("button");
    var password = document.querySelector("#password");
    var email = document.querySelector("#email");
    if (!submit || !password || !email) {
      status.textContent = "Sign-in controls failed to initialize. Reload the page.";
      return;
    }
    if (submit.disabled) return;
    submit.disabled = true;
    status.textContent = "Signing in…";
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, 20000);
    try {
      var response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({ email: email.value, password: password.value })
      });
      var session = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        status.textContent = response.status === 401
          ? "Sign-in rejected. Check your staging account credentials."
          : "Staging sign-in failed (HTTP " + response.status + ").";
        return;
      }
      if (!session.access_token || !window.AmiCorSession || !window.AmiCorSession.start) {
        status.textContent = "Sign-in response incomplete. Contact support.";
        return;
      }
      window.AmiCorSession.start({
        userId: session.user_id,
        email: session.email,
        name: session.display_name,
        role: session.role,
        accessToken: session.access_token,
        refreshToken: session.refresh_token,
        organizationId: session.organization_id,
        authorizedRoles: session.authorized_roles
      });
      password.value = "";
      status.textContent = "Signed in. Opening workspace…";
      location.assign("/nova/workspace");
    } catch (error) {
      status.textContent = error && error.name === "AbortError"
        ? "Sign-in timed out. Try again."
        : "Unable to complete staging sign-in. Check connection.";
    } finally {
      clearTimeout(timer);
      submit.disabled = false;
    }
  });
})();
