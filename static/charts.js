// Shared Chart.js styling: colors come from CSS custom properties so light and
// dark themes stay in one place (style.css).
function chartTheme() {
  const s = getComputedStyle(document.documentElement);
  const v = (name) => s.getPropertyValue(name).trim();
  return {
    series1: v("--series-1"),
    reference: v("--reference"),
    text: v("--text"),
    muted: v("--muted"),
    grid: v("--grid"),
    surface: v("--surface"),
  };
}

function baseTooltip(css) {
  return {
    backgroundColor: css.surface,
    titleColor: css.text,
    bodyColor: css.text,
    borderColor: css.grid,
    borderWidth: 1,
    padding: 10,
    boxPadding: 4,
    usePointStyle: true,
  };
}

function baseScales(css, yTitle) {
  return {
    x: { grid: { display: false }, border: { color: css.grid }, ticks: { color: css.muted, maxRotation: 0, autoSkipPadding: 12 } },
    y: {
      beginAtZero: true,
      grid: { color: css.grid },
      border: { display: false },
      ticks: { color: css.muted, precision: 0 },
      title: { display: !!yTitle, text: yTitle, color: css.muted },
    },
  };
}

function baseLineOptions(css, yTitle) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    // Hover anywhere in a day's column to see every series for that day.
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { position: "top", align: "end", labels: { color: css.text, usePointStyle: true, pointStyle: "line", boxWidth: 24 } },
      tooltip: baseTooltip(css),
    },
    scales: baseScales(css, yTitle),
  };
}
