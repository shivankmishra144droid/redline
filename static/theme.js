// Palette and light/dark mode. Loaded in <head>, before the stylesheet, so the
// page never flashes the wrong colours. The colours themselves are in style.css.
(() => {
  const PALETTES = ["redline", "ink", "cobalt", "pine"]; // the first is the default
  const MODES = ["auto", "light", "dark"];
  const root = document.documentElement;
  const osDark = matchMedia("(prefers-color-scheme: dark)");

  const read = (key, allowed) => {
    try {
      const value = localStorage.getItem(key);
      return allowed.includes(value) ? value : allowed[0];
    } catch { return allowed[0]; }
  };
  const theme = { palette: read("palette", PALETTES), mode: read("mode", MODES) };

  function apply() {
    root.dataset.palette = theme.palette;
    root.dataset.mode = theme.mode === "auto" ? (osDark.matches ? "dark" : "light") : theme.mode;
  }
  apply();
  osDark.addEventListener("change", apply);

  // The new colours spread out from the choice that was clicked.
  async function reveal(origin) {
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return apply();
    const box = origin.getBoundingClientRect();
    const x = box.left + box.width / 2, y = box.top + box.height / 2;
    const reach = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    root.classList.add("theming");
    const change = document.startViewTransition(apply);
    try {
      await change.ready;
      root.animate({ clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${reach}px at ${x}px ${y}px)`] },
        { duration: 450, easing: "cubic-bezier(0.3, 0, 0.2, 1)", pseudoElement: "::view-transition-new(root)" });
      await change.finished;
    } catch {} // skipped: the colours have still changed
    if (!document.activeViewTransition || document.activeViewTransition === change) root.classList.remove("theming");
  }

  document.addEventListener("DOMContentLoaded", () => {
    const menu = document.getElementById("theme-menu");
    for (const key of ["palette", "mode"]) {
      menu.querySelector(`input[name="${key}"][value="${theme[key]}"]`).checked = true;
    }
    menu.addEventListener("change", (e) => {
      theme[e.target.name] = e.target.value;
      try { localStorage.setItem(e.target.name, e.target.value); } catch {}
      reveal(e.target.parentElement);
    });
  });
})();
