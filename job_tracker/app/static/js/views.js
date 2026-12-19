import {$} from "./util.js";

const hooks = {};
export function onView(name, fn) { hooks[name] = fn; }

export function setView(name) {
  ["jobs", "tracker", "auth"].forEach(n => $("view-" + n).classList.toggle("hidden", n !== name));
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.view === name));
  if (hooks[name]) hooks[name]();
}
