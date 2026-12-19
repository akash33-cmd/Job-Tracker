import {$, el, externalLink, STATUSES} from "./util.js";
import {api} from "./api.js";

let page = 1, pages = 1, listSeq = 0, searchTimer = null;
const localToday = () => { const d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
async function guarded(fn) { try { await fn(); } catch (e) { $("form-error").textContent = e.message; refreshTracker(); } }
const charts = {};

async function loadList() {
  const params = new URLSearchParams({page, per_page: 8});
  if ($("q").value.trim()) params.set("search", $("q").value.trim());
  if ($("filter").value) params.set("status", $("filter").value);
  const seq = ++listSeq;
  const data = await api("/applications?" + params);
  if (seq !== listSeq) return;  // a newer search already replaced this answer
  pages = Math.max(data.pagination.total_pages, 1);
  if (page > pages) { page = pages; return loadList(); }  // e.g. the last row of the last page was deleted
  const body = $("rows"); body.replaceChildren();
  data.items.forEach(item => {
    const tr = document.createElement("tr"), first = document.createElement("td");
    first.append(el("strong", item.company), el("small", item.role));
    if (item.link) first.append(externalLink("Job link", item.link));
    if (item.resume_id) { const r = el("a", "Resume (PDF)", "resume-link"); r.href = "/api/jobs/submissions/" + item.resume_id + "/resume"; first.append(r); }
    if (item.notes) first.append(el("small", item.notes));
    const sel = document.createElement("select"); sel.className = "s-" + item.status; sel.setAttribute("aria-label", "Status for " + item.company);
    STATUSES.forEach(s => { const o = el("option", s); o.value = s; o.selected = s === item.status; sel.append(o); });
    sel.onchange = () => guarded(async () => { await api("/applications/" + item.id, {method: "PUT", body: JSON.stringify({status: sel.value})}); refreshTracker(); });
    const del = el("button", "Delete", "danger");
    del.onclick = () => guarded(async () => { if (confirm("Delete " + item.company + "? Any resume you sent through JobTracker is deleted too.")) { await api("/applications/" + item.id, {method: "DELETE"}); refreshTracker(); } });
    const st = document.createElement("td"); st.append(sel); const dt = document.createElement("td"); dt.append(del);
    tr.append(first, el("td", item.applied_date), st, dt); body.append(tr);
  });
  $("empty").classList.toggle("hidden", data.items.length > 0);
  $("page-info").textContent = "Page " + data.pagination.page + " of " + pages;
  $("prev").disabled = page <= 1; $("next").disabled = page >= pages;
}

function draw(id, config) { if (charts[id]) charts[id].destroy(); charts[id] = new Chart($(id), config); }

async function loadStats() {
  const s = await api("/applications/stats");
  $("n-total").textContent = s.total; $("n-int").textContent = s.by_status.Interview;
  $("n-off").textContent = s.by_status.Offer; $("n-rate").textContent = s.response_rate + "%";
  if (window.Chart) {
    draw("c-status", {type: "doughnut", data: {labels: STATUSES, datasets: [{data: STATUSES.map(k => s.by_status[k]), backgroundColor: ["#2557a7", "#d98c1f", "#1e7a46", "#b3261e"]}]}, options: {plugins: {legend: {position: "right"}}}});
    draw("c-week", {type: "bar", data: {labels: s.per_week.map(w => w.week_start.slice(5)), datasets: [{label: "Applications", data: s.per_week.map(w => w.count), backgroundColor: "#2557a7"}]}, options: {plugins: {legend: {display: false}}, scales: {y: {beginAtZero: true, ticks: {precision: 0}}}}});
  }
  $("follow-title").textContent = "No reply after " + s.follow_up_after_days + " days";
  const list = $("follow"); list.replaceChildren();
  if (!s.follow_up.length) list.append(el("li", "Nothing waiting. Nice work staying on top of it.", "muted"));
  s.follow_up.forEach(i => list.append(el("li", i.company + " (" + i.role + "), " + i.days_waiting + " days")));
}

export function refreshTracker() {
  return Promise.all([loadList(), loadStats()]).catch(e => { $("form-error").textContent = e.message; });
}

export function initTracker() {
  [$("f-status"), $("filter")].forEach(select => STATUSES.forEach(s => { const o = el("option", s); o.value = s; select.append(o); }));
  $("f-date").value = localToday();
  $("add").onclick = async () => {
    $("form-error").textContent = "";
    try {
      await api("/applications", {method: "POST", body: JSON.stringify({company: $("f-company").value, role: $("f-role").value, applied_date: $("f-date").value, status: $("f-status").value, link: $("f-link").value, notes: $("f-notes").value})});
      ["f-company", "f-role", "f-link", "f-notes"].forEach(id => $(id).value = ""); page = 1; refreshTracker();
    } catch (e) { $("form-error").textContent = e.message; }
  };
  $("q").oninput = () => { page = 1; clearTimeout(searchTimer); searchTimer = setTimeout(() => guarded(loadList), 300); };
  $("filter").onchange = () => { page = 1; guarded(loadList); };
  $("prev").onclick = () => { page--; guarded(loadList); }; $("next").onclick = () => { page++; guarded(loadList); };
}
