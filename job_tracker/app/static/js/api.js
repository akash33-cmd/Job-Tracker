import {state} from "./state.js";

const hooks = {onUnauthorized: () => {}};
export function setUnauthorizedHandler(fn) { hooks.onUnauthorized = fn; }

// Flask-JWT-Extended's double-submit CSRF protection: echo the readable csrf cookie in a header.
function csrfToken() {
  const m = document.cookie.match(/(?:^|; )csrf_access_token=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : "";
}

export async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = {};
  if (options.body !== undefined && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  if (method !== "GET") { const t = csrfToken(); if (t) headers["X-CSRF-TOKEN"] = t; }
  const res = await fetch("/api" + path, {...options, method, headers, credentials: "same-origin"});
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && state.signedIn && !path.startsWith("/auth")) hooks.onUnauthorized();
  if (!res.ok) {
    const err = new Error(data.error || data.msg || "Something went wrong");
    err.code = data.code; err.status = res.status;
    throw err;
  }
  return data;
}
