import {$, el, externalLink} from "./util.js";
import {api} from "./api.js";
import {state} from "./state.js";
import {afterLogin, openAuth} from "./auth.js";
import {setView} from "./views.js";

let page = 1, pages = 1, currentJob = null, pendingJob = null, pendingApply = null;
const ASK_KEY = "jt_apply_check";  // an "Apply on job site" click waiting for "Did you apply?"
let wentAway = false;

function posted(job) { return job.days_ago === 0 ? "Posted today" : "Posted " + job.days_ago + (job.days_ago === 1 ? " day ago" : " days ago"); }

function setSourceNote(data) {
  const note = $("source-note"); note.replaceChildren();
  if (data.source === "adzuna") {
    note.append("Live job listings from ", externalLink("Adzuna", "https://www.adzuna.com"), ". Press Apply to finish on the job site.");
  } else if (data.source === "boards") {
    note.append("Live listings from company job boards (Greenhouse). Press Apply to finish on the employer's site.");
  } else {
    note.append((data.notice ? data.notice + " " : "") + (data.items.length
      ? "Showing sample jobs with fictional companies. Add Adzuna keys or Greenhouse boards to see live jobs."
      : "No live job source is configured on this server yet."));
  }
}

export async function loadJobs() {
  const params = new URLSearchParams({page, per_page: 8});
  [["what", "what"], ["where", "where"], ["jtype", "type"]].forEach(([id, key]) => { const v = $(id).value.trim(); if (v) params.set(key, v); });
  let data;
  try { data = await api("/jobs?" + params); }
  catch (e) { $("count").textContent = "Could not load jobs: " + e.message; return; }
  pages = Math.max(data.pagination.total_pages, 1);
  setSourceNote(data);
  $("count").textContent = data.pagination.total_items + (data.pagination.total_items === 1 ? " job found" : " jobs found");
  const list = $("joblist"); list.replaceChildren();
  if (!data.items.length) list.append(el("p", "No jobs match your search. Try a different title or city.", "muted"));
  data.items.forEach(job => {
    const card = el("div", undefined, "card job"); card.tabIndex = 0;
    card.append(el("h3", job.title), el("p", job.company), el("p", job.location, "muted"));
    const chips = el("div"); if (job.salary) chips.append(el("span", job.salary, "chip pay")); chips.append(el("span", job.job_type, "chip"));
    card.append(chips, el("p", posted(job), "muted small"));
    const open = () => { document.querySelectorAll(".job").forEach(c => c.classList.remove("sel")); card.classList.add("sel"); showDetail(job); if (window.innerWidth < 900) $("detail").scrollIntoView({behavior: "smooth"}); };
    card.onclick = open; card.onkeydown = e => { if (e.key === "Enter") open(); };
    list.append(card);
  });
  $("jinfo").textContent = "Page " + data.pagination.page + " of " + pages;
  $("jprev").disabled = page <= 1; $("jnext").disabled = page >= pages;
  if (data.items.length) { list.firstChild.classList.add("sel"); showDetail(data.items[0]); } else { currentJob = null; clearDetail(); }
}

function clearDetail() {
  $("d-title").textContent = "No job selected"; $("d-company").textContent = ""; $("d-chips").replaceChildren();
  $("d-desc").textContent = ""; $("d-actions").classList.add("hidden");
}

function showDetail(job) {
  currentJob = job;
  $("d-title").textContent = job.title; $("d-company").textContent = job.company + " - " + job.location;
  const chips = $("d-chips"); chips.replaceChildren();
  if (job.salary) chips.append(el("span", job.salary, "chip pay"));
  chips.append(el("span", job.job_type, "chip"));
  job.tags.forEach(t => chips.append(el("span", t, "chip")));
  $("d-desc").textContent = job.description;
  const apply = $("d-apply"); apply.classList.toggle("hidden", !job.apply_url); if (job.apply_url) apply.href = job.apply_url;
  const direct = job.direct_apply === true;  // only our own sample listings use the in-app form
  $("d-apply-now").classList.toggle("hidden", !direct); $("d-apply-now").disabled = false; $("d-apply-now").textContent = "Apply now";
  $("d-track").className = direct ? "outline" : "primary"; $("apply-form").classList.add("hidden");
  $("d-actions").classList.remove("hidden"); $("d-track").disabled = false; $("d-track").textContent = "Track this application"; $("d-msg").textContent = posted(job);
}

async function trackJob(job, notes = "Saved from job search") {
  await api("/applications", {method: "POST", body: JSON.stringify({company: job.company, role: job.title, link: job.apply_url || "", notes})});
}

function openApply(job) {
  if (!state.signedIn) { pendingApply = job; openAuth("login", "Sign in or create an account to apply."); return; }
  $("ap-company").textContent = job.company; $("ap-error").textContent = ""; $("ap-sample").classList.remove("hidden");
  $("apply-form").classList.remove("hidden"); $("ap-name").focus();
}

/* ---------- "Did you apply?" after leaving for the employer's site ---------- */
function readAsk() { try { return JSON.parse(sessionStorage.getItem(ASK_KEY) || "null"); } catch (_) { return null; } }
function clearAsk() { try { sessionStorage.removeItem(ASK_KEY); } catch (_) { /* ignore */ } $("apply-prompt").classList.add("hidden"); $("apq-error").textContent = ""; }

function rememberExternalApply(job) {
  wentAway = false;
  try { sessionStorage.setItem(ASK_KEY, JSON.stringify({company: job.company, title: job.title, apply_url: job.apply_url})); } catch (_) { /* ignore */ }
}

function askDidYouApply() {
  const pending = readAsk();
  if (!pending) return;
  $("apply-q").textContent = "Did you apply to " + pending.title + " at " + pending.company + "?";
  $("apply-prompt").classList.remove("hidden"); $("apq-yes").focus();
}

async function answerYes() {
  const pending = readAsk();
  if (!pending) { clearAsk(); return; }
  if (!state.signedIn) { pendingJob = {job: pending, notes: "Applied on the employer's site"}; $("apply-prompt").classList.add("hidden"); openAuth("login", "Sign in or create an account to track this application."); return; }
  try { await trackJob(pending, "Applied on the employer's site"); clearAsk(); $("d-msg").textContent = "Added to My tracker."; }
  catch (e) { $("apq-error").textContent = e.message; }
}

export function initJobs() {
  afterLogin(async () => {
    if (pendingJob) {
      const {job, notes} = pendingJob; pendingJob = null;
      try { await trackJob(job, notes); clearAsk(); } catch (_) { /* the tracker page shows errors */ }
    }
    if (pendingApply) { const job = pendingApply; pendingApply = null; setView("jobs"); openApply(job); return true; }
    return false;
  });

  $("d-apply-now").onclick = () => { if (currentJob) openApply(currentJob); };
  $("d-apply").addEventListener("click", () => { if (currentJob) rememberExternalApply(currentJob); });
  $("ap-cancel").onclick = () => $("apply-form").classList.add("hidden");
  $("apply-form").onsubmit = async e => {
    e.preventDefault(); $("ap-error").textContent = "";
    const file = $("ap-resume").files[0];
    if (!file) { $("ap-error").textContent = "Attach your resume as a PDF."; return; }
    const form = new FormData();
    form.append("full_name", $("ap-name").value); form.append("phone", $("ap-phone").value);
    form.append("cover_letter", $("ap-cover").value); form.append("resume", file);
    $("ap-submit").disabled = true;
    try {
      const data = await api("/jobs/" + currentJob.id + "/apply", {method: "POST", body: form});
      $("apply-form").classList.add("hidden"); $("d-apply-now").disabled = true; $("d-apply-now").textContent = "Applied"; $("d-track").disabled = true;
      $("d-msg").textContent = data.email_status === "sent"
        ? "Application emailed to " + currentJob.company + ". It is also in My tracker."
        : data.email_status === "failed"
          ? "Saved in My tracker, but the email to the company could not be sent right now."
          : "Saved in My tracker. Email to the company is not set up on this server.";
    } catch (err) { $("ap-error").textContent = err.message; }
    $("ap-submit").disabled = false;
  };
  $("d-track").onclick = async () => {
    if (!currentJob) return;
    if (!state.signedIn) { pendingJob = {job: currentJob, notes: "Saved from job search"}; openAuth("login", "Sign in or create an account to track this application."); return; }
    try { await trackJob(currentJob); $("d-track").disabled = true; $("d-track").textContent = "Added to your tracker"; $("d-msg").textContent = "Open My tracker to see it."; }
    catch (e) { $("d-msg").textContent = e.message; }
  };

  $("find").onclick = () => { page = 1; loadJobs(); };
  $("match-find").onclick = async () => {
    const error = $("match-error"), results = $("match-results");
    error.textContent = ""; results.replaceChildren();
    const skills = $("match-skills").value.trim();
    if (!skills) { error.textContent = "Enter a few skills first."; return; }
    $("match-find").disabled = true; $("match-find").textContent = "Matching…";
    try {
      const data = await api("/jobs/match", {method: "POST", body: JSON.stringify({skills})});
      results.append(el("p", data.total_matches ? `${data.total_matches} matching jobs found` : "No matches found. Try broader or different skills.", "match-summary"));
      if (data.total_matches) {
        data.items.slice(0, 8).forEach(job => {
          const card = el("article", undefined, "match-result");
          const heading = el("div", undefined, "match-result-head");
          heading.append(el("strong", job.title), el("span", `${job.match_score}% match`, "match-score"));
          card.append(heading, el("p", `${job.company} · ${job.location}`, "muted small"));
          card.append(el("p", `Matched: ${job.matched_skills.join(", ")}`, "small good"));
          if (job.missing_skills.length) card.append(el("p", `Not found in listing: ${job.missing_skills.join(", ")}`, "small muted"));
          const view = el("button", "View job", "outline"); view.type = "button"; view.onclick = () => { showDetail(job); document.querySelectorAll(".job").forEach(c => c.classList.remove("sel")); $("detail").scrollIntoView({behavior: "smooth", block: "start"}); };
          card.append(view); results.append(card);
        });
      }
      results.append(el("p", data.notice, "muted small"));
    } catch (e) { error.textContent = e.message; }
    finally { $("match-find").disabled = false; $("match-find").textContent = "Match my skills"; }
  };
  ["what", "where"].forEach(id => $(id).addEventListener("keydown", e => { if (e.key === "Enter") { page = 1; loadJobs(); } }));
  $("jtype").onchange = () => { page = 1; loadJobs(); };
  $("jprev").onclick = () => { page--; loadJobs(); }; $("jnext").onclick = () => { page++; loadJobs(); };

  $("apq-yes").onclick = answerYes;
  $("apq-later").onclick = () => $("apply-prompt").classList.add("hidden");  // asks again next time you return
  $("apq-no").onclick = clearAsk;
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") wentAway = true;
    else if (wentAway) { wentAway = false; askDidYouApply(); }
  });
  askDidYouApply();  // e.g. the page was reloaded while the employer's tab was open
}
