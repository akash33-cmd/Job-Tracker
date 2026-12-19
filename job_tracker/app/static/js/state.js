// The session token itself lives in an httpOnly cookie that JavaScript cannot read.
// Only the (non-secret) email is remembered here, as a hint to check the session on page load.
export const state = {signedIn: false, email: ""};
const HINT = "jt_email";

export function rememberEmail(email) { state.email = email; try { localStorage.setItem(HINT, email); } catch (_) { /* private mode */ } }
export function emailHint() { try { return localStorage.getItem(HINT) || ""; } catch (_) { return ""; } }
export function forgetEmail() { state.email = ""; try { localStorage.removeItem(HINT); } catch (_) { /* ignore */ } }
