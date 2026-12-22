// Small helpers used by every page.
const DAY_MS = 86400000;
const $ = (sel) => document.querySelector(sel);

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Dates are UTC 'YYYY-MM-DD', the same day boundaries the server uses.
const todayUtc = () => new Date().toISOString().slice(0, 10);
const addDays = (d, n) => new Date(Date.parse(d) + n * DAY_MS).toISOString().slice(0, 10);
const fmtDate = (d, extra) => new Date(d.slice(0, 10) + "T00:00:00Z").toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC", ...extra });
const fmtWeek = (monday) => `${fmtDate(monday)} to ${fmtDate(addDays(monday, 6))}`;
const showDates = () => document.querySelectorAll("time[datetime]").forEach((t) => (t.textContent = fmtDate(t.dateTime)));

async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
      body: options.method ? JSON.stringify(options.body ?? {}) : undefined,
    });
  } catch {
    throw new Error("Can’t reach the server. Check your connection, then try again.");
  }
  if (res.status === 401) location.href = "/login";
  if (!res.ok) {
    const error = new Error((await res.json().catch(() => ({}))).error || res.statusText);
    error.status = res.status;
    throw error;
  }
  return res.status === 204 ? null : res.json();
}

function showError(message) {
  const el = $("#error");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(showError.timer);
  showError.timer = setTimeout(() => (el.hidden = true), 6000);
}

document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
