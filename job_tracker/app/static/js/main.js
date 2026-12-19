import {$} from "./util.js";
import {state} from "./state.js";
import {initAuth, openAuth, renderHeader, restoreSession} from "./auth.js";
import {initJobs, loadJobs} from "./jobs.js";
import {initTracker, refreshTracker} from "./tracker.js";
import {onView, setView} from "./views.js";

onView("tracker", refreshTracker);
initAuth();
initJobs();
initTracker();

document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  if (b.dataset.view === "tracker" && !state.signedIn) { openAuth("login", "Sign in to see your tracker."); return; }
  setView(b.dataset.view);
});
$("brand").onclick = () => setView("jobs");

await restoreSession();
renderHeader();
setView("jobs");
loadJobs();
