import {$, EMAIL_RE} from "./util.js";
import {api, setUnauthorizedHandler} from "./api.js";
import {state, rememberEmail, forgetEmail, emailHint} from "./state.js";
import {setView} from "./views.js";

const RULES = [
  ["At least 8 characters", p => p.length >= 8],
  ["One uppercase letter (A-Z)", p => /[A-Z]/.test(p)],
  ["One lowercase letter (a-z)", p => /[a-z]/.test(p)],
  ["One number (0-9)", p => /\d/.test(p)],
  ["One special character, like ! @ # $ %", p => /[^A-Za-z0-9]/.test(p)]
];
let mode = "login", verifyEmail = "";
// Other modules register callbacks that run after sign-in; one returning true takes over navigation.
const loginHooks = [];
export function afterLogin(fn) { loginHooks.push(fn); }

export function renderHeader() {
  $("signin").classList.toggle("hidden", state.signedIn);
  $("who").classList.toggle("hidden", !state.signedIn);
  $("email").textContent = state.email;
}

export async function restoreSession() {
  state.email = emailHint();
  if (!state.email) { renderHeader(); return; }
  try { const me = await api("/auth/me"); state.signedIn = true; rememberEmail(me.email); }
  catch (_) { state.signedIn = false; forgetEmail(); }
  renderHeader();
}

async function deleteAccount() {
  const password = prompt("This permanently deletes your account, applications and stored resumes.\nType your password to confirm:");
  if (!password) return;
  try { await api("/auth/account", {method: "DELETE", body: JSON.stringify({password})}); await signOut(false); alert("Your account was deleted."); }
  catch (e) { alert(e.message); }
}

export async function signOut(callServer = true) {
  if (callServer) { try { await api("/auth/logout", {method: "POST"}); } catch (_) { /* cookie expires anyway */ } }
  state.signedIn = false; forgetEmail(); renderHeader(); setView("jobs");
}

function setMode(m, note) {
  hideVerify(); mode = m;
  const reg = m === "register";
  $("tab-login").classList.toggle("active", !reg); $("tab-register").classList.toggle("active", reg);
  $("reg-only").classList.toggle("hidden", !reg);
  $("auth-submit").textContent = reg ? "Create account" : "Sign in";
  $("a-pass").autocomplete = reg ? "new-password" : "current-password";
  $("auth-error").textContent = "";
  $("auth-note").textContent = note || ""; $("auth-note").classList.toggle("hidden", !note);
  updateAuth();
}

function updateAuth() {
  const reg = mode === "register", p = $("a-pass").value, p2 = $("a-pass2").value;
  RULES.forEach(([, test], i) => $("rules").children[i].classList.toggle("ok", test(p)));
  $("match").textContent = reg && p2 ? (p === p2 ? "Passwords match" : "Passwords do not match") : "";
  $("match").classList.toggle("good", p === p2); $("match").classList.toggle("bad", p !== p2);
  const emailOk = EMAIL_RE.test($("a-email").value.trim());
  $("auth-submit").disabled = !(emailOk && p.length > 0 && (!reg || (RULES.every(([, t]) => t(p)) && p === p2)));
}

export function openAuth(m, note) { setMode(m, note); setView("auth"); $("a-email").focus(); }

async function finishLogin(data) {
  state.signedIn = true; rememberEmail(data.email);
  renderHeader();
  $("a-pass").value = ""; $("a-pass2").value = "";
  for (const hook of loginHooks) { if (await hook()) return; }
  setView("tracker");
}

function showVerify(email, delivery) {
  verifyEmail = email; $("auth-error").textContent = ""; $("auth-note").classList.add("hidden");
  $("auth-form").classList.add("hidden"); $("verify-panel").classList.remove("hidden");
  $("v-email").textContent = email; $("v-code").value = ""; $("v-code").focus();
  $("v-dev").textContent = "Email sending is not set up on this server (development mode), so the code was printed in the server's console.";
  $("v-dev").classList.toggle("hidden", delivery !== "console");
}
function hideVerify() { $("verify-panel").classList.add("hidden"); $("auth-form").classList.remove("hidden"); }

async function submitCode() {
  $("auth-error").textContent = "";
  try {
    const data = await api("/auth/verify", {method: "POST", body: JSON.stringify({email: verifyEmail, code: $("v-code").value.trim(), password: $("a-pass").value})});
    hideVerify(); await finishLogin(data);
  } catch (e) { $("auth-error").textContent = e.message; }
}

async function resendCode() {
  try {
    const data = await api("/auth/resend", {method: "POST", body: JSON.stringify({email: verifyEmail})});
    showVerify(verifyEmail, data.delivery); $("auth-error").textContent = "A new code was sent.";
  } catch (e) { $("auth-error").textContent = e.message; }
}

async function submitAuth() {
  $("auth-error").textContent = "";
  const email = $("a-email").value.trim(), password = $("a-pass").value;
  if (!EMAIL_RE.test(email)) { $("auth-error").textContent = "Enter a valid email address, like name@example.com"; return; }
  const body = JSON.stringify({email, password});
  try {
    if (mode === "register") {
      try { const made = await api("/auth/register", {method: "POST", body}); showVerify(email, made.delivery); }
      catch (e) { if (e.code === "cooldown") showVerify(email, "email"); else throw e; }
      return;
    }
    await finishLogin(await api("/auth/login", {method: "POST", body}));
  } catch (e) {
    if (e.code === "no_account") { setMode("register", "No account found for this email. Create one below."); $("a-pass").value = ""; updateAuth(); }
    else if (e.code === "unverified") {
      try { const again = await api("/auth/resend", {method: "POST", body: JSON.stringify({email})}); showVerify(email, again.delivery); }
      catch (e2) { if (e2.code === "cooldown") showVerify(email, "email"); else $("auth-error").textContent = e2.message; }
    }
    else if (e.code === "exists") { setMode("login", "You already have an account. Sign in with your password."); }
    else { $("auth-error").textContent = e.message; }
  }
}

export function initAuth() {
  setUnauthorizedHandler(() => signOut(false));
  RULES.forEach(([text]) => { const li = document.createElement("li"); li.textContent = text; $("rules").append(li); });
  $("signin").onclick = () => openAuth("login");
  $("logout").onclick = () => signOut(true);
  $("delete-account").onclick = deleteAccount;
  $("tab-login").onclick = () => setMode("login"); $("tab-register").onclick = () => setMode("register");
  ["a-email", "a-pass", "a-pass2"].forEach(id => {
    $(id).addEventListener("input", updateAuth);
    $(id).addEventListener("keydown", e => { if (e.key === "Enter" && !$("auth-submit").disabled) submitAuth(); });
  });
  $("show").onchange = () => { const t = $("show").checked ? "text" : "password"; $("a-pass").type = t; $("a-pass2").type = t; };
  $("auth-submit").onclick = submitAuth;
  $("v-submit").onclick = submitCode; $("v-resend").onclick = resendCode; $("v-back").onclick = () => setMode("register");
  $("v-code").addEventListener("keydown", e => { if (e.key === "Enter") submitCode(); });
  setMode("login");
}
