// Small helpers used by both pages.
const DAY_MS = 86400000;
const $ = (sel) => document.querySelector(sel);

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Dates are UTC 'YYYY-MM-DD', the same day boundaries the burndown query uses.
const todayUtc = () => new Date().toISOString().slice(0, 10);
const fmtDate = (d, extra) => new Date(d + "T00:00:00Z").toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC", ...extra });


// "Sprint 4 · Build the tracker" -> ["Sprint 4", "Build the tracker"]
function splitName(name) {
  const i = name.indexOf(" · ");
  return i === -1 ? [name, ""] : [name.slice(0, i), name.slice(i + 3)];
}
