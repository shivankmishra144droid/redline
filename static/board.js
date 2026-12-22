const STATUSES = ["todo", "doing", "done"];
const STUCK_DAYS = 3;
let sprints = [];
let current = null;

// ---- server ------------------------------------------------------------------

async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new Error("Can’t reach the server. Check that it’s running, then try again.");
  }
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || res.statusText);
  return res.status === 204 ? null : res.json();
}

function showError(message) {
  const el = $("#error");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(showError.timer);
  showError.timer = setTimeout(() => (el.hidden = true), 5000);
}

// Say what changed, for people who can't see the card move.
function announce(message) {
  $("#status").textContent = message;
  clearTimeout(announce.timer);
  announce.timer = setTimeout(() => ($("#status").textContent = ""), 4000);
}

// Wrap an event handler so a failed request is shown instead of lost.
const guarded = (fn) => async (...args) => {
  try { await fn(...args); } catch (err) { showError(err.message); }
};

// ---- motion ------------------------------------------------------------------

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";

// Move a freshly drawn bar from its old size to the one it has now.
function tween(el, side, from) {
  if (!calm.matches && from !== el.style[side]) el.animate({ [side]: [from, el.style[side]] }, { duration: 500, easing: EASE });
}

// ---- dates -------------------------------------------------------------------

// Timestamps are stored as UTC 'YYYY-MM-DD HH:MM:SS'.
const parseUtc = (ts) => new Date(ts.replace(" ", "T") + "Z");
const daysInStatus = (task) => task.status_since ? Math.floor((Date.now() - parseUtc(task.status_since)) / DAY_MS) : 0;
const addDays = (d, n) => new Date(Date.parse(d) + n * DAY_MS).toISOString().slice(0, 10);

function phase(sprint) {
  const start = Date.parse(sprint.start_date);
  const total = Math.round((Date.parse(sprint.end_date) - start) / DAY_MS) + 1;
  const day = Math.round((Date.parse(todayUtc()) - start) / DAY_MS) + 1;
  return { day, total, state: day < 1 ? "planned" : day > total ? "finished" : "active" };
}

// ---- loading -----------------------------------------------------------------

async function loadSprints(selectId) {
  sprints = await api("/api/sprints");
  if (!sprints.length) {
    $("#loading").hidden = true;
    $("#first-run").hidden = false;
    $("#sprint").hidden = true;
    $(".timeline").hidden = true;
    return;
  }
  let remembered = null;
  try { remembered = localStorage.getItem("sprint"); } catch {}
  const wanted = String(selectId ?? remembered);
  await openSprint((sprints.find((s) => String(s.id) === wanted) || sprints.at(-1)).id);
}

// The first load has nothing to fall back to, so its error stays until it works.
async function start() {
  const say = (title, text, failed) => {
    $("#loading-title").textContent = title;
    $("#loading-text").textContent = text;
    $("#retry").hidden = !failed;
    $("#loading").hidden = false;
  };
  // Most loads finish before this shows, so it doesn't flash.
  const slow = setTimeout(say, 400, "Loading sprints…", "", false);
  try { await loadSprints(); } catch (err) { say("Your sprints didn’t load", err.message, true); }
  clearTimeout(slow);
}
$("#retry").addEventListener("click", start);

let latestLoad = 0;
let cardSlide = null;
async function openSprint(id) {
  const load = ++latestLoad;
  const [sprint, burndown] = await Promise.all([api(`/api/sprints/${id}`), api(`/api/sprints/${id}/burndown`)]);
  if (load !== latestLoad) return; // a newer click won

  const first = !current;
  const switched = current?.id !== sprint.id;
  current = sprint;
  Object.assign(sprints.find((s) => s.id === sprint.id), { committed: sprint.committed, done: sprint.done });
  try { localStorage.setItem("sprint", String(id)); } catch {}

  const render = () => {
    $("#loading").hidden = true;
    $("#first-run").hidden = true;
    $("#sprint").hidden = false;
    $(".timeline").hidden = false;
    renderTimeline(switched);
    renderPanel(sprint, burndown);
    renderBurndown(sprint, burndown, first);
    renderBoard(sprint);
    if (switched) showColumn(sprint.tasks.some((t) => t.status === "doing") ? "doing" : "todo");
  };
  if (switched || !document.startViewTransition || document.hidden) return render();
  cardSlide = document.startViewTransition(render);
  cardSlide.ready.catch(() => {}); // skipped animations are fine
  cardSlide.finished.catch(() => {});
  await cardSlide.updateCallbackDone;
}

// ---- sprint timeline -----------------------------------------------------------

function renderTimeline(scroll) {
  const before = [...document.querySelectorAll(".leg-track i")].map((bar) => bar.style.width);
  const list = $("#sprints");
  list.innerHTML = sprints.map((s) => {
    const [label, title] = splitName(s.name);
    const pct = s.committed ? Math.round((s.done / s.committed) * 100) : 0;
    return `<li><button class="leg" type="button" data-sprint="${s.id}" aria-current="${s.id === current.id}" title="${escapeHtml(s.name)}">
      <span class="leg-label">${escapeHtml(label)}</span><span class="leg-state">${phase(s).state === "active" ? "Now" : ""}</span>
      <span class="leg-title">${escapeHtml(title) || `${fmtDate(s.start_date)} to ${fmtDate(s.end_date)}`}</span>
      <span class="leg-track" role="img" aria-label="${pct}% done"><i style="width:${pct}%"></i></span>
    </button></li>`;
  }).join("");
  list.querySelectorAll(".leg-track i").forEach((bar, i) => tween(bar, "width", before[i] ?? "0%"));
  placeMarker();
  if (scroll) {
    // Not scrollIntoView: that would also scroll the page.
    const leg = $('.leg[aria-current="true"]').parentElement;
    list.scrollTo({ left: leg.offsetLeft - (list.clientWidth - leg.offsetWidth) / 2, behavior: before.length && !calm.matches ? "smooth" : "auto" });
  }
}

// The highlight behind the open sprint is one element, so it slides between them.
function placeMarker() {
  const leg = $('.leg[aria-current="true"]')?.parentElement;
  if (!leg) return;
  $("#sprints").style.setProperty("--marker-x", `${leg.offsetLeft}px`);
  $("#sprints").style.setProperty("--marker-w", `${leg.offsetWidth}px`);
}
new ResizeObserver(placeMarker).observe($("#sprints"));

$("#sprints").addEventListener("click", guarded(async (e) => {
  const leg = e.target.closest("[data-sprint]");
  if (!leg) return;
  await openSprint(leg.dataset.sprint);
  $('.leg[aria-current="true"]').focus({ preventScroll: true });
}));

// ---- panel -------------------------------------------------------------------

function verdict(sprint, burndown) {
  const { day, total, state } = phase(sprint);
  if (!sprint.tasks.length) return "No tasks yet. Add the first one under To do.";
  const points = plural(sprint.committed, "point");
  if (state === "planned") return `Starts ${fmtDate(sprint.start_date)} with ${points} planned.`;

  const known = burndown.remaining.filter((r) => r !== null);
  const left = known.at(-1);
  if (state === "finished") {
    const ended = `Ended ${fmtDate(sprint.end_date)} with`;
    return left ? `${ended} <span class="late">${left} of ${points} not done</span>.` : `${ended} all ${points} done.`;
  }
  const toGo = total === day ? "Last day." : `${plural(total - day + 1, "day")} left.`;
  if (!left) return `All ${points} done. ${toGo}`;
  const gap = Math.round(left - burndown.ideal[known.length - 1]);
  const pace = gap > 0 ? `<span class="late">${gap} behind pace</span>` : gap < 0 ? `${-gap} ahead of pace` : "right on pace";
  return `${left} of ${points} to go, ${pace}. <span class="nowrap">${toGo}</span>`;
}

function renderPanel(sprint, burndown) {
  const [label, title] = splitName(sprint.name);
  $("#sprint-title").textContent = title || label;
  $("#verdict").innerHTML = verdict(sprint, burndown);
  $("#sprint-goal").textContent = sprint.goal || "";
}

// ---- burndown ----------------------------------------------------------------

// One column per day. The part of a bar above the ideal line is the points the
// team is behind by, so it gets its own colour. Only the ends and today are
// labelled; pointing at a day shows the rest.
function renderBurndown(sprint, { labels, remaining, ideal, scope }, first) {
  const n = labels.length;
  const max = Math.max(1, ...ideal, ...remaining.filter((r) => r !== null));
  const today = labels.indexOf(todayUtc());
  const lastKnown = remaining.filter((r) => r !== null).length - 1;
  const label = (i) => {
    if (i === today) return "Today";
    const crowded = today >= 0 && Math.abs(i - today) < 3;
    return (i === 0 || i === n - 1) && !crowded ? fmtDate(labels[i]) : "";
  };

  const chart = $("#burndown");
  const before = [...chart.querySelectorAll(".col-plot")].map((plot) => plot.querySelector(".bar")?.style.height ?? "0%");
  chart.classList.toggle("enter", first);
  chart.innerHTML = labels.map((_, i) => {
    const left = remaining[i];
    const late = left === null ? 0 : Math.max(0, left - ideal[i]);
    const bar = left ? `<div class="bar" style="height:${(left / max) * 100}%">${late ? `<i style="height:${(late / left) * 100}%"></i>` : ""}</div>` : "";
    return `<div class="col ${i === today ? "today" : ""}" data-day="${i}" style="--i:${i}">
      <div class="col-plot">${bar}${bar && (i === 0 || i === lastKnown) ? `<span class="col-value" style="bottom:${(Math.max(left, ideal[i]) / max) * 100}%">${left}</span>` : ""}</div>
      <span class="col-label">${label(i)}</span>
    </div>`;
  }).join("") + (sprint.tasks.length ? `<svg class="ideal" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <polyline points="${ideal.map((v, i) => `${((i + 0.5) / n) * 100},${100 - (v / max) * 100}`).join(" ")}"/></svg>` : "");
  if (!first) chart.querySelectorAll(".bar").forEach((bar) => tween(bar, "height", before[bar.closest(".col").dataset.day] ?? "0%"));

  const readout = $("#readout");
  const rest = () => (readout.innerHTML = sprint.tasks.length ? "<i></i>Ideal pace" : "");
  rest();
  chart.onpointerover = (e) => {
    const i = e.target.closest("[data-day]")?.dataset.day;
    if (i === undefined) return;
    const left = remaining[i] === null ? "" : `${remaining[i]} to go, `;
    const added = i > 0 ? scope[i] - scope[i - 1] : 0;
    readout.textContent = `${fmtDate(labels[i], { weekday: "short" })}: ${left}ideal ${Math.round(ideal[i])}${added > 0 ? `, ${added} added` : ""}`;
  };
  chart.onpointerleave = rest;

  $("#burndown-rows").innerHTML = labels.map((d, i) =>
    `<tr><td>${fmtDate(d, { weekday: "short" })}</td><td>${remaining[i] ?? "–"}</td><td>${ideal[i]}</td><td>${scope[i]}</td></tr>`).join("");
}

$("#chart-toggle").addEventListener("click", (e) => {
  const open = $(".sprint-panel").classList.toggle("show-chart");
  $("#burndown").classList.add("enter");
  e.currentTarget.setAttribute("aria-expanded", open);
  e.currentTarget.textContent = open ? "Hide burndown" : "Show burndown";
});

// ---- board -------------------------------------------------------------------

const NAMES = { todo: "To do", doing: "Doing", done: "Done" };

// Small screens show one column at a time.
function showColumn(status) {
  $("#board").dataset.show = status;
  $("#column-tabs").style.setProperty("--tab", STATUSES.indexOf(status));
  document.querySelectorAll("#column-tabs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.show === status));
}
$("#column-tabs").addEventListener("click", (e) => {
  const tab = e.target.closest("[data-show]");
  if (tab) showColumn(tab.dataset.show);
});

const EMPTY = {
  todo: "Nothing waiting.",
  doing: "Nothing in progress. Start a task or drag one here.",
  done: "Nothing finished yet.",
};
const ICONS = {
  back: '<path d="M6 3.5 2.5 7 6 10.5M3 7h6a4 4 0 0 1 0 8H7"/>',
  trash: '<path d="M2.5 4.5h11M6 4.5V2.75h4V4.5M4 4.5l.6 8.75h6.8L12 4.5M6.75 7v4M9.25 7v4"/>',
};
const icon = (name) => `<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

function renderBoard(sprint) {
  const finished = phase(sprint).state === "finished";
  for (const status of STATUSES) {
    const col = $(`.column[data-status="${status}"]`);
    const tasks = sprint.tasks.filter((t) => t.status === status);
    col.querySelector(".count").textContent = tasks.length;
    $(`#column-tabs [data-show="${status}"]`).textContent = `${NAMES[status]} ${tasks.length}`;
    col.querySelector(".cards").innerHTML = tasks.map((t) => cardHtml(t, finished)).join("") || `<p class="empty">${EMPTY[status]}</p>`;
  }
}

function cardHtml(t, sprintFinished) {
  const days = daysInStatus(t);
  const stuck = t.status === "doing" && !sprintFinished && days > STUCK_DAYS;
  const title = escapeHtml(t.title);
  const next = (to, verb) => `<button type="button" class="next" data-move="${to}" aria-label="${verb} ${title}">${verb}</button>`;
  const back = (to) => `<button type="button" data-move="${to}" aria-label="Move ${title} back to ${NAMES[to]}" title="Move back to ${NAMES[to]}">${icon("back")}</button>`;
  const actions = {
    todo: next("doing", "Start"),
    doing: back("todo") + next("done", "Finish"),
    done: back("doing"),
  }[t.status];
  return `<article class="card ${stuck ? "stuck" : ""}" draggable="true" data-id="${t.id}" style="view-transition-name:task-${t.id}">
    <h3 class="card-title">${title}</h3>
    <div class="card-meta">
      <span class="who">${escapeHtml(t.assignee || "Unassigned")}</span>
      ${stuck ? `<span class="age">Stuck for ${days} days</span>` : ""}
      ${t.status === "done" ? "" : `<span class="pts">${t.points} ${t.points === 1 ? "pt" : "pts"}</span>`}
    </div>
    <div class="card-actions">
      <button type="button" data-delete aria-label="Delete ${title}" title="Delete task">${icon("trash")}</button>${actions}
    </div>
  </article>`;
}

const taskById = (id) => current.tasks.find((t) => String(t.id) === String(id));

async function moveTask(id, status) {
  if (taskById(id)?.status === status) return;
  await api(`/api/tasks/${id}/move`, { method: "POST", body: { status } });
  const { title } = taskById(id);
  await openSprint(current.id);
  if (status === "done" && !calm.matches) {
    $('[data-status="done"] .column-head svg').animate({ scale: [1, 1.5, 1] }, { duration: 420, delay: 180, easing: EASE });
  }
  announce(`${title} moved to ${NAMES[status]}.`);
}

// Focus the first match that's on screen; with one column showing, fall back to its tab.
function focusVisible(...selectors) {
  const seen = selectors.flatMap((s) => [...document.querySelectorAll(s)]).find((el) => el.offsetParent);
  (seen || $('#column-tabs [aria-pressed="true"]')).focus();
}

let deleting = null;
$("#board").addEventListener("click", guarded(async (e) => {
  const id = e.target.closest(".card")?.dataset.id;
  const mover = e.target.closest("[data-move]");
  if (mover) {
    await moveTask(id, mover.dataset.move);
    // The card was re-rendered in another column. Keep keyboard users on it.
    if (e.detail === 0) focusVisible(`.card[data-id="${id}"] [data-move]:last-child`);
  } else if (e.target.closest("[data-delete]")) {
    deleting = id;
    $("#delete-name").textContent = `“${taskById(id).title}”`;
    openDialog($("#delete-dialog"));
  }
}));

$("#confirm-delete").addEventListener("click", guarded(async (e) => {
  const { status, title } = taskById(deleting);
  const keyboard = e.detail === 0;
  $("#delete-dialog").close();
  await api(`/api/tasks/${deleting}`, { method: "DELETE" });
  await openSprint(current.id);
  announce(`${title} deleted.`);
  // Keyboard users continue from the same column, or the nearest card left.
  if (keyboard) focusVisible(`[data-status="${status}"] .card button`, ".card button");
}));

$("#board").addEventListener("dragstart", (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  e.dataTransfer.setData("text/plain", card.dataset.id);
  e.dataTransfer.effectAllowed = "move";
  card.classList.add("dragging");
});
$("#board").addEventListener("dragend", (e) => e.target.closest(".card")?.classList.remove("dragging"));
document.querySelectorAll(".column").forEach((col) => {
  col.addEventListener("dragover", (e) => { e.preventDefault(); col.classList.add("drop"); });
  col.addEventListener("dragleave", (e) => { if (!col.contains(e.relatedTarget)) col.classList.remove("drop"); });
  col.addEventListener("drop", guarded(async (e) => {
    e.preventDefault();
    col.classList.remove("drop");
    const id = e.dataTransfer.getData("text/plain");
    if (taskById(id)) await moveTask(id, col.dataset.status);
  }));
});

$("#task-form").addEventListener("focusin", (e) => e.currentTarget.classList.add("open"));
$("#task-form").addEventListener("submit", guarded(async (e) => {
  e.preventDefault();
  const form = e.target;
  const data = Object.fromEntries(new FormData(form));
  data.points = Number(data.points);
  await api(`/api/sprints/${current.id}/tasks`, { method: "POST", body: data });
  form.elements.title.value = "";
  form.elements.title.focus();
  await openSprint(current.id);
  announce(`${data.title} added to To do.`);
}));

// ---- dialogs -----------------------------------------------------------------

function openDialog(dialog) {
  cardSlide?.skipTransition(); // sliding cards would be painted over the dialog
  dialog.showModal();
}

document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

const sprintForm = $("#sprint-form");
function sprintError(message) {
  $("#sprint-error").textContent = message;
  $("#sprint-error").hidden = !message;
}

document.querySelectorAll("[data-new-sprint]").forEach((b) => b.addEventListener("click", () => {
  // Suggest the next two weeks: right after the last sprint, or from today.
  const lastEnd = sprints.map((s) => s.end_date).sort().at(-1);
  const start = lastEnd && lastEnd >= todayUtc() ? addDays(lastEnd, 1) : todayUtc();
  sprintForm.reset();
  sprintForm.elements.start_date.value = start;
  sprintForm.elements.end_date.value = addDays(start, 13);
  sprintError("");
  openDialog($("#sprint-dialog"));
}));

sprintForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(sprintForm));
  if (data.end_date < data.start_date) return sprintError("The last day is before the first day. Pick a later last day.");
  let sprint;
  try {
    sprint = await api("/api/sprints", { method: "POST", body: data });
  } catch (err) {
    return sprintError(err.message);
  }
  $("#sprint-dialog").close();
  await guarded(loadSprints)(sprint.id);
});

start();
