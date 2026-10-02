// Shared Chart.js styling. Colours come from CSS custom properties (style.css)
// so light and dark themes live in one place. Legends are drawn in HTML.
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.font.size = 12;
Chart.defaults.animation.duration = 400;

function chartTheme() {
  const s = getComputedStyle(document.documentElement);
  const v = (name) => s.getPropertyValue(name).trim();
  return {
    series1: v("--series-1"),
    seriesMuted: v("--series-muted"),
    reference: v("--reference"),
    text: v("--text"),
    muted: v("--muted"),
    grid: v("--grid"),
    border: v("--border"),
    surface: v("--surface"),
  };
}

function baseTooltip(css) {
  return {
    backgroundColor: css.text,
    titleColor: css.surface,
    bodyColor: css.surface,
    titleFont: { weight: "500" },
    cornerRadius: 4,
    padding: 8,
    boxPadding: 4,
    displayColors: false,
  };
}

function baseScales(css, yTitle) {
  return {
    x: {
      grid: { display: false },
      border: { color: css.text },
      ticks: { color: css.muted, maxRotation: 0, autoSkipPadding: 16 },
    },
    y: {
      beginAtZero: true,
      grid: { color: css.grid, lineWidth: 1 },
      border: { display: false },
      ticks: { color: css.muted, precision: 0, padding: 8 },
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
      legend: { display: false },
      tooltip: { ...baseTooltip(css), displayColors: true, usePointStyle: true },
    },
    scales: baseScales(css, yTitle),
  };
}
