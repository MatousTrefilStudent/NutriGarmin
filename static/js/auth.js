(() => {
  "use strict";

  const TOKEN_KEY = "nutrigarmin_access_token";
  const ROLE_KEY = "nutrigarmin_role";
  const publicPaths = new Set(["/login", "/login.html", "/register", "/register.html"]);

  function getToken() {
    return window.localStorage.getItem(TOKEN_KEY);
  }

  function saveToken(token, role) {
    window.localStorage.setItem(TOKEN_KEY, token);
    if (role) {
      window.localStorage.setItem(ROLE_KEY, role);
    }
  }

  function clearToken() {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(ROLE_KEY);
  }

  function redirectForRole(role) {
    const destinations = {
      user: "/",
      coach: "/activities",
      admin: "/",
    };
    window.location.replace(destinations[role] || "/");
  }

  function logoutAccount() {
    clearToken();
    window.location.replace("/login");
  }

  async function logoutGarmin() {
    if (!window.confirm("Odhlásit Garmin Connect a smazat uložený token?")) {
      return;
    }
    const response = await authFetch(
      "/api/garmin/connect",
      { method: "DELETE" },
      "garmin-login"
    );
    if (response.status === 204) {
      window.location.replace("/synchronize/login");
      return;
    }
    let detail = "Garmin účet se nepodařilo odhlásit.";
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // Keep the fallback message for a non-JSON server response.
    }
    window.alert(detail);
  }

  function renderSessionControls() {
    if (publicPaths.has(window.location.pathname)) {
      return;
    }
    const topbar = document.querySelector(".topbar");
    if (!topbar) {
      return;
    }

    let actions = topbar.querySelector(".session-actions");
    if (!actions) {
      actions = document.createElement("nav");
      actions.className = "session-actions";
      actions.setAttribute("aria-label", "Odhlášení");
      topbar.append(actions);
    }

    const garminButton = document.createElement("button");
    garminButton.type = "button";
    garminButton.className = "session-button garmin-logout";
    garminButton.textContent = "Odhlásit Garmin";
    garminButton.addEventListener("click", logoutGarmin);

    const accountButton = document.createElement("button");
    accountButton.type = "button";
    accountButton.className = "session-button account-logout";
    accountButton.textContent = "Odhlásit účet";
    accountButton.addEventListener("click", logoutAccount);

    actions.replaceChildren(garminButton, accountButton);
  }

  async function authFetch(input, options = {}, unauthorizedAction = "app-login") {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    const response = await window.fetch(input, { ...options, headers });
    if (response.status === 401) {
      if (unauthorizedAction === "garmin-login") {
        let detail = "";
        try {
          detail = await response.clone().json().then((body) => body.detail || "").catch(() => "");
        } catch {
          detail = "";
        }
        if (typeof detail === "string" &&
            (detail.includes("authentication token") || detail.includes("Bearer"))) {
          clearToken();
          window.location.assign("/login");
        } else if (window.location.pathname !== "/synchronize/login") {
          window.location.assign("/synchronize/login");
        }
      } else {
        clearToken();
        if (!publicPaths.has(window.location.pathname)) {
          window.location.assign("/login");
        }
      }
    } else if (response.status === 403) {
      const role = window.localStorage.getItem(ROLE_KEY) || "user";
      const destination = role === "coach" ? "/activities" : "/";
      if (window.location.pathname !== destination) {
        redirectForRole(role);
      }
    }
    return response;
  }

  window.NutriGarminAuth = {
    getToken,
    saveToken,
    clearToken,
    redirectForRole,
    authFetch,
    logoutAccount,
    logoutGarmin,
  };
  window.authFetch = authFetch;

  if (!publicPaths.has(window.location.pathname)) {
    if (!getToken()) {
      window.location.replace("/login");
      return;
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", renderSessionControls);
  } else {
    renderSessionControls();
  }
})();
