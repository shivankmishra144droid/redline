const STATUSES = ["todo", "in_progress", "submitted", "changes_requested", "approved"];
const NAMES = { todo: "To do", in_progress: "In progress", submitted: "Submitted", changes_requested: "Changes requested", approved: "Approved" };
const PROJECT_ID = $("#project").dataset.id;
const IS_PROF = $("#project").dataset.role === "prof";
let current = null;

// Say what changed, for people who can't see the card move.
function announce(message) {
  $("#status").textContent = message;
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => ($("#status").textContent = ""), 4000);
}

// Wrap an event handler so a failed request is shown instead of lost.
// 409 means the page was out of date, so refresh it too.
const guarded = (fn) => async (...args) => {
  try { await fn(...args); } catch (err) {
    showError(err.message);
    if (err.status === 409) await load().catch(() => {});
  }
};

// ---- motion ------------------------------------------------------------------

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";

// Move a freshly drawn bar from its old size to the one it has now.
function tween(el, side, from) {
  if (!calm.matches && from !== el.style[side]) el.animate({ [side]: [from, el.style[side]] }, { duration: 500, easing: EASE });
}

// ---- loading -----------------------------------------------------------------

// The first load has nothing to fall back to, so its error stays until it works.
async function start() {
  const say = (title, text, failed) => {
    $("#loading-title").textContent = title;
    $("#loading-text").textContent = text;
    $("#retry").hidden = !failed;
    $("#loading").hidden = false;
  };
  const slow = setTimeout(say, 400, "Loading the project…", "", false);
  try { await load(); } catch (err) { say("The project didn’t load", err.message, true); }
  clearTimeout(slow);
}
$("#retry").addEventListener("click", start);

let latestLoad = 0;
let cardSlide = null;
async function load() {
  const mine = ++latestLoad;
  const project = await api(`/api/projects/${PROJECT_ID}`);
  if (mine !== latestLoad) return; // a newer load won
  const first = !current;
  current = project;

  const render = () => {
    $("#loading").hidden = true;
    $("#project").hidden = false;
    $("#verdict").innerHTML = verdict(project);
    renderBurndown(project, first);
    renderForecast(project.forecast);
    renderWeek(project);
    renderBoard(project);
    renderLog(project);
    if (first) {
      const attention = IS_PROF ? ["submitted", "in_progress"] : ["changes_requested", "in_progress"];
      showColumn(attention.find((s) => project.deliverables.some((d) => d.status === s)) || "todo");
    }
  };
  if (first || !document.startViewTransition || document.hidden || $("dialog[open]")) return render();
  cardSlide = document.startViewTransition(render);
  cardSlide.ready.catch(() => {}); // skipped animations are fine
  cardSlide.finished.catch(() => {});
  await cardSlide.updateCallbackDone;
}

// ---- panel -------------------------------------------------------------------

function verdict({ start_date, end_date, deliverables, burndown }) {
  if (!deliverables.length) return "No deliverables yet. Add the first one under To do.";
  const today = todayUtc();
  const total = deliverables.reduce((sum, d) => sum + d.weight, 0);
  const left = deliverables.reduce((sum, d) => sum + (d.status === "approved" ? 0 : d.weight), 0);
  const done = `${Math.round(((total - left) / total) * 100)}% approved`;
  if (today < start_date) return `Starts ${fmtDate(start_date)}.`;
  if (!left) return "Everything is approved.";
  if (today > end_date) return `${done}. <span class="late">Ended ${fmtDate(end_date)}.</span>`;
  const weeks = burndown.filter((w) => w.remaining === null).length;
  const gap = Math.round(left - burndown.find((w) => w.current).ideal);
  const pace = gap > 0 ? `<span class="late">behind pace</span>` : gap < 0 ? "ahead of pace" : "right on pace";
  return `${done}, ${pace}. <span class="nowrap">${weeks ? `${plural(weeks, "week")} left.` : "Last week."}</span>`;
}

// One column per week. The part of a bar above the ideal line is how far behind
// the project is, so it gets its own colour.
function renderBurndown({ burndown: weeks, deliverables }, first) {
  const n = weeks.length;
  const max = Math.max(1, ...weeks.map((w) => Math.max(w.ideal, w.remaining ?? 0)));
  const now = weeks.findIndex((w) => w.current);
  const lastKnown = weeks.filter((w) => w.remaining !== null).length - 1;
  const label = (i) => {
    if (i === now) return "Now";
    const crowded = now >= 0 && Math.abs(i - now) < 2;
    return (i === 0 || i === n - 1) && !crowded ? `Week ${i + 1}` : "";
  };

  const chart = $("#burndown");
  const before = [...chart.querySelectorAll(".col-plot")].map((plot) => plot.querySelector(".bar")?.style.height ?? "0%");
  chart.classList.toggle("enter", first);
  chart.innerHTML = weeks.map(({ remaining: left, ideal }, i) => {
    const late = left === null ? 0 : Math.max(0, left - ideal);
    const bar = left ? `<div class="bar" style="height:${(left / max) * 100}%">${late ? `<i style="height:${(late / left) * 100}%"></i>` : ""}</div>` : "";
    return `<div class="col ${i === now ? "today" : ""}" data-week="${i}" style="--i:${i}">
      <div class="col-plot">${bar}${bar && (i === 0 || i === lastKnown) ? `<span class="col-value" style="bottom:${(Math.max(left, ideal) / max) * 100}%">${left}</span>` : ""}</div>
      <span class="col-label">${label(i)}</span>
    </div>`;
  }).join("") + (deliverables.length ? `<svg class="ideal" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <polyline points="${weeks.map((w, i) => `${((i + 0.5) / n) * 100},${100 - (w.ideal / max) * 100}`).join(" ")}"/></svg>` : "");
  if (!first) chart.querySelectorAll(".bar").forEach((bar) => tween(bar, "height", before[bar.closest(".col").dataset.week] ?? "0%"));

  const readout = $("#readout");
  const rest = () => (readout.innerHTML = deliverables.length ? "<i></i>Ideal pace" : "");
  rest();
  chart.onpointerover = (e) => {
    const i = Number(e.target.closest("[data-week]")?.dataset.week ?? NaN);
    if (Number.isNaN(i)) return;
    const w = weeks[i];
    const added = i > 0 && w.remaining !== null ? w.scope - weeks[i - 1].scope : 0;
    readout.textContent = `Week ${i + 1}, ${fmtDate(w.first_day)}: ${w.remaining === null ? "" : `${w.remaining} left, `}ideal ${Math.round(w.ideal)}${added > 0 ? `, ${added} added` : ""}`;
  };
  chart.onpointerleave = rest;

  $("#burndown-rows").innerHTML = weeks.map((w, i) =>
    `<tr><td>Week ${i + 1}, from ${fmtDate(w.first_day)}</td><td>${w.remaining ?? "–"}</td><td>${w.ideal}</td><td>${w.scope}</td></tr>`).join("");
}

$("#chart-toggle").addEventListener("click", (e) => {
  const open = $(".project-panel").classList.toggle("show-chart");
  $("#burndown").classList.add("enter");
  e.currentTarget.setAttribute("aria-expanded", open);
  e.currentTarget.textContent = open ? "Hide burndown" : "Show burndown";
});

// ---- forecast ----------------------------------------------------------------

const NO_FORECAST = {
  not_enough_history: "Not enough history yet. A forecast needs 4 full weeks and 3 approved deliverables.",
  no_deliverables: "Add deliverables to get a forecast.",
  complete: "Finished. Nothing left to forecast.",
  overdue: "The end date has passed, so there’s nothing to forecast.",
};

function renderForecast(f) {
  const el = $("#forecast");
  if (f.status !== "ready") return void (el.innerHTML = `<p class="empty">${NO_FORECAST[f.status]}</p>`);
  const max = Math.max(...f.weeks.map((w) => w.share));
  const pct = (share) => (share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`);
  el.innerHTML = `
    <p class="chance"><strong>${f.chance}</strong> chance of finishing by ${fmtDate(current.end_date)}</p>
    <p class="hint">Even odds by ${fmtDate(f.p50)}, and probably by ${fmtDate(f.p85)}.</p>
    <div class="columns chances" role="img" aria-label="Chance of finishing in each coming week. A table with the same numbers follows.">
      ${f.weeks.map((w, i) => `<div class="col" title="By ${fmtDate(w.ends)}: ${pct(w.share)}">
        <div class="col-plot"><div class="bar ${w.late ? "late" : ""}" style="height:${(w.share / max) * 100}%"></div></div>
        <span class="col-label">${i === 0 || i === f.weeks.length - 1 ? fmtDate(w.ends) : ""}</span>
      </div>`).join("")}
    </div>
    ${f.weeks.some((w) => w.late) ? `<p class="key"><i></i>After the end date</p>` : ""}
    <table class="sr"><thead><tr><th>Finishes by</th><th>Chance</th></tr></thead>
      <tbody>${f.weeks.map((w) => `<tr><td>${fmtDate(w.ends)}</td><td>${pct(w.share)}</td></tr>`).join("")}</tbody></table>
    <p class="hint">From 10,000 simulations of this project’s past weeks. It assumes the coming weeks will be similar.</p>`;
}

// ---- weekly updates ------------------------------------------------------------

const commentsHtml = (comments) => comments.length ? `<ul class="comments">${comments.map((c) =>
  `<li><strong>${escapeHtml(c.author)}</strong> <time>${fmtDate(c.created_at)}</time><p>${escapeHtml(c.body)}</p></li>`).join("")}</ul>` : "";

function updateHtml(u) {
  const part = (title, body, cls = "") => (body ? `<h4 class="${cls}">${title}</h4><p>${escapeHtml(body)}</p>` : "");
  return `<div class="update" data-update="${u.id}">
    <p>${escapeHtml(u.done)}</p>
    ${part("Next", u.next)}${part("Blocked by", u.blockers, "late")}
    ${commentsHtml(u.comments)}
    <div class="update-actions">
      ${IS_PROF && !u.read_at ? `<button type="button" class="btn btn-primary" data-read="${u.submitted_at}">Mark as read</button>` : ""}
      <button type="button" class="btn" data-comment>${IS_PROF ? "Comment" : "Reply"}</button>
      ${!IS_PROF && u.week_start === current.this_week && current.can_report ? `<button type="button" class="btn" data-edit>Edit</button>` : ""}
      <span class="hint">${u.read_at ? (IS_PROF ? "Read" : "Read by your prof") : IS_PROF ? "" : "Not read yet"}</span>
    </div>
  </div>`;
}

const thisWeeksUpdate = () => current.weeks.find((w) => w.week_start === current.this_week)?.update;
let editing = false;

function renderWeek(project) {
  const update = thisWeeksUpdate();
  const form = $("#update-form");
  const writing = Boolean(form) && project.can_report && (!update || editing);
  if (form) {
    form.hidden = !writing;
    $("#cancel-update").hidden = !update;
  }
  $("#this-week").hidden = writing;
  $("#this-week").innerHTML = update ? updateHtml(update)
    : `<p class="empty">${project.can_report ? "No update yet this week." : "This project isn’t running right now, so no update is due."}</p>`;
}

function renderLog(project) {
  const past = project.weeks.filter((w) => w.week_start !== project.this_week);
  $(".log").hidden = !past.length;
  $("#log").innerHTML = past.map(({ week_start, update }) => `<li>
    <h3>${fmtWeek(week_start)}</h3>
    ${update ? updateHtml(update) : `<p class="missed">No update sent</p>`}
  </li>`).join("");
}

function updateError(message) {
  $("#update-error").textContent = message;
  $("#update-error").hidden = !message;
}

$("#update-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    // The week comes from when the page loaded, so an update written on Sunday night
    // can't be filed under Monday's week by mistake.
    await api(`/api/projects/${PROJECT_ID}/updates/${current.this_week}`, { method: "PUT", body: Object.fromEntries(new FormData(e.target)) });
  } catch (err) { return updateError(err.message); }
  editing = false;
  updateError("");
  await guarded(load)();
  announce("Update sent.");
});

$("#cancel-update")?.addEventListener("click", () => { editing = false; updateError(""); renderWeek(current); });

$("#project").addEventListener("click", guarded(async (e) => {
  const box = e.target.closest("[data-update]");
  if (!box) return;
  const id = box.dataset.update;
  const reader = e.target.closest("[data-read]");
  if (reader) {
    await api(`/api/updates/${id}/read`, { method: "POST", body: { submitted_at: reader.dataset.read } });
    await load();
    announce("Marked as read.");
  } else if (e.target.closest("[data-edit]")) {
    const form = $("#update-form"), update = thisWeeksUpdate();
    for (const field of ["done", "next", "blockers"]) form.elements[field].value = update[field] ?? "";
    editing = true;
    renderWeek(current);
    form.elements.done.focus();
  } else if (e.target.closest("[data-comment]") && !box.querySelector("form")) {
    box.insertAdjacentHTML("beforeend", `<form class="comment-form"><textarea name="body" rows="2" required maxlength="5000" aria-label="Your comment"></textarea><button class="btn" type="submit">Send</button></form>`);
    box.querySelector("textarea").focus();
  }
}));

$("#project").addEventListener("submit", guarded(async (e) => {
  const box = e.target.closest("[data-update]");
  if (!box) return;
  e.preventDefault();
  await api(`/api/updates/${box.dataset.update}/comments`, { method: "POST", body: { body: e.target.elements.body.value } });
  await load();
  announce("Comment sent.");
}));

// ---- board -------------------------------------------------------------------

// Small screens show one column at a time.
function showColumn(status) {
  $("#board").dataset.show = status;
  document.querySelectorAll(".column").forEach((c) => c.classList.toggle("shown", c.dataset.status === status));
  $("#column-tabs").style.setProperty("--tab", STATUSES.indexOf(status));
  document.querySelectorAll("#column-tabs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.show === status));
}
$("#column-tabs").addEventListener("click", (e) => {
  const tab = e.target.closest("[data-show]");
  if (tab) showColumn(tab.dataset.show);
});

const EMPTY = {
  todo: "Nothing waiting.",
  in_progress: "Nothing in progress.",
  submitted: IS_PROF ? "Nothing to review." : "Nothing waiting for review.",
  changes_requested: "No changes requested.",
  approved: "Nothing approved yet.",
};

// What a move is called depends on where the card is now.
function moveName(from, to) {
  if (to === "submitted") return from === "changes_requested" ? "Resubmit" : "Submit";
  if (to === "approved") return "Approve";
  if (to === "changes_requested") return from === "approved" ? "Undo approval" : "Request changes";
  return { todo: "Start", submitted: "Take back", changes_requested: "Work on it" }[from];
}
const moveButton = (d, to, cls) => `<button type="button" class="${cls}" data-move="${to}" aria-label="${moveName(d.status, to)}: ${escapeHtml(d.title)}">${moveName(d.status, to)}</button>`;

function renderBoard(project) {
  for (const status of STATUSES) {
    const col = $(`.column[data-status="${status}"]`);
    const cards = project.deliverables.filter((d) => d.status === status);
    col.querySelector(".count").textContent = cards.length;
    $(`#column-tabs [data-show="${status}"] b`).textContent = cards.length;
    col.querySelector(".cards").innerHTML = cards.map(cardHtml).join("") || `<p class="empty">${EMPTY[status]}</p>`;
  }
}

function cardHtml(d) {
  // Only the main move is on the card. The rest are in the dialog that opens from its title.
  const main = d.status === "approved" ? [] : IS_PROF ? d.moves : d.status === "submitted" ? [] : d.moves.slice(0, 1);
  return `<article class="card ${d.slow ? "stuck" : ""}" draggable="${d.moves.length > 0}" data-id="${d.id}" style="view-transition-name:card-${d.id}">
    <h3 class="card-title"><button type="button" data-open>${escapeHtml(d.title)}</button></h3>
    <div class="card-meta">
      <span>Weight ${d.weight}</span>
      ${d.comments.length ? `<span>${plural(d.comments.length, "comment")}</span>` : ""}
      ${d.slow ? `<span class="age">${plural(d.days, "day")}, longer than usual</span>` : ""}
    </div>
    ${main.length ? `<div class="card-actions">${main.map((to, i) => moveButton(d, to, i ? "" : "next")).join("")}</div>` : ""}
  </article>`;
}

const byId = (id) => current.deliverables.find((d) => String(d.id) === String(id));

async function moveTo(id, status) {
  const d = byId(id);
  if (!d.moves.includes(status)) return;
  if (status === "submitted") return askForLink(d);
  await sendMove(d, { status });
}

async function sendMove(d, body) {
  await api(`/api/deliverables/${d.id}/move`, { method: "POST", body });
  $("#detail-dialog").close();
  $("#submit-dialog").close();
  await load();
  if (body.status === "approved" && !calm.matches) {
    $('[data-status="approved"] .column-head svg').animate({ scale: [1, 1.5, 1] }, { duration: 420, delay: 180, easing: EASE });
  }
  announce(`${d.title} moved to ${NAMES[body.status]}.`);
}

// Focus the first match that's on screen; with one column showing, fall back to its tab.
function focusVisible(...selectors) {
  const seen = selectors.flatMap((s) => [...document.querySelectorAll(s)]).find((el) => el.offsetParent);
  (seen || $('#column-tabs [aria-pressed="true"]')).focus();
}

$("#board").addEventListener("click", guarded(async (e) => {
  const id = e.target.closest(".card")?.dataset.id;
  const mover = e.target.closest("[data-move]");
  if (mover) {
    await moveTo(id, mover.dataset.move);
    // The card was re-rendered in another column. Keep keyboard users on it.
    if (e.detail === 0 && !$("dialog[open]")) focusVisible(`.card[data-id="${id}"] [data-open]`);
  } else if (e.target.closest("[data-open]")) openDetail(id);
}));

let dragging = null;
$("#board").addEventListener("dragstart", (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  dragging = byId(card.dataset.id);
  e.dataTransfer.setData("text/plain", card.dataset.id);
  e.dataTransfer.effectAllowed = "move";
  card.classList.add("dragging");
});
$("#board").addEventListener("dragend", (e) => { dragging = null; e.target.closest(".card")?.classList.remove("dragging"); });
document.querySelectorAll(".column").forEach((col) => {
  // Only columns this person may move the card to accept it.
  const accepts = () => dragging?.moves.includes(col.dataset.status);
  col.addEventListener("dragover", (e) => { if (accepts()) { e.preventDefault(); col.classList.add("drop"); } });
  col.addEventListener("dragleave", (e) => { if (!col.contains(e.relatedTarget)) col.classList.remove("drop"); });
  col.addEventListener("drop", guarded(async (e) => {
    col.classList.remove("drop");
    if (!accepts()) return;
    e.preventDefault();
    await moveTo(dragging.id, col.dataset.status);
  }));
});

$("#deliverable-form").addEventListener("focusin", (e) => e.currentTarget.classList.add("open"));
$("#deliverable-form").addEventListener("submit", guarded(async (e) => {
  e.preventDefault();
  const { title, weight } = e.target.elements;
  await api(`/api/projects/${PROJECT_ID}/deliverables`, { method: "POST", body: { title: title.value, weight: Number(weight.value) } });
  announce(`${title.value} added to To do.`);
  title.value = "";
  title.focus();
  await load();
}));

// ---- dialogs -----------------------------------------------------------------

let opened = null; // the deliverable the open dialog is about

function openDialog(dialog) {
  cardSlide?.skipTransition(); // sliding cards would be painted over the dialog
  dialog.showModal();
}

function fillDetail() {
  const d = byId(opened);
  $("#detail-title").textContent = d.title;
  $("#detail").innerHTML = `
    <p class="hint">${NAMES[d.status]} for ${plural(d.days, "day")}. Weight ${d.weight}.</p>
    ${d.report_url ? `<p><a href="${escapeHtml(d.report_url)}" target="_blank" rel="noopener noreferrer">Open the latest report</a></p>` : ""}
    ${d.moves.length ? `<div class="detail-moves">${d.moves.map((to) => moveButton(d, to, "btn")).join("")}</div>` : ""}
    ${commentsHtml(d.comments)}`;
  $("#delete-deliverable").hidden = !IS_PROF && d.status !== "todo";
}

function openDetail(id) {
  opened = id;
  $("#detail-comment").reset();
  fillDetail();
  openDialog($("#detail-dialog"));
}

$("#detail").addEventListener("click", async (e) => {
  const mover = e.target.closest("[data-move]");
  if (!mover) return;
  $("#detail-dialog").close(); // also makes room for an error message
  await guarded(moveTo)(opened, mover.dataset.move);
});

$("#detail-comment").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api(`/api/deliverables/${opened}/comments`, { method: "POST", body: { body: e.target.elements.body.value } });
    await load();
  } catch (err) { $("#detail-dialog").close(); return showError(err.message); }
  e.target.reset();
  fillDetail();
});

function submitError(message) {
  $("#submit-error").textContent = message;
  $("#submit-error").hidden = !message;
}

function askForLink(d) {
  opened = d.id;
  submitError("");
  $("#submit-form").elements.report_url.value = d.report_url ?? "";
  openDialog($("#submit-dialog"));
}

$("#submit-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await sendMove(byId(opened), { status: "submitted", report_url: e.target.elements.report_url.value });
  } catch (err) { submitError(err.message); }
});

$("#delete-deliverable").addEventListener("click", () => {
  $("#detail-dialog").close();
  $("#delete-name").textContent = `“${byId(opened).title}”`;
  openDialog($("#delete-dialog"));
});

$("#confirm-delete").addEventListener("click", guarded(async () => {
  const { title } = byId(opened);
  $("#delete-dialog").close();
  await api(`/api/deliverables/${opened}`, { method: "DELETE" });
  await load();
  announce(`${title} deleted.`);
}));

start();
