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

  async function authFetch(input, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    const response = await window.fetch(input, { ...options, headers });
    if (response.status === 401) {
      clearToken();
      if (!publicPaths.has(window.location.pathname)) {
        window.location.assign("/login");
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
  };
  window.authFetch = authFetch;

  if (!publicPaths.has(window.location.pathname) && !getToken()) {
    window.location.replace("/login");
  }
})();
